"""Run python tests/run_duel_input.py and open the printed URL in a browser."""
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from unittest.mock import patch

from duel_template import render_duel
from harness import ABILITIES, CLASSES, SOCKETS, MatchState, effects, make_match, submit_turn
from path_discovery import detect_duel_html_path


if __name__ == "__main__":
    template = detect_duel_html_path()
    static = next(root / "static" for root in template.parents if (root / "static/js/duel-input.js").is_file())
    # Presentation only. No extra combat class or abilities enter the snapshots.
    multiword = {**CLASSES["mage"], "name": "Death Knight", "color": "#123456", "description": "Fixture description."}
    multiword.pop("doc_order")
    with patch.dict(CLASSES, death_knight=multiword):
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
    ):
        match = make_match(left, right)
        match.room_id = name
        viewer, victim = match.players
        if name == "vanish":
            effects.remove_stealth(match.state[victim])
        if initial == "cat_form":
            effects.apply_form(match.state[victim], initial)
            if name.startswith("prowl-"):
                submit_turn(match, "pass_turn", "prowl")
        elif initial:
            effects.apply_effect_by_id(match.state[victim], initial, overrides={"source_sid": viewer})
        turns = status_turns[name] = [SOCKETS.snapshot_for(match, viewer)]
        submit_turn(match, first, second)
        turns.append(SOCKETS.snapshot_for(match, viewer))
        if name == "kidney":
            submit_turn(match, "pass_turn", "fireball")
            turns.append(SOCKETS.snapshot_for(match, viewer))
    prep = MatchState(room_id="prep", players=["p1", "p2"])
    fixture = Path(__file__).with_name("duel_input.js").read_text(encoding="utf-8")
    data = json.dumps({
        "statusTurns": status_turns,
        "snapshots": snapshots, "forms": forms, "prep": SOCKETS.snapshot_for(prep, "p1"),
        "streak": streak, "short": short, "execute": execute, "circle": circle,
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
