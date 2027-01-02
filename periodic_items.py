"""Global scheduling and dispatch for periodic equipped-item passives."""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Any, Callable, Dict, Mapping, Sequence

from .combat_log import damage_phrase, displayed_damage, participant_ref
from .damage_types import DAMAGE_SOURCE_PERIODIC_ITEM
from .dice import roll
from .effects import (
    apply_effect_by_id,
    resource_cue,
    status_cue,
    apply_player_hp_sacrifice,
    can_receive_healing,
    damage_multiplier_from_passives,
    effect_template,
    get_effect,
    has_effect,
    has_flag,
    is_damage_immune,
    modify_stat,
    outgoing_damage_multiplier,
    percent_of_max_hp,
    remove_effect,
    untargetable_miss_log,
)
from .models import MatchState, PetState, PlayerState, combat_totals_entry
from .rules import minimum_damage
from ..content.items import ITEMS


PERIODIC_ITEM_TRIGGER = "periodic_end_of_turn"
PERIODIC_GLOBAL_DAMAGE_HANDLER = "periodic_global_damage"
# "aoe_enemy" means the same as on an ability: the opposing side only.
PERIODIC_GLOBAL_DAMAGE_TARGET_MODES = ("all_players_and_pets", "aoe_enemy")
PERIODIC_SELF_HEAL_HANDLER = "periodic_self_heal"
PERIODIC_SELF_SACRIFICE_EMPOWER_HANDLER = "periodic_self_sacrifice_empower"

# PlayerBuild currently supports these equipment slots. Periodic item ordering
# must use this tuple rather than build/items dictionary insertion order.
EQUIPMENT_SLOT_ORDER = ("weapon", "armor", "trinket")


def _no_mindgames_flip_suffix(_: Mapping[str, Any]) -> str:
    return ""


def prepare_equipment_turn(match: MatchState) -> None:
    """Publish the active turn's equipment bonuses before either player selects."""
    for owner in match.state.values():
        for item in tuple(owner.effects):
            if item.get("type") != "item_passive":
                continue
            passive = item["passive"]
            effect_id = passive.get("cycle_effect")
            if not effect_id:
                continue
            effect = get_effect(owner, effect_id)
            if effect is None:
                apply_effect_by_id(owner, effect_id)
                effect = get_effect(owner, effect_id)
            # Derive the active stack from completed turns so preparation is idempotent.
            effect["stacks"] = match.turn % passive["interval"] + 1


@dataclass(frozen=True)
class PeriodicOffense:
    damage: int
    mindgames: bool


@dataclass(frozen=True)
class PeriodicItemActivation:
    """Immutable identity plus copied metadata for one scheduled item effect."""

    owner_sid: str
    item_slot: str
    item_id: str
    passive_type: str
    passive_metadata: Mapping[str, Any]
    passive_index: int
    offense: PeriodicOffense | None = None


@dataclass(frozen=True)
class PeriodicItemHandlerContext:
    """Reusable engine services exposed to periodic-item handlers."""

    match: MatchState
    global_turn: int
    rng: Any
    player_sids: tuple[str, ...]
    turn_context: Any
    apply_damage: Callable[..., Dict[str, Any]]
    mindgames_flip_suffix: Callable[[Mapping[str, Any]], str] = (
        _no_mindgames_flip_suffix
    )
    resolve_player_produced_healing: Callable[..., Mapping[str, Any]] | None = None


PeriodicItemHandler = Callable[
    [PeriodicItemActivation, PeriodicItemHandlerContext],
    None,
]


def _periodic_global_targets(
    context: PeriodicItemHandlerContext,
    owner_sid: str,
    target_mode: str,
) -> tuple[tuple[str, PlayerState | PetState, bool], ...]:
    """Snapshot players and living owned entities in deterministic order.

    ``aoe_enemy`` leaves out the item's owner and everything they own.
    """

    targets: list[tuple[str, PlayerState | PetState, bool]] = []
    for player_sid in context.player_sids:
        if target_mode == "aoe_enemy" and player_sid == owner_sid:
            continue
        player = context.match.state.get(player_sid)
        if player is None:
            continue
        targets.append((player_sid, player, True))
        for pet_id in sorted((player.pets or {}).keys()):
            pet = player.pets.get(pet_id)
            if pet is not None and pet.hp > 0:
                targets.append((player_sid, pet, False))
    return tuple(targets)


