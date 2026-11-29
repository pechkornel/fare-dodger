"""Edge rules of the first-minute feature: route refresh limits, no leak, tutorial input."""

from __future__ import annotations

import json
from typing import Any

import pytest

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live import route_hint
from fare_dodger.live.game import LiveGame, Seat, Status
from fare_dodger.live.recap import RECAP_MAX_EVENTS, RECAP_MAX_POINTS, Recap
from fare_dodger.live.route_hint import (
    ROUTE_MAX_POINTS,
    ROUTE_MIN_GAP_REAL_S,
    ROUTE_MOVE_M,
    ROUTE_REFRESH_REAL_S,
    HintLeg,
    RouteHint,
    RouteHints,
    Target,
    _budgets,
    suggest,
    thin,
)
from fare_dodger.live.world import World
from fare_dodger.network.timetable import Timetable

from .test_live_resume import Clock, app, server_rooms, until

CFG = LiveConfig(mode="tags", inspected_share=0.0)
SCALE = CFG.time_scale
T0 = 27000.0
POS = (0.0, 0.0)
TARGETS = [Target("A", 0, (500.0, 0.0)), Target("B", 1, (900.0, 0.0))]


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


# --- route hint refresh rules --------------------------------------------------------------


def fake_hint(
    t: float, origin: tuple[float, float], spot: str, trip: int | None, dep: int
) -> RouteHint:
    walk = HintLeg("walk", (origin, origin), int(t), int(t) + 30)
    if trip is None:
        return RouteHint(spot, origin, t, t + 30, (walk,))
    ride = HintLeg("ride", (origin, origin), int(t) + dep, int(t) + 400, trip=trip)
    return RouteHint(spot, origin, t, t + 450, (walk, ride, walk))


class Fake:
    """Stands in for ``suggest``; ``None`` as ``trip`` gives a walk-only hint."""

    def __init__(self, trip: int | None = 7, dep: int = 200) -> None:
        self.calls, self.trip, self.dep = 0, trip, dep

    def __call__(
        self, world: World, cfg: LiveConfig, pos: Any, t: float, targets: list[Target]
    ) -> RouteHint | None:
        self.calls += 1
        if not targets:
            return None
        return fake_hint(t, pos, targets[0].letter, self.trip, self.dep)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Fake:
    f = Fake()
    monkeypatch.setattr(route_hint, "suggest", f)
    return f


def get(h: RouteHints, t: float, **kw: Any) -> RouteHint | None:
    args = {"pos": POS, "targets": TARGETS, "riding": None, "waiting": None, **kw}
    return h.get("p", args["pos"], t, args["targets"], args["riding"], args["waiting"])


def test_the_refresh_follows_the_time_scale(world: World, fake: Fake) -> None:
    h = RouteHints(world, LiveConfig(mode="tags", time_scale=30.0))
    get(h, T0)
    get(h, T0 + (ROUTE_REFRESH_REAL_S - 0.1) * 30.0)
    assert fake.calls == 1
    get(h, T0 + ROUTE_REFRESH_REAL_S * 30.0)
    assert fake.calls == 2


def test_exactly_the_move_limit_does_not_recompute(world: World, fake: Fake) -> None:
    h = RouteHints(world, CFG)
    get(h, T0)
    get(h, T0 + 2 * SCALE, pos=(ROUTE_MOVE_M, 0.0))
    assert fake.calls == 1


def test_moving_while_riding_the_hint_trip_never_recomputes(world: World, fake: Fake) -> None:
    h = RouteHints(world, CFG)
    first = get(h, T0)
    for i in range(1, 5):
        moved = get(h, T0 + i * 3 * SCALE, pos=(i * 5000.0, 0.0), riding=7)
        assert moved is first
    assert fake.calls == 1


def test_riding_the_hint_trip_still_drops_a_spot_that_left_the_targets(
    world: World, fake: Fake
) -> None:
    h = RouteHints(world, CFG)
    get(h, T0)
    get(h, T0 + 2 * SCALE, riding=7, targets=[TARGETS[1]])
    assert fake.calls == 2


