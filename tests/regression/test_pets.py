"""Pet, totem, and summon regression scenarios (memory, death, resources, AI, mitigation).

Moved verbatim from tests/regression_suite.py; registered in
tests/regression/registry.py, which preserves the original run order.
"""
from __future__ import annotations

import re
import sys

from typing import Any
from unittest.mock import patch

from harness import (
    ABILITIES,
    CLASSES,
    PETS,
    PET_AI,
    PetState,
    SOCKETS,
    _has_effect,
    _player_states,
    _turn_lines,
    effects,
    make_match,
    resolver,
    run_turns,
    submit_turn,
)
from games.duel.engine.combat_log import damage_text, participant_ref

from .helpers import (
    _DEF_PASS,
    _active_pet,
    _add_pet,
    _expected_mitigated,
    _guard_with_boar,
    _redirected_boar_damage_taken,
)


def scenario_pet_summon_data_driven() -> bool:
    warlock_match = make_match("warlock", "priest", seed=123)
    for _ in range(4):
        warlock_match.state[warlock_match.players[0]].cooldowns["summon_imp"] = []
        submit_turn(warlock_match, "summon_imp", _DEF_PASS)
    warlock = warlock_match.state[warlock_match.players[0]]
    imp_ids = sorted(pid for pid, pet in warlock.pets.items() if pet.template_id == "imp")
    assert len(imp_ids) == 3, "Imps should obey max_count"

    priest_match = make_match("priest", "warrior", seed=123)
    run_turns(priest_match, [("shadowfiend", _DEF_PASS)])
    priest = priest_match.state[priest_match.players[0]]
    fiend_ids = sorted(pid for pid, pet in priest.pets.items() if pet.template_id == "shadowfiend")
    assert len(fiend_ids) == 1, "Shadowfiend should exist in PlayerState.pets"
    fiend_id = fiend_ids[0]
    fiend_hp_before = priest.pets[fiend_id].hp

    run_turns(priest_match, [("shadowfiend", _DEF_PASS)])
    priest = priest_match.state[priest_match.players[0]]
    fiend_ids_after = sorted(pid for pid, pet in priest.pets.items() if pet.template_id == "shadowfiend")
    assert fiend_ids_after == [fiend_id], "Shadowfiend should refresh instead of duplicating"
    assert priest.pets[fiend_id].hp >= fiend_hp_before, "Refreshed Shadowfiend should reset/refresh hp"

    recent = "\n".join((warlock_match.log[-30:] + priest_match.log[-30:]))
    assert "casts Firebolt" in recent or "melees the target" in recent, "Summoned pets should act in pet phase"
    return True


def scenario_pet_totem_runtime_normalization_phase1() -> bool:
    rules = sys.modules["games.duel.engine.rules"]
    expected_imp_firebolt = rules.base_damage(5, 0.7, 3)

    def _run_imp_damage(owner_int: int) -> tuple[int, Any]:
        match = make_match("warlock", "warrior", seed=222)
        warlock_sid, warrior_sid = match.players
        warlock = match.state[warlock_sid]
        warrior = match.state[warrior_sid]
        warlock.stats["int"] = owner_int
        hp_before = warrior.res.hp

        original_roll = PET_AI.roll
        original_reduction = PET_AI._damage_after_reduction
        PET_AI.roll = lambda die, rng: 3 if die == "d4" else original_roll(die, rng)
        PET_AI._damage_after_reduction = lambda raw, enemy, school, subschool=None: raw
        try:
            submit_turn(match, "summon_imp", _DEF_PASS)
        finally:
            PET_AI.roll = original_roll
            PET_AI._damage_after_reduction = original_reduction

        imp = next(iter(warlock.pets.values()))
        dmg = hp_before - warrior.res.hp
        return dmg, imp

    low_owner_damage, low_owner_imp = _run_imp_damage(owner_int=1)
    high_owner_damage, high_owner_imp = _run_imp_damage(owner_int=500)
    assert low_owner_damage == expected_imp_firebolt, "Imp Firebolt should use [Intellect * 0.7 + d4] with Imp intellect"
    assert high_owner_damage == expected_imp_firebolt, "Imp Firebolt should not scale from owner intellect"

    imp_stats = high_owner_imp.stats
    assert imp_stats == {"acc": 98, "atk": 1, "crit": 7, "def": 5, "eva": 0, "int": 5, "magic_resist": 0, "spirit": 0}, "Imp runtime stats should be fully explicit and normalized"
    assert high_owner_imp.mp == 9 and high_owner_imp.mp_max == 10, "Imp mana runtime values should be explicit and reflect Firebolt cost with passive regen"
    assert high_owner_imp.entity_type == "demon", "Imp should keep demon entity_type"

    hunter_match = make_match("hunter", "warrior", seed=333)
    submit_turn(hunter_match, "call_saber", _DEF_PASS)
    hunter = hunter_match.state[hunter_match.players[0]]
    saber = _active_pet(hunter, "frostsaber")
    assert saber is not None and isinstance(saber.stats, dict), "Hunter pets should still summon with normalized runtime stats"
    assert saber.hp > 0 and saber.hp_max > 0, "Hunter pet behavior should remain functional after normalization"

    totem_match = make_match("shaman", "warrior", seed=334)
    submit_turn(totem_match, "mana_tide_totem", _DEF_PASS)
    shaman = totem_match.state[totem_match.players[0]]
    totem = _active_pet(shaman, "mana_tide_totem")
    assert totem is not None, "Totem should still summon"
    assert totem.entity_type == "totem", "Totems should keep totem entity_type"
    assert isinstance(totem.stats, dict) and {"atk", "int", "def", "spirit", "crit", "acc", "eva"} <= set(totem.stats.keys()), "Totem runtime should include normalized stat shape"

    control_match = make_match("mage", "warrior", seed=335)
    warrior_hp_before = control_match.state[control_match.players[1]].res.hp
    submit_turn(control_match, "fireball", _DEF_PASS)
    assert control_match.state[control_match.players[1]].res.hp < warrior_hp_before, "Non-pet class behavior should remain unchanged in this phase"
    return True


def scenario_pet_totem_runtime_normalization_phase2b() -> bool:
    original_roll = PET_AI.roll
    original_reduction = PET_AI._damage_after_reduction
    original_hit_chance = PET_AI.hit_chance
    original_frostsaber_chance = PETS["frostsaber"]["special_chance"]
    original_serpent_chance = PETS["emerald_serpent"]["special_chance"]
    original_boar_chance = PETS["barrens_boar"]["special_chance"]
    PETS["frostsaber"]["special_chance"] = 0.0
    PETS["emerald_serpent"]["special_chance"] = 0.0
    PETS["barrens_boar"]["special_chance"] = 0.0
    PET_AI.hit_chance = lambda acc, eva: 100
    PET_AI._damage_after_reduction = lambda raw, enemy, school, subschool=None: raw
    PET_AI.roll = lambda die, rng: {"d4": 2, "d6": 4}.get(die, original_roll(die, rng))
    try:
        # Shadowfiend explicit stats + melee formula + mana restore identity.
        fiend_match = make_match("priest", "warrior", seed=700)
        priest_sid, warrior_sid = fiend_match.players
        priest = fiend_match.state[priest_sid]
        warrior = fiend_match.state[warrior_sid]
        priest.stats["int"] = 999
        hp_before = warrior.res.hp
        submit_turn(fiend_match, "shadowfiend", _DEF_PASS)
        assert hp_before - warrior.res.hp == 7, "Shadowfiend should use [Attack * 1.0 + d4] with explicit pet attack"
        fiend = _active_pet(priest, "shadowfiend")
        assert fiend is not None and fiend.stats == {"acc": 98, "atk": 5, "crit": 7, "def": 8, "eva": 0, "int": 0, "magic_resist": 0, "spirit": 0}, "Shadowfiend runtime stats should be normalized and explicit"
        assert fiend.entity_type == "demon", "Shadowfiend should remain a demon entity"
        assert any("Shadowfiend restores 13 mana" in line for line in fiend_match.log), "Shadowfiend should still restore owner mana on hit"

        # Frostsaber energy model + basic + bite costs/formulas.
        saber_match = make_match("hunter", "warrior", seed=701)
        hunter_sid, warrior_sid = saber_match.players
        hunter = saber_match.state[hunter_sid]
        warrior = saber_match.state[warrior_sid]
        submit_turn(saber_match, "call_saber", _DEF_PASS)
        saber = _active_pet(hunter, "frostsaber")
        assert saber is not None, "Frostsaber should summon"
        assert (saber.energy_max, saber.energy) == (30, 30), "Frostsaber should passively regen 5 energy each turn and clamp at max"
        saber.energy = 7
        submit_turn(saber_match, _DEF_PASS, _DEF_PASS)
        assert saber.energy == 12, "Frostsaber basic attacks should not consume energy; passive regen should add 5 each turn"
        saber.energy = 20
        hp_before = warrior.res.hp
        hunter.pending_pet_command = "special"
        submit_turn(saber_match, _DEF_PASS, _DEF_PASS)
        assert hp_before - warrior.res.hp == 16, "Frostsaber Bite should use [Attack * 2.0 + d6]"
        assert saber.energy == 5, "Forced Bite should pay 20 and still receive +5 passive end-of-turn regen"

        # Emerald Serpent mana model + Lightning Breath scaling/heal-from-actual-damage.
        serpent_match = make_match("hunter", "warrior", seed=702)
        hunter_sid, warrior_sid = serpent_match.players
        hunter = serpent_match.state[hunter_sid]
        warrior = serpent_match.state[warrior_sid]
        hunter.res.hp -= 20
        submit_turn(serpent_match, "call_serpent", _DEF_PASS)
        serpent = _active_pet(hunter, "emerald_serpent")
        assert serpent is not None and serpent.mp_max == 40, "Emerald Serpent should use explicit 40 mana pool"
        assert serpent.mp == 40, "Emerald Serpent passive mana regen should clamp at max when already full"
        serpent.hp = 5
        warrior_hp_before = warrior.res.hp
        hunter_hp_before = hunter.res.hp
        hunter.pending_pet_command = "special"
        submit_turn(serpent_match, _DEF_PASS, _DEF_PASS)
        assert warrior_hp_before - warrior.res.hp == 19, "Lightning Breath should use [Intellect * 1.5 + d6]"
        assert serpent.hp == 14 and hunter.res.hp == hunter_hp_before + 9, "Lightning Breath healing should be 50% of actual HP damage dealt"
        assert serpent.mp == 27, "Lightning Breath should spend 15 mana and still receive +2 passive end-of-turn mana regen"
        serpent.mp = 39
        submit_turn(serpent_match, _DEF_PASS, _DEF_PASS)
        assert serpent.mp == 40, "Pet mana regen should clamp to max"

        # Barrens Boar rage model + no immediate special + fallback to basic with required log style.
        boar_match = make_match("hunter", "warrior", seed=703)
        hunter_sid, warrior_sid = boar_match.players
        hunter = boar_match.state[hunter_sid]
        warrior = boar_match.state[warrior_sid]
        submit_turn(boar_match, "call_boar", _DEF_PASS)
        boar = _active_pet(hunter, "barrens_boar")
        assert boar is not None and boar.rage_max == 20, "Barrens Boar should use explicit 20 max rage"
        assert boar.rage == 5, "Barrens Boar should gain rage only from basic attack"
        boar.rage = 0
        hunter.pending_pet_command = "special"
        warrior_hp_before = warrior.res.hp
        submit_turn(boar_match, _DEF_PASS, _DEF_PASS)
        assert warrior_hp_before - warrior.res.hp == 8, "Insufficient-rage special should fall back to basic attack"
        assert boar.rage == 5, "Fallback basic attack should still grant boar rage"
        assert not _has_effect(hunter, "blocking_defence"), "Boar should not apply Blocking Defence without enough rage"
        assert not any("tried to use braces to intercept attacks but didn't have enough rage" in line for line in boar_match.log), "Insufficient-resource fallback log line should be removed"

        # Mana Tide Totem and Capacitor Totem utility should not use hit/accuracy rolls; totems remain entity_type=totem.
        totem_match = make_match("shaman", "rogue", seed=704)
        shaman_sid, rogue_sid = totem_match.players
        shaman = totem_match.state[shaman_sid]
        rogue = totem_match.state[rogue_sid]
        rogue.stats["eva"] = 999
        shaman.res.mp = max(0, shaman.res.mp - 30)
        mp_before = shaman.res.mp
        submit_turn(totem_match, "mana_tide_totem", _DEF_PASS)
        mana_tide = _active_pet(shaman, "mana_tide_totem")
        assert mana_tide is not None and mana_tide.entity_type == "totem", "Mana Tide should remain a totem entity"
        assert shaman.res.mp > mp_before, "Mana Tide restore should not depend on accuracy rolls"
        assert mana_tide.stats == {"acc": 0, "atk": 0, "crit": 0, "def": 0, "eva": 0, "int": 0, "magic_resist": 0, "spirit": 0}, "Mana Tide should use explicit totem stats"

        cap_match = make_match("shaman", "rogue", seed=705)
        shaman_sid, rogue_sid = cap_match.players
        rogue = cap_match.state[rogue_sid]
        rogue.stats["eva"] = 999
        submit_turn(cap_match, "capacitor_totem", _DEF_PASS)
        assert any("is charging" in line for line in _turn_lines(cap_match, 1)), "Capacitor should charge on summon turn"
        submit_turn(cap_match, _DEF_PASS, _DEF_PASS)
        assert any("discharges!" in line for line in _turn_lines(cap_match, 2)), "Capacitor discharge should occur after one-turn delay without hit/accuracy checks"
        assert any(pet.template_id == "capacitor_totem" for pet in cap_match.state[shaman_sid].pets.values()) is False, "Capacitor Totem should disappear after discharging"

        # Broad no-unrelated-class sanity check.
        control_match = make_match("mage", "warrior", seed=706)
        hp_before = control_match.state[control_match.players[1]].res.hp
        submit_turn(control_match, "fireball", _DEF_PASS)
        assert control_match.state[control_match.players[1]].res.hp < hp_before, "Unrelated class combat behavior should remain unchanged"
        return True
    finally:
        PET_AI.roll = original_roll
        PET_AI._damage_after_reduction = original_reduction
        PET_AI.hit_chance = original_hit_chance
        PETS["frostsaber"]["special_chance"] = original_frostsaber_chance
        PETS["emerald_serpent"]["special_chance"] = original_serpent_chance
        PETS["barrens_boar"]["special_chance"] = original_boar_chance


def scenario_hunter_pet_summon_swap_memory() -> bool:
    match = make_match("hunter", "warrior", seed=123)
    hunter = match.state[match.players[0]]

    submit_turn(match, "call_saber", _DEF_PASS)
    saber = _active_pet(hunter, "frostsaber")
    assert saber is not None, "Frostsaber should summon"
    assert any("calls for Frostsaber." in line for line in _turn_lines(match, 1)), "Hunter summon log should say calls for Frostsaber"
    saber.hp = 12

    submit_turn(match, "call_serpent", _DEF_PASS)
    assert _active_pet(hunter, "frostsaber") is None, "Frostsaber should be dismissed when serpent is summoned"
    assert (hunter.hunter_pet_memory.get("frostsaber") or {}).get("hp") == 12, "Dismissed Frostsaber HP should be remembered"
    assert any("calls for Emerald Serpent." in line for line in _turn_lines(match, 2)), "Hunter summon log should say calls for Emerald Serpent"

    assert not hunter.cooldowns.get("call_saber"), "Companion calls should not go on cooldown"
    submit_turn(match, "call_saber", _DEF_PASS)
    saber = _active_pet(hunter, "frostsaber")
    assert saber is not None and saber.hp == 12, "Re-summoned Frostsaber should return with remembered HP"
    return True


def scenario_hunter_only_one_active_pet() -> bool:
    match = make_match("hunter", "warrior", seed=123)
    hunter = match.state[match.players[0]]
    run_turns(match, [("call_saber", _DEF_PASS), ("call_boar", _DEF_PASS)])
    active_templates = sorted(pet.template_id for pet in hunter.pets.values())
    assert active_templates == ["barrens_boar"], "Hunter should have exactly one active pet at a time"
    assert ((hunter.hunter_pet_memory.get("frostsaber") or {}).get("hp") or 0) > 0, "Dismissed saber HP should be stored"
    return True


def scenario_hunter_companion_calls_have_no_cooldown() -> bool:
    match = make_match("hunter", "warrior", seed=123)
    hunter = match.state[match.players[0]]

    submit_turn(match, "call_saber", _DEF_PASS)
    assert not hunter.cooldowns.get("call_saber"), "Call Frostsaber should have no cooldown entry after use"

    submit_turn(match, "call_serpent", _DEF_PASS)
    assert not hunter.cooldowns.get("call_serpent"), "Call Emerald Serpent should have no cooldown entry after use"

    submit_turn(match, "call_boar", _DEF_PASS)
    assert not hunter.cooldowns.get("call_boar"), "Call Barrens Boar should have no cooldown entry after use"
    assert any("cast Call Emerald Serpent. calls for Emerald Serpent." in line for line in match.log), "Hunter combat log should use the Call Emerald Serpent name"
    return True


