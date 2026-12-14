# make_results_figures.py
"""Create results figures from the experiment outputs described in the paper.

Expected inputs:
    test/last_claim_ablation/summary.csv
    test/memo_claim_ablation/summary.csv
    test/consistency_ablation/summary.csv
    test/information_consistency_audit/game_XX.json
    test/last_claim_pattern/claim_match_summary.json

Writes:
    test/figures/figure1_candidate_ablation.png
    test/figures/figure2_information_coverage.png
    test/figures/figure3_last_claim_pattern.png

The script uses Matplotlib and Python's standard library.
"""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt

from records import load_all_game_pairs
from roles import get_role


ROOT = Path(__file__).resolve().parent
TEST_DIR = ROOT / "test"
FIGURE_DIR = TEST_DIR / "figures"


# ------------------------- General utilities -------------------------


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        print(f"WARNING: CSV not found, skipping: {path}")
        return []

    with path.open("r", newline="", encoding="utf-8-sig") as file:
        return list(csv.DictReader(file))


def read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        print(f"WARNING: JSON not found, skipping: {path}")
        return None

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def as_float(value: Any) -> float | None:
    try:
        if value in ("", None, "None"):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def score_maximum(answer_key: dict[str, Any]) -> int:
    """Maximum custom score under the scoring convention used in evaluation.

    Components:
      +2 correct Outsider count
      +2 exact Minion-type multiset
      +2 per evil identity
      +2 per exact evil role
      +3 extra for the Demon
      +1 per exact good role
    """
    roles = [
        info["actual_role"]
        for info in answer_key["initial_roles"].values()
    ]

    evil_count = sum(get_role(role).is_evil for role in roles)
    good_count = len(roles) - evil_count

    return 7 + 4 * evil_count + good_count


def normalized_custom_delta(
    game_id: str,
    baseline_score: float | None,
    alternative_score: float | None,
    answer_keys: dict[str, tuple[dict[str, Any], dict[str, Any]]],
) -> float | None:
    if baseline_score is None or alternative_score is None:
        return None

    answer_key = answer_keys[game_id][1]
    maximum = score_maximum(answer_key)
    if maximum <= 0:
        return None

    return (alternative_score - baseline_score) / maximum


def setup_matplotlib() -> None:
    """Use paper-friendly defaults while allowing fallback fonts."""
    plt.rcParams.update({
        "font.family": "serif",
        "font.serif": ["Times New Roman", "Times", "DejaVu Serif"],
        "font.size": 9,
        "axes.titlesize": 10,
        "axes.labelsize": 9,
        "legend.fontsize": 8,
        "xtick.labelsize": 8,
        "ytick.labelsize": 8,
        "figure.dpi": 150,
        "savefig.dpi": 300,
        "axes.spines.top": False,
        "axes.spines.right": False,
    })


# -------------------- Figure 1: end-to-end ablation --------------------


def rows_by_game(
    rows: list[dict[str, str]],
) -> dict[str, dict[str, dict[str, str]]]:
    """Index rows as game_id -> setting -> row."""
    result: dict[str, dict[str, dict[str, str]]] = defaultdict(dict)

    for row in rows:
        game_id = row.get("held_out_game_id")
        setting = (
            row.get("sampler")
            or row.get("consistency_reward")
            or row.get("memo_weight")
            or "default"
        )
        if game_id:
            result[game_id][str(setting)] = row

    return result


