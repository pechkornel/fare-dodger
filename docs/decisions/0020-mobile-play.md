# 0020: Playing the live game on phones

- Status: accepted
- Date: 2026-11-28

## Context
The live game was built for a keyboard and a mouse. On a phone it could not be played: no
way to move, no way to pick a departure, a layout that covered the map, and a dropped
connection (a screen lock is enough) closed the socket, gave the seat to a bot and, in a
solo match, ended the game. The goal is a game that is fully playable on a phone, in
portrait first and in landscape too, with no change for desktop players.

The plan is in [docs/plans/mobile-play.md](../plans/mobile-play.md).

## Decision
**Touch detection.** The client asks `matchMedia("(pointer: coarse)")`, never the screen
width. On a match it adds `body.touch` and loads `static/touch.js`. Desktop never loads that
file. The query's `change` event is followed, so a tablet that gets a keyboard switches
back. The old `max-width: 640px` rules now apply only to `(pointer: fine)`, so a narrow
desktop window keeps its layout and phones get the new one.

**Controls.**
- A floating joystick on the left thumb. It is 8-way: it sends the same `keys` booleans as
  WASD, with a dead zone and some hysteresis. The protocol does not change.
- Hold-to-sprint button with the stamina as a ring, buttons for the keyboard-only actions
  (menu, sound, compass, ticket, coffee, follow), and a long press on the map to ping.
- Departures: tap a row to preview its route, tap again or press Pick to wait for it.
- Pinch zooms around the player and two fingers turn the map, both while following.

**Resume after a dropped connection.**
- After `create`, `join` or `solo` the server sends `welcome` (pid, token, code) before any
  other message. The token comes from `secrets.token_urlsafe`.
- A new hello `resume` with the room code and token swaps in a new socket. The token is
  compared in constant time. The per-IP cap is not checked, because a phone that changes
  from Wi-Fi to mobile data changes its address.
- A closing socket marks the member away and clears their keys. The seat is held for
  `FARE_DODGER_RESUME_S` seconds (default 60). Then the usual `leave()` runs and a bot
  takes the seat. A socket that was replaced by a resume cannot drop the player when it
  closes late.
- Leave and Esc send `{"type": "leave"}` first, so a deliberate exit still frees the seat
  at once.
- **A solo match pauses while its only player is away**, and waits as long as the in-match
  idle limit (10 minutes). Nobody else is playing, so pausing costs nobody anything, and a
  phone lock should not lose a round. In multiplayer the round goes on and the character
  stands still.
- The client keeps `{code, token}` in `sessionStorage`, shows a Reconnecting banner, retries
  with backoff and on `online` and `visibilitychange`, and offers "Rejoin game" in the menu
  after a reload. A screen wake lock keeps the screen on during a match, where supported.

**Phone layout.**
- Portrait: a bottom sheet for the stop (at most three departures, scrolls inside, can be
  folded), a compact HUD strip that expands on a tap, and a minimap that grows or folds.
  The map's padding is taken from the measured top bar and bottom controls, so following
  keeps the player in the visible gap.
- Landscape: safe-area insets left and right, the departures as a right column, the HUD
  strip at the top left.
- Text is at least 14 px, tap targets at least 44 px, inputs 16 px (no iOS zoom on focus).

**Detail level.** Coarse pointers default to low detail (trees every 28 m instead of 16, at
most 3000, houses and trees 250 m beyond the play area instead of 600, no tile fades). The
menu has a Detail row (remembered), and `?detail=low|high` overrides it. `?fps=1` shows a
frame-rate readout.

**Not built.**
- No service worker. It would keep old game code after an update. The manifest, icons and
  meta tags are enough for Add to Home Screen on iOS, and Chrome on Android offers it too.
- Fullscreen button only where `document.fullscreenEnabled` (Android Chrome). iPhone Safari
  has none for elements; there the home-screen app is the way.
- A flat 2D mode (task 8b). See the measurements below.

## Measurements
Headless Chromium, 390x844, touch, CPU throttled 4x, a 30 s solo round:

| Setup | High detail | Low detail |
|---|---:|---:|
| Metal GPU on an M3 Mac | 60 fps | 60 fps |
| SwiftShader (software GL), CPU x4 | about 20 fps | about 20 fps, with about 20% more frames |

Caveat: CPU throttling does not slow the GPU, so the Mac numbers say little about a phone.
SwiftShader does all drawing on the CPU, so a real mid-range phone should lie between the
two rows (not measured). The flat 2D mode was not built, pending a check on a real phone,
because it would change what the Dodger sees: in the flat view the Bounty Hunters are
hidden below the toy-town zoom, so the rule would have to change.

## Consequences
- Phones can play a full match, solo or online, and come back after a lock or a network
  change within a minute.
- Desktop code paths are unchanged. The only visible desktop change is the Detail row in
  the menu.
- **The per-IP cap trade-off.** Away members still count towards the cap. A player whose
  phone dropped can be refused a new game from the same address for up to the grace
  period. We kept it that way to stop paused solo rooms piling up behind one address.
- The server now sends `welcome` first, and the client ignores messages it does not know.
- The 8-way joystick gives the same eight directions as WASD, so movement feels like the
  keyboard's. It is not analog.
- `touch.js` has no unit tests, only browser checks by hand and by script.
- Real-phone behaviour (safe areas, iOS pinch, frame rate, network change) is unverified.

## Alternatives
- **Analog joystick** (an optional `dir` angle in `keys`): smoother movement, but a
  protocol and server change. Left as a follow-up.
- **Detect by screen width:** wrong for a narrow desktop window and for big tablets.
- **Service worker for offline play:** the game needs the server anyway, and a stale cache
  after an update is worse than a slow first load.
- **Always pause on a lost connection:** unfair in multiplayer, where the other players
  keep playing.
- **Tell phones to use a flat 2D map:** would cut cost, but changes what the Dodger sees.
- **A native or Capacitor app:** much more work, with app stores. A web app with a manifest
  is enough.
