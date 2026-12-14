# test_memo_claim_candidate.py
"""Smoke-test memo claim inference on generated game_05 candidates.

Uses:
- game_05 public transcript to generate legal candidates and read claims;
- other 19 answer keys to estimate the soft evil prior.

Does not use game_05's answer key.
"""

from records import load_all_game_pairs
from candidate_world import (
    generate_legal_initial_worlds,
    infer_public_role_constraints,
)
from memo_application import (
    estimate_training_evil_prior,
    posterior_evil_for_claim_match,
    score_candidate_claim_behavior,
)
from roles import get_role


HELD_OUT_GAME_ID = "game_05"
N_CANDIDATES = 1000
SEED = 7
BETA = 1.5


def main():
    games = load_all_game_pairs()

    if HELD_OUT_GAME_ID not in games:
        raise ValueError(f"{HELD_OUT_GAME_ID} was not found.")

    # Use the public transcript, not the held-out answer key, for inference.
    test_public, _held_out_answer_key = games[HELD_OUT_GAME_ID]

    training_pairs = {
        game_id: pair
        for game_id, pair in games.items()
        if game_id != HELD_OUT_GAME_ID
    }

    evil_prior = estimate_training_evil_prior(training_pairs)
    print(f"Training-fold evil prior: {evil_prior:.3f}")

    role_constraints, _evidence = infer_public_role_constraints(test_public)

    candidates = generate_legal_initial_worlds(
        player_count=len(test_public["player_seats"]),
        n_worlds=N_CANDIDATES,
        seed=SEED,
        role_constraints=role_constraints,
    )

    print(f"Generated {len(candidates)} legal candidate role assignments.")

    scored = []
    for candidate in candidates:
        result = score_candidate_claim_behavior(
            candidate,
            test_public,
            evil_prior=evil_prior,
            beta=BETA,
        )
        scored.append((result["total_log_bayes_factor_score"], candidate, result))

    scored.sort(key=lambda item: item[0], reverse=True)

    # Sanity check: mismatching claims should increase the model's evil
    # posterior relative to matching claims, all else held fixed.
    p_match = posterior_evil_for_claim_match(
        observed_claim_matches_candidate=True,
        evil_prior=evil_prior,
        beta=BETA,
    )
    p_mismatch = posterior_evil_for_claim_match(
        observed_claim_matches_candidate=False,
        evil_prior=evil_prior,
        beta=BETA,
    )
    print(f"P(evil | claim matches candidate role):    {p_match:.3f}")
    print(f"P(evil | claim differs from candidate role): {p_mismatch:.3f}")

    assert p_mismatch > p_match

    for rank, (score, candidate, result) in enumerate(scored[:3], start=1):
        valid, message = candidate.validate()
        if not valid:
            raise RuntimeError(
                f"Generated invalid candidate {candidate.candidate_id}: "
                f"{message}"
            )

        print(f"\nRank {rank}: {candidate.candidate_id}")
        print(f"Memo claim-behavior score: {score:.3f}")
        print("Roles:", dict(sorted(candidate.initial_roles.items())))
        print("Drunk beliefs:", dict(sorted(candidate.drunk_beliefs.items())))

        for seat, details in sorted(result["per_player"].items()):
            if details["status"] == "scored":
                print(
                    f"  Player {seat}: candidate={details['candidate_role']}, "
                    f"claim={details['claimed_role']}, "
                    f"match={details['claim_matches_candidate_role_or_belief']}, "
                    f"P(evil|claim)="
                    f"{details['memo_posterior_evil_given_claim_behavior']:.3f}, "
                    f"score contribution="
                    f"{details['candidate_score_contribution']:.3f}"
                )
            else:
                print(f"  Player {seat}: {details}")

    print("\nMemo candidate smoke test passed.")


if __name__ == "__main__":
    main()