"""Resume after a dropped connection: the welcome token, the grace period and the solo pause."""

from __future__ import annotations

import contextlib
import threading
import time
from collections.abc import Callable
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live.districts import DistrictPool
from fare_dodger.live.game import Keys
from fare_dodger.live.match import District
from fare_dodger.live.server import Limits, create_app
from fare_dodger.live.world import World
from fare_dodger.network.timetable import Timetable

REFUSED = "That game has ended or your place was given to a bot."


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


class Clock:
    """A fake monotonic clock: time only moves when a test says so."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def app(world: World, clock: Clock | None = None, **limits: Any) -> TestClient:
    """A server on a fake clock: nothing expires unless the test advances ``clock``."""
    cfg = LiveConfig(seed=5, freeze_s=0.0)
    game = create_app([District("Fixture", world)], cfg, Limits(**limits), clock=clock or Clock())
    # The peer is a private address, like the tunnel container: its CF-Connecting-IP counts.
    return TestClient(game, client=("172.18.0.3", 50000))


def server_rooms(client: TestClient) -> dict[str, Any]:
    rooms: dict[str, Any] = cast(FastAPI, client.app).state.rooms
    return rooms


def settle(client: TestClient, ticks: int = 2) -> None:
    """Wait until every room has run its loop ``ticks`` more times, so it has read the clock."""
    rooms = list(server_rooms(client).values())
    start = {r.code: r.ticks for r in rooms}
    live = server_rooms(client)
    wait_for(lambda: all(r.code not in live or r.ticks >= start[r.code] + ticks for r in rooms))


def until(ws: Any, kind: str, limit: int = 400) -> dict[str, Any]:
    for _ in range(limit):
        msg: dict[str, Any] = ws.receive_json()
        if msg["type"] == kind:
            return msg
    pytest.fail(f"no {kind} message")


def wait_for(check: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return
        time.sleep(0.02)
    pytest.fail("condition not met in time")


def health(client: TestClient) -> dict[str, Any]:
    data: dict[str, Any] = client.get("/healthz").json()
    return data


def resume(ws: Any, welcome: dict[str, Any], token: str | None = None) -> None:
    ws.send_json({"type": "resume", "code": welcome["code"], "token": token or welcome["token"]})


def test_welcome_comes_first_for_create_join_and_solo(world: World) -> None:
    with app(world, max_per_ip=5) as client:
        with client.websocket_connect("/ws") as host:
            host.send_json({"type": "create", "size": 2, "name": "Ann"})
            hello = host.receive_json()
            assert hello["type"] == "welcome" and hello["code"] and hello["pid"]
            assert len(hello["token"]) >= 16
            assert host.receive_json()["type"] == "lobby"
            with client.websocket_connect("/ws") as guest:
                guest.send_json({"type": "join", "code": hello["code"], "name": "Bob"})
                welcome = guest.receive_json()
                assert welcome["type"] == "welcome" and welcome["code"] == hello["code"]
                assert welcome["pid"] != hello["pid"] and welcome["token"] != hello["token"]
        with client.websocket_connect("/ws") as solo:
            solo.send_json({"type": "solo", "role": "dodger"})
            assert solo.receive_json()["type"] == "welcome"
            assert solo.receive_json()["type"] == "snapshot"


def test_resume_in_the_grace_keeps_the_seat(world: World) -> None:
    with app(world, resume_s=5.0, max_per_ip=5) as client:
        with client.websocket_connect("/ws") as host:
            host.send_json({"type": "create", "size": 1, "name": "Ann"})
            welcome = host.receive_json()
            with client.websocket_connect("/ws") as guest:
                guest.send_json({"type": "join", "code": welcome["code"], "name": "Bob"})
                until(guest, "lobby")
                host.send_json({"type": "start"})
                before = until(host, "snapshot")
                until(guest, "snapshot")
                # Both sockets close: both seats are held, neither goes to a bot.
        assert health(client) == {"ok": True, "rooms": 1, "players": 2}
        with client.websocket_connect("/ws") as back:
            resume(back, welcome)
            again = back.receive_json()
            assert again["type"] == "welcome"
            assert again["pid"] == welcome["pid"] and again["token"] == welcome["token"]
            after = until(back, "snapshot")
            assert after["role"] == before["role"]
            assert after["match"]["round"] == before["match"]["round"]
            assert after["room"]["players"] == 2
            assert until(back, "snapshot")["type"] == "snapshot"  # and they keep coming


def test_wrong_token_and_unknown_room_are_refused(world: World) -> None:
    with app(world, resume_s=5.0) as client, client.websocket_connect("/ws") as first:
        first.send_json({"type": "create", "size": 1, "name": "Ann"})
        welcome = first.receive_json()
        with client.websocket_connect("/ws") as bad:
            resume(bad, welcome, token="not-the-token")
            assert bad.receive_json() == {"type": "error", "message": REFUSED}
        with client.websocket_connect("/ws") as unknown:
            unknown.send_json({"type": "resume", "code": "ZZZZ", "token": welcome["token"]})
            assert unknown.receive_json() == {"type": "error", "message": REFUSED}
        with client.websocket_connect("/ws") as odd:
            odd.send_json({"type": "resume", "code": welcome["code"], "token": "café"})
            assert odd.receive_json() == {"type": "error", "message": REFUSED}


def test_resume_after_the_grace_is_refused_and_an_empty_room_closes(world: World) -> None:
    clock = Clock()
    with app(world, clock, resume_s=60.0) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "create", "size": 1, "name": "Ann"})
            welcome = ws.receive_json()
        room_is_away(client, welcome["code"])
        clock.advance(59.0)
        settle(client)
        assert health(client)["rooms"] == 1  # still inside the grace
        clock.advance(2.0)
        settle(client)
        assert health(client)["rooms"] == 0
        with client.websocket_connect("/ws") as late:
            resume(late, welcome)
            assert late.receive_json() == {"type": "error", "message": REFUSED}


def test_after_the_grace_a_bot_plays_the_seat(world: World) -> None:
    clock = Clock()
    with (
        app(world, clock, resume_s=60.0, max_per_ip=5) as client,
        client.websocket_connect("/ws") as host,
        client.websocket_connect("/ws") as guest,
    ):
        host.send_json({"type": "create", "size": 1, "name": "Ann"})
        welcome = host.receive_json()
        guest.send_json({"type": "join", "code": welcome["code"], "name": "Bob"})
        until(guest, "lobby")
        host.send_json({"type": "start"})
        assert until(guest, "snapshot")["room"]["players"] == 2
        room = server_rooms(client)[welcome["code"]]
        host.close()
        room_is_away(client, welcome["code"], 1)
        clock.advance(61.0)
        settle(client)
        assert list(room.members) != [] and welcome["pid"] not in room.members
        # A bot has the seat now: a Dodger stays listed but is driven by a bot, a Hunter is gone.
        ann = room.match.game.humans.get(welcome["pid"])
        assert ann is None or (ann.runner is not None and ann.runner.bot is not None)
        with client.websocket_connect("/ws") as late:
            resume(late, welcome)
            assert late.receive_json()["message"] == REFUSED
        assert health(client)["rooms"] == 1  # Bob is still there
        guest.send_json({"type": "leave"})
        wait_for(lambda: health(client)["rooms"] == 0)  # nobody is: the room closes


def test_the_old_socket_closing_after_a_resume_does_not_mark_the_player_away(
    world: World,
) -> None:
    clock = Clock()
    with (
        app(world, clock, resume_s=60.0, idle_s=1e6) as client,
        client.websocket_connect("/ws") as old,
    ):
        old.send_json({"type": "create", "size": 1, "name": "Ann"})
        welcome = old.receive_json()
        with client.websocket_connect("/ws") as new:
            resume(new, welcome)
            assert new.receive_json()["type"] == "welcome"
            room = server_rooms(client)[welcome["code"]]
            member = room.members[welcome["pid"]]
            old.close()  # the replaced socket goes away now, the new one stays
            settle(client)  # the server has read that close by now
            assert member.away_since is None
            clock.advance(1000.0)  # far beyond the grace: an away mark would drop the seat
            settle(client)
            assert health(client) == {"ok": True, "rooms": 1, "players": 1}
            assert room.members.get(welcome["pid"]) is member


def test_a_solo_game_does_not_advance_while_its_player_is_away(world: World) -> None:
    clock = Clock()
    with app(world, clock, resume_solo_s=1000.0, idle_s=1000.0) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "solo", "role": "dodger"})
            welcome = ws.receive_json()
            until(ws, "snapshot")
            game = server_rooms(client)[welcome["code"]].match.game
            ws.send_json({"type": "keys", "up": True})
            settle(client)
            before = game.t
            clock.advance(1.0)
            settle(client)
            assert game.t > before  # a connected game runs on the (fake) clock
        room_is_away(client, welcome["code"])
        settle(client)  # a tick that began before the close has finished
        frozen = game.t
        clock.advance(50.0)
        settle(client)
        assert game.t == frozen  # a long time away, and not one step taken
        with client.websocket_connect("/ws") as back:
            resume(back, welcome)
            assert back.receive_json()["type"] == "welcome"
            clock.advance(1.0)
            settle(client)
            assert game.t > frozen  # and it runs again once the player is back


def test_leave_drops_the_player_at_once(world: World) -> None:
    with app(world, resume_s=30.0, max_per_ip=5) as client:
        with client.websocket_connect("/ws") as host:
            host.send_json({"type": "create", "size": 1, "name": "Ann"})
            code = host.receive_json()["code"]
            with client.websocket_connect("/ws") as guest:
                guest.send_json({"type": "join", "code": code, "name": "Bob"})
                until(guest, "lobby")
                guest.send_json({"type": "leave"})

                def only_ann() -> bool:
                    lobby = until(host, "lobby")
                    return sum(len(t["players"]) for t in lobby["teams"]) == 1

                for _ in range(20):
                    if only_ann():
                        break
                else:
                    pytest.fail("Bob stayed in the lobby")
            host.send_json({"type": "leave"})
            wait_for(lambda: health(client)["rooms"] == 0, timeout=2.0)
        with client.websocket_connect("/ws") as solo:
            solo.send_json({"type": "solo", "role": "hunter"})
            welcome = solo.receive_json()
            until(solo, "snapshot")
            solo.send_json({"type": "leave"})
            wait_for(lambda: health(client)["rooms"] == 0, timeout=2.0)
        with client.websocket_connect("/ws") as late:
            resume(late, welcome)
            assert late.receive_json()["message"] == REFUSED


def test_resume_is_not_refused_by_the_per_ip_cap(world: World) -> None:
    here = {"cf-connecting-ip": "203.0.113.7"}
    there = {"cf-connecting-ip": "198.51.100.9"}  # a phone that changed network
    with app(world, max_per_ip=1, resume_s=5.0) as client:
        with client.websocket_connect("/ws", headers=here) as ws:
            ws.send_json({"type": "create", "size": 1, "name": "Ann"})
            welcome = ws.receive_json()
        with client.websocket_connect("/ws", headers=here) as other:
            other.send_json({"type": "create", "size": 1, "name": "Bob"})
            assert "already in 1 games" in other.receive_json()["message"]
        with client.websocket_connect("/ws", headers=here) as same:
            resume(same, welcome)
            assert same.receive_json()["type"] == "welcome"
        with client.websocket_connect("/ws", headers=there) as moved:
            resume(moved, welcome)
            assert moved.receive_json()["type"] == "welcome"


# --- solo grace, leave hello, eviction -----------------------------------------------------


def room_is_away(client: TestClient, code: str, count: int | None = None) -> None:
    """Wait until the server saw the closed sockets of a room (``count`` of them, or all)."""

    def check() -> bool:
        members = list(server_rooms(client)[code].members.values())
        away = [m for m in members if m.away_since is not None]
        return len(away) == (len(members) if count is None else count)

    wait_for(check)


def test_solo_grace_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FARE_DODGER_RESUME_SOLO_S", raising=False)
    assert Limits.from_env().resume_solo_s == 120.0
    monkeypatch.setenv("FARE_DODGER_RESUME_SOLO_S", "7.5")
    assert Limits.from_env().resume_solo_s == 7.5


def test_a_paused_solo_room_waits_for_the_solo_grace(world: World) -> None:
    clock = Clock()
    with app(world, clock, resume_s=60.0, resume_solo_s=120.0, idle_s=1000.0) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "solo", "role": "dodger"})
            welcome = ws.receive_json()
            until(ws, "snapshot")
        room_is_away(client, welcome["code"])
        clock.advance(119.0)  # past the multiplayer grace, inside the solo one
        settle(client)
        assert health(client)["rooms"] == 1
        clock.advance(2.0)
        settle(client)
        assert health(client)["rooms"] == 0
        with client.websocket_connect("/ws") as late:
            resume(late, welcome)
            assert late.receive_json()["message"] == REFUSED


def test_a_leave_hello_frees_the_seat_and_the_per_address_count(world: World) -> None:
    here = {"cf-connecting-ip": "203.0.113.7"}
    with app(world, max_per_ip=1) as client:
        with client.websocket_connect("/ws", headers=here) as ws:
            ws.send_json({"type": "create", "size": 1, "name": "Ann"})
            welcome = ws.receive_json()
        room_is_away(client, welcome["code"])
        with client.websocket_connect("/ws", headers=here) as blocked:
            blocked.send_json({"type": "create", "size": 1, "name": "Bob"})
            assert "already in 1 games" in blocked.receive_json()["message"]
        with client.websocket_connect("/ws") as bye:
            bye.send_json({"type": "leave", "code": welcome["code"], "token": welcome["token"]})
            assert bye.receive_json() == {"type": "left"}
            with pytest.raises(WebSocketDisconnect):
                bye.receive_json()
        wait_for(lambda: health(client)["rooms"] == 0)
        with client.websocket_connect("/ws", headers=here) as again:
            again.send_json({"type": "create", "size": 1, "name": "Cy"})
            assert again.receive_json()["type"] == "welcome"


def test_a_leave_hello_with_a_wrong_token_just_closes(world: World) -> None:
    with app(world) as client, client.websocket_connect("/ws") as first:
        first.send_json({"type": "create", "size": 1, "name": "Ann"})
        welcome = first.receive_json()
        with client.websocket_connect("/ws") as bad:
            bad.send_json({"type": "leave", "code": welcome["code"], "token": "wrong"})
            with pytest.raises(WebSocketDisconnect):
                bad.receive_json()  # no error message, no toast
        settle(client)
        assert health(client) == {"ok": True, "rooms": 1, "players": 1}


def make_away_room(client: TestClient, clock: Clock, name: str) -> str:
    """Create a one-seat room, drop its socket and return its code once the server saw it."""
    with client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "create", "size": 1, "name": name})
        code: str = ws.receive_json()["code"]
    room_is_away(client, code)
    clock.advance(31.0)  # past half the 60 s grace, so the room may be evicted
    return code


def test_a_full_server_evicts_the_room_that_has_been_away_longest(world: World) -> None:
    clock = Clock()
    with app(world, clock, max_matches=2, max_per_ip=9, resume_s=100.0) as client:
        first = make_away_room(client, clock, "Ann")
        second = make_away_room(client, clock, "Bob")
        # Both past half the 100 s grace (87 s and 56 s away), neither past the grace, so
        # both may be evicted and the server has to pick the one away longest.
        clock.advance(25.0)
        settle(client)
        assert first in server_rooms(client) and second in server_rooms(client)
        with client.websocket_connect("/ws") as new:
            new.send_json({"type": "create", "size": 1, "name": "Cy"})
            assert new.receive_json()["type"] == "welcome"
            assert first not in server_rooms(client)
            assert second in server_rooms(client)
            assert len(server_rooms(client)) == 2


def test_a_room_is_evicted_only_after_half_its_grace(world: World) -> None:
    clock = Clock()
    with app(world, clock, max_matches=1, max_per_ip=9, resume_s=60.0) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "create", "size": 1, "name": "Ann"})
            code: str = ws.receive_json()["code"]
        room_is_away(client, code)
        clock.advance(1.0)
        with client.websocket_connect("/ws") as new:
            new.send_json({"type": "create", "size": 1, "name": "Bob"})
            assert "full" in new.receive_json()["message"]
        assert code in server_rooms(client)
        clock.advance(29.0)  # half of the 60 s multiplayer grace
        with client.websocket_connect("/ws") as new:
            new.send_json({"type": "create", "size": 1, "name": "Cy"})
            assert new.receive_json()["type"] == "welcome"
        assert code not in server_rooms(client)


def test_a_solo_room_is_evicted_only_after_half_the_solo_grace(world: World) -> None:
    clock = Clock()
    limits: dict[str, Any] = {"max_matches": 1, "max_per_ip": 9, "resume_s": 60.0}
    with app(world, clock, resume_solo_s=120.0, idle_s=1000.0, **limits) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "solo", "role": "dodger"})
            code: str = ws.receive_json()["code"]
            until(ws, "snapshot")
        room_is_away(client, code)
        clock.advance(31.0)  # past half the multiplayer grace, not half the solo one
        with client.websocket_connect("/ws") as new:
            new.send_json({"type": "create", "size": 1, "name": "Bob"})
            assert "full" in new.receive_json()["message"]
        assert code in server_rooms(client)
        clock.advance(29.0)  # 60 s away: half of the 120 s solo grace
        with client.websocket_connect("/ws") as new:
            new.send_json({"type": "create", "size": 1, "name": "Cy"})
            assert new.receive_json()["type"] == "welcome"
        assert code not in server_rooms(client)


def test_a_room_with_a_connected_member_is_never_evicted(world: World) -> None:
    clock = Clock()
    with (
        app(world, clock, max_matches=1, max_per_ip=9) as client,
        client.websocket_connect("/ws") as host,
    ):
        host.send_json({"type": "create", "size": 1, "name": "Ann"})
        welcome = host.receive_json()
        with client.websocket_connect("/ws") as guest:
            guest.send_json({"type": "join", "code": welcome["code"], "name": "Bob"})
            until(guest, "lobby")
        room_is_away(client, welcome["code"], 1)
        clock.advance(50.0)  # Bob has been away a long time, Ann is right here
        with client.websocket_connect("/ws") as new:
            new.send_json({"type": "create", "size": 1, "name": "Cy"})
            assert "full" in new.receive_json()["message"]
        assert welcome["code"] in server_rooms(client)


def test_a_replaced_socket_is_closed_with_4001_replaced(world: World) -> None:
    with app(world) as client, client.websocket_connect("/ws") as old:
        old.send_json({"type": "create", "size": 1, "name": "Ann"})
        welcome = old.receive_json()
        with client.websocket_connect("/ws") as new:
            resume(new, welcome)
            assert new.receive_json()["type"] == "welcome"
            with pytest.raises(WebSocketDisconnect) as closed:
                while True:
                    old.receive_json()
            assert closed.value.code == 4001
            assert closed.value.reason == "replaced"


def test_a_leave_on_a_replaced_socket_does_not_drop_the_player(world: World) -> None:
    with app(world) as client, client.websocket_connect("/ws") as old:
        old.send_json({"type": "create", "size": 1, "name": "Ann"})
        welcome = old.receive_json()
        with client.websocket_connect("/ws") as new:
            resume(new, welcome)
            assert new.receive_json()["type"] == "welcome"
            with contextlib.suppress(Exception):
                old.send_json({"type": "leave"})
            settle(client)  # the room loop ran after the leave was sent
            assert health(client) == {"ok": True, "rooms": 1, "players": 1}
            room = next(iter(server_rooms(client).values()))
            assert room.members[welcome["pid"]].away_since is None


def test_welcome_says_how_long_the_seat_is_held(world: World) -> None:
    with app(world, resume_s=33.0, resume_solo_s=77.0, max_per_ip=9) as client:
        with client.websocket_connect("/ws") as solo:
            solo.send_json({"type": "solo", "role": "dodger"})
            welcome = solo.receive_json()
            assert welcome["grace_s"] == 77.0
        with client.websocket_connect("/ws") as back:
            resume(back, welcome)
            assert back.receive_json()["grace_s"] == 77.0
        with client.websocket_connect("/ws") as host:
            host.send_json({"type": "create", "size": 1, "name": "Ann"})
            hosted = host.receive_json()
            assert hosted["grace_s"] == 33.0  # a lobby, no match yet
            with client.websocket_connect("/ws") as guest:
                guest.send_json({"type": "join", "code": hosted["code"], "name": "Bob"})
                assert guest.receive_json()["grace_s"] == 33.0
                host.send_json({"type": "start"})
                until(guest, "snapshot")
                with client.websocket_connect("/ws") as again:
                    resume(again, hosted)
                    assert again.receive_json()["grace_s"] == 33.0  # two players in a match


def test_a_solo_welcome_carries_the_solo_grace_while_the_district_loads(world: World) -> None:
    # The bug: the solo welcome went out before the match began (the first district loads in
    # the background), so it said the multiplayer grace and the client gave up too early.
    gate = threading.Event()

    def slow(_: int) -> World:
        gate.wait(10)
        return world

    pool = DistrictPool(["Slow"], slow)
    limits = Limits(resume_s=33.0, resume_solo_s=77.0, max_per_ip=9)
    client = TestClient(create_app(pool, LiveConfig(seed=5), limits))
    with client, client.websocket_connect("/ws") as solo:
        solo.send_json({"type": "solo", "role": "dodger"})
        welcome = solo.receive_json()
        gate.set()
        assert welcome["grace_s"] == 77.0
        until(solo, "snapshot")


def test_an_away_host_hands_the_room_to_a_connected_player_after_ten_seconds(
    world: World,
) -> None:
    clock = Clock()
    with (
        app(world, clock, resume_s=1000.0, max_per_ip=9) as client,
        client.websocket_connect("/ws") as host,
        client.websocket_connect("/ws") as guest,
    ):
        host.send_json({"type": "create", "size": 1, "name": "Ann"})
        welcome = host.receive_json()
        guest.send_json({"type": "join", "code": welcome["code"], "name": "Bob"})
        guest_pid = guest.receive_json()["pid"]
        room = server_rooms(client)[welcome["code"]]
        host.close()
        room_is_away(client, welcome["code"], 1)
        clock.advance(9.0)
        settle(client)
        assert room.host == welcome["pid"]  # not yet
        clock.advance(2.0)
        settle(client)
        assert room.host == guest_pid
        for _ in range(20):  # the lobby is sent again, now saying you are the host
            if until(guest, "lobby")["host"]:
                break
        else:
            pytest.fail("the new host was never told")


def test_an_away_host_stays_host_when_nobody_else_is_connected(world: World) -> None:
    clock = Clock()
    with app(world, clock, resume_s=1000.0) as client:
        with client.websocket_connect("/ws") as host:
            host.send_json({"type": "create", "size": 1, "name": "Ann"})
            welcome = host.receive_json()
        room_is_away(client, welcome["code"])
        clock.advance(60.0)
        settle(client)
        assert server_rooms(client)[welcome["code"]].host == welcome["pid"]


def test_only_real_input_moves_the_idle_clock(world: World) -> None:
    clock = Clock()
    with app(world, clock, resume_solo_s=500.0, idle_s=1000.0) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "solo", "role": "dodger"})
            welcome = ws.receive_json()
            until(ws, "snapshot")
            ws.send_json({"type": "use"})
            ws.send_json({"type": "keys", "up": True})
            settle(client)
            room = server_rooms(client)[welcome["code"]]
            typed = room.last_input
        room_is_away(client, welcome["code"])
        clock.advance(100.0)
        settle(client)
        assert room.last_input == typed  # a paused room is not "input"
        with client.websocket_connect("/ws") as back:
            resume(back, welcome)
            assert back.receive_json()["type"] == "welcome"
            until(back, "snapshot")
            assert room.last_input == typed  # nor is a resume


def test_junk_and_an_all_false_keys_message_do_not_move_the_idle_clock(world: World) -> None:
    clock = Clock()
    with app(world, clock, idle_s=1000.0) as client, client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "solo", "role": "dodger"})
        welcome = ws.receive_json()
        until(ws, "snapshot")
        room = server_rooms(client)[welcome["code"]]
        start = room.last_input
        clock.advance(5.0)
        settle(client)
        ws.send_json({"type": "x"})
        ws.send_json({"type": "keys"})  # what the client sends after a resume or a page hide
        ws.send_json({"type": "keys", "up": False, "sprint": False, "bearing": 1.5})
        ws.send_json({"nothing": True})
        ws.send_json({"type": ["use"]})
        settle(client)
        assert room.last_input == start
        ws.send_json({"type": "keys", "up": True})
        wait_for(lambda: room.last_input == clock.now)
        clock.advance(5.0)
        ws.send_json({"type": "keys", "sprint": True})
        wait_for(lambda: room.last_input == clock.now)


def test_the_idle_limit_still_closes_a_paused_solo_room_that_it_reaches_first(
    world: World,
) -> None:
    clock = Clock()
    # In a match the idle limit is five times idle_s: 50 s, before the 500 s solo grace.
    with app(world, clock, resume_solo_s=500.0, idle_s=10.0) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "solo", "role": "dodger"})
            welcome = ws.receive_json()
            until(ws, "snapshot")
        room_is_away(client, welcome["code"])
        clock.advance(40.0)
        settle(client)
        assert health(client)["rooms"] == 1
        clock.advance(11.0)
        settle(client)
        assert health(client)["rooms"] == 0


def test_overlong_codes_and_tokens_are_refused(world: World) -> None:
    with app(world) as client, client.websocket_connect("/ws") as first:
        first.send_json({"type": "create", "size": 1, "name": "Ann"})
        welcome = first.receive_json()
        padded = f"  {welcome['code']}    "  # 10 characters: would match once stripped
        with client.websocket_connect("/ws") as long_code:
            long_code.send_json({"type": "resume", "code": padded, "token": welcome["token"]})
            assert long_code.receive_json() == {"type": "error", "message": REFUSED}
        with client.websocket_connect("/ws") as long_token:
            long_token.send_json({"type": "resume", "code": welcome["code"], "token": "x" * 65})
            assert long_token.receive_json() == {"type": "error", "message": REFUSED}
        with client.websocket_connect("/ws") as bye:
            bye.send_json({"type": "leave", "code": padded, "token": welcome["token"]})
            with pytest.raises(WebSocketDisconnect):
                bye.receive_json()  # ignored: no left, no error
        settle(client)
        assert health(client) == {"ok": True, "rooms": 1, "players": 1}


def test_an_away_player_stands_still_in_multiplayer(world: World) -> None:
    clock = Clock()
    with (
        app(world, clock, resume_s=1000.0, max_per_ip=9) as client,
        client.websocket_connect("/ws") as host,
        client.websocket_connect("/ws") as guest,
    ):
        host.send_json({"type": "create", "size": 1, "name": "Ann"})
        welcome = host.receive_json()
        guest.send_json({"type": "join", "code": welcome["code"], "name": "Bob"})
        guest_pid = guest.receive_json()["pid"]
        host.send_json({"type": "start"})
        until(guest, "snapshot")
        guest.send_json({"type": "keys", "up": True, "left": True})
        game = server_rooms(client)[welcome["code"]].match.game
        wait_for(lambda: game.humans[guest_pid].keys.up)  # the server has the keys
        guest.close()
        room_is_away(client, welcome["code"], 1)
        assert game.humans[guest_pid].keys == Keys()
        assert not game.humans[welcome["pid"]].keys.up  # the other player is untouched


def test_a_paused_solo_game_shifts_its_countdown_and_round_break(world: World) -> None:
    clock = Clock()
    with app(world, clock, resume_solo_s=1000.0, idle_s=1000.0) as client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "solo", "role": "dodger"})
            welcome = ws.receive_json()
            until(ws, "snapshot")
            room = server_rooms(client)[welcome["code"]]
            # Not touched by the loop until a round is recorded, so safe to set from here.
            room.round_over_at = 5000.0
            frozen_until = room.frozen_until
        room_is_away(client, welcome["code"])
        settle(client)
        clock.advance(30.0)
        settle(client)
        assert room.frozen_until == frozen_until + 30.0
        assert room.round_over_at == 5030.0


def test_rooms_count_against_the_address_that_created_them(world: World) -> None:
    a = {"cf-connecting-ip": "203.0.113.7"}
    b = {"cf-connecting-ip": "198.51.100.9"}
    with app(world, max_per_ip=2, resume_s=1000.0) as client:
        welcomes = []
        for name in ("Ann", "Ann2"):
            with client.websocket_connect("/ws", headers=a) as ws:
                ws.send_json({"type": "create", "size": 1, "name": name})
                welcomes.append(ws.receive_json())
        # Both come back from another network and stay there.
        with (
            client.websocket_connect("/ws", headers=b) as first,
            client.websocket_connect("/ws", headers=b) as second,
        ):
            resume(first, welcomes[0])
            resume(second, welcomes[1])
            assert first.receive_json()["type"] == "welcome"
            assert second.receive_json()["type"] == "welcome"
            with client.websocket_connect("/ws", headers=a) as third:
                third.send_json({"type": "create", "size": 1, "name": "Ann3"})
                assert "already in 2 games" in third.receive_json()["message"]
            with client.websocket_connect("/ws", headers=b) as mine:
                mine.send_json({"type": "create", "size": 1, "name": "Bob"})
                assert mine.receive_json()["type"] == "welcome"


def test_a_create_refused_by_the_address_cap_closes_no_other_room(world: World) -> None:
    x = {"cf-connecting-ip": "203.0.113.7"}
    y = {"cf-connecting-ip": "198.51.100.9"}
    clock = Clock()
    with app(world, clock, max_matches=2, max_per_ip=1) as client:
        with client.websocket_connect("/ws", headers=y) as away:
            away.send_json({"type": "create", "size": 1, "name": "Yan"})
            welcome = away.receive_json()
        room_is_away(client, welcome["code"])
        clock.advance(1000.0)
        with client.websocket_connect("/ws", headers=x) as here:
            here.send_json({"type": "create", "size": 1, "name": "Xia"})
            assert here.receive_json()["type"] == "welcome"
            with client.websocket_connect("/ws", headers=x) as again:
                again.send_json({"type": "create", "size": 1, "name": "Xia2"})
                assert "already in 1 games" in again.receive_json()["message"]
            assert welcome["code"] in server_rooms(client)
            with client.websocket_connect("/ws", headers=y) as back:
                resume(back, welcome)
                assert back.receive_json()["type"] == "welcome"


TOO_MANY = "Too many tries from this connection. Wait a minute and try again."


def hello_from(client: TestClient, address: str, kind: str = "resume") -> dict[str, Any]:
    """Send one resume or leave hello with a wrong token from ``address``; return the reply.

    A leave with a token that matches nothing just closes: that returns ``{"type": "closed"}``.
    """
    with client.websocket_connect("/ws", headers={"cf-connecting-ip": address}) as ws:
        ws.send_json({"type": kind, "code": "ZZZZ", "token": "wrong"})
        try:
            return cast(dict[str, Any], ws.receive_json())
        except WebSocketDisconnect:
            return {"type": "closed"}


def test_limit_defaults() -> None:
    assert Limits().resume_attempts == 30
    assert Limits().resume_window_s == 60.0


def test_resume_attempts_are_limited_per_address(world: World) -> None:
    with app(world, resume_attempts=2, max_per_ip=5) as client:
        address = "203.0.113.7"
        refused = {"type": "error", "message": REFUSED}
        assert hello_from(client, address) == refused
        assert hello_from(client, address) == refused
        assert hello_from(client, address) == {"type": "error", "message": TOO_MANY}
        # The server is fine, and another address is not affected.
        assert health(client)
        assert hello_from(client, "203.0.113.8") == refused
        with client.websocket_connect("/ws", headers={"cf-connecting-ip": address}) as ws:
            ws.send_json({"type": "create", "size": 1, "name": "Ann"})
            assert ws.receive_json()["type"] == "welcome"


def test_the_limit_window_ends(world: World) -> None:
    clock = Clock()
    with app(world, clock, resume_attempts=1, resume_window_s=60.0) as client:
        address = "203.0.113.7"
        assert hello_from(client, address)["message"] == REFUSED
        assert hello_from(client, address)["message"] == TOO_MANY
        clock.advance(60.0)
        assert hello_from(client, address)["message"] == REFUSED


def test_leave_hellos_share_the_budget(world: World) -> None:
    with app(world, resume_attempts=2) as client:
        address = "203.0.113.7"
        assert hello_from(client, address, "leave") == {"type": "closed"}
        assert hello_from(client, address, "leave") == {"type": "closed"}
        assert hello_from(client, address)["message"] == TOO_MANY
        assert hello_from(client, address, "leave")["message"] == TOO_MANY


def test_the_limit_groups_ipv6_by_64(world: World) -> None:
    with app(world, resume_attempts=1) as client:
        assert hello_from(client, "2001:db8:1:2::1")["message"] == REFUSED
        assert hello_from(client, "2001:db8:1:2::2")["message"] == TOO_MANY
        assert hello_from(client, "2001:db8:1:3::1")["message"] == REFUSED


def test_valid_resumes_count_but_work_inside_the_limit(world: World) -> None:
    with app(world, resume_attempts=3, max_per_ip=5, resume_s=30.0) as client:
        address = {"cf-connecting-ip": "203.0.113.7"}
        with client.websocket_connect("/ws", headers=address) as host:
            host.send_json({"type": "create", "size": 1, "name": "Ann"})
            welcome = host.receive_json()
            # Three valid resumes use the whole budget (the create is not counted).
            for _ in range(3):
                with client.websocket_connect("/ws", headers=address) as again:
                    resume(again, welcome)
                    assert until(again, "welcome")["code"] == welcome["code"]
            with client.websocket_connect("/ws", headers=address) as fourth:
                resume(fourth, welcome)
                assert fourth.receive_json() == {"type": "error", "message": TOO_MANY}
