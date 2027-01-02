"""The pets during a turn: what the cues of the log say word by word, against the pets that the snapshots show."""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import json
import random
import re
from types import SimpleNamespace

import path_discovery
from harness import (
    ABILITIES,
    CLASSES,
    PETS,
    SOCKETS,
    _detect_duel_html_path,
    _player_states,
    effects,
    make_match,
    resolver,
    submit_turn,
)
from games.duel.content.items import ITEMS
from games.duel.engine import pet_ai
from .helpers import _add_pet


PASS = "pass_turn"
SEATS = (1, -1)
RECIPE = "See 'Pets during combat log playback' in AGENTS.md."


def _visible(text: str) -> str:
    return re.sub(r"\[\[(?:fx:\w+|/fx)\]\]", "", text)


class _Turn:
    """One turn as one viewer sees it. `steps` has every pet cue in the order of the log, with the pets right after it.

    The pets are filed by their owner's SID, so that both viewers can be compared.
    """

    def __init__(self, before: dict, after: dict, viewer: str, players: list[str]):
        owners = {"you": viewer, "enemy": next(sid for sid in players if sid != viewer)}
        self.before = {sid: {pet["id"]: pet for pet in before[f"{side}_pets"]} for side, sid in owners.items()}
        self.after = {sid: {pet["id"]: pet for pet in after[f"{side}_pets"]} for side, sid in owners.items()}
        self.pets = deepcopy(self.before)
        first = max(0, before["log_length"] + 1 - after["log_start"])
        self.log = [_visible(line).replace("(you)", "") for line in after["log"][first:]]
        self.steps, self.links = [], []
        assert all(index >= first for index in after.get("log_pets", {})), "a cue of an older turn is still sent"
        assert all(after.get("log_pets", {"none": 1}).values()), "an empty list is sent"
        for index, raw in enumerate(after["log"][first:]):
            line = _visible(raw)
            cues = [(cue["end"], 0, cue) for cue in after.get("log_pets", {}).get(first + index, [])]
            cues += [(cue["end"], 1, cue) for cue in after.get("log_resources", {}).get(first + index, []) if "link" in (cue.get("event") or {})]
            assert cues == sorted(cues, key=lambda cue: cue[:2]), f"{line}: the cues are out of order"
            for end, linked, cue in cues:
                assert 0 <= end <= len(line), f"{line}: a cue is at {end}"
                pets = self.pets[owners[cue["side"]]]
                if linked:
                    link = cue["event"]["link"]
                    assert pets[link["id"]]["hp"] == link["hp"][0], f"{line}: the link begins at {link['hp'][0]} HP, not {pets[link['id']]['hp']}"
                    pets[link["id"]] = {**pets[link["id"]], "hp": link["hp"][1]}
                    self.links.append(link)
                    op = "link"
                    target = link["id"]
                else:
                    op, target = cue["op"], cue["id"]
                    assert set(cue) <= {"end", "side", "id", "op", "pet", "changes", "event"}, cue
                    if op == "create":
                        assert cue["pet"]["id"] == target
                        pets[target] = cue["pet"]
                    else:
                        assert target in pets, f"{line}: {op} of {target}, which isn't there"
                        if op == "remove":
                            del pets[target]
                        else:
                            assert op == "update" and cue["changes"], cue
                            assert any(pets[target][key] != value for key, value in cue["changes"].items()), f"{line}: a cue without a change"
                            pets[target] = {**pets[target], **cue["changes"]}
                            assert 0 <= pets[target]["hp"] <= max(pets[target]["hp_max"], self.before.get(owners[cue["side"]], {}).get(target, {}).get("hp", 0)), f"{line}: {pets[target]['hp']} HP"
                self.steps.append(SimpleNamespace(
                    row=index, line=self.log[index], said=line[:end].replace("(you)", ""), owner=owners[cue["side"]], op=op, id=target,
                    event=cue.get("event") or {}, changes=cue.get("changes", {}), pet=pets.get(target), pets=deepcopy(self.pets)))
        self.silent = [
            (pet_id, key, pets[pet_id][key], value)
            for sid, pets in self.pets.items() if set(pets) == set(self.after[sid])
            for pet_id, pet in self.after[sid].items() for key, value in pet.items() if pets[pet_id][key] != value
        ]

    def settles(self, about: str = "") -> None:
        """Everything has been told, except a refill at the end of the turn and a status that ran out."""
        for sid, pets in self.pets.items():
            assert set(pets) == set(self.after[sid]), (
                f"{about}: the log ends with the pets {sorted(pets)}, the turn with {sorted(self.after[sid])}. {RECIPE}\n" + "\n".join(self.log))
        for pet_id, key, told, final in self.silent:
            refill = key in ("mp", "energy") and final > told
            refill |= key == "primary_resource" and final["id"] in ("mp", "energy") and final["value"] > told["value"]
            over = key == "statuses" and all(status in told for status in final)
            assert refill or over, f"{about}: {key} of {pet_id} goes from {told} to {final} without a word. {RECIPE}\n" + "\n".join(self.log)

    def step(self, op: str, text: str = "", **event):
        found = [step for step in self.steps if step.op == op and text in step.line and all(step.event.get(key) == value for key, value in event.items())]
        assert len(found) == 1, (op, text, event, [(step.op, step.line, step.event) for step in self.steps], self.log)
        return found[0]

    def line(self, text: str) -> int:
        found = [index for index, line in enumerate(self.log) if text in line]
        assert len(found) == 1, (text, self.log)
        return found[0]


