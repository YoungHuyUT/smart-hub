"""Shared state compatibility layer backed by the two report-aligned SQLite stores."""

from __future__ import annotations

from datetime import datetime
from functools import wraps
import os
from pathlib import Path
from threading import RLock
from threading import local
from typing import Any

from shared.sqlite_store import SQLiteStateStore

STATE_LOCK = RLock()
SANDBOX_LOCK = RLock()
_TRANSACTION = local()
MIN_OPERATING_BATTERY_LEVEL = 20


def _store_transaction(name, lock, store_getter, *, read_only=False):
    def decorate(operation):
        @wraps(operation)
        def run(*args, **kwargs):
            active = getattr(_TRANSACTION, "active", set())
            if name in active:
                return operation(*args, **kwargs)
            with lock:
                store, target = store_getter()
                with store.transaction(target, read_only=read_only):
                    active = set(getattr(_TRANSACTION, "active", set()))
                    active.add(name)
                    _TRANSACTION.active = active
                    try:
                        return operation(*args, **kwargs)
                    finally:
                        active = set(_TRANSACTION.active)
                        active.discard(name)
                        _TRANSACTION.active = active
        return run
    return decorate


def atomic(operation=None, *, read_only=False):
    """Run a SUB operation against a fresh, cross-process SQLite snapshot."""
    decorator = _store_transaction(
        "operational", STATE_LOCK, _get_operational_store, read_only=read_only
    )
    return decorator(operation) if operation is not None else decorator


def sandbox_atomic(operation=None, *, read_only=False):
    """Run a What-if operation in its own SQLite transaction and file."""
    decorator = _store_transaction(
        "sandbox", SANDBOX_LOCK, _get_simulation_store, read_only=read_only
    )
    return decorator(operation) if operation is not None else decorator


def _to_timestamp(value: Any) -> float | None:
    if isinstance(value, datetime):
        return value.timestamp()
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except (TypeError, ValueError):
        return None


def vehicle_has_active_charge(state: dict[str, Any], vehicle_id: str) -> bool:
    request_ids = {
        request["request_id"]
        for request in state.get("shared_charging_requests", [])
        if request.get("vehicle_id") == vehicle_id
    }
    return bool(request_ids) and any(
        schedule["status"] == "IN_USE" and schedule["request_id"] in request_ids
        for schedule in state.get("charging_schedules", [])
    )


def available_vehicle(state: dict[str, Any], vehicle: dict[str, Any]) -> bool:
    battery = vehicle.get("battery_level")
    return (
        vehicle["status"] == "AVAILABLE"
        and isinstance(battery, (int, float)) and not isinstance(battery, bool)
        and MIN_OPERATING_BATTERY_LEVEL <= battery <= 100
        and not vehicle.get("incident_blocked")
        and not vehicle_has_active_charge(state, vehicle["vehicle_id"])
        and not any(
            order["status"] in ("PREPARING", "TRANSITING")
            and vehicle["vehicle_id"] in order["vehicle_ids"]
            for order in state["dispatch_orders"]
        )
    )


def incoming_spaces(state: dict[str, Any], exclude_order_id: str | None = None) -> set[str]:
    holds = state.get("dispatch_space_holds", [])
    held_order_ids = {h["order_id"] for h in holds}
    held = {
        h["space_id"]
        for h in holds
        if h["status"] == "HELD" and h["order_id"] != exclude_order_id
    }
    held.update(
        sid
        for order in state["dispatch_orders"]
        if order["status"] in ("PREPARING", "TRANSITING")
        and order["order_id"] != exclude_order_id
        and order["order_id"] not in held_order_ids
        for sid in order.get("space_ids", [])
    )
    return held


def free_spaces(
    state: dict[str, Any], hub_id: str, exclude_order_id: str | None = None
) -> list[dict[str, Any]]:
    from modules.sub03.service import clean_expired_holds

    clean_expired_holds(state)
    held = {hold["space_id"] for hold in state["temporary_holds"]}
    held.update(incoming_spaces(state, exclude_order_id))
    return [
        p
        for p in state["parking_spaces"]
        if p["hub_id"] == hub_id
        and p["status"] == "AVAILABLE"
        and not p.get("incident_blocked")
        and p["space_id"] not in held
    ]


def release_vehicle_space(state: dict[str, Any], vehicle_id: str) -> None:
    for space in state["parking_spaces"]:
        if space.get("vehicle_id") == vehicle_id:
            space.pop("vehicle_id", None)
            space["status"] = "UNAVAILABLE" if space.get("incident_blocked") else "AVAILABLE"


