from records import load_game_pair
from likelihood import (
    ClaimSequenceLikelihoodModel,
    collect_sequence_claim_observations,
    explain_claim_sequence
)

train_public, train_answer = load_game_pair("game_19")
test_public, _test_answer_key = load_game_pair("game_20")

training_observations = collect_sequence_claim_observations({
    "game_19": (train_public, train_answer)
})

model = ClaimSequenceLikelihoodModel().fit(training_observations)

player = 2
claims = [
    event for event in test_public["events"]
    if event.get("kind") == "claim" and event.get("actor") == player
]

scores = model.candidate_log_likelihoods(claims)

for role, score in sorted(scores.items(), key=lambda item: item[1], reverse=True):
    print(f"{role:16} {score:.3f}")

print("Poisoner:")
explain_claim_sequence(model, "Poisoner", claims)

print("\nFortune Teller:")
explain_claim_sequence(model, "Fortune Teller", claims)