# scenario.py
"""Score candidate starting Grimoires against public claims.

This initial version uses only the claim-sequence likelihood model.
Candidate worlds contain legal starting roles but no role changes or
night-specific hidden variables yet.
"""
from dataclasses import dataclass
from typing import Any

from candidate_world import (
    CandidateGrimoire,
    generate_legal_initial_worlds,
    infer_public_role_constraints,
)
from information_consistency import check_public_information
from likelihood import ClaimSequenceLikelihoodModel
import random

from information_consistency import resolve_information_report_nights
from roles import get_role



@dataclass
class ScoredCandidate:
    candidate: CandidateGrimoire
    total_score: float
    claim_log_likelihood: float
    information_penalty: float
    consistency_reward: float
    claims_scored: int
    per_player_scores: dict[int, float]
    information_results: list[dict[str, Any]]

    @property
    def total_log_likelihood(self) -> float:
        return self.total_score


def score_candidate_world(
    candidate: CandidateGrimoire,
    public_record: dict[str, Any],
    claim_model: ClaimSequenceLikelihoodModel,
    *,
    inconsistency_penalty: float = -2.0,
    consistency_reward_per_report: float = 0.5,
) -> ScoredCandidate:
    """Score a legal candidate using claims and supported consistency checks.

    `inconsistency_penalty` is a heuristic score adjustment per inconsistent
    report. It is not a learned log probability. Keep it modest and inspect
    the component scores; do not treat the total as a posterior probability.

    Consistent and unknown checks are neutral in this first integration.
    """
    if inconsistency_penalty > 0:
        raise ValueError(
            "inconsistency_penalty should be zero or negative."
        )

    if candidate.player_count != len(public_record.get("player_seats", [])):
        raise ValueError(
            "Candidate player count does not match public transcript."
        )

    valid, message = candidate.validate()
    if not valid:
        raise ValueError(f"Candidate is not a legal starting setup: {message}")

    if candidate.role_changes:
        raise NotImplementedError(
            "Claim scoring currently assumes no candidate role changes."
        )

    claims_by_player: dict[int, list[dict[str, Any]]] = {
        seat: [] for seat in public_record["player_seats"]
    }

    for event in sorted(
        public_record.get("events", []),
        key=lambda item: item.get("event_id", -1),
    ):
        if event.get("kind") != "claim":
            continue

        actor = event.get("actor")
        if isinstance(actor, int) and actor in claims_by_player:
            claims_by_player[actor].append(event)

    per_player_scores: dict[int, float] = {}
    claims_scored = 0

    for player, claim_events in claims_by_player.items():
        if not claim_events:
            per_player_scores[player] = 0.0
            continue

        candidate_role = candidate.initial_roles[player]
        player_score = claim_model.score_claim_events(
            candidate_role,
            claim_events,
        )
        per_player_scores[player] = player_score
        claims_scored += len(claim_events)

    claim_score = sum(per_player_scores.values())

    checks = check_public_information(candidate, public_record)
    inconsistent = [check for check in checks if check.status == "inconsistent"]
    consistent_count = sum(check.status == "consistent" for check in checks)
    unknown_count = sum(check.status == "unknown" for check in checks)

    information_penalty = inconsistency_penalty * len(inconsistent)
    

    consistent_count = sum(
        check.status == "consistent" for check in checks
    )
    inconsistent_count = sum(
        check.status == "inconsistent" for check in checks
    )
    unknown_count = sum(
        check.status == "unknown" for check in checks
    )

    consistency_reward = (
        consistency_reward_per_report * consistent_count
    )
    information_penalty = inconsistency_penalty * inconsistent_count

    total_score = (
        claim_score
        + consistency_reward
        + information_penalty
    )

    information_results = [
        {
            "status": check.status,
            "event_id": check.event_id,
            "reporter": check.reporter,
            "ability": check.ability,
            "information_night": check.information_night,
            "reported_value": check.reported_value,
            "possible_values": list(check.possible_values),
            "reason": check.reason,
        }
        for check in checks
    ]

    # Include these counts as a compact audit trail in each candidate result.
    information_results.append({
        "summary": {
            "consistent": consistent_count,
            "inconsistent": len(inconsistent),
            "unknown": unknown_count,
            "penalty_per_inconsistent": inconsistency_penalty,
            "total_information_penalty": information_penalty,
        }
    })

    return ScoredCandidate(
        candidate=candidate,
        total_score=total_score,
        claim_log_likelihood=claim_score,
        information_penalty=information_penalty,
        consistency_reward=consistency_reward,
        claims_scored=claims_scored,
        per_player_scores=per_player_scores,
        information_results=information_results,
    )


