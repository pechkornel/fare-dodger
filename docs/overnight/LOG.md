# Overnight log, 2026-11-29

One entry per feature: result, time, what broke, what fixed it, fix rounds.

## Phase 0 (about 02:00)

- main at ebfe432 (merge of PR #50, feat/mobile-play). VERIFY green on main: ruff and format
  clean, mypy clean (79 files), pytest 340 passed, node --test 6 passed.
- Created and pushed `overnight/2026-11-29` from main.
- The LICENSE change in the working tree was only the stray blank first line, so it was
  discarded with `git restore` (nothing to commit).

## Feature 0: housekeeping (01:55 to 02:10)

- Result: done, merged (177deef).
- CHANGELOG: everything under [Unreleased] had shipped in the v0.3.0 release commit, so all
  of it moved under `[0.3.0] - 2026-11-29` (not only the mobile-play lines). No tag created.
- Deleted `.git/stale-maintenance-lock-claude`; pruned the toon-3d worktree (its `data` was
  only a symlink to the main data dir).
- Built with 4 implementers (tasks 1, 2, 3 in parallel, then 4 and 5). No fix rounds.
- Review: code review found no bugs. Security review found one medium (pre-existing): the
  default trusted proxies covered every private range, so behind the Docker published port
  any local or LAN client could set `CF-Connecting-IP`. Fixed: the tunnel gets a fixed address
  in a fixed compose subnet and is the only trusted proxy by default, plus a regression test.
- No designer step: no UI change.
- What broke: task branches tracking `origin/<feature>` make `git branch -d` refuse after a
  local fast-forward; deleted with `-D` after checking they are ancestors of HEAD. Ruff in
  the main checkout also formats agent scratch scripts under the git-ignored `results/`.

## Usage limit stall (about 02:30 to 09:25)

- All four running agents (view-bugs sweep, Tags desktop client, Tags tuning, feature 3 plan)
  stopped at the 5-hour usage limit. Nothing woke the run after the reset at 02:50; it
  continued at 09:25 when the session was prompted again. Work in the worktrees was kept and
  the agents were resumed where they stopped.
- State at the stall: feature 0 merged. Feature 1 tasks 1 to 6 merged on `fix/view-bugs-2`
  (task 0 sweep, 7 and 8 open). Feature 2 tasks 1 to 8 and 10 merged on `feat/tags`
  (9, 11, 12, 13 open).

## Feature 2: Tags objective mode (02:10 to 02:30, then 09:25 to about 11:30)

- Result: done, merged ahead of feature 1 (view bugs was still in its sweep; the two touch
  different code, and merging first let feature 3 start). Balance is partial: 37% bot Dodger
  wins against the 50% aim.
- Built with 13 implementer tasks (1 and 10 in parallel, then 3 to 8 in parallel, then 9, 11,
  12, 13), a test-engineer pass (17 edge tests, no bugs found) and two fix rounds.
- Balance: the first tuning gave 11% because the spots spread over the whole district and the
  Dodgers started at its edge. Lead decision: spots in a compact area (`tag_area_m` 500 m)
  with the Dodgers at its edge. Eight sprees in all, each about 2 minutes; still Dodger 0 wins
  everywhere. Final 37% (CI 31 to 43%), day 39%, night 32%. Details in
  `docs/overnight/tags-balance.md` and ADR 0021.
- Review: 2 high (the ping interval came from the server config, so a classic room under a
  Tags server showed the wrong ping bar; a hunter could see a tag start because the
  "scrubbed" label flipped early), 3 medium, cheap lows. All fixed with regression tests in
  fix round 1.
- Look: the plan banner never hid in Tags (CSS specificity), the phone banner covered the stop
  sheet, spots were invisible at the default zoom and looked like stations. Fixed in round 2
  (pins, edge arrow to the nearest useful spot, bank line, goal text).
- What broke: round 1 and round 2 ran in parallel and both added exports to `tags-core.js`, so
  the rebase conflicted in the import lines and the test file; resolved by hand (union of the
  imports, both test blocks). The usage limit stalled the run from about 02:30 to 09:25.
- Fix rounds: 2 (plus 1 balance re-tune).

## Feature 1: view bugs (01:58 to 02:30, then 09:25 to about 12:20)

- Result: done, merged after Tags. Before and after shots in `docs/design/view-bugs.md`.
- Fixed: trees off water, roads, rail and houses (tree mask, plus a guard so the mask is only
  built when a park has unseen spots); street, station and place names above the 3D town;
  underground metro drawn thin and dashed (map and minimap); straight fallback hops of street
  modes rerouted over a bridge; desktop toast stack 3 for 5 s (was 5 for 6 s), from the sweep.
- Sweep: 6 districts with full OSM layers, 124 before and 125 after shots. Not bugs: the bus
  over the Chain Bridge (true GTFS shape), "Round lost!" (the idle sweep Dodger is caught),
  the phone zoom (a sweep tool bug, fixed in the tool only).
- Review: no high. 2 medium fixed with regression tests (the reroute also moved HÉV and ferry
  hops onto streets; the tree mask was rebuilt on every scan). Security: 2 low (backlog).
- Look: the after sweep plus a browser smoke check of the tree guard (trees in parks, none
  on the river, planting after panning).
- What broke: the before sweep agent's game server was likely killed by another agent's
  `pkill -f "fare-dodger play"`; two districts are drawn bigger than their downloaded OSM
  layers, so the sweep shrank them; merging the overnight branch (with Tags) into the
  feature branch conflicted in two import blocks (resolved by keeping both).
- Fix rounds: 1.

## Feature 3: first minute and visual instructions (11:30 to about 13:30)

- Result: done, all items built, core and optional (tracker, context action button, alert
  banners with sounds, lettered 3D beacons, suggested RAPTOR route with "leaves in" label and
  edge arrows, start banner with fly-over, a 60 s guided tutorial, how-to-play cards per side,
  round-end recap minimap). ADR 0022.
- Built with 13 implementer runs (server and pure helpers in parallel, then the client chain),
  a test-engineer pass (34 Python and 17 node tests, no bugs found), and three fix rounds.
- Review: 3 medium from code review (a hold release could fire a click action; the fly-over
  never reset between matches; an off-hint ride recomputed the route every second) and 1
  medium from security (route lookups on the event loop, now a shared budget of 20 a second;
  measured 1.3 ms median, 6.8 ms max per lookup).
- Look: 2 high (the action button offered a ticket or a ride on a walk-only route; the phone
  coach covered the stop sheet) and 9 medium (arrows for on-screen spots and on HUD parts,
  the phone alert over the HUD, Tags cards in Classic, an unreadable recap, match chrome in the
  tutorial, and more). A real bug found on the way: the route vanished for up to a second after
  the target spot dried.
- Final smoke check of the merged client: no page or console errors in 10 runs; one phone
  overlap (alert banner over a differently worded toast) fixed with a test.
- What broke: two parallel client fix rounds both edited the toast line and the reset spots in
  `app.js`; the rebase conflicted three times and was resolved by keeping both changes. A
  plan doc with a python code block failed `ruff format --check` (now a Gotcha).
- Fix rounds: 3 (server, client A and B in parallel, one small follow-up).

## Close (about 13:45)

- Feature 4 (backlog items) not started, to finish cleanly after the usage stall.
- Final smoke check of the merged branch: 11 runs (menu, tutorial with Skip, Tags as Dodger and
  as Bounty Hunter, classic, a zoomed view-bug check), desktop and phone, no page or console
  errors, no OSM download.
- Docs: README, CHANGELOG (view bug lines that had merged into `[0.3.0]` moved back out), plan,
  CLAUDE.md counts, 8 screenshots, `docs/overnight/REPORT-2026-11-29.md`.
- VERIFY on the branch: ruff clean, format 145 files, mypy 105 files clean, pytest 649 passed,
  node 165 passed.
