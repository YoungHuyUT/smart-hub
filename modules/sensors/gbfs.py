"""GBFS real-time vehicle and station feed adapter."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from threading import Lock
from typing import Any

from modules.sensors.http import SensorSourceError, get_json, get_json_conditional

_FEED_CACHE_LOCK = Lock()
_FEED_DOCUMENT_CACHE: dict[str, tuple[str | None, str | None, dict[str, Any]]] = {}


def _localized_data(document: dict[str, Any]) -> dict[str, Any]:
    """Unwrap GBFS 2.x language objects while retaining the 3.x payload shape."""
    data = document.get("data", {})
    if not isinstance(data, dict):
        return {}
    if any(key in data for key in ("feeds", "system_id", "stations", "vehicles", "bikes")):
        return data
    return next(
        (value for value in data.values() if isinstance(value, dict)),
        {},
    )


def _feed_urls(discovery_url: str) -> tuple[dict[str, str], dict[str, Any]]:
    document, _ = get_json(discovery_url)
    feeds = _localized_data(document).get("feeds", [])
    urls = {feed.get("name"): feed.get("url") for feed in feeds if feed.get("name") and feed.get("url")}
    if not urls:
        raise SensorSourceError("GBFS discovery không có danh sách feeds.")
    return urls, document


def _feed(
    urls: dict[str, str],
    *names: str,
    poll_state: dict | None = None,
    feed_name: str | None = None
) -> tuple[dict[str, Any] | None, dict | None]:
    """Fetch a feed with conditional GET. Returns (document, updated_poll_state_for_feed)."""
    url = next((urls[name] for name in names if name in urls), None)
    if not url:
        return None, None

    # Get previous poll state for this feed
    prev_state = (poll_state or {}).get(feed_name, {}) if feed_name else {}
    prev_etag = prev_state.get("etag")
    prev_last_modified = prev_state.get("last_modified")

    document, new_etag, new_last_modified, status = get_json_conditional(
        url, etag=prev_etag, last_modified=prev_last_modified
    )
    if status == 304:
        with _FEED_CACHE_LOCK:
            cached = _FEED_DOCUMENT_CACHE.get(url)
        if cached is not None and cached[:2] == (prev_etag, prev_last_modified):
            document = cached[2]
        else:
            document, headers = get_json(url)
            new_etag = headers.get("ETag")
            new_last_modified = headers.get("Last-Modified")
            status = 200
    if not isinstance(document, dict):
        raise SensorSourceError("GBFS trả payload JSON không đúng cấu trúc.")
    with _FEED_CACHE_LOCK:
        _FEED_DOCUMENT_CACHE[url] = (new_etag, new_last_modified, document)

    updated_state = None
    if feed_name:
        updated_state = {
            "etag": new_etag,
            "last_modified": new_last_modified,
            "last_poll_time": datetime.now().astimezone().isoformat(),
            "status": status,
        }

    return document, updated_state


def _value_time(document: dict[str, Any] | None, item: dict[str, Any] | None = None) -> str | None:
    value = (item or {}).get("last_reported") or (document or {}).get("last_updated")
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value).astimezone().isoformat(timespec="seconds")
    return str(value) if value else None


def _mapped_hub(source_station_id: str | None, station_map: dict[str, str]) -> str | None:
    return station_map.get(str(source_station_id)) if source_station_id is not None else None


def read_feed(
    discovery_url: str,
    station_map: dict[str, str] | None = None,
    poll_state: dict[str, dict[str, Any]] | None = None,
) -> tuple[str, list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Read available vehicle/battery and station counts from a public GBFS system."""
    urls, discovery = _feed_urls(discovery_url)
    feed_jobs = {
        "system_information": ("system_information",),
        "station_information": ("station_information",),
        "station_status": ("station_status",),
        "vehicle_status": ("vehicle_status", "free_bike_status"),
    }
    documents: dict[str, dict[str, Any]] = {}
    updated_poll_state: dict[str, dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=4, thread_name_prefix="gbfs-feed") as pool:
        futures = {
            pool.submit(
                _feed, urls, *names, poll_state=poll_state, feed_name=feed_name
            ): feed_name
            for feed_name, names in feed_jobs.items()
        }
        for future in as_completed(futures):
            feed_name = futures[future]
            try:
                document, state = future.result()
                documents[feed_name] = document or {}
                if state is not None:
                    updated_poll_state[feed_name] = state
            except SensorSourceError as exc:
                if feed_name == "vehicle_status":
                    raise SensorSourceError(f"GBFS vehicle_status: {exc}") from exc
    system = documents.get("system_information", {})
    system_id = _localized_data(system).get("system_id") or discovery_url.rstrip("/").split("/")[-2]
    stations_doc = documents.get("station_status", {})
    station_info_doc = documents.get("station_information", {})
    vehicles_doc = documents.get("vehicle_status", {})
    station_data = _localized_data(stations_doc)
    vehicle_data = _localized_data(vehicles_doc)
    stations = station_data.get("stations", [])
    station_info = _localized_data(station_info_doc).get("stations", [])
    capacities = {
        str(item.get("station_id")): item.get("capacity")
        for item in station_info
        if item.get("station_id") is not None and item.get("capacity") is not None
    }
    vehicles = vehicle_data.get("vehicles", vehicle_data.get("bikes"))
    if not isinstance(vehicles, list) or any(
        not isinstance(vehicle, dict) or not (vehicle.get("vehicle_id") or vehicle.get("bike_id"))
        for vehicle in vehicles
    ):
        raise SensorSourceError("GBFS thiếu danh sách xe hợp lệ từ vehicle_status hoặc free_bike_status.")
    station_map = station_map or {}
    events: list[dict[str, Any]] = []

    for station in stations:
        source_station_id = str(station.get("station_id", ""))
        if not source_station_id:
            continue
        mapped = _mapped_hub(source_station_id, station_map)
        entity_id = mapped or f"GBFS:{system_id}:{source_station_id}"
        observed_at = _value_time(stations_doc, station)
        total_capacity = capacities.get(source_station_id)
        if total_capacity is None:
            # GBFS station status can also describe total occupied + free docks.
            total_capacity = sum(
                int(station.get(field) or 0)
                for field in ("num_docks_available", "num_docks_disabled", "num_vehicles_available")
            )
        for metric, value, unit in (
            ("available_vehicle_count", station.get("num_vehicles_available"), "vehicle"),
            ("available_dock_count", station.get("num_docks_available"), "dock"),
            ("total_dock_count", total_capacity, "dock"),
            ("station_renting", station.get("is_renting"), "bool"),
            ("station_returning", station.get("is_returning"), "bool"),
        ):
            if value is None:
                continue
            events.append({
                "sensor_id": f"GBFS:{system_id}:{source_station_id}",
                "hub_id": mapped,
                "source_hub_id": source_station_id,
                "source_entity_id": source_station_id,
                "entity_type": "hub",
                "entity_id": entity_id,
                "metric": metric,
                "value": value,
                "unit": unit,
                "observed_at": observed_at,
                "quality": "VALID",
                "source": f"GBFS:{system_id}",
            })

    for vehicle in vehicles:
        source_vehicle_id = str(vehicle.get("vehicle_id") or vehicle["bike_id"])
        source_station_id = vehicle.get("station_id")
        source_station_id = str(source_station_id) if source_station_id is not None else None
        mapped = _mapped_hub(source_station_id, station_map)
        entity_id = f"GBFS:{system_id}:{source_vehicle_id}"
        observed_at = _value_time(vehicles_doc, vehicle)
        status = "UNAVAILABLE" if vehicle.get("is_disabled") else "RESERVED" if vehicle.get("is_reserved") else "AVAILABLE"
        metrics = [("vehicle_status", status, "state")]
        vehicle_type_id = vehicle.get("vehicle_type_id")
        if vehicle_type_id:
            metrics.append(("vehicle_type", str(vehicle_type_id), "type"))
        raw_battery = vehicle.get("current_fuel_percent")
        if raw_battery is not None:
            try:
                battery_percent = float(raw_battery) * 100
            except (TypeError, ValueError):
                battery_percent = None
            if battery_percent is not None and 0 <= battery_percent <= 100:
                metrics.append(("battery_level", round(battery_percent, 1), "%"))
        if vehicle.get("current_range_meters") is not None:
            try:
                metrics.append(("range_meters", float(vehicle["current_range_meters"]), "m"))
            except (TypeError, ValueError):
                pass
        for metric, value, unit in metrics:
            events.append({
                "sensor_id": f"GBFS:{system_id}:{source_vehicle_id}",
                "hub_id": mapped,
                "source_hub_id": source_station_id,
                "source_entity_id": source_vehicle_id,
                "entity_type": "vehicle",
                "entity_id": entity_id,
                "metric": metric,
                "value": value,
                "unit": unit,
                "observed_at": observed_at,
                "quality": "VALID",
                "source": f"GBFS:{system_id}",
            })

    return str(system_id), events, updated_poll_state
