# Publicly reported history only.
# Do not add actual roles or hidden Storyteller information here.

def make_event(event_id, round_number, phase, kind,
               actor=None, target=None, data=None):
    return {
        "event_id": event_id,
        "round_number": round_number,
        "phase": phase,
        "kind": kind,
        "actor": actor,
        "target": target,
        "data": data or {},
    }


events = []


def add(round_number, phase, kind, actor=None, target=None, **data):
    events.append(
        make_event(
            event_id=len(events),
            round_number=round_number,
            phase=phase,
            kind=kind,
            actor=actor,
            target=target,
            data=data,
        )
    )


# ---------------------------------------------------------------------
# Day 1
# ---------------------------------------------------------------------

add(1, "day", "claim", actor=1, character="Fortune Teller")

add(
    1, "day", "information_claim", actor=7,
    ability="Fortune Teller",
    reported_result={
        "players": [4, 5],
        "demon_detected": True,
    },
)

add(
    1, "day", "reported_claim", actor=7,
    source_player=None,
    character="Monk",
)

add(1, "day", "claim", actor=7, character="Outsider")
add(1, "day", "claim", actor=8, character="Outsider")
add(1, "day", "claim", actor=4, character="Outsider")
add(1, "day", "claim", actor=10, character="Outsider")

add(1, "day", "claim", actor=7, character="Saint")
add(1, "day", "claim", actor=8, character="Butler")
add(1, "day", "claim", actor=5, character="Recluse")

add(
    1, "day", "reported_claim", actor=5,
    source_player=4,
    character="Saint",
)

add(1, "day", "nomination", actor=4, target=7)
add(1, "day", "claim", actor=4, character="Saint")
add(
    1, "day", "vote", actor=None,
    nominee=7,
    voters=[4],
    source_reported_execution_marker=False,
)

add(1, "day", "nomination", actor=5, target=8)
add(
    1, "day", "reported_information", actor=8,
    source_player=9,
    ability="Librarian",
    reported_result={
        "players": [8],
        "outsider_character": "Butler",
    },
)

add(
    1, "day", "vote", actor=None,
    nominee=8,
    voters=[1, 2, 3, 4, 5, 6, 9, 10, 11],
    source_reported_execution_marker=True,
)



add(1, "day", "nomination", actor=12, target=5)
add(1, "day", "claim", actor=12, character="Undertaker")
add(
    1, "day", "vote", actor=None,
    nominee=5,
    voters=[4, 6, 7, 8, 9, 10, 12],
    source_reported_execution_marker=False,
)

add(1, "day", "nomination", actor=7, target=9)
add(1, "day", "claim", actor=9, character="Librarian")
add(
    1, "day", "information_claim", actor=9,
    ability="Librarian",
    reported_result={
        "players": [4, 7],
        "outsider_character": "Saint",
    },
)
add(
    1, "day", "vote", actor=None,
    nominee=9,
    voters=[7, 9],
    source_reported_execution_marker=False,
)
add(1, "day", "execution", target=8)
add(1, "day", "death", target=8, cause="execution")

# ---------------------------------------------------------------------
# Day 2
# ---------------------------------------------------------------------

add(2, "day", "death", target=10, cause="night death")

add(
    2, "day", "information_claim", actor=1,
    ability="Fortune Teller",
    reported_result={
        "players": [6, 9],
        "demon_detected": True,
    },
)

add(2, "day", "claim", actor=6, character="Empath")
add(
    2, "day", "information_claim", actor=6,
    ability="Empath",
    reported_result={
        "reported_night_results": [
            {
                "night": 1,
                "checked_players": [5, 7],
                "evil_neighbors": 1,
            },
            {
                "night": 2,
                "checked_players": [5, 7],
                "evil_neighbors": 1,
            },
        ],
    },
)

add(2, "day", "claim", actor=2, character="Fortune Teller")
add(
    2, "day", "information_claim", actor=2,
    ability="Fortune Teller",
    reported_result={
        "reported_night_results": [
            {
                "night": 1,
                "players": [4, 10],
                "demon_detected": False,
            },
            {
                "night": 2,
                "players": [6, 11],
                "demon_detected": False,
            },
        ],
    },
)

add(2, "day", "nomination", actor=5, target=5)
add(
    2, "day", "vote", actor=None,
    nominee=5,
    voters=[11, 12, 1],
    source_reported_execution_marker=False,
)

