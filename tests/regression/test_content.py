"""Cross-content checks alongside the existing tag, school and empowerment checks."""
import ast
import math
import random
import re
from types import SimpleNamespace

from harness import (
    ABILITIES, CLASSES, EFFECT_TEMPLATES, PETS, PET_AI, _CONTENT_DIR, _ENGINE_DIR,
    effects, resolver,
)
from games.duel.content.balance import DEFAULTS
from games.duel.content.items import ITEMS
from games.duel.engine import periodic_items
from games.duel.engine.damage_types import SUBSCHOOL_RESISTANCE_STAT_BY_SUBSCHOOL, damage_school


_BASE_RESOURCES = {"mp", "energy", "rage"}
_RESOURCES = _BASE_RESOURCES | {"runic_power"}
_DAMAGE_SCHOOLS = ("physical", *SUBSCHOOL_RESISTANCE_STAT_BY_SUBSCHOOL)
_PET_RESOURCES = _BASE_RESOURCES | {"hp", "mp_regen", "energy_regen"}
_PET_SPECIAL_FIELDS = {
    "attack", "action_text", "allow_while_crowd_control", "charge_text", "charge_turns", "consumes_self", "cost",
    "dot", "effect_id", "effect_overrides", "hit_text", "remove_effects", "school", "subschool", "target", "timing",
}


def _integer(path, value, minimum=0):
    assert type(value) is int and value >= minimum, f"{path}: expected integer >= {minimum}, got {value!r}"


def _positive(path, value):
    assert type(value) in (int, float) and math.isfinite(value) and value > 0, (
        f"{path}: expected a positive finite number, got {value!r}"
    )


def _flag(path, value):
    assert type(value) is bool, f"{path}: expected a boolean, got {value!r}"


def _ref(path, value, choices):
    assert isinstance(value, str) and value in choices, f"{path}: unknown identifier {value!r}"


def _refs(path, values, choices):
    assert isinstance(values, (list, tuple)), f"{path}: expected a list of IDs"
    seen = set()
    for value in values:
        _ref(path, value, choices)
        assert value not in seen, f"{path}: duplicate ID {value!r}"
        seen.add(value)


def _resources(path, values, allowed=_RESOURCES, *, gains=False):
    assert isinstance(values, dict), f"{path}: expected resource amounts"
    for key, amount in values.items():
        _ref(path, key, allowed)
        if gains and (amount in ("damage", "damage_x3") or
                      (path.endswith(".resource_gain_on_dealt") and amount == "damage_with_absorbed")):
            continue
        _integer(f"{path}.{key}", amount)


def _die(path, die):
    assert isinstance(die, str) and re.fullmatch(r"d[1-9][0-9]*", die), f"{path}: invalid die {die!r}"


def _formula(path, data, *, prefix="", item=False):
    scaling = prefix + "scaling"
    dice = prefix + "dice"
    if scaling in data:
        values = data[scaling]
        # The ordinary formula takes the first matching stat, never both.
        assert isinstance(values, dict) and len(values) == 1, f"{path}.{scaling}: expected one stat multiplier"
        for stat, value in values.items():
            _ref(f"{path}.{scaling}", stat, ("atk", "int"))
            _positive(f"{path}.{scaling}.{stat}", value)
    if dice in data and (item or data[dice] is not None):
        spec = data[dice]
        if item:
            _die(f"{path}.{dice}", spec)
        else:
            assert isinstance(spec, dict), f"{path}.{dice}: expected dice metadata"
            _die(f"{path}.{dice}.type", spec.get("type"))
            _ref(f"{path}.{dice}.power_on", spec.get("power_on", "roll"), ("roll",))


def _check_class(path, key, data):
    assert re.fullmatch(r"[a-z][a-z0-9_]*", key), f"{path}: invalid class ID"
    assert data["name"] == data["name"].strip(), f"{path}.name: unexpected surrounding whitespace"
    assert isinstance(data.get("description"), str) and data["description"].strip(), f"{path}.description: required"
    assert isinstance(data.get("color"), str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", data["color"]), (
        f"{path}.color: expected #RRGGBB"
    )
    assert isinstance(data.get("base_stats"), dict) and data["base_stats"], f"{path}.base_stats: required"
    resources = data.get("resources")
    _resources(f"{path}.resources", resources, _RESOURCES | {"hp", "rage_max", "runic_power_max"})
    values = {**DEFAULTS, **resources}
    _integer(f"{path}.resources.hp", values["hp"], 1)
    assert values["rage"] <= values["rage_max"], f"{path}.resources.rage: exceeds rage_max"
    assert values["runic_power"] <= values["runic_power_max"], f"{path}.resources.runic_power: exceeds maximum"
    display = data.get("resource_display")
    assert isinstance(display, dict) and set(display) == {"primary"}, f"{path}.resource_display: expected one primary"
    primary = display["primary"]
    assert isinstance(primary, dict), f"{path}.resource_display.primary: expected one object"
    for field in ("label", "color"):
        assert isinstance(primary.get(field), str) and primary[field].strip(), (
            f"{path}.resource_display.primary.{field}: required"
        )
    resource = primary.get("id")
    _ref(f"{path}.resource_display.primary.id", resource, _RESOURCES)
    pools = {r for r in _RESOURCES if values[f"{r}_max" if r in ("rage", "runic_power") else r] > 0}
    # Druid has one primary at a time, with separate Bear and Cat pools.
    expected = _BASE_RESOURCES if key == "druid" else {resource}
    assert pools == expected and (key != "druid" or resource == "mp"), (
        f"{path}.resources: {sorted(pools)} inconsistent with primary {resource!r} and forms"
    )


