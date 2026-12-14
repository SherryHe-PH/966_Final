# features.py
"""Build public-history features and verified action-opportunity rows.

This module must not read answer keys. It turns public transcripts into
features for training or inference.

An observed action is not automatically an action opportunity:
absence of a nomination or vote is only a negative example if the
opportunity and complete event log are known.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable


def _event_data(event: dict[str, Any]) -> dict[str, Any]:
    data = event.get("data")
    return data if isinstance(data, dict) else {}


def _claim_from_event(event: dict[str, Any]) -> str | None:
    """Get a claim's character from claim or reported_claim events."""
    data = _event_data(event)
    character = data.get("character")
    return character if isinstance(character, str) else None


def _alive_count(alive: set[int]) -> int:
    return len(alive)


def build_public_context_rows(
    public_record: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build one row per public event, with context from before that event.

    The result contains no hidden roles, alignments, or answer-key data.
    Event order follows event_id, as in botc_recorder exports.

    The context is deliberately kept simple and partly categorical. Encode
    categorical fields later in the model-fitting code, using training-fold
    data only.
    """
    game_id = public_record["game_id"]
    events = sorted(
        public_record.get("events", []),
        key=lambda event: event.get("event_id", -1),
    )

    alive = set(public_record.get("player_seats", []))
    current_claim: dict[int, str] = {}
    claim_count: Counter[int] = Counter()
    report_count: Counter[int] = Counter()
    nomination_count: Counter[int] = Counter()
    vote_count: Counter[int] = Counter()

    rows: list[dict[str, Any]] = []

    for event in events:
        actor = event.get("actor")
        target = event.get("target")
        kind = event.get("kind")
        data = _event_data(event)

        # Snapshot state before applying this event.
        features: dict[str, Any] = {
            "round_number": event.get("round_number"),
            "phase": event.get("phase"),
            "alive_count_before": _alive_count(alive),
            "actor_alive_before": (
                int(actor in alive) if isinstance(actor, int) else None
            ),
            "target_alive_before": (
                int(target in alive) if isinstance(target, int) else None
            ),
            "actor_prior_claim": (
                current_claim.get(actor) if isinstance(actor, int) else None
            ),
            "target_prior_claim": (
                current_claim.get(target) if isinstance(target, int) else None
            ),
            "actor_prior_claim_count": (
                claim_count[actor] if isinstance(actor, int) else None
            ),
            "actor_prior_report_count": (
                report_count[actor] if isinstance(actor, int) else None
            ),
            "actor_prior_nomination_count": (
                nomination_count[actor] if isinstance(actor, int) else None
            ),
            "actor_prior_vote_count": (
                vote_count[actor] if isinstance(actor, int) else None
            ),
        }

        if kind == "claim":
            features["claim_type"] = data.get("claim_type")
            features["claimed_character"] = data.get("character")
            previous = current_claim.get(actor) if isinstance(actor, int) else None
            features["claim_changed"] = int(
                previous is not None
                and previous != data.get("character")
            )

        elif kind == "reported_claim":
            features["claim_type"] = data.get("claim_type")
            features["claimed_character"] = data.get("character")
            features["source_player"] = data.get("source_player")
            previous = current_claim.get(actor) if isinstance(actor, int) else None
            features["claim_changed"] = int(
                previous is not None
                and previous != data.get("character")
            )

        elif kind in {"information_claim", "reported_information"}:
            features["ability"] = data.get("ability")
            features["reported_result"] = data.get("reported_result")
            if kind == "reported_information":
                features["source_player"] = data.get("source_player")

        elif kind == "nomination":
            features["nomination_target"] = target
            features["target_claimed_character"] = (
                current_claim.get(target) if isinstance(target, int) else None
            )

        elif kind == "vote":
            features["nominee"] = data.get("nominee")
            features["voters"] = list(data.get("voters", []))
            features["voter_count"] = len(features["voters"])
            nominee = data.get("nominee")
            features["nominee_claimed_character"] = (
                current_claim.get(nominee) if isinstance(nominee, int) else None
            )
            features["source_reported_execution_marker"] = data.get(
                "source_reported_execution_marker"
            )

        elif kind == "death":
            features["death_cause"] = data.get("cause")

        row = {
            "game_id": game_id,
            "event_id": event.get("event_id"),
            "round_number": event.get("round_number"),
            "phase": event.get("phase"),
            "kind": kind,
            "actor": actor,
            "target": target,
            "data": data,
            "features": features,
        }
        rows.append(row)

        # Update public state after extracting the pre-event context.
        if kind in {"claim", "reported_claim"} and isinstance(actor, int):
            character = _claim_from_event(event)
            claim_type = data.get("claim_type")

            if claim_type == "retraction":
                current_claim.pop(actor, None)
            elif character:
                current_claim[actor] = character

            claim_count[actor] += 1

        if kind in {"information_claim", "reported_information"}:
            if isinstance(actor, int):
                report_count[actor] += 1

        if kind == "nomination" and isinstance(actor, int):
            nomination_count[actor] += 1

        if kind == "vote":
            # In this recorder format, `voters` is the list of players
            # reported as voting for the nominee.
            for voter in data.get("voters", []):
                if isinstance(voter, int):
                    vote_count[voter] += 1

        if kind == "death" and isinstance(target, int):
            alive.discard(target)

    return rows


def build_observed_action_rows(
    public_record: dict[str, Any],
) -> list[dict[str, Any]]:
    """Extract action/report events that are explicitly present in the log.

    These rows describe observed events only. They do not represent the
    players who had an opportunity but did not act.
    """
    rows = []

    for row in build_public_context_rows(public_record):
        kind = row["kind"]

        if kind == "nomination":
            rows.append({
                **row,
                "action_type": "nomination",
                "observed_action": 1,
                "observed_target": row["target"],
            })

        elif kind == "vote":
            voters = row["data"].get("voters", [])
            for voter in voters:
                voter_features = dict(row["features"])
                voter_features["actor_alive_before"] = None
                voter_features["actor_prior_claim"] = None

                rows.append({
                    **row,
                    "actor": voter,
                    "action_type": "vote_for_nominee",
                    "observed_action": 1,
                    "observed_target": row["data"].get("nominee"),
                    "features": voter_features,
                })

        elif kind in {"claim", "reported_claim"}:
            rows.append({
                **row,
                "action_type": kind,
                "observed_action": 1,
                "observed_target": row["data"].get("character"),
            })

        elif kind in {"information_claim", "reported_information"}:
            rows.append({
                **row,
                "action_type": kind,
                "observed_action": 1,
                "observed_target": row["data"].get("reported_result"),
            })

    return rows


def build_binary_opportunity_rows(
    public_record: dict[str, Any],
    opportunities: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Build binary action rows from explicitly supplied opportunities.

    Each opportunity must identify a public event that anchors its context:

        {
            "event_id": 24,                  # context event ID
            "actor": 7,
            "action_type": "vote_for_nominee",
            "target": 10,                   # optional
            "observed": True,                # optional; inferred if omitted
        }

    Supported action types:
        - "nomination": observed if this actor nominated anyone that round
        - "vote_for_nominee": observed if this actor appears in the anchored
          vote event's `voters` list

    For vote opportunities, the anchored event must be the relevant vote
    event. Only supply an opportunity if you know this actor was eligible
    to vote. Do not assume every living player was eligible: for example,
    the Butler's vote depends on their master's vote.

    For nomination opportunities, provide rows only when you know the
    transcript is complete enough to treat a missing nomination as a zero.
    """
    context_rows = build_public_context_rows(public_record)
    context_by_event_id = {
        row["event_id"]: row
        for row in context_rows
        if row["event_id"] is not None
    }

    events_by_id = {
        event.get("event_id"): event
        for event in public_record.get("events", [])
        if event.get("event_id") is not None
    }

    all_events = public_record.get("events", [])
    rows = []

    for opportunity in opportunities:
        action_type = opportunity["action_type"]
        actor = opportunity["actor"]
        event_id = opportunity["event_id"]

        if event_id not in context_by_event_id:
            raise ValueError(
                f"Opportunity refers to unknown event_id {event_id!r}."
            )

        context = context_by_event_id[event_id]
        anchor_event = events_by_id[event_id]

        if action_type == "vote_for_nominee":
            if anchor_event.get("kind") != "vote":
                raise ValueError(
                    "A vote_for_nominee opportunity must be anchored to "
                    "a vote event."
                )

            voters = _event_data(anchor_event).get("voters", [])
            observed = int(actor in voters)

        elif action_type == "nomination":
            round_number = opportunity.get(
                "round_number", anchor_event.get("round_number")
            )
            observed = int(any(
                event.get("kind") == "nomination"
                and event.get("actor") == actor
                and event.get("round_number") == round_number
                for event in all_events
            ))

        else:
            raise ValueError(
                f"Unsupported binary action type: {action_type!r}"
            )

        # An explicitly supplied value can be used for other action types
        # in the future, but reject disagreement for currently derived ones.
        if "observed" in opportunity:
            supplied = int(bool(opportunity["observed"]))
            if supplied != observed:
                raise ValueError(
                    f"Supplied observed={supplied} disagrees with the "
                    f"transcript-derived value {observed}."
                )

        rows.append({
            "game_id": public_record["game_id"],
            "event_id": event_id,
            "round_number": opportunity.get(
                "round_number", context["round_number"]
            ),
            "actor": actor,
            "action_type": action_type,
            "target": opportunity.get("target"),
            "observed_action": observed,
            "features": dict(context["features"]),
        })

    return rows