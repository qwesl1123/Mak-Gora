"""Turn-level tests of opt-in combat metadata, using temporary content definitions."""
from unittest.mock import patch

from harness import (
    ABILITIES, CLASSES, EFFECT_TEMPLATES, PETS, PET_AI, SOCKETS, _player_states, _turn_lines,
    effects, make_match, resolver, submit_turn,
)
from games.duel.engine.combat_log import participant_ref
from .helpers import _add_pet, _guard_with_boar
from .test_bounded_combat_log import _bar_cues
from .test_pets import _charged_totem


PASS = "pass_turn"


def _attack(**fields):
    return {"name": "Test Strike", "classes": ["warrior"], "tags": ["attack"],
            "flat_damage": 20, "school": "physical", "cannot_miss": True, **fields}


def _duel(seat, opponent="mage", items=None):
    classes = ["warrior", opponent]
    gear = [items, None]
    match = make_match(*classes[::seat], *gear[::seat])
    actor, enemy = _player_states(match)[::seat]
    for player in (actor, enemy):
        player.stats.update(crit=0, **{"def": 0})
    def turn(action, other=PASS):
        submit_turn(match, *(action, other)[::seat])
        return "\n".join(_turn_lines(match, match.turn))
    return match, actor, enemy, turn


def scenario_runic_power_pool_and_playback():
    for class_id in CLASSES:
        match = make_match(class_id, "mage")
        player = _player_states(match)[0]
        maximum = 100 if class_id == "death_knight" else 0
        assert (player.res.runic_power, player.res.runic_power_max) == (0, maximum)
        assert effects.grant_player_resource(player, "runic_power", 8) == min(8, maximum)

    data = CLASSES["warrior"]
    resource = {"id": "runic_power", "label": "Runic Power", "color": "var(--runic-cyan)"}
    pools = {**data["resources"], "runic_power": 20, "runic_power_max": 50}
    with patch.dict(data, resources=pools, resource_display={"primary": resource}), patch.dict(
        ABILITIES, trial=_attack(cost={"runic_power": 10}, resource_gain={"runic_power": 5})
    ):
        for seat in (1, -1):
            match, actor, enemy, turn = _duel(seat, items={"trinket": "rage_crystal"})
            assert (actor.res.runic_power, actor.res.runic_power_max) == (20, 50)
            turn("trial")
            for viewer in match.players:
                side = "you" if viewer == actor.sid else "enemy"
                snap = SOCKETS.snapshot_for(match, viewer)
                assert snap[side + "_resource"] == resource
                assert snap[side]["runic_power"] == 15
                cues = _bar_cues(match, viewer, side)
                assert [res["runic_power"] for _, res, _ in cues] == [10, 15]
                assert all(kind == "runic_power" for _, _, kind in cues)
            turn(PASS)
            assert actor.res.runic_power == 15
            assert effects.grant_player_resource(actor, "runic_power", 100) == 35
            actor.res.runic_power = 0
            assert resolver.action_submission_error(actor, enemy, "trial") == "Not enough Runic Power to use Test Strike."
            assert "didn't have enough runic power" in turn("trial")
        _, actor, _, _ = _duel(1, items={"armor": "challengers_chestplate"})
        assert effects.challenger_resource_stance_mode(actor) == "wrath"
        assert effects.grant_player_resource(actor, "runic_power", 10) == 13
        assert resolver.adjusted_resource_costs(actor, {"runic_power": 10}) == {"runic_power": 12}


