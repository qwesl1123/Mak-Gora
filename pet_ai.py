from functools import partial
from typing import Callable

from .combat_log import damage_phrase, displayed_damage, participant_ref, without_marks
from ..content.pets import PETS
from .damage_types import DAMAGE_SOURCE_PET
from .dice import roll
from .models import combat_totals_entry
from .rules import base_damage, hit_chance
from .effects import (
    mitigate_damage,
    modify_stat,
    has_flag,
    get_cant_act_reason,
    damage_immunity_source,
    immunity_log,
    is_damage_immune,
    apply_ability_dot,
    apply_effect_by_id,
    build_effect,
    effect_template,
    forced_single_target_miss_log,
    has_effect,
    remove_effect,
    single_target_redirect_pet,
    harmful_effect_block,
    healing_event,
    pet_changed_cue,
    pet_gone_cue,
    resource_cue,
    status_cue,
    apply_player_healing,
    can_receive_healing,
    apply_player_hp_sacrifice,
    grant_player_resource,
)


def _damage_after_reduction(
    raw: int,
    enemy,
    school: str,
    subschool: str | None = None,
) -> int:
    normalized = "magical" if school == "magic" else school
    if normalized == "physical":
        reduced = mitigate_damage(raw, enemy, "physical")
        if is_damage_immune(enemy, "physical"):
            return 0
    else:
        reduced = mitigate_damage(raw, enemy, "magic", subschool=subschool)
        if is_damage_immune(enemy, "magic"):
            return 0
    return reduced


def _pet_log(owner_sid, pet, action_text: str, result_text: str | None = None) -> str:
    base = f"{participant_ref(owner_sid)}'s {pet.name} {action_text}"
    sentence = base if without_marks(base).endswith("!") else f"{base}."
    if not result_text:
        return sentence
    if result_text.startswith("for "):
        return f"{base} {result_text}"
    return f"{sentence} {result_text}"


def _template_action_text(pet, *, action_key: str | None = None, special_id: str | None = None, fallback: str = "attacks") -> str:
    template = PETS.get(pet.template_id, {})
    if special_id:
        special_data = ((template.get("specials") or {}).get(special_id) or {})
        return str(special_data.get("action_text") or fallback)
    if action_key:
        action_data = (template.get(action_key) or {})
        return str(action_data.get("action_text") or fallback)
    return str(template.get("action_text") or fallback)


def _pet_special(pet) -> tuple[str | None, dict]:
    template = PETS.get(pet.template_id, {})
    special_id = template.get("special_id")
    return special_id, ((template.get("specials") or {}).get(special_id) or {})


def _resolve_special_overrides(pet, overrides: dict | None) -> dict:
    resolved = dict(overrides or {})
    for key, value in list(resolved.items()):
        if value == "self.id":
            resolved[key] = pet.id
    return resolved


def _append_pet_log(match, line: str, deferred_logs: list[str] | None = None) -> None:
    if deferred_logs is not None:
        deferred_logs.append(line)
    else:
        match.log.append(line)


def _can_pay_pet_cost(pet, costs: dict | None) -> tuple[bool, str]:
    for key, amount in (costs or {}).items():
        cost = int(amount or 0)
        if cost <= 0:
            continue
        if int(getattr(pet, key, 0) or 0) < cost:
            return False, str(key)
    return True, ""


def _change_pet_resource(pet, key: str, amount: int) -> str:
    """Spend or restore a pet's resource within its limits. The returned cue goes on the text of what caused it."""
    before = int(getattr(pet, key, 0) or 0)
    after = max(0, before + amount)
    if amount > 0:
        after = min(after, int(getattr(pet, f"{key}_max", 0) or 0))
    setattr(pet, key, after)
    return resource_cue(pet, **{key: after - before})


def _pay_pet_cost(pet, costs: dict | None) -> str:
    """Pay what a committed action costs. Its cue belongs to the action, which can still miss."""
    paid = {key: int(amount or 0) for key, amount in (costs or {}).items()}
    return "".join(_change_pet_resource(pet, key, -cost) for key, cost in paid.items() if cost > 0)


def _build_pet_attack_ability(*, school: str, include_spell_tag: bool = False) -> dict:
    damage_type = "magic" if school != "physical" else "physical"
    tags = ["attack", damage_type]
    if include_spell_tag:
        tags.append("spell")
    return {"requires_target": True, "damage_type": damage_type, "tags": tags, "flat_damage": 1}


