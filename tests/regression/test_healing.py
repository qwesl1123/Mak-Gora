"""Critical and percentage healing regression scenarios."""
from __future__ import annotations

import random
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

from harness import (
    ABILITIES,
    CLASSES,
    _detect_duel_html_path,
    _player_states,
    _turn_lines,
    effects,
    make_match,
    resolver,
    submit_turn,
)
from games.duel.content.items import ITEMS

from .helpers import _DEF_PASS, _active_pet


# ability: (class, weapon, normal request with every healing die at 2, 150%, heals per cast)
_CRITICAL_HEALS = {
    "holy_light": ("paladin", None, 16, 24, 1),  # 7 * 2.0 + 2
    "flash_heal": ("priest", None, 12, 18, 1),  # int(12 * 0.9) + 2
    "penance_self": ("priest", None, 6, 9, 3),  # 12 * 0.4 + 2
    "wild_growth": ("druid", None, 21, 31, 1),  # (6 + 6) * 1.6 + 2
    "victory_rush": ("warrior", None, 17, 25, 1),  # 12 * 1.3 + 2
    "kill_command": ("hunter", None, 6, 9, 1),  # 10 * 0.4 + 2
    "overpower": ("warrior", "thunderfury", 12, 18, 1),  # the weapon's proc: 20 * 0.5 + 2
}


class _CountingRandom(random.Random):
    """Record percent rolls. Hit chance and crit both use randint(1, 100)."""

    percent_rolls = 0

    def randint(self, low, high):
        if (low, high) == (1, 100):
            self.percent_rolls += 1
        return super().randint(low, high)


@contextmanager
def _healing_results(die=None):
    """Collect each player-produced heal as (recipient, result), optionally with fixed dice."""
    original = resolver.resolve_player_produced_healing
    results = []

    def spy(producer, recipient, requested_amount, **kwargs):
        result = original(producer, recipient, requested_amount, **kwargs)
        results.append((recipient, result))
        return result

    fixed = {} if die is None else {"roll": lambda _dice, _rng: die}
    with patch.multiple(resolver, resolve_player_produced_healing=spy, hit_chance=lambda _acc, _eva: 100, **fixed), \
            patch.multiple(effects, **(fixed or {"roll": effects.roll})), \
            patch.dict(ITEMS["thunderfury"]["passive"][1], chance=1.0):
        yield results


def _caster(ability_id, crit, *, class_id=None, weapon=None, enemy="warrior", seed=901):
    """Set up one legal cast, with room to heal, and return the match and its caster."""
    ability = ABILITIES.get(ability_id, {})
    match = make_match(class_id or ability["classes"][0], enemy, seed=seed,
                       p1_items={"weapon": weapon} if weapon else None)
    caster, _ = _player_states(match)
    if ability.get("requires_form"):
        effects.apply_effect_by_id(caster, ability["requires_form"], overrides={"duration": 20})
    if ability_id == "kill_command":
        submit_turn(match, "call_saber", _DEF_PASS)
        pet = _active_pet(caster, "frostsaber")
        pet.hp, pet.energy = 10, 0
    if ability_id == "frenzied_regeneration":
        caster.res.rage = 43
    if ability.get("requires_effect"):
        effects.apply_effect_by_id(caster, ability["requires_effect"])
    caster.res.hp = 40
    caster.stats["crit"] = crit
    return match, caster


def scenario_critical_heals_restore_150_percent() -> bool:
    flagged = {ability_id for ability_id, ability in ABILITIES.items() if ability.get("heal_can_crit")}
    assert flagged == set(_CRITICAL_HEALS) - {"overpower"}, "Only the six listed abilities may critically heal"
    flagged_items = {
        (item_id, passive["type"])
        for item_id, item in ITEMS.items()
        for passive in ([item["passive"]] if isinstance(item.get("passive"), dict) else item.get("passive", []))
        if passive.get("heal_can_crit")
    }
    assert flagged_items == {("thunderfury", "heal_on_hit")}, "Only Thunderfury's heal on hit may critically heal"

    for ability_id, (class_id, weapon, normal, critical, heals) in _CRITICAL_HEALS.items():
        for crit, expected in ((0, normal), (100, critical)):
            match, caster = _caster(ability_id, crit, class_id=class_id, weapon=weapon)
            with _healing_results(die=2) as results:
                submit_turn(match, ability_id, _DEF_PASS)
            assert [result["requested_healing"] for _, result in results] == [expected] * heals, (
                f"{ability_id} at {crit}% crit: {results}"
            )
            assert all(result["critical"] is (crit == 100) for _, result in results), f"{ability_id}: wrong critical flag"
            log = "\n".join(_turn_lines(match, match.turn))
            assert log.count("Critical heal!") == (heals if crit else 0), log
    return True


