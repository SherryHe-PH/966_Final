# test_last_claim_pattern.py
"""Summarize direct role-claim histories and last-claim matches.

Outputs:
    test/last_claim_pattern/history_counts.csv
    test/last_claim_pattern/claim_match_summary.json
    test/last_claim_pattern/player_details.csv

A reported_claim is treated as an external report about a player, not as
that player's own direct claim.
"""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from records import load_all_game_pairs
from roles import get_role


ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "test" / "last_claim_pattern"

BROAD_CATEGORY_CLAIMS = {
    "townsfolk",
    "outsider",
    "minion",
    "demon",
}


def get_by_seat(mapping: Any, seat: int) -> Any:
    """Read a seat-keyed mapping with either integer or string keys."""
    if not isinstance(mapping, dict):
        return None
    if seat in mapping:
        return mapping[seat]
    return mapping.get(str(seat))


def event_time(event: dict[str, Any]) -> tuple[int, int, int]:
    """Order events by round, day/night phase, then event ID."""
    phase_order = 0 if event.get("phase") == "day" else 1
    return (
        int(event.get("round_number", 1)),
        phase_order,
        int(event.get("event_id", -1)),
    )


def role_at_event(
    answer_key: dict[str, Any],
    player: int,
    event: dict[str, Any],
) -> str:
    """Return a player's actual role when the public claim was made."""
    player_info = get_by_seat(
        answer_key.get("initial_roles", {}),
        player,
    )
    if not isinstance(player_info, dict):
        raise ValueError(
            f"{answer_key.get('game_id')}: missing initial role "
            f"for seat {player}."
        )

    role_name = player_info.get("actual_role")
    if not isinstance(role_name, str):
        raise ValueError(
            f"{answer_key.get('game_id')}: invalid initial role "
            f"for seat {player}."
        )

    query_time = event_time(event)

    role_changes = sorted(
        (
            change
            for change in answer_key.get("role_changes", [])
            if int(change["player"]) == player
        ),
        key=lambda change: (
            int(change["round_number"]),
            0 if change["phase"] == "day" else 1,
            -1,
        ),
    )

    for change in role_changes:
        change_time = (
            int(change["round_number"]),
            0 if change["phase"] == "day" else 1,
            -1,
        )
        if change_time <= query_time:
            role_name = change["to_role"]

    return get_role(role_name).name


def classify_claim_label(value: Any) -> tuple[str, str | None]:
    """Classify a public character label as exact, broad, or other."""
    if not isinstance(value, str) or not value.strip():
        return "missing", None

    normalized = value.strip().casefold()

    if normalized in BROAD_CATEGORY_CLAIMS:
        return "broad", value.strip().title()

    try:
        return "exact", get_role(value).name
    except ValueError:
        return "other", value.strip()


def player_claim_histories(
    public_record: dict[str, Any],
) -> tuple[
    dict[int, list[dict[str, Any]]],
    dict[int, list[dict[str, Any]]],
]:
    """Collect affirmative direct claims and claims reported by others.

    Returns:
        direct_claims: affirmative direct claim events, grouped by claimant.
        reported_about: reported_claim events, grouped by subject.

    Recorder convention for reported_claim:
        actor = person reporting the claim
        data["source_player"] = player the report is about
    """
    direct_claims: dict[int, list[dict[str, Any]]] = defaultdict(list)
    reported_about: dict[int, list[dict[str, Any]]] = defaultdict(list)

    for event in sorted(
        public_record.get("events", []),
        key=lambda item: item.get("event_id", -1),
    ):
        kind = event.get("kind")
        data = event.get("data", {})
        if not isinstance(data, dict):
            continue

        if kind == "claim":
            actor = event.get("actor")
            if not isinstance(actor, int):
                continue

            claim_type = data.get("claim_type", "claim")
            if claim_type != "claim":
                # Denials and retractions are not affirmative role claims.
                continue

            label_kind, label = classify_claim_label(
                data.get("character")
            )
            if label_kind in {"exact", "broad"}:
                direct_claims[actor].append({
                    **event,
                    "label_kind": label_kind,
                    "canonical_label": label,
                })

        elif kind == "reported_claim":
            subject = data.get("source_player")
            if not isinstance(subject, int):
                # No known subject: cannot count this as a report about a
                # particular player.
                continue

            label_kind, label = classify_claim_label(
                data.get("character")
            )
            reported_about[subject].append({
                **event,
                "label_kind": label_kind,
                "canonical_label": label,
            })

    return direct_claims, reported_about


