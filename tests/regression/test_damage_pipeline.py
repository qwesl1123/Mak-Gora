"""Damage pipeline regression scenarios (mitigation, absorbs, item procs, resolution stages, source-kind/subschool plumbing).

Moved verbatim from tests/regression_suite.py; registered in
tests/regression/registry.py, which preserves the original run order.
"""
from __future__ import annotations

import random
import re
from unittest.mock import patch

from harness import (
    ABILITIES,
    CLASSES,
    EFFECT_TEMPLATES,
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
    state_extract,
    submit_turn,
)
from games.duel.engine.combat_log import damage_text, participant_ref

from games.duel.engine.damage_types import (
    SUBSCHOOL_RESISTANCE_STAT_BY_SUBSCHOOL,
    subschool_resistance_stat,
)

from .helpers import (
    _DEF_PASS,
    _add_pet,
    _guard_with_boar,
    _pet_took_damage_or_died,
    _active_pet,
    _expected_mitigated,
    _ready_cast,
)

from .test_classes_abilities import (
    scenario_shield_of_vengeance_explosion_flushes_stealth_break_log,
)
from .test_dots_hots import (
    scenario_agony_ramp_progression_restored,
)
from .test_pets import (
    scenario_hunter_boar_redirect_same_turn_brace,
    scenario_pet_specials_are_blocked_while_pet_is_ccd,
)
from .test_resources import (
    scenario_recover_log_shows_only_nonzero_resources_and_uses_mana_wording,
)


def scenario_healing_resolves_from_negative_hp_before_winner_check() -> bool:
    match = make_match("priest", "warrior", seed=123)
    priest_sid, warrior_sid = match.players
    priest = match.state[priest_sid]
    warrior = match.state[warrior_sid]

    priest.res.hp = -6
    # Zero mitigation so the fixed 12-damage tick (and its 100% lifesteal)
    # lands exactly and the negative-HP arithmetic can be pinned precisely.
    warrior.stats["def"] = 0
    warrior.stats["magic_resist"] = 0
    effects.apply_effect_by_id(
        warrior,
        "devouring_plague",
        overrides={"duration": 2, "tick_damage": 12, "source_sid": priest_sid, "lifesteal_pct": 1.0},
    )
    warrior_before = warrior.res.hp

    submit_turn(match, _DEF_PASS, _DEF_PASS)

    assert warrior_before - warrior.res.hp == 12, "Setup: the unmitigated tick should deal exactly 12 HP damage"
    assert priest.res.hp == 6, "Healing must apply to the actual negative HP value (-6 + 12 = 6), never lower-clamping transient negative HP to zero first"
    assert priest.res.hp > 0, "DoT lifesteal should revive a source from negative HP in the same turn"
    assert match.phase != "ended", "Winner finalization should happen after same-turn healing/lifesteal resolves"
    assert any("heals 12 HP from Devouring Plague." in line for line in match.log), "Lifesteal log should report the actual healed amount"
    return True


def scenario_partial_healing_keeps_hp_negative_until_winner_check() -> bool:
    """Healing smaller than the HP deficit leaves the champion negative.

    The harness submit_turn() invariant assumes non-negative end-of-turn HP,
    so this lethal-outcome contract drives the same public submit/resolve flow
    directly.
    """
    match = make_match("priest", "warrior", seed=124)
    priest_sid, warrior_sid = match.players
    priest = match.state[priest_sid]
    warrior = match.state[warrior_sid]

    priest.res.hp = -10
    # Zero mitigation so the fixed 4-damage tick (and its 100% lifesteal) lands exactly.
    warrior.stats["def"] = 0
    warrior.stats["magic_resist"] = 0
    effects.apply_effect_by_id(
        warrior,
        "devouring_plague",
        overrides={"duration": 2, "tick_damage": 4, "source_sid": priest_sid, "lifesteal_pct": 1.0},
    )
    warrior_before = warrior.res.hp
    turn_before = match.turn

    resolver.submit_action(match, priest_sid, {"ability_id": _DEF_PASS})
    resolver.submit_action(match, warrior_sid, {"ability_id": _DEF_PASS})
    resolver.resolve_turn(match)

    assert match.turn == turn_before + 1, "Turn should resolve exactly once"
    assert warrior_before - warrior.res.hp == 4, "Setup: the unmitigated tick should deal exactly 4 HP damage"
    assert priest.res.hp == -6, "Healing must apply to the actual negative HP value (-10 + 4 = -6), not to a zero-clamped value"
    assert match.phase == "ended" and match.winner == warrior_sid, "A champion still below zero after all healing resolves must lose at the final winner check"
    return True


def scenario_action_time_healing_applies_before_direct_damage() -> bool:
    """Both champions' action-time healing completes before direct damage lands.

    Near-cap healing makes the order observable: the heal caps at hp_max first
    (crediting only the 5 HP that fit), then the enemy's direct damage applies
    to the capped value. Deferring the heal until after direct damage would
    credit more than 5 and leave a different final HP.
    """
    match = make_match("warrior", "paladin", seed=6509)
    warrior_sid, paladin_sid = match.players
    paladin = match.state[paladin_sid]
    assert int(paladin.stats.get("int", 0) * 2.0) > 5, "Setup: requested Holy Light healing must exceed the missing 5 HP"
    paladin.res.hp = paladin.res.hp_max - 5

    submit_turn(match, "basic_attack", "holy_light")

    dealt = int(match.combat_totals.get(warrior_sid, {}).get("damage", 0) or 0)
    assert dealt > 0, "Setup: the seeded Basic Attack must land for the ordering pin"
    assert match.combat_totals[paladin_sid]["healing"] == 5, "Action-time healing must see pre-damage HP: the near-cap heal credits only the 5 HP that fits"
    assert paladin.res.hp == paladin.res.hp_max - dealt, "Direct damage must apply to the already-healed (capped) HP value"
    turn_lines = _turn_lines(match, 1)
    warrior_idx = next(i for i, line in enumerate(turn_lines) if "cast Basic Attack" in line)
    heal_idx = next(i for i, line in enumerate(turn_lines) if "Holy Light restores 5 HP." in line)
    # Log order is presentation order (p1 action line first), not application
    # order; healing still applies before either side's direct damage.
    assert warrior_idx < heal_idx, "Current action log presentation order (p1 line before p2 line) should remain stable"
    return True


def scenario_absorb_layering() -> bool:
    match = make_match("priest", "warrior", seed=123)
    priest = match.state[match.players[0]]
    effects.apply_effect_by_id(priest, "power_word_shield", overrides={"duration": 5})
    effects.add_absorb(priest, 30, source_name="Power Word: Shield", effect_id="power_word_shield")
    effects.apply_effect_by_id(priest, "ice_barrier", overrides={"duration": 5})
    effects.add_absorb(priest, 20, source_name="Ice Barrier", effect_id="ice_barrier")

    total_before = effects.absorb_total(priest)
    remaining, absorbed, _ = effects.consume_absorbs(priest, 10)
    assert remaining == 0 and absorbed == 10
    total_after_damage = effects.absorb_total(priest)
    assert total_after_damage == total_before - 10

    before_keys = sorted(priest.res.absorbs.keys())
    effects.remove_effect(priest, "ice_barrier")
    after_keys = sorted(priest.res.absorbs.keys())
    assert before_keys != after_keys, "Expected one absorb layer to be removed"
    assert "ice_barrier" not in priest.res.absorbs
    assert "power_word_shield" in priest.res.absorbs
    assert effects.absorb_total(priest) == total_after_damage - 10
    return True


def scenario_champion_and_pet_hit_chance():
    evasion = {
        "warrior": 1, "mage": 2, "rogue": 4, "druid": 2, "warlock": 1,
        "paladin": 1, "priest": 1, "hunter": 2, "shaman": 1, "death_knight": 0,
    }
    for defender, eva in evasion.items():
        assert CLASSES[defender]["base_stats"]["eva"] == eva, defender
        for attacker in CLASSES.values():
            acc = attacker["base_stats"]["acc"]
            assert resolver.hit_chance(acc, eva) == max(15, min(95, acc - eva))
    assert resolver.hit_chance(50, 40) == 15
    assert resolver.hit_chance(100, 4) == 95

    # A roll at the threshold lands. One above it misses, including after
    # equipment or a shift changes the stats used by the real combatants.
    crystal = {"trinket": "unstable_arcanocrystal"}
    for seat in (1, -1):
        for pet, gear, form, threshold in (
            (False, None, None, 86),     # Warrior vs Rogue
            (False, crystal, None, 89),
            (True, None, None, 94),      # Imp vs Rogue
            (False, None, "cat", 86),
            (False, None, "bear", 90),
            (True, None, "bear", 95),
        ):
            for value in (threshold, threshold + 1):
                classes = ("warlock" if pet else "warrior", "druid" if form else "rogue")
                match = make_match(*classes[::seat], *(gear, None)[::seat])
                actor, defender = _player_states(match)[::seat]
                if form:
                    submit_turn(match, *(_DEF_PASS, form)[::seat])
                else:
                    effects.remove_stealth(defender)
                if pet:
                    _add_pet(actor, "imp")
                with patch.object(random.Random, "randint", side_effect=lambda lo, hi: value if hi == 100 else hi):
                    submit_turn(match, *(_DEF_PASS if pet else "basic_attack", _DEF_PASS)[::seat])
                lines = _turn_lines(match, match.turn)
                assert (defender.res.hp < defender.res.hp_max) == (value == threshold), lines
                assert any("Miss!" in line for line in lines) == (value > threshold), lines


def scenario_area_accuracy_and_forced_misses():
    for seat in (1, -1):
        for cast, spoiled, dodge, champion_hit, pet_hit in (
            ("basic_attack", None, None, False, False),
            ("multi_shot", None, None, True, True),
            ("multi_shot", "earth_shock", None, True, True),
            ("multi_shot", "typhoon_disoriented", None, False, False),
            ("multi_shot", None, "blink", False, True),
            ("multi_shot", None, "iceblock", False, True),
        ):
            match = make_match(*("hunter", "mage")[::seat])
            hunter, mage = _player_states(match)[::seat]
            _add_pet(mage, "pet", "barrens_boar")
            pet = mage.pets["pet"]
            if spoiled:
                effects.apply_effect_by_id(hunter, spoiled, overrides={"duration": 1})
            # Even a roll of 1 cannot pass this ordinary accuracy check.
            with patch.object(resolver, "hit_chance", return_value=0):
                submit_turn(match, *(cast, dodge or _DEF_PASS)[::seat])
            lines = _turn_lines(match, 1)
            assert (mage.res.hp < mage.res.hp_max) == champion_hit, lines
            assert (pet.hp < pet.hp_max) == pet_hit, lines
            if cast == "basic_attack":
                assert any("Miss!" in line for line in lines), lines


def scenario_outgoing_before_recipient_mitigation():
    # Raw 20 becomes 24, then 20 against 8 DEF. Rounding before Wrath gives 19.
    for seat in (1, -1):
        for route in ("direct", "guard", "area"):
            match = make_match(*("hunter", "hunter")[::seat])
            caster, target = _player_states(match)[::seat]
            caster.stats.update(crit=0, atk=13 if route == "area" else 80)
            effects.apply_effect_by_id(caster, "avenging_wrath")
            target.stats["def"] = 100 if route == "guard" else 8
            if route != "direct":
                guard = _guard_with_boar(target)
                guard.stats["def"] = 8
            cast = "multi_shot" if route == "area" else "basic_attack"
            with patch.object(resolver, "roll", return_value=4), patch.object(resolver, "hit_chance", return_value=100):
                submit_turn(match, *(cast, _DEF_PASS)[::seat])
            assert target.res.hp_max - target.res.hp == (0 if route == "guard" else 20), route
            if route != "direct":
                assert guard.hp_max - guard.hp == 20, route
            assert match.combat_totals[caster.sid]["damage"] == (40 if route == "area" else 20)


def scenario_aoe_resolves_targets_independently() -> bool:
    # Champion mitigation should not pre-reduce the AoE packet used for pet resolution.
    mitigation = make_match("hunter", "warlock", seed=4242)
    hunter_sid, warlock_sid = mitigation.players
    warlock = mitigation.state[warlock_sid]
    warlock.stats["def"] = 120
    _add_pet(warlock, "a_imp")
    _add_pet(warlock, "b_imp")
    # Keep the HP cap above even a critical hit so we measure mitigation.
    for pet in warlock.pets.values():
        pet.hp = pet.hp_max = 50
    imp_ids = sorted(warlock.pets.keys())
    champion_hp_before = warlock.res.hp
    pet_hp_before = {pid: warlock.pets[pid].hp for pid in imp_ids}

    submit_turn(mitigation, "multi_shot", _DEF_PASS)

    champion_delta = champion_hp_before - warlock.res.hp
    pet_deltas = {pid: pet_hp_before[pid] - (mitigation.state[warlock_sid].pets[pid].hp if pid in mitigation.state[warlock_sid].pets else 0) for pid in imp_ids}
    assert champion_delta > 0, "AoE should still resolve and damage the enemy champion"
    assert pet_deltas and all(delta > champion_delta for delta in pet_deltas.values()), "Pet AoE damage should resolve from the AoE packet with each pet's own mitigation"
    turn_lines = _turn_lines(mitigation, mitigation.turn)
    champion_log_index = next(i for i, line in enumerate(turn_lines) if "cast Multi-Shot" in line and "Deals" in line)
    pet_log_indices = [i for i, line in enumerate(turn_lines) if "Multi-Shot hits" in line and "Imp" in line]
    assert pet_log_indices and champion_log_index < pet_log_indices[0], "AoE logs should remain champion first, then pets"
    assert len(pet_log_indices) == len(imp_ids), "AoE should apply exactly once to each active pet"

    # A pet/totem immunity should not short-circuit champion resolution or other pet targets.
    pet_immune = make_match("hunter", "warlock", seed=4343)
    _, warlock_sid = pet_immune.players
    warlock = pet_immune.state[warlock_sid]
    _add_pet(warlock, "a_imp")
    _add_pet(warlock, "b_imp")
    immune_pet = warlock.pets["a_imp"]
    effects.apply_effect_by_id(immune_pet, "iceblock", overrides={"duration": 1})
    champion_hp_before = warlock.res.hp
    immune_hp_before = immune_pet.hp
    vulnerable_hp_before = warlock.pets["b_imp"].hp

    submit_turn(pet_immune, "multi_shot", _DEF_PASS)

    assert warlock.res.hp < champion_hp_before, "Pet immunity must not block champion AoE damage"
    assert warlock.pets["a_imp"].hp == immune_hp_before, "The immune pet should resolve independently and take no AoE damage"
    assert _pet_took_damage_or_died(warlock, "b_imp", vulnerable_hp_before), "Another pet should still take AoE damage when one pet is immune"
    assert sum(1 for line in _turn_lines(pet_immune, pet_immune.turn) if "Multi-Shot hits" in line and "Imp" in line) == 1, "Only the non-immune pet should emit a damage hit log"
    return True


def scenario_winner_summary_logs_after_pet_phase_and_end_of_turn_resolution() -> bool:
    match = make_match("hunter", "warlock", seed=123)
    hunter_sid, warlock_sid = match.players
    hunter = match.state[hunter_sid]
    warlock = match.state[warlock_sid]

    submit_turn(match, "call_serpent", _DEF_PASS)
    hunter_pet_turn = _turn_lines(match, 1)
    assert any("Emerald Serpent" in line for line in hunter_pet_turn), "Setup turn should summon a hunter pet"
    assert match.phase != "ended", "Setup turn should keep the duel active for ordering coverage"
    warlock.res.hp = warlock.res.hp_max

    warlock.res.hp = 5
    submit_turn(match, _DEF_PASS, _DEF_PASS)

    latest_turn = _turn_lines(match, 2)
    pet_attack_idx = next((i for i, line in enumerate(latest_turn) if "Emerald Serpent" in line and ("melees the target" in line or "breathes lightning" in line)), -1)
    summary_idx = next((i for i, line in enumerate(latest_turn) if line.startswith("Post-Combat Summary|")), -1)
    winner_idx = next((i for i, line in enumerate(latest_turn) if "wins the duel." in line), -1)
    assert pet_attack_idx != -1, "Pet phase should execute before the duel concludes"
    assert summary_idx != -1 and winner_idx != -1, "Summary and winner logs should be present on lethal turns"
    assert pet_attack_idx < summary_idx < winner_idx, "Pet phase should complete before summary/winner output"
    return True


def scenario_phase_c_pass1_early_resolution_stages_are_preserved() -> bool:
    # pre_action_state: stealth-at-start still causes same-turn stun attempts to miss.
    stealth_match = make_match("rogue", "paladin", seed=606)
    submit_turn(stealth_match, "vanish", "hammer_of_justice")
    rogue = stealth_match.state[stealth_match.players[0]]
    assert _has_effect(rogue, "stealth"), "Vanish stealth should remain when same-turn stun targets stealth-at-start"
    assert not _has_effect(rogue, "stunned"), "Stealth snapshot should keep same-turn stun from landing"

    # action_selection_modifiers: cooldown / resource / proc / form / circle checks unchanged.
    cooldown_match = make_match("paladin", "warrior", seed=607)
    submit_turn(cooldown_match, "lay_on_hands", _DEF_PASS)
    submit_turn(cooldown_match, "lay_on_hands", _DEF_PASS)
    cooldown_turn = cooldown_match.log[cooldown_match.log.index("Turn 2") + 1:]
    assert any("tried to use Lay on Hands but it is on cooldown." in line for line in cooldown_turn), "Cooldown-gated ability should fail with existing log"

    resource_match = make_match("druid", "warrior", seed=608)
    submit_turn(resource_match, "bear", _DEF_PASS)
    submit_turn(resource_match, "frenzied_regeneration", _DEF_PASS)
    resource_turn = resource_match.log[resource_match.log.index("Turn 2") + 1:]
    expected_resource_log = f"{participant_ref(resource_match.players[0])} tried to use Frenzied Regeneration but didn't have enough rage"
    assert any(line == expected_resource_log for line in resource_turn), "Resource-gated ability should include actor, ability name, and missing resource"

    proc_match = make_match("mage", "warrior", seed=609)
    submit_turn(proc_match, "pyroblast", _DEF_PASS)
    proc_turn = proc_match.log[proc_match.log.index("Turn 1") + 1:]
    assert any("Pyroblast requires Hot Streak." in line for line in proc_turn), "Proc-gated ability should preserve requires-effect log"

    form_match = make_match("druid", "warrior", seed=610)
    submit_turn(form_match, "maul", _DEF_PASS)
    form_turn = form_match.log[form_match.log.index("Turn 1") + 1:]
    assert any(f"{participant_ref(form_match.players[0])} tried to use Maul but wasn't in Bear Form." in line for line in form_turn), "Form-gated ability should preserve requires-form behavior with updated wording"

    circle_match = make_match("warlock", "warrior", seed=611)
    submit_turn(circle_match, "teleport", _DEF_PASS)
    circle_turn = circle_match.log[circle_match.log.index("Turn 1") + 1:]
    assert any("Demonic Circle is required." in line for line in circle_turn), "Circle-gated ability should preserve existing log"

    mana_match = make_match("paladin", "warrior", seed=613)
    mana_match.state[mana_match.players[0]].res.mp = 0
    submit_turn(mana_match, "lay_on_hands", _DEF_PASS)
    mana_turn = mana_match.log[mana_match.log.index("Turn 1") + 1:]
    expected_mana_log = f"{participant_ref(mana_match.players[0])} tried to use Lay on Hands but didn't have enough mana"
    assert any(line == expected_mana_log for line in mana_turn), "MP resource failures should display 'mana' in logs"

    # action_denial: feared actors still cannot act; same-turn mutual denial still allows both CC actions.
    fear_match = make_match("warlock", "warrior", seed=612)
    submit_turn(fear_match, "fear", _DEF_PASS)
    submit_turn(fear_match, _DEF_PASS, "basic_attack")
    fear_turn = fear_match.log[fear_match.log.index("Turn 2") + 1:]
    assert any("tries to use Basic Attack but is feared and cannot act." in line for line in fear_turn), "Feared actor should still be denied with existing log"

    mutual_match = make_match("paladin", "rogue", seed=789)
    effects.remove_effect(mutual_match.state[mutual_match.players[1]], "stealth")
    submit_turn(mutual_match, "hammer_of_justice", "kidney_shot")
    paladin_stun = next((fx for fx in mutual_match.state[mutual_match.players[0]].effects if fx.get("id") == "stunned"), None)
    rogue_stun = next((fx for fx in mutual_match.state[mutual_match.players[1]].effects if fx.get("id") == "stunned"), None)
    assert paladin_stun is not None and rogue_stun is not None, "Mutual same-turn denial behavior should keep both stuns applying on that turn"

    # no spillover: representative later-stage damage still applies.
    combat_match = make_match("warrior", "mage", seed=614)
    mage_hp_before = combat_match.state[combat_match.players[1]].res.hp
    submit_turn(combat_match, "overpower", _DEF_PASS)
    mage_hp_after = combat_match.state[combat_match.players[1]].res.hp
    assert mage_hp_after < mage_hp_before, "Representative damage application should remain unchanged after early-stage structuring"
    return True


