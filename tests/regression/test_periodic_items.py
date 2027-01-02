"""Regression scenarios for the global periodic equipped-item stage."""
from __future__ import annotations

import copy
import itertools
import random
import re

from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any, Callable, Iterator

from harness import (
    CLASSES,
    SOCKETS,
    PetState,
    _detect_duel_html_path,
    _turn_lines,
    effects,
    make_match,
    resolver,
    submit_turn,
)
from games.duel.engine.combat_log import damage_text, participant_ref

from games.duel.content.items import ITEMS
from games.duel.engine import damage_types, periodic_items

from .helpers import _DEF_PASS


_MISSING = object()


def _periodic_passive(
    passive_type: str,
    *,
    interval: int = 1,
    first_trigger_turn: int = 1,
) -> dict[str, Any]:
    return {
        "type": passive_type,
        "trigger": periodic_items.PERIODIC_ITEM_TRIGGER,
        "interval": interval,
        "first_trigger_turn": first_trigger_turn,
    }


def _synthetic_item(
    name: str,
    slot: str,
    passive: dict[str, Any] | list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "name": name,
        "slot": slot,
        "passive": passive,
    }


@contextmanager
def _temporary_periodic_content(
    item_definitions: dict[str, dict[str, Any]],
    handlers: dict[str, Callable[..., None]],
) -> Iterator[None]:
    original_items = {
        item_id: ITEMS.get(item_id, _MISSING)
        for item_id in item_definitions
    }
    original_handlers = {
        handler_type: periodic_items.PERIODIC_ITEM_HANDLERS.get(
            handler_type,
            _MISSING,
        )
        for handler_type in handlers
    }
    ITEMS.update(item_definitions)
    periodic_items.PERIODIC_ITEM_HANDLERS.update(handlers)
    try:
        yield
    finally:
        for item_id, original in original_items.items():
            if original is _MISSING:
                ITEMS.pop(item_id, None)
            else:
                ITEMS[item_id] = original
        for handler_type, original in original_handlers.items():
            if original is _MISSING:
                periodic_items.PERIODIC_ITEM_HANDLERS.pop(handler_type, None)
            else:
                periodic_items.PERIODIC_ITEM_HANDLERS[handler_type] = original


def _unused_apply_damage(*args: Any, **kwargs: Any) -> dict[str, Any]:
    raise AssertionError("The synthetic stage test did not expect damage application")


def _resolve_test_player_healing(
    producer: Any,
    recipient: Any,
    requested_amount: int,
    *,
    source_name: str,
    recipient_label: str | None = None,
    source_kind: str | None = None,
    **event_data: Any,
) -> dict[str, Any]:
    return resolver.resolve_player_produced_healing(
        producer,
        recipient,
        requested_amount,
        source_name=source_name,
        recipient_label=recipient_label,
        source_kind=source_kind,
        apply_damage=_unused_apply_damage,
        **event_data,
    )


@contextmanager
def _fixed_vial_roll(value: int, calls: list[str]) -> Iterator[None]:
    original_roll = periodic_items.roll

    def fixed_roll(dice: str, rng: Any) -> int:
        calls.append(dice)
        assert dice == "d6", "Vial of Shadows must roll exactly a d6"
        return value

    periodic_items.roll = fixed_roll
    try:
        yield
    finally:
        periodic_items.roll = original_roll


def _add_periodic_test_entity(
    owner: Any,
    entity_id: str,
    *,
    name: str = "Imp",
    hp: int = 50,
    entity_type: str = "pet",
    stats: dict[str, int] | None = None,
) -> PetState:
    entity = PetState(
        id=entity_id,
        template_id="test_periodic_entity",
        name=name,
        owner_sid=owner.sid,
        hp=hp,
        hp_max=max(1, hp),
        stats=dict(stats or {}),
        entity_type=entity_type,
    )
    owner.pets[entity_id] = entity
    return entity


def _capture_damage_calls(
    captured: list[dict[str, Any]],
) -> Callable[..., dict[str, Any]]:
    def capture(
        source: Any,
        target: Any,
        incoming: int,
        target_sid: str,
        source_name: str,
        **kwargs: Any,
    ) -> dict[str, Any]:
        captured.append(
            {
                "source": source,
                "target": target,
                "incoming": incoming,
                "target_sid": target_sid,
                "source_name": source_name,
                "kwargs": dict(kwargs),
            }
        )
        return {
            "hp_damage": incoming,
            "absorbed": 0,
            "absorbed_breakdown": [],
            "instances": [
                {
                    "hp_damage": incoming,
                    "absorbed": 0,
                    "absorbed_breakdown": [],
                }
            ],
            "mindgames_healing": 0,
            "mindgames_healing_gained": 0,
            "school": kwargs["school"],
            "subschool": kwargs["subschool"],
            "source_kind": kwargs.get("source_kind"),
        }

    return capture


def _scourgelord_activation(
    match: Any,
    *,
    owner_index: int = 0,
    passive: dict[str, Any] | None = None,
) -> periodic_items.PeriodicItemActivation:
    owner_sid = match.players[owner_index]
    return periodic_items.PeriodicItemActivation(
        owner_sid=owner_sid,
        item_slot="armor",
        item_id="scourgelord_chestplate",
        passive_type=periodic_items.PERIODIC_SELF_SACRIFICE_EMPOWER_HANDLER,
        passive_metadata=dict(
            passive or ITEMS["scourgelord_chestplate"]["passive"]
        ),
        passive_index=0,
    )


def _scourgelord_context(
    match: Any,
) -> periodic_items.PeriodicItemHandlerContext:
    return periodic_items.PeriodicItemHandlerContext(
        match=match,
        global_turn=5,
        rng=random.Random(0),
        player_sids=tuple(match.players),
        turn_context=SimpleNamespace(challenger_mode_by_sid={}),
        apply_damage=_unused_apply_damage,
    )


def scenario_periodic_item_empty_stage_is_true_noop() -> bool:
    match = make_match("warrior", "mage", seed=9401)
    state_before = copy.deepcopy(match.state)
    totals_before = copy.deepcopy(match.combat_totals)
    log_before = list(match.log)
    phase_before = match.phase
    winner_before = match.winner
    turn_before = match.turn
    submitted_before = copy.deepcopy(match.submitted)

    stage_rng = random.Random(9401)
    control_rng = random.Random(9401)
    activations = periodic_items.resolve_periodic_item_stage(
        match=match,
        rng=stage_rng,
        turn_context=None,
        apply_damage=_unused_apply_damage,
    )

    assert activations == (), "An empty periodic-item stage should collect no activations"
    assert match.state == state_before, "An empty stage must not mutate player or pet state"
    assert match.combat_totals == totals_before, "An empty stage must not mutate combat totals"
    assert match.log == log_before, "An empty stage must not append logs"
    assert match.phase == phase_before and match.winner == winner_before, \
        "An empty stage must not affect winner state"
    assert match.turn == turn_before and match.submitted == submitted_before, \
        "An empty stage must not change turn-resolution state"
    assert stage_rng.getstate() == control_rng.getstate(), \
        "An empty stage must consume no RNG values"
    assert stage_rng.random() == control_rng.random(), \
        "The next deterministic RNG result must remain identical after an empty stage"
    return True


def scenario_periodic_item_stage_runs_once_per_global_turn() -> bool:
    handler_type = "test_periodic_once"
    item_id = "test_periodic_once_weapon"
    calls: list[tuple[str, int]] = []

    def record_once(activation, context) -> None:
        calls.append((activation.owner_sid, context.global_turn))

    item_definitions = {
        item_id: _synthetic_item(
            "Synthetic Once Weapon",
            "weapon",
            _periodic_passive(handler_type),
        )
    }
    with _temporary_periodic_content(item_definitions, {handler_type: record_once}):
        match = make_match(
            "warrior",
            "mage",
            p1_items={"weapon": item_id},
            seed=9402,
        )
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        assert calls == [(match.players[0], 1)], \
            "One eligible equipped passive must dispatch exactly once on the completed global turn"
    return True


def scenario_periodic_item_schedule_boundaries_use_global_turn() -> bool:
    handler_type = "test_periodic_schedule"
    item_id = "test_periodic_schedule_trinket"
    triggered_turns: list[int] = []

    def record_turn(activation, context) -> None:
        triggered_turns.append(context.global_turn)

    item_definitions = {
        item_id: _synthetic_item(
            "Synthetic Schedule Trinket",
            "trinket",
            _periodic_passive(
                handler_type,
                interval=5,
                first_trigger_turn=5,
            ),
        )
    }
    with _temporary_periodic_content(item_definitions, {handler_type: record_turn}):
        match = make_match(
            "warrior",
            "mage",
            p1_items={"trinket": item_id},
            seed=9403,
        )
        for global_turn in range(1, 11):
            submit_turn(match, _DEF_PASS, _DEF_PASS)
            expected = [5] if 5 <= global_turn < 10 else [5, 10] if global_turn == 10 else []
            assert triggered_turns == expected, \
                f"interval=5 and first_trigger_turn=5 scheduled incorrectly on global turn {global_turn}"
        assert match.turn == 10, "Schedule coverage must advance the canonical global match turn"
    return True


def scenario_periodic_item_activations_snapshot_before_dispatch() -> bool:
    handler_type = "test_periodic_snapshot"
    item_id = "test_periodic_snapshot_armor"
    dispatch_order: list[str] = []
    committed_sids: tuple[str, str] | None = None

    def mutate_then_record(activation, context) -> None:
        dispatch_order.append(activation.owner_sid)
        assert committed_sids is not None
        if activation.owner_sid == committed_sids[0]:
            context.match.state[committed_sids[1]].res.hp = 0
            context.match.state[committed_sids[1]].build.items["armor"] = None

    item_definitions = {
        item_id: _synthetic_item(
            "Synthetic Snapshot Armor",
            "armor",
            _periodic_passive(handler_type),
        )
    }
    with _temporary_periodic_content(item_definitions, {handler_type: mutate_then_record}):
        match = make_match(
            "warrior",
            "mage",
            p1_items={"armor": item_id},
            p2_items={"armor": item_id},
            seed=9404,
        )
        committed_sids = (match.players[0], match.players[1])
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        assert dispatch_order == list(committed_sids), \
            "The second committed activation must execute after the first removes its equipment and makes it non-positive"
        assert match.phase == "ended" and match.winner == committed_sids[0], \
            "Winner evaluation should observe the post-snapshot handler mutations"
    return True


def scenario_periodic_item_activation_order_is_deterministic() -> bool:
    recorded: list[tuple[str, str, str, int, str]] = []
    handler_types = {
        "test_order_weapon_0",
        "test_order_weapon_2",
        "test_order_armor",
        "test_order_trinket",
        "test_order_p2_weapon",
        "test_order_p2_armor_0",
        "test_order_p2_armor_1",
        "test_order_p2_trinket",
    }

    def record_activation(activation, context) -> None:
        assert context.player_sids == tuple(context.match.players), \
            "Handler context must expose canonical match player order"
        recorded.append(
            (
                activation.owner_sid,
                activation.item_slot,
                activation.item_id,
                activation.passive_index,
                activation.passive_type,
            )
        )

    item_definitions = {
        "test_order_p1_weapon": _synthetic_item(
            "Synthetic Ordered P1 Weapon",
            "weapon",
            [
                _periodic_passive("test_order_weapon_0"),
                {"type": "ordinary_on_hit", "trigger": "on_hit"},
                _periodic_passive("test_order_weapon_2"),
            ],
        ),
        "test_order_p1_armor": _synthetic_item(
            "Synthetic Ordered P1 Armor",
            "armor",
            _periodic_passive("test_order_armor"),
        ),
        "test_order_p1_trinket": _synthetic_item(
            "Synthetic Ordered P1 Trinket",
            "trinket",
            _periodic_passive("test_order_trinket"),
        ),
        "test_order_p2_weapon": _synthetic_item(
            "Synthetic Ordered P2 Weapon",
            "weapon",
            _periodic_passive("test_order_p2_weapon"),
        ),
        "test_order_p2_armor": _synthetic_item(
            "Synthetic Ordered P2 Armor",
            "armor",
            [
                _periodic_passive("test_order_p2_armor_0"),
                _periodic_passive("test_order_p2_armor_1"),
            ],
        ),
        "test_order_p2_trinket": _synthetic_item(
            "Synthetic Ordered P2 Trinket",
            "trinket",
            _periodic_passive("test_order_p2_trinket"),
        ),
    }
    handlers = {handler_type: record_activation for handler_type in handler_types}
    with _temporary_periodic_content(item_definitions, handlers):
        match = make_match(
            "warrior",
            "mage",
            p1_items={
                "weapon": "test_order_p1_weapon",
                "armor": "test_order_p1_armor",
                "trinket": "test_order_p1_trinket",
            },
            p2_items={
                "weapon": "test_order_p2_weapon",
                "armor": "test_order_p2_armor",
                "trinket": "test_order_p2_trinket",
            },
            seed=9405,
        )
        p1_sid, p2_sid = match.players
        match.state = {
            p2_sid: match.state[p2_sid],
            p1_sid: match.state[p1_sid],
        }
        match.state[p1_sid].build.items = {
            "trinket": "test_order_p1_trinket",
            "armor": "test_order_p1_armor",
            "weapon": "test_order_p1_weapon",
        }
        match.state[p2_sid].build.items = {
            "armor": "test_order_p2_armor",
            "trinket": "test_order_p2_trinket",
            "weapon": "test_order_p2_weapon",
        }
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        expected = [
            (p1_sid, "weapon", "test_order_p1_weapon", 0, "test_order_weapon_0"),
            (p1_sid, "weapon", "test_order_p1_weapon", 2, "test_order_weapon_2"),
            (p1_sid, "armor", "test_order_p1_armor", 0, "test_order_armor"),
            (p1_sid, "trinket", "test_order_p1_trinket", 0, "test_order_trinket"),
            (p2_sid, "weapon", "test_order_p2_weapon", 0, "test_order_p2_weapon"),
            (p2_sid, "armor", "test_order_p2_armor", 0, "test_order_p2_armor_0"),
            (p2_sid, "armor", "test_order_p2_armor", 1, "test_order_p2_armor_1"),
            (p2_sid, "trinket", "test_order_p2_trinket", 0, "test_order_p2_trinket"),
        ]
        assert recorded == expected, \
            "Dispatch must follow match player order, centralized equipment-slot order, then passive index"
    return True


