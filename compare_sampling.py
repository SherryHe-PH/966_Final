# compare_sampling_loso.py
"""Compare uniform and soft claim-guided candidate sampling.

For each held-out game:
- Fit the claim model on the other games.
- Generate legal candidates using both samplers.
- Rank both sets with the same candidate-world scorer.
- Use the held-out answer key only to evaluate coverage and accuracy.

Candidate frequencies are not posterior probabilities. The guided sampler
deliberately changes proposal frequencies using claim-model scores.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
from pathlib import Path
from typing import Any

from candidate_world import (
    CandidateGrimoire,
    generate_legal_initial_worlds,
    infer_public_role_constraints,
)
from likelihood import (
    ClaimSequenceLikelihoodModel,
    collect_sequence_claim_observations,
)
from roles import get_role
from records import load_all_game_pairs
from scenario import score_candidate_world
from setup import generate_setup


ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "test" / "sampling_comparison"


def _canonical_role_map(mapping: dict[Any, Any]) -> dict[int, str]:
    return {
        int(seat): get_role(role).name
        for seat, role in mapping.items()
    }


def _answer_key_roles(answer_key: dict[str, Any]) -> dict[int, str]:
    result = {}
    for seat, info in answer_key.get("initial_roles", {}).items():
        if isinstance(info, dict) and isinstance(info.get("actual_role"), str):
            result[int(seat)] = get_role(info["actual_role"]).name
    return result


def _answer_key_drunk_beliefs(
    answer_key: dict[str, Any],
) -> dict[int, str]:
    beliefs = {}
    for seat, info in answer_key.get("initial_roles", {}).items():
        if (
            isinstance(info, dict)
            and info.get("actual_role") == "Drunk"
            and isinstance(info.get("believed_character"), str)
        ):
            beliefs[int(seat)] = get_role(
                info["believed_character"]
            ).name
    return beliefs


def _claims_by_player(
    public_record: dict[str, Any],
) -> dict[int, list[dict[str, Any]]]:
    claims = {
        int(seat): []
        for seat in public_record.get("player_seats", [])
    }

    for event in sorted(
        public_record.get("events", []),
        key=lambda item: item.get("event_id", -1),
    ):
        if event.get("kind") != "claim":
            continue

        actor = event.get("actor")
        if isinstance(actor, int) and actor in claims:
            claims[actor].append(event)

    return claims


def _role_utility(
    role_entry: dict[str, Any],
    claim_events: list[dict[str, Any]],
    model: ClaimSequenceLikelihoodModel,
) -> float:
    """Claim-history proposal score for assigning one role entry to a seat.

    For a Drunk candidate, use its believed Townsfolk character as a soft
    proposal proxy. This is only for proposing candidates; the final
    scenario score still uses the existing candidate scorer.
    """
    if not claim_events:
        return 0.0

    actual_role = get_role(role_entry["actual_role"]).name

    if actual_role == "Drunk":
        believed = role_entry.get("believed_character")
        if isinstance(believed, str):
            try:
                proposal_role = get_role(believed).name
            except ValueError:
                proposal_role = "Drunk"
        else:
            proposal_role = "Drunk"
    else:
        proposal_role = actual_role

    return model.score_claim_events(proposal_role, claim_events)


def _weighted_order(
    options: list[int],
    entries: list[dict[str, Any]],
    seat: int,
    utilities: dict[int, dict[str, float]],
    rng: random.Random,
    *,
    temperature: float,
    uniform_mix: float,
) -> list[int]:
    """Randomized weighted order, with a uniform exploration component."""
    remaining = list(options)
    ordered: list[int] = []

    while remaining:
        scores = [
            utilities[seat].get(
                get_role(entries[index]["actual_role"]).name,
                0.0,
            )
            for index in remaining
        ]
        best = max(scores)

        weights = []
        for score in scores:
            exponent = max(-700.0, (score - best) / temperature)
            likelihood_weight = math.exp(exponent)
            weight = (
                uniform_mix
                + (1.0 - uniform_mix) * likelihood_weight
            )
            weights.append(weight)

        chosen = rng.choices(remaining, weights=weights, k=1)[0]
        ordered.append(chosen)
        remaining.remove(chosen)

    return ordered


def _weighted_legal_assignment(
    seats: list[int],
    entries: list[dict[str, Any]],
    role_constraints: dict[int, set[str]],
    utilities: dict[int, dict[str, float]],
    rng: random.Random,
    *,
    temperature: float,
    uniform_mix: float,
) -> dict[int, dict[str, Any]] | None:
    """Assign a sampled legal role inventory to seats, respecting constraints."""
    assignment: dict[int, dict[str, Any]] = {}
    unassigned = set(seats)
    remaining_entry_indices = set(range(len(entries)))

    def allowed_for(seat: int, entry_index: int) -> bool:
        allowed = role_constraints.get(seat)
        role_name = get_role(entries[entry_index]["actual_role"]).name
        return allowed is None or role_name in allowed

    def recurse() -> bool:
        if not unassigned:
            return True

        # Choose the currently most constrained seat (MRV).
        seat_options = {
            seat: [
                index
                for index in remaining_entry_indices
                if allowed_for(seat, index)
            ]
            for seat in unassigned
        }

        fewest = min(len(options) for options in seat_options.values())
        if fewest == 0:
            return False

        tied_seats = sorted(
            seat
            for seat, options in seat_options.items()
            if len(options) == fewest
        )
        seat = rng.choice(tied_seats)

        options = _weighted_order(
            seat_options[seat],
            entries,
            seat,
            utilities,
            rng,
            temperature=temperature,
            uniform_mix=uniform_mix,
        )

        for entry_index in options:
            entry = entries[entry_index]
            assignment[seat] = entry
            unassigned.remove(seat)
            remaining_entry_indices.remove(entry_index)

            # Cheap forward check: every remaining seat must still have at
            # least one compatible remaining role entry.
            feasible = all(
                any(
                    allowed_for(other_seat, index)
                    for index in remaining_entry_indices
                )
                for other_seat in unassigned
            )

            if feasible and recurse():
                return True

            unassigned.add(seat)
            remaining_entry_indices.add(entry_index)
            assignment.pop(seat, None)

        return False

    if recurse():
        return assignment
    return None


def generate_soft_guided_worlds(
    public_record: dict[str, Any],
    claim_model: ClaimSequenceLikelihoodModel,
    *,
    n_worlds: int,
    seed: int,
    temperature: float = 3.0,
    uniform_mix: float = 0.15,
    max_attempts: int | None = None,
) -> list[CandidateGrimoire]:
    """Sample legal worlds, softly favoring roles that fit claim histories."""
    if temperature <= 0:
        raise ValueError("temperature must be positive.")
    if not 0.0 < uniform_mix <= 1.0:
        raise ValueError("uniform_mix must be in (0, 1].")

    player_seats = [
        int(seat) for seat in public_record["player_seats"]
    ]
    player_count = len(player_seats)
    role_constraints, _evidence = infer_public_role_constraints(public_record)
    claims_by_player = _claims_by_player(public_record)

    rng = random.Random(seed)

    if max_attempts is None:
        max_attempts = max(5000, n_worlds * 200)

    worlds: list[CandidateGrimoire] = []
    seen: set[tuple] = set()
    attempts = 0

    while len(worlds) < n_worlds and attempts < max_attempts:
        attempts += 1

        setup = generate_setup(
            player_count=player_count,
            seed=rng.randrange(0, 2**32),
        )

        # Preserve the complete role entry so a Drunk's belief stays with
        # the Drunk if its role entry is assigned to another seat.
        entries = [
            dict(info)
            for _, info in sorted(
                setup["initial_roles"].items(),
                key=lambda item: int(item[0]),
            )
        ]

        utilities: dict[int, dict[str, float]] = {}
        for seat in player_seats:
            utilities[seat] = {}
            for entry in entries:
                role_name = get_role(entry["actual_role"]).name
                utilities[seat][role_name] = _role_utility(
                    entry,
                    claims_by_player.get(seat, []),
                    claim_model,
                )

        assignment = _weighted_legal_assignment(
            player_seats,
            entries,
            role_constraints,
            utilities,
            rng,
            temperature=temperature,
            uniform_mix=uniform_mix,
        )
        if assignment is None:
            continue

        initial_roles = {
            seat: get_role(assignment[seat]["actual_role"]).name
            for seat in player_seats
        }
        drunk_beliefs = {
            seat: get_role(
                assignment[seat]["believed_character"]
            ).name
            for seat in player_seats
            if (
                initial_roles[seat] == "Drunk"
                and isinstance(
                    assignment[seat].get("believed_character"),
                    str,
                )
            )
        }

        signature = (
            tuple(sorted(initial_roles.items())),
            tuple(sorted(drunk_beliefs.items())),
        )
        if signature in seen:
            continue

        candidate = CandidateGrimoire(
            candidate_id=f"guided_{len(worlds) + 1:05d}",
            player_count=player_count,
            initial_roles=initial_roles,
            drunk_beliefs=drunk_beliefs,
        )

        valid, message = candidate.validate()
        if not valid:
            raise RuntimeError(
                f"Guided sampler produced invalid setup: {message}"
            )

        if any(
            initial_roles[seat] not in allowed
            for seat, allowed in role_constraints.items()
        ):
            raise RuntimeError(
                "Guided sampler returned a world violating public constraints."
            )

        seen.add(signature)
        worlds.append(candidate)

    if len(worlds) < n_worlds:
        raise RuntimeError(
            f"Generated {len(worlds)} guided worlds after {attempts} "
            f"attempts; requested {n_worlds}. Increase max_attempts or "
            "reduce the requested candidate count."
        )

    return worlds


def _world_signature(world: CandidateGrimoire) -> tuple:
    roles = _canonical_role_map(world.initial_roles)
    beliefs = _canonical_role_map(world.drunk_beliefs)
    return tuple(sorted(roles.items())), tuple(sorted(beliefs.items()))


def _score_worlds(
    candidates: list[CandidateGrimoire],
    public_record: dict[str, Any],
    claim_model: ClaimSequenceLikelihoodModel,
    inconsistency_penalty: float,
) -> list[Any]:
    scored = [
        score_candidate_world(
            candidate,
            public_record,
            claim_model,
            inconsistency_penalty=inconsistency_penalty,
        )
        for candidate in candidates
    ]
    return sorted(scored, key=lambda row: row.total_score, reverse=True)


def _evaluate_candidate_set(
    scored: list[Any],
    answer_key: dict[str, Any],
) -> dict[str, Any]:
    true_roles = _answer_key_roles(answer_key)
    true_beliefs = _answer_key_drunk_beliefs(answer_key)

    candidate_role_maps = [
        _canonical_role_map(result.candidate.initial_roles)
        for result in scored
    ]
    candidate_belief_maps = [
        _canonical_role_map(result.candidate.drunk_beliefs)
        for result in scored
    ]

    exact_role_assignment_included = any(
        roles == true_roles
        for roles in candidate_role_maps
    )
    exact_roles_and_drunk_beliefs_included = any(
        roles == true_roles and beliefs == true_beliefs
        for roles, beliefs in zip(
            candidate_role_maps,
            candidate_belief_maps,
        )
    )

    seats = sorted(true_roles)
    true_role_coverage = {
        str(seat): any(
            roles.get(seat) == true_roles[seat]
            for roles in candidate_role_maps
        )
        for seat in seats
    }

    evil_seats = {
        seat for seat, role in true_roles.items()
        if get_role(role).is_evil
    }
    good_seats = set(true_roles) - evil_seats

    evil_alignment_coverage = {
        str(seat): any(
            get_role(roles[seat]).is_evil
            == get_role(true_roles[seat]).is_evil
            for roles in candidate_role_maps
        )
        for seat in seats
    }

    top = scored[0] if scored else None
    top_roles = (
        _canonical_role_map(top.candidate.initial_roles)
        if top is not None else {}
    )

    top_role_correct = {
        str(seat): top_roles.get(seat) == true_roles[seat]
        for seat in seats
    }
    top_alignment_correct = {
        str(seat): (
            get_role(top_roles[seat]).is_evil
            == get_role(true_roles[seat]).is_evil
        )
        for seat in seats
    } if top is not None else {}

    return {
        "candidate_count": len(scored),
        "exact_initial_role_assignment_included":
            exact_role_assignment_included,
        "exact_roles_and_drunk_beliefs_included":
            exact_roles_and_drunk_beliefs_included,
        "mean_true_role_seat_coverage": (
            sum(true_role_coverage.values()) / len(seats)
            if seats else None
        ),
        "true_role_seat_coverage": true_role_coverage,
        "mean_true_alignment_seat_coverage": (
            sum(evil_alignment_coverage.values()) / len(seats)
            if seats else None
        ),
        "true_alignment_seat_coverage": evil_alignment_coverage,
        "true_evil_seat_count": len(evil_seats),
        "true_evil_seat_candidate_coverage": (
            sum(evil_alignment_coverage[str(seat)] for seat in evil_seats)
            / len(evil_seats)
            if evil_seats else None
        ),
        "true_good_seat_candidate_coverage": (
            sum(evil_alignment_coverage[str(seat)] for seat in good_seats)
            / len(good_seats)
            if good_seats else None
        ),
        "top_candidate_id": (
            top.candidate.candidate_id if top is not None else None
        ),
        "top_candidate_score": (
            top.total_score if top is not None else None
        ),
        "top_role_accuracy": (
            sum(top_role_correct.values()) / len(seats)
            if seats else None
        ),
        "top_alignment_accuracy": (
            sum(top_alignment_correct.values()) / len(seats)
            if seats else None
        ),
        "top_role_correct_by_seat": top_role_correct,
        "top_alignment_correct_by_seat": top_alignment_correct,
        "top_candidate_roles": top_roles,
        "true_roles": true_roles,
        "true_drunk_beliefs": true_beliefs,
    }


def evaluate_fold(
    held_out_id: str,
    all_pairs: dict[str, tuple[dict[str, Any], dict[str, Any]]],
    *,
    n_candidates: int,
    seed: int,
    temperature: float,
    uniform_mix: float,
    inconsistency_penalty: float,
) -> dict[str, Any]:
    training_pairs = {
        game_id: pair
        for game_id, pair in all_pairs.items()
        if game_id != held_out_id
    }
    test_public, test_answer_key = all_pairs[held_out_id]

    training_claims = collect_sequence_claim_observations(training_pairs)
    claim_model = ClaimSequenceLikelihoodModel().fit(training_claims)

    # Uniform legal sampler.
    uniform_candidates = generate_legal_initial_worlds(
        player_count=len(test_public["player_seats"]),
        n_worlds=n_candidates,
        seed=seed,
        max_attempts=max(5000, n_candidates * 200),
        role_constraints=infer_public_role_constraints(test_public)[0],
    )

    # Soft-guided sampler uses the same fold-trained claim model.
    guided_candidates = generate_soft_guided_worlds(
        test_public,
        claim_model,
        n_worlds=n_candidates,
        seed=seed + 1,
        temperature=temperature,
        uniform_mix=uniform_mix,
    )

    uniform_scored = _score_worlds(
        uniform_candidates,
        test_public,
        claim_model,
        inconsistency_penalty,
    )
    guided_scored = _score_worlds(
        guided_candidates,
        test_public,
        claim_model,
        inconsistency_penalty,
    )

    return {
        "held_out_game_id": held_out_id,
        "training_game_ids": sorted(training_pairs),
        "training_claim_observation_count": len(training_claims),
        "guided_sampler": {
            "temperature": temperature,
            "uniform_mix": uniform_mix,
        },
        "uniform": _evaluate_candidate_set(
            uniform_scored,
            test_answer_key,
        ),
        "guided": _evaluate_candidate_set(
            guided_scored,
            test_answer_key,
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--n-candidates", type=int, default=260)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--temperature", type=float, default=3.0)
    parser.add_argument("--uniform-mix", type=float, default=0.15)
    parser.add_argument("--inconsistency-penalty", type=float, default=-2.0)
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    all_pairs = load_all_game_pairs()

    fold_results = []

    for index, held_out_id in enumerate(sorted(all_pairs)):
        result = evaluate_fold(
            held_out_id,
            all_pairs,
            n_candidates=args.n_candidates,
            seed=args.seed + index * 1009,
            temperature=args.temperature,
            uniform_mix=args.uniform_mix,
            inconsistency_penalty=args.inconsistency_penalty,
        )
        fold_results.append(result)

        path = OUTPUT_DIR / f"{held_out_id}.json"
        path.write_text(
            json.dumps(result, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        uniform = result["uniform"]
        guided = result["guided"]

        print(
            f"{held_out_id}: "
            f"role coverage uniform={uniform['mean_true_role_seat_coverage']:.3f}, "
            f"guided={guided['mean_true_role_seat_coverage']:.3f}; "
            f"top alignment uniform={uniform['top_alignment_accuracy']:.3f}, "
            f"guided={guided['top_alignment_accuracy']:.3f}; "
            f"exact-world included uniform="
            f"{uniform['exact_initial_role_assignment_included']}, "
            f"guided={guided['exact_initial_role_assignment_included']}"
        )

    summary_path = OUTPUT_DIR / "summary.csv"
    fields = [
        "held_out_game_id",
        "sampler",
        "candidate_count",
        "exact_initial_role_assignment_included",
        "exact_roles_and_drunk_beliefs_included",
        "mean_true_role_seat_coverage",
        "mean_true_alignment_seat_coverage",
        "true_evil_seat_candidate_coverage",
        "true_good_seat_candidate_coverage",
        "top_role_accuracy",
        "top_alignment_accuracy",
        "top_candidate_score",
    ]

    with summary_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()

        for result in fold_results:
            for sampler_name in ("uniform", "guided"):
                metrics = result[sampler_name]
                writer.writerow({
                    "held_out_game_id": result["held_out_game_id"],
                    "sampler": sampler_name,
                    **{
                        field: metrics.get(field)
                        for field in fields
                        if field not in {"held_out_game_id", "sampler"}
                    },
                })

    print(f"\nFold results: {OUTPUT_DIR.resolve()}")
    print(f"Summary CSV:  {summary_path.resolve()}")
    print(
        "\nRemember: candidate inclusion frequencies are proposal coverage, "
        "not posterior probabilities."
    )


if __name__ == "__main__":
    main()