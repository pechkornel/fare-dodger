# Plan: fix the live game's view bugs

- Status: approved (overnight run 2026-11-29)
- Branch: `fix/view-bugs-2`, cut from `overnight/2026-11-29` (at ebfe432, the merge of PR #50
  "mobile play"). Do not use the old `fix/view-bugs` branch or its worktree
  `.claude/worktrees/view-bugs`: both are at 3a2bb31 and stale.
- Date: 2026-11-29 (updated from the 2026-11-28 plan, which was written against 3a2bb31)
- First commit on the branch: this file, `docs: plan for the view bug fixes`.

## 1. Goal

Fix five things that look wrong in the live game's map and 3D town:

1. Trees grow on water, roads, rail and houses. They should not.
2. The 3D town covers the street, station and place names. The names should draw above it.
3. The metro is drawn like a surface line. Underground runs should be a thin dashed line.
4. A hop with no usable GTFS shape is a straight line, and it can cross the Danube away from a
   bridge, so vehicles drive over the water. Such hops should go over a bridge.
5. Sweep every district whose OpenStreetMap layers are already downloaded, at three zoom
   levels, by day and by night, on desktop and phone, as Dodger and as Bounty Hunter. List
   what else looks wrong, fix the clear cases, and list the rest as follow-up issues.

The deliverable is `docs/design/view-bugs.md` with before and after screenshots (PNG under
`docs/design/img/view-bugs/`, each well under 1 MB), plus the sweep list.

Out of scope: a night look for the map (ADR 0018 only changes the clock icon), downloading
tunnel data for the metro, any OSM download, the 15 districts without downloaded streets,
buildings and water, new detail levels, and changes to `hops.json` or `HOPS_VERSION`.

## 2. Current state

### Trees (`src/fare_dodger/live/static/world3d.js`)

- `DETAILS` sets the limits per detail level: `high` is `maxTrees: 10000, treeSpacing: 16,
  reachMargin: 600`, `low` is `maxTrees: 3000, treeSpacing: 28, reachMargin: 250`.
  `app.js` `pickDetail()` picks `?detail=low|high`, then the menu choice saved in
  localStorage (`fare-dodger-detail`), then `low` on a coarse pointer and `high` elsewhere.
  `createMap()` passes it to `new ToyTown(map, detail)`.
- `ToyTown.onAdd()` schedules `scan()` 300 ms after any `omt` tile arrives. `scan()` returns
  below zoom 13.5. It queues building footprints (source layer `building`, skipping
  `hide_3d` and `render_min_height > 0`) for the house worker. Then it reads source layers
  `park` and `landcover` (classes `wood` and `grass`) and calls `plantTrees(poly, density)`
  (0.85 for wood and parks, 0.35 for grass) for each polygon whose first point is `near()`.
- `plantTrees()` walks a jittered grid of `treeSpacing` metres over the outer ring's bounding
  box. It skips a point outside the outer ring or inside a hole (`pointInRing` from
  `houses.js`). Planted points are remembered as `t${i},${j}` in `this.seen`. Rejected points
  are not remembered. Nothing checks water, roads, rail or buildings, so a park polygon that
  reaches over the Danube gets trees on the river.
- Trees are instanced: `treeCell(ci, cj)` makes one `InstancedMesh` per square of
  `TREE_CELL` (25) tree spacings, so 400 m squares at high detail and 700 m squares at low
  detail. Each square's bounding sphere is recomputed after planting, so off-screen squares
  are culled. Houses are built in `houses-worker.js` (shared code in `houses.js`), trees are
  planted on the main thread.
- MultiPolygon holes: `scan()` treats each member as `[outer, ...holes]`, which matches the
  GeoJSON MapLibre returns. A feature cut across tiles comes back once per tile. The clipped
  piece should keep the hole correctly, but this has not been tested.

### Layer order (`src/fare_dodger/live/static/app.js`, `toon-style.js`)

- `toonStyle()` ends with the symbol layers `street-names` (minzoom 15) and `places`
  (maxzoom 15.5).
- `createMap()` waits for the map's `load` event, then calls `addOverlays()`, then
  `town = new ToyTown(map, detail); map.addLayer(town)` with no `beforeId`.
