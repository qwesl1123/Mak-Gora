"""Rogue and Warrior casts, including their immediate effects and viewer-relative cues."""
import re
from unittest.mock import patch

from harness import (
    ABILITIES, PETS, SOCKETS, _detect_duel_html_path, _player_states, _turn_lines, effects, make_match, resolver, submit_turn,
)
from games.duel.engine.combat_log import participant_ref
from .helpers import _add_pet, _guard_with_boar
from .test_bounded_combat_log import _bar_cues

PASS = "pass_turn"
SEATS = (1, -1)
SHOT = "shot_in_the_dark"
FLASK = "venom_flask"
VIAL = "crimson_vial"
BOLT = "storm_bolt"
FLASK_TEXT = "hurls a flask of seething venom."
IMMUNITIES = {
    "iceblock": "Immune due to Ice Block!",
    "divine_shield": "Immune due to Divine Shield!",
    "unending_resolve": "Immune due to Unending Resolve!",
    "cyclone": "Immune due to Cyclone!",
}


def _duel(seat, champion="rogue", opponent="mage", *, seed=123):
    match = make_match(*(champion, opponent)[::seat], seed=seed)
    actor, enemy = _player_states(match)[::seat]
    for player in (actor, enemy):
        player.stats.update({"atk": 20, "crit": 0, "def": 0, "magic_resist": 0, "physical_reduction": 0})
    effects.remove_stealth(enemy)

    def turn(action=PASS, other=PASS):
        submit_turn(match, *(action, other)[::seat])
        return [line for line in _turn_lines(match, match.turn) if "Passes the turn." not in line]

    return match, actor, enemy, turn


def _cast(actor, name):
    return f"{participant_ref(actor.sid)} uses their bare hands to cast {name}."


def _panel(player, bucket, name, duration, description):
    rows = effects.build_effect_panel_payload(player)[bucket]
    assert [row for row in rows if row["name"] == name] == [
        {"name": name, "duration": duration, "description": description}
    ], rows


def scenario_venom_flask_ticks_and_nature_resistance():
    for seat in SEATS:
        match, rogue, enemy, turn = _duel(seat)
        rogue.stats.update(crit=100, acc=0)
        enemy.stats["nature_resist"] = 40  # 20 * 0.3 + 2, halved by resistance.
        tick = f"{participant_ref(enemy.sid)} suffers 4 Nature damage from Venom Flask."
        with patch.object(resolver, "hit_chance", side_effect=AssertionError("A pure DoT checks no accuracy")):
            lines = turn(FLASK)
        assert lines == [f"{_cast(rogue, 'Venom Flask')} {FLASK_TEXT}", tick], lines
        assert not effects.is_stealthed(rogue) and rogue.cooldowns[FLASK] == [19]
        cost, = _bar_cues(match, rogue.sid, "you")
        assert cost[1]["energy"] == 90 and rogue.res.energy == 95
        event, = _bar_cues(match, rogue.sid, "enemy", events=True)
        assert event[-1] == {"kind": "damage", "by": "nature", "source": FLASK}
        _panel(enemy, "debuffs_poison", "Venom Flask", 4, "Deals Nature damage each turn. Can't be removed by Mass Dispel.")
        poison = effects.get_effect(enemy, FLASK)
        assert poison["school"] == "magical" and poison["subschool"] == "nature"
        assert poison["dispel_kind"] == "poison" and poison["dispellable"] and not effects.is_dispellable_by(poison)
        rogue.stats["atk"] = 100
        for _ in range(4):
            assert turn() == [tick]
        assert not effects.has_effect(enemy, FLASK) and turn() == []
        assert enemy.res.hp == enemy.res.hp_max - 20 and match.combat_totals[rogue.sid]["damage"] == 20


