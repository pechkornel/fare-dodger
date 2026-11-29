"""The bot Dodger for Tags rounds.

It knows what a human Dodger knows (see :mod:`fare_dodger.live.dodger_bot`): the hunters in
sight, what it remembers of them, the distance to the nearest one and its own pings. On top
of that it reads the public spot states and knows which spot its teammate bots head for.

It picks the open spot it can reach soonest and that is least guarded by hunters it knows
of, sometimes feinting towards a second spot first (a ping would have shown the hunters
where it is going), rides there by RAPTOR, then stands still on the spot until the tag is
wet. A hunter on foot coming close makes it let go early in the hold and flee. Without a tag
board (classic rounds) it behaves exactly like :class:`BotDodger`.
"""

from __future__ import annotations

import math
import random
from typing import TYPE_CHECKING

from fare_dodger.config import LiveConfig
from fare_dodger.live.bots import leg_ends
from fare_dodger.live.dodger_bot import (
    AVOID_M,
    PLAN_HORIZON_S,
    REPLAN_GAP_S,
    BotDodger,
    Step,
)
from fare_dodger.live.tags import Spot, SpotState, TagBoard
from fare_dodger.live.world import Point, World, distance
from fare_dodger.routing.journey import RideLeg
from fare_dodger.routing.raptor import RaptorResult, raptor

if TYPE_CHECKING:
    from fare_dodger.live.game import LiveGame

#: Score penalty (seconds) for each known hunter within ``GUARD_RADIUS_M`` of a spot.
GUARD_PENALTY_S = 240.0
GUARD_RADIUS_M = 250.0
#: Random jitter on spot scores (seconds).
JITTER_S = 60.0
#: Chance of heading for a decoy spot first, and when the bot gives the decoy up: within this
#: distance of it (m), after this long (timetable s), or right after its own ping.
FEINT_PROB = 0.0
FEINT_SWITCH_M = 700.0
FEINT_MAX_S = 120.0
#: The bot stops and holds within this share of ``tag_radius_m`` of the spot.
HOLD_SHARE = 0.6
#: A threatened hold is only given up while less than this share of it is done.
LET_GO_BELOW = 2 / 3
#: After its own tag, spots far from the wet one score this much better (seconds per metre).
WET_FAR_S_PER_M = 0.1


