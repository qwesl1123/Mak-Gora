"""The Shaman's Elemental Blast, Thunderstorm, Elemental Insight and Cure Toxins."""
from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import patch

from harness import ABILITIES, PET_AI, SOCKETS, _has_effect, _player_states, _turn_lines, effects, make_match, resolver, submit_turn
from games.duel.engine.combat_log import participant_ref
from .helpers import _add_pet, _expected_mitigated, _guard_with_boar
from .test_bounded_combat_log import _check_bars


PASS = "pass_turn"
SEATS = (1, -1)
GUIDANCE = "ancestral_guidance"
LONGER = "Extends Ancestral Guidance by 1 turn."
DISEASES = ("frost_fever", "blood_plague", "virulent_plague")


@contextmanager
def _fixed_rolls(*, chance: int = 100):
    """Every die shows 2, and every attack hits, or misses with ``chance=0``."""
    with (
        patch.object(resolver, "roll", lambda _die, _rng: 2),
        patch.object(resolver, "hit_chance", lambda *_: chance),
        patch.object(PET_AI, "hit_chance", lambda *_: 100),
    ):
        yield


def _procs(lava: float, flame: float, *, ability_id: str = "elemental_blast"):
    chances = {"lava_surge": lava, "flame_dance": flame}
    entries = [{**entry, "chance": chances[entry["id"]]} for entry in ABILITIES[ability_id]["on_hit_effects"]]
    return patch.dict(ABILITIES[ability_id], on_hit_effects=entries)


def _duel(seat: int, opponent: str = "warrior", *, seed: int = 123):
    """A duel with the Shaman as player 1 (seat 1) or player 2 (seat -1)."""
    match = make_match(*("shaman", opponent)[::seat], seed=seed)
    shaman, enemy = _player_states(match)[::seat]
    for player in (shaman, enemy):
        player.stats.update(crit=0, **{"def": 0})
        player.res.hp = player.res.hp_max = 500
    shaman.stats["int"] = 10
    effects.remove_stealth(enemy)

    def turn(action: str, other: str = PASS) -> list[str]:
        submit_turn(match, *(action, other)[::seat])
        return [line for line in _turn_lines(match, match.turn) if "Passes the turn." not in line]

    return match, shaman, enemy, turn


def _duration(player, effect_id: str) -> int | None:
    return (effects.get_effect(player, effect_id) or {}).get("duration")


def _infect(shaman, *effect_ids: str, duration: int = 5, source_sid: str) -> None:
    for effect_id in effect_ids:
        effects.apply_effect_by_id(shaman, effect_id, overrides={
            "duration": duration, "tick_damage": 3, "source_sid": source_sid})


def scenario_elemental_blast_damage_and_procs() -> None:
    """1.0 x Intellect + d6 Nature, with one roll each for Lava Surge and Flame Dance."""
    ability = ABILITIES["elemental_blast"]
    assert (ability["cost"], ability["cooldown"], ability["subschool"]) == ({"mp": 8}, 8, "nature")
    assert (ability["scaling"], ability["dice"]["type"]) == ({"int": 1.0}, "d6")
    assert {entry["id"]: entry["chance"] for entry in ability["on_hit_effects"]} == {"lava_surge": 0.3, "flame_dance": 0.3}
    for seat in SEATS:
        with _fixed_rolls():
            for lava, flame in ((1.0, 1.0), (1.0, 0), (0, 1.0), (0, 0)):
                with _procs(lava, flame):
                    match, shaman, enemy, turn = _duel(seat)
                    me = participant_ref(shaman.sid)
                    shaman.res.mp = 50
                    lines = turn("elemental_blast")
                    assert enemy.res.hp == 500 - 12 and "Deals 12 Nature damage." in " ".join(lines), lines
                    assert shaman.cooldowns["elemental_blast"]
                    for chance, effect_id, name, left in ((lava, "lava_surge", "Lava Surge", 2), (flame, "flame_dance", "Flame Dance", 4)):
                        assert (f"{me} has {name}!" in lines) == bool(chance), lines
                        assert _duration(shaman, effect_id) == (left if chance else None)
                    # Without the buff there is nothing to extend, and the log doesn't mention it.
                    assert LONGER not in " ".join(lines) and not _has_effect(shaman, GUIDANCE)
            # A Nature hit leaves Flame Dance for the next Fire spell, which uses both procs.
            with _procs(1.0, 1.0):
                _, shaman, enemy, turn = _duel(seat)
                turn("elemental_blast")
                before = enemy.res.hp
                turn("lava_lash")
                assert before - enemy.res.hp == int((10 * 1.5 + 2) * 1.5)
                assert not _has_effect(shaman, "lava_surge") and not _has_effect(shaman, "flame_dance")
    # Real rolls: each proc comes alone, together and not at all.
    seen = set()
    for seed in range(60):
        _, shaman, _, turn = _duel(1, seed=seed)
        with patch.object(resolver, "hit_chance", lambda *_: 100):
            turn("elemental_blast")
        seen.add((_has_effect(shaman, "lava_surge"), _has_effect(shaman, "flame_dance")))
    assert len(seen) == 4, seen