def scenario_periodic_item_passive_dict_and_list_support() -> bool:
    handler_type = "test_periodic_shape"
    recorded: list[tuple[str, int]] = []

    def record_shape(activation, context) -> None:
        recorded.append((activation.item_id, activation.passive_index))

    item_definitions = {
        "test_periodic_dict_weapon": _synthetic_item(
            "Synthetic Dictionary Weapon",
            "weapon",
            _periodic_passive(handler_type),
        ),
        "test_periodic_list_armor": _synthetic_item(
            "Synthetic List Armor",
            "armor",
            [
                {"type": "ordinary_passive", "trigger": "on_hit"},
                _periodic_passive(handler_type),
                _periodic_passive(
                    handler_type,
                    interval=5,
                    first_trigger_turn=5,
                ),
            ],
        ),
    }
    with _temporary_periodic_content(item_definitions, {handler_type: record_shape}):
        match = make_match(
            "warrior",
            "mage",
            p1_items={
                "weapon": "test_periodic_dict_weapon",
                "armor": "test_periodic_list_armor",
            },
            seed=9406,
        )
        collected = periodic_items.collect_periodic_item_activations(
            match,
            current_turn=1,
        )
        source_passive = ITEMS["test_periodic_dict_weapon"]["passive"]
        source_passive["interval"] = 99
        try:
            assert collected[0].passive_metadata["interval"] == 1, \
                "Activation metadata must be copied instead of retaining mutable item-content references"
        finally:
            source_passive["interval"] = 1
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        assert recorded == [
            ("test_periodic_dict_weapon", 0),
            ("test_periodic_list_armor", 1),
        ], "Dictionary and list passives should work while non-periodic/ineligible entries stay inactive"
    return True


def scenario_periodic_item_stage_precedes_winner_evaluation() -> bool:
    handler_type = "test_periodic_rescue"
    item_id = "test_periodic_rescue_trinket"
    observed_pre_heal_hp: list[int] = []

    def rescue_owner(activation, context) -> None:
        owner = context.match.state[activation.owner_sid]
        observed_pre_heal_hp.append(owner.res.hp)
        effects.apply_player_healing(owner, 2)

    item_definitions = {
        item_id: _synthetic_item(
            "Synthetic Rescue Trinket",
            "trinket",
            _periodic_passive(handler_type),
        )
    }
    with _temporary_periodic_content(item_definitions, {handler_type: rescue_owner}):
        match = make_match(
            "priest",
            "warlock",
            p1_items={"trinket": item_id},
            seed=9407,
        )
        owner_sid, enemy_sid = match.players
        owner = match.state[owner_sid]
        owner.res.hp = 1
        effects.apply_effect_by_id(
            owner,
            "agony",
            overrides={
                "duration": 2,
                "tick_damage": 1,
                "source_sid": enemy_sid,
                "dot_mode": "fixed",
            },
        )
        submit_turn(match, _DEF_PASS, _DEF_PASS)
        assert observed_pre_heal_hp == [0], \
            "The periodic handler must observe normal end-of-turn lethal damage first"
        assert owner.res.hp == 2, "The synthetic handler should restore the non-positive owner"
        assert match.phase == "combat" and match.winner is None, \
            "Final alive/winner evaluation must observe the post-periodic-stage HP"
    return True


def scenario_periodic_item_stage_order_between_normal_processing_and_cleanup() -> bool:
    handler_type = "test_periodic_phase_probe"
    item_id = "test_periodic_phase_probe_weapon"
    handler_marker = "synthetic periodic phase marker"
    observations: list[tuple[int, bool, int]] = []

    def probe_phase(activation, context) -> None:
        owner = context.match.state[activation.owner_sid]
        hot = next(effect for effect in owner.effects if effect.get("id") == "test_normal_hot")
        observations.append(
            (
                owner.res.hp,
                "test_dead_pet" in owner.pets,
                int(hot.get("duration", 0) or 0),
            )
        )
        context.match.log.append(handler_marker)

    item_definitions = {
        item_id: _synthetic_item(
            "Synthetic Phase Probe Weapon",
            "weapon",
            _periodic_passive(handler_type),
        )
    }
    with _temporary_periodic_content(item_definitions, {handler_type: probe_phase}):
        match = make_match(
            "warrior",
            "mage",
            p1_items={"weapon": item_id},
            seed=9408,
        )
        owner_sid = match.players[0]
        enemy_sid = match.players[1]
        owner = match.state[owner_sid]
        owner.res.hp -= 5
        expected_stage_hp = owner.res.hp + 1
        owner.effects.append(
            {
                "id": "test_normal_hot",
                "name": "Synthetic Normal HoT",
                "duration": 2,
                "regen": {"hp": 2},
            }
        )
        effects.apply_effect_by_id(
            owner,
            "feared",
            overrides={"duration": 2},
        )
        effects.apply_effect_by_id(
            owner,
            "agony",
            overrides={
                "duration": 2,
                "tick_damage": 1,
                "source_sid": enemy_sid,
                "dot_mode": "fixed",
            },
        )
        owner.pets["test_dead_pet"] = PetState(
            id="test_dead_pet",
            template_id="imp",
            name="Synthetic Expiring Pet",
            owner_sid=owner_sid,
            hp=0,
            hp_max=10,
        )

        submit_turn(match, _DEF_PASS, _DEF_PASS)

        assert observations == [(expected_stage_hp, True, 2)], \
            "The stage must run after normal HoT processing but before duration and pet cleanup"
        assert "test_dead_pet" not in owner.pets, "Final pet cleanup must run after the periodic stage"
        remaining_hot = next(effect for effect in owner.effects if effect.get("id") == "test_normal_hot")
        assert remaining_hot.get("duration") == 1, \
            "Duration decrement/expiry cleanup must run after the periodic stage"
        normal_idx = next(
            index
            for index, line in enumerate(match.log)
            if "recovers 2 HP from Synthetic Normal HoT" in line
        )
        deferred_break_idx = next(
            index
            for index, line in enumerate(match.log)
            if "breaks on damage." in line and participant_ref(owner_sid) in line
        )
        stage_idx = match.log.index(handler_marker)
        cleanup_idx = match.log.index(f"{participant_ref(owner_sid)}'s Synthetic Expiring Pet dies.")
        assert normal_idx < deferred_break_idx < stage_idx < cleanup_idx, \
            "Normal and deferred end-of-turn logs must precede periodic dispatch and final cleanup"
    return True


def scenario_periodic_item_invalid_metadata_and_unknown_handler_fail_clearly() -> bool:
    trigger = periodic_items.PERIODIC_ITEM_TRIGGER
    invalid_passives = {
        "test_periodic_interval_zero": (
            {"type": "test_bad", "trigger": trigger, "interval": 0, "first_trigger_turn": 1},
            "interval",
        ),
        "test_periodic_interval_negative": (
            {"type": "test_bad", "trigger": trigger, "interval": -2, "first_trigger_turn": 1},
            "interval",
        ),
        "test_periodic_interval_missing": (
            {"type": "test_bad", "trigger": trigger, "first_trigger_turn": 1},
            "interval",
        ),
        "test_periodic_interval_string": (
            {"type": "test_bad", "trigger": trigger, "interval": "5", "first_trigger_turn": 1},
            "interval",
        ),
        "test_periodic_first_missing": (
            {"type": "test_bad", "trigger": trigger, "interval": 1},
            "first_trigger_turn",
        ),
        "test_periodic_first_zero": (
            {"type": "test_bad", "trigger": trigger, "interval": 1, "first_trigger_turn": 0},
            "first_trigger_turn",
        ),
        "test_periodic_first_string": (
            {"type": "test_bad", "trigger": trigger, "interval": 1, "first_trigger_turn": "1"},
            "first_trigger_turn",
        ),
        "test_periodic_type_missing": (
            {"trigger": trigger, "interval": 1, "first_trigger_turn": 1},
            "type",
        ),
        "test_periodic_type_empty": (
            {"type": "  ", "trigger": trigger, "interval": 1, "first_trigger_turn": 1},
            "type",
        ),
    }
    item_definitions = {
        item_id: _synthetic_item(
            f"Synthetic Invalid {item_id}",
            "weapon",
            passive,
        )
        for item_id, (passive, _) in invalid_passives.items()
    }
    unknown_item_id = "test_periodic_unknown_handler_item"
    unknown_handler_type = "test_periodic_unknown_handler"
    item_definitions[unknown_item_id] = _synthetic_item(
        "Synthetic Unknown Handler Item",
        "weapon",
        _periodic_passive(unknown_handler_type),
    )

    with _temporary_periodic_content(item_definitions, {}):
        for item_id, (_, expected_field) in invalid_passives.items():
            match = make_match(
                "warrior",
                "mage",
                p1_items={"weapon": item_id},
                seed=9409,
            )
            try:
                periodic_items.collect_periodic_item_activations(match, current_turn=1)
            except ValueError as exc:
                message = str(exc)
                assert item_id in message and expected_field in message, \
                    f"Invalid periodic metadata should identify item {item_id} and field {expected_field}"
            else:
                raise AssertionError(f"Invalid periodic metadata for {item_id} should fail clearly")

        unknown = make_match(
            "warrior",
            "mage",
            p1_items={"weapon": unknown_item_id},
            seed=9410,
        )
        try:
            periodic_items.resolve_periodic_item_stage(
                match=unknown,
                rng=random.Random(9410),
                turn_context=None,
                apply_damage=_unused_apply_damage,
            )
        except ValueError as exc:
            message = str(exc)
            assert unknown_item_id in message and unknown_handler_type in message, \
                "Unknown handler failures must identify both the item ID and passive type"
        else:
            raise AssertionError("An unregistered periodic handler type must fail loudly")
    return True


def scenario_periodic_self_heal_item_metadata_and_handler_validation() -> bool:
    expected_values = {
        "spirit_light_sword": 3,
        "staff_of_immortality": 4,
    }
    for item_id, hp_pct in expected_values.items():
        assert ITEMS[item_id]["passive"] == {
            "type": periodic_items.PERIODIC_SELF_HEAL_HANDLER,
            "trigger": periodic_items.PERIODIC_ITEM_TRIGGER,
            "interval": 1,
            "first_trigger_turn": 1,
            "hp_pct": hp_pct,
            "target_mode": "self",
            **({"log_at_full_hp": False} if item_id == "staff_of_immortality" else {}),
        }, f"{item_id} must use the complete periodic self-heal schedule"

    assert periodic_items.PERIODIC_SELF_HEAL_HANDLER == "periodic_self_heal"
    assert (
        periodic_items.PERIODIC_ITEM_HANDLERS[
            periodic_items.PERIODIC_SELF_HEAL_HANDLER
        ]
        is periodic_items.periodic_self_heal
    ), "periodic_self_heal must be registered through the shared handler registry"

    match = make_match("warrior", "mage", seed=9411)
    owner_sid = match.players[0]
    context = periodic_items.PeriodicItemHandlerContext(
        match=match,
        global_turn=1,
        rng=random.Random(9411),
        player_sids=tuple(match.players),
        turn_context=None,
        apply_damage=_unused_apply_damage,
    )

    def activation(owner: str, passive: dict[str, Any]):
        return periodic_items.PeriodicItemActivation(
            owner_sid=owner,
            item_slot="weapon",
            item_id="spirit_light_sword",
            passive_type=periodic_items.PERIODIC_SELF_HEAL_HANDLER,
            passive_metadata=passive,
            passive_index=0,
        )

    valid_passive = dict(ITEMS["spirit_light_sword"]["passive"])
    try:
        periodic_items.periodic_self_heal(
            activation("missing-owner", valid_passive),
            context,
        )
    except ValueError as exc:
        assert "missing-owner" in str(exc), \
            "A missing periodic item owner must fail loudly with its SID"
    else:
        raise AssertionError("periodic_self_heal must reject a missing owner")

    invalid_passives = (
        ({**valid_passive, "target_mode": "enemy"}, "target_mode"),
        ({**valid_passive, "hp_pct": True}, "positive integer"),
        ({**valid_passive, "hp_pct": 0}, "positive integer"),
        ({**valid_passive, "hp_pct": -1}, "positive integer"),
        ({**valid_passive, "hp_pct": 3.0}, "positive integer"),
        ({**valid_passive, "hp_pct": "3"}, "positive integer"),
    )
    hp_before = match.state[owner_sid].res.hp
    totals_before = copy.deepcopy(match.combat_totals)
    log_before = list(match.log)
    for passive, expected_message in invalid_passives:
        try:
            periodic_items.periodic_self_heal(
                activation(owner_sid, passive),
                context,
            )
        except ValueError as exc:
            assert expected_message in str(exc), \
                f"Invalid periodic_self_heal metadata should identify {expected_message}"
        else:
            raise AssertionError(
                f"periodic_self_heal must reject invalid metadata: {passive}"
            )
    assert match.state[owner_sid].res.hp == hp_before
    assert match.combat_totals == totals_before
    assert match.log == log_before
    return True


def scenario_periodic_self_heal_schedule_and_rng() -> bool:
    for index, (item_id, heal_value) in enumerate(
        (("spirit_light_sword", 3), ("staff_of_immortality", 4))
    ):
        match = make_match(
            "warrior",
            "mage",
            p1_items={"weapon": item_id},
            seed=9420 + index,
        )
        owner_sid = match.players[0]
        owner = match.state[owner_sid]
        owner.res.hp -= 30
        hp_before = owner.res.hp
        stage_rng = random.Random(9420 + index)
        control_rng = random.Random(9420 + index)
        observed_turns: list[int] = []

        for global_turn in range(1, 5):
            match.turn = global_turn - 1
            activations = periodic_items.resolve_periodic_item_stage(
                match=match,
                rng=stage_rng,
                turn_context=None,
                apply_damage=_unused_apply_damage,
                resolve_player_produced_healing=_resolve_test_player_healing,
            )
            assert len(activations) == 1
            activation = activations[0]
            assert activation.item_id == item_id
            assert activation.passive_type == periodic_items.PERIODIC_SELF_HEAL_HANDLER
            observed_turns.append(global_turn)

        assert observed_turns == [1, 2, 3, 4], \
            f"{item_id} must activate once starting on turn 1 and every turn thereafter"
        assert owner.res.hp == hp_before + (heal_value * 4)
        assert match.combat_totals[owner_sid]["healing"] == heal_value * 4
        assert match.combat_totals[owner_sid]["overhealing"] == 0
        assert stage_rng.getstate() == control_rng.getstate(), \
            f"{item_id} periodic healing must consume no RNG"
    return True


