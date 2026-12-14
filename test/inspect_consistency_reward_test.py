import json
from pathlib import Path

RESULTS_DIR = Path("test") / "consistency_ablation"
REWARDS = ("0.0", "0.25", "0.5")

for path in sorted(RESULTS_DIR.glob("game_*.json")):
    data = json.loads(path.read_text(encoding="utf-8"))
    ablation = data["reward_ablation"]

    print(f"\n{data['held_out_game_id']}")

    top_ids = []

    for reward in REWARDS:
        metrics = ablation[reward]
        top_ids.append(metrics["top_candidate_id"])
        checks = metrics["top_information_counts"]

        print(
            f"  reward={reward:>4}: "
            f"id={metrics['top_candidate_id']}, "
            f"score={metrics['top_total_score']:.3f}, "
            f"consistent={checks['consistent']}, "
            f"inconsistent={checks['inconsistent']}, "
            f"unknown={checks['unknown']}"
        )

    print("  Same top candidate at all rewards:", len(set(top_ids)) == 1)