def scenario_elemental_blast_extends_guidance_only_on_hit() -> None:
    for seat in SEATS:
        with _procs(1.0, 1.0):
            for case in ("hit", "absorbed", "miss", "blink", "divine_shield", "earth_shock"):
                opponent = {"blink": "mage", "divine_shield": "paladin"}.get(case, "warrior")
                with _fixed_rolls(chance=0 if case == "miss" else 100):
                    _, shaman, enemy, turn = _duel(seat, opponent)
                    effects.apply_effect_by_id(shaman, GUIDANCE)
                    if case == "absorbed":
                        effects.add_absorb(enemy, 99, source_name="Shield")
                    if case == "earth_shock":
                        effects.apply_effect_by_id(shaman, "earth_shock")
                    lines = turn("elemental_blast", case if opponent != "warrior" else PASS)
                landed = case in ("hit", "absorbed")
                # It began the turn with 3 turns left and lost one at the end.
                assert _duration(shaman, GUIDANCE) == (3 if landed else 2), (case, lines)
                assert (LONGER in " ".join(lines)) == landed, (case, lines)
                assert _has_effect(shaman, "lava_surge") == _has_effect(shaman, "flame_dance") == landed, (case, lines)
            # A hit that a guarding boar takes is still a hit.
            with _fixed_rolls():
                _, shaman, hunter, turn = _duel(seat, "hunter")
                effects.apply_effect_by_id(shaman, GUIDANCE)
                _guard_with_boar(hunter)
                lines = turn("elemental_blast")
                assert hunter.res.hp == 500 and _duration(shaman, GUIDANCE) == 3, lines


def scenario_ancestral_guidance_extensions_add_shields() -> None:
    """Both extensions add one shield each, also when cast on the last turn of the buff."""
    plans = {
        (GUIDANCE, PASS, PASS, PASS, PASS): 3,
        (GUIDANCE, "elemental_insight", "elemental_blast", PASS, PASS, PASS): 5,
        (GUIDANCE, PASS, "elemental_insight", PASS, PASS): 4,
        (GUIDANCE, PASS, PASS, "elemental_insight", PASS): 3,  # It has run out.
    }
    with _fixed_rolls(), _procs(0, 0):
        for seat in SEATS:
            for plan, shields in plans.items():
                _, shaman, _, turn = _duel(seat)
                lines = [" ".join(turn(action)) for action in plan]
                got = [number for number, text in enumerate(lines) if "absorb from Ancestral Guidance." in text]
                assert got == list(range(shields)), (plan, lines)
                assert sum(text.count(LONGER) for text in lines) == shields - 3
                assert not _has_effect(shaman, GUIDANCE)