def _history_type(
    direct_claims: list[dict[str, Any]],
) -> str:
    exact_count = sum(
        claim["label_kind"] == "exact"
        for claim in direct_claims
    )
    broad_count = sum(
        claim["label_kind"] == "broad"
        for claim in direct_claims
    )
    other_count = sum(
        claim["label_kind"] == "other"
        for claim in direct_claims
    )

    if exact_count >= 2:
        return "two_or_more_exact_claims"
    if exact_count == 1:
        return "one_exact_claim"
    if broad_count > 0:
        return "only_broad_category_claims"
    if other_count > 0:
        return "other_direct_claim_only"
    return "no_direct_role_claim"


def _alignment_group(actual_role: str) -> str:
    if actual_role == "Drunk":
        return "drunk"
    return "evil" if get_role(actual_role).is_evil else "good_non_drunk"


def analyze_games(
    game_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Analyze every player in every game, including single claimants."""
    detail_rows: list[dict[str, Any]] = []

    # History counts are grouped by team, history type, and whether someone
    # else publicly reported a claim about the player.
    history_counts: Counter[tuple[str, str, bool]] = Counter()

    # Match summaries distinguish one versus multiple exact claims.
    match_counts: dict[tuple[str, str], Counter] = defaultdict(Counter)

    for game_id, (public_record, answer_key) in sorted(game_pairs.items()):
        direct_by_player, reported_about = player_claim_histories(public_record)

        for player in public_record.get("player_seats", []):
            direct = sorted(
                direct_by_player.get(player, []),
                key=event_time,
            )
            external_reports = sorted(
                reported_about.get(player, []),
                key=event_time,
            )

            history_type = _history_type(direct)

            initial_info = get_by_seat(
                answer_key.get("initial_roles", {}),
                player,
            )
            if not isinstance(initial_info, dict):
                raise ValueError(
                    f"{game_id}: missing answer-key role for seat {player}."
                )

            initial_role = get_role(
                initial_info["actual_role"]
            ).name
            group = _alignment_group(initial_role)
            reported_by_someone_else = bool(external_reports)

            history_counts[
                (group, history_type, reported_by_someone_else)
            ] += 1

            exact_claims = [
                claim for claim in direct
                if claim["label_kind"] == "exact"
            ]

            last_exact_claim = exact_claims[-1] if exact_claims else None
            actual_role_at_last_claim = None
            last_claim_matches_actual = None
            last_claim_matches_drunk_belief = None
            reported_before_last_claim = None

            if last_exact_claim is not None:
                actual_role_at_last_claim = role_at_event(
                    answer_key,
                    player,
                    last_exact_claim,
                )
                last_claim_matches_actual = (
                    last_exact_claim["canonical_label"]
                    == actual_role_at_last_claim
                )

                if actual_role_at_last_claim == "Drunk":
                    belief = initial_info.get("believed_character")
                    if isinstance(belief, str):
                        try:
                            belief = get_role(belief).name
                        except ValueError:
                            belief = None

                    if belief is not None:
                        last_claim_matches_drunk_belief = (
                            last_exact_claim["canonical_label"] == belief
                        )

                last_time = event_time(last_exact_claim)
                reported_before_last_claim = any(
                    event_time(report) < last_time
                    for report in external_reports
                )

                # Add to exactly-one or multiple-claim match summaries.
                if len(exact_claims) == 1:
                    claim_count_group = "one_exact_claim"
                else:
                    claim_count_group = "two_or_more_exact_claims"

                match_counts[(group, claim_count_group)]["eligible"] += 1
                match_counts[
                    (group, claim_count_group)
                ]["matches_actual"] += int(last_claim_matches_actual)

                if group == "drunk":
                    match_counts[
                        (group, claim_count_group)
                    ]["matches_belief_eligible"] += int(
                        last_claim_matches_drunk_belief is not None
                    )
                    match_counts[
                        (group, claim_count_group)
                    ]["matches_belief"] += int(
                        bool(last_claim_matches_drunk_belief)
                    )

            detail_rows.append({
                "game_id": game_id,
                "player": player,
                "initial_role": initial_role,
                "alignment_group": group,
                "history_type": history_type,
                "direct_affirmative_claim_count": len(direct),
                "exact_character_claim_count": len(exact_claims),
                "broad_category_claim_count": sum(
                    claim["label_kind"] == "broad"
                    for claim in direct
                ),
                "reported_claim_count": len(external_reports),
                "role_reported_by_someone_else": reported_by_someone_else,
                "last_exact_claim_event_id": (
                    last_exact_claim.get("event_id")
                    if last_exact_claim else None
                ),
                "last_exact_claim_round": (
                    last_exact_claim.get("round_number")
                    if last_exact_claim else None
                ),
                "last_exact_claimed_role": (
                    last_exact_claim["canonical_label"]
                    if last_exact_claim else None
                ),
                "actual_role_at_last_exact_claim":
                    actual_role_at_last_claim,
                "last_claim_matches_actual_role":
                    last_claim_matches_actual,
                "drunk_believed_character":
                    initial_info.get("believed_character"),
                "last_claim_matches_drunk_belief":
                    last_claim_matches_drunk_belief,
                "reported_about_player_before_last_direct_claim":
                    reported_before_last_claim,
            })

    return detail_rows, {
        "history_counts": history_counts,
        "match_counts": match_counts,
    }


def fraction(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    games = load_all_game_pairs()

    detail_rows, analysis = analyze_games(games)

    # All-player history table. Includes single claimants and no-claim players.
    history_path = OUTPUT_DIR / "history_counts.csv"
    history_rows = []

    for (group, history_type, reported), count in sorted(
        analysis["history_counts"].items()
    ):
        history_rows.append({
            "alignment_group": group,
            "claim_history_type": history_type,
            "role_reported_by_someone_else": reported,
            "player_game_count": count,
        })

    with history_path.open("w", newline="", encoding="utf-8") as file:
        columns = [
            "alignment_group",
            "claim_history_type",
            "role_reported_by_someone_else",
            "player_game_count",
        ]
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(history_rows)

    # Last exact direct claim match rates, split by exactly one versus 2+.
    match_summary = {}

    for (group, claim_count_group), counts in sorted(
        analysis["match_counts"].items()
    ):
        row = {
            "eligible_players": counts["eligible"],
            "last_claim_matches_actual_role": counts["matches_actual"],
            "actual_role_match_rate": fraction(
                counts["matches_actual"],
                counts["eligible"],
            ),
        }

        if group == "drunk":
            belief_denominator = counts["matches_belief_eligible"]
            row.update({
                "drunk_belief_comparable_players": belief_denominator,
                "last_claim_matches_believed_character":
                    counts["matches_belief"],
                "believed_character_match_rate": fraction(
                    counts["matches_belief"],
                    belief_denominator,
                ),
            })

        match_summary[f"{group}__{claim_count_group}"] = row

    summary_path = OUTPUT_DIR / "claim_match_summary.json"
    summary_path.write_text(
        json.dumps(match_summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    details_path = OUTPUT_DIR / "player_details.csv"
    if detail_rows:
        columns = list(dict.fromkeys(
            key for row in detail_rows for key in row
        ))
        with details_path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=columns)
            writer.writeheader()
            writer.writerows(detail_rows)

    print(f"All-player history counts: {history_path}")
    print(f"Last-claim match rates:    {summary_path}")
    print(f"Player-level details:      {details_path}")

    print("\nLast direct exact-claim match rates:")
    for group_key, values in sorted(match_summary.items()):
        print(
            f"  {group_key}: "
            f"{values['last_claim_matches_actual_role']}/"
            f"{values['eligible_players']} "
            f"({values['actual_role_match_rate']})"
        )
        if "believed_character_match_rate" in values:
            print(
                "    believed-character match: "
                f"{values['last_claim_matches_believed_character']}/"
                f"{values['drunk_belief_comparable_players']} "
                f"({values['believed_character_match_rate']})"
            )


if __name__ == "__main__":
    main()