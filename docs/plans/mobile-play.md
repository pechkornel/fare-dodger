# Plan: play the live game on phones

- Branch: `feat/mobile-play` (one branch, one PR)
- Status: built
- Date: 2026-11-28

## Goal

The live game is fully playable on a phone, in portrait first and in landscape too. The
desktop layout, keys and look do not change. Desktop does get the reconnect, the seat hold,
the wake lock and the other changes listed in ADR 0020.

## How touch is detected

`matchMedia("(pointer: coarse)")`, never the screen width. At page load, `app.js` calls
`applyPointer()` from `init()`, which adds `body.touch` and loads `touch.js` on a coarse
pointer. It listens for the media query's `change` event, so a tablet that gets a keyboard
and trackpad switches back. All new CSS sits under
`body.touch` or `@media (pointer: coarse)`. The present `@media (max-width: 640px)` block
becomes `@media (max-width: 640px) and (pointer: fine)`, so a narrow desktop window keeps
what it has today and phones get only the new layout.

## What the code does today (facts the plan depends on)

- `app.js` already treats touch partly: `pressed` pauses the camera loop while a finger is
  down, and pinch zoom updates `cam.zoom`. Bug: `touchend` sets `pressed = false` when
  one of two fingers lifts. Fix: `pressed = ev.touches.length > 0`.
- `dragstart` turns follow off. On a phone, a pinch or a two-finger turn must keep follow
  on; only a one-finger drag turns it off.
- The camera is a `jumpTo` loop; WASD are sent as booleans plus `map.getBearing()`, and
  `rotate` re-sends held keys. The joystick reuses `sendKeys()` unchanged.
- Departures: hover sets `hoverLine` (preview), keys 1 to 6 send `{"type": "wait",
  index, trip}`. The stop panel is rebuilt every snapshot, so taps must be matched by
  `data-line`, not by element.
- Pings: middle mouse button sends `{"type": "mark", pos}`.
- `#buy`, `#coffee`, `#take-parcel`, `#ride-toggle`, `#follow`, `#again`, `#to-menu`
  already work with a tap (pointerdown or click).
- Edge arrows use a hard-coded frame (60 px sides, 110 px top, 120 px bottom).
- Server: when a socket closes, `leave()` runs at once. The player's seat goes to a bot
  (`make_bot`), and a room with no members closes. So today a phone that locks for a few
  seconds loses the match, and a solo match is gone. There is no way back in.

## Decisions I made (reversible, inside this scope)

1. **Joystick is 8-way.** It sends the same `keys` booleans as WASD, quantised to 8
   directions with a dead zone (25 % of the radius) and hysteresis (so it doesn't flicker
   between two directions). No protocol change. Analog movement would need a new field in
   `keys`; suggested follow-up, not in this plan.
2. **Sprint is hold to sprint**, like Shift, on a button right of the joystick area, with
   the stamina bar as a ring around the button.
3. **Reconnect uses a resume token with a grace period.** Details in task 1. In
   multiplayer the round goes on while you are away: your character stands still (keys
   cleared) for up to 60 s, then a bot takes the seat as today. **A solo match pauses**
   while its only player is away (its seat is held for `FARE_DODGER_RESUME_SOLO_S`, 120 s by
   default), because a phone lock in solo should not cost you the round. In solo nobody else is waiting, so pausing
   is fair.
4. **Lower detail on coarse pointers by default**, with a "Detail: low / high" toggle in the
   menu (remembered in localStorage). The flat 2D fallback is built only if low detail
   still measures under 30 fps (task 8b). Reason: in the flat view the Dodger never sees
   the Bounty Hunters (CSS hides them below the toy-town zoom). A flat mode needs that
   rule changed, which touches game feel.
5. **No service worker.** It would cache old game code after an update. The manifest,
   icons and meta tags are enough for Add to Home Screen on iOS. Chrome on Android still
   offers "Add to Home screen". It may not offer a full "Install". I will check and report.
6. **Fullscreen button only where `document.fullscreenEnabled`** (Android Chrome). iPhone
   Safari has no element fullscreen; there the home-screen app is the fullscreen path.
7. **Menu (Esc) keeps the `confirm()` dialog** on touch, as on desktop.

## Tasks

Each task is one `kit:implementer` run, in order, on `feat/mobile-play`. Each ends with
`uv run ruff check`, `uv run ruff format --check`, `uv run mypy` and `uv run pytest -q`
green. Front-end tasks are also checked in the browser at 390x844 with touch emulation.

### Task 0: "before" screenshots (no code change)