def _effect_fields(path, data):
    assert isinstance(data, dict), f"{path}: expected effect metadata"
    for field in ("duration", "max_stacks", "stacks"):
        if field in data:
            _integer(f"{path}.{field}", data[field], 1)
    if "regen" in data:
        _resources(f"{path}.regen", data["regen"], {"hp", "hp_pct", "hp_pct_divisor", "hp_pct_turns", "mp", "energy"})
        if "hp_pct_turns" in data["regen"]:
            _integer(f"{path}.regen.hp_pct_turns", data["regen"]["hp_pct_turns"], 1)
            _integer(f"{path}.regen.hp_pct", data["regen"].get("hp_pct"), 1)
            _integer(f"{path}.regen.hp_pct_divisor", data["regen"].get("hp_pct_divisor", 1), 1)


def _check_ability(path, data):
    _integer(f"{path}.cooldown", data.get("cooldown", 0))
    _integer(f"{path}.charges", data.get("charges", 1), 1)
    costs = data.get("cost", {})
    _resources(f"{path}.cost", costs)
    for cls in data.get("classes", []):
        pools = {**DEFAULTS, **CLASSES[cls]["resources"]}
        for resource, cost in costs.items():
            cap = pools[f"{resource}_max" if resource in ("rage", "runic_power") else resource]
            assert not cost or cap > 0, f"{path}.cost.{resource}: {cls} has no such pool"
    for field in ("resource_gain", "resource_gain_on_dealt"):
        _resources(f"{path}.{field}", data.get(field, {}), gains=True)
    for gain in data.get("on_hit_resource_gains", []):
        assert isinstance(gain, dict), f"{path}.on_hit_resource_gains: expected an object"
        _ref(f"{path}.on_hit_resource_gains.resource", gain.get("resource"), _RESOURCES)
        _integer(f"{path}.on_hit_resource_gains.amount", gain.get("amount"))
    _ref(f"{path}.target_mode", data.get("target_mode", "enemy"), ("enemy", "aoe_enemy"))
    for field, choices in (
        ("requires_effect", EFFECT_TEMPLATES), ("consume_effect", EFFECT_TEMPLATES),
        ("requires_form", effects.FORM_EFFECT_IDS), ("summon_pet_id", PETS),
        ("requires_weapon", ITEMS), ("pet_command", ("special",)), ("requires_pet_template", PETS),
    ):
        if field in data:
            _ref(f"{path}.{field}", data[field], choices)
    if "requires_weapon" in data:
        assert ITEMS[data["requires_weapon"]]["slot"] == "weapon", f"{path}.requires_weapon: not a weapon"
    for field in ("shared_cooldown_with", "cooldown_resets_on_cast"):
        _refs(f"{path}.{field}", data.get(field, []), ABILITIES)
    for reset in data.get("on_hit_cooldown_resets", []):
        assert isinstance(reset, dict), f"{path}.on_hit_cooldown_resets: expected an object"
        _ref(f"{path}.on_hit_cooldown_resets.ability_id", reset.get("ability_id"), ABILITIES)

    if data.get("priority_control") and resolver.ability_has_direct_damage(data):
        # Its control commits before the attack stage can roll accuracy.
        assert data.get("cannot_miss") is True, f"{path}.cannot_miss: required for a priority control hit"
    if "cast_through" in data:
        _ref(f"{path}.cast_through", data["cast_through"], ("stunned", "feared"))
    if "heal_recent_damage_pct" in data:
        _integer(f"{path}.heal_recent_damage_pct", data["heal_recent_damage_pct"], 1)
    if "transform_pet" in data:
        form = data["transform_pet"]
        for key in ("from", "to"):
            _ref(f"{path}.transform_pet.{key}", form[key], PETS)
        _integer(f"{path}.transform_pet.duration", form["duration"], 1)
        for key in ("log", "end_log"):
            assert isinstance(form.get(key), str) and form[key].strip(), f"{path}.transform_pet.{key}: required"
    if "sacrifice_pet" in data:
        pact = data["sacrifice_pet"]
        assert pact["templates"] and pact["log"].strip(), f"{path}.sacrifice_pet: needs templates and a text"
        _refs(f"{path}.sacrifice_pet.templates", pact["templates"], PETS)
        _ref(f"{path}.sacrifice_pet.resource_gain", pact["resource_gain"], _RESOURCES)
    if "steals_ability" in data:
        steal = data["steals_ability"]
        assert steal["log"].strip() and steal["nothing_log"].strip(), f"{path}.steals_ability: needs both texts"
        _ref(f"{path}.steals_ability.effect_id", steal["effect_id"], EFFECT_TEMPLATES)
        _refs(f"{path}.steals_ability.never", steal["never"], ABILITIES)
    if "spends_all" in data:
        _ref(f"{path}.spends_all", data["spends_all"], _RESOURCES)
    if "spends_up_to" in data:
        assert "spends_all" in data, f"{path}.spends_up_to: requires spends_all"
        _integer(f"{path}.spends_up_to", data["spends_up_to"], 1)
    bonuses = data.get("conditional_damage", [])
    assert isinstance(bonuses, list), f"{path}.conditional_damage: expected a list"
    for index, entry in enumerate(bonuses):
        sub = f"{path}.conditional_damage[{index}]"
        _integer(f"{sub}.bonus_pct", entry.get("bonus_pct"), 1)
        _integer(f"{sub}.max_count", entry.get("max_count", 1), 1)
        conditions = set(entry) - {"bonus_pct", "max_count"}
        assert len(conditions) == 1, f"{sub}: expected one condition"
        _ref(sub, *conditions, ("target_effect_tag", "target_effects", "from_stealth", "target_hp_below"))
        assert resolver.ability_has_direct_damage(data), f"{sub}: only raises the hit"
        if conditions & {"target_effect_tag", "target_effects"}:
            # An area hit has one outgoing amount for all its recipients.
            assert data.get("target_mode", "enemy") == "enemy", f"{sub}: needs a single recipient"
        if "target_effect_tag" in entry:
            assert any(entry["target_effect_tag"] in fx.get("tags", ()) for fx in EFFECT_TEMPLATES.values()), (
                f"{sub}.target_effect_tag: no effect has it"
            )
        _refs(f"{sub}.target_effects", entry.get("target_effects", []), EFFECT_TEMPLATES)
        if "target_hp_below" in entry:
            _positive(f"{sub}.target_hp_below", entry["target_hp_below"])
        assert entry.get("from_stealth", True) is True, f"{sub}.from_stealth"
    _refs(f"{path}.blocked_by_living_pets", data.get("blocked_by_living_pets", []), PETS)
    _refs(f"{path}.burst_dots", data.get("burst_dots", []), EFFECT_TEMPLATES)
    if "burst_log" in data:
        assert data.get("burst_dots") and data["burst_log"].strip(), f"{path}.burst_log: needs burst_dots and a text"
    _formula(path, data)
    _formula(path, data, prefix="heal_")
    for field, category in (("hot", "hot"), ("battlefield", None)):
        if field not in data:
            continue
        entry = data[field]
        _ref(f"{path}.{field}.id", entry.get("id"), EFFECT_TEMPLATES)
        assert EFFECT_TEMPLATES[entry["id"]].get("category") == category, f"{path}.{field}.id: wrong kind of effect"
        _integer(f"{path}.{field}.duration", entry.get("duration"), 1)
        assert str(entry.get("log") or "").strip(), f"{path}.{field}.log: required"
        formula = entry if field == "hot" else data
        _formula(f"{path}.{field}", formula)
        assert formula.get("scaling") and formula.get("dice"), f"{path}.{field}: no tick formula"
        if field == "battlefield":
            assert data.get("direct_damage") is False and data.get("target_mode") == "aoe_enemy", f"{path}.{field}: no impact"
    for field in ("dot", "effect", "absorb", "pet_heal", "stealth_bonus", "grant_absorb_from_sacrifice"):
        if field not in data:
            continue
        entry = data[field]
        sub = f"{path}.{field}"
        assert isinstance(entry, dict), f"{sub}: expected an object"
        _formula(sub, entry)
        _effect_fields(sub, entry)
        if field == "dot":
            _ref(f"{sub}.id", entry.get("id"), EFFECT_TEMPLATES)
            assert EFFECT_TEMPLATES[entry["id"]].get("category") == "dot", f"{sub}.id: not a DoT effect"
            _integer(f"{sub}.duration", entry.get("duration"), 1)
            if "tick_damage" in entry:
                _integer(f"{sub}.tick_damage", entry["tick_damage"], 1)
            _flag(f"{sub}.skip_first_tick", entry.get("skip_first_tick", False))
            formula = entry if resolver.ability_has_direct_damage(data) else data
            assert formula.get("scaling") or {"tick_damage", "from_dealt_damage"} & set(entry), (
                f"{sub}: no tick damage formula"
            )
        if "effect_id" in entry:
            _ref(f"{sub}.effect_id", entry.get("effect_id"), EFFECT_TEMPLATES)
    _flag(f"{path}.heal_can_crit", data.get("heal_can_crit", False))
    if "heal_hp_pct" in data:
        _integer(f"{path}.heal_hp_pct", data["heal_hp_pct"], 1)
    _flag(f"{path}.reject_if_active", data.get("reject_if_active", False))
    _flag(f"{path}.resolves_last", data.get("resolves_last", False))
    assert "dot" in data or not data.get("reject_if_active"), f"{path}.reject_if_active: requires a dot"

    for field in ("self_effects", "target_effects", "on_hit_effects", "stealth_on_hit_effects",
                  "self_effects_on_hit", "target_effects_on_hit"):
        entries = data.get(field, [])
        assert isinstance(entries, list), f"{path}.{field}: expected a list"
        if field == "target_effects":
            override = data.get("empowered_by", {}).get("target_effects_override", [])
            assert isinstance(override, list), f"{path}.empowered_by.target_effects_override: expected a list"
            entries = entries + override
        for index, entry in enumerate(entries):
            sub = f"{path}.{field}[{index}]"
            assert isinstance(entry, dict), f"{sub}: expected an object"
            if field in ("self_effects", "self_effects_on_hit") and entry.get("type") == "extend_effect":
                _ref(f"{sub}.effect_id", entry.get("effect_id"), EFFECT_TEMPLATES)
                _integer(f"{sub}.turns", entry.get("turns"), 1)
                assert "log" not in entry, f"{sub}.log: the engine words it"
                continue
            if field == "self_effects" and "random" in entry:
                assert entry.get("type") == "dispel" and entry.get("nothing_log"), f"{sub}: incomplete cure"
                assert "{effects}" in entry.get("log", ""), f"{sub}.log: must name the effects"
                for kind, limit in entry["random"].items():
                    _ref(f"{sub}.random", kind, ("magical", "poison", "disease"))
                    _integer(f"{sub}.random.{kind}", limit, 1)
                continue
            if field == "self_effects" and entry.get("type") in ("dispel", "remove_crowd_control"):
                continue
            if field == "target_effects" and entry.get("type") == "remove_effect":
                _ref(f"{sub}.effect_id", entry.get("effect_id"), EFFECT_TEMPLATES)
                continue
            assert "type" not in entry, f"{sub}.type: unsupported effect operation {entry['type']!r}"
            _ref(f"{sub}.id", entry.get("id"), EFFECT_TEMPLATES)
            _effect_fields(sub, entry)
            _effect_fields(f"{sub}.overrides", entry.get("overrides", {}))