def scenario_shield_inclusive_resource_gains():
    gains = {"runic_power": "damage_with_absorbed", "rage": "damage"}
    with patch.dict(ABILITIES, trial=_attack(resource_gain_on_dealt=gains, target_mode="aoe_enemy")):
        for seat in (1, -1):
            for shield, flipped in ((20, False), (7, False), (20, True)):
                match, actor, enemy, turn = _duel(seat)
                actor.res.runic_power_max = 100
                _add_pet(enemy, "pet", "imp")
                pet = enemy.pets["pet"]
                pet.hp = pet.hp_max = 60
                pet.stats["def"] = 0
                pet.action_consumed = True
                effects.add_absorb(enemy, shield, source_name="Test shield")
                if flipped:
                    effects.apply_effect_by_id(actor, "mindgames")
                turn("trial")
                expected = 0 if flipped else 40
                assert actor.res.runic_power == expected, (shield, flipped, actor.res)
                assert actor.res.rage == (0 if flipped else 40 - shield)
                values = [res["runic_power"] for _, res, _ in _bar_cues(match, actor.sid, "you")]
                if not flipped:
                    assert 20 in values and 40 in values, values
                    assert match.combat_totals[actor.sid]["damage"] == 40 - shield


def scenario_extra_strike_credits_absorbed_damage():
    gains = {"runic_power": "damage_with_absorbed", "rage": "damage"}
    with patch.dict(ABILITIES, trial=_attack(resource_gain_on_dealt=gains)):
        for seat in (1, -1):
            match, actor, enemy, turn = _duel(seat)
            actor.res.runic_power_max = 100
            effects.apply_effect_by_id(actor, "item_passive_template", overrides={
                "source_item": "Test blade", "type": "item_passive",
                "passive": {"type": "strike_again", "trigger": "on_hit", "chance": 1, "multiplier": 0.5}})
            effects.add_absorb(enemy, 30, source_name="Test shield")
            line = turn("trial")
            assert "strikes again" in line, line
            assert (actor.res.runic_power, actor.res.rage) == (30, 0), line
            assert [res["runic_power"] for _, res, _ in _bar_cues(match, actor.sid, "you")] == [20, 30]


def scenario_typed_debuff_panels_and_cleanses():
    for seat in (1, -1):
        for cls, spell in (("mage", "iceblock"), ("rogue", "cloak"), ("paladin", "divine_shield"), ("priest", "mass_dispel")):
            match = make_match(*(cls, "mage")[::seat])
            actor, enemy = _player_states(match)[::seat]
            for key, kind, category in (("chill", "disease", "dot"), ("weakness", "disease", "debuff"),
                                        ("venom", "poison", "debuff")):
                actor.effects.append({"id": key, "name": key.title(), "type": "dot" if category == "dot" else "status",
                                      "category": category, "school": "magical", "subschool": "frost", "harmful": True,
                                      "dispellable": True, "dispel_kind": kind, "duration": 4, "tick_damage": 5,
                                      "source_sid": enemy.sid})
            panel = effects.build_effect_panel_payload(actor)
            assert [row["name"] for row in panel["debuffs_disease"]] == ["Chill", "Weakness"]
            assert [row["name"] for row in panel["debuffs_poison"]] == ["Venom"]
            submit_turn(match, *(spell, PASS)[::seat])
            for key in ("weakness", "chill"):
                assert effects.has_effect(actor, key) == (spell == "mass_dispel")
            assert effects.has_effect(actor, "venom")


