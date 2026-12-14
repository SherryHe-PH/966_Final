# migrate_legacy_public.py
"""Migrate trusted legacy public-log scripts to recorder-style literals.

Reads:
    data/public/game_01_public.py
    data/public/game_02_public.py

Writes:
    data/migrated/public/game_01_public.py
    data/migrated/public/game_02_public.py
    data/migrated/public/migration_warnings.json

The legacy files are executed with runpy so their helper functions can build
the event lists. Only use this script on your own trusted files.
"""

from __future__ import annotations

import json
import pprint
import runpy
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
SOURCE_DIR = ROOT / "data" / "public"
OUTPUT_DIR = ROOT / "data" / "migrated" / "public"

GAME_IDS = ("game_01", "game_02")

# Event types exposed by the recorder, plus game_end, which its dedicated
# End game button writes directly.
RECORDER_EVENT_KINDS = {
    "claim",
    "information_claim",
    "reported_claim",
    "reported_information",
    "nomination",
    "vote",
    "execution",
    "death",
    "public_statement",
    "day_summary",
    "other",
    "game_end",
}


def _load_legacy_record(game_id: str) -> dict[str, Any]:
    """Execute a trusted legacy file and get its public record/events."""
    source_path = SOURCE_DIR / f"{game_id}_public.py"

    if not source_path.is_file():
        raise FileNotFoundError(
            f"Legacy public log not found: {source_path}"
        )

    namespace = runpy.run_path(str(source_path))

    record = namespace.get(f"{game_id}_public")
    if isinstance(record, dict):
        result = dict(record)
        events = result.get("events", namespace.get("events"))
    else:
        events = namespace.get("events")
        result = {}

    if not isinstance(events, list):
        raise ValueError(
            f"{source_path} did not produce a public events list."
        )

    return {
        "schema_version": 1,
        "game_id": game_id,
        "player_seats": (
            result.get("player_seats")
            or list(range(1, int(result.get("player_count", 12)) + 1))
        ),
        "events": events,
    }


def _event_id(event: dict[str, Any]) -> int | None:
    value = event.get("event_id")
    return value if isinstance(value, int) else None


def _normalize_event(
    event: dict[str, Any],
    *,
    game_id: str,
    new_event_id: int,
    warnings: list[str],
) -> dict[str, Any]:
    """Keep only the recorder's top-level event fields and normalize data."""
    data = event.get("data")
    if not isinstance(data, dict):
        warnings.append(
            f"{game_id} event {_event_id(event)}: data was not a dict; "
            "replaced with {}."
        )
        data = {}

    data = dict(data)
    kind = event.get("kind")

    # The recorder GUI doesn't expose ability_trigger. Preserve the public
    # fact as a public statement instead. The execution cause is retained.
    if kind == "ability_trigger":
        ability = data.get("ability", "ability")
        actor = event.get("actor")
        target = event.get("target")
        data = {
            "statement": (
                f"{ability} ability triggered"
                + (f" by Player {actor}" if actor is not None else "")
                + (f" after Player {target} was nominated"
                   if target is not None else "")
                + "."
            )
        }
        kind = "public_statement"
        warnings.append(
            f"{game_id} event {_event_id(event)}: converted "
            "ability_trigger to public_statement; inspect wording."
        )

    # Recorder claim forms include claim_type. Add the default the recorder
    # GUI normally supplies.
    if kind in {"claim", "reported_claim"}:
        data.setdefault("claim_type", "claim")

    # Empath checked seats are stored at event.data level by the recorder.
    # Some legacy events placed them in reported_result.players instead.
    if data.get("ability") == "Empath":
        result = data.get("reported_result")
        if isinstance(result, dict):
            result = dict(result)

            if "checked_players" not in data:
                legacy_players = result.pop(
                    "checked_players",
                    result.pop("players_checked", result.get("players")),
                )

                if isinstance(legacy_players, list):
                    data["checked_players"] = legacy_players
                    # In the older Empath form, "players" here means the
                    # two seats checked, not an independent reported result.
                    result.pop("players", None)
                    warnings.append(
                        f"{game_id} event {_event_id(event)}: moved Empath "
                        "checked seats to data.checked_players."
                    )

            # Under the user's convention, for_day N identifies the result
            # received on night N.
            if "for_day" in result and "night_number" not in result:
                result["night_number"] = result.pop("for_day")
                warnings.append(
                    f"{game_id} event {_event_id(event)}: converted "
                    "reported_result.for_day to night_number."
                )

            data["reported_result"] = result

    # Normalize the free-text death cause wording used in the older log.
    if kind == "death" and data.get("cause") == "night death":
        data["cause"] = "night kill"

    if kind not in RECORDER_EVENT_KINDS:
        warnings.append(
            f"{game_id} event {_event_id(event)}: unrecognized event kind "
            f"{kind!r}; preserved unchanged."
        )

    phase = event.get("phase")
    if phase not in {"day", "night"}:
        warnings.append(
            f"{game_id} event {_event_id(event)}: invalid phase "
            f"{phase!r}; preserved unchanged."
        )

    return {
        "event_id": new_event_id,
        "round_number": int(event.get("round_number", 1)),
        "phase": phase,
        "kind": kind,
        "actor": event.get("actor"),
        "target": event.get("target"),
        "data": data,
    }


