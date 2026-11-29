# 0021: Tags mode

- Status: accepted (balance below target, see Consequences)
- Date: 2026-11-29

## Context
Classic rounds are catch or escape. The owner wanted a second mode with an objective, so a
Dodger has a reason to stay near the Bounty Hunters instead of only running. The plan is in
[docs/plans/02-tags.md](../plans/02-tags.md). Balance numbers are in
`docs/overnight/tags-balance.md`.

## Decision
**Rules.**
- Each round has 4 spots (A to D), on landmarks or stations. A Dodger on foot stands within
  `tag_radius_m` (30 m) of an open spot and holds still for 3 real seconds (hold key or the
  touch button) to tag it.
- A tag stays wet for 15 real seconds, then dries. Hunters can scrub a wet tag by holding
  still at the spot for 3 real seconds. A scrubbed tag is gone and the spot is open again.
- The Dodgers win when 2 tags (`tags_to_win`) are dry at the same time. The hunters win by
  catching every Dodger or when the round clock runs out (2:30 real time, 8 s plan phase
  before it). During the plan phase a Dodger can move, hold, buy a ticket or a coffee and
  ping, but not board.
- Hunters see a spot being tagged as plain "open". Hunters are Dodgers + 0, so one hunter per
  Dodger. Hunters learn the Dodgers' positions every 600 timetable seconds.
- Money: the winning team is paid 1500 Ft, the losing team 900 Ft plus 300 Ft per further loss
  in a row (cap 1800 Ft), and a Dodger who finished a tag gets a 300 Ft bonus. Carried money
  is capped at 6000 Ft.
- Classic stays. The menu defaults to Tags, and the server default is Tags
  (`mode = "tags"` in `configs/live.toml`). The code default `LiveConfig.mode` stays
  `"classic"`, so tests and the simulator keep the old behaviour. A room or solo game can pick
  either mode.

**Lead decisions made overnight without the owner.**
- The spots lie in a compact area: `tag_area_m` = 500 m around a centre station drawn from the
  round seed. The Dodgers start together at the edge of that area (1 to 1.5 times
  `tag_area_m` out) instead of spread over the whole district. Hunters keep the old start
  rule (near the middle, at least 4 minutes away).
- A tag that is still wet when the buzzer sounds does not count.
- The tag bonus is paid at the finish, even if the tag is scrubbed later.
- The money cap is 6000 Ft.
- Pings are kept at 600 s (rarer than classic).
- One hunter per Dodger (`tag_hunter_extra = 0`).
- The bot Dodger's `FEINT_PROB` is 0 (the decoy trip cost minutes and the bot was already
  late).

## Consequences
**Balance is below target.** Aim: the bot Dodger side wins about 50% (45 to 55%), day and
night alike, and standing still never wins. Final measurement (240 bot Dodger rounds, 4
districts, 150 s round): Dodger side wins **37% (95% CI 31 to 43%)**, day 39%, night 32%,
standing-still 0%. The standing-still rule is met. The 50% target is not.

What was tried, in 8 sprees (all in `docs/overnight/tags-balance.md`):
- Sprees 1 to 4, spots spread over the whole district: no allowed lever beat 11%
  (hunter extra, ping interval, guard distance, min gap, round 140 to 170 s, radius,
  feint off). The first tag took 5 to 12 minutes of the 22.5 minute round.
- Spree 5 to 7, the compact area: area 600 m gave 31%, 500 m gave 34%, 400 m 28%, 700 m 22%,
  1200 m 9%. More hunters hurt at every size. Rarer pings and a longer round helped a little
  (up to 42% in a 160 round probe).
- Spree 8, finalists with 240 rounds each: a plateau at 37 to 39% (round 150, 160 and 170 s,
  ping 600 and 900 s, guard 25 and 40 m). Area 450 (32%), area 600 (35%) and a smaller gap
  (29%) were worse.

**Options left for the owner.**
1. Sweep the bot's own constants (`GUARD_PENALTY_S`, `HOLD_SHARE`, scrubbers per spot, and
   the feint). The bot work was only lightly tuned.
2. `tags_to_win = 1`. It gave 56% (day 64%, night 37%) on the old, spread-out spot rule, so
   it would likely overshoot now, and it changes a fixed number.
3. A longer round. 300 s gave 37% on the old rule.

Also: the numbers are for bot Dodgers. Human Dodgers may do better or worse, so tune after
playtests.

## Alternatives
- Keep spots spread over the whole district and tune the levers: rejected, 11% at best.
- Make Tags the only mode: rejected, classic stays selectable and is the code default.
- Hunters at Dodgers + 2 as in classic: rejected, more hunters lowered the Dodger win rate at
  every area size.
