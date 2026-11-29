from __future__ import annotations

import math
import random
from typing import Any

import pytest

from fare_dodger.config import LiveConfig, NetworkConfig
from fare_dodger.live.landmarks import Landmark
from fare_dodger.live.tags import (
    DODGER_SPOT_GAP_M,
    Holder,
    Spot,
    SpotState,
    TagBoard,
    TagEvent,
    pick_spots,
    tag_starts,
)
from fare_dodger.live.world import Point, World, distance
from fare_dodger.network.timetable import Timetable
from fare_dodger.routing.raptor import reachable

# --- config ----------------------------------------------------------------------------------


def test_classic_config_is_unchanged() -> None:
    cfg = LiveConfig()
    assert cfg.mode == "classic" and not cfg.tags_mode
    assert cfg.end_seconds == cfg.start_seconds + 30 * 60
    assert cfg.n_hunters == 4 and cfg.extra_hunters == 3
    assert cfg.ping_s == 120 and cfg.start_freeze_s == 3.0 and cfg.start_gap_min == 8


def test_tags_config_properties() -> None:
    cfg = LiveConfig(mode="tags")
    assert cfg.tags_mode
    assert cfg.end_seconds == cfg.start_seconds + 1350
    assert cfg.n_hunters == 1 and cfg.extra_hunters == 0
    assert cfg.ping_s == 600 and cfg.start_freeze_s == 8.0 and cfg.start_gap_min == 4


def test_tag_settings_are_validated() -> None:
    with pytest.raises(ValueError):
        LiveConfig(tag_spots=0)
    with pytest.raises(ValueError):
        LiveConfig(tag_spots=7)
    with pytest.raises(ValueError):
        LiveConfig(tag_hold_real_s=0)


# --- the board -------------------------------------------------------------------------------

CFG = LiveConfig(mode="tags")
A = (0.0, 0.0)
B = (1000.0, 0.0)


def spot(letter: str, pos: Point) -> Spot:
    return Spot(
        letter=letter, name=f"Spot {letter}", kind="statue", near="Central", node=0, pos=pos
    )


def board(n: int = 2, **overrides: Any) -> TagBoard:
    cfg = LiveConfig.model_validate({"mode": "tags", **overrides})
    return TagBoard([spot("ABCDEF"[i], (1000.0 * i, 0.0)) for i in range(n)], cfg)


def dodger(at: Point, key: str = "r0") -> Holder:
    return Holder(key=key, dodger=True, pos=at, name=f"D{key}")


def hunter(at: Point, key: str = "b0") -> Holder:
    return Holder(key=key, dodger=False, pos=at, name=f"H{key}")


def kinds(events: list[TagEvent]) -> list[str]:
    return [e.kind for e in events]


def test_spot_at_finds_nearest_within_radius() -> None:
    b = board()
    assert b.spot_at((10.0, 0.0)) is b.spot("A")
    assert b.spot_at((1000.0, 29.0)) is b.spot("B")
    assert b.spot_at((500.0, 0.0)) is None
    assert b.spot_at((0.0, 31.0)) is None


def test_open_to_tagging_and_progress() -> None:
    b = board()
    ev = b.step(1.0, [dodger(A)])
    assert kinds(ev) == ["tag_started"]
    s = b.spot("A")
    assert s.state is SpotState.TAGGING and s.holder == "r0" and s.progress_s == 1.0
    assert ev[0].letter == "A" and ev[0].pos == A and ev[0].key == "r0"
    assert b.step(1.0, [dodger(A)]) == []
    assert s.progress_s == 2.0


def test_tag_done_makes_wet() -> None:
    b = board()
    b.step(2.0, [dodger(A)])
    ev = b.step(1.0, [dodger(A)])
    s = b.spot("A")
    assert kinds(ev) == ["tag_done"] and ev[0].letter == "A" and ev[0].name == "Dr0"
    assert s.state is SpotState.WET and s.wet_left_s == 15.0
    assert s.tagger == "r0" and s.tagger_name == "Dr0" and s.holder is None


def test_tag_started_and_done_in_one_big_step() -> None:
    b = board()
    assert kinds(b.step(3.0, [dodger(A)])) == ["tag_started", "tag_done"]