def scenario_hunter_aimed_shot_raptor_pet_special() -> bool:
    match = make_match("hunter", "warrior", seed=1)
    hunter = match.state[match.players[0]]
    enemy = match.state[match.players[1]]
    enemy.res.hp = enemy.res.hp_max = 999
    run_turns(match, [("call_saber", _DEF_PASS)])

    while not _has_effect(hunter, "raptor_strike_proc"):
        submit_turn(match, "aimed_shot", _DEF_PASS)
        assert match.turn < 10, "Aimed Shot should proc within a few deterministic turns"

    submit_turn(match, "raptor_strike", _DEF_PASS)
    assert not _has_effect(hunter, "raptor_strike_proc"), "Raptor Strike should consume its proc"
    assert f"{participant_ref(match.players[0])} has Raptor Strike!" in match.log, "Aimed Shot proc log should use the actor reference so snapshots can render Hunter(you)"
    assert hunter.pending_pet_command is None, "Pet command should be consumed after the pet phase"
    latest_turn = match.log[match.log.index("Turn 3") + 1:]
    assert any("Frostsaber bites the target" in line for line in latest_turn), "Raptor Strike should force the pet special attack, not the basic melee"
    assert not any("Frostsaber melees the target" in line for line in latest_turn), "Forced pet special should replace the normal melee attack that turn"
    return True


def scenario_hunter_boar_redirect() -> bool:
    match = make_match("hunter", "warrior", seed=124)
    hunter_sid, warrior_sid = match.players
    hunter = match.state[hunter_sid]
    warrior = match.state[warrior_sid]
    run_turns(match, [("call_boar", _DEF_PASS)])
    boar = _active_pet(hunter, "barrens_boar")
    assert boar is not None, "Boar should be active"

    effects.apply_effect_by_id(hunter, "blocking_defence", overrides={"duration": 1, "redirect_to_pet_id": boar.id})
    hunter_hp_before = hunter.res.hp
    boar_hp_before = boar.hp
    warrior.res.rage = warrior.res.rage_max
    submit_turn(match, _DEF_PASS, "mortal_strike")
    assert hunter.res.hp == hunter_hp_before, "Single-target attack should be redirected to the boar"
    assert boar.hp < boar_hp_before, "Boar should take redirected damage"

    warrior.res.rage = warrior.res.rage_max
    hunter_hp_before_aoe = hunter.res.hp
    submit_turn(match, _DEF_PASS, "dragon_roar")
    assert hunter.res.hp < hunter_hp_before_aoe, "AoE should not redirect to the boar"

    effects.apply_effect_by_id(hunter, "blocking_defence", overrides={"duration": 1, "redirect_to_pet_id": boar.id})
    effects.apply_effect_by_id(hunter, "wildfire_burn", overrides={"duration": 2, "tick_damage": 3, "source_sid": warrior_sid})
    hunter_hp_before_dot = hunter.res.hp
    submit_turn(match, _DEF_PASS, _DEF_PASS)
    assert hunter.res.hp < hunter_hp_before_dot, "DoT damage should not redirect to the boar"
    return True


def scenario_mindgames_redirect_heals_final_pet_entity() -> bool:
    match = make_match("warlock", "hunter", seed=9143)
    warlock_sid, hunter_sid = match.players
    warlock = match.state[warlock_sid]
    hunter = match.state[hunter_sid]
    submit_turn(match, _DEF_PASS, "call_boar")
    boar = _active_pet(hunter, "barrens_boar")
    assert boar is not None, "Setup: the Hunter should have a live Barrens Boar"
    boar.hp = max(1, boar.hp_max - 30)
    hunter.res.hp = hunter.res.hp_max - 20
    warlock.stats["acc"] = 999
    hunter.stats["eva"] = 0
    effects.apply_effect_by_id(
        hunter,
        "blocking_defence",
        overrides={"duration": 1, "redirect_to_pet_id": boar.id},
    )
    effects.apply_effect_by_id(
        warlock,
        "mindgames",
        overrides={"duration": 2, "source_sid": hunter_sid},
    )
    hunter_hp_before = hunter.res.hp
    boar_hp_before = boar.hp
    warlock_damage_before = match.combat_totals[warlock_sid]["damage"]
    hunter_healing_before = match.combat_totals[hunter_sid]["healing"]

    submit_turn(match, "drain_life", _DEF_PASS)

    turn_lines = _turn_lines(match, 2)
    boar_gained = boar.hp - boar_hp_before
    assert hunter.res.hp == hunter_hp_before, "Redirected damage should not heal or damage the original champion target"
    assert boar_gained > 0, "Mindgames should heal the final redirected pet recipient"
    assert match.combat_totals[warlock_sid]["damage"] == warlock_damage_before, "A converted redirected packet must credit zero attacker damage"
    assert match.combat_totals[hunter_sid]["healing"] - hunter_healing_before == boar_gained, "The Mindgames caster should receive the redirected pet's actual healing credit"
    assert any("Barrens Boar intercepts Drain Life" in line for line in turn_lines), "The existing redirect log should remain present"
    assert any(f"{participant_ref(hunter_sid)}'s Barrens Boar restores {boar_gained} HP." in line for line in turn_lines), "The conversion log should label the final pet entity, not store its name as a SID"
    return True


def scenario_hunter_boar_redirects_single_target_cc() -> bool:
    match = make_match("hunter", "rogue", seed=123)
    hunter_sid, _ = match.players
    hunter = match.state[hunter_sid]
    run_turns(match, [("call_boar", _DEF_PASS)])
    boar = _active_pet(hunter, "barrens_boar")
    assert boar is not None, "Boar should be active for CC redirect coverage"

    boar.rage = max(boar.rage, 5)
    hunter.pending_pet_command = "special"
    submit_turn(match, "disengage", "kidney_shot")
    redirect_turn = _turn_lines(match, 2)
    assert any("Barrens Boar braces to intercept attacks." in line for line in redirect_turn), "Forced pre-action special should log the brace"
    assert any("Barrens Boar intercepts Kidney Shot" in line for line in redirect_turn), "Redirected CC should emit the intercept log"
    assert not any("tries to use Disengage but" in line for line in redirect_turn), "Redirected same-turn CC must not deny the Hunter's action"
    assert any("cast Disengage." in line for line in redirect_turn), "Hunter's Disengage should resolve on the redirect turn"
    assert _has_effect(hunter, "disengage"), "Hunter should gain the Disengage effect when the CC is redirected"
    assert not _has_effect(hunter, "stunned"), "Single-target CC should be redirected off the Hunter"
    assert _has_effect(boar, "stunned"), "Single-target CC should land on the boar"

    effects.remove_effect(boar, "stunned")
    effects.apply_effect_by_id(hunter, "blocking_defence", overrides={"duration": 1, "redirect_to_pet_id": boar.id})
    submit_turn(match, _DEF_PASS, "fan_of_knives")
    assert not _has_effect(boar, "stunned"), "AoE CC should not redirect to the boar"

    flare_match = make_match("hunter", "rogue", seed=123)
    flare_hunter_sid, flare_rogue_sid = flare_match.players
    flare_hunter = flare_match.state[flare_hunter_sid]
    flare_rogue = flare_match.state[flare_rogue_sid]
    run_turns(flare_match, [("call_boar", _DEF_PASS)])
    flare_boar = _active_pet(flare_hunter, "barrens_boar")
    assert flare_boar is not None, "Boar should be active for the Flare ordering coverage"
    flare_boar.rage = max(flare_boar.rage, 5)
    flare_hunter.pending_pet_command = "special"
    if not _has_effect(flare_rogue, "stealth"):
        effects.apply_effect_by_id(flare_rogue, "stealth", overrides={"duration": 3})
    submit_turn(flare_match, "flare", "cheap_shot")
    flare_turn = _turn_lines(flare_match, 2)
    assert any("Flare reveals the target." in line for line in flare_turn), "Flare submitted first must still reveal the stealthed Rogue"
    assert any("stealth broken by Flare." in line for line in flare_turn), "Flare must not be silently consumed by reordered CC execution"
    assert any("Barrens Boar intercepts Cheap Shot" in line for line in flare_turn), "Cheap Shot should still redirect to the braced boar"
    # Cheap Shot's duration-1 stun expires in the same turn's cleanup, so the
    # landed stun is asserted from the turn log rather than lingering state.
    assert any("Target stunned." in line for line in flare_turn), "Redirected Cheap Shot should stun the boar"
    assert not any("tries to use Flare but" in line for line in flare_turn), "Hunter's Flare must not be denied by the redirected stun"
    assert not _has_effect(flare_hunter, "stunned"), "Hunter should stay unstunned while the boar intercepts Cheap Shot"
    return True


def scenario_hunter_boar_redirect_same_turn_brace() -> bool:
    match = make_match("warlock", "hunter", seed=3)
    hunter = match.state[match.players[1]]
    hunter_hp_before = hunter.res.hp
    submit_turn(match, "drain_life", "call_boar")

    boar = _active_pet(hunter, "barrens_boar")
    assert boar is not None, "Boar should be active"
    latest_turn = _turn_lines(match, 1)
    assert not any("Barrens Boar braces to intercept attacks." in line for line in latest_turn), "Boar should not brace on summon turn without enough rage"
    assert not any("Barrens Boar intercepts Drain Life" in line for line in latest_turn), "Intercept should not happen when summon-turn rage is insufficient"
    assert hunter.res.hp < hunter_hp_before, "Without enough rage, same-turn Drain Life should still hit the Hunter"
    assert boar.rage >= 0, "Boar should keep explicit rage tracking even when same-turn brace fails"
    return True


def scenario_hunter_boar_forced_pre_action_redirect_is_consistent() -> bool:
    match = make_match("warlock", "hunter", seed=123)
    hunter_sid = match.players[1]
    hunter = match.state[hunter_sid]

    submit_turn(match, _DEF_PASS, "call_boar")
    boar = _active_pet(hunter, "barrens_boar")
    assert boar is not None, "Barrens Boar should be active"

    hunter.pending_pet_command = "special"
    hunter_hp_before = hunter.res.hp
    boar_hp_before = boar.hp
    submit_turn(match, "drain_life", _DEF_PASS)

    latest_turn = _turn_lines(match, 2)
    assert any("Barrens Boar braces to intercept attacks." in line for line in latest_turn), "Forced pre-action special should still log the brace"
    assert any("Barrens Boar intercepts Drain Life" in line for line in latest_turn), "Forced pre-action special should redirect same-turn single-target spells"
    assert hunter.res.hp == hunter_hp_before, "Forced pre-action brace should keep single-target damage off the Hunter"
    assert boar.hp < boar_hp_before, "Redirected damage should be applied to the boar"
    return True


def scenario_hunter_boar_no_late_brace_without_redirect() -> bool:
    match = make_match("warlock", "hunter", seed=1)
    hunter_sid = match.players[1]
    hunter = match.state[hunter_sid]

    submit_turn(match, _DEF_PASS, "call_boar")

    for turn in range(2, 10):
        hp_before = hunter.res.hp
        boar = _active_pet(hunter, "barrens_boar")
        assert boar is not None and boar.hp > 0, "Barrens Boar should remain alive for the redirect consistency window"
        submit_turn(match, "drain_life", _DEF_PASS)
        latest_turn = _turn_lines(match, turn)
        brace_logged = any("Barrens Boar braces to intercept attacks." in line for line in latest_turn)
        intercept_logged = any("Barrens Boar intercepts Drain Life" in line for line in latest_turn)
        damage_attempt_logged = any("cast Drain Life." in line and "Deals" in line for line in latest_turn)
        if brace_logged:
            if damage_attempt_logged:
                assert intercept_logged, "Brace log should only appear on turns where redirect actually occurs for a same-turn single-target damage event"
                assert hunter.res.hp == hp_before, "Hunter should not take single-target damage on brace turns"
    return True


def scenario_hunter_raptor_strike_forces_boar_redirect() -> bool:
    match = make_match("hunter", "warlock", seed=1)
    hunter_sid, warlock_sid = match.players
    hunter = match.state[hunter_sid]
    warlock = match.state[warlock_sid]
    warlock.res.hp = warlock.res.hp_max = 999

    submit_turn(match, "call_boar", _DEF_PASS)
    boar = _active_pet(hunter, "barrens_boar")
    assert boar is not None, "Barrens Boar should be active for forced-special coverage"

    while not _has_effect(hunter, "raptor_strike_proc"):
        submit_turn(match, "aimed_shot", _DEF_PASS)
        assert match.turn < 10, "Aimed Shot should proc Raptor Strike within a few deterministic turns"

    boar.rage = max(5, int(getattr(boar, "rage", 0) or 0))
    hunter_hp_before = hunter.res.hp
    boar_hp_before = boar.hp
    submit_turn(match, "raptor_strike", "drain_life")

    latest_turn = _turn_lines(match, match.turn)
    assert any("Barrens Boar braces to intercept attacks." in line for line in latest_turn), "Raptor Strike should force Barrens Boar's pre-action special"
    assert any("Barrens Boar intercepts Drain Life" in line for line in latest_turn), "Forced Barrens Boar special should redirect same-turn single-target spells"
    assert hunter.res.hp == hunter_hp_before, "Forced Barrens Boar special should keep same-turn single-target damage off the Hunter"
    assert boar.hp < boar_hp_before, "Forced redirect should damage the boar instead"
    assert not _has_effect(hunter, "raptor_strike_proc"), "Raptor Strike should consume its proc after use"
    return True


def scenario_guarding_boar_mitigates_a_hit_once() -> bool:
    def boar_damage(enemy_class: str, action: str, *, weapon: str | None = None, enemy_pet: str | None = None, hunter_armor: int = 0, boar_armor: int = 10) -> int:
        match = make_match(enemy_class, "hunter", p1_items={"weapon": weapon} if weapon else None, seed=123)
        enemy, hunter = _player_states(match)
        enemy.stats["acc"] = 1000
        hunter.stats.update({"def": hunter_armor, "magic_resist": hunter_armor})
        for effect in enemy.effects:
            if effect.get("type") == "item_passive":
                effect["passive"] = {**effect["passive"], "chance": 1.0}
        if enemy_pet:
            _add_pet(enemy, "attacker", enemy_pet)
            enemy.pets["attacker"].stats["acc"] = 1000
        boar = _guard_with_boar(hunter)
        boar.stats.update({"def": boar_armor, "magic_resist": 0})
        submit_turn(match, action, _DEF_PASS)
        assert hunter.res.hp == hunter.res.hp_max, f"{action}: the boar should take the whole hit"
        return boar.hp_max - boar.hp

    # The Hunter's own armor never helps the boar, whatever the hit is made of.
    for source in (
        {"enemy_class": "warrior", "action": "basic_attack"},
        {"enemy_class": "mage", "action": "fireball"},
        {"enemy_class": "warrior", "action": "basic_attack", "weapon": "twin_blades_azzinoth"},
        {"enemy_class": "warrior", "action": "basic_attack", "weapon": "void_blades"},
        {"enemy_class": "warrior", "action": "basic_attack", "weapon": "thunderfury"},
        {"enemy_class": "mage", "action": "fireball", "weapon": "dragonwrath"},
        {"enemy_class": "warlock", "action": _DEF_PASS, "enemy_pet": "imp"},
        {"enemy_class": "priest", "action": _DEF_PASS, "enemy_pet": "shadowfiend"},
        {"enemy_class": "hunter", "action": _DEF_PASS, "enemy_pet": "barrens_boar"},
    ):
        taken = boar_damage(**source)
        assert taken > 0 and boar_damage(**source, hunter_armor=400) == taken, f"{source}: Hunter armor should not protect the boar"
        assert boar_damage(**source, boar_armor=120) < taken, f"{source}: the boar's own armor should still count"

    # One mitigation step means the plain formula, and the log shows that number.
    with patch.dict(ABILITIES["basic_attack"], {"flat_damage": 40, "dice": None}):
        assert boar_damage("warrior", "basic_attack", hunter_armor=60) == _expected_mitigated(40, 10)
    return True


def scenario_guarding_boar_takes_on_hit_effects() -> bool:
    def hit(enemy_class: str, action: str, *, weapon: str | None = None, boar_hp: int = 500):
        match = make_match(enemy_class, "hunter", p1_items={"weapon": weapon} if weapon else None, seed=123)
        enemy, hunter = _player_states(match)
        enemy.stats["acc"] = 1000
        boar = _guard_with_boar(hunter, hp=boar_hp)
        submit_turn(match, action, _DEF_PASS)
        return match, hunter, boar

    for enemy_class, action, weapon, effect_id in (
        ("shaman", "frost_shock", None, "frost_shock_freeze"),
        ("shaman", "earth_shock", None, "earth_shock"),
        ("warrior", "basic_attack", "wand_of_fire", "burn"),
        ("hunter", "wildfire_bomb", None, "wildfire_burn"),
    ):
        match, hunter, boar = hit(enemy_class, action, weapon=weapon)
        assert _has_effect(boar, effect_id), f"{action}: {effect_id} should land on the boar that took the hit"
        assert not _has_effect(hunter, effect_id), f"{action}: {effect_id} should not reach the guarded Hunter"
        hunter_hp, boar_hp = hunter.res.hp, boar.hp
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        assert hunter.res.hp == hunter_hp, f"{action}: nothing should tick on the Hunter"
        burns = effect_id in ("burn", "wildfire_burn")
        assert (boar.hp < boar_hp) is burns, f"{action}: only burns should tick on the boar"
        # Mindgames on the attacker turns the burn into healing, as it does on a champion.
        match, hunter, boar = hit(enemy_class, action, weapon=weapon)
        effects.apply_effect_by_id(match.state[match.players[0]], "mindgames", overrides={"duration": 1})
        boar_hp = boar.hp
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        assert (boar.hp > boar_hp) is burns, f"{action}: the burn should heal the boar under Mindgames"

    # A killing blow ends there. Its burn does not jump to the Hunter.
    match, hunter, boar = hit("hunter", "wildfire_bomb", boar_hp=1)
    assert "guard" not in hunter.pets and not _has_effect(hunter, "wildfire_burn")
    assert not any("Wildfire Burn" in line for line in match.log)

    # Immunity belongs to whoever takes the hit.
    for immune, damaged in (("hunter", True), ("boar", False)):
        match = make_match("warrior", "hunter", seed=123)
        enemy, hunter = _player_states(match)
        enemy.stats["acc"] = 1000
        boar = _guard_with_boar(hunter)
        entity = hunter if immune == "hunter" else boar
        entity.effects.append({"id": "test_ward", "name": "Test Ward", "duration": 5, "flags": {"immune_physical": True}})
        submit_turn(match, "basic_attack", _DEF_PASS)
        assert (boar.hp < boar.hp_max) is damaged and hunter.res.hp == hunter.res.hp_max, f"{immune} immune"
        assert any("Immune due to Test Ward!" in line for line in match.log) is not damaged, f"{immune} immune"
    return True


