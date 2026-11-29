"""Regression tests for the review fixes on the Tags branch."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live.game import LiveGame, Seat
from fare_dodger.live.world import World
from fare_dodger.network.timetable import Timetable

CFG = LiveConfig(mode="tags", inspected_share=0.0)
FAR = (40000.0, 40000.0)


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def real(seconds: float) -> float:
    return CFG.time_scale * seconds


def game_with(world: World, dodgers: list[str], hunters: list[str]) -> LiveGame:
    game = LiveGame(
        world,
        CFG,
        seed=1,
        runners=[Seat(p, p.upper()) for p in dodgers],
        hunters=[Seat(p, p.upper()) for p in hunters],
    )
    game.hunters.agents = []
    for pid in hunters + dodgers:
        game.humans[pid].traveller.pos = FAR
    return game


def spot_a(game: LiveGame) -> Any:
    assert game.tags is not None
    return game.tags.spot("A")


def hold_at_a(game: LiveGame, pid: str, seconds: float) -> None:
    game.humans[pid].traveller.pos = spot_a(game).pos
    game.set_hold(True, pid)
    game.step(real(seconds))


def leave(game: LiveGame, pid: str) -> None:
    game.humans[pid].traveller.pos = FAR
    game.set_hold(False, pid)


# 1. ping interval per round --------------------------------------------------------------


def test_snapshot_carries_the_ping_interval_of_its_own_mode(world: World) -> None:
    tags = LiveGame(world, CFG, seed=1)
    classic = LiveGame(world, LiveConfig(inspected_share=0.0), seed=1)
    assert tags.snapshot()["ping_every_s"] == 600
    assert classic.snapshot()["ping_every_s"] == 120


# 2. the scrubbed window does not reveal a tag --------------------------------------------


def scrubbed_game(world: World) -> LiveGame:
    game = game_with(world, ["d"], ["h"])
    hold_at_a(game, "d", 3.5)
    leave(game, "d")
    hold_at_a(game, "h", 3.5)
    leave(game, "h")
    return game


def test_hunter_view_is_the_same_with_and_without_a_tag_in_the_scrubbed_window(
    world: World,
) -> None:
    plain = scrubbed_game(world)
    busy = scrubbed_game(world)
    assert busy.snapshot("h")["tags"]["spots"][0]["state"] == "scrubbed"
    for what, seconds in [("tag", 1.0), ("away", 1.0), ("wait", 1.0), ("wait", 2.0), ("wait", 1.0)]:
        if what == "tag":
            hold_at_a(busy, "d", seconds)
        else:
            if what == "away":
                leave(busy, "d")
            busy.step(real(seconds))
        plain.step(real(seconds))
        assert busy.snapshot("h")["tags"]["spots"] == plain.snapshot("h")["tags"]["spots"]


# 3. here uses the same eligibility as the hold ------------------------------------------


@pytest.mark.parametrize("field", ["held_until", "brewing_until"])
def test_here_is_empty_while_held_or_brewing(world: World, field: str) -> None:
    game = game_with(world, ["d"], ["h"])
    game.humans["d"].traveller.pos = spot_a(game).pos
    assert game.snapshot("d")["tags"]["here"] is not None
    setattr(game.humans["d"].traveller, field, 1e9)
    assert game.snapshot("d")["tags"]["here"] is None


# 4. a second person at the spot keeps their hold ----------------------------------------


def test_second_dodger_keeps_here_while_the_first_tags(world: World) -> None:
    game = game_with(world, ["d", "e"], ["h"])
    game.humans["e"].traveller.pos = spot_a(game).pos
    hold_at_a(game, "d", 0.5)
    assert game.snapshot("d")["tags"]["here"]["progress"] is not None
    assert game.snapshot("e")["tags"]["here"] == {"spot": "A", "action": "tag", "progress": None}
    assert game.snapshot("h")["tags"]["here"] is None


def test_second_hunter_keeps_here_while_the_first_scrubs(world: World) -> None:
    game = game_with(world, ["d"], ["h", "i"])
    hold_at_a(game, "d", 3.5)
    leave(game, "d")
    game.humans["i"].traveller.pos = spot_a(game).pos
    hold_at_a(game, "h", 0.5)
    assert game.snapshot("h")["tags"]["here"]["progress"] is not None
    assert game.snapshot("i")["tags"]["here"] == {"spot": "A", "action": "scrub", "progress": None}
    assert game.snapshot("d")["tags"]["here"] is None


def test_a_hunter_at_a_tagging_spot_learns_nothing(world: World) -> None:
    game = game_with(world, ["d"], ["h"])
    game.humans["h"].traveller.pos = spot_a(game).pos
    hold_at_a(game, "d", 0.5)
    assert game.snapshot("h")["tags"]["here"] is None


# 6. the event queue is capped -----------------------------------------------------------


def test_event_queue_is_capped_for_a_player_who_never_drains(world: World) -> None:
    game = game_with(world, ["d"], ["h"])
    for i in range(500):
        game._emit("note", f"n{i}")
        game._announce("note", f"a{i}", f"b{i}")
    for pid in ("d", "h"):
        events = game.humans[pid].events
        assert len(events) == 50
    assert game.humans["d"].events[-1].text == "a499"
    assert game.humans["h"].events[-1].text == "b499"


# 8. index.html attributes are separated ------------------------------------------------


def test_index_html_attributes_are_separated_by_a_space() -> None:
    html = Path("src/fare_dodger/live/static/index.html").read_text(encoding="utf-8")
    assert re.findall(r'"[A-Za-z-]+="', html) == []
    assert re.findall(r'<[^>]*="[^"]*"[A-Za-z-]+=', html) == []
