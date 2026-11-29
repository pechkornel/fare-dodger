from __future__ import annotations

import pytest

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live.game import hop_underground, split_runs, world_view
from fare_dodger.live.water import WaterMask
from fare_dodger.live.world import Point, World, distance
from fare_dodger.modes import Mode
from fare_dodger.network.timetable import Timetable


@pytest.fixture
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def river_across(world: World, pattern: int, hop: int) -> WaterMask:
    """A river square around the middle of one hop."""
    path = world.hop_paths(pattern)[hop]
    mx = (path[0][0] + path[-1][0]) / 2
    my = (path[0][1] + path[-1][1]) / 2
    ring = [(mx - 20, my - 20), (mx + 20, my - 20), (mx + 20, my + 20), (mx - 20, my + 20)]
    return WaterMask([([[*ring, ring[0]]], [])], [], (mx - 500, my - 500, mx + 500, my + 500))


def pattern_of(world: World, mode: Mode) -> int:
    tt = world.tt
    return next(p for p in range(tt.n_patterns) if tt.pattern_mode(p) is mode)


def test_split_runs_one_flag_is_one_run() -> None:
    hops = [[(0.0, 0.0), (1.0, 0.0)], [(1.0, 0.0), (2.0, 0.0)]]
    assert split_runs(hops, [True, True]) == [(True, [(0.0, 0.0), (1.0, 0.0), (2.0, 0.0)])]
    assert split_runs(hops, [False, False]) == [(False, [(0.0, 0.0), (1.0, 0.0), (2.0, 0.0)])]


def test_split_runs_meet_at_the_shared_stop() -> None:
    hops = [
        [(0.0, 0.0), (1.0, 0.0)],
        [(1.0, 0.0), (2.0, 0.0), (3.0, 0.0)],
        [(3.0, 0.0), (4.0, 0.0)],
    ]
    runs = split_runs(hops, [False, True, False])
    assert [flag for flag, _ in runs] == [False, True, False]
    assert runs[0][1][-1] == runs[1][1][0] == (1.0, 0.0)
    assert runs[1][1][-1] == runs[2][1][0] == (3.0, 0.0)
    joined = list(runs[0][1])
    for _, run in runs[1:]:
        joined += run[1:]
    assert joined == [(0.0, 0.0), (1.0, 0.0), (2.0, 0.0), (3.0, 0.0), (4.0, 0.0)]


def test_split_runs_empty() -> None:
    assert split_runs([], []) == []


def test_split_runs_match_the_pattern_path(world: World) -> None:
    for p in range(world.tt.n_patterns):
        hops = world.hop_paths(p)
        flags = [i % 2 == 0 for i in range(len(hops))]
        runs = split_runs(hops, flags)
        joined = list(runs[0][1])
        for _, run in runs[1:]:
            joined += run[1:]
        assert joined == world.pattern_path(p)


def test_world_view_marks_the_metro_underground(world: World) -> None:
    lines = world_view(world, LiveConfig())["lines"]
    assert any(line["route"] == "M1" for line in lines)
    assert any(line["route"] != "M1" for line in lines)
    for line in lines:
        assert {"route", "mode", "path", "underground"} <= set(line)
        assert line["underground"] is (line["route"] == "M1")


def test_a_tram_over_water_stays_on_the_surface(world: World) -> None:
    p = pattern_of(world, Mode.TRAM)
    water = river_across(world, p, 0)
    world.water = water
    assert water.blocks(world.hop_paths(p)[0][0]) is False
    assert not hop_underground(world, p, 0)
    lines = world_view(world, LiveConfig())["lines"]
    assert all(not line["underground"] for line in lines if line["mode"] == Mode.TRAM.value)


def test_a_suburban_rail_hop_over_water_is_underground(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    p = pattern_of(world, Mode.TRAM)
    monkeypatch.setattr(world.tt, "pattern_mode", lambda _p: Mode.SUBURBAN_RAIL)
    assert not hop_underground(world, p, 0)  # no water mask
    world.water = river_across(world, p, 0)
    assert hop_underground(world, p, 0)
    world.water = WaterMask([], [], (-1e6, -1e6, 1e6, 1e6))
    assert not hop_underground(world, p, 0)


def test_a_wet_suburban_hop_splits_the_line(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    p = max(range(world.tt.n_patterns), key=lambda q: len(world.hop_paths(q)))
    assert len(world.hop_paths(p)) >= 2
    monkeypatch.setattr(world.tt, "pattern_mode", lambda _p: Mode.SUBURBAN_RAIL)
    world.water = river_across(world, p, 0)
    view = world_view(world, LiveConfig())["lines"]
    lines = [ln for ln in view if ln["route"] == world.tt.pat_route_name[p]]
    assert {ln["underground"] for ln in lines} == {True, False}
    wet = next(ln for ln in lines if ln["underground"])
    dry = next(ln for ln in lines if not ln["underground"])
    ends = [world.proj.to_xy(*pt) for pt in (wet["path"][0], wet["path"][-1])]
    starts = [world.proj.to_xy(*pt) for pt in (dry["path"][0], dry["path"][-1])]
    assert min(distance(a, b) for a in ends for b in starts) < 1.0  # the runs touch


def test_world_view_computes_hop_paths_once_per_pattern(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[int] = []
    real = world.hop_paths

    def counting(pattern: int) -> list[list[Point]]:
        calls.append(pattern)
        return real(pattern)

    monkeypatch.setattr(world, "hop_paths", counting)
    monkeypatch.setattr(world.tt, "pattern_mode", lambda _p: Mode.SUBURBAN_RAIL)
    world.water = WaterMask([], [], (-1e6, -1e6, 1e6, 1e6))
    world_view(world, LiveConfig())
    assert len(calls) == len(set(calls))