def rank_candidate_worlds(
    candidates: list[CandidateGrimoire],
    public_record: dict[str, Any],
    claim_model: ClaimSequenceLikelihoodModel,
    *,
    inconsistency_penalty: float = -2.0,
) -> list[ScoredCandidate]:
    """Rank candidates by claim score plus soft information penalties."""
    scored = [
        score_candidate_world(
            candidate,
            public_record,
            claim_model,
            inconsistency_penalty=inconsistency_penalty,
        )
        for candidate in candidates
    ]

    return sorted(
        scored,
        key=lambda result: result.total_score,
        reverse=True,
    )


def generate_and_rank_candidates(
    public_record: dict[str, Any],
    claim_model: ClaimSequenceLikelihoodModel,
    *,
    n_candidates: int = 1000,
    seed: int | None = None,
    max_attempts: int | None = None,
    inconsistency_penalty: float = -2.0,
    hidden_variants_per_setup: int = 3,
) -> list[ScoredCandidate]:
    """Generate legal role setups, add hidden-state variants, and rank them."""
    role_constraints, _evidence = infer_public_role_constraints(public_record)

    print("Applying public role constraints:")
    for seat, allowed_roles in sorted(role_constraints.items()):
        print(f"  Seat {seat}: {sorted(allowed_roles)}")

    base_candidates = generate_legal_initial_worlds(
        player_count=len(public_record["player_seats"]),
        n_worlds=n_candidates,
        seed=seed,
        max_attempts=max_attempts,
        role_constraints=role_constraints,
    )

    rng = random.Random(seed)
    expanded_candidates = []

    for base_index, candidate in enumerate(base_candidates):
        sampled_variants = sample_hidden_state_variants(
            candidate,
            public_record,
            variants=hidden_variants_per_setup,
            seed=rng.randrange(0, 2**32),
        )

        for variant_index, variant in enumerate(sampled_variants, start=1):
            variant.candidate_id = (
                f"{candidate.candidate_id}_hidden_{variant_index:02d}"
            )
            expanded_candidates.append(variant)

    return rank_candidate_worlds(
        expanded_candidates,
        public_record,
        claim_model,
        inconsistency_penalty=inconsistency_penalty,
    )


def summarize_candidate(scored: ScoredCandidate) -> dict[str, Any]:
    """Return a JSON-friendly candidate summary."""
    candidate = scored.candidate

    return {
        "candidate_id": candidate.candidate_id,
        "total_score": scored.total_score,
        "claim_log_likelihood": scored.claim_log_likelihood,
        "information_penalty": scored.information_penalty,
        "claims_scored": scored.claims_scored,
        "initial_roles": dict(sorted(candidate.initial_roles.items())),
        "drunk_beliefs": dict(sorted(candidate.drunk_beliefs.items())),
        "per_player_claim_scores": dict(
            sorted(scored.per_player_scores.items())
        ),
        "information_results": scored.information_results,
        "poison_targets_by_night": dict(
            sorted(candidate.poison_targets_by_night.items())
        ),
        "fortune_teller_red_herring": (
            candidate.fortune_teller_red_herring
        ),
        "consistency_reward": scored.consistency_reward,
    }


# for variants of hidden state
def _alive_at_start_of_night(
    public_record: dict[str, Any],
    night_number: int,
) -> set[int]:
    """Seats alive when actions on this night begin.

    Public deaths are announced during day N for the preceding night's
    deaths. Thus deaths/executions recorded on earlier days (round < N)
    are treated as already dead at the start of night N.
    """
    alive = {int(seat) for seat in public_record["player_seats"]}

    for event in public_record.get("events", []):
        if int(event.get("round_number", 1)) >= night_number:
            continue

        if event.get("kind") in {"execution", "death"}:
            target = event.get("target")
            if isinstance(target, int):
                alive.discard(target)

    return alive


