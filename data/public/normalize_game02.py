# normalize_game_02_public.py
"""Normalize game_02 public events to recorder-style individual events.

Reads:
    data/public/game_02_public.py

Writes:
    data/migrated/public/game_02_public.py
    data/migrated/public/game_02_review_warnings.json

The source file must contain a literal `game_02_public = {...}` assignment.
"""

from __future__ import annotations

import ast
import json
import pprint
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "data" / "public" / "game_02_public.py"
OUTPUT_DIR = ROOT / "data" / "migrated" / "public"
OUTPUT = OUTPUT_DIR / "game_02_public.py"
WARNINGS_PATH = OUTPUT_DIR / "game_02_review_warnings.json"


def load_public_literal(path: Path) -> dict[str, Any]:
    """Read a literal public-record assignment without executing the file."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    for statement in tree.body:
        if not isinstance(statement, ast.Assign):
            continue

        names = [
            target.id
            for target in statement.targets
            if isinstance(target, ast.Name)
        ]

        if "game_02_public" not in names:
            continue

        value = ast.literal_eval(statement.value)
        if not isinstance(value, dict):
            raise ValueError("game_02_public must be a dictionary.")
        return value

    raise ValueError(f"No literal game_02_public assignment found in {path}.")


def make_event(
    template: dict[str, Any],
    *,
    kind: str | None = None,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Copy the recorder event shape, replacing kind/data if requested."""
    return {
        "event_id": -1,  # Renumbered after all splitting.
        "round_number": template["round_number"],
        "phase": template["phase"],
        "kind": kind or template["kind"],
        "actor": template.get("actor"),
        "target": template.get("target"),
        "data": dict(data if data is not None else template.get("data", {})),
    }


def normalize_event(
    event: dict[str, Any],
    warnings: list[str],
) -> list[dict[str, Any]]:
    """Return one or more normalized events for a source event."""
    kind = event.get("kind")
    data = event.get("data", {})
    if not isinstance(data, dict):
        warnings.append(
            f"Event {event.get('event_id')}: data was not a dictionary; "
            "replaced with {}."
        )
        data = {}

    data = dict(data)

    # The recorder normally exports a claim_type for these event kinds.
    if kind in {"claim", "reported_claim"}:
        data.setdefault("claim_type", "claim")

    # Split a bundled sequence of recurring information into one event per
    # result. Keep sequence order; do not add night labels that were not
    # separately recorded.
    result = data.get("reported_result")
    if (
        kind in {"information_claim", "reported_information"}
        and isinstance(result, dict)
        and isinstance(result.get("reported_night_results"), list)
    ):
        reports = []

        for item in result["reported_night_results"]:
            if not isinstance(item, dict):
                warnings.append(
                    f"Event {event.get('event_id')}: ignored a non-dictionary "
                    "reported_night_results item."
                )
                continue

            item = dict(item)
            # The user's convention is ordered reporting. The array order
            # carries the sequence, so remove its internal night marker.
            item.pop("night", None)
            item.pop("night_number", None)

            checked = item.pop(
                "checked_players",
                item.pop("players_checked", None),
            )

            report_data = {
                key: value
                for key, value in data.items()
                if key != "reported_result"
            }
            if checked is not None:
                report_data["checked_players"] = checked

            report_data["reported_result"] = item
            reports.append(make_event(event, data=report_data))

        return reports

    # Split the legacy Monk history map into ordered, individual reports.
    if (
        kind in {"information_claim", "reported_information"}
        and data.get("ability") == "Monk"
        and isinstance(result, dict)
        and isinstance(result.get("protected_players_by_night"), dict)
    ):
        reports = []
        protection_map = result["protected_players_by_night"]

        for raw_night, protected_player in sorted(
            protection_map.items(),
            key=lambda item: int(item[0]),
        ):
            report_data = {
                key: value
                for key, value in data.items()
                if key != "reported_result"
            }
            report_data["reported_result"] = {
                "protected_player": int(protected_player),
            }
            reports.append(make_event(event, data=report_data))

        return reports

    # Split the legacy Slayer claim-plus-use record into a claim and a
    # separate information_claim, matching the recorder's event vocabulary.
    if kind == "claim" and isinstance(
        data.get("additional_claimed_action"), dict
    ):
        extra = data.pop("additional_claimed_action")
        data.setdefault("claim_type", "claim")

        claim_event = make_event(event, data=data)

        action_data = {
            "ability": data.get("character", "Slayer"),
            "reported_result": {
                "chosen_player": extra.get("chosen_player"),
                "effect": extra.get(
                    "reported_effect",
                    extra.get("effect"),
                ),
            },
        }
        action_event = make_event(
            event,
            kind="information_claim",
            data=action_data,
        )

        warnings.append(
            f"Event {event.get('event_id')}: split Slayer claim and "
            "claimed action into separate events."
        )
        return [claim_event, action_event]

    # Normalize a harmless cause-label variation.
    if kind == "death" and data.get("cause") == "night death":
        data["cause"] = "night kill"

    if kind == "execution":
        cause_text = " ".join(
            str(data.get(key, ""))
            for key in ("cause", "note", "reason")
        ).casefold()

        if "virgin" in cause_text:
            warnings.append(
                f"Event {event.get('event_id')}: explicitly marked as "
                "Virgin-related execution."
            )
        else:
            warnings.append(
                f"Event {event.get('event_id')}: execution has no Virgin "
                "cause/note; no Virgin constraint is inferred from it."
            )

    return [make_event(event, data=data)]


