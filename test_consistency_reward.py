# ablate_consistency_reward.py
"""Leave-one-game-out ablation for information-consistency rewards.

For each held-out game:
- Train the claim model on the other games.
- Generate one legal candidate pool from the held-out PUBLIC transcript.
- Score that same pool with consistency rewards 0, 0.25, and 0.5.
- Use the held-out answer key only after ranking, to evaluate predictions.

Outputs:
    test/consistency_ablation/game_XX.json
    test/consistency_ablation/summary.csv

Scoring convention implemented here:
- +2 if Outsider count is exactly correct.
- +2 if the Minion-role multiset is exactly correct.
- +2 per correctly identified evil seat.
- +2 per correctly assigned actual role to an evil player.
- +3 additional points for correctly assigning the Demon role.
- +1 per correctly assigned actual role to a good player.

Candidate frequencies are not posterior probabilities.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from collections import Counter
from pathlib import Path
from typing import Any

from candidate_world import (
    generate_legal_initial_worlds,
    infer_public_role_constraints,
)
from likelihood import (
    ClaimSequenceLikelihoodModel,
    collect_sequence_claim_observations,
)
from records import load_all_game_pairs
from roles import get_role
from scenario import sample_hidden_state_variants, score_candidate_world


ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "test" / "consistency_ablation"

REWARD_VALUES = (0.0, 0.25, 0.5)
INCONSISTENCY_PENALTY = -2.0


def int_keyed_role_map(raw: dict[Any, Any]) -> dict[int, str]:
    """Canonicalize a seat-to-role mapping."""
    return {
        int(seat): get_role(role).name
        for seat, role in raw.items()
    }


def answer_key_roles(answer_key: dict[str, Any]) -> dict[int, str]:
    return {
        int(seat): get_role(info["actual_role"]).name
        for seat, info in answer_key["initial_roles"].items()
    }


def role_counts(role_map: dict[int, str]) -> Counter[str]:
    return Counter(
        get_role(role).character_type.value
        for role in role_map.values()
    )


def minion_role_multiset(role_map: dict[int, str]) -> Counter[str]:
    return Counter(
        get_role(role).name
        for role in role_map.values()
        if get_role(role).character_type.value == "Minion"
    )


def custom_score(
    predicted_roles: dict[int, str],
    actual_roles: dict[int, str],
) -> dict[str, Any]:
    """Calculate the specified game score for one predicted role assignment."""
    actual_counts = role_counts(actual_roles)
    predicted_counts = role_counts(predicted_roles)

    outsider_count_points = (
        2 if predicted_counts["Outsider"] == actual_counts["Outsider"] else 0
    )

    minion_types_correct = (
        minion_role_multiset(predicted_roles)
        == minion_role_multiset(actual_roles)
    )
    minion_type_points = 2 if minion_types_correct else 0

    evil_identification_points = 0
    evil_specific_role_points = 0
    demon_bonus_points = 0
    good_specific_role_points = 0

    for seat, actual_role_name in actual_roles.items():
        predicted_role_name = predicted_roles.get(seat)
        if predicted_role_name is None:
            continue

        actual_role = get_role(actual_role_name)
        predicted_role = get_role(predicted_role_name)

        if actual_role.is_evil and predicted_role.is_evil:
            evil_identification_points += 2

        if predicted_role_name == actual_role_name:
            if actual_role.is_evil:
                evil_specific_role_points += 2
                if actual_role_name == "Imp":
                    demon_bonus_points += 3
            else:
                good_specific_role_points += 1

    total = (
        outsider_count_points
        + minion_type_points
        + evil_identification_points
        + evil_specific_role_points
        + demon_bonus_points
        + good_specific_role_points
    )

    return {
        "total": total,
        "outsider_count_points": outsider_count_points,
        "minion_type_points": minion_type_points,
        "minion_types_exact_match": minion_types_correct,
        "evil_identification_points": evil_identification_points,
        "evil_specific_role_points": evil_specific_role_points,
        "demon_bonus_points": demon_bonus_points,
        "good_specific_role_points": good_specific_role_points,
    }


def information_counts(scored_candidate: Any) -> dict[str, int]:
    """Count report statuses, ignoring the appended summary record."""
    counts = {
        "consistent": 0,
        "inconsistent": 0,
        "unknown": 0,
    }

    for item in scored_candidate.information_results:
        status = item.get("status")
        if status in counts:
            counts[status] += 1

    return counts


def evaluate_candidate_set(
    scored_rows: list[dict[str, Any]],
    actual_roles: dict[int, str],
) -> dict[str, Any]:
    """Evaluate the top-scoring candidate for one reward setting."""
    if not scored_rows:
        raise ValueError("Candidate set is empty.")

    ranked = sorted(
        scored_rows,
        key=lambda row: row["total_score"],
        reverse=True,
    )
    top = ranked[0]
    predicted_roles = top["initial_roles"]

    seats = sorted(actual_roles)
    alignment_correct = {
        str(seat): (
            get_role(predicted_roles[seat]).is_evil
            == get_role(actual_roles[seat]).is_evil
        )
        for seat in seats
    }
    exact_role_correct = {
        str(seat): predicted_roles[seat] == actual_roles[seat]
        for seat in seats
    }

    score = custom_score(predicted_roles, actual_roles)

    true_counts = role_counts(actual_roles)
    predicted_counts = role_counts(predicted_roles)

    return {
        "candidate_count": len(ranked),
        "top_candidate_id": top["candidate_id"],
        "top_total_score": top["total_score"],
        "top_claim_log_likelihood": top["claim_log_likelihood"],
        "top_consistency_reward": top["consistency_reward"],
        "top_inconsistency_penalty": top["inconsistency_penalty"],
        "top_information_counts": top["information_counts"],
        "top_roles": {
            str(seat): role
            for seat, role in sorted(predicted_roles.items())
        },
        "true_role_map": {
            str(seat): role
            for seat, role in sorted(actual_roles.items())
        },
        "top_role_accuracy": sum(exact_role_correct.values()) / len(seats),
        "top_alignment_accuracy": (
            sum(alignment_correct.values()) / len(seats)
        ),
        "exact_role_correct_by_seat": exact_role_correct,
        "alignment_correct_by_seat": alignment_correct,
        "predicted_outsider_count": predicted_counts["Outsider"],
        "true_outsider_count": true_counts["Outsider"],
        "custom_score": score,
        "top_candidates": [
            {
                "candidate_id": row["candidate_id"],
                "total_score": row["total_score"],
                "claim_log_likelihood": row["claim_log_likelihood"],
                "consistency_reward": row["consistency_reward"],
                "inconsistency_penalty": row["inconsistency_penalty"],
                "information_counts": row["information_counts"],
                "custom_score": custom_score(
                    row["initial_roles"],
                    actual_roles,
                ),
                "initial_roles": {
                    str(seat): role
                    for seat, role in sorted(row["initial_roles"].items())
                },
            }
            for row in ranked[:10]
        ],
    }


def run_fold(
    held_out_id: str,
    all_pairs: dict[str, tuple[dict[str, Any], dict[str, Any]]],
    *,
    n_role_setups: int,
    hidden_variants_per_setup: int,
    seed: int,
) -> dict[str, Any]:
    training_pairs = {
        game_id: pair
        for game_id, pair in all_pairs.items()
        if game_id != held_out_id
    }
    test_public, test_answer_key = all_pairs[held_out_id]

    # Fit on the 19 training games only.
    training_claims = collect_sequence_claim_observations(training_pairs)
    claim_model = ClaimSequenceLikelihoodModel().fit(training_claims)

    # Generate one shared pool, then use that exact pool for every reward.
    constraints, _evidence = infer_public_role_constraints(test_public)
    base_candidates = generate_legal_initial_worlds(
        player_count=len(test_public["player_seats"]),
        n_worlds=n_role_setups,
        seed=seed,
        max_attempts=max(5000, n_role_setups * 200),
        role_constraints=constraints,
    )

    rng = random.Random(seed + 17)
    candidates = []

    for base_candidate in base_candidates:
        variants = sample_hidden_state_variants(
            base_candidate,
            test_public,
            variants=hidden_variants_per_setup,
            seed=rng.randrange(0, 2**32),
        )

        for variant_index, variant in enumerate(variants, start=1):
            variant.candidate_id = (
                f"{base_candidate.candidate_id}_hidden_{variant_index:02d}"
            )
            candidates.append(variant)

    actual_roles = answer_key_roles(test_answer_key)
    results_by_reward: dict[str, Any] = {}
    scored_rows_by_reward: dict[float, list[dict[str, Any]]] = {
        reward: [] for reward in REWARD_VALUES
    }

    # Score each candidate once per reward setting. The candidate pool and
    # sampled hidden states are identical across all settings.
    for candidate in candidates:
        for reward in REWARD_VALUES:
            scored = score_candidate_world(
                candidate,
                test_public,
                claim_model,
                inconsistency_penalty=INCONSISTENCY_PENALTY,
                consistency_reward_per_report=reward,
            )

            scored_rows_by_reward[reward].append({
                "candidate_id": candidate.candidate_id,
                "total_score": scored.total_score,
                "claim_log_likelihood": scored.claim_log_likelihood,
                "consistency_reward": scored.consistency_reward,
                "inconsistency_penalty": scored.information_penalty,
                "information_counts": information_counts(scored),
                "initial_roles": int_keyed_role_map(
                    candidate.initial_roles
                ),
                "drunk_beliefs": int_keyed_role_map(
                    candidate.drunk_beliefs
                ),
                "poison_targets_by_night": {
                    int(night): int(target)
                    for night, target
                    in candidate.poison_targets_by_night.items()
                },
                "fortune_teller_red_herring":
                    candidate.fortune_teller_red_herring,
            })

    for reward in REWARD_VALUES:
        results_by_reward[str(reward)] = evaluate_candidate_set(
            scored_rows_by_reward[reward],
            actual_roles,
        )

    return {
        "held_out_game_id": held_out_id,
        "training_game_ids": sorted(training_pairs),
        "training_claim_observation_count": len(training_claims),
        "role_setup_count": n_role_setups,
        "hidden_variants_per_setup": hidden_variants_per_setup,
        "candidate_pool_size": len(candidates),
        "inconsistency_penalty": INCONSISTENCY_PENALTY,
        "reward_ablation": results_by_reward,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--role-setups", type=int, default=300)
    parser.add_argument("--hidden-variants", type=int, default=2)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    all_pairs = load_all_game_pairs()

    fold_results = []

    for fold_index, held_out_id in enumerate(sorted(all_pairs)):
        result = run_fold(
            held_out_id,
            all_pairs,
            n_role_setups=args.role_setups,
            hidden_variants_per_setup=args.hidden_variants,
            seed=args.seed + fold_index * 1009,
        )
        fold_results.append(result)

        path = OUTPUT_DIR / f"{held_out_id}.json"
        path.write_text(
            json.dumps(result, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        print(f"\n{held_out_id}:")
        for reward in REWARD_VALUES:
            metrics = result["reward_ablation"][str(reward)]
            print(
                f"  reward={reward:.2f}: "
                f"alignment={metrics['top_alignment_accuracy']:.3f}, "
                f"role={metrics['top_role_accuracy']:.3f}, "
                f"custom={metrics['custom_score']['total']}, "
                f"consistent={metrics['top_information_counts']['consistent']}, "
                f"inconsistent={metrics['top_information_counts']['inconsistent']}"
            )

    summary_path = OUTPUT_DIR / "summary.csv"
    columns = [
        "held_out_game_id",
        "consistency_reward",
        "candidate_pool_size",
        "top_alignment_accuracy",
        "top_role_accuracy",
        "custom_score",
        "outsider_count_points",
        "minion_type_points",
        "evil_identification_points",
        "evil_specific_role_points",
        "demon_bonus_points",
        "good_specific_role_points",
        "top_consistent_count",
        "top_inconsistent_count",
        "top_unknown_count",
        "top_candidate_id",
    ]

    with summary_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for fold in fold_results:
            for reward in REWARD_VALUES:
                metrics = fold["reward_ablation"][str(reward)]
                score = metrics["custom_score"]
                checks = metrics["top_information_counts"]

                writer.writerow({
                    "held_out_game_id": fold["held_out_game_id"],
                    "consistency_reward": reward,
                    "candidate_pool_size": fold["candidate_pool_size"],
                    "top_alignment_accuracy":
                        metrics["top_alignment_accuracy"],
                    "top_role_accuracy": metrics["top_role_accuracy"],
                    "custom_score": score["total"],
                    "outsider_count_points":
                        score["outsider_count_points"],
                    "minion_type_points": score["minion_type_points"],
                    "evil_identification_points":
                        score["evil_identification_points"],
                    "evil_specific_role_points":
                        score["evil_specific_role_points"],
                    "demon_bonus_points": score["demon_bonus_points"],
                    "good_specific_role_points":
                        score["good_specific_role_points"],
                    "top_consistent_count": checks["consistent"],
                    "top_inconsistent_count": checks["inconsistent"],
                    "top_unknown_count": checks["unknown"],
                    "top_candidate_id": metrics["top_candidate_id"],
                })

    print(f"\nPer-fold results: {OUTPUT_DIR.resolve()}")
    print(f"Summary CSV:      {summary_path.resolve()}")
    print(
        "\nThe held-out answer keys are used only for evaluation, after "
        "candidate ranking. Candidate sample frequencies are not posterior "
        "probabilities."
    )


if __name__ == "__main__":
    main()