def _relevant_nights(public_record: dict[str, Any]) -> list[int]:
    """Find nights needed by reports, plus the public game's day horizon."""
    nights = {
        report.information_night
        for report in resolve_information_report_nights(public_record)
        if report.information_night is not None
    }

    max_round = max(
        (
            int(event.get("round_number", 1))
            for event in public_record.get("events", [])
        ),
        default=1,
    )

    # Include the game's numbered nights through its last public round.
    nights.update(range(1, max_round + 1))
    return sorted(nights)


def sample_hidden_state_variants(
    candidate: CandidateGrimoire,
    public_record: dict[str, Any],
    *,
    variants: int = 1,
    seed: int | None = None,
) -> list[CandidateGrimoire]:
    """Sample Poisoner targets and a fixed Fortune Teller Red Herring.

    This version assumes generated candidates have no role changes. If a
    candidate contains role changes, it uses role_at() where available but
    does not yet model succession-specific action-order edge cases.
    """
    if variants < 1:
        raise ValueError("variants must be at least 1.")

    rng = random.Random(seed)
    seats = sorted(int(seat) for seat in public_record["player_seats"])
    nights = _relevant_nights(public_record)

    # A Red Herring is a single good player for the whole game. It may be
    # the Fortune Teller themself.
    fortune_teller_seats = [
        seat for seat in seats
        if candidate.role_at(seat, 1, "night") == "Fortune Teller"
    ]
    good_seats = [
        seat for seat in seats
        if not get_role(candidate.initial_roles[seat]).is_evil
    ]

    variants_out: list[CandidateGrimoire] = []
    seen: set[tuple] = set()

    for _ in range(variants):
        poison_targets: dict[int, int] = {}

        for night in nights:
            alive = _alive_at_start_of_night(public_record, night)

            active_poisoners = [
                seat for seat in seats
                if seat in alive
                and candidate.role_at(seat, night, "night") == "Poisoner"
            ]

            # Trouble Brewing has one active Poisoner at a time in the
            # candidate worlds generated so far.
            if not active_poisoners or not alive:
                continue

            if len(active_poisoners) > 1:
                raise ValueError(
                    f"Candidate has multiple active Poisoners on night "
                    f"{night}; role-change/succession handling is needed."
                )

            poison_targets[night] = rng.choice(sorted(alive))

        red_herring = None
        if fortune_teller_seats and good_seats:
            red_herring = rng.choice(good_seats)

        signature = (
            tuple(sorted(poison_targets.items())),
            red_herring,
        )
        if signature in seen:
            continue
        seen.add(signature)

        variants_out.append(
            CandidateGrimoire(
                candidate_id=candidate.candidate_id,
                player_count=candidate.player_count,
                initial_roles=dict(candidate.initial_roles),
                drunk_beliefs=dict(candidate.drunk_beliefs),
                role_changes=list(candidate.role_changes),
                poison_targets_by_night=poison_targets,
                fortune_teller_red_herring=red_herring,
            )
        )

    # If random draws duplicated hidden states, retry a few times to fill the
    # requested number where possible.
    attempts = 0
    while len(variants_out) < variants and attempts < variants * 20:
        attempts += 1
        poison_targets = {}

        for night in nights:
            alive = _alive_at_start_of_night(public_record, night)
            active_poisoners = [
                seat for seat in seats
                if seat in alive
                and candidate.role_at(seat, night, "night") == "Poisoner"
            ]
            if active_poisoners and alive:
                if len(active_poisoners) > 1:
                    raise ValueError(
                        f"Candidate has multiple active Poisoners on night "
                        f"{night}."
                    )
                poison_targets[night] = rng.choice(sorted(alive))

        red_herring = (
            rng.choice(good_seats)
            if fortune_teller_seats and good_seats
            else None
        )

        signature = (tuple(sorted(poison_targets.items())), red_herring)
        if signature in seen:
            continue
        seen.add(signature)

        variants_out.append(
            CandidateGrimoire(
                candidate_id=candidate.candidate_id,
                player_count=candidate.player_count,
                initial_roles=dict(candidate.initial_roles),
                drunk_beliefs=dict(candidate.drunk_beliefs),
                role_changes=list(candidate.role_changes),
                poison_targets_by_night=poison_targets,
                fortune_teller_red_herring=red_herring,
            )
        )

    return variants_out