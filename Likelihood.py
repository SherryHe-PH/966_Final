from collections import Counter, defaultdict
from dataclasses import dataclass
import math
from typing import Any, Iterable

from roles import ROLES, get_role

# for vote model
import json
from pathlib import Path


#---------------------------------------------------
# claim model 


NO_PREVIOUS_CLAIM = "<NO_PREVIOUS_CLAIM>"

CLAIM_TYPES = ("claim", "denial", "retraction")
GENERIC_CLAIMS = ("Townsfolk", "Outsider", "Minion", "Demon")
UNKNOWN_CLAIM = "<UNKNOWN_CLAIM>"
NO_CHARACTER = "<NO_CHARACTER>"

CLAIM_LABELS = (
    tuple(role.name for role in ROLES)
    + GENERIC_CLAIMS
    + (UNKNOWN_CLAIM, NO_CHARACTER)
)

OUTCOMES = tuple(
    f"{claim_type}::{label}"
    for claim_type in CLAIM_TYPES
    for label in CLAIM_LABELS
)


def _normalized_claim_label(value: Any) -> str:
    """Return a canonical role/category label for a public claim."""
    if not isinstance(value, str) or not value.strip():
        return NO_CHARACTER

    value = value.strip()

    try:
        return get_role(value).name
    except ValueError:
        pass

    for generic in GENERIC_CLAIMS:
        if value.casefold() == generic.casefold():
            return generic

    return UNKNOWN_CLAIM


def _claim_outcome(event: dict[str, Any]) -> str:
    """Encode a claim event as, for example, 'claim::Fortune Teller'."""
    data = event.get("data", {})
    if not isinstance(data, dict):
        data = {}

    raw_type = data.get("claim_type", "claim")
    claim_type = raw_type if raw_type in CLAIM_TYPES else "claim"
    label = _normalized_claim_label(data.get("character"))

    return f"{claim_type}::{label}"


def _actual_role_at_event(
    answer_key: dict[str, Any],
    player: int,
    round_number: int,
    phase: str,
) -> str:
    """Get a player's training-label role at the time of a public event."""
    initial_roles = answer_key.get("initial_roles", {})

    # Handles integer keys from exported Python records and string keys
    # if the answer key has been loaded from JSON.
    player_info = initial_roles.get(player)
    if player_info is None:
        player_info = initial_roles.get(str(player))

    if not isinstance(player_info, dict) or not player_info.get("actual_role"):
        raise ValueError(
            f"{answer_key.get('game_id')}: no initial role recorded "
            f"for player {player}."
        )

    role_name = player_info["actual_role"]
    query_time = (round_number, 0 if phase == "day" else 1)

    changes = sorted(
        (
            change
            for change in answer_key.get("role_changes", [])
            if int(change["player"]) == player
        ),
        key=lambda change: (
            int(change["round_number"]),
            0 if change["phase"] == "day" else 1,
        ),
    )

    for change in changes:
        change_time = (
            int(change["round_number"]),
            0 if change["phase"] == "day" else 1,
        )
        if change_time <= query_time:
            role_name = change["to_role"]

    # Validate and return the catalog's canonical role name.
    return get_role(role_name).name

@dataclass(frozen=True)
class SequenceClaimObservation:
    """A claim plus its public sequence context.

    actual_role is a training label; do not expose it to inference.
    """
    game_id: str
    actor: int
    actual_role: str
    role_group: str
    day_bucket: str
    previous_claim_outcome: str
    outcome: str


def _day_bucket(round_number: int) -> str:
    """Use a coarse day grouping to avoid sparse exact-day estimates."""
    return "day_1" if round_number == 1 else "day_2_plus"


def extract_sequence_claim_observations(
    public_record: dict[str, Any],
    answer_key: dict[str, Any],
) -> list[SequenceClaimObservation]:
    """Extract direct claims with the player's preceding direct claim."""
    if public_record.get("game_id") != answer_key.get("game_id"):
        raise ValueError("Public record and answer key game IDs differ.")

    events = sorted(
        public_record.get("events", []),
        key=lambda event: event.get("event_id", -1),
    )

    previous_by_player: dict[int, str] = {}
    observations = []

    for event in events:
        if event.get("kind") != "claim":
            continue

        actor = event.get("actor")
        if not isinstance(actor, int):
            continue

        round_number = int(event.get("round_number", 1))
        phase = event.get("phase", "day")

        role_name = _actual_role_at_event(
            answer_key,
            actor,
            round_number,
            phase,
        )
        role_group = get_role(role_name).character_type.value
        outcome = _claim_outcome(event)

        observations.append(
            SequenceClaimObservation(
                game_id=public_record["game_id"],
                actor=actor,
                actual_role=role_name,
                role_group=role_group,
                day_bucket=_day_bucket(round_number),
                previous_claim_outcome=previous_by_player.get(
                    actor, NO_PREVIOUS_CLAIM
                ),
                outcome=outcome,
            )
        )

        # A retraction is itself the previous public claim event. This lets
        # the model learn what claims tend to follow a retraction.
        previous_by_player[actor] = outcome

    return observations


def collect_sequence_claim_observations(
    game_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
) -> list[SequenceClaimObservation]:
    observations = []

    for game_id, (public_record, answer_key) in sorted(game_pairs.items()):
        if public_record.get("game_id") != game_id:
            raise ValueError(f"Public record ID mismatch for {game_id!r}.")
        if answer_key.get("game_id") != game_id:
            raise ValueError(f"Answer-key ID mismatch for {game_id!r}.")

        observations.extend(
            extract_sequence_claim_observations(public_record, answer_key)
        )

    return observations


class ClaimSequenceLikelihoodModel:
    """Smoothed likelihood of a claim given role, day, and prior claim.

    The model backs off from a sparse role/day/previous-claim context to:
        role + day
        role + previous claim
        role overall
        role category
        global claim distribution

    It estimates claim content conditional on a claim being made. It does not
    treat silence as evidence.
    """

    def __init__(
        self,
        *,
        role_prior_strength: float = 8.0,
        context_prior_strength: float = 8.0,
        group_prior_strength: float = 16.0,
        base_prior_strength: float = 1.0,
    ):
        self.role_prior_strength = role_prior_strength
        self.context_prior_strength = context_prior_strength
        self.group_prior_strength = group_prior_strength
        self.base_prior_strength = base_prior_strength

        self.global_counts = Counter()
        self.group_counts = defaultdict(Counter)
        self.role_counts = defaultdict(Counter)
        self.role_day_counts = defaultdict(Counter)
        self.role_previous_counts = defaultdict(Counter)
        self.context_counts = defaultdict(Counter)

        self.is_fitted = False

    @staticmethod
    def _smooth(
        counts: Counter,
        prior: dict[str, float],
        strength: float,
    ) -> dict[str, float]:
        total = sum(counts.values())
        denominator = total + strength

        return {
            outcome: (
                counts.get(outcome, 0) + strength * prior[outcome]
            ) / denominator
            for outcome in OUTCOMES
        }

    def fit(
        self,
        observations: Iterable[SequenceClaimObservation],
        *,
        exclude_game_ids: set[str] | None = None,
    ) -> "ClaimSequenceLikelihoodModel":
        self.global_counts.clear()
        self.group_counts.clear()
        self.role_counts.clear()
        self.role_day_counts.clear()
        self.role_previous_counts.clear()
        self.context_counts.clear()

        excluded = exclude_game_ids or set()

        for obs in observations:
            if obs.game_id in excluded:
                continue
            if obs.outcome not in OUTCOMES:
                raise ValueError(f"Unknown claim outcome: {obs.outcome!r}")

            role = get_role(obs.actual_role).name

            self.global_counts[obs.outcome] += 1
            self.group_counts[obs.role_group][obs.outcome] += 1
            self.role_counts[role][obs.outcome] += 1
            self.role_day_counts[
                (role, obs.day_bucket)
            ][obs.outcome] += 1
            self.role_previous_counts[
                (role, obs.previous_claim_outcome)
            ][obs.outcome] += 1
            self.context_counts[
                (role, obs.day_bucket, obs.previous_claim_outcome)
            ][obs.outcome] += 1

        uniform = {outcome: 1.0 / len(OUTCOMES) for outcome in OUTCOMES}
        self.global_distribution = self._smooth(
            self.global_counts,
            uniform,
            self.base_prior_strength,
        )
        self.is_fitted = True
        return self

    def _distribution(
        self,
        candidate_role: str,
        day_bucket: str,
        previous_claim_outcome: str,
    ) -> dict[str, float]:
        if not self.is_fitted:
            raise RuntimeError("Call fit() before scoring.")

        role = get_role(candidate_role).name
        group = get_role(role).character_type.value

        group_dist = self._smooth(
            self.group_counts[group],
            self.global_distribution,
            self.group_prior_strength,
        )
        role_dist = self._smooth(
            self.role_counts[role],
            group_dist,
            self.role_prior_strength,
        )
        role_day_dist = self._smooth(
            self.role_day_counts[(role, day_bucket)],
            role_dist,
            self.context_prior_strength,
        )
        role_previous_dist = self._smooth(
            self.role_previous_counts[(role, previous_claim_outcome)],
            role_dist,
            self.context_prior_strength,
        )

        # Use both partial contexts as the prior for the most-specific
        # role + day + previous-claim context.
        context_prior = {
            outcome: (
                role_day_dist[outcome] + role_previous_dist[outcome]
            ) / 2
            for outcome in OUTCOMES
        }

        return self._smooth(
            self.context_counts[
                (role, day_bucket, previous_claim_outcome)
            ],
            context_prior,
            self.context_prior_strength,
        )

    def score_claim_events(
        self,
        candidate_role: str,
        claim_events: Iterable[dict[str, Any]],
    ) -> float:
        """Sum log likelihoods for one player's public direct-claim sequence."""
        events = sorted(
            (
                event for event in claim_events
                if event.get("kind") == "claim"
            ),
            key=lambda event: event.get("event_id", -1),
        )

        score = 0.0
        previous = NO_PREVIOUS_CLAIM

        for event in events:
            round_number = int(event.get("round_number", 1))
            bucket = _day_bucket(round_number)
            outcome = _claim_outcome(event)

            distribution = self._distribution(
                candidate_role,
                bucket,
                previous,
            )
            score += math.log(distribution[outcome])
            previous = outcome

        return score

    def candidate_log_likelihoods(
        self,
        claim_events: Iterable[dict[str, Any]],
        candidate_roles: Iterable[str] | None = None,
    ) -> dict[str, float]:
        """Score one claim sequence under each candidate actual role."""
        if candidate_roles is None:
            candidate_roles = [role.name for role in ROLES]

        events = list(claim_events)
        return {
            get_role(role).name: self.score_claim_events(role, events)
            for role in candidate_roles
        }