A Playwright script in the session scratchpad (not committed). Run with `uv run --with
playwright`; `playwright install chromium` downloads a browser to the user cache, outside
the repo. It starts `fare-dodger play --no-osm` on a free port and captures menu, lobby,
a running solo round (walking, at a stop with departures, riding) and the result card.
Each at 390x844 and 844x390 (touch, `isMobile`, device scale 3) and at 1440x900 (desktop,
mouse). Saved under `docs/img/mobile/before/`. Only the 3 or 4 most useful ones are
committed (the 1 MB file cap applies); the rest stay in the scratchpad.

### Task 1: server, resume after a dropped connection (tests first)

- `Member` gets `token: str` (`secrets.token_urlsafe(16)`) and `away_since: float | None`.
- After `create`, `join` or `solo`, the server sends `{"type": "welcome", "pid": ...,
  "token": ..., "code": ...}` once, before the first lobby or snapshot message.
- New hello `{"type": "resume", "code": str, "token": str}`. It matches a member by room
  code and token (`secrets.compare_digest`), swaps in the new socket, clears `away_since`
  and sends `welcome` again. The per-IP cap is not checked on resume, because a phone
  that moves from Wi-Fi to mobile data changes IP. A wrong or expired token gets
  `{"type": "error", "message": "That game has ended or your place was given to a
  bot."}`.
- When a socket closes, `play()` no longer calls `leave()` at once. It marks the member
  away and clears their keys (`Keys()`), but only if the member's socket is still this
  socket: after a resume, the old socket closing must not drop the player.
- `run_room` drops members who have been away longer than `caps.resume_s` (new `Limits`
  field, env `FARE_DODGER_RESUME_S`, default 60) through today's `leave()`. Snapshots and
  lobby messages skip away members.
- Solo pause: when the room has one member, a match in progress and that member is away,
  `step_match` does not step the game (like the round countdown freeze). The grace for that
  case is `FARE_DODGER_RESUME_SOLO_S` (120 s by default), not the in-match idle limit.
- A player who presses Leave or Esc still leaves at once: the client sends
  `{"type": "leave"}` before closing, which calls `leave()`.
- Tests in `tests/test_live.py` (or a new `tests/test_live_resume.py`), with `resume_s`
  set small:
  - resume within the grace keeps the same pid and seat, and snapshots continue;
  - a wrong token, or a resume after the grace, gets the error;
  - after the grace, a bot plays the seat and an empty room closes;
  - the old socket closing after a resume does not drop the player;
  - a solo game does not advance while its player is away;
  - `leave` drops the player at once;
  - resume is not refused by the per-IP cap.
- Update the protocol docstring at the top of `server.py`, `.env.example` and the
  CLAUDE.md env list.

### Task 2: touch foundation (`touch.js`, `index.html`, `style.css`, small `app.js` hooks)

- Viewport meta: `width=device-width, initial-scale=1, viewport-fit=cover`. Body and
  `#map` use `100dvh` (with `100vh` before it as a fallback). `html, body {
  overscroll-behavior: none }`. `body.touch.playing { touch-action: none }`. Safari's
  `gesturestart` is prevented during a match, so pinching the HUD does not zoom the page.
  This blocks page scroll, page zoom and pull-to-refresh. Menu, lobby and result cards
  keep `touch-action: pan-y` with an inner scroll.
- `pixelRatio: 1` on coarse pointers (desktop keeps `MAX_PIXEL_RATIO` 1.5).
- Map gestures: `touchZoomRotate.enable({ around: "center" })`, so a pinch zooms around
  the player while following. The multi-touch `pressed` fix. Follow stays on for pinch
  and rotate, and turns off only for a one-finger pan. The camera loop resumes when the
  last finger lifts.
- `map.setPadding()` from the measured top bar and bottom controls (ResizeObserver,
  touch only), so following keeps the player in the visible gap. The edge-arrow frame
  reads the same padding instead of the hard-coded numbers. Desktop keeps padding 0 and
  its numbers.
- `visibilitychange` (hidden) and `pagehide` release all keys and the joystick. Mobile
  Safari does not always fire `blur` on lock.
- `app.js` exports, or passes, the few things `touch.js` needs (`keys`, `sendKeys`,
  `send`, `setFollow`, `map`, `zoomBy`). No behaviour change for mouse and keyboard.

### Task 3: joystick and sprint

- A floating joystick in the bottom-left zone: it appears where the left thumb lands
  (inside a zone of about 45 % width by 40 % height) and hides on release. Base 120 px,
  knob 56 px, `touch-action: none`, pointer events with `setPointerCapture`, and multi-touch
  safe (tracked by `pointerId`).
