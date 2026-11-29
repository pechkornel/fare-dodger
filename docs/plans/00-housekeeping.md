# Plan: housekeeping, three security follow-ups from mobile play

- Branch: `chore/housekeeping`, from `main` after PR #50 (mobile play)
- Status: approved (overnight run 2026-11-29)
- Date: 2026-11-29
- Source: the follow-up list at the end of `docs/plans/mobile-play.md` and the per-IP cap
  notes in `docs/decisions/0020-mobile-play.md`.

## 1. Goal

Close three small security gaps in the live server and its deployment:

1. `GAME_BIND` defaults to `127.0.0.1`, so a default install does not publish port 8001 on
   the LAN. The tunnel reaches the game over the Docker network (`http://game:8001`) and does
   not need the host port. A LAN peer can then no longer spoof `CF-Connecting-IP` from a
   private address.
2. The per-address room cap (`FARE_DODGER_MAX_MATCHES_PER_IP`, `Member.origin_ip`) groups
   IPv6 addresses by their /64. IPv4 stays per address. An IPv4-mapped IPv6 address
   (`::ffff:a.b.c.d`) counts as the IPv4 address.
3. Resume and leave hellos get a small in-memory rate limit per grouped address. Over the
   limit the socket gets an `error` message and is closed. The server does not crash and the
   limiter's memory is bounded.

Out of scope: client changes in `static/app.js`, new environment variables, narrowing the
default `FARE_DODGER_TRUSTED_PROXIES` list, rate limits on `create`, `join` or `solo`, and any
edit to a real `.env` file (only `.env.example` changes).

## 2. Current state

- `compose.yaml` line 13: `"${GAME_BIND:-0.0.0.0}:8001:8001"`. The header comment (lines 1
  to 3) says "the game on port 8001".
- `.env.example` lines 7 and 8: comment "0.0.0.0 for your LAN, 127.0.0.1 for the tunnel
  only", then `GAME_BIND=0.0.0.0`.
- `README.md`, "Deploying on a home server":
  - line 177: `docker compose up -d --build    # the game on http://<server>:8001/`
  - lines 198 and 199: "To reach the game only through the tunnel, set `GAME_BIND=127.0.0.1`."
  - lines 205 and 206: the `FARE_DODGER_MAX_MATCHES_PER_IP` row of the safety caps table.
  - lines 217 to 222: the `CF-Connecting-IP` paragraph, "So keep `GAME_BIND=127.0.0.1` ...".