def fit_claim_model(
    training_game_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
    *,
    exclude_game_ids: set[str] | None = None,
    role_prior_strength: float = 8.0,
    context_prior_strength: float = 8.0,
    group_prior_strength: float = 16.0,
    base_prior_strength: float = 1.0,
) -> ClaimSequenceLikelihoodModel:
    """Convenience function to extract training claims and fit the model."""
    observations = collect_sequence_claim_observations(training_game_pairs)

    model = ClaimSequenceLikelihoodModel(
        role_prior_strength=role_prior_strength,
        context_prior_strength=context_prior_strength,
        group_prior_strength=group_prior_strength,
        base_prior_strength=base_prior_strength,
    )
    model.fit(
        observations,
        exclude_game_ids=exclude_game_ids,
    )
    return model


if __name__ == "__main__":
    print(
        "This module defines the claim likelihood model. "
        "Load game records and call fit_claim_model() from your "
        "training or evaluation script."
    )

def explain_claim_sequence(
    model,
    candidate_role: str,
    claim_events,
) -> None:
    """Print each claim's contribution to a candidate role's log score."""
    events = sorted(
        (
            event for event in claim_events
            if event.get("kind") == "claim"
        ),
        key=lambda event: event.get("event_id", -1),
    )

    previous = NO_PREVIOUS_CLAIM
    total = 0.0

    for event in events:
        bucket = _day_bucket(int(event.get("round_number", 1)))
        outcome = _claim_outcome(event)

        distribution = model._distribution(
            candidate_role,
            bucket,
            previous,
        )
        probability = distribution[outcome]
        contribution = math.log(probability)
        total += contribution

        print(
            f"event={event.get('event_id')} "
            f"day={event.get('round_number')} "
            f"previous={previous!r} "
            f"claim={outcome!r} "
            f"P={probability:.4f} "
            f"logP={contribution:.3f}"
        )
        previous = outcome

    print(f"Total log likelihood for {candidate_role}: {total:.3f}")


#------------------------------------------------------------------------
#--------------------------------------------------------------------------

#Vote Model

# build_vote_annotations.py
"""Infer known/uncertain voter eligibility for training and diagnostics.

Reads public transcripts plus hidden answer keys.
Writes training-side annotations; never writes them into public transcripts.
"""
@dataclass(frozen=True)
class VoteObservation:
    """One known-eligible player's yes/abstain opportunity.

    Role fields are training labels. Do not expose them to inference.
    """
    game_id: str
    event_id: int
    round_number: int
    voter: int
    nominee: int
    voter_role: str
    nominee_role: str
    day_bucket: str
    same_team: bool
    vote: int  # 1 = voted yes; 0 = abstained


def _role_at_vote_event(
    answer_key: dict[str, Any],
    player: int,
    event: dict[str, Any],
) -> str:
    """Return the player's actual role at the time of the vote."""
    initial_roles = answer_key.get("initial_roles", {})

    player_info = initial_roles.get(player)
    if player_info is None:
        player_info = initial_roles.get(str(player))

    if not isinstance(player_info, dict) or not player_info.get("actual_role"):
        raise ValueError(
            f"{answer_key.get('game_id')}: no initial role recorded "
            f"for player {player}."
        )

    role_name = player_info["actual_role"]
    event_time = (
        int(event.get("round_number", 1)),
        0 if event.get("phase", "day") == "day" else 1,
    )

    role_changes = sorted(
        (
            change
            for change in answer_key.get("role_changes", [])
            if int(change["player"]) == player
        ),
        key=lambda change: (
            int(change["round_number"]),
            0 if change["phase"] == "day" else 1,
        ),
    )

    for change in role_changes:
        change_time = (
            int(change["round_number"]),
            0 if change["phase"] == "day" else 1,
        )
        if change_time <= event_time:
            role_name = change["to_role"]

    return get_role(role_name).name


def _vote_day_bucket(round_number: int) -> str:
    """Coarse time feature, to avoid sparse estimates for each day."""
    return "day_1" if round_number == 1 else "day_2_plus"


def extract_vote_observations(
    public_record: dict[str, Any],
    answer_key: dict[str, Any],
    vote_annotations: dict[str, Any],
) -> list[VoteObservation]:
    """Join public vote events to their training-only eligibility annotations.

    Only known-eligible voters become observations. Uncertain voters are
    omitted. An eligible player in `yes_voters` gets vote=1; an eligible
    player absent from that complete list abstained and gets vote=0.
    """
    game_id = public_record.get("game_id")

    if game_id != answer_key.get("game_id"):
        raise ValueError("Public record and answer key game IDs differ.")
    if game_id != vote_annotations.get("game_id"):
        raise ValueError("Public record and vote-annotation game IDs differ.")

    annotations_by_event = {}
    for annotation in vote_annotations.get("votes", []):
        event_id = annotation.get("event_id")
        if event_id is not None:
            annotations_by_event[int(event_id)] = annotation

    observations: list[VoteObservation] = []

    events = sorted(
        public_record.get("events", []),
        key=lambda event: event.get("event_id", -1),
    )

    for event in events:
        if event.get("kind") != "vote":
            continue

        event_id = int(event.get("event_id", -1))
        annotation = annotations_by_event.get(event_id)

        if annotation is None:
            raise ValueError(
                f"{game_id} event {event_id}: no vote annotation found."
            )

        if not annotation.get("valid_for_training", True):
            continue

        data = event.get("data", {})
        if not isinstance(data, dict):
            raise ValueError(
                f"{game_id} event {event_id}: vote data is not a dictionary."
            )

        nominee = data.get("nominee")
        if not isinstance(nominee, int):
            raise ValueError(
                f"{game_id} event {event_id}: nominee must be an integer seat."
            )

        yes_voters = annotation.get("yes_voters", data.get("voters", []))
        eligible_voters = annotation.get("known_eligible_voters", [])

        if not isinstance(yes_voters, list) or not all(
            isinstance(seat, int) for seat in yes_voters
        ):
            raise ValueError(
                f"{game_id} event {event_id}: yes_voters must be "
                "a list of integer seats."
            )

        if not isinstance(eligible_voters, list) or not all(
            isinstance(seat, int) for seat in eligible_voters
        ):
            raise ValueError(
                f"{game_id} event {event_id}: known_eligible_voters must "
                "be a list of integer seats."
            )

        yes_set = set(yes_voters)
        eligible_set = set(eligible_voters)

        if not yes_set.issubset(eligible_set):
            raise ValueError(
                f"{game_id} event {event_id}: a yes-voter is not listed "
                "as known eligible."
            )

        round_number = int(event.get("round_number", 1))
        phase = event.get("phase", "day")

        nominee_role = _role_at_vote_event(
            answer_key,
            nominee,
            event,
        )
        nominee_alignment = get_role(nominee_role).alignment

        for voter in sorted(eligible_set):
            voter_role = _role_at_vote_event(
                answer_key,
                voter,
                event,
            )

            observations.append(
                VoteObservation(
                    game_id=game_id,
                    event_id=event_id,
                    round_number=round_number,
                    voter=voter,
                    nominee=nominee,
                    voter_role=voter_role,
                    nominee_role=nominee_role,
                    day_bucket=_vote_day_bucket(round_number),
                    same_team=(
                        get_role(voter_role).alignment == nominee_alignment
                    ),
                    vote=int(voter in yes_set),
                )
            )

    return observations


