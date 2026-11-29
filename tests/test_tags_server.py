"""Tags in the server: mode per room, the 8 s plan phase and the hold message."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live.match import District
from fare_dodger.live.server import ACTION_TYPES, Limits, create_app, is_real_input
from fare_dodger.live.world import World
from fare_dodger.network.timetable import Timetable

from .test_live_resume import Clock, room_is_away, server_rooms, settle, until


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def app(world: World, clock: Clock | None = None, **cfg: Any) -> TestClient:
    live = LiveConfig(seed=5, **cfg)
    game = create_app(
        [District("Fixture", world)],
        live,
        Limits(idle_s=1000.0, max_per_ip=10),
        clock=clock or Clock(),
    )
    return TestClient(game, client=("172.18.0.3", 50000))


def solo(ws: Any, mode: Any = "absent") -> dict[str, Any]:
    hello: dict[str, Any] = {"type": "solo", "role": "dodger"}
    if mode != "absent":
        hello["mode"] = mode
    ws.send_json(hello)
    welcome: dict[str, Any] = ws.receive_json()
    assert welcome["type"] == "welcome"
    return welcome


def traveller(client: TestClient, code: str) -> Any:
    game = server_rooms(client)[code].match.game
    return next(iter(game.humans.values())).traveller


def test_tags_solo_has_an_eight_second_plan_phase(world: World) -> None:
    with app(world) as client, client.websocket_connect("/ws") as ws:
        solo(ws, "tags")
        snap = until(ws, "snapshot")
        assert 7.0 < snap["freeze_s"] <= 8.0
        assert snap["plan"] is True


@pytest.mark.parametrize("mode", ["classic", "absent"])
def test_classic_keeps_the_three_second_countdown(world: World, mode: str) -> None:
    with app(world) as client, client.websocket_connect("/ws") as ws:
        solo(ws, mode)
        snap = until(ws, "snapshot")
        assert 2.0 < snap["freeze_s"] <= 3.0
        assert snap["plan"] is False


def test_the_config_default_mode_is_used_without_a_mode(world: World) -> None:
    with app(world, mode="tags") as client, client.websocket_connect("/ws") as ws:
        solo(ws)
        assert until(ws, "snapshot")["plan"] is True


def test_an_unknown_mode_falls_back_to_the_config_default(world: World) -> None:
    with app(world) as client:
        for bad in ("nonsense", 7, ["tags"], None, "x" * 500):
            with client.websocket_connect("/ws") as ws:
                solo(ws, bad)
                assert until(ws, "snapshot")["plan"] is False


def test_a_ticket_is_bought_in_the_plan_phase_but_use_is_ignored(world: World) -> None:
    with app(world) as client, client.websocket_connect("/ws") as ws:
        welcome = solo(ws, "tags")
        first = until(ws, "snapshot")
        who = traveller(client, welcome["code"])
        money, tickets = who.money, who.tickets
        ws.send_json({"type": "ticket"})
        ws.send_json({"type": "use"})
        settle(client)
        assert who.tickets == tickets + 1
        assert who.money == money - LiveConfig().ticket_price_ft
        assert until(ws, "snapshot")["t"] == first["t"]  # the clock still waits


def test_classic_countdown_ignores_a_ticket(world: World) -> None:
    with app(world) as client, client.websocket_connect("/ws") as ws:
        welcome = solo(ws, "classic")
        until(ws, "snapshot")
        who = traveller(client, welcome["code"])
        ws.send_json({"type": "ticket"})
        settle(client)
        assert who.tickets == 0


@pytest.mark.parametrize(("mode", "marks"), [("tags", 1), ("classic", 0)])
def test_a_ping_is_allowed_in_the_plan_phase_only_in_tags(
    world: World, mode: str, marks: int
) -> None:
    with app(world) as client, client.websocket_connect("/ws") as ws:
        welcome = solo(ws, mode)
        until(ws, "snapshot")
        game = server_rooms(client)[welcome["code"]].match.game
        ws.send_json({"type": "mark", "pos": [47.5, 19.05]})
        settle(client)
        assert len(game.marks) == marks


def test_hold_reaches_the_traveller_and_is_released(world: World) -> None:
    with app(world, tag_plan_real_s=0.0) as client, client.websocket_connect("/ws") as ws:
        welcome = solo(ws, "tags")
        until(ws, "snapshot")
        who = traveller(client, welcome["code"])
        ws.send_json({"type": "hold", "on": True})
        settle(client)
        assert who.hold is True
        ws.send_json({"type": "hold", "on": False})
        settle(client)
        assert who.hold is False


def test_bad_hold_messages_are_ignored(world: World) -> None:
    with app(world, tag_plan_real_s=0.0) as client, client.websocket_connect("/ws") as ws:
        welcome = solo(ws, "tags")
        until(ws, "snapshot")
        who = traveller(client, welcome["code"])
        for on in ("yes", 1, None, [True]):
            ws.send_json({"type": "hold", "on": on})
        ws.send_json({"type": "hold"})
        settle(client)
        assert who.hold is False


def test_hold_is_cleared_when_the_socket_closes(world: World) -> None:
    with app(world, tag_plan_real_s=0.0) as client:
        with client.websocket_connect("/ws") as ws:
            welcome = solo(ws, "tags")
            until(ws, "snapshot")
            who = traveller(client, welcome["code"])
            ws.send_json({"type": "hold", "on": True})
            settle(client)
            assert who.hold is True
        room_is_away(client, welcome["code"])
        assert who.hold is False


def test_hold_on_is_input_and_hold_off_is_not() -> None:
    assert "hold" in ACTION_TYPES
    assert is_real_input({"type": "hold", "on": True})
    assert not is_real_input({"type": "hold", "on": False})
    assert not is_real_input({"type": "hold"})
    assert not is_real_input({"type": "hold", "on": "yes"})


def test_hold_on_resets_the_idle_clock_and_off_does_not(world: World) -> None:
    clock = Clock()
    with app(world, clock, tag_plan_real_s=0.0) as client, client.websocket_connect("/ws") as ws:
        welcome = solo(ws, "tags")
        until(ws, "snapshot")
        room = server_rooms(client)[welcome["code"]]
        clock.advance(10.0)
        ws.send_json({"type": "hold", "on": False})
        settle(client)
        assert room.last_input < clock.now
        ws.send_json({"type": "hold", "on": True})
        settle(client)
        assert room.last_input == clock.now


def test_the_lobby_and_the_room_show_the_mode(world: World) -> None:
    with app(world) as client:
        with client.websocket_connect("/ws") as host:
            host.send_json({"type": "create", "size": 2, "name": "Ann", "mode": "tags"})
            assert host.receive_json()["type"] == "welcome"
            assert until(host, "lobby")["mode"] == "tags"
            assert next(iter(server_rooms(client).values())).mode == "tags"
        with client.websocket_connect("/ws") as host:
            host.send_json({"type": "create", "size": 2, "name": "Bob"})
            assert host.receive_json()["type"] == "welcome"
            assert until(host, "lobby")["mode"] == "classic"


def test_a_created_tags_room_plans_for_eight_seconds(world: World) -> None:
    with app(world) as client, client.websocket_connect("/ws") as host:
        host.send_json({"type": "create", "size": 1, "name": "Ann", "mode": "tags"})
        assert host.receive_json()["type"] == "welcome"
        until(host, "lobby")
        host.send_json({"type": "start"})
        snap = until(host, "snapshot")
        assert snap["plan"] is True and 7.0 < snap["freeze_s"] <= 8.0


def test_a_hold_set_in_the_plan_phase_is_cleared_when_the_round_starts(world: World) -> None:
    clock = Clock()
    with app(world, clock) as client, client.websocket_connect("/ws") as ws:
        welcome = solo(ws, "tags")
        until(ws, "snapshot")
        who = traveller(client, welcome["code"])
        ws.send_json({"type": "hold", "on": True})
        settle(client)
        assert who.hold is True  # allowed while planning
        clock.advance(9.0)  # the 8 s plan is over
        settle(client)
        assert (who.hold, who.hold_anchor) == (False, None)


def test_coffee_is_accepted_in_the_plan_phase(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app(world) as client, client.websocket_connect("/ws") as ws:
        welcome = solo(ws, "tags")
        until(ws, "snapshot")
        game = server_rooms(client)[welcome["code"]].match.game
        calls: list[str | None] = []
        monkeypatch.setattr(game, "buy_coffee", lambda pid=None: calls.append(pid))
        ws.send_json({"type": "coffee"})
        settle(client)
        assert len(calls) == 1
