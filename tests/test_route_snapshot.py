from __future__ import annotations

from typing import Any

import pytest

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live import route_hint
from fare_dodger.live.game import LiveGame, Ride, Seat, Status
from fare_dodger.live.tags import SpotState
from fare_dodger.live.world import World, distance
from fare_dodger.network.timetable import Timetable

CFG = LiveConfig(mode="tags", inspected_share=0.0)
FAR = (40000.0, 40000.0)
ROUTE_KEYS = {"spot", "key", "arrive_s", "next", "legs"}


@pytest.fixture(scope="module")
def world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def duo(world: World, cfg: LiveConfig = CFG) -> LiveGame:
    """A human Dodger and a human hunter, no bot hunters."""
    game = LiveGame(world, cfg, seed=1, runners=[Seat("d", "Dee")], hunters=[Seat("h", "Hana")])
    game.hunters.agents = []
    return game


def route(game: LiveGame, pid: str) -> dict[str, Any] | None:
    out: dict[str, Any] | None = game.snapshot(pid)["tags"]["route"]
    return out


def far_from_spots(game: LiveGame, pid: str) -> None:
    """Park ``pid`` at the station farthest from all spots, so the route is never empty."""
    assert game.tags is not None
    xy, spots = game.world.node_xy, game.tags.spots
    node = max(
        range(game.world.tt.n_nodes),
        key=lambda n: min(distance(xy[n], s.pos) for s in spots),
    )
    game.humans[pid].traveller.pos = xy[node]