def scenario_critical_heal_logs_and_result_flag() -> bool:
    for ability_id, fragment in (
        ("holy_light", "Critical heal! Holy Light restores 24 HP."),
        ("flash_heal", "Critical heal! Flash Heal restores 18 HP."),
        ("penance_self", "Hit 2: Critical heal! Restores 9 HP."),
        ("wild_growth", "Critical heal! Wild Growth heals 31 HP."),
        ("victory_rush", "Critical heal! Heals 25 HP."),
        ("kill_command", "Roll d4 = 2. Critical heal! Heals Frostsaber for 9 HP."),
        ("overpower", "draws strength from Thunderfury, Blessed Blade of the Windseeker, healing 18 HP."),
    ):
        class_id, weapon, *_ = _CRITICAL_HEALS[ability_id]
        match, caster = _caster(ability_id, 100, class_id=class_id, weapon=weapon)
        with _healing_results(die=2) as results:
            submit_turn(match, ability_id, _DEF_PASS)
        lines = _turn_lines(match, match.turn)
        line = next((line for line in lines if fragment in line), None)
        assert line, f"{ability_id}: expected {fragment!r} in {lines}"
        if ability_id == "overpower":
            assert line.startswith("Critical heal! "), line
        # The result carries the flag for a champion and for a pet.
        recipient, result = results[0]
        expected = _active_pet(caster, "frostsaber") if ability_id == "kill_command" else caster
        assert recipient is expected and result["critical"] is True, ability_id
    return True


def scenario_each_heal_rolls_its_own_crit() -> bool:
    rush, penance = set(), set()
    for seed in range(1, 81):
        match, _ = _caster("victory_rush", 50, seed=seed)
        with _healing_results() as results:
            submit_turn(match, "victory_rush", _DEF_PASS)
        rush.add((any("Critical hit!" in line for line in _turn_lines(match, 1)), results[0][1]["critical"]))
        match, _ = _caster("penance_self", 50, seed=seed)
        with _healing_results() as results:
            submit_turn(match, "penance_self", _DEF_PASS)
        penance.add(tuple(result["critical"] for _, result in results))
    assert len(rush) == 4, f"Victory Rush's damage and heal must roll separately, saw {rush}"
    assert len(penance) == 8, f"Each Penance (Self) heal must roll separately, saw {penance}"

    # The healer's live crit counts: the pet's crit does not, a buff does.
    match, hunter = _caster("kill_command", 0)
    _active_pet(hunter, "frostsaber").stats["crit"] = 100
    with _healing_results() as results:
        submit_turn(match, "kill_command", _DEF_PASS)
    assert results[0][1]["critical"] is False, "Kill Command must use the Hunter's crit, not the pet's"
    match, paladin = _caster("holy_light", 0)
    paladin.effects.append({"id": "test_crit", "type": "stat_mods", "mods": {"crit": 100}, "duration": 5})
    with _healing_results() as results:
        submit_turn(match, "holy_light", _DEF_PASS)
    assert results[0][1]["critical"] is True, "A heal must read the healer's live crit"
    return True


