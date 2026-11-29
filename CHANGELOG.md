# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added
- Live game: **Tags mode**. Four spots (A to D) lie in a compact area; Dodgers hold still
  3 s near a spot to tag it, hunters scrub wet tags, and two dry tags win the round for the
  Dodgers. The hunters win by catching everyone or when the 2:30 clock runs out. It has a
  plan phase, tag money and a bonus for finishing a tag, bot Dodgers and hunters for it, a
  hold button on touch, and a mode row in the menu (ADR 0021).
- `fare-dodger balance --mode tags` runs the Tags variants (`configs/balance-tags.toml`).
  The Dodger side wins 37% of bot rounds, below the 50% aim (see ADR 0021 for the options).
- Live game: **the first minute of a Tags round** (ADR 0022). An objective tracker at the top
  (spots A to D with states and rings, Dodgers free, hunters, goal), lettered beacons in the
  3D town and edge arrows with distances, one context action button (also **Space** on
  desktop) for tag, scrub, board, get off, ticket and cancel, and alert banners with sounds
  for tag events.
- Live game: a **suggested route** to the best spot, computed on the server with the RAPTOR
  router from the player's own view only, drawn on the map with a countdown label such as
  "Tram 4 leaves in 20 s". It refreshes every 6 real seconds or when the plan breaks.
- Live game: a start banner with a camera fly-over of the spots, a skippable **60 second
  tutorial** round (one spot, one slow bot hunter, coach prompts) that "Play solo" offers
  until it is done, illustrated **how to play cards** for each side, and a round-end **recap**
  minimap with trails and tag events (sent once after the round, under 20 KB).

### Changed
- Live game: Tags is the default mode, in the menu and on the server (`mode = "tags"` in
  `configs/live.toml`). Classic stays selectable in the Mode row of the menu.
- Live game, desktop: the toast stack under the minimap shows at most 3 toasts for 5 seconds
  (was 5 for 6 seconds), so it covers less of the map.

### Fixed
- Live game, 3D view: trees stay off rivers, roads, rail tracks and house footprints. The
  check that keeps them out now runs only when a park still has spots to plant.
- Live game, 3D view: street, station and place names are drawn above the houses and
  vehicles, so they stay readable at zoom 15.5 and 17.
- Live game: the underground metro is a thin dashed line where it runs under the ground, on
  the map and the minimap, instead of a solid line over the Danube.
- Live game: a vehicle with no route shape, whose straight hop would cross water, now takes a
  bridge route along the streets. Only street vehicles are rerouted; HÉV and ferry hops stay
  straight. A hop that would be a long detour stays straight.

### Security
- Deployment: `GAME_BIND` defaults to `127.0.0.1` in `compose.yaml` and `.env.example`, so
  the game is not published on the LAN by default. The tunnel does not need the host port.
  Set `GAME_BIND=0.0.0.0` to play on your network.
- Deployment: in compose the tunnel container has a fixed address (`TUNNEL_IP`, default
  10.213.77.10 on `GAME_SUBNET` 10.213.77.0/24), and `FARE_DODGER_TRUSTED_PROXIES` defaults
  to that address alone. Before, every private address was trusted, so the host or a LAN
  machine reaching the published port (from the Docker gateway) could set `CF-Connecting-IP`
  and dodge the per-address cap.
- Live game server: the per-address room cap counts an IPv6 address by its /64 network, and
  an IPv4-mapped IPv6 address as its IPv4 address.
- Live game server: resume and leave attempts are limited to 30 a minute per address (the
  same grouping). Over the limit the socket gets an error and is closed.

## [0.3.0] - 2026-11-29

### Performance
- Live game, 3D view: each person is about 12 draw calls instead of about 55. Their parts are
  merged per rigid piece (body, legs, arms, bubble), like the vehicles (5 people, 5 vehicles
  and the jail: 321 draw calls a frame down to 106).
- Houses are built in a Web Worker (`houses-worker.js`, sharing `houses.js` with a 2.5 ms a
  frame fallback on the main thread), so new areas no longer stutter while they load. Houses
  are merged per 300 m square and trees per 400 m square, so squares off screen are skipped.
- Zoomed into the 3D view, the flat map's markers are removed instead of hidden (MapLibre
  moved all of them every frame), and the Bounty Hunters' sight circles are discs in the 3D
  layer. Zoomed out, the ground circles are re-sent to the map only when they change, at most
  5 times a second.
