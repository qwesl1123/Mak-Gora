"""The Spirit Link Totem: one exact, even split of HP per turn, and how it meets the rest of the game."""
from __future__ import annotations

from html import unescape
import re

from harness import (
    ABILITIES,
    PETS,
    SOCKETS,
    _assert_invariants,
    _detect_duel_html_path,
    _player_states,
    _turn_lines,
    effects,
    make_match,
    resolver,
)
from games.duel.engine.combat_log import participant_ref
from games.duel.engine.models import combat_totals_entry
from .helpers import _active_pet, _add_pet
from .test_death_knight import _fixed_rolls


PASS = "pass_turn"
LINK = "spirit_link_totem"
SEATS = (1, -1)


def _duel(seat: int, opponent: str = "mage", enemy_items=None):
    """A duel with the Shaman (95 max HP) as player 1 (seat 1) or player 2 (seat -1)."""
    match = make_match(*("shaman", opponent)[::seat], *(None, enemy_items)[::seat])
    shaman, enemy = _player_states(match)[::seat]
    for player in (shaman, enemy):
        player.stats.update(crit=0, eva=0, magic_resist=0, physical_reduction=0, **{"def": 0})
    enemy.res.hp = enemy.res.hp_max = 500
    effects.remove_stealth(enemy)

    def turn(action: str = PASS, other: str = PASS) -> list[str]:
        for player, ability_id in ((shaman, action), (enemy, other)):
            match.submitted[player.sid] = resolver.normalize_player_action({"ability_id": ability_id})
        before = match.turn, match.log.sequence
        assert resolver.resolve_turn(match)
        # A lethal hit may leave the loser below 0 HP.
        _assert_invariants(match, *before, allow_overkill=True)
        return [line for line in _turn_lines(match, match.turn)
                if not line.endswith(("Passes the turn.", " can use Astral Shift!"))]

    return match, shaman, enemy, turn


def _linked(player, hp: int, totem_hp: int):
    """Give the player a fresh totem, and both of them this HP."""
    _add_pet(player, LINK, LINK)
    totem = player.pets[LINK]
    totem.duration = PETS[LINK]["duration"]
    player.res.hp, totem.hp = hp, totem_hp
    return totem


def _transfers(lines: list[str]) -> list[str]:
    return [line for line in lines if " transfers " in line]


def _to_owner(player, amount: int) -> str:
    return f"Spirit Link Totem transfers {amount} HP to {participant_ref(player.sid)}."


def _to_totem(player, amount: int) -> str:
    return f"{participant_ref(player.sid)} transfers {amount} HP to Spirit Link Totem."


def _dot(player, source, tick: int) -> None:
    effects.apply_effect_by_id(player, "corruption", overrides={
        "duration": 5, "tick_damage": tick, "source_sid": source.sid})