def _resolve_pet_targeting_and_hit(
    *,
    owner,
    enemy,
    pet,
    owner_sid,
    action_text: str,
    ability: dict,
    rng,
    match,
    stealth_targeting,
    should_miss_due_to_stealth,
    untargetable_miss_log,
    can_evasion_force_miss,
    single_target_miss_active,
    single_target_miss_log,
) -> bool:
    if should_miss_due_to_stealth(owner, enemy, ability, stealth_targeting):
        match.log.append(_pet_log(owner_sid, pet, action_text, "Target is stealthed — Miss!"))
        return False
    if has_flag(enemy, "untargetable"):
        match.log.append(_pet_log(owner_sid, pet, action_text, untargetable_miss_log(enemy)))
        return False
    if single_target_miss_active(enemy, ability):
        match.log.append(_pet_log(owner_sid, pet, action_text, single_target_miss_log()))
        return False
    if has_flag(enemy, "evade_all") and can_evasion_force_miss(ability, True):
        match.log.append(_pet_log(owner_sid, pet, action_text, "Target evades the attack — Miss!"))
        return False
    # Every pet attack is a hostile single-target one.
    forced_miss_log = forced_single_target_miss_log(pet) or ("Miss!" if has_flag(pet, "forced_miss") else None)
    if forced_miss_log:
        match.log.append(_pet_log(owner_sid, pet, action_text, forced_miss_log))
        return False
    accuracy = hit_chance(modify_stat(pet, "acc", _pet_stat(pet, "acc", 95)), modify_stat(enemy, "eva", enemy.stats.get("eva", 0)))
    if rng.randint(1, 100) > accuracy:
        match.log.append(_pet_log(owner_sid, pet, action_text, "Miss!"))
        return False
    return True


def _resolve_pet_damage_and_log(
    *,
    owner,
    enemy,
    pet,
    owner_sid,
    enemy_sid,
    label: str,
    action_text: str,
    school: str,
    subschool: str | None,
    raw_damage: int,
    match,
    apply_damage,
    absorb_suffix,
) -> dict:
    normalized_school = "magical" if school == "magic" else school
    guard = single_target_redirect_pet(enemy)
    immunity = damage_immunity_source(guard or enemy, "physical" if normalized_school == "physical" else "magic")
    if immunity is not None:
        match.log.append(_pet_log(owner_sid, pet, action_text, immunity_log(immunity)))
        return {"hp_damage": 0, "absorbed": 0, "total_incoming": 0, "source_kind": DAMAGE_SOURCE_PET}
    # apply_damage() mitigates a redirected packet for the guarding pet, so the
    # champion's own armor must not reduce it first.
    incoming = raw_damage if guard else _damage_after_reduction(
        raw_damage,
        enemy,
        normalized_school,
        subschool=subschool,
    )
    dealt = apply_damage(
        owner,
        enemy,
        incoming,
        enemy_sid,
        label,
        school=normalized_school,
        subschool=subschool,
        source_kind=DAMAGE_SOURCE_PET,
    )
    remaining = int(dealt.get("hp_damage", 0) or 0)
    absorbed = int(dealt.get("absorbed", 0) or 0)
    breakdown = dealt.get("absorbed_breakdown", [])
    total_incoming = displayed_damage(dealt)
    if total_incoming > 0:
        line = _pet_log(owner_sid, pet, action_text, f"for {damage_phrase(total_incoming, dealt)}{dealt.get('resource_cue', '')}.")
        if absorbed > 0:
            line = f"{line} {absorb_suffix(absorbed, breakdown).strip()}"
        match.log.append(line)
    return {"hp_damage": remaining, "absorbed": absorbed, "total_incoming": total_incoming, "source_kind": DAMAGE_SOURCE_PET}


def apply_pet_resource_regen(pet) -> None:
    """Refill a little at the end of the turn. No line tells of it, so it shows with the final snapshot."""
    template = PETS.get(pet.template_id, {})
    resources = template.get("resources", {}) or {}
    mp_regen = int(resources.get("mp_regen", 0) or 0)
    if mp_regen > 0 and int(getattr(pet, "mp_max", 0) or 0) > 0:
        _change_pet_resource(pet, "mp", mp_regen)
    energy_regen = int(resources.get("energy_regen", 0) or 0)
    if energy_regen > 0 and int(getattr(pet, "energy_max", 0) or 0) > 0:
        _change_pet_resource(pet, "energy", energy_regen)


def _pet_stat(pet, stat_key: str, default: int = 0) -> int:
    stats = getattr(pet, "stats", {}) or {}
    if stat_key in stats:
        return int(stats.get(stat_key, default) or default)
    template = PETS.get(pet.template_id, {})
    return int(template.get(stat_key, default) or default)


def living_pet_labels(owner) -> dict[str, str]:
    """Name each living pet for the log, numbering kinds that come in groups, such as Imps."""
    labels: dict[str, str] = {}
    counts: dict[str, int] = {}
    for pet_id, pet in sorted((owner.pets or {}).items()):
        if pet.hp <= 0:
            continue
        labels[pet_id] = f"{participant_ref(owner.sid)}'s {pet.name}"
        if PETS.get(pet.template_id, {}).get("max_count", 1) > 1:
            counts[pet.template_id] = counts.get(pet.template_id, 0) + 1
            labels[pet_id] += f" ({pet.template_id}{counts[pet.template_id]})"
    return labels