def point_validity(point: dict[str, Any], now: datetime | None = None) -> str:
    quality = point.get("data_validity", "VALID")
    if quality != "VALID" or not point.get("data_updated_at"):
        return quality
    last_ts = _to_timestamp(point.get("data_updated_at"))
    if last_ts is None:
        return "DISCONNECTED"
    now_ts = (now or datetime.now().astimezone()).timestamp()
    return "DISCONNECTED" if (now_ts - last_ts) > 1800 else "VALID"


def point_blocked(point: dict[str, Any]) -> bool:
    return any(point.get(flag) for flag in ("incident_blocked", "allocation_blocked", "source_allocation_blocked"))


def hub_connection_validity(hub: dict[str, Any], now: datetime | None = None) -> str:
    """Evaluate the Hub connection separately from device telemetry."""
    quality = hub.get("data_validity", "VALID")
    if quality != "VALID":
        return quality
    if hub.get("data_updated_at"):
        last_ts = _to_timestamp(hub.get("data_updated_at"))
        if last_ts is None:
            return "DISCONNECTED"
        now_ts = (now or datetime.now().astimezone()).timestamp()
        if (now_ts - last_ts) > 1800:
            return "STALE"
    return "VALID"


def hub_validity(
    state: dict[str, Any], hub: dict[str, Any], now: datetime | None = None
) -> str:
    direct = hub_connection_validity(hub, now)
    if direct != "VALID":
        return direct
    points = [p for p in state.get("charging_points", []) if p.get("hub_id") == hub["hub_id"]]
    point_states = {point_validity(p, now) for p in points}
    if "DISCONNECTED" in point_states:
        return "DISCONNECTED"
    if "STALE" in point_states:
        return "STALE"
    return "VALID"


def record_audit_log(
    state: dict[str, Any],
    actor: str,
    action: str,
    details: str,
    hub_id: str | None = None,
) -> dict[str, Any]:
    """Append an operational audit log entry (SUB-05 / NFR 3.1.5 Auditability)."""
    logs = state.setdefault("audit_logs", [])
    entry = {
        "log_id": f"LOG-{len(logs) + 1:04d}",
        "timestamp": datetime.now().astimezone().isoformat(timespec="seconds"),
        "actor": actor or "SYSTEM",
        "action": action,
        "hub_id": hub_id,
        "details": details,
    }
    logs.append(entry)
    if len(logs) > 250:
        del logs[:-250]
    return entry


_STORE: dict[str, Any] | None = None
_SANDBOX_STORE: dict[str, Any] | None = None

HUB_SEEDS = [
    ("HUB-01", "Trạm Ga Metro ĐHQG", "Ga Metro ĐHQG", 16),
    ("HUB-02", "Trạm KTX Khu A", "Khu ký túc xá", 18),
    ("HUB-03", "Trạm ĐH Bách Khoa (CS2)", "Khuôn viên Bách Khoa", 17),
    ("HUB-04", "Trạm ĐH Công nghệ Thông tin (UIT)", "Khuôn viên UIT", 15),
    ("HUB-05", "Trạm KTX Khu B", "Khu dịch vụ trung tâm", 20),
]

# Fixed demo parking inventory: each Hub has 9–14 free spaces, with the
# remaining bays assigned to reserved, occupied, or unavailable states.
HUB_PARKING_PROFILES = {
    "HUB-01": {"AVAILABLE": 10, "RESERVED": 2, "IN_USE": 3, "UNAVAILABLE": 1},
    "HUB-02": {"AVAILABLE": 12, "RESERVED": 2, "IN_USE": 3, "UNAVAILABLE": 1},
    "HUB-03": {"AVAILABLE": 11, "RESERVED": 3, "IN_USE": 2, "UNAVAILABLE": 1},
    "HUB-04": {"AVAILABLE": 9, "RESERVED": 3, "IN_USE": 2, "UNAVAILABLE": 1},
    "HUB-05": {"AVAILABLE": 14, "RESERVED": 2, "IN_USE": 3, "UNAVAILABLE": 1},
}


