"""DoT/HoT regression scenarios (ticks, ramps, dot healing, HoTs).

Moved verbatim from tests/regression_suite.py; registered in
tests/regression/registry.py, which preserves the original run order.
"""
from __future__ import annotations

import random
import re
from unittest.mock import patch

from harness import (
    ABILITIES,
    PET_AI,
    PetState,
    SOCKETS,
    _has_effect,
    _player_states,
    _turn_lines,
    effects,
    make_match,
    resolver,
    submit_turn,
)
from games.duel.engine.combat_log import participant_ref
from games.duel.engine import periodic_items

from .helpers import (
    _DEF_PASS,
    _active_pet,
    _add_pet,
    _guard_with_boar,
)


def scenario_hunter_wildfire_arcane_proc() -> bool:
    match = make_match("hunter", "warrior", seed=123)
    hunter = match.state[match.players[0]]

    submit_turn(match, "wildfire_bomb", _DEF_PASS)
    arcane_proc = next((fx for fx in hunter.effects if fx.get("id") == "arcane_surge"), None)
    assert arcane_proc is not None, "Wildfire Bomb should grant Arcane Surge"
    assert int(arcane_proc.get("duration", 0) or 0) == 2, "Arcane Surge should be created from a 3-turn duration and tick after the proc turn resolves"
    proc_line = f"{participant_ref(match.players[0])} has Arcane Surge!"
    assert proc_line in match.log, "Wildfire Bomb proc log should use the actor reference so snapshots can render Hunter(you)"
    assert not any("Wildfire Bomb. has Arcane Surge!" in line or f"Wildfire Bomb. {proc_line}" in line for line in match.log), "Wildfire Bomb action line should not embed the proc sentence"

    submit_turn(match, "arcane_shot", _DEF_PASS)
    assert not _has_effect(hunter, "arcane_surge"), "Arcane Shot should consume its proc"

    match2 = make_match("hunter", "warrior", seed=123)
    hunter2 = match2.state[match2.players[0]]
    submit_turn(match2, "wildfire_bomb", _DEF_PASS)
    arcane_proc_2 = next((fx for fx in hunter2.effects if fx.get("id") == "arcane_surge"), None)
    assert arcane_proc_2 is not None and int(arcane_proc_2.get("duration", 0) or 0) == 2, "Unused Arcane Surge should still be present immediately after the proc turn"
    submit_turn(match2, _DEF_PASS, _DEF_PASS)
    assert _has_effect(hunter2, "arcane_surge"), "Arcane Surge should persist beyond one skipped turn"
    return True


def scenario_hunter_wildfire_dot_log_order() -> bool:
    match = make_match("hunter", "warrior", seed=123)

    submit_turn(match, "wildfire_bomb", _DEF_PASS)
    assert any("Wildfire Bomb applies Wildfire Burn" in line for line in match.log), "Wildfire Bomb should log a named burn application line"
    assert not any("Wildfire Bomb applies Wildfire Burn for" in line for line in match.log), "Wildfire Bomb burn application log should omit the per-turn amount"

    wildfire_idx = next(i for i, line in enumerate(match.log) if "uses their bare hands to cast Wildfire Bomb" in line)
    burn_idx = next(i for i, line in enumerate(match.log) if "Wildfire Bomb applies Wildfire Burn" in line)
    pass_idx = next(i for i, line in enumerate(match.log) if "uses their bare hands to cast Pass Turn" in line)

    assert wildfire_idx < burn_idx < pass_idx, "Wildfire Burn application should log after Wildfire Bomb and before the enemy action"
    return True


def scenario_mass_dispel_removes_same_turn_wildfire_burn() -> bool:
    match = make_match("priest", "hunter", seed=123)
    priest_sid, hunter_sid = match.players

    submit_turn(match, "mass_dispel", "wildfire_bomb")

    priest = match.state[priest_sid]
    assert not _has_effect(priest, "wildfire_burn"), "Mass Dispel should remove Wildfire Burn applied in the same turn"
    assert any("Wildfire Burn" in line and "removed by Mass Dispel" in line for line in match.log), "Same-turn Wildfire removal should be logged by Mass Dispel"
    return True


def scenario_fully_absorbed_hits_still_apply_attached_dots() -> bool:
    """A shield that takes the whole hit doesn't stop the bleed or burn behind it."""
    bleed_line = "Dragon Roar applies bleed on"
    # The reported turn, with the Warrior as player 1 and as player 2.
    for warrior_first in (True, False):
        match = make_match(*(("warrior", "warlock") if warrior_first else ("warlock", "warrior")), seed=123)
        warrior, warlock = _player_states(match) if warrior_first else reversed(_player_states(match))
        warrior.stats["atk"] = 10
        warrior.res.rage = warrior.res.rage_max
        actions = ("dragon_roar", "dark_pact") if warrior_first else ("dark_pact", "dragon_roar")
        submit_turn(match, *actions)
        turn = _turn_lines(match, 1)
        assert any("Dragon Roar" in line and "absorbed by Dark Pact" in line for line in turn), "Setup: Dark Pact should absorb Dragon Roar"
        assert match.combat_totals[warrior.sid]["damage"] == 0, "Setup: Dark Pact should absorb the whole turn"
        assert _has_effect(warlock, "dragon_roar_bleed"), "A fully absorbed Dragon Roar should still apply its bleed"
        assert sum(bleed_line in line for line in turn) == 1, "The bleed should be logged once"

        # The bleed is a normal one: 4 ticks, the first on the turn of the cast.
        for _ in range(4):
            submit_turn(match, _DEF_PASS, _DEF_PASS)
        ticks = [line for line in match.log if "from Dragon Roar Bleed" in line]
        assert len(ticks) == 4, f"The bleed should tick 4 times, got {ticks}"
        assert not _has_effect(warlock, "dragon_roar_bleed"), "The bleed should expire after its last tick"

    # Every ability with an attached DoT shares the rule.
    burn_match = make_match("hunter", "warrior", seed=123)
    _, burned = _player_states(burn_match)
    effects.add_absorb(burned, 500, source_name="Test Shield", effect_id="power_word_shield")
    hp_before = burned.res.hp
    submit_turn(burn_match, "wildfire_bomb", _DEF_PASS)
    assert burned.res.hp == hp_before, "Setup: the shield should absorb the whole turn"
    assert _has_effect(burned, "wildfire_burn"), "A fully absorbed Wildfire Bomb should still apply Wildfire Burn"

    # Immunity is not absorption: the hit never lands and the shield is untouched.
    immune_match = make_match("warrior", "warlock", seed=123)
    warrior, warlock = _player_states(immune_match)
    warrior.res.rage = warrior.res.rage_max
    effects.add_absorb(warlock, 500, source_name="Test Shield", effect_id="power_word_shield")
    submit_turn(immune_match, "dragon_roar", "unending_resolve")
    assert effects.absorb_total(warlock) == 500, "Setup: an immune hit should not spend the shield"
    assert not _has_effect(warlock, "dragon_roar_bleed"), "An immune Dragon Roar should not apply its bleed"
    return True


def scenario_mindgames_still_allows_direct_damage_dots() -> bool:
    dragon_match = make_match("warrior", "priest", seed=123)
    dragon_warrior, dragon_priest = dragon_match.players
    dragon_match.state[dragon_warrior].res.rage = dragon_match.state[dragon_warrior].res.rage_max
    priest = dragon_match.state[dragon_priest]
    assert priest.res.hp == priest.res.hp_max, "Setup: the flip target should start at full HP"
    submit_turn(dragon_match, "dragon_roar", "mindgames")
    assert _has_effect(dragon_match.state[dragon_priest], "dragon_roar_bleed"), "Dragon Roar bleed should apply even when Mindgames flips the same-turn direct damage"
    assert any("damage into healing" in line for line in _turn_lines(dragon_match, 1)), "Dragon Roar scenario should still record the Mindgames flip"
    # DamageApplicationResult["mindgames_healing"] carries the nominal converted
    # damage; "mindgames_healing_gained" carries actual HP restored. Direct-DoT
    # application uses the nominal value as evidence the source hit resolved,
    # which is why the bleed above applies even though the full-HP target
    # actually gains 0 HP from the flip. The flip log reports both values.
    flip_amounts = [
        (int(m.group(1)), int(m.group(2)))
        for line in _turn_lines(dragon_match, 1)
        for m in [re.search(rf"Mindgames flips (\d+) Physical damage into healing; {re.escape(participant_ref(dragon_priest))} restores (\d+) HP\.", line)]
        if m
    ]
    assert flip_amounts and all(nominal > 0 for nominal, _ in flip_amounts), "Flip logs should keep reporting the positive nominal converted amount"
    assert all(gained == 0 for _, gained in flip_amounts), "Flip logs must report the actual 0 HP gained by the full-HP target, not the nominal amount"
    assert priest.res.hp == priest.res.hp_max, "A full-HP flip target gains no actual HP even though the nominal converted amount is positive"

    wildfire_match = make_match("hunter", "priest", seed=123)
    wildfire_priest = wildfire_match.state[wildfire_match.players[1]]
    assert wildfire_priest.res.hp == wildfire_priest.res.hp_max, "Setup: the flip target should start at full HP"
    submit_turn(wildfire_match, "wildfire_bomb", "mindgames")
    assert _has_effect(wildfire_match.state[wildfire_match.players[1]], "wildfire_burn"), "Wildfire Burn should apply even when Mindgames flips the same-turn direct damage"
    assert any("Wildfire Bomb applies Wildfire Burn" in line for line in wildfire_match.log), "Wildfire Bomb should keep its burn application log under Mindgames"
    assert not any("Wildfire Bomb applies Wildfire Burn for" in line for line in wildfire_match.log), "Wildfire Bomb burn application log should still omit the per-turn amount under Mindgames"
    assert wildfire_priest.res.hp == wildfire_priest.res.hp_max, "The full-HP Wildfire flip target should also gain no actual HP"
    return True


def scenario_devouring_plague_heals_for_full_tick_damage() -> bool:
    match = make_match("priest", "warrior", seed=123)
    priest_sid, warrior_sid = match.players
    priest = match.state[priest_sid]
    warrior = match.state[warrior_sid]

    priest.res.hp = max(1, priest.res.hp - 40)
    effects.apply_effect_by_id(
        warrior,
        "devouring_plague",
        overrides={"duration": 3, "tick_damage": 11, "source_sid": priest_sid},
    )
    hp_before_tick = priest.res.hp
    enemy_before_tick = warrior.res.hp

    submit_turn(match, _DEF_PASS, _DEF_PASS)

    priest_gain = priest.res.hp - hp_before_tick
    warrior_loss = max(0, enemy_before_tick - warrior.res.hp)
    assert warrior_loss > 0, "Devouring Plague should deal DoT damage on tick"
    assert priest_gain == warrior_loss, "Devouring Plague should heal for 100% of tick damage dealt"
    return True


