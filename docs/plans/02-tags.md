# Plan: Tags, an objective mode for the live game

- Branch: `feat/tags-mode`, from `origin/main` (one branch for all tasks; one commit per task)
- Status: approved (overnight run 2026-11-29)
- Date: 2026-11-29
- ADR: `docs/decisions/0021-tags-mode.md` (task 13)

## 1. Goal

Add a second way to win a live round. Each round picks four tag spots, A to D, on
landmarks near stations. A Dodger holds the action key for 3 real seconds at a spot to tag
it. The tag is then wet for 15 real seconds, and every Bounty Hunter is told where. A hunter
who holds 3 s at a wet tag scrubs it. A tag that stays wet for 15 s dries. The Dodgers win
when two tags have dried; the hunters win by catching every Dodger or when the clock runs
out (about 2:30 real time). Tags becomes the default mode of the live game. Classic survival
stays selectable in the menu and in the config, and plays exactly as today. Money carries
over between the rounds of a Tags match, with CS-style round pay. Bots play Tags on both
sides, `fare-dodger balance` measures it, and the numbers are tuned to about 50% Dodger
wins.

Out of scope (a later feature): round start banner, fly-over, objective tracker, beacons,
a context action button, alerts and a tutorial. This plan only makes sure the snapshot and
the events carry what that work needs. Also out of scope: changing classic rules or
numbers, per-district Tags settings beyond what `[[district]] live = {...}` already allows,
and 2v2 or 3v3 balance runs (the spree plays 1v1, as today).

## 2. What the code does today

- **Config.** `LiveConfig` (`src/fare_dodger/config.py`) holds every live rule as a flat
  field. `configs/live.toml` `[live]` repeats them, and
  `tests/test_live.py::test_live_toml_matches_code_defaults` checks that live.toml equals the
  code defaults (except `start_times` and `start_jitter_minutes`). `end_seconds` is
  `start_seconds + duration_minutes * 60`; `n_hunters` is `1 + hunter_extra`.
- **Round.** `LiveGame` (`live/game.py`) runs one round in timetable seconds; `step(dt)`
  cuts it into substeps of at most 1 s (`MAX_SUBSTEP_S`) and `_advance(h)` moves everyone,
  advances the bot hunters, pings every `ping_every_s`, delivers packages, checks catches
  and ends the round at `end_seconds` with `Status.ESCAPED`. `Status` is `running`,
  `caught`, `escaped`. `result()` is `(free, caught)`: every Dodger is one point.
  `summary(pid)` is the end text. `_starts()` picks random Dodger stations and hunter
  stations at least `min_start_distance_min` RAPTOR minutes away (`routing/raptor.py`
  `reachable()`). Events are `Event(kind, text)`, queued per human and drained into the
  snapshot.
- **People.** `Traveller` (walk, wait, ride, money, tickets, fines) for every Dodger and
  every human hunter. `Runner` wraps a Dodger (human or `BotDodger`). Bot hunters are
  `Agent`s inside `BountyHunters` (`live/bots.py`), not Travellers; they follow RAPTOR
  journeys to target stations, spread over the stations a pinged Dodger could reach, and
  chase a Dodger on foot within `sight_radius_m`.
- **Bot Dodger.** `BotDodger` (`live/dodger_bot.py`) knows what a human Dodger knows (ADR
  0019), plans RAPTOR journeys to stations far from known hunters, hides 90 to 140 m from
  the station, flees within 220 m.
- **Packages and money (ADR 0013).** `start_money_ft` (1000) is given to every Traveller at
  the start of every round. Money is spent on tickets (450), coffee (500) and fines (1000)
  and earned only by delivering packages (1200). Nothing carries over between rounds.
- **Landmarks.** `landmarks.py` places named OSM sights at their nearest street point
  (`place_landmarks`) and `install_landmarks` sets `world.landmarks` (police excluded).
  They are optional: a district without them has `world.landmarks == []`. Inner Pest has
  240. `World.boarding_nodes` are stations with onward departures; `World.stop_xy` are
  station points snapped to the streets.
- **Match.** `Match` (`live/match.py`) plays rounds, switches sides (`role_for`), scores
  (`match_winner`, target `regulation * size // 2 + 1`), and builds each round's config
  with `_round_config` (district `rules`, random start time).
- **Server.** `server.py` holds rooms. `step_match` freezes a new round for `cfg.freeze_s`
  (3 real s) with the game clock stopped; during the freeze `handle()` applies only `keys`
  messages. The snapshot adds `freeze_s`, `match` and `room`. Hellos are `create`, `join`,
  `solo`, `resume`, `leave`; actions are `keys`, `use`, `wait`, `ticket`, `coffee`,
  `mark`, `next`, `restart`, `leave`.
- **Balance (ADR 0019).** `balance.py` plays bot-only rounds per `Variant` (overrides of
  `LiveConfig` fields) with two Dodgers: `bot` and `still` (a human seat that never
  moves). `summarise` scores `|escaped - 0.45| + 0.5 |day - night| + still excess over
  10%`. `fare-dodger balance` (`cli.py`) already has `--district`, `--rounds`, `--seed`,
  `--workers`, `--only`, `--variants`, `--out`.
- **Client.** `static/app.js` renders snapshots (`render(s)`), DOM markers
  (`divMarker`), the minimap (`drawMinimap`), the top bar (`renderTimer`), the countdown
  (`renderCountdown`, element `#countdown`), keys (`keydown` handler: E use, T ticket, C
  coffee; Q is free). `touch.js` is loaded only on coarse pointers; its pure logic lives in
  `touch-core.js` and is tested by `node --test tests/js/`. `touch.js` `context({ticket,
  coffee})` shows contextual buttons.

## 3. Design

### 3.1 Mode switch and config keys

One new field picks the rules: `mode: Literal["classic", "tags"]`. Its **code default is
`"classic"`**, so every existing test, the phase 1 tools and any `LiveConfig()` keep
today's behaviour. `configs/live.toml` sets `mode = "tags"` (task 13), which makes Tags the
server's default, and the menu can pick either. The defaults test then also resets `mode`.

All Tags settings are flat `tag_*` fields, so balance variants and `[[district]] live =
{...}` can override them like any other rule. Tags reads its own copies of the classic
knobs it changes (round length, hunters, pings, start gap, freeze), so tuning Tags never
moves classic numbers.

