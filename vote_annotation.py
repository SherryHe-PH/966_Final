# vote_annotations.py
"""Infer voter eligibility for training/scoring annotations.

Reads public transcripts and hidden answer keys, then writes sidecar
annotations. Do not provide these annotations to an inference agent.

Assumptions:
- A vote event's data["voters"] is the complete list of yes-voters.
- A player absent from that list abstained.
- Abstaining does not spend a dead player's one remaining vote.
- A Butler may vote only if their Master votes yes.
- Eligibility annotations are reconstructed conservatively; warnings
  should be reviewed.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from records import load_all_game_pairs


ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "test" / "vote_annotations"


def time_key(round_number: int, phase: str) -> tuple[int, int]:
    """Order day before night within a numbered round."""
    return round_number, 0 if phase == "day" else 1


def actual_role_at(
    answer_key: dict[str, Any],
    player: int,
    event: dict[str, Any],
) -> str:
    """Return the player's role at the time of this public event."""
    initial_roles = answer_key.get("initial_roles", {})
    info = initial_roles.get(player)

    if info is None:
        info = initial_roles.get(str(player))

    if not isinstance(info, dict) or not info.get("actual_role"):
        raise ValueError(
            f"{answer_key.get('game_id')}: no starting role recorded "
            f"for seat {player}."
        )

    role = info["actual_role"]
    event_time = time_key(
        int(event.get("round_number", 1)),
        event.get("phase", "day"),
    )

    changes = sorted(
        (
            change
            for change in answer_key.get("role_changes", [])
            if int(change["player"]) == player
        ),
        key=lambda change: time_key(
            int(change["round_number"]),
            change["phase"],
        ),
    )

    for change in changes:
        change_time = time_key(
            int(change["round_number"]),
            change["phase"],
        )
        if change_time <= event_time:
            role = change["to_role"]

    return role


def find_butler_master(value: Any, player: int) -> int | None:
    """Find a recorded Butler master in nested answer-key data."""
    if isinstance(value, dict):
        if (
            value.get("player") == player
            and isinstance(value.get("master"), int)
        ):
            return value["master"]

        for child in value.values():
            result = find_butler_master(child, player)
            if result is not None:
                return result

    elif isinstance(value, list):
        for child in value:
            result = find_butler_master(child, player)
            if result is not None:
                return result

    return None


def master_for_day(
    answer_key: dict[str, Any],
    player: int,
    day_number: int,
) -> int | None:
    """Get a Butler's recorded master for the specified day.

    Convention:
    - The first-night record supplies the master for day 1.
    - night_actions[N] supplies the master for day N, for N >= 2.

    If the answer key does not record a master, return None.
    """
    if day_number == 1:
        source = answer_key.get("first_night_information", {})
    else:
        night_actions = answer_key.get("night_actions", {})
        source = night_actions.get(
            day_number,
            night_actions.get(str(day_number), {}),
        )

    return find_butler_master(source, player)


def _validate_seat_list(
    values: Any,
    *,
    game_id: str,
    event_id: Any,
    field_name: str,
    seats: set[int],
) -> list[int]:
    if not isinstance(values, list) or not all(
        isinstance(seat, int) for seat in values
    ):
        raise ValueError(
            f"{game_id} event {event_id}: {field_name} must be "
            "a list of integer seat IDs."
        )

    if len(values) != len(set(values)):
        raise ValueError(
            f"{game_id} event {event_id}: duplicate seat in {field_name}."
        )

    unknown = sorted(set(values) - seats)
    if unknown:
        raise ValueError(
            f"{game_id} event {event_id}: unknown seats in "
            f"{field_name}: {unknown}."
        )

    return values


