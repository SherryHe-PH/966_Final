# role_features.py
"""Machine-readable Trouble Brewing ability features.

These describe character mechanics, not player strategy or bluff behavior.
For example, "first_night_info" describes an ability; it does not mean
that the player will publicly claim that ability.

Role names must match the canonical names in roles.py.
"""

from dataclasses import dataclass
from typing import Literal

from roles import ROLES, get_role


InformationTiming = Literal[
    "none",
    "first_night",
    "recurring",
    "conditional",
]

ActionTiming = Literal[
    "none",
    "setup",
    "day",
    "night",
    "night_except_first",
    "triggered",
    "passive",
]


@dataclass(frozen=True)
class RoleFeatures:
    """Ability features for one character.

    `information_timing` describes when the ability can provide information.
    `action_timing` describes when the ability's action/effect occurs.

    `ability_tags` are overlapping tags, not mutually exclusive categories.
    """

    information_timing: InformationTiming
    action_timing: ActionTiming
    ability_tags: frozenset[str]


ROLE_FEATURES: dict[str, RoleFeatures] = {
    # Townsfolk: first-night information
    "Washerwoman": RoleFeatures(
        information_timing="first_night",
        action_timing="night",
        ability_tags=frozenset({
            "information",
            "two_player_information",
            "character_information",
            "townsfolk_information",
        }),
    ),
    "Librarian": RoleFeatures(
        information_timing="first_night",
        action_timing="night",
        ability_tags=frozenset({
            "information",
            "two_player_information",
            "outsider_information",
            "may_learn_no_outsider",
        }),
    ),
    "Investigator": RoleFeatures(
        information_timing="first_night",
        action_timing="night",
        ability_tags=frozenset({
            "information",
            "two_player_information",
            "minion_information",
        }),
    ),
    "Chef": RoleFeatures(
        information_timing="first_night",
        action_timing="night",
        ability_tags=frozenset({
            "information",
            "evil_neighbor_count",
        }),
    ),

    # Townsfolk: recurring information
    "Empath": RoleFeatures(
        information_timing="recurring",
        action_timing="night",
        ability_tags=frozenset({
            "information",
            "living_neighbors",
            "evil_neighbor_count",
        }),
    ),
    "Fortune Teller": RoleFeatures(
        information_timing="recurring",
        action_timing="night",
        ability_tags=frozenset({
            "information",
            "two_player_choice",
            "demon_detection",
            "red_herring",
        }),
    ),
    "Undertaker": RoleFeatures(
        information_timing="recurring",
        action_timing="night",
        ability_tags=frozenset({
            "information",
            "executed_player_information",
            "character_information",
        }),
    ),

    # Townsfolk: choices, triggers, and passive effects
    "Monk": RoleFeatures(
        information_timing="none",
        action_timing="night_except_first",
        ability_tags=frozenset({
            "player_choice",
            "protection",
            "demon_attack_interaction",
        }),
    ),
    "Ravenkeeper": RoleFeatures(
        information_timing="conditional",
        action_timing="triggered",
        ability_tags=frozenset({
            "information",
            "night_death_trigger",
            "player_choice",
            "character_information",
        }),
    ),
    "Virgin": RoleFeatures(
        information_timing="none",
        action_timing="triggered",
        ability_tags=frozenset({
            "nomination_trigger",
            "first_nomination_only",
            "immediate_execution_effect",
        }),
    ),
    "Slayer": RoleFeatures(
        information_timing="none",
        action_timing="day",
        ability_tags=frozenset({
            "public_action",
            "once_per_game",
            "player_choice",
            "demon_target_can_die",
        }),
    ),
    "Soldier": RoleFeatures(
        information_timing="none",
        action_timing="passive",
        ability_tags=frozenset({
            "passive_protection",
            "demon_attack_interaction",
        }),
    ),
    "Mayor": RoleFeatures(
        information_timing="none",
        action_timing="passive",
        ability_tags=frozenset({
            "passive",
            "endgame_condition",
            "alternate_win_condition",
            "night_death_interaction",
        }),
    ),

    # Outsiders
    "Butler": RoleFeatures(
        information_timing="none",
        action_timing="night",
        ability_tags=frozenset({
            "player_choice",
            "voting_restriction",
        }),
    ),
    "Drunk": RoleFeatures(
        information_timing="conditional",
        action_timing="passive",
        ability_tags=frozenset({
            "outsider",
            "believes_townsfolk_role",
            "information_unreliable",
            "ability_does_not_function_as_believed",
        }),
    ),
    "Recluse": RoleFeatures(
        information_timing="none",
        action_timing="passive",
        ability_tags=frozenset({
            "outsider",
            "registration_ambiguity",
            "may_register_as_evil",
            "may_register_as_other_character",
        }),
    ),
    "Saint": RoleFeatures(
        information_timing="none",
        action_timing="passive",
        ability_tags=frozenset({
            "outsider",
            "execution_loss_condition",
        }),
    ),

    # Minions
    "Poisoner": RoleFeatures(
        information_timing="none",
        action_timing="night",
        ability_tags=frozenset({
            "minion",
            "player_choice",
            "poisoning",
            "recurring_night_action",
        }),
    ),
    "Spy": RoleFeatures(
        information_timing="none",
        action_timing="night",
        ability_tags=frozenset({
            "minion",
            "grimoire_access",
            "registration_ambiguity",
            "may_register_as_good",
            "may_register_as_other_character",
        }),
    ),
    "Baron": RoleFeatures(
        information_timing="none",
        action_timing="setup",
        ability_tags=frozenset({
            "minion",
            "setup_modifier",
            "changes_outsider_count",
        }),
    ),
    "Scarlet Woman": RoleFeatures(
        information_timing="none",
        action_timing="triggered",
        ability_tags=frozenset({
            "minion",
            "demon_succession",
            "alive_count_threshold",
        }),
    ),

    # Demon
    "Imp": RoleFeatures(
        information_timing="none",
        action_timing="night",
        ability_tags=frozenset({
            "demon",
            "night_kill",
            "player_choice",
            "self_kill_role_change_interaction",
        }),
    ),
}