| key | default | meaning |
|---|---|---|
| `mode` | `"classic"` (live.toml: `"tags"`) | rules for rounds and rooms that do not ask for a mode |
| `tag_spots` | 4 (ge 2, le 6) | spots per round, lettered A, B, C... |
| `tags_to_win` | 2 (ge 1) | dried tags that win the round for the Dodgers |
| `tag_station_m` | 500.0 | a spot is at most this far (straight line) from a boarding station |
| `tag_min_gap_m` | 600.0 | wanted distance between any two spots (relaxed when impossible) |
| `tag_radius_m` | 25.0 | stand this close to a spot to tag or scrub it |
| `tag_hold_real_s` | 3.0 | real seconds of holding still to tag |
| `tag_wet_real_s` | 15.0 | real seconds a tag stays wet before it dries |
| `tag_scrub_real_s` | 3.0 | real seconds of holding still to scrub a wet tag |
| `tag_scrubbed_real_s` | 5.0 | a scrubbed spot shows as "scrubbed" this long (display only) |
| `tag_round_real_s` | 150.0 | round length in real seconds (1350 timetable s at 9x) |
| `tag_plan_real_s` | 8.0 | plan phase before the round (replaces `freeze_s`) |
| `tag_start_gap_min` | 4 | every hunter starts at least this many RAPTOR minutes from the Dodgers |
| `tag_hunter_extra` | 2 | hunters = Dodgers + this (classic keeps `hunter_extra` 3) |
| `tag_ping_every_s` | 180 | hunters learn the Dodgers' positions this often (timetable s) |
| `tag_guard_m` | 80.0 | bot hunters guard a spot from this far away (balance lever) |
| `tag_win_ft` | 1500 | round pay for every member of the winning team |
| `tag_loss_ft` | 900 | round pay after a first loss in a row |
| `tag_loss_step_ft` | 300 | plus this per further loss in a row |
| `tag_loss_max_ft` | 1800 | loss pay cap |
| `tag_bonus_ft` | 300 | to the Dodger who finished a tag (per `tag_done`) |
| `tag_money_max_ft` | 6000 | carried money is capped here |

The owner fixed these in the spec and tuning must not change them: hold 3 s, wet 15 s,
scrub 3 s, 2 to win, 4 spots, 500 m, 4 minute start gap, 8 s plan, the money numbers.
Tuning may change `tag_hunter_extra`, `tag_ping_every_s`, `tag_guard_m`, `tag_min_gap_m`,
`tag_radius_m` (20 to 30) and `tag_round_real_s` (140 to 170, "about 2:30").

New `LiveConfig` properties, used instead of the raw fields wherever the mode matters:

```python
@property
def tags_mode(self) -> bool:
    return self.mode == "tags"


@property
def end_seconds(self) -> int:  # mode-aware now; classic unchanged
    if self.tags_mode:
        return self.start_seconds + round(self.tag_round_real_s * self.time_scale)
    return self.start_seconds + self.duration_minutes * 60


@property
def extra_hunters(self) -> int: ...  # tag_hunter_extra or hunter_extra
@property
def n_hunters(self) -> int:
    return 1 + self.extra_hunters


@property
def ping_s(self) -> int: ...  # tag_ping_every_s or ping_every_s
@property
def start_freeze_s(self) -> float: ...  # tag_plan_real_s or freeze_s
@property
def start_gap_min(self) -> int: ...  # tag_start_gap_min or min_start_distance_min
```

### 3.2 Spots (new module `live/tags.py`)

`pick_spots(world, cfg, rng) -> list[Spot]`, with `rng = random.Random(f"{seed}:tags")` (a
separate stream, so classic dice never change):

1. Candidates: every `world.landmarks` entry inside the area whose straight distance to
   the nearest boarding node (`world.node_xy[n] for n in world.boarding_nodes`) is at most
   `tag_station_m`. Each keeps its name, kind, position, nearest boarding node and that
   station's name.
2. Fallback: if there are fewer than `tag_spots` candidates, add one spot per boarding
   node at `world.stop_xy[node]`, named `"<station> stop"`, kind `"station"`, skipping
   any within `tag_min_gap_m / 2` of a candidate already listed.
3. Sort candidates by `(name, x, y)` so the order never depends on file order, then
   `rng.shuffle` them.
4. Spread: walk the shuffled list and accept a candidate if it is at least `tag_min_gap_m`
   from every accepted one, until `tag_spots` are accepted (random but spread, like
   Poisson-disc sampling). If fewer were accepted, fill up by farthest point sampling over
   the rest (largest minimum distance to the accepted ones; ties by name). This keeps
   rounds varied while never putting two spots next to each other.
5. Letters: order the chosen spots clockwise by bearing from their centroid, starting at
   north (`atan2(dx, dy) % 360`), and name them A, B, C, D. Callouts then go round the map.

If a district has fewer boarding nodes than `tags_to_win`, the board uses
`min(tags_to_win, len(spots))` (never expected: every district has 15 or more stations).

### 3.3 Starts

`tag_starts(world, cfg, spots, rng, n_runners, n_hunters) -> (runner_nodes, hunter_nodes)`
in `tags.py`:

- **Dodgers together at an edge.** Rank boarding nodes by distance from the spots'
  centroid; keep the outer quarter (at least 3 nodes). Among those, keep the nodes at least
  `DODGER_SPOT_GAP_M = 300` from every spot (if none, keep the outer quarter). Pick one with
  `rng.choice`. Every Dodger starts at that node (`world.node_xy[node]`, like today).
- **Hunters near the middle, at least 4 minutes away.** `far` = boarding nodes not in
  `reachable(world.tt, [dodger_node], cfg.start_seconds, cfg.start_gap_min * 60).reached()`.
  Sort `far` by distance to the spots' centroid and give hunter k the node `far[k %
  len(far)]` (distinct while there are enough). If `far` is empty, use the classic fallback
  ordering (farthest from the Dodgers first), as `_starts` does today.

### 3.4 Tag rules (state machine, `TagBoard` in `tags.py`)

`TagBoard` is pure: it knows nothing of `LiveGame`, and works in **real seconds** (the game
passes `h / cfg.time_scale`). It is fed, every substep, the list of people who are
**holding** this substep (already filtered for eligibility by the game, see 3.5).

```python
class SpotState(StrEnum):
    OPEN = "open"; TAGGING = "tagging"; WET = "wet"; SCRUBBING = "scrubbing"; DRY = "dry"

@dataclass
class Spot:
    letter: str; name: str; kind: str; near: str; node: int; pos: Point
    state: SpotState = SpotState.OPEN
    progress_s: float = 0.0          # held so far by `holder` (tagging or scrubbing)
    holder: str | None = None        # key of who is tagging or scrubbing
    holder_name: str | None = None
    wet_left_s: float = 0.0
    tagger: str | None = None        # key of who made the current wet or dry tag
    tagger_name: str | None = None
    scrubbed_ago_s: float | None = None