def _periodic_global_damage_formula(
    owner: PlayerState,
    passive: Mapping[str, Any],
    context: PeriodicItemHandlerContext,
) -> int:
    scaling = passive.get("scaling")
    if not isinstance(scaling, Mapping) or not scaling:
        raise ValueError("periodic_global_damage requires non-empty scaling metadata")

    scaling_stats = scaling.get("stats")
    if not isinstance(scaling_stats, (list, tuple)) or not scaling_stats:
        raise ValueError("periodic_global_damage requires grouped scaling stats")
    normalized_stats: list[str] = []
    for stat in scaling_stats:
        if stat not in {"atk", "int"}:
            raise ValueError(
                f"periodic_global_damage does not support scaling stat '{stat}'"
            )
        normalized_stats.append(stat)
    if len(normalized_stats) != len(set(normalized_stats)):
        raise ValueError("periodic_global_damage scaling stats must be unique")

    multiplier = scaling.get("multiplier")
    if isinstance(multiplier, bool) or not isinstance(multiplier, (int, float)):
        raise ValueError("periodic_global_damage scaling multiplier must be numeric")
    if scaling.get("rounding") != "floor":
        raise ValueError("periodic_global_damage requires floor rounding")

    current_stat_total = sum(
        modify_stat(owner, stat, owner.stats.get(stat, 0))
        for stat in normalized_stats
    )
    scaled_damage = int(current_stat_total * float(multiplier))

    if "dice" in passive and passive["dice"] is None:
        return scaled_damage
    dice = passive.get("dice")
    if not isinstance(dice, str) or not dice.strip():
        raise ValueError("periodic_global_damage requires dice metadata")
    return scaled_damage + roll(dice.strip(), context.rng)


def _periodic_outgoing_damage(
    owner: PlayerState,
    base_raw_damage: int,
    context: PeriodicItemHandlerContext,
) -> int:
    challenger_mode_by_sid = getattr(
        context.turn_context,
        "challenger_mode_by_sid",
        None,
    )
    if isinstance(challenger_mode_by_sid, Mapping):
        passive_multiplier = damage_multiplier_from_passives(
            owner,
            challenger_mode=challenger_mode_by_sid.get(owner.sid),
        )
    else:
        passive_multiplier = damage_multiplier_from_passives(owner)
    effect_multiplier = outgoing_damage_multiplier(owner)

    # Match the canonical damage-modification ordering: passive first, then
    # effect-owned outgoing multipliers, with integer rounding at each stage.
    outgoing_damage = base_raw_damage
    if passive_multiplier != 1.0:
        outgoing_damage = int(outgoing_damage * passive_multiplier)
    if effect_multiplier != 1.0:
        outgoing_damage = int(outgoing_damage * effect_multiplier)
    return minimum_damage(base_raw_damage, outgoing_damage)


def _periodic_target_log_label(owner_sid: str, target: PlayerState | PetState) -> str:
    if isinstance(target, PlayerState):
        return participant_ref(target.sid)
    return f"{participant_ref(owner_sid)}'s {target.name} ({target.id})"


def _periodic_absorb_suffix(damage_result: Mapping[str, Any]) -> str:
    absorbed = int(damage_result.get("absorbed", 0) or 0)
    if absorbed <= 0:
        return ""
    parts: list[str] = []
    for entry in damage_result.get("absorbed_breakdown", []) or []:
        amount = int(entry.get("amount", 0) or 0)
        if amount > 0:
            parts.append(f"{amount} absorbed by {entry.get('name') or 'Shield'}")
    if not parts:
        parts.append(f"{absorbed} absorbed by Shield")
    return f" ({', '.join(parts)})" + "".join(
        entry.get("status_cue", "") for entry in damage_result.get("absorbed_breakdown", []) or []
    )


