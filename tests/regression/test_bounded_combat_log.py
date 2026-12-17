"""Focused regressions for bounded combat logs and socket input limits."""
from __future__ import annotations

import os
import random
import runpy
import sys
import types
from pathlib import Path
from typing import Any
from unittest.mock import patch

import eventlet

from harness import (
    BoundedCombatLog,
    MatchState,
    SOCKETS,
    _detect_duel_html_path,
    make_match,
    submit_turn,
)

from games.duel.engine import periodic_items
from .test_admission_and_event_rates import (
    FakeClock, _call, _isolated_admission, _registered_handlers,
)
from .test_lifecycle_expiration import _register_match


availability = sys.modules["games.duel.availability"]


def scenario_bounded_combat_log_retention_rollover() -> bool:
    log = BoundedCombatLog(capacity=3)
    for index in range(9):
        log.append(f"entry-{index}")

    assert len(log) == 3
    assert log == ["entry-6", "entry-7", "entry-8"]
    assert log.sequence == 9

    log.append("entry-9")
    assert log == ["entry-7", "entry-8", "entry-9"]
    assert log.sequence == 10
    return True


def scenario_bounded_combat_log_extend_and_supplied_history() -> bool:
    match = MatchState(
        room_id="bounded-init",
        players=["p1_sid", "p2_sid"],
        max_retained_log_entries=3,
        log=["entry-0", "entry-1", "entry-2", "entry-3", "entry-4"],
    )

    assert isinstance(match.log, BoundedCombatLog)
    assert match.log == ["entry-2", "entry-3", "entry-4"]
    assert match.log.sequence == 5

    match.log.extend(["entry-5", "entry-6", "entry-7"])
    assert match.log == ["entry-5", "entry-6", "entry-7"]
    assert match.log.sequence == 8

    match.log += ["entry-8", "entry-9"]
    assert match.log == ["entry-7", "entry-8", "entry-9"]
    assert match.log.sequence == 10
    return True


def scenario_bounded_combat_log_rejects_non_append_mutations() -> bool:
    log = BoundedCombatLog(
        ["entry-0", "entry-1", "entry-2"],
        capacity=3,
    )
    before_entries = list(log)
    before_sequence = log.sequence
    before_capacity = log.capacity

    assert isinstance(log, list)
    assert list(iter(log)) == before_entries
    assert log[0] == "entry-0"
    assert log[-1] == "entry-2"
    assert log[1:] == ["entry-1", "entry-2"]
    assert log == before_entries
    assert len(log) == 3
    assert "entry-1" in log
    assert repr(log) == repr(before_entries)

    def set_item() -> None:
        log[0] = "replacement"

    def set_slice() -> None:
        log[0:2] = ["replacement"]

    def delete_item() -> None:
        del log[0]

    def delete_slice() -> None:
        del log[0:2]

    def multiply() -> None:
        nonlocal log
        log *= 2

    prohibited_operations = (
        set_item,
        set_slice,
        delete_item,
        delete_slice,
        multiply,
        lambda: log.insert(0, "inserted"),
        log.clear,
        log.pop,
        lambda: log.remove(log[0]),
        log.reverse,
        log.sort,
    )
    for operation in prohibited_operations:
        try:
            operation()
        except TypeError as exc:
            assert "append-only" in str(exc)
        else:
            raise AssertionError(
                f"{operation!r} must not mutate an append-only combat log"
            )

        assert list(log) == before_entries
        assert log.sequence == before_sequence
        assert log.capacity == before_capacity
        assert len(log) <= log.capacity
    return True


def scenario_bounded_combat_log_snapshot_cursor_rollover() -> bool:
    match = MatchState(
        room_id="bounded-snapshot",
        players=["p1_sid", "p2_sid"],
        max_retained_log_entries=35,
    )
    for count in (0, 1, 30, 50):
        match.log.extend(f"entry-{index}" for index in range(match.log.sequence, count))
        view = SOCKETS.snapshot_for(match, match.players[0])
        assert view["match_id"] == match.room_id
        assert view["log_length"] == count
        assert view["log_start"] == max(1, count - 29)
        assert view["log_retained_start"] == max(1, count - 34)
        assert view["log"] == match.log[-30:]

    first = SOCKETS.snapshot_for(match, match.players[0])
    second = SOCKETS.snapshot_for(match, match.players[0])
    assert len(match.log) == 35
    assert len(first["log"]) == availability.SNAPSHOT_LOG_ENTRY_LIMIT == 30
    assert first["log"] == [f"entry-{index}" for index in range(20, 50)]
    assert first["log_length"] == second["log_length"] == 50

    match.log.append("entry-50")
    third = SOCKETS.snapshot_for(match, match.players[0])
    assert len(match.log) == 35
    assert third["log_length"] == 51
    assert (third["log_start"], third["log_retained_start"]) == (22, 17)
    assert third["log"][-1] == "entry-50"
    return True