def load_vote_annotations(
    game_id: str,
    annotation_dir: str | Path,
) -> dict[str, Any]:
    """Load one training-only vote annotation JSON file."""
    path = Path(annotation_dir) / f"{game_id}_vote_annotations.json"

    if not path.is_file():
        raise FileNotFoundError(f"Vote annotation file not found: {path}")

    with path.open("r", encoding="utf-8") as file:
        annotations = json.load(file)

    if annotations.get("game_id") != game_id:
        raise ValueError(
            f"{path}: expected game_id {game_id!r}, "
            f"got {annotations.get('game_id')!r}."
        )

    return annotations


def collect_vote_observations(
    game_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
    annotation_dir: str | Path,
) -> list[VoteObservation]:
    """Collect vote observations from game pairs and annotation sidecars."""
    observations: list[VoteObservation] = []

    for game_id, (public_record, answer_key) in sorted(game_pairs.items()):
        if public_record.get("game_id") != game_id:
            raise ValueError(
                f"Mapping key {game_id!r} does not match public record ID."
            )
        if answer_key.get("game_id") != game_id:
            raise ValueError(
                f"Mapping key {game_id!r} does not match answer-key ID."
            )

        annotations = load_vote_annotations(game_id, annotation_dir)

        observations.extend(
            extract_vote_observations(
                public_record,
                answer_key,
                annotations,
            )
        )

    return observations


class VoteLikelihoodModel:
    """Smoothed likelihood model for yes votes versus abstentions.

    It models:

        P(voter votes yes | voter role, nominee role, day bucket)

    Candidate-role predictions compare whether the voter and nominee are
    on the same team. Counts back off from the exact voter role to the
    voter's role category, then to an overall context rate.
    """

    def __init__(
        self,
        *,
        group_prior_strength: float = 12.0,
        role_prior_strength: float = 12.0,
        base_alpha: float = 1.0,
        base_beta: float = 1.0,
    ) -> None:
        if group_prior_strength <= 0:
            raise ValueError("group_prior_strength must be positive.")
        if role_prior_strength <= 0:
            raise ValueError("role_prior_strength must be positive.")
        if base_alpha <= 0 or base_beta <= 0:
            raise ValueError("Base Beta prior parameters must be positive.")

        self.group_prior_strength = group_prior_strength
        self.role_prior_strength = role_prior_strength
        self.base_alpha = base_alpha
        self.base_beta = base_beta

        # Keys:
        #   global: (day_bucket, same_team)
        #   group:  (role_category, day_bucket, same_team)
        #   role:   (role_name, day_bucket, same_team)
        self.global_counts: dict[tuple[str, bool], Counter] = defaultdict(Counter)
        self.group_counts: dict[
            tuple[str, str, bool], Counter
        ] = defaultdict(Counter)
        self.role_counts: dict[
            tuple[str, str, bool], Counter
        ] = defaultdict(Counter)

        self.is_fitted = False

    @staticmethod
    def _smoothed_mean(
        counts: Counter,
        prior_mean: float,
        prior_strength: float,
    ) -> float:
        yes_count = counts.get(1, 0)
        abstain_count = counts.get(0, 0)

        return (
            yes_count + prior_strength * prior_mean
        ) / (
            yes_count + abstain_count + prior_strength
        )

    def fit(
        self,
        observations: Iterable[VoteObservation],
    ) -> "VoteLikelihoodModel":
        """Fit from training-fold observations."""
        self.global_counts.clear()
        self.group_counts.clear()
        self.role_counts.clear()

        for observation in observations:
            if observation.vote not in (0, 1):
                raise ValueError(
                    f"Vote must be 0 or 1; got {observation.vote!r}."
                )

            voter_role = get_role(observation.voter_role)
            context = (
                observation.day_bucket,
                bool(observation.same_team),
            )

            self.global_counts[context][observation.vote] += 1

            group_key = (
                voter_role.character_type.value,
                observation.day_bucket,
                bool(observation.same_team),
            )
            self.group_counts[group_key][observation.vote] += 1

            role_key = (
                voter_role.name,
                observation.day_bucket,
                bool(observation.same_team),
            )
            self.role_counts[role_key][observation.vote] += 1

        self.is_fitted = True
        return self

    def probability_yes(
        self,
        candidate_voter_role: str,
        candidate_nominee_role: str,
        *,
        round_number: int,
    ) -> float:
        """Return P(yes vote | candidate roles and round)."""
        if not self.is_fitted:
            raise RuntimeError("Call fit() before scoring.")

        voter_role = get_role(candidate_voter_role)
        nominee_role = get_role(candidate_nominee_role)

        day_bucket = _vote_day_bucket(round_number)
        same_team = (
            voter_role.alignment == nominee_role.alignment
        )

        global_key = (day_bucket, same_team)
        group_key = (
            voter_role.character_type.value,
            day_bucket,
            same_team,
        )
        role_key = (
            voter_role.name,
            day_bucket,
            same_team,
        )

        global_counts = self.global_counts[global_key]
        global_yes = global_counts.get(1, 0)
        global_abstain = global_counts.get(0, 0)

        # Beta prior for the broad context-specific rate.
        global_mean = (
            global_yes + self.base_alpha
        ) / (
            global_yes
            + global_abstain
            + self.base_alpha
            + self.base_beta
        )

        # Role-category rate shrinks toward the global rate.
        group_mean = self._smoothed_mean(
            self.group_counts[group_key],
            global_mean,
            self.group_prior_strength,
        )

        # Exact-role rate shrinks toward its category.
        return self._smoothed_mean(
            self.role_counts[role_key],
            group_mean,
            self.role_prior_strength,
        )

    def probability(
        self,
        candidate_voter_role: str,
        candidate_nominee_role: str,
        *,
        round_number: int,
        voted_yes: bool,
    ) -> float:
        """Return likelihood of the observed yes vote or abstention."""
        p_yes = self.probability_yes(
            candidate_voter_role,
            candidate_nominee_role,
            round_number=round_number,
        )
        return p_yes if voted_yes else 1.0 - p_yes

    def log_probability(
        self,
        candidate_voter_role: str,
        candidate_nominee_role: str,
        *,
        round_number: int,
        voted_yes: bool,
    ) -> float:
        """Return log likelihood of the observed ballot."""
        return math.log(
            self.probability(
                candidate_voter_role,
                candidate_nominee_role,
                round_number=round_number,
                voted_yes=voted_yes,
            )
        )

    def score_ballot(
        self,
        candidate_voter_role: str,
        candidate_nominee_role: str,
        *,
        round_number: int,
        voted_yes: bool,
    ) -> float:
        """Score one ballot under a pair of candidate roles."""
        return self.log_probability(
            candidate_voter_role,
            candidate_nominee_role,
            round_number=round_number,
            voted_yes=voted_yes,
        )


def fit_vote_model(
    training_game_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
    *,
    annotation_dir: str | Path,
) -> VoteLikelihoodModel:
    """Convenience function to collect observations and fit the model."""
    observations = collect_vote_observations(
        training_game_pairs,
        annotation_dir=annotation_dir,
    )
    return VoteLikelihoodModel().fit(observations)
#--------------------------------------------------------------------
#----------------------------------------------------------------------







# Nominate Model
# ---------------------------------------------------------------------
# Nomination model
# ---------------------------------------------------------------------

@dataclass(frozen=True)
class NominationOpportunity:
    """One player's observed nomination/non-nomination on a completed day.

    actor_role is a training label, not a public inference feature.
    """
    game_id: str
    round_number: int
    actor: int
    actor_role: str
    nominated_today: int


@dataclass(frozen=True)
class NominationTargetObservation:
    """One observed nomination target, with public and training context.

    actor_role, target_role, and block_role are training labels used to fit
    team-relationship effects. Inference supplies candidate roles instead.
    """
    game_id: str
    event_id: int
    round_number: int
    actor: int
    target: int
    actor_role: str
    target_role: str
    choice_type: str
    block_role: str | None


NOMINATION_CHOICE_TYPES = (
    "self",
    "current_block",
    "alternate_while_blocked",
    "other_no_block",
)

TEAM_RELATIONS = ("none", "ally", "enemy")


def _nomination_time_key(
    round_number: int,
    phase: str,
) -> tuple[int, int]:
    """Order day before night within a numbered round."""
    return round_number, 0 if phase == "day" else 1