def _check_item(path, key, data):
    _ref(f"{path}.slot", data.get("slot"), periodic_items.EQUIPMENT_SLOT_ORDER)
    passives = data.get("passive", [])
    if isinstance(passives, dict):
        passives = [passives]
    assert isinstance(passives, list), f"{path}.passive: expected an object or list"
    for index, passive in enumerate(passives):
        sub = f"{path}.passive[{index}]"
        assert isinstance(passive, dict), f"{sub}: expected an object"
        kind = passive.get("type")
        trigger = passive.get("trigger")
        if trigger == periodic_items.PERIODIC_ITEM_TRIGGER:
            periodic_items._validated_schedule(key, index, passive)
            assert callable(periodic_items.PERIODIC_ITEM_HANDLERS.get(kind)), f"{sub}.type: no handler for {kind!r}"
            global_damage = kind == periodic_items.PERIODIC_GLOBAL_DAMAGE_HANDLER
            modes = periodic_items.PERIODIC_GLOBAL_DAMAGE_TARGET_MODES if global_damage else ("self",)
            _ref(f"{sub}.target_mode", passive.get("target_mode"), modes)
            if global_damage:
                # Reuse the engine's grouped-stat and rounding validation.
                _positive(f"{sub}.scaling.multiplier", passive.get("scaling", {}).get("multiplier"))
                if "cycle_effect" in passive:
                    effect_id = passive["cycle_effect"]
                    _ref(f"{sub}.cycle_effect", effect_id, EFFECT_TEMPLATES)
                    effect = EFFECT_TEMPLATES[effect_id]
                    assert effect["type"] == "stat_mod" and effects.is_effect_stackable(effect)
                    assert passive["interval"] == passive["first_trigger_turn"] == effect["max_stacks"]
                    _positive(f"{sub}.bonus_per_stack", effect["bonus_per_stack"])
                if "dice" not in passive or passive["dice"] is not None:
                    _die(f"{sub}.dice", passive.get("dice"))
                periodic_items._periodic_global_damage_formula(
                    SimpleNamespace(stats={}, effects=[]), passive, SimpleNamespace(rng=random.Random(0))
                )
        else:
            kinds = {
                "on_hit": ("burn", "strike_again", "void_blade", "lightning_blast", "heal_on_hit",
                           "empower_next_offense", "duplicate_offensive_spell"),
                "on_damage": ("damage_bonus_above_hp", "damage_bonus_below_hp"),
                None: ("challenger_resource_stance", "resource_gain_multiplier"),
            }
            assert trigger in kinds, f"{sub}.trigger: unsupported {trigger!r}"
            _ref(f"{sub}.type", kind, kinds[trigger])
            if "requires_hit_school" in passive:
                assert trigger == "on_hit", sub
                _ref(f"{sub}.requires_hit_school", passive["requires_hit_school"], ("physical", "magical"))
            if "requires_single_target" in passive:
                assert trigger == "on_hit", sub
                _flag(f"{sub}.requires_single_target", passive["requires_single_target"])
            _formula(sub, passive, item=True)
            # The effects panel prints these numbers in every snapshot.
            for row in effects._ITEM_PASSIVE_PANEL_ROWS.get(kind, ()):
                for field in re.findall(r"\{(\w+)\}", row["description"]):
                    if field == "resource":
                        _ref(f"{sub}.resource", passive.get("resource"), _RESOURCES)
                    else:
                        _positive(f"{sub}.{field}", passive.get(field))
        _flag(f"{sub}.heal_can_crit", passive.get("heal_can_crit", False))
        if kind == periodic_items.PERIODIC_SELF_HEAL_HANDLER:
            _integer(f"{sub}.hp_pct", passive.get("hp_pct"), 1)
        if "resource" in passive:
            _ref(f"{sub}.resource", passive["resource"], _RESOURCES)
        if "effect_id" in passive or kind == periodic_items.PERIODIC_SELF_SACRIFICE_EMPOWER_HANDLER:
            _ref(f"{sub}.effect_id", passive.get("effect_id"), EFFECT_TEMPLATES)


