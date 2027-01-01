"""The Death Knight: fifteen abilities, three diseases, three pets and how they meet the rest of the game."""
from __future__ import annotations

from contextlib import contextmanager
from html import unescape
import re
from unittest.mock import patch

from harness import (
    ABILITIES,
    CLASSES,
    PETS,
    PET_AI,
    SOCKETS,
    _detect_duel_html_path,
    _player_states,
    _turn_lines,
    effects,
    make_match,
    resolver,
    submit_turn,
)
from games.duel.content.items import ITEMS
from games.duel.engine.combat_log import participant_ref
from .helpers import _add_pet, _guard_with_boar
from .test_bounded_combat_log import _bar_cues


PASS = "pass_turn"
SEATS = (1, -1)
DISEASES = ("frost_fever", "blood_plague")
# cost, cooldown, school, subschool, Attack multiplier, die
TABLE = {
    "howling_blast": (0, 3, "magical", "frost", 0.5, "d4"),
    "blood_boil": (0, 5, "magical", "shadow", 0.4, "d4"),
    "runic_strike": (15, 0, "physical", None, 1.3, "d6"),
    "asphyxiate": (0, 10, "magical", "shadow", None, None),
    "icebound_fortitude": (0, 18, None, None, None, None),
    "raise_dead": (0, 10, None, None, None, None),
    "dark_transformation": (10, 15, None, None, None, None),
    "apocalypse": (0, 15, "magical", "shadow", 0.3, "d6"),
    "death_coil": (10, 0, "magical", "shadow", 0.9, "d4"),
    "death_strike": (5, 4, "physical", None, 0.5, "d6"),
    "summon_gargoyle": (60, 40, None, None, None, None),
    "sacrificial_pact": (0, 15, "magical", "shadow", 0.7, "d4"),
    "dark_simulacrum": (10, 30, None, None, None, None),
    "lichborne": (0, 30, None, None, None, None),
    "empower_rune_weapon": (0, 15, None, None, None, None),
}
NEEDS_GHOUL = ("dark_transformation", "sacrificial_pact")
# With 11 Attack, no Defense and every die showing 2.
HIT = {"howling_blast": 7, "blood_boil": 6, "runic_strike": 16, "apocalypse": 5, "death_coil": 11, "death_strike": 7,
       "sacrificial_pact": 9}
TICK = {"frost_fever": 3, "blood_plague": 4}


@contextmanager
def _fixed_rolls(*, chance: int = 100):
    """Every die shows 2, and every attack hits, or misses with ``chance=0``."""
    with (
        patch.object(resolver, "roll", lambda _die, _rng: 2),
        patch.object(PET_AI, "roll", lambda _die, _rng: 2),
        patch.object(resolver, "hit_chance", lambda *_: chance),
        patch.object(PET_AI, "hit_chance", lambda *_: chance),
        patch.dict(PETS["ghoul"], special_chance=-1),
        patch.dict(PETS["monstrosity"], special_chance=-1),
    ):
        yield


def _duel(seat: int, opponent: str = "mage", items=None, *, power: int = 100):
    """A duel with the Death Knight as player 1 (seat 1) or player 2 (seat -1)."""
    match = make_match(*("death_knight", opponent)[::seat], *(items, None)[::seat])
    knight, enemy = _player_states(match)[::seat]
    for player in (knight, enemy):
        player.stats.update(crit=0, **{"def": 0})
        player.res.hp = player.res.hp_max = 500
    knight.res.runic_power = power
    effects.remove_stealth(enemy)

    def turn(action: str, other: str = PASS) -> list[str]:
        submit_turn(match, *(action, other)[::seat])
        # A pass says nothing, and in the first seat it would come before the cast.
        return [line for line in _turn_lines(match, match.turn) if "Passes the turn." not in line]

    return match, knight, enemy, turn


def _names(knight, enemy) -> tuple[str, str]:
    return participant_ref(knight.sid), participant_ref(enemy.sid)


def _ready(knight, *ability_ids: str) -> None:
    for ability_id in ability_ids:
        knight.cooldowns.pop(ability_id, None)


def _infect(knight, target, *, frost: int = 4, blood: int = 5) -> None:
    for effect_id, turns in zip(DISEASES, (frost, blood)):
        effects.apply_effect_by_id(target, effect_id, overrides={
            "duration": turns, "tick_damage": TICK[effect_id], "source_sid": knight.sid})


def scenario_death_knight_class_data_and_runic_power() -> None:
    data = CLASSES["death_knight"]
    assert data["name"] == "Death Knight" and data["color"] == "#C41E3A"
    assert data["base_stats"] == {"atk": 11, "int": 4, "def": 8, "crit": 5, "acc": 92, "eva": 0, "spirit": 0}
    assert max(CLASSES, key=lambda key: CLASSES[key]["doc_order"]) == "death_knight" == list(CLASSES)[-1]
    match = make_match("death_knight", "mage")
    knight, _ = _player_states(match)
    assert (knight.res.hp, knight.res.hp_max, knight.res.mp_max, knight.res.energy_max, knight.res.rage_max) == (110, 110, 0, 0, 0)
    knight.res.runic_power = 40
    for _ in range(3):
        submit_turn(match, PASS, PASS)
    assert knight.res.runic_power == 40, "Runic Power never fills or drains by itself"
    snap = SOCKETS.snapshot_for(match, knight.sid)
    assert snap["you_class"] == "Death Knight (YOU)" and snap["you_class_id"] == "death_knight"
    assert snap["you_resource"] == {"id": "runic_power", "label": "Runic Power", "color": "var(--runic-cyan)"}
    assert (snap["you"]["runic_power"], snap["you"]["runic_power_max"]) == (40, 100)
    # The maximum holds.
    knight.res.runic_power = 95
    submit_turn(match, "howling_blast", PASS)
    assert knight.res.runic_power <= 100


def scenario_death_knight_ability_table() -> None:
    """Cost, cooldown, school and formula of every ability, and its refusals, in both seats."""
    assert [key for key, ability in ABILITIES.items() if "death_knight" in ability.get("classes", ())] == list(TABLE)
    for ability_id, (cost, cooldown, school, subschool, scale, die) in TABLE.items():
        ability = ABILITIES[ability_id]
        name = ability["name"]
        assert (ability.get("cost"), ability["cooldown"]) == ({"runic_power": cost}, cooldown), ability_id
        real_school = ability.get("school") or ability.get("damage_type")
        assert (real_school and effects.normalize_school(real_school)) == school, ability_id
        assert ability.get("subschool") == subschool, ability_id
        assert ability.get("scaling") == (scale and {"atk": scale}), ability_id
        assert (ability.get("dice") or {}).get("type") == die, ability_id
        with _fixed_rolls():
            for seat in SEATS:
                match, knight, enemy, turn = _duel(seat)
                me, _ = _names(knight, enemy)
                if ability_id in NEEDS_GHOUL:
                    _add_pet(knight, "ghoul", "ghoul")
                hp = enemy.res.hp
                knight.res.runic_power = cost
                assert resolver.action_submission_error(knight, enemy, ability_id) is None, ability_id
                lines = turn(ability_id)
                end = {"sacrificial_pact": ", sacrificing their Ghoul!",
                       "dark_simulacrum": ", but there is nothing to steal."}.get(ability_id, ".")
                assert lines[0].startswith(f"{me} uses their bare hands to cast {name}{end}"), lines
                if ability_id in HIT:
                    expected = HIT[ability_id]
                    assert f"Deals {expected} {(subschool or school).title()} damage." in lines[0], lines
                    ticks = {"howling_blast": 3, "blood_boil": 4}.get(ability_id, 0)
                    assert hp - enemy.res.hp == expected + ticks, (ability_id, lines)
                gain = {"howling_blast": 15, "blood_boil": 6, "apocalypse": 5, "empower_rune_weapon": 30}.get(ability_id, 0)
                assert knight.res.runic_power == gain, (ability_id, knight.res.runic_power)

                # The cooldown counts the way every other class's does.
                knight.res.runic_power = 100
                knight.pets.clear()
                if ability_id in NEEDS_GHOUL:
                    _add_pet(knight, "ghoul", "ghoul")
                for _ in range(cooldown - 1):
                    assert "cooldown" in resolver.action_submission_error(knight, enemy, ability_id), ability_id
                    turn(PASS)
                assert resolver.action_submission_error(knight, enemy, ability_id) is None, ability_id

                if cost:
                    match, knight, enemy, turn = _duel(seat, power=cost - 1)
                    _add_pet(knight, "ghoul", "ghoul")
                    assert resolver.action_submission_error(knight, enemy, ability_id) == f"Not enough Runic Power to use {name}."
                    lines = turn(ability_id)
                    assert lines[0] == f"{me} tried to use {name} but didn't have enough runic power", lines
                    assert knight.res.runic_power == cost - 1 and not knight.cooldowns.get(ability_id)
        # Nobody else can cast it.
        match = make_match("warrior", "mage")
        assert resolver.action_submission_error(*_player_states(match), ability_id) == f"Your class cannot use {name}."


def scenario_death_knight_critical_hits_and_misses() -> None:
    for seat in SEATS:
        for ability_id, damage in HIT.items():
            with _fixed_rolls():
                _, knight, enemy, turn = _duel(seat)
                knight.stats["crit"] = 100
                if ability_id in NEEDS_GHOUL:
                    _add_pet(knight, "ghoul", "ghoul")
                line = turn(ability_id)[0]
                assert "Critical" in line and f"Deals {int(damage * 1.5)} " in line, line
            if ability_id == "sacrificial_pact":
                continue  # Its heal comes even when it misses, see its own scenario.
            with _fixed_rolls(chance=0):
                _, knight, enemy, turn = _duel(seat, power=30)
                _infect(knight, enemy, frost=4, blood=5)
                knight.res.hp, knight.last_two_turns_damage = 100, (50, 50)
                lines = turn(ability_id)
                if ability_id == "blood_boil":
                    assert "Infects enemies with Blood Plague." in lines[0], lines
                    assert effects.get_effect(enemy, "blood_plague")["duration"] == 5
                    continue
                assert "Miss!" in lines[0], lines
                assert knight.res.hp == 100 and knight.res.runic_power == 30 - TABLE[ability_id][0]
                assert [effects.get_effect(enemy, key)["duration"] for key in DISEASES] == [3, 4], lines
                assert not any("nfects" in line or "bursting" in line or "breaks out" in line for line in lines), lines


