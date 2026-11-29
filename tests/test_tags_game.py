from __future__ import annotations

import pytest

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live.game import Keys, LiveGame, Ride, Role, Seat, Status
from fare_dodger.live.tag_bots import TagHunters
from fare_dodger.live.tag_dodger_bot import TagDodgerBot
from fare_dodger.live.tags import Spot, SpotState, TagEvent
from fare_dodger.live.world import World
from fare_dodger.network.timetable import Timetable

CFG = LiveConfig(mode="tags", inspected_share=0.0)
FAR = (40000.0, 40000.0)
FARTHER = (45000.0, 40000.0)


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def real(seconds: float) -> float:
    """Timetable seconds for ``seconds`` real seconds."""
    return CFG.time_scale * seconds


def solo(world: World, seed: int = 1) -> LiveGame:
    """One human Dodger, no hunters, on a Tags board."""
    game = LiveGame(world, CFG, seed=seed)
    game.hunters.agents = []
    return game


def duo(world: World) -> LiveGame:
    """A human Dodger and a human hunter (far away), no bot hunters."""
    game = LiveGame(world, CFG, seed=1, runners=[Seat("d", "Dee")], hunters=[Seat("h", "Hana")])
    game.hunters.agents = []
    game.humans["h"].traveller.pos = FAR
    return game


def state_of(spot: Spot) -> SpotState:
    """The spot's state, read fresh (keeps the type checker from narrowing it)."""
    return spot.state


def status_of(game: LiveGame) -> Status:
    return game.status


def kinds(game: LiveGame, pid: str) -> list[str]:
    return [e.kind for e in game.drain_events(pid)]


def tag_at(game: LiveGame, letter: str, pid: str | None = None) -> None:
    """Put the Dodger on spot ``letter`` and hold there until the tag is wet."""
    assert game.tags is not None
    game.dodger.pos = game.tags.spot(letter).pos
    game.set_hold(True, pid)
    game.step(real(3.5))


# --- setup -----------------------------------------------------------------------------------


def test_tags_board_has_spots(world: World) -> None:
    game = solo(world)
    assert game.tags is not None
    assert [s.letter for s in game.tags.spots] == list("ABCDEF")[: len(game.tags.spots)]
    assert len(game.tags.spots) >= 2


def test_classic_has_no_board(world: World) -> None:
    game = LiveGame(world, LiveConfig(inspected_share=0.0), seed=1)
    assert game.tags is None
    assert type(game.hunters).__name__ == "BountyHunters"
    assert not isinstance(game.dodger_bot, TagDodgerBot)
    game.set_hold(True)
    assert not game.dodger.hold
    assert game.packages


def test_tags_uses_tag_bots(world: World) -> None:
    game = LiveGame(world, CFG, seed=1, role=Role.HUNTER)
    assert isinstance(game.hunters, TagHunters)
    assert isinstance(game.dodger_bot, TagDodgerBot)


def test_no_packages_in_tags(world: World) -> None:
    game = LiveGame(world, CFG, seed=1)
    assert game.packages == []


def test_hunter_count_is_dodgers_plus_extra(world: World) -> None:
    game = LiveGame(world, CFG, seed=1)
    assert len(game.hunters.agents) == 1 + CFG.tag_hunter_extra
    game = LiveGame(
        world, CFG, seed=1, runners=[Seat("a", "A"), Seat("b", "B")], hunters=[Seat(None, "H")]
    )
    assert len(game.hunters.agents) == 1 + CFG.tag_hunter_extra


def test_dodgers_start_together(world: World) -> None:
    game = LiveGame(
        world, CFG, seed=3, runners=[Seat("a", "A"), Seat("b", "B")], hunters=[Seat(None, "H")]
    )
    assert game.runners[0].traveller.pos == game.runners[1].traveller.pos


def test_round_length_is_the_tag_clock(world: World) -> None:
    game = LiveGame(world, CFG, seed=1)
    assert game.cfg.end_seconds - game.t == pytest.approx(real(CFG.tag_round_real_s), abs=1)
    assert game.next_ping == game.t + CFG.tag_ping_every_s


# --- tagging ---------------------------------------------------------------------------------


