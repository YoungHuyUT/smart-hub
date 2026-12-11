"""Reset the demo's persistent data to its original seed."""

import argparse
import sys

from shared.state import data_directory, reset_state


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Reset Smart E-Mobility Hub demo data to its initial state."
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="skip the confirmation prompt",
    )
    args = parser.parse_args(argv)
    directory = data_directory()

    print(f"Data directory to reset: {directory.resolve()}")
    if not args.yes:
        if not sys.stdin.isatty():
            parser.error("confirmation requires an interactive terminal; rerun with --yes")
        try:
            confirmation = input("Type RESET to confirm; current demo data will be lost: ")
        except EOFError:
            parser.error("confirmation input is unavailable; rerun with --yes")
        if confirmation != "RESET":
            print("Cancelled; data was not changed.")
            return 1

    reset_state()
    telemetry_path = directory / "sensor_telemetry_runtime.csv"
    if telemetry_path.exists():
        telemetry_path.unlink()
    print("Demo data reset. Restart the application.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
