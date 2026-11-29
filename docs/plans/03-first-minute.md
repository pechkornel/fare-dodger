# Plan: the first minute of a Tags round

- Branch: `feat/first-minute`, cut from the overnight branch after Tags (`feat/tags`) is merged.
  One branch for all tasks, one commit per task.
- Status: approved (overnight run 2026-11-29)
- Date: 2026-11-29
- ADR: `docs/decisions/0022-first-minute.md` (task 17)
- Builds on: `docs/plans/02-tags.md` (Tags mode). Its tasks 11 (desktop client) and 12 (touch
  hold button) are assumed merged as that plan describes them.

## 1. Summary

A new player who opens a Tags round today sees a map, four small spot markers and a status
line. They do not know where to go, how to get there, or what to press. This plan makes the
first minute readable:

1. A start banner per side, then a short camera fly-over of the spots A to D.
2. A suggested route (computed on the server with the existing RAPTOR router) from the
   player to the best spot, drawn on the map, with a label like "Tram 4 leaves in 20 s".
3. An objective tracker at the top centre: A to D with their states, "2 to win", and icons
   for the players still free on each team.
4. Tall lettered beacons over the spots in the 3D town, and edge arrows with the distance
   when a spot is off screen.
5. One context action button with the single best action (board, hold to tag, buy a ticket,
   scrub), on touch and on desktop, driven by a pure, tested priority function.
6. Big alert banners with sounds ("Tag at C! 15 s to scrub", "Hunters heading to C").
7. A 60 s guided first round (1 spot, 1 slow bot, coach prompts), skippable, remembered.
8. How to play as 3 illustrated cards per side, and a round-end recap minimap with trails
   and tag events.

**Core** (must ship tonight): tracker, context button, alerts, beacons and edge arrows,
suggested route. Tasks 1, 2, 6, 7, 8, 10, 11, 12, 17.

**Optional** (drop in this order if time runs out: recap, cards, tutorial, fly-over): start
banner and fly-over, tutorial, cards, recap. Tasks 3, 4, 5, 9, 13, 14, 15, 16. No core task
depends on an optional one.

Out of scope: any change to the Tags rules or numbers, classic mode features, new sound
files or image assets, a build step, a CDN, and balance runs. Classic rounds look and play
exactly as today: every new piece of UI is gated on `s.mode === "tags"`.

## 2. What exists today (short)

- **Snapshot** (`LiveGame.snapshot(pid)` in `src/fare_dodger/live/game.py`): `mode`, `tags`
  (built by `LiveGame._tags_view(pid)`: `to_win`, `dried`, `hold_s`, `wet_s`, `scrub_s`,
  `radius_m`, `ping_every_s`, `spots[]` with `letter, name, kind, near, pos, state,
  progress, by, wet_left_s, tagger, distance_m`, and `here`), `runners: {total, caught}`,
  `stop.departures[]`, `ride`, `waiting`, `wallet`, `events[]` as `{kind, text, **data}`.
  Hunters see a `tagging` spot as `open`. The server adds `freeze_s`, `plan`, `match`,
  `room` (`server.py` `snapshot()`), about 20 times a second.
- **Tag events** (`LiveGame._tag_event`): `tag_started`, `tag_cancelled` (Dodgers only),
  `tag_done`, `scrub_started`, `scrub_cancelled`, `tag_scrubbed`, `tag_dried` (everyone),
  with data `{spot, pos, by, dried, to_win}`.
- **Router**: `routing/raptor.py` `raptor(tt, sources, t_dep, max_time)` returns a
  `RaptorResult` with `arrival(node)` and `journey(node)`; `routing/journey.py` has
  `Journey`, `WalkLeg`, `RideLeg` (trip, pattern, board_pos, alight_pos, dep, arr, mode,
  route_name). `live/bots.py` `leg_ends(world, journey)` gives each leg's start and end
  points. `TagDodgerBot._search` and `_route` (`live/tag_dodger_bot.py`) already plan to a
  spot this way. `World` (`live/world.py`) has `nearest_node`, `stop_distance`,
  `stop_point`, `path_ahead`, `pattern_path` (the per-hop paths are in `World._paths`).
- **Server** (`live/server.py`): `solo` hello with `role`, `rounds`, `mode`; `Room.mode`;
  `start_match` builds `match_cfg`; `step_match` runs the freeze (`start_freeze_s`) and
  `next_round` after `ROUND_BREAK_S`.
- **Config** (`config.py` `LiveConfig`): `tag_*` fields, `tag_spots` is `ge=2`; bot hunters
  walk at `cfg.walk_speed_mps` (`BountyHunters.advance` in `bots.py`).
- **Client** (`live/static/`): `app.js` `render(s)` handles events (toasts, `burst`, sounds
  through `sound.js` `play(name)` with `heartbeat, board, alight, inspection, ok, caught,
  ping, coffee, money, escape, sprint`), `renderTimer`, `renderCountdown` (Tags shows a small
  top "Plan" banner, class `plan`), `renderToggle` (`#ride-toggle`), `drawMinimap` (the
  `mini` object with `base`, `project`, `perMetre`), `edgeArrow(el, pointer, label, target,
  s)`, `showResult`. After task 11 of 02-tags: spot DOM markers, minimap letters, `#tag-line`
  under the round timer, `#tag-hint`, hold key Q, the Mode menu row (`fare-dodger-mode`).
  `world3d.js` `ToyTown.update(s)` and `animate(dt, zoom)`, `signTexture(text)`.
  `touch.js` `initTouch(ctx)` returns `context({ticket, coffee, tag})` (after task 12),
  `padTop(el)`, `padBottom(el)`, `onRelease(hook)`, `padding()`. Pure modules
  `touch-core.js` and `tags-core.js` (`spotStyle`, `statusText`, `holdHint`, `holdChanged`)
  are tested with `node --test tests/js/`.
- **Phones** (ADR 0020): touch is decided by `(pointer: coarse)`, never by width; text at
  least 14 px, tap targets at least 44 px.

## 3. Design

### 3.1 Suggested route (core, server)

**What.** For each human, the server picks one target spot and a RAPTOR journey to it. The
client draws it and labels the next step.

**Target spots, from the player's own view only** (the labels `_tags_view` already built for
this player, so nothing hidden can leak):

- Dodger: spots labelled `open` or `scrubbed`.
- Bounty Hunter: spots labelled `wet` or `scrubbing`; if there are none, `open` or
  `scrubbed` (a guard post). A spot a Dodger is tagging looks `open` to a hunter, so the
  hunter's route is the same whether or not someone is tagging.
- None (route `null`) when the player is caught, the round is over, there is no target, or
  the best target is within `tag_radius_m` (the context button takes over there).

