"""Deterministic regressions for authoritative atomic combat turns."""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from typing import Any, Iterator

import eventlet
from eventlet.corolocal import local
from eventlet.event import Event

from harness import SOCKETS, effects, make_match, resolver, state_extract, submit_turn
from .test_lifecycle_expiration import (
    FakeClock,
    FakeSocketIO,
    RECOVERY_SEEDS,
    _admission_policy,
    _captured_server_failures,
    _isolated_state,
    _register_match,
    availability,
)


state = SOCKETS.state


@contextmanager
def _registered_action_handlers(socketio: FakeSocketIO) -> Iterator[None]:
    original_emit = SOCKETS.emit
    original_request = SOCKETS.request
    request_context = local()
    request_context.sid = None

    def direct_emit(
        event: str,
        payload: Any = None,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        socketio._assert_registry_unlocked()
        socketio.direct_emitted.append(
            (SOCKETS.request.sid, event, payload, kwargs)
        )

    SOCKETS.request = request_context
    SOCKETS.emit = direct_emit
    SOCKETS.register_duel_socket_handlers(socketio)
    try:
        yield
    finally:
        SOCKETS.emit = original_emit
        SOCKETS.request = original_request


def _payload(ability_id: str, turn: int) -> dict[str, Any]:
    return {"ability_id": ability_id, "turn": turn}


def _call_action(
    socketio: FakeSocketIO,
    sid: str,
    ability_id: str,
    turn: int,
) -> None:
    SOCKETS.request.sid = sid
    socketio.handlers[state.ACTION_EVENT](_payload(ability_id, turn))


def _direct_messages(socketio: FakeSocketIO, sid: str) -> list[str]:
    return [
        payload
        for emitted_sid, event, payload, _kwargs in socketio.direct_emitted
        if emitted_sid == sid and event == "duel_system"
    ]


def _run_concurrent_actions(
    socketio: FakeSocketIO,
    match: Any,
    actions: dict[str, str],
    order: tuple[str, str],
) -> None:
    gates = {sid: Event() for sid in match.players}

    def submit(sid: str) -> None:
        gates[sid].wait()
        _call_action(socketio, sid, actions[sid], match.turn)

    match.turn_lock.acquire()
    try:
        workers = {
            sid: eventlet.spawn(submit, sid)
            for sid in match.players
        }
        eventlet.sleep(0)
        for sid in order:
            gates[sid].send()
            eventlet.sleep(0)
    finally:
        match.turn_lock.release()

    for sid in match.players:
        workers[sid].wait()


def scenario_atomic_turn_concurrent_submissions_match_sequential_control() -> bool:
    for index, schedule in enumerate(((0, 1), (1, 0))):
        seed = 8100 + index
        control = make_match("mage", "warrior", seed=seed)
        submit_turn(control, "fireball", "basic_attack")

        clock = FakeClock(10)
        with _isolated_state(clock=clock) as (_clock, _policy):
            match = _register_match(make_match("mage", "warrior", seed=seed), 0)
            socketio = FakeSocketIO()
            successful_resolutions: list[int] = []
            original_resolve = resolver.resolve_turn

            def tracked_resolve(current: Any) -> bool:
                resolved = original_resolve(current)
                if resolved:
                    successful_resolutions.append(current.turn)
                return resolved

            resolver.resolve_turn = tracked_resolve
            try:
                with _registered_action_handlers(socketio):
                    p1_sid, p2_sid = match.players
                    assert SOCKETS.snapshot_for(match, p1_sid)["turn"] == 0
                    order = (match.players[schedule[0]], match.players[schedule[1]])
                    _run_concurrent_actions(
                        socketio,
                        match,
                        {p1_sid: "fireball", p2_sid: "basic_attack"},
                        order,
                    )
            finally:
                resolver.resolve_turn = original_resolve

            assert successful_resolutions == [1]
            assert match.turn == 1 and match.submitted == {}
            assert match.turn_in_progress is False
            assert match.last_resolved_key is not None
            assert state_extract(match) == state_extract(control)
            assert list(match.log) == list(control.log)
            assert match.combat_totals == control.combat_totals
            assert match.winner == control.winner
            assert sum(
                event == "duel_snapshot"
                for event, _payload_data, _kwargs in socketio.emitted
            ) == 2
            assert all(
                payload_data["turn"] == 1
                for event, payload_data, _kwargs in socketio.emitted
                if event == "duel_snapshot"
            )
    return True


def scenario_atomic_turn_acknowledgement_failure_does_not_block_resolution() -> bool:
    control = make_match("warrior", "mage", seed=8105)
    submit_turn(control, "basic_attack", "fireball")

    with _isolated_state() as (_clock, _policy):
        match = _register_match(make_match("warrior", "mage", seed=8105), 0)
        p1_sid, p2_sid = match.players
        socketio = FakeSocketIO()
        ready_actions: list[dict[str, dict[str, Any]]] = []
        successful_resolutions: list[int] = []
        original_resolve = resolver.resolve_turn

        def tracked_resolve(current: Any) -> bool:
            if resolver.ready_to_resolve(current):
                ready_actions.append(
                    {
                        sid: dict(current.submitted[sid])
                        for sid in current.players
                    }
                )
            resolved = original_resolve(current)
            if resolved:
                successful_resolutions.append(current.turn)
            return resolved

        resolver.resolve_turn = tracked_resolve
        try:
            with _captured_server_failures() as failures:
                with _registered_action_handlers(socketio):
                    _call_action(socketio, p1_sid, "basic_attack", 0)
                    normal_emit = SOCKETS.emit

                    def fail_second_acknowledgement(
                        event: str,
                        payload: Any = None,
                        *args: Any,
                        **kwargs: Any,
                    ) -> None:
                        if (
                            SOCKETS.request.sid == p2_sid
                            and event == "duel_system"
                            and isinstance(payload, str)
                            and "Action received." in payload
                        ):
                            raise RuntimeError("forced acknowledgement failure")
                        normal_emit(event, payload, *args, **kwargs)

                    SOCKETS.emit = fail_second_acknowledgement
                    _call_action(socketio, p2_sid, "fireball", 0)
        finally:
            resolver.resolve_turn = original_resolve

        assert failures == [
            f"Failed action acknowledgement for room {match.room_id}"
        ]
        assert ready_actions == [
            {
                p1_sid: {"ability_id": "basic_attack"},
                p2_sid: {"ability_id": "fireball"},
            }
        ]
        assert successful_resolutions == [1]
        assert match.turn == 1 and match.submitted == {}
        assert match.turn_in_progress is False
        assert match.last_resolved_key is not None
        assert state_extract(match) == state_extract(control)
        assert list(match.log) == list(control.log)
        assert match.combat_totals == control.combat_totals
        assert match.winner == control.winner
        assert sum(
            event == "duel_snapshot"
            for event, _payload_data, _kwargs in socketio.emit_attempts
        ) == 2
        assert sum(
            event == "duel_snapshot"
            for event, _payload_data, _kwargs in socketio.emitted
        ) == 2
        assert state.duel_rooms.get(match.room_id) is match
        assert all(
            state.sid_to_room.get(sid) == match.room_id
            for sid in match.players
        )
        assert socketio.closed_rooms == []

        socketio.emit_attempts.clear()
        socketio.emitted.clear()
        socketio.fail_emit_once_targets.add(p1_sid)
        with _captured_server_failures() as snapshot_failures:
            with _registered_action_handlers(socketio):
                _call_action(socketio, p1_sid, "pass_turn", 1)
                _call_action(socketio, p2_sid, "pass_turn", 1)

        assert snapshot_failures == [
            (
                f"Failed post-resolution snapshot for room {match.room_id} "
                f"SID {p1_sid}"
            )
        ]
        assert match.turn == 2 and match.submitted == {}
        assert match.turn_in_progress is False
        assert sum(
            event == "duel_snapshot"
            for event, _payload_data, _kwargs in socketio.emit_attempts
        ) == 2
        delivered_snapshots = [
            (payload_data, kwargs)
            for event, payload_data, kwargs in socketio.emitted
            if event == "duel_snapshot"
        ]
        assert len(delivered_snapshots) == 1
        assert delivered_snapshots[0][0]["turn"] == 2
        assert delivered_snapshots[0][1].get("to") == p2_sid
        assert state.duel_rooms.get(match.room_id) is match
        assert socketio.closed_rooms == []
        assert socketio.emitted[-1] == (
            "duel_turn_committed", {"match_id": match.room_id, "turn": 2}, {"to": match.room_id}
        )
        with _registered_action_handlers(socketio):
            _call_action(socketio, p2_sid, "basic_attack", 2)
            before = repr(match)
            SOCKETS.request.sid = p1_sid
            recover = socketio.handlers[state.SNAPSHOT_SYNC_EVENT]
            for _ in range(2):
                socketio.emitted.clear()
                recover({"match_id": match.room_id, "turn": 1})
                assert socketio.emitted == [("duel_snapshot", SOCKETS.snapshot_for(match, p1_sid), {"to": p1_sid})]
                assert socketio.emitted[0][1]["your_action"] is None
                assert repr(match) == before
            _call_action(socketio, p1_sid, "pass_turn", 2)
            assert match.turn == 3 and not match.submitted
            assert list(match.log).count("Turn 3") == 1
    return True


def scenario_atomic_turn_first_submission_wins_duplicate_burst() -> bool:
    clock = FakeClock(0)
    with _isolated_state(clock=clock) as (_clock, _policy):
        match = _register_match(make_match("warrior", "mage", seed=8110), 0)
        p1_sid, p2_sid = match.players
        socketio = FakeSocketIO()
        with _registered_action_handlers(socketio):
            clock.set(5)
            _call_action(socketio, p1_sid, "basic_attack", 0)
            assert match.submitted[p1_sid] == {"ability_id": "basic_attack"}
            assert match.last_gameplay_activity_at == 5

            for timestamp, ability_id in (
                (6, "execute"),
                (7, "pass_turn"),
                (8, "fireball"),
                (9, "basic_attack"),
            ):
                clock.set(timestamp)
                _call_action(socketio, p1_sid, ability_id, 0)
                assert match.submitted[p1_sid] == {"ability_id": "basic_attack"}
                assert match.last_gameplay_activity_at == 5

            p1_messages = _direct_messages(socketio, p1_sid)
            assert sum("Action received." in message for message in p1_messages) == 1
            assert p1_messages.count(
                "Action already submitted for this turn."
            ) == 4

            clock.set(10)
            _call_action(socketio, p2_sid, "pass_turn", 0)

        assert match.turn == 1 and match.submitted == {}
        assert match.last_gameplay_activity_at == 10
        assert sum(line == "Turn 1" for line in match.log) == 1
        assert any("Basic Attack" in line for line in match.log)
        assert not any("Execute" in line for line in match.log)
    return True


def scenario_atomic_turn_delayed_previous_packet_cannot_cross_turns() -> bool:
    clock = FakeClock(0)
    with _isolated_state(clock=clock) as (_clock, _policy):
        match = _register_match(make_match("warrior", "mage", seed=8120), 0)
        p1_sid, p2_sid = match.players
        socketio = FakeSocketIO()
        with _registered_action_handlers(socketio):
            clock.set(1)
            _call_action(socketio, p1_sid, "basic_attack", 0)
            clock.set(2)
            _call_action(socketio, p2_sid, "fireball", 0)
            assert match.turn == 1 and match.submitted == {}
            snapshots_after_turn_zero = len(socketio.emitted)
            resync_attempts_after_turn_zero = len(socketio.emit_attempts)
            resolved_key_after_turn_zero = match.last_resolved_key
            log_after_turn_zero = list(match.log)

            clock.set(3)
            _call_action(socketio, p1_sid, "execute", 0)
            assert match.turn == 1 and match.submitted == {}
            assert match.last_gameplay_activity_at == 2
            assert match.last_resolved_key == resolved_key_after_turn_zero
            assert list(match.log) == log_after_turn_zero
            assert len(socketio.emitted) == snapshots_after_turn_zero + 1
            assert len(socketio.emit_attempts) == resync_attempts_after_turn_zero + 1
            assert _direct_messages(socketio, p1_sid)[-1] == (
                "Action is no longer valid for the current turn."
            )
            resync_event, resync_payload, resync_kwargs = socketio.emitted[-1]
            assert resync_event == "duel_snapshot"
            assert resync_payload["turn"] == 1
            assert resync_kwargs.get("to") == p1_sid

            socketio.fail_emit_once_targets.add(p1_sid)
            clock.set(4)
            with _captured_server_failures() as failures:
                _call_action(socketio, p1_sid, "execute", 0)
            assert failures == [
                f"Failed stale action resynchronization for room {match.room_id}"
            ]
            assert match.turn == 1 and match.submitted == {}
            assert match.last_gameplay_activity_at == 2
            assert match.last_resolved_key == resolved_key_after_turn_zero
            assert list(match.log) == log_after_turn_zero
            assert len(socketio.emitted) == snapshots_after_turn_zero + 1
            assert len(socketio.emit_attempts) == resync_attempts_after_turn_zero + 2
            assert state.duel_rooms.get(match.room_id) is match
            assert state.sid_to_room.get(p1_sid) == match.room_id
            assert state.sid_to_room.get(p2_sid) == match.room_id

            clock.set(5)
            _call_action(socketio, p1_sid, "pass_turn", 1)
            clock.set(6)
            _call_action(socketio, p2_sid, "pass_turn", 1)

        assert match.turn == 2 and match.submitted == {}
        assert match.turn_in_progress is False
        assert sum(line == "Turn 1" for line in match.log) == 1
        assert sum(line == "Turn 2" for line in match.log) == 1
    return True


def scenario_atomic_turn_future_packet_is_rejected_without_mutation() -> bool:
    clock = FakeClock(20)
    with _isolated_state(clock=clock) as (_clock, _policy):
        match = _register_match(make_match("warrior", "mage", seed=8130), 10)
        sid = match.players[0]
        socketio = FakeSocketIO()
        with _registered_action_handlers(socketio):
            _call_action(socketio, sid, "pass_turn", 1)

        assert match.turn == 0 and match.submitted == {}
        assert not match.log
        assert match.last_gameplay_activity_at == 10
        assert _direct_messages(socketio, sid) == [
            "Action is no longer valid for the current turn."
        ]
        assert len(socketio.emitted) == 1
        event, payload, kwargs = socketio.emitted[0]
        assert event == "duel_snapshot"
        assert payload["turn"] == 0
        assert kwargs.get("to") == sid
    return True


def scenario_atomic_turn_malformed_turn_tokens_are_rejected() -> bool:
    invalid_payloads: tuple[object, ...] = (
        {"ability_id": "pass_turn"},
        {"ability_id": "pass_turn", "turn": "0"},
        {"ability_id": "pass_turn", "turn": 0.0},
        {"ability_id": "pass_turn", "turn": True},
        {"ability_id": "pass_turn", "turn": -1},
        {"ability_id": "pass_turn", "turn": 0, "extra": True},
    )
    with _isolated_state() as (_clock, _policy):
        match = _register_match(make_match("warrior", "mage", seed=8140), 0)
        sid = match.players[0]
        socketio = FakeSocketIO()
        with _registered_action_handlers(socketio):
            for payload in invalid_payloads:
                SOCKETS.request.sid = sid
                socketio.handlers[state.ACTION_EVENT](payload)

        assert match.turn == 0 and match.submitted == {}
        assert match.last_gameplay_activity_at == 0
        assert not match.log and not socketio.emitted
        assert len(_direct_messages(socketio, sid)) == len(invalid_payloads)
    return True


def scenario_atomic_turn_transport_metadata_and_player_readiness() -> bool:
    with _isolated_state() as (_clock, _policy):
        match = make_match("warrior", "mage", seed=8150)
        match.turn = 3
        _register_match(match, 0)
        p1_sid, p2_sid = match.players
        socketio = FakeSocketIO()
        with _registered_action_handlers(socketio):
            _call_action(socketio, p1_sid, "pass_turn", 3)

        assert match.submitted == {p1_sid: {"ability_id": "pass_turn"}}
        assert set(match.submitted[p1_sid]) == {"ability_id"}
        assert SOCKETS.snapshot_for(match, p1_sid)["turn"] == 3
        assert resolver.submit_action(
            match,
            p1_sid,
            {"ability_id": "execute"},
        ) is False
        assert match.submitted[p1_sid] == {"ability_id": "pass_turn"}
        match.submitted["not-a-player"] = {"ability_id": "pass_turn"}
        assert resolver.ready_to_resolve(match) is False
        assert resolver.submit_action(
            match,
            p2_sid,
            {"ability_id": "pass_turn"},
        ) is True
        assert resolver.ready_to_resolve(match) is True
    return True


def scenario_atomic_turn_resolver_guards_and_exception_unwind() -> bool:
    match = make_match("warrior", "mage", seed=8160)
    p1_sid, p2_sid = match.players
    assert resolver.resolve_turn(match) is False
    match.submitted["not-a-player"] = {"ability_id": "pass_turn"}
    assert resolver.resolve_turn(match) is False
    assert resolver.submit_action(match, p1_sid, {"ability_id": "pass_turn"})
    assert resolver.resolve_turn(match) is False
    assert resolver.submit_action(match, p2_sid, {"ability_id": "pass_turn"})

    key = resolver.resolution_key(match)
    match.last_resolved_key = key
    assert resolver.resolve_turn(match) is False
    match.last_resolved_key = None
    match.turn_in_progress = True
    assert resolver.resolve_turn(match) is False
    match.turn_in_progress = False

    original_commit = resolver._resolve_committed_turn

    def fail_after_mutation(current: Any, payload_key: str) -> None:
        assert current.turn_in_progress is True
        current.state[p1_sid].res.hp -= 7
        current.log.append("partial mutation")
        raise RuntimeError("forced resolver failure")

    resolver._resolve_committed_turn = fail_after_mutation
    try:
        try:
            resolver.resolve_turn(match)
        except RuntimeError as exc:
            assert str(exc) == "forced resolver failure"
        else:
            raise AssertionError("Injected resolver failure did not escape")
    finally:
        resolver._resolve_committed_turn = original_commit

    assert match.turn_in_progress is False
    assert match.turn == 0 and match.last_resolved_key is None
    assert set(match.submitted) == {"not-a-player", p1_sid, p2_sid}
    assert match.log[-1] == "partial mutation"
    return True


def scenario_atomic_turn_resolution_failure_detaches_and_recovers() -> bool:
    policy = _admission_policy(max_active_rooms=1)
    clock = FakeClock(30)
    with _isolated_state(clock=clock, admission_policy=policy) as (_clock, _policy):
        match = _register_match(make_match("warrior", "mage", seed=8170), 0)
        p1_sid, p2_sid = match.players
        state.request_matchmaking("replacement-a", 1, policy=policy)
        state.request_matchmaking("replacement-b", 2, policy=policy)
        socketio = FakeSocketIO()
        cleanup_lock_checks: list[tuple[bool, bool]] = []

        def transport_probe(operation: str, target: str) -> None:
            if target == match.room_id:
                cleanup_lock_checks.append(
                    (not match.turn_lock.locked(), not state.state_lock.locked())
                )

        socketio.transport_probe = transport_probe
        original_commit = resolver._resolve_committed_turn

        def fail_after_mutation(current: Any, payload_key: str) -> None:
            current.state[p1_sid].res.hp -= 9
            current.log.append("partial mutation")
            raise RuntimeError("forced turn failure")

        resolver._resolve_committed_turn = fail_after_mutation
        try:
            with _captured_server_failures() as failures:
                with _registered_action_handlers(socketio):
                    _call_action(socketio, p1_sid, "pass_turn", 0)
                    _call_action(socketio, p2_sid, "pass_turn", 0)
        finally:
            resolver._resolve_committed_turn = original_commit

        assert failures == [f"Turn resolution failed for room {match.room_id}"]
        assert match.turn_in_progress is False
        assert match.turn == 0 and match.last_resolved_key is None
        assert match.log[-1] == "partial mutation"
        assert match.room_id not in state.duel_rooms
        assert p1_sid not in state.sid_to_room and p2_sid not in state.sid_to_room
        assert p1_sid not in state.duel_queue and p2_sid not in state.duel_queue
        assert socketio.closed_rooms == [match.room_id]
        assert cleanup_lock_checks and all(
            match_unlocked and registry_unlocked
            for match_unlocked, registry_unlocked in cleanup_lock_checks
        )
        assert any(
            event == "duel_system"
            and payload == (SOCKETS.TURN_RESOLUTION_FAILED_MESSAGE, {"match_id": match.room_id, "closed": True})
            and kwargs.get("to") == match.room_id
            for event, payload, kwargs in socketio.emitted
        )
        all_messages = [
            str(payload)
            for _event, payload, _kwargs in socketio.emitted
        ] + [
            str(payload)
            for _sid, _event, payload, _kwargs in socketio.direct_emitted
        ]
        assert not any("submit your action again" in message.lower() for message in all_messages)
        assert not any("requeue" in message.lower() for message in all_messages)
        assert len(state.duel_rooms) == 1
        replacement = next(iter(state.duel_rooms.values()))
        assert replacement.players == ["replacement-a", "replacement-b"]
        assert replacement.seed == RECOVERY_SEEDS[0]
    return True


def scenario_atomic_turn_multi_turn_gameplay_matches_control() -> bool:
    sequence = (
        ("summon_imp", "call_serpent"),
        ("corruption", "aimed_shot"),
        ("drain_life", "multi_shot"),
    )
    control = make_match("warlock", "hunter", seed=8180)
    for p1_ability, p2_ability in sequence:
        submit_turn(control, p1_ability, p2_ability)

    with _isolated_state() as (_clock, _policy):
        match = _register_match(make_match("warlock", "hunter", seed=8180), 0)
        p1_sid, p2_sid = match.players
        socketio = FakeSocketIO()
        with _registered_action_handlers(socketio):
            for p1_ability, p2_ability in sequence:
                authoritative_turn = match.turn
                _call_action(socketio, p1_sid, p1_ability, authoritative_turn)
                _call_action(socketio, p2_sid, p2_ability, authoritative_turn)

        assert match.turn == len(sequence)
        assert match.submitted == {} and match.turn_in_progress is False
        assert state_extract(match) == state_extract(control)
        assert match.combat_totals == control.combat_totals
        assert list(match.log) == list(control.log)
        assert match.winner == control.winner
        assert match.phase == control.phase
        assert sum(
            event == "duel_snapshot"
            for event, _payload_data, _kwargs in socketio.emitted
        ) == 2 * len(sequence)
    return True


def _assert_private_rejection(match: Any, ability: str, reason: str) -> None:
    sid = match.players[0]
    socketio = FakeSocketIO()
    before = deepcopy((match.state, match.combat_totals, list(match.log), match.last_resolved_key))
    turn = match.turn
    with _isolated_state(clock=FakeClock(9)), _registered_action_handlers(socketio):
        _register_match(match, 2)
        SOCKETS.request.sid = sid
        submit = socketio.handlers[state.ACTION_EVENT]
        scope = {"match_id": match.room_id, "turn": turn}
        assert submit({**scope, "ability_id": ability}) == {**scope, "status": "rejected"}
        assert len(socketio.direct_emitted) == 1 and not socketio.emitted
        messages = _direct_messages(socketio, sid)
        assert len(messages) == 1 and reason in messages[0], (ability, messages)
        assert "Action received" not in messages[0]
        assert match.submitted == {} and not resolver.ready_to_resolve(match)
        assert match.turn == turn and match.last_gameplay_activity_at == 2
        assert (match.state, match.combat_totals, list(match.log), match.last_resolved_key) == before
        assert submit({**scope, "ability_id": "pass_turn"}) == {
            **scope, "status": "accepted", "ability_id": "pass_turn",
        }
        assert match.submitted == {sid: {"ability_id": "pass_turn"}}
        assert match.last_gameplay_activity_at == 9


def scenario_atomic_turn_private_action_receipts() -> bool:
    socketio = FakeSocketIO()
    with _isolated_state(), _registered_action_handlers(socketio):
        match = _register_match(make_match("mage", "druid"), 0)
        first, second = match.players
        submit = socketio.handlers[state.ACTION_EVENT]
        SOCKETS.request.sid = first
        scope = {"match_id": match.room_id, "turn": 0}
        old = {"match_id": "previous", "turn": 0}
        assert submit({**old, "ability_id": "fireball"}) == {**old, "status": "closed"}
        assert not match.submitted
        cast = {**scope, "ability_id": "fireball"}
        assert submit(cast) == {**cast, "status": "accepted"}
        assert submit({**scope, "ability_id": "pass_turn"}) == {**cast, "status": "duplicate"}
        assert match.submitted == {first: {"ability_id": "fireball"}}
        assert SOCKETS.snapshot_for(match, first)["your_action"] == "fireball"
        assert SOCKETS.snapshot_for(match, second)["your_action"] is None
        assert not socketio.emitted
        SOCKETS.request.sid = second
        shift = {**scope, "ability_id": "bear"}
        assert submit(shift) == {**shift, "status": "accepted"}
        assert match.turn == 1 and not match.submitted
        assert submit(shift) == {**scope, "status": "stale"}
        assert socketio.emitted[-1][1]["turn"] == 1
        assert socketio.emitted[-1][1]["your_action"] is None
        assert submit({**scope, "turn": 1, "ability_id": "maul"})["status"] == "accepted"
    return True


def scenario_atomic_turn_private_selection_errors() -> bool:
    for actor_class, ability, reason in (
        ("mage", "unknown_skill", "Unknown ability."),
        ("mage", "demonic_gateway", "Your class cannot use Demonic Gateway."),
        ("rogue", "ambush", "Ambush requires the Ambush proc."),
        ("warrior", "fury_of_azzinoth", "Twin Blades of Azzinoth must be equipped."),
        ("druid", "maul", "Bear Form"),
        ("warrior", "execute", "below 20% HP"),
        ("shaman", "astral_shift", "below 50% HP"),
        ("hunter", "kill_command", "requires an active pet"),
        ("warlock", "teleport", "Demonic Circle is required."),
    ):
        _assert_private_rejection(make_match(actor_class, "mage"), ability, reason)

    for actor_class, ability, resource, label in (
        ("warlock", "unstable_affliction", "mp", "Mana"),
        ("priest", "vampiric_touch", "mp", "Mana"),
        ("warrior", "mortal_strike", "rage", "Rage"),
        ("rogue", "eviscerate", "energy", "Energy"),
    ):
        match = make_match(actor_class, "mage")
        setattr(match.state[match.players[0]].res, resource, 0)
        _assert_private_rejection(match, ability, f"Not enough {label}")

    match = make_match("druid", "mage")
    submit_turn(match, "bear", "pass_turn")
    _assert_private_rejection(match, "frenzied_regeneration", "Not enough Rage")
    druid, enemy = (match.state[sid] for sid in match.players)
    druid.res.rage = 1
    assert resolver.action_submission_error(druid, enemy, "frenzied_regeneration") is None

    match = make_match("rogue", "mage")
    actor = match.state[match.players[0]]
    effects.apply_effect_by_id(actor, "ambush")
    actor.res.energy = 0
    _assert_private_rejection(match, "ambush", "Not enough Energy")

    match = make_match("druid", "mage", {"armor": "challengers_chestplate"})
    actor = match.state[match.players[0]]
    effects.apply_effect_by_id(actor, "tree_form")
    actor.res.mp = 70
    assert resolver.challenger_resource_stance_mode(actor) == "might"
    _assert_private_rejection(match, "wild_growth", "Not enough Mana")

    match = make_match("warlock", "mage")
    effects.apply_effect_by_id(match.state[match.players[1]], "agony")
    _assert_private_rejection(match, "agony", "Agony is not stackable.")
    match = make_match("hunter", "mage")
    actor = match.state[match.players[0]]
    actor.dead_hunter_pets["frostsaber"] = True
    _assert_private_rejection(match, "call_saber", "has fallen")
    match = make_match("hunter", "mage")
    effects.apply_effect_by_id(match.state[match.players[0]], "aspect_of_turtle")
    _assert_private_rejection(match, "aimed_shot", "cannot attack")
    match = make_match("warlock", "mage")
    for _ in range(3):
        submit_turn(match, "summon_imp", "pass_turn")
        match.state[match.players[0]].cooldowns.clear()
    _assert_private_rejection(match, "summon_imp", "Maximum Imp count reached.")
    return True


def scenario_atomic_turn_shared_cooldowns_and_charges() -> bool:
    match = make_match("priest", "mage")
    submit_turn(match, "penance", "pass_turn")
    _assert_private_rejection(match, "penance_self", "on cooldown")

    match = make_match("warrior", "mage")
    sid = match.players[0]
    match.state[sid].cooldowns["victory_rush"] = [4, 1]
    _assert_private_rejection(match, "victory_rush", "1 turn remaining")
    match = make_match("warrior", "mage")
    match.state[sid].cooldowns["victory_rush"] = [4]
    assert resolver.submit_action(match, sid, {"ability_id": "victory_rush"})
    assert match.state[sid].cooldowns["victory_rush"] == [4]
    return True


def scenario_atomic_turn_rejection_preserves_concurrent_commitment() -> bool:
    for opponent_action in ("pass_turn", "fireball"):
        with _isolated_state() as (clock, _policy):
            match = _register_match(make_match("paladin", "mage"), 0)
            p1, p2 = match.players
            match.state[p1].cooldowns["judgment"] = [2]
            socketio = FakeSocketIO()
            with _registered_action_handlers(socketio):
                clock.set(3)
                _run_concurrent_actions(socketio, match, {p1: "judgment", p2: opponent_action}, (p2, p1))
                clock.set(5)
                _call_action(socketio, p1, "judgment", 0)
                assert _direct_messages(socketio, p1) == ["Judgment is on cooldown (2 turns remaining)."] * 2
                assert len(_direct_messages(socketio, p2)) == 1 and not socketio.emitted
                assert match.last_gameplay_activity_at == 3 and not list(match.log)
                _call_action(socketio, p2, "judgment", 0)
                assert _direct_messages(socketio, p2)[-1] == "Action already submitted for this turn."
                assert match.submitted == {p2: {"ability_id": opponent_action}}
                _call_action(socketio, p1, "basic_attack", 0)
                assert match.turn == 1 and not match.submitted
                assert "Action received. Basic Attack" in _direct_messages(socketio, p1)[-1]
                assert all("Judgment" not in line for line in match.log)
    return True


def scenario_atomic_turn_combat_failures_remain_committed() -> bool:
    for opponent, action, seed, outcome in (
        ("rogue", "kidney_shot", 123, "stunned and cannot act"),
        ("mage", "iceblock", 0, "Immune due to Ice Block!"),
        ("mage", "blink", 123, "blinks away"),
        ("mage", "pass_turn", 46, "Roll d6 = 2. Miss!"),
    ):
        with _isolated_state():
            match = _register_match(make_match("mage", opponent, seed=seed), 0)
            p1, p2 = match.players
            socketio = FakeSocketIO()
            with _registered_action_handlers(socketio):
                _call_action(socketio, p2, action, 0)
                _call_action(socketio, p1, "fireball", 0)
                assert _direct_messages(socketio, p1) == ["Action received. Fireball"]
                assert match.turn == 1 and any(outcome in line for line in match.log)
    return True


def scenario_atomic_turn_ineligible_attempts_still_count_toward_rate_limit() -> bool:
    policy = _admission_policy(action_rate=availability.EventRate(1, 10, 1))
    with _isolated_state(admission_policy=policy) as (clock, _policy):
        match = _register_match(make_match("mage", "mage"), 0)
        sid = match.players[0]
        socketio = FakeSocketIO()
        with _registered_action_handlers(socketio):
            clock.set(1)
            _call_action(socketio, sid, "ambush", 0)
            scope = {"match_id": match.room_id, "turn": 0}
            for _ in range(2):  # Including a throttled request with a suppressed warning.
                assert socketio.handlers[state.ACTION_EVENT]({**scope, "ability_id": "pass_turn"}) == {
                    **scope, "status": "rate_limited",
                }
            assert _direct_messages(socketio, sid) == ["Your class cannot use Ambush.", SOCKETS.THROTTLE_WARNING]
            assert not match.submitted and match.last_gameplay_activity_at == 0
            clock.set(12)
            _call_action(socketio, sid, "pass_turn", 0)
            assert match.submitted == {sid: {"ability_id": "pass_turn"}}
    return True


def scenario_atomic_turn_live_prerequisites_rechecked_after_lock() -> bool:
    match = make_match("mage", "mage")
    p1, p2 = match.players
    actor = match.state[p1]
    effects.apply_effect_by_id(actor, "hot_streak")
    assert resolver.submit_action(match, p1, {"ability_id": "pyroblast"})
    assert resolver.submit_action(match, p2, {"ability_id": "pass_turn"})
    # Simulate loss of the prerequisite after both selections were valid.
    effects.remove_effect(actor, "hot_streak")
    assert resolver.resolve_turn(match)
    assert any("Pyroblast requires Hot Streak." in line for line in match.log)

    match = make_match("mage", "mage")
    effects.apply_effect_by_id(match.state[p1], "stunned")
    assert resolver.submit_action(match, p1, {"ability_id": "iceblock"})
    assert resolver.submit_action(match, p2, {"ability_id": "pass_turn"})
    assert resolver.resolve_turn(match)
    assert effects.has_effect(match.state[p1], "iceblock")
    return True