@dataclass(frozen=True, slots=True)
class Holder:
    key: str        # "r<runner index>" Dodger, "p:<pid>" human hunter, "b<agent index>" bot hunter
    dodger: bool
    pos: Point
    name: str

@dataclass(frozen=True, slots=True)
class TagEvent:
    kind: str       # see the list below
    letter: str
    pos: Point
    key: str | None
    name: str | None

class TagBoard:
    def __init__(self, spots: list[Spot], cfg: LiveConfig) -> None
    spots: list[Spot]
    to_win: int                                  # min(cfg.tags_to_win, len(spots))
    def spot(self, letter: str) -> Spot
    def spot_at(self, pos: Point) -> Spot | None # nearest within tag_radius_m
    def step(self, real_dt: float, holders: list[Holder]) -> list[TagEvent]
    @property
    def dried(self) -> int
    @property
    def won(self) -> bool                        # dried >= to_win
```

Rules applied by `step`, spot by spot in letter order. Each holder acts on at most one
spot: the nearest within `tag_radius_m` (`spot_at`).

| state | condition | next | event |
|---|---|---|---|
| OPEN | a Dodger holder is at it | TAGGING, holder = first such holder by key order, progress 0 | `tag_started` |
| TAGGING | its holder is not in this step's holders at this spot | OPEN, progress 0 | `tag_cancelled` |
| TAGGING | progress reaches `tag_hold_real_s` | WET, `wet_left_s = tag_wet_real_s`, tagger = holder | `tag_done` |
| WET | a hunter holder is at it | SCRUBBING, holder = first hunter by key | `scrub_started` |
| SCRUBBING | its holder is gone | WET (wet clock kept) | `scrub_cancelled` |
| SCRUBBING | progress reaches `tag_scrub_real_s` | OPEN, tagger cleared, `scrubbed_ago_s = 0` | `tag_scrubbed` |
| WET or SCRUBBING | `wet_left_s` reaches 0 | DRY (a running scrub is lost) | `tag_dried` |
| DRY | | final | |

Details that implementers must keep:

- The wet clock keeps running while a hunter scrubs: scrubbing is a race.
- Within one step, a finished scrub is checked before drying (ties go to the hunters).
- A second Dodger at a spot that is being tagged does not take it over or speed it up; a
  Dodger at a WET or DRY spot does nothing; a hunter at an OPEN or TAGGING spot does nothing.
- A scrubbed spot is OPEN at once and can be tagged again. `scrubbed_ago_s` only drives the
  "scrubbed" label (`tag_scrubbed_real_s`).
- Progress counts `real_dt` of the step in which the holder is present; the step that
  starts a hold counts too.

### 3.5 Round integration (`game.py`)

- `LiveGame.__init__` in Tags mode: `spots = pick_spots(...)`, `self.tags = TagBoard(spots,
  cfg)`, starts from `tag_starts`. Classic: `self.tags = None` and `_starts` as today.
  Number of bot hunters uses `cfg.extra_hunters`; `next_ping` uses `cfg.ping_s`.
- Packages are off in Tags: no `_add_package` calls (ADR 0013 stays for classic).
- Bot classes: Tags mode uses `TagHunters` (`live/tag_bots.py`) and `TagDodgerBot`
  (`live/tag_dodger_bot.py`). Task 2 creates both as thin subclasses (no new behaviour) so
  the bot tasks only fill those files. A `_new_dodger_bot(index)` helper is used by
  `__init__` and `make_bot`.
- **Holding.** `Traveller` gets `hold: bool = False` and `hold_anchor: Point | None = None`.
  `LiveGame.set_hold(on: bool, pid: str | None = None)` sets it for a human (no-op in
  classic or when not `_active`). Bot Dodgers set `traveller.hold` themselves. Bot hunters
  report holders through `TagHunters.scrubbers() -> list[int]` (agent indices).
- **Eligibility**, computed in `_step_tags(h)` for each holder each substep: on foot (`ride
  is None`, `held_until is None`, `brewing_until is None`), not caught, `hold` is true, and
  still: `hold_anchor` is set on the first held substep; if the traveller is more than 0.5 m
  from it, or a human has a direction key down, the hold breaks for this substep and the
  anchor moves to the new position (so standing still again with the key held starts a new
  hold from 0). Waiting for a departure is allowed; boarding cancels (the ride starts).
  Bot hunter holders: agent on foot and in `scrubbers()`.
- **Where it runs.** In `_advance`, `_step_tags(h)` runs after `_deliver()` and before
  `_check_catch()`. If the board is won, the round ends with `Status.TAGGED` before the
  catch check. So a Dodger can be caught while tagging (the next substep's catch check, or
  the same substep if not won).
- **New statuses.** `Status.TAGGED = "tagged"` (Dodgers won on tags) and `Status.TIME_UP =
  "time_up"` (Tags only: the clock ran out, hunters win). Classic still ends with
  `ESCAPED`. `CAUGHT` is shared.
- **Score.** In Tags a round goes wholly to one side: `result()` returns `(n, 0)` for
  `TAGGED` and `(0, n)` for `CAUGHT` or `TIME_UP` (n = number of Dodgers), `(0, 0)` while
  running. Match scoring and `match_winner` then work unchanged.
- `Runner` gets `tags_done: int = 0` (finished tags, for the bonus and stats).
- **Events.** `Event` gets `data: dict[str, Any] | None = None`. Each `TagEvent` becomes a
  human event with `data = {"spot": "A", "pos": [lat, lon], "by": name, "dried": n,
  "to_win": k}`. Who hears what:
  - `tag_started`, `tag_cancelled`: the Dodgers' team only (a tag in progress is secret;
    hunters only see the Dodger if close).
  - `tag_done`, `scrub_started`, `scrub_cancelled`, `tag_scrubbed`, `tag_dried`: everyone.
  Texts, short: "Tagging A…", "Tag at A cancelled.", Dodgers "A is tagged! Keep it wet for
  15 s.", hunters "The Dodgers tagged A (near X)! Scrub it within 15 s.", "B is being
  scrubbed!", "A was scrubbed.", "A dried: 1 of 2." Every `TagEvent` is also passed to
  `self.hunters.on_tag_event(ev)` (bots).
- **Summary texts** (`summary(pid)`): TAGGED: Dodgers "Two tags dried. Round won!", hunters
  "Two tags dried: the Dodgers took the round." TIME_UP: Dodgers "Time's up: only N of 2
  tags dried.", hunters "Time's up: you held the spots." CAUGHT: today's texts. `caught_by`
  is set from `summary(default_player)` at every Tags end, as today.
- **Time out with a wet tag.** The timer ends the round; a tag still wet does not count
  (see open question 1).

### 3.6 Snapshot and protocol

`LiveGame.snapshot(pid)` gains two keys in both modes: `"mode": "classic" | "tags"` and
`"tags"` (`None` in classic). Nothing else changes for classic. In Tags:

```json
"tags": {
  "to_win": 2, "dried": 1,
  "hold_s": 3.0, "wet_s": 15.0, "scrub_s": 3.0, "radius_m": 25.0,
  "ping_every_s": 180,
  "spots": [
    {"letter": "A", "name": "Szent István-bazilika", "kind": "church",
     "near": "Bajcsy-Zsilinszky út", "pos": [47.5, 19.05],
     "state": "open | scrubbed | tagging | wet | scrubbing | dry",
     "progress": 0.4, "by": "Ann", "wet_left_s": 11.2, "tagger": "Ann",
     "distance_m": 340}
  ],
  "here": {"spot": "A", "action": "tag | scrub", "progress": 0.6}
}
```

- `progress` (0 to 1) and `by` are set while tagging or scrubbing, else `null`.
  `wet_left_s` (real seconds, one decimal) is set while wet or scrubbing, else `null`.
  `tagger` is set while wet, scrubbing or dry.
- `"scrubbed"` is shown for an OPEN spot with `scrubbed_ago_s < tag_scrubbed_real_s`.
- **Visibility.** Hunters see a TAGGING spot as `"open"` with `progress` and `by` `null`.
  Dodgers (caught ones too) see everything. Once the round is over, everyone sees
  everything.
- `here` is what holding the key would do now for this player (`null` if nothing): a Dodger
  on foot at an OPEN, scrubbed or own TAGGING spot gets `"tag"`; a hunter at a WET or own
  SCRUBBING spot gets `"scrub"`. `progress` is this player's own hold progress, else `null`.
- Events in the snapshot become `{"kind", "text", **data}`: classic events have no data,
  so they are unchanged.

Server (`server.py`):

- Hellos `create` and `solo` take an optional `"mode": "tags" | "classic"`; anything else
  means `cfg.mode`. The room keeps it (`Room.mode`); `join` uses the room's mode. The lobby
  message gets `"mode"`, and the admin `room_view` too.
- `start_match` builds `match_cfg = cfg.model_copy(update={"regulation_rounds":
  room.rounds, "mode": room.mode})`.
- New action `{"type": "hold", "on": bool}` calls `game.set_hold(on, pid)`. It counts as
  real input when `on` is true (`is_real_input`). A closing socket also clears the hold
  (next to `set_keys(Keys(), pid)`), and so does `make_bot`.
- **Plan phase.** `step_match` freezes a new round for `match.game.cfg.start_freeze_s`
  (8 s in Tags, 3 s in classic) instead of `cfg.freeze_s`. During the freeze, classic still
  applies only `keys`; Tags applies `keys`, `hold`, `ticket`, `coffee` and `mark` (buying
  tickets and coffee allowed, team pings allowed). The game clock does not run, as today.
- The server snapshot gets `"plan": true` while a Tags round is frozen (`false` otherwise).
- `Match.view(pid)` gets `"mode"` and, in Tags, `"money": {"bank": int, "earned": int |
  None}` (`None` in classic).

### 3.7 Economy (`match.py`)

Today money resets to `start_money_ft` every round and only packages earn it. Tags maps the
CS economy onto it:

- `Match` keeps `bank: dict[tuple[str, ...], int]`: humans by `("p", pid)`, bots by
  `("bot", team, k)` (k = the bot's slot among its team's bots). Hunters ride free, so the
  money is only spent when a team runs, but it is earned on both sides.
- `_new_game` in Tags: each runner seat's `traveller.money = min(bank.get(key,
  cfg.start_money_ft), tag_money_max_ft)`.
- `update()` in Tags, once per round, when it records the result:
  - The Dodgers keep what is left in their pockets: `bank[key] = traveller.money`.
  - Winning team: every member `+ tag_win_ft`; its loss streak resets to 0.
  - Losing team: its streak goes up by one; every member `+ min(tag_loss_ft +
    tag_loss_step_ft * (streak - 1), tag_loss_max_ft)` (900, 1200, 1500, 1800, 1800...).
  - Each Dodger `+ tag_bonus_ft * runner.tags_done`.
  - Cap every bank at `tag_money_max_ft`. Store each member's earnings for `view()`.
- The extra hunters (`tag_hunter_extra`) are not team members and have no bank.
- Classic: the bank is never used; nothing changes.

### 3.8 Bots

**Bot hunters, `TagHunters(BountyHunters)` in `live/tag_bots.py`.** Constructor
`TagHunters(world, cfg, starts, rng, board)`. Interface the game uses (fixed in task 2):
`on_tag_event(ev: TagEvent) -> None`, `scrubbers() -> list[int]`, plus everything
`BountyHunters` has.

- **Guard.** Every agent has a guard spot. `assign_guards(focus)` orders the open spots
  (not DRY) by distance from `focus` (the newest ping, or the spots' centroid at the start)
  and gives agent i the spot `order[i % len(order)]`, each agent to the nearest unassigned
  spot first (reuse `_assign`). An agent's target station is `spot.node`. Arrived there, it
  walks to a guard post `tag_guard_m` from the spot on the line to the station (the spot
  itself if the station is closer) and stands. `_search_target` returns the guard station
  instead of a random one.
- **Rotate.** On every ping (`on_pings` override), reassign guards with the ping as focus,
  so the spots nearest the Dodgers' last report are guarded first. Agents ride between
  spots with the normal RAPTOR journeys. If there are more agents than open spots, the
  extras keep the classic `on_pings` spread (chasers).
- **Retake.** On `tag_done`, the two agents nearest the spot (straight distance) switch to
  it: RAPTOR to `spot.node`, walk to `spot.pos`, and when on foot within `tag_radius_m / 2`
  they stand and appear in `scrubbers()` until the spot is OPEN or DRY. Scrubbing agents do
  not chase. On `tag_scrubbed` or `tag_dried` they go back to guarding (`assign_guards`).
- Chasing within `sight_radius_m` still overrides guarding, as today.
- `bots.py` may be refactored (task 6 only) so the subclass can hook in: split the per-agent
  body of `advance` into `_advance_agent(agent, index, t, dt, dodgers, step)` and give
  `_held_spot` a sibling hook `_post(agent, index, t) -> Point | None` (where to stand once
  idle at its station). Classic behaviour must not change (the existing bot tests prove it).

**Bot Dodger, `TagDodgerBot(BotDodger)` in `live/tag_dodger_bot.py`.** Same knowledge as
ADR 0019 (seen hunters, memory, nearest distance, own pings), plus the public spot states
and its team's tagging.

- **Pick a spot.** Candidates: OPEN or scrubbed spots no teammate bot is targeting (if all
  are taken, any OPEN spot). Score = RAPTOR arrival at `spot.node` from its nearest station
  (one `raptor()` call per plan) + walk time from the station to the spot + `GUARD_PENALTY_S
  = 240` per known hunter within 250 m of the spot + jitter `uniform(0, 60)`. Lowest wins.
- **Feint.** With `FEINT_PROB = 0.5`, and if at least two spots are candidates, first head
  for a decoy (the second best spot). Switch to the real target when within `FEINT_SWITCH_M
  = 700` of the decoy, after `FEINT_MAX_S = 120` timetable seconds, or right after its own
  ping. A new feint can happen for each new target.
- **Go.** RAPTOR journey to `spot.node` (same `Step` list as the base `_plan`, same safety
  checks), then a final walk `Step(spot.pos)` instead of a hiding spot.
- **Tag.** Within `tag_radius_m * 0.6` of the spot on foot: stop and set `traveller.hold =
  True`. If a seen hunter on foot comes within `FLEE_M` and the progress is under 2/3, let
  go and flee (base `_flee`); it retries later or picks another spot.
- **After.** On its own `tag_done`: let go, pick the next target among the other open
  spots, preferring ones far from the wet spot (the hunters converge there). If its tag was
  scrubbed, the spot is a candidate again.
- When the board is not there (classic), behave exactly like `BotDodger`.

### 3.9 Balance (`balance.py`, `cli.py`)

- `fare-dodger balance` gets `--mode classic|tags` (default: the config's mode). The
  variants file default becomes `configs/balance-tags.toml` in Tags and
  `configs/balance.toml` in classic (`--variants` still overrides). The chosen mode is
  applied to `cfg` before variants are read.
- `--district` and `--rounds` already exist; no change needed.
- Targets per mode: classic `TARGET = 0.45`, `STILL_MAX = 0.10` (unchanged); Tags
  `TAGS_TARGET = 0.50`, `TAGS_STILL_MAX = 0.0`. Tags score = `|won - 0.50| + 0.5 |day -
  night| + 10 x still win rate` (any still win dominates). `summarise` and `report` take
  the mode (or the target pair) as a parameter; the report header names the mode.
- `Outcome.escaped` keeps its CSV name but means "the Dodger side won" (Tags: `TAGGED`).
  `how` gains `"tagged"` and `"time up"`. New fields with defaults, at the end: `mode: str
  = "classic"`, `tags_done: int = 0`, `dried: int = 0`, `ended_min: float | None = None`
  (timetable minutes the round lasted). `read_outcomes` uses `row.get(...)` with defaults
  so old `rounds.csv` files still load.
- `round_minutes` uses `ended_min` when set, and the overhead per mode: classic `3 + 8`
  real s, Tags `tag_plan_real_s + 8`.
- `configs/balance-tags.toml`: `[base] mode = "tags"` and sweeps on the tunable keys only:
  `tag_hunter_extra = [1, 3]`, `tag_ping_every_s = [120, 270]`, `tag_guard_m = [40.0,
  140.0]`, `tag_min_gap_m = [400.0, 900.0]`, `tag_round_real_s = [140.0, 170.0]`.
- A Dodger standing still never tags, so it can only lose; the rules guarantee it, a test
  proves it on the fixture, and the spree reports it.

### 3.10 Client (minimal)

- New pure module `static/tags-core.js` (no DOM, Node-testable):
  - `spotStyle(spot) -> {fill, ring, icon, pulse}` per state (open white, scrubbed grey,
    tagging yellow pulse, wet blue drop with seconds, scrubbing blue pulse, dry dark paint).
  - `statusText(tags) -> string`, for example `"A ○  B 💧12  C ✓  D ○ · 1/2"`.
  - `holdHint(tags, role, touch) -> string | null`: "Hold Q to tag A", "Tagging A… 60%",
    "Hold Q to scrub B", touch variants without "Q".
  - `holdChanged(prevHere, here, holding) -> boolean`: whether a held key or button must be
    released (the spot went away), so app.js and touch.js share the rule.
- `app.js` (Tags only; classic draws exactly as today): spot markers on the map (DOM
  markers, shown in flat and toy views like the parcel markers), lettered dots on the
  minimap (both roles), a status line `#tag-line` under the round timer, a hint `#tag-hint`,
  hold key **Q** (keydown sends `hold on`, keyup and window blur send `hold off`), the
  countdown shown as a small top "Plan" banner in Tags (class `plan` on `#countdown`, map
  stays visible), a menu row "Mode: Tags | Classic" (remembered in localStorage
  `fare-dodger-mode`, default Tags, sent as `mode` in `create` and `solo`), the mode in the
  lobby, `tagged` plays the escape sound, and the bank line in the result screen.