The Dodger route never reads hunter positions, and the hunter route never reads Dodger
positions. Routes ignore tickets and inspections.

**New module `src/fare_dodger/live/route_hint.py`** (imports `config`, `world`,
`routing.raptor`, `routing.journey`, and `leg_ends` from `live.bots`; no import of `game.py`):

```python
ROUTE_REFRESH_REAL_S = 6.0   # recompute at least this often (real seconds)
ROUTE_MIN_GAP_REAL_S = 1.0   # never more often than this per player
ROUTE_MOVE_M = 60.0          # on foot, this far from where it was computed: recompute
ROUTE_HORIZON_S = 1800       # RAPTOR search window (timetable seconds)
ROUTE_MAX_POINTS = 80        # all leg paths together, after thinning
WALK_DETOUR = 1.3            # straight-line walk estimate times this (streets bend)

@dataclass(frozen=True, slots=True)
class Target:
    letter: str
    node: int        # Spot.node, its boarding station
    pos: Point

@dataclass(frozen=True, slots=True)
class HintLeg:
    kind: Literal["walk", "ride"]
    path: tuple[Point, ...]
    dep: int                 # timetable seconds
    arr: int
    trip: int | None = None
    mode: str | None = None  # Mode.value for rides
    route: str | None = None
    headsign: str | None = None
    from_name: str | None = None
    to_name: str | None = None
    board: Point | None = None   # where the vehicle stops for boarding

@dataclass(frozen=True, slots=True)
class RouteHint:
    spot: str
    origin: Point
    t: float                 # computed at (timetable seconds)
    arrive: float            # at the spot (timetable seconds)
    legs: tuple[HintLeg, ...]

def suggest(world: World, cfg: LiveConfig, pos: Point, t: float,
            targets: list[Target]) -> RouteHint | None

def thin(points: list[Point], n: int) -> list[Point]   # keeps both ends, even spacing

class RouteHints:
    """Per-player cache, so the 20 Hz snapshot never runs RAPTOR by itself."""
    def __init__(self, world: World, cfg: LiveConfig) -> None
    def get(self, key: str, pos: Point, t: float, targets: list[Target],
            riding: int | None, waiting: int | None) -> RouteHint | None
```

`suggest`:

1. `origin = world.nearest_node(pos)`; `t0 = int(t + world.stop_distance(pos, origin) /
   cfg.walk_speed_mps)`; one `raptor(world.tt, [origin], t0, t0 + ROUTE_HORIZON_S)`.
2. For every target: transit arrival = `result.arrival(target.node)` plus
   `distance(world.node_xy[target.node], target.pos) / walk`; walk arrival = `t +
   distance(pos, target.pos) * WALK_DETOUR / walk`. The target's time is the smaller one.
3. Best target: smallest time, ties by letter. If it is within `tag_radius_m` of `pos`,
   return `None`.
4. Walk only (walk arrival not later, or the journey has no ride): one walk leg `pos` to
   `target.pos`. Otherwise: a walk leg from `pos` to the first leg's start, then one
   `HintLeg` per journey leg (points from `leg_ends`; ride paths from the new
   `World.ride_path(pattern, board_pos, alight_pos)`, walk paths straight), then a walk to
   `target.pos`. Ride legs carry trip, mode, route, `world.headsign(trip)`, stop names and
   the board point.
5. Thin all paths together to at most `ROUTE_MAX_POINTS` (each leg keeps at least its two
   ends).

`RouteHints.get` recomputes (calls `suggest`) when any of these is true, and otherwise
returns the cached hint:

- no cached entry for `key`;
- the cached spot is no longer in `targets`, or a new target appeared and the hint is
  `None`;
- `t - hint.t >= ROUTE_REFRESH_REAL_S * time_scale`, except while the player rides a trip
  that is one of the hint's ride legs (the plan is being followed);
- on foot and `distance(pos, hint.origin) > ROUTE_MOVE_M`;
- the hint's first ride departed (`dep < t`) and the player neither rides nor waits for
  that trip (missed it);
- the player rides a trip that is not in the hint.

All but the first rule also need `t - hint.t >= ROUTE_MIN_GAP_REAL_S * time_scale`. The game
clock stops during the plan phase, so the route computed at the start stays put while
frozen.

**`World.ride_path(pattern, board_pos, alight_pos) -> list[Point]`** in `world.py`: the
vehicle's path between two stops, built from `self._paths[pattern]` hops `board_pos` to
`alight_pos - 1` the same way `pattern_path` joins them.

**Snapshot field** (task 2). `tags` gains two keys:

```json
"hunters": 4,
"route": {
  "spot": "C",
  "key": "C:1834:2",
  "arrive_s": 95,
  "next": {"kind": "ride", "mode": "tram", "route": "4", "headsign": "Széll Kálmán tér",
           "stop": "Oktogon", "pos": [47.50, 19.06], "trip": 1834, "leaves_in_s": 20,
           "riding": false, "off_at": "Deák Ferenc tér"},
  "legs": [{"kind": "walk", "mode": "walk", "route": null, "path": [[47.5, 19.05], ...]},
           {"kind": "ride", "mode": "tram", "route": "4", "path": [[...], ...]}]
}
```

- `hunters`: how many Bounty Hunters play this round (humans plus bots). It is a rule
  (Dodgers plus `tag_hunter_extra`), not a position.
- `route` is `null` when there is no hint. `legs` starts at the leg the player is on now
  (riding a hint ride: from that leg; else all legs). `next` is the first ride from now on
  (`riding` true when the player is on it, then `off_at` matters), or `{"kind": "walk",
  "to": "C", "metres": 340}` when only walking is left.
- `leaves_in_s` and `arrive_s` are real seconds, computed on every snapshot from the cached
  timetable times (`max(0, round((dep - t) / time_scale))`), so the label counts down
  smoothly without new RAPTOR runs.
- `key` changes whenever the plan or the current leg changes (`spot:first trip or
  "walk":leg index`), so the client redraws the line only then.
- The leg paths are converted to `[lat, lon]` (6 decimals, like `_latlon`) once per hint
  and cached on the `RouteHints` entry, not per snapshot.

Size: at most 80 points, about 2 KB per snapshot. The vehicles list is already larger.

### 3.2 Objective tracker (core, client)

A second row inside `#topbar` (so it inherits the top bar's position on desktop and phone,
and `touch.js` already measures `#topbar` for the map padding): `<div id="tracker">`.
It replaces the `#tag-line` status line from 02-tags task 11 in Tags (hide `#tag-line`).

Pure model in `static/tracker-core.js`:

```js
// spots: one chip per spot; ring 0..1 or null; ringKind "tag" | "wet" | null
export function trackerModel(tags, runners, role) -> {
  spots: [{ letter, state, ring, ringKind, icon, pulse, title }],
  goal: "2 to win" | "1 of 2 dried" | "2 of 2 dried",
  dodgers: { free, caught },      // from s.runners
  hunters: n,                     // tags.hunters
}
```

States and how a chip looks (colours from `tags-core.js` `spotStyle`):

| state | chip | ring |
|---|---|---|
| open | white circle, letter | none |
| tagging | yellow, pulse | progress (fills up), kind `tag` |
| wet | blue drop, seconds | `wet_left_s / wet_s` (empties), kind `wet` |
| scrubbing | blue, pulse | the wet ring, still emptying |
| dry | dark, check mark | full |
| scrubbed | grey, letter crossed | none |

The ring is a CSS `conic-gradient` driven by a `--p` custom property. Left of the chips:
one 🏃 per Dodger (caught ones grey). Right of the chips: the goal text and `🤠 ×N`. Phone
(390 px wide): chips 36 px, the team icons collapse to `🏃2/3` and `🤠4` text. The `title`
attribute holds the full spot name ("A: Szent István-bazilika, near Bajcsy-Zsilinszky út").

### 3.3 Beacons and edge arrows (core, client)

**Beacons in the 3D town** (`world3d.js`). One per spot, made by a new `makeBeacon(letter)`:
a thin tall beam (`CylinderGeometry`, radius 1.2 m, height 45 m, `MeshBasicMaterial`,
transparent, `depthWrite: false`) standing on the spot, and a `THREE.Sprite` at the top
with a round lettered canvas texture (like `signTexture`, a circle with the letter).
`ToyTown.update(s)` calls a new `updateBeacons(s.tags)`: create or drop per letter, and
recolour only when the look changes. `animate` pulses the beam of tagging, wet and
scrubbing spots and scales the sprite with `personK` so the letter stays about 40 px tall.
Beacons live in `this.actors` (shown only in the toy view; the flat view keeps the DOM spot
markers of 02-tags task 11). `setDistrict` drops them. With `s.tags` null there are none.

Pure look in `static/beacon-core.js`: `beaconLook(spot) -> {color, beamOpacity, height,
pulse, label}` (height factor 1 for open and wet, 0.5 for dry, beam grey for scrubbed).

**Edge arrows** (app.js). Up to four `.edge-arrow.spot` elements made on demand like
`#goal-arrow`, each placed by the existing `edgeArrow(...)`, labelled "C 340 m". Which
spots get one comes from the pure `arrowTargets(tags, role, touch)` in `route-core.js`:

- Order: the route's spot first; then, for hunters, wet and scrubbing spots (nearest
  first); for Dodgers, the team's own wet spots; then the other open spots by distance.
  Dry spots never.
- Desktop shows all of them; touch shows the first two (the phone edge is crowded).

### 3.4 Context action button (core, client)

One button, `#action-btn`, bottom right where `#ride-toggle` is. In Tags it replaces the
ride toggle on both desktop and touch, and on touch also the ticket and hold buttons
(app.js passes `ticket: null, tag: null` to `touch.context(...)` while it shows; the coffee
button stays). Classic keeps `#ride-toggle` and the touch buttons exactly as today.

Pure function in `static/action-core.js`:

```js
// s: the snapshot; opts: { holding: bool, touch: bool, ticketPrice: int }
// returns null or { kind, label, detail, hold: bool, msg }
export function bestAction(s, opts)
```

`kind` is one of `tag`, `scrub`, `get_off`, `stay_on`, `cancel`, `ticket`, `board`.
`hold: true` for `tag` and `scrub`: pressing sends `{type: "hold", on: true}`, letting go
sends `on: false`. Otherwise `msg` is sent once: `{type: "use"}` for get off, stay on and
cancel; `{type: "ticket"}`; `{type: "wait", index, trip}` for board.

Priority, first match wins:

1. `null` if `s.mode !== "tags"`, `s.status !== "running"`, the player is `caught` or
   `held`, or `s.held_s !== null`.
2. Plan phase (`s.plan`): only a ticket (rule 7a) or `null`. The server ignores `use` and
   `wait` while frozen.
3. `opts.holding` and `s.tags.here` set: that same hold (sticky), label with progress
   ("Tagging A 60%").
4. `s.tags.here`: `tag` ("Hold to tag A") or `scrub` ("Hold to scrub B").
5. Riding: fined, `null` (locked, the inspectors decide); `alight_at` set, `stay_on`
   ("Stay on"); else `get_off` ("Get off", detail "at Deák Ferenc tér" from the route's
   `off_at` when the hint rides this trip).
