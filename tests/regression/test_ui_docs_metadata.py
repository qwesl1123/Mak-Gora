"""UI/docs/metadata regression scenarios (duel.html docs, payload contracts, command normalization, static strings).

Moved verbatim from tests/regression_suite.py; registered in
tests/regression/registry.py, which preserves the original run order.
"""
from __future__ import annotations

import os
import re
import tempfile
from html import unescape
from pathlib import Path
from unittest.mock import Mock

import path_discovery

from harness import (
    ABILITIES,
    CLASSES,
    MatchState,
    SOCKETS,
    _detect_duel_html_path,
    _turn_lines,
    apply_prep_build,
    effects,
    make_match,
    resolver,
    state_extract,
    submit_action,
    submit_turn,
)
from games.duel.engine.combat_log import participant_ref

from .helpers import (
    _DEF_PASS,
    _active_pet,
)


def scenario_post_combat_summary_exposes_pet_healing_and_actual_damage_dpt() -> bool:
    """Ended-match snapshots expose pet healing and actual-damage DPT per viewer.

    Pet healing stays a separate statistic (never folded back into regular
    healing), DPT divides corrected actual damage by completed resolved turns,
    a first-turn kill uses completed_turns == 1, a zero-damage player shows
    0.0 DPT, and the tokenized summary line renders with every field filled.
    """
    # First-turn kill via direct resolve calls (overkill leaves negative HP,
    # which the submit_turn harness invariants reject by design).
    match = make_match("warrior", "priest", seed=123)
    warrior_sid, priest_sid = match.players
    match.state[warrior_sid].stats["acc"] = 999
    match.state[priest_sid].stats["eva"] = 0
    match.state[priest_sid].res.hp = 1
    resolver.submit_action(match, warrior_sid, {"ability_id": "basic_attack"})
    resolver.submit_action(match, priest_sid, {"ability_id": _DEF_PASS})
    resolver.resolve_turn(match)
    assert match.phase == "ended" and match.winner == warrior_sid, "Setup: the first turn should be lethal"
    assert match.turn == 1, "A first-turn kill leaves exactly one completed resolved turn"

    # Pin the totals so every summary field is deterministic, including pet
    # buckets this seed's fight did not naturally produce. 41 damage over one
    # turn gives a 41.0 DPT; the dead priest keeps zero credited damage.
    match.combat_totals[warrior_sid] = {"damage": 41, "healing": 9, "pet_healing": 6, "overhealing": 2, "pet_overhealing": 1}
    match.combat_totals[priest_sid] = {"damage": 0, "healing": 3, "pet_healing": 0, "overhealing": 0, "pet_overhealing": 0}

    warrior_view = SOCKETS.snapshot_for(match, warrior_sid)
    assert warrior_view["completed_turns"] == 1, "Fight length must equal completed resolved turns"
    assert warrior_view["friendly_total_damage"] == 41, "Friendly damage must use the corrected actual-damage total"
    assert warrior_view["friendly_total_healing"] == 9, "Friendly healing must contain only player-produced healing"
    assert warrior_view["friendly_total_pet_healing"] == 6, "Pet healing must surface as its own snapshot statistic"
    assert warrior_view["enemy_total_damage"] == 0 and warrior_view["enemy_total_healing"] == 3 and warrior_view["enemy_total_pet_healing"] == 0, "Enemy totals must read the opponent's buckets"
    assert warrior_view["friendly_damage_per_turn"] == 41.0, "First-turn kill DPT equals total damage (denominator 1, no divide-by-zero)"
    assert warrior_view["enemy_damage_per_turn"] == 0.0, "A zero-damage player must show 0.0 DPT"

    priest_view = SOCKETS.snapshot_for(match, priest_sid)
    assert priest_view["friendly_total_damage"] == 0 and priest_view["friendly_total_healing"] == 3 and priest_view["friendly_total_pet_healing"] == 0, "The second viewer's Friendly values must be their own totals"
    assert priest_view["enemy_total_damage"] == 41 and priest_view["enemy_total_healing"] == 9 and priest_view["enemy_total_pet_healing"] == 6, "The second viewer must see the opponent's totals as Enemy, reversing pet healing correctly"
    assert priest_view["friendly_damage_per_turn"] == 0.0 and priest_view["enemy_damage_per_turn"] == 41.0, "DPT must reverse with the viewer"

    warrior_summary = next(line for line in warrior_view["log"] if line.startswith("Post-Combat Summary|"))
    assert warrior_summary == "Post-Combat Summary|T:1|FD:41|FH:9|FPH:6|FDPT:41.0|ED:0|EH:3|EPH:0|EDPT:0.0", "The tokenized summary must carry turns, pet healing, and one-decimal DPT per viewer"
    priest_summary = next(line for line in priest_view["log"] if line.startswith("Post-Combat Summary|"))
    assert priest_summary == "Post-Combat Summary|T:1|FD:0|FH:3|FPH:0|FDPT:0.0|ED:41|EH:9|EPH:6|EDPT:41.0", "The second viewer's summary must reverse Friendly/Enemy"
    for bad_token in ("{", "}", "NaN", "undefined", "Infinity"):
        assert bad_token not in warrior_summary and bad_token not in priest_summary, "The rendered summary must never leak placeholders or non-numeric values"

    # Multi-turn control: 41 damage over 3 completed turns rounds to 13.7.
    long_match = make_match("warrior", "priest", seed=124)
    long_warrior_sid, long_priest_sid = long_match.players
    long_match.state[long_warrior_sid].stats["acc"] = 999
    long_match.state[long_priest_sid].stats["eva"] = 0
    submit_turn(long_match, _DEF_PASS, _DEF_PASS)
    submit_turn(long_match, _DEF_PASS, _DEF_PASS)
    long_match.state[long_priest_sid].res.hp = 1
    resolver.submit_action(long_match, long_warrior_sid, {"ability_id": "basic_attack"})
    resolver.submit_action(long_match, long_priest_sid, {"ability_id": _DEF_PASS})
    resolver.resolve_turn(long_match)
    assert long_match.phase == "ended" and long_match.turn == 3, "Setup: the third resolved turn should end the fight"
    long_match.combat_totals[long_warrior_sid]["damage"] = 41
    long_view = SOCKETS.snapshot_for(long_match, long_warrior_sid)
    assert long_view["completed_turns"] == 3, "The final resolved turn must be included in the denominator"
    assert long_view["friendly_damage_per_turn"] == 13.7, "DPT must round 41/3 to one decimal place"
    long_summary = next(line for line in long_view["log"] if line.startswith("Post-Combat Summary|"))
    assert "|T:3|" in long_summary and "|FDPT:13.7|" in long_summary, "The summary tokens must carry the multi-turn one-decimal DPT"

    # The client parser must consume the same token contract the backend emits.
    duel_html = _detect_duel_html_path().read_text(encoding="utf-8")
    for parser_key in ("values.T", "values.FD", "values.FH", "values.FPH", "values.FDPT", "values.ED", "values.EH", "values.EPH", "values.EDPT"):
        assert parser_key in duel_html, f"duel.html summary parser should read {parser_key}"
    # The summary now groups each side into its own vertical column: a Friendly
    # column and an Enemy column, each carrying the full stat stack.
    assert "log-summary-columns" in duel_html and "log-summary-col" in duel_html, "The post-combat summary should use the two-column (Friendly/Enemy) layout"
    assert '<div class="log-summary-col-title">Friendly</div>' in duel_html, "The summary must render a Friendly column header"
    assert '<div class="log-summary-col-title">Enemy</div>' in duel_html, "The summary must render an Enemy column header"
    assert "Pet Healing:" in duel_html, "The post-combat summary should render pet healing rows in each column"
    assert "DPT:" in duel_html, "The post-combat summary should render DPT rows in each column"
    assert ".toFixed(1)" in duel_html, "The UI must format DPT with exactly one decimal place"
    return True


