from __future__ import annotations

import json

import pytest

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live.game import Event, LiveGame, Seat, Status
from fare_dodger.live.recap import (
    RECAP_EVERY_REAL_S,
    RECAP_MAX_EVENTS,
    RECAP_MAX_POINTS,
    Recap,
)
from fare_dodger.live.world import Point, World
from fare_dodger.network.timetable import Timetable

CFG = LiveConfig(mode="tags", inspected_share=0.0)
FAR = (40000.0, 40000.0)


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def real(seconds: float) -> float:
    return CFG.time_scale * seconds


def latlon(p: Point) -> list[float]:
    return [47.123456789 + p[1] * 1e-5, 19.123456789 + p[0] * 1e-5]


def people(n: int, i: int) -> list[tuple[str, str, str, Point]]:
    return [
        (f"k{k}", "dodger" if k % 2 else "hunter", f"P{k}", (float(i), float(k))) for k in range(n)
    ]


def duo(world: World) -> LiveGame:
    game = LiveGame(world, CFG, seed=1, runners=[Seat("d", "Dee")], hunters=[Seat("h", "Hana")])
    game.hunters.agents = []
    game.humans["h"].traveller.pos = FAR
    return game


def recaps(events: list[Event]) -> list[Event]:
    return [e for e in events if e.kind == "recap"]


# --- the pure recorder ---------------------------------------------------------------------


def test_samples_every_two_real_seconds() -> None:
    recap = Recap(CFG)
    for i in range(21):  # every real second for 20 s
        recap.sample(CFG.start_seconds + real(i), people(2, i))
    pts = recap.view(latlon, [])["tracks"][0]["points"]
    assert RECAP_EVERY_REAL_S == 2.0
    assert len(pts) == 11  # t = 0, 2, ..., 20


def test_a_long_track_is_halved() -> None:
    recap = Recap(CFG)
    for i in range(400):
        recap.sample(CFG.start_seconds + real(i * 2.0), people(3, i))
    view = recap.view(latlon, [])
    assert all(len(t["points"]) <= RECAP_MAX_POINTS for t in view["tracks"])
    # Halving keeps the first point and spreads the rest over the whole round.
    assert all(len(t["points"]) > RECAP_MAX_POINTS // 2 - 1 for t in view["tracks"])


def test_events_are_capped() -> None:
    recap = Recap(CFG)
    for i in range(RECAP_MAX_EVENTS + 25):
        recap.note(CFG.start_seconds + real(i), "tag_done", "A", (0.0, 0.0), "Dee")
    assert len(recap.view(latlon, [])["events"]) == RECAP_MAX_EVENTS


def test_view_coordinates_have_five_decimals() -> None:
    recap = Recap(CFG)
    recap.sample(CFG.start_seconds + real(1), people(2, 1))
    recap.note(CFG.start_seconds + real(1), "caught", None, (3.0, 4.0), "Dee")
    view = recap.view(latlon, [{"letter": "A", "pos": (1.0, 2.0), "state": "dry"}])
    coords = [p for t in view["tracks"] for p in t["points"]]
    coords += [e["pos"] for e in view["events"]] + [s["pos"] for s in view["spots"]]
    for lat, lon in coords:
        assert lat == round(lat, 5) and lon == round(lon, 5)


def test_worst_case_is_under_20_kb() -> None:
    recap = Recap(CFG)
    for i in range(1000):
        recap.sample(CFG.start_seconds + real(i * 2.0), people(8, i))
    for i in range(RECAP_MAX_EVENTS + 10):
        recap.note(CFG.start_seconds + real(i), "tag_scrubbed", "F", (9.0, 9.0), "Hunter bot 8")
    spots = [{"letter": c, "pos": (1.0, 2.0), "state": "dry"} for c in "ABCDEF"]
    assert len(json.dumps(recap.view(latlon, spots))) < 20_000


# --- in a round ----------------------------------------------------------------------------


def test_a_full_round_sends_one_recap_per_human(world: World) -> None:
    game = duo(world)
    game.step(CFG.end_seconds - game.t + 5)
    assert game.status is Status.TIME_UP
    for pid in ("d", "h"):
        sent = recaps(game.drain_events(pid))
        assert len(sent) == 1
        view = sent[0].data["recap"] if sent[0].data else {}
        assert {t["name"] for t in view["tracks"]} == {"Dee", "Hana"}
        assert {t["team"] for t in view["tracks"]} == {"dodger", "hunter"}
        assert len(json.dumps(view)) < 20_000
        assert view["spots"]
        assert 0 < view["length_s"] <= CFG.duration_minutes * 60 / CFG.time_scale + 1
    game.step(real(10))
    assert not recaps(game.drain_events("d"))


def test_no_recap_while_the_round_runs(world: World) -> None:
    game = duo(world)
    game.step(real(60))
    assert game.status is Status.RUNNING
    assert not recaps(game.drain_events("d")) and not recaps(game.drain_events("h"))
    assert "recap" not in json.dumps(game.snapshot("d"), default=str)


def test_a_scripted_tag_is_in_the_recap(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    game.dodger.pos = game.tags.spot("A").pos
    game.set_hold(True, "d")
    game.step(real(3.5))
    game.step(CFG.end_seconds - game.t + 5)
    sent = recaps(game.drain_events("h"))
    assert len(sent) == 1 and sent[0].data is not None
    events = sent[0].data["recap"]["events"]
    done = [e for e in events if e["kind"] == "tag_done"]
    assert len(done) == 1 and done[0]["spot"] == "A" and done[0]["by"] == "Dee"


def test_a_catch_ends_with_one_recap(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    game.step(real(5))
    game.humans["h"].traveller.pos = game.dodger.pos
    game.step(real(3))
    assert game.status is Status.CAUGHT
    for pid in ("d", "h"):
        sent = recaps(game.drain_events(pid))
        assert len(sent) == 1 and sent[0].data is not None
        assert any(e["kind"] == "caught" for e in sent[0].data["recap"]["events"])


def test_classic_sends_no_recap(world: World) -> None:
    game = LiveGame(world, LiveConfig(inspected_share=0.0), seed=1)
    assert game.recap is None
    game.hunters.agents = []
    game.step(game.cfg.end_seconds - game.t + 5)
    assert not recaps(game.drain_events())
