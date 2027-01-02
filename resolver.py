# games/duel/engine/resolver.py
import json
import math
import re
from dataclasses import dataclass, field
from functools import partial
from typing import Dict, Any, List, Optional, Tuple, Callable, Collection, Mapping, TypedDict
from .combat_log import damage_phrase, displayed_damage, participant_ref
from .models import MatchState, PlayerState, PlayerBuild, Resources, PetState, combat_totals_entry, new_combat_totals
from .damage_events import PassiveDamageEvent, make_queued_damage_event
from .periodic_items import EQUIPMENT_SLOT_ORDER, prepare_equipment_turn, resolve_periodic_item_stage
from .damage_types import (
    DAMAGE_SOURCE_ABSORB_EXPLOSION,
    DAMAGE_SOURCE_DIRECT_ABILITY,
    DAMAGE_SOURCE_DOT_TICK,
    DAMAGE_SOURCE_DISPEL,
    DAMAGE_SOURCE_PET,
    DAMAGE_SOURCE_ON_HIT_PROC,
    DAMAGE_SOURCE_SELF,
    damage_school,
    normalize_damage_source_kind,
)
from .dice import rng_for, roll
from .rules import base_damage, hit_chance, clamp, minimum_damage
from ..content.abilities import ABILITIES
from ..content.classes import CLASSES, class_display_name, normalize_class_id
from ..content.items import ITEMS
from ..content.balance import CRITICAL_MULTIPLIER, DEFAULTS, CAPS
from ..content.pets import PETS


MAX_ABILITY_ID_CHARACTERS = 100
# No ID has one, but names such as Tiger's Fury do. Phones type the curly ones.
_APOSTROPHES = str.maketrans("", "", "'\u2018\u2019")


def normalize_command_input(text: object) -> str:
    """Normalize player-entered command text to canonical lookup form."""
    if not isinstance(text, str):
        return ""
    return "_".join(text.translate(_APOSTROPHES).lower().split())


def normalize_player_action(action: object) -> Dict[str, str]:
    """Validate and return the minimal canonical player-action shape."""
    if not isinstance(action, dict):
        raise ValueError("Action submission must be an object.")
    if set(action) != {"ability_id"}:
        raise ValueError("Action submission must contain only ability_id.")

    raw_ability_id = action["ability_id"]
    if not isinstance(raw_ability_id, str):
        raise ValueError("Ability ID must be text.")
    if len(raw_ability_id) > MAX_ABILITY_ID_CHARACTERS:
        raise ValueError("Ability ID is too long.")

    ability_id = normalize_command_input(raw_ability_id)
    if not ability_id:
        raise ValueError("Ability ID cannot be empty.")
    if len(ability_id) > MAX_ABILITY_ID_CHARACTERS:
        raise ValueError("Ability ID is too long.")
    return {"ability_id": ability_id}


def ability_has_direct_damage(ability: Mapping[str, Any]) -> bool:
    """Return whether an ability dispatches immediate direct-damage packets."""

    if "direct_damage" in ability:
        explicit = ability["direct_damage"]
        if type(explicit) is not bool:
            raise ValueError("ability direct_damage must be a boolean")
        return explicit

    return any(
        value is not None and value != {} and value != []
        for value in (
            ability.get("dice"),
            ability.get("scaling"),
            ability.get("flat_damage"),
        )
    )


def entity_type_of(target: PlayerState | PetState | None, default: str | None = None) -> str | None:
    """Return normalized entity_type for a runtime entity, if available."""
    if target is None:
        return default
    entity_type = current_entity_type(target)
    if entity_type is None:
        return default
    normalized = str(entity_type).strip().lower()
    return normalized or default


def is_entity_type(target: PlayerState | PetState | None, entity_type: str) -> bool:
    """Convenience helper for future mechanics checks against runtime entities."""
    expected = str(entity_type or "").strip().lower()
    if not expected:
        return False
    return entity_type_of(target) == expected

from .pet_ai import balance_linked_hp, change_pet_template, run_pet_phase, cleanup_pets, living_pet_labels, prepare_pet_pre_action_effects, trigger_pre_action_special, apply_pet_resource_regen

# Centralized mechanics (passives/DoTs/mitigation/regen) live here.
from .effects import (
    current_entity_type,
    ability_target_mode,
    is_aoe_ability,
    is_single_target_ability,
    PlayerProducedHealingEvent,
    trigger_on_hit_passives,
    damage_multiplier_from_passives,
    grant_player_resource,
    apply_player_hp_sacrifice,
    apply_player_healing,
    can_receive_healing,
    percent_of_max_hp,
    roll_critical_heal,
    challenger_resource_cost_multiplier,
    challenger_resource_stance_mode,
    end_of_turn,
    end_of_turn_pet,
    apply_effect_by_id,
    damage_event,
    healing_event,
    pet_called_cue,
    pet_changed_cue,
    pet_gone_cue,
    resource_cue,
    GainCues,
    reserve_gain_cues,
    status_cue,
    status_playback,
    FORM_CLEAR_EFFECT_IDS,
    apply_form,
    break_stealth_on_damage,
    has_effect,
    remove_effect,
    remove_stealth,
    modify_stat,
    is_stunned,
    cannot_act,
    get_cant_act_reason,
    is_stealthed,
    is_immune_all,
    damage_immunity_source,
    immunity_log,
    is_damage_immune,
    is_crowd_control_effect,
    is_harmful_effect,
    single_target_redirect_pet,
    forced_miss_reason,
    EffectBlock,
    block_from_flag,
    harmful_effect_block,
    ignores_crowd_control,
    EVADED_MISS_LOG,
    untargetable_miss_log,
    flag_source,
    has_flag,
    add_absorb,
    consume_absorbs,
    absorb_total,
    build_effect,
    dispel_effects,
    dispel_matching,
    dispel_random,
    extend_effect,
    remove_crowd_control,
    apply_ability_dot,
    remaining_dot_damage,
    tick_player_effects,
    FORM_EFFECT_IDS,
    current_form_id,
    get_effect,
    ability_damage_school,
    conditional_damage_bonus,
    free_cost_effects,
    mitigate_dot_tick,
    start_battlefield_effect,
    outgoing_damage_multiplier,
    outgoing_damage_empowerment_logs,
    is_dispellable_by,
    effect_template,
    effect_has_tag,
    is_magical_harmful_effect,
    normalize_school,
    resolve_incoming_damage,
    consume_effect_stack,
    effect_stack_count,
)


class ActionResult(TypedDict, total=False):
    """Shape of the dict returned by ``resolve_action()`` (plain dict at runtime).

    Documentation only — the engine intentionally keeps action results as
    plain dicts and every consumer reads keys with ``result.get(...)``.
    ``total=False`` because early-return paths (cant-act, blocked, miss,
    pass-turn, special-ability handlers) return partial dicts carrying only
    ``damage`` / ``healing`` / ``log`` and sometimes ``ability_id`` /
    ``pre_logs`` / ``extra_logs``; only the full damage-resolution path
    returns the complete shape. ``finalize_action()`` may also hand back a
    resolved immediate-action context, which reuses this shape plus internal
    bookkeeping keys (``resolved`` / ``ability`` / ``immediate``).
    """

    damage: int
    healing: int
    # Player-produced requested healing lost only to an upper hp_max cap during
    # this action; credited to the actor's "overhealing" total, never "healing".
    overhealing: int
    log: str
    pre_logs: List[str]
    # Mixed list: plain str log lines plus QueuedDamageEvent dicts (see
    # damage_events.QueuedDamageEvent) applied later by append_extra_logs().
    extra_logs: List[Any]
    ability_id: str
    damage_instances: List[int]
    critical_instances: set[int]
    landed_recipient: PlayerState | PetState | None
    aoe_critical: bool
    # AoE-mode abilities report champion damage via these keys; aoe_raw_damage
    # is pre-pet-mitigation and is re-resolved per pet target at apply time.
    aoe_incoming_damage: int
    aoe_raw_damage: int
    aoe_raw_damage_instances: List[int]
    # True when a guarding pet takes the hit: damage is still unmitigated and
    # apply_damage() mitigates it for whoever the packet lands on.
    requires_mitigation: bool
    redirect_log: Optional[str]  # interception line of a cast that deals no packet
    damage_type: str  # legacy alias of school kept for older consumers
    school: str
    subschool: Optional[str]
    source_kind: str  # metadata-only classification (see damage_types.py)
    dot_damage_multiplier: float  # the caster's share of an attached DoT's tick, snapshotted at the cast
    mindgames_flip_damage: bool
    skip_direct_target_damage: bool
    # Action-start Challenger stance snapshot for deferred damage-based
    # resource gains (see snapshot-vs-live rules in AGENTS.md).
    resource_challenger_mode: Optional[str]
    deferred: bool  # a cast with resolves_last, held back until both direct hits land


class DamageApplicationResult(TypedDict, total=False):
    """Shape of the dict returned by ``apply_damage()`` / ``_empty_damage_result()``.

    Documentation only — damage application keeps returning plain dicts and
    consumers (resolver stages, pet_ai, log formatting) read keys with
    ``.get(...)``. All keys below are present on every current return path
    except ``redirected_to`` and ``recipient``, which only the full application
    path attaches — hence ``total=False``.
    """

    hp_damage: int  # actual HP dealt after absorbs; 0 when flipped by Mindgames
    overkill: int  # excess pet damage, for display only
    absorbed: int
    absorbed_breakdown: List[Dict[str, Any]]
    # Per-hit HP damage, overkill, absorbs and cues keep each displayed roll separate.
    instances: List[Dict[str, Any]]
    # Playback reference for the packet's actual HP/shield change, for logs that
    # show one total. Per-hit logs use the same key on each instance.
    resource_cue: str
    # Nominal converted damage on a Mindgames flip. Direct-DoT application uses
    # it as evidence the source hit resolved; do not rename or redefine it.
    mindgames_healing: int
    # Actual HP the flip target gained (capped at hp_max). Healing/overhealing
    # totals and flip-log wording use this, never the nominal amount.
    mindgames_healing_gained: int
    mindgames_healing_cue: str  # playback reference for that gain
    # Entity-aware visible label for the player or pet healed by the flip.
    mindgames_healing_target_label: str
    # SID of the player the flip healed; omitted for pet recipients.
    mindgames_healing_target_sid: Optional[str]
    redirected_to: Optional[str]  # redirect pet name; only on the full path
    recipient: PlayerState | PetState  # who took the packet; only on the full path
    redirect_log: Optional[str]
    school: str
    subschool: Optional[str]
    source_kind: Optional[str]  # normalized echo of the caller's source_kind


class PlayerHealingApplicationResult(TypedDict, total=False):
    """Typed result for one player-produced HP-healing event.

    The result keeps normal healing, cap loss, and Mindgames-twisted damage
    separate so callers never reconstruct conversion behavior from one
    ambiguous integer.
    """

    requested_healing: int
    critical: bool  # the heal's own roll, never inferred from the amount or log
    healing_gained: int
    resource_cue: str  # playback reference for the actual gain
    overhealing: int
    twisted_by_mindgames: bool
    twisted_hp_damage: int
    twisted_absorbed: int
    twisted_absorbed_breakdown: List[Dict[str, Any]]
    twisted_immune: bool
    recipient_label: str
    source_name: str
    log: str
    pet_defeated: bool
    pet_gone_cue: str  # playback reference for the text that announces that defeat
    damage_data: DamageApplicationResult


def _entity_log_label(recipient: PlayerState | PetState, *, include_pet_id: bool = False) -> str:
    if isinstance(recipient, PlayerState):
        return participant_ref(recipient.sid)
    label = f"{participant_ref(recipient.owner_sid)}'s {recipient.name}"
    return f"{label} ({recipient.id})" if include_pet_id else label


def format_mindgames_twisted_healing_log(
    result: PlayerHealingApplicationResult,
) -> str:
    """Return the canonical entity-aware healing-to-damage conversion log."""

    requested = int(result.get("requested_healing", 0) or 0)
    source_name = str(result.get("source_name") or "healing")
    recipient_label = str(result.get("recipient_label") or "the target")
    hp_damage = int(result.get("twisted_hp_damage", 0) or 0)
    absorbed = int(result.get("twisted_absorbed", 0) or 0)
    prefix = (
        f"Mindgames twists {requested} healing from {source_name} into Shadow damage; "
    )
    packet = result["damage_data"]
    damage = damage_phrase(hp_damage + packet.get("overkill", 0), packet) + packet.get("resource_cue", "")
    if result.get("twisted_immune"):
        return f"{prefix}{recipient_label} is immune and takes {damage}."

    line = f"{prefix}{recipient_label} takes {damage}."
    if absorbed <= 0:
        return line

    absorb_parts: list[str] = []
    for entry in result.get("twisted_absorbed_breakdown", []) or []:
        amount = int(entry.get("amount", 0) or 0)
        if amount > 0:
            absorb_parts.append(
                f"{amount} absorbed by {entry.get('name') or 'Shield'}." + entry.get("status_cue", "")
            )
    if not absorb_parts:
        absorb_parts.append(f"{absorbed} absorbed by Shield.")
    return f"{line} {' '.join(absorb_parts)}"


def resolve_player_produced_healing(
    producer: PlayerState,
    recipient: PlayerState | PetState,
    requested_amount: int,
    *,
    source_name: str,
    apply_damage: Callable[..., DamageApplicationResult],
    source_id: str | None = None,
    from_item: bool = False,
    recipient_label: str | None = None,
    source_kind: str | None = None,
    critical: bool = False,
    handle_pet_defeat: Callable[[PetState], str] | None = None,
) -> PlayerHealingApplicationResult:
    """Resolve player-produced HP healing for a final player or pet recipient.

    Normal player HP application stays in ``apply_player_healing()`` and normal
    pet HP application stays local. When the producer has Mindgames, the full
    requested pre-cap amount becomes terminal Shadow damage through the shared
    damage pipeline.

    ``source_id`` (an ability, effect or item ID) and ``from_item`` only tell
    the HP bar which effect to play.
    """

    requested = max(0, int(requested_amount or 0))
    final_label = recipient_label or _entity_log_label(recipient, include_pet_id=True)
    result: PlayerHealingApplicationResult = {
        "requested_healing": requested,
        "critical": critical,
        "healing_gained": 0,
        "overhealing": 0,
        "twisted_by_mindgames": False,
        "twisted_hp_damage": 0,
        "twisted_absorbed": 0,
        "twisted_absorbed_breakdown": [],
        "twisted_immune": False,
        "recipient_label": final_label,
        "source_name": source_name,
        "log": "",
        "pet_defeated": False,
    }
    if requested <= 0 or not can_receive_healing(recipient):
        return result

    if not has_effect(producer, "mindgames"):
        if isinstance(recipient, PlayerState):
            gained = apply_player_healing(recipient, requested)
        else:
            hp_before = int(recipient.hp)
            recipient.hp = min(int(recipient.hp_max), hp_before + requested)
            gained = max(0, int(recipient.hp) - hp_before)
        result["healing_gained"] = gained
        result["resource_cue"] = resource_cue(recipient, hp=gained, event=healing_event(
            producer, source_id=source_id, from_item=from_item, critical=critical))
        result["overhealing"] = max(0, requested - gained)
        return result

    damage_data = apply_damage(
        producer,
        recipient,
        requested,
        recipient.sid if isinstance(recipient, PlayerState) else final_label,
        f"Mindgames-twisted {source_name}",
        mindgames_flip_damage=False,
        damage_instances=[requested],
        school="magical",
        subschool="shadow",
        allow_redirect=False,
        resolve_non_player_mitigation=False,
        resolve_player_mitigation=False,
        source_kind=source_kind or DAMAGE_SOURCE_SELF,
        source_id="mindgames",
    )
    hp_damage = int(damage_data.get("hp_damage", 0) or 0)
    absorbed = int(damage_data.get("absorbed", 0) or 0)
    result.update(
        {
            "twisted_by_mindgames": True,
            "twisted_hp_damage": hp_damage,
            "twisted_absorbed": absorbed,
            "twisted_absorbed_breakdown": list(
                damage_data.get("absorbed_breakdown", []) or []
            ),
            "twisted_immune": hp_damage == 0 and absorbed == 0,
            "damage_data": damage_data,
        }
    )
    if (
        isinstance(recipient, PetState)
        and int(recipient.hp) <= 0
        and handle_pet_defeat is not None
    ):
        result["pet_defeated"] = True
        result["pet_gone_cue"] = handle_pet_defeat(recipient)
    result["log"] = format_mindgames_twisted_healing_log(result)
    return result


def _empty_damage_result(
    *,
    school: str,
    subschool: str | None,
    redirect_log: str | None = None,
    source_kind: str | None = None,
) -> DamageApplicationResult:
    return {
        "hp_damage": 0,
        "absorbed": 0,
        "absorbed_breakdown": [],
        "instances": [],
        "mindgames_healing": 0,
        "mindgames_healing_gained": 0,
        "school": school,
        "subschool": subschool,
        "source_kind": source_kind,
        "redirect_log": redirect_log,
    }


def _build_damage_instance_values(incoming: int, damage_instances: list[int] | None) -> list[int]:
    instance_values = [max(0, int(value or 0)) for value in (damage_instances or []) if int(value or 0) > 0]
    accounted = sum(instance_values)
    if incoming > accounted:
        instance_values.append(incoming - accounted)
    if not instance_values:
        instance_values = [incoming]
    return instance_values


CLARITY_OF_MIND_EFFECT_ID = "clarity_of_mind"
CLARITY_OF_MIND_MULTIPLIER = 1.4
CLARITY_OF_MIND_ABILITY_IDS = {"flash_heal", "penance", "penance_self"}


def _consume_clarity_of_mind_on_cast(actor: PlayerState, ability_id: str) -> bool:
    if ability_id not in CLARITY_OF_MIND_ABILITY_IDS:
        return False
    if not has_effect(actor, CLARITY_OF_MIND_EFFECT_ID):
        return False
    consume_effect_stack(actor, CLARITY_OF_MIND_EFFECT_ID, amount=1)
    return True


def _apply_clarity_of_mind_bonus(amount: int, consumed: bool) -> int:
    if not consumed or amount <= 0:
        return amount
    return int(amount * CLARITY_OF_MIND_MULTIPLIER)


def hp_share(player: PlayerState, hp_pct_by_sid: Mapping[str, float] | None = None) -> float:
    """Share of max HP: from the turn-start snapshot when one is passed, else live."""
    if hp_pct_by_sid is not None:
        return hp_pct_by_sid[player.sid]
    return player.res.hp / max(1, player.res.hp_max)


def death_damage_doubled(target: PlayerState, hp_pct_by_sid: Mapping[str, float] | None = None) -> bool:
    return hp_share(target, hp_pct_by_sid) < 0.2


# Ability-specific empowerment ("empowered_by" ability metadata). Fixed
# per-ability empowered formula variants (e.g. empowered Mind Blast) are
# declared in ability data and resolved through the two helpers below. Broad
# modifiers — Flame Dance, Avenging Wrath's global outgoing multiplier,
# Onslaught stacks, generic empower_next_offense effects — are separate
# systems and must not be folded into this path.

def active_ability_empowerment(actor: PlayerState, ability: Dict[str, Any]) -> Dict[str, Any] | None:
    """Return the ability's ``empowered_by`` spec when its effect is active on the actor."""
    empowerment = ability.get("empowered_by")
    if not isinstance(empowerment, dict):
        return None
    effect_id = str(empowerment.get("effect_id") or "")
    if not effect_id:
        return None
    if not has_effect(actor, effect_id):
        return None
    return empowerment


def consume_ability_empowerment(actor: PlayerState, empowerment: Dict[str, Any]) -> None:
    """Consume the empowering effect as declared by the spec's ``consume`` entry."""
    consume = empowerment.get("consume")
    if not consume:
        return
    effect_id = str(empowerment.get("effect_id") or "")
    mode = str(consume.get("mode") or "")
    if mode == "remove":
        remove_effect(actor, effect_id)
    elif mode == "stack":
        consume_effect_stack(actor, effect_id, amount=int(consume.get("amount", 1) or 1))
    else:
        raise ValueError(f"unsupported empowered_by consume mode {mode!r} for effect {effect_id!r}")


def commit_ability_empowerment(actor: PlayerState, ability: Dict[str, Any], log_parts: list[str]) -> Dict[str, Any] | None:
    """Keep the formula for every hit, but spend the charge once, before a dodge can end the cast."""
    empowerment = active_ability_empowerment(actor, ability)
    if empowerment:
        consume_ability_empowerment(actor, empowerment)
        if empowerment.get("log"):
            log_parts.append(empowerment["log"])
        if empowerment.get("consume"):
            log_parts[-1] += status_cue(actor, empowerment["effect_id"])
    return empowerment


def _active_live_pet(owner: PlayerState) -> PetState | None:
    active_pet_id = getattr(owner, "active_pet_id", None)
    if active_pet_id:
        pet = (getattr(owner, "pets", {}) or {}).get(active_pet_id)
        if pet is not None and int(getattr(pet, "hp", 0) or 0) > 0:
            return pet
    # Otherwise the pet that stays, such as a Ghoul, comes before a summon that
    # leaves by itself. A Ghoul's time as a Monstrosity doesn't make it leave.
    living = [pet for pet in owner.pets.values() if pet.hp > 0]
    return min(
        living, key=lambda pet: (pet.duration is not None and not pet.original_template_id, pet.id), default=None
    )

def _can_reapply_effect(target: PlayerState | PetState, effect_id: str) -> bool:
    template = effect_template(effect_id)
    if template.get("stackable") or template.get("on_reapply") == "refresh":
        return True
    return not has_effect(target, effect_id)


def _is_rage_spending_damaging_ability(ability: Dict[str, Any], has_damage: bool) -> bool:
    if not has_damage:
        return False
    return int(((ability.get("cost") or {}).get("rage", 0) or 0)) > 0


def _apply_damage_application_stage(
    target_entity: PlayerState | PetState,
    instance_damage: list[int],
    *,
    is_player_entity: bool,
    school: str,
    source_id: str | None = None,
    critical_instances: Collection[int] = (),
) -> tuple[list[Dict[str, Any]], int, int, list[Dict[str, Any]]]:
    """
    Resolution layer: damage_application.
    Applies absorb consumption in instance order and then subtracts remaining HP.
    The school, source and critical hits only describe each hit to the HP bar.
    """
    instance_results: list[Dict[str, Any]] = []
    total_absorbed = 0
    total_remaining = 0
    total_breakdown: list[Dict[str, Any]] = []

    for index, value in enumerate(instance_damage):
        if is_player_entity:
            remaining, absorbed, breakdown = consume_absorbs(target_entity, value)
        else:
            # Pets die at zero. Distribute the HP they actually lose in hit
            # order so later hits can't grant resources, healing or damage credit.
            remaining = min(value, max(0, target_entity.hp - total_remaining))
            absorbed, breakdown = 0, []
        total_absorbed += absorbed
        total_remaining += remaining
        event = damage_event(school, source_id=source_id, critical=index in critical_instances)
        instance_results.append({
            "absorbed": absorbed, "hp_damage": remaining, "absorbed_breakdown": breakdown,
            "overkill": value - remaining - absorbed,
            "resource_cue": "".join(entry.get("resource_cue", "") for entry in breakdown)
                            + resource_cue(target_entity, hp=-remaining, event=event),
        })
        total_breakdown.extend(breakdown)

    if total_remaining > 0:
        if is_player_entity:
            target_entity.res.hp -= total_remaining
            target_entity.damage_taken_this_turn += total_remaining
        else:
            target_entity.hp -= total_remaining

    return instance_results, total_absorbed, total_remaining, total_breakdown


def _break_effects_and_collect_labels(
    target_entity: PlayerState | PetState,
    *,
    break_on_damage_effect_name: Callable[[Dict[str, Any]], str],
    source_ability_name: str | None = None,
) -> list[tuple[str, str]]:
    removed_labels: list[tuple[str, str]] = []
    for effect in list(getattr(target_entity, "effects", []) or []):
        has_legacy_flag = (effect.get("flags", {}) or {}).get("break_on_damage")
        if not (effect_has_tag(effect, "break_on_damage") or has_legacy_flag):
            continue
        effect_id = effect.get("id")
        if not effect_id:
            continue
        if (
            source_ability_name
            and effect.get("break_on_damage_ignore_source_hit")
            and str(effect.get("source_ability_name") or "") == source_ability_name
        ):
            continue
        removed_labels.append((effect_id, break_on_damage_effect_name(effect)))
        remove_effect(target_entity, effect_id)
    return removed_labels


def _resolve_target_post_damage_reactions_stage(
    *,
    target_entity: PlayerState | PetState,
    hp_damage: int,
    instances: list[Dict[str, Any]],
    is_player_entity: bool,
    source_ability_name: str,
    stealth_damage_taken_by_sid: Dict[str, int],
    deferred_stealth_break_logs: list[str],
    deferred_break_on_damage_logs: list[str],
    break_on_damage_effect_name: Callable[[Dict[str, Any]], str],
    grant_resource: Callable[..., int],
) -> None:
    if hp_damage <= 0:
        return
    if is_player_entity:
        was_stealthed = is_stealthed(target_entity)
        sid = str(getattr(target_entity, "sid", "") or "")
        cumulative_damage = hp_damage
        if sid:
            cumulative_damage = int(stealth_damage_taken_by_sid.get(sid, 0) or 0) + hp_damage
            stealth_damage_taken_by_sid[sid] = cumulative_damage
        break_stealth_on_damage(target_entity, cumulative_damage)
        broken_effects = _break_effects_and_collect_labels(
            target_entity,
            break_on_damage_effect_name=break_on_damage_effect_name,
            source_ability_name=source_ability_name,
        )
        if was_stealthed and not is_stealthed(target_entity):
            deferred_stealth_break_logs.append(
                f"{participant_ref(target_entity.sid)} stealth broken by {source_ability_name}."
                + status_cue(target_entity, "stealth")
            )
        for effect_id, effect_name in broken_effects:
            deferred_break_on_damage_logs.append(
                f"{effect_name} on {participant_ref(target_entity.sid)} breaks on damage."
                + status_cue(target_entity, effect_id)
            )
        if current_form_id(target_entity) == "bear_form":
            grant_resource(target_entity, "rage", hp_damage, gain_cues=reserve_gain_cues(target_entity, instances))
        return
    broken_effects = _break_effects_and_collect_labels(
        target_entity,
        break_on_damage_effect_name=break_on_damage_effect_name,
        source_ability_name=source_ability_name,
    )
    for effect_id, effect_name in broken_effects:
        deferred_break_on_damage_logs.append(
            f"{effect_name} on {_entity_log_label(target_entity)} breaks on damage." + status_cue(target_entity, effect_id)
        )


def _resolve_backlash(
    actor: PlayerState,
    ability: Mapping[str, Any],
    damage: int,
    *,
    apply_damage: Callable[..., Dict[str, Any]],
    absorb_suffix: Callable[[int, list[Dict[str, Any]] | None], str],
) -> str:
    """Hit the caster with their own ability's ``backlash_from_damage``, and return the log line."""
    result = apply_damage(
        actor,
        actor,
        damage,
        actor.sid,
        f"{ability['name']} backlash",
        mindgames_flip_damage=False,
        damage_instances=[damage],
        school=ability["school"],
        subschool=ability["subschool"],
        allow_redirect=False,
        source_kind=DAMAGE_SOURCE_SELF,
    )
    return (
        f"{participant_ref(actor.sid)} suffers {damage_phrase(damage, result)}{result.get('resource_cue', '')} "
        f"from the backlash of {ability['name']}.{absorb_suffix(result['absorbed'], result['absorbed_breakdown'])}"
    )


def _resolve_actor_post_damage_reactions_stage(
    *,
    actor_sid: str,
    dealt: int,
    ability_id: str,
    ability: Dict[str, Any],
    actor: PlayerState,
    resolve_player_produced_healing: Callable[..., PlayerHealingApplicationResult],
    grant_resource: Callable[..., int],
    combat_totals: Dict[str, Dict[str, int]],
    log: list[str],
    gain_cues: GainCues,
    absorbed: int,
    shield_gain_cues: GainCues,
    resource_challenger_mode: str | None = None,
) -> None:
    if dealt > 0 and ability.get("heal_from_dealt_damage") and actor.res:
        source_name = str(ability.get("name") or "their attack")
        healing_result = resolve_player_produced_healing(
            actor,
            actor,
            dealt,
            source_name=source_name,
            source_id=ability_id,
            from_item=bool(ability.get("requires_weapon")),  # the weapon grants the ability
        )
        gained = int(healing_result.get("healing_gained", 0) or 0)
        totals = combat_totals_entry(combat_totals, actor_sid)
        totals["healing"] += gained
        totals["overhealing"] += int(healing_result.get("overhealing", 0) or 0)
        if healing_result.get("twisted_by_mindgames"):
            log.append(str(healing_result.get("log") or ""))
        elif gained > 0:
            log.append(f"{participant_ref(actor_sid)} heals {gained} HP{healing_result.get('resource_cue', '')} from {source_name}.")

    lifesteal = float(ability.get("heal_from_damage", 0) or 0)
    if dealt > 0 and lifesteal > 0 and actor.res:
        heal_value = int(dealt * lifesteal)
        source_name = str(ability.get("name") or "Lifesteal")
        healing_result = resolve_player_produced_healing(
            actor,
            actor,
            heal_value,
            source_name=source_name,
            source_id=ability_id,
        )
        gained = int(healing_result.get("healing_gained", 0) or 0)
        totals = combat_totals_entry(combat_totals, actor_sid)
        totals["healing"] += gained
        totals["overhealing"] += int(healing_result.get("overhealing", 0) or 0)
        if healing_result.get("twisted_by_mindgames"):
            log.append(str(healing_result.get("log") or ""))
        elif gained > 0:
            log.append(f"{participant_ref(actor_sid)} drains {gained} HP{healing_result.get('resource_cue', '')}.")

    # Damage-based resource gains resolve here, after the primary hit AND every
    # queued proc / strike-again event has actually landed, so ``dealt`` reflects
    # real HP dealt (post redirect / absorb / mitigation / Mindgames) rather than
    # speculative pre-resolution damage. Same-action gains use the actor's
    # action-start Challenger snapshot (``resource_challenger_mode``).
    # ``gain_cues`` holds the reserved cue of each of those hits.
    dealt_resource_gain = ability.get("resource_gain_on_dealt", {})
    if dealt_resource_gain and actor.res:
        for resource, gain in dealt_resource_gain.items():
            cues = gain_cues
            if gain == "damage_with_absorbed":
                gain_value = dealt + absorbed
                cues = shield_gain_cues
            elif dealt <= 0:
                continue
            elif gain == "damage":
                gain_value = dealt
            elif gain == "damage_x3":
                gain_value = dealt * 3
            else:
                gain_value = int(gain or 0)
            if gain_value > 0 and hasattr(actor.res, resource):
                # A flat amount is one gain, so all of it lands with the first hit.
                grant_resource(
                    actor, resource, gain_value, challenger_mode=resource_challenger_mode,
                    gain_cues=cues if isinstance(gain, str) else cues[:1],
                )

    # Deferred damage-based ``resource_gain`` entries. Flat entries were already
    # granted immediately in resolve_action; only "damage"/"damage_x3" are credited
    # here from the actual dealt total so redirected/absorbed/immuned queued proc
    # damage contributes exactly what actually landed.
    damage_resource_gain = ability.get("resource_gain", {})
    if dealt > 0 and damage_resource_gain and actor.res:
        for resource, gain in damage_resource_gain.items():
            if gain == "damage":
                gain_value = dealt
            elif gain == "damage_x3":
                gain_value = dealt * 3
            else:
                continue
            if gain_value > 0 and hasattr(actor.res, resource):
                grant_resource(actor, resource, gain_value, challenger_mode=resource_challenger_mode,
                               gain_cues=gain_cues)


def _self_effect_cue(actor: PlayerState, effect_id: str) -> str:
    if effect_id in FORM_EFFECT_IDS:
        return status_cue(actor, *FORM_EFFECT_IDS, *FORM_CLEAR_EFFECT_IDS)
    return status_cue(actor, effect_id)


def _extend_running_effect(actor: PlayerState, entry: Mapping[str, Any], log_parts: list[str]) -> None:
    """Handle an ``extend_effect`` entry. Without a running effect it does and says nothing."""
    if extend_effect(actor, entry["effect_id"], entry["turns"]):
        turns = entry["turns"]
        log_parts.append(
            f"Extends {effect_name(entry['effect_id'])} by {turns} turn{'' if turns == 1 else 's'}."
            + status_cue(actor, entry["effect_id"])
        )


