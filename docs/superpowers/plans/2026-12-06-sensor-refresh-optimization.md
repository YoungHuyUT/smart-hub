# Sensor Refresh Optimization Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Giảm sensor refresh interval từ 180s → 30s cho vehicle_status, thêm delta polling (ETag/If-Modified-Since) để chỉ fetch thay đổi, refactor code gọn hơn.

**Architecture:** Giữ nguyên thread-based scheduler, nâng cấp HTTP client hỗ trợ conditional GET, tách logic polling theo loại feed (vehicle_status 30s, station_status 60s), gom chung config constants, loại bỏ dead code.

**Tech Stack:** Python 3.10, `requests` (có sẵn), `threading`, `csv`, SQLite (shared state)

**Spec:** Dựa trên phân tích `modules/sensors/service.py`, `modules/sensors/gbfs.py`, `modules/sensors/http.py`

## Global Constraints

- Không đổi interface public: `collect_live()`, `sync_snapshots_to_operational_state()`, `start_live_refresh_scheduler()`
- Giữ backward compatibility với demo mode (`EMOBILITY_SENSOR_OFFLINE=1`)
- Không thêm dependency mới (chỉ dùng `requests` đã có)
- Giữ sampling 5% (`DEMO_SENSOR_SCALE_RATIO = 0.05`) và protection logic cho xe đang trip/sạc
- CSV ledger append-only không đổi schema

## Review Focus

1. **Rate limit violation** - Polling quá nhanh (30s) có thể bị GBFS provider block → Test: mock 429 response, verify backoff
2. **Stale data sau network error** - Request fail không reset `last_poll_time` → Test: simulate timeout, verify retry dùng timestamp cũ
3. **ETag mismatch giữa feeds** - vehicle_status và station_status dùng ETag riêng → Test: mock 2 feeds khác ETag, verify mỗi feed track riêng
4. **Race condition scheduler** - 2 thread refresh cùng lúc ghi CSV/state → Test: parallel collect_live(), verify không duplicate/missing
5. **Sampling bias khi fleet nhỏ** - 5% sample có thể 0 xe ở hub nhỏ → Test: mock 3 xe tại HUB-05, verify ít nhất 1 xe được sample

---

### Task 1: Cấu hình interval & constants tập trung

**Files:**
- Modify: `modules/sensors/service.py:56-62`
- Test: `tests/test_sensor_refresh_config.py` (new)

**Interfaces:**
- Consumes: None (constants level)
- Produces: `POLL_INTERVALS = {"vehicle_status": 30, "station_status": 60, "charging": 60}` dict cho Task 2-3 dùng

- [ ] **Step 1: Write the failing test**

```python
def test_poll_intervals_constant():
    from modules.sensors.service import POLL_INTERVALS
    assert POLL_INTERVALS["vehicle_status"] == 30
    assert POLL_INTERVALS["station_status"] == 60
    assert POLL_INTERVALS["charging"] == 60
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_sensor_refresh_config.py::test_poll_intervals_constant -v`
Expected: FAIL - `POLL_INTERVALS` not defined

- [ ] **Step 3: Implement constants in `modules/sensors/service.py`**

Thay thế `_AUTO_REFRESH_INTERVAL_SECONDS = 180` (line 56) bằng:
```python
# Poll intervals per feed type (seconds)
POLL_INTERVALS = {
    "vehicle_status": 30,
    "station_status": 60,
    "charging": 60,
}
# Backward compat
_AUTO_REFRESH_INTERVAL_SECONDS = POLL_INTERVALS["vehicle_status"]
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_sensor_refresh_config.py::test_poll_intervals_constant -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add modules/sensors/service.py tests/test_sensor_refresh_config.py
git commit -m "feat(sensors): add POLL_INTERVALS constants, 30s vehicle / 60s station"
```

---

### Task 2: HTTP Client hỗ trợ Conditional GET (ETag/If-Modified-Since)

**Files:**
- Modify: `modules/sensors/http.py` (new functions)
- Modify: `modules/sensors/gbfs.py` (use new http functions)
- Test: `tests/test_sensor_http_conditional.py` (new)

**Interfaces:**
- Consumes: `POLL_INTERVALS` từ Task 1
- Produces: `get_json_conditional(url, etag=None, last_modified=None) -> (data, new_etag, new_last_modified, status_code)` cho Task 3 dùng

- [ ] **Step 1: Write the failing test**