def scenario_periodic_item_healing_applies_after_queued_dot_damage() -> bool:
    """Periodic item healing follows DoTs; unclassified regen remains local."""

    # Near-cap: queued Burn damage lands first, so all four points of Staff
    # healing fit afterward instead of three being lost to the original cap.
    cap_match = make_match("warrior", "priest", p1_items={"weapon": "staff_of_immortality"}, seed=6504)
    warrior_sid, priest_sid = cap_match.players
    warrior = cap_match.state[warrior_sid]
    warrior.stats["def"] = 0
    warrior.stats["magic_resist"] = 0
    warrior.res.hp = warrior.res.hp_max - 1
    effects.apply_effect_by_id(warrior, "burn", overrides={"duration": 2, "tick_damage": 10, "source_sid": priest_sid})

    submit_turn(cap_match, _DEF_PASS, _DEF_PASS)

    assert warrior.res.hp == warrior.res.hp_max - 7, \
        "Burn must reduce hp_max - 1 by 10 before Staff restores 4"
    assert cap_match.combat_totals[warrior_sid]["healing"] == 4
    assert cap_match.combat_totals[warrior_sid]["overhealing"] == 0
    turn_lines = _turn_lines(cap_match, 1)
    heal_idx = next(i for i, line in enumerate(turn_lines) if "heals 4 HP from Staff of Immortality." in line)
    dot_idx = next(i for i, line in enumerate(turn_lines) if "suffers 10 Fire damage from Burn." in line)
    assert dot_idx < heal_idx, \
        "Queued DoT logs must precede equipped periodic-item healing logs"

    # Rescue: Burn temporarily takes the owner negative, then Staff restores
    # the owner before final alive/winner evaluation.
    rescue_match = make_match("warrior", "priest", p1_items={"weapon": "staff_of_immortality"}, seed=6505)
    warrior_sid, priest_sid = rescue_match.players
    warrior = rescue_match.state[warrior_sid]
    warrior.stats["def"] = 0
    warrior.stats["magic_resist"] = 0
    warrior.res.hp = 2
    effects.apply_effect_by_id(warrior, "burn", overrides={"duration": 2, "tick_damage": 3, "source_sid": priest_sid})

    submit_turn(rescue_match, _DEF_PASS, _DEF_PASS)

    assert warrior.res.hp == 3, "Burn 3 from 2 HP followed by Staff 4 must leave 3 HP"
    rescue_lines = _turn_lines(rescue_match, 1)
    rescue_dot_idx = next(i for i, line in enumerate(rescue_lines) if "suffers 3 Fire damage from Burn." in line)
    rescue_heal_idx = next(i for i, line in enumerate(rescue_lines) if "heals 4 HP from Staff of Immortality." in line)
    assert rescue_dot_idx < rescue_heal_idx
    assert rescue_match.phase == "combat" and rescue_match.winner is None, \
        "Winner evaluation must observe the owner after periodic healing"

    # Unclassified regeneration remains local in effects.end_of_turn() and may
    # therefore still heal before queued DoT application. Explicitly marked
    # player-produced HoTs use the queued post-DoT boundary covered below.
    hot_match = make_match("warrior", "priest", seed=6506)
    hot_warrior_sid, hot_priest_sid = hot_match.players
    hot_warrior = hot_match.state[hot_warrior_sid]
    hot_warrior.stats["def"] = 0
    hot_warrior.stats["magic_resist"] = 0
    hot_warrior.res.hp = hot_warrior.res.hp_max - 1
    hot_warrior.effects.append(
        {
            "id": "test_temporary_hot",
            "name": "Synthetic Temporary HoT",
            "duration": 2,
            "regen": {"hp": 4},
        }
    )
    effects.apply_effect_by_id(
        hot_warrior,
        "burn",
        overrides={
            "duration": 2,
            "tick_damage": 10,
            "source_sid": hot_priest_sid,
        },
    )
    submit_turn(hot_match, _DEF_PASS, _DEF_PASS)
    assert hot_warrior.res.hp == hot_warrior.res.hp_max - 10
    hot_lines = _turn_lines(hot_match, 1)
    hot_idx = next(
        i
        for i, line in enumerate(hot_lines)
        if "recovers 1 HP from Synthetic Temporary HoT." in line
    )
    hot_dot_idx = next(i for i, line in enumerate(hot_lines) if "suffers 10 Fire damage from Burn." in line)
    assert hot_idx < hot_dot_idx, \
        "Temporary HoT regeneration must retain its normal pre-DoT ordering"
    assert hot_match.combat_totals[hot_warrior_sid]["healing"] == 1
    assert hot_match.combat_totals[hot_warrior_sid]["overhealing"] == 3
    return True


def scenario_passive_and_end_of_turn_player_healing_routes_through_shared_helper() -> bool:
    """Passive and end-of-turn player healing applies HP through effects.apply_player_healing().

    Migrated paths: item heal_on_hit (Thunderfury), periodic item healing
    (Staff of Immortality), effect/HoT regeneration (Healing Stream), Ancestral
    Knowledge, and Emerald Serpent Lightning Breath owner healing. This
    completes migration of the known production player-healing application
    sites. Preserved caller-owned policies: marked player HoT ticks queue typed
    healing events and resolve after incoming DoTs without any premature
    normal healing call; pet HP stays locally clamped outside the player-only
    helper. Item and effect healing
    logs report the actual gained amount; the requested portion lost to the
    hp_max cap is tracked as overhealing, and serpent-produced healing is
    credited to pet_healing rather than the owner's regular healing.
    """
    original = effects.apply_player_healing
    assert resolver.apply_player_healing is original, "resolver should share the effects.apply_player_healing primitive"
    assert PET_AI.apply_player_healing is original, "pet_ai should share the effects.apply_player_healing primitive"
    calls: list[tuple[object, int, int]] = []

    def spy(target, amount):
        gained = original(target, amount)
        calls.append((target, int(amount), int(gained)))
        return gained

    # Control run captured before patching: the spied Thunderfury match below
    # replays the same seed and must produce a byte-identical log, proving the
    # spy (and the migration) changed no RNG order or damage behavior.
    control = make_match("warrior", "priest", p1_items={"weapon": "thunderfury"}, seed=5)
    control_warrior = control.state[control.players[0]]
    control_warrior.res.hp = control_warrior.res.hp_max - 1
    submit_turn(control, "overpower", _DEF_PASS)

    effects.apply_player_healing = spy
    resolver.apply_player_healing = spy
    PET_AI.apply_player_healing = spy
    try:
        # Item heal_on_hit (Thunderfury) near cap: the helper receives the
        # passive's rolled request, only 1 HP fits below hp_max, bonus_healing/
        # totals use the actual gain, and the log reports the actual gain.
        proc = make_match("warrior", "priest", p1_items={"weapon": "thunderfury"}, seed=5)
        proc_warrior_sid, _ = proc.players
        proc_warrior = proc.state[proc_warrior_sid]
        proc_warrior.res.hp = proc_warrior.res.hp_max - 1
        calls.clear()
        submit_turn(proc, "overpower", _DEF_PASS)
        heal_line = next(line for line in _turn_lines(proc, 1) if "draws strength from Thunderfury" in line)
        assert len(calls) == 1 and calls[0][0] is proc_warrior, "heal_on_hit should route the passive's rolled request through exactly one helper call"
        requested = calls[0][1]
        assert requested > 1, "Setup: the rolled heal request must exceed the 1 missing HP to distinguish requested from actual"
        assert calls == [(proc_warrior, requested, 1)], "The near-cap proc should gain only the capped 1 HP"
        assert "healing 1 HP." in heal_line, "The heal_on_hit log must report the actual capped gain, not the rolled request"
        assert proc_warrior.res.hp == proc_warrior.res.hp_max, "The near-cap proc should top the attacker off at hp_max"
        assert proc.combat_totals[proc_warrior_sid]["healing"] == 1, "bonus_healing/combat totals must credit the actual gain, not the request"
        assert proc.combat_totals[proc_warrior_sid]["overhealing"] == requested - 1, "The capped remainder of the rolled request must be tracked as overhealing"
        assert proc.log == control.log, "The spied run must replay the control run byte-identically (RNG order and damage unchanged)"

        # Periodic Staff healing receives the requested 4 after queued Burn
        # damage, so the full amount fits and is credited through the helper.
        item = make_match("warrior", "priest", p1_items={"weapon": "staff_of_immortality"}, seed=6504)
        item_warrior_sid, item_priest_sid = item.players
        item_warrior = item.state[item_warrior_sid]
        item_warrior.stats["def"] = 0
        item_warrior.stats["magic_resist"] = 0
        item_warrior.res.hp = item_warrior.res.hp_max - 1
        effects.apply_effect_by_id(item_warrior, "burn", overrides={"duration": 2, "tick_damage": 10, "source_sid": item_priest_sid})
        calls.clear()
        submit_turn(item, _DEF_PASS, _DEF_PASS)
        assert calls == [(item_warrior, 4, 4)], "periodic_self_heal should request and gain the full 4 HP after Burn"
        assert item_warrior.res.hp == item_warrior.res.hp_max - 7
        assert item.combat_totals[item_warrior_sid]["healing"] == 4
        assert item.combat_totals[item_warrior_sid]["overhealing"] == 0
        item_lines = _turn_lines(item, 1)
        heal_idx = next(i for i, line in enumerate(item_lines) if "heals 4 HP from Staff of Immortality." in line)
        dot_idx = next(i for i, line in enumerate(item_lines) if "suffers 10 Fire damage from Burn." in line)
        assert dot_idx < heal_idx, "The periodic-item heal must run after the queued DoT"

        # Normal effect/HoT regeneration (Healing Stream): the tick routes its
        # regen["hp"] request through the helper; recovery log and duration
        # semantics are unchanged.
        hot = make_match("shaman", "warrior", seed=6602)
        hot_shaman_sid, _ = hot.players
        hot_shaman = hot.state[hot_shaman_sid]
        hot_shaman.res.hp = max(1, hot_shaman.res.hp - 40)
        submit_turn(hot, "healing_stream", _DEF_PASS)
        stream = next(fx for fx in hot_shaman.effects if fx.get("id") == "healing_stream")
        hot_request = int((stream.get("regen") or {}).get("hp") or 0)
        assert hot_request > 0, "Setup: Healing Stream should carry a positive per-tick regen"
        duration_before = int(stream.get("duration") or 0)
        healing_before = int(hot.combat_totals[hot_shaman_sid]["healing"])
        calls.clear()
        submit_turn(hot, _DEF_PASS, _DEF_PASS)
        assert calls == [(hot_shaman, hot_request, hot_request)], "The HoT tick should route exactly regen['hp'] through one helper call"
        assert any(f"recovers {hot_request} HP from Healing Stream." in line for line in _turn_lines(hot, 2)), "Recovery log wording (requested amount) should be unchanged"
        assert int(hot.combat_totals[hot_shaman_sid]["healing"]) == healing_before + hot_request, "Healing totals must credit the actual gained HP"
        stream_after = next(fx for fx in hot_shaman.effects if fx.get("id") == "healing_stream")
        assert int(stream_after.get("duration") or 0) == duration_before - 1, "HoT duration/tick semantics must be unchanged"

        # Mindgames-twisted HoT tick: no normal healing-helper call; the
        # requested pre-clamp regen becomes queued self-damage (the shaman is at
        # full HP, so a clamped conversion would have been 0), with the exact
        # twist log and no healing-total credit.
        twisted = make_match("shaman", "priest", seed=6601)
        tw_shaman_sid, _tw_priest_sid = twisted.players
        tw_shaman = twisted.state[tw_shaman_sid]
        submit_turn(twisted, "healing_stream", _DEF_PASS)
        tw_stream = next(fx for fx in tw_shaman.effects if fx.get("id") == "healing_stream")
        tw_request = int((tw_stream.get("regen") or {}).get("hp") or 0)
        assert tw_request > 0, "Setup: the twisted tick needs a positive regen request"
        assert tw_shaman.res.hp == tw_shaman.res.hp_max, "Setup: a full-HP shaman proves the twist converts the pre-clamp request"
        tw_shaman.stats["def"] = 0
        tw_shaman.stats["magic_resist"] = 0
        tw_hp_before = tw_shaman.res.hp
        tw_healing_before = int(twisted.combat_totals[tw_shaman_sid]["healing"])
        calls.clear()
        submit_turn(twisted, _DEF_PASS, "mindgames")
        assert calls == [], "A Mindgames-twisted HoT tick must not call the normal healing helper"
        assert tw_shaman.res.hp == tw_hp_before - tw_request, "The queued self-damage must equal the requested pre-clamp regen amount"
        assert any(
            f"Mindgames twists {tw_request} healing from Healing Stream into Shadow damage" in line
            and f"{participant_ref(tw_shaman_sid)} takes {tw_request} Shadow damage." in line
            for line in _turn_lines(twisted, 2)
        ), "Player-produced HoT ticks should use the canonical entity-aware Mindgames log"
        assert not any(f"recovers {tw_request} HP from Healing Stream." in line for line in _turn_lines(twisted, 2)), "No normal recovery log should appear for the twisted tick"
        assert int(twisted.combat_totals[tw_shaman_sid]["healing"]) == tw_healing_before, "Healing totals must not increase for a twisted tick"

        # Ancestral Knowledge: the shaman's end-of-turn heal requests exactly 3%
        # of hp_max through the helper; healing/Intellect logs and totals are
        # unchanged.
        ak = make_match("shaman", "warrior", seed=6603)
        ak_shaman_sid, _ = ak.players
        ak_shaman = ak.state[ak_shaman_sid]
        effects.add_absorb(ak_shaman, 10, source_name="Test Shield", effect_id="power_word_shield")
        ak_shaman.res.hp = max(1, ak_shaman.res.hp - 20)
        ak_request = int(ak_shaman.res.hp_max * 0.03)
        assert ak_request > 0, "Setup: 3% of hp_max must be a positive heal request"
        ak_int_before = int(ak_shaman.stats["int"])
        ak_int_gain = max(1, int(ak_int_before * 0.03))
        calls.clear()
        submit_turn(ak, _DEF_PASS, _DEF_PASS)
        assert calls == [(ak_shaman, ak_request, ak_request)], "Ancestral Knowledge should route exactly int(hp_max * 0.03) through one helper call targeting the shaman"
        assert ak.combat_totals[ak_shaman_sid]["healing"] == ak_request, "Ancestral Knowledge totals should credit the actual gain"
        ak_lines = _turn_lines(ak, 1)
        assert any(f"restores {ak_request} HP from Ancestral Knowledge." in line for line in ak_lines), "Ancestral Knowledge healing log wording must be unchanged"
        assert ak_shaman.stats["int"] == ak_int_before + ak_int_gain, "Ancestral Knowledge Intellect gain must be unchanged"
        assert any(f"gains +{ak_int_gain} Intellect from Ancestral Knowledge." in line for line in ak_lines), "Ancestral Knowledge Intellect log wording must be unchanged"

        # Full HP still requests the normal heal through the helper, but credits
        # no healing (the whole request becomes overhealing) and leaves the
        # independent Intellect component intact.
        full = make_match("shaman", "warrior", seed=6604)
        full_shaman_sid, _ = full.players
        full_shaman = full.state[full_shaman_sid]
        effects.add_absorb(full_shaman, 10, source_name="Test Shield", effect_id="power_word_shield")
        full_request = int(full_shaman.res.hp_max * 0.03)
        full_int_before = int(full_shaman.stats["int"])
        full_int_gain = max(1, int(full_int_before * 0.03))
        full_totals_before = dict(full.combat_totals[full_shaman_sid])
        calls.clear()
        submit_turn(full, _DEF_PASS, _DEF_PASS)
        assert calls == [(full_shaman, full_request, 0)], "A full-HP Ancestral Knowledge trigger should still make one capped helper call"
        expected_full_totals = dict(full_totals_before)
        expected_full_totals["overhealing"] = full_totals_before["overhealing"] + full_request
        assert full.combat_totals[full_shaman_sid] == expected_full_totals, "Zero actual gain must add only overhealing, never healing totals"
        assert not any("HP from Ancestral Knowledge." in line for line in _turn_lines(full, 1)), "Zero actual gain must not emit a healing-success log"
        assert full_shaman.stats["int"] == full_int_before + full_int_gain, "The Intellect component must still apply at full HP"

        # The former living-player gate is gone: zero HP uses the same helper
        # path and temporary-HP arithmetic as every other player heal.
        downed = make_match("shaman", "warrior", seed=6604)
        downed_shaman_sid, _ = downed.players
        downed_shaman = downed.state[downed_shaman_sid]
        effects.add_absorb(downed_shaman, 10, source_name="Test Shield", effect_id="power_word_shield")
        downed_shaman.res.hp = 0
        downed_request = int(downed_shaman.res.hp_max * 0.03)
        downed_int_before = int(downed_shaman.stats["int"])
        downed_int_gain = max(1, int(downed_int_before * 0.03))
        calls.clear()
        submit_turn(downed, _DEF_PASS, _DEF_PASS)
        assert calls == [(downed_shaman, downed_request, downed_request)], "A zero-HP Shaman should route Ancestral Knowledge through the healing helper"
        assert downed_shaman.res.hp == downed_request > 0, "Ancestral Knowledge should restore a Shaman from exactly zero HP"
        assert downed.combat_totals[downed_shaman_sid]["healing"] == downed_request, "Zero-HP recovery should credit the full actual gain"
        assert downed.phase != "ended", "The recovered Shaman should survive the final winner check"
        assert any(f"restores {downed_request} HP from Ancestral Knowledge." in line for line in _turn_lines(downed, 1)), "Zero-HP recovery should use the existing actual-gained log"
        assert downed_shaman.stats["int"] == downed_int_before + downed_int_gain, "The Intellect component must still apply at zero HP"

        # Emerald Serpent Lightning Breath: exactly one player-healing call for
        # the owner requesting actual_damage // 2; the pet heals through its own
        # local clamp (capping at hp_max), the log reports both actual gains,
        # and both halves are pet-produced healing credited once to the owner's
        # pet_healing bucket — never the owner's regular healing total.
        serpent_match = make_match("hunter", "warrior", seed=1)
        hunter_sid, serpent_warrior_sid = serpent_match.players
        hunter = serpent_match.state[hunter_sid]
        serpent_warrior = serpent_match.state[serpent_warrior_sid]
        submit_turn(serpent_match, "call_serpent", _DEF_PASS)
        serpent = _active_pet(hunter, "emerald_serpent")
        assert serpent is not None, "Setup: Emerald Serpent should be active"
        serpent.hp = serpent.hp_max - 2
        hunter.res.hp -= 20
        hunter.pending_pet_command = "special"
        hunter_hp_before = hunter.res.hp
        warrior_hp_before = serpent_warrior.res.hp
        totals_before = {key: int(value) for key, value in serpent_match.combat_totals[hunter_sid].items()}
        calls.clear()
        submit_turn(serpent_match, _DEF_PASS, _DEF_PASS)
        dealt = warrior_hp_before - serpent_warrior.res.hp
        assert dealt > 0 and any("breathes lightning" in line for line in _turn_lines(serpent_match, 2)), "Setup: seed 1 should land a forced Lightning Breath"
        breath_heal = dealt // 2
        assert breath_heal > 2, "Setup: the owner heal must exceed the pet's 2-HP deficit to distinguish the two clamps"
        assert calls == [(hunter, breath_heal, breath_heal)], "Lightning Breath should route only the owner heal (actual_damage // 2) through one helper call"
        assert hunter.res.hp == hunter_hp_before + breath_heal, "The owner should gain the full heal below cap"
        assert serpent.hp == serpent.hp_max, "The pet should heal through its local clamp up to hp_max, outside the helper"
        assert any(
            line == f"Emerald Serpent restores 2 HP to itself and {breath_heal} HP to {participant_ref(hunter_sid)}."
            for line in _turn_lines(serpent_match, 2)
        ), "Lightning Breath log must keep reporting the actual pet and owner gains"
        assert int(serpent_match.combat_totals[hunter_sid]["damage"]) == totals_before["damage"] + dealt, "Damage totals must be unchanged by the migration"
        assert int(serpent_match.combat_totals[hunter_sid]["healing"]) == totals_before["healing"], "Serpent-produced healing must not be rolled into the owner's regular healing total"
        assert int(serpent_match.combat_totals[hunter_sid]["pet_healing"]) == totals_before["pet_healing"] + 2 + breath_heal, "pet_healing must credit actual pet gain + actual owner gain exactly once"
        assert int(serpent_match.combat_totals[hunter_sid]["pet_overhealing"]) == totals_before["pet_overhealing"] + (breath_heal - 2), "The pet's cap-lost portion of the requested heal must land in pet_overhealing"
        serpent_snapshot = SOCKETS.snapshot_for(serpent_match, hunter_sid)
        assert serpent_snapshot["friendly_total_pet_healing"] == int(serpent_match.combat_totals[hunter_sid]["pet_healing"]), "Serpent pet healing must reach the client-facing snapshot bucket"
        assert serpent_snapshot["friendly_total_healing"] == int(serpent_match.combat_totals[hunter_sid]["healing"]), "The snapshot's regular healing must exclude serpent-produced healing"
    finally:
        effects.apply_player_healing = original
        resolver.apply_player_healing = original
        PET_AI.apply_player_healing = original
    return True