6. Waiting: `cancel` ("Cancel", detail "Tram 4 in 0:12").
7. At a stop with departures, on foot:
   a. Dodger with a wallet, no ticket, and money at least the price: `ticket` ("Buy
      ticket", detail "450 Ft").
   b. `board`: the departure whose trip is `s.tags.route.next.trip` if listed, else the
      first one ("Board Tram 4", detail "to Széll Kálmán tér · 0:20").
8. `null` (the button hides).

Desktop keys: in Tags, **Space** does the best action (keydown: hold on or send `msg`;
keyup: hold off); **E** stays "use", **Q** stays hold, **T** ticket. Classic: Space stays
"use". Window blur and the touch release hooks (`touch.onRelease`) let go of a hold. The
button shows "Space" as a key hint on desktop only. When the button shows, the
`#tag-hint` line from 02-tags is hidden (the button says the same).

### 3.5 Alert banners with sounds (core, client)

A banner `#alert` under the top bar (desktop `top: 132px`; touch under the tracker, from the
measured top bar). It shows for 2.6 s; a new alert with a higher or equal priority
replaces the current one, a lower one waits in a queue of at most 3. It never blocks
input (`pointer-events: none`). The toast feed stays as it is.

Pure function in `static/alerts-core.js`:

```js
// e: a snapshot event; returns null or { text, tone: "good"|"bad"|"info", sound, priority }
export function alertFor(e, role, tags, myName)
```

`W` is `Math.round(tags.wet_s)`. `sound` is a name from `sound.js`, played with `play()`.

| event | Dodger | Bounty Hunter |
|---|---|---|
| `tag_done` | "{C} tagged! Hunters heading to {C}" good, `ok`, 2 | "Tag at {C}! {W} s to scrub" bad, `inspection`, 3 |
| `scrub_started` | "Hunters scrubbing {C}!" bad, `inspection`, 3 | by me: none; else "Scrubbing {C}" info, no sound, 1 |
| `scrub_cancelled` | "Scrub at {C} stopped" good, `ok`, 2 | "Scrub at {C} stopped!" bad, `ping`, 2 |
| `tag_scrubbed` | "{C} was scrubbed" bad, `alight`, 2 | "{C} scrubbed!" good, `ok`, 2 |
| `tag_dried` | "{C} dried! {n} of {k}" good, `money` (or `escape` when n >= k), 3 | "{C} dried: {n} of {k}" bad, `alight`, 3 |
| `tag_started`, `tag_cancelled` | none (the toast is enough) | never sent to hunters |
| other kinds | none (existing bursts and sounds stay) | none |

"Hunters heading to C" is what the rules guarantee (every hunter is told about a tag), not
hunter positions. "by me" compares `e.by` with `s.player.name`. When an alert sound plays,
the existing per-event sound for that event (if any) is skipped, so nothing plays twice.
On a hunter's `tag_done`, the spot's edge arrow also flashes (class `flash`, 2 s).

### 3.6 Start banner and fly-over (optional, client)

**Banner.** During the plan phase the existing small top "Plan" banner (`#countdown.plan`)
gets a title and one line from the pure `startBanner(role, tags, round)` in
`intro-core.js`:

- Dodger: "Tag {to_win} of {n} spots" / "Hold 3 s on a spot, keep it wet 15 s. Stay away
  from the Bounty Hunters."
- Bounty Hunter: "Guard {n} spots" / "Scrub a wet tag within 15 s. Catch every Dodger."

The numbers come from the `tags` block (`hold_s`, `wet_s`, `to_win`, spot count).

**Fly-over.** Once per round, on the first snapshot with `s.plan` true: the camera shows
the whole board, then each spot A to D, then flies back to the player. Pure
`flyPlan(spots, me, planS, widthPx)` in `intro-core.js` returns steps `[{center, zoom,
bearing, ms}]`: an overview (centre of the spots and the player, zoom from the span:
`log2(156543 * cos(lat) * widthPx / (span_m * 1.4))`, clamped to 12.5 to 16), then one step
per spot at zoom 16.8, then the player at `START_ZOOM`. Each spot step lasts
`min(1400, (planS * 1000 - 2500) / n)` ms; the total never exceeds `planS - 1` seconds.

app.js runs it with `map.easeTo` per step under a new `cinematic` flag: `frame()` neither
follows nor eases the zoom while it is set. Any key, a pointerdown, the end of the plan
phase, or `prefers-reduced-motion: reduce` skips straight to the player and clears the
flag. The beacons and spot markers are already on the map, so the fly-over shows them.

### 3.7 Guided first round (optional, server and client)

**Server support** (kept small):

- `solo` hello takes `"tutorial": true`. That forces Tags and the Dodger role and sets
  `Room.tutorial = True`. `start_match` then uses `cfg.model_copy(update=TUTORIAL_RULES)`
  with, in `server.py`:

  ```python
  TUTORIAL_RULES = {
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
  ```

- After the tutorial round is recorded the room never starts a next round (`step_match`
  skips `next_round`; `next` is ignored). The snapshot's `room` block gets `"tutorial":
  bool`. The room closes as any room does (leave, idle).
- New config knobs (all default to today's behaviour):
  - `tag_spots` lower bound goes from 2 to 1.
  - `bot_walk_factor: float = Field(default=1.0, gt=0, le=1)`: bot hunters walk at this
    share of `walk_speed_kmh` (`BountyHunters.advance`: `step = cfg.walk_speed_mps *
    cfg.bot_walk_factor * dt`).
  - `bot_wait_real_s: float = Field(default=0.0, ge=0)`: bot hunters stand still for this
    many real seconds after the start (`BountyHunters.advance` returns early while `t <
    cfg.start_seconds + bot_wait_real_s * time_scale`).
  - `tag_start_m: float = Field(default=0.0, ge=0)`: 0 keeps the edge start; above 0,
    `tag_starts` puts the Dodgers at the boarding node whose distance to spot A is closest
    to this value, and the hunters at the boarding nodes farthest from spot A.

With these numbers the player starts about 500 m from the only spot (about 20 real s on
foot, or one stop by tram), and the one bot hunter starts far away, waits 20 s and walks
at half speed. It can still ride and scrub, so a loss is possible; the coach handles it.

**Client.**

- Storage key `fare-dodger-tutorial`, value `"done"`. Pure helpers in `intro-core.js`
  take the storage object as a parameter and wrap every access in try/catch:
  `tutorialDone(storage)`, `markTutorialDone(storage)`. If storage throws, app.js keeps an
  in-memory flag, so the tutorial is offered at most once per page load.
- Menu: in Tags mode, "Play solo" starts the tutorial (`{type: "solo", mode: "tags",
  tutorial: true, name}`) until it is done. A small "Tutorial" button in the menu replays
  it. Classic mode never starts it.
- Coach prompt `#coach` (a panel under the tracker on desktop, above the action button on
  touch) with a "Skip" button. Skip marks it done, leaves the room and opens a normal Tags
  solo. The prompt text comes from the pure `coachStep(s, action, touch)` (`action` is
  the `bestAction` result):

  | when | prompt |
  |---|---|
  | plan phase | "This is spot A. Tag it to win the round." |
  | route with a ride ahead | "Follow the dotted line. {route line, e.g. Tram 4 leaves in 20 s}" |
  | route, walk only | "Follow the dotted line to A." |
  | action `board` | "Press the big button to get on." (desktop: "Press Space to get on.") |
  | riding | "Stay on until {off_at}." |
  | action `tag` | "Hold the button for 3 s to tag A." (desktop: "Hold Space...") |
  | A tagging | "Keep holding. Do not move." |
  | A wet | "A is wet. Keep it wet for 15 s. A Bounty Hunter may come to scrub it." |
  | A scrubbed | "The hunter scrubbed A. Tag it again!" |
  | round won | "You did it! That is Tags." |
  | round lost | "Not this time. Play a real match to try again." |

- Round end: the result overlay shows "Tutorial done!" with "Play a real match" (marks it
  done and opens a normal Tags solo) and "Main menu". It is marked done when the round
  ends, whatever the result.

### 3.8 How to play cards (optional, client)

The menu's `<details class="how">` keeps its summary, the controls lines (`desk-only`,
`touch-only`) and one line for Classic. The Tags rules become two tabs ("🏃 Dodger",
"🤠 Bounty Hunter") with 3 cards each, rendered by app.js from `HOW_CARDS` in
`how-core.js`. Illustrations are emoji plus CSS shapes (a ring made with `conic-gradient`,
lettered circles): no image files, no CDN.

