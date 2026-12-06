"""Verify that sample telemetry cannot become operational supply."""

from copy import deepcopy
from datetime import datetime, timedelta
from unittest.mock import patch

from modules.sensors import service as sensors
from modules.sub01 import service as discovery
from modules.sub02 import service as trips
from modules.sub03 import service as parking
from modules.sub04 import service as charging
from modules.sub05 import service as operations
from modules.sub06 import service as simulation
from shared import state as storage
from shared.sqlite_store import SQLiteStateStore
from tests.sqlite_fixtures import SQLiteTestCase


def sample_event(metric, value, *, kind="vehicle", entity="sample-bike"):
    return {
        "sensor_id": entity, "entity_type": kind, "entity_id": entity,
        "source_entity_id": entity, "source_hub_id": "external-hub", "hub_id": "HUB-01",
        "metric": metric, "value": value, "unit": "",
        "source": "GBFS fixture" if kind == "vehicle" else "Plug Charging fixture",
        "quality": "SAMPLE_MAPPED",
        "observed_at": (datetime.now().astimezone() - timedelta(hours=3)).isoformat(),
    }


class SensorIsolationTests(SQLiteTestCase):
    def test_unmapped_gbfs_vehicles_do_not_replace_local_hub_fleet(self):
        observed = datetime.now().astimezone().isoformat(timespec="seconds")
        events = []
        for index in range(40):
            vehicle_id = f"foreign-bike-{index:03d}"
            for metric, value, unit in (
                ("vehicle_status", "AVAILABLE", "state"),
                ("battery_level", 85, "%"),
            ):
                events.append({
                    "sensor_id": vehicle_id,
                    "hub_id": None,
                    "source_hub_id": f"foreign-station-{index % 5}",
                    "source_entity_id": vehicle_id,
                    "entity_type": "vehicle",
                    "entity_id": vehicle_id,
                    "metric": metric,
                    "value": value,
                    "unit": unit,
                    "observed_at": observed,
                    "quality": "VALID",
                    "source": "GBFS foreign-network",
                })

        with patch(
            "modules.sensors.gbfs.read_feed",
            return_value=("foreign-network", events, {}),
        ):
            sensors.collect_live(gbfs_url="https://gbfs.example.invalid/gbfs.json")

        vehicles = storage.get_state()["vehicles"]
        self.assertEqual(len(vehicles), 50)
        self.assertTrue(all(not vehicle.get("source_entity_id") for vehicle in vehicles))
        current = storage.get_state()
        self.assertFalse(current["sensor_snapshots"]["GBFS"]["entities"])
        self.assertIn("chưa được ánh xạ", current["sensor_refresh"]["last_sources"]["GBFS"])

    def test_legacy_synthetic_hub_assignments_are_excluded_from_provider_snapshots(self):
        state = {
            "sensor_snapshots": {
                "GBFS": {
                    "entities": [{
                        "hub_id": "HUB-01",
                        "source_entity_id": "foreign-bike",
                        "entity_type": "vehicle",
                        "quality": "SAMPLE_MAPPED",
                        "metrics": {"vehicle_status": "AVAILABLE"},
                    }],
                },
            },
        }

        snapshots = sensors._latest_sensor_snapshots(state)

        self.assertEqual(snapshots["GBFS"]["entities"], [])
        self.assertNotIn("hub_mapping_version", state["sensor_snapshots"]["GBFS"])

    def test_external_samples_leave_returned_vehicle_and_charging_supply_unchanged(self):
        reservation = discovery.create_reservation(self.state, "STU-001", "HUB-01")
        pickup = trips.pickup_vehicle(self.state, "STU-001", reservation["reservation_id"],
                                      "EV-001", reservation["pickup_code"])
        self.assertTrue(pickup["ok"], pickup)
        result = trips.return_vehicle(self.state, "STU-001", pickup["trip"]["trip_id"], "HUB-01", 12)
        self.assertTrue(result["ok"], result)
        before = deepcopy(self.state)
        incoming = [sample_event("vehicle_status", "AVAILABLE"), sample_event("battery_level", 90)]
        incoming.extend(sample_event("connector_status", "AVAILABLE", kind="charging_point", entity=f"ext-{idx}")
                        for idx in range(6))
        self.assertEqual(sensors._persist_events(incoming), len(incoming))

        for key in ("vehicles", "parking_spaces", "charging_points", "charging_schedules", "shared_charging_requests"):
            self.assertEqual(storage.get_state()[key], before[key])
        self.assertEqual(sensors.get_hub_summaries()["HUB-01"]["connector_total"], 6)
        self.assertEqual(sensors.get_hub_summaries()["HUB-01"]["battery_average"], 90)
        point_rows = charging.get_charging_resources(self.state, "HUB-01")["points"]
        self.assertEqual(len(point_rows), 4)
        snapshot = simulation.get_network_snapshot(self.state, "HUB-01")
        self.assertEqual(len(snapshot["records"]["charging_points"]), len(before["charging_points"]))

    def test_sample_cannot_allow_booking_when_local_fleet_has_no_usable_vehicles(self):
        with self.edit_state() as state:
            for vehicle in state["vehicles"]:
                if vehicle["hub_id"] == "HUB-01":
                    vehicle.update(status="UNAVAILABLE", incident_blocked=True)
        sensors._persist_events([sample_event("vehicle_status", "AVAILABLE")])
        self.assertEqual(sensors.get_hub_summaries()["HUB-01"]["available_vehicles"], 1)
        self.assertFalse(trips.get_available_vehicles_at_hub(self.state, "HUB-01"))
        self.assertEqual(discovery.get_hub_details(self.state, "HUB-01")["available_vehicle_count"], 0)
        dashboard = operations.get_network_dashboard()
        self.assertEqual(dashboard["hubs"][0]["vehicles"]["free"], 0)
        with self.assertRaisesRegex(ValueError, "không còn đủ xe"):
            discovery.create_reservation(self.state, "STU-001", "HUB-01")
        self.assertFalse(storage.get_state()["reservations"])

    def test_operations_survive_new_connections_and_sensor_csv_has_its_own_path(self):
        reservation = discovery.create_reservation(self.state, "STU-001", "HUB-01")
        original = storage._OPERATIONAL_STORE
        separate = SQLiteStateStore(original.path, storage._seed_data, original.table)
        loaded = {}
        separate.load_into(loaded)
        self.assertEqual(loaded["reservations"][0]["reservation_id"], reservation["reservation_id"])
        count = sensors.collect()["accepted"]
        self.assertGreater(count, 0)
        self.assertEqual(sensors._csv_path().parent, original.path.parent)
        self.assertIn("DemoSensorAdapter", sensors.get_csv_content())

    def test_private_charging_requires_plate_then_reuses_its_own_parking_window(self):
        now = datetime.now().astimezone()
        start, end = now + timedelta(hours=1), now + timedelta(hours=2)
        arguments = (start.isoformat(), end.isoformat(), 30, 85)
        with self.assertRaisesRegex(ValueError, "nhập biển số"):
            parking.request_charging_at_hub(self.state, "STU-001", "HUB-03", "", *arguments)
        self.assertFalse(self.state["parking_reservations"])
        self.assertFalse(self.state["charging_requests"])
        req = parking.request_charging_at_hub(self.state, "STU-001", "HUB-03", "59A-12345", *arguments)
        self.assertEqual(req["license_plate"], "59A-12345")
        self.assertEqual(req["reservation_id"], self.state["parking_reservations"][0]["reservation_id"])