add(2, "day", "nomination", actor=4, target=12)
add(
    2, "day", "reported_information", actor=12,
    source_player=None,
    ability="Chef",
    reported_result={"evil_neighbor_pairs": 0},
)
add(
    2, "day", "vote", actor=None,
    nominee=12,
    voters=[4, 5, 11],
    source_reported_execution_marker=False,
)

add(2, "day", "nomination", actor=1, target=6)
add(
    2, "day", "vote", actor=None,
    nominee=6,
    voters=[1, 3, 4, 6, 12],
    source_reported_execution_marker=True,
)

add(2, "day", "nomination", actor=12, target=11)
add(
    2, "day", "reported_information", actor=12,
    source_player=10,
    ability="Chef",
    reported_result={"evil_neighbor_pairs": 0},
)
add(
    2, "day", "vote", actor=None,
    nominee=11,
    voters=[5, 7],
    source_reported_execution_marker=False,
)
add(2, "day", "execution", target=6)
add(2, "day", "death", target=6, cause="execution")

# ---------------------------------------------------------------------
# Day 3
# ---------------------------------------------------------------------

add(3, "day", "death", target=9, cause="night death")

add(
    3, "day", "information_claim", actor=2,
    ability="Fortune Teller",
    reported_result={
        "players": [3, 7],
        "demon_detected": True,
    },
)

add(
    3, "day", "information_claim", actor=11,
    ability="Undertaker",
    reported_result={
        "executed_player": 6,
        "character": "Empath",
    },
)

add(3, "day", "nomination", actor=1, target=7)


add(
    3, "day", "vote", actor=None,
    nominee=7,
    voters=[1, 2, 3, 4, 5, 11],
    source_reported_execution_marker=True,
)

add(3, "day", "nomination", actor=12, target=5)
add(3, "day", "claim", actor=3, character="Monk")
add(
    3, "day", "claim", actor=12,
    character="Slayer",
    additional_claimed_action={
        "chosen_player": 5,
        "reported_effect": "No effect",
    },
)

add(3, "day", "execution", target=7)
add(3, "day", "death", target=7, cause="execution")


# ---------------------------------------------------------------------
# Day 4
# ---------------------------------------------------------------------

add(4, "day", "death", target=3, cause="night death")

add(
    4, "day", "information_claim", actor=11,
    ability="Undertaker",
    reported_result={
        "executed_player": 7,
        "character": "Poisoner",
    },
)

add(4, "day", "claim", actor=1, character="Ravenkeeper")

add(
    4, "day", "information_claim", actor=3,
    ability="Monk",
    reported_result={
        "protected_players_by_night": {
            2: 1,
            3: 4,
            4: 5,
        },
    },
)

add(
    4, "day", "information_claim", actor=2,
    ability="Fortune Teller",
    reported_result={
        "players": [1, 12],
        "demon_detected": False,
    },
)

add(4, "day", "nomination", actor=12, target=5)
add(
    4, "day", "vote", actor=None,
    nominee=5,
    voters=[1, 2, 10, 12],
    source_reported_execution_marker=True,
)
add(4, "day", "execution", target=5)
add(4, "day", "death", target=5, cause="execution")


# ---------------------------------------------------------------------
# Day 5
# ---------------------------------------------------------------------

add(5, "day", "death", target=11, cause="night death")

add(
    5, "day", "information_claim", actor=2,
    ability="Fortune Teller",
    reported_result={
        "players": [2, 11],
        "demon_detected": False,
    },
)

add(5, "day", "nomination", actor=1, target=2)
add(
    5, "day", "vote", actor=None,
    nominee=2,
    voters=[1, 3, 4],
    source_reported_execution_marker=True,
)

add(5, "day", "nomination", actor=12, target=4)
add(
    5, "day", "vote", actor=None,
    nominee=4,
    voters=[12],
    source_reported_execution_marker=False,
)

add(5, "day", "nomination", actor=4, target=12)


add(
    5, "day", "vote", actor=None,
    nominee=12,
    voters=[1, 2, 4, 5, 6, 8, 9, 11],
    source_reported_execution_marker=True,
)


add(5, "day", "execution", target=12)
add(5, "day", "death", target=12, cause="execution")
add(5, "day", "game_end", winner="evil")