- `addOverlays()` adds every ground overlay through `add = (layer) => map.addLayer(layer,
  "street-names")`: `area-dim`, `area-edge`, `lines-casing`, `lines`, `ahead-casing`,
  `ahead`, `ahead-arrows`, `sight`, `sight-edge`, `ping`, `ping-edge`, `stations`. Then it
  adds `station-names` (minzoom 16) with no `beforeId`, so on top of the style.
- Result: the town layer (`id: "toy-town"`) is added last and draws above every label layer.
  Houses cover the names.
- Café, parcel, jail and edge signs are DOM markers and draw above the canvas. Zoomed in, the
  flat map's markers are removed and people and vehicles are part of the town layer.

### Lines (`src/fare_dodger/live/game.py`, `app.js`)

- `world_view(world, cfg)` builds `lines`: one entry per route and stop set (both directions
  share one, the more detailed path wins), each `{route, mode, path}` with `path` from
  `world.pattern_path(p)` in `[lat, lon]`. The server caches it per district in
  `create_app()` (`views[index]`).
- `drawStatic(w)` puts every line in the `lines` GeoJSON source with only a `color`
  property. `lines-casing` (width 8, opacity 0.18) and `lines` (width 5, opacity 0.75) draw
  them all solid. The minimap (`minimapBase()`) strokes `world.lines`
  solid too.
- GTFS has no tunnel flag. `World.water` is a `WaterMask` (`water.py`, 4 m cells) with
  highway bridges cut out. Railway bridges are not cut out.

### Straight fallbacks (`src/fare_dodger/live/shapes.py`, `world.py`, `cli.py`)

- `build_hops()` / `_shape_hops()` keep a hop empty (a straight line) when its shape data is
  missing or the cut is longer than `MAX_DETOUR * straight + MAX_DETOUR_SLACK_M` (3.0 and
  300 m). The result is cached as `hops.json` per network.
- `World.__init__(tt, area, hops)` turns hops into `self._paths[pattern][hop] = (path, cum)`.
  An empty hop becomes a straight segment between the stop points. The straight hops are not
  remembered.
- `DistrictLoader.__call__()` in `cli.py` builds the `World`, then calls `set_streets()`,
  then sets `world.buildings` and `world.water`. So the street graph and water exist only
  after the paths are made.
- `hop_point()`, `hop_heading()`, `path_ahead()` and `pattern_path()` all read `_paths`, so
  vehicles, the "ahead" line and the drawn lines follow the same path.
- `StreetGraph.route(p, q)` (`streets.py`) is an A* street route between the snapped ends.
  The street query excludes motorways, and highway ways cross water only on bridges.

### Day and night

There is no night look. `app.js` shows a moon on the clock between 21:00 and 05:00. In the
sweep, "night" means a 01:00 start: night buses only, no metro running (the metro lines are
still drawn).

### Downloaded OSM data (`data/osm/`)

Only 6 districts have all layers on disk (`streets.json`, `buildings.json`, `water.json`,
`cafes.json`, `landmarks.json`):

| Slug | District name in `configs/live.toml` |
| --- | --- |
| `inner-pest` | Inner Pest |
| `buda-castle-gellert` | Buda: Castle & Gellért |
| `lanchid-vizivaros-belvaros` | Lánchíd: Víziváros & Belváros |
| `margit-hid-margitsziget` | Margit híd & Margitsziget |
| `arpad-hid-obuda-angyalfold` | Árpád híd: Óbuda & Angyalföld |
| `kispest-kobanya-kispest` | Kispest & Kőbánya-Kispest |

The other 15 have only `cafes.json`, `landmarks.json` and `layers.json`. Every
`layers.json` marker today records only `{"cafes": 1, "bbox": ...}` (written by a `--no-osm`
run).

### How `play` downloads, and how to avoid it

- `fare-dodger play` builds a `DistrictLoader` and starts `loader.warm()` in a background
  thread every time. The warmer calls `layers(i)` for each district that is not `cached()`
  or has no landmarks. `layers()` reads each file first and downloads only when the read
  returns `None` (missing, wrong version, or a bbox that does not cover the district).
- `--no-osm` only drops streets, buildings and water from what is loaded. Cafés and
  landmarks are still downloaded if missing. It also means no water mask, which fixes 3 and
  4 need.
- There is no flag that turns the warmer or Overpass off. The safe way: run `play` with OSM
  on and a temporary config that lists only the 6 districts above. All their reads succeed,
  so `layers()` never downloads, it just rewrites `layers.json` with all versions. The sweep
  script also checks this before starting the server (section 3.5).