def scenario_stun_only_cast_immunity_and_removal():
    ward = {"name": "Test Ward", "classes": ["warrior"], "tags": ["defense"], "priority_defensive": True,
            "cast_through": "stunned", "self_effects": [{"id": "test_ward"}, {"type": "remove_crowd_control", "reason": "stunned"}]}
    with patch.dict(EFFECT_TEMPLATES, test_ward={"type": "status", "name": "Test Ward", "duration": 3,
                                                "flags": {"immune_stun": True}}), patch.dict(ABILITIES, ward=ward):
        for seat in (1, -1):
            for existing in ("stunned", "capacitor_totem_stun", "feared", "ring_of_ice_freeze", "cyclone", "iceblock"):
                match, actor, _, turn = _duel(seat)
                effects.apply_effect_by_id(actor, "stunned", overrides={"duration": 4})
                effects.apply_effect_by_id(actor, existing, overrides={"duration": 4})
                line = turn("ward")
                cast = existing in ("stunned", "capacitor_totem_stun")
                assert effects.has_effect(actor, "test_ward") == cast, (existing, line)
                assert effects.has_effect(actor, "stunned") != cast
                if cast:
                    block = effects.harmful_effect_block(actor, effects.build_effect("capacitor_totem_stun"))
                    assert block == effects.EffectBlock("Immune due to Test Ward!", actor.sid, "test_ward")
                    for other in ("feared", "ring_of_ice_freeze", "cyclone"):
                        assert effects.harmful_effect_block(actor, effects.build_effect(other)) is None
            for cls, incoming, denied in (("paladin", "hammer_of_justice", False), ("warlock", "fear", True),
                                          ("druid", "cyclone", True)):
                _, actor, opponent, turn = _duel(seat, cls)
                if incoming == "cyclone":
                    effects.apply_form(opponent, "moonkin_form")
                effects.apply_effect_by_id(actor, "stunned", overrides={"duration": 3})
                line = turn("ward", incoming)
                assert effects.has_effect(actor, "test_ward") != denied, (incoming, line)
                assert ("cannot act" in line) == denied
                if denied:
                    assert ("is feared" if incoming == "fear" else "is cycloned") in line
            _, _, actor, act = _charged_totem("warrior", seat == -1)
            line = act(PASS, "ward")
            assert effects.has_effect(actor, "test_ward") and not effects.has_effect(actor, "capacitor_totem_stun"), line
            # The permission also works without a ward: discharge actually lands and is then removed.
            with patch.dict(ward, self_effects=[{"type": "remove_crowd_control", "reason": "stunned"}]):
                _, _, actor, act = _charged_totem("warrior", seat == -1)
                lines = act(PASS, "ward")
                assert any("Capacitor Totem Stun removed by Test Ward!" in line for line in lines), lines
                assert not effects.has_effect(actor, "capacitor_totem_stun")
    # Selecting by reason removes only stuns, even when mixed with other control.
    _, actor, _, _ = _duel(1)
    for key in ("stunned", "feared", "cyclone"):
        effects.apply_effect_by_id(actor, key)
    assert [fx["id"] for fx in effects.remove_crowd_control(actor, "stunned")] == ["stunned"]
    assert {fx["id"] for fx in effects.remove_crowd_control(actor)} == {"feared", "cyclone"}


def scenario_heal_from_two_finished_turns():
    with patch.dict(ABILITIES, trial=_attack(heal_recent_damage_pct=40), blow=_attack(classes=["mage"])):
        for seat in (1, -1):
            match, actor, _, turn = _duel(seat)
            assert "Heals" not in turn("trial", "blow")
            turn(PASS, "blow")
            assert actor.last_two_turns_damage == (20, 20)
            hp = actor.res.hp
            line = turn("trial", "blow")
            assert "Heals 16 HP" in line and actor.res.hp == hp + 16 - 20, line
            effects.add_absorb(actor, 50, source_name="Test shield")
            turn(PASS, "blow")
            assert actor.last_two_turns_damage == (20, 0)
            effects.apply_player_hp_sacrifice(actor, 6)
            turn(PASS)
            assert actor.last_two_turns_damage == (0, 0)


def scenario_pet_and_dot_damage_close_with_the_turn():
    with patch.dict(ABILITIES, trial=_attack(heal_recent_damage_pct=50)), patch.object(PET_AI, "hit_chance", return_value=100):
        for seat in (1, -1):
            match, actor, enemy, turn = _duel(seat)
            _add_pet(enemy, "imp")
            effects.apply_effect_by_id(actor, "corruption", overrides={"source_sid": enemy.sid, "duration": 1, "tick_damage": 5})
            before = actor.res.hp
            line = turn(PASS)
            damage = before - actor.res.hp
            assert "Firebolt" in line and "Corruption" in line and damage > 5, line
            assert actor.last_two_turns_damage == (0, damage)
            enemy.pets.clear()
            line = turn("trial")
            assert f"Heals {(damage + 1) // 2} HP" in line


