"""Verify live GBFS & Plug Charging sync across Student and Operator workflows."""

from __future__ import annotations

from datetime import datetime, timedelta
from unittest.mock import patch

from modules.sensors import service as sensors
from modules.sub01 import service as discovery
from modules.sub02 import service as trips
from modules.sub03 import service as parking
from modules.sub04 import service as charging
from modules.sub05 import service as operations
from modules.sub05.ui import _sensor_settings
from shared import state as storage
from tests.sqlite_fixtures import SQLiteTestCase

_GBFS_STATION_MAP = {f"station-{index}": f"HUB-0{index + 1}" for index in range(5)}
_PLUG_LOCATION_MAP = {f"loc-{index}": f"HUB-0{index % 5 + 1}" for index in range(25)}
_GBFS_STATION_BOUNDARIES = (20, 30, 35, 38, 40)


def _fake_gbfs_feed(
    discovery_url: str,
    station_map: dict[str, str] | None = None,
    poll_state: dict | None = None,
):
    observed = datetime.now().astimezone().isoformat(timespec="seconds")
    events = []
    # All source stations are explicitly crosswalked to local Hubs in these tests.
    for idx in range(40):
        v_id = f"dott-veh-{idx:03d}"
        station_index = next(
            station
            for station, boundary in enumerate(_GBFS_STATION_BOUNDARIES)
            if idx < boundary
        )
        source_station_id = f"station-{station_index}"
        hub_id = (station_map or {}).get(source_station_id)
        v_type = "dott_bicycle" if idx % 2 == 0 else "dott_scooter"
        events.extend([
            {
                "sensor_id": f"GBFS:dott-dubai:{v_id}",
                "hub_id": hub_id,
                "source_hub_id": source_station_id,
                "source_entity_id": v_id,
                "entity_type": "vehicle",
                "entity_id": f"GBFS:dott-dubai:{v_id}",
                "metric": "vehicle_status",
                "value": "AVAILABLE",
                "unit": "state",
                "observed_at": observed,
                "quality": "VALID",
                "source": "GBFS:dott-dubai",
            },
            {
                "sensor_id": f"GBFS:dott-dubai:{v_id}",
                "hub_id": hub_id,
                "source_hub_id": source_station_id,
                "source_entity_id": v_id,
                "entity_type": "vehicle",
                "entity_id": f"GBFS:dott-dubai:{v_id}",
                "metric": "vehicle_type",
                "value": v_type,
                "unit": "type",
                "observed_at": observed,
                "quality": "VALID",
                "source": "GBFS:dott-dubai",
            },
            {
                "sensor_id": f"GBFS:dott-dubai:{v_id}",
                "hub_id": hub_id,
                "source_hub_id": source_station_id,
                "source_entity_id": v_id,
                "entity_type": "vehicle",
                "entity_id": f"GBFS:dott-dubai:{v_id}",
                "metric": "battery_level",
                "value": 85.0,
                "unit": "%",
                "observed_at": observed,
                "quality": "VALID",
                "source": "GBFS:dott-dubai",
            },
            {
                "sensor_id": f"GBFS:dott-dubai:{v_id}",
                "hub_id": hub_id,
                "source_hub_id": source_station_id,
                "source_entity_id": v_id,
                "entity_type": "vehicle",
                "entity_id": f"GBFS:dott-dubai:{v_id}",
                "metric": "range_meters",
                "value": 18500.0,
                "unit": "m",
                "observed_at": observed,
                "quality": "VALID",
                "source": "GBFS:dott-dubai",
            },
        ])
    return "dott-dubai", events, poll_state or {}