- `touch.js`: a hold button (`ctx-btn tag`) next to ticket and coffee, shown when
  `tags.here` is set or while it is held; pointerdown sends `hold on`, pointerup, cancel and
  leave send `hold off`; a progress ring like the sprint stamina; released by the existing
  `releaseHooks` on screen lock and page hide.

### 3.11 Rejected alternatives

- **A nested `TagsConfig` model**: balance variants, district rules and `model_copy(update=)`
  are flat; nesting would need dotted keys everywhere.
- **Code default `mode = "tags"`**: would flip every existing test and the phase 1 tools to
  Tags; the live.toml switch gives the same server default with no churn.
- **Reusing `duration_minutes`, `hunter_extra`, `ping_every_s` for Tags**: tuning Tags would
  then move classic numbers.
- **A single bomb site (CS style)**: four spots and two tags give feints and rotations a
  point; one site turns into camping.
- **Wet tags finishing after the timer** (CS defuse rule): fairer at the buzzer but needs a
  round clock extension in `_advance`, the snapshot and the client; left as open question 1.
- **Pure farthest point sampling for spots**: always picks the district's corners, so every
  round looks the same.
- **Per-team money**: CS pays per player, and a per-player bank makes the tag bonus mean
  something.
- **Bots inside `bots.py` and `dodger_bot.py`**: subclasses in new files keep classic bots
  untouched and let the two bot tasks run in parallel.