def _apply_effect_entries_stage(
    *,
    dispels: list[tuple[PlayerState, Dict[str, Any]]],
    rng: Any,
    actor: PlayerState,
    target: PlayerState | PetState,
    ability: Dict[str, Any],
    log_parts: list[str],
    pre_log_parts: list[str] | None,
    extra_log_parts: list[str] | None,
    pre_applied_cues: dict[str, str] | None,
    skip_primary_target: bool,
    resolve_target_resolution: Callable[..., tuple[PlayerState | PetState, str, bool, str | None, str | None]],
    resolve_target_effect_pre_resolution_protection: Callable[..., str | None],
    is_harmful_target_effect_entry: Callable[[Dict[str, Any]], bool],
    ability_target_mode: Callable[[Dict[str, Any]], str],
) -> None:
    def format_entry_log(message: str | None) -> str | None:
        if not isinstance(message, str):
            return message
        return message.replace("{actor}", participant_ref(actor.sid))

    if pre_log_parts is None:
        pre_log_parts = []
    if extra_log_parts is None:
        extra_log_parts = []
    pre_applied_cues = pre_applied_cues or {}
    target_entries: list[PlayerState | PetState] = []
    if not skip_primary_target:
        target_entries.append(target)
    if ability_target_mode(ability) == "aoe_enemy" and isinstance(target, PlayerState):
        target_entries.extend(target.pets[pet_id] for pet_id in sorted((target.pets or {}).keys()))

    for entry in ability.get("self_effects", []) or []:
        if entry.get("type") == "extend_effect":
            _extend_running_effect(actor, entry, log_parts)
            continue
        if entry.get("type") == "dispel" and entry.get("random"):
            cleared = dispel_random(actor, entry["random"], rng)
            dispels.extend((actor, fx) for fx in cleared if fx.get("dispel_damage"))
            names = ", ".join(str(fx.get("name") or effect_name(fx["id"])) for fx in cleared)
            log_parts.append(entry["log"].replace("{effects}", names) + status_cue(actor, *(fx["id"] for fx in cleared))
                             if cleared else entry["nothing_log"])
            continue
        if entry.get("type") == "dispel":
            cleared = []
            removed = dispel_effects(
                actor, removed=cleared,
                category=entry.get("category"),
                also_dispel_kind=entry.get("also_dispel_kind"),
                school=entry.get("school"),
            )
            if removed > 0:
                school = entry.get("school")
                school_text = f" {school}" if school else ""
                dispels.extend((actor, fx) for fx in cleared if fx.get("dispel_damage"))
                log_parts.append(f"{participant_ref(actor.sid)} dispels {removed}{school_text} effects."
                                 + status_cue(actor, *(fx["id"] for fx in cleared)))
            continue
        if entry.get("type") == "remove_crowd_control":
            ended = remove_crowd_control(actor, reason=entry.get("reason"))
            if ended:
                names = dict.fromkeys(str(fx.get("source_ability_name") or fx.get("name")) for fx in ended)
                log_parts.append(f"{', '.join(names)} removed by {ability['name']}!"
                                 + status_cue(actor, *(fx["id"] for fx in ended)))
            continue
        effect_id = entry.get("id")
        if not effect_id:
            continue
        if effect_id in pre_applied_cues:
            if entry.get("log"):
                formatted_log = format_entry_log(entry.get("log")) + pre_applied_cues[effect_id]
                if entry.get("separate_log"):
                    pre_log_parts.append(formatted_log)
                else:
                    log_parts.append(formatted_log)
            continue
        overrides = dict(entry.get("overrides", {}) or {})
        if entry.get("duration"):
            overrides["duration"] = int(entry.get("duration"))
        if overrides.get("healing_producer") == "player":
            overrides.setdefault("healing_producer_sid", actor.sid)
        if "source_ability_name" not in overrides:
            overrides["source_ability_name"] = ability.get("name") or effect_name(entry["id"])
        if "school" not in overrides and ability.get("school"):
            overrides["school"] = ability.get("school")
        if "subschool" not in overrides and ability.get("subschool"):
            overrides["subschool"] = ability.get("subschool")
        if effect_id in FORM_EFFECT_IDS:
            apply_form(actor, effect_id, overrides=overrides or None)
        else:
            apply_effect_by_id(actor, effect_id, overrides=overrides or None)
        if entry.get("log"):
            formatted_log = format_entry_log(entry.get("log")) + _self_effect_cue(actor, effect_id)
            if entry.get("separate_log"):
                pre_log_parts.append(formatted_log)
            else:
                log_parts.append(formatted_log)
        elif log_parts and effect_template(effect_id).get("category") != "absorb":
            log_parts[-1] += _self_effect_cue(actor, effect_id)

    for entry in ability.get("target_effects", []) or []:
        if entry.get("type") == "remove_effect":
            effect_id = entry.get("effect_id")
            removed_targets: list[PlayerState | PetState] = []
            for entry_target in target_entries:
                if effect_id and has_effect(entry_target, effect_id):
                    if effect_id == "stealth":
                        remove_stealth(entry_target)
                    else:
                        remove_effect(entry_target, effect_id)
                    removed_targets.append(entry_target)
            if removed_targets and entry.get("log"):
                log_parts.append(entry["log"] + "".join(status_cue(t, effect_id) for t in removed_targets))
            removed_log_template = entry.get("removed_log_template")
            if removed_log_template:
                for removed_target in removed_targets:
                    extra_log_parts.append(
                        str(removed_log_template).format(
                            target=_entity_log_label(removed_target),
                            effect=effect_name(effect_id) if effect_id else "Effect",
                            source_ability=ability.get("name") or "Effect",
                        )
                    )
            continue
        overrides = dict(entry.get("overrides", {}) or {})
        if entry.get("duration"):
            overrides["duration"] = int(entry.get("duration"))
        if "source_ability_name" not in overrides:
            overrides["source_ability_name"] = ability.get("name") or effect_name(entry["id"])
        # Record who applied the effect. Metadata-only for most effects, but
        # load-bearing for Mindgames: the flip branch credits converted healing
        # to the debuff's source_sid caster.
        overrides.setdefault("source_sid", actor.sid)
        if "school" not in overrides and ability.get("school"):
            overrides["school"] = ability.get("school")
        if "subschool" not in overrides and ability.get("subschool"):
            overrides["subschool"] = ability.get("subschool")
        effect = build_effect(entry["id"], overrides=overrides or None)
        applied_any = False
        cue = ""
        for entry_target in target_entries:
            allow_redirect = (
                ability_target_mode(ability) != "aoe_enemy"
                and isinstance(entry_target, PlayerState)
                and entry_target is not actor
                and is_harmful_target_effect_entry(entry)
            )
            resolved_target, _, _, _, redirect_log = resolve_target_resolution(
                entry_target,
                target_label=entry_target.sid if isinstance(entry_target, PlayerState) else getattr(entry_target, "name", "Target"),
                source_ability_name=ability.get("name", "the effect"),
                allow_redirect=allow_redirect,
            )
            if redirect_log:
                extra_log_parts.append(redirect_log)
            blocked_log = resolve_target_effect_pre_resolution_protection(
                entry_target=entry_target,
                resolved_target=resolved_target,
                ability=ability,
                entry=entry,
                effect=effect,
            )
            if blocked_log:
                # The damage roll will name a shared immunity once, on the hit.
                shared_immunity = (
                    ability.get("priority_control") and ability_has_direct_damage(ability)
                    and is_immune_all(resolved_target)
                )
                if not shared_immunity and not ignores_crowd_control(resolved_target, effect):
                    log_parts.append(blocked_log)
                continue
            if entry["id"] in FORM_EFFECT_IDS:
                apply_form(resolved_target, entry["id"], overrides=overrides or None)
            else:
                apply_effect_by_id(resolved_target, entry["id"], overrides=overrides or None)
            applied_any = True
            cue += status_cue(resolved_target, entry["id"])
        if applied_any and entry.get("log"):
            log_parts.append(entry["log"] + cue)


def _resolve_effect_application_stage(
    *,
    dispels: list[tuple[PlayerState, Dict[str, Any]]],
    actor_sid: str,
    actor: PlayerState,
    target: PlayerState | PetState,
    ability_id: str,
    ability: Dict[str, Any],
    log_parts: list[str],
    match: MatchState,
    rng: Any,
    set_cooldown: Callable[[PlayerState, str, Dict[str, Any]], None],
    resolve_target_resolution: Callable[..., tuple[PlayerState | PetState, str, bool, str | None, str | None]],
    resolve_target_effect_pre_resolution_protection: Callable[..., str | None],
    is_harmful_target_effect_entry: Callable[[Dict[str, Any]], bool],
    ability_target_mode: Callable[[Dict[str, Any]], str],
    pre_log_parts: list[str] | None = None,
    extra_log_parts: list[str] | None = None,
    pre_applied_cues: dict[str, str] | None = None,
    skip_primary_target: bool = False,
    apply_entries: bool = True,
    apply_defensive_effect_template: bool = False,
    has_damage: bool = False,
    has_target_effects: bool = False,
    include_non_damaging_summon: bool = False,
    allow_summon_with_target_effects: bool = False,
    set_cooldown_on_summon: bool = True,
    return_on_summon_error: bool = True,
    summon_pet_from_template: Callable[[PlayerState, str], tuple[PetState | None, bool, str | None, str]] | None = None,
    record_pet_action: Callable[[PetState], None] = lambda pet: None,
) -> Dict[str, Any] | None:
    if apply_defensive_effect_template and ability.get("effect"):
        effect = dict(ability["effect"])
        effect["duration"] = int(effect.get("duration", 1))
        apply_effect_by_id(
            actor,
            "item_passive_template",
            overrides={"type": effect.get("type", "status"), **effect},
        )
        log_parts.append("Defensive stance raised.")
    else:
        has_self_effects = bool(ability.get("self_effects"))
        if apply_entries and (has_self_effects or has_target_effects):
            _apply_effect_entries_stage(
                dispels=dispels,
                rng=rng,
                actor=actor,
                target=target,
                ability=ability,
                log_parts=log_parts,
                pre_log_parts=pre_log_parts,
                extra_log_parts=extra_log_parts,
                pre_applied_cues=pre_applied_cues,
                skip_primary_target=skip_primary_target,
                resolve_target_resolution=resolve_target_resolution,
                resolve_target_effect_pre_resolution_protection=resolve_target_effect_pre_resolution_protection,
                is_harmful_target_effect_entry=is_harmful_target_effect_entry,
                ability_target_mode=ability_target_mode,
            )

    form = ability.get("transform_pet")
    if form:
        pet = living_pet_of_template(actor, form["from"])
        if pet:
            pet.original_template_id = pet.original_template_id or pet.template_id
            pet.form_turns = form["duration"]
            pet.form_end_log = form["end_log"].replace("{actor}", participant_ref(actor_sid))
            log_parts.append(form["log"] + change_pet_template(pet, form["to"]))
            record_pet_action(pet)

    summon_pet_id = ability.get("summon_pet_id")
    allow_summon = (
        include_non_damaging_summon
        and summon_pet_id
        and (
            allow_summon_with_target_effects
            or (not has_damage and not has_target_effects)
        )
    )
    if allow_summon and summon_pet_from_template is not None:
        summoned_pet, refreshed, summon_error, pet_cue = summon_pet_from_template(actor, summon_pet_id)
        template = PETS.get(summon_pet_id, {})
        if summon_error:
            if return_on_summon_error:
                return {"damage": 0, "healing": 0, "log": summon_error, "ability_id": ability_id}
            log_parts.append(summon_error)
            return None
        max_count = int(template.get("max_count", 1) or 1)
        current = len([p for p in actor.pets.values() if p.template_id == summon_pet_id])
        summon_log = ability.get("summon_log")
        force_call_wording = summon_pet_id in {"barrens_boar", "frostsaber", "emerald_serpent"} and bool(summon_log)
        if refreshed:
            if force_call_wording:
                log_parts.append(str(summon_log))
            else:
                log_parts.append(f"refreshes {template.get('name', summon_pet_id.title())}.")
        elif max_count > 1:
            log_parts.append(f"summons a {template.get('name', summon_pet_id.title())} ({current}/{max_count}).")
        elif summoned_pet is not None:
            if summon_log:
                log_parts.append(str(summon_log))
            else:
                remembered = actor.hunter_pet_memory.get(summon_pet_id)
                if remembered is not None:
                    log_parts.append(f"summons {template.get('name', summon_pet_id.title())} with {summoned_pet.hp}/{summoned_pet.hp_max} HP.")
                else:
                    log_parts.append(f"summons {template.get('name', summon_pet_id.title())}.")
        log_parts[-1] += pet_cue
        if extra_log_parts is None:
            extra_log_parts = []
        if summoned_pet is not None:
            record_pet_action(summoned_pet)
            if not refreshed:
                # A pet cannot act before the log has called it, so its first special goes below this cast.
                trigger_pre_action_special(
                    actor, summoned_pet, actor_sid, match, rng, consume_action=True, deferred_logs=extra_log_parts,
                )
        remove_effect(actor, summon_pet_id)
        if set_cooldown_on_summon:
            set_cooldown(actor, ability_id, ability)
            return {"damage": 0, "healing": 0, "log": " ".join(log_parts), "ability_id": ability_id,
                    "extra_logs": extra_log_parts}

    return None

def cooldown_slots(ps: PlayerState, ability_id: str) -> list:
    stored = ps.cooldowns.get(ability_id, [])
    if isinstance(stored, int):
        return [stored] if stored > 0 else []
    return list(stored or [])


def ability_charges(ability: Dict[str, Any]) -> int:
    return max(1, int(ability.get("charges", 1) or 1))


def is_on_cooldown(ps: PlayerState, ability_id: str, ability: Dict[str, Any]) -> bool:
    charges = ability_charges(ability)
    return len(cooldown_slots(ps, ability_id)) >= charges


def cooldown_remaining(ps: PlayerState, ability_id: str, ability: Dict[str, Any]) -> int:
    charges = ability_charges(ability)
    slots = cooldown_slots(ps, ability_id)
    if len(slots) < charges:
        return 0
    return min(slots) if slots else 0


def validated_class_id(class_id: object) -> str:
    normalized = normalize_class_id(class_id)
    if not normalized:
        attempted = str(class_id).strip() if class_id is not None else ""
        if attempted:
            raise ValueError(f"unknown class_id '{attempted}'")
        raise ValueError("missing class_id")
    return normalized


def validated_class_data(class_id: object) -> tuple[str, Dict[str, Any]]:
    normalized = validated_class_id(class_id)
    return normalized, CLASSES[normalized]


def canonicalize_equipment(
    items_payload: object,
    *,
    class_id: object = None,
    base_items: object = None,
    allow_omitted_slot: bool = False,
) -> Dict[str, Optional[str]]:
    """Validate equipment ownership and return the fixed authoritative shape.

    ``base_items`` supports the socket protocol's incremental updates. Only that
    boundary may set ``allow_omitted_slot`` for the frontend's empty-key form;
    direct/internal builds must always supply canonical slot keys.
    """
    if base_items is None:
        canonical_items: Dict[str, Optional[str]] = {
            slot: None for slot in EQUIPMENT_SLOT_ORDER
        }
    else:
        canonical_items = canonicalize_equipment(base_items)

    if not isinstance(items_payload, Mapping):
        raise ValueError("Equipment selections must be an object.")

    normalized_entries: list[tuple[str, Optional[str]]] = []
    submitted_item_ids: set[str] = set()
    submitted_slots: set[str] = set()
    is_incremental_update = base_items is not None

    for raw_slot, raw_item_id in items_payload.items():
        if not isinstance(raw_slot, str):
            raise ValueError("Unknown equipment slot.")

        submitted_slot = normalize_command_input(raw_slot)
        if raw_item_id is None:
            if is_incremental_update or allow_omitted_slot:
                raise ValueError("Item IDs must be text.")
            if submitted_slot not in EQUIPMENT_SLOT_ORDER:
                raise ValueError("Unknown equipment slot.")
            if submitted_slot in submitted_slots:
                raise ValueError("Equipment slot cannot be submitted more than once.")
            submitted_slots.add(submitted_slot)
            normalized_entries.append((submitted_slot, None))
            continue

        if not isinstance(raw_item_id, str):
            raise ValueError("Item IDs must be text.")
        item_id = normalize_command_input(raw_item_id)
        if not item_id or item_id not in ITEMS:
            raise ValueError("Unknown item.")

        # Detect multiplicity before slot checks so a repeated ID cannot become
        # acceptable merely because one submitted copy is also off-slot.
        if item_id in submitted_item_ids:
            raise ValueError("The same item cannot be equipped more than once.")
        submitted_item_ids.add(item_id)

        item = ITEMS[item_id]
        canonical_slot = normalize_command_input(item.get("slot"))
        if canonical_slot not in EQUIPMENT_SLOT_ORDER:
            raise ValueError("Item has an invalid equipment slot.")

        if not submitted_slot and allow_omitted_slot:
            submitted_slot = canonical_slot
        elif submitted_slot not in EQUIPMENT_SLOT_ORDER:
            raise ValueError("Unknown equipment slot.")

        if submitted_slot != canonical_slot:
            raise ValueError(
                f"{item['name']} cannot be equipped in the {submitted_slot} slot."
            )
        if submitted_slot in submitted_slots:
            raise ValueError("Equipment slot cannot be submitted more than once.")
        submitted_slots.add(submitted_slot)
        normalized_entries.append((submitted_slot, item_id))

    for slot, item_id in normalized_entries:
        canonical_items[slot] = item_id

    equipped_item_ids = [
        item_id for item_id in canonical_items.values() if item_id is not None
    ]
    if len(equipped_item_ids) != len(set(equipped_item_ids)):
        raise ValueError("The same item cannot be equipped more than once.")

    normalized_class_id = None
    if class_id is not None:
        normalized_class_id = normalize_class_id(class_id)
        if not normalized_class_id:
            raise ValueError("Unknown class.")

    if normalized_class_id:
        class_name = class_display_name(
            normalized_class_id,
            default=normalized_class_id,
        )
        for item_id in equipped_item_ids:
            item = ITEMS[item_id]
            allowed_classes = item.get("classes")
            if allowed_classes and normalized_class_id not in allowed_classes:
                raise ValueError(
                    f"{item['name']} cannot be equipped by {class_name}."
                )

    return canonical_items


def apply_prep_build(match: MatchState) -> None:
    """
    Called once when both players have selected class + items.
    Creates PlayerState.res/stats from content + item modifiers.
    """
    prepared_builds: Dict[str, tuple[PlayerBuild, Dict[str, Any]]] = {}
    for sid in match.players:
        pick = match.picks.get(sid)
        if isinstance(pick, PlayerBuild):
            raw_class_id = pick.class_id
            raw_items = pick.items
        elif isinstance(pick, Mapping):
            raw_class_id = pick.get("class_id")
            raw_items = pick.get("items", {})
        else:
            raise ValueError("Invalid prep build.")

        normalized_class_id, class_data = validated_class_data(raw_class_id)
        build = PlayerBuild(
            class_id=normalized_class_id,
            items=canonicalize_equipment(
                raw_items,
                class_id=normalized_class_id,
            ),
        )
        prepared_builds[sid] = (build, class_data)

    match.combat_totals = {sid: new_combat_totals() for sid in match.players}
    match.state = {}
    for sid in match.players:
        build, class_data = prepared_builds[sid]
        stats = dict(class_data["base_stats"])
        stats.setdefault("int", 0)
        
        # Initialize damage reduction stats
        stats["physical_reduction"] = 0
        stats["magic_resist"] = 0

        res_data = class_data["resources"]
        hp_max = res_data.get("hp", DEFAULTS["hp"])
        mp_max = res_data.get("mp", DEFAULTS["mp"])
        energy_max = res_data.get("energy", DEFAULTS["energy"])
        rage_max = res_data.get("rage_max", DEFAULTS["rage_max"])

        # Store equipped items for passive effects
        equipped_items = []
        
        for slot in EQUIPMENT_SLOT_ORDER:
            item_id = build.items[slot]
            if not item_id:
                continue
            item = ITEMS[item_id]
            
            equipped_items.append((item_id, item))
            
            for stat, delta in item.get("mods", {}).items():
                if stat in ("hp", "hp_max"):
                    hp_max += delta
                elif stat in ("mp", "mp_max"):
                    mp_max += delta
                elif stat in ("energy", "energy_max"):
                    energy_max += delta
                elif stat in ("rage", "rage_max"):
                    rage_max += delta
                else:
                    stats[stat] = stats.get(stat, 0) + delta

        stats["crit"] = clamp(stats.get("crit", 0), CAPS["crit_min"], CAPS["crit_max"])
        stats["acc"] = clamp(stats.get("acc", 0), CAPS["acc_min"], CAPS["acc_max"])

        res = Resources(
            hp=hp_max,
            hp_max=hp_max,
            mp=mp_max,
            mp_max=mp_max,
            energy=energy_max,
            energy_max=energy_max,
            rage=res_data.get("rage", DEFAULTS["rage"]),
            rage_max=rage_max,
            runic_power=res_data.get("runic_power", DEFAULTS["runic_power"]),
            runic_power_max=res_data.get("runic_power_max", DEFAULTS["runic_power_max"]),
            absorbs={},
        )
        
        ps = PlayerState(sid=sid, entity_type="humanoid", build=build, res=res, stats=stats, pets={})

        if build.class_id == "rogue":
            apply_effect_by_id(ps, "stealth")
        
        # Store item references for passive effects
        for item_id, item in equipped_items:
            passives = item.get("passive")
            if not passives:
                continue
            if isinstance(passives, list):
                passive_list = passives
            else:
                passive_list = [passives]
            for passive in passive_list:
                apply_effect_by_id(
                    ps,
                    "item_passive_template",
                    overrides={
                        "type": "item_passive",
                        "name": item["name"],
                        "source_item": item["name"],
                        "source_item_id": item_id,
                        "passive": passive,
                        "school": "magical",
                        "dispellable": False,
                        "duration": 999,
                    },
                )
        
        match.state[sid] = ps
    prepare_equipment_turn(match)

class IneligibleAction(ValueError):
    """A private selection error that leaves the turn open for retry."""


def submit_action(match: MatchState, sid: str, action: Dict[str, Any]) -> bool:
    if sid in match.submitted:
        return False
    canonical = normalize_player_action(action)
    actor = match.state[sid]
    canonical["ability_id"] = button_for_command(actor, canonical["ability_id"])
    p1, p2 = match.players
    target = match.state[p2 if sid == p1 else p1]
    error = action_submission_error(actor, target, canonical["ability_id"])
    if error:
        raise IneligibleAction(error)
    match.submitted[sid] = canonical
    return True


def button_for_command(actor: PlayerState, ability_id: str) -> str:
    """Let a player type the command or name of the ability they stole. Their own ability comes first."""
    weapon = (actor.build.items or {}).get("weapon")

    def words(text: str) -> list[str]:
        return re.findall(r"[a-z0-9]+", text.lower())

    for effect in actor.effects:
        stolen_id = effect.get("stolen_ability")
        if not stolen_id or (ability_id != stolen_id and words(ability_id) != words(effect["stolen_name"])):
            continue
        own = ABILITIES[stolen_id]
        if actor.build.class_id in (own.get("classes") or ()) or (weapon and own.get("requires_weapon") == weapon):
            return stolen_id
        return effect["stolen_with"]
    return ability_id


def action_submission_error(actor: PlayerState, target: PlayerState, ability_id: str) -> str | None:
    """Read-only admission checks shared by submission and the viewer's action bar."""
    error = ability_selection_error(actor, target, ability_id, private=True)
    if error:
        return error

    # These restrictions are checked later during combat. Keep that ordering
    # and leave crowd control, targeting and hit outcomes to resolution alone.
    _, ability = castable_ability(actor, ability_id)
    if "passive" in ability["tags"]:
        return f"{ability['name']} is always active and cannot be cast."
    if attack_disabled(actor, ability):
        return f"You cannot attack while {flag_source_name(actor, 'disable_attacks')} is active."
    summon_id = ability.get("summon_pet_id")
    return fallen_pet_error(actor, summon_id) if summon_id else None


def ready_to_resolve(match: MatchState) -> bool:
    return all(sid in match.submitted for sid in match.players)

def resolution_key(match: MatchState) -> str:
    sids = match.players
    return json.dumps(
        {
            "turn": match.turn,
            "actions": {
                sid: match.submitted.get(sid, {})
                for sid in sids
            },
        },
        sort_keys=True,
    )


@dataclass
class TurnResolutionContext:
    """Turn-scoped resolver state shared across internal resolution helpers."""
    match: MatchState
    rng: Any
    sids: tuple[str, str]
    submitted_actions: dict[str, dict[str, Any]]
    stunned_at_start: dict[str, bool]
    stealth_start_at_turn_begin: dict[str, bool]
    stealth_targeting: dict[str, bool]
    challenger_mode_by_sid: dict[str, str | None]
    # Player 1's action resolves first. Checks read these turn-start HP shares
    # so a heal or HP cost earlier in the turn affects both seats alike.
    hp_pct_by_sid: dict[str, float]
    immediate_contexts: dict[str, dict[str, Any]] = field(default_factory=dict)
    start_of_turn_cant_act: dict[str, bool] = field(default_factory=dict)
    opening_pet_logs: list[str] = field(default_factory=list)
    # Who lost the effect (not who dispelled it) and the removed instance.
    dispels: list[tuple[PlayerState, Dict[str, Any]]] = field(default_factory=list)
    deferred_pet_pre_action_logs: list[str] = field(default_factory=list)
    # What the log order needs to know, by the caster's SID: the own pets that a
    # cast really called, changed, healed or used up, whether that moved a guard,
    # and everyone the caster's hits and effects landed on.
    pet_actions: dict[str, list[PetState]] = field(default_factory=dict)
    moved_guards: set[str] = field(default_factory=set)
    landings: dict[str, list[PlayerState | PetState]] = field(default_factory=dict)
    committed_action_sids: set[str] = field(default_factory=set)
    committed_action_protected_effect_ids: dict[str, set[str]] = field(default_factory=dict)


@dataclass
class SpecialAbilityHandlerContext:
    actor_sid: str
    target_sid: str
    actor: PlayerState
    target: PlayerState | PetState
    ability_id: str
    ability: Dict[str, Any]
    log_parts: list[str]
    pre_log_parts: list[str]
    extra_log_parts: list[Any]
    turn_ctx: TurnResolutionContext
    rng: Any
    set_cooldown: Callable[[PlayerState, str, Dict[str, Any]], None]
    reset_cooldown: Callable[[PlayerState, str], None]
    resolve_player_produced_healing: Callable[..., PlayerHealingApplicationResult]
    clarity_of_mind_consumed: bool = False
    hostile_miss_log: str | None = None



def _apply_cooldown_resets_on_cast(
    actor: PlayerState,
    ability: Dict[str, Any],
    log_parts: list[str],
    reset_cooldown: Callable[[PlayerState, str], None],
) -> None:
    for reset_ability_id in ability.get("cooldown_resets_on_cast", []) or []:
        reset_id = str(reset_ability_id or "")
        if not reset_id:
            continue
        reset_cooldown(actor, reset_id)
        reset_ability = ABILITIES.get(reset_id, {})
        reset_name = str(reset_ability.get("name") or effect_name(reset_id))
        log_parts.append(f"{reset_name}'s cooldown has been reset!")


def _handle_kill_command_special(ctx: SpecialAbilityHandlerContext) -> Dict[str, Any]:
    pet = _active_live_pet(ctx.actor)
    if pet is None:
        ctx.log_parts.append("No active pet.")
        return {"damage": 0, "healing": 0, "log": " ".join(ctx.log_parts), "ability_id": ctx.ability_id}

    heal_data = ctx.ability.get("pet_heal") or {}
    heal_scaling = heal_data.get("scaling") or {}
    heal_dice = heal_data.get("dice") or {}
    heal_roll = roll(str(heal_dice.get("type") or "d0"), ctx.rng) if heal_dice.get("type") else 0
    heal_value = 0
    if "atk" in heal_scaling:
        heal_value = base_damage(
            modify_stat(ctx.actor, "atk", ctx.actor.stats.get("atk", 0)),
            float(heal_scaling["atk"]),
            heal_roll,
        )
    elif "int" in heal_scaling:
        heal_value = base_damage(
            modify_stat(ctx.actor, "int", ctx.actor.stats.get("int", 0)),
            float(heal_scaling["int"]),
            heal_roll,
        )
    heal_value = max(0, int(heal_value))
    heal_value, critical = roll_critical_heal(ctx.actor, heal_value, ctx.ability, ctx.rng)
    healing_result = ctx.resolve_player_produced_healing(
        ctx.actor,
        pet,
        heal_value,
        source_name="Kill Command",
        source_id=ctx.ability_id,
        critical=critical,
    )
    healed = int(healing_result.get("healing_gained", 0) or 0)
    ctx.log_parts.append(f"Roll d4 = {heal_roll}.")
    if critical:
        ctx.log_parts.append("Critical heal!")
    if healing_result.get("twisted_by_mindgames"):
        ctx.log_parts.append(str(healing_result.get("log") or ""))
        if healing_result.get("pet_defeated"):
            ctx.extra_log_parts.append(f"{_entity_log_label(pet)} dies.{healing_result.get('pet_gone_cue', '')}")
    else:
        ctx.log_parts.append(f"Heals {pet.name} for {healed} HP{healing_result.get('resource_cue', '')}.")
    ctx.set_cooldown(ctx.actor, ctx.ability_id, ctx.ability)
    # Kill Command healing is champion-produced (the ability heals the pet), so
    # it stays regular player healing/overhealing, not pet_healing.
    return {
        "damage": 0,
        "healing": healed,
        "overhealing": int(healing_result.get("overhealing", 0) or 0),
        "log": " ".join(ctx.log_parts),
        "extra_logs": ctx.extra_log_parts,
        "ability_id": ctx.ability_id,
    }

def _handle_healthstone_special(ctx: SpecialAbilityHandlerContext) -> Dict[str, Any]:
    heal_value = percent_of_max_hp(ctx.actor, ctx.ability["heal_hp_pct"])
    healing_result = ctx.resolve_player_produced_healing(
        ctx.actor,
        ctx.actor,
        heal_value,
        source_name="Healthstone",
        source_id=ctx.ability_id,
    )
    healed = int(healing_result.get("healing_gained", 0) or 0)
    if healing_result.get("twisted_by_mindgames"):
        ctx.log_parts.append(str(healing_result.get("log") or ""))
    else:
        ctx.log_parts.append(f"Healthstone restores {healed} HP{healing_result.get('resource_cue', '')}.")
    ctx.set_cooldown(ctx.actor, ctx.ability_id, ctx.ability)
    return {
        "damage": 0,
        "healing": healed,
        "overhealing": int(healing_result.get("overhealing", 0) or 0),
        "log": " ".join(ctx.log_parts),
        "ability_id": ctx.ability_id,
    }


def _handle_innervate_special(ctx: SpecialAbilityHandlerContext) -> Dict[str, Any]:
    restored = ctx.actor.res.mp_max - ctx.actor.res.mp
    ctx.actor.res.mp = ctx.actor.res.mp_max
    ctx.log_parts.append("restores their mana to full." + resource_cue(ctx.actor, mp=restored))
    ctx.set_cooldown(ctx.actor, ctx.ability_id, ctx.ability)
    return {"damage": 0, "healing": 0, "log": " ".join(ctx.log_parts)}


def _handle_holy_light_special(ctx: SpecialAbilityHandlerContext) -> Dict[str, Any]:
    intellect = modify_stat(ctx.actor, "int", ctx.actor.stats.get("int", 0))
    heal_value = int(intellect * 2.0) + int(roll("d4", ctx.rng))
    heal_value, critical = roll_critical_heal(ctx.actor, heal_value, ctx.ability, ctx.rng)
    healing_result = ctx.resolve_player_produced_healing(
        ctx.actor,
        ctx.actor,
        heal_value,
        source_name="Holy Light",
        source_id=ctx.ability_id,
        critical=critical,
    )
    healed = int(healing_result.get("healing_gained", 0) or 0)
    if critical:
        ctx.log_parts.append("Critical heal!")
    if healing_result.get("twisted_by_mindgames"):
        ctx.log_parts.append(str(healing_result.get("log") or ""))
    else:
        ctx.log_parts.append(f"Holy Light restores {healed} HP{healing_result.get('resource_cue', '')}.")
    ctx.set_cooldown(ctx.actor, ctx.ability_id, ctx.ability)
    return {
        "damage": 0,
        "healing": healed,
        "overhealing": int(healing_result.get("overhealing", 0) or 0),
        "log": " ".join(ctx.log_parts),
        "ability_id": ctx.ability_id,
    }


def _handle_flash_heal_special(ctx: SpecialAbilityHandlerContext) -> Dict[str, Any]:
    clarity_consumed = ctx.clarity_of_mind_consumed
    intellect = modify_stat(ctx.actor, "int", ctx.actor.stats.get("int", 0))
    heal_value = int(intellect * 0.9) + int(roll("d8", ctx.rng))
    heal_value, critical = roll_critical_heal(ctx.actor, heal_value, ctx.ability, ctx.rng)
    heal_value = _apply_clarity_of_mind_bonus(heal_value, clarity_consumed)
    healing_result = ctx.resolve_player_produced_healing(
        ctx.actor,
        ctx.actor,
        heal_value,
        source_name="Flash Heal",
        source_id=ctx.ability_id,
        critical=critical,
    )
    healed = int(healing_result.get("healing_gained", 0) or 0)
    if critical:
        ctx.log_parts.append("Critical heal!")
    if healing_result.get("twisted_by_mindgames"):
        ctx.log_parts.append(str(healing_result.get("log") or ""))
    else:
        ctx.log_parts.append(f"Flash Heal restores {healed} HP{healing_result.get('resource_cue', '')}.")
    ctx.set_cooldown(ctx.actor, ctx.ability_id, ctx.ability)
    return {
        "damage": 0,
        "healing": healed,
        "overhealing": int(healing_result.get("overhealing", 0) or 0),
        "log": " ".join(ctx.log_parts),
        "ability_id": ctx.ability_id,
    }


def _handle_lay_on_hands_special(ctx: SpecialAbilityHandlerContext) -> Dict[str, Any]:
    missing_hp = max(0, ctx.actor.res.hp_max - ctx.actor.res.hp)
    healing_result = ctx.resolve_player_produced_healing(
        ctx.actor,
        ctx.actor,
        missing_hp,
        source_name="Lay on Hands",
        source_id=ctx.ability_id,
    )
    healed = int(healing_result.get("healing_gained", 0) or 0)
    if healing_result.get("twisted_by_mindgames"):
        ctx.log_parts.append(str(healing_result.get("log") or ""))
    else:
        ctx.log_parts.append(f"Lay on Hands restores {healed} HP{healing_result.get('resource_cue', '')}, restoring health to full.")
    _apply_cooldown_resets_on_cast(ctx.actor, ctx.ability, ctx.log_parts, ctx.reset_cooldown)
    ctx.set_cooldown(ctx.actor, ctx.ability_id, ctx.ability)
    # missing_hp always fits below hp_max (even from negative HP), so Lay on
    # Hands can never overheal.
    return {"damage": 0, "healing": healed, "log": " ".join(ctx.log_parts), "ability_id": ctx.ability_id}


def _handle_mass_dispel_special(ctx: SpecialAbilityHandlerContext) -> Dict[str, Any]:
    removed_names = []

    def dispel_name(effect: Dict[str, Any]) -> str:
        effect_id = effect.get("id")
        template_name = effect_template(effect_id).get("name") if effect_id else None
        return str(effect.get("name") or template_name or "Effect")

    def qualifies(effect, *, harmful):
        if not is_dispellable_by(effect, dispel_type="mass_dispel", kind="magical"):
            return False
        category = effect.get("category") or effect_template(effect["id"]).get("category") or ""
        return (str(category).lower() in {"dot", "debuff"}) == harmful

    actor_to_remove = dispel_matching(ctx.actor, partial(qualifies, harmful=True))
    # Only the hostile half can miss. The self-cleanse cannot change that decision.
    enemy_to_remove = [] if ctx.hostile_miss_log else dispel_matching(ctx.target, partial(qualifies, harmful=False))
    for bearer, removed in ((ctx.actor, actor_to_remove), (ctx.target, enemy_to_remove)):
        for effect in removed:
            removed_names.append(dispel_name(effect))
            if effect.get("dispel_damage"):
                ctx.turn_ctx.dispels.append((bearer, effect))

    if removed_names:
        ctx.log_parts.append(
            f"{', '.join(removed_names)} removed by Mass Dispel!"
            + status_cue(ctx.actor, *(fx["id"] for fx in actor_to_remove))
            + status_cue(ctx.target, *(fx["id"] for fx in enemy_to_remove))
        )
    if ctx.hostile_miss_log:
        ctx.log_parts.append(ctx.hostile_miss_log)
    ctx.log_parts.append(f"Dispels {len(actor_to_remove)} effects on self and {len(enemy_to_remove)} effects on enemy")
    ctx.set_cooldown(ctx.actor, ctx.ability_id, ctx.ability)
    return {"damage": 0, "healing": 0, "log": " ".join(ctx.log_parts), "ability_id": ctx.ability_id}