def _check_pet(path, data):
    _resources(f"{path}.resources", data.get("resources"), _PET_RESOURCES)
    _integer(f"{path}.resources.hp", data["resources"].get("hp"), 1)
    _integer(f"{path}.max_count", data.get("max_count", 1), 1)
    if data.get("duration") is not None:
        _integer(f"{path}.duration", data["duration"], 1)
    behavior = data.get("behavior_id") or data.get("behavior")
    assert callable(PET_AI.BEHAVIOR_RUNNERS.get(behavior)), f"{path}.behavior_id: no handler for {behavior!r}"
    if "behavior" in data:
        assert data["behavior"] == behavior, f"{path}.behavior: differs from behavior_id"
    basic = data.get("basic_attack", {})
    _resources(f"{path}.basic_attack.cost", basic.get("cost", {}), _BASE_RESOURCES)
    _ref(f"{path}.basic_attack.stat", basic.get("stat", "atk"), data["stats"])
    _positive(f"{path}.basic_attack.scaling", basic.get("scaling", 1))
    if basic.get("dice") is not None:
        _die(f"{path}.basic_attack.dice", basic["dice"])
    specials = data.get("specials", {})
    if specials or "special_id" in data:
        _ref(f"{path}.special_id", data.get("special_id"), specials)
    for name, special in specials.items():
        sub = f"{path}.specials.{name}"
        for field in special:
            _ref(f"{sub}", field, _PET_SPECIAL_FIELDS)
        _resources(f"{sub}.cost", special.get("cost", {}), _BASE_RESOURCES)
        pre_action = special.get("timing") == "pre_action"
        assert pre_action or "timing" not in special, f"{sub}.timing: unsupported {special['timing']!r}"
        if "attack" in special:
            attack = special["attack"]
            _ref(f"{sub}.attack.stat", attack.get("stat"), data["stats"])
            _positive(f"{sub}.attack.scaling", attack.get("scaling"))
            if attack["dice"] is not None:
                _die(f"{sub}.attack.dice", attack["dice"])
            _ref(f"{sub}.attack.school", attack["school"], ("magical", "physical"))
            damage_school(attack["school"], attack.get("subschool"))
            assert special.get("action_text"), f"{sub}.action_text: required"
        elif "dot" in special:
            dot = special["dot"]
            _formula(f"{sub}.dot", dot)
            _ref(f"{sub}.dot.id", dot.get("id"), EFFECT_TEMPLATES)
            assert EFFECT_TEMPLATES[dot["id"]].get("category") == "dot", f"{sub}.dot.id: not a DoT effect"
            _integer(f"{sub}.dot.duration", dot.get("duration"), 1)
            assert dot.get("scaling") or "tick_damage" in dot, f"{sub}.dot: no tick damage formula"
            for text in (special.get("action_text"), dot.get("log")):
                assert str(text or "").strip(), f"{sub}: needs an action_text and a dot.log"
            _ref(f"{sub}.school", special.get("school"), ("magical", "physical"))
        elif not pre_action:
            _ref(f"{path}.special_id", name, ("bite", "lightning_breath", "blocking_defence"))
        if "effect_id" in special or pre_action or name == "blocking_defence":
            _ref(f"{sub}.effect_id", special.get("effect_id"), EFFECT_TEMPLATES)
        _effect_fields(f"{sub}.effect_overrides", special.get("effect_overrides", {}))
        _ref(f"{sub}.target", special.get("target", "owner"), ("owner", "enemies"))
        if special.get("target") == "enemies":
            assert effects.is_harmful_effect(effects.build_effect(special["effect_id"])), (
                f"{sub}.effect_id: an effect on enemies must be marked harmful"
            )
            assert str(special.get("hit_text") or "").strip(), f"{sub}.hit_text: required"
            _refs(f"{sub}.remove_effects", special.get("remove_effects", []), EFFECT_TEMPLATES)
        else:
            assert "remove_effects" not in special, f"{sub}.remove_effects: requires target enemies"
        for flag in ("allow_while_crowd_control", "consumes_self"):
            _flag(f"{sub}.{flag}", special.get(flag, False))
        if "charge_turns" in special:
            _integer(f"{sub}.charge_turns", special["charge_turns"], 1)
            assert pre_action, f"{sub}.charge_turns: requires pre_action timing"
            assert str(special.get("charge_text") or "").strip(), f"{sub}.charge_text: required"
    if behavior == "charge_special":
        assert "charge_turns" in specials.get(data.get("special_id"), {}), (
            f"{path}.behavior_id: requires a charged special"
        )