def scenario_double_ko_post_combat_summary_renders_dpt_and_fight_length() -> bool:
    """A double KO still renders fight length and both DPT values.

    With no winner, both viewers must still get a fully filled summary token
    (turns + one-decimal DPT on both sides) and the structured snapshot
    fields, on a first-turn double KO and on a multi-turn double KO whose
    DPT is a non-trivial one-decimal fraction.
    """
    # First-turn double KO: mutual 1-damage Agony ticks kill both at 1 HP.
    match = make_match("priest", "warlock", seed=9401)
    p1_sid, p2_sid = match.players
    match.state[p1_sid].res.hp = 1
    match.state[p2_sid].res.hp = 1
    effects.apply_effect_by_id(match.state[p1_sid], "agony", overrides={"duration": 1, "tick_damage": 1, "source_sid": p2_sid, "dot_mode": "fixed"})
    effects.apply_effect_by_id(match.state[p2_sid], "agony", overrides={"duration": 1, "tick_damage": 1, "source_sid": p1_sid, "dot_mode": "fixed"})
    submit_turn(match, _DEF_PASS, _DEF_PASS)
    assert match.phase == "ended" and match.winner is None, "Setup: the mutual DoT turn should be a true double KO"
    assert match.turn == 1, "A first-turn double KO leaves exactly one completed resolved turn"

    for viewer_sid in (p1_sid, p2_sid):
        view = SOCKETS.snapshot_for(match, viewer_sid)
        assert view["completed_turns"] == 1, "Fight length must render even without a winner"
        assert view["friendly_damage_per_turn"] == 1.0 and view["enemy_damage_per_turn"] == 1.0, "Both DPT values must render on a double KO (1 credited damage over 1 turn)"
        summary = next(line for line in view["log"] if line.startswith("Post-Combat Summary|"))
        for token in ("|T:1|", "|FD:1|", "|FDPT:1.0|", "|ED:1|", "|EDPT:1.0"):
            assert token in summary, f"Double-KO summary must fill {token} for every viewer"
        for bad_token in ("{", "}", "NaN", "undefined", "Infinity"):
            assert bad_token not in summary, "Double-KO summary must never leak placeholders or non-numeric values"
        assert "Double KO. No winner." in view["log"], "The double-KO outcome line should accompany the summary"

    # Multi-turn double KO: 1 credited damage over 3 completed turns must
    # render the one-decimal 0.3 DPT on both sides.
    long_match = make_match("priest", "warlock", seed=9402)
    long_p1_sid, long_p2_sid = long_match.players
    submit_turn(long_match, _DEF_PASS, _DEF_PASS)
    submit_turn(long_match, _DEF_PASS, _DEF_PASS)
    long_match.state[long_p1_sid].res.hp = 1
    long_match.state[long_p2_sid].res.hp = 1
    effects.apply_effect_by_id(long_match.state[long_p1_sid], "agony", overrides={"duration": 1, "tick_damage": 1, "source_sid": long_p2_sid, "dot_mode": "fixed"})
    effects.apply_effect_by_id(long_match.state[long_p2_sid], "agony", overrides={"duration": 1, "tick_damage": 1, "source_sid": long_p1_sid, "dot_mode": "fixed"})
    submit_turn(long_match, _DEF_PASS, _DEF_PASS)
    assert long_match.phase == "ended" and long_match.winner is None and long_match.turn == 3, "Setup: the third resolved turn should end in a double KO"

    long_view = SOCKETS.snapshot_for(long_match, long_p1_sid)
    assert long_view["completed_turns"] == 3, "The final double-KO turn must count toward fight length"
    assert long_view["friendly_damage_per_turn"] == 0.3 and long_view["enemy_damage_per_turn"] == 0.3, "Multi-turn double-KO DPT must round 1/3 to one decimal place"
    long_summary = next(line for line in long_view["log"] if line.startswith("Post-Combat Summary|"))
    assert "|T:3|" in long_summary and "|FDPT:0.3|" in long_summary and "|EDPT:0.3" in long_summary, "The multi-turn double-KO summary must carry turns and one-decimal DPT on both sides"
    return True


def scenario_warlock_imp_log_coloring_mapping_present() -> bool:
    duel_html = _detect_duel_html_path().read_text(encoding="utf-8")
    assert '{ names: ["Imp"], className: "log-class-warlock" }' in duel_html, "Combat log pet styling should map Imp to warlock class color"
    return True


def scenario_hunter_proc_log_stays_at_top_of_turn() -> bool:
    match = make_match("warrior", "hunter", seed=123)

    submit_turn(match, _DEF_PASS, "wildfire_bomb")

    latest_turn = match.log[match.log.index("Turn 1") + 1:]
    assert latest_turn[0] == f"{participant_ref(match.players[1])} has Arcane Surge!", "Hunter proc reminder should be the first line of the turn even when the Hunter acts second"
    warrior_action_idx = next(i for i, line in enumerate(latest_turn) if "uses their bare hands to cast Pass Turn" in line)
    hunter_action_idx = next(i for i, line in enumerate(latest_turn) if "uses their bare hands to cast Wildfire Bomb" in line)
    assert 0 < warrior_action_idx < hunter_action_idx, "Proc reminder should appear before both players' action lines"
    return True


def scenario_proc_and_has_reminders_stay_in_expected_order() -> bool:
    match = make_match("hunter", "priest", seed=123)
    hunter_sid, priest_sid = match.players
    hunter = match.state[hunter_sid]
    submit_turn(match, "call_boar", _DEF_PASS)
    boar = _active_pet(hunter, "barrens_boar")
    assert boar is not None, "Boar should be active for redirect ordering coverage"
    hunter.pending_pet_command = "special"

    submit_turn(match, "wildfire_bomb", _DEF_PASS)

    latest_turn = _turn_lines(match, 2)
    proc_idx = next((i for i, line in enumerate(latest_turn) if "has Arcane Surge!" in line), -1)
    brace_idx = next((i for i, line in enumerate(latest_turn) if "Barrens Boar braces to intercept attacks." in line), -1)
    hunter_action_idx = next((i for i, line in enumerate(latest_turn) if "uses their bare hands to cast Wildfire Bomb." in line), -1)
    assert proc_idx == 0, "Proc reminder should stay at the top of the turn"
    assert brace_idx > proc_idx, "Pre-action pet brace log should remain below proc reminders"
    assert hunter_action_idx > brace_idx, "Action logs should remain below pre-action reminder/proc logs"

    execute_match = make_match("warrior", "priest", seed=123)
    warrior_sid, priest_sid = execute_match.players
    warrior = execute_match.state[warrior_sid]
    priest = execute_match.state[priest_sid]
    priest.res.hp = max(1, int(priest.res.hp_max * 0.15))
    warrior.res.rage = warrior.res.rage_max

    submit_turn(execute_match, _DEF_PASS, _DEF_PASS)
    execute_turn = _turn_lines(execute_match, 1)
    assert execute_turn[-1] == f"{participant_ref(warrior_sid)} Can Use Execute!", "Can-use reminder should remain at the bottom of the turn"
    return True


def scenario_ability_button_reminders() -> bool:
    for champion, form, effect, highlighted in (
        ("mage", None, "hot_streak", {"pyroblast"}),
        ("rogue", None, "ambush", {"ambush"}),
        ("rogue", None, "shot_in_the_dark", {"cheap_shot"}),
        ("druid", "cat_form", "rip_ready", {"rip"}),
        ("druid", "moonkin_form", "starfire_ready", {"starfire"}),
        ("paladin", None, "paladin_final_verdict_empowered", {"final_verdict"}),
        ("paladin", None, "avenging_wrath", set()),
        ("priest", None, "shadowy_insight", {"devouring_plague"}),
        ("priest", None, "mind_blast_empowered", {"mind_blast"}),
        ("hunter", None, "arcane_surge", {"arcane_shot"}),
        ("hunter", None, "raptor_strike_proc", {"raptor_strike"}),
        ("shaman", None, "lava_surge", {"lava_lash"}),
        ("shaman", None, "flame_dance", {"flame_shock", "lava_lash"}),
        ("warlock", None, "demonic_circle", set()),
    ):
        match = make_match(champion, "warrior")
        sid, other = match.players
        actor = match.state[sid]
        if form:
            effects.apply_effect_by_id(actor, form)
        initial = SOCKETS.snapshot_for(match, sid)["ability_buttons"]
        assert not any("proc" in b for b in initial.values())
        effects.apply_effect_by_id(actor, effect)
        before = state_extract(match)
        active = SOCKETS.snapshot_for(match, sid)["ability_buttons"]
        color = "hot-streak" if champion == "mage" else "class"
        assert {k: b["proc"] for k, b in active.items() if "proc" in b} == dict.fromkeys(highlighted, color), effect
        assert all(active[k]["usable"] for k in highlighted)
        assert not highlighted.intersection(SOCKETS.snapshot_for(match, other)["ability_buttons"])
        assert before == state_extract(match)
        if champion == "warlock":
            assert not initial["teleport"]["usable"] and active["teleport"]["usable"]
        effects.remove_effect(actor, effect)
        assert SOCKETS.snapshot_for(match, sid)["ability_buttons"] == initial, effect
    return True


def scenario_ability_button_kinds() -> bool:
    expected = {
        **dict.fromkeys(("bear", "cat", "moonkin", "tree"), "form"),
        **dict.fromkeys((
            "summon_imp", "shadowfiend", "call_saber", "call_serpent", "call_boar", "mana_tide_totem",
            "capacitor_totem", "spirit_link_totem", "raise_dead", "summon_gargoyle",
        ), "summon"),
    }
    seen, kinds = set(), {}
    for champion in CLASSES:
        match = make_match(champion, "warrior")
        sid = match.players[0]
        for form in (None, *effects.FORM_EFFECT_IDS) if champion == "druid" else (None,):
            if form:
                effects.apply_form(match.state[sid], form)
            for ability, button in SOCKETS.snapshot_for(match, sid)["ability_buttons"].items():
                seen.add(ability)
                assert button.get("kind") == expected.get(ability), (champion, form, ability, button)
                if "kind" in button:
                    kinds[ability] = button["kind"]
    assert kinds == expected
    assert {"dark_transformation", "lichborne", "sacrificial_pact", "prowl", "vanish", "demonic_circle", "demonic_gateway"} <= seen

    # The button shows what it will cast, so a stolen summon has the look of a summon until it is used.
    steal = "dark_simulacrum"
    for enemy, stolen, kind in (("warlock", "summon_imp", "summon"), ("mage", "fireball", None),
                                ("death_knight", "dark_transformation", None)):
        match = make_match("death_knight", enemy)
        sid = match.players[0]
        if stolen == "dark_transformation":
            match.state[match.players[1]].res.runic_power = 100
            submit_turn(match, "raise_dead", "raise_dead")
        match.state[sid].res.runic_power = 100
        assert "kind" not in SOCKETS.snapshot_for(match, sid)["ability_buttons"][steal]
        submit_turn(match, steal, stolen)
        button = SOCKETS.snapshot_for(match, sid)["ability_buttons"][steal]
        assert button["casts"]["name"] == ABILITIES[stolen]["name"] and button.get("kind") == kind, button
        submit_turn(match, steal, _DEF_PASS)
        assert "kind" not in SOCKETS.snapshot_for(match, sid)["ability_buttons"][steal]
    return True