def scenario_diseases_tick_refresh_and_never_stack() -> None:
    for seat in SEATS:
        for ability_id, effect_id in (("howling_blast", "frost_fever"), ("blood_boil", "blood_plague")):
            with _fixed_rolls():
                match, knight, enemy, turn = _duel(seat, power=0)
                me, them = _names(knight, enemy)
                name = effects.EFFECT_TEMPLATES[effect_id]["name"]
                school = effects.EFFECT_TEMPLATES[effect_id]["subschool"].title()
                tick = f"{them} suffers {TICK[effect_id]} {school} damage from {name}."
                infects = f" Infects {'enemies' if ability_id == 'blood_boil' else 'the enemy'} with {name}."
                lines = turn(ability_id)
                assert lines[0].startswith(me) and lines[0].endswith(f" damage.{infects}"), lines
                assert lines.count(tick) == 1 and sum("nfects" in line for line in lines) == 1, lines
                power = knight.res.runic_power
                for _ in range(2):
                    assert turn(PASS).count(tick) == 1
                assert effects.get_effect(enemy, effect_id)["duration"] == 3
                # A recast starts again at 6 turns with a new roll, and says the same.
                _ready(knight, ability_id)
                with patch.object(resolver, "roll", lambda _die, _rng: 1):
                    lines = turn(ability_id)
                assert lines[0].endswith(infects) and sum(effect["id"] == effect_id for effect in enemy.effects) == 1
                fresh = effects.get_effect(enemy, effect_id)
                assert (fresh["duration"], fresh["tick_damage"]) == (5, TICK[effect_id] - 1)
                ticks = sum(any(f"from {name}." in line for line in turn(PASS)) for _ in range(8))
                assert ticks == 5 and not effects.has_effect(enemy, effect_id)
                hit = 15 if ability_id == "howling_blast" else 5
                assert knight.res.runic_power == power + hit, "ticks give no Runic Power"


def scenario_diseases_have_their_own_type() -> None:
    for seat in SEATS:
        for class_id, spell, cleansed in (
            ("mage", "iceblock", True), ("rogue", "cloak", True),
            ("paladin", "divine_shield", True), ("priest", "mass_dispel", False),
        ):
            with _fixed_rolls():
                _, knight, enemy, turn = _duel(seat, class_id)
                _infect(knight, enemy)
                panel = effects.build_effect_panel_payload(enemy)
                assert [(row["name"], row["duration"], row["description"]) for row in panel["debuffs_disease"]] == [
                    ("Blood Plague", 5, "Deals Shadow damage each turn. Can't be removed by Mass Dispel."),
                    ("Frost Fever", 4, "Deals Frost damage each turn. Can't be removed by Mass Dispel."),
                ]
                assert not panel["debuffs_magical"]
                turn(PASS, spell)
                assert [effects.has_effect(enemy, key) for key in DISEASES] == [not cleansed] * 2, spell


def scenario_blood_boil_infects_everyone_it_hits() -> None:
    with _fixed_rolls():
        for seat in SEATS:
            match, knight, enemy, turn = _duel(seat, "warlock", power=0)
            me, them = _names(knight, enemy)
            for key, template in (("a", "frostsaber"), ("b", "mana_tide_totem"), ("c", "imp"), ("d", "imp")):
                _add_pet(enemy, key, template)
                pet = enemy.pets[key]
                pet.hp = pet.hp_max = 60
                pet.stats["def"] = 0
                pet.action_consumed = True
            enemy.pets["d"].hp = 3  # Dies from the hit, so there is nothing left to infect.
            effects.add_absorb(enemy, 4, source_name="Test shield")
            lines = turn("blood_boil")
            # One sentence on the cast covers everyone in the area.
            assert lines[0].startswith(me) and lines[0].endswith(" Infects enemies with Blood Plague."), lines
            assert sum("nfects" in line for line in lines) == 1, lines
            # Shield consumption counts, overkill on the last Imp does not.
            dealt = 6 * 4 + 3
            assert knight.res.runic_power == dealt, (knight.res.runic_power, lines)
            assert _bar_cues(match, knight.sid, "you")[-1][1]["runic_power"] == dealt
            for pet in enemy.pets.values():
                assert effects.has_effect(pet, "blood_plague")
            turn(PASS)
            assert knight.res.runic_power == dealt, "the disease's ticks give nothing"

            # A champion who dodged isn't infected, so the sentence names the pets that were.
            _, knight, enemy, turn = _duel(seat, "warlock", power=0)
            _, them = _names(knight, enemy)
            effects.apply_effect_by_id(enemy, "blink", overrides={"duration": 2})
            for key in ("a", "b"):
                _add_pet(enemy, key, "imp")
                enemy.pets[key].hp = enemy.pets[key].hp_max = 60
                enemy.pets[key].action_consumed = True
            lines = turn("blood_boil")
            assert lines[0].endswith(f" Infects {them}'s Imp (imp1), {them}'s Imp (imp2) with Blood Plague."), lines
            assert not effects.has_effect(enemy, "blood_plague")


def scenario_weapon_proc_stays_with_blood_boil() -> None:
    """The proc and the drain each follow their own cast, whoever is player 1."""
    for seat in SEATS:
        with _fixed_rolls(), patch.dict(ITEMS["thunderfury"]["passive"][0], chance=1.0):
            _, knight, enemy, turn = _duel(seat, "warlock", {"weapon": "thunderfury"}, power=0)
            me, them = _names(knight, enemy)
            enemy.res.hp -= 50
            lines = turn("blood_boil", "drain_life")
            boil = next(i for i, line in enumerate(lines) if "cast Blood Boil." in line)
            drain = next(i for i, line in enumerate(lines) if "cast Drain Life." in line)
            assert (boil, drain) == (0, 2) and lines[boil].startswith(me), lines
            assert lines[boil].endswith(" Infects enemies with Blood Plague."), lines
            assert "blasts the target with lightning" in lines[boil + 1], lines
            assert lines[drain + 1].startswith(f"{them} drains "), lines


def scenario_asphyxiate_is_a_shadow_stun() -> None:
    with _fixed_rolls():
        for seat in SEATS:
            match, knight, enemy, turn = _duel(seat, "warrior")
            me, them = _names(knight, enemy)
            lines = turn("asphyxiate", "overpower")
            assert lines[0] == f"{me} uses their bare hands to cast Asphyxiate. chokes the enemy with shadow.", lines
            assert f"{them} tries to use Overpower but is stunned and cannot act." in lines
            row, = effects.build_effect_panel_payload(enemy)["debuffs_magical"]
            assert (row["name"], row["description"]) == ("Asphyxiate", "Stunned and cannot act.")
            status, = [effect for effect in SOCKETS.snapshot_for(match, knight.sid)["enemy_effects"] if effect["id"] == "stunned"]
            assert status["display"]["label"] == "Stunned"
            assert any("Overpower but is stunned" in line for line in turn(PASS, "overpower"))
            assert any("cast Overpower." in line for line in turn(PASS, "overpower")), "it holds for 2 turns"

            _, knight, enemy, turn = _duel(seat, "rogue")
            lines = turn("asphyxiate", "cloak")
            assert any("cast Asphyxiate. Immune due to Cloak of Shadows!" in line for line in lines), lines
            assert not effects.has_effect(enemy, "stunned")


def scenario_icebound_fortitude_beats_stuns_only() -> None:
    with _fixed_rolls():
        for seat in SEATS:
            # Out of a running stun, and against one cast on the same turn.
            for stunned, class_id, spell in ((True, "mage", PASS), (False, "paladin", "hammer_of_justice"),
                                             (False, "rogue", "kidney_shot"), (True, "paladin", "hammer_of_justice")):
                match, knight, enemy, turn = _duel(seat, class_id)
                me, _ = _names(knight, enemy)
                if stunned:
                    effects.apply_effect_by_id(knight, "stunned", overrides={"duration": 3})
                lines = turn("icebound_fortitude", spell)
                assert any(line.startswith(f"{me} uses their bare hands to cast Icebound Fortitude. freezes their blood.")
                           for line in lines), lines
                assert not effects.has_effect(knight, "stunned"), lines
                row, = effects.build_effect_panel_payload(knight)["buffs_physical"]
                assert (row["name"], row["duration"], row["description"]) == (
                    "Icebound Fortitude", 2, "Reduces all damage taken by 20%. Immune to stuns.")
                assert not SOCKETS.snapshot_for(match, knight.sid)["you_effects"]
            for class_id, spell, form in (("warlock", "fear", None), ("mage", "ring_of_ice", None), ("druid", "cyclone", "moonkin_form")):
                for running in (False, True):
                    _, knight, enemy, turn = _duel(seat, class_id)
                    if form:
                        effects.apply_form(enemy, form)
                    lines = turn(*((PASS, spell) if running else ("icebound_fortitude", spell)))
                    if running:
                        lines = turn("icebound_fortitude")
                    assert not effects.has_effect(knight, "icebound_fortitude"), (spell, lines)
                    assert any("tries to use Icebound Fortitude but" in line for line in lines), lines

            # Mass Dispel leaves it. It covers physical and magical hits and ticks for 3 turns.
            _, knight, enemy, turn = _duel(seat, "priest")
            effects.apply_effect_by_id(knight, "corruption", overrides={"duration": 9, "tick_damage": 50, "source_sid": enemy.sid})
            turn("icebound_fortitude", "mass_dispel")
            assert effects.has_effect(knight, "icebound_fortitude")
            taken = []
            for _ in range(4):
                hp = knight.res.hp
                turn(PASS)
                taken.append(hp - knight.res.hp)
            assert taken == [40, 40, 50, 50], taken
            for spell, full in (("basic_attack", None), ("mind_blast", None)):
                hits = []
                for shielded in (False, True):
                    _, knight, enemy, turn = _duel(seat, "priest")
                    enemy.stats.update(atk=100, int=100)
                    if shielded:
                        effects.apply_effect_by_id(knight, "icebound_fortitude")
                    turn(PASS, spell)
                    hits.append(500 - knight.res.hp)
                assert hits[1] == int(hits[0] * 0.8) > 0, (spell, hits)


def scenario_lichborne_beats_fears_only() -> None:
    with _fixed_rolls():
        for seat in SEATS:
            # Out of a running fear, and against one cast on the same turn.
            for feared, class_id, spell in ((True, "mage", PASS), (False, "warlock", "fear"),
                                            (False, "priest", "psychic_scream"), (True, "warlock", "fear")):
                match, knight, enemy, turn = _duel(seat, class_id)
                me, _ = _names(knight, enemy)
                if feared:
                    effects.apply_effect_by_id(knight, "feared", overrides={"duration": 3})
                assert SOCKETS.snapshot_for(match, knight.sid)["you_entity_type"] == "humanoid"
                lines = turn("lichborne", spell)
                assert any(line.startswith(f"{me} uses their bare hands to cast Lichborne. transforms into an undead creature.")
                           for line in lines), lines
                assert not effects.has_effect(knight, "feared"), lines
                assert spell == PASS or any("Immune due to Lichborne!" in line for line in lines), lines
                row, = effects.build_effect_panel_payload(knight)["buffs_physical"]
                assert (row["name"], row["duration"], row["description"]) == (
                    "Lichborne", 1, "Undead. Immune to fear. Heals for half of the damage dealt to HP each turn.")
                # Both players see the new creature type, and it ends with the effect.
                for viewer, side in ((knight, "you"), (enemy, "enemy")):
                    snapshot = SOCKETS.snapshot_for(match, viewer.sid)
                    assert snapshot[f"{side}_entity_type"] == "undead"
                    assert snapshot[f"{side}_champion_mouseover"]["entity_type"] == "undead"
                    status, = snapshot[f"{side}_effects"]
                    assert (status["display"]["label"], status["source_class_id"]) == ("Undead", "death_knight")
                    # The status appears with the cast line. Every form has the same priority.
                    assert any(cue["side"] == side and any(fx["id"] == "lichborne" for fx in cue["effects"])
                               for cues in snapshot["log_status"].values() for cue in cues), snapshot["log_status"]
                    assert status["display"]["priority"] == effects.EFFECT_TEMPLATES["bear_form"]["display"]["priority"]
                assert resolver.is_entity_type(knight, "undead")
                enemy.cooldowns.clear()
                lines = turn("howling_blast", spell)
                assert enemy.res.hp < 500 and not effects.has_effect(knight, "lichborne"), lines
                assert resolver.is_entity_type(knight, "humanoid")
                enemy.cooldowns.clear()
                if spell != PASS:
                    turn(PASS, spell)
                    assert effects.has_effect(knight, "feared"), "the immunity is over"
            for class_id, spell, form in (("paladin", "hammer_of_justice", None), ("rogue", "kidney_shot", None),
                                          ("mage", "ring_of_ice", None), ("druid", "cyclone", "moonkin_form")):
                for running in (False, True):
                    _, knight, enemy, turn = _duel(seat, class_id)
                    if form:
                        effects.apply_form(enemy, form)
                    if running:
                        turn(PASS, spell)
                    lines = turn("lichborne", PASS if running else spell)
                    assert any("tries to use Lichborne but" in line for line in lines), (spell, running, lines)
                    assert not effects.has_effect(knight, "lichborne") and "lichborne" not in knight.cooldowns