def scenario_guard_lost_before_the_hit_lands() -> bool:
    # The attack is aimed at a guarded Hunter, but a Mindgames-twisted Kill
    # Command kills the boar first. The Hunter takes the hit with their own
    # armor, and every strike keeps its own number, at least 1.
    match = make_match("warrior", "hunter", seed=3)
    warrior, hunter = _player_states(match)
    warrior.stats.update({"acc": 1000, "crit": 0})
    hunter.stats["def"] = 200
    _guard_with_boar(hunter, hp=1).stats["def"] = 0
    effects.apply_effect_by_id(hunter, "mindgames", overrides={"duration": 2, "source_sid": warrior.sid})
    strikes = {"hits": 4, "scaling": {"atk": 0}, "dice": {"type": "d20", "power_on": "roll"}}
    with patch.dict(ABILITIES["basic_attack"], strikes):
        submit_turn(match, "basic_attack", "kill_command")
    line = damage_text(next(line for line in match.log if "cast Basic Attack." in line))[0]
    rolls = [int(value) for value in re.findall(r"Roll d20 = (\d+)", line)]
    shown = [int(value) for value in re.findall(r"Deals (\d+) Physical damage", line)]
    assert len(rolls) == 4 and shown == [_expected_mitigated(roll, 200) for roll in rolls], line
    assert any(roll * 40 < 240 for roll in rolls[:-1]) and max(shown) > 1, "The rolls should cover a strike that armor alone would stop"
    assert hunter.res.hp_max - hunter.res.hp == sum(shown), "The Hunter should lose exactly what the log shows"
    return True


def scenario_own_pet_actions_go_before_the_enemy_attack() -> bool:
    # The Hunter's own cast can end the boar's guard, and calling back a boar
    # with Rage left starts one. Both count for this turn's attack, whoever is
    # player 1.
    attacks = (
        ("shaman", "frost_shock", None, "frost_shock_freeze"),
        ("shaman", "earth_shock", None, "earth_shock"),
        ("warlock", "agony", None, "agony"),
        ("priest", "vampiric_touch", None, "vampiric_touch"),
        ("warrior", "basic_attack", "wand_of_fire", "burn"),
    )
    for enemy_class, attack, weapon, effect_id in attacks:
        for action, guarded in (("call_serpent", False), ("kill_command", False), ("call_boar", True)):
            for order in (1, -1):
                items = [{"weapon": weapon} if weapon else None, None][::order]
                match = make_match(*(enemy_class, "hunter")[::order], *items, seed=123)
                enemy, hunter = _player_states(match)[::order]
                enemy.stats["acc"] = 1000
                with patch.dict(PETS["barrens_boar"], {"special_chance": 1.0}):
                    submit_turn(match, *(_DEF_PASS, "call_boar")[::order])
                    boar = _active_pet(hunter, "barrens_boar")
                    boar.rage = boar.rage_max
                    if action == "kill_command":  # Mindgames twists its healing, which kills the boar.
                        boar.hp = 1
                        effects.apply_effect_by_id(hunter, "mindgames", overrides={"duration": 1, "source_sid": enemy.sid})
                    elif action == "call_boar":  # It has to leave before it can come back.
                        submit_turn(match, *(_DEF_PASS, "call_serpent")[::order])
                    submit_turn(match, *(attack, action)[::order])
                where = f"{attack} into {action}, Hunter is player {2 if order == 1 else 1}"
                boar = _active_pet(hunter, "barrens_boar")
                assert (boar is not None) is guarded, where
                assert _has_effect(boar or hunter, effect_id), f"{where}: {effect_id} should land on whoever takes the hit"
                if guarded:
                    assert hunter.res.hp == hunter.res.hp_max and not _has_effect(hunter, effect_id), f"{where}: the boar should take the whole hit"
                elif attack != "agony":  # Its first tick comes a turn later.
                    assert hunter.res.hp < hunter.res.hp_max, f"{where}: the Hunter should take the damage"

    # A pet called this turn is already there for the enemy's area attack.
    for order in (1, -1):
        match = make_match(*("shaman", "hunter")[::order], seed=123)
        shaman, hunter = _player_states(match)[::order]
        effects.add_absorb(shaman, 12, source_name="Astral Shield", effect_id="astral_shield")
        submit_turn(match, *("astral_explosion", "call_serpent")[::order])
        serpent = _active_pet(hunter, "emerald_serpent")
        assert serpent.hp < serpent.hp_max, f"Astral Explosion should hit the new pet, order={order}"
    return True


def scenario_pets_obey_miss_debuffs() -> bool:
    for owner_class, template_id in (("hunter", "barrens_boar"), ("priest", "shadowfiend"), ("warlock", "imp")):
        for debuff, name in (("earth_shock", "Earth Shock"), ("typhoon_disoriented", "Typhoon"), ("thunderstorm", "Thunderstorm")):
            match = make_match(owner_class, "warrior", seed=123)
            owner, warrior = _player_states(match)
            _add_pet(owner, "pet", template_id)
            pet = owner.pets["pet"]
            pet.stats["acc"] = 1000
            effects.apply_effect_by_id(pet, debuff, overrides={"duration": 2, "source_sid": warrior.sid})
            for turn, misses in ((1, True), (2, True), (3, False)):
                hp_before = warrior.res.hp
                submit_turn(match, _DEF_PASS, _DEF_PASS)
                attack = next(line for line in _turn_lines(match, turn) if f"{pet.name} " in line)
                assert attack.endswith(f"Miss because of {name}!") is misses, f"{template_id}/{debuff} turn {turn}: {attack}"
                assert (warrior.res.hp == hp_before) is misses, f"{template_id}/{debuff} turn {turn}: {attack}"
    return True


def scenario_hunter_pet_permanent_death() -> bool:
    match = make_match("hunter", "warrior", seed=123)
    hunter = match.state[match.players[0]]
    warrior = match.state[match.players[1]]
    submit_turn(match, "call_serpent", _DEF_PASS)
    serpent = _active_pet(hunter, "emerald_serpent")
    assert serpent is not None, "Emerald Serpent should summon before testing permanent death lockout"

    warrior.res.rage = 10
    submit_turn(match, _DEF_PASS, "dragon_roar")
    latest_turn = _turn_lines(match, match.turn)
    assert any("Dragon Roar hits" in line and "Emerald Serpent" in line for line in latest_turn), "AoE should hit the active hunter pet"
    assert any(line == f"{participant_ref(hunter.sid)}'s Emerald Serpent dies." for line in latest_turn), "Lethal AoE damage should kill the pet immediately"
    assert hunter.dead_hunter_pets.get("emerald_serpent"), "Dead hunter pet should be marked permanently dead"
    serpent_memory = hunter.hunter_pet_memory.get("emerald_serpent") or {}
    assert serpent_memory.get("hp") == 0, "Permanent pet death should zero remembered HP"
    assert serpent_memory.get("mp") == 0 and serpent_memory.get("energy") == 0 and serpent_memory.get("rage") == 0, "Permanent pet death should zero remembered resources"
    assert not any(pet.template_id == "emerald_serpent" for pet in hunter.pets.values()), "Dead Emerald Serpent should be removed from active pets"

    hunter.cooldowns.clear()
    pet_count_before = len(hunter.pets)
    submit_turn(match, "call_serpent", _DEF_PASS)
    assert _active_pet(hunter, "emerald_serpent") is None, "Permanently dead hunter pet should not be summoned again"
    assert len(hunter.pets) == pet_count_before, "Re-summon attempt should not create a replacement Emerald Serpent"
    latest_turn = _turn_lines(match, match.turn)
    assert any("Emerald Serpent has fallen and cannot be summoned again this match." in line for line in latest_turn), "Failure message should be logged"
    return True


def scenario_hunter_pet_permanent_death_resummon_blocked() -> bool:
    match = make_match("hunter", "warrior", seed=123)
    hunter = match.state[match.players[0]]
    submit_turn(match, "call_saber", _DEF_PASS)
    saber = _active_pet(hunter, "frostsaber")
    assert saber is not None
    saber.hp = 0
    resolver.cleanup_pets(match)
    assert hunter.dead_hunter_pets.get("frostsaber"), "Dead hunter pet should be marked permanently dead"
    saber_memory = hunter.hunter_pet_memory.get("frostsaber") or {}
    assert saber_memory.get("hp") == 0, "Permanent pet death should zero remembered HP"
    assert saber_memory.get("mp") == 0 and saber_memory.get("energy") == 0 and saber_memory.get("rage") == 0, "Permanent pet death should zero remembered resources"
    assert not any(pet.template_id == "frostsaber" for pet in hunter.pets.values()), "Dead Frostsaber should be removed from active pets"

    hunter.cooldowns.clear()
    pet_count_before = len(hunter.pets)
    submit_turn(match, "call_saber", _DEF_PASS)
    assert _active_pet(hunter, "frostsaber") is None, "Permanently dead hunter pet should not be summoned again"
    assert len(hunter.pets) == pet_count_before, "Re-summon attempt should not create a replacement Frostsaber"
    latest_turn = _turn_lines(match, match.turn)
    assert any("Frostsaber has fallen and cannot be summoned again this match." in line for line in latest_turn), "Failure message should be logged"
    return True


def scenario_hunter_dead_pet_type_does_not_block_other_pet_types() -> bool:
    match = make_match("hunter", "warrior", seed=123)
    hunter = match.state[match.players[0]]
    submit_turn(match, "call_saber", _DEF_PASS)
    saber = _active_pet(hunter, "frostsaber")
    assert saber is not None, "Frostsaber should summon before testing permanent death lockout"

    saber.hp = 0
    resolver.cleanup_pets(match)
    assert hunter.dead_hunter_pets.get("frostsaber"), "Frostsaber should be marked permanently dead"

    hunter.cooldowns.clear()
    submit_turn(match, "call_saber", _DEF_PASS)
    assert _active_pet(hunter, "frostsaber") is None, "Dead pet type should stay blocked"

    hunter.cooldowns.clear()
    submit_turn(match, "call_serpent", _DEF_PASS)
    serpent = _active_pet(hunter, "emerald_serpent")
    assert serpent is not None, "Other living pet types should still summon normally"
    assert not hunter.dead_hunter_pets.get("emerald_serpent"), "Living pet types should not be marked dead when another pet dies"
    return True


def scenario_hunter_dismissed_pet_clears_runtime_effects() -> bool:
    match = make_match("hunter", "warrior", seed=123)
    hunter = match.state[match.players[0]]
    submit_turn(match, "call_saber", _DEF_PASS)
    saber = _active_pet(hunter, "frostsaber")
    assert saber is not None
    effects.apply_effect_by_id(saber, "wildfire_burn", overrides={"duration": 2, "tick_damage": 4, "source_sid": match.players[1]})
    effects.apply_effect_by_id(saber, "stealth", overrides={"duration": 2})
    remembered_hp = saber.hp

    submit_turn(match, "call_serpent", _DEF_PASS)
    assert (hunter.hunter_pet_memory.get("frostsaber") or {}).get("hp") == remembered_hp, "Dismiss should store current HP before removing the pet"
    dismissed_turn = match.turn
    run_turns(match, [(_DEF_PASS, _DEF_PASS), (_DEF_PASS, _DEF_PASS)])
    assert (hunter.hunter_pet_memory.get("frostsaber") or {}).get("hp") == remembered_hp, "Dismissed pet should not keep taking DoT ticks"
    idle_turn_logs = _turn_lines(match, dismissed_turn + 1) + _turn_lines(match, dismissed_turn + 2)
    assert not any("Frostsaber" in line for line in idle_turn_logs), "Dismissed pet should not keep acting or logging runtime effects while inactive"

    assert not hunter.cooldowns.get("call_saber"), "Companion calls should remain off cooldown after swaps"
    submit_turn(match, "call_saber", _DEF_PASS)
    saber_returned = _active_pet(hunter, "frostsaber")
    assert saber_returned is not None and saber_returned.hp == remembered_hp, "Re-summoned pet should return at remembered HP"
    assert not saber_returned.effects, "Dismissed pet should return without old runtime effects"
    return True


def scenario_hunter_multi_pet_memory_swap_cycle() -> bool:
    match = make_match("hunter", "warrior", seed=123)
    hunter = match.state[match.players[0]]

    submit_turn(match, "call_saber", _DEF_PASS)
    saber = _active_pet(hunter, "frostsaber")
    assert saber is not None, "Frostsaber should summon"
    saber.hp = 12

    hunter.cooldowns.clear()
    submit_turn(match, "call_serpent", _DEF_PASS)
    serpent = _active_pet(hunter, "emerald_serpent")
    assert serpent is not None, "Emerald Serpent should summon"
    assert (hunter.hunter_pet_memory.get("frostsaber") or {}).get("hp") == 12, "Frostsaber HP should be remembered on dismissal"
    serpent.hp = 9

    hunter.cooldowns.clear()
    submit_turn(match, "call_boar", _DEF_PASS)
    boar = _active_pet(hunter, "barrens_boar")
    assert boar is not None, "Barrens Boar should summon"
    assert (hunter.hunter_pet_memory.get("emerald_serpent") or {}).get("hp") == 9, "Serpent HP should be remembered on dismissal"
    boar.hp = 7

    hunter.cooldowns.clear()
    submit_turn(match, "call_saber", _DEF_PASS)
    saber_returned = _active_pet(hunter, "frostsaber")
    assert saber_returned is not None and saber_returned.hp == 12, "Frostsaber should return at its remembered HP after multiple swaps"
    assert (hunter.hunter_pet_memory.get("barrens_boar") or {}).get("hp") == 7, "Boar HP should be remembered when it is dismissed"
    assert sorted(pet.template_id for pet in hunter.pets.values()) == ["frostsaber"], "Only one Hunter pet should remain active after repeated swaps"

    hunter.cooldowns.clear()
    submit_turn(match, "call_serpent", _DEF_PASS)
    serpent_returned = _active_pet(hunter, "emerald_serpent")
    assert serpent_returned is not None and serpent_returned.hp >= 9, "Emerald Serpent should return with at least its remembered HP after multiple swaps before any same-turn self-healing"

    hunter.cooldowns.clear()
    submit_turn(match, "call_boar", _DEF_PASS)
    boar_returned = _active_pet(hunter, "barrens_boar")
    assert boar_returned is not None and boar_returned.hp == 7, "Barrens Boar should return at its remembered HP after multiple swaps"
    return True


def scenario_hunter_pet_resource_memory_and_clamp() -> bool:
    original_serpent_chance = PETS["emerald_serpent"].get("special_chance")
    original_saber_chance = PETS["frostsaber"].get("special_chance")
    original_boar_chance = PETS["barrens_boar"].get("special_chance")
    PETS["emerald_serpent"]["special_chance"] = 0
    PETS["frostsaber"]["special_chance"] = 0
    PETS["barrens_boar"]["special_chance"] = 0
    try:
        match = make_match("hunter", "warrior", seed=8129)
        hunter = match.state[match.players[0]]

        submit_turn(match, "call_serpent", _DEF_PASS)
        serpent = _active_pet(hunter, "emerald_serpent")
        assert serpent is not None, "Emerald Serpent should summon"
        serpent.hp = 9
        serpent.mp = 7

        submit_turn(match, "call_saber", _DEF_PASS)
        serpent_memory = hunter.hunter_pet_memory.get("emerald_serpent") or {}
        assert serpent_memory.get("hp") == 9, "Emerald Serpent HP should be remembered on swap"
        assert serpent_memory.get("mp") == 7, "Emerald Serpent mana should be remembered on swap"
        saber = _active_pet(hunter, "frostsaber")
        assert saber is not None, "Frostsaber should summon after swapping from serpent"
        saber.hp = 12
        saber.energy = 11

        submit_turn(match, "call_boar", _DEF_PASS)
        saber_memory = hunter.hunter_pet_memory.get("frostsaber") or {}
        assert saber_memory.get("hp") == 12, "Frostsaber HP should be remembered on swap"
        assert saber_memory.get("energy") == 11, "Frostsaber energy should be remembered on swap"
        boar = _active_pet(hunter, "barrens_boar")
        assert boar is not None, "Barrens Boar should summon after swapping from saber"
        boar.hp = 6
        boar.rage = 4

        submit_turn(match, "call_serpent", _DEF_PASS)
        boar_memory = hunter.hunter_pet_memory.get("barrens_boar") or {}
        assert boar_memory.get("hp") == 6, "Barrens Boar HP should be remembered on swap"
        assert boar_memory.get("rage") == 4, "Barrens Boar rage should be remembered on swap"
        serpent_returned = _active_pet(hunter, "emerald_serpent")
        assert serpent_returned is not None, "Emerald Serpent should be resummoned"
        assert serpent_returned.hp == 9, "Emerald Serpent should restore remembered HP"
        assert serpent_returned.mp >= 7, "Emerald Serpent should restore remembered mana before normal turn-end regen"

        submit_turn(match, "call_boar", _DEF_PASS)
        hunter.hunter_pet_memory["emerald_serpent"] = {"hp": 99, "mp": 999, "energy": 9, "rage": 9}
        submit_turn(match, "call_serpent", _DEF_PASS)
        clamped_serpent = _active_pet(hunter, "emerald_serpent")
        assert clamped_serpent is not None, "Emerald Serpent should summon for clamp coverage"
        assert clamped_serpent.hp == clamped_serpent.hp_max, "Remembered HP should clamp to current max HP"
        assert clamped_serpent.mp == clamped_serpent.mp_max, "Remembered mana should clamp to current max mana"
        assert clamped_serpent.energy == 0 and clamped_serpent.rage == 0, "Unsupported serpent resources should remain at max-valid values"
        return True
    finally:
        PETS["emerald_serpent"]["special_chance"] = original_serpent_chance
        PETS["frostsaber"]["special_chance"] = original_saber_chance
        PETS["barrens_boar"]["special_chance"] = original_boar_chance


