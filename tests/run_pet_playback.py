"""Run python tests/run_pet_playback.py and open the printed URL in a browser.

Real engine turns, seen from both seats. ?only=<test> runs one test of pet_playback.js, and ?part=1/3 every third turn of it.
"""
from itertools import count

from duel_template import write_page
from harness import SOCKETS, effects, make_match, resolver


PASS = "pass_turn"
rooms = count(1)


def duel(first, second, *turns, start=1, setup=None, items=(None, None), seed=123, natural=False, every=None):
    """Both seats' views, as pairs of the snapshot before each turn from `start` on and the one after it.

    Every hit lands and none is critical, unless `natural`. `setup` runs before turn `start` and `every` before each turn.
    """
    match = make_match(first, second, *items, seed=seed)
    match.room_id = f"pets {next(rooms)}"
    players = [match.state[sid] for sid in match.players]
    if not natural:
        for player in players:
            player.stats.update(acc=300, crit=0, eva=0)
            player.res.hp, player.res.hp_max = 400, 500
    seats = [[], []]
    for number, actions in enumerate(turns, 1):
        for player in players:
            if player.res.rage_max:
                player.res.rage = player.res.rage_max
            player.res.runic_power = player.res.runic_power_max
            player.cooldowns.clear()
        if number == start and setup:
            setup(*players)
        if every:
            every(*players)
        before = [SOCKETS.snapshot_for(match, sid) for sid in match.players]
        for sid, action in zip(match.players, actions):
            resolver.submit_action(match, sid, {"ability_id": action})
        assert resolver.resolve_turn(match), actions
        if number >= start:
            for seat, sid, old in zip(seats, match.players, before):
                seat.append([old, SOCKETS.snapshot_for(match, sid)])
    return seats


def both_ways(first, second, *turns, setup=None, every=None, items=(None, None), **options):
    """The same duel with the classes in either seat."""
    swap = lambda act: act and (lambda a, b: act(b, a))
    return [duel(first, second, *turns, setup=setup, every=every, items=items, **options),
            duel(second, first, *[turn[::-1] for turn in turns], setup=swap(setup), every=swap(every), items=items[::-1], **options)]


def second_pets(**values):
    """Set these fields on the pets of the second player."""
    def setup(_, owner):
        for pet in owner.pets.values():
            for name, value in values.items():
                setattr(pet, name, value)
    return setup


def boar_remembers(**values):
    return lambda _, hunter: hunter.hunter_pet_memory.update(barrens_boar=values)


def no_dodge(player, *_):
    effects.remove_stealth(player)


def link(totem_hp, shaman_hp, duration=None):
    def setup(shaman, _):
        shaman.res.hp, totem = shaman_hp, next(iter(shaman.pets.values()), None)
        if totem:
            totem.hp = totem_hp
            totem.duration = duration or totem.duration
    return setup


def link_owner_falls(shaman, _):
    shaman.res.hp = 1