# Every heal over time and percentage or full heal that goes through the
# player-healing resolver: (class, action, weapon, expected request).
_FIXED_HEALS = (
    ("druid", "regrowth", None, 4),  # ((6 + 6) * 1.5 + 2) // 5
    ("shaman", "healing_stream", None, 3),  # 7 * 0.2 + 2
    ("druid", "frenzied_regeneration", None, 11),  # 43 Rage / 4, rounded
    ("druid", "rejuvenation", None, 3),  # 6 * 0.25 + 2
    ("warlock", "healthstone", None, 25),
    ("mage", "iceblock", None, 10),
    ("rogue", "vanish", None, 15),
    ("paladin", "lay_on_hands", None, 60),
    ("shaman", _DEF_PASS, None, 2),  # Ancestral Knowledge, 3% of 95 rounded down
    ("warrior", _DEF_PASS, "spirit_light_sword", 3),
    ("mage", _DEF_PASS, "staff_of_immortality", 4),
)


def scenario_fixed_heals_never_crit_and_use_no_rng() -> bool:
    for class_id, action, weapon, expected in _FIXED_HEALS:
        for crit in (0, 100):
            match, caster = _caster(action, crit, class_id=class_id, weapon=weapon)
            if class_id == "shaman" and action == _DEF_PASS:
                effects.add_absorb(caster, 10, source_name="Test Shield", effect_id="power_word_shield")
            rng = _CountingRandom(77)
            with _healing_results(die=2) as results, patch.object(resolver, "rng_for", lambda *_: rng):
                submit_turn(match, action, _DEF_PASS)
            assert [(r["requested_healing"], r["critical"]) for _, r in results] == [(expected, False)], (
                f"{class_id} {action} {weapon} at {crit}% crit: {results}"
            )
            assert rng.percent_rolls == 0, f"{class_id} {action} {weapon}: an unflagged heal used RNG"
            assert not any("Critical heal!" in line for line in _turn_lines(match, 1))

    state = random.Random(5)
    before = state.getstate()
    healer = _caster("holy_light", 100)[1]
    assert effects.roll_critical_heal(healer, 10, {}, state) == (10, False)
    assert effects.roll_critical_heal(healer, 0, {"heal_can_crit": True}, state) == (0, False)
    assert state.getstate() == before, "An unflagged or empty heal must not use RNG"
    return True


def scenario_damage_based_heals_never_crit() -> bool:
    # Drain Life and Fury of Azzinoth heal for exactly the damage dealt.
    for class_id, action, weapon in (
        ("warlock", "drain_life", None), ("warrior", "fury_of_azzinoth", "twin_blades_azzinoth"),
    ):
        healed = []
        for crit in (0, 100):
            match, caster = _caster(action, crit, class_id=class_id, weapon=weapon)
            caster.res.rage = 100 if class_id == "warrior" else 0
            _, enemy = _player_states(match)
            hp = enemy.res.hp
            with _healing_results(die=2) as results:
                submit_turn(match, action, _DEF_PASS)
            dealt = hp - enemy.res.hp
            assert [(r["requested_healing"], r["critical"]) for _, r in results] == [(dealt, False)] and dealt > 0, (
                f"{action} at {crit}% crit dealt {dealt}: {results}"
            )
            lines = "\n".join(_turn_lines(match, 1))
            assert ("Critical hit!" in lines) is (crit == 100) and "Critical heal!" not in lines, lines
            healed.append(dealt)
        assert healed[1] > healed[0], f"{action}: a critical hit should still raise the heal through its damage"

    # DoTs never crit, so their heals are the same at any crit chance.
    for action in ("vampiric_touch", "devouring_plague"):
        ticks = []
        for crit in (0, 100):
            match, _ = _caster(action, crit)
            _, enemy = _player_states(match)
            submit_turn(match, action, _DEF_PASS)
            hp = enemy.res.hp
            with _healing_results(die=2) as results:
                submit_turn(match, _DEF_PASS, _DEF_PASS)
            [(_, result)] = results
            pct = effects.EFFECT_TEMPLATES[ABILITIES[action]["dot"]["id"]]["lifesteal_pct"]
            assert result["requested_healing"] == int((hp - enemy.res.hp) * pct) > 0, action
            assert result["critical"] is False, action
            ticks.append(result["requested_healing"])
        assert ticks[0] == ticks[1], action

    # Lightning Breath is pet-produced: half of its damage, whatever the Hunter's crit.
    for crit in (0, 100):
        match, hunter = _caster("call_serpent", crit)
        _, enemy = _player_states(match)
        submit_turn(match, "call_serpent", _DEF_PASS)
        hunter.pending_pet_command = "special"
        hp, own_hp = enemy.res.hp, hunter.res.hp
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        lines = _turn_lines(match, 2)
        assert any("breathes lightning" in line for line in lines), lines
        assert hunter.res.hp - own_hp == (hp - enemy.res.hp) // 2 > 0, lines
        assert not any("Critical heal!" in line for line in lines), lines
    return True