## 4. Tasks

Every task: write the tests first, then the code. Before committing, run on macOS (zsh):

```sh
uv run ruff check && uv run ruff format --check && uv run mypy && uv run pytest -q
node --test tests/js/          # tasks that touch static/
```

One Conventional Commit per task. Add a line to `CHANGELOG.md` `[Unreleased]` only in task
13, so no two tasks share that file. Keep classic tests green and unchanged except where a
task says so.

### Task 1. Config keys and the pure Tags rules (`tags.py`)

- Files: `src/fare_dodger/config.py`, `src/fare_dodger/live/tags.py` (new),
  `configs/live.toml`, `tests/test_tags.py` (new).
- Steps:
  1. Add `mode` and every `tag_*` field of 3.1 to `LiveConfig` with `Field` bounds (gt 0 for
     times and radii, ge 0 for money, `tag_spots` 2 to 6) and short `#:` comments. Add the
     properties of 3.1 and make `end_seconds` and `n_hunters` mode-aware.
  2. In `configs/live.toml` `[live]`, add a commented "Tags mode" block with every new key at
     its code default, and `mode = "classic"` for now (task 13 flips it).
  3. Write `tags.py`: `SpotState`, `Spot`, `Holder`, `TagEvent`, `TagBoard`, `pick_spots`,
     `tag_starts`, constants `DODGER_SPOT_GAP_M = 300.0`, `EDGE_SHARE = 0.25`. It imports
     only `config`, `world`, `landmarks` (for `Landmark`), `routing.raptor`. No import of
     `game.py`.