def periodic_self_heal(
    activation: PeriodicItemActivation,
    context: PeriodicItemHandlerContext,
) -> None:
    """Restore the equipped item's owner through the player-healing primitive."""

    owner = context.match.state.get(activation.owner_sid)
    if owner is None:
        raise ValueError(
            f"Periodic item owner '{activation.owner_sid}' is missing from match state"
        )

    passive = activation.passive_metadata
    if passive.get("target_mode") != "self":
        raise ValueError("periodic_self_heal requires target_mode='self'")
    hp_pct = passive.get("hp_pct")
    if type(hp_pct) is not int or hp_pct < 1:
        raise ValueError("periodic_self_heal requires hp_pct to be a positive integer")
    heal_value = percent_of_max_hp(owner, hp_pct)

    # Cyclone suppresses the healing event entirely, before Mindgames can
    # convert it.
    if not can_receive_healing(owner):
        return

    item = ITEMS.get(activation.item_id, {})
    item_name = str(item.get("name") or activation.item_id)
    if context.resolve_player_produced_healing is None:
        raise RuntimeError(
            "player-produced healing requires "
            "resolve_player_produced_healing"
        )
    healing_result = context.resolve_player_produced_healing(
        owner,
        owner,
        heal_value,
        source_name=item_name,
        source_id=activation.item_id,
        from_item=True,
    )
    gained = int(healing_result.get("healing_gained", 0) or 0)
    totals = combat_totals_entry(context.match.combat_totals, activation.owner_sid)
    totals["healing"] += gained
    totals["overhealing"] += int(
        healing_result.get("overhealing", heal_value - gained) or 0
    )

    if healing_result.get("twisted_by_mindgames"):
        context.match.log.append(str(healing_result.get("log") or ""))
    elif gained > 0 or passive.get("log_at_full_hp", True):
        context.match.log.append(
            f"{participant_ref(owner.sid)} heals {gained} HP{healing_result.get('resource_cue', '')} from {item_name}."
        )


def periodic_self_sacrifice_empower(
    activation: PeriodicItemActivation,
    context: PeriodicItemHandlerContext,
) -> None:
    """Pay a nonlethal current-HP cost and refresh one next-offense effect."""

    owner = context.match.state.get(activation.owner_sid)
    if owner is None:
        raise ValueError(
            f"Periodic item owner '{activation.owner_sid}' is missing from match state"
        )

    passive = activation.passive_metadata
    if passive.get("target_mode") != "self":
        raise ValueError(
            "periodic_self_sacrifice_empower requires target_mode='self'"
        )

    cost_pct = passive.get("current_hp_cost_pct")
    if (
        isinstance(cost_pct, bool)
        or not isinstance(cost_pct, (int, float))
        or cost_pct <= 0
    ):
        raise ValueError(
            "periodic_self_sacrifice_empower requires "
            "current_hp_cost_pct to be numeric and greater than zero"
        )

    minimum_cost = passive.get("minimum_cost")
    if type(minimum_cost) is not int or minimum_cost < 1:
        raise ValueError(
            "periodic_self_sacrifice_empower requires "
            "minimum_cost to be a positive integer"
        )

    minimum_hp_remaining = passive.get("minimum_hp_remaining")
    if type(minimum_hp_remaining) is not int or minimum_hp_remaining < 0:
        raise ValueError(
            "periodic_self_sacrifice_empower requires "
            "minimum_hp_remaining to be a non-negative integer"
        )

    effect_id = passive.get("effect_id")
    if not isinstance(effect_id, str) or not effect_id.strip():
        raise ValueError(
            "periodic_self_sacrifice_empower requires "
            "effect_id to be a non-empty string"
        )
    effect_id = effect_id.strip()
    effect = effect_template(effect_id)
    if not effect:
        raise ValueError(
            "periodic_self_sacrifice_empower references "
            f"unknown effect_id '{effect_id}'"
        )
    if not (effect.get("flags") or {}).get("empower_next_offense"):
        raise ValueError(
            "periodic_self_sacrifice_empower requires effect_id "
            "with empower_next_offense"
        )

    damage_multiplier = passive.get("damage_multiplier")
    if (
        isinstance(damage_multiplier, bool)
        or not isinstance(damage_multiplier, (int, float))
        or damage_multiplier <= 1.0
    ):
        raise ValueError(
            "periodic_self_sacrifice_empower requires "
            "damage_multiplier to be numeric and greater than 1.0"
        )

    item = ITEMS.get(activation.item_id, {})
    item_name = str(item.get("name") or activation.item_id)
    current_hp = int(owner.res.hp)
    requested_cost = max(minimum_cost, int(current_hp * float(cost_pct)))
    actual_cost = apply_player_hp_sacrifice(
        owner,
        requested_cost,
        minimum_hp_remaining=minimum_hp_remaining,
    )
    if actual_cost <= 0:
        context.match.log.append(
            f"{participant_ref(owner.sid)}'s {item_name} cannot devour HP and grants no empowerment."
        )
        return

    # The effect is a single non-stacking charge. A scheduled activation pays
    # again and refreshes that charge without creating a duplicate instance.
    remove_effect(owner, effect_id)
    if not apply_effect_by_id(
        owner,
        effect_id,
        overrides={"damage_mult": float(damage_multiplier)},
    ):
        raise RuntimeError(
            "periodic_self_sacrifice_empower failed to apply "
            f"effect_id '{effect_id}'"
        )
    context.match.log.append(
        f"{participant_ref(owner.sid)}'s {item_name} devours {actual_cost} HP{resource_cue(owner, hp=-actual_cost)} "
        "and empowers their next attack!" + status_cue(owner, effect_id)
    )