def scenario_ability_button_availability() -> bool:
    fury = "fury_of_azzinoth"
    for class_id in CLASSES:
        match = make_match(class_id, class_id, {"weapon": "twin_blades_azzinoth"})
        equipped, bare = (match.state[sid] for sid in match.players)
        def buttons(player):
            return SOCKETS.snapshot_for(match, player.sid)["ability_buttons"]
        assert fury not in buttons(bare) and resolver.action_submission_error(bare, equipped, fury)
        assert buttons(equipped)[fury] == {"usable": True}
        assert resolver.action_submission_error(equipped, bare, fury) is None
        equipped.cooldowns[fury] = [2]
        assert buttons(equipped)[fury] == {"usable": False}
        assert "cooldown" in resolver.action_submission_error(equipped, bare, fury)

    for champion, ability, threshold in (("warrior", "execute", 20), ("priest", "death", 20), ("shaman", "astral_shift", 50)):
        match = make_match(champion, "mage")
        sid, other = match.players
        actor = match.state[sid]
        actor.res.rage = actor.res.rage_max
        subject = actor if ability == "astral_shift" else match.state[other]
        subject.res.hp_max = 100
        subject.res.hp = threshold
        button = SOCKETS.snapshot_for(match, sid)["ability_buttons"][ability]
        assert button["usable"] == (ability == "death") and "proc" not in button
        subject.res.hp -= 1
        ready = SOCKETS.snapshot_for(match, sid)["ability_buttons"][ability]
        assert ready["usable"] and ready["proc"] == ("class" if ability == "astral_shift" else "execute")
        actor.cooldowns[ability] = [1]
        cooling = SOCKETS.snapshot_for(match, sid)["ability_buttons"][ability]
        assert not cooling["usable"] and "proc" not in cooling
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        assert SOCKETS.snapshot_for(match, sid)["ability_buttons"][ability] == ready
        effects.apply_effect_by_id(actor, "stunned")
        stunned = SOCKETS.snapshot_for(match, sid)["ability_buttons"][ability]
        assert not stunned["usable"] and "proc" not in stunned

    match = make_match("mage", "hunter")
    sid, other = match.players
    mage = match.state[sid]
    effects.apply_effect_by_id(mage, "hot_streak")
    mage.res.mp = 19
    assert SOCKETS.snapshot_for(match, sid)["ability_buttons"]["pyroblast"] == {"usable": False, "cost": {"mp": 20}}
    mage.res.mp = 20
    assert SOCKETS.snapshot_for(match, sid)["ability_buttons"]["pyroblast"]["proc"] == "hot-streak"
    submit_turn(match, "pyroblast", _DEF_PASS)
    mage.res.mp = 80
    spent = SOCKETS.snapshot_for(match, sid)["ability_buttons"]["pyroblast"]
    assert not spent["usable"] and "proc" not in spent
    effects.apply_effect_by_id(mage, "hot_streak", overrides={"duration": 1})
    effects.apply_effect_by_id(mage, "stunned", overrides={"duration": 1})
    blocked = SOCKETS.snapshot_for(match, sid)["ability_buttons"]
    assert blocked["iceblock"]["usable"] and not blocked["pyroblast"]["usable"]
    submit_turn(match, _DEF_PASS, _DEF_PASS)
    assert SOCKETS.snapshot_for(match, sid)["ability_buttons"]["pyroblast"] == spent
    hunter = match.state[other]
    hunter.dead_hunter_pets["frostsaber"] = True
    effects.apply_effect_by_id(hunter, "arcane_surge")
    effects.apply_effect_by_id(hunter, "aspect_of_turtle")
    buttons = SOCKETS.snapshot_for(match, other)["ability_buttons"]
    assert all(not buttons[k]["usable"] and "proc" not in buttons[k] for k in ("call_saber", "kill_command", "arcane_shot"))

    match = make_match("druid", "mage", {"armor": "challengers_chestplate"})
    sid = match.players[0]
    druid = match.state[sid]
    effects.apply_effect_by_id(druid, "tree_form")
    druid.res.mp = 70
    buttons = SOCKETS.snapshot_for(match, sid)["ability_buttons"]
    assert buttons["wild_growth"] == {"cost": {"mp": 84}, "usable": False}
    assert "cost" not in buttons["innervate"] and "claw" not in buttons
    druid.res.mp = 40
    assert SOCKETS.snapshot_for(match, sid)["ability_buttons"]["wild_growth"]["cost"] == {"mp": 70}
    submit_turn(match, "bear", _DEF_PASS)
    assert SOCKETS.snapshot_for(match, sid)["ability_buttons"]["frenzied_regeneration"] == {"usable": False}
    druid.res.rage = 75
    bear = SOCKETS.snapshot_for(match, sid)["ability_buttons"]
    assert bear["frenzied_regeneration"] == {"usable": True, "cost": {"rage": 50}}
    assert "cost" not in bear["swipe"] and "wild_growth" not in bear
    return True


def scenario_class_presentation_snapshots() -> bool:
    prep = MatchState(room_id="prep", players=["p1", "p2"])
    transport = Mock()
    with prep.turn_lock:
        SOCKETS._deliver_match_setup_locked(transport, prep)
    options = next(payload for (event, payload), _ in transport.emit.call_args_list if event == "duel_prep_options")
    assert list(options["classes"]) == list(CLASSES)
    for key, info in CLASSES.items():
        assert options["classes"][key] == {"name": info["name"]}
        prep.picks["p1"] = {"class_id": key}
        own = SOCKETS.snapshot_for(prep, "p1")
        assert own["you_class_id"] == key and own["you_class"] == info["name"] + " (YOU)"
        assert own["you_resource"] == info["resource_display"]["primary"]
        other = SOCKETS.snapshot_for(prep, "p2")
        assert other["enemy_class_id"] is None and other["enemy_class"] == "Unselected"
        assert other["you_class_id"] is None and other["enemy_resource"]["id"] == "mp"
        match = make_match(key, "mage")
        combat = SOCKETS.snapshot_for(match, match.players[1])
        assert combat["enemy_class_id"] == key and combat["enemy_class"] == info["name"]
        assert combat["enemy_resource"] == own["you_resource"]
    prep.picks["p1"] = {"class_id": "unknown"}
    invalid = SOCKETS.snapshot_for(prep, "p1")
    assert invalid["you_class_id"] is None and invalid["you_class"] == "Unselected (YOU)"
    return True


def scenario_invalid_class_rejected() -> bool:
    match = MatchState(room_id="invalid-class", players=["p1_sid", "p2_sid"], phase="prep", seed=123)
    match.picks["p1_sid"] = {"class_id": "warlock"}
    match.picks["p2_sid"] = {"class_id": "adventurer", "items": {"weapon": "dagger"}}

    try:
        apply_prep_build(match)
    except ValueError as exc:
        assert "unknown class_id 'adventurer'" in str(exc), "invalid class error should mention the rejected class id"
    else:
        raise AssertionError("apply_prep_build should reject unknown class ids instead of creating a fake class")

    assert not match.state, "invalid prep build should not create partial player state"
    return True


def scenario_valid_class_id_is_normalized_before_build() -> bool:
    match = MatchState(room_id="normalized-class", players=["p1_sid", "p2_sid"], phase="prep", seed=123)
    match.picks["p1_sid"] = {"class_id": " WarLock "}
    match.picks["p2_sid"] = {"class_id": "warrior"}

    apply_prep_build(match)

    assert match.state["p1_sid"].build.class_id == "warlock", "valid class ids should be normalized before combat"
    assert match.state["p1_sid"].res.hp == match.state["p1_sid"].res.hp_max, "normalized class should still build a valid player state"
    return True


def scenario_prep_selection_name_uses_current_submission() -> bool:
    assert SOCKETS._prep_selection_name({"class_id": "warrior"}) == "Warrior", "class submissions should log the chosen class"
    assert SOCKETS._prep_selection_name({"items": {"weapon": "thunderfury"}}) == "Thunderfury, Blessed Blade of the Windseeker", "weapon submissions should log the weapon name"
    assert SOCKETS._prep_selection_name({"items": {"armor": "leather_armor"}}) == "Leather Armor", "armor submissions should log the armor name"
    assert SOCKETS._prep_selection_name({"items": {"trinket": "rage_crystal"}}) == "Rage Crystal", "trinket submissions should log the trinket name"
    assert SOCKETS._prep_selection_name({"class_id": "warrior", "items": {"weapon": "thunderfury"}}) == "Warrior", "class submissions should take precedence when sent together"
    return True