def _fake_plug_feed(api_key: str, location_map: dict[str, str] | None = None):
    observed = datetime.now().astimezone().isoformat(timespec="seconds")
    events = []
    # All source locations are explicitly crosswalked to local Hubs in these tests.
    for idx in range(100):
        evse_id = f"evse-{idx:03d}"
        source_location_id = f"loc-{idx // 4}"
        hub_id = (location_map or {}).get(source_location_id)
        status = "AVAILABLE" if idx % 5 != 0 else "IN_USE"
        events.extend([
            {
                "sensor_id": f"PLUG:{evse_id}",
                "hub_id": hub_id,
                "source_hub_id": source_location_id,
                "source_entity_id": evse_id,
                "entity_type": "charging_point",
                "entity_id": f"PLUG:loc-{idx // 4}:{evse_id}",
                "metric": "connector_status",
                "value": status,
                "unit": "state",
                "observed_at": observed,
                "quality": "VALID",
                "source": "Plug Charging OCPI 2.2.1",
            },
            {
                "sensor_id": f"PLUG:{evse_id}:1",
                "hub_id": hub_id,
                "source_hub_id": source_location_id,
                "source_entity_id": evse_id,
                "entity_type": "charging_point",
                "entity_id": f"PLUG:loc-{idx // 4}:{evse_id}",
                "metric": "rated_power",
                "value": 22.0,
                "unit": "kW",
                "observed_at": observed,
                "quality": "VALID",
                "source": "Plug Charging OCPI 2.2.1",
            },
        ])
    return events