def _handle_frenzied_regeneration_special(ctx: SpecialAbilityHandlerContext) -> Dict[str, Any]:
    spent_rage = variable_cost(ctx.actor, ctx.ability)
    # A stolen cast is free and heals as if it spent what the Druid did.
    if "amount_spent" not in ctx.ability:
        if spent_rage <= 0:
            return {"damage": 0, "healing": 0, "log": resource_failure_log(ctx.actor_sid, ctx.ability["name"], "rage")}
        ctx.actor.res.rage -= spent_rage
        # This handler spends its variable cost outside consume_costs().
        ctx.log_parts[0] += resource_cue(ctx.actor, rage=-spent_rage)
    apply_effect_by_id(
        ctx.actor,
        "frenzied_regeneration",
        overrides={
            "duration": 4,
            # One percent of max HP for each Rage.
            "regen": {"hp_pct": spent_rage, "hp_pct_turns": 4},
            "healing_producer": "player",
            "healing_producer_sid": ctx.actor.sid,
            "healing_source_name": "Frenzied Regeneration",
        },
    )
    ctx.log_parts.append("channels Frenzied Regeneration." + status_cue(ctx.actor, "frenzied_regeneration"))
    ctx.set_cooldown(ctx.actor, ctx.ability_id, ctx.ability)
    return {"damage": 0, "healing": 0, "log": " ".join(ctx.log_parts)}


def _handle_wild_growth_special(ctx: SpecialAbilityHandlerContext) -> Dict[str, Any]:
    intellect = modify_stat(ctx.actor, "int", ctx.actor.stats.get("int", 0))
    attack = modify_stat(ctx.actor, "atk", ctx.actor.stats.get("atk", 0))
    roll_power = roll("d8", ctx.rng)
    heal_value = int((intellect + attack) * 1.6) + int(roll_power)
    healing_done = 0
    overhealing = 0
    if can_receive_healing(ctx.actor):
        heal_value, critical = roll_critical_heal(ctx.actor, heal_value, ctx.ability, ctx.rng)
        healing_result = ctx.resolve_player_produced_healing(
            ctx.actor,
            ctx.actor,
            heal_value,
            source_name="Wild Growth",
            source_id=ctx.ability_id,
            critical=critical,
        )
        if critical:
            ctx.log_parts.append("Critical heal!")
        healing_done = int(healing_result.get("healing_gained", 0) or 0)
        overhealing = int(healing_result.get("overhealing", 0) or 0)
        if healing_result.get("twisted_by_mindgames"):
            ctx.log_parts.append(str(healing_result.get("log") or ""))
        else:
            ctx.log_parts.append(f"Wild Growth heals {healing_done} HP{healing_result.get('resource_cue', '')}.")
    else:
        # Cyclone suppresses the healing event entirely, so there is no
        # conversion and no overhealing.
        ctx.log_parts.append("Wild Growth heals 0 HP.")
    ctx.set_cooldown(ctx.actor, ctx.ability_id, ctx.ability)
    return {"damage": 0, "healing": healing_done, "overhealing": overhealing, "log": " ".join(ctx.log_parts)}


def _handle_regrowth_special(ctx: SpecialAbilityHandlerContext) -> Dict[str, Any]:
    intellect = modify_stat(ctx.actor, "int", ctx.actor.stats.get("int", 0))
    attack = modify_stat(ctx.actor, "atk", ctx.actor.stats.get("atk", 0))
    roll_power = roll("d4", ctx.rng)
    total_heal = int((intellect + attack) * 1.5) + int(roll_power)
    per_tick = total_heal // 5
    apply_effect_by_id(
        ctx.actor,
        "regrowth",
        overrides={
            "duration": 5,
            "regen": {"hp": per_tick},
            "healing_producer": "player",
            "healing_producer_sid": ctx.actor.sid,
            "healing_source_name": "Regrowth",
        },
    )
    ctx.log_parts.append("Healing over time for 5 turns." + status_cue(ctx.actor, "regrowth"))
    ctx.set_cooldown(ctx.actor, ctx.ability_id, ctx.ability)
    return {"damage": 0, "healing": 0, "log": " ".join(ctx.log_parts)}


def _handle_healing_stream_special(ctx: SpecialAbilityHandlerContext) -> Dict[str, Any]:
    intellect = modify_stat(ctx.actor, "int", ctx.actor.stats.get("int", 0))
    per_tick = max(0, int(intellect * 0.2) + int(roll("d2", ctx.rng)))
    apply_effect_by_id(
        ctx.actor,
        "healing_stream",
        overrides={
            "duration": 6,
            "regen": {"hp": per_tick},
            "healing_producer": "player",
            "healing_producer_sid": ctx.actor.sid,
            "healing_source_name": "Healing Stream",
        },
    )
    ctx.log_parts.append("Healing Stream flows for 6 turns." + status_cue(ctx.actor, "healing_stream"))
    ctx.set_cooldown(ctx.actor, ctx.ability_id, ctx.ability)
    return {"damage": 0, "healing": 0, "log": " ".join(ctx.log_parts), "ability_id": ctx.ability_id}


def _handle_heal_over_time(ctx: SpecialAbilityHandlerContext) -> Dict[str, Any]:
    """Start the heal over time in ``ability["hot"]``. Every tick heals the amount rolled here."""
    hot = ctx.ability["hot"]
    apply_effect_by_id(
        ctx.actor,
        hot["id"],
        overrides={
            "duration": hot["duration"],
            "regen": {"hp": dot_tick_damage(ctx.actor, hot, ctx.rng, 1.0)},
            "healing_producer": "player",
            "healing_producer_sid": ctx.actor.sid,
            "healing_source_name": ctx.ability["name"],
        },
    )
    ctx.log_parts.append(hot["log"] + status_cue(ctx.actor, hot["id"]))
    ctx.set_cooldown(ctx.actor, ctx.ability_id, ctx.ability)
    return {"damage": 0, "healing": 0, "log": " ".join(ctx.log_parts), "ability_id": ctx.ability_id}


SPECIAL_ABILITY_HANDLERS: dict[str, Callable[[SpecialAbilityHandlerContext], Dict[str, Any]]] = {
    "kill_command": _handle_kill_command_special,
    "healthstone": _handle_healthstone_special,
    "innervate": _handle_innervate_special,
    "holy_light": _handle_holy_light_special,
    "flash_heal": _handle_flash_heal_special,
    "lay_on_hands": _handle_lay_on_hands_special,
    "mass_dispel": _handle_mass_dispel_special,
    "frenzied_regeneration": _handle_frenzied_regeneration_special,
    "wild_growth": _handle_wild_growth_special,
    "regrowth": _handle_regrowth_special,
    "healing_stream": _handle_healing_stream_special,
}


def resolve_special_ability_handler_stage(ctx: SpecialAbilityHandlerContext) -> Dict[str, Any] | None:
    handler = SPECIAL_ABILITY_HANDLERS.get(ctx.ability_id)
    if handler is None and ctx.ability.get("hot"):
        handler = _handle_heal_over_time
    if handler is None:
        return None
    return handler(ctx)


@dataclass(frozen=True)
class HitResolutionResult:
    missed: bool
    miss_log: str | None = None
    skip_aoe_champion: bool = False
    aoe_immune_log: str | None = None


def resolve_hit_resolution_stage(
    *,
    has_aoe_untargetable: bool,
    aoe_untargetable_log: str | None,
    is_aoe: bool,
    single_target_miss_active: bool,
    single_target_miss_log: str,
    has_evade_all: bool,
    evasion_forces_miss: bool,
    untargetable_miss_log: str,
) -> HitResolutionResult:
    if has_aoe_untargetable:
        if is_aoe:
            return HitResolutionResult(
                missed=False,
                miss_log=None,
                skip_aoe_champion=True,
                aoe_immune_log=aoe_untargetable_log,
            )
        return HitResolutionResult(
            missed=True,
            miss_log=aoe_untargetable_log or untargetable_miss_log,
        )
    if not is_aoe and single_target_miss_active:
        return HitResolutionResult(missed=True, miss_log=single_target_miss_log)
    if has_evade_all and evasion_forces_miss:
        return HitResolutionResult(missed=True, miss_log="Evaded!")
    return HitResolutionResult(missed=False)


@dataclass(frozen=True)
class AccuracyResolutionResult:
    landed: bool
    miss_log: str | None = None


@dataclass(frozen=True)
class NextOffenseEmpowermentSnapshot:
    """Immutable action snapshot for one active generic next-offense effect."""

    effect_id: str
    damage_multiplier: float
    log: str


def snapshot_next_offense_empowerments(
    actor: PlayerState,
) -> tuple[NextOffenseEmpowermentSnapshot, ...]:
    """Validate and snapshot every active generic next-offense effect."""

    snapshots: list[NextOffenseEmpowermentSnapshot] = []
    for effect in actor.effects:
        if not (effect.get("flags") or {}).get("empower_next_offense"):
            continue

        effect_id = effect.get("id")
        if not isinstance(effect_id, str) or not effect_id.strip():
            raise ValueError(
                "empower_next_offense effect id must be a non-empty string"
            )

        damage_multiplier = effect.get("damage_mult")
        if (
            isinstance(damage_multiplier, bool)
            or not isinstance(damage_multiplier, (int, float))
            or damage_multiplier <= 0
        ):
            raise ValueError(
                "empower_next_offense damage_mult must be numeric and greater than zero"
            )

        snapshots.append(
            NextOffenseEmpowermentSnapshot(
                effect_id=effect_id.strip(),
                damage_multiplier=float(damage_multiplier),
                log=str(effect.get("empower_log") or "Empowered strike!"),
            )
        )

    return tuple(sorted(snapshots, key=lambda snapshot: snapshot.effect_id))


def combined_next_offense_multiplier(
    snapshots: tuple[NextOffenseEmpowermentSnapshot, ...],
) -> float:
    """Combine simultaneous next-offense effects before canonical truncation."""

    return math.prod(snapshot.damage_multiplier for snapshot in snapshots)


def consume_next_offense_empowerments(
    actor: PlayerState,
    snapshots: tuple[NextOffenseEmpowermentSnapshot, ...],
) -> None:
    """Remove every effect represented by an immutable action snapshot."""

    for snapshot in snapshots:
        remove_effect(actor, snapshot.effect_id)


def dot_log_text(
    text: str, actor_sid: str, recipient: PlayerState | PetState, label: str | None = None
) -> str:
    """Fill the names into a DoT's ``log`` or a ``burst_log``.

    An area attack passes the ``label`` for everyone it hit.
    """
    if not label:
        label = _entity_log_label(recipient) if isinstance(recipient, PetState) else "the enemy"
    return text.replace("{actor}", participant_ref(actor_sid)).replace("{target}", label)


def dot_tick_damage(actor: PlayerState, formula: Mapping[str, Any], rng: Any, multiplier: float) -> int:
    """Return a DoT's or HoT's tick: a flat ``tick_damage``, or dice plus Attack or Intellect scaling."""
    raw = int(formula.get("tick_damage", 0))
    dice_type = (formula.get("dice") or {}).get("type")
    if dice_type:
        raw += roll(dice_type, rng)
    for stat, scale in (formula.get("scaling") or {}).items():
        raw = base_damage(modify_stat(actor, stat, actor.stats.get(stat, 0)), scale, raw)
    return max(1, int(raw * multiplier))


def resolve_accuracy_stage(
    *,
    rng: Any,
    forced_miss_log: str | None,
    weapon_miss_chance: float,
    cannot_miss: bool,
    accuracy: int,
) -> AccuracyResolutionResult:
    if forced_miss_log:
        return AccuracyResolutionResult(landed=False, miss_log=forced_miss_log)
    if weapon_miss_chance > 0 and rng.random() <= weapon_miss_chance:
        return AccuracyResolutionResult(landed=False, miss_log="Misfire!")
    if not cannot_miss and rng.randint(1, 100) > accuracy:
        return AccuracyResolutionResult(landed=False, miss_log="Miss!")
    return AccuracyResolutionResult(landed=True)


@dataclass(frozen=True)
class EndOfTurnStageResult:
    p1_alive: bool
    p2_alive: bool

    @property
    def both_alive(self) -> bool:
        return self.p1_alive and self.p2_alive


def resolve_end_of_turn_stage(
    *,
    match: MatchState,
    sids: tuple[str, str],
    rng: Any,
    turn_ctx: TurnResolutionContext,
    apply_damage: Callable[..., Dict[str, Any]],
    resolve_player_produced_healing: Callable[..., PlayerHealingApplicationResult],
    absorb_suffix: Callable[[int, list[Dict[str, Any]] | None], str],
    mindgames_flip_suffix: Callable[[Mapping[str, Any]], str],
    should_miss_due_to_stealth: Callable[[PlayerState | PetState, str], bool],
    untargetable_miss_log: Callable[[str], str],
    can_evasion_force_miss: Callable[[PlayerState, str], bool],
    single_target_miss_active: Callable[[PlayerState], bool],
    single_target_miss_log: Callable[[str], str],
    flush_deferred_stealth_break_logs: Callable[[], None],
    flush_deferred_damage_reaction_logs: Callable[[], None],
    resolve_dot_tick: Callable[[str, str, Dict[str, Any]], int],
    tick_cooldowns: Callable[[PlayerState], None],
    reset_cooldown: Callable[[PlayerState, str], None],
    trigger_shield_of_vengeance_explosion: Callable[[str, str], bool],
) -> EndOfTurnStageResult:
    def append_recovery_log(
        label: str,
        source_name: str,
        recovered_parts: list[str],
    ) -> None:
        if not recovered_parts:
            return
        if len(recovered_parts) == 1:
            recovered_text = recovered_parts[0]
        elif len(recovered_parts) == 2:
            recovered_text = " and ".join(recovered_parts)
        else:
            recovered_text = (
                f"{', '.join(recovered_parts[:-1])}, "
                f"and {recovered_parts[-1]}"
            )
        match.log.append(
            f"{label} recovers {recovered_text} from {source_name}."
        )

    def resolve_queued_player_healing_event(
        event: PlayerProducedHealingEvent,
    ) -> None:
        producer_sid = str(event.get("producer_sid") or "")
        producer = match.state.get(producer_sid)
        if producer is None:
            raise RuntimeError(
                f"player-produced healing producer '{producer_sid}' "
                "is missing from match state"
            )
        recipient = event.get("recipient")
        if not isinstance(recipient, (PlayerState, PetState)):
            raise RuntimeError(
                "player-produced healing event requires a final recipient"
            )

        requested = int(event.get("requested_healing", 0) or 0)
        source_name = str(event.get("source_name") or "healing")
        healing_result = resolve_player_produced_healing(
            producer,
            recipient,
            requested,
            source_name=source_name,
            source_id=event.get("source_id"),
            recipient_label=event.get("recipient_label"),
            source_kind=event.get("source_kind"),
        )
        gained = int(healing_result.get("healing_gained", 0) or 0)
        totals = combat_totals_entry(match.combat_totals, producer_sid)
        totals["healing"] += gained
        totals["overhealing"] += int(
            healing_result.get("overhealing", 0) or 0
        )

        resource_recoveries = (
            event.get("already_applied_resource_recoveries", {}) or {}
        )
        if healing_result.get("twisted_by_mindgames"):
            twisted_log = str(healing_result.get("log") or "")
            if twisted_log:
                match.log.append(twisted_log)
            recovered_parts: list[str] = []
        else:
            recovered_parts = [f"{gained} HP{healing_result.get('resource_cue', '')}"]
        mp_recovered = int(resource_recoveries.get("mp", 0) or 0)
        energy_recovered = int(resource_recoveries.get("energy", 0) or 0)
        if mp_recovered > 0:
            recovered_parts.append(f"{mp_recovered} Mana" + resource_cue(recipient, mp=mp_recovered))
        if energy_recovered > 0:
            recovered_parts.append(f"{energy_recovered} Energy" + resource_cue(recipient, energy=energy_recovered))
        append_recovery_log(
            str(
                event.get("recipient_label")
                or healing_result.get("recipient_label")
                or participant_ref(producer_sid)
            ),
            str(event.get("normal_log_source_name") or source_name),
            recovered_parts,
        )

    def resolve_shield_of_vengeance_chain(owner_sid: str, enemy_sid: str) -> None:
        # Causal chain resolver: when the owner's Shield of Vengeance actually
        # explodes, its absorbed damage may consume the enemy's own Shield of
        # Vengeance, so we immediately recheck the enemy. If the enemy now
        # explodes, that in turn rechecks the original owner, and so on until
        # the causal chain ends (a checked side has no eligible explosion).
        # Because each shield instance is resolved before its damage is applied,
        # a side can explode at most once, so the loop is naturally finite.
        while trigger_shield_of_vengeance_explosion(owner_sid, enemy_sid):
            owner_sid, enemy_sid = enemy_sid, owner_sid

    def credit_dot_tick(source_sid: str, source: Mapping[str, Any], damage: int) -> None:
        """Credit the HP a tick really took from a champion or pet, then its lifesteal."""
        if damage <= 0:
            return
        totals = combat_totals_entry(match.combat_totals, source_sid)
        totals["damage"] += damage
        lifesteal_pct = float(source.get("lifesteal_pct", 0) or 0)
        if lifesteal_pct > 0 and source_sid in match.state:
            healer = match.state[source_sid]
            heal_value = int(damage * lifesteal_pct)
            effect_id = source.get("effect_id")
            source_name = effect_name(effect_id) if effect_id else "DoT"
            healing_result = resolve_player_produced_healing(
                healer,
                healer,
                heal_value,
                source_name=source_name,
                source_id=effect_id,
            )
            gained = int(healing_result.get("healing_gained", 0) or 0)
            totals["healing"] += gained
            totals["overhealing"] += int(
                healing_result.get("overhealing", 0) or 0
            )
            if healing_result.get("twisted_by_mindgames"):
                match.log.append(str(healing_result.get("log") or ""))
            elif gained > 0:
                match.log.append(f"{participant_ref(source_sid)} heals {gained} HP{healing_result.get('resource_cue', '')} from {source_name}.")

    def owner_dot_tick(owner_sid: str, dot: Mapping[str, Any]) -> int:
        """Roll the tick of a DoT that a pet puts on for its owner, as if the owner had cast it."""
        owner = match.state[owner_sid]
        # The same turn-start state that scales the owner's own casts this turn.
        multiplier = damage_multiplier_from_passives(
            owner,
            challenger_mode=turn_ctx.challenger_mode_by_sid.get(owner_sid),
            hp_pct=hp_share(owner, turn_ctx.hp_pct_by_sid),
        )
        return dot_tick_damage(owner, dot, rng, multiplier)

    def resolve_pet_dot_tick(pet: PetState, pet_label: str, source: Mapping[str, Any]) -> int:
        """Apply one mitigated tick to a pet, log it and return the HP it took."""
        source_ps = match.state.get(source.get("source_sid"))
        if not source_ps:
            return 0
        source_kind = normalize_damage_source_kind(
            source.get("source_kind"), default=DAMAGE_SOURCE_DOT_TICK
        )
        explicit_flip = source.get("mindgames_flip_damage")
        if source_kind == DAMAGE_SOURCE_SELF or explicit_flip is False:
            pet_dot_mindgames_flip = False
        elif explicit_flip is True:
            pet_dot_mindgames_flip = True
        else:
            pet_dot_mindgames_flip = bool(
                source.get("mindgames_player_produced")
                and has_effect(source_ps, "mindgames")
            )
        pet_target_label = f"{pet_label} ({pet.id})"
        dealt = apply_damage(
            source_ps,
            pet,
            int(source.get("incoming", 0) or 0),
            pet_target_label,
            source.get("effect_name") or "DoT",
            pet_dot_mindgames_flip,
            [int(source.get("incoming", 0) or 0)],
            school=source.get("school") or "magical",
            subschool=source.get("subschool"),
            allow_redirect=False,
            # The tick has been mitigated for this pet already.
            resolve_non_player_mitigation=False,
            source_kind=source_kind,
            source_id=source.get("effect_id"),
        )
        damage = int(dealt.get("hp_damage", 0) or 0)
        converted_healing = int(
            dealt.get("mindgames_healing", 0) or 0
        )
        if damage > 0:
            match.log.append(
                f"{pet_label} suffers {damage_phrase(displayed_damage(dealt), dealt)}{dealt['resource_cue']} "
                f"from {source.get('effect_name') or 'DoT'}."
            )
        elif converted_healing > 0:
            match.log.append(
                f"{pet_target_label} suffers {damage_phrase(converted_healing, dealt)} "
                f"from {source.get('effect_name') or 'DoT'}."
                f"{mindgames_flip_suffix(dealt)}"
            )
        return damage

    def resolve_battlefield_ticks(owner_sid: str, enemy_sid: str) -> None:
        """Let each effect that the owner has on the battlefield hit everyone it can reach right now.

        Whoever was summoned since the cast is hit as well. Like any area
        attack it finds stealthed champions, but one who blinked is out of
        reach, and the die is only rolled for those it can hurt.
        """
        owner, enemy = match.state[owner_sid], match.state[enemy_sid]
        for effect in owner.effects:
            tick = effect.get("battlefield_tick")
            if not tick:
                continue
            pet_labels = living_pet_labels(enemy)
            recipients = [] if has_flag(enemy, "untargetable") else [(enemy, None)]
            recipients += [(enemy.pets[pet_id], label) for pet_id, label in pet_labels.items()]
            for recipient, pet_label in recipients:
                if is_damage_immune(recipient, "physical" if effect["school"] == "physical" else "magic"):
                    continue
                raw = max(1, int((tick["base"] + roll(tick["dice"], rng)) * tick["multiplier"]))
                source = {
                    "source_sid": owner_sid,
                    "incoming": mitigate_dot_tick(raw, recipient, effect),
                    "effect_id": effect["id"],
                    "effect_name": effect["name"],
                    "school": effect["school"],
                    "subschool": effect.get("subschool"),
                    "mindgames_player_produced": True,
                }
                if pet_label is None:
                    damage = resolve_dot_tick(owner_sid, enemy_sid, source)
                else:
                    damage = resolve_pet_dot_tick(recipient, pet_label, source)
                tick_results.append((owner_sid, source, damage))

    def roll_tick_procs(ticks: list[tuple[str, Mapping[str, Any]]]) -> None:
        """Roll for the passive behind each tick that reached an enemy champion, such as Shooting Stars."""
        triggered: dict[str, Mapping[str, Any]] = {}
        for caster_sid, source in ticks:
            proc = effect_template(source.get("effect_id") or "").get("tick_proc")
            caster = match.state.get(caster_sid)
            if not proc or caster is None or source["incoming"] <= 0:
                continue
            # Only a caster who is in the form right now rolls at all.
            if current_form_id(caster) != proc["requires_form"] or rng.random() > proc["chance"]:
                continue
            reset_cooldown(caster, proc["resets_cooldown"])
            apply_effect_by_id(caster, proc["effect_id"])
            triggered[caster_sid] = proc
        # Two ticks can trigger on one turn, but there is only one proc to announce.
        for caster_sid, proc in triggered.items():
            cue = status_cue(match.state[caster_sid], proc["effect_id"])
            match.log.append(f"{participant_ref(caster_sid)} {proc['log']}{cue}")

    # end_of_turn: pet_phase (active pet actions)
    run_pet_phase(
        match,
        rng,
        apply_damage,
        absorb_suffix,
        # Champions act at once and share a stealth snapshot. Pets act after them,
        # so they get none and only go by the stealth their target still has.
        {},
        should_miss_due_to_stealth,
        untargetable_miss_log,
        can_evasion_force_miss,
        single_target_miss_active,
        single_target_miss_log,
        owner_dot_tick,
    )
    flush_deferred_stealth_break_logs()

    # Resolve both sides' incoming ticks before either side drains HP. Otherwise
    # the first player has room to heal while the second can lose it to the cap.
    tick_results = []
    champion_ticks = []
    summaries = {}
    for sid in sids:
        ps = match.state[sid]
        end_summary = end_of_turn(
            ps,
            match.log,
            participant_ref(sid),
            resolve_player_produced_healing=resolve_player_produced_healing,
        )
        summaries[sid] = end_summary
        for source in end_summary.get("damage_sources", []):
            source_sid = source.get("source_sid")
            if source_sid:
                tick_results.append((source_sid, source, resolve_dot_tick(source_sid, sid, source)))
                champion_ticks.append((source_sid, source))

    resolve_battlefield_ticks(sids[0], sids[1])
    resolve_battlefield_ticks(sids[1], sids[0])
    roll_tick_procs(champion_ticks)

    for source_sid, source, damage in tick_results:
        credit_dot_tick(source_sid, source, damage)

    # Player HoTs follow lifesteal and still precede pet upkeep.
    for sid, end_summary in summaries.items():
        for healing_event in end_summary.get("player_healing_events", []):
            resolve_queued_player_healing_event(healing_event)

        for source in end_summary.get("self_damage_sources", []):
            source_sid = source.get("source_sid")
            if not source_sid:
                continue
            damage = resolve_dot_tick(source_sid, sid, source)
            if damage <= 0:
                continue
            totals = combat_totals_entry(match.combat_totals, source_sid)
            totals["damage"] += damage

        totals = combat_totals_entry(match.combat_totals, sid)
        totals["healing"] += int(end_summary.get("healing_done", 0) or 0)
        totals["overhealing"] += int(end_summary.get("overhealing_done", 0) or 0)

    # end_of_turn: pet_phase (pet upkeep dots/hots)
    for sid in sids:
        owner = match.state[sid]
        for pet_id in sorted(list((owner.pets or {}).keys())):
            pet = owner.pets.get(pet_id)
            if not pet or pet.hp <= 0:
                continue
            pet_label = _entity_log_label(pet)
            pet_summary = end_of_turn_pet(pet, match.log, pet_label)
            apply_pet_resource_regen(pet)
            # Pet HoT/regen ticks are pet-produced healing: credit the owner's
            # pet_healing/pet_overhealing buckets exactly once, never the
            # healed pet's owner "healing" total.
            pet_heal_gained = int(pet_summary.get("healing_done", 0) or 0)
            pet_heal_lost = int(pet_summary.get("overhealing_done", 0) or 0)
            if pet_heal_gained > 0 or pet_heal_lost > 0:
                owner_totals = combat_totals_entry(match.combat_totals, sid)
                owner_totals["pet_healing"] += pet_heal_gained
                owner_totals["pet_overhealing"] += pet_heal_lost
            for source in pet_summary.get("damage_sources", []):
                if pet.hp <= 0:
                    break
                credit_dot_tick(source.get("source_sid"), source, resolve_pet_dot_tick(pet, pet_label, source))
            if pet.hp > 0:
                next_effects = []
                for effect in pet.effects:
                    duration = effect.get("duration")
                    if duration is None:
                        next_effects.append(effect)
                        continue
                    next_duration = int(duration) - 1
                    if next_duration > 0:
                        updated = dict(effect)
                        updated["duration"] = next_duration
                        next_effects.append(updated)
                pet.effects = next_effects

    # Shield of Vengeance checkpoint. Every checkpoint begins in deterministic
    # P1 -> P2 player order, and each actual explosion immediately rechecks the
    # opponent, so an ordinary mirror cascade -- where P2's explosion consumes
    # P1's remaining absorb -- resolves completely in this same turn instead of
    # deferring P1 to a later turn. This intentional same-turn cascade does not
    # depend on any periodic item activating.
    resolve_shield_of_vengeance_chain(sids[0], sids[1])
    resolve_shield_of_vengeance_chain(sids[1], sids[0])
    flush_deferred_stealth_break_logs()

    for sid in sids:
        ps = match.state[sid]
        # The buff can be stolen, so it shields whoever has it. The passive is the Shaman's alone.
        if has_effect(ps, "ancestral_guidance"):
            guidance_absorb = int(base_damage(modify_stat(ps, "int", ps.stats.get("int", 0)), 0.3, roll("d4", rng)))
            if guidance_absorb > 0:
                apply_effect_by_id(ps, "ancestral_guidance_shield", overrides={"duration": 2})
                add_absorb(
                    ps,
                    guidance_absorb,
                    source_name="Ancestral Guidance Shield",
                    effect_id="ancestral_guidance_shield",
                )
                match.log.append(
                    f"{participant_ref(sid)} gains {guidance_absorb} absorb"
                    f"{resource_cue(ps, 'ancestral_guidance_shield')} from Ancestral Guidance."
                    + status_cue(ps, "ancestral_guidance_shield")
                )
        if ps.build.class_id == "shaman" and absorb_total(ps) > 0:
            current_int = max(0, int(ps.stats.get("int", 0) or 0))
            heal_value = int(ps.res.hp_max * 0.03)
            if heal_value > 0 and can_receive_healing(ps):
                healing_result = resolve_player_produced_healing(
                    ps,
                    ps,
                    heal_value,
                    source_name="Ancestral Knowledge",
                    source_id="ancestral_knowledge",
                )
                if healing_result.get("twisted_by_mindgames"):
                    match.log.append(str(healing_result.get("log") or ""))
                    # Preserve the established Ancestral Knowledge self-damage
                    # attribution regression. Other twisted player healing does
                    # not receive ordinary outgoing damage credit.
                    hp_damage = int(
                        healing_result.get("twisted_hp_damage", 0) or 0
                    )
                    if hp_damage > 0:
                        combat_totals_entry(
                            match.combat_totals,
                            sid,
                        )["damage"] += hp_damage
                else:
                    gained = int(
                        healing_result.get("healing_gained", 0) or 0
                    )
                    totals = combat_totals_entry(match.combat_totals, sid)
                    totals["overhealing"] += int(
                        healing_result.get("overhealing", 0) or 0
                    )
                    if gained > 0:
                        match.log.append(f"{participant_ref(sid)} restores {gained} HP{healing_result.get('resource_cue', '')} from Ancestral Knowledge.")
                        totals["healing"] += int(gained)
            int_gain = max(1, int(current_int * 0.03))
            ps.stats["int"] = current_int + int_gain
            match.log.append(f"{participant_ref(sid)} gains +{int_gain} Intellect from Ancestral Knowledge.")

    # end_of_turn: periodic_item_stage
    periodic_activations = resolve_periodic_item_stage(
        match=match,
        rng=rng,
        turn_context=turn_ctx,
        apply_damage=apply_damage,
        mindgames_flip_suffix=mindgames_flip_suffix,
        resolve_player_produced_healing=resolve_player_produced_healing,
        before_dispatch=flush_deferred_damage_reaction_logs,
    )
    if periodic_activations:
        # Handler-owned periodic reactions (stealth break, break-on-damage, ...)
        # must surface with the periodic logs, ahead of the post-periodic
        # reaction checkpoint and the cleanup below.
        flush_deferred_damage_reaction_logs()

    if periodic_activations:
        # Only a committed periodic batch can change shields after the
        # pre-periodic checkpoint, so the post-periodic Shield of Vengeance
        # resolution runs only when a periodic activation actually fired. The
        # whole periodic dispatch finishes before this reactive causal chain
        # starts -- never between individual activations -- and the chain
        # resolves completely (an explosion consumed by the opponent's shield
        # immediately rechecks that opponent) before cleanup.
        resolve_shield_of_vengeance_chain(sids[0], sids[1])
        resolve_shield_of_vengeance_chain(sids[1], sids[0])

    # The last damage of the turn is done, so effects such as Lichborne can heal
    # for all of it at once. Mindgames can turn the heal into damage, so the
    # reaction logs are flushed after it.
    for sid in sids:
        ps = match.state[sid]
        for effect in list(ps.effects):
            heal_value = ps.damage_dealt_this_turn * int(effect.get("heal_damage_dealt_pct", 0) or 0) // 100
            if heal_value > 0 and can_receive_healing(ps):
                resolve_queued_player_healing_event({
                    "producer_sid": sid,
                    "recipient": ps,
                    "requested_healing": heal_value,
                    "source_name": effect_name(effect["id"]),
                    "source_id": effect.get("id"),
                })

    # After the turn's last damage and healing, before pets expire and the winner is checked.
    balance_linked_hp(match)

    if periodic_activations:
        # The post-periodic explosion can itself trigger deferred reactions;
        # flush every queue so nothing leaks past duration/pet cleanup.
        flush_deferred_damage_reaction_logs()
    else:
        # No committed periodic activation: the pre-periodic checkpoint already
        # resolved the ordinary cascade completely, so there is no second scan.
        # Legacy non-periodic turns keep break-on-damage deferred to this final
        # stealth-break flush.
        flush_deferred_stealth_break_logs()

    # end_of_turn: duration_decrement / expiry_cleanup
    for sid in sids:
        ps = match.state[sid]
        tick_player_effects(ps)
        tick_cooldowns(ps)
        ps.last_two_turns_damage = (ps.last_two_turns_damage[1], ps.damage_taken_this_turn)
        ps.damage_taken_this_turn = ps.damage_dealt_this_turn = 0

    # end_of_turn: pet_cleanup
    cleanup_pets(match)

    # end_of_turn: winner_check
    p1_alive = match.state[sids[0]].res.hp > 0
    p2_alive = match.state[sids[1]].res.hp > 0
    return EndOfTurnStageResult(p1_alive=p1_alive, p2_alive=p2_alive)


def resolve_damage_modification_stage(
    *,
    raw_damage: int,
    passive_damage_multiplier: float,
    empower_multiplier: float,
    outgoing_multiplier: float,
    death_doubled: bool,
    conditional_bonus_pct: int = 0,
) -> int:
    """Apply cast modifiers before any recipient-specific rounding."""
    modified_damage = raw_damage
    if passive_damage_multiplier != 1.0:
        modified_damage = int(modified_damage * passive_damage_multiplier)
    if empower_multiplier != 1.0:
        modified_damage = int(modified_damage * empower_multiplier)
    if outgoing_multiplier != 1.0:
        modified_damage = int(modified_damage * outgoing_multiplier)
    if conditional_bonus_pct:
        modified_damage = modified_damage * (100 + conditional_bonus_pct) // 100
    if death_doubled and modified_damage > 0:
        modified_damage *= 2
    return minimum_damage(raw_damage, modified_damage)