def scenario_spirit_link_totem_definition_and_codex() -> None:
    ability, totem = ABILITIES[LINK], PETS[LINK]
    assert ability["name"] == totem["name"] == "Spirit Link Totem"
    assert (ability["cost"], ability["cooldown"], ability["classes"]) == ({"mp": 10}, 25, ["shaman"])
    assert (ability["school"], ability["subschool"]) == ("magical", "nature")
    assert (totem["hp"], totem["duration"], totem["max_count"], totem["entity_type"]) == (100, 3, 1, "totem")
    assert not any(totem["stats"].values())

    for seat in SEATS:
        match, shaman, _, turn = _duel(seat)
        mana = shaman.res.mp = 50
        # The refill at the end of the turn is the same as on a turn without a cast.
        other, idle, _, idle_turn = _duel(seat)
        idle.res.mp = mana
        idle_turn()
        effects_before = list(shaman.effects)
        lines = turn(LINK)
        assert lines == [
            f"{participant_ref(shaman.sid)} uses their bare hands to cast Spirit Link Totem. summons Spirit Link Totem."
        ], lines
        assert idle.res.mp - shaman.res.mp == 10
        assert resolver.action_submission_error(shaman, match.state[match.players[0]], LINK) is not None, "on cooldown"
        assert shaman.effects == effects_before, "the totem is no effect on its owner"
        [pet] = SOCKETS.snapshot_for(match, shaman.sid)["you_pets"]
        assert (pet["name"], pet["hp"], pet["hp_max"], pet["entity_type"]) == ("Spirit Link Totem", 100, 100, "totem")

    page = _detect_duel_html_path().read_text(encoding="utf-8")
    cards = re.findall(r'<div class="doc-item">\s*<h4>([^<]+)</h4>(.*?)</div>', page, re.S)
    names = [name for name, _ in cards]
    assert names[names.index("Capacitor Totem") + 1] == "Spirit Link Totem"
    text = " ".join(unescape(re.sub(r"<[^>]+>", " ", dict(cards)["Spirit Link Totem"])).split())
    assert text == (
        "Cost: 10 Mana | Cooldown: 25 Command: spirit_link_totem "
        "Summons a 3-turn totem with 100 HP. At the end of each turn, your HP and the totem's are added up and split "
        "evenly, so HP can flow either way. Shields are not shared. It cannot save you once you are at 0 HP. "
        "Totems are immune to crowd control."
    ), text
    icons = {kind for kind, listed in re.findall(r'^        "([\w -]+)": \[(.*?)\],$', page, re.M) if '"Spirit Link Totem"' in listed}
    assert icons == {"Healing", "Defensive", "Summon"}, icons


def scenario_spirit_link_splits_evenly() -> None:
    for seat in SEATS:
        for hp, totem_hp, after, totem_after in (
            (40, 100, 70, 70),
            (41, 100, 71, 70),   # 141: the Shaman gets the odd one.
            (70, 41, 56, 55),    # 111: also when the Shaman gives.
            (1, 1, 1, 1),
            (94, 100, 95, 99),   # 97 each is over the Shaman's 95, so the rest stays with the totem.
            (95, 100, 95, 100),  # Both full.
            (51, 50, 51, 50),    # Already as even as it gets.
            (50, 51, 51, 50),
        ):
            case = (seat, hp, totem_hp)
            _, shaman, _, turn = _duel(seat)
            totem = _linked(shaman, hp, totem_hp)
            lines = turn()
            assert (shaman.res.hp, totem.hp) == (after, totem_after), (case, shaman.res.hp, totem.hp)
            expected = [_to_owner(shaman, after - hp)] if after > hp else [_to_totem(shaman, hp - after)] if after < hp else []
            assert lines == expected, (case, lines)

        # The Shaman cast it, so the totem shares on that same turn.
        _, shaman, _, turn = _duel(seat)
        shaman.res.hp = 40
        assert turn(LINK)[1:] == [_to_owner(shaman, 30)]
        assert (shaman.res.hp, _active_pet(shaman, LINK).hp) == (70, 70)


def scenario_spirit_link_balances_three_times() -> None:
    for seat in SEATS:
        _, shaman, _, turn = _duel(seat)
        dies = f"{participant_ref(shaman.sid)}'s Spirit Link Totem dies."
        shaman.res.hp = 40
        assert turn(LINK)[1:] == [_to_owner(shaman, 30)]
        shaman.res.hp = 20  # With 70 in the totem.
        assert turn() == [_to_owner(shaman, 25)] and shaman.res.hp == 45
        shaman.res.hp = 25  # With 45 in the totem.
        assert turn() == [_to_owner(shaman, 10), dies]
        # The 35 HP that the totem still held are lost.
        assert shaman.res.hp == 35 and not shaman.pets
        shaman.res.hp = 10
        assert turn() == [] and shaman.res.hp == 10


