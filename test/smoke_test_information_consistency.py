# test_information_consistency.py

from candidate_world import CandidateGrimoire
from information_consistency import check_information_claim


def make_world(roles, *, beliefs=None, poison_targets=None):
    """Create a candidate world and require a legal Trouble Brewing setup."""
    world = CandidateGrimoire(
        candidate_id="test",
        player_count=len(roles),
        initial_roles=roles,
        drunk_beliefs=beliefs or {},
        poison_targets_by_night=poison_targets or {},
    )

    valid, message = world.validate()
    assert valid, f"Test fixture has an invalid setup: {message}"

    return world


def make_public(roles):
    return {
        "schema_version": 1,
        "game_id": "synthetic",
        "player_seats": sorted(roles),
        "events": [],
    }


def make_event(
    event_id,
    actor,
    ability,
    result,
    *,
    checked=None,
    night=None,
):
    data = {
        "ability": ability,
        "reported_result": dict(result),
    }

    if checked is not None:
        data["checked_players"] = checked

    if night is not None:
        data["reported_result"]["night"] = night

    return {
        "event_id": event_id,
        "round_number": 2,
        "phase": "day",
        "kind": "information_claim",
        "actor": actor,
        "target": None,
        "data": data,
    }


def test_chef_consistent_6_player_baron_setup():
    # Six-player Baron setup:
    # 1 Townsfolk, 3 Outsiders, Baron, Imp.
    #
    # Seats 1 and 2 are an evil neighboring pair. No Poisoner is in play.
    roles = {
        1: "Imp",
        2: "Baron",
        3: "Chef",
        4: "Butler",
        5: "Recluse",
        6: "Saint",
    }
    world = make_world(roles)
    public = make_public(roles)

    result = check_information_claim(
        world,
        make_event(1, 3, "Chef", {"evil_neighbor_pairs": 1}),
        public,
    )

    assert result.status == "consistent", result


def test_chef_impossible_result_6_player_baron_setup():
    # Same legal setup as above. There is always at least one evil pair:
    # Imp and Baron are adjacent.
    #
    # Recluse registration may affect neighboring pairs involving the
    # Recluse, but cannot remove the fixed Imp-Baron pair.
    roles = {
        1: "Imp",
        2: "Baron",
        3: "Chef",
        4: "Butler",
        5: "Recluse",
        6: "Saint",
    }
    world = make_world(roles)
    public = make_public(roles)

    result = check_information_claim(
        world,
        make_event(2, 3, "Chef", {"evil_neighbor_pairs": 0}),
        public,
    )

    assert result.status == "inconsistent", result


def test_chef_recluse_registration_8_player_baron_setup():
    # Eight-player Baron setup:
    # 3 Townsfolk, 3 Outsiders, Baron, Imp.
    #
    # The Recluse is between the Imp and Baron. The Recluse can register
    # differently for those two adjacent-pair checks, making a count of 1
    # possible. No Poisoner is present, so poison is resolved clean.
    roles = {
        1: "Imp",
        2: "Recluse",
        3: "Baron",
        4: "Chef",
        5: "Butler",
        6: "Saint",
        7: "Washerwoman",
        8: "Investigator",
    }
    world = make_world(roles)
    public = make_public(roles)

    result = check_information_claim(
        world,
        make_event(3, 4, "Chef", {"evil_neighbor_pairs": 1}),
        public,
    )

    assert result.status == "consistent", result


def test_empath_uses_recorded_checked_players():
    # Eight-player Baron setup:
    # 3 Townsfolk, 3 Outsiders, Baron, Imp.
    roles = {
        1: "Empath",
        2: "Chef",
        3: "Imp",
        4: "Baron",
        5: "Recluse",
        6: "Butler",
        7: "Saint",
        8: "Washerwoman",
    }
    world = make_world(roles)
    public = make_public(roles)

    # The checker trusts [2, 3] as the seats actually checked.
    # It does not recalculate the Empath's neighbors.
    result = check_information_claim(
        world,
        make_event(
            4,
            1,
            "Empath",
            {"evil_neighbors": 1},
            checked=[2, 3],
            night=2,
        ),
        public,
    )

    assert result.status == "consistent", result


def test_empath_impossible_with_fixed_good_checked_players():
    # Same legal eight-player Baron setup. The recorded checked seats,
    # 2 and 8, are both ordinary good Townsfolk, so they cannot produce 1.
    roles = {
        1: "Empath",
        2: "Chef",
        3: "Imp",
        4: "Baron",
        5: "Recluse",
        6: "Butler",
        7: "Saint",
        8: "Washerwoman",
    }
    world = make_world(roles)
    public = make_public(roles)

    result = check_information_claim(
        world,
        make_event(
            5,
            1,
            "Empath",
            {"evil_neighbors": 1},
            checked=[2, 8],
            night=2,
        ),
        public,
    )

    assert result.status == "inconsistent", result


