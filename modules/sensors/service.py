"""Sample the current demo state and record normalized sensor telemetry."""

from __future__ import annotations

import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from functools import lru_cache
from hashlib import sha256
import random
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Any, Protocol

from shared.state import atomic, available_vehicle, get_state, incoming_spaces, point_validity


class SensorAdapter(Protocol):
    def readings(self, state: dict[str, Any]) -> list[dict[str, Any]]: ...


class DemoSensorAdapter:
    """Emulate vehicle, parking and charger sensors against the current state."""

    def readings(self, state: dict[str, Any]) -> list[dict[str, Any]]:
        result = []
        observed_at = datetime.now().astimezone().isoformat(timespec="seconds")
        for vehicle in state["vehicles"]:
            result.append({
                "sensor_id": f"BMS-{vehicle['vehicle_id']}", "hub_id": vehicle["hub_id"],
                "entity_type": "vehicle", "entity_id": vehicle["vehicle_id"],
                "metric": "battery_level", "value": vehicle["battery_level"], "unit": "%",
                "observed_at": observed_at,
            })
        for space in state["parking_spaces"]:
            result.append({
                "sensor_id": f"PARK-{space['space_id']}", "hub_id": space["hub_id"],
                "entity_type": "parking_space", "entity_id": space["space_id"],
                "metric": "occupancy", "value": space["status"] != "AVAILABLE", "unit": "bool",
                "observed_at": observed_at,
            })
        for point in state["charging_points"]:
            result.append({
                "sensor_id": f"EVSE-{point['charging_point_id']}", "hub_id": point["hub_id"],
                "entity_type": "charging_point", "entity_id": point["charging_point_id"],
                "metric": "connector_status", "value": point["status"], "unit": "state",
                "observed_at": observed_at,
            })
        return result


_CSV_FIELDS = (
    "sensor_id", "hub_id", "source_hub_id", "source_entity_id", "entity_type", "entity_id",
    "metric", "value", "unit", "observed_at", "received_at", "quality", "source",
)
_AUTO_REFRESH_INTERVAL_SECONDS = 180
_AUTO_REFRESH_BACKOFF_BASE_SECONDS = 60
_AUTO_REFRESH_BACKOFF_MAX_SECONDS = 1800
# Foreign feeds can contain far more resources than the local demo. A random
# 5% sample yields about 19 vehicles and 4-5 EVSEs per Hub for the current feeds.
DEMO_SENSOR_SCALE_RATIO = 0.05
GBFS_DEMO_SAMPLING_VERSION = "five-percent-random-v1"
# Non-uniform demo distribution so a 5% live sample looks like a real network.
# It is only a mapping policy; vehicle and connector records remain API records.
_DEMO_HUB_DISTRIBUTION = {
    "HUB-01": 32,
    "HUB-02": 25,
    "HUB-03": 20,
    "HUB-04": 14,
    "HUB-05": 9,
}
_AUTO_REFRESH_GUARD = Lock()
_AUTO_REFRESH_SCHEDULER_GUARD = Lock()
_AUTO_REFRESH_SCHEDULER_STARTED = False


def _csv_path() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "sensor_telemetry_log.csv"


def get_csv_content() -> str:
    path = _csv_path()
    return path.read_text(encoding="utf-8-sig") if path.exists() else ",".join(_CSV_FIELDS) + "\n"


def _read_persisted_external_events() -> list[dict[str, Any]]:
    """Load provider snapshots from the CSV ledger, whose history exceeds SQLite's UI window."""
    path = _csv_path()
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    numeric_metrics = {"battery_level", "range_meters", "rated_power", "available_vehicle_count", "available_dock_count", "total_dock_count"}
    with path.open("r", encoding="utf-8-sig", newline="") as logfile:
        for row in csv.DictReader(logfile):
            source = row.get("source", "")
            if "GBFS" not in source and "Plug Charging" not in source:
                continue
            value: Any = row.get("value")
            metric = row.get("metric")
            try:
                if metric in numeric_metrics:
                    value = float(value) if metric in {"battery_level", "range_meters", "rated_power"} else int(value)
                elif metric in {"station_renting", "station_returning", "occupancy"}:
                    value = str(value).strip().lower() in {"true", "1", "yes"}
            except (TypeError, ValueError):
                continue
            rows.append({
                **row,
                "value": value,
                "hub_id": row.get("hub_id") or None,
            })
    return rows


def _store_sensor_snapshots(events: list[dict[str, Any]], state: dict[str, Any]) -> None:
    """Keep a complete latest entity inventory per provider, independent of local seed size."""
    latest: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
    provider_sources: dict[str, str] = {}
    for event in events:
        source = str(event.get("source", ""))
        provider = "GBFS" if "GBFS" in source else "Plug Charging" if "Plug Charging" in source else None
        supported_entity = event.get("entity_type") in {"vehicle", "charging_point"}
        supported_entity = supported_entity or (provider == "GBFS" and event.get("entity_type") == "hub")
        if not provider or not supported_entity:
            continue
        hub_id = event.get("hub_id")
        source_id = str(event.get("source_entity_id") or event.get("entity_id") or "")
        metric = str(event.get("metric", ""))
        if not hub_id or not source_id or not metric:
            continue
        provider_sources[provider] = source
        key = (provider, str(hub_id), str(event["entity_type"]), source_id, metric)
        previous = latest.get(key)
        if previous is None or str(event.get("received_at") or event.get("observed_at") or "") >= str(
            previous.get("received_at") or previous.get("observed_at") or ""
        ):
            latest[key] = event

    entities: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for (provider, hub_id, entity_type, source_id, metric), event in latest.items():
        key = (provider, hub_id, entity_type, source_id)
        item = entities.setdefault(key, {
            "hub_id": hub_id,
            "source_hub_id": event.get("source_hub_id"),
            "source_entity_id": source_id,
            "entity_type": entity_type,
            "source": provider_sources[provider],
            "metrics": {},
            "observed_at": event.get("observed_at"),
            "received_at": event.get("received_at"),
            "quality": event.get("quality", "VALID"),
        })
        item["metrics"][metric] = event.get("value")
        item["observed_at"] = max(str(item.get("observed_at") or ""), str(event.get("observed_at") or "")) or None
        item["received_at"] = max(str(item.get("received_at") or ""), str(event.get("received_at") or "")) or None

    snapshots = state.setdefault("sensor_snapshots", {})
    for provider in provider_sources:
        items = [
            item for (item_provider, _, _, _), item in entities.items()
            if item_provider == provider
        ]
        snapshots[provider] = {
            "source": provider_sources[provider],
            "captured_at": max((item.get("received_at") or "" for item in items), default=None),
            "demo_sampling": GBFS_DEMO_SAMPLING_VERSION if provider == "GBFS" else None,
            "entities": sorted(
                items,
                key=lambda item: (item["hub_id"], item["source_entity_id"]),
            ),
        }


