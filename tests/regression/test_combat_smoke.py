"""One short, reproducible duel per unordered pair, including mirrors."""
import json
import random
import traceback
from itertools import combinations_with_replacement

from harness import (
    ABILITIES, CLASSES, EFFECT_TEMPLATES, PETS, SOCKETS, BoundedCombatLog, _DEF_PASS,
    _assert_invariants, effects, make_match, resolver,
)
from games.duel.engine.models import COMBAT_TOTAL_KEYS
from .test_atomic_turn_state import _call_action, _registered_action_handlers
from .test_lifecycle_expiration import FakeSocketIO, _isolated_state, _register_match


_TURN_LIMIT = 50
_BUILDS = (
    {},
    {"weapon": "twin_blades_azzinoth", "armor": "challengers_chestplate", "trinket": "rage_crystal"},
    {"weapon": "dragonwrath", "armor": "cloth_armor", "trinket": "vial_of_shadows"},
    {"weapon": "thunderfury", "armor": "scourgelord_chestplate", "trinket": "focus_charm"},
    {"weapon": "staff_of_immortality", "armor": "leather_armor"},
)


def _submit_random_action(match, sid, choices, rng):
    # Try a random permutation through real admission. Pet commands and AoE
    # resolve their own recipients. No client-supplied target is legal.
    rng.shuffle(choices)
    for ability_id in [*choices, _DEF_PASS]:
        try:
            accepted = resolver.submit_action(match, sid, {"ability_id": ability_id})
        except resolver.IneligibleAction:
            if ability_id == _DEF_PASS:
                raise
            continue
        assert accepted, f"duplicate submission for {sid}"
        return


def _check_entity(entity, label):
    resources = getattr(entity, "res", entity)
    keys = ("mp", "energy", "rage") if resources is entity else ("mp", "energy", "rage", "runic_power")
    for key in keys:
        value = getattr(resources, key)
        cap = getattr(resources, key + "_max")
        assert 0 <= value <= cap, f"{label}.{key} out of bounds: {value}/{cap}"
    for fx in entity.effects:
        effect_id = fx.get("id")
        assert effect_id in EFFECT_TEMPLATES, f"{label} unknown effect {effect_id!r}"
        duration = fx.get("duration")
        if duration is not None or not effects.is_permanent(fx):
            assert type(duration) is int and duration > 0, f"{label}.{effect_id} duration {duration!r}"
        stacks = fx.get("stacks", 1)
        assert type(stacks) is int and 1 <= stacks <= effects.effect_max_stacks(effect_id), (
            f"{label}.{effect_id} stacks {stacks!r}"
        )


def _check_turn(match, prior_turn, prior_sequence):
    _assert_invariants(match, prior_turn, prior_sequence, allow_overkill=True)
    assert match.log.sequence > prior_sequence, "log sequence failed to advance"
    assert len(match.log) == min(match.log.sequence, match.max_retained_log_entries), "log retention"
    alive = [sid for sid in match.players if match.state[sid].res.hp > 0]
    assert match.phase == ("combat" if len(alive) == 2 else "ended"), f"phase vs survivors {alive}"
    assert match.winner == (alive[0] if len(alive) == 1 else None), f"winner vs survivors {alive}"
    for sid in match.players:
        player = match.state[sid]
        _check_entity(player, sid)
        assert player.res.hp <= player.res.hp_max, f"{sid} HP exceeds maximum"
        for ability_id, slots in player.cooldowns.items():
            ability = ABILITIES[ability_id]
            assert 0 < len(slots) <= resolver.ability_charges(ability), f"{sid}.{ability_id} charges {slots}"
            assert all(type(n) is int and 0 < n <= ability["cooldown"] for n in slots), (
                f"{sid}.{ability_id} cooldown {slots}"
            )
        active = player.active_pet_id
        assert active is None or active in player.pets, f"{sid} stale active pet {active}"
        for pet_id, pet in player.pets.items():
            assert pet.id == pet_id and pet.owner_sid == sid, f"{sid} inconsistent pet {pet_id}"
            assert pet.template_id in PETS, f"{pet_id} unknown template {pet.template_id}"
            if PETS[pet.template_id].get("summon_group"):
                assert active == pet_id, f"{sid} missing active companion {pet_id}"
            assert pet.duration is None or pet.duration > 0, f"expired pet {pet_id}"
            _check_entity(pet, pet_id)
        for key in COMBAT_TOTAL_KEYS:
            assert match.combat_totals[sid][key] >= 0, f"{sid} negative total {key}"


