from records import load_public_record
from candidate_world import (
    infer_public_role_constraints,
    generate_legal_initial_worlds,
)
from roles import ROLES, get_role

public = load_public_record("game_01")
constraints, evidence = infer_public_role_constraints(public)

print(constraints)
print(evidence)

candidates = generate_legal_initial_worlds(
    player_count=len(public["player_seats"]),
    n_worlds=1000,
    seed=7,
    role_constraints=constraints,
)

assert all(candidate.initial_roles[9] == "Virgin" for candidate in candidates)
assert all(
    candidate.initial_roles[7] == "Spy"
    or candidate.initial_roles[7] in {
        role.name for role in ROLES
        if role.character_type.value == "Townsfolk"
    }
    for candidate in candidates
)