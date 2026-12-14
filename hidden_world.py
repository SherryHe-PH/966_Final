# hidden_world.py
"""Hidden game state for simulation, testing, and scoring.

Keep this separate from the public transcript supplied to an inference agent.
Seat numbers use the same 1-based IDs as botc_recorder's exported records.
"""

from dataclasses import dataclass, field
from typing import Any, Literal
from roles import get_role



Phase = Literal["day", "night"]


@dataclass(frozen=True)
class RoleChange:
    """A role change that takes effect at the specified round and phase.

    For a change during a night, queries for that same night are understood
    to be after the change has occurred.
    """

    round_number: int
    phase: Phase
    player: int
    from_role: str
    to_role: str
    trigger: str = ""


@dataclass
class HiddenWorld:
    # Keyed by 1-based seat/player ID.
    initial_roles: dict[int, str]

    # Keyed by 1-based seat/player ID. May be omitted if alignments are not
    # supplied; in that case, alignment_at() returns None.
    actual_alignments: dict[int, str] = field(default_factory=dict)

    role_changes: list[RoleChange] = field(default_factory=list)

    # Hidden facts.
    drunk_player: int | None = None
    poisoner_player: int | None = None

    # Night number -> seat poisoned that night.
    #
    # Include the first-night target as night 1. Following the recorder's
    # convention, a target selected on night N is considered poisoned for
    # that night's affected abilities and during day N.
    poison_targets_by_night: dict[int, int] = field(default_factory=dict)

    # Day/round number -> seat executed or killed at night.
    executed_players_by_day: dict[int, int] = field(default_factory=dict)
    night_kills_by_day: dict[int, int] = field(default_factory=dict)

    @staticmethod
    def _time_key(round_number: int, phase: Phase) -> tuple[int, int]:
        """Order phases within a round as day, then night."""
        return round_number, 0 if phase == "day" else 1

    def role_at(self, player: int, round_number: int, phase: Phase) -> str:
        """Return the player's role at a point in the game.

        A role change applies from its recorded round and phase onward.
        """
        if player not in self.initial_roles:
            raise KeyError(f"Unknown player seat: {player}")

        role = self.initial_roles[player]
        query_time = self._time_key(round_number, phase)

        changes = sorted(
            (change for change in self.role_changes
             if change.player == player),
            key=lambda change: self._time_key(
                change.round_number, change.phase
            ),
        )

        for change in changes:
            if self._time_key(change.round_number, change.phase) <= query_time:
                role = change.to_role

        return role

    def alignment_at(self, player: int, round_number: int, phase: Phase) -> str:
        role = self.role_at(player, round_number, phase)
        return get_role(role).alignment.value

    def poisoned_player_at(self, round_number: int, phase: Phase) -> int | None:
        """Return the player poisoned for this round/phase, if recorded.

        The recorder's exported convention treats the first night as night 1,
        and later night-action records use their night number. Poisoning from
        night N applies to affected abilities that night and through day N.
        """
        if round_number < 1:
            raise ValueError("round_number must be at least 1")
        if phase not in ("day", "night"):
            raise ValueError(f"Invalid phase: {phase!r}")

        return self.poison_targets_by_night.get(round_number)

    @classmethod
    def from_answer_key(
        cls,
        answer_key: dict[str, Any],
        *,
        actual_alignments: dict[int, str] | None = None,
    ) -> "HiddenWorld":
        """Build a HiddenWorld from botc_recorder's answer-key structure.

        This reads initial roles, role changes, first-night Poisoner target,
        later Poisoner targets, executions, and night deaths. Alignments are
        optional because the recorder answer key does not export them.
        """
        initial_roles = {
            int(seat): info["actual_role"]
            for seat, info in answer_key.get("initial_roles", {}).items()
        }

        role_changes = [
            RoleChange(
                round_number=int(item["round_number"]),
                phase=item["phase"],
                player=int(item["player"]),
                from_role=item["from_role"],
                to_role=item["to_role"],
                trigger=item.get("trigger", ""),
            )
            for item in answer_key.get("role_changes", [])
        ]

        poisoner_data = answer_key.get("poisoner", {})
        poisoner_player = poisoner_data.get("player")
        if poisoner_player is not None:
            poisoner_player = int(poisoner_player)
        else:
            # Fall back to the initial-role assignment if the answer key
            # doesn't explicitly identify the Poisoner.
            poisoner_player = next(
                (
                    seat for seat, role in initial_roles.items()
                    if role == "Poisoner"
                ),
                None,
            )

        poison_targets_by_night = {
            int(night): int(target)
            for night, target in poisoner_data.get(
                "targets_by_night", {}
            ).items()
        }

        # The recorder stores the first-night target separately from later
        # Poisoner targets. Represent it as night 1.
        for record in answer_key.get(
            "first_night_information", {}
        ).values():
            if (
                isinstance(record, dict)
                and record.get("target") is not None
                and (
                    record.get("player") == poisoner_player
                    or record.get("believed_character") == "Poisoner"
                )
            ):
                poison_targets_by_night[1] = int(record["target"])
                break

        return cls(
            initial_roles=initial_roles,
            actual_alignments={
                int(seat): alignment
                for seat, alignment in (actual_alignments or {}).items()
            },
            role_changes=role_changes,
            drunk_player=answer_key.get("drunk_player"),
            poisoner_player=poisoner_player,
            poison_targets_by_night=poison_targets_by_night,
            executed_players_by_day={
                int(day): int(player)
                for day, player in answer_key.get("executions", {}).items()
            },
            night_kills_by_day={
                int(day): int(player)
                for day, player in answer_key.get("night_deaths", {}).items()
            },
        )