# run_vote_loso.py
"""Leave-one-game-out diagnostic for the vote likelihood model.

For each fold:
- Fit on 19 games only.
- Score eligible voters from the held-out game.
- Use the held-out answer key and vote annotation only to construct
  evaluation labels and oracle-conditioned test rows.
- Do not pass the held-out game to model.fit().

This is an oracle-conditioned diagnostic, not a public-only inference test.
"""

from __future__ import annotations

import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

from records import load_all_game_pairs
from likelihood import (
    VoteLikelihoodModel,
    collect_vote_observations,
    load_vote_annotations,
)
from roles import ROLES, get_role


ROOT = Path(__file__).resolve().parent
ANNOTATION_DIR = ROOT / "test" / "vote_annotations"
OUTPUT_DIR = ROOT / "test" / "vote_loso"
EPSILON = 1e-12


def is_top_tied(score_map: dict[str, float], actual_role: str) -> bool:
    """True if the actual role is tied for the highest-scoring role."""
    best_score = max(score_map.values())
    return math.isclose(
        score_map[actual_role],
        best_score,
        rel_tol=0.0,
        abs_tol=EPSILON,
    )


def score_fold(
    held_out_game_id: str,
    all_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
) -> dict[str, Any]:
    """Fit on all but one game; evaluate the held-out game."""
    training_pairs = {
        game_id: pair
        for game_id, pair in all_pairs.items()
        if game_id != held_out_game_id
    }
    test_public, test_answer_key = all_pairs[held_out_game_id]

    # Only training games are used to fit the model.
    training_observations = collect_vote_observations(
        training_pairs,
        annotation_dir=ANNOTATION_DIR,
    )
    model = VoteLikelihoodModel().fit(training_observations)

    # Held-out labels and annotations are used only to construct evaluation
    # rows. They are not passed to fit().
    test_annotations = load_vote_annotations(
        held_out_game_id,
        ANNOTATION_DIR,
    )
    test_observations = collect_vote_observations(
        {
            held_out_game_id: (test_public, test_answer_key)
        },
        annotation_dir=ANNOTATION_DIR,
    )

    ballot_results = []

    # Group repeated ballots for a player-role segment. This provides a
    # player-level metric in addition to the more granular ballot metric.
    segment_scores: dict[
        tuple[int, str],
        dict[str, float],
    ] = defaultdict(lambda: defaultdict(float))
    segment_actual_roles: dict[tuple[int, str], str] = {}
    segment_ballot_counts: dict[tuple[int, str], int] = defaultdict(int)

    for observation in test_observations:
        actual_voter_role = get_role(observation.voter_role).name
        actual_nominee_role = get_role(observation.nominee_role).name

        # Score the observed ballot under each possible voter role.
        # The held-out nominee's true role is used here as oracle context.
        # This is deliberately a conditional diagnostic.
        candidate_scores = {
            candidate.name: model.log_probability(
                candidate.name,
                actual_nominee_role,
                round_number=observation.round_number,
                voted_yes=bool(observation.vote),
            )
            for candidate in ROLES
        }

        actual_alignment = (
            "evil" if get_role(actual_voter_role).is_evil else "good"
        )

        top_roles = sorted(
            role
            for role, score in candidate_scores.items()
            if math.isclose(
                score,
                max(candidate_scores.values()),
                rel_tol=0.0,
                abs_tol=EPSILON,
            )
        )
        top_alignments = sorted({
            "evil" if get_role(role).is_evil else "good"
            for role in top_roles
        })

        ballot_results.append({
            "event_id": observation.event_id,
            "round_number": observation.round_number,
            "voter": observation.voter,
            "nominee": observation.nominee,
            "voted_yes": bool(observation.vote),
            "actual_voter_role": actual_voter_role,
            "actual_nominee_role_oracle_context": actual_nominee_role,
            "actual_voter_alignment": actual_alignment,
            "top_candidate_roles": top_roles,
            "actual_role_is_top_candidate": actual_voter_role in top_roles,
            "top_candidate_alignments": top_alignments,
            "actual_alignment_is_top_candidate": (
                actual_alignment in top_alignments
            ),
            "candidate_log_likelihoods": dict(
                sorted(candidate_scores.items())
            ),
        })

        # Sum log likelihoods across this player's ballots while their role
        # is the same. Role-changing players therefore form separate segments.
        segment_key = (observation.voter, actual_voter_role)
        segment_actual_roles[segment_key] = actual_voter_role
        segment_ballot_counts[segment_key] += 1

        for candidate_role, score in candidate_scores.items():
            segment_scores[segment_key][candidate_role] += score

    player_segments = []
    for segment_key in sorted(segment_scores):
        voter, actual_role = segment_key
        candidate_scores = dict(segment_scores[segment_key])
        best_score = max(candidate_scores.values())

        top_roles = sorted(
            role
            for role, score in candidate_scores.items()
            if math.isclose(
                score,
                best_score,
                rel_tol=0.0,
                abs_tol=EPSILON,
            )
        )

        actual_alignment = (
            "evil" if get_role(actual_role).is_evil else "good"
        )
        top_alignments = sorted({
            "evil" if get_role(role).is_evil else "good"
            for role in top_roles
        })

        player_segments.append({
            "voter": voter,
            "actual_role": actual_role,
            "actual_alignment": actual_alignment,
            "ballot_count": segment_ballot_counts[segment_key],
            "top_candidate_roles": top_roles,
            "actual_role_is_top_candidate": actual_role in top_roles,
            "top_candidate_alignments": top_alignments,
            "actual_alignment_is_top_candidate": (
                actual_alignment in top_alignments
            ),
            "candidate_total_log_likelihoods": dict(
                sorted(candidate_scores.items())
            ),
        })

    ballot_count = len(ballot_results)
    segment_count = len(player_segments)

    ballot_role_accuracy = (
        sum(row["actual_role_is_top_candidate"] for row in ballot_results)
        / ballot_count
        if ballot_count else None
    )
    ballot_alignment_accuracy = (
        sum(row["actual_alignment_is_top_candidate"] for row in ballot_results)
        / ballot_count
        if ballot_count else None
    )
    segment_role_accuracy = (
        sum(row["actual_role_is_top_candidate"] for row in player_segments)
        / segment_count
        if segment_count else None
    )
    segment_alignment_accuracy = (
        sum(
            row["actual_alignment_is_top_candidate"]
            for row in player_segments
        ) / segment_count
        if segment_count else None
    )

    return {
        "held_out_game_id": held_out_game_id,
        "evaluation_type": "oracle_conditioned_vote_likelihood_diagnostic",
        "oracle_information_used_for_test_rows": [
            "held-out answer-key roles to label voter and nominee",
            "training-side vote annotations to identify known-eligible voters",
        ],
        "training_game_ids": sorted(training_pairs),
        "training_vote_observation_count": len(training_observations),
        "test_vote_observation_count": ballot_count,
        "test_player_role_segment_count": segment_count,
        "test_annotation_warnings": test_annotations.get("warnings", []),
        "metrics": {
            "ballot_role_top_accuracy": ballot_role_accuracy,
            "ballot_alignment_top_accuracy": ballot_alignment_accuracy,
            "player_role_segment_top_accuracy": segment_role_accuracy,
            "player_alignment_segment_top_accuracy":
                segment_alignment_accuracy,
        },
        "player_role_segments": player_segments,
        "ballots": ballot_results,
    }


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    all_pairs = load_all_game_pairs()

    if len(all_pairs) < 2:
        raise SystemExit(
            f"Need at least 2 paired games; found {len(all_pairs)}."
        )

    fold_results = []

    for game_id in sorted(all_pairs):
        result = score_fold(game_id, all_pairs)
        fold_results.append(result)

        output_path = OUTPUT_DIR / f"{game_id}.json"
        output_path.write_text(
            json.dumps(result, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        metrics = result["metrics"]
        print(
            f"{game_id}: "
            f"training_rows={result['training_vote_observation_count']}, "
            f"test_ballots={result['test_vote_observation_count']}, "
            f"segment_role_accuracy="
            f"{metrics['player_role_segment_top_accuracy']}, "
            f"segment_alignment_accuracy="
            f"{metrics['player_alignment_segment_top_accuracy']}"
        )

    summary_path = OUTPUT_DIR / "summary.csv"
    columns = [
        "held_out_game_id",
        "training_vote_observation_count",
        "test_vote_observation_count",
        "test_player_role_segment_count",
        "ballot_role_top_accuracy",
        "ballot_alignment_top_accuracy",
        "player_role_segment_top_accuracy",
        "player_alignment_segment_top_accuracy",
    ]

    with summary_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for result in fold_results:
            metrics = result["metrics"]
            writer.writerow({
                "held_out_game_id": result["held_out_game_id"],
                "training_vote_observation_count":
                    result["training_vote_observation_count"],
                "test_vote_observation_count":
                    result["test_vote_observation_count"],
                "test_player_role_segment_count":
                    result["test_player_role_segment_count"],
                **metrics,
            })

    print(f"\nFold files: {OUTPUT_DIR.resolve()}")
    print(f"Summary:   {summary_path.resolve()}")


if __name__ == "__main__":
    main()