"""PLUG Charging OCPI 2.2.1 adapter for live EVSE availability."""

from __future__ import annotations

from typing import Any

from modules.sensors.http import SensorSourceError, get_json

_BASE = "https://plugcharging.co.uk/ocpi/versions"
_STATUS_MAP = {
    "AVAILABLE": "AVAILABLE",
    "CHARGING": "IN_USE",
    "BLOCKED": "UNAVAILABLE",
    "INOPERATIVE": "UNAVAILABLE",
    "OUTOFORDER": "UNAVAILABLE",
    "PLANNED": "UNAVAILABLE",
    "REMOVED": "UNAVAILABLE",
    "RESERVED": "RESERVED",
    "UNKNOWN": "UNKNOWN",
}


def read_feed(api_key: str, location_map: dict[str, str] | None = None) -> list[dict[str, Any]]:
    """Follow OCPI version discovery and normalize locations/EVSEs/connectors."""
    if not api_key:
        raise SensorSourceError("Thiếu Plug Charging API key trong Streamlit secrets.")
    headers = {"Authorization": f"Token {api_key}"}
    versions, _ = get_json(_BASE, headers)
    version_rows = versions.get("data", [])
    selected = next((row for row in version_rows if row.get("version") == "2.2.1"), None)
    if not selected or not selected.get("url"):
        raise SensorSourceError("Plug Charging không công bố OCPI 2.2.1 trong endpoint versions.")
    version_doc, _ = get_json(selected["url"], headers)
    endpoints = version_doc.get("data", {}).get("endpoints", [])
    locations_url = next((item.get("url") for item in endpoints if item.get("identifier") == "locations"), None)
    if not locations_url:
        raise SensorSourceError("Không tìm thấy OCPI locations endpoint.")
    locations_doc, _ = get_json(locations_url, headers)
    locations = locations_doc.get("data", [])
    location_map = location_map or {}
    events: list[dict[str, Any]] = []
    for location in locations:
        source_location_id = str(location.get("id") or "")
        if not source_location_id:
            continue
        mapped = location_map.get(source_location_id)
        observed_at = location.get("last_updated")
        for evse in location.get("evses", []):
            source_evse_id = str(evse.get("uid") or evse.get("evse_id") or "")
            if not source_evse_id:
                continue
            status = str(evse.get("status", "UNKNOWN")).upper()
            entity_id = f"PLUG:{source_location_id}:{source_evse_id}"
            events.append({
                "sensor_id": f"PLUG:{source_evse_id}",
                "hub_id": mapped,
                "source_hub_id": source_location_id,
                "source_entity_id": source_evse_id,
                "entity_type": "charging_point",
                "entity_id": entity_id,
                "metric": "connector_status",
                "value": _STATUS_MAP.get(status, "UNKNOWN"),
                "unit": "state",
                "observed_at": evse.get("last_updated") or observed_at,
                "quality": "VALID" if status in _STATUS_MAP else "UNKNOWN",
                "source": "Plug Charging OCPI 2.2.1",
            })
            for connector in evse.get("connectors", []):
                watts = connector.get("max_electric_power")
                if watts is None:
                    continue
                try:
                    power_kw = round(float(watts) / 1000, 3)
                except (TypeError, ValueError):
                    continue
                events.append({
                    "sensor_id": f"PLUG:{source_evse_id}:{connector.get('id', 'connector')}",
                    "hub_id": mapped,
                    "source_hub_id": source_location_id,
                    "source_entity_id": source_evse_id,
                    "entity_type": "charging_point",
                    "entity_id": entity_id,
                    "metric": "rated_power",
                    "value": power_kw,
                    "unit": "kW",
                    "observed_at": evse.get("last_updated") or observed_at,
                    "quality": "VALID",
                    "source": "Plug Charging OCPI 2.2.1",
                })
    if not locations:
        raise SensorSourceError("Plug Charging trả danh sách locations rỗng.")
    return events