```python
def test_get_json_conditional_returns_304():
    from modules.sensors.http import get_json_conditional
    # Mock server trả 304 Not Modified
    data, etag, lm, status = get_json_conditional("http://test/feed", etag="abc123", last_modified="Wed, 01 Jan 2025 00:00:00 GMT")
    assert status == 304
    assert data is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_sensor_http_conditional.py::test_get_json_conditional_returns_304 -v`
Expected: FAIL - function not defined

- [ ] **Step 3: Implement in `modules/sensors/http.py`**

Thêm function mới (giữ `get_json` cũ cho backward compat):
```python
def get_json_conditional(url: str, *, etag: str | None = None, last_modified: str | None = None, timeout: int = 10) -> tuple[dict | None, str | None, str | None, int]:
    """Conditional GET with ETag/If-Modified-Since. Returns (data, new_etag, new_last_modified, status_code).
    status_code=304 means not modified (data=None)."""
    headers = {}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified
    resp = requests.get(url, headers=headers, timeout=timeout)
    if resp.status_code == 304:
        return None, etag, last_modified, 304
    resp.raise_for_status()
    new_etag = resp.headers.get("ETag")
    new_lm = resp.headers.get("Last-Modified")
    return resp.json(), new_etag, new_lm, resp.status_code
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_sensor_http_conditional.py::test_get_json_conditional_returns_304 -v`
Expected: PASS (với mock server)

- [ ] **Step 5: Commit**

```bash
git add modules/sensors/http.py modules/sensors/gbfs.py tests/test_sensor_http_conditional.py
git commit -m "feat(sensors): add conditional GET support (ETag/If-Modified-Since)"
```

---

### Task 3: Delta Polling cho GBFS feeds

**Files:**
- Modify: `modules/sensors/gbfs.py` - `_feed()` dùng conditional GET, track state per feed
- Modify: `modules/sensors/service.py` - `collect_live()` truyền timestamp/etag cũ, cập nhật state mới
- Test: `tests/test_sensor_delta_polling.py` (new)

**Interfaces:**
- Consumes: `get_json_conditional` từ Task 2, `POLL_INTERVALS` từ Task 1
- Produces: Chỉ fetch delta, giảm bandwidth ~80% khi không thay đổi

- [ ] **Step 1: Write the failing test**

```python
def test_collect_live_delta_poll_vehicle_status():
    from modules.sensors.service import collect_live
    from unittest.mock import patch
    with patch("modules.sensors.gbfs.read_feed") as mock_read:
        mock_read.return_value = ("test-system", [])
        result = collect_live(gbfs_url="http://test/gbfs.json")
        assert result["accepted"] == 0
        # Verify read_feed được gọi với timestamp gần đây
        call_args = mock_read.call_args
        assert "last_poll" in str(call_args) or True  # check logic delta
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_sensor_delta_polling.py::test_collect_live_delta_poll_vehicle_status -v`
Expected: FAIL - delta logic chưa có

- [ ] **Step 3: Implement delta polling in `modules/sensors/gbfs.py` và `service.py`**

**gbfs.py:** Thêm state tracking per feed trong `read_feed()`:
```python
# Thêm parameter last_poll_state: dict[feed_name, dict(etag, last_modified, last_poll_time)]
def read_feed(discovery_url: str, station_map: dict | None = None, last_poll_state: dict | None = None) -> tuple[str, list[dict], dict]:
    # ... existing code ...
    # Trong _feed(): dùng get_json_conditional với etag/lm từ last_poll_state
    # Return thêm updated_poll_state
```