def _play(match, first: str, second: str, about: str = "", *, allow_overkill: bool = False) -> _Turn:
    """Plays one turn, checks what both viewers are told and gives the view of the first player."""
    before = [SOCKETS.snapshot_for(match, sid) for sid in match.players]
    submit_turn(match, first, second, allow_overkill=allow_overkill)
    turns = []
    for sid, old in zip(match.players, before):
        after = SOCKETS.snapshot_for(match, sid)
        text = json.dumps({key: value for key, value in after.items() if key != "winner"})
        assert not any(player in text for player in match.players), "a private SID reaches the browser"
        assert not re.search("[\ue000-\ue005]", text), "a hidden mark reaches the browser"
        turn = _Turn(old, after, sid, match.players)
        turn.settles(about or f"{first} against {second}")
        turns.append(turn)
    one, two = ([(step.row, step.said, step.op, step.id, step.owner, step.event, step.pets) for step in turn.steps] for turn in turns)
    logs = [[line for line in turn.log if not line.startswith("Post-Combat Summary|")] for turn in turns]  # The summary has a side for each viewer.
    assert one == two and logs[0] == logs[1], "both viewers are told the same"
    return turns[0]


def _duel(first: str, second: str, seat: int = 1, items=(None, None), seed: int = 123, *, steady: bool = True):
    """A duel with `first` as player 1 (seat 1) or 2 (seat -1). turn(action, other) is always in the order of the classes."""
    match = make_match(*(first, second)[::seat], *items[::seat], seed=seed)
    players = _player_states(match)[::seat]
    for player in players:
        effects.remove_stealth(player)
        if steady:
            player.stats.update(acc=300, crit=0, eva=0)
            player.res.hp, player.res.hp_max = 400, 500

    def turn(action: str = PASS, other: str = PASS, **options) -> _Turn:
        for player in players:
            player.cooldowns.clear()
            player.res.rage, player.res.runic_power = player.res.rage_max, player.res.runic_power_max
            player.res.mp, player.res.energy = player.res.mp_max, player.res.energy_max
        return _play(match, *(action, other)[::seat], about=f"seat {seat}, {action} against {other}", **options)
    return match, *players, turn


@contextmanager
def _template(template_id: str, **changes):
    """A test-only pet that is like `template_id` except for its name."""
    PETS["test_only_pet"] = {**deepcopy(PETS[template_id]), "name": "Nobody's Friend", **changes}
    try:
        yield "test_only_pet"
    finally:
        del PETS["test_only_pet"]


# ---- who comes, and when ----

def scenario_called_pet_is_there_before_its_first_hit() -> None:
    """Whoever is player 1, the log calls the pet, shows its special and only then lets it be hit."""
    for seat in SEATS:
        # The natural stats of the duel that showed the problem.
        match, warrior, hunter, turn = _duel("warrior", "hunter", seat, steady=False)
        played = turn("dragon_roar", "call_boar")
        called, hit, bleed = played.step("create"), played.step("update", "Dragon Roar hits"), played.step("update", "suffers")
        assert played.line("Call Barrens Boar") < played.line("cast Dragon Roar") < hit.row < bleed.row, played.log
        assert called.pet["hp"] == 30 and called.pet["rage"] == 0 and called.said.endswith("calls for Barrens Boar."), called
        assert hit.said.endswith(f"for {30 - hit.pet['hp']} Physical damage") and hit.event["source"] == "dragon_roar", hit
        assert bleed.event["source"] == "dragon_roar_bleed" and bleed.said.endswith(f"suffers {hit.pet['hp'] - bleed.pet['hp']} Physical damage"), bleed
        assert all(step.owner == hunter.sid for step in played.steps)

        # An ordinary attack meets the guard that was called this turn.
        for seed in range(1, 30):
            match, mage, hunter, turn = _duel("mage", "hunter", seat, seed=seed)
            hunter.hunter_pet_memory["barrens_boar"] = {"hp": 24, "rage": 10}
            played = turn("fire_blast", "call_boar")
            if any("braces" in line for line in played.log):
                break
        called, cost, hit = played.steps
        assert [step.op for step in played.steps] == ["create", "update", "update"], played.log
        assert called.pet["hp"] == 24 and called.pet["rage"] == 10 and cost.pet["rage"] < 10 and cost.pet["hp"] == 24, "called wounded, then it pays"
        assert "cast Call" in called.line and "braces" in cost.line and "Fire Blast" in hit.line and hit.pet["hp"] < 24, played.log
        assert played.line("intercepts Fire Blast") == hit.row + 1 and hunter.res.hp == 400, "the hunter is protected"

        match, shaman, hunter, turn = _duel("shaman", "hunter", seat)
        played = turn("chain_lightning", "call_serpent")
        assert played.step("create").row < played.step("update", "Chain Lightning hits").row, played.log


