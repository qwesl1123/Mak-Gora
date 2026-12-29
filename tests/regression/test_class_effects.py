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
    "fx-stage", "mindgames", "apocalypse", "plagues", "ice-block", "cyclone", "wildfire", "poison", "stealth", "dragon-roar")]


def _duel(first: str, second: str, *turns, weapon: str | None = None):
    """Play the turns and return both seats' snapshots, the first player's first."""
    match = make_match(first, second, {"weapon": weapon} if weapon else None)
    for player in _player_states(match):
        player.stats.update(acc=100, crit=0, eva=0, magic_resist=0, physical_reduction=0, **{"def": 0})
        player.res.hp, player.res.hp_max = 400, 500
        player.res.rage = player.res.runic_power = 100
        effects.remove_stealth(player)
    for actions in turns:
        submit_turn(match, *actions)
    return [SOCKETS.snapshot_for(match, viewer) for viewer in match.players]


def _line(snapshot, text: str) -> tuple[int, str]:
    found = [(index, line) for index, line in enumerate(snapshot["log"]) if text in line]
    assert found, (text, snapshot["log"])
    return found[-1]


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
    bleed = pattern(r"^Dragon Roar applies bleed on [A-Z][a-z]+(?: [A-Z][a-z]+)?(\(you\))?\.$")

    # "to cast ..." begins an effect, and the panel's names keep the ones that last.
    for name in re.findall(r'castOf\("([^"]+)"\)', reader):
        assert name in {ability["name"] for ability in ABILITIES.values()}, name
    assert ABILITIES["apocalypse"]["name"] == "Apocalypse" and '" to cast Apocalypse"' in reader
    for effect_id in ("iceblock", "cyclone", "wildfire_burn"):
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
