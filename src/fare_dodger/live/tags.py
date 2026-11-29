"""Tags mode: the objective rules, with no knowledge of :class:`~fare_dodger.live.game.LiveGame`.

Each round has a few tag spots (landmarks near stations). A Dodger holds still at a spot to
tag it; the tag stays wet for a while and hunters who hold still at it scrub it away; a tag
that stays wet dries for good. The Dodgers win when enough tags have dried.

:class:`TagBoard` works in *real* seconds and is fed, every substep, the people who are
holding this substep. :func:`pick_spots` and :func:`tag_starts` choose where the round is
played, from their own random streams so classic dice never change.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from enum import StrEnum

from fare_dodger.config import LiveConfig
from fare_dodger.live.landmarks import Landmark
from fare_dodger.live.world import Point, World, distance
from fare_dodger.routing.raptor import reachable

#: Dodgers start at least this far from every spot (when the network allows it).
DODGER_SPOT_GAP_M = 300.0
#: The Dodgers start at one of the outermost stations: this share of the boarding stations
#: (at least three), ranked by distance from the middle of the spots.
EDGE_SHARE = 0.25
#: The Dodgers start at most this many times ``tag_area_m`` from the centre.
AREA_EDGE_MAX = 1.5

_LETTERS = "ABCDEF"


class SpotState(StrEnum):
    OPEN = "open"
    TAGGING = "tagging"
    WET = "wet"
    SCRUBBING = "scrubbing"
    DRY = "dry"


@dataclass
class Spot:
    letter: str
    name: str
    #: Landmark kind, or "station" for a spot at a stop.
    kind: str
    #: Name of the nearest boarding station.
    near: str
    #: That station's node.
    node: int
    pos: Point
    state: SpotState = SpotState.OPEN
    #: Held so far by ``holder`` (tagging or scrubbing), in real seconds.
    progress_s: float = 0.0
    #: Key of who is tagging or scrubbing.
    holder: str | None = None
    holder_name: str | None = None
    wet_left_s: float = 0.0
    #: Key of who made the current wet or dry tag.
    tagger: str | None = None
    tagger_name: str | None = None
    #: Real seconds since the last scrub (display only), ``None`` once it has faded.
    scrubbed_ago_s: float | None = None


@dataclass(frozen=True, slots=True)
class Holder:
    """Someone who is holding still (the action key) this substep."""

    #: ``"r<runner index>"`` for a Dodger, ``"p:<pid>"`` for a human hunter,
    #: ``"b<agent index>"`` for a bot hunter.
    key: str
    dodger: bool
    pos: Point
    name: str


@dataclass(frozen=True, slots=True)
class TagEvent:
    #: ``tag_started``, ``tag_cancelled``, ``tag_done``, ``scrub_started``,
    #: ``scrub_cancelled``, ``tag_scrubbed`` or ``tag_dried``.
    kind: str
    letter: str
    pos: Point
    key: str | None
    name: str | None


class TagBoard:
    """The state machine of every spot of one round (see the module docstring)."""

    def __init__(self, spots: list[Spot], cfg: LiveConfig) -> None:
        self.spots = spots
        self.cfg = cfg
        #: Dried tags that win the round for the Dodgers.
        self.to_win = min(cfg.tags_to_win, len(spots))

    def spot(self, letter: str) -> Spot:
        for s in self.spots:
            if s.letter == letter:
                return s
        raise KeyError(letter)

    def spot_at(self, pos: Point) -> Spot | None:
        """The nearest spot within ``tag_radius_m`` of ``pos``."""
        best: Spot | None = None
        best_d = self.cfg.tag_radius_m
        for s in self.spots:
            d = distance(pos, s.pos)
            if d <= best_d:
                best, best_d = s, d
        return best

    @property
    def dried(self) -> int:
        return sum(1 for s in self.spots if s.state is SpotState.DRY)

    @property
    def won(self) -> bool:
        return self.dried >= self.to_win

    def step(self, real_dt: float, holders: list[Holder]) -> list[TagEvent]:
        """Advance every spot by ``real_dt`` real seconds, given who is holding now."""
        cfg = self.cfg
        at: dict[str, list[Holder]] = {}
        for h in sorted(holders, key=lambda h: h.key):
            target = self.spot_at(h.pos)
            if target is not None:
                at.setdefault(target.letter, []).append(h)
        events: list[TagEvent] = []

        def emit(s: Spot, kind: str, key: str | None, name: str | None) -> None:
            events.append(TagEvent(kind, s.letter, s.pos, key, name))

        for s in sorted(self.spots, key=lambda s: s.letter):
            here = at.get(s.letter, [])
            dodgers = [h for h in here if h.dodger]
            hunters = [h for h in here if not h.dodger]

            if s.state in (SpotState.OPEN, SpotState.TAGGING) and s.scrubbed_ago_s is not None:
                # The scrubbed clock runs on while a tag is under way, so hunters (who see a
                # tagging spot as open) cannot tell it from the label running out.
                s.scrubbed_ago_s += real_dt
                if s.scrubbed_ago_s >= cfg.tag_scrubbed_real_s:
                    s.scrubbed_ago_s = None

            if s.state is SpotState.OPEN:
                if dodgers:
                    first = dodgers[0]
                    s.state = SpotState.TAGGING
                    s.holder, s.holder_name, s.progress_s = first.key, first.name, 0.0
                    emit(s, "tag_started", first.key, first.name)

            elif s.state is SpotState.TAGGING and not any(h.key == s.holder for h in dodgers):
                emit(s, "tag_cancelled", s.holder, s.holder_name)
                s.state = SpotState.OPEN
                s.holder, s.holder_name, s.progress_s = None, None, 0.0
                continue

            if s.state is SpotState.TAGGING:
                s.progress_s += real_dt
                if s.progress_s >= cfg.tag_hold_real_s:
                    s.state = SpotState.WET
                    s.scrubbed_ago_s = None
                    s.wet_left_s = cfg.tag_wet_real_s
                    s.tagger, s.tagger_name = s.holder, s.holder_name
                    s.holder, s.holder_name, s.progress_s = None, None, 0.0
                    emit(s, "tag_done", s.tagger, s.tagger_name)
                continue

            if s.state is SpotState.WET and hunters:
                first = hunters[0]
                s.state = SpotState.SCRUBBING
                s.holder, s.holder_name, s.progress_s = first.key, first.name, 0.0
                emit(s, "scrub_started", first.key, first.name)

            elif s.state is SpotState.SCRUBBING and not any(h.key == s.holder for h in hunters):
                emit(s, "scrub_cancelled", s.holder, s.holder_name)
                s.state = SpotState.WET
                s.holder, s.holder_name, s.progress_s = None, None, 0.0

            if s.state is SpotState.SCRUBBING:
                s.progress_s += real_dt
                if s.progress_s >= cfg.tag_scrub_real_s:
                    emit(s, "tag_scrubbed", s.holder, s.holder_name)
                    s.state = SpotState.OPEN
                    s.holder, s.holder_name, s.progress_s = None, None, 0.0
                    s.tagger, s.tagger_name = None, None
                    s.wet_left_s = 0.0
                    s.scrubbed_ago_s = 0.0
                    continue

            if s.state in (SpotState.WET, SpotState.SCRUBBING):
                s.wet_left_s -= real_dt
                if s.wet_left_s <= 0:
                    s.wet_left_s = 0.0
                    s.state = SpotState.DRY
                    s.holder, s.holder_name, s.progress_s = None, None, 0.0
                    emit(s, "tag_dried", s.tagger, s.tagger_name)
        return events


# --- choosing spots --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Candidate:
    name: str
    kind: str
    pos: Point
    node: int


def _centroid(points: list[Point]) -> Point:
    return (sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points))


def _candidates(world: World, cfg: LiveConfig) -> list[_Candidate]:
    boarding = world.boarding_nodes
    if not boarding:
        return []
    out: list[_Candidate] = []
    for lm in world.landmarks:
        assert isinstance(lm, Landmark)
        node = min(boarding, key=lambda n: (distance(lm.pos, world.node_xy[n]), n))
        if distance(lm.pos, world.node_xy[node]) <= cfg.tag_station_m:
            out.append(_Candidate(lm.name, lm.kind, lm.pos, node))
    if len(out) < cfg.tag_spots:
        for node in boarding:
            pos = world.stop_xy[node]
            if any(distance(pos, c.pos) < cfg.tag_min_gap_m / 2 for c in out):
                continue
            out.append(_Candidate(f"{world.tt.node_name[node]} stop", "station", pos, node))
    return sorted(out, key=lambda c: (c.name, c.pos[0], c.pos[1]))


#: The area is widened by this factor per step when it holds too few candidates.
AREA_WIDEN = 1.25
#: The centre station keeps this share of ``tag_area_m`` from the edge of the network.
CENTRE_MARGIN = 0.5


def _spread(pool: list[_Candidate], n: int, gap: float, rng: random.Random) -> list[_Candidate]:
    """Up to ``n`` of ``pool`` (shuffled), at least ``gap`` apart where possible, then the
    ones farthest from the rest."""
    pool = list(pool)
    rng.shuffle(pool)
    chosen: list[_Candidate] = []
    for c in pool:
        if len(chosen) == n:
            break
        if all(distance(c.pos, o.pos) >= gap for o in chosen):
            chosen.append(c)
    rest = [c for c in pool if c not in chosen]
    while len(chosen) < n and rest:
        best = min(
            rest,
            key=lambda c: (
                -min((distance(c.pos, o.pos) for o in chosen), default=0.0),
                c.name,
                c.pos,
            ),
        )
        chosen.append(best)
        rest.remove(best)
    return chosen


def _fits(pool: list[_Candidate], n: int, gap: float) -> bool:
    """Can ``n`` of ``pool`` be picked at least ``gap`` apart?"""
    chosen: list[_Candidate] = []
    for c in sorted(pool, key=lambda c: (c.name, c.pos)):
        if all(distance(c.pos, o.pos) >= gap for o in chosen):
            chosen.append(c)
            if len(chosen) == n:
                return True
    return False


def _area_centre(world: World, cfg: LiveConfig, rng: random.Random) -> Point | None:
    """A boarding station away from the network's edge (any station if none is)."""
    nodes = world.boarding_nodes
    if not nodes:
        return None
    xs = [world.node_xy[n][0] for n in nodes]
    ys = [world.node_xy[n][1] for n in nodes]
    margin = CENTRE_MARGIN * cfg.tag_area_m

    def inside(n: int) -> bool:
        x, y = world.node_xy[n]
        return (
            x - min(xs) >= margin
            and max(xs) - x >= margin
            and y - min(ys) >= margin
            and max(ys) - y >= margin
        )

    pool = [n for n in nodes if inside(n)] or list(nodes)
    return world.node_xy[rng.choice(sorted(pool))]


