from records import load_all_game_pairs
from likelihood import (
    collect_nomination_observations,
    NominationLikelihoodModel,
)

games = load_all_game_pairs()

opportunities, target_observations = collect_nomination_observations(games)

model = NominationLikelihoodModel().fit(
    opportunities,
    target_observations,
)

print("Completed-day opportunities:", len(opportunities))
print("Observed nomination targets:", len(target_observations))
print(
    "P(nomination), candidate Chef, day 2:",
    model.probability_nominate(
        "Chef",
        round_number=2,
        nominated_today=True,
    ),
)