def scenario_venom_flask_independent_targets():
    for seat in SEATS:
        match, rogue, target, turn = _duel(seat, opponent="warlock", seed=3)
        for key, template in (("a", "imp"), ("b", "imp"), ("c", "mana_tide_totem")):
            _add_pet(target, key, template)
            pet = target.pets[key]
            pet.hp = pet.hp_max = 80
            pet.stats.update({"def": 0, "magic_resist": 0})
        # Seed 3 rolls 1, 2, 1, 2 in champion and pet order. Only the cast rolls.
        with patch.object(resolver, "roll", wraps=resolver.roll) as rolls:
            for n in (1, 2):
                lines = turn(FLASK if n == 1 else PASS)
                assert sum("Nature damage from Venom Flask" in line for line in lines) == 4
                assert target.res.hp == target.res.hp_max - 7 * n
                assert [pet.hp for pet in target.pets.values()] == [80 - n * d for d in (8, 7, 8)]
                assert match.combat_totals[rogue.sid]["damage"] == 30 * n
            assert [call.args[0] for call in rolls.call_args_list] == ["d2"] * 4

        for guard, reason in {
            **IMMUNITIES,
            "cloak_of_shadows": "Immune due to Cloak of Shadows!",
            "blink": "Target blinks away — Miss.",
            "disengage": "Target leaps away — Miss.",
            "teleport": "Target returned to their dark ward — Miss.",
            "demonic_gateway": "Target fled through the portal — Miss.",
        }.items():
            for with_pet in (True, False):
                _, rogue, target, turn = _duel(seat)
                effects.apply_effect_by_id(target, guard)
                if with_pet:
                    _add_pet(target, "live", "frostsaber")
                    _add_pet(target, "immune", "imp")
                    effects.apply_effect_by_id(target.pets["immune"], "divine_shield")
                lines = turn(FLASK)
                cast, = [line for line in lines if "cast Venom Flask." in line]
                prefix = _cast(rogue, "Venom Flask") + (f" {FLASK_TEXT}" if with_pet else "")
                assert cast == f"{prefix} {reason}", (guard, lines)
                assert not effects.has_effect(target, FLASK) and not effects.is_stealthed(rogue)
                assert sum("Immune due to" in line for line in lines) == int(reason.startswith("Immune")), lines
                if with_pet:
                    assert effects.has_effect(target.pets["live"], FLASK)
                    assert not effects.has_effect(target.pets["immune"], FLASK)


def scenario_venom_flask_protection_and_dispels():
    for seat in SEATS:
        for champion, cleanse in (("mage", "iceblock"), ("rogue", "cloak"), ("paladin", "divine_shield"),
                                  ("priest", "mass_dispel")):
            _, rogue, target, turn = _duel(seat, opponent=champion)
            turn(FLASK)
            assert effects.has_effect(target, FLASK)
            lines = turn(PASS, cleanse)
            assert effects.has_effect(target, FLASK) == (cleanse == "mass_dispel"), lines
            assert any("from Venom Flask" in line for line in lines) == (cleanse == "mass_dispel")

        for effect in ("typhoon_disoriented", "earth_shock"):
            _, rogue, target, turn = _duel(seat, opponent="rogue")
            effects.apply_effect_by_id(rogue, effect)
            effects.apply_effect_by_id(target, "stealth")
            turn(FLASK)
            assert effects.has_effect(target, FLASK) == (effect == "earth_shock")
            assert not effects.is_stealthed(rogue)

        match, rogue, priest, turn = _duel(seat, opponent="priest")
        effects.remove_stealth(rogue)
        priest.res.hp = 50
        _add_pet(priest, "imp")
        imp = priest.pets["imp"]
        imp.hp, imp.hp_max = 20, 50
        imp.stats.update({"def": 0, "magic_resist": 0})
        lines = turn(FLASK, "mindgames")
        assert priest.res.hp == 58 and imp.hp == 28 and match.combat_totals[rogue.sid]["damage"] == 0, lines
        turn()
        assert priest.res.hp == 50 and imp.hp == 20 and match.combat_totals[rogue.sid]["damage"] == 16

        _, rogue, target, turn = _duel(seat)
        effects.apply_effect_by_id(rogue, "stunned")
        assert "tries to use Venom Flask" in turn(FLASK)[0]
        assert effects.is_stealthed(rogue) and not rogue.cooldowns and not effects.has_effect(target, FLASK)