def scenario_mindgames_player_hot_uses_live_tick_state() -> bool:
    match = make_match("shaman", "priest", seed=6601)
    shaman_sid, _ = match.players
    shaman = match.state[shaman_sid]
    shaman.res.hp -= 50

    submit_turn(match, "healing_stream", _DEF_PASS)
    first_tick_line = next(
        line for line in _turn_lines(match, 1)
        if "recovers" in line and "Healing Stream" in line
    )
    first_tick_match = re.search(r"recovers (\d+) HP", first_tick_line)
    assert first_tick_match is not None
    requested = int(first_tick_match.group(1))
    assert requested > 0

    hp_before_twist = shaman.res.hp
    healing_before_twist = match.combat_totals[shaman_sid]["healing"]
    overhealing_before_twist = match.combat_totals[shaman_sid]["overhealing"]
    submit_turn(match, _DEF_PASS, "mindgames")
    assert shaman.res.hp == hp_before_twist - requested, \
        "A HoT applied before Mindgames should twist when Mindgames is live at tick time"
    assert match.combat_totals[shaman_sid]["healing"] == healing_before_twist
    assert match.combat_totals[shaman_sid]["overhealing"] == overhealing_before_twist
    assert any(
        f"Mindgames twists {requested} healing from Healing Stream into Shadow damage" in line
        for line in _turn_lines(match, 2)
    )
    assert not any("recovers" in line and "Healing Stream" in line for line in _turn_lines(match, 2))
    assert not effects.has_effect(shaman, "mindgames"), "The one-turn Mindgames debuff should expire after the twisted tick"

    hp_before_recovery = shaman.res.hp
    submit_turn(match, _DEF_PASS, _DEF_PASS)
    assert shaman.res.hp == hp_before_recovery + requested, \
        "A HoT applied while Mindgames was active should heal normally after Mindgames expires"
    assert any(
        f"recovers {requested} HP from Healing Stream." in line
        for line in _turn_lines(match, 3)
    )

    cycloned = make_match("shaman", "priest", seed=6601)
    cycloned_sid, _ = cycloned.players
    cycloned_shaman = cycloned.state[cycloned_sid]
    effects.apply_effect_by_id(
        cycloned_shaman,
        "healing_stream",
        overrides={
            "duration": 3,
            "regen": {"hp": requested},
            "healing_producer": "player",
            "healing_producer_sid": cycloned_sid,
            "healing_source_name": "Healing Stream",
        },
    )
    effects.apply_effect_by_id(cycloned_shaman, "mindgames", overrides={"duration": 2})
    effects.apply_effect_by_id(cycloned_shaman, "cyclone", overrides={"duration": 2})
    cycloned_hp = cycloned_shaman.res.hp
    totals_before = dict(cycloned.combat_totals[cycloned_sid])
    submit_turn(cycloned, _DEF_PASS, _DEF_PASS)
    assert cycloned_shaman.res.hp == cycloned_hp
    assert cycloned.combat_totals[cycloned_sid] == totals_before
    assert not any("Healing Stream" in line and "Mindgames twists" in line for line in _turn_lines(cycloned, 1))
    return True


