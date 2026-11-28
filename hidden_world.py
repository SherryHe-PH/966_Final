# hidden_world.py
from dataclasses import dataclass


@dataclass
class HiddenWorld:
    # Index by seat/player ID.
    actual_roles: list[str]
    actual_alignments: list[str]

    # These are hidden facts, not public observations.
    drunk_player: int | None = None
    poisoner: int | None = None
    poisoned_player_by_day: dict[int, int] | None = None

    # Useful when testing death and succession cases.
    executed_players_by_day: dict[int, int] | None = None
    night_kills_by_day: dict[int, int] | None = None