def test_tagging_cancels_when_holder_leaves() -> None:
    b = board()
    b.step(1.0, [dodger(A)])
    ev = b.step(1.0, [])
    s = b.spot("A")
    assert kinds(ev) == ["tag_cancelled"] and ev[0].key == "r0"
    assert s.state is SpotState.OPEN and s.progress_s == 0.0 and s.holder is None


def test_tagging_cancels_when_holder_moves_to_another_spot() -> None:
    b = board()
    b.step(1.0, [dodger(A)])
    ev = b.step(1.0, [dodger(B)])
    assert kinds(ev) == ["tag_cancelled", "tag_started"]
    assert [e.letter for e in ev] == ["A", "B"]


def test_second_dodger_cannot_take_over_or_speed_up() -> None:
    b = board()
    both = [dodger(A, "r0"), dodger(A, "r1")]
    b.step(1.0, both)
    s = b.spot("A")
    assert s.holder == "r0"
    b.step(1.0, both)
    assert s.holder == "r0" and s.progress_s == 2.0
    ev = b.step(1.0, both)
    assert kinds(ev) == ["tag_done"] and s.tagger == "r0"


def test_first_dodger_by_key_starts() -> None:
    b = board()
    b.step(1.0, [dodger(A, "r1"), dodger(A, "r0")])
    assert b.spot("A").holder == "r0"


def test_hunter_does_nothing_at_open_or_tagging() -> None:
    b = board()
    assert b.step(1.0, [hunter(A)]) == []
    assert b.spot("A").state is SpotState.OPEN
    b.step(1.0, [dodger(A)])
    assert b.step(1.0, [dodger(A), hunter(A)]) == []
    assert b.spot("A").state is SpotState.TAGGING


def wet_board(**overrides: Any) -> TagBoard:
    b = board(**overrides)
    b.step(3.0, [dodger(A)])
    assert b.spot("A").state is SpotState.WET
    return b


def test_dodger_at_wet_spot_does_nothing() -> None:
    b = wet_board()
    assert b.step(1.0, [dodger(A, "r1")]) == []
    s = b.spot("A")
    assert s.state is SpotState.WET and s.wet_left_s == 14.0


def test_wet_clock_runs_and_tag_dries() -> None:
    b = wet_board()
    for _ in range(14):
        assert b.step(1.0, []) == []
    ev = b.step(1.0, [])
    s = b.spot("A")
    assert kinds(ev) == ["tag_dried"] and ev[0].key == "r0"
    assert s.state is SpotState.DRY and b.dried == 1


def test_hunter_scrub_flow() -> None:
    b = wet_board()
    ev = b.step(1.0, [hunter(A)])
    s = b.spot("A")
    assert kinds(ev) == ["scrub_started"] and s.state is SpotState.SCRUBBING
    assert s.holder == "b0" and s.holder_name == "Hb0" and s.progress_s == 1.0
    assert s.wet_left_s == 14.0  # the wet clock keeps running while scrubbing
    b.step(1.0, [hunter(A)])
    ev = b.step(1.0, [hunter(A)])
    s = b.spot("A")
    assert kinds(ev) == ["tag_scrubbed"] and ev[0].key == "b0"
    assert s.state is SpotState.OPEN and s.tagger is None
    assert s.scrubbed_ago_s == 0.0 and s.holder is None and s.progress_s == 0.0


def test_scrub_cancels_when_hunter_leaves_and_keeps_wet_clock() -> None:
    b = wet_board()
    b.step(1.0, [hunter(A)])
    ev = b.step(1.0, [])
    s = b.spot("A")
    assert kinds(ev) == ["scrub_cancelled"]
    assert s.state is SpotState.WET and s.progress_s == 0.0 and s.holder is None
    assert s.wet_left_s == 13.0 and s.tagger == "r0"


def test_scrub_wins_a_tie_with_drying() -> None:
    b = wet_board(tag_wet_real_s=3.0, tag_scrub_real_s=3.0)
    ev = b.step(3.0, [hunter(A)])
    assert kinds(ev) == ["scrub_started", "tag_scrubbed"]
    assert b.spot("A").state is SpotState.OPEN and b.dried == 0