- The map draws at most 1.5 pixels per CSS pixel on Retina and 4K screens.
- Detail level (menu toggle, remembered; low by default on phones, high elsewhere, or
  `?detail=low|high`): low plants trees every 28 m instead of 16 (at most 3000), builds
  houses and trees 250 m beyond the play area instead of 600, and turns off the map's tile
  fades. Switching reloads the page. `?fps=1` shows a frame-rate readout.
- The camera follows you at the same speed whatever the frame rate, so a dropped frame no
  longer jerks it.
- In a headless test (software WebGL, Inner Pest, zoomed in), a frame took 120 ms instead
  of 383 ms.

### Security
- Live game server: `CF-Connecting-IP` is believed only from a trusted proxy
  (`FARE_DODGER_TRUSTED_PROXIES`, default loopback and private ranges). Before, any client
  could send the header and dodge the per-address room cap. Unset or empty means the
  default list; `none` trusts nobody.
- Live game server: number settings (room caps, idle limit, seat holds) must be positive
  and finite, and the room caps whole numbers. Empty means the default; anything else fails
  at startup.
- Live game server: a room counts against the address that created or joined it. A resume
  from another network does not move the count.
- Live game server: a socket that a resume has replaced can no longer act for the seat, and
  the code and token in a resume or leave message are length-capped.

### Changed
- Live game: a lost connection holds your seat on the server. It is held for 60 seconds in
  multiplayer (`FARE_DODGER_RESUME_S`) and 120 seconds in a solo match
  (`FARE_DODGER_RESUME_SOLO_S`), then a bot takes it, as before. A solo match pauses while
  you are away (a phone lock, a network change), and your character stands still meanwhile.
- Live game: Leave and Esc free your seat at once, also while the game is reconnecting.
  Starting a new game first frees a seat saved from an earlier one. Closing the tab no longer
  frees the seat at once.
- Live game: a lost connection shows "Lost the connection to the server." in the menu. It
  replaces the old "Disconnected from the server. Reload to play again." message.
- Live game: when the server is full, a new game closes the room whose players have all been
  away the longest, instead of being refused. Only a room away for at least half its seat
  hold (30 s, or 60 s solo) can be closed this way; otherwise the new game is refused. A
  room with a connected player is never closed this way.
- Live game: an away host hands the room to a connected player after 10 seconds.
- Live game: score and help text write "1:0" and "1 to 6" instead of dashes.
- Live game: the menu has a Detail row (low or high, remembered).
- Live game server: sends `welcome` (player, resume token, room code, and how long the seat
  is held, `grace_s`) before the first lobby or snapshot message. The client ignores messages
  it does not know.
- Live game: faster rounds. A round is 30 timetable minutes (about 3⅓ real minutes, was 4),
  and the Bounty Hunters get a report every 120 timetable seconds (13 real seconds, was 20).
  In a balance spree over four districts the bot Dodger escaped 47% (the old rules: 39%), and
  a Dodger standing still 8%. Shorter rounds alone favoured the Dodger: 25 minutes gave
  55-60% even with reports every 10 seconds.

### Added
- Live game on phones, in portrait and landscape (ADR 0020). Touch is detected with
  `(pointer: coarse)`, and `touch.js` loads only there; desktop keeps its controls and layout.
  - Touch controls: a floating 8-way joystick, a hold-to-sprint button with a stamina ring,
    buttons for menu, sound, compass, fullscreen (where supported), ticket and coffee, a long
    press on the map to ping, and tap a departure to preview it, tap again (or Pick) to wait.
    Pinch zooms and two fingers turn the map while following.
  - Phone layout: a bottom sheet for stops, a compact HUD strip that expands on a tap, a
    foldable minimap, safe-area insets and a touch help card (the "?" button).
  - Web app manifest and icons, so Add to Home Screen opens the game fullscreen.
  - `?fps=1` frame-rate readout and `?detail=low|high`, plus the Detail menu toggle (low by
    default on phones).
- Live game: reconnect to the same match. After a dropped connection the game shows
  Reconnecting and takes your seat back, and after a reload the menu offers Rejoin game. A
  screen wake lock keeps the screen on during a match, where the browser supports it.