def test_empath_unresolved_poison_is_unknown():
    # Six-player standard setup without Baron:
    # 3 Townsfolk, 1 Outsider, Poisoner, Imp.
    roles = {
        1: "Empath",
        2: "Chef",
        3: "Monk",
        4: "Recluse",
        5: "Poisoner",
        6: "Imp",
    }
    world = make_world(roles)  # No night-2 poison target recorded.
    public = make_public(roles)

    result = check_information_claim(
        world,
        make_event(
            6,
            1,
            "Empath",
            {"evil_neighbors": 0},
            checked=[2, 3],
            night=2,
        ),
        public,
    )

    assert result.status == "unknown", result


def test_drunk_report_is_unknown():
    # Six-player Baron setup:
    # 1 Townsfolk, 3 Outsiders (including Drunk), Baron, Imp.
    # Chef is the Drunk's believed character and is not actually in play.
    roles = {
        1: "Drunk",
        2: "Recluse",
        3: "Saint",
        4: "Chef",
        5: "Baron",
        6: "Imp",
    }
    world = make_world(
        roles,
        beliefs={1: "Washerwoman"},
    )
    public = make_public(roles)

    result = check_information_claim(
        world,
        make_event(7, 1, "Washerwoman", {"players": [2, 3]}),
        public,
    )

    assert result.status == "unknown", result


def test_bluff_is_unknown_not_inconsistent():
    # Six-player standard setup without Baron:
    # 3 Townsfolk, 1 Outsider, Poisoner, Imp.
    roles = {
        1: "Poisoner",
        2: "Imp",
        3: "Chef",
        4: "Monk",
        5: "Washerwoman",
        6: "Recluse",
    }
    world = make_world(roles)
    public = make_public(roles)

    # The candidate says player 1 is Poisoner, so their Chef claim may be
    # a bluff. Don't treat it as a mechanical Chef contradiction.
    result = check_information_claim(
        world,
        make_event(8, 1, "Chef", {"evil_neighbor_pairs": 99}),
        public,
    )

    assert result.status == "unknown", result


if __name__ == "__main__":
    test_chef_consistent_6_player_baron_setup()
    test_chef_impossible_result_6_player_baron_setup()
    test_chef_recluse_registration_8_player_baron_setup()
    test_empath_uses_recorded_checked_players()
    test_empath_impossible_with_fixed_good_checked_players()
    test_empath_unresolved_poison_is_unknown()
    test_drunk_report_is_unknown()
    test_bluff_is_unknown_not_inconsistent()

    print("All information-consistency tests passed.")


# check poison target resolution

from information_consistency import resolve_information_report_nights


def test_fortune_teller_three_day3_reports_map_nights_1_to_3():
    public = {
        "game_id": "synthetic",
        "player_seats": [1, 2, 3],
        "events": [
            {
                "event_id": 1,
                "round_number": 3,
                "phase": "day",
                "kind": "information_claim",
                "actor": 1,
                "target": None,
                "data": {
                    "ability": "Fortune Teller",
                    "reported_result": {
                        "players": [1, 2],
                        "demon_detected": True,
                    },
                },
            },
            {
                "event_id": 2,
                "round_number": 3,
                "phase": "day",
                "kind": "information_claim",
                "actor": 1,
                "target": None,
                "data": {
                    "ability": "Fortune Teller",
                    "reported_result": {
                        "players": [2, 3],
                        "demon_detected": False,
                    },
                },
            },
            {
                "event_id": 3,
                "round_number": 3,
                "phase": "day",
                "kind": "information_claim",
                "actor": 1,
                "target": None,
                "data": {
                    "ability": "Fortune Teller",
                    "reported_result": {
                        "players": [1, 3],
                        "demon_detected": True,
                    },
                },
            },
        ],
    }

    resolved = resolve_information_report_nights(public)
    assert [report.information_night for report in resolved] == [1, 2, 3]


def test_two_monk_day3_reports_map_nights_2_and_3():
    public = {
        "game_id": "synthetic",
        "player_seats": [1, 2, 3],
        "events": [
            {
                "event_id": 1,
                "round_number": 3,
                "phase": "day",
                "kind": "information_claim",
                "actor": 1,
                "target": None,
                "data": {
                    "ability": "Monk",
                    "reported_result": {"protected_player": 2},
                },
            },
            {
                "event_id": 2,
                "round_number": 3,
                "phase": "day",
                "kind": "information_claim",
                "actor": 1,
                "target": None,
                "data": {
                    "ability": "Monk",
                    "reported_result": {"protected_player": 3},
                },
            },
        ],
    }

    resolved = resolve_information_report_nights(public)
    assert [report.information_night for report in resolved] == [2, 3]