### Tests

- Python: `tests/test_live.py` (fixtures `world`, `shaped_world`, line and hop tests),
  `tests/test_whole_city.py` (the `riverside` fixture: a `WaterMask` river and bridge next
  to station "Central"), `tests/test_streets.py` (`StreetGraph(xy, edges)`). The mini GTFS
  fixture has a metro route `M1` (route_type 1), a tram `T2` and buses.
- JS: `tests/js/touch.test.mjs` tests `touch-core.js`, a pure module with no imports. CI runs
  `node --test "tests/js/*.test.mjs"` on Node 22. `houses.js` imports three.js, so new pure
  helpers must not import it.
- Overnight phase 0 on ebfe432: pytest 340 passed, `node --test` 6 passed, ruff, format and
  mypy clean.

### Screenshot tooling

There is no capture script in the repo. The mobile-play work used Playwright scripts from a
session scratchpad (`docs/plans/mobile-play.md`, tasks 0 and 10), with results in
`docs/img/mobile/`. Playwright 1.65.2 matches the Chromium already in
`~/Library/Caches/ms-playwright` (`chromium-1255`), so pinning it downloads no browser.

## 3. Design

### 3.1 Trees off water, roads, rail and houses

New pure module `src/fare_dodger/live/static/tree-mask.js` (no imports, like
`touch-core.js`):

```js
export const ROAD_WIDTH_M = { motorway: 10, trunk: 10, primary: 8, secondary: 6,
  tertiary: 6, minor: 4, service: 3, track: 3, rail: 3, transit: 3 };
export const ROAD_CLEARANCE_M = 2;
export function pointInRing(x, y, ring)          // ring of {x, y}, same rule as houses.js
export class TreeMask {
  constructor(cellM = 32)
  addArea(rings)                                 // [outer, ...holes], points {x, y}
  addLine(points, cls)                           // classes outside ROAD_WIDTH_M are ignored
  blocked(x, y)                                  // inside an area, or within width / 2 +
}                                                // clearance of a line
export function treeSpot(x, y, ring, holes, mask) // "plant" | "outside" | "blocked"
```

- The mask is a grid index in local metres (32 m cells). Areas and line segments are stored
  in every cell their bounding box touches. `blocked()` tests only the shapes in its cell.
- `treeSpot()` returns `"outside"` for a point outside the outer ring, `"blocked"` for a
  point inside a hole or blocked by the mask, and `"plant"` otherwise.
- Footpaths (`path` class) are not in the table: trees beside a park path are right. Lines
  with `brunnel = "tunnel"` and `ferry` are skipped. Water with `brunnel = "tunnel"` is
  skipped, like the style does.

Changes in `world3d.js`:

- In `scan()`, after the house loop, collect the park and landcover polygons that are
  `near()`. If there are any and `treeCount < limits.maxTrees`, build one `TreeMask` for
  this scan from the loaded tiles: source layer `water` (polygons), `transportation` (lines
  by `class`) and `building` (footprints, all heights from the ground, the same filter as
  the house loop). Only features whose bounding box meets the bounding box of the collected
  park polygons are added. Then plant.
- `plantTrees(poly, density, mask)` calls `treeSpot()` instead of the inline
  `pointInRing` test. `"plant"` plants and remembers the key as today. `"blocked"` also
  adds the key to `this.seen`, so the point is not tested again. `"outside"` is not
  remembered, because another tile's piece of the same park may contain it.
- Water, roads and buildings come in the same vector tile as the park. A tree point lies in
  one tile, and that tile's water and roads cover it, so building the mask from the loaded
  tiles is enough.
- Both detail levels use the mask. Tree squares, culling and the caps do not change.

Rejected:

- A cumulative mask kept across scans: needs a dedupe key per tile piece and goes stale as
  tiles unload. Only if the per-scan build is too slow (see Risks).
- Planting in `houses-worker.js`: trees are instanced on the main thread, and the worker
  would need all tile features posted to it.
- Using the server's `WaterMask` and `buildings.json`: they cover only the play area, and
  the town is drawn up to `reachMargin` beyond it.

### 3.2 Names above the houses

