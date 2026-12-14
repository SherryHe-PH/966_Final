# evaluate_last_claim_ablation.py
"""Compare full claim-sequence scoring with last-claim scoring.

Per leave-one-game-out fold:
- Train both scoring methods on the other 19 games.
- Sample one shared pool of legal candidates from the held-out public log.
- Rank that same pool using:
    1. the existing full claim-sequence likelihood;
    2. a smoothed last-exact-claim likelihood.
- Use the held-out answer key only for evaluation.

The output scores are heuristic log-likelihood scores, not calibrated
posterior probabilities.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from candidate_world import (
    CandidateGrimoire,
    generate_legal_initial_worlds,
    infer_public_role_constraints,
)
from likelihood import (
    ClaimSequenceLikelihoodModel,
    _actual_role_at_event,
    collect_sequence_claim_observations,
)
from records import load_all_game_pairs
from roles import get_role
from scenario import score_candidate_world


ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "test" / "last_claim_ablation"

BETA_PRIOR_ALPHA = 2.0
BETA_PRIOR_BETA = 2.0
INCONSISTENCY_PENALTY = 0.0
CONSISTENCY_REWARD = 0.0


@dataclass(frozen=True)
class LastClaimObservation:
    """Training observation for one player's final direct exact-role claim."""

    game_id: str
    player: int
    actual_role: str
    claim_role: str
    group: str
    matched: bool


def canonical_exact_role(value: Any) -> str | None:
    """Return a canonical role name, or None for broad/non-role claims."""
    if not isinstance(value, str):
        return None
    try:
        return get_role(value).name
    except ValueError:
        return None


def direct_exact_claims_by_player(
    public_record: dict[str, Any],
) -> dict[int, list[dict[str, Any]]]:
    """Collect affirmative direct claims of exact Trouble Brewing roles."""
    claims: dict[int, list[dict[str, Any]]] = {}

    for event in public_record.get("events", []):
        if event.get("kind") != "claim":
            continue

        actor = event.get("actor")
        data = event.get("data", {})
        if not isinstance(actor, int) or not isinstance(data, dict):
            continue

        if data.get("claim_type", "claim") != "claim":
            continue

        claimed_role = canonical_exact_role(data.get("character"))
        if claimed_role is None:
            continue

        claims.setdefault(actor, []).append({
            **event,
            "_canonical_claimed_role": claimed_role,
        })

    for player in claims:
        claims[player].sort(
            key=lambda event: (
                int(event.get("round_number", 1)),
                0 if event.get("phase") == "day" else 1,
                int(event.get("event_id", -1)),
            )
        )

    return claims


def last_claim_observations(
    game_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
) -> list[LastClaimObservation]:
    """Build last-claim training rows using training answer keys only."""
    observations: list[LastClaimObservation] = []

    for game_id, (public_record, answer_key) in sorted(game_pairs.items()):
        claims_by_player = direct_exact_claims_by_player(public_record)

        for player, claims in claims_by_player.items():
            if not claims:
                continue

            last_event = claims[-1]
            actual_role = _actual_role_at_event(
                answer_key,
                player,
                int(last_event.get("round_number", 1)),
                last_event.get("phase", "day"),
            )
            claimed_role = last_event["_canonical_claimed_role"]

            if actual_role == "Drunk":
                group = "drunk"
                belief_info = answer_key.get("initial_roles", {}).get(player)
                if belief_info is None:
                    belief_info = answer_key.get("initial_roles", {}).get(
                        str(player)
                    )
                belief = (
                    belief_info.get("believed_character")
                    if isinstance(belief_info, dict)
                    else None
                )
                belief = canonical_exact_role(belief)
                if belief is None:
                    continue
                matched = claimed_role == belief

            elif get_role(actual_role).is_evil:
                group = "evil"
                matched = claimed_role == actual_role

            else:
                group = "good_non_drunk"
                matched = claimed_role == actual_role

            observations.append(
                LastClaimObservation(
                    game_id=game_id,
                    player=player,
                    actual_role=actual_role,
                    claim_role=claimed_role,
                    group=group,
                    matched=matched,
                )
            )

    return observations


class LastClaimLikelihoodModel:
    """Beta-smoothed likelihood of a last claim matching role/belief."""

    def __init__(
        self,
        *,
        prior_alpha: float = BETA_PRIOR_ALPHA,
        prior_beta: float = BETA_PRIOR_BETA,
    ) -> None:
        if prior_alpha <= 0 or prior_beta <= 0:
            raise ValueError("Beta prior parameters must be positive.")

        self.prior_alpha = prior_alpha
        self.prior_beta = prior_beta
        self.counts: dict[str, Counter] = {
            "good_non_drunk": Counter(),
            "evil": Counter(),
            "drunk": Counter(),
        }

    def fit(
        self,
        observations: list[LastClaimObservation],
    ) -> "LastClaimLikelihoodModel":
        self.counts = {
            "good_non_drunk": Counter(),
            "evil": Counter(),
            "drunk": Counter(),
        }

        for obs in observations:
            self.counts[obs.group]["matched" if obs.matched else "mismatched"] += 1

        return self

    def probability_match(self, group: str) -> float:
        counts = self.counts[group]
        matched = counts["matched"]
        mismatched = counts["mismatched"]

        return (
            matched + self.prior_alpha
        ) / (
            matched + mismatched + self.prior_alpha + self.prior_beta
        )

    def log_likelihood(
        self,
        *,
        group: str,
        matched: bool,
    ) -> float:
        p_match = self.probability_match(group)
        probability = p_match if matched else 1.0 - p_match
        return math.log(max(probability, 1e-12))