def scenario_pet_form_duration_and_special_attack():
    base = {**PETS["frostsaber"], "name": "Scout", "resources": {"hp": 25}, "special_chance": 0}
    attack = {"stat": "atk", "scaling": 2, "dice": "d1", "school": "magical", "subschool": "frost"}
    form = {**base, "name": "Sentinel", "resources": {"hp": 40}, "stats": {**base["stats"], "atk": 3},
            "special_id": "sweep", "special_chance": 1, "specials": {"sweep": {"attack": attack, "action_text": "sweeps"}}}
    transform = {"name": "Change Form", "tags": ["defense"], "classes": ["warrior"],
                 "transform_pet": {"from": "scout", "to": "sentinel", "duration": 4, "log": "trains their Scout.",
                                   "end_log": "{actor}'s Sentinel is a Scout again."}}
    summon = {"name": "Summon Scout", "tags": ["summon"], "classes": ["warrior"], "summon_pet_id": "scout",
              "blocked_by_living_pets": ["scout", "sentinel"]}
    with patch.dict(PETS, scout=base, sentinel=form), patch.dict(ABILITIES, shift=transform, call=summon,
            command=_attack(requires_pet_template="sentinel")), patch.object(PET_AI, "hit_chance", return_value=100):
        for seat in (1, -1):
            match, owner, enemy, turn = _duel(seat)
            assert resolver.action_submission_error(owner, enemy, "shift")
            _add_pet(owner, "companion", "scout")
            pet = owner.pets["companion"]
            pet.hp = 10
            effects.apply_effect_by_id(pet, "mindgames", overrides={"duration": 8})
            assert resolver.action_submission_error(owner, enemy, "call")
            for i in range(4):
                if i == 3:
                    pet.hp = 1
                hp = enemy.res.hp
                line = turn("shift" if i == 0 else PASS)
                assert "Sentinel sweeps" in line and hp - enemy.res.hp == 7, line
                assert ("to cast Change Form. trains their Scout." in line) == (i == 0), line
                if i < 3:
                    assert pet.hp == 25 and pet.hp_max == 40 and pet.form_turns == 3 - i
                    assert resolver.action_submission_error(owner, enemy, "call")
                    assert resolver.action_submission_error(owner, enemy, "command") is None
                    row, = SOCKETS.snapshot_for(match, owner.sid)["you_pets"]
                    assert f"{3-i}T" not in [s["label"] for s in row["statuses"]]
            assert f"{participant_ref(owner.sid)}'s Sentinel is a Scout again." in line and "dies" not in line
            assert owner.pets["companion"] is pet and (pet.hp, pet.hp_max) == (1, 25)
            assert effects.has_effect(pet, "mindgames") and pet.stats == base["stats"]
            turn("shift")
            pet.hp = 0
            line = turn(PASS)
            assert not owner.pets and "Scout again" not in line

            # The new form must be ready when the enemy hits this guarding pet.
            match, owner, _, turn = _duel(seat)
            _add_pet(owner, "guard", "scout")
            guard = owner.pets["guard"]
            guard.hp = 1
            effects.apply_effect_by_id(owner, "blocking_defence", overrides={"duration": 1, "redirect_to_pet_id": "guard"})
            with patch.dict(ABILITIES, blow=_attack(classes=["mage"], flat_damage=8)):
                turn("shift", "blow")
            assert guard.template_id == "sentinel" and 0 < guard.hp < 16 and "guard" in owner.pets


