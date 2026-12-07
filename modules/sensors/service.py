"""Sample the current demo state and record normalized sensor telemetry."""

from __future__ import annotations

import csv
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from functools import lru_cache
from hashlib import sha256
from math import isfinite
from pathlib import Path
from threading import Event, Lock, Thread
from typing import Any, Protocol

from shared.state import atomic, available_vehicle, data_directory, get_state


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

# Poll intervals per feed type (seconds)
POLL_INTERVALS = {
    "vehicle_status": 30,
    "station_status": 60,
    "charging": 60,
}
# Backward compat
_AUTO_REFRESH_INTERVAL_SECONDS = POLL_INTERVALS["vehicle_status"]
# Backoff constants for retry on failure
_AUTO_REFRESH_BACKOFF_BASE_SECONDS = 60
_AUTO_REFRESH_BACKOFF_MAX_SECONDS = 1800
# Foreign feeds can contain far more resources than the local demo. Keep a
# stable 5% sample of real API entities in the demo inventory.
DEMO_SENSOR_SCALE_RATIO = 0.05
GBFS_DEMO_SAMPLING_VERSION = "five-percent-stable-v2"
# Stable virtual-Hub distribution retained from the earlier demo logic.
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
    return data_directory() / "sensor_telemetry_runtime.csv"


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
    current_events = [
        event for event in current_events
        if event.get("quality") != "SAMPLE_MAPPED" and event.get("hub_id")
    ]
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
        "five-percent-random-v1",
        "two-percent-random-v1",
    }:
        return snapshots
    with _LEGACY_SNAPSHOT_VIEW_LOCK:
        if _LEGACY_SNAPSHOT_VIEW_RAW is snapshots and _LEGACY_SNAPSHOT_VIEW is not None:
            return _LEGACY_SNAPSHOT_VIEW
        gbfs = dict(raw_gbfs)
        scaled_snapshots = dict(snapshots)
        entities = gbfs.get("entities", [])
        groups: dict[str, set[str]] = {}
        for entity in entities:
            if entity.get("entity_type") == "vehicle" and entity.get("hub_id"):
                groups.setdefault(str(entity["hub_id"]), set()).add(
                    str(entity.get("source_entity_id") or "")
                )
        total = sum(len(ids) for ids in groups.values())
        target_total = max(1, int(total * DEMO_SENSOR_SCALE_RATIO + 0.5)) if total else 0
        exact = {
            hub_id: len(ids) * target_total / total
            for hub_id, ids in groups.items()
        } if total else {}
        quotas = {hub_id: int(value) for hub_id, value in exact.items()}
        remainder = target_total - sum(quotas.values())
        for hub_id in sorted(
            groups, key=lambda key: (-(exact[key] - quotas[key]), key)
        )[:remainder]:
            quotas[hub_id] += 1
        selected: set[tuple[str, str]] = set()
        for hub_id, ids in groups.items():
            ordered = _deterministic_order(hub_id, ids)
            selected.update((hub_id, source_id) for source_id in ordered[:quotas.get(hub_id, 0)])
        gbfs["entities"] = [
            entity for entity in entities
            if entity.get("entity_type") != "vehicle"
            or (
                str(entity.get("hub_id") or ""),
                str(entity.get("source_entity_id") or ""),
            ) in selected
        ]
        sample_ratio = len(selected) / total if total else DEMO_SENSOR_SCALE_RATIO
        gbfs["demo_sampling"] = GBFS_DEMO_SAMPLING_VERSION
        scaled_snapshots["GBFS"] = gbfs
        raw_plug = snapshots.get("Plug Charging")
        if raw_plug:
            plug = dict(raw_plug)
            plug_entities = [
                entity for entity in plug.get("entities", [])
                if entity.get("entity_type") == "charging_point"
            ]
            by_hub: dict[str, list[str]] = {}
            for entity in plug_entities:
                by_hub.setdefault(str(entity.get("hub_id") or ""), []).append(
                    str(entity.get("source_entity_id") or "")
                )
            source_ids = {hub_id: set(ids) for hub_id, ids in by_hub.items()}
            plug_total = sum(len(ids) for ids in source_ids.values())
            plug_target = (
                max(1, int(plug_total * DEMO_SENSOR_SCALE_RATIO + 0.5))
                if plug_total else 0
            )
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
            chosen: set[tuple[str, str]] = set()
            for hub_id, ids in by_hub.items():
                ordered = _deterministic_order(hub_id, source_ids[hub_id])
                chosen.update((hub_id, source_id) for source_id in ordered[:plug_quotas.get(hub_id, 0)])
            plug["entities"] = [
                entity for entity in plug.get("entities", [])
                if entity.get("entity_type") != "charging_point"
                or (
                    str(entity.get("hub_id") or ""),
                    str(entity.get("source_entity_id") or ""),
                ) in chosen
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
    sources: dict[str, str], *, accepted: int | None = None, received: int | None = None,
    gbfs_source_id: str | None = None, gbfs_poll_state: dict[str, Any] | None = None,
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
    if gbfs_poll_state is not None:
        sync["gbfs_poll_state"] = gbfs_poll_state
        sync["gbfs_poll_source_id"] = gbfs_source_id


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
    """Assign foreign provider entities to demo Hubs using stable prior weights."""
    state = get_state()
    hub_ids = sorted(hub["hub_id"] for hub in state["hubs"])
    if not hub_ids:
        return events
    source_keys = sorted({
        (
            str(event.get("source", "external")),
            str(
                event.get("source_hub_id")
                or event.get("source_entity_id")
                or event.get("sensor_id", "unknown")
            ),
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


def _deterministic_order(
    hub_id: str, ids: set[str] | list[str], preferred_ids: set[str] | None = None
) -> list[str]:
    """Order source IDs stably per Hub, keeping previously active entities first."""
    preferred = preferred_ids or set()
    return sorted(
        set(ids),
        key=lambda source_id: (
            0 if source_id in preferred else 1,
            sha256(f"{hub_id}\x1f{source_id}".encode("utf-8")).hexdigest(),
            source_id,
        ),
    )


def _sample_entity_events(
    events: list[dict[str, Any]], *, entity_type: str, ratio: float | None = None,
    target_per_hub: int | dict[str, int] | None = None,
    preferred_ids: set[str] | None = None,
) -> tuple[list[dict[str, Any]], float]:
    """Select real entities stably per Hub and return the achieved sample ratio."""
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
        for hub_id in sorted(
            groups, key=lambda key: (-(exact[key] - quotas[key]), key)
        )[:remainder]:
            quotas[hub_id] += 1
    for hub_id, ids in groups.items():
        ordered = _deterministic_order(hub_id, ids, preferred_ids=preferred_ids)
        local_target = (
            target_per_hub.get(hub_id, 0)
            if isinstance(target_per_hub, dict) else target_per_hub
        )
        quota = (
            min(local_target or 0, len(ordered))
            if target_per_hub is not None
            else min(len(ordered), quotas.get(hub_id, 0))
        )
        selected.update((hub_id, source_id) for source_id in ordered[:quota])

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
    """Aggregate and scale GBFS dock counts per assigned local Hub."""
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


def _scale_gbfs_vehicle_events(
    events: list[dict[str, Any]], *, preferred_ids: set[str] | None = None
) -> tuple[list[dict[str, Any]], float]:
    """Select a stable 5% sample of real GBFS vehicles."""
    return _sample_entity_events(
        events, entity_type="vehicle", ratio=DEMO_SENSOR_SCALE_RATIO, preferred_ids=preferred_ids
    )


def _map_gbfs_vehicle_type(raw_type: Any) -> str:
    text = str(raw_type or "").lower()
    if "bicycle" in text or "bike" in text:
        return "ELECTRIC_BICYCLE"
    return "ELECTRIC_MOTORCYCLE"


def _make_gbfs_vehicle_id(source_entity_id: str, used_ids: set[str]) -> str:
    compact = "".join(ch for ch in source_entity_id.upper() if ch.isalnum())
    prefix = compact[:6] if len(compact) >= 6 else sha256(source_entity_id.encode("utf-8")).hexdigest()[:6].upper()
    candidate = f"DOTT-{prefix}"
    if candidate not in used_ids:
        return candidate
    suffix = sha256(source_entity_id.encode("utf-8")).hexdigest()[:8].upper()
    candidate = f"DOTT-{suffix}"
    idx = 2
    while candidate in used_ids:
        candidate = f"DOTT-{suffix}-{idx}"
        idx += 1
    return candidate


def _map_plug_status(raw_status: Any) -> str:
    status = str(raw_status or "UNKNOWN").upper()
    if status in {"AVAILABLE", "IN_USE", "RESERVED", "UNAVAILABLE"}:
        return status
    return "UNAVAILABLE"


@atomic
def sync_snapshots_to_operational_state(providers: set[str]) -> dict[str, int]:
    """Synchronize live GBFS and Plug Charging snapshots into shared Student/Operator supply."""
    from modules.sub01.service import reconcile_reservations_after_fleet_sync

    state = get_state()
    snapshots = _latest_sensor_snapshots(state)
    synced_vehicles = 0
    synced_points = 0
    hub_timestamps: dict[str, str] = {}

    gbfs_snap = snapshots.get("GBFS") or {}
    gbfs_entities = [
        entity for entity in gbfs_snap.get("entities", [])
        if entity.get("entity_type") == "vehicle" and entity.get("hub_id")
    ]
    existing_vehicles = state.get("vehicles", [])
    if "GBFS" in providers and (gbfs_entities or any(v.get("source_entity_id") for v in existing_vehicles)):
        sched_req_ids = {
            s.get("request_id")
            for s in state.get("charging_schedules", [])
            if s.get("status") in ("PROPOSED", "CONFIRMED", "IN_USE")
        }
        protected_vids = (
            {t["vehicle_id"] for t in state.get("trips", []) if t.get("vehicle_id")}
            | {
                vid
                for o in state.get("dispatch_orders", [])
                if o.get("status") in ("PREPARING", "TRANSITING", "COMPLETED")
                for vid in o.get("vehicle_ids", [])
            }
            | {
                r["vehicle_id"]
                for r in state.get("shared_charging_requests", [])
                if r.get("status") in ("PENDING", "CONFIRMED") and r.get("vehicle_id")
            }
            | {
                r["vehicle_id"]
                for r in state.get("shared_charging_requests", [])
                if r.get("request_id") in sched_req_ids and r.get("vehicle_id")
            }
            | {
                inc["resource_id"]
                for inc in state.get("incidents", [])
                if inc.get("status") == "OPEN" and inc.get("resource_type") == "VEHICLE"
            }
            | {
                v["vehicle_id"]
                for v in state.get("vehicles", [])
                if v.get("incident_blocked")
                or (
                    v.get("source_entity_id")
                    and v.get("status") in ("IN_USE", "CHARGING", "TRANSITING")
                )
            }
        )
        existing_by_source = {
            str(v.get("source_entity_id")): v
            for v in existing_vehicles
            if v.get("source_entity_id")
        }
        new_vehicles: list[dict[str, Any]] = [
            v for v in existing_vehicles if v.get("vehicle_id") in protected_vids
        ]
        used_vids = {str(v["vehicle_id"]) for v in new_vehicles}
        known_vids = {str(v["vehicle_id"]) for v in existing_vehicles}
        protected_sources = {
            str(v.get("source_entity_id"))
            for v in new_vehicles
            if v.get("source_entity_id")
        }
        for entity in gbfs_entities:
            source_id = str(entity.get("source_entity_id") or "")
            if not source_id or source_id in protected_sources:
                continue
            metrics = entity.get("metrics", {})
            raw_bat = metrics.get("battery_level")
            if (not isinstance(raw_bat, (int, float)) or isinstance(raw_bat, bool)
                    or not 0 <= raw_bat <= 100):
                continue
            existing = existing_by_source.get(source_id)
            if existing and str(existing.get("vehicle_id")) not in used_vids:
                vid = str(existing["vehicle_id"])
            else:
                vid = _make_gbfs_vehicle_id(source_id, known_vids | used_vids)
            used_vids.add(vid)
            raw_status = str(metrics.get("vehicle_status") or "UNKNOWN").upper()
            status = "AVAILABLE" if raw_status == "AVAILABLE" else "UNAVAILABLE"
            updated_at = entity.get("received_at") or gbfs_snap.get("captured_at")
            hub_id = str(entity["hub_id"])
            if updated_at and updated_at > hub_timestamps.get(hub_id, ""):
                hub_timestamps[hub_id] = str(updated_at)
            new_vehicles.append({
                "vehicle_id": vid,
                "hub_id": hub_id,
                "vehicle_type": _map_gbfs_vehicle_type(metrics.get("vehicle_type")),
                "battery_level": raw_bat,
                "status": status,
                "source": entity.get("source") or gbfs_snap.get("source") or "GBFS",
                "source_entity_id": source_id,
                "source_hub_id": entity.get("source_hub_id"),
                "source_vehicle_type": metrics.get("vehicle_type"),
                "source_status": raw_status,
                "range_meters": metrics.get("range_meters"),
                "observed_at": entity.get("observed_at"),
                "data_updated_at": updated_at,
            })
            synced_vehicles += 1

        new_vehicles.sort(key=lambda item: (str(item.get("hub_id", "")), str(item.get("vehicle_id", ""))))
        state["vehicles"] = new_vehicles

        vehicle_hubs = {v["vehicle_id"]: v["hub_id"] for v in new_vehicles}
        linked_vids = {
            space["vehicle_id"]
            for space in state.get("parking_spaces", [])
            if space.get("vehicle_id") and vehicle_hubs.get(space["vehicle_id"]) == space["hub_id"]
        }
        for space in state.get("parking_spaces", []):
            old_vid = space.get("vehicle_id")
            if not old_vid or vehicle_hubs.get(old_vid) == space["hub_id"]:
                continue
            replacement = next(
                (
                    v for v in new_vehicles
                    if v["hub_id"] == space["hub_id"]
                    and available_vehicle(state, v)
                    and v["vehicle_id"] not in linked_vids
                ),
                None,
            )
            if replacement is not None:
                space["vehicle_id"] = replacement["vehicle_id"]
                linked_vids.add(replacement["vehicle_id"])
            else:
                space.pop("vehicle_id", None)
                if space.get("status") == "IN_USE" and not space.get("incident_blocked"):
                    space["status"] = "AVAILABLE"
        reconcile_reservations_after_fleet_sync(state)

    plug_snap = snapshots.get("Plug Charging") or {}
    plug_entities = [
        entity for entity in plug_snap.get("entities", [])
        if entity.get("entity_type") == "charging_point" and entity.get("hub_id")
    ]
    existing_points = state.get("charging_points", [])
    if "Plug Charging" in providers and (plug_entities or any(p.get("source_entity_id") for p in existing_points)):
        protected_pids = (
            {
                s["charging_point_id"]
                for s in state.get("charging_schedules", [])
                if s.get("status") in ("PROPOSED", "CONFIRMED", "IN_USE") and s.get("charging_point_id")
            }
            | {
                r["preferred_charging_point_id"]
                for r in state.get("charging_requests", [])
                if r.get("status") in ("PENDING", "CONFIRMED") and r.get("preferred_charging_point_id")
            }
            | {
                inc["resource_id"]
                for inc in state.get("incidents", [])
                if inc.get("status") == "OPEN" and inc.get("resource_type") == "CHARGING_POINT"
            }
            | {
                p["charging_point_id"]
                for p in state.get("charging_points", [])
                if p.get("incident_blocked") or p.get("allocation_blocked")
            }
        )
        new_points: list[dict[str, Any]] = [
            p for p in existing_points if p.get("charging_point_id") in protected_pids
        ]
        used_pids = {str(p["charging_point_id"]) for p in new_points}
        live_by_source = {_plug_identity(entity): entity for entity in plug_entities if entity.get("source_entity_id")}
        retained_sources = {_plug_identity(p) for p in new_points if p.get("source_entity_id")}
        for p in new_points:
            if not p.get("source_entity_id"):
                continue
            live_ent = live_by_source.get(_plug_identity(p), {})
            metrics = live_ent.get("metrics", {})
            source_status = _map_plug_status(metrics.get("connector_status"))
            source_power = _plug_power(metrics.get("rated_power"))
            p["source_status"] = source_status
            p["source_allocation_blocked"] = (
                p["hub_id"] != live_ent.get("hub_id")
                or source_power is None or source_power < p["power_kw"]
                or source_status != "AVAILABLE"
            )
            if live_ent:
                p["data_updated_at"] = live_ent.get("received_at") or plug_snap.get("captured_at")
                p["observed_at"] = live_ent.get("observed_at")

        for entity in plug_entities:
            source_id = str(entity.get("source_entity_id") or "")
            if not source_id or _plug_identity(entity) in retained_sources:
                continue
            metrics = entity.get("metrics", {})
            power_kw = _plug_power(metrics.get("rated_power"))
            if power_kw is None:
                continue
            pid = f"PLUG-{source_id}"
            if pid in used_pids:
                loc_id = str(entity.get("source_hub_id") or entity.get("hub_id"))
                pid = f"PLUG-{loc_id}-{source_id}"
                if pid in used_pids:
                    continue
            used_pids.add(pid)
            raw_status = str(metrics.get("connector_status") or "UNKNOWN").upper()
            updated_at = entity.get("received_at") or plug_snap.get("captured_at")
            hub_id = str(entity["hub_id"])
            if updated_at and updated_at > hub_timestamps.get(hub_id, ""):
                hub_timestamps[hub_id] = str(updated_at)
            new_points.append({
                "charging_point_id": pid,
                "hub_id": hub_id,
                "status": _map_plug_status(raw_status),
                "power_kw": power_kw,
                "data_validity": "VALID",
                "data_updated_at": updated_at,
                "source": entity.get("source") or plug_snap.get("source") or "Plug Charging OCPI 2.2.1",
                "source_entity_id": source_id,
                "source_hub_id": entity.get("source_hub_id"),
                "source_status": raw_status,
                "observed_at": entity.get("observed_at"),
            })
            synced_points += 1

        new_points.sort(key=lambda item: (str(item.get("hub_id", "")), str(item.get("charging_point_id", ""))))
        state["charging_points"] = new_points

    for hub in state.get("hubs", []):
        ts = hub_timestamps.get(hub.get("hub_id", ""))
        if ts and hub.get("data_validity", "VALID") == "VALID":
            hub["data_updated_at"] = ts

    return {"vehicles": synced_vehicles, "charging_points": synced_points}


def _plug_identity(row: dict[str, Any]) -> tuple[str, str]:
    return (str(row.get("source_hub_id") or ""), str(row.get("source_entity_id") or ""))


def _plug_power(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value) and value > 0:
        return float(value)
    return None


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
        # Keep the last valid provider snapshot already stored in SQLite.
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
    return len(accepted_events)


@atomic
def _persist_live_batch(incoming: list[dict[str, Any]], empty_providers: set[str]) -> int:
    """Apply only the providers refreshed in this batch, in the same SQLite transaction."""
    state = get_state()
    previous = dict(state.get("sensor_snapshots", {}))
    accepted = _persist_events(incoming)
    snapshots = state.setdefault("sensor_snapshots", {})
    changed = {provider for provider, snapshot in snapshots.items() if snapshot is not previous.get(provider)}
    captured_at = datetime.now().astimezone().isoformat(timespec="seconds")
    for provider in empty_providers:
        snapshots[provider] = {
            "source": provider, "captured_at": captured_at, "entities": [],
            "demo_sampling": GBFS_DEMO_SAMPLING_VERSION if provider == "GBFS" else None,
        }
    if providers := changed | empty_providers:
        sync_snapshots_to_operational_state(providers)
    return accepted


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
    """Fetch current provider samples and reconcile the demo inventory."""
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
        # Use POLL_INTERVALS for lease duration
        sync["lease_until"] = (now + timedelta(seconds=POLL_INTERVALS["vehicle_status"])).isoformat(timespec="seconds")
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

    gbfs_source_id = sha256(gbfs_url.encode()).hexdigest() if gbfs_url else None
    refresh = get_refresh_status()
    gbfs_poll_state = (
        refresh.get("gbfs_poll_state", {})
        if gbfs_source_id == refresh.get("gbfs_poll_source_id") else {}
    )
    gbfs_poll_state_updated = None

    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="sensor-provider") as pool:
        if gbfs_url:
            jobs["GBFS"] = pool.submit(read_gbfs, gbfs_url, gbfs_station_map, gbfs_poll_state)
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
                    system_id, rows, poll_state = result
                    gbfs_poll_state_updated = poll_state
                    message = f"Đã đọc {len(rows)} bản tin từ {system_id}."
                else:
                    rows = result
                    message = f"Đã đọc {len(rows)} bản tin OCPI."
                fetched[provider] = (rows, message)
            except (SensorSourceError, KeyError, TypeError, ValueError) as exc:
                sources[provider] = str(exc) or f"{provider} payload không đúng cấu trúc hỗ trợ."
                _record_refresh_progress(provider, sources[provider])

        empty_providers = {provider for provider, (rows, _) in fetched.items() if not rows}
        current_state = get_state()
        preferred_vehicle_ids = {
            str(vehicle.get("source_entity_id"))
            for vehicle in current_state.get("vehicles", [])
            if vehicle.get("source_entity_id")
        }
        preferred_point_ids = {
            str(point.get("source_entity_id"))
            for point in current_state.get("charging_points", [])
            if point.get("source_entity_id")
        }
        if "GBFS" in fetched:
            gbfs_rows = _assign_sample_hubs(fetched["GBFS"][0])
            sampled_vehicles, sample_ratio = _scale_gbfs_vehicle_events(
                gbfs_rows, preferred_ids=preferred_vehicle_ids
            )
            sampled_stations = _scale_gbfs_station_events(
                gbfs_rows, sample_ratio or DEMO_SENSOR_SCALE_RATIO
            )
            gbfs_rows = [
                event for event in sampled_stations
                if event.get("entity_type") != "vehicle"
            ]
            gbfs_rows.extend(
                event for event in sampled_vehicles
                if event.get("entity_type") == "vehicle"
            )
            vehicle_count = len({
                str(event.get("source_entity_id") or event.get("entity_id") or "")
                for event in gbfs_rows
                if event.get("entity_type") == "vehicle"
                and event.get("metric") == "vehicle_status"
            })
            message = (
                f"{fetched['GBFS'][1]} Đồng bộ {vehicle_count} xe "
                f"(mẫu API ổn định khoảng {sample_ratio:.0%})."
            )
            fetched["GBFS"] = (gbfs_rows, message)

        batch_rows: list[dict[str, Any]] = []
        for provider, (rows, message) in fetched.items():
            mapped_rows = _assign_sample_hubs(rows) if provider == "Plug Charging" else rows
            if provider == "Plug Charging":
                mapped_rows, plug_ratio = _sample_entity_events(
                    mapped_rows,
                    entity_type="charging_point",
                    ratio=DEMO_SENSOR_SCALE_RATIO,
                    preferred_ids=preferred_point_ids,
                )
                point_count = len({
                    str(event.get("source_entity_id") or event.get("entity_id") or "")
                    for event in mapped_rows
                    if event.get("entity_type") == "charging_point"
                    and event.get("metric") == "connector_status"
                })
                message = (
                    f"{message} Đồng bộ {point_count} trụ "
                    f"(mẫu API ổn định khoảng {plug_ratio:.0%})."
                )
            received_total += len(mapped_rows)
            batch_rows.extend(mapped_rows)
            sources[provider] = message
            _record_refresh_progress(provider, message)
        if batch_rows or empty_providers:
            accepted_total = _persist_live_batch(batch_rows, empty_providers)
    _record_refresh_result(
        sources, accepted=accepted_total, received=received_total,
        gbfs_source_id=gbfs_source_id, gbfs_poll_state=gbfs_poll_state_updated,
    )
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
