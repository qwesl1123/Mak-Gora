"""Run python tests/run_class_effects.py and open the printed URL in a browser."""
import json
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from duel_template import render_duel
from harness import SOCKETS, effects, make_match, submit_turn
from path_discovery import duel_static_directory


PASS = "pass_turn"


def play(room, first, second, *turns, start=1, setup=None, seed=123):
    """Both seats' snapshots, from the one before turn `start` on. Every hit lands, and none is critical."""
    match = make_match(first, second, seed=seed)
    match.room_id = room
    players = [match.state[sid] for sid in match.players]
    for player in players:
        player.stats.update(acc=300, crit=0, eva=0)
        player.res.hp, player.res.hp_max = 400, 500
        player.res.rage = min(100, player.res.rage_max)
        if player.build.class_id != "rogue":
            effects.remove_stealth(player)
    seats = [[], []]
    for number, actions in enumerate((*turns, None), 1):
        if number == start and setup:
            setup(*players)
        if number >= start:
            for seat, sid in zip(seats, match.players):
                seat.append(SOCKETS.snapshot_for(match, sid))
        if actions:
            for player in players:
                player.cooldowns.clear()
            submit_turn(match, *actions)
    return seats


def wounded(enemy_shield):
    """Both have a shield. The enemy's spell breaks the Death Knight's and costs health too."""
    def setup(knight, enemy):
        knight.res.hp, knight.res.hp_max = 110, 130
        for player, amount in ((knight, 3), (enemy, enemy_shield)):
            effects.add_absorb(player, amount, source_name="Ice Barrier", effect_id="ice_barrier")
    return setup


def pets_have(hp):
    def setup(first, second):
        for pet in second.pets.values():
            pet.hp = hp
            pet.hp_max = max(hp, pet.hp_max)
    return setup


if __name__ == "__main__":
    static = duel_static_directory()
    html = re.sub(r'<link\b[^>]*>|<script src=[^>]*></script>', "", render_duel())
    diseases = ("howling_blast", PASS), ("blood_boil", PASS)
    apocalypse = ("apocalypse", "fireball"), ("runic_strike", "fireball")
    # Each entry has the first and the second player's view.
    data = {
        "apocalypse": {
            "two diseases": play("two", "death_knight", "mage", *diseases, *apocalypse, start=3, setup=wounded(12)),
            "three diseases": play("three", "death_knight", "mage", ("raise_dead", PASS), ("empower_rune_weapon", PASS),
                                   *diseases, *apocalypse, start=5, setup=wounded(2), seed=4),
        },
        "mindgames": {
            "a hit": play("hit", "priest", "paladin", ("mindgames", "crusader_strike"), (PASS, PASS)),
            "a heal": play("heal", "priest", "paladin", ("mindgames", "holy_light"), (PASS, PASS)),
        },
        "roar": {
            "a new pet": play("new", "warrior", "hunter", ("dragon_roar", "call_boar")),
            "an old pet": play("old", "warrior", "hunter", (PASS, "call_boar"), ("dragon_roar", PASS), start=2),
            "a third Imp": play("imps", "warrior", "warlock", (PASS, "summon_imp"), (PASS, "summon_imp"),
                                ("dragon_roar", "summon_imp"), start=3, setup=pets_have(60)),
            "a dying pet": play("dying", "warrior", "hunter", (PASS, "call_boar"), ("dragon_roar", PASS), start=2, setup=pets_have(1)),
            "no pet": play("none", "warrior", "mage", ("dragon_roar", PASS)),
        },
        "lasting": {
            "Stealth": play("stealth", "rogue", "hunter", (PASS, "call_boar"), (PASS, "call_saber")),
            "Ice Block": play("ice", "mage", "hunter", ("iceblock", PASS), (PASS, "call_boar"), start=2),
            "Wildfire Burn": play("fire", "mage", "hunter", (PASS, "wildfire_bomb"), (PASS, "call_boar"), start=2),
            "Cyclone": play("cyclone", "hunter", "druid", (PASS, "moonkin"), (PASS, "cyclone"), (PASS, PASS), start=3),
        },
    }
    fixture = Path(__file__).with_name("class_effects.js").read_text(encoding="utf-8")
    html = html.replace("<script>", f"<script>const fixture = {json.dumps(data)};\n{fixture}</script><script>", 1)
    css = (static / "css/duel-mobile.css").read_text(encoding="utf-8")
    js = (static / "js/duel-mobile.js").read_text(encoding="utf-8")
    html = html.replace("</head>", f"<style>{css}</style></head>").replace("</body>", f"<script>{js}</script></body>")
    with NamedTemporaryFile("w", encoding="utf-8", suffix=".html", delete=False) as page:
        page.write(html)
    print(Path(page.name).as_uri())
