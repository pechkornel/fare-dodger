# 0022: The first minute of a Tags round

- Status: accepted
- Date: 2026-11-29

## Context
A new player who opened a Tags round saw a map, four small spot markers and a status line.
They did not know where to go, how to get there, or what to press. The plan is in
[docs/plans/03-first-minute.md](../plans/03-first-minute.md). The Tags rules and numbers
(ADR 0021) are unchanged. Classic rounds look and play as before: every new piece of UI is
gated on `s.mode === "tags"`. All tasks were built, including the optional ones (start banner
and fly-over, tutorial, cards, recap).

## Decision

### Route hints (server)
`live/route_hint.py` picks one target spot per human and a RAPTOR journey to it. The client
draws the line and the label ("Tram 4 leaves in 20 s").

- **Targets come from the player's own view only** (the labels `_tags_view` already built for
  that player). Dodger: spots that look `open` or `scrubbed`. Hunter: `wet` or `scrubbing`
  spots, and if there are none, `open` or `scrubbed` ones (a guard post).
- **No-leak rule.** The Dodger route never reads hunter positions and the hunter route never
  reads Dodger positions. A spot a Dodger is tagging looks `open` to a hunter, so the hunter
  route is the same whether or not someone is tagging. Routes ignore tickets and
  inspections. The `hunters` count in the snapshot is a rule (Dodgers plus
  `tag_hunter_extra`), not a position.
- **No route (`null`)** when the player is caught, the round is over, there is no target, or
  the best target is within `tag_radius_m` (the action button takes over there).
- **Choice.** One `raptor` run per recompute, horizon 1800 timetable seconds. For each
  target the time is the smaller of transit arrival plus the walk from its station, and the
  straight walk times 1.3 (`WALK_DETOUR`). The smallest time wins, ties by letter.
- **Refresh rules** (`RouteHints.get`, a per player cache, so the 20 Hz snapshot never runs
  RAPTOR by itself). It recomputes when there is no entry, when the cached spot left the
  targets, when a target appeared and the hint is `null`, every 6 real seconds
  (`ROUTE_REFRESH_REAL_S`, except while the player rides a trip of the plan), when the player
  on foot is more than 60 m from where it was computed (`ROUTE_MOVE_M`), when the first ride
  departed without the player on it or waiting for it, and when the player rides a trip not
  in the hint. All but the first rule wait at least 1 real second (`ROUTE_MIN_GAP_REAL_S`).
  The game clock stops in the plan phase, so the start route stays put.
- **Timing.** On Inner Pest, one `suggest` takes a median of 1.3 ms and at most 6.8 ms, so
  the refresh rules limit needless work rather than fit a tight budget.
- **Snapshot.** `tags.route` has `spot`, `key`, `arrive_s`, `next` (the first ride from now
  on, or a walk with the metres left) and `legs` with `[lat, lon]` paths, at most 80 points
  in all (`ROUTE_MAX_POINTS`), about 2 KB. `leaves_in_s` and `arrive_s` are computed on
  every snapshot from the cached timetable times, so the label counts down smoothly. `key`
  changes only when the plan or the current leg changes, so the client redraws then.

### Action priority (client, `action-core.js`)
One button, `#action-btn`, shows the single best action. In Tags it replaces the ride toggle
and, on touch, the ticket and hold buttons (the coffee button stays). **Space** does it on
desktop; **E**, **Q** and **T** keep their old meaning. First match wins:

1. `null` when not Tags, not running, caught, held, or fined and held.
2. Plan phase: only a ticket, else `null` (the server ignores `use` and `wait` while frozen).
3. Already holding at a spot: the same hold stays (sticky), with progress ("Tagging A 60%").
4. At a spot: `tag` ("Hold to tag A") or `scrub` ("Hold to scrub B").
5. Riding: fined gives `null`; with `alight_at` set, `stay_on`; else `get_off`, with the stop
   from the route's `off_at`.
6. Waiting: `cancel`, with the countdown.
7. At a stop on foot: a Dodger with no ticket and enough money gets `ticket`; else `board`,
   using the departure that matches the route's next trip, else the first one.
8. `null`.

`tag` and `scrub` are holds (`{type: "hold", on}`); the others send one message (`use`,
`ticket`, `wait`). Window blur and the touch release hooks let go of a hold.

### Alerts (client, `alerts-core.js`)
A banner for 2.6 s under the top bar. A new alert replaces the current one when its priority
is higher or equal; a lower one waits in a queue of 3. It never takes input. W is the wet
time in seconds, n of k the dry count. The existing per-event sound is skipped when an alert
plays its own, and the toast feed stays. "Hunters heading to C" follows from a rule (every
hunter is told about a tag), not from hunter positions.

| event | Dodger | Hunter |
|---|---|---|
| `tag_done` | "C tagged! Hunters heading to C" good, `ok`, 2 | "Tag at C! W s to scrub" bad, `inspection`, 3 |
| `scrub_started` | "Hunters scrubbing C!" bad, `inspection`, 3 | by me: none; else "Scrubbing C" info, silent, 1 |
| `scrub_cancelled` | "Scrub at C stopped" good, `ok`, 2 | "Scrub at C stopped!" bad, `ping`, 2 |
| `tag_scrubbed` | "C was scrubbed" bad, `alight`, 2 | "C scrubbed!" good, `ok`, 2 |
| `tag_dried` | "C dried! n of k" good, `money` (`escape` when n >= k), 3 | "C dried: n of k" bad, `alight`, 3 |
| other | none | none |