- In `createMap()`, change `map.addLayer(town)` to `map.addLayer(town, "street-names")`.
- The overlays were already inserted before `street-names` in order, and the town now goes
  in right after them, so the order is: style ground layers, overlays, `toy-town`,
  `street-names`, `places`, `station-names`. The ground overlays stay under the houses as
  today. All three name layers draw above the town.
- The 3D people and vehicles are in the town layer, so names now draw over them too. Check
  in the screenshots that names do not hide the player.

Rejected: moving `street-names` and `places` out of the style and adding them after the town
(more code, same result).

### 3.3 Underground metro as a thin dashed line

Server (`game.py`):

- New pure function `split_runs(hops: list[list[Point]], underground: list[bool]) ->
  list[tuple[bool, list[Point]]]`. It joins consecutive hops with the same flag into one run.
  Runs meet at the shared stop point, so no point is lost and the line has no gap.
- New `hop_underground(world, pattern, hop) -> bool`: `True` when the mode is
  `Mode.METRO`. Also `True` for `Mode.SUBURBAN_RAIL` when a point sampled every 4 m along
  the hop is on water (`world.water.blocks`). Trams and buses over water are bug 4, not a
  tunnel.
- `world_view()` keeps its dedupe (route plus sorted stops, longest path wins) but keeps the
  pattern index. Then each kept pattern becomes one entry per run:
  `{route, mode, path, underground}`. The client already treats each entry as one line, so
  the minimap and `drawStatic()` keep working.
- Uses `World.hop_paths(pattern)` from task 4.

Client (`app.js`):

- `drawStatic()` adds `underground` to each line feature's properties.
- `lines-casing` and `lines` get the filter `["!", ["get", "underground"]]`.
- New layer `lines-underground` (added through `add`, after `lines`): filter
  `["get", "underground"]`, `line-color` from the feature, width 3, `line-dasharray`
  `[2, 2]`, opacity 0.5, no casing.
- The minimap strokes underground runs with a short `setLineDash` and lower alpha.

Known limit: the surface parts of the metro (the M2 between Pillangó utca and Örs vezér tere,
the M2 depot) are drawn as underground. None is in the 6 swept districts. If one shows up,
add a short override list in `configs/` instead of downloading tunnel data.

Rejected: a client-only rule by mode (the minimap and the map would both need the water
test, and the client has no water mask); downloading OSM tunnel ways (an OSM download).

### 3.4 Straight fallback hops go over a bridge

`world.py`:

- `World.__init__` records `self._straight[pattern][hop] = True` for hops built without a
  shape (empty `hops[p][i]` or `hops is None`).
- New `World.hop_paths(pattern) -> list[list[Point]]`: the path of each hop.
- New module function `crosses_water(path, water, step_m=4.0) -> bool`.
- New `World.reroute_wet_hops() -> tuple[int, list[str]]`. Needs `self.streets` and
  `self.water`; without them it returns `(0, [])`. For each straight hop whose mode is not
  metro and whose path crosses water: `route = self.streets.route(a, b)` with `a`, `b` the
  hop's two ends, and the new path is `smooth_path([a, *route, b])`. Keep it only if it does
  not cross water and its length is at most `MAX_DETOUR * straight + MAX_DETOUR_SLACK_M`
  (import both from `shapes.py`). Then recompute `cum`. Otherwise keep the straight line
  and add `"<route>: <stop> to <stop>"` to the returned list.
- Stop points (`_stop_points`, `platform_xy`) do not change. Timing does not change: vehicles
  keep the timetable's time, so they move a little faster along the longer path.

`cli.py`:

- In `DistrictLoader.__call__()`, after `world.water` is set: call
  `world.reroute_wet_hops()`, add `", N hops rerouted over bridges"` to the info line, and
  echo one warning line per hop left straight.

Cost: one A* route per wet straight hop at district load (expected a handful per district).

Rejected: doing it in `shapes.py` / `hops.json` (water and streets are per district, the
cache is per network); a straight line plus a "ferry" look (vehicles would still cross the
water).

### 3.5 The sweep

Script: `/Users/kornelpech/Projects/fare-dodger/results/view-sweep/sweep.py`. `results/` is
git-ignored, so the script is not committed, but it lives at one absolute path that every
worktree can reach. Raw shots go under `results/view-sweep/<run>/`.

Run it from the worktree being captured (macOS, zsh):