def _apply_effect_to_enemies(enemy, effect_id: str, overrides: dict) -> tuple[str | None, list]:
    """Apply an area effect to a champion and each living pet beside them.

    Every target is checked on its own, so a protected champion never covers
    for their pets. Returns why the champion avoided the effect, if they did,
    and each target it landed on with their name for the log.
    """
    effect = build_effect(effect_id, overrides=overrides)
    champion_blocked = harmful_effect_block(enemy, effect)
    hits = [] if champion_blocked else [(enemy, participant_ref(enemy.sid))]
    for pet_id, label in living_pet_labels(enemy).items():
        enemy_pet = enemy.pets[pet_id]
        if not harmful_effect_block(enemy_pet, effect):
            hits.append((enemy_pet, label))
    for target, _label in hits:
        apply_effect_by_id(target, effect_id, overrides=overrides)
    return champion_blocked.log if champion_blocked else None, hits


def _apply_effect_special(
    owner,
    pet,
    owner_sid,
    match,
    special_id: str,
    *,
    deferred_logs: list[str] | None = None,
    on_champion_hit: Callable[[str], None] | None = None,
    paid: str = "",
) -> bool:
    """Fire a special that only applies an effect. ``paid`` is the cue of its cost."""
    template = PETS.get(pet.template_id, {})
    special_data = ((template.get("specials") or {}).get(special_id) or {})
    effect_id = special_data.get("effect_id")
    if not effect_id:
        return False
    overrides = _resolve_special_overrides(pet, special_data.get("effect_overrides"))
    action_text = _template_action_text(pet, special_id=special_id, fallback="acts") + paid
    if special_data.get("consumes_self"):
        # At 0 HP from here on. The death line at the end of the turn takes it off the page.
        action_text += resource_cue(pet, hp=-pet.hp)
    if special_data.get("target") == "enemies":
        enemy = next(match.state[sid] for sid in match.players if sid != owner_sid)
        blocked_log, hits = _apply_effect_to_enemies(enemy, effect_id, {**overrides, "source_sid": owner_sid})
        # Settle the cast this may have stopped before ending any effect below.
        # A Vanish that never went off leaves no stealth to break.
        if on_champion_hit and not blocked_log:
            on_champion_hit(enemy.sid)
        # A hostile special shows before the actions it can deny, followed by
        # one line for each champion or pet it landed on. The resolver holds
        # these lines back until the turn's reminders are known.
        _append_pet_log(match, _pet_log(owner_sid, pet, action_text, blocked_log), deferred_logs)
        for target, label in hits:
            _append_pet_log(
                match, f"{pet.name}'s {special_data['hit_text']} {label}.{status_cue(target, effect_id)}", deferred_logs
            )
            for ended_id in special_data.get("remove_effects", []):
                if has_effect(target, ended_id):
                    remove_effect(target, ended_id)
                    ended_name = str(effect_template(ended_id).get("name") or ended_id).lower()
                    _append_pet_log(
                        match, f"{label}'s {ended_name} broken by {pet.name}.{status_cue(target, ended_id)}", deferred_logs
                    )
    else:
        apply_effect_by_id(owner, effect_id, overrides=overrides or None)
        _append_pet_log(match, _pet_log(owner_sid, pet, action_text) + status_cue(owner, effect_id), deferred_logs)
    if special_data.get("consumes_self"):
        pet.hp = 0
    return True


def _special_locked(pet, special_data: dict) -> bool:
    return bool(get_cant_act_reason(pet)) and not special_data.get("allow_while_crowd_control")


def _charge_special(pet, owner_sid, match, deferred_logs: list[str] | None = None) -> bool:
    """Spend one turn charging the pet's special. Return False once it is ready."""
    _special_id, special_data = _pet_special(pet)
    if pet.special_charge >= int(special_data.get("charge_turns", 0) or 0):
        return False
    pet.special_charge += 1
    _append_pet_log(match, _pet_log(owner_sid, pet, str(special_data.get("charge_text") or "is charging")), deferred_logs)
    return True


def trigger_pre_action_special(
    owner,
    pet,
    owner_sid,
    match,
    rng,
    *,
    consume_action: bool = True,
    deferred_logs: list[str] | None = None,
    on_champion_hit: Callable[[str], None] | None = None,
) -> bool:
    special_id, special_data = _pet_special(pet)
    if special_data.get("timing") != "pre_action":
        return False
    if _special_locked(pet, special_data):
        return False

    forced_command = owner.pending_pet_command
    charge_turns = int(special_data.get("charge_turns", 0) or 0)
    if charge_turns:
        # Charging replaces the chance roll, so a charged special uses no RNG.
        use_special = pet.special_charge >= charge_turns
    else:
        use_special = forced_command == "special"
        if not use_special:
            special_chance = PETS.get(pet.template_id, {}).get("special_chance", 0)
            use_special = rng.random() <= float(special_chance or 0)
    if not use_special:
        return False

    costs = special_data.get("cost") or {}
    can_pay, _ = _can_pay_pet_cost(pet, costs)
    if not can_pay:
        return False

    paid = _pay_pet_cost(pet, costs)
    if not _apply_effect_special(
        owner, pet, owner_sid, match, str(special_id), deferred_logs=deferred_logs, on_champion_hit=on_champion_hit,
        paid=paid,
    ):
        return False
    pet.special_charge = 0

    # A command reaches every pet the owner has, so leave it for those that act
    # in the pet phase, which clears it.
    if consume_action:
        pet.action_consumed = True
    return True