def scenario_bounded_combat_log_periodic_immunity_detector() -> bool:
    match = make_match(
        "warrior",
        "mage",
        p1_items={"trinket": "vial_of_shadows"},
        seed=9801,
    )
    match.log = BoundedCombatLog(
        ["retained-0", "retained-1", "retained-2"],
        capacity=3,
    )
    activations = periodic_items.collect_periodic_item_activations(
        match,
        current_turn=5,
    )
    assert len(activations) == 1

    application_count = 0

    def fake_apply_damage(*args: Any, **kwargs: Any) -> dict[str, Any]:
        nonlocal application_count
        application_count += 1
        if application_count == 1:
            match.log.append("Canonical shared-pipeline immunity line.")
        return {}

    original_is_damage_immune = periodic_items.is_damage_immune
    periodic_items.is_damage_immune = lambda target, school: True
    try:
        context = periodic_items.PeriodicItemHandlerContext(
            match=match,
            global_turn=5,
            rng=random.Random(9801),
            player_sids=tuple(match.players),
            turn_context=object(),
            apply_damage=fake_apply_damage,
        )
        periodic_items.periodic_global_damage(activations[0], context)
    finally:
        periodic_items.is_damage_immune = original_is_damage_immune

    fallback_lines = [line for line in match.log if "cannot harm" in line]
    assert application_count == 2
    assert match.log.sequence == 6
    assert "Canonical shared-pipeline immunity line." in match.log
    assert len(fallback_lines) == 1, \
        "A full log must not make retained length look unchanged after an append"
    assert match.players[1][:5] in fallback_lines[0], \
        "The no-log damage application must still receive the handler fallback"
    return True


def scenario_bounded_combat_log_short_duel_is_unchanged() -> bool:
    match = make_match("warrior", "mage", seed=123)
    submit_turn(match, "pass_turn", "pass_turn")

    expected_log = [
        "Turn 1",
        "p1_si uses their bare hands to cast Pass Turn. Passes the turn.",
        "p2_si uses their bare hands to cast Pass Turn. Passes the turn.",
    ]
    assert match.log == expected_log
    assert match.log.sequence == len(expected_log)
    assert len(match.log) < match.log.capacity

    snapshot = SOCKETS.snapshot_for(match, match.players[0])
    assert snapshot["log"] == [
        "Turn 1",
        "Warrior(you) uses their bare hands to cast Pass Turn. Passes the turn.",
        "Mage uses their bare hands to cast Pass Turn. Passes the turn.",
    ]
    assert snapshot["log_length"] == len(expected_log)
    return True


def scenario_bounded_combat_log_new_match_cursor_reset() -> bool:
    html = _detect_duel_html_path().read_text(encoding="utf-8")
    handler = html.split('socket.on("duel_role",', 1)[1].split("      });", 1)[0]
    assert handler.index("resetLogSync(matchId);") < handler.index("myRole = role;")
    reset = html.split("function resetLogSync(", 1)[1].split("function continueLogSync(", 1)[0]
    assert "lastLogLength = 0;" in reset and "clearTimeout(" in reset
    assert 'socket.on("duel_log_sync_response"' in html
    assert 'socket.emit("duel_log_sync_request"' in html
    assert "lastLogLength = total;" not in html

    with _isolated_admission(), _registered_handlers(assert_unlocked=True) as (io, *_):
        for sid in ("first", "second"):
            _call(io, sid, "duel_queue")
        match = SOCKETS.state.get_match_by_sid("first")
        for sid, role in zip(match.players, ("P1", "P2")):
            events = [(name, data) for name, data, kw in io.emitted if kw["to"] == sid]
            assert events[0] == ("duel_role", (role, match.room_id))
            assert events[1][0] == "duel_snapshot"
            assert events[1][1]["match_id"] == match.room_id
    return True