def effect_name(effect_id: str) -> str:
    return effect_id.replace("_", " ").title()


def is_crowd_control_effect_entry(entry: Dict[str, Any]) -> bool:
    effect_id = entry.get("id")
    if not effect_id:
        return False
    return is_crowd_control_effect(build_effect(effect_id, overrides=entry.get("overrides")))


def applies_forced_miss(ability: Mapping[str, Any]) -> bool:
    """Only immediate effects can spoil another cast in the same turn."""
    for entry in ability.get("target_effects") or ():
        effect = build_effect(entry.get("id"), overrides=entry.get("overrides"))
        if (effect.get("flags") or {}).get("forced_miss"):
            return True
    return False


def _action_log_priority(ability: Mapping[str, Any], *, has_reaction: bool) -> int:
    """Rank the submitted cast for display, including attempts denied before resolution."""
    target_effects = ability.get("target_effects") or ()
    if ability.get("priority_control") or any(is_crowd_control_effect_entry(entry) for entry in target_effects):
        return 1
    # Immediate forced misses precede attacks. On-hit riders cannot affect
    # already committed attacks, so leave target_effects_on_hit out of this rank.
    if applies_forced_miss(ability):
        return 2
    if ability.get("priority_defensive") or ability.get("absorb") or ability.get("grant_absorb_from_sacrifice"):
        return 2
    # The defense tag alone also covers heals, summons and form changes.
    for entry in ability.get("self_effects") or ():
        effect = build_effect(entry.get("id"), overrides=entry.get("overrides"))
        if effect_has_tag(effect, "blink_like") or (
            "defense" in (ability.get("tags") or ())
            and effect.get("resolution_layer") in {
                "pre_resolution_protection", "hit_resolution", "damage_modification", "damage_application",
            }
        ):
            return 2
    # Keep a cast close to its post-damage line without moving the reaction
    # ahead of incoming damage. Drains keep the last slot even at full HP.
    if ability.get("heal_from_damage") or ability.get("heal_from_dealt_damage"):
        return 5
    return 4 if has_reaction else 3


def can_cast_while_crowd_control(
    ability: Dict[str, Any],
    actor: PlayerState | PetState,
    *,
    reason: str | None = None,
    incoming_cc: bool = False,
) -> bool:
    is_crowd_control_locked = bool(reason or has_flag(actor, "cycloned") or incoming_cc)
    through = ability.get("cast_through")
    if through:
        return get_cant_act_reason(actor, ignore_reason=through) is None and (not incoming_cc or reason == through)
    if ability.get("allow_while_crowd_control"):
        return is_crowd_control_locked
    if ability.get("allow_while_stunned"):
        return True
    if not ability.get("priority_defensive"):
        return False
    return incoming_cc and reason in ("stunned", "cycloned")


def resolve_action_denial_stage(
    actor_sid: str,
    actor: PlayerState | PetState,
    ability: Dict[str, Any],
    *,
    incoming_cc_reason: str | None = None,
    start_locked: bool = False,
    include_runtime_cant_act: bool = True,
) -> Dict[str, Any] | None:
    actor_cannot_act = start_locked or (include_runtime_cant_act and cannot_act(actor))
    if not actor_cannot_act:
        return None
    # Crowd control cast this turn may not have landed yet, so the actor's own
    # effects cannot always tell a stun from a fear.
    reason = get_cant_act_reason(actor, ignore_reason=ability.get("cast_through")) or incoming_cc_reason
    if can_cast_while_crowd_control(ability, actor, reason=reason, incoming_cc=bool(incoming_cc_reason)):
        return None
    if has_flag(actor, "cycloned"):
        reason_text = "is cycloned and cannot act"
    elif reason:
        reason_text = f"is {reason} and cannot act"
    else:
        reason_text = "cannot act"
    return {
        "damage": 0,
        "healing": 0,
        "log": f"{participant_ref(actor_sid)} tries to use {ability['name']} but {reason_text}.",
    }


_LIVE_CHALLENGER_MODE = object()


def adjusted_resource_costs(
    ps: PlayerState,
    costs: Dict[str, int],
    *,
    challenger_mode: str | None | object = _LIVE_CHALLENGER_MODE,
) -> Dict[str, int]:
    """Return costs after player-only item passives; Challenger rounds active-resource surcharges up."""
    adjusted: Dict[str, int] = {}
    for key, value in (costs or {}).items():
        base_value = int(value or 0)
        multiplier = (
            challenger_resource_cost_multiplier(ps, key)
            if challenger_mode is _LIVE_CHALLENGER_MODE
            else challenger_resource_cost_multiplier(ps, key, mode=challenger_mode)
        )
        adjusted[key] = int(math.ceil(base_value * multiplier)) if multiplier != 1.0 else base_value
    return adjusted


def ability_costs(ps: PlayerState, ability_id: str, ability: Mapping[str, Any]) -> Dict[str, int]:
    """Return what this cast costs its caster now, before item passives: nothing for a waived resource.

    Admission, spending, the action bar and the reminders all start from here,
    so an effect such as Shooting Stars only has to be data.
    """
    waived = {effect["free_cost"]["resource"] for effect in free_cost_effects(ps, ability_id, ability)}
    return {key: 0 if key in waived else value for key, value in (ability.get("cost") or {}).items()}


def variable_cost(ps: PlayerState, ability: Mapping[str, Any]) -> int:
    """Return what a ``spends_all`` cast uses up: all there is, or at most ``spends_up_to``.

    A stolen cast keeps the amount that its first caster would have spent.
    """
    if "amount_spent" in ability:
        return int(ability["amount_spent"])
    current = int(getattr(ps.res, ability["spends_all"]))
    return min(current, ability.get("spends_up_to", current))


def can_pay_costs(ps: PlayerState, costs: Dict[str, int], *, challenger_mode: str | None | object = _LIVE_CHALLENGER_MODE) -> Tuple[bool, str]:
    res = ps.res
    for key, value in adjusted_resource_costs(ps, costs, challenger_mode=challenger_mode).items():
        current = getattr(res, key)
        if current < value:
            return False, str(key)
    return True, ""


def resource_log_name(resource_key: str) -> str:
    return "mana" if resource_key == "mp" else str(resource_key or "resource").replace("_", " ").lower()


def resource_failure_log(actor_sid: str, ability_name: str, resource_key: str) -> str:
    return f"{participant_ref(actor_sid)} tried to use {ability_name} but didn't have enough {resource_log_name(resource_key)}"


def has_circle(ps: PlayerState) -> bool:
    return has_flag(ps, "demonic_circle") or has_effect(ps, "demonic_circle")


def summon_cap_reached(actor: PlayerState, template_id: str) -> bool:
    template = PETS.get(template_id, {})
    max_count = int(template.get("max_count", 1) or 1)
    current = [p for p in (actor.pets or {}).values() if p.template_id == template_id]
    if max_count <= 1 and current:
        return False
    return len(current) >= max_count


def capture_pre_turn_snapshots(match: MatchState, sids: tuple[str, str]) -> tuple[Dict[str, bool], Dict[str, bool], Dict[str, bool]]:
    stunned_snapshot = {sid: is_stunned(match.state[sid]) for sid in sids}
    stealth_snapshot = {sid: is_stealthed(match.state[sid]) for sid in sids}
    return stunned_snapshot, stealth_snapshot, dict(stealth_snapshot)


def setup_turn_resolution_context(
    match: MatchState,
    rng: Any,
    sids: tuple[str, str],
    submitted_actions: dict[str, dict[str, Any]],
) -> TurnResolutionContext:
    stunned_at_start, stealth_start_at_turn_begin, stealth_targeting = capture_pre_turn_snapshots(match, sids)
    challenger_mode_by_sid = {sid: challenger_resource_stance_mode(match.state[sid]) for sid in sids}
    return TurnResolutionContext(
        match=match,
        rng=rng,
        sids=sids,
        submitted_actions=submitted_actions,
        stunned_at_start=stunned_at_start,
        stealth_start_at_turn_begin=stealth_start_at_turn_begin,
        stealth_targeting=stealth_targeting,
        challenger_mode_by_sid=challenger_mode_by_sid,
        hp_pct_by_sid={sid: hp_share(match.state[sid]) for sid in sids},
    )


def flag_source_name(target: PlayerState | PetState, flag: str, fallback: str = "that effect") -> str:
    source = flag_source(target, flag) or {}
    if source.get("name"):
        return str(source["name"])
    return effect_name(source["id"]) if source.get("id") else fallback


def attack_disabled(actor: PlayerState, ability: Dict[str, Any]) -> bool:
    return has_flag(actor, "disable_attacks") and "attack" in (ability.get("tags") or [])


def living_pet_of_template(owner: PlayerState, template_id: str) -> PetState | None:
    return next((pet for pet in owner.pets.values() if pet.hp > 0 and pet.template_id == template_id), None)


def pet_to_sacrifice(owner: PlayerState, ability: Mapping[str, Any]) -> PetState | None:
    """The living pet that a ``sacrifice_pet`` cast would use up."""
    pets = (living_pet_of_template(owner, key) for key in ability["sacrifice_pet"]["templates"])
    return next((pet for pet in pets if pet), None)


def continue_cast_line(line: str, ability: Mapping[str, Any], text: str) -> str:
    """Let the cast line read on from the ability name with ``text`` instead of its full stop."""
    cast_text = f" to cast {ability['name']}"
    return line.replace(f"{cast_text}.", f"{cast_text}{text}", 1)


def fallen_pet_error(actor: PlayerState, template_id: str) -> str | None:
    template = PETS.get(template_id, {})
    if template.get("permanent_death") and actor.dead_hunter_pets.get(template_id):
        pet_name = template.get("name", template_id.title())
        return f"{pet_name} has fallen and cannot be summoned again this match."
    return None


# What a stolen ability leaves behind: everything only its own class can have.
# Pet requirements and commands stay, because the thief can have a pet too.
_STOLEN_ABILITY_DROPS = frozenset({
    "classes", "cost", "cooldown", "charges", "shared_cooldown_with", "cooldown_resets_on_cast",
    "on_hit_cooldown_resets", "requires_form", "requires_effect", "consume_effect", "requires_weapon",
    "requires_circle",
})
_CASTER_EFFECT_LISTS = ("self_effects", "self_effects_on_hit", "on_hit_effects", "stealth_on_hit_effects")


def castable_ability(actor: PlayerState, ability_id: str | None) -> tuple[str | None, Dict[str, Any] | None]:
    """Return what an ability button casts right now: itself, or the ability it stole.

    The stolen copy is free and has no cooldown. ``spends_effect`` names the
    effect that holds it, which the cast uses up in place of a cost.
    """
    ability = ABILITIES.get(ability_id)
    steal = (ability or {}).get("steals_ability")
    held = get_effect(actor, steal["effect_id"]) if steal else None
    if not (held or {}).get("stolen_ability"):
        return ability_id, ability
    stolen_id = held["stolen_ability"]
    stolen = {key: value for key, value in ABILITIES[stolen_id].items() if key not in _STOLEN_ABILITY_DROPS}
    # A proc only readies another ability of the class it came from.
    for key in _CASTER_EFFECT_LISTS:
        if stolen.get(key):
            stolen[key] = [
                entry for entry in stolen[key]
                if "proc" not in (effect_template(entry.get("id") or "").get("tags") or [])
            ]
    if stolen.get("spends_all"):
        stolen["amount_spent"] = held["stolen_amount"]
    return stolen_id, {**stolen, "cost": {}, "spends_effect": steal["effect_id"]}


def ability_selection_error(
    actor: PlayerState,
    target: PlayerState,
    ability_id: str,
    *,
    private: bool,
    challenger_mode: str | None | object = _LIVE_CHALLENGER_MODE,
    hp_pct_by_sid: Mapping[str, float] | None = None,
) -> str | None:
    """Read only combat state. Private feedback and historical logs share the same gates."""
    ability_id, ability = castable_ability(actor, ability_id)
    if not ability:
        return "Unknown ability." if private else f"{participant_ref(actor.sid)} fumbles (unknown ability)."

    name = ability["name"]
    allowed_classes = ability.get("classes")
    if allowed_classes and actor.build.class_id not in allowed_classes:
        return f"Your class cannot use {name}." if private else f"{participant_ref(actor.sid)} cannot use {name}."

    if not ability.get("spends_effect") and is_on_cooldown(actor, ability_id, ability):
        if private:
            remaining = cooldown_remaining(actor, ability_id, ability)
            unit = "turn" if remaining == 1 else "turns"
            return f"{name} is on cooldown ({remaining} {unit} remaining)."
        return f"{participant_ref(actor.sid)} tried to use {name} but it is on cooldown."

    form = ability.get("requires_form")
    if form and current_form_id(actor) != form:
        if private:
            return f"{name} requires {effect_name(form)}."
        return f"{participant_ref(actor.sid)} tried to use {name} but wasn't in {effect_name(form)}."

    effect = ability.get("requires_effect")
    if effect and not has_effect(actor, effect):
        if private and "proc" in (effect_template(effect).get("tags") or []):
            return f"{name} requires the {effect_name(effect)} proc."
        return f"{name} requires {effect_name(effect)}."

    weapon = ability.get("requires_weapon")
    if weapon and (actor.build.items or {}).get("weapon") != weapon:
        return ability.get("requires_weapon_log", "The required weapon is not equipped.")

    threshold = ability.get("requires_target_hp_below")
    if threshold is not None and hp_share(target, hp_pct_by_sid) >= float(threshold):
        if private:
            return f"{name} requires a target below {float(threshold):.0%} HP."
        return f"{name} can only be used as an execute."

    threshold = ability.get("requires_actor_hp_below")
    if threshold is not None and hp_share(actor, hp_pct_by_sid) >= float(threshold):
        return str(ability.get("requires_actor_hp_below_log") or f"{name} cannot be used right now.")

    if ability.get("requires_circle") and not has_circle(actor):
        return "Demonic Circle is required."

    if ability.get("reject_if_active") and has_effect(target, ability["dot"]["id"]):
        return f"{name} is not stackable."

    required_pet = ability.get("requires_pet_template") or (ability.get("transform_pet") or {}).get("from")
    if required_pet and not living_pet_of_template(actor, required_pet):
        return f"{name} requires a living {PETS[required_pet]['name']}."
    if ability.get("sacrifice_pet") and not pet_to_sacrifice(actor, ability):
        names = " or ".join(PETS[key]["name"] for key in ability["sacrifice_pet"]["templates"])
        return f"{name} requires a living {names}."
    for template_id in ability.get("blocked_by_living_pets", ()):
        if living_pet_of_template(actor, template_id):
            return f"{name} cannot be used while {PETS[template_id]['name']} is alive."

    if ability.get("requires_active_pet") and _active_live_pet(actor) is None:
        if private:
            return f"{name} requires an active pet."
        return f"{participant_ref(actor.sid)} tried to cast {name} but had no active pet."

    summon_id = ability.get("summon_pet_id")
    if summon_id and summon_cap_reached(actor, summon_id):
        template = PETS.get(summon_id, {})
        pet_name = template.get("name", summon_id)
        if private:
            return f"Maximum {pet_name} count reached."
        return f"{int(template.get('max_count', 1) or 1)} {pet_name} Maximum"

    ok, resource = can_pay_costs(actor, ability_costs(actor, ability_id, ability), challenger_mode=challenger_mode)
    # A stolen cast uses the recorded amount instead of the thief's pool.
    spends = ability.get("spends_all")
    if ok and spends and "amount_spent" not in ability and variable_cost(actor, ability) <= 0:
        ok, resource = False, spends
    if not ok:
        if private:
            label = "Mana" if resource == "mp" else resource.replace("_", " ").title()
            return f"Not enough {label} to use {name}."
        return resource_failure_log(actor.sid, name, resource)
    return None


def resolve_action_selection_modifiers(
    turn_ctx: TurnResolutionContext,
    actor_sid: str,
    target_sid: str,
    action: Dict[str, Any],
) -> Dict[str, Any]:
    actor = turn_ctx.match.state[actor_sid]
    target = turn_ctx.match.state[target_sid]
    ability_id = action.get("ability_id")
    error = ability_selection_error(
        actor, target, ability_id, private=False,
        challenger_mode=turn_ctx.challenger_mode_by_sid.get(actor_sid),
        hp_pct_by_sid=turn_ctx.hp_pct_by_sid,
    )
    if error:
        return {"resolved": True, "damage": 0, "healing": 0, "log": error}

    ability_id, ability = castable_ability(actor, ability_id)
    weapon_id = (actor.build.items or {}).get("weapon")
    return {
        "resolved": False,
        "actor": actor,
        "target": target,
        "ability_id": ability_id,
        "ability": ability,
        "weapon_id": weapon_id,
    }


def resolve_turn(match: MatchState) -> bool:
    """
    Resolve one ready logical turn exactly once.

    Returns True only after the turn commits successfully. The caller owns the
    match semaphore; this entry point owns all other resolution guards.
    """
    if match.turn_in_progress or not ready_to_resolve(match):
        return False

    payload_key = resolution_key(match)
    if match.last_resolved_key == payload_key:
        return False

    match.turn_in_progress = True
    try:
        with status_playback(match):
            _resolve_committed_turn(match, payload_key)
    finally:
        match.turn_in_progress = False
    return True