def scenario_single_target_dot_roll_order():
    # With seed 41 the first d4 or d6 is 2. Fireball rolls 4 after a DoT die,
    # or 2 when it goes first or follows the flat, delayed first tick of Agony.
    for seat in SEATS:
        for ability, raw in (("corruption", 6), ("unstable_affliction", 8), ("agony", 1),
                             ("vampiric_touch", 8), ("devouring_plague", 10)):
            match, caster, target, turn = _duel(seat, ABILITIES[ability]["classes"][0], seed=41)
            caster.stats["int"] = 20
            if ability == "devouring_plague":
                effects.apply_effect_by_id(caster, "shadowy_insight")
            lines = turn(ability, "fireball")
            die = 2 if seat == -1 or ability == "agony" else 4
            assert any(f"cast Fireball. Roll d6 = {die}." in line for line in lines), lines
            assert effects.get_effect(target, ability)["tick_damage"] == raw
            assert target.res.hp_max - target.res.hp == (0 if ability == "agony" else raw)
            assert not effects.has_effect(caster, "shadowy_insight")


def scenario_crimson_vial_healing_and_stealth():
    for seat in SEATS:
        match, rogue, _, turn = _duel(seat)
        assert rogue.res.hp_max == 95
        rogue.res.hp = 20
        rogue.stats["crit"] = 100
        for n, heal in enumerate((7, 7, 7, 8)):
            before = rogue.res.hp
            lines = turn(VIAL if n == 0 else PASS)
            if n == 0:
                assert lines[0] == f"{_cast(rogue, 'Crimson Vial')} drinks from a Crimson Vial."
                assert rogue.cooldowns[VIAL] == [19] and effects.is_stealthed(rogue)
                _panel(rogue, "buffs_physical", "Crimson Vial", 3, "Healing over time every turn.")
                cost, tick = _bar_cues(match, rogue.sid, "you", events=True)
                assert cost[1]["energy"] == 90 and rogue.res.energy == 95
                assert tick[-1] == {"kind": "healing", "by": "rogue", "source": VIAL}
            assert lines[-1] == f"{participant_ref(rogue.sid)} recovers {heal} HP from Crimson Vial."
            assert rogue.res.hp == before + heal
        assert not effects.has_effect(rogue, VIAL) and turn() == []
        assert match.combat_totals[rogue.sid]["healing"] == 29

        match, rogue, _, turn = _duel(seat)
        rogue.res.hp = 93
        assert "recovers 2 HP" in turn(VIAL)[-1] and rogue.res.hp == 95
        totals = match.combat_totals[rogue.sid]
        assert totals["healing"] == 2 and totals["overhealing"] == 5

        match, rogue, _, turn = _duel(seat, opponent="priest")
        rogue.res.hp = 10
        turn("vanish")
        turn(VIAL, "mass_dispel")
        assert effects.has_effect(rogue, VIAL) and effects.is_stealthed(rogue)
        assert rogue.res.hp == 10 + 15 + 15 + 7 and match.combat_totals[rogue.sid]["healing"] == 37


def scenario_crimson_vial_denial_and_suppression():
    for seat in SEATS:
        match, rogue, _, turn = _duel(seat, opponent="priest")
        effects.remove_stealth(rogue)
        rogue.res.hp = 50
        lines = turn(VIAL, "mindgames")
        assert "Mindgames twists 7 healing from Crimson Vial" in lines[-1] and rogue.res.hp == 43
        assert match.combat_totals[rogue.sid]["healing"] == 0
        turn()
        assert rogue.res.hp == 50
        effects.apply_effect_by_id(rogue, "cyclone", overrides={"duration": 2})
        for _ in range(2):
            assert all("Crimson Vial" not in line for line in turn()) and rogue.res.hp == 50
        assert not effects.has_effect(rogue, VIAL) and turn() == []
        assert match.combat_totals[rogue.sid]["healing"] == 7

        _, rogue, _, turn = _duel(seat, opponent="rogue")
        effects.remove_stealth(rogue)
        rogue.res.hp = 50
        assert "tries to use Crimson Vial" in turn(VIAL, "cheap_shot")[-1]
        assert not rogue.cooldowns and not effects.has_effect(rogue, VIAL) and rogue.res.hp == 50