- Live game: opened in another tab. If the game is opened somewhere else, the old tab shows
  "Opened in another tab" with a Play here button. It does not reconnect on its own.
- Live game: a favicon for browser tabs.
- Live game: sprint. Hold Shift to run 1.6 times as fast for about 5 real seconds; the ⚡
  stamina bar refills over 12 seconds, and a spent sprint needs a quarter of it back. Both
  sides can sprint; the bots don't.
- Live game: which way a vehicle goes. Each departure has an arrow pointing the way it leaves
  (it turns with the map) and lists the next three stops it calls at. Hovering over a
  departure, or waiting for one, draws its next 1.5 km on the map with arrows; on board, the
  map shows where the ride goes next, and the panel lists the stops after the next one.
- Live game: sound and danger feedback (M mutes). As the Dodger, a heartbeat quickens and a
  red edge pulses as the nearest Bounty Hunter closes in. A catch shakes the screen. Boarding,
  getting off, inspections, coffee, money and escapes have their own sounds, and the Bounty
  Hunters hear each new report.
- Live game: a catch flashes big on everyone's screen ("CAUGHT!" if it's you). In jail you
  get a big countdown to the door opening, and everyone else sees who is locked in and for
  how long.
- Districts can set their own live rules in `configs/live.toml` (`live = { hunter_extra = 4 }`).
- `fare-dodger districts`: writes `docs/districts.md` with an SVG map of every district and its
  balance results. `fare-dodger lengths`: round and match lengths from a spree, with simulated
  matches of each length.
- `fare-dodger balance`: balance sprees. Every rule variant in `configs/balance.toml` (one
  rule at a time, or named combinations) plays the same bot-only rounds in parallel, on four
  districts at the live random start times. They're ranked by how close the bot Dodger's
  escape rate is to 45%, with day vs night and a Dodger standing still as checks (ADR 0019).

### Fixed
- Live game: going back to the menu while offline no longer throws an error; the map
  behind the menu loads again when the connection returns.
- Live game: a line that leaves the district and comes back (say, a bus looping out) no
  longer takes you on one long, slow ride between its last stop out and its first stop back:
  each part inside the district is its own trip. Picking a later departure (keys 4-6) often
  hit one.
- Live game: the Bounty Hunters' map shows the red report circle of every Dodger, not only
  the newest one (the minimap already did).
- Live game, 3D view: street, station and place names are drawn above the houses and
  vehicles, so they stay readable at zoom 15.5 and 17.
- Live game, 3D view: no trees on rivers, ponds, roads, rail tracks or house footprints
  (`tree-mask.js`).
- Live game: the metro is drawn dashed where it runs underground (metro lines, and
  suburban rail over water), also on the minimap, instead of as a solid surface line over
  the Danube.
- Live game: a vehicle whose route has no shape and whose straight hop would cross water
  now crosses on a bridge along the streets (hops that are too long a detour stay straight
  and are logged at start).
- Live game, desktop: the toast stack under the minimap shows at most 3 toasts for 5 s
  (was 5 for 6 s), so it covers less of the map.

### Changed
- Live game: the bot Dodger knows only what a human Dodger knows. It sees the Bounty Hunters
  within 200 m and remembers them for a while. It also knows the top bar's distance to the
  nearest one, and moves on when that turns red. With that, the current rules give 44% over
  four districts, on target, and no variant in the first spree did better.

### Changed (balance)
- Live game: the bigger districts made the Dodger too strong (the bot Dodger escaped 72%).
  Reports now come every 180 timetable seconds (20 real seconds), the hunting side gets
  three extra bots, and bot Bounty Hunters chase within 200 m, as far as their team sees.
  The bot Dodger now escapes 48%.

### Added
- Live game: rounds start at a random time of day: the small hours (🌙 night buses only), the
  morning and evening rushes, midday, evening (ADR 0018). Night bus routes are no longer
  filtered out for never running at rush hour.
- Live game: pings. Press the scroll wheel (middle click) on the map to mark a spot for
  your team, a pulsing 📍 with your name for 8 seconds, also on the minimap. Bots ping too:
  a Bounty Hunter bot marks a Dodger it spots, and a Dodger bot marks a Bounty Hunter
  coming close.

