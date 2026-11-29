"""The tutorial room: a solo hello with ``"tutorial": true`` plays one guided round."""

from __future__ import annotations

from typing import Any

import pytest

from fare_dodger.config import NetworkConfig
from fare_dodger.live.game import Status
from fare_dodger.live.server import ROUND_BREAK_S, TUTORIAL_RULES
from fare_dodger.live.world import World
from fare_dodger.network.timetable import Timetable

from .test_live_resume import Clock, app, server_rooms, settle, until


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def solo(ws: Any, **extra: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    ws.send_json({"type": "solo", "role": "hunter", "name": "Tess", **extra})
    welcome = ws.receive_json()
    return welcome, until(ws, "snapshot")


def test_a_tutorial_solo_is_one_spot_one_bot_and_a_plan_phase(world: World) -> None:
    with app(world, Clock()) as client, client.websocket_connect("/ws") as ws:
        welcome, snap = solo(ws, tutorial=True)  # asks for the hunter side: ignored
        room = server_rooms(client)[welcome["code"]]
        game = room.match.game
        assert room.tutorial is True and snap["room"]["tutorial"] is True
        assert snap["plan"] is True
        assert game.cfg.mode == "tags" and game.cfg.tag_spots == 1
        assert game.cfg.bot_walk_factor == TUTORIAL_RULES["bot_walk_factor"]
        assert game.tags is not None and [s.letter for s in game.tags.spots] == ["A"]
        assert len(game.hunters.agents) == 1
        assert snap["match"]["mode"] == "tags"
        assert snap["match"]["role"] == "dodger"


def test_a_normal_solo_is_not_a_tutorial(world: World) -> None:
    with app(world) as client, client.websocket_connect("/ws") as ws:
        _, snap = solo(ws)
        assert snap["room"]["tutorial"] is False


@pytest.mark.parametrize("bad", ["yes", 1, "true", None])
def test_a_tutorial_that_is_not_a_real_bool_is_a_normal_solo(world: World, bad: object) -> None:
    with app(world) as client, client.websocket_connect("/ws") as ws:
        welcome, snap = solo(ws, tutorial=bad)
        assert snap["room"]["tutorial"] is False
        assert server_rooms(client)[welcome["code"]].tutorial is False


def test_a_tutorial_never_starts_a_second_round(world: World) -> None:
    clock = Clock()
    with app(world, clock) as client, client.websocket_connect("/ws") as ws:
        welcome, _ = solo(ws, tutorial=True)
        room = server_rooms(client)[welcome["code"]]
        match, game = room.match, room.match.game
        game.status = Status.TIME_UP  # the round is over
        clock.advance(1.0)
        settle(client)
        assert match.round_recorded
        clock.advance(ROUND_BREAK_S + 5)
        settle(client)
        assert room.match.game is game
        ws.send_json({"type": "next"})
        settle(client)
        assert room.match.game is game
        last = until(ws, "snapshot")
        assert last["room"]["next_round_in"] is None and last["room"]["tutorial"] is True


def test_a_normal_tags_solo_does_start_the_next_round(world: World) -> None:
    clock = Clock()
    with app(world, clock) as client, client.websocket_connect("/ws") as ws:
        welcome, _ = solo(ws, mode="tags")
        room = server_rooms(client)[welcome["code"]]
        game = room.match.game
        game.status = Status.TIME_UP
        clock.advance(1.0)
        settle(client)
        clock.advance(ROUND_BREAK_S + 5)
        settle(client)
        assert room.match.game is not game