def scenario_ambush_two_turn_window():
    for seat in SEATS:
        for use in (True, False):
            match, rogue, _, turn = _duel(seat, seed=0)
            assert "Has Ambush!" in turn("shadowstrike")[0]
            assert effects.get_effect(rogue, "ambush")["duration"] == 2
            # The second hit misses its 20% proc roll, so the original timer keeps ticking.
            second = turn("shadowstrike")
            assert "Roll d6 = 2." in second[0] and "Deals" in second[0], second
            assert not any("Has Ambush!" in line for line in second)
            assert effects.get_effect(rogue, "ambush")["duration"] == 1
            assert SOCKETS.snapshot_for(match, rogue.sid)["ability_buttons"]["ambush"]["usable"]
            if use:
                assert "cast Ambush." in turn("ambush")[0]
            else:
                turn()
            assert not effects.has_effect(rogue, "ambush")
            assert not SOCKETS.snapshot_for(match, rogue.sid)["ability_buttons"]["ambush"]["usable"]


def scenario_ambush_refresh_on_successful_proc():
    for seat in SEATS:
        # From Stealth the second proc is guaranteed on the old timer's last turn.
        # Outside Stealth, seed 1 succeeds on the 20% roll a turn earlier.
        for vanish, seed in ((True, 123), (False, 1)):
            match, rogue, enemy, turn = _duel(seat, seed=seed)
            enemy.res.hp = enemy.res.hp_max = 500
            reminder = f"{participant_ref(rogue.sid)} Has Ambush!"
            assert turn("shadowstrike")[0] == reminder
            if vanish:
                turn("vanish")
                assert effects.get_effect(rogue, "ambush")["duration"] == 1
            lines = turn("shadowstrike")
            assert lines[0] == reminder and lines.count(reminder) == 1, lines
            assert ("Empowered by stealth." in lines[1]) == vanish, lines
            assert [fx["duration"] for fx in rogue.effects if fx["id"] == "ambush"] == [2]
            button = SOCKETS.snapshot_for(match, rogue.sid)["ability_buttons"]["ambush"]
            assert button["usable"] and button["proc"] == "class"
            if vanish:
                assert "cast Ambush." in turn("ambush")[0]
            else:
                turn()
                assert effects.get_effect(rogue, "ambush")["duration"] == 1
                turn()
            assert not effects.has_effect(rogue, "ambush")
            assert not SOCKETS.snapshot_for(match, rogue.sid)["ability_buttons"]["ambush"]["usable"]

        _, rogue, _, turn = _duel(seat)
        turn("shadowstrike")
        turn("vanish")
        effects.apply_effect_by_id(rogue, "stunned", overrides={"duration": 1})
        assert "tries to use Shadowstrike but is stunned" in turn("shadowstrike")[0]
        assert not effects.has_effect(rogue, "ambush")

        # Fire Blast also guarantees a proc, but Hot Streak does not opt into refresh.
        _, mage, _, turn = _duel(seat, "mage")
        effects.apply_effect_by_id(mage, "hot_streak", overrides={"duration": 2})
        lines = turn("fire_blast")
        assert "Deals" in lines[0] and not any("Has HOT STREAK!" in line for line in lines), lines
        assert [fx["duration"] for fx in mage.effects if fx["id"] == "hot_streak"] == [1]


def scenario_shot_in_the_dark_window_and_consumption():
    for seat in SEATS:
        for use in (True, False):
            match, rogue, enemy, turn = _duel(seat)
            assert effects.is_stealthed(rogue) and not effects.has_effect(rogue, SHOT)
            lines = turn("vanish")
            assert lines[0] == f"{participant_ref(rogue.sid)} Has Shot in the Dark!"
            _panel(rogue, "buffs_physical", "Shot in the Dark", 4, "Your next Cheap Shot stuns for 2 turns.")
            for left in (3, 2, 1):
                turn()
                assert effects.get_effect(rogue, SHOT)["duration"] == left
            assert not effects.is_stealthed(rogue)
            assert SOCKETS.snapshot_for(match, rogue.sid)["ability_buttons"]["cheap_shot"]["proc"] == "class"
            if not use:
                turn()
                assert not effects.has_effect(rogue, SHOT)
                assert "proc" not in SOCKETS.snapshot_for(match, rogue.sid)["ability_buttons"]["cheap_shot"]
                continue
            lines = turn("cheap_shot", "fireball")
            assert lines[0] == f"{_cast(rogue, 'Cheap Shot')} Empowered by Shot in the Dark! Target stunned."
            assert "cannot act" in lines[1] and effects.get_effect(enemy, "stunned")["duration"] == 1
            assert not effects.has_effect(rogue, SHOT) and rogue.cooldowns["cheap_shot"] == [2]
            assert "cannot act" in turn(PASS, "fireball")[0]
            assert not effects.has_effect(enemy, "stunned")
            turn()
            assert turn("cheap_shot", "fireball")[0] == f"{_cast(rogue, 'Cheap Shot')} Target stunned."
            assert not effects.has_effect(enemy, "stunned") and "cast Fireball." in turn(PASS, "fireball")[-1]