def candidate_last_claim_score(
    candidate: CandidateGrimoire,
    public_record: dict[str, Any],
    model: LastClaimLikelihoodModel,
) -> tuple[float, dict[int, dict[str, Any]]]:
    """Score every player's latest direct exact-role claim under a candidate."""
    claims_by_player = direct_exact_claims_by_player(public_record)
    total = 0.0
    details: dict[int, dict[str, Any]] = {}

    for player, claims in claims_by_player.items():
        if not claims:
            continue

        last_event = claims[-1]
        claimed_role = last_event["_canonical_claimed_role"]
        round_number = int(last_event.get("round_number", 1))
        phase = last_event.get("phase", "day")

        try:
            candidate_role = get_role(
                candidate.role_at(player, round_number, phase)
            ).name
        except (KeyError, ValueError):
            details[player] = {
                "status": "unknown_candidate_role",
                "claimed_role": claimed_role,
            }
            continue

        if candidate_role == "Drunk":
            belief = candidate.drunk_beliefs.get(player)
            if belief is None:
                belief = candidate.drunk_beliefs.get(str(player))
            belief = canonical_exact_role(belief)

            if belief is None:
                details[player] = {
                    "status": "unknown_drunk_belief",
                    "candidate_role": candidate_role,
                    "claimed_role": claimed_role,
                }
                continue

            group = "drunk"
            comparison_role = belief
        elif get_role(candidate_role).is_evil:
            group = "evil"
            comparison_role = candidate_role
        else:
            group = "good_non_drunk"
            comparison_role = candidate_role

        matched = claimed_role == comparison_role
        contribution = model.log_likelihood(
            group=group,
            matched=matched,
        )
        total += contribution

        details[player] = {
            "status": "scored",
            "candidate_role": candidate_role,
            "claim_role": claimed_role,
            "role_used_for_match": comparison_role,
            "group": group,
            "matched": matched,
            "log_likelihood": contribution,
            "event_id": last_event.get("event_id"),
        }

    return total, details


def actual_role_map(answer_key: dict[str, Any]) -> dict[int, str]:
    return {
        int(seat): get_role(info["actual_role"]).name
        for seat, info in answer_key["initial_roles"].items()
    }


def custom_score(
    predicted: dict[int, str],
    actual: dict[int, str],
) -> dict[str, Any]:
    """Calculate the project scoring rule for initial-role predictions."""
    actual_outsiders = sum(
        get_role(role).character_type.value == "Outsider"
        for role in actual.values()
    )
    predicted_outsiders = sum(
        get_role(role).character_type.value == "Outsider"
        for role in predicted.values()
    )
    outsider_points = 2 if predicted_outsiders == actual_outsiders else 0

    actual_minions = Counter(
        get_role(role).name
        for role in actual.values()
        if get_role(role).character_type.value == "Minion"
    )
    predicted_minions = Counter(
        get_role(role).name
        for role in predicted.values()
        if get_role(role).character_type.value == "Minion"
    )
    minion_points = 2 if predicted_minions == actual_minions else 0

    evil_identity_points = 0
    evil_role_points = 0
    demon_bonus = 0
    good_role_points = 0

    for seat, actual_role_name in actual.items():
        predicted_role_name = predicted[seat]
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

    return {
        "total": (
            outsider_points
            + minion_points
            + evil_identity_points
            + evil_role_points
            + demon_bonus
            + good_role_points
        ),
        "outsider_count_points": outsider_points,
        "minion_type_points": minion_points,
        "evil_identity_points": evil_identity_points,
        "evil_specific_role_points": evil_role_points,
        "demon_bonus_points": demon_bonus,
        "good_specific_role_points": good_role_points,
    }


