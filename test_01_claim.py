# run_claim_loso.py
"""Leave-one-game-out evaluation for the claim-sequence model.

Writes:
    test/claim_loso/game_01.json
    ...
    test/claim_loso/summary.csv

Answer keys are used to fit on the 19 training games and to score the
held-out game. The held-out answer key is never passed to model.fit().
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any

from records import load_all_game_pairs
from likelihood import (
    ClaimSequenceLikelihoodModel,
    collect_sequence_claim_observations,
)
from roles import ROLES, get_role


ROOT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT_DIR / "test" / "claim_loso"
EPSILON = 1e-12


def time_key(round_number: int, phase: str) -> tuple[int, int]:
    """Order day before night within a numbered round."""
    return round_number, 0 if phase == "day" else 1


def actual_role_at_event(
    answer_key: dict[str, Any],
    player: int,
    event: dict[str, Any],
) -> str:
    """Look up a player's answer-key role at the time of an event."""
    initial_roles = answer_key.get("initial_roles", {})

    role_info = initial_roles.get(player)
    if role_info is None:
        role_info = initial_roles.get(str(player))

    if not isinstance(role_info, dict) or not role_info.get("actual_role"):
        raise ValueError(
            f"{answer_key.get('game_id')}: no initial role for player "
            f"{player}."
        )

    role_name = role_info["actual_role"]
    event_time = time_key(
        int(event.get("round_number", 1)),
        event.get("phase", "day"),
    )

    changes = sorted(
        (
            change for change in answer_key.get("role_changes", [])
            if int(change["player"]) == player
        ),
        key=lambda change: time_key(
            int(change["round_number"]),
            change["phase"],
        ),
    )

    for change in changes:
        change_time = time_key(
            int(change["round_number"]),
            change["phase"],
        )
        if change_time <= event_time:
            role_name = change["to_role"]

    return get_role(role_name).name


def collect_direct_claims_by_player(
    public_record: dict[str, Any],
) -> dict[int, list[dict[str, Any]]]:
    """Group direct public claim events by actor."""
    result: dict[int, list[dict[str, Any]]] = {}

    for event in sorted(
        public_record.get("events", []),
        key=lambda item: item.get("event_id", -1),
    ):
        if event.get("kind") != "claim":
            continue

        actor = event.get("actor")
        if not isinstance(actor, int):
            continue

        result.setdefault(actor, []).append(event)

    return result