def _run_imp_firebolt(
    owner,
    enemy,
    pet,
    owner_sid,
    enemy_sid,
    match,
    rng,
    apply_damage,
    absorb_suffix,
    stealth_targeting,
    should_miss_due_to_stealth,
    untargetable_miss_log,
    can_evasion_force_miss,
    single_target_miss_active,
    single_target_miss_log,
    owner_dot_tick,
):
    action_text = _template_action_text(pet, fallback="casts Firebolt")
    template = PETS.get(pet.template_id, {})
    firebolt_cost = ((template.get("basic_attack") or {}).get("cost") or {})
    can_pay_cost, _ = _can_pay_pet_cost(pet, firebolt_cost)
    if not can_pay_cost:
        return
    action_text += _pay_pet_cost(pet, firebolt_cost)

    ability = _build_pet_attack_ability(school="magic", include_spell_tag=True)
    if not _resolve_pet_targeting_and_hit(
        owner=owner,
        enemy=enemy,
        pet=pet,
        owner_sid=owner_sid,
        action_text=action_text,
        ability=ability,
        rng=rng,
        match=match,
        stealth_targeting=stealth_targeting,
        should_miss_due_to_stealth=should_miss_due_to_stealth,
        untargetable_miss_log=untargetable_miss_log,
        can_evasion_force_miss=can_evasion_force_miss,
        single_target_miss_active=single_target_miss_active,
        single_target_miss_log=single_target_miss_log,
    ):
        return

    fire_roll = roll("d4", rng)
    raw_fire = base_damage(modify_stat(pet, "int", _pet_stat(pet, "int")), 0.7, fire_roll)
    dealt_data = _resolve_pet_damage_and_log(
        owner=owner, enemy=enemy, pet=pet, owner_sid=owner_sid, enemy_sid=enemy_sid, label="Imp Firebolt",
        action_text=action_text, school="magical", subschool=(PETS.get(pet.template_id, {}) or {}).get("subschool"),
        raw_damage=raw_fire, match=match, apply_damage=apply_damage, absorb_suffix=absorb_suffix,
    )
    remaining = int(dealt_data.get("hp_damage", 0) or 0)
    if remaining > 0:
        totals = combat_totals_entry(match.combat_totals, owner_sid)
        totals["damage"] += remaining



def _run_shadowfiend_melee_mana(
    owner,
    enemy,
    pet,
    owner_sid,
    enemy_sid,
    match,
    rng,
    apply_damage,
    absorb_suffix,
    stealth_targeting,
    should_miss_due_to_stealth,
    untargetable_miss_log,
    can_evasion_force_miss,
    single_target_miss_active,
    single_target_miss_log,
    owner_dot_tick,
):
    ability = _build_pet_attack_ability(school="physical")
    action_text = _template_action_text(pet, fallback="melees the target")
    if not _resolve_pet_targeting_and_hit(
        owner=owner, enemy=enemy, pet=pet, owner_sid=owner_sid, action_text=action_text, ability=ability, rng=rng, match=match,
        stealth_targeting=stealth_targeting, should_miss_due_to_stealth=should_miss_due_to_stealth,
        untargetable_miss_log=untargetable_miss_log, can_evasion_force_miss=can_evasion_force_miss,
        single_target_miss_active=single_target_miss_active, single_target_miss_log=single_target_miss_log,
    ):
        return
    fiend_roll = roll("d4", rng)
    raw = base_damage(modify_stat(pet, "atk", _pet_stat(pet, "atk")), 1.0, fiend_roll)
    dealt = _resolve_pet_damage_and_log(
        owner=owner, enemy=enemy, pet=pet, owner_sid=owner_sid, enemy_sid=enemy_sid, label="Shadowfiend melee",
        action_text=action_text, school="physical", subschool=None, raw_damage=raw, match=match, apply_damage=apply_damage,
        absorb_suffix=absorb_suffix,
    )
    remaining = int(dealt.get("hp_damage", 0) or 0)
    total_incoming = int(dealt.get("total_incoming", 0) or 0)
    if total_incoming > 0:
        # Player resource gains must go through grant_player_resource so Challenger
        # Wrath's low-resource bonus applies and the log reflects the capped amount.
        restored = grant_player_resource(owner, "mp", 13)
        if restored > 0:
            match.log.append(f"Shadowfiend restores {restored} mana{resource_cue(owner, mp=restored)} for {participant_ref(owner_sid)}.")
    if remaining > 0:
        totals = combat_totals_entry(match.combat_totals, owner_sid)
        totals["damage"] += remaining