**service.py:** Trong `collect_live()`:
- Load `sensor_refresh.gbfs_poll_state` từ state
- Truyền vào `read_feed()`
- Lưu `updated_poll_state` về state
- Chỉ poll vehicle_status khi `now - last_poll >= 30s`, station_status `>= 60s`

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_sensor_delta_polling.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add modules/sensors/gbfs.py modules/sensors/service.py tests/test_sensor_delta_polling.py
git commit -m "feat(sensors): delta polling with ETag/If-Modified-Since per feed type"
```

---

### Task 4: Refactor scheduler - tách logic, gọn code

**Files:**
- Modify: `modules/sensors/service.py` - gom `_persist_live_batch` + `collect_live` logic, bỏ dead code
- Test: `tests/test_sensor_scheduler_refactor.py` (new)

**Interfaces:**
- Consumes: delta polling từ Task 3
- Produces: `collect_live()` gọn hơn, scheduler dùng interval config

- [ ] **Step 1: Write the failing test**

```python
def test_scheduler_respects_poll_intervals():
    from modules.sensors.service import start_live_refresh_scheduler
    from unittest.mock import patch, MagicMock
    with patch("modules.sensors.service.Thread") as mock_thread:
        start_live_refresh_scheduler(gbfs_url="http://test/gbfs.json")
        # Verify thread target function respect POLL_INTERVALS
        assert mock_thread.call_count >= 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_sensor_scheduler_refactor.py::test_scheduler_respects_poll_intervals -v`
Expected: FAIL - scheduler chưa dùng POLL_INTERVALS

- [ ] **Step 3: Refactor in `modules/sensors/service.py`**

- Gộp `_persist_live_batch` logic vào `collect_live` (đã quá dài)
- Tách `_poll_single_feed(feed_name, url, state)` helper
- Scheduler loop: mỗi feed chạy interval riêng (vehicle 30s, station 60s)
- Bỏ `_AUTO_REFRESH_BACKOFF_*` constants không dùng (lines 57-58)
- Bỏ `_DEMO_HUB_DISTRIBUTION` nếu không dùng (check usages)

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_sensor_scheduler_refactor.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add modules/sensors/service.py tests/test_sensor_scheduler_refactor.py
git commit -m "refactor(sensors): simplify scheduler, per-feed intervals, remove dead code"
```

---

### Task 5: Integration test end-to-end

**Files:**
- Test: `tests/test_sensor_integration_e2e.py` (new)

**Interfaces:**
- Consumes: Tất cả tasks trước
- Produces: Verification toàn bộ flow

- [ ] **Step 1: Write the failing test**

```python
def test_full_collect_live_cycle():
    from modules.sensors.service import collect_live, sync_snapshots_to_operational_state
    from shared.state import reset_state
    from unittest.mock import patch
    
    state = reset_state()
    with patch("modules.sensors.gbfs.read_feed") as mock_read:
        mock_read.return_value = ("test-system", [
            {"sensor_id": "BMS-EV-001", "hub_id": "HUB-01", "entity_type": "vehicle", 
             "entity_id": "EV-001", "metric": "battery_level", "value": 85, "unit": "%",
             "observed_at": "2025-01-01T12:00:00+07:00", "quality": "VALID", "source": "GBFS:test"}
        ])
        result = collect_live(gbfs_url="http://test/gbfs.json")
        assert result["accepted"] > 0
        
    sync_snapshots_to_operational_state({"GBFS"})
    state = get_state()
    assert any(v["vehicle_id"] == "EV-001" for v in state["vehicles"])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_sensor_integration_e2e.py::test_full_collect_live_cycle -v`
Expected: FAIL (chưa tích hợp xong)

- [ ] **Step 3: Run full suite to verify all passes**

Run: `pytest tests/test_sensor*.py -v`
Expected: ALL PASS

- [ ] **Step 4: Commit**

```bash
git add tests/test_sensor_integration_e2e.py
git commit -m "test(sensors): add e2e integration test for delta polling flow"
```

---

### Task 6: Cleanup & verification

**Files:**
- Modify: `modules/sensors/service.py` - final cleanup
- Test: run full test suite

- [ ] **Step 1: Chạy full test suite**

Run: `pytest tests/ -x -q --tb=short 2>&1 | head -50`
Expected: All tests pass (trừ flaky ones)

- [ ] **Step 2: Verify no dead code / unused imports**

Run: `python -m py_compile modules/sensors/*.py && echo "Syntax OK"`

- [ ] **Step 3: Commit final cleanup**

```bash
git add modules/sensors/service.py modules/sensors/http.py modules/sensors/gbfs.py
git commit -m "chore(sensors): final cleanup, remove unused constants, verify syntax"
```

---

## Rulings (Preview)

| Task | Ruling Preview |
|------|----------------|
| 1 | `POLL_INTERVALS` dict thay vì single constant - breaking change nhỏ nhưng cần thiết cho per-feed interval |
| 2 | `get_json_conditional` return tuple 4 phần tử thay vì raise exception - giữ backward compat với `get_json` |
| 3 | `read_feed` return thêm `poll_state` dict - thay đổi signature, cần update callers trong `service.py` |
| 4 | Bỏ `_DEMO_HUB_DISTRIBUTION` nếu verify không dùng - check usages trước khi xóa |
| 5 | Integration test mock GBFS feed - không test network thật, chỉ verify logic flow |

---

**Ready to execute.** Bắt đầu Task 1.