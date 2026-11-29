from __future__ import annotations

from typing import Any

import pytest

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live.game import LiveGame, Seat, Status
from fare_dodger.live.world import World
from fare_dodger.network.timetable import Timetable

CFG = LiveConfig(mode="tags", inspected_share=0.0)
FAR = (40000.0, 40000.0)

CLASSIC_KEYS = {
    "clock", "coffee", "delivery", "dodger", "dodgers", "events", "held_s", "hunters",
    "jail", "jailed", "marks", "message", "nearest_hunter_m", "next_ping_s", "package_here",
    "packages", "ping", "ping_every_s", "pings", "player", "remaining_s", "ride", "role",
    "runners", "seen", "stats", "status", "stop", "t", "vehicles", "waiting", "wallet", "won",
}  # fmt: skip
SPOT_KEYS = {
    "letter", "name", "kind", "near", "pos", "state", "progress", "by", "wet_left_s",
    "tagger", "distance_m",
}  # fmt: skip
TAGS_KEYS = {
    "to_win", "dried", "hold_s", "wet_s", "scrub_s", "radius_m", "ping_every_s", "spots", "here",
    "hunters", "route",
}  # fmt: skip


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def real(seconds: float) -> float:
    return CFG.time_scale * seconds


def duo(world: World) -> LiveGame:
    """A human Dodger and a human hunter (far away), no bot hunters."""
    game = LiveGame(world, CFG, seed=1, runners=[Seat("d", "Dee")], hunters=[Seat("h", "Hana")])
    game.hunters.agents = []
    game.humans["h"].traveller.pos = FAR
    return game


def spot_view(snap: dict[str, Any], letter: str = "A") -> dict[str, Any]:
    return next(s for s in snap["tags"]["spots"] if s["letter"] == letter)


def start_tag(game: LiveGame, seconds: float, letter: str = "A") -> None:
    assert game.tags is not None
    game.humans["d"].traveller.pos = game.tags.spot(letter).pos
    game.set_hold(True, "d")
    game.step(real(seconds))


def test_classic_snapshot_keys(world: World) -> None:
    game = LiveGame(world, LiveConfig(inspected_share=0.0), seed=1)
    snap = game.snapshot()
    assert set(snap) == CLASSIC_KEYS | {"mode", "tags"}
    assert snap["mode"] == "classic"
    assert snap["tags"] is None


def test_classic_events_have_no_extra_keys(world: World) -> None:
    game = LiveGame(world, LiveConfig(inspected_share=0.0), seed=1)
    game.drain_events()
    game._emit("note", "hello")
    assert game.snapshot()["events"] == [{"kind": "note", "text": "hello"}]


def test_tags_block_shape(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    snap = game.snapshot("d")
    assert snap["mode"] == "tags"
    tags = snap["tags"]
    assert set(tags) == TAGS_KEYS
    assert tags["to_win"] == game.tags.to_win
    assert tags["dried"] == 0
    assert (tags["hold_s"], tags["wet_s"], tags["scrub_s"]) == (3.0, 15.0, 3.0)
    assert tags["radius_m"] == 30.0
    assert tags["ping_every_s"] == 600
    assert tags["here"] is None
    assert tags["spots"]
    for s in tags["spots"]:
        assert set(s) == SPOT_KEYS
        assert s["state"] == "open"
        assert s["progress"] is None and s["by"] is None
        assert s["wet_left_s"] is None and s["tagger"] is None
        assert isinstance(s["distance_m"], int)
        assert len(s["pos"]) == 2


def test_dodger_sees_progress_hunter_sees_open(world: World) -> None:
    game = duo(world)
    start_tag(game, 1.5)
    mine = spot_view(game.snapshot("d"))
    assert mine["state"] == "tagging"
    assert mine["by"] == "Dee"
    assert 0.4 <= mine["progress"] <= 0.6
    assert mine["progress"] == round(mine["progress"], 2)
    theirs = spot_view(game.snapshot("h"))
    assert theirs["state"] == "open"
    assert theirs["progress"] is None and theirs["by"] is None
    assert theirs["tagger"] is None and theirs["wet_left_s"] is None


def test_here_tag_for_dodger_at_open_spot(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    assert game.snapshot("d")["tags"]["here"] is None
    game.humans["d"].traveller.pos = game.tags.spot("A").pos
    assert game.snapshot("d")["tags"]["here"] == {"spot": "A", "action": "tag", "progress": None}
    game.set_hold(True, "d")
    game.step(real(1.5))
    here = game.snapshot("d")["tags"]["here"]
    assert here["spot"] == "A" and here["action"] == "tag"
    assert 0.4 <= here["progress"] <= 0.6
    # The hunter far away has nothing here.
    assert game.snapshot("h")["tags"]["here"] is None


def test_wet_spot_and_scrub_here(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    start_tag(game, 3.5)
    wet = spot_view(game.snapshot("d"))
    assert wet["state"] == "wet"
    assert wet["tagger"] == "Dee"
    assert wet["by"] is None and wet["progress"] is None
    assert 0 < wet["wet_left_s"] <= 15.0
    assert wet["wet_left_s"] == round(wet["wet_left_s"], 1)
    # Hunters see wet spots.
    assert spot_view(game.snapshot("h"))["state"] == "wet"
    # The Dodger walks off, the hunter arrives and starts scrubbing.
    game.humans["d"].traveller.pos = FAR
    game.set_hold(False, "d")
    game.humans["h"].traveller.pos = game.tags.spot("A").pos
    assert game.snapshot("h")["tags"]["here"] == {"spot": "A", "action": "scrub", "progress": None}
    game.set_hold(True, "h")
    game.step(real(1.5))
    snap_h = game.snapshot("h")
    assert spot_view(snap_h)["state"] == "scrubbing"
    assert spot_view(snap_h)["by"] == "Hana"
    assert 0.4 <= spot_view(snap_h)["progress"] <= 0.6
    assert spot_view(snap_h)["wet_left_s"] is not None
    assert snap_h["tags"]["here"]["action"] == "scrub"
    # The Dodger far away has no action.
    assert game.snapshot("d")["tags"]["here"] is None


def test_scrubbed_label_fades(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    start_tag(game, 3.5)
    game.humans["d"].traveller.pos = FAR
    game.set_hold(False, "d")
    game.humans["h"].traveller.pos = game.tags.spot("A").pos
    game.set_hold(True, "h")
    game.step(real(3.5))
    game.set_hold(False, "h")
    for pid in ("d", "h"):
        assert spot_view(game.snapshot(pid))["state"] == "scrubbed"
    game.step(real(2.0))
    assert spot_view(game.snapshot("h"))["state"] == "scrubbed"
    game.step(real(4.0))
    assert spot_view(game.snapshot("h"))["state"] == "open"


def test_tag_done_event_data(world: World) -> None:
    game = duo(world)
    game.drain_events("d")
    game.drain_events("h")
    start_tag(game, 3.5)
    for pid in ("d", "h"):
        events = game.snapshot(pid)["events"]
        done = next(e for e in events if e["kind"] == "tag_done")
        assert done["spot"] == "A"
        assert done["by"] == "Dee"
        assert len(done["pos"]) == 2
        assert {"text", "dried", "to_win"} <= set(done)


def test_hunters_see_everything_after_the_round(world: World) -> None:
    game = duo(world)
    start_tag(game, 1.5)
    assert spot_view(game.snapshot("h"))["state"] == "open"
    game.status = Status.TIME_UP
    over = spot_view(game.snapshot("h"))
    assert over["state"] == "tagging"
    assert over["by"] == "Dee"
    assert game.snapshot("h")["tags"]["here"] is None
