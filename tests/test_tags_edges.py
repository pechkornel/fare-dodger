"""Edge cases for Tags: hold in classic, tag progress, hunter privacy, money, input checks."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live.game import LiveGame, Seat, Status
from fare_dodger.live.match import District, Match
from fare_dodger.live.server import Limits, create_app
from fare_dodger.live.tags import SpotState
from fare_dodger.live.world import World
from fare_dodger.network.timetable import Timetable

from .test_live_resume import Clock, server_rooms, settle, until

CFG = LiveConfig(mode="tags", inspected_share=0.0)
CLASSIC = LiveConfig(inspected_share=0.0)
FAR = (40000.0, 40000.0)
ME = ("p", "you")


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def real(seconds: float) -> float:
    return CFG.time_scale * seconds


def duo(world: World) -> LiveGame:
    game = LiveGame(world, CFG, seed=1, runners=[Seat("d", "Dee")], hunters=[Seat("h", "Hana")])
    game.hunters.agents = []
    game.humans["h"].traveller.pos = FAR
    return game


def spot_state(game: LiveGame, letter: str = "A") -> SpotState:
    assert game.tags is not None
    return game.tags.spot(letter).state


# --- rules -----------------------------------------------------------------------------------


def test_hold_is_a_no_op_in_classic(world: World) -> None:
    game = LiveGame(world, CLASSIC, seed=1)
    game.set_hold(True)
    assert game.dodger.hold is False
    game.step(5.0)
    assert game.snapshot()["tags"] is None


def test_a_cancelled_tag_loses_its_progress(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    game.dodger.pos = game.tags.spot("A").pos
    game.set_hold(True, "d")
    game.step(real(CFG.tag_hold_real_s * 0.8))
    assert spot_state(game) is SpotState.TAGGING
    game.set_hold(False, "d")
    game.step(1.0)
    assert spot_state(game) is SpotState.OPEN
    game.set_hold(True, "d")
    game.step(real(CFG.tag_hold_real_s * 0.5))  # more than one hold in total, but not in one go
    assert spot_state(game) is SpotState.TAGGING
    assert game.tags.dried == 0


def test_a_wet_tag_counts_only_once_it_has_dried(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    game.dodger.pos = game.tags.spot("A").pos
    game.set_hold(True, "d")
    game.step(real(CFG.tag_hold_real_s + 1))
    assert spot_state(game) is SpotState.WET
    assert game.tags.dried == 0
    game.step(real(CFG.tag_wet_real_s - 3))
    assert game.tags.dried == 0
    game.step(real(5))
    assert spot_state(game) is SpotState.DRY
    assert game.tags.dried == 1


# --- visibility ------------------------------------------------------------------------------


def test_a_hunter_snapshot_never_shows_a_tag_in_progress(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    game.dodger.pos = game.tags.spot("A").pos
    game.set_hold(True, "d")
    game.step(real(1.5))
    assert spot_state(game) is SpotState.TAGGING
    snap = game.snapshot("h")
    assert "tagging" not in json.dumps(snap)
    assert "Dee" not in json.dumps(snap["tags"])
    assert snap["tags"]["here"] is None
    assert all(s["progress"] is None and s["by"] is None for s in snap["tags"]["spots"])


def test_a_hunter_gets_no_tag_started_or_cancelled_event(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    game.dodger.pos = game.tags.spot("A").pos
    game.set_hold(True, "d")
    game.step(real(1.5))
    game.set_hold(False, "d")
    game.step(1.0)
    got = [e.kind for e in game.drain_events("h")]
    assert "tag_started" not in got and "tag_cancelled" not in got


def test_a_hunter_sees_a_wet_spot_with_its_tagger(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    game.dodger.pos = game.tags.spot("A").pos
    game.set_hold(True, "d")
    game.step(real(CFG.tag_hold_real_s + 1))
    spot = next(s for s in game.snapshot("h")["tags"]["spots"] if s["letter"] == "A")
    assert spot["state"] == "wet"
    assert spot["tagger"] == "Dee"


# --- money -----------------------------------------------------------------------------------


def match_of(world: World) -> Match:
    cfg = LiveConfig(mode="tags", inspected_share=0.0, regulation_rounds=20)
    return Match([District("A", world)], cfg, seed=3, size=1)


def test_tags_done_still_pay_in_a_lost_round(world: World) -> None:
    match = match_of(world)
    start = match.cfg.start_money_ft
    for runner in match.game.runners:
        runner.tags_done = 1
    match.game.status = Status.TIME_UP
    match.update()
    assert match.view("you")["money"]["earned"] == 900 + 300
    assert match.bank[ME] == start + 900 + 300


def test_a_round_is_paid_only_once(world: World) -> None:
    match = match_of(world)
    match.game.status = Status.TIME_UP
    match.update()
    after = match.bank[ME]
    match.update()
    match.update()
    assert match.bank[ME] == after


def test_the_loss_pay_stops_climbing_at_its_maximum(world: World) -> None:
    match = match_of(world)
    cfg = match.cfg
    for _ in range(12):
        match.game.status = Status.TIME_UP
        match.update()
        match.next_round()
    assert match.view("you")["money"]["bank"] <= cfg.tag_money_max_ft
    match.game.status = Status.TIME_UP
    match.update()
    assert match.view("you")["money"]["earned"] <= cfg.tag_loss_max_ft


# --- server ----------------------------------------------------------------------------------


def app(world: World, **cfg: Any) -> TestClient:
    game = create_app(
        [District("Fixture", world)],
        LiveConfig(seed=5, **cfg),
        Limits(idle_s=1000.0, max_per_ip=10),
        clock=Clock(),
    )
    return TestClient(game, client=("172.18.0.3", 50000))


def test_hold_in_a_classic_room_does_nothing(world: World) -> None:
    with app(world) as client, client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "solo", "role": "dodger", "mode": "classic"})
        welcome = ws.receive_json()
        until(ws, "snapshot")
        ws.send_json({"type": "hold", "on": True})
        settle(client)
        game = server_rooms(client)[welcome["code"]].match.game
        assert next(iter(game.humans.values())).traveller.hold is False


@pytest.mark.parametrize("bad", [5, None, [], {"a": 1}, "TAGS", "", "tags "])
def test_create_with_a_bad_mode_uses_the_config_default(world: World, bad: Any) -> None:
    with app(world) as client, client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "create", "size": 1, "name": "Ann", "mode": bad})
        welcome = ws.receive_json()
        assert welcome["type"] == "welcome"
        assert server_rooms(client)[welcome["code"]].mode == "classic"
