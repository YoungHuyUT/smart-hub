import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from contextlib import closing


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESET_SCRIPT = PROJECT_ROOT / "reset_demo.py"


class ResetDemoCLITests(unittest.TestCase):
    def test_yes_resets_both_stores_and_removes_runtime_telemetry(self):
        with TemporaryDirectory(prefix="smart-hub-reset-") as directory:
            data_dir = Path(directory)
            telemetry = data_dir / "sensor_telemetry_runtime.csv"
            telemetry.write_text("stale telemetry", encoding="utf-8")
            environment = os.environ.copy()
            environment["EMOBILITY_DATA_DIR"] = str(data_dir)

            result = subprocess.run(
                [sys.executable, str(RESET_SCRIPT), "--yes"],
                cwd=PROJECT_ROOT,
                env=environment,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Demo data reset", result.stdout)
            self.assertFalse(telemetry.exists())
            with closing(sqlite3.connect(data_dir / "operational_emobility.sqlite")) as connection:
                seeded_hubs = json.loads(
                    connection.execute(
                        "SELECT payload FROM operational_state WHERE state_key = 'hubs'"
                    ).fetchone()[0]
                )["value"]
            with closing(sqlite3.connect(data_dir / "simulation_sandbox.sqlite")) as connection:
                sandbox_rows = connection.execute(
                    "SELECT COUNT(*) FROM simulation_state"
                ).fetchone()[0]
            self.assertTrue(seeded_hubs)
            self.assertEqual(sandbox_rows, 3)

    def test_non_interactive_invocation_requires_yes_flag(self):
        with TemporaryDirectory(prefix="smart-hub-reset-") as directory:
            environment = os.environ.copy()
            environment["EMOBILITY_DATA_DIR"] = directory

            result = subprocess.run(
                [sys.executable, str(RESET_SCRIPT)],
                cwd=PROJECT_ROOT,
                env=environment,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 2)
            self.assertIn("--yes", result.stderr)
            self.assertEqual(list(Path(directory).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