def scenario_phase_c_prompt1_middle_resolution_stages_are_preserved() -> bool:
    # pre_resolution_protection: full and partial immunity behavior stays unchanged.
    immunity_match = make_match("mage", "warrior", seed=620)
    mage_sid, warrior_sid = immunity_match.players
    submit_turn(immunity_match, "iceblock", "mortal_strike")
    mage = immunity_match.state[mage_sid]
    assert mage.res.hp == mage.res.hp_max, "Ice Block should still prevent incoming single-target damage during pre-resolution protection"

    cloak_match = make_match("rogue", "mage", seed=621)
    rogue_sid, mage_sid = cloak_match.players
    effects.remove_effect(cloak_match.state[rogue_sid], "stealth")
    cloak_match.state[mage_sid].stats["acc"] = 999
    submit_turn(cloak_match, "cloak", "fireball")
    rogue = cloak_match.state[rogue_sid]
    assert rogue.res.hp == rogue.res.hp_max, "Cloak should still block magical damage in pre-resolution protection"

    turtle_match = make_match("hunter", "rogue", seed=622)
    hunter_sid, _ = turtle_match.players
    submit_turn(turtle_match, "turtle", "eviscerate")
    turtle_turn = _turn_lines(turtle_match, 1)
    assert any("Target evades the attack — Miss!" in line for line in turtle_turn), "Turtle single-target miss behavior should remain unchanged"
    hunter = turtle_match.state[hunter_sid]
    assert hunter.res.hp == hunter.res.hp_max, "Turtle should still block same-turn single-target damage"

    stealth_match = make_match("rogue", "warrior", seed=623)
    submit_turn(stealth_match, "vanish", "basic_attack")
    stealth_turn = _turn_lines(stealth_match, 1)
    assert any("Target is stealthed — Miss!" in line for line in stealth_turn), "Stealth target invalidation should remain unchanged"

    # target_resolution: redirects are preserved and AoE still bypasses redirect.
    redirect_match = make_match("hunter", "warrior", seed=624)
    hunter_sid, warrior_sid = redirect_match.players
    submit_turn(redirect_match, "call_boar", _DEF_PASS)
    hunter = redirect_match.state[hunter_sid]
    boar = _active_pet(hunter, "barrens_boar")
    assert boar is not None, "Barrens Boar should be active for redirect coverage"
    effects.apply_effect_by_id(hunter, "blocking_defence", overrides={"duration": 1, "redirect_to_pet_id": boar.id})

    hunter_hp_before = hunter.res.hp
    boar_hp_before = boar.hp
    submit_turn(redirect_match, _DEF_PASS, "basic_attack")
    redirect_turn = _turn_lines(redirect_match, 2)
    assert hunter.res.hp == hunter_hp_before, "Single-target damage should still redirect away from the hunter"
    assert boar.hp < boar_hp_before, "Barrens Boar should still receive redirected single-target damage"
    assert any("Barrens Boar intercepts Basic Attack" in line for line in redirect_turn), "Redirect intercept log should remain unchanged"

    hunter_hp_before_aoe = hunter.res.hp
    redirect_match.state[warrior_sid].res.rage = 10
    submit_turn(redirect_match, _DEF_PASS, "dragon_roar")
    assert hunter.res.hp < hunter_hp_before_aoe, "AoE damage should still bypass redirect and hit the champion"

    # hit_resolution: blink-like misses, disengage custom miss wording, and evasion are unchanged.
    blink_match = make_match("mage", "warrior", seed=625)
    submit_turn(blink_match, "blink", "basic_attack")
    blink_turn = _turn_lines(blink_match, 1)
    assert any("Target blinks away — Miss." in line for line in blink_turn), "Blink-like miss wording should remain unchanged"

    disengage_match = make_match("hunter", "warrior", seed=626)
    submit_turn(disengage_match, "disengage", "basic_attack")
    disengage_turn = _turn_lines(disengage_match, 1)
    assert any("Target leaps away — Miss." in line for line in disengage_turn), "Disengage custom miss wording should remain unchanged"

    evasion_match = make_match("rogue", "warrior", seed=627)
    effects.remove_effect(evasion_match.state[evasion_match.players[0]], "stealth")
    submit_turn(evasion_match, "evasion", "basic_attack")
    evasion_turn = _turn_lines(evasion_match, 1)
    assert any("Evaded!" in line for line in evasion_turn), "Evasion forced-miss behavior should remain unchanged"

    aoe_blink_match = make_match("mage", "warrior", seed=628)
    aoe_blink_match.state[aoe_blink_match.players[1]].res.rage = 10
    submit_turn(aoe_blink_match, "blink", "dragon_roar")
    mage = aoe_blink_match.state[aoe_blink_match.players[0]]
    assert any("blinks away — Miss." in line for line in _turn_lines(aoe_blink_match, 1)), "AoE should preserve champion blink miss logging"
    assert mage.res.hp == mage.res.hp_max, "AoE should still skip champion damage while blink-like untargetable is active"

    # no spillover: representative later stage remains unchanged.
    no_spill_match = make_match("warrior", "mage", seed=629)
    no_spill_match.state[no_spill_match.players[0]].res.rage = 10
    mage_hp_before = no_spill_match.state[no_spill_match.players[1]].res.hp
    submit_turn(no_spill_match, "dragon_roar", _DEF_PASS)
    mage_hp_after = no_spill_match.state[no_spill_match.players[1]].res.hp
    assert mage_hp_after < mage_hp_before, "Damage application should remain unchanged by middle-stage restructuring"
    return True


def scenario_immediate_path_denial_precedes_selection_failures() -> bool:
    match = make_match("warlock", "warrior", seed=615)
    warlock = match.state[match.players[0]]
    effects.apply_effect_by_id(warlock, "feared", overrides={"duration": 2})

    submit_turn(match, "teleport", _DEF_PASS)
    latest_turn = match.log[match.log.index("Turn 1") + 1:]

    assert any("tries to use Demonic Circle: Teleport but is feared and cannot act." in line for line in latest_turn), "Immediate-path denial should win over selection failures"
    assert not any("Demonic Circle is required." in line for line in latest_turn), "Immediate-path selection checks should not pre-empt denial logs"
    return True


def scenario_passive_secondary_damage_logs_own_absorb_suffix() -> bool:
    for seed in range(1, 500):
        match = make_match("warrior", "priest", p1_items={"weapon": "thunderfury"}, seed=seed)
        target = match.state[match.players[1]]
        effects.add_absorb(target, 999, source_name="Power Word: Shield", effect_id="power_word_shield")
        submit_turn(match, "overpower", _DEF_PASS)
        thunder_line = next((line for line in match.log if "blasts the target with lightning from Thunderfury" in line), None)
        if not thunder_line:
            continue
        overpower_line = next((line for line in match.log if "cast Overpower." in line), "")
        assert "absorbed by Power Word: Shield" in thunder_line, "Lightning absorb should be appended to the lightning line"
        assert overpower_line.count("absorbed by Power Word: Shield") == 1, "Primary ability line should only include its own absorb suffix"
        assert "lightning from Thunderfury" not in overpower_line, "Lightning log text should not be appended to the primary ability line"
        return True
    raise AssertionError("Could not find a deterministic Thunderfury lightning proc seed in range")


def scenario_dragonwrath_duplicate_spell_deals_real_damage() -> bool:
    for seed in range(1, 600):
        baseline = make_match("mage", "warrior", seed=seed)
        baseline_target = baseline.state[baseline.players[1]]
        baseline_before = baseline_target.res.hp
        submit_turn(baseline, "fireball", _DEF_PASS)
        baseline_loss = baseline_before - baseline_target.res.hp

        dragon = make_match("mage", "warrior", p1_items={"weapon": "dragonwrath"}, seed=seed)
        dragon_target = dragon.state[dragon.players[1]]
        dragon_before = dragon_target.res.hp
        submit_turn(dragon, "fireball", _DEF_PASS)

        duplicate_line = next((line for line in dragon.log if "duplicates Fireball" in line), None)
        if not duplicate_line:
            continue

        dragon_loss = dragon_before - dragon_target.res.hp
        assert dragon_loss > baseline_loss, "Dragonwrath duplicate must apply real HP damage, not only text"
        assert "Deals " in duplicate_line, "Duplicate strike should appear as its own damage log line"
        return True
    raise AssertionError("Could not find deterministic Dragonwrath duplicate proc seed in range")


def scenario_dragonwrath_duplicate_log_is_viewer_relative() -> bool:
    match = make_match("priest", "warrior", p1_items={"weapon": "dragonwrath"}, seed=5)
    priest_sid, warrior_sid = match.players

    submit_turn(match, "mind_flay", _DEF_PASS)

    raw_duplicate_lines = [line for line in match.log if "duplicates Mind Flay!" in line]
    assert len(raw_duplicate_lines) == 1, "Dragonwrath should emit exactly one Mind Flay duplicate event"
    raw_duplicate_line = raw_duplicate_lines[0]
    assert raw_duplicate_line.startswith(
        f"{participant_ref(priest_sid)}'s Dragonwrath, Tarecgosa's Rest duplicates Mind Flay!"
    ), "Raw Dragonwrath logs should identify the owner with the attacker's SID token"
    assert "(you)" not in raw_duplicate_line, "Raw shared Dragonwrath logs must not hard-code viewer-relative ownership"

    priest_view = SOCKETS.snapshot_for(match, priest_sid)
    warrior_view = SOCKETS.snapshot_for(match, warrior_sid)
    priest_duplicate_lines = [line for line in priest_view["log"] if "duplicates Mind Flay!" in line]
    warrior_duplicate_lines = [line for line in warrior_view["log"] if "duplicates Mind Flay!" in line]
    assert len(priest_duplicate_lines) == 1 and len(warrior_duplicate_lines) == 1, (
        "Each viewer snapshot should render the single Dragonwrath duplicate event exactly once"
    )
    priest_duplicate_line = priest_duplicate_lines[0]
    warrior_duplicate_line = warrior_duplicate_lines[0]
    assert priest_duplicate_line.startswith("Priest(you)'s"), (
        "The Dragonwrath owner should see the duplicate attributed to Priest(you)"
    )
    assert warrior_duplicate_line.startswith("Priest's"), (
        "The opponent should see the duplicate attributed to Priest without the viewer marker"
    )
    assert "(you)" not in warrior_duplicate_line, "The opponent's Dragonwrath duplicate line must not contain (you)"

    item_fx_markup = "[[fx:fx_dragonwrath]]Dragonwrath, Tarecgosa's Rest[[/fx]]"
    duplicate_damage_text = "duplicates Mind Flay! Roll d4 = 1. Deals 6 Shadow damage."
    for duplicate_line in (priest_duplicate_line, warrior_duplicate_line):
        assert item_fx_markup in duplicate_line, "Dragonwrath duplicate snapshots should preserve item FX markup"
        assert duplicate_damage_text in duplicate_line, (
            "Dragonwrath duplicate snapshots should preserve the complete deterministic Mind Flay damage text"
        )
    return True


def scenario_dragonwrath_duplicate_log_follows_its_cast() -> bool:
    """The duplicate sits right below its cast, whoever casts and what else happens."""
    weapon = {"weapon": "dragonwrath"}

    def duplicate_turn(p1_class, p2_class, p1_action, p2_action, spell, *, casters, **match_kwargs):
        for seed in range(1, 900):
            match = make_match(p1_class, p2_class, seed=seed, **match_kwargs)
            submit_turn(match, p1_action, p2_action)
            lines = _turn_lines(match, 1)
            if sum(f"duplicates {spell}!" in line for line in lines) == casters:
                return match, lines
        raise AssertionError(f"Could not find a deterministic {spell} duplicate proc seed in range")

    def assert_below_cast(match, lines, sid, spell) -> int:
        ref = participant_ref(sid)
        cast_idx = next(i for i, line in enumerate(lines) if line.startswith(ref) and f"cast {spell}." in line)
        assert lines[cast_idx + 1].startswith(f"{ref}'s Dragonwrath, Tarecgosa's Rest duplicates {spell}!"), (
            f"The duplicate should be directly below its {spell}: {lines}"
        )
        return cast_idx

    # The opponent's action comes after the duplicate, not before it.
    match, lines = duplicate_turn(
        "priest", "shaman", "penance", "mana_tide_totem", "Penance", casters=1, p1_items=weapon,
    )
    cast_idx = assert_below_cast(match, lines, match.players[0], "Penance")
    assert "cast Mana Tide Totem." in lines[cast_idx + 2], "The opponent's cast should follow the duplicate"

    # The same holds for the second player.
    match, lines = duplicate_turn(
        "shaman", "priest", "mana_tide_totem", "penance", "Penance", casters=1, p2_items=weapon,
    )
    assert_below_cast(match, lines, match.players[1], "Penance")

    # Two duplicates in one turn each stay with their own cast.
    match, lines = duplicate_turn(
        "mage", "mage", "fireball", "fireball", "Fireball", casters=2, p1_items=weapon, p2_items=weapon,
    )
    first, second = (assert_below_cast(match, lines, sid, "Fireball") for sid in match.players)
    assert second == first + 2, "Each cast should be followed by its own duplicate"

    # Other weapon procs stay with their cast too, whoever is player 1.
    for seat in (0, 1):
        for seed in range(1, 900):
            items = {f"p{seat + 1}_items": {"weapon": "twin_blades_azzinoth"}}
            match = make_match("warrior", "warrior", seed=seed, **items)
            submit_turn(match, "basic_attack", "basic_attack")
            lines = _turn_lines(match, 1)
            proc_idx = next((i for i, line in enumerate(lines) if "strikes again with" in line), None)
            if proc_idx is not None:
                break
        else:
            raise AssertionError("Could not find a deterministic strike-again seed in range")
        casts = [i for i, line in enumerate(lines) if "Basic Attack." in line]
        assert len(casts) == 2 and proc_idx == casts[seat] + 1, f"Strike-again should be below its cast: {lines}"
    return True


def scenario_dragonwrath_multihit_duplicate_logs_as_single_line() -> bool:
    for seed in range(1, 900):
        match = make_match("mage", "warrior", p1_items={"weapon": "dragonwrath"}, seed=seed)
        target = match.state[match.players[1]]
        effects.add_absorb(target, 999, source_name="Shield of Vengeance", effect_id="shield_of_vengeance")
        submit_turn(match, "arcane_barrage", _DEF_PASS)
        main_lines = [line for line in match.log if "cast Arcane Barrage." in line]
        duplicate_lines = [line for line in match.log if "duplicates Arcane Barrage!" in line]
        if not duplicate_lines:
            continue
        assert len(duplicate_lines) == 1, "Dragonwrath duplicate should render Arcane Barrage multi-hit text as one line"
        duplicate_line = duplicate_lines[0]
        assert "Hit 1:" in duplicate_line and "Hit 2:" in duplicate_line and "Hit 3:" in duplicate_line, "Combined duplicate line should include all Arcane Barrage hits"
        assert "__DMG_" not in duplicate_line, "Dragonwrath Arcane Barrage duplicate should replace every per-hit placeholder"
        assert "absorbed by Shield of Vengeance" in duplicate_line, "Dragonwrath duplicate should keep absorb suffixes on the duplicate log"
        assert main_lines and all("__DMG_" not in line for line in main_lines), "main Arcane Barrage multi-hit logs should remain formatted"
        return True
    raise AssertionError("Could not find deterministic Dragonwrath Arcane Barrage duplicate proc seed in range")


def scenario_passive_damage_event_preserves_multihit_instances_for_formatting_and_absorbs() -> bool:
    match = make_match("warrior", "priest", seed=124)
    target = match.state[match.players[1]]
    effects.add_absorb(target, 25, source_name="Power Word: Shield", effect_id="power_word_shield")

    original_trigger = resolver.trigger_on_hit_passives

    def fake_trigger_on_hit_passives(*args, include_strike_again=False, only_strike_again=False, **kwargs):
        if include_strike_again or only_strike_again:
            return 0, [], 0, 0, []
        return 0, [], 0, 0, [
            {
                "incoming": 60,
                "school": "magic",
                "subschool": "shadow",
                "log_template": "Passive multi-hit! Hit 1: Deals __DMG_0__ damage. Hit 2: Deals __DMG_1__ damage. Hit 3: Deals __DMG_2__ damage.",
                "damage_instances": [10, 20, 30],
            }
        ]

    resolver.trigger_on_hit_passives = fake_trigger_on_hit_passives
    try:
        submit_turn(match, "overpower", _DEF_PASS)
    finally:
        resolver.trigger_on_hit_passives = original_trigger

    passive_line = next((damage_text(line)[0] for line in match.log if line.startswith("Passive multi-hit!")), None)
    assert passive_line is not None, "passive multi-hit damage event should be logged"
    assert "__DMG_" not in passive_line, "all passive multi-hit damage placeholders should be replaced"
    assert "Hit 1: Deals 10 Shadow damage." in passive_line, "first passive damage instance should stay separate"
    assert "Hit 2: Deals 20 Shadow damage." in passive_line, "second passive damage instance should stay separate"
    assert "Hit 3: Deals 30 Shadow damage." in passive_line, "third passive damage instance should stay separate"
    assert passive_line.count("absorbed by Power Word: Shield") == 2, "absorbs should be reported against the affected instances"

    single_match = make_match("warrior", "priest", seed=124)

    def fake_single_passive(*args, include_strike_again=False, only_strike_again=False, **kwargs):
        if include_strike_again or only_strike_again:
            return 0, [], 0, 0, []
        return 0, [], 0, 0, [{"incoming": 17, "log_template": "Single passive deals __DMG_0__ damage."}]

    resolver.trigger_on_hit_passives = fake_single_passive
    try:
        submit_turn(single_match, "overpower", _DEF_PASS)
    finally:
        resolver.trigger_on_hit_passives = original_trigger

    single_line = next((damage_text(line)[0] for line in single_match.log if line.startswith("Single passive deals")), None)
    assert single_line == "Single passive deals 17 Physical damage.", "single-instance passive damage events should still format correctly"
    return True


def scenario_damage_event_factories_build_normalized_plain_dicts() -> bool:
    """Unit-style checks for damage_events.py factory/normalization helpers.

    Static shape checks only — no gameplay is exercised. The factories must
    keep emitting the exact plain-dict schemas the pre-factory inline literals
    produced (key presence/absence matters: the resolver detects raw events by
    ``event.get("raw_incoming") is not None``).
    """
    import sys

    damage_events = sys.modules["games.duel.engine.damage_events"]
    damage_types = sys.modules["games.duel.engine.damage_types"]

    # Producer event without raw_incoming (strike-again shape): the optional
    # keys must be absent, not None.
    strike = damage_events.make_passive_damage_event(
        incoming=12,
        source_kind=damage_types.DAMAGE_SOURCE_STRIKE_AGAIN,
        school="physical",
        subschool=None,
        log_template="p1 strikes again for __DMG_0__ bonus damage.",
    )
    assert type(strike) is dict, "producer events must stay plain dicts"
    assert set(strike) == {"incoming", "source_kind", "school", "subschool", "log_template"}
    assert strike["incoming"] == 12
    assert strike["source_kind"] == damage_types.DAMAGE_SOURCE_STRIKE_AGAIN
    assert strike["school"] == "physical" and strike["subschool"] is None
    assert strike["log_template"] == "p1 strikes again for __DMG_0__ bonus damage."

    # Producer raw proc event (void_blade/lightning_blast shape) with per-hit
    # instances (duplicate_offensive_spell shape): raw lists are copied as-is.
    raw_event = damage_events.make_passive_damage_event(
        incoming=7,
        raw_incoming=11,
        source_kind=damage_types.DAMAGE_SOURCE_ON_HIT_PROC,
        damage_instances=[3, 4],
        raw_damage_instances=[5, 6],
        school="magical",
        subschool="shadow",
        log_template="p1 calls upon the void. Deals __DMG_0__ magic damage.",
    )
    assert set(raw_event) == {
        "incoming",
        "raw_incoming",
        "source_kind",
        "damage_instances",
        "raw_damage_instances",
        "school",
        "subschool",
        "log_template",
    }
    assert raw_event["raw_incoming"] == 11 and raw_event["incoming"] == 7
    assert raw_event["damage_instances"] == [3, 4]
    assert raw_event["raw_damage_instances"] == [5, 6]

    # Coercion rules: negatives clamp to 0, junk becomes 0, unknown/None
    # source kinds fall back to on-hit proc.
    coerced = damage_events.make_passive_damage_event(
        incoming=-5,
        raw_incoming="junk",
        source_kind="bogus_kind",
        school="physical",
        subschool=None,
        log_template="x",
    )
    assert coerced["incoming"] == 0 and coerced["raw_incoming"] == 0
    assert coerced["source_kind"] == damage_types.DAMAGE_SOURCE_ON_HIT_PROC

    # Queued event: full schema, legacy untagged events default to on-hit
    # proc, and instances are normalized with zero/junk entries dropped.
    queued = damage_events.make_queued_damage_event(
        source_name="attack",
        incoming="9",
        requires_player_mitigation=True,
        log_template="Queued deals __DMG_0__ damage.",
        damage_instances=[4, 0, None, "junk", 5],
    )
    assert type(queued) is dict, "queued events must stay plain dicts"
    assert set(queued) == {
        "type",
        "source_name",
        "incoming",
        "requires_player_mitigation",
        "source_kind",
        "school",
        "subschool",
        "log_template",
        "damage_instances",
    }
    assert queued["type"] == "damage_event"
    assert queued["incoming"] == 9 and queued["requires_player_mitigation"] is True
    assert queued["source_kind"] == damage_types.DAMAGE_SOURCE_ON_HIT_PROC
    assert queued["school"] == "physical" and queued["subschool"] is None
    assert queued["damage_instances"] == [4, 5]

    # Instances that normalize to nothing (or non-lists) must omit the key.
    for empty_instances in (None, [], [0, None], "not-a-list"):
        no_instances = damage_events.make_queued_damage_event(
            source_name="attack",
            incoming=3,
            requires_player_mitigation=False,
            log_template="x",
            damage_instances=empty_instances,
        )
        assert "damage_instances" not in no_instances

    # normalize_damage_instances mirrors the old inline queue normalization.
    assert damage_events.normalize_damage_instances([2, "3", 0, -1, None, "junk"]) == [2, 3]
    assert damage_events.normalize_damage_instances([]) is None
    assert damage_events.normalize_damage_instances((1, 2)) is None
    return True