def _nomination_role_at(
    answer_key: dict[str, Any],
    player: int,
    round_number: int,
    phase: str = "day",
) -> str:
    """Return a player's answer-key role at the requested time."""
    initial_roles = answer_key.get("initial_roles", {})

    player_info = initial_roles.get(player)
    if player_info is None:
        player_info = initial_roles.get(str(player))

    if not isinstance(player_info, dict) or not player_info.get("actual_role"):
        raise ValueError(
            f"{answer_key.get('game_id')}: no initial role recorded "
            f"for player {player}."
        )

    role_name = player_info["actual_role"]
    query_time = _nomination_time_key(round_number, phase)

    changes = sorted(
        (
            change
            for change in answer_key.get("role_changes", [])
            if int(change["player"]) == player
        ),
        key=lambda change: _nomination_time_key(
            int(change["round_number"]),
            change["phase"],
        ),
    )

    for change in changes:
        change_time = _nomination_time_key(
            int(change["round_number"]),
            change["phase"],
        )
        if change_time <= query_time:
            role_name = change["to_role"]

    return get_role(role_name).name


def _nomination_day_bucket(round_number: int) -> str:
    """Use broad time buckets to avoid sparse per-day estimates."""
    return "day_1" if round_number == 1 else "day_2_plus"


def _team_relation(
    actor_role: str,
    other_role: str | None,
) -> str:
    """Describe a candidate actor's relationship to another character."""
    if other_role is None:
        return "none"

    actor_alignment = get_role(actor_role).alignment
    other_alignment = get_role(other_role).alignment

    return "ally" if actor_alignment == other_alignment else "enemy"


def _nomination_choice_type(
    actor: int,
    target: int,
    current_block: int | None,
) -> str:
    """Classify the publicly observable target choice."""
    if target == actor:
        return "self"
    if current_block is not None and target == current_block:
        return "current_block"
    if current_block is not None:
        return "alternate_while_blocked"
    return "other_no_block"


def extract_nomination_observations(
    public_record: dict[str, Any],
    answer_key: dict[str, Any],
) -> tuple[
    list[NominationOpportunity],
    list[NominationTargetObservation],
]:
    """Extract completed-day nomination opportunities and target choices.

    A day is considered complete when:
    - an event from the next numbered round appears;
    - a game_end event appears; or
    - a day_summary event appears.

    Positive nomination examples come from recorded nomination events.
    Negative examples are made only for players alive at the end of a
    completed day who did not nominate that day. This deliberately avoids
    treating players who died during the day as negative examples.

    The current block is tracked using a vote event whose
    `source_reported_execution_marker` is True. A false or missing marker
    leaves the prior block unchanged.
    """
    game_id = public_record.get("game_id")
    if game_id != answer_key.get("game_id"):
        raise ValueError("Public record and answer key game IDs differ.")

    seats = set(public_record.get("player_seats", []))
    alive: set[int] = set(seats)

    opportunities: list[NominationOpportunity] = []
    target_observations: list[NominationTargetObservation] = []

    current_round: int | None = None
    current_block: int | None = None
    nominated_roles_today: dict[int, str] = {}
    day_has_summary = False
    day_finalized = False

    def finalize_day(round_number: int) -> None:
        """Add conservative negative examples for surviving non-nominators."""
        nonlocal day_finalized

        if day_finalized:
            return

        # Every observed nominator gets a positive row, even if later
        # executed or otherwise dead by the end of the day.
        for actor, actor_role in nominated_roles_today.items():
            opportunities.append(
                NominationOpportunity(
                    game_id=game_id,
                    round_number=round_number,
                    actor=actor,
                    actor_role=actor_role,
                    nominated_today=1,
                )
            )

        # Only players still alive at day end become negative examples.
        for player in sorted(alive):
            if player in nominated_roles_today:
                continue

            actor_role = _nomination_role_at(
                answer_key,
                player,
                round_number,
                "day",
            )
            opportunities.append(
                NominationOpportunity(
                    game_id=game_id,
                    round_number=round_number,
                    actor=player,
                    actor_role=actor_role,
                    nominated_today=0,
                )
            )

        day_finalized = True

    events = sorted(
        public_record.get("events", []),
        key=lambda event: event.get("event_id", -1),
    )

    for event in events:
        event_round = int(event.get("round_number", 1))
        kind = event.get("kind")

        # A later round proves the previous day's public event sequence ended.
        if current_round is not None and event_round != current_round:
            finalize_day(current_round)

            current_round = event_round
            current_block = None
            nominated_roles_today = {}
            day_has_summary = False
            day_finalized = False

        elif current_round is None:
            current_round = event_round

        actor = event.get("actor")
        target = event.get("target")
        data = event.get("data", {})
        if not isinstance(data, dict):
            data = {}

        if kind == "nomination":
            if not isinstance(actor, int) or not isinstance(target, int):
                continue
            if actor not in seats or target not in seats:
                continue

            actor_role = _nomination_role_at(
                answer_key,
                actor,
                event_round,
                event.get("phase", "day"),
            )

            # Keep the first role label if malformed logs show the same
            # actor nominating more than once in a day.
            nominated_roles_today.setdefault(actor, actor_role)

            block_role = None
            if current_block is not None:
                block_role = _nomination_role_at(
                    answer_key,
                    current_block,
                    event_round,
                    event.get("phase", "day"),
                )

            target_role = _nomination_role_at(
                answer_key,
                target,
                event_round,
                event.get("phase", "day"),
            )

            choice_type = _nomination_choice_type(
                actor,
                target,
                current_block,
            )

            target_observations.append(
                NominationTargetObservation(
                    game_id=game_id,
                    event_id=int(event.get("event_id", -1)),
                    round_number=event_round,
                    actor=actor,
                    target=target,
                    actor_role=actor_role,
                    target_role=target_role,
                    choice_type=choice_type,
                    block_role=block_role,
                )
            )

        elif kind == "vote":
            nominee = data.get("nominee")
            marker = data.get("source_reported_execution_marker")

            if marker is True and isinstance(nominee, int):
                current_block = nominee

        elif kind in {"execution", "death"}:
            # Remove a player from the alive set. Repeated execution/death
            # records are harmless because discard is idempotent.
            dead_player = target
            if isinstance(dead_player, int):
                alive.discard(dead_player)

        elif kind == "day_summary":
            day_has_summary = True

        elif kind == "game_end":
            finalize_day(event_round)

    # If a day summary exists, the final day is complete even if the
    # transcript does not include a following round or game_end event.
    if (
        current_round is not None
        and day_has_summary
        and not day_finalized
    ):
        finalize_day(current_round)

    return opportunities, target_observations


def collect_nomination_observations(
    game_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
) -> tuple[
    list[NominationOpportunity],
    list[NominationTargetObservation],
]:
    """Extract nomination observations from game_id -> (public, answer) pairs."""
    all_opportunities: list[NominationOpportunity] = []
    all_targets: list[NominationTargetObservation] = []

    for game_id, (public_record, answer_key) in sorted(game_pairs.items()):
        if public_record.get("game_id") != game_id:
            raise ValueError(
                f"Mapping key {game_id!r} does not match public record ID."
            )
        if answer_key.get("game_id") != game_id:
            raise ValueError(
                f"Mapping key {game_id!r} does not match answer-key ID."
            )

        opportunities, targets = extract_nomination_observations(
            public_record,
            answer_key,
        )
        all_opportunities.extend(opportunities)
        all_targets.extend(targets)

    return all_opportunities, all_targets