class TagDodgerBot(BotDodger):
    """A Dodger bot that goes to tag spots and holds there."""

    def __init__(self, world: World, cfg: LiveConfig, rng: random.Random, runner: int = 0) -> None:
        super().__init__(world, cfg, rng, runner)
        #: The spot it means to tag, and the decoy it heads for first (if feinting).
        self.goal: str | None = None
        self.decoy: str | None = None
        self.feint_t = 0.0
        #: Whether it is standing on its goal holding the action key.
        self.holding = False

    @property
    def key(self) -> str:
        return f"r{self.runner}"

    # --- the loop --------------------------------------------------------------------------

    def _target(self, game: LiveGame) -> Point | None:
        board = game.tags
        if board is None:
            return super()._target(game)
        d, t = game.runners[self.runner].traveller, game.t
        if d.ride is not None or d.held_until is not None:
            self._let_go(game)
        if self.holding:
            self._sense(game)
            if self._keep_holding(game, board):
                return None
            if self.flee_dir is not None:
                return None
        elif self.goal is not None and board.spot(self.goal).state is not SpotState.OPEN:
            self._drop(t)  # tagged by someone, or being tagged: pick another
        self._maybe_switch(game, board)
        if self._arrived(game, board):
            self._sense(game)
            self.steps, d.waiting_for = [], None
            self.holding = d.hold = True
            return None
        return super()._target(game)

    def _let_go(self, game: LiveGame) -> None:
        self.holding = False
        game.runners[self.runner].traveller.hold = False

    def _drop(self, t: float) -> None:
        """Forget the goal and the way there; plan afresh."""
        self.goal = self.decoy = None
        self.steps = []
        self.next_plan = t

    def _keep_holding(self, game: LiveGame, board: TagBoard) -> bool:
        """Carry on holding? ``False`` once done, lost or given up (``flee_dir`` is set when
        a hunter drove it off)."""
        assert self.goal is not None
        spot = board.spot(self.goal)
        mine = spot.holder == self.key
        done = spot.tagger == self.key and spot.state is not SpotState.OPEN
        lost = spot.state is not SpotState.OPEN and not done and not mine
        if done or lost:
            self._let_go(game)
            self._drop(game.t)
            return False
        progress = spot.progress_s / game.cfg.tag_hold_real_s if mine else 0.0
        if progress < LET_GO_BELOW:
            self.flee_dir = self._flee(game)
            if self.flee_dir is not None:
                self._let_go(game)
                self._drop(game.t)
                return False
        return True

    def _arrived(self, game: LiveGame, board: TagBoard) -> bool:
        if self.goal is None or self.decoy is not None or self.holding:
            return False
        d = game.runners[self.runner].traveller
        if d.ride is not None or d.held_until is not None or d.brewing_until is not None:
            return False
        if any(s.leg is not None for s in self.steps):
            return False
        spot = board.spot(self.goal)
        return distance(d.pos, spot.pos) <= HOLD_SHARE * game.cfg.tag_radius_m

    def _maybe_switch(self, game: LiveGame, board: TagBoard) -> None:
        """Give up the decoy and head for the real goal."""
        if self.decoy is None or self.goal is None:
            return
        d, t = game.runners[self.runner].traveller, game.t
        if d.ride is not None or d.held_until is not None:
            return
        pinged = any(p.runner == self.runner and p.time >= self.feint_t for p in game.pings)
        near = distance(d.pos, board.spot(self.decoy).pos) <= FEINT_SWITCH_M
        if not (near or pinged or t - self.feint_t >= FEINT_MAX_S):
            return
        self.decoy = None
        found = self._search(game)
        route = None if found is None else self._route(*found, board.spot(self.goal))
        d.waiting_for = None
        if route is None:
            self._drop(t)
        else:
            self.steps = route[0]

    # --- planning --------------------------------------------------------------------------

    def _plan(self, game: LiveGame) -> None:
        board = game.tags
        if board is None:
            super()._plan(game)
            return
        t = game.t
        if t - self.last_plan < REPLAN_GAP_S:
            return
        self.last_plan = t
        self.steps, self.riding, self.goal, self.decoy = [], False, None, None
        candidates = self._candidates(game, board)
        found = self._search(game)
        if found is None or not candidates:
            return
        plans: list[tuple[Spot, list[Step], bool]] = []
        for spot in self._rank(game, board, found[1], candidates):
            route = self._route(*found, spot)
            if route is not None:
                plans.append((spot, *route))
        if not plans:
            return
        plans = [p for p in plans if p[2]] + [p for p in plans if not p[2]]
        spot, steps, _ = plans[0]
        self.goal, self.steps = spot.letter, steps
        if self.rng.random() < FEINT_PROB and len(plans) >= 2:
            self.decoy, self.steps, self.feint_t = plans[1][0].letter, plans[1][1], t

    def _candidates(self, game: LiveGame, board: TagBoard) -> list[Spot]:
        """Open spots that no teammate bot is heading for (any open spot if all are taken)."""
        open_spots = [s for s in board.spots if s.state is SpotState.OPEN]
        taken = {
            r.bot.goal
            for r in game.runners
            if r.index != self.runner and isinstance(r.bot, TagDodgerBot) and not r.caught
        }
        free = [s for s in open_spots if s.letter not in taken]
        return free or open_spots

    def _search(self, game: LiveGame) -> tuple[int, RaptorResult] | None:
        """One RAPTOR run from the station nearest to the Dodger."""
        world = self.world
        origin = world.nearest_node(game.runners[self.runner].traveller.pos)
        if origin is None:
            return None
        start = int(game.t)
        return origin, raptor(world.tt, [origin], start, start + PLAN_HORIZON_S)

    def _rank(
        self, game: LiveGame, board: TagBoard, result: RaptorResult, spots: list[Spot]
    ) -> list[Spot]:
        """Reachable spots, best first: soonest there (walk included), least guarded by the
        hunters it knows of, far from its own wet tags."""
        xy, start = self.world.node_xy, int(game.t)
        hunters = [s.pos for s in self.known()]
        wet = [
            s.pos
            for s in board.spots
            if s.tagger == self.key and s.state in (SpotState.WET, SpotState.SCRUBBING)
        ]
        walk = game.cfg.walk_speed_mps

        def score(spot: Spot) -> float:
            arrival = result.arrival(spot.node)
            if arrival is None:
                return math.inf
            guards = sum(1 for h in hunters if distance(h, spot.pos) <= GUARD_RADIUS_M)
            far = sum(distance(w, spot.pos) for w in wet)
            return (
                (arrival - start)
                + distance(xy[spot.node], spot.pos) / walk
                + GUARD_PENALTY_S * guards
                + self.rng.uniform(0, JITTER_S)
                - WET_FAR_S_PER_M * far
            )

        scored = sorted((score(s), s.letter, s) for s in spots)
        return [s for sc, _, s in scored if sc < math.inf]

    def _route(
        self, origin: int, result: RaptorResult, spot: Spot
    ) -> tuple[list[Step], bool] | None:
        """The steps to ``spot`` (the journey to its station, then a walk onto the spot) and
        whether they pass the base bot's safety checks."""
        if result.arrival(spot.node) is None:
            return None
        world, xy = self.world, self.world.node_xy
        steps: list[Step] = []
        safe = True
        if spot.node != origin:
            journey = result.journey(spot.node)
            steps = [
                Step(end, leg) if isinstance(leg, RideLeg) else Step(end)
                for leg, (_, end) in zip(journey.legs, leg_ends(world, journey), strict=True)
            ]
            known = self.known()
            trips = {s.trip for s in known if s.trip is not None}
            on_foot = [s.pos for s in known if s.trip is None]
            for leg in journey.rides:
                if leg.trip in trips or any(
                    distance(xy[node], h) < AVOID_M
                    for node in (leg.from_node, leg.to_node)
                    for h in on_foot
                ):
                    safe = False
        steps.append(Step(spot.pos))
        return steps, safe
