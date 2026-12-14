from __future__ import annotations

import math
from typing import Any

from memo import memo

from roles import get_role

# memo_application.py
"""Minimal memo inverse-planning model for claim behavior.

Observed behavior:
    0 = last exact direct claim differs from candidate role
    1 = last exact direct claim matches candidate role

The latent goal is:
    0 = good
    1 = evil

This is an experimental feature. It is not yet calibrated or integrated
into the final candidate score.
"""


GOALS = [0, 1]                  # 0 = good, 1 = evil
CLAIM_MATCH_VALUES = [0, 1]     # 0 = mismatch/bluff, 1 = role match


@memo
def claim_goal_posterior[
    observed_match: CLAIM_MATCH_VALUES
](
    evil_prior,
    beta,
):
    """Infer P(player has evil goal | observed claim match/mismatch)."""

    observer: thinks[
        player: chooses(
            goal in GOALS,
            wpp=(1 - goal) * (1 - evil_prior)
               + goal * evil_prior,
        ),
        player: chooses(
            claim_matches_role in CLAIM_MATCH_VALUES,
            wpp=exp(
                beta
                * (
                    (1 - goal) * claim_matches_role
                    + goal * (1 - claim_matches_role)
                )
            ),
        ),
    ]

    observer: observes [player.claim_matches_role] is observed_match

    return observer[Pr[player.goal == 1]]


def estimate_training_evil_prior(
    training_game_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
) -> float:
    """Estimate the evil-seat prior from training answer keys only.

    Do not pass the held-out game here.
    """
    evil_count = 0
    player_count = 0

    for game_id, (_public_record, answer_key) in training_game_pairs.items():
        if answer_key.get("game_id") != game_id:
            raise ValueError(
                f"Answer-key ID mismatch for {game_id!r}."
            )

        for info in answer_key.get("initial_roles", {}).values():
            if not isinstance(info, dict):
                continue

            actual_role = info.get("actual_role")
            if not isinstance(actual_role, str):
                continue

            player_count += 1
            if get_role(actual_role).is_evil:
                evil_count += 1

    if player_count == 0:
        raise ValueError("No answer-key roles found in training games.")

    prior = evil_count / player_count

    # Memo normalizes weighted choices, but avoid exact 0 or 1 priors.
    return min(max(prior, 1e-6), 1 - 1e-6)


def _clip_probability(value: float, eps: float = 1e-9) -> float:
    return min(max(float(value), eps), 1 - eps)


def posterior_evil_for_claim_match(
    *,
    observed_claim_matches_candidate: bool,
    evil_prior: float,
    beta: float = 1.5,
) -> float:
    """Return memo's posterior P(evil goal | observed claim behavior)."""
    if beta < 0:
        raise ValueError("beta must be non-negative.")
    if not 0 < evil_prior < 1:
        raise ValueError("evil_prior must be strictly between 0 and 1.")

    posterior_by_observation = claim_goal_posterior(evil_prior, beta)
    observation_index = int(observed_claim_matches_candidate)

    return _clip_probability(
        posterior_by_observation[observation_index]
    )


def claim_behavior_log_bayes_factor(
    *,
    observed_claim_matches_candidate: bool,
    evil_prior: float,
    beta: float = 1.5,
) -> float:
    """Return log P(action|evil) / P(action|good) via Bayes' rule.

    Memo returns P(evil | action). Subtracting the prior log-odds gives the
    action's log Bayes factor. This is the part attributable to the action,
    not another copy of the prior.
    """
    posterior = posterior_evil_for_claim_match(
        observed_claim_matches_candidate=observed_claim_matches_candidate,
        evil_prior=evil_prior,
        beta=beta,
    )

    posterior_log_odds = math.log(posterior / (1 - posterior))
    prior_log_odds = math.log(evil_prior / (1 - evil_prior))

    return posterior_log_odds - prior_log_odds


def _last_exact_direct_claim(
    public_record: dict[str, Any],
    player: int,
) -> dict[str, Any] | None:
    """Return the player's latest affirmative exact-character claim."""
    claims = []

    for event in public_record.get("events", []):
        if event.get("kind") != "claim" or event.get("actor") != player:
            continue

        data = event.get("data", {})
        if not isinstance(data, dict):
            continue

        # Denials and retractions are not affirmative role assertions.
        if data.get("claim_type", "claim") != "claim":
            continue

        claimed = data.get("character")
        if not isinstance(claimed, str):
            continue

        try:
            canonical = get_role(claimed).name
        except ValueError:
            # Broad claims such as "Outsider" aren't exact character claims.
            continue

        claims.append((event, canonical))

    if not claims:
        return None

    event, canonical = max(
        claims,
        key=lambda pair: (
            int(pair[0].get("round_number", 1)),
            0 if pair[0].get("phase") == "day" else 1,
            int(pair[0].get("event_id", -1)),
        ),
    )

    return {
        "event": event,
        "claimed_role": canonical,
    }