def scenario_elemental_insight_restores_mana() -> None:
    ability = ABILITIES["elemental_insight"]
    assert (ability["cost"], ability["cooldown"], ability["resource_gain"]) == ({"mp": 0}, 6, {"mp": 15})
    for seat in SEATS:
        for start, gained in ((0, 15), (90, 10), (100, 0)):
            match, shaman, _, turn = _duel(seat)
            shaman.res.mp = start
            lines = turn("elemental_insight")
            text = " ".join(lines)
            # The number is what the Shaman really got, and the bar moves with it.
            assert (f"Restores {gained} mana." in text) == bool(gained) and ("Restores" in text) == bool(gained), lines
            _check_bars(match, shaman, "mp", [(f"Restores {gained} mana.", start + gained)] if gained else [])
            assert shaman.res.mp == min(100, start + gained + 3), "Only the usual refill at the end of the turn is added"
            assert shaman.cooldowns["elemental_insight"] and LONGER not in text


def scenario_thunderstorm_spoils_hostile_casts() -> None:
    """This turn and next, every new hostile cast misses. Pets and other effects go on."""
    ability = ABILITIES["thunderstorm"]
    assert (ability["cost"], ability["cooldown"]) == ({"mp": 10}, 8) and not resolver.ability_has_direct_damage(ability)
    for seat in SEATS:
        with _fixed_rolls():
            for opponent, spell in (("warrior", "mortal_strike"), ("warrior", "dragon_roar"), ("warlock", "agony"),
                                    ("rogue", "venom_flask"), ("warrior", "storm_bolt"), ("priest", "psychic_scream")):
                for wait in (0, 1, 2):
                    _, shaman, enemy, turn = _duel(seat, opponent)
                    enemy.res.rage = enemy.res.rage_max
                    control = bool(ABILITIES[spell].get("priority_control") or spell == "psychic_scream")
                    first = turn("thunderstorm", PASS if wait else spell)
                    if not wait and control:
                        # Hard control cast on the same turn stops the Shaman first, as it does a Druid's Typhoon.
                        assert not _has_effect(enemy, "thunderstorm") and not shaman.cooldowns.get("thunderstorm"), first
                        continue
                    assert enemy.res.hp == 500 and "Knocks the enemy away." in " ".join(first), first
                    lines = first
                    for number in range(wait):
                        lines = turn(PASS, spell if number == wait - 1 else PASS)
                    spoiled = wait < 2
                    assert any(line.endswith("Miss because of Thunderstorm!") for line in lines) == spoiled, (spell, wait, lines)
                    harmed = shaman.res.hp < 500 or any(effects.is_harmful_effect(fx) for fx in shaman.effects)
                    assert harmed != spoiled, (spell, wait, lines)
                    assert _has_effect(enemy, "thunderstorm") == (wait == 0)

            # The enemy's pets keep attacking, and what the enemy casts on themselves still works.
            _, shaman, warlock, turn = _duel(seat, "warlock")
            _add_pet(warlock, "imp")
            lines = turn("thunderstorm", "dark_pact")
            assert shaman.res.hp < 500 and effects.absorb_total(warlock) > 0, lines

            # A dodge avoids it, and a guarding boar takes it.
            _, _, mage, turn = _duel(seat, "mage")
            lines = turn("thunderstorm", "blink")
            assert not _has_effect(mage, "thunderstorm") and "Knocks the enemy" not in " ".join(lines), lines
            _, _, hunter, turn = _duel(seat, "hunter")
            _guard_with_boar(hunter)
            turn("thunderstorm")
            assert not _has_effect(hunter, "thunderstorm")
            assert any(_has_effect(pet, "thunderstorm") for pet in hunter.pets.values())

    # The panel says what it does, under the name of the cast.
    _, _, enemy, turn = _duel(1)
    turn("thunderstorm")
    rows = effects.build_effect_panel_payload(enemy)["debuffs_magical"]
    assert [row["name"] for row in rows] == ["Thunderstorm"] and rows[0]["description"] == "Blasted by Thunderstorm. Hostile casts will miss."