def scenario_dragonwrath_duplicate_drain_life_heals_from_total_landed_damage() -> bool:
    for seed in range(1, 1000):
        match = make_match("warlock", "warrior", p1_items={"weapon": "dragonwrath"}, seed=seed)
        warlock_sid, warrior_sid = match.players
        warlock = match.state[warlock_sid]
        warrior = match.state[warrior_sid]
        warlock.res.hp = max(1, warlock.res.hp - 80)
        warlock_before = warlock.res.hp
        warrior_before = warrior.res.hp
        submit_turn(match, "drain_life", _DEF_PASS)
        duplicate_line = next((line for line in match.log if "duplicates Drain Life!" in line), None)
        if not duplicate_line:
            continue
        healed = warlock.res.hp - warlock_before
        dealt = warrior_before - warrior.res.hp
        assert dealt > 0, "sanity check requires Dragonwrath duplicate to deal landed damage"
        assert healed == dealt, "Drain Life heal-from-damage should include landed Dragonwrath duplicate damage"
        return True
    raise AssertionError("Could not find deterministic Dragonwrath Drain Life duplicate proc seed in range")


def scenario_dragonwrath_duplicate_drain_life_does_not_heal_from_fully_absorbed_damage() -> bool:
    for seed in range(1, 1000):
        match = make_match("warlock", "warrior", p1_items={"weapon": "dragonwrath"}, seed=seed)
        warlock_sid, warrior_sid = match.players
        warlock = match.state[warlock_sid]
        warrior = match.state[warrior_sid]
        warlock.res.hp = max(1, warlock.res.hp - 80)
        effects.add_absorb(warrior, 999, source_name="Power Word: Shield", effect_id="power_word_shield")
        warlock_before = warlock.res.hp
        warrior_before = warrior.res.hp
        submit_turn(match, "drain_life", _DEF_PASS)
        duplicate_line = next((line for line in match.log if "duplicates Drain Life!" in line), None)
        if not duplicate_line:
            continue
        healed = warlock.res.hp - warlock_before
        dealt = warrior_before - warrior.res.hp
        assert dealt == 0, "fully absorbed base+duplicate damage should deal zero HP damage"
        assert healed == 0, "heal-from-damage should not overcount absorbed duplicate damage"
        return True
    raise AssertionError("Could not find deterministic fully-absorbed Dragonwrath Drain Life duplicate proc seed in range")


def scenario_drain_life_partial_absorb_heals_only_actual_hp_damage() -> bool:
    """Damage-derived healing uses actual dealt HP damage, not raw/incoming.

    A small absorb splits the hit: only the portion that reaches HP feeds
    Drain Life's heal, distinguishing actual HP damage from incoming damage.
    """
    match = make_match("warlock", "warrior", seed=6503)
    warlock_sid, warrior_sid = match.players
    warlock = match.state[warlock_sid]
    warrior = match.state[warrior_sid]
    warlock.stats["acc"] = 999
    warrior.stats["eva"] = 0
    warlock.res.hp = warlock.res.hp - 80
    effects.add_absorb(warrior, 2, source_name="Power Word: Shield", effect_id="power_word_shield")
    warlock_before = warlock.res.hp
    warrior_before = warrior.res.hp

    submit_turn(match, "drain_life", _DEF_PASS)

    healed = warlock.res.hp - warlock_before
    dealt = warrior_before - warrior.res.hp
    assert dealt > 0, "Setup: the seeded Drain Life must land and leave HP damage after the partial absorb"
    assert effects.absorb_total(warrior) == 0, "Setup: the 2-point shield should be fully consumed by the hit"
    assert healed == dealt, "Drain Life must heal from actual dealt HP damage, excluding the absorbed portion"
    assert match.combat_totals[warlock_sid]["healing"] == dealt, "Healing totals must credit the actual healed amount"
    assert any(f"drains {dealt} HP." in line for line in match.log), "Drain Life heal log should report the actual healed amount"
    return True


def scenario_fury_of_azzinoth_heal_from_dealt_includes_strike_again_damage() -> bool:
    for seed in range(1, 1000):
        match = make_match("rogue", "warrior", p1_items={"weapon": "twin_blades_azzinoth"}, seed=seed)
        rogue_sid, warrior_sid = match.players
        rogue = match.state[rogue_sid]
        warrior = match.state[warrior_sid]
        rogue.res.hp = max(1, rogue.res.hp - 80)
        rogue_before = rogue.res.hp
        warrior_before = warrior.res.hp
        submit_turn(match, "fury_of_azzinoth", _DEF_PASS)
        strike_again_line = next((line for line in match.log if "strikes again with Twin Blades of Azzinoth" in line), None)
        if not strike_again_line:
            continue
        healed = rogue.res.hp - rogue_before
        dealt = warrior_before - warrior.res.hp
        assert dealt > 0, "sanity check requires Fury of Azzinoth to deal landed damage"
        assert healed == dealt, "heal_from_dealt_damage should include landed strike-again damage events"
        return True
    raise AssertionError("Could not find deterministic Fury of Azzinoth strike-again proc seed in range")


def scenario_damage_derived_player_healing_routes_through_shared_helper() -> bool:
    """Damage-derived player healing applies HP through effects.apply_player_healing().

    Migrated paths: Fury of Azzinoth (full heal_from_dealt_damage), Drain Life
    (fractional heal_from_damage), periodic DoT lifesteal_pct (Devouring
    Plague), and apply_damage()'s Mindgames damage-to-healing branch. Every
    heal amount derives from actual resolved HP damage, and the Mindgames
    branch keeps the nominal converted amount for mechanic resolution while
    reporting the actual gain. Effect/HoT regeneration (Healing Stream)
    now routes through the helper as well (full coverage in
    scenario_passive_and_end_of_turn_player_healing_routes_through_shared_helper).
    """
    original = effects.apply_player_healing
    assert resolver.apply_player_healing is original, "resolver should share the effects.apply_player_healing primitive"
    calls: list[tuple[object, int, int]] = []

    def spy(target, amount):
        gained = original(target, amount)
        calls.append((target, int(amount), int(gained)))
        return gained

    # resolver imports the function directly, so patch the symbol resolver
    # actually calls in addition to the effects module attribute.
    effects.apply_player_healing = spy
    resolver.apply_player_healing = spy
    try:
        # Fury of Azzinoth: one post-damage helper call requesting the total
        # actual dealt HP damage (seed 6510 includes a strike-again event).
        fury = make_match("rogue", "warrior", p1_items={"weapon": "twin_blades_azzinoth"}, seed=6510)
        rogue_sid, fury_warrior_sid = fury.players
        rogue = fury.state[rogue_sid]
        fury_warrior = fury.state[fury_warrior_sid]
        rogue.res.hp = max(1, rogue.res.hp - 80)
        fury_warrior_before = fury_warrior.res.hp
        calls.clear()
        submit_turn(fury, "fury_of_azzinoth", _DEF_PASS)
        dealt = fury_warrior_before - fury_warrior.res.hp
        assert dealt > 0, "Setup: Fury of Azzinoth should land HP damage"
        assert any("strikes again with Twin Blades of Azzinoth" in line for line in fury.log), "Setup: seed 6510 should include a strike-again damage event"
        assert len(calls) == 1, "Fury of Azzinoth should heal through exactly one apply_player_healing call"
        assert calls[0][0] is rogue, "heal_from_dealt_damage should heal the acting rogue"
        assert calls[0][1] == dealt, "Requested healing should equal the total actual dealt HP damage, including strike-again damage"
        assert calls[0][2] == dealt, "Setup: the 80-HP deficit should keep the full heal below the cap"
        assert fury.combat_totals[rogue_sid]["healing"] == dealt, "Totals should credit the helper's actual gain"
        assert any(f"heals {dealt} HP from Fury of Azzinoth." in line for line in _turn_lines(fury, 1)), "Fury of Azzinoth heal log wording should be unchanged"

        # Drain Life: one helper call requesting int(actual dealt HP damage *
        # heal_from_damage); the absorbed portion contributes nothing.
        drain = make_match("warlock", "warrior", seed=6503)
        warlock_sid, drain_warrior_sid = drain.players
        warlock = drain.state[warlock_sid]
        drain_warrior = drain.state[drain_warrior_sid]
        warlock.stats["acc"] = 999
        drain_warrior.stats["eva"] = 0
        warlock.res.hp = warlock.res.hp - 80
        effects.add_absorb(drain_warrior, 2, source_name="Power Word: Shield", effect_id="power_word_shield")
        drain_warrior_before = drain_warrior.res.hp
        calls.clear()
        submit_turn(drain, "drain_life", _DEF_PASS)
        drain_dealt = drain_warrior_before - drain_warrior.res.hp
        assert drain_dealt > 0, "Setup: the seeded Drain Life should leave HP damage past the partial absorb"
        assert effects.absorb_total(drain_warrior) == 0, "Setup: the 2-point shield should be fully consumed by the hit"
        expected_request = int(drain_dealt * float(ABILITIES["drain_life"]["heal_from_damage"]))
        assert len(calls) == 1, "Drain Life should heal through exactly one apply_player_healing call"
        assert calls[0][0] is warlock, "heal_from_damage should heal the acting warlock"
        assert calls[0][1] == expected_request, "Requested healing should be int(actual dealt * heal_from_damage), excluding the absorbed portion"
        assert calls[0][2] == expected_request, "Setup: the 80-HP deficit should keep the full drain below the cap"
        assert drain.combat_totals[warlock_sid]["healing"] == expected_request, "Totals should credit the helper's actual gain"
        assert any(f"drains {expected_request} HP." in line for line in _turn_lines(drain, 1)), "Drain Life should report HP gained"

        # DoT lifesteal: the helper request derives from the actual post-absorb
        # tick HP damage (12 nominal - 5 absorbed = 7), so it is only knowable
        # after resolve_dot_tick(); negative-HP recovery still works.
        dot = make_match("priest", "warrior", seed=123)
        priest_sid, dot_warrior_sid = dot.players
        priest = dot.state[priest_sid]
        dot_warrior = dot.state[dot_warrior_sid]
        priest.res.hp = -6
        dot_warrior.stats["def"] = 0
        dot_warrior.stats["magic_resist"] = 0
        effects.add_absorb(dot_warrior, 5, source_name="Power Word: Shield", effect_id="power_word_shield")
        effects.apply_effect_by_id(
            dot_warrior,
            "devouring_plague",
            overrides={"duration": 2, "tick_damage": 12, "source_sid": priest_sid, "lifesteal_pct": 1.0},
        )
        dot_warrior_before = dot_warrior.res.hp
        calls.clear()
        submit_turn(dot, _DEF_PASS, _DEF_PASS)
        tick_hp_damage = dot_warrior_before - dot_warrior.res.hp
        assert tick_hp_damage == 7, "Setup: the 12-damage tick should leave exactly 7 HP damage after the 5-point absorb"
        assert len(calls) == 1, "DoT lifesteal should heal through exactly one apply_player_healing call"
        assert calls[0][0] is priest, "lifesteal_pct should heal the DoT source player"
        assert calls[0][1] == int(tick_hp_damage * 1.0), "Requested healing should derive from the actual post-absorb tick HP damage, not the nominal tick"
        assert calls[0][2] == 7 and priest.res.hp == 1, "Lifesteal must recover the actual negative HP value (-6 + 7 = 1)"
        assert dot.phase != "ended", "The recovered source must survive the end-of-turn winner check"
        assert dot.combat_totals[priest_sid]["healing"] == 7, "Totals should credit the helper's actual gain"
        assert any("heals 7 HP from Devouring Plague." in line for line in _turn_lines(dot, 1)), "DoT lifesteal log wording should be unchanged"

        # Mindgames damage-to-healing: each flip (the direct Dragon Roar hit
        # and the same-turn Dragon Roar Bleed tick) calls the helper with the
        # positive nominal converted amount; the full-HP target gains 0 actual
        # HP, yet the nominal mindgames_healing packet still lets the
        # direct-damage DoT apply.
        flip = make_match("warrior", "priest", seed=123)
        flip_warrior_sid, flip_priest_sid = flip.players
        flip.state[flip_warrior_sid].res.rage = flip.state[flip_warrior_sid].res.rage_max
        flip_priest = flip.state[flip_priest_sid]
        assert flip_priest.res.hp == flip_priest.res.hp_max, "Setup: the flip target should start at full HP"
        calls.clear()
        submit_turn(flip, "dragon_roar", "mindgames")
        assert len(calls) == 2, "The direct hit and the same-turn bleed tick should each flip through one apply_player_healing call"
        assert all(target is flip_priest for target, _, _ in calls), "Every flip should heal the damage target"
        assert all(requested > 0 and gained == 0 for _, requested, gained in calls), "Each helper call should receive the positive nominal converted amount while the full-HP target gains 0"
        flip_lines = [line for line in _turn_lines(flip, 1) if "damage into healing" in line]
        logged_amounts = [
            (int(m.group(1)), int(m.group(2)))
            for line in flip_lines
            for m in [re.search(rf"Mindgames flips (\d+) Physical damage into healing; {re.escape(participant_ref(flip_priest_sid))} restores (\d+) HP\.", line)]
            if m
        ]
        assert [nominal for nominal, _ in logged_amounts] == [requested for _, requested, _ in calls], "Flip log wording should keep reporting exactly the nominal amounts the helper received"
        assert all(gained == 0 for _, gained in logged_amounts), "Flip log wording must report the actual 0 HP the full-HP target gained"
        assert flip_priest.res.hp == flip_priest.res.hp_max, "No ordinary damage may reach the flip target's HP"
        assert _has_effect(flip_priest, "dragon_roar_bleed"), "The nominal mindgames_healing packet should still let the direct-damage DoT apply"

        # Effect/HoT regeneration (Healing Stream) now routes through the helper.
        hot = make_match("shaman", "warrior", seed=7002)
        shaman_sid, _hot_enemy_sid = hot.players
        shaman = hot.state[shaman_sid]
        shaman.res.hp = 50
        submit_turn(hot, "healing_stream", _DEF_PASS)
        hp_after_cast = shaman.res.hp
        hot_regen = next(int((fx.get("regen") or {}).get("hp") or 0) for fx in shaman.effects if fx.get("id") == "healing_stream")
        calls.clear()
        submit_turn(hot, _DEF_PASS, _DEF_PASS)
        assert shaman.res.hp > hp_after_cast, "Setup: the Healing Stream HoT tick should heal"
        assert calls == [(shaman, hot_regen, hot_regen)], "The HoT tick should route its regen['hp'] request through exactly one apply_player_healing call"
    finally:
        effects.apply_player_healing = original
        resolver.apply_player_healing = original
    return True


def scenario_mindgames_drain_life_damage_derived_healing() -> bool:
    control = make_match("warlock", "warrior", seed=6503)
    control_warlock_sid, control_target_sid = control.players
    control_warlock = control.state[control_warlock_sid]
    control_target = control.state[control_target_sid]
    control_warlock.stats["acc"] = 999
    control_target.stats["eva"] = 0
    effects.add_absorb(
        control_target,
        2,
        source_name="Power Word: Shield",
        effect_id="power_word_shield",
    )
    control_target_before = control_target.res.hp
    submit_turn(control, "drain_life", _DEF_PASS)
    expected_request = control_target_before - control_target.res.hp
    assert expected_request > 0

    twisted = make_match("warlock", "warrior", seed=6503)
    warlock_sid, target_sid = twisted.players
    warlock = twisted.state[warlock_sid]
    target = twisted.state[target_sid]
    warlock.stats["acc"] = 999
    target.stats["eva"] = 0
    effects.add_absorb(
        target,
        2,
        source_name="Power Word: Shield",
        effect_id="power_word_shield",
    )
    target_before = target.res.hp
    warlock_before = warlock.res.hp
    calls: list[dict[str, object]] = []
    original_resolver = resolver.resolve_player_produced_healing

    def capture_and_twist(
        producer,
        recipient,
        requested_amount,
        *,
        source_name,
        **kwargs,
    ):
        calls.append(
            {
                "producer": producer,
                "recipient": recipient,
                "requested": int(requested_amount),
                "source_name": source_name,
            }
        )
        effects.apply_effect_by_id(
            producer,
            "mindgames",
            overrides={"duration": 2},
        )
        return original_resolver(
            producer,
            recipient,
            requested_amount,
            source_name=source_name,
            **kwargs,
        )

    resolver.resolve_player_produced_healing = capture_and_twist
    try:
        submit_turn(twisted, "drain_life", _DEF_PASS)
    finally:
        resolver.resolve_player_produced_healing = original_resolver

    dealt = target_before - target.res.hp
    assert dealt == expected_request, (
        "The deterministic hit and partial absorb must remain unchanged"
    )
    assert len(calls) == 1
    assert calls[0] == {
        "producer": warlock,
        "recipient": warlock,
        "requested": dealt,
        "source_name": "Drain Life",
    }
    assert warlock.res.hp == warlock_before - dealt
    totals = twisted.combat_totals[warlock_sid]
    assert totals["damage"] == dealt
    assert totals["healing"] == 0
    assert totals["overhealing"] == 0
    assert totals["pet_healing"] == 0
    turn_lines = _turn_lines(twisted, 1)
    assert sum(
        f"Mindgames twists {dealt} healing from Drain Life "
        "into Shadow damage" in line
        for line in turn_lines
    ) == 1
    assert not any(" drains " in line for line in turn_lines)
    assert not any(
        "healing from Drain Life" in line and "damage into healing" in line
        for line in turn_lines
    )

    absorbed = make_match("warlock", "warrior", seed=6503)
    absorbed_warlock_sid, absorbed_target_sid = absorbed.players
    absorbed_warlock = absorbed.state[absorbed_warlock_sid]
    absorbed_target = absorbed.state[absorbed_target_sid]
    absorbed_warlock.stats["acc"] = 999
    absorbed_target.stats["eva"] = 0
    effects.add_absorb(
        absorbed_target,
        999,
        source_name="Power Word: Shield",
        effect_id="power_word_shield",
    )
    calls.clear()
    resolver.resolve_player_produced_healing = capture_and_twist
    try:
        submit_turn(absorbed, "drain_life", _DEF_PASS)
    finally:
        resolver.resolve_player_produced_healing = original_resolver
    assert calls == [], "Fully absorbed damage must create no lifesteal event"
    assert absorbed.combat_totals[absorbed_warlock_sid]["healing"] == 0
    assert absorbed.combat_totals[absorbed_warlock_sid]["overhealing"] == 0
    return True


