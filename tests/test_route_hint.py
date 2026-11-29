from __future__ import annotations

import pytest

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live import route_hint
from fare_dodger.live.route_hint import (
    ROUTE_BUDGET_PER_S,
    ROUTE_MAX_POINTS,
    ROUTE_MIN_GAP_REAL_S,
    ROUTE_MOVE_M,
    ROUTE_REFRESH_REAL_S,
    HintLeg,
    RouteBudget,
    RouteHint,
    RouteHints,
    Target,
    suggest,
    thin,
)
from fare_dodger.live.world import World, distance
from fare_dodger.network.timetable import Timetable

CFG = LiveConfig(mode="tags")
SCALE = CFG.time_scale
T0 = 27000.0
NORTH, CENTRAL, MARKET, SOUTH, PARK = 4, 1, 3, 6, 5


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def target(world: World, letter: str, node: int) -> Target:
    return Target(letter, node, world.node_xy[node])


def test_ride_path_ends_at_the_stop_points(world: World) -> None:
    trip = next(t for t in range(world.tt.n_trips) if world.stops(t) == [4, 1, 3, 6])
    pattern = world.trip_pattern[trip]
    path = world.ride_path(pattern, 0, 3)
    assert path[0] == world.stop_point(pattern, 0)
    assert path[-1] == world.stop_point(pattern, 3)
    mid = world.ride_path(pattern, 1, 2)
    assert mid[0] == world.stop_point(pattern, 1)
    assert mid[-1] == world.stop_point(pattern, 2)
    assert len(path) >= len(mid)


def test_suggest_picks_the_earliest_arrival_then_the_letter(world: World) -> None:
    pos = world.node_xy[NORTH]
    near, far = target(world, "B", CENTRAL), target(world, "A", SOUTH)
    hint = suggest(world, CFG, pos, T0, [far, near])
    assert hint is not None
    assert hint.spot == "B"
    twin = suggest(world, CFG, pos, T0, [target(world, "D", CENTRAL), target(world, "C", CENTRAL)])
    assert twin is not None
    assert twin.spot == "C"


def test_suggest_walk_only_for_a_target_next_door(world: World) -> None:
    pos = world.node_xy[NORTH]
    spot = (pos[0] + 120.0, pos[1])
    hint = suggest(world, CFG, pos, T0, [Target("A", NORTH, spot)])
    assert hint is not None
    assert [leg.kind for leg in hint.legs] == ["walk"]
    assert hint.legs[0].path[0] == pos
    assert hint.legs[0].path[-1] == spot
    assert hint.arrive > T0


def test_suggest_far_target_rides(world: World) -> None:
    pos = world.node_xy[NORTH]
    hint = suggest(world, CFG, pos, T0, [target(world, "C", SOUTH)])
    assert hint is not None
    rides = [leg for leg in hint.legs if leg.kind == "ride"]
    assert rides
    ride = rides[0]
    assert ride.trip is not None
    assert ride.route == "2"
    assert ride.mode
    assert ride.headsign
    assert ride.from_name == "North"
    assert ride.to_name
    assert ride.board is not None
    assert ride.dep >= T0
    assert hint.legs[-1].path[-1] == world.node_xy[SOUTH]
    assert hint.origin == pos
    assert hint.t == T0


def test_suggest_none_within_tag_radius(world: World) -> None:
    pos = world.node_xy[CENTRAL]
    near = Target("A", CENTRAL, (pos[0] + CFG.tag_radius_m - 5.0, pos[1]))
    assert suggest(world, CFG, pos, T0, [near]) is None


def test_suggest_none_without_targets(world: World) -> None:
    assert suggest(world, CFG, world.node_xy[NORTH], T0, []) is None


def test_suggest_caps_the_points(world: World) -> None:
    hint = suggest(world, CFG, world.node_xy[NORTH], T0, [target(world, "C", SOUTH)])
    assert hint is not None
    assert sum(len(leg.path) for leg in hint.legs) <= ROUTE_MAX_POINTS
    assert all(len(leg.path) >= 2 for leg in hint.legs)


def test_thin_keeps_the_ends_and_caps_the_count() -> None:
    pts = [(float(i), 0.0) for i in range(100)]
    out = thin(pts, 10)
    assert len(out) == 10
    assert out[0] == pts[0]
    assert out[-1] == pts[-1]
    assert out == sorted(out)
    assert thin(pts[:5], 10) == pts[:5]
    assert thin(pts, 2) == [pts[0], pts[-1]]


