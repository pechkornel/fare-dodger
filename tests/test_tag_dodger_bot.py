from __future__ import annotations

import pytest

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live import tag_dodger_bot
from fare_dodger.live.bots import Agent
from fare_dodger.live.game import LiveGame, Role, Seat, Status
from fare_dodger.live.tag_dodger_bot import TagDodgerBot
from fare_dodger.live.tags import Spot, SpotState
from fare_dodger.live.world import World, distance
from fare_dodger.network.timetable import Timetable

#: The fixture network is slow (a bus every few minutes), so rounds are long and two dry
#: tags win.
CFG = LiveConfig(mode="tags", inspected_share=0.0, tag_round_real_s=500, tags_to_win=2)


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def solo(world: World, seed: int = 1, seats: int = 1) -> LiveGame:
    """Bot Dodgers only, no hunters, on a Tags board."""
    game = LiveGame(
        world,
        CFG,
        seed=seed,
        runners=[Seat(None, f"Bot {i}") for i in range(seats)],
        hunters=[Seat(None, "Hunter")],
    )
    game.hunters.agents = []
    return game


def bot_of(game: LiveGame, index: int = 0) -> TagDodgerBot:
    bot = game.runners[index].bot
    assert isinstance(bot, TagDodgerBot)
    return bot


def run(game: LiveGame, until: float = 1e9) -> None:
    while game.status is Status.RUNNING and game.t < until:
        game.step(1.0)


def decoy_of(bot: TagDodgerBot) -> str | None:
    """The bot's decoy, read fresh (keeps the type checker from narrowing it)."""
    return bot.decoy


def holding(game: LiveGame) -> bool:
    return game.dodger.hold


def state_of(spot: Spot) -> SpotState:
    return spot.state


def status_of(game: LiveGame) -> Status:
    return game.status


@pytest.mark.parametrize("seed", [1, 2, 3, 4])
def test_bot_tags_spots_and_wins_with_no_hunters(world: World, seed: int) -> None:
    game = solo(world, seed)
    run(game)
    assert game.tags is not None
    assert status_of(game) is Status.TAGGED
    assert game.runners[0].tags_done >= 2


def test_two_bots_pick_different_spots(world: World) -> None:
    for seed in range(1, 5):
        game = solo(world, seed, seats=2)
        game.step(1.0)
        goals = [bot_of(game, i).goal for i in range(2)]
        assert all(g is not None for g in goals)
        assert goals[0] != goals[1]


def test_feint_heads_for_decoy_then_tags_another(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tag_dodger_bot, "FEINT_PROB", 1.0)
    monkeypatch.setattr(tag_dodger_bot, "FEINT_SWITCH_M", 0.0)
    monkeypatch.setattr(tag_dodger_bot, "FEINT_MAX_S", 30.0)
    game = solo(world, 1)
    assert game.tags is not None
    bot = bot_of(game)
    game.step(1.0)
    assert bot.decoy is not None and bot.goal is not None and bot.decoy != bot.goal
    decoy, goal = game.tags.spot(bot.decoy), game.tags.spot(bot.goal)
    assert bot.steps[-1].point == decoy.pos
    end = game.t + 1200
    while game.status is Status.RUNNING and game.t < end and goal.tagger != bot.key:
        game.step(1.0)
    # The decoy was given up for the real goal, which the bot went on to tag first.
    assert decoy_of(bot) is None
    assert goal.tagger == bot.key
    assert decoy.tagger is None


def test_feint_off_goes_straight(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tag_dodger_bot, "FEINT_PROB", 0.0)
    game = solo(world, 1)
    game.step(1.0)
    bot = bot_of(game)
    assert bot.decoy is None and bot.goal is not None


def test_seen_hunter_makes_it_let_go(world: World) -> None:
    game = solo(world, 1)
    assert game.tags is not None
    bot, d = bot_of(game), game.dodger
    spot = game.tags.spots[0]
    d.pos = spot.pos
    bot.goal = spot.letter
    bot.steps = []
    game.step(1.0)
    assert d.hold and spot.state is SpotState.TAGGING
    n = world.nearest_node(d.pos)
    assert n is not None
    near = (d.pos[0] + 40.0, d.pos[1])
    game.hunters.agents = [Agent(n, near, n)]
    game.step(1.0)
    assert not holding(game)
    assert state_of(spot) is SpotState.OPEN
    assert distance(d.pos, near) > 40.0 or bot.flee_dir is not None


def test_far_hunter_does_not_interrupt(world: World) -> None:
    game = solo(world, 1)
    assert game.tags is not None
    bot, d = bot_of(game), game.dodger
    spot = game.tags.spots[0]
    d.pos = spot.pos
    bot.goal = spot.letter
    game.step(1.0)
    n = world.nearest_node(d.pos)
    assert n is not None
    game.hunters.agents = [Agent(n, (d.pos[0] + 5000.0, d.pos[1]), n)]
    game.step(1.0)
    assert d.hold and spot.state is SpotState.TAGGING


def test_after_own_tag_it_moves_to_another_spot(world: World) -> None:
    game = solo(world, 1)
    assert game.tags is not None
    bot, d = bot_of(game), game.dodger
    spot = game.tags.spots[0]
    d.pos = spot.pos
    bot.goal = spot.letter
    game.step(4.0 * CFG.time_scale)
    assert spot.state is SpotState.WET
    game.step(1.0)
    assert not d.hold
    assert bot.goal != spot.letter


def test_classic_bot_is_a_plain_botdodger(world: World) -> None:
    game = LiveGame(world, LiveConfig(inspected_share=0.0), seed=1, role=Role.HUNTER)
    assert game.tags is None
    assert type(game.runners[0].bot).__name__ == "BotDodger"
