# Tags balance (task 9)

Part 1 (sprees 1 to 4) found that no allowed lever reaches 50% while the spots are spread over
the whole district. Part 2 (sprees 5 to 8, at the end) adds `tag_area_m` and holds the final
values, which replace the part 1 values.

All sprees: `FARE_DODGER_DATA_DIR=<main checkout>/data`, `--mode tags --rounds 40 --workers 5`,
default districts (Inner Pest, Buda: Castle & Gellert, Arpad hid: Obuda & Angyalfold, Kispest
& Kobanya-Kispest), so 160 bot-Dodger rounds and 160 standing-still rounds per variant. No
downloads. Output under `results/tags-spree-N/` (git-ignored). Speed on 5 workers: about 6
rounds per second, so the probe (10 rounds, 1 variant) took 14 s and spree 1 (11 variants)
took 1 min 49 s. Sprees 2 to 4 each had 6 to 7 variants and ran in about the same time or less
(not timed separately); all far under the 20 minute limit. 4 sprees used.

## Result in one paragraph

The target of about 50% Dodger wins is NOT reached with the levers the plan allows. Best
allowed combination: 11% (7%-16%), day 13%, night 4%. A standing-still Dodger won 0 times in
every spree (target met). Cause: the 4 spots are picked at random over the whole district and
the Dodger starts at the edge, so the first tag takes about 5 to 12 minutes of the 22.5 minute
round (25.5 at 170 s) and the second spot is usually 2 to 3 km away. About two thirds of baseline rounds
end with no tag at all. Spree 4 (informational, changes owner-fixed numbers) shows what would
work: `tags_to_win = 1` gives 56% (day 64%, night 37%); longer rounds (300 s) give 37%.

## Spree 1: one lever at a time (old bot, FEINT_PROB 0.5)

Command: `uv run fare-dodger balance --mode tags --rounds 40 --workers 5 --out results/tags-spree-1`
(variants: `configs/balance-tags.toml`). Time 1 min 49 s. Round length is fixed at the
configured value (22.5 min at 150 s). Baseline 2%.

160 rounds per variant on Inner Pest, Buda: Castle & Gellért, Árpád híd: Óbuda & Angyalföld, Kispest & Kőbánya-Kispest; seed 1; 106s.

Tags: the bot Dodger should win (tag enough spots) in 50% of rounds; a Dodger standing still must never win. Score = |won - target| + 0.5 x |day - night| + 10 x standing-still win rate (lower is better).

| # | variant | escaped (95% CI) | day | night | still | catch min | rides | fines | score |
|---|---|---|---|---|---|---|---|---|---|
| 1 | baseline | 2% (1%-6%) | 4% | 0% | 0% | 17.0 | 1.7 | 0.22 | 0.493 |
| 2 | tag_hunter_extra=1 | 2% (1%-6%) | 4% | 0% | 0% | 16.7 | 1.7 | 0.22 | 0.493 |
| 3 | tag_ping_every_s=270 | 2% (1%-6%) | 4% | 0% | 0% | 17.0 | 1.7 | 0.21 | 0.493 |
| 4 | tag_guard_m=40.0 | 2% (1%-6%) | 4% | 0% | 0% | 16.5 | 1.7 | 0.21 | 0.493 |
| 5 | tag_guard_m=140.0 | 2% (1%-6%) | 4% | 0% | 0% | 16.8 | 1.6 | 0.22 | 0.493 |
| 6 | tag_round_real_s=140.0 | 2% (1%-6%) | 4% | 0% | 0% | 16.8 | 1.6 | 0.19 | 0.493 |
| 7 | tag_round_real_s=170.0 | 2% (1%-6%) | 4% | 0% | 0% | 17.6 | 1.8 | 0.27 | 0.493 |
| 8 | tag_ping_every_s=120 | 2% (1%-5%) | 3% | 0% | 0% | 16.9 | 1.6 | 0.21 | 0.494 |
| 9 | tag_min_gap_m=900.0 | 2% (1%-5%) | 3% | 0% | 0% | 15.6 | 1.7 | 0.23 | 0.494 |
| 10 | tag_min_gap_m=400.0 | 1% (0%-4%) | 2% | 0% | 0% | 16.8 | 1.6 | 0.18 | 0.496 |
| 11 | tag_hunter_extra=3 | 1% (0%-3%) | 1% | 0% | 0% | 15.5 | 1.6 | 0.21 | 0.498 |

No single lever beat the baseline beyond the interval. All between 1% and 2%.