def _run_hunter_basic_plus_special(
    owner,
    enemy,
    pet,
    owner_sid,
    enemy_sid,
    match,
    rng,
    apply_damage,
    absorb_suffix,
    stealth_targeting,
    should_miss_due_to_stealth,
    untargetable_miss_log,
    can_evasion_force_miss,
    single_target_miss_active,
    single_target_miss_log,
    owner_dot_tick,
):
    template = PETS.get(pet.template_id, {})
    forced_command = owner.pending_pet_command
    special_id = template.get("special_id")
    special_data = ((template.get("specials") or {}).get(special_id) or {}) if special_id else {}
    special_timing = str(special_data.get("timing") or "").strip().lower()
    can_use_runtime_special = bool(special_id) and special_timing != "pre_action"

    use_special = forced_command == "special" and can_use_runtime_special
    if not use_special and can_use_runtime_special:
        use_special = rng.random() <= float(template.get("special_chance", 0) or 0)

    if use_special and special_id:
        special_costs = special_data.get("cost") or {}
        can_pay_special, _ = _can_pay_pet_cost(pet, special_costs)
        if can_pay_special:
            paid = _pay_pet_cost(pet, special_costs)
            return _run_pet_special(
                special_id,
                owner,
                enemy,
                pet,
                owner_sid,
                enemy_sid,
                match,
                rng,
                apply_damage,
                absorb_suffix,
                stealth_targeting,
                should_miss_due_to_stealth,
                untargetable_miss_log,
                can_evasion_force_miss,
                single_target_miss_active,
                single_target_miss_log,
                owner_dot_tick,
                paid=paid,
            )
        use_special = False

    profile = template.get("basic_attack", {}) or {}
    basic_costs = profile.get("cost") or {}
    can_pay_basic, _ = _can_pay_pet_cost(pet, basic_costs)
    if not can_pay_basic:
        return
    resource_cues = _pay_pet_cost(pet, basic_costs)
    # The Boar gains Rage for attacking, hit or miss, so its one attack line shows it either way.
    if pet.template_id == "barrens_boar":
        resource_cues += _change_pet_resource(pet, "rage", 5)

    _run_pet_attack(
        owner,
        enemy,
        pet,
        owner_sid,
        enemy_sid,
        match,
        rng,
        apply_damage,
        absorb_suffix,
        stealth_targeting,
        should_miss_due_to_stealth,
        untargetable_miss_log,
        can_evasion_force_miss,
        single_target_miss_active,
        single_target_miss_log,
        stat_key=profile.get("stat", "atk"),
        scaling=float(profile.get("scaling", 1.0) or 1.0),
        dice=profile.get("dice", "d4"),
        school=profile.get("school", "physical"),
        subschool=profile.get("subschool"),
        label=f"{pet.name} attacks",
        action_text=profile.get("action_text", "attacks") + resource_cues,
    )


def _run_mana_tide_totem_regen(
    owner,
    enemy,
    pet,
    owner_sid,
    enemy_sid,
    match,
    rng,
    apply_damage,
    absorb_suffix,
    stealth_targeting,
    should_miss_due_to_stealth,
    untargetable_miss_log,
    can_evasion_force_miss,
    single_target_miss_active,
    single_target_miss_log,
    owner_dot_tick,
):
    # Player resource gains must go through grant_player_resource so Challenger
    # Wrath's low-resource bonus applies and the log reflects the capped amount.
    restored = grant_player_resource(owner, "mp", 10)
    if restored > 0:
        match.log.append(f"{participant_ref(owner_sid)} gains {restored} mana{resource_cue(owner, mp=restored)} from Mana Tide Totem.")


def _run_charge_special(owner, enemy, pet, owner_sid, enemy_sid, match, *_engine_callbacks):
    """Charge in the pet phase. Once ready, the special fires before the next actions."""
    _charge_special(pet, owner_sid, match)


def _run_pet_attack(
    owner,
    enemy,
    pet,
    owner_sid,
    enemy_sid,
    match,
    rng,
    apply_damage,
    absorb_suffix,
    stealth_targeting,
    should_miss_due_to_stealth,
    untargetable_miss_log,
    can_evasion_force_miss,
    single_target_miss_active,
    single_target_miss_log,
    *,
    stat_key: str,
    scaling: float,
    dice: str,
    school: str,
    subschool: str | None,
    label: str,
    action_text: str = "attacks",
):
    ability = _build_pet_attack_ability(school=school)
    if not _resolve_pet_targeting_and_hit(
        owner=owner, enemy=enemy, pet=pet, owner_sid=owner_sid, action_text=action_text, ability=ability, rng=rng, match=match,
        stealth_targeting=stealth_targeting, should_miss_due_to_stealth=should_miss_due_to_stealth,
        untargetable_miss_log=untargetable_miss_log, can_evasion_force_miss=can_evasion_force_miss,
        single_target_miss_active=single_target_miss_active, single_target_miss_log=single_target_miss_log,
    ):
        return

    stat_value = _pet_stat(pet, str(stat_key), 0)
    rolled = roll(dice, rng) if dice else 0
    raw = base_damage(stat_value, scaling, rolled)
    dealt = _resolve_pet_damage_and_log(
        owner=owner, enemy=enemy, pet=pet, owner_sid=owner_sid, enemy_sid=enemy_sid, label=label, action_text=action_text,
        school=school, subschool=subschool, raw_damage=raw, match=match, apply_damage=apply_damage, absorb_suffix=absorb_suffix,
    )
    remaining = int(dealt.get("hp_damage", 0) or 0)
    if remaining > 0:
        totals = combat_totals_entry(match.combat_totals, owner_sid)
        totals["damage"] += remaining



