"""HP bar effects: what a cue says about a hit or a heal, and the page's table of effects."""
from __future__ import annotations

import re
from contextlib import contextmanager
from unittest.mock import patch

import path_discovery
from harness import (
    CLASSES,
    SOCKETS,
    _detect_duel_html_path,
    effects,
    make_match,
    resolver,
    submit_turn,
)
from games.duel.content.abilities import ABILITIES
from games.duel.content.items import ITEMS
from games.duel.engine.combat_log import participant_ref
from games.duel.engine.damage_types import SUBSCHOOL_RESISTANCE_STAT_BY_SUBSCHOOL


def _changes(match, player):
    """(text up to the reveal, HP, event) for each cue on one champion's bar, equal in both seats."""
    seats = []
    for viewer in match.players:
        snap = SOCKETS.snapshot_for(match, viewer)
        side = "you" if viewer == player.sid else "enemy"
        seats.append([
            (snap["log"][index][:cue["end"]], cue["res"]["hp"], cue.get("event"))
            for index, row in sorted(snap.get("log_resources", {}).items())
            for cue in row if cue["side"] == side
        ])
        assert all(sid not in str(event) for _, _, event in seats[-1] for sid in match.players)
    first, second = ([(hp, event) for _, hp, event in seat] for seat in seats)
    assert first == second, "The two seats must see the same events"
    return seats[0]


def _events(match, player):
    return [event for _, _, event in _changes(match, player) if event]


@contextmanager
def _heal_crits(*rolls):
    """Decide each heal's own crit roll in order."""
    pending = list(rolls)

    def roll(_healer, amount, _source, _rng):
        critical = pending.pop(0)
        return int(amount * 1.5) if critical else amount, critical

    with patch.object(resolver, "roll_critical_heal", roll):
        yield
    assert not pending, "not every heal was rolled"


def _pairs(source: str, name: str) -> dict[str, list[str]]:
    """Read one `key: ["normal", "critical"]` block of the page's table."""
    block, = re.findall(rf"^ +(?:const )?{name}(?: =|:) \{{\n(.*?)^ +\}}", source, flags=re.M | re.S)
    return {key: re.findall(r'"(\w+)"', effect) for key, effect in re.findall(r"^\s*(\w+): (\[.*?\])", block, flags=re.M)}


def scenario_bar_effects_cover_every_class_and_school() -> bool:
    """A new class or school needs a normal and a critical effect before it can ship."""
    static = path_discovery.duel_static_directory() / "js"
    html = _detect_duel_html_path().read_text(encoding="utf-8")
    table = (static / "duel-bar-effects.js").read_text(encoding="utf-8")
    normal_and_critical, special = table.split("const special = {")
    damage, healing = (_pairs(normal_and_critical, name) for name in ("damage", "healing"))

    assert set(damage) == {"physical", *SUBSCHOOL_RESISTANCE_STAT_BY_SUBSCHOOL}, sorted(damage)
    assert set(healing) == {*CLASSES, "item"}, sorted(healing)
    for key, pair in {**damage, **healing}.items():
        assert len(pair) == 2 and pair[0] != pair[1], f"{key} needs a normal and a critical effect, has {pair}"

    sources = {**_pairs(special, "damage"), **_pairs(special, "healing")}
    assert sources and set(sources) <= {*ABILITIES, *effects.EFFECT_TEMPLATES, *ITEMS}, sorted(sources)
    resource = re.findall(r'(\w+): "(\w+)"', re.search(r"const resource = \{(.*?)\}", table)[1])
    assert [key for key, _ in resource] == ["spend", "gain"]

    # Every name leads to a drawing, no drawing is left over, and the page loads them in order.
    files = re.findall(r"versioned_static\('js/(duel-bar-[\w-]+\.js)'\)", html)
    assert files[0] == "duel-bar-fx.js" and files[-1] == "duel-bar-effects.js" and len(files) == len(set(files))
    assert set(files) == {path.name for path in static.glob("duel-bar-*.js")}
    assert html.index(files[-1]) < html.index("function renderRes("), "The table must load before the page's script"
    drawn = [name for file in files for name in
             re.findall(r'^ +add\("(\w+)", \{', (static / file).read_text(encoding="utf-8"), flags=re.M)]
    named = {effect for pair in (*damage.values(), *healing.values(), *sources.values()) for effect in pair}
    assert len(drawn) == len(set(drawn)) and set(drawn) == named | {effect for _, effect in resource}

    # Every heal says when it needs the space of a shield, with time for one smooth glide.
    heals = {effect for pair in (*healing.values(), *_pairs(special, "healing").values()) for effect in pair}
    for file in ("duel-bar-fx-heals.js", "duel-bar-fx-crit-heals.js"):
        for block in re.split(r"^ +add\(", (static / file).read_text(encoding="utf-8"), flags=re.M)[1:]:
            name = re.match(r'"(\w+)"', block)[1]
            start, end = map(float, re.search(r"^ +room: \[(-?[\d.]+), ([\d.]+)\],$", block, flags=re.M).groups())
            seconds = float(re.search(r"^ +secs: ([\d.]+),$", block, flags=re.M)[1])
            assert 0.3 <= round(end - start, 3) <= end - min(start, 0) < seconds, f"{name} has room from {start} to {end}"
            heals.remove(name)
    assert not heals, sorted(heals)
    return True


