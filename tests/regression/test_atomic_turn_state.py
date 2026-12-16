"""Deterministic regressions for authoritative atomic combat turns."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Iterator

import eventlet
from eventlet.corolocal import local
from eventlet.event import Event

from harness import SOCKETS, make_match, resolver, state_extract, submit_turn
from .test_lifecycle_expiration import (
    FakeClock,
    FakeSocketIO,
    RECOVERY_SEEDS,
    _admission_policy,
    _captured_server_failures,
    _isolated_state,
    _register_match,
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
            and payload == SOCKETS.TURN_RESOLUTION_FAILED_MESSAGE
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