class NominationLikelihoodModel:
    """Smoothed nomination likelihoods for alignment inference.

    B1 estimates whether a player nominated at least once on a completed day,
    conditional on candidate role and day bucket.

    B2 estimates a coarse target-choice category, conditional on:
    - candidate actor role;
    - candidate target's team relationship to the actor;
    - candidate current-block player's team relationship to the actor;
    - day bucket.

    B2 is a smoothed categorical likelihood, not a full choice model over
    every possible target. Treat it as one evidence component.
    """

    def __init__(
        self,
        *,
        group_prior_strength: float = 12.0,
        role_prior_strength: float = 12.0,
        target_group_prior_strength: float = 12.0,
        target_role_prior_strength: float = 12.0,
        base_alpha: float = 1.0,
        base_beta: float = 1.0,
        target_base_strength: float = 1.0,
    ) -> None:
        if min(
            group_prior_strength,
            role_prior_strength,
            target_group_prior_strength,
            target_role_prior_strength,
            base_alpha,
            base_beta,
            target_base_strength,
        ) <= 0:
            raise ValueError("All prior strengths must be positive.")

        self.group_prior_strength = group_prior_strength
        self.role_prior_strength = role_prior_strength
        self.target_group_prior_strength = target_group_prior_strength
        self.target_role_prior_strength = target_role_prior_strength
        self.base_alpha = base_alpha
        self.base_beta = base_beta
        self.target_base_strength = target_base_strength

        # B1 counts: yes=1 means nominated at least once that day.
        self.nom_global: dict[str, Counter] = defaultdict(Counter)
        self.nom_group: dict[tuple[str, str], Counter] = defaultdict(Counter)
        self.nom_role: dict[tuple[str, str], Counter] = defaultdict(Counter)

        # B2 counts. Keys include day bucket and candidate team relations.
        self.target_global: dict[tuple[str, str, str], Counter] = defaultdict(Counter)
        self.target_group: dict[
            tuple[str, str, str, str], Counter
        ] = defaultdict(Counter)
        self.target_role: dict[
            tuple[str, str, str, str], Counter
        ] = defaultdict(Counter)

        self.is_fitted = False

    @staticmethod
    def _beta_smoothed_rate(
        counts: Counter,
        prior_mean: float,
        prior_strength: float,
    ) -> float:
        yes = counts.get(1, 0)
        no = counts.get(0, 0)
        return (yes + prior_strength * prior_mean) / (
            yes + no + prior_strength
        )

    @staticmethod
    def _categorical_smoothed_distribution(
        counts: Counter,
        prior: dict[str, float],
        strength: float,
    ) -> dict[str, float]:
        total = sum(counts.values())
        denominator = total + strength

        return {
            outcome: (
                counts.get(outcome, 0) + strength * prior[outcome]
            ) / denominator
            for outcome in NOMINATION_CHOICE_TYPES
        }

    def fit(
        self,
        opportunities: Iterable[NominationOpportunity],
        target_observations: Iterable[NominationTargetObservation],
    ) -> "NominationLikelihoodModel":
        """Fit B1 and B2 from training-fold observations."""
        self.nom_global.clear()
        self.nom_group.clear()
        self.nom_role.clear()
        self.target_global.clear()
        self.target_group.clear()
        self.target_role.clear()

        for obs in opportunities:
            if obs.nominated_today not in (0, 1):
                raise ValueError("nominated_today must be 0 or 1.")

            role = get_role(obs.actor_role)
            day_bucket = _nomination_day_bucket(obs.round_number)

            self.nom_global[day_bucket][obs.nominated_today] += 1
            self.nom_group[
                (role.character_type.value, day_bucket)
            ][obs.nominated_today] += 1
            self.nom_role[
                (role.name, day_bucket)
            ][obs.nominated_today] += 1

        uniform_target_prior = {
            choice: 1.0 / len(NOMINATION_CHOICE_TYPES)
            for choice in NOMINATION_CHOICE_TYPES
        }

        for obs in target_observations:
            actor_role = get_role(obs.actor_role)
            target_role = get_role(obs.target_role)
            day_bucket = _nomination_day_bucket(obs.round_number)

            target_relation = _team_relation(
                actor_role.name,
                target_role.name,
            )
            block_relation = _team_relation(
                actor_role.name,
                obs.block_role,
            )

            global_key = (
                day_bucket,
                block_relation,
                target_relation,
            )
            group_key = (
                actor_role.character_type.value,
                day_bucket,
                block_relation,
                target_relation,
            )
            role_key = (
                actor_role.name,
                day_bucket,
                block_relation,
                target_relation,
            )

            self.target_global[global_key][obs.choice_type] += 1
            self.target_group[group_key][obs.choice_type] += 1
            self.target_role[role_key][obs.choice_type] += 1

        self._uniform_target_prior = uniform_target_prior
        self.is_fitted = True
        return self

    def probability_nominate(
        self,
        candidate_role: str,
        *,
        round_number: int,
        nominated_today: bool,
    ) -> float:
        """Return P(nominated at least once today | candidate role, day)."""
        if not self.is_fitted:
            raise RuntimeError("Call fit() before scoring.")

        role = get_role(candidate_role)
        day_bucket = _nomination_day_bucket(round_number)

        global_counts = self.nom_global[day_bucket]
        global_yes = global_counts.get(1, 0)
        global_no = global_counts.get(0, 0)

        global_rate = (
            global_yes + self.base_alpha
        ) / (
            global_yes + global_no + self.base_alpha + self.base_beta
        )

        group_rate = self._beta_smoothed_rate(
            self.nom_group[(role.character_type.value, day_bucket)],
            global_rate,
            self.group_prior_strength,
        )

        role_rate = self._beta_smoothed_rate(
            self.nom_role[(role.name, day_bucket)],
            group_rate,
            self.role_prior_strength,
        )

        return role_rate if nominated_today else 1.0 - role_rate

    def log_probability_nominate(
        self,
        candidate_role: str,
        *,
        round_number: int,
        nominated_today: bool,
    ) -> float:
        return math.log(
            self.probability_nominate(
                candidate_role,
                round_number=round_number,
                nominated_today=nominated_today,
            )
        )

    def probability_target_choice(
        self,
        candidate_actor_role: str,
        candidate_target_role: str,
        choice_type: str,
        *,
        round_number: int,
        candidate_block_role: str | None = None,
    ) -> float:
        """Return a smoothed likelihood for a nomination's target category."""
        if not self.is_fitted:
            raise RuntimeError("Call fit() before scoring.")
        if choice_type not in NOMINATION_CHOICE_TYPES:
            raise ValueError(f"Unknown nomination choice type: {choice_type!r}")

        actor_role = get_role(candidate_actor_role)
        target_role = get_role(candidate_target_role)
        day_bucket = _nomination_day_bucket(round_number)

        target_relation = _team_relation(
            actor_role.name,
            target_role.name,
        )
        block_relation = _team_relation(
            actor_role.name,
            candidate_block_role,
        )

        global_key = (
            day_bucket,
            block_relation,
            target_relation,
        )
        group_key = (
            actor_role.character_type.value,
            day_bucket,
            block_relation,
            target_relation,
        )
        role_key = (
            actor_role.name,
            day_bucket,
            block_relation,
            target_relation,
        )

        global_distribution = self._categorical_smoothed_distribution(
            self.target_global[global_key],
            self._uniform_target_prior,
            self.target_base_strength,
        )

        group_distribution = self._categorical_smoothed_distribution(
            self.target_group[group_key],
            global_distribution,
            self.target_group_prior_strength,
        )

        role_distribution = self._categorical_smoothed_distribution(
            self.target_role[role_key],
            group_distribution,
            self.target_role_prior_strength,
        )

        return role_distribution[choice_type]

    def log_probability_target_choice(
        self,
        candidate_actor_role: str,
        candidate_target_role: str,
        choice_type: str,
        *,
        round_number: int,
        candidate_block_role: str | None = None,
    ) -> float:
        return math.log(
            self.probability_target_choice(
                candidate_actor_role,
                candidate_target_role,
                choice_type,
                round_number=round_number,
                candidate_block_role=candidate_block_role,
            )
        )

    def candidate_role_scores_for_day(
        self,
        *,
        round_number: int,
        nominated_today: bool,
        candidate_roles: Iterable[str] | None = None,
    ) -> dict[str, float]:
        """Score one player's daily nomination outcome under each role."""
        if candidate_roles is None:
            candidate_roles = [role.name for role in ROLES]

        return {
            get_role(role_name).name: self.log_probability_nominate(
                role_name,
                round_number=round_number,
                nominated_today=nominated_today,
            )
            for role_name in candidate_roles
        }


def fit_nomination_model(
    training_game_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
) -> NominationLikelihoodModel:
    """Extract and fit nomination observations from training game pairs."""
    opportunities: list[NominationOpportunity] = []
    target_observations: list[NominationTargetObservation] = []

    for game_id, (public_record, answer_key) in sorted(
        training_game_pairs.items()
    ):
        if public_record.get("game_id") != game_id:
            raise ValueError(f"Public record ID mismatch for {game_id!r}.")
        if answer_key.get("game_id") != game_id:
            raise ValueError(f"Answer-key ID mismatch for {game_id!r}.")

        day_rows, target_rows = extract_nomination_observations(
            public_record,
            answer_key,
        )
        opportunities.extend(day_rows)
        target_observations.extend(target_rows)

    return NominationLikelihoodModel().fit(
        opportunities,
        target_observations,
    )


#------------------------------------------------------------------------
#------------------------------------------------------------------------
#------------------------------------------------------------------------


# ---------------------------------------------------------------------
# Information-report likelihood model
# ---------------------------------------------------------------------

# The model predicts these report-content relationship categories.
# At inference, a candidate-Grimoire checker must supply one of these.
REPORT_RELATIONS = (
    "matches_reporter_receipt",
    "matches_attributed_source_receipt",
    "matches_other_player_receipt",
    "conflicts_with_reporter_receipt",
    "no_receipt_match_found",
    "unverifiable",
)

UNKNOWN_ABILITY = "<UNKNOWN_ABILITY>"
ABILITY_LABELS = tuple(role.name for role in ROLES) + (UNKNOWN_ABILITY,)
REPORT_CHANNELS = ("direct", "relayed", "other")