### Changed
- Live game: the two sides see each other only up close (200 m) and zoomed in. The Dodger's
  top bar shows how far the nearest Bounty Hunter is, red when close and green when far
  (ADR 0017).
- Live game: departures and rides show where the vehicle really goes, from the feed's
  `trip_headsign` ("15 → Gyöngyösi utca M"), not the last stop inside the district.
  Networks rebuild once, because the timetable format is now 2.
- Live game: the map stays over Budapest and its surroundings. The camera can't pan out of
  it, so no map tiles load for the rest of the world.
- Live game: vehicles drive in for a moment before their first stop, growing in (fading in
  on the flat map), and drive off after their last stop, shrinking away. They no longer pop
  up at a stop and vanish. You can only board them during the timetabled run.
- Live game: the clock runs at 9x (was 6x), so walking and vehicles are 1.5 times faster on
  screen, and rounds are 35 timetable minutes (still about 4 real minutes). Pings, fines and
  coffee last as many real seconds as before. The timetable time is small, without seconds.
- Live game: buying a coffee reports you to the Bounty Hunters with the usual alert,
  at that exact café. Camping in cafés was too strong.
- Live game: matches are a quick best of 3 or a long best of 6, picked in the menu (for
  solo games and new rooms). Best of 10 was too long. With 3 rounds, halftime comes after round 1.
- Live game: districts are 1.5 times wider (2.25 times the area). Their map data downloads
  again in the background.

### Fixed
- Live game: the minimap of a circular district (15 of the 21) is sized to the whole
  district and draws its outline. It was sized to the stations only, so you could walk off
  its edge.
- Live game: bot Bounty Hunters no longer jump across the district or sprint through houses.
  A journey ending on its arrival second left the bot at its starting station. Bots on foot
  now always walk along the streets at jogging speed, and replan when they miss a vehicle.
- Live game: a room no longer closes in the middle of a match after 2 minutes without a key
  pressed. A Dodger hiding still or riding a long way is playing. During a match the limit
  is five times `FARE_DODGER_IDLE_S`, so 10 minutes by default.
- Live game: 1 to 6 waits for the departure that was on screen. Before, a vehicle leaving
  just as you pressed shifted the list, and you waited for the line below it.
- Live game: nobody can join or switch teams while a match is loading its first district.
  Before, a player who joined then was left out of the match and stuck in the lobby.
- Live game: a player who leaves is played by a bot for the rest of the match. A Bounty
  Hunter used to stay behind as a statue that still caught Dodgers and gave the team
  sight. In later rounds, a departed player still had a human seat that nobody played.

### Changed
- Live game: packages go to landmarks: statues, monuments, museums, churches, theatres and
  other sights from OpenStreetMap, each with its own icon. Every destination is one or two
  rides away. Standing at a package shows where it goes before you take it.
  `package_max_m` is now 2,000 m. Landmarks download in the background; until a district has
  them, its packages go to street spots. ADR 0013 addendum.
- Live game: a Dodger who can't pay a fine no longer loses the round. They go to jail
  instead (see Added). Before, buying a ticket could leave you unable to afford a fine, and
  one ride without a ticket on an inspected trip then lost the round. That decided about 1
  bot round in 5. ADR 0005 addendum.

### Added
- Live game: the jail. A Dodger who can't pay a fine is taken to the district's police
  station, a real one from OpenStreetMap, and held for `jail_s` (30 real seconds). The
  Bounty Hunters are told, and race to get there before the door opens. Bot hunters walk
  from the station to the door. In 3D the jail is a barred cell with a police-blue roof,
  "BÖRTÖN" signs and a siren that flashes while someone is inside. On the flat map it is a
  flashing 🚔 badge. ADR 0016.
- Live game: the whole city. There are 21 districts: the six inner ones and 15 more around
  Budapest, from Óbuda and Újpest to Csepel and Kispest, plus five on the Danube bridges.
  The HÉV suburban trains run too.
  - Districts load on demand. The next round's district loads while the current round is
    played, and at most 6 are kept in memory (`--keep`).
  - Map data is downloaded per district into `data/osm/<district>/`, in the background.
    Districts join the rotation once they are downloaded. ADR 0015.
- Live game: the Danube and other water are walls. Cross on the bridges, so one bank can be
  cut off. Margitsziget and the other islands are dry land.