- Screen vector to 8-way `up/down/left/right` booleans, as above. `sendKeys()` is sent only
  when the set changes. The bearing comes from `map.getBearing()` as today, so up means the
  top of the screen at any map turn.
- Sprint button (64 px) right of the joystick zone, hold to sprint, with the stamina ring.
  On touch the existing `#stamina` bar is hidden in favour of the ring.
- The joystick zone sits outside the map container, so MapLibre never sees those touches.
  To verify: a joystick finger plus a pinch finger together.

### Task 4: buttons for the keyboard-only actions, and long-press ping

- Top-right cluster (44 px minimum each): menu (Esc), sound on/off (M, with the icon
  reflecting the state), compass (N: the needle turns with the bearing; tap for north up),
  fullscreen (task decision 6).
- Next to the ride toggle: ticket (T) when at a stop with a wallet, coffee (C) when at a
  café, both only when they apply, with the price on the button. The existing chips in the
  stop panel still work.
- `#follow` gets its touch size and position above the controls; the text says "Follow me"
  without "(F)" on touch.
- Long press on the map (500 ms, one finger, moved under 10 px, no second finger) sends
  `mark` at that point. A ring fills while you hold, plus `navigator.vibrate(15)` where it
  exists. iOS callout and text selection are switched off on the map.
- Text on buttons comes from one place, so the desktop keeps "(F)", "(Enter)" and so on,
  and touch drops the key names.

### Task 5: departures by tap

- On touch, a tap on a departure row previews its route (sets the same state hover sets
  today) and shows a "Pick" button in that row. A second tap on the row, or Pick, sends
  the same `wait` message as keys 1 to 6. A tap elsewhere clears the preview. Taps are
  matched on `pointerup` by `data-line`, within 10 px of the `pointerdown`, so the
  per-snapshot redraw cannot lose them. Mouse hover is unchanged (`pointerType ===
  "mouse"`).
- Rows are at least 44 px high on touch. The key-number column is hidden there.

### Task 6: phone layout (portrait first, then landscape)

Portrait 390x844:

- Top: the top bar spans the width under the safe-area inset (score, timer, threat), with
  the menu, sound and compass cluster on its right.
- HUD: one compact strip under the top bar (role, money, tickets, radar bar, status line).
  Tap to expand to the full HUD; tap again to fold. The logo is hidden on touch.
- Stop and café panel: a bottom sheet above the controls. It shows at most 3 departure
  rows, scrolls inside for more, and has a fold handle. Package and café rows go in the
  same sheet.
- Minimap: 112 px, top right under the top bar; tap to grow to 200 px or fold to an icon.
- Feed: at most 2 toasts, narrower, under the HUD strip, 4 s each.
- Controls row: joystick zone left, sprint, then ticket and coffee and the ride toggle
  right (the toggle is made compact but stays at least 64 px high).
- Countdown, burst and jail banner are scaled to fit 390 px width.

Landscape 844x390:

- Safe areas left and right (the notch). The top bar is compact at the top centre. The HUD
  strip is on the top left. The departures sheet is a right column. Joystick bottom left;
  sprint and the ride toggle bottom right. The minimap is folded by default.

Everywhere on touch:

- `env(safe-area-inset-*)` on all edge-anchored elements. Text at least 14 px (secondary
  12 px). Tap targets at least 44 px.
