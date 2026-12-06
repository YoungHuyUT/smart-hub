"""SUB-02 business logic: Vehicle Trip Lifecycle (UC-04 & UC-05)."""

from __future__ import annotations

from datetime import datetime
import logging
from typing import Any

from modules.sub01 import service as sub01_service
from shared.constants import (
    PARKING_AVAILABLE,
    RESERVATION_CONSUMED,
    RESERVATION_PENDING,
    VEHICLE_AVAILABLE,
    VEHICLE_CHARGING,
    VEHICLE_IN_USE,
    VEHICLE_TRANSITING,
    VEHICLE_UNAVAILABLE,
)
from shared.state import (
    MIN_OPERATING_BATTERY_LEVEL,
    atomic,
    available_vehicle,
    free_spaces,
    get_state,
)

def _now() -> datetime:
    return datetime.now().astimezone()


def _find_vehicle(state: dict[str, Any], vehicle_id: str) -> dict[str, Any] | None:
    return next((v for v in state["vehicles"] if v["vehicle_id"] == vehicle_id), None)


def _find_hub(state: dict[str, Any], hub_id: str) -> dict[str, Any] | None:
    return next((h for h in state["hubs"] if h["hub_id"] == hub_id), None)


def _find_trip(state: dict[str, Any], trip_id: str) -> dict[str, Any] | None:
    return next((t for t in state["trips"] if t["trip_id"] == trip_id), None)


def _available_parking_count(state: dict[str, Any], hub_id: str) -> int:
    return len(free_spaces(state, hub_id))


def _notify_sub05_incident(
    vehicle_id: str, description: str, reported_by: str, severity: str = "MEDIUM"
) -> str:
    from modules.sub05.service import create_or_update_incident

    result = create_or_update_incident(
        resource_id=vehicle_id,
        description=description,
        severity=severity,
        reported_by=reported_by,
    )
    if not result.get("ok"):
        raise ValueError(result.get("message", "Không thể ghi nhận sự cố."))
    return str(result["message"])


def _create_low_battery_charging_request(
    state: dict[str, Any], vehicle: dict[str, Any], now_iso: str
) -> dict[str, Any]:
    """Send low-battery shared EV charging need to SUB-04."""
    from modules.sub04 import service as charging_service

    return charging_service.receive_shared_vehicle_charging_need(
        state,
        vehicle_id=vehicle["vehicle_id"],
        battery_level=vehicle["battery_level"],
    )


# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------

def get_active_trip(state: dict[str, Any], student_id: str) -> dict[str, Any] | None:
    """Return the currently active trip for a student, if any."""
    return next(
        (t for t in state["trips"] if t["student_id"] == student_id and t["is_active"]),
        None,
    )


def get_student_trips(state: dict[str, Any], student_id: str) -> list[dict[str, Any]]:
    """Return all trips of a student, newest first."""
    trips = [t for t in state["trips"] if t["student_id"] == student_id]
    return sorted(trips, key=lambda item: item["start_time"], reverse=True)


def get_available_vehicles_at_hub(state: dict[str, Any], hub_id: str) -> list[dict[str, Any]]:
    """Return AVAILABLE vehicles currently parked at a Hub."""
    vehicles = [
        v
        for v in state["vehicles"]
        if v["hub_id"] == hub_id and available_vehicle(state, v)
    ]
    return sorted(vehicles, key=lambda v: v["battery_level"], reverse=True)


# ---------------------------------------------------------------------------
# UC-04: Pick Up Shared Vehicle
# ---------------------------------------------------------------------------