def scenario_command_input_normalizes_abilities_and_items() -> bool:
    assert resolver.normalize_command_input(" ring  of   ice ") == "ring_of_ice", "spaces should collapse into underscores"
    assert resolver.normalize_command_input("freeZing trAp") == "freezing_trap", "commands should be case-insensitive"
    for typed in ("Crusader's Greatsword", "crusader\u2019s  GREATSWORD", "\u2018Crusader\u2018s Greatsword\u2019"):
        assert resolver.normalize_command_input(typed) == "crusaders_greatsword", "names keep their apostrophes, IDs have none"
    assert resolver.normalize_command_input("rage cristal") == "rage_cristal", "item commands should normalize the same way"

    match = make_match("mage", "hunter", seed=321)
    submit_action(match, match.players[0], {"ability_id": " ring  of   ice "})
    submit_action(match, match.players[1], {"ability_id": "freeZing trAp"})
    assert match.submitted[match.players[0]]["ability_id"] == "ring_of_ice", "underscore ability input should stay canonical"
    assert match.submitted[match.players[1]]["ability_id"] == "freezing_trap", "mixed-case spaced ability input should normalize before lookup"

    normalized_items = SOCKETS._normalized_item_updates({"": " rage   crystal ", "armor": " leather  armor "})
    assert normalized_items == {"trinket": "rage_crystal", "armor": "leather_armor"}, "item payloads should infer slots and normalize names generically"
    assert SOCKETS._prep_selection_name({"items": {"": " rage   crystal "}}) == "Rage Crystal", "selection logging should use normalized item ids"

    duel_html = _detect_duel_html_path().read_text(encoding="utf-8")
    helper_start = duel_html.index("function submitDuelAction(abilityId) {")
    helper_end = duel_html.index("function sendCommand() {", helper_start)
    action_helper = duel_html[helper_start:helper_end]
    assert "let currentTurn = null;" in duel_html
    assert "currentTurn = data.turn;" in duel_html
    assert 'socket.emit("duel_action", {' in action_helper
    assert "ability_id: abilityId," in action_helper
    assert "turn: currentTurn," in action_helper
    assert 'submitDuelAction(text);' in duel_html
    assert "match_id: logSync.matchId," in action_helper
    assert "duelInput.begin(abilityId)" in action_helper
    assert 'duelInput.select("pass_turn") : submitDuelAction("pass_turn")' in duel_html
    assert duel_html.count('socket.emit("duel_action"') == 1, \
        "Typed commands and Pass Turn must share one action-payload helper"
    assert "currentTurn +=" not in duel_html and "currentTurn++" not in duel_html, \
        "The browser must wait for an authoritative snapshot instead of predicting turns"
    return True


def scenario_shadowfiend_pet_box_hides_turn_counter_badge() -> bool:
    match = make_match("priest", "warrior", seed=150)
    submit_turn(match, "shadowfiend", _DEF_PASS)
    snapshot = SOCKETS.snapshot_for(match, match.players[0])
    fiend = next((pet for pet in snapshot.get("you_pets", []) if pet.get("name") == "Shadowfiend"), None)
    assert fiend is not None, "Shadowfiend should appear in pet snapshot payload"
    labels = [status.get("label") for status in fiend.get("statuses", []) if isinstance(status, dict)]
    assert not any(isinstance(label, str) and label.endswith("T") for label in labels), "Shadowfiend pet box should not include remaining-turn badge text"
    return True


def scenario_champion_mouseover_payload_contract() -> bool:
    match = make_match("warrior", "mage", seed=7101)
    p1_sid, p2_sid = match.players
    p1 = match.state[p1_sid]
    p2 = match.state[p2_sid]
    p1.entity_type = "beast"

    p1.effects.append({"id": "test_atk_boost", "type": "stat_mod", "stat": "atk", "flat": 4})
    p1.effects.append({"id": "test_armor_boost", "type": "stat_mods", "mods": {"physical_reduction": 3, "fire_resist": 2}})
    p2.effects.append({"id": "test_magic_boost", "type": "stat_mods", "mods": {"magic_resist": 2, "arcane_resist": 1}})

    viewer_snapshot = SOCKETS.snapshot_for(match, p1_sid)
    enemy_snapshot = SOCKETS.snapshot_for(match, p2_sid)
    you_payload = viewer_snapshot.get("you_champion_mouseover") or {}
    enemy_payload = viewer_snapshot.get("enemy_champion_mouseover") or {}

    assert you_payload.get("entity_type") == "beast", "Mouseover payload should expose live champion entity_type"
    expected_stats = ("atk", "int", "def", "crit", "acc", "eva", "spirit")
    for stat in expected_stats:
        stat_payload = (you_payload.get("stats") or {}).get(stat)
        assert isinstance(stat_payload, dict), f"Mouseover stat '{stat}' must use structured payload"
        assert {"value", "base", "is_increased"} <= set(stat_payload.keys()), f"Mouseover stat '{stat}' must include value/base/is_increased"
    atk_payload = you_payload.get("stats", {}).get("atk") or {}
    assert atk_payload.get("value") == p1.stats.get("atk", 0) + 4, "Mouseover stats should reflect runtime stat_mod changes"
    assert atk_payload.get("base") == CLASSES[p1.build.class_id]["base_stats"]["atk"], "Mouseover stat base should come from class baseline"
    assert atk_payload.get("is_increased") is True, "Mouseover stat should flag increases above class baseline"

    you_mitigations = you_payload.get("mitigations") or {}
    assert "physical_reduction" in you_mitigations and "magic_resist" in you_mitigations, "Mouseover payload must include mitigation fields"
    assert you_mitigations.get("physical_reduction") == {"value": p1.stats.get("physical_reduction", 0) + 3, "base": 0, "is_increased": True}, "Physical reduction should be structured and compared against normalized base"

    subschool = you_payload.get("subschool_resist") or {}
    for school in ("fire", "frost", "shadow", "arcane", "nature", "holy"):
        assert school in subschool, f"Mouseover payload must include subschool '{school}' resist value"
    assert subschool.get("fire") == {"value": 2, "base": 0, "is_increased": True}, "Subschool resist values should be structured and compared against normalized base"

    assert enemy_payload.get("mitigations", {}).get("magic_resist") == {"value": p2.stats.get("magic_resist", 0) + 2, "base": 0, "is_increased": True}, "Enemy mouseover should expose structured runtime magic resist"
    assert enemy_payload.get("subschool_resist", {}).get("arcane") == {"value": 1, "base": 0, "is_increased": True}, "Enemy mouseover should expose structured runtime subschool resist"

    enemy_view_you_payload = enemy_snapshot.get("enemy_champion_mouseover") or {}
    assert enemy_view_you_payload == you_payload, "Mouseover payload contract should stay stable across friendly/enemy viewer snapshots"
    return True


def scenario_balance_metadata_updates_and_shadowstrike_rename() -> bool:
    assert ABILITIES["shield_of_vengeance"]["cooldown"] == 15, "Shield of Vengeance cooldown should be 15"
    assert ABILITIES["psychic_scream"]["cost"]["mp"] == 6, "Psychic Scream mana cost should be 6"
    assert ABILITIES["mass_dispel"]["cost"]["mp"] == 8, "Mass Dispel mana cost should be 8"
    assert ABILITIES["agony"]["cooldown"] == 20, "Agony cooldown should be 20"
    assert ABILITIES["summon_imp"]["cooldown"] == 3, "Summon Imp cooldown should be 3"
    assert ABILITIES["healthstone"]["cooldown"] == 13, "Healthstone cooldown should be 13"
    assert ABILITIES["eviscerate"]["scaling"] == {"atk": 1.5}, "Eviscerate should scale with 1.5x Attack"
    assert ABILITIES["eviscerate"]["dice"]["type"] == "d10", "Eviscerate should roll a d10"
    assert "shadowstrike" in ABILITIES, "Shadowstrike command should exist"
    assert ABILITIES["shadowstrike"]["name"] == "Shadowstrike", "Shadowstrike displayed name should be updated"
    assert "shadow_blade" not in ABILITIES, "Legacy shadow_blade command should be removed after rename"
    return True


def scenario_damage_school_documentation() -> bool:
    html = _detect_duel_html_path().read_text(encoding="utf-8")
    for key, ability in ABILITIES.items():
        if not (resolver.ability_has_direct_damage(ability) or ability.get("dot")
                or "attack" in ability.get("tags", ()) or key == "shield_of_vengeance"):
            continue
        school = ability.get("subschool") or ability.get("school") or ability["damage_type"]
        heading = f"<h4>{ability['name']}</h4>"
        if key == "fury_of_azzinoth":
            heading = '<h4 class="doc-item-name">Twin Blades of Azzinoth</h4>'
        card = html.partition(heading)[2].partition("</div>")[0]
        assert f"{school.title()} damage" in card, f"Missing damage school in {key} documentation"
    for text in ("Burn deals 2 Fire damage", "Void Blade deals an extra [Intellect (0.4x) + d4] Shadow damage",
                 "for [Attack (0.5x) + d3] Nature damage", "duplicate offensive spells with their original damage school"):
        assert html.count(text) == 2, f"Expected Codex and equipment tooltip: {text}"
    assert "Wildfire Burn for [Attack (0.5x) + d4] Fire damage per turn" in html
    assert "4-turn physical bleed, dealing [Attack (0.4x) + d2] Physical damage" in html
    return True