def scenario_lichborne_heals_for_half_of_the_damage_dealt() -> None:
    def heal(knight, lines):
        amounts = [int(n) for n in re.findall(
            rf"{participant_ref(knight.sid)} recovers (\d+) HP[^ ]* from Lichborne\.", "\n".join(lines))]
        assert len(amounts) <= 1, lines
        return sum(amounts)

    with _fixed_rolls():
        for seat in SEATS:
            # Diseases tick on the turn it is cast. 3 + 4 damage heals 3, once.
            match, knight, enemy, turn = _duel(seat)
            knight.res.hp = 100
            _infect(knight, enemy, frost=9, blood=9)
            lines = turn("lichborne")
            assert (enemy.res.hp, heal(knight, lines), knight.res.hp) == (493, 3, 103), lines
            assert match.combat_totals[knight.sid]["healing"] == 3
            # Then a hit and both diseases: 16 + 3 + 4. The turn after that heals nothing.
            lines = turn("runic_strike")
            assert (enemy.res.hp, heal(knight, lines), knight.res.hp) == (470, 11, 114), lines
            assert heal(knight, turn("runic_strike")) == 0 and knight.res.hp == 114

            # Pets of the enemy count, own pets and shields do not.
            _, knight, enemy, turn = _duel(seat, "hunter")
            knight.res.hp = 100
            effects.apply_effect_by_id(knight, "lichborne")
            _add_pet(knight, "ghoul", "ghoul")
            _add_pet(enemy, "companion", "frostsaber")
            pet = enemy.pets["companion"]
            pet.hp = pet.hp_max = 100
            pet.stats["def"] = 0
            lines = turn("blood_boil")
            ghoul_hit = int(re.search(r"Ghoul melees the target for (\d+)", "\n".join(lines))[1])
            dealt = 500 - enemy.res.hp - ghoul_hit + 100 - pet.hp
            assert dealt > 500 - enemy.res.hp - ghoul_hit > 0, lines
            assert heal(knight, lines) == dealt // 2, lines
            _, knight, enemy, turn = _duel(seat)
            knight.res.hp = 100
            effects.apply_effect_by_id(knight, "lichborne")
            effects.add_absorb(enemy, 6, source_name="Ice Barrier", effect_id="ice_barrier")
            assert heal(knight, turn("runic_strike")) == (500 - enemy.res.hp) // 2 == 5

            # It comes before the winner check. Cyclone stops it.
            match, knight, enemy, turn = _duel(seat)
            knight.res.hp = 1
            effects.apply_effect_by_id(knight, "lichborne")
            effects.apply_effect_by_id(knight, "corruption", overrides={"duration": 3, "tick_damage": 4, "source_sid": enemy.sid})
            lines = turn("runic_strike")
            assert knight.res.hp == 5 and match.phase == "combat", lines
            _, knight, enemy, turn = _duel(seat)
            knight.res.hp = 100
            _infect(knight, enemy)
            for effect_id in ("lichborne", "cyclone"):
                effects.apply_effect_by_id(knight, effect_id)
            lines = turn(PASS)
            assert (enemy.res.hp, heal(knight, lines), knight.res.hp) == (493, 0, 100), lines
            _, knight, enemy, turn = _duel(seat, "priest")
            # Under Mindgames the hits heal the enemy, so there is no damage to heal from.
            enemy.res.hp, enemy.stats["int"] = 400, 0
            effects.apply_effect_by_id(knight, "lichborne")
            lines = turn("runic_strike", "mindgames")
            assert (enemy.res.hp, heal(knight, lines), knight.res.hp) == (416, 0, 500), lines

            # Weapon effects at the end of the turn count too.
            _, knight, enemy, turn = _duel(seat, "mage", {"weapon": "shadowmourne"})
            for number in range(1, 6):
                knight.res.hp = 100
                effects.remove_effect(knight, "lichborne")
                effects.apply_effect_by_id(knight, "lichborne")
                hp = enemy.res.hp
                lines = turn(PASS)
                assert heal(knight, lines) == (hp - enemy.res.hp) // 2, lines
            assert hp > enemy.res.hp, "Chaos Bane fires on turn 5"

            # A pet counts for the HP it had left, also when a burst follows the hit that killed it.
            for hp_left, spell in ((1, "blood_boil"), (3, "blood_boil"), (1, "apocalypse"), (8, "apocalypse")):
                _, knight, enemy, turn = _duel(seat, "hunter")
                knight.res.hp = 100
                effects.apply_effect_by_id(knight, "lichborne")
                boar = _guard_with_boar(enemy)
                boar.hp, boar.stats["def"], boar.action_consumed = hp_left, 0, True
                _infect(knight, boar)
                lines = turn(spell)
                assert not enemy.pets, lines
                assert heal(knight, lines) == (500 - enemy.res.hp + hp_left) // 2, (spell, lines)


def scenario_stolen_death_knight_defenses_refresh_and_never_stack() -> None:
    """In a mirror match, a stolen Lichborne or Icebound Fortitude replaces the caster's own."""
    steal = "dark_simulacrum"
    with _fixed_rolls():
        for seat in SEATS:
            for ability_id in ("lichborne", "icebound_fortitude"):
                for refused in (False, True):
                    _, knight, enemy, turn = _duel(seat, "death_knight")
                    knight.res.hp = 100
                    _infect(knight, enemy, frost=9, blood=9)
                    turn(steal, ability_id)
                    assert effects.get_effect(knight, steal)["stolen_ability"] == ability_id
                    turn(ability_id)
                    own = effects.get_effect(knight, ability_id)["duration"]
                    if refused:
                        # A refused cast leaves the running copy as it was and keeps the stolen one.
                        effects.apply_effect_by_id(knight, "cyclone", overrides={"duration": 1})
                    lines = turn(steal)
                    copies = [fx["duration"] for fx in knight.effects if fx["id"] == ability_id]
                    if refused:
                        assert effects.has_effect(knight, steal), lines
                        assert copies == ([own - 1] if own > 1 else []), (ability_id, copies, lines)
                        continue
                    assert copies == [ABILITIES[ability_id]["self_effects"][0]["duration"] - 1], (ability_id, copies, lines)
                    if ability_id == "lichborne":
                        assert sum("HP" in line and "from Lichborne." in line for line in lines) == 1, lines
                    else:
                        assert effects.mitigate_damage(100, knight, "physical") == 80


def scenario_raise_dead_and_the_ghoul() -> None:
    with _fixed_rolls():
        for seat in SEATS:
            match, knight, enemy, turn = _duel(seat)
            me, them = _names(knight, enemy)
            lines = turn("raise_dead")
            assert lines[0] == f"{me} uses their bare hands to cast Raise Dead. raises a Ghoul from the grave.", lines
            assert f"{me}'s Ghoul melees the target for 6 Physical damage." in lines, lines
            ghoul, = knight.pets.values()
            assert (ghoul.hp, ghoul.hp_max, ghoul.entity_type, ghoul.duration) == (25, 25, "undead", None)
            assert ghoul.stats == {"atk": 4, "int": 0, "def": 4, "magic_resist": 0, "spirit": 0, "crit": 5, "acc": 98, "eva": 0}
            for _ in range(11):
                turn(PASS)
            assert list(knight.pets.values()) == [ghoul], "it stays until it dies"
            for form in ("ghoul", "monstrosity"):
                PET_AI.change_pet_template(ghoul, form)
                name = PETS[form]["name"]
                refusal = resolver.action_submission_error(knight, enemy, "raise_dead")
                assert refusal == f"Raise Dead cannot be used while {name} is alive.", refusal
                assert any(f"Raise Dead cannot be used while {name} is alive." in line for line in turn("raise_dead"))
            PET_AI.change_pet_template(ghoul, "ghoul")
            ghoul.hp = 0
            assert f"{me}'s Ghoul dies." in turn(PASS)
            turn("raise_dead")
            assert [pet.template_id for pet in knight.pets.values()] == ["ghoul"]


