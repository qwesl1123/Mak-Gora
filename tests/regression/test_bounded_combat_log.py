"""Focused regressions for bounded combat logs and socket input limits."""
from __future__ import annotations

import os
import random
import re
import runpy
import sys
import types
from pathlib import Path
from typing import Any
from unittest.mock import patch

import eventlet

from harness import (
    ABILITIES,
    CLASSES,
    BoundedCombatLog,
    MatchState,
    SOCKETS,
    _detect_duel_html_path,
    _turn_lines,
    effects,
    make_match,
    resolver,
    submit_turn,
)
from games.duel.engine import periodic_items
from games.duel.engine.combat_log import damage_phrase, participant_ref
from .helpers import _add_pet
from .test_admission_and_event_rates import (
    FakeClock, _call, _isolated_admission, _registered_handlers,
)
from .test_lifecycle_expiration import _register_match


availability = sys.modules["games.duel.availability"]


def scenario_bounded_combat_log_retention_rollover() -> bool:
    log = BoundedCombatLog(capacity=3)
    for index in range(9):
        log.append(f"entry-{index}")

    assert len(log) == 3
    assert log == ["entry-6", "entry-7", "entry-8"]
    assert log.sequence == 9

    log.append("entry-9")
    assert log == ["entry-7", "entry-8", "entry-9"]
    assert log.sequence == 10
    return True


def scenario_bounded_combat_log_extend_and_supplied_history() -> bool:
    match = MatchState(
        room_id="bounded-init",
        players=["p1_sid", "p2_sid"],
        max_retained_log_entries=3,
        log=["entry-0", "entry-1", "entry-2", "entry-3", "entry-4"],
    )

    assert isinstance(match.log, BoundedCombatLog)
    assert match.log == ["entry-2", "entry-3", "entry-4"]
    assert match.log.sequence == 5

    match.log.extend(["entry-5", "entry-6", "entry-7"])
    assert match.log == ["entry-5", "entry-6", "entry-7"]
    assert match.log.sequence == 8

    match.log += ["entry-8", "entry-9"]
    assert match.log == ["entry-7", "entry-8", "entry-9"]
    assert match.log.sequence == 10
    return True


def scenario_bounded_combat_log_rejects_non_append_mutations() -> bool:
    log = BoundedCombatLog(
        ["entry-0", "entry-1", "entry-2"],
        capacity=3,
    )
    before_entries = list(log)
    before_sequence = log.sequence
    before_capacity = log.capacity

    assert isinstance(log, list)
    assert list(iter(log)) == before_entries
    assert log[0] == "entry-0"
    assert log[-1] == "entry-2"
    assert log[1:] == ["entry-1", "entry-2"]
    assert log == before_entries
    assert len(log) == 3
    assert "entry-1" in log
    assert repr(log) == repr(before_entries)

    def set_item() -> None:
        log[0] = "replacement"

    def set_slice() -> None:
        log[0:2] = ["replacement"]

    def delete_item() -> None:
        del log[0]

    def delete_slice() -> None:
        del log[0:2]

    def multiply() -> None:
        nonlocal log
        log *= 2

    prohibited_operations = (
        set_item,
        set_slice,
        delete_item,
        delete_slice,
        multiply,
        lambda: log.insert(0, "inserted"),
        log.clear,
        log.pop,
        lambda: log.remove(log[0]),
        log.reverse,
        log.sort,
    )
    for operation in prohibited_operations:
        try:
            operation()
        except TypeError as exc:
            assert "append-only" in str(exc)
        else:
            raise AssertionError(
                f"{operation!r} must not mutate an append-only combat log"
            )

        assert list(log) == before_entries
        assert log.sequence == before_sequence
        assert log.capacity == before_capacity
        assert len(log) <= log.capacity
    return True


def scenario_bounded_combat_log_snapshot_cursor_rollover() -> bool:
    match = MatchState(
        room_id="bounded-snapshot",
        players=["p1_sid", "p2_sid"],
        max_retained_log_entries=35,
    )
    for count in (0, 1, 30, 50):
        match.log.extend(f"entry-{index}" for index in range(match.log.sequence, count))
        view = SOCKETS.snapshot_for(match, match.players[0])
        assert view["match_id"] == match.room_id
        assert view["log_length"] == count
        assert view["log_start"] == max(1, count - 29)
        assert view["log_retained_start"] == max(1, count - 34)
        assert view["log"] == match.log[-30:]

    first = SOCKETS.snapshot_for(match, match.players[0])
    second = SOCKETS.snapshot_for(match, match.players[0])
    assert len(match.log) == 35
    assert len(first["log"]) == availability.SNAPSHOT_LOG_ENTRY_LIMIT == 30
    assert first["log"] == [f"entry-{index}" for index in range(20, 50)]
    assert first["log_length"] == second["log_length"] == 50

    match.log.append("entry-50")
    third = SOCKETS.snapshot_for(match, match.players[0])
    assert len(match.log) == 35
    assert third["log_length"] == 51
    assert (third["log_start"], third["log_retained_start"]) == (22, 17)
    assert third["log"][-1] == "entry-50"
    return True


def scenario_bounded_combat_log_periodic_immunity_detector() -> bool:
    match = make_match(
        "warrior",
        "mage",
        p1_items={"trinket": "vial_of_shadows"},
        seed=9801,
    )
    match.log = BoundedCombatLog(
        ["retained-0", "retained-1", "retained-2"],
        capacity=3,
    )
    activations = periodic_items.collect_periodic_item_activations(
        match,
        current_turn=5,
    )
    assert len(activations) == 1

    application_count = 0

    def fake_apply_damage(*args: Any, **kwargs: Any) -> dict[str, Any]:
        nonlocal application_count
        application_count += 1
        if application_count == 1:
            match.log.append("Canonical shared-pipeline immunity line.")
        return {}

    original_is_damage_immune = periodic_items.is_damage_immune
    periodic_items.is_damage_immune = lambda target, school: True
    try:
        context = periodic_items.PeriodicItemHandlerContext(
            match=match,
            global_turn=5,
            rng=random.Random(9801),
            player_sids=tuple(match.players),
            turn_context=object(),
            apply_damage=fake_apply_damage,
        )
        periodic_items.periodic_global_damage(activations[0], context)
    finally:
        periodic_items.is_damage_immune = original_is_damage_immune

    fallback_lines = [line for line in match.log if "cannot harm" in line]
    assert application_count == 2
    assert match.log.sequence == 6
    assert "Canonical shared-pipeline immunity line." in match.log
    assert len(fallback_lines) == 1, \
        "A full log must not make retained length look unchanged after an append"
    assert participant_ref(match.players[1]) in fallback_lines[0], \
        "The no-log damage application must still receive the handler fallback"
    return True


def scenario_bounded_combat_log_short_duel_is_unchanged() -> bool:
    match = make_match("warrior", "mage", seed=123)
    submit_turn(match, "pass_turn", "pass_turn")

    expected_log = [
        "Turn 1",
        f"{participant_ref(match.players[0])} uses their bare hands to cast Pass Turn. Passes the turn.",
        f"{participant_ref(match.players[1])} uses their bare hands to cast Pass Turn. Passes the turn.",
    ]
    assert match.log == expected_log
    assert match.log.sequence == len(expected_log)
    assert len(match.log) < match.log.capacity

    snapshot = SOCKETS.snapshot_for(match, match.players[0])
    assert snapshot["log"] == [
        "Turn 1",
        "Warrior(you) uses their bare hands to cast Pass Turn. Passes the turn.",
        "Mage uses their bare hands to cast Pass Turn. Passes the turn.",
    ]
    assert snapshot["log_length"] == len(expected_log)
    return True


def _both_player_orders(first, second, *, seed=123, first_items=None):
    """Keep role references stable while exchanging P1 and P2."""
    for index, (left, right) in enumerate(((first, second), (second, first))):
        items = (first_items, None) if index == 0 else (None, first_items)
        match = make_match(left[0], right[0], *items, seed=seed, players=("arena-A", "arena-B"))
        actors = [match.state[sid] for sid in match.players]
        yield match, (left[1], right[1]), actors[index], actors[1 - index]


def scenario_control_and_protection_log_priority() -> bool:
    for ability, name in (("blink", "Blink"), ("fireball", "Fireball"), ("iceblock", "Ice Block")):
        for match, actions, rogue, mage in _both_player_orders(("rogue", "cheap_shot"), ("mage", ability)):
            submit_turn(match, *actions)
            cast, response = match.log[1:3]
            if ability == "iceblock":
                # Ice Block stops the stun, so it comes first.
                cast, response = response, cast
            assert cast.startswith(f"{participant_ref(rogue.sid)} uses their bare hands to cast Cheap Shot.")
            assert rogue.cooldowns == {"cheap_shot": [2]} and mage.res.mp == 80
            if ability == "iceblock":
                assert cast.endswith("Immune due to Ice Block!") and "cast Ice Block." in response
                assert effects.get_effect(mage, "iceblock")["duration"] == 2
            else:
                assert cast.endswith("Target stunned.")
                assert response == f"{participant_ref(mage.sid)} tries to use {name} but is stunned and cannot act."
                assert not mage.cooldowns and not mage.effects

    # Blink already active from the previous turn can avoid incoming control.
    for match, actions, rogue, mage in _both_player_orders(("rogue", "cheap_shot"), ("mage", "fireball")):
        setup = ("pass_turn", "blink") if match.players[0] == rogue.sid else ("blink", "pass_turn")
        submit_turn(match, *setup)
        submit_turn(match, *actions)
        control, attack = _turn_lines(match, 2)
        assert "cast Cheap Shot. Target blinks away — Miss." in control
        cues = SOCKETS.snapshot_for(match, rogue.sid).get("log_status", {})
        assert not any(cue["side"] == "enemy" for row in cues.values() for cue in row)
        assert "cast Fireball." in attack and rogue.res.hp < rogue.res.hp_max
        assert not effects.get_effect(mage, "blink")

    for ability, name, outcome, duration in (
        ("blink", "Blink", "Target blinks away — Miss.", 1),
        ("iceblock", "Ice Block", "Immune due to Ice Block!", 2),
    ):
        for match, actions, caster, defender in _both_player_orders(("mage", "fireball"), ("mage", ability)):
            submit_turn(match, *actions)
            assert match.log[1].startswith(f"{participant_ref(defender.sid)} uses their bare hands to cast {name}.")
            assert match.log[2].startswith(f"{participant_ref(caster.sid)} uses their bare hands to cast Fireball.")
            assert match.log[2].endswith(outcome)
            assert caster.res.mp == 72 and defender.res.hp == defender.res.hp_max
            assert effects.get_effect(defender, ability)["duration"] == duration

    # A full immunity wins over a school-specific ward. Every hit gets a
    # result, but each viewer should only read the name once in the cast.
    for match, actions, mage, paladin in _both_player_orders(("mage", "arcane_barrage"), ("paladin", "divine_shield")):
        effects.apply_effect_by_id(paladin, "cloak_of_shadows")
        submit_turn(match, *actions)
        assert paladin.res.hp == paladin.res.hp_max
        for viewer in match.players:
            snap = SOCKETS.snapshot_for(match, viewer)
            line = snap["log"][2]
            assert "cast Arcane Barrage." in line and line.count("Immune due to Divine Shield!") == 1, line
            assert line.count("Immune!") == 2 and "Cloak" not in line, line
            assert snap["log"] == SOCKETS._combat_log_payload(match, viewer, after=0)["log"]
    return True