@atomic
def pickup_vehicle(
    state: dict[str, Any],
    student_id: str,
    reservation_id: str,
    vehicle_id: str,
    pickup_code: str | None = None,
    now: datetime | None = None,
    unlock_confirmed: bool = True,
) -> dict[str, Any]:
    """Validate reservation & vehicle, consume reservation via SUB-01, start trip."""
    current_time = now or _now()
    sub01_service.expire_pending_reservations(state, current_time)

    reservation = next(
        (r for r in state["reservations"] if r["reservation_id"] == reservation_id),
        None,
    )
    if reservation is None:
        return {"ok": False, "status": "RESERVATION_NOT_FOUND", "message": "Không tìm thấy đơn đặt chỗ."}
    if reservation["student_id"] != student_id:
        return {"ok": False, "status": "NOT_RESERVATION_OWNER", "message": "Đơn đặt chỗ không thuộc tài khoản hiện tại."}

    # Idempotent replay check: same student + reservation + vehicle already picked up
    existing_trip = next(
        (
            t
            for t in state["trips"]
            if t["reservation_id"] == reservation_id
            and t["student_id"] == student_id
            and t["vehicle_id"] == vehicle_id
        ),
        None,
    )
    if reservation["status"] == RESERVATION_CONSUMED and existing_trip is not None:
        return {
            "ok": True,
            "status": "SUCCESS",
            "message": f"Yêu cầu nhận xe đã được ghi nhận trước đó (Chuyến {existing_trip['trip_id']}).",
            "trip": existing_trip,
        }

    if get_active_trip(state, student_id) is not None:
        return {
            "ok": False,
            "status": "ACTIVE_TRIP_EXISTS",
            "message": "Bạn đang có một chuyến đi chưa kết thúc. Vui lòng trả xe trước khi nhận xe mới.",
        }

    if reservation["status"] != RESERVATION_PENDING:
        return {
            "ok": False,
            "status": "RESERVATION_NOT_PENDING",
            "message": reservation.get("cancellation_reason")
            or f"Đơn đặt chỗ không ở trạng thái PENDING (hiện tại: {reservation['status']}).",
        }
    if not pickup_code or str(pickup_code).strip() != reservation["pickup_code"]:
        return {"ok": False, "status": "INVALID_PICKUP_CODE", "message": "Mã pickup code không khớp."}

    vehicle = _find_vehicle(state, vehicle_id)
    if vehicle is None:
        return {"ok": False, "status": "VEHICLE_NOT_FOUND", "message": f"Không tìm thấy xe {vehicle_id}."}
    if vehicle["hub_id"] != reservation["hub_id"]:
        return {
            "ok": False,
            "status": "VEHICLE_AT_ANOTHER_HUB",
            "message": f"Xe {vehicle_id} đang ở {vehicle['hub_id']}, không khớp Hub đặt chỗ ({reservation['hub_id']}).",
        }
    if not available_vehicle(state, vehicle):
        return {
            "ok": False,
            "status": "VEHICLE_NOT_AVAILABLE",
            "message": f"Xe {vehicle_id} không khả dụng (trạng thái: {vehicle['status']}).",
        }
    if vehicle["battery_level"] < MIN_OPERATING_BATTERY_LEVEL:
        return {
            "ok": False,
            "status": "LOW_BATTERY",
            "message": f"Xe {vehicle_id} có mức pin {vehicle['battery_level']}% (< {MIN_OPERATING_BATTERY_LEVEL}%), không đủ điều kiện vận hành.",
        }
    if not unlock_confirmed:
        return {
            "ok": False,
            "status": "UNLOCK_FAILED",
            "message": "Khóa xe chưa xác nhận mở. Reservation vẫn còn hiệu lực để thử xe khác.",
        }

    consumed, consume_msg = sub01_service.consume_reservation(state, reservation_id, current_time)
    if not consumed:
        return {"ok": False, "status": "CONSUME_FAILED", "message": consume_msg}

    now_iso = current_time.isoformat(timespec="seconds")
    from modules.sub03.service import release_vehicle_space

    release_vehicle_space(state, vehicle_id)
    vehicle["status"] = VEHICLE_IN_USE

    trip_num = state["next_trip_number"]
    state["next_trip_number"] = trip_num + 1
    trip = {
        "trip_id": f"TRP-{trip_num:04d}",
        "reservation_id": reservation_id,
        "student_id": student_id,
        "vehicle_id": vehicle_id,
        "origin_hub_id": reservation["hub_id"],
        "destination_hub_id": None,
        "start_time": now_iso,
        "end_time": None,
        "start_battery_level": vehicle["battery_level"],
        "end_battery_level": None,
        "is_active": True,
    }
    state["trips"].append(trip)

    return {
        "ok": True,
        "status": "SUCCESS",
        "message": f"Mở khóa thành công! Bắt đầu chuyến đi {trip['trip_id']} với xe {vehicle_id}.",
        "trip": trip,
    }