def scenario_virulent_slash_infects_without_damage() -> None:
    """The Ghoul's special. The disease is the Death Knight's: 11 Attack * 0.1 + 2 is 3 a turn."""
    slash = "Ghoul uses Virulent Slash. "
    assert PETS["ghoul"]["special_chance"] == 0.30
    with _fixed_rolls(), patch.dict(PETS["ghoul"], special_chance=1):
        for seat in SEATS:
            match, knight, enemy, turn = _duel(seat)
            me, them = _names(knight, enemy)
            _add_pet(knight, "ghoul", "ghoul")
            tick = f"{them} suffers 3 Shadow damage from Virulent Plague."
            for turns in range(1, 4):  # Each slash refreshes the one copy, and its first tick is at once.
                assert turn(PASS) == [f"{me}'s {slash}Infects the enemy with Virulent Plague.", tick]
                assert enemy.res.hp == 500 - 3 * turns
                assert [fx["duration"] for fx in enemy.effects if fx["id"] == "virulent_plague"] == [3]
            row, = effects.build_effect_panel_payload(enemy)["debuffs_disease"]
            assert (row["name"], row["duration"], row["description"]) == (
                "Virulent Plague", 3, "Deals Shadow damage each turn. Can't be removed by Mass Dispel."), row
            assert match.combat_totals[knight.sid]["damage"] == 9, "the ticks are the owner's damage"
            assert knight.damage_dealt_this_turn == 0
            knight.pets.clear()
            assert [turn(PASS) for _ in range(4)] == [[tick]] * 3 + [[]], "four ticks in all"

            # Like the other diseases, it heals through Lichborne and flips under Mindgames.
            _, knight, enemy, turn = _duel(seat)
            _add_pet(knight, "ghoul", "ghoul")
            knight.res.hp = enemy.res.hp = 100
            assert any("1 HP" in line and "Lichborne" in line for line in turn("lichborne")) and knight.res.hp == 101
            effects.apply_effect_by_id(knight, "mindgames", overrides={"duration": 1, "source_sid": enemy.sid})
            turn(PASS)
            assert enemy.res.hp == 100

            # The owner's damage bonus counts, as for a disease they cast themselves.
            _, knight, enemy, turn = _duel(seat, items={"armor": "challengers_chestplate"})
            knight.stats["atk"] = 80
            _add_pet(knight, "ghoul", "ghoul")
            turn(PASS)
            assert effects.challenger_resource_stance_mode(knight) == "might"
            multiplier = effects.damage_multiplier_from_passives(knight)
            assert multiplier > 1 and effects.get_effect(enemy, "virulent_plague")["tick_damage"] == int(10 * multiplier)

            # Dodges and magic immunity stop it. Physical immunity doesn't, because there is no damage to stop.
            for class_id, guard, result in (
                ("mage", "blink", "Miss"), ("rogue", "evasion", "Miss"), ("rogue", "stealth", "Miss"),
                ("rogue", "cloak_of_shadows", "Immune due to Cloak of Shadows!"),
                ("paladin", "divine_shield", "Immune due to Divine Shield!"), ("mage", "cyclone", ""),
                ("warrior", "die_by_sword", "Infects the enemy"),
            ):
                _, knight, enemy, turn = _duel(seat, class_id)
                _add_pet(knight, "ghoul", "ghoul")
                effects.apply_effect_by_id(enemy, guard, overrides={"duration": 2})
                line, *_ = [line for line in turn(PASS) if slash in line]
                assert result in line, (guard, line)
                assert effects.has_effect(enemy, "virulent_plague") == (guard == "die_by_sword"), (guard, line)
            with patch.object(PET_AI, "hit_chance", lambda *_: 0):
                _, knight, enemy, turn = _duel(seat)
                me, _ = _names(knight, enemy)
                _add_pet(knight, "ghoul", "ghoul")
                assert turn(PASS) == [f"{me}'s {slash}Miss!"] and not enemy.effects

            # A guarding boar takes it.
            _, knight, enemy, turn = _duel(seat, "hunter")
            me, them = _names(knight, enemy)
            _add_pet(knight, "ghoul", "ghoul")
            boar = _guard_with_boar(enemy)
            boar.stats["def"], boar.action_consumed = 0, True
            assert f"{me}'s {slash}Infects {them}'s Barrens Boar with Virulent Plague." in turn(PASS)
            assert boar.hp == 497 and effects.has_effect(boar, "virulent_plague") and enemy.res.hp == 500

            # Apocalypse bursts it with the others, or by itself. Cloak of Shadows removes it, Mass Dispel doesn't.
            for others in (True, False):
                _, knight, enemy, turn = _duel(seat, power=0)
                _, them = _names(knight, enemy)
                if others:
                    _infect(knight, enemy)
                effects.apply_effect_by_id(enemy, "virulent_plague", overrides={
                    "duration": 3, "tick_damage": 3, "source_sid": knight.sid})
                line, = turn("apocalypse")
                assert ", bursting the diseases on the enemy!" in line, line
                assert line.endswith(
                    f"Frost Fever, Blood Plague, Virulent Plague breaks out on {them} for 12 Frost damage and "
                    "20 Shadow damage and 9 Shadow damage!" if others else
                    f"Virulent Plague breaks out on {them} for 9 Shadow damage!"), line
                assert knight.res.runic_power == 5 + 9 + 32 * others and not enemy.effects
            for class_id, ability_id, stays in (("rogue", "cloak", False), ("priest", "mass_dispel", True)):
                match, knight, enemy, _ = _duel(seat, class_id)
                sick = knight if stays else enemy
                effects.apply_effect_by_id(sick, "virulent_plague", overrides={
                    "duration": 3, "tick_damage": 3, "source_sid": knight.sid})
                submit_turn(match, *(PASS, ability_id)[::seat])
                assert effects.has_effect(sick, "virulent_plague") == stays, ability_id


def scenario_empower_rune_weapon_forces_every_pet() -> None:
    empower, steal = "empower_rune_weapon", "dark_simulacrum"
    with (  # No pet picks its special by itself here.
        _fixed_rolls(),
        patch.dict(PETS["frostsaber"], special_chance=-1),
        patch.dict(PETS["emerald_serpent"], special_chance=-1),
        patch.dict(PETS["barrens_boar"], special_chance=-1),
    ):
        for seat in SEATS:
            cast = "uses their bare hands to cast Empower Rune Weapon."
            for pets, special in (
                ((), None), (("gargoyle",), None), (("ghoul",), "Ghoul uses Virulent Slash. Infects the enemy"),
                (("monstrosity",), "Monstrosity uses Monstrous Blow for 14 "),
                (("ghoul", "gargoyle"), "Ghoul uses Virulent Slash. Infects the enemy"),
            ):
                match, knight, enemy, turn = _duel(seat, power=7)
                me, _ = _names(knight, enemy)
                for pet in pets:
                    _add_pet(knight, pet, pet)
                assert resolver.action_submission_error(knight, enemy, empower) is None
                lines = turn(empower)
                assert lines[0] == f"{me} {cast} Generates 30 runic power." and knight.res.runic_power == 37, lines
                assert [res["runic_power"] for _, res, _ in _bar_cues(match, knight.sid, "you")] == [37]
                assert ("uses " in "".join(lines[1:])) == bool(special), lines
                assert special is None or sum(special in line for line in lines) == 1, lines
                assert "gargoyle" not in pets or any("casts Gargoyle Strike" in line for line in lines), lines
                # The command counts for one turn only.
                assert knight.pending_pet_command is None
                assert not any("Virulent Slash" in line or "Monstrous Blow" in line for line in turn(PASS))

            # The gain stops at the maximum, and Challenger's Chestplate raises it.
            for power, items, after in ((90, None, 100), (100, None, 100), (0, {"armor": "challengers_chestplate"}, 39)):
                _, knight, enemy, turn = _duel(seat, items=items, power=power)
                line = turn(empower)[0]
                gained = after - power
                assert knight.res.runic_power == after, (power, knight.res.runic_power)
                assert line.endswith(f"Generates {gained} runic power." if gained else cast), line

            # Crowd control on the Death Knight stops all of it. On the Ghoul it only stops the Ghoul.
            _, knight, enemy, turn = _duel(seat, "paladin", power=0)
            _add_pet(knight, "ghoul", "ghoul")
            lines = turn(empower, "hammer_of_justice")
            assert any("tries to use Empower Rune Weapon but is stunned" in line for line in lines), lines
            assert any("Ghoul melees the target" in line for line in lines), lines
            assert knight.res.runic_power == 0 and not knight.cooldowns
            _, knight, enemy, turn = _duel(seat, power=0)
            _add_pet(knight, "ghoul", "ghoul")
            effects.apply_effect_by_id(knight.pets["ghoul"], "stunned", overrides={"duration": 1})
            assert any("Ghoul is stunned and cannot act." in line for line in turn(empower))
            assert knight.res.runic_power == 30 and not enemy.effects

            # A companion stolen from a Hunter obeys as well, next to the Ghoul.
            for call, name, special in (
                ("call_saber", "Frostsaber", "Frostsaber bites the target for 14 Physical damage."),
                ("call_serpent", "Emerald Serpent", "Emerald Serpent breathes lightning for 17 Nature damage."),
                ("call_boar", "Barrens Boar", "Barrens Boar braces to intercept attacks."),
            ):
                match, knight, enemy, turn = _duel(seat, "hunter")
                me, _ = _names(knight, enemy)
                turn(steal, call)
                enemy.pets.clear()
                turn("raise_dead")
                assert any(line.startswith(f"{me} uses their bare hands to cast ") for line in turn(steal))
                assert sorted(pet.name for pet in knight.pets.values()) == sorted(("Ghoul", name))
                companion = next(pet for pet in knight.pets.values() if pet.name == name)
                hp, companion_hp = knight.res.hp, companion.hp
                lines = turn(empower, "arcane_shot")
                assert sum(f"{me}'s {special}" == line for line in lines) == 1, lines
                assert sum(f"{me}'s Ghoul uses Virulent Slash. Infects the enemy" in line for line in lines) == 1, lines
                # The boar guards before the Hunter's shot lands, and then has no action left.
                assert (companion.hp < companion_hp) == (call == "call_boar"), (call, lines)
                assert call != "call_boar" or knight.res.hp == hp, lines
                assert not any(f"{name} melees" in line for line in lines), lines
                assert not any(special in line for line in turn(PASS)), call
                # Without the resource for it, the companion attacks as usual. The Ghoul needs none.
                companion.mp = companion.energy = companion.rage = 0
                _ready(knight, empower)
                lines = turn(empower)
                assert any(f"{name} melees the target" in line for line in lines), lines
                assert any("Ghoul uses Virulent Slash" in line for line in lines), lines

            # In a mirror match the stolen cast gives the thief the Runic Power and commands the thief's pets.
            _, knight, enemy, turn = _duel(seat, "death_knight", power=10)
            _add_pet(knight, "ghoul", "ghoul")
            turn(steal, empower)
            assert knight.res.runic_power == 0
            assert any("Ghoul uses Virulent Slash" in line for line in turn(steal)) and knight.res.runic_power == 30
            assert not knight.cooldowns.get(empower)


def scenario_dark_transformation_and_monstrous_blow() -> None:
    with _fixed_rolls():
        for seat in SEATS:
            match, knight, enemy, turn = _duel(seat)
            me, _ = _names(knight, enemy)
            assert resolver.action_submission_error(knight, enemy, "dark_transformation"), "it needs a Ghoul"
            turn("raise_dead")
            ghoul, = knight.pets.values()
            ghoul.hp = 5
            for number in range(1, 5):
                lines = turn("dark_transformation" if number == 1 else PASS)
                if number == 1:
                    assert lines[0] == (
                        f"{me} uses their bare hands to cast Dark Transformation. twists their Ghoul into a Monstrosity."), lines
                assert f"{me}'s Monstrosity melees the target for 10 Physical damage." in lines, lines
                if number < 4:
                    assert (ghoul.name, ghoul.hp, ghoul.hp_max, ghoul.stats["def"]) == ("Monstrosity", 20, 40, 8)
                    row, = SOCKETS.snapshot_for(match, knight.sid)["you_pets"]
                    assert row["entity_type"] == "undead" and [tag["label"] for tag in row["statuses"]] == ["Monstrosity"]
                    if number == 3:
                        ghoul.hp = 2  # 38 lost, more than a Ghoul has.
            assert lines[-1] == f"{me}'s Monstrosity withers back into a Ghoul.", lines
            assert (ghoul.name, ghoul.hp, ghoul.hp_max) == ("Ghoul", 1, 25)
            assert f"{me}'s Ghoul melees the target for 6 Physical damage." in turn(PASS)

            _, knight, enemy, turn = _duel(seat)
            _add_pet(knight, "ghoul", "ghoul")
            with patch.dict(PETS["monstrosity"], special_chance=1):
                lines = turn("dark_transformation")
            assert f"{me}'s Monstrosity uses Monstrous Blow for 14 Physical damage." in lines, lines
            assert not enemy.effects, "it doesn't stun"
    assert PETS["monstrosity"]["special_chance"] == 0.30
    assert (PETS["monstrosity"]["stats"]["acc"], PETS["monstrosity"]["stats"]["crit"]) == (98, 5)