def test_tag_dries_during_a_scrub() -> None:
    b = wet_board(tag_wet_real_s=2.0, tag_scrub_real_s=3.0)
    b.step(1.0, [hunter(A)])
    ev = b.step(1.0, [hunter(A)])
    s = b.spot("A")
    assert kinds(ev) == ["tag_dried"]
    assert s.state is SpotState.DRY and s.holder is None and s.progress_s == 0.0


def test_scrubbed_spot_can_be_tagged_again() -> None:
    b = wet_board()
    b.step(3.0, [hunter(A)])
    s = b.spot("A")
    assert s.state is SpotState.OPEN
    ev = b.step(1.0, [dodger(A, "r1")])
    # The scrubbed clock keeps running while the tag is under way (hunters must not see it stop).
    assert kinds(ev) == ["tag_started"] and s.scrubbed_ago_s == 1.0
    ev = b.step(2.0, [dodger(A, "r1")])
    assert kinds(ev) == ["tag_done"] and s.tagger == "r1" and s.scrubbed_ago_s is None


def test_scrubbed_label_fades() -> None:
    b = wet_board()
    b.step(3.0, [hunter(A)])
    b.step(2.0, [])
    assert b.spot("A").scrubbed_ago_s == 2.0
    b.step(3.0, [])
    assert b.spot("A").scrubbed_ago_s is None


def test_dry_is_final() -> None:
    b = wet_board(tag_wet_real_s=1.0)
    b.step(1.0, [])
    s = b.spot("A")
    assert s.state is SpotState.DRY
    assert b.step(5.0, [hunter(A), dodger(A, "r1")]) == []
    assert s.state is SpotState.DRY and s.tagger == "r0"


def test_won_at_two_dried_tags() -> None:
    b = board(3, tag_wet_real_s=1.0)
    assert b.to_win == 2 and not b.won
    b.step(3.0, [dodger(A, "r0")])
    b.step(1.0, [])
    assert b.dried == 1 and not b.won
    b.step(3.0, [dodger(B, "r0")])
    b.step(1.0, [])
    assert b.dried == 2 and b.won


def test_to_win_is_limited_by_spots() -> None:
    cfg = LiveConfig(mode="tags", tags_to_win=5)
    assert TagBoard([spot("A", A)], cfg).to_win == 1


def test_each_holder_acts_on_nearest_spot_only() -> None:
    cfg = LiveConfig(mode="tags", tag_radius_m=30.0)
    b = TagBoard([spot("A", (0.0, 0.0)), spot("B", (40.0, 0.0))], cfg)
    ev = b.step(1.0, [dodger((25.0, 0.0))])
    assert [e.letter for e in ev] == ["B"]
    assert b.spot("A").state is SpotState.OPEN


def test_spot_lookup_by_letter() -> None:
    b = board()
    assert b.spot("B").pos == B
    with pytest.raises(KeyError):
        b.spot("Z")


# --- picking spots ---------------------------------------------------------------------------


@pytest.fixture
def fresh_world(timetable: Timetable, fixture_network_config: NetworkConfig) -> World:
    return World(timetable, fixture_network_config.area)


def landmarks_around(world: World) -> list[Landmark]:
    """Two landmarks next to every boarding station, plus two far from any station."""
    out = []
    for i, node in enumerate(world.boarding_nodes):
        x, y = world.node_xy[node]
        out.append(Landmark(f"Statue {i}", "statue", (x + 50.0, y + 50.0)))
        out.append(Landmark(f"Fountain {i}", "fountain", (x - 60.0, y + 20.0)))
    out.append(Landmark("Remote castle", "castle", (30000.0, 30000.0)))
    out.append(Landmark("Remote church", "church", (-30000.0, 30000.0)))
    return out


def min_gap(spots: list[Spot]) -> float:
    return min(distance(a.pos, b.pos) for i, a in enumerate(spots) for b in spots[i + 1 :])