def test_a_ride_leaving_exactly_now_is_not_yet_missed(world: World, fake: Fake) -> None:
    fake.dep = 20
    h = RouteHints(world, CFG)
    get(h, T0)
    get(h, T0 + 20)  # dep == t: still catchable
    assert fake.calls == 1
    get(h, T0 + 21)  # dep < t
    assert fake.calls == 2


def test_waiting_for_a_different_trip_counts_as_missed(world: World, fake: Fake) -> None:
    fake.dep = 20
    h = RouteHints(world, CFG)
    get(h, T0)
    get(h, T0 + 30, waiting=99)
    assert fake.calls == 2


def test_a_walk_only_hint_has_no_missed_ride(world: World, monkeypatch: Any) -> None:
    f = Fake(trip=None)
    monkeypatch.setattr(route_hint, "suggest", f)
    h = RouteHints(world, CFG)
    get(h, T0)
    get(h, T0 + (ROUTE_REFRESH_REAL_S - 0.5) * SCALE)
    assert f.calls == 1


def test_without_a_hint_it_waits_for_the_refresh_unless_a_target_is_new(
    world: World, fake: Fake
) -> None:
    h = RouteHints(world, CFG)
    assert get(h, T0, targets=[]) is None
    assert get(h, T0 + 2 * SCALE, targets=[]) is None  # nothing new, not yet 6 s
    assert fake.calls == 1
    assert get(h, T0 + ROUTE_REFRESH_REAL_S * SCALE, targets=[]) is None
    assert fake.calls == 2


def test_the_min_gap_beats_every_other_rule(world: World, fake: Fake) -> None:
    h = RouteHints(world, CFG)
    get(h, T0)
    just_under = T0 + ROUTE_MIN_GAP_REAL_S * SCALE - 0.01
    get(h, just_under, targets=[], pos=(9999.0, 0.0), riding=99, waiting=1)
    assert fake.calls == 1


@pytest.mark.parametrize(
    ("sizes", "cap"),
    [([3, 3], 80), ([100, 100, 100], 80), ([200, 2, 2], 80), ([2] * 50, 80), ([500, 500], 10)],
)
def test_budgets_give_every_path_two_points_and_respect_the_cap(sizes: list[int], cap: int) -> None:
    out = _budgets(sizes, cap)
    assert len(out) == len(sizes)
    assert all(b >= 2 for b in out)
    if sum(sizes) <= cap:
        assert out == sizes
    elif 2 * len(sizes) <= cap:
        assert sum(out) <= cap


@pytest.mark.parametrize("n", [-5, 0, 1])
def test_thin_never_goes_below_two_points(n: int) -> None:
    pts = [(float(i), 0.0) for i in range(30)]
    assert thin(pts, n) == [pts[0], pts[-1]]


def test_suggest_has_no_hint_when_no_station_is_found(world: World, monkeypatch: Any) -> None:
    monkeypatch.setattr(world, "nearest_node", lambda *a, **k: None)
    assert suggest(world, CFG, POS, T0, TARGETS) is None


def test_every_station_pair_stays_within_the_point_cap(world: World) -> None:
    for a in range(world.tt.n_nodes):
        for b in range(world.tt.n_nodes):
            hint = suggest(world, CFG, world.node_xy[a], T0, [Target("A", b, world.node_xy[b])])
            if hint is not None:
                assert sum(len(leg.path) for leg in hint.legs) <= ROUTE_MAX_POINTS
                assert hint.arrive >= T0


# --- no leak -------------------------------------------------------------------------------


def duo(world: World) -> LiveGame:
    game = LiveGame(world, CFG, seed=1, runners=[Seat("d", "Dee")], hunters=[Seat("h", "Hana")])
    game.hunters.agents = []
    game.humans["h"].traveller.pos = (40000.0, 40000.0)
    return game


def test_a_hunter_route_ignores_where_the_dodger_stands(world: World) -> None:
    base = duo(world)
    expected = base.snapshot("h")["tags"]["route"]
    assert expected is not None
    for dodger_pos in [(0.0, 0.0), base.humans["h"].traveller.pos, (-3000.0, 2000.0)]:
        game = duo(world)
        game.humans["d"].traveller.pos = dodger_pos
        assert game.snapshot("h")["tags"]["route"] == expected