def scenario_apocalypse_bursts_exactly_the_ticks_left() -> None:
    with _fixed_rolls():
        for seat in SEATS:
            for frost, blood in ((4, 5), (4, 0), (0, 5), (0, 0)):
                match, knight, enemy, turn = _duel(seat, power=0)
                me, them = _names(knight, enemy)
                _infect(knight, enemy, frost=frost, blood=blood)
                enemy.effects = [effect for effect in enemy.effects if effect["duration"] > 0]
                hp, total = enemy.res.hp, 5 + 3 * frost + 4 * blood
                lines = turn("apocalypse")
                # The burst is part of the cast line, and only there when something bursts.
                burst, names, amounts = {
                    (4, 5): (", bursting the diseases on the enemy!", "Frost Fever, Blood Plague", "12 Frost damage and 20 Shadow damage"),
                    (4, 0): (", bursting the diseases on the enemy!", "Frost Fever", "12 Frost damage"),
                    (0, 5): (", bursting the diseases on the enemy!", "Blood Plague", "20 Shadow damage"),
                    (0, 0): (".", "", ""),
                }[frost, blood]
                assert lines == [
                    f"{me} uses their bare hands to cast Apocalypse{burst} Roll d6 = 2. Deals 5 Shadow damage."
                    + (f" {names} breaks out on {them} for {amounts}!" if names else "")
                ], lines
                assert knight.res.runic_power == total == hp - enemy.res.hp, (total, knight.res.runic_power)
                assert match.combat_totals[knight.sid]["damage"] == total
                assert not any(effects.has_effect(enemy, key) for key in DISEASES)
                # Each part of the gain moves the bar with its own number.
                values = [res["runic_power"] for _, res, _ in _bar_cues(match, knight.sid, "you")]
                assert values == sorted({5, 5 + 3 * frost, total}), values
                hp = enemy.res.hp
                turn(PASS)
                assert enemy.res.hp == hp


def scenario_death_strike_heals_from_the_last_two_turns() -> None:
    blow = {"name": "Test Blow", "classes": ["mage"], "tags": ["attack"], "school": "physical",
            "flat_damage": 20, "cannot_miss": True}
    with _fixed_rolls(), patch.dict(ABILITIES, test_blow=blow):
        for seat in SEATS:
            for third in (PASS, "test_blow"):
                match, knight, enemy, turn = _duel(seat)
                knight.stats["crit"] = 100  # The hit crits, the heal never does.
                turn(PASS, "test_blow")
                turn(PASS, "test_blow")
                hp = knight.res.hp
                assert hp == 460
                lines = turn("death_strike", third)
                line, = [line for line in lines if "Heals" in line]
                assert "Heals 24 HP" in line and "Critical heal" not in line, lines
                assert knight.res.hp == hp + 24 - (20 if third != PASS else 0), lines
                assert match.combat_totals[knight.sid]["healing"] == 24
                events = [event for *_, event in _bar_cues(match, knight.sid, "you", events=True) if event]
                heal, = [event for event in events if event.get("source") == "death_strike"]
                assert not heal.get("critical"), heal

            # Also into a shield, but not when it misses or hits an immune target.
            for case in ("shield", "immune", "miss", "unhurt"):
                _, knight, enemy, turn = _duel(seat)
                if case != "unhurt":
                    knight.res.hp, knight.last_two_turns_damage = 400, (30, 20)
                if case == "shield":
                    effects.add_absorb(enemy, 100, source_name="Test shield")
                elif case == "immune":
                    effects.apply_effect_by_id(enemy, "divine_shield")
                elif case == "miss":
                    effects.apply_effect_by_id(enemy, "blink")
                hp = knight.res.hp
                lines = turn("death_strike")
                assert knight.res.hp - hp == (30 if case == "shield" else 0), (case, lines)
                assert not knight.cooldowns.get("runic_strike") and knight.res.runic_power == 95

            # It heals from wherever the HP stands, so it can lift a fallen Death Knight.
            for dealt, left in ((20, 19), (30, 9)):
                match, knight, enemy, turn = _duel(seat)
                knight.res.hp, knight.last_two_turns_damage = 15, (20, 20)
                with patch.dict(blow, flat_damage=dealt):
                    turn("death_strike", "test_blow")
                assert (knight.res.hp, match.phase) == (left, "combat"), (dealt, knight.res.hp)


def scenario_sacrificial_pact_trades_the_ghoul_for_hp() -> None:
    with _fixed_rolls():
        for seat in SEATS:
            # The current HP of the Ghoul or the Monstrosity heals, and the HP healed becomes Runic Power.
            for template, name, left, missing, healed in (
                ("ghoul", "Ghoul", 25, 100, 25), ("ghoul", "Ghoul", 7, 100, 7), ("monstrosity", "Monstrosity", 40, 100, 40),
                ("ghoul", "Ghoul", 25, 10, 10), ("ghoul", "Ghoul", 25, 0, 0),
            ):
                match, knight, enemy, turn = _duel(seat, power=0)
                me, them = _names(knight, enemy)
                assert resolver.action_submission_error(knight, enemy, "sacrificial_pact") == (
                    "Sacrificial Pact requires a living Ghoul or Monstrosity.")
                _add_pet(knight, "servant", template)
                knight.pets["servant"].hp = left
                _add_pet(knight, "gargoyle", "gargoyle")
                _add_pet(enemy, "imp")
                knight.res.hp -= missing
                knight.stats["crit"] = 0
                lines = turn("sacrificial_pact")
                assert lines[0] == (
                    f"{me} uses their bare hands to cast Sacrificial Pact, sacrificing their {name}! Heals {healed} HP. "
                    "Roll d4 = 2. Deals 9 Shadow damage."), lines
                assert any(f"{them}'s Imp" in line and "8 Shadow damage" in line for line in lines), lines  # Its Defense takes off 1.
                assert list(knight.pets) == ["gargoyle"], "the Gargoyle stays"
                assert not any(f"{me}'s {name}" in line for line in lines), "it neither attacks nor dies another time"
                assert knight.res.hp == 500 - missing + healed and knight.res.runic_power == healed, lines
                assert enemy.res.hp == 500 - 9 - 12
                totals = match.combat_totals[knight.sid]
                assert (totals["healing"], totals["overhealing"]) == (healed, left - healed)
                if healed:
                    end, res, _, event = next(cue for cue in _bar_cues(match, knight.sid, "you", events=True) if cue[3])
                    assert (event["kind"], event["by"], event["source"]) == ("healing", "death_knight", "sacrificial_pact")
                    assert (res["hp"], res["runic_power"]) == (knight.res.hp, healed), "both bars move with the heal"
                    assert not event.get("critical")
                # Raise Dead can bring the next one at once.
                assert resolver.action_submission_error(knight, enemy, "raise_dead") is None

            # The heal comes even when nothing is hit, and it goes before the enemy's attack.
            for case in ("typhoon", "blink", "divine_shield", "stealth", "area"):
                match, knight, enemy, turn = _duel(seat, "warrior", power=0)
                _add_pet(knight, "servant", "ghoul")
                knight.res.hp = 100
                if case in ("blink", "divine_shield"):
                    effects.apply_effect_by_id(enemy, case, overrides={"duration": 2})
                if case == "typhoon":
                    effects.apply_effect_by_id(knight, "typhoon_disoriented")
                with patch.object(resolver, "hit_chance", return_value=0):
                    lines = turn("sacrificial_pact", "dragon_roar" if case == "area" else PASS)
                assert "sacrificing their Ghoul! Heals 25 HP." in "\n".join(lines), (case, lines)
                assert not knight.pets and knight.res.runic_power == 25, (case, lines)
                assert (enemy.res.hp < 500) == (case in ("stealth", "area")), (case, lines)
                assert match.combat_totals[knight.sid]["healing"] == 25
                if case != "area":
                    assert knight.res.hp == 125

            # Mindgames turns the whole heal into damage, which gives no Runic Power, and the hit into a heal.
            _, knight, enemy, turn = _duel(seat, "priest", power=0)
            _add_pet(knight, "servant", "ghoul")
            enemy.res.hp = 300
            effects.apply_effect_by_id(knight, "mindgames", overrides={"duration": 1, "source_sid": enemy.sid})
            lines = turn("sacrificial_pact")
            assert (knight.res.hp, enemy.res.hp, knight.res.runic_power) == (475, 309, 0), lines
            assert "25 Shadow damage" in lines[0] and not knight.pets, lines

            # A crowd controlled Death Knight keeps the Ghoul.
            _, knight, enemy, turn = _duel(seat)
            _add_pet(knight, "servant", "ghoul")
            effects.apply_effect_by_id(knight, "stunned", overrides={"duration": 2})
            assert any("tries to use Sacrificial Pact but" in line for line in turn("sacrificial_pact")) and knight.pets