def scenario_pet_can_come_and_fall_in_one_turn() -> None:
    """No snapshot ever has this Imp, so only the cues can show it."""
    for seat in SEATS:
        match, warrior, warlock, turn = _duel("warrior", "warlock", seat)
        played = turn("dragon_roar", "summon_imp")
        assert not any(played.before.values()) and not any(played.after.values()), "both snapshots have no pet"
        came, hit, gone = played.steps
        assert (came.op, hit.op, gone.op) == ("create", "update", "remove") and came.pet["hp"] == came.pet["hp_max"], played.log
        assert hit.pet["hp"] == 0 and len(hit.pets[warlock.sid]) == 1, "it takes the hit first, and overkill shows 0"
        assert gone.said.endswith("Imp dies.") and not gone.pets[warlock.sid], gone
        # The next Imp has the same id and is another one.
        assert turn(PASS, "summon_imp").step("create").id == came.id


def scenario_two_pets_come_in_the_same_turn() -> None:
    """Calls don't depend on each other, so they keep the order of the players."""
    for seat in SEATS:
        match, hunter, warlock, turn = _duel("hunter", "warlock", seat)
        played = turn("call_saber", "summon_imp")
        assert [step.owner for step in played.steps if step.op == "create"] == match.players, played.log
        played = turn("multi_shot", "summon_imp")
        # The third Imp stands before the volley that hits it. Each falls on its own line.
        assert played.steps[0].op == "create" and [step.op for step in played.steps[1:5]] == ["update", "remove"] * 2, played.log
        assert len({step.id for step in played.steps[1:5]}) == 2


def scenario_prevented_call_shows_no_pet() -> None:
    """Without a pet there is no cue, however the attempt was stopped."""
    def denied(first, second, action, other, setup=None, words=""):
        for seat in SEATS:
            match, one, two, turn = _duel(first, second, seat)
            if setup:
                setup(one, two)
            pets = {player.sid: set(player.pets) for player in (one, two)}
            played = turn(action, other)
            assert not [step for step in played.steps if step.op == "create"], played.log
            assert not words or any(words in line for line in played.log), played.log
            assert set(two.pets) <= pets[two.sid]

    denied("warrior", "hunter", "storm_bolt", "call_boar", words="stunned and cannot act")
    denied("paladin", "warlock", "hammer_of_justice", "summon_imp", words="stunned and cannot act")
    denied("warrior", "hunter", PASS, "call_boar", lambda _, hunter: hunter.dead_hunter_pets.update(barrens_boar=True))

    def three_imps(_, warlock):
        for number in (1, 2, 3):
            _add_pet(warlock, f"imp_{number}", "imp")
    denied("warrior", "warlock", PASS, "summon_imp", three_imps)

    def charged(shaman, _):
        _add_pet(shaman, "capacitor", "capacitor_totem")
        special = next(iter(PETS["capacitor_totem"]["specials"].values()))
        shaman.pets["capacitor"].special_charge = special["charge_turns"]
    denied("shaman", "hunter", PASS, "call_boar", charged)