def _snapshot_offense(
    owner: PlayerState, passive: Mapping[str, Any], context: PeriodicItemHandlerContext,
) -> PeriodicOffense:
    base = _periodic_global_damage_formula(owner, passive, context)
    return PeriodicOffense(
        _periodic_outgoing_damage(owner, base, context),
        bool(has_effect(owner, "mindgames")),
    )


def periodic_global_damage(
    activation: PeriodicItemActivation,
    context: PeriodicItemHandlerContext,
) -> None:
    """Resolve one metadata-driven global damage pulse from an equipped item."""

    passive = activation.passive_metadata
    target_mode = passive.get("target_mode")
    if target_mode not in PERIODIC_GLOBAL_DAMAGE_TARGET_MODES:
        raise ValueError(
            "periodic_global_damage requires target_mode to be one of "
            f"{PERIODIC_GLOBAL_DAMAGE_TARGET_MODES}"
        )

    owner = context.match.state.get(activation.owner_sid)
    if owner is None:
        raise ValueError(
            f"Periodic item owner '{activation.owner_sid}' is missing from match state"
        )

    school = str(passive.get("school") or "").strip().lower()
    if school not in {"physical", "magical"}:
        raise ValueError("periodic_global_damage requires a canonical damage school")
    subschool_value = passive.get("subschool")
    subschool = (
        str(subschool_value).strip().lower()
        if isinstance(subschool_value, str) and subschool_value.strip()
        else None
    )
    item = ITEMS.get(activation.item_id, {})
    item_name = str(item.get("name") or activation.item_id)

    # A named pulse is the source of its own hits, not the item that unleashed it.
    damage_name = str(passive.get("damage_name") or item_name)

    # Target eligibility is fixed before the first packet of this activation.
    # A later committed activation creates its own fresh snapshot.
    target_snapshot = _periodic_global_targets(context, activation.owner_sid, target_mode)
    offense = activation.offense or _snapshot_offense(owner, passive, context)
    outgoing_raw_damage = offense.damage
    # An item may own the flavor wording for its own activation line. Items
    # without that metadata keep the generic handler-owned wording.
    activation_text = passive.get("activation_text")
    if isinstance(activation_text, str) and activation_text.strip():
        context.match.log.append(
            f"{participant_ref(owner.sid)}'s {item_name} {activation_text.strip()}"
        )
    else:
        context.match.log.append(f"{participant_ref(owner.sid)} triggers {item_name}.")

    total_hp_damage = 0
    immunity_school = "physical" if school == "physical" else "magic"
    for target_owner_sid, target, is_player_target in target_snapshot:
        target_label = _periodic_target_log_label(target_owner_sid, target)
        # As with other area attacks, a dodge protects only that champion.
        # Skip the packet before immunity, Mindgames, absorbs or HP cues.
        if is_player_target and passive.get("respect_untargetable") and has_flag(target, "untargetable"):
            context.match.log.append(untargetable_miss_log(target, label=target_label))
            continue
        immune_before_application = is_damage_immune(target, immunity_school)
        log_sequence_before_application = context.match.log.sequence
        target_damage = context.apply_damage(
            owner,
            target,
            outgoing_raw_damage,
            target.sid if is_player_target else target_label,
            damage_name,
            mindgames_flip_damage=offense.mindgames,
            damage_instances=[outgoing_raw_damage],
            school=school,
            subschool=subschool,
            allow_redirect=False,
            resolve_non_player_mitigation=not is_player_target,
            resolve_player_mitigation=is_player_target,
            source_kind=DAMAGE_SOURCE_PERIODIC_ITEM,
            source_id=activation.item_id if activation.offense else None,
        )
        if immune_before_application:
            # Cloak/Cyclone already emit their canonical shared-pipeline line;
            # full immunity and pet immunity need a handler-owned result line.
            if context.match.log.sequence == log_sequence_before_application:
                context.match.log.append(
                    f"{damage_name} cannot harm {target_label}; the target is immune."
                )
            continue

        total_hp_damage += int(target_damage.get("hp_damage", 0) or 0)
        landed = displayed_damage(target_damage)
        context.match.log.append(
            f"{damage_name} hits {target_label} for "
            f"{damage_phrase(landed, target_damage)}{target_damage.get('resource_cue', '')}."
            f"{_periodic_absorb_suffix(target_damage)}"
            f"{context.mindgames_flip_suffix(target_damage)}"
        )

    combat_totals_entry(
        context.match.combat_totals,
        activation.owner_sid,
    )["damage"] += total_hp_damage