```sh
cd <worktree>
FARE_DODGER_DATA_DIR=/Users/kornelpech/Projects/fare-dodger/data \
  uv run --with playwright==1.65.2 --with pillow \
  python /Users/kornelpech/Projects/fare-dodger/results/view-sweep/sweep.py \
  --repo . --out /Users/kornelpech/Projects/fare-dodger/results/view-sweep/before
```

Options: `--districts inner-pest,...` (default all 6), `--only-spots` (only the fixed spots
below), `--seed 7`.

How it runs a local game with bots:

1. Per district and per time (13:00 day, 01:00 night), write a temporary config into the
   output folder: the text of `configs/live.toml` up to the first `[[district]]`, with
   `start_times = ["13:00"]` (or `["01:00"]`), `start_jitter_minutes = 0`,
   `station_overrides` set to the absolute path of `configs/station_overrides.toml` (it is
   resolved relative to the config file), then that one district's `[[district]]` block.
   The `[network]` section is unchanged, so the cached network in `data/networks/` is hit.
2. Preflight, before the server starts: in Python, load the temporary config with
   `fare_dodger.cli.district_specs()` and `live_config()`, take
   `covering_bbox([area_bbox(spec.net.area)])`, and call `read_streets`, `read_buildings`,
   `read_water`, `read_cafes` and `read_landmarks` on `data/osm/<slug>/`. If any returns
   `None`, stop: that district would download.
3. Start `uv run fare-dodger play -c <tmp config> --port <free port> --seed 7` with
   `FARE_DODGER_DATA_DIR` set, `FARE_DODGER_MAX_MATCHES_PER_IP=50` and
   `FARE_DODGER_MAX_MATCHES=50` (the default cap of 2 rooms per address would refuse the
   third solo match). Wait for `/healthz`. Read the server's stderr; if a line contains
   `downloading`, kill the server and stop.
4. A solo match is you against bots: open the page, click `#play-solo`, wait for
   `body.playing` and the 3 s countdown. The role comes from an init script that wraps
   `WebSocket.prototype.send` and sets `role` in the `solo` hello to `window.__role`
   (`dodger` or `hunter`). The server honours `{"type": "solo", "role": ...}`.
5. An init script also wraps `maplibregl.Map` (with a setter on `window.maplibregl`) to keep
   the map as `window.__map`. Zoom is set like a user does: a wheel event on the canvas
   container with `deltaY = -(target - current) / 0.006` (see `zoomBy` in `createMap`).
   Then wait until `__map.getZoom()` is within 0.02 of the target and
   `__map.areTilesLoaded()`, plus 1.5 s for houses and trees, at most 8 s.
6. Contexts: desktop 1440x900 at scale 1 (high detail); phone 390x844 at scale 2 with
   `is_mobile` and `has_touch` (low detail). Check `document.body.classList.contains("touch")`
   on the phone, and fail loudly if it is not set. Fresh context per match, so no saved
   detail level leaks.
7. Shots: zoom 14, 15.5 and 17. File names `<slug>/<time>-<desktop|phone>-<role>-z<zoom>.png`.
   One contact sheet per district (Pillow) to look over first.
8. Fixed spots (`--only-spots`, also run in the full sweep): stop following with a small
   drag, then `__map.jumpTo({center})` (the camera loop leaves the centre alone when not
   following) and set the zoom as above. Spots:
   - Kossuth Lajos tér river bank, zoom 17 (`margit-hid-margitsziget`): trees on the river.
   - Margitsziget, a park with a road through it, zoom 17: trees on roads.
   - Deák Ferenc tér, zoom 17 (`inner-pest`): names under houses.
   - M2 under the Danube between Kossuth Lajos tér and Batthyány tér, zoom 14 and 15.5
     (`lanchid-vizivaros-belvaros`): metro drawn as a surface line.
   - Each wet straight hop found in task 0 step 1, zoom 15.5: line and vehicle over water.
9. Layer order check, logged per run: the index of `toy-town` in `__map.getStyle().layers`
   compared with `street-names`, `places` and `station-names`, and whether
   `lines-underground` exists.

Count: 6 districts x 2 times x 2 viewports x 2 roles x 3 zooms = 144 shots, plus about 10
fixed spots. Estimate: 12 server starts at about 25 s, 48 matches at about 25 s each, so
about 25 minutes. If a run goes over 30 minutes, drop zoom 15.5 for the night shots first
(120 shots).