def scenario_heals_that_do_not_land_roll_no_crit() -> bool:
    # Hit chance, damage crit, heal crit. Armor leaves at least 1 damage, and immunity none.
    for armor, immune, rolls, heals in ((0, False, 3, 1), (10 ** 9, False, 3, 1), (0, True, 2, 0)):
        match, _ = _caster("victory_rush", 0)
        _, enemy = _player_states(match)
        enemy.stats["def"] = armor
        if immune:
            effects.apply_effect_by_id(enemy, "divine_shield", overrides={"duration": 2})
        rng = _CountingRandom(77)
        with _healing_results(die=2) as results, patch.object(resolver, "rng_for", lambda *_: rng):
            submit_turn(match, "victory_rush", _DEF_PASS)
        assert (rng.percent_rolls, len(results)) == (rolls, heals), "Victory Rush only rolls a heal that lands"

    match, druid = _caster("wild_growth", 100)
    effects.apply_effect_by_id(druid, "cyclone", overrides={"duration": 1})
    rng, log = _CountingRandom(77), []
    # A Cyclone denies the cast first, so reach the handler's own guard directly.
    resolver.SPECIAL_ABILITY_HANDLERS["wild_growth"](SimpleNamespace(
        actor=druid, ability=ABILITIES["wild_growth"], ability_id="wild_growth", rng=rng, log_parts=log,
        set_cooldown=lambda *_: None,
    ))
    assert rng.percent_rolls == 0 and log == ["Wild Growth heals 0 HP."], log
    return True


def _percentage_requests(class_id, action, weapon, turns, *, hp_max=None, raise_to=None, rage=0):
    """Requested heal of each turn, optionally raising max HP after the first one."""
    match, caster = _caster(action, 0, class_id=class_id, weapon=weapon)
    if hp_max:
        caster.res.hp_max = hp_max
    if rage:
        caster.res.rage = rage
    with _healing_results() as results:
        submit_turn(match, action, _DEF_PASS)
        if raise_to:
            caster.res.hp_max = raise_to
        for _ in range(turns - 1):
            submit_turn(match, _DEF_PASS, _DEF_PASS)
    return [result["requested_healing"] for _, result in results]


def scenario_percentage_heals_match_class_max_hp_and_grow() -> bool:
    cases = [
        ("mage", "iceblock", None, 10, 17),
        ("rogue", "vanish", None, 15, 24),
        *((class_id, _DEF_PASS, "spirit_light_sword", 3, 5) for class_id in CLASSES),
        *((class_id, _DEF_PASS, "staff_of_immortality", 4, 6) for class_id in CLASSES),
    ]
    for class_id, action, weapon, today, larger in cases:
        label = f"{class_id} {weapon or action}"
        assert _percentage_requests(class_id, action, weapon, 3) == [today] * 3, f"{label}: must heal as before"
        assert _percentage_requests(class_id, action, weapon, 3, hp_max=150) == [larger] * 3, f"{label}: 150 max HP"
        assert _percentage_requests(class_id, action, weapon, 3, raise_to=150) == [today, larger, larger], (
            f"{label}: must read max HP when each heal lands"
        )

    assert _percentage_requests("warlock", "healthstone", None, 1) == [25]
    assert _percentage_requests("warlock", "healthstone", None, 1, hp_max=150) == [38]
    return True


