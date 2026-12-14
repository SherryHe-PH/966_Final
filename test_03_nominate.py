# run_nomination_loso.py
"""Leave-one-game-out evaluation of the nomination likelihood model.

For each fold:
- Fit on all but one game.
- Evaluate B1 (whether a player nominated that day).
- Evaluate B2 (the observed target-choice category).
- Save detailed results for the held-out game.

B2 uses answer-key roles for the nominee and current-block player as
oracle context. This is a conditional diagnostic, not an end-to-end
public-information-only inference evaluation.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any

from records import load_all_game_pairs
from likelihood import (
    NominationLikelihoodModel,
    collect_nomination_observations,
    extract_nomination_observations,
)
from roles import ROLES, get_role


ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "test" / "nomination_loso"
EPSILON = 1e-12


def rank_candidate_roles(score_map: dict[str, float]) -> tuple[list[str], dict[str, int]]:
    """Return tied top roles and each candidate role's rank."""
    best_score = max(score_map.values())
    top_roles = sorted(
        role for role, score in score_map.items()
        if math.isclose(score, best_score, rel_tol=0.0, abs_tol=EPSILON)
    )

    ranks = {}
    for role, score in score_map.items():
        ranks[role] = 1 + sum(
            other_score > score + EPSILON
            for other_score in score_map.values()
        )

    return top_roles, ranks


def top_alignments(candidate_roles: list[str]) -> list[str]:
    """Return the alignments represented among tied top roles."""
    return sorted({
        "evil" if get_role(role).is_evil else "good"
        for role in candidate_roles
    })


def actual_alignment(role_name: str) -> str:
    return "evil" if get_role(role_name).is_evil else "good"


def alignment_is_top(
    actual_role: str,
    candidate_roles: list[str],
) -> bool:
    return actual_alignment(actual_role) in top_alignments(candidate_roles)