def test_holding_makes_the_tag_wet(world: World) -> None:
    game = duo(world)
    game.drain_events("d")
    game.drain_events("h")
    tag_at(game, "A", "d")
    assert game.tags is not None
    assert state_of(game.tags.spot("A")) is SpotState.WET
    assert game.runners[0].tags_done == 1
    for pid in ("d", "h"):
        done = [e for e in game.drain_events(pid) if e.kind == "tag_done"]
        assert len(done) == 1 and done[0].data is not None
        assert done[0].data["spot"] == "A" and done[0].data["by"] == "Dee"
        assert done[0].data["to_win"] == game.tags.to_win and done[0].data["dried"] == 0
        assert len(done[0].data["pos"]) == 2


def test_not_holding_does_nothing(world: World) -> None:
    game = solo(world)
    assert game.tags is not None
    game.dodger.pos = game.tags.spot("A").pos
    game.step(real(5))
    assert state_of(game.tags.spot("A")) is SpotState.OPEN


def test_tag_started_reaches_dodgers_only(world: World) -> None:
    game = duo(world)
    game.drain_events("d")
    game.drain_events("h")
    assert game.tags is not None
    game.dodger.pos = game.tags.spot("A").pos
    game.set_hold(True, "d")
    game.step(real(1))
    assert "tag_started" in kinds(game, "d")
    assert "tag_started" not in kinds(game, "h")


def test_direction_key_cancels(world: World) -> None:
    game = solo(world)
    assert game.tags is not None
    game.dodger.pos = game.tags.spot("A").pos
    game.set_hold(True)
    game.step(real(1))
    assert state_of(game.tags.spot("A")) is SpotState.TAGGING
    game.drain_events()
    game.set_keys(Keys(up=True))
    game.step(2.0)
    assert state_of(game.tags.spot("A")) is SpotState.OPEN
    assert "tag_cancelled" in kinds(game, "you")


def test_moving_cancels_and_a_still_hold_restarts(world: World) -> None:
    game = solo(world)
    assert game.tags is not None
    spot = game.tags.spot("A")
    game.dodger.pos = spot.pos
    game.set_hold(True)
    game.step(real(2))
    game.dodger.pos = (spot.pos[0] + 5.0, spot.pos[1])  # still inside the radius, but moved
    game.drain_events()
    game.step(1.0)  # the substep that notices the move
    assert state_of(spot) is SpotState.OPEN
    assert "tag_cancelled" in kinds(game, "you")
    game.step(1.0)  # standing still again starts a new hold from zero
    assert state_of(spot) is SpotState.TAGGING and spot.progress_s < 0.5
    game.step(real(3.5))
    assert state_of(spot) is SpotState.WET


def test_boarding_cancels(world: World) -> None:
    game = solo(world)
    assert game.tags is not None
    game.dodger.pos = game.tags.spot("A").pos
    game.set_hold(True)
    game.step(real(1))
    assert state_of(game.tags.spot("A")) is SpotState.TAGGING
    game.dodger.ride = Ride(0, 0)
    game.step(1.0)
    assert state_of(game.tags.spot("A")) is SpotState.OPEN


def test_hold_off_cancels(world: World) -> None:
    game = solo(world)
    assert game.tags is not None
    game.dodger.pos = game.tags.spot("A").pos
    game.set_hold(True)
    game.step(real(1))
    game.set_hold(False)
    game.step(1.0)
    assert state_of(game.tags.spot("A")) is SpotState.OPEN


