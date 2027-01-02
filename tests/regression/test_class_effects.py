"""The class effects over the champion boxes: the page finds each one in the log's own words."""
from __future__ import annotations

import re

import path_discovery
from harness import (
    ABILITIES,
    SOCKETS,
    _detect_duel_html_path,
    _player_states,
    effects,
    make_match,
    submit_turn,
)


PASS = "pass_turn"
FILES = [f"duel-{name}.js" for name in (
    "fx-stage", "mindgames", "apocalypse", "plagues", "ice-block", "cyclone", "wildfire", "poison", "stealth", "dragon-roar",
    "turtle-shell", "divine-shield", "druid-forms", "pyroblast", "lava-lash")]


def _duel(first: str, second: str, *turns, weapon: str | None = None, setup=None):
    """Play the turns and return both seats' snapshots, the first player's first."""
    match = make_match(first, second, {"weapon": weapon} if weapon else None)
    for player in _player_states(match):
        player.stats.update(acc=100, crit=0, eva=0, magic_resist=0, physical_reduction=0, **{"def": 0})
        player.res.hp, player.res.hp_max = 400, 500
        player.res.rage = player.res.runic_power = 100
        effects.remove_stealth(player)
    if setup:
        setup(match)
    for actions in turns:
        submit_turn(match, *actions)
    return [SOCKETS.snapshot_for(match, viewer) for viewer in match.players]


def _line(snapshot, text: str) -> tuple[int, str]:
    found = [(index, line) for index, line in enumerate(snapshot["log"]) if text in line]
    assert found, (text, snapshot["log"])
    return found[-1]


def _names(snapshot) -> set[str]:
    """Everything that either champion's effect panel names."""
    return {effect["name"] for side in ("you", "enemy") for group in snapshot[f"{side}_effect_panel"].values() for effect in group}