def paired_deltas(
    answer_keys: dict[str, tuple[dict[str, Any], dict[str, Any]]],
) -> tuple[dict[str, list[tuple[str, float]]],
           dict[str, list[tuple[str, float]]]]:
    """Return paired alignment and normalized custom-score deltas.

    Positive delta means the alternative scored better than its within-run
    baseline.
    """
    alignment: dict[str, list[tuple[str, float]]] = {
        "Last claim vs. sequence": [],
        "Memo (0.10) vs. Memo (0)": [],
        "Consistency (0.50) vs. (0)": [],
    }
    custom: dict[str, list[tuple[str, float]]] = {
        key: [] for key in alignment
    }

    # Last-claim scorer vs. full claim-sequence scorer.
    path = TEST_DIR / "last_claim_ablation" / "summary.csv"
    for row in read_csv(path):
        game_id = row["held_out_game_id"]

        base_a = as_float(row.get("baseline_alignment_accuracy"))
        alt_a = as_float(row.get("last_claim_alignment_accuracy"))
        if base_a is not None and alt_a is not None:
            alignment["Last claim vs. sequence"].append(
                (game_id, alt_a - base_a)
            )

        delta = normalized_custom_delta(
            game_id,
            as_float(row.get("baseline_custom_score")),
            as_float(row.get("last_claim_custom_score")),
            answer_keys,
        )
        if delta is not None:
            custom["Last claim vs. sequence"].append((game_id, delta))

    # Memo ablation: compare weight 0.10 against weight 0.
    path = TEST_DIR / "memo_claim_ablation" / "summary.csv"
    memo_rows = read_csv(path)
    memo_index = rows_by_game(memo_rows)

    for game_id, settings in memo_index.items():
        base = settings.get("0.0") or settings.get("0")
        alt = settings.get("0.1") or settings.get("0.10")
        if base is None or alt is None:
            continue

        base_a = as_float(base.get("top_alignment_accuracy"))
        alt_a = as_float(alt.get("top_alignment_accuracy"))
        if base_a is not None and alt_a is not None:
            alignment["Memo (0.10) vs. Memo (0)"].append(
                (game_id, alt_a - base_a)
            )

        delta = normalized_custom_delta(
            game_id,
            as_float(base.get("custom_score")),
            as_float(alt.get("custom_score")),
            answer_keys,
        )
        if delta is not None:
            custom["Memo (0.10) vs. Memo (0)"].append((game_id, delta))

    # Consistency ablation: compare reward 0.50 against reward 0.
    path = TEST_DIR / "consistency_ablation" / "summary.csv"
    consistency_index = rows_by_game(read_csv(path))

    for game_id, settings in consistency_index.items():
        base = settings.get("0.0") or settings.get("0")
        alt = settings.get("0.5") or settings.get("0.50")
        if base is None or alt is None:
            continue

        base_a = as_float(base.get("top_alignment_accuracy"))
        alt_a = as_float(alt.get("top_alignment_accuracy"))
        if base_a is not None and alt_a is not None:
            alignment["Consistency (0.50) vs. (0)"].append(
                (game_id, alt_a - base_a)
            )

        delta = normalized_custom_delta(
            game_id,
            as_float(base.get("custom_score")),
            as_float(alt.get("custom_score")),
            answer_keys,
        )
        if delta is not None:
            custom["Consistency (0.50) vs. (0)"].append(
                (game_id, delta)
            )

    return alignment, custom


def plot_paired_delta_panel(
    ax: Any,
    data: dict[str, list[tuple[str, float]]],
    *,
    title: str,
    xlabel: str,
) -> None:
    labels = list(data)
    ax.axhline(0, color="black", linewidth=0.8, linestyle="--", alpha=0.7)

    for x, label in enumerate(labels):
        points = data[label]
        if not points:
            continue

        values = [value for _, value in points]
        # Deterministic, small horizontal spread so coincident folds remain
        # visible; it is visual jitter only.
        offsets = [
            ((index % 5) - 2) * 0.035
            for index in range(len(values))
        ]

        ax.scatter(
            [x + offset for offset in offsets],
            values,
            s=17,
            alpha=0.7,
            color="#276FBF",
            edgecolors="white",
            linewidths=0.3,
        )

        mean_value = sum(values) / len(values)
        ax.scatter(
            [x],
            [mean_value],
            marker="D",
            s=35,
            color="#D1495B",
            zorder=3,
            label="Mean" if x == 0 else None,
        )

        ax.text(
            x,
            ax.get_ylim()[0],
            f"n={len(values)}",
            ha="center",
            va="bottom",
            fontsize=7,
        )

    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=15, ha="right")
    ax.set_title(title)
    ax.set_ylabel(xlabel)
    ax.grid(axis="y", alpha=0.2)