## Spree 2: combinations (old bot)

Command: `uv run fare-dodger balance --mode tags -v configs/balance-tags-2.toml --rounds 40 --workers 5 --out results/tags-spree-2`

160 rounds per variant on Inner Pest, Buda: Castle & Gellért, Árpád híd: Óbuda & Angyalföld, Kispest & Kőbánya-Kispest; seed 1; 63s.

Tags: the bot Dodger should win (tag enough spots) in 50% of rounds; a Dodger standing still must never win. Score = |won - target| + 0.5 x |day - night| + 10 x standing-still win rate (lower is better).

| # | variant | escaped (95% CI) | day | night | still | catch min | rides | fines | score |
|---|---|---|---|---|---|---|---|---|---|
| 1 | extra0 ping360 round170 radius30 | 10% (6%-16%) | 13% | 2% | 0% | 17.9 | 1.9 | 0.29 | 0.455 |
| 2 | extra0 ping360 round170 | 9% (6%-15%) | 12% | 2% | 0% | 18.2 | 1.9 | 0.29 | 0.457 |
| 3 | extra1 ping360 round170 guard40 | 6% (3%-10%) | 7% | 2% | 0% | 16.8 | 1.9 | 0.28 | 0.468 |
| 4 | extra0 | 5% (3%-10%) | 6% | 2% | 0% | 15.6 | 1.7 | 0.24 | 0.470 |
| 5 | extra0 ping360 | 4% (2%-9%) | 5% | 2% | 0% | 16.8 | 1.7 | 0.24 | 0.472 |
| 6 | baseline | 2% (1%-6%) | 4% | 0% | 0% | 17.0 | 1.7 | 0.22 | 0.493 |
| 7 | extra1 ping360 round170 gap900 | 2% (1%-6%) | 4% | 0% | 0% | 18.6 | 1.9 | 0.25 | 0.493 |

Fewer hunters, rarer pings, longer round and a bigger radius stack to about 10%.

## Spree 3: the same with the bot's feint off (FEINT_PROB 0.0)

Found by tracing rounds: the decoy trip costs minutes and the bot is already late. Command:
`uv run fare-dodger balance --mode tags -v configs/balance-tags-3.toml --rounds 40 --workers 5 --out results/tags-spree-3`

160 rounds per variant on Inner Pest, Buda: Castle & Gellért, Árpád híd: Óbuda & Angyalföld, Kispest & Kőbánya-Kispest; seed 1; 45s.

Tags: the bot Dodger should win (tag enough spots) in 50% of rounds; a Dodger standing still must never win. Score = |won - target| + 0.5 x |day - night| + 10 x standing-still win rate (lower is better).

| # | variant | escaped (95% CI) | day | night | still | catch min | rides | fines | score |
|---|---|---|---|---|---|---|---|---|---|
| 1 | extra0 ping360 round170 radius30 | 11% (7%-16%) | 13% | 4% | 0% | 17.9 | 1.9 | 0.31 | 0.438 |
| 2 | extra0 ping360 round170 radius30 gap400 | 8% (4%-13%) | 11% | 0% | 0% | 19.2 | 1.9 | 0.27 | 0.478 |
| 3 | baseline | 3% (1%-7%) | 4% | 0% | 0% | 17.0 | 1.7 | 0.25 | 0.491 |
| 4 | extra1 ping360 round170 radius30 gap400 | 3% (1%-7%) | 4% | 0% | 0% | 18.9 | 1.8 | 0.26 | 0.491 |
| 5 | extra1 ping360 round170 radius30 gap400 guard40 | 3% (1%-7%) | 4% | 0% | 0% | 19.3 | 1.9 | 0.26 | 0.491 |

Feint off gave 11% against 10% (inside the interval, kept because it can only save time).
`tag_min_gap_m = 400` and `tag_guard_m = 40` did not help. Hunter extra 1 was worse than 0.

## Spree 4: informational, outside the allowed range (not applied)

Base: the chosen values below. Changes owner-fixed numbers to show what is needed.
Command: `uv run fare-dodger balance --mode tags -v configs/balance-tags-4.toml --rounds 40 --workers 5 --out results/tags-spree-4`

160 rounds per variant on Inner Pest, Buda: Castle & Gellért, Árpád híd: Óbuda & Angyalföld, Kispest & Kőbánya-Kispest; seed 1; 58s.

