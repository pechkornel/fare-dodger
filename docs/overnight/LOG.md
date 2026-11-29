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
