# test_report_fidelity_loso.py
"""Leave-one-game-out diagnostic for report-fidelity likelihood.

Reads:
    test/report_pairs/game_XX_report_pairs.json

Writes:
    test/report_fidelity_loso/game_XX.json
    test/report_fidelity_loso/summary.csv

The held-out answer-key-derived actual role and report-fidelity label are
used only for diagnostic evaluation, not for fitting that fold's model.
This is an oracle-conditioned diagnostic, not public-only inference.
"""

from __future__ import annotations

import csv
import json
import math
from collections import Counter
from pathlib import Path
from typing import Any

from records import load_all_game_pairs
from likelihood import (
    ReportFidelityLikelihoodModel,
    collect_report_fidelity_observations,
)


ROOT = Path(__file__).resolve().parent
REPORT_PAIR_DIR = ROOT / "test" / "report_pairs"
OUTPUT_DIR = ROOT / "test" / "report_fidelity_loso"

EPSILON = 1e-12
ASSUMED_LABEL_SOURCE = "assumed_ambiguous_true"


def _model_round_number(day_bucket: str) -> int:
    """Convert the stored coarse bucket back to a representative day.

    The model immediately reduces round_number back to this same bucket.
    """
    return 1 if day_bucket == "day_1" else 2


def _binary_metrics(
    observations: list[Any],
    model: ReportFidelityLikelihoodModel,
    *,
    baseline_rate: float,
) -> dict[str, Any]:
    """Score predictions of whether a report matches its receipt."""
    if not observations:
        return {
            "n": 0,
            "brier_score": None,
            "log_loss": None,
            "accuracy_at_0_5": None,
            "baseline_brier_score": None,
            "baseline_log_loss": None,
            "mean_predicted_fidelity": None,
            "observed_fidelity_rate": None,
        }

    probabilities: list[float] = []
    labels: list[int] = []

    for obs in observations:
        probability = model.probability_faithful(
            candidate_role=obs.actual_role,
            ability=obs.ability,
            channel=obs.channel,
            round_number=_model_round_number(obs.day_bucket),
        )
        probabilities.append(min(max(probability, EPSILON), 1 - EPSILON))
        labels.append(int(obs.faithful))

    brier = sum(
        (probability - label) ** 2
        for probability, label in zip(probabilities, labels)
    ) / len(labels)

    log_loss = sum(
        -(
            label * math.log(probability)
            + (1 - label) * math.log(1 - probability)
        )
        for probability, label in zip(probabilities, labels)
    ) / len(labels)

    baseline_rate = min(max(baseline_rate, EPSILON), 1 - EPSILON)
    baseline_brier = sum(
        (baseline_rate - label) ** 2
        for label in labels
    ) / len(labels)

    baseline_log_loss = sum(
        -(
            label * math.log(baseline_rate)
            + (1 - label) * math.log(1 - baseline_rate)
        )
        for label in labels
    ) / len(labels)

    return {
        "n": len(labels),
        "brier_score": brier,
        "log_loss": log_loss,
        "accuracy_at_0_5": sum(
            int(probability >= 0.5) == label
            for probability, label in zip(probabilities, labels)
        ) / len(labels),
        "baseline_brier_score": baseline_brier,
        "baseline_log_loss": baseline_log_loss,
        "mean_predicted_fidelity": sum(probabilities) / len(probabilities),
        "observed_fidelity_rate": sum(labels) / len(labels),
    }


def _prevalence(observations: list[Any]) -> float:
    """Smoothed training-fold fidelity rate for the simple baseline."""
    if not observations:
        return 0.5

    faithful = sum(bool(obs.faithful) for obs in observations)
    # Beta(1, 1) smoothing avoids a baseline of exactly 0 or 1.
    return (faithful + 1) / (len(observations) + 2)


