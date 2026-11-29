# Backlog

Low findings and follow-ups from the overnight run, 2026-11-29.
- compose.yaml still says image fare-dodger:0.2.0 while the repo is at 0.3.0 (found in feature 0).

## From the feature 0 security review (low)

- `ratelimit.py`: when the limiter is full (4096 keys) it evicts the oldest window, so an
  attacker with many keys can reset a victim's counter. Resume tokens are 128 bits, so this
  is only a limiter bypass. Option: refuse new keys when full.
- `address_key()` does not unwrap NAT64 (`64:ff9b::/96`) or 6to4 (`2002::/16`); unparsable
  peers all share the key `"?"`. Only matters if the server sees those addresses directly.
- Resume and leave share 30 tries a minute per address, so many phones behind one carrier
  NAT can hit "Too many tries" after a network blip. Option: count only failed attempts.
- compose.yaml: no `cap_drop: [ALL]` or `security_opt: [no-new-privileges:true]` for the
  game container.

## From the feature 0 code review (low)

- CHANGELOG links for `[0.3.0]` and `[Unreleased]` compare against `v0.3.0` and `v0.2.0`,
  which are not tagged yet (only `v0.1.0` exists). They work once the owner pushes the tags.
- The `[0.3.0]` section repeats its headings (`### Changed` 5 times, `### Added` 4, `### Fixed`
  3, plus `### Changed (balance)`), carried over from `[Unreleased]`. Could be merged into one
  heading per type.
- No server-level test for an untrusted IPv4-mapped peer (`::ffff:198.51.100.20`); only the
  `address_key` unit test covers that mapping.

## From the Tags review (low)

- No per-socket message rate cap on the WebSocket (pre-existing). `hold` is not throttled;
  each message is a cheap bool, but a cap (drop past N a second) would stop floods.
- Bot scrubbers count as holding within `tag_radius_m / 2` while still walking towards the
  spot; human hunters must stand still (`HOLD_STILL_M`). Bots finish a scrub about 1 s early.
- `FEINT_PROB = 0.0` turns off the bot Dodger's decoy path in production; it stays as a
  tuning lever (ADR 0021). Remove it if a later spree confirms feints never help.
- Tags balance is 37% bot Dodger wins against the 50% aim. Next levers: sweep the bot
  constants (`GUARD_PENALTY_S`, `HOLD_SHARE`, scrubbers per spot, `FEINT_PROB`), or an owner
  call on `tags_to_win = 1` or a longer round. The sweep configs
  `configs/balance-tags-2.toml` to `-8.toml` can go once that is decided.
- Tags minimap: the four letters still sit close together in the compact 500 m area on the
  district-scale minimap. Centring and zooming the minimap on the spot area would read better.
- Tags phone plan banner shows a doubled shadow box; wet pins stack the letter and "💧13"
  tightly at 46px; the desktop spot arrow label can sit close to the help bar.

## From the view bugs review (low)

- `reroute_wet_hops` calls `StreetGraph.route` (A*, no cap) per wet straight hop at district
  load; an unreachable goal searches the whole street component. Stop once the cost passes
  `MAX_DETOUR * distance + slack`. Only GTFS and OSM data feed it, so not player-triggered.
- `cli.py` prints one stderr line per wet hop left straight, uncapped. Print a count instead.
- View sweep follow-ups (docs/design/view-bugs.md): two districts (Lánchíd, Margit híd) are drawn
  bigger in `configs/live.toml` than their downloaded OSM layers, so a plain run downloads them
  again; phone HUD and stop sheet leave about 40% of the screen for the map; vehicle chains bend
  at corners and metro trains draw on the surface; houses on slopes float; buses in the Castle
  Hill tunnel draw as surface lines; move the sweep tool into the repo; sweep the other 15
  districts later.
- `hop_underground` treats any HÉV hop over water as a tunnel, but `WaterMask` cuts out only
  highway bridges, not railway bridges. It will misfire on a rail-only HÉV bridge once such a
  district has its water layer (none in the current pool).
- `TreeMask.insert` stores a shape in every cell of its bounding box (a long diagonal road
  fills about 50 x 50 cells), and `blocked()` allocates `rings.slice(1)` per check.

## From the first-minute security review (low)

- `recap.py`: tracks and events live as long as the `LiveGame`; set `game.recap = None` after
  `_send_recap` to free them sooner.
- `game.py` `_drop_route`: a player removed without going through `make_bot` or a round end
  keeps one small route cache entry until the game is freed.
- Recap "mine" track is matched by display name (`recap-core.js`); two players named "You" both
  get the thick track. A server-sent own track key would be exact.
- `world3d.js` `updateBeacons`: removed beacons never dispose their per-beacon materials (small,
  bounded leak per district or round change).
- Q, Space and the action button each release the hold without checking the other two.

## From the first-minute design review (low, not fixed)

- Status line says "On foot · walk to a stop to ride" while the suggested route is walk-only.
- The beacon's top disc looks like a flat pink blob at a low angle near the screen edge.
- The "Tram X leaves in" label is rare in real play: the compact spot area makes most routes
  walk-only.
- The ping and goal arrows do not rerun on map move and do not use the HUD no-go areas.
- On a phone the alert banner partly covers the first line of the toast under it; the coach
  strip slightly overlaps the spot arrow label.
- Other "15 s" strings in `intro-core.js` still use a normal space.
- A server flag to drop the "Tagging X..." event text, instead of filtering it in the client.
- While riding off the hint, plan from the ride's next stop instead of only the final walk.
- `ROUTE_BUDGET_PER_S` (20) is a constant; make it a setting if needed.
- "Hold to scrub" was never captured in the browser (the screenshot runs never put a hunter on a
  wet spot). Worth a hand check.
- Classic desktop: the GET ON switch covers the map attribution text at the bottom right (seen in the first-minute smoke check; probably older than this run).