def scenario_defense_logs_before_the_control_it_stops() -> bool:
    """A defense that stops a same-turn cast comes first, whoever is player 1."""
    for opponent, control in ((("death_knight", "asphyxiate"), "Asphyxiate"), (("priest", "mindgames"), "Mindgames")):
        for match, actions, caster, warlock in _both_player_orders(opponent, ("warlock", "unending_resolve")):
            submit_turn(match, *actions)
            defense, stopped = _turn_lines(match, 1)[:2]
            assert defense.startswith(f"{participant_ref(warlock.sid)} uses their bare hands to cast Unending Resolve.")
            assert stopped.startswith(f"{participant_ref(caster.sid)} uses their bare hands to cast {control}.")
            assert stopped.endswith("Immune due to Unending Resolve!"), stopped

    # A protection carried over from turn one gets the credit, even if a
    # different defense is cast on turn two and the old one expires that turn.
    for match, actions, warlock, knight in _both_player_orders(
        ("warlock", "fear"), ("death_knight", "icebound_fortitude"),
    ):
        setup = ("pass_turn", "lichborne") if match.players[0] == warlock.sid else ("lichborne", "pass_turn")
        submit_turn(match, *setup)
        after = match.log.sequence
        submit_turn(match, *actions)
        assert not effects.has_effect(knight, "lichborne") and not effects.has_effect(knight, "feared")
        for viewer in match.players:
            snapshot = SOCKETS.snapshot_for(match, viewer)
            lines = snapshot["log"][after:]
            assert lines == SOCKETS._combat_log_payload(match, viewer, after=after)["log"]
            assert lines[1].endswith("cast Fear. Immune due to Lichborne!"), lines
            assert "cast Icebound Fortitude." in lines[2], lines

    # An attacker's forced miss takes precedence over an immunity check
    # that would otherwise have blocked the stun.
    for match, actions, knight, warlock in _both_player_orders(
        ("death_knight", "asphyxiate"), ("warlock", "unending_resolve"),
    ):
        effects.apply_effect_by_id(knight, "earth_shock")
        submit_turn(match, *actions)
        miss, defense = _turn_lines(match, 1)[:2]
        assert miss.endswith("cast Asphyxiate. Miss because of Earth Shock!"), miss
        assert "cast Unending Resolve." in defense

    # These defenses don't stop Mindgames, so it keeps its place above them.
    for defense_id in ("icebound_fortitude", "lichborne"):
        for match, actions, priest, knight in _both_player_orders(
            ("priest", "mindgames"), ("death_knight", defense_id),
        ):
            submit_turn(match, *actions)
            landed, defense = _turn_lines(match, 1)[:2]
            assert "cast Mindgames. Assaults the enemy's mind." in landed, (defense_id, landed)
            assert f"cast {ABILITIES[defense_id]['name']}." in defense and effects.has_effect(knight, defense_id)

    # Fear stops Icebound Fortitude, so it stays above the denied attempt.
    for match, actions, warlock, knight in _both_player_orders(
        ("warlock", "fear"), ("death_knight", "icebound_fortitude"),
    ):
        submit_turn(match, *actions)
        fear, denied = _turn_lines(match, 1)[:2]
        assert "cast Fear." in fear
        assert denied == f"{participant_ref(knight.sid)} tries to use Icebound Fortitude but is feared and cannot act."
    return True


def scenario_forced_miss_log_priority() -> bool:
    for opponent, name in ((("mage", "fireball"), "Fireball"), (("warrior", "dragon_roar"), "Dragon Roar")):
        for match, actions, druid, attacker in _both_player_orders(("druid", "typhoon"), opponent):
            effects.apply_form(druid, "moonkin_form")
            attacker.stats["acc"] = 999
            attacker.res.rage = attacker.res.rage_max
            submit_turn(match, *actions)
            cast, miss = _turn_lines(match, 1)
            assert cast == f"{participant_ref(druid.sid)} uses their bare hands to cast Typhoon. Blasts enemy away."
            assert miss.startswith(f"{participant_ref(attacker.sid)} uses their bare hands to cast {name}.")
            assert miss.endswith("Miss because of Typhoon!") and druid.res.hp == druid.res.hp_max
            assert effects.get_effect(attacker, "typhoon_disoriented")["duration"] == 1

    # Earth Shock is an on-hit rider. Both committed attacks land in player
    # order and the forced miss applies to the following turn.
    for match, actions, shaman, mage in _both_player_orders(("shaman", "earth_shock"), ("mage", "fireball")):
        shaman.stats["acc"] = mage.stats["acc"] = 999
        submit_turn(match, *actions)
        for sid, line in zip(match.players, _turn_lines(match, 1)[-2:], strict=True):
            assert line.startswith(f"{participant_ref(sid)} uses ") and "Deals " in line
        assert effects.get_effect(mage, "earth_shock")["duration"] == 1
        hp = shaman.res.hp
        submit_turn(match, *("pass_turn" if action == "earth_shock" else action for action in actions))
        assert any("cast Fireball." in line and line.endswith("Miss because of Earth Shock!") for line in _turn_lines(match, 2))
        assert shaman.res.hp == hp and not effects.get_effect(mage, "earth_shock")
    return True


def scenario_earth_shock_spoils_only_single_target_casts() -> bool:
    """Every harmful single-target cast misses and says why. Area attacks and everything else go through."""
    reason = "Miss because of Earth Shock!"
    area = {"psychic_scream", "astral_explosion", "flare"}
    single, spared = set(), set()
    with patch.object(resolver, "hit_chance", lambda *_: 100):
        for ability_id, ability in ABILITIES.items():
            if ability_id == "pass_turn" or "passive" in ability["tags"]:
                continue
            is_area = "aoe" in ability["tags"] or ability_id in area
            harmful = any(ability.get(key) for key in ("dice", "scaling", "flat_damage", "target_effects", "dot"))
            weapon = ability.get("requires_weapon")
            for match, actions, actor, target in _both_player_orders(
                (ability.get("classes", ["warrior"])[0], ability_id), ("shaman", "pass_turn"),
                first_items={"weapon": weapon} if weapon else None,
            ):
                target.res.hp = target.res.hp_max = 1000
                for key in ("mp", "energy", "rage", "runic_power"):
                    setattr(actor.res, key, getattr(actor.res, f"{key}_max"))
                if "requires_target_hp_below" in ability:
                    target.res.hp = 100
                if "requires_actor_hp_below" in ability:
                    actor.res.hp = 1
                if "requires_form" in ability:
                    effects.apply_form(actor, ability["requires_form"])
                if "requires_effect" in ability:
                    effects.apply_effect_by_id(actor, ability["requires_effect"])
                if ability.get("requires_circle"):
                    effects.apply_effect_by_id(actor, "demonic_circle")
                if ability.get("requires_active_pet"):
                    _add_pet(actor, "pet", "emerald_serpent")
                for key in ("transform_pet", "sacrifice_pet"):
                    if key in ability:
                        _add_pet(actor, "pet", "ghoul")
                if actor.pets:
                    actor.pets["pet"].action_consumed = True
                effects.apply_effect_by_id(actor, "earth_shock", overrides={"duration": 1})
                hp = target.res.hp
                submit_turn(match, *actions)
                text = "\n".join(_turn_lines(match, 1))
                assert f"cast {ability['name']}" in text, (ability_id, text)
                assert (reason in text) == (harmful and not is_area), (ability_id, text)
                if reason in text:
                    single.add(ability_id)
                    assert target.res.hp == hp and not [fx for fx in target.effects if fx.get("source_sid") == actor.sid], ability_id
                    assert ability["cooldown"] <= 1 or actor.cooldowns.get(ability_id), (ability_id, "it was still cast")
                else:
                    spared.add(ability_id)
                    if is_area and ability.get("scaling"):
                        assert target.res.hp < hp, (ability_id, text)
                assert not effects.has_effect(actor, "earth_shock")
    assert single >= {"basic_attack", "fireball", "agony", "corruption", "asphyxiate", "kidney_shot", "cyclone", "typhoon", "mindgames"}
    assert spared >= {"dragon_roar", "blood_boil", "psychic_scream", "holy_light", "raise_dead", "dark_simulacrum"}

    # A missed stun doesn't count against the enemy's own cast, whoever is player 1.
    for match, actions, knight, mage in _both_player_orders(("death_knight", "asphyxiate"), ("mage", "fireball")):
        mage.stats["acc"] = 999
        effects.apply_effect_by_id(knight, "earth_shock", overrides={"duration": 1})
        submit_turn(match, *actions)
        assert knight.res.hp < knight.res.hp_max and not effects.has_effect(mage, "stunned")
        assert any(line.endswith(f"cast Asphyxiate. {reason}") for line in _turn_lines(match, 1))
    # The stun cast on the same turn as Earth Shock is already committed.
    for match, actions, knight, shaman in _both_player_orders(("death_knight", "runic_strike"), ("shaman", "earth_shock")):
        knight.stats["acc"] = shaman.stats["acc"] = 999
        knight.res.runic_power = 15
        submit_turn(match, *actions)
        assert shaman.res.hp < shaman.res.hp_max and effects.has_effect(knight, "earth_shock")
    return True


def scenario_proc_reminders_before_actions_and_damage() -> bool:
    duels = _both_player_orders(
        ("mage", "fire_blast"), ("hunter", "wildfire_bomb"), seed=5, first_items={"weapon": "thunderfury"},
    )
    for match, actions, mage, hunter in duels:
        mage.stats["acc"] = hunter.stats["acc"] = 999
        submit_turn(match, *actions)
        reminders = {
            mage.sid: f"{participant_ref(mage.sid)} Has HOT STREAK!",
            hunter.sid: f"{participant_ref(hunter.sid)} has Arcane Surge!",
        }
        assert match.log[:3] == ["Turn 1", *(reminders[sid] for sid in match.players)]
        for sid in match.players:
            view = SOCKETS.snapshot_for(match, sid)
            lines = view["log"]
            assert lines == SOCKETS._combat_log_payload(match, sid, after=0)["log"]
            # The weapon proc stays right below the cast that triggered it.
            if match.players[0] == mage.sid:
                blast, proc, bomb, burn = lines[3:7]
            else:
                bomb, burn, blast, proc = lines[3:7]
            assert "cast Fire Blast." in blast and "cast Wildfire Bomb." in bomb
            assert "Wildfire Bomb applies Wildfire Burn" in burn
            assert "blasts the target with lightning" in proc and "Nature damage." in proc
            assert "from Wildfire Burn." in lines[7]
            assert view["log_damage"][lines.index(proc)][0][2] == "nature"

    for match, actions, hunter, shaman in _both_player_orders(("hunter", "wildfire_bomb"), ("shaman", "pass_turn")):
        shaman.res.hp = 30
        submit_turn(match, *actions)
        # The proc opens the turn. The health reminder waits for the final HP.
        assert match.log[1] == f"{participant_ref(hunter.sid)} has Arcane Surge!"
        assert match.log[-1] == f"{participant_ref(shaman.sid)} can use Astral Shift!"

    for match, actions, mage, hunter in _both_player_orders(("mage", "fire_blast"), ("hunter", "call_boar"), seed=5):
        hunter.hunter_pet_memory["barrens_boar"] = {"hp": 30, "rage": 10}
        submit_turn(match, *actions)
        assert match.log[1] == f"{participant_ref(mage.sid)} Has HOT STREAK!"
        # The Boar cannot guard before it is called, whoever is player 1.
        call, brace, blast, intercept = match.log[2:6]
        assert "cast Call Barrens Boar. calls for Barrens Boar." in call and "Barrens Boar braces" in brace, match.log
        assert "cast Fire Blast." in blast and "intercepts Fire Blast" in intercept, match.log
    return True