def scenario_duel_html_agony_docs_updated() -> bool:
    duel_html_text = _detect_duel_html_path().read_text(encoding="utf-8")
    assert "<h4>Agony</h4>" in duel_html_text, "Agony docs header should be present"
    assert '<p><span class="stat">Cost: 20 Mana</span> | <span class="stat">Cooldown: 20</span></p>' in duel_html_text, "Agony docs cost/cooldown should be updated"
    assert '<p><span class="stat">Command: <span class="kbd">agony</span></span></p>' in duel_html_text, "Agony docs command should be present"
    assert "Inflicts Agony for 10 turns. Deals increasing Shadow damage from 1 up to 10 per turn. Not dispellable and not stackable. Agony ignores Magic Resist and Damage Reductions." in duel_html_text, "Agony docs description should match the requested wording exactly"

    overpower_start = duel_html_text.index("<h4>Overpower</h4>")
    overpower_card = duel_html_text[
        overpower_start : duel_html_text.index("</div>", overpower_start)
    ]
    assert "Generates Rage equal to damage dealt on HP" in overpower_card, \
        "Overpower docs should qualify Rage generation as actual HP damage"
    assert "Generates Rage equal to damage dealt and grants" not in overpower_card, \
        "The old unqualified Overpower Rage sentence should be absent"
    assert "Cost: 0 Rage" in overpower_card and "Type: Physical" in overpower_card \
        and "Cooldown: 0" in overpower_card, \
        "The rest of Overpower's cost/type/cooldown row should remain unchanged"
    assert 'Command: <span class="kbd">overpower</span>' in overpower_card, \
        "Overpower's command should remain unchanged"
    assert '<span class="stat">Onslaught</span>' in overpower_card, \
        "Overpower's existing Onslaught markup should remain unchanged"
    return True


def scenario_legendary_fx_rendering_paths() -> bool:
    """Pin production template wiring. The offline browser fixture exercises behavior."""
    html = _detect_duel_html_path().read_text(encoding="utf-8")
    for panel, player in (("friendly", "you"), ("enemy", "enemy")):
        for slot in ("weapon", "armor", "trinket"):
            assert re.search(
                rf"setFriendlyItemLabel\({panel}{slot.title()},\s*data\.{player}_items\.{slot}\)",
                html,
            ), f"{panel} {slot} must use the shared equipment renderer"
    label = html.split("function setItemLabel(", 1)[1].split("function splitChampionLabel(", 1)[0]
    cleanup = label.index("disposeLegendaryFx(element)")
    assert cleanup < label.index("element.textContent") and cleanup < label.index("element.innerHTML")
    assert label.index("renderTextWithFxTags(") < label.index("initLegendaryFx(element)")
    log = html.split("function appendLine(", 1)[1].split("function appendChatMessage(", 1)[0]
    assert log.index("logDiv.appendChild(line)") < log.index("initLegendaryFx(line)")
    return True


def scenario_bounded_browser_history() -> bool:
    """Pin both render paths to the limits exercised in the offline browser fixture."""
    html = _detect_duel_html_path().read_text(encoding="utf-8")
    assert "const MAX_COMBAT_LOG_ENTRIES = 500;" in html
    assert "const MAX_CHAT_MESSAGES = 200;" in html
    history = html.split("function finishHistoryAppend(", 1)[1].split("applyDocumentationItemRarityColors();", 1)[0]
    assert "lastLogLength" not in history
    assert history.index("beforeRemove?.(entry)") < history.index("entry.remove()")
    assert "disposeLegendaryFx(entry)" in history
    for container, limit in (("logDiv", "MAX_COMBAT_LOG_ENTRIES"), ("chatBox", "MAX_CHAT_MESSAGES")):
        before = history.index(f"nearHistoryBottom({container})")
        append = history.index(f"{container}.appendChild(")
        cleanup = ", disposeLogEntry" if container == "logDiv" else ""
        assert before < append < history.index(f"finishHistoryAppend({container}, {limit}, following{cleanup})")
    return True


def scenario_demonic_circle_teleport_uses_exact_log_tooltip() -> bool:
    """Demonic Circle keeps the existing highlighter while excluding Teleport."""
    duel_html_text = _detect_duel_html_path().read_text(encoding="utf-8")

    warlock_names = [a["name"] for a in ABILITIES.values() if "warlock" in a.get("classes", ())]
    assert warlock_names.index("Demonic Circle: Teleport") < warlock_names.index("Demonic Circle")
    assert r"pattern = /\bDemonic Circle\b(?!: Teleport)/g;" in duel_html_text
    demonic_circle_pattern = re.compile(r"\bDemonic Circle\b(?!: Teleport)")
    assert demonic_circle_pattern.search("Demonic Circle"), "Standalone Demonic Circle should still match"
    assert not demonic_circle_pattern.search("Demonic Circle: Teleport"), \
        "The short-name exception must not split the full Teleport name"

    assert "function stampAbilityTips(html) {" in duel_html_text, \
        "The existing ability-tooltip stamper must remain present"
    assert "if (abilityTipData[unescapeHtml(name)]) {" in duel_html_text, \
        "Ability tooltip stamping must look up the plain name, because the line is escaped already"
    assert 'data-tip-ability="${name.replace(/"/g, \'&quot;\')}"' in duel_html_text, \
        "The existing stamper should keep the exact matched ability name as its tooltip key"

    assert "function stampPetTips(html) {" in duel_html_text and "if (petTipData[name]) {" in duel_html_text, \
        "The existing pet-tooltip fallback must remain present"
    assert "line.innerHTML = stampPetTips(stampAbilityTips(renderDamageLine(msg, ranges)));" in duel_html_text, \
        "Ability and pet tooltip stamping order must remain unchanged"
    assert 'const PET_NAMES = new Set(["Frostsaber", "Emerald Serpent", "Barrens Boar", "Imp", "Mana Tide Totem", "Capacitor Totem", "Spirit Link Totem"]);' in duel_html_text, \
        "Companion and totem tooltip fallback names must remain unchanged"
    assert {"Penance", "Penance (Self)", "Call Frostsaber", "Call Emerald Serpent", "Call Barrens Boar"} <= {
        a["name"] for a in ABILITIES.values() if a.get("classes")
    }
    assert r"pattern = /(?<!(?:Avenging|Primal)\s)\bWrath\b/g;" in duel_html_text
    return True


def scenario_mindgames_complete_entity_aware_description() -> bool:
    expected = (
        "Applies a 1-turn debuff to the enemy. Damage caused by the target heals "
        "each entity it would damage, while healing caused by the target deals "
        "equal Shadow damage to each entity it would heal."
    )
    duel_html_text = _detect_duel_html_path().read_text(encoding="utf-8")
    assert f"<p>{expected}</p>" in duel_html_text
    assert ABILITIES["mindgames"].get("description") == expected
    assert "target healing into self-damage" not in duel_html_text
    return True