def evaluate_fold(
    held_out_game_id: str,
    all_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
) -> dict[str, Any]:
    """Train on all other games and evaluate one held-out game."""
    training_pairs = {
        game_id: pair
        for game_id, pair in all_pairs.items()
        if game_id != held_out_game_id
    }

    test_public, test_answer_key = all_pairs[held_out_game_id]

    # Fit only on training games.
    training_opportunities, training_targets = (
        collect_nomination_observations(training_pairs)
    )
    model = NominationLikelihoodModel().fit(
        training_opportunities,
        training_targets,
    )

    # Extract held-out observations only for evaluation.
    test_opportunities, test_targets = extract_nomination_observations(
        test_public,
        test_answer_key,
    )

    # ---------------- B1: nominated at least once that day ----------------
    b1_results = []

    for observation in test_opportunities:
        actual_role = get_role(observation.actor_role).name

        scores = {
            candidate.name: model.log_probability_nominate(
                candidate.name,
                round_number=observation.round_number,
                nominated_today=bool(observation.nominated_today),
            )
            for candidate in ROLES
        }

        top_roles, ranks = rank_candidate_roles(scores)
        alignment = actual_alignment(actual_role)
        top_team_set = top_alignments(top_roles)

        b1_results.append({
            "round_number": observation.round_number,
            "actor": observation.actor,
            "nominated_today": bool(observation.nominated_today),
            "actual_role": actual_role,
            "actual_alignment": alignment,
            "predicted_top_roles": top_roles,
            "actual_role_rank": ranks[actual_role],
            "actual_role_is_top_candidate": actual_role in top_roles,
            "top_candidate_alignments": top_team_set,
            "actual_alignment_is_top_candidate": alignment in top_team_set,
            "candidate_log_likelihoods": dict(sorted(scores.items())),
        })

    # ---------------- B2: target choice, given nomination -----------------
    b2_results = []

    for observation in test_targets:
        actual_actor_role = get_role(observation.actor_role).name
        actual_target_role = get_role(observation.target_role).name

        # The current-block player's actual role is used only as oracle
        # context for this diagnostic. The value may be None.
        actual_block_role = (
            get_role(observation.block_role).name
            if observation.block_role is not None
            else None
        )

        scores = {
            candidate.name: model.log_probability_target_choice(
                candidate_actor_role=candidate.name,
                candidate_target_role=actual_target_role,
                choice_type=observation.choice_type,
                round_number=observation.round_number,
                candidate_block_role=actual_block_role,
            )
            for candidate in ROLES
        }

        top_roles, ranks = rank_candidate_roles(scores)
        alignment = actual_alignment(actual_actor_role)
        top_team_set = top_alignments(top_roles)

        b2_results.append({
            "event_id": observation.event_id,
            "round_number": observation.round_number,
            "actor": observation.actor,
            "target": observation.target,
            "choice_type": observation.choice_type,
            "actual_actor_role": actual_actor_role,
            "actual_target_role_oracle_context": actual_target_role,
            "actual_block_role_oracle_context": actual_block_role,
            "actual_alignment": alignment,
            "predicted_top_roles": top_roles,
            "actual_role_rank": ranks[actual_actor_role],
            "actual_role_is_top_candidate": actual_actor_role in top_roles,
            "top_candidate_alignments": top_team_set,
            "actual_alignment_is_top_candidate": alignment in top_team_set,
            "candidate_log_likelihoods": dict(sorted(scores.items())),
        })

    def metric(rows: list[dict[str, Any]], key: str) -> float | None:
        if not rows:
            return None
        return sum(bool(row[key]) for row in rows) / len(rows)

    def mean_rank(rows: list[dict[str, Any]], key: str) -> float | None:
        if not rows:
            return None
        return sum(row[key] for row in rows) / len(rows)

    def alignment_baseline(rows: list[dict[str, Any]]) -> float | None:
        """Accuracy of always predicting the held-out majority alignment."""
        if not rows:
            return None
        counts = {"good": 0, "evil": 0}
        for row in rows:
            counts[row["actual_alignment"]] += 1
        return max(counts.values()) / len(rows)

    metrics = {
        "b1_day_actor_count": len(b1_results),
        "b1_actual_role_top_accuracy": metric(
            b1_results,
            "actual_role_is_top_candidate",
        ),
        "b1_alignment_top_accuracy": metric(
            b1_results,
            "actual_alignment_is_top_candidate",
        ),
        "b1_majority_alignment_baseline": alignment_baseline(b1_results),
        "b1_mean_rank_of_actual_role": mean_rank(
            b1_results,
            "actual_role_rank",
        ),

        "b2_nomination_count": len(b2_results),
        "b2_actual_role_top_accuracy": metric(
            b2_results,
            "actual_role_is_top_candidate",
        ),
        "b2_alignment_top_accuracy": metric(
            b2_results,
            "actual_alignment_is_top_candidate",
        ),
        "b2_majority_alignment_baseline": alignment_baseline(b2_results),
        "b2_mean_rank_of_actual_role": mean_rank(
            b2_results,
            "actual_role_rank",
        ),
    }

    return {
        "held_out_game_id": held_out_game_id,
        "evaluation_type": (
            "B1 role-conditioned nomination likelihood; "
            "B2 oracle-conditioned target-choice diagnostic"
        ),
        "training_game_ids": sorted(training_pairs),
        "training_day_opportunity_count": len(training_opportunities),
        "training_nomination_target_count": len(training_targets),
        "test_public_event_count": len(test_public.get("events", [])),
        "metrics": metrics,
        "b1_day_actor_results": b1_results,
        "b2_target_choice_results": b2_results,
    }


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    all_pairs = load_all_game_pairs()

    if len(all_pairs) < 2:
        raise SystemExit(
            f"Need at least 2 public/answer-key pairs; found {len(all_pairs)}."
        )

    fold_results = []

    for held_out_game_id in sorted(all_pairs):
        result = evaluate_fold(held_out_game_id, all_pairs)
        fold_results.append(result)

        output_path = OUTPUT_DIR / f"{held_out_game_id}.json"
        output_path.write_text(
            json.dumps(result, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        metrics = result["metrics"]
        print(
            f"{held_out_game_id}: "
            f"B1 rows={metrics['b1_day_actor_count']}, "
            f"B1 alignment="
            f"{metrics['b1_alignment_top_accuracy']}, "
            f"B2 rows={metrics['b2_nomination_count']}, "
            f"B2 alignment="
            f"{metrics['b2_alignment_top_accuracy']}"
        )

    summary_path = OUTPUT_DIR / "summary.csv"
    columns = [
        "held_out_game_id",
        "training_day_opportunity_count",
        "training_nomination_target_count",
        "b1_day_actor_count",
        "b1_actual_role_top_accuracy",
        "b1_alignment_top_accuracy",
        "b1_majority_alignment_baseline",
        "b1_mean_rank_of_actual_role",
        "b2_nomination_count",
        "b2_actual_role_top_accuracy",
        "b2_alignment_top_accuracy",
        "b2_majority_alignment_baseline",
        "b2_mean_rank_of_actual_role",
    ]

    with summary_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for result in fold_results:
            writer.writerow({
                "held_out_game_id": result["held_out_game_id"],
                "training_day_opportunity_count":
                    result["training_day_opportunity_count"],
                "training_nomination_target_count":
                    result["training_nomination_target_count"],
                **result["metrics"],
            })

    print(f"\nFold results: {OUTPUT_DIR.resolve()}")
    print(f"Summary CSV:  {summary_path.resolve()}")


if __name__ == "__main__":
    main()