| side | card | art | text |
|---|---|---|---|
| Dodger | Pick a spot | Ⓐ Ⓑ Ⓒ Ⓓ circles | Four spots, A to D. The dotted line shows the quickest way and when your ride leaves. |
| Dodger | Hold to tag | 🏃 in a filling ring | Stand on a spot and hold the big button (or Space) for 3 s. Moving cancels. |
| Dodger | Keep it wet | 💧 with a draining ring | Every hunter hears about a tag. If it stays wet for 15 s it dries. Two dry tags win. |
| Hunter | Guard | 🤠 between two circles | Spread over the spots. You see Dodgers only up close. |
| Hunter | Rush the alarm | 🚨 and an arrow | A wet tag gives you 15 s. Follow the arrow at the screen edge. |
| Hunter | Scrub or catch | 🧽 on a blue circle | Hold 3 s on a wet tag to scrub it. Catch every Dodger or hold out until time is up. |

Desktop: the three cards in a row inside the 440 px menu card. Touch: a horizontal
scroll-snap row, one and a half cards visible. The tab defaults to the role of the next
match if known, else Dodger.

### 3.9 Round-end recap (optional, server and client)

**Server records** (new module `src/fare_dodger/live/recap.py`, pure):

```python
RECAP_EVERY_REAL_S = 2.0
RECAP_MAX_POINTS = 90      # per track; when exceeded, keep every other point
RECAP_MAX_EVENTS = 40

class Recap:
    def __init__(self, cfg: LiveConfig) -> None
    def sample(self, t: float, people: Iterable[tuple[str, str, str, Point]]) -> None
        # (key, team "dodger"|"hunter", name, pos); records only when t >= the next sample
    def note(self, t: float, kind: str, spot: str | None, pos: Point, name: str | None) -> None
    def view(self, latlon: Callable[[Point], list[float]], spots: list[dict]) -> dict
```

- `LiveGame` (Tags only) creates `self.recap`, calls `sample` at the end of `_advance`
  for every runner (`r<i>`), every human hunter (`p:<pid>`) and every bot agent (`b<k>`),
  and `note` for `tag_done`, `tag_scrubbed`, `tag_dried` (in `_tag_event`) and for every
  catch (in `_catch`, kind `caught`).
- When the round ends (time up, tagged, every Dodger caught) every human gets one event
  `Event("recap", "", {"recap": view})`. Classic never sends it.
- View: `{"length_s": real seconds played, "tracks": [{"key", "team", "name", "points":
  [[lat, lon], ...]}], "events": [{"at_s", "kind", "spot", "pos", "by"}], "spots":
  [{"letter", "pos", "state"}]}` with 5 decimal coordinates. A full 150 s round with 8
  people is under 20 KB, sent once. After the round everyone sees everything (02-tags
  visibility rule), so hunter trails are shown to Dodgers too.

**Client.** app.js keeps the last `recap` event's data. `showResult` draws it on a new
`<canvas id="recap" width="220" height="220">` in the result card, using the minimap's
`mini.base` and `mini.project`: trails (Dodgers green, hunters red, your own thicker), the
spots with their final state, and event marks (💧 tagged, 🧽 scrubbed, ✓ dried, ✖ caught).
Pure `recapLayers(recap, role, myName)` and `recapLine(recap)` ("2 tags, 1 scrubbed, 1
catch") in `recap-core.js`. Hidden in classic or without a recap. Events with empty text
are never toasted (task 10 adds that guard).

### 3.10 Rejected alternatives

- **Computing routes in the browser**: the client has no timetable; shipping it is tens of
  MB.
- **Routing on every snapshot**: 20 RAPTOR runs a second per player; the cache with
  refresh rules gives the same picture.
- **Avoiding hunters in the Dodger route**: the line would reveal hunters the Dodger cannot
  see.
- **Sending the route geometry only when it changes**: the client keeps only the newest
  snapshot (`pending`), so a one-off field can be lost; 2 KB per snapshot is cheap.
- **An HTTP endpoint for route geometry**: an extra fetch path and races with the
  snapshot, for little saving.
- **The recap inside every snapshot during the break**: 20 KB at 20 Hz for 8 s per player;
  a one-off event is enough.
- **A separate tutorial game mode**: a solo flag plus config overrides reuses the whole
  Tags code path.
- **Keeping the ride toggle next to the action button**: two buttons for boarding confuse
  new players; one button is the point.
- **New sound files**: `sound.js` already makes every sound with WebAudio.
- **SVG or PNG illustrations**: emoji and CSS shapes are enough and add no asset bytes.

## 4. Tasks

Every task: write the tests first, then the code. Before committing, run on macOS (zsh):

```sh
uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest -q
node --test tests/js/
```

One Conventional Commit per task. Only task 17 touches `CHANGELOG.md`, README and the ADR.
UI text has no em or en dashes (task 6 adds a test that scans the static files). Every
client task keeps classic unchanged: gate on `s.mode === "tags"`, and check a classic solo
by hand. Pure client modules have no DOM or browser globals (like `touch-core.js`), so
`node --test` can import them. Read the merged code of 02-tags tasks 11 and 12 first: use
their real element ids and function names where this plan guesses them.

### Task 1. Route hints module (core)

- Files: `src/fare_dodger/live/route_hint.py` (new), `src/fare_dodger/live/world.py`
  (`ride_path` only), `tests/test_route_hint.py` (new).
- Steps: `World.ride_path`; `Target`, `HintLeg`, `RouteHint`, `suggest`, `thin`,
  `RouteHints` and the constants of 3.1.
- Tests (fixture `World` from `conftest`, `LiveConfig(mode="tags")`): `ride_path` starts
  and ends at `stop_point(pattern, board_pos)` and `stop_point(pattern, alight_pos)`;
  `suggest` picks the target with the earliest arrival, ties by letter; a target next to
  the player gives a walk-only hint; a far target on the fixture gives at least one ride
  leg with trip, route and names; a target within `tag_radius_m` gives `None`; no targets
  gives `None`; `thin` keeps the ends and caps the count. `RouteHints` (monkeypatch
  `route_hint.suggest` with a counter): no recompute within the refresh window; a
  recompute after `ROUTE_REFRESH_REAL_S`, after moving 61 m, when the spot leaves the
  targets, and after the first ride departs without the player; none while riding the
  hint's trip; never twice within `ROUTE_MIN_GAP_REAL_S`.
- independent

### Task 2. Snapshot: route and hunter count (core)

- Files: `src/fare_dodger/live/game.py`, `tests/test_route_snapshot.py` (new),
  `tests/test_tags_snapshot.py` (add `"hunters"` and `"route"` to `TAGS_KEYS`).
- Steps: `LiveGame.__init__` creates `self.route_hints = RouteHints(world, cfg)` in Tags
  (`None` in classic). `_tags_view(pid)` adds `hunters` and `route` as in 3.1: targets from
  the labels it already computed for this player, `RouteHints.get(pid, ...)` with the
  player's riding and waiting trips, then the view (legs from the current one, `next`,
  `leaves_in_s`, `arrive_s`, `key`). Cache the `[lat, lon]` legs per hint.
