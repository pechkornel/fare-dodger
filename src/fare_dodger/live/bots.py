"""Bot Bounty Hunters for the live game.

Each Bounty Hunter follows a RAPTOR journey (walk and ride legs on real trips) to a target
station. Targets come from what the team knows: before the first ping they spread over the
district. After a ping they cover the stations the Dodger could have reached since then
(farthest-point spread, starting at the pinged station). A Bounty Hunter on foot who sees the
Dodger on foot gives chase directly, and walks back to the network when it loses sight.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from fare_dodger.config import LiveConfig
from fare_dodger.live.streets import RouteFollower
from fare_dodger.live.world import Point, World, distance
from fare_dodger.routing.journey import Journey, RideLeg
from fare_dodger.routing.raptor import raptor, reachable

#: Stations the Dodger could reach this long after a ping are covered by the first targets.
PING_SPREAD_S = 300
#: Extra look-ahead when idle Bounty Hunters pick a new station to search.
SEARCH_LOOKAHEAD_S = 120
#: Journeys longer than this are not planned.
PLAN_HORIZON_S = 3600
#: A Bounty Hunter with nowhere to go waits this long before looking again.
IDLE_WAIT_S = 20


@dataclass(frozen=True, slots=True)
class Ping:
    time: int
    pos: Point
    node: int
    #: Which Dodger was reported (index into the round's runners).
    runner: int = 0
    #: The Dodger is known to stay at ``pos`` until this time (held for a fine, or in jail).
    until: float = 0.0


@dataclass(frozen=True, slots=True)
class AgentState:
    pos: Point
    #: Trip the agent is riding, if any.
    trip: int | None
    #: Station the agent is standing at (waiting or idle), if any.
    node: int | None


def leg_ends(world: World, journey: Journey) -> list[tuple[Point, Point]]:
    """Where each leg of ``journey`` starts and ends: rides at their vehicles' stop points,
    walks between the neighbouring rides (or station centres)."""
    legs = journey.legs
    rides: list[tuple[Point, Point] | None] = [
        (
            world.stop_point(leg.pattern, leg.board_pos),
            world.stop_point(leg.pattern, leg.alight_pos),
        )
        if isinstance(leg, RideLeg)
        else None
        for leg in legs
    ]
    ends: list[tuple[Point, Point]] = []
    for k, leg in enumerate(legs):
        ride = rides[k]
        if ride is not None:
            ends.append(ride)
            continue
        start = ends[-1][1] if ends else world.node_xy[leg.from_node]
        after = rides[k + 1] if k + 1 < len(legs) else None
        ends.append((start, after[0] if after is not None else world.node_xy[leg.to_node]))
    return ends


def journey_state(world: World, journey: Journey, t: float) -> AgentState:
    """Where someone following ``journey`` is at time ``t``."""
    ends = leg_ends(world, journey)
    for leg, (start, end) in zip(journey.legs, ends, strict=True):
        if t < leg.dep:
            return AgentState(start, None, leg.from_node)
        if t <= leg.arr:
            if isinstance(leg, RideLeg):
                state = world.trip_state(leg.trip, t)
                return AgentState(state.pos if state else end, leg.trip, None)
            f = (t - leg.dep) / (leg.arr - leg.dep) if leg.arr > leg.dep else 1.0
            return AgentState(world.walk_point(start, end, f), None, None)
    dest = journey.destination
    return AgentState(ends[-1][1] if ends else world.node_xy[dest], None, dest)


def journey_goal(world: World, journey: Journey, t: float) -> Point:
    """Where someone on foot following ``journey`` heads at time ``t``: the end of the walk
    under way, or where the next vehicle stops."""
    ends = leg_ends(world, journey)
    for leg, (start, end) in zip(journey.legs, ends, strict=True):
        if t < leg.dep:
            return start
        if t <= leg.arr:
            return start if isinstance(leg, RideLeg) else end
    return ends[-1][1] if ends else world.node_xy[journey.destination]


@dataclass
class Agent:
    node: int
    pos: Point
    target: int
    plan: Journey | None = None
    needs_replan: bool = True
    chasing: bool = False
    #: Walking back to this station after a chase.
    returning_to: int | None = None
    trip: int | None = field(default=None)
    #: Idle until this time (no journey found).
    idle_until: float = 0.0
    #: Street route while chasing or walking back.
    follower: RouteFollower = field(default_factory=RouteFollower)
    #: Tags: letter of the spot this agent guards or scrubs, if any.
    spot: str | None = None
    #: Tags: heading for (or standing at) a wet spot to scrub it.
    scrubbing: bool = False


class BountyHunters:
    def __init__(
        self, world: World, cfg: LiveConfig, starts: list[int], rng: random.Random
    ) -> None:
        self.world = world
        self.cfg = cfg
        self.rng = rng
        self.last_ping: Ping | None = None
        #: The latest report of each Dodger still in play.
        self.last_pings: list[Ping] = []
        targets = self._spread(list(range(world.tt.n_nodes)), len(starts), seed_node=None)
        self.agents = [
            Agent(node, world.node_xy[node], target)
            for node, target in zip(starts, self._assign(starts, targets), strict=True)
        ]

    def add(self, pos: Point) -> None:
        """A new bot at ``pos`` (a human who left): it walks to the nearest station, and the
        team is shared out again over the latest reports."""
        node = self.world.nearest_node(pos)
        if node is None:
            return
        self.agents.append(Agent(node, pos, node, returning_to=node))
        if self.last_pings:
            self.on_pings(self.last_pings)

    # --- knowledge -------------------------------------------------------------------------

    def on_ping(self, ping: Ping) -> None:
        self.on_pings([ping])

    def on_pings(self, pings: list[Ping]) -> None:
        """New reports (the latest of each Dodger still in play): share the team between
        them, the freshest first, and spread each share over where that Dodger could be."""
        if not pings:
            return
        pings = sorted(pings, key=lambda p: (-p.time, p.runner))
        self.last_ping, self.last_pings = pings[0], pings
        k, m = len(self.agents), len(pings)
        targets: list[int] = []
        for i, ping in enumerate(pings):
            share = k // m + (1 if i < k % m else 0)
            if share == 0:
                continue
            # A Dodger held in place cannot go far: cover only where they can get once free.
            horizon = max(0, PING_SPREAD_S - int(max(0.0, ping.until - ping.time)))
            spread = reachable(self.world.tt, [ping.node], ping.time, horizon).reached()
            targets += self._spread(spread or [ping.node], share, seed_node=ping.node)
        origins = [self._planning_node(a) for a in self.agents]
        for agent, target in zip(self.agents, self._assign(origins, targets), strict=True):
            agent.target = target
            agent.needs_replan = True

    def _spread(self, nodes: list[int], k: int, seed_node: int | None) -> list[int]:
        """``k`` stations spread over ``nodes`` (farthest-point sampling)."""
        xy = self.world.node_xy
        if k == 0:
            return []
        if seed_node is None:
            cx = sum(xy[n][0] for n in nodes) / len(nodes)
            cy = sum(xy[n][1] for n in nodes) / len(nodes)
            seed_node = min(nodes, key=lambda n: (distance(xy[n], (cx, cy)), n))
        chosen = [seed_node]
        while len(chosen) < k:
            candidates = [n for n in nodes if n not in chosen]
            if not candidates:
                chosen.append(chosen[len(chosen) % len(chosen)])
                continue
            chosen.append(
                max(candidates, key=lambda n: (min(distance(xy[n], xy[c]) for c in chosen), -n))
            )
        return chosen

    def _assign(self, origins: list[int], targets: list[int]) -> list[int]:
        """Greedy nearest assignment: each target to the closest unassigned Bounty Hunter."""
        xy = self.world.node_xy
        result = [-1] * len(origins)
        free = set(range(len(origins)))
        for target in targets:
            best = min(free, key=lambda i: (distance(xy[origins[i]], xy[target]), i))
            result[best] = target
            free.discard(best)
        return result

    def _planning_node(self, agent: Agent) -> int:
        if agent.plan is not None:
            return agent.plan.destination
        return agent.returning_to if agent.returning_to is not None else agent.node

    # --- movement --------------------------------------------------------------------------

    def advance(self, t: float, dt: float, dodgers: list[tuple[Point, bool]]) -> None:
        """Move every Bounty Hunter for ``dt`` seconds. ``dodgers`` are the Dodgers still in
        play: position, and whether on foot (only those can be seen and chased)."""
        if t < self.cfg.start_seconds + self.cfg.bot_wait_real_s * self.cfg.time_scale:
            return
        step = self.cfg.walk_speed_mps * self.cfg.bot_walk_factor * dt
        for index, agent in enumerate(self.agents):
            self._advance_agent(agent, index, t, dt, dodgers, step)

    def _advance_agent(
        self,
        agent: Agent,
        index: int,
        t: float,
        dt: float,
        dodgers: list[tuple[Point, bool]],
        step: float,
    ) -> None:
        """Move one Bounty Hunter (the body of :meth:`advance`)."""
        on_foot = agent.trip is None
        in_sight = [
            pos
            for pos, foot in dodgers
            if foot and on_foot and distance(agent.pos, pos) <= self.cfg.sight_radius_m
        ]
        dodger = min(in_sight, key=lambda p: distance(agent.pos, p), default=None)
        if dodger is not None:
            if not agent.chasing:
                agent.follower.reset()
            agent.chasing, agent.plan, agent.returning_to = True, None, None
            agent.pos = self.world.walk_towards(agent.follower, agent.pos, dodger, step)
            return
        if agent.chasing:
            agent.chasing = False
            nearest = self.world.nearest_node(agent.pos)
            agent.returning_to = nearest if nearest is not None else agent.node
            agent.follower.reset()
        spot = self._post(agent, index, t)
        if spot is not None:  # at the reported station: walk to the door
            if agent.returning_to is None:
                agent.returning_to = agent.node
                agent.follower.reset()
            agent.pos = self.world.walk_towards(agent.follower, agent.pos, spot, step)
            return
        if agent.returning_to is not None:
            home = self.world.node_xy[agent.returning_to]
            agent.pos = self.world.walk_towards(agent.follower, agent.pos, home, step)
            if agent.pos == home:
                agent.node, agent.returning_to = agent.returning_to, None
                agent.needs_replan = True
            return
        self._follow(agent, t, step)

    def _post(self, agent: Agent, index: int, t: float) -> Point | None:
        """Where ``agent`` stands once idle at its station (``None``: it keeps moving)."""
        return self._held_spot(agent, t)

    def _held_spot(self, agent: Agent, t: float) -> Point | None:
        """Where a Dodger is held (a fine, the jail), if this Bounty Hunter has reached the
        reported station on foot and the Dodger is still held: stations are where the bots'
        journeys end, and a jail can be a street away."""
        if agent.trip is not None or (agent.plan is not None and t < agent.plan.arrival):
            return None
        for ping in self.last_pings:
            if ping.until > t and agent.node == ping.node:
                return ping.pos
        return None

    def _follow(self, agent: Agent, t: float, step: float) -> None:
        if agent.plan is not None:
            state = journey_state(self.world, agent.plan, t)
            if state.trip is None:
                # On foot the bot walks (never jumps) to where its journey goes next: the end
                # of this walk, or where the next vehicle stops. Late is fine, until it is
                # too late to board.
                goal = journey_goal(self.world, agent.plan, t)
                agent.pos = self.world.walk_towards(agent.follower, agent.pos, goal, step)
                agent.trip = None
            elif agent.trip is None and not self._can_board(agent, state.trip, t):
                missed = self.world.nearest_node(agent.pos)
                agent.node = missed if missed is not None else agent.node
                agent.plan, agent.needs_replan = None, True
            else:
                agent.pos, agent.trip = state.pos, state.trip
            if agent.plan is not None and state.node is not None:
                agent.node = state.node
            if agent.plan is not None and t >= agent.plan.arrival:
                # The last leg can still be running at its arrival second (state.node is None):
                # the next journey starts from where this one ended, never from its origin.
                agent.node, agent.trip = agent.plan.destination, None
                agent.plan = None
            elif not (agent.needs_replan and state.node is not None):
                return
        if agent.plan is None and not agent.needs_replan:
            if t < agent.idle_until:
                return
            agent.target = self._pick_target(agent, t)
        # Plan from when it can be at its station: it may still be walking there.
        late = distance(agent.pos, self.world.node_xy[agent.node]) / self.cfg.walk_speed_mps
        agent.plan = self._plan(agent.node, agent.target, t + late)
        agent.needs_replan = False
        if agent.plan is None:
            agent.trip = None
            agent.idle_until = t + IDLE_WAIT_S

    def _can_board(self, agent: Agent, trip: int, t: float) -> bool:
        """Whether ``agent``, on foot, made it to where ``trip`` stops in time."""
        assert agent.plan is not None
        for leg, (start, _) in zip(agent.plan.legs, leg_ends(self.world, agent.plan), strict=True):
            if isinstance(leg, RideLeg) and leg.trip == trip:
                return distance(agent.pos, start) <= self.cfg.board_radius_m
        return True

    def _pick_target(self, agent: Agent, t: float) -> int:
        """The next station an idle ``agent`` searches."""
        return self._search_target(t)

    def _search_target(self, t: float) -> int:
        """A station the Dodger could be at now, given the last ping (any before one)."""
        tt = self.world.tt
        if not self.last_pings:
            return self.rng.randrange(tt.n_nodes)
        ping = self.rng.choice(self.last_pings)
        horizon = int(t) - ping.time + SEARCH_LOOKAHEAD_S
        nodes = reachable(tt, [ping.node], ping.time, horizon).reached()
        return self.rng.choice(nodes) if nodes else ping.node

    def _plan(self, origin: int, target: int, t: float) -> Journey | None:
        if origin == target:
            return None
        start = int(t)
        result = raptor(self.world.tt, [origin], start, start + PLAN_HORIZON_S)
        if result.arrival(target) is None:
            return None
        return result.journey(target)

    def states(self) -> list[AgentState]:
        return [
            AgentState(a.pos, a.trip, a.node if a.trip is None and a.plan is None else None)
            for a in self.agents
        ]