def scenario_combat_log_recovery_ranges_and_summary() -> bool:
    clock = FakeClock(100)
    with _isolated_admission(clock=clock), _registered_handlers(assert_unlocked=True) as (io, *_):
        match = _register_match(make_match("warrior", "priest"), clock())
        p1, p2 = match.players

        def recover(sid, after):
            clock.advance(5)
            before = repr(match), match.log.sequence
            count = len(io.emitted)
            _call(io, sid, "duel_log_sync_request", {"match_id": match.room_id, "after": after})
            assert (repr(match), match.log.sequence) == before
            assert len(io.emitted) == count + 1
            event, payload, target = io.emitted[-1]
            assert event == "duel_log_sync_response" and target == {"to": sid}
            assert set(payload) == {"match_id", "after", "log_start", "log_retained_start", "log_length", "log"}
            assert (payload["match_id"], payload["after"]) == (match.room_id, after)
            return payload

        match.log.extend(str(n) for n in range(1, 71))
        view = SOCKETS.snapshot_for(match, p1)
        assert (view["log_start"], view["log_length"]) == (41, 70)
        result = recover(p1, 25)
        assert (result["log_start"], result["log_retained_start"]) == (26, 1)
        assert result["log"] == [str(n) for n in range(26, 71)]
        empty = recover(p1, 70)
        assert empty["log"] == [] and empty["log_start"] == 71 and empty["log_length"] == 70

        match.log = BoundedCombatLog(match.log, capacity=35)
        match.log.extend(str(n) for n in range(71, 81))
        result = recover(p1, 25)
        assert result["log_start"] == result["log_retained_start"] == 46
        assert result["log"] == [str(n) for n in range(46, 81)]
        match.log.append(f"p1_si Victory Rush p2_si Imp {SOCKETS.THUNDERFURY_NAME}")
        match.state[p1].stats["acc"] = 999
        match.state[p2].res.hp = 1
        for sid, ability in ((p1, "basic_attack"), (p2, "pass_turn")):
            _call(io, sid, "duel_action", {"ability_id": ability, "turn": 0})
        assert match.phase == "ended" and match.ended_at == clock()
        assert io.emitted[-1][1] == ("Duel ended.", {"match_id": match.room_id, "log_length": match.log.sequence})
        for sid, label in ((p1, "Warrior(you)"), (p2, "Priest(you)")):
            result = recover(sid, 0)
            assert len(result["log"]) == 35 and result["log_length"] == match.log.sequence
            assert result["log"][-30:] == SOCKETS.snapshot_for(match, sid)["log"]
            line = next(line for line in result["log"] if "Victory Rush" in line)
            assert label in line and "Imp" in line and "[[fx:fx_thunderfury]]" in line
            assert result["log"][-2].startswith("Post-Combat Summary|T:1|FD:")
            assert "{" not in result["log"][-2]
    return True


def scenario_combat_log_recovery_authority_and_limits() -> bool:
    state = SOCKETS.state
    clock = FakeClock(100)
    with _isolated_admission(availability.DEFAULT_ADMISSION_POLICY, clock), _registered_handlers(
        assert_unlocked=True
    ) as (io, direct, *_):
        match = _register_match(make_match("warrior", "mage"), clock())
        sid = match.players[0]
        match.log.append("private")
        valid = {"match_id": match.room_id, "after": 0}
        event = "duel_log_sync_request"
        before = repr(match)
        for args in (
            (), (valid, valid), (None,), ([],), ({},), ({"after": 0},),
            ({"match_id": match.room_id},), ({**valid, "sid": sid},),
            *[({**valid, "match_id": value},) for value in (None, [], 1, "", "other")],
            *[({**valid, "after": value},) for value in (-1, True, False, 0.0, "0", [], {}, None, 2)],
        ):
            clock.advance(10)
            _call(io, sid, event, *args)
        _call(io, "outside", event, valid)
        assert not io.emitted and not direct and repr(match) == before
        assert set(state.limiter_records[sid].buckets) == {event}
        clock.advance(10)
        for _ in range(3):
            _call(io, sid, event, valid)
        assert len(io.emitted) == 2 and direct[-1][2] == SOCKETS.THROTTLE_WARNING
        assert state.consume_event_token(sid, state.ACTION_EVENT).allowed
        assert repr(match) == before

        # Detach between the SID lookup and lock acquisition. A stale reader
        # must recheck the registry and never emit the old room's history.
        clock.advance(10)
        with match.turn_lock:
            worker = eventlet.spawn(_call, io, sid, event, valid)
            eventlet.sleep(0)
            assert not worker.dead
            assert state.detach_match_if_current(match, reason="test", message="closed")
        worker.wait()
        assert len(io.emitted) == 2
    return True