def scenario_cure_toxins_removes_poison_and_diseases() -> None:
    ability = ABILITIES["cure_toxins"]
    assert (ability["cost"], ability["cooldown"]) == ({"mp": 8}, 6)
    for seat in SEATS:
        left = set()
        for seed in range(20):
            _, shaman, enemy, turn = _duel(seat, "warlock", seed=seed)
            _infect(shaman, *DISEASES, "venom_flask", "corruption", source_sid=enemy.sid)
            _add_pet(shaman, "imp")
            pet = shaman.pets["imp"]
            _infect(pet, "frost_fever", source_sid=enemy.sid)
            lines = turn("cure_toxins")
            kept = [effect_id for effect_id in DISEASES if _has_effect(shaman, effect_id)]
            assert len(kept) == 1 and not _has_effect(shaman, "venom_flask"), lines
            assert _has_effect(shaman, "corruption") and _has_effect(pet, "frost_fever"), "Only the Shaman's own poisons and diseases"
            cast = next(line for line in lines if "cast Cure Toxins." in line)
            cured = cast.split("Cures ")[1].rstrip(".").split(", ")
            assert len(cured) == 3 and "Venom Flask" in cured, cast
            assert resolver.effect_name(kept[0]) not in cured and "Corruption" not in cured, cast
            # A cured effect is gone before it can tick.
            ticks = [line for line in lines if line.startswith(f"{participant_ref(shaman.sid)} suffers")]
            assert len(ticks) == 2 and not any(f"from {name}." in line for name in cured for line in ticks), lines
            left.add(kept[0])
        assert left == set(DISEASES), "Which disease stays is random"

        # With nothing to choose from, the cure takes what there is and rolls nothing.
        for found in ((), ("blood_plague",), ("frost_fever", "virulent_plague"), ("venom_flask",)):
            _, shaman, enemy, turn = _duel(seat)
            shaman.res.mp = 50
            _infect(shaman, *found, source_sid=enemy.sid)
            lines = turn("cure_toxins")
            assert not any(_has_effect(shaman, effect_id) for effect_id in found)
            assert ("There is nothing to cure." in " ".join(lines)) == (not found), lines
            assert shaman.res.mp == 50 - 8 + 3 and shaman.cooldowns["cure_toxins"], "It is paid for either way"
    _infect(shaman, "frost_fever", source_sid=enemy.sid)
    assert len(effects.dispel_random(shaman, {"poison": 1, "disease": 2}, None)) == 1, "No RNG without a choice"


def scenario_cure_toxins_resolves_after_the_opponent() -> None:
    """Like Mass Dispel, the cure waits for the opponent's cast and also removes what that cast brought. Both seats agree."""
    casts = {
        ("death_knight", "howling_blast"): "Frost Fever",
        ("death_knight", "blood_boil"): "Blood Plague",
        ("rogue", "venom_flask"): "Venom Flask",
    }
    with _fixed_rolls():
        for seat in SEATS:
            for (opponent, spell), name in casts.items():
                _, shaman, enemy, turn = _duel(seat, opponent)
                lines = turn("cure_toxins", spell)
                assert f"cast {ABILITIES[spell]['name']}." in lines[0] and lines[1].endswith(f"cast Cure Toxins. Cures {name}."), lines
                assert not any(fx.get("type") == "dot" for fx in shaman.effects), lines
                # It is gone before its first tick.
                assert not any(f"from {name}." in line for line in lines), lines

            # Apocalypse bursts the diseases first, so there is nothing left to cure.
            _, shaman, knight, turn = _duel(seat, "death_knight")
            _add_pet(knight, "ghoul", "ghoul")
            knight.pets["ghoul"].action_consumed = True
            _infect(shaman, "frost_fever", "blood_plague", source_sid=knight.sid)
            lines = turn("cure_toxins", "apocalypse")
            assert "bursting the diseases" in lines[0] and lines[1].endswith("There is nothing to cure."), lines

            # Two cures in one turn both work.
            _, first, second, turn = _duel(seat, "shaman")
            for shaman in (first, second):
                _infect(shaman, "frost_fever", source_sid=shaman.sid)
            assert sum("Cures Frost Fever." in line for line in turn("cure_toxins", "cure_toxins")) == 2

            # Hard control stops it like any other spell. A freeze that comes with a hit is too late.
            _, shaman, knight, turn = _duel(seat, "death_knight")
            _infect(shaman, "frost_fever", source_sid=knight.sid)
            turn("cure_toxins", "asphyxiate")
            assert _has_effect(shaman, "frost_fever") and not shaman.cooldowns.get("cure_toxins")
            _, shaman, enemy, turn = _duel(seat, "shaman")
            _infect(shaman, "frost_fever", source_sid=enemy.sid)
            lines = turn("cure_toxins", "frost_shock")
            assert not _has_effect(shaman, "frost_fever") and _has_effect(shaman, "frost_shock_freeze"), lines