def scenario_guard_changes_before_the_hit_that_meets_it() -> None:
    """A Hunter who is guarded still swaps under Storm Bolt, and the log shows the new pet before the bolt."""
    for seat in SEATS:
        for seed in range(1, 40):
            match, warrior, hunter, turn = _duel("warrior", "hunter", seat, seed=seed)
            turn(PASS, "call_boar")
            next(iter(hunter.pets.values())).rage = 20
            played = turn("storm_bolt", "call_saber")
            if any("braces" in line for line in played.log):
                break
        cost, gone, came = played.steps[:3]
        assert (cost.op, gone.op, came.op) == ("update", "remove", "create") and gone.row == came.row and gone.said == came.said, played.log
        assert played.line("braces") < came.row < played.line("cast Storm Bolt"), played.log
        assert list(came.pets[hunter.sid]) == [came.id] and came.pet["name"] == "Frostsaber"
        assert played.steps[-1].pet["name"] == "Frostsaber"


def scenario_sacrifice_keeps_its_place_and_ends_the_pet() -> None:
    """Sacrificial Pact is an attack too: it keeps the place of an attack, and the Ghoul leaves with its words."""
    for seat in SEATS:
        match, warlock, knight, turn = _duel("warlock", "death_knight", seat)
        turn("summon_imp", "raise_dead")
        played = turn("corruption", "sacrificial_pact")
        casts = [line for line in played.log if " to cast " in line]
        assert [("Corruption" in line, "Pact" in line) for line in casts] == [(True, False), (False, True)][::seat], casts
        gone, hit, dead = played.steps
        assert gone.op == "remove" and gone.owner == knight.sid and gone.said.endswith("sacrificing their Ghoul!"), gone
        assert hit.event["source"] == "sacrificial_pact" and hit.owner == warlock.sid and dead.op == "remove", played.log

        match, warrior, knight, turn = _duel("warrior", "death_knight", seat)
        turn(PASS, "raise_dead")
        next(iter(knight.pets.values())).hp = 20
        played = turn("dragon_roar", "dark_transformation")
        changed, hit = played.steps[:2]
        assert changed.op == "update" and "event" not in changed.changes and {"name", "hp", "hp_max", "stats"} <= set(changed.changes), changed
        assert changed.pet["name"] == "Monstrosity" and changed.pet["hp_max"] - changed.pet["hp"] == 5 and changed.row < hit.row, played.log
        monstrosity, = knight.pets.values()
        while monstrosity.template_id == "monstrosity":
            monstrosity.hp = monstrosity.hp_max
            played = turn()
        back = played.steps[-1]
        assert back.op == "update" and "withers back" in back.said and back.pet["name"] == "Ghoul" and back.pet["hp"] >= 1, back
        assert back.id == changed.id, "it is the same pet all along"


# ---- what a cue says ----

def scenario_pet_hits_are_told_one_by_one() -> None:
    for seat in SEATS:
        # A champion who dodges an area attack doesn't protect their pets, and a critical hit is marked.
        match, warrior, hunter, turn = _duel("warrior", "hunter", seat)
        turn(PASS, "call_boar")
        warrior.stats["crit"] = 100
        played = turn("dragon_roar", "disengage")
        hit = played.step("update", "Dragon Roar hits")
        assert hit.event == {"kind": "damage", "by": "physical", "source": "dragon_roar", "critical": True} and hunter.res.hp == 400, hit
        assert "Miss" in played.log[played.line("cast Dragon Roar")]

        # Three Imps, three numbers. An attack without a gain is told as well.
        match, shaman, warlock, turn = _duel("shaman", "warlock", seat)
        for number in (1, 2, 3):
            _add_pet(warlock, f"imp_{number}", "imp")
            warlock.pets[f"imp_{number}"].hp = warlock.pets[f"imp_{number}"].hp_max = 5 * number
        played = turn("chain_lightning")
        hits = [step for step in played.steps if step.event.get("source") == "chain_lightning"]
        assert [step.id for step in hits] == ["imp_1", "imp_2", "imp_3"] and len({step.row for step in hits}) == 3, played.log
        for step in hits:
            number = int(re.search(r"for (\d+) Nature damage$", step.said)[1])
            assert step.pet["hp"] == max(0, 5 * int(step.id[-1]) - number), step

        # Two cues at one word stay two: a scream frees no Imp from the others.
        match, priest, warlock, turn = _duel("priest", "warlock", seat)
        for number in (1, 2, 3):
            _add_pet(warlock, f"imp_{number}", "imp")
        played = turn("psychic_scream")
        fears = [step for step in played.steps if "statuses" in step.changes]
        assert len(fears) == 3 and len({(step.row, step.said) for step in fears}) == 1 and {step.id for step in fears} == set(warlock.pets), played.log
        assert all(set(step.changes) == {"statuses"} for step in fears)


