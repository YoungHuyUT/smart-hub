"""Inspect committed operational records without opening the app or editing its database."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from shared.state import data_directory


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", nargs="?", type=Path,
                        default=data_directory() / "operational_emobility.sqlite")
    path = parser.parse_args().database.resolve()
    try:
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)) as connection:
            rows = connection.execute(
                "SELECT state_key, payload FROM operational_state "
                "WHERE state_key IN ('hubs', 'vehicles', 'parking_spaces', 'charging_points')"
            ).fetchall()
        state = {key: json.loads(payload)["value"] for key, payload in rows}
        hubs = state["hubs"]
    except (sqlite3.Error, ValueError, KeyError) as exc:
        parser.exit(1, f"Cannot read operational SQLite database {path}\n{exc}\n")

    print(f"Database {path}")
    print("Counts show rows with stored status AVAILABLE / total at each Hub.")
    for hub in hubs:
        hub_id = hub["hub_id"]
        print(f"{hub_id} {hub['name']}")
        for key, label in (("vehicles", "Vehicles"), ("parking_spaces", "Parking spaces"),
                           ("charging_points", "Charging points")):
            resources = [row for row in state.get(key, []) if row.get("hub_id") == hub_id]
            available = sum(row.get("status") == "AVAILABLE" for row in resources)
            print(f"  {label} {available}/{len(resources)}")


if __name__ == "__main__":
    main()
