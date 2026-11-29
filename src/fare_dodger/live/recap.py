"""Round-end recap (Tags): who went where, and what happened, bounded in size.

Pure: it knows nothing of :class:`~fare_dodger.live.game.LiveGame`. The game feeds it
positions and events while the round runs and asks for a JSON-ready view once it is over
(the view shows every position, so it must never be sent while the round is running).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from fare_dodger.config import LiveConfig
from fare_dodger.live.world import Point

#: Real seconds between two recorded positions (doubles when a track gets too long).
RECAP_EVERY_REAL_S = 2.0
#: Points per track; when exceeded, every other point is dropped.
RECAP_MAX_POINTS = 90
#: Events kept (the first ones; later ones are dropped).
RECAP_MAX_EVENTS = 40


class Recap:
    def __init__(self, cfg: LiveConfig) -> None:
        self._start = float(cfg.start_seconds)
        self._scale = cfg.time_scale
        self._every = RECAP_EVERY_REAL_S
        self._next = 0.0
        self._last = 0.0
        #: key -> (team, name, positions)
        self._tracks: dict[str, tuple[str, str, list[Point]]] = {}
        self._events: list[tuple[float, str, str | None, Point, str | None]] = []

    def _real(self, t: float) -> float:
        return (t - self._start) / self._scale

    def sample(self, t: float, people: Iterable[tuple[str, str, str, Point]]) -> None:
        """Record ``people`` (key, team ``dodger`` or ``hunter``, name, position) at timetable
        second ``t``, if the next sample time has come."""
        now = self._real(t)
        self._last = max(self._last, now)
        if now < self._next:
            return
        self._next = now + self._every
        for key, team, name, pos in people:
            track = self._tracks.setdefault(key, (team, name, []))
            track[2].append(pos)
        if any(len(track[2]) > RECAP_MAX_POINTS for track in self._tracks.values()):
            for _team, _name, points in self._tracks.values():
                del points[1::2]
            self._every *= 2

    def note(self, t: float, kind: str, spot: str | None, pos: Point, name: str | None) -> None:
        """Record an event (``tag_done``, ``tag_scrubbed``, ``tag_dried``, ``caught``)."""
        if len(self._events) < RECAP_MAX_EVENTS:
            self._events.append((self._real(t), kind, spot, pos, name))

    def view(
        self, latlon: Callable[[Point], list[float]], spots: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """The recap as JSON-ready data. ``spots`` are ``{"letter", "pos" (x, y), "state"}``.
        Track keys are ``d0``, ``d1``, ... and ``h0``, ... (no player ids)."""

        def ll(p: Point) -> list[float]:
            return [round(c, 5) for c in latlon(p)]

        counts = {"dodger": 0, "hunter": 0}
        tracks: list[dict[str, Any]] = []
        for team, name, points in self._tracks.values():
            key = f"{team[0]}{counts[team]}"
            counts[team] += 1
            tracks.append(
                {"key": key, "team": team, "name": name, "points": [ll(p) for p in points]}
            )
        return {
            "length_s": round(self._last),
            "tracks": tracks,
            "events": [
                {"at_s": round(at, 1), "kind": kind, "spot": spot, "pos": ll(pos), "by": by}
                for at, kind, spot, pos, by in self._events
            ],
            "spots": [
                {"letter": s["letter"], "pos": ll(s["pos"]), "state": s["state"]} for s in spots
            ],
        }