@atomic
def report_defective_vehicle_at_pickup(
    state: dict[str, Any],
    student_id: str,
    reservation_id: str,
    vehicle_id: str,
    issue_desc: str,
) -> dict[str, Any]:
    """Mark vehicle UNAVAILABLE, notify SUB-05, and keep reservation PENDING (UC-04 A1)."""
    issue_desc = (issue_desc or "").strip()
    if not issue_desc:
        return {"ok": False, "message": "Vui lòng chọn hoặc nhập mô tả sự cố của phương tiện."}

    sub01_service.expire_pending_reservations(state)
    reservation = next(
        (r for r in state["reservations"] if r["reservation_id"] == reservation_id),
        None,
    )
    if reservation is None or reservation["student_id"] != student_id:
        return {"ok": False, "message": "Đơn đặt chỗ không hợp lệ hoặc không thuộc tài khoản hiện tại."}
    if reservation["status"] != RESERVATION_PENDING:
        return {"ok": False, "message": "Đơn đặt chỗ không còn ở trạng thái PENDING."}

    vehicle = _find_vehicle(state, vehicle_id)
    if vehicle is None or vehicle["hub_id"] != reservation["hub_id"]:
        return {"ok": False, "message": "Phương tiện không tồn tại tại Hub của đơn đặt chỗ."}
    if vehicle["status"] == VEHICLE_IN_USE:
        return {"ok": False, "message": f"Xe {vehicle_id} đang trong chuyến đi khác, không thể báo lỗi tại bãi."}

    try:
        inc_msg = _notify_sub05_incident(vehicle_id, f"[Tại bãi Pickup] {issue_desc}", reported_by=student_id)
    except Exception:
        logging.getLogger(__name__).exception("Could not record pickup incident for %s", vehicle_id)
        return {"ok": False, "message": "Chưa ghi nhận được sự cố. Phiếu đặt xe vẫn còn hiệu lực."}
    vehicle["incident_blocked"] = True
    vehicle["status"] = VEHICLE_UNAVAILABLE

    remaining = len(get_available_vehicles_at_hub(state, reservation["hub_id"]))
    replacement_note = (
        f"Hiện trạm còn {remaining} xe khả dụng để bạn chọn thay thế."
        if remaining > 0
        else "Hiện trạm không còn xe khả dụng thay thế; bạn có thể hủy đơn đặt chỗ miễn phí."
    )
    return {
        "ok": True,
        "remaining_vehicles": remaining,
        "message": (
            f"Đã cô lập xe {vehicle_id} (UNAVAILABLE) và giữ nguyên đơn {reservation_id}. "
            f"{replacement_note} {inc_msg}"
        ).strip(),
    }


# ---------------------------------------------------------------------------
# UC-05: Return Shared Vehicle
# ---------------------------------------------------------------------------

def _return_destination_full(state, hub):
    suggested = []
    for alternative in state["hubs"]:
        if alternative["hub_id"] == hub["hub_id"]:
            continue
        count = len(free_spaces(state, alternative["hub_id"]))
        if count:
            suggested.append({"hub_id": alternative["hub_id"], "name": alternative["name"], "free_spaces": count})
    hint = ", ".join(f"{row['name']} ({row['free_spaces']} chỗ)" for row in suggested)
    message = f"{hub['name']} đã hết chỗ đỗ trống."
    message += f" Gợi ý: {hint}." if hint else " Các Hub còn lại cũng đã hết chỗ."
    return {"ok": False, "status": "DESTINATION_HUB_FULL", "suggested_hubs": suggested, "message": message}


def _return_needs_reconciliation(pending, message):
    pending["reason"] = message
    return {
        "ok": False,
        "status": "RETURN_RECONCILIATION_REQUIRED",
        "message": f"Đã nhận xác nhận khóa xe tại {pending['hub_id']}. {message} Hãy thử đối soát trên cùng chuyến.",
    }