def scenario_dark_simulacrum_steals_one_cast() -> None:
    steal = "dark_simulacrum"

    def button(match, knight):
        return SOCKETS.snapshot_for(match, knight.sid)["ability_buttons"][steal]

    with _fixed_rolls():
        for seat in SEATS:
            match, knight, enemy, turn = _duel(seat, power=30)
            me, them = _names(knight, enemy)
            assert button(match, knight) == {"usable": True, "cost": {"runic_power": 10}}
            # The Fireball still goes off, and the steal is always shown first.
            lines = turn(steal, "fireball")
            hit = 500 - knight.res.hp
            assert lines == [
                f"{me} uses their bare hands to cast Dark Simulacrum, stealing Fireball!",
                f"{them} uses their bare hands to cast Fireball. Roll d6 = 2. Deals {hit} Fire damage.",
                f"{me} stole Fireball!",
            ] and hit > 0, lines
            assert knight.res.runic_power == 20
            # The button is now a free Fireball in the Mage's color, and it lights up.
            ready = {"usable": True, "casts": {"name": "Fireball", "class_id": "mage"}, "proc": "class"}
            assert button(match, knight) == ready
            assert effects.build_effect_panel_payload(knight)["buffs_magical"] == [{
                "name": "Dark Simulacrum", "duration": 4,
                "description": "Able to cast the stolen Fireball once for free."}]
            knight.res.runic_power = 0
            # It stays ready for four turns. The reminder came only once.
            for left in (3, 2, 1):
                assert turn(PASS) == [] and button(match, knight) == ready, left
            # Typing its name works too. 4 Intellect * 0.4 + 2 is 3 damage, and no Hot Streak.
            assert resolver.submit_action(match, knight.sid, {"ability_id": "fireball"})
            assert SOCKETS.snapshot_for(match, knight.sid)["your_action"] == steal
            match.submitted.clear()
            assert turn(steal) == [f"{me} uses their bare hands to cast Fireball. Roll d6 = 2. Deals 3 Fire damage."]
            assert button(match, knight) == {"usable": False, "cost": {"runic_power": 10}}
            assert list(knight.cooldowns) == [steal] and not effects.has_effect(knight, steal)
            assert resolver.action_submission_error(knight, enemy, "fireball") == "Your class cannot use Fireball."

            # Unused, it is gone after the fourth turn.
            match, knight, enemy, turn = _duel(seat)
            turn(steal, "fireball")
            for _ in range(3):
                turn(PASS)
            assert effects.has_effect(knight, steal) and turn(PASS) == [] and not effects.has_effect(knight, steal)

            # Crowd control cast on the same turn stops it like any other spell, at no cost.
            for class_id, control, reason in (("paladin", "hammer_of_justice", "stunned"), ("warlock", "fear", "feared")):
                _, knight, enemy, turn = _duel(seat, class_id)
                me, them = _names(knight, enemy)
                lines = turn(steal, control)
                assert lines[0].startswith(f"{them} uses their bare hands to cast {ABILITIES[control]['name']}."), lines
                assert lines[1] == f"{me} tries to use Dark Simulacrum but is {reason} and cannot act.", lines
                assert not effects.has_effect(knight, steal) and knight.res.runic_power == 100 and not knight.cooldowns

            # One that can't stop it is stolen. A stolen cast that is denied is not
            # lost.
            match, knight, enemy, turn = _duel(seat, "paladin")
            me, _ = _names(knight, enemy)
            effects.apply_effect_by_id(knight, "icebound_fortitude")
            lines = turn(steal, "hammer_of_justice")
            assert "stealing Hammer of Justice!" in lines[0] and not effects.cannot_act(knight), lines
            effects.remove_effect(knight, "icebound_fortitude")
            effects.apply_effect_by_id(knight, "stunned", overrides={"duration": 1})
            assert button(match, knight) == {"usable": False, "casts": {"name": "Hammer of Justice", "class_id": "paladin"}}
            lines = turn(steal)
            assert any("tries to use Hammer of Justice but is stunned" in line for line in lines), lines
            assert effects.has_effect(knight, steal)
            turn(steal)
            assert effects.has_effect(enemy, "stunned") and not effects.has_effect(knight, steal)

            # A stolen cast is used up when it misses.
            _, knight, enemy, turn = _duel(seat)
            turn(steal, "fireball")
            assert "Target blinks away" in turn(steal, "blink")[1] and not effects.has_effect(knight, steal)

            # A Death Knight who starts the turn stunned steals nothing and pays nothing.
            _, knight, enemy, turn = _duel(seat)
            effects.apply_effect_by_id(knight, "stunned", overrides={"duration": 2})
            assert any("tries to use Dark Simulacrum but is stunned" in line for line in turn(steal, "fireball"))
            assert knight.res.runic_power == 100 and not knight.cooldowns

            # Nothing to steal: no cast at all, a cast that crowd control stops, Druid forms and Dark Simulacrum.
            for class_id, ability_id, stunned in (
                ("mage", PASS, False), ("mage", "basic_attack", False), ("mage", "fireball", True),
                ("druid", "bear", False), ("druid", "tree", False), ("death_knight", steal, False),
            ):
                match, knight, enemy, turn = _duel(seat, class_id)
                enemy.res.runic_power = enemy.res.runic_power_max
                if stunned:
                    effects.apply_effect_by_id(enemy, "stunned", overrides={"duration": 2})
                me, _ = _names(knight, enemy)
                assert f"{me} uses their bare hands to cast Dark Simulacrum, but there is nothing to steal." in turn(steal, ability_id)
                assert "casts" not in button(match, knight) and knight.cooldowns[steal] and knight.res.runic_power == 90

            # In a mirror match the stolen Death Coil is free, next to the Death Knight's own.
            _, knight, enemy, turn = _duel(seat, "death_knight", power=20)
            enemy.res.runic_power = 10
            turn(steal, "death_coil")
            turn("death_coil")
            assert knight.res.runic_power == 0 and effects.has_effect(knight, steal)
            assert "Deals 11 Shadow damage." in turn(steal)[0] and not effects.has_effect(knight, steal)

            # Frenzied Regeneration heals by the Rage the Druid spent, which is never more than 50.
            for rage, spent in ((40, 40), (80, 50)):
                _, knight, enemy, turn = _duel(seat, "druid")
                effects.apply_form(enemy, "bear_form")
                enemy.res.rage, knight.res.hp = rage, 100
                turn(steal, "frenzied_regeneration")
                turn(steal)
                assert enemy.res.rage == rage - spent and knight.res.rage == 0
                assert effects.get_effect(knight, "frenzied_regeneration")["regen"]["hp_pct"] == spent
                assert knight.res.hp == 100 + round(500 * spent / 200 / 4)


def scenario_stolen_kill_command_works_as_for_a_hunter() -> None:
    """It heals the Ghoul or Monstrosity, never the Gargoyle, and forces their special."""
    steal = "dark_simulacrum"
    with _fixed_rolls():  # No pet picks its special by itself here.
        for seat in SEATS:
            for transformed in (False, True):
                for stolen, proc in (("kill_command", None), ("raptor_strike", "raptor_strike_proc")):
                    _, knight, enemy, turn = _duel(seat, "hunter")
                    _add_pet(enemy, "pet", "frostsaber")
                    if proc:
                        effects.apply_effect_by_id(enemy, proc)
                    assert "stealing" in "".join(turn(steal, stolen))
                    enemy.pets.clear()
                    if stolen == "kill_command":
                        # Like a Hunter without a companion, it waits for a pet and is not lost.
                        assert resolver.action_submission_error(knight, enemy, steal) == "Kill Command requires an active pet."
                    turn("raise_dead")
                    knight.res.runic_power = 100
                    turn("summon_gargoyle")
                    if transformed:
                        knight.cooldowns.pop("dark_transformation", None)
                        turn("dark_transformation")
                    pet = next(p for p in knight.pets.values() if p.template_id != "gargoyle")
                    gargoyle = next(p for p in knight.pets.values() if p.template_id == "gargoyle")
                    pet.hp = gargoyle.hp = 5
                    lines = turn(steal)
                    # 11 Attack * 0.4 + 2
                    healed = 6 if stolen == "kill_command" else 0
                    assert (pet.hp, gargoyle.hp) == (5 + healed, 5), lines
                    if healed:
                        assert f"Heals {pet.name} for 6 HP." in lines[0], lines
                    special = "uses Monstrous Blow" if transformed else "uses Virulent Slash"
                    assert sum(special in line for line in lines) == 1, lines
                    # The command counts for one turn only.
                    assert not any(special in line for line in turn(PASS))


def scenario_denied_pet_commands_do_nothing() -> None:
    """Crowd control that stops a pet command stops the special it asks for, for a Hunter too."""
    steal = "dark_simulacrum"
    with _fixed_rolls():  # No pet picks its special by itself here.
        for seat in SEATS:
            for command in ("kill_command", "raptor_strike"):
                for stolen in (False, True):
                    for control in (PASS, "freezing_trap" if stolen else "asphyxiate"):
                        _, knight, enemy, turn = _duel(seat, "hunter")
                        owner, pet = (knight, "monstrosity") if stolen else (enemy, "frostsaber")
                        _add_pet(owner, "pet", pet)
                        if stolen:
                            _add_pet(enemy, "pet", "frostsaber")
                            effects.apply_effect_by_id(enemy, "raptor_strike_proc")
                            turn(steal, command)
                            enemy.pets.clear()
                            lines = turn(steal, control)
                        else:
                            effects.apply_effect_by_id(owner, "raptor_strike_proc")
                            lines = turn(control, command)
                        text = "\n".join(lines)
                        denied = control != PASS
                        assert ("tries to use" in text) == denied, lines
                        assert ("uses Monstrous Blow" in text or "bites the target" in text) == (not denied), lines
                        assert ("melees the target" in text) == denied, "the pet still attacks"
                        assert owner.pending_pet_command is None
                        if stolen:
                            assert effects.has_effect(knight, steal) == denied, "a denied cast is not lost"
            # A boar still guards before the crowd control lands, and takes it for its owner.
            _, knight, enemy, turn = _duel(seat, "hunter")
            _add_pet(enemy, "pet", "barrens_boar")
            boar = enemy.pets["pet"]
            boar.rage = 5
            effects.apply_effect_by_id(enemy, "raptor_strike_proc")
            lines = turn("asphyxiate", "raptor_strike")
            assert effects.has_effect(boar, "stunned") and not effects.has_effect(enemy, "stunned"), lines
            assert knight.res.hp < 500, lines


def scenario_typing_a_stolen_ability() -> None:
    """The name on the button and the ability's own command both work. What the player has comes first."""
    steal, fury = "dark_simulacrum", "fury_of_azzinoth"

    def hold(knight, ability_id):
        effects.apply_effect_by_id(knight, steal, overrides={
            "stolen_ability": ability_id, "stolen_name": ABILITIES[ability_id]["name"], "stolen_with": steal,
            "stolen_amount": 10})

    def submitted(match, knight, text):
        match.submitted.clear()
        try:
            resolver.submit_action(match, knight.sid, {"ability_id": text})
        except resolver.IneligibleAction:
            return None
        return match.submitted[knight.sid]["ability_id"]

    never = ABILITIES[steal]["steals_ability"]["never"]
    for ability_id, ability in ABILITIES.items():
        if ability_id in never or "passive" in ability["tags"] or ability_id in TABLE:
            continue
        match, knight, enemy, _ = _duel(1, "mage")
        _add_pet(knight, "pet", "ghoul")
        if "requires_target_hp_below" in ability:
            enemy.res.hp = 1
        if "requires_actor_hp_below" in ability:
            knight.res.hp = 1
        name = ability["name"]
        assert submitted(match, knight, name) is None, name
        hold(knight, ability_id)
        for text in (name, name.lower(), f" {name.upper()} ", ability_id):
            assert submitted(match, knight, text) == steal, text
        assert submitted(match, knight, "howling_blast") == "howling_blast"

    # With the Twin Blades equipped the command is their own ability, and the button is the stolen one.
    match, knight, enemy, _ = _duel(1, "mage", {"weapon": "twin_blades_azzinoth"})
    hold(knight, fury)
    assert submitted(match, knight, fury) == submitted(match, knight, "Fury of Azzinoth") == fury
    assert submitted(match, knight, steal) == steal


def scenario_passives_cannot_be_cast_or_stolen() -> None:
    with _fixed_rolls():
        for seat in SEATS:
            match, knight, enemy, turn = _duel(seat, "druid")
            assert resolver.action_submission_error(enemy, knight, "rage_within") == "The Rage Within is always active and cannot be cast."
            # One that gets past the check does nothing and leaves nothing to steal.
            lines = turn("dark_simulacrum", "rage_within")
            assert "there is nothing to steal" in lines[0] and not effects.has_effect(knight, "dark_simulacrum"), lines


def scenario_stolen_hp_limits_follow_the_fight() -> None:
    """A stolen Execute or Astral Shift opens and closes with the HP it needs, and is not lost."""
    steal = "dark_simulacrum"
    with _fixed_rolls():
        for seat in SEATS:
            for ability_id, class_id in (("execute", "warrior"), ("astral_shift", "shaman")):
                match, knight, enemy, turn = _duel(seat, class_id)
                watched = knight if ability_id == "execute" else enemy
                enemy.res.rage = enemy.res.rage_max
                watched.res.hp = 50
                turn(steal, ability_id)
                assert effects.get_effect(knight, steal)["stolen_ability"] == ability_id
                watched = enemy if ability_id == "execute" else knight
                for hp in (500, 50, 500, 50):
                    watched.res.hp = hp
                    usable = SOCKETS.snapshot_for(match, knight.sid)["ability_buttons"][steal]["usable"]
                    assert usable == (hp == 50) == (resolver.action_submission_error(knight, enemy, steal) is None)
                turn(steal)
                assert not effects.has_effect(knight, steal)