def make_figure1(
    answer_keys: dict[str, tuple[dict[str, Any], dict[str, Any]]],
) -> None:
    alignment, custom = paired_deltas(answer_keys)

    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.8))

    plot_paired_delta_panel(
        axes[0],
        alignment,
        title="Top-candidate alignment change",
        xlabel="Alternative minus baseline accuracy",
    )
    plot_paired_delta_panel(
        axes[1],
        custom,
        title="Normalized custom-score change",
        xlabel="Alternative minus baseline score / maximum",
    )

    handles, labels = axes[0].get_legend_handles_labels()
    if handles:
        fig.legend(
            handles,
            labels,
            loc="lower center",
            bbox_to_anchor=(0.5, 0.015),
            ncol=1,
            frameon=False,
        )

    fig.suptitle(
        "Paired leave-one-game-out ablations "
        "(positive values favor the alternative)",
        fontsize=11,
        y=0.97,
    )

    # Reserve room above the plots for the title and below them for
    # rotated x-axis labels and the shared Mean legend.
    fig.subplots_adjust(
        top=0.84,
        bottom=0.27,
        wspace=0.22,
    )

    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    output = FIGURE_DIR / "figure1_candidate_ablation.png"
    fig.savefig(output, bbox_inches="tight")
    plt.close(fig)
    print(f"Wrote {output}")

# ---------------- Figure 2: information-check coverage ----------------


def load_audit_results() -> list[dict[str, Any]]:
    audit_dir = TEST_DIR / "information_consistency_audit"
    results: list[dict[str, Any]] = []

    for path in sorted(audit_dir.glob("game_*.json")):
        data = read_json(path)
        if data is None:
            continue
        results.extend(data.get("results", []))

    return results


def make_figure2() -> None:
    results = load_audit_results()
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    output = FIGURE_DIR / "figure2_information_coverage.png"

    if not results:
        summary = read_json(
            TEST_DIR
            / "information_consistency_audit"
            / "summary.json"
        )
        if summary is None:
            print("WARNING: No per-game audit results found; skipping figure 2.")
            return

        counts = summary.get("overall_status_counts", {})
        statuses = ["consistent", "inconsistent", "unknown"]
        values = [counts.get(status, 0) for status in statuses]

        fig, ax = plt.subplots(figsize=(6.0, 2.8), constrained_layout=True)
        left = 0
        colors = ["#55A868", "#C44E52", "#B8B8B8"]

        for status, value, color in zip(statuses, values, colors):
            ax.barh(["All checked reports"], [value], left=left,
                    label=f"{status} ({value})", color=color)
            left += value

        ax.set_xlabel("Number of reports")
        ax.set_title("Information-check outcomes")
        ax.legend(frameon=False, ncol=3, loc="lower center",
                  bbox_to_anchor=(0.5, -0.55))
        fig.savefig(output, bbox_inches="tight")
        plt.close(fig)
        print(f"Wrote {output}")
        return

    counts_by_ability: dict[str, Counter] = defaultdict(Counter)

    for item in results:
        ability = item.get("ability") or "Unspecified"
        status = item.get("status")
        if status in {"consistent", "inconsistent", "unknown"}:
            counts_by_ability[ability][status] += 1

    abilities = sorted(counts_by_ability)
    statuses = ["consistent", "inconsistent", "unknown"]
    colors = {
        "consistent": "#55A868",
        "inconsistent": "#C44E52",
        "unknown": "#B8B8B8",
    }

    fig_height = max(3.4, 0.32 * len(abilities) + 1.4)
    fig, ax = plt.subplots(
        figsize=(7.2, fig_height),
        constrained_layout=True,
    )

    left = [0] * len(abilities)

    for status in statuses:
        values = [
            counts_by_ability[ability][status]
            for ability in abilities
        ]
        ax.barh(
            abilities,
            values,
            left=left,
            label=status,
            color=colors[status],
        )
        left = [a + b for a, b in zip(left, values)]

    ax.set_xlabel("Number of reports across 20 games")
    ax.set_title("Information-check outcomes by ability")
    ax.legend(frameon=False, ncol=3, loc="lower center",
              bbox_to_anchor=(0.5, -0.13))
    ax.invert_yaxis()

    fig.savefig(output, bbox_inches="tight")
    plt.close(fig)
    print(f"Wrote {output}")