def validate_role_features() -> None:
    """Raise an error if metadata and the role catalog disagree."""
    catalog_names = {role.name for role in ROLES}
    feature_names = set(ROLE_FEATURES)

    missing = catalog_names - feature_names
    unknown = feature_names - catalog_names

    if missing or unknown:
        details = []
        if missing:
            details.append(f"missing features for: {sorted(missing)}")
        if unknown:
            details.append(f"unknown role names: {sorted(unknown)}")
        raise ValueError("Role-feature catalog mismatch: " + "; ".join(details))


def get_role_features(role_name: str) -> RoleFeatures:
    """Look up feature metadata, ignoring capitalization."""
    canonical_name = get_role(role_name).name
    return ROLE_FEATURES[canonical_name]


def has_tag(role_name: str, tag: str) -> bool:
    """Return whether the role has a particular ability tag."""
    return tag in get_role_features(role_name).ability_tags


def roles_with_tag(tag: str) -> tuple[str, ...]:
    """Return canonical role names that have a particular ability tag."""
    return tuple(
        role.name
        for role in ROLES
        if tag in ROLE_FEATURES[role.name].ability_tags
    )


def feature_tags_for(role_name: str) -> frozenset[str]:
    """Return all ability tags for a role."""
    return get_role_features(role_name).ability_tags


validate_role_features()


if __name__ == "__main__":
    for role in ROLES:
        features = get_role_features(role.name)
        print(
            f"{role.name:16} "
            f"info={features.information_timing:12} "
            f"action={features.action_timing:18} "
            f"tags={', '.join(sorted(features.ability_tags))}"
        )