def _apply_pet_healing(owner, pet, owner_sid, match, heal_value: int) -> None:
    """Heal a pet and its owner for ``heal_value`` HP each."""
    # Pet HP stays locally clamped: apply_player_healing() is player-only.
    before_pet = pet.hp
    pet.hp = min(pet.hp + heal_value, pet.hp_max)
    pet_gained = pet.hp - before_pet
    line = f"{pet.name} restores {pet_gained} HP{resource_cue(pet, hp=pet_gained, event=healing_event(owner))} to itself"
    owner_gained = owner_overheal = 0
    if can_receive_healing(owner):
        owner_gained = apply_player_healing(owner, heal_value)
        owner_overheal = heal_value - owner_gained
        line += (f" and {owner_gained} HP{resource_cue(owner, hp=owner_gained, event=healing_event(owner))}"
                 f" to {participant_ref(owner_sid)}")
    match.log.append(line + ".")
    # Both halves are pet-produced healing: credit pet_healing (and cap losses
    # to pet_overhealing) under the owner SID for routing, never the owner's
    # regular "healing" total.
    totals = combat_totals_entry(match.combat_totals, owner_sid)
    totals["pet_healing"] += pet_gained + owner_gained
    totals["pet_overhealing"] += max(0, heal_value - pet_gained) + owner_overheal