@dataclass(frozen=True)
class ReportBehaviorObservation:
    """One public information report with training-only answer-key labels."""

    game_id: str
    event_id: int
    reporter: int
    actual_role: str
    claimed_ability: str
    channel: str
    day_bucket: str
    content_relation: str
    label_source: str


def _report_model_day_bucket(round_number: int) -> str:
    return "day_1" if round_number == 1 else "day_2_plus"


def _report_model_role_at_event(
    answer_key: dict[str, Any],
    player: int,
    event: dict[str, Any],
) -> str:
    """Get the player's actual role at a public report event."""
    initial_roles = answer_key.get("initial_roles", {})
    player_info = initial_roles.get(player)

    if player_info is None:
        player_info = initial_roles.get(str(player))

    if not isinstance(player_info, dict) or not player_info.get("actual_role"):
        raise ValueError(
            f"{answer_key.get('game_id')}: no initial role for player "
            f"{player}."
        )

    role_name = player_info["actual_role"]
    report_time = (
        int(event.get("round_number", 1)),
        0 if event.get("phase", "day") == "day" else 1,
    )

    role_changes = sorted(
        (
            change
            for change in answer_key.get("role_changes", [])
            if int(change["player"]) == player
        ),
        key=lambda change: (
            int(change["round_number"]),
            0 if change["phase"] == "day" else 1,
        ),
    )

    for change in role_changes:
        change_time = (
            int(change["round_number"]),
            0 if change["phase"] == "day" else 1,
        )
        if change_time <= report_time:
            role_name = change["to_role"]

    return get_role(role_name).name


def _canonical_report_ability(value: Any) -> str:
    """Canonicalize a claimed ability, retaining unknown claims safely."""
    if not isinstance(value, str) or not value.strip():
        return UNKNOWN_ABILITY

    try:
        return get_role(value).name
    except ValueError:
        return UNKNOWN_ABILITY


def _report_channel(pair: dict[str, Any]) -> str:
    kind = pair.get("event_kind")

    if kind == "information_claim":
        return "direct"
    if kind == "reported_information":
        return "relayed"
    return "other"


def _relation_from_pair(pair: dict[str, Any]) -> str | None:
    """Convert an enriched report-pair record into a training label.

    Ambiguous reports are treated as matching the reporter's receipt, as
    requested. That label is marked as assumed in `label_source`.

    Unmatched reports with no receipt match are labeled
    `no_receipt_match_found`, not as confirmed fabrication.
    """
    pair_status = pair.get("status")

    if pair_status == "ambiguous":
        return "matches_reporter_receipt"

    comparison = pair.get("comparison", {})
    if isinstance(comparison, dict):
        conflicts = comparison.get("conflicting_fields", [])
        matches = comparison.get("matching_fields", [])

        if conflicts:
            return "conflicts_with_reporter_receipt"
        if matches:
            return "matches_reporter_receipt"

    diagnostics = pair.get("diagnostics", {})
    if not isinstance(diagnostics, dict):
        diagnostics = {}

    own_matches = diagnostics.get("matches_reporter_receipts", [])
    other_matches = diagnostics.get("matches_other_players_receipts", [])

    if own_matches:
        return "matches_reporter_receipt"

    if other_matches:
        source_player = pair.get("source_player")
        if source_player is not None:
            if any(
                match.get("player") == source_player
                for match in other_matches
                if isinstance(match, dict)
            ):
                return "matches_attributed_source_receipt"

        return "matches_other_player_receipt"

    if pair_status == "unmatched":
        # This means no recorded receipt match was found. It is not proof
        # that the report was fabricated.
        return "no_receipt_match_found"

    # A matched entry with no comparable fields should not be turned into
    # either a match or a conflict.
    return None


def collect_report_behavior_observations(
    game_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
    report_pair_dir: str | Path,
) -> list[ReportBehaviorObservation]:
    """Build training observations from enriched report-pair sidecars.

    Uses entries in matched, ambiguous, and unmatched lists. Each public
    report is used at most once, by event_id plus report_index.

    The pair sidecars must have been regenerated after adding the
    `diagnostics` field in extract_report_pairs.py.
    """
    report_pair_dir = Path(report_pair_dir)
    observations: list[ReportBehaviorObservation] = []

    for game_id, (public_record, answer_key) in sorted(game_pairs.items()):
        if public_record.get("game_id") != game_id:
            raise ValueError(
                f"Public record ID mismatch for {game_id!r}."
            )
        if answer_key.get("game_id") != game_id:
            raise ValueError(
                f"Answer-key ID mismatch for {game_id!r}."
            )

        sidecar = report_pair_dir / f"{game_id}_report_pairs.json"
        if not sidecar.is_file():
            raise FileNotFoundError(f"Report-pair file not found: {sidecar}")

        with sidecar.open("r", encoding="utf-8") as file:
            pair_data = json.load(file)

        if pair_data.get("game_id") != game_id:
            raise ValueError(
                f"{sidecar}: game_id does not match {game_id!r}."
            )

        events_by_id = {
            int(event["event_id"]): event
            for event in public_record.get("events", [])
            if event.get("event_id") is not None
        }

        seen_report_keys: set[tuple[int, int | None]] = set()

        for list_name in ("matched", "ambiguous", "unmatched"):
            for pair in pair_data.get(list_name, []):
                event_id_value = pair.get("event_id")
                if event_id_value is None:
                    continue

                event_id = int(event_id_value)
                event = events_by_id.get(event_id)
                if event is None:
                    continue

                report_index = pair.get("report_index")
                report_key = (event_id, report_index)
                if report_key in seen_report_keys:
                    continue
                seen_report_keys.add(report_key)

                # The speaker/reporter is the event actor. For relayed
                # reports, source_player identifies whose information is
                # being relayed; it is not the reporter's role label.
                reporter = event.get("actor")
                if not isinstance(reporter, int):
                    continue

                data = event.get("data", {})
                if not isinstance(data, dict):
                    data = {}

                ability = _canonical_report_ability(
                    pair.get("ability", data.get("ability"))
                )
                relation = _relation_from_pair(pair)
                if relation is None:
                    continue

                actual_role = _report_model_role_at_event(
                    answer_key,
                    reporter,
                    event,
                )

                if event.get("kind") == "information_claim":
                    channel = "direct"
                elif event.get("kind") == "reported_information":
                    channel = "relayed"
                else:
                    channel = "other"

                label_source = (
                    "assumed_ambiguous_true"
                    if pair.get("status") == "ambiguous"
                    else (
                        "unmatched_no_receipt_match"
                        if pair.get("status") == "unmatched"
                        and relation == "no_receipt_match_found"
                        else "compared_or_diagnostic"
                    )
                )

                observations.append(
                    ReportBehaviorObservation(
                        game_id=game_id,
                        event_id=event_id,
                        reporter=reporter,
                        actual_role=actual_role,
                        claimed_ability=ability,
                        channel=channel,
                        day_bucket=_report_model_day_bucket(
                            int(event.get("round_number", 1))
                        ),
                        content_relation=relation,
                        label_source=label_source,
                    )
                )

    return observations

# ---------------------------------------------------------------------
# Report-fidelity likelihood
# ---------------------------------------------------------------------

@dataclass(frozen=True)
class ReportFidelityObservation:
    """Whether a public report matched the information its source received.

    actual_role is a hidden training label. Do not pass it to inference.
    """
    game_id: str
    event_id: int
    reporter: int
    source_player: int | None
    actual_role: str
    ability: str
    channel: str
    day_bucket: str
    faithful: bool
    label_source: str
    weight: float = 1.0


def _fidelity_label_from_pair(
    pair: dict[str, Any],
) -> tuple[bool, str] | None:
    """Return a fidelity label only when there is usable evidence."""
    status = pair.get("status")

    # Your stated assumption: these ambiguous reports are true. Keep the
    # provenance visible and weight them separately during fitting.
    if status == "ambiguous":
        return True, "assumed_ambiguous_true"

    # Do not turn unmatched into false. It means no receipt could be paired,
    # not that the speaker knowingly fabricated information.
    if status != "matched":
        return None

    comparison = pair.get("comparison", {})
    if not isinstance(comparison, dict):
        return None

    matching = comparison.get("matching_fields", [])
    conflicting = comparison.get("conflicting_fields", [])

    if conflicting:
        return False, "matched_receipt_conflict"
    if matching:
        return True, "matched_receipt_match"

    # A matched pair without overlapping comparable result fields is not a
    # useful fidelity label.
    return None


