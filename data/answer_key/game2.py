game_02_public = {
    "schema_version": 1,
    "game_id": "game_02",
    "player_seats": list(range(1, 13)),
    "events": events,
}
data/answer_keys/train/game_02.py
python


game_02_answer_key = {
    "schema_version": 1,
    "game_id": "game_02",
    "player_count": 12,

    "initial_roles": {
        1: {"actual_role": "Ravenkeeper"},
        2: {"actual_role": "Fortune Teller"},
        3: {"actual_role": "Monk"},
        4: {"actual_role": "Scarlet Woman"},
        5: {"actual_role": "Recluse"},
        6: {"actual_role": "Empath"},
        7: {"actual_role": "Poisoner"},
        8: {"actual_role": "Imp"},
        9: {"actual_role": "Librarian"},
        10: {
            "actual_role": "Drunk",
            "believed_character": "Chef",
        },
        11: {"actual_role": "Undertaker"},
        12: {"actual_role": "Slayer"},
    },

    "role_changes": [
        {
            "round_number": 1,
            "phase": "day",
            "player": 4,
            "from_role": "Scarlet Woman",
            "to_role": "Imp",
            "trigger": "Player 8, the original Imp, was executed.",
        },
    ],

    "drunk_player": 10,

    "poisoner": {
        "player": 7,
        "targets_by_night": {
            1: 9,
            2: 11,
            3: 12,
        },
    },

    # First-night information is stored separately from later night actions.
    "first_night_information": {
        "librarian": {
            "player": 9,
            "poisoned": True,
            "information_given": {
                "players": [4, 7],
                "outsider_character": "Saint",
                "note": "False information due to poisoning.",
            },
        },
        "drunk_chef": {
            "player": 10,
            "believed_character": "Chef",
            "information_given": {
                "evil_neighbor_pairs": 0,
            },
        },
        "empath": {
            "player": 6,
            "players_checked": [5, 7],
            "information_given": {
                "evil_neighbors": 1,
            },
        },
        "fortune_teller": {
            "player": 2,
            "players_checked": [4, 10],
            "information_given": {
                "demon_detected": False,
            },
        },
    },

    "night_actions": {
        1: {
            "poisoner": {
                "player": 7,
                "target": 9,
            },
        },
        2: {
            "monk": {
                "player": 3,
                "protected_player": 1,
            },
            "poisoner": {
                "player": 7,
                "target": 11,
            },
            "imp": {
                "player": 4,
                "killed_player": 10,
            },
            "empath": {
                "player": 6,
                "checked_players": [5, 7],
                "information_given": {
                    "evil_neighbors": 1,
                },
            },
            "fortune_teller": {
                "player": 2,
                "checked_players": [6, 11],
                "information_given": {
                    "demon_detected": False,
                },
            },
            "undertaker": {
                "player": 11,
                "poisoned": True,
                "information_given": {
                    "executed_player": 8,
                    "character": "Butler",
                    "note": "False information due to poisoning.",
                },
            },
        },
        3: {
            "poisoner": {
                "player": 7,
                "target": 12,
            },
            "monk": {
                "player": 3,
                "protected_player": 4,
            },
            "imp": {
                "player": 4,
                "killed_player": 9,
            },
            "fortune_teller": {
                "player": 2,
                "checked_players": [3, 7],
                "information_given": {
                    "demon_detected": True,
                    "note": "Player 3 is the Fortune Teller's red herring.",
                },
            },
            "undertaker": {
                "player": 11,
                "information_given": {
                    "executed_player": 6,
                    "character": "Empath",
                },
            },
        },
        4: {
            "monk": {
                "player": 3,
                "protected_player": 5,
            },
            "imp": {
                "player": 4,
                "killed_player": 3,
            },
            "fortune_teller": {
                "player": 2,
                "checked_players": [1, 12],
                "information_given": {
                    "demon_detected": False,
                },
            },
            "undertaker": {
                "player": 11,
                "information_given": {
                    "executed_player": 7,
                    "character": "Poisoner",
                },
            },
        },
        5: {
            "imp": {
                "player": 4,
                "killed_player": 11,
            },
            "fortune_teller": {
                "player": 2,
                "checked_players": [2, 11],
                "information_given": {
                    "demon_detected": False,
                },
            },
        },
    },

    "executions": {
        1: 8,
        2: 6,
        3: 7,
        4: 5,
        5: 12,
    },

    "night_deaths": {
        2: 10,
        3: 9,
        4: 3,
        5: 11,
    },

    "winner": "evil",
}