@atomic
def return_vehicle(
    state: dict[str, Any],
    student_id: str,
    trip_id: str,
    destination_hub_id: str,
    final_battery: int,
    now: datetime | None = None,
    fault_description: str | None = None,
    device_lock_confirmed: bool = True,
) -> dict[str, Any]:
    """Finish an acknowledged return, or keep its destination and bay for reconciliation."""
    trip = _find_trip(state, trip_id)
    if trip is None:
        return {"ok": False, "status": "ACTIVE_TRIP_NOT_FOUND", "message": "Không tìm thấy chuyến đi."}
    if trip["student_id"] != student_id:
        return {"ok": False, "status": "NOT_TRIP_OWNER", "message": "Chuyến đi không thuộc tài khoản hiện tại."}

    fault_text = (fault_description or "").strip()
    vehicle = _find_vehicle(state, trip["vehicle_id"])
    if vehicle is None:
        return {"ok": False, "status": "VEHICLE_NOT_FOUND", "message": "Không tìm thấy phương tiện của chuyến đi."}

    if not trip["is_active"]:
        previous = trip.get("return_result")
        if previous and (
            trip["destination_hub_id"] == destination_hub_id
            and trip["end_battery_level"] == final_battery
            and previous["fault_description"] == fault_text
        ):
            request = next(
                (r for r in state.get("shared_charging_requests", [])
                 if r["request_id"] == previous.get("charging_request_id")),
                None,
            )
            return {"ok": True, "status": previous["status"], "message": previous["message"],
                    "trip": trip, "vehicle": vehicle, "charging_request": request}
        return {"ok": False, "status": "ACTIVE_TRIP_NOT_FOUND", "message": "Chuyến đi này đã kết thúc trước đó."}

    pending = trip.get("return_reconciliation")
    if pending is not None and (pending["hub_id"], pending["battery"], pending["fault_description"]) != (
        destination_hub_id, final_battery, fault_text
    ):
        return _return_needs_reconciliation(pending, "Thông tin gửi lại khác thông tin bàn giao ban đầu.")

    dest_hub = _find_hub(state, destination_hub_id)
    if dest_hub is None:
        if pending is not None:
            return _return_needs_reconciliation(pending, "Chưa tìm thấy dữ liệu Hub đích.")
        return {"ok": False, "status": "HUB_NOT_FOUND", "message": "Không tìm thấy Hub đích."}

    if pending is None:
        if (isinstance(final_battery, bool) or not isinstance(final_battery, (int, float))
                or not 0 <= final_battery <= 100):
            return {"ok": False, "status": "INVALID_BATTERY", "message": "Mức pin phải nằm trong khoảng 0–100%."}
        if not free_spaces(state, destination_hub_id):
            return _return_destination_full(state, dest_hub)
        if not device_lock_confirmed:
            return {
                "ok": False, "status": "LOCK_FAILED",
                "message": "Khóa xe chưa xác nhận đóng. Chuyến đi vẫn hoạt động và sức chứa Hub không thay đổi.",
            }
        pending = {
            "hub_id": destination_hub_id, "battery": final_battery, "fault_description": fault_text,
            "locked_at": (now or _now()).isoformat(timespec="seconds"),
        }
        trip["return_reconciliation"] = pending

    from modules.sub03.service import park_vehicle

    try:
        if not pending.get("space_id"):
            parked_space = park_vehicle(state, destination_hub_id, vehicle["vehicle_id"])
            if parked_space is None:
                return _return_needs_reconciliation(pending, "Chưa ghi nhận được ô đỗ tại Hub đích.")
            pending["space_id"] = parked_space["space_id"]
        vehicle["hub_id"] = destination_hub_id
        vehicle["battery_level"] = final_battery

        if fault_text and not pending.get("incident_recorded"):
            _notify_sub05_incident(vehicle["vehicle_id"], f"[Khi trả xe] {fault_text}", reported_by=student_id)
            vehicle["incident_blocked"] = True
            pending["incident_recorded"] = True

        charging_request = None
        if final_battery < MIN_OPERATING_BATTERY_LEVEL:
            charging_request = _create_low_battery_charging_request(state, vehicle, pending["locked_at"])
    except Exception:
        logging.getLogger(__name__).exception("Return handoff failed for %s", trip_id)
        return _return_needs_reconciliation(pending, "Chưa hoàn tất ghi nhận bàn giao.")

    if vehicle.get("incident_blocked"):
        vehicle["status"] = VEHICLE_UNAVAILABLE
        result_status = "RETURNED_FAULTY_AND_LOW_BATTERY" if charging_request else "RETURNED_FAULTY"
    elif charging_request:
        vehicle["status"] = VEHICLE_CHARGING
        result_status = "BATTERY_CRITICAL_ROUTED_TO_CHARGING"
    else:
        vehicle["status"] = VEHICLE_AVAILABLE
        result_status = "SUCCESS"

    message = (
        f"Trả xe thành công! Đã đóng chuyến đi {trip_id}. "
        f"Xe {vehicle['vehicle_id']} đỗ tại ô {pending['space_id']} ({dest_hub['name']}) · {vehicle['status']}."
    )
    if charging_request:
        message += f" Đã ghi nhận nhu cầu sạc {charging_request['request_id']} (pin {final_battery:g}%)."
    trip.update(
        destination_hub_id=destination_hub_id, returned_space_id=pending["space_id"],
        end_time=pending["locked_at"], end_battery_level=final_battery, is_active=False,
        return_result={"status": result_status, "message": message, "fault_description": fault_text,
                       "charging_request_id": charging_request["request_id"] if charging_request else None},
    )
    trip.pop("return_reconciliation")
    return {"ok": True, "status": result_status, "message": message,
            "trip": trip, "vehicle": vehicle, "charging_request": charging_request}