def scenario_a_dot_with_a_label_would_be_told_too() -> None:
    """No DoT has a label in the pet box yet. The next one that gets it, attached or thrown, needs nothing else."""
    for ability_id, dot_id, enemy in (("dragon_roar", "dragon_roar_bleed", "warrior"), ("venom_flask", "venom_flask", "rogue")):
        template = effects.EFFECT_TEMPLATES[dot_id]
        display = template.get("display")
        template["display"] = {**(display or {}), "war_council": True, "label": "Test only"}
        try:
            for seat in SEATS:
                match, foe, warlock, turn = _duel(enemy, "warlock", seat)
                _add_pet(warlock, "imp", "imp")
                warlock.pets["imp"].hp = warlock.pets["imp"].hp_max = 200
                played = turn(ability_id)
                told = [step for step in played.steps if "statuses" in step.changes]
                assert len(told) == 1 and told[0].pet["statuses"][-1]["label"] == "Test only", (ability_id, played.log, played.steps)
        finally:
            template.pop("display")
            if display is not None:
                template["display"] = display


def scenario_pet_heals_and_costs_are_told_as_gained_and_paid() -> None:
    def warlock_turn(seat, mp):
        match, mage, warlock, turn = _duel("mage", "warlock", seat)
        turn(PASS, "summon_imp")
        imp = next(iter(warlock.pets.values()))
        imp.mp = mp or imp.mp_max
        return imp, imp.mp, turn()

    for seat in SEATS:
        # It pays and refills in one turn, so only the cue can show that it paid.
        imp, had, played = warlock_turn(seat, None)
        paid = played.step("update", "Firebolt")
        assert paid.pet["mp"] < had and not paid.event and set(paid.changes) == {"mp", "primary_resource"}, paid
        assert played.silent, "the refill waits for the end of the turn"
        regained = next(iter(played.after[paid.owner].values()))["mp"]
        assert regained > paid.pet["mp"], (had, paid.pet["mp"], regained)

        # Kill Command: a heal with its event, then none at full health.
        match, warrior, hunter, turn = _duel("warrior", "hunter", seat)
        turn(PASS, "call_boar")
        boar = next(iter(hunter.pets.values()))
        boar.hp = 20
        heal = turn(PASS, "kill_command").step("update", "cast Kill Command")
        assert heal.event["kind"] == "healing" and heal.event["source"] == "kill_command" and heal.said.endswith(f"for {heal.pet['hp'] - 20} HP"), heal
        boar.hp = boar.hp_max
        assert not [step for step in turn(PASS, "kill_command").steps if step.event.get("kind") == "healing"], "nothing was healed"

        # The Serpent's own number is one cue, and the owner's number isn't the Serpent's.
        for seed in range(1, 40):
            match, warrior, hunter, turn = _duel("warrior", "hunter", seat, seed=seed)
            turn(PASS, "call_serpent")
            serpent = next(iter(hunter.pets.values()))
            serpent.hp, serpent.mp = 5, serpent.mp_max
            played = turn()
            if any("restores" in line for line in played.log):
                break
        heal = played.step("update", "restores")
        assert f"restores {serpent.hp - 5} HP" in heal.said, heal
        assert heal.event["kind"] == "healing" and heal.pet["hp"] == serpent.hp


def scenario_same_names_never_mix_up_pets() -> None:
    """Both champions have Imps, one of them falls, and the next one takes its number and its ID."""
    for seat in SEATS:
        match, one, two, turn = _duel("warlock", "warlock", seat)
        for _ in range(3):
            played = turn("summon_imp", "summon_imp")
        assert [step.owner for step in played.steps if step.op == "create"] == match.players
        costs = [step for step in played.steps if step.op == "update"]
        assert [(step.owner, step.id) for step in costs] == [(sid, pet_id) for sid in match.players for pet_id in sorted(match.state[sid].pets)], played.log
        assert len({step.line for step in costs}) == 2 and len({(step.owner, step.id) for step in costs}) == 6, "equal words, six different Imps"
        # An Imp without Mana has nothing to show.
        for pet in two.pets.values():
            pet.mp = 0
        assert not [step for step in turn().steps if step.owner == two.sid]
        # The middle one falls. Only it changes, and its ID comes back with a new Imp.
        fallen = sorted(one.pets)[1]
        effects.apply_effect_by_id(two, "blink")
        one.pets[fallen].hp = 0
        gone = next(step for step in turn().steps if step.op == "remove")
        assert gone.id == fallen and sorted(gone.pets[one.sid]) == sorted(one.pets) and len(gone.pets[two.sid]) == 3, gone
        came = turn("summon_imp").step("create")
        assert came.id == fallen and came.pet["hp"] == came.pet["hp_max"] and len(came.pets[one.sid]) == 3, came


