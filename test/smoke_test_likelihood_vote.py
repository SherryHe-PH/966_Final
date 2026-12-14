from pathlib import Path

from records import load_all_game_pairs
from likelihood import collect_vote_observations, VoteLikelihoodModel

games = load_all_game_pairs()
annotations_dir = Path("test") / "vote_annotations"

observations = collect_vote_observations(
    games,
    annotation_dir=annotations_dir,
)

model = VoteLikelihoodModel().fit(observations)

print("Vote observations:", len(observations))
print(
    "P(yes), Chef voting on Imp:",
    model.probability_yes(
        "Chef",
        "Imp",
        round_number=2,
    ),
)