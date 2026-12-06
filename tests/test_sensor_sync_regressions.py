"""Regression coverage for provider refreshes during local Student and Operator work."""

from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from modules.sensors import service as sensors
from modules.sensors.http import SensorSourceError
from modules.sub01 import service as discovery
from modules.sub02 import service as trips
from modules.sub03 import service as parking
from modules.sub04 import service as charging
from modules.sub05 import service as operations
from shared.state import get_state
from tests.sqlite_fixtures import SQLiteTestCase


def readings(hub, source_id, entity_type, metrics):
    plug = entity_type == "charging_point"
    observed_at = datetime.now().astimezone().isoformat(timespec="seconds")
    return [
        {
            "sensor_id": f"{source_id}:{metric}", "hub_id": hub, "source_hub_id": f"feed-{hub}",
            "source_entity_id": source_id, "entity_id": source_id, "entity_type": entity_type,
            "metric": metric, "value": value, "unit": "", "quality": "VALID",
            "source": "Plug Charging fixture" if plug else "GBFS fixture",
            "observed_at": observed_at,
        }
        for metric, value in metrics.items()
    ]


def refresh_gbfs(*vehicles):
    events = []
    for hub, source_id, battery in vehicles:
        metrics = {"vehicle_status": "AVAILABLE", "vehicle_type": "bicycle"}
        if battery is not None:
            metrics["battery_level"] = battery
        events.extend(readings(hub, source_id, "vehicle", metrics))
    with patch("modules.sensors.gbfs.read_feed", return_value=("fixture", events, {})):
        return sensors.collect_live(gbfs_url="https://feeds.example.invalid/gbfs.json")


def refresh_plug(status="AVAILABLE", power=3):
    metrics = {"connector_status": status}
    if power is not None:
        metrics["rated_power"] = power
    events = readings("HUB-01", "fixture-evse-01", "charging_point", metrics)
    with patch("modules.sensors.plug_ocpi.read_feed", return_value=events):
        return sensors.collect_live(plug_api_key="fixture")