def annotate_game(
    public: dict[str, Any],
    answer_key: dict[str, Any],
) -> dict[str, Any]:
    """Infer known, uncertain, and impossible eligibility per vote."""
    game_id = public.get("game_id")

    if game_id != answer_key.get("game_id"):
        raise ValueError("Public record and answer key game IDs differ.")

    seats = set(public.get("player_seats", []))
    alive = set(seats)

    # For dead players:
    #   "available" = their one dead vote is known to be unused
    #   "spent"     = they have voted while dead
    #
    # Players become "available" when they die. An absent dead voter
    # abstained, so their token stays available.
    dead_vote_token: dict[int, str] = {}

    annotations: list[dict[str, Any]] = []
    warnings: list[str] = []

    events = sorted(
        public.get("events", []),
        key=lambda event: event.get("event_id", -1),
    )

    def mark_dead(player: int) -> None:
        """Update alive/dead state, without resetting an existing token."""
        if player in alive:
            alive.remove(player)
            dead_vote_token[player] = "available"

    for event in events:
        kind = event.get("kind")
        event_id = event.get("event_id")

        # Process execution immediately so later events see the player dead.
        if kind == "execution":
            target = event.get("target")
            if isinstance(target, int) and target in seats:
                mark_dead(target)
            continue

        # Death announcements may repeat an execution death; mark_dead()
        # safely leaves an existing dead-token state unchanged.
        if kind == "death":
            target = event.get("target")
            if isinstance(target, int) and target in seats:
                mark_dead(target)
            continue

        if kind != "vote":
            continue

        data = event.get("data", {})
        if not isinstance(data, dict):
            warnings.append(
                f"Event {event_id}: vote data is not a dictionary."
            )
            continue

        nominee = data.get("nominee")
        if not isinstance(nominee, int) or nominee not in seats:
            warnings.append(
                f"Event {event_id}: missing or invalid nominee."
            )
            continue

        if "voters" not in data:
            warnings.append(
                f"Event {event_id}: missing complete yes-voter list; "
                "cannot infer abstentions."
            )
            continue

        yes_voters = _validate_seat_list(
            data["voters"],
            game_id=game_id,
            event_id=event_id,
            field_name="voters",
            seats=seats,
        )
        yes_set = set(yes_voters)

        known_eligible: set[int] = set()
        uncertain: set[int] = set()
        known_ineligible: set[int] = set()
        event_warnings: list[str] = []

        day_number = int(event.get("round_number", 1))

        for player in sorted(seats):
            role = actual_role_at(answer_key, player, event)
            is_butler = role == "Butler"

            # First determine whether this player has a vote token available.
            if player in alive:
                token_available = True
            else:
                token_state = dead_vote_token.get(player)

                if token_state == "spent":
                    known_ineligible.add(player)
                    continue
                elif token_state == "available":
                    token_available = True
                else:
                    # Normally a dead player gets "available" when their
                    # death event is reached. Missing that event makes the
                    # state ambiguous, so don't assume.
                    uncertain.add(player)
                    continue

            # Butler restriction applies to living and dead Butlers.
            if is_butler:
                master = master_for_day(answer_key, player, day_number)

                if master is None:
                    if player in yes_set:
                        # Their recorded yes vote proves they did vote.
                        # Flag the missing hidden Master record for review.
                        known_eligible.add(player)
                        event_warnings.append(
                            f"Butler {player} is listed as a yes-voter, "
                            "but their Master is not recorded for this day."
                        )
                    else:
                        uncertain.add(player)
                    continue

                if master not in seats:
                    uncertain.add(player)
                    event_warnings.append(
                        f"Butler {player}'s recorded Master {master} is "
                        "not in player_seats."
                    )
                    continue

                if master not in yes_set:
                    # With a complete yes-voter list, the Master abstained
                    # or was otherwise not a yes-voter. Butler cannot vote.
                    known_ineligible.add(player)

                    if player in yes_set:
                        event_warnings.append(
                            f"Butler {player} is listed as a yes-voter, "
                            f"but Master {master} is not in the yes-voter list."
                        )
                    continue

            # Non-Butler, or Butler whose Master voted yes.
            if token_available:
                known_eligible.add(player)

        invalid_yes_voters = sorted(yes_set - known_eligible)

        if invalid_yes_voters:
            event_warnings.append(
                "Some recorded yes-voters are not established as eligible: "
                f"{invalid_yes_voters}."
            )

        # A vote event with a yes-voter who is known ineligible indicates
        # inconsistent source data. Don't silently train on it.
        known_invalid_yes = sorted(yes_set & known_ineligible)
        valid_for_training = not known_invalid_yes

        if known_invalid_yes:
            event_warnings.append(
                "Vote event is marked invalid for training because "
                f"these yes-voters are known ineligible: {known_invalid_yes}."
            )

        annotations.append({
            "event_id": event_id,
            "round_number": day_number,
            "nominee": nominee,
            "yes_voters": sorted(yes_set),
            "known_eligible_voters": sorted(known_eligible),
            "uncertain_eligibility": sorted(uncertain),
            "known_ineligible_voters": sorted(known_ineligible),
            "invalid_yes_voters": invalid_yes_voters,
            "valid_for_training": valid_for_training,
            "warnings": event_warnings,
        })

        warnings.extend(
            f"Event {event_id}: {warning}"
            for warning in event_warnings
        )

        # A dead player spends their token only by voting yes.
        # If absent from yes_set, they abstained and keep the token.
        for player in yes_set:
            if player not in alive:
                dead_vote_token[player] = "spent"

    return {
        "schema_version": 1,
        "game_id": game_id,
        "source": "automatically inferred; training/scoring only",
        "assumptions": [
            "data.voters is the complete list of yes-voters",
            "absence from data.voters means abstention",
            "abstaining does not spend a dead player's vote token",
            "Butler eligibility requires the recorded Master to vote yes",
        ],
        "votes": annotations,
        "warnings": warnings,
    }


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    games = load_all_game_pairs()

    for game_id, (public, answer_key) in sorted(games.items()):
        result = annotate_game(public, answer_key)

        output_path = OUTPUT_DIR / f"{game_id}_vote_annotations.json"
        output_path.write_text(
            json.dumps(result, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

        valid_count = sum(
            vote["valid_for_training"] for vote in result["votes"]
        )
        print(
            f"{game_id}: {len(result['votes'])} vote events; "
            f"{valid_count} valid for training; "
            f"{len(result['warnings'])} warning(s)"
        )
        print(f"  Wrote: {output_path}")

        for warning in result["warnings"]:
            print(f"  WARNING: {warning}")


if __name__ == "__main__":
    main()