- Help: `#help` is hidden on touch, and a "?" button opens a touch help card ("Left thumb:
  move · hold ⚡ to sprint · tap a departure to see it, tap again to wait · long press the
  map to ping · pinch to zoom, two fingers to turn").
- How to play: the controls `<li>` gets a touch version. Both are in the HTML, and CSS shows
  one of them.
- Menu, lobby and result cards: full-width bottom-anchored cards, with the main buttons in
  the lower half (thumb reach), stacked 48 px buttons, and the name and code inputs at
  16 px (so iOS does not zoom on focus). The lobby teams sit side by side in portrait.

### Task 7: reconnect and keep awake (client)

- Store `{code, token}` from `welcome` in `sessionStorage`.
- On an unexpected close, or when no message arrives for 3 s during a match (catches a
  half-open socket after a network change), show a "Reconnecting…" banner. Retry `resume`
  with backoff (0.5, 1, 2, 4 s, then every 5 s) until the server refuses or the grace
  passes. Then go to the menu with the server's message. Retry at once on
  `visibilitychange` to visible and on the window `online` event.
- After a reload during a match, the menu offers "Rejoin game ABCD" if a token is stored.
- Leave and Esc send `{"type": "leave"}`, then close (task 1).
- Wake Lock: `navigator.wakeLock.request("screen")` while a match runs, again on
  `visibilitychange` to visible, released in the menu. It fails quietly where it is not
  supported.

### Task 8: performance

- `ToyTown` takes a `detail` option. Low detail: trees spaced 28 m instead of 16, at most
  3000 instead of 10000, reach margin 250 m instead of 600; houses only within the reach
  margin; MapLibre `fadeDuration: 0` and `antialias: false`. The exact numbers are tuned by
  measurement.
- `?fps=1` shows a small frame-rate readout (off by default, both platforms).
- Measurement script (scratchpad, Playwright over CDP): 390x844, touch, `Emulation.
  setCPUThrottlingRate` 4, a 30 s solo round walking and riding. It reports median fps and
  the 5th percentile, for high and low detail. Results go in the PR text and the ADR.
- Caveat to report honestly: CPU throttling on a Mac does not slow its GPU, so this
  overstates a phone. I will ask you to check once on a real mid-range phone (Android
  Chrome remote debugging, or just the `?fps=1` readout).
- **8b, only if low detail is still under 30 fps:** a flat mode that caps zoom below
  `SWITCH_ZOOM`, keeps pitch 0 and shows the in-sight Bounty Hunters as flat markers.
  That is a rule change for the Dodger's view, so I will check with you before building it.

### Task 9: web app manifest and icons

- `manifest.webmanifest`: name "Bliccelő", short name, `start_url: "./"`, `display:
  standalone`, `orientation: any`, theme and background colours from the palette, icons
  192, 512 and 512 maskable. Also `apple-touch-icon` (180 px), `theme-color`,
  `apple-mobile-web-app-capable` and the status bar style meta tags.
- Icons: an SVG source (`icon.svg`, the B on the sun yellow with the ink border) plus PNGs
  rendered from it once by the Playwright script, committed (each a few KB).
- Server test: `/manifest.webmanifest` is served, is valid JSON, and every icon it lists
  is served with an image type. Add the `.webmanifest` MIME type if Starlette serves it as
  text.

### Task 10: "after" screenshots, docs

- The same captures as task 0 into `docs/img/mobile/after/`, plus touch-only states (HUD
  expanded, departure preview with Pick, long-press ring, reconnect banner). The desktop
  before and after are compared with a pixel diff to show that nothing changed.
- `docs/decisions/0020-mobile-play.md` (touch detection, 8-way joystick, resume token and
  grace, solo pause, low detail, no service worker; with alternatives).
- `CHANGELOG.md` `[Unreleased]`: Added (touch controls, phone layout, resume, manifest,
  wake lock) and Changed (solo pauses while away).
- README: a short "Playing on a phone" section. CLAUDE.md: `FARE_DODGER_RESUME_S`.

Then `/kit:review`, fix what it finds, and `/kit:ship`.

## Files touched

- `src/fare_dodger/live/server.py`: resume, away, leave message, grace, solo pause
- `tests/test_live.py` or `tests/test_live_resume.py`: new tests
- `src/fare_dodger/live/static/index.html`, `style.css`, `app.js`: touch hooks, layout,
  reconnect
- `src/fare_dodger/live/static/touch.js` (new): joystick, buttons, long press, departure taps
- `src/fare_dodger/live/static/world3d.js`: `detail` option
- `src/fare_dodger/live/static/manifest.webmanifest`, `icon.svg`, `icons/*.png` (new)
- `docs/decisions/0020-mobile-play.md`, `CHANGELOG.md`, `README.md`, `CLAUDE.md`,
  `.env.example`, `docs/img/mobile/`

Not touched: `vendor/`, the game rules (except the solo pause), bots, `admin.*`.

## Risks

- **MapLibre touch handlers and the `jumpTo` loop.** A pinch during a follow could fight
  the loop. Mitigation: the loop pauses while any finger is down, and the pinch uses
  `around: "center"`. Checked by hand in the emulator; real-device feel may differ.
- **The joystick finger leaking into the map.** MapLibre only counts touches whose target
  is inside its container, so a sibling joystick should be ignored. To verify in task 3.
- **Size.** Front-end changes are probably 700 to 1000 lines, server about 120 plus tests.
  It is one PR as you asked, with one commit per task so review stays readable.
- **No "designer" agent exists in this setup.** I'll use Playwright scripts from the
  scratchpad for screenshots and fps. The browser download (about 150 MB) goes to the user
  cache.
- **Emulated fps is not a phone.** See task 8.

## Suggested follow-ups (not in this plan)

- Analog joystick: an optional `dir` angle in `keys`, so movement is not limited to 8 ways.
- Spectating, or getting your seat back next round after the grace has run out.
- Haptics for catches and inspections (Android only).

## Outcome

Built on `feat/mobile-play`, one commit per task. ADR: [0020](../decisions/0020-mobile-play.md).

What was built:
- Task 0: before screenshots (`docs/img/mobile/before/`).
- Task 1: server resume (welcome, token, `resume`, `leave`, away members, grace
  `FARE_DODGER_RESUME_S`, solo pause) with tests in `tests/test_live_resume.py`.
- Task 2: touch foundation (`touch.js`, viewport and dvh, gesture handling, map padding).
- Task 3: joystick and sprint ring.
- Task 4: buttons and long-press ping.
- Task 5 (departures by tap with Pick) and task 6 (phone layout), built in the order 6
  then 5.
- Task 7: reconnect banner, Rejoin, wake lock.
- Task 8: detail level (low by default on phones), Detail row, `?fps=1`, `?detail=`.
- Task 9: manifest and icons, with a server test.
- Task 10: after screenshots (`docs/img/mobile/after/`), ADR, changelog, README.

Review fixes (after the first review, on the same branch):
- Solo seats are held for `FARE_DODGER_RESUME_SOLO_S` (120 s by default), not for the 10
  minute in-match idle limit. A solo match still pauses while its player is away. Multiplayer
  keeps `FARE_DODGER_RESUME_S` (60 s).
- A new hello `leave` (code and token) frees a held seat from a new socket. The client sends
  it before Play solo, Create or Join when it has a saved seat, and when the player quits
  while reconnecting.
- At the room cap, the room whose members have all been away the longest is closed before a
  new game is refused, if they have been away for at least half its seat hold.
- A room counts against the address that created or joined it, and a resume never moves that
  count. `CF-Connecting-IP` is believed only from a peer in `FARE_DODGER_TRUSTED_PROXIES`
  (default loopback and private ranges).
- A socket that a resume replaces is closed with code 4001. Its tab shows "Opened in another
  tab" with "Play here" and does not reconnect on its own. Only the socket that owns a seat
  can speak for it.
- `welcome` carries `grace_s`. The client gives up at `grace_s` plus 10 s.
- An away host hands the room to a connected player after 10 s.
- Only real input moves the idle clock.
- The code and the token of a resume or leave hello are length-capped (8 and 64 characters).
- Client: departure taps and Pick work with any finger. A reconnect lets go of the joystick
  and the sprint button. The watchdog records when the message handler ran, not when the
  message arrived, and relies on the stall detector and the `visibilitychange` reset to
  tolerate stalls and waking.
- Tests: the resume tests run on a fake clock (`create_app(clock=...)`). The pure touch
  helpers moved to `touch-core.js`. Their Node tests (`tests/js/touch.test.mjs`) run in CI on
  Ubuntu and Windows, with Node 22.

Deviations from the plan:
- Tasks 5 and 6 were swapped: the layout came first, so the departure taps were built into
  the bottom sheet.
- Task 8b (flat 2D mode) was not built. It waits for an fps check on a real phone, because
  it would change what the Dodger sees.
- In landscape the Pick button sits on its own line in the row.
- In portrait the big minimap folds the stop sheet in, so the two do not overlap.

Open items for you (not checkable on a Mac):
- iOS Safari: pinch and `gesturestart` (the page must not zoom during a match).
- Safe-area insets on a phone with a notch, in both orientations.
- Frame rate with `?fps=1`, on low and on high detail, on a real mid-range phone. If low is
  under 30 fps, decide on the flat mode.
- Reconnect after a real network change (Wi-Fi to mobile data).
- Add to Home Screen on iOS and on Android (does Chrome offer a full Install?).

Suggested follow-ups:
- Analog joystick (an optional `dir` angle in `keys`).
- Get your seat back after the grace has run out.
- Desktop: hovering a departure marks all rows of the same line (pre-existing).
- `fare-dodger play --no-osm` still downloads the landmarks.
- `--seed` does not fix the first role, the start time or the spawn.
- Unit tests for the DOM and gesture code in `touch.js`. The pure helpers already have Node
  tests (`touch-core.js`).
- A script in the repo that renders the icon PNGs from `icon.svg`.
- The default trusted proxy list includes all private ranges while compose binds `0.0.0.0`
  by default, so a peer on the LAN can spoof `CF-Connecting-IP` and dodge the per-address
  cap. Use `GAME_BIND=127.0.0.1`, or narrow `FARE_DODGER_TRUSTED_PROXIES` to the tunnel
  container.
- The per-address cap keys on the exact IPv6 address, so one host with many addresses in a
  /64 gets many slots. Key IPv6 by its /64.
- Leave and resume hellos have no rate limit. Guessing a token is infeasible, so the risk is
  only connection spam.