def _check_record(table, key, data):
    path = f"{table}.{key}"
    assert isinstance(key, str) and key and resolver.normalize_command_input(key) == key, f"{path}: invalid ID"
    assert isinstance(data, dict), f"{path}: expected an object"
    assert isinstance(data.get("name"), str) and data["name"].strip(), f"{path}.name: required"
    for field in ("id", "template_id", "item_id"):
        if field in data:
            assert data[field] == key, f"{path}.{field}: ID {data[field]!r} does not match key"
    if "classes" in data:
        _refs(f"{path}.classes", data["classes"], CLASSES)
    # Special dispatch is by ability ID. Effect operations use type/id, not
    # free-form handler names that would silently go unused.
    for field in ("handler", "handler_id", "special_handler", "effect_handler"):
        assert field not in data, f"{path}.{field}: unsupported handler reference {data[field]!r}"
    try:
        if table == "CLASSES":
            _check_class(path, key, data)
        elif table == "ABILITIES":
            _check_ability(path, data)
        elif table == "EFFECT_TEMPLATES":
            _ref(f"{path}.type", data.get("type"), (
                "status", "mitigation", "item_passive", "burn", "dot", "stealth", "form", "stat_mod", "stat_mods",
            ))
            assert "duration" in data or effects.is_permanent(data), f"{path}.duration: required"
            _effect_fields(path, data)
            _flag(f"{path}.ignore_mitigation", data.get("ignore_mitigation", False))
            if "dispel_damage" in data:
                assert data.get("dispellable") and data.get("school"), f"{path}: invalid dispel damage source"
                _formula(f"{path}.dispel_damage", data["dispel_damage"])
            _flag(f"{path}.persists_until_consumed", data.get("persists_until_consumed", False))
            if "entity_type" in data:
                assert data["entity_type"].strip(), f"{path}.entity_type: required"
            if "outgoing_damage_schools" in data:
                _positive(f"{path}.outgoing_damage_mult", data.get("outgoing_damage_mult"))
                _refs(f"{path}.outgoing_damage_schools", data["outgoing_damage_schools"], _DAMAGE_SCHOOLS)
            if "free_cost" in data:
                free = data["free_cost"]
                _ref(f"{path}.free_cost.resource", free.get("resource"), _RESOURCES)
                assert len({"abilities", "spell_schools"} & set(free)) == 1, f"{path}.free_cost: covers nothing or twice"
                _refs(f"{path}.free_cost.abilities", free.get("abilities", []), ABILITIES)
                _refs(f"{path}.free_cost.spell_schools", free.get("spell_schools", []), _DAMAGE_SCHOOLS)
                _flag(f"{path}.free_cost.consumed", free.get("consumed", False))
            if "tick_proc" in data:
                proc = data["tick_proc"]
                _ref(f"{path}.tick_proc.effect_id", proc.get("effect_id"), EFFECT_TEMPLATES)
                _ref(f"{path}.tick_proc.requires_form", proc.get("requires_form"), effects.FORM_EFFECT_IDS)
                _ref(f"{path}.tick_proc.resets_cooldown", proc.get("resets_cooldown"), ABILITIES)
                _positive(f"{path}.tick_proc.chance", proc.get("chance"))
                assert proc["chance"] <= 1 and proc["log"].strip(), f"{path}.tick_proc: needs a chance and a text"
            if "heal_damage_dealt_pct" in data:
                _integer(f"{path}.heal_damage_dealt_pct", data["heal_damage_dealt_pct"], 1)
            if "on_reapply" in data:
                _ref(f"{path}.on_reapply", data["on_reapply"], ("refresh",))
                assert not effects.is_effect_stackable(data), f"{path}.on_reapply: stacks already share one copy"
            if "tick_ramp" in data:
                for field in ("step", "max"):
                    _integer(f"{path}.tick_ramp.{field}", data["tick_ramp"].get(field), 1)
        elif table == "ITEMS":
            _check_item(path, key, data)
        elif table == "PETS":
            _check_pet(path, data)
    except (ValueError, TypeError, AttributeError, KeyError) as exc:
        raise AssertionError(f"{path}: malformed content: {exc}") from exc


