from __future__ import annotations

import pytest

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live.bots import Ping
from fare_dodger.live.game import LiveGame, Status
from fare_dodger.live.tag_bots import TagHunters
from fare_dodger.live.tags import SpotState, TagEvent
from fare_dodger.live.world import World, distance
from fare_dodger.network.timetable import Timetable

CFG = LiveConfig(mode="tags", inspected_share=0.0, tag_hunter_extra=4)
FAR = (40000.0, 40000.0)


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def real(seconds: float) -> float:
    return CFG.time_scale * seconds


def make(world: World, seed: int = 1) -> tuple[LiveGame, TagHunters]:
    game = LiveGame(world, CFG, seed=seed)
    assert isinstance(game.hunters, TagHunters)
    return game, game.hunters


def done(game: LiveGame, letter: str) -> TagEvent:
    assert game.tags is not None
    spot = game.tags.spot(letter)
    return TagEvent("tag_done", letter, spot.pos, "r0", "Dee")


def test_every_spot_has_a_guard_at_the_start(world: World) -> None:
    for seed in range(4):
        game, hunters = make(world, seed)
        assert game.tags is not None
        assert len(hunters.agents) >= len(game.tags.spots)
        guarded = {a.spot for a in hunters.agents}
        assert {s.letter for s in game.tags.spots} <= guarded
        for a in hunters.agents:
            if a.spot is not None:
                assert a.target == game.tags.spot(a.spot).node


def test_guards_follow_the_ping(world: World) -> None:
    game, hunters = make(world)
    assert game.tags is not None
    spots = game.tags.spots
    for spot in spots:
        node = world.nearest_node(spot.pos)
        assert node is not None
        hunters.on_ping(Ping(0, spot.pos, node))
        # the nearest agent to the newest ping's nearest spot guards that spot
        best = min(spots, key=lambda s: distance(s.pos, spot.pos))
        assert any(a.spot == best.letter for a in hunters.agents)
        assert hunters._focus == spot.pos


def test_retake_sends_the_two_nearest_and_they_scrub(world: World) -> None:
    game, hunters = make(world)
    assert game.tags is not None
    spot = game.tags.spots[0]
    nearest = sorted(
        range(len(hunters.agents)), key=lambda i: distance(hunters.agents[i].pos, spot.pos)
    )[:2]
    hunters.on_tag_event(done(game, spot.letter))
    assert sorted(i for i, a in enumerate(hunters.agents) if a.scrubbing) == sorted(nearest)
    assert hunters.scrubbers() == [] or all(
        distance(hunters.agents[i].pos, spot.pos) <= CFG.tag_radius_m / 2
        for i in hunters.scrubbers()
    )
    # nobody else guards the wet spot
    assert all(a.spot != spot.letter for a in hunters.agents if not a.scrubbing)
    # run them there
    game.hunters.agents = [hunters.agents[i] for i in range(len(hunters.agents))]
    for _ in range(4000):
        hunters.advance(game.t + 1, 1.0, [])
        game.t += 1
        if len(hunters.scrubbers()) == 2:
            break
    assert len(hunters.scrubbers()) == 2
    for i in hunters.scrubbers():
        assert distance(hunters.agents[i].pos, spot.pos) <= CFG.tag_radius_m / 2
    # a scrubbed tag sends them back to guarding
    hunters.on_tag_event(TagEvent("tag_scrubbed", spot.letter, spot.pos, "b0", "Hunter bot 1"))
    assert hunters.scrubbers() == []
    assert not any(a.scrubbing for a in hunters.agents)


def test_scrubbers_do_not_chase(world: World) -> None:
    game, hunters = make(world)
    assert game.tags is not None
    spot = game.tags.spots[0]
    hunters.on_tag_event(done(game, spot.letter))
    k = next(i for i, a in enumerate(hunters.agents) if a.scrubbing)
    agent = hunters.agents[k]
    hunters.advance(game.t + 1, 1.0, [(agent.pos, True)])
    assert not agent.chasing


def test_tag_started_is_not_known_to_hunters(world: World) -> None:
    game, hunters = make(world)
    assert game.tags is not None
    spot = game.tags.spots[0]
    for kind in ("tag_started", "tag_cancelled", "scrub_started", "scrub_cancelled"):
        hunters.on_tag_event(TagEvent(kind, spot.letter, spot.pos, "r0", "Dee"))
    assert not any(a.scrubbing for a in hunters.agents)


def test_dried_spot_is_not_guarded(world: World) -> None:
    game, hunters = make(world)
    assert game.tags is not None
    spot = game.tags.spots[0]
    hunters.on_tag_event(done(game, spot.letter))
    hunters.on_tag_event(TagEvent("tag_dried", spot.letter, spot.pos, "r0", "Dee"))
    spot.state = SpotState.DRY
    assert not any(a.scrubbing for a in hunters.agents)
    assert all(a.spot != spot.letter for a in hunters.agents)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_round_with_a_still_tagger_ends_scrubbed_or_caught(world: World, seed: int) -> None:
    game = LiveGame(world, CFG, seed=seed)
    assert game.tags is not None
    spot = game.tags.spots[0]
    game.dodger.pos = spot.pos
    game.set_hold(True)
    seen: list[str] = []
    for _ in range(int(CFG.end_seconds / 2)):
        game.step(2.0)
        seen += [e.kind for e in game.drain_events(game.default_player)]
        if game.status is not Status.RUNNING or "tag_scrubbed" in seen:
            break
    caught = game.status is not Status.RUNNING
    assert caught or "tag_scrubbed" in seen
    if not caught:
        assert "tag_done" in seen


def test_classic_hunters_unchanged(world: World) -> None:
    game = LiveGame(world, LiveConfig(inspected_share=0.0), seed=1)
    assert not isinstance(game.hunters, TagHunters)
    assert all(a.spot is None and not a.scrubbing for a in game.hunters.agents)
