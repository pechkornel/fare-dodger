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
width. At page load, `init()` calls `applyPointer()`, which adds `body.touch` and loads
`static/touch.js` on a coarse pointer. Desktop never loads that file. The query's `change`
event is followed, so a tablet that gets a keyboard switches
back. The old `max-width: 640px` rules now apply only to `(pointer: fine)`, so a narrow
desktop window keeps its layout and phones get the new one.

**Controls.**
- A floating joystick on the left thumb. It is 8-way: it sends the same `keys` booleans as
  WASD, with a dead zone and some hysteresis. The protocol does not change.
- Hold-to-sprint button with the stamina as a ring, buttons for the keyboard-only actions
  (menu, sound, compass, ticket, coffee, follow), and a long press on the map to ping.
- Departures: tap a row to preview its route, tap again or press Pick to wait for it. Any
  finger does this, not only the first one.
- Pinch zooms around the player and two fingers turn the map, both while following.

**Resume after a dropped connection.**
- After `create`, `join` or `solo` the server sends `welcome` (pid, token, code, grace_s)
  before any other message. The token comes from `secrets.token_urlsafe`. `grace_s` is how
  long this seat is held.
- A new hello `resume` with the room code and token swaps in a new socket. The token is
  compared in constant time. The socket it replaces is closed with code 4001 and the reason
  "replaced". The per-IP cap is not checked on resume, because a phone that changes from
  Wi-Fi to mobile data changes its address.
- A replaced tab does not reconnect on its own. It shows "Opened in another tab" with
  "Play here" (resume again) and "Main menu". Otherwise two tabs would take the seat back
  and forth.
- Only the socket that owns a seat can speak for it. A replaced socket that is still open
  cannot send actions.
- A closing socket marks the member away and clears their keys. The seat is held for
  `FARE_DODGER_RESUME_S` seconds (default 60). Then the usual `leave()` runs and a bot takes
  the seat. A socket that was replaced by a resume cannot drop the player when it closes late.
- **A solo match pauses while its only player is away.** Its seat is held for
  `FARE_DODGER_RESUME_SOLO_S` seconds (default 120), and the match does not advance in the
  meantime. Nobody else is playing, so pausing costs nobody anything, and a phone lock should
  not lose a round. In multiplayer the round goes on and the character stands still.
- The idle clock moves only on real input (a key held or sprint, or an action such as use,
  ticket or start), never on a pause, a resume or an all-false `keys` message. A paused solo
  room closes at the 120 s hold or at the in-match idle limit counted from the last real
  input, whichever comes first. Example: a Dodger who stood still for 9 minutes and then
  locked the phone is closed about 60 s later, at the 10 minute limit, not after 120 s.
- **Leave hello.** `{"type": "leave", "code", "token"}` frees a held seat at once, from a
  new socket. It answers `left` and closes. A token that matches nothing just closes. The
  client sends it in three cases: before Play solo, Create or Join when it has a saved seat
  (so a new game does not wait for the old seat), and when the player quits while the game
  is reconnecting.
- Leave and Esc in a connected game send `{"type": "leave"}` first, so a deliberate exit
  still frees the seat at once.
- The code and the token of a resume or leave hello are length-capped (8 and 64 characters;
  the real ones are 4 and 22).
- An away host hands the room to a connected player after 10 seconds.
- The client keeps `{code, token}` in `sessionStorage`, shows a Reconnecting banner, retries
  with backoff and on `online` and `visibilitychange`, and gives up at `grace_s` plus 10
  seconds. After a reload, the menu offers "Rejoin game". Reconnecting also lets go of the
  joystick and the sprint button. The watchdog records when the message handler ran
  (`performance.now()` in `onmessage`), not when the message arrived. It relies on a stall
  detector and a reset on `visibilitychange` to give a frozen or throttled page one more
  period before it calls the socket dead.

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

**Desktop.** Desktop gets these changes too, and its layout and controls are otherwise
unchanged:
- The reconnect: the Reconnecting banner, automatic resume, and "Rejoin game" after a reload.
- The seat hold on the server (60 s, or 120 s solo), instead of freeing the seat at once.
- The "Opened in another tab" card.
- A screen wake lock during a match, where the browser supports it.
- "Lost the connection to the server." in the menu, in place of the old toast.
- The Detail row in the menu.
- Score and help text without dashes ("1:0", "1 to 6").
- A favicon.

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
  change within 60 seconds (120 seconds in a solo match).
- **The per-IP cap.** A room counts against the address that created or joined it. A resume
  never changes that count, because a phone can change address. A held seat keeps its room
  counted until the hold ends. A new game gives up a saved seat first (leave hello), so the
  count usually drops at once. At the room cap, the room whose members have all been away the
  longest is closed before a new game is refused, but only if they have been away for at
  least half its seat hold (30 s, or 60 s solo), and only after the new game passed the
  per-address check. A room with a connected member is never
  closed that way.
- **The per-IP cap trade-off.** A player whose phone dropped can be refused a new game from
  the same address, but only until the hold ends (60 s, or 120 s solo), and only when no
  saved seat was given up. Earlier, a paused solo room held its address for up to 10 minutes.
  The shorter solo hold keeps paused rooms from piling up behind one address.
- **Trusted proxies.** `CF-Connecting-IP` is believed only from a peer in
  `FARE_DODGER_TRUSTED_PROXIES` (default loopback and private ranges). From any other peer,
  the socket's own address counts. Unset or empty means the default list, because compose
  passes an unset variable as empty; `none` trusts nobody.
- **Duplicated tabs.** A duplicated tab has the same saved token. If it has not been replaced
  yet and it starts a new game, its leave for the saved seat frees the seat the other tab
  holds. The other tab then shows that it could not reconnect. A replaced tab that is
  reloaded has the same token, so the same can happen. This is rare, and we accept it.
- The server now sends `welcome` first, with `grace_s`, and the client ignores messages it
  does not know.
- The 8-way joystick gives the same eight directions as WASD, so movement feels like the
  keyboard's. It is not analog.
- Real-phone behaviour (safe areas, iOS pinch, frame rate, network change) is unverified.

## Testing
- The resume and seat tests (`tests/test_live_resume.py`) run on a fake clock. `create_app`
  takes a `clock` argument, and each test advances it by hand. Expiry therefore does not
  depend on real time. A short poll waits for the room loop to run, but no test waits for a
  grace period.
- The pure touch helpers (the joystick sectors and hysteresis, and the tap decision) are in
  `touch-core.js`. Their Node tests are in `tests/js/touch.test.mjs`. CI runs
  `node --test "tests/js/*.test.mjs"` on Node 22, on Ubuntu and on Windows.
- `touch.js` itself, the DOM and gesture code, has no unit tests. It is checked by hand and
  by script in a browser.
- The trusted proxy rule for `CF-Connecting-IP` has its own tests in `tests/test_client_ip.py`.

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
- **Hold a solo seat for the in-match idle limit (10 minutes):** the first design. A paused
  solo room then held its address for 10 minutes and could block new games from it. Replaced
  by the 120 s solo hold.
- **Refuse new rooms at the cap:** the first behaviour. A held seat could then block the whole
  server for a minute or two. Replaced by closing the room that has been away the longest.
- **Trust `CF-Connecting-IP` from any peer:** the first behaviour. Any client could send the
  header and dodge the per-address cap. Rejected.
- **Count rooms by the address of the latest resume:** a phone that changes network would
  move its own count. Rejected: a room counts against the address that created or joined it.