def _seed_data() -> dict[str, Any]:
    hubs = []
    for hub_id, name, address, parking_capacity in HUB_SEEDS:
        hubs.append(
            {
                "hub_id": hub_id,
                "name": name,
                "address": address,
                "reservation_capacity": 10,
                "reserved_slot_count": 0,
                "parking_capacity": parking_capacity,
            }
        )

    vehicles = []
    # Realistic heterogeneous fleet distribution across 5 Hubs (Submission 2 Hình 50 & Hình 55):
    # - HUB-01 (Metro): 6/10 available
    # - HUB-02 (Dorm A): 6/10 available
    # - HUB-03 (HCMUT): 8/10 available (high vehicle supply)
    # - HUB-04 (UIT): 0/10 available (out of shared vehicles -> filtered by 'Còn xe')
    # - HUB-05 (Central/Dorm B): 2/10 available ('Sắp hết xe')
    hub_vehicle_statuses = {
        "HUB-01": [
            "AVAILABLE", "AVAILABLE", "AVAILABLE", "AVAILABLE", "AVAILABLE",
            "AVAILABLE", "IN_USE", "IN_USE", "CHARGING", "UNAVAILABLE",
        ],
        "HUB-02": [
            "AVAILABLE", "AVAILABLE", "AVAILABLE", "AVAILABLE", "AVAILABLE",
            "AVAILABLE", "IN_USE", "IN_USE", "CHARGING", "UNAVAILABLE",
        ],
        "HUB-03": [
            "AVAILABLE", "AVAILABLE", "AVAILABLE", "AVAILABLE", "AVAILABLE",
            "AVAILABLE", "AVAILABLE", "AVAILABLE", "IN_USE", "CHARGING",
        ],
        "HUB-04": [
            "IN_USE", "IN_USE", "IN_USE", "IN_USE", "IN_USE",
            "IN_USE", "IN_USE", "CHARGING", "CHARGING", "UNAVAILABLE",
        ],
        "HUB-05": [
            "AVAILABLE", "AVAILABLE", "IN_USE", "IN_USE", "IN_USE",
            "IN_USE", "IN_USE", "CHARGING", "CHARGING", "UNAVAILABLE",
        ],
    }
    battery_values = [95, 88, 82, 76, 69, 61, 54, 43, 32, 18]
    for hub_index, (hub_id, _, _, _) in enumerate(HUB_SEEDS):
        v_statuses = hub_vehicle_statuses[hub_id]
        for local_index in range(10):
            number = hub_index * 10 + local_index + 1
            vehicle_type = "ELECTRIC_BICYCLE" if local_index % 2 == 0 else "ELECTRIC_MOTORCYCLE"
            vehicles.append(
                {
                    "vehicle_id": f"EV-{number:03d}",
                    "hub_id": hub_id,
                    "vehicle_type": vehicle_type,
                    "battery_level": battery_values[local_index],
                    "status": v_statuses[local_index],
                }
            )

    # Keep the local demo lots fixed and small; these counts are not GBFS data.
    parking_spaces = []
    for hub_index, (hub_id, _, _, capacity) in enumerate(HUB_SEEDS):
        profile = HUB_PARKING_PROFILES[hub_id]
        status_queue = [
            status
            for status in ("AVAILABLE", "RESERVED", "IN_USE", "UNAVAILABLE")
            for _ in range(profile[status])
        ]
        avail_veh_ids = [
            v["vehicle_id"]
            for v in vehicles
            if v["hub_id"] == hub_id and v["status"] == "AVAILABLE"
        ]
        linked_idx = 0
        for local_index in range(capacity):
            number = hub_index * 100 + local_index + 1
            space_record: dict[str, Any] = {
                "space_id": f"PS-{number:03d}",
                "hub_id": hub_id,
                "has_charger": local_index % 3 == 0,
                "status": status_queue[local_index],
            }
            if space_record["status"] == "IN_USE":
                # Link up to 2 parked AVAILABLE vehicles so pickup/dispatch frees origin hub stall cleanly
                if linked_idx < min(2, len(avail_veh_ids)):
                    space_record["vehicle_id"] = avail_veh_ids[linked_idx]
                    linked_idx += 1
            parking_spaces.append(space_record)

    # Charging point availability per Hub:
    # - HUB-01: 2/4 free | HUB-02: 3/4 free | HUB-03: 3/4 free
    # - HUB-04: 1/4 free | HUB-05: 0/4 free (all busy/faulty -> filtered by 'Có cổng sạc')
    hub_charger_statuses = {
        "HUB-01": ["AVAILABLE", "AVAILABLE", "IN_USE", "UNAVAILABLE"],
        "HUB-02": ["AVAILABLE", "AVAILABLE", "AVAILABLE", "IN_USE"],
        "HUB-03": ["AVAILABLE", "AVAILABLE", "AVAILABLE", "IN_USE"],
        "HUB-04": ["AVAILABLE", "IN_USE", "IN_USE", "UNAVAILABLE"],
        "HUB-05": ["IN_USE", "IN_USE", "IN_USE", "UNAVAILABLE"],
    }
    charging_points = []
    for hub_index, (hub_id, _, _, _) in enumerate(HUB_SEEDS):
        cp_statuses = hub_charger_statuses[hub_id]
        for local_index in range(4):
            number = hub_index * 4 + local_index + 1
            charging_points.append(
                {
                    "charging_point_id": f"CP-{number:03d}",
                    "hub_id": hub_id,
                    "status": cp_statuses[local_index],
                    "power_kw": 7.0 if local_index % 2 == 0 else 3.5,
                }
            )

    return {
        "hubs": hubs,
        "vehicles": vehicles,
        "reservations": [],
        "trips": [],
        "parking_spaces": parking_spaces,
        "parking_reservations": [],
        "temporary_holds": [],
        "charging_points": charging_points,
        "charging_requests": [],        # Private EV (SUB-03 -> SUB-04)
        "shared_charging_requests": [], # Shared EV (SUB-02 -> SUB-04)
        "charging_schedules": [],
        "dispatch_orders": [],
        "dispatch_space_holds": [],
        "incidents": [],
        "audit_logs": [],
        "simulation_history": [],
        "_parking_capacity_migration": 2,
        "next_trip_number": 1,
        "next_parking_reservation_number": 1,
        "next_charging_request_number": 1,
        "next_charging_schedule_number": 1,
        "next_dispatch_number": 1,
        "next_incident_number": 1,
    }