def scenario_non_persistent_pet_memory_unchanged() -> bool:
    match = make_match("warlock", "warrior", seed=8130)
    warlock = match.state[match.players[0]]
    submit_turn(match, "summon_imp", _DEF_PASS)
    imp = _active_pet(warlock, "imp")
    assert imp is not None, "Imp should summon for non-persistent baseline coverage"
    imp.hp = 0
    resolver.cleanup_pets(match)
    assert not warlock.hunter_pet_memory, "Non-persistent pets should not populate hunter companion memory"
    assert not warlock.dead_hunter_pets, "Non-persistent pet defeat should not set permanent-death hunter companion flags"
    return True


def scenario_hunter_redirect_removed_on_pet_dismiss() -> bool:
    match = make_match("hunter", "warrior", seed=123)
    hunter_sid, warrior_sid = match.players
    hunter = match.state[hunter_sid]
    warrior = match.state[warrior_sid]

    submit_turn(match, "call_boar", _DEF_PASS)
    boar = _active_pet(hunter, "barrens_boar")
    assert boar is not None, "Boar should summon before redirect coverage"
    assert any("calls for Barrens Boar." in line for line in _turn_lines(match, 1)), "Hunter summon log should say calls for Barrens Boar"

    effects.apply_effect_by_id(hunter, "blocking_defence", overrides={"duration": 1, "redirect_to_pet_id": boar.id})
    hunter.cooldowns.clear()
    submit_turn(match, "call_serpent", _DEF_PASS)
    assert _active_pet(hunter, "barrens_boar") is None, "Boar should be dismissed when another companion is summoned"

    warrior.res.rage = warrior.res.rage_max
    hunter_hp_before = hunter.res.hp
    submit_turn(match, _DEF_PASS, "mortal_strike")
    latest_turn = _turn_lines(match, match.turn)
    assert hunter.res.hp < hunter_hp_before, "Dismissed boar should no longer intercept single-target attacks"
    assert not any("Barrens Boar intercepts Mortal Strike" in line for line in latest_turn), "Dismissed boar should not produce redirect logs"
    return True


def scenario_hunter_serpent_special_respects_stealth() -> bool:
    match = make_match("hunter", "rogue", seed=123)
    hunter = match.state[match.players[0]]
    rogue = match.state[match.players[1]]

    submit_turn(match, "call_serpent", _DEF_PASS)
    hunter.pending_pet_command = "special"
    submit_turn(match, _DEF_PASS, "vanish")

    assert _has_effect(rogue, "stealth"), "Rogue should still be stealthed after Vanish"
    latest_turn = match.log[match.log.index("Turn 2") + 1:]
    assert any("Emerald Serpent breathes lightning. Target is stealthed — Miss!" in line for line in latest_turn), "Lightning Breath should miss stealthed targets"
    assert not any("Emerald Serpent breathes lightning for" in line for line in latest_turn), "Lightning Breath should not deal damage into stealth"
    assert not any("stealth broken by Lightning Breath" in line for line in latest_turn), "Hunter pet specials must not break stealth when they miss"
    return True


def scenario_pet_action_text_persists_on_miss() -> bool:
    hunter_match = make_match("hunter", "rogue", seed=123)
    hunter = hunter_match.state[hunter_match.players[0]]
    submit_turn(hunter_match, "call_serpent", _DEF_PASS)
    hunter.pending_pet_command = "special"
    submit_turn(hunter_match, _DEF_PASS, "vanish")
    latest_hunter_turn = hunter_match.log[hunter_match.log.index("Turn 2") + 1:]
    assert any("Emerald Serpent breathes lightning. Target is stealthed — Miss!" in line for line in latest_hunter_turn), "Serpent special should keep its action text on miss"

    warlock_hit_match = make_match("warlock", "warrior", seed=123)
    submit_turn(warlock_hit_match, "summon_imp", _DEF_PASS)
    assert any("Imp casts Firebolt for" in line for line in warlock_hit_match.log), "Imp hit logs should use Firebolt action text"

    warlock_miss_match = make_match("warlock", "rogue", seed=123)
    submit_turn(warlock_miss_match, "summon_imp", _DEF_PASS)
    submit_turn(warlock_miss_match, _DEF_PASS, "vanish")
    latest_warlock_turn = warlock_miss_match.log[warlock_miss_match.log.index("Turn 2") + 1:]
    assert any("Imp casts Firebolt. Target is stealthed — Miss!" in line for line in latest_warlock_turn), "Imp miss logs should keep Firebolt action text"

    priest_hit_match = make_match("priest", "warrior", seed=123)
    submit_turn(priest_hit_match, "shadowfiend", _DEF_PASS)
    assert any("Shadowfiend melees the target for" in line for line in priest_hit_match.log), "Shadowfiend hit logs should use its melee action text"

    priest_miss_match = make_match("priest", "rogue", seed=123)
    priest_miss_rogue = priest_miss_match.state[priest_miss_match.players[1]]
    submit_turn(priest_miss_match, "shadowfiend", _DEF_PASS)
    effects.remove_effect(priest_miss_rogue, "stealth")
    effects.apply_effect_by_id(priest_miss_rogue, "evasion")
    submit_turn(priest_miss_match, _DEF_PASS, _DEF_PASS)
    latest_priest_turn = priest_miss_match.log[priest_miss_match.log.index("Turn 2") + 1:]
    assert any("Shadowfiend melees the target. Target evades the attack — Miss!" in line for line in latest_priest_turn), "Shadowfiend evade logs should keep its melee action text"
    return True


def scenario_mindgames_does_not_flip_autonomous_pet_damage() -> bool:
    match = make_match("warlock", "priest", seed=9144)
    warlock_sid, priest_sid = match.players
    warlock = match.state[warlock_sid]
    priest = match.state[priest_sid]
    submit_turn(match, "summon_imp", _DEF_PASS)
    imp = _active_pet(warlock, "imp")
    assert imp is not None, "Setup: Summon Imp should create an autonomous attacker"
    imp.stats.update({"int": 50, "acc": 999})
    priest.stats.update({"eva": 0, "def": 0, "magic_resist": 0})
    effects.apply_effect_by_id(
        warlock,
        "mindgames",
        overrides={"duration": 2, "source_sid": priest_sid},
    )
    priest_hp_before = priest.res.hp
    warlock_damage_before = match.combat_totals[warlock_sid]["damage"]
    priest_healing_before = match.combat_totals[priest_sid]["healing"]
    priest_overhealing_before = match.combat_totals[priest_sid]["overhealing"]

    submit_turn(match, _DEF_PASS, _DEF_PASS)

    turn_lines = _turn_lines(match, 2)
    pet_damage = priest_hp_before - priest.res.hp
    assert pet_damage > 0, "The autonomous Imp should deal normal HP damage while its owner is debuffed"
    assert match.combat_totals[warlock_sid]["damage"] - warlock_damage_before == pet_damage, "Autonomous pet damage should retain normal owner attribution"
    assert match.combat_totals[priest_sid]["healing"] == priest_healing_before, "Autonomous pet damage must not grant Mindgames healing to the caster"
    assert match.combat_totals[priest_sid]["overhealing"] == priest_overhealing_before, "Autonomous pet damage must not grant Mindgames overhealing"
    assert any("Imp casts Firebolt for" in line for line in turn_lines), "The pet should keep its ordinary damage log"
    assert not any("Mindgames flips" in line for line in turn_lines), "apply_damage must not infer Mindgames from the owner object passed as pet source"
    return True


def scenario_imp_firebolt_immunity_logs_under_cloak() -> bool:
    match = make_match("warlock", "rogue", seed=123)
    rogue = match.state[match.players[1]]
    effects.remove_effect(rogue, "stealth")
    submit_turn(match, "summon_imp", "cloak")
    latest_turn = _turn_lines(match, 1)
    assert any("Imp casts Firebolt. Immune due to Cloak of Shadows!" in line for line in latest_turn)
    assert not any("Imp casts Firebolt for" in line for line in latest_turn), "Imp should not log damage when fully immune"
    assert _has_effect(rogue, "cloak_of_shadows"), "Cloak should still be active"
    return True


def scenario_imp_firebolt_target_check_ordering() -> bool:
    stealth_then_immunity = make_match("warlock", "rogue", seed=123)
    submit_turn(stealth_then_immunity, "summon_imp", "cloak")
    stealth_turn = _turn_lines(stealth_then_immunity, 1)
    assert any("Imp casts Firebolt. Target is stealthed — Miss!" in line for line in stealth_turn), "Stealth should be checked before immunity for Imp Firebolt"
    assert not any("Imp casts Firebolt. Immune" in line for line in stealth_turn), "Stealth+immunity overlap should not log immunity first"

    blink_then_immunity = make_match("warlock", "mage", seed=123)
    mage = blink_then_immunity.state[blink_then_immunity.players[1]]
    effects.apply_effect_by_id(mage, "divine_shield", overrides={"duration": 2})
    submit_turn(blink_then_immunity, "summon_imp", "blink")
    blink_turn = _turn_lines(blink_then_immunity, 1)
    assert any("Imp casts Firebolt. Target blinks away — Miss." in line for line in blink_turn), "Blink-like untargetable should be checked before immunity for Imp Firebolt"
    assert not any("Imp casts Firebolt. Immune" in line for line in blink_turn), "Blink+immunity overlap should not log immunity first"

    pure_immunity = make_match("warlock", "paladin", seed=123)
    submit_turn(pure_immunity, "summon_imp", "divine_shield")
    immune_turn = _turn_lines(pure_immunity, 1)
    assert any("Imp casts Firebolt. Immune due to Divine Shield!" in line for line in immune_turn)
    return True


def scenario_pet_specials_are_blocked_while_pet_is_ccd() -> bool:
    boar_match = make_match("hunter", "warrior", seed=123)
    hunter = boar_match.state[boar_match.players[0]]
    submit_turn(boar_match, "call_boar", _DEF_PASS)
    boar = _active_pet(hunter, "barrens_boar")
    assert boar is not None, "Boar should be active for pet CC coverage"
    effects.apply_effect_by_id(boar, "feared", overrides={"duration": 2})
    effects.apply_effect_by_id(hunter, "raptor_strike_proc", overrides={"duration": 2})
    submit_turn(boar_match, "raptor_strike", _DEF_PASS)
    boar_turn = _turn_lines(boar_match, 2)
    assert any("Barrens Boar is feared and cannot act." in line for line in boar_turn), "Feared boar should report cannot-act"
    assert not any("Barrens Boar braces to intercept attacks." in line for line in boar_turn), "Feared boar should not execute its pre-action special"

    saber_match = make_match("hunter", "warrior", seed=123)
    saber_hunter = saber_match.state[saber_match.players[0]]
    submit_turn(saber_match, "call_saber", _DEF_PASS)
    saber = _active_pet(saber_hunter, "frostsaber")
    assert saber is not None, "Frostsaber should be active for forced-special CC coverage"
    effects.apply_effect_by_id(saber, "feared", overrides={"duration": 2})
    effects.apply_effect_by_id(saber_hunter, "raptor_strike_proc", overrides={"duration": 2})
    submit_turn(saber_match, "raptor_strike", _DEF_PASS)
    saber_turn = _turn_lines(saber_match, 2)
    assert any("Frostsaber is feared and cannot act." in line for line in saber_turn), "Feared companion should report cannot-act on forced special turns"
    assert not any("Frostsaber bites the target" in line for line in saber_turn), "Forced special path should not bypass pet CC"

    imp_match = make_match("warlock", "warrior", seed=123)
    submit_turn(imp_match, "summon_imp", _DEF_PASS)
    warlock = imp_match.state[imp_match.players[0]]
    imp = _active_pet(warlock, "imp")
    assert imp is not None, "Imp should be active for pet CC parity coverage"
    effects.apply_effect_by_id(imp, "feared", overrides={"duration": 2})
    submit_turn(imp_match, _DEF_PASS, _DEF_PASS)
    imp_turn = _turn_lines(imp_match, 2)
    assert any("Imp is feared and cannot act." in line for line in imp_turn), "Feared imp should not act"
    assert not any("Imp casts Firebolt" in line for line in imp_turn), "Feared imp should not cast Firebolt"

    control_match = make_match("hunter", "warrior", seed=123)
    control_hunter = control_match.state[control_match.players[0]]
    submit_turn(control_match, "call_saber", _DEF_PASS)
    effects.apply_effect_by_id(control_hunter, "raptor_strike_proc", overrides={"duration": 2})
    submit_turn(control_match, "raptor_strike", _DEF_PASS)
    control_turn = _turn_lines(control_match, 2)
    assert any("Frostsaber bites the target" in line for line in control_turn), "Non-CC pets should still execute valid specials"
    return True


def scenario_hunter_pet_recall_uses_calls_for_wording() -> bool:
    match = make_match("hunter", "warrior", seed=145)
    submit_turn(match, "call_boar", _DEF_PASS)
    submit_turn(match, "call_boar", _DEF_PASS)
    turn_two = _turn_lines(match, 2)
    assert any("calls for Barrens Boar." in line for line in turn_two), "Re-calling Barrens Boar should keep calls-for wording"
    assert not any("refreshes Barrens Boar." in line for line in turn_two), "Re-calling Barrens Boar should not say refreshes"
    return True


def scenario_pet_primary_resource_snapshot_contract() -> bool:
    hunter_match = make_match("hunter", "warrior", seed=151)
    submit_turn(hunter_match, "call_saber", _DEF_PASS)
    saber_snapshot = SOCKETS.snapshot_for(hunter_match, hunter_match.players[0])
    saber = next((pet for pet in saber_snapshot.get("you_pets", []) if pet.get("name") == "Frostsaber"), None)
    assert saber is not None, "Frostsaber should appear in snapshot payload"
    assert saber.get("primary_resource", {}).get("id") == "energy", "Frostsaber should expose Energy as pet primary resource"
    assert int(saber.get("primary_resource", {}).get("max", 0) or 0) > 0, "Frostsaber Energy max should be positive"

    submit_turn(hunter_match, "call_serpent", _DEF_PASS)
    serpent_snapshot = SOCKETS.snapshot_for(hunter_match, hunter_match.players[0])
    serpent = next((pet for pet in serpent_snapshot.get("you_pets", []) if pet.get("name") == "Emerald Serpent"), None)
    assert serpent is not None, "Emerald Serpent should appear in snapshot payload"
    assert serpent.get("primary_resource", {}).get("id") == "mp", "Emerald Serpent should expose Mana as pet primary resource"
    assert int(serpent.get("primary_resource", {}).get("max", 0) or 0) > 0, "Emerald Serpent Mana max should be positive"

    submit_turn(hunter_match, "call_boar", _DEF_PASS)
    boar_snapshot = SOCKETS.snapshot_for(hunter_match, hunter_match.players[0])
    boar = next((pet for pet in boar_snapshot.get("you_pets", []) if pet.get("name") == "Barrens Boar"), None)
    assert boar is not None, "Barrens Boar should appear in snapshot payload"
    assert boar.get("primary_resource", {}).get("id") == "rage", "Barrens Boar should expose Rage as pet primary resource"
    assert int(boar.get("primary_resource", {}).get("max", 0) or 0) > 0, "Barrens Boar Rage max should be positive"

    priest_match = make_match("priest", "warrior", seed=152)
    submit_turn(priest_match, "shadowfiend", _DEF_PASS)
    priest_snapshot = SOCKETS.snapshot_for(priest_match, priest_match.players[0])
    fiend = next((pet for pet in priest_snapshot.get("you_pets", []) if pet.get("name") == "Shadowfiend"), None)
    assert fiend is not None, "Shadowfiend should appear in snapshot payload"
    assert fiend.get("primary_resource") is None, "Shadowfiend should not expose a pet resource row payload"

    shaman_match = make_match("shaman", "warrior", seed=153)
    submit_turn(shaman_match, "mana_tide_totem", _DEF_PASS)
    submit_turn(shaman_match, "capacitor_totem", _DEF_PASS)
    shaman_snapshot = SOCKETS.snapshot_for(shaman_match, shaman_match.players[0])
    mana_tide = next((pet for pet in shaman_snapshot.get("you_pets", []) if pet.get("name") == "Mana Tide Totem"), None)
    capacitor = next((pet for pet in shaman_snapshot.get("you_pets", []) if pet.get("name") == "Capacitor Totem"), None)
    assert mana_tide is not None, "Mana Tide Totem should appear in snapshot payload"
    assert capacitor is not None, "Capacitor Totem should appear in snapshot payload"
    assert mana_tide.get("primary_resource") is None, "Mana Tide Totem should not expose a pet resource row payload"
    assert capacitor.get("primary_resource") is None, "Capacitor Totem should not expose a pet resource row payload"
    mana_tide_status_labels = [status.get("label") for status in mana_tide.get("statuses", []) if isinstance(status, dict)]
    assert not any(isinstance(label, str) and label.endswith("T") for label in mana_tide_status_labels), "Mana Tide Totem should not expose XT duration status text"

    mixed_match = make_match("hunter", "shaman", seed=154)
    submit_turn(mixed_match, "call_saber", "mana_tide_totem")
    mixed_snapshot = SOCKETS.snapshot_for(mixed_match, mixed_match.players[0])
    assert len(mixed_snapshot.get("you_pets", [])) == 1 and len(mixed_snapshot.get("enemy_pets", [])) == 1, "Snapshot should remain stable with pets on both sides"
    assert mixed_snapshot["you_pets"][0].get("primary_resource", {}).get("id") == "energy", "Friendly pet resource should remain intact in mixed-pet snapshots"
    assert mixed_snapshot["enemy_pets"][0].get("primary_resource") is None, "Enemy totem should remain resource-less in mixed-pet snapshots"
    return True