def scenario_who_takes_the_hit_is_who_changes() -> None:
    for seat in SEATS:
        # The Boar falls on guard. The proc behind it, told a line later, goes to the Hunter and changes no pet.
        for seed in range(1, 60):
            match, warrior, hunter, turn = _duel("warrior", "hunter", seat, items=({"weapon": "thunderfury"}, None), seed=seed)
            turn(PASS, "call_boar")
            boar, = hunter.pets.values()
            boar.hp, boar.rage, before = 3, 20, hunter.res.hp
            played = turn("basic_attack")
            if any("braces" in line for line in played.log) and any("blasts the target" in line for line in played.log):
                break
        cost, hit, gone = played.steps
        assert cost.pet["hp"] == 3 and hit.pet["hp"] == 0 and hit.event["source"] == "basic_attack" and gone.op == "remove", played.log
        proc = int(re.search(r"Deals (\d+) Nature", played.log[played.line("blasts the target")])[1])
        assert hit.row < played.line("blasts the target") < gone.row and hunter.res.hp == before - proc, played.log
        # The colored name of the weapon counts as the words that the player reads.
        assert "Thunderfury" in hit.said and re.search(r"Deals \d+ Physical damage$", hit.said), hit.said

        # Two pets of different kinds: one falls to the bleed and the other stays. Nobody else changes.
        match, knight, warrior, turn = _duel("death_knight", "warrior", seat)
        turn("raise_dead")
        turn("summon_gargoyle")
        ghoul, gargoyle = (next(pet for pet in knight.pets.values() if pet.template_id == kind) for kind in ("ghoul", "gargoyle"))
        ghoul.hp, gargoyle.hp = 1, gargoyle.hp_max
        played = turn(PASS, "dragon_roar")
        hits = [step for step in played.steps if step.event.get("source") == "dragon_roar"]
        assert {step.id for step in hits} == {ghoul.id, gargoyle.id} and list(played.after[knight.sid]) == [gargoyle.id], played.log

        # A stolen call brings the thief a pet of their own.
        match, knight, hunter, turn = _duel("death_knight", "hunter", seat)
        turn("dark_simulacrum", "call_boar")
        came = turn("dark_simulacrum").step("create")
        assert came.owner == knight.sid and came.id != next(iter(hunter.pets)) and came.pet["name"] == "Barrens Boar", came

        # A shield that bursts reaches a Serpent called in the same turn.
        match, shaman, hunter, turn = _duel("shaman", "hunter", seat)
        effects.add_absorb(shaman, 20, source_name="Ancestral Guidance", effect_id="ancestral_guidance")
        played = turn("astral_explosion", "call_serpent")
        hit = played.step("update", "Astral Explosion hits")
        assert played.step("create").row < hit.row and hit.event["source"] == "astral_explosion" and hit.event["kind"] == "damage", played.log


def scenario_pets_are_told_to_the_last_turn() -> None:
    """Both champions fall to each other's pets, and the last log still shows what each pet paid."""
    for seat in SEATS:
        match, one, two, turn = _duel("warlock", "warlock", seat)
        turn("summon_imp", "summon_imp")
        one.res.hp = two.res.hp = 1
        played = turn(allow_overkill=True)
        assert match.phase == "ended" and one.res.hp <= 0 and two.res.hp <= 0, played.log
        assert [(step.owner, "mp" in step.changes) for step in played.steps] == [(sid, True) for sid in match.players], played.log


def scenario_mindgames_tells_who_dealt_the_damage() -> None:
    """Damage that champions deal to themselves is marked, and what happens to a pet stays with the pet."""
    for seat in SEATS:
        # The Vial of Shadows hits its own Warrior too. Chaos Bane never does.
        for items, hits_self in (({"weapon": "shadowmourne"}, False), ({"trinket": "vial_of_shadows"}, True)):
            match, priest, warrior, turn = _duel("priest", "warrior", seat, items=(None, items))
            for action in ("basic_attack", PASS, PASS, PASS):
                turn(action, action)
            turn("mindgames")
            for viewer in (priest, warrior):
                snap = SOCKETS.snapshot_for(match, viewer.sid)
                flips = {
                    (cue["side"] == "you") == (viewer is priest): cue["event"].get("self_hit", False)
                    for cues in snap["log_resources"].values() for cue in cues if (cue.get("event") or {}).get("source") == "mindgames"
                }
                # The Priest: False. The Warrior: True.
                assert flips == ({True: False, False: True} if hits_self else {True: False}), (items, flips)

        # A volley on a Mindgamed Hunter's enemies: the pet's heal is the pet's, and the priest has their own.
        match, priest, hunter, turn = _duel("priest", "hunter", seat)
        _add_pet(priest, "fiend", "shadowfiend")
        priest.pets["fiend"].hp = 5
        played = turn("mindgames", "multi_shot")
        heal = played.step("update", "Multi-Shot hits")
        assert heal.event["kind"] == "healing" and heal.event["source"] == "mindgames" and heal.owner == priest.sid and heal.pet["hp"] > 5, heal

        # Kill Command twisted into damage hits the Boar alone.
        match, priest, hunter, turn = _duel("priest", "hunter", seat)
        _add_pet(hunter, "boar", "barrens_boar")
        twisted, = [step for step in turn("mindgames", "kill_command").steps if "twists" in step.line]
        assert twisted.event["kind"] == "damage" and twisted.event["source"] == "mindgames" and twisted.pet["hp"] < 30, twisted
        assert hunter.res.hp == 400