Phone layout problems found in the sweep are in scope when the fix is clear (`style.css`
phone block `@media (pointer: coarse)`, `touch.js`). Anything bigger becomes a follow-up.

Committed screenshots: crop to the bug, quantize to 256 colours with Pillow
(`quantize(256)`, `optimize=True`), target under 400 KB each. The pre-commit hook caps files
at 1 MB.

## 4. Tasks

Every task works in its own worktree from `fix/view-bugs-2`, runs `uv run ruff check`,
`uv run ruff format --check`, `uv run mypy`, `uv run pytest -q` and
`node --test "tests/js/*.test.mjs"` before it is done, and is one commit unless it says
otherwise. Worktrees have no `data/`: set
`FARE_DODGER_DATA_DIR=/Users/kornelpech/Projects/fare-dodger/data` for anything that loads a
district.

### Task 0: sweep script and "before" captures

- Run from a worktree at the branch base (before any fix is merged).
- Steps:
  1. Write a throwaway read-only script (scratchpad) that loads each of the 6 districts the
     way `DistrictLoader.__call__` does and lists the straight hops that cross water, using
     `world._paths`, `WaterMask.blocks` and a 4 m step. Record route, stops and the midpoint.
  2. Write `results/view-sweep/sweep.py` as in 3.5 (git-ignored, not committed).
  3. Run the full sweep into `results/view-sweep/before/`. Look at the contact sheets, then
     full size where something looks off.
  4. Create `docs/design/view-bugs.md` with: the five known bugs (one before shot each), and a
     sweep table (id, district, zoom, viewport, role, time, what is wrong, shot, verdict
     "fix here" or "follow-up"). Overlaps, floating or misplaced objects, clipped text,
     z-fighting and things on water are all candidates.
  5. Commit the before shots that show a bug, cropped and quantized, under
     `docs/design/img/view-bugs/before/`.
- Files: `docs/design/view-bugs.md`, `docs/design/img/view-bugs/before/*.png`.
- Tests: none (no code). Check every PNG is under 1 MB (`ls -l`).
- Commit: `docs: view bug sweep and before screenshots`
- independent

### Task 1: tree mask helper

- Tests first: `tests/js/tree-mask.test.mjs` (import from
  `../../src/fare_dodger/live/static/tree-mask.js`):
  - a point in a water square is blocked; a point beside it is not;
  - a point 4 m from a `primary` line is blocked (8 / 2 + 2 = 6 m); at 7 m it is not;
  - a `path` line blocks nothing; an unknown class blocks nothing;
  - a point inside an area's hole is not blocked by that area;
  - shapes spanning several 32 m cells are found from every cell;
  - `treeSpot()`: `"outside"` outside the ring, `"blocked"` in a hole, `"blocked"` on water,
    `"plant"` otherwise;
  - cross-tile: a park with a hole, split into two tile pieces the way a tile clip does (each
    piece clipped to its box, with a small buffer). No grid point in the hole gets `"plant"`
    from either piece.
- Then write `src/fare_dodger/live/static/tree-mask.js` (no imports).
- Files: `src/fare_dodger/live/static/tree-mask.js`, `tests/js/tree-mask.test.mjs`.
- Commit: `feat(live): tree mask helper for the toy town`
- independent

### Task 2: trees use the mask

- Steps: in `world3d.js` import `TreeMask` and `treeSpot`; in `scan()` collect the near park
  polygons, build the mask as in 3.1, pass it to `plantTrees(poly, density, mask)`; in
  `plantTrees()` use `treeSpot()` and remember `"blocked"` keys in `this.seen`.
- Measure before and after on `margit-hid-margitsziget` at zoom 17, desktop and phone: the
  median `scan()` time (`performance.now()` around it, logged once with `?fps=1`) and the
  tree count from the `?fps=1` readout. Note both numbers in the commit body.
- Tests: `node --test` (task 1 tests stay green). Check with
  `sweep.py --only-spots --districts margit-hid-margitsziget`: no tree on the river at
  Kossuth Lajos tér, none on the Margitsziget road.
- Files: `src/fare_dodger/live/static/world3d.js`.
- Commit: `fix(live): no trees on water, roads, rail or houses`
- depends on: 1

### Task 3: names above the 3D town