def scenario_mindgames_dot_precedes_player_hot_and_lifesteal() -> bool:
    match = make_match("shaman", "priest", seed=6609)
    shaman_sid, priest_sid = match.players
    shaman = match.state[shaman_sid]
    priest = match.state[priest_sid]
    shaman.stats["def"] = 0
    shaman.stats["magic_resist"] = 0

    effects.apply_effect_by_id(
        shaman,
        "mindgames",
        overrides={"duration": 2, "source_sid": priest_sid},
    )
    effects.apply_effect_by_id(
        shaman,
        "shield_of_vengeance",
        overrides={"duration": 2},
    )
    effects.add_absorb(
        shaman,
        5,
        source_name="Shield of Vengeance",
        effect_id="shield_of_vengeance",
    )
    effects.apply_effect_by_id(
        shaman,
        "devouring_plague",
        overrides={
            "duration": 2,
            "tick_damage": 12,
            "source_sid": priest_sid,
            "lifesteal_pct": 1.0,
        },
    )
    effects.apply_effect_by_id(
        shaman,
        "healing_stream",
        overrides={
            "duration": 2,
            "regen": {"hp": 4},
            "healing_producer": "player",
            "healing_producer_sid": shaman_sid,
            "healing_source_name": "Healing Stream",
        },
    )

    calls: list[dict[str, object]] = []
    results: list[dict[str, object]] = []
    original_resolver = resolver.resolve_player_produced_healing

    def capture_with_live_mindgames(
        producer,
        recipient,
        requested_amount,
        *,
        source_name,
        **kwargs,
    ):
        # The DoT packet has already produced actual HP damage when this
        # callback runs. Add Mindgames at this boundary to prove the resulting
        # lifesteal reads live state when the healing event itself resolves.
        if source_name == "Devouring Plague":
            effects.apply_effect_by_id(
                producer,
                "mindgames",
                overrides={"duration": 2},
            )
        result = original_resolver(
            producer,
            recipient,
            requested_amount,
            source_name=source_name,
            **kwargs,
        )
        calls.append(
            {
                "producer": producer,
                "recipient": recipient,
                "requested": int(requested_amount),
                "source_name": source_name,
            }
        )
        results.append(dict(result))
        return result

    shaman_before = shaman.res.hp
    priest_before = priest.res.hp
    resolver.resolve_player_produced_healing = capture_with_live_mindgames
    try:
        submit_turn(match, _DEF_PASS, _DEF_PASS)
    finally:
        resolver.resolve_player_produced_healing = original_resolver

    assert calls == [
        {
            "producer": priest,
            "recipient": priest,
            "requested": 7,
            "source_name": "Devouring Plague",
        },
        {
            "producer": shaman,
            "recipient": shaman,
            "requested": 4,
            "source_name": "Healing Stream",
        },
    ], "DoT lifesteal must resolve before the queued player HoT"
    assert all(
        bool(result.get("twisted_by_mindgames"))
        and int(result.get("healing_gained", 0) or 0) == 0
        and int(result.get("overhealing", 0) or 0) == 0
        for result in results
    )
    assert shaman.res.hp == shaman_before - 11, (
        "The 12-point DoT must consume the 5-point shield and deal 7 HP "
        "before the 4-point twisted HoT deals its full terminal packet"
    )
    assert priest.res.hp == priest_before - 2, (
        "The 7-point twisted lifesteal lands before the 5-point Shield of "
        "Vengeance explosion is converted into healing by PR #50"
    )

    priest_totals = match.combat_totals[priest_sid]
    shaman_totals = match.combat_totals[shaman_sid]
    assert priest_totals["damage"] == 7, (
        "DoT damage credit must use actual post-absorb HP damage"
    )
    assert priest_totals["healing"] == 5, (
        "Only PR #50's later converted shield explosion should heal"
    )
    assert priest_totals["overhealing"] == 0
    assert shaman_totals["healing"] == 0
    assert shaman_totals["overhealing"] == 0
    assert shaman_totals["damage"] == 0

    turn_lines = _turn_lines(match, 1)
    dot_idx = next(
        index
        for index, line in enumerate(turn_lines)
        if "suffers 12 Shadow damage from Devouring Plague" in line
        and "5 absorbed by Shield of Vengeance" in line
    )
    lifesteal_idx = next(
        index
        for index, line in enumerate(turn_lines)
        if "Mindgames twists 7 healing from Devouring Plague" in line
    )
    hot_idx = next(
        index
        for index, line in enumerate(turn_lines)
        if "Mindgames twists 4 healing from Healing Stream" in line
    )
    explosion_idx = turn_lines.index("Shield of Vengeance explodes!")
    assert dot_idx < lifesteal_idx < hot_idx < explosion_idx
    assert any(
        "Shield of Vengeance hits" in line
        and "Mindgames flips 5 Holy damage into healing" in line
        for line in turn_lines[explosion_idx + 1:]
    ), "The shield must accumulate and later explode for exactly 5 absorbed damage"
    assert not any(
        "healing from Devouring Plague" in line
        and "damage into healing" in line
        for line in turn_lines
    ), "The twisted lifesteal packet must remain terminal"

    fully_absorbed = make_match("shaman", "priest", seed=6610)
    absorbed_shaman_sid, absorbed_priest_sid = fully_absorbed.players
    absorbed_shaman = fully_absorbed.state[absorbed_shaman_sid]
    absorbed_priest = fully_absorbed.state[absorbed_priest_sid]
    absorbed_shaman.stats["def"] = 0
    absorbed_shaman.stats["magic_resist"] = 0
    effects.add_absorb(
        absorbed_shaman,
        12,
        source_name="Power Word: Shield",
        effect_id="power_word_shield",
    )
    effects.apply_effect_by_id(
        absorbed_shaman,
        "devouring_plague",
        overrides={
            "duration": 2,
            "tick_damage": 12,
            "source_sid": absorbed_priest_sid,
            "lifesteal_pct": 1.0,
        },
    )
    absorbed_calls: list[tuple[object, int, str]] = []

    def capture_fully_absorbed(
        producer,
        recipient,
        requested_amount,
        *,
        source_name,
        **kwargs,
    ):
        absorbed_calls.append((producer, int(requested_amount), source_name))
        return original_resolver(
            producer,
            recipient,
            requested_amount,
            source_name=source_name,
            **kwargs,
        )

    resolver.resolve_player_produced_healing = capture_fully_absorbed
    try:
        submit_turn(fully_absorbed, _DEF_PASS, _DEF_PASS)
    finally:
        resolver.resolve_player_produced_healing = original_resolver
    assert absorbed_calls == []
    assert fully_absorbed.combat_totals[absorbed_priest_sid]["damage"] == 0
    assert fully_absorbed.combat_totals[absorbed_priest_sid]["healing"] == 0
    assert fully_absorbed.combat_totals[absorbed_priest_sid]["overhealing"] == 0
    return True


def scenario_mindgames_excludes_autonomous_pet_healing() -> bool:
    match = make_match("hunter", "warrior", seed=1)
    hunter_sid, warrior_sid = match.players
    hunter = match.state[hunter_sid]
    warrior = match.state[warrior_sid]
    submit_turn(match, "call_serpent", _DEF_PASS)
    serpent = _active_pet(hunter, "emerald_serpent")
    assert serpent is not None

    serpent.hp = serpent.hp_max - 2
    hunter.res.hp -= 20
    effects.apply_effect_by_id(hunter, "mindgames", overrides={"duration": 2})
    hunter.pending_pet_command = "special"
    serpent_hp_before = serpent.hp
    hunter_hp_before = hunter.res.hp
    warrior_hp_before = warrior.res.hp
    totals_before = dict(match.combat_totals[hunter_sid])

    submit_turn(match, _DEF_PASS, _DEF_PASS)

    dealt = warrior_hp_before - warrior.res.hp
    requested = dealt // 2
    serpent_gained = serpent.hp - serpent_hp_before
    hunter_gained = hunter.res.hp - hunter_hp_before
    assert dealt > 0 and requested > 0
    assert serpent_gained == 2 and hunter_gained == requested
    assert any(
        f"Emerald Serpent restores {serpent_gained} HP to itself and {hunter_gained} HP to {participant_ref(hunter_sid)}." == line
        for line in _turn_lines(match, 2)
    )
    assert not any("Mindgames twists" in line for line in _turn_lines(match, 2))
    totals = match.combat_totals[hunter_sid]
    assert totals["healing"] == totals_before["healing"]
    assert totals["pet_healing"] == totals_before["pet_healing"] + serpent_gained + hunter_gained
    assert totals["pet_overhealing"] == totals_before["pet_overhealing"] + (requested - serpent_gained)
    return True


def scenario_player_produced_healing_boundaries_fail_closed() -> bool:
    error_text = (
        "player-produced healing requires resolve_player_produced_healing"
    )

    hot_match = make_match("shaman", "warrior", seed=6615)
    hot_sid, _ = hot_match.players
    hot_owner = hot_match.state[hot_sid]
    effects.apply_effect_by_id(
        hot_owner,
        "healing_stream",
        overrides={
            "duration": 2,
            "regen": {"hp": 5},
            "healing_producer": "player",
            "healing_producer_sid": hot_sid,
            "healing_source_name": "Healing Stream",
        },
    )
    try:
        effects.trigger_end_of_turn_effects(hot_owner, [], participant_ref(hot_sid))
    except RuntimeError as exc:
        assert str(exc) == error_text
    else:
        raise AssertionError(
            "Marked player HoTs must fail closed without the resolver"
        )

    on_hit_match = make_match("warrior", "mage", seed=6616)
    on_hit_owner, on_hit_target = _player_states(on_hit_match)
    on_hit_owner.effects.append(
        {
            "id": "test_player_heal_on_hit",
            "type": "item_passive",
            "source_item": "Synthetic Healing Blade",
            "passive": {
                "trigger": "on_hit",
                "type": "heal_on_hit",
                "chance": 1.0,
                "dice": None,
                "scaling": {"atk": 1.0},
            },
        }
    )
    try:
        effects.trigger_on_hit_passives(
            on_hit_owner,
            on_hit_target,
            base_damage=5,
            damage_type="physical",
            rng=random.Random(6616),
        )
    except RuntimeError as exc:
        assert str(exc) == error_text
    else:
        raise AssertionError(
            "Player heal_on_hit passives must fail closed without the resolver"
        )

    periodic_match = make_match(
        "warrior",
        "mage",
        p1_items={"weapon": "staff_of_immortality"},
        seed=6617,
    )
    periodic_match.state[periodic_match.players[0]].res.hp -= 10
    try:
        periodic_items.resolve_periodic_item_stage(
            match=periodic_match,
            rng=random.Random(6617),
            turn_context=None,
            apply_damage=lambda *_args, **_kwargs: {},
        )
    except RuntimeError as exc:
        assert str(exc) == error_text
    else:
        raise AssertionError(
            "Periodic player item healing must fail closed without the resolver"
        )

    pet = PetState(
        id="autonomous_healer",
        template_id="autonomous_healer",
        name="Autonomous Healer",
        owner_sid=hot_sid,
        hp=4,
        hp_max=10,
        effects=[
            {
                "id": "autonomous_pet_hot",
                "name": "Autonomous Pet HoT",
                "duration": 2,
                "regen": {"hp": 5},
            }
        ],
    )
    pet_log: list[str] = []
    pet_summary = effects.end_of_turn_pet(
        pet,
        pet_log,
        "Autonomous Healer",
    )
    assert pet.hp == 9
    assert pet_summary["healing_done"] == 5
    assert pet_summary["overhealing_done"] == 0
    assert pet_log == [
        "Autonomous Healer recovers 5 HP from Autonomous Pet HoT."
    ]

    resource_owner = make_match("rogue", "warrior", seed=6618).state[
        "p1_sid"
    ]
    resource_owner.res.energy = 0
    resource_owner.effects.append(
        {
            "id": "resource_only_regen",
            "name": "Resource Only Regen",
            "regen": {"energy": 5},
        }
    )
    effects.trigger_end_of_turn_effects(resource_owner, [], participant_ref(resource_owner.sid))
    assert resource_owner.res.energy == 5, (
        "Resource restoration must not require the player-healing resolver"
    )
    return True


