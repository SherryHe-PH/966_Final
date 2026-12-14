# audit_information_consistency.py
"""Audit information consistency against known answer-key worlds.

This is an offline validation tool:
- It uses answer keys to construct each game's known world.
- It checks public information claims against that world.
- It does not feed answer keys to the inference model.
- It writes reports to test/information_consistency_audit/.

Any "inconsistent" result should be reviewed. It can reveal a checker bug,
a transcript/answer-key mismatch, or a genuinely inconsistent record.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from candidate_world import CandidateGrimoire
from information_consistency import check_public_information
from records import load_all_game_pairs


ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "test" / "information_consistency_audit"


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _mapping_get_int_key(mapping: Any, key: int) -> Any:
    """Read a mapping whose key may be int or a JSON string."""
    if not isinstance(mapping, dict):
        return None
    if key in mapping:
        return mapping[key]
    return mapping.get(str(key))


def build_answer_key_world(
    answer_key: dict[str, Any],
) -> CandidateGrimoire:
    """Build a CandidateGrimoire from an answer key for audit only."""
    initial_roles: dict[int, str] = {}
    drunk_beliefs: dict[int, str] = {}

    for raw_seat, info in answer_key.get("initial_roles", {}).items():
        seat = _as_int(raw_seat)
        if seat is None or not isinstance(info, dict):
            continue

        role = info.get("actual_role")
        if not isinstance(role, str):
            continue

        initial_roles[seat] = role

        belief = info.get("believed_character")
        if role == "Drunk" and isinstance(belief, str):
            drunk_beliefs[seat] = belief

    poison_targets: dict[int, int] = {}

    # Use the answer key's per-night Poisoner targets where recorded.
    poisoner_data = answer_key.get("poisoner", {})
    if isinstance(poisoner_data, dict):
        targets = poisoner_data.get("targets_by_night", {})
        if isinstance(targets, dict):
            for raw_night, raw_target in targets.items():
                night = _as_int(raw_night)
                target = _as_int(raw_target)
                if night is not None and target is not None:
                    poison_targets[night] = target

    # The recorder stores first-night information separately. Add the
    # Poisoner's first-night target if the answer key has it.
    first_night = answer_key.get("first_night_information", {})
    if isinstance(first_night, dict):
        initial_poisoner_seats = {
            seat for seat, role in initial_roles.items()
            if role == "Poisoner"
        }

        for key, record in first_night.items():
            if not isinstance(record, dict):
                continue

            player = _as_int(record.get("player"))
            target = _as_int(record.get("target"))
            key_looks_like_poisoner = (
                isinstance(key, str)
                and "poisoner" in key.casefold()
            )

            if target is None:
                continue

            if key_looks_like_poisoner or player in initial_poisoner_seats:
                poison_targets.setdefault(1, target)
                break

    role_changes = answer_key.get("role_changes", [])
    if not isinstance(role_changes, list):
        role_changes = []

    return CandidateGrimoire(
        candidate_id=f"{answer_key.get('game_id', 'game')}_answer_key_audit",
        player_count=int(answer_key["player_count"]),
        initial_roles=initial_roles,
        drunk_beliefs=drunk_beliefs,
        role_changes=role_changes,
        poison_targets_by_night=poison_targets,
    )


def audit_game(
    game_id: str,
    public_record: dict[str, Any],
    answer_key: dict[str, Any],
) -> dict[str, Any]:
    world = build_answer_key_world(answer_key)

    valid, setup_message = world.validate()
    if not valid:
        raise ValueError(
            f"{game_id}: answer-key starting setup failed validation: "
            f"{setup_message}"
        )

    results = check_public_information(world, public_record)

    status_counts = Counter(result.status for result in results)
    inconsistent_results = [
        {
            "event_id": result.event_id,
            "reporter": result.reporter,
            "ability": result.ability,
            "reported_value": result.reported_value,
            "information_night": result.information_night,
            "attribution_method": result.attribution_method,
            "possible_values": list(result.possible_values),
            "reason": result.reason,
        }
        for result in results
        if result.status == "inconsistent"
    ]

    result_rows = [
        {
            "status": result.status,
            "event_id": result.event_id,
            "reporter": result.reporter,
            "ability": result.ability,
            "reported_value": result.reported_value,
            "information_night": result.information_night,
            "attribution_method": result.attribution_method,
            "possible_values": list(result.possible_values),
            "reason": result.reason,
        }
        for result in results
    ]

    return {
        "game_id": game_id,
        "purpose": "answer-key-world checker audit only; not inference",
        "setup_validation": setup_message,
        "poison_targets_used": {
            str(night): target
            for night, target in sorted(
                world.poison_targets_by_night.items()
            )
        },
        "checked_report_count": len(results),
        "status_counts": {
            "consistent": status_counts.get("consistent", 0),
            "inconsistent": status_counts.get("inconsistent", 0),
            "unknown": status_counts.get("unknown", 0),
        },
        "inconsistent_reports": inconsistent_results,
        "results": result_rows,
    }



def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    games = load_all_game_pairs()

    overall = Counter()
    summary_rows = []

    for game_id, (public_record, answer_key) in sorted(games.items()):
        audit = audit_game(game_id, public_record, answer_key)

        output_path = OUTPUT_DIR / f"{game_id}.json"
        output_path.write_text(
            json.dumps(audit, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        counts = audit["status_counts"]
        overall.update(counts)

        summary_rows.append({
            "game_id": game_id,
            "checked_report_count": audit["checked_report_count"],
            **counts,
        })

        print(
            f"{game_id}: "
            f"consistent={counts['consistent']}, "
            f"inconsistent={counts['inconsistent']}, "
            f"unknown={counts['unknown']}"
        )

        for item in audit["inconsistent_reports"]:
            print(
                f"  INCONSISTENT event {item['event_id']}: "
                f"{item['ability']} player {item['reporter']}, "
                f"night={item['information_night']}; "
                f"{item['reason']}"
            )

    summary = {
        "purpose": "answer-key-world checker audit only; not inference",
        "game_count": len(summary_rows),
        "overall_status_counts": {
            "consistent": overall.get("consistent", 0),
            "inconsistent": overall.get("inconsistent", 0),
            "unknown": overall.get("unknown", 0),
        },
        "games": summary_rows,
    }

    summary_path = OUTPUT_DIR / "summary.json"
    summary_path.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"\nDetailed audits: {OUTPUT_DIR.resolve()}")
    print(f"Summary:         {summary_path.resolve()}")
    print("Overall:", summary["overall_status_counts"])


if __name__ == "__main__":
    main()