def scenario_mindgames_fury_of_azzinoth_damage_derived_healing() -> bool:
    control = make_match(
        "rogue",
        "warrior",
        p1_items={"weapon": "twin_blades_azzinoth"},
        seed=6510,
    )
    control_rogue_sid, control_target_sid = control.players
    control_target = control.state[control_target_sid]
    control_target_before = control_target.res.hp
    submit_turn(control, "fury_of_azzinoth", _DEF_PASS)
    expected_dealt = control_target_before - control_target.res.hp
    assert expected_dealt > 0
    assert any(
        "strikes again with Twin Blades of Azzinoth" in line
        for line in _turn_lines(control, 1)
    )

    twisted = make_match(
        "rogue",
        "warrior",
        p1_items={"weapon": "twin_blades_azzinoth"},
        seed=6510,
    )
    rogue_sid, target_sid = twisted.players
    rogue = twisted.state[rogue_sid]
    target = twisted.state[target_sid]
    rogue_before = rogue.res.hp
    target_before = target.res.hp
    calls: list[dict[str, object]] = []
    original_resolver = resolver.resolve_player_produced_healing

    def capture_and_twist(
        producer,
        recipient,
        requested_amount,
        *,
        source_name,
        **kwargs,
    ):
        calls.append(
            {
                "producer": producer,
                "recipient": recipient,
                "requested": int(requested_amount),
                "source_name": source_name,
            }
        )
        effects.apply_effect_by_id(
            producer,
            "mindgames",
            overrides={"duration": 2},
        )
        return original_resolver(
            producer,
            recipient,
            requested_amount,
            source_name=source_name,
            **kwargs,
        )

    resolver.resolve_player_produced_healing = capture_and_twist
    try:
        submit_turn(twisted, "fury_of_azzinoth", _DEF_PASS)
    finally:
        resolver.resolve_player_produced_healing = original_resolver

    dealt = target_before - target.res.hp
    assert dealt == expected_dealt
    assert len(calls) == 1
    assert calls[0] == {
        "producer": rogue,
        "recipient": rogue,
        "requested": dealt,
        "source_name": "Fury of Azzinoth",
    }
    assert rogue.res.hp == rogue_before - dealt
    assert any(
        "strikes again with Twin Blades of Azzinoth" in line
        for line in _turn_lines(twisted, 1)
    )
    totals = twisted.combat_totals[rogue_sid]
    assert totals["damage"] == dealt
    assert totals["healing"] == 0
    assert totals["overhealing"] == 0
    assert totals["pet_healing"] == 0
    assert sum(
        f"Mindgames twists {dealt} healing from Fury of Azzinoth "
        "into Shadow damage" in line
        for line in _turn_lines(twisted, 1)
    ) == 1
    assert not any(
        "healing from Fury of Azzinoth" in line
        and "damage into healing" in line
        for line in _turn_lines(twisted, 1)
    )
    return True


def scenario_mindgames_converted_damage_is_not_credited_as_damage_done() -> bool:
    """Damage totals credit only actual post-application HP damage.

    A Mindgames-converted hit credits the attacker zero damage while the
    caster receives actual healing plus conversion overheal; absorbed portions
    are likewise excluded from damage done. This pins DPT correctness, not
    only Mindgames: one converted event must never appear as both damage and
    healing.
    """
    def flip_pattern(sid, school):
        return rf"Mindgames flips (\d+) {school} damage into healing; {re.escape(participant_ref(sid))} restores (\d+) HP\."

    # Fully converted direct hit: the mindgamed warlock's Drain Life flips into
    # healing for the priest caster, who is missing exactly 3 HP.
    flip = make_match("warlock", "priest", seed=125)
    warlock_sid, priest_sid = flip.players
    warlock = flip.state[warlock_sid]
    priest = flip.state[priest_sid]
    warlock.stats["acc"] = 999
    priest.stats["eva"] = 0
    priest.res.hp = priest.res.hp_max - 3
    warlock_hp_before = warlock.res.hp
    submit_turn(flip, "drain_life", "mindgames")
    flip_line = next(line for line in _turn_lines(flip, 1) if "damage into healing" in line)
    flip_match_obj = re.search(flip_pattern(priest_sid, "Shadow"), flip_line)
    nominal = int(flip_match_obj.group(1))
    logged_actual = int(flip_match_obj.group(2))
    assert nominal > 3, "Setup: the nominal conversion must exceed the 3-HP deficit"
    assert logged_actual == 3, "The conversion log must report the actual 3-HP restoration alongside the nominal amount"
    assert priest.res.hp == priest.res.hp_max, "The flip should heal the caster's 3-HP deficit"
    assert flip.combat_totals[warlock_sid]["damage"] == 0, "A fully converted hit must add zero attacker damage credit"
    assert flip.combat_totals[priest_sid]["healing"] == 3, "The caster is credited only the actual gained healing"
    assert flip.combat_totals[priest_sid]["overhealing"] == nominal - 3, "The capped conversion remainder is the caster's overhealing"
    assert warlock.res.hp == warlock_hp_before, "Zero actual dealt damage must yield zero lifesteal for the attacker"

    # Full-HP conversion: the entire nominal amount becomes caster overhealing,
    # the attacker still gets zero damage credit (direct hit AND the flipped
    # same-turn bleed tick), and the nominal conversion still applies the
    # direct-damage DoT.
    full = make_match("warrior", "priest", seed=123)
    warrior_sid, full_priest_sid = full.players
    full.state[warrior_sid].res.rage = full.state[warrior_sid].res.rage_max
    full_priest = full.state[full_priest_sid]
    assert full_priest.res.hp == full_priest.res.hp_max, "Setup: the caster should start at full HP"
    submit_turn(full, "dragon_roar", "mindgames")
    nominal_total = sum(
        int(m.group(1))
        for line in _turn_lines(full, 1)
        for m in [re.search(flip_pattern(full_priest_sid, "Physical"), line)]
        if m
    )
    assert nominal_total > 0, "Setup: the seeded Dragon Roar must land and convert"
    assert full.combat_totals[warrior_sid]["damage"] == 0, "Converted direct and bleed-tick damage must credit zero attacker damage"
    assert full.combat_totals[full_priest_sid]["healing"] == 0, "A full-HP caster gains no actual healing"
    assert full.combat_totals[full_priest_sid]["overhealing"] == nominal_total, "The full nominal conversion becomes caster overhealing"
    assert _has_effect(full_priest, "dragon_roar_bleed"), "Nominal conversion must still qualify the same-turn direct DoT"

    # Ordinary control: the same Drain Life without Mindgames credits exactly
    # the actual HP loss it caused.
    control = make_match("warlock", "priest", seed=125)
    control_warlock_sid, control_priest_sid = control.players
    control.state[control_warlock_sid].stats["acc"] = 999
    control.state[control_priest_sid].stats["eva"] = 0
    control_before = control.state[control_priest_sid].res.hp
    submit_turn(control, "drain_life", _DEF_PASS)
    control_loss = control_before - control.state[control_priest_sid].res.hp
    assert control_loss > 0, "Setup: the control Drain Life must land"
    assert control.combat_totals[control_warlock_sid]["damage"] == control_loss, "An ordinary hit credits exactly the actual HP damage dealt"

    # Absorb control: a 7-point shield under the same deterministic hit leaves
    # post-absorb HP damage, and only that lands in the damage total.
    absorbed = make_match("warlock", "priest", seed=125)
    absorbed_warlock_sid, absorbed_priest_sid = absorbed.players
    absorbed.state[absorbed_warlock_sid].stats["acc"] = 999
    absorbed.state[absorbed_priest_sid].stats["eva"] = 0
    effects.add_absorb(absorbed.state[absorbed_priest_sid], 7, source_name="Power Word: Shield", effect_id="power_word_shield")
    absorbed_before = absorbed.state[absorbed_priest_sid].res.hp
    submit_turn(absorbed, "drain_life", _DEF_PASS)
    absorbed_loss = absorbed_before - absorbed.state[absorbed_priest_sid].res.hp
    assert absorbed_loss == control_loss - 7, "Setup: the 7-point shield should absorb exactly 7 of the deterministic hit"
    assert absorbed.combat_totals[absorbed_warlock_sid]["damage"] == absorbed_loss, "Damage credit must be the post-absorb HP damage"
    assert absorbed.combat_totals[absorbed_warlock_sid]["damage"] != control_loss, "Damage credit must not use the pre-absorb incoming amount"
    return True


def scenario_thunderfury_lightning_uses_damage_pipeline() -> bool:
    for seed in range(1, 600):
        match = make_match("warrior", "priest", p1_items={"weapon": "thunderfury"}, seed=seed)
        target = match.state[match.players[1]]
        effects.add_absorb(target, 999, source_name="Power Word: Shield", effect_id="power_word_shield")
        before_hp = target.res.hp
        submit_turn(match, "overpower", _DEF_PASS)
        lightning_line = next((line for line in match.log if "blasts the target with lightning from Thunderfury" in line), None)
        if not lightning_line:
            continue

        assert "absorbed by Power Word: Shield" in lightning_line, "Lightning should route through absorb-aware apply_damage path"
        parsed = re.search(r"Deals (\d+) Nature damage\. \((\d+) absorbed by Power Word: Shield\)", damage_text(lightning_line)[0])
        assert parsed is not None, "Lightning log should include both incoming damage and absorb suffix"
        incoming = int(parsed.group(1))
        absorbed = int(parsed.group(2))
        expected_hp_loss = max(0, incoming - absorbed)
        actual_hp_loss = before_hp - target.res.hp
        assert actual_hp_loss >= expected_hp_loss, "Lightning HP change should reflect post-absorb pipeline result"

        def queued_lightning_damage(nature_resist: int) -> int:
            proc_match = make_match(
                "warrior",
                "priest",
                p1_items={"weapon": "thunderfury"},
                seed=seed,
            )
            proc_target = proc_match.state[proc_match.players[1]]
            proc_target.stats.update({
                "def": 0,
                "magic_resist": 0,
                "nature_resist": nature_resist,
            })
            submit_turn(proc_match, "overpower", _DEF_PASS)
            proc_line = next(
                line
                for line in proc_match.log
                if "blasts the target with lightning from Thunderfury" in line
            )
            damage_match = re.search(r"Deals (\d+) Nature damage\.", damage_text(proc_line)[0])
            assert damage_match is not None, "Queued Thunderfury log should expose final resolved damage"
            return int(damage_match.group(1))

        baseline_proc = queued_lightning_damage(0)
        resisted_proc = queued_lightning_damage(30)
        assert 0 < resisted_proc < baseline_proc, \
            "Queued Nature proc damage should retain subschool through final re-mitigation"
        return True
    raise AssertionError("Could not find deterministic Thunderfury lightning proc seed in range")


def scenario_thunderfury_heal_proc_restores_expected_amount() -> bool:
    for seed in range(1, 600):
        match = make_match("warrior", "priest", p1_items={"weapon": "thunderfury"}, seed=seed)
        actor = match.state[match.players[0]]
        actor.res.hp = max(1, actor.res.hp - 40)
        before_hp = actor.res.hp
        submit_turn(match, "overpower", _DEF_PASS)
        heal_line = next((line for line in match.log if "draws strength from Thunderfury" in line), None)
        if not heal_line:
            continue
        heal_match = re.search(r"healing (\d+) HP\.", heal_line)
        assert heal_match is not None, "Thunderfury heal line should include the rolled heal amount"
        healed_for = int(heal_match.group(1))
        assert actor.res.hp - before_hp == healed_for, "Thunderfury heal should restore exactly the passive's rolled amount"
        return True
    raise AssertionError("Could not find deterministic Thunderfury heal proc seed in range")


def scenario_mindgames_player_on_hit_healing_is_terminal() -> bool:
    control = make_match(
        "warrior",
        "priest",
        p1_items={"weapon": "thunderfury"},
        seed=5,
    )
    warrior_sid, _ = control.players
    warrior = control.state[warrior_sid]
    warrior.res.hp -= 40
    hp_before = warrior.res.hp
    submit_turn(control, "overpower", _DEF_PASS)
    heal_line = next(
        line for line in _turn_lines(control, 1)
        if "draws strength from Thunderfury" in line
    )
    heal_match = re.search(r"healing (\d+) HP\.", heal_line)
    assert heal_match is not None
    requested = int(heal_match.group(1))
    assert warrior.res.hp - hp_before == requested

    twisted = make_match(
        "warrior",
        "priest",
        p1_items={"weapon": "thunderfury"},
        seed=5,
    )
    twisted_sid, _ = twisted.players
    twisted_warrior = twisted.state[twisted_sid]
    twisted_warrior.res.hp -= 40
    effects.apply_effect_by_id(
        twisted_warrior,
        "mindgames",
        overrides={"duration": 2},
    )
    twisted_hp_before = twisted_warrior.res.hp
    submit_turn(twisted, "overpower", _DEF_PASS)
    twisted_lines = _turn_lines(twisted, 1)
    assert twisted_warrior.res.hp == twisted_hp_before - requested
    assert any(
        f"Mindgames twists {requested} healing from Thunderfury, Blessed Blade of the Windseeker into Shadow damage" in line
        and f"{participant_ref(twisted_sid)} takes {requested} Shadow damage." in line
        for line in twisted_lines
    )
    totals = twisted.combat_totals[twisted_sid]
    assert totals["healing"] == 0 and totals["overhealing"] == 0
    assert not any("draws strength from Thunderfury" in line for line in twisted_lines)
    twist_line = next(line for line in twisted_lines if "Mindgames twists" in line)
    assert "damage into healing" not in twist_line
    return True


def scenario_azzinoth_strike_again_deals_secondary_damage() -> bool:
    for seed in range(1, 600):
        baseline = make_match("rogue", "warrior", seed=seed)
        effects.remove_effect(baseline.state[baseline.players[0]], "stealth")
        baseline_target = baseline.state[baseline.players[1]]
        baseline_before = baseline_target.res.hp
        submit_turn(baseline, "basic_attack", _DEF_PASS)
        baseline_loss = baseline_before - baseline_target.res.hp

        azzinoth = make_match("rogue", "warrior", p1_items={"weapon": "twin_blades_azzinoth"}, seed=seed)
        effects.remove_effect(azzinoth.state[azzinoth.players[0]], "stealth")
        azzinoth_target = azzinoth.state[azzinoth.players[1]]
        azzinoth_before = azzinoth_target.res.hp
        submit_turn(azzinoth, "basic_attack", _DEF_PASS)
        strike_again_line = next((line for line in azzinoth.log if "strikes again with Twin Blades of Azzinoth" in line), None)
        if not strike_again_line:
            continue
        azzinoth_loss = azzinoth_before - azzinoth_target.res.hp
        assert azzinoth_loss > baseline_loss, "Strike Again should produce extra applied damage beyond the primary swing"
        return True
    raise AssertionError("Could not find deterministic Azzinoth strike-again proc seed in range")


def scenario_fury_of_azzinoth_cannot_miss() -> bool:
    low_acc_match = make_match("rogue", "warrior", p1_items={"weapon": "twin_blades_azzinoth"}, seed=3201)
    rogue = low_acc_match.state[low_acc_match.players[0]]
    warrior = low_acc_match.state[low_acc_match.players[1]]
    rogue.stats["acc"] = 0
    warrior.stats["eva"] = 999
    before_hp = warrior.res.hp
    submit_turn(low_acc_match, "fury_of_azzinoth", _DEF_PASS)
    latest_turn = low_acc_match.log[low_acc_match.log.index("Turn 1") + 1:]
    assert not any("Miss!" in line for line in latest_turn if "Fury of Azzinoth" in line), "Fury of Azzinoth should not miss even at 0 accuracy"
    assert warrior.res.hp < before_hp, "Fury of Azzinoth should still deal damage at 0 accuracy"
    return True


def scenario_fury_of_azzinoth_respects_armor() -> bool:
    seed = 10
    armor = 40
    fury = ABILITIES["fury_of_azzinoth"]
    assert "ignore_armor" not in fury, "Fury of Azzinoth must use normal physical mitigation"
    assert not fury.get("ignore_physical_reduction"), "Fury must not replace ignore_armor with another Armor bypass"
    assert fury.get("cannot_miss") is True
    assert fury.get("hits") == 4
    assert fury.get("requires_weapon") == "twin_blades_azzinoth"
    assert fury.get("heal_from_dealt_damage") is True
    assert fury.get("scaling") == {"atk": 0.2}
    assert fury.get("dice") == {"type": "d6", "power_on": "roll"}
    assert fury.get("cooldown") == 25
    assert fury.get("damage_type") == "physical"

    def resolve_fury(physical_reduction: int):
        match = make_match(
            "rogue",
            "warrior",
            p1_items={"weapon": "twin_blades_azzinoth"},
            seed=seed,
        )
        rogue_sid, warrior_sid = match.players
        rogue = match.state[rogue_sid]
        warrior = match.state[warrior_sid]
        rogue.res.hp = 1
        warrior.stats["def"] = 0
        warrior.stats["physical_reduction"] = physical_reduction
        rogue_before = rogue.res.hp
        warrior_before = warrior.res.hp

        submit_turn(match, "fury_of_azzinoth", _DEF_PASS)

        turn_lines = _turn_lines(match, 1)
        fury_lines = [line for line in turn_lines if "cast Fury of Azzinoth." in line]
        assert len(fury_lines) == 1, "Fury of Azzinoth should resolve successfully exactly once"
        hit_results = re.findall(r"Hit (\d+): .*?Deals (\d+) Physical damage\.", fury_lines[0])
        assert [hit_number for hit_number, _ in hit_results] == ["1", "2", "3", "4"], \
            "Fury of Azzinoth should log exactly four ordered hit results"
        assert "Miss!" not in fury_lines[0], "Fury's cannot_miss metadata should keep every hit from missing"
        assert not any("strikes again with Twin Blades of Azzinoth" in line for line in turn_lines), \
            "Pinned seed must isolate Fury's four active hits from the Twin Blades strike-again passive"

        hits = [int(damage) for _, damage in hit_results]
        damage = warrior_before - warrior.res.hp
        healing = rogue.res.hp - rogue_before
        assert damage == sum(hits), "Fury's total damage should equal its four independently resolved hits"
        assert match.combat_totals[rogue_sid]["damage"] == damage, \
            "Combat damage totals should use actual post-mitigation HP damage"
        return hits, damage, healing, match.combat_totals[rogue_sid]

    baseline_hits, baseline_damage, baseline_healing, baseline_totals = resolve_fury(0)
    armored_hits, armored_damage, armored_healing, armored_totals = resolve_fury(armor)
    expected_armored_hits = [_expected_mitigated(raw_hit, armor) for raw_hit in baseline_hits]

    assert armored_hits == expected_armored_hits, \
        "Every Fury hit should pass independently through the existing physical mitigation curve"
    assert all(armored_hit < raw_hit for raw_hit, armored_hit in zip(baseline_hits, armored_hits)), \
        "Armor should mitigate each Fury hit, not only the combined total"
    assert armored_damage < baseline_damage, "Armor should reduce Fury's actual HP damage"
    assert baseline_healing == baseline_damage, "Unarmored Fury healing should equal actual unarmored HP damage"
    assert armored_healing == armored_damage, "Armored Fury healing should equal actual post-mitigation HP damage"
    assert armored_healing < baseline_damage, "Armored Fury must not heal from the larger pre-mitigation total"
    assert baseline_totals["healing"] == baseline_healing
    assert armored_totals["healing"] == armored_healing
    return True


def scenario_mitigation_physical_uses_def_plus_armor() -> bool:
    raw = 120
    target = make_match("warrior", "warrior", seed=4001).state["p2_sid"]

    target.stats["def"] = 20
    target.stats["physical_reduction"] = 0
    def_only = effects.mitigate_damage(raw, target, "physical")
    assert def_only == _expected_mitigated(raw, 20), "physical mitigation should include DEF"

    target.stats["def"] = 0
    target.stats["physical_reduction"] = 20
    armor_only = effects.mitigate_damage(raw, target, "physical")
    assert armor_only == _expected_mitigated(raw, 20), "physical mitigation should include Armor"

    target.stats["def"] = 20
    target.stats["physical_reduction"] = 20
    def_plus_armor = effects.mitigate_damage(raw, target, "physical")
    assert def_plus_armor == _expected_mitigated(raw, 40), "physical mitigation should use DEF + Armor"
    assert def_plus_armor < def_only, "combined DEF + Armor should mitigate more than either stat alone"
    return True