- Tests (patterns from `tests/test_tags_snapshot.py`): a Dodger's snapshot has a route to
  an open spot; a caught Dodger and a finished round have `route: null`; standing on a spot
  gives `null`; `leaves_in_s` counts down between two snapshots without a recompute;
  **no leak**: moving a bot hunter onto the Dodger's route does not change it; a hunter's
  route target is the same before and after a Dodger starts tagging that spot; with a wet
  spot the hunter's route goes there; `hunters` equals Dodgers plus `tag_hunter_extra`; a
  classic snapshot is unchanged (`test_classic_snapshot_keys` passes untouched).
- depends on: 1

### Task 3. Recap recording (optional)

- Files: `src/fare_dodger/live/recap.py` (new), `src/fare_dodger/live/game.py`,
  `tests/test_recap.py` (new).
- Steps: `Recap` as in 3.9; in `LiveGame` (Tags only) `self.recap`, `sample` at the end of
  `_advance`, `note` in `_tag_event` and `_catch`, and one `recap` event to every human at
  each of the three round ends (a small `_send_recap()` helper).
- Tests: sampling every 2 real s; a track over 90 points is halved; at most 40 events;
  `view` coordinates have 5 decimals; a full fixture round (hunters removed, play to
  `TIME_UP`) sends exactly one `recap` event per human with tracks for every person and
  JSON under 20 KB; a scripted tag shows up as a `tag_done` event; classic sends no recap
  event.
- depends on: 2

### Task 4. Tutorial rule knobs (optional)

- Files: `src/fare_dodger/config.py`, `src/fare_dodger/live/bots.py`,
  `src/fare_dodger/live/tags.py`, `configs/default.toml`, `tests/test_tutorial_rules.py`
  (new).
- Steps: `tag_spots` `ge=1`; `bot_walk_factor`, `bot_wait_real_s`, `tag_start_m` as in 3.7,
  each with a `#:` comment; use them in `BountyHunters.advance` and `tag_starts`; document
  them in `configs/default.toml` at their defaults (so
  `test_default_toml_matches_code_defaults` stays green).
- Tests: `LiveConfig(mode="tags", tag_spots=1, tags_to_win=1)` gives a one-spot board
  lettered A; with `tag_start_m=500` the Dodger starts at the boarding node closest to
  500 m from A and the hunters at the farthest ones; a bot agent on foot moves half as far
  per step with `bot_walk_factor=0.5`; with `bot_wait_real_s=20` bot positions do not
  change for 20 real s; defaults change nothing (`tests/test_live.py`,
  `tests/test_tags.py`, `tests/test_tag_bots.py` pass untouched).
- independent

### Task 5. Tutorial room on the server (optional)

- Files: `src/fare_dodger/live/server.py`, `tests/test_tutorial_server.py` (new).
- Steps: `Room.tutorial`; `tutorial` in the `solo` hello (forces Tags and Dodger);
  `TUTORIAL_RULES` in `start_match`; no next round and `next` ignored in a tutorial room;
  `"tutorial"` in the snapshot's `room` block; module docstring updated.
- Tests (TestClient and the fake clock of `tests/test_live_resume.py`): a tutorial solo has
  one spot, one bot hunter, `plan: true` and `room.tutorial: true`; after the round ends and
  `ROUND_BREAK_S` passes, the round number does not change; `next` does nothing; a normal
  solo has `room.tutorial: false`; `tutorial: "yes"` (not a bool) is a normal solo.
- depends on: 4

### Task 6. Pure HUD helpers: tracker and alerts (core)

- Files: `src/fare_dodger/live/static/tracker-core.js` (new),
  `src/fare_dodger/live/static/alerts-core.js` (new), `tests/js/tracker.test.mjs` (new),
  `tests/js/alerts.test.mjs` (new), `tests/js/no-dashes.test.mjs` (new).
- Steps: `trackerModel` (3.2, uses `spotStyle` from `tags-core.js`); `alertFor` and the
  table of 3.5; `ALERT_MS = 2600`, `pickAlert(current, queue, next)` (the queue rule, at
  most 3). `no-dashes.test.mjs` reads every `src/fare_dodger/live/static/*.js`, `*.html`
  and `*.css` (not `vendor/`, not `admin.js`) and fails on U+2013 or U+2014.
- Tests: every state gives the right ring and kind; tagging progress 0.4 gives ring 0.4;
  wet 6 of 15 s gives 0.4; goal text "2 to win" at 0 and "1 of 2 dried" at 1; team counts
  from `runners`; every row of the alerts table per side; `scrub_started` by me gives no
  alert; `tag_dried` reaching `to_win` plays `escape`; unknown kinds give `null`; a higher
  priority alert replaces, a lower one queues, the queue caps at 3.
- independent

### Task 7. Pure action and route helpers (core)

- Files: `src/fare_dodger/live/static/action-core.js` (new),
  `src/fare_dodger/live/static/route-core.js` (new), `tests/js/action.test.mjs` (new),
  `tests/js/route.test.mjs` (new).
- Steps: `bestAction` with the priority list of 3.4. In `route-core.js`:
  `routeLine(route, touch)` ("Tram 4 leaves in 20 s", "Tram 4 is leaving now", "Stay on
  until Deák Ferenc tér, then walk to C", "Walk to C · 340 m"; mode words Metro, Tram,
  Trolley, Bus, HÉV), `routeGeoJSON(route)` (a FeatureCollection, one LineString per leg
  with `kind` and `mode` properties, `[lon, lat]` order), `arrowTargets(tags, role, touch)`
  (3.3).
- Tests: one test per priority rule, built on a small snapshot factory; holding stays
  sticky while `here` is set; plan phase allows only a ticket; a hunter never gets
  `ticket`; board picks the route's trip when it is listed and the first departure when
  not; classic gives `null`. `routeLine` for each `next` kind and for 0 s; `routeGeoJSON`
  swaps to `[lon, lat]`; `arrowTargets` order per role, two on touch, never a dry spot.
- independent

### Task 8. Beacons in the 3D town (core)

- Files: `src/fare_dodger/live/static/beacon-core.js` (new),
  `src/fare_dodger/live/static/world3d.js`, `tests/js/beacon.test.mjs` (new).