### Added
- Admin page (`/admin`, on when `FARE_DODGER_ADMIN_TOKEN` is set): version and commit, uptime,
  memory, players, every game with a Close button, the timetable in use, and an **Update now**
  button. The button asks the host's updater (`deploy/install-updater.sh`, a systemd path
  unit) to run `deploy/update.sh`: `git pull` and `docker compose up -d --build`, with progress
  and log shown on the page. ADR 0014.

### Added
- Live game: packages. Dodgers start with 1,000 Ft (was 2,000) and earn 1,200 Ft per
  delivery: take a 📦 with E, carry it to the 🏁 600 to 1,600 m away (marked on the map, the
  minimap and an edge arrow). Only the Dodgers see packages; a caught Dodger loses theirs.
  ADR 0013.

### Fixed
- Live game: every player reads their own round result. A catcher in a 1v1 used to see "The
  Dodger got away" under "Round won!".
- Live game: the Bounty Hunters' edge arrow pointed at random places when zoomed in (targets
  beyond the tilted view's horizon); arrows now follow the map's rotation, and off-view markers
  are hidden.

### Changed
- Live game: walk anywhere except through buildings (OpenStreetMap footprints, downloaded once);
  streets, rail lines, parks and squares are all open, and you slide along walls. This
  replaces walking along street lines and the separate park rules. `--free-walk` is now
  `--no-osm`. ADR 0012.
- Live game: WASD follow the screen (up is the top of the view, two keys make a diagonal),
  right-drag turns the map, and N turns it back to north. Map gestures no longer get cancelled
  by the follow camera.

## [0.2.0] - 2026-10-28

The live game: a real-time, online, 3D version of Fare Dodger, ready to self-host.

### Added
- Online play: create a room (1v1, 2v2 or 3v3) or join one by its code, or play solo. Empty
  places are bots, the hunting side gets two extra bots, a random team runs first, and the
  host starts the match. Every Dodger is a point (escaped: runners, caught: hunters), so a
  round can end 1-1. Players who leave are replaced by bots. ADR 0011.
- Deployment: a multi-stage Dockerfile (uv, non-root) and `compose.yaml` with a `game`
  service on port 8001, `./data` as a volume, a `/healthz` healthcheck, `restart:
  unless-stopped`, a memory limit, and a `tunnel` service (cloudflared, token from `.env`,
  profile `tunnel`). See the README's deployment section.
- Safety caps from the environment: at most 20 rooms, at most 2 rooms per address (using
  `CF-Connecting-IP` behind the tunnel), and rooms close when empty or after 2 minutes without
  input.
- Live prototype (`fare-dodger play`): a real-time, single-player browser game on an inner-Pest
  district. Walk with WASD, wait for and ride real trips, and avoid bot Inspectors who are pinged
  your position every 3 minutes. FastAPI WebSocket server, Leaflet client on OpenStreetMap tiles,
  `configs/live.toml`; ADR 0005.
- Live game: vehicles follow their GTFS shapes between stops instead of straight lines, and
  the map draws route lines along the same paths (cached as `hops.json`).
- Live game: tickets (buy at a stop with T, or ride without one), hidden ticket inspectors on
  35% of trips, and fines that hold you at the next stop and alert the chasers. The chasers are
  now called Bounty Hunters (`n_hunters`). The client has a cartoon look.
- Live game: matches against bots. First to 6 rounds wins, sides switch at halftime, and at
  5-5 sides switch every round until one team leads by two. You can now play a Bounty Hunter
  hunting a bot Dodger. Each round is on one of six Budapest districts (`[[district]]` in
  `configs/live.toml`). ADR 0006.
- Live game: walking follows real OpenStreetMap streets (downloaded once; `--free-walk` to
  skip), for you and the bots. Time runs at 6× instead of 10× (rounds are about 4 minutes),
  and characters jog at 10 km/h. Bounty Hunters now catch you only on the same vehicle or when
  you are both on foot. ADR 0007.
- Live game: smooth route lines. Vehicles stop at their platforms on the route shape instead
  of spiking into the station centre, and shapes are cleaned of spikes and jitter.
- Live game: toy-town graphics. MapLibre on OpenFreeMap vector tiles in a cartoon style, flat
  when zoomed out. Zoomed in, the camera tilts into a three.js 3D town of rounded-cube houses,
  trees, stops, vehicles and people. `tile_url` is now a TileJSON, with a new `glyphs_url`;
  `tile_attribution` is removed. ADR 0008.