def test_two_dried_tags_win(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    for letter in "AB"[: game.tags.to_win]:
        tag_at(game, letter, "d")
    assert status_of(game) is Status.RUNNING
    game.drain_events("d")
    game.step(real(16))
    assert state_of(game.tags.spot("A")) is SpotState.DRY
    assert status_of(game) is Status.TAGGED
    assert game.won("d") is True and game.won("h") is False
    assert game.result() == (1, 0)
    assert "Round won" in game.summary("d")
    assert "took the round" in game.summary("h")
    assert game.caught_by == game.summary("d")
    assert "tag_dried" in kinds(game, "d")


def test_dried_event_counts(world: World) -> None:
    game = duo(world)
    tag_at(game, "A", "d")
    game.drain_events("h")
    game.step(real(16))
    dried = [e for e in game.drain_events("h") if e.kind == "tag_dried"]
    assert dried and dried[0].data is not None and dried[0].data["dried"] == 1
    assert dried[0].text.startswith("A dried: 1 of ")


# --- scrubbing -------------------------------------------------------------------------------


def test_human_hunter_scrubs_a_wet_tag(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    tag_at(game, "A", "d")
    spot = game.tags.spot("A")
    assert state_of(spot) is SpotState.WET
    game.dodger.pos = FARTHER  # the Dodger leaves the spot
    game.set_hold(False, "d")
    game.humans["h"].traveller.pos = spot.pos
    game.drain_events("d")
    game.set_hold(True, "h")
    game.step(real(3.5))
    assert state_of(spot) is SpotState.OPEN
    got = kinds(game, "d")
    assert "scrub_started" in got and "tag_scrubbed" in got


def test_scrub_message_for_everyone(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    tag_at(game, "A", "d")
    game.dodger.pos = FARTHER
    game.humans["h"].traveller.pos = game.tags.spot("A").pos
    game.drain_events("d")
    game.set_hold(True, "h")
    game.step(real(1))
    texts = [e.text for e in game.drain_events("d") if e.kind == "scrub_started"]
    assert texts == ["A is being scrubbed!"]


# --- catches and the clock -------------------------------------------------------------------


def test_hunter_catches_a_tagging_dodger(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    spot = game.tags.spot("A")
    game.dodger.pos = spot.pos
    game.humans["h"].traveller.pos = (spot.pos[0] + 10.0, spot.pos[1])
    game.set_hold(True, "d")
    game.step(real(2))
    assert status_of(game) is Status.CAUGHT
    assert game.result() == (0, 1)
    assert game.won("h") is True


def test_clock_ends_the_round_for_the_hunters(world: World) -> None:
    game = duo(world)
    game.step(CFG.end_seconds - game.t + 5)
    assert status_of(game) is Status.TIME_UP
    assert game.result() == (0, 1)
    assert game.won("d") is False and game.won("h") is True
    assert game.summary("d").startswith("Time's up: only 0 of")
    assert game.summary("h") == "Time's up: you held the spots."
    assert game.caught_by == game.summary("d")


def test_wet_tag_at_the_whistle_does_not_count(world: World) -> None:
    game = duo(world)
    game.step(CFG.end_seconds - game.t - real(6))
    tag_at(game, "A", "d")
    game.step(real(10))
    assert status_of(game) is Status.TIME_UP


@pytest.mark.parametrize("seed", range(5))
def test_a_still_dodger_never_wins(world: World, seed: int) -> None:
    game = LiveGame(world, CFG, seed=seed)
    game.step(CFG.end_seconds - game.t + 5)
    assert game.status in (Status.CAUGHT, Status.TIME_UP)
    assert game.won() is False


# --- hooks -----------------------------------------------------------------------------------


def test_bots_hear_tag_events(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    game = solo(world)
    heard: list[TagEvent] = []
    assert isinstance(game.hunters, TagHunters)
    monkeypatch.setattr(game.hunters, "on_tag_event", heard.append)
    tag_at(game, "A")
    assert [e.kind for e in heard] == ["tag_started", "tag_done"]


def test_bot_hunters_in_scrubbers_scrub(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    game = LiveGame(world, CFG, seed=1)
    assert game.tags is not None and isinstance(game.hunters, TagHunters)
    spot = game.tags.spot("A")
    game.hunters.agents[0].pos = spot.pos
    monkeypatch.setattr(game.hunters, "scrubbers", lambda: [0])
    spot.state = SpotState.WET
    spot.wet_left_s = 15.0
    game.runners[0].traveller.pos = FAR
    game.runners[0].bot = None
    game.step(1.0)
    assert state_of(spot) is SpotState.SCRUBBING and spot.holder == "b0"


def test_make_bot_clears_hold(world: World) -> None:
    game = solo(world)
    game.set_hold(True)
    game.make_bot("you")
    assert isinstance(game.dodger_bot, TagDodgerBot)
    assert not game.dodger.hold and game.dodger.hold_anchor is None


def test_hold_is_ignored_after_the_round(world: World) -> None:
    game = solo(world)
    game.step(CFG.end_seconds - game.t + 5)
    game.set_hold(True)
    assert not game.dodger.hold