- Steps: `beaconLook(spot)`; `makeBeacon(letter)`, `ToyTown.updateBeacons(tags)` called
  from `update(s)`, pulse and sprite scale in `animate`, cleanup in `setDistrict`, as in 3.3.
- Tests: `beaconLook` for every state (dry is shorter, scrubbed is grey, wet pulses). Manual
  check (note it in the commit body): a Tags solo zoomed into the toy town shows four
  lettered beacons that turn blue when a spot is tagged; a classic solo shows none.
- independent

### Task 9. Pure intro, recap and cards helpers (optional)

- Files: `src/fare_dodger/live/static/intro-core.js` (new),
  `src/fare_dodger/live/static/recap-core.js` (new),
  `src/fare_dodger/live/static/how-core.js` (new), `tests/js/intro.test.mjs` (new),
  `tests/js/recap.test.mjs` (new), `tests/js/how.test.mjs` (new).
- Steps: `startBanner`, `flyPlan`, `coachStep`, `tutorialDone`, `markTutorialDone`
  (3.6, 3.7); `recapLayers`, `recapLine` (3.9); `HOW_CARDS` (3.8).
- Tests: banner text per side with the block's numbers; `flyPlan` has n + 2 steps, a total
  under `planS - 1` s, and a clamped overview zoom; one `coachStep` test per table row;
  `tutorialDone` with a fake storage that throws returns `false` and does not throw,
  `markTutorialDone` with a throwing storage does not throw; `recapLayers` colours by team
  and marks your own track; `recapLine` counts; every side has exactly 3 cards with art,
  title and text.
- independent

### Task 10. Tracker and alert banners in the client (core)

- Files: `src/fare_dodger/live/static/app.js`, `src/fare_dodger/live/static/index.html`,
  `src/fare_dodger/live/static/style.css`.
- Steps: `#tracker` row in `#topbar` and its CSS (ring with `--p`, phone sizes); a
  `renderTracker(s)` called from `render`; hide `#tag-line` in Tags; `#alert` element,
  queue and timer using `alertFor` and `pickAlert`, sounds through `play()`, skipping the
  old per-event sound when an alert played one; skip toasts for events with empty text.
  Hidden in classic.
- Tests: `node --test tests/js/`. Manual check at 1280x800 and 390x844 (Chrome device
  mode): tag a spot as Dodger, see the ring fill and the "C tagged!" banner with a sound;
  as Bounty Hunter see "Tag at C! 15 s to scrub"; a classic solo looks as before.
- depends on: 2, 6

### Task 11. Context action button (core)

- Files: `src/fare_dodger/live/static/app.js`, `src/fare_dodger/live/static/index.html`,
  `src/fare_dodger/live/static/style.css`.
- Steps: `#action-btn` (label, detail, a progress ring for holds, "Space" key hint on
  desktop); `renderAction(s)` with `bestAction`; pointerdown and pointerup, cancel and
  leave for holds, click for the rest; Space in Tags as in 3.4, keyup and window blur let
  go; `touch.onRelease` lets go; `touch.padBottom(#action-btn)` once touch is loaded; in
  Tags hide `#ride-toggle`, `#tag-hint` and pass `ticket: null, tag: null` to
  `touch.context`. Classic untouched.
- Tests: `node --test tests/js/`. Manual check: walk to a stop, the button says "Buy
  ticket", then "Board Tram 4"; on a spot "Hold to tag A" fills while held and cancels on
  release; on a tram "Get off"; desktop Space does the same; classic still shows the ride
  toggle and Space is "use".
- depends on: 7, 10

### Task 12. Route line and spot edge arrows (core)

- Files: `src/fare_dodger/live/static/app.js`, `src/fare_dodger/live/static/style.css`.
- Steps: a GeoJSON source and two line layers in `addOverlays` (walk dashed, rides solid
  in `MODE_COLORS`), updated only when `route.key` changes; a DOM label marker at
  `route.next.pos` with `routeLine(...)` (hidden while riding); edge arrows from
  `arrowTargets` via `edgeArrow`, with the letter and distance and the `flash` class from
  task 10's hunter alert; clear all of it in `clearDynamic` and when `s.tags` is null.
- Tests: `node --test tests/js/`. Manual check: at the round start a dotted line runs to
  the best spot with "Tram 4 leaves in 20 s" at the stop; it redraws after boarding; arrows
  sit on the screen edge with distances and two at most on a phone; classic has no line.
- depends on: 2, 7, 11

### Task 13. Start banner and fly-over (optional)

- Files: `src/fare_dodger/live/static/app.js`, `src/fare_dodger/live/static/index.html`,
  `src/fare_dodger/live/static/style.css`.
- Steps: the plan banner title and line from `startBanner`; the fly-over with `flyPlan`,
  the `cinematic` flag in `frame()`, skip on key, pointerdown, plan end and reduced motion;
  once per round.
- Tests: `node --test tests/js/`. Manual check on both sizes: the banner reads per side,
  the camera visits A to D and is back on the player before the plan phase ends; a tap
  skips it; classic shows the old 3 s countdown.
- depends on: 9, 12

### Task 14. Guided first round in the client (optional)

- Files: `src/fare_dodger/live/static/app.js`, `src/fare_dodger/live/static/index.html`,
  `src/fare_dodger/live/static/style.css`.
- Steps: menu flow and the "Tutorial" button; `#coach` panel with Skip; `coachStep` on
  every render while `s.room.tutorial`; the tutorial result overlay; storage through the
  `intro-core.js` helpers.
- Tests: `node --test tests/js/`. Manual check: clear site data, Play solo starts the
  tutorial with one spot; the coach follows plan, route, board, tag, wet; Skip opens a
  normal match; a second Play solo goes straight to a match; in a private window with
  storage blocked nothing throws.
- depends on: 5, 13

### Task 15. How to play cards (optional)

- Files: `src/fare_dodger/live/static/index.html`, `src/fare_dodger/live/static/style.css`,
  `src/fare_dodger/live/static/app.js`.
- Steps: the tabs and cards of 3.8 rendered from `HOW_CARDS`; keep the controls lines and
  one Classic line.
- Tests: `node --test tests/js/` (the dash scan covers the new text). Manual check at both
  sizes: tabs switch, three cards per side, the phone row scrolls and snaps.
- depends on: 9, 14

### Task 16. Round-end recap minimap (optional)

- Files: `src/fare_dodger/live/static/app.js`, `src/fare_dodger/live/static/index.html`,
  `src/fare_dodger/live/static/style.css`.