def scenario_bar_looks_cover_every_resource() -> bool:
    """Health and every resource have one look each, and the page loads them after the effects' engine."""
    static = path_discovery.duel_static_directory()
    html = _detect_duel_html_path().read_text(encoding="utf-8")
    looks = (static / "js/duel-bar-looks.js").read_text(encoding="utf-8")
    kinds = re.findall(r"^    (\w+): \{$", looks[looks.index("const LOOKS = {"):looks.index("const KINDS")], flags=re.M)
    classes = {"mp": "mana", "rage": "rage", "energy": "energy", "runic_power": "runic"}
    resources = {data["resource_display"]["primary"]["id"] for data in CLASSES.values()}
    assert resources <= set(classes) and kinds == ["health", *classes.values()], kinds
    assert looks.count("vec3 contents(vec2 p, vec3 bed){") == len(kinds)
    assert html.index("js/duel-bar-fx.js") < html.index("js/duel-bar-looks.js") < html.index("function renderRes(")
    assert "css/duel-bar-looks.css" in html
    # The plain bars stay in the page for browsers that can't draw a look.
    assert all(f".bar-fill.{kind} {{" in html for kind in kinds)
    # The bars move on every device.
    assert "prefers-reduced-motion" not in looks
    # Labels take the color of the look from a variable that the plain page defines too.
    css = (static / "css/duel-bar-looks.css").read_text(encoding="utf-8")
    match = make_match("rogue", "warrior")
    snap = SOCKETS.snapshot_for(match, match.players[0])
    for side, kind in (("you", "energy"), ("enemy", "rage")):
        variable = re.fullmatch(r"var\((--[\w-]+)\)", snap[f"{side}_resource"]["color"])[1]
        assert f"{variable}: " in html and re.search(rf"look-{kind} \{{ {variable}: ", css), variable
    return True


