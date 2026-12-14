from records import load_public_record
from candidate_world import generate_legal_initial_worlds

public = load_public_record("game_20")

candidates = generate_legal_initial_worlds(
    player_count=len(public["player_seats"]),
    n_worlds=3,
    seed=7,
)

for candidate in candidates:
    print(candidate.candidate_id)
    print(candidate.initial_roles)
    print(candidate.drunk_beliefs)
    print(candidate.validate())