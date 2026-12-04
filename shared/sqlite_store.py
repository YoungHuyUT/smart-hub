"""Small SQLite state store that preserves the existing dict-based services.

This is a compatibility adapter for the MVP. It gives each store a durable,
transactional SQLite file without forcing a rewrite of every SUB at once.
"""

from __future__ import annotations

import json
import sqlite3
from hashlib import blake2b
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from threading import RLock
from typing import Any, Callable, Iterator


def _json_default(value: Any) -> Any:
    if isinstance(value, set):
        return {"__emobility_set__": sorted(value)}
    if isinstance(value, datetime):
        return {"__emobility_datetime__": value.isoformat()}
    raise TypeError(f"Unsupported SQLite snapshot value: {type(value).__name__}")


def _object_hook(value: dict[str, Any]) -> Any:
    if set(value) == {"__emobility_set__"}:
        return set(value["__emobility_set__"])
    if set(value) == {"__emobility_datetime__"}:
        return datetime.fromisoformat(value["__emobility_datetime__"])
    return value


def _encode(value: dict[str, Any]) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=_json_default)


def _replace(target: dict[str, Any], value: dict[str, Any]) -> None:
    target.clear()
    target.update(value)


class SQLiteStateStore:
    """Persist each top-level state collection in a row per SQLite file."""

    def __init__(self, path: Path, seed: Callable[[], dict[str, Any]], table: str):
        if not table.replace("_", "").isalnum():
            raise ValueError("Invalid SQLite state table name")
        self.path = path
        self.seed = seed
        self.table = table
        self.meta_table = f"{table}_meta"
        self._ready = False
        self._init_lock = RLock()
        self._cache_target: dict[str, Any] | None = None
        self._cache_version: int | None = None
        self._cache_digest: bytes | None = None

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=15.0, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 15000")
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA synchronous = NORMAL")
        return connection

    def _initialize(self) -> None:
        if self._ready:
            return
        with self._init_lock:
            if self._ready:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            connection = self._connect()
            try:
                connection.execute("PRAGMA journal_mode = WAL")
                connection.execute(
                    f"CREATE TABLE IF NOT EXISTS {self.table} ("
                    "state_key TEXT PRIMARY KEY, "
                    "payload TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1, "
                    "updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
                )
                connection.execute(
                    f"CREATE TABLE IF NOT EXISTS {self.meta_table} ("
                    "singleton INTEGER PRIMARY KEY CHECK (singleton = 1), "
                    "version INTEGER NOT NULL)"
                )
                connection.execute(
                    f"INSERT OR IGNORE INTO {self.meta_table} (singleton, version) VALUES (1, 1)"
                )
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute(
                    f"SELECT 1 FROM {self.table} LIMIT 1"
                ).fetchone()
                if row is None:
                    connection.executemany(
                        f"INSERT INTO {self.table} (state_key, payload) VALUES (?, ?)",
                        [(key, _encode({"value": value})) for key, value in self.seed().items()],
                    )
                connection.commit()
                self._ready = True
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()

    def _read_rows(self, connection: sqlite3.Connection) -> tuple[dict[str, Any], dict[str, str]]:
        rows = connection.execute(f"SELECT state_key, payload FROM {self.table}").fetchall()
        if not rows:
            raise RuntimeError(f"SQLite store {self.path.name} was not initialized")
        payloads = {row["state_key"]: row["payload"] for row in rows}
        values = {
            key: json.loads(payload, object_hook=_object_hook)["value"]
            for key, payload in payloads.items()
        }
        return values, payloads

    def _read(self, connection: sqlite3.Connection) -> dict[str, Any]:
        return self._read_rows(connection)[0]

    def _version(self, connection: sqlite3.Connection) -> int:
        row = connection.execute(
            f"SELECT version FROM {self.meta_table} WHERE singleton = 1"
        ).fetchone()
        if row is None:
            raise RuntimeError(f"SQLite store {self.path.name} has no state version")
        return int(row["version"])

    @staticmethod
    def _digest(payloads: dict[str, str]) -> bytes:
        digest = blake2b(digest_size=16)
        for key in sorted(payloads):
            digest.update(key.encode("utf-8"))
            digest.update(b"\0")
            digest.update(payloads[key].encode("utf-8"))
            digest.update(b"\0")
        return digest.digest()

    @staticmethod
    def _payloads(value: dict[str, Any]) -> dict[str, str]:
        return {key: _encode({"value": item}) for key, item in value.items()}

    def load_into(self, target: dict[str, Any]) -> None:
        self._initialize()
        connection = self._connect()
        try:
            connection.execute("BEGIN")
            version = self._version(connection)
            if target is self._cache_target and version == self._cache_version:
                current_digest = self._digest(self._payloads(target))
                if current_digest == self._cache_digest:
                    connection.commit()
                    return
            stored, payloads = self._read_rows(connection)
            connection.commit()
            _replace(target, stored)
            self._cache_target = target
            self._cache_version = version
            self._cache_digest = self._digest(payloads)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @contextmanager
    def transaction(self, target: dict[str, Any], *, read_only: bool = False) -> Iterator[dict[str, Any]]:
        self._initialize()
        connection = self._connect()
        if read_only:
            connection.execute("PRAGMA query_only = ON")
        before: dict[str, str] = {}
        version = 0
        try:
            connection.execute("BEGIN" if read_only else "BEGIN IMMEDIATE")
            version = self._version(connection)
            stored, before = self._read_rows(connection)
            if self._payloads(target) != before:
                _replace(target, stored)
            yield target
            after = {key: _encode({"value": value}) for key, value in target.items()}
            if read_only and after != before:
                raise RuntimeError("A read-only state operation attempted to mutate data")
            if not read_only and after != before:
                for key in before.keys() - after.keys():
                    connection.execute(f"DELETE FROM {self.table} WHERE state_key = ?", (key,))
                for key, payload in after.items():
                    if before.get(key) == payload:
                        continue
                    connection.execute(
                        f"INSERT INTO {self.table} (state_key, payload) VALUES (?, ?) "
                        "ON CONFLICT(state_key) DO UPDATE SET payload = excluded.payload, "
                        "revision = revision + 1, updated_at = CURRENT_TIMESTAMP",
                        (key, payload),
                    )
                connection.execute(
                    f"UPDATE {self.meta_table} SET version = version + 1 WHERE singleton = 1"
                )
                version += 1
            connection.commit()
            self._cache_target = target
            self._cache_version = version
            self._cache_digest = self._digest(after)
        except Exception:
            connection.rollback()
            try:
                _replace(target, self._read(connection))
                self._cache_target = target
                self._cache_version = self._version(connection)
                self._cache_digest = self._digest(self._payloads(target))
            except Exception:
                pass
            raise
        finally:
            connection.close()

    def save(self, value: dict[str, Any]) -> None:
        self._initialize()
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(f"DELETE FROM {self.table}")
            connection.executemany(
                f"INSERT INTO {self.table} (state_key, payload) VALUES (?, ?)",
                [(key, _encode({"value": item})) for key, item in value.items()],
            )
            connection.execute(
                f"UPDATE {self.meta_table} SET version = version + 1 WHERE singleton = 1"
            )
            version = self._version(connection)
            connection.commit()
            self._cache_target = value
            self._cache_version = version
            self._cache_digest = self._digest(self._payloads(value))
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