@atomic
def report_defective_vehicle_at_return(
    state: dict[str, Any],
    student_id: str,
    trip_id: str,
    issue_desc: str,
) -> dict[str, Any]:
    """Mark vehicle UNAVAILABLE after return and report incident to SUB-05."""
    issue_desc = (issue_desc or "").strip()
    if not issue_desc:
        return {"ok": False, "message": "Vui lòng nhập mô tả sự cố."}

    trip = _find_trip(state, trip_id)
    if trip is None:
        return {"ok": False, "message": "Không tìm thấy chuyến đi."}
    if trip["student_id"] != student_id:
        return {"ok": False, "message": "Chuyến đi không thuộc tài khoản hiện tại."}

    if trip["is_active"]:
        return {"ok": False, "message": "Chuyến đi chưa kết thúc. Hãy dùng luồng báo sự cố giữa đường."}

    vehicle = _find_vehicle(state, trip["vehicle_id"])
    if vehicle is None:
        return {"ok": False, "message": "Không tìm thấy phương tiện."}

    try:
        inc_msg = _notify_sub05_incident(
            vehicle["vehicle_id"], f"[Sau trả xe] {issue_desc}", reported_by=student_id
        )
    except Exception:
        logging.getLogger(__name__).exception("Could not record post-return incident for %s", trip_id)
        return {"ok": False, "message": "Chưa ghi nhận được sự cố. Hãy thử gửi lại."}
    vehicle["incident_blocked"] = True
    if vehicle["status"] != VEHICLE_IN_USE:
        vehicle["status"] = VEHICLE_UNAVAILABLE
    return {
        "ok": True,
        "message": f"Đã ghi nhận xe {vehicle['vehicle_id']} hỏng (UNAVAILABLE). {inc_msg}".strip(),
    }


# ---------------------------------------------------------------------------
# Cross-SUB Contract for SUB-05 (Redistribution) & SUB-04 (Charging Finish)
# ---------------------------------------------------------------------------

@atomic
def relocate_vehicle(
    vehicle_id: str, target_hub_id: str, order_id=None, space_id=None, *, state=None
) -> dict[str, Any]:
    """Move a vehicle on the supplied state, which SUB-05 stages before committing."""
    state = get_state() if state is None else state
    vehicle = _find_vehicle(state, vehicle_id)
    if vehicle is None:
        return {"ok": False, "message": f"Không tìm thấy xe {vehicle_id}."}
    if _find_hub(state, target_hub_id) is None:
        return {"ok": False, "message": f"Không tìm thấy Hub đích {target_hub_id}."}
    own_dispatch = order_id and any(
        order["order_id"] == order_id and order["status"] == "TRANSITING"
        and order["target_hub_id"] == target_hub_id and vehicle_id in order["vehicle_ids"]
        for order in state["dispatch_orders"]
    )
    allowed_status = vehicle["status"] == VEHICLE_AVAILABLE or (
        own_dispatch and vehicle["status"] == VEHICLE_TRANSITING
    )
    if not allowed_status or vehicle.get("incident_blocked"):
        return {
            "ok": False,
            "message": f"Xe {vehicle_id} đang ở trạng thái {vehicle['status']}, không thể điều chuyển.",
        }

    from modules.sub03.service import (
        occupy_dispatch_space,
        park_vehicle,
        release_vehicle_space,
    )

    try:
        target_space = (
            occupy_dispatch_space(state, order_id, space_id, vehicle_id)
            if order_id and space_id
            else park_vehicle(state, target_hub_id, vehicle_id)
        )
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    if target_space is None:
        return {"ok": False, "message": "Hub đích hết chỗ."}
    release_vehicle_space(state, vehicle_id, exclude_space_id=target_space["space_id"])
    vehicle["hub_id"] = target_hub_id
    vehicle["status"] = VEHICLE_AVAILABLE
    return {"ok": True, "message": f"Đã chuyển xe {vehicle_id} sang {target_hub_id}."}


@atomic
def mark_vehicle_dispatched(state, vehicle_id):
    from modules.sub03.service import release_vehicle_space

    vehicle = _find_vehicle(state, vehicle_id)
    release_vehicle_space(state, vehicle_id)
    vehicle["status"] = VEHICLE_TRANSITING