- Tests (`tests/test_tags.py`, synthetic holders, fixture `World` from `conftest`):
  board transitions of every row of the table in 3.4; cancel when the holder leaves; second
  Dodger cannot take over; scrub before dry on a tie; dried during a scrub; scrubbed spot
  can be tagged again; DRY is final; `won` at 2; events carry letter and position.
  `pick_spots`: build a fresh `World` and set `world.landmarks` to hand-made `Landmark`s
  (some over 500 m from any station, which are never picked); the gap is respected when
  possible; same seed gives the same spots, letters are clockwise from north; the fixture
  without landmarks falls back to station spots. `tag_starts`: Dodgers share one node; no
  hunter node is reachable within 4 minutes when the fixture allows it. Config: `LiveConfig()`
  keeps classic `end_seconds`; `LiveConfig(mode="tags")` ends after `round(150 * 9)` s;
  `n_hunters` per mode.
- independent

### Task 2. Tags rounds in `LiveGame`

- Files: `src/fare_dodger/live/game.py`, `src/fare_dodger/live/tag_bots.py` (new, stub),
  `src/fare_dodger/live/tag_dodger_bot.py` (new, stub), `tests/test_tags_game.py` (new).
- Steps:
  1. Stubs: `class TagHunters(BountyHunters)` with `__init__(world, cfg, starts, rng,
     board)` storing `board`, `on_tag_event(ev) -> None` (no-op), `scrubbers() -> list[int]`
     (returns `[]`). `class TagDodgerBot(BotDodger)` with no override. Docstrings say tasks
     6 and 7 fill them.
  2. In `LiveGame`: `Status.TAGGED`, `Status.TIME_UP`; `self.tags`; Tags starts and spots
     (3.2, 3.3); no packages in Tags; `cfg.extra_hunters`, `cfg.ping_s` (also in `_ping`);
     `_new_dodger_bot`; `Traveller.hold`, `hold_anchor`; `Runner.tags_done`; `set_hold`;
     `_step_tags(h)` with eligibility (3.5) feeding `TagBoard.step(h / time_scale, ...)`;
     events with `Event.data` and the audience rules; `on_tag_event` to the bots; win and
     time-up endings; `result()`, `won()`, `summary()` for Tags; `make_bot` clears `hold`.
  3. Do not touch `snapshot()` yet beyond what keeps it running (task 3 adds the block).
- Tests (`tests/test_tags_game.py`, fixture world, `LiveConfig(mode="tags",
  inspected_share=0.0)`, hunters removed as in `test_live.py::solo_game` unless a test needs
  them): four spots A to D; Dodgers start together; holding 3 real s
  (`game.step(cfg.time_scale * 3.1)`) at a spot makes it wet and every human gets
  `tag_done` with `data["spot"]`; a direction key or a move cancels (`tag_cancelled`);
  boarding cancels; 15 s later `tag_dried`; two dried ends with `TAGGED`, `won()` true for
  the Dodger and `result() == (1, 0)`; a human hunter holding 3 s at a wet spot scrubs it;
  a hunter on foot within `catch_radius_m` catches a Dodger who is tagging; the clock ends
  with `TIME_UP` and the hunters win; **a still Dodger with the stub bot hunters never
  wins** (play 5 seeds to the end: status is `CAUGHT` or `TIME_UP`); no packages; the hunter
  count is Dodgers + `tag_hunter_extra`; `tag_started` reaches Dodgers only. Classic: the
  existing `tests/test_live.py` and `tests/test_online.py` pass untouched.
- depends on: 1

### Task 3. Snapshot: spots, states and event data

- Files: `src/fare_dodger/live/game.py`, `tests/test_tags_snapshot.py` (new).
- Steps: add `"mode"` and `"tags"` to `snapshot()` exactly as in 3.6 (visibility rules,
  `here`, `scrubbed` label, rounding: progress 2 decimals, `wet_left_s` 1 decimal,
  `distance_m` whole metres); events as `{"kind", "text", **data}`.
- Tests: a classic snapshot has exactly the keys it had before plus `mode` and `tags`
  (write the expected key set into the test); Tags: five spot fields per state; a hunter
  sees a tagging spot as open with no `by`; the Dodger sees progress; `here` is `tag` for a
  Dodger at an open spot and `scrub` for a hunter at a wet one; `scrubbed` shows for 5 s
  after a scrub then `open`; a `tag_done` event in the snapshot has `spot`, `pos`, `by`;
  after the round, hunters see everything.
- depends on: 2

### Task 4. Server: mode per room, plan phase, hold

- Files: `src/fare_dodger/live/server.py`, `tests/test_tags_server.py` (new).
- Steps: `Room.mode`; `mode` in `create` and `solo` hellos, lobby and `room_view`;
  `match_cfg` with the mode; `hold` action, `ACTION_TYPES` and `is_real_input`; hold
  cleared on close; freeze from `match.game.cfg.start_freeze_s`; allowed actions during the
  freeze per mode; `"plan"` in the server snapshot. Update the module docstring's protocol
  list (hellos, `hold`, `plan`).
- Tests (TestClient, `LiveConfig(seed=5)`, fake `clock` as in `tests/test_live_resume.py`):
  `solo` with `mode: "tags"` gives `freeze_s` near 8 and `plan: true`; a `ticket` during the
  plan phase buys a ticket (Dodger at its start station; check `match.game` state through
  `app.state.rooms`); `use` during the plan phase is still ignored; `hold` on and off reach
  `traveller.hold`; `mode: "classic"` and no mode (cfg default classic) keep the 3 s
  countdown; the lobby shows the mode; `hold` with `on: true` resets the idle clock and
  `on: false` does not. The existing countdown test in `test_live.py` passes untouched.