def scenario_frenzied_regeneration_keeps_fractions_between_ticks() -> bool:
    # Rage: requested heal of each turn. The running total is rounded, not each tick.
    for hp_max, expected in {
        95: {1: [0, 0, 1, 0], 2: [0, 1, 0, 1], 3: [1, 0, 1, 1], 7: [2, 1, 2, 2],
             15: [4, 3, 4, 3], 43: [10, 10, 11, 10], 50: [12, 12, 12, 12], 80: [12, 12, 12, 12]},
        100: {1: [0, 1, 0, 0], 2: [1, 0, 1, 0], 3: [1, 1, 0, 1], 7: [2, 2, 1, 2],
              15: [4, 4, 3, 4], 43: [11, 11, 10, 11], 50: [13, 12, 13, 12], 80: [13, 12, 13, 12]},
        150: {1: [0, 1, 0, 1], 2: [1, 1, 0, 1], 3: [1, 1, 1, 2], 7: [3, 2, 3, 3],
              15: [6, 5, 6, 6], 43: [16, 16, 16, 17], 50: [19, 19, 18, 19], 80: [19, 19, 18, 19]},
    }.items():
        for rage, heals in expected.items():
            # Two more turns than the effect lasts: it must end after its fourth tick.
            match, druid = _caster("frenzied_regeneration", 0)
            druid.res.rage, druid.res.hp_max, druid.res.hp = rage, hp_max, 1
            ticks = []
            for turn in range(6):
                before = druid.res.hp
                with _healing_results() as results:
                    submit_turn(match, _DEF_PASS if turn else "frenzied_regeneration", _DEF_PASS)
                ticks.append(sum(result["requested_healing"] for _, result in results))
                gained = min(hp_max - before, ticks[-1])
                assert druid.res.hp - before == gained, f"{rage} Rage, {hp_max} max HP, turn {turn + 1}"
            assert ticks == heals + [0, 0], f"{rage} Rage at {hp_max} max HP: {ticks}"
            spent = min(rage, 50)
            assert sum(ticks) == (spent * hp_max + 50) // 100, "The total must be 1% of max HP per Rage, up to 50"
            assert druid.res.rage == rage - spent and "frenzied_regeneration" in druid.cooldowns
            totals = match.combat_totals[druid.sid]
            assert (totals["healing"], totals["overhealing"]) == (druid.res.hp - 1, sum(ticks) - druid.res.hp + 1)

    # The fraction carries over when max HP changes: 10.75, then 16.125 per tick.
    assert _percentage_requests("druid", "frenzied_regeneration", None, 4, rage=43, raise_to=150) == [11, 16, 16, 16]

    # Mindgames twists the same amounts.
    match, druid = _caster("frenzied_regeneration", 0, enemy="priest")
    druid.res.rage, druid.res.hp = 7, 50
    effects.apply_effect_by_id(druid, "mindgames", overrides={"source_sid": match.players[1], "duration": 9})
    with _healing_results() as results:
        for turn in range(4):
            submit_turn(match, _DEF_PASS if turn else "frenzied_regeneration", _DEF_PASS)
    assert [(r["twisted_hp_damage"], r["healing_gained"]) for _, r in results] == [(2, 0), (2, 0), (1, 0), (2, 0)]
    assert druid.res.hp == 43
    return True


