# roles.py
"""Trouble Brewing character definitions.

This module is a character catalog. It does not implement game mechanics.
"""

from dataclasses import dataclass
from enum import Enum


class CharacterType(str, Enum):
    TOWNSFOLK = "Townsfolk"
    OUTSIDER = "Outsider"
    MINION = "Minion"
    DEMON = "Demon"


class Alignment(str, Enum):
    GOOD = "good"
    EVIL = "evil"


@dataclass(frozen=True)
class Role:
    """Static definition of a character."""

    name: str
    character_type: CharacterType
    ability_summary: str

    @property
    def alignment(self) -> Alignment:
        """Return the character's usual alignment."""
        if self.character_type in {
            CharacterType.MINION,
            CharacterType.DEMON,
        }:
            return Alignment.EVIL
        return Alignment.GOOD

    @property
    def is_evil(self) -> bool:
        return self.alignment == Alignment.EVIL


# ---------------------------------------------------------------------
# Trouble Brewing characters
# ---------------------------------------------------------------------

ROLES: tuple[Role, ...] = (
    # Townsfolk
    Role(
        "Washerwoman",
        CharacterType.TOWNSFOLK,
        "On the first night, learns that one of two players is a particular "
        "Townsfolk.",
    ),
    Role(
        "Librarian",
        CharacterType.TOWNSFOLK,
        "On the first night, learns that one of two players is a particular "
        "Outsider, or that no Outsider is in play.",
    ),
    Role(
        "Investigator",
        CharacterType.TOWNSFOLK,
        "On the first night, learns that one of two players is a particular "
        "Minion.",
    ),
    Role(
        "Chef",
        CharacterType.TOWNSFOLK,
        "On the first night, learns how many pairs of evil players are "
        "neighbors.",
    ),
    Role(
        "Empath",
        CharacterType.TOWNSFOLK,
        "Each night, learns how many of their two living neighbors are evil.",
    ),
    Role(
        "Fortune Teller",
        CharacterType.TOWNSFOLK,
        "Each night, chooses two players and learns whether either registers "
        "as the Demon. One good player may register as the Demon.",
    ),
    Role(
        "Undertaker",
        CharacterType.TOWNSFOLK,
        "Each night, learns the character of the player executed that day.",
    ),
    Role(
        "Monk",
        CharacterType.TOWNSFOLK,
        "Each night except the first, chooses a player to protect from the "
        "Demon's attack.",
    ),
    Role(
        "Ravenkeeper",
        CharacterType.TOWNSFOLK,
        "If killed at night, chooses a player and learns their character.",
    ),
    Role(
        "Virgin",
        CharacterType.TOWNSFOLK,
        "The first time nominated, may cause a Townsfolk nominator to be "
        "executed immediately.",
    ),
    Role(
        "Slayer",
        CharacterType.TOWNSFOLK,
        "Once per game during the day, may publicly choose a player; choosing "
        "the Demon can kill them.",
    ),
    Role(
        "Soldier",
        CharacterType.TOWNSFOLK,
        "The Demon cannot kill this player.",
    ),
    Role(
        "Mayor",
        CharacterType.TOWNSFOLK,
        "If alive with only two other players and no execution occurs that "
        "day, good may win. A night attack may have a different outcome.",
    ),

    # Outsiders
    Role(
        "Butler",
        CharacterType.OUTSIDER,
        "Each night, chooses a player as their master; may vote only when "
        "that master votes.",
    ),
    Role(
        "Drunk",
        CharacterType.OUTSIDER,
        "Thinks they are a Townsfolk character, but do not have that "
        "character's ability and may receive unreliable information.",
    ),
    Role(
        "Recluse",
        CharacterType.OUTSIDER,
        "May register as evil and/or as a different character to abilities "
        "that detect alignment or character.",
    ),
    Role(
        "Saint",
        CharacterType.OUTSIDER,
        "If executed, evil wins.",
    ),

    # Minions
    Role(
        "Poisoner",
        CharacterType.MINION,
        "Each night, chooses a player; that player's ability does not work "
        "properly that night.",
    ),
    Role(
        "Spy",
        CharacterType.MINION,
        "Each night, sees the Grimoire and may register as good and/or as a "
        "different character to abilities.",
    ),
    Role(
        "Baron",
        CharacterType.MINION,
        "During setup, adds two Outsiders and removes two Townsfolk.",
    ),
    Role(
        "Scarlet Woman",
        CharacterType.MINION,
        "May become the Demon when the Demon dies, if enough players remain "
        "alive.",
    ),

    # Demon
    Role(
        "Imp",
        CharacterType.DEMON,
        "Each night, chooses a player to kill. If the Imp kills themself, a "
        "Minion may become the new Imp.",
    ),
)


# ---------------------------------------------------------------------
# Lookups and convenience functions
# ---------------------------------------------------------------------

ROLES_BY_NAME: dict[str, Role] = {
    role.name.casefold(): role
    for role in ROLES
}


def get_role(name: str) -> Role:
    """Look up a character by name, ignoring capitalization."""
    try:
        return ROLES_BY_NAME[name.casefold()]
    except KeyError:
        raise ValueError(
            f"Unknown Trouble Brewing character: {name!r}"
        ) from None


def roles_of_type(character_type: CharacterType) -> tuple[Role, ...]:
    """Return all characters in a category."""
    return tuple(
        role for role in ROLES
        if role.character_type == character_type
    )


def evil_roles() -> tuple[Role, ...]:
    """Return the Minions and Demon."""
    return tuple(role for role in ROLES if role.is_evil)


def good_roles() -> tuple[Role, ...]:
    """Return the Townsfolk and Outsiders."""
    return tuple(role for role in ROLES if not role.is_evil)


if __name__ == "__main__":
    print(f"Trouble Brewing characters: {len(ROLES)}")

    for category in CharacterType:
        members = roles_of_type(category)
        print(f"\n{category.value} ({len(members)}):")
        for role in members:
            print(f"  - {role.name}: {role.ability_summary}")

    print("\nEvil characters:")
    for role in evil_roles():
        print(f"  - {role.name}")