def scenario_flame_dance_stacks_and_spends_one() -> None:
    """Up to 3 stacks. A Fire spell always gets 50%, never more, and uses one."""
    def stacks(shaman):
        effect = effects.get_effect(shaman, "flame_dance")
        return effects.effect_stack_count(effect) if effect else 0

    with _fixed_rolls(), _procs(0, 1.0):
        for seat in SEATS:
            for held in (1, 2, 3):
                _, shaman, enemy, turn = _duel(seat)
                effects.apply_effect_by_id(shaman, "flame_dance", overrides={"stacks": held})
                for left in range(held - 1, -1, -1):
                    before = enemy.res.hp
                    lines = turn("lava_lash")
                    assert before - enemy.res.hp == int((10 * 0.2 + 2) * 1.5) == 6, (held, left, lines)
                    assert sum(line.count("Empowered by Flame Dance!") for line in lines) == 1, lines
                    assert stacks(shaman) == left, (held, left)
                before = enemy.res.hp
                assert "Flame Dance" not in " ".join(turn("lava_lash")) and before - enemy.res.hp == 4

            # Flame Shock uses a stack and grants one, also at the maximum, and the timer starts again.
            for held, after in ((0, 1), (1, 1), (2, 2), (3, 3)):
                _, shaman, enemy, turn = _duel(seat)
                if held:
                    effects.apply_effect_by_id(shaman, "flame_dance", overrides={"stacks": held, "duration": 2})
                lines = turn("flame_shock")
                assert 500 - enemy.res.hp == (15 if held else 10), (held, lines)
                assert f"{participant_ref(shaman.sid)} has Flame Dance!" in lines, lines
                assert (stacks(shaman), _duration(shaman, "flame_dance")) == (after, 4), (held, lines)

            # Elemental Blast adds to a running stack. It is Nature, so it uses none.
            for held, after in ((1, 2), (2, 3), (3, 3)):
                _, shaman, enemy, turn = _duel(seat)
                effects.apply_effect_by_id(shaman, "flame_dance", overrides={"stacks": held, "duration": 2})
                turn("elemental_blast")
                assert 500 - enemy.res.hp == 12 and (stacks(shaman), _duration(shaman, "flame_dance")) == (after, 4)

    # A Fire spell that misses keeps its stack.
    with _fixed_rolls(chance=0):
        _, shaman, _, turn = _duel(1)
        effects.apply_effect_by_id(shaman, "flame_dance", overrides={"stacks": 2})
        turn("lava_lash")
        assert stacks(shaman) == 2
    row = next(row for row in effects.build_effect_panel_payload(shaman)["buffs_magical"] if row["name"] == "Flame Dance")
    assert row["stacks"] == 2 and row["description"].endswith("Each spell uses 1 stack."), row


def _check_shown_buff(match, player, name: str, before, changes: list, final) -> None:
    """Replay the serialized ``log_status`` cues of the latest turn in log order, for both viewers.

    A state is (stacks, turns) or None. ``changes`` lists (end of the text read so far, new state),
    and ``final`` is the authoritative panel after the turn. A cue may repeat a state, never undo it.
    """
    def read(panel):
        rows = [row for row in panel["buffs_magical"] if row["name"] == name]
        return (rows[0]["stacks"], rows[0]["duration"]) if rows else None

    for viewer in match.players:
        side = "you" if viewer == player.sid else "enemy"
        snap = SOCKETS.snapshot_for(match, viewer)
        seen, last = [], before
        for index, row in sorted(snap.get("log_status", {}).items()):
            for cue in row:
                if cue["side"] == side and read(cue["panel"]) != last:
                    last = read(cue["panel"])
                    seen.append((snap["log"][index][:cue["end"]], last))
        assert len(seen) == len(changes), (viewer, seen, changes)
        for (text, state), (suffix, wanted) in zip(seen, changes):
            assert text.endswith(suffix) and state == wanted, (viewer, text, state, suffix, wanted)
        assert read(snap[f"{side}_effect_panel"]) == final, (viewer, final)