class SensorLiveSyncTests(SQLiteTestCase):
    def test_collect_live_syncs_gbfs_and_plug_for_both_student_and_operator(self):
        with (
            patch("modules.sensors.gbfs.read_feed", side_effect=_fake_gbfs_feed),
            patch("modules.sensors.plug_ocpi.read_feed", side_effect=_fake_plug_feed),
        ):
            result = sensors.collect_live(
                gbfs_url="https://gbfs.api.ridedott.com/public/v2/dubai/gbfs.json",
                plug_api_key="plg_test_key",
                gbfs_station_map=_GBFS_STATION_MAP,
                plug_location_map=_PLUG_LOCATION_MAP,
            )
            self.assertGreater(result["accepted"], 0)

        state = storage.get_state()
        self.assertEqual(len(state["vehicles"]), 40)
        self.assertEqual(len(state["charging_points"]), 100)
        self.assertEqual(
            {
                hub_id: sum(vehicle["hub_id"] == hub_id for vehicle in state["vehicles"])
                for hub_id in _GBFS_STATION_MAP.values()
            },
            {"HUB-01": 20, "HUB-02": 10, "HUB-03": 5, "HUB-04": 3, "HUB-05": 2},
        )
        self.assertTrue(all(v["vehicle_id"].startswith("DOTT-") for v in state["vehicles"]))
        self.assertTrue(all(cp["charging_point_id"].startswith("PLUG-") for cp in state["charging_points"]))
        self.assertTrue(all(cp["power_kw"] == 22.0 for cp in state["charging_points"]))

        # Student (SUB-01) and Operator (SUB-05) read the exact same live counts.
        student_hubs = {h["hub_id"]: h for h in discovery.get_hub_list(state)}
        operator_hubs = {h["hub_id"]: h for h in operations.get_network_dashboard()["hubs"]}
        for hub_id, s_hub in student_hubs.items():
            o_hub = operator_hubs[hub_id]
            self.assertEqual(s_hub["available_vehicle_count"], o_hub["vehicles"]["free"])
            self.assertEqual(s_hub["total_vehicle_count"], o_hub["vehicles"]["total"])
            self.assertEqual(s_hub["available_charging_point_count"], o_hub["charging"]["free"])
            self.assertEqual(s_hub["total_charging_point_count"], o_hub["charging"]["total"])

        # Student can reserve and pick up a live GBFS vehicle, and Operator sees it IN_USE.
        hub_with_vehicle = next(v["hub_id"] for v in state["vehicles"] if v["status"] == "AVAILABLE")
        rsv = discovery.create_reservation(state, "STU-001", hub_with_vehicle)
        veh = trips.get_available_vehicles_at_hub(state, hub_with_vehicle)[0]
        pickup = trips.pickup_vehicle(state, "STU-001", rsv["reservation_id"], veh["vehicle_id"], rsv["pickup_code"])
        self.assertTrue(pickup["ok"], pickup)

        # Re-running live sync preserves the active trip's IN_USE vehicle and does not overwrite it.
        with (
            patch("modules.sensors.gbfs.read_feed", side_effect=_fake_gbfs_feed),
            patch("modules.sensors.plug_ocpi.read_feed", side_effect=_fake_plug_feed),
        ):
            sensors.collect_live(
                gbfs_url="https://gbfs.api.ridedott.com/public/v2/dubai/gbfs.json",
                plug_api_key="plg_test_key",
                gbfs_station_map=_GBFS_STATION_MAP,
                plug_location_map=_PLUG_LOCATION_MAP,
            )
        refreshed = storage.get_state()
        in_use_veh = next(v for v in refreshed["vehicles"] if v["vehicle_id"] == veh["vehicle_id"])
        self.assertEqual(in_use_veh["status"], "IN_USE")

        # Operator dashboard and Student discovery stay synchronized after pickup.
        student_after = {h["hub_id"]: h for h in discovery.get_hub_list(refreshed)}
        operator_after = {h["hub_id"]: h for h in operations.get_network_dashboard()["hubs"]}
        self.assertEqual(
            student_after[hub_with_vehicle]["available_vehicle_count"],
            operator_after[hub_with_vehicle]["vehicles"]["free"],
        )

    def test_sync_preserves_confirmed_charging_schedule_and_open_incident(self):
        with (
            patch("modules.sensors.gbfs.read_feed", side_effect=_fake_gbfs_feed),
            patch("modules.sensors.plug_ocpi.read_feed", side_effect=_fake_plug_feed),
        ):
            sensors.collect_live(
                gbfs_url="https://gbfs.api.ridedott.com/public/v2/dubai/gbfs.json",
                plug_api_key="plg_test_key",
                gbfs_station_map=_GBFS_STATION_MAP,
                plug_location_map=_PLUG_LOCATION_MAP,
            )
        state = storage.get_state()
        avail_point = next(p for p in state["charging_points"] if p["status"] == "AVAILABLE")
        now = datetime.now().astimezone()
        start = (now + timedelta(hours=1)).replace(second=0, microsecond=0)
        end = start + timedelta(hours=1)
        req = parking.request_charging_at_hub(
            state, "STU-001", avail_point["hub_id"], "59A-88888",
            start.isoformat(), end.isoformat(), 25, 85,
            preferred_point_id=avail_point["charging_point_id"],
        )
        draft = charging.propose_charging_schedule(state, req["request_id"])
        charging.confirm_charging_schedule(state, draft["schedule_id"])

        # Re-sync from live feeds; confirmed Plug point stays RESERVED for the schedule.
        with (
            patch("modules.sensors.gbfs.read_feed", side_effect=_fake_gbfs_feed),
            patch("modules.sensors.plug_ocpi.read_feed", side_effect=_fake_plug_feed),
        ):
            sensors.collect_live(
                gbfs_url="https://gbfs.api.ridedott.com/public/v2/dubai/gbfs.json",
                plug_api_key="plg_test_key",
                gbfs_station_map=_GBFS_STATION_MAP,
                plug_location_map=_PLUG_LOCATION_MAP,
            )
        point_after = next(
            p for p in storage.get_state()["charging_points"]
            if p["charging_point_id"] == avail_point["charging_point_id"]
        )
        self.assertEqual(point_after["status"], "RESERVED")

    def test_start_live_refresh_scheduler_handles_non_empty_config(self):
        with (
            patch.object(sensors, "_AUTO_REFRESH_SCHEDULER_STARTED", False),
            patch("modules.sensors.service.Thread") as thread_cls,
            patch("modules.sensors.service.sync_snapshots_to_operational_state") as sync_mock,
        ):
            started = sensors.start_live_refresh_scheduler(
                gbfs_url="https://gbfs.api.ridedott.com/public/v2/dubai/gbfs.json",
                plug_api_key="plg_test_key",
            )
            self.assertTrue(started)
            sync_mock.assert_not_called()
            self.assertEqual(thread_cls.call_count, 2)

    def test_offline_demo_ignores_configured_providers(self):
        with patch.dict("os.environ", {
            "EMOBILITY_SENSOR_OFFLINE": "1", "GBFS_FEED_URL": "https://feeds.example.invalid/gbfs.json",
        }):
            self.assertEqual(_sensor_settings(), {})
