"""Suggested routes: where to go next to reach a Tags spot, from the existing RAPTOR router.

A hint is computed from one player's own view only: their position, the time and the spots
they may target (the caller passes the targets that player's own view allows). Nothing here
reads hunters, other Dodgers, tickets or inspections, so a hint cannot leak hidden state.

:class:`RouteHints` caches one hint per player, so the snapshot (20 Hz) never runs RAPTOR by
itself: a hint is recomputed on a slow timer, when the player strays, misses the vehicle, or
when the targets change.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from fare_dodger.live.bots import leg_ends
from fare_dodger.live.world import Point, World, distance
from fare_dodger.routing.journey import RideLeg
from fare_dodger.routing.raptor import raptor

if TYPE_CHECKING:
    from fare_dodger.config import LiveConfig

#: Recompute at least this often (real seconds).
ROUTE_REFRESH_REAL_S = 6.0
#: Never more often than this per player (real seconds).
ROUTE_MIN_GAP_REAL_S = 1.0
#: On foot, this far from where the hint was computed: recompute (metres).
ROUTE_MOVE_M = 60.0
#: Server wide cap on RAPTOR runs for hints per real second, across all rooms.
ROUTE_BUDGET_PER_S = 20
#: RAPTOR search window (timetable seconds).
ROUTE_HORIZON_S = 1800
#: All leg paths together, after thinning.
ROUTE_MAX_POINTS = 80
#: Straight-line walk estimate times this (streets bend).
WALK_DETOUR = 1.3
#: Walk legs shorter than this (metres) are left out.
MIN_WALK_M = 1.0


@dataclass(frozen=True, slots=True)
class Target:
    letter: str
    #: The spot's boarding station.
    node: int
    pos: Point


@dataclass(frozen=True, slots=True)
class HintLeg:
    kind: Literal["walk", "ride"]
    path: tuple[Point, ...]
    #: Timetable seconds.
    dep: int
    arr: int
    trip: int | None = None
    #: ``Mode.value`` for rides.
    mode: str | None = None
    route: str | None = None
    headsign: str | None = None
    from_name: str | None = None
    to_name: str | None = None
    #: Where the vehicle stops for boarding.
    board: Point | None = None


@dataclass(frozen=True, slots=True)
class RouteHint:
    spot: str
    origin: Point
    #: Computed at (timetable seconds).
    t: float
    #: At the spot (timetable seconds).
    arrive: float
    legs: tuple[HintLeg, ...]

    @property
    def trips(self) -> tuple[int, ...]:
        return tuple(leg.trip for leg in self.legs if leg.trip is not None)

    @property
    def first_ride(self) -> HintLeg | None:
        return next((leg for leg in self.legs if leg.kind == "ride"), None)


def thin(points: list[Point], n: int) -> list[Point]:
    """At most ``n`` of ``points`` (at least 2), evenly spaced by index, both ends kept."""
    n = max(n, 2)
    if len(points) <= n:
        return list(points)
    last = len(points) - 1
    picks = sorted({round(i * last / (n - 1)) for i in range(n)})
    return [points[i] for i in picks]


def _budgets(sizes: list[int], cap: int) -> list[int]:
    """How many points each path may keep: proportional, at least 2 each, ``cap`` in all."""
    total = sum(sizes)
    if total <= cap:
        return list(sizes)
    out = [max(2, size * cap // total) for size in sizes]
    while sum(out) > cap and max(out) > 2:
        out[out.index(max(out))] -= 1
    return out


def suggest(
    world: World, cfg: LiveConfig, pos: Point, t: float, targets: list[Target]
) -> RouteHint | None:
    """The quickest way from ``pos`` at ``t`` (timetable seconds) to one of ``targets``, or
    ``None`` without targets or when the best one is already within tagging reach."""
    if not targets:
        return None
    origin = world.nearest_node(pos)
    if origin is None:
        return None
    walk = cfg.walk_speed_mps
    t0 = int(t + world.stop_distance(pos, origin) / walk)
    result = raptor(world.tt, [origin], t0, t0 + ROUTE_HORIZON_S)

    def walk_arrival(target: Target) -> float:
        return t + distance(pos, target.pos) * WALK_DETOUR / walk

    def transit_arrival(target: Target) -> float | None:
        arrival = result.arrival(target.node)
        if arrival is None:
            return None
        return arrival + distance(world.node_xy[target.node], target.pos) / walk

    def best_time(target: Target) -> float:
        by_foot, by_transit = walk_arrival(target), transit_arrival(target)
        return by_foot if by_transit is None else min(by_foot, by_transit)

    best = min(targets, key=lambda x: (best_time(x), x.letter))
    if distance(pos, best.pos) <= cfg.tag_radius_m:
        return None

    by_foot, by_transit = walk_arrival(best), transit_arrival(best)
    journey = result.journey(best.node) if by_transit is not None else None
    if journey is None or by_foot <= (by_transit or 0.0) or not journey.rides:
        return _finish(
            pos, t, by_foot, best.letter, [_walk(world, pos, best.pos, int(t), int(by_foot))]
        )

    legs: list[HintLeg] = []
    cur, clock = pos, int(t)
    for leg, (start, end) in zip(journey.legs, leg_ends(world, journey), strict=True):
        if distance(cur, start) > MIN_WALK_M:
            legs.append(_walk(world, cur, start, clock, leg.dep))
        if isinstance(leg, RideLeg):
            legs.append(
                HintLeg(
                    "ride",
                    tuple(world.ride_path(leg.pattern, leg.board_pos, leg.alight_pos)),
                    leg.dep,
                    leg.arr,
                    trip=leg.trip,
                    mode=leg.mode.value,
                    route=leg.route_name,
                    headsign=world.headsign(leg.trip),
                    from_name=world.tt.node_name[leg.from_node],
                    to_name=world.tt.node_name[leg.to_node],
                    board=start,
                )
            )
        else:
            legs.append(_walk(world, start, end, leg.dep, leg.arr))
        cur, clock = end, leg.arr
    arrive = by_transit or float(clock)
    if distance(cur, best.pos) > MIN_WALK_M:
        legs.append(_walk(world, cur, best.pos, clock, int(arrive)))
    return _finish(pos, t, arrive, best.letter, legs)


def _walk(world: World, a: Point, b: Point, dep: int, arr: int) -> HintLeg:
    """A walking leg: along the streets when the world has them, else a straight line.
    The path is thinned later with all the others (``ROUTE_MAX_POINTS``)."""
    if world.streets is None:
        return HintLeg("walk", (a, b), dep, arr)
    return HintLeg("walk", (a, *world.streets.route(a, b), b), dep, arr)


def _finish(origin: Point, t: float, arrive: float, spot: str, legs: list[HintLeg]) -> RouteHint:
    budgets = _budgets([len(leg.path) for leg in legs], ROUTE_MAX_POINTS)
    thinned = tuple(
        HintLeg(
            leg.kind,
            tuple(thin(list(leg.path), budget)),
            leg.dep,
            leg.arr,
            leg.trip,
            leg.mode,
            leg.route,
            leg.headsign,
            leg.from_name,
            leg.to_name,
            leg.board,
        )
        for leg, budget in zip(legs, budgets, strict=True)
    )
    return RouteHint(spot, origin, t, arrive, thinned)


class RouteBudget:
    """Token bucket: at most ``rate`` hint computations per real second, burst of ``rate``.

    One instance is shared by every :class:`RouteHints`, so RAPTOR cannot hog the game loop
    however many players ask. A player refused keeps the cached hint and asks again later.
    """

    def __init__(
        self, rate: int = ROUTE_BUDGET_PER_S, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.rate = rate
        self.clock = clock
        self._tokens = float(rate)
        self._last = clock()

    def take(self) -> bool:
        now = self.clock()
        self._tokens = min(float(self.rate), self._tokens + (now - self._last) * self.rate)
        self._last = now
        if self._tokens < 1.0:
            return False
        self._tokens -= 1.0
        return True

    def refill(self) -> None:
        self._tokens = float(self.rate)
        self._last = self.clock()


#: The shared budget of the running server.
ROUTE_BUDGET = RouteBudget()


@dataclass(slots=True)
class _Entry:
    hint: RouteHint | None
    t: float
    origin: Point
    letters: frozenset[str]
    #: The trip the player was riding when this hint was computed and it is not in the hint
    #: (kept until they alight, so a ride off the hint does not recompute every second).
    off_ride: int | None = None


class RouteHints:
    """Per-player cache, so the 20 Hz snapshot never runs RAPTOR by itself."""

    def __init__(self, world: World, cfg: LiveConfig, budget: RouteBudget | None = None) -> None:
        self.world = world
        self.cfg = cfg
        self.budget = ROUTE_BUDGET if budget is None else budget
        self._entries: dict[str, _Entry] = {}

    def drop(self, key: str) -> None:
        self._entries.pop(key, None)

    def get(
        self,
        key: str,
        pos: Point,
        t: float,
        targets: list[Target],
        riding: int | None,
        waiting: int | None,
    ) -> RouteHint | None:
        """The hint for player ``key``: the cached one, or a fresh one when it is stale.

        ``riding`` is the trip the player is on and ``waiting`` the trip they wait to board.
        """
        entry = self._entries.get(key)
        if entry is None or self._stale(entry, pos, t, targets, riding, waiting):
            if not self.budget.take():
                return None if entry is None else entry.hint  # over budget: ask again later
            hint = suggest(self.world, self.cfg, pos, t, targets)
            off = (
                riding
                if riding is not None and (hint is None or riding not in hint.trips)
                else None
            )
            entry = _Entry(hint, t, pos, frozenset(x.letter for x in targets), off)
            self._entries[key] = entry
        return entry.hint

    def _stale(
        self,
        entry: _Entry,
        pos: Point,
        t: float,
        targets: list[Target],
        riding: int | None,
        waiting: int | None,
    ) -> bool:
        scale = self.cfg.time_scale
        if t - entry.t < ROUTE_MIN_GAP_REAL_S * scale:
            return False
        hint = entry.hint
        letters = {x.letter for x in targets}
        if hint is None:
            return bool(letters - entry.letters) or t - entry.t >= ROUTE_REFRESH_REAL_S * scale
        if hint.spot not in letters:
            return True
        trips = hint.trips
        if riding is not None and riding not in trips:
            return entry.off_ride != riding  # one recompute per off-hint ride
        if riding is None and entry.off_ride is not None:
            return True  # alighted: plan again from here
        following = riding is not None
        if not following and t - entry.t >= ROUTE_REFRESH_REAL_S * scale:
            return True
        if not following and distance(pos, entry.origin) > ROUTE_MOVE_M:
            return True
        first = hint.first_ride
        if following or first is None:
            return False
        # The first ride left and the player is neither on it nor waiting for it: missed.
        return first.dep < t and first.trip != waiting