def pick_spots(world: World, cfg: LiveConfig, rng: random.Random) -> list[Spot]:
    """Choose ``tag_spots`` spots, random but spread out, lettered clockwise from north.

    A centre station is drawn first and the spots come from the candidates within
    ``tag_area_m`` of it (the area widens step by step when it holds too few). Landmarks near
    a boarding station are preferred; when there are too few, stations fill in. Fewer spots
    come back only when the district has fewer candidates than that.
    """
    pool = _candidates(world, cfg)
    centre = _area_centre(world, cfg, rng)
    gap = min(cfg.tag_min_gap_m, cfg.tag_area_m / 2)
    inside = pool
    if centre is not None:
        radius = cfg.tag_area_m
        reach = max((distance(c.pos, centre) for c in pool), default=0.0)
        while radius < reach:
            inside = [c for c in pool if distance(c.pos, centre) <= radius]
            if _fits(inside, cfg.tag_spots, gap):
                break
            radius *= AREA_WIDEN
        else:
            inside = pool
    chosen = _spread(inside, cfg.tag_spots, gap, rng)
    if not chosen:
        return []
    cx, cy = _centroid([c.pos for c in chosen])

    def bearing(c: _Candidate) -> float:
        return math.degrees(math.atan2(c.pos[0] - cx, c.pos[1] - cy)) % 360.0

    chosen.sort(key=lambda c: (bearing(c), c.name))
    return [
        Spot(
            letter=_LETTERS[i],
            name=c.name,
            kind=c.kind,
            near=world.tt.node_name[c.node],
            node=c.node,
            pos=c.pos,
        )
        for i, c in enumerate(chosen)
    ]


