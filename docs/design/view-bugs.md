# View bugs in the live map and 3D town

Status: "before" captures (plan task 0). The "after" shots and the final verdicts come in
the last task of `docs/plans/01-view-bugs.md`.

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

2. The 3D town covers street, station and place names

   ![Deak Ferenc ter, names cut by trams and houses](img/view-bugs/before/names-under-houses-deak.png)

   ![Kispest zoom 17, no street name readable](img/view-bugs/before/names-under-houses-kispest-z17.png)

3. The metro is drawn like a surface line, also over the Danube

   ![M2 as a solid line over the river](img/view-bugs/before/metro-over-danube-z15.5.png)

4. Straight lines over the Danube (suspected, see sweep notes)

   ![long straight line across the Danube](img/view-bugs/before/straight-lines-over-danube-z14.png)

5. The sweep itself, below.

## Sweep table

Ids are `<district>-<time>-<viewport>-<role>-z<zoom>` (file under
`results/view-sweep/before/<district>/`) unless it is a spot (`results/view-sweep/before/spots/`).
Rows that apply to many shots name the group. Verdict: "fix here" or "follow-up".

| Id | District | Zoom | Viewport | Role | Time | What is wrong | Shot | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| S1 | margit-hid | 17 | desktop | dodger | day | Hundreds of trees stand on the Danube (spot, Kossuth Lajos ter) | spots/kossuth-bank.png | fix here (bug 1) |
| S2 | lanchid | 15.5, 17 | desktop | both | day, night | Trees dotted over the river in the dim area and the playable area | lanchid.../day-desktop-dodger-z17.png | fix here (bug 1) |
| S4 | margit-hid | 17 | desktop | dodger | day | Trees stand on the park footpaths and the island road (dashed paths) | spots/margitsziget-road.png | fix here (bug 1) |
| S5 | inner-pest | 17 | desktop | dodger | day | Street, square and station names hidden or cut by houses and trams (spot, Deak Ferenc ter) | spots/deak-ter.png | fix here (bug 2) |
| S6 | all | 15.5, 17 | desktop, phone | both | day, night | No street name is readable once houses are drawn; labels only survive on open ground | kispest.../day-desktop-dodger-z17.png | fix here (bug 2) |
| S7 | lanchid | 14, 15.5 | desktop | dodger | day | M2 is a solid purple line over the Danube and through the hill; no dashed underground look | spots/m2-danube-15.png | fix here (bug 3) |
| S8 | all | 14 | desktop, phone | both | day, night | Metro lines (M1 to M4) are drawn as thick as tram and bus lines everywhere | inner-pest.../day-desktop-hunter-z14.png | fix here (bug 3) |
| S9 | lanchid | 14, 15.5 | desktop | both | day | A long straight bus line (blue) crosses the Danube between the Buda bank and the bridge area | spots/m2-danube-14.png | follow-up (check the hop, bug 4) |
| S10 | inner-pest | 17 | desktop | both | day, night | Vehicles are very long and bend over road corners (Deak ter: a tram train over the park and the square) | spots/deak-ter.png | follow-up |
| S12 | all | any | phone | both | day, night | The top HUD and the bottom stop sheet leave about 40 percent of the screen for the map; at zoom 17 the player marker sits under the sheet | inner-pest.../day-phone-hunter-z17.png | follow-up |
| S13 | margit-hid | 17 | phone | dodger | day | The "Round lost" panel covers the whole map 3 s after the start (a bot caught the Dodger at once); not a rendering bug but a start balance case | margit-hid.../day-phone-dodger-z17.png | follow-up |
| S14 | all | 14 | phone | dodger | day, night | The phone dodger shots stay at zoom 17.2 instead of 14 and 15.5 (wheel zoom did not take). Either the sweep tool or the phone camera keeps the Dodger on foot at zoom 17 | inner-pest.../day-phone-dodger-z14.png | follow-up |
| S15 | all | 17 | desktop | dodger | day | Notification toasts stack at the right edge and cover houses and the minimap area | spots/kossuth-bank.png | follow-up |
| S16 | all | 14 | desktop | hunter | night | Night and day look the same (no night map look), as planned | inner-pest.../night-desktop-hunter-z14.png | out of scope |

Bug 1 detail: trees stand on every green area, also where a river, pond, road, tram track
or house footprint is drawn on top; the new tree mask must cover water, roads, rail and
houses.

## Sweep tool

- 15 phone Dodger shots miss their zoom (logged in `layers.jsonl`, `zoom` is 17.2 where
  14 or 15.5 was asked): `day-phone-dodger-z14.png` and `-z15.5.png`, and
  `night-phone-dodger-z14.png`, in each of the 6 districts.
- Playwright sometimes reports "execution context destroyed" right after `map.jumpTo`; the
  sweep returns `void` from the call and retries.
- A full run takes about 35 minutes with software GL (about 6 minutes per district).