def scenario_bar_events_describe_hits() -> bool:
    # Each hit of one cast carries its own crit. The shield takes all of the first.
    match = make_match("mage", "warrior")
    mage, warrior = (match.state[sid] for sid in match.players)
    effects.add_absorb(warrior, 12, source_name="Ice Barrier", effect_id="ice_barrier")
    rolls = iter((True, False, True))

    def modify(_actor, stat, value):
        return (100 if next(rolls) else 0) if stat == "crit" else value

    hp = warrior.res.hp
    with patch.object(resolver, "modify_stat", modify), patch.object(resolver, "hit_chance", lambda *_: 100):
        submit_turn(match, "arcane_barrage", "pass_turn")
    changes = _changes(match, warrior)
    plain = {"kind": "damage", "by": "arcane", "source": "arcane_barrage"}
    assert [event for *_, event in changes] == [None, plain, {**plain, "critical": True}]
    line = next(line for line in SOCKETS.snapshot_for(match, mage.sid)["log"] if "Arcane Barrage" in line)
    assert line.count("Critical hit!") == 2
    values = [value for _, value, _ in changes]
    assert values[0] == hp > values[1] > values[2] == warrior.res.hp

    # The killing blow is an event like any other. Nothing comes after it.
    match = make_match("warrior", "mage")
    mage = match.state[match.players[1]]
    mage.res.hp, match.state[match.players[0]].res.rage = 5, 50
    with patch.object(resolver, "hit_chance", lambda *_: 100):
        resolver.submit_action(match, match.players[0], {"ability_id": "execute"})
        resolver.submit_action(match, match.players[1], {"ability_id": "pass_turn"})
        assert resolver.resolve_turn(match)
    (_, value, event), = _changes(match, mage)
    assert match.phase == "ended" and value <= 0
    assert (event["kind"], event["by"], event["source"]) == ("damage", "physical", "execute")

    # A DoT tick hits with the school and the ID of its effect.
    match = make_match("warlock", "priest")
    priest = match.state[match.players[1]]
    effects.apply_effect_by_id(priest, "agony", overrides={"source_sid": match.players[0]})
    submit_turn(match, "pass_turn", "pass_turn")
    assert _events(match, priest) == [{"kind": "damage", "by": "shadow", "source": "agony"}]

    # HP paid as a cost is no hit.
    match = make_match("warlock", "warrior")
    warlock = match.state[match.players[0]]
    hp = warlock.res.hp
    submit_turn(match, "dark_pact", "pass_turn")
    assert warlock.res.hp < hp and len(_changes(match, warlock)) > 1 and not _events(match, warlock)
    return True


def scenario_bar_events_describe_heals() -> bool:
    # A normal and a critical heal in the same turn, beside the hit that lands with them.
    match = make_match("priest", "warrior")
    priest = match.state[match.players[0]]
    priest.res.hp = 40
    with _heal_crits(False, True, False), patch.object(resolver, "hit_chance", lambda *_: 100):
        submit_turn(match, "penance_self", "basic_attack")
    plain = {"kind": "healing", "by": "priest", "source": "penance_self"}
    *heals, hit = _events(match, priest)
    assert heals == [plain, {**plain, "critical": True}, plain]
    assert (hit["kind"], hit["by"]) == ("damage", "physical")

    # The class is the healer's. An item's heal says so instead.
    match = make_match("warlock", "warrior", {"weapon": "spirit_light_sword"})
    warlock = match.state[match.players[0]]
    warlock.res.hp = 40
    while not (healed := [event for event in _events(match, warlock) if event["kind"] == "healing"]):
        assert match.turn < 10
        submit_turn(match, "pass_turn", "pass_turn")
    assert healed == [{"kind": "healing", "by": "item", "source": "spirit_light_sword"}]

    # Mindgames turns a hit into the caster's heal, and a critical heal into a plain hit.
    match = make_match("priest", "mage")
    priest = match.state[match.players[0]]
    priest.res.hp = 60
    submit_turn(match, "mindgames", "fireball")
    assert _events(match, priest) == [{"kind": "healing", "by": "priest", "source": "mindgames"}]
    match = make_match("priest", "paladin")
    paladin = match.state[match.players[1]]
    paladin.res.hp = 60
    with _heal_crits(True):
        submit_turn(match, "mindgames", "holy_light")
    event = _events(match, paladin)[-1]
    assert (event["kind"], event["by"]) == ("damage", "shadow") and "critical" not in event

    # Any class can be given a critical heal. Only the heal's own flag matters.
    for class_id in CLASSES:
        match = make_match(class_id, "warrior")
        healer = match.state[match.players[0]]
        healer.res.hp = 40
        for critical in (True, False):
            with effects.status_playback(match):
                healed = resolver.resolve_player_produced_healing(
                    healer, healer, 12, source_name="Empowerment", source_id="empowerment",
                    apply_damage=None, critical=critical,
                )
                match.log.append(f"{participant_ref(healer.sid)} heals 12 HP{healed['resource_cue']}.")
            assert _events(match, healer)[-1] == {
                "kind": "healing", "by": class_id, "source": "empowerment", **({"critical": True} if critical else {}),
            }
    return True
