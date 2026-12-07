"""Regressions for the final Student, Operator and external-feed demo flows."""

from datetime import datetime, timedelta
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from modules.sensors import gbfs, service as sensors
from modules.sensors.http import SensorSourceError
from modules.sub01 import service as discovery
from modules.sub02 import service as trips
from modules.sub04 import service as charging
from modules.sub05 import service as operations
from modules.sub06 import service as simulation
from shared.state import get_state
from tests.sqlite_fixtures import SQLiteTestCase


REPO = Path(__file__).resolve().parents[1]
DISCOVERY_URL = "https://feeds.example.invalid/demo/gbfs.json"
STATION_URL = "https://feeds.example.invalid/demo/station_status.json"
VEHICLES_URL = "https://feeds.example.invalid/demo/vehicle_status.json"
DISCOVERY_DOC = {"data": {"feeds": [
    {"name": "station_status", "url": STATION_URL},
    {"name": "vehicle_status", "url": VEHICLES_URL},
]}}
FEEDS = {
    STATION_URL: {"data": {"stations": [
        {"station_id": "station-a", "num_vehicles_available": 1, "num_docks_available": 3},
    ]}},
    VEHICLES_URL: {"data": {"vehicles": [
        {"vehicle_id": "vehicle-a", "station_id": "station-a", "current_fuel_percent": 0.8},
    ]}},
}


def refresh_gbfs():
    return sensors.collect_live(gbfs_url=DISCOVERY_URL, gbfs_station_map={"station-a": "HUB-01"})


