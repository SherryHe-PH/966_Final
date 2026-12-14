# run_report_loso.py
"""Leave-one-game-out evaluation for the report-information model.

Reads report-pair training data from:
    report/game_XX_report_pairs.json

Writes held-out fold results to:
    test/report_loso/game_XX.json
    test/report_loso/summary.csv

This is an oracle-conditioned diagnostic: held-out answer-key-derived
content-relation labels are used for evaluation, not model fitting.
"""

from __future__ import annotations

import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from records import load_all_game_pairs
from likelihood import (
    ReportInformationLikelihoodModel,
    collect_report_behavior_observations,
)
from roles import ROLES, get_role


ROOT = Path(__file__).resolve().parent

# Existing report-pair inputs; read only.
REPORT_PAIR_DIR = ROOT / "test" / "report_pairs"

# New evaluation outputs.
OUTPUT_DIR = ROOT / "test" / "report_loso"

EPSILON = 1e-12


def role_alignment(role_name: str) -> str:
    return "evil" if get_role(role_name).is_evil else "good"


def rank_scores(scores: dict[str, float]) -> tuple[list[str], dict[str, int]]:
    """Return tied top candidates and each candidate's rank."""
    best_score = max(scores.values())

    top_roles = sorted(
        role
        for role, score in scores.items()
        if math.isclose(
            score,
            best_score,
            rel_tol=0.0,
            abs_tol=EPSILON,
        )
    )

    ranks = {
        role: 1 + sum(
            other_score > score + EPSILON
            for other_score in scores.values()
        )
        for role, score in scores.items()
    }

    return top_roles, ranks


def alignments_of(candidate_roles: list[str]) -> list[str]:
    return sorted({
        role_alignment(role)
        for role in candidate_roles
    })


def role_at_report(
    answer_key: dict[str, Any],
    reporter: int,
    event: dict[str, Any],
) -> str:
    """Get the reporter's actual role at the event, including role changes."""
    initial_roles = answer_key.get("initial_roles", {})
    player_info = initial_roles.get(reporter)

    if player_info is None:
        player_info = initial_roles.get(str(reporter))

    if not isinstance(player_info, dict) or not player_info.get("actual_role"):
        raise ValueError(
            f"{answer_key.get('game_id')}: no initial role recorded "
            f"for reporter {reporter}."
        )

    role_name = player_info["actual_role"]
    event_time = (
        int(event.get("round_number", 1)),
        0 if event.get("phase", "day") == "day" else 1,
    )

    changes = sorted(
        (
            change
            for change in answer_key.get("role_changes", [])
            if int(change["player"]) == reporter
        ),
        key=lambda change: (
            int(change["round_number"]),
            0 if change["phase"] == "day" else 1,
        ),
    )

    for change in changes:
        change_time = (
            int(change["round_number"]),
            0 if change["phase"] == "day" else 1,
        )
        if change_time <= event_time:
            role_name = change["to_role"]

    return get_role(role_name).name