def scenario_mitigation_magic_uses_def_plus_magic_resist() -> bool:
    raw = 120
    target = make_match("warrior", "warrior", seed=4002).state["p2_sid"]

    target.stats["def"] = 20
    target.stats["magic_resist"] = 0
    def_only = effects.mitigate_damage(raw, target, "magic")
    assert def_only == _expected_mitigated(raw, 20), "magic mitigation should include DEF"

    target.stats["def"] = 0
    target.stats["magic_resist"] = 20
    mr_only = effects.mitigate_damage(raw, target, "magic")
    assert mr_only == _expected_mitigated(raw, 20), "magic mitigation should include Magic Resist"

    target.stats["def"] = 20
    target.stats["magic_resist"] = 20
    def_plus_mr = effects.mitigate_damage(raw, target, "magic")
    assert def_plus_mr == _expected_mitigated(raw, 40), "magic mitigation should use DEF + Magic Resist"
    assert def_plus_mr < def_only, "combined DEF + Magic Resist should mitigate more than either stat alone"
    return True


def scenario_subschool_resistance_mapping_and_mitigation() -> bool:
    expected_mapping = {
        "arcane": "arcane_resist",
        "fire": "fire_resist",
        "frost": "frost_resist",
        "holy": "holy_resist",
        "nature": "nature_resist",
        "shadow": "shadow_resist",
    }
    assert SUBSCHOOL_RESISTANCE_STAT_BY_SUBSCHOOL == expected_mapping, \
        "Magical subschool resistance should have one complete canonical mapping"
    for subschool, stat in expected_mapping.items():
        assert subschool_resistance_stat(f"  {subschool.upper()}  ") == stat, \
            f"{subschool} resistance lookup should normalize case and whitespace"
    assert subschool_resistance_stat(None) is None, "Missing subschool should not select a resistance stat"
    assert subschool_resistance_stat("chaos") is None, "Unknown subschool should not select a resistance stat"

    raw = 200
    target = make_match("warrior", "warrior", seed=7202).state["p2_sid"]
    target.stats.update({
        "def": 11,
        "magic_resist": 13,
        "physical_reduction": 0,
        "nature_resist": 17,
    })
    effective = effects.mitigation_effective_stat(
        target,
        "magical",
        subschool="nature",
    )
    assert effective == 41, "Nature mitigation should add DEF + Magic Resist + Nature Resistance"
    assert effects.mitigate_damage(raw, target, "magical", subschool="nature") == _expected_mitigated(raw, 41), \
        "Matching resistance should use the existing mitigation curve after additive stat aggregation"

    target.stats.update({"def": 0, "magic_resist": 0, "nature_resist": 30})
    nature_damage = effects.mitigate_damage(raw, target, "magical", subschool="nature")
    assert nature_damage == _expected_mitigated(raw, 30), "Nature Resistance should reduce Nature damage"
    for subschool in ("fire", "frost", "shadow", "holy", "arcane"):
        assert effects.mitigate_damage(raw, target, "magical", subschool=subschool) == raw, \
            f"Nature Resistance should not reduce {subschool.title()} damage"
    assert effects.mitigate_damage(raw, target, "physical", subschool="nature") == raw, \
        "Nature Resistance should not reduce physical damage"
    assert effects.mitigate_damage(raw, target, "magical") == raw, \
        "Generic magic with no subschool should not receive specific resistance"
    assert effects.mitigate_damage(raw, target, "magical", subschool="chaos") == raw, \
        "Unknown subschools should safely receive no specific resistance"

    target.stats.update({"nature_resist": 0, "fire_resist": 30})
    assert effects.mitigate_damage(raw, target, "magical", subschool="fire") == _expected_mitigated(raw, 30), \
        "The generic mapping should let Fire Resistance reduce Fire damage"
    assert effects.mitigate_damage(raw, target, "magical", subschool="nature") == raw, \
        "Fire Resistance should not reduce Nature damage"

    target.stats.pop("fire_resist")
    assert effects.mitigate_damage(raw, target, "magical", subschool="fire") == raw, \
        "Characters without a matching resistance stat should preserve prior damage behavior"
    return True


def scenario_ignore_magic_resist_bypasses_general_and_subschool_resistance() -> bool:
    raw = 200
    target = make_match("warrior", "warrior", seed=7203).state["p2_sid"]
    target.stats.update({
        "def": 20,
        "magic_resist": 30,
        "nature_resist": 40,
    })
    target.effects.append({
        "id": "test_remaining_damage_reduction",
        "type": "mitigation",
        "value": 0.25,
    })

    normal = effects.mitigate_damage(raw, target, "magical", subschool="nature")
    ignored = effects.mitigate_damage(
        raw,
        target,
        "magical",
        subschool="nature",
        ignore_magic_resist=True,
    )
    assert normal == int(_expected_mitigated(raw, 90) * 0.75), \
        "Normal Nature mitigation should include DEF, Magic Resist, Nature Resistance, and later reductions"
    assert ignored == int(_expected_mitigated(raw, 20) * 0.75), \
        "ignore_magic_resist should bypass general and matching resistance while preserving DEF and later reductions"
    assert ignored > normal, "Ignoring magical resistance components should increase incoming damage"

    target.effects.append({
        "id": "test_magic_immunity",
        "type": "status",
        "flags": {"immune_magic": True},
    })
    assert effects.resolve_incoming_damage(
        raw,
        target,
        "magical",
        subschool="nature",
        ignore_magic_resist=True,
    ) == 0, "ignore_magic_resist should not bypass immunity"
    return True


def scenario_subschool_resistance_shared_damage_sources() -> bool:
    def action_damage(ability_id: str, nature_resist: int) -> int:
        match = make_match("shaman", "warrior", seed=123)
        target = match.state[match.players[1]]
        target.stats.update({
            "def": 0,
            "magic_resist": 0,
            "nature_resist": nature_resist,
        })
        before_hp = target.res.hp
        submit_turn(match, ability_id, _DEF_PASS)
        return before_hp - target.res.hp

    direct_baseline = action_damage("lightning_bolt", 0)
    direct_resisted = action_damage("lightning_bolt", 30)
    assert 0 < direct_resisted < direct_baseline, \
        "Direct Nature abilities should consume subschool resistance through the shared pipeline"

    aoe_baseline = action_damage("chain_lightning", 0)
    aoe_resisted = action_damage("chain_lightning", 30)
    assert 0 < aoe_resisted < aoe_baseline, \
        "Nature AoE should consume subschool resistance without a separate damage path"

    def dot_damage(nature_resist: int) -> int:
        match = make_match("priest", "warrior", seed=555)
        source_sid, target_sid = match.players
        target = match.state[target_sid]
        target.stats.update({
            "def": 0,
            "magic_resist": 0,
            "nature_resist": nature_resist,
        })
        effects.apply_effect_by_id(
            target,
            "devouring_plague",
            overrides={
                "duration": 2,
                "tick_damage": 40,
                "source_sid": source_sid,
                "school": "magical",
                "subschool": "nature",
                "lifesteal_pct": 0,
            },
        )
        before_hp = target.res.hp
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        return before_hp - target.res.hp

    dot_baseline = dot_damage(0)
    dot_resisted = dot_damage(30)
    assert dot_baseline == 40 and dot_resisted == _expected_mitigated(40, 30), \
        "Nature DoT ticks should use their stored subschool in the shared mitigation path"

    def serpent_damage(nature_resist: int) -> int:
        match = make_match("hunter", "warrior", seed=702)
        hunter_sid, target_sid = match.players
        hunter = match.state[hunter_sid]
        target = match.state[target_sid]
        submit_turn(match, "call_serpent", _DEF_PASS)
        target.stats.update({
            "def": 0,
            "magic_resist": 0,
            "nature_resist": nature_resist,
        })
        hunter.pending_pet_command = "special"
        before_hp = target.res.hp
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        assert any("Emerald Serpent breathes lightning" in line for line in match.log), \
            "Setup should force the existing Lightning Breath special"
        return before_hp - target.res.hp

    pet_baseline = serpent_damage(0)
    pet_resisted = serpent_damage(30)
    assert 0 < pet_resisted < pet_baseline, \
        "Existing Nature pet/summon damage should use subschool resistance automatically"
    return True


def scenario_ignore_armor_bypasses_only_armor_component() -> bool:
    raw = 120
    target = make_match("warrior", "warrior", seed=4003).state["p2_sid"]
    target.stats["def"] = 20
    target.stats["physical_reduction"] = 20

    normal = effects.mitigate_damage(raw, target, "physical")
    ignored = effects.mitigate_damage(raw, target, "physical", ignore_armor=True)
    assert normal == _expected_mitigated(raw, 40), "normal physical mitigation should use DEF + Armor"
    assert ignored == _expected_mitigated(raw, 20), "ignore_armor should remove only Armor from mitigation"
    assert ignored > normal, "ignore_armor should increase damage taken compared to normal mitigation"
    return True


def scenario_pet_attacks_use_shared_mitigation_stats() -> bool:
    raw = 100
    target = make_match("warrior", "warrior", seed=4004).state["p2_sid"]
    target.stats["def"] = 20
    target.stats["physical_reduction"] = 15
    target.stats["magic_resist"] = 10

    physical = PET_AI._damage_after_reduction(raw, target, "physical")
    magical = PET_AI._damage_after_reduction(raw, target, "magic")
    assert physical == _expected_mitigated(raw, 35), "physical pet attacks should use DEF + Armor"
    assert magical == _expected_mitigated(raw, 30), "magical pet attacks should use DEF + Magic Resist"
    return True


def scenario_break_on_damage_and_lifesteal_use_post_mitigation_damage() -> bool:
    # Armor leaves at least 1 damage, which breaks the freeze. A shield that takes it all does not.
    for shield in (0, 50):
        cc_match = make_match("rogue", "mage", seed=4005)
        rogue, mage = _player_states(cc_match)
        rogue.stats["acc"] = 1000
        effects.apply_effect_by_id(mage, "ring_of_ice_freeze", overrides={"duration": 2})
        mage.stats["def"] = 9999
        mage.stats["physical_reduction"] = 9999
        if shield:
            effects.add_absorb(mage, shield, source_name="Test Shield")
        submit_turn(cc_match, "basic_attack", _DEF_PASS)
        assert mage.res.hp_max - mage.res.hp == (0 if shield else 1)
        assert _has_effect(mage, "ring_of_ice_freeze") == bool(shield), "only HP damage should break the freeze"

    life_match = make_match("priest", "warrior", seed=4006)
    priest_sid, warrior_sid = life_match.players
    priest = life_match.state[priest_sid]
    warrior = life_match.state[warrior_sid]
    priest.res.hp = max(1, priest.res.hp - 30)
    warrior.stats["def"] = 35
    warrior.stats["magic_resist"] = 25
    effects.apply_effect_by_id(
        warrior,
        "devouring_plague",
        overrides={"duration": 2, "tick_damage": 20, "source_sid": priest_sid},
    )
    hp_before = priest.res.hp
    enemy_before = warrior.res.hp
    submit_turn(life_match, _DEF_PASS, _DEF_PASS)
    healed = priest.res.hp - hp_before
    dealt = max(0, enemy_before - warrior.res.hp)
    assert dealt > 0, "sanity check requires mitigated damage to still be positive"
    assert healed == dealt, "lifesteal/heal-from-damage should use actual post-mitigation damage dealt"
    return True


def scenario_phase_c_prompt2_no_spillover_to_effect_application_or_end_of_turn() -> bool:
    match = make_match("hunter", "warrior", seed=4007)
    hunter_sid, warrior_sid = match.players
    warrior = match.state[warrior_sid]

    submit_turn(match, "wildfire_bomb", _DEF_PASS)
    burn = next((fx for fx in warrior.effects if fx.get("id") == "wildfire_burn"), None)
    assert burn is not None, "Wildfire Bomb should still apply Wildfire Burn during effect application"

    summary = effects.end_of_turn(warrior, [], participant_ref(warrior_sid))
    assert any(
        source.get("effect_id") == "wildfire_burn"
        for source in summary.get("damage_sources", [])
    ), "end_of_turn should still emit wildfire_burn as a damage source"
    return True


def scenario_phase_c_prompt3_effect_application_stage_preserved() -> bool:
    # buff_application + hot_application
    druid_match = make_match("druid", "warrior", seed=4010)
    druid_sid, warrior_sid = druid_match.players
    druid = druid_match.state[druid_sid]
    submit_turn(druid_match, "tree", _DEF_PASS)
    submit_turn(druid_match, "regrowth", _DEF_PASS)
    assert _has_effect(druid, "regrowth"), "Self HoT/buff application should remain unchanged"

    # debuff_application + dot_application + effect_refresh
    refresh_ability_id = "test_effect_application_refresh_dot"
    refresh_effect_id = "test_effect_application_refresh_dot_effect"
    ABILITIES[refresh_ability_id] = {
        "name": "Refresh DoT Test",
        "requires_target": True,
        "cannot_miss": True,
        "flat_damage": 7,
        "damage_type": "magic",
        "school": "magical",
        "subschool": "shadow",
        "dot": {"id": refresh_effect_id, "duration": 2, "from_dealt_damage": True},
        "tags": ["attack", "spell"],
    }
    EFFECT_TEMPLATES[refresh_effect_id] = {
        "type": "dot",
        "name": "Refresh DoT Test Effect",
        "duration": 2,
        "category": "dot",
        "school": "magical",
        "subschool": "shadow",
        "tick_damage": 1,
    }
    try:
        warlock_match = make_match("warlock", "warrior", seed=4011)
        submit_turn(warlock_match, refresh_ability_id, _DEF_PASS)
        first_target = warlock_match.state[warlock_match.players[1]]
        first_dot = next((fx for fx in first_target.effects if fx.get("id") == refresh_effect_id), None)
        assert first_dot is not None, "Enemy DoT/debuff application should remain unchanged"
        submit_turn(warlock_match, refresh_ability_id, _DEF_PASS)
        refreshed_dot = next((fx for fx in first_target.effects if fx.get("id") == refresh_effect_id), None)
        assert refreshed_dot is not None, "DoT should still exist after refresh"
        assert any("refreshes Test Effect Application Refresh Dot Effect" in line for line in _turn_lines(warlock_match, 2)), "DoT refresh timing/log should remain unchanged"
    finally:
        ABILITIES.pop(refresh_ability_id, None)
        EFFECT_TEMPLATES.pop(refresh_effect_id, None)

    # proc_grant + proc_consume
    hunter_proc_match = make_match("hunter", "warrior", seed=4012)
    hunter_sid, _ = hunter_proc_match.players
    hunter = hunter_proc_match.state[hunter_sid]
    submit_turn(hunter_proc_match, "wildfire_bomb", _DEF_PASS)
    assert _has_effect(hunter, "arcane_surge"), "Proc grant should remain unchanged"
    submit_turn(hunter_proc_match, "arcane_shot", _DEF_PASS)
    assert not _has_effect(hunter, "arcane_surge"), "Proc consume timing should remain unchanged"

    # summon_application + pet_command_application
    hunter_pet_match = make_match("hunter", "warrior", seed=4013)
    submit_turn(hunter_pet_match, "call_boar", _DEF_PASS)
    assert _active_pet(hunter_pet_match.state[hunter_pet_match.players[0]], "barrens_boar") is not None, "Summon application should remain unchanged"
    assert any("calls for Barrens Boar." in line for line in _turn_lines(hunter_pet_match, 1)), "Summon logging should remain unchanged"

    # dispel_application + effect_removal (including stealth reveal path)
    dispel_match = make_match("priest", "hunter", seed=4014)
    submit_turn(dispel_match, "mass_dispel", "wildfire_bomb")
    assert not _has_effect(dispel_match.state[dispel_match.players[0]], "wildfire_burn"), "Mass Dispel removal behavior should remain unchanged"

    reveal_match = make_match("hunter", "rogue", seed=4015)
    submit_turn(reveal_match, "flare", _DEF_PASS)
    assert not _has_effect(reveal_match.state[reveal_match.players[1]], "stealth"), "Stealth removal/reveal behavior should remain unchanged"
    reveal_turn = _turn_lines(reveal_match, 1)
    assert reveal_turn[0] == f"{participant_ref(reveal_match.players[0])} uses their bare hands to cast Flare. Flare reveals the target.", "Immediate-path effect log should remain unchanged"
    assert reveal_turn[1] == f"{participant_ref(reveal_match.players[1])}'s stealth broken by Flare.", "Immediate-path reveal break log should remain unchanged"

    summon_turn = _turn_lines(hunter_pet_match, 1)
    assert summon_turn[0] == f"{participant_ref(hunter_pet_match.players[0])} uses their bare hands to cast Call Barrens Boar. calls for Barrens Boar.", "Immediate summon action log should remain unchanged"

    # no spillover to damage/post-damage and end_of_turn
    damage_match = make_match("warrior", "warrior", seed=4016)
    p1_sid, p2_sid = damage_match.players
    enemy_before = damage_match.state[p2_sid].res.hp
    submit_turn(damage_match, "overpower", _DEF_PASS)
    assert damage_match.state[p2_sid].res.hp < enemy_before, "Damage/post-damage stages should remain unchanged"

    eot_summary = effects.end_of_turn(first_target, [], participant_ref(warrior_sid))
    assert any(src.get("effect_id") == refresh_effect_id for src in eot_summary.get("damage_sources", [])), "end_of_turn behavior should remain unchanged"
    return True


def scenario_phase_d_end_of_turn_stage_preserved() -> bool:
    # dot_tick (including Agony ramp behavior)
    assert scenario_agony_ramp_progression_restored(), "Agony end-of-turn behavior should remain unchanged"
    # hot_tick + resource_tick logging behavior
    assert scenario_recover_log_shows_only_nonzero_resources_and_uses_mana_wording(), "Resource recovery logs should remain unchanged"
    assert scenario_phase_c_prompt3_effect_application_stage_preserved(), "Effect application behavior should not spill into end-of-turn"
    # pet_phase + pet_cleanup + redirect timing behavior
    assert scenario_hunter_boar_redirect_same_turn_brace(), "Boar redirect timing should remain unchanged"
    assert scenario_pet_specials_are_blocked_while_pet_is_ccd(), "CC-disabled pet behavior should remain unchanged"
    # end-of-turn damage / stealth / SoV ordering behavior
    assert scenario_shield_of_vengeance_explosion_flushes_stealth_break_log(), "Shield of Vengeance / stealth-break timing should remain unchanged"
    # winner_check timing behavior
    assert scenario_winner_summary_logs_after_pet_phase_and_end_of_turn_resolution(), "Winner summary timing should remain unchanged"
    # no spillover guard
    assert scenario_phase_c_prompt2_no_spillover_to_effect_application_or_end_of_turn(), "Earlier migrated stages and end_of_turn contracts should remain unchanged"
    return True


def scenario_death_backlash_absorption_log() -> bool:
    for shield in (0, 6, 8, 20):
        match = make_match("priest", "warrior", seed=1)
        priest, enemy = match.state.values()
        if shield:
            effects.add_absorb(priest, shield, source_name="Power Word: Shield", effect_id="power_word_shield")
        before = priest.res.hp
        submit_turn(match, "death", _DEF_PASS)
        absorbed = min(shield, 8)
        assert before - priest.res.hp == 8 - absorbed
        assert effects.absorb_total(priest) == shield - absorbed
        assert match.combat_totals[priest.sid]["damage"] == 8
        suffix = f" ({absorbed} absorbed by Power Word: Shield)" if absorbed else ""
        view = SOCKETS.snapshot_for(match, enemy.sid)
        line = f"Priest suffers 8 Shadow damage from the backlash of Shadow Word: Death.{suffix}"
        assert line in view["log"]
        index = view["log"].index(line)
        assert view["log_damage"][index] == [(15, 23, "shadow")]
    return True


def _cast_from_both_seats(caster_class, ability_id, target_class, reply, *, hp, items=None, target_items=None, caster_hp=1000, lethal=False):
    """Play one turn with the caster in each seat and return the result both must share.

    Both champions have 1000 max HP. Rolls are fixed because the seats draw
    from the same seeded stream in a different order.
    """
    results = []
    for order in (("caster", "target"), ("target", "caster")):
        classes = {"caster": caster_class, "target": target_class}
        worn = {"caster": items, "target": target_items}
        match = make_match(*(classes[sid] for sid in order), *(worn[sid] for sid in order), seed=20, players=order)
        caster, target = match.state["caster"], match.state["target"]
        for champion, current in ((caster, caster_hp), (target, hp)):
            champion.res.hp_max, champion.res.hp = 1000, current
            champion.stats.update({"crit": 0, "eva": 0, "def": 0, "magic_resist": 0})
        caster.stats.update({"atk": 50, "int": 50})
        caster.res.rage = caster.res.rage_max
        actions = {"caster": ability_id, "target": reply}
        with patch.object(resolver, "roll", return_value=3), patch.object(resolver, "hit_chance", return_value=100):
            submit_turn(match, *(actions[sid] for sid in order), allow_overkill=lethal)
        results.append((state_extract(match)["players"], match.combat_totals, sorted(_turn_lines(match, 1))))
    assert results[0] == results[1], f"{ability_id} against {reply} must not depend on the seat"
    players, totals, lines = results[0]
    return players["caster"], players["target"], totals, "\n".join(lines)


