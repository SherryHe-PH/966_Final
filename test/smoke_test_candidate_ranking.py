# smoke_test_candidate_ranking.py
"""Smoke-test candidate generation and ranking for game_01.

The held-out game's answer key is not used for fitting or candidate scoring.
This is a pipeline smoke test, not a full accuracy evaluation.
"""

from records import load_all_game_pairs
from likelihood import (
    ClaimSequenceLikelihoodModel,
    collect_sequence_claim_observations,
)
from scenario import (
    generate_and_rank_candidates,
    summarize_candidate,
)


HELD_OUT_GAME_ID = "game_05"
N_CANDIDATES = 10_000
RANDOM_SEED = 7


def main():
    games = load_all_game_pairs()

    if HELD_OUT_GAME_ID not in games:
        raise ValueError(f"{HELD_OUT_GAME_ID} was not found in loaded games.")

    # Use the held-out public transcript for candidate generation.
    # The held-out answer key is deliberately not used below.
    test_public, _unused_test_answer_key = games[HELD_OUT_GAME_ID]

    # Exclude the held-out game from claim-model training.
    training_pairs = {
        game_id: pair
        for game_id, pair in games.items()
        if game_id != HELD_OUT_GAME_ID
    }

    training_claims = collect_sequence_claim_observations(training_pairs)
    claim_model = ClaimSequenceLikelihoodModel().fit(training_claims)

    ranked = generate_and_rank_candidates(
        public_record=test_public,
        claim_model=claim_model,
        n_candidates=N_CANDIDATES,
        seed=RANDOM_SEED,
    )

    from collections import Counter
    
    for result in ranked[:3]:
        print(f"\nUnknown-check reasons for {result.candidate.candidate_id}:")
        unknown_checks = [
            check for check in result.information_results
            if check.get("status") == "unknown"
        ]
        
        counts = Counter(
            (check.get("ability"), check.get("reason"))
            for check in unknown_checks
        )
        
        for (ability, reason), count in counts.most_common():
            print(f"  {count:2} × {ability}: {reason}")
        
        print("\nIndividual unknown reports:")
        for check in unknown_checks:
            print(
                f"  event={check.get('event_id')}, "
                f"reporter={check.get('reporter')}, "
                f"ability={check.get('ability')}: "
                f"{check.get('reason')}"
                )
        
        print(f"Generated and ranked {len(ranked)} legal candidates.")

        

    # Public Virgin evidence in game_01 says seat 9 is the Virgin.
    assert all(
        result.candidate.initial_roles[5] == "Virgin"
        for result in ranked
    ), "At least one candidate violates the Virgin constraint for seat 9."

    for rank, result in enumerate(ranked[:3], start=1):
        summary = summarize_candidate(result)

        print(f"\nRank {rank}: {summary['candidate_id']}")
        print(f"Claim score:          {summary['claim_log_likelihood']:.3f}")
        print(f"Consistency reward:   {summary['consistency_reward']:.3f}")
        print(f"Inconsistency penalty:{summary['information_penalty']:.3f}")
        print(f"Total score:          {summary['total_score']:.3f}")
        print(
            f"Claim log likelihood:     "
            f"{summary['claim_log_likelihood']:.3f}"
        )
        print(
            f"Information penalty:      "
            f"{summary['information_penalty']:.3f}"
        )
        print("Initial roles:", summary["initial_roles"])
        print("Drunk beliefs:", summary["drunk_beliefs"])

        # The scorer appends a summary record after individual check results.
        info_summary = summary["information_results"][-1]["summary"]
        print("Information checks:", info_summary)

        print("Poison targets by night:", summary["poison_targets_by_night"])
        print("Fortune teller red herring:", summary["fortune_teller_red_herring"])


    print("\nSmoke test passed: all candidates assign Virgin to seat 5.")


if __name__ == "__main__":
    main()