PERIODIC_ITEM_HANDLERS: dict[str, PeriodicItemHandler] = {
    PERIODIC_GLOBAL_DAMAGE_HANDLER: periodic_global_damage,
    PERIODIC_SELF_HEAL_HANDLER: periodic_self_heal,
    PERIODIC_SELF_SACRIFICE_EMPOWER_HANDLER: periodic_self_sacrifice_empower,
}


def _periodic_metadata_error(
    item_id: str,
    passive_index: int,
    detail: str,
) -> ValueError:
    return ValueError(
        f"Invalid periodic item metadata for item '{item_id}' "
        f"passive index {passive_index}: {detail}"
    )


def _validated_schedule(
    item_id: str,
    passive_index: int,
    passive: Mapping[str, Any],
) -> tuple[str, int, int]:
    passive_type = passive.get("type")
    if not isinstance(passive_type, str) or not passive_type.strip():
        raise _periodic_metadata_error(
            item_id,
            passive_index,
            "type must be a non-empty string",
        )

    if "interval" not in passive:
        raise _periodic_metadata_error(
            item_id,
            passive_index,
            "interval is required",
        )
    interval = passive.get("interval")
    if type(interval) is not int or interval < 1:
        raise _periodic_metadata_error(
            item_id,
            passive_index,
            "interval must be a positive integer",
        )

    if "first_trigger_turn" not in passive:
        raise _periodic_metadata_error(
            item_id,
            passive_index,
            "first_trigger_turn is required",
        )
    first_trigger_turn = passive.get("first_trigger_turn")
    if type(first_trigger_turn) is not int or first_trigger_turn < 1:
        raise _periodic_metadata_error(
            item_id,
            passive_index,
            "first_trigger_turn must be a positive integer",
        )

    return passive_type.strip(), interval, first_trigger_turn


def _passive_entries(item: Mapping[str, Any]) -> tuple[tuple[int, Mapping[str, Any]], ...]:
    passive_data = item.get("passive")
    if isinstance(passive_data, Mapping):
        return ((0, passive_data),)
    if isinstance(passive_data, list):
        return tuple(
            (index, passive)
            for index, passive in enumerate(passive_data)
            if isinstance(passive, Mapping)
        )
    return ()