def scenario_equal_priority_log_order() -> bool:
    for first, second in (
        (("mage", "ring_of_ice"), ("paladin", "hammer_of_justice")),
        (("mage", "blink"), ("mage", "iceblock")),
        (("mage", "fireball"), ("mage", "fire_blast")),
        (("mage", "fireball"), ("paladin", "holy_light")),
    ):
        for match, actions, mage, other in _both_player_orders(first, second):
            submit_turn(match, *actions)
            start = 2 if second[1] == "fire_blast" else 1
            for sid, line in zip(match.players, match.log[start:start + 2], strict=True):
                assert line.startswith(f"{participant_ref(sid)} uses their bare hands to cast ")
            if first[1] == "ring_of_ice":
                assert effects.get_effect(mage, "stunned")["duration"] == 1
                assert effects.get_effect(other, "ring_of_ice_freeze")["duration"] == 1
            if second[1] == "fire_blast":
                assert match.log[1] == f"{participant_ref(other.sid)} Has HOT STREAK!"
    return True


def scenario_multihit_log_priority_and_recovery() -> bool:
    duels = _both_player_orders(("mage", "arcane_barrage"), ("paladin", "shield_of_vengeance"))
    for match, actions, mage, paladin in duels:
        match.log = BoundedCombatLog(["Earlier"] * 35, capacity=35)
        rng = resolver.rng_for(match.seed, match.turn)
        with patch.object(resolver, "rng_for", return_value=rng):
            submit_turn(match, *actions)
        assert rng.random() == 0.18748790947156002  # Next draw after the original seeded shield and hit rolls.
        assert (mage.res.hp, mage.res.mp, paladin.res.hp, paladin.res.mp) == (78, 67, 90, 64)
        assert (match.combat_totals[mage.sid]["damage"], match.combat_totals[paladin.sid]["damage"]) == (10, 12)
        for viewer in match.players:
            snapshot = SOCKETS.snapshot_for(match, viewer)
            recovered = SOCKETS._combat_log_payload(match, viewer, after=35)
            lines = recovered["log"]
            assert (snapshot["log_start"], recovered["log_start"], recovered["log_length"]) == (11, 36, 40)
            assert snapshot["log"][-5:] == lines
            assert lines[1].startswith(("Paladin(you)" if viewer == paladin.sid else "Paladin") + " uses ")
            assert "grants 12 absorb." in lines[1] and "cast Arcane Barrage." in lines[2]
            assert lines[3] == "Shield of Vengeance explodes!" and lines[4].endswith("12 Holy damage.")
            offset = recovered["log_start"] - snapshot["log_start"]
            assert recovered["log_damage"] == {i - offset: spans for i, spans in snapshot["log_damage"].items()}
            assert [lines[2][a:b] for a, b, school, *_ in recovered["log_damage"][2] if school == "arcane"] == [
                "9 Arcane", "7 Arcane", "6 Arcane",
            ]
    return True


def scenario_secondary_log_priority_and_pet_ticks() -> bool:
    for match, actions, hunter, warlock in _both_player_orders(("hunter", "wildfire_bomb"), ("warlock", "drain_life")):
        _add_pet(warlock, "imp")
        hunter.stats["acc"] = warlock.stats["acc"] = 999
        submit_turn(match, *actions)
        lines = _turn_lines(match, 1)
        surge, bomb, burn, drain, healing = lines[:5]
        assert "cast Wildfire Bomb." in bomb and "cast Drain Life." in drain
        assert burn == f"Wildfire Bomb applies Wildfire Burn on {participant_ref(warlock.sid)}."
        assert surge == f"{participant_ref(hunter.sid)} has Arcane Surge!"
        assert healing == f"{participant_ref(warlock.sid)} drains 8 HP."
        assert lines[5:] == [
            f"{participant_ref(warlock.sid)}'s Imp casts Firebolt for 3 Fire damage.",
            f"{participant_ref(warlock.sid)} suffers 7 Fire damage from Wildfire Burn.",
        ]
        assert effects.get_effect(warlock, "wildfire_burn")["duration"] == 1
        assert effects.get_effect(hunter, "arcane_surge")["duration"] == 2
    return True


def scenario_bounded_combat_log_new_match_cursor_reset() -> bool:
    html = _detect_duel_html_path().read_text(encoding="utf-8")
    handler = html.split('socket.on("duel_role",', 1)[1].split("      });", 1)[0]
    assert handler.index("resetLogSync(matchId);") < handler.index("myRole = role;")
    reset = html.split("function resetLogSync(", 1)[1].split("function continueLogSync(", 1)[0]
    assert "lastLogLength = 0;" in reset and "clearTimeout(" in reset
    # No effect of the old duel may play on over the boxes of the next.
    assert "window.barFx?.stop();" in reset and "window.fxStage?.stop();" in reset
    assert 'socket.on("duel_log_sync_response"' in html
    assert 'socket.emit("duel_log_sync_request"' in html
    assert "lastLogLength = total;" not in html

    with _isolated_admission(), _registered_handlers(assert_unlocked=True) as (io, *_):
        for sid in ("first", "second"):
            _call(io, sid, "duel_queue")
        match = SOCKETS.state.get_match_by_sid("first")
        for sid, role in zip(match.players, ("P1", "P2")):
            events = [(name, data) for name, data, kw in io.emitted if kw["to"] == sid]
            assert events[0] == ("duel_role", (role, match.room_id))
            assert events[1][0] == "duel_snapshot"
            assert events[1][1]["match_id"] == match.room_id
    return True


def scenario_combat_log_recovery_ranges_and_summary() -> bool:
    clock = FakeClock(100)
    with _isolated_admission(clock=clock), _registered_handlers(assert_unlocked=True) as (io, *_):
        match = _register_match(make_match("warrior", "priest"), clock())
        p1, p2 = match.players

        def recover(sid, after):
            clock.advance(5)
            before = repr(match), match.log.sequence
            count = len(io.emitted)
            _call(io, sid, "duel_log_sync_request", {"match_id": match.room_id, "after": after})
            assert (repr(match), match.log.sequence) == before
            assert len(io.emitted) == count + 1
            event, payload, target = io.emitted[-1]
            assert event == "duel_log_sync_response" and target == {"to": sid}
            assert set(payload) == {"match_id", "after", "log_start", "log_retained_start", "log_length", "log", "log_damage"}
            assert (payload["match_id"], payload["after"]) == (match.room_id, after)
            return payload

        match.log.extend(str(n) for n in range(1, 71))
        view = SOCKETS.snapshot_for(match, p1)
        assert (view["log_start"], view["log_length"]) == (41, 70)
        result = recover(p1, 25)
        assert (result["log_start"], result["log_retained_start"]) == (26, 1)
        assert result["log"] == [str(n) for n in range(26, 71)]
        empty = recover(p1, 70)
        assert empty["log"] == [] and empty["log_start"] == 71 and empty["log_length"] == 70

        match.log = BoundedCombatLog(match.log, capacity=35)
        match.log.extend(str(n) for n in range(71, 81))
        result = recover(p1, 25)
        assert result["log_start"] == result["log_retained_start"] == 46
        assert result["log"] == [str(n) for n in range(46, 81)]
        match.log.append(f"{participant_ref(p1)} Victory Rush {participant_ref(p2)} Imp {SOCKETS.THUNDERFURY_NAME}")
        match.state[p1].stats["acc"] = 999
        match.state[p2].res.hp = 1
        for sid, ability in ((p1, "basic_attack"), (p2, "pass_turn")):
            _call(io, sid, "duel_action", {"ability_id": ability, "turn": 0})
        assert match.phase == "ended" and match.ended_at == clock()
        assert io.emitted[-1][1] == ("Duel ended.", {"match_id": match.room_id, "log_length": match.log.sequence})
        for sid, label in ((p1, "Warrior(you)"), (p2, "Priest(you)")):
            result = recover(sid, 0)
            assert len(result["log"]) == 35 and result["log_length"] == match.log.sequence
            assert result["log"][-30:] == SOCKETS.snapshot_for(match, sid)["log"]
            line = next(line for line in result["log"] if "Victory Rush" in line)
            assert label in line and "Imp" in line and "[[fx:fx_thunderfury]]" in line
            assert result["log"][-2].startswith("Post-Combat Summary|T:1|FD:")
            assert "{" not in result["log"][-2]
    return True


def scenario_shared_prefix_mirror_terminal_recovery() -> bool:
    clock = FakeClock(100)
    with _isolated_admission(clock=clock), _registered_handlers(assert_unlocked=True) as (io, *_):
        match = _register_match(make_match("hunter", "hunter", players=("arena-A", "arena-B")), clock())
        first, second = match.players
        match.log = BoundedCombatLog(capacity=35)
        match.log.extend(["Earlier turn"] * 10)
        match.log.extend([f"{participant_ref(first)} vs {participant_ref(second)}"] * 25)
        for player in match.state.values():
            player.stats["acc"] = 999
        match.state[second].res.hp = 21
        for sid in match.players:
            _call(io, sid, "duel_action", {"ability_id": "wildfire_bomb", "turn": 0})
        assert match.winner == first and match.log.sequence == 46
        for sid, a, b in ((first, "Hunter(you)", "Hunter"), (second, "Hunter", "Hunter(you)")):
            snapshot = SOCKETS.snapshot_for(match, sid)
            assert (snapshot["log_start"], snapshot["log_retained_start"], snapshot["log_length"]) == (17, 12, 46)
            assert snapshot["log"][-11:] == [
                "Turn 1", f"{a} has Arcane Surge!", f"{b} has Arcane Surge!",
                f"{a} uses their bare hands to cast Wildfire Bomb. Roll d8 = 7. Deals 13 Fire damage.",
                f"Wildfire Bomb applies Wildfire Burn on {b}.",
                f"{b} uses their bare hands to cast Wildfire Bomb. Roll d8 = 7. Deals 13 Fire damage.",
                f"Wildfire Bomb applies Wildfire Burn on {a}.",
                f"{a} suffers 8 Fire damage from Wildfire Burn.",
                f"{b} suffers 8 Fire damage from Wildfire Burn.",
                "Post-Combat Summary|T:1|FD:21|FH:0|FPH:0|FDPT:21.0|ED:21|EH:0|EPH:0|EDPT:21.0",
                f"{a} wins the duel.",
            ]
            _call(io, sid, "duel_log_sync_request", {"match_id": match.room_id, "after": 5})
            event, recovered, target = io.emitted[-1]
            assert event == "duel_log_sync_response" and target == {"to": sid}
            assert (recovered["log_start"], recovered["log_retained_start"], recovered["log_length"]) == (12, 12, 46)
            assert recovered["log"] == [f"{a} vs {b}"] * 5 + snapshot["log"]
            for member in match.players:
                assert all(member not in line and participant_ref(member) not in line for line in recovered["log"])
    return True


def scenario_damage_log_metadata_and_recovery() -> bool:
    match = make_match("warrior", "priest", seed=1, players=("same-A", "same-B"))
    match.log.extend(["Earlier turn"] * 32)
    submit_turn(match, "victory_rush", "mindgames")
    untyped = damage_phrase(10, {"school": "none"})
    match.log.append(f"🌙 {participant_ref(match.players[0])} takes {untyped}. Literal 12 Fire damage.")
    for viewer in match.players:
        snapshot = SOCKETS.snapshot_for(match, viewer)
        recovered = SOCKETS._combat_log_payload(match, viewer, after=0)
        assert recovered["log"][-30:] == snapshot["log"]
        for payload in (snapshot, recovered):
            lines = payload["log"]
            assert all("\ue002" not in line and "\ue003" not in line for line in lines)
            assert lines[-1].endswith("takes 10 damage. Literal 12 Fire damage.")
            parts = [
                (lines[i][start:end], school)
                for i, ranges in payload["log_damage"].items()
                for start, end, school in ranges
            ]
            assert parts == [
                ("7 Physical", "physical"), ("22 Shadow", "shadow"),
                ("7 Physical", "physical"), ("10", "none"),
            ], parts
    return True


