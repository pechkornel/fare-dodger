# View bugs in the live map and 3D town

Status: fixed on `fix/view-bugs-2`, with before and after pairs below
(`docs/plans/01-view-bugs.md`, tasks 0 to 8). Four things the sweep tool got wrong are listed
under "Sweep tool" and changed how some rows read.

Captured on the base of `fix/view-bugs-2` (ebfe432, PR #50), with
`results/view-sweep/sweep.py` (git-ignored): headless Chromium with software GL, solo match
against bots, seed 7. Day is a 13:00 start, night a 01:00 start (there is no night look,
only night buses and no metro). Desktop is 1440x900 at scale 1 (high detail), phone is
390x844 at scale 2 (low detail, touch layout). Raw shots: `results/view-sweep/before/`
(124 sweep shots, 5 fixed spots, 12 contact sheets, `layers.jsonl` with the layer order).

## Sweep notes

- Only the 6 complete districts. Two of them, "Lánchíd" and "Margit híd & Margitsziget",
  were drawn bigger in `configs/live.toml` after their OpenStreetMap layers were
  downloaded, so a plain run would download them again. The sweep uses radius 1100 m and
  1200 m for them (the radius the layers cover) so nothing is downloaded. They look
  smaller than in the game. No server printed "downloading".
- Night zoom 15.5 was skipped (time limit): 124 of 144 shots.
- Layer order, logged for every shot: `toy-town` (index 29) is above `street-names` (26),
  `places` (27) and `station-names` (28). `lines-underground` does not exist. This is bug 2
  and bug 3 in numbers.
- Wet straight hops (step 1 of task 0): a scan of every hop of every pattern in the 6
  districts found 9 straight hops (2, 4, 0, 0, 0, 3 by district in the order below) and
  none of them crosses water (4 m step on `WaterMask.blocks`). So bug 4 does not show in
  the downloaded data as a straight hop over water. A long straight bus line does cross
  the Danube in the Lánchíd district at zoom 14 and 15.5 (see below), probably a bridge
  hop drawn from stop to stop. It needs a look at the pattern, not a fix yet.
- Phone, Dodger, zoom 14 and 15.5: the zoom stays at 17.2 in 15 shots (listed under
  "Sweep tool"). Phone Hunter and all desktop shots reach the target zoom.

## The five known bugs (before)

1. Trees on water, roads, rail and houses

   ![trees on the Danube at Kossuth Lajos ter](img/view-bugs/before/trees-on-water-kossuth.png)

   ![trees on the Danube, Lanchid district, zoom 17](img/view-bugs/before/trees-on-water-lanchid-z17.png)

   After (no tree on the river, none on the road or the footpaths of the island):

   ![no trees on the Danube at Kossuth Lajos ter](img/view-bugs/after/trees-on-water-kossuth.png)

   ![no trees on the Danube, Lanchid district, zoom 17](img/view-bugs/after/trees-on-water-lanchid-z17.png)

   ![trees stay off the Margitsziget footpaths and road](img/view-bugs/after/trees-on-park-paths-margitsziget.png)

2. The 3D town covers street, station and place names

   ![Deak Ferenc ter, names cut by trams and houses](img/view-bugs/before/names-under-houses-deak.png)

   ![Kispest zoom 17, no street name readable](img/view-bugs/before/names-under-houses-kispest-z17.png)

   After (the layer order log shows `toy-town` below `street-names`, `places` and
   `station-names` in all 140 logged shots):

   ![Deak Ferenc ter, names above the town](img/view-bugs/after/names-above-houses-deak.png)

   ![Kispest zoom 17, street names readable](img/view-bugs/after/names-above-houses-kispest-z17.png)

3. The metro is drawn like a surface line, also over the Danube

   ![M2 as a solid line over the river](img/view-bugs/before/metro-over-danube-z15.5.png)

4. Straight lines over the Danube (suspected, see sweep notes)

   ![long straight line across the Danube](img/view-bugs/before/straight-lines-over-danube-z14.png)

   Finding: the long blue line in the Lanchid district is not a wet fallback hop. It is bus 216
   (and 105) on its GTFS shape. The pattern has two long, straight shape segments: Szechenyi
   Istvan ter to Clark Adam ter (391 m, the Chain Bridge, which is straight) and Krisztina ter
   to Clark Adam ter (465 m, the Castle Hill tunnel, which is straight and underground). Drawn
   together they read as one line from the Buda hill across the river. Nothing is wrong with
   the data, so nothing was changed for this one; the real fix for wet fallback hops is the
   bridge reroute of task 2, which has no such hop to act on in these six districts. The
   same line after the fixes:

   ![bus over the Chain Bridge, zoom 14](img/view-bugs/after/bus-over-chain-bridge-z14.png)

5. The sweep itself, below.

## Sweep table

Ids are `<district>-<time>-<viewport>-<role>-z<zoom>` (file under
`results/view-sweep/before/<district>/`) unless it is a spot (`results/view-sweep/before/spots/`).
Rows that apply to many shots name the group. S3 and S11 were dropped while numbering.
Verdicts are the state after this branch (after sweep in `results/view-sweep/after/`).

| Id | District | Zoom | Viewport | Role | Time | What is wrong | Shot | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S1 | margit-hid | 17 | desktop | dodger | day | Hundreds of trees stand on the Danube (spot, Kossuth Lajos ter) | spots/kossuth-bank.png | fixed (bug 1), checked in the after shot |
| S2 | lanchid | 15.5, 17 | desktop | both | day, night | Trees dotted over the river in the dim area and the playable area | lanchid.../day-desktop-dodger-z17.png | fixed (bug 1), checked in the after shot |
| S4 | margit-hid | 17 | desktop | dodger | day | Trees stand on the park footpaths and the island road (dashed paths) | spots/margitsziget-road.png | fixed (bug 1), checked in the after shot |
| S5 | inner-pest | 17 | desktop | dodger | day | Street, square and station names hidden or cut by houses and trams (spot, Deak Ferenc ter) | spots/deak-ter.png | fixed (bug 2), checked in the after shot |
| S6 | all | 15.5, 17 | desktop, phone | both | day, night | No street name is readable once houses are drawn; labels only survive on open ground | kispest.../day-desktop-dodger-z17.png | fixed (bug 2), checked in the after sweep |
| S7 | lanchid | 14, 15.5 | desktop | dodger | day | M2 is a solid purple line over the Danube and through the hill; no dashed underground look | spots/m2-danube-15.png | fixed (bug 3), checked in the after shot |
| S8 | all | 14 | desktop, phone | both | day, night | Metro lines (M1 to M4) are drawn as thick as tram and bus lines everywhere | inner-pest.../day-desktop-hunter-z14.png | fixed (bug 3), checked in the after sweep |
| S9 | lanchid | 14, 15.5 | desktop | both | day | A long straight bus line (blue) crosses the Danube between the Buda bank and the bridge area | spots/m2-danube-14.png | not a bug: Chain Bridge and Castle Hill tunnel on the GTFS shape (see bug 4) |
| S10 | inner-pest | 17 | desktop | both | day, night | Vehicles are very long and bend over road corners (Deak ter: a tram train over the park and the square) | spots/deak-ter.png | follow-up |
| S12 | all | any | phone | both | day, night | The top HUD and the bottom stop sheet leave about 40 percent of the screen for the map; at zoom 17 the player marker sits under the sheet | inner-pest.../day-phone-hunter-z17.png | follow-up |
| S13 | margit-hid | 17 | phone | dodger | day | The "Round lost" panel covers the whole map 3 s after the start (a bot caught the Dodger at once); not a rendering bug but a start balance case | margit-hid.../day-phone-dodger-z17.png | sweep artefact, not a game bug (see Findings) |
| S14 | all | 14 | phone | dodger | day, night | The phone dodger shots stay at zoom 17.2 instead of 14 and 15.5 (wheel zoom did not take). Either the sweep tool or the phone camera keeps the Dodger on foot at zoom 17 | inner-pest.../day-phone-dodger-z14.png | sweep tool bug (the wheel hit the stop sheet), fixed in the tool; the game allows zoom 12.5 to 17.2 on phones |
| S15 | all | 17 | desktop | dodger | day | Notification toasts stack at the right edge and cover houses and the minimap area | spots/kossuth-bank.png | fixed (3 toasts for 5 s) |
| S16 | all | 14 | desktop | hunter | night | Night and day look the same (no night map look), as planned | inner-pest.../night-desktop-hunter-z14.png | sweep tool bug (see Sweep tool); there is still no night map look, as planned |

Bug 1 detail: trees stand on every green area, also where a river, pond, road, tram track
or house footprint is drawn on top; the new tree mask must cover water, roads, rail and
houses.

## Findings

- S9 and bug 4: see bug 4 above. Not a wet hop; no code change.
- S13, "Round lost" on the phone in Margitsziget: not a game bug. A start check over 300
  seeds in that district (live settings) put the nearest Bounty Hunter at 577 m or more from the
  Dodger every time, so the start rule (8 minutes by transit from every Dodger) holds. The
  round runs at 9x, so a hunter on foot (10 km/h, 25 m per real second) covers 577 m in
  about 23 s. The sweep leaves the Dodger standing for 30 s or more while it zooms, so a
  hunter simply walks up and catches it. A Dodger who never moves is meant to lose.
  The sweep config now gives the hunters no reports for the run.
- S14, phone Dodger zoom: the game does not block zooming out on phones (the camera takes
  12.5 to 17.2 with wheel or pinch). The tool zoomed with the mouse wheel at the middle of the
  map, and on a phone the open stop sheet covers that point, so the wheel never reached the
  map. Hunters have no sheet, so their shots worked. The sweep now wheels at a point of the
  bare map. In the after sweep 123 of 125 shots reach their zoom; 2 in Margitsziget are off
  (12.8 and 14.9 instead of 14 and 15.5, the round changed under the shot).

  ![phone Dodger at zoom 14 after the tool fix](img/view-bugs/after/phone-dodger-zoom-14.png)

- S15, toasts: the stack under the minimap held up to 5 speech bubbles for 6 s. It now holds
  3 for 5 s (phones: 2 for 4 s, as before). The limits are in `feed.js`.

## Sweep tool

Four tool bugs were found while checking the after sweep; they change how the before shots read.

- The temporary configs cut `live.toml` at the first `[[district]]` text, which sits in a
  header comment, so the config had no `[live]` section. The before sweep therefore ran with
  code defaults: start time 08:00 (day and night looked the same, S16) and no station
  overrides. The round rules are the same as live. The tool now cuts at a line that starts with `[[district]]`. Bug shots
  (trees, names, metro) are not affected, the clock is.
- The phone Dodger shots stayed at zoom 17.2 because the wheel hit the stop sheet (S14).
  Fixed, see Findings.
- The idle Dodger got caught (S13). The sweep config now sets `catch_radius_m = 0.5` and
  `ping_every_s = 100000` for the run (the HUD then shows a hunter report timer of 184 min).
  Some Margitsziget shots still show Round 2 or 3 because the first run of that district was
  cut short by a screenshot timeout (software GL) and redone.
- The tool now starts the server through `run_server.py`, which turns the background
  OpenStreetMap warmer off, so `play` can never download. The screenshot timeout is 180 s.
- Night zoom 15.5 was skipped again (time): 125 shots (120 sweep shots, 5 spots). The after
  run was split in three (inner-pest to lanchid, then the other three districts, then the
  spots of the first two again with the final config). No server printed "downloading".
- Playwright sometimes reports "execution context destroyed" right after `map.jumpTo`; the
  sweep returns `void` from the call and retries.
- A full run takes about 45 minutes with software GL.

## Performance

The trees commit (4349bd2) measured `scan()` in headless software GL on random districts:
the median is about 13 to 15 ms with the tree mask, against 6 to 9 ms before, with a
maximum of 39 ms. The plan asked for a measurement at a named spot; that measurement was
not done.

The mask was rebuilt on every `scan()` while a park was near, even when all of its grid
spots were already planted. `scan()` now first asks `hasUnseenTreeSpot` (in `tree-mask.js`)
for each near park and builds the mask only for parks that can still get a tree. Planting
results are the same. The new cost per scan is one pass over the grid spots of the near
parks, with no tile feature queries. The effect on the timing above was not re-measured.

## Follow-ups

- Districts whose live radius is bigger than their downloaded layers:
  "Lanchid: Vizivaros & Belvaros" (live radius over 1100 m) and "Margit hid &
  Margitsziget" (live radius over 1200 m). A plain run downloads them again; `configs/live.toml`
  was not touched. Either download the bigger layers or lower the radii.
- S12: the phone HUD (top block and stop sheet) leaves about 40 percent of the screen for
  the map; at zoom 17 the player marker sits under the sheet.
- S10: vehicles are long and bend over road corners (Deak ter); the metro train is drawn on
  the surface even though its line is dashed underground.
- Houses on slopes look as if they float (design-heavy, not touched).
- Buses in the Castle Hill tunnel (Clark Adam ter to Krisztina ter) and the Chain Bridge
  are drawn like surface lines; a tunnel flag from OpenStreetMap could dash the tunnel.
- The sweep tool is outside git (`results/view-sweep/`); moving it into the repo with the
  four fixes above is a follow-up.
- An idle Dodger is caught about 23 s after the start in a small district; if that is too
  fast for a new player, a longer grace period is a balance question, not a view bug.
- The 15 other districts can be swept with `--no-osm` (no water mask) as a later check.