def scenario_spirit_link_takes_hp_as_a_cost() -> None:
    for seat in SEATS:
        match, shaman, enemy, turn = _duel(seat)
        totem = _linked(shaman, 70, 20)
        effects.apply_effect_by_id(shaman, "ice_barrier")
        effects.add_absorb(shaman, 12, source_name="Ice Barrier", effect_id="ice_barrier")
        lines = turn()
        # The shield makes Ancestral Knowledge heal 3% of 95, so 72 and 20 are shared.
        assert _transfers(lines) == [_to_totem(shaman, 26)], lines
        assert (shaman.res.hp, totem.hp) == (46, 46)
        assert effects.absorb_total(shaman) == 12, "HP that is given goes past the shield"
        assert shaman.last_two_turns_damage == (0, 0), "nothing for Death Strike"
        for player, healing in ((shaman, 2), (enemy, 0)):
            totals = combat_totals_entry(match.combat_totals, player.sid)
            assert (totals["damage"], totals["healing"], totals["pet_healing"], totals["pet_overhealing"]) == (0, healing, 0, 0)

        # A bear gains Rage from damage, but not from this.
        _, _, bear, turn = _duel(seat, "druid")
        effects.apply_form(bear, "bear_form")
        totem = _linked(bear, 90, 20)
        rage = bear.res.rage = 10
        assert turn() == [_to_totem(bear, 35)]
        assert (bear.res.hp, totem.hp, bear.res.rage) == (55, 55, rage)