def evaluate_fold(
    held_out_id: str,
    all_pairs: dict[str, tuple[dict[str, Any], dict[str, Any]]],
    *,
    n_candidates: int,
    seed: int,
) -> dict[str, Any]:
    training_pairs = {
        game_id: pair
        for game_id, pair in all_pairs.items()
        if game_id != held_out_id
    }
    test_public, test_answer_key = all_pairs[held_out_id]

    sequence_observations = collect_sequence_claim_observations(training_pairs)
    sequence_model = ClaimSequenceLikelihoodModel().fit(sequence_observations)

    last_claim_model = LastClaimLikelihoodModel().fit(
        last_claim_observations(training_pairs)
    )

    constraints, _evidence = infer_public_role_constraints(test_public)
    candidates = generate_legal_initial_worlds(
        player_count=len(test_public["player_seats"]),
        n_worlds=n_candidates,
        seed=seed,
        max_attempts=max(5000, n_candidates * 200),
        role_constraints=constraints,
    )

    actual = actual_role_map(test_answer_key)
    ranked_baseline = []
    ranked_last_claim = []

    for candidate in candidates:
        # Original sequence-claim baseline; consistency is zeroed here so
        # this experiment isolates the claim-scoring comparison.
        baseline = score_candidate_world(
            candidate,
            test_public,
            sequence_model,
            inconsistency_penalty=0.0,
            consistency_reward_per_report=0.0,
        )

        last_score, last_details = candidate_last_claim_score(
            candidate,
            test_public,
            last_claim_model,
        )

        ranked_baseline.append((baseline.total_score, candidate))
        ranked_last_claim.append((last_score, candidate, last_details))

    ranked_baseline.sort(key=lambda item: item[0], reverse=True)
    ranked_last_claim.sort(key=lambda item: item[0], reverse=True)

    def summarize_top(candidate: CandidateGrimoire, score: float) -> dict[str, Any]:
        predicted = {
            int(seat): get_role(role).name
            for seat, role in candidate.initial_roles.items()
        }
        seats = sorted(actual)

        alignment_accuracy = sum(
            get_role(predicted[seat]).is_evil
            == get_role(actual[seat]).is_evil
            for seat in seats
        ) / len(seats)

        role_accuracy = sum(
            predicted[seat] == actual[seat]
            for seat in seats
        ) / len(seats)

        return {
            "candidate_id": candidate.candidate_id,
            "score": score,
            "alignment_accuracy": alignment_accuracy,
            "exact_role_accuracy": role_accuracy,
            "custom_score": custom_score(predicted, actual),
            "roles": {str(seat): role for seat, role in sorted(predicted.items())},
        }

    baseline_score, baseline_candidate = ranked_baseline[0]
    baseline_top = summarize_top(baseline_candidate, baseline_score)
    last_score, last_candidate, last_details = ranked_last_claim[0]
    last_top = summarize_top(last_candidate, last_score)

    return {
        "held_out_game_id": held_out_id,
        "training_game_ids": sorted(training_pairs),
        "training_claim_observation_count": len(sequence_observations),
        "training_last_claim_group_rates": {
            group: last_claim_model.probability_match(group)
            for group in ("good_non_drunk", "evil", "drunk")
        },
        "candidate_count": len(candidates),
        "comparison": {
            "full_claim_sequence": baseline_top,
            "last_claim_likelihood": last_top,
        },
        "last_claim_top_player_details": {
            str(seat): details
            for seat, details in last_details.items()
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidates", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    games = load_all_game_pairs()
    folds = []

    for index, held_out_id in enumerate(sorted(games)):
        result = evaluate_fold(
            held_out_id,
            games,
            n_candidates=args.candidates,
            seed=args.seed + index * 1009,
        )
        folds.append(result)

        path = OUTPUT_DIR / f"{held_out_id}.json"
        path.write_text(
            json.dumps(result, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        baseline = result["comparison"]["full_claim_sequence"]
        last = result["comparison"]["last_claim_likelihood"]

        print(
            f"{held_out_id}: "
            f"alignment baseline={baseline['alignment_accuracy']:.3f}, "
            f"last-claim={last['alignment_accuracy']:.3f}; "
            f"custom baseline={baseline['custom_score']['total']}, "
            f"last-claim={last['custom_score']['total']}"
        )

    summary_path = OUTPUT_DIR / "summary.csv"
    columns = [
        "held_out_game_id",
        "candidate_count",
        "baseline_alignment_accuracy",
        "last_claim_alignment_accuracy",
        "baseline_exact_role_accuracy",
        "last_claim_exact_role_accuracy",
        "baseline_custom_score",
        "last_claim_custom_score",
        "baseline_top_candidate",
        "last_claim_top_candidate",
    ]

    with summary_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for fold in folds:
            baseline = fold["comparison"]["full_claim_sequence"]
            last = fold["comparison"]["last_claim_likelihood"]

            writer.writerow({
                "held_out_game_id": fold["held_out_game_id"],
                "candidate_count": fold["candidate_count"],
                "baseline_alignment_accuracy":
                    baseline["alignment_accuracy"],
                "last_claim_alignment_accuracy":
                    last["alignment_accuracy"],
                "baseline_exact_role_accuracy":
                    baseline["exact_role_accuracy"],
                "last_claim_exact_role_accuracy":
                    last["exact_role_accuracy"],
                "baseline_custom_score":
                    baseline["custom_score"]["total"],
                "last_claim_custom_score":
                    last["custom_score"]["total"],
                "baseline_top_candidate": baseline["candidate_id"],
                "last_claim_top_candidate": last["candidate_id"],
            })

    print(f"\nFold results: {OUTPUT_DIR.resolve()}")
    print(f"Summary CSV:  {summary_path.resolve()}")
    print(
        "\nThe held-out answer key is used only for final evaluation. "
        "Scores are rankings, not posterior probabilities."
    )


if __name__ == "__main__":
    main()