def tag_starts(
    world: World,
    cfg: LiveConfig,
    spots: list[Spot],
    rng: random.Random,
    n_runners: int,
    n_hunters: int,
) -> tuple[list[int], list[int]]:
    """Start nodes: the Dodgers together at an edge station, the hunters nearer the middle
    and at least ``start_gap_min`` minutes of travel away when the network allows it."""
    nodes = world.boarding_nodes or list(range(world.tt.n_nodes))
    centre = _centroid([s.pos for s in spots]) if spots else _centroid(list(world.node_xy))

    def from_centre(n: int) -> float:
        return distance(world.node_xy[n], centre)

    def clear_of_spots(n: int) -> bool:
        return all(distance(world.node_xy[n], s.pos) >= DODGER_SPOT_GAP_M for s in spots)

    # The edge of the area: about ``tag_area_m`` to 1.5 times it from the centre, then a
    # wider band, then (tiny networks) the outermost stations.
    outer: list[int] = []
    clear: list[int] = []
    for lo in (1.0, 0.75, 0.5, 0.25):
        band = [
            n
            for n in nodes
            if lo * cfg.tag_area_m <= from_centre(n) <= AREA_EDGE_MAX * cfg.tag_area_m * (2 - lo)
        ]
        clear = [n for n in band if clear_of_spots(n)]
        if clear:
            break
    if not clear:
        outer = sorted(nodes, key=lambda n: (-from_centre(n), n))
        outer = outer[: min(len(outer), max(3, math.ceil(len(outer) * EDGE_SHARE)))]
        clear = [n for n in outer if clear_of_spots(n)]
    dodger_node = rng.choice(sorted(clear or outer))
    if cfg.tag_start_m > 0 and spots:
        # Fixed distances from spot A (the tutorial): the Dodgers about ``tag_start_m`` away,
        # the hunters at the farthest stations.
        a = spots[0].pos

        def from_a(n: int) -> float:
            return distance(world.node_xy[n], a)

        dodger_node = min(nodes, key=lambda n: (abs(from_a(n) - cfg.tag_start_m), n))
        farthest = sorted((n for n in nodes if n != dodger_node), key=lambda n: (-from_a(n), n))
        farthest = farthest or [dodger_node]
        return [dodger_node] * n_runners, [farthest[k % len(farthest)] for k in range(n_hunters)]

    near = set(
        reachable(world.tt, [dodger_node], cfg.start_seconds, cfg.start_gap_min * 60).reached()
    )
    far = sorted((n for n in nodes if n not in near), key=lambda n: (from_centre(n), n))
    if not far:
        far = sorted(
            (n for n in nodes if n != dodger_node),
            key=lambda n: (-distance(world.node_xy[n], world.node_xy[dodger_node]), n),
        ) or [dodger_node]
    return [dodger_node] * n_runners, [far[k % len(far)] for k in range(n_hunters)]