def scenario_ancestral_knowledge_temporary_nonpositive_hp_rules() -> bool:
    rescue = make_match("shaman", "warrior", seed=6610)
    rescue_sid, _ = rescue.players
    rescue_shaman = rescue.state[rescue_sid]
    rescue_shaman.res.hp_max = 400
    rescue_shaman.res.hp = -6
    effects.add_absorb(rescue_shaman, 50, source_name="Test Shield", effect_id="power_word_shield")
    rescue_request = int(rescue_shaman.res.hp_max * 0.03)
    rescue_int_before = int(rescue_shaman.stats["int"])
    rescue_int_gain = max(1, int(rescue_int_before * 0.03))
    rescue_healing_before = int(rescue.combat_totals[rescue_sid]["healing"])

    submit_turn(rescue, _DEF_PASS, _DEF_PASS)

    assert rescue_request == 12, "Setup: 3% of 400 HP should request exactly 12 healing"
    assert rescue_shaman.res.hp == 6, "Healing must use the current -6 HP value directly (-6 + 12 = 6)"
    assert rescue.combat_totals[rescue_sid]["healing"] == rescue_healing_before + 12, "Negative-HP recovery should credit the full actual 12 HP delta"
    assert rescue_shaman.stats["int"] == rescue_int_before + rescue_int_gain, "Negative-HP recovery must preserve the Intellect increase"
    assert rescue.phase != "ended", "A Shaman restored above zero must survive the final winner check"
    assert any("restores 12 HP from Ancestral Knowledge." in line for line in _turn_lines(rescue, 1)), "Negative-HP recovery should retain the actual-gained healing log"

    insufficient = make_match("shaman", "warrior", seed=6611)
    insufficient_sid, enemy_sid = insufficient.players
    insufficient_shaman = insufficient.state[insufficient_sid]
    insufficient_shaman.res.hp_max = 134
    insufficient_shaman.res.hp = -10
    effects.add_absorb(insufficient_shaman, 50, source_name="Test Shield", effect_id="power_word_shield")
    insufficient_request = int(insufficient_shaman.res.hp_max * 0.03)
    insufficient_int_before = int(insufficient_shaman.stats["int"])
    insufficient_int_gain = max(1, int(insufficient_int_before * 0.03))
    insufficient_healing_before = int(insufficient.combat_totals[insufficient_sid]["healing"])
    turn_before = insufficient.turn

    resolver.submit_action(insufficient, insufficient_sid, {"ability_id": _DEF_PASS})
    resolver.submit_action(insufficient, enemy_sid, {"ability_id": _DEF_PASS})
    resolver.resolve_turn(insufficient)

    assert insufficient.turn == turn_before + 1, "The insufficient-recovery turn should resolve exactly once"
    assert insufficient_request == 4, "Setup: 3% of 134 HP should request exactly 4 healing"
    assert insufficient_shaman.res.hp == -6, "Insufficient healing must leave -10 HP at -6 without lower-clamping"
    assert insufficient.combat_totals[insufficient_sid]["healing"] == insufficient_healing_before + 4, "Insufficient recovery should still credit the actual 4 HP delta"
    assert insufficient_shaman.stats["int"] == insufficient_int_before + insufficient_int_gain, "Insufficient recovery must preserve the Intellect increase"
    assert insufficient.phase == "ended" and insufficient.winner == enemy_sid, "A Shaman still below zero must lose only at the final winner check"
    return True


def scenario_ancestral_knowledge_cyclone_precedence() -> bool:
    original_healing = resolver.apply_player_healing

    def unexpected_healing(*_args, **_kwargs):
        raise AssertionError("Cyclone-suppressed Ancestral Knowledge must not call apply_player_healing")

    resolver.apply_player_healing = unexpected_healing
    try:
        cycloned = make_match("shaman", "warrior", seed=6612)
        cycloned_sid, _ = cycloned.players
        cycloned_shaman = cycloned.state[cycloned_sid]
        cycloned_shaman.res.hp = max(1, cycloned_shaman.res.hp - 20)
        effects.add_absorb(cycloned_shaman, 10, source_name="Test Shield", effect_id="power_word_shield")
        effects.apply_effect_by_id(cycloned_shaman, "cyclone", overrides={"duration": 2})
        cycloned_hp_before = cycloned_shaman.res.hp
        cycloned_int_before = int(cycloned_shaman.stats["int"])
        cycloned_int_gain = max(1, int(cycloned_int_before * 0.03))
        cycloned_totals_before = dict(cycloned.combat_totals[cycloned_sid])

        submit_turn(cycloned, _DEF_PASS, _DEF_PASS)

        cycloned_lines = _turn_lines(cycloned, 1)
        assert cycloned_shaman.res.hp == cycloned_hp_before, "Cyclone must suppress Ancestral Knowledge healing"
        assert cycloned.combat_totals[cycloned_sid] == cycloned_totals_before, "Cyclone suppression must not add healing or damage totals"
        assert cycloned_shaman.stats["int"] == cycloned_int_before + cycloned_int_gain, "Cyclone must not suppress the Intellect component"
        assert not any("HP from Ancestral Knowledge." in line or "Ancestral Knowledge is twisted" in line for line in cycloned_lines), "Cyclone must emit neither healing-success nor Mindgames-conversion logs"
        assert any(f"gains +{cycloned_int_gain} Intellect from Ancestral Knowledge." in line for line in cycloned_lines), "The Intellect log must remain present under Cyclone"

        negative = make_match("shaman", "warrior", seed=6613)
        negative_sid, negative_enemy_sid = negative.players
        negative_shaman = negative.state[negative_sid]
        negative_shaman.res.hp = -6
        effects.add_absorb(negative_shaman, 10, source_name="Test Shield", effect_id="power_word_shield")
        effects.apply_effect_by_id(negative_shaman, "cyclone", overrides={"duration": 2})
        negative_int_before = int(negative_shaman.stats["int"])
        negative_int_gain = max(1, int(negative_int_before * 0.03))
        resolver.submit_action(negative, negative_sid, {"ability_id": _DEF_PASS})
        resolver.submit_action(negative, negative_enemy_sid, {"ability_id": _DEF_PASS})
        resolver.resolve_turn(negative)
        assert negative_shaman.res.hp == -6, "Cyclone must also suppress recovery from negative HP"
        assert negative.combat_totals[negative_sid]["healing"] == 0, "Cyclone at negative HP must not credit healing"
        assert negative_shaman.stats["int"] == negative_int_before + negative_int_gain, "Cyclone at negative HP must preserve the Intellect increase"
        assert negative.phase == "ended" and negative.winner == negative_enemy_sid, "A Cycloned Shaman left negative must lose at the final winner check"

        combined = make_match("shaman", "warrior", seed=6614)
        combined_sid, _ = combined.players
        combined_shaman = combined.state[combined_sid]
        combined_shaman.res.hp = max(1, combined_shaman.res.hp - 20)
        effects.add_absorb(combined_shaman, 10, source_name="Test Shield", effect_id="power_word_shield")
        effects.apply_effect_by_id(combined_shaman, "mindgames", overrides={"duration": 2})
        effects.apply_effect_by_id(combined_shaman, "cyclone", overrides={"duration": 2})
        combined_hp_before = combined_shaman.res.hp
        combined_absorb_before = effects.absorb_total(combined_shaman)
        combined_int_before = int(combined_shaman.stats["int"])
        combined_int_gain = max(1, int(combined_int_before * 0.03))
        combined_totals_before = dict(combined.combat_totals[combined_sid])

        submit_turn(combined, _DEF_PASS, _DEF_PASS)

        combined_lines = _turn_lines(combined, 1)
        assert combined_shaman.res.hp == combined_hp_before, "Cyclone must take precedence over Mindgames without healing or self-damage"
        assert effects.absorb_total(combined_shaman) == combined_absorb_before, "Cyclone precedence must avoid entering the self-damage pipeline"
        assert combined.combat_totals[combined_sid] == combined_totals_before, "Cyclone plus Mindgames must credit neither damage nor healing"
        assert combined_shaman.stats["int"] == combined_int_before + combined_int_gain, "Cyclone plus Mindgames must preserve the Intellect increase"
        assert not any("HP from Ancestral Knowledge." in line or "Ancestral Knowledge is twisted" in line for line in combined_lines), "Cyclone plus Mindgames must emit no healing or conversion log"
    finally:
        resolver.apply_player_healing = original_healing
    return True


def scenario_ancestral_knowledge_mindgames_self_damage_pipeline() -> bool:
    original_healing = resolver.apply_player_healing

    def unexpected_healing(*_args, **_kwargs):
        raise AssertionError("Mindgames-converted Ancestral Knowledge must not call apply_player_healing")

    resolver.apply_player_healing = unexpected_healing
    try:
        absorbed = make_match("shaman", "warrior", seed=6615)
        absorbed_sid, _ = absorbed.players
        absorbed_shaman = absorbed.state[absorbed_sid]
        absorbed_shaman.res.hp_max = 334
        absorbed_shaman.res.hp = absorbed_shaman.res.hp_max
        effects.add_absorb(absorbed_shaman, 4, source_name="Test Shield", effect_id="power_word_shield")
        effects.apply_effect_by_id(absorbed_shaman, "mindgames", overrides={"duration": 2})
        absorbed_request = int(absorbed_shaman.res.hp_max * 0.03)
        absorbed_int_before = int(absorbed_shaman.stats["int"])
        absorbed_int_gain = max(1, int(absorbed_int_before * 0.03))
        absorbed_totals_before = dict(absorbed.combat_totals[absorbed_sid])

        submit_turn(absorbed, _DEF_PASS, _DEF_PASS)

        absorbed_lines = _turn_lines(absorbed, 1)
        assert absorbed_request == 10, "Setup: 3% of 334 HP should request exactly 10 converted damage"
        assert absorbed_shaman.res.hp == 328, "A 4-point absorb should leave exactly 6 actual HP damage from the requested 10"
        assert effects.absorb_total(absorbed_shaman) == 0, "The shared pipeline must consume the absorb before applying HP damage"
        assert absorbed.combat_totals[absorbed_sid]["damage"] == absorbed_totals_before["damage"] + 6, "Damage totals must credit actual post-absorb HP damage, not the requested 10"
        assert absorbed.combat_totals[absorbed_sid]["healing"] == absorbed_totals_before["healing"], "Mindgames conversion must not credit healing totals"
        assert absorbed_shaman.stats["int"] == absorbed_int_before + absorbed_int_gain, "Mindgames conversion must preserve the Intellect increase"
        assert any(
            f"Mindgames twists {absorbed_request} healing from Ancestral Knowledge into Shadow damage" in line
            and "takes 6 Shadow damage. 4 absorbed by Test Shield." in line
            for line in absorbed_lines
        ), "Mindgames conversion must log requested healing, actual damage, and absorb breakdown"
        assert not any("HP from Ancestral Knowledge." in line or "damage into healing" in line for line in absorbed_lines), "Converted self-damage must emit neither a healing-success log nor a second Mindgames flip"

        for starting_hp, expected_hp, seed in ((0, -9, 6616), (-2, -11, 6617)):
            downed = make_match("shaman", "warrior", seed=seed)
            downed_sid, downed_enemy_sid = downed.players
            downed_shaman = downed.state[downed_sid]
            downed_shaman.res.hp_max = 334
            downed_shaman.res.hp = starting_hp
            effects.add_absorb(downed_shaman, 1, source_name="Test Shield", effect_id="power_word_shield")
            effects.apply_effect_by_id(downed_shaman, "mindgames", overrides={"duration": 2})
            downed_int_before = int(downed_shaman.stats["int"])
            downed_int_gain = max(1, int(downed_int_before * 0.03))
            downed_damage_before = int(downed.combat_totals[downed_sid]["damage"])
            resolver.submit_action(downed, downed_sid, {"ability_id": _DEF_PASS})
            resolver.submit_action(downed, downed_enemy_sid, {"ability_id": _DEF_PASS})
            resolver.resolve_turn(downed)
            assert downed_shaman.res.hp == expected_hp, "Mindgames conversion must resolve from zero and negative HP without the former liveness gate"
            assert downed.combat_totals[downed_sid]["damage"] == downed_damage_before + 9, "Zero/negative-HP conversion should credit the actual post-absorb 9 damage"
            assert downed.combat_totals[downed_sid]["healing"] == 0, "Zero/negative-HP conversion must not credit healing"
            assert downed_shaman.stats["int"] == downed_int_before + downed_int_gain, "Zero/negative-HP conversion must preserve the Intellect increase"
            assert downed.phase == "ended" and downed.winner == downed_enemy_sid, "Mindgames-damaged zero/negative HP remains defeated at the final winner check"

        immune = make_match("shaman", "warrior", seed=6618)
        immune_sid, _ = immune.players
        immune_shaman = immune.state[immune_sid]
        immune_shaman.res.hp_max = 334
        immune_shaman.res.hp = 200
        effects.add_absorb(immune_shaman, 4, source_name="Test Shield", effect_id="power_word_shield")
        effects.apply_effect_by_id(immune_shaman, "mindgames", overrides={"duration": 2})
        effects.apply_effect_by_id(immune_shaman, "cloak_of_shadows", overrides={"duration": 2})
        immune_hp_before = immune_shaman.res.hp
        immune_absorb_before = effects.absorb_total(immune_shaman)
        immune_int_before = int(immune_shaman.stats["int"])
        immune_int_gain = max(1, int(immune_int_before * 0.03))
        immune_totals_before = dict(immune.combat_totals[immune_sid])
        original_empty_result = resolver._empty_damage_result
        empty_result_calls: list[dict[str, object]] = []

        def spy_empty_result(*args, **kwargs):
            empty_result_calls.append(dict(kwargs))
            return original_empty_result(*args, **kwargs)

        resolver._empty_damage_result = spy_empty_result
        try:
            submit_turn(immune, _DEF_PASS, _DEF_PASS)
        finally:
            resolver._empty_damage_result = original_empty_result

        assert immune_shaman.res.hp == immune_hp_before, "Magical immunity must prevent converted Ancestral Knowledge HP damage"
        assert effects.absorb_total(immune_shaman) == immune_absorb_before, "Immunity must stop converted damage before absorb consumption"
        assert immune.combat_totals[immune_sid] == immune_totals_before, "Immune converted damage must credit neither damage nor healing"
        assert immune_shaman.stats["int"] == immune_int_before + immune_int_gain, "Immunity must not suppress the Intellect increase"
        immune_lines = _turn_lines(immune, 1)
        assert not any("__DMG_" in line for line in immune_lines), "Immune conversion logs must never leak unresolved damage placeholders"
        assert not any("suffers" in line and "Ancestral Knowledge" in line for line in immune_lines), "Immune conversion must not emit a false Ancestral Knowledge damage-result line"
        assert not any("HP from Ancestral Knowledge." in line for line in immune_lines), "Immune conversion must not emit a healing-success log"
        assert any("is immune to magical harm under Cloak of Shadows." in line for line in immune_lines), "The shared damage pipeline's magical-immunity log must be retained"
        assert any(
            call.get("school") == "magical"
            and call.get("subschool") == "shadow"
            and call.get("source_kind") == resolver.DAMAGE_SOURCE_SELF
            for call in empty_result_calls
        ), "The immune pipeline result must retain magical Shadow self-damage metadata"
    finally:
        resolver.apply_player_healing = original_healing
    return True