class SensorSyncRegressions(SQLiteTestCase):
    def test_refresh_preserves_successful_return_and_bay(self):
        refresh_gbfs(("HUB-01", "fleet-demo-01", 85))
        state = get_state()
        vid = state["vehicles"][0]["vehicle_id"]
        reservation = discovery.create_reservation(state, "STU-001", "HUB-01")
        pick = trips.pickup_vehicle(state, "STU-001", reservation["reservation_id"], vid, reservation["pickup_code"])
        self.assertTrue(pick["ok"], pick)
        outcome = trips.return_vehicle(state, "STU-001", pick["trip"]["trip_id"], "HUB-02", 40)
        self.assertTrue(outcome["ok"], outcome)
        refresh_gbfs(("HUB-01", "fleet-demo-01", 85))
        rows = [v for v in get_state()["vehicles"] if v.get("source_entity_id") == "fleet-demo-01"]
        self.assertEqual([(v["vehicle_id"], v["hub_id"], v["battery_level"]) for v in rows], [(vid, "HUB-02", 40)])
        self.assertFalse(trips.get_available_vehicles_at_hub(get_state(), "HUB-01"))
        bay = next(s for s in get_state()["parking_spaces"] if s.get("vehicle_id") == vid)
        self.assertEqual((bay["hub_id"], bay["status"]), ("HUB-02", "IN_USE"))

    def test_lost_supply_releases_pending_reservation_and_student_sees_the_reason(self):
        from streamlit.testing.v1 import AppTest

        refresh_gbfs(("HUB-01", "fleet-demo-01", 85))
        reservation = discovery.create_reservation(get_state(), "STU-001", "HUB-01")
        refresh_gbfs(("HUB-02", "fleet-demo-02", 85))
        refresh_gbfs(("HUB-02", "fleet-demo-02", 85))
        state = get_state()
        record = next(r for r in state["reservations"] if r["reservation_id"] == reservation["reservation_id"])
        self.assertEqual(record["status"], "CANCELLED")
        self.assertIn("không còn đủ xe", record["cancellation_reason"])
        self.assertEqual(discovery.get_hub_details(state, "HUB-01")["reserved_slot_count"], 0)
        self.assertEqual(
            sum(row["action"] == "CANCEL_RESERVATION_NO_VEHICLE" for row in state["audit_logs"]), 1,
        )
        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30).run()
        app.button(key="quick_demo_stu").click().run()
        app.session_state["s1_view"] = "booking_success"
        app.run()
        self.assertTrue(any("không còn đủ xe" in row.value for row in app.warning))
        self.assertFalse(any(b.key == "s1_succ_goto_pickup" for b in app.button))
        app.button(key="mob_nav_mine").click().run()
        self.assertTrue(any(reservation["reservation_id"] in row.value for row in app.warning))

    def test_empty_provider_clears_fleet_but_a_failed_provider_does_not(self):
        refresh_gbfs(("HUB-01", "fleet-demo-01", 85))
        reservation = discovery.create_reservation(get_state(), "STU-001", "HUB-01")
        with patch("modules.sensors.gbfs.read_feed", side_effect=SensorSourceError("fixture unavailable")), patch(
            "modules.sensors.plug_ocpi.read_feed",
            return_value=readings("HUB-01", "fixture-evse-01", "charging_point", {"connector_status": "AVAILABLE", "rated_power": 3}),
        ):
            sensors.collect_live(gbfs_url="https://feeds.example.invalid/gbfs.json", plug_api_key="fixture")
        current = get_state()["reservations"][0]
        self.assertEqual((current["reservation_id"], current["status"]), (reservation["reservation_id"], "PENDING"))
        refresh_gbfs()
        self.assertEqual(get_state()["reservations"][0]["status"], "CANCELLED")
        self.assertFalse(trips.get_available_vehicles_at_hub(get_state(), "HUB-01"))

    def test_missing_measurements_stay_in_telemetry_and_cannot_supply_bookings(self):
        refresh_gbfs(("HUB-01", "fleet-demo-01", None))
        refresh_plug(power=None)
        state = get_state()
        self.assertFalse(state["vehicles"])
        self.assertFalse(state["charging_points"])
        summary = sensors.get_hub_summaries()["HUB-01"]
        self.assertEqual((summary["vehicle_total"], summary["connector_total"]), (1, 1))
        metrics = {(event["entity_id"], event["metric"]) for event in state["telemetry_events"]}
        self.assertIn(("fleet-demo-01", "vehicle_status"), metrics)
        self.assertIn(("fixture-evse-01", "connector_status"), metrics)

    def test_reduced_supply_keeps_the_oldest_reservation(self):
        refresh_gbfs(*(("HUB-01", f"fleet-demo-{number:02d}", 85) for number in range(40)))
        vehicle = trips.get_available_vehicles_at_hub(get_state(), "HUB-01")[0]
        older = discovery.create_reservation(get_state(), "STU-001", "HUB-01")
        newer = discovery.create_reservation(get_state(), "STU-002", "HUB-01")
        refresh_gbfs(("HUB-01", vehicle["source_entity_id"], 85))
        state = get_state()
        current = {r["reservation_id"]: r["status"] for r in state["reservations"]}
        self.assertEqual(current, {older["reservation_id"]: "PENDING", newer["reservation_id"]: "CANCELLED"})
        self.assertEqual(discovery.get_hub_details(state, "HUB-01")["reserved_slot_count"], 1)

    def test_unavailable_connector_blocks_start_and_completion_but_allows_safe_stop(self):
        refresh_plug()
        state = get_state()
        start = datetime.now().astimezone().replace(second=0, microsecond=0) + timedelta(minutes=8)
        end = start + timedelta(minutes=90)
        point_id = state["charging_points"][0]["charging_point_id"]
        request = parking.request_charging_at_hub(
            state, "STU-001", "HUB-01", "59A-45678", start.isoformat(), end.isoformat(), 25, 85,
            preferred_point_id=point_id,
        )
        draft = charging.propose_charging_schedule(state, request["request_id"])
        schedule_id = draft["schedule_id"]
        charging.confirm_charging_schedule(state, schedule_id)
        refresh_plug(status="UNAVAILABLE")
        with patch.object(parking, "_now", return_value=start), patch.object(charging, "_now", return_value=start):
            checked_in, message = parking.check_in_vehicle(get_state(), request["reservation_id"], "STU-001")
            self.assertTrue(checked_in, message)
            resources = charging.get_charging_resources(get_state(), "HUB-01")
            self.assertTrue(resources["schedules"][0]["needs_reschedule"])
            self.assertTrue(resources["points"][0]["unusable"])
            detail = operations.get_hub_detail("HUB-01")
            self.assertEqual(detail["charging_points"][0]["status"], "UNAVAILABLE")
            with self.assertRaisesRegex(ValueError, "Trụ bị khóa"):
                charging.update_charging_progress(get_state(), schedule_id, 10)
            self.assertEqual(get_state()["charging_schedules"][0]["status"], "CONFIRMED")
            refresh_plug()
            self.assertEqual(charging.update_charging_progress(get_state(), schedule_id, 10)["status"], "IN_USE")
            refresh_plug(status="IN_USE")
            with self.assertRaisesRegex(ValueError, "Trụ bị khóa"):
                charging.update_charging_progress(get_state(), schedule_id, 100)
            refresh_plug(power=None)
            with self.assertRaisesRegex(ValueError, "Trụ bị khóa"):
                charging.update_charging_progress(get_state(), schedule_id, 100)
            self.assertEqual(get_state()["charging_schedules"][0]["progress"], 10)
            self.assertEqual(charging.interrupt_charging_session(get_state(), schedule_id)["status"], "INTERRUPTED")

    def test_what_if_schedule_recommendation_prefills_a_draft_and_requires_confirmation(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30).run()
        app.button(key="quick_demo_op").click().run()
        app.session_state["sub04_whatif_recommendation"] = {
            "action": "Gợi ý dành cho HUB-01", "reason": "fixture", "hub_id": "HUB-01",
            "page": "charging", "vehicle_ids": ["EV-001"],
        }
        app.session_state["sub04_selected_hub"] = "HUB-01"
        app.button(key="operator_nav_button_schedule").click().run()
        self.assertTrue(any("Gợi ý dành cho HUB-01" in row.value for row in app.info))
        selected_resource = app.selectbox(key="sub04_whatif_schedule_selection_HUB-01").value
        self.assertEqual(selected_resource, "vehicle:EV-001")
        self.assertIsNotNone(app.date_input(key="sub04_whatif_schedule_day_vehicle_EV-001"))
        self.assertIsNotNone(app.date_input(key="sub04_whatif_schedule_end_day_vehicle_EV-001"))
        self.assertIsNotNone(app.time_input(key="sub04_whatif_schedule_start_vehicle_EV-001"))
        self.assertIsNotNone(app.time_input(key="sub04_whatif_schedule_end_vehicle_EV-001"))
        self.assertIsNotNone(app.selectbox(key="sub04_whatif_schedule_point_vehicle_EV-001"))
        self.assertFalse(get_state()["charging_schedules"])

        app.button(key="sub04_whatif_schedule_create").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(get_state()["shared_charging_requests"][0]["vehicle_id"], "EV-001")
        schedule = get_state()["charging_schedules"][0]
        self.assertEqual(schedule["status"], "PROPOSED")
        self.assertFalse(schedule.get("confirmed_at"))

        app.button(key=f"sub04_confirm_{schedule['schedule_id']}").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(get_state()["charging_schedules"][0]["status"], "CONFIRMED")

        app.selectbox(key="sub04_selected_hub").set_value("HUB-02").run()
        self.assertFalse(any("Gợi ý dành cho HUB-01" in row.value for row in app.info))
