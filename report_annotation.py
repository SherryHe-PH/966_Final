# extract_report_pairs.py
"""Pair public information reports with answer-key information.

Pairing uses reporter/source player, ability, and explicit night when
available—not whether the reported content matches the answer key.

Outputs are training/scoring data. Do not supply them to inference.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from records import load_all_game_pairs
from roles import ROLES


ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "test" / "report_pairs"

# These keys are metadata rather than the reported information itself.
IGNORED_RESULT_KEYS = {
    "note",
    "night",
    "for_night",
    "for_day",
    "round_number",
}


def normalize_name(value: str) -> str:
    """Normalize role/ability names for matching."""
    return " ".join(value.casefold().replace("_", " ").split())


ROLE_NAMES_BY_NORMALIZED_NAME = {
    normalize_name(role.name): role.name
    for role in ROLES
}


def canonical_ability(record_key: str) -> str | None:
    """Convert keys such as 'fortune_teller' or 'drunk_fortune_teller'.

    Returns None for keys that do not identify a Trouble Brewing character.
    """
    key = normalize_name(record_key)

    if key.startswith("drunk "):
        key = key[len("drunk "):]

    return ROLE_NAMES_BY_NORMALIZED_NAME.get(key)


def as_int(value: Any) -> int | None:
    """Convert integer-like dictionary keys safely."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def get_hidden_information_payload(record: dict[str, Any]) -> dict[str, Any] | None:
    """Get the information result recorded for a hidden role action.

    Supports recorder-style nested `information_given` and older records
    where information fields are stored directly in the role record.
    """
    information = record.get("information_given")

    if isinstance(information, dict):
        return information

    # Older answer keys may store first-night results directly on the record.
    metadata = {
        "player",
        "believed_character",
        "poisoned",
        "note",
        "target",
        "killed_player",
        "protected_player",
        "master",
        "chosen_player",
        "players_chosen",
        "players_checked",
        "players_shown",
    }

    direct_information = {
        key: value
        for key, value in record.items()
        if key not in metadata
    }

    return direct_information or None


def collect_hidden_reports(
    answer_key: dict[str, Any],
) -> list[dict[str, Any]]:
    """Extract information-receipt records from an answer key."""
    hidden_records: list[dict[str, Any]] = []

    # First-night information is treated as night 1.
    first_night = answer_key.get("first_night_information", {})
    if isinstance(first_night, dict):
        for record_key, record in first_night.items():
            if not isinstance(record, dict):
                continue

            player = as_int(record.get("player"))
            ability = canonical_ability(record_key)
            payload = get_hidden_information_payload(record)

            if player is None or ability is None or payload is None:
                continue

            hidden_records.append({
                "player": player,
                "ability": ability,
                "night_number": 1,
                "source_record": "first_night_information",
                "record_key": record_key,
                "information_given": payload,
                "poisoned": bool(record.get("poisoned", False)),
            })

    # Later night actions are keyed by night number.
    night_actions = answer_key.get("night_actions", {})
    if isinstance(night_actions, dict):
        for raw_night, entries in night_actions.items():
            night_number = as_int(raw_night)
            if night_number is None or not isinstance(entries, dict):
                continue

            for record_key, record in entries.items():
                if not isinstance(record, dict):
                    continue

                player = as_int(record.get("player"))
                ability = canonical_ability(record_key)
                payload = get_hidden_information_payload(record)

                if player is None or ability is None or payload is None:
                    continue

                hidden_records.append({
                    "player": player,
                    "ability": ability,
                    "night_number": night_number,
                    "source_record": "night_actions",
                    "record_key": record_key,
                    "information_given": payload,
                    "poisoned": bool(record.get("poisoned", False)),
                })

    # Remove exact duplicate records, which can occur when an answer key
    # repeats the same first-night entry under night_actions[1].
    unique: dict[str, dict[str, Any]] = {}
    for record in hidden_records:
        signature = json.dumps(record, sort_keys=True, ensure_ascii=False)
        unique[signature] = record

    return list(unique.values())


def _clean_result(value: Any) -> Any:
    """Remove non-result metadata recursively before comparing."""
    if isinstance(value, dict):
        return {
            key: _clean_result(item)
            for key, item in value.items()
            if key not in IGNORED_RESULT_KEYS
        }

    if isinstance(value, list):
        return [_clean_result(item) for item in value]

    return value


def _flatten_result(
    value: Any,
    prefix: tuple[str, ...] = (),
) -> dict[tuple[str, ...], Any]:
    """Flatten nested dictionaries; lists remain values for exact comparison."""
    if isinstance(value, dict):
        flattened: dict[tuple[str, ...], Any] = {}
        for key, item in value.items():
            if key in IGNORED_RESULT_KEYS:
                continue
            flattened.update(
                _flatten_result(item, prefix + (str(key),))
            )
        return flattened

    return {prefix: value}