def scenario_effect_panel_payload_normalization() -> bool:
    match = make_match("warrior", "warlock", seed=6106)
    warrior_sid, warlock_sid = match.players
    warrior = match.state[warrior_sid]

    effects.apply_effect_by_id(warrior, "die_by_sword", overrides={"duration": 2})
    effects.apply_effect_by_id(warrior, "die_by_sword_mitigation", overrides={"duration": 2})
    effects.apply_effect_by_id(warrior, "hot_streak", overrides={"duration": 3})
    effects.apply_effect_by_id(warrior, "agony", overrides={"duration": 4, "source_sid": warlock_sid})
    effects.apply_effect_by_id(warrior, "dragon_roar_bleed", overrides={"duration": 3, "source_sid": warlock_sid})
    effects.apply_effect_by_id(warrior, "raptor_strike_proc", overrides={"duration": 2})
    effects.apply_effect_by_id(warrior, "arcane_surge", overrides={"duration": 2})
    effects.apply_effect_by_id(warrior, "rip_ready", overrides={"duration": 2})
    effects.apply_effect_by_id(warrior, "starfire_ready", overrides={"duration": 2})
    effects.apply_effect_by_id(warrior, "mind_blast_empowered", overrides={"duration": 2})
    effects.apply_effect_by_id(warrior, "burn", overrides={"duration": 3, "tick_damage": 2, "source_sid": warlock_sid})
    effects.apply_effect_by_id(warrior, "crusader_empower", overrides={"duration": 1})
    effects.apply_effect_by_id(warrior, "ambush", overrides={"duration": 2})
    effects.apply_effect_by_id(warrior, "blocking_defence", overrides={"duration": 1})
    effects.apply_effect_by_id(warrior, "bear_form_stats", overrides={"duration": 2})
    effects.apply_effect_by_id(
        warrior,
        "stunned",
        overrides={"duration": 1, "source_ability_name": "Hammer of Justice", "school": "magical"},
    )
    effects.apply_effect_by_id(
        warrior,
        "stunned",
        overrides={"duration": 2, "source_ability_name": "Maim", "school": "physical"},
    )

    before = state_extract(match)
    panel = effects.build_effect_panel_payload(warrior)
    after = state_extract(match)
    assert before == after, "Effect-panel payload helper should be read-only and must not mutate gameplay state"

    assert list(panel.keys()) == ["buffs_physical", "buffs_magical", "debuffs_physical", "debuffs_magical", "debuffs_disease", "debuffs_poison"], "Effect panel payload should expose exactly six ordered buckets"
    physical_buffs = [entry.get("name") for entry in panel["buffs_physical"]]
    magical_buffs = [entry.get("name") for entry in panel["buffs_magical"]]
    physical_debuffs = [entry.get("name") for entry in panel["debuffs_physical"]]
    magical_debuffs = [entry.get("name") for entry in panel["debuffs_magical"]]
    all_names = set(physical_buffs + magical_buffs + physical_debuffs + magical_debuffs)
    all_entries = [entry for bucket in panel.values() for entry in bucket]

    assert all("description" in entry for entry in all_entries), "Each visible effect entry should include a description field"
    assert all("stacks" not in entry for entry in all_entries), "Non-stackable payload entries should not include stack counts"
    assert physical_buffs.count("Die by the Sword") == 1, "Die by the Sword should appear exactly once as a physical buff"
    assert "Killing Frenzy" in physical_buffs, "Raptor Strike proc should render as Killing Frenzy in physical buffs"
    assert "Ambush" in physical_buffs, "Ambush should appear as a physical buff"
    assert "Hot Streak" in magical_buffs, "Hot Streak should appear in magical buffs"
    assert "Arcane Surge" in magical_buffs, "Arcane Surge should render as Arcane Surge in magical buffs"
    assert "Astral Surge" in magical_buffs, "Starfire proc should render as Astral Surge in magical buffs"
    assert "Mind Assault" in magical_buffs, "Mind Blast empowerment should render as Mind Assault in magical buffs"
    assert "Crusader's Might" in magical_buffs, "Crusader's Greatsword proc should render as Crusader's Might in magical buffs"
    assert "Sharpened Claws" in physical_buffs, "Rip proc should render as Sharpened Claws in physical buffs"
    assert "Rending Roar" in physical_debuffs, "Dragon Roar bleed should render as Rending Roar in physical debuffs"
    assert "Maim" in physical_debuffs and "Maim" not in magical_debuffs, "Maim should classify as a physical debuff"
    assert "Agony" in magical_debuffs, "Agony should appear in magical debuffs"
    assert "Fire Burn" in magical_debuffs, "Wand of Fire burn should render as Fire Burn in magical debuffs"
    assert "Hammer of Justice" in magical_debuffs, "Shared stunned runtime effects should safely fallback into debuff buckets"
    entries_by_name = {entry.get("name"): entry for entry in all_entries}
    assert entries_by_name["Rending Roar"].get("description") == "Dragon Roar bleed deals Physical damage each turn.", "Rending Roar description should match source text"
    assert entries_by_name["Mind Assault"].get("description") == "Mind Blast empowered.", "Mind Assault description should match source text"
    assert entries_by_name["Fire Burn"].get("description") == "Deals Fire damage each turn (can be dispelled).", "Fire Burn description should match source text"
    assert entries_by_name["Ambush"].get("description") == "Able to cast Ambush (if not on cooldown).", "Ambush description should match source text"
    assert entries_by_name["Crusader's Might"].get("description") == "Next offensive ability deals 20% more damage.", "Crusader's Might should expose its exact active-effect mouseover description"
    assert all("duration" not in str(entry.get("description") or "").lower() for entry in all_entries), "Descriptions should not duplicate duration wording"
    assert "Blocking Defence" not in all_names and "Guarded" not in all_names, "Implementation-detail redirect helpers should not leak into the panel"
    assert "bear_form_stats" not in all_names and "Bear Form Stats" not in all_names, "Companion stat effects should not leak into the panel"

    snapshot = SOCKETS.snapshot_for(match, warrior_sid)
    assert snapshot.get("you_effect_panel") == panel, "Snapshot should expose viewer effect panel payload as normalized backend data"
    enemy_panel = snapshot.get("enemy_effect_panel")
    assert isinstance(enemy_panel, dict) and list(enemy_panel.keys()) == ["buffs_physical", "buffs_magical", "debuffs_physical", "debuffs_magical", "debuffs_disease", "debuffs_poison"], "Enemy snapshot should also expose all six effect panel buckets"
    return True


def scenario_high_risk_snapshot_payload_stability_pack() -> bool:
    match = make_match("warrior", "hunter", seed=8601)
    p1_sid, p2_sid = match.players
    submit_turn(match, _DEF_PASS, "call_saber")
    submit_turn(match, _DEF_PASS, "turtle")
    p1_snapshot = SOCKETS.snapshot_for(match, p1_sid)
    p2_snapshot = SOCKETS.snapshot_for(match, p2_sid)
    assert isinstance(p1_snapshot.get("you_effect_panel"), dict) and isinstance(p1_snapshot.get("enemy_effect_panel"), dict), "Viewer snapshot should expose both friendly/enemy effect panels"
    assert isinstance(p2_snapshot.get("you_effect_panel"), dict) and isinstance(p2_snapshot.get("enemy_effect_panel"), dict), "Enemy-view snapshot should also expose both effect panels"
    assert p1_snapshot.get("you_entity_type") == "humanoid" and p1_snapshot.get("enemy_entity_type") == "humanoid", "Champion entity types should be present in snapshots"
    assert any(isinstance(pet.get("entity_type"), str) and pet.get("entity_type") for pet in p1_snapshot.get("you_pets", []) + p1_snapshot.get("enemy_pets", [])), "Pet entity types should be present in snapshot payload"

    hunter = match.state[p2_sid]
    saber = _active_pet(hunter, "frostsaber")
    assert saber is not None, "Frostsaber should be present before pet removal check"
    saber.hp = 1
    match.state[p1_sid].res.rage = 10
    submit_turn(match, "dragon_roar", _DEF_PASS)
    post_death_snapshot = SOCKETS.snapshot_for(match, p2_sid)
    assert not any(pet.get("name") == "Frostsaber" for pet in post_death_snapshot.get("you_pets", [])), "Pet panel state should clear after pet death/removal"

    target = match.state[p1_sid]
    effects.apply_effect_by_id(target, "ice_barrier", overrides={"duration": 8})
    effects.add_absorb(target, 3, source_name="Ice Barrier", effect_id="ice_barrier")
    assert any(entry.get("name") == "Ice Barrier" for entry in SOCKETS.snapshot_for(match, p1_sid)["you_effect_panel"]["buffs_magical"]), "Shield should appear in snapshot panel while active"
    effects.consume_absorbs(target, 3)
    after_consume_snapshot = SOCKETS.snapshot_for(match, p1_sid)
    assert not any(entry.get("name") == "Ice Barrier" for entry in after_consume_snapshot["you_effect_panel"]["buffs_magical"]), "Consumed shield should be removed from snapshot panel payload"
    return True