def data_directory() -> Path:
    configured = os.getenv("EMOBILITY_DATA_DIR")
    return Path(configured).expanduser() if configured else Path(__file__).resolve().parents[1] / "data"


def _empty_sandbox() -> dict[str, Any]:
    return {"sessions": [], "results": [], "next_session_number": 1}


_OPERATIONAL_STORE = SQLiteStateStore(
    data_directory() / "operational_emobility.sqlite", _seed_data, "operational_state"
)
_SIMULATION_STORE = SQLiteStateStore(
    data_directory() / "simulation_sandbox.sqlite", _empty_sandbox, "simulation_state"
)


def _get_operational_store():
    global _STORE
    if _STORE is None:
        _STORE = {}
    return _OPERATIONAL_STORE, _STORE


def _get_simulation_store():
    global _SANDBOX_STORE
    if _SANDBOX_STORE is None:
        _SANDBOX_STORE = {}
    return _SIMULATION_STORE, _SANDBOX_STORE


def get_state() -> dict[str, Any]:
    """Return current operational state, refreshing it from SQLite between calls."""
    global _STORE
    if _STORE is None:
        _STORE = {}
    if "operational" in getattr(_TRANSACTION, "active", set()):
        return _STORE
    with STATE_LOCK:
        _OPERATIONAL_STORE.load_into(_STORE)
        return _STORE


def get_sandbox_store() -> dict[str, Any]:
    """Return current What-if data, refreshed from its isolated SQLite file."""
    global _SANDBOX_STORE
    if _SANDBOX_STORE is None:
        _SANDBOX_STORE = {}
    if "sandbox" in getattr(_TRANSACTION, "active", set()):
        return _SANDBOX_STORE
    with SANDBOX_LOCK:
        _SIMULATION_STORE.load_into(_SANDBOX_STORE)
        return _SANDBOX_STORE