def compare_report_to_received(
    reported_result: Any,
    information_given: Any,
) -> dict[str, Any]:
    """Compare overlapping reported fields with the answer-key result.

    This comparison is performed only after pairing. It does not determine
    which hidden night record is selected.
    """
    if not isinstance(reported_result, dict):
        return {
            "status": "not_comparable",
            "reason": "Public reported_result is not a dictionary.",
            "matching_fields": [],
            "conflicting_fields": [],
            "reported_fields_missing_from_answer_key": [],
            "answer_key_fields_not_reported": [],
        }

    if not isinstance(information_given, dict):
        return {
            "status": "not_comparable",
            "reason": "Answer-key information is not a dictionary.",
            "matching_fields": [],
            "conflicting_fields": [],
            "reported_fields_missing_from_answer_key": [],
            "answer_key_fields_not_reported": [],
        }

    reported_flat = _flatten_result(_clean_result(reported_result))
    received_flat = _flatten_result(_clean_result(information_given))

    reported_paths = set(reported_flat)
    received_paths = set(received_flat)
    overlap = reported_paths & received_paths

    matching = sorted(
        ".".join(path) for path in overlap
        if reported_flat[path] == received_flat[path]
    )
    conflicting = sorted(
        ".".join(path) for path in overlap
        if reported_flat[path] != received_flat[path]
    )
    missing_from_key = sorted(
        ".".join(path) for path in reported_paths - received_paths
    )
    not_reported = sorted(
        ".".join(path) for path in received_paths - reported_paths
    )

    if not overlap:
        status = "not_comparable"
        reason = "No comparable information fields overlap."
    elif conflicting:
        status = "conflict"
        reason = "At least one reported field differs from information given."
    elif missing_from_key:
        status = "partial_match"
        reason = (
            "Compared fields match, but some public fields are absent "
            "from the answer-key record."
        )
    else:
        status = "match"
        reason = "All reported fields found in the answer key match."

    return {
        "status": status,
        "reason": reason,
        "matching_fields": matching,
        "conflicting_fields": conflicting,
        "reported_fields_missing_from_answer_key": missing_from_key,
        "answer_key_fields_not_reported": not_reported,
    }


def expand_public_report_event(event: dict[str, Any]) -> list[dict[str, Any]]:
    """Turn a public information event into one or more report records.

    A `reported_night_results` list is split into individual reports because
    each item may identify its own night. Other reports remain one record.
    """
    data = event.get("data", {})
    if not isinstance(data, dict):
        data = {}

    reported_result = data.get("reported_result", {})
    if not isinstance(reported_result, dict):
        reported_result = {}

    base = {
        "event_id": event.get("event_id"),
        "round_number": event.get("round_number"),
        "phase": event.get("phase"),
        "event_kind": event.get("kind"),
        "actor": event.get("actor"),
        "source_player": data.get("source_player"),
        "ability": data.get("ability"),
    }

    bundled = reported_result.get("reported_night_results")
    if isinstance(bundled, list):
        expanded = []

        for index, item in enumerate(bundled):
            if not isinstance(item, dict):
                continue

            item_result = {
                key: value
                for key, value in item.items()
                if key not in {"night", "for_night", "round_number"}
            }

            expanded.append({
                **base,
                "report_index": index,
                "explicit_night_number": as_int(
                    item.get("night", item.get("for_night"))
                ),
                "reported_result": item_result,
            })

        return expanded

    explicit_night = as_int(
        reported_result.get(
            "night",
            reported_result.get("for_night"),
        )
    )

    cleaned_result = {
        key: value
        for key, value in reported_result.items()
        if key not in {"night", "for_night"}
    }

    return [{
        **base,
        "report_index": None,
        "explicit_night_number": explicit_night,
        "reported_result": cleaned_result,
    }]


def collect_public_reports(public_record: dict[str, Any]) -> list[dict[str, Any]]:
    """Collect direct and relayed public information reports."""
    reports: list[dict[str, Any]] = []

    for event in sorted(
        public_record.get("events", []),
        key=lambda item: item.get("event_id", -1),
    ):
        if event.get("kind") not in {
            "information_claim",
            "reported_information",
        }:
            continue

        reports.extend(expand_public_report_event(event))

    return reports
def actual_role_at_report(
    answer_key: dict[str, Any],
    player: int,
    event: dict[str, Any],
) -> str | None:
    """Return the player's actual role at the time of a public report."""
    initial_roles = answer_key.get("initial_roles", {})
    player_info = initial_roles.get(player)

    if player_info is None:
        player_info = initial_roles.get(str(player))

    if not isinstance(player_info, dict):
        return None

    role_name = player_info.get("actual_role")
    if not isinstance(role_name, str):
        return None

    report_time = (
        int(event.get("round_number", 1)),
        0 if event.get("phase", "day") == "day" else 1,
    )

    changes = sorted(
        (
            change
            for change in answer_key.get("role_changes", [])
            if int(change["player"]) == player
        ),
        key=lambda change: (
            int(change["round_number"]),
            0 if change["phase"] == "day" else 1,
        ),
    )

    for change in changes:
        change_time = (
            int(change["round_number"]),
            0 if change["phase"] == "day" else 1,
        )
        if change_time <= report_time:
            role_name = change["to_role"]

    return role_name