def evaluate_fold(
    held_out_game_id: str,
    all_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
) -> dict[str, Any]:
    """Fit on all games except one; evaluate reports in the held-out game."""
    training_pairs = {
        game_id: pair
        for game_id, pair in all_pairs.items()
        if game_id != held_out_game_id
    }

    test_public, test_answer_key = all_pairs[held_out_game_id]

    # Fit using training games only.
    training_observations = collect_report_behavior_observations(
        training_pairs,
        REPORT_PAIR_DIR,
    )
    model = ReportInformationLikelihoodModel().fit(training_observations)

    # Held-out observations and their labels are used only for evaluation.
    test_observations = collect_report_behavior_observations(
        {held_out_game_id: all_pairs[held_out_game_id]},
        REPORT_PAIR_DIR,
    )

    events_by_id = {
        int(event["event_id"]): event
        for event in test_public.get("events", [])
        if event.get("event_id") is not None
    }

    report_results: list[dict[str, Any]] = []

    # Aggregate each reporter's report scores within their actual role.
    segment_scores: dict[tuple[int, str], dict[str, float]] = defaultdict(
        lambda: defaultdict(float)
    )
    segment_report_counts: Counter[tuple[int, str]] = Counter()

    for observation in test_observations:
        event = events_by_id.get(observation.event_id)
        if event is None:
            continue

        actual_role = role_at_report(
            test_answer_key,
            observation.reporter,
            event,
        )
        actual_team = role_alignment(actual_role)
        round_number = int(event.get("round_number", 1))

        candidate_scores: dict[str, float] = {}

        for candidate in ROLES:
            components = model.score_report(
                candidate_role=candidate.name,
                claimed_ability=observation.claimed_ability,
                content_relation=observation.content_relation,
                channel=observation.channel,
                round_number=round_number,
            )
            candidate_scores[candidate.name] = components[
                "total_log_likelihood"
            ]

        top_roles, ranks = rank_scores(candidate_scores)
        top_teams = alignments_of(top_roles)

        report_results.append({
            "event_id": observation.event_id,
            "reporter": observation.reporter,
            "round_number": round_number,
            "ability": observation.claimed_ability,
            "channel": observation.channel,
            "content_relation": observation.content_relation,
            "label_source": observation.label_source,
            "actual_role": actual_role,
            "actual_alignment": actual_team,
            "predicted_top_roles": top_roles,
            "actual_role_rank": ranks[actual_role],
            "actual_role_is_top_candidate": actual_role in top_roles,
            "top_candidate_alignments": top_teams,
            "actual_alignment_is_top_candidate": actual_team in top_teams,
            "candidate_log_likelihoods": dict(
                sorted(candidate_scores.items())
            ),
        })

        segment_key = (observation.reporter, actual_role)
        segment_report_counts[segment_key] += 1

        for candidate_role, score in candidate_scores.items():
            segment_scores[segment_key][candidate_role] += score

    reporter_segments: list[dict[str, Any]] = []

    for segment_key in sorted(segment_scores):
        reporter, actual_role = segment_key
        scores = dict(segment_scores[segment_key])
        top_roles, ranks = rank_scores(scores)
        top_teams = alignments_of(top_roles)
        actual_team = role_alignment(actual_role)

        reporter_segments.append({
            "reporter": reporter,
            "actual_role": actual_role,
            "actual_alignment": actual_team,
            "report_count": segment_report_counts[segment_key],
            "predicted_top_roles": top_roles,
            "actual_role_rank": ranks[actual_role],
            "actual_role_is_top_candidate": actual_role in top_roles,
            "top_candidate_alignments": top_teams,
            "actual_alignment_is_top_candidate": actual_team in top_teams,
            "candidate_total_log_likelihoods": dict(
                sorted(scores.items())
            ),
        })

    def accuracy(rows: list[dict[str, Any]], key: str) -> float | None:
        if not rows:
            return None
        return sum(bool(row[key]) for row in rows) / len(rows)

    def mean_actual_role_rank(
        rows: list[dict[str, Any]],
    ) -> float | None:
        if not rows:
            return None
        return sum(
            row["actual_role_rank"] for row in rows
        ) / len(rows)

    return {
        "held_out_game_id": held_out_game_id,
        "evaluation_type": (
            "Oracle-conditioned diagnostic. Held-out answer-key-derived "
            "content-relation labels are used for evaluation only."
        ),
        "report_pair_input_directory": str(REPORT_PAIR_DIR),
        "training_game_ids": sorted(training_pairs),
        "training_report_observation_count": len(training_observations),
        "test_report_observation_count": len(report_results),
        "test_label_source_counts": dict(Counter(
            row["label_source"] for row in report_results
        )),
        "test_content_relation_counts": dict(Counter(
            row["content_relation"] for row in report_results
        )),
        "metrics": {
            "report_actual_role_top_accuracy": accuracy(
                report_results,
                "actual_role_is_top_candidate",
            ),
            "report_alignment_top_accuracy": accuracy(
                report_results,
                "actual_alignment_is_top_candidate",
            ),
            "report_mean_rank_of_actual_role":
                mean_actual_role_rank(report_results),
            "reporter_role_segment_count": len(reporter_segments),
            "segment_actual_role_top_accuracy": accuracy(
                reporter_segments,
                "actual_role_is_top_candidate",
            ),
            "segment_alignment_top_accuracy": accuracy(
                reporter_segments,
                "actual_alignment_is_top_candidate",
            ),
            "segment_mean_rank_of_actual_role":
                mean_actual_role_rank(reporter_segments),
        },
        "report_results": report_results,
        "reporter_role_segments": reporter_segments,
    }


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    all_pairs = load_all_game_pairs()

    if len(all_pairs) < 2:
        raise SystemExit(
            f"Need at least 2 game pairs; found {len(all_pairs)}."
        )

    fold_results: list[dict[str, Any]] = []

    for game_id in sorted(all_pairs):
        result = evaluate_fold(game_id, all_pairs)
        fold_results.append(result)

        output_path = OUTPUT_DIR / f"{game_id}.json"
        output_path.write_text(
            json.dumps(result, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        metrics = result["metrics"]
        print(
            f"{game_id}: "
            f"train_reports={result['training_report_observation_count']}, "
            f"test_reports={result['test_report_observation_count']}, "
            f"report_alignment="
            f"{metrics['report_alignment_top_accuracy']}, "
            f"segment_alignment="
            f"{metrics['segment_alignment_top_accuracy']}"
        )

    summary_path = OUTPUT_DIR / "summary.csv"
    columns = [
        "held_out_game_id",
        "training_report_observation_count",
        "test_report_observation_count",
        "matched_label_count",
        "assumed_ambiguous_label_count",
        "unmatched_no_receipt_label_count",
        "report_actual_role_top_accuracy",
        "report_alignment_top_accuracy",
        "report_mean_rank_of_actual_role",
        "reporter_role_segment_count",
        "segment_actual_role_top_accuracy",
        "segment_alignment_top_accuracy",
        "segment_mean_rank_of_actual_role",
    ]

    with summary_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for result in fold_results:
            source_counts = result["test_label_source_counts"]
            metrics = result["metrics"]

            writer.writerow({
                "held_out_game_id": result["held_out_game_id"],
                "training_report_observation_count":
                    result["training_report_observation_count"],
                "test_report_observation_count":
                    result["test_report_observation_count"],
                "matched_label_count":
                    source_counts.get("compared_or_diagnostic", 0),
                "assumed_ambiguous_label_count":
                    source_counts.get("assumed_ambiguous_true", 0),
                "unmatched_no_receipt_label_count":
                    source_counts.get("unmatched_no_receipt_match", 0),
                **metrics,
            })

    print(f"\nEvaluation results: {OUTPUT_DIR.resolve()}")
    print(f"Summary CSV:       {summary_path.resolve()}")


if __name__ == "__main__":
    main()