- Steps: in `app.js` `createMap()`, `map.addLayer(town, "street-names")`. Update the comment
  above `addOverlays()` if it no longer matches.
- Tests: no unit test (MapLibre). `sweep.py --only-spots --districts inner-pest`: the layer
  order log shows `toy-town` below `street-names`, `places` and `station-names`; at Deák
  Ferenc tér names are readable over the houses and the player is not hidden.
- Files: `src/fare_dodger/live/static/app.js`.
- Commit: `fix(live): street, station and place names above the 3D town`
- independent

### Task 4: straight fallback hops go over a bridge

- Tests first: `tests/test_wet_hops.py`, offline, with the mini GTFS `timetable` fixture and
  `World(timetable, area)` (no hops, so every hop is straight). Pick the first tram or bus
  hop longer than 200 m; let `a`, `b` be its ends. Build a `WaterMask` band across the middle
  of `a`-`b` with a bridge off to one side, and a `StreetGraph` from `a` to a node on the
  near bank, over the bridge, to `b`.
  - the hop crosses water before; after `reroute_wet_hops()` it does not, it starts and ends
    at the same stop points, and its length is within the detour limit;
  - `hop_point()` at many fractions is never on water; `pattern_path()` stays continuous;
  - a metro (`M1`) hop over the same water is left straight;
  - with a street graph that has no bridge, the hop stays straight and is in the returned
    list;
  - a hop that had a shape is never touched (use the `hops` fixture from `test_live.py`
    style);
  - without `streets` or `water` the call returns `(0, [])`.
- Then: `_straight`, `hop_paths()`, `crosses_water()` and `reroute_wet_hops()` in
  `world.py`; the call and the log lines in `cli.py` `DistrictLoader.__call__()`.
- Files: `src/fare_dodger/live/world.py`, `src/fare_dodger/cli.py`, `tests/test_wet_hops.py`.
- Commit: `fix(live): straight fallback hops cross the river on a bridge`
- independent

### Task 5: underground runs in the world view

- Tests first: `tests/test_underground_lines.py`:
  - `split_runs()`: all one flag gives one run with every point; mixed flags give runs that
    join at the shared stop point; the concatenation (dropping the shared joins) equals
    `pattern_path()`;
  - `world_view()` on the `world` fixture: every `M1` entry has `underground: True`, every
    tram and bus entry `False`, every entry has `route`, `mode`, `path`;
  - with the `riverside` style water mask, a tram hop over the bridge stays on the surface;
  - a suburban rail hop over water is underground (call `hop_underground()` with the mode
    patched, since the fixture has no HÉV);
  - the existing `test_world_view_draws_shaped_lines` still passes (update only if the split
    changes what it counts, and say why in the commit).
- Then: `split_runs()`, `hop_underground()` and the `world_view()` change in `game.py`.
- Files: `src/fare_dodger/live/game.py`, `tests/test_underground_lines.py`.
- Commit: `fix(live): mark underground metro runs in the world view`
- depends on: 4

### Task 6: draw underground runs dashed

- Steps: in `app.js`, `drawStatic()` passes `underground`; filters on `lines-casing` and
  `lines`; new `lines-underground` layer; minimap dash for underground runs.
- Tests: `node --test` and pytest stay green. `sweep.py --only-spots --districts
  lanchid-vizivaros-belvaros`: the M2 under the Danube is a thin dashed line at zoom 14 and
  15.5, trams on the bridges are solid, and the minimap shows the dash.
- Files: `src/fare_dodger/live/static/app.js`.
- Commit: `fix(live): underground metro drawn as a dashed line`
- depends on: 3, 5

### Task 7: fixes from the sweep

- Steps: take the rows marked "fix here" in `docs/design/view-bugs.md`. Re-check each one on
  the branch with tasks 2, 3 and 6 merged (some may be gone). Fix each clear one in its own
  commit (`fix(live): ...`). Phone layout fixes go in `style.css` (the `@media (pointer:
  coarse)` blocks) or `touch.js`. Any pure logic goes in a testable module with a
  `tests/js/*.test.mjs` test; server changes get a pytest test. Do not edit
  `docs/design/view-bugs.md`; report each fix (commit, row id) to the lead for task 8.
- If a row turns out bigger than a small fix, mark it as a follow-up in the report instead.
- Files: depends on the findings; most likely `world3d.js`, `app.js`, `style.css`,
  `touch.js`. The lead may split this task per finding once the list is known; split tasks
  that touch the same file must depend on each other.