def collect_periodic_item_activations(
    match: MatchState,
    current_turn: int,
) -> tuple[PeriodicItemActivation, ...]:
    """Collect one ordered activation snapshot from canonical equipment state."""

    activations: list[PeriodicItemActivation] = []
    for owner_sid in tuple(match.players):
        owner = match.state.get(owner_sid)
        if not owner or not owner.build:
            continue
        equipped_items = owner.build.items or {}
        for item_slot in EQUIPMENT_SLOT_ORDER:
            item_id = equipped_items.get(item_slot)
            if not item_id:
                continue
            item = ITEMS.get(item_id)
            if not item:
                continue
            for passive_index, passive in _passive_entries(item):
                if passive.get("trigger") != PERIODIC_ITEM_TRIGGER:
                    continue
                passive_type, interval, first_trigger_turn = _validated_schedule(
                    item_id,
                    passive_index,
                    passive,
                )
                if current_turn < first_trigger_turn:
                    continue
                if (current_turn - first_trigger_turn) % interval != 0:
                    continue
                passive_snapshot = MappingProxyType(deepcopy(dict(passive)))
                activations.append(
                    PeriodicItemActivation(
                        owner_sid=owner_sid,
                        item_slot=item_slot,
                        item_id=item_id,
                        passive_type=passive_type,
                        passive_metadata=passive_snapshot,
                        passive_index=passive_index,
                    )
                )
    return tuple(activations)


def dispatch_periodic_item_activations(
    activations: Sequence[PeriodicItemActivation],
    context: PeriodicItemHandlerContext,
    *,
    before_dispatch: Callable[[], None] | None = None,
) -> None:
    """Resolve all handler lookups before executing the activation snapshot."""

    dispatch_plan: list[tuple[PeriodicItemHandler, PeriodicItemActivation]] = []
    for activation in activations:
        handler = PERIODIC_ITEM_HANDLERS.get(activation.passive_type)
        if handler is None:
            raise ValueError(
                f"Unknown periodic item handler type '{activation.passive_type}' "
                f"for item '{activation.item_id}'"
            )
        dispatch_plan.append((handler, activation))

    if dispatch_plan and before_dispatch is not None:
        before_dispatch()

    # Ordinary items retain their live, per-activation snapshots and RNG order.
    # Cycle finishers commit together after those items, before any finisher
    # can change another wielder's HP-dependent outgoing modifiers.
    finishers = []
    for handler, activation in dispatch_plan:
        if activation.passive_metadata.get("cycle_effect"):
            finishers.append((handler, activation))
        else:
            handler(activation, context)

    committed = []
    for handler, activation in finishers:
        owner = context.match.state[activation.owner_sid]
        offense = _snapshot_offense(owner, activation.passive_metadata, context)
        committed.append((handler, replace(activation, offense=offense)))
    for handler, activation in committed:
        handler(activation, context)
    for _, activation in committed:
        remove_effect(context.match.state[activation.owner_sid], activation.passive_metadata["cycle_effect"])


def resolve_periodic_item_stage(
    *,
    match: MatchState,
    rng: Any,
    turn_context: Any,
    apply_damage: Callable[..., Dict[str, Any]],
    mindgames_flip_suffix: Callable[[Mapping[str, Any]], str] = (
        _no_mindgames_flip_suffix
    ),
    resolve_player_produced_healing: Callable[..., Mapping[str, Any]] | None = None,
    before_dispatch: Callable[[], None] | None = None,
) -> tuple[PeriodicItemActivation, ...]:
    """Snapshot and dispatch scheduled item effects once for the active turn."""

    # match.turn counts completed turns until resolve_turn finishes. The stage
    # therefore schedules against the one-based global turn being resolved.
    global_turn = int(match.turn) + 1
    player_sids = tuple(match.players)
    activations = collect_periodic_item_activations(match, global_turn)
    context = PeriodicItemHandlerContext(
        match=match,
        global_turn=global_turn,
        rng=rng,
        player_sids=player_sids,
        turn_context=turn_context,
        apply_damage=apply_damage,
        mindgames_flip_suffix=mindgames_flip_suffix,
        resolve_player_produced_healing=resolve_player_produced_healing,
    )
    dispatch_periodic_item_activations(
        activations,
        context,
        before_dispatch=before_dispatch,
    )
    return activations