def test_pick_spots_uses_landmarks_near_stations(fresh_world: World) -> None:
    fresh_world.landmarks = landmarks_around(fresh_world)
    spots = pick_spots(fresh_world, CFG, random.Random("1:tags"))
    assert len(spots) == 4
    assert {s.name for s in spots}.isdisjoint({"Remote castle", "Remote church"})
    for s in spots:
        assert distance(s.pos, fresh_world.node_xy[s.node]) <= CFG.tag_station_m
        assert s.near == fresh_world.tt.node_name[s.node]
        assert s.state is SpotState.OPEN
    assert [s.letter for s in spots] == ["A", "B", "C", "D"]


def test_pick_spots_respects_the_gap_when_possible(fresh_world: World) -> None:
    fresh_world.landmarks = landmarks_around(fresh_world)
    cfg = LiveConfig(mode="tags", tag_min_gap_m=1000.0, tag_area_m=1e6)
    for seed in range(5):
        spots = pick_spots(fresh_world, cfg, random.Random(f"{seed}:tags"))
        assert len(spots) == 4
        assert min_gap(spots) >= 1000.0


def test_pick_spots_is_deterministic_and_varies(fresh_world: World) -> None:
    fresh_world.landmarks = landmarks_around(fresh_world)
    runs = [
        [(s.letter, s.name) for s in pick_spots(fresh_world, CFG, random.Random(f"{seed}:tags"))]
        for seed in (1, 1, 2, 3, 4, 5, 6)
    ]
    assert runs[0] == runs[1]
    assert len({tuple(r) for r in runs}) > 1


def test_pick_spots_letters_run_clockwise_from_north(fresh_world: World) -> None:
    fresh_world.landmarks = landmarks_around(fresh_world)
    spots = pick_spots(fresh_world, CFG, random.Random("7:tags"))
    cx = sum(s.pos[0] for s in spots) / len(spots)
    cy = sum(s.pos[1] for s in spots) / len(spots)
    bearings = [math.degrees(math.atan2(s.pos[0] - cx, s.pos[1] - cy)) % 360 for s in spots]
    assert bearings == sorted(bearings)


def test_pick_spots_falls_back_to_station_spots(fresh_world: World) -> None:
    assert fresh_world.landmarks == []
    spots = pick_spots(fresh_world, CFG, random.Random("1:tags"))
    assert len(spots) == 4
    for s in spots:
        assert s.kind == "station" and s.name == f"{s.near} stop"
        assert s.pos == fresh_world.stop_xy[s.node]
    assert len({s.node for s in spots}) == 4


def test_fallback_skips_stations_next_to_a_landmark(fresh_world: World) -> None:
    node = fresh_world.boarding_nodes[0]
    x, y = fresh_world.node_xy[node]
    fresh_world.landmarks = [Landmark("Lone statue", "statue", (x + 10.0, y))]
    spots = pick_spots(fresh_world, CFG, random.Random("1:tags"))
    assert len(spots) == 4
    stations = [s for s in spots if s.kind == "station"]
    assert stations and all(s.node != node for s in stations)


def test_pick_spots_fills_up_when_the_gap_is_too_big(fresh_world: World) -> None:
    fresh_world.landmarks = landmarks_around(fresh_world)
    cfg = LiveConfig(mode="tags", tag_min_gap_m=50000.0)
    spots = pick_spots(fresh_world, cfg, random.Random("1:tags"))
    assert len(spots) == 4 and len({s.name for s in spots}) == 4


def centre_spread(spots: list[Spot]) -> float:
    """Largest distance from the spots' centroid to a spot."""
    cx = sum(s.pos[0] for s in spots) / len(spots)
    cy = sum(s.pos[1] for s in spots) / len(spots)
    return max(distance(s.pos, (cx, cy)) for s in spots)


def test_pick_spots_stay_inside_a_compact_area(fresh_world: World) -> None:
    fresh_world.landmarks = landmarks_around(fresh_world)
    small = LiveConfig(mode="tags", tag_area_m=900.0, tag_min_gap_m=300.0)
    whole = LiveConfig(mode="tags", tag_area_m=1e6, tag_min_gap_m=300.0)
    for seed in range(8):
        spots = pick_spots(fresh_world, small, random.Random(f"{seed}:tags"))
        assert len(spots) == 4
        assert max(distance(a.pos, b.pos) for a in spots for b in spots) <= 2 * 900.0 * 1.25**3

    def spread(cfg: LiveConfig) -> float:
        return sum(
            centre_spread(pick_spots(fresh_world, cfg, random.Random(f"{i}:tags")))
            for i in range(8)
        )

    assert spread(small) < spread(whole)