def scenario_regen_healing_overhealing_and_negative_hp_accounting() -> bool:
    """HoT/regen recovery logs report actual gain; cap losses are overhealing.

    Near-cap: a 12-point Healing Stream tick on a warrior missing 2 HP logs
    "recovers 2 HP", credits 2 healing and 10 overhealing. Negative HP: the
    same tick from -8 HP reports the complete upward 12-HP delta with zero
    overhealing — temporary negative HP is not overhealing. Player healing
    never leaks into the pet buckets.
    """
    capped = make_match("warrior", "priest", seed=6701)
    warrior_sid, _ = capped.players
    warrior = capped.state[warrior_sid]
    effects.apply_effect_by_id(warrior, "healing_stream", overrides={"duration": 3, "regen": {"hp": 12}})
    warrior.res.hp = warrior.res.hp_max - 2
    submit_turn(capped, _DEF_PASS, _DEF_PASS)
    assert warrior.res.hp == warrior.res.hp_max, "The capped tick should top the warrior off at hp_max"
    capped_lines = _turn_lines(capped, 1)
    assert any("recovers 2 HP from Healing Stream." in line for line in capped_lines), "The regen log must report the actual capped 2-HP gain"
    assert not any("recovers 12 HP from Healing Stream." in line for line in capped_lines), "The regen log must not report the requested 12-HP amount"
    capped_totals = capped.combat_totals[warrior_sid]
    assert capped_totals["healing"] == 2, "Healing totals must credit the actual capped gain"
    assert capped_totals["overhealing"] == 10, "The 10 HP of the request lost to the cap must be overhealing"
    assert capped_totals["pet_healing"] == 0 and capped_totals["pet_overhealing"] == 0, "Player regen must not touch the pet buckets"

    negative = make_match("warrior", "priest", seed=6702)
    negative_sid, _ = negative.players
    negative_warrior = negative.state[negative_sid]
    effects.apply_effect_by_id(negative_warrior, "healing_stream", overrides={"duration": 3, "regen": {"hp": 12}})
    negative_warrior.res.hp = -8
    submit_turn(negative, _DEF_PASS, _DEF_PASS)
    assert negative_warrior.res.hp == 4, "Healing must use the current -8 HP value directly (-8 + 12 = 4)"
    assert negative.phase != "ended", "The recovered warrior must survive the end-of-turn winner check"
    assert any("recovers 12 HP from Healing Stream." in line for line in _turn_lines(negative, 1)), "Negative-HP recovery must report the complete upward 12-HP delta"
    negative_totals = negative.combat_totals[negative_sid]
    assert negative_totals["healing"] == 12, "Negative-HP recovery credits the full actual delta"
    assert negative_totals["overhealing"] == 0, "Temporary negative HP recovery is not overhealing"
    return True


def scenario_mindgames_conversion_credits_caster_actual_gain_and_overheal() -> bool:
    """Mindgames damage-to-healing separates nominal conversion from actual gain.

    The nominal converted amount still qualifies direct-DoT application, while
    the Mindgames caster — read from the debuff's source_sid — is credited only
    the actual gained healing, with the capped remainder recorded as the
    caster's overhealing. Fully flipped damage still yields zero lifesteal.
    """
    # Application metadata: casting Mindgames records the caster's SID on the
    # applied debuff (pinned via a spy because the 1-turn debuff expires before
    # the resolved turn can be inspected).
    spy_match = make_match("warrior", "priest", seed=123)
    spy_warrior_sid, spy_priest_sid = spy_match.players
    original_apply = resolver.apply_effect_by_id
    applied: list[tuple[str, dict]] = []

    def spying_apply(target, effect_id, *args, **kwargs):
        applied.append((effect_id, dict(kwargs.get("overrides") or {})))
        return original_apply(target, effect_id, *args, **kwargs)

    resolver.apply_effect_by_id = spying_apply
    try:
        submit_turn(spy_match, _DEF_PASS, "mindgames")
    finally:
        resolver.apply_effect_by_id = original_apply
    mindgames_overrides = next(overrides for effect_id, overrides in applied if effect_id == "mindgames")
    assert mindgames_overrides.get("source_sid") == spy_priest_sid, "Applying Mindgames must record the caster's SID on the debuff"

    # Normal attribution: the priest (caster and healed target) is credited the
    # actual 3-HP gain; the rest of the nominal conversion is the priest's
    # overhealing; the nominal amount still applies the Dragon Roar bleed.
    match = make_match("warrior", "priest", seed=123)
    warrior_sid, priest_sid = match.players
    match.state[warrior_sid].res.rage = match.state[warrior_sid].res.rage_max
    priest = match.state[priest_sid]
    priest.res.hp = priest.res.hp_max - 3
    submit_turn(match, "dragon_roar", "mindgames")
    assert priest.res.hp == priest.res.hp_max, "The flip should heal the priest's 3-HP deficit and cap at hp_max"
    assert _has_effect(priest, "dragon_roar_bleed"), "The nominal converted amount must still qualify direct-DoT application"
    nominal_total = sum(
        int(m.group(1))
        for line in _turn_lines(match, 1)
        for m in [re.search(rf"Mindgames flips (\d+) Physical damage into healing; {re.escape(participant_ref(priest_sid))} restores \d+ HP\.", line)]
        if m
    )
    assert nominal_total > 3, "Setup: the nominal conversion must exceed the 3-HP deficit"
    priest_totals = match.combat_totals[priest_sid]
    assert priest_totals["healing"] == 3, "The Mindgames caster is credited only the actual gained healing"
    assert priest_totals["overhealing"] == nominal_total - 3, "The capped conversion remainder is the caster's overhealing"

    # Attribution follows the debuff's source_sid, not the healed target: a
    # Mindgames debuff recorded as the warrior's own credits the warrior even
    # though the priest is the one healed.
    attrib = make_match("warrior", "priest", seed=124)
    attrib_warrior_sid, attrib_priest_sid = attrib.players
    attrib_warrior = attrib.state[attrib_warrior_sid]
    attrib_priest = attrib.state[attrib_priest_sid]
    attrib_warrior.res.rage = attrib_warrior.res.rage_max
    attrib_priest.res.hp = attrib_priest.res.hp_max - 5
    effects.apply_effect_by_id(attrib_warrior, "mindgames", overrides={"duration": 2, "source_sid": attrib_warrior_sid})
    submit_turn(attrib, "dragon_roar", _DEF_PASS)
    assert attrib_priest.res.hp == attrib_priest.res.hp_max, "The flip should heal the priest's 5-HP deficit"
    assert attrib.combat_totals[attrib_warrior_sid]["healing"] == 5, "Converted healing must credit the debuff's source_sid caster"
    assert attrib.combat_totals[attrib_warrior_sid]["overhealing"] > 0, "The conversion overheal must follow the same source_sid attribution"
    assert attrib.combat_totals[attrib_priest_sid]["healing"] == 0, "The healed target must not be credited when the recorded caster differs"

    # Lifesteal from fully flipped damage stays zero: no actual damage means
    # no drain heal and no healing credit for the attacker.
    drain = make_match("warlock", "priest", seed=125)
    warlock_sid, drain_priest_sid = drain.players
    warlock = drain.state[warlock_sid]
    warlock.stats["acc"] = 999
    drain.state[drain_priest_sid].stats["eva"] = 0
    warlock.res.hp = max(1, warlock.res.hp - 30)
    warlock_hp_before = warlock.res.hp
    submit_turn(drain, "drain_life", "mindgames")
    assert any("damage into healing" in line for line in _turn_lines(drain, 1)), "Setup: the seeded Drain Life must land and flip"
    assert not any(" drains " in line for line in _turn_lines(drain, 1)), "Fully flipped Drain Life must produce no lifesteal log"
    assert warlock.res.hp == warlock_hp_before, "Zero actual damage must yield zero lifesteal healing"
    assert drain.combat_totals[warlock_sid]["healing"] == 0, "The attacker must not be credited healing for a fully flipped drain"
    assert drain.combat_totals[drain_priest_sid]["overhealing"] > 0, "The full-HP caster's conversion must be recorded entirely as overhealing"
    return True


def scenario_agony_ramp_progression_restored() -> bool:
    match = make_match("warlock", "warrior", seed=444)
    warlock_sid, warrior_sid = match.players
    submit_turn(match, "agony", _DEF_PASS)
    turn_1_lines = _turn_lines(match, 1)
    assert not any("suffers" in line and "Agony" in line for line in turn_1_lines), "Agony should not tick on the cast turn"

    observed_ticks: list[int] = []
    warrior = match.state[warrior_sid]
    for expected in range(1, 11):
        hp = warrior.res.hp
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        assert hp - warrior.res.hp == expected, f"Agony should deal {expected} HP damage"
        turn_lines = _turn_lines(match, match.turn)
        agony_line = next((line for line in turn_lines if participant_ref(warrior_sid) in line and "suffers" in line and "Agony" in line), None)
        assert agony_line is not None, "Agony should produce a per-turn visible tick log"
        parsed = re.search(r"suffers (\d+) Shadow damage from Agony", agony_line)
        assert parsed is not None, "Agony tick log should include numeric damage"
        observed_ticks.append(int(parsed.group(1)))

    assert observed_ticks[:10] == list(range(1, 11)), "Agony visible ticks should ramp exactly 1..10 across the first 10 ticks"
    assert max(observed_ticks) == 10, "Agony visible ticks should not exceed 10 damage"

    submit_turn(match, _DEF_PASS, _DEF_PASS)
    turn_after_last_tick = _turn_lines(match, match.turn)
    assert not any(participant_ref(warrior_sid) in line and "suffers" in line and "Agony" in line for line in turn_after_last_tick), "Agony should expire immediately after its 10-damage tick"

    match.state[warlock_sid].cooldowns["agony"] = []
    match.state[warlock_sid].res.mp = match.state[warlock_sid].res.mp_max
    submit_turn(match, "agony", _DEF_PASS)
    recast_turn = _turn_lines(match, match.turn)
    assert any("uses their bare hands to cast Agony." in line for line in recast_turn), "Warlock should be able to recast Agony once the prior effect expires"
    assert not any("Agony is not stackable." in line for line in recast_turn), "Expired Agony should not block recast"
    return True