- Live game: detailed vehicles (articulated trolleybuses, multi-section trams, metro cars with
  bogies), redesigned characters, facade details and roof props, and smaller people next to
  bigger vehicles. `/models.html` shows every model. ADR 0008 addendum.
- Live game: riders sit inside their vehicle (a pin floats above it), and vehicles bend at their
  bellows and couplers along the path they drive, with some suspension motion. Zooming is
  faster. ADR 0008 addendum.
- Live game: coffee. Real cafés from OpenStreetMap, 4 per district. Press C: 500 Ft and 3
  seconds standing still, then 20 seconds at 16 km/h (the Dodger only). Overpass downloads
  fall back to mirrors. ADR 0009.
- Live game: main menu (pick your starting side, Esc to return), a CS-style top bar with the
  round timer, a 3-second countdown before each round, a minimap (with the reports and your
  team for Bounty Hunters; never the hunters for the Dodger), an edge arrow pointing hunters
  at the latest report, a blue/red get-on/get-off switch, cancelling a get-off with E,
  Bounty Hunters always two more than the Dodgers (`hunter_extra`), parks and squares walkable
  in any direction, and vehicles that appear facing their direction of travel. ADR 0010.

### Changed
- `configs/live.toml` picks the service day automatically (`service_date = "auto"`): the
  busiest Tuesday, Wednesday or Thursday inside the downloaded feed's validity, which is now
  respected by `"auto"` and checked for pinned dates. `configs/default.toml` stays pinned to
  keep the published simulation numbers reproducible.
- MapLibre GL JS 4.7.1, three.js 0.169.0 and the Fredoka font are vendored into the static
  files instead of loaded from unpkg, jsdelivr and Google Fonts.

## [0.1.0] - 2026-10-28

### Added
- `docs/results.md`: bot matchups, rule-variant results on the pinned network, and
  suggested rule changes (mode reveals + position reveal every 2nd round).
- Manual station merges: `station_merge_overrides` in `NetworkConfig`, loaded from the file
  named by `[network] station_overrides` (`configs/station_overrides.toml` merges 12 split
  interchanges; the default network has 421 stations instead of 434). ADR 0001 addendum.
- Simulation runner (`fare-dodger sim`): seeded matchups or `--matrix`, multiprocessing with
  results independent of worker count, `--rule key=value` overrides, results.json / games.csv /
  summary.md with Wilson 95% intervals.
- BeliefInspectors coverage placement (default) and `belief-kmeans` for comparison; ADR 0004.
- Bots: RandomDodger, RandomInspectors, GreedyDodger (max-min Inspector travel time),
  BeliefInspectors (sound belief set via multi-source RAPTOR, k-means coverage).
- Rules engine (ADR 0003): simultaneous 10-minute rounds, journey validation, same-stop and
  same-vehicle catches, position/mode reveals, information-hiding views, random starts with a
  minimum travel-time distance, JSON replay log. `[rules]` section in the config.
- RAPTOR router (ADR 0002): multi-source, mode mask, change times, journey reconstruction;
  property-tested against a brute-force oracle. `fare-dodger reach` and `fare-dodger bench`.
- Playable network build: area filter, frequency-based bus selection, station merging (ADR 0001),
  walking transfers, FIFO route patterns, largest strongly connected component, cached `.npz` timetable.
- `fare-dodger build` and `fare-dodger info`; `configs/default.toml`.
- `fare-dodger download`: cached GTFS download with conditional requests and safe extraction.
- GTFS loading for one service day and time window (polars), automatic midweek date selection.
- Hand-designed mini GTFS fixture for offline tests.
- Project scaffold: uv, src layout, ruff, mypy (strict), pytest, pre-commit, GitHub Actions CI.

### Changed
- `configs/default.toml` pins `service_date = "2026-11-17"` so simulations are reproducible;
  a pinned date missing from the feed now gives an error saying how to fix it.

[Unreleased]: https://github.com/pechkornel/fare-dodger/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/pechkornel/fare-dodger/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/pechkornel/fare-dodger/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/pechkornel/fare-dodger/releases/tag/v0.1.0
