from collections import Counter
from pathlib import Path

from records import load_all_game_pairs
from likelihood import (
    collect_report_behavior_observations,
    ReportInformationLikelihoodModel,
)

games = load_all_game_pairs()
observations = collect_report_behavior_observations(
    games,
    Path("test") / "report_pairs",
)

print("Observations:", len(observations))
print("Content relations:", Counter(
    obs.content_relation for obs in observations
))
print("Label sources:", Counter(
    obs.label_source for obs in observations
))

model = ReportInformationLikelihoodModel().fit(observations)

print(
    model.score_report(
        candidate_role="Poisoner",
        claimed_ability="Fortune Teller",
        content_relation="no_receipt_match_found",
        channel="direct",
        round_number=2,
    )
)