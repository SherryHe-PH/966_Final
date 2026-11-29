game_01_answer_key = {
    "schema_version": 1,
    "game_id": "game_01",
    "player_count": 12,

    # Roles at the start of the game.
    "initial_roles": {
        1: {
            "actual_role": "Drunk",
            "believed_character": "Fortune Teller",
        },
        2: {"actual_role": "Chef"},
        3: {"actual_role": "Soldier"},
        4: {"actual_role": "Recluse"},
        5: {"actual_role": "Empath"},
        6: {"actual_role": "Mayor"},
        7: {"actual_role": "Washerwoman"},
        8: {"actual_role": "Scarlet Woman"},
        9: {"actual_role": "Virgin"},
        10: {"actual_role": "Poisoner"},
        11: {"actual_role": "Monk"},
        12: {"actual_role": "Imp"},
    },

    # Role changes during the game.
    "role_changes": [
        {
            "round_number": 3,
            "phase": "day",
            "player": 8,
            "from_role": "Scarlet Woman",
            "to_role": "Imp",
            "trigger": "The original Imp, player 12, died.",
        },
        {
            "round_number": 6,
            "phase": "night",
            "player": 10,
            "from_role": "Poisoner",
            "to_role": "Imp",
            "trigger": "The current Imp, player 8, died.",
        },
    ],

    "drunk_player": 1,

    # Poisoner choices recorded in the source notes.
    "poisoner": {
        "player": 10,
        "targets_by_night": {
            1: 11,
            2: 6,
            3: 6,
            4: 5,
            5: 6,
            6: 6,
        },
    },

    # Information actually given by the Storyteller, not public claims.
    "first_night_information": {
        "washerwoman": {
            "player": 7,
            "players_shown": [3, 6],
            "character_shown": "Mayor",
        },
        "chef": {
            "player": 2,
            "evil_neighbor_pairs": 0,
        },
        "empath": {
            "player": 5,
            "players_checked": [4, 6],
            "evil_neighbors": 1,
            "note": "The Recluse may register as evil.",
        },
        "drunk_fortune_teller": {
            "player": 1,
            "believed_character": "Fortune Teller",
            "players_chosen": [5, 6],
            "information_given": {"demon_detected": True},
        },
    },

    "night_actions": {
        1: {
            "poisoner": {"player": 10, "target": 11},
        },
        2: {
            "poisoner": {"player": 10, "target": 6},
            "monk": {"player": 11, "protected_player": 9},
            "imp": {"player": 12, "killed_player": 2},
            "empath": {
                "player": 5,
                "players_checked": [4, 6],
                "information_given": {"evil_neighbors": 1},
            },
            "drunk_fortune_teller": {
                "player": 1,
                "players_chosen": [1, 6],
                "information_given": {"demon_detected": False},
            },
        },
        3: {
            "poisoner": {"player": 10, "target": 6},
            "monk": {"player": 11, "protected_player": 9},
            "imp": {"player": 12, "killed_player": 1},
            "empath": {
                "player": 5,
                "players_checked": [3, 6],
                "information_given": {"evil_neighbors": 0},
            },
        },
        4: {
            "poisoner": {"player": 10, "target": 5},
            "monk": {"player": 11, "protected_player": 10},
            "imp": {"player": 8, "killed_player": 9},
            "empath": {
                "player": 5,
                "players_checked": [3, 6],
                "information_given": {"evil_neighbors": 1},
                "poisoned": True,
            },
        },
        5: {
            "poisoner": {"player": 10, "target": 6},
            "monk": {"player": 11, "protected_player": 5},
            "imp": {"player": 8, "killed_player": 11},
            "empath": {
                "player": 5,
                "players_checked": [6, 10],
                "information_given": {"evil_neighbors": 1},
            },
        },
        6: {
            "poisoner": {"player": 10, "target": 6},
            "imp": {
                "player": 8,
                "killed_player": 8,
                "note": "Player 10 became the new Imp after player 8 died.",
            },
            "empath": {
                "player": 5,
                "players_checked": [6, 10],
                "information_given": {"evil_neighbors": 1},
            },
        },
    },

    "executions": {
        1: 7,
        2: 4,
        3: 12,
        4: 3,
        6: 5,
    },

    "execution_causes": {
        1: {"player": 7, "cause": "Virgin ability"},
    },

    "night_deaths": {
        2: 2,
        3: 1,
        4: 9,
        5: 11,
        6: 8,
    },

    "winner": "evil",
}
