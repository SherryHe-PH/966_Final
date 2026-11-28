# The agent instead considers multiple possible worlds
from dataclasses import dataclass


@dataclass(frozen=True)
class Hypothesis:
    roles: tuple[str, ...]
    drunk_player: int | None = None
    poisoned_player_by_day: tuple[tuple[int, int], ...] = ()
    probability: float = 0.0