def _run_pet_special(
    special_id,
    owner,
    enemy,
    pet,
    owner_sid,
    enemy_sid,
    match,
    rng,
    apply_damage,
    absorb_suffix,
    stealth_targeting,
    should_miss_due_to_stealth,
    untargetable_miss_log,
    can_evasion_force_miss,
    single_target_miss_active,
    single_target_miss_log,
    owner_dot_tick,
    paid: str = "",
):
    """Run a special of the pet phase. ``paid`` is the cue of its cost."""
    special = PETS.get(pet.template_id, {}).get("specials", {}).get(special_id, {})
    if attack := special.get("attack"):
        return _run_pet_attack(
            owner, enemy, pet, owner_sid, enemy_sid, match, rng, apply_damage, absorb_suffix,
            stealth_targeting, should_miss_due_to_stealth, untargetable_miss_log,
            can_evasion_force_miss, single_target_miss_active, single_target_miss_log,
            stat_key=attack["stat"], scaling=attack["scaling"], dice=attack["dice"],
            school=attack["school"], subschool=attack.get("subschool"), action_text=special["action_text"] + paid,
            label=attack.get("name", special_id.replace("_", " ").title()),
        )

    if special.get("dot"):
        # The strike deals no damage of its own, it only infects whoever it lands on.
        action_text = special["action_text"] + paid
        if not _resolve_pet_targeting_and_hit(
            owner=owner, enemy=enemy, pet=pet, owner_sid=owner_sid, action_text=action_text,
            ability=_build_pet_attack_ability(school=special["school"]), rng=rng, match=match,
            stealth_targeting=stealth_targeting, should_miss_due_to_stealth=should_miss_due_to_stealth,
            untargetable_miss_log=untargetable_miss_log, can_evasion_force_miss=can_evasion_force_miss,
            single_target_miss_active=single_target_miss_active, single_target_miss_log=single_target_miss_log,
        ):
            return
        dot = special["dot"]
        guard = single_target_redirect_pet(enemy)
        recipient = guard or enemy
        block = harmful_effect_block(enemy, build_effect(dot["id"]), recipient=recipient)
        if block:
            result_text = block.log
        else:
            apply_ability_dot(recipient, special, tick_damage=owner_dot_tick(owner_sid, dot), source_sid=owner_sid)
            name = f"{participant_ref(enemy_sid)}'s {guard.name}" if guard else "the enemy"
            result_text = dot["log"].replace("{target}", name) + status_cue(recipient, dot["id"])
        match.log.append(_pet_log(owner_sid, pet, action_text, result_text))
        return

    if special_id == "bite":
        return _run_pet_attack(
            owner,
            enemy,
            pet,
            owner_sid,
            enemy_sid,
            match,
            rng,
            apply_damage,
            absorb_suffix,
            stealth_targeting,
            should_miss_due_to_stealth,
            untargetable_miss_log,
            can_evasion_force_miss,
            single_target_miss_active,
            single_target_miss_log,
            stat_key="atk",
            scaling=2.0,
            dice="d6",
            school="physical",
            subschool=None,
            label="Bite",
            action_text=_template_action_text(pet, special_id=special_id, fallback="bites the target") + paid,
        )

    if special_id == "lightning_breath":
        ability = _build_pet_attack_ability(school="magic")
        action_text = _template_action_text(pet, special_id=special_id, fallback="breathes lightning") + paid
        if not _resolve_pet_targeting_and_hit(
            owner=owner, enemy=enemy, pet=pet, owner_sid=owner_sid, action_text=action_text, ability=ability, rng=rng, match=match,
            stealth_targeting=stealth_targeting, should_miss_due_to_stealth=should_miss_due_to_stealth,
            untargetable_miss_log=untargetable_miss_log, can_evasion_force_miss=can_evasion_force_miss,
            single_target_miss_active=single_target_miss_active, single_target_miss_log=single_target_miss_log,
        ):
            return
        raw = base_damage(modify_stat(pet, "int", _pet_stat(pet, "int")), 1.5, roll("d6", rng))
        dealt = _resolve_pet_damage_and_log(
            owner=owner, enemy=enemy, pet=pet, owner_sid=owner_sid, enemy_sid=enemy_sid, label="Lightning Breath", action_text=action_text,
            school="magical",
            subschool=((PETS.get(pet.template_id, {}).get("specials", {}) or {}).get("lightning_breath", {}) or {}).get("subschool"),
            raw_damage=raw, match=match, apply_damage=apply_damage, absorb_suffix=absorb_suffix,
        )
        remaining = int(dealt.get("hp_damage", 0) or 0)
        if remaining <= 0:
            return
        combat_totals_entry(match.combat_totals, owner_sid)["damage"] += remaining
        return partial(_apply_pet_healing, owner, pet, owner_sid, match, remaining // 2)

    if special_id == "blocking_defence":
        if _apply_effect_special(owner, pet, owner_sid, match, special_id, paid=paid):
            return


def _run_nothing(*_args):
    """A pet that does nothing in the pet phase."""


def balance_linked_hp(match) -> None:
    """Share HP evenly between each linked pet and its owner, after the turn's last damage and healing.

    An exact exchange: no roll, shield, modifier or reaction takes part, and the sum of both HP
    never changes. A champion at 0 HP or below is not saved.
    """
    for sid in match.players:
        owner = match.state[sid]
        for pet_id in sorted(owner.pets):
            pet = owner.pets[pet_id]
            if PETS.get(pet.template_id, {}).get("behavior_id") != "links_owner_hp" or pet.hp <= 0:
                continue
            if owner.res.hp <= 0 or not can_receive_healing(owner):
                continue
            total = owner.res.hp + pet.hp
            share = min(owner.res.hp_max, total - min(pet.hp_max, total // 2))
            moved = share - owner.res.hp
            if not moved:
                continue
            # The page moves both bars at this one cue, just before the number.
            event = healing_event(owner)
            event["link"] = {"id": pet.id, "name": pet.name, "hp": [pet.hp, pet.hp - moved], "hp_max": pet.hp_max}
            champion = participant_ref(sid)
            pet.hp -= moved
            if moved > 0:
                gained = apply_player_healing(owner, moved)
                combat_totals_entry(match.combat_totals, sid)["pet_healing"] += gained
                cue = resource_cue(owner, hp=gained, event=event)
                match.log.append(f"{pet.name} transfers{cue} {gained} HP to {champion}.")
            else:
                paid = apply_player_hp_sacrifice(owner, -moved, minimum_hp_remaining=1)
                cue = resource_cue(owner, hp=-paid, event=event)
                match.log.append(f"{champion} transfers{cue} {paid} HP to {pet.name}.")


# A runner whose attack also heals returns the healing for run_pet_phase() to apply.
BEHAVIOR_RUNNERS: dict[str, Callable] = {
    "imp_firebolt": _run_imp_firebolt,
    "shadowfiend_melee_mana": _run_shadowfiend_melee_mana,
    "hunter_basic_plus_special": _run_hunter_basic_plus_special,
    "mana_tide_totem_regen": _run_mana_tide_totem_regen,
    "charge_special": _run_charge_special,
    "links_owner_hp": _run_nothing,
}


def run_pet_phase(
    match,
    rng,
    apply_damage,
    absorb_suffix,
    stealth_targeting,
    should_miss_due_to_stealth,
    untargetable_miss_log,
    can_evasion_force_miss,
    single_target_miss_active,
    single_target_miss_log,
    owner_dot_tick,
):
    sids = list(match.players)
    # Pets act at the same time, so look once, before the first of them does. A
    # champion who falls in this phase still gets their own pets' attacks, and
    # both can go down together.
    both_alive = all(match.state[sid].res and match.state[sid].res.hp > 0 for sid in sids)
    healing: list[Callable[[], None]] = []
    for owner_sid in sids:
        owner = match.state[owner_sid]
        enemy_sid = sids[1] if owner_sid == sids[0] else sids[0]
        enemy = match.state[enemy_sid]
        if not both_alive:
            owner.pending_pet_command = None
            continue

        pet_ids = sorted((owner.pets or {}).keys())
        for pet_id in pet_ids:
            pet = owner.pets.get(pet_id)
            if not pet or pet.hp <= 0:
                continue
            if pet.action_consumed:
                pet.action_consumed = False
                continue
            reason = get_cant_act_reason(pet)
            if reason:
                match.log.append(f"{participant_ref(owner_sid)}'s {pet.name} is {reason} and cannot act.")
                continue

            template = PETS.get(pet.template_id, {})
            behavior_id = template.get("behavior_id") or template.get("behavior")
            behavior_runner = BEHAVIOR_RUNNERS.get(str(behavior_id))
            if not behavior_runner:
                continue

            pet_healing = behavior_runner(
                owner,
                enemy,
                pet,
                owner_sid,
                enemy_sid,
                match,
                rng,
                apply_damage,
                absorb_suffix,
                stealth_targeting,
                should_miss_due_to_stealth,
                untargetable_miss_log,
                can_evasion_force_miss,
                single_target_miss_active,
                single_target_miss_log,
                owner_dot_tick,
            )
            if pet_healing:
                healing.append(pet_healing)
        owner.pending_pet_command = None

    # Healing lands after both sides' attacks. Otherwise player 1's pets would
    # heal a champion before player 2's pets hit them, and waste it at full health.
    for apply_healing in healing:
        apply_healing()


def prepare_pet_pre_action_effects(
    match, rng, target: str, on_champion_hit: Callable[[str], None] | None = None
) -> list[str]:
    """Fire or charge the pre-action specials aimed at ``target``: "enemies" or their "owner".

    ``on_champion_hit`` gets the SID of each champion that an enemy special lands on.
    """
    deferred_logs: list[str] = []
    sids = list(match.players)
    for owner_sid in sids:
        owner = match.state[owner_sid]
        enemy_sid = sids[1] if owner_sid == sids[0] else sids[0]
        enemy = match.state[enemy_sid]
        if not owner.res or owner.res.hp <= 0 or not enemy.res or enemy.res.hp <= 0:
            owner.pending_pet_command = None
            continue

        for pet_id in sorted((owner.pets or {}).keys()):
            pet = owner.pets.get(pet_id)
            if not pet or pet.hp <= 0:
                continue
            special_data = _pet_special(pet)[1]
            if special_data.get("target", "owner") != target:
                continue
            # A pet that lost its charging turn, for example to crowd control,
            # charges here instead. That spends its action, so a special never
            # gains two turns of charge in one.
            if not _special_locked(pet, special_data) and _charge_special(pet, owner_sid, match, deferred_logs):
                pet.action_consumed = True
                continue

            trigger_pre_action_special(
                owner, pet, owner_sid, match, rng, deferred_logs=deferred_logs, on_champion_hit=on_champion_hit
            )
    return deferred_logs


def change_pet_template(pet, template_id) -> str:
    """Turn a pet into another template and return the cue for the text that says so."""
    template = PETS[template_id]
    hp_before = pet.hp
    missing_hp = pet.hp_max - pet.hp
    pet.template_id = template_id
    pet.name = template["name"]
    pet.stats = dict(template["stats"])
    pet.hp_max = template["resources"]["hp"]
    pet.hp = max(1, pet.hp_max - missing_hp)
    pet.entity_type = template.get("entity_type")
    return pet_changed_cue(pet, hp=pet.hp - hp_before)


def cleanup_pets(match):
    for sid in list(match.players):
        ps = match.state[sid]
        for pet_id in sorted(list((ps.pets or {}).keys())):
            pet = ps.pets.get(pet_id)
            if not pet:
                continue
            if pet.duration is not None:
                pet.duration -= 1
            if pet.hp <= 0 or (pet.duration is not None and pet.duration <= 0):
                original_id = pet.original_template_id or pet.template_id
                template = PETS.get(original_id, {})
                if pet.hp <= 0 and template.get("permanent_death"):
                    ps.dead_hunter_pets[original_id] = True
                    ps.hunter_pet_memory[original_id] = {"hp": 0, "mp": 0, "energy": 0, "rage": 0}
                if ps.active_pet_id == pet_id:
                    ps.active_pet_id = None
                match.log.append(f"{participant_ref(sid)}'s {pet.name} dies.{pet_gone_cue(pet)}")
                del ps.pets[pet_id]
            elif pet.form_turns:
                pet.form_turns -= 1
                if not pet.form_turns:
                    cue = change_pet_template(pet, pet.original_template_id)
                    pet.original_template_id = None
                    match.log.append(pet.form_end_log + cue)