# ---------------------- Figure 3: last claims ----------------------


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson interval for a binomial proportion."""
    if n <= 0:
        return 0.0, 1.0

    p = successes / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = (
        z
        * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
        / denom
    )
    return max(0.0, center - half), min(1.0, center + half)


def make_figure3() -> None:
    data = read_json(
        TEST_DIR
        / "last_claim_pattern"
        / "claim_match_summary.json"
    )
    if data is None:
        print("WARNING: Last-claim summary not found; skipping figure 3.")
        return

    # Each plotted item: label, numerator, denominator.
    entries = []

    def add_entry(
        label: str,
        row: dict[str, Any] | None,
        *,
        numerator_key: str,
        denominator_key: str = "eligible_players",
    ) -> None:
        if not row:
            return
        n = int(row.get(denominator_key, 0))
        successes = int(row.get(numerator_key, 0))
        if n:
            entries.append((label, successes, n))

    add_entry(
        "Good, non-Drunk\n(one claim)",
        data.get("good_non_drunk__one_exact_claim"),
        numerator_key="last_claim_matches_actual_role",
    )
    add_entry(
        "Good, non-Drunk\n(multiple claims)",
        data.get("good_non_drunk__two_or_more_exact_claims"),
        numerator_key="last_claim_matches_actual_role",
    )
    add_entry(
        "Evil\n(one claim)",
        data.get("evil__one_exact_claim"),
        numerator_key="last_claim_matches_actual_role",
    )
    add_entry(
        "Evil\n(multiple claims)",
        data.get("evil__two_or_more_exact_claims"),
        numerator_key="last_claim_matches_actual_role",
    )
    add_entry(
        "Drunk: actual role\n(one claim)",
        data.get("drunk__one_exact_claim"),
        numerator_key="last_claim_matches_actual_role",
    )
    add_entry(
        "Drunk: actual role\n(multiple claims)",
        data.get("drunk__two_or_more_exact_claims"),
        numerator_key="last_claim_matches_actual_role",
    )

    # Add Drunk-belief bars where the summary includes comparable counts.
    for key, label in (
        ("drunk__one_exact_claim", "Drunk: believed character\n(one claim)"),
        (
            "drunk__two_or_more_exact_claims",
            "Drunk: believed character\n(multiple claims)",
        ),
    ):
        row = data.get(key)
        if not row:
            continue
        n = int(row.get("drunk_belief_comparable_players", 0))
        successes = int(row.get("last_claim_matches_believed_character", 0))
        if n:
            entries.append((label, successes, n))

    if not entries:
        print("WARNING: No usable last-claim counts; skipping figure 3.")
        return

    labels = [entry[0] for entry in entries]
    rates = [success / n for _, success, n in entries]
    lower = []
    upper = []

    for _, success, n in entries:
        lo, hi = wilson_interval(success, n)
        lower.append(rates[len(lower)] - lo)
        upper.append(hi - rates[len(upper)])

    fig_width = max(8.0, 0.55 * len(entries) + 2.0)
    fig, ax = plt.subplots(
        figsize=(fig_width, 4.3),
        constrained_layout=True,
    )

    x = list(range(len(entries)))
    ax.bar(x, rates, color="#4C78A8", alpha=0.85)
    ax.errorbar(
        x,
        rates,
        yerr=[lower, upper],
        fmt="none",
        ecolor="black",
        capsize=3,
        linewidth=1,
    )

    for index, (_, success, n) in enumerate(entries):
        ax.text(
            index,
            min(rates[index] + upper[index] + 0.035, 1.07),
            f"{success}/{n}",
            ha="center",
            va="bottom",
            fontsize=7,
        )

    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=25, ha="right")
    ax.set_ylim(0, 1.16)
    ax.set_ylabel("Fraction whose last claim matches")
    ax.set_title("Last exact direct claim by player group")
    ax.grid(axis="y", alpha=0.2)

    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    output = FIGURE_DIR / "figure3_last_claim_pattern.png"
    fig.savefig(output, bbox_inches="tight")
    plt.close(fig)
    print(f"Wrote {output}")


def main() -> None:
    setup_matplotlib()
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)

    # Load answer keys only to normalize custom scores for the paired
    # end-to-end figure. They do not determine the candidate rankings.
    answer_keys = load_all_game_pairs()

    make_figure1(answer_keys)
    make_figure2()
    make_figure3()

    print(f"\nFigures saved in: {FIGURE_DIR.resolve()}")


if __name__ == "__main__":
    main()