def evaluate_fold(
    held_out_game_id: str,
    all_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
) -> dict[str, Any]:
    """Train on the other games and evaluate one held-out game's reports."""
    training_pairs = {
        game_id: pair
        for game_id, pair in all_pairs.items()
        if game_id != held_out_game_id
    }
    held_out_pair = {
        held_out_game_id: all_pairs[held_out_game_id]
    }

    # Training observations are built from the 19 training games only.
    train_all = collect_report_fidelity_observations(
        training_pairs,
        REPORT_PAIR_DIR,
    )

    # Held-out observations are created only for evaluation.
    test_all = collect_report_fidelity_observations(
        held_out_pair,
        REPORT_PAIR_DIR,
    )

    # Sensitivity subset: verified/compared training labels, excluding
    # reports labeled faithful only because they were ambiguous.
    train_confirmed = [
        obs for obs in train_all
        if obs.label_source != ASSUMED_LABEL_SOURCE
    ]
    test_confirmed = [
        obs for obs in test_all
        if obs.label_source != ASSUMED_LABEL_SOURCE
    ]

    # Model A: train with the project's ambiguous-as-faithful assumption.
    all_label_model = ReportFidelityLikelihoodModel().fit(train_all)
    all_train_rate = _prevalence(train_all)

    all_label_metrics = _binary_metrics(
        test_all,
        all_label_model,
        baseline_rate=all_train_rate,
    )
    all_model_confirmed_metrics = _binary_metrics(
        test_confirmed,
        all_label_model,
        baseline_rate=all_train_rate,
    )

    # Model B: train only on matched/compared reports.
    # Evaluate only on the held-out matched/compared subset.
    confirmed_only_model = ReportFidelityLikelihoodModel().fit(
        train_confirmed
    )
    confirmed_train_rate = _prevalence(train_confirmed)

    confirmed_only_metrics = _binary_metrics(
        test_confirmed,
        confirmed_only_model,
        baseline_rate=confirmed_train_rate,
    )

    return {
        "held_out_game_id": held_out_game_id,
        "evaluation_type": (
            "Oracle-conditioned report-fidelity diagnostic: held-out "
            "answer-key role and receipt-comparison labels are used only "
            "for evaluation."
        ),
        "report_pair_input_directory": str(REPORT_PAIR_DIR),
        "training_game_ids": sorted(training_pairs),
        "counts": {
            "training_all_labels": len(train_all),
            "training_compared_labels": len(train_confirmed),
            "training_assumed_ambiguous_labels": sum(
                obs.label_source == ASSUMED_LABEL_SOURCE
                for obs in train_all
            ),
            "test_all_labels": len(test_all),
            "test_compared_labels": len(test_confirmed),
            "test_assumed_ambiguous_labels": sum(
                obs.label_source == ASSUMED_LABEL_SOURCE
                for obs in test_all
            ),
            "test_label_sources": dict(Counter(
                obs.label_source for obs in test_all
            )),
            "test_outcomes": {
                "faithful": sum(bool(obs.faithful) for obs in test_all),
                "not_faithful": sum(not obs.faithful for obs in test_all),
            },
        },
        "metrics": {
            "all_training_labels__all_test_labels": all_label_metrics,
            "all_training_labels__compared_test_only":
                all_model_confirmed_metrics,
            "compared_training_labels__compared_test_only":
                confirmed_only_metrics,
        },
    }


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    all_pairs = load_all_game_pairs()

    if len(all_pairs) < 2:
        raise SystemExit(
            f"Need at least two game pairs; found {len(all_pairs)}."
        )

    folds = []

    for game_id in sorted(all_pairs):
        result = evaluate_fold(game_id, all_pairs)
        folds.append(result)

        output_path = OUTPUT_DIR / f"{game_id}.json"
        output_path.write_text(
            json.dumps(result, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        metrics = result["metrics"]
        all_test = metrics["all_training_labels__all_test_labels"]
        confirmed_test = metrics[
            "compared_training_labels__compared_test_only"
        ]

        print(
            f"{game_id}: test_n={all_test['n']}, "
            f"all-label Brier={all_test['brier_score']}, "
            f"all-label baseline={all_test['baseline_brier_score']}, "
            f"confirmed-only Brier={confirmed_test['brier_score']}"
        )

    summary_path = OUTPUT_DIR / "summary.csv"
    columns = [
        "held_out_game_id",
        "training_all_labels",
        "training_compared_labels",
        "training_assumed_ambiguous_labels",
        "test_all_labels",
        "test_compared_labels",
        "test_assumed_ambiguous_labels",
        "all_test_brier",
        "all_test_baseline_brier",
        "all_test_log_loss",
        "all_test_baseline_log_loss",
        "compared_test_brier_all_label_training",
        "compared_test_brier_confirmed_only_training",
        "compared_test_baseline_brier",
    ]

    with summary_path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()

        for fold in folds:
            counts = fold["counts"]
            metrics = fold["metrics"]

            all_test = metrics["all_training_labels__all_test_labels"]
            all_model_confirmed = metrics[
                "all_training_labels__compared_test_only"
            ]
            confirmed_only = metrics[
                "compared_training_labels__compared_test_only"
            ]

            writer.writerow({
                "held_out_game_id": fold["held_out_game_id"],
                "training_all_labels": counts["training_all_labels"],
                "training_compared_labels": counts["training_compared_labels"],
                "training_assumed_ambiguous_labels":
                    counts["training_assumed_ambiguous_labels"],
                "test_all_labels": counts["test_all_labels"],
                "test_compared_labels": counts["test_compared_labels"],
                "test_assumed_ambiguous_labels":
                    counts["test_assumed_ambiguous_labels"],
                "all_test_brier": all_test["brier_score"],
                "all_test_baseline_brier":
                    all_test["baseline_brier_score"],
                "all_test_log_loss": all_test["log_loss"],
                "all_test_baseline_log_loss":
                    all_test["baseline_log_loss"],
                "compared_test_brier_all_label_training":
                    all_model_confirmed["brier_score"],
                "compared_test_brier_confirmed_only_training":
                    confirmed_only["brier_score"],
                "compared_test_baseline_brier":
                    confirmed_only["baseline_brier_score"],
            })

    print(f"\nFold results: {OUTPUT_DIR.resolve()}")
    print(f"Summary CSV:  {summary_path.resolve()}")
    print(
        "\nLower Brier score/log loss is better. "
        "These are oracle-conditioned fidelity diagnostics, not "
        "public-only alignment accuracy."
    )


if __name__ == "__main__":
    main()