Tags: the bot Dodger should win (tag enough spots) in 50% of rounds; a Dodger standing still must never win. Score = |won - target| + 0.5 x |day - night| + 10 x standing-still win rate (lower is better).

| # | variant | escaped (95% CI) | day | night | still | catch min | rides | fines | score |
|---|---|---|---|---|---|---|---|---|---|
| 1 | to_win1 | 56% (49%-64%) | 64% | 37% | 0% | 16.7 | 1.5 | 0.24 | 0.198 |
| 2 | to_win1 extra1 ping180 | 39% (32%-47%) | 46% | 24% | 0% | 16.7 | 1.5 | 0.26 | 0.215 |
| 3 | round300 | 37% (30%-45%) | 43% | 22% | 0% | 20.1 | 2.6 | 0.53 | 0.237 |
| 4 | round240 | 28% (22%-36%) | 32% | 17% | 0% | 20.1 | 2.3 | 0.43 | 0.294 |
| 5 | spots3 round240 | 12% (8%-19%) | 14% | 9% | 0% | 24.0 | 2.4 | 0.45 | 0.402 |
| 6 | baseline | 11% (7%-16%) | 13% | 4% | 0% | 17.9 | 1.9 | 0.31 | 0.438 |
| 7 | start_gap2 | 11% (7%-16%) | 13% | 4% | 0% | 17.9 | 1.9 | 0.31 | 0.438 |

The first row (`baseline`, 11%) is the chosen configuration again, for reference.

## Chosen values (config.py defaults; configs/live.toml shows the same as comments)

| key | before | now |
|---|---|---|
| `tag_hunter_extra` | 2 | 0 |
| `tag_ping_every_s` | 180 | 360 |
| `tag_round_real_s` | 150.0 | 170.0 (2:50, top of the allowed 140 to 170; 150 was not re-measured) |
| `tag_radius_m` | 25.0 | 30.0 |
| `tag_guard_m`, `tag_min_gap_m` | 80, 600 | unchanged (no effect measured) |

Bot constant: `FEINT_PROB` 0.5 to 0.0 in `tag_dodger_bot.py` (tests that need a feint set it
themselves). Hunters = Dodgers + 0 means one hunter per Dodger: with these numbers the hunter
side is as weak as the plan allows and still wins about 89% of rounds.

## Recommendation for the owner

To reach about 50% without more bot work, pick one (all need an owner decision, they change
fixed numbers or add a rule): `tags_to_win = 1` (56%, but night only 37%), a round of about
5 minutes (37%), or a new rule that places the spots close together and the Dodgers near one
(spots are random over the whole district today). The last one needs a new config key and is
the most faithful to "2 tags, 2:30". Suggested follow-up issue.

# Part 2: a compact spot area (`tag_area_m`)

New rule (lead decision): a centre boarding station is drawn from the round seed (at least
0.5 x `tag_area_m` from the edge of the network's stations when possible), the 4 spots come
from candidates within `tag_area_m` of it with a gap of min(`tag_min_gap_m`, area / 2), and the
area widens by 1.25x per step when too few fit. Dodgers start together at a boarding station
1 to 1.5 x `tag_area_m` from the spots' centre (wider bands, then the outermost stations, if
none is clear of the spots); hunters keep the old rule (near the middle, 4 minutes away).
Same districts, `--workers 5`, no downloads. Each spree took about 2 minutes (not timed
separately), so far under 20. Four more sprees used (8 in all). All still-Dodger rates 0%.

## Spree 5: area sweep, round 150 s

Command: `uv run fare-dodger balance --mode tags -v configs/balance-tags-5.toml --rounds 40 --workers 5 --out results/tags-spree-5`.
Base: `tag_area_m` 1200, hunters +0, ping 360, round 150, radius 30.

160 rounds per variant on Inner Pest, Buda: Castle & Gellért, Árpád híd: Óbuda & Angyalföld, Kispest & Kőbánya-Kispest; seed 1; 52s.

Tags: the bot Dodger should win (tag enough spots) in 50% of rounds; a Dodger standing still must never win. Score = |won - target| + 0.5 x |day - night| + 10 x standing-still win rate (lower is better).