def scenario_guarding_boar_takes_damage_over_time() -> bool:
    for caster_class, ability_id, lifesteal in (
        ("warlock", "corruption", 0),
        ("warlock", "unstable_affliction", 0),
        ("warlock", "agony", 0),
        ("priest", "vampiric_touch", effects.effect_template("vampiric_touch")["lifesteal_pct"]),
        ("priest", "devouring_plague", effects.effect_template("devouring_plague")["lifesteal_pct"]),
    ):
        name = ABILITIES[ability_id]["name"]
        match = make_match(caster_class, "hunter", seed=123)
        caster, hunter = _player_states(match)
        caster.res.hp = 40
        boar = _guard_with_boar(hunter)
        if ability_id == "devouring_plague":
            effects.apply_effect_by_id(caster, "shadowy_insight")

        submit_turn(match, ability_id, _DEF_PASS)
        lines = _turn_lines(match, 1)
        cast = next(index for index, line in enumerate(lines) if f"cast {name}." in line)
        assert lines[cast + 1] == f"Barrens Boar intercepts {name} for {participant_ref(hunter.sid)}.", lines
        assert not _has_effect(hunter, ability_id), f"{name} should not land on the guarded Hunter"
        dot = next(fx for fx in boar.effects if fx["id"] == ability_id)
        assert dot["source_sid"] == caster.sid
        left = dot["duration"]
        assert left == ABILITIES[ability_id]["dot"]["duration"] - (ability_id != "agony"), f"{name} should run as long as on a champion"

        # It ticks on the boar alone, and the caster still drains life from it.
        totals = match.combat_totals[caster.sid]
        for _turn in range(2):
            hunter_hp, boar_hp, healed = hunter.res.hp, boar.hp, totals["healing"]
            submit_turn(match, _DEF_PASS, _DEF_PASS)
            tick = boar_hp - boar.hp
            assert tick > 0 and hunter.res.hp == hunter_hp, f"{name} should tick on the boar only"
            assert totals["healing"] - healed == int(tick * lifesteal), f"{name} should heal its caster as usual"

        # A recast on the boar refreshes the running copy.
        caster.cooldowns[ability_id] = []
        if ability_id == "devouring_plague":
            effects.apply_effect_by_id(caster, "shadowy_insight")
        effects.apply_effect_by_id(hunter, "blocking_defence", overrides={"duration": 1, "redirect_to_pet_id": boar.id})
        submit_turn(match, ability_id, _DEF_PASS)
        copies = [fx for fx in boar.effects if fx["id"] == ability_id]
        assert len(copies) == 1 and copies[0]["duration"] == ABILITIES[ability_id]["dot"]["duration"] - 1, name
        if ability_id != "agony":
            assert any(f"refreshes {name}." in line for line in _turn_lines(match, 4)), name

    # Agony keeps growing on the boar and ignores its resistance.
    match = make_match("warlock", "hunter", seed=123)
    _warlock, hunter = _player_states(match)
    boar = _guard_with_boar(hunter)
    boar.stats.update({"def": 400, "magic_resist": 400})
    submit_turn(match, "agony", _DEF_PASS)
    ticks = []
    for _turn in range(11):
        boar_hp = boar.hp
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        ticks.append(boar_hp - boar.hp)
    assert ticks == [*range(1, 11), 0], f"Agony should deal 1 to 10 on the boar and then end: {ticks}"
    return True


def scenario_agony_divine_shield_duel() -> bool:
    match = make_match("paladin", "warlock", seed=444)
    paladin, warlock = _player_states(match)
    submit_turn(match, _DEF_PASS, _DEF_PASS)
    hp = paladin.res.hp
    submit_turn(match, _DEF_PASS, "agony")
    assert paladin.res.hp == hp and _has_effect(paladin, "agony")

    for turn, damage in enumerate((1, 2, 3, 4, 0, 0, 0, 8, 9, 10), start=3):
        submit_turn(match, "divine_shield" if turn == 7 else _DEF_PASS, _DEF_PASS)
        actual = hp - paladin.res.hp
        assert actual == damage, f"Turn {turn}: expected {damage} from Agony, got {actual}"
        hp = paladin.res.hp
        ticks = [line for line in _turn_lines(match, turn) if "damage from Agony" in line]
        assert ticks == ([f"{participant_ref(paladin.sid)} suffers {damage} Shadow damage from Agony."] if damage else [])
        assert _has_effect(paladin, "agony") == (turn < 12)
    assert match.combat_totals[warlock.sid]["damage"] == 37
    return True


def scenario_agony_immunity_tick_boundaries() -> bool:
    for immune_tick in (1, 10):
        match = make_match("warlock", "warlock", seed=445)
        caster, target = _player_states(match)
        submit_turn(match, "agony", _DEF_PASS)
        for tick in range(1, 11):
            hp = target.res.hp
            submit_turn(match, _DEF_PASS, "unending_resolve" if tick == immune_tick else _DEF_PASS)
            assert hp - target.res.hp == (0 if tick == immune_tick else tick), (immune_tick, tick)
        assert not _has_effect(target, "agony")
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        assert match.combat_totals[caster.sid]["damage"] == 55 - immune_tick
    return True


def scenario_agony_application_and_immunity() -> bool:
    match = make_match("paladin", "warlock", seed=446)
    paladin, warlock = _player_states(match)
    submit_turn(match, _DEF_PASS, "corruption")
    assert _has_effect(paladin, "corruption")
    submit_turn(match, "divine_shield", _DEF_PASS)
    assert not _has_effect(paladin, "corruption")
    submit_turn(match, _DEF_PASS, "agony")
    assert not _has_effect(paladin, "agony")
    assert any("Agony. Immune due to Divine Shield!" in line for line in _turn_lines(match, 3))

    # Model immunity gained after a successful application, before the turn ends.
    match = make_match("paladin", "warlock", seed=446)
    paladin, warlock = _player_states(match)
    effects.apply_effect_by_id(paladin, "agony", overrides={
        "source_sid": warlock.sid, "duration": 11, "skip_first_tick": True,
    })
    effects.apply_effect_by_id(paladin, "divine_shield", overrides={"duration": 1})
    hp = paladin.res.hp
    submit_turn(match, _DEF_PASS, _DEF_PASS)
    agony = effects.get_effect(paladin, "agony")
    assert not agony["skip_first_tick"] and agony["tick_damage"] == 1
    assert agony["duration"] == 10 and paladin.res.hp == hp
    submit_turn(match, _DEF_PASS, _DEF_PASS)
    assert hp - paladin.res.hp == 1
    return True


def scenario_agony_absorbed_ticks() -> bool:
    match = make_match("warlock", "warrior", seed=447)
    warlock, warrior = _player_states(match)
    submit_turn(match, "agony", _DEF_PASS)
    effects.add_absorb(warrior, 2, source_name="Test Shield")
    for damage, remaining in ((0, 1), (1, 0), (3, 0)):
        hp = warrior.res.hp
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        assert hp - warrior.res.hp == damage
        assert effects.absorb_total(warrior) == remaining
    assert match.combat_totals[warlock.sid]["damage"] == 4
    return True


def scenario_agony_immune_ticks_have_no_damage_reactions() -> bool:
    for immunity in ("unending_resolve", "cyclone"):
        match = make_match("warlock", "druid", seed=448)
        caster, target = _player_states(match)
        submit_turn(match, "agony", _DEF_PASS)
        # Pair Agony with a lifestealing DoT and real damage reactions.
        effects.apply_effect_by_id(target, "devouring_plague", overrides={
            "source_sid": caster.sid, "tick_damage": 12, "duration": 2,
        })
        effects.apply_effect_by_id(target, "bear_form")
        effects.apply_effect_by_id(target, "feared", overrides={"duration": 3})
        effects.apply_effect_by_id(target, immunity, overrides={"duration": 1})
        effects.add_absorb(target, 2, source_name="Test Shield")
        caster.res.hp -= 20
        target.res.rage = 0
        target.res.mp = 0
        hp = caster.res.hp, target.res.hp
        totals = {sid: dict(values) for sid, values in match.combat_totals.items()}
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        assert (caster.res.hp, target.res.hp) == hp and match.combat_totals == totals
        assert effects.absorb_total(target) == 2 and target.res.rage == 0
        assert _has_effect(target, "feared") and _has_effect(target, "devouring_plague")
        assert not any("suffers" in line for line in _turn_lines(match, 2))
        if immunity == "cyclone":
            assert target.res.mp == 0
        assert effects.get_effect(target, "agony")["tick_damage"] == 2, immunity

        # On the next turn Agony consumes the shield and Plague triggers reactions.
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        assert effects.absorb_total(target) == 0 and target.res.rage > 0
        assert caster.res.hp > hp[0] and not _has_effect(target, "feared")
    return True


def scenario_vampiric_touch_cost_and_expiry():
    for seat in (1, -1):
        match = make_match(*("priest", "warrior")[::seat])
        priest, target = _player_states(match)[::seat]
        priest.res.hp = 40
        priest.res.mp = 29
        assert "Not enough Mana" in resolver.action_submission_error(priest, target, "vampiric_touch")
        priest.res.mp = 30
        assert resolver.action_submission_error(priest, target, "vampiric_touch") is None
        target.stats["def"] = 0
        for turn in range(1, 6):
            cast = "vampiric_touch" if turn == 1 else _DEF_PASS
            with patch.object(resolver, "roll", return_value=2):
                submit_turn(match, *(cast, _DEF_PASS)[::seat])
            if turn == 1:
                # The cue shows the exact spend before ordinary end-of-turn regen.
                snap = SOCKETS.snapshot_for(match, priest.sid)
                row, = snap["enemy_effect_panel"]["debuffs_magical"]
                assert row["duration"] == 3 and "40%" in row["description"]
                assert any(cue["side"] == "you" and cue["res"]["mp"] == 0
                           for row in snap["log_resources"].values() for cue in row)
            assert _has_effect(target, "vampiric_touch") == (turn < 4)
            assert target.res.hp_max - target.res.hp == 5 * min(turn, 4)
            assert priest.res.hp == 40 + 2 * min(turn, 4)


