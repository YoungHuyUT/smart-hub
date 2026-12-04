"""SUB-05 service: Network Operation & Dispatch (UC-11 to UC-14)."""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from math import ceil
from typing import Any

from shared import enums
from shared.labels import charging_point_label
from shared.state import (
    atomic,
    available_vehicle,
    free_spaces,
    get_state,
    hub_connection_validity,
    hub_validity,
    incoming_spaces,
    point_validity,
    record_audit_log,
)

NEAR_CAPACITY_FREE_RATIO = 0.20
STALE_AFTER_MINUTES = 30
DISPATCH_TRAVEL_MINUTES = 15
MIN_OPERATING_BATTERY = 20

DISPATCH_PREPARING = "PREPARING"
DISPATCH_TRANSITING = "TRANSITING"
DISPATCH_COMPLETED = "COMPLETED"
DISPATCH_CANCELLED = "CANCELLED"

INCIDENT_OPEN = "OPEN"
INCIDENT_RESOLVED = "RESOLVED"

SEVERITY_HIGH = "HIGH"
SEVERITY_MEDIUM = "MEDIUM"
SEVERITY_LOW = "LOW"
SEVERITIES = (SEVERITY_HIGH, SEVERITY_MEDIUM, SEVERITY_LOW)

VEHICLE_TYPE_LABELS = {
    "ELECTRIC_BICYCLE": "Xe đạp điện",
    "ELECTRIC_MOTORCYCLE": "Xe máy điện",
}

_CLOSED_SCHEDULE_STATUSES = ("CANCELLED", "COMPLETED", "REJECTED", "EXPIRED", "INTERRUPTED")


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _now_dt() -> datetime:
    return datetime.now().astimezone()


def _now() -> str:
    return _now_dt().isoformat(timespec="seconds")


def _parse(value: Any) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(value))
        return dt.astimezone() if dt.tzinfo else dt.replace(tzinfo=_now_dt().tzinfo)
    except (TypeError, ValueError):
        return None


def _result(ok: bool, message: str, **extra: Any) -> dict[str, Any]:
    return {"ok": ok, "message": message, **extra}


def _hub_by_id(hub_id: str) -> dict[str, Any] | None:
    return next((h for h in get_state()["hubs"] if h["hub_id"] == hub_id), None)


def _count(items: list[dict[str, Any]], status: str) -> int:
    return sum(1 for item in items if item["status"] == status)


def _metric(free: int, total: int, reliable: bool = True) -> dict[str, Any]:
    pct = round(free / total * 100) if total else 0
    return {
        "free": free,
        "total": total,
        "pct": pct,
        "reliable": reliable,
        "near": reliable and total > 0 and (free / total) <= NEAR_CAPACITY_FREE_RATIO,
    }


def _refresh_reservations() -> None:
    """Ask SUB-01 to expire old reservations so held-vehicle counts are fresh."""
    from modules.sub01.service import expire_pending_reservations

    expire_pending_reservations(get_state())


def refresh(operator_id: str | None = None) -> None:
    """Expire old reservations; Operator acknowledges dispatch arrival explicitly."""
    from modules.sub04.service import expire_unused_schedules

    _refresh_reservations()
    expire_unused_schedules(get_state())
    if operator_id:
        state = get_state()
        logs = state.setdefault("audit_logs", [])
        if not logs or logs[-1].get("action") != "MONITOR_DASHBOARD" or logs[-1].get("actor") != operator_id:
            record_audit_log(state, operator_id, "MONITOR_DASHBOARD", "Truy cập bảng điều khiển giám sát mạng lưới (UC-11)")


def get_audit_logs(limit: int = 40) -> list[dict[str, Any]]:
    logs = get_state().get("audit_logs", [])
    return list(reversed(logs[-limit:]))


# ---------------------------------------------------------------------------
# Dispatch order helpers
# ---------------------------------------------------------------------------

def _transit_vehicle_ids(exclude_order_id: str | None = None) -> set[str]:
    ids: set[str] = set()
    for order in get_state()["dispatch_orders"]:
        if order["status"] in (DISPATCH_PREPARING, DISPATCH_TRANSITING) and order["order_id"] != exclude_order_id:
            ids.update(order["vehicle_ids"])
    return ids


def _find_order(order_id: str) -> dict[str, Any] | None:
    return next(
        (o for o in get_state()["dispatch_orders"] if o["order_id"] == order_id), None
    )


def eta_minutes_left(order: dict[str, Any]) -> int:
    eta = _parse(order.get("eta"))
    if eta is None:
        return 0
    return max(0, ceil((eta - _now_dt()).total_seconds() / 60))


# ---------------------------------------------------------------------------
# UC-11 Monitor Mobility Hub Network / UC-12 Near Capacity
# ---------------------------------------------------------------------------

def _dispatch_order_problem(order):
    if discrepancy := order.get("arrival_reconciliation"):
        return discrepancy["reason"]
    return _validate_dispatch(
        order["source_hub_id"], order["target_hub_id"], order["vehicle_ids"],
        exclude_order_id=order["order_id"],
    )


def _incoming_vehicle_counts(state):
    counts = {}
    for order in state["dispatch_orders"]:
        status = order["status"]
        if status not in (DISPATCH_PREPARING, DISPATCH_TRANSITING):
            continue
        target_counts = counts.setdefault(order["target_hub_id"], {})
        category = "needs_review" if _dispatch_order_problem(order) else status
        target_counts[category] = target_counts.get(category, 0) + len(order["vehicle_ids"])
    return counts