def main() -> None:
    source_record = load_public_literal(SOURCE)
    warnings: list[str] = []
    normalized_events: list[dict[str, Any]] = []

    for event in sorted(
        source_record.get("events", []),
        key=lambda item: item.get("event_id", -1),
    ):
        normalized_events.extend(normalize_event(event, warnings))

    # Renumber after splitting so event IDs are contiguous.
    for event_id, event in enumerate(normalized_events):
        event["event_id"] = event_id

    record = {
        "schema_version": 1,
        "game_id": "game_02",
        "player_seats": list(source_record["player_seats"]),
        "events": normalized_events,
    }

    # Flag the known missing/possibly omitted vote after the day-3 nomination.
    for index, event in enumerate(normalized_events):
        if (
            event["kind"] == "nomination"
            and event["round_number"] == 3
            and event["actor"] == 12
            and event["target"] == 5
        ):
            next_vote = next(
                (
                    later
                    for later in normalized_events[index + 1:]
                    if later["round_number"] == 3
                    and later["kind"] in {
                        "vote",
                        "nomination",
                        "execution",
                        "game_end",
                    }
                ),
                None,
            )
            if next_vote is None or next_vote["kind"] != "vote":
                warnings.append(
                    "Day 3 nomination event by Player 12 of Player 5 has "
                    "no following vote event before the next major event. "
                    "Review the source log; no vote was invented."
                )

    # Preserve the one-player Librarian report as recorded, but flag it for
    # human review instead of inventing a second seat.
    for event in normalized_events:
        data = event["data"]
        result = data.get("reported_result", {})
        if (
            event["kind"] in {"information_claim", "reported_information"}
            and data.get("ability") == "Librarian"
            and isinstance(result, dict)
            and isinstance(result.get("players"), list)
            and len(result["players"]) != 2
        ):
            warnings.append(
                f"Event {event['event_id']}: Librarian report records "
                f"{len(result['players'])} player(s), not two. Preserved "
                "without guessing missing information."
            )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    text = (
        "# Public transcript: safe to give to inference.\n"
        "game_02_public = "
        + pprint.pformat(record, sort_dicts=False, width=100)
        + "\n"
    )
    OUTPUT.write_text(text, encoding="utf-8")
    WARNINGS_PATH.write_text(
        json.dumps(warnings, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"Wrote normalized transcript: {OUTPUT}")
    print(f"Events before: {len(source_record['events'])}")
    print(f"Events after:  {len(normalized_events)}")
    print(f"Review warnings: {WARNINGS_PATH}")
    for warning in warnings:
        print(f"REVIEW: {warning}")


if __name__ == "__main__":
    main()