def scenario_shot_in_the_dark_exclusions_and_misses():
    for seat in SEATS:
        _, druid, _, turn = _duel(seat, "druid")
        effects.apply_form(druid, "cat_form")
        turn("prowl")
        assert effects.is_stealthed(druid) and not effects.has_effect(druid, SHOT)
        _, rogue, enemy, turn = _duel(seat)
        effects.remove_stealth(rogue)
        effects.apply_effect_by_id(rogue, "stunned")
        assert "cannot act" in turn("vanish")[0] and not effects.has_effect(rogue, SHOT)
        turn("vanish")
        assert turn("kidney_shot")[0] == f"{_cast(rogue, 'Kidney Shot')} Target stunned."
        assert effects.get_effect(enemy, "stunned")["duration"] == 1
        assert effects.has_effect(rogue, SHOT) and not effects.is_stealthed(rogue)
        effects.apply_effect_by_id(rogue, "stunned")
        assert "cannot act" in turn("cheap_shot")[0] and effects.has_effect(rogue, SHOT)
        rogue.cooldowns["cheap_shot"] = [1]
        assert "on cooldown" in turn("cheap_shot")[0] and effects.has_effect(rogue, SHOT)

        for protection in ("blink", "divine_shield", "icebound_fortitude"):
            _, rogue, enemy, turn = _duel(seat)
            turn("vanish")
            effects.apply_effect_by_id(enemy, protection)
            line = turn("cheap_shot")[0]
            assert "Empowered by Shot in the Dark!" in line and "Target stunned." not in line
            assert ("Miss." if protection == "blink" else "Immune due to") in line
            assert not effects.has_effect(rogue, SHOT) and rogue.cooldowns["cheap_shot"] == [2]
            assert not effects.has_effect(enemy, "stunned") and not effects.is_stealthed(rogue)


def scenario_storm_bolt_damage_stun_and_playback():
    for seat in SEATS:
        match, warrior, mage, turn = _duel(seat, "warrior")
        effects.apply_effect_by_id(warrior, "onslaught", overrides={"stacks": 2})
        with patch.object(resolver, "hit_chance", return_value=0):
            lines = turn(BOLT, "fireball")
        assert lines == [
            f"{_cast(warrior, 'Storm Bolt')} hurls a storm-charged hammer. Roll d4 = 4. "
            "Deals 10 Physical damage. Target stunned.",
            f"{participant_ref(mage.sid)} tries to use Fireball but is stunned and cannot act.",
        ], lines
        assert warrior.res.rage == 10 and warrior.cooldowns[BOLT] == [5]
        assert effects.get_effect(warrior, "onslaught")["stacks"] == 2
        assert not effects.has_effect(mage, "stunned") and not mage.cooldowns
        for viewer in match.players:
            snap = SOCKETS.snapshot_for(match, viewer)
            cast = snap["log"][1]
            stun, = snap["log_status"][1]
            assert stun["side"] == ("enemy" if viewer == warrior.sid else "you")
            assert cast[:stun["end"]].endswith("Target stunned.")
            status, = stun["effects"]
            assert status["id"] == "stunned" and status["display"]["label"] == "Stunned"
            assert stun["panel"]["debuffs_physical"] == [
                {"name": "Storm Bolt", "duration": 1, "description": "Stunned and cannot act."}
            ]
            hit, gain = snap["log_resources"][1]
            assert hit["side"] == stun["side"] != gain["side"] and hit["res"]["hp"] == mage.res.hp_max - 10
            assert hit["event"] == {"kind": "damage", "by": "physical", "source": BOLT}
            assert hit["end"] == gain["end"] and cast[:gain["end"]].endswith("10 Physical damage")
            assert gain["res"]["rage"] == 10
        assert any("cast Fireball." in line for line in turn(PASS, "fireball"))

        for shield, hp_loss in ((0, 15), (4, 6), (15, 0)):
            match, warrior, target, turn = _duel(seat, "warrior")
            if shield:
                effects.add_absorb(target, shield, source_name="Shield", effect_id="shielded")
            else:
                warrior.stats["crit"] = 100
            lines = turn(BOLT, "basic_attack")
            assert "Target stunned." in lines[0] and "cannot act" in lines[1]
            assert ("Critical hit!" in lines[0]) == (not shield)
            assert target.res.hp_max - target.res.hp == warrior.res.rage == hp_loss
            assert match.combat_totals[warrior.sid]["damage"] == hp_loss
            assert effects.absorb_total(target) == max(0, shield - 10)