- `src/fare_dodger/live/server.py`:
  - `parse_ip()` already maps IPv4-mapped IPv6 to IPv4. `client_ip()` uses it for the
    header, but returns the raw `peer` string when the peer is not trusted (so
    `::ffff:198.51.100.20` from an untrusted peer stays in mapped form today).
  - `Limits` (frozen dataclass): `max_matches`, `max_per_ip`, `idle_s`, `resume_s`,
    `resume_solo_s`, `trusted_proxies`; `Limits.from_env()`.
  - `Member.ip` and `Member.origin_ip` (set from `ip` in `__post_init__`).
  - Every place an address is a key for caps, all inside `create_app()`:
    - `play()`: `ip = client_ip(ws.headers, ws.client.host ..., caps.trusted_proxies)`, then
      `Member(pid, ..., ws, ip, 0)`; the resume branch sets `member.ip = ip`.
    - `rooms_of_ip(ip)`: compares `m.origin_ip == ip`.
    - `check_ip(ip)`: `rooms_of_ip(ip) >= caps.max_per_ip`.
    - `new_room()`: `check_ip(member.ip)`.
    - `join_room()`: `check_ip(member.ip)`.
    - No other code reads `Member.ip` or `origin_ip` (the admin `room_view()` does not
      show addresses).
  - `play()` hello branches `resume` and `leave` call `find_member(code, token)` with no
    limit. `RefusedError` is already turned into `{"type": "error", "message": ...}` plus
    a close.
  - The module docstring describes the caps ("Safety caps ...", "resume ... no per-address
    check").
- Tests: `tests/test_client_ip.py` (unit tests of `client_ip`, `Limits.from_env`, and one
  server test with `TestClient(app, client=(...))`), `tests/test_live_resume.py` (fake
  `Clock`, `app(world, clock, **limits)` helper with peer `172.18.0.3`, so the
  `cf-connecting-ip` header sets the address; helpers `resume()`, `health()`, `until()`).
- `CHANGELOG.md`: `## [Unreleased]` is empty.

## 3. Design

### Address key (item 2)

New function in `server.py`, next to `parse_ip`:

```python
def address_key(ip: str) -> str:
    """The key the per-address caps count by: an IPv4 address as is, an IPv6 address as its
    /64 network (``2001:db8:1:2::/64``), IPv4-mapped IPv6 as the IPv4 address. Anything
    unparsable (``"?"``, ``"testclient"``) is its own key."""
```

Use `parse_ip()` for the parsing and mapping, then
`str(ipaddress.IPv6Network((ip, 64), strict=False))` for IPv6.

Data flow: in `play()`, compute `ip = address_key(client_ip(...))` once. From there
`Member.ip`, `Member.origin_ip`, `check_ip`, `rooms_of_ip` and the new limiter all see the
grouped key, so no other call site changes. Add a short comment on `Member.ip` and
`origin_ip` saying they hold the grouped key. `client_ip()` itself is unchanged, so its tests
stay valid.

Rejected:
- Grouping inside `client_ip()`: it would change what "the address" means for every caller
  and break its focused tests.
- Grouping in `rooms_of_ip()` only: the limiter and future callers would need to remember it.
- /48 or /56: one home connection usually gets a /56 or /64; /64 is what the follow-up
  asked for and is the smallest unit a host can freely pick addresses in.

### Rate limit (item 3)

New module `src/fare_dodger/live/ratelimit.py`, no FastAPI imports:

```python
class AttemptLimiter:
    """Fixed-window attempt counter per key, in memory, with at most ``max_keys`` keys."""

    def __init__(self, limit: int, window_s: float, max_keys: int = 4096) -> None: ...
    def allow(self, key: str, now: float) -> bool: ...
    def __len__(self) -> int: ...
```

- State: `dict[str, tuple[float, int]]` (window start, count). A key is (re)inserted only
  when its window starts, so dict order is window-start order (the clock is monotonic).
- `allow()`: inside the window, return `False` when `count >= limit`, else count it and
  return `True`. A refused attempt is not counted. Outside the window (or a new key): drop
  the key, drop expired entries from the front, and if the dict is still at `max_keys`
  drop the oldest entry. Then start a new window with count 1.
- Memory is bounded by `max_keys` entries. Pruning only walks expired entries.

Wiring in `server.py`:

- New constants: `MAX_LIMITER_KEYS = 4096`, `TOO_MANY_TRIES = "Too many tries from this
  connection. Wait a minute and try again."`
- New `Limits` fields with defaults, not read from the environment:
  `resume_attempts: int = 30` and `resume_window_s: float = 60.0`. Tests set them through
  the existing `app(world, **limits)` helper.
- In `create_app()`: `hellos = AttemptLimiter(caps.resume_attempts, caps.resume_window_s,
  MAX_LIMITER_KEYS)`.
- In `play()`, at the top of both the `resume` and the `leave` hello branches, before
  `find_member()`: `if not hellos.allow(ip, clock()): raise RefusedError(TOO_MANY_TRIES)`.
  The existing `except RefusedError` sends the error and closes. Every resume and leave
  hello counts, also the ones that succeed (simple, and the cap is generous).
- Use the injected `clock`, so tests drive the window with the fake `Clock`.

Why 30 a minute: the client retries a resume at 0.5, 1, 2, 4 s and then every 5 s, plus on
`online` and `visibilitychange`, so one phone makes about 16 to 20 tries in a 60 s grace. 30
leaves room for a second player behind the same NAT address. Guessing a 22-character token
is infeasible anyway; this only stops connection spam.

Rejected:
- Sliding window log: stores a timestamp per attempt, more memory for no real gain here.
- New environment variables: more compose, `.env.example` and README surface for a limit
  nobody needs to tune yet. Easy to add later from the `Limits` fields.
- Counting only failed attempts: harder to explain, and spam of valid-looking tokens is
  still spam.
- Silently closing over the limit: the client would retry at once; an `error` makes it stop.

### Deployment default (item 1)

Only the default changes. A `.env` that sets `GAME_BIND=0.0.0.0` keeps working as before.
The container still listens on `0.0.0.0:8001` inside its network (the Dockerfile `CMD` is
unchanged), so cloudflared reaches `http://game:8001` and the healthcheck is unaffected.

## 4. Tasks

### Task 1: bind the game to 127.0.0.1 by default

Files: `compose.yaml`, `.env.example`, `README.md`.

Steps:
1. `compose.yaml` line 13: `"${GAME_BIND:-127.0.0.1}:8001:8001"`. Header comment: the game
   on `127.0.0.1:8001` by default (set `GAME_BIND=0.0.0.0` in `.env` for the LAN).
2. `.env.example` lines 7 and 8: comment "127.0.0.1 (default): only this machine and the
   tunnel. 0.0.0.0: also your LAN, which can then spoof CF-Connecting-IP from a private
   address." Value `GAME_BIND=127.0.0.1`.
3. `README.md`:
   - line 177: `# the game on http://127.0.0.1:8001/ (on the server)`, and one sentence
     after the code block: set `GAME_BIND=0.0.0.0` in `.env` to play from other machines on
     your network.
   - lines 198 and 199: replace "To reach the game only through the tunnel, set
     `GAME_BIND=127.0.0.1`." with "The game is published on `127.0.0.1` only by default
     (`GAME_BIND`), so it is reached through the tunnel; the tunnel does not need the host
     port."
   - lines 221 and 222: "So keep the default `GAME_BIND=127.0.0.1` ... or, with
     `GAME_BIND=0.0.0.0`, narrow `FARE_DODGER_TRUSTED_PROXIES` to the tunnel's own address."
4. Do not touch any real `.env` file.

Tests first: no Python test covers compose. Check by reading: `rg -n "GAME_BIND"` shows
`127.0.0.1` as the default everywhere; `docker compose config` is not run (no Docker in the
overnight run). Run `uv run pytest -q` and the lint commands to confirm nothing else moved.

Commit: `chore(deploy): publish the game on 127.0.0.1 by default`

independent

### Task 2: group addresses for the per-address cap

Files: `src/fare_dodger/live/server.py`, `tests/test_client_ip.py`.

Tests first (in `tests/test_client_ip.py`):
- `address_key` parametrized:
  - `"203.0.113.7"` stays `"203.0.113.7"`;
  - `"2001:db8:1:2::1"` and `"2001:db8:1:2:ffff::9"` both give `"2001:db8:1:2::/64"`;
  - `"2001:db8:1:3::1"` gives a different key;
  - `"::ffff:203.0.113.7"` gives `"203.0.113.7"`;
  - `"::1"` gives `"::/64"`; `"?"` and `"testclient"` stay as they are.
- Server test (same style as `test_the_server_ignores_the_header_from_an_untrusted_peer`,
  trusted peer `172.18.0.3`, `Limits(max_per_ip=1)`):
  - create from header `2001:db8:1:2::1`, then create from `2001:db8:1:2::2` is refused
    with "already in 1 games";
  - create from `2001:db8:1:3::1` is accepted;
  - create from `203.0.113.7`, then from `::ffff:203.0.113.7` is refused.
- Untrusted IPv4-mapped peer: `TestClient(app, client=("::ffff:198.51.100.20", 5000))`
  then `("198.51.100.20", ...)` hit the same cap (only if starlette accepts that peer
  string; otherwise cover it with the unit test alone).

Steps:
1. Add `address_key()` after `parse_ip()`.
2. In `play()`: `ip = address_key(client_ip(...))`.
3. Comments on `Member.ip` and `Member.origin_ip`: they hold the grouped key.
4. Module docstring, "Safety caps" paragraph: rooms per client address, "an IPv6 address
   counts by its /64".

Proof: the new tests pass; `tests/test_live_resume.py` and `tests/test_online.py` pass
unchanged (they use IPv4 headers).

Commit: `fix(live): count IPv6 clients by their /64 for the room cap`

independent

### Task 3: the attempt limiter

Files: `src/fare_dodger/live/ratelimit.py` (new), `tests/test_ratelimit.py` (new).

Tests first (`tests/test_ratelimit.py`, plain unit tests, explicit `now` values):
- `limit` attempts in a window are allowed, the next is refused.
- A refused attempt does not extend or count: after the window ends, the key is allowed
  again with a fresh count.
- Keys are separate: one key at its limit does not block another.
- Exactly at `start + window_s` the window has ended (allowed).
- Memory bound: with `max_keys=3`, five keys at the same time leave `len(limiter) == 3`,
  and the newest key is allowed.
- Expired entries are pruned: after a window, a new key makes `len()` drop to 1.
- Constructor rejects `limit < 1`, `window_s <= 0` or `max_keys < 1` with `ValueError`.

Steps: write the class as in the design, typed for strict mypy, with a short module
docstring.

Commit: `feat(live): a small fixed-window attempt limiter`

independent

### Task 4: rate limit resume and leave hellos

Files: `src/fare_dodger/live/server.py`, `tests/test_live_resume.py`.

Tests first (in `tests/test_live_resume.py`, with the fake `Clock` and the `app()` helper):
- `resume_attempts=2`: two resume hellos with a wrong token from `203.0.113.7` get
  `REFUSED`; the third gets `TOO_MANY_TRIES` and the socket closes. `/healthz` still
  answers and a `create` from the same address still works (the server did not crash).
- After `clock.advance(60.0)` a resume from the same address is allowed again (gets
  `REFUSED` for the wrong token, not the limit message).
- Leave hellos count against the same budget: two leaves, then a resume gets the limit.
- Grouping: with the limit used up by `2001:db8:1:2::1`, a resume from `2001:db8:1:2::2`
  is limited and one from `2001:db8:1:3::1` is not.
- A valid resume inside the limit still gets `welcome` (count includes successes, so set
  `resume_attempts=3` and resume twice, then the third valid try is the last allowed).
- `Limits()` defaults: `resume_attempts == 30`, `resume_window_s == 60.0`.

Steps:
1. Constants `MAX_LIMITER_KEYS` and `TOO_MANY_TRIES`; `Limits` fields `resume_attempts`
   and `resume_window_s` (not in `from_env`).
2. In `create_app()`, build the `AttemptLimiter`.
3. In `play()`, the check at the top of the `resume` and `leave` branches, before
   `find_member()`.
4. Module docstring: one sentence on the limit ("at most 30 resume or leave hellos a minute
   per address; over that an error and a close").

Proof: new tests pass; the full suite passes (no existing test makes 30 hellos a minute
from one address; if one does, raise its `resume_attempts`).

Commit: `fix(live): rate limit resume and leave attempts per address`

depends on: 2, 3

### Task 5: README and CHANGELOG

Files: `README.md`, `CHANGELOG.md`.

Steps:
1. `README.md` safety caps table, `FARE_DODGER_MAX_MATCHES_PER_IP` row: add "An IPv6
   address counts by its /64 network". After the table: one line that resume and leave
   attempts are limited to 30 a minute per address (a constant, not a setting).
2. `CHANGELOG.md`, under `## [Unreleased]`, a `### Security` section:
   - Deployment: `GAME_BIND` defaults to `127.0.0.1` in `compose.yaml` and `.env.example`,
     so the game is not published on the LAN by default. The tunnel does not need the host
     port. Set `GAME_BIND=0.0.0.0` to play on your network.
   - Live game server: the per-address room cap counts an IPv6 address by its /64 network,
     and an IPv4-mapped IPv6 address as its IPv4 address.
   - Live game server: resume and leave attempts are limited to 30 a minute per address
     (the same grouping). Over the limit the socket gets an error and is closed.

Tests: none (docs). Run `uv run pytest -q` once more at the end.

Commit: `docs: security follow-ups in the README and changelog`

depends on: 1, 2, 4

## 5. Tests

- Write the failing tests first in every code task (2, 3, 4).
- Edge cases: IPv4-mapped IPv6 from the header and from an untrusted peer; `"?"` and
  `"testclient"` peers; the exact window boundary; a refused attempt not counting; the key
  cap when every entry is still live; a successful resume counting.
- Fixtures: none new. Reuse `world`, `Clock`, `app()`, `resume()`, `health()` in
  `tests/test_live_resume.py`, and the `TestClient(app, client=("172.18.0.3", ...))` pattern.
  The `cf-connecting-ip` header from a trusted peer is how tests pick an address.
- Gate for each task, from the repo root (macOS, zsh):
  `uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest -q`.

## 6. Risks

- Deployment change: an existing server whose `.env` has no `GAME_BIND` line stops being
  reachable on `http://<server>:8001/` from the LAN after `./deploy/update.sh`. The tunnel
  keeps working. A `.env` copied from the old example has `GAME_BIND=0.0.0.0` and keeps the
  old behaviour. Mention this in the PR text. Rollback: set `GAME_BIND=0.0.0.0` in `.env`
  and `docker compose up -d`.
- Docker publishes `127.0.0.1:8001` through docker-proxy, so a browser on the server itself
  still works; the peer then looks like the bridge gateway (a private, trusted address).
  Same as today with `GAME_BIND=127.0.0.1`.
- /64 grouping: players on one IPv6 /64 (a household, some mobile carriers) share the room
  cap of 2. IPv4 NAT already behaves like that. If it hurts, raise
  `FARE_DODGER_MAX_MATCHES_PER_IP`.
- Rate limit: a refused resume makes the client give up (`refused()` in `app.js`), and the
  seat goes to a bot after the hold. With 30 a minute this needs heavy flapping or many
  players behind one address. When the key table is full the oldest entry is dropped, so a
  spammer with thousands of IPv4 addresses can reset someone else's window; that only
  weakens the limit, it never blocks a real player.
- No migrations, no schema or API change beyond one new error message on the WebSocket.
- Performance: one dict lookup per resume or leave hello; pruning walks only expired
  entries.

## 7. Open questions

- `CLAUDE.md` (Deployment) says "Set `GAME_BIND=127.0.0.1` to expose only through the
  tunnel". After task 1 that line is stale. This plan does not edit `CLAUDE.md`; the owner
  should update it (suggested: "`GAME_BIND` defaults to 127.0.0.1 (tunnel only); set
  0.0.0.0 for the LAN").
- Should the rate limit get environment variables later? This plan keeps it as `Limits`
  fields with fixed defaults.
- An ADR is probably not needed (these are follow-ups to ADR 0020). If wanted, a short
  `docs/decisions/0021-address-grouping-and-hello-limit.md` can come after task 5.