- depends on: 0, 2, 6

### Task 8: after captures, report and changelog

- Steps: run the full sweep from the branch with everything merged into
  `results/view-sweep/after/` (same seed). Commit the matching after shots under
  `docs/design/img/view-bugs/after/` (cropped, quantized, same names as before). Complete
  `docs/design/view-bugs.md`: before and after side by side per bug, the status of every
  sweep row, the follow-up list, and the tree count and scan time numbers from task 2. Add
  an entry per fix under `CHANGELOG.md` `[Unreleased]`, `### Fixed`.
- Tests: all checks green; every PNG under 1 MB.
- Files: `docs/design/view-bugs.md`, `docs/design/img/view-bugs/after/*.png`, `CHANGELOG.md`.
- Commit: `docs: view bug report with before and after screenshots`
- depends on: 7

After task 8: `/kit:review`, fixes, `/kit:ship`.

## 5. Tests

- Write tests first in tasks 1, 4 and 5. The pure helpers (`tree-mask.js`, `split_runs()`,
  `crosses_water()`) carry most of the logic, so they get the edge cases.
- Edge cases:
  - trees: a point exactly on a road's clearance edge; a hole inside a hole is not
    supported by the tile data, so not tested; a park whose first point is outside `reach`
    but whose body is inside (unchanged behaviour, not a new test);
  - lines: a pattern with one hop; a pattern that goes underground and back up (three runs);
    two directions of a line with different stop counts (dedupe unchanged);
  - wet hops: hop ends that snap to the same street edge (`route()` returns two points);
    a route that is dry but too long (kept straight); a district without water.
- Fixtures: the mini GTFS (`tests/fixtures/mini_gtfs`) and hand-built `WaterMask` and
  `StreetGraph` objects, as in `tests/test_whole_city.py` and `tests/test_streets.py`. No
  new files under `tests/fixtures/`. Everything runs offline.
- Screenshots are the check for tasks 2, 3, 6 and 7, with the layer order log from the sweep
  script.

## 6. Risks

- **OSM downloads.** `play` always starts the warmer. The sweep only lists the 6 complete
  districts, checks every read before the server starts, and kills the server on a
  "downloading" line. Running the sweep rewrites `data/osm/<slug>/layers.json` for those 6
  (git-ignored, harmless).
- **Tree check cost.** The mask is rebuilt per scan from the loaded tiles. Target: under
  20 ms extra median scan time on desktop and under 40 ms on the phone context in
  Margitsziget (Városliget, used in the old plan, is not downloaded). If it is slower, keep
  a cumulative mask keyed per feature piece and clear it in `setDistrict()`.
- **Labels over houses at a steep tilt** can look like they float. If it reads badly, the
  fallback is street names above the town and place names below it.
- **Railway bridges are not cut out of the water mask.** The water rule in 3.3 applies only
  to suburban rail, so it can only misfire on a HÉV bridge. None is in the 6 districts; if
  one shows up, drop the water rule and keep metro by mode.
- **Rerouted hops are longer**, so those vehicles go a little faster. The detour limit keeps
  this small. The timetable and RAPTOR are not affected.
- **Data shape change.** `lines` entries gain `underground` and may be split into several
  entries per line. The client is served by the same server, so there is no version skew
  after a deploy except for an open tab, which keeps drawing solid lines until reload.
- **Other overnight work** on `overnight/2026-11-29` may touch `app.js` or `world3d.js`. The
  lead rebases `fix/view-bugs-2` before `/kit:ship`.
- **Network.** The sweep needs OpenFreeMap tiles and glyphs, as the game does.
- Deployment: no migration, no config change, no `HOPS_VERSION` bump. Ship with the normal
  `./deploy/update.sh`. Rollback: each fix is its own commit and can be reverted alone.

## 7. Open questions

None blocking. Decisions taken, change them if you disagree:

1. Sweep only the 6 complete districts. The other 15 could be swept with `--no-osm` (tiles,
   trees and labels look the same, but no water mask), as a follow-up.
2. The sweep script stays out of git (`results/view-sweep/sweep.py`). If it proves useful,
   moving it into the repo is a follow-up.
3. The minimap dashes underground runs too, so it matches the map.