def test_different_abilities_are_not_combined():
    public = {
        "game_id": "synthetic",
        "player_seats": [1, 2, 3],
        "events": [
            {
                "event_id": 1,
                "round_number": 3,
                "phase": "day",
                "kind": "information_claim",
                "actor": 1,
                "target": None,
                "data": {
                    "ability": "Fortune Teller",
                    "reported_result": {
                        "players": [1, 2],
                        "demon_detected": True,
                    },
                },
            },
            {
                "event_id": 2,
                "round_number": 3,
                "phase": "day",
                "kind": "information_claim",
                "actor": 1,
                "target": None,
                "data": {
                    "ability": "Empath",
                    "checked_players": [2, 3],
                    "reported_result": {"evil_neighbors": 1},
                },
            },
        ],
    }

    resolved = resolve_information_report_nights(public)
    assert resolved[0].ability == "Fortune Teller"
    assert resolved[0].information_night == 3
    assert resolved[1].ability == "Empath"
    assert resolved[1].information_night == 3


def test_fortune_teller_yes_from_demon():
    roles = {
        1: "Fortune Teller",
        2: "Chef",
        3: "Monk",
        4: "Recluse",
        5: "Poisoner",
        6: "Imp",
    }
    world = make_world(
        roles,
        poison_targets={1: 2},  # Poison someone else, not FT seat 1.
    )
    public = make_public(roles)

    result = check_information_claim(
        world,
        make_event(
            101,
            1,
            "Fortune Teller",
            {"players": [2, 6], "demon_detected": True},
            night=1,
        ),
        public,
    )

    assert result.status == "consistent", result
    assert result.possible_values == (1,)


def test_fortune_teller_yes_can_be_red_herring():
    roles = {
        1: "Fortune Teller",
        2: "Chef",
        3: "Monk",
        4: "Recluse",
        5: "Poisoner",
        6: "Imp",
    }
    world = make_world(
        roles,
        poison_targets={1: 2},
    )
    world.fortune_teller_red_herring = 2
    public = make_public(roles)

    result = check_information_claim(
        world,
        make_event(
            102,
            1,
            "Fortune Teller",
            {"players": [2, 3], "demon_detected": True},
            night=1,
        ),
        public,
    )

    assert result.status == "consistent", result
    assert result.possible_values == (1,)


def test_fortune_teller_no_when_no_trigger_is_selected():
    roles = {
        1: "Fortune Teller",
        2: "Chef",
        3: "Monk",
        4: "Recluse",
        5: "Poisoner",
        6: "Imp",
    }
    world = make_world(
        roles,
        poison_targets={1: 2},
    )
    world.fortune_teller_red_herring = 1
    public = make_public(roles)

    result = check_information_claim(
        world,
        make_event(
            103,
            1,
            "Fortune Teller",
            {"players": [2, 3], "demon_detected": False},
            night=1,
        ),
        public,
    )

    assert result.status == "consistent", result
    assert result.possible_values == (0,)

def test_washerwoman_consistent():
    roles = {
        1: "Imp",
        2: "Poisoner",
        3: "Washerwoman",
        4: "Chef",
        5: "Recluse",
        6: "Saint",
    }
    world = make_world(roles, poison_targets={1: 4})
    public = make_public(roles)

    result = check_information_claim(
        world,
        make_event(
            201,
            3,
            "Washerwoman",
            {"players": [4, 5], "character": "Chef"},
            night=1,
        ),
        public,
    )
    assert result.status == "consistent", result


def test_washerwoman_impossible_clean_result():
    roles = {
        1: "Imp",
        2: "Poisoner",
        3: "Washerwoman",
        4: "Chef",
        5: "Recluse",
        6: "Saint",
    }
    world = make_world(roles, poison_targets={1: 4})
    public = make_public(roles)

    result = check_information_claim(
        world,
        make_event(
            202,
            3,
            "Washerwoman",
            {"players": [5, 6], "character": "Chef"},
            night=1,
        ),
        public,
    )
    assert result.status == "inconsistent", result


def test_investigator_consistent():
    roles = {
        1: "Imp",
        2: "Poisoner",
        3: "Investigator",
        4: "Baron",
        5: "Chef",
        6: "Butler",
    }
    world = make_world(roles, poison_targets={1: 5})
    public = make_public(roles)

    result = check_information_claim(
        world,
        make_event(
            203,
            3,
            "Investigator",
            {"players": [4, 5], "minion_character": "Baron"},
            night=1,
        ),
        public,
    )
    assert result.status == "consistent", result


def test_librarian_consistent():
    roles = {
        1: "Imp",
        2: "Poisoner",
        3: "Librarian",
        4: "Saint",
        5: "Chef",
        6: "Butler",
    }
    world = make_world(roles, poison_targets={1: 5})
    public = make_public(roles)

    result = check_information_claim(
        world,
        make_event(
            204,
            3,
            "Librarian",
            {"players": [4, 5], "outsider_character": "Saint"},
            night=1,
        ),
        public,
    )
    assert result.status == "consistent", result


def test_librarian_zero_outside_possible():
    roles = {
        1: "Imp",
        2: "Poisoner",
        3: "Librarian",
        4: "Chef",
        5: "Washerwoman",
        6: "Monk",
    }
    world = make_world(roles, poison_targets={1: 5})
    public = make_public(roles)

    result = check_information_claim(
        world,
        make_event(
            205,
            3,
            "Librarian",
            {"outsider_character": "0"},
            night=1,
        ),
        public,
    )
    assert result.status == "consistent", result