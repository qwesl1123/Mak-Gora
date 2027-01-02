"""Run python tests/run_duel_input.py and open the printed URL in a browser."""
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from unittest.mock import patch

from duel_template import render_duel
from harness import ABILITIES, CLASSES, SOCKETS, MatchState, effects, make_match, resolver, submit_turn
from path_discovery import detect_duel_html_path


if __name__ == "__main__":
    template = detect_duel_html_path()
    static = next(root / "static" for root in template.parents if (root / "static/js/duel-input.js").is_file())
    # Presentation only. No extra combat class or abilities enter the snapshots.
    multiword = {**CLASSES["mage"], "name": "Demon Hunter", "color": "#123456", "description": "Fixture description."}
    multiword.pop("doc_order")
    with patch.dict(CLASSES, demon_hunter=multiword):
        page_html = render_duel()
        options = {key: {"name": data["name"]} for key, data in CLASSES.items()}
    html = re.sub(r'<link\b[^>]*>|<script src=[^>]*></script>', "", page_html)
    snapshots = {}
    for key in CLASSES:
        match = make_match(key, "mage")
        match.room_id = key
        snapshots[key] = SOCKETS.snapshot_for(match, match.players[0])
    forms = {}
    for command in ("bear", "cat", "moonkin", "tree"):
        match = make_match("druid", "mage")
        match.room_id = "druid"
        submit_turn(match, command, "pass_turn")
        druid = match.state[match.players[0]]
        if command == "bear":
            druid.res.rage = 100
        if command == "cat":
            effects.apply_effect_by_id(druid, "rip_ready")
        forms[command] = SOCKETS.snapshot_for(match, match.players[0])
    free = {}
    for name, form, effect_id in (("stars", "moonkin", "shooting_stars"), ("aligned", "moonkin", "celestial_alignment"),
                                  ("swift", "tree", "natures_swiftness")):
        match = make_match("druid", "mage")
        match.room_id = "druid"
        submit_turn(match, form, "pass_turn")
        druid = match.state[match.players[0]]
        effects.apply_effect_by_id(druid, effect_id)
        free[name] = SOCKETS.snapshot_for(match, druid.sid)
    match = make_match("mage", "warrior")
    match.room_id = "mage"
    mage = match.state[match.players[0]]
    effects.apply_effect_by_id(mage, "hot_streak")
    mage.cooldowns["fire_blast"] = [2]
    streak = SOCKETS.snapshot_for(match, mage.sid)
    mage.res.mp = 15
    short = SOCKETS.snapshot_for(match, mage.sid)
    match = make_match("warrior", "mage")
    match.room_id = "warrior"
    warrior, target = (match.state[sid] for sid in match.players)
    warrior.res.rage = 50
    target.res.hp = 10
    execute = SOCKETS.snapshot_for(match, warrior.sid)
    stolen = {}
    for name, enemy, ability in (
        ("fireball", "mage", "fireball"), ("judgment", "paladin", "judgment"), ("shield", "priest", "shield"),
        ("penance", "priest", "penance_self"), ("saber", "hunter", "call_saber"), ("fury", "warrior", "fury_of_azzinoth"),
    ):
        weapon = {"weapon": "twin_blades_azzinoth"} if name == "fury" else None
        match = make_match("death_knight", enemy, None, weapon)
        match.room_id = "death_knight"
        match.state[match.players[0]].res.runic_power = 100
        submit_turn(match, "dark_simulacrum", ability)
        if name == "judgment":
            submit_turn(match, "pass_turn", "hammer_of_justice")
        stolen[name] = SOCKETS.snapshot_for(match, match.players[0])
    match = make_match("warlock", "mage")
    match.room_id = "warlock"
    effects.apply_effect_by_id(match.state[match.players[0]], "demonic_circle")
    circle = SOCKETS.snapshot_for(match, match.players[0])
    # Feed the production playback tests real viewer-formatted turns.
    status_turns = {}
    for name, left, right, initial, first, second in (
        ("cheap", "rogue", "mage", None, "cheap_shot", "fireball"),
        ("kidney", "rogue", "mage", None, "kidney_shot", "fireball"),
        ("fear", "mage", "warrior", "feared", "fireball", "basic_attack"),
        ("freeze", "mage", "warrior", "ring_of_ice_freeze", "fireball", "basic_attack"),
        ("dispel", "priest", "paladin", None, "mass_dispel", "avenging_wrath"),
        ("both", "paladin", "paladin", None, "hammer_of_justice", "hammer_of_justice"),
        ("immune", "rogue", "mage", None, "cheap_shot", "iceblock"),
        ("vanish", "hunter", "rogue", None, "flare", "vanish"),
        ("prowl", "hunter", "druid", "cat_form", "flare", "prowl"),
        ("prowl-bear", "hunter", "druid", "cat_form", "pass_turn", "bear"),
        ("prowl-moonkin", "hunter", "druid", "cat_form", "pass_turn", "moonkin"),
        ("prowl-tree", "hunter", "druid", "cat_form", "pass_turn", "tree"),
        ("mindgames", "priest", "druid", "cat_form", "mindgames", "pass_turn"),
        ("thunderstorm", "shaman", "druid", "cat_form", "thunderstorm", "pass_turn"),
        ("typhoon", "druid", "mage", None, "typhoon", "fireball"),
    ):
        match = make_match(left, right)
        match.room_id = name
        viewer, victim = match.players
        if name == "vanish":
            effects.remove_stealth(match.state[victim])
        if name == "typhoon":
            effects.apply_form(match.state[viewer], "moonkin_form")
        if initial == "cat_form":
            effects.apply_form(match.state[victim], initial)
            if name.startswith("prowl-"):
                submit_turn(match, "pass_turn", "prowl")
        elif initial:
            effects.apply_effect_by_id(match.state[victim], initial, overrides={"source_sid": viewer})
        turns = status_turns[name] = [SOCKETS.snapshot_for(match, viewer)]
        submit_turn(match, first, second)
        turns.append(SOCKETS.snapshot_for(match, viewer))
        if name in ("kidney", "thunderstorm", "typhoon"):
            submit_turn(match, "pass_turn", "pass_turn" if name == "thunderstorm" else "fireball")
            turns.append(SOCKETS.snapshot_for(match, viewer))
    # Bars start from the prior snapshot and move only at the turn's own cues.
    resource_turns = {}
    for name, left, right, setup, *actions in (
        ("multihit", "mage", "warrior", "shield", ("arcane_barrage", "pass_turn"), ("fireball", "pass_turn")),
        ("drain", "warlock", "mage", 40, ("drain_life", "fireball")),
        ("mirror", "warlock", "warlock", None, ("drain_life", "drain_life")),
        ("backlash", "priest", "mage", None, ("death", "fireball")),
        ("rescue", "priest", "mage", 5, ("flash_heal", "fireball")),
        ("lethal", "priest", "mage", 3, ("pass_turn", "fireball")),
        ("form", "druid", "mage", None, ("bear", "fireball")),
        ("victory", "warrior", "mage", 40, ("victory_rush", "pass_turn")),
        ("pact", "warlock", "warrior", None, ("dark_pact", "basic_attack")),
    ):
        # The low champion acts second, so its heal is logged after the hit.
        rescue = name == "rescue"
        # These two turns need a landed Warrior hit to exercise healing and absorption.
        seed = 1 if name in ("victory", "pact") else 123
        match = make_match(*((right, left) if rescue else (left, right)), seed=seed)
        match.room_id = name
        viewer, other = reversed(match.players) if rescue else match.players
        if setup == "shield":
            effects.apply_effect_by_id(match.state[other], "ice_barrier")
            effects.add_absorb(match.state[other], 12, source_name="Ice Barrier", effect_id="ice_barrier")
        elif setup:
            match.state[viewer].res.hp = setup
        turns = resource_turns[name] = [SOCKETS.snapshot_for(match, viewer)]
        for first, second in actions:
            # submit_turn() rejects the overkill that the lethal case needs.
            resolver.submit_action(match, viewer, {"ability_id": first})
            resolver.submit_action(match, other, {"ability_id": second})
            assert resolver.resolve_turn(match)
            turns.append(SOCKETS.snapshot_for(match, viewer))
    match = make_match("warrior", "mage", {"weapon": "shadowmourne"})
    match.room_id = "roar"
    match.state[match.players[0]].res.rage = 100
    match.state[match.players[1]].stats["eva"] = -100
    roar_turn = [SOCKETS.snapshot_for(match, match.players[0])]
    submit_turn(match, "dragon_roar", "pass_turn")
    roar_turn.append(SOCKETS.snapshot_for(match, match.players[0]))
    match = make_match("warrior", "mage", {"weapon": "shadowmourne"})
    match.room_id = "shadowmourne"
    for _ in range(4):
        submit_turn(match, "pass_turn", "pass_turn")
    viewer, other = match.players
    effects.add_absorb(match.state[other], 3, source_name="Ice Barrier", effect_id="ice_barrier")
    turns = resource_turns[match.room_id] = [SOCKETS.snapshot_for(match, viewer)]
    submit_turn(match, "pass_turn", "pass_turn")
    turns.append(SOCKETS.snapshot_for(match, viewer))
    # The Shaman gives HP to the totem, then takes some on the totem's last turn.
    match = make_match("shaman", "warrior")
    match.room_id = "link"
    viewer = match.players[0]
    submit_turn(match, "spirit_link_totem", "pass_turn")
    link_turns = []
    for hp, totem_hp in ((70, 20), (15, 45)):
        shaman = match.state[viewer]
        shaman.res.hp = hp
        shaman.pets["p1_spirit_link_totem"].hp = totem_hp
        # What the page shows before the turn, and the turn.
        before = SOCKETS.snapshot_for(match, viewer)
        submit_turn(match, "pass_turn", "pass_turn")
        link_turns.append((before, SOCKETS.snapshot_for(match, viewer)))
    prep = MatchState(room_id="prep", players=["p1", "p2"])
    fixture = Path(__file__).with_name("duel_input.js").read_text(encoding="utf-8")
    data = json.dumps({
        "statusTurns": status_turns, "resourceTurns": resource_turns, "linkTurns": link_turns, "roarTurn": roar_turn,
        "snapshots": snapshots, "forms": forms, "free": free, "prep": SOCKETS.snapshot_for(prep, "p1"),
        "streak": streak, "short": short, "execute": execute, "circle": circle, "stolen": stolen,
        "options": {"classes": options, "items": SOCKETS.ITEMS, "abilities": ABILITIES},
    })
    html = html.replace("<script>", f"<script>const fixture = {data};\n{fixture}</script><script>", 1)
    for name in ("duel-mobile", "duel-input"):
        css = (static / "css" / f"{name}.css").read_text(encoding="utf-8")
        js = (static / "js" / f"{name}.js").read_text(encoding="utf-8")
        html = html.replace("</head>", f"<style>{css}</style></head>")
        html = html.replace("</body>", f"<script>{js}</script></body>")
    with NamedTemporaryFile("w", encoding="utf-8", suffix=".html", delete=False) as page:
        page.write(html)
    print(Path(page.name).as_uri())