def scenario_imp_firebolt_mana_cost_is_three() -> bool:
    match = make_match("warlock", "warrior", seed=992)
    submit_turn(match, "summon_imp", _DEF_PASS)
    warlock = match.state[match.players[0]]
    imp = _active_pet(warlock, "imp")
    assert imp is not None, "Imp should be active for Firebolt mana-cost validation"
    assert imp.mp == 9, "Imp Firebolt should cost 3 mana per cast and passively regen 2 mana per turn"
    submit_turn(match, _DEF_PASS, _DEF_PASS)
    assert imp.mp == 8, "Imp should continue regening 2 mana per turn while spending 3 mana per Firebolt"
    return True


def scenario_pet_incoming_physical_uses_centralized_mitigation_phase3() -> bool:
    low_def_taken = _redirected_boar_damage_taken("rogue", "shadowstrike", boar_def=0, boar_magic_resist=0, seed=4101)
    high_def_taken = _redirected_boar_damage_taken("rogue", "shadowstrike", boar_def=80, boar_magic_resist=0, seed=4101)
    assert low_def_taken > 0, "Physical redirect setup should deal damage to boar"
    assert high_def_taken < low_def_taken, "Higher boar DEF should reduce redirected physical incoming damage"
    return True


def scenario_pet_incoming_magical_uses_centralized_resist_phase3() -> bool:
    low_mr_taken = _redirected_boar_damage_taken("mage", "fireball", boar_def=0, boar_magic_resist=0, seed=4102)
    high_mr_taken = _redirected_boar_damage_taken("mage", "fireball", boar_def=0, boar_magic_resist=80, seed=4102)
    assert low_mr_taken > 0, "Magical redirect setup should deal damage to boar"
    assert high_mr_taken < low_mr_taken, "Higher boar magic_resist should reduce redirected magical incoming damage"
    return True


def scenario_imp_and_shadowfiend_incoming_use_centralized_pet_mitigation_phase3() -> bool:
    imp_match = make_match("warlock", "warrior", seed=4103)
    submit_turn(imp_match, "summon_imp", _DEF_PASS)
    imp_owner_sid, _ = imp_match.players
    imp = next((pet for pet in imp_match.state[imp_owner_sid].pets.values() if pet.template_id == "imp"), None)
    assert imp is not None, "Imp should summon for centralized incoming mitigation test"
    imp.stats["def"] = 80
    hp_before_imp = imp.hp
    submit_turn(imp_match, _DEF_PASS, "dragon_roar")
    assert imp.hp > hp_before_imp - 20, "High DEF imp should mitigate incoming physical AoE damage"

    fiend_match = make_match("priest", "shaman", seed=4104)
    submit_turn(fiend_match, "shadowfiend", _DEF_PASS)
    fiend_owner_sid, _ = fiend_match.players
    fiend = next((pet for pet in fiend_match.state[fiend_owner_sid].pets.values() if pet.template_id == "shadowfiend"), None)
    assert fiend is not None, "Shadowfiend should summon for centralized incoming resist test"
    fiend.stats["magic_resist"] = 80
    hp_before_fiend = fiend.hp
    submit_turn(fiend_match, _DEF_PASS, "chain_lightning")
    assert fiend.hp > hp_before_fiend - 20, "High magic_resist shadowfiend should mitigate incoming magical AoE damage"
    return True


def scenario_pet_totem_default_magic_resist_zero_phase3() -> bool:
    assert int(PETS["frostsaber"]["stats"].get("magic_resist", -1)) == 0, "Hunter pets should default magic_resist to 0"
    assert int(PETS["imp"]["stats"].get("magic_resist", -1)) == 0, "Imp should default magic_resist to 0"
    assert int(PETS["mana_tide_totem"]["stats"].get("magic_resist", -1)) == 0, "Totems should default magic_resist to 0"
    return True


def scenario_entity_type_phase3_validation_suite() -> bool:
    for class_id in CLASSES.keys():
        mirror_match = make_match(class_id, class_id, seed=7000 + len(class_id))
        for sid in mirror_match.players:
            assert mirror_match.state[sid].entity_type == "humanoid", f"{class_id} should initialize as humanoid"

    match = make_match("warlock", "hunter", seed=7001)
    p1_sid, p2_sid = match.players
    p1 = match.state[p1_sid]
    p2 = match.state[p2_sid]
    expected_pet_types = {
        "imp": "demon",
        "shadowfiend": "demon",
        "frostsaber": "beast",
        "barrens_boar": "beast",
        "emerald_serpent": "beast",
    }
    for pet_id, entity_type in expected_pet_types.items():
        assert PETS[pet_id].get("entity_type") == entity_type, f"{pet_id} should declare entity_type={entity_type}"

    submit_turn(match, "summon_imp", _DEF_PASS)
    imp = next(iter(p1.pets.values()))
    assert imp.entity_type == "demon", "Summoned Imp runtime state should preserve demon entity_type"
    assert resolver.entity_type_of(imp) == "demon", "entity_type_of should normalize summoned pet runtime entity type"
    assert resolver.is_entity_type(imp, "Demon"), "is_entity_type should support normalized comparisons"

    priest_match = make_match("priest", "warrior", seed=7002)
    priest_sid = priest_match.players[0]
    submit_turn(priest_match, "shadowfiend", _DEF_PASS)
    shadowfiend = next(iter(priest_match.state[priest_sid].pets.values()))
    assert shadowfiend.entity_type == "demon", "Summoned Shadowfiend runtime state should preserve demon entity_type"

    hunter_match = make_match("hunter", "warrior", seed=7003)
    hunter_sid = hunter_match.players[0]
    submit_turn(hunter_match, "call_saber", _DEF_PASS)
    frostsaber = next(iter(hunter_match.state[hunter_sid].pets.values()))
    assert frostsaber.entity_type == "beast", "Summoned Frostsaber runtime state should preserve beast entity_type"
    assert resolver.entity_type_of(hunter_match.state[hunter_sid]) == "humanoid", "Champions should expose entity_type helper data"

    submit_turn(hunter_match, "call_boar", _DEF_PASS)
    boar = next((pet for pet in hunter_match.state[hunter_sid].pets.values() if pet.template_id == "barrens_boar"), None)
    assert boar is not None and boar.entity_type == "beast", "Summoned Barrens Boar runtime state should preserve beast entity_type"
    submit_turn(hunter_match, "call_serpent", _DEF_PASS)
    serpent = next((pet for pet in hunter_match.state[hunter_sid].pets.values() if pet.template_id == "emerald_serpent"), None)
    assert serpent is not None and serpent.entity_type == "beast", "Summoned Emerald Serpent runtime state should preserve beast entity_type"

    control_match = make_match("warrior", "warrior", seed=7004)
    mutated_match = make_match("warrior", "warrior", seed=7004)
    control_target = control_match.state[control_match.players[1]]
    mutated_target = mutated_match.state[mutated_match.players[1]]
    submit_turn(control_match, "overpower", _DEF_PASS)
    mutated_match.state[mutated_match.players[0]].entity_type = "demon"
    mutated_match.state[mutated_match.players[1]].entity_type = "beast"
    submit_turn(mutated_match, "overpower", _DEF_PASS)
    assert control_target.res.hp == mutated_target.res.hp, "Entity type metadata should not alter gameplay in Phase 1"

    snap_match = make_match("warlock", "hunter", seed=7005)
    submit_turn(snap_match, "summon_imp", "call_saber")
    p1_snapshot = SOCKETS.snapshot_for(snap_match, p1_sid)
    p2_snapshot = SOCKETS.snapshot_for(snap_match, p2_sid)
    for snapshot in (p1_snapshot, p2_snapshot):
        assert isinstance(snapshot.get("you_entity_type"), str) and snapshot["you_entity_type"], "Friendly champion snapshot entity_type must be present"
        assert isinstance(snapshot.get("enemy_entity_type"), str) and snapshot["enemy_entity_type"], "Enemy champion snapshot entity_type must be present"
        for pet in snapshot.get("you_pets", []) + snapshot.get("enemy_pets", []):
            assert isinstance(pet.get("entity_type"), str) and pet["entity_type"], f"Pet snapshot entity_type missing for {pet.get('name')}"
            assert pet["entity_type"] == pet["entity_type"].strip().lower(), f"Pet snapshot entity_type should be normalized for {pet.get('name')}"

    p1_imp = next((pet for pet in p1_snapshot.get("you_pets", []) if pet.get("name") == "Imp"), None)
    p1_enemy_saber = next((pet for pet in p1_snapshot.get("enemy_pets", []) if pet.get("name") == "Frostsaber"), None)
    assert p1_snapshot.get("you_entity_type") == "humanoid", "Friendly champion snapshot should expose humanoid entity_type"
    assert p1_snapshot.get("enemy_entity_type") == "humanoid", "Enemy champion snapshot should expose humanoid entity_type"
    assert p2_snapshot.get("you_entity_type") == "humanoid", "Viewer-relative champion entity_type should stay humanoid"
    assert p1_imp is not None and p1_imp.get("entity_type") == "demon", "Friendly pet snapshot should expose Imp as demon"
    assert p1_enemy_saber is not None and p1_enemy_saber.get("entity_type") == "beast", "Enemy pet snapshot should expose Frostsaber as beast"
    return True


def scenario_entity_type_phase3_completeness_audit() -> bool:
    audit_match = make_match("hunter", "priest", seed=7006)
    hunter_sid, priest_sid = audit_match.players
    hunter = audit_match.state[hunter_sid]
    priest = audit_match.state[priest_sid]
    assert hunter.entity_type and priest.entity_type, "Every champion runtime should have entity_type"
    assert all(ps.entity_type == "humanoid" for ps in audit_match.state.values()), "Current champion roster should be humanoid"

    submit_turn(audit_match, "call_saber", "shadowfiend")
    runtime_pets = list(hunter.pets.values()) + list(priest.pets.values())
    assert runtime_pets, "Audit should have runtime pets available"
    assert all(pet.entity_type for pet in runtime_pets), "Every summoned runtime pet should have entity_type"
    assert all(resolver.entity_type_of(pet) in {"demon", "beast"} for pet in runtime_pets), "Helper access should cover current runtime pet roster"

    viewer_snapshot = SOCKETS.snapshot_for(audit_match, hunter_sid)
    assert viewer_snapshot.get("you_entity_type") == "humanoid", "Snapshot/debug surface should expose champion entity_type"
    assert viewer_snapshot.get("enemy_entity_type") == "humanoid", "Snapshot/debug surface should expose enemy entity_type"
    for pet in viewer_snapshot.get("you_pets", []) + viewer_snapshot.get("enemy_pets", []):
        assert pet.get("entity_type") in {"demon", "beast"}, "Snapshot/debug surface should expose runtime pet entity_type"
    return True


def scenario_shadowfiend_summon_log_deduped() -> bool:
    match = make_match("priest", "warrior", seed=6105)
    submit_turn(match, "shadowfiend", _DEF_PASS)
    latest_turn = _turn_lines(match, 1)
    cast_line = next((line for line in latest_turn if "cast Shadowfiend." in line), "")
    assert cast_line.count("summons a Shadowfiend.") == 1, "Shadowfiend cast should log a single summon sentence"
    assert "summons Shadowfiend." not in cast_line, "Legacy duplicate summon wording should not appear"
    return True