def scenario_death_backlash_ignores_seat_order() -> bool:
    backlash = "from the backlash of Shadow Word: Death"
    for seat in (1, -1):
        for guarded in (True, False):
            for lethal in (True, False):
                match = make_match(*("priest", "hunter")[::seat])
                priest, hunter = _player_states(match)[::seat]
                hp = 1 if lethal else hunter.res.hp_max
                if guarded:
                    boar = _guard_with_boar(hunter, hp=hp)
                    boar.action_consumed = True
                else:
                    hunter.res.hp = hp
                with patch.object(resolver, "hit_chance", return_value=100):
                    submit_turn(match, *("death", _DEF_PASS)[::seat], allow_overkill=lethal)
                if guarded:
                    assert hunter.res.hp == hunter.res.hp_max and (boar.hp <= 0) == lethal
                else:
                    assert (hunter.res.hp <= 0) == lethal
                dealt = match.combat_totals[priest.sid]["damage"]
                assert dealt > 0 and priest.res.hp_max - priest.res.hp == (0 if lethal else dealt)
                assert sum(backlash in line for line in match.log) == int(not lethal)
    blades = {"weapon": "twin_blades_azzinoth"}

    # Death deals 46 to a target below 20%. A heal from damage saves them, so the Priest pays.
    for target_class, reply, items in (("warlock", "drain_life", None), ("warrior", "fury_of_azzinoth", blades)):
        # The bonus strikes are random, and each seat would get a different number.
        with patch.dict(SOCKETS.ITEMS["twin_blades_azzinoth"]["passive"], {"chance": 0}):
            priest, target, totals, log = _cast_from_both_seats("priest", "death", target_class, reply, hp=45, target_items=items)
        assert totals["caster"]["damage"] == 46 and totals["target"]["healing"] > 0, reply
        assert target["hp"] == 45 - 46 + totals["target"]["healing"] > 0, reply
        assert priest["hp"] == 1000 - totals["target"]["damage"] - 46 and log.count(backlash) == 1, reply

    # Without enough healing the target dies, and there is no backlash.
    priest, target, totals, log = _cast_from_both_seats("priest", "death", "warlock", "drain_life", hp=10, lethal=True)
    assert target["hp"] < 0 < totals["target"]["healing"] and backlash not in log
    assert priest["hp"] == 1000 - totals["target"]["damage"]

    # A Priest who dies to their own backlash survived the other Priest's hit.
    for caster_hp, outcome in ((1000, "wins the duel."), (50, "Double KO. No winner.")):
        priest, target, totals, log = _cast_from_both_seats(
            "priest", "death", "priest", "death", hp=50, caster_hp=caster_hp, lethal=True,
        )
        reply = totals["target"]["damage"]
        assert target["hp"] == 50 - 46 - reply < 0 and priest["hp"] == caster_hp - reply - 46, caster_hp
        assert log.count(backlash) == 2 and outcome in log, log

    # The ability's data sets the share, for any ability.
    for caster_class, ability_id, share in (("mage", "fireball", 0.5), ("priest", "death", 0)):
        with patch.dict(ABILITIES[ability_id], {"backlash_from_damage": share}):
            caster, _, totals, log = _cast_from_both_seats(caster_class, ability_id, "paladin", _DEF_PASS, hp=1000)
        expected = int(totals["caster"]["damage"] * share)
        assert caster["hp"] == 1000 - expected and (expected > 0) is (share > 0), ability_id
        assert (f"suffers {expected} Fire damage from the backlash of Fireball." in log) is (share > 0), log
        assert ("backlash" in log) is (share > 0), log
    return True


def scenario_execute_reads_turn_start_hp() -> bool:
    refused = "Execute can only be used as an execute."
    _, unhealed, totals, _ = _cast_from_both_seats("warrior", "execute", "paladin", _DEF_PASS, hp=199)
    hit = totals["caster"]["damage"]
    assert hit > 0 and unhealed["hp"] == 199 - hit

    # The heal takes the target over 20%, but it still lands and so does Execute.
    for target_class, heal in (("paladin", "holy_light"), ("warlock", "healthstone"), ("paladin", "lay_on_hands")):
        _, target, totals, log = _cast_from_both_seats("warrior", "execute", target_class, heal, hp=199)
        healed = totals["target"]["healing"]
        assert healed > 0, heal
        assert totals["caster"]["damage"] > 0 and refused not in log, heal
        assert target["hp"] == 199 + healed - totals["caster"]["damage"], heal

    # Exactly 20% is too healthy, and an HP cost paid this turn does not help.
    for target_class, reply, hp in (("paladin", _DEF_PASS, 200), ("paladin", "holy_light", 200),
                                    ("warlock", "dark_pact", 240), ("shaman", "astral_shift", 400)):
        _, target, totals, log = _cast_from_both_seats("warrior", "execute", target_class, reply, hp=hp)
        assert refused in log and totals["caster"]["damage"] == 0, reply
        if reply in {"dark_pact", "astral_shift"}:
            assert target["hp"] < 200, reply
    return True


def scenario_shadow_word_death_doubling_reads_turn_start_hp() -> bool:
    def cast(target_class, reply, hp):
        caster, target, totals, log = _cast_from_both_seats("priest", "death", target_class, reply, hp=hp)
        dealt = totals["caster"]["damage"]
        assert target["hp"] == hp + totals["target"]["healing"] - dealt, reply
        assert 1000 - caster["hp"] == dealt, "The backlash must match the damage dealt"
        assert f"suffers {dealt} Shadow damage from the backlash" in log, reply
        return dealt

    for target_class, heal in (("priest", "flash_heal"), ("paladin", "holy_light")):
        base = cast(target_class, _DEF_PASS, 200)
        assert cast(target_class, _DEF_PASS, 199) == 2 * base
        # Doubled although the heal takes the target over 20%, never at exactly 20%.
        assert cast(target_class, heal, 199) == 2 * base, heal
        assert cast(target_class, heal, 200) == base, heal

    # Dark Pact takes the Warlock under 20% this turn, which must not double the hit.
    results = {}
    for hp in (240, 199):
        _, target, _, log = _cast_from_both_seats("priest", "death", "warlock", "dark_pact", hp=hp)
        assert target["hp"] < 200
        results[hp] = int(re.search(r"Shadow Word: Death.*?Deals (\d+) Shadow damage", log)[1])
    assert results[199] == 2 * results[240] > 0
    return True


def scenario_caster_hp_checks_read_turn_start_hp() -> bool:
    # No ability changes an enemy's HP before they cast, so a stand-in for
    # Healthstone does. It only comes first when the target is player 1.
    def cast(hp, moved_to, *, trinket=None, requires=None):
        def move_enemy_hp(ctx):
            ctx.target.res.hp = moved_to
            return {"damage": 0, "healing": 0, "log": "", "ability_id": ctx.ability_id}

        with patch.dict(resolver.SPECIAL_ABILITY_HANDLERS, {"healthstone": move_enemy_hp}), \
             patch.dict(ABILITIES["basic_attack"], {"requires_actor_hp_below": requires}):
            _, _, totals, _ = _cast_from_both_seats(
                "warrior", "basic_attack", "warlock", "healthstone",
                hp=1000, caster_hp=hp, items={"trinket": trinket} if trinket else None,
            )
        return totals["caster"]["damage"]

    for trinket, multiplier, active, inactive in (("focus_charm", 1.10, 701, 700), ("rage_crystal", 1.15, 299, 300)):
        plain = cast(inactive, active, trinket=trinket)
        assert plain > 0 and cast(active, inactive, trinket=trinket) == int(plain * multiplier) > plain, trinket
    assert cast(499, 500, requires=0.5) > 0 and cast(500, 499, requires=0.5) == 0
    return True


def scenario_weapon_damage_school_resolution() -> bool:
    for resistance in ("fire_resist", "shadow_resist"):
        wand = make_match("mage", "warrior", {"weapon": "wand_of_fire"}, seed=9853)
        actor, target = wand.state.values()
        target.stats.update({"def": 0, "magic_resist": 0, resistance: 40})
        expected = 1 if resistance == "fire_resist" else 2
        for turn, action in enumerate(("basic_attack", "basic_attack", _DEF_PASS), 1):
            if turn == 2:
                # Refresh must repair a pre-existing Burn without a subschool.
                effects.get_effect(target, "burn").pop("subschool")
            submit_turn(wand, action, _DEF_PASS)
            burns = [fx for fx in target.effects if fx["id"] == "burn"]
            assert len(burns) == 1
            burn = burns[0]
            assert (burn["school"], burn["subschool"], burn["source_sid"]) == ("magical", "fire", actor.sid)
            assert burn["duration"] == (2 if turn < 3 else 1)
            assert _turn_lines(wand, turn)[-1] == f"{participant_ref(target.sid)} suffers {expected} Fire damage from Burn."

        blades = make_match("mage", "warrior", {"weapon": "void_blades"}, seed=9853)
        actor, target = blades.state.values()
        target.stats.update({"def": 0, "magic_resist": 0, resistance: 40})
        before = target.res.hp
        submit_turn(blades, "basic_attack", _DEF_PASS)
        expected = 5 if resistance == "shadow_resist" else 10
        lines = _turn_lines(blades, 1)
        assert lines[0].endswith("Deals 5 Physical damage.")
        assert lines[1].endswith(f"Deals {expected} Shadow damage.")
        assert "cast Pass Turn." in lines[2]
        assert before - target.res.hp == blades.combat_totals[actor.sid]["damage"] == 5 + expected

    for weapon in ("void_blades", "wand_of_fire"):
        match = make_match("mage", "warrior", {"weapon": weapon}, seed=9853)
        actor, target = match.state.values()
        target.effects.append({"id": "magic_immunity", "flags": {"immune_magic": True}})
        submit_turn(match, "basic_attack", _DEF_PASS)
        lines = _turn_lines(match, 1)
        assert "Physical damage" in lines[0]
        assert not any("Shadow damage" in line or "Fire damage" in line for line in lines)
    return True


def scenario_subschool_metadata_and_templates() -> bool:
    direct_expectations = {
        "fireball": "fire",
        "arcane_shot": "arcane",
        "wrath": "nature",
        "mind_blast": "shadow",
        "judgment": "holy",
    }
    for ability_id, subschool in direct_expectations.items():
        ability = ABILITIES[ability_id]
        assert ability.get("school") == "magical", f"{ability_id} should be magical"
        assert ability.get("subschool") == subschool, f"{ability_id} should be tagged as {subschool}"

    effect_expectations = {
        "ring_of_ice_freeze": "frost",
        "iceblock": "frost",
        "divine_shield": "holy",
        "power_word_shield": "holy",
        "feared": "shadow",
    }
    for effect_id, subschool in effect_expectations.items():
        effect = EFFECT_TEMPLATES[effect_id]
        assert effect.get("school") == "magical", f"{effect_id} should be magical"
        assert effect.get("subschool") == subschool, f"{effect_id} should be tagged as {subschool}"

    no_subschool_magical = ("turtle", "innervate", "dark_pact", "healthstone", "unending_resolve")
    for ability_id in no_subschool_magical:
        ability = ABILITIES[ability_id]
        assert ability.get("school") == "magical", f"{ability_id} should stay magical"
        assert "subschool" not in ability, f"{ability_id} should intentionally remain without subschool"

    assert PETS["imp"].get("subschool") == "fire", "Imp should be tagged as fire"
    assert PETS["emerald_serpent"].get("subschool") == "nature", "Emerald Serpent should be tagged as nature"
    return True


def scenario_subschool_event_plumbing_for_dots_and_passives() -> bool:
    match = make_match("hunter", "warrior", p1_items={"weapon": "thunderfury"}, seed=5001)
    hunter_sid, warrior_sid = match.players
    hunter = match.state[hunter_sid]
    warrior = match.state[warrior_sid]

    # DoT runtime copies should preserve school + subschool metadata from data templates.
    submit_turn(match, "wildfire_bomb", _DEF_PASS)
    burn = next((fx for fx in warrior.effects if fx.get("id") == "wildfire_burn"), None)
    assert burn is not None, "Wildfire Burn should be applied"
    assert burn.get("school") == "magical", "Wildfire Burn should stay magical"
    assert burn.get("subschool") == "fire", "Wildfire Burn should preserve fire subschool"

    # Triggered passive damage events should carry subschool metadata through the shared payload.
    lightning_effect = {
        "type": "item_passive",
        "source_item": "Thunderfury",
        "passive": {
            "type": "lightning_blast",
            "trigger": "on_hit",
            "chance": 1.0,
            "scaling": {"atk": 0.5},
            "dice": "d3",
            "school": "magical",
            "subschool": "nature",
        },
    }
    hunter.effects.append(lightning_effect)
    _, _, _, _, damage_events = effects.trigger_on_hit_passives(
        hunter,
        warrior,
        base_damage=10,
        damage_type="physical",
        rng=random.Random(777),
        ability=ABILITIES["overpower"],
        include_strike_again=False,
    )
    assert any(
        evt.get("school") == "magical" and evt.get("subschool") == "nature"
        for evt in damage_events
    ), "Thunderfury lightning blast event should carry magical/nature"
    return True


def scenario_direct_damage_dot_inherits_ability_subschool() -> bool:
    ability_id = "test_direct_dot_subschool_fallback"
    effect_id = "test_direct_dot_no_subschool"
    ABILITIES[ability_id] = {
        "name": "Fallback Arcane Lash",
        "requires_target": True,
        "cannot_miss": True,
        "flat_damage": 8,
        "damage_type": "magic",
        "school": "magical",
        "subschool": "arcane",
        "dot": {"id": effect_id, "duration": 2, "from_dealt_damage": True},
        "tags": ["attack", "spell"],
    }
    EFFECT_TEMPLATES[effect_id] = {
        "type": "dot",
        "name": "Fallback Arcane Lash DoT",
        "duration": 2,
        "category": "dot",
        "school": "magical",
        "tick_damage": 1,
    }

    try:
        match = make_match("mage", "warrior", seed=5002)
        mage_sid, warrior_sid = match.players
        warrior = match.state[warrior_sid]

        submit_turn(match, ability_id, _DEF_PASS)
        dot = next((fx for fx in warrior.effects if fx.get("id") == effect_id), None)
        assert dot is not None, "Direct-damage ability should apply the configured DoT"
        assert dot.get("school") == "magical", "DoT school should remain magical"
        assert dot.get("subschool") == "arcane", "DoT should inherit ability-level arcane subschool fallback"

        summary = effects.end_of_turn(warrior, [], "Warrior")
        sources = summary.get("damage_sources", [])
        assert any(
            src.get("effect_id") == effect_id
            and src.get("school") == "magical"
            and src.get("subschool") == "arcane"
            for src in sources
        ), "DoT ticks should preserve inherited magical subschool metadata"
        return True
    finally:
        ABILITIES.pop(ability_id, None)
        EFFECT_TEMPLATES.pop(effect_id, None)


def scenario_true_aoe_school_subschool_propagation() -> bool:
    magical_aoe_id = "test_arcane_storm_aoe"
    physical_aoe_id = "test_slam_wave_aoe"
    magical_effect_id = "test_arcane_storm_burn"
    ABILITIES[magical_aoe_id] = {
        "name": "Arcane Storm",
        "requires_target": True,
        "target_mode": "aoe_enemy",
        "cannot_miss": True,
        "flat_damage": 10,
        "damage_type": "magic",
        "school": "magical",
        "subschool": "arcane",
        "dot": {"id": magical_effect_id, "duration": 2, "from_dealt_damage": True},
        "tags": ["attack", "spell", "aoe"],
    }
    ABILITIES[physical_aoe_id] = {
        "name": "Slam Wave",
        "requires_target": True,
        "target_mode": "aoe_enemy",
        "cannot_miss": True,
        "flat_damage": 10,
        "damage_type": "physical",
        "dot": {"id": "dragon_roar_bleed", "duration": 2, "from_dealt_damage": True},
        "tags": ["attack", "physical", "aoe"],
    }
    EFFECT_TEMPLATES[magical_effect_id] = {
        "type": "dot",
        "name": "Arcane Storm Burn",
        "duration": 2,
        "category": "dot",
        "school": "magical",
        "tick_damage": 1,
    }

    try:
        match = make_match("mage", "warlock", seed=5003)
        mage_sid, warlock_sid = match.players
        warlock = match.state[warlock_sid]
        warlock.pets["p2_imp_2"] = PetState(id="p2_imp_2", template_id="imp", name="Imp", owner_sid=warlock_sid, hp=40, hp_max=40)
        warlock.pets["p2_imp_1"] = PetState(id="p2_imp_1", template_id="imp", name="Imp", owner_sid=warlock_sid, hp=40, hp_max=40)

        champion_hp_before = warlock.res.hp
        submit_turn(match, magical_aoe_id, _DEF_PASS)
        turn_one_lines = _turn_lines(match, 1)
        assert warlock.res.hp < champion_hp_before, "AoE should damage champion target"
        action_log_idx = next((i for i, line in enumerate(turn_one_lines) if "cast Arcane Storm" in line), -1)
        pet1_log_idx = next((i for i, line in enumerate(turn_one_lines) if f"hits {participant_ref(warlock_sid)}'s Imp (imp1)" in line), -1)
        pet2_log_idx = next((i for i, line in enumerate(turn_one_lines) if f"hits {participant_ref(warlock_sid)}'s Imp (imp2)" in line), -1)
        assert action_log_idx >= 0, "AoE action log should be present"
        assert pet1_log_idx >= 0 and pet2_log_idx >= 0, "AoE should fan out to both pets"
        assert action_log_idx < pet1_log_idx < pet2_log_idx, "AoE pet fanout should remain deterministic"
        for index in (action_log_idx, pet1_log_idx, pet2_log_idx):
            assert "Arcane damage" in turn_one_lines[index]
        assert sum("Arcane damage from Arcane Storm Burn" in line for line in turn_one_lines) == 3

        champion_dot = next((fx for fx in warlock.effects if fx.get("id") == magical_effect_id), None)
        assert champion_dot is not None, "Champion should receive Arcane Storm DoT"
        assert champion_dot.get("school") == "magical"
        assert champion_dot.get("subschool") == "arcane"
        for pet_id in ("p2_imp_1", "p2_imp_2"):
            pet_dot = next((fx for fx in warlock.pets[pet_id].effects if fx.get("id") == magical_effect_id), None)
            assert pet_dot is not None, f"{pet_id} should receive Arcane Storm DoT"
            assert pet_dot.get("school") == "magical"
            assert pet_dot.get("subschool") == "arcane"

        submit_turn(match, physical_aoe_id, _DEF_PASS)
        champion_bleed = next((fx for fx in warlock.effects if fx.get("id") == "dragon_roar_bleed"), None)
        assert champion_bleed is not None, "Physical AoE should apply dragon_roar_bleed to champion"
        assert champion_bleed.get("school") == "physical"
        assert champion_bleed.get("subschool") is None
        for pet_id in ("p2_imp_1", "p2_imp_2"):
            pet_bleed = next((fx for fx in warlock.pets[pet_id].effects if fx.get("id") == "dragon_roar_bleed"), None)
            assert pet_bleed is not None, f"{pet_id} should receive dragon_roar_bleed"
            assert pet_bleed.get("school") == "physical"
            assert pet_bleed.get("subschool") is None
        return True
    finally:
        ABILITIES.pop(magical_aoe_id, None)
        ABILITIES.pop(physical_aoe_id, None)
        EFFECT_TEMPLATES.pop(magical_effect_id, None)