def scenario_ability_doc_type_labels_and_druid_stat_rows() -> bool:
    """Rendered Type fields carry a bare direct damage school and nothing else.

    Any Type field the documentation renders must contain exactly one of the
    seven direct schools -- no "Magic (...)" wrapper and no targeting qualifier.
    Properties such as AoE, Single Target, Healing, Defensive, Utility, and
    Crowd Control are communicated by the top-right documentation icons, so
    they never appear as a school. The non-damaging abilities covered by this
    documentation update must not display a Type field; their plain
    "Cost | Cooldown" row is preserved. Druid rows additionally drop every
    "Form Required" label -- the lane's form card already states the form.

    This scenario checks representative damaging abilities and the enumerated
    non-damaging ones. It does not assert that every damaging ability in the
    documentation carries a Type field; that invariant is not established here.
    """
    duel_html_text = _detect_duel_html_path().read_text(encoding="utf-8")
    direct_schools = {"Physical", "Fire", "Frost", "Shadow", "Arcane", "Nature", "Holy"}

    def doc_card(ability_name: str) -> str:
        heading = f"<h4>{ability_name}</h4>"
        assert duel_html_text.count(heading) == 1, \
            f"{ability_name} should have exactly one documentation card"
        start = duel_html_text.index(heading)
        return duel_html_text[start : duel_html_text.index("</div>", start)]

    def stat_labels(ability_name: str) -> list[str]:
        """Return the stat labels of an ability card's first stat row."""
        row = re.search(r"<p>(.*?)</p>", doc_card(ability_name), re.S)
        assert row is not None, f"{ability_name} should document a stat row"
        return re.findall(r'<span class="stat">([^<]*)</span>', row.group(1))

    # 1. The redundant magical wording is gone everywhere.
    assert "Type: Magic (" not in duel_html_text, \
        'Type labels must not wrap the school in "Magic (...)"'

    # 2/3. Every rendered Type label is a bare direct damage school: no
    # qualifiers such as "Type: Holy (capped AoE)" and no icon-communicated
    # property masquerading as a school.
    rendered_types = set(re.findall(r'<span class="stat">Type: ([^<]*)</span>', duel_html_text))
    assert rendered_types <= direct_schools, \
        f"Unexpected Type labels in the docs: {sorted(rendered_types - direct_schools)}"
    for qualified in ("Type: Holy (", "Type: Nature (", "Type: Physical ("):
        assert qualified not in duel_html_text, \
            f"Type labels must not carry qualifiers ({qualified!r})"
    for icon_property in (
        "Type: AoE", "Type: Single Target", "Type: Healing", "Type: Defensive",
        "Type: Utility", "Type: Mobility", "Type: Crowd Control", "Type: Summon",
        "Type: Immunity",
    ):
        assert icon_property not in duel_html_text, \
            f"{icon_property!r} is communicated by the doc icons, not by a Type field"

    # Representative damaging abilities across the classes whose labels this
    # update touched: each simplified label still names its direct school.
    damaging_schools = {
        "Basic Attack": "Physical",
        "Mortal Strike": "Physical",
        "Eviscerate": "Physical",
        "Multi-Shot": "Physical",
        "Fireball": "Fire",
        "Lava Lash": "Fire",
        "Frost Shock": "Frost",
        "Arcane Barrage": "Arcane",
        "Astral Explosion": "Arcane",
        "Chain Lightning": "Nature",
        "Divine Storm": "Holy",
    }
    for ability_name, school in damaging_schools.items():
        assert f"Type: {school}" in stat_labels(ability_name), \
            f"{ability_name} should display its direct school as Type: {school}"

    # 4. The non-damaging abilities covered by this documentation update do not
    # display a Type field, and their existing "Cost | Cooldown" row is
    # preserved as-is.
    non_damaging = (
        "Die by the Sword", "Ignore Pain", "Ice Block", "Blink", "Ice Barrier",
        "Ring of Ice", "Cheap Shot", "Vanish", "Cloak of Shadows", "Evasion",
        "Thistle Tea", "Healthstone", "Unending Resolve", "Fear", "Holy Light",
        "Hammer of Justice", "Divine Shield", "Lay on Hands", "Pain Suppression",
        "Psychic Scream", "Mass Dispel", "Aspect of the Turtle", "Flare",
        "Freezing Trap", "Disengage", "Kill Command", "Healing Stream",
        "Astral Shift", "Mana Tide Totem",
    )
    for ability_name in non_damaging:
        labels = stat_labels(ability_name)
        assert not any(label.startswith("Type:") for label in labels), \
            f"{ability_name} is non-damaging and must not display a Type field"
    assert '<h4>Vanish</h4>\n            <p><span class="stat">Cost: Free</span> | ' \
        '<span class="stat">Cooldown: 15</span></p>' in duel_html_text, \
        "Non-damaging rows must keep the existing Cost | Cooldown format"

    # 5. Druid rows no longer repeat the form requirement.
    assert "Form Required" not in duel_html_text, \
        "Druid rows must not label the required form; the lane's form card states it"

    # 6/7. Druid damaging rows read Cost | Type | Cooldown, non-damaging rows
    # read Cost | Cooldown, and the passive row stays passive-only.
    druid_damaging_rows = {
        "Maul": ["Cost: 0 Rage", "Type: Physical", "Cooldown: 0"],
        "Swipe": ["Cost: 0 Rage", "Type: Physical", "Cooldown: 10"],
        "Claw": ["Cost: 10 Energy", "Type: Physical", "Cooldown: 0"],
        "Shred": ["Cost: 15 Energy", "Type: Physical", "Cooldown: 2"],
        "Rip": ["Cost: 0 Energy", "Type: Physical", "Cooldown: 0"],
        "Wrath": ["Cost: 15 Mana", "Type: Nature", "Cooldown: 3"],
        "Starfire": ["Cost: 20 Mana", "Type: Arcane", "Cooldown: 0"],
        "Mangle": ["Cost: 0 Rage", "Type: Physical", "Cooldown: 6"],
        "Thrash": ["Cost: 15 Rage", "Type: Physical", "Cooldown: 5"],
        "Pulverize": ["Cost: 25 Rage", "Type: Physical", "Cooldown: 12"],
        "Rake": ["Cost: 15 Energy", "Type: Physical", "Cooldown: 6"],
        "Ferocious Bite": ["Cost: 25 Energy", "Type: Physical", "Cooldown: 10"],
        "Primal Wrath": ["Cost: 20 Energy", "Type: Physical", "Cooldown: 6"],
        "Moonfire": ["Cost: 5 Mana", "Type: Arcane", "Cooldown: 0"],
        "Sunfire": ["Cost: 5 Mana", "Type: Nature", "Cooldown: 6"],
        "Starsurge": ["Cost: 15 Mana", "Type: Arcane", "Cooldown: 10"],
        "Starfall": ["Cost: 25 Mana", "Type: Arcane", "Cooldown: 12"],
    }
    for ability_name, expected in druid_damaging_rows.items():
        assert stat_labels(ability_name) == expected, \
            f"Damaging Druid row {ability_name} should read Cost | Type | Cooldown"

    druid_non_damaging_rows = {
        "Frenzied Regeneration": ["Cost: up to 50 Rage", "Cooldown: 30"],
        "Ironfur": ["Cost: 25 Rage", "Cooldown: 0"],
        "Tiger's Fury": ["Cost: 0 Energy", "Cooldown: 15"],
        "Celestial Alignment": ["Cost: 0 Mana", "Cooldown: 25"],
        "Rejuvenation": ["Cost: 10 Mana", "Cooldown: 5"],
        "Nature's Cure": ["Cost: 5 Mana", "Cooldown: 8"],
        "Ironbark": ["Cost: 15 Mana", "Cooldown: 20"],
        "Nature's Swiftness": ["Cost: 0 Mana", "Cooldown: 20"],
        "Barkskin": ["Cost: 0 Rage", "Cooldown: 15"],
        "Maim": ["Cost: 10 Energy", "Cooldown: 15"],
        "Prowl": ["Cost: 0 Energy", "Cooldown: 15"],
        "Cyclone": ["Cost: 0 Mana", "Cooldown: 20"],
        "Typhoon": ["Cost: 0 Mana", "Cooldown: 5"],
        "Wild Growth": ["Cost: 70 Mana", "Cooldown: 0"],
        "Regrowth": ["Cost: 15 Mana", "Cooldown: 15"],
        "Innervate": ["Cost: 0 Mana", "Cooldown: 50"],
    }
    for ability_name, expected in druid_non_damaging_rows.items():
        assert stat_labels(ability_name) == expected, \
            f"Non-damaging Druid row {ability_name} should read Cost | Cooldown"

    for passive in ("The Rage Within", "Shooting Stars"):
        assert stat_labels(passive) == ["Passive"], \
            f"{passive} should keep a concise passive-only label"
        for absent in ("Type:", "Cost:", "Cooldown:", "kbd"):
            assert absent not in doc_card(passive), \
                f"{passive} is passive-only and must not document {absent!r}"

    # 8/9. Icon coverage for the two rows whose properties are only visible
    # through the top-right icon cluster.
    def icon_members(category: str) -> str:
        listing = re.search(rf'"{category}": \[([^\]]*)\]', duel_html_text)
        assert listing is not None, f"Icon category {category} should exist"
        return listing.group(1)

    assert '"Prowl"' in icon_members("Defensive"), \
        "Prowl should carry the Defensive icon"
    assert '"Kill Command"' in icon_members("Healing"), \
        "Kill Command should carry the Healing icon"
    assert '"Kill Command"' in icon_members("Utility"), \
        "Kill Command should carry the Utility icon"
    return True


def scenario_codex_crowd_control_cards_show_their_school() -> bool:
    """Every crowd control card has the icon of its school, and a magical one names its subschool."""
    html = _detect_duel_html_path().read_text(encoding="utf-8")

    def icon_members(category: str) -> set[str]:
        return set(re.findall(r'"([^"]+)"', re.search(rf'"{category}": \[([^\]]*)\]', html)[1]))

    # The icon's mouseover is its category name.
    assert '"Physical Attack": ' not in html and '"Magical Attack": ' not in html, "The school icons should not say Attack"
    icons = {"physical": icon_members("Physical"), "magical": icon_members("Magical")}

    by_name = {ability["name"]: ability for ability in ABILITIES.values()}
    for school, names in icons.items():
        for name in names:
            real_school = effects.normalize_school(by_name[name].get("school") or by_name[name].get("damage_type"))
            assert real_school == school, f"{name} has the {school} icon, combat uses {real_school}"

    def applying_crowd_control(field: str) -> set[str]:
        return {
            ability["name"]
            for ability in ABILITIES.values()
            for entry in ability.get(field) or []
            if entry.get("id") and effects.is_crowd_control_effect(effects.build_effect(entry["id"]))
        }

    # Typhoon and the Capacitor Totem have the icon as well: one spoils attacks, the other stuns through its totem.
    # Frost Shock is an attack that also freezes, so it goes without.
    missing = applying_crowd_control("target_effects") - icon_members("Crowd Control")
    assert not missing, f"{sorted(missing)} should have the Crowd Control icon"
    assert "Psychic Scream" not in icon_members("Defensive"), "Psychic Scream is crowd control, not a defensive"
    controls = icon_members("Crowd Control") | applying_crowd_control("target_effects_on_hit")
    assert {"Kidney Shot", "Psychic Scream", "Frost Shock", "Typhoon", "Capacitor Totem"} <= controls, sorted(controls)
    for name in sorted(controls):
        ability = by_name[name]
        assert name in icons[ability["school"]], f"{name} needs the {ability['school']} icon"
        if ability["school"] == "magical":
            card = html.split(f"<h4>{name}</h4>")[1].split("</div>")[0]
            description = re.sub(r"<[^>]+>", "", card.split("<p>")[-1])
            assert ability["subschool"].title() in description, f"{name} should say that it is {ability['subschool']}: {description}"
    return True


