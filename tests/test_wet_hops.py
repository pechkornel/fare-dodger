"""Straight fallback hops that cross water are rerouted over a bridge (offline)."""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable
from pathlib import Path

import pytest

from fare_dodger.config import NetworkConfig
from fare_dodger.live.game import hop_underground
from fare_dodger.live.shapes import MAX_DETOUR, MAX_DETOUR_SLACK_M, Hops, build_hops
from fare_dodger.live.streets import StreetGraph
from fare_dodger.live.water import WaterMask
from fare_dodger.live.world import Point, World, crosses_water, distance
from fare_dodger.modes import Mode
from fare_dodger.network.timetable import Timetable

LONG_M = 200.0


def make_world(timetable: Timetable, config: NetworkConfig, hops: Hops | None = None) -> World:
    return World(timetable, config.area, hops)


def find_hop(world: World, wanted: Callable[[Mode], bool]) -> tuple[int, int]:
    for p in range(world.tt.n_patterns):
        if not wanted(world.tt.pattern_mode(p)):
            continue
        for i, hop in enumerate(world.hop_paths(p)):
            if distance(hop[0], hop[-1]) > LONG_M:
                return p, i
    pytest.fail("no long hop in the fixture")


def surface(mode: Mode) -> bool:
    return mode in (Mode.TRAM, Mode.BUS)


def river_and_streets(
    world: World, pattern: int, hop: int, *, bridge: bool = True
) -> tuple[WaterMask, StreetGraph]:
    """A 20 m river across the middle of the hop, a bridge 150 m to its side, and streets
    from one end over the bridge to the other."""
    a, b = world.hop_paths(pattern)[hop][0], world.hop_paths(pattern)[hop][-1]
    length = distance(a, b)
    dx, dy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
    nx, ny = -dy, dx
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2

    def at(x: float, y: float, along: float, side: float) -> Point:
        return x + dx * along + nx * side, y + dy * along + ny * side

    river = [at(mx, my, -10, -800), at(mx, my, 10, -800), at(mx, my, 10, 800), at(mx, my, -10, 800)]
    side = 150.0 if bridge else 900.0
    span = [at(mx, my, -60, side), at(mx, my, 60, side)]
    bounds = (mx - 2000, my - 2000, mx + 2000, my + 2000)
    water = WaterMask([([[*river, river[0]]], [])], [span], bounds)
    xy = [a, at(*a, 0, 150), at(*b, 0, 150), b]
    return water, StreetGraph(xy, [(0, 1), (1, 2), (2, 3)])


def path_length(path: list[Point]) -> float:
    return sum(math.dist(p, q) for p, q in itertools.pairwise(path))


@pytest.fixture
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return make_world(timetable, fixture_network_config)


def test_crosses_water_samples_along_the_path() -> None:
    water = WaterMask(
        [([[(10, -50), (20, -50), (20, 50), (10, 50), (10, -50)]], [])], [], (-50, -60, 60, 60)
    )
    assert crosses_water([(0.0, 0.0), (40.0, 0.0)], water)
    assert not crosses_water([(0.0, 0.0), (8.0, 0.0)], water)
    assert not crosses_water([(30.0, -40.0), (30.0, 40.0)], water)


def test_a_wet_straight_hop_goes_over_the_bridge(world: World) -> None:
    p, i = find_hop(world, surface)
    before = world.hop_paths(p)[i]
    water, streets = river_and_streets(world, p, i)
    world.water = water
    world.set_streets(streets)
    assert crosses_water(before, water)
    count, left = world.reroute_wet_hops()
    after = world.hop_paths(p)[i]
    assert count >= 1 and left == []
    assert not crosses_water(after, water)
    assert after[0] == before[0] and after[-1] == before[-1]
    straight = distance(before[0], before[-1])
    assert path_length(after) <= MAX_DETOUR * straight + MAX_DETOUR_SLACK_M
    assert path_length(after) > straight


