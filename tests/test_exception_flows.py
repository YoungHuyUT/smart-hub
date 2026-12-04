"""Regression coverage for failure paths found on the extracted integration build."""

from copy import deepcopy
from datetime import datetime, timedelta
import unittest
from tests.sqlite_fixtures import SQLiteTestCase
from unittest.mock import patch

from modules.sub01 import service as discovery
from modules.sub02 import service as trips
from modules.sub03 import service as parking
from modules.sub04 import service as charging
from modules.sub05 import service as operations
from modules.sub06 import service as simulation
from shared.state import available_vehicle, free_spaces, get_sandbox_store, reset_state


class ExceptionFlowTests(SQLiteTestCase):

    def setUp(self):
        super().setUp()

    def start_trip(self):
        reservation = discovery.create_reservation(self.state, "STU-001", "HUB-01")
        vehicle = trips.get_available_vehicles_at_hub(self.state, "HUB-01")[0]
        result = trips.pickup_vehicle(
            self.state, "STU-001", reservation["reservation_id"],
            vehicle["vehicle_id"], reservation["pickup_code"],
        )
        self.assertTrue(result["ok"], result)
        return result["trip"], vehicle

    def spaces_for(self, vehicle):
        return [row["space_id"] for row in self.state["parking_spaces"]
                if row.get("vehicle_id") == vehicle["vehicle_id"]]

    def test_point_disconnection_does_not_disable_shared_vehicle_booking(self):
        point = self.state["charging_points"][0]
        with self.edit_state():
            point["data_validity"] = "DISCONNECTED"
        hub = discovery.get_hub_details(self.state, "HUB-01")
        self.assertTrue(hub["can_accept_reservation"])
        self.assertEqual(hub["available_charging_point_count"], 1)
        self.assertEqual(discovery.create_reservation(self.state, "STU-001", "HUB-01")["status"], "PENDING")

    def test_replayed_booking_requires_same_details_and_does_not_consume_twice(self):
        reservation = discovery.create_reservation(self.state, "STU-001", "HUB-01", idempotency_key="K")
        replay = discovery.create_reservation(self.state, "STU-001", "HUB-01", idempotency_key="K")
        self.assertEqual(replay, reservation)
        with self.assertRaisesRegex(ValueError, "đã được dùng"):
            discovery.create_reservation(self.state, "STU-001", "HUB-02", idempotency_key="K")
        self.assertEqual(len(self.state["reservations"]), 1)
        self.assertEqual(self.state["hubs"][0]["reserved_slot_count"], 1)
        self.assertEqual(self.state["hubs"][1]["reserved_slot_count"], 0)

    def test_acknowledged_return_can_retry_failed_charging_handoff_in_same_space(self):
        trip, vehicle = self.start_trip()
        arguments = (self.state, "STU-001", trip["trip_id"], "HUB-02", 12)
        before = len(free_spaces(self.state, "HUB-02"))
        with patch.object(charging, "receive_shared_vehicle_charging_need", side_effect=ValueError("simulated failure")):
            with self.assertLogs(trips.__name__, level="ERROR"):
                failure = trips.return_vehicle(*arguments)
        self.assertEqual(failure["status"], "RETURN_RECONCILIATION_REQUIRED")
        self.assertTrue(trip["is_active"])
        original_space = trip["return_reconciliation"]["space_id"]
        self.assertEqual(self.spaces_for(vehicle), [original_space])
        self.assertEqual(len(free_spaces(self.state, "HUB-02")), before - 1)
        self.assertFalse(trips.return_vehicle(*arguments[:-2], "HUB-03", 12)["ok"])
        success = trips.return_vehicle(*arguments)
        self.assertTrue(success["ok"])
        self.assertEqual(success["trip"]["returned_space_id"], original_space)
        self.assertEqual(self.record("vehicles", "vehicle_id", vehicle["vehicle_id"])["status"], "CHARGING")
        self.assertTrue(trips.return_vehicle(*arguments)["ok"])
        self.assertEqual(self.spaces_for(vehicle), [original_space])
        self.assertEqual(len(self.state["shared_charging_requests"]), 1)

    def test_no_acknowledgement_does_not_occupy_space_and_missing_bay_is_controlled(self):
        trip, vehicle = self.start_trip()
        arguments = (self.state, "STU-001", trip["trip_id"], "HUB-02", 60)
        before = deepcopy(self.state)
        failure = trips.return_vehicle(*arguments, device_lock_confirmed=False)
        self.assertEqual(failure["status"], "LOCK_FAILED")
        self.assertEqual(self.state, before)
        with patch.object(parking, "park_vehicle", return_value=None):
            failure = trips.return_vehicle(*arguments)
        self.assertEqual(failure["status"], "RETURN_RECONCILIATION_REQUIRED")
        self.assertTrue(trip["is_active"])
        self.assertFalse(self.spaces_for(vehicle))
        self.assertTrue(trips.return_vehicle(*arguments)["ok"])
        self.assertEqual(len(self.spaces_for(vehicle)), 1)

    def test_charging_options_distinguish_free_points_from_parking_bays(self):
        hub_id = "HUB-01"
        now = datetime.now().astimezone().replace(second=0, microsecond=0)
        start = now + timedelta(hours=1)
        end = start + timedelta(hours=1)
        hold = parking.create_temporary_hold(self.state, "PS-001", "STU-001")
        owned = parking.confirm_parking_reservation(
            self.state, hold["hold_id"], "STU-001", "59A-12345", start.isoformat(), end.isoformat()
        )
        with self.edit_state():
            for space in self.state["parking_spaces"]:
                if space["hub_id"] == hub_id and space["has_charger"]:
                    space["status"] = "RESERVED"

        self.assertTrue(charging.get_reference_point_ids(self.state, hub_id, start, end))
        blocked = parking.get_charging_booking_option(self.state, "STU-002", hub_id, start, end)
        self.assertEqual(blocked["reason"], "Hết ô đỗ hỗ trợ sạc")
        self.assertFalse(blocked["point_ids"])

        option = parking.get_charging_booking_option(self.state, "STU-001", hub_id, start, end)
        self.assertEqual(option["point_ids"], ["CP-001", "CP-002"])
        request = parking.request_charging_at_hub(
            self.state, "STU-001", hub_id, "59A-12345", start.isoformat(), end.isoformat(), 30, 85,
            preferred_point_id="CP-002",
        )
        self.assertEqual(len(self.state["parking_reservations"]), 1)
        self.assertEqual(request["reservation_id"], owned["reservation_id"])
        self.assertEqual(datetime.fromisoformat(request["start_time"]), start)
        self.assertEqual(datetime.fromisoformat(request["end_time"]), end)
        self.assertEqual(request["status"], "PENDING")
        self.assertFalse(self.state["charging_schedules"])
        proposal = charging.propose_charging_schedule(self.state, request["request_id"])
        self.assertEqual(proposal["charging_point_id"], "CP-002")

    def test_operator_can_schedule_remaining_time_of_student_charging_window(self):
        now = datetime.now().astimezone().replace(second=0, microsecond=0)
        requested_start = now + timedelta(minutes=1)
        requested_end = now + timedelta(hours=1)
        with patch.object(parking, "_now", return_value=now), patch.object(charging, "_now", return_value=now):
            request = parking.request_charging_at_hub(
                self.state, "STU-001", "HUB-03", "59A-12345",
                requested_start.isoformat(), requested_end.isoformat(), 30, 85,
                preferred_point_id="CP-009",
            )

        with patch.object(charging, "_now", return_value=now + timedelta(minutes=4)):
            draft = charging.propose_charging_schedule(self.state, request["request_id"])
            confirmed = charging.confirm_charging_schedule(self.state, draft["schedule_id"])
        self.assertEqual(datetime.fromisoformat(confirmed["start_time"]), now + timedelta(minutes=5))
        self.assertEqual(datetime.fromisoformat(confirmed["end_time"]), requested_end)
        self.assertEqual(datetime.fromisoformat(request["start_time"]), requested_start)

        with patch.object(charging, "_now", return_value=requested_end):
            self.assertEqual(charging.expire_unused_schedules(self.state), 1)
            self.assertEqual(self.state["charging_schedules"][0]["status"], "EXPIRED")

    def test_invalid_automatic_charge_booking_changes_no_space_or_hold(self):
        before = deepcopy(self.state)
        with self.assertRaisesRegex(ValueError, "Mức pin mục tiêu"):
            parking.request_charging_at_hub(
                self.state, "STU-001", "HUB-03", "59A-12345", "07:00", "22:00", 95, 85,
            )
        self.assertEqual(self.state, before)

    def test_no_usable_charging_point_rejects_automatic_booking(self):
        with self.edit_state():
            for point in self.state["charging_points"]:
                if point["hub_id"] == "HUB-03":
                    point["data_validity"] = "DISCONNECTED"
        before = deepcopy(self.state)
        with self.assertRaisesRegex(ValueError, "trụ sạc khả dụng"):
            parking.request_charging_at_hub(
                self.state, "STU-001", "HUB-03", "59A-12345",
                (datetime.now().astimezone() + timedelta(hours=1)).isoformat(),
                (datetime.now().astimezone() + timedelta(hours=2)).isoformat(), 30, 85,
            )
        self.assertEqual(self.state, before)

    def test_lost_telemetry_marks_confirmed_schedule_and_allows_safe_replacement(self):
        trip, _ = self.start_trip()
        returned = trips.return_vehicle(self.state, "STU-001", trip["trip_id"], "HUB-01", 12)
        request_id = returned["charging_request"]["request_id"]
        now = datetime.now().astimezone().replace(second=0, microsecond=0)
        start = now + timedelta(hours=1)
        with patch.object(charging, "_now", return_value=now):
            charging.set_shared_departure(self.state, request_id, now + timedelta(hours=3))
            draft = charging.propose_charging_schedule(self.state, request_id, start)
            confirmed = charging.confirm_charging_schedule(self.state, draft["schedule_id"])
        sid = confirmed["schedule_id"]
        original_point = next(p for p in self.state["charging_points"]
                              if p["charging_point_id"] == confirmed["charging_point_id"])
        with self.edit_state():
            original_point["data_validity"] = "DISCONNECTED"
        with patch.object(charging, "_now", return_value=start + timedelta(seconds=1)):
            resources = charging.get_charging_resources(self.state, "HUB-01")
            self.assertTrue(resources["schedules"][0]["needs_reschedule"])
            with self.assertRaisesRegex(ValueError, "dữ liệu chưa hợp lệ"):
                charging.update_charging_progress(self.state, sid, 40)
            preview = charging.replace_charging_point(self.state, sid)
            self.assertEqual(self.state["charging_schedules"][0]["charging_point_id"], original_point["charging_point_id"])
            replacement = charging.replace_charging_point(self.state, sid, confirm=True)
            self.assertEqual(replacement["charging_point_id"], preview["replacement"])
            self.assertEqual(replacement["start_time"], confirmed["start_time"])
            self.assertEqual(replacement["end_time"], confirmed["end_time"])

    def test_incoming_dispatch_covers_shortage_without_marking_vehicle_available(self):
        hub_id = "HUB-02"
        healthy = operations.get_transferable_vehicles(hub_id)["vehicles"]
        with self.edit_state():
            for vehicle in healthy[3:]:
                vehicle["status"] = "UNAVAILABLE"
        incident = operations.create_or_update_incident(healthy[0]["vehicle_id"], "Lỗi xe")["incident"]

        def shortage_state():
            dashboard = operations.get_network_dashboard()
            hub = next(row for row in dashboard["hubs"] if row["hub_id"] == hub_id)
            alerts = [alert for alert in dashboard["alerts"] if alert["hub_id"] == hub_id]
            view = next(row for row in operations.get_incident_views() if row["incident_id"] == incident["incident_id"])
            return hub["vehicles"], [alert["action"] for alert in alerts], view

        stock, actions, view = shortage_state()
        self.assertEqual((stock["free"], stock["total"], stock["uncovered"]), (2, 10, 1))
        self.assertEqual(actions, ["dispatch"])
        self.assertIn("Thiếu 1 xe", view["impact"])

        donor = operations.get_transferable_vehicles("HUB-01")["vehicles"][0]
        result = operations.create_dispatch_order("HUB-01", hub_id, [donor["vehicle_id"]])
        order = result["order"]
        stock, actions, view = shortage_state()
        self.assertEqual((stock["free"], stock["preparing"], stock["uncovered"]), (2, 1, 0))
        self.assertEqual(actions, ["track_dispatch"])
        self.assertIn("1 xe chờ xuất", view["impact"])

        self.assertTrue(operations.cancel_dispatch_order(order["order_id"])["ok"])
        self.assertEqual(shortage_state()[1], ["dispatch"])
        order = operations.create_dispatch_order("HUB-01", hub_id, [donor["vehicle_id"]])["order"]
        self.assertTrue(operations.depart_dispatch_order(order["order_id"])["ok"])
        stock, actions, view = shortage_state()
        self.assertEqual((stock["free"], stock["on_the_way"], stock["uncovered"]), (2, 1, 0))
        self.assertEqual(actions, ["track_dispatch"])
        self.assertIn("1 xe đang đến", view["impact"])
        self.assertEqual(donor["hub_id"], "HUB-01")

        capacity = operations.get_receiving_capacity(hub_id)
        blocked = operations.create_or_update_incident(order["space_ids"][0], "Ô bị khóa")["incident"]
        self.assertEqual(operations.get_receiving_capacity(hub_id)["free_spaces"], capacity["free_spaces"] - 1)
        stock, actions, view = shortage_state()
        self.assertEqual((stock["on_the_way"], stock["needs_review"], stock["uncovered"]), (0, 1, 1))
        self.assertEqual(actions, ["review_dispatch"])
        self.assertIn("Cần đối soát", view["impact"])
        self.assertFalse(operations.complete_dispatch_order(order["order_id"])["ok"])
        self.assertTrue(operations.resolve_incident(blocked["incident_id"])["ok"])
        self.assertTrue(operations.complete_dispatch_order(order["order_id"])["ok"])
        stock, actions, view = shortage_state()
        self.assertEqual((stock["free"], stock["total"], stock["uncovered"]), (3, 11, 0))
        self.assertFalse(actions)
        self.assertEqual(view["status"], "OPEN")
        self.assertIn("Hub đủ xe", view["impact"])
        alerts = [
            log for log in self.state["audit_logs"]
            if log["action"] == "NEAR_CAPACITY_ALERT" and log["hub_id"] == hub_id
        ]
        self.assertEqual(len(alerts), 1)

    def test_departure_failure_keeps_vehicles_and_spaces_unchanged(self):
        vehicles = operations.get_transferable_vehicles("HUB-01")["vehicles"][:2]
        order = operations.create_dispatch_order("HUB-01", "HUB-02", [v["vehicle_id"] for v in vehicles])["order"]
        move = trips.mark_vehicle_dispatched
        before = deepcopy(self.state)

        def fail_second(state, vehicle_id):
            if vehicle_id == vehicles[1]["vehicle_id"]:
                raise RuntimeError("departure write failed")
            move(state, vehicle_id)

        with patch.object(trips, "mark_vehicle_dispatched", side_effect=fail_second):
            with self.assertLogs(operations.__name__, level="ERROR"):
                self.assertFalse(operations.depart_dispatch_order(order["order_id"])["ok"])
        self.assertEqual(self.state, before)
        self.assertTrue(operations.depart_dispatch_order(order["order_id"])["ok"])
        self.assertTrue(all(vehicle["status"] == "TRANSITING" for vehicle in vehicles))

    def test_bad_charger_telemetry_only_pauses_charging_alerts(self):
        hub_id = "HUB-04"
        with self.edit_state():
            point = next(cp for cp in self.state["charging_points"] if cp["hub_id"] == hub_id)
            point["data_validity"] = "DISCONNECTED"
        hub = operations.get_hub_detail(hub_id)
        self.assertEqual(hub["charging_points"][0]["status"], "DISCONNECTED")
        self.assertFalse(hub["summary"]["stale"])
        self.assertFalse(hub["summary"]["charging"]["reliable"])
        alerts = [a for a in operations.get_network_dashboard()["alerts"] if a["hub_id"] == hub_id]
        self.assertEqual({a["action"] for a in alerts}, {"dispatch", "charging"})

        hub_record = next(row for row in self.state["hubs"] if row["hub_id"] == hub_id)
        with self.edit_state():
            hub_record["data_validity"] = "STALE"
        result = operations.create_dispatch_order("HUB-01", hub_id, quantities={"ELECTRIC_BICYCLE": 1})
        self.assertFalse(result["ok"])
        self.assertIn("dữ liệu mới", result["message"])
        self.assertFalse(self.state["dispatch_orders"])

    def test_completed_dispatch_keeps_destination_bay_even_when_it_sorts_first(self):
        vehicle = next(v for v in operations.get_transferable_vehicles("HUB-02")["vehicles"] if self.spaces_for(v))
        order = operations.create_dispatch_order("HUB-02", "HUB-01", [vehicle["vehicle_id"]])["order"]
        self.assertTrue(operations.depart_dispatch_order(order["order_id"])["ok"])
        self.assertEqual(self.record("vehicles", "vehicle_id", vehicle["vehicle_id"])["status"], "TRANSITING")
        self.assertFalse(self.spaces_for(vehicle))
        with self.edit_state():
            order["eta"] = (datetime.now().astimezone() - timedelta(minutes=1)).isoformat()
        operations.refresh()
        self.assertEqual(order["status"], "TRANSITING")
        self.assertTrue(operations.complete_dispatch_order(order["order_id"])["ok"])
        self.assertEqual(self.record("vehicles", "vehicle_id", vehicle["vehicle_id"])["hub_id"], "HUB-01")
        self.assertEqual(self.record("vehicles", "vehicle_id", vehicle["vehicle_id"])["status"], "AVAILABLE")
        self.assertEqual(self.spaces_for(vehicle), order["space_ids"])

    def test_second_vehicle_failure_does_not_commit_first_vehicle(self):
        vehicles = operations.get_transferable_vehicles("HUB-01")["vehicles"][:2]
        order = operations.create_dispatch_order("HUB-01", "HUB-02", [v["vehicle_id"] for v in vehicles])["order"]
        self.assertTrue(operations.depart_dispatch_order(order["order_id"])["ok"])
        occupy = parking.occupy_dispatch_space
        before = deepcopy(self.state)

        def refuse_second_bay(state, order_id, space_id, vehicle_id):
            if vehicle_id == vehicles[1]["vehicle_id"]:
                raise ValueError("simulated failure at second bay")
            return occupy(state, order_id, space_id, vehicle_id)

        with patch.object(parking, "occupy_dispatch_space", side_effect=refuse_second_bay):
            self.assertFalse(operations.complete_dispatch_order(order["order_id"])["ok"])
        self.assertIn("simulated failure", order["arrival_reconciliation"]["reason"])
        after = deepcopy(self.state)
        del after["dispatch_orders"][0]["arrival_reconciliation"]
        self.assertEqual(after, before)
        self.assertTrue(operations.complete_dispatch_order(order["order_id"])["ok"])
        self.assertNotIn("arrival_reconciliation", order)
        for vehicle, space_id in zip(vehicles, order["space_ids"]):
            self.assertEqual(self.spaces_for(vehicle), [space_id])

    def test_replayed_dispatch_with_quantities_keeps_one_order_and_holds(self):
        params = {"quantities": {"ELECTRIC_BICYCLE": 1}, "created_by": "OP-001", "idempotency_key": "D"}
        first = operations.create_dispatch_order("HUB-01", "HUB-02", **params)
        self.assertTrue(first["ok"])
        replay = operations.create_dispatch_order("HUB-01", "HUB-02", **params)
        self.assertEqual(first["order"]["order_id"], replay["order"]["order_id"])
        self.assertFalse(operations.create_dispatch_order("HUB-01", "HUB-03", **params)["ok"])
        self.assertEqual(len(self.state["dispatch_orders"]), 1)
        self.assertEqual(len(self.state["dispatch_space_holds"]), 1)

    def test_hub_incident_escalation_blocks_operations_and_can_be_resolved(self):
        first = operations.create_or_update_incident("HUB-02", "Khởi đầu", "MEDIUM")["incident"]
        updated = operations.create_or_update_incident("HUB-02", "Mất kết nối", "HIGH")["incident"]
        self.assertEqual(updated["incident_id"], first["incident_id"])
        with self.assertRaisesRegex(ValueError, "mất kết nối"):
            discovery.create_reservation(self.state, "STU-001", "HUB-02")
        self.assertTrue(operations.resolve_incident(updated["incident_id"])["ok"])
        self.assertTrue(discovery.get_hub_details(self.state, "HUB-02")["can_accept_reservation"])

    def test_snapshot_excludes_preparing_vehicles_and_destination_holds(self):
        vehicle = operations.get_transferable_vehicles("HUB-01")["vehicles"][0]
        order = operations.create_dispatch_order("HUB-01", "HUB-02", [vehicle["vehicle_id"]])["order"]
        before = deepcopy(self.state)
        snapshot = simulation.get_network_snapshot(self.state, "HUB-02")
        copied_vehicle = next(v for v in snapshot["records"]["vehicles"] if v["vehicle_id"] == vehicle["vehicle_id"])
        copied_space = next(p for p in snapshot["records"]["parking_spaces"] if p["space_id"] == order["space_ids"][0])
        self.assertFalse(available_vehicle(self.state, vehicle))
        self.assertEqual(copied_vehicle["status"], "PREPARING")
        self.assertEqual(copied_space["status"], "RESERVED")
        self.assertEqual(self.state, before)

    def test_malformed_snapshot_fails_before_creating_a_session(self):
        snapshot = simulation.get_network_snapshot(self.state, "HUB-01")
        del snapshot["records"]["vehicles"]
        with self.assertRaisesRegex(simulation.SimulationInputError, "vehicles"):
            simulation.start_simulation("metro_demand_surge", {"base_demand": 6, "increase_percent": 100}, snapshot)
        self.assertFalse(get_sandbox_store()["sessions"])
        with self.edit_state():
            self.state["vehicles"][0] = None
        with self.assertRaisesRegex(simulation.SimulationInputError, "vehicles"):
            simulation.get_network_snapshot(self.state, "HUB-01")