class FinalDemoRegressions(SQLiteTestCase):
    def test_gbfs_reuses_persisted_conditional_request_headers(self):
        modified = "Mon, 07 Dec 2026 00:00:00 GMT"
        conditional_calls = []

        def conditional(url, *, etag=None, last_modified=None):
            conditional_calls.append((url, etag, last_modified))
            if etag == "v1" and last_modified == modified:
                return None, etag, last_modified, 304
            return FEEDS[url], "v1", modified, 200

        with patch.object(gbfs, "_FEED_DOCUMENT_CACHE", {}), patch.object(
            gbfs, "get_json", return_value=(DISCOVERY_DOC, {})
        ) as get_json, patch.object(gbfs, "get_json_conditional", side_effect=conditional):
            self.assertGreater(refresh_gbfs()["accepted"], 0)
            persisted = sensors.get_refresh_status()["gbfs_poll_state"]["vehicle_status"]
            self.assertEqual((persisted["etag"], persisted["last_modified"]), ("v1", modified))
            self.assertGreater(refresh_gbfs()["accepted"], 0)
            self.assertEqual(get_json.call_count, 2)  # Discovery only. Both 304s have cached bodies.
        self.assertCountEqual(conditional_calls[:2], [(url, None, None) for url in FEEDS])
        self.assertCountEqual(conditional_calls[2:], [(url, "v1", modified) for url in FEEDS])
        self.assertEqual(sensors.get_refresh_status()["gbfs_poll_state"]["vehicle_status"]["status"], 304)
        self.assertEqual(len(trips.get_available_vehicles_at_hub(get_state(), "HUB-01")), 1)

    def test_gbfs_partial_failure_preserves_fleet_and_reservation_until_confirmed_empty(self):
        vehicle_feed = FEEDS[VEHICLES_URL]

        def conditional(url, **kwargs):
            if url == STATION_URL:
                return FEEDS[url], None, None, 200
            if isinstance(vehicle_feed, Exception):
                raise vehicle_feed
            return vehicle_feed, None, None, 200

        with patch.object(gbfs, "_FEED_DOCUMENT_CACHE", {}), patch.object(
            gbfs, "get_json", return_value=(DISCOVERY_DOC, {})
        ), patch.object(gbfs, "get_json_conditional", side_effect=conditional):
            self.assertGreater(refresh_gbfs()["accepted"], 0)
            reservation = discovery.create_reservation(get_state(), "STU-001", "HUB-01")
            for response in (SensorSourceError("vehicle endpoint failed"), {"data": {"vehicles": [{}]}}):
                with self.subTest(response=response):
                    vehicle_feed = response
                    refresh_gbfs()
                    self.assertEqual(sensors.get_refresh_status()["last_result"], "failure")
                    row = self.record("reservations", "reservation_id", reservation["reservation_id"])
                    self.assertEqual(row["status"], "PENDING")
                    self.assertEqual(len(trips.get_available_vehicles_at_hub(get_state(), "HUB-01")), 1)
            vehicle_feed = {"data": {"vehicles": []}}
            refresh_gbfs()
        self.assertEqual(sensors.get_refresh_status()["last_result"], "success")
        self.assertEqual(self.record("reservations", "reservation_id", reservation["reservation_id"])["status"], "CANCELLED")

    def test_gbfs_304_recovers_when_cached_body_has_a_different_validator(self):
        vehicle_responses = iter((
            (FEEDS[VEHICLES_URL], "v1", None, 200),
            ({"data": {"vehicles": [{}]}}, "v2", None, 200),
            (None, "v1", None, 304),
        ))

        def conditional(url, **kwargs):
            return next(vehicle_responses) if url == VEHICLES_URL else (FEEDS[url], "s1", None, 200)

        def get_json(url):
            if url == DISCOVERY_URL:
                return DISCOVERY_DOC, {}
            return FEEDS[url], {"ETag": "v1"}

        with patch.object(gbfs, "_FEED_DOCUMENT_CACHE", {}), patch.object(
            gbfs, "get_json", side_effect=get_json
        ) as full_get, patch.object(gbfs, "get_json_conditional", side_effect=conditional):
            self.assertGreater(refresh_gbfs()["accepted"], 0)
            refresh_gbfs()
            self.assertEqual(sensors.get_refresh_status()["last_result"], "failure")
            self.assertGreater(refresh_gbfs()["accepted"], 0)
            full_get.assert_any_call(VEHICLES_URL)
        self.assertEqual(sensors.get_refresh_status()["last_result"], "success")

    def _open_what_if_schedule(self):
        state = get_state()
        reservation = discovery.create_reservation(state, "STU-001", "HUB-01")
        pickup = trips.pickup_vehicle(
            state, "STU-001", reservation["reservation_id"], "EV-001", reservation["pickup_code"],
        )
        self.assertTrue(trips.return_vehicle(state, "STU-001", pickup["trip"]["trip_id"], "HUB-01", 27)["ok"])
        snapshot = simulation.get_network_snapshot(get_state(), "HUB-01")
        result = simulation.run_simulation("metro_demand_surge", {"base_demand": 6, "increase_percent": 100}, snapshot)
        suggestion = next(row for row in simulation.generate_recommendations(result) if "EV-001" in row.get("vehicle_ids", []))
        self.assertEqual(suggestion["nav_target"], "charging")
        app = AppTest.from_file(str(REPO / "app.py"), default_timeout=30).run()
        app.button(key="quick_demo_op").click().run()
        app.session_state["sub04_whatif_recommendation"] = {
            "action": suggestion["action"], "hub_id": "HUB-01", "page": "charging", "vehicle_ids": suggestion["vehicle_ids"],
        }
        app.session_state["sub04_selected_hub"] = "HUB-01"
        app.button(key="operator_nav_button_schedule").click().run()
        self.assertFalse(app.exception)
        return app

    def test_what_if_active_charge_blocks_pickup_until_completion(self):
        app = self._open_what_if_schedule()
        app.button(key="sub04_whatif_schedule_create").click().run()
        draft = get_state()["charging_schedules"][0]
        app.button(key=f"sub04_confirm_{draft['schedule_id']}").click().run()
        schedule = get_state()["charging_schedules"][0]
        self.assertEqual(schedule["status"], "CONFIRMED")
        start = datetime.fromisoformat(schedule["start_time"])
        self.assertEqual(self.record("vehicles", "vehicle_id", "EV-001")["status"], "AVAILABLE")
        with patch.object(charging, "_now", return_value=start):
            running = charging.update_charging_progress(get_state(), schedule["schedule_id"], 10)
            self.assertEqual(running["status"], "IN_USE")
            self.assertEqual(self.record("vehicles", "vehicle_id", "EV-001")["status"], "CHARGING")
            reservation = discovery.create_reservation(get_state(), "STU-001", "HUB-01", now=start)

            def pickup():
                return trips.pickup_vehicle(
                    get_state(), "STU-001", reservation["reservation_id"], "EV-001", reservation["pickup_code"], now=start,
                )

            self.assertFalse(pickup()["ok"])
            # A database written by previous versions may still store AVAILABLE.
            with self.edit_state() as state:
                next(vehicle for vehicle in state["vehicles"] if vehicle["vehicle_id"] == "EV-001")["status"] = "AVAILABLE"
            self.assertFalse(pickup()["ok"])
            self.assertFalse(operations.create_dispatch_order("HUB-01", "HUB-02", ["EV-001"])["ok"])
            completed = charging.update_charging_progress(get_state(), schedule["schedule_id"], 100)
            self.assertEqual(completed["status"], "COMPLETED")
            self.assertTrue(pickup()["ok"])

    def test_invalid_what_if_time_leaves_no_request_or_schedule(self):
        app = self._open_what_if_schedule()
        yesterday = datetime.now().astimezone().date() - timedelta(days=1)
        app.date_input(key="sub04_whatif_schedule_day_vehicle_EV-001").set_value(yesterday).run()
        app.date_input(key="sub04_whatif_schedule_end_day_vehicle_EV-001").set_value(yesterday).run()
        app.button(key="sub04_whatif_schedule_create").click().run()
        self.assertTrue(app.error)
        self.assertFalse(app.exception)
        self.assertFalse(get_state()["shared_charging_requests"])
        self.assertFalse(get_state()["charging_schedules"])

    def test_check_db_reads_actual_schema_and_does_not_create_missing_database(self):
        directory = Path(os.environ["EMOBILITY_DATA_DIR"])
        path = directory / "operational_emobility.sqlite"

        def run(*args):
            return subprocess.run([sys.executable, "-B", *args], cwd=REPO, capture_output=True,
                                  text=True, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"})

        missing = run("check_db.py")
        self.assertEqual(missing.returncode, 1, missing.stderr)
        self.assertFalse(path.exists())
        seeded = run("-c", "from shared.state import get_state; get_state()")
        self.assertEqual(seeded.returncode, 0, seeded.stderr)
        before = path.read_bytes()
        inspected = run("check_db.py")
        self.assertEqual(inspected.returncode, 0, inspected.stderr)
        self.assertIn("HUB-01", inspected.stdout)
        self.assertIn("Charging points", inspected.stdout)
        self.assertEqual(path.read_bytes(), before)