def scenario_stolen_ancestral_guidance_shields_the_thief() -> None:
    """The shield comes with the buff, for whoever has it. Ancestral Knowledge stays with the Shaman."""
    steal, guidance = "dark_simulacrum", "ancestral_guidance"
    with _fixed_rolls():
        for seat in SEATS:
            match, knight, shaman, turn = _duel(seat, "shaman")
            me, them = _names(knight, shaman)
            for player in (knight, shaman):
                player.stats["int"], player.res.hp = 10, 300
            # 0.3 x 10 + 2 for the Shaman, whose passive heals 3% of 500 HP and adds Intellect.
            lines = turn(steal, guidance)
            assert effects.absorb_total(shaman) == 5 and effects.absorb_total(knight) == 0
            assert f"{them} gains 5 absorb from Ancestral Guidance." in lines, lines
            assert (shaman.res.hp, shaman.stats["int"]) == (315, 11)
            for number in range(1, 5):
                lines = turn(steal if number == 1 else PASS)
                gained = f"{me} gains 5 absorb from Ancestral Guidance." in lines
                assert gained == (number < 4), (number, lines)
                assert effects.absorb_total(knight) == (5 if number < 4 else 0), number
                assert not any(line.startswith(me) and "Ancestral Knowledge" in line for line in lines), lines
            assert (knight.res.hp, knight.stats["int"]) == (300, 10)


def scenario_every_ability_can_be_stolen() -> None:
    """Steal and cast each ability that isn't ruled out, new ones included, without what only its class has."""
    steal = "dark_simulacrum"
    never = ABILITIES[steal]["steals_ability"]["never"]
    for ability_id, ability in ABILITIES.items():
        if ability_id in never or "passive" in ability["tags"]:
            continue
        class_id = (ability.get("classes") or ["warrior"])[0]
        for seat in SEATS:
            match, knight, enemy, turn = _duel(seat, class_id)
            for key in ("mp", "energy", "rage", "runic_power"):
                setattr(enemy.res, key, getattr(enemy.res, f"{key}_max"))
            if "requires_form" in ability:
                effects.apply_form(enemy, ability["requires_form"])
            for effect_id in (ability.get("requires_effect"), ability.get("requires_circle") and "demonic_circle"):
                if effect_id:
                    effects.apply_effect_by_id(enemy, effect_id)
            if "requires_weapon" in ability:
                enemy.build.items["weapon"] = ability["requires_weapon"]
            if "requires_active_pet" in ability:
                _add_pet(enemy, "pet", "frostsaber")
                _add_pet(knight, "pet", "ghoul")
            for caster, target in ((enemy, knight), (knight, enemy)):
                caster.res.hp, target.res.hp = (100, 500) if "requires_actor_hp_below" in ability else (500, 500)
                if "requires_target_hp_below" in ability:
                    target.res.hp = 60
                if "transform_pet" in ability or "sacrifice_pet" in ability:
                    _add_pet(caster, "ghoul", "ghoul")
                if caster is enemy:
                    if "control" in ability["tags"]:  # It can only be stolen by someone it can't stop.
                        effects.apply_effect_by_id(knight, "divine_shield")
                    assert f"stealing {ability['name']}!" in "".join(turn(steal, ability_id)), ability_id
                    held = effects.get_effect(knight, steal)
                    knight.effects, enemy.effects = [held], []
                    enemy.pets.clear()
                    power = knight.res.runic_power
            assert resolver.action_submission_error(knight, enemy, steal) is None, ability_id
            lines = turn(steal)
            assert any(f"to cast {ability['name']}" in line for line in lines), (ability_id, lines)
            assert not effects.has_effect(knight, steal) and list(knight.cooldowns) == [steal], ability_id
            assert knight.res.runic_power >= power, ability_id
            assert not any("proc" in (effects.effect_template(fx["id"]).get("tags") or ()) for fx in knight.effects), ability_id


def scenario_death_knight_opening_brings_the_gargoyle() -> None:
    """Howling Blast, Blood Boil, Apocalypse, Summon Gargoyle, then its four attacks."""
    with _fixed_rolls():
        for seat in SEATS:
            match, knight, enemy, turn = _duel(seat, power=0)
            me, them = _names(knight, enemy)
            turn("howling_blast")
            assert knight.res.runic_power == 15
            turn("blood_boil")
            assert knight.res.runic_power == 21
            assert [effects.get_effect(enemy, key)["duration"] for key in DISEASES] == [4, 5]
            assert resolver.action_submission_error(knight, enemy, "summon_gargoyle") == "Not enough Runic Power to use Summon Gargoyle."
            lines = turn("apocalypse")
            assert knight.res.runic_power == 21 + 5 + 12 + 20
            assert sum("breaks out" in line for line in lines) == 1 and not any(" from " in line for line in lines), lines
            # Better rolls than these can pay for the Gargoyle on the next turn.
            knight.res.runic_power = 70
            strike = f"{me}'s Gargoyle casts Gargoyle Strike for 12 Nature damage."
            for number in range(1, 5):
                hp = enemy.res.hp
                lines = turn("summon_gargoyle" if number == 1 else PASS)
                if number == 1:
                    assert lines[0] == (
                        f"{me} uses their bare hands to cast Summon Gargoyle. calls a Gargoyle down from the sky."), lines
                    gargoyle, = knight.pets.values()
                    assert (gargoyle.hp, gargoyle.hp_max, gargoyle.entity_type) == (50, 50, "undead")
                    assert gargoyle.stats == {"atk": 8, "int": 2, "def": 8, "magic_resist": 0, "spirit": 0,
                                              "crit": 7, "acc": 97, "eva": 0}
                    assert knight.res.runic_power == 10
                assert lines.count(strike) == 1 and hp - enemy.res.hp == 12, lines
                assert (f"{me}'s Gargoyle dies." in lines) == (number == 4), lines
                tags = [tag["label"] for row in SOCKETS.snapshot_for(match, knight.sid)["you_pets"] for tag in row["statuses"]]
                assert tags == ([] if number == 4 else ["Gargoyle"])
            assert not knight.pets
            assert not any("Gargoyle Strike" in line for line in turn(PASS))

            # It fights beside the Ghoul, and beside the Monstrosity.
            _, knight, _, turn = _duel(seat)
            turn("raise_dead")
            lines = turn("summon_gargoyle")
            assert strike in lines and f"{me}'s Ghoul melees the target for 6 Physical damage." in lines, lines
            lines = turn("dark_transformation")
            assert strike in lines and f"{me}'s Monstrosity melees the target for 10 Physical damage." in lines, lines


def scenario_death_knight_under_mindgames() -> None:
    with _fixed_rolls():
        for seat in SEATS:
            match, knight, enemy, turn = _duel(seat, "priest", power=0)
            me, them = _names(knight, enemy)

            def flip():
                effects.remove_effect(knight, "mindgames")
                effects.apply_effect_by_id(knight, "mindgames", overrides={"duration": 1, "source_sid": enemy.sid})

            for ability_id, power, effect_id in (("howling_blast", 15, "frost_fever"), ("blood_boil", 15, "blood_plague")):
                enemy.res.hp = 300
                flip()
                lines = turn(ability_id)
                assert effects.has_effect(enemy, effect_id) and knight.res.runic_power == power, (ability_id, lines)
                who = "enemies" if ability_id == "blood_boil" else "the enemy"
                assert f" Infects {who} with " in lines[0], lines
                assert enemy.res.hp > 300, lines
            for key in DISEASES:
                effects.remove_effect(enemy, key)
            _infect(knight, enemy)
            enemy.res.hp = 300
            flip()
            lines = turn("apocalypse")
            assert enemy.res.hp == 300 + 5 + 12 + 20 and knight.res.runic_power == 15, lines
            line, = lines
            assert line.startswith(f"{me} uses their bare hands to cast Apocalypse, bursting the diseases on the enemy! "), line
            assert line.count("Mindgames flips") == 3 and f" breaks out on {them} for " in line, line
            assert not any(effects.has_effect(enemy, key) for key in DISEASES)

            # The hit heals the enemy, and the whole heal hurts the Death Knight, also at full health.
            knight.res.hp, knight.res.runic_power, knight.last_two_turns_damage = 500, 23, (20, 20)
            enemy.res.hp = 300
            flip()
            lines = turn("death_strike")
            assert (enemy.res.hp, knight.res.hp) == (307, 476), lines
            assert any("24 Shadow damage" in line for line in lines), lines
            assert match.combat_totals[knight.sid]["healing"] == 0


def scenario_death_knight_against_immunity() -> None:
    damaging = ("howling_blast", "blood_boil", "runic_strike", "apocalypse", "death_coil", "death_strike")
    with _fixed_rolls():
        for seat in SEATS:
            for shield, class_id in (("divine_shield", "paladin"), ("cloak_of_shadows", "rogue")):
                for ability_id in (*damaging, "asphyxiate"):
                    # Below the cap, so that a gain would show.
                    _, knight, enemy, turn = _duel(seat, class_id, power=60)
                    effects.apply_effect_by_id(enemy, "blood_plague", overrides={"duration": 5, "source_sid": knight.sid})
                    effects.apply_effect_by_id(enemy, shield, overrides={"duration": 3})
                    physical = TABLE[ability_id][2] == "physical"
                    lands = physical and shield == "cloak_of_shadows"
                    hp = enemy.res.hp
                    lines = turn(ability_id)
                    assert (enemy.res.hp < hp) == lands, (shield, ability_id, lines)
                    assert knight.res.runic_power == 60 - TABLE[ability_id][0], (shield, ability_id, lines)
                    assert not effects.has_effect(enemy, "stunned") and not effects.has_effect(enemy, "frost_fever")
                    assert effects.get_effect(enemy, "blood_plague")["duration"] == 4, "a disease already there stays on"
                    assert not any("nfects" in line or "bursting" in line or "breaks out" in line for line in lines), lines

                # The Ghoul and the Monstrosity get through a Cloak, Gargoyle Strike doesn't.
                _, knight, enemy, turn = _duel(seat, class_id)
                me, _ = _names(knight, enemy)
                turn("raise_dead")
                turn("summon_gargoyle")
                effects.apply_effect_by_id(enemy, shield, overrides={"duration": 5})
                hp = enemy.res.hp
                turn(PASS)
                turn("dark_transformation")
                assert hp - enemy.res.hp == (16 if shield == "cloak_of_shadows" else 0)

            # Nature Resistance takes its share of Gargoyle Strike.
            hits = []
            for resistance in (0, 40):
                _, knight, enemy, turn = _duel(seat)
                enemy.stats["nature_resist"] = resistance
                turn("summon_gargoyle")
                hits.append(500 - enemy.res.hp)
            assert hits == [12, 6], hits


def scenario_death_knight_hits_into_shields() -> None:
    with _fixed_rolls():
        for seat in SEATS:
            match, knight, enemy, turn = _duel(seat, power=0)
            _, them = _names(knight, enemy)
            effects.add_absorb(enemy, 500, source_name="Test shield")
            for ability_id, power in (("howling_blast", 15), ("blood_boil", 21), ("apocalypse", 21 + 5 + 12 + 20)):
                lines = turn(ability_id)
                assert knight.res.runic_power == power, ability_id
                assert enemy.res.hp == 500
            assert lines[0].endswith(
                "Deals 5 Shadow damage. (5 absorbed by Test shield) Frost Fever, Blood Plague breaks out on "
                f"{them} for 12 Frost damage (12 absorbed by Test shield) and 20 Shadow damage (20 absorbed by Test shield)!"), lines
            assert not any(effects.has_effect(enemy, key) for key in DISEASES)
            assert match.combat_totals[knight.sid]["damage"] == 0