def scenario_storm_bolt_simultaneous_control_and_dodges():
    for seat in SEATS:
        for cls, action in (("rogue", "cheap_shot"), ("warrior", BOLT)):
            _, warrior, target, turn = _duel(seat, "warrior", cls)
            lines = turn(BOLT, action)
            assert len(lines) == 2 and all(line.endswith("Target stunned.") for line in lines), lines
            assert target.res.hp_max - target.res.hp == warrior.res.rage == 10
            assert warrior.res.hp_max - warrior.res.hp == (10 if action == BOLT else 0)
            assert target.cooldowns[action] == ([5] if action == BOLT else [2])

        for cls, dodge in (("mage", "blink"), ("hunter", "disengage"), ("rogue", "evasion")):
            _, warrior, target, turn = _duel(seat, "warrior", cls)
            lines = turn(BOLT, dodge)
            assert "Target stunned." in lines[0] and "cannot act" in lines[1], lines
            assert target.res.hp_max - target.res.hp == warrior.res.rage == 10
            assert not effects.has_effect(target, dodge) and not target.cooldowns

        _, warrior, rogue, turn = _duel(seat, "warrior", "rogue")
        lines = turn(BOLT, "vanish")
        assert "cast Vanish." in lines[1] and lines[2].endswith("Target is stealthed — Miss!"), lines
        assert rogue.res.hp == rogue.res.hp_max and warrior.res.rage == 0 and warrior.cooldowns[BOLT] == [5]


def scenario_storm_bolt_misses_do_not_deny_actions():
    for seat in SEATS:
        for guard in ("stealth", "blink", "disengage", "evasion", "aspect_of_turtle",
                      "typhoon_disoriented", "earth_shock", "disable_attacks"):
            _, warrior, target, turn = _duel(seat, "warrior")
            if guard in ("typhoon_disoriented", "earth_shock", "disable_attacks"):
                effects.apply_effect_by_id(warrior, "aspect_of_turtle" if guard == "disable_attacks" else guard)
            else:
                effects.apply_effect_by_id(target, guard)
            # The barrier would be denied by an incorrect prediction even if no stun landed.
            lines = turn(BOLT, "ice_barrier")
            assert any("cast Ice Barrier." in line for line in lines) and effects.absorb_total(target) > 0, (guard, lines)
            assert all("Target stunned." not in line and "Deals" not in line for line in lines), lines
            assert target.res.hp == target.res.hp_max and warrior.res.rage == 0
            assert (BOLT in warrior.cooldowns) == (guard != "disable_attacks")
            if guard == "earth_shock":
                assert "Miss because of Earth Shock!" in lines[0]