def scenario_periodic_self_heal_accounting_and_exceptions() -> bool:
    near_cap = make_match(
        "warrior",
        "mage",
        p1_items={"weapon": "staff_of_immortality"},
        seed=9430,
    )
    near_cap_sid = near_cap.players[0]
    near_cap_owner = near_cap.state[near_cap_sid]
    near_cap_owner.res.hp = near_cap_owner.res.hp_max - 1
    periodic_items.resolve_periodic_item_stage(
        match=near_cap,
        rng=random.Random(9430),
        turn_context=None,
        apply_damage=_unused_apply_damage,
        resolve_player_produced_healing=_resolve_test_player_healing,
    )
    assert near_cap_owner.res.hp == near_cap_owner.res.hp_max
    assert near_cap.combat_totals[near_cap_sid]["healing"] == 1
    assert near_cap.combat_totals[near_cap_sid]["overhealing"] == 3
    assert near_cap.log[-1] == (
        f"{participant_ref(near_cap_sid)} heals 1 HP from Staff of Immortality."
    )

    full = make_match(
        "warrior",
        "mage",
        p1_items={"weapon": "spirit_light_sword"},
        seed=9431,
    )
    full_sid = full.players[0]
    periodic_items.resolve_periodic_item_stage(
        match=full,
        rng=random.Random(9431),
        turn_context=None,
        apply_damage=_unused_apply_damage,
        resolve_player_produced_healing=_resolve_test_player_healing,
    )
    assert full.combat_totals[full_sid]["healing"] == 0
    assert full.combat_totals[full_sid]["overhealing"] == 3
    assert full.log[-1] == f"{participant_ref(full_sid)} heals 0 HP from Spirit Light Sword."

    # The Staff says nothing when it restores nothing. Overhealing still counts.
    for seat in (0, 1):
        items = [None, None]
        items[seat] = {"weapon": "staff_of_immortality"}
        quiet = make_match("warrior", "priest", *items, seed=9431)
        sid = quiet.players[seat]
        owner = quiet.state[sid]
        submit_turn(quiet, _DEF_PASS, _DEF_PASS)
        assert not any("Staff of Immortality." in line and "HP" in line for line in quiet.log), quiet.log
        assert quiet.combat_totals[sid]["healing"] == 0 and quiet.combat_totals[sid]["overhealing"] == 4
        owner.res.hp = owner.res.hp_max - 2
        submit_turn(quiet, _DEF_PASS, _DEF_PASS)
        assert owner.res.hp == owner.res.hp_max
        assert quiet.log[-1] == f"{participant_ref(sid)} heals 2 HP from Staff of Immortality."
        # Mindgames still has something to tell at full HP.
        effects.apply_effect_by_id(owner, "mindgames", overrides={"source_sid": quiet.players[1 - seat]})
        submit_turn(quiet, _DEF_PASS, _DEF_PASS)
        assert owner.res.hp == owner.res.hp_max - 4
        assert "healing from Staff of Immortality into Shadow damage" in quiet.log[-1], quiet.log[-1]

    for index, starting_hp in enumerate((0, -2)):
        rescue = make_match(
            "warrior",
            "mage",
            p1_items={"weapon": "spirit_light_sword"},
            seed=9432 + index,
        )
        rescue_sid = rescue.players[0]
        rescue_owner = rescue.state[rescue_sid]
        rescue_owner.res.hp = starting_hp
        submit_turn(rescue, _DEF_PASS, _DEF_PASS)
        assert rescue_owner.res.hp == starting_hp + 3
        assert rescue.combat_totals[rescue_sid]["healing"] == 3
        assert rescue.combat_totals[rescue_sid]["overhealing"] == 0
        assert rescue.phase == "combat" and rescue.winner is None, \
            "Periodic item healing must restore zero or transient negative HP before winner evaluation"

    cycloned = make_match(
        "warrior",
        "mage",
        p1_items={"weapon": "staff_of_immortality"},
        seed=9434,
    )
    cyclone_sid = cycloned.players[0]
    cyclone_owner = cycloned.state[cyclone_sid]
    cyclone_owner.res.hp -= 20
    effects.apply_effect_by_id(cyclone_owner, "cyclone", overrides={"duration": 2})
    cyclone_hp = cyclone_owner.res.hp
    totals_before = copy.deepcopy(cycloned.combat_totals)
    logs_before = list(cycloned.log)
    periodic_items.resolve_periodic_item_stage(
        match=cycloned,
        rng=random.Random(9434),
        turn_context=None,
        apply_damage=_unused_apply_damage,
        resolve_player_produced_healing=_resolve_test_player_healing,
    )
    assert cyclone_owner.res.hp == cyclone_hp
    assert cycloned.combat_totals == totals_before
    assert cycloned.log == logs_before, \
        "Cyclone must suppress periodic item healing, accounting, and success logs"

    mindgames = make_match(
        "warrior",
        "priest",
        p1_items={"weapon": "staff_of_immortality"},
        seed=9435,
    )
    mindgames_sid = mindgames.players[0]
    mindgames_owner = mindgames.state[mindgames_sid]
    effects.apply_effect_by_id(
        mindgames_owner,
        "mindgames",
        overrides={"duration": 2, "source_sid": mindgames.players[1]},
    )
    mindgames_hp = mindgames_owner.res.hp
    submit_turn(mindgames, _DEF_PASS, _DEF_PASS)
    assert mindgames_owner.res.hp == mindgames_hp - 4
    assert mindgames.combat_totals[mindgames_sid]["healing"] == 0
    assert mindgames.combat_totals[mindgames_sid]["overhealing"] == 0
    assert mindgames.combat_totals[mindgames_sid]["damage"] == 0
    assert any(
        "Mindgames twists 4 healing from Staff of Immortality into Shadow damage" in line
        and f"{participant_ref(mindgames_sid)} takes 4 Shadow damage." in line
        for line in _turn_lines(mindgames, 1)
    ), "Player-owned periodic item healing must convert through the shared resolver"

    ice_block = make_match(
        "mage",
        "warrior",
        p1_items={"weapon": "spirit_light_sword"},
        seed=9436,
    )
    ice_block_sid = ice_block.players[0]
    ice_block_owner = ice_block.state[ice_block_sid]
    ice_block_owner.res.hp -= 20
    effects.apply_effect_by_id(ice_block_owner, "ice_block", overrides={"duration": 2})
    ice_block_hp = ice_block_owner.res.hp
    periodic_items.resolve_periodic_item_stage(
        match=ice_block,
        rng=random.Random(9436),
        turn_context=None,
        apply_damage=_unused_apply_damage,
        resolve_player_produced_healing=_resolve_test_player_healing,
    )
    assert ice_block_owner.res.hp == ice_block_hp + 3
    assert ice_block.combat_totals[ice_block_sid]["healing"] == 3, \
        "Non-Cyclone immunity-all states must not suppress periodic item healing"
    return True


def scenario_staff_dispatches_before_vial_for_same_owner() -> bool:
    match = make_match(
        "warrior",
        "mage",
        p1_items={
            "weapon": "staff_of_immortality",
            "trinket": "vial_of_shadows",
        },
        seed=9440,
    )
    owner_sid = match.players[0]
    match.state[owner_sid].res.hp -= 20
    match.turn = 4
    damage_calls: list[dict[str, Any]] = []
    roll_calls: list[str] = []
    with _fixed_vial_roll(1, roll_calls):
        activations = periodic_items.resolve_periodic_item_stage(
            match=match,
            rng=random.Random(9440),
            turn_context=None,
            apply_damage=_capture_damage_calls(damage_calls),
            resolve_player_produced_healing=_resolve_test_player_healing,
        )

    assert [
        (activation.item_slot, activation.item_id)
        for activation in activations
    ] == [
        ("weapon", "staff_of_immortality"),
        ("trinket", "vial_of_shadows"),
    ], "Canonical weapon-before-trinket ordering must dispatch Staff before Vial"
    staff_idx = next(
        index
        for index, line in enumerate(match.log)
        if "heals 4 HP from Staff of Immortality." in line
    )
    vial_idx = match.log.index(
        f"{participant_ref(owner_sid)}'s Vial of Shadows erupts in a burst of darkness!"
    )
    assert staff_idx < vial_idx
    assert not any(
        line.endswith("triggers Vial of Shadows.") for line in match.log
    ), "The retired generic Vial activation line must not reappear"
    assert roll_calls == ["d6"], "The added heal must not change Vial's one-roll contract"
    return True


def scenario_scourgelord_item_effect_docs_and_handler_validation() -> bool:
    passive_text = (
        "Every 5 turns, devours 10% of the wearer's current HP and grants "
        "Death's Bargain. Death's Bargain: Next offensive attack deals "
        "15% more damage."
    )
    item = ITEMS["scourgelord_chestplate"]
    passive = item["passive"]
    assert item == {
        "item_id": "scourgelord_chestplate",
        "name": "Scourgelord Chestplate",
        "slot": "armor",
        "color": "#a335ee",
        "mods": {
            "physical_reduction": 6,
            "magic_resist": 3,
        },
        "passive_text": passive_text,
        "passive": {
            "type": "periodic_self_sacrifice_empower",
            "trigger": "periodic_end_of_turn",
            "interval": 5,
            "first_trigger_turn": 5,
            "target_mode": "self",
            "current_hp_cost_pct": 0.10,
            "minimum_cost": 1,
            "minimum_hp_remaining": 1,
            "effect_id": "deaths_bargain",
            "damage_multiplier": 1.15,
        },
    }, "Scourgelord Chestplate must expose the complete production metadata"
    assert (
        periodic_items.PERIODIC_SELF_SACRIFICE_EMPOWER_HANDLER
        == "periodic_self_sacrifice_empower"
    )
    assert (
        periodic_items.PERIODIC_ITEM_HANDLERS[
            periodic_items.PERIODIC_SELF_SACRIFICE_EMPOWER_HANDLER
        ]
        is periodic_items.periodic_self_sacrifice_empower
    ), "Scourgelord must use the shared periodic handler registry"

    effect = effects.effect_template("deaths_bargain")
    assert effect.get("name") == "Death's Bargain"
    assert effect.get("type") == "status"
    assert effect.get("duration") == 999
    assert effect.get("category") == "buff"
    assert effect.get("school") == "magical"
    assert effect.get("harmful") is False
    assert effect.get("dispellable") is False
    assert effect.get("stackable") is not True
    assert effect.get("persists_until_consumed") is True
    assert effect.get("damage_mult") == 1.15
    assert effect.get("flags") == {"empower_next_offense": True}
    assert effect.get("tags") == ["proc"]
    assert effect.get("resolution_layer") == "damage_modification"

    match = make_match(
        "warrior",
        "mage",
        p1_items={"armor": "scourgelord_chestplate"},
        seed=9441,
    )
    owner = match.state[match.players[0]]
    assert owner.stats.get("physical_reduction") == 6
    assert owner.stats.get("magic_resist") == 3
    initial_panel = effects.build_effect_panel_payload(owner)
    assert not any(
        entry.get("name") == "Death's Bargain"
        for entries in initial_panel.values()
        for entry in entries
    ), "The equipped item passive must not appear as an always-active effect"
    periodic_items.periodic_self_sacrifice_empower(
        _scourgelord_activation(match),
        _scourgelord_context(match),
    )
    panel = effects.build_effect_panel_payload(owner)
    panel_entry = next(
        (
            entry
            for entry in panel["buffs_magical"]
            if entry.get("name") == "Death's Bargain"
        ),
        None,
    )
    assert panel_entry is not None, "Death's Bargain must appear under Magical Buffs"
    assert (
        panel_entry.get("description")
        == "Next offensive attack deals 15% more damage."
    )

    duel_html = _detect_duel_html_path().read_text(encoding="utf-8")
    assert "/item armor scourgelord_chestplate" in duel_html
    assert passive_text in duel_html
    doc_match = re.search(
        r'<h4 class="doc-item-name">Scourgelord Chestplate</h4>'
        r'(?P<body>.*?)</div>',
        duel_html,
        flags=re.DOTALL,
    )
    assert doc_match is not None
    doc_body = doc_match.group("body")
    assert "Armor: 6" in doc_body and "Magic Resist: 3" in doc_body
    purple_items = duel_html.split("const purpleItems = [", 1)[1].split(
        "];",
        1,
    )[0]
    assert purple_items.count('"Scourgelord Chestplate"') == 1
    tooltip = re.search(
        r'"Scourgelord Chestplate": \{(?P<body>.*?)\n\s*\},',
        duel_html,
        flags=re.DOTALL,
    )
    assert tooltip is not None
    tooltip_body = tooltip.group("body")
    assert 'nameColor: "#a335ee"' in tooltip_body
    assert "Armor" in tooltip_body and "Epic" in tooltip_body
    assert passive_text in tooltip_body

    missing_owner = periodic_items.PeriodicItemActivation(
        owner_sid="missing_owner",
        item_slot="armor",
        item_id="scourgelord_chestplate",
        passive_type=periodic_items.PERIODIC_SELF_SACRIFICE_EMPOWER_HANDLER,
        passive_metadata=dict(passive),
        passive_index=0,
    )
    try:
        periodic_items.periodic_self_sacrifice_empower(
            missing_owner,
            _scourgelord_context(match),
        )
    except ValueError as exc:
        assert "missing_owner" in str(exc)
    else:
        raise AssertionError("The handler must reject a missing owner")

    invalid_cases = (
        ({"target_mode": "enemy"}, "target_mode"),
        ({"current_hp_cost_pct": True}, "current_hp_cost_pct"),
        ({"current_hp_cost_pct": 0}, "current_hp_cost_pct"),
        ({"current_hp_cost_pct": "0.1"}, "current_hp_cost_pct"),
        ({"minimum_cost": True}, "minimum_cost"),
        ({"minimum_cost": 0}, "minimum_cost"),
        ({"minimum_hp_remaining": True}, "minimum_hp_remaining"),
        ({"minimum_hp_remaining": -1}, "minimum_hp_remaining"),
        ({"effect_id": ""}, "effect_id"),
        ({"effect_id": "missing_effect"}, "unknown effect_id"),
        ({"effect_id": "iceblock"}, "empower_next_offense"),
        ({"damage_multiplier": True}, "damage_multiplier"),
        ({"damage_multiplier": 1.0}, "damage_multiplier"),
        ({"damage_multiplier": "1.15"}, "damage_multiplier"),
    )
    for overrides, expected_message in invalid_cases:
        invalid = dict(passive)
        invalid.update(overrides)
        invalid_match = make_match("warrior", "mage", seed=9442)
        hp_before = invalid_match.state[invalid_match.players[0]].res.hp
        try:
            periodic_items.periodic_self_sacrifice_empower(
                _scourgelord_activation(invalid_match, passive=invalid),
                _scourgelord_context(invalid_match),
            )
        except ValueError as exc:
            assert expected_message in str(exc)
        else:
            raise AssertionError(
                f"Malformed Scourgelord metadata should fail: {overrides}"
            )
        assert invalid_match.state[invalid_match.players[0]].res.hp == hp_before
    return True