def scenario_spirit_link_comes_after_damage_and_healing() -> None:
    for seat in SEATS:
        _, shaman, enemy, turn = _duel(seat)
        totem = _linked(shaman, 50, 100)
        _dot(shaman, enemy, 10)
        effects.apply_effect_by_id(shaman, "healing_stream", overrides={"duration": 3, "regen": {"hp": 6}})
        lines = turn()
        # 50 - 10 + 6 is 46, and 146 in two halves is 73.
        assert (shaman.res.hp, totem.hp) == (73, 73), lines
        assert len(lines) == 3 and lines[2] == _to_owner(shaman, 27), lines
        assert sorted("10 Shadow damage" in line for line in lines[:2]) == sorted("6 HP" in line for line in lines[:2]) == [False, True]

        # The Shaman's own cast of Healing Stream, whatever it heals for.
        _, shaman, enemy, turn = _duel(seat)
        totem = _linked(shaman, 50, 100)
        _dot(shaman, enemy, 10)
        lines = turn("healing_stream")
        healed = sum(int(amount) for line in lines[1:] for amount in re.findall(r"recovers (\d+) HP", line))
        total = 50 - 10 + healed + 100
        assert healed > 0 and lines[-1] == _transfers(lines)[0], lines
        assert (shaman.res.hp, totem.hp) == (total - total // 2, total // 2), lines

        # Chaos Bane is the last damage of a turn. It also hits the totem.
        _, shaman, _, turn = _duel(seat, "warrior", {"weapon": "shadowmourne"})
        for _ in range(4):
            turn()
        totem = _linked(shaman, 90, 100)
        lines = turn()
        hits = [i for i, line in enumerate(lines) if "Chaos Bane" in line]
        assert any("Spirit Link Totem" in lines[i] for i in hits), lines
        assert _transfers(lines) and lines.index(_transfers(lines)[0]) > max(hits), lines
        assert shaman.res.hp - totem.hp in (0, 1) and shaman.res.hp + totem.hp < 190, lines


def scenario_spirit_link_cannot_save_the_dying() -> None:
    with _fixed_rolls():
        for seat in SEATS:
            for hp, action, tick in (
                (1, "fireball", 0),  # A direct hit.
                (10, PASS, 10),      # Damage over time, to exactly 0 HP.
                (4, PASS, 10),       # And below.
            ):
                case = (seat, hp, action)
                match, shaman, enemy, turn = _duel(seat)
                totem = _linked(shaman, hp, 60)
                if tick:
                    _dot(shaman, enemy, tick)
                lines = turn(PASS, action)
                assert shaman.res.hp <= 0 and totem.hp == 60, (case, shaman.res.hp, totem.hp)
                assert not _transfers(lines), (case, lines)
                assert match.phase == "ended" and match.winner == enemy.sid, case
                assert combat_totals_entry(match.combat_totals, shaman.sid)["pet_healing"] == 0, case

            # With 1 HP left, the Shaman lives and shares.
            _, shaman, enemy, turn = _duel(seat)
            totem = _linked(shaman, 11, 60)
            _dot(shaman, enemy, 10)
            assert _transfers(turn()) == [_to_owner(shaman, 30)]
            assert (shaman.res.hp, totem.hp) == (31, 30)


def scenario_spirit_link_totem_under_area_attacks() -> None:
    # Every die shows 2. Blood Boil hits for 11 * 0.4 + 2 = 6, and its Blood Plague ticks for 11 * 0.2 + 2 = 4.
    with _fixed_rolls():
        for seat in SEATS:
            # A totem is in place before the enemy's attack of the same turn.
            _, shaman, _, turn = _duel(seat, "death_knight")
            shaman.res.hp = 60
            lines = turn(LINK, "blood_boil")
            totem = _active_pet(shaman, LINK)
            assert effects.has_effect(totem, "blood_plague"), lines
            # 60 - 10 and 100 - 10 are 140.
            assert (shaman.res.hp, totem.hp) == (70, 70), lines
            assert lines[-1] == _to_owner(shaman, 20), lines

            # Killed by the hit, or by the disease after it: nothing is shared.
            for totem_hp in (5, 8):
                _, shaman, _, turn = _duel(seat, "death_knight")
                _linked(shaman, 60, totem_hp)
                lines = turn(PASS, "blood_boil")
                assert shaman.res.hp == 50 and not shaman.pets, (totem_hp, lines)
                assert not _transfers(lines), lines
                assert lines.count(f"{participant_ref(shaman.sid)}'s Spirit Link Totem dies.") == 1, lines

            # Single attacks pass the totem by.
            _, shaman, _, turn = _duel(seat)
            totem = _linked(shaman, 90, 80)
            lines = turn(PASS, "fireball")
            hit = 170 - shaman.res.hp - totem.hp
            assert 0 < hit < 10 and f"Deals {hit} Fire damage." in lines[0], lines
            assert _transfers(lines) == [_to_totem(shaman, 90 - hit - shaman.res.hp)], lines


def scenario_spirit_link_with_cyclone_and_mindgames() -> None:
    with _fixed_rolls():
        for seat in SEATS:
            # Cyclone lands before the balance and holds it back. The totem's turns still count.
            _, shaman, druid, turn = _duel(seat, "druid")
            shaman.res.hp = 40
            assert _transfers(turn(LINK)) == [_to_owner(shaman, 30)]
            shaman.res.hp = 20
            effects.apply_form(druid, "moonkin_form")
            for left in (1, 0):
                lines = turn(PASS, "cyclone" if left else PASS)
                assert effects.has_flag(shaman, "cycloned") and not _transfers(lines), lines
                assert shaman.res.hp == 20 and len(shaman.pets) == left, lines

            # Out of the Cyclone, a totem that still stands goes on.
            _, shaman, _, turn = _duel(seat)
            totem = _linked(shaman, 40, 100)
            effects.apply_effect_by_id(shaman, "cyclone", overrides={"duration": 1})
            assert not _transfers(turn()) and (shaman.res.hp, totem.hp) == (40, 100)
            assert turn() == [_to_owner(shaman, 30)]

            # The totem does it, not the Shaman, so Mindgames twists neither direction.
            for hp, totem_hp, line, pet_healing in ((40, 100, _to_owner, 30), (80, 20, _to_totem, 0)):
                match, shaman, priest, turn = _duel(seat, "priest")
                totem = _linked(shaman, hp, totem_hp)
                lines = turn(PASS, "mindgames")
                assert "Assaults the enemy's mind." in lines[0], lines
                assert lines[1:] == [line(shaman, 30)], lines
                assert shaman.res.hp == totem.hp == (hp + totem_hp) // 2
                for player, expected in ((shaman, pet_healing), (priest, 0)):
                    totals = combat_totals_entry(match.combat_totals, player.sid)
                    assert totals == {"damage": 0, "healing": 0, "pet_healing": expected,
                                      "overhealing": 0, "pet_overhealing": 0}, totals


def scenario_spirit_link_after_astral_shift() -> None:
    for seat in SEATS:
        _, shaman, _, turn = _duel(seat)
        shaman.res.hp = 40
        turn("astral_shift")
        # 39 HP become the shield. Ancestral Knowledge then heals 2 of the 95 HP each turn.
        assert (shaman.res.hp, effects.absorb_total(shaman)) == (3, 39)
        lines = turn(LINK)
        # 5 and 100 HP.
        assert _transfers(lines) == [_to_owner(shaman, 48)], lines
        assert (shaman.res.hp, _active_pet(shaman, LINK).hp) == (53, 52)
        assert effects.absorb_total(shaman) == 39, "the shield is not shared"


def scenario_stolen_spirit_link_serves_the_thief() -> None:
    steal = "dark_simulacrum"
    for seat in SEATS:
        match, shaman, knight, turn = _duel(seat, "death_knight")
        knight.res.hp_max = knight.res.hp = 110
        knight.res.runic_power = 10
        lines = turn(LINK, steal)
        assert any("stealing Spirit Link Totem!" in line for line in lines), lines
        shaman.res.hp, knight.res.hp = 30, 40
        lines = turn(PASS, steal)
        assert any(line.startswith(participant_ref(knight.sid)) and
                   line.endswith("to cast Spirit Link Totem. summons Spirit Link Totem.") for line in lines), lines
        # Each shares with their own totem, in player order: 30 + 100 and 40 + 100.
        both = [_to_owner(shaman, 35), _to_owner(knight, 30)]
        assert _transfers(lines) == both[::seat], lines
        ours, theirs = _active_pet(shaman, LINK), _active_pet(knight, LINK)
        assert (shaman.res.hp, ours.hp, knight.res.hp, theirs.hp) == (65, 65, 70, 70)
        assert [combat_totals_entry(match.combat_totals, player.sid)["pet_healing"] for player in (shaman, knight)] == [35, 30]

        # The Death Knight's 110 max HP is above the totem's 100: 205 is 100 for the totem and 105 for them.
        knight.res.hp, theirs.hp = 110, 95
        shaman.pets.clear()
        assert _transfers(turn()) == [_to_totem(knight, 5)]
        assert (knight.res.hp, theirs.hp) == (105, 100)
        assert knight.last_two_turns_damage == (0, 0)
        # A full totem takes no more, and there is no line.
        assert _transfers(turn()) == [] and knight.res.hp == 105 and not knight.pets


def scenario_spirit_link_log_line_and_cue() -> None:
    for seat in SEATS:
        for thief in (False, True):
            for hp, totem_hp, after in ((40, 100, 70), (80, 20, 50)):
                match, shaman, knight, turn = _duel(seat, "death_knight")
                owner = knight if thief else shaman
                owner.res.hp_max = 95
                _linked(owner, hp, totem_hp)
                turn()
                for viewer in match.players:
                    name = ("Death Knight" if thief else "Shaman") + ("(you)" if viewer == owner.sid else "")
                    gains = after > hp
                    line = (f"Spirit Link Totem transfers 30 HP to {name}." if gains
                            else f"{name} transfers 30 HP to Spirit Link Totem.")
                    snap = SOCKETS.snapshot_for(match, viewer)
                    row = snap["log"].index(line)
                    # One cue for both bars. The text before it ends at "transfers", right before the number.
                    [cue] = snap["log_resources"][row]
                    assert list(snap["log_resources"]) == [row] and row not in snap.get("log_status", {})
                    assert line[:cue["end"]] == line[:line.index(" 30 HP")], (line, cue)
                    assert cue["side"] == ("you" if viewer == owner.sid else "enemy")
                    assert (cue["res"]["hp"], cue["res"]["hp_max"]) == (after, 95)
                    assert cue["event"] == {
                        "kind": "healing", "by": "death_knight" if thief else "shaman",
                        "link": {"id": LINK, "name": "Spirit Link Totem", "hp": [totem_hp, after], "hp_max": 100},
                    }, cue
                    [pet] = snap["you_pets" if viewer == owner.sid else "enemy_pets"]
                    assert (pet["id"], pet["hp"]) == (LINK, after)
                totals = combat_totals_entry(match.combat_totals, owner.sid)
                assert (totals["pet_healing"], totals["healing"], totals["damage"]) == (30 if after > hp else 0, 0, 0)