def _vehicles_needed(available: int, total: int) -> int:
    """Each arrival increases both the available fleet and its total size."""
    if not total:
        return 0
    free_percent = round(100 * NEAR_CAPACITY_FREE_RATIO)
    return max(0, (total * free_percent - available * 100) // (100 - free_percent) + 1)


def _hub_rows() -> list[dict[str, Any]]:
    state = get_state()
    from modules.sub01.service import get_hub_list

    student_hubs = {hub["hub_id"]: hub for hub in get_hub_list(state)}
    in_transit = _transit_vehicle_ids()
    incoming = _incoming_vehicle_counts(state)
    now = _now_dt()
    rows: list[dict[str, Any]] = []
    for hub in state["hubs"]:
        hid = hub["hub_id"]
        vehicles = [v for v in state["vehicles"] if v["hub_id"] == hid]
        student_hub = student_hubs[hid]

        healthy_avail = [
            v
            for v in vehicles
            if v["status"] == enums.VEHICLE_AVAILABLE and not v.get("incident_blocked")
        ]
        transiting = sum(
            v["vehicle_id"] in in_transit and not v.get("incident_blocked") for v in vehicles
        )
        api_vehicle_data = student_hub.get("vehicle_data_source") == "GBFS"
        available = (
            student_hub["display_available_vehicle_count"]
            if api_vehicle_data else student_hub["available_vehicle_count"]
        )
        pool = sum(v["vehicle_id"] not in in_transit for v in healthy_avail)
        held = max(0, min(int(hub.get("reserved_slot_count", 0)), pool))

        validity = hub_connection_validity(hub, now)
        reliable = validity == "VALID"
        charging_validity = hub_validity(state, hub, now)
        total_vehicles = (
            student_hub["display_total_vehicle_count"]
            if api_vehicle_data else student_hub["total_vehicle_count"]
        )
        incoming_by_status = incoming.get(hid, {})
        preparing = incoming_by_status.get(DISPATCH_PREPARING, 0)
        on_the_way = incoming_by_status.get(DISPATCH_TRANSITING, 0)
        needs_review = incoming_by_status.get("needs_review", 0)
        shortage = _vehicles_needed(available, total_vehicles) if reliable else 0
        uncovered = max(0, shortage - preparing - on_the_way)
        parking_api = student_hub.get("parking_data_source") == "GBFS"
        charger_api = student_hub.get("charger_data_source") == "Plug Charging"
        metrics = {
            "vehicles": {
                **_metric(available, total_vehicles, reliable=reliable),
                "shortage": shortage,
                "uncovered": uncovered,
                "unassigned": max(0, uncovered - needs_review),
                "needs_review": needs_review,
                "preparing": preparing,
                "on_the_way": on_the_way,
            },
            "parking": _metric(
                student_hub["display_available_parking_space_count"] if parking_api else student_hub["available_parking_space_count"],
                student_hub["display_total_parking_space_count"] if parking_api else student_hub["total_parking_space_count"],
                reliable=reliable,
            ),
            "charging": _metric(
                student_hub["display_available_charging_point_count"] if charger_api else student_hub["available_charging_point_count"],
                student_hub["display_total_charging_point_count"] if charger_api else student_hub["total_charging_point_count"],
                reliable=charging_validity == "VALID",
            ),
        }
        flags = [key for key, m in metrics.items() if m["near"]]
        unavailable_veh = sum(
            1
            for v in vehicles
            if v["status"] == enums.VEHICLE_UNAVAILABLE or v.get("incident_blocked")
        )
        rows.append(
            {
                "hub_id": hid,
                "name": hub["name"],
                "address": hub["address"],
                **metrics,
                "near_flags": flags,
                "near": bool(flags),
                "stale": not reliable,
                "data_validity": validity,
                "charging_validity": charging_validity,
                "data_updated_at": hub.get("data_updated_at"),
                "counts": {
                    "total": len(vehicles),
                    "free": available,
                    "in_use": _count(vehicles, enums.VEHICLE_IN_USE),
                    "charging": _count(vehicles, enums.VEHICLE_CHARGING),
                    "unavailable": unavailable_veh,
                    "held": held,
                    "transiting": transiting,
                },
            }
        )
    return rows


def _incoming_vehicle_note(vehicles):
    parts = []
    if vehicles["preparing"]:
        parts.append(f"{vehicles['preparing']} xe chờ xuất")
    if vehicles["on_the_way"]:
        parts.append(f"{vehicles['on_the_way']} xe đang đến")
    if vehicles["needs_review"]:
        parts.append(f"{vehicles['needs_review']} xe trong lệnh cần đối soát")
    return ", ".join(parts)


def _capacity_detail(row: dict[str, Any], flags) -> str:
    parts = []
    for flag in flags:
        m = row[flag]
        if flag == "vehicles":
            detail = f"còn {m['free']}/{m['total']} xe khả dụng ({m['pct']}%)"
            incoming = _incoming_vehicle_note(m)
            if incoming:
                detail += f" · {incoming}"
            if m["unassigned"]:
                detail += f" · cần bổ sung thêm {m['unassigned']} xe"
            elif m["uncovered"]:
                detail += " · kiểm tra lệnh đã có"
            else:
                detail += " · đủ xe bổ sung theo các lệnh đã có"
            parts.append(detail)
        elif flag == "parking":
            parts.append(f"sắp hết chỗ đỗ (còn {m['free']}/{m['total']} trống, {m['pct']}%)")
        else:
            parts.append(f"sắp hết cổng sạc (còn {m['free']}/{m['total']} rảnh, {m['pct']}%)")
    return " và ".join(parts) + "."


@atomic
def get_network_dashboard() -> dict[str, Any]:
    """Overview of the whole network (UC-11 & UC-12)."""
    state = get_state()
    rows = _hub_rows()
    totals = {
        key: sum(r["counts"][key] for r in rows)
        for key in ("total", "free", "in_use", "charging", "unavailable", "held", "transiting")
    }
    incidents = get_incident_views(hubs={row["hub_id"]: row for row in rows})
    alerts: list[dict[str, Any]] = []
    active_alert_keys: set[str] = set()
    logged_keys: set[str] = state.setdefault("_logged_capacity_alerts", set())

    for r in rows:
        if r["stale"]:
            mode_vi = "mất kết nối (DISCONNECTED)" if r["data_validity"] == "DISCONNECTED" else "dữ liệu trễ (STALE)"
            alerts.append(
                {
                    "kind": "stale",
                    "hub_id": r["hub_id"],
                    "hub_name": r["name"],
                    "detail": f"đang {mode_vi}; tạm ngưng đánh giá ngưỡng Near Capacity tự động (UC-12).",
                    "action": "hub",
                }
            )
        elif r["near"]:
            for flag in r["near_flags"]:
                alert_key = f"{r['hub_id']}:{flag}"
                active_alert_keys.add(alert_key)
                if alert_key not in logged_keys:
                    logged_keys.add(alert_key)
                    record_audit_log(
                        state, "SYSTEM", "NEAR_CAPACITY_ALERT",
                        f"{r['name']} {_capacity_detail(r, [flag])}", r["hub_id"],
                    )
            action = "hub"
            if "vehicles" in r["near_flags"]:
                vehicles = r["vehicles"]
                if vehicles["unassigned"]:
                    action = "dispatch"
                else:
                    action = "review_dispatch" if vehicles["uncovered"] else "track_dispatch"
            alerts.append(
                {
                    "kind": "capacity",
                    "hub_id": r["hub_id"],
                    "hub_name": r["name"],
                    "detail": _capacity_detail(r, r["near_flags"]),
                    "action": action,
                }
            )
        if not r["stale"] and not r["charging"]["reliable"]:
            alerts.append(
                {
                    "kind": "stale",
                    "hub_id": r["hub_id"],
                    "hub_name": r["name"],
                    "detail": "có dữ liệu trụ sạc chưa đáng tin cậy. Kiểm tra tại Giám sát tài nguyên sạc.",
                    "action": "charging",
                }
            )
    # Remove resolved alert keys so re-crossing threshold logs cleanly
    logged_keys.intersection_update(active_alert_keys)

    for inc in incidents:
        if inc["severity"] == SEVERITY_HIGH:
            alerts.append(
                {
                    "kind": "incident",
                    "incident_id": inc["incident_id"],
                    "hub_id": inc["hub_id"],
                    "hub_name": inc["hub_name"],
                    "detail": f"{inc['resource_label']} ({inc['hub_name']}): {inc['description']}",
                    "action": "incidents",
                }
            )
    return {
        "hubs": rows,
        "totals": totals,
        "near_capacity_count": sum(1 for r in rows if r["near"]),
        "stale_count": sum(1 for r in rows if r["stale"]),
        "open_incidents": len(incidents),
        "alerts": alerts,
    }


def identify_near_capacity_hubs(threshold: float | None = None) -> list[dict[str, Any]]:
    """Hubs having a reliable resource whose free share is <= ``threshold`` (0-1)."""
    if threshold is None:
        threshold = NEAR_CAPACITY_FREE_RATIO
    if not 0 <= threshold < 1:
        raise ValueError("threshold must be at least 0 and below 1")
    result = []
    for r in _hub_rows():
        if r["stale"]:
            continue
        flags = [
            key
            for key in ("vehicles", "parking", "charging")
            if r[key]["reliable"] and r[key]["total"] > 0 and r[key]["free"] / r[key]["total"] <= threshold
        ]
        if flags:
            result.append({"hub_id": r["hub_id"], "name": r["name"], "resources": flags})
    return result


@atomic
def get_hub_detail(hub_id: str) -> dict[str, Any] | None:
    """Everything the Hub detail screen needs, or None if the Hub is unknown."""
    hubs = {row["hub_id"]: row for row in _hub_rows()}
    row = hubs.get(hub_id)
    if row is None:
        return None
    state = get_state()
    in_transit = _transit_vehicle_ids()
    space_by_veh = {
        p["vehicle_id"]: p["space_id"]
        for p in state["parking_spaces"]
        if p.get("hub_id") == hub_id and p.get("vehicle_id")
    }

    rank = {"AVAILABLE": 0, "TRANSITING": 1, "CHARGING": 2, "IN_USE": 3, "UNAVAILABLE": 4}
    vehicles = []
    for v in state["vehicles"]:
        if v["hub_id"] != hub_id:
            continue
        if v["status"] == enums.VEHICLE_AVAILABLE and v.get("incident_blocked"):
            status = "UNAVAILABLE"
        elif v["status"] == enums.VEHICLE_AVAILABLE and v["vehicle_id"] in in_transit:
            status = "TRANSITING"
        else:
            status = v["status"]
        stall = space_by_veh.get(v["vehicle_id"])
        vehicles.append(
            {
                "vehicle_id": v["vehicle_id"],
                "vehicle_type": v["vehicle_type"],
                "battery_level": v["battery_level"],
                "status": status,
                "location": {
                    "AVAILABLE": stall or "Bãi xe Hub",
                    "TRANSITING": "Đang điều chuyển" if v["status"] == enums.VEHICLE_TRANSITING else "Chờ xuất xe",
                    "CHARGING": "Khu vực sạc",
                    "IN_USE": "Đang di chuyển",
                    "UNAVAILABLE": "Khu bảo trì",
                }.get(status, "-"),
            }
        )
    vehicles.sort(key=lambda v: (rank.get(v["status"], 9), -v["battery_level"]))

    from modules.sensors import service as sensor_service
    gbfs_vehicles = sensor_service.get_gbfs_vehicles_for_hub(hub_id)
    if gbfs_vehicles:
        held = sensor_service.get_operational_vehicle_metrics().get(hub_id, {}).get(
            "local_reserved_vehicles", 0
        )
        for vehicle in gbfs_vehicles:
            if held and vehicle["status"] == "AVAILABLE":
                vehicle["status"] = "RESERVED"
                held -= 1
        vehicles = gbfs_vehicles

    points = [
        {
            "point_id": c["charging_point_id"],
            "label": charging_point_label(c["charging_point_id"]),
            "power_kw": c.get("power_kw", 0),
            "status": (
                point_validity(c)
                if point_validity(c) != "VALID"
                else ("UNAVAILABLE" if c.get("incident_blocked") or c.get("allocation_blocked") else c["status"])
            ),
        }
        for c in state["charging_points"]
        if c["hub_id"] == hub_id
    ]
    plug_connectors = sensor_service.get_plug_connectors_for_hub(hub_id)
    if plug_connectors:
        held_connectors = sensor_service.get_operational_charger_metrics().get(hub_id, {}).get(
            "local_reserved_connectors", 0
        )
        for connector in plug_connectors:
            if held_connectors and connector["status"] == "AVAILABLE":
                connector["status"] = "RESERVED"
                held_connectors -= 1
        points = plug_connectors
    spaces_total = row["parking"]["total"]
    unavailable = spaces_total - row["parking"]["free"]
    return {
        "summary": row,
        "parking_occupied_pct": round(unavailable / spaces_total * 100) if spaces_total else 0,
        "vehicles": vehicles,
        "charging_points": points,
        "incoming_orders": [
            {
                **o,
                "minutes_left": eta_minutes_left(o),
                "dispatch_problem": _dispatch_order_problem(o),
                "source_name": hubs.get(o["source_hub_id"], {}).get("name", o["source_hub_id"]),
            }
            for o in get_dispatch_orders()
            if o["status"] in (DISPATCH_PREPARING, DISPATCH_TRANSITING)
            and o["target_hub_id"] == hub_id
        ],
        "incidents": [i for i in get_incident_views(hubs=hubs) if i["hub_id"] == hub_id],
    }


# ---------------------------------------------------------------------------
# UC-13 Redistribute Vehicles
# ---------------------------------------------------------------------------

@atomic
def get_receiving_capacity(hub_id: str, *, exclude_order_id: str | None = None) -> dict[str, int]:
    """Distinguish bays available for new orders from bays held by existing orders."""
    state = get_state()
    free = len(free_spaces(state, hub_id, exclude_order_id))
    active_orders = [
        order for order in state["dispatch_orders"]
        if order["target_hub_id"] == hub_id
        and order["status"] in (DISPATCH_PREPARING, DISPATCH_TRANSITING)
        and order["order_id"] != exclude_order_id
    ]
    legacy = sum(len(order["vehicle_ids"]) for order in active_orders if not order.get("space_ids"))
    held_spaces = incoming_spaces(state, exclude_order_id)
    held_and_usable = sum(
        space["hub_id"] == hub_id
        and space["status"] == enums.PARKING_AVAILABLE
        and not space.get("incident_blocked")
        and space["space_id"] in held_spaces
        for space in state["parking_spaces"]
    )
    return {
        "free_spaces": free + held_and_usable,
        "incoming": sum(len(order["vehicle_ids"]) for order in active_orders),
        "can_receive": max(0, free - legacy),
    }


def get_transferable_vehicles(source_hub_id: str) -> dict[str, Any]:
    """Vehicles that may leave ``source_hub_id`` (read-only)."""
    _refresh_reservations()
    state = get_state()
    hub = _hub_by_id(source_hub_id)
    if hub is None:
        return {"vehicles": [], "by_type": {}, "held_for_reservations": 0, "max_transferable": 0}

    candidates = [
        v
        for v in state["vehicles"]
        if v["hub_id"] == source_hub_id
        and available_vehicle(state, v)
        and v.get("battery_level", 0) >= MIN_OPERATING_BATTERY
    ]
    candidates.sort(key=lambda v: v["battery_level"], reverse=True)
    by_type: dict[str, int] = {}
    for v in candidates:
        by_type[v["vehicle_type"]] = by_type.get(v["vehicle_type"], 0) + 1
    held = int(hub.get("reserved_slot_count", 0))
    return {
        "vehicles": candidates,
        "by_type": by_type,
        "held_for_reservations": held,
        "max_transferable": max(0, len(candidates) - held),
    }


def _select_vehicles(
    source_hub_id: str, quantities: dict[str, int]
) -> tuple[list[str], str | None]:
    """Pick the highest-battery eligible vehicles of each requested type."""
    info = get_transferable_vehicles(source_hub_id)
    chosen: list[str] = []
    for vtype, qty in quantities.items():
        qty = int(qty or 0)
        if qty < 0:
            return [], "Số lượng không hợp lệ."
        if qty == 0:
            continue
        pool = [v for v in info["vehicles"] if v["vehicle_type"] == vtype]
        if qty > len(pool):
            label = VEHICLE_TYPE_LABELS.get(vtype, vtype)
            return [], f"Số lượng vượt quá {len(pool)} {label.lower()} khả dụng tại Hub nguồn."
        chosen.extend(v["vehicle_id"] for v in pool[:qty])
    return chosen, None


def _validate_dispatch(
    source_hub_id: str,
    target_hub_id: str,
    vehicle_ids: list[str],
    exclude_order_id: str | None = None,
) -> str | None:
    """Return an error message, or None when the dispatch is allowed."""
    state = get_state()
    source = _hub_by_id(source_hub_id)
    target = _hub_by_id(target_hub_id)
    if source is None:
        return "Không tìm thấy Hub nguồn."
    if target is None:
        return "Không tìm thấy Hub đích."
    connections = {hub_connection_validity(hub) for hub in (source, target)}
    if "DISCONNECTED" in connections:
        return "Hub nguồn hoặc Hub đích đang mất kết nối. Hãy cập nhật trạng thái trước khi điều chuyển."
    if connections != {"VALID"}:
        return "Dữ liệu Hub nguồn hoặc Hub đích đã trễ. Vui lòng chờ dữ liệu mới trước khi điều chuyển."
    if source_hub_id == target_hub_id:
        return "Hub nguồn và Hub đích phải khác nhau."
    if not vehicle_ids:
        return "Hãy chọn ít nhất một xe để điều chuyển."
    if len(set(vehicle_ids)) != len(vehicle_ids):
        return "Có xe bị chọn trùng."

    order = _find_order(exclude_order_id) if exclude_order_id else None
    arriving = order is not None and order["status"] == DISPATCH_TRANSITING
    allowed_statuses = (enums.VEHICLE_AVAILABLE, enums.VEHICLE_TRANSITING) if arriving else (enums.VEHICLE_AVAILABLE,)
    in_transit = _transit_vehicle_ids(exclude_order_id)
    by_id = {v["vehicle_id"]: v for v in state["vehicles"]}
    problems = []
    for vid in vehicle_ids:
        vehicle = by_id.get(vid)
        if vehicle is None:
            problems.append(f"{vid} (không tồn tại)")
        elif vehicle["hub_id"] != source_hub_id:
            problems.append(f"{vid} (không ở Hub nguồn)")
        elif vehicle["status"] not in allowed_statuses or vehicle.get("incident_blocked"):
            problems.append(f"{vid} ({vehicle['status']})")
        elif vehicle.get("battery_level", 0) < MIN_OPERATING_BATTERY:
            problems.append(f"{vid} (pin thấp {vehicle.get('battery_level')}%)")
        elif vid in in_transit:
            problems.append(f"{vid} (đang trong lệnh điều chuyển khác)")
    if problems:
        return "Các xe sau không đủ điều kiện điều chuyển: " + ", ".join(problems) + "."
    if not arriving:
        pool = sum(
            v["hub_id"] == source_hub_id
            and v["status"] == enums.VEHICLE_AVAILABLE
            and not v.get("incident_blocked")
            and v.get("battery_level", 0) >= MIN_OPERATING_BATTERY
            and v["vehicle_id"] not in in_transit
            for v in state["vehicles"]
        )
        held = int(source.get("reserved_slot_count", 0))
        movable = max(0, pool - held)
        if len(vehicle_ids) > movable:
            return (
                f"Số xe khả dụng tại {source['name']} chỉ có thể xuất tối đa {movable} xe "
                f"({held} xe đang được giữ cho các lượt đặt trước)."
            )

    cap = get_receiving_capacity(target_hub_id, exclude_order_id=exclude_order_id)
    if order and order.get("space_ids"):
        usable = {p["space_id"] for p in free_spaces(state, target_hub_id, exclude_order_id)}
        held = {
            hold["space_id"]
            for hold in state.get("dispatch_space_holds", [])
            if hold["order_id"] == exclude_order_id and hold["status"] == "HELD"
        }
        if len(order["space_ids"]) != len(vehicle_ids) or not (usable & held).issuperset(order["space_ids"]):
            return "Chỗ tiếp nhận tại Hub đích đã bị khóa hoặc không còn được giữ cho lệnh."
    if len(vehicle_ids) > cap["can_receive"]:
        return (
            f"Số lượng vượt quá {cap['can_receive']} chỗ trống có thể tiếp nhận tại {target['name']} "
            f"({cap['free_spaces']} chỗ còn trống, {cap['incoming']} xe đã có lệnh đến)."
        )
    return None


@atomic
def create_dispatch_order(
    source_hub_id: str,
    target_hub_id: str,
    vehicle_ids: list[str] | None = None,
    quantities: dict[str, int] | None = None,
    created_by: str | None = None,
    *,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Reserve eligible vehicles and destination spaces before departure (UC-13)."""
    _refresh_reservations()
    state = get_state()
    if vehicle_ids is None and quantities is not None:
        if any(type(value) is not int or value < 0 for value in quantities.values()):
            return _result(False, "Số lượng điều chuyển phải là số nguyên không âm.")
    request_details = (
        source_hub_id, target_hub_id,
        tuple(vehicle_ids) if vehicle_ids is not None else None,
        tuple(sorted((quantities or {}).items())) if vehicle_ids is None else (),
    )
    if idempotency_key:
        previous = next(
            (row for row in state["dispatch_orders"] if row.get("idempotency_key") == idempotency_key
             and row.get("created_by") == created_by),
            None,
        )
        if previous:
            if previous["request_details"] != request_details:
                return _result(False, "Mã yêu cầu đã được dùng cho thông tin điều chuyển khác.")
            return _result(True, f"Lệnh {previous['order_id']} đã được ghi nhận.", order=previous)
    if vehicle_ids is None:
        vehicle_ids, error = _select_vehicles(source_hub_id, quantities or {})
        if error:
            return _result(False, error)
    vehicle_ids = list(vehicle_ids)

    error = _validate_dispatch(source_hub_id, target_hub_id, vehicle_ids)
    if error:
        return _result(False, error)

    by_id = {v["vehicle_id"]: v for v in state["vehicles"]}
    counts: dict[str, int] = {}
    for vid in vehicle_ids:
        vtype = by_id[vid]["vehicle_type"]
        counts[vtype] = counts.get(vtype, 0) + 1

    number = state["next_dispatch_number"]
    now = _now_dt()
    order_id = f"DSP-{number:03d}"
    from modules.sub03.service import reserve_dispatch_spaces

    try:
        reserved_spaces = reserve_dispatch_spaces(
            state, order_id, target_hub_id, len(vehicle_ids)
        )
    except ValueError as exc:
        return _result(False, str(exc))
    order = {
        "order_id": order_id,
        "source_hub_id": source_hub_id,
        "target_hub_id": target_hub_id,
        "vehicle_ids": vehicle_ids,
        "space_ids": reserved_spaces,
        "quantities": counts,
        "status": DISPATCH_PREPARING,
        "created_by": created_by,
        "created_at": now.isoformat(timespec="seconds"),
        "eta": None,
        "departed_at": None,
        "completed_at": None,
    }
    if idempotency_key:
        order.update(idempotency_key=idempotency_key, request_details=request_details)
    state["next_dispatch_number"] = number + 1
    state["dispatch_orders"].append(order)
    record_audit_log(
        state,
        created_by or "Operator",
        "CREATE_DISPATCH",
        f"Tạo lệnh {order['order_id']}: chuẩn bị chuyển {len(vehicle_ids)} xe từ {source_hub_id} sang {target_hub_id} (giữ ô {', '.join(reserved_spaces)})",
        target_hub_id,
    )
    return _result(
        True,
        f"Đã tạo lệnh {order['order_id']}: giữ xe và chỗ đỗ, chờ Operator xuất phát.",
        order=order,
    )


def _commit_dispatch_tables(state, staged, tables):
    for table in tables:
        for original, updated in zip(state.get(table, []), staged[table]):
            if original != updated:
                for key in original.keys() - updated.keys():
                    del original[key]
                original.update(updated)


@atomic
def depart_dispatch_order(order_id: str) -> dict[str, Any]:
    order = _find_order(order_id)
    if order is None:
        return _result(False, f"Không tìm thấy lệnh {order_id}.")
    if order["status"] == DISPATCH_TRANSITING:
        return _result(True, f"Lệnh {order_id} đã xuất phát.", order=order)
    if order["status"] != DISPATCH_PREPARING:
        return _result(False, f"Chỉ xuất phát được lệnh PREPARING (hiện tại: {order['status']}).")
    _refresh_reservations()
    error = _validate_dispatch(
        order["source_hub_id"], order["target_hub_id"], order["vehicle_ids"],
        exclude_order_id=order_id,
    )
    if error:
        return _result(False, f"Không thể xuất phát {order_id}: {error}")
    from modules.sub02.service import mark_vehicle_dispatched

    state = get_state()
    tables = ("vehicles", "parking_spaces")
    staged = {**state, **{table: [row.copy() for row in state[table]] for table in tables}}
    try:
        for vehicle_id in order["vehicle_ids"]:
            mark_vehicle_dispatched(staged, vehicle_id)
    except Exception:
        logging.getLogger(__name__).exception("Could not depart dispatch %s", order_id)
        return _result(False, f"Không thể ghi nhận xuất xe {order_id}. Lệnh vẫn chờ xuất xe.")
    _commit_dispatch_tables(state, staged, tables)
    now = _now_dt()
    order["status"] = DISPATCH_TRANSITING
    order["departed_at"] = now.isoformat(timespec="seconds")
    order["eta"] = (now + timedelta(minutes=DISPATCH_TRAVEL_MINUTES)).isoformat(timespec="seconds")
    record_audit_log(
        get_state(), order.get("created_by") or "Operator", "DEPART_DISPATCH",
        f"Lệnh {order_id} đã xuất phát từ {order['source_hub_id']} đến {order['target_hub_id']}",
        order["source_hub_id"],
    )
    return _result(True, f"Lệnh {order_id} đã xuất phát.", order=order)


def _arrival_failed(order, message):
    order["arrival_reconciliation"] = {"reason": message, "updated_at": _now()}
    return _result(False, message, order=order)


@atomic
def complete_dispatch_order(order_id: str) -> dict[str, Any]:
    """Confirm arrival: move the vehicles of a TRANSITING order."""
    order = _find_order(order_id)
    if order is None:
        return _result(False, f"Không tìm thấy lệnh {order_id}.")
    if order["status"] == DISPATCH_COMPLETED:
        return _result(True, f"Lệnh {order_id} đã hoàn tất trước đó.", order=order)
    if order["status"] != DISPATCH_TRANSITING:
        return _result(False, f"Lệnh {order_id} đang ở trạng thái {order['status']}.")

    error = _validate_dispatch(
        order["source_hub_id"],
        order["target_hub_id"],
        order["vehicle_ids"],
        exclude_order_id=order_id,
    )
    if error:
        return _arrival_failed(order, f"Không thể hoàn tất {order_id}: {error}")

    from modules.sub02.service import relocate_vehicle

    state = get_state()
    # Publish the arrival only after every vehicle and destination bay can be updated.
    staged = dict(state)
    tables = ("vehicles", "parking_spaces", "dispatch_space_holds")
    for table in (*tables, "temporary_holds"):
        staged[table] = [row.copy() for row in state.get(table, [])]
    spaces = order.get("space_ids", [])
    for index, vehicle_id in enumerate(order["vehicle_ids"]):
        try:
            result = relocate_vehicle(
                vehicle_id, order["target_hub_id"], order_id,
                spaces[index] if index < len(spaces) else None, state=staged,
            )
        except Exception:
            logging.getLogger(__name__).exception("Could not finalize dispatch %s", order_id)
            return _arrival_failed(order, f"Không thể ghi nhận bàn giao {order_id}. Vui lòng đối soát rồi thử lại.")
        if not result["ok"]:
            return _arrival_failed(order, f"Không thể hoàn tất {order_id}: {result['message']}")

    _commit_dispatch_tables(state, staged, tables)
    moved_count = len(order["vehicle_ids"])

    order.pop("arrival_reconciliation", None)
    order["status"] = DISPATCH_COMPLETED
    order["completed_at"] = _now()
    record_audit_log(
        get_state(),
        order.get("created_by") or "Operator",
        "COMPLETE_DISPATCH",
        f"Hoàn tất lệnh {order_id}: {moved_count} xe đã tới {order['target_hub_id']}",
        order["target_hub_id"],
    )
    return _result(
        True,
        f"Lệnh {order_id} hoàn thành: {moved_count} xe đã tới Hub đích.",
        order=order,
    )


@atomic
def cancel_dispatch_order(order_id: str) -> dict[str, Any]:
    order = _find_order(order_id)
    if order is None:
        return _result(False, f"Không tìm thấy lệnh {order_id}.")
    if order["status"] == DISPATCH_CANCELLED:
        return _result(True, f"Lệnh {order_id} đã được hủy trước đó.", order=order)
    if order["status"] != DISPATCH_PREPARING:
        return _result(False, "Lệnh đã xuất phát; giữ nguyên chỗ Hub đích đến khi đối soát/bàn giao.")
    from modules.sub03.service import release_dispatch_spaces

    release_dispatch_spaces(get_state(), order_id)
    order["status"] = DISPATCH_CANCELLED
    order["completed_at"] = _now()
    record_audit_log(
        get_state(),
        order.get("created_by") or "Operator",
        "CANCEL_DISPATCH",
        f"Hủy lệnh {order_id} và giải phóng chỗ giữ tại {order['target_hub_id']}",
        order["target_hub_id"],
    )
    return _result(True, f"Đã hủy lệnh {order_id} và giải phóng các ô giữ trước.", order=order)


def get_dispatch_orders(status: str | None = None) -> list[dict[str, Any]]:
    orders = get_state()["dispatch_orders"]
    if status is not None:
        orders = [o for o in orders if o["status"] == status]
    return sorted(orders, key=lambda o: (o["created_at"], o["order_id"]), reverse=True)


# ---------------------------------------------------------------------------
# UC-14 Handle Incident
# ---------------------------------------------------------------------------

def _resource_info(resource_id: str) -> dict[str, Any] | None:
    state = get_state()
    hub_names = {h["hub_id"]: h["name"] for h in state["hubs"]}
    for h in state["hubs"]:
        if h["hub_id"] == resource_id:
            return {
                "resource_id": resource_id,
                "resource_type": "HUB",
                "hub_id": resource_id,
                "hub_name": h["name"],
                "label": h["name"],
                "status": h.get("data_validity", "VALID"),
            }
    for v in state["vehicles"]:
        if v["vehicle_id"] == resource_id:
            return {
                "resource_id": resource_id,
                "resource_type": "VEHICLE",
                "hub_id": v["hub_id"],
                "hub_name": hub_names.get(v["hub_id"], v["hub_id"]),
                "label": f"Xe {resource_id}",
                "status": v["status"],
            }
    for p in state["parking_spaces"]:
        if p["space_id"] == resource_id:
            return {
                "resource_id": resource_id,
                "resource_type": "PARKING_SPACE",
                "hub_id": p["hub_id"],
                "hub_name": hub_names.get(p["hub_id"], p["hub_id"]),
                "label": f"Chỗ đỗ {resource_id}",
                "status": p["status"],
            }
    for c in state["charging_points"]:
        if c["charging_point_id"] == resource_id:
            return {
                "resource_id": resource_id,
                "resource_type": "CHARGING_POINT",
                "hub_id": c["hub_id"],
                "hub_name": hub_names.get(c["hub_id"], c["hub_id"]),
                "label": charging_point_label(resource_id),
                "status": c["status"],
            }
    return None


def list_resources() -> list[dict[str, str]]:
    """Every resource an incident can be reported against."""
    state = get_state()
    ids = (
        [h["hub_id"] for h in state["hubs"]]
        + [c["charging_point_id"] for c in state["charging_points"]]
        + [v["vehicle_id"] for v in state["vehicles"]]
        + [p["space_id"] for p in state["parking_spaces"]]
    )
    items = []
    for rid in ids:
        info = _resource_info(rid)
        if info:
            items.append(
                {
                    "resource_id": rid,
                    "resource_type": info["resource_type"],
                    "hub_id": info["hub_id"],
                    "label": f"{info['label']} · {info['hub_name']}",
                }
            )
    return items


def _impact_and_action(info: dict[str, Any], hub: dict[str, Any]) -> tuple[str, dict[str, str], list[str]]:
    """Business impact text, suggested next action, and affected commitment IDs (FR-05-17)."""
    state = get_state()
    rtype, status = info["resource_type"], info["status"]
    hub_id = info["hub_id"]
    affected_ids: list[str] = []

    if rtype == "CHARGING_POINT":
        active_scheds = [
            s["schedule_id"]
            for s in state["charging_schedules"]
            if s.get("charging_point_id") == info["resource_id"]
            and s.get("status") in ("CONFIRMED", "IN_USE")
        ]
        draft_scheds = [
            s["schedule_id"]
            for s in state["charging_schedules"]
            if s.get("charging_point_id") == info["resource_id"]
            and s.get("status") == "PROPOSED"
        ]
        affected_ids.extend(active_scheds)
        if active_scheds:
            impact = f"Ảnh hưởng {len(active_scheds)} lịch sạc: {', '.join(active_scheds)}"
        elif draft_scheds:
            impact = f"Ảnh hưởng {len(draft_scheds)} đề xuất ({', '.join(draft_scheds)})"
        elif status == enums.CHARGING_POINT_UNAVAILABLE:
            impact = "Giảm 1 cổng sạc khả dụng"
        else:
            impact = "Chưa ảnh hưởng lịch đã xác nhận"
        return impact, {"label": "Lập lịch sạc", "target": "other:Lập lịch sạc"}, affected_ids

    if rtype == "VEHICLE":
        view_hub = {"label": "Xem trạm", "target": "hub"}
        if status == enums.VEHICLE_IN_USE:
            return "Đang có khách thuê · Theo dõi xử lý an toàn", view_hub, affected_ids
        if hub["stale"]:
            return "Đã chặn cấp phát · Chờ dữ liệu mới để đánh giá số xe", view_hub, affected_ids

        pending_res = [
            r["reservation_id"]
            for r in state["reservations"]
            if r.get("hub_id") == hub_id and r.get("status") == "PENDING"
        ]
        vehicles = hub["vehicles"]
        reservation_gap = max(0, len(pending_res) - vehicles["free"])
        if reservation_gap:
            affected_ids.extend(pending_res)
        need = max(vehicles["shortage"], reservation_gap)
        if not need:
            return "Đã cách ly xe · Hub đủ xe khả dụng", view_hub, affected_ids

        remaining = max(0, need - vehicles["preparing"] - vehicles["on_the_way"])
        unassigned = max(0, remaining - vehicles["needs_review"])
        incoming = _incoming_vehicle_note(vehicles)
        if unassigned:
            reason = f"Thiếu {unassigned} xe chưa có lệnh bổ sung"
            if reservation_gap:
                reason += f" · {reservation_gap} lượt đặt chưa đủ xe tại Hub"
            if incoming:
                reason += f" · {incoming}"
            return reason, {"label": "Điều chuyển xe", "target": "dispatch"}, affected_ids
        label = "Kiểm tra lệnh điều chuyển" if remaining else "Theo dõi xe đến"
        impact = "Cần đối soát lệnh bù thiếu xe" if remaining else "Đã có lệnh bù thiếu xe"
        return f"{impact} · {incoming}", {"label": label, "target": "hub"}, affected_ids

    if rtype == "PARKING_SPACE":
        active_prsv = [
            r["reservation_id"]
            for r in state.get("parking_reservations", [])
            if r.get("space_id") == info["resource_id"] and r.get("status") in ("RESERVED", "IN_USE")
        ]
        affected_ids.extend(active_prsv)
        if active_prsv:
            impact = f"Ảnh hưởng phiếu đỗ {', '.join(active_prsv)}"
        else:
            impact = "Giảm 1 chỗ đỗ khả dụng" if status == enums.PARKING_UNAVAILABLE else "Chưa ảnh hưởng vận hành"
        return impact, {"label": "Tổng quan mạng lưới", "target": "overview"}, affected_ids

    pending_res = [
        r["reservation_id"]
        for r in state["reservations"]
        if r.get("hub_id") == hub_id and r.get("status") == "PENDING"
    ]
    affected_ids.extend(pending_res)
    impact = f"Ảnh hưởng toàn Hub ({len(pending_res)} đặt chỗ chờ)" if pending_res else "Ảnh hưởng toàn Hub"
    return impact, {"label": "Tổng quan mạng lưới", "target": "overview"}, affected_ids


@atomic(read_only=True)
def get_incident_views(include_resolved: bool = False, *, hubs=None) -> list[dict[str, Any]]:
    """Incidents enriched for display, most severe and newest first."""
    rank = {SEVERITY_HIGH: 0, SEVERITY_MEDIUM: 1, SEVERITY_LOW: 2}
    incidents = [
        i
        for i in get_state()["incidents"]
        if include_resolved or i["status"] == INCIDENT_OPEN
    ]
    incidents.sort(key=lambda i: i["created_at"], reverse=True)
    incidents.sort(key=lambda i: rank.get(i["severity"], 9))
    if hubs is None and incidents:
        hubs = {row["hub_id"]: row for row in _hub_rows()}
    views = []
    for inc in incidents:
        info = _resource_info(inc["resource_id"])
        if info is None:
            continue
        if inc["status"] == INCIDENT_RESOLVED:
            impact, action, affected_ids = "Đã giải quyết", {}, []
        else:
            impact, action, affected_ids = _impact_and_action(info, hubs[info["hub_id"]])
        views.append(
            {
                **inc,
                "resource_label": info["label"],
                "resource_type": info["resource_type"],
                "hub_id": info["hub_id"],
                "hub_name": info["hub_name"],
                "resource_status": info["status"],
                "location": (
                    "Đang trên hành trình"
                    if info["status"] == enums.VEHICLE_IN_USE and info["resource_type"] == "VEHICLE"
                    else info["hub_name"]
                ),
                "impact": impact,
                "affected_ids": affected_ids,
                "action": action,
            }
        )
    return views


def get_incident_summary() -> dict[str, int]:
    open_items = [i for i in get_state()["incidents"] if i["status"] == INCIDENT_OPEN]
    return {
        "total": len(open_items),
        "high": sum(1 for i in open_items if i["severity"] == SEVERITY_HIGH),
        "medium": sum(1 for i in open_items if i["severity"] == SEVERITY_MEDIUM),
        "low": sum(1 for i in open_items if i["severity"] == SEVERITY_LOW),
    }


def _incident_resource(state, resource_id):
    for table, key in (
        ("vehicles", "vehicle_id"),
        ("parking_spaces", "space_id"),
        ("charging_points", "charging_point_id"),
    ):
        for resource in state[table]:
            if resource[key] == resource_id:
                return resource
    return None


def _apply_hub_incident(hub, incident, now):
    if incident["severity"] != SEVERITY_HIGH or "hub_health_before" in incident:
        return
    incident["hub_health_before"] = {
        "data_validity": hub.get("data_validity", "VALID"),
        "data_updated_at": hub.get("data_updated_at"),
    }
    hub.update(data_validity="DISCONNECTED", data_updated_at=now)


@atomic
def create_or_update_incident(
    resource_id: str,
    description: str,
    severity: str = SEVERITY_MEDIUM,
    reported_by: str | None = None,
) -> dict[str, Any]:
    """Create an incident, or update the open one of the same resource (UC-14 & FR-05-18)."""
    description = (description or "").strip()
    if not description:
        return _result(False, "Hãy nhập mô tả sự cố.")
    if severity not in SEVERITIES:
        return _result(False, "Mức độ sự cố không hợp lệ.")
    info = _resource_info(resource_id)
    if info is None:
        return _result(False, f"Tài nguyên {resource_id} không tồn tại.")

    state = get_state()
    now = _now()
    existing = next(
        (
            i
            for i in state["incidents"]
            if i["resource_id"] == resource_id and i["status"] == INCIDENT_OPEN
        ),
        None,
    )
    if existing is not None:
        existing["description"] = description
        existing["severity"] = severity
        existing["updated_at"] = now
        if info["resource_type"] == "HUB":
            _apply_hub_incident(_hub_by_id(resource_id), existing, now)
        existing["history"].append({"at": now, "by": reported_by, "note": description})
        record_audit_log(
            state,
            reported_by or "Operator",
            "UPDATE_INCIDENT",
            f"Cập nhật sự cố {existing['incident_id']} ({resource_id}, {severity}): {description}",
            info["hub_id"],
        )
        return _result(
            True,
            f"{info['label']} đã có sự cố đang mở ({existing['incident_id']}); đã cập nhật nội dung.",
            incident=existing,
            created=False,
        )

    number = state["next_incident_number"]
    state["next_incident_number"] = number + 1
    incident = {
        "incident_id": f"INC-{number:03d}",
        "resource_id": resource_id,
        "description": description,
        "severity": severity,
        "status": INCIDENT_OPEN,
        "reported_by": reported_by,
        "created_at": now,
        "updated_at": now,
        "resolved_at": None,
        "history": [{"at": now, "by": reported_by, "note": description}],
    }
    resource = _incident_resource(state, resource_id)
    if resource is not None:
        incident["previous_status"] = resource["status"]
        if info["resource_type"] == "VEHICLE":
            from modules.sub02.service import set_vehicle_incident_blocked

            set_vehicle_incident_blocked(state, resource_id, True)
        elif info["resource_type"] == "CHARGING_POINT":
            from modules.sub04.service import set_charging_point_incident_blocked

            set_charging_point_incident_blocked(state, resource_id, True)
        elif info["resource_type"] == "PARKING_SPACE":
            from modules.sub03.service import set_parking_space_incident_blocked

            set_parking_space_incident_blocked(state, resource_id, True)
    elif info["resource_type"] == "HUB":
        _apply_hub_incident(_hub_by_id(resource_id), incident, now)

    state["incidents"].append(incident)
    record_audit_log(
        state,
        reported_by or "Operator",
        "CREATE_INCIDENT",
        f"Ghi nhận sự cố {incident['incident_id']} ({resource_id}, {severity}): {description}",
        info["hub_id"],
    )
    return _result(
        True,
        f"Đã ghi nhận sự cố {incident['incident_id']}.",
        incident=incident,
        created=True,
    )


@atomic
def emergency_stop_resource_session(
    incident_id: str,
    operator_name: str | None = None,
    safe_stop_confirmed: bool = False,
) -> dict[str, Any]:
    """End a vehicle trip only after the operator confirms it stopped safely."""
    state = get_state()
    incident = next((i for i in state["incidents"] if i["incident_id"] == incident_id), None)
    if incident is None or incident["status"] != INCIDENT_OPEN:
        return _result(False, "Không tìm thấy sự cố đang mở.")

    rid = incident["resource_id"]
    info = _resource_info(rid)
    if info is None:
        return _result(False, "Không tìm thấy tài nguyên.")

    now = _now()
    if info["resource_type"] == "VEHICLE":
        from modules.sub02.service import emergency_stop_vehicle_trip

        result = emergency_stop_vehicle_trip(
            state, rid, now, safe_stop_confirmed=safe_stop_confirmed
        )
        if not result["ok"]:
            return _result(
                False, result["message"], requires_safe_stop_confirmation=True
            )
        incident["history"].append({"at": now, "by": operator_name, "note": "Dừng khẩn cấp chuyến đi an toàn"})
        record_audit_log(state, operator_name or "Operator", "EMERGENCY_STOP", f"Dừng khẩn cấp phiên của xe {rid} ({incident_id})", info["hub_id"])
        return _result(True, f"Đã xác nhận xe {rid} dừng an toàn; xe được cách ly (UNAVAILABLE).")

    if info["resource_type"] == "CHARGING_POINT":
        return _result(
            False,
            "Trụ sạc đang có lịch được giữ nguyên. Hãy xem lịch bị ảnh hưởng và xác nhận đổi lịch tại SUB-04.",
        )

    return _result(False, "Loại tài nguyên này không có phiên đang chạy để dừng khẩn cấp.")


@atomic
def resolve_incident(incident_id: str, resolved_by: str | None = None) -> dict[str, Any]:
    state = get_state()
    incident = next(
        (i for i in state["incidents"] if i["incident_id"] == incident_id), None
    )
    if incident is None:
        return _result(False, f"Không tìm thấy sự cố {incident_id}.")
    if incident["status"] == INCIDENT_RESOLVED:
        return _result(False, f"Sự cố {incident_id} đã được giải quyết trước đó.")

    now = _now()
    rid = incident["resource_id"]
    info = _resource_info(rid)
    resource = _incident_resource(state, rid)
    if resource is not None and info is not None:
        if info["resource_type"] == "VEHICLE":
            from modules.sub02.service import set_vehicle_incident_blocked

            set_vehicle_incident_blocked(state, rid, False)
        elif info["resource_type"] == "CHARGING_POINT":
            from modules.sub04.service import set_charging_point_incident_blocked

            set_charging_point_incident_blocked(state, rid, False)
        elif info["resource_type"] == "PARKING_SPACE":
            from modules.sub03.service import set_parking_space_incident_blocked

            set_parking_space_incident_blocked(state, rid, False)
    elif info and info["resource_type"] == "HUB":
        hub = _hub_by_id(rid)
        if hub is not None and incident.get("hub_health_before"):
            hub.update(incident["hub_health_before"])

    incident["status"] = INCIDENT_RESOLVED
    incident["updated_at"] = now
    incident["resolved_at"] = now
    incident["history"].append({"at": now, "by": resolved_by, "note": "Đã giải quyết và khôi phục tài nguyên"})
    record_audit_log(
        state,
        resolved_by or "Operator",
        "RESOLVE_INCIDENT",
        f"Đóng sự cố {incident_id} và tính lại trạng thái khả dụng cho {rid}",
        info["hub_id"] if info else None,
    )
    return _result(True, f"Đã đánh dấu {incident_id} là đã giải quyết và khôi phục trạng thái phù hợp.", incident=incident)