def scenario_scourgelord_hp_cost_exclusions_and_refresh() -> bool:
    expected_costs = {
        100: 10,
        57: 5,
        9: 1,
        2: 1,
        1: 0,
    }
    for current_hp, expected_cost in expected_costs.items():
        match = make_match("warrior", "mage", seed=9443 + current_hp)
        owner_sid = match.players[0]
        owner = match.state[owner_sid]
        owner.res.hp = current_hp
        periodic_items.periodic_self_sacrifice_empower(
            _scourgelord_activation(match),
            _scourgelord_context(match),
        )
        assert owner.res.hp == current_hp - expected_cost
        if expected_cost:
            assert effects.has_effect(owner, "deaths_bargain")
            assert match.log[-1] == (
                f"{participant_ref(owner_sid)}'s Scourgelord Chestplate devours "
                f"{expected_cost} HP and empowers their next attack!"
            )
        else:
            assert not effects.has_effect(owner, "deaths_bargain")
            assert match.log[-1] == (
                f"{participant_ref(owner_sid)}'s Scourgelord Chestplate cannot devour HP "
                "and grants no empowerment."
            )

    match = make_match("warrior", "mage", seed=9544)
    owner_sid, enemy_sid = match.players
    owner = match.state[owner_sid]
    owner.res.hp = 100
    owner.res.rage = 17
    effects.apply_effect_by_id(owner, "stealth", overrides={"duration": 3})
    effects.apply_effect_by_id(
        owner,
        "ring_of_ice_freeze",
        overrides={"duration": 2},
    )
    effects.apply_effect_by_id(
        owner,
        "mindgames",
        overrides={"duration": 2, "source_sid": enemy_sid},
    )
    effects.apply_effect_by_id(
        owner,
        "shield_of_vengeance",
        overrides={"duration": 2, "absorbed": 7},
    )
    effects.add_absorb(
        owner,
        30,
        source_name="Shield of Vengeance",
        effect_id="shield_of_vengeance",
    )
    totals_before = copy.deepcopy(match.combat_totals)
    periodic_items.periodic_self_sacrifice_empower(
        _scourgelord_activation(match),
        _scourgelord_context(match),
    )
    assert owner.res.hp == 90
    assert owner.res.rage == 17
    assert match.combat_totals == totals_before
    assert effects.absorb_total(owner) == 30
    shield = effects.get_effect(owner, "shield_of_vengeance")
    assert shield is not None and shield.get("absorbed") == 7
    assert effects.has_effect(owner, "stealth")
    assert effects.has_effect(owner, "ring_of_ice_freeze")
    assert effects.has_effect(owner, "mindgames")
    assert not any("stealth broken" in line.lower() for line in match.log)
    assert not any("breaks free" in line.lower() for line in match.log)
    assert not any("Mindgames flips" in line for line in match.log)

    active = effects.get_effect(owner, "deaths_bargain")
    assert active is not None
    active["duration"] = 12
    periodic_items.periodic_self_sacrifice_empower(
        _scourgelord_activation(match),
        _scourgelord_context(match),
    )
    bargains = [
        effect
        for effect in owner.effects
        if effect.get("id") == "deaths_bargain"
    ]
    assert owner.res.hp == 81, "The refresh must pay 10% of the new 90 HP"
    assert len(bargains) == 1
    assert bargains[0].get("damage_mult") == 1.15
    assert bargains[0].get("duration") == 999

    preserved = bargains[0]
    owner.res.hp = 1
    periodic_items.periodic_self_sacrifice_empower(
        _scourgelord_activation(match),
        _scourgelord_context(match),
    )
    bargains = [
        effect
        for effect in owner.effects
        if effect.get("id") == "deaths_bargain"
    ]
    assert owner.res.hp == 1
    assert bargains == [preserved], \
        "A failed nonlethal refresh must preserve the existing charge"
    assert match.log[-1] == (
        f"{participant_ref(owner_sid)}'s Scourgelord Chestplate cannot devour HP "
        "and grants no empowerment."
    )
    return True


def scenario_scourgelord_schedule_order_and_periodic_timing() -> bool:
    ordered = make_match(
        "warrior",
        "mage",
        p1_items={
            "weapon": "spirit_light_sword",
            "armor": "scourgelord_chestplate",
            "trinket": "vial_of_shadows",
        },
        p2_items={
            "weapon": "staff_of_immortality",
            "armor": "scourgelord_chestplate",
            "trinket": "vial_of_shadows",
        },
        seed=9545,
    )
    activations = periodic_items.collect_periodic_item_activations(
        ordered,
        current_turn=5,
    )
    assert [
        (activation.owner_sid, activation.item_slot, activation.item_id)
        for activation in activations
    ] == [
        (ordered.players[0], "weapon", "spirit_light_sword"),
        (ordered.players[0], "armor", "scourgelord_chestplate"),
        (ordered.players[0], "trinket", "vial_of_shadows"),
        (ordered.players[1], "weapon", "staff_of_immortality"),
        (ordered.players[1], "armor", "scourgelord_chestplate"),
        (ordered.players[1], "trinket", "vial_of_shadows"),
    ], "Periodic ordering must remain player, equipment slot, passive index"
    assert not any(
        activation.item_id == "scourgelord_chestplate"
        for activation in periodic_items.collect_periodic_item_activations(
            ordered,
            current_turn=4,
        )
    )

    schedule = make_match(
        "warrior",
        "mage",
        p1_items={"armor": "scourgelord_chestplate"},
        seed=9546,
    )
    schedule_sid = schedule.players[0]
    schedule_owner = schedule.state[schedule_sid]
    schedule_owner.res.hp = 57
    for global_turn in range(1, 11):
        submit_turn(schedule, _DEF_PASS, _DEF_PASS)
        activation_logs = [
            line
            for line in schedule.log
            if "Scourgelord Chestplate devours" in line
        ]
        expected_count = 0 if global_turn < 5 else 1 if global_turn < 10 else 2
        assert len(activation_logs) == expected_count
    assert schedule_owner.res.hp == 47
    assert [
        line
        for line in schedule.log
        if "Scourgelord Chestplate devours" in line
    ] == [
        f"{participant_ref(schedule_sid)}'s Scourgelord Chestplate devours 5 HP "
        "and empowers their next attack!",
        f"{participant_ref(schedule_sid)}'s Scourgelord Chestplate devours 5 HP "
        "and empowers their next attack!",
    ]
    assert sum(
        effect.get("id") == "deaths_bargain"
        for effect in schedule_owner.effects
    ) == 1

    timing = make_match(
        "warrior",
        "warlock",
        p1_items={"armor": "scourgelord_chestplate"},
        seed=9547,
    )
    for p1_action, p2_action in (
        (_DEF_PASS, "summon_imp"),
        (_DEF_PASS, _DEF_PASS),
        (_DEF_PASS, _DEF_PASS),
        (_DEF_PASS, _DEF_PASS),
    ):
        submit_turn(timing, p1_action, p2_action)
    timing_sid, enemy_sid = timing.players
    timing_owner = timing.state[timing_sid]
    timing_owner.res.hp = 100
    effects.apply_effect_by_id(
        timing_owner,
        "burn",
        overrides={
            "duration": 2,
            "tick_damage": 12,
            "source_sid": enemy_sid,
        },
    )
    turn_start = len(timing.log)
    submit_turn(timing, "basic_attack", "drain_life")
    turn_lines = [damage_text(line)[0] for line in timing.log[turn_start:]]
    assert turn_lines[0] == "Turn 5"
    action_indices = [
        index
        for index, line in enumerate(turn_lines)
        if " uses " in line and " to cast " in line
    ]
    pet_index = next(
        index
        for index, line in enumerate(turn_lines)
        if "'s Imp casts Firebolt" in line
    )
    ordinary_eot_index = next(
        index
        for index, line in enumerate(turn_lines)
        if "suffers 9 Fire damage from Burn." in line
    )
    scourgelord_index = next(
        index
        for index, line in enumerate(turn_lines)
        if line == (
            f"{participant_ref(timing_sid)}'s Scourgelord Chestplate devours 8 HP "
            "and empowers their next attack!"
        )
    )
    assert len(action_indices) == 2
    assert max(action_indices) < pet_index < ordinary_eot_index < scourgelord_index
    hp_at_periodic_stage = timing_owner.res.hp + 8
    assert hp_at_periodic_stage < 100
    assert 8 == max(1, int(hp_at_periodic_stage * 0.10)), \
        "The cost must use HP after player, pet, and ordinary end-of-turn damage"
    assert timing.phase == "combat" and timing.winner is None
    return True


def scenario_existing_nonperiodic_items_do_not_activate_periodic_stage() -> bool:
    match = make_match(
        "warrior",
        "mage",
        p1_items={
            "weapon": "steel_long_sword",
            "armor": "challengers_chestplate",
            "trinket": "focus_charm",
        },
        p2_items={
            "weapon": "thunderfury",
            "armor": "cloth_armor",
            "trinket": "rage_crystal",
        },
        seed=9411,
    )
    activations = periodic_items.collect_periodic_item_activations(
        match,
        current_turn=5,
    )
    assert activations == (), \
        "Existing on_hit, on_damage, and triggerless item passives must not enter the periodic snapshot"
    return True


_SHADOWMOURNE = {"weapon": "shadowmourne"}
_SHADOWMOURNE_FX = "[[fx:fx_shadowmourne]]Shadowmourne[[/fx]]"


def _fifth_turn(left="warrior", right="mage", first=_SHADOWMOURNE, second=None):
    match = make_match(left, right, first, second)
    for _ in range(4):
        submit_turn(match, _DEF_PASS, _DEF_PASS)
    a, b = (match.state[sid] for sid in match.players)
    for player in (a, b):
        player.stats.update({"def": 0, "crit": 0, "acc": 1000})
    return match, a, b