| # | variant | escaped (95% CI) | day | night | still | catch min | rides | fines | score |
|---|---|---|---|---|---|---|---|---|---|
| 1 | tag_area_m=600.0 | 31% (24%-38%) | 38% | 13% | 0% | 9.9 | 1.1 | 0.07 | 0.317 |
| 2 | tag_area_m=900.0 | 21% (16%-28%) | 25% | 11% | 0% | 14.7 | 1.5 | 0.21 | 0.360 |
| 3 | baseline | 9% (6%-15%) | 12% | 2% | 0% | 15.7 | 1.7 | 0.23 | 0.457 |
| 4 | tag_area_m=1600.0 | 6% (3%-11%) | 8% | 2% | 0% | 16.7 | 1.8 | 0.24 | 0.466 |
| 5 | area1200 extra1 ping180 radius25 | 5% (3%-10%) | 6% | 2% | 0% | 14.0 | 1.5 | 0.21 | 0.470 |
| 6 | tag_area_m=2400.0 | 4% (2%-8%) | 5% | 0% | 0% | 20.2 | 1.9 | 0.22 | 0.489 |
| 7 | area1200 extra2 ping180 radius25 (old defaults) | 2% (1%-5%) | 3% | 0% | 0% | 14.5 | 1.5 | 0.19 | 0.494 |

Smaller is better: 600 m gives 31%, but night is worse than day (sparse night service).

## Spree 6: smaller areas against hunter pressure

Command: `uv run fare-dodger balance --mode tags -v configs/balance-tags-6.toml --rounds 40 --workers 5 --out results/tags-spree-6`.

160 rounds per variant on Inner Pest, Buda: Castle & Gellért, Árpád híd: Óbuda & Angyalföld, Kispest & Kőbánya-Kispest; seed 1; 75s.

Tags: the bot Dodger should win (tag enough spots) in 50% of rounds; a Dodger standing still must never win. Score = |won - target| + 0.5 x |day - night| + 10 x standing-still win rate (lower is better).

| # | variant | escaped (95% CI) | day | night | still | catch min | rides | fines | score |
|---|---|---|---|---|---|---|---|---|---|
| 1 | area500 extra0 ping360 | 34% (27%-42%) | 35% | 33% | 0% | 9.8 | 0.9 | 0.07 | 0.169 |
| 2 | area400 extra0 ping360 | 28% (22%-36%) | 27% | 30% | 0% | 9.1 | 0.7 | 0.08 | 0.235 |
| 3 | area700 extra0 ping360 | 22% (16%-29%) | 25% | 13% | 0% | 11.4 | 1.2 | 0.11 | 0.343 |
| 4 | area500 extra1 ping360 | 15% (10%-21%) | 14% | 17% | 0% | 10.0 | 0.9 | 0.08 | 0.367 |
| 5 | area500 extra1 ping180 | 16% (11%-22%) | 14% | 20% | 0% | 10.0 | 0.9 | 0.09 | 0.371 |
| 6 | area700 extra1 ping360 | 14% (9%-20%) | 16% | 9% | 0% | 11.4 | 1.1 | 0.11 | 0.398 |
| 7 | area400 extra1 ping360 | 11% (7%-17%) | 10% | 15% | 0% | 8.5 | 0.7 | 0.07 | 0.415 |
| 8 | area400 extra1 ping180 | 12% (8%-18%) | 10% | 17% | 0% | 8.1 | 0.6 | 0.07 | 0.420 |
| 9 | area700 extra1 ping180 | 10% (6%-16%) | 11% | 7% | 0% | 10.4 | 1.0 | 0.11 | 0.424 |
| 10 | baseline | 9% (6%-15%) | 12% | 2% | 0% | 15.7 | 1.7 | 0.23 | 0.457 |

Area 500 with `tag_hunter_extra = 0` is best (34%, day 35, night 33). More hunters hurt at every size.

## Spree 7: levers around area 500

Command: `uv run fare-dodger balance --mode tags -v configs/balance-tags-7.toml --rounds 40 --workers 5 --out results/tags-spree-7`.
Base: area 500, hunters +0, round 150, ping 360.

160 rounds per variant on Inner Pest, Buda: Castle & Gellért, Árpád híd: Óbuda & Angyalföld, Kispest & Kőbánya-Kispest; seed 1; 48s.

Tags: the bot Dodger should win (tag enough spots) in 50% of rounds; a Dodger standing still must never win. Score = |won - target| + 0.5 x |day - night| + 10 x standing-still win rate (lower is better).