def _apply_game_01_timeline_corrections(
    events: list[dict[str, Any]],
    warnings: list[str],
) -> None:
    """Apply corrections supported by game_01's supplied text/answer key."""
    # In the supplied source, this Chef denial is logged at night, despite
    # being a public claim. Convert phase to day; retain order for review.
    for event in events:
        data = event["data"]

        if (
            event["kind"] == "claim"
            and event["actor"] == 7
            and event["round_number"] == 2
            and event["phase"] == "night"
            and data.get("character") == "Chef"
            and data.get("claim_type") == "denial"
        ):
            event["phase"] = "day"
            warnings.append(
                "game_01: changed Player 7's round-2 Chef denial from "
                "night to day. It remains before the day-2 death event in "
                "event order; verify whether it should be moved."
            )

    # The supplied source's Day 6 section starts with player 8's night
    # death, but that event and some following Day 6 events are labeled
    # round 5. The answer key records player 8 as the night-6 death, and
    # the section heading identifies these as Day 6.
    marker_index = next(
        (
            index
            for index, event in enumerate(events)
            if (
                event["kind"] == "death"
                and event["target"] == 8
                and event["round_number"] == 5
                and event["phase"] == "night"
            )
        ),
        None,
    )

    if marker_index is not None:
        for event in events[marker_index:]:
            if event["kind"] == "game_end":
                event["round_number"] = 6
                event["phase"] = "day"
                continue

            # The source's final section is Day 6. Normalize all events from
            # the night-death announcement through the end of that section.
            event["round_number"] = 6
            event["phase"] = "day"

        warnings.append(
            "game_01: normalized the final section beginning with "
            "Player 8's night death to round 6, day. This follows the "
            "source heading and answer-key night_deaths[6] entry."
        )


def _validate_record(
    record: dict[str, Any],
    *,
    game_id: str,
    warnings: list[str],
) -> None:
    seats = set(record["player_seats"])
    previous_round = 0

    for event in record["events"]:
        event_id = event["event_id"]
        round_number = event["round_number"]

        if round_number < previous_round:
            warnings.append(
                f"{game_id} event {event_id}: round number goes backward "
                f"to {round_number}."
            )
        previous_round = round_number

        for field in ("actor", "target"):
            value = event[field]
            if value is not None and (
                not isinstance(value, int) or value not in seats
            ):
                warnings.append(
                    f"{game_id} event {event_id}: {field}={value!r} is not "
                    "a valid player seat."
                )

        if event["kind"] == "vote":
            data = event["data"]
            voters = data.get("voters", [])
            nominee = data.get("nominee")

            if not isinstance(nominee, int) or nominee not in seats:
                warnings.append(
                    f"{game_id} event {event_id}: invalid/missing nominee."
                )

            if not isinstance(voters, list):
                warnings.append(
                    f"{game_id} event {event_id}: voters is not a list."
                )
            else:
                invalid = sorted(
                    voter for voter in voters
                    if not isinstance(voter, int) or voter not in seats
                )
                if invalid:
                    warnings.append(
                        f"{game_id} event {event_id}: invalid voter seats "
                        f"{invalid}."
                    )

    ids = [event["event_id"] for event in record["events"]]
    if ids != list(range(len(ids))):
        warnings.append(
            f"{game_id}: event IDs were normalized but are not contiguous."
        )


def migrate_game(game_id: str) -> tuple[Path, list[str]]:
    warnings: list[str] = []
    legacy = _load_legacy_record(game_id)

    seats = legacy["player_seats"]
    events = [
        _normalize_event(
            event,
            game_id=game_id,
            new_event_id=index,
            warnings=warnings,
        )
        for index, event in enumerate(legacy["events"])
    ]

    if game_id == "game_01":
        _apply_game_01_timeline_corrections(events, warnings)

    record = {
        "schema_version": 1,
        "game_id": game_id,
        "player_seats": seats,
        "events": events,
    }

    _validate_record(
        record,
        game_id=game_id,
        warnings=warnings,
    )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output_path = OUTPUT_DIR / f"{game_id}_public.py"

    text = (
        "# Public transcript: safe to give to inference.\n"
        f"{game_id}_public = "
        + pprint.pformat(record, sort_dicts=False, width=100)
        + "\n"
    )
    output_path.write_text(text, encoding="utf-8")

    return output_path, warnings


def main() -> None:
    all_warnings: dict[str, list[str]] = {}

    for game_id in GAME_IDS:
        output_path, warnings = migrate_game(game_id)
        all_warnings[game_id] = warnings

        print(f"{game_id}: wrote {output_path}")
        print(f"  events: {len(runpy.run_path(str(output_path))[f'{game_id}_public']['events'])}")
        print(f"  warnings: {len(warnings)}")

        for warning in warnings:
            print(f"  REVIEW: {warning}")

    warning_path = OUTPUT_DIR.parent / "migration_warnings.json"
    warning_path.write_text(
        json.dumps(all_warnings, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\nReview warnings: {warning_path}")


if __name__ == "__main__":
    main()