def _check_views(match, after):
    log = match.log
    for sid, enemy in (match.players, match.players[::-1]):
        view = SOCKETS.snapshot_for(match, sid)
        json.dumps(view, allow_nan=False)
        assert (view["turn"], view["phase"], view["winner"]) == (match.turn, match.phase, match.winner), (
            f"{sid} snapshot match state"
        )
        for side, player_id in (("you", sid), ("enemy", enemy)):
            player = match.state[player_id]
            assert view[side]["hp"] == player.res.hp, f"{sid} snapshot {side} HP"
            assert view[f"{side}_resource"]["id"] == effects.active_resource_id(player), (
                f"{sid} snapshot {side} primary resource"
            )
        assert view["log_length"] == log.sequence, f"{sid} snapshot sequence"
        assert view["log_retained_start"] == log.sequence - len(log) + 1, f"{sid} retained range"
        assert len(view["log"]) == min(len(log), SOCKETS.SNAPSHOT_LOG_ENTRY_LIMIT), f"{sid} snapshot size"
        assert view["log_start"] == log.sequence - len(view["log"]) + 1, f"{sid} snapshot range"
        lines = view["log"]
        if view["log_start"] > after + 1:
            recovered = SOCKETS._combat_log_payload(match, sid, after=after)["log"]
            assert recovered[-len(lines):] == lines, f"{sid} snapshot/recovery mismatch"
            lines = recovered
        for line in lines:
            assert not any(token in line for token in ("\ue000", "\ue001", "Unknown", "{actor}", "{target}", *match.players)), (
                f"{sid} unresolved participant in {line!r}"
            )


def _check_ended(match):
    # The socket boundary owns the phase gate. Try both players at the
    # current turn so stale-turn or missing-opponent checks cannot mask it.
    socketio = FakeSocketIO()
    turn, sequence = match.turn, match.log.sequence
    with _isolated_state(), _registered_action_handlers(socketio):
        _register_match(match, 0)
        for sid in match.players:
            _call_action(socketio, sid, _DEF_PASS, turn)
            assert not match.submitted, f"ended match accepted {sid}"
        assert (match.phase, match.turn, match.log.sequence) == ("ended", turn, sequence), "ended match advanced"


def _simulate(pair, builds, seed):
    match = None
    actions = {}
    turn = 0
    try:
        match = make_match(*pair, *builds, seed=seed)
        # Exercise eviction without making duels longer.
        match.max_retained_log_entries = 2 * SOCKETS.SNAPSHOT_LOG_ENTRY_LIMIT
        match.log = BoundedCombatLog(match.log, capacity=match.max_retained_log_entries)
        rng = random.Random(seed)
        choices = {
            sid: sorted(key for key, ability in ABILITIES.items()
                        if key != _DEF_PASS and "passive" not in ability.get("tags", ())
                        and (not ability.get("classes") or cls in ability["classes"]))
            for sid, cls in zip(match.players, pair)
        }
        after = 0
        for turn in range(1, _TURN_LIMIT + 1):
            with match.turn_lock:
                prior_sequence = match.log.sequence
                actions = {}
                for sid in match.players:
                    _submit_random_action(match, sid, choices[sid], rng)
                    actions[sid] = match.submitted[sid].copy()
                key = resolver.resolution_key(match)
                assert resolver.resolve_turn(match), "ready turn rejected"
                assert match.last_resolved_key == key, "wrong committed turn"
                _check_turn(match, turn - 1, prior_sequence)
                if turn % 5 == 0 or turn == _TURN_LIMIT or match.phase == "ended":
                    _check_views(match, after)
                    after = match.log.sequence
            if match.phase == "ended":
                _check_ended(match)
                break
    except Exception as exc:
        recent = match.log[-10:] if match else []
        raise AssertionError(
            f"{pair[0]} vs {pair[1]} equipment={builds} seed={seed} turn={turn} "
            f"submitted={actions} recent={recent!r}\n{traceback.format_exc()}"
        ) from exc


def scenario_all_playable_matchups_smoke():
    for index, pair in enumerate(combinations_with_replacement(sorted(CLASSES), 2)):
        builds = tuple(_BUILDS[(index + side) % len(_BUILDS)] for side in (0, 1))
        _simulate(pair, builds, seed=31000 + index)
    return True