- depends on: 2

### Task 5. Match: money carries over in Tags

- Files: `src/fare_dodger/live/match.py`, `tests/test_tags_match.py` (new).
- Steps: `bank`, loss streaks, seat keys, start money per runner in `_new_game`, pay in
  `update()` (3.7), `"mode"` and `"money"` in `view()`. Update the module docstring.
- Tests: finish rounds by setting the game's status and result directly (as
  `tests/test_live.py::finish_round` does): a winner gets 1500, a loser 900 then 1200,
  1500, 1800, 1800; the streak resets on a win; 300 per `tags_done`; leftover money carries
  into the next round's `traveller.money`; the cap at 6000; humans keyed by pid survive a
  side switch; classic matches never touch money (`traveller.money == start_money_ft`
  every round).
- depends on: 2

### Task 6. Bot hunters guard, rotate and scrub

- Files: `src/fare_dodger/live/tag_bots.py`, `src/fare_dodger/live/bots.py` (refactor
  hooks only), `tests/test_tag_bots.py` (new).
- Steps: implement `TagHunters` as in 3.8; refactor `BountyHunters.advance` into
  `_advance_agent` and add `_post` if needed, with no classic behaviour change.
- Tests: at the start every open spot has a guard when agents are at least the spots; after
  a ping the guard order follows the ping; after `tag_done` the two nearest agents go to the
  spot, stand within half the radius, and `scrubbers()` lists them; a full Tags round with a
  human Dodger who tags one spot and stands still ends with that spot scrubbed or the Dodger
  caught; scrubbers do not chase; the classic bot tests in `tests/test_live.py`
  (`test_bot_hunters_*`) pass untouched.
- depends on: 2

### Task 7. Bot Dodger picks spots, feints and tags

- Files: `src/fare_dodger/live/tag_dodger_bot.py`, `src/fare_dodger/live/dodger_bot.py`
  (small hooks only if needed), `tests/test_tag_dodger_bot.py` (new).
- Steps: implement `TagDodgerBot` as in 3.8.
- Tests: with no hunters, a bot Dodger tags at least two spots and the round ends `TAGGED`
  (fixture, several seeds); a feinting bot (force `FEINT_PROB = 1.0` via monkeypatch) heads
  for the decoy first then tags another spot; two bot Dodgers pick different spots; a seen
  hunter close by makes it let go early in a tag; in classic a `BotDodger` round plays as
  before (`tests/test_live.py::test_bot_dodger_*` pass).
- depends on: 2

### Task 8. Balance sprees for Tags

- Files: `src/fare_dodger/live/balance.py`, `src/fare_dodger/cli.py`,
  `configs/balance-tags.toml` (new), `tests/test_balance_tags.py` (new).
- Steps: as in 3.9: `--mode`, the variants default per mode, the Tags target and score,
  new `Outcome` fields and `how` values, `read_outcomes` defaults, `round_minutes` overhead
  per mode. `lengths` keeps working for both modes.
- Tests: a Tags batch on the fixture (`LiveConfig(mode="tags")`, 3 rounds) gives `how` in
  {tagged, time up, on foot, same vehicle} and the still Dodger never wins; the Tags score
  punishes any still win; an old `rounds.csv` without the new columns still loads;
  `configs/balance-tags.toml` is valid (`read_variants`); `--mode` picks the right default
  variants file (unit-test the resolver, not a full CLI run). `tests/test_balance.py` passes
  untouched.
- depends on: 2

### Task 9. Tune Tags with sprees (real data)

- Files: `src/fare_dodger/config.py` (tag defaults only), `configs/live.toml` (the same
  values), `configs/balance-tags.toml`, `src/fare_dodger/live/tag_bots.py` and
  `src/fare_dodger/live/tag_dodger_bot.py` (module constants only),
  `docs/overnight/tags-balance.md` (new: the spree tables and what was changed).
- Steps:
  1. Check the data: `ls data/osm/inner-pest/landmarks.json`. The four default balance
     districts are downloaded on this machine.
  2. Measure: `uv run fare-dodger balance --mode tags --only baseline --rounds 10 --workers 7
     --out results/tags-probe`. Pick `--rounds` so that (variants x 4 districts x rounds x
     2 Dodgers) finishes in under 20 minutes at the measured speed.
  3. Spree 1: all variants of `configs/balance-tags.toml`, `--out results/tags-spree-1`.
  4. Keep a variant only if it beats the baseline by more than the 95% interval. Aim for
     45 to 55% Dodger wins, still at 0%, day and night within 15 points. Levers in this
     order: `tag_hunter_extra`, `tag_ping_every_s`, `tag_guard_m`, `tag_min_gap_m`,
     `tag_round_real_s` (140 to 170), then the bot constants (`GUARD_PENALTY_S`,
     `FEINT_PROB`, scrubber count). Never change the owner's fixed numbers (3.1).
  5. At most four sprees, each under 20 minutes (`--district` and `--rounds` to cut).
     Write the chosen numbers into `config.py` and `live.toml` (they must stay equal) and
     run pytest.
  6. Write `docs/overnight/tags-balance.md`: each spree's command, time and the summary
     table (copy from `results/tags-spree-N/summary.md`), and the final values. If 45 to
     55% is not reached, say so and keep the closest variant.
- Tests: the full suite stays green; a still Dodger never won in any spree.
- depends on: 6, 7, 8

### Task 10. Pure client helpers for Tags

- Files: `src/fare_dodger/live/static/tags-core.js` (new), `tests/js/tags.test.mjs` (new).
- Steps: `spotStyle`, `statusText`, `holdHint`, `holdChanged` as in 3.10, with plain ES
  module exports and no browser globals (like `touch-core.js`).
- Tests (`node --test tests/js/`): every state has a style; the status line for a sample
  `tags` block from 3.6; hints for a Dodger at an open spot, while tagging with progress, a
  hunter at a wet spot, touch wording, and `null` when `here` is null; `holdChanged` releases
  when `here` goes null.
- independent

### Task 11. Client: Tags on the map, keys and menu (desktop)

- Files: `src/fare_dodger/live/static/app.js`, `src/fare_dodger/live/static/index.html`,
  `src/fare_dodger/live/static/style.css`.
- Steps: everything in the app.js bullet of 3.10. Hide all Tags UI when `s.mode !== "tags"`
  and clear spot markers in `clearDynamic`. Pass `tag: s.tags?.here ?? null` to
  `touch?.context(...)` (ignored until task 12). Update the menu's how-to-play list with one
  line on Tags. Add Q to the keyboard help bar (shown in Tags only).