def collect_report_fidelity_observations(
    game_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
    report_pair_dir: str | Path,
    *,
    assumed_ambiguous_weight: float = 0.5,
) -> list[ReportFidelityObservation]:
    """Create report-fidelity examples from public logs and answer keys.

    This function is for training only. Inference must not receive answer
    keys or these derived fidelity labels.
    """
    if not 0.0 <= assumed_ambiguous_weight <= 1.0:
        raise ValueError("assumed_ambiguous_weight must be between 0 and 1.")

    pair_dir = Path(report_pair_dir)
    observations: list[ReportFidelityObservation] = []

    for game_id, (public_record, answer_key) in sorted(game_pairs.items()):
        if public_record.get("game_id") != game_id:
            raise ValueError(f"Public record ID mismatch for {game_id!r}.")
        if answer_key.get("game_id") != game_id:
            raise ValueError(f"Answer-key ID mismatch for {game_id!r}.")

        sidecar = pair_dir / f"{game_id}_report_pairs.json"
        if not sidecar.is_file():
            raise FileNotFoundError(f"Report-pair file not found: {sidecar}")

        with sidecar.open("r", encoding="utf-8") as file:
            pair_data = json.load(file)

        if pair_data.get("game_id") != game_id:
            raise ValueError(f"{sidecar}: game ID mismatch.")

        events_by_id = {
            int(event["event_id"]): event
            for event in public_record.get("events", [])
            if event.get("event_id") is not None
        }

        seen: set[tuple[int, int]] = set()

        # Deliberately exclude unmatched items.
        for list_name in ("matched", "ambiguous"):
            for pair in pair_data.get(list_name, []):
                if not isinstance(pair, dict):
                    continue

                raw_event_id = pair.get("event_id")
                if raw_event_id is None:
                    continue

                event_id = int(raw_event_id)
                report_index = pair.get("report_index")
                report_index = (
                    int(report_index) if report_index is not None else 0
                )
                key = (event_id, report_index)

                if key in seen:
                    continue
                seen.add(key)

                event = events_by_id.get(event_id)
                if event is None:
                    continue

                data = event.get("data", {})
                if not isinstance(data, dict):
                    data = {}

                reporter = event.get("actor")
                if not isinstance(reporter, int):
                    continue

                ability_value = pair.get("ability", data.get("ability"))
                ability = _canonical_report_ability(ability_value)
                if ability == UNKNOWN_ABILITY:
                    continue

                label = _fidelity_label_from_pair(pair)
                if label is None:
                    continue

                faithful, label_source = label

                weight = (
                    assumed_ambiguous_weight
                    if label_source == "assumed_ambiguous_true"
                    else 1.0
                )
                if weight == 0:
                    continue

                actual_role = _report_model_role_at_event(
                    answer_key,
                    reporter,
                    event,
                )

                channel = (
                    "direct"
                    if event.get("kind") == "information_claim"
                    else "relayed"
                    if event.get("kind") == "reported_information"
                    else "other"
                )

                source_player = pair.get("subject_player")
                if not isinstance(source_player, int):
                    source_player = data.get("source_player")
                if not isinstance(source_player, int):
                    source_player = None

                observations.append(
                    ReportFidelityObservation(
                        game_id=game_id,
                        event_id=event_id,
                        reporter=reporter,
                        source_player=source_player,
                        actual_role=actual_role,
                        ability=ability,
                        channel=channel,
                        day_bucket=_report_model_day_bucket(
                            int(event.get("round_number", 1))
                        ),
                        faithful=faithful,
                        label_source=label_source,
                        weight=weight,
                    )
                )

    return observations


class ReportFidelityLikelihoodModel:
    """Smoothed P(report matches received information | role and context).

    The outcome is whether the public report matches the answer-key record
    of what its source received. A poisoned or Drunk result can be false
    relative to the true world and still count as faithful if the player
    publicly reported it accurately.

    This model does not infer fabrication from unmatched reports and does
    not determine what information a candidate world would produce.
    """

    def __init__(
        self,
        *,
        group_prior_strength: float = 8.0,
        role_prior_strength: float = 8.0,
        base_alpha: float = 1.0,
        base_beta: float = 1.0,
    ) -> None:
        if min(
            group_prior_strength,
            role_prior_strength,
            base_alpha,
            base_beta,
        ) <= 0:
            raise ValueError("Prior parameters must be positive.")

        self.group_prior_strength = group_prior_strength
        self.role_prior_strength = role_prior_strength
        self.base_alpha = base_alpha
        self.base_beta = base_beta

        # Context = (ability, channel, day_bucket).
        self.global_counts: dict[tuple, Counter] = defaultdict(Counter)
        self.group_counts: dict[tuple, Counter] = defaultdict(Counter)
        self.role_counts: dict[tuple, Counter] = defaultdict(Counter)

        self.is_fitted = False

    @staticmethod
    def _smoothed_rate(
        counts: Counter,
        prior_mean: float,
        prior_strength: float,
    ) -> float:
        faithful = counts.get(1, 0.0)
        unfaithful = counts.get(0, 0.0)

        return (
            faithful + prior_strength * prior_mean
        ) / (
            faithful + unfaithful + prior_strength
        )

    def fit(
        self,
        observations: Iterable[ReportFidelityObservation],
        *,
        exclude_game_ids: set[str] | None = None,
    ) -> "ReportFidelityLikelihoodModel":
        self.global_counts.clear()
        self.group_counts.clear()
        self.role_counts.clear()

        excluded = exclude_game_ids or set()

        for obs in observations:
            if obs.game_id in excluded:
                continue
            if obs.weight < 0:
                raise ValueError("Observation weight cannot be negative.")

            role = get_role(obs.actual_role)
            context = (obs.ability, obs.channel, obs.day_bucket)
            label = int(obs.faithful)

            self.global_counts[context][label] += obs.weight
            self.group_counts[
                (role.character_type.value, *context)
            ][label] += obs.weight
            self.role_counts[
                (role.name, *context)
            ][label] += obs.weight

        self.is_fitted = True
        return self

    def probability_faithful(
        self,
        candidate_role: str,
        ability: str,
        *,
        channel: str,
        round_number: int,
    ) -> float:
        """Return P(faithful | candidate role, ability, channel, day)."""
        if not self.is_fitted:
            raise RuntimeError("Call fit() before scoring.")

        role = get_role(candidate_role)
        day_bucket = _report_model_day_bucket(round_number)
        context = (ability, channel, day_bucket)

        global_counts = self.global_counts[context]
        global_faithful = global_counts.get(1, 0.0)
        global_unfaithful = global_counts.get(0, 0.0)

        global_rate = (
            global_faithful + self.base_alpha
        ) / (
            global_faithful
            + global_unfaithful
            + self.base_alpha
            + self.base_beta
        )

        group_rate = self._smoothed_rate(
            self.group_counts[(role.character_type.value, *context)],
            global_rate,
            self.group_prior_strength,
        )

        return self._smoothed_rate(
            self.role_counts[(role.name, *context)],
            group_rate,
            self.role_prior_strength,
        )

    def log_probability(
        self,
        candidate_role: str,
        ability: str,
        *,
        channel: str,
        round_number: int,
        report_matches_candidate_receipt: bool,
    ) -> float:
        """Score report fidelity under a candidate role and candidate world.

        The boolean must come from the rules checker applied to the candidate
        world, never from the held-out answer key.
        """
        p_faithful = self.probability_faithful(
            candidate_role,
            ability,
            channel=channel,
            round_number=round_number,
        )

        probability = (
            p_faithful
            if report_matches_candidate_receipt
            else 1.0 - p_faithful
        )
        return math.log(max(probability, 1e-12))


def fit_report_fidelity_model(
    training_game_pairs: dict[
        str,
        tuple[dict[str, Any], dict[str, Any]],
    ],
    *,
    report_pair_dir: str | Path,
    assumed_ambiguous_weight: float = 0.5,
) -> ReportFidelityLikelihoodModel:
    observations = collect_report_fidelity_observations(
        training_game_pairs,
        report_pair_dir,
        assumed_ambiguous_weight=assumed_ambiguous_weight,
    )
    return ReportFidelityLikelihoodModel().fit(observations)

# class ReportInformationLikelihoodModel:
#     """Smoothed model of claimed abilities and report-content relationships.

#     The model provides two likelihood terms:

#     1. P(claimed ability | candidate actual role, channel, day)
#     2. P(content relationship | candidate actual role, claimed ability,
#          channel, day)

#     It does not determine what information a candidate role should receive.
#     That content relationship must be supplied by a candidate-world/rules
#     checker at inference time."""
    

#     def __init__(
#         self,
#         *,
#         ability_group_prior_strength: float = 8.0,
#         ability_role_prior_strength: float = 8.0,
#         relation_group_prior_strength: float = 8.0,
#         relation_role_prior_strength: float = 8.0,
#         base_prior_strength: float = 1.0,
#     ) -> None:
#         strengths = (
#             ability_group_prior_strength,
#             ability_role_prior_strength,
#             relation_group_prior_strength,
#             relation_role_prior_strength,
#             base_prior_strength,
#         )
#         if any(value <= 0 for value in strengths):
#             raise ValueError("All prior strengths must be positive.")

#         self.ability_group_prior_strength = ability_group_prior_strength
#         self.ability_role_prior_strength = ability_role_prior_strength
#         self.relation_group_prior_strength = relation_group_prior_strength
#         self.relation_role_prior_strength = relation_role_prior_strength
#         self.base_prior_strength = base_prior_strength