def _resolve_committed_turn(match: MatchState, payload_key: str) -> None:
    """Apply the existing gameplay pipeline and commit its turn metadata."""
    sids = match.players

    r = rng_for(match.seed, match.turn)
    a1 = match.submitted.get(sids[0], {})
    a2 = match.submitted.get(sids[1], {})

    turn_ctx = setup_turn_resolution_context(
        match=match,
        rng=r,
        sids=(sids[0], sids[1]),
        submitted_actions={sids[0]: a1, sids[1]: a2},
    )
    # Read this now. A stolen ability is gone from its button once it is cast.
    cast_ids = {
        sid: castable_ability(match.state[sid], action.get("ability_id"))[0] for sid, action in zip(sids, (a1, a2))
    }
    match.log.append(f"Turn {match.turn + 1}")
    reminder_logs: list[str] = []

    def break_on_damage_effect_name(effect: Dict[str, Any]) -> str:
        source_ability_name = effect.get("source_ability_name")
        if source_ability_name:
            return str(source_ability_name)
        effect_id = effect.get("id")
        template = effect_template(effect_id) if effect_id else {}
        return str(effect.get("name") or template.get("name") or effect_name(effect_id or "effect"))

    def consume_costs(ps: PlayerState, costs: Dict[str, int], *, challenger_mode: str | None = None) -> str:
        """Spend the adjusted costs and return the playback cue for the cast text."""
        res = ps.res
        changes: Dict[str, int] = {}
        for key, value in adjusted_resource_costs(ps, costs, challenger_mode=challenger_mode).items():
            new_value = getattr(res, key) - value
            cap = getattr(res, f"{key}_max", None)
            if cap is not None:
                new_value = max(0, min(new_value, cap))
            changes[key] = new_value - getattr(res, key)
            setattr(res, key, new_value)
        return resource_cue(ps, **changes)

    def pay_for_cast(ps: PlayerState, ability_id: str, ability: Dict[str, Any], challenger_mode: str | None) -> str:
        """Take the price of a committed cast. A stolen one costs the effect that held it."""
        spent_effects = [fx["id"] for fx in free_cost_effects(ps, ability_id, ability) if fx["free_cost"].get("consumed")]
        cue = consume_costs(ps, ability_costs(ps, ability_id, ability), challenger_mode=challenger_mode)
        if ability.get("spends_effect"):
            spent_effects.append(ability["spends_effect"])
        for effect_id in spent_effects:
            remove_effect(ps, effect_id)
            cue += status_cue(ps, effect_id)
        return cue

    def set_cooldown(ps: PlayerState, ability_id: str, ability: Dict[str, Any]) -> None:
        cooldown = int(ability.get("cooldown", 0) or 0)
        if cooldown <= 0:
            return

        slots = cooldown_slots(ps, ability_id)
        slots.append(cooldown)
        applied_slots = list(slots)
        ps.cooldowns[ability_id] = applied_slots

        shared = ability.get("shared_cooldown_with") or []
        for linked_ability_id in shared:
            if not linked_ability_id or linked_ability_id == ability_id:
                continue
            ps.cooldowns[linked_ability_id] = list(applied_slots)

    def reset_cooldown(ps: PlayerState, ability_id: str) -> None:
        ps.cooldowns.pop(ability_id, None)

    def tick_cooldowns(ps: PlayerState) -> None:
        updated = {}
        for ability_id, remaining in ps.cooldowns.items():
            slots = [remaining] if isinstance(remaining, int) else list(remaining or [])
            next_slots = []
            for slot in slots:
                remaining_turns = int(slot) - 1
                if remaining_turns > 0:
                    next_slots.append(remaining_turns)
            if next_slots:
                updated[ability_id] = next_slots
        ps.cooldowns = updated

    def aoe_untargetable_resolution(target: PlayerState) -> tuple[bool, str | None]:
        if not has_flag(target, "untargetable"):
            return False, None
        return True, untargetable_miss_log(target)

    def grant_resource(
        player: PlayerState,
        resource: str,
        base_amount: int,
        *,
        challenger_mode: str | None | object = _LIVE_CHALLENGER_MODE,
        gain_cues: GainCues | None = None,
    ) -> int:
        # Thin resolver-local adapter over the central grant_player_resource helper so
        # every player resource gain flows through one pipeline (Challenger/passive
        # multipliers + cap). Do not reimplement the math here. The resolver's live
        # sentinel is distinct from effects', so translate it before delegating.
        if challenger_mode is _LIVE_CHALLENGER_MODE:
            return grant_player_resource(player, resource, base_amount, gain_cues=gain_cues)
        return grant_player_resource(player, resource, base_amount, challenger_mode=challenger_mode, gain_cues=gain_cues)

    # Resolution layer: target_resolution
    def resolve_target_resolution(
        target_entity: PlayerState | PetState,
        *,
        target_label: str,
        source_ability_name: str,
        allow_redirect: bool = True,
    ) -> tuple[PlayerState | PetState, str, bool, str | None, str | None]:
        is_player_entity = hasattr(target_entity, "res") and target_entity.res is not None
        pet = single_target_redirect_pet(target_entity) if is_player_entity and allow_redirect else None
        if pet is not None:
            owner_label = participant_ref(target_entity.sid)
            redirect_log = f"{pet.name} intercepts {source_ability_name} for {owner_label}."
            return pet, f"{owner_label}'s {pet.name}", False, pet.name, redirect_log
        return target_entity, target_label, is_player_entity, None, None

    # Record actual champion blocks only when emitting a cast. Predicting
    # crowd control must never give a defense credit for stopping it.
    blocked_by: set[tuple[str, str]] = set()

    def record_block(block: EffectBlock | None) -> str | None:
        if block is None:
            return None
        if block.champion_sid and block.effect_id:
            blocked_by.add((block.champion_sid, block.effect_id))
        return block.log

    # Resolution layer: pre_resolution_protection
    def target_effect_block(
        *,
        entry_target: PlayerState | PetState,
        resolved_target: PlayerState | PetState,
        ability: Dict[str, Any],
        entry: Dict[str, Any],
        effect: Dict[str, Any],
    ) -> EffectBlock | None:
        if single_target_miss_active(entry_target, ability) and is_harmful_target_effect_entry(entry):
            return block_from_flag(entry_target, "incoming_single_target_miss", single_target_miss_log())
        return harmful_effect_block(
            entry_target,
            effect,
            recipient=resolved_target,
            needs_visible_target=target_effect_requires_visible_target(ability, entry),
        )

    def record_pet_action(actor_sid: str, pet: PetState) -> None:
        turn_ctx.pet_actions.setdefault(actor_sid, []).append(pet)

    def record_landing(actor_sid: str, recipient: PlayerState | PetState) -> None:
        turn_ctx.landings.setdefault(actor_sid, []).append(recipient)

    def resolve_effect_application(
        actor_sid: str,
        actor: PlayerState,
        target: PlayerState | PetState,
        ability_id: str,
        ability: Dict[str, Any],
        log_parts: list[str],
        *,
        pre_log_parts: list[str] | None = None,
        extra_log_parts: list[str] | None = None,
        pre_applied_cues: dict[str, str] | None = None,
        skip_primary_target: bool = False,
        apply_entries: bool = True,
        apply_defensive_effect_template: bool = False,
        has_damage: bool = False,
        has_target_effects: bool = False,
        include_non_damaging_summon: bool = False,
        allow_summon_with_target_effects: bool = False,
        set_cooldown_on_summon: bool = True,
        return_on_summon_error: bool = True,
    ) -> Dict[str, Any] | None:
        def land_effect(**kwargs) -> str | None:
            blocked_log = record_block(target_effect_block(**kwargs))
            if not blocked_log:
                record_landing(actor_sid, kwargs["resolved_target"])
            return blocked_log

        return _resolve_effect_application_stage(
            dispels=turn_ctx.dispels,
            actor_sid=actor_sid,
            actor=actor,
            target=target,
            ability_id=ability_id,
            ability=ability,
            log_parts=log_parts,
            match=match,
            rng=r,
            set_cooldown=set_cooldown,
            resolve_target_resolution=resolve_target_resolution,
            resolve_target_effect_pre_resolution_protection=land_effect,
            is_harmful_target_effect_entry=is_harmful_target_effect_entry,
            ability_target_mode=ability_target_mode,
            pre_log_parts=pre_log_parts,
            extra_log_parts=extra_log_parts,
            pre_applied_cues=pre_applied_cues,
            skip_primary_target=skip_primary_target,
            apply_entries=apply_entries,
            apply_defensive_effect_template=apply_defensive_effect_template,
            has_damage=has_damage,
            has_target_effects=has_target_effects,
            include_non_damaging_summon=include_non_damaging_summon,
            allow_summon_with_target_effects=allow_summon_with_target_effects,
            set_cooldown_on_summon=set_cooldown_on_summon,
            return_on_summon_error=return_on_summon_error,
            summon_pet_from_template=summon_pet_from_template,
            record_pet_action=partial(record_pet_action, actor_sid),
        )

    def apply_hp_sacrifice_absorb(
        actor: PlayerState,
        ability: Dict[str, Any],
        log_parts: list[str],
    ) -> None:
        hp_sacrifice = ability.get("hp_sacrifice") or {}
        absorb_from_sacrifice = ability.get("grant_absorb_from_sacrifice") or {}
        if not hp_sacrifice or not absorb_from_sacrifice:
            return

        pct = float(hp_sacrifice.get("pct", 0) or 0)
        if pct <= 0:
            return

        min_hp_leave = max(0, int(hp_sacrifice.get("min_hp_leave", 0) or 0))
        # Uses current HP so sacrifice scales with the actor's present health pool.
        base_hp_for_sacrifice = max(0, int(actor.res.hp))
        desired_sacrifice = max(0, int(base_hp_for_sacrifice * pct))
        sacrificed_hp = apply_player_hp_sacrifice(
            actor,
            desired_sacrifice,
            minimum_hp_remaining=min_hp_leave,
        )

        mult = float(absorb_from_sacrifice.get("mult", 0) or 0)
        absorb_value = max(0, int(sacrificed_hp * mult))
        effect_id = absorb_from_sacrifice.get("effect_id")
        duration = absorb_from_sacrifice.get("duration")

        if effect_id:
            overrides = {}
            if duration is not None:
                overrides["duration"] = int(duration)
            apply_effect_by_id(actor, effect_id, overrides=overrides or None)
            if absorb_value > 0:
                add_absorb(
                    actor,
                    absorb_value,
                    source_name=ability.get("name") or "Shield",
                    effect_id=effect_id,
                )
        elif absorb_value > 0:
            add_absorb(
                actor,
                absorb_value,
                source_name=ability.get("name") or "Shield",
            )

        source_name = ability.get("name") or "ability"
        log_parts.append(
            f"{participant_ref(actor.sid)} sacrifices {sacrificed_hp} HP{resource_cue(actor, hp=-sacrificed_hp)} "
            f"and gains {absorb_value} absorb{resource_cue(actor, effect_id)} from {source_name}."
            + status_cue(actor, effect_id)
        )

    def is_offensive_action(ability: Dict[str, Any]) -> bool:
        if "pass" in (ability.get("tags") or []):
            return False
        has_damage = any(value for value in (ability.get("dice"), ability.get("scaling"), ability.get("flat_damage")))
        has_target_effects = bool(ability.get("target_effects"))
        return has_damage or has_target_effects

    def should_miss_due_to_stealth(
        attacker: PlayerState,
        target: PlayerState | PetState,
        ability: Dict[str, Any] | None,
        stealth_snapshot: Dict[str, bool],
    ) -> bool:
        if not ability:
            return False
        is_aoe = is_aoe_ability(ability) or not ability.get("requires_target", True)
        if is_aoe:
            return False
        return bool(stealth_snapshot.get(target.sid, False) or is_stealthed(target))

    def target_effect_requires_visible_target(ability: Dict[str, Any], entry: Dict[str, Any]) -> bool:
        if not is_single_target_ability(ability):
            return False
        effect_id = entry.get("id")
        if not effect_id:
            return False
        effect = build_effect(effect_id, overrides=entry.get("overrides"))
        flags = effect.get("flags", {}) or {}
        if flags.get("stunned"):
            return True
        reason = effect.get("cant_act_reason")
        return reason in {"stunned", "feared", "frozen"}

    def can_evasion_force_miss(ability: Dict[str, Any], has_damage: bool) -> bool:
        if not has_damage:
            return False
        school = normalize_school(ability.get("school") or ability.get("damage_type") or "physical") or "physical"
        return (
            school == "physical"
            and not is_aoe_ability(ability)
            and is_single_target_ability(ability)
        )

    def is_harmful_target_effect_entry(entry: Dict[str, Any]) -> bool:
        effect_id = entry.get("id")
        return bool(effect_id) and is_harmful_effect(build_effect(effect_id, overrides=entry.get("overrides")))

    def is_harmful_single_target_action(ability: Dict[str, Any]) -> bool:
        if not is_single_target_ability(ability):
            return False
        if any(value for value in (ability.get("dice"), ability.get("scaling"), ability.get("flat_damage"))):
            return True
        dot_id = (ability.get("dot") or {}).get("id")
        if dot_id:
            dot_effect = build_effect(dot_id)
            if dot_effect and (
                is_magical_harmful_effect(dot_effect)
                or dot_effect.get("harmful")
                or dot_effect.get("type") == "dot"
            ):
                return True
        return any(is_harmful_target_effect_entry(entry) for entry in (ability.get("target_effects") or []))

    def single_target_miss_active(target: PlayerState, ability: Dict[str, Any]) -> bool:
        return has_flag(target, "incoming_single_target_miss") and is_harmful_single_target_action(ability)

    def single_target_miss_log() -> str:
        return EVADED_MISS_LOG

    def mark_committed_on_hit_rider(target_sid: str, effect_id: str) -> None:
        if not effect_id:
            return
        if target_sid not in turn_ctx.committed_action_sids:
            return
        turn_ctx.committed_action_protected_effect_ids.setdefault(target_sid, set()).add(effect_id)

    def cant_act_reason_ignoring_committed_on_hit_riders(target_sid: str, target: PlayerState | PetState, *, ignore_reason: str | None = None) -> str | None:
        protected_ids = turn_ctx.committed_action_protected_effect_ids.get(target_sid, set())
        reason_priority = {"stunned": 0, "frozen": 1, "feared": 2, "terrified": 3}
        best: tuple[int, str] | None = None
        for effect in target.effects or []:
            effect_id = effect.get("id")
            if effect_id in protected_ids:
                continue
            flags = effect.get("flags", {}) or {}
            reason = effect.get("cant_act_reason")
            if reason and reason == ignore_reason:
                continue
            if not reason and flags.get("stunned"):
                reason = "stunned"
            if not reason:
                continue
            priority = reason_priority.get(reason, len(reason_priority))
            if best is None or priority < best[0]:
                best = (priority, str(reason))
        return best[1] if best else None

    def cannot_act_ignoring_committed_on_hit_riders(target_sid: str, target: PlayerState | PetState) -> bool:
        if has_flag(target, "cycloned"):
            return True
        return cant_act_reason_ignoring_committed_on_hit_riders(target_sid, target) is not None

    def hostile_cast_miss_log(actor: PlayerState, ability: Dict[str, Any]) -> str | None:
        """Why an effect on the actor, such as Earth Shock or Typhoon, makes this cast miss, or None."""
        return forced_miss_reason(
            actor,
            single_target=is_harmful_single_target_action(ability),
            ignored_ids=turn_ctx.committed_action_protected_effect_ids.get(actor.sid, ()),
        )

    def _normalized_hunter_pet_memory_entry(memory_value: Any) -> dict[str, int]:
        if isinstance(memory_value, dict):
            hp_value = max(0, int(memory_value.get("hp", 0) or 0))
            return {
                "hp": hp_value,
                "mp": max(0, int(memory_value.get("mp", 0) or 0)),
                "energy": max(0, int(memory_value.get("energy", 0) or 0)),
                "rage": max(0, int(memory_value.get("rage", 0) or 0)),
            }
        hp_value = max(0, int(memory_value or 0))
        return {"hp": hp_value, "mp": 0, "energy": 0, "rage": 0}

    def dismiss_pet(actor: PlayerState, pet_id: str, *, remember: bool = False) -> str:
        """Send a pet away. The returned cue goes on the text that says so."""
        pet = (actor.pets or {}).get(pet_id)
        if not pet:
            return ""
        template = PETS.get(pet.template_id, {})
        if remember and template.get("persistent_owner_memory"):
            actor.hunter_pet_memory[pet.template_id] = {
                "hp": max(0, int(pet.hp)),
                "mp": max(0, int(getattr(pet, "mp", 0) or 0)),
                "energy": max(0, int(getattr(pet, "energy", 0) or 0)),
                "rage": max(0, int(getattr(pet, "rage", 0) or 0)),
            }
        if actor.active_pet_id == pet_id:
            actor.active_pet_id = None
        del actor.pets[pet_id]
        return pet_gone_cue(pet)

    def handle_pet_defeat(
        owner: PlayerState,
        pet: PetState,
        *,
        log: list[str] | None,
    ) -> str:
        """Remove a fallen pet. Without a ``log``, the returned cue goes on the caller's own text."""
        original_id = pet.original_template_id or pet.template_id
        template = PETS.get(original_id, {})
        if template.get("permanent_death"):
            owner.dead_hunter_pets[original_id] = True
            owner.hunter_pet_memory[original_id] = {"hp": 0, "mp": 0, "energy": 0, "rage": 0}
        if owner.active_pet_id == pet.id:
            owner.active_pet_id = None
        if pet.id in owner.pets:
            del owner.pets[pet.id]
        cue = pet_gone_cue(pet)
        if log is None:
            return cue
        log.append(f"{_entity_log_label(pet)} dies." + cue)
        return ""

    def sacrifice_pet(
        actor: PlayerState, ability_id: str, ability: Dict[str, Any], log_parts: list[str], challenger_mode: str | None
    ) -> None:
        """Use up the caster's pet and heal them for its current HP, then gain a resource for the HP healed."""
        pet = pet_to_sacrifice(actor, ability)
        if pet is None:
            return
        spec = ability["sacrifice_pet"]
        sacrificed = pet.hp
        cue = handle_pet_defeat(actor, pet, log=None)
        record_pet_action(actor.sid, pet)
        log_parts[0] = continue_cast_line(log_parts[0], ability, spec["log"].replace("{pet}", pet.name) + cue)
        healing_result = resolve_current_player_produced_healing(
            actor, actor, sacrificed, source_name=ability["name"], source_id=ability_id
        )
        if healing_result.get("twisted_by_mindgames"):
            log_parts.append(str(healing_result.get("log") or ""))
            return
        healed = int(healing_result.get("healing_gained", 0) or 0)
        # Credited here, because a cast that misses returns no healing of its own.
        totals = combat_totals_entry(match.combat_totals, actor.sid)
        totals["healing"] += healed
        totals["overhealing"] += int(healing_result.get("overhealing", 0) or 0)
        resource = spec["resource_gain"]
        gained = grant_resource(actor, resource, healed, challenger_mode=challenger_mode)
        log_parts.append(
            f"Heals {healed} HP{healing_result.get('resource_cue', '')}{resource_cue(actor, **{resource: gained})}."
        )

    def summon_pet_from_template(actor: PlayerState, template_id: str) -> tuple[PetState | None, bool, str | None, str]:
        """Call or refresh a pet. Return it, whether it was refreshed, an error, and the cue for the text."""
        template = PETS.get(template_id, {})
        max_count = int(template.get("max_count", 1) or 1)
        existing_ids = [pid for pid, pet in (actor.pets or {}).items() if pet.template_id == template_id]
        if existing_ids and max_count <= 1:
            existing = actor.pets[existing_ids[0]]
            before = {key: getattr(existing, key) for key in ("mp", "energy", "rage")}
            resources = template.get("resources", {}) or {}
            existing.hp_max = int(resources.get("hp", template.get("hp", existing.hp_max)) or existing.hp_max)
            existing.mp_max = int(resources.get("mp", template.get("mana", existing.mp_max)) or 0)
            existing.mp = existing.mp_max
            existing.energy_max = int(resources.get("energy", 0) or 0)
            existing.energy = existing.energy_max
            existing.rage_max = int(resources.get("rage", 0) or 0)
            existing.rage = 0
            existing.stats = {k: int(v or 0) for k, v in ((template.get("stats", {}) or {}).items())}
            duration = template.get("duration")
            existing.duration = int(duration) if duration is not None else None
            existing.name = template.get("name", existing.name)
            existing.entity_type = template.get("entity_type", existing.entity_type)
            existing.action_state = "ready"
            actor.active_pet_id = existing.id
            return existing, True, None, pet_changed_cue(
                existing, **{key: getattr(existing, key) - value for key, value in before.items()}
            )

        summon_group = template.get("summon_group")
        if error := fallen_pet_error(actor, template_id):
            return None, False, error, ""

        cue = ""
        if summon_group:
            for pet_id, pet in list((actor.pets or {}).items()):
                active_template = PETS.get(pet.template_id, {})
                if pet_id == actor.active_pet_id and active_template.get("summon_group") == summon_group:
                    cue += dismiss_pet(actor, pet_id, remember=True)

        owner_idx = match.players.index(actor.sid) + 1
        if template_id == "imp":
            next_idx = 1
            while f"p{owner_idx}_imp_{next_idx}" in actor.pets:
                next_idx += 1
            pet_id = f"p{owner_idx}_imp_{next_idx}"
        else:
            suffix = template_id.replace("-", "_")
            pet_id = f"p{owner_idx}_{suffix}"
            if pet_id in actor.pets:
                next_idx = 2
                while f"{pet_id}_{next_idx}" in actor.pets:
                    next_idx += 1
                pet_id = f"{pet_id}_{next_idx}"

        duration = template.get("duration")
        resources = template.get("resources", {}) or {}
        hp_max = int(resources.get("hp", template.get("hp", 1)) or 1)
        mp_max = int(resources.get("mp", template.get("mana", 0)) or 0)
        energy_max = int(resources.get("energy", 0) or 0)
        rage_max = int(resources.get("rage", 0) or 0)
        remembered = _normalized_hunter_pet_memory_entry(actor.hunter_pet_memory.get(template_id))
        summon_hp = hp_max
        summon_mp = mp_max
        summon_energy = energy_max
        summon_rage = 0
        if template.get("persistent_owner_memory") and template_id in actor.hunter_pet_memory:
            remembered_hp = int(remembered.get("hp", 0) or 0)
            summon_hp = hp_max if remembered_hp <= 0 else min(hp_max, remembered_hp)
            summon_mp = min(mp_max, max(0, int(remembered.get("mp", 0) or 0)))
            summon_energy = min(energy_max, max(0, int(remembered.get("energy", 0) or 0)))
            summon_rage = min(rage_max, max(0, int(remembered.get("rage", 0) or 0)))
        summoned = PetState(
            id=pet_id,
            template_id=template_id,
            name=template.get("name", template_id.title()),
            owner_sid=actor.sid,
            hp=summon_hp,
            hp_max=hp_max,
            mp=summon_mp,
            mp_max=mp_max,
            energy=summon_energy,
            energy_max=energy_max,
            rage=summon_rage,
            rage_max=rage_max,
            stats={k: int(v or 0) for k, v in ((template.get("stats", {}) or {}).items())},
            effects=[],
            duration=int(duration) if duration is not None else None,
            entity_type=template.get("entity_type"),
        )
        actor.pets[summoned.id] = summoned
        if summon_group:
            actor.active_pet_id = summoned.id
        return summoned, False, None, cue + pet_called_cue(summoned)

    # Resolution layer: pre_resolution_protection
    def resolve_target_pre_resolution_protection_stage(
        attacker: PlayerState,
        target: PlayerState | PetState,
        ability: Dict[str, Any],
        *,
        stealth_snapshot: Dict[str, bool],
        include_untargetable: bool,
        include_single_target_miss: bool,
        include_immune_all: bool,
    ) -> EffectBlock | None:
        if should_miss_due_to_stealth(attacker, target, ability, stealth_snapshot):
            return block_from_flag(target, "stealthed", "Target is stealthed — Miss!")
        is_aoe = is_aoe_ability(ability)
        if include_untargetable and has_flag(target, "untargetable") and not is_aoe:
            return block_from_flag(target, "untargetable", untargetable_miss_log(target))
        if include_single_target_miss and single_target_miss_active(target, ability):
            return block_from_flag(target, "incoming_single_target_miss", single_target_miss_log())
        if include_immune_all and is_immune_all(target):
            return block_from_flag(target, "immune_all")
        return None

    # Resolution layer: pre_resolution_protection
    def resolve_action_pre_resolution_protection(
        attacker: PlayerState,
        target: PlayerState | PetState,
        ability: Dict[str, Any],
        *,
        stealth_snapshot: Dict[str, bool],
    ) -> tuple[bool, str | None]:
        block = resolve_target_pre_resolution_protection_stage(
            attacker,
            target,
            ability,
            stealth_snapshot=stealth_snapshot,
            include_untargetable=False,
            include_single_target_miss=False,
            include_immune_all=False,
        )
        return bool(block), record_block(block)

    # Resolution layer: pre_resolution_protection
    def resolve_player_damage_pre_resolution_protection(
        target_entity: PlayerState,
        *,
        damage_school: str,
        log: list[str],
    ) -> bool:
        if is_immune_all(target_entity):
            return True
        if has_flag(target_entity, "cycloned"):
            log.append(f"{participant_ref(target_entity.sid)} is cycloned and takes no damage.")
            return True
        # A secondary hit may already be mitigated, but its own school still matters.
        if damage_school == "physical":
            immunity = damage_immunity_source(target_entity, "physical")
            if immunity:
                log.append(immunity_log(immunity))
                return True
        if damage_school == "magical" and has_flag(target_entity, "immune_magic"):
            source_name = flag_source_name(target_entity, "immune_magic")
            log.append(f"{participant_ref(target_entity.sid)} is immune to magical harm under {source_name}.")
            return True
        return False

    # Resolution layer: hit_resolution
    def resolve_action_hit_resolution(
        target: PlayerState | PetState,
        ability: Dict[str, Any],
        *,
        has_damage: bool,
        is_aoe: bool,
    ) -> tuple[bool, str | None, bool, str | None]:
        aoe_untargetable, aoe_untargetable_log = aoe_untargetable_resolution(target)
        result = resolve_hit_resolution_stage(
            has_aoe_untargetable=aoe_untargetable,
            aoe_untargetable_log=aoe_untargetable_log,
            is_aoe=is_aoe,
            single_target_miss_active=(not is_aoe and single_target_miss_active(target, ability)),
            single_target_miss_log=single_target_miss_log(),
            has_evade_all=has_flag(target, "evade_all"),
            evasion_forces_miss=can_evasion_force_miss(ability, has_damage),
            untargetable_miss_log=untargetable_miss_log(target),
        )
        return result.missed, result.miss_log, result.skip_aoe_champion, result.aoe_immune_log

    def grant_flat_resource_gain(
        actor: PlayerState, ability: Dict[str, Any], log_parts: list[str], challenger_mode: str | None
    ) -> None:
        """Grant the ``resource_gain`` of a cast without damage, in a sentence of its own."""
        for resource, amount in ability.get("resource_gain", {}).items():
            gained = grant_resource(actor, resource, amount, challenger_mode=challenger_mode)
            if gained > 0:
                verb = "Restores" if resource in ("mp", "energy") else "Generates"
                log_parts.append(f"{verb} {gained} {resource_log_name(resource)}."
                                 + resource_cue(actor, **{resource: gained}))

    def resolve_action(actor_sid: str, target_sid: str, action: Dict[str, Any]) -> ActionResult:
        selection = resolve_action_selection_modifiers(turn_ctx, actor_sid, target_sid, action)
        if selection.get("resolved"):
            return {
                "damage": int(selection.get("damage", 0) or 0),
                "healing": int(selection.get("healing", 0) or 0),
                "log": str(selection.get("log") or ""),
            }

        actor = selection["actor"]
        target = selection["target"]
        ability_id = selection["ability_id"]
        ability = selection["ability"]
        weapon_id = selection["weapon_id"]

        weapon_name = ITEMS.get(weapon_id, {}).get("name", "their bare hands")

        committed_hit = turn_ctx.immediate_contexts[actor_sid].get("committed_hit")
        if committed_hit:
            ability = {**ability, "target_effects": []}
        elif cannot_act_ignoring_committed_on_hit_riders(actor_sid, actor):
            through = ability.get("cast_through")
            reason = cant_act_reason_ignoring_committed_on_hit_riders(actor_sid, actor, ignore_reason=through)
            denied = bool(reason) if through else not can_cast_while_crowd_control(ability, actor, reason=reason)
            if denied:
                # The command was only out early for a guard that goes before actions.
                actor.pending_pet_command = None
                if has_flag(actor, "cycloned"):
                    reason_text = "is cycloned and cannot act"
                elif reason:
                    reason_text = f"is {reason} and cannot act"
                else:
                    reason_text = "cannot act"
                return {
                    "damage": 0,
                    "healing": 0,
                    "log": f"{participant_ref(actor_sid)} tries to use {ability['name']} but {reason_text}.",
                }

        if attack_disabled(actor, ability):
            return {
                "damage": 0,
                "healing": 0,
                "log": f"{participant_ref(actor_sid)} cannot attack while {flag_source_name(actor, 'disable_attacks')} is active.",
            }

        log_parts = [f"{participant_ref(actor_sid)} uses {weapon_name} to cast {ability['name']}."]
        extra_logs: list[Any] = []
        pre_log_parts: list[str] = []

        has_target_effects = bool(ability.get("target_effects"))
        is_aoe = is_aoe_ability(ability)
        if "pass" in (ability.get("tags") or []):
            set_cooldown(actor, ability_id, ability)
            log_parts.append("Passes the turn.")
            return {"damage": 0, "healing": 0, "log": " ".join(log_parts), "pre_logs": pre_log_parts}

        was_stealthed = has_effect(actor, "stealth")
        offensive_action = is_offensive_action(ability)
        action_challenger_mode = turn_ctx.challenger_mode_by_sid.get(actor_sid)
        action_passive_damage_multiplier = damage_multiplier_from_passives(
            actor,
            challenger_mode=action_challenger_mode,
            hp_pct=hp_share(actor, turn_ctx.hp_pct_by_sid),
        )
        # Ticks keep the offense of the cast that started them, so read it once, now.
        damage_school_key = ability_damage_school(ability)
        dot_damage_multiplier = action_passive_damage_multiplier * outgoing_damage_multiplier(
            actor, damage_school_key, periodic=True
        )
        # Special-case player-produced damage branches may return before the
        # generic ActionResult path, so capture the producer state once here.
        mindgames_flip_damage = bool(has_effect(actor, "mindgames"))

        log_parts[0] += pay_for_cast(actor, ability_id, ability, action_challenger_mode)
        if ability.get("cast_log"):
            log_parts.append(ability["cast_log"])
        clarity_consumed = _consume_clarity_of_mind_on_cast(actor, ability_id)
        # The stack is already spent by the committed cast, so the log belongs
        # here — it must survive an ordinary miss or an immune target too.
        if clarity_consumed:
            log_parts.append("Empowered by Clarity of Mind!" + status_cue(actor, CLARITY_OF_MIND_EFFECT_ID))

        # The pet is a price, so the heal comes before anything can stop the hit.
        if ability.get("sacrifice_pet"):
            sacrifice_pet(actor, ability_id, ability, log_parts, action_challenger_mode)

        extra_logs: list[Any] = []
        dice_data = ability.get("dice")
        scaling = ability.get("scaling", {}) or {}
        flat_damage = ability.get("flat_damage")
        stealth_bonus = ability.get("stealth_bonus") if was_stealthed else None
        if stealth_bonus:
            dice_data = stealth_bonus.get("dice", dice_data)
            scaling = stealth_bonus.get("scaling", scaling)
            flat_damage = stealth_bonus.get("flat_damage", flat_damage)
            stealth_log = stealth_bonus.get("log")
            if stealth_log:
                log_parts.append(stealth_log)

        has_damage = any(value for value in (dice_data, scaling, flat_damage))
        has_direct_damage = ability_has_direct_damage(ability)
        next_offense_empowerments: tuple[
            NextOffenseEmpowermentSnapshot, ...
        ] = ()
        next_offense_multiplier = 1.0
        if offensive_action and has_direct_damage:
            next_offense_empowerments = snapshot_next_offense_empowerments(actor)
            next_offense_multiplier = combined_next_offense_multiplier(
                next_offense_empowerments
            )
            consume_next_offense_empowerments(
                actor,
                next_offense_empowerments,
            )
            log_parts.extend(
                snapshot.log + status_cue(actor, snapshot.effect_id) for snapshot in next_offense_empowerments
            )
        consumes_onslaught = _is_rage_spending_damaging_ability(ability, has_damage)
        onslaught_stacks = 0
        if consumes_onslaught and has_effect(actor, "onslaught"):
            onslaught_effect = get_effect(actor, "onslaught")
            if onslaught_effect:
                onslaught_stacks = effect_stack_count(onslaught_effect)
        # Every remaining path for a rage-spending damaging ability consumes the
        # snapshotted stacks — the pre-resolution protection return, the
        # hit-resolution miss return, and the end-of-cast removal — so the log
        # is emitted once here, alongside the snapshot that drives all three.
        if consumes_onslaught and onslaught_stacks > 0:
            onslaught_index = len(log_parts)
            stack_label = "stack" if onslaught_stacks == 1 else "stacks"
            log_parts.append(
                f"Empowered by Onslaught ({onslaught_stacks} {stack_label})!"
            )
        active_empowerment = commit_ability_empowerment(actor, ability, log_parts)
        # One decision for all hostile parts. Direct hits still roll their dice
        # before the accuracy stage, while self effects and cast costs continue.
        forced_miss_log = committed_hit["forced_miss"] if committed_hit else hostile_cast_miss_log(actor, ability)
        aoe_skip_champion = False
        aoe_prefix_length = 0
        # Hit resolution captures only the champion-facing suffix; the override
        # that replaces the whole action log is assembled later so it cannot
        # freeze a log snapshot taken before the cast-level empowerment lines.
        aoe_champion_log_suffix: str | None = None

        if has_damage or has_target_effects or ability.get("dot"):
            if committed_hit:
                miss_log = committed_hit["miss"]
                missed = miss_log is not None
            else:
                missed, miss_log = resolve_action_pre_resolution_protection(
                    actor, target, ability, stealth_snapshot=turn_ctx.stealth_targeting,
                )
                if not missed:
                    missed, miss_log, aoe_skip_champion, aoe_immune_log = resolve_action_hit_resolution(
                        target, ability, has_damage=has_damage, is_aoe=is_aoe,
                    )
                    if aoe_skip_champion:
                        aoe_champion_log_suffix = aoe_immune_log or untargetable_miss_log(target)
                if not missed and not has_direct_damage:
                    # A hit misses at the accuracy stage, after its die is rolled. A pure DoT never gets there.
                    miss_log = forced_miss_log
                    missed = miss_log is not None
            if missed:
                log_parts.append(miss_log or "Miss!")
                set_cooldown(actor, ability_id, ability)
                if ability.get("consume_effect"):
                    remove_effect(actor, ability["consume_effect"])
                    log_parts[0] += status_cue(actor, ability["consume_effect"])
                if offensive_action and turn_ctx.stealth_start_at_turn_begin.get(actor_sid, False):
                    remove_stealth(actor)
                    log_parts[0] += status_cue(actor, "stealth")
                if consumes_onslaught and onslaught_stacks > 0:
                    remove_effect(actor, "onslaught")
                    log_parts[onslaught_index] += status_cue(actor, "onslaught")
                return {"damage": 0, "healing": 0, "log": " ".join(log_parts)}

        # Who the attack lands on: the champion, the pet guarding them, or nobody
        # when an area attack misses a blinked champion (pets caught in the area
        # take their own packets later). Everything "on hit" from here on reads
        # this. Dodges and hit chance stay with the champion who was aimed at.
        hit_recipient, _, _, _, redirect_log = resolve_target_resolution(
            target,
            target_label=target_sid,
            source_ability_name=ability["name"],
            allow_redirect=ability_target_mode(ability) != "aoe_enemy",
        )
        if aoe_skip_champion:
            hit_recipient = None
        guarded = isinstance(hit_recipient, PetState)
        # Challenger is player-only, so a guarding pet never borrows its owner's stance.
        target_challenger_mode = None if guarded else turn_ctx.challenger_mode_by_sid.get(target_sid)

        effect_application_result = resolve_effect_application(
            actor_sid,
            actor,
            target,
            ability_id,
            ability,
            log_parts,
            pre_log_parts=pre_log_parts,
            extra_log_parts=extra_logs,
            skip_primary_target=aoe_skip_champion,
            has_damage=has_damage,
            has_target_effects=has_target_effects,
            include_non_damaging_summon=True,
        )
        if effect_application_result is not None:
            return effect_application_result

        special_ability_result = resolve_special_ability_handler_stage(
            SpecialAbilityHandlerContext(
                actor_sid=actor_sid,
                target_sid=target_sid,
                actor=actor,
                target=target,
                ability_id=ability_id,
                ability=ability,
                log_parts=log_parts,
                pre_log_parts=pre_log_parts,
                extra_log_parts=extra_logs,
                turn_ctx=turn_ctx,
                rng=r,
                set_cooldown=set_cooldown,
                reset_cooldown=reset_cooldown,
                resolve_player_produced_healing=resolve_current_player_produced_healing,
                clarity_of_mind_consumed=clarity_consumed,
                hostile_miss_log=forced_miss_log,
            )
        )
        if special_ability_result is not None:
            return special_ability_result

        if ability_id == "astral_explosion":
            enemy = turn_ctx.match.state[target_sid]
            enemy_pet_ids = sorted((enemy.pets or {}).keys())
            enemy_pets = [enemy.pets[pet_id] for pet_id in enemy_pet_ids if enemy.pets.get(pet_id) and enemy.pets[pet_id].hp > 0]
            absorbed_pool = absorb_total(actor)
            consumed_absorb = 0
            breakdown = []
            if absorbed_pool > 0:
                _, consumed_absorb, breakdown = consume_absorbs(actor, absorbed_pool)
            detonation_cue = "".join(entry.get("resource_cue", "") for entry in breakdown)

            if forced_miss_log or not enemy_pets:
                log_parts[0] += detonation_cue + "".join(entry.get("status_cue", "") for entry in breakdown)
                log_parts.append(forced_miss_log or "No enemy pets are present.")
                set_cooldown(actor, ability_id, ability)
                return {"damage": 0, "healing": 0, "log": " ".join(log_parts), "ability_id": ability_id}

            if consumed_absorb <= 0:
                log_parts.append("No absorb is available to detonate.")
                set_cooldown(actor, ability_id, ability)
                return {"damage": 0, "healing": 0, "log": " ".join(log_parts), "ability_id": ability_id}

            split_count = len(enemy_pets)
            # Astral Explosion is fixed shield-conversion damage. The committed
            # pool is exactly the absorb consumed and ignores actor-owned
            # outgoing damage modifiers.
            outgoing_pool = consumed_absorb
            per_target = outgoing_pool // split_count
            remainder = outgoing_pool % split_count
            total_damage = 0
            for index, pet in enumerate(enemy_pets):
                incoming = per_target + (1 if index < remainder else 0)
                if incoming <= 0:
                    continue
                pet_label = f"{participant_ref(target_sid)}'s {pet.name}"
                damage_result = apply_damage(
                    actor,
                    pet,
                    incoming,
                    pet_label,
                    "Astral Explosion",
                    mindgames_flip_damage=mindgames_flip_damage,
                    damage_instances=[incoming],
                    school=ability["school"],
                    subschool=ability["subschool"],
                    allow_redirect=False,
                    resolve_non_player_mitigation=False,
                    source_kind=DAMAGE_SOURCE_DIRECT_ABILITY,
                    source_id=ability_id,
                )
                hp_damage = int(damage_result.get("hp_damage", 0) or 0)
                total_damage += hp_damage
                extra_logs.append(
                    f"Astral Explosion hits {pet_label} for "
                    f"{damage_phrase(incoming, damage_result)}{damage_result.get('resource_cue', '')}."
                    f"{mindgames_flip_suffix(damage_result)}"
                )
                if pet.hp <= 0:
                    handle_pet_defeat(enemy, pet, log=extra_logs)
            if total_damage > 0:
                totals = combat_totals_entry(match.combat_totals, actor_sid)
                totals["damage"] += total_damage
            set_cooldown(actor, ability_id, ability)
            log_parts.append(
                f"Detonates {consumed_absorb} absorb{detonation_cue} into nearby enemy pets."
                + "".join(entry.get("status_cue", "") for entry in breakdown)
            )
            return {
                "damage": 0,
                "healing": 0,
                "log": " ".join(log_parts),
                "ability_id": ability_id,
                "skip_direct_target_damage": True,
                "extra_logs": extra_logs,
            }

        if not has_direct_damage and (ability.get("dot") or ability.get("battlefield")):
            log_parts.extend(outgoing_damage_empowerment_logs(actor, damage_school_key, periodic=True))
            if was_stealthed and ability_target_mode(ability) == "aoe_enemy":
                remove_stealth(actor)
                log_parts[0] += status_cue(actor, "stealth")

        if ability.get("battlefield"):
            # Nobody is hit yet. The effect looks for targets at the end of each turn.
            field_data = ability["battlefield"]
            base = sum(
                base_damage(modify_stat(actor, stat, actor.stats.get(stat, 0)), scale, 0)
                for stat, scale in scaling.items()
            )
            start_battlefield_effect(
                actor, field_data["id"], duration=field_data["duration"],
                base=base, dice=dice_data["type"], multiplier=dot_damage_multiplier,
            )
            log_parts.append(field_data["log"] + status_cue(actor, field_data["id"]))
            set_cooldown(actor, ability_id, ability)
            return {"damage": 0, "healing": 0, "log": " ".join(log_parts), "ability_id": ability_id}

        if ability.get("dot") and not has_direct_damage:
            # The spell is only a DoT. It deals no packet of its own, so the
            # DoT is applied here instead of after a direct hit.
            dot_data = ability["dot"]
            dot_id = dot_data["id"]
            effect = build_effect(dot_id)
            formula = dot_data if "tick_damage" in dot_data else ability
            blocked_log = aoe_champion_log_suffix or record_block(
                harmful_effect_block(target, effect, recipient=hit_recipient)
            )
            recipients = [] if blocked_log else [hit_recipient]
            label = None
            if ability_target_mode(ability) == "aoe_enemy":
                # Check each living pet independently, even if the champion got away.
                pets = {
                    pid: name for pid, name in living_pet_labels(target).items()
                    if not harmful_effect_block(target.pets[pid], effect)
                }
                recipients.extend(target.pets[pid] for pid in pets)
                label = ", ".join(pets.values()) if blocked_log else "enemies"

            if recipients:
                cues = []
                all_refreshed = True
                for recipient in recipients:
                    record_landing(actor_sid, recipient)
                    tick_damage = dot_tick_damage(actor, formula, r, dot_damage_multiplier)
                    refreshed = apply_ability_dot(recipient, ability, tick_damage=tick_damage, source_sid=actor.sid)
                    all_refreshed = all_refreshed and refreshed
                    cues.append(status_cue(recipient, dot_id))
                verb = "refreshes" if all_refreshed else "applies"
                text = dot_data.get("log") or f"{verb} {effect_name(dot_id)}."
                log_parts.append(dot_log_text(text, actor.sid, recipients[0], label) + "".join(cues))
                if ability.get("consume_effect"):
                    remove_effect(actor, ability["consume_effect"])
                    log_parts[0] += status_cue(actor, ability["consume_effect"])
            if blocked_log:
                log_parts.append(blocked_log)
            set_cooldown(actor, ability_id, ability)
            return {"damage": 0, "healing": 0, "log": " ".join(log_parts), "ability_id": ability_id,
                    "redirect_log": redirect_log if recipients else None}

        if ability_id == "penance_self":
            intellect = modify_stat(actor, "int", actor.stats.get("int", 0))
            healing = 0
            overhealing = 0
            for hit_index in range(1, 4):
                roll_power = roll("d4", r)
                heal_value, critical = roll_critical_heal(actor, base_damage(intellect, 0.4, roll_power), ability, r)
                heal_value = _apply_clarity_of_mind_bonus(heal_value, clarity_consumed)
                healing_result = resolve_current_player_produced_healing(
                    actor,
                    actor,
                    heal_value,
                    source_name="Penance (Self)",
                    source_id=ability_id,
                    critical=critical,
                )
                prefix = f"Hit {hit_index}: " + ("Critical heal! " if critical else "")
                gained = int(healing_result.get("healing_gained", 0) or 0)
                healing += gained
                overhealing += int(
                    healing_result.get("overhealing", 0) or 0
                )
                if healing_result.get("twisted_by_mindgames"):
                    log_parts.append(
                        f"{prefix}{healing_result.get('log') or ''}"
                    )
                else:
                    log_parts.append(f"{prefix}Restores {gained} HP{healing_result.get('resource_cue', '')}.")
            set_cooldown(actor, ability_id, ability)
            return {"damage": 0, "healing": healing, "overhealing": overhealing, "log": " ".join(log_parts), "ability_id": ability_id}

        apply_hp_sacrifice_absorb(actor, ability, log_parts)

        absorb_data = ability.get("absorb") or {}
        if absorb_data:
            absorb_scaling = absorb_data.get("scaling", {}) or {}
            absorb_dice = absorb_data.get("dice") or {}
            absorb_roll = 0
            if absorb_dice.get("type"):
                absorb_roll = roll(absorb_dice["type"], r)
            absorb_value = int(absorb_data.get("flat", 0) or 0)
            if "atk" in absorb_scaling:
                absorb_value += base_damage(
                    modify_stat(actor, "atk", actor.stats.get("atk", 0)),
                    absorb_scaling["atk"],
                    absorb_roll,
                )
            elif "int" in absorb_scaling:
                absorb_value += base_damage(
                    modify_stat(actor, "int", actor.stats.get("int", 0)),
                    absorb_scaling["int"],
                    absorb_roll,
                )
            absorb_value = max(0, int(absorb_value))
            if absorb_value > 0:
                absorb_effect_id = absorb_data.get("effect_id") or (ability.get("self_effects") or [{}])[0].get("id")
                add_absorb(
                    actor,
                    absorb_value,
                    source_name=absorb_data.get("source_name") or ability.get("name") or "Shield",
                    effect_id=absorb_effect_id,
                )
            log_parts.append(f"{ability.get('name', 'Shield')} grants {absorb_value} absorb."
                             + (status_cue(actor, absorb_effect_id) if absorb_value > 0 else ""))
            set_cooldown(actor, ability_id, ability)
            if offensive_action and turn_ctx.stealth_start_at_turn_begin.get(actor_sid, False):
                remove_stealth(actor)
                log_parts[0] += status_cue(actor, "stealth")
            return {"damage": 0, "healing": 0, "log": " ".join(log_parts), "ability_id": ability_id}

        if not has_damage:
            grant_flat_resource_gain(actor, ability, log_parts, action_challenger_mode)
            _apply_cooldown_resets_on_cast(actor, ability, log_parts, reset_cooldown)
            set_cooldown(actor, ability_id, ability)
            if offensive_action and turn_ctx.stealth_start_at_turn_begin.get(actor_sid, False):
                remove_stealth(actor)
                log_parts[0] += status_cue(actor, "stealth")
            return {"damage": 0, "healing": 0, "log": " ".join(log_parts), "extra_logs": extra_logs}

        # Calculate base damage using appropriate stat
        ability_school = normalize_school(ability.get("school") or ability.get("damage_type") or "physical") or "physical"
        ability_subschool = ability.get("subschool") if ability_school == "magical" else None
        hits = int(ability.get("hits", 1) or 1)
        total_damage = 0
        passive_bonus_damage_total = 0
        aoe_incoming_damage = 0
        aoe_raw_damage = 0
        total_healing = 0
        total_overhealing = 0
        empower_multiplier = next_offense_multiplier
        outgoing_mult = outgoing_damage_multiplier(actor, damage_school_key) * (1.0 + (0.04 * onslaught_stacks))
        if clarity_consumed and ability_id == "penance":
            outgoing_mult *= CLARITY_OF_MIND_MULTIPLIER
        miss_chance = float(ITEMS.get(weapon_id, {}).get("miss_chance", 0) or 0) if weapon_id else 0.0
        accuracy = hit_chance(
            modify_stat(actor, "acc", actor.stats.get("acc", 90)),
            modify_stat(target, "eva", target.stats.get("eva", 0)),
        )

        ability_hit_landed = False
        reported_immunity = None
        # One stack of Flame Dance empowers every hit of one Fire cast, however many stacks there are.
        flame_dance_ready = str(ability_subschool or "").lower() == "fire" and has_effect(actor, "flame_dance")
        on_hit_base_damage = 0
        per_hit_damage_values: list[int] = []
        per_hit_secondary_proc_base_values: list[int] = []
        first_damage_index = 0
        # Index the displayed damage placeholders, skipping misses and zeroes.
        critical_instances: set[int] = set()
        aoe_critical = False
        aoe_damage_instances: list[int] = []
        aoe_raw_damage_instances: list[int] = []
        death_doubled = ability_id == "death" and death_damage_doubled(target, turn_ctx.hp_pct_by_sid)
        conditional_bonus_pct = conditional_damage_bonus(
            ability, recipient=hit_recipient, from_stealth=was_stealthed,
            target_hp_share=hp_share(target, turn_ctx.hp_pct_by_sid),
        )
        # Broad outgoing-damage buffs (Avenging Wrath) identify themselves
        # generically from effect metadata; they are not consumed by the cast.
        log_parts.extend(outgoing_damage_empowerment_logs(actor, damage_school_key))
        # A skipped AoE champion shows only this prefix and its miss reason.
        # Keep the boundary so later consumption cues stay with their fragments.
        if aoe_champion_log_suffix:
            aoe_prefix_length = len(log_parts)
        is_aoe_enemy = ability_target_mode(ability) == "aoe_enemy"

        def outgoing(amount: int, multiplier: float) -> int:
            return resolve_damage_modification_stage(
                raw_damage=amount,
                passive_damage_multiplier=action_passive_damage_multiplier,
                empower_multiplier=multiplier,
                outgoing_multiplier=outgoing_mult,
                death_doubled=death_doubled,
                conditional_bonus_pct=conditional_bonus_pct,
            )

        def incoming(amount: int) -> int:
            return resolve_incoming_damage(
                amount, target, ability_school, subschool=ability_subschool,
                ignore_armor=bool(ability.get("ignore_armor") or ability.get("ignore_physical_reduction")),
                ignore_magic_resist=bool(ability.get("ignore_magic_resist")),
                challenger_mode=target_challenger_mode,
            )

        flame_dance_index = None
        for hit_index in range(1, hits + 1):
            prefix = f"Hit {hit_index}: " if hits > 1 else ""
            roll_power = 0
            if dice_data:
                roll_power = roll(dice_data["type"], r)
                log_parts.append(f"{prefix}Roll {dice_data['type']} = {roll_power}.")

            accuracy_resolution = resolve_accuracy_stage(
                rng=r,
                forced_miss_log=forced_miss_log,
                weapon_miss_chance=miss_chance,
                cannot_miss=is_aoe or bool(ability.get("cannot_miss")),
                accuracy=int(accuracy),
            )
            # Data-driven ability empowerment ("empowered_by" ability metadata),
            # reusing the per-cast snapshot taken before this loop.
            # RNG-order contract: the base die was already rolled above and
            # accuracy has already resolved, so the override die is rolled only
            # here, keeping the seeded base-roll -> accuracy -> override-roll
            # sequence unchanged. A miss used the charge up as well, so it also
            # rolls and shows the die of the empowered cast.
            dice_override = (active_empowerment or {}).get("dice_override") or {}
            if dice_override.get("type"):
                roll_power = roll(dice_override["type"], r)
                if dice_data:
                    # Replace the already-displayed base-roll log line so the
                    # combat log only shows the override die.
                    log_parts.pop()
                log_parts.append(f"{prefix}Roll {dice_override['type']} = {roll_power}.")
            if not accuracy_resolution.landed:
                # The roll already names the hit. Without one the miss does.
                shows_roll = bool(dice_data or dice_override.get("type"))
                log_parts.append(("" if shows_roll else prefix) + accuracy_resolution.miss_log)
                continue

            # Spend the stack before the on-hit effects, so Flame Shock can grant a new one even at the maximum.
            if flame_dance_ready and not ability_hit_landed:
                consume_effect_stack(actor, "flame_dance")
            ability_hit_landed = True

            raw = 0
            local_scaling = dict(scaling)
            scaling_override = (active_empowerment or {}).get("scaling_override")
            if scaling_override:
                local_scaling = dict(scaling_override)
            if flat_damage is not None:
                raw = int(flat_damage)
            elif "atk" in local_scaling:
                raw = base_damage(modify_stat(actor, "atk", actor.stats.get("atk", 0)), local_scaling["atk"], roll_power)
            elif "int" in local_scaling:
                raw = base_damage(modify_stat(actor, "int", actor.stats.get("int", 0)), local_scaling["int"], roll_power)
            if flame_dance_ready and raw > 0:
                raw = int(raw * 1.5)
                if flame_dance_index is None:
                    flame_dance_index = len(log_parts)
                log_parts.append(f"{prefix}Empowered by Flame Dance!")

            # Apply critical hit
            crit_chance = modify_stat(actor, "crit", actor.stats.get("crit", 0))
            did_crit = bool(ability.get("always_crit")) or (raw > 0 and r.randint(1, 100) <= crit_chance)
            if raw > 0 and did_crit:
                raw = int(raw * CRITICAL_MULTIPLIER)
                log_parts.append(f"{prefix}Critical hit!")

            # Resolution layer: damage_modification
            raw_for_hit = outgoing(raw, empower_multiplier)
            raw_for_secondary_proc = raw_for_hit if empower_multiplier == 1.0 else outgoing(raw, 1.0)
            if guarded:
                # Keep both bases raw until apply_damage resolves the final
                # recipient. Preview the guard only to gate on-hit effects.
                incoming_for_hit = raw_for_hit if resolve_incoming_damage(
                    raw_for_hit, hit_recipient, ability_school, subschool=ability_subschool
                ) else 0
                secondary_proc_base_without_next_offense = raw_for_secondary_proc
            else:
                incoming_for_hit = incoming(raw_for_hit)
                secondary_proc_base_without_next_offense = (
                    incoming_for_hit if raw_for_secondary_proc == raw_for_hit else incoming(raw_for_secondary_proc)
                )
                if is_aoe_enemy and raw_for_hit > 0:
                    # Pets receive the same outgoing packet, never the champion's reduction.
                    aoe_raw_damage += raw_for_hit
                    aoe_raw_damage_instances.append(raw_for_hit)
                    aoe_critical = hits == 1 and did_crit
                    if incoming_for_hit > 0:
                        aoe_incoming_damage += incoming_for_hit
                        aoe_damage_instances.append(incoming_for_hit)

            immunity = damage_immunity_source(hit_recipient or target, "physical" if ability_school == "physical" else "magic")
            if immunity is not None:
                reduced = 0
                on_hit_effects_allowed = False
                # Keep the outcome of each hit, naming the same protection once per cast.
                reason = "Immune!" if immunity is reported_immunity else immunity_log(immunity)
                log_parts.append(f"{prefix}{reason}")
                reported_immunity = immunity
            else:
                reduced = incoming_for_hit
                on_hit_effects_allowed = hit_recipient is not None
                if death_doubled and reduced > 0:
                    log_parts.append(f"{prefix}Damage Doubled!")
                if conditional_bonus_pct and reduced > 0:
                    log_parts.append(f"{prefix}Damage increased by {conditional_bonus_pct}%!")
                hit_log_index = len(log_parts)
                if reduced > 0:
                    if did_crit:
                        critical_instances.add(len(per_hit_damage_values))
                    first_damage_index = first_damage_index or len(log_parts)
                    log_parts.append(f"Deals __DMG_{len(per_hit_damage_values)}__ damage.")
                else:
                    packet = {"school": ability_school, "subschool": ability_subschool}
                    log_parts.append(f"Deals {damage_phrase(0, packet, critical=did_crit)}.")

            if reduced > 0 and on_hit_base_damage == 0:
                on_hit_base_damage = reduced
            if reduced > 0:
                per_hit_damage_values.append(reduced)
                per_hit_secondary_proc_base_values.append(
                    secondary_proc_base_without_next_offense
                )

            if on_hit_effects_allowed:
                effects_on_hit = ability.get("stealth_on_hit_effects") if was_stealthed else None
                if not effects_on_hit:
                    effects_on_hit = ability.get("on_hit_effects", [])
                for effect in effects_on_hit:
                    chance = float(effect.get("chance", 0) or 0)
                    if chance > 0 and r.random() <= chance:
                        effect_id = effect.get("id")
                        if not effect_id or not _can_reapply_effect(actor, effect_id):
                            continue
                        if effect.get("separate_log"):
                            did_grant = apply_effect_by_id(actor, effect_id)
                            if did_grant and effect.get("log"):
                                pre_log_parts.append(str(effect["log"]).replace("{actor}", participant_ref(actor_sid))
                                                     + status_cue(actor, effect_id))
                        else:
                            apply_effect_by_id(
                                actor,
                                effect_id,
                                log=pre_log_parts if effect.get("log") else None,
                                label=participant_ref(actor_sid),
                                log_message=str(effect.get("log")).replace("{actor}", participant_ref(actor_sid)) if effect.get("log") else None,
                            )
                for entry in ability.get("self_effects_on_hit", []) or []:
                    if entry.get("type") == "extend_effect":
                        _extend_running_effect(actor, entry, log_parts)
                        continue
                    if not entry.get("id"):
                        continue
                    chance = float(entry.get("chance", 1.0) or 1.0)
                    if r.random() > chance:
                        continue
                    if not _can_reapply_effect(actor, entry["id"]):
                        continue
                    did_grant = apply_effect_by_id(
                        actor,
                        entry["id"],
                        overrides={"duration": int(entry["duration"])} if entry.get("duration") is not None else None,
                    )
                    if did_grant and entry.get("log"):
                        pre_log_parts.append(str(entry["log"]).replace("{actor}", participant_ref(actor_sid))
                                             + status_cue(actor, entry["id"]))
                for entry in ability.get("target_effects_on_hit", []) or []:
                    effect_id = entry.get("id")
                    if not effect_id:
                        continue
                    chance = float(entry.get("chance", 1.0) or 1.0)
                    if r.random() > chance:
                        continue
                    # The hit may land where its effect cannot, so ask again.
                    if harmful_effect_block(target, build_effect(effect_id), recipient=hit_recipient):
                        continue
                    apply_effect_by_id(
                        hit_recipient,
                        effect_id,
                        overrides={
                            **({"duration": int(entry["duration"])} if entry.get("duration") is not None else {}),
                            "source_sid": actor.sid,
                            "source_ability_name": ability.get("name"),
                        },
                    )
                    if (
                        isinstance(hit_recipient, PlayerState)
                        and actor_sid in turn_ctx.committed_action_sids
                        and hit_recipient.sid in turn_ctx.committed_action_sids
                    ):
                        mark_committed_on_hit_rider(hit_recipient.sid, effect_id)
                    if entry.get("log"):
                        log_parts.append(str(entry["log"]) + status_cue(hit_recipient, effect_id))
                for gain in ability.get("on_hit_resource_gains", []) or []:
                    chance = float(gain.get("chance", 1.0) or 1.0)
                    if r.random() > chance:
                        continue
                    resource = gain.get("resource")
                    amount = int(gain.get("amount", 0) or 0)
                    if not resource or amount <= 0 or not hasattr(actor.res, resource):
                        continue
                    gained = grant_resource(actor, resource, amount, challenger_mode=action_challenger_mode)
                    if gained > 0 and gain.get("log"):
                        resource_log = {
                            "mp": f"restores {gained} mana.",
                            "energy": f"restores {gained} energy.",
                            "rage": f"generates {gained} rage.",
                            "runic_power": f"generates {gained} runic power.",
                        }.get(resource, str(gain["log"]))
                        log_parts.append(f"{prefix}{resource_log}" + resource_cue(actor, **{resource: gained}))
                    elif gained > 0:
                        # Without words of its own, the gain comes with the number of its hit.
                        log_parts[hit_log_index] += resource_cue(actor, **{resource: gained})
            heal_on_hit = int(ability.get("heal_on_hit", 0) or 0)
            heal_scaling = ability.get("heal_scaling", {}) or {}
            heal_dice = ability.get("heal_dice")
            history_pct = ability.get("heal_recent_damage_pct")
            if history_pct is not None:
                heal_on_hit = (sum(actor.last_two_turns_damage) * history_pct + 50) // 100
            elif heal_scaling or heal_dice:
                roll_power = 0
                if heal_dice:
                    roll_power = roll(heal_dice.get("type", "d0"), r)
                if "atk" in heal_scaling:
                    heal_on_hit = base_damage(
                        modify_stat(actor, "atk", actor.stats.get("atk", 0)),
                        heal_scaling["atk"],
                        roll_power,
                    )
                elif "int" in heal_scaling:
                    heal_on_hit = base_damage(
                        modify_stat(actor, "int", actor.stats.get("int", 0)),
                        heal_scaling["int"],
                        roll_power,
                    )
            heal_landed = on_hit_effects_allowed if history_pct is not None else reduced > 0
            if heal_landed and heal_on_hit > 0:
                heal_critical = False
                if history_pct is None:
                    heal_on_hit, heal_critical = roll_critical_heal(actor, heal_on_hit, ability, r)
                healing_result = resolve_current_player_produced_healing(
                    actor,
                    actor,
                    heal_on_hit,
                    source_name=str(ability.get("name") or "ability"),
                    source_id=ability_id,
                    critical=heal_critical,
                )
                heal_prefix = prefix + ("Critical heal! " if heal_critical else "")
                healed = int(healing_result.get("healing_gained", 0) or 0)
                total_healing += healed
                if healing_result.get("twisted_by_mindgames"):
                    log_parts.append(
                        f"{heal_prefix}{healing_result.get('log') or ''}"
                    )
                else:
                    total_overhealing += int(
                        healing_result.get("overhealing", 0) or 0
                    )
                    if history_pct is None or healed:
                        log_parts.append(f"{heal_prefix}Heals {healed} HP{healing_result.get('resource_cue', '')}.")

            total_damage += reduced

        if committed_hit:
            log_parts.extend(committed_hit["control_logs"])

        def queue_passive_damage_events(events: list[PassiveDamageEvent]) -> None:
            for event in events:
                incoming = int(event.get("raw_incoming", event.get("incoming", 0)) or 0)
                template = event.get("log_template")
                if incoming <= 0 or not template:
                    continue
                # raw_incoming means the producer supplied pre-mitigation damage that
                # must still go through target mitigation when the queued event is
                # applied. Otherwise incoming is already resolved and should only go
                # through absorb/HP application. A guarded hit has raw bases, so
                # strike-again built from them still needs mitigation as well.
                #
                # Producers tag their own source_kind (strike-again vs raw proc);
                # untagged legacy events default to on-hit proc damage inside
                # make_queued_damage_event(). Raw per-hit instances win over the
                # already-mitigated ones so multi-hit re-mitigation stays per-hit.
                extra_logs.append(
                    make_queued_damage_event(
                        source_name=ability.get("name", "attack"),
                        incoming=incoming,
                        requires_player_mitigation=guarded or event.get("raw_incoming") is not None,
                        source_kind=event.get("source_kind"),
                        school=event.get("school", "physical"),
                        subschool=event.get("subschool"),
                        log_template=str(template),
                        damage_instances=event.get(
                            "raw_damage_instances", event.get("damage_instances")
                        ),
                    )
                )

        # Apply non-strike-again on-hit passive effects once per ability execution.
        if ability_hit_landed and hit_recipient is not None:
            bonus_damage, passive_logs, bonus_healing, bonus_overhealing, passive_damage_events = trigger_on_hit_passives(
                actor,
                hit_recipient,
                on_hit_base_damage,
                ability_school,
                r,
                ability=ability,
                include_strike_again=False,
                target_challenger_mode=target_challenger_mode,
                attacker_challenger_mode=action_challenger_mode,
                attacker_outgoing_multiplier=action_passive_damage_multiplier,
                resolve_player_produced_healing=resolve_current_player_produced_healing,
            )
            if bonus_damage > 0:
                passive_bonus_damage_total += bonus_damage
            if bonus_healing > 0:
                total_healing += bonus_healing
            if bonus_overhealing > 0:
                total_overhealing += bonus_overhealing
            if passive_logs:
                extra_logs.extend(passive_logs)
            queue_passive_damage_events(passive_damage_events)
        # Strike-again passives can proc per successful damaging strike.
        for strike_damage, strike_again_base_damage in zip(
            per_hit_damage_values if hit_recipient is not None else (),
            per_hit_secondary_proc_base_values,
        ):
            strike_bonus_damage, strike_logs, _, _, strike_damage_events = trigger_on_hit_passives(
                actor,
                hit_recipient,
                strike_damage,
                ability_school,
                r,
                ability=ability,
                include_strike_again=True,
                only_strike_again=True,
                target_challenger_mode=target_challenger_mode,
                attacker_challenger_mode=action_challenger_mode,
                attacker_outgoing_multiplier=action_passive_damage_multiplier,
                secondary_proc_base_damage=strike_again_base_damage,
                resolve_player_produced_healing=resolve_current_player_produced_healing,
            )
            if strike_bonus_damage > 0:
                passive_bonus_damage_total += strike_bonus_damage
            if strike_logs:
                extra_logs.extend(strike_logs)
            queue_passive_damage_events(strike_damage_events)

        resource_gain = ability.get("resource_gain", {})
        # ``passive_bonus_damage_total`` now only holds fully-resolved passive damage
        # (e.g. strike-again). Raw queued proc events (lightning_blast, void_blade,
        # duplicate_offensive_spell) no longer contribute their speculative value.
        total_effective_damage_for_resources = total_damage + passive_bonus_damage_total
        # Flat resource gains resolve immediately once the ability has landed damage.
        # Damage-based gains ("damage"/"damage_x3") are deferred to the post-damage
        # stage so they reflect the ACTUAL HP dealt after redirect / absorb /
        # mitigation / Mindgames of both the primary hit and any queued proc events.
        if total_effective_damage_for_resources > 0 and resource_gain:
            for resource, gain in resource_gain.items():
                if gain in ("damage", "damage_x3"):
                    continue
                gain_value = int(gain)
                if gain_value > 0 and hasattr(actor.res, resource):
                    gained = grant_resource(actor, resource, gain_value, challenger_mode=action_challenger_mode)
                    # One gain for the whole cast, so it moves its bar once, with the first hit.
                    log_parts[first_damage_index] += resource_cue(actor, **{resource: gained})

        if ability_id == "lightning_bolt" and total_damage > 0:
            for reset_entry in ability.get("on_hit_cooldown_resets", []) or []:
                reset_ability_id = str(reset_entry.get("ability_id") or "")
                if not reset_ability_id:
                    continue
                chance = float(reset_entry.get("chance", 0) or 0)
                if chance <= 0 or r.random() > chance:
                    continue
                reset_cooldown(actor, reset_ability_id)
                reset_ability = ABILITIES.get(reset_ability_id, {})
                reset_name = str(reset_ability.get("name") or effect_name(reset_ability_id))
                log_parts.append(f"{reset_name}'s cooldown has been reset!")

        if ability.get("consume_effect"):
            remove_effect(actor, ability["consume_effect"])
            log_parts[0] += status_cue(actor, ability["consume_effect"])

        # The log shows a grant's reminder above this line, so capture the buff after the grant.
        # Captured right after the stack was used, this cue would undo a renewed Flame Dance.
        if flame_dance_index is not None:
            log_parts[flame_dance_index] += status_cue(actor, "flame_dance")

        if consumes_onslaught and onslaught_stacks > 0:
            remove_effect(actor, "onslaught")
            log_parts[onslaught_index] += status_cue(actor, "onslaught")

        if ability.get("pet_command"):
            actor.pending_pet_command = ability["pet_command"]
        set_cooldown(actor, ability_id, ability)
        if offensive_action and turn_ctx.stealth_start_at_turn_begin.get(actor_sid, False):
            remove_stealth(actor)
            log_parts[0] += status_cue(actor, "stealth")

        damage_instances = [value for value in per_hit_damage_values if value > 0]
        if total_damage > sum(damage_instances):
            damage_instances.append(total_damage - sum(damage_instances))

        outgoing_damage = aoe_incoming_damage if ability_target_mode(ability) == "aoe_enemy" else total_damage
        if aoe_skip_champion and ability_target_mode(ability) == "aoe_enemy":
            outgoing_damage = 0
        outgoing_instances = aoe_damage_instances if ability_target_mode(ability) == "aoe_enemy" else damage_instances

        return {
            "damage": outgoing_damage,
            "damage_instances": outgoing_instances,
            "critical_instances": critical_instances,
            "aoe_critical": aoe_critical,
            "aoe_incoming_damage": aoe_incoming_damage,
            "aoe_raw_damage": aoe_raw_damage,
            "aoe_raw_damage_instances": aoe_raw_damage_instances,
            "requires_mitigation": guarded,
            "landed_recipient": hit_recipient if ability_hit_landed else None,
            "damage_type": ability_school,
            "school": ability_school,
            "subschool": ability_subschool,
            "source_kind": DAMAGE_SOURCE_DIRECT_ABILITY,
            "healing": total_healing,
            "overhealing": total_overhealing,
            "log": (" ".join([*log_parts[:aoe_prefix_length], aoe_champion_log_suffix])
                    if aoe_champion_log_suffix else " ".join(log_parts)),
            "pre_logs": pre_log_parts,
            "extra_logs": extra_logs,
            "ability_id": ability_id,
            "dot_damage_multiplier": dot_damage_multiplier,
            "mindgames_flip_damage": mindgames_flip_damage,
            "skip_direct_target_damage": aoe_skip_champion,
            # Snapshot of the actor's action-start Challenger stance so deferred
            # damage-based resource gains use the same snapshot as the action.
            "resource_challenger_mode": action_challenger_mode,
        }

    def build_immediate_resolution(actor_sid: str, target_sid: str, action: Dict[str, Any]) -> Dict[str, Any]:
        ability_id, ability = castable_ability(turn_ctx.match.state[actor_sid], action.get("ability_id"))
        if not ability:
            return {"damage": 0, "log": f"{participant_ref(actor_sid)} fumbles (unknown ability).", "resolved": True}

        denial = resolve_action_denial_stage(
            actor_sid,
            turn_ctx.match.state[actor_sid],
            ability,
        )
        if denial:
            return {
                "damage": int(denial.get("damage", 0) or 0),
                "log": str(denial.get("log") or ""),
                "resolved": True,
            }

        selection = resolve_action_selection_modifiers(turn_ctx, actor_sid, target_sid, action)
        if selection.get("resolved"):
            return {
                "damage": int(selection.get("damage", 0) or 0),
                "log": str(selection.get("log") or ""),
                "resolved": True,
            }

        actor = selection["actor"]
        ability_id = selection["ability_id"]
        ability = selection["ability"]

        has_damage = any(
            value
            for value in (
                ability.get("dice"),
                ability.get("scaling"),
                ability.get("flat_damage"),
            )
        )
        has_target_effects = bool(ability.get("target_effects"))
        has_self_effects = bool(ability.get("self_effects"))
        is_defensive = bool(ability.get("effect"))
        immediate = (
            bool(ability.get("priority_control") or ability.get("steals_ability"))
            or is_defensive or (not has_damage and (has_self_effects or has_target_effects))
        ) and not ability.get("resolves_last")
        # Predict the same target effects that will land. Only a cast that
        # clears the immediate denial check can spend the empowering effect.
        if immediate:
            empowerment = active_ability_empowerment(actor, ability)
            if empowerment and "target_effects_override" in empowerment:
                ability = {**ability, "target_effects": empowerment["target_effects_override"]}

        return {
            "damage": 0,
            "log": "",
            "resolved": False,
            "ability": ability,
            "ability_id": ability_id,
            "immediate": immediate,
            "control_hit": bool(ability.get("priority_control") and ability_has_direct_damage(ability)),
        }

    turn_ctx.immediate_contexts = {
        sids[0]: build_immediate_resolution(sids[0], sids[1], a1),
        sids[1]: build_immediate_resolution(sids[1], sids[0], a2),
    }
    turn_ctx.start_of_turn_cant_act = {sid: cannot_act(turn_ctx.match.state[sid]) for sid in sids}

    def apply_pre_resolution_defensive(actor_sid: str, ctx: Dict[str, Any]) -> None:
        if ctx.get("resolved"):
            return
        ability = ctx.get("ability")
        if not ability or not ability.get("priority_defensive"):
            return
        # A cast that crowd control stops is resolved by now. One that gets here
        # despite it, such as Ice Block, still protects before anything lands.
        actor = match.state[actor_sid]
        effects_before = list(actor.effects)
        pre_applied: dict[str, str] = {}
        for entry in ability.get("self_effects", []) or []:
            if entry.get("type") == "dispel":
                continue
            effect_id = entry.get("id")
            if not effect_id:
                continue
            overrides = dict(entry.get("overrides", {}) or {})
            if entry.get("duration"):
                overrides["duration"] = int(entry.get("duration"))
            if effect_id in FORM_EFFECT_IDS:
                apply_form(actor, effect_id, overrides=overrides or None)
            else:
                apply_effect_by_id(actor, effect_id, overrides=overrides or None)
            # Capture now because another action can remove the effect before
            # we build its log line. Denied casts never emit the saved cue.
            pre_applied[effect_id] = _self_effect_cue(actor, effect_id)
        if pre_applied:
            ctx["pre_resolved_self_effects"] = pre_applied
            ctx["refreshed_effects"] = [effect for effect in effects_before if effect.get("id") in pre_applied]

    def deny_context(actor: PlayerState, ctx: Dict[str, Any], denial: Dict[str, Any]) -> None:
        """Settle a denied cast. It changes nothing, so an effect it had refreshed comes back."""
        for effect_id in ctx.pop("pre_resolved_self_effects", {}):
            remove_effect(actor, effect_id)
        actor.effects.extend(ctx.get("refreshed_effects", []))
        ctx["damage"] = int(denial.get("damage", 0) or 0)
        ctx["log"] = str(denial.get("log") or "")
        ctx["resolved"] = True

    apply_pre_resolution_defensive(sids[0], turn_ctx.immediate_contexts[sids[0]])
    apply_pre_resolution_defensive(sids[1], turn_ctx.immediate_contexts[sids[1]])

    def deny_held_champion(sid: str) -> None:
        ctx = turn_ctx.immediate_contexts[sid]
        if ctx.get("resolved"):
            return
        actor = match.state[sid]
        denial = resolve_action_denial_stage(sid, actor, ctx["ability"])
        if denial:
            deny_context(actor, ctx, denial)

    # Pet specials aimed at the enemy, such as the Capacitor Totem's discharge,
    # open the turn. Deny whoever they hold right away, like a champion who
    # started the turn crowd controlled, so that no dodge, pet command or crowd
    # control of their own still counts.
    turn_ctx.opening_pet_logs = prepare_pet_pre_action_effects(
        match, turn_ctx.rng, "enemies", on_champion_hit=deny_held_champion
    )
    for sid in sids:
        ctx = turn_ctx.immediate_contexts[sid]
        pet_command = None if ctx.get("resolved") else ctx["ability"].get("pet_command")
        if pet_command:
            match.state[sid].pending_pet_command = pet_command
    turn_ctx.deferred_pet_pre_action_logs = prepare_pet_pre_action_effects(match, turn_ctx.rng, "owner")
    turn_ctx.stealth_targeting = {sid: is_stealthed(turn_ctx.match.state[sid]) for sid in sids}

    # Resolution layer: pre_resolution_protection
    def resolve_immediate_target_protection(
        actor: PlayerState,
        target: PlayerState,
        ability: Dict[str, Any],
        *,
        include_untargetable: bool,
        include_immune_all: bool,
        include_single_target_miss: bool,
    ) -> EffectBlock | None:
        return resolve_target_pre_resolution_protection_stage(
            actor,
            target,
            ability,
            stealth_snapshot=turn_ctx.stealth_targeting,
            include_untargetable=include_untargetable,
            include_single_target_miss=include_single_target_miss,
            include_immune_all=include_immune_all,
        )

    def immediate_control_block(actor: PlayerState, target: PlayerState, ability: Dict[str, Any]) -> EffectBlock | None:
        """Check the aimed-at champion. Immunity belongs to the final recipient, after redirects."""
        protection = resolve_immediate_target_protection(
            actor, target, ability, include_untargetable=True,
            include_immune_all=False, include_single_target_miss=True,
        )
        if not protection and has_flag(target, "evade_all") and can_evasion_force_miss(ability, True):
            return block_from_flag(target, "evade_all", "Evaded!")
        return protection

    def immediate_cc_reason(actor_sid: str, target_sid: str, ctx: Dict[str, Any]) -> str | None:
        """Why the target will be unable to act once this context resolves, or None."""
        if ctx.get("resolved") or not ctx.get("immediate"):
            return None
        ability = ctx.get("ability") or {}
        target_effects = ability.get("target_effects") or []
        if not target_effects:
            return None
        target = turn_ctx.match.state[target_sid]
        actor = turn_ctx.match.state[actor_sid]
        if ctx["control_hit"]:
            if (attack_disabled(actor, ability) or immediate_control_block(actor, target, ability)
                    or hostile_cast_miss_log(actor, ability)):
                return None
        else:
            protection = resolve_immediate_target_protection(
                actor,
                target,
                ability,
                include_untargetable=True,
                include_immune_all=True,
                include_single_target_miss=True,
            )
            if protection or hostile_cast_miss_log(actor, ability):
                return None
        for entry in target_effects:
            effect_id = entry.get("id")
            if not effect_id:
                continue
            effect = build_effect(effect_id, overrides=entry.get("overrides"))
            # Predict the final recipient with the same routing semantics as
            # _apply_effect_entries_stage: a redirected pet absorbing the CC
            # must not pre-lock the champion's own action.
            allow_redirect = (
                ability_target_mode(ability) != "aoe_enemy"
                and isinstance(target, PlayerState)
                and target is not actor
                and is_harmful_target_effect_entry(entry)
            )
            resolved_target, _, _, _, _ = resolve_target_resolution(
                target,
                target_label=target.sid,
                source_ability_name=ability.get("name", "the effect"),
                allow_redirect=allow_redirect,
            )
            if target_effect_block(
                entry_target=target,
                resolved_target=resolved_target,
                ability=ability,
                entry=entry,
                effect=effect,
            ):
                continue
            if resolved_target is not target:
                continue
            flags = effect.get("flags", {}) or {}
            if flags.get("stunned") or effect.get("cant_act_reason"):
                through = turn_ctx.immediate_contexts[target_sid].get("ability", {}).get("cast_through")
                if through and effect.get("cant_act_reason") == through:
                    continue
                if flags.get("cycloned"):
                    return "cycloned"
                return effect.get("cant_act_reason") or "stunned"
        return None

    incoming_immediate_cc = {
        sids[0]: immediate_cc_reason(sids[1], sids[0], turn_ctx.immediate_contexts[sids[1]]),
        sids[1]: immediate_cc_reason(sids[0], sids[1], turn_ctx.immediate_contexts[sids[0]]),
    }

    outgoing_immediate_cc = {
        sid: immediate_cc_reason(sid, sids[1] if sid == sids[0] else sids[0], turn_ctx.immediate_contexts[sid])
        for sid in sids
    }

    steal_reminders: list[str] = []

    def steal_ability(actor: PlayerState, target: PlayerState, ability_id: str, ability: Dict[str, Any], line: str) -> str:
        """Hold a copy of what the target casts this turn, and return the finished cast line.

        A forced miss can resolve before the steal. It is still a cast when
        immunity or a guard protected the thief. A denied action never commits.
        """
        steal = ability["steals_ability"]
        cast = turn_ctx.immediate_contexts[target.sid]
        stolen = cast.get("ability") or {}
        spends = stolen.get("spends_all")
        amount = variable_cost(target, stolen) if spends else None
        denied = cast.get("resolved") and not cast.get("committed")
        if denied or cast["ability_id"] in steal["never"] or "passive" in stolen["tags"] or amount == 0:
            return continue_cast_line(line, ability, steal["nothing_log"])
        effect_id, name = steal["effect_id"], stolen["name"]
        apply_effect_by_id(actor, effect_id, overrides={
            "stolen_ability": cast["ability_id"], "stolen_name": name, "stolen_with": ability_id,
            "stolen_amount": amount,
        })
        steal_reminders.append(f"{participant_ref(actor.sid)} stole {name}!")
        return continue_cast_line(line, ability, steal["log"].replace("{ability}", name)) + status_cue(actor, effect_id)

    def acts_on_own_pets(actor_sid: str) -> bool:
        ability = ABILITIES.get(cast_ids[actor_sid], {})
        return any(key in ability for key in ("summon_pet_id", "pet_heal", "transform_pet", "sacrifice_pet"))

    def apply_hit_control(actor_sid: str, target_sid: str, ctx: Dict[str, Any]) -> None:
        # Only the hit will pay, log the interception and start the cooldown.
        resolve_effect_application(
            actor_sid, match.state[actor_sid], match.state[target_sid], ctx["ability_id"],
            {**ctx["ability"], "self_effects": []}, ctx["committed_hit"]["control_logs"],
            has_target_effects=True, has_damage=True,
        )

    def resolve_immediate_effects(actor_sid: str, target_sid: str, ctx: Dict[str, Any]) -> None:
        if ctx.get("resolved") or not ctx.get("immediate"):
            return
        actor = turn_ctx.match.state[actor_sid]
        target = turn_ctx.match.state[target_sid]
        ability = ctx["ability"]
        ability_id = ctx["ability_id"]
        pre_applied_cues = ctx.get("pre_resolved_self_effects", {})
        is_aoe = is_aoe_ability(ability)

        weapon_id = None
        if actor.build and actor.build.items:
            weapon_id = actor.build.items.get("weapon")
        weapon_name = ITEMS.get(weapon_id, {}).get("name", "their bare hands")
        log_parts = [f"{participant_ref(actor_sid)} uses {weapon_name} to cast {ability['name']}."]
        extra_logs: list[Any] = []

        incoming_cc_reason = None if outgoing_immediate_cc[actor_sid] else incoming_immediate_cc[actor_sid]
        denial = resolve_action_denial_stage(
            actor_sid,
            actor,
            ability,
            incoming_cc_reason=incoming_cc_reason,
            start_locked=turn_ctx.start_of_turn_cant_act.get(actor_sid, False) or bool(incoming_cc_reason),
            include_runtime_cant_act=False,
        )
        if denial:
            deny_context(actor, ctx, denial)
            return

        if ctx["control_hit"]:
            if attack_disabled(actor, ability):
                return  # The attack stage reports this refusal without paying.
            # Commit before either champion's ordinary action. A returning stun
            # or a dodge cast after the control cannot take the hit away.
            hit = ctx["committed_hit"] = {
                "miss": record_block(immediate_control_block(actor, target, ability)),
                "forced_miss": hostile_cast_miss_log(actor, ability),
                "control_logs": [],
            }
            if not hit["miss"] and not hit["forced_miss"]:
                # A guard leaves the owner free to change pets. Let that action
                # settle the recipient before applying either part of the hit.
                if acts_on_own_pets(target_sid) and single_target_redirect_pet(target):
                    ctx["control_after_pet_action"] = True
                else:
                    apply_hit_control(actor_sid, target_sid, ctx)
            return

        action_challenger_mode = turn_ctx.challenger_mode_by_sid.get(actor_sid)
        log_parts[0] += pay_for_cast(actor, ability_id, ability, action_challenger_mode)
        ctx["committed"] = True
        commit_ability_empowerment(actor, ability, log_parts)
        if ability.get("target_effects") or ability.get("steals_ability"):
            protection = resolve_immediate_target_protection(
                actor,
                target,
                ability,
                include_untargetable=True,
                include_immune_all=(ability_id == "mindgames"),
                include_single_target_miss=False,
            ) if ability.get("target_effects") else None
            forced_miss = (
                ctx["initial_miss"] if "initial_miss" in ctx else hostile_cast_miss_log(actor, ability)
            )
            protection_log = record_block(protection) or forced_miss
            if protection_log:
                log_parts.append(protection_log)
                set_cooldown(actor, ability_id, ability)
                ctx["damage"] = 0
                ctx["resolved"] = True
                if (
                    (protection is None or protection.missed)
                    and is_offensive_action(ability)
                    and turn_ctx.stealth_start_at_turn_begin.get(actor_sid, False)
                ):
                    remove_stealth(actor)
                    log_parts[0] += status_cue(actor, "stealth")
                ctx["log"] = " ".join(log_parts)
                return
        if ability.get("steals_ability"):
            log_parts[0] = steal_ability(actor, target, ability_id, ability, log_parts[0])
        grant_flat_resource_gain(actor, ability, log_parts, action_challenger_mode)
        resolve_effect_application(
            actor_sid,
            actor,
            target,
            ability_id,
            ability,
            log_parts,
            pre_log_parts=ctx.setdefault("pre_logs", []),
            extra_log_parts=extra_logs,
            pre_applied_cues=pre_applied_cues,
            apply_defensive_effect_template=True,
            has_target_effects=bool(ability.get("target_effects")),
            include_non_damaging_summon=True,
            allow_summon_with_target_effects=True,
            set_cooldown_on_summon=False,
            return_on_summon_error=False,
        )

        apply_hp_sacrifice_absorb(actor, ability, log_parts)

        absorb_data = ability.get("absorb") or {}
        if absorb_data:
            absorb_scaling = absorb_data.get("scaling", {}) or {}
            absorb_dice = absorb_data.get("dice") or {}
            absorb_roll = 0
            if absorb_dice.get("type"):
                absorb_roll = roll(absorb_dice["type"], r)
            absorb_value = int(absorb_data.get("flat", 0) or 0)
            if "atk" in absorb_scaling:
                absorb_value += base_damage(
                    modify_stat(actor, "atk", actor.stats.get("atk", 0)),
                    absorb_scaling["atk"],
                    absorb_roll,
                )
            elif "int" in absorb_scaling:
                absorb_value += base_damage(
                    modify_stat(actor, "int", actor.stats.get("int", 0)),
                    absorb_scaling["int"],
                    absorb_roll,
                )
            absorb_value = max(0, int(absorb_value))
            if absorb_value > 0:
                absorb_effect_id = absorb_data.get("effect_id") or (ability.get("self_effects") or [{}])[0].get("id")
                add_absorb(
                    actor,
                    absorb_value,
                    source_name=absorb_data.get("source_name") or ability.get("name") or "Shield",
                    effect_id=absorb_effect_id,
                )
            log_parts.append(f"{ability.get('name', 'Shield')} grants {absorb_value} absorb."
                             + (status_cue(actor, absorb_effect_id) if absorb_value > 0 else ""))

        _apply_cooldown_resets_on_cast(actor, ability, log_parts, reset_cooldown)
        set_cooldown(actor, ability_id, ability)
        ctx["damage"] = 0
        ctx["extra_logs"] = extra_logs
        ctx["resolved"] = True
        if is_offensive_action(ability) and turn_ctx.stealth_start_at_turn_begin.get(actor_sid, False):
            remove_stealth(actor)
            log_parts[0] += status_cue(actor, "stealth")
        ctx["log"] = " ".join(log_parts)

    def immediate_context_applies_crowd_control(ctx: Dict[str, Any]) -> bool:
        if ctx.get("resolved") or not ctx.get("immediate"):
            return False
        for entry in (ctx.get("ability") or {}).get("target_effects") or []:
            effect_id = entry.get("id")
            if not effect_id:
                continue
            effect = build_effect(effect_id, overrides=entry.get("overrides"))
            flags = effect.get("flags", {}) or {}
            if flags.get("stunned") or effect.get("cant_act_reason"):
                return True
        return False

    def immediate_context_adds_incoming_target_protection(ctx: Dict[str, Any]) -> bool:
        """True when resolving this context would newly apply incoming-target
        protection (untargetable / miss / immunity) to its actor mid-phase.

        Priority defensives never qualify: their self effects pre-apply before
        the phase-start prediction, so they are already part of the state the
        prediction and the pet brace were evaluated against.
        """
        if ctx.get("resolved") or not ctx.get("immediate"):
            return False
        ability = ctx.get("ability") or {}
        if ability.get("priority_defensive"):
            return False
        for entry in ability.get("self_effects") or []:
            effect_id = entry.get("id")
            if not effect_id or entry.get("type") == "dispel":
                continue
            effect = build_effect(effect_id, overrides=entry.get("overrides"))
            flags = effect.get("flags", {}) or {}
            if (
                flags.get("untargetable")
                or flags.get("incoming_single_target_miss")
                or flags.get("incoming_cc_miss")
                or flags.get("immune_all")
            ):
                return True
        return False

    def immediate_context_applies_debuff(ctx: Dict[str, Any]) -> bool:
        """True when this context aims a harmful effect at the enemy that does
        not stop them from acting, such as Typhoon or Mindgames."""
        if ctx.get("resolved") or not ctx.get("immediate") or immediate_context_applies_crowd_control(ctx):
            return False
        target_effects = (ctx.get("ability") or {}).get("target_effects") or []
        return any(is_harmful_target_effect_entry(entry) for entry in target_effects)

    # Opposing forced misses commit together. Both respect any miss already
    # active before the phase, and neither can cancel the other by seat order.
    for sid, ctx in turn_ctx.immediate_contexts.items():
        if not ctx.get("resolved") and ctx.get("immediate") and applies_forced_miss(ctx["ability"]):
            ctx["initial_miss"] = hostile_cast_miss_log(match.state[sid], ctx["ability"])

    def resolves_before(ctx: Dict[str, Any], other: Dict[str, Any]) -> bool:
        """True when ``ctx`` goes before ``other``, whoever is player 1."""
        steals, other_steals = (
            not each.get("resolved") and "steals_ability" in each["ability"] for each in (ctx, other)
        )
        stopped = any(incoming_immediate_cc.values())
        forces, other_forces = ("initial_miss" in each for each in (ctx, other))
        if not stopped and forces != other_forces:
            # Hard control can deny this cast. Dodges still precede it below.
            affected = other if forces else ctx
            if (not affected.get("resolved") and affected.get("immediate")
                    and (steals or other_steals or affected["ability"].get("target_effects"))):
                return forces
        if steals or other_steals:
            # A steal goes before the cast it copies, unless that cast stops it.
            return (other_steals and not steals) if stopped else (steals and not other_steals)
        if immediate_context_applies_crowd_control(ctx):
            # Immediate crowd control is denied (or allowed) by the phase-start
            # prediction above, so it must also resolve against that state
            # (e.g. routed to a redirecting pet) -- otherwise a same-phase
            # Disengage would retroactively shield the champion mid-phase.
            return (
                immediate_context_adds_incoming_target_protection(other)
                and not immediate_context_applies_crowd_control(other)
            )
        # A dodge does stop weaker effects such as Typhoon.
        return immediate_context_adds_incoming_target_protection(ctx) and immediate_context_applies_debuff(other)

    # Every other pair, including plain utility actions such as Flare, keeps
    # submission order.
    first_sid, second_sid = sids
    first_ctx, second_ctx = (turn_ctx.immediate_contexts[sid] for sid in sids)
    fixed_order = resolves_before(first_ctx, second_ctx) or resolves_before(second_ctx, first_ctx)
    if resolves_before(second_ctx, first_ctx):
        first_sid, second_sid = second_sid, first_sid
    resolve_immediate_effects(first_sid, second_sid, turn_ctx.immediate_contexts[first_sid])
    resolve_immediate_effects(second_sid, first_sid, turn_ctx.immediate_contexts[second_sid])
    turn_ctx.stealth_targeting = {sid: is_stealthed(turn_ctx.match.state[sid]) for sid in sids}
    turn_ctx.committed_action_sids = set(sids)
    turn_ctx.committed_action_protected_effect_ids = {sid: set() for sid in sids}

    def finalize_action(actor_sid: str, target_sid: str, action: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
        if ctx.get("resolved"):
            return ctx
        if ABILITIES.get(cast_ids[actor_sid], {}).get("resolves_last"):
            return {
                "damage": 0,
                "healing": 0,
                "log": "",
                "ability_id": cast_ids[actor_sid],
                "deferred": True,
            }
        if ctx.get("control_after_pet_action"):
            apply_hit_control(actor_sid, target_sid, ctx)
        actor = match.state[actor_sid]
        guard = single_target_redirect_pet(actor)
        result = resolve_action(actor_sid, target_sid, action)
        if single_target_redirect_pet(actor) is not guard:
            turn_ctx.moved_guards.add(actor_sid)
        return result

    def absorb_suffix(absorbed: int, absorbed_breakdown: list[Dict[str, Any]] | None = None) -> str:
        if absorbed <= 0:
            return ""
        parts = []
        for entry in absorbed_breakdown or []:
            amount = int(entry.get("amount", 0) or 0)
            if amount <= 0:
                continue
            parts.append(f"{amount} absorbed by {entry.get('name') or 'Shield'}")
        if not parts:
            return f" ({absorbed} absorbed by Shield)"
        return f" ({', '.join(parts)})" + "".join(
            entry.get("status_cue", "") for entry in absorbed_breakdown or []
        )

    def format_damage_log(
        log_text: str, damage_breakdown: Dict[str, Any], critical_instances: set[int] | None = None
    ) -> str:
        if not log_text:
            return ""
        critical_instances = critical_instances or set()
        instances = list(damage_breakdown.get("instances", []) or [])
        absorb_notes: list[str] = []
        if not instances:
            absorbed = int(damage_breakdown.get("absorbed", 0) or 0)
            if absorbed > 0:
                absorb_notes.append(absorb_suffix(absorbed, damage_breakdown.get("absorbed_breakdown", [])).strip())
            if "__DMG_" in log_text:
                log_text = re.sub(
                    r"__DMG_([0-9]+)__ damage",
                    lambda m: damage_phrase(0, damage_breakdown, critical=int(m[1]) in critical_instances),
                    log_text,
                )
            if absorb_notes:
                return f"{log_text} {' '.join(absorb_notes)}"
            return log_text
        updated = log_text
        for idx, instance in enumerate(instances):
            token = f"__DMG_{idx}__"
            token_with_damage = f"{token} damage"
            absorbed = int(instance.get("absorbed", 0) or 0)
            total_incoming = displayed_damage(instance)
            if absorbed > 0:
                absorb_notes.append(absorb_suffix(absorbed, instance.get("absorbed_breakdown", [])).strip())
            replacement = damage_phrase(total_incoming, damage_breakdown, critical=idx in critical_instances)
            cue = instance.get("resource_cue", "")
            if token_with_damage in updated:
                updated = updated.replace(token_with_damage, replacement + cue, 1)
            elif token in updated:
                updated = updated.replace(token, str(total_incoming) + cue, 1)
            else:
                updated += cue
        if absorb_notes:
            updated = f"{updated} {' '.join(absorb_notes)}"
        return updated

    def mindgames_flip_suffix(dealt_data: Dict[str, Any]) -> str:
        # Distinguish the nominal converted amount (mechanic resolution) from
        # the actual HP the target gained (visible healing).
        flipped_heal = int(dealt_data.get("mindgames_healing", 0) or 0)
        if flipped_heal > 0:
            gained = int(dealt_data.get("mindgames_healing_gained", 0) or 0)
            healed_label = str(dealt_data.get("mindgames_healing_target_label") or "")
            if not healed_label:
                healed_sid = dealt_data.get("mindgames_healing_target_sid")
                healed_label = participant_ref(str(healed_sid)) if healed_sid else "the target"
            return f" Mindgames flips {damage_phrase(flipped_heal, dealt_data)} into healing; {healed_label} restores {gained} HP{dealt_data.get('mindgames_healing_cue', '')}."
        return ""

    # Apply damage
    action_logs: dict[str, list[str]] = {sid: [] for sid in sids}
    secondary_logs: dict[str, list[str]] = {sid: [] for sid in sids}
    deferred_break_on_damage_logs: list[str] = []
    deferred_stealth_break_logs: list[str] = []
    stealth_damage_taken_by_sid: Dict[str, int] = {}

    def flush_deferred_stealth_break_logs() -> None:
        if not deferred_stealth_break_logs:
            return
        match.log.extend(deferred_stealth_break_logs)
        deferred_stealth_break_logs.clear()

    def flush_deferred_damage_reaction_logs() -> None:
        # Canonical "drain every deferred damage-reaction queue" flush for the
        # periodic-stage boundaries. On a turn with periodic activations it is
        # called three times -- before dispatch, immediately after dispatch, and
        # again after the post-periodic reaction checkpoint, whose Shield of
        # Vengeance explosion can queue its own reactions. Any new deferred
        # damage-reaction queue must be flushed here so handler-owned logs never
        # leak past duration/pet cleanup. Order matches apply_damage's queueing:
        # stealth break, then break-on-damage.
        flush_deferred_stealth_break_logs()
        if not deferred_break_on_damage_logs:
            return
        match.log.extend(deferred_break_on_damage_logs)
        deferred_break_on_damage_logs.clear()

    def apply_damage(
        source: PlayerState,
        target: PlayerState | PetState,
        incoming: int,
        target_sid: str,
        source_ability_name: str,
        mindgames_flip_damage: bool = False,
        damage_instances: list[int] | None = None,
        school: str = "physical",
        subschool: str | None = None,
        allow_redirect: bool = True,
        resolve_non_player_mitigation: bool = True,
        resolve_player_mitigation: bool = False,
        source_kind: str | None = None,
        source_id: str | None = None,
        critical_instances: Collection[int] = (),
    ) -> DamageApplicationResult:
        normalized_school = normalize_school(school) or "physical"
        # source_kind is metadata only: it is normalized and echoed back on the
        # result so callers/rules can classify the packet, and never alters the
        # damage math, mitigation, redirects, absorbs, or immunity below.
        source_kind = normalize_damage_source_kind(source_kind)
        is_player_target = hasattr(target, "res") and target.res is not None
        if incoming <= 0:
            return _empty_damage_result(
                school=normalized_school, subschool=subschool, redirect_log=None, source_kind=source_kind
            )
        shown_school = damage_school(normalized_school, subschool)
        target, target_sid, is_player_target, redirected_to, redirect_log = resolve_target_resolution(
            target,
            target_label=target_sid,
            source_ability_name=source_ability_name,
            allow_redirect=allow_redirect,
        )
        if is_player_target:
            if resolve_player_damage_pre_resolution_protection(
                target,
                damage_school=normalized_school,
                log=secondary_logs.get(source.sid, match.log),
            ):
                return _empty_damage_result(
                    school=normalized_school, subschool=subschool, redirect_log=redirect_log, source_kind=source_kind
                )
        if is_player_target and resolve_player_mitigation:
            if damage_instances:
                instance_values = [
                    resolve_incoming_damage(
                        int(value or 0),
                        target,
                        normalized_school,
                        subschool=subschool,
                        challenger_mode=turn_ctx.challenger_mode_by_sid.get(target_sid),
                    )
                    for value in damage_instances
                    if int(value or 0) > 0
                ]
                incoming = sum(instance_values)
            else:
                incoming = resolve_incoming_damage(
                    incoming,
                    target,
                    normalized_school,
                    subschool=subschool,
                    challenger_mode=turn_ctx.challenger_mode_by_sid.get(target_sid),
                )
                instance_values = [incoming] if incoming > 0 else []
            if incoming <= 0 or not instance_values:
                return _empty_damage_result(
                    school=normalized_school, subschool=subschool, redirect_log=redirect_log, source_kind=source_kind
                )
        elif is_player_target or not resolve_non_player_mitigation:
            if not is_player_target and is_damage_immune(target, "physical" if normalized_school == "physical" else "magic"):
                return _empty_damage_result(
                    school=normalized_school, subschool=subschool, redirect_log=redirect_log, source_kind=source_kind
                )
            instance_values = _build_damage_instance_values(incoming, damage_instances)
        else:
            if damage_instances:
                instance_values = [
                    resolve_incoming_damage(
                        int(value or 0),
                        target,
                        normalized_school,
                        subschool=subschool,
                    )
                    for value in damage_instances
                    if int(value or 0) > 0
                ]
                incoming = sum(instance_values)
            else:
                incoming = resolve_incoming_damage(
                    incoming,
                    target,
                    normalized_school,
                    subschool=subschool,
                )
                instance_values = [incoming] if incoming > 0 else []
            if incoming <= 0 or not instance_values:
                return _empty_damage_result(
                    school=normalized_school, subschool=subschool, redirect_log=redirect_log, source_kind=source_kind
                )

        record_landing(source.sid, target)
        if mindgames_flip_damage:
            # ``mindgames_healing`` must stay the nominal converted damage so
            # apply_direct_damage_dot() still sees the hit as resolved even
            # when the target is at full HP and gains nothing. The actual gain
            # drives healing/overhealing totals and the flip-log wording.
            if is_player_target:
                actual_gained = apply_player_healing(target, incoming)
                healing_target_label = participant_ref(target.sid)
                fallback_caster_sid = target.sid
            else:
                hp_before = int(target.hp)
                target.hp = min(int(target.hp_max), hp_before + incoming)
                actual_gained = int(target.hp) - hp_before
                healing_target_label = target_sid or _entity_log_label(target)
                fallback_caster_sid = target.owner_sid
            # Credit the conversion to the player who applied Mindgames: the
            # debuff on the damage source carries its caster's source_sid. Fall
            # back to the healed player or pet owner only if that metadata is
            # missing (in current 1v1 play that combatant is the caster).
            mindgames_fx = get_effect(source, "mindgames") or {}
            caster_sid = mindgames_fx.get("source_sid")
            if not caster_sid or caster_sid not in match.state:
                caster_sid = fallback_caster_sid
            caster_totals = combat_totals_entry(match.combat_totals, caster_sid)
            caster_totals["healing"] += actual_gained
            caster_totals["overhealing"] += max(0, incoming - actual_gained)
            instance_results = [{"absorbed": 0, "hp_damage": value, "absorbed_breakdown": []} for value in instance_values]
            flip_result: DamageApplicationResult = {
                "hp_damage": 0,
                "absorbed": 0,
                "absorbed_breakdown": [],
                "instances": instance_results,
                "mindgames_healing": incoming,
                "mindgames_healing_gained": actual_gained,
                "mindgames_healing_target_label": healing_target_label,
                "redirected_to": redirected_to,
                "recipient": target,
                "school": normalized_school,
                "subschool": subschool,
                "source_kind": source_kind,
                "redirect_log": redirect_log,
                # The flip heals for the damage dealt, so it is never critical. The caster of
                # Mindgames gets the credit, whoever dealt the damage.
                "mindgames_healing_cue": resource_cue(target, hp=actual_gained, event=healing_event(
                    match.state[caster_sid], source_id="mindgames", self_hit=target is source)),
            }
            if is_player_target:
                flip_result["mindgames_healing_target_sid"] = target.sid
            return flip_result

        instance_results, total_absorbed, total_remaining, total_breakdown = _apply_damage_application_stage(
            target,
            instance_values,
            is_player_entity=is_player_target,
            school=shown_school,
            source_id=source_id,
            critical_instances=critical_instances,
        )
        if source_kind != DAMAGE_SOURCE_PET and (target if is_player_target else match.state[target.owner_sid]) is not source:
            source.damage_dealt_this_turn += total_remaining
        _resolve_target_post_damage_reactions_stage(
            target_entity=target,
            hp_damage=total_remaining,
            instances=instance_results,
            is_player_entity=is_player_target,
            source_ability_name=source_ability_name,
            stealth_damage_taken_by_sid=stealth_damage_taken_by_sid,
            deferred_stealth_break_logs=deferred_stealth_break_logs,
            deferred_break_on_damage_logs=deferred_break_on_damage_logs,
            break_on_damage_effect_name=break_on_damage_effect_name,
            grant_resource=grant_resource,
        )
        return {
            "hp_damage": total_remaining,
            "overkill": sum(hit["overkill"] for hit in instance_results),
            "absorbed": total_absorbed,
            "absorbed_breakdown": total_breakdown,
            "instances": instance_results,
            "resource_cue": "".join(instance["resource_cue"] for instance in instance_results),
            "mindgames_healing": 0,
            "mindgames_healing_gained": 0,
            "redirected_to": redirected_to,
            "recipient": target,
            "redirect_log": redirect_log,
            "school": normalized_school,
            "subschool": subschool,
            "source_kind": source_kind,
        }

    def resolve_current_player_produced_healing(
        producer: PlayerState,
        recipient: PlayerState | PetState,
        requested_amount: int,
        *,
        source_name: str,
        source_id: str | None = None,
        from_item: bool = False,
        recipient_label: str | None = None,
        source_kind: str | None = None,
        critical: bool = False,
    ) -> PlayerHealingApplicationResult:
        def defeat_pet_if_needed(pet: PetState) -> str:
            owner = match.state.get(pet.owner_sid)
            return handle_pet_defeat(owner, pet, log=None) if owner is not None else ""

        result = resolve_player_produced_healing(
            producer,
            recipient,
            requested_amount,
            source_name=source_name,
            source_id=source_id,
            from_item=from_item,
            recipient_label=recipient_label,
            source_kind=source_kind,
            critical=critical,
            apply_damage=apply_damage,
            handle_pet_defeat=defeat_pet_if_needed,
        )
        if isinstance(recipient, PetState) and (result["healing_gained"] or result["twisted_hp_damage"]):
            record_pet_action(producer.sid, recipient)
        return result

    # Resolve both actions only after the shared damage pipeline and the
    # player-produced-healing service exist. Action-time Mindgames twists can
    # therefore use the same immunity, absorb, reaction, and pet-defeat path as
    # every other damage packet.
    #
    # An action on the caster's own pets can end a boar's guard or start one, so
    # it goes before the enemy's attack, whoever is player 1.
    casts = [(sids[0], sids[1], a1), (sids[1], sids[0], a2)]
    results = {
        actor_sid: finalize_action(actor_sid, target_sid, action, turn_ctx.immediate_contexts[actor_sid])
        for actor_sid, target_sid, action in sorted(casts, key=lambda cast: not acts_on_own_pets(cast[0]))
    }
    result1, result2 = results[sids[0]], results[sids[1]]

    # Action results credit only healing/overhealing here. result["damage"] is
    # the pre-application calculated amount (pre-absorb / pre-immunity /
    # pre-Mindgames) and is NOT authoritative damage done; direct-action damage
    # is credited after apply_damage() from actual hp_damage below.
    for sid, result in ((sids[0], result1), (sids[1], result2)):
        totals = combat_totals_entry(match.combat_totals, sid)
        totals["healing"] += int(result.get("healing", 0) or 0)
        totals["overhealing"] += int(result.get("overhealing", 0) or 0)

    def build_aoe_enemy_target_list(target: PlayerState) -> list[tuple[str, PlayerState | PetState]]:
        targets: list[tuple[str, PlayerState | PetState]] = [("champion", target)]
        targets.extend(("pet", target.pets[pid]) for pid in sorted((target.pets or {}).keys()))
        return targets

    def resolve_aoe_enemy_attack(
        actor_sid: str,
        target_sid: str,
        incoming: int,
        source_name: str,
        school: str,
        subschool: str | None = None,
        *,
        mindgames_flip_damage: bool = False,
        champion_log_template: str | None = None,
        champion_immune_log: str | None = None,
        skip_champion: bool = False,
        critical: bool = False,
        damage_instances: list[int] | None = None,
        max_targets: int | None = None,
        resolve_non_player_mitigation: bool = True,
        source_kind: str | None = None,
        source_id: str | None = None,
        reserve_cast_gain: bool = False,
    ) -> Dict[str, Any]:
        actor = match.state[actor_sid]
        target = match.state[target_sid]
        log = secondary_logs.get(actor_sid, match.log)
        if incoming <= 0:
            return {"champion": {"hp_damage": 0}, "pet_total_damage": 0, "pet_hits": []}

        champion_dealt_data = {"hp_damage": 0, "mindgames_healing": 0}
        pet_total_damage = 0
        pet_hits: list[tuple[str, DamageApplicationResult]] = []
        aoe_targets = build_aoe_enemy_target_list(target)
        if max_targets is not None:
            target_cap = max(0, int(max_targets or 0))
            aoe_targets = aoe_targets[:target_cap]
        pet_labels = living_pet_labels(target)
        instances = damage_instances or [incoming]

        for target_kind, target_entity in aoe_targets:
            if target_kind == "champion":
                if skip_champion:
                    if champion_immune_log:
                        log.append(champion_immune_log)
                    continue
                champion_dealt_data = apply_damage(
                    actor,
                    target_entity,
                    incoming,
                    target_sid,
                    source_name,
                    bool(mindgames_flip_damage),
                    instances,
                    school=school,
                    subschool=subschool,
                    allow_redirect=False,
                    source_kind=source_kind,
                    source_id=source_id,
                )
                champion_hp_damage = int(champion_dealt_data.get("hp_damage", 0) or 0)
                if champion_log_template:
                    flipped_heal = int(champion_dealt_data.get("mindgames_healing", 0) or 0)
                    absorbed = int(champion_dealt_data.get("absorbed", 0) or 0)
                    # A fully absorbed hit still landed and spent shield, so it is not immunity.
                    if champion_hp_damage <= 0 and absorbed <= 0 and flipped_heal <= 0 and champion_immune_log:
                        log.append(champion_immune_log)
                    else:
                        champion_log = format_damage_log(champion_log_template, champion_dealt_data)
                        champion_log = f"{champion_log}{mindgames_flip_suffix(champion_dealt_data)}"
                        log.append(champion_log)
                continue

            pet = target_entity
            if not pet or pet.hp <= 0:
                continue
            pet_label = pet_labels[pet.id]
            pet_result = apply_damage(
                actor,
                pet,
                incoming,
                pet_label,
                source_name,
                bool(mindgames_flip_damage),
                school=school,
                subschool=subschool,
                damage_instances=instances,
                resolve_non_player_mitigation=resolve_non_player_mitigation,
                source_kind=source_kind,
                source_id=source_id,
                critical_instances=range(len(instances)) if critical else (),
            )
            remaining = int(pet_result.get("hp_damage", 0) or 0)
            absorbed = int(pet_result.get("absorbed", 0) or 0)
            breakdown = pet_result.get("absorbed_breakdown", [])
            total_incoming = displayed_damage(pet_result)
            if total_incoming > 0:
                phrase = damage_phrase(total_incoming, pet_result, critical=critical)
                if reserve_cast_gain and remaining + absorbed > 0:
                    record_gain_hit(actor_sid, pet_result)
                # After the gain has its place, because each hit holds the cues of both the pet and the caster.
                phrase += "".join(instance.get("resource_cue", "") for instance in pet_result["instances"])
                pet_log = f"{source_name} hits {pet_label} for {phrase}."
                if absorbed > 0:
                    pet_log = f"{pet_log} {absorb_suffix(absorbed, breakdown).strip()}"
                pet_log = f"{pet_log}{mindgames_flip_suffix(pet_result)}"
                log.append(pet_log)
            if remaining > 0:
                pet_total_damage += remaining
            # Only a packet that landed names its recipient, whatever a shield took of it.
            if pet_result.get("recipient") is not None and pet.hp > 0:
                pet_hits.append((pet_label, pet_result))
            if pet.hp <= 0:
                handle_pet_defeat(target, pet, log=log)

        return {"champion": champion_dealt_data, "pet_total_damage": pet_total_damage, "pet_hits": pet_hits}

    def trigger_shield_of_vengeance_explosion(owner_sid: str, enemy_sid: str) -> bool:
        # Returns True only when an actual Shield of Vengeance explosion event
        # fires; False when the owner has no eligible explosion (no shield, the
        # shield is not ready, or a ready shield had nothing absorbed to
        # explode). "Fired" means the explosion event happened, not that it
        # dealt positive HP damage -- a fully absorbed packet still counts,
        # because that absorbed damage may consume the opponent's own Shield of
        # Vengeance and form the next link in the causal chain.
        owner = match.state[owner_sid]
        shield_fx = get_effect(owner, "shield_of_vengeance")
        if not shield_fx:
            return False
        if shield_fx.get("exploded"):
            return False
        if absorb_total(owner) > 0 and int(shield_fx.get("duration", 0) or 0) > 1:
            return False
        absorbed_total = int(shield_fx.get("absorbed", 0) or 0)
        # Resolve (remove/mark) the shield instance before its explosion damage
        # is applied so the same instance can never explode twice, which also
        # makes the causal chain naturally finite without an iteration cap.
        shield_fx["exploded"] = True
        remove_effect(owner, "shield_of_vengeance")
        if absorbed_total <= 0:
            return False
        match.log.append("Shield of Vengeance explodes!" + status_cue(owner, "shield_of_vengeance"))
        enemy = match.state[enemy_sid]
        skip_champion, untargetable_log = aoe_untargetable_resolution(enemy)
        if untargetable_log and untargetable_log.startswith("Target "):
            untargetable_log = f"{participant_ref(enemy_sid)} {untargetable_log[len('Target '):] }"
        # Shield of Vengeance is intentionally flat reflected/exploded damage based
        # on the absorbed amount, not actor-owned outgoing damage, so Challenger
        # Might/Wrath and similar outgoing modifiers do not scale this explosion.
        aoe_result = resolve_aoe_enemy_attack(
            owner_sid,
            enemy_sid,
            absorbed_total,
            "Shield of Vengeance",
            shield_fx["school"],
            shield_fx["subschool"],
            mindgames_flip_damage=bool(has_effect(owner, "mindgames")),
            champion_log_template=f"Shield of Vengeance hits {participant_ref(enemy_sid)} for __DMG_0__ damage.",
            champion_immune_log=untargetable_log or f"{participant_ref(enemy_sid)} is immune to Shield of Vengeance explosion.",
            skip_champion=skip_champion,
            resolve_non_player_mitigation=False,
            source_kind=DAMAGE_SOURCE_ABSORB_EXPLOSION,
        )
        champion_hp_damage = int(aoe_result.get("champion", {}).get("hp_damage", 0) or 0)
        totals = combat_totals_entry(match.combat_totals, owner_sid)
        totals["damage"] += champion_hp_damage + int(aoe_result.get("pet_total_damage", 0) or 0)
        return True

    def resolve_dot_tick(source_sid: str, target_sid: str, source: Dict[str, Any]) -> int:
        source_ps = match.state.get(source_sid)
        target_ps = match.state.get(target_sid)
        if not source_ps or not target_ps or not target_ps.res:
            return 0
        incoming = int(source.get("incoming", 0) or 0)
        if incoming <= 0:
            return 0
        dot_name = source.get("effect_name") or effect_name(source.get("effect_id") or "dot")
        source_kind = normalize_damage_source_kind(
            source.get("source_kind"), default=DAMAGE_SOURCE_DOT_TICK
        )
        explicit_flip = source.get("mindgames_flip_damage")
        if source_kind == DAMAGE_SOURCE_SELF or explicit_flip is False:
            dot_mindgames_flip = False
        elif explicit_flip is True:
            dot_mindgames_flip = True
        else:
            dot_mindgames_flip = bool(has_effect(source_ps, "mindgames"))
        dealt_data = apply_damage(
            source_ps,
            target_ps,
            incoming,
            target_sid,
            dot_name,
            dot_mindgames_flip,
            [incoming],
            school=source.get("school") or "magical",
            subschool=source.get("subschool"),
            allow_redirect=False,
            # Mindgames-twisted regen sources arrive pre-tagged as self_damage;
            # plain DoT sources default to dot_tick.
            source_kind=source_kind,
            source_id=source.get("effect_id"),
        )
        formatted = format_damage_log(
            f"{participant_ref(target_sid)} suffers __DMG_0__ damage from {dot_name}.",
            dealt_data,
        )
        formatted = f"{formatted}{mindgames_flip_suffix(dealt_data)}"
        if not source.get("suppress_log"):
            match.log.append(formatted)
        return int(dealt_data.get("hp_damage", 0) or 0)

    source_name_1 = ABILITIES.get(result1.get("ability_id", ""), {}).get("name", "attack")
    source_name_2 = ABILITIES.get(result2.get("ability_id", ""), {}).get("name", "attack")
    # Only reminders belong directly under the header, in player order. Pet
    # specials aimed at the enemy, such as the Capacitor Totem's discharge, come
    # next. They resolved first, but the actions decide which procs there are.
    # Pre-action interceptions still precede the hits they redirect.
    match.log.extend(result1.get("pre_logs", []))
    match.log.extend(result2.get("pre_logs", []))
    match.log.extend(reminder_logs)
    match.log.extend(turn_ctx.opening_pet_logs)
    match.log.extend(turn_ctx.deferred_pet_pre_action_logs)
    dealt1_data = (
        {"hp_damage": 0, "absorbed": 0, "absorbed_breakdown": [], "instances": [], "mindgames_healing": 0, "mindgames_healing_gained": 0}
        if result1.get("skip_direct_target_damage")
        else apply_damage(
            match.state[sids[0]],
            match.state[sids[1]],
            result1["damage"],
            sids[1],
            source_name_1,
            bool(result1.get("mindgames_flip_damage")),
            result1.get("damage_instances"),
            school=result1.get("school") or "physical",
            subschool=result1.get("subschool"),
            allow_redirect=ability_target_mode(ABILITIES.get(result1.get("ability_id", ""), {})) != "aoe_enemy",
            resolve_player_mitigation=bool(result1.get("requires_mitigation")),
            source_kind=normalize_damage_source_kind(
                result1.get("source_kind"), default=DAMAGE_SOURCE_DIRECT_ABILITY
            ),
            source_id=result1.get("ability_id"),
            critical_instances=result1.get("critical_instances", ()),
        )
    )
    dealt2_data = (
        {"hp_damage": 0, "absorbed": 0, "absorbed_breakdown": [], "instances": [], "mindgames_healing": 0, "mindgames_healing_gained": 0}
        if result2.get("skip_direct_target_damage")
        else apply_damage(
            match.state[sids[1]],
            match.state[sids[0]],
            result2["damage"],
            sids[0],
            source_name_2,
            bool(result2.get("mindgames_flip_damage")),
            result2.get("damage_instances"),
            school=result2.get("school") or "physical",
            subschool=result2.get("subschool"),
            allow_redirect=ability_target_mode(ABILITIES.get(result2.get("ability_id", ""), {})) != "aoe_enemy",
            resolve_player_mitigation=bool(result2.get("requires_mitigation")),
            source_kind=normalize_damage_source_kind(
                result2.get("source_kind"), default=DAMAGE_SOURCE_DIRECT_ABILITY
            ),
            source_id=result2.get("ability_id"),
            critical_instances=result2.get("critical_instances", ()),
        )
    )
    dealt1 = int(dealt1_data.get("hp_damage", 0) or 0)
    dealt2 = int(dealt2_data.get("hp_damage", 0) or 0)
    total_dealt_by_actor = {sids[0]: dealt1, sids[1]: dealt2}
    # A resource gain from damage is one grant, made once every hit of the cast
    # has landed. Each hit keeps a place for its part next to its own number.
    gain_cues_by_actor: Dict[str, GainCues] = {sid: [] for sid in sids}
    shield_gain_cues: Dict[str, GainCues] = {sid: [] for sid in sids}
    absorbed_by_actor = dict.fromkeys(sids, 0)

    def record_gain_hit(sid: str, packet: DamageApplicationResult) -> None:
        if packet.get("mindgames_healing"):
            return
        actor = match.state[sid]
        if packet["hp_damage"]:
            gain_cues_by_actor[sid].extend(reserve_gain_cues(actor, packet["instances"]))
        ability = ABILITIES.get(results[sid].get("ability_id"), {})
        if "damage_with_absorbed" in ability.get("resource_gain_on_dealt", {}).values():
            absorbed_by_actor[sid] += packet["absorbed"]
            shield_gain_cues[sid].extend(reserve_gain_cues(actor, packet["instances"], include_absorbed=True))

    record_gain_hit(sids[0], dealt1_data)
    record_gain_hit(sids[1], dealt2_data)

    # Direct-action damage totals credit actual post-application HP damage
    # only: absorbed, immune, redirect-adjusted, and Mindgames-converted
    # portions contribute exactly what landed (a full conversion credits 0).
    # Queued procs, DoT ticks, AoE pet damage, pet attacks, and SoV explosions
    # keep their own separate hp_damage-based crediting sites.
    for sid, dealt_amount in ((sids[0], dealt1), (sids[1], dealt2)):
        if dealt_amount > 0:
            totals = combat_totals_entry(match.combat_totals, sid)
            totals["damage"] += dealt_amount

    def landed_on(cast: ActionResult, hit: DamageApplicationResult) -> PlayerState | PetState | None:
        """Return who the cast's hit landed on, or None after a miss, a dodge or an immune hit.

        The amount never decides this. A hit that a shield took whole, or that
        Mindgames turned into healing, has landed.
        """
        recipient = hit.get("recipient") or cast.get("landed_recipient")
        if recipient is None or is_damage_immune(recipient, "physical" if cast["school"] == "physical" else "magic"):
            return None
        return recipient

    def burst_dots(
        actor_sid: str,
        cast: ActionResult,
        hit: DamageApplicationResult,
        pet_label: str | None = None,
    ) -> str:
        """Burst the listed DoTs on whoever was hit and return the sentence for the log, if any."""
        ability = ABILITIES.get(cast.get("ability_id"), {})
        listed = ability.get("burst_dots", ())
        if not listed:
            return ""
        recipient = landed_on(cast, hit)
        if recipient is None:
            return ""
        label = pet_label or _entity_log_label(recipient)
        names, damages, flips = [], [], []
        for effect_id in listed:
            effect = get_effect(recipient, effect_id)
            if not effect or is_damage_immune(recipient, "physical" if effect["school"] == "physical" else "magic"):
                continue
            incoming = remaining_dot_damage(recipient, effect)
            remove_effect(recipient, effect_id)
            packet = apply_damage(
                match.state[actor_sid], recipient, incoming, label, effect["name"],
                cast.get("mindgames_flip_damage", False), school=effect["school"], subschool=effect.get("subschool"),
                allow_redirect=False, resolve_non_player_mitigation=False,
                source_kind=DAMAGE_SOURCE_DOT_TICK, source_id=effect_id,
            )
            record_gain_hit(actor_sid, packet)
            total_dealt_by_actor[actor_sid] += packet["hp_damage"]
            combat_totals_entry(match.combat_totals, actor_sid)["damage"] += packet["hp_damage"]
            names.append(effect["name"])
            # Each amount carries its own shield note and cues.
            damages.append(format_damage_log("__DMG_0__ damage", packet) + status_cue(recipient, effect_id))
            flips.append(mindgames_flip_suffix(packet))
        if not names:
            return ""
        return f"{', '.join(names)} breaks out on {label} for {' and '.join(damages)}!{''.join(flips)}"

    # Attached DoTs with their own ``log`` that landed: recipient, label of the hit, cue.
    landed_dots: dict[str, list[tuple[PlayerState | PetState, str | None, str]]] = {sid: [] for sid in sids}

    def apply_direct_damage_dot(
        actor_sid: str,
        result: Dict[str, Any],
        damage_data: Dict[str, Any],
        *,
        log: list[str],
        pet_label: str | None = None,
    ) -> None:
        ability = ABILITIES.get(result.get("ability_id", ""), {})
        dot_data = ability.get("dot") or {}
        if not dot_data:
            return
        target = landed_on(result, damage_data)
        if target is None or (isinstance(target, PetState) and target.hp <= 0):
            return
        # A DoT sized by the damage dealt has nothing to work with behind a shield.
        trigger_total = int(damage_data.get("hp_damage", 0) or 0) + int(damage_data.get("mindgames_healing", 0) or 0)
        if dot_data.get("from_dealt_damage") and trigger_total <= 0:
            return
        dot_id = dot_data["id"]
        if dot_data.get("from_dealt_damage"):
            tick_damage = max(1, trigger_total // int(dot_data["duration"]))
        else:
            tick_damage = dot_tick_damage(
                match.state[actor_sid], dot_data, r, float(result.get("dot_damage_multiplier", 1.0) or 1.0)
            )
        refreshed = apply_ability_dot(target, ability, tick_damage=tick_damage, source_sid=actor_sid)
        applied_dot = get_effect(target, dot_id)
        cue = status_cue(target, dot_id)
        resolved_target_label = _entity_log_label(target)
        if dot_data.get("log"):
            # An area attack is still reaching the pets, so log_landed_dots() writes this.
            landed_dots[actor_sid].append((target, pet_label, cue))
        elif dot_id == "dragon_roar_bleed":
            log.append(f"Dragon Roar applies bleed on {resolved_target_label}." + cue)
        elif dot_id == "wildfire_burn":
            verb = "refreshes" if refreshed else "applies"
            log.append(f"Wildfire Bomb {verb} Wildfire Burn on {resolved_target_label}." + cue)
        else:
            verb = "refreshes" if refreshed else "applies"
            log.append(f"{participant_ref(actor_sid)} {verb} {effect_name(dot_id)} for {damage_phrase(tick_damage, applied_dot)} per turn." + cue)

    def log_landed_dots(actor_sid: str) -> None:
        """End the cast line with one sentence for everyone the cast put its DoT on."""
        landed = landed_dots[actor_sid]
        if not landed:
            return
        ability = ABILITIES[results[actor_sid]["ability_id"]]
        recipient, label, _ = landed[0]
        if ability_target_mode(ability) == "aoe_enemy":
            # Name the pets only when the champion got away.
            label = "enemies" if isinstance(recipient, PlayerState) else ", ".join(name for _, name, _ in landed)
        text = dot_log_text(ability["dot"]["log"], actor_sid, recipient, label)
        action_logs[actor_sid][0] += f" {text}{''.join(cue for *_, cue in landed)}"

    def append_extra_logs(actor_sid: str, target_sid: str, result: Dict[str, Any]) -> None:
        for entry in result.get("extra_logs", []) or []:
            if isinstance(entry, str):
                secondary_logs[actor_sid].append(entry)
                continue
            if not isinstance(entry, dict) or entry.get("type") != "damage_event":
                continue
            incoming = int(entry.get("incoming", 0) or 0)
            if incoming <= 0:
                continue
            damage_instances = entry.get("damage_instances")
            if isinstance(damage_instances, list):
                normalized_instances = [max(0, int(value or 0)) for value in damage_instances]
            else:
                normalized_instances = [incoming]
            dealt_data = apply_damage(
                match.state[actor_sid],
                match.state[target_sid],
                incoming,
                target_sid,
                str(entry.get("source_name") or "attack"),
                bool(result.get("mindgames_flip_damage")),
                normalized_instances,
                school=str(entry.get("school") or "physical"),
                subschool=entry.get("subschool"),
                allow_redirect=ability_target_mode(ABILITIES.get(result.get("ability_id", ""), {})) != "aoe_enemy",
                resolve_player_mitigation=bool(entry.get("requires_player_mitigation")),
                source_kind=normalize_damage_source_kind(
                    entry.get("source_kind"), default=DAMAGE_SOURCE_ON_HIT_PROC
                ),
            )
            dealt_amount = int(dealt_data.get("hp_damage", 0) or 0)
            if dealt_amount > 0:
                totals = combat_totals_entry(match.combat_totals, actor_sid)
                totals["damage"] += dealt_amount
                total_dealt_by_actor[actor_sid] = int(total_dealt_by_actor.get(actor_sid, 0) or 0) + dealt_amount
            record_gain_hit(actor_sid, dealt_data)
            formatted = format_damage_log(str(entry.get("log_template") or ""), dealt_data)
            formatted = f"{formatted}{mindgames_flip_suffix(dealt_data)}"
            if formatted:
                secondary_logs[actor_sid].append(formatted)

    def finalize_actor_result(
        actor_sid: str,
        target_sid: str,
        result: Dict[str, Any],
        dealt_data: Dict[str, Any],
    ) -> None:
        result_log = format_damage_log(result["log"], dealt_data, result.get("critical_instances"))
        result_log = f"{result_log}{mindgames_flip_suffix(dealt_data)}"
        burst = burst_dots(actor_sid, result, dealt_data)
        if burst:
            # The whole burst reads as part of its cast, from the ability name on.
            ability = ABILITIES[result["ability_id"]]
            recipient = dealt_data.get("recipient") or result["landed_recipient"]
            burst_text = dot_log_text(ability.get("burst_log", "."), actor_sid, recipient)
            result_log = f"{continue_cast_line(result_log, ability, burst_text)} {burst}"
        if result_log:  # A deferred dispel gets its only line after both casts.
            action_logs[actor_sid].append(result_log)
        redirect_log = dealt_data.get("redirect_log") or result.get("redirect_log")
        if redirect_log:
            action_logs[actor_sid].append(str(redirect_log))
        append_extra_logs(actor_sid, target_sid, result)
        apply_direct_damage_dot(
            actor_sid,
            result,
            dealt_data,
            log=action_logs[actor_sid],
        )

    # Finalization still applies queued damage and rolls attached DoTs in P1/P2
    # order. Only reorder completed strings, before assigning log sequences.
    finalize_actor_result(sids[0], sids[1], result1, dealt1_data)
    finalize_actor_result(sids[1], sids[0], result2, dealt2_data)

    deferred_dispel_logs: list[str] = []
    if result1.get("deferred"):
        result1 = resolve_action(sids[0], sids[1], a1)
        if result1.get("log"):
            deferred_dispel_logs.append(result1["log"])
    if result2.get("deferred"):
        result2 = resolve_action(sids[1], sids[0], a2)
        if result2.get("log"):
            deferred_dispel_logs.append(result2["log"])

    # Immunity cleanses and Mass Dispel have now committed their removals.
    # A dispel is a reaction, independent of the next scheduled DoT tick.
    for bearer, effect in turn_ctx.dispels:
        caster = match.state.get(effect.get("source_sid"))
        if caster is None:
            continue
        raw = dot_tick_damage(caster, effect["dispel_damage"], r, 1.0)
        packet = apply_damage(
            caster, bearer, raw, bearer.sid, effect["name"],
            mindgames_flip_damage=has_effect(caster, "mindgames"),
            school=effect["school"], subschool=effect.get("subschool"),
            allow_redirect=False, resolve_player_mitigation=True,
            source_kind=DAMAGE_SOURCE_DISPEL, source_id=effect["id"],
        )
        combat_totals_entry(match.combat_totals, caster.sid)["damage"] += packet["hp_damage"]
        line = f"{participant_ref(bearer.sid)} suffers __DMG_0__ damage from the dispelled {effect['name']}."
        deferred_dispel_logs.append(format_damage_log(line, packet) + mindgames_flip_suffix(packet))

    for actor_sid, target_sid, result in ((sids[0], sids[1], result1), (sids[1], sids[0], result2)):
        ability = ABILITIES.get(result.get("ability_id", ""), {})
        if ability_target_mode(ability) != "aoe_enemy":
            continue
        incoming = int(result.get("aoe_raw_damage", result.get("aoe_incoming_damage", result.get("damage", 0))) or 0)
        if incoming <= 0:
            continue
        raw_instances = result.get("aoe_raw_damage_instances")
        aoe_result = resolve_aoe_enemy_attack(
            actor_sid,
            target_sid,
            incoming,
            ability.get("name", "AoE"),
            result.get("school") or "physical",
            result.get("subschool"),
            mindgames_flip_damage=bool(result.get("mindgames_flip_damage")),
            skip_champion=True,
            critical=result.get("aoe_critical", False),
            damage_instances=raw_instances if isinstance(raw_instances, list) else None,
            max_targets=ability.get("max_targets"),
            source_kind=normalize_damage_source_kind(
                result.get("source_kind"), default=DAMAGE_SOURCE_DIRECT_ABILITY
            ),
            source_id=result.get("ability_id"),
            reserve_cast_gain=True,
        )
        pet_damage = int(aoe_result.get("pet_total_damage", 0) or 0)
        if pet_damage > 0:
            totals = combat_totals_entry(match.combat_totals, actor_sid)
            totals["damage"] += pet_damage
            total_dealt_by_actor[actor_sid] = int(total_dealt_by_actor.get(actor_sid, 0) or 0) + pet_damage
        if ability.get("dot") or ability.get("burst_dots"):
            for pet_label, pet_result in aoe_result.get("pet_hits", []):
                burst = burst_dots(actor_sid, result, pet_result, pet_label)
                if burst:
                    secondary_logs[actor_sid].append(burst)
                apply_direct_damage_dot(
                    actor_sid, result, pet_result, log=secondary_logs[actor_sid], pet_label=pet_label
                )

    for sid in sids:
        log_landed_dots(sid)

    # These reactions use damage from both completed casts, including procs.
    # Showing them earlier can hide an HP change or spend a shield out of order.
    post_damage_logs: dict[str, list[str]] = {sid: [] for sid in sids}
    for actor_sid, result in ((sids[0], result1), (sids[1], result2)):
        ability_id = str(result.get("ability_id", "") or "")
        ability = ABILITIES.get(ability_id, {})
        _resolve_actor_post_damage_reactions_stage(
            actor_sid=actor_sid,
            dealt=int(total_dealt_by_actor.get(actor_sid, 0) or 0),
            ability_id=ability_id,
            ability=ability,
            actor=match.state[actor_sid],
            resolve_player_produced_healing=resolve_current_player_produced_healing,
            grant_resource=grant_resource,
            combat_totals=match.combat_totals,
            log=post_damage_logs[actor_sid],
            gain_cues=gain_cues_by_actor[actor_sid],
            absorbed=absorbed_by_actor[actor_sid],
            shield_gain_cues=shield_gain_cues[actor_sid],
            resource_challenger_mode=result.get("resource_challenger_mode"),
        )

    # Decide for both casters before either backlash lands, and after a drain may
    # have saved its target. Otherwise the result would depend on who is player 1.
    backlash_by_actor = {}
    for actor_sid, result, hit in ((sids[0], result1, dealt1_data), (sids[1], result2, dealt2_data)):
        ability = ABILITIES.get(str(result.get("ability_id") or ""), {})
        backlash = int(total_dealt_by_actor.get(actor_sid, 0) * ability.get("backlash_from_damage", 0))
        recipient = hit.get("recipient")
        if recipient is None or backlash <= 0:
            continue
        if (recipient.hp if isinstance(recipient, PetState) else recipient.res.hp) > 0:
            backlash_by_actor[actor_sid] = (ability, backlash)
    backlash_logs = {
        sid: _resolve_backlash(match.state[sid], ability, backlash, apply_damage=apply_damage, absorb_suffix=absorb_suffix)
        for sid, (ability, backlash) in backlash_by_actor.items()
    }

    def display_priority(sid: str) -> int:
        defenses = turn_ctx.immediate_contexts[sid].get("pre_resolved_self_effects", {})
        if any((sid, effect_id) in blocked_by for effect_id in defenses):
            return 0
        return _action_log_priority(ABILITIES.get(cast_ids[sid], {}), has_reaction=bool(post_damage_logs[sid]) or sid in backlash_logs)

    def follows_pet_action(sid: str, owner_sid: str) -> bool:
        """True when ``owner_sid``'s action on their own pets settled who ``sid``'s cast landed on."""
        pets = turn_ctx.pet_actions.get(owner_sid, [])
        owner = match.state[owner_sid]
        landed = [each for each in turn_ctx.landings.get(sid, []) if each is owner or getattr(each, "owner_sid", None) == owner_sid]
        if not pets or not landed:
            return False
        immediate, pets_immediate = (bool(turn_ctx.immediate_contexts[each].get("resolved")) for each in (sid, owner_sid))
        if immediate and not (pets_immediate and owner_sid == first_sid):
            return False  # It had landed before the pets changed.
        if any(pet is each for pet in pets for each in landed):
            return True
        if ability_target_mode(ABILITIES.get(cast_ids[sid], {})) == "aoe_enemy":
            return any(owner.pets.get(pet.id) is not pet for pet in pets)  # One target fewer.
        return owner_sid in turn_ctx.moved_guards

    # The casts enter the log only now, because their hits show the gains above.
    # Casts with a fixed order are shown in it, so a dodge comes before the
    # Typhoon or Mindgames that it stopped. A pet that was called, sent away,
    # changed or healed is shown before the hit whose target that decided.
    # Weapon procs and pets hit stay right below their cast. The shared damage
    # and AoE helpers then write directly to the chronological log.
    order = (first_sid, second_sid) if fixed_order else tuple(sorted(sids, key=display_priority))
    if not fixed_order and follows_pet_action(*order) and not follows_pet_action(*reversed(order)):
        order = order[::-1]
    for sid in order:
        match.log.extend(action_logs[sid])
        match.log.extend(secondary_logs.pop(sid))
    # Deferred dispels must follow the same-turn effects they can remove.
    match.log.extend(deferred_dispel_logs)
    for sid in sids:
        match.log.extend(post_damage_logs[sid])
    match.log.extend(backlash_logs.values())

    end_of_turn_result = resolve_end_of_turn_stage(
        match=match,
        sids=tuple(sids),
        rng=r,
        turn_ctx=turn_ctx,
        apply_damage=apply_damage,
        resolve_player_produced_healing=resolve_current_player_produced_healing,
        absorb_suffix=absorb_suffix,
        mindgames_flip_suffix=mindgames_flip_suffix,
        should_miss_due_to_stealth=should_miss_due_to_stealth,
        untargetable_miss_log=untargetable_miss_log,
        can_evasion_force_miss=can_evasion_force_miss,
        single_target_miss_active=single_target_miss_active,
        single_target_miss_log=single_target_miss_log,
        flush_deferred_stealth_break_logs=flush_deferred_stealth_break_logs,
        flush_deferred_damage_reaction_logs=flush_deferred_damage_reaction_logs,
        resolve_dot_tick=resolve_dot_tick,
        tick_cooldowns=tick_cooldowns,
        reset_cooldown=reset_cooldown,
        trigger_shield_of_vengeance_explosion=trigger_shield_of_vengeance_explosion,
    )
    p1_alive = end_of_turn_result.p1_alive
    p2_alive = end_of_turn_result.p2_alive
    both_alive = end_of_turn_result.both_alive

    # Show broken control before announcing what the freed champion can cast.
    match.log.extend(deferred_break_on_damage_logs)

    execute_ability = ABILITIES.get("execute", {})
    execute_threshold = execute_ability.get("requires_target_hp_below")
    if execute_threshold is not None and both_alive:
        for sid in sids:
            ps = match.state[sid]
            opponent_sid = sids[1] if sid == sids[0] else sids[0]
            opponent = match.state[opponent_sid]
            if ps.build.class_id != "warrior":
                continue
            if is_on_cooldown(ps, "execute", execute_ability):
                continue
            if cannot_act(ps):
                continue
            if opponent.res.hp / max(1, opponent.res.hp_max) >= float(execute_threshold):
                continue
            ok, _ = can_pay_costs(ps, ability_costs(ps, "execute", execute_ability))
            if ok:
                match.log.append(f"{participant_ref(sid)} Can Use Execute!")

    death_ability = ABILITIES.get("death", {})
    if death_ability and both_alive:
        for sid in sids:
            ps = match.state[sid]
            opponent_sid = sids[1] if sid == sids[0] else sids[0]
            opponent = match.state[opponent_sid]
            if ps.build.class_id != "priest":
                continue
            if is_on_cooldown(ps, "death", death_ability):
                continue
            if cannot_act(ps):
                continue
            if not death_damage_doubled(opponent):
                continue
            ok, _ = can_pay_costs(ps, ability_costs(ps, "death", death_ability))
            if ok:
                match.log.append(f"{participant_ref(sid)} Shadow Word: Death Damage will be Doubled!")

    # A stolen ability is announced once, at the end of the turn it was stolen.
    if both_alive:
        match.log.extend(steal_reminders)

    # Astral Shift closes the turn, after any other next-turn reminders.
    if both_alive:
        for sid, opponent_sid in ((sids[0], sids[1]), (sids[1], sids[0])):
            ps = match.state[sid]
            if cannot_act(ps):
                continue
            if ability_selection_error(ps, match.state[opponent_sid], "astral_shift", private=False) is None:
                match.log.append(f"{participant_ref(sid)} can use Astral Shift!")

    # Check for winners after all turn resolution (pet phase, end-of-turn, and deferred logs)
    if not both_alive:
        match.phase = "ended"
        # Viewer-relative token template; sockets.snapshot_for() fills the
        # placeholders per viewer (T = completed resolved turns, *PH = pet
        # healing, *DPT = damage per turn with one decimal place).
        match.log.append(
            "Post-Combat Summary|T:{turns}|FD:{friendly_damage}|FH:{friendly_healing}|"
            "FPH:{friendly_pet_healing}|FDPT:{friendly_dpt}|"
            "ED:{enemy_damage}|EH:{enemy_healing}|"
            "EPH:{enemy_pet_healing}|EDPT:{enemy_dpt}"
        )
        if p1_alive and not p2_alive:
            match.winner = sids[0]
            match.log.append(f"{participant_ref(sids[0])} wins the duel.")
        elif p2_alive and not p1_alive:
            match.winner = sids[1]
            match.log.append(f"{participant_ref(sids[1])} wins the duel.")
        else:
            match.winner = None
            match.log.append("Double KO. No winner.")

    match.submitted.clear()
    match.turn += 1
    if both_alive:
        prepare_equipment_turn(match)
    match.last_resolved_key = payload_key


def _debug_summon_imps(match: MatchState, enemy_ability: str) -> None:
    """Set up three surviving targets for the AoE log checks only."""
    owner, enemy = match.players
    for _ in range(3):
        match.state[owner].cooldowns["summon_imp"] = []
        submit_action(match, owner, {"ability_id": "summon_imp"})
        submit_action(match, enemy, {"ability_id": enemy_ability})
        resolve_turn(match)
    assert len(match.state[owner].pets) == 3
    for pet in match.state[owner].pets.values():
        pet.hp = pet.hp_max = 50


def debug_simulate_swipe_aoe_on_imps() -> Dict[str, Any]:
    """
    Debug/integration helper for the pets+AoE pipeline.

    Scenario:
    - p1 warlock summons 3 imps
    - p2 druid enters bear form and uses Swipe

    Verifies:
    - Swipe applies to champion + all imps
    - imps lose HP (not instantly removed)
    - logs are in deterministic order (champion line first, then imp_1..imp_3)
    - pets are removed only when hp <= 0 (checked by repeatedly swiping until at least one imp dies)
    """
    p1 = "p1_warlock"
    p2 = "p2_druid"
    match = MatchState(room_id="debug", players=[p1, p2], phase="combat", seed=1337)
    match.picks[p1] = PlayerBuild(class_id="warlock")
    match.picks[p2] = PlayerBuild(class_id="druid")
    apply_prep_build(match)

    _debug_summon_imps(match, "bear")
    submit_action(match, p1, {"ability_id": "healthstone"})
    submit_action(match, p2, {"ability_id": "swipe"})
    resolve_turn(match)

    warlock = match.state[p1]
    assert len(warlock.pets) == 3, "Expected 3 imps after first swipe (no instant AoE removal)."

    imp_ids = sorted(warlock.pets.keys())
    imp_hps = [warlock.pets[pid].hp for pid in imp_ids]
    imp_max = [warlock.pets[pid].hp_max for pid in imp_ids]
    assert all(hp < mx for hp, mx in zip(imp_hps, imp_max)), "Expected each imp to lose HP from Swipe."

    swipe_hits = [line for line in match.log if "Swipe hits" in line]
    assert len(swipe_hits) == 3
    for ordinal, line in enumerate(swipe_hits, 1):
        assert line.startswith(f"Swipe hits {participant_ref(p1)}'s Imp (imp{ordinal}) for "), line

    # Keep swiping with cooldown reset until at least one imp dies.
    # This validates removal only at hp <= 0 through damage application.
    imp_died = False
    for _ in range(20):
        druid = match.state[p2]
        druid.cooldowns["swipe"] = []
        submit_action(match, p1, {"ability_id": "pass_turn"})
        submit_action(match, p2, {"ability_id": "swipe"})
        resolve_turn(match)
        if f"{participant_ref(p1)}'s Imp dies." in match.log[-20:]:
            imp_died = True
            break

    assert imp_died, "Expected at least one imp death after repeated Swipe damage."

    return {
        "turn": match.turn,
        "remaining_imps": sorted(match.state[p1].pets.keys()),
        "recent_logs": match.log[-20:],
    }


def debug_simulate_swipe_vs_immune_champion_pets() -> Dict[str, Any]:
    """
    Debug helper validating AoE routing when the champion is immune_all.

    Scenario:
    - p1 warlock summons 3 imps
    - p2 druid enters bear form
    - p1 champion receives Ice Block (immune_all)
    - p2 uses Swipe

    Verifies:
    - champion takes 0 HP damage from Swipe due to immune_all
    - each imp takes the same AoE incoming damage for that cast
    - deterministic pet ordering and no premature pet removal
    """
    p1 = "p1_warlock"
    p2 = "p2_druid"
    match = MatchState(room_id="debug", players=[p1, p2], phase="combat", seed=4242)
    match.picks[p1] = PlayerBuild(class_id="warlock")
    match.picks[p2] = PlayerBuild(class_id="druid")
    apply_prep_build(match)

    _debug_summon_imps(match, "bear")

    warlock = match.state[p1]
    assert len(warlock.pets) == 3, "Expected 3 imps before immune AoE test."

    apply_effect_by_id(warlock, "iceblock", overrides={"duration": 1})
    hp_before = warlock.res.hp
    imp_ids = sorted(warlock.pets.keys())
    imp_hp_before = {pid: warlock.pets[pid].hp for pid in imp_ids}

    submit_action(match, p1, {"ability_id": "healthstone"})
    submit_action(match, p2, {"ability_id": "swipe"})
    resolve_turn(match)

    warlock_after = match.state[p1]
    assert warlock_after.res.hp == hp_before, "Expected champion HP damage to be 0 under immune_all."

    imp_deltas = []
    for pid in imp_ids:
        assert pid in warlock_after.pets, "Expected imps to remain unless hp <= 0."
        delta = imp_hp_before[pid] - warlock_after.pets[pid].hp
        imp_deltas.append(delta)

    assert all(delta > 0 for delta in imp_deltas), "Expected each imp to take AoE damage."
    assert len(set(imp_deltas)) == 1, "Expected each imp to take the same AoE incoming damage."

    swipe_hits = [line for line in match.log if "Swipe hits" in line]
    assert len(swipe_hits) == 3
    for ordinal, line in enumerate(swipe_hits, 1):
        assert line.startswith(f"Swipe hits {participant_ref(p1)}'s Imp (imp{ordinal}) for "), line

    return {
        "champion_hp_before": hp_before,
        "champion_hp_after": warlock_after.res.hp,
        "pet_damage": {pid: imp_deltas[idx] for idx, pid in enumerate(imp_ids)},
        "recent_logs": match.log[-20:],
    }


def debug_simulate_aoe_normalization_suite() -> Dict[str, Any]:
    """
    End-to-end deterministic checks for normalized aoe_enemy routing.

    Verifies:
    - Swipe and Dragon Roar both use champion-first then sorted pet fanout.
    - Champion immune_all does not prevent pet AoE damage.
    - Shield of Vengeance explosion damages enemy pets.
    - Dragon Roar bleed is applied to champion and AoE-hit pets.
    """

    # Swipe tests champion immunity. Dragon Roar needs a susceptible champion for bleed.
    p1 = "p1_warlock"
    p2 = "p2_warrior"
    match = MatchState(room_id="debug_aoe_norm", players=[p1, p2], phase="combat", seed=9001)
    match.picks[p1] = PlayerBuild(class_id="warlock")
    match.picks[p2] = PlayerBuild(class_id="warrior")
    apply_prep_build(match)

    _debug_summon_imps(match, "pass_turn")

    # Swap warrior to druid-like swipe cast via direct ability use is class-gated, so run Swipe with a druid actor in a separate match.
    p1s = "p1_warlock"
    p2s = "p2_druid"
    swipe_match = MatchState(room_id="debug_swipe", players=[p1s, p2s], phase="combat", seed=9002)
    swipe_match.picks[p1s] = PlayerBuild(class_id="warlock")
    swipe_match.picks[p2s] = PlayerBuild(class_id="druid")
    apply_prep_build(swipe_match)
    _debug_summon_imps(swipe_match, "bear")

    warlock_swipe = swipe_match.state[p1s]
    apply_effect_by_id(warlock_swipe, "iceblock", overrides={"duration": 1})
    swipe_imp_ids = sorted(warlock_swipe.pets.keys())
    swipe_imp_before = {pid: warlock_swipe.pets[pid].hp for pid in swipe_imp_ids}
    hp_before = warlock_swipe.res.hp
    submit_action(swipe_match, p1s, {"ability_id": "healthstone"})
    submit_action(swipe_match, p2s, {"ability_id": "swipe"})
    resolve_turn(swipe_match)
    warlock_swipe_after = swipe_match.state[p1s]
    assert warlock_swipe_after.res.hp == hp_before, "Swipe should not damage immune champion."
    swipe_deltas = [swipe_imp_before[pid] - warlock_swipe_after.pets[pid].hp for pid in swipe_imp_ids]
    assert all(delta > 0 for delta in swipe_deltas), "Swipe should still damage all pets while champion is immune."
    assert len(set(swipe_deltas)) == 1, "Swipe should deal same AoE incoming damage to all pets."

    # Dragon Roar AoE + bleed applies to champion and pets.
    warlock = match.state[p1]
    warrior = match.state[p2]
    warrior.stats["acc"] = 999
    warrior.res.rage = warrior.res.rage_max
    imp_ids = sorted(warlock.pets.keys())
    imp_before = {pid: warlock.pets[pid].hp for pid in imp_ids}

    submit_action(match, p1, {"ability_id": "healthstone"})
    submit_action(match, p2, {"ability_id": "dragon_roar"})
    resolve_turn(match)
    warlock_after = match.state[p1]
    deltas = [imp_before[pid] - warlock_after.pets[pid].hp for pid in imp_ids]
    assert deltas and all(delta > 0 for delta in deltas), "Dragon Roar should AoE damage all pets."
    # Each pet rolls a separate bleed tick, so compare direct hit logs, not net HP.
    hits = [line for line in match.log if line.startswith(f"Dragon Roar hits {participant_ref(p1)}'s Imp ")]
    assert len(hits) == 3 and len({line.rsplit(" for ", 1)[1] for line in hits}) == 1
    assert has_effect(warlock_after, "dragon_roar_bleed"), "Dragon Roar bleed should be on enemy champion."

    # Ensure bleed was also applied to pets.
    for pid in sorted(warlock_after.pets.keys()):
        pet = warlock_after.pets[pid]
        assert any((fx.get("id") == "dragon_roar_bleed") for fx in (pet.effects or [])), "Dragon Roar bleed should apply to pets."

    # Scenario 2: Shield of Vengeance explosion now uses AoE fanout, respects blink-like untargetability,
    # and still hits pets.
    p1p = "p1_warlock"
    p2p = "p2_paladin"
    sov_match = MatchState(room_id="debug_sov", players=[p1p, p2p], phase="combat", seed=9010)
    sov_match.picks[p1p] = PlayerBuild(class_id="warlock")
    sov_match.picks[p2p] = PlayerBuild(class_id="paladin")
    apply_prep_build(sov_match)

    _debug_summon_imps(sov_match, "pass_turn")

    wlk = sov_match.state[p1p]
    imp_ids_sov = sorted(wlk.pets.keys())
    imp_before_sov = {pid: wlk.pets[pid].hp for pid in imp_ids_sov}

    # Force deterministic explosion payload and tick into expiration turn.
    pal = sov_match.state[p2p]
    apply_effect_by_id(wlk, "blink", overrides={"duration": 1, "miss_log": "Target returned to their dark ward — Miss."})
    apply_effect_by_id(pal, "shield_of_vengeance", overrides={"duration": 1, "absorbed": 30})
    sov_fx = get_effect(pal, "shield_of_vengeance")
    assert sov_fx is not None, "Expected Shield of Vengeance effect to be active."
    hp_before_sov = wlk.res.hp

    submit_action(sov_match, p1p, {"ability_id": "pass_turn"})
    submit_action(sov_match, p2p, {"ability_id": "pass_turn"})
    resolve_turn(sov_match)

    wlk_after = sov_match.state[p1p]
    imp_after_sov = {pid: wlk_after.pets[pid].hp for pid in imp_ids_sov if pid in wlk_after.pets}
    sov_damaged_pets = [pid for pid in imp_ids_sov if pid in imp_after_sov and imp_after_sov[pid] < imp_before_sov[pid]]
    assert sov_damaged_pets, "Shield of Vengeance explosion should damage enemy pets."
    assert wlk_after.res.hp == hp_before_sov, "Shield of Vengeance explosion should respect blink-like untargetability."

    dragon_roar_lines = [line for line in match.log if "Dragon Roar" in line]
    assert any((f"Dragon Roar hits {participant_ref(p1)}'s Imp (imp1)" in line) for line in dragon_roar_lines), (
        "Dragon Roar pet fanout should identify owners by participant reference."
    )

    sov_lines = sov_match.log[sov_match.log.index("Shield of Vengeance explodes!"):]
    assert any((f"{participant_ref(p1p)} returned to their dark ward — Miss." in line) for line in sov_lines), (
        "Shield of Vengeance explosion should log blink-like untargetable misses for the champion."
    )
    assert not any((f"Shield of Vengeance hits {participant_ref(p1p)} for" in line) for line in sov_lines), (
        "Shield of Vengeance champion hit should be skipped while blink-like untargetability is active."
    )
    assert any((f"Shield of Vengeance hits {participant_ref(p1p)}'s Imp (imp1)" in line) for line in sov_lines), (
        "Shield of Vengeance pet fanout should identify owners by participant reference."
    )

    return {
        "swipe_pet_damage": {pid: swipe_deltas[idx] for idx, pid in enumerate(swipe_imp_ids)},
        "dragon_roar_pet_damage": {pid: deltas[idx] for idx, pid in enumerate(imp_ids)},
        "shield_of_vengeance_pets_hit": sov_damaged_pets,
        "dragon_roar_bleed_on_champion": has_effect(warlock_after, "dragon_roar_bleed"),
        "recent_logs": {
            "swipe": swipe_match.log[-12:],
            "dragon_roar": match.log[-12:],
            "shield_of_vengeance": sov_match.log[-18:],
        },
    }