def test_a_dodger_route_ignores_a_hunter_standing_on_a_spot(world: World) -> None:
    far = (40000.0, 40000.0)
    base = duo(world)
    base.humans["d"].traveller.pos = far
    expected = base.snapshot("d")["tags"]["route"]
    game = duo(world)
    game.humans["d"].traveller.pos = far
    assert game.tags is not None
    game.humans["h"].traveller.pos = game.tags.spots[0].pos
    assert game.snapshot("d")["tags"]["route"] == expected


def test_no_recap_event_after_a_tag_while_the_round_runs(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    game.humans["d"].traveller.pos = game.tags.spot("A").pos
    game.set_hold(True, "d")
    game.step(3.5 * SCALE)
    assert game.status is Status.RUNNING
    for pid in ("d", "h"):
        assert all(e.kind != "recap" for e in game.drain_events(pid))
        assert "recap" not in json.dumps(game.snapshot(pid), default=str)


# --- recap bounds --------------------------------------------------------------------------


def test_the_first_events_are_the_ones_kept() -> None:
    recap = Recap(CFG)
    for i in range(RECAP_MAX_EVENTS + 5):
        recap.note(CFG.start_seconds + i * SCALE, "tag_done", f"S{i}", (0.0, 0.0), None)
    spots = [e["spot"] for e in recap.view(lambda p: [0.0, 0.0], [])["events"]]
    assert spots == [f"S{i}" for i in range(RECAP_MAX_EVENTS)]


def test_track_keys_number_each_team_and_hide_ids() -> None:
    recap = Recap(CFG)
    people = [
        ("secret-1", "dodger", "A", (0.0, 0.0)),
        ("secret-2", "dodger", "B", (1.0, 1.0)),
        ("secret-3", "hunter", "C", (2.0, 2.0)),
    ]
    recap.sample(CFG.start_seconds, people)
    view = recap.view(lambda p: [p[0], p[1]], [])
    assert [t["key"] for t in view["tracks"]] == ["d0", "d1", "h0"]
    assert "secret" not in json.dumps(view)


def test_tracks_stay_bounded_over_a_very_long_round() -> None:
    recap = Recap(CFG)
    for i in range(5000):
        recap.sample(CFG.start_seconds + i * SCALE, [("k", "dodger", "A", (float(i), 0.0))])
    pts = recap.view(lambda p: [p[0], 0.0], [])["tracks"][0]["points"]
    assert 0 < len(pts) <= RECAP_MAX_POINTS
    assert pts[0] == [0.0, 0.0]


def test_an_empty_recap_is_valid() -> None:
    view = Recap(CFG).view(lambda p: [0.0, 0.0], [])
    assert view == {"length_s": 0, "tracks": [], "events": [], "spots": []}


# --- tutorial input ------------------------------------------------------------------------


def hello(ws: Any, **extra: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    ws.send_json({"type": "solo", "name": "Tess", **extra})
    welcome = ws.receive_json()
    return welcome, until(ws, "snapshot")


def test_a_tutorial_ignores_role_mode_and_rounds(world: World) -> None:
    with app(world, Clock()) as client, client.websocket_connect("/ws") as ws:
        welcome, snap = hello(ws, tutorial=True, role="hunter", mode="classic", rounds=5)
        room = server_rooms(client)[welcome["code"]]
        assert snap["match"]["mode"] == "tags"
        assert snap["match"]["role"] == "dodger"
        assert room.match.game.cfg.mode == "tags"
        assert room.match.game.cfg.tag_spots == 1


def test_create_cannot_make_a_tutorial_room(world: World) -> None:
    with app(world, Clock()) as client, client.websocket_connect("/ws") as ws:
        ws.send_json({"type": "create", "name": "Tess", "tutorial": True})
        welcome = ws.receive_json()
        assert server_rooms(client)[welcome["code"]].tutorial is False


@pytest.mark.parametrize("bad", [0, 1, "True", [], {}, 1.0])
def test_non_bool_tutorial_keeps_the_requested_role(world: World, bad: object) -> None:
    with app(world, Clock()) as client, client.websocket_connect("/ws") as ws:
        welcome, snap = hello(ws, tutorial=bad, mode="tags", role="hunter")
        room = server_rooms(client)[welcome["code"]]
        assert room.tutorial is False
        assert snap["room"]["tutorial"] is False
        assert snap["match"]["role"] == "hunter"