def scenario_flame_dance_playback_keeps_a_renewed_stack() -> None:
    """Flame Shock uses a stack before it grants one, but the log tells the grant first. No later cue may undo it."""
    granted, used = "has Flame Dance!", "Empowered by Flame Dance!"

    def dance(seat, opponent="warrior", *, held, duration):
        match, shaman, _, turn = _duel(seat, opponent)
        if held:
            effects.apply_effect_by_id(shaman, "flame_dance", overrides={"stacks": held, "duration": duration})
        return match, shaman, turn, (held, duration) if held else None

    for seat in SEATS:
        with _fixed_rolls():
            for lava in (0, 1.0):
                with _procs(lava, 0, ability_id="flame_shock"):
                    for held, after in ((0, 1), (1, 1), (2, 2), (3, 3)):
                        for duration in (5, 2, 1):
                            match, shaman, turn, before = dance(seat, held=held, duration=duration)
                            lines = turn("flame_shock")
                            me = participant_ref(shaman.sid)
                            assert lines[:-1] == [f"{me} has Lava Surge!"] * bool(lava) + [f"{me} {granted}"], lines
                            assert (used in lines[-1]) == bool(held), lines
                            # A buff that was still fresh looks the same once it is renewed.
                            changes = [(granted, (after, 5))] if before != (after, 5) else []
                            _check_shown_buff(match, shaman, "Flame Dance", before, changes, (after, 4))
                            surge = ([("has Lava Surge!", (1, 3))], (1, 2)) if lava else ([], None)
                            _check_shown_buff(match, shaman, "Lava Surge", None, *surge)

            # Lava Lash grants nothing. Its one stack goes with the words that say so, and the timer runs on.
            for held in (1, 2, 3):
                match, shaman, turn, before = dance(seat, held=held, duration=4)
                effects.apply_effect_by_id(shaman, "lava_surge")
                turn("lava_lash")
                left = held - 1
                _check_shown_buff(match, shaman, "Flame Dance", before, [(used, (left, 4) if left else None)],
                                  (left, 3) if left else None)
                _check_shown_buff(match, shaman, "Lava Surge", (1, 3), [("Empowered by Lava Surge!", None)], None)

            # Elemental Blast uses none. It adds its stack at the reminder, and changes nothing without the proc.
            for flame, held in ((1.0, 0), (1.0, 1), (1.0, 2), (0, 2)):
                with _procs(0, flame):
                    match, shaman, turn, before = dance(seat, held=held, duration=2)
                    turn("elemental_blast")
                _check_shown_buff(match, shaman, "Flame Dance", before, [(granted, (held + 1, 5))] if flame else [],
                                  (held + 1, 4) if flame else (held, 1))

        # A miss and a dodge keep the stack. An immune hit uses it and grants nothing.
        for spell in ("flame_shock", "lava_lash"):
            for opponent, defense, chance, spent in (
                ("warrior", PASS, 0, 0), ("mage", "blink", 100, 0), ("hunter", "turtle", 100, 0),
                ("paladin", "divine_shield", 100, 1), ("mage", "iceblock", 100, 1),
            ):
                for held in (1, 2, 3):
                    with _fixed_rolls(chance=chance):
                        match, shaman, turn, before = dance(seat, opponent, held=held, duration=4)
                        text = " ".join(turn(spell, defense))
                    left = held - spent
                    assert granted not in text and text.count(used) == spent, text
                    _check_shown_buff(match, shaman, "Flame Dance", before,
                                      [(used, (left, 4) if left else None)] if spent else [], (left, 3) if left else None)

    # A real duel: Elemental Blast grants Flame Dance, and Flame Shock renews it on the next turn.
    match = make_match("shaman", "warrior", seed=3)
    shaman, _ = _player_states(match)
    submit_turn(match, "elemental_blast", PASS)
    _check_shown_buff(match, shaman, "Flame Dance", None, [(granted, (1, 5))], (1, 4))
    submit_turn(match, "flame_shock", PASS)
    assert used in " ".join(_turn_lines(match, 2))
    _check_shown_buff(match, shaman, "Flame Dance", (1, 4), [(granted, (1, 5))], (1, 4))


