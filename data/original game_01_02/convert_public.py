# convert_legacy_public.py
"""Convert trusted legacy public-log scripts to recorder-style literal files.

Expected inputs:
    data/public/game_01_public.py
    data/public/game_02_public.py

The converted files replace those inputs. Make a backup first.
"""

from __future__ import annotations

import pprint
import runpy
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PUBLIC_DIR = ROOT / "data" / "public"
PLAYER_SEATS = list(range(1, 13))  # Both supplied games have 12 seats.


def load_legacy_record(path: Path, game_id: str) -> dict:
    # The legacy files define helper functions and construct `events`.
    # runpy executes that code, so only use this on your own trusted files.
    namespace = runpy.run_path(str(path))

    # game_01's legacy script already creates this dictionary at the end.
    existing = namespace.get(f"{game_id}_public")
    if isinstance(existing, dict):
        record = dict(existing)
        record["schema_version"] = 1
        record["game_id"] = game_id
        record.setdefault("player_seats", PLAYER_SEATS)
        record.setdefault("events", namespace.get("events", []))
    else:
        # The supplied game_02 script creates `events` but may not create
        # the final recorder-style public dictionary.
        events = namespace.get("events")
        if not isinstance(events, list):
            raise ValueError(f"{path} did not produce an events list.")

        record = {
            "schema_version": 1,
            "game_id": game_id,
            "player_seats": PLAYER_SEATS,
            "events": events,
        }

    if not isinstance(record.get("events"), list):
        raise ValueError(f"{path} has no valid events list.")

    return record


def write_literal_record(path: Path, game_id: str, record: dict) -> None:
    variable_name = f"{game_id}_public"
    text = (
        "# Public transcript: safe to give to inference.\n"
        f"{variable_name} = "
        + pprint.pformat(record, sort_dicts=False, width=100)
        + "\n"
    )
    path.write_text(text, encoding="utf-8")


def main() -> None:
    game_ids = ("game_01", "game_02")

    # Load both before replacing either source file.
    converted = {}
    for game_id in game_ids:
        source_path = PUBLIC_DIR / f"{game_id}_public.py"
        if not source_path.is_file():
            raise FileNotFoundError(source_path)
        converted[game_id] = load_legacy_record(source_path, game_id)

    for game_id, record in converted.items():
        output_path = PUBLIC_DIR / f"{game_id}_public.py"
        write_literal_record(output_path, game_id, record)
        print(f"Converted {output_path}")
        print(f"  events: {len(record['events'])}")
        print(f"  seats:  {record['player_seats']}")


if __name__ == "__main__":
    main()