def scenario_critical_damage_components() -> bool:
    match = make_match("mage", "priest", seed=10)
    match.state[match.players[0]].stats["crit"] = 50
    submit_turn(match, "arcane_barrage", "shield")
    for viewer in match.players:
        snapshot = SOCKETS.snapshot_for(match, viewer)
        recovery = SOCKETS._combat_log_payload(match, viewer, after=1)
        line = snapshot["log"][2]
        assert recovery["log"][1] == line and line.count("8 absorbed by Power Word: Shield") == 2
        spans = snapshot["log_damage"][2]
        assert spans == recovery["log_damage"][1]
        assert [(line[a:b], school, flag) for a, b, school, *flag in spans] == [
            ("8 Arcane", "arcane", []), ("8 Arcane", "arcane", [True]), ("5 Arcane", "arcane", []),
        ]

    match = make_match("druid", "warlock", seed=1)
    druid, warlock = (match.state[sid] for sid in match.players)
    druid.stats["crit"] = 100
    submit_turn(match, "bear", "pass_turn")
    _add_pet(warlock, "imp1")
    druid.res.rage = 100
    submit_turn(match, "swipe", "pass_turn")
    payload = SOCKETS.snapshot_for(match, druid.sid)
    assert "Swipe hits" in payload["log"][5]
    assert [payload["log_damage"][i][0][3] for i in (4, 5)] == [True, True]
    return True


def scenario_live_status_reveal_metadata() -> bool:
    for ability, turns in (("cheap_shot", 1), ("kidney_shot", 2)):
        match = make_match("rogue", "mage")
        submit_turn(match, ability, "fireball")
        for viewer, side in zip(match.players, ("enemy", "you")):
            snap = SOCKETS.snapshot_for(match, viewer)
            cues = snap["log_status"]
            stun, = [cue for cue in cues[1] if cue["side"] == side]
            assert snap["log"][1][:stun["end"]].endswith("Target stunned.")
            assert stun["effects"][0]["id"] == "stunned"
            assert stun["panel"]["debuffs_physical"][0]["duration"] == turns
            assert 2 not in cues and "cannot act" in snap["log"][2]
            final = snap[side + "_effect_panel"]["debuffs_physical"]
            assert [row["duration"] for row in final] == ([1] if turns == 2 else [])
            history = SOCKETS._combat_log_payload(match, viewer, after=0)
            assert history["log"] == snap["log"] and "log_status" not in history
            assert all(sid not in str(cues) for sid in match.players)
        submit_turn(match, "pass_turn", "fireball")
        assert all(seq > 3 for seq in match.log.status_cues)

    match = make_match("paladin", "paladin")
    submit_turn(match, "hammer_of_justice", "hammer_of_justice")
    for viewer, order in zip(match.players, (["enemy", "you"], ["you", "enemy"])):
        snap = SOCKETS.snapshot_for(match, viewer)
        assert [cue["side"] for cues in snap["log_status"].values() for cue in cues] == order

    for protection, actor, action in (
        ("iceblock", "rogue", "cheap_shot"),
        ("aspect_of_turtle", "rogue", "kidney_shot"),
        ("cloak_of_shadows", "warlock", "fear"),
    ):
        match = make_match(actor, "warrior")
        effects.apply_effect_by_id(match.state[match.players[1]], protection)
        submit_turn(match, action, "pass_turn")
        snap = SOCKETS.snapshot_for(match, match.players[0])
        assert "immune" in snap["log"][1].lower() or "Miss!" in snap["log"][1]
        assert all(cue["side"] != "enemy" for row in snap.get("log_status", {}).values() for cue in row)
    return True


def scenario_status_caster_and_panel_metadata() -> bool:
    for owner, action, expected in (
        ("rogue", "kidney_shot", "Stunned"), ("paladin", "hammer_of_justice", "Stunned"),
        ("shaman", "capacitor_totem", "Stunned"), ("druid", "cyclone", "CYCLONED"),
        ("mage", "ring_of_ice", "Frozen"), ("hunter", "freezing_trap", "Frozen"),
        ("shaman", "frost_shock", "Frozen"), ("warlock", "fear", "Feared"),
        ("priest", "psychic_scream", "Feared"), ("hunter", "call_boar", "Guarded"),
    ):
        for match, actions, caster, target in _both_player_orders((owner, action), ("warrior", "pass_turn")):
            if action == "cyclone":
                effects.apply_form(caster, "moonkin_form")
            submit_turn(match, *actions)
            if action == "call_boar":
                caster.pending_pet_command = "special"
                target = caster
            if action in ("call_boar", "capacitor_totem"):
                submit_turn(match, "pass_turn", "pass_turn")
            for viewer in match.players:
                snap = SOCKETS.snapshot_for(match, viewer)
                side = "you" if target.sid == viewer else "enemy"
                cue, = [cue for row in snap["log_status"].values() for cue in row if cue["side"] == side]
                status, = cue["effects"]
                assert status["display"]["label"] == expected and status["source_class_id"] == owner
                assert all(sid not in str(status) for sid in match.players)
                assert snap[side + "_effects"] == ([] if expected == "Guarded" else [status])

    # Mindgames lasts for its own turn only, like Cheap Shot, and is seen from its cast line on.
    for match, actions, priest, druid in _both_player_orders(("priest", "mindgames"), ("druid", "regrowth")):
        effects.apply_form(druid, "tree_form")
        submit_turn(match, *actions)
        for viewer in match.players:
            snap = SOCKETS.snapshot_for(match, viewer)
            side = "you" if viewer == druid.sid else "enemy"
            cue = next(cue for cue in snap["log_status"][1] if cue["side"] == side)
            assert snap["log"][1][:cue["end"]].endswith("Assaults the enemy's mind.")
            status = max(cue["effects"], key=lambda fx: fx["display"]["priority"])
            assert status["display"]["label"] == "Mindgamed" and status["source_class_id"] == "priest"
            debuff, = cue["panel"]["debuffs_magical"]
            assert debuff["name"] == "Mindgames" and debuff["duration"] == 1 and debuff["description"]
            assert [fx["id"] for fx in snap[side + "_effects"]] == ["tree_form"]
            assert not snap[side + "_effect_panel"]["debuffs_magical"]
    return True


def scenario_flare_after_priority_stealth() -> bool:
    for champion, ability, message in (
        ("rogue", "vanish", "vanishes into the shadows."),
        ("druid", "prowl", "slips into a prowling stealth."),
    ):
        for hunter_first in (True, False):
            match = make_match("hunter", champion) if hunter_first else make_match(champion, "hunter")
            hunter, target = match.players if hunter_first else reversed(match.players)
            player = match.state[target]
            effects.remove_stealth(player)
            if champion == "druid":
                effects.apply_form(player, "cat_form")
            actions = {hunter: "flare", target: ability}
            submit_turn(match, *(actions[sid] for sid in match.players))
            assert not effects.is_stealthed(player)
            for viewer, side in ((hunter, "enemy"), (target, "you")):
                snap = SOCKETS.snapshot_for(match, viewer)
                assert not snap[side + "_stealthed"]
                steps = [(message, True), ("Flare reveals the target.", False)]
                if ability == "vanish":
                    steps.insert(0, ("Has Shot in the Dark!", False))
                assert list(snap.get("log_status", {})) == list(range(1, len(steps) + 1)), (ability, hunter_first, viewer)
                for index, (suffix, active) in enumerate(steps, 1):
                    cue, = snap["log_status"][index]
                    assert snap["log"][index][:cue["end"]].endswith(suffix)
                    assert cue["side"] == side and cue["stealthed"] is active
                    labels = [fx["display"]["label"] for fx in cue["effects"]]
                    assert all(fx["source_class_id"] == champion for fx in cue["effects"])
                    assert ("Stealthed" in labels) is active
                    assert ("Cat Form" in labels) == (champion == "druid")
                    buffs = {row["name"] for row in cue["panel"]["buffs_physical"]}
                    assert ("Shot in the Dark" in buffs) == (ability == "vanish")
    return True


def scenario_status_breaks_and_partial_lines() -> bool:
    for effect_id in ("feared", "ring_of_ice_freeze"):
        match = make_match("mage", "warrior")
        effects.apply_effect_by_id(match.state[match.players[1]], effect_id)
        submit_turn(match, "fireball", "basic_attack")
        snap = SOCKETS.snapshot_for(match, match.players[0])
        assert "cannot act" in snap["log"][2]
        assert list(snap["log_status"]) == [3]
        cue, = snap["log_status"][3]
        assert snap["log"][3][:cue["end"]].endswith("breaks on damage.")
        assert cue["side"] == "enemy" and not cue["effects"]

    for match, actions, mage, shaman in _both_player_orders(("mage", "fireball"), ("shaman", "pass_turn"), seed=3):
        shaman.res.hp = shaman.res.hp_max // 2 + 1
        setup = ("ring_of_ice", "pass_turn") if match.players[0] == mage.sid else ("pass_turn", "ring_of_ice")
        submit_turn(match, *setup)
        assert effects.has_effect(shaman, "ring_of_ice_freeze")
        submit_turn(match, *actions)
        for viewer, label, side in ((shaman, "Shaman(you)", "you"), (mage, "Shaman", "enemy")):
            snap = SOCKETS.snapshot_for(match, viewer.sid)
            break_line = f"Ring of Ice on {label} breaks on damage."
            assert snap["log"][-2:] == [break_line, f"{label} can use Astral Shift!"], snap["log"]
            cue, = snap["log_status"][len(snap["log"]) - 2]
            assert cue["side"] == side and not cue["effects"] and cue["end"] == len(break_line)

    match = make_match("priest", "paladin")
    submit_turn(match, "mass_dispel", "avenging_wrath")
    snap = SOCKETS.snapshot_for(match, match.players[0])
    applied, removed = (row[0] for row in snap["log_status"].values())
    assert applied["effects"][0]["id"] == "avenging_wrath" and not removed["effects"]
    assert list(snap["log_status"]) == [1, 2]
    assert snap["log"][1][applied["end"]:].startswith(" Shield of Vengeance")
    assert snap["log"][2][removed["end"]:].startswith(" Dispels")

    match = make_match("shaman", "warrior")
    submit_turn(match, "frost_shock", "pass_turn")
    for viewer in match.players:
        snap = SOCKETS.snapshot_for(match, viewer)
        cue, = snap["log_status"][1]
        assert cue["end"] == len(snap["log"][1]) > snap["log_damage"][1][0][1]
        assert cue["effects"][0]["id"] == "frost_shock_freeze"

    match = make_match("shaman", "warrior")
    actor, target = (match.state[sid] for sid in match.players)
    effects.apply_effect_by_id(actor, "lava_surge", overrides={"stacks": 2})
    effects.apply_effect_by_id(target, "ice_barrier")
    effects.add_absorb(target, 2, source_name="Ice Barrier", effect_id="ice_barrier")
    submit_turn(match, "lava_lash", "pass_turn")
    snap = SOCKETS.snapshot_for(match, actor.sid)
    spent, broken = snap["log_status"][1]
    assert snap["log"][1][:spent["end"]].endswith("Empowered by Lava Surge!")
    assert spent["side"] == "you" and spent["panel"]["buffs_magical"][0]["stacks"] == 1
    assert snap["log"][1][:broken["end"]].endswith("(2 absorbed by Ice Barrier)")
    assert broken["side"] == "enemy" and not broken["panel"]["buffs_magical"]
    return True


def _bar_cues(match, viewer, side, *, events=False):
    """(visible text up to the reveal, bar values, primary resource[, event]) for the latest turn."""
    snap = SOCKETS.snapshot_for(match, viewer)
    return [
        (re.sub(r"\[\[/?fx[^\]]*\]\]", "", snap["log"][index])[:cue["end"]], cue["res"], cue["resource"]["id"],
         *([cue.get("event")] if events else ()))
        for index, row in sorted(snap.get("log_resources", {}).items())
        for cue in row if cue["side"] == side
    ]