@atomic
def finish_vehicle_charging(state: dict[str, Any], vehicle_id: str, battery: int) -> None:
    vehicle = _find_vehicle(state, vehicle_id)
    if vehicle is None or vehicle["status"] == VEHICLE_IN_USE:
        raise ValueError("Xe không thể kết thúc sạc tại thời điểm này.")
    vehicle["battery_level"] = int(battery)
    if vehicle.get("incident_blocked"):
        vehicle["status"] = VEHICLE_UNAVAILABLE
    elif vehicle["battery_level"] < MIN_OPERATING_BATTERY_LEVEL:
        vehicle["status"] = VEHICLE_CHARGING
    else:
        vehicle["status"] = VEHICLE_AVAILABLE


@atomic
def set_vehicle_incident_blocked(state: dict[str, Any], vehicle_id: str, blocked: bool) -> None:
    vehicle = _find_vehicle(state, vehicle_id)
    if vehicle is None:
        raise ValueError(f"Không tìm thấy xe {vehicle_id}.")
    if blocked:
        vehicle["incident_blocked"] = True
        active_trip = any(
            trip["vehicle_id"] == vehicle_id and trip["is_active"]
            for trip in state["trips"]
        )
        if not active_trip:
            vehicle["status"] = VEHICLE_UNAVAILABLE
        return

    vehicle.pop("incident_blocked", None)
    active_trip = any(
        trip["vehicle_id"] == vehicle_id and trip["is_active"]
        for trip in state["trips"]
    )
    open_charge = any(
        request["vehicle_id"] == vehicle_id
        and request["status"] in ("PENDING", "CONFIRMED")
        for request in state.get("shared_charging_requests", [])
    )
    if active_trip:
        vehicle["status"] = VEHICLE_IN_USE
    elif any(
        order["status"] == "TRANSITING" and vehicle_id in order["vehicle_ids"]
        for order in state["dispatch_orders"]
    ):
        vehicle["status"] = VEHICLE_TRANSITING
    elif vehicle.get("battery_level", 100) < MIN_OPERATING_BATTERY_LEVEL or open_charge:
        vehicle["status"] = VEHICLE_CHARGING
        if not open_charge:
            _create_low_battery_charging_request(
                state, vehicle, _now().isoformat(timespec="seconds")
            )
    else:
        vehicle["status"] = VEHICLE_AVAILABLE


@atomic
def emergency_stop_vehicle_trip(
    state: dict[str, Any], vehicle_id: str, stopped_at: str, safe_stop_confirmed: bool
) -> dict[str, Any]:
    trip = next(
        (t for t in state["trips"] if t["vehicle_id"] == vehicle_id and t["is_active"]),
        None,
    )
    if trip is not None and trip.get("return_reconciliation"):
        return {"ok": False, "message": "Xe đã xác nhận khóa tại Hub và đang chờ đối soát lượt trả."}
    if trip is not None and not safe_stop_confirmed:
        return {"ok": False, "message": "Cần xác nhận xe đã dừng an toàn trước khi kết thúc chuyến."}
    if trip is not None:
        vehicle = _find_vehicle(state, vehicle_id)
        trip["destination_hub_id"] = vehicle["hub_id"] if vehicle else trip["origin_hub_id"]
        trip["end_time"] = stopped_at
        trip["end_battery_level"] = vehicle["battery_level"] if vehicle else trip["start_battery_level"]
        trip["is_active"] = False
    set_vehicle_incident_blocked(state, vehicle_id, True)
    return {"ok": True, "trip": trip}


@atomic
def report_trip_incident(
    state: dict[str, Any],
    student_id: str,
    trip_id: str,
    description: str,
    severity: str = "MEDIUM",
) -> dict[str, Any]:
    trip = get_active_trip(state, student_id)
    if not trip or trip["trip_id"] != trip_id or not (description or "").strip():
        return {"ok": False, "message": "Cần chuyến đi đang hoạt động và mô tả sự cố."}
    from modules.sub05.service import create_or_update_incident

    try:
        return create_or_update_incident(
            trip["vehicle_id"],
            f"[Giữa hành trình {trip_id}] {description.strip()}",
            severity=severity,
            reported_by=student_id,
        )
    except Exception:
        logging.getLogger(__name__).exception("Could not record en-route incident for %s", trip_id)
        return {"ok": False, "message": "Chưa ghi nhận được sự cố. Chuyến đi vẫn đang mở."}
