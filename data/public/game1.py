# Publicly reported game history.
# This file intentionally does not contain actual roles or hidden night actions.

def make_event(event_id, round_number, phase, kind,
               actor=None, target=None, data=None):
    return {
        "event_id": event_id,
        "round_number": round_number,
        "phase": phase,  # "day" or "night"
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

add(1, "day", "claim", actor=7, character="Chef")
add(
    1, "day", "information_claim", actor=7,
    ability="Chef",
    reported_result={"evil_neighbor_pairs": 1},
)

add(1, "day", "claim", actor=11, character="Fortune Teller")
add(1, "day", "claim", actor=12, character="Fortune Teller")
add(
    1, "day", "information_claim", actor=12,
    ability="Fortune Teller",
    reported_result={"players": [8, 10], "demon_detected": False},
)

add(1, "day", "claim", actor=2, character="Fortune Teller")
add(
    1, "day", "information_claim", actor=2,
    ability="Fortune Teller",
    reported_result={"players": [1, 3], "demon_detected": False},
)

add(1, "day", "claim", actor=3, character="Recluse")
add(1, "day", "claim", actor=6, character="Empath")
add(
    1, "day", "information_claim", actor=6,
    ability="Empath",
    checked_players=[5, 7],
    reported_result={"evil_neighbors": 0},
)

add(
    1, "day", "claim", actor=11,
    character="Fortune Teller",
    claim_type="denial",
)

add(
    1, "day", "reported_information", actor=7,
    source_player=None,
    ability="Fortune Teller",
    reported_result={
        "players": [5, 6],
        "demon_detected": True,
    },
)

add(
    1, "day", "reported_information", actor=2,
    source_player=None,
    ability="Chef",
    reported_result={"evil_neighbor_pairs": 0},
)

add(1, "day", "nomination", actor=7, target=9)
add(
    1, "day", "ability_trigger", actor=9, target=7,
    ability="Virgin",
)
add(
    1, "day", "execution", target=7,
    cause="Virgin ability",
)
add(
    1, "day", "death", target=7,
    cause="Virgin ability",
)


add(
    2, "night", "claim", actor=7,
    character="Chef",
    claim_type="denial",
)


# ---------------------------------------------------------------------
# Day 2
# ---------------------------------------------------------------------

add(2, "day", "death", target=2, cause="night death")

add(
    2, "day", "information_claim", actor=12,
    ability="Fortune Teller",
    reported_result={
        "players": [12, 3],
        "demon_detected": False,
    },
)

add(
    2, "day", "reported_information", actor=7,
    source_player=None,
    ability="Fortune Teller",
    reported_result={
        "players": [1, 6],
        "demon_detected": False,
    },
)

add(
    2, "day", "information_claim", actor=6,
    ability="Empath",
    checked_players=[5, 8],
    reported_result={"evil_neighbors": 0},
)

add(2, "day", "claim", actor=12, character="Librarian")
add(
    2, "day", "information_claim", actor=12,
    ability="Librarian",
    reported_result={
        "outsider_character": "Saint",
        "player_identity_given": False,
    },
)

add(2, "day", "claim", actor=8, character="Saint")

# Empath reports attributed to player 6.
add(
    2, "day", "information_claim", actor=6,
    ability="Empath",
    checked_players=[5, 7],
    reported_result={"for_day": 1, "evil_neighbors": 1},
)

add(
    2, "day", "information_claim", actor=6,
    ability="Empath",
    checked_players=[5, 8],
    reported_result={"for_day": 2, "evil_neighbors": 1},
)

add(2, "day", "claim", actor=5, character="Empath")

add(
    2, "day", "information_claim", actor=5,
    ability="Empath",
    checked_players=[4, 6],
    reported_result={"for_day": 1, "evil_neighbors": 1},
)

add(
    2, "day", "information_claim", actor=5,
    ability="Empath",
    checked_players=[4, 6],
    reported_result={"for_day": 2, "evil_neighbors": 1},
)

add(
    2, "day", "reported_claim", actor=2,
    source_player=11,
    character="Chef",
)

add(
    2, "day", "reported_information", actor=7,
    source_player=12,
    ability="Chef",
    reported_result={"evil_neighbor_pairs": 1},
)

add(2, "day", "nomination", actor=4, target=4)
add(
    2, "day", "vote", actor=None,
    nominee=4,
    voters=[1, 3, 4, 8, 9],
    source_reported_execution_marker=True,
)


add(2, "day", "nomination", actor=12, target=12)
add(
    2, "day", "vote", actor=None,
    nominee=12,
    voters=[3, 4, 6, 8],
    source_reported_execution_marker=False,
)
add(2, "day", "execution", target=4)
add(2, "day", "death", target=4, cause="execution")

# ---------------------------------------------------------------------
# Day 3
# ---------------------------------------------------------------------

add(3, "day", "death", target=1, cause="night death")

add(
    3, "day", "information_claim", actor=5,
    ability="Empath",
    reported_result={
        "players": [3, 6],
        "evil_neighbors": 0,
    },
)

add(3, "day", "claim", actor=10, character="Slayer")
add(3, "day", "claim", actor=3, character="Soldier")

add(
    3, "day", "reported_claim", actor=7,
    source_player=1,
    character="Fortune Teller",
)

add(3, "day", "claim", actor=2, character="Investigator")
add(
    3, "day", "information_claim", actor=2,
    ability="Investigator",
    reported_result={
        "players": [4, 5],
        "minion_character": "Poisoner",
    },
)

add(
    3, "day", "public_statement", actor=11,
    statement="The Monk is still alive.",
)

add(3, "day", "nomination", actor=12, target=6)
add(
    3, "day", "vote", actor=None,
    nominee=6,
    voters=[12],
    source_reported_execution_marker=False,
)

add(3, "day", "nomination", actor=6, target=12)
add(
    3, "day", "vote", actor=None,
    nominee=12,
    voters=[5, 6, 8, 9],
    source_reported_execution_marker=True,
)
add(3, "day", "execution", target=12)
add(3, "day", "death", target=12, cause="execution")


# ---------------------------------------------------------------------
# Day 4
# ---------------------------------------------------------------------

add(4, "day", "death", target=9, cause="night death")

add(4, "day", "claim", actor=7, character="Washerwoman")
add(
    4, "day", "information_claim", actor=7,
    ability="Washerwoman",
    reported_result={"statement": "Player 6 is good."},
)

add(
    4, "day", "information_claim", actor=5,
    ability="Empath",
    reported_result={
        "players": [3, 6],
        "evil_neighbors": 1,
    },
)

add(
    4, "day", "information_claim", actor=10,
    ability="Slayer",
    reported_result={
        "chosen_player": 8,
        "effect": "No effect",
    },
)

add(4, "day", "nomination", actor=6, target=3)
add(
    4, "day", "vote", actor=None,
    nominee=3,
    voters=[1, 6, 8, 10],
    source_reported_execution_marker=True,
)

add(4, "day", "nomination", actor=8, target=10)
add(
    4, "day", "vote", actor=None,
    nominee=10,
    voters=[3],
    source_reported_execution_marker=False,
)

add(4, "day", "nomination", actor=5, target=11)


add(
    4, "day", "claim", actor=11,
    character="Chef",
    claim_type="denial",
)

add(
    4, "day", "vote", actor=None,
    nominee=11,
    voters=[5],
    source_reported_execution_marker=False,
)

add(4, "day", "execution", target=3)
add(4, "day", "death", target=3, cause="execution")


# ---------------------------------------------------------------------
# Day 5
# ---------------------------------------------------------------------

add(5, "day", "claim", actor=11, character="Monk")
add(
    5, "day", "information_claim", actor=11,
    ability="Monk",
    reported_result={
        "protected_players_by_night": {
            2: 9,
            3: 9,
            4: 10,
            5: 5,
        },
    },
)

add(
    5, "day", "information_claim", actor=5,
    ability="Empath",
    reported_result={
        "players": [6, 10],
        "evil_neighbors": 1,
    },
)

add(5, "day", "claim", actor=6, character="Mayor")

add(
    5, "day", "reported_information", actor=6,
    source_player=7,
    ability="Washerwoman",
    reported_result={
        "character": "Mayor",
        "player": 6,
    },
)

# You confirmed there were no nominations this day.
add(
    5, "day", "day_summary",
    nominations=0,
    executions=0,
)

# ---------------------------------------------------------------------
# Day 6
# ---------------------------------------------------------------------

add(5, "night", "death", target=8, cause="night death")
add(5, "day", "claim", actor=2, character="Chef")
add(
    5, "day", "information_claim", actor=2,
    ability="Chef",
    reported_result={"evil_neighbor_pairs": 0},
)
add(5, "day", "nomination", actor=5, target=6)
add(
    5, "day", "vote", actor=None,
    nominee=6,
    voters=[3, 4, 5, 8],
    source_reported_execution_marker=True,
)

add(6, "day", "nomination", actor=6, target=5)
add(
    6, "day", "vote", actor=None,
    nominee=5,
    voters=[2, 6, 7, 9, 10, 11, 12],
    source_reported_execution_marker=True,
)

add(6, "day", "execution", target=5)
add(6, "day", "death", target=5, cause="execution")
add(6, "day", "game_end", winner="evil")


game_01_public = {
    "schema_version": 1,
    "game_id": "game_01",
    "player_seats": list(range(1, 13)),
    "events": events,
}
