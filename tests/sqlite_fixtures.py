"""Temporary stores and committed fixtures for SQLite integration tests."""

from contextlib import ExitStack, contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from shared import state as storage
from shared.sqlite_store import SQLiteStateStore


class SQLiteTestCase(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        directory = Path(stack.enter_context(TemporaryDirectory(prefix="smart-hub-test-")))
        stack.enter_context(patch.dict("os.environ", {"EMOBILITY_DATA_DIR": str(directory)}))
        stack.enter_context(patch.multiple(
            storage,
            _OPERATIONAL_STORE=SQLiteStateStore(directory / "operational.sqlite", storage._seed_data, "operational"),
            _SIMULATION_STORE=SQLiteStateStore(directory / "simulation.sqlite", storage._empty_sandbox, "simulation"),
            _STORE=None,
            _SANDBOX_STORE=None,
        ))
        stack.enter_context(patch("modules.sub05.ui._sensor_settings", return_value={}))
        self.state = storage.reset_state()

    @contextmanager
    def edit_state(self):
        """Persist controlled test conditions before a public service or UI reads them."""
        with storage.STATE_LOCK:
            store, target = storage._get_operational_store()
            with store.transaction(target):
                yield target

    def record(self, table, id_field, identifier):
        return next(row for row in storage.get_state()[table] if row[id_field] == identifier)