def scenario_stolen_shaman_casts_without_their_class() -> None:
    """A thief gets the hit, the longer buff and the cure, but neither the Shaman's procs nor Mana they cannot hold."""
    with _fixed_rolls(), _procs(1.0, 1.0):
        for seat in SEATS:
            # Thunderstorm spoils the theft itself, as Typhoon does.
            _, _, knight, turn = _duel(seat, "death_knight")
            knight.res.runic_power = 50
            assert "Miss because of Thunderstorm!" in " ".join(turn("thunderstorm", "dark_simulacrum")) and not _has_effect(knight, "dark_simulacrum")

            for stolen in ("elemental_blast", "elemental_insight", "cure_toxins"):
                _, shaman, knight, turn = _duel(seat, "death_knight")
                knight.res.runic_power = 50
                turn(stolen, "dark_simulacrum")
                effects.apply_effect_by_id(knight, GUIDANCE)
                _infect(knight, "venom_flask", source_sid=shaman.sid)
                lines = " ".join(turn(PASS, "dark_simulacrum"))
                assert f"cast {ABILITIES[stolen]['name']}." in lines, lines
                assert not _has_effect(knight, "lava_surge") and not _has_effect(knight, "flame_dance")
                assert knight.res.mp == 0 and "Restores" not in lines, lines
                assert _has_effect(knight, "venom_flask") == (stolen != "cure_toxins")
                assert _duration(knight, GUIDANCE) == (2 if stolen == "cure_toxins" else 3), lines


def scenario_ancestral_guidance_buff_and_shield_have_their_own_rows() -> None:
    def rows(match, shaman):
        """Name to remaining turns of both rows, the same for both viewers."""
        seen = []
        for viewer in match.players:
            side = "you" if viewer == shaman.sid else "enemy"
            panel = SOCKETS.snapshot_for(match, viewer)[side + "_effect_panel"]["buffs_magical"]
            assert all(row["description"] for row in panel)
            seen.append({row["name"]: row["duration"] for row in panel if row["name"].startswith("Ancestral Guidance")})
        assert seen[0] == seen[1]
        return seen[0]

    for seat in SEATS:
        with _fixed_rolls():
            match, shaman, enemy, turn = _duel(seat)
            turn(GUIDANCE)
            assert rows(match, shaman) == {"Ancestral Guidance": 2, "Ancestral Guidance Shield": 1}
            # Playback shows the buff at its cast and the shield only at its own line.
            for viewer in match.players:
                snap = SOCKETS.snapshot_for(match, viewer)
                shown = [[row["name"] for row in cue["panel"]["buffs_magical"]] for cues in snap["log_status"].values() for cue in cues]
                assert shown == [["Ancestral Guidance"], ["Ancestral Guidance", "Ancestral Guidance Shield"]], shown
            # The hit uses up the whole shield. The buff stays and grants the next one.
            enemy.stats["atk"] = 100
            turn(PASS, "basic_attack")
            assert shaman.res.hp < 500 and rows(match, shaman) == {"Ancestral Guidance": 1, "Ancestral Guidance Shield": 1}
            effects.remove_effect(shaman, "ancestral_guidance_shield")
            shaman.res.absorbs.clear()
            assert rows(match, shaman) == {"Ancestral Guidance": 1}
            # The buff ends before its last shield does.
            turn(PASS)
            assert rows(match, shaman) == {"Ancestral Guidance Shield": 1}
            turn(PASS)
            assert rows(match, shaman) == {}


