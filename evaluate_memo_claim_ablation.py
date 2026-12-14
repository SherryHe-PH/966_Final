# evaluate_memo_claim_ablation.py
"""Compare the existing candidate score with memo claim-likelihood additions.

For every held-out game:
- Train the existing claim model on the other 19 games.
- Generate one candidate pool from the held-out PUBLIC transcript.
- Rank that same pool using:
    1. existing baseline score
    2. baseline + weighted memo claim-behavior likelihood
- Use the held-out answer key only after ranking for evaluation.

This is an experiment, not a calibrated posterior.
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
from memo_application import score_candidate_claim_behavior
from records import load_all_game_pairs
from roles import get_role
from scenario import (
    sample_hidden_state_variants,
    score_candidate_world,
)


ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "test" / "memo_claim_ablation"

# Test zero plus small weights. Memo score and ordinary claim score use
# overlapping claim evidence, so interpret nonzero weights as an ablation.
MEMO_WEIGHTS = (0.0, 0.1, 0.25, 0.5)
BETA = 1.5
INCONSISTENCY_PENALTY = -2.0
CONSISTENCY_REWARD = 0.5


def _canonical_roles(raw: dict[Any, Any]) -> dict[int, str]:
    return {
        int(seat): get_role(role).name
        for seat, role in raw.items()
    }


def _true_roles(answer_key: dict[str, Any]) -> dict[int, str]:
    return {
        int(seat): get_role(info["actual_role"]).name
        for seat, info in answer_key["initial_roles"].items()
    }


def _role_category_counts(roles: dict[int, str]) -> Counter[str]:
    return Counter(
        get_role(role).character_type.value
        for role in roles.values()
    )


def _minion_multiset(roles: dict[int, str]) -> Counter[str]:
    return Counter(
        get_role(role).name
        for role in roles.values()
        if get_role(role).character_type.value == "Minion"
    )


def _custom_score(
    predicted: dict[int, str],
    actual: dict[int, str],
) -> dict[str, Any]:
    """Project scoring rule used in earlier evaluation scripts."""
    predicted_counts = _role_category_counts(predicted)
    actual_counts = _role_category_counts(actual)

    outsider_points = int(
        predicted_counts["Outsider"] == actual_counts["Outsider"]
    ) * 2

    minion_types_match = _minion_multiset(predicted) == _minion_multiset(actual)
    minion_points = 2 if minion_types_match else 0

    evil_identity_points = 0
    evil_role_points = 0
    demon_bonus = 0
    good_role_points = 0

    for seat, actual_role_name in actual.items():
        predicted_role_name = predicted.get(seat)
        if predicted_role_name is None:
            continue

        actual_role = get_role(actual_role_name)
        predicted_role = get_role(predicted_role_name)

        if actual_role.is_evil and predicted_role.is_evil:
            evil_identity_points += 2

        if predicted_role_name == actual_role_name:
            if actual_role.is_evil:
                evil_role_points += 2
                if actual_role_name == "Imp":
                    demon_bonus += 3
            else:
                good_role_points += 1

    total = (
        outsider_points
        + minion_points
        + evil_identity_points
        + evil_role_points
        + demon_bonus
        + good_role_points
    )

    return {
        "total": total,
        "outsider_count_points": outsider_points,
        "minion_type_points": minion_points,
        "evil_identity_points": evil_identity_points,
        "evil_specific_role_points": evil_role_points,
        "demon_bonus_points": demon_bonus,
        "good_specific_role_points": good_role_points,
    }


def _alignment_accuracy(
    predicted: dict[int, str],
    actual: dict[int, str],
) -> float:
    seats = sorted(actual)
    if not seats:
        return 0.0

    correct = sum(
        get_role(predicted[seat]).is_evil == get_role(actual[seat]).is_evil
        for seat in seats
    )
    return correct / len(seats)


def _exact_role_accuracy(
    predicted: dict[int, str],
    actual: dict[int, str],
) -> float:
    seats = sorted(actual)
    if not seats:
        return 0.0
    return sum(predicted.get(seat) == actual[seat] for seat in seats) / len(seats)


def _sample_candidates(
    public_record: dict[str, Any],
    *,
    role_setups: int,
    hidden_variants: int,
    seed: int,
) -> list[Any]:
    constraints, _evidence = infer_public_role_constraints(public_record)

    base_candidates = generate_legal_initial_worlds(
        player_count=len(public_record["player_seats"]),
        n_worlds=role_setups,
        seed=seed,
        max_attempts=max(5000, role_setups * 200),
        role_constraints=constraints,
    )

    rng = random.Random(seed + 31)
    candidates = []

    for base in base_candidates:
        variants = sample_hidden_state_variants(
            base,
            public_record,
            variants=hidden_variants,
            seed=rng.randrange(0, 2**32),
        )
        candidates.extend(variants)

    return candidates


def evaluate_fold(
    held_out_id: str,
    all_pairs: dict[str, tuple[dict[str, Any], dict[str, Any]]],
    *,
    role_setups: int,
    hidden_variants: int,
    seed: int,
) -> dict[str, Any]:
    training_pairs = {
        game_id: pair
        for game_id, pair in all_pairs.items()
        if game_id != held_out_id
    }
    test_public, test_answer_key = all_pairs[held_out_id]

    # Fit the ordinary claim model on training games only.
    training_observations = collect_sequence_claim_observations(training_pairs)
    claim_model = ClaimSequenceLikelihoodModel().fit(training_observations)

    # Generate exactly one candidate pool, shared across all memo weights.
    candidates = _sample_candidates(
        test_public,
        role_setups=role_setups,
        hidden_variants=hidden_variants,
        seed=seed,
    )

    actual_roles = _true_roles(test_answer_key)
    rows_by_weight = {weight: [] for weight in MEMO_WEIGHTS}

    for candidate in candidates:
        baseline = score_candidate_world(
            candidate,
            test_public,
            claim_model,
            inconsistency_penalty=INCONSISTENCY_PENALTY,
            consistency_reward_per_report=CONSISTENCY_REWARD,
        )

        memo_result = score_candidate_claim_behavior(
            candidate,
            test_public,
            beta=BETA,
        )
        memo_log_likelihood = memo_result["total_log_likelihood_score"]

        predicted_roles = _canonical_roles(candidate.initial_roles)

        for weight in MEMO_WEIGHTS:
            combined_score = (
                baseline.total_score
                + weight * memo_log_likelihood
            )

            rows_by_weight[weight].append({
                "candidate_id": candidate.candidate_id,
                "score": combined_score,
                "baseline_score": baseline.total_score,
                "claim_log_likelihood": baseline.claim_log_likelihood,
                "consistency_reward": baseline.consistency_reward,
                "inconsistency_penalty": baseline.information_penalty,
                "memo_log_likelihood": memo_log_likelihood,
                "roles": predicted_roles,
            })

    weight_results = {}

    for weight, rows in rows_by_weight.items():
        ranked = sorted(rows, key=lambda row: row["score"], reverse=True)
        top = ranked[0]
        predicted_roles = top["roles"]

        weight_results[str(weight)] = {
            "top_candidate_id": top["candidate_id"],
            "top_score": top["score"],
            "top_baseline_score": top["baseline_score"],
            "top_claim_log_likelihood": top["claim_log_likelihood"],
            "top_consistency_reward": top["consistency_reward"],
            "top_inconsistency_penalty": top["inconsistency_penalty"],
            "top_memo_log_likelihood": top["memo_log_likelihood"],
            "top_alignment_accuracy": _alignment_accuracy(
                predicted_roles,
                actual_roles,
            ),
            "top_exact_role_accuracy": _exact_role_accuracy(
                predicted_roles,
                actual_roles,
            ),
            "top_custom_score": _custom_score(
                predicted_roles,
                actual_roles,
            ),
            "top_roles": {
                str(seat): role
                for seat, role in sorted(predicted_roles.items())
            },
            "top_ten": [
                {
                    "candidate_id": row["candidate_id"],
                    "score": row["score"],
                    "baseline_score": row["baseline_score"],
                    "memo_log_likelihood": row["memo_log_likelihood"],
                    "roles": {
                        str(seat): role
                        for seat, role in sorted(row["roles"].items())
                    },
                }
                for row in ranked[:10]
            ],
        }

    return {
        "held_out_game_id": held_out_id,
        "training_game_ids": sorted(training_pairs),
        "training_claim_observation_count": len(training_observations),
        "candidate_pool_size": len(candidates),
        "memo_beta": BETA,
        "memo_weights": list(MEMO_WEIGHTS),
        "evaluation_type": (
            "Held-out answer key used only after ranking for metrics."
        ),
        "reward_ablation": weight_results,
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
        result = evaluate_fold(
            held_out_id,
            all_pairs,
            role_setups=args.role_setups,
            hidden_variants=args.hidden_variants,
            seed=args.seed + fold_index * 1009,
        )
        fold_results.append(result)

        output_path = OUTPUT_DIR / f"{held_out_id}.json"
        output_path.write_text(
            json.dumps(result, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        print(f"\n{held_out_id}:")
        for weight in MEMO_WEIGHTS:
            metrics = result["reward_ablation"][str(weight)]
            custom = metrics["top_custom_score"]
            print(
                f"  memo_weight={weight:.2f}: "
                f"alignment={metrics['top_alignment_accuracy']:.3f}, "
                f"exact_role={metrics['top_exact_role_accuracy']:.3f}, "
                f"custom={custom['total']}, "
                f"top={metrics['top_candidate_id']}"
            )

    summary_path = OUTPUT_DIR / "summary.csv"
    columns = [
        "held_out_game_id",
        "memo_weight",
        "candidate_pool_size",
        "top_candidate_id",
        "top_alignment_accuracy",
        "top_exact_role_accuracy",
        "custom_score",
        "outsider_count_points",
        "minion_type_points",
        "evil_identity_points",
        "evil_specific_role_points",
        "demon_bonus_points",
        "good_specific_role_points",
        "top_baseline_score",
        "top_memo_log_likelihood",
    ]

    with summary_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for fold in fold_results:
            for weight in MEMO_WEIGHTS:
                metrics = fold["reward_ablation"][str(weight)]
                custom = metrics["top_custom_score"]

                writer.writerow({
                    "held_out_game_id": fold["held_out_game_id"],
                    "memo_weight": weight,
                    "candidate_pool_size": fold["candidate_pool_size"],
                    "top_candidate_id": metrics["top_candidate_id"],
                    "top_alignment_accuracy":
                        metrics["top_alignment_accuracy"],
                    "top_exact_role_accuracy":
                        metrics["top_exact_role_accuracy"],
                    "custom_score": custom["total"],
                    "outsider_count_points":
                        custom["outsider_count_points"],
                    "minion_type_points":
                        custom["minion_type_points"],
                    "evil_identity_points":
                        custom["evil_identity_points"],
                    "evil_specific_role_points":
                        custom["evil_specific_role_points"],
                    "demon_bonus_points": custom["demon_bonus_points"],
                    "good_specific_role_points":
                        custom["good_specific_role_points"],
                    "top_baseline_score":
                        metrics["top_baseline_score"],
                    "top_memo_log_likelihood":
                        metrics["top_memo_log_likelihood"],
                })

    print(f"\nPer-fold results: {OUTPUT_DIR.resolve()}")
    print(f"Summary CSV:      {summary_path.resolve()}")
    print(
        "\nInterpret memo weights as an ablation, not posterior calibration. "
        "The memo behavior model uses the same claim evidence as the claim "
        "model, so the combined score can double-count claim information."
    )


if __name__ == "__main__":
    main()