def test_vehicles_never_drive_on_water_and_the_line_is_continuous(world: World) -> None:
    p, i = find_hop(world, surface)
    water, streets = river_and_streets(world, p, i)
    world.water = water
    world.set_streets(streets)
    world.reroute_wet_hops()
    for k in range(101):
        assert not water.blocks(world.hop_point(p, i, k / 100))
    line = world.pattern_path(p)
    hops = world.hop_paths(p)
    assert line[0] == hops[0][0] and line[-1] == hops[-1][-1]
    for left, right in itertools.pairwise(hops):
        assert left[-1] == right[0]
    # Walking the cumulative lengths still ends at the last point.
    assert world.hop_point(p, i, 1.0) == pytest.approx(hops[i][-1])
    assert world.hop_point(p, i, 0.0) == pytest.approx(hops[i][0])


def test_a_metro_hop_over_water_is_left_straight(world: World) -> None:
    p, i = find_hop(world, lambda m: m is Mode.METRO)
    before = world.hop_paths(p)[i]
    water, streets = river_and_streets(world, p, i)
    world.water = water
    world.set_streets(streets)
    assert crosses_water(before, water)
    _count, left = world.reroute_wet_hops()
    assert world.hop_paths(p)[i] == before
    assert all(not line.startswith(f"{world.tt.pat_route_name[p]}:") for line in left)


@pytest.mark.parametrize("mode", [Mode.SUBURBAN_RAIL, Mode.FERRY])
def test_a_wet_rail_or_ferry_hop_is_left_straight(
    world: World, monkeypatch: pytest.MonkeyPatch, mode: Mode
) -> None:
    p, i = find_hop(world, surface)
    before = world.hop_paths(p)[i]
    water, streets = river_and_streets(world, p, i)
    world.water = water
    world.set_streets(streets)
    monkeypatch.setattr(world.tt, "pattern_mode", lambda _p: mode)
    assert crosses_water(before, water)
    world.reroute_wet_hops()
    assert world.hop_paths(p)[i] == before
    if mode is Mode.SUBURBAN_RAIL:
        assert hop_underground(world, p, i)


def test_no_bridge_leaves_the_hop_straight_and_reports_it(world: World) -> None:
    p, i = find_hop(world, surface)
    before = world.hop_paths(p)[i]
    water, streets = river_and_streets(world, p, i, bridge=False)
    world.water = water
    world.set_streets(streets)
    _count, left = world.reroute_wet_hops()
    assert world.hop_paths(p)[i] == before
    route = world.tt.pat_route_name[p]
    stops = world._stops[p]
    names = world.tt.node_name
    assert f"{route}: {names[stops[i]]} to {names[stops[i + 1]]}" in left


def test_a_hop_with_a_shape_is_never_touched(
    timetable: Timetable, fixture_network_config: NetworkConfig, mini_gtfs_dir: Path
) -> None:
    hops = build_hops(mini_gtfs_dir, timetable)
    world = make_world(timetable, fixture_network_config, hops)
    shaped = [
        (p, i)
        for p in range(world.tt.n_patterns)
        for i, h in enumerate(hops[p])
        if h and distance(world.hop_paths(p)[i][0], world.hop_paths(p)[i][-1]) > LONG_M
    ]
    assert shaped
    p, i = shaped[0]
    before = world.hop_paths(p)[i]
    water, streets = river_and_streets(world, p, i)
    world.water = water
    world.set_streets(streets)
    world.reroute_wet_hops()
    assert world.hop_paths(p)[i] == before


def test_without_streets_or_water_nothing_happens(world: World) -> None:
    p, i = find_hop(world, surface)
    before = world.hop_paths(p)[i]
    assert world.reroute_wet_hops() == (0, [])
    water, streets = river_and_streets(world, p, i)
    world.water = water
    assert world.reroute_wet_hops() == (0, [])
    world.water = None
    world.set_streets(streets)
    assert world.reroute_wet_hops() == (0, [])
    assert world.hop_paths(p)[i] == before