def fixture():
    imps = [(PASS, "summon_imp")] * 3
    return {
        # The pet has to be there before the first hit on it, and take each hit at its own number.
        "Dragon Roar meets a new Boar": both_ways("warrior", "hunter", ("dragon_roar", "call_boar"), (PASS, PASS)),
        "Dragon Roar only hits the Boar": both_ways("warrior", "hunter", (PASS, "call_boar"), ("dragon_roar", "disengage"), start=2, natural=True),
        "an Imp comes and falls": both_ways("warrior", "warlock", ("dragon_roar", "summon_imp"), (PASS, "summon_imp")),
        "Dragon Roar over three Imps": both_ways("warrior", "warlock", *imps, ("dragon_roar", PASS), (PASS, PASS), start=4, setup=second_pets(hp=30, hp_max=30)),
        "one of three Imps falls": both_ways("warrior", "warlock", *imps, ("dragon_roar", PASS), (PASS, "summon_imp"), start=4, setup=lambda _, lock: (
            second_pets(hp=30, hp_max=30)(_, lock), setattr(lock.pets[sorted(lock.pets)[0]], "hp", 5))),
        "an area hit without a gain": both_ways("shaman", "warlock", *imps, ("chain_lightning", PASS), start=4),
        "Shadowmourne reaches the pets": both_ways("warrior", "warlock", *imps, (PASS, PASS), ("dragon_roar", PASS), start=5, items=({"weapon": "shadowmourne"}, None), setup=second_pets(hp=60, hp_max=60)),
        # Coming, going and turning into something else.
        "a recalled Boar guards": both_ways("mage", "hunter", ("fire_blast", "call_boar"), setup=boar_remembers(hp=24, rage=10), seed=5),
        "a Boar for a Frostsaber": both_ways("mage", "hunter", (PASS, "call_saber"), ("fireball", "call_boar"), (PASS, "call_saber"), start=2),
        "a Boar for a Serpent and back": both_ways("mage", "hunter", (PASS, "call_boar"), ("fireball", "call_serpent"), ("fireball", "call_boar"), start=2),
        "two pets come at once": both_ways("hunter", "warlock", ("call_saber", "summon_imp"), ("multi_shot", "summon_imp")),
        "a refreshed Shadowfiend": both_ways("warrior", "priest", (PASS, "shadowfiend"), ("dragon_roar", "shadowfiend"), start=2, setup=second_pets(hp=20)),
        "a Ghoul transforms": both_ways("warrior", "death_knight", (PASS, "raise_dead"), ("dragon_roar", "dark_transformation"), (PASS, PASS), (PASS, PASS), (PASS, PASS), start=2, setup=second_pets(hp=20)),
        "a Ghoul is sacrificed": both_ways("warlock", "death_knight", ("summon_imp", "raise_dead"), ("corruption", "sacrificial_pact"), start=2),
        "every kind of pet": both_ways("warlock", "priest", ("summon_imp", "shadowfiend")) + both_ways("death_knight", "shaman", ("raise_dead", "spirit_link_totem"), ("summon_gargoyle", "capacitor_totem")),
        "a Gargoyle comes": both_ways("paladin", "death_knight", ("divine_storm", "summon_gargoyle"), (PASS, PASS)),
        "a Capacitor Totem goes off": both_ways("hunter", "shaman", ("call_saber", "capacitor_totem"), (PASS, PASS), (PASS, PASS), start=2),
        "a Mana Tide Totem": both_ways("warrior", "shaman", ("dragon_roar", "mana_tide_totem"), (PASS, PASS)),
        # Who takes the hit, and what a second one meets.
        "a Boar takes the hit": both_ways("mage", "hunter", (PASS, "call_boar"), ("fireball", PASS), ("arcane_barrage", PASS), start=2, setup=second_pets(rage=20), seed=3),
        "a Boar falls on guard": both_ways("mage", "hunter", (PASS, "call_boar"), ("arcane_barrage", PASS), start=2, setup=second_pets(rage=20, hp=4), seed=3),
        "Storm Bolt stops a call": both_ways("warrior", "hunter", ("storm_bolt", "call_boar")),
        "Storm Bolt meets a guard": both_ways("warrior", "hunter", (PASS, "call_boar"), ("storm_bolt", "call_saber"), start=2, setup=second_pets(rage=20), seed=3),
        # Healing, resources, status and damage over time.
        "Kill Command heals": both_ways("warrior", "hunter", (PASS, "call_boar"), ("dragon_roar", "kill_command"), start=2, setup=second_pets(hp=20)),
        "Kill Command at full health": both_ways("warrior", "hunter", (PASS, "call_boar"), (PASS, "kill_command"), start=2),
        "Mindgames turns Kill Command": both_ways("priest", "hunter", (PASS, "call_boar"), ("mindgames", "kill_command"), ("mindgames", "kill_command"), start=2),
        "a Serpent heals both": both_ways("warrior", "hunter", (PASS, "call_serpent"), (PASS, PASS), ("dragon_roar", PASS), start=2, setup=second_pets(hp=5, mp=40), seed=3),
        "a Frostsaber bites": both_ways("mage", "hunter", (PASS, "call_saber"), (PASS, PASS), start=2, seed=3),
        "Venom Flask over Imps": both_ways("rogue", "warlock", *imps, ("venom_flask", PASS), (PASS, PASS), start=4, setup=lambda rogue, lock: (no_dodge(rogue), second_pets(hp=9, hp_max=9)(rogue, lock))),
        "diseases on a Boar": both_ways("death_knight", "hunter", (PASS, "call_boar"), ("howling_blast", PASS), ("blood_boil", PASS), ("apocalypse", PASS), start=2, setup=second_pets(rage=20)),
        "Psychic Scream reaches the pets": both_ways("priest", "warlock", *imps, ("psychic_scream", PASS), (PASS, PASS), start=4),
        "Mindgames heals a Shadowfiend": both_ways("priest", "hunter", ("shadowfiend", PASS), ("mindgames", "multi_shot"), start=2, setup=lambda priest, _: second_pets(hp=9)(_, priest)),
        "only the quiet end of a turn": both_ways("warrior", "hunter", (PASS, "call_saber"), (PASS, "disengage"), start=2, setup=second_pets(energy=1)),
        # Spirit Link: one exchange for both bars.
        "the totem gives": both_ways("shaman", "warrior", ("spirit_link_totem", PASS), (PASS, "dragon_roar"), start=2, setup=link(90, 60)),
        "the totem takes": both_ways("shaman", "warrior", ("spirit_link_totem", PASS), (PASS, "dragon_roar"), start=2, setup=link(30, 200)),
        "the totem comes, is hit and links": both_ways("shaman", "warrior", ("spirit_link_totem", "dragon_roar"), setup=link(100, 60)),
        "the totem links and goes": both_ways("shaman", "warrior", ("spirit_link_totem", PASS), (PASS, "dragon_roar"), (PASS, PASS), start=2, setup=link(90, 60, 1)),
        "nothing to share": both_ways("shaman", "warrior", ("spirit_link_totem", PASS), (PASS, PASS), start=2, setup=link(80, 80)),
        "a Cyclone keeps the totem apart": both_ways("shaman", "druid", ("spirit_link_totem", "moonkin"), (PASS, "cyclone"), start=2, setup=link(90, 60)),
        "the owner of the totem falls": both_ways("shaman", "warrior", ("spirit_link_totem", PASS), (PASS, "dragon_roar"), start=2, setup=link_owner_falls),
    }


if __name__ == "__main__":
    print(write_page(fixture(), "page_clock.js", "pet_playback.js"))
