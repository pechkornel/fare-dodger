"""Bounty Hunter bots for Tags rounds.

The bots guard the tag spots, rotate between them on every ping, and retake a finished tag:
the two bots nearest to a wet tag go to it and hold still until it is scrubbed or dry.

They only use what a human hunter would know: the spots' places, the pings, and the events
that tell hunters about a finished tag (``tag_done``), a scrub (``tag_scrubbed``) and a dry
tag (``tag_dried``). Tags in progress are never read.
"""

from __future__ import annotations

import random

from fare_dodger.config import LiveConfig
from fare_dodger.live.bots import Agent, BountyHunters, Ping
from fare_dodger.live.tags import Spot, TagBoard, TagEvent
from fare_dodger.live.world import Point, World, distance

#: Scrubbers stand within this share of the tag radius from the spot.
SCRUB_RADIUS_SHARE = 0.5
#: Hunters retaking a wet tag.
SCRUBBERS_PER_SPOT = 2


class TagHunters(BountyHunters):
    def __init__(
        self,
        world: World,
        cfg: LiveConfig,
        starts: list[int],
        rng: random.Random,
        board: TagBoard,
    ) -> None:
        super().__init__(world, cfg, starts, rng)
        self.board = board
        #: Letters of the finished tags the hunters were told about, not yet scrubbed or dry.
        self.wet: set[str] = set()
        #: Letters of the tags the hunters were told have dried.
        self.dry: set[str] = set()
        spots = board.spots
        self._focus: Point = (
            (sum(s.pos[0] for s in spots) / len(spots), sum(s.pos[1] for s in spots) / len(spots))
            if spots
            else (0.0, 0.0)
        )
        self.assign_guards(self._focus)

    # --- knowledge -------------------------------------------------------------------------

    def on_tag_event(self, ev: TagEvent) -> None:
        """Told about every tag event of the round; only finished, scrubbed and dried tags
        are used (a human hunter is not told about a tag in progress)."""
        if ev.kind == "tag_done":
            self.wet.add(ev.letter)
            self._retake(ev.letter)
        elif ev.kind in ("tag_scrubbed", "tag_dried"):
            self.wet.discard(ev.letter)
            if ev.kind == "tag_dried":
                self.dry.add(ev.letter)
            for agent in self.agents:
                if agent.scrubbing and agent.spot == ev.letter:
                    agent.scrubbing, agent.spot = False, None
            self.assign_guards(self._focus)

    def on_pings(self, pings: list[Ping]) -> None:
        """Share the team over the Dodgers' reports as the classic bots do, then rotate the
        guards: the spots nearest the newest report are guarded first."""
        if not pings:
            return
        super().on_pings(pings)
        self._focus = self.last_pings[0].pos
        self.assign_guards(self._focus)

    def add(self, pos: Point) -> None:
        super().add(pos)
        self.assign_guards(self._focus)

    # --- guards ----------------------------------------------------------------------------

    def _open_spots(self) -> list[Spot]:
        gone = self.dry | self.wet
        return [s for s in self.board.spots if s.letter not in gone]

    def assign_guards(self, focus: Point) -> None:
        """Give the free bots a spot to guard. The open spots, nearest to ``focus`` first, go
        each to the nearest free bot. Bots left over keep their classic targets."""
        order = sorted(self._open_spots(), key=lambda s: (distance(s.pos, focus), s.letter))
        free = [i for i, a in enumerate(self.agents) if not a.scrubbing]
        for i in free:
            self.agents[i].spot = None
        xy = self.world.node_xy
        for spot in order:
            if not free:
                break
            best = min(
                free,
                key=lambda i: (distance(xy[self._planning_node(self.agents[i])], xy[spot.node]), i),
            )
            free.remove(best)
            agent = self.agents[best]
            agent.spot = spot.letter
            if agent.target != spot.node:
                agent.target = spot.node
                agent.needs_replan = True

    def _retake(self, letter: str) -> None:
        """The nearest bots go and scrub the wet tag at ``letter``."""
        spot = self.board.spot(letter)
        free = [i for i, a in enumerate(self.agents) if not a.scrubbing]
        free.sort(key=lambda i: (distance(self.agents[i].pos, spot.pos), i))
        for i in free[:SCRUBBERS_PER_SPOT]:
            agent = self.agents[i]
            agent.scrubbing, agent.spot = True, letter
            agent.target, agent.needs_replan = spot.node, True
        self.assign_guards(self._focus)

    def scrubbers(self) -> list[int]:
        """Indices of the bot hunters holding the action key this substep: on foot, standing
        within half the tag radius of a wet spot they were sent to."""
        result: list[int] = []
        for i, agent in enumerate(self.agents):
            if agent.spot is None or not (agent.scrubbing and agent.spot in self.wet):
                continue
            if agent.trip is not None:
                continue
            spot = self.board.spot(agent.spot)
            if distance(agent.pos, spot.pos) <= self.cfg.tag_radius_m * SCRUB_RADIUS_SHARE:
                result.append(i)
        return result

    # --- movement --------------------------------------------------------------------------

    def _advance_agent(
        self,
        agent: Agent,
        index: int,
        t: float,
        dt: float,
        dodgers: list[tuple[Point, bool]],
        step: float,
    ) -> None:
        # Scrubbers do not chase: they have a tag to retake.
        super()._advance_agent(agent, index, t, dt, [] if agent.scrubbing else dodgers, step)

    def _post(self, agent: Agent, index: int, t: float) -> Point | None:
        if agent.spot is None:
            return super()._post(agent, index, t)
        if agent.trip is not None or (agent.plan is not None and t < agent.plan.arrival):
            return None
        spot = self.board.spot(agent.spot)
        if agent.node != spot.node or agent.target != spot.node:
            return None
        if agent.scrubbing:
            return spot.pos if agent.spot in self.wet else None
        station = self.world.node_xy[spot.node]
        d = distance(station, spot.pos)
        guard = self.cfg.tag_guard_m
        if d <= guard:
            return spot.pos
        f = guard / d
        return (
            spot.pos[0] + (station[0] - spot.pos[0]) * f,
            spot.pos[1] + (station[1] - spot.pos[1]) * f,
        )

    def _pick_target(self, agent: Agent, t: float) -> int:
        if agent.spot is not None:
            return self.board.spot(agent.spot).node
        return super()._pick_target(agent, t)