def scenario_storm_bolt_immunities_and_defense_order():
    for seat in SEATS:
        for protection, reason in IMMUNITIES.items():
            _, warrior, target, turn = _duel(seat, "warrior")
            effects.apply_effect_by_id(target, protection)
            lines = turn(BOLT)
            assert lines[0].count(reason) == 1 and "Target stunned." not in lines[0], lines
            assert target.res.hp == target.res.hp_max and warrior.res.rage == 0
        for cls, action in (("mage", "iceblock"), ("paladin", "divine_shield"), ("warlock", "unending_resolve"),
                            ("death_knight", "icebound_fortitude")):
            _, warrior, target, turn = _duel(seat, "warrior", cls)
            lines = turn(BOLT, action)
            name = ABILITIES[action]["name"]
            assert lines[0].startswith(_cast(target, name)) and lines[1].startswith(_cast(warrior, "Storm Bolt")), lines
            assert lines[1].count(f"Immune due to {name}!") == 1 and "Target stunned." not in lines[1]
            assert target.res.hp_max - target.res.hp == warrior.res.rage == (8 if action == "icebound_fortitude" else 0)

        for guard, damage, stun in (("die_by_sword", 0, True), ("icebound_fortitude", 8, False),
                                    ("cloak_of_shadows", 10, True)):
            _, warrior, target, turn = _duel(seat, "warrior")
            effects.apply_effect_by_id(target, guard)
            lines = turn(BOLT, "fireball")
            assert ("Target stunned." in lines[0]) == stun and target.res.hp_max - target.res.hp == warrior.res.rage == damage
            if stun:
                assert "cannot act" in lines[1]
            else:
                assert "Immune due to Icebound Fortitude!" in lines[0] and "cast Fireball." in lines[1]


def scenario_storm_bolt_interception_and_mindgames():
    for seat in SEATS:
        _, warrior, hunter, turn = _duel(seat, "warrior", "hunter")
        boar = _guard_with_boar(hunter)
        boar.stats["def"] = 0
        lines = turn(BOLT, "basic_attack")
        assert sum("intercepts Storm Bolt" in line for line in lines) == 1, lines
        assert any("Barrens Boar is stunned and cannot act" in line for line in lines)
        assert any("cast Basic Attack." in line for line in lines)
        # With the Hunter first, Basic Attack takes the first die and the hammer rolls 3.
        assert boar.hp_max - boar.hp == warrior.res.rage == (10 if seat == 1 else 9)
        assert hunter.res.hp == hunter.res.hp_max

        # An intercepted stun leaves the Hunter free to dodge. That cannot undo the committed hit on the boar.
        _, warrior, hunter, turn = _duel(seat, "warrior", "hunter")
        boar = _guard_with_boar(hunter)
        boar.stats["def"] = 0
        lines = turn(BOLT, "disengage")
        assert effects.has_effect(hunter, "disengage") and boar.hp_max - boar.hp == warrior.res.rage == 10, lines
        assert any("Barrens Boar is stunned and cannot act" in line for line in lines)

        match, warrior, target, turn = _duel(seat, "warrior")
        target.res.hp = 50
        effects.apply_effect_by_id(warrior, "mindgames", overrides={"source_sid": target.sid})
        lines = turn(BOLT, "fireball")
        assert "Target stunned." in lines[0] and "Mindgames flips 10 Physical damage" in lines[0]
        assert "cannot act" in lines[1] and target.res.hp == 60
        assert match.combat_totals[warrior.sid]["damage"] == warrior.res.rage == 0


def scenario_storm_bolt_guarded_pet_swap():
    for seat in SEATS:
        with patch.dict(PETS["barrens_boar"], {"special_chance": 1.0}):
            match, warrior, hunter, turn = _duel(seat, "warrior", "hunter")
            turn(PASS, "call_boar")
            boar, = hunter.pets.values()
            boar.rage = boar.rage_max
            lines = turn(BOLT, "call_saber")

        assert any("Barrens Boar braces" in line for line in lines), lines
        saber, = hunter.pets.values()
        assert saber.template_id == "frostsaber" and saber.hp == saber.hp_max
        assert boar.hp == boar.hp_max and not effects.has_effect(boar, "stunned")
        assert all("intercepts Storm Bolt" not in line for line in lines)
        assert hunter.res.hp_max - hunter.res.hp == warrior.res.rage == 9
        assert warrior.cooldowns[BOLT] == [5]
        for viewer in match.players:
            snap = SOCKETS.snapshot_for(match, viewer)
            index, = [i for i, line in enumerate(snap["log"]) if "cast Storm Bolt." in line]
            assert snap["log"][index].endswith("Deals 9 Physical damage. Target stunned.")
            stun, = snap["log_status"][index]
            assert stun["side"] == ("you" if viewer == hunter.sid else "enemy")
            assert sum(effect["id"] == "stunned" for effect in stun["effects"]) == 1
            assert snap["log"][index][:stun["end"]].endswith("Target stunned.")

        # Without a guard, the stun still stops the summon before it can resolve.
        _, warrior, hunter, turn = _duel(seat, "warrior", "hunter")
        lines = turn(BOLT, "call_saber")
        assert not hunter.pets and "tries to use Call Frostsaber but is stunned" in lines[1], lines
        assert hunter.res.hp_max - hunter.res.hp == warrior.res.rage == 10