def scenario_druid_form_cards_match_live_stats() -> bool:
    """Each form card lists exactly the changes a real shift gives an unequipped Druid."""
    html = _detect_duel_html_path().read_text(encoding="utf-8")
    labels = {
        "atk": "Attack", "int": "Intellect", "def": "Defense", "crit": "Crit",
        "acc": "Accuracy", "eva": "Evasion", "spirit": "Spirit",
        "physical_reduction": "Armor", "magic_resist": "Magic Resist",
    }
    match = make_match("druid", "warrior", seed=123)
    sid, other = match.players
    for command in ("bear", "cat", "moonkin", "moonkin", "tree"):
        submit_turn(match, command, _DEF_PASS)
        snapshot = SOCKETS.snapshot_for(match, sid)
        assert snapshot["you_form"] == command + "_form"
        tip = snapshot["you_champion_mouseover"]
        assert tip == SOCKETS.snapshot_for(match, other)["enemy_champion_mouseover"]
        stats = {**tip["stats"], **tip["mitigations"]}
        changes = {key: stat["value"] - stat["base"] for key, stat in stats.items() if stat["value"] != stat["base"]}
        if command == "bear":
            assert stats["eva"]["value"] == 0
        if command == "moonkin":
            assert changes["int"] == 6, "Moonkin grants +6 Intellect, even after a recast"

        heading = f'<h4>{ABILITIES[command]["name"]}</h4>'
        card = html.split(heading, 1)[1].split("</div>", 1)[0]
        shown = re.findall(r'<span class="stat">([+-]\d+ [^<]+)</span>', card)
        expected = [f"{delta:+d} {labels[key]}" for key, delta in changes.items()]
        assert sorted(shown) == sorted(expected), (command, shown, expected)

    geared = make_match("druid", "warrior", {"trinket": "unstable_arcanocrystal"})
    submit_turn(geared, "bear", _DEF_PASS)
    tip = SOCKETS.snapshot_for(geared, geared.players[0])["you_champion_mouseover"]
    assert tip["stats"]["eva"]["value"] == 3, "Bear Form keeps the trinket's Evasion bonus"
    return True


def scenario_codex_ability_cards_match_the_data() -> bool:
    """The numbers on every hand-written Codex ability card are the ones combat uses."""
    html = _detect_duel_html_path().read_text(encoding="utf-8")
    commands = r'class="kbd">([a-z_]+)<'
    resources = {"Mana": "mp", "Energy": "energy", "Rage": "rage", "Runic Power": "runic_power"}
    checked = set()
    for block in re.split(r'<div class="doc-item[^"]*">', html)[1:]:
        card = block.split("</div>")[0]
        command_line = re.search(r"Commands?:.*?</p>", card, re.S)
        text = " ".join(unescape(re.sub(r"<[^>]+>", "", card)).split())
        for ability_id in re.findall(commands, command_line[0]) if command_line else ():
            ability = ABILITIES[ability_id]
            checked.add(ability_id)

            # A free ability may leave out its cost or put it in words.
            cost = re.search(r"Cost: (\d+) (Mana|Energy|Rage|Runic Power)", text)
            shown_cost = {resources[cost[2]]: int(cost[1])} if cost and int(cost[1]) else {}
            real_cost = {resource: amount for resource, amount in (ability.get("cost") or {}).items() if amount}
            assert shown_cost == real_cost, f"{ability_id}: the card shows cost {shown_cost}, combat uses {real_cost}"

            # Cooldowns of 0 and 1 both mean "ready every turn".
            cooldown = re.search(r"Cooldown: (\d+)", text)
            shown_cooldown = int(cooldown[1]) if cooldown else 0
            real_cooldown = int(ability.get("cooldown", 0) or 0)
            assert max(shown_cooldown, 1) == max(real_cooldown, 1), f"{ability_id}: the card shows cooldown {shown_cooldown}, combat uses {real_cooldown}"

            damage_type = re.search(r"Type: (\w+)", text)
            if damage_type:
                school = ability.get("school") or ability.get("damage_type")
                real_type = "physical" if school == "physical" else ability.get("subschool")
                assert damage_type[1].lower() == real_type, f"{ability_id}: the card shows {damage_type[1]}, combat uses {real_type}"

            multipliers = {float(value) for value in re.findall(r"\((\d+(?:\.\d+)?)x\)|x (\d+(?:\.\d+)?)", text) for value in value if value}
            dot = ability.get("dot") or {}
            retaliation = effects.effect_template(dot["id"]).get("dispel_damage") if dot else None
            for formula in filter(None, (ability, dot, ability.get("hot"), retaliation)):
                dice = (formula.get("dice") or {}).get("type")
                assert not dice or re.search(rf"\b{dice}\b", text), f"{ability_id}: combat rolls {dice}, which its card does not show"
                for value in (formula.get("scaling") or {}).values():
                    assert not multipliers or value in multipliers, f"{ability_id}: combat scales by {value}, the card shows {sorted(multipliers)}"
            if ability.get("dot"):
                turns = ability["dot"]["duration"]
                assert re.search(rf"\b{turns}[- ]turn", text), f"{ability_id}: its card should say that it runs for {turns} turns"

    undocumented = {ability_id for ability_id, ability in ABILITIES.items() if "passive" not in ability["tags"]} - set(re.findall(commands, html))
    assert undocumented <= {"pass_turn"}, f"No Codex entry for {sorted(undocumented)}"
    assert len(checked) > 100, "The scenario should find the ability cards"
    return True


def scenario_duel_mobile_assets_share_the_production_page() -> bool:
    """Phone assets must load once and leave rendering and submission on the existing page."""
    html = _detect_duel_html_path().read_text(encoding="utf-8")
    static = path_discovery.duel_static_directory()
    for asset in ("css/duel-mobile.css", "js/duel-mobile.js"):
        assert html.count(f"versioned_static('{asset}')") == 1, asset
    assert html.index("js/duel-mobile.js") > html.index("function showEffectTip(")
    for element_id in ("log", "chatBox", "cooldownTracker", "commandInput", "mkgTooltip", "mkgChampionTip"):
        assert html.count(f'id="{element_id}"') == 1, element_id

    css = (static / "css/duel-mobile.css").read_text(encoding="utf-8")
    js = (static / "js/duel-mobile.js").read_text(encoding="utf-8")
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S).strip()
    assert css.startswith("@media (max-width: 600px)") and '(max-width: 600px)' in js
    depth = 0
    for index, char in enumerate(css):
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            assert depth > 0 or index == len(css) - 1, "Styles escaped the phone breakpoint"
    assert depth == 0
    assert not re.search(r"\bsocket\s*\.|\.innerHTML\s*=|\bfunction\s+(?:renderRes|flipCard|appendLine)\b", js)
    return True


def scenario_test_path_discovery_is_layout_and_cwd_independent() -> bool:
    """Canonical path discovery covers both layouts and ignores the cwd.

    Gameplay regressions may only depend on runtime artifacts, so they resolve
    duel.html through the shared detector instead of a hardcoded relative path.
    The detector must be able to express the deployed nested location
    (``<app root>/templates/duel.html``) as well as the flat repository one, and
    resolution must be anchored to ``__file__`` so running the suite from the
    repository root and from inside ``games/duel/tests/`` behaves identically.
    Repository-documentation discovery is a separate, template-independent
    lookup that belongs to the architecture suite, so this scenario only checks
    that its candidates are never template directories -- it never requires the
    documents to exist.
    """
    detected = _detect_duel_html_path()
    assert detected.is_file() and detected.name == "duel.html", \
        "The canonical detector must resolve an existing duel.html file"
    assert _detect_duel_html_path is path_discovery.detect_duel_html_path, \
        "harness must expose the shared detector, not a private copy"

    template_candidates_before = path_discovery.duel_html_candidates()
    repository_candidates_before = path_discovery.repository_root_candidates()
    package_root = template_candidates_before[0].parent
    flat_layout = package_root / "duel.html"
    nested_deployment = package_root.parent.parent / "templates" / "duel.html"
    assert flat_layout in template_candidates_before, \
        "The flat repository layout must stay supported"
    assert nested_deployment in template_candidates_before, \
        "The detector must be able to represent <app root>/templates/duel.html"
    assert detected in template_candidates_before, \
        "Detection must return one of the declared candidates"
    assert repository_candidates_before, \
        "Repository-root discovery must declare candidates"
    assert all(
        candidate.name != "templates" for candidate in repository_candidates_before
    ), "Repository documentation must never be looked up inside the template directory"

    # Path resolution is derived from __file__, never from the invocation
    # directory: re-running from another directory must reproduce exactly the
    # values captured above, not merely agree with itself. Several probes are
    # used so the check stays meaningful no matter which directory the suite was
    # launched from -- chdir'ing to the directory we are already in would prove
    # nothing.
    tests_dir = Path(path_discovery.__file__).resolve().parent
    original_cwd = Path(os.getcwd()).resolve()
    probes = [
        directory
        for directory in (tests_dir, tests_dir.parent, Path(tempfile.gettempdir()))
        if directory.is_dir() and directory.resolve() != original_cwd
    ]
    assert probes, "No probe directory differs from the current one; the check would be vacuous"
    try:
        for probe in probes:
            os.chdir(probe)
            assert _detect_duel_html_path() == detected, \
                f"duel.html resolution changed after chdir to {probe}"
            assert path_discovery.duel_html_candidates() == template_candidates_before, \
                f"Template candidates changed after chdir to {probe}"
            assert path_discovery.repository_root_candidates() == \
                repository_candidates_before, \
                f"Repository-root candidates changed after chdir to {probe}"
    finally:
        os.chdir(original_cwd)

    assert _detect_duel_html_path() == detected, \
        "duel.html resolution must be unchanged after restoring the original cwd"
    return True
