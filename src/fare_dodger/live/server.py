"""HTTP + WebSocket server for the live game: rooms of human players, filled up with bots.

The server owns the game state. A player opens ``/ws`` and sends one of::

    {"type": "create", "size": 1 | 2 | 3, "rounds": 3 | 6, "name": str,
     "mode": "classic" | "tags"}                         # 1v1, 2v2 or 3v3
    {"type": "join", "code": str, "name": str}           # an open room, by its code
    {"type": "solo", "role": "dodger" | "hunter" | null, "rounds": 3 | 6,
     "mode": "classic" | "tags", "tutorial": bool}       # started at once
    {"type": "resume", "code": str, "token": str}        # take your place back (see below)
    {"type": "leave", "code": str, "token": str}         # give a held seat up from a new socket

``rounds`` is the match length: best of 3 (quick) or best of 6 (long; the default). ``mode`` is
the room's rules, ``"classic"`` or ``"tags"``; anything else (or nothing) means the config default.
``"tutorial": true`` (a real bool, on ``solo`` only) makes a guided first round: Tags, the Dodger
side, one spot, one slow bot hunter (see ``TUTORIAL_RULES``). The room plays that one round and
never starts another; its snapshot ``room`` block has ``"tutorial": true``.

(``/ws?role=dodger`` is a shortcut for ``solo``.) After ``create``, ``join``, ``solo`` or
``resume`` the server first sends ``{"type": "welcome", "pid": str, "token": str, "code": str,
"grace_s": float}``: keep the ``code`` and the secret ``token`` to come back with ``resume``
after a dropped connection (a phone that locks or changes network); ``grace_s`` is how long
the seat is held. A socket replaced by a resume is closed with code 4001, reason "replaced".
In the lobby players join the smaller team;
any player may ``{"type": "team"}`` to switch if there is room, and the host sends
``{"type": "start"}`` when ready: empty places are played by bots, and a random team runs
first. During a match each player sends key state and actions::

    {"type": "keys", "up": bool, "down": bool, "left": bool, "right": bool}
    {"type": "use"}                 # board / get off / stay on / stop waiting
    {"type": "wait", "index": int, "trip": int}  # wait for a listed departure (by trip)
    {"type": "ticket"}              # buy a ticket at the current stop
    {"type": "coffee"}              # buy a coffee at the current café
    {"type": "mark", "pos": [lat, lon]}  # ping a spot for your team (middle mouse button)
    {"type": "hold", "on": bool}    # Tags: hold or release the action key at a tag spot
    {"type": "next"}                # host: start the next round now
    {"type": "restart"}             # host: back to the lobby once the match is over
    {"type": "leave"}               # give up your place at once (lobby or match)

The room sends every player ``{"type": "lobby", ...}`` while waiting, and ~20 times a second
``{"type": "snapshot", ...}`` (their own view of the round, plus ``"match"`` and ``"room"``)
while playing (not to a player who is away). ``"plan": true`` marks a Tags round in its plan
phase (only keys, hold, tickets, coffee and pings are accepted).
Errors arrive as ``{"type": "error", "message": str}``.

Safety caps (environment variables, for a public server): at most ``FARE_DODGER_MAX_MATCHES``
rooms at once (20), at most ``FARE_DODGER_MAX_MATCHES_PER_IP`` rooms per client address (2;
an IPv6 address counts by its /64; behind Cloudflare the ``CF-Connecting-IP`` header,
believed only from a peer inside ``FARE_DODGER_TRUSTED_PROXIES``: loopback and private
ranges by default), and a room closes when its last player leaves or after
``FARE_DODGER_IDLE_S`` seconds (120) without input from anyone; five times that while a
match is being played, since standing still is part of the game.

When a socket closes the player is "away", not gone: the seat is held and the character
stands still (keys cleared). ``resume`` with the matching code and token (no per-address
room cap check, since a phone can change network) swaps in the new socket. After
``FARE_DODGER_RESUME_S`` seconds (60) away a bot takes the seat, as for a ``leave``. A solo
match is paused while its only player is away, and then waits ``FARE_DODGER_RESUME_SOLO_S``
seconds (120) instead. The ``leave`` hello (code and token) frees a held seat at once; it
answers ``{"type": "left"}`` and closes, and a token that matches nothing just closes. When
the server is full, a new room replaces the room that has been fully away the longest.
A wrong or expired token gets an ``error`` and the socket is closed. At most 30 resume or
leave hellos a minute per address are accepted; over that the socket gets an ``error`` and a
close.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import math
import mimetypes
import os
import random
import secrets
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from fare_dodger.config import LiveConfig
from fare_dodger.live.admin import Admin, memory_mib
from fare_dodger.live.districts import DistrictPool
from fare_dodger.live.game import AHEAD_M, Keys, LiveGame, Role, world_view
from fare_dodger.live.match import District, Match, Team
from fare_dodger.live.ratelimit import AttemptLimiter

STATIC_DIR = Path(__file__).parent / "static"
# Some platforms (the Windows registry) do not know the manifest type.
mimetypes.add_type("application/manifest+json", ".webmanifest")
TICK_S = 0.05
#: Longest real-time gap simulated in one tick (avoids jumps after a stall).
MAX_TICK_S = 0.25
#: Real seconds between the end of a round and the next one (the host can skip it).
ROUND_BREAK_S = 8.0

#: Config overrides of the guided first round: one spot about 500 m from the player, one bot
#: hunter that starts far away, waits 20 s and walks at half speed, a short round.
TUTORIAL_RULES: dict[str, Any] = {
    "mode": "tags",
    "tag_spots": 1,
    "tags_to_win": 1,
    "tag_round_real_s": 60.0,
    "tag_plan_real_s": 8.0,
    "tag_hunter_extra": 0,
    "tag_ping_every_s": 900,
    "tag_start_m": 500.0,
    "bot_walk_factor": 0.5,
    "bot_wait_real_s": 20.0,
    "inspected_share": 0.0,
    "start_times": (),
    "start_time": "10:00",
    "regulation_rounds": 2,
}
#: Seconds a new connection has to say what it wants.
HELLO_TIMEOUT_S = 30.0
#: A snapshot that cannot be sent this fast is skipped for that player.
SEND_TIMEOUT_S = 0.5
#: During a match, a room closes after this many times ``idle_s`` without input.
IN_MATCH_IDLE_FACTOR = 5
SIZES = (1, 2, 3)
#: Match lengths a room can pick (regulation rounds): quick and long.
ROUNDS = (3, 6)
CODE_LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ"  # no I or O
NAME_MAX = 16
#: Longest room code and token a resume or leave hello may carry (the real ones are 4 and 22).
CODE_MAX = 8
TOKEN_MAX = 64
#: Seconds a host can be away before a connected player takes the host role.
HOST_AWAY_S = 10.0
#: WebSocket close code (and reason "replaced") for a socket that a resume took over.
REPLACED_CODE = 4001
#: Most addresses the resume and leave limiter tracks at once (the oldest window goes first).
MAX_LIMITER_KEYS = 4096
TOO_MANY_TRIES = "Too many tries from this connection. Wait a minute and try again."


IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network
#: Peers whose ``CF-Connecting-IP`` header is believed: loopback and private ranges, because
#: the cloudflared container reaches the game from a private Docker address.
DEFAULT_TRUSTED_PROXIES = (
    "127.0.0.0/8, ::1/128, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, fc00::/7"
)


def parse_networks(text: str) -> tuple[IPNetwork, ...]:
    """Comma-separated CIDRs (a bare address is a single host); empty means none."""
    return tuple(ipaddress.ip_network(p.strip()) for p in text.split(",") if p.strip())


def parse_ip(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        ip = ipaddress.ip_address(text.strip())
    except ValueError:
        return None
    return ip.ipv4_mapped if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped else ip


def address_key(text: str) -> str:
    """What the per-address cap counts: an IPv4 address as is, an IPv6 address by its /64
    (one subscriber gets a whole /64, so single addresses would dodge the cap), an
    IPv4-mapped one as its IPv4 address; anything unparsable (``"?"``) unchanged."""
    ip = parse_ip(text)
    if ip is None:
        return text
    if isinstance(ip, ipaddress.IPv6Address):
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


def client_ip(headers: Mapping[str, str], peer: str | None, trusted: Sequence[IPNetwork]) -> str:
    """The address a connection counts as: ``CF-Connecting-IP`` when the peer is a trusted
    proxy and the header holds an address, else the peer itself (``"?"`` when unknown)."""
    peer_ip = parse_ip(peer) if peer else None
    if peer_ip is not None and any(peer_ip in net for net in trusted):
        claimed = parse_ip(headers.get("cf-connecting-ip", ""))
        if claimed is not None:
            return str(claimed)
    return peer or "?"


def trusted_from_env(text: str) -> tuple[IPNetwork, ...]:
    """The trusted networks from the environment: unset or empty means the default (compose
    passes an unset variable as empty), and ``none`` means nobody."""
    text = text.strip()
    if text.lower() == "none":
        return ()
    return parse_networks(text or DEFAULT_TRUSTED_PROXIES)


@dataclass(frozen=True)
class Limits:
    max_matches: int = 20
    max_per_ip: int = 2
    idle_s: float = 120.0
    #: Seconds a player who lost the connection can take their place back.
    resume_s: float = 60.0
    #: Seconds a solo match (paused while its only player is away) waits for them.
    resume_solo_s: float = 120.0
    #: Resume and leave hellos one address may send in ``resume_window_s`` (not an env setting).
    resume_attempts: int = 30
    resume_window_s: float = 60.0
    #: Networks of the proxies (the tunnel) whose ``CF-Connecting-IP`` header is believed.
    trusted_proxies: tuple[IPNetwork, ...] = parse_networks(DEFAULT_TRUSTED_PROXIES)

    @classmethod
    def from_env(cls) -> Limits:
        env = os.environ
        return cls(
            max_matches=env_count("FARE_DODGER_MAX_MATCHES", cls.max_matches),
            max_per_ip=env_count("FARE_DODGER_MAX_MATCHES_PER_IP", cls.max_per_ip),
            idle_s=env_number("FARE_DODGER_IDLE_S", cls.idle_s),
            resume_s=env_number("FARE_DODGER_RESUME_S", cls.resume_s),
            resume_solo_s=env_number("FARE_DODGER_RESUME_SOLO_S", cls.resume_solo_s),
            trusted_proxies=trusted_from_env(env.get("FARE_DODGER_TRUSTED_PROXIES", "")),
        )


def env_number(name: str, default: float) -> float:
    """A positive, finite number from the environment. Unset or empty means ``default``
    (compose passes an unset variable as empty). Anything else fails at startup: with ``inf``
    or ``nan`` an away seat would never be dropped."""
    text = os.environ.get(name, "").strip()
    if not text:
        return float(default)
    try:
        value = float(text)
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value <= 0:
        msg = f"{name} must be a positive number, not {text!r}"
        raise ValueError(msg)
    return value


def env_count(name: str, default: int) -> int:
    """Like :func:`env_number`, for a cap: a whole number of at least 1 (``0.5`` must not
    round down to a cap of 0)."""
    value = env_number(name, default)
    if not value.is_integer():
        msg = f"{name} must be a whole number, not {os.environ.get(name)!r}"
        raise ValueError(msg)
    return int(value)


RESUME_REFUSED = "That game has ended or your place was given to a bot."


class RefusedError(Exception):
    """A request the server turns down, with a message for the player."""


@dataclass
class Member:
    pid: str
    name: str
    ws: WebSocket
    #: The grouped address key (see ``address_key``), not the raw socket address.
    ip: str
    team: int
    #: Secret that proves a returning socket is this player (sent once, in ``welcome``).
    token: str = field(default_factory=lambda: secrets.token_urlsafe(16))
    #: When the socket closed (monotonic seconds); ``None`` while connected.
    away_since: float | None = None
    #: The ``welcome`` has been sent: only then do lobby and snapshot messages follow.
    welcomed: bool = False
    #: The address key that created or joined the room, the one the per-address cap counts. A
    #: resume changes ``ip`` (the phone moved) but never this.
    origin_ip: str = ""

    def __post_init__(self) -> None:
        self.origin_ip = self.origin_ip or self.ip

    @property
    def online(self) -> bool:
        return self.welcomed and self.away_since is None


@dataclass
class Room:
    code: str
    size: int
    host: str
    #: Regulation rounds of the room's matches.
    rounds: int = ROUNDS[-1]
    #: The rules of the room's matches: "classic" or "tags".
    mode: str = "classic"
    #: A guided first round (see ``TUTORIAL_RULES``): one round, never a second.
    tutorial: bool = False
    members: dict[str, Member] = field(default_factory=dict)
    match: Match | None = None
    last_input: float = 0.0
    #: Loop iterations run so far (tests wait on it to know the clock has been read).
    ticks: int = 0
    task: asyncio.Task[None] | None = None
    lobby_dirty: bool = True
    #: The first district is loading (in the background) for a match about to start.
    starting: bool = False
    #: Background work (district loading) kept alive while it runs.
    tasks: set[asyncio.Task[Any]] = field(default_factory=set)
    #: Each round starts with a countdown (real seconds) while nobody can move.
    frozen_game: LiveGame | None = None
    frozen_until: float = 0.0
    #: The game whose plan phase has been closed (holds cleared).
    released_game: LiveGame | None = None
    round_over_at: float | None = None
    #: Set to close the room (with this message for its players), e.g. by the admin.
    close_reason: str | None = None
    created: float = field(default_factory=time.time)

    def frozen(self, now: float) -> bool:
        return now < self.frozen_until

    def team_members(self, team: int) -> list[Member]:
        return [m for m in self.members.values() if m.team == team]

    def lobby(self, pid: str) -> dict[str, Any]:
        teams = [
            {
                "players": [m.name for m in self.team_members(t)],
                "bots": self.size - len(self.team_members(t)),
            }
            for t in (0, 1)
        ]
        return {
            "type": "lobby",
            "code": self.code,
            "size": self.size,
            "rounds": self.rounds,
            "mode": self.mode,
            "you": pid,
            "team": self.members[pid].team,
            "host": self.host == pid,
            "host_name": self.members[self.host].name if self.host in self.members else "",
            "teams": teams,
            "starting": self.starting,
        }


def minutes(seconds: float) -> str:
    """``"2 minutes"`` (or seconds, for short test limits)."""
    return f"{round(seconds / 60)} minutes" if seconds >= 90 else f"{round(seconds)} seconds"


def clean_name(value: object, fallback: str) -> str:
    name = " ".join(str(value or "").split())[:NAME_MAX]
    return name or fallback


def create_app(
    districts: list[District] | DistrictPool,
    cfg: LiveConfig,
    limits: Limits | None = None,
    admin: Admin | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> FastAPI:
    """``clock`` is the monotonic time source of the room loop (tests inject a fake one)."""
    app = FastAPI(title="Fare Dodger live", docs_url=None, redoc_url=None)
    pool = districts if isinstance(districts, DistrictPool) else DistrictPool.of(districts)
    views: dict[int, dict[str, Any]] = {}
    caps = limits or Limits.from_env()
    hellos = AttemptLimiter(caps.resume_attempts, caps.resume_window_s, MAX_LIMITER_KEYS)
    rooms: dict[str, Room] = {}
    app.state.rooms = rooms

    @app.get("/api/world/{index}")
    async def get_world(index: int) -> dict[str, Any]:
        if not 0 <= index < len(pool):
            raise HTTPException(status_code=404, detail="no such district")
        if index not in views:
            world = await pool.prepare(index)
            views[index] = {**world_view(world, cfg), "name": pool.name(index)}
        return views[index]

    @app.get("/api/ahead/{index}/{pattern}/{pos}")
    def get_ahead(index: int, pattern: int, pos: int) -> dict[str, Any]:
        """The line a vehicle takes from a stop, for the map: departures and rides send only
        ``pattern`` and ``pos``."""
        if not 0 <= index < len(pool) or not pool.ready(index):
            raise HTTPException(status_code=404, detail="no such district")
        world = pool.get(index)
        if not 0 <= pattern < world.tt.n_patterns:
            raise HTTPException(status_code=404, detail="no such line")
        stops = world.tt.pattern_stops(pattern)
        if not 0 <= pos < len(stops) - 1:
            raise HTTPException(status_code=404, detail="no such stop")
        path = world.path_ahead(pattern, pos, 0.0, AHEAD_M)
        return {"path": [[round(c, 6) for c in world.proj.to_latlon(q)] for q in path]}

    @app.get("/api/backdrop")
    def backdrop() -> dict[str, int]:
        """The district behind the menu: one in memory, else a downloaded one (never one that
        would have to be downloaded first)."""
        playable = pool.playable()
        loaded = [i for i in pool.loaded() if i in playable]
        return {"district": loaded[-1] if loaded else playable[0]}

    @app.get("/healthz")
    def health() -> dict[str, Any]:
        return {
            "ok": True,
            "rooms": len(rooms),
            "players": sum(len(r.members) for r in rooms.values()),
        }

    # --- admin -------------------------------------------------------------------------------

    def admin_or_401(request: Request) -> Admin:
        if admin is None:
            raise HTTPException(404, "The admin page is off: set FARE_DODGER_ADMIN_TOKEN.")
        if not admin.allows(request.headers.get("authorization")):
            raise HTTPException(401, "Wrong admin password.")
        return admin

    def room_view(room: Room) -> dict[str, Any]:
        match = room.match
        view: dict[str, Any] = {
            "code": room.code,
            "size": room.size,
            "mode": room.mode,
            "host": room.members[room.host].name if room.host in room.members else "",
            "players": [
                {"name": m.name, "team": "AB"[m.team], "away": m.away_since is not None}
                for m in room.members.values()
            ],
            "state": "lobby" if match is None else "playing",
            "idle_s": round(clock() - room.last_input),
            "age_s": round(time.time() - room.created),
        }
        if match is not None:
            a, b = match.score
            view.update(
                round=match.round_number,
                score=[a, b],
                district=match.districts.name(match.district),
                over=match.winner is not None,
            )
        return view

    @app.get("/admin", include_in_schema=False)
    def admin_page() -> RedirectResponse:
        return RedirectResponse("/admin.html")

    @app.get("/api/admin/status")
    def admin_status(request: Request) -> dict[str, Any]:
        a = admin_or_401(request)
        return {
            "info": a.info,
            "uptime_s": round(time.time() - a.started),
            "memory_mib": memory_mib(),
            "limits": {
                "max_matches": caps.max_matches,
                "max_per_ip": caps.max_per_ip,
                "idle_s": caps.idle_s,
                "resume_s": caps.resume_s,
                "resume_solo_s": caps.resume_solo_s,
            },
            "players": sum(len(r.members) for r in rooms.values()),
            "districts": {
                "loaded": [pool.name(i) for i in pool.loaded()],
                "playable": len(pool.playable()),
                "total": len(pool),
            },
            "rooms": [room_view(r) for r in rooms.values()],
            "update": a.update_state(),
        }

    @app.post("/api/admin/update")
    def admin_update(request: Request) -> dict[str, Any]:
        a = admin_or_401(request)
        a.request_update()
        return {"ok": True, "update": a.update_state()}

    @app.post("/api/admin/rooms/{code}/close")
    def admin_close(code: str, request: Request) -> dict[str, Any]:
        admin_or_401(request)
        room = rooms.get(code.upper())
        if room is None:
            raise HTTPException(404, "No such room.")
        room.close_reason = "The admin closed this game."
        return {"ok": True}

    # --- rooms -----------------------------------------------------------------------------

    def rooms_of_ip(ip: str) -> int:
        return sum(any(m.origin_ip == ip for m in r.members.values()) for r in rooms.values())

    def find_member(code: str, token: str) -> tuple[Room, Member] | None:
        """The member of room ``code`` whose token matches (constant-time compare)."""
        if len(code) > CODE_MAX or len(token) > TOKEN_MAX:
            return None
        room = rooms.get(code.strip().upper())
        if room is None:
            return None
        wanted = token.encode()
        found = None
        for m in room.members.values():
            if secrets.compare_digest(m.token.encode(), wanted):
                found = m
        return None if found is None else (room, found)

    def check_ip(ip: str) -> None:
        if rooms_of_ip(ip) >= caps.max_per_ip:
            msg = f"You are already in {caps.max_per_ip} games from this connection."
            raise RefusedError(msg)

    def evict_longest_away() -> bool:
        """Close the room whose members are all away and have been for the longest time.

        A room has been away since its latest member left, and is a candidate only once it
        has been fully away for half its grace (a brief drop is not worth a seat). Rooms with
        anybody connected are never touched. Returns whether a room was closed."""
        now = clock()
        since: dict[str, float] = {}
        for room in rooms.values():
            stamps = [m.away_since for m in room.members.values()]
            if room.members and all(t is not None for t in stamps):
                latest = max(t for t in stamps if t is not None)
                if now - latest >= grace_for(room) / 2:
                    since[room.code] = latest
        if not since:
            return False
        victim = rooms[min(since, key=lambda code: since[code])]
        for pid in list(victim.members):
            leave(victim, pid)  # bots take the seats, and the last one out closes the room
        close(victim)
        return True

    def new_room(
        size: int,
        member: Member,
        rounds: object = None,
        mode: object = None,
        tutorial: bool = False,
    ) -> Room:
        check_ip(member.ip)  # first, so a refused create never closes another room
        if len(rooms) >= caps.max_matches and not evict_longest_away():
            msg = "The server is full right now. Try again in a few minutes."
            raise RefusedError(msg)
        code = "".join(secrets.choice(CODE_LETTERS) for _ in range(4))
        while code in rooms:
            code = "".join(secrets.choice(CODE_LETTERS) for _ in range(4))
        room = Room(
            code,
            size,
            member.pid,
            rounds if rounds in ROUNDS else ROUNDS[-1],
            "tags" if tutorial else mode if isinstance(mode, str) and mode in MODES else cfg.mode,
            tutorial,
        )
        room.last_input = clock()
        room.members[member.pid] = member
        rooms[code] = room
        room.task = asyncio.create_task(run_room(room))
        return room

    def join_room(code: str, member: Member) -> Room:
        room = rooms.get(code.strip().upper())
        if room is None:
            msg = f"No game with code {code.strip().upper() or '?'}."
            raise RefusedError(msg)
        # Starting: the teams are set while the first district loads.
        if room.match is not None or room.starting:
            msg = "That game has already started."
            raise RefusedError(msg)
        counts = [len(room.team_members(t)) for t in (0, 1)]
        if min(counts) >= room.size:
            msg = "That game is full."
            raise RefusedError(msg)
        check_ip(member.ip)
        if counts[0] == counts[1]:
            member.team = random.randrange(2)
        else:
            member.team = 0 if counts[0] < counts[1] else 1
        room.members[member.pid] = member
        room.lobby_dirty = True
        return room

    def background(room: Room, coro: Any) -> None:
        task = asyncio.ensure_future(coro)
        room.tasks.add(task)
        task.add_done_callback(room.tasks.discard)

    def preload(room: Room, index: int) -> None:
        """Load a district in the background (a no-op when it is ready or loading)."""
        if not pool.ready(index):
            background(room, pool.prepare(index))

    def start_match(room: Room, start: Role | None = None) -> None:
        """Set up a match; it starts once its first district is loaded (in the background)."""
        if room.starting or room.match is not None:
            return
        teams = []
        for t in (0, 1):
            players = [(m.pid, m.name) for m in room.team_members(t)]
            default = "Bots" if not players else f"Team {'AB'[t]}"
            teams.append(Team(default if len(players) != 1 else players[0][1], players))
        seed = cfg.seed if cfg.seed is not None else random.randrange(2**31)
        first = start or random.choice((Role.DODGER, Role.HUNTER))
        rules: dict[str, Any] = {"regulation_rounds": room.rounds, "mode": room.mode}
        if room.tutorial:
            rules.update(TUTORIAL_RULES)
        match_cfg = cfg.model_copy(update=rules)
        match = Match(pool, match_cfg, seed, teams=teams, size=room.size, start=first, begin=False)

        def begin() -> None:
            match.begin()
            room.match = match
            room.round_over_at = None

        if pool.ready(match.upcoming_district()):
            begin()
            return
        room.starting = True
        room.lobby_dirty = True

        async def load_then_begin() -> None:
            try:
                await pool.prepare(match.upcoming_district())
            finally:
                room.starting = False
                room.lobby_dirty = True
            if room.code in rooms:
                begin()

        background(room, load_then_begin())

    def next_host(room: Room) -> str:
        """A connected human first, else whoever is there."""
        online = [m.pid for m in room.members.values() if m.online]
        return online[0] if online else next(iter(room.members))

    def hand_over_host(room: Room, now: float) -> None:
        """A host away for ``HOST_AWAY_S`` hands the room to a connected human, if any."""
        host = room.members.get(room.host)
        if host is None or host.away_since is None or now - host.away_since <= HOST_AWAY_S:
            return
        for m in room.members.values():
            if m.online:
                room.host = m.pid
                room.lobby_dirty = True
                return

    def leave(room: Room, pid: str) -> None:
        room.members.pop(pid, None)
        if room.match is not None:
            room.match.drop_player(pid)  # bots take their seat in the next rounds
            if pid in room.match.game.humans:
                room.match.game.make_bot(pid)  # and in this one
        if room.host == pid and room.members:
            room.host = next_host(room)
        room.lobby_dirty = True
        if not room.members:
            close(room)

    def close(room: Room) -> None:
        rooms.pop(room.code, None)
        if room.task is not None and room.task is not asyncio.current_task():
            room.task.cancel()

    async def send(member: Member, message: dict[str, Any]) -> None:
        with contextlib.suppress(Exception):
            await asyncio.wait_for(member.ws.send_json(message), SEND_TIMEOUT_S)

    async def run_room(room: Room) -> None:
        last = clock()
        try:
            while room.code in rooms:
                now = clock()
                room.ticks += 1
                paused = solo_paused(room)
                # The idle clock runs on real input only (``handle``), never on a pause or a
                # resume. A paused solo room therefore ends at the solo grace or at the idle
                # limit, whichever comes first (with the defaults, 120 s against 600 s).
                # Hiding still or riding a long way is playing too, so a match in progress
                # gets longer: only an abandoned match goes that long without a key pressed.
                playing = room.match is not None and room.match.winner is None
                idle_s = caps.idle_s * (IN_MATCH_IDLE_FACTOR if playing else 1)
                if room.close_reason is None and now - room.last_input > idle_s:
                    room.close_reason = f"Closed after {minutes(idle_s)} without anyone playing."
                if room.close_reason is not None:
                    for m in list(room.members.values()):
                        await send(m, {"type": "closed", "message": room.close_reason})
                        with contextlib.suppress(Exception):
                            await m.ws.close()
                    close(room)
                    return
                match = room.match
                drop_away(room, now)
                if room.code not in rooms:
                    return
                hand_over_host(room, now)
                if match is None:
                    if room.lobby_dirty:
                        room.lobby_dirty = False
                        await asyncio.gather(
                            *(send(m, room.lobby(m.pid)) for m in room.members.values() if m.online)
                        )
                elif paused:
                    # Time stands still, countdown and round break included.
                    gap = now - last
                    room.frozen_until += gap
                    if room.round_over_at is not None:
                        room.round_over_at += gap
                else:
                    step_match(room, match, now, min(now - last, MAX_TICK_S))
                    await asyncio.gather(
                        *(
                            send(m, snapshot(room, match, m.pid, now))
                            for m in list(room.members.values())
                            if m.online and m.pid in match.game.humans
                        )
                    )
                last = now
                await asyncio.sleep(TICK_S)
        except asyncio.CancelledError:
            pass

    def solo_match(room: Room) -> bool:
        """One player and a match in progress (or loading its first district): when that
        player is away nobody is waiting."""
        playing = room.starting or (room.match is not None and room.match.winner is None)
        return playing and len(room.members) == 1

    def solo_paused(room: Room) -> bool:
        return solo_match(room) and next(iter(room.members.values())).away_since is not None

    def grace_for(room: Room) -> float:
        """Seconds the seats of ``room`` are held for a player who is away."""
        return caps.resume_solo_s if solo_match(room) else caps.resume_s

    def drop_away(room: Room, now: float) -> None:
        """Give the seats of players away for too long to bots (a paused solo room waits for
        the longer solo grace instead)."""
        grace = grace_for(room)
        for m in list(room.members.values()):
            if m.away_since is not None and now - m.away_since > grace:
                leave(room, m.pid)
                if room.code not in rooms:
                    return

    def step_match(room: Room, match: Match, now: float, dt: float) -> None:
        if room.frozen_game is not match.game:
            room.frozen_game, room.frozen_until = match.game, now + match.game.cfg.start_freeze_s
            room.round_over_at = None
            # The next round's district loads while this round is played.
            preload(room, match.upcoming_district())
        if not room.frozen(now):
            if room.released_game is not match.game:
                room.released_game = match.game
                match.game.clear_holds()  # a hold set while planning does not carry over
            match.game.step(dt * cfg.time_scale)
        match.update()
        if match.round_recorded and match.winner is None and not room.tutorial:
            if room.round_over_at is None:
                room.round_over_at = now
            elif now - room.round_over_at >= ROUND_BREAK_S:
                next_round(room, match)

    def next_round(room: Room, match: Match) -> None:
        """Start the next round, or wait (a little longer break) until its district is in."""
        upcoming = match.upcoming_district()
        if pool.ready(upcoming):
            match.next_round()
        else:
            preload(room, upcoming)

    def snapshot(room: Room, match: Match, pid: str, now: float) -> dict[str, Any]:
        next_in = None
        if room.round_over_at is not None and match.winner is None and not room.tutorial:
            next_in = round(max(0.0, ROUND_BREAK_S - (now - room.round_over_at)), 1)
        return {
            "type": "snapshot",
            **match.game.snapshot(pid),
            "match": match.view(pid),
            "freeze_s": round(max(0.0, room.frozen_until - now), 2),
            "plan": match.game.tags is not None and room.frozen(now),
            "room": {
                "code": room.code,
                "host": room.host == pid,
                "next_round_in": next_in,
                "tutorial": room.tutorial,
                "players": len(room.members),
                "loading": next_in is not None and not pool.ready(match.upcoming_district()),
            },
        }

    def handle(room: Room, pid: str, msg: dict[str, Any]) -> None:
        kind = msg.get("type")
        if is_real_input(msg):
            room.last_input = clock()
        match = room.match
        host = room.host == pid
        if match is None:
            if kind == "team" and not room.starting:
                member = room.members[pid]
                other = 1 - member.team
                if len(room.team_members(other)) < room.size:
                    member.team = other
                    room.lobby_dirty = True
            elif kind == "start" and host:
                start_match(room)
            return
        if kind == "restart" and host and match.winner is not None:
            room.match = None
            room.lobby_dirty = True
        elif kind == "next" and host and match.round_recorded and not room.tutorial:
            next_round(room, match)
        elif pid in match.game.humans and (
            (isinstance(kind, str) and kind in PLAN_ACTIONS[match.game.tags is not None])
            or not room.frozen(clock())
        ):
            apply_message(match.game, msg, pid)

    @app.websocket("/ws")
    async def play(ws: WebSocket) -> None:
        await ws.accept()
        ip = address_key(
            client_ip(ws.headers, ws.client.host if ws.client else None, caps.trusted_proxies)
        )
        pid = secrets.token_hex(6)
        role = ws.query_params.get("role")
        try:
            hello: Any = (
                {"type": "solo", "role": role}
                if role
                else await asyncio.wait_for(ws.receive_json(), HELLO_TIMEOUT_S)
            )
            if not isinstance(hello, dict):
                hello = {}
            kind = hello.get("type")
            member = Member(pid, clean_name(hello.get("name"), "Player"), ws, ip, 0)
            if kind == "resume":
                if not hellos.allow(ip, clock()):
                    raise RefusedError(TOO_MANY_TRIES)
                found = find_member(str(hello.get("code", "")), str(hello.get("token", "")))
                if found is None:
                    raise RefusedError(RESUME_REFUSED)
                room, member = found
                old = member.ws
                # No per-address check: a phone that changes network changes address.
                member.ws, member.ip, member.away_since, member.welcomed = ws, ip, None, False
                pid = member.pid
                with contextlib.suppress(Exception):
                    await old.close(
                        code=REPLACED_CODE, reason="replaced"
                    )  # a half-open old socket must not linger
            elif kind == "leave":
                if not hellos.allow(ip, clock()):
                    raise RefusedError(TOO_MANY_TRIES)
                found = find_member(str(hello.get("code", "")), str(hello.get("token", "")))
                if found is not None:
                    room, member = found
                    old = member.ws
                    leave(room, member.pid)
                    if old is not ws:
                        with contextlib.suppress(Exception):
                            await old.close()
                    await ws.send_json({"type": "left"})
                await ws.close()
                return
            elif kind == "create":
                size = hello.get("size")
                room = new_room(
                    size if size in SIZES else 1, member, hello.get("rounds"), hello.get("mode")
                )
            elif kind == "join":
                room = join_room(str(hello.get("code", "")), member)
            elif kind == "solo":
                member.name = clean_name(hello.get("name"), "You")
                tutorial = hello.get("tutorial") is True
                room = new_room(1, member, hello.get("rounds"), hello.get("mode"), tutorial)
                wanted = hello.get("role")
                if tutorial:
                    start_match(room, Role.DODGER)
                else:
                    start_match(room, Role(wanted) if wanted in ("dodger", "hunter") else None)
            else:
                msg = "Say create, join, solo or resume first."
                raise RefusedError(msg)
        except RefusedError as exc:
            await ws.send_json({"type": "error", "message": str(exc)})
            await ws.close()
            return
        except (WebSocketDisconnect, TimeoutError, ValueError):
            with contextlib.suppress(Exception):
                await ws.close()
            return
        try:
            # The welcome goes first: run_room sends nothing to a member until it is out.
            await ws.send_json(
                {
                    "type": "welcome",
                    "pid": pid,
                    "token": member.token,
                    "code": room.code,
                    "grace_s": grace_for(room),
                }
            )
            member.welcomed = True
            room.lobby_dirty = True
            while room.members.get(pid) is member:
                msg = await ws.receive_json()
                if member.ws is not ws:
                    break  # a resume took the seat: this socket speaks for nobody now
                if not isinstance(msg, dict) or room.code not in rooms:
                    continue
                if msg.get("type") == "leave":
                    leave(room, pid)
                    break
                handle(room, pid, msg)
        except (WebSocketDisconnect, RuntimeError, ValueError):
            pass
        finally:
            if room.members.get(pid) is member and member.ws is ws:
                # Not gone yet: hold the seat, but stand still, until the player resumes.
                member.away_since = clock()
                if room.match is not None and pid in room.match.game.humans:
                    room.match.game.set_keys(Keys(), pid)
                    room.match.game.set_hold(False, pid)
            elif room.members.get(pid) is None:
                with contextlib.suppress(Exception):
                    await ws.close()

    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


#: Message types that are a player doing something, so the room is not idle.
ACTION_TYPES = frozenset(
    {"use", "wait", "ticket", "coffee", "mark", "hold", "next", "restart", "team", "start"}
)

#: Room rules a client may ask for.
MODES = ("classic", "tags")

#: Messages a human may send before the round starts, by whether it is a Tags round: classic is
#: keys only, Tags is the plan phase (move, buy and ping, but no boarding).
PLAN_ACTIONS: dict[bool, frozenset[str]] = {
    False: frozenset({"keys"}),
    True: frozenset({"keys", "hold", "ticket", "coffee", "mark"}),
}


def is_real_input(msg: dict[str, Any]) -> bool:
    """Whether ``msg`` counts for the idle clock. A keys message counts only when a direction
    or sprint is held: the client sends an all-false one after every resume and page hide."""
    kind = msg.get("type")
    if kind == "keys":
        return any(msg.get(k) for k in ("up", "down", "left", "right", "sprint"))
    if kind == "hold":
        return msg.get("on") is True
    return isinstance(kind, str) and kind in ACTION_TYPES


def apply_message(game: LiveGame, msg: dict[str, Any], pid: str | None = None) -> None:
    kind = msg.get("type")
    if kind == "keys":
        game.set_keys(
            Keys(
                up=bool(msg.get("up")),
                down=bool(msg.get("down")),
                left=bool(msg.get("left")),
                right=bool(msg.get("right")),
                sprint=bool(msg.get("sprint")),
                bearing=float(msg.get("bearing") or 0.0)
                if isinstance(msg.get("bearing"), (int, float))
                else 0.0,
            ),
            pid,
        )
    elif kind == "use":
        game.use(pid)
    elif kind == "mark":
        pos = msg.get("pos")
        if (
            isinstance(pos, list)
            and len(pos) == 2
            and all(isinstance(v, (int, float)) and math.isfinite(v) for v in pos)
        ):
            game.mark((float(pos[0]), float(pos[1])), pid)
    elif kind == "hold":
        on = msg.get("on")
        if isinstance(on, bool):
            game.set_hold(on, pid)
    elif kind == "ticket":
        game.buy_ticket(pid)
    elif kind == "coffee":
        game.buy_coffee(pid)
    elif kind == "wait":
        index, trip = msg.get("index"), msg.get("trip")
        if isinstance(index, int):
            game.wait_for(index, pid, trip if isinstance(trip, int) else None)