@atomic
def ensure_demo_parking_capacity() -> None:
    """Migrate each existing Hub to its small fixed demo parking inventory once."""
    state = get_state()
    if state.get("_parking_capacity_migration") == 2:
        return

    profiles = HUB_PARKING_PROFILES
    spaces = state.setdefault("parking_spaces", [])
    archived = state.setdefault("retired_parking_spaces", [])
    numeric_ids = []
    for space in [*spaces, *archived]:
        try:
            numeric_ids.append(int(str(space.get("space_id", "")).removeprefix("PS-")))
        except ValueError:
            continue
    next_id = max(numeric_ids, default=0) + 1

    protected_ids = {
        str(record.get("space_id"))
        for collection in ("temporary_holds", "parking_reservations", "dispatch_space_holds")
        for record in state.get(collection, [])
        if record.get("space_id")
        and (
            collection == "temporary_holds"
            or record.get("status") in {"RESERVED", "IN_USE", "HELD"}
        )
    }
    for order in state.get("dispatch_orders", []):
        if order.get("status") in {"PREPARING", "TRANSITING"}:
            protected_ids.update(str(space_id) for space_id in order.get("space_ids", []))
    for trip in state.get("trips", []):
        if trip.get("is_active"):
            protected_ids.update(
                str(trip[key]) for key in ("space_id", "parking_space_id") if trip.get(key)
            )
    # Keep vehicle-linked stalls so the existing pickup/release workflow can
    # still find the stall associated with an available vehicle.
    protected_ids.update(str(space["space_id"]) for space in spaces if space.get("vehicle_id"))

    current_hub_ids = {hub["hub_id"] for hub in state.get("hubs", [])}
    retained: list[dict[str, Any]] = [
        space for space in spaces if space.get("hub_id") not in current_hub_ids
    ]
    archived_by_id = {str(space.get("space_id")): space for space in archived}
    for hub in state.get("hubs", []):
        hub_id = hub["hub_id"]
        current = [space for space in spaces if space.get("hub_id") == hub_id]
        goals = dict(profiles.get(hub_id, {"AVAILABLE": 7, "RESERVED": 1, "IN_USE": 1, "UNAVAILABLE": 1}))
        desired_total = sum(goals.values())
        protected = [space for space in current if str(space.get("space_id")) in protected_ids]
        ordinary = sorted(
            (space for space in current if space not in protected),
            key=lambda space: str(space.get("space_id", "")),
        )
        target = max(desired_total, len(protected))
        selected = protected + ordinary[:max(0, target - len(protected))]
        while len(selected) < target:
            selected.append({
                "space_id": f"PS-{next_id:05d}",
                "hub_id": hub_id,
                "has_charger": len(selected) % 3 == 0,
                "status": "AVAILABLE",
            })
            next_id += 1

        preserved_status: dict[str, str] = {}
        for space in protected:
            status = space.get("status")
            # Active and vehicle-linked slots remain occupied/reserved and
            # cannot be counted as free in the fixed profile.
            preserved_status[str(space["space_id"])] = (
                status if status in {"IN_USE", "UNAVAILABLE"} else "RESERVED"
            )
        protected_counts = {
            status: sum(value == status for value in preserved_status.values())
            for status in ("AVAILABLE", "RESERVED", "IN_USE", "UNAVAILABLE")
        }
        for status in ("RESERVED", "IN_USE", "UNAVAILABLE"):
            goals[status] = max(goals.get(status, 0), protected_counts[status])
        target = max(target, sum(goals.values()))
        while len(selected) < target:
            selected.append({
                "space_id": f"PS-{next_id:05d}",
                "hub_id": hub_id,
                "has_charger": len(selected) % 3 == 0,
                "status": "AVAILABLE",
            })
            next_id += 1
        goals["IN_USE"] += target - sum(goals.values())
        status_queue = [
            status
            for status in ("AVAILABLE", "RESERVED", "IN_USE", "UNAVAILABLE")
            for _ in range(max(0, goals.get(status, 0) - protected_counts[status]))
        ]
        status_iter = iter(status_queue)
        for space in selected:
            space["hub_id"] = hub_id
            space["retired"] = False
            if str(space.get("space_id")) in preserved_status:
                space["status"] = preserved_status[str(space["space_id"])]
            else:
                space["status"] = next(status_iter, "IN_USE")
                space.pop("vehicle_id", None)
            retained.append(space)

        selected_ids = {str(space.get("space_id")) for space in selected}
        for space in current:
            if str(space.get("space_id")) not in selected_ids:
                archived_by_id[str(space.get("space_id"))] = {**space, "retired": True}
        hub["parking_capacity"] = target

    archived[:] = list(archived_by_id.values())
    state["parking_spaces"] = retained
    state["_parking_capacity_migration"] = 2


def reset_state() -> dict[str, Any]:
    """Reset both persistent stores to their seeded demo state (primarily for tests)."""
    global _STORE, _SANDBOX_STORE
    with STATE_LOCK:
        _STORE = _seed_data()
        _OPERATIONAL_STORE.save(_STORE)
    with SANDBOX_LOCK:
        _SANDBOX_STORE = _empty_sandbox()
        _SIMULATION_STORE.save(_SANDBOX_STORE)
    return _STORE