# --- RouteHints ----------------------------------------------------------------------------


def fake_hint(
    t: float, origin: tuple[float, float], spot: str = "A", trip: int | None = None, dep: int = 200
) -> RouteHint:
    legs = (
        HintLeg("walk", (origin, origin), int(t), int(t) + 30),
        HintLeg("ride", (origin, origin), int(t) + dep, int(t) + 400, trip=trip),
        HintLeg("walk", (origin, origin), int(t) + 400, int(t) + 450),
    )
    return RouteHint(spot, origin, t, t + 450, legs)


class Counter:
    def __init__(self, trip: int | None = 7, dep: int = 200) -> None:
        self.calls = 0
        self.trip = trip
        self.dep = dep

    def __call__(
        self,
        world: World,
        cfg: LiveConfig,
        pos: tuple[float, float],
        t: float,
        targets: list[Target],
    ) -> RouteHint | None:
        self.calls += 1
        letters = [x.letter for x in targets]
        return fake_hint(t, pos, letters[0], self.trip, self.dep) if letters else None


@pytest.fixture
def counter(monkeypatch: pytest.MonkeyPatch) -> Counter:
    c = Counter()
    monkeypatch.setattr(route_hint, "suggest", c)
    return c


def hints(world: World) -> RouteHints:
    return RouteHints(world, CFG)


POS = (0.0, 0.0)
TARGETS = [Target("A", 0, (500.0, 0.0)), Target("B", 1, (900.0, 0.0))]


def get(h: RouteHints, t: float, pos=POS, targets=TARGETS, riding=None, waiting=None):  # type: ignore[no-untyped-def]
    return h.get("p", pos, t, targets, riding, waiting)


def test_no_recompute_inside_the_refresh_window(world: World, counter: Counter) -> None:
    h = hints(world)
    first = get(h, T0)
    assert get(h, T0 + 2 * SCALE) is first
    assert get(h, T0 + (ROUTE_REFRESH_REAL_S - 0.5) * SCALE) is first
    assert counter.calls == 1


def test_recompute_after_the_refresh_window(world: World, counter: Counter) -> None:
    h = hints(world)
    get(h, T0)
    get(h, T0 + ROUTE_REFRESH_REAL_S * SCALE)
    assert counter.calls == 2


def test_recompute_after_moving_far(world: World, counter: Counter) -> None:
    h = hints(world)
    get(h, T0)
    get(h, T0 + 2 * SCALE, pos=(ROUTE_MOVE_M - 1.0, 0.0))
    assert counter.calls == 1
    get(h, T0 + 3 * SCALE, pos=(ROUTE_MOVE_M + 1.0, 0.0))
    assert counter.calls == 2


def test_recompute_when_the_spot_leaves_the_targets(world: World, counter: Counter) -> None:
    h = hints(world)
    get(h, T0)
    get(h, T0 + 2 * SCALE, targets=[TARGETS[1]])
    assert counter.calls == 2


def test_recompute_when_a_target_appears_and_there_is_no_hint(
    world: World, counter: Counter
) -> None:
    h = hints(world)
    assert get(h, T0, targets=[]) is None
    assert get(h, T0 + 0.5 * SCALE, targets=TARGETS) is None  # inside the min gap
    assert counter.calls == 1
    assert get(h, T0 + 2 * SCALE, targets=TARGETS) is not None
    assert counter.calls == 2


def test_recompute_after_the_first_ride_left_without_the_player(
    world: World, counter: Counter
) -> None:
    counter.dep = 20
    h = hints(world)
    get(h, T0)
    get(h, T0 + 15)  # the ride leaves at T0 + 20
    assert counter.calls == 1
    get(h, T0 + 30)
    assert counter.calls == 2


def test_waiting_for_the_trip_keeps_the_hint(world: World, counter: Counter) -> None:
    counter.dep = 20
    h = hints(world)
    get(h, T0)
    get(h, T0 + 30, waiting=7)
    assert counter.calls == 1


def test_riding_the_hint_trip_keeps_the_hint(world: World, counter: Counter) -> None:
    h = hints(world)
    get(h, T0)
    get(h, T0 + 100 * SCALE, riding=7)
    assert counter.calls == 1


def test_riding_another_trip_recomputes(world: World, counter: Counter) -> None:
    h = hints(world)
    get(h, T0)
    get(h, T0 + 2 * SCALE, riding=99)
    assert counter.calls == 2