def _check_bars(match, player, key, expected):
    """Every viewer sees the same change on the same text, and never an early final value."""
    for viewer in match.players:
        side = "you" if viewer == player.sid else "enemy"
        last = None
        changes = []
        for text, res, _ in _bar_cues(match, viewer, side):
            if res[key] != last:
                changes.append((text, res[key]))
            last = res[key]
        assert len(changes) == len(expected), (key, changes, expected)
        for (text, value), (suffix, wanted) in zip(changes, expected):
            assert text.endswith(suffix) and value == wanted, (key, text, value, suffix, wanted)


def scenario_resource_reveal_multihit_and_shield() -> bool:
    for match, actions, mage, warrior in _both_player_orders(("mage", "arcane_barrage"), ("warrior", "pass_turn")):
        effects.apply_effect_by_id(warrior, "ice_barrier")
        effects.add_absorb(warrior, 12, source_name="Ice Barrier", effect_id="ice_barrier")
        mana, hp = mage.res.mp, warrior.res.hp
        submit_turn(match, *actions)
        rows = SOCKETS.snapshot_for(match, mage.sid)
        index = next(i for i, line in enumerate(rows["log"]) if "Arcane Barrage" in line)
        hits = [int(rows["log"][index][start:end].split()[0]) for start, end, *_ in rows["log_damage"][index]]
        assert len(hits) == 3 and hits[0] < 12 < sum(hits[:2])

        cost = ABILITIES["arcane_barrage"]["cost"]["mp"]
        _check_bars(match, mage, "mp", [("cast Arcane Barrage.", mana - cost)])
        cues = _bar_cues(match, mage.sid, "enemy")
        assert [(res["hp"], res["absorb"]) for _, res, _ in cues] == [
            (hp, 12 - hits[0]), (hp + 12 - sum(hits[:2]), 0), (hp + 12 - sum(hits), 0),
        ]
        # Each hit moves the bars at its own number, ahead of the absorb notes.
        assert [text.count("Arcane damage") for text, _, _ in cues] == [1, 2, 3]
        assert all(text.endswith("Arcane damage") for text, _, _ in cues)
        assert cues[-1][1]["hp"] == rows["enemy"]["hp"] == warrior.res.hp
        broken, = [cue for cue in rows["log_status"][index] if cue["side"] == "enemy"]
        assert rows["log"][index][:broken["end"]].endswith("absorbed by Ice Barrier)")

    # A grant, partial use and refresh each show their own amount.
    match = make_match("paladin", "warrior")
    paladin, warrior = (match.state[sid] for sid in match.players)
    submit_turn(match, "shield_of_vengeance", "overpower")
    left = effects.absorb_total(paladin)
    grant = _bar_cues(match, paladin.sid, "you")[1]
    assert grant[0].endswith(f"Shield of Vengeance grants {grant[1]['absorb']} absorb.") and left < grant[1]["absorb"]
    _check_bars(match, paladin, "absorb", [
        ("cast Shield of Vengeance.", 0), ("absorb.", grant[1]["absorb"]), ("Physical damage", left),
    ])
    # Expiry with absorb remaining is the explosion event.
    effects.get_effect(paladin, "shield_of_vengeance")["duration"] = 1
    hp = warrior.res.hp
    submit_turn(match, "pass_turn", "pass_turn")
    _check_bars(match, paladin, "absorb", [("Shield of Vengeance explodes!", 0)])
    assert warrior.res.hp < hp
    _check_bars(match, warrior, "hp", [("Holy damage", warrior.res.hp)])

    # Unlogged expiry has no cue and belongs to the turn boundary.
    match = make_match("mage", "warrior")
    mage = match.state[match.players[0]]
    effects.apply_effect_by_id(mage, "ice_barrier", overrides={"duration": 1})
    effects.add_absorb(mage, 9, source_name="Ice Barrier", effect_id="ice_barrier")
    submit_turn(match, "pass_turn", "pass_turn")
    snap = SOCKETS.snapshot_for(match, mage.sid)
    assert "log_resources" not in snap and snap["you"]["absorb"] == 0
    return True


def scenario_resource_reveal_healing() -> bool:
    match = make_match("priest", "warrior")
    priest = match.state[match.players[0]]
    priest.res.hp = 40
    submit_turn(match, "penance_self", "basic_attack")
    hp = [res["hp"] for text, res, _ in _bar_cues(match, priest.sid, "you") if text.endswith(" HP")]
    assert len(hp) == 3 and 40 < hp[0] < hp[1] < hp[2] > priest.res.hp
    _check_bars(match, priest, "hp", [
        ("cast Penance (Self).", 40), *((" HP", value) for value in hp), ("Physical damage", priest.res.hp),
    ])

    # Damage precedes the drain even when the Warlock has room for the whole heal.
    match = make_match("warlock", "mage")
    warlock, mage = (match.state[sid] for sid in match.players)
    warlock.res.hp = 40
    submit_turn(match, "drain_life", "fireball")
    values = [res["hp"] for _, res, _ in _bar_cues(match, warlock.sid, "you")]
    assert values[0] < 40 and values[-1] == warlock.res.hp > values[0]
    _check_bars(match, warlock, "hp", [
        ("Fire damage", values[0]), (f"drains {values[-1] - values[0]} HP", values[-1]),
    ])

    # A DoT tick, its lifesteal and an HoT are separate end-of-turn events.
    match = make_match("priest", "druid")
    priest, druid = (match.state[sid] for sid in match.players)
    priest.res.hp = druid.res.hp = 60
    effects.apply_form(druid, "tree_form")
    submit_turn(match, "vampiric_touch", "regrowth")
    tick = _bar_cues(match, priest.sid, "enemy")[-2][1]["hp"]
    assert tick < 60 and tick < druid.res.hp
    _check_bars(match, druid, "hp", [
        ("cast Regrowth.", 60), ("Shadow damage", tick), (f"recovers {druid.res.hp - tick} HP", druid.res.hp),
    ])
    _check_bars(match, priest, "hp", [("cast Vampiric Touch.", 60), (" HP", priest.res.hp)])

    # Capped healing moves nothing, whatever amount was requested.
    match = make_match("priest", "warrior")
    submit_turn(match, "flash_heal", "pass_turn")
    priest = match.state[match.players[0]]
    _check_bars(match, priest, "hp", [("cast Flash Heal.", priest.res.hp_max)])
    return True


def scenario_resource_reveal_post_damage_healing() -> bool:
    # At full HP, displaying the heal first can hide both the heal and the hit.
    for role, ability, gear in (
        ("warlock", "drain_life", None),
        ("warrior", "fury_of_azzinoth", {"weapon": "twin_blades_azzinoth"}),
    ):
        for match, actions, actor, mage in _both_player_orders(
            (role, ability), ("mage", "fireball"), first_items=gear,
        ):
            submit_turn(match, *actions)
            fire, attack, *extras, heal = _turn_lines(match, 1)
            assert "cast Fireball." in fire and f"cast {ABILITIES[ability]['name']}." in attack
            if gear:
                assert extras and all("strikes again with" in line for line in extras)
                assert "from Fury of Azzinoth." in heal
            else:
                assert not extras and "drains 7 HP." in heal
            damage = match.combat_totals[mage.sid]["damage"]
            assert damage > 0 and actor.res.hp == actor.res.hp_max
            for viewer in match.players:
                side = "you" if viewer == actor.sid else "enemy"
                events = _bar_cues(match, viewer, side, events=True)
                assert [(event["source"], res["hp"]) for _, res, _, event in events if event] == [
                    ("fireball", actor.res.hp_max - damage), (ability, actor.res.hp),
                ]

    # Both the Fireball and its weapon proc must be visible before lifesteal.
    for match, actions, mage, warlock in _both_player_orders(
        ("mage", "fireball"), ("warlock", "drain_life"), seed=5, first_items={"weapon": "thunderfury"},
    ):
        submit_turn(match, *actions)
        fire, proc, drain, heal = _turn_lines(match, 1)
        assert "cast Fireball." in fire and "blasts the target" in proc and "cast Drain Life." in drain
        after_fire, after_proc, gained = (93, 88, 7) if match.players[0] == mage.sid else (89, 83, 6)
        assert warlock.res.hp == after_proc + gained and heal.endswith(f"drains {gained} HP.")
        _check_bars(match, warlock, "hp", [
            ("Fire damage", after_fire), ("Nature damage", after_proc), (f"drains {gained} HP", warlock.res.hp),
        ])

    # Both simultaneous hits must be shown before either capped drain.
    match = make_match("warlock", "warlock")
    submit_turn(match, "drain_life", "drain_life")
    for player in match.state.values():
        assert player.res.hp == 100
        for viewer in match.players:
            side = "you" if viewer == player.sid else "enemy"
            cues = _bar_cues(match, viewer, side, events=True)
            assert [(event["kind"], res["hp"]) for _, res, _, event in cues if event] == [
                ("damage", 92), ("healing", 100),
            ]

    # A normal pass precedes the drain. A deferred dispel has one real row after it.
    for ability in ("pass_turn", "mass_dispel"):
        for match, actions, priest, warlock in _both_player_orders(("priest", ability), ("warlock", "drain_life")):
            warlock.res.hp -= 20
            submit_turn(match, *actions)
            first, second, heal = _turn_lines(match, 1)
            expected = ("Pass Turn", "Drain Life") if ability == "pass_turn" else ("Drain Life", "Mass Dispel")
            assert f"cast {expected[0]}." in first and f"cast {expected[1]}." in second
            assert "drains 8 HP." in heal

    # The drain always comes before the backlash, whoever is player 1.
    for match, actions, priest, warlock in _both_player_orders(("priest", "death"), ("warlock", "drain_life")):
        submit_turn(match, *actions)
        death, drain, *reactions = _turn_lines(match, 1)
        assert "cast Shadow Word: Death." in death and "cast Drain Life." in drain
        assert len(reactions) == 2
        for sid, reaction, text in zip((warlock.sid, priest.sid), reactions, ("drains", "backlash")):
            assert reaction.startswith(participant_ref(sid)) and text in reaction
    return True


def scenario_resource_reveal_backlash_after_shield_break() -> bool:
    # A Fireball or its proc exhausts the previous turn's shield before backlash.
    for seed, gear in ((5, None), (29, {"weapon": "thunderfury"})):
        for match, actions, mage, priest in _both_player_orders(
            ("mage", "fireball"), ("priest", "death"), seed=seed, first_items=gear,
        ):
            priest_first = match.players[0] == priest.sid
            submit_turn(match, *(("shield", "fireball") if priest_first else ("fireball", "shield")))
            assert effects.absorb_total(priest) == (13 if gear else 5)
            submit_turn(match, *actions)
            *earlier, cast, backlash = _turn_lines(match, 2)
            assert any("cast Fireball." in line for line in earlier)
            assert "cast Shadow Word: Death." in cast and "backlash of Shadow Word: Death" in backlash
            if gear:
                expected = [(95, 6), (95, 0), (87, 0)] if priest_first else [(95, 3), (90, 0), (82, 0)]
            else:
                expected = [(93, 0), (84, 0)] if priest_first else [(91, 0), (86, 0)]
            assert (priest.res.hp, effects.absorb_total(priest)) == expected[-1]
            for viewer in match.players:
                side = "you" if viewer == priest.sid else "enemy"
                cues = _bar_cues(match, viewer, side)
                assert [(res["hp"], res["absorb"]) for text, res, _ in cues if text.endswith(" damage")] == expected

    # Both Priests' hits must still precede either backlash.
    match = make_match("priest", "priest")
    submit_turn(match, "death", "death")
    lines = _turn_lines(match, 1)
    assert len(lines) == 4
    for index, sid in enumerate(match.players):
        assert lines[index].startswith(participant_ref(sid)) and "cast Shadow Word: Death." in lines[index]
        assert lines[index + 2].startswith(participant_ref(sid)) and "backlash" in lines[index + 2]
    return True