def test_pick_spots_widens_a_too_small_area(fresh_world: World) -> None:
    fresh_world.landmarks = landmarks_around(fresh_world)
    cfg = LiveConfig(mode="tags", tag_area_m=10.0)
    for seed in range(4):
        spots = pick_spots(fresh_world, cfg, random.Random(f"{seed}:tags"))
        assert len(spots) == 4 and len({s.name for s in spots}) == 4


def test_pick_spots_area_is_deterministic(fresh_world: World) -> None:
    cfg = LiveConfig(mode="tags", tag_area_m=900.0)
    a = pick_spots(fresh_world, cfg, random.Random("5:tags"))
    b = pick_spots(fresh_world, cfg, random.Random("5:tags"))
    assert [(s.letter, s.name) for s in a] == [(s.letter, s.name) for s in b]


# --- starts ----------------------------------------------------------------------------------


def test_tag_starts_dodgers_share_one_boarding_node(fresh_world: World) -> None:
    spots = pick_spots(fresh_world, CFG, random.Random("1:tags"))
    runners, hunters = tag_starts(fresh_world, CFG, spots, random.Random("1:s"), 2, 3)
    assert len(runners) == 2 and runners[0] == runners[1]
    assert runners[0] in fresh_world.boarding_nodes
    assert len(hunters) == 3
    assert set(hunters) <= set(fresh_world.boarding_nodes)
    assert DODGER_SPOT_GAP_M == 300.0


def test_tag_starts_hunters_are_far_in_travel_time(fresh_world: World) -> None:
    spots = pick_spots(fresh_world, CFG, random.Random("2:tags"))
    runners, hunters = tag_starts(fresh_world, CFG, spots, random.Random("2:s"), 1, 2)
    near = set(
        reachable(fresh_world.tt, runners, CFG.start_seconds, CFG.start_gap_min * 60).reached()
    )
    far = [n for n in fresh_world.boarding_nodes if n not in near]
    assert len(hunters) == 2
    if far:
        assert not set(hunters) & near


def test_tag_starts_dodgers_start_at_the_edge_of_the_area(fresh_world: World) -> None:
    cfg = LiveConfig(mode="tags", tag_area_m=700.0, tag_min_gap_m=300.0)
    spots = pick_spots(fresh_world, cfg, random.Random("1:tags"))
    cx = sum(s.pos[0] for s in spots) / len(spots)
    cy = sum(s.pos[1] for s in spots) / len(spots)
    ring = [
        n
        for n in fresh_world.boarding_nodes
        if cfg.tag_area_m <= distance(fresh_world.node_xy[n], (cx, cy)) <= 1.5 * cfg.tag_area_m
        and all(distance(fresh_world.node_xy[n], s.pos) >= DODGER_SPOT_GAP_M for s in spots)
    ]
    for seed in range(5):
        runners, _ = tag_starts(fresh_world, cfg, spots, random.Random(f"{seed}:s"), 1, 2)
        if ring:
            assert runners[0] in ring


def test_tag_starts_is_deterministic(fresh_world: World) -> None:
    spots = pick_spots(fresh_world, CFG, random.Random("3:tags"))
    a = tag_starts(fresh_world, CFG, spots, random.Random("3:s"), 1, 2)
    b = tag_starts(fresh_world, CFG, spots, random.Random("3:s"), 1, 2)
    assert a == b


def test_tag_starts_falls_back_when_nothing_is_far(fresh_world: World) -> None:
    spots = pick_spots(fresh_world, CFG, random.Random("1:tags"))
    cfg = LiveConfig(mode="tags", tag_start_gap_min=600)
    runners, hunters = tag_starts(fresh_world, cfg, spots, random.Random("1:s"), 1, 3)
    assert len(hunters) == 3 and runners[0] not in hunters