| # | variant | escaped (95% CI) | day | night | still | catch min | rides | fines | score |
|---|---|---|---|---|---|---|---|---|---|
| 1 | ping600 round170 guard40 | 42% (35%-50%) | 42% | 43% | 0% | 10.3 | 0.9 | 0.07 | 0.082 |
| 2 | round170 | 41% (33%-48%) | 40% | 41% | 0% | 9.9 | 0.9 | 0.07 | 0.099 |
| 3 | ping600 round170 | 39% (32%-47%) | 40% | 37% | 0% | 10.3 | 0.9 | 0.07 | 0.123 |
| 4 | ping1200 | 40% (33%-48%) | 42% | 35% | 0% | 9.5 | 0.9 | 0.07 | 0.137 |
| 5 | guard40 | 36% (29%-44%) | 36% | 37% | 0% | 9.5 | 0.9 | 0.08 | 0.142 |
| 6 | guard140 | 35% (28%-43%) | 36% | 33% | 0% | 10.2 | 0.8 | 0.07 | 0.167 |
| 7 | baseline | 34% (27%-42%) | 35% | 33% | 0% | 9.8 | 0.9 | 0.07 | 0.169 |
| 8 | ping600 | 36% (29%-43%) | 38% | 30% | 0% | 10.3 | 0.9 | 0.07 | 0.180 |
| 9 | area550 ping600 | 34% (27%-41%) | 35% | 30% | 0% | 10.7 | 0.9 | 0.09 | 0.186 |

A longer round and rarer pings help a little (up to 42%), guard 40 slightly.

## Spree 8: finalists, 60 rounds per district

Command: `uv run fare-dodger balance --mode tags -v configs/balance-tags-8.toml --rounds 60 --workers 5 --out results/tags-spree-8`.
Base: area 500, hunters +0, ping 600, guard 40, round 170.

240 rounds per variant on Inner Pest, Buda: Castle & Gellért, Árpád híd: Óbuda & Angyalföld, Kispest & Kőbánya-Kispest; seed 1; 77s.

Tags: the bot Dodger should win (tag enough spots) in 50% of rounds; a Dodger standing still must never win. Score = |won - target| + 0.5 x |day - night| + 10 x standing-still win rate (lower is better).

| # | variant | escaped (95% CI) | day | night | still | catch min | rides | fines | score |
|---|---|---|---|---|---|---|---|---|---|
| 1 | baseline | 38% (32%-45%) | 40% | 35% | 0% | 11.1 | 0.9 | 0.10 | 0.141 |
| 2 | round160 | 38% (32%-45%) | 40% | 35% | 0% | 10.8 | 0.9 | 0.10 | 0.141 |
| 3 | ping900 | 39% (33%-45%) | 41% | 33% | 0% | 10.3 | 0.9 | 0.11 | 0.150 |
| 4 | guard25 | 38% (32%-44%) | 40% | 32% | 0% | 11.1 | 0.9 | 0.11 | 0.164 |
| 5 | round150 | 37% (31%-43%) | 39% | 32% | 0% | 10.4 | 0.9 | 0.09 | 0.167 |
| 6 | area450 | 32% (26%-38%) | 34% | 27% | 0% | 10.3 | 0.8 | 0.12 | 0.212 |
| 7 | area600 | 35% (29%-41%) | 40% | 21% | 0% | 11.8 | 1.1 | 0.11 | 0.246 |
| 8 | gap150 | 29% (24%-35%) | 32% | 21% | 0% | 10.3 | 0.8 | 0.12 | 0.263 |

Plateau at 37% to 39%. Round 150, 160 and 170 are within the interval, so the 2:30 round is
kept. Smaller or larger areas, a smaller gap and a tighter guard are worse or equal.

## Final values (part 2)

| key | part 1 | final |
|---|---|---|
| `tag_area_m` | new | 500.0 |
| `tag_hunter_extra` | 0 | 0 |
| `tag_ping_every_s` | 360 | 600 |
| `tag_guard_m` | 80 (unchanged) | 40.0 |
| `tag_round_real_s` | 170.0 | 150.0 (2:30) |
| `tag_radius_m` | 30.0 | 30.0 |
| `FEINT_PROB` | 0.0 | 0.0 (not re-tested; bot constants were not swept) |

Final measured row (spree 8, `round150`, 60 rounds per district, 240 bot-Dodger rounds): bot
Dodger side wins 37% (95% CI 31%-43%), day 39%, night 32%, standing-still 0%, caught after
10.4 minutes on average. This is below the 45 to 55% aim: the closest reachable with the owner-fixed
numbers and the allowed bot work. Open ideas: tune the bot's constants (GUARD_PENALTY_S, HOLD_SHARE,
scrubbers per spot) or `tags_to_win = 1` (56% in spree 4 on the old spot rule).