def scenario_resource_reveal_self_reflect_and_pet_damage() -> bool:
    match = make_match("priest", "mage")
    priest, mage = (match.state[sid] for sid in match.players)
    submit_turn(match, "death", "pass_turn")
    _check_bars(match, mage, "hp", [("Shadow damage", mage.res.hp)])
    _check_bars(match, priest, "hp", [("cast Shadow Word: Death.", priest.res.hp_max), ("suffers 7 Shadow damage", priest.res.hp)])

    # Mindgames restores HP at the healing text and leaves the damage text inert.
    match = make_match("priest", "mage")
    priest = match.state[match.players[0]]
    priest.res.hp = 60
    submit_turn(match, "mindgames", "fireball")
    _check_bars(match, priest, "hp", [("cast Mindgames.", 60), (f"restores {priest.res.hp - 60} HP", priest.res.hp)])
    # The reverse twist damages the healer through their own cast.
    match = make_match("priest", "priest")
    healer = match.state[match.players[1]]
    healer.res.hp = 60
    submit_turn(match, "mindgames", "flash_heal")
    assert healer.res.hp < 60
    _check_bars(match, healer, "hp", [("cast Flash Heal.", 60), ("Shadow damage", healer.res.hp)])

    # Sacrifice and the shield it buys are two changes on one line.
    match = make_match("warlock", "warrior")
    warlock = match.state[match.players[0]]
    hp = warlock.res.hp
    submit_turn(match, "dark_pact", "pass_turn")
    paid = hp - warlock.res.hp
    _check_bars(match, warlock, "hp", [("cast Dark Pact.", hp), (f"sacrifices {paid} HP", hp - paid)])
    _check_bars(match, warlock, "absorb", [("cast Dark Pact.", 0), (f"gains {paid * 2} absorb", paid * 2)])

    # Three imps hit in turn. Damage to pets never touches the champion bars.
    match = make_match("warlock", "warrior")
    warlock, warrior = (match.state[sid] for sid in match.players)
    for number in range(3):
        _add_pet(warlock, f"imp_{number}")
    hp = warrior.res.hp
    submit_turn(match, "pass_turn", "pass_turn")
    values = [res["hp"] for _, res, _ in _bar_cues(match, warlock.sid, "enemy")]
    assert len(values) > 1 and hp > values[0] > values[-1] == warrior.res.hp
    _check_bars(match, warrior, "hp", [("Fire damage", value) for value in values])
    assert not _bar_cues(match, warlock.sid, "you")

    # Periodic item costs use the same path.
    match = make_match("warrior", "mage", {"armor": "scourgelord_chestplate"})
    warrior = match.state[match.players[0]]
    while not _bar_cues(match, warrior.sid, "you"):
        assert match.turn < 10
        hp = warrior.res.hp
        submit_turn(match, "pass_turn", "pass_turn")
    _check_bars(match, warrior, "hp", [(f"devours {hp - warrior.res.hp} HP", warrior.res.hp)])
    return True


def scenario_resource_reveal_shield_of_vengeance_explosion() -> bool:
    # Fully absorbed, exactly depleted, partly absorbed and unshielded hits all
    # report the hit and move the bars with it. Only real immunity says so.
    for shield in (18, 9, 5, 0):
        for match, actions, paladin, mage in _both_player_orders(("paladin", "pass_turn"), ("mage", "pass_turn")):
            mage.stats["def"] = mage.stats["magic_resist"] = 0
            mage.res.hp = 90
            if shield:
                effects.apply_effect_by_id(mage, "ice_barrier")
                effects.add_absorb(mage, shield, source_name="Ice Barrier", effect_id="ice_barrier")
            effects.apply_effect_by_id(paladin, "shield_of_vengeance", overrides={"duration": 1, "absorbed": 9})
            submit_turn(match, *actions)
            absorbed = min(shield, 9)
            line = next(line for line in match.log if line.startswith("Shield of Vengeance hits "))
            assert "9 Holy damage" in line
            assert line.endswith(f" ({absorbed} absorbed by Ice Barrier)") == bool(absorbed)
            assert not any("is immune to" in entry for entry in match.log)
            assert mage.res.hp == 81 + absorbed and effects.absorb_total(mage) == shield - absorbed
            assert match.combat_totals[paladin.sid]["damage"] == 9 - absorbed
            for viewer in match.players:
                cues = _bar_cues(match, viewer, "you" if viewer == mage.sid else "enemy")
                assert len(cues) == 1 and cues[0][0].endswith("9 Holy damage")
                assert (cues[0][1]["hp"], cues[0][1]["absorb"]) == (81 + absorbed, shield - absorbed)

    for match, actions, paladin, mage in _both_player_orders(("paladin", "pass_turn"), ("mage", "iceblock")):
        effects.add_absorb(mage, 18, source_name="Ice Barrier", effect_id="ice_barrier")
        effects.apply_effect_by_id(paladin, "shield_of_vengeance", overrides={"duration": 1, "absorbed": 9})
        submit_turn(match, *actions)
        exploded = match.log.index("Shield of Vengeance explodes!")
        assert "immune" in match.log[exploded + 1] and effects.absorb_total(mage) == 18
        assert not any(line.startswith("Shield of Vengeance hits ") for line in match.log)
    return True


def scenario_resource_reveal_costs_gains_and_forms() -> bool:
    match = make_match("shaman", "warrior")
    shaman = match.state[match.players[0]]
    shaman.res.mp = 30
    submit_turn(match, "mana_tide_totem", "pass_turn")
    submit_turn(match, "earth_shock", "pass_turn")
    values = [res["mp"] for _, res, _ in _bar_cues(match, shaman.sid, "you")]
    assert values[1] - values[0] == 10
    _check_bars(match, shaman, "mp", [("cast Earth Shock.", values[0]), ("gains 10 mana", values[1])])
    # Passive regeneration has no log text, so only the snapshot includes it.
    assert SOCKETS.snapshot_for(match, shaman.sid)["you"]["mp"] == shaman.res.mp > values[1]

    match = make_match("druid", "mage")
    druid = match.state[match.players[0]]
    druid.res.mp = 5
    effects.apply_form(druid, "tree_form")
    ability = ABILITIES["innervate"]
    submit_turn(match, "innervate", "pass_turn")
    assert not ability.get("cost", {}).get("mp")
    _check_bars(match, druid, "mp", [("mana to full.", druid.res.mp_max)])

    # Changing form changes which resource the bar shows, at the form's own text.
    match = make_match("druid", "mage")
    druid = match.state[match.players[0]]
    submit_turn(match, "bear", "fireball")
    form, hit = _bar_cues(match, druid.sid, "you")
    assert form[0].endswith("shifts into Bear Form.") and form[2] == hit[2] == "rage"
    # Rage from being hit comes with the hit, like the HP it cost.
    assert hit[0].endswith("Fire damage") and form[1]["rage"] == 0 < hit[1]["rage"] == druid.res.rage

    # The variable cost of this heal is spent at the cast, not at the first tick.
    druid.res.rage, druid.res.hp = 40, 50
    submit_turn(match, "frenzied_regeneration", "pass_turn")
    _check_bars(match, druid, "rage", [("cast Frenzied Regeneration.", 0)])
    _check_bars(match, druid, "hp", [("cast Frenzied Regeneration.", 50), ("recovers 10 HP", 60)])

    # Denied casts spend nothing.
    match = make_match("mage", "warrior")
    match.state[match.players[0]].res.mp = 1
    submit_turn(match, "pyroblast", "pass_turn")
    assert "log_resources" not in SOCKETS.snapshot_for(match, match.players[0])
    return True