@lru_cache(maxsize=1)
def _cached_csv_sensor_snapshots(modified_ns: int, file_size: int) -> dict[str, Any]:
    """Build full provider snapshots once per CSV revision, not once per UI rerun."""
    events = _read_persisted_external_events()
    latest_by_provider: dict[str, str] = {}
    for event in events:
        source = str(event.get("source", ""))
        provider = "GBFS" if "GBFS" in source else "Plug Charging" if "Plug Charging" in source else None
        if provider:
            received_at = str(event.get("received_at") or "")
            latest_by_provider[provider] = max(latest_by_provider.get(provider, ""), received_at)
    # A CSV is an append-only history. Limit each provider to its latest fetched
    # batch so rotated/removed source IDs don't inflate the current inventory.
    current_events = [
        event for event in events
        if latest_by_provider.get(
            "GBFS" if "GBFS" in str(event.get("source", ""))
            else "Plug Charging" if "Plug Charging" in str(event.get("source", ""))
            else ""
        ) == str(event.get("received_at") or "")
    ]
    gbfs_rows = [event for event in current_events if "GBFS" in str(event.get("source", ""))]
    if gbfs_rows:
        sampled_vehicles, ratio = _scale_gbfs_vehicle_events(gbfs_rows)
        sampled_stations = _scale_gbfs_station_events(
            gbfs_rows, ratio or DEMO_SENSOR_SCALE_RATIO
        )
        current_events = [
            event for event in current_events
            if "GBFS" not in str(event.get("source", ""))
        ]
        current_events.extend(event for event in sampled_stations if event.get("entity_type") != "vehicle")
        current_events.extend(event for event in sampled_vehicles if event.get("entity_type") == "vehicle")
    plug_rows = [event for event in current_events if "Plug Charging" in str(event.get("source", ""))]
    if plug_rows:
        scaled_plug, _ = _sample_entity_events(
            plug_rows, entity_type="charging_point", ratio=ratio if gbfs_rows else DEMO_SENSOR_SCALE_RATIO
        )
        current_events = [
            event for event in current_events
            if "Plug Charging" not in str(event.get("source", ""))
        ] + scaled_plug
    state: dict[str, Any] = {"sensor_snapshots": {}}
    _store_sensor_snapshots(current_events, state)
    return state["sensor_snapshots"]


_LEGACY_SNAPSHOT_VIEW_LOCK = Lock()
_LEGACY_SNAPSHOT_VIEW_RAW: dict[str, Any] | None = None
_LEGACY_SNAPSHOT_VIEW: dict[str, Any] | None = None


def _latest_sensor_snapshots(state: dict[str, Any]) -> dict[str, Any]:
    global _LEGACY_SNAPSHOT_VIEW_RAW, _LEGACY_SNAPSHOT_VIEW
    snapshots = state.get("sensor_snapshots", {})
    raw_gbfs = snapshots.get("GBFS")
    if not raw_gbfs or raw_gbfs.get("demo_sampling") in {
        GBFS_DEMO_SAMPLING_VERSION,
        "two-percent-random-v1",
    }:
        # A previously scaled 2% snapshot cannot be expanded without refetching
        # its full source feed; keep it visible until the next 5% refresh.
        return snapshots
    with _LEGACY_SNAPSHOT_VIEW_LOCK:
        if _LEGACY_SNAPSHOT_VIEW_RAW is snapshots and _LEGACY_SNAPSHOT_VIEW is not None:
            return _LEGACY_SNAPSHOT_VIEW
        gbfs = dict(raw_gbfs)
        scaled_snapshots = dict(snapshots)
        # Scale old snapshots as a read-only view so What-if snapshotting never
        # mutates the operational database just to prepare a simulation.
        entities = gbfs.get("entities", [])
        groups: dict[str, set[str]] = {}
        for entity in entities:
            if entity.get("entity_type") == "vehicle" and entity.get("hub_id"):
                groups.setdefault(str(entity["hub_id"]), set()).add(
                    str(entity.get("source_entity_id") or "")
                )
        total = sum(len(ids) for ids in groups.values())
        target_total = max(1, int(total * DEMO_SENSOR_SCALE_RATIO + 0.5)) if total else 0
        exact = {hub_id: len(ids) * target_total / total for hub_id, ids in groups.items()} if total else {}
        quotas = {hub_id: int(value) for hub_id, value in exact.items()}
        remainder = target_total - sum(quotas.values())
        for hub_id in sorted(groups, key=lambda key: (-(exact[key] - quotas[key]), key))[:remainder]:
            quotas[hub_id] += 1
        selected: set[tuple[str, str]] = set()
        for hub_id, ids in groups.items():
            ordered = sorted(ids)
            quota = min(len(ordered), quotas.get(hub_id, 0))
            selected.update((hub_id, source_id) for source_id in random.sample(ordered, quota))
        gbfs["entities"] = [
            entity for entity in entities
            if entity.get("entity_type") != "vehicle"
            or (str(entity.get("hub_id") or ""), str(entity.get("source_entity_id") or "")) in selected
        ]
        sample_ratio = len(selected) / total if total else DEMO_SENSOR_SCALE_RATIO
        gbfs["demo_sampling"] = GBFS_DEMO_SAMPLING_VERSION
        scaled_snapshots["GBFS"] = gbfs
        raw_plug = snapshots.get("Plug Charging")
        if raw_plug:
            plug = dict(raw_plug)
            plug_entities = [entity for entity in plug.get("entities", []) if entity.get("entity_type") == "charging_point"]
            by_hub: dict[str, list[str]] = {}
            for entity in plug_entities:
                by_hub.setdefault(str(entity.get("hub_id") or ""), []).append(str(entity.get("source_entity_id") or ""))
            chosen: set[tuple[str, str]] = set()
            source_ids = {hub_id: set(ids) for hub_id, ids in by_hub.items()}
            plug_total = sum(len(ids) for ids in source_ids.values())
            plug_target = max(1, int(plug_total * sample_ratio + 0.5)) if plug_total else 0
            plug_exact = {
                hub_id: len(ids) * plug_target / plug_total
                for hub_id, ids in source_ids.items()
            } if plug_total else {}
            plug_quotas = {hub_id: int(value) for hub_id, value in plug_exact.items()}
            plug_remainder = plug_target - sum(plug_quotas.values())
            for hub_id in sorted(
                source_ids,
                key=lambda key: (-(plug_exact[key] - plug_quotas[key]), key),
            )[:plug_remainder]:
                plug_quotas[hub_id] += 1
            for hub_id, ids in by_hub.items():
                ordered = sorted(source_ids[hub_id])
                quota = min(len(ordered), plug_quotas.get(hub_id, 0))
                chosen.update((hub_id, source_id) for source_id in random.sample(ordered, quota))
            plug["entities"] = [
                entity for entity in plug.get("entities", [])
                if entity.get("entity_type") != "charging_point"
                or (str(entity.get("hub_id") or ""), str(entity.get("source_entity_id") or "")) in chosen
            ]
            scaled_snapshots["Plug Charging"] = plug
        _LEGACY_SNAPSHOT_VIEW_RAW = snapshots
        _LEGACY_SNAPSHOT_VIEW = scaled_snapshots
        return scaled_snapshots