### Tracker, beacons and arrows
- **Tracker** (`tracker-core.js`): a row in `#topbar` with chips A to D (open, tagging, wet,
  scrubbing, dry, scrubbed) and a ring for tag progress or wet time, the Dodgers free and
  caught, the hunter count and the goal text. It replaces the old status line in Tags.
- **Beacons** (`beacon-core.js`, `world3d.js`): tall lettered beams over the spots in the toy
  view, recoloured and pulsed by spot state.
- **Edge arrows** (`route-core.js`): the route's spot first, then wet spots for hunters,
  then open ones by distance; never dry. Desktop shows all, touch the first two.

### Start banner, fly-over and cards
The plan phase shows a banner per side and a short camera fly-over of the spots
(`intro-core.js`: `startBanner`, `flyPlan`). The menu's how to play shows three illustrated
cards per side on two tabs (`how-core.js`), made of emoji and CSS, with no image files.

### Guided first round (server and client)
- **Hello:** `{"type": "solo", "mode": "tags", "tutorial": true, "name": ...}`. The server
  forces Tags and the Dodger role and marks the room as a tutorial room. Its snapshot `room`
  block has `"tutorial": true`, `next_round_in` is always `null`, no second round starts, and
  `next` is ignored. The match winner stays `null`, so the client draws its own end overlay
  from the round result.
- **Knobs** (`TUTORIAL_RULES` in `server.py`, applied with `model_copy`): `tag_spots` 1,
  `tags_to_win` 1, `tag_round_real_s` 60, `tag_plan_real_s` 8, `tag_hunter_extra` 0,
  `tag_ping_every_s` 900, `tag_start_m` 500, `bot_walk_factor` 0.5, `bot_wait_real_s` 20,
  `inspected_share` 0, start at 10:00, `regulation_rounds` 2. The new config knobs all
  default to today's behaviour: `tag_spots` may be 1, `bot_walk_factor` (default 1.0, up to
  1), `bot_wait_real_s` (default 0) and `tag_start_m` (default 0 keeps the edge start). The
  player starts about 500 m from the one spot, and the one bot hunter starts far away, waits
  20 s and walks at half speed. It can still ride and scrub, so a loss is possible.
- **Client:** storage key `fare-dodger-tutorial` = `"done"`, read and written in try/catch
  with an in-memory fallback. In Tags, "Play solo" starts the tutorial until it is done, and
  a Tutorial button replays it. A coach panel shows one prompt from `coachStep` with a Skip
  button. The tutorial is marked done when the round ends, whatever the result. Classic never
  starts it.

### Round-end recap (server and client)
- **Records** (`live/recap.py`, Tags only): a position sample per person every 2 real seconds
  (`RECAP_EVERY_REAL_S`), at most 90 points per track (`RECAP_MAX_POINTS`, then every other
  point is dropped), at most 40 events (`RECAP_MAX_EVENTS`: `tag_done`, `tag_scrubbed`,
  `tag_dried`, `caught`), 5 decimal coordinates. A full 150 s round with 8 people stays under
  20 KB.
- **Sent only after the round:** every human gets one `recap` event when the round ends,
  never during play, so nothing is revealed early. After the round everyone sees everything
  (ADR 0021), so hunter trails are shown to Dodgers too. Classic never sends it.
- **Client** (`recap-core.js`): a canvas in the result card draws the trails (your own
  thicker), the spots with their final state and the event marks, plus a line such as "2
  tags, 1 scrubbed, 1 catch". It is hidden without a recap.

## Consequences
- The router now runs inside the live game loop, but behind a per player cache: a few
  milliseconds every 6 real seconds per human, so cost grows with humans, not with snapshots.
- RAPTOR runs synchronously in the snapshot, so a shared token bucket (`ROUTE_BUDGET_PER_S`
  = 20 runs per real second for the whole server, all rooms) bounds the cost: `suggest`
  measured a median 1.3 ms and a maximum 6.8 ms on Inner Pest, so at most about 136 ms of
  routing per second in the worst case, typically 26 ms. A player over budget keeps the
  cached hint (or none, on the first ask) and asks again on the next snapshot. A ride off
  the hint recomputes once, then again on alighting.
- The snapshot grows by about 2 KB per Tags player. Everything in it comes from that
  player's own view.
- The action priority lives in one pure, tested function, so a new action is one rule at a
  known place.
- The tutorial is a normal room with rule overrides, so it shares the Tags code path and its
  tests; a rule change in Tags can change the tutorial.
- The recap adds a small sampling step to every Tags tick.
- Sounds are the existing WebAudio ones, so there are no new asset bytes.
- Follow-up: tune the tutorial numbers after real first-time play.

## Alternatives
- **Routes in the browser:** the client has no timetable, and shipping it is tens of MB.
- **Routing on every snapshot:** 20 RAPTOR runs a second per player; the cache with refresh
  rules gives the same picture.
- **Avoiding hunters in the Dodger route:** the line would reveal hunters the Dodger cannot
  see.
- **Sending route geometry only when it changes:** the client keeps only the newest snapshot,
  so a one-off field can be lost; 2 KB per snapshot is cheap.
- **An HTTP endpoint for route geometry:** an extra fetch path and races with the snapshot,
  for little saving.
- **The recap in every snapshot during the break:** 20 KB at 20 Hz for 8 s per player; one
  event is enough.
- **A separate tutorial game mode:** a solo flag plus config overrides reuses the whole Tags
  code path.
- **Keeping the ride toggle next to the action button:** two buttons for boarding confuse
  new players; one button is the point.
- **New sound files:** `sound.js` already makes every sound with WebAudio.
- **SVG or PNG illustrations:** emoji and CSS shapes are enough and add no asset bytes.