def scenario_critical_heal_caps_mindgames_and_clarity() -> bool:
    # Near full HP the log shows the actual gain. The rest is overhealing.
    match, paladin = _caster("holy_light", 100)
    paladin.res.hp = paladin.res.hp_max - 5
    with _healing_results(die=2) as results:
        submit_turn(match, "holy_light", _DEF_PASS)
    result = results[0][1]
    assert (result["healing_gained"], result["overhealing"], result["critical"]) == (5, 19, True), result
    assert any("Critical heal! Holy Light restores 5 HP." in line for line in _turn_lines(match, 1))
    totals = match.combat_totals[paladin.sid]
    assert (totals["healing"], totals["overhealing"]) == (5, 19), totals

    # Mindgames turns the full critical amount into Shadow damage.
    for ability_id, (class_id, weapon, _, critical, heals) in _CRITICAL_HEALS.items():
        match, caster = _caster(ability_id, 100, class_id=class_id, weapon=weapon, enemy="priest")
        caster.res.hp = caster.res.hp_max
        effects.apply_effect_by_id(caster, "mindgames", overrides={"source_sid": match.players[1]})
        with _healing_results(die=2) as results:
            submit_turn(match, ability_id, _DEF_PASS)
        assert [(r["critical"], r["twisted_hp_damage"], r["healing_gained"]) for _, r in results] == (
            [(True, critical, 0)] * heals), f"{ability_id}: {results}"
        log = "\n".join(_turn_lines(match, match.turn))
        assert log.count(f"Critical heal! Mindgames twists {critical} healing from ") == heals, log

    # Crit comes before Clarity of Mind: 15 -> 22 -> 30. The other way gives 31.
    match, priest = _caster("flash_heal", 100)
    effects.apply_effect_by_id(priest, "clarity_of_mind")
    with _healing_results(die=5) as results:
        submit_turn(match, "flash_heal", _DEF_PASS)
    assert results[0][1]["requested_healing"] == 30, results
    return True


def scenario_self_heals_ignore_enemy_protection() -> bool:
    self_heals = ("flash_heal", "penance_self", "holy_light", "lay_on_hands", "wild_growth", "regrowth",
                  "rejuvenation", "frenzied_regeneration", "healing_stream", "healthstone", "kill_command")
    protections = ("stealth", "blink", "demonic_gateway", "teleport", "disengage", "aspect_of_turtle", "evasion",
                   "unending_resolve", "cloak_of_shadows", "divine_shield", "iceblock", "cyclone")

    def cast(ability_id, protection=None, clarity=False):
        match, caster = _caster(ability_id, 0)
        _, enemy = _player_states(match)
        if protection:
            effects.apply_effect_by_id(enemy, protection, overrides={"duration": 3})
        if clarity:
            effects.apply_effect_by_id(caster, "clarity_of_mind")
        turn = match.turn + 1
        with _healing_results() as results:
            submit_turn(match, ability_id, _DEF_PASS)
        line = next(line for line in _turn_lines(match, turn) if f"to cast {ABILITIES[ability_id]['name']}." in line)
        return line, caster.res.hp, [result["requested_healing"] for _, result in results]

    for ability_id in self_heals:
        unprotected = cast(ability_id)
        assert unprotected[2], f"{ability_id} must heal"
        for protection in protections:
            assert cast(ability_id, protection) == unprotected, f"{ability_id} must ignore the enemy's {protection}"

    # Clarity of Mind is spent on the heal, not lost to a dodge.
    boosted = cast("flash_heal", "teleport", clarity=True)
    assert boosted == cast("flash_heal", clarity=True)
    assert boosted[2][0] > cast("flash_heal")[2][0]

    # A heal that comes from hitting the enemy still misses with the hit.
    for ability_id in ("victory_rush", "drain_life"):
        line, hp, results = cast(ability_id, "teleport")
        assert "Miss" in line and hp == 40 and not results, ability_id
    return True


def scenario_healing_docs_match_data() -> bool:
    text = _detect_duel_html_path().read_text(encoding="utf-8")
    regen = effects.EFFECT_TEMPLATES["iceblock"]["regen"]
    vanish = ABILITIES["vanish"]["self_effects"][0]["overrides"]["regen"]
    for expected, count in (
        (f"Restores {regen['hp_pct']}% of max HP and {regen['mp']} Mana each turn", 1),
        (f"restoring {vanish['hp_pct']}% of max HP and {vanish['energy']} Energy each turn", 1),
        (f"Heals the warlock for {ABILITIES['healthstone']['heal_hp_pct']}% of max HP.", 1),
        ("Consumes up to 50 Rage and heals over 4 turns, for a total of 1% of max HP per Rage", 1),
        ("critical heals restore 150% HP", 1),
        *((f"Heal {ITEMS[item]['passive']['hp_pct']}% of max HP every turn", 2)
          for item in ("spirit_light_sword", "staff_of_immortality")),
    ):
        assert text.count(expected) == count, f"duel.html should say {expected!r} {count} time(s)"
    return True