def scenario_shaman_totems_and_astral_explosion() -> bool:
    match = make_match("shaman", "warlock", seed=7005)
    shaman_sid, warlock_sid = match.players
    shaman = match.state[shaman_sid]
    warlock = match.state[warlock_sid]

    shaman.res.mp = 0
    submit_turn(match, "mana_tide_totem", "summon_imp")
    mp_after_summon = shaman.res.mp
    submit_turn(match, _DEF_PASS, _DEF_PASS)
    assert shaman.res.mp > mp_after_summon, "Mana Tide Totem should restore mana while alive"

    shaman.res.mp = max(shaman.res.mp, 30)
    submit_turn(match, "capacitor_totem", _DEF_PASS)
    assert any(p.template_id == "capacitor_totem" for p in match.state[shaman_sid].pets.values()), "Capacitor Totem should be summoned"
    submit_turn(match, _DEF_PASS, _DEF_PASS)
    assert any("discharges!" in line for line in _turn_lines(match, 4)), "Capacitor Totem should discharge after a one-turn delay"
    assert not any(p.template_id == "capacitor_totem" for p in match.state[shaman_sid].pets.values()), "Capacitor Totem should disappear after discharging"

    shaman.res.mp = max(shaman.res.mp, 100)
    shaman.res.hp = max(1, int(shaman.res.hp_max * 0.4))
    submit_turn(match, "astral_shift", _DEF_PASS)
    warlock_hp_before = warlock.res.hp
    imp_ids = sorted(warlock.pets.keys())
    assert imp_ids, "Warlock should have at least one pet target for Astral Explosion"
    imp_hp_before = {pid: warlock.pets[pid].hp for pid in imp_ids}
    submit_turn(match, "astral_explosion", _DEF_PASS)
    imp_hp_after = {pid: warlock.pets[pid].hp for pid in imp_ids if pid in warlock.pets}
    assert warlock.res.hp == warlock_hp_before, "Astral Explosion should not damage the enemy champion"
    assert any(imp_hp_after.get(pid, 0) < hp for pid, hp in imp_hp_before.items()), "Astral Explosion should damage enemy pets"
    assert effects.absorb_total(shaman) == 0, "Astral Explosion should consume all absorb when valid targets exist"

    # Assert on logged incoming damage rather than HP lost: the Imp only has a
    # few HP and is overkilled in both stances. Astral Explosion is fixed
    # shield-conversion damage, so Challenger must not change the packet.
    def challenger_astral_pet_damage(*, shaman_mp: int) -> int:
        explosion_match = make_match("shaman", "warlock", p1_items={"armor": "challengers_chestplate"}, seed=7007)
        explosion_shaman_sid, explosion_warlock_sid = explosion_match.players
        explosion_shaman = explosion_match.state[explosion_shaman_sid]
        explosion_warlock = explosion_match.state[explosion_warlock_sid]
        submit_turn(explosion_match, _DEF_PASS, "summon_imp")
        explosion_shaman.res.mp = shaman_mp
        effects.add_absorb(explosion_shaman, 30, source_name="Test Absorb", effect_id="test_absorb")
        assert sorted(explosion_warlock.pets.keys()), "Astral Explosion Challenger coverage needs an enemy pet"
        line_start = len(explosion_match.log)
        submit_turn(explosion_match, "astral_explosion", _DEF_PASS)
        hit_line = next(
            (line for line in explosion_match.log[line_start:] if "Astral Explosion hits" in line and "Imp for" in line),
            None,
        )
        assert hit_line is not None, "Astral Explosion should log an incoming damage line against the enemy Imp"
        parsed = re.search(r"for (\d+) Arcane damage", damage_text(hit_line)[0])
        assert parsed is not None, "Astral Explosion pet hit line should report the incoming damage"
        return int(parsed.group(1))

    shaman_mp_max = make_match("shaman", "warlock", seed=7007).state["p1_sid"].res.mp_max
    astral_might_damage = challenger_astral_pet_damage(shaman_mp=shaman_mp_max // 2 + 1)
    astral_wrath_damage = challenger_astral_pet_damage(shaman_mp=shaman_mp_max // 2)
    assert astral_might_damage == astral_wrath_damage == 30, \
        "Astral Explosion must use the exact consumed absorb pool in both Challenger stances"
    return True


def scenario_capacitor_totem_aoe_timing_and_duration() -> bool:
    match = make_match("shaman", "warlock", seed=7012)
    shaman_sid, warlock_sid = match.players
    shaman = match.state[shaman_sid]
    warlock = match.state[warlock_sid]

    submit_turn(match, "capacitor_totem", "summon_imp")
    assert not effects.has_effect(warlock, "capacitor_totem_stun"), "Capacitor should not stun on summon turn"
    imp_ids = sorted(warlock.pets.keys())
    assert imp_ids, "Warlock should have pet targets for Capacitor AoE stun"
    assert all(not effects.has_effect(warlock.pets[pid], "capacitor_totem_stun") for pid in imp_ids), "Capacitor should not stun enemy pets on summon turn"

    submit_turn(match, _DEF_PASS, _DEF_PASS)
    assert any("discharges!" in line for line in _turn_lines(match, 2)), "Capacitor should discharge after one-turn delay"
    assert not any(p.template_id == "capacitor_totem" for p in match.state[shaman_sid].pets.values()), "Capacitor Totem should disappear after discharging"

    hp_before_t7 = warlock.res.hp
    imp_hp_before_t7 = {pid: warlock.pets[pid].hp for pid in imp_ids if pid in warlock.pets}
    submit_turn(match, _DEF_PASS, "shadow_bolt")
    assert warlock.res.hp == hp_before_t7, "Enemy champion should lose first action window while stunned"
    for pid, hp in imp_hp_before_t7.items():
        if pid in warlock.pets:
            assert warlock.pets[pid].hp == hp, "Enemy pets should lose first action window while stunned"

    hp_before_t8 = warlock.res.hp
    imp_hp_before_t8 = {pid: warlock.pets[pid].hp for pid in imp_ids if pid in warlock.pets}
    submit_turn(match, _DEF_PASS, "shadow_bolt")
    assert warlock.res.hp == hp_before_t8, "Enemy champion should lose second action window while stunned"
    for pid, hp in imp_hp_before_t8.items():
        if pid in warlock.pets:
            assert warlock.pets[pid].hp == hp, "Enemy pets should lose second action window while stunned"

    submit_turn(match, _DEF_PASS, "shadow_bolt")
    assert not effects.has_effect(warlock, "capacitor_totem_stun"), "Enemy champion stun should expire after two denied action windows"

    mana_match = make_match("shaman", "warrior", seed=7013)
    mana_shaman_sid, _ = mana_match.players
    mana_shaman = mana_match.state[mana_shaman_sid]
    mana_shaman.res.mp = 0
    submit_turn(mana_match, "mana_tide_totem", _DEF_PASS)
    mana_before = mana_shaman.res.mp
    submit_turn(mana_match, _DEF_PASS, _DEF_PASS)
    assert mana_shaman.res.mp > mana_before, "Mana Tide Totem behavior should remain unchanged"
    return True


def scenario_capacitor_totem_respects_protection() -> bool:
    for defender, guard, reason in (
        ("paladin", "divine_shield", "Immune due to Divine Shield!"),
        ("mage", "iceblock", "Immune due to Ice Block!"),
        ("warlock", "unending_resolve", "Immune due to Unending Resolve!"),
        ("hunter", "turtle", "Target evades the attack — Miss!"),
        ("rogue", "cloak", "Immune due to Cloak of Shadows!"),
    ):
        match = make_match("shaman", defender, seed=7012)
        shaman, champion = (match.state[sid] for sid in match.players)
        _add_pet(champion, "test_imp")
        _add_pet(champion, "warded_imp")
        effects.apply_effect_by_id(champion.pets["warded_imp"], "unending_resolve", overrides={"duration": 9})
        submit_turn(match, "capacitor_totem", _DEF_PASS)
        submit_turn(match, _DEF_PASS, guard)
        assert [line for line in _turn_lines(match, 2) if "discharge" in line.lower()] == [
            f"{participant_ref(shaman.sid)}'s Capacitor Totem discharges! {reason}",
            f"Capacitor Totem's Discharge stuns {participant_ref(champion.sid)}'s Imp (imp1).",
        ], guard
        assert not _has_effect(champion, "capacitor_totem_stun"), f"{guard} should block the stun"
        # Each target is checked on its own.
        assert _has_effect(champion.pets["test_imp"], "capacitor_totem_stun"), f"{guard} should not cover the pet"
        assert not _has_effect(champion.pets["warded_imp"], "capacitor_totem_stun")
        assert not shaman.pets, "The totem is used up even when its target is protected"
    return True


def _charged_totem(defender: str, shaman_first: bool, opening: str = _DEF_PASS) -> tuple[Any, Any, Any, Any]:
    """A duel whose Capacitor Totem goes off on the next turn, with the Shaman in either seat."""
    order = 1 if shaman_first else -1
    match = make_match(*("shaman", defender)[::order], seed=7015)
    shaman, champion = _player_states(match)[::order]

    def act(shaman_action: str, champion_action: str) -> list[str]:
        shaman.res.mp = shaman.res.mp_max
        submit_turn(match, *(shaman_action, champion_action)[::order])
        return _turn_lines(match, match.turn)

    act("capacitor_totem", opening)
    return match, shaman, champion, act


def scenario_capacitor_totem_lands_before_every_action() -> bool:
    def casts(lines: list[str], champion: Any, spell: str) -> bool:
        return any(line.startswith(participant_ref(champion.sid)) and f"to cast {spell}." in line for line in lines)

    # The discharge opens the turn. Only a cast that blocks the stun goes off,
    # and nothing else does: no dodge, no stealth, no crowd control of their own.
    blocks = {"iceblock", "divine_shield", "unending_resolve", "turtle", "cloak"}
    for ability_id, ability in ABILITIES.items():
        if ability.get("allow_while_stunned"):
            continue
        for class_id in ability.get("classes") or ["warrior"]:
            for shaman_first in (True, False):
                case = f"{class_id} {ability_id}, shaman_first={shaman_first}"
                _match, shaman, champion, act = _charged_totem(class_id, shaman_first)
                champion.res.mp, champion.res.energy, champion.res.rage = (
                    champion.res.mp_max, champion.res.energy_max, champion.res.rage_max
                )
                champion.res.runic_power = champion.res.runic_power_max
                effects.remove_stealth(champion)
                if ability.get("requires_form"):
                    effects.apply_form(champion, ability["requires_form"])
                for effect_id in (ability.get("requires_effect"), ability.get("requires_circle") and "demonic_circle"):
                    if effect_id:
                        effects.apply_effect_by_id(champion, effect_id)
                if ability.get("requires_active_pet"):
                    _add_pet(champion, "companion", "frostsaber")
                if "transform_pet" in ability:
                    _add_pet(champion, "companion", ability["transform_pet"]["from"])
                if "sacrifice_pet" in ability:
                    _add_pet(champion, "companion", ability["sacrifice_pet"]["templates"][0])
                if ability.get("requires_weapon"):
                    champion.build.items["weapon"] = ability["requires_weapon"]
                if ability.get("requires_target_hp_below"):
                    shaman.res.hp = 5
                if ability.get("requires_actor_hp_below"):
                    champion.res.hp = champion.res.hp_max // 3
                before = {fx["id"] for fx in champion.effects}

                lines = act("healing_stream", ability_id)
                goes_off = ability_id in blocks or ability.get("cast_through") == "stunned"
                assert lines[0].startswith(f"{participant_ref(shaman.sid)}'s Capacitor Totem discharges!"), f"{case}: {lines}"
                if ability.get("cast_through") != "stunned":
                    assert _has_effect(champion, "capacitor_totem_stun") is not goes_off, case
                denied = f"{participant_ref(champion.sid)} tries to use {ability['name']} but is stunned and cannot act."
                assert (denied in lines) is not goes_off, f"{case}: {lines}"
                assert casts(lines, champion, ability["name"]) is goes_off, f"{case}: {lines}"
                if not goes_off:
                    assert not champion.cooldowns.get(ability_id), f"{case} was never cast"
                    assert {fx["id"] for fx in champion.effects} <= before | {"capacitor_totem_stun"}, case
                # A Freezing Trap or Fear that never went off holds nobody.
                assert casts(lines, shaman, "Healing Stream"), f"{case}: {lines}"
    return True


def scenario_capacitor_totem_beats_a_guarding_boar() -> bool:
    # The stun hits an area, so a boar that would guard is stunned with its
    # Hunter: by command or by a lucky roll, and whoever is player 1.
    with patch.dict(PETS["barrens_boar"], {"special_chance": 1.0}):
        for shaman_first in (True, False):
            for action, name in (("kill_command", "Kill Command"), ("disengage", "Disengage")):
                case = f"{action}, shaman_first={shaman_first}"
                _match, shaman, hunter, act = _charged_totem("hunter", shaman_first, "call_boar")
                shaman.stats["acc"] = 1000
                boar = _active_pet(hunter, "barrens_boar")
                totem, victim = (participant_ref(champion.sid) for champion in (shaman, hunter))
                for turn in (2, 3):
                    hp = hunter.res.hp
                    lines = act("lightning_bolt", action)
                    if turn == 2:
                        assert lines[:3] == [
                            f"{totem}'s Capacitor Totem discharges!",
                            f"Capacitor Totem's Discharge stuns {victim}.",
                            f"Capacitor Totem's Discharge stuns {victim}'s Barrens Boar.",
                        ], f"{case}: {lines}"
                    else:
                        assert not any("Discharge" in line for line in lines), f"{case}: the totem is used up"
                    assert f"{victim} tries to use {name} but is stunned and cannot act." in lines, f"{case}: {lines}"
                    assert f"{victim}'s Barrens Boar is stunned and cannot act." in lines, f"{case}: {lines}"
                    assert hunter.res.hp < hp and boar.hp == boar.hp_max, f"{case}: nobody guards on turn {turn}"
                hp = hunter.res.hp
                lines = act("lightning_bolt", _DEF_PASS)
                assert hunter.res.hp == hp and boar.hp < boar.hp_max, f"{case}: the boar guards again on turn 4: {lines}"
    return True


def scenario_capacitor_totem_names_each_target() -> bool:
    def discharge_lines(lines: list[str]) -> list[str]:
        """The turn's opening lines about the discharge. None may follow later."""
        opening = [line for line in lines if "ischarge" in line]
        assert lines[:len(opening)] == opening, lines
        return opening

    for shaman_first in (True, False):
        # Living Imps get numbered lines, as area damage already names them.
        match, shaman, warlock, act = _charged_totem("warlock", shaman_first)
        for number in (1, 2, 3):
            _add_pet(warlock, f"imp_{number}")
        warlock.pets["imp_2"].hp = 0
        act(_DEF_PASS, _DEF_PASS)
        for viewer, me, them in ((shaman, "(you)", ""), (warlock, "", "(you)")):
            snap = SOCKETS.snapshot_for(match, viewer.sid)
            start = snap["log"].index("Turn 2") + 1
            assert discharge_lines(snap["log"][start:]) == [
                f"Shaman{me}'s Capacitor Totem discharges!",
                f"Capacitor Totem's Discharge stuns Warlock{them}.",
                f"Capacitor Totem's Discharge stuns Warlock{them}'s Imp (imp1).",
                f"Capacitor Totem's Discharge stuns Warlock{them}'s Imp (imp2).",
            ], snap["log"]
            # The status panel changes with the line that says so.
            assert [row for row, cues in snap["log_status"].items() if cues] == [start + 1], snap["log_status"]

        # A Blink that is already up covers the Mage but not their pet.
        match, shaman, mage, act = _charged_totem("mage", shaman_first)
        effects.apply_effect_by_id(mage, "blink", overrides={"duration": 1})
        _add_pet(mage, "pet", "frostsaber")
        assert discharge_lines(act(_DEF_PASS, "ice_barrier")) == [
            f"{participant_ref(shaman.sid)}'s Capacitor Totem discharges! Target blinks away — Miss.",
            f"Capacitor Totem's Discharge stuns {participant_ref(mage.sid)}'s Frostsaber.",
        ]
        assert _has_effect(mage, "ice_barrier") and not _has_effect(mage, "capacitor_totem_stun")

        # Two totems that go off together stun both Shamans, but not each other.
        match, _shaman, _rival, act = _charged_totem("shaman", shaman_first, "capacitor_totem")
        first, second = (participant_ref(sid) for sid in match.players)
        lines = act("healing_stream", "healing_stream")
        assert discharge_lines(lines) == [
            f"{first}'s Capacitor Totem discharges!", f"Capacitor Totem's Discharge stuns {second}.",
            f"{second}'s Capacitor Totem discharges!", f"Capacitor Totem's Discharge stuns {first}.",
        ]
        assert all(f"{sid} tries to use Healing Stream but is stunned and cannot act." in lines for sid in (first, second))

    return True


def scenario_totems_are_immune_to_crowd_control() -> bool:
    totem_ids = [pet_id for pet_id, pet in PETS.items() if pet["entity_type"] == "totem"]
    control_ids = [
        effect_id for effect_id, effect in effects.EFFECT_TEMPLATES.items()
        if effects.effect_has_tag(effect, "incapacitating_cc")
    ]
    assert totem_ids and control_ids

    for shaman_first in (True, False):
        order = 1 if shaman_first else -1

        def duel(rival_class: str) -> tuple[Any, Any, Any, Any]:
            match = make_match(*("shaman", rival_class)[::order], seed=7017)
            shaman, rival = _player_states(match)[::order]

            def act(shaman_action: str, rival_action: str) -> list[str]:
                shaman.res.mp = rival.res.mp = 60
                submit_turn(match, *(shaman_action, rival_action)[::order])
                return _turn_lines(match, match.turn)

            return match, shaman, rival, act

        # A scream fears the Shaman and any other pet. The totem keeps working,
        # and nothing in the log says that it was immune.
        _match, shaman, priest, act = duel("priest")
        act("mana_tide_totem", _DEF_PASS)
        _add_pet(shaman, "pet", "frostsaber")
        name = participant_ref(shaman.sid)
        lines = act("lightning_bolt", "psychic_scream")
        case = f"shaman_first={shaman_first}: {lines}"
        totem = _active_pet(shaman, "mana_tide_totem")
        assert _has_effect(shaman, "feared") and _has_effect(shaman.pets["pet"], "feared"), case
        assert not totem.effects, case
        cast = next(line for line in lines if "to cast Psychic Scream." in line)
        assert cast.endswith("Lets out a terrifying scream fearing enemies away"), case
        assert f"{name}'s Frostsaber is feared and cannot act." in lines, case
        assert [line for line in lines if "Totem" in line] == [f"{name} gains 10 mana from Mana Tide Totem."], case
        assert not any("mmune" in line for line in lines), case

        # A champion's own protection is still announced, once.
        _match, shaman, priest, act = duel("priest")
        act("mana_tide_totem", _DEF_PASS)
        effects.apply_effect_by_id(shaman, "unending_resolve", overrides={"duration": 2})
        lines = act(_DEF_PASS, "psychic_scream")
        assert "".join(lines).count("mmune") == 1, lines

        # A scream on the turn it is placed does not delay a Capacitor Totem.
        _match, shaman, priest, act = duel("priest")
        effects.apply_effect_by_id(shaman, "unending_resolve", overrides={"duration": 2})
        act("capacitor_totem", "psychic_scream")
        lines = act(_DEF_PASS, _DEF_PASS)
        assert any("Capacitor Totem discharges!" in line for line in lines), lines
        assert _has_effect(priest, "capacitor_totem_stun"), lines

        # A discharge passes over the other Shaman's totem too.
        _match, shaman, rival, act = duel("shaman")
        act("capacitor_totem", "mana_tide_totem")
        lines = act(_DEF_PASS, _DEF_PASS)
        assert _has_effect(rival, "capacitor_totem_stun"), lines
        assert [line for line in lines if "Mana Tide Totem" in line] == [
            f"{participant_ref(rival.sid)} gains 10 mana from Mana Tide Totem."
        ], lines

    # Every totem ignores every kind of crowd control, but not other debuffs.
    match = make_match("shaman", "priest", seed=7017)
    shaman = match.state[match.players[0]]
    for totem_id in totem_ids:
        _add_pet(shaman, totem_id, totem_id)
        for effect_id in control_ids:
            assert effects.harmful_effect_block(shaman.pets[totem_id], effects.build_effect(effect_id)), (totem_id, effect_id)
        assert effects.harmful_effect_block(shaman.pets[totem_id], effects.build_effect("burn")) is None, totem_id
    return True


def scenario_reminders_stay_above_the_capacitor_totem() -> bool:
    for shaman_first in (True, False):
        # Procs open the turn, then the discharge, then the actions. A Shaman
        # below half health gets the Astral Shift reminder at the very bottom.
        for low_health in (False, True):
            match, shaman, priest, act = _charged_totem("priest", shaman_first)
            shaman.stats["acc"] = 1000
            if low_health:
                shaman.res.hp = shaman.res.hp_max // 3
            with patch.dict(ABILITIES["flame_shock"], {"on_hit_effects": [
                {**entry, "chance": 1.0} for entry in ABILITIES["flame_shock"]["on_hit_effects"]
            ]}):
                lines = act("flame_shock", "mind_blast")
            caster, victim = participant_ref(shaman.sid), participant_ref(priest.sid)
            reminders = {f"{caster} has Lava Surge!", f"{caster} has Flame Dance!"}
            assert (lines[-1] == f"{caster} can use Astral Shift!") is low_health, lines
            count = len(reminders)
            assert set(lines[:count]) == reminders, lines
            assert lines[count:count + 2] == [
                f"{caster}'s Capacitor Totem discharges!",
                f"Capacitor Totem's Discharge stuns {victim}.",
            ], lines
            assert f"{victim} tries to use Mind Blast but is stunned and cannot act." in lines[count + 2:], lines
            # Each status still changes with the line that says so.
            snap = SOCKETS.snapshot_for(match, priest.sid)
            start = snap["log"].index("Turn 2") + 1
            assert start + count + 1 in snap["log_status"], snap["log_status"]

        # Astral Shift closes the turn even when the opponent gets an HP reminder too.
        for opponent_class, reminder in (
            ("warrior", "Can Use Execute!"),
            ("priest", "Shadow Word: Death Damage will be Doubled!"),
        ):
            match, shaman, opponent, act = _charged_totem(opponent_class, shaman_first)
            shaman.res.hp = max(1, shaman.res.hp_max // 10)
            opponent.res.rage = opponent.res.rage_max
            effects.apply_effect_by_id(opponent, "divine_shield", overrides={"duration": 3})
            lines = act(_DEF_PASS, _DEF_PASS)
            assert lines[0].startswith(f"{participant_ref(shaman.sid)}'s Capacitor Totem discharges!"), lines
            assert lines[-2:] == [
                f"{participant_ref(opponent.sid)} {reminder}",
                f"{participant_ref(shaman.sid)} can use Astral Shift!",
            ], lines
    return True


def scenario_capacitor_totem_reveals_stealth() -> bool:
    for shaman_first in (True, False):
        # The stun ends the stealth they had, even if they try to renew it, so
        # the Shaman's own attack already hits on the same turn.
        for class_id, ability_id in (("rogue", "vanish"), ("druid", "prowl")):
            for action in (_DEF_PASS, ability_id):
                case = f"{class_id} {action}, shaman_first={shaman_first}"
                match, shaman, champion, act = _charged_totem(class_id, shaman_first)
                shaman.stats["acc"] = 1000
                if class_id == "druid":
                    effects.apply_form(champion, "cat_form")
                effects.remove_stealth(champion)
                effects.apply_effect_by_id(champion, "stealth", overrides={"duration": 9})
                hp = champion.res.hp
                lines = act("lightning_bolt", action)
                victim = participant_ref(champion.sid)
                assert lines[:3] == [
                    f"{participant_ref(shaman.sid)}'s Capacitor Totem discharges!",
                    f"Capacitor Totem's Discharge stuns {victim}.",
                    f"{victim}'s stealth broken by Capacitor Totem.",
                ], f"{case}: {lines}"
                assert not _has_effect(champion, "stealth") and champion.res.hp < hp, f"{case}: {lines}"
                assert not champion.cooldowns.get(ability_id), case
                # The status panel follows both lines.
                snap = SOCKETS.snapshot_for(match, champion.sid)
                start = snap["log"].index("Turn 2") + 1
                assert [row for row, cues in snap["log_status"].items() if cues][:2] == [start + 1, start + 2], case

        # A Vanish that never went off leaves no stealth to break, and one that
        # the stun cannot reach stays.
        for hidden, action in ((False, "vanish"), (True, "cloak")):
            _match, _shaman, rogue, act = _charged_totem("rogue", shaman_first)
            if not hidden:
                effects.remove_stealth(rogue)
            lines = act(_DEF_PASS, action)
            assert not any("stealth broken" in line for line in lines), f"{action}: {lines}"
            assert _has_effect(rogue, "stealth") is hidden, action

        # Each pet is checked on its own, like for the stun.
        _match, _shaman, hunter, act = _charged_totem("hunter", shaman_first)
        _add_pet(hunter, "pet", "frostsaber")
        effects.apply_effect_by_id(hunter.pets["pet"], "stealth")
        victim = participant_ref(hunter.sid)
        assert act(_DEF_PASS, _DEF_PASS)[1:4] == [
            f"Capacitor Totem's Discharge stuns {victim}.",
            f"Capacitor Totem's Discharge stuns {victim}'s Frostsaber.",
            f"{victim}'s Frostsaber's stealth broken by Capacitor Totem.",
        ]

    # Only the special's own data makes it a reveal.
    with patch.dict(PETS["capacitor_totem"]["specials"]["discharge"], {"remove_effects": []}):
        _match, _shaman, rogue, act = _charged_totem("rogue", True)
        act(_DEF_PASS, _DEF_PASS)
        assert _has_effect(rogue, "capacitor_totem_stun") and _has_effect(rogue, "stealth")
    return True


def _pet_turn(first: tuple, second: tuple, swap: bool, action: str = _DEF_PASS) -> tuple[Any, Any, Any]:
    """One turn between two (class, pet, HP left) sides, where the first one may act. ``swap`` trades seats."""
    order = -1 if swap else 1
    match = make_match(*(first[0], second[0])[::order], seed=7016)
    champions = _player_states(match)[::order]
    for champion, (_class_id, pet, hp), ability_id in zip(champions, (first, second), (action, _DEF_PASS)):
        champion.res.hp = min(hp, champion.res.hp_max)
        champion.res.mp //= 2
        _add_pet(champion, "pet", pet)
        assert resolver.submit_action(match, champion.sid, {"ability_id": ability_id})
    with patch.object(PET_AI, "hit_chance", return_value=100), patch.object(resolver, "hit_chance", return_value=100):
        assert resolver.resolve_turn(match)
    return match, *champions


def scenario_pets_can_kill_both_champions() -> bool:
    for swap in (False, True):
        # Pets act at the same time, so both champions can fall to them.
        sides = (("warlock", "imp", 1), ("hunter", "frostsaber", 1), ("priest", "shadowfiend", 1))
        for first in sides:
            for second in sides:
                match, *champions = _pet_turn(first, second, swap)
                case = f"{first} against {second}, swap={swap}: {match.log}"
                assert match.phase == "ended" and match.winner is None, case
                assert match.log[-1] == "Double KO. No winner.", case
                assert all(champion.res.hp <= 0 for champion in champions), case
                assert all(match.combat_totals[champion.sid]["damage"] > 0 for champion in champions), case

        # Every pet of a champion who falls still acts.
        match, warlock, hunter = _pet_turn(("warlock", "imp", 60), ("hunter", "frostsaber", 1), swap)
        assert match.winner == warlock.sid and hunter.res.hp <= 0 and warlock.res.hp < 60, match.log
        match, warlock, shaman = _pet_turn(("warlock", "imp", 60), ("shaman", "mana_tide_totem", 1), swap)
        assert match.winner == warlock.sid and shaman.res.hp <= 0, match.log
        assert any("from Mana Tide Totem" in line for line in match.log), match.log

        # Only the HP left at the end of the turn counts, so a serpent's healing
        # can still save its Hunter.
        with patch.dict(PETS["emerald_serpent"], {"special_chance": 1.0}):
            match, _warlock, hunter = _pet_turn(("warlock", "imp", 60), ("hunter", "emerald_serpent", 3), swap)
        assert match.phase == "combat" and hunter.res.hp > 0, match.log

        # Once an attack has felled a champion, no pet acts.
        match, hunter, warlock = _pet_turn(("hunter", "frostsaber", 60), ("warlock", "imp", 1), swap, "arcane_shot")
        assert match.winner == hunter.sid and hunter.res.hp == 60, match.log
        assert not any("Imp" in line or "Frostsaber" in line for line in match.log), match.log
    return True


def scenario_pet_healing_lands_after_every_attack() -> bool:
    with patch.dict(PETS["emerald_serpent"], {"special_chance": 1.0}):
        for swap in (False, True):
            for enemy_side in (("warlock", "imp", 60), ("priest", "shadowfiend", 60), ("hunter", "emerald_serpent", 999)):
                match, *champions = _pet_turn(("hunter", "emerald_serpent", 999), enemy_side, swap)
                case = f"{enemy_side}, swap={swap}: {match.log}"
                dealt = {champion.sid: match.combat_totals[champion.sid]["damage"] for champion in champions}
                healed = []
                for champion, enemy in zip(champions, champions[::-1]):
                    if champion.pets["pet"].template_id != "emerald_serpent":
                        continue
                    # At full health, the serpent gives back what the enemy's pet
                    # just took, up to half of what its own breath dealt.
                    heal = dealt[champion.sid] // 2
                    gained = min(heal, dealt[enemy.sid])
                    assert gained > 0 and champion.res.hp == champion.res.hp_max - dealt[enemy.sid] + gained, case
                    totals = match.combat_totals[champion.sid]
                    assert (totals["pet_healing"], totals["pet_overhealing"]) == (gained, 2 * heal - gained), case
                    healed.append(f"Emerald Serpent restores 0 HP to itself and {gained} HP to {participant_ref(champion.sid)}.")
                # Player 1's healing shows first, below every attack.
                assert _turn_lines(match, 1)[-len(healed):] == (healed[::-1] if swap else healed), case
    return True


def scenario_charged_pet_special_is_data_driven() -> bool:
    # Any pet or boss add can charge an effect against the enemy side from data.
    howl = {
        "timing": "pre_action", "charge_turns": 2, "charge_text": "draws breath", "action_text": "howls",
        "hit_text": "Howl frightens",
        "target": "enemies", "effect_id": "feared", "effect_overrides": {"duration": 1},
    }
    add = {
        "id": "test_add", "template_id": "test_add", "name": "Test Add", "entity_type": "beast",
        "hp": 30, "resources": {"hp": 30}, "stats": {}, "behavior_id": "charge_special",
        "special_id": "howl", "specials": {"howl": howl},
    }

    def events(match: Any) -> list[str]:
        return [
            next((word for word in ("draws breath", "howls", "Howl frightens", "cannot act") if word in line), "")
            for turn in range(1, match.turn + 1)
            for line in _turn_lines(match, turn)
            if "Test Add" in line
        ]

    with patch.dict(PETS, {"test_add": add}):
        match = make_match("warrior", "warrior", seed=7012)
        owner, enemy = (match.state[sid] for sid in match.players)
        _add_pet(owner, "test_add", "test_add")
        run_turns(match, [(_DEF_PASS, "basic_attack")] * 6)
        assert events(match) == ["draws breath", "draws breath", "howls", "Howl frightens"] * 2, "One charge per turn, then repeat"
        for turn, denied in ((1, False), (2, False), (3, True), (4, False), (5, False), (6, True)):
            assert any("is feared and cannot act" in line for line in _turn_lines(match, turn)) is denied
        assert owner.pets["test_add"].hp == 30, "Only consumes_self uses up the pet"

        # Crowd control holds the charge unless the data says otherwise.
        for ignores_control, expected in (
            (False, ["draws breath", "cannot act", "draws breath", "howls", "Howl frightens"]),
            (True, ["draws breath", "draws breath", "howls", "Howl frightens", "draws breath"]),
        ):
            howl["allow_while_crowd_control"] = ignores_control
            match = make_match("warrior", "warrior", seed=7012)
            owner = match.state[match.players[0]]
            _add_pet(owner, "test_add", "test_add")
            submit_turn(match, _DEF_PASS, _DEF_PASS)
            effects.apply_effect_by_id(owner.pets["test_add"], "feared", overrides={"duration": 1})
            run_turns(match, [(_DEF_PASS, _DEF_PASS)] * 3)
            assert events(match) == expected, f"{ignores_control}: {events(match)}"

        # Charging and firing never roll, so they cannot shift later results.
        class NoRolls:
            def __getattr__(self, name: str) -> Any:
                raise AssertionError("a charged special must not use RNG")

        for _ in range(3):
            PET_AI.prepare_pet_pre_action_effects(match, NoRolls(), "enemies")
    return True


def scenario_shaman_astral_explosion_no_pet_consumes_absorb() -> bool:
    match = make_match("shaman", "warrior", seed=7006)
    shaman_sid, _ = match.players
    shaman = match.state[shaman_sid]
    shaman.res.hp = max(1, int(shaman.res.hp_max * 0.4))
    submit_turn(match, "astral_shift", _DEF_PASS)
    submit_turn(match, "astral_explosion", _DEF_PASS)
    assert effects.absorb_total(shaman) == 0, "Astral Explosion should consume absorb even when no enemy pets are present"
    return True


def scenario_mindgames_astral_explosion_entity_packets() -> bool:
    def setup(*, with_mindgames: bool):
        match = make_match(
            "shaman",
            "priest",
            p1_items={"armor": "challengers_chestplate"},
            seed=7014,
        )
        shaman_sid, priest_sid = match.players
        shaman = match.state[shaman_sid]
        priest = match.state[priest_sid]
        shaman.res.mp = shaman.res.mp_max
        effects.add_absorb(
            shaman,
            31,
            source_name="Test Absorb",
            effect_id="test_absorb",
        )
        effects.apply_effect_by_id(shaman, "deaths_bargain")
        pets = {
            "a_injured": PetState(
                id="a_injured",
                template_id="test_astral_pet",
                name="Injured Sprite",
                owner_sid=priest_sid,
                hp=4,
                hp_max=50,
                stats={"def": 0, "magic_resist": 0},
                entity_type="beast",
            ),
            "b_full": PetState(
                id="b_full",
                template_id="test_astral_pet",
                name="Full Sprite",
                owner_sid=priest_sid,
                hp=50,
                hp_max=50,
                stats={"def": 0, "magic_resist": 0},
                entity_type="beast",
            ),
            "c_immune": PetState(
                id="c_immune",
                template_id="test_astral_pet",
                name="Immune Sprite",
                owner_sid=priest_sid,
                hp=30,
                hp_max=50,
                stats={"def": 0, "magic_resist": 0},
                entity_type="beast",
            ),
        }
        priest.pets.update(pets)
        effects.apply_effect_by_id(
            pets["c_immune"],
            "divine_shield",
            overrides={"duration": 2},
        )
        if with_mindgames:
            effects.apply_effect_by_id(
                shaman,
                "mindgames",
                overrides={"duration": 2, "source_sid": priest_sid},
            )
        return match, shaman_sid, priest_sid, shaman, priest, pets

    match, shaman_sid, priest_sid, shaman, priest, pets = setup(
        with_mindgames=True
    )
    champion_hp_before = priest.res.hp
    pet_hp_before = {pet_id: pet.hp for pet_id, pet in pets.items()}
    log_start = len(match.log)

    submit_turn(match, "astral_explosion", _DEF_PASS)

    hit_lines = [
        line
        for line in match.log[log_start:]
        if line.startswith("Astral Explosion hits ")
    ]
    assert effects.absorb_total(shaman) == 0, \
        "Mindgames Astral Explosion must consume the complete absorb pool"
    assert effects.has_effect(shaman, "deaths_bargain"), \
        "Astral Explosion must not consume Death's Bargain"
    assert [int(re.search(r"for (\d+) Arcane damage", damage_text(line)[0]).group(1)) for line in hit_lines] == [11, 10, 10], \
        "Astral Explosion must split the exact 31 absorb pool as 11/10/10"
    assert ["Injured Sprite" in line for line in hit_lines] == [True, False, False]
    assert ["Full Sprite" in line for line in hit_lines] == [False, True, False]
    assert ["Immune Sprite" in line for line in hit_lines] == [False, False, True], \
        "Astral Explosion target order must follow sorted snapshotted pet IDs"
    assert pets["a_injured"].hp == pet_hp_before["a_injured"] + 11, \
        "Mindgames must convert the complete 11-point packet, not cap it to the pet's prior 4 HP"
    assert pets["b_full"].hp == pet_hp_before["b_full"], \
        "The full-health pet must gain zero HP"
    assert pets["c_immune"].hp == pet_hp_before["c_immune"], \
        "The immune pet must receive neither damage nor converted healing"
    assert set(priest.pets) == set(pets), \
        "Converted Astral Explosion packets must not defeat or remove pets"
    assert priest.res.hp == champion_hp_before, \
        "Astral Explosion must remain pet-only"
    assert match.combat_totals[shaman_sid]["damage"] == 0, \
        "Converted and immune packets must credit zero Shaman damage"
    assert match.combat_totals[priest_sid]["healing"] == 11
    assert match.combat_totals[priest_sid]["overhealing"] == 10
    converted_lines = [line for line in hit_lines if "Mindgames flips" in line]
    assert len(converted_lines) == 2, \
        "Each non-immune packet must emit exactly one canonical conversion suffix"
    assert f"Mindgames flips 11 Arcane damage into healing; {participant_ref(priest_sid)}'s Injured Sprite restores 11 HP." in damage_text(converted_lines[0])[0]
    assert f"Mindgames flips 10 Arcane damage into healing; {participant_ref(priest_sid)}'s Full Sprite restores 0 HP." in damage_text(converted_lines[1])[0]
    assert not any(
        "Immune Sprite" in line and "Mindgames flips" in line
        for line in hit_lines
    ), "The immune packet must not produce a conversion result"
    assert sum(line.count("Mindgames flips") for line in match.log[log_start:]) == 2, \
        "Astral Explosion must not emit a duplicate bespoke conversion log"

    control, control_shaman_sid, _, control_shaman, control_priest, control_pets = setup(
        with_mindgames=False
    )
    control_champion_hp = control_priest.res.hp
    control_log_start = len(control.log)

    submit_turn(control, "astral_explosion", _DEF_PASS)

    control_hits = [
        line
        for line in control.log[control_log_start:]
        if line.startswith("Astral Explosion hits ")
    ]
    assert effects.absorb_total(control_shaman) == 0
    assert effects.has_effect(control_shaman, "deaths_bargain")
    assert [int(re.search(r"for (\d+) Arcane damage", damage_text(line)[0]).group(1)) for line in control_hits] == [11, 10, 10], \
        "The non-Mindgames control must preserve the exact split, remainder, and full packet logs"
    assert "a_injured" not in control_priest.pets, \
        "The 11-point packet must defeat the 4-HP pet"
    assert sum(line == f"{participant_ref(control_priest.sid)}'s Injured Sprite dies." for line in control.log[control_log_start:]) == 1, \
        "The overkilled pet must be defeated exactly once"
    assert control_pets["b_full"].hp == 40
    assert control_pets["c_immune"].hp == 30, \
        "An immune pet must remain unaffected while other packets resolve"
    assert control_priest.res.hp == control_champion_hp
    assert control.combat_totals[control_shaman_sid]["damage"] == 14, \
        "Damage credit must be 4 overkill-capped HP plus 10 normal HP, excluding immunity"
    assert not any("Mindgames flips" in line for line in control.log[control_log_start:])

    four_pet_match = make_match("shaman", "priest", seed=7015)
    four_shaman_sid, four_priest_sid = four_pet_match.players
    four_shaman = four_pet_match.state[four_shaman_sid]
    four_priest = four_pet_match.state[four_priest_sid]
    effects.add_absorb(
        four_shaman,
        30,
        source_name="Four-Pet Test Absorb",
        effect_id="four_pet_test_absorb",
    )
    for index in range(4):
        pet_id = f"split_pet_{index}"
        four_priest.pets[pet_id] = PetState(
            id=pet_id,
            template_id="test_astral_pet",
            name=f"Split Pet {index}",
            owner_sid=four_priest_sid,
            hp=50,
            hp_max=50,
            stats={"def": 0, "magic_resist": 0},
            entity_type="beast",
        )
    four_log_start = len(four_pet_match.log)
    submit_turn(four_pet_match, "astral_explosion", _DEF_PASS)
    four_hits = [
        int(re.search(r"for (\d+) Arcane damage", damage_text(line)[0]).group(1))
        for line in four_pet_match.log[four_log_start:]
        if line.startswith("Astral Explosion hits ")
    ]
    assert four_hits == [8, 8, 7, 7] and sum(four_hits) == 30, \
        "Four sorted living pets must receive the exact 30 pool as 8/8/7/7"
    return True


def scenario_high_risk_pet_legality_and_protection_pack() -> bool:
    feared_pet_match = make_match("priest", "warrior", seed=8401)
    submit_turn(feared_pet_match, "shadowfiend", _DEF_PASS)
    shadowfiend = next(iter(feared_pet_match.state[feared_pet_match.players[0]].pets.values()))
    effects.apply_effect_by_id(shadowfiend, "feared", overrides={"duration": 1})
    warrior_hp_before = feared_pet_match.state[feared_pet_match.players[1]].res.hp
    submit_turn(feared_pet_match, _DEF_PASS, _DEF_PASS)
    feared_turn = _turn_lines(feared_pet_match, 2)
    assert any("Shadowfiend is feared and cannot act." in line for line in feared_turn), "Feared pets should be denied from basic attacks"
    assert feared_pet_match.state[feared_pet_match.players[1]].res.hp == warrior_hp_before, "Denied feared pet action should not deal damage"

    feared_special_match = make_match("hunter", "warrior", seed=8402)
    submit_turn(feared_special_match, "call_saber", _DEF_PASS)
    hunter = feared_special_match.state[feared_special_match.players[0]]
    saber = _active_pet(hunter, "frostsaber")
    assert saber is not None, "Frostsaber should be active for forced special coverage"
    hunter.pending_pet_command = "special"
    effects.apply_effect_by_id(saber, "feared", overrides={"duration": 1})
    submit_turn(feared_special_match, _DEF_PASS, _DEF_PASS)
    assert any("Frostsaber is feared and cannot act." in line for line in _turn_lines(feared_special_match, 2)), "Feared pets should be denied from specials too"

    frozen_pet_match = make_match("priest", "warrior", seed=8403)
    submit_turn(frozen_pet_match, "shadowfiend", _DEF_PASS)
    frozen_pet = next(iter(frozen_pet_match.state[frozen_pet_match.players[0]].pets.values()))
    effects.apply_effect_by_id(frozen_pet, "ring_of_ice_freeze", overrides={"duration": 1, "source_ability_name": "Ring of Ice"})
    submit_turn(frozen_pet_match, _DEF_PASS, _DEF_PASS)
    assert any("Shadowfiend is frozen and cannot act." in line for line in _turn_lines(frozen_pet_match, 2)), "Frozen/stunned pets should not act"

    for protection_ability, expected_fragment in (("divine_shield", None), ("vanish", "Target is stealthed — Miss!"), ("blink", "Target blinks away"), ("turtle", "Target evades the attack — Miss!")):
        protection_match = make_match("priest", "paladin" if protection_ability == "divine_shield" else ("rogue" if protection_ability == "vanish" else ("mage" if protection_ability == "blink" else "hunter")), seed=8404)
        submit_turn(protection_match, "shadowfiend", protection_ability)
        enemy_hp_before = protection_match.state[protection_match.players[1]].res.hp
        submit_turn(protection_match, _DEF_PASS, _DEF_PASS)
        turn_two_lines = _turn_lines(protection_match, 2)
        if expected_fragment is not None:
            assert any(expected_fragment in line for line in turn_two_lines), f"Pet attacks should respect {protection_ability} target protection/miss rules"
        assert protection_match.state[protection_match.players[1]].res.hp == enemy_hp_before, f"Pet attacks should not damage targets protected by {protection_ability}"
    return True


def scenario_step2_pet_legality_and_protection_contracts() -> bool:
    feared = make_match("priest", "warrior", seed=8631)
    submit_turn(feared, "shadowfiend", _DEF_PASS)
    fiend = next(iter(feared.state[feared.players[0]].pets.values()))
    effects.apply_effect_by_id(fiend, "feared", overrides={"duration": 1})
    hp_before = feared.state[feared.players[1]].res.hp
    submit_turn(feared, _DEF_PASS, _DEF_PASS)
    assert any("Shadowfiend is feared and cannot act." in line for line in _turn_lines(feared, 2)), "Feared pets should be unable to act"
    assert feared.state[feared.players[1]].res.hp == hp_before, "Feared pets should not deal damage"

    frozen = make_match("priest", "warrior", seed=8632)
    submit_turn(frozen, "shadowfiend", _DEF_PASS)
    frozen_fiend = next(iter(frozen.state[frozen.players[0]].pets.values()))
    effects.apply_effect_by_id(frozen_fiend, "ring_of_ice_freeze", overrides={"duration": 1, "source_ability_name": "Ring of Ice"})
    submit_turn(frozen, _DEF_PASS, _DEF_PASS)
    assert any("Shadowfiend is frozen and cannot act." in line for line in _turn_lines(frozen, 2)), "Frozen/stunned pets should be unable to act"

    stealth_match = make_match("priest", "rogue", seed=8633)
    submit_turn(stealth_match, "shadowfiend", "vanish")
    hp_before = stealth_match.state[stealth_match.players[1]].res.hp
    submit_turn(stealth_match, _DEF_PASS, _DEF_PASS)
    stealth_turn = _turn_lines(stealth_match, 2)
    assert any("Shadowfiend melees the target." in line and "Target is stealthed — Miss!" in line for line in stealth_turn), "Pet melee should respect stealth miss behavior"
    assert stealth_match.state[stealth_match.players[1]].res.hp == hp_before, "Pet melee should not damage stealthed targets"

    blink_match = make_match("priest", "mage", seed=8634)
    submit_turn(blink_match, "shadowfiend", "blink")
    hp_before = blink_match.state[blink_match.players[1]].res.hp
    submit_turn(blink_match, _DEF_PASS, _DEF_PASS)
    blink_turn = _turn_lines(blink_match, 2)
    assert any("Shadowfiend melees the target." in line and "Target blinks away — Miss." in line for line in blink_turn), "Pet melee should respect blink-like miss behavior"
    assert blink_match.state[blink_match.players[1]].res.hp == hp_before, "Pet melee should not damage blink-protected targets"

    turtle_match = make_match("priest", "hunter", seed=8635)
    submit_turn(turtle_match, "shadowfiend", "turtle")
    hp_before = turtle_match.state[turtle_match.players[1]].res.hp
    submit_turn(turtle_match, _DEF_PASS, _DEF_PASS)
    turtle_turn = _turn_lines(turtle_match, 2)
    assert any("Shadowfiend melees the target." in line and "Target evades the attack — Miss!" in line for line in turtle_turn), "Pet melee should respect Aspect of the Turtle protection"
    assert turtle_match.state[turtle_match.players[1]].res.hp == hp_before, "Pet melee should not damage Turtle-protected targets"

    summon_spell_path = make_match("mage", "warlock", seed=8636)
    submit_turn(summon_spell_path, "blink", "summon_imp")
    turn_one = _turn_lines(summon_spell_path, 1)
    assert any("Imp casts Firebolt" in line and "Target blinks away — Miss." in line for line in turn_one), "Newly summoned pets should immediately respect current target protection state"
    return True


def scenario_phase0_pet_legality_and_protection_contract_lock() -> bool:
    feared_pet = make_match("priest", "warrior", seed=9041)
    submit_turn(feared_pet, "shadowfiend", _DEF_PASS)
    fiend = next(iter(feared_pet.state[feared_pet.players[0]].pets.values()))
    effects.apply_effect_by_id(fiend, "feared", overrides={"duration": 1})
    hp_before = feared_pet.state[feared_pet.players[1]].res.hp
    submit_turn(feared_pet, _DEF_PASS, _DEF_PASS)
    assert any("Shadowfiend is feared and cannot act." in line for line in _turn_lines(feared_pet, 2)), "Feared pet should be denied from acting"
    assert feared_pet.state[feared_pet.players[1]].res.hp == hp_before, "Denied feared pet action should not deal damage"

    melee_protect = make_match("priest", "hunter", seed=9042)
    submit_turn(melee_protect, "shadowfiend", "turtle")
    hp_before = melee_protect.state[melee_protect.players[1]].res.hp
    submit_turn(melee_protect, _DEF_PASS, _DEF_PASS)
    melee_turn = _turn_lines(melee_protect, 2)
    assert any("Shadowfiend melees the target." in line and "Target evades the attack — Miss!" in line for line in melee_turn), "Pet melee path should respect Turtle protection"
    assert melee_protect.state[melee_protect.players[1]].res.hp == hp_before, "Pet melee should not bypass Turtle protection"

    spell_protect = make_match("hunter", "warlock", seed=9043)
    submit_turn(spell_protect, "turtle", "summon_imp")
    spell_turn = _turn_lines(spell_protect, 1)
    assert any("Imp casts Firebolt" in line and "Target evades the attack — Miss!" in line for line in spell_turn), "Pet spell path should respect Turtle protection immediately"

    summon_immediate = make_match("mage", "warlock", seed=9044)
    submit_turn(summon_immediate, "blink", "summon_imp")
    assert any("Imp casts Firebolt" in line and "Target blinks away — Miss." in line for line in _turn_lines(summon_immediate, 1)), "Newly summoned pet should immediately respect current target protections"
    return True


def scenario_pet_hot_tick_credits_owner_pet_healing_bucket() -> bool:
    """Pet HoT/regen ticks are pet-produced healing: they land once in the
    owner's pet_healing/pet_overhealing buckets and never in player healing.
    """
    match = make_match("hunter", "warrior", seed=9301)
    hunter_sid, _ = match.players
    hunter = match.state[hunter_sid]
    submit_turn(match, "call_saber", _DEF_PASS)
    saber = _active_pet(hunter, "frostsaber")
    assert saber is not None, "Setup: Frostsaber should be active"
    saber.hp = saber.hp_max - 2
    saber.effects.append({"id": "mend_pet_test", "name": "Mend Pet", "category": "hot", "regen": {"hp": 6}, "duration": 3})
    totals_before = dict(match.combat_totals[hunter_sid])

    submit_turn(match, _DEF_PASS, _DEF_PASS)

    totals = match.combat_totals[hunter_sid]
    assert saber.hp == saber.hp_max, "The 6-HP tick should cap the pet at hp_max"
    assert any("Frostsaber recovers 2 HP from Mend Pet." in line for line in _turn_lines(match, 2)), "The pet HoT log must report the actual gained 2 HP"
    assert totals["pet_healing"] == totals_before["pet_healing"] + 2, "Pet HoT healing must credit pet_healing exactly once"
    assert totals["pet_overhealing"] == totals_before["pet_overhealing"] + 4, "The requested regen lost to the pet's hp_max cap must land in pet_overhealing"
    assert totals["healing"] == totals_before["healing"], "Pet HoT healing must not roll into the owner's regular healing"
    assert totals["overhealing"] == totals_before["overhealing"], "Pet overhealing must stay separate from player overhealing"

    # The pet bucket must reach the client-facing snapshot on both sides.
    owner_view = SOCKETS.snapshot_for(match, hunter_sid)
    assert owner_view["friendly_total_pet_healing"] == totals["pet_healing"], "The owner's snapshot must expose pet_healing as its own statistic"
    assert owner_view["friendly_total_healing"] == totals["healing"], "The snapshot must not fold pet healing into regular healing"
    enemy_view = SOCKETS.snapshot_for(match, match.players[1])
    assert enemy_view["enemy_total_pet_healing"] == totals["pet_healing"], "The opponent's snapshot must see the owner's pet healing as Enemy pet healing"
    return True


def scenario_pet_attack_logs_on_miss_and_immune_consistently() -> bool:
    original_boar_chance = PETS["barrens_boar"]["special_chance"]
    original_saber_chance = PETS["frostsaber"]["special_chance"]
    original_serpent_chance = PETS["emerald_serpent"]["special_chance"]
    PETS["barrens_boar"]["special_chance"] = 0.0
    PETS["frostsaber"]["special_chance"] = 0.0
    PETS["emerald_serpent"]["special_chance"] = 0.0
    try:
        boar_immune = make_match("hunter", "mage", seed=9061)
        submit_turn(boar_immune, "call_boar", "iceblock")
        submit_turn(boar_immune, _DEF_PASS, _DEF_PASS)
        boar_immune_turn = _turn_lines(boar_immune, 2)
        assert any("Barrens Boar melees the target. Immune due to Ice Block!" in line for line in boar_immune_turn)

        boar_miss = make_match("hunter", "rogue", seed=9062)
        submit_turn(boar_miss, "call_boar", "vanish")
        submit_turn(boar_miss, _DEF_PASS, _DEF_PASS)
        assert any("Barrens Boar melees the target." in line and "Target is stealthed — Miss!" in line for line in _turn_lines(boar_miss, 2)), "Barrens Boar should keep action text on miss outcomes"

        saber_immune = make_match("hunter", "mage", seed=9063)
        submit_turn(saber_immune, "call_saber", "iceblock")
        hunter = saber_immune.state[saber_immune.players[0]]
        saber = _active_pet(hunter, "frostsaber")
        assert saber is not None, "Frostsaber should be active for forced-special immunity logging"
        saber.energy = 20
        hunter.pending_pet_command = "special"
        submit_turn(saber_immune, _DEF_PASS, _DEF_PASS)
        assert any("Frostsaber bites the target. Immune due to Ice Block!" in line for line in _turn_lines(saber_immune, 2))

        serpent_immune = make_match("hunter", "rogue", seed=9064)
        effects.remove_effect(serpent_immune.state[serpent_immune.players[1]], "stealth")
        submit_turn(serpent_immune, "call_serpent", "cloak")
        serpent_owner = serpent_immune.state[serpent_immune.players[0]]
        serpent = _active_pet(serpent_owner, "emerald_serpent")
        assert serpent is not None, "Emerald Serpent should be active for forced-special immunity logging"
        serpent_owner.pending_pet_command = "special"
        submit_turn(serpent_immune, _DEF_PASS, _DEF_PASS)
        assert any("Emerald Serpent breathes lightning. Immune due to Cloak of Shadows!" in line
                   for line in _turn_lines(serpent_immune, 2))

        fiend_immune = make_match("priest", "paladin", seed=9065)
        submit_turn(fiend_immune, "shadowfiend", "divine_shield")
        submit_turn(fiend_immune, _DEF_PASS, _DEF_PASS)
        assert any("Shadowfiend melees the target. Immune due to Divine Shield!" in line for line in _turn_lines(fiend_immune, 2))

        imp_miss = make_match("mage", "warlock", seed=9066)
        submit_turn(imp_miss, "blink", "summon_imp")
        assert any("Imp casts Firebolt" in line and "Target blinks away — Miss." in line for line in _turn_lines(imp_miss, 1)), "Imp should keep casting action logs on miss outcomes"
    finally:
        PETS["barrens_boar"]["special_chance"] = original_boar_chance
        PETS["frostsaber"]["special_chance"] = original_saber_chance
        PETS["emerald_serpent"]["special_chance"] = original_serpent_chance
    return True


def scenario_pets_see_live_stealth() -> bool:
    """A pet goes by the stealth there is when it acts, whoever is player 1 and whatever gave or ended it."""
    attackers = {
        key: data for key, data in PETS.items() if data["behavior_id"] in (
            "imp_firebolt", "shadowfiend_melee_mana", "hunter_basic_plus_special")
    }
    assert len(attackers) >= 7
    hidden = "Target is stealthed — Miss!"
    for template_id in attackers:
        for seat in (1, -1):
            for command in (None, "special"):
                for sneak, hide, strike in (("rogue", "vanish", "basic_attack"), ("druid", "prowl", "claw")):
                    for action, opposing, found in (
                        (_DEF_PASS, _DEF_PASS, False),  # still hidden
                        (strike, _DEF_PASS, True),  # left stealth by attacking
                        (_DEF_PASS, "dragon_roar", True),  # pulled out of it by damage
                        (hide, _DEF_PASS, False),  # hides on this very turn
                    ):
                        match = make_match(*("warrior", sneak)[::seat], seed=123)
                        owner, enemy = _player_states(match)[::seat]
                        for player in (owner, enemy):
                            player.res.hp = player.res.hp_max = 500
                        owner.res.rage = 100
                        if sneak == "druid":
                            effects.apply_form(enemy, "cat_form")
                        effects.remove_stealth(enemy)
                        if action != hide:
                            effects.apply_effect_by_id(enemy, "stealth")
                        _add_pet(owner, "pet", template_id)
                        owner.pending_pet_command = command
                        with patch.object(PET_AI, "hit_chance", lambda *_: 100), patch.object(resolver, "hit_chance", lambda *_: 100):
                            submit_turn(match, *(opposing, action)[::seat])
                        lines = [line for line in _turn_lines(match, 1) if line.startswith(f"{participant_ref(owner.sid)}'s {PETS[template_id]['name']}")]
                        case = (template_id, seat, command, sneak, action, opposing, _turn_lines(match, 1))
                        assert effects.is_stealthed(enemy) is not found, case
                        if command == "special" and template_id == "barrens_boar":
                            continue  # It guards instead of attacking.
                        assert lines and any(hidden in line for line in lines) is not found, case
    return True