def _candidate_role_for_claim(
    candidate_world: Any,
    player: int,
    claim_event: dict[str, Any],
) -> str | None:
    """Get candidate role at claim time, including supported role changes."""
    round_number = int(claim_event.get("round_number", 1))
    phase = claim_event.get("phase", "day")

    role_at = getattr(candidate_world, "role_at", None)
    if callable(role_at):
        try:
            return get_role(role_at(player, round_number, phase)).name
        except (KeyError, ValueError):
            return None

    role = getattr(candidate_world, "initial_roles", {}).get(player)
    if role is None:
        role = getattr(candidate_world, "initial_roles", {}).get(str(player))

    if not isinstance(role, str):
        return None

    return get_role(role).name


def _candidate_drunk_belief(
    candidate_world: Any,
    player: int,
) -> str | None:
    beliefs = getattr(candidate_world, "drunk_beliefs", {}) or {}
    belief = beliefs.get(player)

    if belief is None:
        belief = beliefs.get(str(player))

    if not isinstance(belief, str):
        return None

    try:
        return get_role(belief).name
    except ValueError:
        return None


def score_candidate_claim_behavior(
    candidate_world: Any,
    public_record: dict[str, Any],
    *,
    evil_prior: float,
    beta: float = 1.5,
) -> dict[str, Any]:
    """Score each player's latest direct claim under a candidate world.

    Returns the sum of log Bayes factors for candidate evil-alignment seats.
    Good-role seats use the good-goal likelihood as the reference, so their
    relative contribution is zero. This produces an alignment evidence
    component, not a full role posterior.

    Drunk candidates are compared to their believed character for the
    match/mismatch action. This is an approximation and should be ablated.
    """
    if not 0 < evil_prior < 1:
        raise ValueError("evil_prior must be strictly between 0 and 1.")

    seat_scores: dict[int, dict[str, Any]] = {}
    total_evil_log_bf = 0.0

    for player in public_record.get("player_seats", []):
        last_claim = _last_exact_direct_claim(public_record, player)
        if last_claim is None:
            continue

        event = last_claim["event"]
        claimed_role = last_claim["claimed_role"]
        candidate_role = _candidate_role_for_claim(
            candidate_world,
            player,
            event,
        )

        if candidate_role is None:
            seat_scores[player] = {
                "status": "unknown_candidate_role",
                "claimed_role": claimed_role,
                "log_bayes_factor": None,
            }
            continue

        comparison_role = candidate_role
        if candidate_role == "Drunk":
            belief = _candidate_drunk_belief(candidate_world, player)
            if belief is None:
                seat_scores[player] = {
                    "status": "unknown_drunk_belief",
                    "candidate_role": candidate_role,
                    "claimed_role": claimed_role,
                    "log_bayes_factor": None,
                }
                continue
            comparison_role = belief

        matches = claimed_role == comparison_role
        posterior = posterior_evil_for_claim_match(
            observed_claim_matches_candidate=matches,
            evil_prior=evil_prior,
            beta=beta,
        )
        log_bf = claim_behavior_log_bayes_factor(
            observed_claim_matches_candidate=matches,
            evil_prior=evil_prior,
            beta=beta,
        )

        candidate_is_evil = get_role(candidate_role).is_evil

        # The likelihood ratio is evidence for evil relative to good.
        # Add it only when this candidate assigns the player an evil role.
        contribution = log_bf if candidate_is_evil else 0.0
        total_evil_log_bf += contribution

        seat_scores[player] = {
            "status": "scored",
            "candidate_role": candidate_role,
            "role_used_for_claim_match": comparison_role,
            "claimed_role": claimed_role,
            "claim_matches_candidate_role_or_belief": matches,
            "candidate_alignment": (
                "evil" if candidate_is_evil else "good"
            ),
            "memo_posterior_evil_given_claim_behavior": posterior,
            "log_bayes_factor_evil_vs_good": log_bf,
            "candidate_score_contribution": contribution,
            "event_id": event.get("event_id"),
        }

    return {
        "total_log_bayes_factor_score": total_evil_log_bf,
        "evil_prior": evil_prior,
        "beta": beta,
        "per_player": seat_scores,
    }