def scenario_dispel_damage_uses_original_caster():
    for seat in (1, -1):
        for case in ("normal", "shield", "mindgames", "denied", "unrelated", "expiry"):
            match = make_match(*("warlock", "priest")[::seat])
            caster, priest = _player_states(match)[::seat]
            caster.stats["int"], priest.stats["int"] = 17, 60
            # 17 * 0.7 + 5 -> 16, then 12 after 10 Shadow resistance.
            priest.stats.update({"def": 0, "shadow_resist": 10})
            priest.res.hp = 50
            if case == "shield":
                effects.add_absorb(priest, 5, source_name="Test shield")
            if case == "mindgames":
                effects.apply_effect_by_id(caster, "mindgames", overrides={"source_sid": priest.sid})
            if case == "denied":
                effects.apply_effect_by_id(priest, "stunned")
            if case == "expiry":
                effects.apply_ability_dot(priest, ABILITIES["unstable_affliction"], tick_damage=5, source_sid=caster.sid)
                effects.get_effect(priest, "unstable_affliction")["duration"] = 1
                actions = (_DEF_PASS, _DEF_PASS)
            else:
                actions = ("corruption" if case == "unrelated" else "unstable_affliction", "mass_dispel")
            rolls = []

            def roll(die, _rng):
                rolls.append(die)
                return 5 if die == "d6" else 2

            with patch.object(resolver, "roll", roll):
                submit_turn(match, *actions[::seat])
            lines = _turn_lines(match, 1)
            triggered = case in ("normal", "shield", "mindgames")
            assert rolls.count("d6") == int(triggered), (case, rolls, lines)
            assert _has_effect(priest, "unstable_affliction") == (case == "denied")
            if triggered:
                assert rolls == ["d4", "d6"]
                assert "Unstable Affliction removed by Mass Dispel!" in lines[-2], lines
                assert lines[-1].startswith(f"{participant_ref(priest.sid)} suffers "), lines
                assert "Shadow damage from the dispelled Unstable Affliction." in lines[-1], lines
                damage = {"normal": 12, "shield": 7, "mindgames": 0}[case]
                assert priest.res.hp == (62 if case == "mindgames" else 50 - damage), lines
                assert match.combat_totals[caster.sid]["damage"] == damage
                assert effects.absorb_total(priest) == 0
            elif case == "expiry":
                assert priest.res.hp == 46, lines
            elif case == "unrelated":
                assert priest.res.hp == 50 and not _has_effect(priest, "corruption")
            elif case == "denied":
                row, = effects.build_effect_panel_payload(priest)["debuffs_magical"]
                assert "70% of the caster's Intellect + d6" in row["description"]

        # Multiple instances are distinct even when their IDs match. An
        # ineligible copy stays and ticks, and no dispel ever rolls for it.
        match = make_match(*("warlock", "priest")[::seat])
        caster, priest = _player_states(match)[::seat]
        priest.stats["def"] = 0
        for allowed in (True, False, True):
            effects.apply_effect_by_id(priest, "unstable_affliction", overrides={
                "source_sid": caster.sid, "dispellable": allowed, "tick_damage": 3,
            })
        caster.stats["int"] = 20
        with patch.object(resolver, "roll", side_effect=[1, 6]) as roll:
            submit_turn(match, *(_DEF_PASS, "mass_dispel")[::seat])
        assert [call.args[0] for call in roll.call_args_list] == ["d6", "d6"]
        assert priest.res.hp_max - priest.res.hp == 15 + 20 + 3
        assert [fx["dispellable"] for fx in priest.effects if fx["id"] == "unstable_affliction"] == [False]

        # The damage follows the effect, not the dispel. Mass Dispel strips this copy
        # from the enemy, so the enemy is hit and the Priest who cast it is not.
        match = make_match(*("warlock", "priest")[::seat])
        bearer, priest = _player_states(match)[::seat]
        bearer.stats["def"] = 0
        priest.stats["int"] = 20
        effects.apply_effect_by_id(bearer, "unstable_affliction", overrides={
            "source_sid": priest.sid, "category": "buff", "tick_damage": 3,
        })
        with patch.object(resolver, "roll", return_value=6):
            submit_turn(match, *(_DEF_PASS, "mass_dispel")[::seat])
        lines = _turn_lines(match, 1)
        assert priest.res.hp == priest.res.hp_max, lines
        assert bearer.res.hp_max - bearer.res.hp == 20, lines
        assert lines[-1] == f"{participant_ref(bearer.sid)} suffers 20 Shadow damage from the dispelled Unstable Affliction.", lines

        for defender, ability in (("mage", "iceblock"), ("paladin", "divine_shield"), ("rogue", "cloak")):
            match = make_match(*("warlock", defender)[::seat])
            caster, bearer = _player_states(match)[::seat]
            effects.apply_ability_dot(bearer, ABILITIES["unstable_affliction"], tick_damage=4, source_sid=caster.sid)
            with patch.object(resolver, "roll", return_value=3) as roll:
                submit_turn(match, *(_DEF_PASS, ability)[::seat])
            assert [call.args[0] for call in roll.call_args_list] == ["d6"], ability
            assert not _has_effect(bearer, "unstable_affliction")
            assert bearer.res.hp == bearer.res.hp_max


def scenario_dot_balance_per_turn_values_and_durations() -> bool:
    checks = [
        ("priest", "vampiric_touch", "vampiric_touch", 0.3, 6, 4),
        ("priest", "devouring_plague", "devouring_plague", 0.4, 4, 7),
        ("warlock", "corruption", "corruption", 0.2, 4, 8),
        ("warlock", "unstable_affliction", "unstable_affliction", 0.3, 4, 10),
    ]
    for caster_class, ability_id, effect_id, scale, die_max, expected_duration in checks:
        match = make_match(caster_class, "warrior", seed=6101)
        caster, target = _player_states(match)
        caster.stats["int"] = 20
        if ability_id == "devouring_plague":
            effects.apply_effect_by_id(caster, "shadowy_insight", overrides={"duration": 2})
        submit_turn(match, ability_id, _DEF_PASS)
        fx = next((effect for effect in target.effects if effect.get("id") == effect_id), None)
        assert fx is not None, f"{ability_id} should apply {effect_id}"
        assert int(ABILITIES[ability_id]["dot"]["duration"]) == expected_duration, f"{ability_id} duration should be {expected_duration}"
        tick_damage = int(fx.get("tick_damage", 0) or 0)
        expected_base = int(caster.stats["int"] * scale)
        roll_component = tick_damage - expected_base
        assert 1 <= roll_component <= die_max, f"{ability_id} tick damage should be Int({scale}x)+d{die_max} per turn"
    return True


def scenario_shaman_healing_stream_hot() -> bool:
    match = make_match("shaman", "warrior", seed=7002)
    shaman_sid, enemy_sid = match.players
    shaman = match.state[shaman_sid]
    enemy = match.state[enemy_sid]
    shaman.res.hp = 50
    shaman.stats["acc"] = 999
    enemy.stats["eva"] = 0
    submit_turn(match, "healing_stream", _DEF_PASS)
    hp_after_cast = shaman.res.hp
    submit_turn(match, _DEF_PASS, _DEF_PASS)
    assert shaman.res.hp > hp_after_cast, "Healing Stream should heal over time"
    return True


def scenario_dot_ticks_deal_at_least_one() -> None:
    """Mitigation never rounds a tick to nothing, for any class, on champions, on pets and in a burst."""
    dots = [effect_id for effect_id, fx in effects.EFFECT_TEMPLATES.items() if fx.get("category") == "dot"]
    assert {"burn", "corruption", "dragon_roar_bleed", "frost_fever"} <= set(dots)
    for seat in (1, -1):
        for effect_id in dots:
            # 1 a tick would be 0 behind any defense, 100 shows that bigger ticks are still reduced.
            for raw, immune in ((1, False), (100, False), (1, True)):
                match = make_match(*("warlock", "hunter")[::seat])
                source, target = _player_states(match)[::seat]
                _add_pet(target, "pet", "frostsaber")
                pet = target.pets["pet"]
                for victim in (target, pet):
                    victim.stats["def"] = 40
                    if isinstance(victim, PetState):
                        victim.hp = victim.hp_max = 500
                    else:
                        victim.res.hp = victim.res.hp_max = 500
                    if immune:
                        effects.apply_effect_by_id(victim, "divine_shield")
                    effects.apply_effect_by_id(victim, effect_id, overrides={
                        "tick_damage": raw, "duration": 3, "source_sid": source.sid})
                submit_turn(match, "pass_turn", "pass_turn")
                lost = (500 - target.res.hp, 500 - pet.hp)
                if immune:
                    assert lost == (0, 0), (effect_id, lost)
                elif raw == 1:
                    assert lost == (1, 1), (effect_id, lost)
                    ticks = [line for line in match.log if "suffers" in line]
                    assert len(ticks) == 2 and all("1 " in line for line in ticks), ticks
                elif not effects.effect_template(effect_id).get("ignore_mitigation"):
                    assert all(1 < amount <= 50 for amount in lost), (effect_id, lost)

    # Under Die by the Sword, Apocalypse bursts each remaining tick for at least 1 as well.
    match = make_match("death_knight", "warrior")
    knight, warrior = _player_states(match)
    warrior.res.hp = warrior.res.hp_max = 500
    warrior.stats.update({"def": 8, "magic_resist": 1})
    for effect_id, tick, turns in (("frost_fever", 2, 4), ("blood_plague", 4, 5)):
        effects.apply_effect_by_id(warrior, effect_id, overrides={
            "tick_damage": tick, "duration": turns, "source_sid": knight.sid})
    with patch.object(resolver, "hit_chance", lambda *_: 100):
        submit_turn(match, "apocalypse", "die_by_sword")
    burst, = [line for line in _turn_lines(match, 1) if "breaks out" in line]
    assert burst.endswith("for 4 Frost damage and 10 Shadow damage!"), burst


def scenario_both_champions_take_ticks_before_lifesteal():
    # Both opening rolls deal 6, so each Priest should have room to drain 2.
    match = make_match("priest", "priest", seed=2)
    submit_turn(match, "vampiric_touch", "vampiric_touch")
    for priest in _player_states(match):
        totals = match.combat_totals[priest.sid]
        assert (totals["damage"], totals["healing"], totals["overhealing"]) == (6, 2, 0)
        assert priest.res.hp == priest.res.hp_max - 4
    lines = _turn_lines(match, 1)
    assert max(i for i, line in enumerate(lines) if "suffers" in line) < min(
        i for i, line in enumerate(lines) if "heals" in line
    )

    # The second tick still heals a Priest brought below zero by the first.
    for reverse in (False, True):
        match = make_match("priest", "warlock")
        priest, enemy = _player_states(match)
        if reverse:
            match.players.reverse()
        priest.res.hp = 3
        for target, source, effect in ((priest, enemy, "corruption"), (enemy, priest, "devouring_plague")):
            target.stats.update({"def": 0, "magic_resist": 0})
            effects.apply_effect_by_id(target, effect, overrides={"tick_damage": 7, "source_sid": source.sid})
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        assert priest.res.hp == 3 and match.phase == "combat"


def scenario_cyclone_stops_lifesteal_and_pet_owner_healing():
    for reverse in (False, True):
        for opponent, opener, seed in (("priest", "vampiric_touch", 0), ("hunter", "call_serpent", 1)):
            match = make_match("druid", opponent, seed=seed)
            druid, target = _player_states(match)
            if reverse:
                match.players.reverse()

            def turn(first, second):
                submit_turn(match, *((second, first) if reverse else (first, second)))

            turn("moonkin", opener)
            turn("wrath", _DEF_PASS)
            hp = target.res.hp
            assert hp < target.res.hp_max
            totals = match.combat_totals[target.sid]
            before = totals.copy()
            if opponent == "hunter":
                serpent = _active_pet(target)
                serpent.hp = 1
            turn("cyclone", _DEF_PASS)
            assert _has_effect(target, "cyclone") and target.res.hp == hp
            assert totals["damage"] > before["damage"]
            assert totals["overhealing"] == before["overhealing"]
            assert totals["healing"] == before["healing"]
            assert totals["pet_overhealing"] == before["pet_overhealing"]
            if opponent == "hunter":
                assert serpent.hp == 9 and totals["pet_healing"] - before["pet_healing"] == 8
            assert not any("heals " in line or f"to {participant_ref(target.sid)}." in line
                           for line in _turn_lines(match, 3))


def scenario_pet_tick_overkill():
    for order in (1, -1):
        match = make_match(*("priest", "warlock")[::order])
        priest, warlock = _player_states(match)[::order]
        priest.res.hp = 30
        _add_pet(warlock, "imp")
        imp = warlock.pets["imp"]
        imp.hp, imp.action_consumed = 2, True
        imp.stats.update({"def": 0, "magic_resist": 0})
        for effect in ("devouring_plague", "vampiric_touch"):
            effects.apply_effect_by_id(imp, effect, overrides={"duration": 3, "tick_damage": 12, "source_sid": priest.sid})
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        lines = _turn_lines(match, 1)
        totals = match.combat_totals[priest.sid]
        assert priest.res.hp == 32 and totals["damage"] == totals["healing"] == 2
        assert any("12 Shadow damage from Devouring Plague" in line for line in lines), lines
        assert not warlock.pets and not any("Vampiric Touch" in line for line in lines), lines