def test_dodger_gets_a_route_to_an_open_spot(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    far_from_spots(game, "d")
    r = route(game, "d")
    assert r is not None
    assert set(r) == ROUTE_KEYS
    assert r["spot"] in {s.letter for s in game.tags.spots}
    assert r["arrive_s"] >= 0
    assert r["legs"]
    for leg in r["legs"]:
        assert set(leg) == {"kind", "mode", "route", "path"}
        assert len(leg["path"]) >= 2
        assert all(len(p) == 2 for p in leg["path"])
    assert sum(len(leg["path"]) for leg in r["legs"]) <= route_hint.ROUTE_MAX_POINTS
    assert r["key"].startswith(r["spot"] + ":")
    assert r["next"]["kind"] in {"ride", "walk"}


def test_next_walk_and_ride_shapes(world: World) -> None:
    game = duo(world)
    far_from_spots(game, "d")
    r = route(game, "d")
    assert r is not None
    nxt = r["next"]
    if nxt["kind"] == "walk":
        assert set(nxt) == {"kind", "to", "metres"}
        assert nxt["to"] == r["spot"]
    else:
        assert set(nxt) == {
            "kind", "mode", "route", "headsign", "stop", "pos", "trip", "leaves_in_s",
            "riding", "off_at",
        }  # fmt: skip
        assert nxt["riding"] is False


def test_hunters_count_is_a_rule(world: World) -> None:
    cfg = LiveConfig(mode="tags", inspected_share=0.0, tag_hunter_extra=2)
    game = LiveGame(world, cfg, seed=1, runners=[Seat("d", "Dee")], hunters=[Seat("h", "Hana")])
    # One human hunter plus two extra bots.
    assert game.snapshot("d")["tags"]["hunters"] == 3
    assert game.snapshot("h")["tags"]["hunters"] == 3
    game.make_bot("h")  # the human leaves, a bot takes the seat: still three
    assert game.snapshot("d")["tags"]["hunters"] == 3
    solo = LiveGame(world, cfg, seed=1)
    assert solo.snapshot()["tags"]["hunters"] == 1 + cfg.tag_hunter_extra


def test_caught_dodger_and_finished_round_have_no_route(world: World) -> None:
    game = duo(world)
    far_from_spots(game, "d")
    assert route(game, "d") is not None
    me = game.humans["d"].runner
    assert me is not None
    me.caught = True
    assert route(game, "d") is None
    game = duo(world)
    far_from_spots(game, "d")
    far_from_spots(game, "h")
    assert route(game, "d") is not None
    assert route(game, "h") is not None
    game.status = Status.TIME_UP
    assert route(game, "d") is None
    assert route(game, "h") is None


def test_standing_on_a_spot_gives_no_route(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    far_from_spots(game, "d")
    assert route(game, "d") is not None  # now cached
    game.humans["d"].traveller.pos = game.tags.spots[0].pos
    assert route(game, "d") is None  # even from the cache
    fresh = duo(world)
    assert fresh.tags is not None
    fresh.humans["d"].traveller.pos = fresh.tags.spots[0].pos
    assert route(fresh, "d") is None


def test_leaves_in_counts_down_without_a_recompute(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = duo(world)
    far_from_spots(game, "d")
    calls = 0
    real_suggest = route_hint.suggest

    def counting(*a: Any, **k: Any) -> Any:
        nonlocal calls
        calls += 1
        return real_suggest(*a, **k)

    monkeypatch.setattr(route_hint, "suggest", counting)
    first = route(game, "d")
    assert first is not None
    game.t += 0.9 * CFG.time_scale  # under the minimum gap: the cache answers
    second = route(game, "d")
    assert second is not None
    assert calls == 1
    assert second["key"] == first["key"]
    assert second["legs"] == first["legs"]
    assert first["arrive_s"] - 1 <= second["arrive_s"] <= first["arrive_s"]
    if first["next"]["kind"] == "ride":
        gone = first["next"]["leaves_in_s"] - second["next"]["leaves_in_s"]
        assert 0 <= gone <= 1


def test_dodger_route_ignores_hunter_positions(world: World) -> None:
    cfg = LiveConfig(mode="tags", inspected_share=0.0, tag_hunter_extra=1)

    def make() -> LiveGame:
        game = LiveGame(world, cfg, seed=1, runners=[Seat("d", "Dee")], hunters=[Seat("h", "Hana")])
        far_from_spots(game, "d")
        return game

    base = make()
    expected = route(base, "d")
    assert expected is not None
    for moved in ("bot", "human"):
        game = make()
        assert game.tags is not None
        target = game.tags.spot(expected["spot"]).pos
        if moved == "bot":
            assert game.hunters.agents
            for agent in game.hunters.agents:
                agent.pos = target
        else:
            game.humans["h"].traveller.pos = target
        assert route(game, "d") == expected


def test_hunter_route_ignores_a_tag_in_progress(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    far_from_spots(game, "h")
    first = route(game, "h")
    assert first is not None  # every spot is open: a guard post
    # A fresh game at the same clock, where the Dodger tags that very spot.
    tagged = duo(world)
    assert tagged.tags is not None
    tagged.humans["d"].traveller.pos = tagged.tags.spot(first["spot"]).pos
    tagged.set_hold(True, "d")
    tagged.step(1.5 * CFG.time_scale)
    assert tagged.tags.spot(first["spot"]).state.value == "tagging"
    plain = duo(world)
    far_from_spots(plain, "h")
    plain.t = tagged.t
    far_from_spots(tagged, "h")
    assert route(tagged, "h") == route(plain, "h")


def test_hunter_goes_to_a_wet_spot(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    far_from_spots(game, "h")
    open_route = route(game, "h")
    assert open_route is not None
    other = next(s for s in game.tags.spots if s.letter != open_route["spot"])
    game.humans["d"].traveller.pos = other.pos
    game.set_hold(True, "d")
    game.step(3.5 * CFG.time_scale)
    assert other.state.value == "wet"
    game.humans["d"].traveller.pos = FAR
    game.set_hold(False, "d")
    far_from_spots(game, "h")
    game.t += 10 * CFG.time_scale  # past the refresh window
    wet = route(game, "h")
    assert wet is not None
    assert wet["spot"] == other.letter


def test_hints_are_dropped_when_a_player_leaves(world: World) -> None:
    game = duo(world)
    assert game.route_hints is not None
    far_from_spots(game, "h")
    assert route(game, "h") is not None
    assert "p:h" in game.route_hints._entries
    game.make_bot("h")
    assert "p:h" not in game.route_hints._entries


def test_riding_off_the_hint_never_says_to_board_where_passing(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    game = duo(world)
    far_from_spots(game, "d")
    first = route(game, "d")
    assert first is not None
    assert first["next"]["kind"] == "ride"
    traveller = game.humans["d"].traveller
    traveller.ride = Ride(trip=-5, board_pos=0)  # a trip the hint does not use
    game.t += 2 * CFG.time_scale
    calls = 0
    real_suggest = route_hint.suggest

    def counting(*a: Any, **k: Any) -> Any:
        nonlocal calls
        calls += 1
        return real_suggest(*a, **k)

    monkeypatch.setattr(route_hint, "suggest", counting)
    for _ in range(10):
        game.t += 1.1 * CFG.time_scale
        out = route(game, "d")
    assert calls == 1
    assert out is not None
    assert out["next"]["kind"] == "walk"
    assert all(leg["kind"] == "walk" for leg in out["legs"])


def test_no_route_without_targets(world: World) -> None:
    game = duo(world)
    far_from_spots(game, "d")
    assert game.tags is not None
    for spot in game.tags.spots:
        spot.state = SpotState.DRY  # nothing open for the Dodger
    assert route(game, "d") is None
    assert route(game, "d") is None


def test_classic_has_no_route_machinery(world: World) -> None:
    game = LiveGame(world, LiveConfig(inspected_share=0.0), seed=1)
    assert game.route_hints is None
    assert game.snapshot()["tags"] is None


def test_hunter_route_leaves_a_spot_that_just_dried(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    far_from_spots(game, "h")
    first = route(game, "h")
    assert first is not None
    spot = game.tags.spot(first["spot"])
    spot.state = SpotState.DRY
    for _ in range(3):  # inside the minimum gap and after it: never a dry spot, never none
        again = route(game, "h")
        assert again is not None
        assert again["spot"] != spot.letter
        game.t += 1 * CFG.time_scale


def test_dodger_route_leaves_a_spot_that_just_dried(world: World) -> None:
    game = duo(world)
    assert game.tags is not None
    far_from_spots(game, "d")
    first = route(game, "d")
    assert first is not None
    spot = game.tags.spot(first["spot"])
    spot.state = SpotState.DRY
    again = route(game, "d")
    assert again is not None
    assert again["spot"] != spot.letter