def scenario_class_effects_agree_with_the_log() -> bool:
    html = _detect_duel_html_path().read_text(encoding="utf-8")
    reader = html[html.index("function markClassEffects("):html.index("function isCurrentSnapshot(")]

    def pattern(source: str, flags: str = "") -> re.Pattern:
        """The page's own expression, so that a change on either side fails here."""
        assert f"/{source}/{flags}" in reader, f"The page no longer looks for {source}"
        return re.compile(source, re.I if "i" in flags else 0)

    twist = pattern(r"Mindgames twists (\d+) healing", "g")
    immune = pattern(r"immune(?: due to [\w' :]+)?!", "gi")
    flask = pattern(r"hurls a flask of seething venom\.(?!.*(?:Miss|Immune))")
    infects = pattern(r"infects (?:the enemy|enemies) with (Frost Fever|Blood Plague|Virulent Plague)", "gi")
    evades = pattern(r"evades the attack — Miss!", "g")
    dispels = pattern(r"dispels \d+ [\w ]*effects?\.")
    shifts = pattern(r" shifts into (Bear|Cat|Moonkin|Tree) Form\.")
    empowers = pattern(r"Empowered by (?:Lava Surge|Flame Dance)!", "g")
    bleed = pattern(r"^Dragon Roar applies bleed on [A-Z][a-z]+(?: [A-Z][a-z]+)?(\(you\))?\.$")

    # "to cast ..." begins an effect, and the panel's names keep the ones that last.
    for name in re.findall(r'castOf\("([^"]+)"\)', reader):
        assert name in {ability["name"] for ability in ABILITIES.values()}, name
    assert ABILITIES["apocalypse"]["name"] == "Apocalypse" and '" to cast Apocalypse"' in reader
    for effect_id in ("iceblock", "cyclone", "wildfire_burn", "aspect_of_turtle", "divine_shield"):
        assert f'["{effects.EFFECT_TEMPLATES[effect_id]["name"]}", ' in reader, effect_id
    for source in re.findall(r'event\??\.source (?:!==|===) "(\w+)"', reader):
        assert source in ABILITIES or source in effects.EFFECT_TEMPLATES, source

    both = _duel("warrior", "mage", ("dragon_roar", PASS))
    for snapshot, you in zip(both, ("", "(you)")):
        assert " Physical damage" in _line(snapshot, " to cast Dragon Roar. ")[1]
        torn = bleed.search(_line(snapshot, "Dragon Roar applies")[1])
        assert torn and (torn[1] or "") == you, snapshot["log"]
    for snapshot in _duel("warrior", "mage", ("dragon_roar", "iceblock")):
        assert immune.search(_line(snapshot, " to cast Dragon Roar")[1]), snapshot["log"]

    # Nobody sees the marks around a legendary weapon's name. The cues don't count them, so the page drops them first.
    marks = pattern(r"\[\[(?:fx:\w+|\/fx)\]\]", "g")
    for name, _ in SOCKETS.ITEM_FX_MARKUP:
        weapon, = [item_id for item_id, item in SOCKETS.ITEMS.items() if item["name"] == name]
        for snapshot in _duel("warrior", "mage", ("dragon_roar", PASS), weapon=weapon):
            index, line = _line(snapshot, " to cast Dragon Roar. ")
            assert "[[fx:" in line and "[[" not in marks.sub("", line), line
            cue, = [cue for cue in snapshot["log_resources"][index] if (cue.get("event") or {}).get("kind") == "damage"]
            assert marks.sub("", line)[:cue["end"]].endswith(" Physical damage"), (line, cue)
            assert len(marks.sub("", line[:snapshot["log_damage"][index][0][1]])) < cue["end"], (line, cue)

    # The smoke is for a champion that the flask reached, not for one whose pet alone was hit.
    for snapshot in _duel("rogue", "hunter", ("venom_flask", PASS)):
        assert flask.search(_line(snapshot, " to cast Venom Flask")[1]), snapshot["log"]
        index, _ = _line(snapshot, " from Venom Flask")
        assert snapshot["log_resources"][index][0]["event"]["source"] == "venom_flask"
    for snapshot in _duel("rogue", "hunter", (PASS, "call_saber"), ("venom_flask", "disengage")):
        line = _line(snapshot, " to cast Venom Flask")[1]
        assert "seething venom" in line and not flask.search(line), line

    for ability, name in (("howling_blast", "Frost Fever"), ("blood_boil", "Blood Plague")):
        for snapshot in _duel("death_knight", "mage", (ability, PASS)):
            found = infects.search(_line(snapshot, f" to cast {ABILITIES[ability]['name']}")[1])
            assert found and found[1] == name, snapshot["log"]

    # A blow glances off the shell of Aspect of the Turtle, and one that reaches everybody thuds on it.
    for snapshot in _duel("hunter", "warrior", ("turtle", "overpower")):
        assert "Aspect of the Turtle" in _names(snapshot) and evades.search(_line(snapshot, " to cast Overpower")[1]), snapshot["log"]
    for snapshot in _duel("hunter", "warrior", ("turtle", "cleave")):
        index, line = _line(snapshot, " to cast Cleave")
        assert not evades.search(line) and any((cue.get("event") or {}).get("kind") == "damage" for cue in snapshot["log_resources"][index]), line

    # Divine Shield burns off what is on the Paladin, rings at each blow, and is what the panel then names.
    for snapshot in _duel("paladin", "warlock", (PASS, "corruption"), ("divine_shield", "drain_life")):
        assert dispels.search(_line(snapshot, " to cast Divine Shield")[1]), snapshot["log"]
        assert immune.search(_line(snapshot, " to cast Drain Life")[1]) and "Divine Shield" in _names(snapshot), snapshot["log"]

    # A Druid's change begins at the name of the form.
    for form in ("bear", "cat", "moonkin", "tree"):
        for snapshot in _duel("druid", "mage", (form, PASS)):
            name = ABILITIES[form]["name"]
            line = _line(snapshot, f" to cast {name}")[1]
            found = shifts.search(line)
            assert found and f"{found[1]} Form" == name, line

    # Pyroblast is thrown at its name and lands with its number. Without a hit on the champion it has no such cue.
    def ready(match, *names):
        for name in names:
            effects.apply_effect_by_id(_player_states(match)[0], name)

    def fire_cues(snapshot, ability):
        index, line = _line(snapshot, f" to cast {ABILITIES[ability]['name']}")
        return line, [cue for cue in snapshot["log_resources"][index]
                      if (cue.get("event") or {}).get("kind") == "damage" and cue["event"]["source"] == ability]

    for answer, hits in ((PASS, 1), ("divine_shield", 0)):
        for snapshot in _duel("mage", "paladin", ("pyroblast", answer), setup=lambda match: ready(match, "hot_streak")):
            line, cues = fire_cues(snapshot, "pyroblast")
            assert len(cues) == hits and all(cue["end"] > line.index("Pyroblast") for cue in cues), line

    # Lava Lash is as strong as the number of empowers that its line names.
    for names in ((), ("lava_surge",), ("flame_dance",), ("lava_surge", "flame_dance")):
        for snapshot in _duel("shaman", "mage", ("lava_lash", PASS), setup=lambda match: ready(match, *names)):
            line, cues = fire_cues(snapshot, "lava_lash")
            assert len(empowers.findall(line)) == len(names) and len(cues) == 1, line

    # The smoke of Stealth is for whoever is stealthed, a thief of Vanish too, from the word that hides them on.
    assert "if (stealthed) window.smokeVeil?.wear(" in reader
    for class_id, foe, name, turns in (
        ("rogue", "mage", "Vanish", [("vanish", PASS)]),
        ("druid", "mage", "Prowl", [("cat", PASS), ("prowl", PASS)]),
        ("death_knight", "rogue", "Vanish", [("dark_simulacrum", "vanish"), ("dark_simulacrum", PASS)]),
    ):
        for snapshot, side in zip(_duel(class_id, foe, *turns), ("you", "enemy")):
            assert snapshot[f"{side}_stealthed"], snapshot
            index, _ = _line(snapshot, f" to cast {name}")
            assert any(cue["side"] == side and cue["stealthed"] for cue in snapshot["log_status"][index]), snapshot["log_status"]

    # Mindgames turns a hit into healing and a heal into damage. Each cue sits after the words that begin it.
    for snapshot in _duel("priest", "paladin", ("mindgames", "crusader_strike")):
        index, line = _line(snapshot, "Mindgames flips ")
        cue, = [cue for cue in snapshot["log_resources"][index] if (cue.get("event") or {}).get("source") == "mindgames"]
        assert any(end < cue["end"] for _, end, *_ in snapshot["log_damage"][index]), line
    for snapshot in _duel("priest", "paladin", ("mindgames", "holy_light")):
        index, line = _line(snapshot, "Mindgames twists ")
        end = twist.search(line).end()
        assert any(cue["end"] > end and (cue.get("event") or {}).get("kind") == "damage" for cue in snapshot["log_resources"][index]), line

    # Every hit of Apocalypse has its own cue after the name, first the spell and then the diseases.
    turns = (("howling_blast", PASS), ("blood_boil", PASS), ("apocalypse", PASS))
    for snapshot in _duel("death_knight", "mage", *turns):
        index, line = _line(snapshot, " to cast Apocalypse")
        hits = [cue["event"]["source"] for cue in snapshot["log_resources"][index]
                if cue["end"] > line.index(" to cast Apocalypse") and (cue.get("event") or {}).get("kind") == "damage"]
        assert hits[0] == "apocalypse" and {"frost_fever", "blood_plague"} <= set(hits), (line, hits)
    return True


def scenario_class_effect_files_load_in_order() -> bool:
    """The canvas loads after the bars it draws on and before every effect that uses it."""
    static = path_discovery.duel_static_directory()
    html = _detect_duel_html_path().read_text(encoding="utf-8")
    loaded = re.findall(r"versioned_static\('js/(duel-[\w-]+\.js)'\)", html)
    start = loaded.index(FILES[0])
    assert loaded[start:start + len(FILES)] == FILES, loaded
    assert loaded.index("duel-bar-effects.js") < start and html.index(FILES[-1]) < html.index("function markClassEffects(")
    assert html.count("versioned_static('css/duel-special.css')") == 1 and (static / "css/duel-special.css").is_file()
    for name in FILES:
        source = (static / "js" / name).read_text(encoding="utf-8")
        assert "prefers-reduced-motion" not in source, f"{name} must always move"
        assert not re.search(r"\bsocket\s*\.|\.innerHTML\s*=|\bfetch\(", source), f"{name} may only draw"
    return True
