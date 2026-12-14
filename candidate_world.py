# candidate_world.py
"""Candidate hidden worlds for Trouble Brewing inference.

This module:
- Represents candidate starting Grimoires.
- Extracts selected high-confidence public role constraints.
- Samples legal initial role assignments satisfying those constraints.

It does not yet model night actions, poison targets, Fortune Teller
red herrings, or role changes in generated candidates.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import random
from typing import Any

from roles import ROLES, get_role
from setup import generate_setup, validate_initial_roles


def _time_key(round_number: int, phase: str) -> tuple[int, int]:
    """Order day before night within a numbered round."""
    return round_number, 0 if phase == "day" else 1


@dataclass
class CandidateGrimoire:
    """One hypothesis about the hidden starting game state.

    Player seats use 1-based IDs, matching botc_recorder exports.
    """

    candidate_id: str
    player_count: int

    # Seat -> actual starting character.
    initial_roles: dict[int, str]

    # Seat -> Townsfolk character the Drunk believes they are.
    drunk_beliefs: dict[int, str] = field(default_factory=dict)

    # Reserved for later versions of the candidate-world model.
    role_changes: list[dict[str, Any]] = field(default_factory=list)
    poison_targets_by_night: dict[int, int] = field(default_factory=dict)
    fortune_teller_red_herring: int | None = None

    @property
    def evil_players(self) -> set[int]:
        """Return seats with an actually evil starting character."""
        return {
            seat
            for seat, role_name in self.initial_roles.items()
            if get_role(role_name).is_evil
        }

    def role_at(
        self,
        player: int,
        round_number: int,
        phase: str = "day",
    ) -> str:
        """Return the player's role at a point in the game."""
        if player not in self.initial_roles:
            raise KeyError(f"Unknown seat: {player}")
        if phase not in {"day", "night"}:
            raise ValueError(f"Invalid phase: {phase!r}")

        role_name = self.initial_roles[player]
        query_time = _time_key(round_number, phase)

        changes = sorted(
            (
                change
                for change in self.role_changes
                if int(change["player"]) == player
            ),
            key=lambda change: _time_key(
                int(change["round_number"]),
                change["phase"],
            ),
        )

        for change in changes:
            change_time = _time_key(
                int(change["round_number"]),
                change["phase"],
            )
            if change_time <= query_time:
                role_name = change["to_role"]

        return role_name

    def validate(self) -> tuple[bool, str]:
        """Validate the starting setup using setup.py."""
        initial_roles_for_validator: dict[int, dict[str, str]] = {}

        for seat, role_name in self.initial_roles.items():
            entry = {"actual_role": role_name}

            if role_name == "Drunk" and seat in self.drunk_beliefs:
                entry["believed_character"] = self.drunk_beliefs[seat]

            initial_roles_for_validator[seat] = entry

        return validate_initial_roles(
            self.player_count,
            initial_roles_for_validator,
        )

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly representation."""
        return {
            "candidate_id": self.candidate_id,
            "player_count": self.player_count,
            "initial_roles": {
                seat: {"actual_role": role_name}
                for seat, role_name in sorted(self.initial_roles.items())
            },
            "drunk_beliefs": dict(sorted(self.drunk_beliefs.items())),
            "role_changes": list(self.role_changes),
            "poison_targets_by_night": dict(
                sorted(self.poison_targets_by_night.items())
            ),
            "fortune_teller_red_herring":
                self.fortune_teller_red_herring,
        }


def _canonical_role_name(role_name: str) -> str:
    return get_role(role_name).name


def _event_data(event: dict[str, Any]) -> dict[str, Any]:
    data = event.get("data", {})
    return data if isinstance(data, dict) else {}


def _cause_text(event: dict[str, Any]) -> str:
    """Collect likely cause/note text from an execution or death event."""
    pieces: list[str] = []
    data = _event_data(event)

    for key in ("cause", "note", "reason"):
        value = data.get(key)
        if isinstance(value, str):
            pieces.append(value)

    return " ".join(pieces).casefold()


def _prior_nomination_for_nominator(
    events: list[dict[str, Any]],
    *,
    before_index: int,
    nominator: int,
    round_number: int,
) -> dict[str, Any] | None:
    """Find the latest same-day nomination made by a player."""
    for event in reversed(events[:before_index]):
        if (
            event.get("kind") == "nomination"
            and event.get("round_number") == round_number
            and event.get("actor") == nominator
            and isinstance(event.get("target"), int)
        ):
            return event
    return None


def infer_public_role_constraints(
    public_record: dict[str, Any],
) -> tuple[dict[int, set[str]], list[dict[str, Any]]]:
    """Infer role constraints from explicit or strongly suggestive Virgin evidence.

    Returns:
        constraints:
            Seat -> allowed actual starting roles.
        evidence:
            Human-readable records describing why each constraint was added.

    Virgin-trigger interpretation:
        nominee -> Virgin
        executed nominator -> Townsfolk or Spy

    The Spy is included because it can register as a Townsfolk to the
    Virgin's ability. A Drunk is not included: they are an Outsider, even
    if they believe they are a Townsfolk.

    The immediate nomination/execution pattern is marked as heuristic
    evidence. Review those cases before treating them as certain.
    """
    seats = set(public_record.get("player_seats", []))
    events = sorted(
        public_record.get("events", []),
        key=lambda event: event.get("event_id", -1),
    )

    townsfolk_roles = {
        role.name
        for role in ROLES
        if role.character_type.value == "Townsfolk"
    }
    possible_virgin_nominators = townsfolk_roles | {"Spy"}

    constraints: dict[int, set[str]] = {}
    evidence: list[dict[str, Any]] = []

    def add_allowed_roles(
        seat: int,
        allowed_roles: set[str],
        *,
        reason: str,
        confidence: str,
        event_ids: list[int | None],
    ) -> None:
        if seat not in seats:
            raise ValueError(
                f"Virgin evidence refers to unknown seat {seat}."
            )

        allowed = {_canonical_role_name(role) for role in allowed_roles}

        if seat in constraints:
            constraints[seat] &= allowed
        else:
            constraints[seat] = set(allowed)

        if not constraints[seat]:
            raise ValueError(
                f"Conflicting public role constraints for seat {seat}. "
                f"Latest evidence: {reason}"
            )

        evidence.append({
            "seat": seat,
            "allowed_roles": sorted(allowed),
            "reason": reason,
            "confidence": confidence,
            "event_ids": event_ids,
        })

    def record_virgin_trigger(
        *,
        virgin_seat: int,
        nominator_seat: int,
        reason: str,
        confidence: str,
        event_ids: list[int | None],
    ) -> None:
        add_allowed_roles(
            virgin_seat,
            {"Virgin"},
            reason=reason,
            confidence=confidence,
            event_ids=event_ids,
        )
        add_allowed_roles(
            nominator_seat,
            possible_virgin_nominators,
            reason=(
                "Nominator was executed by the Virgin ability; actual role "
                "must be Townsfolk or Spy registering as Townsfolk."
            ),
            confidence=confidence,
            event_ids=event_ids,
        )

    # Track Virgin nominees already seen. The Virgin ability only triggers
    # on the first nomination, so later nominations are not treated as
    # Virgin-trigger evidence by the sequence heuristic.
    previously_nominated_targets: set[int] = set()

    for index, event in enumerate(events):
        kind = event.get("kind")
        event_id = event.get("event_id")
        round_number = int(event.get("round_number", 1))
        data = _event_data(event)

        # Explicit custom event: actor is Virgin; target is nominator.
        if kind == "ability_trigger":
            ability = data.get("ability")
            virgin_seat = event.get("actor")
            nominator_seat = event.get("target")

            if (
                isinstance(ability, str)
                and ability.casefold() == "virgin"
                and isinstance(virgin_seat, int)
                and isinstance(nominator_seat, int)
            ):
                record_virgin_trigger(
                    virgin_seat=virgin_seat,
                    nominator_seat=nominator_seat,
                    reason="Explicit Virgin ability_trigger event.",
                    confidence="explicit",
                    event_ids=[event_id],
                )
            continue

        if kind == "nomination":
            target = event.get("target")
            if isinstance(target, int):
                previously_nominated_targets.add(target)
            continue

        if kind not in {"execution", "death"}:
            continue

        cause_says_virgin = "virgin" in _cause_text(event)

        # The executed player is the nominator. Find their preceding
        # same-day nomination; its target is the Virgin seat.
        executed_player = event.get("target")
        if not isinstance(executed_player, int):
            continue

        nomination = _prior_nomination_for_nominator(
            events,
            before_index=index,
            nominator=executed_player,
            round_number=round_number,
        )

        # Explicit cause/note is stronger evidence; the sequence-only case
        # requires the execution to be the immediately following event.
        if cause_says_virgin and nomination is not None:
            virgin_seat = nomination.get("target")
            if isinstance(virgin_seat, int):
                record_virgin_trigger(
                    virgin_seat=virgin_seat,
                    nominator_seat=executed_player,
                    reason=(
                        "Execution cause/note explicitly mentions Virgin."
                    ),
                    confidence="explicit_cause",
                    event_ids=[
                        nomination.get("event_id"),
                        event_id,
                    ],
                )
            continue

        # Fallback for recorders that omit ability_trigger and cause:
        # nomination immediately followed by execution of the nominator.
        previous_index = index - 1
        if previous_index < 0:
            continue

        previous_event = events[previous_index]
        if previous_event.get("kind") != "nomination":
            continue
        if previous_event.get("round_number") != event.get("round_number"):
            continue
        if previous_event.get("actor") != executed_player:
            continue

        virgin_seat = previous_event.get("target")
        if not isinstance(virgin_seat, int):
            continue

        # It must be the nominee's first recorded nomination.
        if virgin_seat in previously_nominated_targets:
            # The set was updated while traversing the events, so for the
            # current nomination it is already present. Check whether an
            # earlier nomination exists separately.
            earlier_nomination_exists = any(
                earlier.get("kind") == "nomination"
                and earlier.get("target") == virgin_seat
                for earlier in events[:previous_index]
            )
            if earlier_nomination_exists:
                continue

        record_virgin_trigger(
            virgin_seat=virgin_seat,
            nominator_seat=executed_player,
            reason=(
                "Heuristic: nomination is immediately followed by "
                "execution of that nominator."
            ),
            confidence="sequence_heuristic",
            event_ids=[
                previous_event.get("event_id"),
                event_id,
            ],
        )

    return constraints, evidence


def infer_fixed_roles_from_public(
    public_record: dict[str, Any],
) -> dict[int, str]:
    """Compatibility helper for seats constrained to exactly one role."""
    constraints, _evidence = infer_public_role_constraints(public_record)

    return {
        seat: next(iter(allowed))
        for seat, allowed in constraints.items()
        if len(allowed) == 1
    }


def _signature(
    initial_roles: dict[int, str],
    drunk_beliefs: dict[int, str],
) -> tuple:
    return (
        tuple(sorted(initial_roles.items())),
        tuple(sorted(drunk_beliefs.items())),
    )


def generate_legal_initial_worlds(
    player_count: int,
    n_worlds: int = 3,
    *,
    seed: int | None = None,
    max_attempts: int | None = None,
    role_constraints: dict[int, set[str]] | None = None,
    fixed_roles: dict[int, str] | None = None,
) -> list[CandidateGrimoire]:
    """Sample unique legal starting worlds satisfying role constraints.

    `role_constraints` maps a seat to a set of allowed roles, for example:

        {
            9: {"Virgin"},
            7: {"Washerwoman", "Librarian", ..., "Spy"},
        }

    `fixed_roles` is retained for compatibility with the earlier API.
    It maps a seat to exactly one required role.
    """
    if n_worlds < 1:
        raise ValueError("n_worlds must be at least 1.")

    constraints: dict[int, set[str]] = {
        int(seat): {_canonical_role_name(role) for role in allowed}
        for seat, allowed in (role_constraints or {}).items()
    }

    for seat, role_name in (fixed_roles or {}).items():
        seat = int(seat)
        role_name = _canonical_role_name(role_name)

        if seat in constraints:
            constraints[seat].intersection_update({role_name})
        else:
            constraints[seat] = {role_name}

    for seat, allowed in constraints.items():
        if not 1 <= seat <= player_count:
            raise ValueError(
                f"Constraint seat {seat} is outside 1..{player_count}."
            )
        if not allowed:
            raise ValueError(
                f"Constraint for seat {seat} allows no roles."
            )

    rng = random.Random(seed)

    if max_attempts is None:
        max_attempts = max(1000, n_worlds * 100)

    worlds: list[CandidateGrimoire] = []
    seen: set[tuple] = set()
    attempts = 0

    while len(worlds) < n_worlds and attempts < max_attempts:
        attempts += 1

        setup = generate_setup(
            player_count=player_count,
            seed=rng.randrange(0, 2**32),
        )

        initial_roles = {
            int(seat): info["actual_role"]
            for seat, info in setup["initial_roles"].items()
        }

        # Reject sampled setups that don't satisfy all seat-role constraints.
        if any(
            initial_roles.get(seat) not in allowed
            for seat, allowed in constraints.items()
        ):
            continue

        drunk_beliefs = {
            int(seat): info["believed_character"]
            for seat, info in setup["initial_roles"].items()
            if (
                info.get("actual_role") == "Drunk"
                and info.get("believed_character")
            )
        }

        signature = _signature(initial_roles, drunk_beliefs)
        if signature in seen:
            continue

        world = CandidateGrimoire(
            candidate_id=f"candidate_{len(worlds) + 1:03d}",
            player_count=player_count,
            initial_roles=initial_roles,
            drunk_beliefs=drunk_beliefs,
        )

        valid, message = world.validate()
        if not valid:
            raise RuntimeError(
                f"setup.py generated an invalid candidate: {message}"
            )

        seen.add(signature)
        worlds.append(world)

    if len(worlds) < n_worlds:
        raise RuntimeError(
            f"Generated {len(worlds)} unique worlds after {attempts} "
            f"attempts; requested {n_worlds}. Try increasing max_attempts "
            "or relaxing the constraints."
        )

    return worlds


if __name__ == "__main__":
    from records import load_public_record

    public = load_public_record("game_01")
    constraints, evidence = infer_public_role_constraints(public)

    print("Role constraints:")
    for seat, allowed in sorted(constraints.items()):
        print(f"  Seat {seat}: {sorted(allowed)}")

    print("\nEvidence:")
    for item in evidence:
        print(item)

    candidates = generate_legal_initial_worlds(
        player_count=len(public["player_seats"]),
        n_worlds=3,
        seed=7,
        role_constraints=constraints,
    )

    print("\nGenerated candidates:")
    for candidate in candidates:
        print(candidate.candidate_id, candidate.initial_roles)
        print(candidate.validate())