def _application_path() -> Path:
    package_root = Path(SOCKETS.__file__).resolve().parent
    candidates = (package_root / "app.py", package_root.parent.parent / "app.py")
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise AssertionError("Unable to locate app.py in a supported checkout layout")


def scenario_socketio_resource_limit_configuration() -> bool:
    defaults = availability.DEFAULT_RESOURCE_LIMITS
    assert defaults.max_retained_log_entries == 500
    assert defaults.socket_max_buffer_bytes == 16 * 1024

    configured = availability.load_resource_limits({
        availability.MAX_RETAINED_LOG_ENTRIES_ENV: "60",
        availability.SOCKET_MAX_BUFFER_BYTES_ENV: "8192",
    })
    assert configured.max_retained_log_entries == 60
    assert configured.socket_max_buffer_bytes == 8192

    invalid_environments = (
        {availability.MAX_RETAINED_LOG_ENTRIES_ENV: "not-an-integer"},
        {availability.MAX_RETAINED_LOG_ENTRIES_ENV: "29"},
        {availability.SOCKET_MAX_BUFFER_BYTES_ENV: "4095"},
    )
    for environment in invalid_environments:
        try:
            availability.load_resource_limits(environment)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Invalid limits must fail startup: {environment}")

    constructor_calls: list[dict[str, Any]] = []
    init_calls: list[tuple[Any, Any]] = []

    class FakeFlask:
        def __init__(self, name: str) -> None:
            self.name = name
            self.config: dict[str, Any] = {}

        def route(self, path: str):
            def register(handler):
                return handler

            return register

    class FakeSocketIO:
        def __init__(self, app: Any, **kwargs: Any) -> None:
            constructor_calls.append({"app": app, **kwargs})

        def run(self, *args: Any, **kwargs: Any) -> None:
            raise AssertionError("Importing app.py must not start the server")

    fake_flask = types.ModuleType("flask")
    fake_flask.Flask = FakeFlask
    fake_flask.render_template = lambda template: template
    fake_flask_socketio = types.ModuleType("flask_socketio")
    fake_flask_socketio.SocketIO = FakeSocketIO

    duel_package = sys.modules["games.duel"]
    original_flask = sys.modules.get("flask")
    original_flask_socketio = sys.modules.get("flask_socketio")
    original_init_duel = getattr(duel_package, "init_duel", None)
    had_init_duel = hasattr(duel_package, "init_duel")
    original_limits = availability.RESOURCE_LIMITS
    sys.modules["flask"] = fake_flask
    sys.modules["flask_socketio"] = fake_flask_socketio
    duel_package.init_duel = lambda app, socketio: init_calls.append((app, socketio))
    availability.RESOURCE_LIMITS = defaults
    try:
        with patch.dict(os.environ, {
            "MAKGORA_SECRET_KEY": "0123456789abcdef" * 4,
            "MAKGORA_ALLOWED_ORIGINS": "https://arena.example",
        }, clear=True):
            runpy.run_path(str(_application_path()), run_name="bounded_log_app_test")
    finally:
        availability.RESOURCE_LIMITS = original_limits
        if had_init_duel:
            duel_package.init_duel = original_init_duel
        else:
            delattr(duel_package, "init_duel")
        if original_flask is None:
            sys.modules.pop("flask", None)
        else:
            sys.modules["flask"] = original_flask
        if original_flask_socketio is None:
            sys.modules.pop("flask_socketio", None)
        else:
            sys.modules["flask_socketio"] = original_flask_socketio

    assert len(constructor_calls) == 1
    assert len(init_calls) == 1
    socket_options = constructor_calls[0]
    assert socket_options["max_http_buffer_size"] == 16 * 1024
    assert socket_options["async_mode"] == "eventlet"
    assert socket_options["cors_allowed_origins"] == ["https://arena.example"]
    return True
