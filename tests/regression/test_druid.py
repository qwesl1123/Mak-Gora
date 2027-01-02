"""The Druid's four forms: every new and reworked ability, and the shared mechanics behind them."""
from __future__ import annotations

from contextlib import contextmanager
import random
from unittest.mock import patch

from harness import (
    ABILITIES,
    CLASSES,
    EFFECT_TEMPLATES,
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
from games.duel.engine.combat_log import participant_ref
from .helpers import _add_pet, _guard_with_boar
from .test_bounded_combat_log import _bar_cues


PASS = "pass_turn"
SEATS = (1, -1)
FORMS = ("bear", "cat", "moonkin", "tree")
POOLS = {"bear": "rage", "cat": "energy", "moonkin": "mp", "tree": "mp"}
# form, cost, cooldown, school, hit, tick, turns. With 20 Attack and Intellect, no defenses and every die showing 2.
ATTACKS = {
    "maul": ("bear", 0, 0, "physical", 8, 0, 0),
    "swipe": ("bear", 0, 10, "physical", 12, 0, 0),
    "mangle": ("bear", 0, 6, "physical", 10, 0, 0),
    "thrash": ("bear", 15, 5, "physical", 6, 6, 4),
    "pulverize": ("bear", 25, 12, "physical", 18, 0, 0),
    "claw": ("cat", 10, 0, "physical", 8, 0, 0),
    "shred": ("cat", 15, 2, "physical", 12, 0, 0),
    "rip": ("cat", 0, 0, "physical", 16, 5, 4),
    "rake": ("cat", 15, 6, "physical", 12, 7, 5),
    "ferocious_bite": ("cat", 25, 10, "physical", 22, 0, 0),
    "primal_wrath": ("cat", 20, 6, "physical", 0, 6, 4),
    "wrath": ("moonkin", 15, 3, "nature", 10, 0, 0),
    "starfire": ("moonkin", 20, 0, "arcane", 24, 0, 0),
    "moonfire": ("moonkin", 5, 0, "arcane", 6, 4, 5),
    "sunfire": ("moonkin", 5, 6, "nature", 0, 7, 5),
    "starsurge": ("moonkin", 15, 10, "arcane", 22, 0, 0),
    "starfall": ("moonkin", 25, 12, "arcane", 0, 10, 3),
}
# Everything that doesn't attack: form, cost, cooldown.
OTHERS = {
    "frenzied_regeneration": ("bear", 0, 30), "barkskin": ("bear", 0, 15), "ironfur": ("bear", 25, 0),
    "maim": ("cat", 10, 15), "prowl": ("cat", 0, 15), "tigers_fury": ("cat", 0, 15),
    "cyclone": ("moonkin", 0, 20), "typhoon": ("moonkin", 0, 5), "celestial_alignment": ("moonkin", 0, 25),
    "wild_growth": ("tree", 70, 0), "regrowth": ("tree", 15, 15), "innervate": ("tree", 0, 50),
    "rejuvenation": ("tree", 10, 5), "natures_cure": ("tree", 5, 8), "ironbark": ("tree", 15, 20),
    "natures_swiftness": ("tree", 0, 20),
}
PASSIVES = ("shooting_stars", "rage_within")
BLEEDS = ("rip", "rake", "thrash", "primal_wrath", "dragon_roar_bleed")
# What ends with a form, and what does not. Values are the remaining turns the test gives each.
ENDS_WITH_FORM = ("starfire_ready", "shooting_stars", "celestial_alignment", "ironfur", "rip_ready", "stealth",
                  "tigers_fury", "natures_swiftness")
KEPT_BY_DRUID = ("starfall", "frenzied_regeneration", "barkskin", "regrowth", "rejuvenation", "ironbark")
KEPT_ON_ENEMY = ("moonfire", "sunfire", "typhoon_disoriented", "thrash", "stunned", "rake", "rip", "primal_wrath")


@contextmanager
def _rolls(*, chance: int = 100, die: int = 2):
    """Every die shows the same number, and every accuracy roll hits, or misses with ``chance=0``."""
    with (
        patch.object(resolver, "roll", lambda _die, _rng: die),
        patch.object(PET_AI, "roll", lambda _die, _rng: die),
        patch.object(resolver, "hit_chance", lambda *_: chance),
    ):
        yield


class _Chances(random.Random):
    """Answers every chance roll with the same number and counts them."""

    def __init__(self, value: float):
        super().__init__(1)
        self.value, self.count = value, 0

    def random(self) -> float:
        self.count += 1
        return self.value


@contextmanager
def _chances(value: float):
    rng = _Chances(value)
    with patch.object(resolver, "rng_for", lambda *_: rng):
        yield rng


def _duel(form: str, seat: int = 1, opponent: str = "mage", items=None, enemy_items=None):
    """A Druid in this form with 20 Attack and Intellect, as player 1 (seat 1) or player 2 (seat -1)."""
    match = make_match(*("druid", opponent)[::seat], *(items, enemy_items)[::seat])
    druid, enemy = _player_states(match)[::seat]
    for player in (druid, enemy):
        player.stats.update(crit=0, acc=100, eva=0, magic_resist=0, physical_reduction=0, **{"def": 0})
        player.res.hp = player.res.hp_max = 500
    effects.remove_stealth(enemy)
    _shift(druid, form)
    for stat in ("atk", "int"):
        druid.stats[stat] += 20 - effects.modify_stat(druid, stat, druid.stats[stat])
    druid.stats["def"] -= effects.modify_stat(druid, "def", druid.stats["def"])
    druid.stats["physical_reduction"] -= effects.modify_stat(druid, "physical_reduction", druid.stats["physical_reduction"])
    druid.res.mp = druid.res.energy = druid.res.rage = 50

    def turn(action: str, other: str = PASS) -> list[str]:
        submit_turn(match, *(action, other)[::seat], allow_overkill=True)
        return [line for line in _turn_lines(match, match.turn) if "Passes the turn." not in line]

    return match, druid, enemy, turn


def _shift(druid, form: str) -> None:
    effects.apply_form(druid, f"{form}_form")


def _ready(druid, *ability_ids: str) -> None:
    for ability_id in ability_ids:
        druid.cooldowns.pop(ability_id, None)
        needed = ABILITIES[ability_id].get("requires_effect")
        if needed:
            effects.apply_effect_by_id(druid, needed)


def _button(match, druid, ability_id: str) -> dict:
    return SOCKETS.snapshot_for(match, druid.sid)["ability_buttons"][ability_id]


def _left(target, effect_id: str) -> int | None:
    effect = effects.get_effect(target, effect_id)
    return effect and effect["duration"]


def _pet(owner, name: str = "pet", template: str = "frostsaber", hp: int = 300):
    """A living pet without defenses that does nothing this turn."""
    _add_pet(owner, name, template)
    pet = owner.pets[name]
    pet.hp = pet.hp_max = hp
    pet.stats.update(magic_resist=0, **{"def": 0})
    pet.action_consumed = True
    return pet


def scenario_druid_ability_table() -> None:
    """Form, cost, cooldown, school, damage and bleeds of every ability, hits and misses, in both seats."""
    table = {**ATTACKS, **OTHERS}
    mine = {key: ability for key, ability in ABILITIES.items() if ability.get("classes") == ["druid"]}
    assert set(mine) == {*table, *FORMS, *PASSIVES}
    for ability_id, (form, cost, cooldown, *_rest) in table.items():
        ability = ABILITIES[ability_id]
        assert ability["cost"] == {POOLS[form]: cost} and ability["cooldown"] == cooldown, ability_id
        assert ability["requires_form"] == f"{form}_form" and ability["classes"] == ["druid"], ability_id
        for other in FORMS:
            match, druid, enemy, _ = _duel(other)
            error = resolver.action_submission_error(druid, enemy, ability_id)
            assert other == form or error == f"{ability['name']} requires {form.title()} Form.", (ability_id, other, error)
    for ability_id in PASSIVES:
        assert "passive" in ABILITIES[ability_id]["tags"]

    area = {"swipe", "thrash", "primal_wrath", "sunfire", "starfall"}
    gains = {"maul": 24, "mangle": 15}
    for ability_id, (form, cost, cooldown, school, hit, tick, turns) in ATTACKS.items():
        ability = ABILITIES[ability_id]
        assert effects.ability_damage_school(ability) == school, ability_id
        assert resolver.is_aoe_ability(ability) == (ability_id in area), ability_id
        pool = POOLS[form]
        for seat in SEATS:
            with _rolls():
                _, druid, enemy, turn = _duel(form, seat)
                _ready(druid, ability_id)
                druid.res.energy = 50
                lines = turn(ability_id)
                assert 500 - enemy.res.hp == hit + tick, (ability_id, lines)
                refill = {"mp": 2, "energy": 5, "rage": 0}[pool]
                restored = 5 if ability_id == "rip" else gains.get(ability_id, 0)
                assert getattr(druid.res, pool) == 50 - cost + refill + restored, (ability_id, lines)
                assert bool(druid.cooldowns.get(ability_id)) == (cooldown > 1), ability_id
                if hit:
                    assert f"Deals {hit} {school.title()} damage." in lines[-1 - bool(tick)], (ability_id, lines)
                for left in range(turns - 1, -1, -1):
                    before = enemy.res.hp
                    lines = turn(PASS)
                    assert before - enemy.res.hp == (tick if left else 0), (ability_id, left, lines)
                assert not enemy.effects and not effects.has_effect(druid, "starfall"), ability_id

            # A miss costs the same and does nothing else. An area attack doesn't roll for it.
            with _rolls(chance=0):
                _, druid, enemy, turn = _duel(form, seat)
                _ready(druid, ability_id)
                lines = turn(ability_id)
                landed = enemy.res.hp < 500
                assert landed == (ability_id in area), (ability_id, lines)
                if not landed:
                    assert lines[-1].endswith("Miss!") and not enemy.effects, (ability_id, lines)
                    assert getattr(druid.res, pool) == 50 - cost + refill, (ability_id, lines)
                    assert bool(druid.cooldowns.get(ability_id)) == (cooldown > 1), ability_id


def scenario_druid_procs_are_certain_refresh_and_expire() -> None:
    for seat in SEATS:
        for form, builder, spender, proc, reminder in (
            ("cat", "claw", "rip", "rip_ready", "Has Rip!"), ("moonkin", "wrath", "starfire", "starfire_ready", "Has Starfire!"),
        ):
            def start():
                duel = _duel(form, seat)
                duel[3](builder)
                return duel

            # The worst possible chance roll still gives the proc, and only a hit does.
            with _rolls(), _chances(0.999999):
                match, druid, enemy, turn = start()
                assert _turn_lines(match, 1)[0] == f"{participant_ref(druid.sid)} {reminder}"
                assert _left(druid, proc) == 2 and _button(match, druid, spender)["proc"] == "class"
                # A second one renews it and never stacks.
                turn(PASS)
                assert _left(druid, proc) == 1
                _ready(druid, builder)
                assert turn(builder)[0].endswith(reminder)
                assert [fx["duration"] for fx in druid.effects if fx["id"] == proc] == [2]
                # Two more turns to use it, and then it is gone.
                turn(PASS)
                assert resolver.action_submission_error(druid, enemy, spender) is None
                turn(PASS)
                assert not effects.has_effect(druid, proc) and not _button(match, druid, spender)["usable"]
                # The hit uses it up.
                match, druid, enemy, turn = start()
                turn(spender)
                assert not effects.has_effect(druid, proc) and enemy.res.hp < 500 - 16
            with _rolls(chance=0):
                assert not effects.has_effect(start()[1], proc)
            # So does a miss or an immune target, but not a cast that never happened.
            for guard, kept in (("miss", False), ("divine_shield", False), ("stunned", True)):
                with _rolls():
                    match, druid, enemy, turn = start()
                effects.apply_effect_by_id(druid if kept else enemy, guard, overrides={"duration": 2}) if guard != "miss" else None
                with _rolls(chance=0 if guard == "miss" else 100):
                    before = enemy.res.hp
                    lines = turn(spender)
                assert effects.has_effect(druid, proc) == kept and enemy.res.hp == before, (guard, lines)
            # A command that the server refuses doesn't touch it either.
            with _rolls():
                match, druid, enemy, turn = start()
            druid.cooldowns[spender] = [2]
            assert resolver.action_submission_error(druid, enemy, spender) and effects.has_effect(druid, proc)


def scenario_druid_forms_end_only_what_belongs_to_them() -> None:
    assert set(effects.FORM_CLEAR_EFFECT_IDS) == set(ENDS_WITH_FORM)
    with _rolls():
        for seat in SEATS:
            for old in FORMS:
                for new in FORMS:
                    _, druid, enemy, turn = _duel(old, seat)
                    druid.res.hp = enemy.res.hp = 300
                    for effect_id in ENDS_WITH_FORM:
                        effects.apply_effect_by_id(druid, effect_id, overrides={"duration": 9})
                    effects.start_battlefield_effect(druid, "starfall", duration=7, base=8, dice="d4", multiplier=1.0)
                    for effect_id in KEPT_BY_DRUID[1:]:
                        regen = {"hp_pct": 20, "hp_pct_divisor": 2, "hp_pct_turns": 4} if "frenzied" in effect_id else {"hp": 3}
                        effects.apply_effect_by_id(druid, effect_id, overrides={
                            "duration": 7, **({"regen": regen} if "regen" in EFFECT_TEMPLATES[effect_id] else {})})
                    for effect_id in KEPT_ON_ENEMY:
                        effects.apply_effect_by_id(enemy, effect_id, overrides={
                            "duration": 7, "source_sid": druid.sid,
                            **({"tick_damage": 2} if effect_id in EFFECT_TEMPLATES and EFFECT_TEMPLATES[effect_id]["type"] == "dot" else {})})
                    turn(new)
                    assert effects.current_form_id(druid) == f"{new}_form"
                    gone = [effect_id for effect_id in ENDS_WITH_FORM if effects.has_effect(druid, effect_id)]
                    assert not gone, (old, new, gone)
                    # Nothing that stays is renewed or restarted. It has just lived one turn longer.
                    assert {key: _left(druid, key) for key in KEPT_BY_DRUID} == dict.fromkeys(KEPT_BY_DRUID, 6), (old, new)
                    assert {key: _left(enemy, key) for key in KEPT_ON_ENEMY} == dict.fromkeys(KEPT_ON_ENEMY, 6), (old, new)
                    assert enemy.res.hp == 300 - 6 * 2 - 10 and druid.res.hp > 300, (old, new)
                    lost = enemy.res.hp
                    turn(old)
                    assert lost - enemy.res.hp == 6 * 2 + 10 and _left(druid, "starfall") == 5
            # A Cyclone stays too, and it protects the enemy from everything.
            _, druid, enemy, turn = _duel("moonkin", seat)
            effects.apply_effect_by_id(enemy, "cyclone", overrides={"duration": 4})
            turn("bear")
            assert _left(enemy, "cyclone") == 3


def scenario_damage_grows_with_bleeds_and_moonfires() -> None:
    assert {key for key, template in EFFECT_TEMPLATES.items() if "bleed" in template.get("tags", ())} == set(BLEEDS)
    for effect_id in BLEEDS:
        template = EFFECT_TEMPLATES[effect_id]
        assert (template["category"], template["school"], template["dispellable"]) == ("dot", "physical", False)

    def hit(form, ability_id, active, seat, *, guarded=False, more=()):
        """What the hit alone takes with these effects on whoever it lands on."""
        _, druid, enemy, turn = _duel(form, seat, "hunter")
        recipient = enemy
        if guarded:
            recipient = _guard_with_boar(enemy)
            recipient.stats["def"], recipient.action_consumed = 0, True
            # The champion's own bleeds don't count when the boar takes the hit.
            for effect_id in (*BLEEDS, "moonfire", "sunfire"):
                effects.apply_effect_by_id(enemy, effect_id, overrides={"duration": 9, "source_sid": druid.sid})
        for effect_id in (*active, *more):
            effects.apply_effect_by_id(recipient, effect_id, overrides={"duration": 9, "source_sid": druid.sid})
        lines = turn(ability_id)
        bonus = [part for part in lines[0].split(". ") if part.startswith("Damage increased by")]
        for effect_id in active:
            assert effects.has_effect(recipient, effect_id), f"{ability_id} must not use up {effect_id}"
        dealt = int(lines[0].split("Deals ")[1].split()[0]) if not guarded else 500 - recipient.hp - len({*active, *more})
        return dealt, lines[0]

    with _rolls():
        for seat in SEATS:
            for guarded in (False, True):
                for count in range(5):
                    expected = 12 * (100 + 30 * count) // 100
                    damage, line = hit("cat", "shred", BLEEDS[:count], seat, guarded=guarded)
                    assert damage == expected, (count, guarded, damage, line)
                    assert (f"Damage increased by {30 * count}%!" in line) == bool(count), line
                    damage, line = hit("bear", "pulverize", BLEEDS[:count], seat, guarded=guarded)
                    assert damage == (27 if count else 18), (count, guarded, damage, line)
                for active, expected in (((), 22), (("moonfire",), 28), (("sunfire",), 28), (("moonfire", "sunfire"), 35)):
                    damage, line = hit("moonkin", "starsurge", active, seat, guarded=guarded)
                    assert damage == expected, (active, guarded, damage, line)
            # Two copies of one bleed count once. Other damage over time and plain Physical debuffs never do.
            assert hit("cat", "shred", ("rake",), seat, more=("rake",))[0] == 15
            assert hit("cat", "shred", (), seat, more=("moonfire", "corruption", "venom_flask", "wildfire_burn", "burn"))[0] == 12
            assert hit("bear", "pulverize", (), seat, more=("moonfire", "sunfire", "frost_fever"))[0] == 18
            # A bleed that is cast again is renewed, so the bonus stays the same.
            _, druid, enemy, turn = _duel("cat", seat)
            turn("rake")
            turn(PASS)
            _ready(druid, "rake")
            turn("rake")
            assert [fx["duration"] for fx in enemy.effects] == [4]
            assert "Damage increased by 30%! Deals 15 Physical damage." in turn("shred")[0]
            # The bonus counts before the target's defenses and before its shield.
            _, druid, enemy, turn = _duel("bear", seat)
            enemy.stats["def"] = 40
            effects.apply_effect_by_id(enemy, "rake", overrides={"duration": 9, "source_sid": druid.sid})
            effects.add_absorb(enemy, 5, source_name="Test Shield", effect_id="ice_barrier")
            turn("pulverize")
            assert 500 - enemy.res.hp == 27 // 2 - 5 + 1


def scenario_rake_strikes_twice_as_hard_from_stealth() -> None:
    with _rolls():
        for seat in SEATS:
            _, druid, enemy, turn = _duel("cat", seat)
            turn("prowl")
            line = turn("rake")[0]
            assert "Damage increased by 100%! Deals 24 Physical damage." in line, line
            # The bleed is the ordinary one, and the attack ends Stealth.
            assert 500 - enemy.res.hp == 24 + 7 and not effects.has_effect(druid, "stealth")
            _ready(druid, "rake")
            assert "Deals 12 Physical damage." in turn("rake")[0]
            # An area attack on the same turn can break Stealth, but the Rake was already on its way, in both seats.
            for action, opponent in (("cleave", "warrior"), ("divine_storm", "paladin"), ("venom_flask", "rogue")):
                _, druid, enemy, turn = _duel("cat", seat, opponent)
                enemy.res.rage = enemy.res.energy = 100
                enemy.stats["atk"] = 30
                effects.apply_effect_by_id(druid, "stealth", overrides={"duration": 3})
                lines = turn("rake", action)
                assert any("Deals 24 Physical damage." in line for line in lines), (action, lines)
                assert druid.res.hp < 500 and not effects.has_effect(druid, "stealth"), (action, lines)
            # A miss gives nothing and still ends Stealth.
            _, druid, enemy, turn = _duel("cat", seat)
            effects.apply_effect_by_id(druid, "stealth", overrides={"duration": 3})
            with patch.object(resolver, "hit_chance", lambda *_: 0):
                turn("rake")
            assert enemy.res.hp == 500 and not enemy.effects and not effects.has_effect(druid, "stealth")


def scenario_ferocious_bite_reads_hp_from_the_start_of_the_turn() -> None:
    with _rolls():
        for seat in SEATS:
            for hp, damage in ((150, 22), (149, 33), (151, 22), (40, 33)):
                _, _, enemy, turn = _duel("cat", seat)
                enemy.res.hp = hp
                turn("ferocious_bite")
                assert hp - enemy.res.hp == damage, (hp, enemy.res.hp)
            # A heal or HP lost on the same turn changes nothing, whoever is player 1.
            _, _, enemy, turn = _duel("cat", seat, "paladin")
            enemy.res.hp, enemy.res.mp = 149, 80
            lines = turn("ferocious_bite", "lay_on_hands")
            assert any("Deals 33 Physical damage." in line for line in lines), lines
            # 30 of 101 HP is below 30%.
            _, _, enemy, turn = _duel("cat", seat)
            enemy.res.hp, enemy.res.hp_max = 30, 101
            assert "Damage increased by 50%!" in turn("ferocious_bite")[0]
            # Behind a guard the HP is still that of the champion who was aimed at.
            _, _, enemy, turn = _duel("cat", seat, "hunter")
            boar = _guard_with_boar(enemy)
            boar.stats["def"], boar.action_consumed = 0, True
            enemy.res.hp = 100
            turn("ferocious_bite")
            assert 500 - boar.hp == 33 and enemy.res.hp == 100


def _moon_and_sun(druid, *targets, moon: int = 9, sun: int = 9) -> None:
    for target in targets:
        for effect_id, turns in (("moonfire", moon), ("sunfire", sun)):
            if turns:
                effects.apply_effect_by_id(target, effect_id, overrides={"duration": turns, "source_sid": druid.sid})


def scenario_shooting_stars_frees_starsurge() -> None:
    assert EFFECT_TEMPLATES["moonfire"]["tick_proc"] is EFFECT_TEMPLATES["sunfire"]["tick_proc"]
    assert EFFECT_TEMPLATES["moonfire"]["tick_proc"]["chance"] == 0.15
    with _rolls():
        for seat in SEATS:
            # Each tick on the champion rolls by itself. Pets, totems and other forms never roll.
            for setup, rolls in (("both", 2), ("moon", 1), ("sun", 1), ("pets", 0), ("bear", 0), ("immune", 0), ("cyclone", 0)):
                _, druid, enemy, turn = _duel("bear" if setup == "bear" else "moonkin", seat, "hunter")
                pets = [_pet(enemy), _pet(enemy, "totem", "mana_tide_totem")]
                _moon_and_sun(druid, *pets)
                if setup != "pets":
                    _moon_and_sun(druid, enemy, moon=9 * (setup != "sun"), sun=9 * (setup != "moon"))
                if setup in ("immune", "cyclone"):
                    effects.apply_effect_by_id(enemy, "divine_shield" if setup == "immune" else "cyclone", overrides={"duration": 3})
                with _chances(0.16) as rng:
                    turn(PASS)
                assert rng.count == rolls and not effects.has_effect(druid, "shooting_stars"), (setup, rng.count)
                with _chances(0.15) as rng:
                    lines = turn(PASS)
                assert effects.has_effect(druid, "shooting_stars") == bool(rolls), (setup, lines)
                # Two at once are one proc with one reminder, below the ticks that caused it.
                reminder = f"{participant_ref(druid.sid)} Has Shooting Stars!"
                assert lines.count(reminder) == bool(rolls), (setup, lines)
                if rolls:
                    above = max(i for i, line in enumerate(lines) if "from Moonfire" in line or "from Sunfire" in line
                                if line.startswith(f"{participant_ref(enemy.sid)} "))
                    assert lines.index(reminder) > above
                    assert [fx["duration"] for fx in druid.effects if fx["id"] == "shooting_stars"] == [2]

            # It resets the cooldown at once and makes one Starsurge free, also without any Mana.
            match, druid, enemy, turn = _duel("moonkin", seat)
            _moon_and_sun(druid, enemy, moon=2, sun=0)
            with _chances(0.9):
                turn("starsurge")
            assert druid.cooldowns["starsurge"] and not _button(match, druid, "starsurge")["usable"]
            with _chances(0.0):
                turn(PASS)
            druid.res.mp = 0
            assert "starsurge" not in druid.cooldowns
            assert _button(match, druid, "starsurge") == {"usable": True, "proc": "class"}
            assert resolver.action_submission_error(druid, enemy, "starfall")
            turn("starsurge")
            assert druid.res.mp == 2 and not effects.has_effect(druid, "shooting_stars") and druid.cooldowns["starsurge"]
            # The bar never moves for it, and the proc leaves the panel with the cast.
            assert [cue for cue in _bar_cues(match, druid.sid, "you") if cue[1]["mp"] != 0] == []

            # It can come while Starsurge is ready, and it renews itself.
            _, druid, enemy, turn = _duel("moonkin", seat)
            _moon_and_sun(druid, enemy, sun=0)
            with _chances(0.0):
                turn(PASS)
                turn(PASS)
            assert [fx["duration"] for fx in druid.effects if fx["id"] == "shooting_stars"] == [2]
            # Three turns with the one it came on, and then it is gone.
            effects.remove_effect(enemy, "moonfire")
            turn(PASS)
            assert _left(druid, "shooting_stars") == 1
            turn(PASS)
            assert not effects.has_effect(druid, "shooting_stars")

            # A miss uses it up, and so does a cast that Celestial Alignment had made free already. A denied one keeps it.
            for guard, kept in (("miss", False), ("alignment", False), ("immune", False), ("stunned", True)):
                match, druid, enemy, turn = _duel("moonkin", seat)
                effects.apply_effect_by_id(druid, "shooting_stars")
                if guard == "alignment":
                    effects.apply_effect_by_id(druid, "celestial_alignment")
                elif guard == "immune":
                    effects.apply_effect_by_id(enemy, "divine_shield")
                elif guard == "stunned":
                    effects.apply_effect_by_id(druid, "stunned")
                with patch.object(resolver, "hit_chance", lambda *_: 0 if guard == "miss" else 100):
                    turn("starsurge")
                assert effects.has_effect(druid, "shooting_stars") == kept and druid.res.mp == 52, guard
                assert bool(druid.cooldowns.get("starsurge")) != kept, guard
            # Other spells leave it alone and cost what they always do.
            _, druid, _, turn = _duel("moonkin", seat)
            effects.apply_effect_by_id(druid, "shooting_stars")
            turn("wrath")
            assert effects.has_effect(druid, "shooting_stars") and druid.res.mp == 50 - 15 + 2

            # Changing form ends the free cast, not the reset.
            match, druid, enemy, turn = _duel("moonkin", seat)
            druid.cooldowns["starsurge"] = [7]
            _moon_and_sun(druid, enemy)
            with _chances(0.0):
                turn(PASS)
            turn("bear")
            with _chances(0.0):
                turn("moonkin")
            assert effects.has_effect(druid, "shooting_stars"), "Back in Moonkin Form the ticks of this turn count"
            effects.remove_effect(druid, "shooting_stars")
            assert _button(match, druid, "starsurge") == {"usable": True, "cost": {"mp": 15}}


def scenario_celestial_alignment_and_tigers_fury_keep_to_their_schools() -> None:
    with _rolls():
        for seat in SEATS:
            # Every Nature and Arcane spell is free and hits for 20% more, also without Mana.
            for ability_id in ("wrath", "starfire", "moonfire", "sunfire", "starsurge", "starfall"):
                match, druid, enemy, turn = _duel("moonkin", seat)
                druid.res.mp = 0
                turn("celestial_alignment")
                assert druid.res.mp == 2 and _left(druid, "celestial_alignment") == 2 and druid.cooldowns["celestial_alignment"]
                _ready(druid, ability_id)
                assert "cost" not in _button(match, druid, ability_id) and _button(match, druid, ability_id)["usable"]
                lines = turn(ability_id)
                _, _, _, _, hit, tick, _ = ATTACKS[ability_id]
                assert 500 - enemy.res.hp == int(hit * 1.2) + int(tick * 1.2), (ability_id, lines)
                assert lines[-1 - bool(tick)].count("Empowered by Celestial Alignment!") == 1 and druid.res.mp == 4, lines
                # It lasts for two more casts, and the ticks keep what they had.
                turn("bear")
                before = enemy.res.hp
                turn(PASS)
                assert before - enemy.res.hp == (int(tick * 1.2) if tick else 0), ability_id

            # What was cast before stays as it was.
            _, druid, enemy, turn = _duel("moonkin", seat)
            turn("moonfire")
            turn("celestial_alignment")
            before = enemy.res.hp
            turn(PASS)
            assert before - enemy.res.hp == 4

            # Tiger's Fury: Energy at once, 20% more from Physical attacks and new bleeds only.
            match, druid, enemy, turn = _duel("cat", seat)
            turn("rake")
            druid.res.energy = 20
            lines = turn("tigers_fury")
            assert "Restores 35 energy." in lines[0] and druid.res.energy == 20 + 35 + 5, lines
            before = enemy.res.hp
            turn("claw")
            assert before - enemy.res.hp == int(8 * 1.2) + 7, "The older Rake is unchanged"
            before = enemy.res.hp
            turn("rip")
            assert before - enemy.res.hp == int(16 * 1.2) + int(5 * 1.2) + 7
            assert not effects.has_effect(druid, "tigers_fury")
            before = enemy.res.hp
            turn(PASS)
            assert before - enemy.res.hp == 6 + 7, "Rip keeps its bonus after the buff"
            # The Energy stops at the maximum.
            _, druid, _, turn = _duel("cat", seat)
            druid.res.energy = 90
            assert "Restores 10 energy." in turn("tigers_fury")[0] and druid.res.energy == 100

            # Each buff raises only its own schools. The periodic weapon and trinket damage is nobody's spell.
            for effect_id, raised in (("celestial_alignment", ("nature", "arcane")), ("tigers_fury", ("physical",))):
                _, druid, _, _ = _duel("cat", seat)
                effects.apply_effect_by_id(druid, effect_id)
                for school in ("physical", "fire", "frost", "nature", "arcane", "shadow", "holy", None):
                    for periodic in (False, True):
                        expected = 1.2 if school in raised else 1.0
                        assert effects.outgoing_damage_multiplier(druid, school, periodic=periodic) == expected, (effect_id, school)
            damage = []
            for buff in (None, "tigers_fury", "celestial_alignment"):
                _, druid, enemy, turn = _duel("cat", seat, items={"trinket": "vial_of_shadows"})
                for _ in range(4):
                    turn(PASS)
                if buff:
                    effects.apply_effect_by_id(druid, buff)
                turn(PASS)
                damage.append(500 - enemy.res.hp)
            assert damage[0] > 0 and len(set(damage)) == 1, damage
            # Avenging Wrath still raises every direct hit and no ticks.
            _, druid, _, _ = _duel("cat", seat)
            effects.apply_effect_by_id(druid, "avenging_wrath")
            for school in ("physical", "holy", None):
                assert effects.outgoing_damage_multiplier(druid, school) == 1.2
                assert effects.outgoing_damage_multiplier(druid, school, periodic=True) == 1.0


def scenario_natures_swiftness_pays_for_one_heal() -> None:
    with _rolls():
        for seat in SEATS:
            for ability_id, eligible in (("wild_growth", True), ("regrowth", True), ("rejuvenation", True), ("innervate", False),
                                         ("natures_cure", False), ("ironbark", False)):
                match, druid, enemy, turn = _duel("tree", seat)
                druid.res.hp, druid.res.mp = 200, 0
                turn("natures_swiftness")
                assert _left(druid, "natures_swiftness") == 3 and druid.cooldowns["natures_swiftness"]
                button = _button(match, druid, ability_id)
                cost = ABILITIES[ability_id]["cost"]["mp"]
                assert button["usable"] == (eligible or not cost) and ("proc" in button) == eligible, (ability_id, button)
                assert ("cost" in button) == (not eligible and bool(cost)), (ability_id, button)
                druid.res.mp = max(druid.res.mp, 0 if eligible else 50)
                mana = druid.res.mp
                turn(ability_id)
                assert effects.has_effect(druid, "natures_swiftness") == (not eligible), ability_id
                if eligible:
                    assert druid.res.mp == mana + 2 and druid.res.hp > 200, ability_id
                    assert bool(druid.cooldowns.get(ability_id)) == bool(ABILITIES[ability_id]["cooldown"]), ability_id
            # It waits for three more turns. Denied and refused casts keep it, and Frenzied Regeneration has a price of its own.
            _, druid, enemy, turn = _duel("tree", seat)
            turn("natures_swiftness")
            effects.apply_effect_by_id(druid, "stunned", overrides={"duration": 1})
            turn("wild_growth")
            assert _left(druid, "natures_swiftness") == 2
            druid.cooldowns["regrowth"] = [3]
            assert resolver.action_submission_error(druid, enemy, "regrowth") and effects.has_effect(druid, "natures_swiftness")
            turn(PASS)
            assert _left(druid, "natures_swiftness") == 1
            turn(PASS)
            assert not effects.has_effect(druid, "natures_swiftness")
            _, druid, _, turn = _duel("bear", seat)
            effects.apply_effect_by_id(druid, "natures_swiftness")
            turn("frenzied_regeneration")
            assert effects.has_effect(druid, "natures_swiftness") and druid.res.rage == 0
            # The heal itself is the usual one and can still crit.
            heals = []
            for crit in (0, 100):
                for swift in (False, True):
                    _, druid, _, turn = _duel("tree", seat)
                    druid.res.hp, druid.res.mp, druid.stats["crit"] = 100, 80, crit
                    if swift:
                        effects.apply_effect_by_id(druid, "natures_swiftness")
                    turn("wild_growth")
                    heals.append(druid.res.hp - 100)
            assert heals == [66, 66, 99, 99], heals


def scenario_starfall_strikes_whoever_is_there() -> None:
    with _rolls():
        for seat in SEATS:
            match, druid, enemy, turn = _duel("moonkin", seat, "hunter")
            first = _pet(enemy, "first")
            lines = turn("starfall")
            assert "Stars begin to fall on all enemies." in lines[0]
            assert lines[1:] == [f"{participant_ref(enemy.sid)} suffers 10 Arcane damage from Starfall.",
                                 f"{participant_ref(enemy.sid)}'s Frostsaber suffers 10 Arcane damage from Starfall."], lines
            assert druid.res.mp == 50 - 25 + 2 and not enemy.effects and not first.effects
            panel = effects.build_effect_panel_payload(druid)["buffs_magical"]
            assert [(row["name"], row["duration"]) for row in panel] == [("Starfall", 2)]
            # Whoever arrives later is hit as well, and the dead are not.
            first.hp, first.action_consumed = 0, True
            totem = _pet(enemy, "totem", "mana_tide_totem")
            before = enemy.res.hp
            turn("bear")
            assert totem.hp == 290 and before - enemy.res.hp == 10 and "first" not in enemy.pets
            # It ends with its third turn.
            turn(PASS)
            assert totem.hp == 280 and not effects.has_effect(druid, "starfall")
            turn(PASS)
            assert totem.hp == 280 and enemy.res.hp == 470
            assert match.combat_totals[druid.sid]["damage"] == 30 + 10 + 20

            # A summon cast on the same turn is there by the end of it.
            _, druid, enemy, turn = _duel("moonkin", seat, "warlock")
            turn("starfall", "summon_imp")
            assert not enemy.pets and enemy.res.hp == 490, "The new Imp had 5 HP"

            # Overkill on a pet isn't damage.
            match, druid, enemy, turn = _duel("moonkin", seat, "hunter")
            _pet(enemy, hp=4)
            turn("starfall")
            assert match.combat_totals[druid.sid]["damage"] == 10 + 4

            # Each recipient rolls once per turn, and nobody rolls who can't be hurt.
            for guard, expected in ((None, 2), ("stealth", 2), ("blink", 1), ("divine_shield", 1), ("cloak_of_shadows", 1), ("cyclone", 1)):
                _, druid, enemy, turn = _duel("moonkin", seat, "hunter")
                pet = _pet(enemy)
                effects.start_battlefield_effect(druid, "starfall", duration=3, base=8, dice="d4", multiplier=1.0)
                if guard:
                    effects.apply_effect_by_id(enemy, guard, overrides={"duration": 2})
                dice = []
                with patch.object(resolver, "roll", lambda die, _rng: dice.append(die) or len(dice)):
                    lines = turn(PASS)
                assert dice == ["d4"] * expected, (guard, dice)
                assert 500 - enemy.res.hp == (9 if expected == 2 else 0) and 300 - pet.hp == 8 + expected, (guard, lines)
            # Casting it at a blinked enemy still starts it. A spoiled cast does not.
            _, druid, enemy, turn = _duel("moonkin", seat)
            lines = turn("starfall", "blink")
            assert enemy.res.hp == 500 and _left(druid, "starfall") == 2 and not any("Miss" in line for line in lines), lines
            # Blink lasts for two turns, and the third star finds its mark.
            turn(PASS)
            assert enemy.res.hp == 500
            turn(PASS)
            assert enemy.res.hp == 490
            _, druid, enemy, turn = _duel("moonkin", seat)
            effects.apply_effect_by_id(druid, "typhoon_disoriented", overrides={"duration": 2})
            lines = turn("starfall")
            assert "Miss because of Typhoon!" in lines[0] and not effects.has_effect(druid, "starfall")
            assert druid.cooldowns["starfall"] and druid.res.mp == 27 and enemy.res.hp == 500

            # Defenses count on every tick, a shield takes it first, and Mindgames turns it into healing.
            _, druid, enemy, turn = _duel("moonkin", seat, "priest")
            turn("starfall")
            enemy.stats["magic_resist"] = 40
            effects.add_absorb(enemy, 2, source_name="Test Shield", effect_id="power_word_shield")
            before = enemy.res.hp
            turn(PASS)
            assert before - enemy.res.hp == 3
            enemy.stats["magic_resist"], before = 0, enemy.res.hp
            effects.apply_effect_by_id(druid, "mindgames", overrides={"duration": 2, "source_sid": enemy.sid})
            turn(PASS)
            assert enemy.res.hp - before == 10
            # The strength is that of the cast.
            _, druid, enemy, turn = _duel("moonkin", seat)
            turn("starfall")
            druid.stats["int"] += 100
            turn("tree")
            assert enemy.res.hp == 480


def scenario_two_starfalls_are_fair() -> None:
    with _rolls():
        match, *_ = _duel("moonkin", 1, "druid")
        players = _player_states(match)
        _shift(players[1], "moonkin")
        for player in players:
            player.res.mp = 80
            player.stats.update(int=14, magic_resist=0, **{"def": 0})
        submit_turn(match, "starfall", "starfall")
        assert [player.res.hp for player in players] == [490, 490]
        assert [match.combat_totals[sid]["damage"] for sid in match.players] == [10, 10]
        # Both fall on the same turn, whoever is player 1.
        for player in players:
            player.res.hp = 5
        submit_turn(match, PASS, PASS, allow_overkill=True)
        assert all(player.res.hp <= 0 for player in players) and match.phase == "ended" and match.winner is None


def scenario_frenzied_regeneration_spends_at_most_50_rage() -> None:
    for seat in SEATS:
        for rage, heal, left in ((10, 5, 0), (30, 15, 0), (50, 25, 0), (80, 25, 30), (100, 25, 50), (1, 1, 0), (15, 8, 0)):
            match, druid, enemy, turn = _duel("bear", seat)
            druid.res.hp, druid.res.hp_max, druid.res.rage = 20, 100, rage
            assert _button(match, druid, "frenzied_regeneration") == {"usable": True, "cost": {"rage": rage - left}}
            turn("frenzied_regeneration")
            spent = [values["rage"] for text, values, _ in _bar_cues(match, druid.sid, "you") if text.endswith("Frenzied Regeneration.")]
            assert druid.res.rage == left == spent[0], (rage, spent)
            # It runs on in another form, and it never crits.
            druid.stats["crit"] = 100
            turn("cat")
            for _ in range(3):
                turn(PASS)
            assert druid.res.hp == 20 + heal, (rage, druid.res.hp)
            assert match.combat_totals[druid.sid]["healing"] == heal and druid.cooldowns["frenzied_regeneration"]
        match, druid, enemy, turn = _duel("bear", seat)
        druid.res.rage = 0
        assert _button(match, druid, "frenzied_regeneration") == {"usable": False}
        assert "rage" in resolver.action_submission_error(druid, enemy, "frenzied_regeneration").lower()
        turn("frenzied_regeneration")
        assert not effects.has_effect(druid, "frenzied_regeneration") and not druid.cooldowns


def scenario_natures_cure_takes_two_magical_effects() -> None:
    magical = ("corruption", "moonfire", "wildfire_burn", "devouring_plague")
    safe = ("rake", "venom_flask", "frost_fever", "agony", "mindgames")
    for seat in SEATS:
        for count in range(5):
            match, druid, enemy, turn = _duel("tree", seat, "warlock")
            helpful = ("rejuvenation", "regrowth")
            for effect_id in (*magical[:count], *safe):
                effects.apply_effect_by_id(druid, effect_id, overrides={"duration": 9, "source_sid": enemy.sid})
            for effect_id in helpful:
                effects.apply_effect_by_id(druid, effect_id, overrides={"duration": 9, "regen": {"hp": 1}})
            samples = []
            original = random.Random.sample
            with patch.object(random.Random, "sample", lambda self, found, limit: samples.append(len(found)) or original(self, found, limit)):
                lines = turn("natures_cure")
            left = [effect_id for effect_id in magical if effects.has_effect(druid, effect_id)]
            assert len(left) == max(0, count - 2), (count, lines)
            # Chance only decides when there is a choice.
            assert samples == ([count] if count > 2 else []), (count, samples)
            assert all(effects.has_effect(druid, effect_id) for effect_id in (*safe, *helpful)), (count, lines)
            cast = next(line for line in lines if "cast Nature's Cure." in line)
            if count:
                names = [EFFECT_TEMPLATES[effect_id]["name"] for effect_id in magical[:count] if effect_id not in left]
                assert cast.endswith(f"Cures {', '.join(names)}."), cast
            else:
                assert cast.endswith("There is nothing to cure."), cast
            assert druid.res.mp == 50 - 5 + 2 and druid.cooldowns["natures_cure"]
        # Which two it takes is really random.
        taken = set()
        for seed in range(30):
            _, druid, enemy, _ = _duel("tree", seat)
            for effect_id in magical[:3]:
                effects.apply_effect_by_id(druid, effect_id, overrides={"duration": 9, "source_sid": enemy.sid})
            taken.add(tuple(sorted(fx["id"] for fx in effects.dispel_random(druid, {"magical": 2}, random.Random(seed)))))
        assert len(taken) == 3, taken
        # It comes last, so it also removes what was cast on the same turn. Unstable Affliction strikes back.
        with _rolls():
            _, druid, enemy, turn = _duel("tree", seat, "warlock")
            enemy.res.mp = 80
            lines = turn("natures_cure", "unstable_affliction")
            assert not effects.has_effect(druid, "unstable_affliction") and druid.res.hp < 500, lines
            assert any("from the dispelled Unstable Affliction." in line for line in lines), lines
            # Under crowd control there is no cure.
            _, druid, enemy, turn = _duel("tree", seat)
            _moon_and_sun(enemy, druid)
            effects.apply_effect_by_id(druid, "stunned")
            turn("natures_cure")
            assert effects.has_effect(druid, "moonfire") and "natures_cure" not in druid.cooldowns


def scenario_druid_defenses_work_together() -> None:
    with _rolls():
        for seat in SEATS:
            def taken(*active, action="basic_attack", opponent="warrior", form="bear"):
                _, druid, enemy, turn = _duel(form, seat, opponent)
                enemy.stats.update(atk=100, int=100)
                enemy.res.mp = 100
                for effect_id in active:
                    effects.apply_effect_by_id(druid, effect_id)
                turn(PASS, action)
                return 500 - druid.res.hp

            full = taken()
            assert taken("ironbark") == int(full * 0.7) and taken("barkskin") == int(full * 0.65)
            assert taken("ironbark", "barkskin") in (int(full * 0.7 * 0.65), int(full * 0.35)), (full, taken("ironbark", "barkskin"))
            assert taken("ironbark", "barkskin") < taken("barkskin")
            # Ironfur is 5 Armor against Physical damage only.
            assert taken("ironfur") == int(full * 40 / 45)
            magic = taken(action="fire_blast", opponent="mage")
            assert taken("ironfur", action="fire_blast", opponent="mage") == magic > taken("ironbark", action="fire_blast", opponent="mage")

            # Ironfur is renewed instead of stacking, costs Rage each time and ends with the form.
            match, druid, _, turn = _duel("bear", seat)
            armor = effects.modify_stat(druid, "physical_reduction", druid.stats["physical_reduction"])
            for left in (25, 0):
                turn("ironfur")
                assert druid.res.rage == left and [fx["duration"] for fx in druid.effects if fx["id"] == "ironfur"] == [2]
                assert effects.modify_stat(druid, "physical_reduction", druid.stats["physical_reduction"]) == armor + 5
            turn(PASS)
            turn(PASS)
            assert not effects.has_effect(druid, "ironfur") and effects.modify_stat(druid, "physical_reduction", druid.stats["physical_reduction"]) == armor
            druid.res.rage = 30
            turn("ironfur")
            turn("bear")
            assert not effects.has_effect(druid, "ironfur")
            text = {row["name"]: row["description"] for form in ("ironfur", "ironbark") for row in _panel_rows(druid, form)}
            assert text == {"Ironfur": f"Armor increased by {EFFECT_TEMPLATES['ironfur']['mods']['physical_reduction']}.",
                            "Ironbark": "Reduces all damage taken by 30% (can be dispelled)."}, text
            # Ironbark costs Mana once and outlives the form.
            _, druid, _, turn = _duel("tree", seat)
            turn("ironbark")
            assert druid.res.mp == 50 - 15 + 2 and _left(druid, "ironbark") == 2
            turn("bear")
            assert _left(druid, "ironbark") == 1


def _panel_rows(player, effect_id: str) -> list[dict]:
    """The effect panel with this effect alone."""
    before, player.effects = player.effects, []
    effects.apply_effect_by_id(player, effect_id)
    rows = [row for group in effects.build_effect_panel_payload(player).values() for row in group]
    player.effects = before
    return rows


def scenario_rejuvenation_heals_over_time() -> None:
    with _rolls():
        for seat in SEATS:
            match, druid, enemy, turn = _duel("tree", seat, "priest")
            druid.res.hp, druid.stats["crit"] = 100, 100
            lines = turn("rejuvenation")
            assert lines == [f"{participant_ref(druid.sid)} uses their bare hands to cast Rejuvenation. Healing over time for 5 turns.",
                             f"{participant_ref(druid.sid)} recovers 7 HP from Rejuvenation."], lines
            assert druid.res.mp == 42 and druid.cooldowns["rejuvenation"]
            # The amount is that of the cast, and a second cast renews it.
            druid.stats["int"] += 100
            turn("bear")
            assert druid.res.hp == 114
            druid.stats["int"] -= 100
            effects.apply_effect_by_id(druid, "rejuvenation", overrides={"duration": 5, "regen": {"hp": 7}, "healing_producer": "player",
                                                                          "healing_producer_sid": druid.sid})
            assert len([fx for fx in druid.effects if fx["id"] == "rejuvenation"]) == 1
            for _ in range(6):
                turn(PASS)
            assert druid.res.hp == 114 + 5 * 7 and match.combat_totals[druid.sid]["healing"] == 49
            # Mindgames turns each tick into damage, and nothing heals in a Cyclone.
            for effect_id, change in (("mindgames", -7), ("cyclone", 0)):
                _, druid, enemy, turn = _duel("tree", seat, "priest")
                druid.res.hp = 100
                turn("rejuvenation")
                effects.apply_effect_by_id(druid, effect_id, overrides={"duration": 1, "source_sid": enemy.sid})
                turn(PASS)
                assert druid.res.hp == 107 + change, effect_id
                turn(PASS)
                assert druid.res.hp == 107 + change + 7, effect_id


def scenario_druid_against_shields_immunity_and_mindgames() -> None:
    with _rolls():
        for seat in SEATS:
            for ability_id, (form, _, _, school, hit, tick, _) in ATTACKS.items():
                physical = school == "physical"
                dot = {"rip": "rip", "rake": "rake", "thrash": "thrash", "primal_wrath": "primal_wrath", "moonfire": "moonfire",
                       "sunfire": "sunfire"}.get(ability_id)
                # Mindgames turns the hit and the ticks into healing. The damage over time still lands.
                match, druid, enemy, turn = _duel(form, seat, "priest")
                _ready(druid, ability_id)
                enemy.res.hp = 300
                effects.apply_effect_by_id(druid, "mindgames", overrides={"duration": 2, "source_sid": enemy.sid})
                turn(ability_id)
                assert enemy.res.hp == 300 + hit + tick, ability_id
                assert match.combat_totals[druid.sid]["damage"] == 0 and match.combat_totals[enemy.sid]["healing"] == hit + tick
                assert not dot or effects.has_effect(enemy, dot), ability_id
                # A shield takes the damage and stops no bleed.
                _, druid, enemy, turn = _duel(form, seat, "priest")
                _ready(druid, ability_id)
                effects.add_absorb(enemy, 200, source_name="Test Shield", effect_id="power_word_shield")
                turn(ability_id)
                assert enemy.res.hp == 500 and effects.absorb_total(enemy) == 200 - hit - tick, ability_id
                assert not dot or effects.has_effect(enemy, dot), ability_id
                # Protection against one kind of damage, and against everything.
                for guard, stops in (("divine_shield", True), ("cloak_of_shadows", not physical), ("die_by_sword", physical)):
                    _, druid, enemy, turn = _duel(form, seat, "priest")
                    _ready(druid, ability_id)
                    effects.apply_effect_by_id(enemy, guard, overrides={"duration": 2})
                    turn(ability_id)
                    if stops or guard == "divine_shield":
                        assert enemy.res.hp == 500, (ability_id, guard)
                    if guard == "divine_shield":
                        assert not dot or not effects.has_effect(enemy, dot), (ability_id, guard)
                # Mangle and Claw give nothing for a hit that did not happen.
                if ability_id == "mangle":
                    _, druid, enemy, turn = _duel(form, seat, "priest")
                    effects.apply_effect_by_id(enemy, "divine_shield", overrides={"duration": 2})
                    turn(ability_id)
                    assert druid.res.rage == 50 and enemy.res.hp == 500

            # A guard takes the hit and the bleed. An area attack reaches everyone.
            for ability_id in ("rake", "rip", "moonfire", "mangle", "thrash", "primal_wrath", "sunfire"):
                form, _, _, _, hit, tick, _ = ATTACKS[ability_id]
                _, druid, enemy, turn = _duel(form, seat, "hunter")
                _ready(druid, ability_id)
                boar = _guard_with_boar(enemy)
                boar.stats["def"], boar.action_consumed = 0, True
                area = resolver.is_aoe_ability(ABILITIES[ability_id])
                turn(ability_id)
                assert (500 - boar.hp, 500 - enemy.res.hp) == (hit + tick, (hit + tick) * area), ability_id
                if ability_id == "mangle":
                    assert druid.res.rage == 65
                if ability_id == "rip":
                    assert druid.res.energy == 60
            # A blinked champion escapes, and their pet does not.
            for ability_id in ("thrash", "primal_wrath", "sunfire"):
                form, _, _, _, hit, tick, _ = ATTACKS[ability_id]
                _, druid, enemy, turn = _duel(form, seat, "hunter")
                pet = _pet(enemy)
                effects.apply_effect_by_id(enemy, "blink", overrides={"duration": 2})
                turn(ability_id)
                assert enemy.res.hp == 500 and not effects.has_effect(enemy, ability_id) and 300 - pet.hp == hit + tick, ability_id


def _armor(*targets) -> None:
    """Enough defenses to leave nothing of a hit, were it not for the minimum of 1."""
    for target in targets:
        target.stats.update(physical_reduction=10 ** 6, magic_resist=10 ** 6, **{"def": 10 ** 6})


def scenario_moonfire_and_thrash_land_with_every_hit() -> None:
    """Whether the damage over time lands depends on the hit, never on how much of it was left."""
    with _rolls():
        for seat in SEATS:
            for ability_id in ("moonfire", "thrash", "rake", "rip"):
                form, _, _, school, hit, tick, _ = ATTACKS[ability_id]
                area = resolver.is_aoe_ability(ABILITIES[ability_id])

                def start():
                    duel = _duel(form, seat, "hunter")
                    _ready(duel[1], ability_id)
                    return *duel, _pet(duel[2])

                # Armor leaves 1 of the hit and 1 of the tick, for the champion and for their pet.
                match, druid, enemy, turn, pet = start()
                _armor(enemy, pet)
                lines = turn(ability_id)
                assert effects.has_effect(enemy, ability_id) and effects.has_effect(pet, ability_id) == area, (ability_id, lines)
                assert (500 - enemy.res.hp, 300 - pet.hp) == (2, 2 * area), (ability_id, lines)
                assert match.combat_totals[druid.sid]["damage"] == 2 + 2 * area, ability_id
                # A shield that takes all of it stops nothing, whatever armor left.
                for armored in (False, True):
                    _, _, enemy, turn, pet = start()
                    effects.add_absorb(enemy, 200, source_name="Test Shield")
                    if armored:
                        _armor(enemy, pet)
                    lines = turn(ability_id)
                    assert enemy.res.hp == 500 and effects.has_effect(enemy, ability_id), (ability_id, armored, lines)
                    assert effects.absorb_total(enemy) == 200 - (2 if armored else hit + tick), (ability_id, armored, lines)
                    assert effects.has_effect(pet, ability_id) == area, (ability_id, armored, lines)
                # Not even a hit that is rounded down to 0 would lose its DoT.
                _, _, enemy, turn, _ = start()
                _armor(enemy)
                unfloored = lambda _raw, damage: damage
                with patch.object(effects, "minimum_damage", unfloored), patch.object(resolver, "minimum_damage", unfloored):
                    lines = turn(ability_id)
                assert f"Deals 0 {school.title()} damage" in " ".join(lines) and effects.has_effect(enemy, ability_id), lines
                # A miss, a dodge and immunity do. An area attack rolls no miss.
                for protection in ("miss", "blink", "divine_shield", "die_by_sword" if school == "physical" else "cloak_of_shadows"):
                    if protection == "miss" and area:
                        continue
                    _, _, enemy, turn, _ = start()
                    if protection != "miss":
                        effects.apply_effect_by_id(enemy, protection, overrides={"duration": 2})
                    with _rolls(chance=100 * (protection != "miss")):
                        lines = turn(ability_id)
                    assert enemy.res.hp == 500 and not effects.has_effect(enemy, ability_id), (ability_id, protection, lines)
            # A DoT made of the damage dealt still needs damage past the shield.
            sized = {**ABILITIES["moonfire"], "dot": {"id": "moonfire", "duration": 2, "from_dealt_damage": True}}
            with patch.dict(ABILITIES, moonfire=sized):
                for shield, armored, each in ((0, False, 3), (0, True, 1), (200, False, None), (200, True, None)):
                    _, _, enemy, turn = _duel("moonkin", seat)
                    if shield:
                        effects.add_absorb(enemy, shield, source_name="Test Shield")
                    if armored:
                        _armor(enemy)
                    turn("moonfire")
                    dot = effects.get_effect(enemy, "moonfire")
                    assert (dot and dot["tick_damage"]) == each, (shield, armored, dot)


def scenario_mangle_gives_rage_for_every_hit() -> None:
    mangle = ABILITIES["mangle"]
    assert mangle["on_hit_resource_gains"] == [{"resource": "rage", "amount": 15}] and "resource_gain" not in mangle
    with _rolls():
        for seat in SEATS:
            for case, gained in (("plain", 15), ("shield", 15), ("armor", 15), ("both", 15), ("mindgames", 15), ("guard", 15),
                                 ("miss", 0), ("blink", 0), ("evasion", 0), ("divine_shield", 0), ("die_by_sword", 0), ("cyclone", 0)):
                match, druid, enemy, turn = _duel("bear", seat, "hunter")
                if case in ("shield", "both"):
                    effects.add_absorb(enemy, 200, source_name="Test Shield")
                if case in ("armor", "both"):
                    _armor(enemy)
                if case == "mindgames":
                    effects.apply_effect_by_id(druid, case, overrides={"duration": 2, "source_sid": enemy.sid})
                elif case == "guard":
                    _guard_with_boar(enemy).action_consumed = True
                elif case in EFFECT_TEMPLATES:
                    effects.apply_effect_by_id(enemy, case, overrides={"duration": 2})
                with _rolls(chance=100 * (case != "miss")):
                    lines = turn("mangle")
                assert druid.res.rage == 50 + gained, (case, lines)
                # It comes with the number of the hit, and only then.
                moved = [text for text, res, _ in _bar_cues(match, druid.sid, "you") if res["rage"] == 65]
                assert bool(moved) == bool(gained) and all(text.endswith("Physical damage.") for text in moved[:1]), (case, moved)
            # Rage still stops at the maximum.
            match, druid, _, turn = _duel("bear", seat)
            druid.res.rage = druid.res.rage_max - 4
            turn("mangle")
            assert druid.res.rage == druid.res.rage_max
            # Maul's Rage keeps to the damage that Maul dealt.
            _, druid, enemy, turn = _duel("bear", seat)
            effects.add_absorb(enemy, 5, source_name="Test Shield")
            turn("maul")
            assert druid.res.rage == 50 + 3 * (500 - enemy.res.hp) == 59


def scenario_names_with_apostrophes_work_as_commands() -> None:
    named = {ability_id: ability["name"] for ability_id, ability in ABILITIES.items() if "'" in ability["name"]}
    assert named == {"tigers_fury": "Tiger's Fury", "natures_cure": "Nature's Cure", "natures_swiftness": "Nature's Swiftness"}

    def accepted(match, player, typed):
        """What the server makes of the text a player sends."""
        match.submitted.clear()
        action, _ = SOCKETS._parse_action_payload({"ability_id": typed, "turn": match.turn})
        assert resolver.submit_action(match, player.sid, action), typed
        return match.submitted[player.sid]["ability_id"]

    for seat in SEATS:
        for ability_id, name in named.items():
            match, druid, _, _ = _duel("cat" if ability_id == "tigers_fury" else "tree", seat, "death_knight")
            for apostrophe in ("'", "\u2019", "\u2018", ""):
                typed = name.replace("'", apostrophe)
                for text in (typed, typed.lower(), typed.upper(), f"  {typed.replace(' ', '   ')} ", typed.replace(" ", "_")):
                    assert accepted(match, druid, text) == ability_id, text
            assert accepted(match, druid, ability_id) == accepted(match, druid, ability_id.upper()) == ability_id
        # A Death Knight can also name what they stole.
        with _rolls():
            match, druid, knight, turn = _duel("tree", seat, "death_knight")
            knight.res.runic_power = 100
            turn("natures_swiftness", "dark_simulacrum")
            for text in ("Nature's Swiftness", "nature\u2019s swiftness", "natures_swiftness", "Dark Simulacrum"):
                assert accepted(match, knight, text) == "dark_simulacrum", text
        # Nothing else becomes a command.
        for text in ("'", "Nature Cure", "Nature's", "Tiger\"s Fury"):
            try:
                accepted(match, druid, text)
            except (ValueError, resolver.IneligibleAction):
                continue
            raise AssertionError(f"{text!r} should not be a command")


def scenario_button_costs_follow_every_modifier() -> None:
    """The button and its tooltip show one price: what the server asks for and what the cast then takes."""
    def prices(match, druid, enemy, pool="mp"):
        """The price of every button, after checking each against admission. A free cast sends none."""
        shown = {ability_id: button.get("cost", {}).get(pool, 0)
                 for ability_id, button in SOCKETS.snapshot_for(match, druid.sid)["ability_buttons"].items()}
        before, cooldowns = getattr(druid.res, pool), druid.cooldowns
        druid.cooldowns = {}
        for ability_id, cost in shown.items():
            if ABILITIES[ability_id].get("requires_effect") or ability_id == "frenzied_regeneration":
                continue
            for left, enough in ((cost, True), (cost - 1, False)):
                if left >= 0:
                    setattr(druid.res, pool, left)
                    error = resolver.action_submission_error(druid, enemy, ability_id) or ""
                    assert error.startswith("Not enough") != enough, (ability_id, cost, left, error)
        setattr(druid.res, pool, before)
        druid.cooldowns = cooldowns
        return shown

    spells = ("starsurge", "moonfire", "sunfire", "starfall", "wrath", "starfire")
    heals = ("wild_growth", "regrowth", "rejuvenation")
    with _rolls():
        for seat in SEATS:
            for form, effect_id, waived in (("moonkin", "shooting_stars", ("starsurge",)), ("moonkin", "celestial_alignment", spells),
                                            ("tree", "natures_swiftness", heals)):
                for ending in ("use", "expiry", "shapeshift"):
                    match, druid, enemy, turn = _duel(form, seat)
                    druid.res.mp = druid.res.mp_max
                    usual = prices(match, druid, enemy)
                    assert all(usual[ability_id] == ABILITIES[ability_id]["cost"]["mp"] > 0 for ability_id in waived), usual
                    if effect_id in ABILITIES and "passive" not in ABILITIES[effect_id]["tags"]:
                        turn(effect_id)
                    else:
                        effects.apply_effect_by_id(druid, effect_id)
                    druid.res.mp = 50
                    free = prices(match, druid, enemy)
                    assert free == {**usual, **dict.fromkeys(waived, 0)}, (effect_id, free)
                    if ending == "use":
                        turn(waived[0])
                        assert druid.res.mp == 52, effect_id  # only the refill
                        # Celestial Alignment pays for every cast, and a proc for one.
                        after = free if effect_id == "celestial_alignment" else usual
                    elif ending == "expiry":
                        for _ in range(_left(druid, effect_id)):
                            assert prices(match, druid, enemy) == free, effect_id
                            turn(PASS)
                        after = usual
                    else:
                        turn("bear")
                        bear = SOCKETS.snapshot_for(match, druid.sid)
                        assert bear["you_resource"]["id"] == "rage" and not set(waived) & set(bear["ability_buttons"]), effect_id
                        assert prices(match, druid, enemy, "rage")["thrash"] == 15
                        turn(form)
                        after = usual
                    assert prices(match, druid, enemy) == after, (effect_id, ending)
            # Challenger's Chestplate raises prices while the pool is full, and the cast takes the raised price.
            match, druid, enemy, turn = _duel("moonkin", seat, items={"armor": "challengers_chestplate"})
            druid.res.mp = druid.res.mp_max
            cost = _button(match, druid, "starsurge")["cost"]["mp"]
            turn("starsurge")
            assert cost == 18 and druid.res.mp == druid.res.mp_max - cost + 2


def scenario_druid_with_legendary_equipment() -> None:
    with _rolls():
        for seat in SEATS:
            # Challenger raises and lowers what is paid. Free stays free.
            match, druid, enemy, turn = _duel("moonkin", seat, items={"armor": "challengers_chestplate"})
            druid.res.mp = druid.res.mp_max
            assert _button(match, druid, "starsurge")["cost"] == {"mp": 18}
            effects.apply_effect_by_id(druid, "shooting_stars")
            assert _button(match, druid, "starsurge") == {"usable": True, "proc": "class"}
            turn("starsurge")
            assert druid.res.mp == druid.res.mp_max
            # Rage Crystal and the Challenger's Wrath raise gains, also Mangle's.
            _, druid, _, turn = _duel("bear", seat, items={"trinket": "rage_crystal"})
            turn("mangle")
            assert druid.res.rage == 50 + int(15 * 1.25)
            # An extra strike repeats 40% of the whole hit, its bleed bonus included, and never the bleed itself.
            _, druid, enemy, turn = _duel("bear", seat, items={"weapon": "twin_blades_azzinoth"})
            druid.stats["atk"] += 20 - effects.modify_stat(druid, "atk", druid.stats["atk"])
            effects.apply_effect_by_id(enemy, "rake", overrides={"duration": 9, "source_sid": druid.sid})
            with _chances(0.0):
                turn("pulverize")
            assert 500 - enemy.res.hp == 27 + int(27 * 0.4) + 1
            # Death's Bargain waits for a direct hit. Primal Wrath, Sunfire and Starfall are not one.
            for form, ability_id, spent in (("cat", "primal_wrath", False), ("moonkin", "sunfire", False), ("moonkin", "starfall", False),
                                            ("moonkin", "moonfire", True), ("cat", "rake", True)):
                _, druid, enemy, turn = _duel(form, seat)
                effects.apply_effect_by_id(druid, "deaths_bargain")
                turn(ability_id)
                _, _, _, _, hit, tick, _ = ATTACKS[ability_id]
                assert effects.has_effect(druid, "deaths_bargain") == (not spent), ability_id
                assert 500 - enemy.res.hp == int(hit * 1.15) + tick, ability_id
            # Focus Charm counts for the cast, and the ticks keep it.
            _, druid, enemy, turn = _duel("moonkin", seat, items={"trinket": "focus_charm"})
            turn("starfall")
            druid.res.hp = 100
            turn(PASS)
            assert enemy.res.hp == 500 - 2 * int(10 * 1.1)


def scenario_dark_simulacrum_and_the_druid() -> None:
    steal = "dark_simulacrum"
    opening = {"maim", "cyclone", "typhoon"}  # they stop or spoil the steal itself
    with _rolls():
        for seat in SEATS:
            for ability_id, (form, *_rest) in {**ATTACKS, **OTHERS}.items():
                match, druid, knight, turn = _duel(form, seat, "death_knight")
                knight.stats.update(atk=20, int=20)
                knight.res.runic_power = 100
                _ready(druid, ability_id)
                druid.res.rage, druid.res.mp = 80, 80
                turn(ability_id, steal)
                if ability_id in opening:
                    assert not effects.has_effect(knight, steal), ability_id
                    continue
                # Free, in no form, without the proc, and lit up on the thief's own button.
                button = _button(match, knight, steal)
                assert button["usable"] and "cost" not in button and button["casts"]["class_id"] == "druid", (ability_id, button)
                knight.res.hp, before = 300, druid.res.hp
                power = knight.res.runic_power
                for effect_id in ("stealth", "ironfur", *KEPT_BY_DRUID):
                    effects.remove_effect(druid, effect_id)
                lines = turn(PASS, steal)
                assert knight.res.runic_power == power and not effects.has_effect(knight, steal), (ability_id, lines)
                if ability_id in ATTACKS:
                    hit, tick = ATTACKS[ability_id][4:6]
                    assert before - druid.res.hp == hit + tick, (ability_id, lines)
                # No proc of another class comes along.
                assert not {"rip_ready", "starfire_ready", "shooting_stars"} & {fx["id"] for fx in knight.effects}, ability_id
            # The thief's Moonfire can't call Shooting Stars.
            _, druid, knight, turn = _duel("moonkin", seat, "death_knight")
            _moon_and_sun(knight, druid)
            with _chances(0.0) as rng:
                turn(PASS)
            assert rng.count == 0 and not effects.has_effect(knight, "shooting_stars")


def scenario_druid_buttons_panels_and_cards() -> None:
    html = _detect_duel_html_path().read_text(encoding="utf-8")
    lanes = html.split('<div class="druid-lane">')[1:]
    assert len(lanes) == 4
    table = {**ATTACKS, **OTHERS}
    for form, lane in zip(FORMS, lanes):
        match, druid, enemy, _ = _duel(form)
        druid.res.mp = druid.res.energy = druid.res.rage = 80
        buttons = SOCKETS.snapshot_for(match, druid.sid)["ability_buttons"]
        mine = {ability_id for ability_id, row in table.items() if row[0] == form}
        # The action bar takes its tiles from these cards and shows only the current form.
        assert mine | set(FORMS) == set(buttons) - {"basic_attack", "pass_turn"}, form
        for ability_id in mine:
            ability = ABILITIES[ability_id]
            assert f'<span class="kbd">{ability_id}</span>' in lane, ability_id
            needs_proc = ability.get("requires_effect")
            cost = {POOLS[form]: table[ability_id][1]} if table[ability_id][1] else None
            expected = {"usable": not needs_proc, **({"cost": cost} if cost else {})}
            if ability_id == "frenzied_regeneration":
                expected["cost"] = {"rage": 50}
            assert buttons[ability_id] == expected, (ability_id, buttons[ability_id])
    assert "Shooting Stars</h4>" in lanes[2] and "The Rage Within</h4>" in lanes[0]
    for reminder in ("Has Rip!", "Has Starfire!", "Has Shooting Stars!"):
        assert f'"{reminder}"' in html, reminder
    assert EFFECT_TEMPLATES["moonfire"]["tick_proc"]["log"] == "Has Shooting Stars!"

    match, druid, enemy, _ = _duel("moonkin")
    for effect_id, group in (
        ("shooting_stars", "buffs_magical"), ("starfall", "buffs_magical"), ("celestial_alignment", "buffs_magical"),
        ("rejuvenation", "buffs_magical"), ("ironbark", "buffs_magical"), ("natures_swiftness", "buffs_magical"),
        ("ironfur", "buffs_physical"), ("tigers_fury", "buffs_physical"), ("moonfire", "debuffs_magical"),
        ("sunfire", "debuffs_magical"), ("rip", "debuffs_physical"), ("rake", "debuffs_physical"),
        ("thrash", "debuffs_physical"), ("primal_wrath", "debuffs_physical"),
    ):
        target = make_match("mage", "mage").state["p1_sid"]
        effects.apply_effect_by_id(target, effect_id)
        rows = {key: value for key, value in effects.build_effect_panel_payload(target).items() if value}
        assert list(rows) == [group] and len(rows[group]) == 1, (effect_id, rows)
        row = rows[group][0]
        assert row["name"] == EFFECT_TEMPLATES[effect_id]["name"] and row["duration"] == EFFECT_TEMPLATES[effect_id]["duration"]
        assert row["description"] and "{" not in row["description"], row
    assert "20% more damage" in _panel_rows(druid, "celestial_alignment")[0]["description"]
    assert "20% more Physical damage" in _panel_rows(druid, "tigers_fury")[0]["description"]
    # Rip and the proc that readies it stay two different things.
    assert EFFECT_TEMPLATES["rip"]["name"] != EFFECT_TEMPLATES["rip_ready"]["name"]
    assert CLASSES["druid"]["resources"] == {"hp": 100, "mp": 80, "energy": 100, "rage": 0, "rage_max": 100}