def scenario_attached_dot_text_and_burst():
    dot = {"type": "dot", "category": "dot", "name": "Winter Mark", "school": "magical",
           "subschool": "frost", "duration": 4, "dispel_kind": "disease", "dispellable": True}
    apply = _attack(flat_damage=1, dot={"id": "winter_mark", "duration": 4, "tick_damage": 7, "school": "magical", "subschool": "frost",
                                        "log": "{actor} sends winter to {target}."})
    burst = _attack(flat_damage=2, burst_dots=["winter_mark", "second_mark"],
                    burst_log=", shattering {target}!",
                    resource_gain_on_dealt={"runic_power": "damage_with_absorbed"})
    with patch.dict(ABILITIES, mark=apply, burst=burst), patch.dict(EFFECT_TEMPLATES, winter_mark=dot, second_mark={**dot, "name": "Second Mark"}):
        for seat in (1, -1):
            for case in ("plain", "shield", "guard", "miss", "immune", "mindgames", "two marks", "armored hit"):
                match, actor, target, turn = _duel(seat)
                actor.res.runic_power_max = 100
                recipient = _guard_with_boar(target) if case == "guard" else target
                named = f"{participant_ref(target.sid)}'s Barrens Boar" if case == "guard" else "the enemy"
                hit = participant_ref(target.sid) + ("'s Barrens Boar" if case == "guard" else "")
                recipient.stats.update(magic_resist=20, **{"def": 0})
                for _ in range(2):
                    if case == "guard":
                        effects.apply_effect_by_id(target, "blocking_defence", overrides={
                            "duration": 1, "redirect_to_pet_id": recipient.id})
                        recipient.action_consumed = True
                    line = turn("mark")
                    assert f"{participant_ref(actor.sid)} sends winter to {named}." in line, line
                assert effects.get_effect(recipient, "winter_mark")["duration"] == 3
                if case == "guard":
                    effects.apply_effect_by_id(target, "blocking_defence", overrides={
                        "duration": 1, "redirect_to_pet_id": recipient.id})
                    recipient.action_consumed = True
                elif case == "miss":
                    effects.apply_effect_by_id(target, "blink")
                elif case == "immune":
                    effects.apply_effect_by_id(target, "divine_shield")
                elif case == "shield":
                    effects.add_absorb(target, 8, source_name="Test shield")
                elif case == "mindgames":
                    effects.apply_effect_by_id(actor, "mindgames")
                elif case == "two marks":
                    effects.apply_effect_by_id(target, "second_mark", overrides={"duration": 2, "tick_damage": 8})
                elif case == "armored hit":
                    target.stats["physical_reduction"] = 200

                total = match.combat_totals[actor.sid]["damage"]
                line = turn("burst")
                if case in ("immune", "miss"):
                    assert effects.has_effect(recipient, "winter_mark") and not actor.res.runic_power, line
                    assert "shattering" not in line and "breaks out" not in line, line
                else:
                    assert not effects.has_effect(recipient, "winter_mark")
                    # The burst reads on from the ability name, and one sentence names every effect.
                    cast = next(row for row in line.splitlines() if "to cast Test Strike" in row)
                    assert f"to cast Test Strike, shattering {named}! " in cast and line.count("breaks out") == 1, line
                    marks = "Winter Mark, Second Mark" if case == "two marks" else "Winter Mark"
                    assert f" {marks} breaks out on {hit} for 12 Frost damage" in cast, line
                    if case == "plain":
                        cues = _bar_cues(match, actor.sid, "enemy", events=True)
                        bursts = [event for _, _, _, event in cues if (event or {}).get("source") == "winter_mark"]
                        assert len(bursts) == 1 and bursts[-1]["by"] == "frost", bursts
                    if case == "two marks":
                        assert "12 Frost damage and 10 Frost damage!" in line and not effects.has_effect(target, "second_mark")
                    gained = {"mindgames": 0, "armored hit": 13, "two marks": 24}.get(case, 14)
                    assert actor.res.runic_power == gained
                    assert match.combat_totals[actor.sid]["damage"] - total == gained - (8 if case == "shield" else 0)