@atomic
def _merge_legacy_snapshot_cache(snapshots: dict[str, Any]) -> None:
    """Warm missing provider snapshots from the old CSV ledger without overwriting newer data."""
    state = get_state()
    persisted = state.setdefault("sensor_snapshots", {})
    for provider, snapshot in snapshots.items():
        current = persisted.get(provider)
        if not current or str(snapshot.get("captured_at") or "") > str(current.get("captured_at") or ""):
            persisted[provider] = snapshot


def _warm_legacy_snapshot_cache() -> None:
    """Read old CSV history off the UI thread once, then persist only the latest inventory."""
    existing = get_state().get("sensor_snapshots", {})
    if existing and {"GBFS", "Plug Charging"}.issubset(existing):
        return
    path = _csv_path()
    try:
        stat = path.stat()
        snapshots = _cached_csv_sensor_snapshots(stat.st_mtime_ns, stat.st_size)
    except OSError:
        return
    if snapshots:
        _merge_legacy_snapshot_cache(snapshots)


def _is_valid(reading: dict[str, Any], state: dict[str, Any]) -> bool:
    entity_key = {"vehicle": "vehicles", "parking_space": "parking_spaces", "charging_point": "charging_points"}.get(reading.get("entity_type"))
    id_key = {"vehicle": "vehicle_id", "parking_space": "space_id", "charging_point": "charging_point_id"}.get(reading.get("entity_type"))
    if not entity_key or not any(x.get(id_key) == reading.get("entity_id") and x.get("hub_id") == reading.get("hub_id") for x in state[entity_key]):
        return False
    metric, value = reading.get("metric"), reading.get("value")
    if metric == "battery_level":
        return reading["entity_type"] == "vehicle" and isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 100
    if metric == "occupancy":
        return reading["entity_type"] == "parking_space" and isinstance(value, bool)
    if metric == "connector_status":
        return reading["entity_type"] == "charging_point" and isinstance(value, str) and value in {"AVAILABLE", "IN_USE", "UNAVAILABLE"}
    return False


def _is_normalized_event(event: dict[str, Any], state: dict[str, Any]) -> bool:
    hub_id = event.get("hub_id")
    if hub_id and not any(hub.get("hub_id") == hub_id for hub in state["hubs"]):
        return False
    metric, value = event.get("metric"), event.get("value")
    if metric == "battery_level":
        return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 100
    if metric == "occupancy":
        return isinstance(value, bool)
    if metric in {"available_vehicle_count", "available_dock_count", "total_dock_count"}:
        return isinstance(value, int) and not isinstance(value, bool) and value >= 0
    if metric in {"station_renting", "station_returning"}:
        return isinstance(value, bool)
    if metric == "vehicle_status":
        return value in {"AVAILABLE", "RESERVED", "UNAVAILABLE"}
    if metric == "vehicle_type":
        return isinstance(value, str) and bool(value.strip())
    if metric == "connector_status":
        return value in {"AVAILABLE", "IN_USE", "UNAVAILABLE", "RESERVED", "UNKNOWN"}
    if metric == "range_meters":
        return isinstance(value, (int, float)) and value >= 0
    if metric == "rated_power":
        return isinstance(value, (int, float)) and value >= 0
    return False


@atomic
def _claim_auto_refresh(force: bool = False) -> bool:
    state = get_state()
    sync = state.setdefault("sensor_refresh", {})
    now = datetime.now().astimezone()
    if not force:
        try:
            due_at = datetime.fromisoformat(sync.get("next_attempt_at", ""))
            if sync.get("last_result") == "success" and sync.get("last_success_at"):
                last_success_at = datetime.fromisoformat(sync["last_success_at"])
                due_at = min(
                    due_at,
                    last_success_at + timedelta(seconds=_AUTO_REFRESH_INTERVAL_SECONDS),
                )
            if due_at > now:
                return False
        except (TypeError, ValueError):
            pass
    try:
        lease_until = datetime.fromisoformat(sync.get("lease_until", ""))
        if lease_until > now:
            return False
    except (TypeError, ValueError):
        pass
    sync["lease_until"] = (now + timedelta(seconds=180)).isoformat(timespec="seconds")
    sync["last_attempt_at"] = now.isoformat(timespec="seconds")
    sync["last_result"] = "running"
    sync["last_sources"] = {}
    return True


@atomic
def _record_refresh_result(
    sources: dict[str, str], *, accepted: int | None = None, received: int | None = None
) -> None:
    state = get_state()
    sync = state.setdefault("sensor_refresh", {})
    now = datetime.now().astimezone()
    successes = [message for message in sources.values() if message.startswith("Đã đọc")]
    failures = 0 if successes else int(sync.get("consecutive_failures", 0)) + 1
    if successes:
        delay = _AUTO_REFRESH_INTERVAL_SECONDS
        sync["last_success_at"] = now.isoformat(timespec="seconds")
    else:
        delay = min(
            _AUTO_REFRESH_BACKOFF_BASE_SECONDS * (2 ** min(failures - 1, 10)),
            _AUTO_REFRESH_BACKOFF_MAX_SECONDS,
        )
    sync.update({
        "last_attempt_at": now.isoformat(timespec="seconds"),
        "next_attempt_at": (now + timedelta(seconds=delay)).isoformat(timespec="seconds"),
        "lease_until": None,
        "consecutive_failures": failures,
        "last_sources": sources,
        "last_result": "success" if successes else "failure",
    })
    if accepted is not None:
        sync["last_accepted"] = accepted
    if received is not None:
        sync["last_received"] = received


@atomic
def _record_refresh_progress(provider: str, message: str) -> None:
    """Publish a provider result as soon as it finishes, without waiting on its peer."""
    state = get_state()
    sync = state.setdefault("sensor_refresh", {})
    sync.setdefault("last_sources", {})[provider] = message


def _auto_refresh_worker(config: dict[str, Any]) -> None:
    try:
        collect_live(**config, _from_scheduler=True)
    except Exception as exc:  # Keep background refresh failures from breaking the UI loop.
        _record_refresh_result({"Background refresh": str(exc) or "Không thể làm mới dữ liệu API."})
    finally:
        _AUTO_REFRESH_GUARD.release()


def schedule_live_refresh(force: bool = False, **config: Any) -> bool:
    """Start one background refresh when the persisted cycle says it is due."""
    if not config.get("gbfs_url") and not config.get("plug_api_key"):
        return False
    if not _AUTO_REFRESH_GUARD.acquire(blocking=False):
        return False
    try:
        if not _claim_auto_refresh(force=force):
            _AUTO_REFRESH_GUARD.release()
            return False
        worker = Thread(target=_auto_refresh_worker, args=(dict(config),), daemon=True)
        worker.start()
        return True
    except Exception:
        _AUTO_REFRESH_GUARD.release()
        raise