#         # Claim-ability counts:
#         # context = (channel, day_bucket)
#         self.ability_global: dict[tuple, Counter] = defaultdict(Counter)
#         self.ability_group: dict[tuple, Counter] = defaultdict(Counter)
#         self.ability_role: dict[tuple, Counter] = defaultdict(Counter)

#         # Content-relation counts:
#         # context = (claimed_ability, channel, day_bucket)
#         self.relation_global: dict[tuple, Counter] = defaultdict(Counter)
#         self.relation_group: dict[tuple, Counter] = defaultdict(Counter)
#         self.relation_role: dict[tuple, Counter] = defaultdict(Counter)

#         self.is_fitted = False

#     @staticmethod
#     def _categorical_probability(
#         counts: Counter,
#         outcome: str,
#         prior: dict[str, float],
#         strength: float,
#         vocabulary: tuple[str, ...],
#     ) -> float:
#         total = sum(counts.values())
#         denominator = total + strength
#         return (
#             counts.get(outcome, 0) + strength * prior[outcome]
#         ) / denominator

#     @staticmethod
#     def _uniform_prior(vocabulary: tuple[str, ...]) -> dict[str, float]:
#         probability = 1.0 / len(vocabulary)
#         return {outcome: probability for outcome in vocabulary}

#     def fit(
#         self,
#         observations: Iterable[ReportBehaviorObservation],
#         *,
#         exclude_game_ids: set[str] | None = None,
#     ) -> "ReportInformationLikelihoodModel":
#         """Fit using training-fold reports only."""
#         self.ability_global.clear()
#         self.ability_group.clear()
#         self.ability_role.clear()
#         self.relation_global.clear()
#         self.relation_group.clear()
#         self.relation_role.clear()

#         excluded = exclude_game_ids or set()

#         for observation in observations:
#             if observation.game_id in excluded:
#                 continue

#             role = get_role(observation.actual_role)
#             ability = _canonical_report_ability(
#                 observation.claimed_ability
#             )

#             ability_context = (
#                 observation.channel,
#                 observation.day_bucket,
#             )
#             ability_group_key = (
#                 role.character_type.value,
#                 *ability_context,
#             )
#             ability_role_key = (
#                 role.name,
#                 *ability_context,
#             )

#             self.ability_global[ability_context][ability] += 1
#             self.ability_group[ability_group_key][ability] += 1
#             self.ability_role[ability_role_key][ability] += 1

#             if observation.content_relation not in REPORT_RELATIONS:
#                 raise ValueError(
#                     "Unknown report relation: "
#                     f"{observation.content_relation!r}"
#                 )

#             relation_context = (
#                 ability,
#                 observation.channel,
#                 observation.day_bucket,
#             )
#             relation_group_key = (
#                 role.character_type.value,
#                 *relation_context,
#             )
#             relation_role_key = (
#                 role.name,
#                 *relation_context,
#             )

#             self.relation_global[relation_context][
#                 observation.content_relation
#             ] += 1
#             self.relation_group[relation_group_key][
#                 observation.content_relation
#             ] += 1
#             self.relation_role[relation_role_key][
#                 observation.content_relation
#             ] += 1

#         self.is_fitted = True
#         return self

#     def _ability_distribution(
#         self,
#         candidate_role: str,
#         *,
#         channel: str,
#         day_bucket: str,
#     ) -> dict[str, float]:
#         role = get_role(candidate_role)
#         context = (channel, day_bucket)
#         uniform = self._uniform_prior(ABILITY_LABELS)

#         global_counts = self.ability_global[context]
#         global_dist = {
#             ability: self._categorical_probability(
#                 global_counts,
#                 ability,
#                 uniform,
#                 self.base_prior_strength,
#                 ABILITY_LABELS,
#             )
#             for ability in ABILITY_LABELS
#         }

#         group_key = (role.character_type.value, *context)
#         group_counts = self.ability_group[group_key]
#         group_dist = {
#             ability: self._categorical_probability(
#                 group_counts,
#                 ability,
#                 global_dist,
#                 self.ability_group_prior_strength,
#                 ABILITY_LABELS,
#             )
#             for ability in ABILITY_LABELS
#         }

#         role_key = (role.name, *context)
#         role_counts = self.ability_role[role_key]
#         return {
#             ability: self._categorical_probability(
#                 role_counts,
#                 ability,
#                 group_dist,
#                 self.ability_role_prior_strength,
#                 ABILITY_LABELS,
#             )
#             for ability in ABILITY_LABELS
#         }

#     def _relation_distribution(
#         self,
#         candidate_role: str,
#         claimed_ability: str,
#         *,
#         channel: str,
#         day_bucket: str,
#     ) -> dict[str, float]:
#         role = get_role(candidate_role)
#         ability = _canonical_report_ability(claimed_ability)
#         context = (ability, channel, day_bucket)
#         uniform = self._uniform_prior(REPORT_RELATIONS)

#         global_counts = self.relation_global[context]
#         global_dist = {
#             relation: self._categorical_probability(
#                 global_counts,
#                 relation,
#                 uniform,
#                 self.base_prior_strength,
#                 REPORT_RELATIONS,
#             )
#             for relation in REPORT_RELATIONS
#         }

#         group_key = (role.character_type.value, *context)
#         group_counts = self.relation_group[group_key]
#         group_dist = {
#             relation: self._categorical_probability(
#                 group_counts,
#                 relation,
#                 global_dist,
#                 self.relation_group_prior_strength,
#                 REPORT_RELATIONS,
#             )
#             for relation in REPORT_RELATIONS
#         }

#         role_key = (role.name, *context)
#         role_counts = self.relation_role[role_key]
#         return {
#             relation: self._categorical_probability(
#                 role_counts,
#                 relation,
#                 group_dist,
#                 self.relation_role_prior_strength,
#                 REPORT_RELATIONS,
#             )
#             for relation in REPORT_RELATIONS
#         }

#     def probability_claimed_ability(
#         self,
#         candidate_role: str,
#         claimed_ability: str,
#         *,
#         channel: str,
#         round_number: int,
#     ) -> float:
#         """P(this ability is claimed | candidate actual role and context)."""
#         if not self.is_fitted:
#             raise RuntimeError("Call fit() before scoring.")

#         ability = _canonical_report_ability(claimed_ability)
#         distribution = self._ability_distribution(
#             candidate_role,
#             channel=channel,
#             day_bucket=_report_model_day_bucket(round_number),
#         )
#         return distribution[ability]

#     def probability_content_relation(
#         self,
#         candidate_role: str,
#         claimed_ability: str,
#         content_relation: str,
#         *,
#         channel: str,
#         round_number: int,
#     ) -> float:
#         """P(content relationship | candidate role and report context)."""
#         if not self.is_fitted:
#             raise RuntimeError("Call fit() before scoring.")
#         if content_relation not in REPORT_RELATIONS:
#             raise ValueError(
#                 f"Unknown content relation: {content_relation!r}"
#             )

#         distribution = self._relation_distribution(
#             candidate_role,
#             claimed_ability,
#             channel=channel,
#             day_bucket=_report_model_day_bucket(round_number),
#         )
#         return distribution[content_relation]

#     def score_report(
#         self,
#         candidate_role: str,
#         claimed_ability: str,
#         content_relation: str,
#         *,
#         channel: str,
#         round_number: int,
#         include_claim_likelihood: bool = True,
#         include_relation_likelihood: bool = True,
#     ) -> dict[str, float]:
#         """Return log-likelihood components for one candidate role.

#         `content_relation` must be computed using the candidate Grimoire.
#         Do not derive it from the held-out answer key.
#         """
#         components: dict[str, float] = {}

#         if include_claim_likelihood:
#             p_ability = self.probability_claimed_ability(
#                 candidate_role,
#                 claimed_ability,
#                 channel=channel,
#                 round_number=round_number,
#             )
#             components["claim_log_likelihood"] = math.log(p_ability)

#         if include_relation_likelihood:
#             p_relation = self.probability_content_relation(
#                 candidate_role,
#                 claimed_ability,
#                 content_relation,
#                 channel=channel,
#                 round_number=round_number,
#             )
#             components["content_relation_log_likelihood"] = math.log(
#                 p_relation
#             )

#         components["total_log_likelihood"] = sum(components.values())
#         return components


# def fit_report_information_model(
#     training_game_pairs: dict[
#         str,
#         tuple[dict[str, Any], dict[str, Any]],
#     ],
#     *,
#     report_pair_dir: str | Path,
# ) -> ReportInformationLikelihoodModel:
#     """Build training observations and fit the information-report model."""
#     observations = collect_report_behavior_observations(
#         training_game_pairs,
#         report_pair_dir,
#     )
#     return ReportInformationLikelihoodModel().fit(observations)