def _softplus(value: float) -> float:
    """Numerically stable log(1 + exp(value))."""
    return max(value, 0.0) + math.log1p(math.exp(-abs(value)))


def _log_sigmoid(value: float) -> float:
    """Numerically stable log(sigmoid(value))."""
    return -_softplus(-value)


def claim_action_log_likelihood(
    *,
    candidate_goal_is_evil: bool,
    claim_matches_candidate_role: bool,
    beta: float,
) -> float:
    """Log P(claim-match action | candidate good/evil goal).

    This corresponds to the softmax policy in claim_goal_posterior:

    - Good goal favors a matching role claim.
    - Evil goal favors a mismatching/bluff claim.
    - beta controls the strength of this preference.
    """
    if beta < 0:
        raise ValueError("beta must be non-negative.")

    if candidate_goal_is_evil:
        # Evil: mismatch is favored; match has probability sigmoid(-beta).
        log_p_match = _log_sigmoid(-beta)
        log_p_mismatch = _log_sigmoid(beta)
    else:
        # Good: match is favored; match has probability sigmoid(beta).
        log_p_match = _log_sigmoid(beta)
        log_p_mismatch = _log_sigmoid(-beta)

    return log_p_match if claim_matches_candidate_role else log_p_mismatch


def score_candidate_claim_behavior(
    candidate_world: Any,
    public_record: dict[str, Any],
    *,
    beta: float = 1.5,
) -> dict[str, Any]:
    """Score last direct exact-role claims under candidate alignment goals.

    This is an action log likelihood under the claim policy, not a posterior
    probability over worlds. Drunks are compared with their believed
    Townsfolk character, but their actual alignment remains good.

    Players with no direct exact-character claim contribute no score.
    """
    if beta < 0:
        raise ValueError("beta must be non-negative.")

    seat_scores: dict[int, dict[str, Any]] = {}
    total_log_likelihood = 0.0

    for player in public_record.get("player_seats", []):
        last_claim = _last_exact_direct_claim(public_record, player)
        if last_claim is None:
            continue

        event = last_claim["event"]
        claimed_role = last_claim["claimed_role"]

        candidate_role = _candidate_role_for_claim(
            candidate_world,
            player,
            event,
        )
        if candidate_role is None:
            seat_scores[player] = {
                "status": "unknown_candidate_role",
                "claimed_role": claimed_role,
                "log_likelihood": None,
            }
            continue

        # A Drunk is good-aligned but thinks they are their believed
        # Townsfolk character. Compare their claim with that belief.
        comparison_role = candidate_role
        if candidate_role == "Drunk":
            belief = _candidate_drunk_belief(candidate_world, player)
            if belief is None:
                seat_scores[player] = {
                    "status": "unknown_drunk_belief",
                    "candidate_role": candidate_role,
                    "claimed_role": claimed_role,
                    "log_likelihood": None,
                }
                continue
            comparison_role = belief

        matches = claimed_role == comparison_role
        candidate_is_evil = get_role(candidate_role).is_evil

        log_likelihood = claim_action_log_likelihood(
            candidate_goal_is_evil=candidate_is_evil,
            claim_matches_candidate_role=matches,
            beta=beta,
        )
        total_log_likelihood += log_likelihood

        seat_scores[player] = {
            "status": "scored",
            "candidate_role": candidate_role,
            "role_used_for_claim_match": comparison_role,
            "claimed_role": claimed_role,
            "claim_matches_candidate_role_or_belief": matches,
            "candidate_alignment": (
                "evil" if candidate_is_evil else "good"
            ),
            "log_likelihood": log_likelihood,
            "event_id": event.get("event_id"),
        }

    return {
        "total_log_likelihood_score": total_log_likelihood,
        "beta": beta,
        "per_player": seat_scores,
    }


def smoke_test() -> None:
    """Check the qualitative direction of the inverse-planning model."""
    prior = 0.25
    beta = 1.5

    p_evil_if_match = posterior_evil_for_claim_match(
        observed_claim_matches_candidate=True,
        evil_prior=prior,
        beta=beta,
    )
    p_evil_if_mismatch = posterior_evil_for_claim_match(
        observed_claim_matches_candidate=False,
        evil_prior=prior,
        beta=beta,
    )

    print("Training-fold evil prior:", prior)
    print(f"P(evil | matching last claim):    {p_evil_if_match:.4f}")
    print(f"P(evil | mismatching last claim): {p_evil_if_mismatch:.4f}")

    assert p_evil_if_mismatch > p_evil_if_match

    print("Memo claim inverse-planning smoke test passed.")


if __name__ == "__main__":
    smoke_test()