def scenario_soul_harvest_selection_and_cycles() -> bool:
    original = copy.deepcopy(ITEMS["shadowmourne"])
    for class_id in CLASSES:
        match = make_match(class_id, "mage", _SHADOWMOURNE)
        owner = match.state[match.players[0]]
        assert owner.stats["atk"] == CLASSES[class_id]["base_stats"]["atk"] + 8

    match = make_match("warrior", "warrior", _SHADOWMOURNE,
                       {**_SHADOWMOURNE, "trinket": "unstable_arcanocrystal"})
    a, b = (match.state[sid] for sid in match.players)
    b.effects.append({"type": "stat_mod", "stat": "atk", "flat": 2, "mult": 1.25, "duration": 12})
    for turn in range(1, 12):
        count = (turn - 1) % 5 + 1
        assert effects.dispel_effects(a, category="buff") == 0
        assert effects.get_effect(a, "soul_harvest") is not effects.get_effect(b, "soul_harvest")
        assert effects.modify_stat(b, "atk", b.stats["atk"]) == int(25 * 1.25 * (1 + count / 10))
        assert resolver.submit_action(match, a.sid, {"ability_id": _DEF_PASS})
        assert not resolver.resolve_turn(match)
        for viewer, side in ((a, "you"), (b, "enemy"), (a, "you")):
            snap = SOCKETS.snapshot_for(match, viewer.sid)
            assert snap[side + "_items"]["weapon"] == _SHADOWMOURNE_FX
            assert snap[side + "_champion_mouseover"]["stats"]["atk"]["value"] == 20 + count * 2
            panel = snap[side + "_effect_panel"]["buffs_physical"]
            row, = [entry for entry in panel if entry["name"] == "Soul Harvest"]
            assert row["stacks"] == count and row["duration"] is None
            assert f"{count * 10}%" in row["description"] and "Chaos Bane" in row["description"]
            assert not any(e["id"] == "soul_harvest" for e in snap[side + "_effects"])
        assert resolver.submit_action(match, b.sid, {"ability_id": _DEF_PASS})
        assert resolver.resolve_turn(match)
        assert sum("unleashes Chaos Bane!" in line for line in match.log) == 2 * (turn // 5)
    assert not any("Soul Harvest" in line for line in match.log)
    fresh = make_match("warrior", "mage", _SHADOWMOURNE)
    assert effects.get_effect(fresh.state[a.sid], "soul_harvest")["stacks"] == 1
    assert effects.get_effect(a, "soul_harvest")["stacks"] == 2
    assert ITEMS["shadowmourne"] == original
    return True


def scenario_chaos_bane_power_window_and_views() -> bool:
    match, owner, enemy = _fifth_turn(first={**_SHADOWMOURNE, "trinket": "vial_of_shadows"})
    calls = []
    with _fixed_vial_roll(1, calls):
        submit_turn(match, "basic_attack", _DEF_PASS)
    assert calls == ["d6"]
    for viewer, label in ((owner, "Warrior(you)"), (enemy, "Warrior")):
        snap = SOCKETS.snapshot_for(match, viewer.sid)
        lines = snap["log"]
        # Basic Attack uses floor(30 * .2) + d4. Vial still sees all five stacks.
        hit = re.search(r"Roll d4 = (\d+).*Deals (\d+) Physical damage", lines[-7])
        assert hit and int(hit[2]) == 6 + int(hit[1])
        # The Vial still hits both champions. Chaos Bane hits the enemy alone.
        for line in lines[-4:-2]:
            assert "Vial of Shadows hits" in line and "10 Shadow damage" in line
        assert lines[-2] == f"{label}'s {_SHADOWMOURNE_FX} unleashes Chaos Bane!"
        index, line = len(lines) - 1, lines[-1]
        assert line.startswith("Chaos Bane hits Mage") and "Shadowmourne" not in line
        (start, end, school), = snap["log_damage"][index]
        assert school == "shadow" and line[start:end] == "18 Shadow"
        assert line[end:] == " damage."
        cue, = snap["log_resources"][index]
        assert cue["side"] == ("you" if viewer is enemy else "enemy")
        assert cue["end"] == len(line.removesuffix("."))
        assert cue["event"] == {"kind": "damage", "by": "shadow", "source": "shadowmourne"}
        assert cue["res"]["hp"] == enemy.res.hp
        recovered = SOCKETS._combat_log_payload(match, viewer.sid, after=0)
        assert recovered["log"] == lines and recovered["log_damage"] == snap["log_damage"]
        assert "log_resources" not in recovered
    assert owner.res.hp == owner.res.hp_max - 10
    assert match.combat_totals[owner.sid]["damage"] == 38 + int(hit[2])
    assert effects.modify_stat(owner, "atk", owner.stats["atk"]) == 22
    return True


def scenario_chaos_bane_entities_and_denial() -> bool:
    """It hits the enemy champion and all they own, never the wielder's side, from either seat."""
    for denial, reverse in itertools.product(("stunned", "ring_of_ice_freeze", "feared"), (False, True)):
        if reverse:
            match, enemy, owner = _fifth_turn("mage", "warrior", None, _SHADOWMOURNE)
        else:
            match, owner, enemy = _fifth_turn()
        effects.apply_effect_by_id(owner, denial, overrides={"duration": 2})
        owner.stats.update(acc=0, crit=100)
        effects.apply_effect_by_id(enemy, "blocking_defence")
        own, theirs = (
            [_add_periodic_test_entity(player, kind, name=kind.title(), entity_type=kind)
             for kind in ("pet", "summon", "totem")]
            for player in (owner, enemy)
        )
        actions = ("basic_attack", _DEF_PASS)
        with _fixed_vial_roll(1, calls := []):
            submit_turn(match, *(actions[::-1] if reverse else actions))
        assert not calls
        assert all(pet.hp == 32 for pet in theirs) and all(pet.hp == 50 for pet in own)
        assert enemy.res.hp == enemy.res.hp_max - 18 and owner.res.hp == owner.res.hp_max
        assert match.combat_totals[owner.sid]["damage"] == 4 * 18
        assert match.combat_totals[enemy.sid]["damage"] == 0
        hits = [line for line in match.log if "Chaos Bane hits" in line]
        assert len(hits) == 4 and all(participant_ref(enemy.sid) in line for line in hits), hits
    return True


def scenario_chaos_bane_blink_like_avoidance() -> bool:
    for class_id, dodge, reason in (
        ("warlock", "teleport", "returned to their dark ward"),
        ("warlock", "demonic_gateway", "fled through the portal"),
        ("mage", "blink", "blinks away"),
        ("hunter", "disengage", "leaps away"),
    ):
        for reverse in (False, True):
            args = (class_id, "warrior", None, _SHADOWMOURNE) if reverse else ("warrior", class_id)
            match, a, b = _fifth_turn(*args)
            owner, dodger = (b, a) if reverse else (a, b)
            if dodge == "teleport":
                for _ in range(5):
                    submit_turn(match, _DEF_PASS, _DEF_PASS)
                effects.apply_effect_by_id(dodger, "demonic_circle")
            pet = _add_periodic_test_entity(dodger, "imp")
            before = dodger.res.hp
            total = match.combat_totals[owner.sid]["damage"]
            owner.res.rage = 100
            actions = ("overpower", dodge)
            submit_turn(match, *(actions[::-1] if reverse else actions))
            assert dodger.res.hp == before and pet.hp == 32
            assert match.combat_totals[owner.sid]["damage"] - total == 18
            assert effects.get_effect(owner, "soul_harvest")["stacks"] == 1
            for viewer in (owner, dodger):
                snap = SOCKETS.snapshot_for(match, viewer.sid)
                label = CLASSES[class_id]["name"] + ("(you)" if viewer == dodger else "")
                index = snap["log"].index(f"{label} {reason} — Miss.")
                assert "unleashes Chaos Bane!" in snap["log"][-3]
                assert index == len(snap["log"]) - 2
                assert index not in snap["log_damage"] and index not in snap.get("log_resources", {})

    # A wielder who dodges the enemy's pulse still sends out their own.
    match, mage, warrior = _fifth_turn("mage", "warrior", _SHADOWMOURNE, _SHADOWMOURNE)
    submit_turn(match, "blink", _DEF_PASS)
    assert mage.res.hp == mage.res.hp_max and warrior.res.hp == warrior.res.hp_max - 10
    assert match.combat_totals[mage.sid]["damage"] == 10
    assert match.combat_totals[warrior.sid]["damage"] == 0
    return True


def scenario_chaos_bane_protection_and_mindgames() -> bool:
    match, owner, enemy = _fifth_turn()
    enemy.stats.update(shadow_resist=5, magic_resist=3)
    expected = effects.resolve_incoming_damage(18, enemy, "magical", subschool="shadow")
    assert 5 < expected < effects.resolve_incoming_damage(18, enemy, "magical", subschool="fire")
    effects.add_absorb(enemy, 5, source_name="Barrier", effect_id="barrier")
    submit_turn(match, _DEF_PASS, _DEF_PASS)
    assert owner.res.hp == owner.res.hp_max and enemy.res.hp == enemy.res.hp_max - expected + 5
    assert match.combat_totals[owner.sid]["damage"] == expected - 5
    snap = SOCKETS.snapshot_for(match, owner.sid)
    (start, end, _), = snap["log_damage"][len(snap["log"]) - 1]
    assert snap["log"][-1][start:end] == f"{expected} Shadow"
    assert snap["log"][-1][end:] == " damage. (5 absorbed by Barrier)"

    # Immunity protects the enemy champion, and never their pets.
    match, owner, enemy = _fifth_turn()
    effects.apply_effect_by_id(enemy, "divine_shield")
    pet = _add_periodic_test_entity(enemy, "imp")
    submit_turn(match, _DEF_PASS, _DEF_PASS)
    assert enemy.res.hp == enemy.res.hp_max and pet.hp == 32
    assert match.combat_totals[owner.sid]["damage"] == 18
    assert SOCKETS.snapshot_for(match, enemy.sid)["log"][-2] == "Chaos Bane cannot harm Mage(you); the target is immune."

    match, owner, caster = _fifth_turn("warrior", "priest")
    effects.apply_effect_by_id(owner, "mindgames", overrides={"source_sid": caster.sid})
    for player in (owner, caster):
        player.res.hp -= 20
        effects.add_absorb(player, 4, source_name="Barrier", effect_id="barrier")
        _add_periodic_test_entity(player, "imp", hp=50).hp = 30
    submit_turn(match, _DEF_PASS, _DEF_PASS)
    # Mindgames turns it into healing for the same targets, so the wielder's side gets none.
    for player, healed in ((owner, 0), (caster, 18)):
        assert player.res.hp == player.res.hp_max - 20 + healed and effects.absorb_total(player) == 4
        assert player.pets["imp"].hp == 30 + healed
    assert match.combat_totals[owner.sid]["damage"] == 0
    assert match.combat_totals[caster.sid]["healing"] == 36
    return True


def scenario_chaos_bane_commit_and_lethals() -> bool:
    # Both Focus Charms are active at commitment. The first explosion takes
    # the second wielder below 70%, whose own must still hit for 19.
    gear = {**_SHADOWMOURNE, "trinket": "focus_charm"}
    match, a, b = _fifth_turn("warrior", "warrior", gear, gear)
    a.res.hp = b.res.hp = 80
    submit_turn(match, _DEF_PASS, _DEF_PASS)
    assert a.res.hp == b.res.hp == 61 < 0.7 * b.res.hp_max
    assert all(t["damage"] == 19 for t in match.combat_totals.values())

    for reverse in (False, True):
        first, second = (_SHADOWMOURNE, None) if reverse else (None, _SHADOWMOURNE)
        match, a, b = _fifth_turn("warrior", "warrior", first, second)
        owner, attacker = (a, b) if reverse else (b, a)
        owner.res.hp, attacker.res.hp = 1, 18
        attack = {"ability_id": "basic_attack"}
        resolver.submit_action(match, owner.sid, {"ability_id": _DEF_PASS})
        resolver.submit_action(match, attacker.sid, attack)
        assert resolver.resolve_turn(match)
        assert match.phase == "ended" and match.winner is None
        assert owner.res.hp <= 0 and attacker.res.hp == 0
        assert not effects.has_effect(owner, "soul_harvest")
        assert match.combat_totals[owner.sid]["damage"] == 18

        # The wielder outlives their own explosion, however little HP they have left.
        match, a, b = _fifth_turn("warrior", "warrior", first, second)
        owner, enemy = (a, b) if reverse else (b, a)
        owner.res.hp, enemy.res.hp = 1, 18
        match.submitted = {sid: {"ability_id": _DEF_PASS} for sid in match.players}
        assert resolver.resolve_turn(match)
        assert match.phase == "ended" and match.winner == owner.sid and owner.res.hp == 1

    # The first explosion fells the second wielder, whose own still goes off.
    match, a, b = _fifth_turn("warrior", "warrior", _SHADOWMOURNE, _SHADOWMOURNE)
    a.res.hp = b.res.hp = 18
    match.submitted = {sid: {"ability_id": _DEF_PASS} for sid in match.players}
    assert resolver.resolve_turn(match)
    assert match.phase == "ended" and match.winner is None
    assert sum("unleashes Chaos Bane!" in line for line in match.log) == 2
    assert all(t["damage"] == 18 for t in match.combat_totals.values())
    return True


def scenario_chaos_bane_shield_checkpoint() -> bool:
    match, owner, paladin = _fifth_turn("warrior", "paladin")
    effects.apply_effect_by_id(paladin, "shield_of_vengeance", overrides={"duration": 2, "absorbed": 10})
    effects.add_absorb(paladin, 5, source_name="Shield of Vengeance", effect_id="shield_of_vengeance")
    owner.res.hp, paladin.res.hp = 15, 13
    submit_turn(match, _DEF_PASS, _DEF_PASS)
    assert owner.res.hp == paladin.res.hp == 0 and match.winner is None
    assert match.phase == "ended" and not effects.has_effect(owner, "soul_harvest")
    assert match.log.index("Shield of Vengeance explodes!") > max(
        i for i, line in enumerate(match.log) if "Chaos Bane hits" in line
    )
    assert match.combat_totals[owner.sid]["damage"] == 13
    assert match.combat_totals[paladin.sid]["damage"] == 15
    return True


def scenario_vial_of_shadows_item_data_docs_and_ui() -> bool:
    item = ITEMS["vial_of_shadows"]
    passive = item["passive"]
    assert item.get("item_id") == "vial_of_shadows"
    assert item.get("name") == "Vial of Shadows"
    assert item.get("slot") == "trinket"
    assert item.get("color") == "#a335ee"
    assert item.get("mods") == {}
    assert "active" not in item and "classes" not in item
    assert passive == {
        "type": "periodic_global_damage",
        "trigger": "periodic_end_of_turn",
        "interval": 5,
        "first_trigger_turn": 5,
        "school": "magical",
        "subschool": "shadow",
        "scaling": {
            "stats": ["atk", "int"],
            "multiplier": 0.3,
            "rounding": "floor",
        },
        "dice": "d6",
        "target_mode": "all_players_and_pets",
        "activation_text": "erupts in a burst of darkness!",
    }, "Vial production metadata must remain the complete data-driven mechanic"

    match = make_match(
        "warrior",
        "mage",
        p1_items={"trinket": "vial_of_shadows"},
        seed=9501,
    )
    owner = match.state[match.players[0]]
    panel = effects.build_effect_panel_payload(owner)
    assert all(not entries for entries in panel.values()), \
        "The internal periodic item passive must not create a visible effect-panel row"
    vial_effects = [
        effect
        for effect in owner.effects
        if effect.get("source_item_id") == "vial_of_shadows"
    ]
    assert len(vial_effects) == 1 and vial_effects[0].get("type") == "item_passive"
    assert not any(effect.get("duration") == 5 for effect in vial_effects), \
        "Vial scheduling must not be represented by a five-turn countdown effect"

    duel_html = _detect_duel_html_path().read_text(encoding="utf-8")
    required_docs = (
        "Vial of Shadows",
        "/item trinket vial_of_shadows",
        'nameColor: "#a335ee"',
        "Every 5 turns, starting on turn 5",
        "30% of the sum of your Attack and Intellect, rounded down, plus d6",
        "Shadow damage",
        "both players and all living pets, summons, and totems",
        "including you and your own entities",
    )
    for text in required_docs:
        assert text in duel_html, f"Vial documentation is missing: {text}"
    assert "Attack + 30% Intellect" not in duel_html
    assert "(Attack + Intellect) + 0.3" not in duel_html
    assert '"Vial of Shadows": {' in duel_html and 'meta: "Trinket — Epic"' in duel_html
    purple_items_match = re.search(
        r"const purpleItems = \[(.*?)\];",
        duel_html,
        flags=re.DOTALL,
    )
    assert purple_items_match is not None, "duel.html must retain the purpleItems array"
    purple_items_block = purple_items_match.group(1)
    assert purple_items_block.count('"Vial of Shadows"') == 1, \
        "Vial of Shadows must appear exactly once inside purpleItems"
    return True


def scenario_vial_of_shadows_schedule_boundaries_and_rng() -> bool:
    match = make_match(
        "priest",
        "warrior",
        p1_items={"trinket": "vial_of_shadows"},
        seed=9502,
    )
    owner_sid = match.players[0]
    activation_line = (
        f"{participant_ref(owner_sid)}'s Vial of Shadows erupts in a burst of darkness!"
    )
    roll_calls: list[str] = []
    with _fixed_vial_roll(1, roll_calls):
        for global_turn in range(1, 11):
            submit_turn(match, _DEF_PASS, _DEF_PASS)
            trigger_count = match.log.count(activation_line)
            expected_count = 0 if global_turn < 5 else 1 if global_turn < 10 else 2
            assert trigger_count == expected_count, \
                f"Vial scheduled incorrectly on global turn {global_turn}"
            assert len(roll_calls) == expected_count, \
                f"Vial consumed RNG on an ineligible global turn {global_turn}"

    assert roll_calls == ["d6", "d6"], \
        "Turns 5 and 10 must each consume exactly one Vial d6"
    assert not any(
        line.endswith("triggers Vial of Shadows.") for line in match.log
    ), "The retired generic Vial activation line must not reappear"
    turn_5_index = match.log.index("Turn 5")
    turn_6_index = match.log.index("Turn 6")
    turn_10_index = match.log.index("Turn 10")
    trigger_indices = [
        index
        for index, line in enumerate(match.log)
        if line == activation_line
    ]
    assert turn_5_index < trigger_indices[0] < turn_6_index
    assert turn_10_index < trigger_indices[1]
    hit_indices = [
        index
        for index, line in enumerate(match.log)
        if line.startswith("Vial of Shadows hits ")
    ]
    assert hit_indices, "Each activation must still emit its per-target hit lines"
    assert trigger_indices[0] < hit_indices[0], \
        "The activation line must precede every Vial target-hit line"
    assert all(
        any(trigger_index < hit_index for trigger_index in trigger_indices)
        for hit_index in hit_indices
    ), "Every Vial hit line must follow an activation line"

    # A periodic global-damage item that owns no activation flavor text must
    # keep the generic handler-owned wording.
    plain_passive = {
        key: value
        for key, value in ITEMS["vial_of_shadows"]["passive"].items()
        if key != "activation_text"
    }
    plain_item = {
        "item_id": "test_plain_global_damage_trinket",
        "name": "Plain Global Trinket",
        "slot": "trinket",
        "color": "#a335ee",
        "mods": {},
        "passive": copy.deepcopy(plain_passive),
    }
    with _temporary_periodic_content(
        {"test_plain_global_damage_trinket": plain_item},
        {},
    ):
        plain_match = make_match(
            "priest",
            "warrior",
            p1_items={"trinket": "test_plain_global_damage_trinket"},
            seed=9502,
        )
        plain_owner_sid = plain_match.players[0]
        plain_match.turn = 4
        with _fixed_vial_roll(1, []):
            submit_turn(plain_match, _DEF_PASS, _DEF_PASS)
        assert (
            f"{participant_ref(plain_owner_sid)} triggers Plain Global Trinket."
            in plain_match.log
        ), "An item without activation_text must keep the generic activation line"
    return True


def scenario_vial_of_shadows_formula_live_stats_and_target_snapshot() -> bool:
    match = make_match(
        "warrior",
        "mage",
        p1_items={"trinket": "vial_of_shadows"},
        seed=9503,
    )
    owner_sid, enemy_sid = match.players
    owner = match.state[owner_sid]
    enemy = match.state[enemy_sid]
    owner.stats["atk"] = 13
    owner.stats["int"] = 57
    enemy.res.hp = -3

    _add_periodic_test_entity(owner, "b_entity", name="Imp")
    _add_periodic_test_entity(owner, "a_entity", name="Imp")
    _add_periodic_test_entity(owner, "dead_entity", name="Dead Imp", hp=0)
    _add_periodic_test_entity(enemy, "c_entity", name="Totem", entity_type="totem")

    captured: list[dict[str, Any]] = []
    roll_calls: list[str] = []
    match.turn = 4
    with _fixed_vial_roll(1, roll_calls):
        activations = periodic_items.resolve_periodic_item_stage(
            match=match,
            rng=random.Random(9503),
            turn_context=None,
            apply_damage=_capture_damage_calls(captured),
        )

    assert len(activations) == 1
    assert roll_calls == ["d6"], \
        "One activation with multiple targets must roll only one d6"
    assert all(call["incoming"] == 22 for call in captured), \
        "Vial base damage must be int((13 + 57) * 0.3) + 1 == 22 for every target"
    target_order = [
        call["target"].sid
        if hasattr(call["target"], "res")
        else call["target"].id
        for call in captured
    ]
    assert target_order == [
        owner_sid,
        "a_entity",
        "b_entity",
        enemy_sid,
        "c_entity",
    ], "Targets must use player order, then living entity ID order per player"
    assert "dead_entity" not in target_order, \
        "An entity already at zero HP must be excluded from the activation snapshot"
    assert enemy_sid in target_order, \
        "A player at negative HP must still be included before final winner evaluation"

    for call in captured:
        kwargs = call["kwargs"]
        assert kwargs.get("mindgames_flip_damage") is False
        assert kwargs.get("allow_redirect") is False
        assert kwargs.get("school") == "magical"
        assert kwargs.get("subschool") == "shadow"
        assert kwargs.get("source_kind") == damage_types.DAMAGE_SOURCE_PERIODIC_ITEM
        assert kwargs.get("damage_instances") == [22]
        is_player = hasattr(call["target"], "res")
        assert kwargs.get("resolve_player_mitigation") is is_player
        assert kwargs.get("resolve_non_player_mitigation") is (not is_player)

    target_logs = [
        line
        for line in match.log
        if line.startswith("Vial of Shadows hits ")
    ]
    assert "(a_entity)" in target_logs[1] and "(b_entity)" in target_logs[2], \
        "Same-name entity logs must include stable IDs"
    assert match.combat_totals[owner_sid]["damage"] == 110, \
        "Captured actual HP damage must be credited once to the Vial owner"

    live_match = make_match(
        "warrior",
        "mage",
        p1_items={"trinket": "vial_of_shadows"},
        seed=9504,
    )
    live_owner = live_match.state[live_match.players[0]]
    live_owner.stats["atk"] = 11
    live_owner.stats["int"] = 10
    live_owner.effects.append(
        {
            "id": "test_vial_live_attack",
            "type": "stat_mods",
            "mods": {"atk": 9},
            "duration": 2,
        }
    )
    live_captured: list[dict[str, Any]] = []
    live_roll_calls: list[str] = []
    live_match.turn = 4
    with _fixed_vial_roll(4, live_roll_calls):
        periodic_items.resolve_periodic_item_stage(
            match=live_match,
            rng=random.Random(9504),
            turn_context=None,
            apply_damage=_capture_damage_calls(live_captured),
        )
    assert live_roll_calls == ["d6"]
    assert all(call["incoming"] == 13 for call in live_captured), \
        "Vial must use live modified Attack: int((20 + 10) * 0.3) + 4 == 13"
    return True


def scenario_vial_of_shadows_outgoing_modifier_snapshot() -> bool:
    base_raw_damage = 22

    def run_case(
        *,
        seed: int,
        snapshot_mode: str | None,
        include_challenger: bool,
        include_avenging_wrath: bool,
        live_mode: str | None = None,
        mutate_after_first_packet: bool = False,
    ) -> tuple[int, float, float, list[dict[str, Any]]]:
        p1_items = {"trinket": "vial_of_shadows"}
        if include_challenger:
            p1_items["armor"] = "challengers_chestplate"
        match = make_match(
            "warrior",
            "mage",
            p1_items=p1_items,
            seed=seed,
        )
        owner_sid = match.players[0]
        owner = match.state[owner_sid]
        owner.stats["atk"] = 13
        owner.stats["int"] = 57
        if include_challenger:
            current_mode = live_mode if live_mode is not None else snapshot_mode
            owner.res.rage = owner.res.rage_max if current_mode == "might" else 0
        if include_avenging_wrath:
            effects.apply_effect_by_id(
                owner,
                "avenging_wrath",
                overrides={"duration": 4},
            )

        passive_multiplier = effects.damage_multiplier_from_passives(
            owner,
            challenger_mode=snapshot_mode,
        )
        effect_multiplier = effects.outgoing_damage_multiplier(owner)
        expected_outgoing = base_raw_damage
        if passive_multiplier != 1.0:
            expected_outgoing = int(expected_outgoing * passive_multiplier)
        if effect_multiplier != 1.0:
            expected_outgoing = int(expected_outgoing * effect_multiplier)

        captured: list[dict[str, Any]] = []
        capture_damage = _capture_damage_calls(captured)

        def capture_and_mutate(*args: Any, **kwargs: Any) -> dict[str, Any]:
            result = capture_damage(*args, **kwargs)
            if mutate_after_first_packet and len(captured) == 1:
                owner.res.rage = 0
                effects.remove_effect(owner, "avenging_wrath")
            return result

        match.turn = 4
        roll_calls: list[str] = []
        turn_context = SimpleNamespace(
            challenger_mode_by_sid={owner_sid: snapshot_mode},
        )
        with _fixed_vial_roll(1, roll_calls):
            periodic_items.resolve_periodic_item_stage(
                match=match,
                rng=random.Random(seed),
                turn_context=turn_context,
                apply_damage=capture_and_mutate,
            )

        assert roll_calls == ["d6"]
        assert len(captured) == 2, "The baseline outgoing test must hit both players"
        assert all(call["incoming"] == expected_outgoing for call in captured)
        assert all(
            call["kwargs"].get("damage_instances") == [expected_outgoing]
            for call in captured
        ), "damage_instances must carry the outgoing-adjusted raw packet"
        return expected_outgoing, passive_multiplier, effect_multiplier, captured

    might_damage, might_passive, might_effect, _ = run_case(
        seed=9512,
        snapshot_mode="might",
        include_challenger=True,
        include_avenging_wrath=False,
    )
    assert might_effect == 1.0
    assert might_damage == int(base_raw_damage * might_passive) == 24, \
        "Challenger Might must raise the Vial pre-mitigation packet to 24"

    wrath_damage, wrath_passive, wrath_effect, _ = run_case(
        seed=9513,
        snapshot_mode="wrath",
        include_challenger=True,
        include_avenging_wrath=False,
    )
    assert wrath_effect == 1.0
    assert wrath_damage == int(base_raw_damage * wrath_passive) == 19
    assert wrath_damage < base_raw_damage, \
        "Challenger Wrath must lower the Vial pre-mitigation packet"

    avenging_damage, avenging_passive, avenging_effect, _ = run_case(
        seed=9514,
        snapshot_mode=None,
        include_challenger=False,
        include_avenging_wrath=True,
    )
    assert avenging_passive == 1.0
    assert avenging_damage == int(base_raw_damage * avenging_effect) == 26, \
        "Avenging Wrath must raise the Vial pre-mitigation packet to 26"

    combined_damage, combined_passive, combined_effect, combined_calls = run_case(
        seed=9515,
        snapshot_mode="might",
        include_challenger=True,
        include_avenging_wrath=True,
        mutate_after_first_packet=True,
    )
    expected_combined = int(
        int(base_raw_damage * combined_passive) * combined_effect
    )
    assert combined_damage == expected_combined == 28, \
        "Passive then effect multiplier ordering must produce 28 exactly once"
    assert [call["incoming"] for call in combined_calls] == [28, 28], \
        "Owner-state changes after the first packet must not change later packets"

    snapshot_damage, snapshot_passive, _, _ = run_case(
        seed=9516,
        snapshot_mode="might",
        include_challenger=True,
        include_avenging_wrath=False,
        live_mode="wrath",
    )
    assert snapshot_damage == int(base_raw_damage * snapshot_passive) == 24, \
        "The turn-context Might snapshot must take precedence over live Wrath state"
    return True


def scenario_vial_of_shadows_shared_mitigation_absorbs_immunity() -> bool:
    mitigation_match = make_match(
        "warrior",
        "mage",
        p1_items={"trinket": "vial_of_shadows"},
        p2_items={"armor": "challengers_chestplate"},
        seed=9505,
    )
    owner_sid, target_sid = mitigation_match.players
    owner = mitigation_match.state[owner_sid]
    target = mitigation_match.state[target_sid]
    owner.stats["atk"] = 11
    owner.stats["int"] = 10
    target.stats["def"] = 5
    target.stats["magic_resist"] = 7
    target.stats["shadow_resist"] = 3
    target.effects.append(
        {
            "id": "test_vial_incoming_reduction",
            "type": "mitigation",
            "value": 0.25,
            "duration": 2,
        }
    )
    raw_damage = 10
    expected_target_damage = effects.resolve_incoming_damage(
        raw_damage,
        target,
        "magical",
        subschool="shadow",
    )
    target_hp_before = target.res.hp
    mitigation_match.turn = 4
    mitigation_rolls: list[str] = []
    with _fixed_vial_roll(4, mitigation_rolls):
        submit_turn(mitigation_match, _DEF_PASS, _DEF_PASS)
    assert target_hp_before - target.res.hp == expected_target_damage, \
        "Vial must use Defense, Magic Resistance, Shadow Resistance, incoming reduction, and Challenger mitigation"

    absorb_match = make_match(
        "warrior",
        "mage",
        p1_items={"trinket": "vial_of_shadows"},
        seed=9506,
    )
    absorb_owner_sid, absorb_target_sid = absorb_match.players
    absorb_owner = absorb_match.state[absorb_owner_sid]
    absorb_target = absorb_match.state[absorb_target_sid]
    absorb_owner.stats["atk"] = 11
    absorb_owner.stats["int"] = 10
    owner_damage = effects.resolve_incoming_damage(
        raw_damage,
        absorb_owner,
        "magical",
        subschool="shadow",
    )
    target_damage = effects.resolve_incoming_damage(
        raw_damage,
        absorb_target,
        "magical",
        subschool="shadow",
    )
    absorb_amount = max(1, target_damage - 1)
    effects.add_absorb(
        absorb_target,
        absorb_amount,
        source_name="Power Word: Shield",
        effect_id="power_word_shield",
    )
    absorb_target_hp_before = absorb_target.res.hp
    absorb_match.turn = 4
    absorb_rolls: list[str] = []
    with _fixed_vial_roll(4, absorb_rolls):
        submit_turn(absorb_match, _DEF_PASS, _DEF_PASS)
    assert absorb_target_hp_before - absorb_target.res.hp == target_damage - absorb_amount
    assert absorb_match.combat_totals[absorb_owner_sid]["damage"] == (
        owner_damage + target_damage - absorb_amount
    ), "Absorbed Vial damage must not count as actual damage done"
    absorb_log = next(
        line
        for line in absorb_match.log
        if line.startswith(f"Vial of Shadows hits {participant_ref(absorb_target_sid)}")
    )
    assert f"{absorb_amount} absorbed by Power Word: Shield" in absorb_log

    for effect_id, seed in (("cloak_of_shadows", 9507), ("divine_shield", 9508)):
        immune_match = make_match(
            "warrior",
            "mage",
            p1_items={"trinket": "vial_of_shadows"},
            seed=seed,
        )
        immune_owner_sid, immune_target_sid = immune_match.players
        immune_owner = immune_match.state[immune_owner_sid]
        immune_target = immune_match.state[immune_target_sid]
        immune_owner.stats["atk"] = 11
        immune_owner.stats["int"] = 10
        self_damage = effects.resolve_incoming_damage(
            raw_damage,
            immune_owner,
            "magical",
            subschool="shadow",
        )
        effects.apply_effect_by_id(
            immune_target,
            effect_id,
            overrides={"duration": 2},
        )
        immune_hp_before = immune_target.res.hp
        immune_match.turn = 4
        immune_rolls: list[str] = []
        with _fixed_vial_roll(4, immune_rolls):
            submit_turn(immune_match, _DEF_PASS, _DEF_PASS)
        assert immune_target.res.hp == immune_hp_before, \
            f"{effect_id} must prevent Vial damage"
        assert immune_match.combat_totals[immune_owner_sid]["damage"] == self_damage, \
            f"{effect_id} must contribute zero Vial damage credit"
        immune_lines = [
            line
            for line in immune_match.log
            if "immune" in line.lower() and participant_ref(immune_target_sid) in line
        ]
        assert len(immune_lines) == 1, \
            f"{effect_id} must produce exactly one concise immunity result log"
    return True


def scenario_vial_of_shadows_mindgames_converts_all_entities() -> bool:
    match = make_match(
        "warrior",
        "mage",
        p1_items={"trinket": "vial_of_shadows"},
        seed=9509,
    )
    owner_sid, caster_sid = match.players
    owner = match.state[owner_sid]
    caster = match.state[caster_sid]
    owner.stats.update(
        {"atk": 11, "int": 10, "def": 0, "magic_resist": 0, "shadow_resist": 0}
    )
    caster.stats.update({"def": 0, "magic_resist": 0, "shadow_resist": 0})
    owner.res.hp = owner.res.hp_max - 30
    caster.res.hp = caster.res.hp_max - 4
    owner_pet = _add_periodic_test_entity(
        owner,
        "owner_pet",
        hp=20,
        stats={"def": 0, "magic_resist": 0, "shadow_resist": 0},
    )
    owner_pet.hp_max = 50
    enemy_pet = _add_periodic_test_entity(
        caster,
        "enemy_pet",
        hp=20,
        stats={"def": 0, "magic_resist": 0, "shadow_resist": 0},
    )
    enemy_pet.hp_max = 50
    immune_pet = _add_periodic_test_entity(
        caster,
        "immune_pet",
        hp=20,
        stats={"def": 0, "magic_resist": 0, "shadow_resist": 0},
    )
    immune_pet.hp_max = 50
    effects.apply_effect_by_id(
        immune_pet,
        "divine_shield",
        overrides={"duration": 2},
    )
    effects.add_absorb(
        owner,
        7,
        source_name="Owner Shield",
        effect_id="owner_test_shield",
    )
    effects.add_absorb(
        caster,
        9,
        source_name="Caster Shield",
        effect_id="caster_test_shield",
    )
    owner_absorb_before = effects.absorb_total(owner)
    caster_absorb_before = effects.absorb_total(caster)
    effects.apply_effect_by_id(
        owner,
        "mindgames",
        overrides={"duration": 2, "source_sid": caster_sid},
    )
    targets = (owner, owner_pet, caster, enemy_pet, immune_pet)
    hp_before = {
        id(entity): entity.res.hp if hasattr(entity, "res") else entity.hp
        for entity in targets
    }
    log_start = len(match.log)
    match.turn = 4
    roll_calls: list[str] = []

    with _fixed_vial_roll(4, roll_calls):
        submit_turn(match, _DEF_PASS, _DEF_PASS)

    actual_gains = {
        id(entity): (
            entity.res.hp if hasattr(entity, "res") else entity.hp
        ) - hp_before[id(entity)]
        for entity in targets
    }
    assert actual_gains[id(owner)] == 10, \
        "The owner's eligible Vial self-packet must convert under the explicit flag"
    assert actual_gains[id(owner_pet)] == 10, \
        "The owner's pet packet must convert independently"
    assert actual_gains[id(caster)] == 4, \
        "The enemy champion conversion must cap at its own maximum HP"
    assert actual_gains[id(enemy_pet)] == 10, \
        "The enemy pet packet must convert independently"
    assert actual_gains[id(immune_pet)] == 0, \
        "An immune entity must receive neither damage nor converted healing"
    assert effects.absorb_total(owner) == owner_absorb_before
    assert effects.absorb_total(caster) == caster_absorb_before, \
        "Converted periodic packets must preserve player absorbs"
    assert match.combat_totals[owner_sid]["damage"] == 0, \
        "All converted periodic packets must credit zero item-owner damage"
    assert match.combat_totals[caster_sid]["healing"] == 34, \
        "The Mindgames caster must receive the sum of actual all-entity healing"
    assert match.combat_totals[caster_sid]["overhealing"] == 6, \
        "The capped enemy-champion conversion must credit caster overhealing"

    turn_lines = [damage_text(line)[0] for line in match.log[log_start:]]
    result_lines = [
        line
        for line in turn_lines
        if line.startswith("Vial of Shadows hits ")
        or line.startswith("Vial of Shadows cannot harm ")
    ]
    expected_labels = [
        participant_ref(owner_sid),
        f"{participant_ref(owner_sid)}'s Imp (owner_pet)",
        participant_ref(caster_sid),
        f"{participant_ref(caster_sid)}'s Imp (enemy_pet)",
        f"{participant_ref(caster_sid)}'s Imp (immune_pet)",
    ]
    assert len(result_lines) == len(expected_labels)
    assert all(
        label in line
        for label, line in zip(expected_labels, result_lines)
    ), "Vial result logs must preserve player order and sorted entity order"
    flip_lines = [line for line in result_lines if "Mindgames flips" in line]
    assert len(flip_lines) == 4, \
        "Every non-immune player and pet packet must append the canonical suffix"
    assert all(
        "Mindgames flips 10 Shadow damage into healing" in line
        for line in flip_lines
    )
    assert any(
        f"{participant_ref(caster_sid)} restores 4 HP." in line
        for line in flip_lines
    ), "The capped champion log must show the actual amount restored"
    assert not any(
        "immune_pet" in line and "Mindgames flips" in line
        for line in result_lines
    )
    assert roll_calls == ["d6"], \
        "One all-entity activation must preserve its single deterministic formula roll"
    return True


def scenario_vial_of_shadows_ignores_miss_and_redirect() -> bool:
    match = make_match(
        "warrior",
        "rogue",
        p1_items={"trinket": "vial_of_shadows"},
        seed=9509,
    )
    owner_sid, target_sid = match.players
    owner = match.state[owner_sid]
    target = match.state[target_sid]
    owner.stats["atk"] = 11
    owner.stats["int"] = 10
    owner.stats["acc"] = -999
    target.stats["eva"] = 999
    redirect_pet = _add_periodic_test_entity(
        target,
        "redirect_pet",
        name="Barrens Boar",
        entity_type="pet",
    )
    effects.apply_effect_by_id(target, "blink", overrides={"duration": 2})
    effects.apply_effect_by_id(target, "evasion", overrides={"duration": 2})
    effects.apply_effect_by_id(
        target,
        "blocking_defence",
        overrides={
            "duration": 2,
            "redirect_to_pet_id": redirect_pet.id,
        },
    )

    raw_damage = 10
    expected_owner_damage = effects.resolve_incoming_damage(
        raw_damage,
        owner,
        "magical",
        subschool="shadow",
    )
    expected_target_damage = effects.resolve_incoming_damage(
        raw_damage,
        target,
        "magical",
        subschool="shadow",
    )
    expected_pet_damage = effects.resolve_incoming_damage(
        raw_damage,
        redirect_pet,
        "magical",
        subschool="shadow",
    )
    owner_hp_before = owner.res.hp
    target_hp_before = target.res.hp
    pet_hp_before = redirect_pet.hp
    match.turn = 4
    roll_calls: list[str] = []
    with _fixed_vial_roll(4, roll_calls):
        submit_turn(match, _DEF_PASS, _DEF_PASS)

    assert owner_hp_before - owner.res.hp == expected_owner_damage, \
        "Vial self-damage must remain normal without Mindgames"
    assert target_hp_before - target.res.hp == expected_target_damage, \
        "Accuracy, Evasion, stealth, and blink-like avoidance must not stop Vial"
    assert pet_hp_before - redirect_pet.hp == expected_pet_damage, \
        "The redirect pet must receive only its own global packet"
    assert match.combat_totals[owner_sid]["damage"] == (
        expected_owner_damage + expected_target_damage + expected_pet_damage
    )
    assert match.combat_totals[owner_sid]["healing"] == 0
    assert match.combat_totals[target_sid]["healing"] == 0
    assert not any("Mindgames flips" in line for line in match.log)
    return True


def scenario_vial_of_shadows_combat_totals_all_entities() -> bool:
    match = make_match(
        "warrior",
        "mage",
        p1_items={"trinket": "vial_of_shadows"},
        seed=9510,
    )
    owner_sid, target_sid = match.players
    owner = match.state[owner_sid]
    target = match.state[target_sid]
    owner.stats["atk"] = 11
    owner.stats["int"] = 10
    owner_pet = _add_periodic_test_entity(owner, "owner_pet", name="Imp")
    owner_summon = _add_periodic_test_entity(
        owner,
        "owner_summon",
        name="Imp",
        entity_type="summon",
    )
    target_totem = _add_periodic_test_entity(
        target,
        "target_totem",
        name="Mana Tide Totem",
        entity_type="totem",
    )
    targets = (owner, owner_pet, owner_summon, target, target_totem)
    hp_before = {
        id(entity): entity.res.hp if hasattr(entity, "res") else entity.hp
        for entity in targets
    }
    raw_damage = 10
    expected_damage = {
        id(entity): effects.resolve_incoming_damage(
            raw_damage,
            entity,
            "magical",
            subschool="shadow",
        )
        for entity in targets
    }

    match.turn = 4
    roll_calls: list[str] = []
    with _fixed_vial_roll(4, roll_calls):
        submit_turn(match, _DEF_PASS, _DEF_PASS)

    actual_damage = {
        id(entity): hp_before[id(entity)] - (
            entity.res.hp if hasattr(entity, "res") else entity.hp
        )
        for entity in targets
    }
    assert actual_damage == expected_damage, \
        "Every player, pet, summon, and totem must receive one independently mitigated packet"
    assert match.combat_totals[owner_sid]["damage"] == sum(expected_damage.values()), \
        "The Vial owner must receive exactly the sum of actual all-entity HP damage"
    assert match.combat_totals[target_sid]["damage"] == 0, \
        "No target may receive credit for the Vial owner's damage"
    entity_hit_logs = [
        line
        for line in match.log
        if line.startswith("Vial of Shadows hits ")
    ]
    assert len(entity_hit_logs) == len(targets), \
        "Every eligible entity must have exactly one resolved target log"
    assert sum("(owner_pet)" in line for line in entity_hit_logs) == 1
    assert sum("(owner_summon)" in line for line in entity_hit_logs) == 1
    assert sum("(target_totem)" in line for line in entity_hit_logs) == 1
    return True


def scenario_dual_vials_commit_and_preserve_double_ko() -> bool:
    match = make_match(
        "priest",
        "priest",
        p1_items={"trinket": "vial_of_shadows"},
        p2_items={"trinket": "vial_of_shadows"},
        seed=9511,
    )
    p1_sid, p2_sid = match.players
    p1 = match.state[p1_sid]
    p2 = match.state[p2_sid]
    raw_damage = int((p1.stats["atk"] + p1.stats["int"]) * 0.3) + 6
    lethal_damage = effects.resolve_incoming_damage(
        raw_damage,
        p1,
        "magical",
        subschool="shadow",
    )
    assert lethal_damage > 0
    p1.res.hp = lethal_damage
    p2.res.hp = lethal_damage
    match.turn = 4

    roll_calls: list[str] = []
    with _fixed_vial_roll(6, roll_calls):
        resolver.submit_action(match, p1_sid, {"ability_id": _DEF_PASS})
        resolver.submit_action(match, p2_sid, {"ability_id": _DEF_PASS})
        resolver.resolve_turn(match)

    activation_lines = [
        line
        for line in match.log
        if line.endswith("Vial of Shadows erupts in a burst of darkness!")
    ]
    assert activation_lines == [
        f"{participant_ref(p1_sid)}'s Vial of Shadows erupts in a burst of darkness!",
        f"{participant_ref(p2_sid)}'s Vial of Shadows erupts in a burst of darkness!",
    ], "Both committed Vials must execute in canonical player order"
    assert roll_calls == ["d6", "d6"], \
        "Two committed Vials must consume exactly two d6 rolls"
    assert p1.res.hp == -lethal_damage and p2.res.hp == -lethal_damage, \
        "The second Vial must still hit both already non-positive players"
    assert match.combat_totals[p1_sid]["damage"] == lethal_damage * 2
    assert match.combat_totals[p2_sid]["damage"] == lethal_damage * 2
    assert match.turn == 5
    assert match.phase == "ended" and match.winner is None
    assert "Double KO. No winner." in match.log
    assert match.log.index(activation_lines[1]) < match.log.index("Double KO. No winner."), \
        "Winner evaluation must occur only after the second committed activation"
    return True


def scenario_vial_triggers_final_shield_of_vengeance_checkpoint() -> bool:
    match = make_match(
        "warrior",
        "paladin",
        p1_items={"trinket": "vial_of_shadows"},
        seed=9517,
    )
    vial_sid, paladin_sid = match.players
    vial_owner = match.state[vial_sid]
    paladin = match.state[paladin_sid]
    vial_owner.stats["atk"] = 13
    vial_owner.stats["int"] = 57

    base_raw_damage = 22
    vial_self_damage = effects.resolve_incoming_damage(
        base_raw_damage,
        vial_owner,
        "magical",
        subschool="shadow",
    )
    vial_paladin_damage = effects.resolve_incoming_damage(
        base_raw_damage,
        paladin,
        "magical",
        subschool="shadow",
    )
    remaining_absorb = 5
    absorbed_before_periodic = 15
    explosion_damage = absorbed_before_periodic + remaining_absorb
    assert vial_paladin_damage - remaining_absorb > 5, \
        "The setup must deal enough post-absorb HP damage to break stealth"

    effects.apply_effect_by_id(
        paladin,
        "shield_of_vengeance",
        overrides={
            "duration": 2,
            "absorbed": absorbed_before_periodic,
        },
    )
    effects.add_absorb(
        paladin,
        remaining_absorb,
        source_name="Shield of Vengeance",
        effect_id="shield_of_vengeance",
    )
    effects.apply_effect_by_id(paladin, "stealth", overrides={"duration": 3})

    # Without the final checkpoint the Paladin would die to Vial while the
    # Vial owner remained alive on exactly the shield's explosion damage.
    vial_owner.res.hp = vial_self_damage + explosion_damage
    paladin.res.hp = vial_paladin_damage - remaining_absorb
    match.turn = 4

    roll_calls: list[str] = []
    with _fixed_vial_roll(1, roll_calls):
        submit_turn(match, _DEF_PASS, _DEF_PASS)

    assert roll_calls == ["d6"]
    assert vial_owner.res.hp == 0 and paladin.res.hp == 0, \
        "Post-periodic Shield damage must turn the one-sided Vial lethal into a double KO"
    assert match.phase == "ended" and match.winner is None
    assert "Double KO. No winner." in match.log
    assert match.log.count("Shield of Vengeance explodes!") == 1
    assert not effects.has_effect(paladin, "shield_of_vengeance")
    assert "shield_of_vengeance" not in paladin.res.absorbs
    assert match.combat_totals[vial_sid]["damage"] == (
        vial_self_damage + vial_paladin_damage - remaining_absorb
    ), "Vial totals must continue to use actual post-absorb HP damage"
    assert match.combat_totals[paladin_sid]["damage"] == explosion_damage, \
        "Shield totals must credit the actual HP damage dealt by the explosion"
    assert any(
        damage_text(line)[0] == f"Shield of Vengeance hits {participant_ref(vial_sid)} for {explosion_damage} Holy damage."
        for line in match.log
    ), "The final checkpoint must use the existing Shield damage path"

    vial_trigger_index = match.log.index(
        f"{participant_ref(vial_sid)}'s Vial of Shadows erupts in a burst of darkness!"
    )
    vial_hit_index = next(
        index
        for index, line in enumerate(match.log)
        if line.startswith(f"Vial of Shadows hits {participant_ref(paladin_sid)}")
    )
    stealth_break_index = match.log.index(
        f"{participant_ref(paladin_sid)} stealth broken by Vial of Shadows."
    )
    explosion_index = match.log.index("Shield of Vengeance explodes!")
    outcome_index = match.log.index("Double KO. No winner.")
    assert (
        vial_trigger_index
        < vial_hit_index
        < stealth_break_index
        < explosion_index
        < outcome_index
    ), "Periodic logs and reactions must resolve completely before the final outcome"

    already_exploded = make_match(
        "warrior",
        "paladin",
        p1_items={"trinket": "vial_of_shadows"},
        seed=9518,
    )
    early_vial_sid, early_paladin_sid = already_exploded.players
    early_vial_owner = already_exploded.state[early_vial_sid]
    early_paladin = already_exploded.state[early_paladin_sid]
    early_vial_owner.stats["atk"] = 13
    early_vial_owner.stats["int"] = 57
    effects.apply_effect_by_id(
        early_paladin,
        "shield_of_vengeance",
        overrides={"duration": 1, "absorbed": 10},
    )
    already_exploded.turn = 4
    early_roll_calls: list[str] = []
    with _fixed_vial_roll(1, early_roll_calls):
        submit_turn(already_exploded, _DEF_PASS, _DEF_PASS)

    assert early_roll_calls == ["d6"]
    assert already_exploded.log.count("Shield of Vengeance explodes!") == 1, \
        "The final checkpoint must not re-trigger a shield exploded earlier"
    assert already_exploded.log.index("Shield of Vengeance explodes!") < (
        already_exploded.log.index(
            f"{participant_ref(early_vial_sid)}'s Vial of Shadows erupts in a burst of darkness!"
        )
    ), "The original pre-periodic checkpoint must remain in place"
    assert not effects.has_effect(early_paladin, "shield_of_vengeance")
    return True


def scenario_vial_break_on_damage_reaction_precedes_cleanup() -> bool:
    match = make_match(
        "warrior",
        "mage",
        p1_items={"trinket": "vial_of_shadows"},
        seed=9519,
    )
    owner_sid, enemy_sid = match.players
    owner = match.state[owner_sid]
    owner.stats["atk"] = 13
    owner.stats["int"] = 57

    # The owner takes its own Vial packet, so Fear must break from that periodic
    # damage rather than from any earlier end-of-turn tick.
    effects.apply_effect_by_id(owner, "feared", overrides={"duration": 2})

    # A pet already at zero HP survives until the final pet_cleanup, giving a
    # cleanup "dies." log to order the reaction log against.
    owner.pets["dying_summon"] = PetState(
        id="dying_summon",
        template_id="imp",
        name="Expiring Summon",
        owner_sid=owner_sid,
        hp=0,
        hp_max=10,
    )

    match.turn = 4
    roll_calls: list[str] = []
    with _fixed_vial_roll(1, roll_calls):
        submit_turn(match, _DEF_PASS, _DEF_PASS)

    assert roll_calls == ["d6"], "Vial must roll exactly one d6 on its scheduled turn"
    assert not effects.has_effect(owner, "feared"), \
        "The owner's periodic Vial packet must break Fear on damage"

    vial_owner_hit_idx = next(
        index
        for index, line in enumerate(match.log)
        if line.startswith(f"Vial of Shadows hits {participant_ref(owner_sid)}")
    )
    break_on_damage_idx = next(
        index
        for index, line in enumerate(match.log)
        if "breaks on damage." in line and participant_ref(owner_sid) in line
    )
    pet_dies_idx = match.log.index(f"{participant_ref(owner_sid)}'s Expiring Summon dies.")

    assert vial_owner_hit_idx < break_on_damage_idx < pet_dies_idx, \
        "A periodic break-on-damage reaction must log with the periodic dispatch, before pet cleanup"
    return True


def scenario_post_periodic_shield_reaction_precedes_cleanup() -> bool:
    handler_type = "test_post_periodic_shield_pulse"
    item_id = "test_post_periodic_shield_trinket"

    def consume_owner_shield(activation, context) -> None:
        # Deal exactly 5 unmitigated damage to the trinket owner so the packet
        # consumes the owner's final Shield of Vengeance absorb (owner takes 0
        # HP) without touching the enemy -- so this packet cannot itself break
        # the enemy's Fear. The Fear break can therefore only come from the
        # post-periodic Shield of Vengeance explosion.
        owner = context.match.state[activation.owner_sid]
        context.apply_damage(
            owner,
            owner,
            5,
            owner.sid,
            "Synthetic Shield Pulse",
            damage_instances=[5],
            school="magical",
            subschool="shadow",
            allow_redirect=False,
            resolve_player_mitigation=False,
            source_kind=damage_types.DAMAGE_SOURCE_PERIODIC_ITEM,
        )

    item_definitions = {
        item_id: _synthetic_item(
            "Synthetic Post-Periodic Shield Trinket",
            "trinket",
            _periodic_passive(handler_type),
        )
    }
    with _temporary_periodic_content(item_definitions, {handler_type: consume_owner_shield}):
        match = make_match(
            "paladin",
            "mage",
            p1_items={"trinket": item_id},
            seed=9520,
        )
        p1_sid, p2_sid = match.players
        p1 = match.state[p1_sid]
        p2 = match.state[p2_sid]

        # P1 holds a Shield of Vengeance with previously-absorbed damage and
        # exactly 5 absorb remaining. With absorb remaining and duration > 1 the
        # original pre-periodic checkpoint must see it and do nothing.
        effects.apply_effect_by_id(
            p1,
            "shield_of_vengeance",
            overrides={"duration": 2, "absorbed": 30},
        )
        effects.add_absorb(
            p1,
            5,
            source_name="Shield of Vengeance",
            effect_id="shield_of_vengeance",
        )

        # P2 is feared; only the post-periodic explosion damage can break it.
        effects.apply_effect_by_id(p2, "feared", overrides={"duration": 2})

        # A pet already at zero HP is skipped by the AoE explosion and survives
        # until the final pet_cleanup, giving a cleanup "dies." log to order
        # the reaction log against.
        p2.pets["dying_summon"] = PetState(
            id="dying_summon",
            template_id="imp",
            name="Expiring Summon",
            owner_sid=p2_sid,
            hp=0,
            hp_max=10,
        )

        submit_turn(match, _DEF_PASS, _DEF_PASS)

    fear_break_line = f"Fear on {participant_ref(p2_sid)} breaks on damage."
    assert match.log.count("Shield of Vengeance explodes!") == 1, \
        "Only the post-periodic checkpoint should explode the shield; the pre-periodic checkpoint must not fire"
    assert not effects.has_effect(p2, "feared"), \
        "The post-periodic Shield of Vengeance explosion must break the enemy's Fear"
    assert fear_break_line in match.log, \
        "The Shield explosion break-on-damage reaction must be logged"

    explosion_idx = match.log.index("Shield of Vengeance explodes!")
    fear_break_idx = match.log.index(fear_break_line)
    pet_dies_idx = match.log.index(f"{participant_ref(p2_sid)}'s Expiring Summon dies.")

    assert explosion_idx < fear_break_idx < pet_dies_idx, \
        "The post-periodic explosion's break-on-damage log must flush after the explosion and before pet cleanup"
    return True


def scenario_shield_of_vengeance_post_periodic_reverse_order_cascade() -> bool:
    # C. A committed periodic packet fully consumes P2's Shield of Vengeance
    # absorb while leaving P1's shield partially intact. At the post-periodic
    # checkpoint P2 explodes first; its explosion consumes P1's remaining absorb,
    # so P1 must be IMMEDIATELY rechecked and explode in the same turn. The old
    # one-pass post-periodic scan (P1-then-P2) only explodes P2, so this scenario
    # fails against it.
    handler_type = "test_post_periodic_reverse_cascade_pulse"
    item_id = "test_post_periodic_reverse_cascade_trinket"

    def consume_enemy_shield(activation, context) -> None:
        # Deal exactly 5 unmitigated damage to the trinket owner's ENEMY so the
        # packet fully consumes the enemy's remaining Shield of Vengeance absorb
        # (enemy takes 0 HP) and leaves the owner's shield untouched. The enemy
        # becomes eligible only via this periodic packet; the owner becomes
        # eligible later, when the enemy's post-periodic explosion consumes the
        # owner's remaining absorb.
        match = context.match
        owner_sid = activation.owner_sid
        enemy_sid = next(sid for sid in match.players if sid != owner_sid)
        enemy = match.state[enemy_sid]
        match.log.append("Synthetic Reverse Cascade Pulse strikes the enemy.")
        context.apply_damage(
            enemy,
            enemy,
            5,
            enemy_sid,
            "Synthetic Reverse Cascade Pulse",
            damage_instances=[5],
            school="magical",
            subschool="shadow",
            allow_redirect=False,
            resolve_player_mitigation=False,
            source_kind=damage_types.DAMAGE_SOURCE_PERIODIC_ITEM,
        )

    item_definitions = {
        item_id: _synthetic_item(
            "Synthetic Post-Periodic Reverse Cascade Trinket",
            "trinket",
            _periodic_passive(handler_type),
        )
    }
    with _temporary_periodic_content(item_definitions, {handler_type: consume_enemy_shield}):
        match = make_match(
            "paladin",
            "mage",
            p1_items={"trinket": item_id},
            seed=9521,
        )
        p1_sid, p2_sid = match.players
        p1 = match.state[p1_sid]
        p2 = match.state[p2_sid]
        p1.stats.update({"def": 0, "magic_resist": 0})
        p2.stats.update({"def": 0, "magic_resist": 0})

        # Both shields have absorb remaining and duration > 1, so neither is
        # eligible at the pre-periodic checkpoint. P1 stays partially intact
        # through the periodic packet; only P2's shield is fully consumed.
        effects.apply_effect_by_id(
            p1, "shield_of_vengeance", overrides={"duration": 2, "absorbed": 25}
        )
        effects.add_absorb(
            p1, 8, source_name="Shield of Vengeance", effect_id="shield_of_vengeance"
        )
        effects.apply_effect_by_id(
            p2, "shield_of_vengeance", overrides={"duration": 2, "absorbed": 20}
        )
        effects.add_absorb(
            p2, 5, source_name="Shield of Vengeance", effect_id="shield_of_vengeance"
        )

        # A pet already at zero HP is skipped by the AoE explosion and survives
        # until the final pet_cleanup, anchoring "cleanup occurs afterward".
        p2.pets["dying_summon"] = PetState(
            id="dying_summon",
            template_id="imp",
            name="Expiring Summon",
            owner_sid=p2_sid,
            hp=0,
            hp_max=10,
        )

        submit_turn(match, _DEF_PASS, _DEF_PASS)

    assert match.log.count("Shield of Vengeance explodes!") == 2, \
        "The reverse-order cascade must explode both shields; the one-pass scan only explodes P2"
    assert not effects.has_effect(p1, "shield_of_vengeance"), "P1 shield must be removed after exploding"
    assert not effects.has_effect(p2, "shield_of_vengeance"), "P2 shield must be removed after exploding"

    pulse_idx = match.log.index("Synthetic Reverse Cascade Pulse strikes the enemy.")
    explosions = [i for i, line in enumerate(match.log) if line == "Shield of Vengeance explodes!"]
    p2_hits_p1 = next(
        i for i, line in enumerate(match.log)
        if line.startswith(f"Shield of Vengeance hits {participant_ref(p1_sid)}")
    )
    p1_hits_p2 = next(
        i for i, line in enumerate(match.log)
        if line.startswith(f"Shield of Vengeance hits {participant_ref(p2_sid)}")
    )
    pet_dies_idx = match.log.index(f"{participant_ref(p2_sid)}'s Expiring Summon dies.")

    # Periodic handler logs finish first, then P2 explodes and hits P1, then P1
    # explodes and hits P2, and only afterwards does cleanup (and, by
    # construction, the later winner evaluation) run.
    assert pulse_idx < explosions[0] < p2_hits_p1 < explosions[1] < p1_hits_p2 < pet_dies_idx, \
        "The full reverse-order chain must resolve in causal order before cleanup"
    return True
