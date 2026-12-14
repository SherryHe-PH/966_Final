# setup.py
"""Trouble Brewing setup counts, validation, and random role assignment."""

import random

from roles import CharacterType, ROLES


# Standard Trouble Brewing counts, excluding Travellers.
# Each row must sum to its player count.
BASE_COUNTS = {
    5:  {"Townsfolk": 3, "Outsider": 0, "Minion": 1, "Demon": 1},
    6:  {"Townsfolk": 3, "Outsider": 1, "Minion": 1, "Demon": 1},
    7:  {"Townsfolk": 5, "Outsider": 0, "Minion": 1, "Demon": 1},
    8:  {"Townsfolk": 5, "Outsider": 1, "Minion": 1, "Demon": 1},
    9:  {"Townsfolk": 5, "Outsider": 2, "Minion": 1, "Demon": 1},
    10: {"Townsfolk": 7, "Outsider": 0, "Minion": 2, "Demon": 1},
    11: {"Townsfolk": 7, "Outsider": 1, "Minion": 2, "Demon": 1},
    12: {"Townsfolk": 7, "Outsider": 2, "Minion": 2, "Demon": 1},
    13: {"Townsfolk": 9, "Outsider": 0, "Minion": 3, "Demon": 1},
    14: {"Townsfolk": 9, "Outsider": 1, "Minion": 3, "Demon": 1},
    15: {"Townsfolk": 9, "Outsider": 2, "Minion": 3, "Demon": 1},
}


def _category_name(role):
    """Return a role's category as a string, such as 'Townsfolk'."""
    category = role.character_type

    # Supports either an Enum category or a plain string.
    if hasattr(category, "value"):
        return category.value
    return str(category)


ROLES_BY_NAME = {role.name: role for role in ROLES}

ROLES_BY_CATEGORY = {
    category: [
        role for role in ROLES
        if _category_name(role) == category
    ]
    for category in ("Townsfolk", "Outsider", "Minion", "Demon")
}


def counts_for_game(player_count, minion_roles=()):
    """
    Return the required character-category counts.

    Pass the selected Minion roles so Baron setup changes can be applied.
    """
    if player_count not in BASE_COUNTS:
        raise ValueError(
            "This starter setup supports 5–15 players and no Travellers."
        )

    counts = BASE_COUNTS[player_count].copy()

    if "Baron" in minion_roles:
        if counts["Townsfolk"] < 2:
            raise ValueError("Cannot apply Baron: fewer than 2 Townsfolk.")
        counts["Townsfolk"] -= 2
        counts["Outsider"] += 2

    return counts


def validate_roles(player_count, role_names):
    """
    Check whether a list of actual characters forms a legal TB setup.

    `role_names` should contain actual starting characters, not a Drunk's
    believed Townsfolk character.
    """
    if len(role_names) != player_count:
        return False, (
            f"Expected {player_count} roles, got {len(role_names)}."
        )

    if len(set(role_names)) != len(role_names):
        return False, "A character appears more than once."

    unknown = [name for name in role_names if name not in ROLES_BY_NAME]
    if unknown:
        return False, f"Unknown Trouble Brewing roles: {unknown}"

    minion_roles = [
        name for name in role_names
        if _category_name(ROLES_BY_NAME[name]) == "Minion"
    ]

    try:
        expected = counts_for_game(player_count, minion_roles)
    except ValueError as exc:
        return False, str(exc)

    actual = {category: 0 for category in expected}
    for name in role_names:
        actual[_category_name(ROLES_BY_NAME[name])] += 1

    if actual != expected:
        return False, (
            f"Wrong role counts. Expected {expected}; got {actual}."
        )

    if role_names.count("Imp") != 1:
        return False, "Trouble Brewing requires exactly one Imp."

    return True, "Valid Trouble Brewing setup."


def validate_initial_roles(player_count, initial_roles):
    """
    Validate the answer-key-style initial_roles mapping.

    Example:
        {
            1: {"actual_role": "Drunk",
                "believed_character": "Chef"},
            2: {"actual_role": "Imp"},
            ...
        }
    """
    role_names = []
    for player_info in initial_roles.values():
        role_names.append(player_info["actual_role"])

    valid, message = validate_roles(player_count, role_names)
    if not valid:
        return valid, message

    # If a Drunk is present, their believed character must be a Townsfolk
    # character not actually assigned to another player.
    for player_info in initial_roles.values():
        if player_info["actual_role"] != "Drunk":
            continue

        believed = player_info.get("believed_character")
        if not believed:
            return False, "Drunk is missing believed_character."

        role = ROLES_BY_NAME.get(believed)
        if role is None or _category_name(role) != "Townsfolk":
            return False, (
                f"Drunk's believed character must be a Townsfolk role: "
                f"{believed!r}."
            )

        if believed in role_names:
            return False, (
                f"Drunk believes they are {believed}, but that character is "
                "also assigned as an actual role."
            )

    return True, "Valid Trouble Brewing setup."


def generate_setup(player_count, seed=None):
    """
    Generate a random valid starting setup.

    Returns a dictionary with `setup_counts` and `initial_roles`, suitable
    as the starting role portion of a hidden answer key.
    """
    if player_count not in BASE_COUNTS:
        raise ValueError(
            "This starter setup supports 5–15 players and no Travellers."
        )

    rng = random.Random(seed)
    base = BASE_COUNTS[player_count]

    # Select Minions first because Baron changes the Townsfolk/Outsider counts.
    minion_roles = rng.sample(
        ROLES_BY_CATEGORY["Minion"],
        k=base["Minion"],
    )
    selected_minion_names = [role.name for role in minion_roles]
    counts = counts_for_game(player_count, selected_minion_names)

    townsfolk_roles = rng.sample(
        ROLES_BY_CATEGORY["Townsfolk"],
        k=counts["Townsfolk"],
    )
    outsider_roles = rng.sample(
        ROLES_BY_CATEGORY["Outsider"],
        k=counts["Outsider"],
    )

    # Trouble Brewing has one Demon character: Imp.
    demon_role = ROLES_BY_NAME["Imp"]

    selected_roles = (
        townsfolk_roles
        + outsider_roles
        + minion_roles
        + [demon_role]
    )
    rng.shuffle(selected_roles)

    initial_roles = {
        seat: {"actual_role": role.name}
        for seat, role in enumerate(selected_roles, start=1)
    }

    # The Drunk is an Outsider but believes they are a Townsfolk.
    drunk_seat = next(
        (
            seat for seat, info in initial_roles.items()
            if info["actual_role"] == "Drunk"
        ),
        None,
    )

    if drunk_seat is not None:
        actual_townsfolk = {
            info["actual_role"]
            for info in initial_roles.values()
            if _category_name(ROLES_BY_NAME[info["actual_role"]])
            == "Townsfolk"
        }
        possible_beliefs = [
            role.name
            for role in ROLES_BY_CATEGORY["Townsfolk"]
            if role.name not in actual_townsfolk
        ]

        if not possible_beliefs:
            raise RuntimeError(
                "Could not find an out-of-play Townsfolk character "
                "for the Drunk to believe they are."
            )

        initial_roles[drunk_seat]["believed_character"] = rng.choice(
            possible_beliefs
        )

    valid, message = validate_initial_roles(player_count, initial_roles)
    if not valid:
        raise RuntimeError(f"Generated invalid setup: {message}")

    return {
        "player_count": player_count,
        "setup_counts": counts,
        "initial_roles": initial_roles,
    }


if __name__ == "__main__":
    setup = generate_setup(player_count=12, seed=7)
    print(setup)