def scenario_high_risk_shields_absorbs_regression_pack() -> bool:
    layered_match = make_match("mage", "priest", seed=8101)
    target = layered_match.state[layered_match.players[1]]
    effects.apply_effect_by_id(target, "power_word_shield", overrides={"duration": 8})
    effects.add_absorb(target, 9, source_name="Power Word: Shield", effect_id="power_word_shield")
    effects.apply_effect_by_id(target, "ice_barrier", overrides={"duration": 8})
    effects.add_absorb(target, 6, source_name="Ice Barrier", effect_id="ice_barrier")

    panel_before = effects.build_effect_panel_payload(target)
    assert any(entry.get("name") == "Ice Barrier" for entry in panel_before["buffs_magical"]), "Ice Barrier should be visible in panel before consume"
    assert any(entry.get("name") == "Power Word: Shield" for entry in panel_before["buffs_magical"]), "Power Word: Shield should be visible in panel before consume"

    spill_1, absorbed_1, _ = effects.consume_absorbs(target, 4)
    assert spill_1 == 0 and absorbed_1 == 4, "Partial absorb should consume incoming damage"
    assert int(target.res.absorbs["ice_barrier"]["remaining"]) == 2, "Latest-cast absorb should be consumed first"
    panel_partial = effects.build_effect_panel_payload(target)
    assert any(entry.get("name") == "Ice Barrier" for entry in panel_partial["buffs_magical"]), "Partially consumed shield should remain visible in panel"

    spill_2, absorbed_2, _ = effects.consume_absorbs(target, 4)
    assert spill_2 == 0 and absorbed_2 == 4, "Second consume should continue through stacked absorbs"
    assert "ice_barrier" not in target.res.absorbs, "Fully consumed shield layer should be removed"
    assert int(target.res.absorbs["power_word_shield"]["remaining"]) == 7, "Overflow absorb should continue into the next shield layer"
    panel_after = effects.build_effect_panel_payload(target)
    assert not any(entry.get("name") == "Ice Barrier" for entry in panel_after["buffs_magical"]), "Fully consumed shield should be removed from panel"
    assert any(entry.get("name") == "Power Word: Shield" for entry in panel_after["buffs_magical"]), "Earlier stacked shield should remain visible while it still has absorb"

    multihit_match = make_match("mage", "priest", seed=8102)
    mage_sid, priest_sid = multihit_match.players
    mage = multihit_match.state[mage_sid]
    priest = multihit_match.state[priest_sid]
    mage.stats["acc"] = 999
    effects.apply_effect_by_id(priest, "power_word_shield", overrides={"duration": 8})
    effects.add_absorb(priest, 2, source_name="Power Word: Shield", effect_id="power_word_shield")
    effects.apply_effect_by_id(priest, "ice_barrier", overrides={"duration": 8})
    effects.add_absorb(priest, 2, source_name="Ice Barrier", effect_id="ice_barrier")
    submit_turn(multihit_match, "arcane_barrage", _DEF_PASS)
    turn_lines = _turn_lines(multihit_match, 1)
    assert any("Hit 1:" in line and "Hit 2:" in line and "Hit 3:" in line for line in turn_lines), "Arcane Barrage should remain a multi-hit damage path"
    assert "ice_barrier" not in priest.res.absorbs and "power_word_shield" not in priest.res.absorbs, "Multi-hit damage should deplete small stacked absorbs across hits"

    sov_match = make_match("paladin", "warrior", seed=8103)
    pal_sid, war_sid = sov_match.players
    submit_turn(sov_match, "shield_of_vengeance", _DEF_PASS)
    paladin = sov_match.state[pal_sid]
    enemy = sov_match.state[war_sid]
    sov_absorb = int(paladin.res.absorbs.get("shield_of_vengeance", {}).get("remaining", 0) or 0)
    assert sov_absorb > 0, "Shield of Vengeance absorb layer should exist after cast"
    effects.consume_absorbs(paladin, sov_absorb)
    assert "shield_of_vengeance" not in paladin.res.absorbs, "Shield of Vengeance absorb layer should clear when fully consumed"
    assert not any(entry.get("name") == "Shield of Vengeance" for entry in effects.build_effect_panel_payload(paladin)["buffs_magical"]), "Shield of Vengeance should be removed from panel after full consume"
    enemy_hp_before = enemy.res.hp
    submit_turn(sov_match, _DEF_PASS, _DEF_PASS)
    explosion_seen = any("Shield of Vengeance explodes!" in line for line in _turn_lines(sov_match, 2))
    if not explosion_seen:
        submit_turn(sov_match, _DEF_PASS, _DEF_PASS)
        explosion_seen = any("Shield of Vengeance explodes!" in line for line in _turn_lines(sov_match, 3))
    assert explosion_seen, "Shield of Vengeance explosion should still trigger after full absorb consumption"
    assert enemy.res.hp < enemy_hp_before, "Shield of Vengeance explosion should still deal damage after shield fully absorbs"
    return True


def scenario_step2_absorb_shield_contracts() -> bool:
    layered = make_match("mage", "priest", seed=8611)
    target = layered.state[layered.players[1]]
    effects.apply_effect_by_id(target, "power_word_shield", overrides={"duration": 8})
    effects.add_absorb(target, 10, source_name="Power Word: Shield", effect_id="power_word_shield")
    effects.apply_effect_by_id(target, "ice_barrier", overrides={"duration": 8})
    effects.add_absorb(target, 6, source_name="Ice Barrier", effect_id="ice_barrier")

    spill, absorbed, _ = effects.consume_absorbs(target, 4)
    assert spill == 0 and absorbed == 4, "Partial absorb should fully catch incoming damage"
    assert int(target.res.absorbs["ice_barrier"]["remaining"]) == 2, "Latest-cast absorb should be consumed first"
    assert any(entry.get("name") == "Ice Barrier" for entry in effects.build_effect_panel_payload(target)["buffs_magical"]), "Partially consumed shield should remain on the buff panel"

    spill, absorbed, _ = effects.consume_absorbs(target, 4)
    assert spill == 0 and absorbed == 4, "Second absorb consume should continue into the next layer"
    assert "ice_barrier" not in target.res.absorbs, "Fully consumed latest shield should be removed"
    assert int(target.res.absorbs["power_word_shield"]["remaining"]) == 8, "Overflow should continue through stacked shields"
    assert not any(entry.get("name") == "Ice Barrier" for entry in effects.build_effect_panel_payload(target)["buffs_magical"]), "Fully consumed shield should be removed from the buff panel"

    multihit = make_match("mage", "priest", seed=8612)
    mage, priest = _player_states(multihit)
    mage.stats["acc"] = 999
    effects.apply_effect_by_id(priest, "power_word_shield", overrides={"duration": 8})
    effects.add_absorb(priest, 3, source_name="Power Word: Shield", effect_id="power_word_shield")
    effects.apply_effect_by_id(priest, "ice_barrier", overrides={"duration": 8})
    effects.add_absorb(priest, 3, source_name="Ice Barrier", effect_id="ice_barrier")
    submit_turn(multihit, "arcane_barrage", _DEF_PASS)
    turn_lines = _turn_lines(multihit, 1)
    assert any("Hit 1:" in line and "Hit 2:" in line and "Hit 3:" in line for line in turn_lines), "Arcane Barrage should remain the multi-hit path for absorb coverage"
    assert "ice_barrier" not in priest.res.absorbs and "power_word_shield" not in priest.res.absorbs, "Multi-hit damage should consume stacked absorbs across hits"

    sov_match = make_match("paladin", "warrior", seed=8613)
    pal_sid, war_sid = sov_match.players
    submit_turn(sov_match, "shield_of_vengeance", _DEF_PASS)
    paladin = sov_match.state[pal_sid]
    enemy = sov_match.state[war_sid]
    sov_absorb = int(paladin.res.absorbs.get("shield_of_vengeance", {}).get("remaining", 0) or 0)
    effects.consume_absorbs(paladin, sov_absorb)
    assert "shield_of_vengeance" not in paladin.res.absorbs, "Fully consumed SoV absorb layer should be removed"
    assert not any(entry.get("name") == "Shield of Vengeance" for entry in effects.build_effect_panel_payload(paladin)["buffs_magical"]), "Fully consumed SoV should be removed from the buff panel"
    enemy_hp_before = enemy.res.hp
    submit_turn(sov_match, _DEF_PASS, _DEF_PASS)
    assert any("Shield of Vengeance explodes!" in line for line in _turn_lines(sov_match, 2)), "SoV explosion should still occur after full absorb consumption"
    assert enemy.res.hp < enemy_hp_before, "SoV explosion should still deal damage after shield fully absorbs"
    return True


def scenario_high_risk_end_of_turn_lethal_ordering_pack() -> bool:
    dot_pet_match = make_match("hunter", "warlock", seed=8201)
    hunter_sid, warlock_sid = dot_pet_match.players
    hunter = dot_pet_match.state[hunter_sid]
    warlock = dot_pet_match.state[warlock_sid]
    submit_turn(dot_pet_match, "call_serpent", "agony")
    hunter.res.hp = 1
    warlock.res.hp = warlock.res.hp_max
    submit_turn(dot_pet_match, _DEF_PASS, _DEF_PASS)
    turn_lines = _turn_lines(dot_pet_match, 2)
    pet_idx = next(i for i, line in enumerate(turn_lines) if "Emerald Serpent" in line and ("melees the target" in line or "breathes lightning" in line))
    dot_idx = next(i for i, line in enumerate(turn_lines) if "suffers" in line and "Agony" in line)
    assert pet_idx < dot_idx, "Pet phase should run before DoT ticks in end-of-turn ordering"

    sov_match = make_match("paladin", "warrior", seed=8202)
    pal_sid, war_sid = sov_match.players
    submit_turn(sov_match, "shield_of_vengeance", _DEF_PASS)
    sov_fx = next(fx for fx in sov_match.state[pal_sid].effects if fx.get("id") == "shield_of_vengeance")
    sov_fx["absorbed"] = 20
    sov_match.state[war_sid].res.hp = 20
    submit_turn(sov_match, _DEF_PASS, _DEF_PASS)
    submit_turn(sov_match, _DEF_PASS, _DEF_PASS)
    sov_turn = _turn_lines(sov_match, 3)
    explosion_idx = next(i for i, line in enumerate(sov_turn) if "Shield of Vengeance explodes!" in line)
    summary_idx = next((i for i, line in enumerate(sov_turn) if line.startswith("Post-Combat Summary|")), -1)
    if summary_idx != -1:
        winner_idx = next(i for i, line in enumerate(sov_turn) if "wins the duel." in line)
        assert explosion_idx < summary_idx < winner_idx, "Shield of Vengeance explosion lethal should resolve before summary/winner logs"

    double_ko_match = make_match("priest", "warlock", seed=8203)
    p1_sid, p2_sid = double_ko_match.players
    p1 = double_ko_match.state[p1_sid]
    p2 = double_ko_match.state[p2_sid]
    p1.res.hp = 1
    p2.res.hp = 1
    effects.apply_effect_by_id(p1, "agony", overrides={"duration": 1, "tick_damage": 1, "source_sid": p2_sid, "dot_mode": "fixed"})
    effects.apply_effect_by_id(p2, "agony", overrides={"duration": 1, "tick_damage": 1, "source_sid": p1_sid, "dot_mode": "fixed"})
    submit_turn(double_ko_match, _DEF_PASS, _DEF_PASS)
    assert double_ko_match.phase == "ended" and double_ko_match.winner is None, "Simultaneous end-of-turn lethals should remain a true double KO"
    assert "Double KO. No winner." in _turn_lines(double_ko_match, 1), "Double KO message should appear only after end-of-turn systems complete"
    return True


def scenario_step2_end_of_turn_lethal_ordering_contracts() -> bool:
    pet_kill = make_match("hunter", "warlock", seed=8621)
    hunter_sid, warlock_sid = pet_kill.players
    submit_turn(pet_kill, "call_serpent", _DEF_PASS)
    pet_kill.state[warlock_sid].res.hp = 4
    submit_turn(pet_kill, _DEF_PASS, _DEF_PASS)
    pet_turn = _turn_lines(pet_kill, 2)
    pet_idx = next(i for i, line in enumerate(pet_turn) if "Emerald Serpent" in line and ("melees the target" in line or "breathes lightning" in line))
    summary_idx = next(i for i, line in enumerate(pet_turn) if line.startswith("Post-Combat Summary|"))
    winner_idx = next(i for i, line in enumerate(pet_turn) if "wins the duel." in line)
    assert pet_idx < summary_idx < winner_idx, "Pet lethal should resolve before summary and winner logs"

    dot_kill = make_match("priest", "warlock", seed=8622)
    priest_sid, warlock_sid = dot_kill.players
    warlock = dot_kill.state[warlock_sid]
    warlock.res.hp = 1
    effects.apply_effect_by_id(warlock, "agony", overrides={"duration": 1, "tick_damage": 1, "source_sid": priest_sid, "dot_mode": "fixed"})
    submit_turn(dot_kill, _DEF_PASS, _DEF_PASS)
    dot_turn = _turn_lines(dot_kill, 1)
    dot_idx = next(i for i, line in enumerate(dot_turn) if "suffers" in line and "Agony" in line)
    summary_idx = next(i for i, line in enumerate(dot_turn) if line.startswith("Post-Combat Summary|"))
    winner_idx = next(i for i, line in enumerate(dot_turn) if "wins the duel." in line)
    assert dot_idx < summary_idx < winner_idx, "DoT lethal should resolve before summary and winner logs"

    sov_kill = make_match("paladin", "warrior", seed=8623)
    pal_sid, war_sid = sov_kill.players
    submit_turn(sov_kill, "shield_of_vengeance", _DEF_PASS)
    sov_fx = next(fx for fx in sov_kill.state[pal_sid].effects if fx.get("id") == "shield_of_vengeance")
    sov_fx["absorbed"] = 8
    sov_kill.state[war_sid].res.hp = 8
    submit_turn(sov_kill, _DEF_PASS, _DEF_PASS)
    submit_turn(sov_kill, _DEF_PASS, _DEF_PASS)
    sov_turn = _turn_lines(sov_kill, 3)
    explosion_idx = next(i for i, line in enumerate(sov_turn) if "Shield of Vengeance explodes!" in line)
    summary_idx = next(i for i, line in enumerate(sov_turn) if line.startswith("Post-Combat Summary|"))
    winner_idx = next(i for i, line in enumerate(sov_turn) if "wins the duel." in line)
    assert explosion_idx < summary_idx < winner_idx, "SoV lethal should resolve before summary and winner logs"

    double_ko = make_match("priest", "warlock", seed=8624)
    p1_sid, p2_sid = double_ko.players
    double_ko.state[p1_sid].res.hp = 1
    double_ko.state[p2_sid].res.hp = 1
    effects.apply_effect_by_id(double_ko.state[p1_sid], "agony", overrides={"duration": 1, "tick_damage": 1, "source_sid": p2_sid, "dot_mode": "fixed"})
    effects.apply_effect_by_id(double_ko.state[p2_sid], "agony", overrides={"duration": 1, "tick_damage": 1, "source_sid": p1_sid, "dot_mode": "fixed"})
    submit_turn(double_ko, _DEF_PASS, _DEF_PASS)
    final_turn = _turn_lines(double_ko, 1)
    dot_events = [i for i, line in enumerate(final_turn) if "suffers" in line and "Agony" in line]
    ko_idx = next(i for i, line in enumerate(final_turn) if line == "Double KO. No winner.")
    assert len(dot_events) == 2 and max(dot_events) < ko_idx, "Double KO should be determined after all end-of-turn lethal sources resolve"
    assert double_ko.phase == "ended" and double_ko.winner is None, "Double KO result should remain deterministic"
    return True


def scenario_phase0_early_pipeline_contract_lock() -> bool:
    stealth_match = make_match("rogue", "paladin", seed=9001)
    submit_turn(stealth_match, "vanish", "hammer_of_justice")
    turn_one = _turn_lines(stealth_match, 1)
    rogue = stealth_match.state[stealth_match.players[0]]
    assert _has_effect(rogue, "stealth"), "Stealth-at-start snapshot should preserve Vanish when same-turn stun is attempted"
    assert not _has_effect(rogue, "stunned"), "Same-turn stun should still miss when target is stealthed at turn start"
    assert any("Target is stealthed — Miss!" in line for line in turn_one), "Stealth miss log should remain visible on the action line"

    immediate_denial = make_match("warlock", "warrior", seed=9002)
    effects.apply_effect_by_id(immediate_denial.state[immediate_denial.players[0]], "feared", overrides={"duration": 1})
    submit_turn(immediate_denial, "teleport", _DEF_PASS)
    immediate_turn = _turn_lines(immediate_denial, 1)
    assert any("tries to use Demonic Circle: Teleport but is feared and cannot act." in line for line in immediate_turn), "Immediate-path denial should win over selection checks"
    assert not any("Demonic Circle is required." in line for line in immediate_turn), "Immediate-path selection-failure log should not replace denial"

    normal_denial = make_match("druid", "warrior", seed=9003)
    effects.apply_effect_by_id(normal_denial.state[normal_denial.players[0]], "feared", overrides={"duration": 1})
    submit_turn(normal_denial, "maul", _DEF_PASS)
    normal_turn = _turn_lines(normal_denial, 1)
    assert any("tries to use Maul but is feared and cannot act." in line for line in normal_turn), "Normal-path denial should win over form/selection errors"
    assert not any("wasn't in Bear Form" in line for line in normal_turn), "Normal-path selection-failure log should not replace denial"
    return True


def scenario_phase0_absorb_shield_contract_lock() -> bool:
    layered = make_match("mage", "priest", seed=9021)
    target = layered.state[layered.players[1]]
    effects.apply_effect_by_id(target, "power_word_shield", overrides={"duration": 8})
    effects.add_absorb(target, 9, source_name="Power Word: Shield", effect_id="power_word_shield")
    effects.apply_effect_by_id(target, "ice_barrier", overrides={"duration": 8})
    effects.add_absorb(target, 6, source_name="Ice Barrier", effect_id="ice_barrier")

    spill, absorbed, _ = effects.consume_absorbs(target, 4)
    assert spill == 0 and absorbed == 4, "Partial absorb should consume incoming damage without spill"
    assert int(target.res.absorbs["ice_barrier"]["remaining"]) == 2, "Latest-cast shield should be consumed first"
    assert any(entry.get("name") == "Ice Barrier" for entry in effects.build_effect_panel_payload(target)["buffs_magical"]), "Partially consumed shield should remain on panel"

    spill, absorbed, _ = effects.consume_absorbs(target, 4)
    assert spill == 0 and absorbed == 4, "Second absorb consume should continue from latest to earlier layer"
    assert "ice_barrier" not in target.res.absorbs, "Fully consumed latest shield should be removed"
    assert int(target.res.absorbs["power_word_shield"]["remaining"]) == 7, "Earlier shield should continue after latest shield is exhausted"
    assert not any(entry.get("name") == "Ice Barrier" for entry in effects.build_effect_panel_payload(target)["buffs_magical"]), "Fully consumed shield should be removed from panel"

    sov_match = make_match("paladin", "warrior", seed=9022)
    pal_sid, war_sid = sov_match.players
    submit_turn(sov_match, "shield_of_vengeance", _DEF_PASS)
    paladin = sov_match.state[pal_sid]
    enemy = sov_match.state[war_sid]
    sov_absorb = int(paladin.res.absorbs.get("shield_of_vengeance", {}).get("remaining", 0) or 0)
    effects.consume_absorbs(paladin, sov_absorb)
    assert "shield_of_vengeance" not in paladin.res.absorbs, "Fully consumed SoV absorb should be removed"
    assert not any(entry.get("name") == "Shield of Vengeance" for entry in effects.build_effect_panel_payload(paladin)["buffs_magical"]), "Fully consumed SoV should be removed from panel"
    hp_before = enemy.res.hp
    submit_turn(sov_match, _DEF_PASS, _DEF_PASS)
    assert any("Shield of Vengeance explodes!" in line for line in _turn_lines(sov_match, 2)), "SoV explosion should still fire after full absorb consumption"
    assert enemy.res.hp < hp_before, "SoV explosion should still deal damage after absorb depletion"
    return True


def scenario_phase0_end_of_turn_ordering_contract_lock() -> bool:
    pet_lethal = make_match("hunter", "warlock", seed=9031)
    hunter_sid, warlock_sid = pet_lethal.players
    submit_turn(pet_lethal, "call_serpent", _DEF_PASS)
    pet_lethal.state[warlock_sid].res.hp = 6
    submit_turn(pet_lethal, _DEF_PASS, _DEF_PASS)
    pet_turn = _turn_lines(pet_lethal, 2)
    pet_idx = next(i for i, line in enumerate(pet_turn) if "Emerald Serpent" in line and ("melees the target" in line or "breathes lightning" in line))
    summary_idx = next(i for i, line in enumerate(pet_turn) if line.startswith("Post-Combat Summary|"))
    winner_idx = next(i for i, line in enumerate(pet_turn) if "wins the duel." in line)
    assert pet_idx < summary_idx < winner_idx, "Pet phase should finish before summary and winner output"

    double_ko = make_match("priest", "warlock", seed=9032)
    p1_sid, p2_sid = double_ko.players
    double_ko.state[p1_sid].res.hp = 1
    double_ko.state[p2_sid].res.hp = 1
    effects.apply_effect_by_id(double_ko.state[p1_sid], "agony", overrides={"duration": 1, "tick_damage": 1, "source_sid": p2_sid, "dot_mode": "fixed"})
    effects.apply_effect_by_id(double_ko.state[p2_sid], "agony", overrides={"duration": 1, "tick_damage": 1, "source_sid": p1_sid, "dot_mode": "fixed"})
    submit_turn(double_ko, _DEF_PASS, _DEF_PASS)
    ko_turn = _turn_lines(double_ko, 1)
    dot_idxs = [i for i, line in enumerate(ko_turn) if "suffers" in line and "Agony" in line]
    ko_idx = next(i for i, line in enumerate(ko_turn) if line == "Double KO. No winner.")
    assert len(dot_idxs) == 2 and max(dot_idxs) < ko_idx, "Winner check should run only after end-of-turn damage systems finish"
    assert double_ko.phase == "ended" and double_ko.winner is None, "Double KO outcome should remain deterministic"
    return True