def scenario_dark_simulacrum_rogue_and_warrior_casts():
    steal = "dark_simulacrum"
    for seat in SEATS:
        for champion, action in (("warrior", BOLT), ("rogue", FLASK), ("rogue", "vanish")):
            _, actor, knight, turn = _duel(seat, champion, "death_knight")
            knight.res.runic_power = 10
            if action == BOLT:
                # Otherwise the stun would stop Dark Simulacrum itself.
                effects.apply_effect_by_id(knight, "icebound_fortitude")
            lines = turn(action, steal)
            assert effects.get_effect(knight, steal)["stolen_ability"] == action, lines
            lines = turn("basic_attack" if action == BOLT else PASS, steal)
            assert not effects.has_effect(knight, steal) and knight.res.runic_power == 0
            if action == BOLT:
                assert "Target stunned." in lines[0] and "cannot act" in lines[1]
                assert actor.res.hp < actor.res.hp_max and knight.res.rage == 0
            elif action == FLASK:
                assert effects.get_effect(actor, FLASK)["source_sid"] == knight.sid and actor.res.hp < actor.res.hp_max
            else:
                assert effects.is_stealthed(knight) and not effects.has_effect(knight, SHOT)
                assert all("Has Shot in the Dark!" not in line for line in lines)


def scenario_rogue_warrior_codex_and_icons():
    html = _detect_duel_html_path().read_text(encoding="utf-8")
    cards = {
        "Venom Flask": (
            "Throws a poison-filled flask at all enemies in range. Each takes [Attack (0.3x) + d2] "
            "Nature damage per turn for 5 turns. A blinked enemy is out of range, but their pets are "
            "not. Ice Block, Cloak of Shadows and Divine Shield remove the poison, Mass Dispel does "
            "not. Breaks your Stealth, even if it misses."
        ),
        "Crimson Vial": "Heals 30% of max HP over 4 turns. Does not break your Stealth.",
        "Storm Bolt": (
            "Hurls a hammer that deals [Attack (0.3x) + d4] Physical damage and stuns the enemy for 1 "
            "turn. Generates Rage equal to damage dealt on HP. Skips the accuracy roll, but an enemy "
            "who dodges the hammer is not stunned either."
        ),
        "Cheap Shot": "With Shot in the Dark, the stun lasts 2 turns.",
        "Vanish": "Grants Shot in the Dark for 4 turns: your next Cheap Shot stuns for 2 turns.",
        "Shadowstrike": "Each Ambush proc restarts its 2-turn timer.",
        "Ambush": "Ambush expires if not used within your next 2 turns.",
    }
    headings = re.findall(r"<h4>([^<]+)</h4>", html)
    for previous, name in (("Ambush", "Venom Flask"), ("Venom Flask", "Crimson Vial"), ("Ignore Pain", "Storm Bolt")):
        assert headings[headings.index(previous) + 1] == name
    for name, text in cards.items():
        card = html.split(f"<h4>{name}</h4>")[1].split("</div>")[0]
        assert text in card and f'class="kbd">{name.lower().replace(" ", "_")}<' in card, name
    assert '["logLineAmbush", "Has Ambush!", "Has Shot in the Dark!"]' in html
    assert ("Physical bleeds are not removed by magical dispels. Diseases and poisons deal magical damage but are "
            "types of their own: Ice Block, Cloak of Shadows and Divine Shield remove them, Mass Dispel does not.") in html
    table = html.split("const abilityIconCategories = {")[1].split("};")[0]
    icons = re.findall(r'"([^"]+)": \[([^\]]*)\]', table)
    for name, expected in (("Venom Flask", {"Magical", "AoE"}), ("Crimson Vial", {"Healing"}),
                           ("Storm Bolt", {"Physical", "Single Target", "Crowd Control"})):
        assert {category for category, names in icons if f'"{name}"' in names} == expected
