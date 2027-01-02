"""Phase A validation suite for effect tags and blink-like effect ownership."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Dict, Set

from regression_suite import ABILITIES, EFFECT_TEMPLATES, PETS, effects, make_match, submit_turn  # type: ignore
from games.duel.engine.damage_types import damage_school


PHASE_A_EXPECTED_TAGS: Dict[str, Set[str]] = {
    "iceblock": {"immune_all"},
    "unending_resolve": {"immune_all"},
    "divine_shield": {"immune_all"},
    "die_by_sword": {"immune_part"},
    "cloak_of_shadows": {"immune_part"},
    "stealth": {"stealth"},
    "stunned": {"incapacitating_cc"},
    "feared": {"incapacitating_cc", "break_on_damage"},
    "ring_of_ice_freeze": {"incapacitating_cc", "break_on_damage"},
    "freezing_trap_freeze": {"incapacitating_cc", "break_on_damage"},
    "cyclone": {"incapacitating_cc"},
    "blink": {"blink_like"},
    "demonic_gateway": {"blink_like"},
    "teleport": {"blink_like"},
    "disengage": {"blink_like"},
    "blocking_defence": {"redirect"},
    "dark_pact": {"absorb"},
    "shield_of_vengeance": {"absorb"},
    "ignore_pain": {"absorb"},
    "shielded": {"absorb"},
    "power_word_shield": {"absorb"},
    "ice_barrier": {"absorb"},
    "die_by_sword_mitigation": {"damage_reduction"},
    "pain_suppression": {"damage_reduction"},
    "barkskin": {"damage_reduction"},
    "ironbark": {"damage_reduction"},
    "icebound_fortitude": {"damage_reduction"},
    "aspect_of_turtle": {"damage_reduction"},
    "burn": {"dot"},
    "agony": {"dot"},
    "corruption": {"dot"},
    "unstable_affliction": {"dot"},
    "vampiric_touch": {"dot"},
    "devouring_plague": {"dot"},
    "dragon_roar_bleed": {"dot", "bleed"},
    "rip": {"dot", "bleed"},
    "rake": {"dot", "bleed"},
    "thrash": {"dot", "bleed"},
    "primal_wrath": {"dot", "bleed"},
    "moonfire": {"dot"},
    "sunfire": {"dot"},
    "wildfire_burn": {"dot"},
    "frost_fever": {"dot"},
    "blood_plague": {"dot"},
    "virulent_plague": {"dot"},
    "regrowth": {"hot"},
    "rejuvenation": {"hot"},
    "frenzied_regeneration": {"hot"},
    "hot_streak": {"proc"},
    "ambush": {"proc"},
    "shot_in_the_dark": {"proc"},
    "venom_flask": {"dot"},
    "crimson_vial": {"hot"},
    "crusader_empower": {"proc"},
    "paladin_final_verdict_empowered": {"proc"},
    "mind_blast_empowered": {"proc"},
    "shadowy_insight": {"proc"},
    "arcane_surge": {"proc"},
    "raptor_strike_proc": {"proc"},
    "rip_ready": {"proc"},
    "shooting_stars": {"proc"},
    "starfire_ready": {"proc"},
    "bear_form": {"form"},
    "cat_form": {"form"},
    "moonkin_form": {"form"},
    "tree_form": {"form"},
}

PHASE_A_UNTAGGED = {
    "demonic_circle",
    "evasion",
    "thistle_tea",
    "mindgames",
    "shadowfiend",
    "avenging_wrath",
    "ironfur",
    "starfall",
    "celestial_alignment",
    "tigers_fury",
    "natures_swiftness",
    "typhoon_disoriented",
    "thunderstorm",
    "item_passive_template",
    "bear_form_stats",
    "cat_form_stats",
    "moonkin_form_stats",
    "tree_form_stats",
}

PHASE_C_EXPECTED_RESOLUTION_LAYERS: Dict[str, str] = {
    "stunned": "action_denial",
    "feared": "action_denial",
    "ring_of_ice_freeze": "action_denial",
    "freezing_trap_freeze": "action_denial",
    "cyclone": "action_denial",
    "blink": "hit_resolution",
    "demonic_gateway": "hit_resolution",
    "teleport": "hit_resolution",
    "disengage": "hit_resolution",
    "evasion": "hit_resolution",
    "blocking_defence": "target_resolution",
    "stealth": "pre_resolution_protection",
    "aspect_of_turtle": "pre_resolution_protection",
    "divine_shield": "pre_resolution_protection",
    "iceblock": "pre_resolution_protection",
    "cloak_of_shadows": "pre_resolution_protection",
    "unending_resolve": "pre_resolution_protection",
    "die_by_sword_mitigation": "damage_modification",
    "pain_suppression": "damage_modification",
    "barkskin": "damage_modification",
    "ironbark": "damage_modification",
    "ironfur": "damage_modification",
    "celestial_alignment": "damage_modification",
    "tigers_fury": "damage_modification",
    "icebound_fortitude": "damage_modification",
    "dark_pact": "damage_application",
    "shield_of_vengeance": "damage_application",
    "ignore_pain": "damage_application",
    "shielded": "damage_application",
    "power_word_shield": "damage_application",
    "ice_barrier": "damage_application",
    "burn": "end_of_turn",
    "agony": "end_of_turn",
    "corruption": "end_of_turn",
    "unstable_affliction": "end_of_turn",
    "vampiric_touch": "end_of_turn",
    "devouring_plague": "end_of_turn",
    "dragon_roar_bleed": "end_of_turn",
    "rip": "end_of_turn",
    "rake": "end_of_turn",
    "thrash": "end_of_turn",
    "primal_wrath": "end_of_turn",
    "moonfire": "end_of_turn",
    "sunfire": "end_of_turn",
    "starfall": "end_of_turn",
    "wildfire_burn": "end_of_turn",
    "frost_fever": "end_of_turn",
    "blood_plague": "end_of_turn",
    "virulent_plague": "end_of_turn",
    "regrowth": "end_of_turn",
    "rejuvenation": "end_of_turn",
    "frenzied_regeneration": "end_of_turn",
    "hot_streak": "action_selection_modifiers",
    "ambush": "action_selection_modifiers",
    "shot_in_the_dark": "action_selection_modifiers",
    "venom_flask": "end_of_turn",
    "crimson_vial": "end_of_turn",
    "crusader_empower": "action_selection_modifiers",
    "paladin_final_verdict_empowered": "action_selection_modifiers",
    "mind_blast_empowered": "action_selection_modifiers",
    "shadowy_insight": "action_selection_modifiers",
    "arcane_surge": "action_selection_modifiers",
    "raptor_strike_proc": "action_selection_modifiers",
    "rip_ready": "action_selection_modifiers",
    "shooting_stars": "action_selection_modifiers",
    "natures_swiftness": "action_selection_modifiers",
    "starfire_ready": "action_selection_modifiers",
    "bear_form": "pre_action_state",
    "cat_form": "pre_action_state",
    "moonkin_form": "pre_action_state",
    "tree_form": "pre_action_state",
    "demonic_circle": "pre_action_state",
    "shadowfiend": "effect_application",
}


def _has_effect(player, effect_id: str) -> bool:
    return any(fx.get("id") == effect_id for fx in player.effects)


def test_phase_a_expected_effect_tags_present() -> None:
    for effect_id, expected in PHASE_A_EXPECTED_TAGS.items():
        effect = EFFECT_TEMPLATES[effect_id]
        actual = set(effect.get("tags") or [])
        missing = expected - actual
        assert not missing, f"{effect_id} missing tags: {sorted(missing)}"


def test_phase_a_untagged_effects_remain_untagged() -> None:
    for effect_id in PHASE_A_UNTAGGED:
        effect = EFFECT_TEMPLATES[effect_id]
        assert not effect.get("tags"), f"{effect_id} should remain untagged in Phase A"


def test_psychic_scream_reuses_live_feared_effect_family() -> None:
    assert "psychic_scream" not in EFFECT_TEMPLATES, "Unused psychic_scream effect template should be removed"
    ability = ABILITIES["psychic_scream"]
    target_effect = (ability.get("target_effects") or [])[0]
    assert target_effect.get("id") == "feared", "Psychic Scream should keep using feared as the live fear-state"


def test_warlock_blink_like_tag_membership() -> None:
    assert "blink_like" in (EFFECT_TEMPLATES["blink"].get("tags") or [])
    assert "blink_like" in (EFFECT_TEMPLATES["disengage"].get("tags") or [])
    assert "blink_like" in (EFFECT_TEMPLATES["demonic_gateway"].get("tags") or [])
    assert "blink_like" in (EFFECT_TEMPLATES["teleport"].get("tags") or [])
    assert "blink_like" not in (EFFECT_TEMPLATES["demonic_circle"].get("tags") or [])


def test_warlock_gateway_and_teleport_preserve_miss_behavior() -> None:
    gateway_match = make_match("warrior", "warlock", seed=7601)
    submit_turn(gateway_match, "basic_attack", "demonic_gateway")
    warlock = gateway_match.state[gateway_match.players[1]]
    assert _has_effect(warlock, "demonic_gateway"), "Demonic Gateway effect should be active after cast"
    assert any("Target fled through the portal — Miss." in line for line in gateway_match.log), "Gateway miss log should be preserved"

    teleport_match = make_match("warrior", "warlock", seed=7602)
    submit_turn(teleport_match, "pass_turn", "demonic_circle")
    submit_turn(teleport_match, "basic_attack", "teleport")
    warlock_tp = teleport_match.state[teleport_match.players[1]]
    assert _has_effect(warlock_tp, "teleport"), "Teleport effect should be active after cast"
    assert any("Target returned to their dark ward — Miss." in line for line in teleport_match.log), "Teleport miss log should be preserved"


def test_pet_attack_into_gateway_and_teleport_uses_effect_owned_miss_logs() -> None:
    gateway_match = make_match("warlock", "warlock", seed=7610)
    submit_turn(gateway_match, "summon_imp", "pass_turn")
    submit_turn(gateway_match, "pass_turn", "demonic_gateway")
    defender = gateway_match.state[gateway_match.players[1]]
    hp_before = defender.res.hp
    submit_turn(gateway_match, "pass_turn", "pass_turn")
    assert defender.res.hp == hp_before, "Gateway should still avoid pet single-target attacks"
    assert any("Target fled through the portal — Miss." in line for line in gateway_match.log), "Gateway miss log should appear for pet attacks"

    teleport_match = make_match("warlock", "warlock", seed=7611)
    submit_turn(teleport_match, "summon_imp", "demonic_circle")
    submit_turn(teleport_match, "pass_turn", "teleport")
    defender_tp = teleport_match.state[teleport_match.players[1]]
    hp_before_tp = defender_tp.res.hp
    submit_turn(teleport_match, "pass_turn", "pass_turn")
    assert defender_tp.res.hp == hp_before_tp, "Teleport should still avoid pet single-target attacks"
    assert any("Target returned to their dark ward — Miss." in line for line in teleport_match.log), "Teleport miss log should appear for pet attacks"


def test_harmful_target_effect_path_keeps_gateway_teleport_miss_logs() -> None:
    gateway_match = make_match("warlock", "warlock", seed=7612)
    submit_turn(gateway_match, "pass_turn", "demonic_gateway")
    submit_turn(gateway_match, "fear", "pass_turn")
    defender = gateway_match.state[gateway_match.players[1]]
    assert not _has_effect(defender, "feared"), "Gateway should cause harmful target_effect misses"
    assert any("Target fled through the portal — Miss." in line for line in gateway_match.log), "Gateway miss log should be preserved for harmful target_effects"

    teleport_match = make_match("warlock", "warlock", seed=7613)
    submit_turn(teleport_match, "pass_turn", "demonic_circle")
    submit_turn(teleport_match, "pass_turn", "teleport")
    submit_turn(teleport_match, "fear", "pass_turn")
    defender_tp = teleport_match.state[teleport_match.players[1]]
    assert not _has_effect(defender_tp, "feared"), "Teleport should cause harmful target_effect misses"
    assert any("Target returned to their dark ward — Miss." in line for line in teleport_match.log), "Teleport miss log should be preserved for harmful target_effects"


def test_psychic_scream_aoe_fear_applies_feared_to_champion_and_pets() -> None:
    match = make_match("priest", "warlock", seed=7701)
    submit_turn(match, "pass_turn", "summon_imp")
    submit_turn(match, "pass_turn", "summon_imp")
    submit_turn(match, "pass_turn", "summon_imp")

    submit_turn(match, "psychic_scream", "pass_turn")
    warlock = match.state[match.players[1]]
    assert _has_effect(warlock, "feared"), "Psychic Scream should fear the enemy champion"
    for pet_id in sorted(warlock.pets.keys()):
        assert _has_effect(warlock.pets[pet_id], "feared"), f"Psychic Scream should fear pet {pet_id}"


def test_psychic_scream_status_text_and_family_alignment() -> None:
    ability = ABILITIES["psychic_scream"]
    target_effect = (ability.get("target_effects") or [])[0]
    assert target_effect.get("id") == "feared", "Psychic Scream should reuse the fear family effect id"

    match = make_match("priest", "warlock", seed=7702)
    submit_turn(match, "psychic_scream", "pass_turn")
    warlock = match.state[match.players[1]]
    feared = next((fx for fx in warlock.effects if fx.get("id") == "feared"), None)
    assert feared is not None, "Psychic Scream should apply feared"
    assert feared.get("name") == "Feared", "Psychic Scream should expose Feared status text"
    assert feared.get("cant_act_reason") == "feared", "Psychic Scream should align with fear-style action lock"
    flags = feared.get("flags") or {}
    assert flags.get("break_on_damage") is True, "Psychic Scream should align with fear-style break-on-damage behavior"
    assert any("uses their bare hands to cast Psychic Scream. Lets out a terrifying scream fearing enemies away" in line for line in match.log), "Psychic Scream cast log text should be preserved"


def test_psychic_scream_feared_warlock_imps_do_not_act() -> None:
    match = make_match("priest", "warlock", seed=7703)
    submit_turn(match, "pass_turn", "summon_imp")
    submit_turn(match, "pass_turn", "summon_imp")
    submit_turn(match, "pass_turn", "summon_imp")

    submit_turn(match, "psychic_scream", "pass_turn")
    latest_turn = match.log[match.log.index("Turn 4") + 1:]
    assert any("is feared and cannot act." in line and "Imp" in line for line in latest_turn), "Feared imps should log cannot-act lines"
    assert not any("Imp casts Firebolt" in line for line in latest_turn), "Feared imps should not cast Firebolt"


def test_psychic_scream_feared_hunter_companion_does_not_act() -> None:
    match = make_match("priest", "hunter", seed=7704)
    submit_turn(match, "pass_turn", "call_saber")
    submit_turn(match, "psychic_scream", "pass_turn")
    latest_turn = match.log[match.log.index("Turn 2") + 1:]
    assert any("Frostsaber is feared and cannot act." in line for line in latest_turn), "Feared hunter pet should log cannot-act line"
    assert not any("Frostsaber melees the target" in line or "Frostsaber bites the target" in line for line in latest_turn), "Feared hunter pet should not attack while feared"


def test_phase_b_effect_tag_helper_api_validation() -> None:
    feared = EFFECT_TEMPLATES["feared"]
    assert effects.effect_has_tag(feared, "incapacitating_cc"), "effect_has_tag should detect tagged template effects"
    assert effects.effect_has_tag(feared, "break_on_damage"), "effect_has_tag should detect multi-tag templates"
    assert not effects.effect_has_tag(EFFECT_TEMPLATES["demonic_circle"], "blink_like"), "untagged effects should not falsely match tags"
    assert effects.effect_tags({"id": "demonic_gateway"}) == {"blink_like"}, "effect_tags should fall back to template tags by id"
    assert effects.effect_tags({"id": "demonic_circle"}) == set(), "effect_tags should safely return empty set for untagged effects"

    live_target = SimpleNamespace(effects=[], res=None)
    effects.apply_effect_by_id(live_target, "blink")
    assert effects.target_has_effect_tag(live_target, "blink_like"), "target_has_effect_tag should detect live applied effect tags"
    blink_effects = effects.target_effects_with_tag(live_target, "blink_like")
    assert len(blink_effects) == 1 and blink_effects[0].get("id") == "blink", "target_effects_with_tag should return matching live effects"
    assert effects.target_has_any_effect_tag(live_target, {"redirect", "blink_like"}), "target_has_any_effect_tag should match any provided tag"


def test_phase_b_tag_model_guardrails() -> None:
    assert effects.effect_has_tag(EFFECT_TEMPLATES["feared"], "incapacitating_cc")
    assert effects.effect_has_tag(EFFECT_TEMPLATES["feared"], "break_on_damage")
    assert effects.effect_has_tag(EFFECT_TEMPLATES["freezing_trap_freeze"], "incapacitating_cc")
    assert effects.effect_has_tag(EFFECT_TEMPLATES["freezing_trap_freeze"], "break_on_damage")
    assert effects.effect_has_tag(EFFECT_TEMPLATES["blink"], "blink_like")
    assert effects.effect_has_tag(EFFECT_TEMPLATES["demonic_gateway"], "blink_like")
    assert effects.effect_has_tag(EFFECT_TEMPLATES["teleport"], "blink_like")
    assert effects.effect_has_tag(EFFECT_TEMPLATES["disengage"], "blink_like")
    assert effects.effect_has_tag(EFFECT_TEMPLATES["blocking_defence"], "redirect")
    assert effects.effect_has_tag(EFFECT_TEMPLATES["aspect_of_turtle"], "damage_reduction")
    assert not effects.effect_has_tag(EFFECT_TEMPLATES["demonic_circle"], "blink_like")
    assert effects.effect_has_tag(EFFECT_TEMPLATES["stealth"], "stealth")
    assert not effects.effect_has_tag(EFFECT_TEMPLATES["stealth"], "immune_all")
    if "cyclone" in EFFECT_TEMPLATES:
        assert effects.effect_has_tag(EFFECT_TEMPLATES["cyclone"], "incapacitating_cc")
        assert not effects.effect_has_tag(EFFECT_TEMPLATES["cyclone"], "immune_all")


def test_phase_b_break_effects_on_damage_readthrough() -> None:
    fear_target = SimpleNamespace(
        effects=[effects.build_effect("feared"), effects.build_effect("freezing_trap_freeze")],
        res=None,
    )
    removed = effects.break_effects_on_damage(fear_target)
    assert {"feared", "freezing_trap_freeze"} <= set(removed), "tagged fear/freeze family should still be removed on damage"
    assert not fear_target.effects, "break_on_damage removal should still clear these effects from target"

    legacy_target = SimpleNamespace(
        effects=[{"id": "legacy_break_only", "flags": {"break_on_damage": True}}],
        res=None,
    )
    removed_legacy = effects.break_effects_on_damage(legacy_target)
    assert removed_legacy == ["legacy_break_only"], "legacy break_on_damage flag fallback should be preserved"
    assert not legacy_target.effects, "legacy break_on_damage effect should still be removed"


def test_phase_b_mitigation_readthrough() -> None:
    tagged_only = SimpleNamespace(
        effects=[{"id": "tagged_reduction", "tags": ["damage_reduction"], "value": 0.25}],
    )
    legacy_only = SimpleNamespace(
        effects=[{"id": "legacy_reduction", "type": "mitigation", "value": 0.25}],
    )
    assert effects.mitigation_multiplier(tagged_only) == 0.75, "damage_reduction tag path should be recognized"
    assert effects.mitigation_multiplier(legacy_only) == 0.75, "legacy mitigation type path should still be recognized"


def test_phase_b_no_gameplay_drift_core_paths() -> None:
    crowd_control_target = SimpleNamespace(
        effects=[effects.build_effect("feared")],
        res=None,
    )
    assert effects.cannot_act(crowd_control_target), "cannot_act behavior should be unchanged for feared target"
    assert effects.get_cant_act_reason(crowd_control_target) == "feared", "cant-act reason priority should be unchanged"

    immunity_target = SimpleNamespace(
        effects=[effects.build_effect("iceblock")],
        res=None,
    )
    assert effects.is_immune_all(immunity_target), "is_immune_all should remain raw-flag based and unchanged"
    assert effects.is_damage_immune(immunity_target, "magic"), "is_damage_immune behavior should be unchanged"

    blink_match = make_match("warrior", "warlock", seed=7802)
    submit_turn(blink_match, "basic_attack", "demonic_gateway")
    assert any("Target fled through the portal — Miss." in line for line in blink_match.log), "blink-like miss behavior should be unchanged"

    form_target = SimpleNamespace(effects=[], res=None)
    effects.apply_form(form_target, "bear_form")
    assert effects.current_form_id(form_target) == "bear_form", "form resolution should remain unchanged"


def test_phase_c_resolution_constants_consistency() -> None:
    assert isinstance(effects.RESOLUTION_LAYERS, dict)
    assert isinstance(effects.ENGINE_RESOLUTION_ORDER, list)
    assert effects.ENGINE_RESOLUTION_ORDER == [
        "pre_action_state",
        "action_selection_modifiers",
        "action_denial",
        "pre_resolution_protection",
        "target_resolution",
        "hit_resolution",
        "damage_modification",
        "damage_application",
        "post_damage_reactions",
        "effect_application",
        "end_of_turn",
    ], "ENGINE_RESOLUTION_ORDER must match locked design"
    for layer in effects.ENGINE_RESOLUTION_ORDER:
        assert layer in effects.RESOLUTION_LAYERS, f"{layer} missing from RESOLUTION_LAYERS"


def test_phase_c_resolution_layers_are_known_and_mapped() -> None:
    known_layers = set(effects.ENGINE_RESOLUTION_ORDER)
    for effect_id, template in EFFECT_TEMPLATES.items():
        layer = template.get("resolution_layer")
        if layer is None:
            continue
        assert layer in known_layers, f"{effect_id} has unknown resolution layer: {layer}"
    for effect_id, expected_layer in PHASE_C_EXPECTED_RESOLUTION_LAYERS.items():
        assert EFFECT_TEMPLATES[effect_id].get("resolution_layer") == expected_layer


def test_phase_c_resolution_layer_helper_api_template_and_live_effects() -> None:
    assert effects.is_valid_resolution_layer("action_denial")
    assert not effects.is_valid_resolution_layer("fear")
    assert effects.effect_resolution_layer(EFFECT_TEMPLATES["feared"]) == "action_denial"
    assert effects.effect_resolution_layer({"id": "teleport"}) == "hit_resolution"
    assert effects.effect_resolution_layer({"id": "unknown_effect"}) is None
    assert effects.effect_resolution_layer(None) is None

    live_target = SimpleNamespace(effects=[], res=None)
    effects.apply_effect_by_id(live_target, "blink")
    effects.apply_effect_by_id(live_target, "feared")
    hit_effects = effects.target_effects_in_resolution_layer(live_target, "hit_resolution")
    assert [effect.get("id") for effect in hit_effects] == ["blink"]
    assert effects.target_has_resolution_layer(live_target, "action_denial")
    assert not effects.target_has_resolution_layer(live_target, "effect_application")
    assert effects.target_effects_in_resolution_layer(live_target, "fear") == []


def test_phase_c_resolution_layer_guardrails() -> None:
    feared = EFFECT_TEMPLATES["feared"]
    assert effects.effect_has_tag(feared, "incapacitating_cc"), "tags should remain semantic identity metadata"
    assert feared.get("resolution_layer") == "action_denial", "resolution layer should remain separate timing metadata"
    assert EFFECT_TEMPLATES["iceblock"]["display"]["priority"] == 90, "display.priority must remain unchanged"

    blink_match = make_match("warrior", "warlock", seed=8801)
    submit_turn(blink_match, "basic_attack", "demonic_gateway")
    assert any("Target fled through the portal — Miss." in line for line in blink_match.log), "resolver behavior should remain unchanged"


def _hostile_effects():
    """Yield every effect that abilities and pet specials put on the enemy side."""
    for ability_id, ability in ABILITIES.items():
        entries = [*(ability.get("target_effects") or []), *(ability.get("target_effects_on_hit") or [])]
        entries.extend(ability.get("empowered_by", {}).get("target_effects_override", []))
        entries.append(ability.get("dot") or {})
        for entry in entries:
            if entry.get("id"):  # Flare removes an effect instead of applying one.
                # Combat names an effect after the spell behind it, and so does the effects panel.
                overrides = {"source_ability_name": ability["name"], **(entry.get("overrides") or {})}
                yield f"ABILITIES.{ability_id}", effects.build_effect(entry["id"], overrides=overrides)
    for pet_id, pet in PETS.items():
        for special_id, special in (pet.get("specials") or {}).items():
            if special.get("target") == "enemies":
                yield f"PETS.{pet_id}.{special_id}", effects.build_effect(special["effect_id"])
            if special.get("dot"):
                yield f"PETS.{pet_id}.{special_id}", effects.build_effect(special["dot"]["id"])


def test_effects_on_enemies_are_marked_harmful() -> None:
    # Protection, redirects and miss effects only see effects marked harmful.
    # Typhoon was not, so it went through Cloak of Shadows and Turtle.
    for source, effect in _hostile_effects():
        assert effects.is_harmful_effect(effect), (
            f"{source}: {effect['id']} hits enemies but is not harmful. Give it a debuff, dot or cc category."
        )


def test_crowd_control_on_enemies_is_tagged() -> None:
    # Total immunity ends crowd control by this tag, so an untagged stun would outlast Ice Block.
    for source, effect in _hostile_effects():
        assert effects.is_crowd_control_effect(effect) == effects.effect_has_tag(effect, "incapacitating_cc"), (
            f"{source}: {effect['id']} needs the incapacitating_cc tag exactly when it stops its target from acting."
        )


def test_effects_on_enemies_carry_the_school_of_their_spell() -> None:
    # Protection reads the effect's own school. A magical spell that shares the
    # school-less ``stunned`` effect would not be stopped by Cloak of Shadows.
    for source, effect in _hostile_effects():
        try:
            damage_school(effects.normalize_school(effect.get("school")), effect.get("subschool"))
        except ValueError as exc:
            raise AssertionError(
                f"{source}: {effect['id']} needs a physical school, or a magical one with a subschool. {exc}"
            ) from exc
        spell = ABILITIES.get(source.removeprefix("ABILITIES."))
        if spell is None:
            continue  # A pet special has no school of its own.
        shown = effects.normalize_school(spell.get("school") or spell.get("damage_type")), spell.get("subschool")
        applied = effects.normalize_school(effect["school"]), effect.get("subschool")
        assert shown == applied, f"{source}: the spell is {shown}, but {effect['id']} is {applied}."


def test_effect_panel_lists_debuffs_under_their_school() -> None:
    for source, effect in _hostile_effects():
        match = make_match("warrior", "warrior", seed=1)
        target = match.state[match.players[0]]
        target.effects = [effect]
        shown = {bucket for bucket, entries in effects.build_effect_panel_payload(target).items() if entries}
        school = effects.normalize_school(effect.get("school"))
        expected = "debuffs_magical" if school == "magical" else "debuffs_physical"
        if effect.get("dispel_kind") in ("disease", "poison"):
            expected = "debuffs_" + effect["dispel_kind"]
            assert shown == {expected}
        assert shown <= {expected}, f"{source}: {effect['id']} is {school} but shows under {sorted(shown)}"


def run_all() -> list[tuple[str, bool, str]]:
    tests = [
        test_phase_a_expected_effect_tags_present,
        test_phase_a_untagged_effects_remain_untagged,
        test_psychic_scream_reuses_live_feared_effect_family,
        test_warlock_blink_like_tag_membership,
        test_warlock_gateway_and_teleport_preserve_miss_behavior,
        test_pet_attack_into_gateway_and_teleport_uses_effect_owned_miss_logs,
        test_harmful_target_effect_path_keeps_gateway_teleport_miss_logs,
        test_psychic_scream_aoe_fear_applies_feared_to_champion_and_pets,
        test_psychic_scream_status_text_and_family_alignment,
        test_psychic_scream_feared_warlock_imps_do_not_act,
        test_psychic_scream_feared_hunter_companion_does_not_act,
        test_phase_b_effect_tag_helper_api_validation,
        test_phase_b_tag_model_guardrails,
        test_phase_b_break_effects_on_damage_readthrough,
        test_phase_b_mitigation_readthrough,
        test_phase_b_no_gameplay_drift_core_paths,
        test_phase_c_resolution_constants_consistency,
        test_phase_c_resolution_layers_are_known_and_mapped,
        test_phase_c_resolution_layer_helper_api_template_and_live_effects,
        test_phase_c_resolution_layer_guardrails,
        test_effects_on_enemies_are_marked_harmful,
        test_crowd_control_on_enemies_is_tagged,
        test_effects_on_enemies_carry_the_school_of_their_spell,
        test_effect_panel_lists_debuffs_under_their_school,
    ]
    results: list[tuple[str, bool, str]] = []
    for test in tests:
        try:
            test()
            results.append((test.__name__, True, ""))
        except AssertionError as exc:
            results.append((test.__name__, False, str(exc)))
    return results


if __name__ == "__main__":
    failures = [entry for entry in run_all() if not entry[1]]
    for name, ok, reason in run_all():
        print(f"PASS: {name}" if ok else f"FAIL: {name} -> {reason}")
    if failures:
        raise SystemExit(1)