def scenario_every_ability_shows_its_resource_changes() -> bool:
    """Cast every ability once, new ones included. A change that no log text shows moves its bar too late."""
    resources = ("mp", "energy", "rage", "runic_power")
    declared, shown = set(), set()

    def cast(ability_id, ability, gains, *, dodged):
        weapon = ability.get("requires_weapon")
        for match, actions, actor, target in _both_player_orders(
            (ability.get("classes", ["warrior"])[0], ability_id), ("druid", "pass_turn"),
            first_items={"weapon": weapon} if weapon else None,
        ):
            # Half-full bars can move both ways. A bear also gains rage from every hit.
            target.res.hp_max = 1000
            for player in (actor, target):
                for key in ("hp", *resources):
                    setattr(player.res, key, getattr(player.res, f"{key}_max") // 2)
            actor.res.hp -= 1
            for key, cost in ability.get("cost", {}).items():
                setattr(actor.res, key, max(cost, getattr(actor.res, key)))
            effects.apply_form(target, "bear_form")
            _add_pet(target, "imp")
            if dodged:
                effects.apply_effect_by_id(target, "blink")
            if "requires_target_hp_below" in ability:
                target.res.hp = 100
            if "requires_form" in ability:
                effects.apply_form(actor, ability["requires_form"])
            if "requires_effect" in ability:
                effects.apply_effect_by_id(actor, ability["requires_effect"])
            if ability.get("requires_circle"):
                effects.apply_effect_by_id(actor, "demonic_circle")
            if ability.get("requires_active_pet"):
                _add_pet(actor, "pet", "emerald_serpent")
            if "transform_pet" in ability:
                _add_pet(actor, "pet", ability["transform_pet"]["from"])
            if "sacrifice_pet" in ability:
                _add_pet(actor, "pet", ability["sacrifice_pet"]["templates"][0])
            started = {player.sid: {key: getattr(player.res, key) for key in resources} for player in (actor, target)}
            submit_turn(match, *actions)
            if "transform_pet" in ability:
                assert ability["transform_pet"]["log"] in "\n".join(match.log), ability_id
            for player, side in ((actor, "you"), (target, "enemy")):
                last = started[player.sid]
                for text, res, _ in _bar_cues(match, actor.sid, side):
                    if player is actor and gains and any(res[key] > last[key] for key in resources):
                        assert re.search(r" damage\.?$| \d+ (?:mana|energy|rage|runic power)\.$", text), (ability_id, text)
                        shown.add(ability_id)
                    last = {key: res[key] for key in resources}
                assert last == {key: getattr(player.res, key) for key in resources}, (
                    ability_id, side, last, "a resource changed without a cue")

    # The refill at the end of a turn is the one silent change, so leave it out here.
    with (
        patch.dict(effects.DEFAULTS, {"mp_regen_per_turn": 0, "energy_regen_per_turn": 0}),
        patch.object(effects, "mana_regen_from_spirit", lambda _: 0),
        patch.object(resolver, "hit_chance", lambda *_: 100),
    ):
        for ability_id, ability in ABILITIES.items():
            chances = [{**gain, "chance": 1.0} for gain in ability.get("on_hit_resource_gains", ())]
            gains = bool(chances or ability.get("resource_gain") or ability.get("resource_gain_on_dealt"))
            if gains:
                declared.add(ability_id)
            with patch.dict(ability, {"on_hit_resource_gains": chances}):
                cast(ability_id, ability, gains, dodged=False)
                if ability.get("target_mode") == "aoe_enemy":
                    cast(ability_id, ability, gains, dodged=True)
    assert shown == declared >= {"victory_rush", "crusader_strike", "rip", "overpower", "cleave", "maul", "aimed_shot"}, (
        declared - shown)
    return True


def scenario_resource_gains_move_with_their_hit() -> bool:
    strike_again = {"type": "item_passive", "source_item": "Test Blade",
                    "passive": {"type": "strike_again", "trigger": "on_hit", "chance": 1.0, "multiplier": 0.5}}
    with patch.object(resolver, "hit_chance", lambda *_: 100):
        # A flat gain comes with the hit, ahead of the heal of the same cast.
        for match, actions, warrior, _ in _both_player_orders(("warrior", "victory_rush"), ("mage", "pass_turn")):
            warrior.res.hp = 40
            submit_turn(match, *actions)
            _check_bars(match, warrior, "rage", [("Physical damage.", 5)])
            _check_bars(match, warrior, "hp", [("Physical damage.", 40), (" HP", warrior.res.hp)])

        # Rage from damage comes with each number that earned it: the hit, an item's
        # extra strike, and every pet in the area, even when the champion dodged.
        for ability_id, dodged, count in (("overpower", False, 2), ("cleave", False, 4), ("cleave", True, 2)):
            for match, actions, warrior, mage in _both_player_orders(("warrior", ability_id), ("mage", "pass_turn")):
                warrior.effects.append(strike_again)
                if dodged:
                    effects.apply_effect_by_id(mage, "blink")
                for number in range(2):
                    _add_pet(mage, f"imp_{number}")
                submit_turn(match, *actions)
                snap = SOCKETS.snapshot_for(match, warrior.sid)
                hits = [int(snap["log"][index][start:end].split()[0]) for index, row in sorted(snap["log_damage"].items())
                        for start, end, school, *_ in row if school == "physical"]
                assert len(hits) == count, (ability_id, dodged, hits)
                # The last two Cleave hits show full rolls, even on 5 HP Imps.
                earned = hits if ability_id == "overpower" else hits[:-2] + [5, 5]
                _check_bars(match, warrior, "rage", [
                    ("Physical damage", sum(earned[:shown])) for shown in range(1, count + 1)
                ])
                assert warrior.res.rage == sum(earned)

        # Overpower and its extra strike deal 7 and 3. Split the rounded 12
        # before applying the cap, including when only 9 Rage fits.
        for start, expected in ((0, [8, 12]), (111, [119, 120])):
            for match, actions, warrior, _ in _both_player_orders(
                ("warrior", "overpower"), ("mage", "pass_turn"), first_items={"trinket": "rage_crystal"}
            ):
                warrior.effects.append(strike_again)
                warrior.res.rage = start
                submit_turn(match, *actions)
                _check_bars(match, warrior, "rage", [("Physical damage", value) for value in expected])
                assert warrior.res.rage == expected[-1]

        # A bear gains rage from each hit it takes, together with the HP it loses.
        # The hit that fills the bar takes all that is left.
        for rage in (0, 99):
            for match, actions, _, druid in _both_player_orders(("mage", "arcane_barrage"), ("druid", "pass_turn")):
                effects.apply_form(druid, "bear_form")
                druid.res.rage, hp = rage, druid.res.hp
                submit_turn(match, *actions)
                cues = [res for _, res, _ in _bar_cues(match, druid.sid, "you")]
                assert len(cues) == 3 and cues[0]["hp"] < hp and cues[-1]["rage"] == druid.res.rage
                assert all(res["rage"] == min(100, rage + hp - res["hp"]) for res in cues)

    # One grant is rounded once, so the parts always add up to it.
    for gained, adjusted, parts in ((39, 39, [13, 13, 13]), (31, 31, [10, 10, 11]), (5, 30, [5, 0, 0]), (0, 30, [0, 0, 0])):
        cues = [(10, {}) for _ in parts]
        effects.fill_gain_cues(cues, "rage", gained, adjusted)
        assert [changes["rage"] for _, changes in cues] == parts, (gained, adjusted, cues)
    return True


def scenario_multiplier_adjusted_rage_cues() -> bool:
    crystal = {"trinket": "rage_crystal"}
    challenger = {"armor": "challengers_chestplate", "weapon": "steel_long_sword"}
    with patch.object(resolver, "hit_chance", lambda *_: 100):
        # Cleave hits the Warlock and each Imp equally. Wrath is pinned at
        # action start, even when the first hit takes Rage above half.
        for items, pets, damage, start, expected in (
            (crystal, 1, 9, 110, [120]),
            (crystal, 1, 9, 0, [11, 22]),
            (challenger, 3, 10, 50, [63, 76, 89, 100]),
            (challenger, 3, 10, 0, [13, 26, 39, 52]),
            (challenger | crystal, 3, 10, 60, [76, 92, 108, 120]),
            (challenger | crystal, 3, 10, 0, [16, 32, 48, 65]),
        ):
            for match, actions, warrior, warlock in _both_player_orders(
                ("warrior", "cleave"), ("warlock", "pass_turn"), first_items=items
            ):
                warrior.res.rage = start
                for number in range(pets):
                    _add_pet(warlock, f"imp_{number}")
                    pet = warlock.pets[f"imp_{number}"]
                    pet.hp = pet.hp_max = damage  # Equal HP loss for the rounding check.
                submit_turn(match, *actions)
                _check_bars(match, warrior, "rage", [
                    (f"Deals {damage} Physical damage" if i == 0 else f"for {damage} Physical damage", value)
                    for i, value in enumerate(expected)
                ])
                assert warrior.res.rage == expected[-1]

        # Incoming hits share a single Bear Form grant. HP keeps moving
        # on the third hit even when the second hit filled the Rage bar.
        for start, expected in ((0, [7, 14, 21]), (110, [117, 120, 120])):
            for match, actions, druid, _ in _both_player_orders(
                ("druid", "pass_turn"), ("mage", "arcane_barrage"), first_items=crystal
            ):
                effects.apply_form(druid, "bear_form")
                druid.res.rage = start
                submit_turn(match, *actions)
                for viewer in match.players:
                    side = "you" if viewer == druid.sid else "enemy"
                    assert [res["rage"] for _, res, _ in _bar_cues(match, viewer, side)] == expected
                assert druid.res.rage == expected[-1]
    return True


def scenario_resource_projection_order_and_bounds() -> bool:
    # The engine heals before damage. The log can show the hit first, so the
    # running value passes below zero and returns to the authoritative HP.
    match = make_match("mage", "priest")
    mage, priest = (match.state[sid] for sid in match.players)
    priest.res.hp = 5
    submit_turn(match, "fireball", "flash_heal")
    values = [res["hp"] for _, res, _ in _bar_cues(match, mage.sid, "enemy")]
    assert values[0] < 0 < values[-1] == priest.res.hp

    match = make_match("warrior", "mage")
    warrior = match.state[match.players[0]]
    warrior.res.hp = warrior.res.hp_max - 2
    with effects.status_playback(match):
        # Engine order: lose 6, then gain 8. Presentation order is reversed.
        warrior.res.hp -= 6
        hurt = effects.resource_cue(warrior, hp=-6)
        healed = effects.resource_cue(warrior, hp=effects.apply_player_healing(warrior, 8))
        match.log.append("Restores 8 HP" + healed)
        match.log.append("Deals 6" + hurt + hurt)  # A repeated reference applies once.
        assert not effects.resource_cue(warrior, hp=0) and not effects.resource_cue(object(), hp=5)
    _check_bars(match, warrior, "hp", [("8 HP", warrior.res.hp_max)])
    assert warrior.res.hp == warrior.res.hp_max and list(match.log) == ["Restores 8 HP", "Deals 6"]
    assert not effects.resource_cue(warrior, hp=-5), "cue outside a live turn"
    return True


def scenario_resource_cues_reconcile_with_snapshots() -> bool:
    """Logged changes explain every HP loss, heal and cost. Only silent ones remain for the boundary."""
    builds = ({}, {"weapon": "thunderfury", "armor": "scourgelord_chestplate"},
              {"weapon": "dragonwrath", "trinket": "rage_crystal"}, {"weapon": "twin_blades_azzinoth"})
    names = list(CLASSES)
    turns = 0
    for index, left in enumerate(names):
        right = names[(index * 2 + 1) % len(names)]
        rng = random.Random(f"bars:{left}:{right}")
        match = make_match(left, right, rng.choice(builds), rng.choice(builds), seed=rng.getrandbits(64))
        while match.phase == "combat" and match.turn < 30:
            for sid, class_id in zip(match.players, (left, right)):
                choices = [key for key, ability in ABILITIES.items() if class_id in ability.get("classes", ())]
                rng.shuffle(choices)
                for ability_id in [*choices, "pass_turn"]:
                    try:
                        resolver.submit_action(match, sid, {"ability_id": ability_id})
                        break
                    except resolver.IneligibleAction:
                        continue
            viewer = match.players[turns % 2]
            before, sequence = SOCKETS.snapshot_for(match, viewer), match.log.sequence
            resolver.resolve_turn(match)
            turns += 1
            after = SOCKETS.snapshot_for(match, viewer)
            assert all(seq > sequence for seq in match.log.status_cues)
            for side in ("you", "enemy"):
                cues = _bar_cues(match, viewer, side)
                last = cues[-1][1] if cues else before[side]
                final = after[side]
                assert last["hp"] == final["hp"], (left, right, match.turn, side, last, final)
                assert last["absorb"] >= final["absorb"], "shield gain without a cue"
                assert all(last[key] <= final[key] for key in ("mp", "energy")), "cost without a cue"
                # Unlike mana and energy, rage has no silent refill at the end of a turn.
                assert last["rage"] == final["rage"], (left, right, match.turn, side, last, final)
                # Only HP paid as a cost moves without saying what hit or healed.
                hp = before[side]["hp"]
                for text, res, _, event in _bar_cues(match, viewer, side, events=True):
                    kind = "healing" if res["hp"] > hp else "damage" if res["hp"] < hp else None
                    paid = kind == "damage" and re.search(r"(?:sacrifices|devours) \d+ HP$", text)
                    assert not kind or paid or (event and event["kind"] == kind), (kind, event, text)
                    hp = res["hp"]
                assert all(res["hp"] <= res["hp_max"] and res["absorb"] >= 0 and
                           0 <= res[key] <= res[key + "_max"]
                           for _, res, _ in cues for key in ("mp", "energy", "rage", "runic_power"))
            history = SOCKETS._combat_log_payload(match, viewer, after=0)
            assert "log_resources" not in history and "log_status" not in history
            assert all(sid not in str(after.get("log_resources", {})) for sid in match.players)
    assert turns > 60
    return True


def scenario_combat_log_literal_text_and_bad_references() -> bool:
    match = make_match("warrior", "mage", players=("Victo{actor}", "Warri__DMG_0__"))
    a, b = map(participant_ref, match.players)
    literal = "Victory Rush hits Warrior. Mage's turn."
    match.log.extend([
        literal, f"{a}'s Imp attacks {b}. {a} uses Victory Rush.",
        f"{participant_ref('absent')} wins.", "\ue000{friendly_damage}\ue001 attacks.",
        f"Broken {a[:-1]}", f"Broken {b[1:]}",
    ])
    for sid, actor, target in zip(match.players, ("Warrior(you)", "Warrior"), ("Mage", "Mage(you)")):
        assert SOCKETS.snapshot_for(match, sid)["log"] == [
            literal, f"{actor}'s Imp attacks {target}. {actor} uses Victory Rush.",
            "Unknown wins.", "Unknown attacks.", "Unknown participant.", "Unknown participant.",
        ]
    return True


def scenario_mirror_healing_and_sacrifice_labels() -> bool:
    match = make_match("warlock", "warlock")
    for player in match.state.values():
        player.res.hp -= 20
        player.stats["acc"] = 999
    submit_turn(match, "drain_life", "drain_life")
    submit_turn(match, "dark_pact", "agony")
    submit_turn(match, "basic_attack", "healthstone")
    assert [match.combat_totals[sid]["healing"] for sid in match.players] == [8, 28]
    for sid, a, b in zip(match.players, ("Warlock(you)", "Warlock"), ("Warlock", "Warlock(you)")):
        lines = SOCKETS.snapshot_for(match, sid)["log"]
        assert lines[3:5] == [f"{a} drains 8 HP.", f"{b} drains 8 HP."]
        assert lines[6] == (f"{a} uses their bare hands to cast Dark Pact. "
                            f"{a} sacrifices 16 HP and gains 32 absorb from Dark Pact.")
        assert lines[-2] == f"{b} uses their bare hands to cast Healthstone. Healthstone restores 20 HP."
        assert lines[-1] == f"{a} suffers 1 Shadow damage from Agony. (1 absorbed by Dark Pact)"
    return True


def scenario_mirror_pet_owner_labels() -> bool:
    hunters = make_match("hunter", "hunter")
    for player in hunters.state.values():
        player.stats["acc"] = 999
        _add_pet(player, "local", "frostsaber")
        player.active_pet_id = "local"
    submit_turn(hunters, "multi_shot", "multi_shot")
    for sid, a, b in zip(hunters.players, ("Hunter(you)", "Hunter"), ("Hunter", "Hunter(you)")):
        lines = SOCKETS.snapshot_for(hunters, sid)["log"]
        assert "cast Multi-Shot." in lines[1] and "cast Multi-Shot." in lines[3]
        assert [lines[2], *lines[4:]] == [
            f"Multi-Shot hits {b}'s Frostsaber for 17 Physical damage.",
            f"Multi-Shot hits {a}'s Frostsaber for 17 Physical damage.",
            f"{a}'s Frostsaber melees the target for 8 Physical damage.",
            f"{b}'s Frostsaber bites the target for 12 Physical damage.",
        ]

    match = make_match("warlock", "warlock", p1_items={"trinket": "vial_of_shadows"})
    match.turn = 4
    for player in match.state.values():
        _add_pet(player, "same")
        pet = player.pets["same"]
        pet.hp = pet.hp_max = 100
        effects.apply_effect_by_id(pet, "feared", overrides={"duration": 2})
    submit_turn(match, "pass_turn", "pass_turn")
    submit_turn(match, "pass_turn", "pass_turn")
    for sid, a, b in zip(match.players, ("Warlock(you)", "Warlock"), ("Warlock", "Warlock(you)")):
        lines = SOCKETS.snapshot_for(match, sid)["log"]
        assert lines[3:5] == [f"{owner}'s Imp is feared and cannot act." for owner in (a, b)]
        assert lines[5] == f"{a}'s Vial of Shadows erupts in a burst of darkness!"
        assert [line for line in lines if "(same)" in line] == [
            f"Vial of Shadows hits {owner}'s Imp (same) for 6 Shadow damage." for owner in (a, b)
        ]
        assert lines[10:12] == [f"Fear on {owner}'s Imp breaks on damage." for owner in (a, b)]
        assert lines[-2:] == [f"{a}'s Imp casts Firebolt for 4 Fire damage.", f"{b}'s Imp casts Firebolt for 5 Fire damage."]
    return True


def scenario_combat_log_legendary_proc_and_periodic_labels() -> bool:
    match = make_match("warrior", "warrior", seed=10, players=("Thund-A", "Blade-B"), p1_items={
        "weapon": "thunderfury", "armor": "scourgelord_chestplate", "trinket": "vial_of_shadows",
    })
    first, second = match.players
    match.turn = 4
    match.state[first].stats["acc"] = 999
    submit_turn(match, "basic_attack", "pass_turn")
    assert match.combat_totals[first]["damage"] == 33 and match.combat_totals[second]["damage"] == 0
    weapon = f"[[fx:fx_thunderfury]]{SOCKETS.THUNDERFURY_NAME}[[/fx]]"
    for sid, a, b in ((first, "Warrior(you)", "Warrior"), (second, "Warrior", "Warrior(you)")):
        lines = SOCKETS.snapshot_for(match, sid)["log"]
        assert lines[1] == f"{a} uses {weapon} to cast Basic Attack. Roll d4 = 4. Deals 6 Physical damage."
        assert lines[3] == f"{b} uses their bare hands to cast Pass Turn. Passes the turn."
        assert lines[2] == f"{a} blasts the target with lightning from {weapon}. Roll d3 = 2. Deals 10 Nature damage."
        assert lines[4] == f"{a}'s Scourgelord Chestplate devours 11 HP and empowers their next attack!"
        assert lines[-2:] == [f"Vial of Shadows hits {a} for 8 Shadow damage.",
                              f"Vial of Shadows hits {b} for 9 Shadow damage."]
    return True


def scenario_snapshot_recovery_authority_and_limits():
    state = SOCKETS.state
    event = state.SNAPSHOT_SYNC_EVENT
    clock = FakeClock(100)
    with _isolated_admission(availability.DEFAULT_ADMISSION_POLICY, clock), _registered_handlers(
        assert_unlocked=True
    ) as (io, direct, *_):
        match = _register_match(make_match("warrior", "mage"), clock())
        sid, enemy = match.players
        submit_turn(match, "pass_turn", "pass_turn")
        valid = {"match_id": match.room_id, "turn": 0}
        before = repr(match)
        for data in (None, {}, {**valid, "sid": enemy}, {**valid, "match_id": "other"},
                     *({**valid, "turn": value} for value in (-1, False, "0", 0.0, 1, 2))):
            clock.advance(10)
            _call(io, sid, event, data)
        _call(io, "outside", event, valid)
        assert not io.emitted and not direct and repr(match) == before
        clock.advance(10)
        for _ in range(3):
            _call(io, sid, event, valid)
        assert len(io.emitted) == 2 and direct[-1][2] == SOCKETS.THROTTLE_WARNING
        assert state.consume_event_token(sid, state.LOG_SYNC_EVENT).allowed
        assert repr(match) == before

        clock.advance(10)
        with match.turn_lock:
            worker = eventlet.spawn(_call, io, sid, event, valid)
            eventlet.sleep(0)
            assert not worker.dead
            assert state.detach_match_if_current(match, reason="test", message="closed")
        worker.wait()
        assert len(io.emitted) == 2


def scenario_combat_log_recovery_authority_and_limits() -> bool:
    state = SOCKETS.state
    clock = FakeClock(100)
    with _isolated_admission(availability.DEFAULT_ADMISSION_POLICY, clock), _registered_handlers(
        assert_unlocked=True
    ) as (io, direct, *_):
        match = _register_match(make_match("warrior", "mage"), clock())
        sid = match.players[0]
        match.log.append("private")
        valid = {"match_id": match.room_id, "after": 0}
        event = "duel_log_sync_request"
        before = repr(match)
        for args in (
            (), (valid, valid), (None,), ([],), ({},), ({"after": 0},),
            ({"match_id": match.room_id},), ({**valid, "sid": sid},),
            *[({**valid, "match_id": value},) for value in (None, [], 1, "", "other")],
            *[({**valid, "after": value},) for value in (-1, True, False, 0.0, "0", [], {}, None, 2)],
        ):
            clock.advance(10)
            _call(io, sid, event, *args)
        _call(io, "outside", event, valid)
        assert not io.emitted and not direct and repr(match) == before
        assert set(state.limiter_records[sid].buckets) == {event}
        clock.advance(10)
        for _ in range(3):
            _call(io, sid, event, valid)
        assert len(io.emitted) == 2 and direct[-1][2] == SOCKETS.THROTTLE_WARNING
        assert state.consume_event_token(sid, state.ACTION_EVENT).allowed
        assert repr(match) == before

        # Detach between the SID lookup and lock acquisition. A stale reader
        # must recheck the registry and never emit the old room's history.
        clock.advance(10)
        with match.turn_lock:
            worker = eventlet.spawn(_call, io, sid, event, valid)
            eventlet.sleep(0)
            assert not worker.dead
            assert state.detach_match_if_current(match, reason="test", message="closed")
        worker.wait()
        assert len(io.emitted) == 2
    return True


def _application_path() -> Path:
    package_root = Path(SOCKETS.__file__).resolve().parent
    candidates = (package_root / "app.py", package_root.parent.parent / "app.py")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise AssertionError("Unable to locate app.py in a supported checkout layout")


def scenario_socketio_resource_limit_configuration() -> bool:
    defaults = availability.DEFAULT_RESOURCE_LIMITS
    assert defaults.max_retained_log_entries == 500
    assert defaults.socket_max_buffer_bytes == 16 * 1024

    configured = availability.load_resource_limits({
        availability.MAX_RETAINED_LOG_ENTRIES_ENV: "60",
        availability.SOCKET_MAX_BUFFER_BYTES_ENV: "8192",
    })
    assert configured.max_retained_log_entries == 60
    assert configured.socket_max_buffer_bytes == 8192

    invalid_environments = (
        {availability.MAX_RETAINED_LOG_ENTRIES_ENV: "not-an-integer"},
        {availability.MAX_RETAINED_LOG_ENTRIES_ENV: "29"},
        {availability.SOCKET_MAX_BUFFER_BYTES_ENV: "4095"},
    )
    for environment in invalid_environments:
        try:
            availability.load_resource_limits(environment)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Invalid limits must fail startup: {environment}")

    constructor_calls: list[dict[str, Any]] = []
    init_calls: list[tuple[Any, Any]] = []

    class FakeFlask:
        def __init__(self, name: str) -> None:
            self.name = name
            self.config: dict[str, Any] = {}

        def route(self, path: str):
            def register(handler):
                return handler

            return register

    class FakeSocketIO:
        def __init__(self, app: Any, **kwargs: Any) -> None:
            constructor_calls.append({"app": app, **kwargs})

        def run(self, *args: Any, **kwargs: Any) -> None:
            raise AssertionError("Importing app.py must not start the server")

    fake_flask = types.ModuleType("flask")
    fake_flask.Flask = FakeFlask
    fake_flask.render_template = lambda template: template
    fake_flask_socketio = types.ModuleType("flask_socketio")
    fake_flask_socketio.SocketIO = FakeSocketIO

    duel_package = sys.modules["games.duel"]
    original_flask = sys.modules.get("flask")
    original_flask_socketio = sys.modules.get("flask_socketio")
    original_init_duel = getattr(duel_package, "init_duel", None)
    had_init_duel = hasattr(duel_package, "init_duel")
    original_limits = availability.RESOURCE_LIMITS
    sys.modules["flask"] = fake_flask
    sys.modules["flask_socketio"] = fake_flask_socketio
    duel_package.init_duel = lambda app, socketio: init_calls.append((app, socketio))
    availability.RESOURCE_LIMITS = defaults
    try:
        with patch.dict(os.environ, {
            "MAKGORA_SECRET_KEY": "0123456789abcdef" * 4,
            "MAKGORA_ALLOWED_ORIGINS": "https://arena.example",
        }, clear=True):
            runpy.run_path(str(_application_path()), run_name="bounded_log_app_test")
    finally:
        availability.RESOURCE_LIMITS = original_limits
        if had_init_duel:
            duel_package.init_duel = original_init_duel
        else:
            delattr(duel_package, "init_duel")
        if original_flask is None:
            sys.modules.pop("flask", None)
        else:
            sys.modules["flask"] = original_flask
        if original_flask_socketio is None:
            sys.modules.pop("flask_socketio", None)
        else:
            sys.modules["flask_socketio"] = original_flask_socketio

    assert len(constructor_calls) == 1
    assert len(init_calls) == 1
    socket_options = constructor_calls[0]
    assert socket_options["max_http_buffer_size"] == 16 * 1024
    assert socket_options["async_mode"] == "eventlet"
    assert socket_options["cors_allowed_origins"] == ["https://arena.example"]
    return True