def scenario_phase0_normal_vs_immediate_parity_ordering_lock() -> bool:
    normal_unknown = make_match("warrior", "mage", seed=9051)
    submit_turn(normal_unknown, "totally_fake_ability", _DEF_PASS)
    normal_turn = _turn_lines(normal_unknown, 1)
    assert any("fumbles (unknown ability)." in line for line in normal_turn), "Normal-path unknown abilities should keep current fumble behavior"

    immediate_unknown = make_match("warlock", "warrior", seed=9052)
    effects.apply_effect_by_id(immediate_unknown.state[immediate_unknown.players[0]], "feared", overrides={"duration": 1})
    submit_turn(immediate_unknown, "totally_fake_ability", _DEF_PASS)
    immediate_turn = _turn_lines(immediate_unknown, 1)
    assert any("fumbles (unknown ability)." in line for line in immediate_turn), "Immediate-path unknown ability behavior should match current fumble behavior"
    assert not any("is feared and cannot act" in line for line in immediate_turn), "Unknown-ability fumble precedence should remain unchanged for immediate path"

    immediate_selection = make_match("warlock", "warrior", seed=9053)
    effects.apply_effect_by_id(immediate_selection.state[immediate_selection.players[0]], "feared", overrides={"duration": 1})
    submit_turn(immediate_selection, "teleport", _DEF_PASS)
    immediate_selection_turn = _turn_lines(immediate_selection, 1)
    assert any("tries to use Demonic Circle: Teleport but is feared and cannot act." in line for line in immediate_selection_turn), "Immediate-path denial should precede selection-failure logs"
    assert not any("Demonic Circle is required." in line for line in immediate_selection_turn), "Immediate-path selection-failure log should remain suppressed when denial applies"

    normal_selection = make_match("druid", "warrior", seed=9054)
    effects.apply_effect_by_id(normal_selection.state[normal_selection.players[0]], "feared", overrides={"duration": 1})
    submit_turn(normal_selection, "maul", _DEF_PASS)
    normal_selection_turn = _turn_lines(normal_selection, 1)
    assert any("tries to use Maul but is feared and cannot act." in line for line in normal_selection_turn), "Normal-path denial should precede selection-failure logs"
    assert not any("wasn't in Bear Form" in line for line in normal_selection_turn), "Normal-path selection-failure log should remain suppressed when denial applies"
    return True


def scenario_pet_overkill_caps_credit_and_resource_gains():
    for reverse in (False, True):
        match = make_match("warrior", "warlock", seed=123)
        warrior, warlock = _player_states(match)
        if reverse:
            match.players.reverse()
        submit_turn(match, *(("summon_imp", _DEF_PASS) if reverse else (_DEF_PASS, "summon_imp")))
        imp = _active_pet(warlock)
        assert imp.hp == 5
        submit_turn(match, *((_DEF_PASS, "cleave") if reverse else ("cleave", _DEF_PASS)))
        assert not warlock.pets and warlock.res.hp == warlock.res.hp_max - 8
        assert match.combat_totals[warrior.sid]["damage"] == warrior.res.rage == 13
        assert any("Imp" in line and "8 Physical damage" in damage_text(line)[0] for line in _turn_lines(match, 2))

        # An intercepted burst cannot credit either disease past the pet's last HP.
        match = make_match("death_knight", "hunter", seed=1)
        knight, hunter = _player_states(match)
        if reverse:
            match.players.reverse()
        boar = _guard_with_boar(hunter, hp=8)
        for disease in ("frost_fever", "blood_plague"):
            effects.apply_effect_by_id(boar, disease, overrides={"duration": 3, "tick_damage": 5, "source_sid": knight.sid})
        submit_turn(match, *((_DEF_PASS, "apocalypse") if reverse else ("apocalypse", _DEF_PASS)))
        assert hunter.res.hp == hunter.res.hp_max and not hunter.pets
        assert knight.res.runic_power == match.combat_totals[knight.sid]["damage"] == 8
        assert sum("dies." in line for line in match.log) == 1

        # A multi-hit drain on a dying guard still shows every roll but heals only the HP taken.
        match = make_match("rogue", "hunter", {"weapon": "twin_blades_azzinoth"}, seed=123)
        rogue, hunter = _player_states(match)
        rogue.res.hp = 10
        if reverse:
            match.players.reverse()
        _guard_with_boar(hunter, hp=1)
        with patch.dict(SOCKETS.ITEMS["twin_blades_azzinoth"]["passive"], {"chance": 0}):
            submit_turn(match, *((_DEF_PASS, "fury_of_azzinoth") if reverse else ("fury_of_azzinoth", _DEF_PASS)))
        assert rogue.res.hp == 11 and match.combat_totals[rogue.sid]["damage"] == 1
        assert not hunter.pets and hunter.res.hp == hunter.res.hp_max


def scenario_twin_blades_eligible_hits():
    blades = SOCKETS.ITEMS["twin_blades_azzinoth"]["passive"]
    assert (blades["chance"], blades["multiplier"]) == (0.3, 0.4)
    actor, target = _player_states(make_match("mage", "warrior", {"weapon": "twin_blades_azzinoth"}))
    rng = random.Random(42)
    before = rng.getstate()
    for spell, school in (("fireball", "magical"), ("cleave", "physical")):
        effects.trigger_on_hit_passives(actor, target, 10, school, rng, ability=ABILITIES[spell])
    assert rng.getstate() == before, "Ineligible hits must not spend a proc roll"
    effects.trigger_on_hit_passives(actor, target, 10, "physical", rng, ability=ABILITIES["basic_attack"])
    expected_rng = random.Random(42)
    expected_rng.random()
    assert rng.getstate() == expected_rng.getstate()
    with patch.dict(blades, {"chance": 1.0}), patch.object(resolver, "hit_chance", lambda *_: 100):
        for attack, defense, expected in (
            ("fireball", _DEF_PASS, 0), ("fireball", "die_by_sword", 0),
            ("cleave", _DEF_PASS, 0), ("basic_attack", "die_by_sword", 0),
            ("basic_attack", "blink", 0), ("basic_attack", _DEF_PASS, 1),
            ("fury_of_azzinoth", _DEF_PASS, 4),
        ):
            match = make_match("mage" if attack == "fireball" else "warrior",
                               "mage" if defense == "blink" else "warrior",
                               {"weapon": "twin_blades_azzinoth"}, seed=3)
            _, target = _player_states(match)
            if expected == 1:
                effects.add_absorb(target, 500, source_name="Test")
            submit_turn(match, attack, defense)
            lines = _turn_lines(match, 1)
            assert sum("strikes again" in line for line in lines) == expected, lines
            if expected == 1:
                assert target.res.hp == target.res.hp_max and sum("absorbed by Test" in line for line in lines) == 2
            if attack == "fireball" and defense == "die_by_sword":
                assert target.res.hp == target.res.hp_max - 5, lines


def scenario_physical_proc_immunity():
    # Even an unrestricted passive on a magical hit must respect its own damage school.
    match = make_match("mage", "warrior", seed=3)
    mage, warrior = _player_states(match)
    mage.effects.append({"type": "item_passive", "source_item": "Test",
                         "passive": {"type": "strike_again", "trigger": "on_hit", "chance": 1, "multiplier": 0.4}})
    with patch.object(resolver, "hit_chance", lambda *_: 100):
        submit_turn(match, "fireball", "die_by_sword")
    assert warrior.res.hp == warrior.res.hp_max - 5, list(match.log)
    assert match.combat_totals[mage.sid]["damage"] == 5


_WALL = 10 ** 6


def _armored_duel(actor_class, seat, *, items=None, enemy="mage", wall=_WALL):
    """A sure hit, in either seat, on an enemy with every kind of mitigation at once. Every die shows 2."""
    match = make_match(*(actor_class, enemy)[::seat], *(items, None)[::seat], seed=77)
    actor, target = _player_states(match)[::seat]
    actor.stats.update(acc=1000, crit=0)
    target.stats.update(crit=0, **{"def": wall, "physical_reduction": wall, "magic_resist": wall})
    target.stats.update(dict.fromkeys(SUBSCHOOL_RESISTANCE_STAT_BY_SUBSCHOOL.values(), wall))
    target.res.hp = target.res.hp_max = 1000
    if wall:
        # Both add up past the cap of 80%.
        for effect_id in ("barkskin", "iceblock_dr"):
            effects.apply_effect_by_id(target, "barkskin", overrides={"id": effect_id, "duration": 9, "value": 0.6})
        assert abs(effects.mitigation_multiplier(target) - 0.2) < 1e-9

    def turn(action, other=_DEF_PASS):
        submit_turn(match, *(action, other)[::seat], allow_overkill=True)
        return _turn_lines(match, match.turn)

    return match, actor, target, turn


def _armored_pet(owner, name="pet", template="frostsaber"):
    _add_pet(owner, name, template)
    pet = owner.pets[name]
    pet.hp = pet.hp_max = 300
    pet.stats.update(eva=0, **{"def": _WALL, "magic_resist": _WALL, "physical_reduction": _WALL})
    pet.action_consumed = True
    return pet


def _shown_damage(match, viewer):
    """Every damage number of this turn that the viewer sees, in the order of the log."""
    snap = SOCKETS.snapshot_for(match, viewer.sid)
    first = len(snap["log"]) - len(_turn_lines(match, match.turn))
    return [int(snap["log"][index][start:end].split()[0]) for index, ranges in sorted(snap["log_damage"].items())
            if index >= first for start, end, *_ in ranges]


def scenario_every_damaging_ability_deals_at_least_one() -> None:
    """Cast every damaging ability of every class, new ones included, against all mitigation at once."""
    covered = 0
    for ability_id, ability in ABILITIES.items():
        dot = ability.get("dot") or ability.get("battlefield")
        if "passive" in ability["tags"] or not (dot or resolver.ability_has_direct_damage(ability)):
            continue
        covered += 1
        weapon = ability.get("requires_weapon")
        for seat in (1, -1):
            match, actor, target, turn = _armored_duel(
                (ability.get("classes") or ["warrior"])[0], seat, items={"weapon": weapon} if weapon else None)
            pet = _armored_pet(target)
            for resource in ("mp", "energy", "rage", "runic_power"):
                setattr(actor.res, resource, getattr(actor.res, f"{resource}_max"))
            _ready_cast(actor, target, ability)
            target_hp = target.res.hp
            lines = turn(ability_id)
            if not resolver.ability_has_direct_damage(ability):
                lines += turn(_DEF_PASS)  # A DoT may wait for the next turn with its first tick.
            lost, pet_lost = target_hp - target.res.hp, 300 - pet.hp
            hits = ability.get("hits", 1)
            assert lost >= hits and (pet_lost >= hits or not resolver.is_aoe_ability(ability)), (ability_id, seat, lines)
            assert 0 not in _shown_damage(match, actor) and "Deals 0" not in " ".join(lines), (ability_id, seat, lines)
            assert match.combat_totals[actor.sid]["damage"] == lost + pet_lost, (ability_id, seat, lines)
    assert covered > 60, covered


def scenario_minimum_damage_keeps_formulas_shields_and_protection() -> None:
    # Wherever mitigation left any damage, it leaves exactly as much as before.
    match, _, target, _ = _armored_duel("warrior", 1, wall=0)
    for reduction in (0, 0.35, 0.8):
        target.effects = []
        effects.apply_effect_by_id(target, "barkskin", overrides={"duration": 9, "value": reduction})
        for defense in (0, 7, 40, 160, 1000):
            target.stats["def"] = defense
            for raw in range(61):
                old = int(int(raw * (40 / (40 + defense))) * (1.0 - reduction))
                assert effects.mitigate_damage(raw, target, "physical") == (max(1, old) if raw else 0), (raw, defense, reduction)
    assert effects.mitigate_damage(-3, target, "physical") <= 0

    def strike(**fields):
        return {"name": "Test Strike", "classes": ["warrior"], "tags": ["attack", "physical"], "cost": {}, "cooldown": 0,
                "school": "physical", "damage_type": "physical", **fields}

    with patch.dict(ABILITIES, three_hits=strike(flat_damage=5, hits=3), no_damage=strike(flat_damage=0)):
        for seat in (1, -1):
            # Every hit counts for itself.
            match, warrior, target, turn = _armored_duel("warrior", seat)
            line = " ".join(turn("three_hits"))
            assert damage_text(line)[0].count("Deals 1 Physical damage") == 3 and target.res.hp == 997, line
            # A shield takes what mitigation left, so it can still stop all of it.
            for shield, hp, left in ((50, 1000, 47), (2, 999, 0)):
                match, warrior, target, turn = _armored_duel("warrior", seat)
                effects.add_absorb(target, shield, source_name="Test Shield")
                turn("three_hits")
                assert (target.res.hp, effects.absorb_total(target)) == (hp, left)
                assert match.combat_totals[warrior.sid]["damage"] == 1000 - hp
            # An ability without damage stays without damage.
            match, _, target, turn = _armored_duel("warrior", seat)
            lines = turn("no_damage")
            assert target.res.hp == 1000 and not _shown_damage(match, target), lines
            # A miss, a dodge and immunity still deal nothing, to the hit and to a tick.
            for protection in ("miss", "blink", "evasion", "divine_shield", "die_by_sword", "cyclone"):
                match, warrior, target, turn = _armored_duel("warrior", seat)
                effects.apply_effect_by_id(target, "rake", overrides={"duration": 4, "source_sid": warrior.sid, "tick_damage": 5})
                if protection != "miss":
                    effects.apply_effect_by_id(target, protection, overrides={"duration": 2})
                with patch.object(resolver, "hit_chance", lambda *_, hits=protection != "miss": 100 * hits):
                    lines = turn("three_hits")
                ticks = protection in ("miss", "blink", "evasion")
                assert target.res.hp == 1000 - ticks and effects.has_effect(target, "rake"), (protection, lines)
                assert match.combat_totals[warrior.sid]["damage"] == ticks, (protection, lines)


def scenario_minimum_damage_for_ticks_pets_and_items() -> None:
    for seat in (1, -1):
        # Bleeds, burns and magical DoTs, on the champion and on a pet.
        match, warrior, target, turn = _armored_duel("warrior", seat)
        pet = _armored_pet(target)
        ticking = ("rake", "burn", "moonfire", "frost_fever")
        for bearer in (target, pet):
            for effect_id in ticking:
                effects.apply_effect_by_id(bearer, effect_id, overrides={"duration": 4, "tick_damage": 3, "source_sid": warrior.sid})
        lines = turn(_DEF_PASS)
        assert (1000 - target.res.hp, 300 - pet.hp) == (len(ticking),) * 2, lines
        assert match.combat_totals[warrior.sid]["damage"] == 2 * len(ticking)

        # Pets, against a champion and against the pet that guards them.
        for guarded in (False, True):
            match, hunter, target, turn = _armored_duel("hunter", seat, enemy="hunter")
            _add_pet(hunter, "cat", "frostsaber")
            hunter.pets["cat"].stats["acc"] = 1000
            guard = None
            if guarded:
                guard = _guard_with_boar(target, hp=300)
                guard.stats.update(**{"def": _WALL, "magic_resist": _WALL})
                guard.action_consumed = True
            lines = turn(_DEF_PASS)
            lost = (1000 - target.res.hp, 300 - guard.hp if guard else 0)
            assert min(lost) == 0 and max(lost) >= 1 and bool(lost[1]) == guarded, (guarded, lines)
            assert set(_shown_damage(match, hunter)) == {1}, lines

        # Equipment. Each item adds its own packets to the 1 damage of the hit itself.
        for actor_class, action, item, packets in (
            ("warrior", "basic_attack", "void_blades", 1),
            ("warrior", "basic_attack", "thunderfury", 1),
            ("warrior", "basic_attack", "wand_of_fire", 1),
            ("rogue", "basic_attack", "steel_daggers", 1),
            ("warrior", "basic_attack", "twin_blades_azzinoth", 1),
            ("warrior", "rampage", "twin_blades_azzinoth", 2),
            ("mage", "fireball", "dragonwrath", 1),
            ("mage", "arcane_barrage", "dragonwrath", 3),
        ):
            match, actor, target, turn = _armored_duel(actor_class, seat, items={"weapon": item})
            actor.res.rage = actor.res.rage_max
            _ready_cast(actor, target, ABILITIES[action])
            rng = random.Random(5)
            rng.random = lambda: 0.0
            with patch.object(resolver, "rng_for", lambda *_, rng=rng: rng), patch.object(resolver, "hit_chance", lambda *_: 100):
                lines = turn(action)
            hits = ABILITIES[action].get("hits", 1)
            assert _shown_damage(match, actor) == [1] * (hits + packets), (item, action, lines)
            assert 1000 - target.res.hp == hits + packets == match.combat_totals[actor.sid]["damage"], (item, action, lines)

        # Vial of Shadows and Chaos Bane strike a champion and their pet on turn 5.
        for slot, item in (("trinket", "vial_of_shadows"), ("weapon", "shadowmourne")):
            match, warrior, target, turn = _armored_duel("warrior", seat, items={slot: item})
            pet = _armored_pet(target)
            for _ in range(5):
                pet.action_consumed = True
                before = target.res.hp, pet.hp
                lines = turn(_DEF_PASS)
            assert (before[0] - target.res.hp, before[1] - pet.hp) == (1, 1), (item, lines)

        # The caster's own penalty cannot round a hit away either: 0.9 of 1 is still 1.
        match, mage, target, turn = _armored_duel("mage", seat, items={"armor": "challengers_chestplate"}, wall=0)
        mage.res.mp = mage.res.mp_max // 4
        mage.stats["atk"] = 0
        assert effects.challenger_resource_stance_mode(mage) == "wrath"
        with patch.object(resolver, "roll", lambda *_: 1):
            lines = turn("basic_attack")
        assert target.res.hp == 999, lines


def scenario_minimum_damage_feeds_gains_lifesteal_and_totals() -> None:
    """What a cast earns still comes from the damage that it really dealt."""
    for seat in (1, -1):
        # Rage and Runic Power from damage: 1 for the champion and 1 for their pet.
        for actor_class, ability_id, resource in (("warrior", "cleave", "rage"), ("death_knight", "blood_boil", "runic_power")):
            for shield in (0, 50):
                match, actor, target, turn = _armored_duel(actor_class, seat)
                pet = _armored_pet(target)
                if shield:
                    effects.add_absorb(target, shield, source_name="Test Shield")
                actor.res.rage = 50 if resource == "rage" else 0
                cost = ABILITIES[ability_id]["cost"].get(resource, 0)
                before = getattr(actor.res, resource)
                lines = turn(ability_id)
                dealt = (1000 - target.res.hp) + (300 - pet.hp)
                # Blood Boil's disease has ticked by now too. Its first hit is what pays.
                earned = 2 if resource == "runic_power" or not shield else 1
                assert getattr(actor.res, resource) == before - cost + earned, (ability_id, shield, lines)
                assert match.combat_totals[actor.sid]["damage"] == dealt, (ability_id, shield, lines)
        # Lifesteal heals for the HP that was taken, and nothing for what a shield took.
        for actor_class, ability_id, items, hits in (
            ("warlock", "drain_life", None, 1), ("warrior", "fury_of_azzinoth", {"weapon": "twin_blades_azzinoth"}, 4),
        ):
            for shield in (0, 50):
                match, actor, target, turn = _armored_duel(actor_class, seat, items=items)
                actor.res.hp = 20
                if shield:
                    effects.add_absorb(target, shield, source_name="Test Shield")
                lines = turn(ability_id)
                dealt = 1000 - target.res.hp
                assert (dealt == 0) == bool(shield) and (shield or dealt >= hits), (ability_id, lines)
                totals = match.combat_totals[actor.sid]
                assert (actor.res.hp - 20, totals["healing"], totals["damage"]) == (dealt,) * 3, (ability_id, shield, lines)
        # So does a DoT with lifesteal.
        match, priest, target, turn = _armored_duel("priest", seat)
        priest.res.hp = 20
        turn("vampiric_touch")
        lines = turn(_DEF_PASS)
        totals = match.combat_totals[priest.sid]
        assert totals["damage"] == 1000 - target.res.hp >= 1, lines
        assert priest.res.hp - 20 == totals["healing"], lines