def scenario_missed_lava_lash_shows_the_die_it_used() -> None:
    for seat in SEATS:
        for stacks, die, chance, outcome in ((0, "d4", 0, "Miss!"), (1, "d6", 0, "Miss!"), (0, "d4", 100, "Deals "), (1, "d6", 100, "Deals ")):
            rolled = []
            with (
                patch.object(resolver, "roll", lambda die, _rng, sink=rolled: sink.append(die) or int(die[1:])),
                patch.object(resolver, "hit_chance", lambda *_, chance=chance: chance),
            ):
                match, shaman, enemy, turn = _duel(seat)
                if stacks:
                    effects.apply_effect_by_id(shaman, "lava_surge")
                line, = turn("lava_lash")
            # The last die is the one that counts, and the only one shown.
            assert rolled == (["d4", "d6"] if stacks else ["d4"]), rolled
            assert line.count("Roll ") == 1 and f"Roll {die} = {die[1:]}. {outcome}" in line, line
            assert line.count("Empowered by Lava Surge!") == stacks and not _has_effect(shaman, "lava_surge")
            expected = 0 if not chance else (15 + 6 if stacks else 2 + 4)
            assert enemy.res.hp == 500 - expected, line


def scenario_chain_lightning_damage() -> None:
    ability = ABILITIES["chain_lightning"]
    assert (ability["cost"], ability["cooldown"], ability["subschool"]) == ({"mp": 10}, 8, "nature")
    assert (ability["scaling"], ability["dice"]["type"], ability["target_mode"]) == ({"int": 0.9}, "d6", "aoe_enemy")
    for seat in SEATS:
        with _fixed_rolls():
            match, shaman, enemy, turn = _duel(seat, "warlock")
            _add_pet(enemy, "imp", "imp")
            imp = enemy.pets["imp"]
            imp.hp = imp.hp_max = 100
            enemy.stats["magic_resist"] = 0
            lines = turn("chain_lightning")
            # The same 0.9 x 10 + 2 for everyone, before their own defenses.
            assert enemy.res.hp == 500 - 11 and imp.hp == 100 - _expected_mitigated(11, imp.stats["def"]), lines


def scenario_knocked_back_status() -> None:
    """Typhoon and Thunderstorm share one status text, from their own word until the effect is gone."""
    for caster_class, ability_id, effect_id, words in (
        ("shaman", "thunderstorm", "thunderstorm", "Knocks the enemy away."),
        ("druid", "typhoon", "typhoon_disoriented", "Blasts enemy away."),
    ):
        for seat in SEATS:
            match = make_match(*(caster_class, "druid")[::seat])
            caster, target = _player_states(match)[::seat]
            if caster_class == "druid":
                effects.apply_form(caster, "moonkin_form")
            effects.apply_form(target, "cat_form")

            def labels():
                """What both viewers see on the target, highest priority first."""
                seen = []
                for viewer in match.players:
                    side = "you" if viewer == target.sid else "enemy"
                    status = sorted(SOCKETS.snapshot_for(match, viewer)[side + "_effects"], key=lambda fx: -fx["display"]["priority"])
                    seen.append([(fx["display"]["label"], fx["source_class_id"]) for fx in status])
                assert seen[0] == seen[1]
                return seen[0]

            submit_turn(match, *(ability_id, PASS)[::seat])
            assert labels() == [("Knocked Back", caster_class), ("Cat Form", "druid")]
            for viewer in match.players:
                side = "you" if viewer == target.sid else "enemy"
                snap = SOCKETS.snapshot_for(match, viewer)
                (index, cue), = [(index, cue) for index, cues in snap["log_status"].items() for cue in cues if cue["side"] == side]
                assert snap["log"][index][:cue["end"]].endswith(words)
                assert "Knocked Back" in [fx["display"]["label"] for fx in cue["effects"]]
                row, = snap[side + "_effect_panel"]["debuffs_magical"]
                assert (row["name"], row["duration"]) == (effects.EFFECT_TEMPLATES[effect_id]["name"], 1) and row["description"]
            submit_turn(match, PASS, PASS)
            assert labels() == [("Cat Form", "druid")] and not _has_effect(target, effect_id)

            # Crowd control matters more. Removing the effect takes its text away at once.
            effects.apply_effect_by_id(target, effect_id, overrides={"source_sid": caster.sid})
            effects.apply_effect_by_id(target, "stunned", overrides={"source_sid": caster.sid})
            assert [label for label, _ in labels()] == ["Stunned", "Knocked Back", "Cat Form"]
            effects.remove_effect(target, effect_id)
            assert "Knocked Back" not in dict(labels())