def start_live_refresh_scheduler(**config: Any) -> bool:
    """Start one process-wide API refresh loop, independent of the current role/page."""
    global _AUTO_REFRESH_SCHEDULER_STARTED
    if not config.get("gbfs_url") and not config.get("plug_api_key"):
        return False
    with _AUTO_REFRESH_SCHEDULER_GUARD:
        if _AUTO_REFRESH_SCHEDULER_STARTED:
            return False
        _AUTO_REFRESH_SCHEDULER_STARTED = True

    Thread(target=_warm_legacy_snapshot_cache, name="sensor-snapshot-cache", daemon=True).start()

    def run() -> None:
        wake = Event()
        while True:
            try:
                schedule_live_refresh(**config)
            except Exception:
                # The Operator page surfaces provider outcomes; keep the scheduler alive.
                pass
            wake.wait(5)

    Thread(target=run, name="sensor-refresh-scheduler", daemon=True).start()
    return True


def get_refresh_status() -> dict[str, Any]:
    """Return non-secret automatic refresh timing and provider results for Operator UI."""
    return dict(get_state().get("sensor_refresh", {}))


def _assign_sample_hubs(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Assign foreign provider records to existing demo Hubs using stable uneven weights."""
    state = get_state()
    hub_ids = sorted(hub["hub_id"] for hub in state["hubs"])
    if not hub_ids:
        return events
    source_keys = sorted({
        (
            str(event.get("source", "external")),
            str(event.get("source_hub_id") or event.get("source_entity_id") or event.get("sensor_id", "unknown")),
        )
        for event in events
        if not event.get("hub_id")
    })
    weights = [_DEMO_HUB_DISTRIBUTION.get(hub_id, 1) for hub_id in hub_ids]
    total_weight = sum(weights)
    source_hubs = {}
    for key in source_keys:
        digest = sha256("\x1f".join(key).encode("utf-8")).digest()
        pick = int.from_bytes(digest[:8], "big") % total_weight
        for hub_id, weight in zip(hub_ids, weights):
            if pick < weight:
                source_hubs[key] = hub_id
                break
            pick -= weight
    assigned = []
    for event in events:
        if event.get("hub_id"):
            assigned.append(event)
            continue
        provider = str(event.get("source", "external"))
        source_id = str(
            event.get("source_hub_id")
            or event.get("source_entity_id")
            or event.get("sensor_id", "unknown")
        )
        key = (provider, source_id)
        assigned.append({
            **event,
            "hub_id": source_hubs[key],
            "quality": "SAMPLE_MAPPED",
            "source": f"{provider} · dữ liệu mẫu gán vào Hub VN",
        })
    return assigned


def _sample_entity_events(
    events: list[dict[str, Any]], *, entity_type: str, ratio: float | None = None,
    target_per_hub: int | dict[str, int] | None = None,
) -> tuple[list[dict[str, Any]], float]:
    """Select real entities evenly per Hub and return the achieved scale ratio."""
    if ratio is not None and not 0 < ratio <= 1:
        raise ValueError("Tỷ lệ scale sensor phải nằm trong (0, 1].")
    if (ratio is None) == (target_per_hub is None):
        raise ValueError("Cần chỉ định đúng một trong ratio hoặc target_per_hub.")
    groups: dict[str, set[str]] = {}
    for event in events:
        if event.get("entity_type") != entity_type:
            continue
        hub_id = str(event.get("hub_id") or "")
        source_id = str(event.get("source_entity_id") or event.get("entity_id") or "")
        if hub_id and source_id:
            groups.setdefault(hub_id, set()).add(source_id)
    total = sum(len(ids) for ids in groups.values())
    if not total or ratio == 1:
        return events, 1.0

    selected: set[tuple[str, str]] = set()
    quotas: dict[str, int] = {}
    if target_per_hub is None:
        target = max(1, int(total * (ratio or 0) + 0.5))
        exact = {hub_id: len(ids) * target / total for hub_id, ids in groups.items()}
        quotas = {hub_id: int(value) for hub_id, value in exact.items()}
        remainder = target - sum(quotas.values())
        for hub_id in sorted(groups, key=lambda key: (-(exact[key] - quotas[key]), key))[:remainder]:
            quotas[hub_id] += 1
    for hub_id, ids in groups.items():
        ordered = sorted(ids)
        local_target = target_per_hub.get(hub_id, 0) if isinstance(target_per_hub, dict) else target_per_hub
        quota = (
            min(local_target or 0, len(ordered))
            if target_per_hub is not None
            else min(len(ordered), quotas.get(hub_id, 0))
        )
        selected.update((hub_id, source_id) for source_id in random.sample(ordered, quota))

    kept = [
        event for event in events
        if event.get("entity_type") != entity_type
        or (
            str(event.get("hub_id") or ""),
            str(event.get("source_entity_id") or event.get("entity_id") or ""),
        ) in selected
    ]
    return kept, len(selected) / total


def _scale_gbfs_station_events(events: list[dict[str, Any]], ratio: float) -> list[dict[str, Any]]:
    """Aggregate and scale GBFS dock counts per existing local Hub."""
    aggregated: dict[tuple[str, str], dict[str, Any]] = {}
    passthrough = []
    target_metrics = {"available_dock_count", "total_dock_count"}
    for event in events:
        if event.get("entity_type") != "hub" or event.get("metric") not in target_metrics:
            passthrough.append(event)
            continue
        key = (str(event.get("hub_id") or ""), str(event.get("metric")))
        try:
            value = max(0, int(event.get("value") or 0))
        except (TypeError, ValueError):
            continue
        entry = aggregated.setdefault(key, {"value": 0, "event": event})
        entry["value"] += value
    for (hub_id, metric), entry in aggregated.items():
        scaled = int(entry["value"] * ratio + 0.5)
        passthrough.append({
            **entry["event"],
            "sensor_id": f"GBFS:scaled-parking:{hub_id}",
            "source_entity_id": f"scaled-parking:{hub_id}",
            "entity_id": f"GBFS:scaled-parking:{hub_id}",
            "metric": metric,
            "value": scaled,
            "quality": "SAMPLE_MAPPED",
        })
    values_by_hub: dict[str, dict[str, int]] = {}
    for event in passthrough:
        if event.get("metric") in target_metrics and event.get("source_entity_id", "").startswith("scaled-parking:"):
            values_by_hub.setdefault(str(event.get("hub_id")), {})[event["metric"]] = int(event["value"])
    for event in passthrough:
        if event.get("metric") == "available_dock_count" and event.get("source_entity_id", "").startswith("scaled-parking:"):
            hub_values = values_by_hub.get(str(event.get("hub_id")), {})
            if "total_dock_count" in hub_values:
                event["value"] = min(int(event["value"]), hub_values["total_dock_count"])
    return passthrough


def _scale_gbfs_vehicle_events(events: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], float]:
    """Select a random 5% of real API vehicles, proportional to mapped Hub sizes."""
    return _sample_entity_events(events, entity_type="vehicle", ratio=DEMO_SENSOR_SCALE_RATIO)


def get_gbfs_vehicles_for_hub(hub_id: str) -> list[dict[str, Any]]:
    """Return the scaled real GBFS vehicle records shown in Operator Hub detail."""
    snapshots = _latest_sensor_snapshots(get_state())
    snapshot = snapshots.get("GBFS", {})
    vehicles = []
    for entity in snapshot.get("entities", []):
        if entity.get("hub_id") != hub_id or entity.get("entity_type") != "vehicle":
            continue
        metrics = entity.get("metrics", {})
        provider_status = metrics.get("vehicle_status")
        status = {
            "AVAILABLE": "AVAILABLE",
            "RESERVED": "RESERVED",
            "UNAVAILABLE": "UNAVAILABLE",
        }.get(provider_status, "UNKNOWN")
        battery = metrics.get("battery_level")
        vehicles.append({
            "vehicle_id": entity.get("source_entity_id") or "GBFS vehicle",
            # Provider-specific classes (for example dott_scooter) are not
            # part of this Vietnamese demo's vehicle taxonomy.
            "vehicle_type": "Xe điện",
            "battery_level": battery,
            "status": status,
            "location": "",
            "sensor_sample": True,
            "sensor_range_meters": metrics.get("range_meters"),
            "sensor_observed_at": entity.get("observed_at"),
            "sensor_received_at": entity.get("received_at") or snapshot.get("captured_at"),
        })
    vehicles.sort(key=lambda vehicle: vehicle["vehicle_id"])
    for index, vehicle in enumerate(vehicles, start=1):
        # The feed has no per-vehicle parking bay in the local Hub; show a
        # clear sequential demo position instead of claiming a source location.
        vehicle["location"] = f"Vị trí đỗ {index:02d}"
    return vehicles


def get_plug_connectors_for_hub(hub_id: str) -> list[dict[str, Any]]:
    """Return the sampled real Plug Charging connector records for a local Hub."""
    snapshots = _latest_sensor_snapshots(get_state())
    snapshot = snapshots.get("Plug Charging", {})
    connectors = []
    for entity in snapshot.get("entities", []):
        if entity.get("hub_id") != hub_id or entity.get("entity_type") != "charging_point":
            continue
        metrics = entity.get("metrics", {})
        provider_status = metrics.get("connector_status", "UNKNOWN")
        status = {
            "AVAILABLE": "AVAILABLE", "IN_USE": "IN_USE", "RESERVED": "RESERVED",
            "UNAVAILABLE": "UNAVAILABLE", "UNKNOWN": "UNKNOWN",
        }.get(provider_status, "UNKNOWN")
        connectors.append({
            "point_id": entity.get("source_entity_id") or "Plug connector",
            "label": f"Plug · {entity.get('source_entity_id') or 'EVSE'}",
            "power_kw": metrics.get("rated_power", 0),
            "status": status,
            "sensor_sample": True,
            "sensor_observed_at": entity.get("observed_at"),
            "sensor_received_at": entity.get("received_at") or snapshot.get("captured_at"),
        })
    return sorted(connectors, key=lambda connector: connector["point_id"])


def _project_sample_snapshot(events: list[dict[str, Any]], state: dict[str, Any]) -> None:
    """Project foreign live telemetry onto stable local demo resource IDs."""
    received_at = datetime.now().astimezone().isoformat(timespec="seconds")
    charger_numbers = []
    for point in state.get("charging_points", []):
        try:
            charger_numbers.append(int(str(point.get("charging_point_id", "")).removeprefix("CP-")))
        except ValueError:
            continue
    next_charger_number = max(charger_numbers, default=0) + 1
    latest: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
    for event in events:
        kind = event.get("entity_type")
        if kind not in {"vehicle", "charging_point"} or not event.get("hub_id"):
            continue
        key = (
            str(event["hub_id"]), kind, str(event.get("source", "")),
            str(event.get("source_entity_id") or event.get("entity_id")),
            str(event.get("metric", "")),
        )
        previous = latest.get(key)
        if previous is None or str(event.get("observed_at") or "") >= str(previous.get("observed_at") or ""):
            latest[key] = event

    grouped: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for (hub_id, kind, source, source_id, metric), event in latest.items():
        entity = grouped.setdefault((hub_id, kind, source, source_id), {
            "hub_id": hub_id, "kind": kind, "source": source,
            "source_id": source_id, "metrics": {}, "observed_at": event.get("observed_at"),
            "received_at": event.get("received_at"),
            "quality": event.get("quality", "VALID"),
        })
        entity["metrics"][metric] = event.get("value")
        entity["observed_at"] = max(str(entity.get("observed_at") or ""), str(event.get("observed_at") or "")) or None
        entity["received_at"] = max(str(entity.get("received_at") or ""), str(event.get("received_at") or "")) or None

    for hub_id in sorted({item["hub_id"] for item in grouped.values()}):
        for kind, resources, id_field in (
            ("vehicle", state["vehicles"], "vehicle_id"),
            ("charging_point", state["charging_points"], "charging_point_id"),
        ):
            samples = sorted(
                (item for item in grouped.values() if item["hub_id"] == hub_id and item["kind"] == kind),
                key=lambda item: (item["source"], item["source_id"]),
            )
            locals_ = sorted(
                (item for item in resources if item["hub_id"] == hub_id),
                key=lambda item: item[id_field],
            )
            if kind == "charging_point" and len(samples) > len(locals_):
                for sample in samples[len(locals_):]:
                    provider_status = sample["metrics"].get("connector_status", "UNKNOWN")
                    power = sample["metrics"].get("rated_power")
                    if not isinstance(power, (int, float)) or isinstance(power, bool) or power <= 0:
                        local_powers = [
                            point.get("power_kw", 0) for point in locals_
                            if isinstance(point.get("power_kw"), (int, float))
                        ]
                        power = sum(local_powers) / len(local_powers) if local_powers else 0.0
                    generated = {
                        "charging_point_id": f"CP-{next_charger_number:03d}",
                        "hub_id": hub_id,
                        "status": provider_status if provider_status in {
                            "AVAILABLE", "IN_USE", "UNAVAILABLE", "RESERVED"
                        } else "UNAVAILABLE",
                        "power_kw": round(float(power), 3),
                        "sensor_generated_alias": True,
                    }
                    resources.append(generated)
                    locals_.append(generated)
                    next_charger_number += 1
            for local, sample in zip(locals_, samples):
                if kind == "vehicle":
                    active_trip = any(
                        trip.get("vehicle_id") == local[id_field] and trip.get("is_active")
                        for trip in state.get("trips", [])
                    )
                    active_dispatch = any(
                        order.get("status") in {"PREPARING", "TRANSITING"}
                        and local[id_field] in order.get("vehicle_ids", [])
                        for order in state.get("dispatch_orders", [])
                    )
                    protected = local.get("incident_blocked") or active_trip or active_dispatch
                    if not protected:
                        battery = sample["metrics"].get("battery_level")
                        if isinstance(battery, (int, float)) and not isinstance(battery, bool):
                            local["battery_level"] = round(float(battery), 1)
                        provider_status = sample["metrics"].get("vehicle_status")
                        if provider_status in {"AVAILABLE", "RESERVED", "UNAVAILABLE"}:
                            # The shared vehicle lifecycle has no RESERVED state; keep it unavailable for pickup.
                            local["status"] = "UNAVAILABLE" if provider_status == "RESERVED" else provider_status
                        local["sensor_range_meters"] = sample["metrics"].get("range_meters")
                else:
                    active_schedule = any(
                        schedule.get("charging_point_id") == local[id_field]
                        and schedule.get("status") in {"CONFIRMED", "IN_USE"}
                        for schedule in state.get("charging_schedules", [])
                    )
                    protected = local.get("incident_blocked") or local.get("allocation_blocked") or active_schedule
                    if not protected:
                        provider_status = sample["metrics"].get("connector_status")
                        if provider_status in {"AVAILABLE", "IN_USE", "UNAVAILABLE", "RESERVED"}:
                            local["status"] = provider_status
                        power = sample["metrics"].get("rated_power")
                        if isinstance(power, (int, float)) and not isinstance(power, bool) and power > 0:
                            local["power_kw"] = round(float(power), 3)
                local.update({
                    "sensor_sample": True,
                    "sensor_source": sample["source"],
                    "sensor_source_hub_id": next((event.get("source_hub_id") for event in events
                        if event.get("source_entity_id") == sample["source_id"] and event.get("source") == sample["source"]), None),
                    "sensor_source_entity_id": sample["source_id"],
                    "sensor_provider_status": sample["metrics"].get("vehicle_status", sample["metrics"].get("connector_status")),
                    "sensor_observed_at": sample.get("observed_at"),
                    "sensor_received_at": sample.get("received_at") or received_at,
                    "sensor_quality": sample.get("quality", "VALID"),
                    "sensor_mapping": "foreign live sample mapped to local Hub",
                })


@atomic
def _persist_events(incoming: list[dict[str, Any]]) -> int:
    state = get_state()
    received_at = datetime.now().astimezone().isoformat(timespec="seconds")
    accepted_events = []
    for event in incoming:
        if not _is_normalized_event(event, state):
            continue
        accepted_events.append({**event, "received_at": received_at})
    if not accepted_events:
        # Keep the last provider snapshot and projected state already stored in SQLite.
        return 0
    path = _csv_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not path.exists() or path.stat().st_size == 0
    with path.open("a", encoding="utf-8", newline="") as logfile:
        writer = csv.DictWriter(logfile, fieldnames=_CSV_FIELDS, extrasaction="ignore")
        if write_header:
            writer.writeheader()
        writer.writerows(accepted_events)
    events = state.setdefault("telemetry_events", [])
    events.extend(accepted_events)
    if len(events) > 500:
        del events[:-500]
    _store_sensor_snapshots(accepted_events, state)
    _project_sample_snapshot(accepted_events, state)
    return len(accepted_events)


@atomic
def collect(adapter: SensorAdapter | None = None) -> dict[str, int]:
    """Collect, validate and append a batch of readings to the shared telemetry log."""
    state = get_state()
    adapter = adapter or DemoSensorAdapter()
    accepted_events = []
    rejected = 0
    for raw in adapter.readings(state):
        if not _is_valid(raw, state):
            rejected += 1
            continue
        accepted_events.append({
            **raw,
            "observed_at": raw.get("observed_at"),
            "quality": "VALID",
            "source": "DemoSensorAdapter (current state)",
        })
    accepted = _persist_events(accepted_events)
    return {"accepted": accepted, "rejected": rejected}


def collect_live(
    gbfs_url: str | None = None,
    plug_api_key: str | None = None,
    gbfs_station_map: dict[str, str] | None = None,
    plug_location_map: dict[str, str] | None = None,
    _from_scheduler: bool = False,
) -> dict[str, Any]:
    """Fetch providers concurrently, normalize telemetry, and project it to local demo resources."""
    from modules.sensors.gbfs import read_feed as read_gbfs
    from modules.sensors.http import SensorSourceError
    from modules.sensors.plug_ocpi import read_feed as read_plug

    @atomic
    def mark_started(force: bool) -> bool:
        state = get_state()
        sync = state.setdefault("sensor_refresh", {})
        now = datetime.now().astimezone()
        if not force:
            try:
                if datetime.fromisoformat(sync.get("lease_until", "")) > now:
                    return False
            except (TypeError, ValueError):
                pass
        sync["last_attempt_at"] = now.isoformat(timespec="seconds")
        sync["lease_until"] = (now + timedelta(seconds=180)).isoformat(timespec="seconds")
        sync["last_result"] = "running"
        sync["last_sources"] = {}
        return True

    if not mark_started(_from_scheduler):
        return {
            "accepted": 0,
            "received": 0,
            "sources": {"Sensor API": "Đang có một lần làm mới khác chạy."},
        }

    accepted_total = 0
    received_total = 0
    sources: dict[str, str] = {}
    jobs = {}
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="sensor-provider") as pool:
        if gbfs_url:
            jobs["GBFS"] = pool.submit(read_gbfs, gbfs_url, gbfs_station_map)
        else:
            sources["GBFS"] = "Chưa cấu hình gbfs_feed_url."
        if plug_api_key:
            jobs["Plug Charging"] = pool.submit(read_plug, plug_api_key, plug_location_map)
        else:
            sources["Plug Charging"] = "Chưa cấu hình plug_api_key."
        fetched: dict[str, tuple[list[dict[str, Any]], str]] = {}
        for future in as_completed(jobs.values()):
            provider = next(name for name, job in jobs.items() if job is future)
            try:
                result = future.result()
                if provider == "GBFS":
                    system_id, rows = result
                    message = f"Đã đọc {len(rows)} bản tin từ {system_id}."
                else:
                    rows = result
                    message = f"Đã đọc {len(rows)} bản tin OCPI."
                fetched[provider] = (rows, message)
            except (SensorSourceError, KeyError, TypeError, ValueError) as exc:
                sources[provider] = str(exc) or f"{provider} payload không đúng cấu trúc hỗ trợ."
                _record_refresh_progress(provider, sources[provider])

        if "GBFS" in fetched:
            gbfs_rows = _assign_sample_hubs(fetched["GBFS"][0])
            sampled_vehicles, sample_ratio = _scale_gbfs_vehicle_events(gbfs_rows)
            sampled_stations = _scale_gbfs_station_events(
                gbfs_rows, sample_ratio or DEMO_SENSOR_SCALE_RATIO
            )
            gbfs_rows = [event for event in sampled_stations if event.get("entity_type") != "vehicle"]
            gbfs_rows.extend(event for event in sampled_vehicles if event.get("entity_type") == "vehicle")
            fetched["GBFS"] = (gbfs_rows, fetched["GBFS"][1])

        batch_rows: list[dict[str, Any]] = []
        for provider, (rows, message) in fetched.items():
            mapped_rows = _assign_sample_hubs(rows) if provider == "Plug Charging" else rows
            if provider == "Plug Charging":
                mapped_rows, _ = _sample_entity_events(
                    mapped_rows, entity_type="charging_point",
                    ratio=sample_ratio if "GBFS" in fetched else DEMO_SENSOR_SCALE_RATIO,
                )
            received_total += len(mapped_rows)
            batch_rows.extend(mapped_rows)
            sources[provider] = message
            _record_refresh_progress(provider, message)
        if batch_rows:
            accepted_total = _persist_events(batch_rows)
    # Keep the last valid snapshot driving the demo if every configured source fails.
    if not received_total:
        _persist_events([])
    _record_refresh_result(sources, accepted=accepted_total, received=received_total)
    return {"accepted": accepted_total, "received": received_total, "sources": sources}


def get_feed(limit: int = 10) -> dict[str, Any]:
    state = get_state()
    events = state.get("telemetry_events", [])
    newest = list(reversed(events))
    # Keep different sensor families visible even when one batch is grouped by type.
    selected = []
    for metric in (
        "battery_level", "vehicle_status", "occupancy", "available_vehicle_count",
        "available_dock_count", "connector_status", "rated_power",
    ):
        match = next((event for event in newest if event["metric"] == metric), None)
        if match:
            selected.append(match)
    selected_ids = {id(event) for event in selected}
    selected.extend(event for event in newest if id(event) not in selected_ids)
    return {
        "total": len(events),
        "latest_at": events[-1]["received_at"] if events else None,
        "events": selected[:limit],
        "hubs": len(state["hubs"]),
        "mapped_events": sum(1 for event in events if event.get("hub_id")),
    }


def _is_fresh_at(value: str | None, now: datetime) -> bool:
    try:
        age_seconds = (now - datetime.fromisoformat(str(value))).total_seconds()
        return 0 <= age_seconds <= 300
    except (TypeError, ValueError):
        return False


_SUMMARY_CACHE_LOCK = Lock()
_SUMMARY_CACHE_SNAPSHOTS: tuple[tuple[str, dict[str, Any]], ...] = ()
_SUMMARY_CACHE_VALUE: dict[str, dict[str, Any]] | None = None


def get_hub_summaries(state: dict[str, Any] | None = None) -> dict[str, dict[str, Any]]:
    """Reuse the normalized provider rollup within a stable SQLite snapshot."""
    global _SUMMARY_CACHE_SNAPSHOTS, _SUMMARY_CACHE_VALUE
    snapshots = _latest_sensor_snapshots(state if state is not None else get_state())
    current = tuple(sorted(snapshots.items()))
    with _SUMMARY_CACHE_LOCK:
        if (
            _SUMMARY_CACHE_VALUE is not None
            and len(current) == len(_SUMMARY_CACHE_SNAPSHOTS)
            and all(
                provider == cached_provider and snapshot is cached_snapshot
                for (provider, snapshot), (cached_provider, cached_snapshot)
                in zip(current, _SUMMARY_CACHE_SNAPSHOTS)
            )
        ):
            return _SUMMARY_CACHE_VALUE
        _SUMMARY_CACHE_VALUE = _build_hub_summaries(snapshots)
        # Retain snapshot objects so Python cannot recycle their IDs while cached.
        _SUMMARY_CACHE_SNAPSHOTS = current
        return _SUMMARY_CACHE_VALUE


def _build_hub_summaries(snapshots: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Summarize every GBFS vehicle and Plug EVSE in the complete provider snapshots."""
    now = datetime.now().astimezone()
    summaries: dict[str, dict[str, Any]] = {}
    for provider, snapshot in snapshots.items():
        for entity in snapshot.get("entities", []):
            hub_id = entity.get("hub_id")
            if not hub_id:
                continue
            summary = summaries.setdefault(hub_id, {
                "battery_values": [], "vehicle_statuses": [], "connector_statuses": [],
                "available_vehicles": 0, "vehicle_total": 0,
                "reserved_vehicles": 0, "unavailable_vehicles": 0,
                "available_connectors": 0, "connector_total": 0,
                "available_docks": 0, "dock_total": 0,
                "parking_api_present": False, "parking_latest_at": None,
                "in_use_connectors": 0, "unavailable_connectors": 0,
                "reserved_connectors": 0, "unknown_connectors": 0,
                "sources": set(), "latest_at": None,
                "vehicle_latest_at": None, "connector_latest_at": None,
                "vehicle_fresh": False, "connector_fresh": False,
            })
            summary["sources"].add(provider)
            received_at = entity.get("received_at") or snapshot.get("captured_at")
            if received_at and (not summary["latest_at"] or received_at > summary["latest_at"]):
                summary["latest_at"] = received_at
            metrics = entity.get("metrics", {})
            if entity.get("entity_type") == "vehicle" and provider == "GBFS":
                summary["vehicle_total"] += 1
                status = metrics.get("vehicle_status")
                if status:
                    summary["vehicle_statuses"].append(status)
                    summary["available_vehicles"] += status == "AVAILABLE"
                    summary["reserved_vehicles"] += status == "RESERVED"
                    summary["unavailable_vehicles"] += status == "UNAVAILABLE"
                battery = metrics.get("battery_level")
                if isinstance(battery, (int, float)) and not isinstance(battery, bool):
                    summary["battery_values"].append(battery)
                if received_at and (
                    not summary["vehicle_latest_at"] or received_at > summary["vehicle_latest_at"]
                ):
                    summary["vehicle_latest_at"] = received_at
            elif entity.get("entity_type") == "charging_point" and provider == "Plug Charging":
                summary["connector_total"] += 1
                status = metrics.get("connector_status")
                if status:
                    summary["connector_statuses"].append(status)
                    summary["available_connectors"] += status == "AVAILABLE"
                    summary["in_use_connectors"] += status == "IN_USE"
                    summary["unavailable_connectors"] += status == "UNAVAILABLE"
                    summary["reserved_connectors"] += status == "RESERVED"
                    summary["unknown_connectors"] += status == "UNKNOWN"
                if received_at and (
                    not summary["connector_latest_at"] or received_at > summary["connector_latest_at"]
                ):
                    summary["connector_latest_at"] = received_at
            elif entity.get("entity_type") == "hub" and provider == "GBFS":
                if metrics.get("available_dock_count") is not None:
                    summary["parking_api_present"] = True
                    if received_at and (
                        not summary["parking_latest_at"] or received_at > summary["parking_latest_at"]
                    ):
                        summary["parking_latest_at"] = received_at
                if metrics.get("available_dock_count") is not None:
                    summary["available_docks"] += int(metrics["available_dock_count"])
                if metrics.get("total_dock_count") is not None:
                    summary["dock_total"] += int(metrics["total_dock_count"])

    for summary in summaries.values():
        summary["battery_average"] = (
            round(sum(summary["battery_values"]) / len(summary["battery_values"]), 1)
            if summary["battery_values"] else None
        )
        summary["vehicles_near"] = bool(
            summary["vehicle_total"]
            and summary["available_vehicles"] / summary["vehicle_total"] <= 0.20
        )
        summary["connectors_near"] = bool(
            summary["connector_total"]
            and summary["available_connectors"] / summary["connector_total"] <= 0.20
        )
        summary["available_docks"] = min(summary["available_docks"], summary["dock_total"])
        summary["vehicle_fresh"] = _is_fresh_at(summary["vehicle_latest_at"], now)
        summary["connector_fresh"] = _is_fresh_at(summary["connector_latest_at"], now)
        required_freshness = []
        if summary["vehicle_total"]:
            required_freshness.append(summary["vehicle_fresh"])
        if summary["connector_total"]:
            required_freshness.append(summary["connector_fresh"])
        summary["fresh"] = bool(required_freshness) and all(required_freshness)
    return summaries


@atomic(read_only=True)
def get_operational_vehicle_metrics() -> dict[str, dict[str, Any]]:
    """Return the single vehicle count view shared by Student and Operator UIs.

    GBFS supplies the demo inventory when present. Active reservations created in
    the local operational database are overlaid on that read-only feed. Without a
    GBFS snapshot, both interfaces fall back to the same local fleet calculation.
    """
    state = get_state()
    provider_summaries = get_hub_summaries()
    now = datetime.now().astimezone()
    active_reservations: dict[str, int] = {}
    for reservation in state.get("reservations", []):
        if reservation.get("status") != "PENDING":
            continue
        try:
            expiry = datetime.fromisoformat(str(reservation.get("expires_at")))
            compare_now = now if expiry.tzinfo else now.replace(tzinfo=None)
            if expiry <= compare_now:
                continue
        except (TypeError, ValueError):
            pass
        hub_id = reservation.get("hub_id")
        if hub_id:
            active_reservations[hub_id] = active_reservations.get(hub_id, 0) + 1

    result: dict[str, dict[str, Any]] = {}
    for hub in state.get("hubs", []):
        hub_id = hub["hub_id"]
        external = provider_summaries.get(hub_id, {})
        raw_available = int(external.get("available_vehicles", 0))
        requested_holds = active_reservations.get(hub_id, 0)
        if external.get("vehicle_total", 0):
            total = int(external["vehicle_total"])
            source = "GBFS"
        else:
            local_vehicles = [vehicle for vehicle in state.get("vehicles", []) if vehicle["hub_id"] == hub_id]
            raw_available = sum(available_vehicle(state, vehicle) for vehicle in local_vehicles)
            total = len(local_vehicles)
            source = "LOCAL"
        held = min(requested_holds, raw_available)
        result[hub_id] = {
            "vehicle_total": total,
            "available_vehicles": max(0, raw_available - held),
            "reserved_vehicles": int(external.get("reserved_vehicles", 0)) + held,
            "local_reserved_vehicles": held,
            "source": source,
            "battery_average": external.get("battery_average"),
            "fresh": external.get("vehicle_fresh", False) if source == "GBFS" else None,
        }
    return result


@atomic(read_only=True)
def get_operational_charger_metrics() -> dict[str, dict[str, Any]]:
    """Return Plug or local charger counts with the same active-booking overlay."""
    state = get_state()
    provider_summaries = get_hub_summaries()
    now = datetime.now().astimezone()
    point_hubs = {
        point["charging_point_id"]: point["hub_id"]
        for point in state.get("charging_points", [])
    }
    active_by_hub: dict[str, set[str]] = {}
    for schedule in state.get("charging_schedules", []):
        if schedule.get("status") not in {"CONFIRMED", "IN_USE"}:
            continue
        point_id = schedule.get("charging_point_id")
        hub_id = schedule.get("hub_id") or point_hubs.get(point_id)
        try:
            end_time = datetime.fromisoformat(str(schedule.get("end_time")))
            compare_now = now if end_time.tzinfo else now.replace(tzinfo=None)
            if end_time <= compare_now:
                continue
        except (TypeError, ValueError):
            pass
        if hub_id and point_id:
            active_by_hub.setdefault(hub_id, set()).add(point_id)

    result: dict[str, dict[str, Any]] = {}
    for hub in state.get("hubs", []):
        hub_id = hub["hub_id"]
        external = provider_summaries.get(hub_id, {})
        if external.get("connector_total", 0):
            raw_available = int(external.get("available_connectors", 0))
            held = min(len(active_by_hub.get(hub_id, set())), raw_available)
            result[hub_id] = {
                "connector_total": int(external["connector_total"]),
                "available_connectors": max(0, raw_available - held),
                "reserved_connectors": int(external.get("reserved_connectors", 0)) + held,
                "local_reserved_connectors": held,
                "source": "Plug Charging",
                "fresh": external.get("connector_fresh", False),
            }
            continue

        local_points = [point for point in state.get("charging_points", []) if point["hub_id"] == hub_id]
        available = sum(
            point.get("status") == "AVAILABLE"
            and not point.get("incident_blocked")
            and not point.get("allocation_blocked")
            and point_validity(point) == "VALID"
            for point in local_points
        )
        reserved = sum(point.get("status") == "RESERVED" for point in local_points)
        in_use = sum(point.get("status") == "IN_USE" for point in local_points)
        result[hub_id] = {
            "connector_total": len(local_points),
            "available_connectors": available,
            "reserved_connectors": reserved + len(active_by_hub.get(hub_id, set())),
            "local_reserved_connectors": len(active_by_hub.get(hub_id, set())),
            "source": "LOCAL",
            "fresh": None,
            "in_use_connectors": in_use,
        }
    return result


@atomic(read_only=True)
def get_operational_parking_metrics() -> dict[str, dict[str, Any]]:
    """Return the fixed local parking inventory, overlaying holds consistently."""
    state = get_state()
    result = {}
    for hub in state.get("hubs", []):
        hub_id = hub["hub_id"]
        # Parking is a fixed demo inventory because the selected vehicle API
        # does not expose reliable per-Hub parking-space telemetry.
        spaces = [space for space in state.get("parking_spaces", []) if space.get("hub_id") == hub_id]
        held_ids = {hold.get("space_id") for hold in state.get("temporary_holds", [])}
        held_ids.update(incoming_spaces(state))
        available = sum(
            space.get("status") == "AVAILABLE"
            and not space.get("incident_blocked")
            and space.get("space_id") not in held_ids
            for space in spaces
        )
        result[hub_id] = {
            "parking_total": len(spaces),
            "available_spaces": available,
            "source": "LOCAL_FIXED",
            "fresh": None,
        }
    return result