def evaluate_fold(
    held_out_game_id: str,
    all_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
) -> dict[str, Any]:
    """Train on all games except one, then evaluate that held-out game."""
    training_pairs = {
        game_id: pair
        for game_id, pair in all_pairs.items()
        if game_id != held_out_game_id
    }
    test_public, test_answer_key = all_pairs[held_out_game_id]

    # Fit using training games only.
    training_observations = collect_sequence_claim_observations(training_pairs)
    model = ClaimSequenceLikelihoodModel().fit(training_observations)

    claims_by_player = collect_direct_claims_by_player(test_public)

    player_results = []
    excluded_role_change_players = []

    for player, player_claims in sorted(claims_by_player.items()):
        # Resolve the true role at every claim event. The current model scores
        # the whole sequence under one candidate role, so exclude sequences
        # that cross an actual role change from exact-role metrics.
        actual_roles_during_claims = [
            actual_role_at_event(test_answer_key, player, event)
            for event in player_claims
        ]

        if len(set(actual_roles_during_claims)) != 1:
            excluded_role_change_players.append({
                "player": player,
                "reason": "Role changed during this player's claim sequence.",
                "roles_at_claims": actual_roles_during_claims,
                "claim_event_ids": [
                    event.get("event_id") for event in player_claims
                ],
            })
            continue

        actual_role = actual_roles_during_claims[-1]
        score_map = model.candidate_log_likelihoods(player_claims)

        max_score = max(score_map.values())
        top_roles = sorted(
            role for role, score in score_map.items()
            if math.isclose(score, max_score, rel_tol=0.0, abs_tol=EPSILON)
        )

        actual_score = score_map[actual_role]
        actual_rank = 1 + sum(
            score > actual_score + EPSILON
            for score in score_map.values()
        )

        actual_is_top = any(
            math.isclose(
                score_map[actual_role],
                score_map[role],
                rel_tol=0.0,
                abs_tol=EPSILON,
            )
            for role in top_roles
        )

        actual_is_evil = get_role(actual_role).is_evil
        top_alignments = sorted({
            "evil" if get_role(role).is_evil else "good"
            for role in top_roles
        })

        player_results.append({
            "player": player,
            "claim_event_ids": [
                event.get("event_id") for event in player_claims
            ],
            "claims": [
                {
                    "event_id": event.get("event_id"),
                    "round_number": event.get("round_number"),
                    "data": event.get("data", {}),
                }
                for event in player_claims
            ],
            "actual_role_at_last_claim": actual_role,
            "actual_alignment": "evil" if actual_is_evil else "good",
            "predicted_top_roles": top_roles,
            "actual_role_rank": actual_rank,
            "actual_role_is_top_candidate": actual_is_top,
            "candidate_log_likelihoods": dict(
                sorted(score_map.items(), key=lambda item: item[0])
            ),
            "top_candidate_alignments": top_alignments,
            "actual_alignment_is_among_top_alignments": (
                ("evil" if actual_is_evil else "good") in top_alignments
            ),
        })

    evaluated_count = len(player_results)

    exact_top_accuracy = (
        sum(row["actual_role_is_top_candidate"] for row in player_results)
        / evaluated_count
        if evaluated_count else None
    )
    alignment_top_accuracy = (
        sum(
            row["actual_alignment_is_among_top_alignments"]
            for row in player_results
        ) / evaluated_count
        if evaluated_count else None
    )
    mean_actual_rank = (
        sum(row["actual_role_rank"] for row in player_results)
        / evaluated_count
        if evaluated_count else None
    )

    return {
        "held_out_game_id": held_out_game_id,
        "training_game_ids": sorted(training_pairs),
        "training_claim_observation_count": len(training_observations),
        "held_out_player_count": len(test_public.get("player_seats", [])),
        "players_with_direct_claims": len(claims_by_player),
        "players_evaluated": evaluated_count,
        "players_excluded_due_to_role_change": excluded_role_change_players,
        "metrics": {
            # Ties count as correct if the actual role is among top-scoring roles.
            "exact_role_top_candidate_accuracy": exact_top_accuracy,
            "alignment_among_top_candidate_alignments": alignment_top_accuracy,
            "mean_rank_of_actual_role": mean_actual_rank,
        },
        "player_results": player_results,
    }


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    all_pairs = load_all_game_pairs()

    if len(all_pairs) < 2:
        raise SystemExit(
            f"Need at least 2 paired games; found {len(all_pairs)}."
        )

    folds = []
    for game_id in sorted(all_pairs):
        result = evaluate_fold(game_id, all_pairs)
        folds.append(result)

        output_path = OUTPUT_DIR / f"{game_id}.json"
        output_path.write_text(
            json.dumps(result, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        print(
            f"{game_id}: "
            f"evaluated={result['players_evaluated']}, "
            f"excluded_role_changes="
            f"{len(result['players_excluded_due_to_role_change'])}, "
            f"exact_top_accuracy="
            f"{result['metrics']['exact_role_top_candidate_accuracy']}"
        )

    summary_path = OUTPUT_DIR / "summary.csv"
    fieldnames = [
        "held_out_game_id",
        "training_claim_observation_count",
        "held_out_player_count",
        "players_with_direct_claims",
        "players_evaluated",
        "players_excluded_due_to_role_change",
        "exact_role_top_candidate_accuracy",
        "alignment_among_top_candidate_alignments",
        "mean_rank_of_actual_role",
    ]

    with summary_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()

        for fold in folds:
            metrics = fold["metrics"]
            writer.writerow({
                "held_out_game_id": fold["held_out_game_id"],
                "training_claim_observation_count":
                    fold["training_claim_observation_count"],
                "held_out_player_count": fold["held_out_player_count"],
                "players_with_direct_claims":
                    fold["players_with_direct_claims"],
                "players_evaluated": fold["players_evaluated"],
                "players_excluded_due_to_role_change":
                    len(fold["players_excluded_due_to_role_change"]),
                "exact_role_top_candidate_accuracy":
                    metrics["exact_role_top_candidate_accuracy"],
                "alignment_among_top_candidate_alignments":
                    metrics["alignment_among_top_candidate_alignments"],
                "mean_rank_of_actual_role":
                    metrics["mean_rank_of_actual_role"],
            })

    print(f"\nWrote fold results to: {OUTPUT_DIR.resolve()}")
    print(f"Summary: {summary_path.resolve()}")


if __name__ == "__main__":
    main()