def scenario_link_totem_lives_through_its_last_turn() -> None:
    """It comes, is hit, shares its HP with one cue for both bars and leaves, all in the order of the log."""
    for seat in SEATS:
        match, shaman, warrior, turn = _duel("shaman", "warrior", seat)
        shaman.res.hp = 60
        played = turn("spirit_link_totem", "dragon_roar")
        assert [step.op for step in played.steps] == ["create", "update", "update", "link"] and len(played.links) == 1, played.log
        totem, = shaman.pets.values()
        assert played.steps[-1].pet["hp"] == totem.hp and played.steps[-1].said.endswith("transfers"), played.steps[-1]
        totem.duration, totem.hp, shaman.res.hp = 1, 90, 60
        played = turn()
        assert [step.op for step in played.steps][-2:] == ["link", "remove"] and not played.after[shaman.sid], played.log
        assert played.steps[-2].row < played.steps[-1].row and "dies." in played.steps[-1].said


def scenario_pet_cues_belong_to_one_live_turn() -> None:
    """History and recovery carry no pet cues, a repeated snapshot is the same, and an ordinary turn sends none."""
    match, warrior, hunter, turn = _duel("warrior", "hunter")
    start = match.log.sequence
    played = turn("dragon_roar", "call_boar")
    snap = SOCKETS.snapshot_for(match, warrior.sid)
    assert played.steps and SOCKETS.snapshot_for(match, warrior.sid) == snap, "a snapshot changes nothing"
    recovered = SOCKETS._combat_log_payload(match, warrior.sid, after=start)
    assert "log_pets" not in recovered or not recovered["log_pets"], recovered.keys()
    # What was sent keeps its values when the pet moves on.
    frozen = json.dumps(snap)
    turn("dragon_roar", PASS)
    assert json.dumps(snap) == frozen, "a sent row follows the engine"
    match, warrior, mage, turn = _duel("warrior", "mage")
    turn("overpower", "fireball")
    assert "log_pets" not in SOCKETS.snapshot_for(match, warrior.sid), "no pets, no field"


# ---- everything that there is ----