- Steps: keep the `recap` event's data; `#recap` canvas in the result card drawn from
  `recapLayers` on `mini.base` and `mini.project`; `recapLine` under it; hidden in classic.
- Tests: `node --test tests/js/`. Manual check: after a Tags round the result card shows the
  trails, the spots and the tag marks; it fits at 390x844 without scrolling past the
  buttons.
- depends on: 3, 15

### Task 17. ADR, changelog and README (core)

- Files: `docs/decisions/0022-first-minute.md` (new), `CHANGELOG.md` (`[Unreleased]`,
  Added), `README.md` (how to play: the action button, Space, the tutorial).
- Steps: the ADR (Status accepted, Date, Context, Decision: route hints and refresh rules,
  the action priority, alerts table, tutorial knobs, recap bounds; Consequences;
  Alternatives from 3.10). Describe only what was built; list dropped optional tasks as
  follow-ups.
- Tests: full suite and `node --test tests/js/`.
- depends on: 10, 11, 12 (and 13, 14, 15, 16 if they were built)

## 5. Test plan

- **First**: `tests/test_route_hint.py` (task 1) pins target choice and the refresh rules
  with a counter, so the costly part is proven before the snapshot uses it.
- **Server**: route in the snapshot per side, the two no-leak tests, countdown without
  recompute (task 2); recap sampling, caps and size (task 3); tutorial knobs and defaults
  unchanged (task 4); tutorial room never advances (task 5).
- **Client, pure** (`node --test tests/js/`): tracker states and rings, alerts per side and
  queue, `bestAction` one test per rule, route text and GeoJSON, arrow order, beacon looks,
  banner, fly-over timing, coach steps, storage that throws, recap layers, cards, and the
  dash scan over all static files.
- **Edge cases**: a district with one spot (tutorial); no reachable spot within the RAPTOR
  window (route is walk only or `null`); the route's tram leaves while the player still
  walks (recompute); a Dodger caught mid route; the player standing on a spot (no route,
  button says tag); a hunter while every spot is open (route to the nearest guard spot);
  the plan phase (only ticket in the button, route shown, clock frozen); a reconnect in the
  middle of a round (route and tracker come back with the next snapshot; a lost recap
  event just hides the recap); storage blocked; reduced motion.
- **Fixtures**: none new on disk. Python tests use the `world` fixture pattern of
  `tests/test_tags_snapshot.py` (a fresh `World` per module). JS tests build small snapshot
  objects in code.
- **Classic regression**: the existing classic tests pass untouched; every client task's
  manual check includes a classic solo.

### What the designer should screenshot

Desktop (1280x800) and phone (390x844, Chrome device mode, touch emulation on), each as
Dodger and as Bounty Hunter (16 shots at least):

1. Plan phase: start banner and the fly-over mid way (a spot beacon in view).
2. First seconds after the plan: tracker, route line with "Tram 4 leaves in 20 s" at the
   stop, context button ("Buy ticket" or "Board Tram 4"), edge arrows.
3. On a spot: "Hold to tag A" (Dodger) or "Hold to scrub B" (hunter) with the ring half
   full, beacons in the toy town.
4. An alert: "C tagged! Hunters heading to C" (Dodger), "Tag at C! 15 s to scrub" (hunter).
5. Tracker with mixed states: one wet ring draining, one dry, one scrubbed, one open.
6. Tutorial: the coach prompt with Skip, and the "Tutorial done!" card.
7. Menu: How to play cards, both tabs.
8. Round end: the result card with the recap minimap.
9. Classic solo (desktop and phone): unchanged top bar, ride toggle, no tracker.

## 6. Risks

- **RAPTOR cost on the event loop.** The snapshot runs inside the room's asyncio loop, so
  a slow `raptor()` stalls every room. Mitigation: the cache and refresh rules (at most one
  run per player per second, normally one per 6 s), the bounded horizon, and the bots
  already plan the same way. Task 2 times 20 `suggest` calls on Inner Pest if
  `data/` has it and notes the median in the commit body; if it is over 50 ms, raise
  `ROUTE_REFRESH_REAL_S` to 10.
- **Leaking hidden information.** The route and the alerts must only use what the player
  may know. Mitigation: targets from the player's own view labels, no hunter or Dodger
  positions in `suggest`, and the two no-leak tests.
- **Snapshot size.** About 2 KB more per snapshot in Tags. Fine on mobile data; watch the
  recap, which is one 20 KB event per round.
- **Phone layout crowding.** Tracker, alerts, coach, arrows, the sheet and the action
  button compete for 390x844. Mitigation: tracker inside the top bar, two arrows on touch,
  coach above the button, alerts without pointer events; the designer's screenshots are the
  check.
- **Camera fights.** The fly-over and the follow camera both move the map. Mitigation: the
  `cinematic` flag in `frame()`, and every skip path restores `follow`.
- **Classic regressions.** Shared files (`app.js`, `game.py`, `bots.py`, `tags.py`,
  `server.py`) change. Mitigation: every new path is gated on Tags or on defaults that keep
  today's behaviour, and the untouched classic tests.
- **Tutorial can be lost.** The slow bot may still ride and scrub. Accepted: the coach says
  so and offers a real match.
- **Client cache.** New ES modules imported by `app.js`; a new `app.js` with a stale cached
  module fails to load until reload. The server serves them together, so a normal reload
  fixes it.
- **Deployment.** No data migration, no new settings in `.env`. Deploy with
  `./deploy/update.sh` after merge (the owner's step). Rooms in progress are dropped by the
  restart, as with any update.
- **Rollback.** Revert the merge commit. Partial: the new client pieces only run in Tags,
  so `mode = "classic"` in `configs/live.toml` also hides them.

## 7. Open questions (decided defaults, so the overnight run is not blocked)

1. **Ticket before boarding.** Decided: the button offers a ticket first when the Dodger
   has none and can pay. Alternative: board first and keep a separate ticket button.
2. **One button in Tags.** Decided: the action button replaces the ride toggle and the
   touch ticket and hold buttons in Tags; coffee keeps its button. Alternative: keep the
   toggle beside it.
3. **Space on desktop.** Decided: Space is the action key in Tags; E stays "use", Q stays
   hold. Classic keeps Space as "use".
4. **Routes for hunters.** Decided: yes, to wet spots first, else the nearest open spot.
5. **Recap visibility.** Decided: after the round everyone sees every trail, as the 02-tags
   end-of-round rule already shows everything.
6. **Recap in classic.** Decided: no (Tags only); a follow-up issue could add it.
7. **Tutorial result.** Decided: marked done when the round ends, win or lose, and on Skip.
8. **Tutorial rounds.** Decided: `regulation_rounds = 2` (the config minimum) but the room
   never starts round 2.
