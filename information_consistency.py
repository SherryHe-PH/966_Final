# information_consistency.py
"""Conservative consistency checks for Trouble Brewing information reports.

Currently checks Chef and Empath reports.

Information timing:
- First-night-only abilities map to night 1.
- Empath and Fortune Teller reports are assigned by order within
  reporter + ability + public day, ending on that day's night.
- Monk starts on night 2.
- Undertaker reports are timed using the executed_player field and public
  execution events.
- Different abilities are never combined into one report sequence.

For Empath, the recorded checked_players are trusted. This module does not
recompute neighbors.

A result of "inconsistent" means the report cannot be produced under the
candidate world and the supported mechanics. "Unknown" means relevant state
or timing is unresolved, or the report may be a bluff.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from roles import ROLES, get_role


CheckStatus = Literal["consistent", "inconsistent", "unknown"]


@dataclass(frozen=True)
class CheckResult:
    status: CheckStatus
    reason: str
    event_id: int | None = None
    reporter: int | None = None
    ability: str | None = None
    reported_value: int | None = None
    possible_values: tuple[int, ...] = ()
    information_night: int | None = None
    attribution_method: str | None = None


@dataclass(frozen=True)
class NormalizedInformationReport:
    event_id: int | None
    report_index: int
    reporter: int | None
    source_player: int | None
    ability: str | None
    round_number: int | None
    phase: str | None
    reported_result: dict[str, Any]
    reported_value: int | None
    checked_players: tuple[int, ...] | None
    explicit_night: int | None
    information_night: int | None = None
    attribution_method: str | None = None
    attribution_error: str | None = None
    event_kind: str = "information_claim"


# These roles receive one information set on the first night only.
FIRST_NIGHT_ONLY_ABILITIES = {
    "Washerwoman",
    "Librarian",
    "Investigator",
    "Chef",
}

# These roles receive information on night 1 and subsequent nights.
NIGHT_1_ONWARD_ABILITIES = {
    "Empath",
    "Fortune Teller",
}

# These roles do not act on night 1; their first information/action is night 2.
NIGHT_2_ONWARD_ABILITIES = {
    "Monk",
}

SUPPORTED_CHECK_ABILITIES = {
    "Chef",
    "Empath",
    "Fortune Teller",
    "Washerwoman",
    "Librarian",
    "Investigator",
    "Undertaker",
    "Monk",
    "Ravenkeeper",
}

def _event_data(event: dict[str, Any]) -> dict[str, Any]:
    data = event.get("data", {})
    return data if isinstance(data, dict) else {}


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    return value if isinstance(value, int) else None


def _canonical_ability(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None

    try:
        return get_role(value).name
    except ValueError:
        return value.strip()


def _read_explicit_night(
    data: dict[str, Any],
    result: dict[str, Any],
) -> int | None:
    """Read only an explicitly recorded information-night number."""
    for container in (result, data):
        for key in ("night_number", "night", "for_night"):
            night = _as_int(container.get(key))
            if night is not None:
                return night
    return None


def _expand_event_reports(
    event: dict[str, Any],
) -> list[NormalizedInformationReport]:
    """Expand a public event into individual report items.

    Supports bundled `reported_night_results` lists. Individual item order
    is retained. A bundled item's explicit night, if present, is preserved.
    """
    data = _event_data(event)
    raw_result = data.get("reported_result", {})
    result = raw_result if isinstance(raw_result, dict) else {}

    ability = _canonical_ability(data.get("ability"))
    event_id = _as_int(event.get("event_id"))
    reporter = _as_int(event.get("actor"))
    source_player = _as_int(data.get("source_player"))
    round_number = _as_int(event.get("round_number"))
    phase = event.get("phase") if isinstance(event.get("phase"), str) else None
    event_kind = event.get("kind", "information_claim")

    bundled = result.get("reported_night_results")
    items: list[tuple[dict[str, Any], int | None]] = []

    if isinstance(bundled, list):
        for index, item in enumerate(bundled):
            if not isinstance(item, dict):
                items.append(({}, None))
                continue

            explicit_night = _read_explicit_night({}, item)
            cleaned = {
                key: value
                for key, value in item.items()
                if key not in {
                    "night",
                    "night_number",
                    "for_night",
                    "for_day",
                    "round_number",
                }
            }
            items.append((cleaned, explicit_night))
    else:
        explicit_night = _read_explicit_night(data, result)
        cleaned = {
            key: value
            for key, value in result.items()
            if key not in {
                "night",
                "night_number",
                "for_night",
            }
        }
        items.append((cleaned, explicit_night))

    reports = []

    for index, (item_result, explicit_night) in enumerate(items):
        parse_error = None
        checked_players_raw = data.get("checked_players")

        if checked_players_raw is None:
            checked_players_raw = item_result.get(
                "checked_players",
                item_result.get("players_checked"),
            )

        checked_players: tuple[int, ...] | None = None
        if checked_players_raw is not None:
            if (
                isinstance(checked_players_raw, list)
                and all(_as_int(seat) is not None for seat in checked_players_raw)
            ):
                checked_players = tuple(checked_players_raw)
            else:
                parse_error = (
                    "checked_players must be a list of integer seat IDs."
                )

        reported_value = None
        if ability == "Chef":
            reported_value = _as_int(
                item_result.get("evil_neighbor_pairs")
            )
            if reported_value is None:
                parse_error = (
                    "Missing integer reported_result.evil_neighbor_pairs."
                )
        elif ability == "Empath":
            reported_value = _as_int(
                item_result.get("evil_neighbors")
            )
            if reported_value is None:
                parse_error = (
                    "Missing integer reported_result.evil_neighbors."
                )
            elif checked_players is None:
                parse_error = (
                    "Empath report is missing checked_players. This checker "
                    "uses recorded seats and will not recalculate neighbors."
                )
        elif ability == "Fortune Teller":
            players = item_result.get("players")
            demon_detected = item_result.get("demon_detected")

            if (
                not isinstance(players, list)
                or len(players) != 2
                or not all(_as_int(seat) is not None for seat in players)
                or players[0] == players[1]
            ):
                parse_error = (
                    "Fortune Teller report must contain two distinct "
                    "integer seats in reported_result.players."
                )

            if not isinstance(demon_detected, bool):
                parse_error = (
                    "Fortune Teller report is missing a boolean "
                    "reported_result.demon_detected."
                )
                reported_value = None
            else:
                # CheckResult stores integer values. 1 means yes, 0 means no.
                reported_value = int(demon_detected)

        elif ability == "Monk":
            # Normal recorder form:
            # {"protected_player": 8}
            #
            # Also accept an older bundled form:
            # {"protected_players_by_night": {2: 8, 3: 5}}
            protection_history = item_result.get("protected_players_by_night")

            if isinstance(protection_history, dict):
                # This bundled format should be expanded into individual
                # reports before this parser branch. If it wasn't, keep it
                # unknown rather than guessing.
                parse_error = (
                    "Bundled Monk protected_players_by_night must be "
                    "expanded into one report per night."
                )
            else:
                protected = _as_int(item_result.get("protected_player"))
                if protected is None:
                    parse_error = (
                        "Monk report needs integer protected_player."
                    )
                else:
                    item_result["_consistency_protected_player"] = protected

        elif ability == "Ravenkeeper":
            chosen = _as_int(item_result.get("chosen_player"))
            shown = item_result.get("character")

            if chosen is None:
                parse_error = (
                    "Ravenkeeper report needs integer chosen_player."
                )
            elif not isinstance(shown, str):
                parse_error = (
                    "Ravenkeeper report needs a shown character."
                )
            else:
                try:
                    item_result["_consistency_shown_character"] = (
                        get_role(shown).name
                    )
                except ValueError:
                    parse_error = (
                        f"Ravenkeeper report has unknown character "
                        f"{shown!r}."
                    )

            if chosen is not None:
                item_result["_consistency_chosen_player"] = chosen


        elif ability in {"Washerwoman", "Librarian", "Investigator"}:
            players = item_result.get("players")

            if players is None and _as_int(item_result.get("player")) is not None:
                # Support a single-player assertion such as
                # {"player": 4, "character": "Mayor"}.
                players = [item_result["player"]]

            if players is not None:
                if (
                    not isinstance(players, list)
                    or not 1 <= len(players) <= 2
                    or not all(_as_int(seat) is not None for seat in players)
                    or len(set(players)) != len(players)
                ):
                    parse_error = (
                        f"{ability} report must have one or two distinct "
                        "integer seats."
                    )

            if ability == "Washerwoman":
                shown = item_result.get("character")
                expected_category = "Townsfolk"
            elif ability == "Librarian":
                shown = item_result.get("outsider_character")
                expected_category = "Outsider"
            else:
                shown = item_result.get("minion_character")
                expected_category = "Minion"

            librarian_zero = (
                ability == "Librarian"
                and (
                    shown in {0, "0", "none", "None", "no Outsiders",
                              "No Outsiders"}
                    or item_result.get("outsider_count") == 0
                    or item_result.get("no_outsiders") is True
                )
            )

            if librarian_zero:
                reported_value = 0
                item_result["_consistency_players"] = []
            else:
                if isinstance(shown, str):
                    try:
                        shown = get_role(shown).name
                    except ValueError:
                        parse_error = (
                            f"{ability} report has unknown character "
                            f"{shown!r}."
                        )
                elif shown is not None:
                    parse_error = (
                        f"{ability} shown character must be a string."
                    )

                # No shown character is a legitimate withheld-detail report.
                # Keep it parseable; the checker will return unknown.
                item_result["_consistency_players"] = (
                    list(players) if isinstance(players, list) else None
                )
                item_result["_consistency_shown_character"] = shown
                item_result["_consistency_expected_category"] = (
                    expected_category
                )
                reported_value = 1 if shown is not None else None

        reports.append(
            NormalizedInformationReport(
                event_id=event_id,
                report_index=index,
                reporter=reporter,
                source_player=source_player,
                ability=ability,
                round_number=round_number,
                phase=phase,
                reported_result=item_result,
                reported_value=reported_value,
                checked_players=checked_players,
                explicit_night=explicit_night,
                attribution_error=parse_error,
                event_kind=event_kind,
            )
        )

    return reports


def _execution_day_by_player(
    public_record: dict[str, Any],
) -> dict[int, list[int]]:
    """Map executed seat to public execution day(s)."""
    result: dict[int, list[int]] = {}

    for event in public_record.get("events", []):
        if event.get("kind") != "execution":
            continue

        player = _as_int(event.get("target"))
        day = _as_int(event.get("round_number"))

        if player is not None and day is not None:
            result.setdefault(player, []).append(day)

    return result


def _undertaker_night(
    report: NormalizedInformationReport,
    execution_days: dict[int, list[int]],
) -> tuple[int | None, str | None, str | None]:
    """Resolve Undertaker information night from executed_player."""
    executed_player = _as_int(
        report.reported_result.get("executed_player")
    )

    if executed_player is None:
        return (
            None,
            None,
            "Undertaker report lacks an integer executed_player.",
        )

    days = execution_days.get(executed_player, [])
    if len(days) != 1:
        return (
            None,
            None,
            "Could not identify exactly one public execution for the "
            "Undertaker's reported executed_player.",
        )

    execution_day = days[0]
    information_night = execution_day + 1

    if (
        report.round_number is not None
        and information_night > report.round_number
    ):
        return (
            None,
            None,
            "The public report occurs before the night when this execution "
            "could be learned by the Undertaker.",
        )

    return (
        information_night,
        "undertaker_executed_player",
        None,
    )


def _applicable_nights(
    ability: str,
    public_day: int,
) -> list[int] | None:
    """Return information nights up to this public day for known timing."""
    if public_day < 1:
        return []

    if ability in FIRST_NIGHT_ONLY_ABILITIES:
        return [1]

    if ability in NIGHT_1_ONWARD_ABILITIES:
        return list(range(1, public_day + 1))

    if ability in NIGHT_2_ONWARD_ABILITIES:
        return list(range(2, public_day + 1))

    if ability == "Undertaker":
        # Undertaker is handled using executed_player, not a generic sequence.
        return None

    return None


def resolve_information_report_nights(
    public_record: dict[str, Any],
) -> list[NormalizedInformationReport]:
    """Normalize reports and assign information nights conservatively.

    Unexplicit reports are grouped by reporter, ability, and public day.
    Different abilities are never combined.

    For recurring abilities, a group of K results is assigned to the latest
    K applicable nights ending on that public day, in report order.

    Example:
        Fortune Teller, day 3, three ordered results -> nights 1, 2, 3.
        Fortune Teller, day 3, one result -> night 3.
        Monk, day 3, two results -> nights 2, 3.

    First-night-only abilities map their first report to night 1. Additional
    reports from that same ability/day are marked unknown rather than treated
    as additional ability information.
    """
    events = sorted(
        public_record.get("events", []),
        key=lambda event: event.get("event_id", -1),
    )

    all_reports: list[NormalizedInformationReport] = []
    for event in events:
        if event.get("kind") not in {
            "information_claim",
            "reported_information",
        }:
            continue
        all_reports.extend(_expand_event_reports(event))

    execution_days = _execution_day_by_player(public_record)

    # Handle explicit nights and Undertaker reports first.
    unresolved_groups: dict[tuple[int, str, int], list[int]] = {}

    for index, report in enumerate(all_reports):
        if report.explicit_night is not None:
            all_reports[index] = NormalizedInformationReport(
                **{
                    **report.__dict__,
                    "information_night": report.explicit_night,
                    "attribution_method": "explicit_night",
                }
            )
            continue

        if report.ability == "Undertaker":
            night, method, error = _undertaker_night(
                report,
                execution_days,
            )
            all_reports[index] = NormalizedInformationReport(
                **{
                    **report.__dict__,
                    "information_night": night,
                    "attribution_method": method,
                    "attribution_error": (
                        report.attribution_error or error
                    ),
                }
            )
            continue

        if report.ability == "Ravenkeeper":
            night, method, error = _ravenkeeper_night(
                report,
                public_record,
            )
            all_reports[index] = NormalizedInformationReport(
                **{
                    **report.__dict__,
                    "information_night": night,
                    "attribution_method": method,
                    "attribution_error": report.attribution_error or error,
                }
            )
            continue

        if (
            report.reporter is None
            or report.ability is None
            or report.round_number is None
        ):
            all_reports[index] = NormalizedInformationReport(
                **{
                    **report.__dict__,
                    "attribution_error": (
                        report.attribution_error
                        or "Missing reporter, ability, or public day."
                    ),
                }
            )
            continue

        group_key = (
            report.reporter,
            report.ability,
            report.round_number,
        )
        unresolved_groups.setdefault(group_key, []).append(index)

    # Attribute unexplicit reports within each same-player/same-ability/day
    # sequence. Their original order is retained.
    for (reporter, ability, public_day), indexes in unresolved_groups.items():
        indexes.sort(
            key=lambda index: (
                all_reports[index].event_id
                if all_reports[index].event_id is not None
                else -1,
                all_reports[index].report_index,
            )
        )

        applicable = _applicable_nights(ability, public_day)

        if applicable is None:
            for index in indexes:
                report = all_reports[index]
                all_reports[index] = NormalizedInformationReport(
                    **{
                        **report.__dict__,
                        "attribution_error": (
                            report.attribution_error
                            or f"No automatic timing rule for {ability}."
                        ),
                    }
                )
            continue

        already_used = {
            report.information_night
            for report in all_reports
            if (
                report.reporter == reporter
                and report.ability == ability
                and report.round_number == public_day
                and report.information_night is not None
            )
        }

        
        available = list(applicable)

        count = len(indexes)
        selected_nights = available[-count:] if count else []
        selected_nights.sort()

        # Assign the most recent remaining nights, then preserve chronological
        # order when matching them to the reports.
        count = len(indexes)
        selected_nights = available[-count:] if count else []
        selected_nights.sort()

        for position, index in enumerate(indexes):
            report = all_reports[index]

            if position >= len(selected_nights):
                all_reports[index] = NormalizedInformationReport(
                    **{
                        **report.__dict__,
                        "attribution_error": (
                            report.attribution_error
                            or (
                                f"More {ability} reports were recorded than "
                                "can be attributed to distinct applicable "
                                "nights."
                            )
                        ),
                    }
                )
                continue

            night = selected_nights[position]
            method = (
                "first_night_only"
                if ability in FIRST_NIGHT_ONLY_ABILITIES
                else "ordered_same_ability_reports"
            )

            all_reports[index] = NormalizedInformationReport(
                **{
                    **report.__dict__,
                    "information_night": night,
                    "attribution_method": method,
                }
            )

    return all_reports


def _initial_role(world: Any, seat: int) -> str | None:
    roles = getattr(world, "initial_roles", {})
    role = roles.get(seat)

    if role is None:
        role = roles.get(str(seat))

    return role if isinstance(role, str) else None


def _role_at(
    world: Any,
    seat: int,
    night_number: int,
) -> str | None:
    role_at_method = getattr(world, "role_at", None)

    if callable(role_at_method):
        try:
            return role_at_method(seat, night_number, "night")
        except (KeyError, ValueError):
            return None

    return _initial_role(world, seat)


def _candidate_seats(world: Any) -> set[int]:
    return {
        int(seat)
        for seat in getattr(world, "initial_roles", {})
    }


def _alignment_options(role_name: str) -> set[bool]:
    """Possible registration as evil for one alignment-detection check."""
    canonical = get_role(role_name).name

    # For this first checker, Spy and Recluse may register either way.
    if canonical in {"Spy", "Recluse"}:
        return {False, True}

    return {get_role(canonical).is_evil}


def _sum_possible_values(
    contributions: list[set[int]],
) -> tuple[int, ...]:
    totals = {0}

    for choices in contributions:
        totals = {
            old_total + choice
            for old_total in totals
            for choice in choices
        }

    return tuple(sorted(totals))


def _chef_possible_values(
    world: Any,
    seats: list[int],
) -> tuple[int, ...] | None:
    """Calculate possible Chef counts around the seating circle."""
    if len(seats) < 3:
        return None

    roles = {
        seat: _initial_role(world, seat)
        for seat in seats
    }

    if any(role is None for role in roles.values()):
        return None

    pair_contributions: list[set[int]] = []

    for index, left_seat in enumerate(seats):
        right_seat = seats[(index + 1) % len(seats)]
        left_role = roles[left_seat]
        right_role = roles[right_seat]

        assert left_role is not None
        assert right_role is not None

        pair_contributions.append({
            int(left_evil and right_evil)
            for left_evil in _alignment_options(left_role)
            for right_evil in _alignment_options(right_role)
        })

    return _sum_possible_values(pair_contributions)


def _empath_possible_values(
    world: Any,
    checked_players: tuple[int, ...],
    night_number: int,
) -> tuple[int, ...] | None:
    """Calculate possible Empath counts for the recorded checked seats.

    The checked seats are used as recorded; no neighborhood calculation is
    performed here.
    """
    if len(checked_players) != 2:
        return None

    contributions: list[set[int]] = []

    for seat in checked_players:
        role_name = _role_at(world, seat, night_number)

        if role_name is None:
            return None

        contributions.append({
            int(registers_evil)
            for registers_evil in _alignment_options(role_name)
        })

    return _sum_possible_values(contributions)



def _fortune_teller_possible_values(
    world: Any,
    reported_result: dict[str, Any],
    night_number: int,
) -> tuple[int, ...] | None:
    """Return possible Fortune Teller outcomes as integers: 0=no, 1=yes.

    Accounts for:
    - The candidate Demon at the time of the check.
    - A fixed candidate Red Herring, if supplied.
    - Otherwise, every good player as a possible Red Herring.
    - A selected Recluse possibly registering as the Demon.

    This is an individual-report check. If the candidate has no fixed Red
    Herring, different reports may each be explained by different possible
    Red Herrings. Use an explicit candidate Red Herring to check a whole
    report sequence jointly.
    """
    chosen = reported_result.get("players")

    if (
        not isinstance(chosen, list)
        or len(chosen) != 2
        or not all(_as_int(seat) is not None for seat in chosen)
        or chosen[0] == chosen[1]
    ):
        return None

    chosen_seats = tuple(int(seat) for seat in chosen)
    candidate_seats = _candidate_seats(world)

    if any(seat not in candidate_seats for seat in chosen_seats):
        return None

    # Find the Demon character at the information night. role_at() handles
    # role succession if candidate role_changes are populated.
    demon_seats = []
    for seat in candidate_seats:
        role_name = _role_at(world, seat, night_number)
        if role_name is None:
            return None

        if get_role(role_name).character_type.value == "Demon":
            demon_seats.append(seat)

    if len(demon_seats) != 1:
        return None

    demon_seat = demon_seats[0]

    # A fixed Red Herring is preferable. If not supplied, marginalize over
    # every actually good seat as a possible Red Herring.
    fixed_red_herring = getattr(
        world,
        "fortune_teller_red_herring",
        None,
    )

    if fixed_red_herring is not None:
        fixed_red_herring = int(fixed_red_herring)
        if fixed_red_herring not in candidate_seats:
            return None

        red_herring_role = _initial_role(world, fixed_red_herring)
        if red_herring_role is None or get_role(red_herring_role).is_evil:
            return None

        red_herrings = [fixed_red_herring]
    else:
        red_herrings = [
            seat
            for seat in candidate_seats
            if (
                (role := _initial_role(world, seat)) is not None
                and not get_role(role).is_evil
            )
        ]

        if not red_herrings:
            return None

    possible: set[int] = set()

    for red_herring in red_herrings:
        # A Demon or the Red Herring always produces "yes" if selected.
        guaranteed_yes = (
            demon_seat in chosen_seats
            or red_herring in chosen_seats
        )

        if guaranteed_yes:
            possible.add(1)
            continue

        # The Recluse may register as the Demon for this particular check.
        selected_recluse = any(
            _role_at(world, seat, night_number) == "Recluse"
            for seat in chosen_seats
        )

        if selected_recluse:
            possible.update({0, 1})
        else:
            possible.add(0)

    return tuple(sorted(possible))

def _undertaker_possible_characters(
    world: Any,
    public_record: dict[str, Any],
    executed_player: int,
    information_night: int,
) -> tuple[str, ...] | None:
    """Possible shown characters for the player executed the preceding day."""
    execution_day = information_night - 1
    matching_executions = [
        event
        for event in public_record.get("events", [])
        if (
            event.get("kind") == "execution"
            and event.get("round_number") == execution_day
            and event.get("target") == executed_player
        )
    ]

    if len(matching_executions) != 1:
        return None

    actual_role = _role_at(world, executed_player, execution_day)
    if actual_role is None:
        return None

    # Spy/Recluse can register as a different character to the Undertaker.
    if actual_role in {"Spy", "Recluse"}:
        return tuple(sorted(role.name for role in ROLES))

    return (get_role(actual_role).name,)

def _ravenkeeper_night(
    report: NormalizedInformationReport,
    public_record: dict[str, Any],
) -> tuple[int | None, str | None, str | None]:
    """Find the night on which this Ravenkeeper died.

    The public death announcement for night N is ordinarily recorded on
    day N. An execution death does not trigger Ravenkeeper.
    """
    if report.reporter is None or report.round_number is None:
        return None, None, "Missing Ravenkeeper seat or public day."

    candidates = []

    for event in public_record.get("events", []):
        if (
            event.get("kind") != "death"
            or event.get("target") != report.reporter
            or event.get("round_number") != report.round_number
        ):
            continue

        data = _event_data(event)
        cause = str(data.get("cause", "")).casefold()

        # Do not treat an execution as a Ravenkeeper night-death trigger.
        if "execution" in cause:
            continue

        # Explicit night-death wording is strongest. If cause is omitted,
        # the death is still a possible trigger, but leave this conservative.
        if "night" in cause or not cause:
            candidates.append(event)

    if len(candidates) != 1:
        return (
            None,
            None,
            "Could not uniquely identify a night death of the Ravenkeeper "
            "on this public day.",
        )

    return report.round_number, "ravenkeeper_night_death", None

def _poison_status(
    world: Any,
    reporter: int,
    night_number: int,
) -> tuple[str, str]:
    """Return poison status for the night the information was received."""
    seats = _candidate_seats(world)

    active_poisoners = [
        seat
        for seat in seats
        if _role_at(world, seat, night_number) == "Poisoner"
    ]

    if not active_poisoners:
        return (
            "clean",
            f"No active Poisoner in the candidate on night {night_number}.",
        )

    targets = getattr(world, "poison_targets_by_night", {}) or {}
    target = targets.get(night_number)

    if target is None:
        target = targets.get(str(night_number))

    if target is None:
        return (
            "unresolved",
            f"Candidate has an active Poisoner but no target recorded for "
            f"night {night_number}.",
        )

    if int(target) == reporter:
        return (
            "poisoned",
            f"Reporter was targeted on information night {night_number}.",
        )

    return (
        "clean",
        f"Poisoner targeted seat {target}, not reporter {reporter}, "
        f"on night {night_number}.",
    )
def _has_explicit_no_night_kill(
    public_record: dict[str, Any],
    night_number: int,
) -> bool:
    for event in public_record.get("events", []):
        if (
            event.get("kind") == "death"
            and event.get("target") is None
            and event.get("round_number") == night_number
        ):
            cause = str(_event_data(event).get("cause", "")).casefold()
            if "no night kill" in cause or "no kill" in cause:
                return True
    return False

def _result(
    report: NormalizedInformationReport,
    status: CheckStatus,
    reason: str,
    possible_values: tuple[int, ...] = (),
) -> CheckResult:
    return CheckResult(
        status=status,
        reason=reason,
        event_id=report.event_id,
        reporter=report.reporter,
        ability=report.ability,
        reported_value=report.reported_value,
        possible_values=possible_values,
        information_night=report.information_night,
        attribution_method=report.attribution_method,
    )

def _registered_character_options(
    world: Any,
    seat: int,
    night_number: int,
) -> set[str] | None:
    """Possible character registrations for a player in one ability check.

    This is intentionally permissive for Spy and Recluse. Their abilities
    allow them to register as a different character to relevant abilities.
    Their actual role remains unchanged.
    """
    role_name = _role_at(world, seat, night_number)
    if role_name is None:
        return None

    actual_name = get_role(role_name).name
    if actual_name in {"Spy", "Recluse"}:
        # They may register as another character for this interaction.
        return {role.name for role in ROLES}

    return {actual_name}


def _role_has_category(role_name: str, category: str) -> bool:
    return get_role(role_name).character_type.value == category


def _pair_can_show_character(
    world: Any,
    players: list[int],
    shown_character: str,
    expected_category: str,
    night_number: int,
) -> bool | None:
    """Check whether one of the reported seats can register as the character."""
    if not 1 <= len(players) <= 2:
        return None

    if any(seat not in _candidate_seats(world) for seat in players):
        return None

    try:
        shown = get_role(shown_character)
    except ValueError:
        return None

    if shown.character_type.value != expected_category:
        return False

    for seat in players:
        options = _registered_character_options(world, seat, night_number)
        if options is None:
            return None
        if shown.name in options:
            return True

    return False


def _librarian_zero_outsiders_possible(world: Any) -> bool | None:
    """Can the candidate register as having no Outsiders for a Librarian?

    Actual fixed Outsiders—Butler, Drunk, and Saint—cannot be made to
    disappear for this check. Recluse and Spy may register differently.
    """
    seats = _candidate_seats(world)

    for seat in seats:
        role_name = _initial_role(world, seat)
        if role_name is None:
            return None

        if role_name in {"Butler", "Drunk", "Saint"}:
            return False

    return True


def _check_normalized_report(
    world: Any,
    report: NormalizedInformationReport,
    public_record: dict[str, Any],
) -> CheckResult:
    if report.event_kind == "reported_information":
        if report.ability != "Chef":
            return _result(
                report,
                "unknown",
                "Relayed reports are currently checked only for Chef.",
            )
        if report.source_player is None:
            return _result(
                report,
                "unknown",
                "Relayed Chef report has no source_player, so its "
                "information owner cannot be identified.",
            )
        ability_owner = report.source_player

    elif report.event_kind == "information_claim":
        if report.reporter is None:
            return _result(report, "unknown", "Report has no valid actor seat.")
        ability_owner = report.reporter

    else:
        return _result(
            report,
            "unknown",
            "This event kind is not a direct or supported relayed information report.",
        )

    if report.attribution_error:
        return _result(report, "unknown", report.attribution_error)

    if report.reporter is None:
        return _result(report, "unknown", "Report has no valid actor seat.")

    if report.ability not in SUPPORTED_CHECK_ABILITIES:
        return _result(
            report,
            "unknown",
            f"No rules checker implemented for {report.ability!r}.",
        )

    if report.information_night is None:
        return _result(
            report,
            "unknown",
            "Could not determine which night produced this information.",
        )

    seats = list(public_record.get("player_seats", []))
    candidate_seats = _candidate_seats(world)

    if not seats:
        return _result(report, "unknown", "Public record has no player_seats.")

    if set(seats) != candidate_seats:
        return _result(
            report,
            "unknown",
            "Candidate seats do not match the public player_seats.",
        )

    reporter_role = _role_at(world, ability_owner, report.information_night)

    if reporter_role is None:
        return _result(
            report,
            "unknown",
            "Candidate has no role for the ability owner on the information night.",
        )

    if reporter_role != report.ability:
        if reporter_role == "Drunk":
            beliefs = getattr(world, "drunk_beliefs", {}) or {}
            belief = beliefs.get(report.reporter)

            if belief is None:
                belief = beliefs.get(str(report.reporter))

            if belief == report.ability:
                return _result(
                    report,
                    "unknown",
                    "Reporter is the Drunk and believes they are this "
                    "Townsfolk role; their information may be false.",
                )

        return _result(
            report,
            "unknown",
            f"Candidate gives reporter {reporter_role}, not "
            f"{report.ability}; this may be a bluff.",
        )

    poison_status, poison_reason = _poison_status(
        world,
        ability_owner,
        report.information_night,
    )

    if poison_status == "poisoned":
        return _result(
            report,
            "unknown",
            "The ability owner was poisoned on the information night, "
            f"so the result may be false. {poison_reason}",
        )

    if poison_status == "unresolved":
        return _result(
            report,
            "unknown",
            f"Poison status is unresolved. {poison_reason}",
        )

    if report.ability == "Chef":
        if report.information_night != 1:
            return _result(
                report,
                "unknown",
                "Chef information is first-night-only, but this report was "
                f"attributed to night {report.information_night}.",
            )

        possible_values = _chef_possible_values(world, seats)

    elif report.ability == "Empath":
        if report.checked_players is None:
            return _result(
                report,
                "unknown",
                "Empath report lacks checked_players; this checker will not "
                "recalculate neighbors.",
            )

        if any(
            seat not in candidate_seats
            for seat in report.checked_players
        ):
            return _result(
                report,
                "unknown",
                "Empath checked_players contains a seat absent from the "
                "candidate world.",
            )

        possible_values = _empath_possible_values(
            world,
            report.checked_players,
            report.information_night,
        )

    elif report.ability == "Monk":
        protected = report.reported_result.get(
            "_consistency_protected_player"
        )

        if not isinstance(protected, int):
            return _result(
                report,
                "unknown",
                "Monk report has no parsed protected_player.",
            )

        if report.information_night < 2:
            return _result(
                report,
                "inconsistent",
                "Monk does not act on the first night.",
            )

        if protected not in candidate_seats:
            return _result(
                report,
                "unknown",
                "Monk protected_player is not a seat in the candidate.",
            )

        if protected == ability_owner:
            return _result(
                report,
                "inconsistent",
                "Monk cannot choose themself.",
            )

        no_kill = _has_explicit_no_night_kill(
            public_record,
            report.information_night,
        )

        if no_kill:
            return _result(
                report,
                "consistent",
                "This is a legal Monk protection claim. The public log also "
                "records no night kill, which is compatible with protection "
                "but does not prove the Monk caused it: the Demon may have "
                "chosen a dead player or otherwise caused no death.",
                possible_values=(),
            )

        return _result(
            report,
            "consistent",
            "This is a legal Monk protection claim. The transcript does not "
            "establish whether the protection prevented a Demon attack.",
            possible_values=(),
        )

    elif report.ability == "Ravenkeeper":
        chosen = report.reported_result.get(
            "_consistency_chosen_player"
        )
        shown = report.reported_result.get(
            "_consistency_shown_character"
        )

        if not isinstance(chosen, int) or not isinstance(shown, str):
            return _result(
                report,
                "unknown",
                "Ravenkeeper report needs chosen_player and character.",
            )

        if chosen not in candidate_seats:
            return _result(
                report,
                "unknown",
                "Ravenkeeper chosen_player is not in the candidate.",
            )

        target_options = _registered_character_options(
            world,
            chosen,
            report.information_night,
        )
        if target_options is None:
            return _result(
                report,
                "unknown",
                "Could not determine the chosen player's possible "
                "character registrations.",
            )

        if shown in target_options:
            raven_poison_status, raven_poison_reason = _poison_status(
                world,
                ability_owner,
                report.information_night,
            )

            if raven_poison_status != "clean":
                return _result(
                    report,
                    "unknown",
                    f"Ravenkeeper target could register as {shown}, but the "
                    f"Ravenkeeper's information may be unreliable. "
                    f"{raven_poison_reason}",
                )

            return _result(
                report,
                "consistent",
                f"Ravenkeeper died at night and chose a player who could "
                f"register as {shown}. {raven_poison_reason}",
                possible_values=(),
            )

        return _result(
            report,
            "inconsistent",
            f"Chosen player cannot register as the reported character "
            f"{shown}; candidate allows {sorted(target_options)}.",
            possible_values=(),
        )

    

    elif report.ability in {"Washerwoman", "Librarian", "Investigator"}:
        result_data = report.reported_result
        players = result_data.get("_consistency_players")
        shown = result_data.get("_consistency_shown_character")
        category = result_data.get("_consistency_expected_category")

        # A Librarian may report that there are no Outsiders.
        if report.ability == "Librarian" and report.reported_value == 0:
            possible_no_outsiders = _librarian_zero_outsiders_possible(world)
            if possible_no_outsiders is None:
                return _result(
                    report,
                    "unknown",
                    "Could not determine whether the candidate has zero Outsiders.",
                )
            possible_values = (0,) if possible_no_outsiders else ()

        elif shown is None:
            return _result(
                report,
                "unknown",
                f"{report.ability} report gives no shown character. "
                "The seats may have been intentionally withheld.",
            )

        elif players is None:
            return _result(
                report,
                "unknown",
                f"{report.ability} report gives a character but no player "
                "seat(s) to check.",
            )

        else:
            possible = _pair_can_show_character(
                world,
                players,
                shown,
                category,
                report.information_night,
            )

            if possible is None:
                return _result(
                    report,
                    "unknown",
                    "Could not evaluate the candidate registrations for "
                    "the reported seat(s).",
                )

            possible_values = (1,) if possible else ()

    elif report.ability == "Undertaker":
        result_data = report.reported_result
        executed_player = _as_int(result_data.get("executed_player"))
        shown_character = result_data.get("character")

        if executed_player is None or not isinstance(shown_character, str):
            return _result(
                report,
                "unknown",
                "Undertaker report needs executed_player and character.",
            )

        possible_characters = _undertaker_possible_characters(
            world,
            public_record,
            executed_player,
            report.information_night,
        )

        if possible_characters is None:
            return _result(
                report,
                "unknown",
                "Could not uniquely match the Undertaker report to a "
                "public execution.",
            )

        try:
            canonical_shown = get_role(shown_character).name
        except ValueError:
            return _result(
                report,
                "unknown",
                f"Unknown reported Undertaker character {shown_character!r}.",
            )

        if canonical_shown in possible_characters:
            return _result(
                report,
                "consistent",
                f"Reported character {canonical_shown} is possible for "
                f"executed player {executed_player}. {poison_reason}",
                possible_values=(1,),
            )

        return _result(
            report,
            "inconsistent",
            f"Reported character {canonical_shown} is not possible for "
            f"executed player {executed_player}; candidate allows "
            f"{possible_characters}. {poison_reason}",
            possible_values=(0,),
        )


    elif report.ability == "Fortune Teller":  # Fortune Teller
        possible_values = _fortune_teller_possible_values(
            world,
            report.reported_result,
            report.information_night,
        )

    if possible_values is None:
        return _result(
            report,
            "unknown",
            "Could not calculate possible information values.",
        )

    

    if report.reported_value is None:
        return _result(
            report,
            "unknown",
            "Report has no parsed integer result.",
            possible_values,
        )

    if report.reported_value in possible_values:
        return _result(
            report,
            "consistent",
            f"Reported value {report.reported_value} is possible. "
            f"Information attributed to night {report.information_night} "
            f"using {report.attribution_method}. {poison_reason}",
            possible_values,
        )

    return _result(
        report,
        "inconsistent",
        f"Reported value {report.reported_value} is not possible under this "
        f"candidate; possible values are {possible_values}. Poison status "
        f"is resolved clean. {poison_reason}",
        possible_values,
    )


def check_information_claim(
    candidate_world: Any,
    public_event: dict[str, Any],
    public_record: dict[str, Any],
) -> CheckResult:
    """Check one information event, including standalone synthetic events."""
    expanded = _expand_event_reports(public_event)

    if len(expanded) != 1:
        return CheckResult(
            status="unknown",
            reason=(
                "This event contains multiple bundled report items; call "
                "check_public_information() to check them individually."
            ),
            event_id=_as_int(public_event.get("event_id")),
            reporter=_as_int(public_event.get("actor")),
        )

    event_id = _as_int(public_event.get("event_id"))

    # Work on a shallow copy so the supplied public record is not mutated.
    augmented_public = dict(public_record)
    existing_events = list(public_record.get("events", []))

    # If the supplied event isn't already present, add it for night
    # attribution. If it is present, replace that entry with the supplied
    # version so this call checks exactly the requested event.
    if event_id is not None:
        existing_events = [
            event
            for event in existing_events
            if _as_int(event.get("event_id")) != event_id
        ]
    else:
        used_ids = [
            _as_int(event.get("event_id"))
            for event in existing_events
        ]
        valid_ids = [value for value in used_ids if value is not None]
        event_id = max(valid_ids, default=-1) + 1
        public_event = {**public_event, "event_id": event_id}

    existing_events.append(public_event)
    augmented_public["events"] = existing_events

    resolved = resolve_information_report_nights(augmented_public)

    matching = [
        report
        for report in resolved
        if report.event_id == event_id
        and report.report_index == expanded[0].report_index
    ]

    if not matching:
        return CheckResult(
            status="unknown",
            reason=(
                "Could not resolve this public event as an information "
                "report. Check that it has kind='information_claim' or "
                "'reported_information'."
            ),
            event_id=event_id,
        )

    return _check_normalized_report(
        candidate_world,
        matching[0],
        augmented_public,
    )


def check_public_information(
    candidate_world: Any,
    public_record: dict[str, Any],
) -> list[CheckResult]:
    """Check all direct and relayed information report items."""
    resolved_reports = resolve_information_report_nights(public_record)

    return [
        _check_normalized_report(
            candidate_world,
            report,
            public_record,
        )
        for report in resolved_reports
    ]