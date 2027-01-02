"""Run python tests/run_class_effects.py and open the printed URL in a browser."""
from duel_template import write_page
from harness import SOCKETS, effects, make_match, submit_turn


PASS = "pass_turn"


def play(room, first, second, *turns, start=1, setup=None, seed=123, items=(None, None), natural=False):
    """Both seats' snapshots, from the one before turn `start` on. Every hit lands and none is critical, unless `natural`."""
    match = make_match(first, second, *items, seed=seed)
    match.room_id = room
    players = [match.state[sid] for sid in match.players]
    for player in () if natural else players:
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


def pets_of_first(first, _):
    for pet in first.pets.values():
        pet.hp = 9


def two_are_weak(_, second):
    for pet, hp in zip(second.pets.values(), (1, 1, 60)):
        pet.hp, pet.hp_max = hp, 60


if __name__ == "__main__":
    diseases = ("howling_blast", PASS), ("blood_boil", PASS)
    apocalypse = ("apocalypse", "fireball"), ("runic_strike", "fireball")
    curse = ("basic_attack", "basic_attack"), (PASS, PASS), (PASS, PASS), (PASS, PASS), ("mindgames", PASS)
    # Each entry has the first and the second player's view.
    data = {
        "apocalypse": {
            "two diseases": play("two", "death_knight", "mage", *diseases, *apocalypse, start=3, setup=wounded(12)),
            # Nobody is changed here. The Fireball leaves the Death Knight at 105 of 110 HP, and there it has to stay.
            "an ordinary duel": play("plain", "death_knight", "mage", *diseases, *apocalypse, start=3, natural=True),
            "three diseases": play("three", "death_knight", "mage", ("raise_dead", PASS), ("empower_rune_weapon", PASS),
                                   *diseases, *apocalypse, start=5, setup=wounded(2), seed=4),
        },
        "mindgames": {
            "a hit": play("hit", "priest", "paladin", ("mindgames", "crusader_strike"), (PASS, PASS)),
            "a heal": play("heal", "priest", "paladin", ("mindgames", "holy_light"), (PASS, PASS)),
        },
        # Mindgames on a Warrior whose item hits the Priest alone, or the Warrior as well. Then on damage that reaches a pet too.
        "origin": {
            "Shadowmourne": play("axe", "priest", "warrior", *curse, start=5, items=(None, {"weapon": "shadowmourne"})),
            "Vial of Shadows": play("vial", "priest", "warrior", *curse, start=5, items=(None, {"trinket": "vial_of_shadows"})),
            "a hit": play("one", "priest", "paladin", ("mindgames", "crusader_strike")),
            "a hit on a pet too": play("both", "priest", "hunter", ("shadowfiend", PASS), ("mindgames", "multi_shot"), start=2, setup=pets_of_first),
            "a healed pet": play("command", "priest", "hunter", (PASS, "call_boar"), ("mindgames", "kill_command"), start=2, seed=5),
        },
        "roar": {
            "a new pet": play("new", "warrior", "hunter", ("dragon_roar", "call_boar")),
            "an old pet": play("old", "warrior", "hunter", (PASS, "call_boar"), ("dragon_roar", PASS), start=2),
            "a third Imp": play("imps", "warrior", "warlock", (PASS, "summon_imp"), (PASS, "summon_imp"),
                                ("dragon_roar", "summon_imp"), start=3, setup=pets_have(60)),
            "a dying pet": play("dying", "warrior", "hunter", (PASS, "call_boar"), ("dragon_roar", PASS), start=2, setup=pets_have(1)),
            "no pet": play("none", "warrior", "mage", ("dragon_roar", PASS)),
            "only a pet": play("only", "warrior", "hunter", (PASS, "call_boar"), ("dragon_roar", "disengage"), (PASS, PASS), start=2),
            "nobody": play("nobody", "warrior", "hunter", ("dragon_roar", "disengage")),
            "a pet for another": play("swap", "warrior", "hunter", (PASS, "call_boar"), ("dragon_roar", "call_saber"), start=2),
            "a dismissed pet": play("gone", "warrior", "hunter", (PASS, "call_boar"), (PASS, "call_saber"), start=2),
            "two dying pets and a third": play("few", "warrior", "warlock", *[(PASS, "summon_imp")] * 3, ("dragon_roar", PASS), start=4, setup=two_are_weak),
            "twice": play("twice", "warrior", "hunter", (PASS, "call_boar"), ("dragon_roar", PASS), ("dragon_roar", PASS), start=2, setup=pets_have(90)),
        },
        "lasting": {
            "Stealth": play("stealth", "rogue", "hunter", (PASS, "call_boar"), (PASS, "call_saber")),
            "Prowl": play("prowl", "druid", "hunter", ("cat", PASS), ("prowl", "call_boar"), (PASS, "call_saber"), start=3),
            "a stolen Prowl": play("stolen", "death_knight", "druid", ("empower_rune_weapon", "cat"), ("dark_simulacrum", "prowl"), ("dark_simulacrum", PASS), (PASS, PASS), start=4),
            "Ice Block": play("ice", "mage", "hunter", ("iceblock", PASS), (PASS, "call_boar"), start=2),
            "Wildfire Burn": play("fire", "mage", "hunter", (PASS, "wildfire_bomb"), (PASS, "call_boar"), start=2),
            "Aspect of the Turtle": play("turtle", "hunter", "mage", ("turtle", PASS), (PASS, PASS), start=2),
            "Divine Shield": play("bubble", "paladin", "hunter", ("divine_shield", PASS), (PASS, "call_boar"), start=2),
            "Cyclone": play("cyclone", "hunter", "druid", (PASS, "moonkin"), (PASS, "cyclone"), (PASS, PASS), start=3),
        },
    }
    print(write_page(data, "page_clock.js", "class_effects.js"))