def scenario_runtime_content():
    for table, records in (("CLASSES", CLASSES), ("ABILITIES", ABILITIES), ("EFFECT_TEMPLATES", EFFECT_TEMPLATES),
                           ("ITEMS", ITEMS), ("PETS", PETS)):
        assert records, f"{table}: empty registry"
        for key, data in records.items():
            _check_record(table, key, data)
    names = [data.get("name") for data in CLASSES.values()]
    assert len(set(names)) == len(names), "CLASSES.name: duplicate display name in combat logs"
    for key, handler in resolver.SPECIAL_ABILITY_HANDLERS.items():
        _ref("SPECIAL_ABILITY_HANDLERS.ability_id", key, ABILITIES)
        assert callable(handler), f"ABILITIES.{key}: special handler is not callable"
    for form in effects.FORM_EFFECT_IDS:
        _ref("FORM_EFFECT_IDS", form, EFFECT_TEMPLATES)
        _ref(f"FORM_STAT_MAP.{form}", effects.FORM_STAT_MAP.get(form), EFFECT_TEMPLATES)
    return True


def _check_literal(path, node):
    # A loaded dictionary has already lost duplicate keys. Pet normalization
    # also discards unrecognized resource keys.
    if isinstance(node, (ast.List, ast.Tuple)):
        for index, entry in enumerate(node.elts):
            _check_literal(f"{path}[{index}]", entry)
        return
    if not isinstance(node, ast.Dict):
        return
    seen = set()
    for key, value in zip(node.keys, node.values):
        if not isinstance(key, ast.Constant):
            continue
        field = f"{path}.{key.value}"
        assert key.value not in seen, f"{field}: duplicate key on line {key.lineno}"
        seen.add(key.value)
        if path.startswith("PETS.") and key.value == "resources" and isinstance(value, ast.Dict):
            for resource in value.keys:
                if isinstance(resource, ast.Constant):
                    _ref(field, resource.value, _PET_RESOURCES | {"mana"})
        _check_literal(field, value)


