from __future__ import annotations

import random

import pytest

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live.bots import Agent, Ping
from fare_dodger.live.game import LiveGame
from fare_dodger.live.tags import pick_spots, tag_starts
from fare_dodger.live.world import World, distance
from fare_dodger.network.timetable import Timetable


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def node(world: World, name: str) -> int:
    return next(i for i, n in enumerate(world.tt.node_name) if n == name)


def test_defaults_keep_today_behaviour() -> None:
    cfg = LiveConfig()
    assert cfg.bot_walk_factor == 1.0
    assert cfg.bot_wait_real_s == 0.0
    assert cfg.tag_start_m == 0.0
    assert cfg.tag_spots == 4


def test_knobs_are_validated() -> None:
    with pytest.raises(ValueError):
        LiveConfig(tag_spots=0)
    with pytest.raises(ValueError):
        LiveConfig(bot_walk_factor=0)
    with pytest.raises(ValueError):
        LiveConfig(bot_walk_factor=1.5)
    with pytest.raises(ValueError):
        LiveConfig(bot_wait_real_s=-1)
    with pytest.raises(ValueError):
        LiveConfig(tag_start_m=-1)


def test_one_spot_board_is_lettered_a(world: World) -> None:
    cfg = LiveConfig(mode="tags", tag_spots=1, tags_to_win=1)
    spots = pick_spots(world, cfg, random.Random("1:tags"))
    assert [s.letter for s in spots] == ["A"]
    game = LiveGame(world, cfg, seed=1)
    assert game.tags is not None and [s.letter for s in game.tags.spots] == ["A"]


def test_tag_start_m_places_dodger_and_hunters(world: World) -> None:
    cfg = LiveConfig(mode="tags", tag_spots=1, tags_to_win=1, tag_start_m=500.0)
    spots = pick_spots(world, cfg, random.Random("1:tags"))
    a = spots[0].pos
    runners, hunters = tag_starts(world, cfg, spots, random.Random("1:s"), 1, 2)

    def d(n: int) -> float:
        return distance(world.node_xy[n], a)

    best = min(abs(d(n) - 500.0) for n in world.boarding_nodes)
    assert abs(d(runners[0]) - 500.0) == pytest.approx(best)
    by_far = sorted((d(n) for n in world.boarding_nodes), reverse=True)
    assert d(hunters[0]) == pytest.approx(by_far[0])
    assert d(hunters[1]) == pytest.approx(by_far[1 % len(by_far)])


def test_tag_start_m_zero_changes_nothing(world: World) -> None:
    cfg = LiveConfig(mode="tags")
    spots = pick_spots(world, cfg, random.Random("2:tags"))
    same = cfg.model_copy(update={"tag_start_m": 0.0})
    a = tag_starts(world, cfg, spots, random.Random("2:s"), 1, 2)
    b = tag_starts(world, same, spots, random.Random("2:s"), 1, 2)
    assert a == b


def walker(world: World, game: LiveGame) -> Agent:
    station = node(world, "Central")
    door = (world.node_xy[station][0] + 400.0, world.node_xy[station][1])
    agent = Agent(station, world.node_xy[station], station, needs_replan=False, idle_until=1e9)
    game.hunters.agents = [agent]
    game.hunters.last_pings = [Ping(int(game.t), door, station, 0, until=game.t + 600)]
    return agent


def walked(world: World, cfg: LiveConfig) -> float:
    game = LiveGame(world, cfg, seed=1)
    agent = walker(world, game)
    start = agent.pos
    game.hunters.advance(game.t + 20, 20, [])
    return distance(agent.pos, start)


def test_bot_walk_factor_halves_the_step(world: World) -> None:
    full = walked(world, LiveConfig())
    half = walked(world, LiveConfig(bot_walk_factor=0.5))
    assert full > 0
    assert half == pytest.approx(full / 2, rel=0.05)


def test_bot_wait_real_s_holds_bots_still(world: World) -> None:
    cfg = LiveConfig(bot_wait_real_s=20.0)
    game = LiveGame(world, cfg, seed=1)
    agent = walker(world, game)
    start = agent.pos
    t0 = cfg.start_seconds
    game.hunters.advance(t0 + cfg.time_scale * 19, 1, [])
    assert agent.pos == start
    game.hunters.advance(t0 + cfg.time_scale * 21, 1, [])
    assert agent.pos != start