def report_receipt_matches(
    reported_result: Any,
    hidden_records: list[dict[str, Any]],
    *,
    reporter: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Find compatible received information for reporter and other players.

    Matching is based on overlapping report content, not ability name or
    night. This is diagnostic: a match does not prove the reporter copied
    that player's information.
    """
    own_matches = []
    other_player_matches = []

    for hidden in hidden_records:
        comparison = compare_report_to_received(
            reported_result,
            hidden.get("information_given", {}),
        )

        # Require at least one equal comparable field and no conflicting
        # comparable fields. This allows partial reports.
        has_matching_content = bool(comparison.get("matching_fields"))
        has_conflict = bool(comparison.get("conflicting_fields"))

        if not has_matching_content or has_conflict:
            continue

        match = {
            "player": hidden.get("player"),
            "ability": hidden.get("ability"),
            "night_number": hidden.get("night_number"),
            "comparison_status": comparison.get("status"),
            "matching_fields": comparison.get("matching_fields", []),
        }

        if hidden.get("player") == reporter:
            own_matches.append(match)
        else:
            other_player_matches.append(match)

    return own_matches, other_player_matches


def add_report_diagnostics(
    report: dict[str, Any],
    event: dict[str, Any],
    answer_key: dict[str, Any],
    hidden_records: list[dict[str, Any]],
) -> None:
    """Add role-consistency and receipt-content diagnostics to one report."""
    reporter = as_int(report.get("actor"))
    ability = report.get("ability")

    if reporter is None:
        report["diagnostics"] = {
            "status": "insufficient_reporter_data",
        }
        return

    actual_role = actual_role_at_report(answer_key, reporter, event)

    initial_roles = answer_key.get("initial_roles", {})
    player_info = initial_roles.get(reporter)
    if player_info is None:
        player_info = initial_roles.get(str(reporter))
    if not isinstance(player_info, dict):
        player_info = {}

    believed_character = player_info.get("believed_character")

    claimed_ability = (
        ROLE_NAMES_BY_NORMALIZED_NAME.get(normalize_name(ability))
        if isinstance(ability, str)
        else None
    )

    if claimed_ability is None or actual_role is None:
        ability_role_status = "unknown"
    elif claimed_ability == actual_role:
        ability_role_status = "matches_actual_role"
    elif (
        actual_role == "Drunk"
        and isinstance(believed_character, str)
        and normalize_name(claimed_ability)
            == normalize_name(believed_character)
    ):
        ability_role_status = "matches_drunk_belief"
    else:
        ability_role_status = "does_not_match_actual_role"

    own_matches, other_matches = report_receipt_matches(
        report.get("reported_result", {}),
        hidden_records,
        reporter=reporter,
    )

    if own_matches:
        receipt_content_status = "matches_reporter_receipt"
    elif other_matches:
        receipt_content_status = "matches_other_player_receipt"
    else:
        receipt_content_status = "no_receipt_match_found"

    # These are clues for review, not verified intent labels.
    if own_matches:
        assessment = "content_matches_reporter_receipt"
    elif other_matches:
        assessment = "possible_relay_or_shared_information"
    elif ability_role_status == "does_not_match_actual_role":
        assessment = "possible_bluff_or_fabrication"
    elif receipt_content_status == "no_receipt_match_found":
        assessment = "unverified_no_match_found"
    else:
        assessment = "undetermined"

    report["diagnostics"] = {
        "reporter_actual_role_at_event": actual_role,
        "reporter_believed_character": believed_character,
        "claimed_ability": claimed_ability,
        "ability_role_status": ability_role_status,
        "receipt_content_status": receipt_content_status,
        "matches_reporter_receipts": own_matches,
        "matches_other_players_receipts": other_matches,
        "fabrication_assessment": assessment,
        "fabrication_assessment_is_heuristic": True,
    }

def pair_reports_for_game(
    public_record: dict[str, Any],
    answer_key: dict[str, Any],
) -> dict[str, Any]:
    """Pair public information reports to hidden receipts conservatively."""
    game_id = public_record.get("game_id")

    if game_id != answer_key.get("game_id"):
        raise ValueError("Public record and answer key game IDs differ.")

    hidden_records = collect_hidden_reports(answer_key)
    public_reports = collect_public_reports(public_record)

    matched: list[dict[str, Any]] = []
    ambiguous: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []

    for report in public_reports:
        actor = as_int(report.get("actor"))
        source_player = as_int(report.get("source_player"))
        ability = report.get("ability")

        # For direct information_claim, actor is the player making the
        # ability report. For reported_information, only an explicit
        # source_player identifies whose received information is being
        # relayed. Do not assume actor is the original recipient.
        if report["event_kind"] == "information_claim":
            subject = actor
        else:
            subject = source_player

        if subject is None:
            unmatched.append({
                **report,
                "status": "unmatched",
                "reason": (
                    "No source_player was provided for this relayed report; "
                    "the information recipient is unknown."
                ),
            })
            continue

        if not isinstance(ability, str):
            unmatched.append({
                **report,
                "status": "unmatched",
                "reason": "Public report has no usable ability field.",
            })
            continue

        canonical = ROLE_NAMES_BY_NORMALIZED_NAME.get(normalize_name(ability))
        if canonical is None:
            unmatched.append({
                **report,
                "status": "unmatched",
                "reason": f"Unknown ability name: {ability!r}.",
            })
            continue

        candidates = [
            hidden
            for hidden in hidden_records
            if hidden["player"] == subject
            and hidden["ability"] == canonical
        ]

        explicit_night = report.get("explicit_night_number")
        if explicit_night is not None:
            candidates = [
                hidden for hidden in candidates
                if hidden["night_number"] == explicit_night
            ]

        if not candidates:
            unmatched.append({
                **report,
                "subject_player": subject,
                "ability": canonical,
                "status": "unmatched",
                "reason": (
                    "No answer-key information record matched this "
                    "player, ability, and any explicit night."
                ),
            })
            continue

        if len(candidates) > 1:
            ambiguous.append({
                **report,
                "subject_player": subject,
                "ability": canonical,
                "status": "ambiguous",
                "reason": (
                    "Multiple answer-key nights match this player and "
                    "ability, but the public report does not identify which "
                    "night it refers to."
                ),
                "candidate_nights": sorted({
                    candidate["night_number"]
                    for candidate in candidates
                }),
                "candidate_records": candidates,
            })
            continue

        hidden = candidates[0]
        comparison = compare_report_to_received(
            report.get("reported_result", {}),
            hidden.get("information_given", {}),
        )

        matched.append({
            **report,
            "subject_player": subject,
            "ability": canonical,
            "status": "matched",
            "matched_night": hidden["night_number"],
            "hidden_record_source": hidden["source_record"],
            "hidden_record_key": hidden["record_key"],
            "received_result": hidden["information_given"],
            "received_result_poisoned": hidden["poisoned"],
            "comparison": comparison,
        })

        # Add diagnostics to every public report, including unmatched reports.
    # The answer key is used here for training/scoring only.
    events_by_id = {
        int(event["event_id"]): event
        for event in public_record.get("events", [])
        if event.get("event_id") is not None
    }

    for report in matched + ambiguous + unmatched:
        event_id = report.get("event_id")
        if event_id is None:
            report["diagnostics"] = {
                "status": "missing_event_id",
            }
            continue

        event = events_by_id.get(int(event_id))
        if event is None:
            report["diagnostics"] = {
                "status": "public_event_not_found",
            }
            continue

        add_report_diagnostics(
            report=report,
            event=event,
            answer_key=answer_key,
            hidden_records=hidden_records,
        )

    return {
        "schema_version": 1,
        "game_id": game_id,
        "source": "training/scoring only; contains answer-key information",
        "counts": {
            "public_report_items": len(public_reports),
            "matched": len(matched),
            "ambiguous": len(ambiguous),
            "unmatched": len(unmatched),
        },
        "matched": matched,
        "ambiguous": ambiguous,
        "unmatched": unmatched,
    }


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    game_pairs = load_all_game_pairs()

    totals = {
        "matched": 0,
        "ambiguous": 0,
        "unmatched": 0,
    }

    for game_id, (public_record, answer_key) in sorted(game_pairs.items()):
        result = pair_reports_for_game(public_record, answer_key)

        output_path = OUTPUT_DIR / f"{game_id}_report_pairs.json"
        output_path.write_text(
            json.dumps(result, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        for key in totals:
            totals[key] += result["counts"][key]

        print(
            f"{game_id}: "
            f"matched={result['counts']['matched']}, "
            f"ambiguous={result['counts']['ambiguous']}, "
            f"unmatched={result['counts']['unmatched']}"
        )

    summary_path = OUTPUT_DIR / "summary.json"
    summary_path.write_text(
        json.dumps(totals, indent=2),
        encoding="utf-8",
    )

    print(f"\nWrote report pairs to: {OUTPUT_DIR.resolve()}")
    print(f"Overall counts: {totals}")
    print(f"Summary: {summary_path.resolve()}")


if __name__ == "__main__":
    main()