def scenario_death_knight_against_a_guarding_boar() -> None:
    with _fixed_rolls():
        for seat in SEATS:
            for ability_id in ("howling_blast", "blood_boil", "apocalypse", "runic_strike", "death_coil", "death_strike"):
                _, knight, enemy, turn = _duel(seat, "hunter")
                me, them = _names(knight, enemy)
                boar = _guard_with_boar(enemy)
                boar.stats["def"] = 0
                boar.action_consumed = True
                if ability_id == "apocalypse":
                    _infect(knight, boar)
                    _infect(knight, enemy, frost=1, blood=1)
                knight.res.runic_power = 50
                lines = turn(ability_id)
                area = ability_id == "blood_boil"
                assert 500 - boar.hp == HIT[ability_id] + {"howling_blast": 3, "blood_boil": 4, "apocalypse": 32}.get(ability_id, 0), lines
                assert 500 - enemy.res.hp == {"blood_boil": 10, "apocalypse": 7}.get(ability_id, 0), lines
                if ability_id == "howling_blast":
                    assert lines[0].endswith(f" Infects {them}'s Barrens Boar with Frost Fever."), lines
                    assert effects.has_effect(boar, "frost_fever") and not effects.has_effect(enemy, "frost_fever")
                elif area:
                    assert lines[0].endswith(" Infects enemies with Blood Plague."), lines
                    assert effects.has_effect(boar, "blood_plague") and effects.has_effect(enemy, "blood_plague")
                    assert knight.res.runic_power == 50 + 12
                elif ability_id == "apocalypse":
                    named = f"{them}'s Barrens Boar"
                    assert lines[0] == (
                        f"{me} uses their bare hands to cast Apocalypse, bursting the diseases on {named}! Roll d6 = 2. "
                        f"Deals 5 Shadow damage. Frost Fever, Blood Plague breaks out on {named} for 12 Frost damage "
                        "and 20 Shadow damage!"), lines
                    assert knight.res.runic_power == 50 + 37, lines

            # A burst that kills the pet is followed by the usual line.
            _, knight, enemy, turn = _duel(seat, "hunter")
            _, them = _names(knight, enemy)
            boar = _guard_with_boar(enemy)
            boar.hp = 10
            _infect(knight, boar)
            lines = turn("apocalypse")
            assert "breaks out" in lines[0] and f"{them}'s Barrens Boar dies." in lines[1:], lines


def scenario_death_knight_against_dodges_stealth_and_cyclone() -> None:
    with _fixed_rolls():
        for seat in SEATS:
            for guard, class_id in (("blink", "mage"), ("stealth", "rogue"), ("cyclone", "mage")):
                for ability_id in ("howling_blast", "blood_boil", "apocalypse", "asphyxiate", "death_strike"):
                    _, knight, enemy, turn = _duel(seat, class_id)
                    effects.apply_effect_by_id(enemy, guard, overrides={"duration": 3})
                    knight.res.hp, knight.last_two_turns_damage = 400, (50, 0)
                    turn(ability_id)
                    # An area attack finds a stealthed champion, like every other one.
                    lands = guard == "stealth" and ability_id == "blood_boil"
                    assert (enemy.res.hp < 500) == lands, (guard, ability_id)
                    assert effects.has_effect(enemy, "blood_plague") == lands, (guard, ability_id)
                    assert not effects.has_effect(enemy, "stunned") and not effects.has_effect(enemy, "frost_fever")
                    assert knight.res.runic_power == (95 if ability_id == "death_strike" else 100)
                    assert knight.res.hp == 400
            # A Blood Boil that misses a blinked champion still hits their pet.
            _, knight, enemy, turn = _duel(seat, "hunter", power=0)
            _add_pet(enemy, "pet", "frostsaber")
            pet = enemy.pets["pet"]
            pet.stats["def"], pet.action_consumed = 0, True
            effects.apply_effect_by_id(enemy, "blink", overrides={"duration": 2})
            turn("blood_boil")
            assert effects.has_effect(pet, "blood_plague") and not effects.has_effect(enemy, "blood_plague")
            assert knight.res.runic_power == 6
            # A Cycloned Death Knight can't act.
            _, knight, enemy, turn = _duel(seat)
            effects.apply_effect_by_id(knight, "cyclone", overrides={"duration": 2})
            assert any("tries to use Runic Strike but" in line for line in turn("runic_strike"))


def scenario_death_knight_items_and_double_ko() -> None:
    with _fixed_rolls():
        for seat in SEATS:
            # Challenger's Chestplate reads Runic Power for its mode, its costs and its gains.
            _, knight, enemy, turn = _duel(seat, items={"armor": "challengers_chestplate"}, power=60)
            assert effects.challenger_resource_stance_mode(knight) == "might"
            turn("runic_strike")
            assert knight.res.runic_power == 60 - 18
            assert effects.challenger_resource_stance_mode(knight) == "wrath"
            turn("howling_blast")
            assert knight.res.runic_power == 42 + 19
            # Rage Crystal adds no Runic Power, and there is no Rage to gain.
            _, knight, enemy, turn = _duel(seat, "warrior", items={"trinket": "rage_crystal"}, power=0)
            turn("howling_blast", "overpower")
            assert (knight.res.rage, knight.res.runic_power, knight.res.runic_power_max) == (0, 15, 100)
            # Both can fall on one turn.
            match, knight, enemy, _ = _duel(seat, "warrior")
            knight.res.hp = enemy.res.hp = 1
            for player, ability_id in ((knight, "runic_strike"), (enemy, "basic_attack")):
                match.submitted[player.sid] = {"ability_id": ability_id}
            resolver.resolve_turn(match)
            assert match.phase == "ended" and match.winner is None and any("Double KO" in line for line in match.log)


def scenario_death_knight_codex() -> None:
    html = _detect_duel_html_path().read_text(encoding="utf-8")
    section = html.split('{{ class_heading("death_knight") }}')[1].split("<h3>")[0]
    cards = {}
    for block in section.split('<div class="doc-item">')[1:]:
        name, body = re.search(r"<h4>(.*?)</h4>(.*?)</div>", block, re.S).groups()
        cards[name] = [unescape(re.sub(r"<[^>]+>", "", row)) for row in re.findall(r"<p>(.*?)</p>", body)]
    assert list(cards) == [ABILITIES[key]["name"] for key in TABLE]
    pets = {
        "Raise Dead": ("ghoul", "HP: 25 | Attack: 4 | Intellect: 0 | Defence: 4"),
        "Dark Transformation": ("monstrosity", "HP: 40 | Attack: 8 | Intellect: 0 | Defence: 8"),
        "Summon Gargoyle": ("gargoyle", "HP: 50 | Attack: 8 | Intellect: 2 | Defence: 8"),
    }
    plagues = {
        "Howling Blast": "Frost Fever: [Attack (0.1x) + d2] Frost damage per turn for 6 turns.",
        "Blood Boil": "Blood Plague: [Attack (0.2x) + d2] Shadow damage per turn for 6 turns.",
        "Raise Dead": "Virulent Plague: [Attack (0.1x) + d2] Shadow damage per turn for 4 turns, using your own Attack.",
    }
    texts = {}
    for ability_id, (cost, cooldown, school, subschool, scale, _) in TABLE.items():
        name = ABILITIES[ability_id]["name"]
        kind = f" | Type: {(subschool or school).title()}" if scale else ""
        rows = [f"Cost: {f'{cost} Runic Power' if cost else 'Free'}{kind} | Cooldown: {cooldown}", f"Command: {ability_id}"]
        if name in pets:
            template, row = pets[name]
            rows.append(row)
            stats = PETS[template]["stats"]
            assert row == f"HP: {PETS[template]['hp']} | Attack: {stats['atk']} | Intellect: {stats['int']} | Defence: {stats['def']}"
            # The log, the pet box and the tooltip all know the pet.
            pet = PETS[template]["name"]
            assert re.search(rf'names: \[[^\]]*"{pet}"[^\]]*\], className: "log-class-death_knight"', html)
            assert re.search(rf'"{pet.lower()}": +"var\(--death_knight-color\)"', html)
            assert f'"{name}": "{pet}"' in html
            assert PETS[template]["display"]["color"] == CLASSES["death_knight"]["color"]
        texts[name] = cards[name][len(rows):]
        assert cards[name][:len(rows)] == rows and len(texts[name]) == 1 + (name in plagues), (name, cards[name])
    for name, line in plagues.items():
        # Each disease has a line of its own under the hit.
        assert texts[name][1] == line and line.split(":")[0] + "." in texts[name][0], texts[name]
    texts = {name: rows[0] for name, rows in texts.items()}
    assert texts["Asphyxiate"] == "Stuns the enemy for 2 turns with Shadow magic."
    assert "heals you for 60% of the HP you lost in the last 2 turns. The current turn does not count." in texts["Death Strike"]
    assert "You can cast it once within the next 4 turns, for free" in texts["Dark Simulacrum"]
    assert texts["Icebound Fortitude"] == "Take 20% less damage and be immune to stuns for 3 turns."
    assert "heals you for half of the damage you dealt to the HP of the enemy, their pets and totems." in texts["Lichborne"]

    icons = {
        "Physical": {"Runic Strike", "Death Strike"},
        "Magical": {"Howling Blast", "Blood Boil", "Asphyxiate", "Apocalypse", "Death Coil", "Sacrificial Pact"},
        "Single Target": {"Howling Blast", "Runic Strike", "Asphyxiate", "Apocalypse", "Death Coil", "Death Strike"},
        "AoE": {"Blood Boil", "Sacrificial Pact"}, "Crowd Control": {"Asphyxiate"}, "Defensive": {"Icebound Fortitude", "Lichborne"},
        "Utility": {"Dark Simulacrum", "Empower Rune Weapon"},
        "Healing": {"Death Strike", "Sacrificial Pact", "Lichborne"}, "Summon": {"Raise Dead", "Dark Transformation", "Summon Gargoyle"},
    }
    table = html.split("const abilityIconCategories = {")[1].split("};")[0]
    for category, names in re.findall(r'"([^"]+)": \[([^\]]*)\]', table):
        assert set(re.findall(r'"([^"]+)"', names)) & set(cards) == icons.get(category, set()), category
    for disease in ("Frost Fever", "Blood Plague", "Virulent Plague"):
        assert f'["{disease}", "death_knight"]' in html
    for text in (
        "Also dispels your magical DoTs, diseases and poisons (does not remove physical bleeds).",
        "dispel all magical DoTs, diseases and poisons (physical bleeds remain).",
        "dispels magical DoTs, diseases and poisons on cast.",
        "dispels all beneficial magical effects on the enemy. Diseases and poisons are not removed.",
        "Diseases and poisons deal magical damage but are types of their own: Ice Block, Cloak of Shadows and Divine Shield "
        "remove them, Mass Dispel does not.",
    ):
        assert html.count(text) == 1, text