def test_riding_off_the_hint_recomputes_once_until_alighting(
    world: World, counter: Counter
) -> None:
    h = hints(world)
    get(h, T0)
    for sec in range(2, 60):
        get(h, T0 + sec * SCALE, riding=99)
    assert counter.calls == 2  # the first plan and one off-hint recompute
    get(h, T0 + 61 * SCALE)  # alighted
    assert counter.calls == 3


def test_never_twice_inside_the_min_gap(world: World, counter: Counter) -> None:
    h = hints(world)
    get(h, T0)
    gap = ROUTE_MIN_GAP_REAL_S * SCALE
    get(h, T0 + 0.5 * gap, targets=[TARGETS[1]], pos=(500.0, 0.0), riding=99)
    assert counter.calls == 1
    get(h, T0 + gap, targets=[TARGETS[1]], pos=(500.0, 0.0), riding=99)
    assert counter.calls == 2


def test_keys_are_independent_per_player(world: World, counter: Counter) -> None:
    h = hints(world)
    h.get("p", POS, T0, TARGETS, None, None)
    h.get("q", POS, T0, TARGETS, None, None)
    assert counter.calls == 2


def test_drop_forgets_a_player(world: World, counter: Counter) -> None:
    h = hints(world)
    get(h, T0)
    h.drop("p")
    get(h, T0 + SCALE)
    assert counter.calls == 2


def test_distance_helper_is_the_world_one() -> None:
    assert distance((0.0, 0.0), (3.0, 4.0)) == 5.0


# --- Budget --------------------------------------------------------------------------------


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_budget_allows_the_rate_then_refills() -> None:
    clock = Clock()
    budget = RouteBudget(5, clock)
    assert sum(budget.take() for _ in range(20)) == 5
    clock.now += 0.5
    assert sum(budget.take() for _ in range(20)) == 2
    clock.now += 10.0
    assert sum(budget.take() for _ in range(20)) == 5  # never more than the burst


def test_many_players_in_one_second_stay_inside_the_budget(world: World, counter: Counter) -> None:
    clock = Clock()
    h = RouteHints(world, CFG, RouteBudget(ROUTE_BUDGET_PER_S, clock))
    players = [f"p{i}" for i in range(3 * ROUTE_BUDGET_PER_S)]
    first = {k: h.get(k, POS, T0, TARGETS, None, None) for k in players}
    assert counter.calls == ROUTE_BUDGET_PER_S
    assert sum(v is not None for v in first.values()) == ROUTE_BUDGET_PER_S
    # The rest ask again a moment later and are served as the budget refills.
    clock.now += 1.0
    again = {k: h.get(k, POS, T0 + 1, TARGETS, None, None) for k in players}
    assert counter.calls == 2 * ROUTE_BUDGET_PER_S
    assert sum(v is not None for v in again.values()) == 2 * ROUTE_BUDGET_PER_S


def test_refused_player_keeps_the_old_hint(world: World, counter: Counter) -> None:
    clock = Clock()
    h = RouteHints(world, CFG, RouteBudget(1, clock))
    old = h.get("p", POS, T0, TARGETS, None, None)
    assert old is not None
    late = T0 + ROUTE_REFRESH_REAL_S * SCALE
    assert h.get("p", POS, late, TARGETS, None, None) is old  # stale, but no budget
    assert counter.calls == 1
    clock.now += 1.0
    fresh = h.get("p", POS, late, TARGETS, None, None)
    assert fresh is not old
    assert counter.calls == 2


def test_walk_leg_follows_the_streets(
    timetable: Timetable, fixture_network_config: NetworkConfig
) -> None:
    from fare_dodger.live.streets import StreetGraph

    w = World(timetable, fixture_network_config.area)
    x, y = w.node_xy[NORTH]
    # An L of streets: east first, then north. The straight line would cut the corner.
    w.set_streets(StreetGraph([(x, y), (x + 200, y), (x + 200, y + 200)], [(0, 1), (1, 2)]))
    spot = (x + 200, y + 200)
    hint = suggest(w, CFG, (x, y), T0, [Target("A", NORTH, spot)])
    assert hint is not None
    assert [leg.kind for leg in hint.legs] == ["walk"]
    path = hint.legs[0].path
    assert path[0] == (x, y) and path[-1] == spot
    assert (x + 200, y) in path
    assert len(path) <= ROUTE_MAX_POINTS