def scenario_content_declarations():
    for folder, module, name in (
        (_CONTENT_DIR, "classes", "CLASSES"), (_CONTENT_DIR, "abilities", "ABILITIES"),
        (_CONTENT_DIR, "items", "ITEMS"), (_CONTENT_DIR, "pets", "PETS"),
        (_ENGINE_DIR, "effects", "EFFECT_TEMPLATES"), (_ENGINE_DIR, "resolver", "SPECIAL_ABILITY_HANDLERS"),
        (_ENGINE_DIR, "pet_ai", "BEHAVIOR_RUNNERS"), (_ENGINE_DIR, "periodic_items", "PERIODIC_ITEM_HANDLERS"),
    ):
        source = (folder / f"{module}.py").read_text(encoding="utf-8")
        for node in ast.parse(source).body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                target = node.targets[0] if isinstance(node, ast.Assign) else node.target
                if isinstance(target, ast.Name) and target.id == name:
                    _check_literal(name, node.value)
    return True


def scenario_malformed_content_diagnostics():
    for literal, field in (
        ("{'imp': {}, 'imp': {}}", "PETS.imp"),
        ("{'imp': {'resources': {'chi': 5}}}", "PETS.imp.resources"),
    ):
        try:
            _check_literal("PETS", ast.parse(literal, mode="eval").body)
        except AssertionError as exc:
            assert field in str(exc), str(exc)
        else:
            raise AssertionError(f"{field}: accepted invalid declaration")
    discharge = PETS["capacitor_totem"]["specials"]["discharge"]
    slash = PETS["ghoul"]["specials"]["virulent_slash"]
    for table, records, key, changes, field in (
        ("CLASSES", CLASSES, "mage", {"color": "invalid"}, "color"),
        ("CLASSES", CLASSES, "mage", {"description": " "}, "description"),
        ("CLASSES", CLASSES, "mage", {"resources": {"mp": 50, "energy": 1}}, "resources"),
        ("ABILITIES", ABILITIES, "fireball", {"cost": {"mp": True}}, "cost.mp"),
        ("ABILITIES", ABILITIES, "fireball", {"cost": {"chi": 1}}, "cost"),
        ("ABILITIES", ABILITIES, "fireball", {"scaling": {"int": float("nan")}}, "scaling.int"),
        ("ABILITIES", ABILITIES, "fireball", {"target_mode": "invalid"}, "target_mode"),
        ("ABILITIES", ABILITIES, "fireball", {"on_hit_effects": [{"id": "absent"}]}, "on_hit_effects[0].id"),
        ("ABILITIES", ABILITIES, "fireball", {"dice": {"type": "d0"}}, "dice.type"),
        ("ABILITIES", ABILITIES, "agony", {"dot": {"id": "stunned", "duration": 1}}, "dot.id"),
        ("ABILITIES", ABILITIES, "agony", {"dot": {"id": "agony"}}, "dot.duration"),
        ("ABILITIES", ABILITIES, "agony", {"dot": {"id": "agony", "duration": 10}}, "dot"),
        ("ABILITIES", ABILITIES, "fireball", {"reject_if_active": True}, "reject_if_active"),
        ("ABILITIES", ABILITIES, "fireball", {"spends_up_to": 50}, "spends_up_to"),
        ("ABILITIES", ABILITIES, "shred", {"conditional_damage": [{"bonus_pct": 30}]}, "conditional_damage[0]"),
        ("ABILITIES", ABILITIES, "shred", {"conditional_damage": [{"bonus_pct": 30, "target_effect_tag": "bled"}]},
         "conditional_damage[0].target_effect_tag"),
        ("ABILITIES", ABILITIES, "swipe", {"conditional_damage": ABILITIES["shred"]["conditional_damage"]},
         "conditional_damage[0]"),
        ("ABILITIES", ABILITIES, "rejuvenation", {"hot": {**ABILITIES["rejuvenation"]["hot"], "id": "rip"}}, "hot.id"),
        ("ABILITIES", ABILITIES, "starfall", {"direct_damage": True}, "battlefield"),
        ("EFFECT_TEMPLATES", EFFECT_TEMPLATES, "tigers_fury", {"outgoing_damage_schools": ["magical"]},
         "outgoing_damage_schools"),
        ("EFFECT_TEMPLATES", EFFECT_TEMPLATES, "shooting_stars", {"free_cost": {"resource": "mp", "abilities": ["absent"]}},
         "free_cost.abilities"),
        ("EFFECT_TEMPLATES", EFFECT_TEMPLATES, "moonfire",
         {"tick_proc": {**EFFECT_TEMPLATES["moonfire"]["tick_proc"], "chance": 2}}, "tick_proc"),
        ("ABILITIES", ABILITIES, "storm_bolt", {"cannot_miss": False}, "cannot_miss"),
        ("EFFECT_TEMPLATES", EFFECT_TEMPLATES, "crimson_vial", {"regen": {"hp_pct": 30, "hp_pct_turns": 0}}, "regen.hp_pct_turns"),
        ("EFFECT_TEMPLATES", EFFECT_TEMPLATES, "agony", {"duration": -1}, "duration"),
        ("EFFECT_TEMPLATES", EFFECT_TEMPLATES, "agony", {"tick_ramp": {"step": 1}}, "tick_ramp.max"),
        ("EFFECT_TEMPLATES", EFFECT_TEMPLATES, "stealth", {"on_reapply": "extend"}, "on_reapply"),
        ("ITEMS", ITEMS, "rage_crystal", {"passive": {"type": "missing"}}, "passive[0].type"),
        ("ITEMS", ITEMS, "shadowmourne", {"passive": {**ITEMS["shadowmourne"]["passive"], "target_mode": "self"}},
         "passive[0].target_mode"),
        ("ITEMS", ITEMS, "rage_crystal", {"passive": {"type": "resource_gain_multiplier", "resource": "rage"}},
         "passive[0].multiplier"),
        ("PETS", PETS, "imp", {"behavior_id": "missing"}, "behavior_id"),
        *(("PETS", PETS, "ghoul", {"specials": {"virulent_slash": {**slash, **change}}},
           f"specials.virulent_slash{field}")
          for change, field in (
              ({"dot": {**slash["dot"], "id": "stunned"}}, ".dot.id"), ({"dot": {**slash["dot"], "duration": 0}}, ".dot.duration"),
              ({"dot": {**slash["dot"], "scaling": {}}}, ".dot"), ({"school": "chaos"}, ".school"),
              ({"action_text": " "}, ""),
          )),
        ("PETS", PETS, "imp", {"behavior_id": "charge_special", "behavior": "charge_special"}, "behavior_id"),
        *(("PETS", PETS, "capacitor_totem", {"specials": {"discharge": {**discharge, **change}}},
           f"specials.discharge{field}")
          for change, field in (
              ({"charge_turns": 0}, ".charge_turns"), ({"charge_text": " "}, ".charge_text"),
              ({"timing": "later"}, ".timing"), ({"target": "everyone"}, ".target"),
              ({"consumes_self": 1}, ".consumes_self"), ({"effect_id": "divine_shield"}, ".effect_id"),
              ({"hit_text": " "}, ".hit_text"), ({"remove_effects": ["stealt"]}, ".remove_effects"),
              ({"charge_turn": 1}, ""),
          )),
    ):
        try:
            _check_record(table, key, {**records[key], **changes})
        except AssertionError as exc:
            assert f"{table}.{key}.{field}" in str(exc), str(exc)
        else:
            raise AssertionError(f"{table}.{key}.{field}: accepted invalid fixture")
    return True