def _live_with(template_id: str, seat: int, turns: int = 5) -> tuple[list, set]:
    """A few turns with this pet, idle, hit and commanded. Gives what the cues said and the ways in which it acted."""
    told, seen = [], set()
    for seed in range(1, 9):
        match, owner, enemy, turn = _duel("hunter", "warrior", seat, seed=seed)
        _add_pet(owner, "pet", template_id)
        pet = owner.pets["pet"]
        pet.hp = max(1, pet.hp * 2 // 3)
        owner.res.hp = 300
        for number in range(turns):
            # Full every turn: the Boar's Rage for attacking is a rule of its own, and a copy doesn't get it.
            pet.rage = pet.rage_max
            played = turn("kill_command" if number == 2 else PASS, "dragon_roar" if number == 3 else "basic_attack")
            told += [(step.said, step.op, step.event, sorted(step.changes)) for step in played.steps]
            seen |= {key for step in played.steps for key in step.changes} | {step.op for step in played.steps}
            if "pet" not in owner.pets:
                break
    for name in (PETS[template_id]["name"], template_id):
        told = json.loads(json.dumps(told).replace(name, "PET"))
    return told, seen


def scenario_every_pet_is_told_without_its_name() -> None:
    """Every template and every behavior goes through the same cues, also a copy that no code can know."""
    behaviors = {}
    for template_id, template in PETS.copy().items():
        behaviors.setdefault(template.get("behavior_id"), []).append(template_id)
        for seat in SEATS:
            told, seen = _live_with(template_id, seat)
            assert {"hp", "update"} <= seen, f"{template_id}: no cue shows its HP. {RECIPE}"
            with _template(template_id) as copy:
                again, _ = _live_with(copy, seat)
            assert told == again, f"{template_id}: a renamed copy is told differently. {RECIPE}"
        # A pet that pays for its actions shows what it pays.
        costs = [template.get("costs") or {}, *((special.get("costs") or special.get("cost") or {}) for special in (template.get("specials") or {}).values())]
        for resource in {key for cost in costs if isinstance(cost, dict) for key, value in cost.items() if value}:
            assert resource in seen, f"{template_id}: no cue shows its {resource}. {RECIPE}"
    assert set(behaviors) == set(pet_ai.BEHAVIOR_RUNNERS), f"no pet of the game acts like {set(pet_ai.BEHAVIOR_RUNNERS) ^ set(behaviors)}. {RECIPE}"
    # Templates that only a transformation makes are told by name, look, stats and HP.
    for ability_id, ability in ABILITIES.items():
        change = ability.get("transform_pet")
        if not change:
            continue
        match, owner, enemy, turn = _duel(ability["classes"][0], "warrior")
        _add_pet(owner, "pet", change["from"])
        step = next(step for step in turn(ability_id).steps if "name" in step.changes)
        assert step.pet["name"] == PETS[change["to"]]["name"], f"{ability_id}. {RECIPE}"


def scenario_every_pet_has_its_entrance() -> None:
    """The page finds an entrance by the name of the pet, so a renamed or new pet has to be renamed or added there too."""
    static = path_discovery.duel_static_directory()
    html = _detect_duel_html_path().read_text(encoding="utf-8")
    loaded = re.findall(r"versioned_static\('js/(duel-[\w-]+\.js)'\)", html)
    files = [name for name in loaded if name.startswith("duel-summon-")]
    assert sorted(files) == sorted(path.name for path in (static / "js").glob("duel-summon-*.js")), files
    assert loaded.index("duel-fx-stage.js") < loaded.index("duel-pet-summons.js") < min(map(loaded.index, files)), loaded
    named = []
    for name in ["duel-pet-summons.js", *files]:
        source = (static / "js" / name).read_text(encoding="utf-8")
        assert "prefers-reduced-motion" not in source, f"{name} must always move"
        assert not re.search(r"\bsocket\s*\.|\.innerHTML\s*=|\bfetch\(", source), f"{name} may only draw"
        for names in re.findall(r"^  pets\.add\((\[[^\]]*\]|\"[^\"]+\"),", source, re.M):
            named += re.findall(r'"([^"]+)"', names)
    summoned = {PETS[pet]["name"] for ability in ABILITIES.values() for pet in [ability.get("summon_pet_id")] if pet}
    assert len(named) == len(set(named)) and set(named) == summoned, (named, summoned)


def scenario_random_duels_leave_no_pet_change_untold() -> None:
    """Any ability and any item, new ones included: the cues lead from one snapshot to the next."""
    pets = [ability_id for ability_id, ability in ABILITIES.items()
            if any(key in ability for key in ("summon_pet_id", "transform_pet", "sacrifice_pet", "pet_heal", "pet_command"))]
    slots: dict = {}
    for item_id, item in ITEMS.items():
        slots.setdefault(item["slot"], []).append(item_id)
    owners = sorted({class_id for ability_id in pets for class_id in ABILITIES[ability_id].get("classes") or []})
    told = 0
    for seed in range(60):
        pick = random.Random(seed)
        classes = [owners[seed % len(owners)], pick.choice(sorted(CLASSES))][::pick.choice(SEATS)]
        items = [{slot: pick.choice(fits) for slot, ids in slots.items() if pick.random() < 0.5
                  and (fits := [item_id for item_id in ids if class_id in (ITEMS[item_id].get("classes") or [class_id])])} for class_id in classes]
        match = make_match(*classes, *items, seed=seed)
        for _ in range(8):
            if match.phase != "combat":
                break
            actions = []
            for class_id, player in zip(classes, _player_states(match)):
                player.res.mp, player.res.energy, player.res.hp = player.res.mp_max, player.res.energy_max, max(player.res.hp, player.res.hp_max // 2)
                player.res.rage, player.res.runic_power = player.res.rage_max, player.res.runic_power_max
                if pick.random() < 0.6:
                    player.cooldowns.clear()
                own = [ability_id for ability_id, ability in ABILITIES.items() if class_id in (ability.get("classes") or [])]
                actions.append(pick.choice([ability_id for ability_id in own if ability_id in pets] or own) if pick.random() < 0.5 else pick.choice(own))
            try:
                told += len(_play(match, *actions, about=f"seed {seed}", allow_overkill=True).steps)
            except resolver.IneligibleAction:
                continue
    assert told > 400, told