- Tests: `node --test tests/js/` stays green. Manual check, then note it in the commit
  body: `uv run fare-dodger play --open`, play a Tags solo as Dodger (tag a spot, watch the
  status line, hold Q) and a classic solo (looks as before).
- depends on: 3, 4, 10

### Task 12. Touch: hold button

- Files: `src/fare_dodger/live/static/touch.js`, `src/fare_dodger/live/static/touch-core.js`
  (only if a small pure helper is needed), `src/fare_dodger/live/static/style.css` (touch
  rules), `tests/js/touch.test.mjs`.
- Steps: the touch bullet of 3.10, using `holdChanged` from `tags-core.js`; extend
  `context()` with `tag`; update `HELP_TEXT`.
- Tests: `node --test tests/js/` (add a test for any new helper). Manual check in a phone
  emulation (Chrome device mode): the button shows at a spot, the ring fills, lifting the
  finger cancels.
- depends on: 11

### Task 13. ADR, docs and Tags as the default

- Files: `docs/decisions/0021-tags-mode.md` (new), `configs/live.toml` (`mode = "tags"`),
  `tests/test_live.py` (`test_live_toml_matches_code_defaults` also resets `mode` to
  `"classic"`, with a comment), `README.md` (how to play, settings), `CHANGELOG.md`
  (`[Unreleased]`: Added Tags mode), `docs/plan.md` (phase 2 progress line).
- Steps: write the ADR with Status (accepted), Date, Context, Decision (rules and numbers,
  spots and starts, economy mapping from ADR 0013, protocol, bots, balance results from
  `docs/overnight/tags-balance.md`), Consequences, Alternatives (3.11). Flip the default.
- Tests: full suite; a Tags solo over the WebSocket now starts without a `mode` in the hello
  (add one assertion to `tests/test_tags_server.py` using `live_config(LIVE_TOML)`).
- depends on: 3, 4, 5, 9, 11, 12

## 5. Test plan

- **First:** `tests/test_tags.py` (task 1) pins the state machine on synthetic holders, so
  every later task builds on proven rules.
- **Rules in the game** (task 2): hold, cancel by move, cancel by boarding, wet, dry,
  scrub, scrub race, catch while tagging, win at two, time up, still Dodger always loses.
- **Snapshot** (task 3): field shapes and visibility per side; classic key set unchanged.
- **Server** (task 4): plan phase length and allowed actions, hold message, mode per room,
  classic countdown unchanged.
- **Match** (task 5): the pay table, streaks, carry-over, cap; classic money untouched.
- **Bots** (tasks 6, 7): guard, rotate, retake; pick, feint, tag, flee. Bounded loops
  (always step to the end of the round), several seeds, no flaky timing.
- **Balance** (task 8): Tags outcomes, score, CSV back-compat.
- **JS** (tasks 10, 12): `node --test tests/js/`.
- **Edge cases:** a district without landmarks (station spots); spots closer than the gap
  in a small network; a Dodger tagging next to a bus stop while waiting; two Dodgers at
  one spot; a tag drying in the same substep as the last catch (Dodgers win, since tags run
  first); a hunter who leaves mid-scrub (bot takes over with no hold); a solo pause during
  the plan phase (existing pause logic shifts `frozen_until`).
- **Fixtures:** none new on disk. Tests build landmarks in code (`Landmark(name, kind,
  pos)`) on a fresh `World(timetable, fixture_network_config.area)`, never on the
  module-scoped `world` fixture, so they do not leak.

## 6. Risks

- **Classic regressions.** Shared code (`end_seconds`, `n_hunters`, freeze, snapshot,
  events) changes. Mitigation: code default stays classic, mode-aware properties, the
  untouched classic tests, and the classic snapshot key test.
- **Bot strength drives balance.** If the bots are weak, sprees tune the wrong thing. Task
  9 may adjust bot constants; the ADR must say the rate is bot against bot, as ADR 0019
  does. 2v2 and 3v3 are not measured.
- **Performance.** `TagDodgerBot` plans with one `raptor()` per decision (as today) and
  `tag_starts` runs one `reachable()` per round. `pick_spots` is O(candidates x spots).
  Watch spree speed in task 9; if a round gets much slower than classic, cache the RAPTOR
  result per replan.
- **Spots in odd places.** A landmark snapped to a street can be inside a park or behind
  water; spots use `place_landmarks` output, which already avoids water and keeps street
  points. Real-data check in task 9 (look at a few `summary.md` rounds, or print the spot
  names for Inner Pest).
- **Start station far from its stops.** Dodgers start at `node_xy`, which can be more than
  `board_radius_m` from a merged station's stops, so a ticket in the plan phase may fail.
  Task 4's test checks it on the fixture; if real data shows it, start at the nearest stop
  point instead (follow-up).
- **Money exploits.** Carry-over plus a cap; hunters cannot spend. Low risk.
- **Client cache.** `tags-core.js` is a new module imported by `app.js`; a stale cached
  `app.js` keeps working (classic) until reload. No build step.
- **Deployment.** No data migration. Old `rounds.csv` files load. Deploy with
  `./deploy/update.sh` after merge (owner's step). Rooms in progress are dropped by the
  restart, as with any update.
- **Rollback.** Set `mode = "classic"` in `configs/live.toml` and redeploy; the menu can also
  pick Classic. A full revert is one merge commit.

## 7. Open questions (decided defaults, so the overnight run is not blocked)

1. **Wet tag at the buzzer.** Decided: the timer ends the round and a wet tag does not count.
   Alternative: let the round run on until wet tags dry or are scrubbed (CS defuse rule).
2. **Tag bonus.** Decided: 300 Ft per finished tag (`tag_done`) to its tagger, even if it
   is scrubbed later. Alternative: only for tags that dry.
3. **Money cap.** Not in the spec; decided 6000 Ft (`tag_money_max_ft`), so a long winning
   run cannot buy every ticket forever.
4. **Hold key.** Decided Q (E and Space are "use"; the later context action button can
   merge them).
5. **Scrubbed spots.** Decided: open again at once, "scrubbed" is only a 5 s label, no
   cooldown.
6. **Pings in Tags.** Decided: kept, every 180 timetable s to start with, tuned in task 9.
7. **Seat money when a human leaves.** Decided: humans are keyed by pid, so a bot taking
   the seat starts from the bot slot's bank (or the start money).
8. **Balance with more Dodgers.** The spree plays 1v1 only. Should a `--dodgers 2` option
   be a follow-up issue?
