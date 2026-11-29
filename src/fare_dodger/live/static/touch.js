// Everything that is touch only. app.js loads this module (dynamic import) on coarse
// pointers and calls enable() and disable() as the media query changes, so a desktop never
// runs any of it. Touch features (joystick, sprint, buttons, long press) hook in here.
//
// ctx, from app.js: { keys, sendKeys, send, setFollow, isFollowing(), leaveMatch, zoomBy,
// getMap(), isPlaying(), selectedTrip(), selectTrip(trip), waitForTrip(trip) }.

import { isMuted, toggleMute, unlock } from "./sound.js";
import { DIRS, MOVE_KEYS, STICK_RADIUS, holdStep, isTap, stickSector } from "./touch-core.js";

const PHONE_PIXEL_RATIO = 1;
const DESKTOP_PIXEL_RATIO_CAP = 1.5;   // same as MAX_PIXEL_RATIO in app.js

// Long press on the map (a ping for the team): hold this long, move less than this far.
const HOLD_MS = 500;
const HOLD_SLOP = 10;

export function initTouch(ctx) {
  let active = false;
  let observer = null;
  const padding = { top: 0, right: 0, bottom: 0, left: 0 };   // what the map is padded by
  const frame = { top: 0, right: 0, bottom: 0, left: 0 };     // the same, plus the sheet column
  // Elements whose size sets the map padding. Later tasks push their own with
  // `padTop(el)` or `padBottom(el)`; hidden ones (zero height) are ignored.
  const hud = document.getElementById("hud");
  const stop = document.getElementById("stop");
  const minimap = document.getElementById("minimap");
  const topEls = [document.getElementById("topbar"), hud, minimap];
  const bottomEls = [document.getElementById("ride-toggle")];
  const phoneLandscape = window.matchMedia("(max-height: 480px)");
  let hudFoldedBottom = 0;   // the HUD strip's bottom edge while it is folded
  let layout = null;         // sheet, minimap icon and help card, built on first enable()
  const releaseHooks = [];   // called when every held input must let go (screen lock, hide)
  let controls = null;       // joystick and sprint elements, built on first enable()

  // --- map: gestures, pixel ratio, padding ----------------------------------------------

  // Applies the touch settings to the map. app.js calls it again once the map exists.
  function sync() {
    const map = ctx.getMap();
    if (!map) return;
    if (map !== boundMap) {
      boundMap = map;
      map.on("rotate", showBearing);
      bindLongPress(map);
    }
    showBearing();
    // The attribution is a 44 px "i" button that opens its text on a tap (MapLibre's own
    // open state is overridden in CSS: it opens by itself until the first gesture).
    const attr = map.getContainer().querySelector(".maplibregl-ctrl-attrib");
    if (attr && !attr.dataset.touchBound) {
      attr.dataset.touchBound = "1";
      attr.querySelector(".maplibregl-ctrl-attrib-button")
        ?.addEventListener("click", () => attr.classList.toggle("attr-open"));
    }
    if (active) {
      map.touchZoomRotate.enable({ around: "center" });   // pinch zooms around you
      map.setPixelRatio(PHONE_PIXEL_RATIO);
    } else {
      map.touchZoomRotate.enable();
      map.setPixelRatio(Math.min(window.devicePixelRatio || 1, DESKTOP_PIXEL_RATIO_CAP));
    }
    updatePadding();
  }

  // Measures the overlays and pads the map so the player (the map centre) stays in the gap.
  function updatePadding() {
    const map = ctx.getMap();
    if (active && layout) measureLayout();
    if (!map) return;
    const next = { top: 0, right: 0, bottom: 0, left: 0 };
    let sheetColumn = 0;
    if (active) {
      const height = map.getContainer().clientHeight;
      for (const el of topEls) {
        const r = el.getBoundingClientRect();
        // The HUD strip unfolds over the map without moving the player.
        const bottom = el === hud ? hudFoldedBottom : r.bottom;
        // The minimap only counts when it is big enough to reach the player.
        if (el === minimap && document.body.dataset.mini !== "big") continue;
        if (r.height > 0) next.top = Math.max(next.top, Math.ceil(bottom));
      }
      for (const el of bottomEls) {
        // Landscape: the sheet is a column on the right, not a layer under the player.
        if (layout && el === layout.sheet && phoneLandscape.matches) continue;
        const r = el.getBoundingClientRect();
        if (r.height > 0) next.bottom = Math.max(next.bottom, Math.ceil(height - r.top));
      }
      // Never let the overlays eat the map.
      const room = height * 0.6;
      if (next.top + next.bottom > room) {
        const k = room / (next.top + next.bottom);
        next.top = Math.floor(next.top * k);
        next.bottom = Math.floor(next.bottom * k);
      }
    }
    // In landscape the sheet is a column on the right: the edge arrows stay left of it.
    if (active && layout && phoneLandscape.matches) {
      const r = layout.sheet.getBoundingClientRect();
      if (r.height > 0) sheetColumn = Math.ceil(window.innerWidth - r.left);
    }
    Object.assign(frame, next, { right: sheetColumn });
    if (Object.keys(next).every((k) => next[k] === padding[k])) return;
    Object.assign(padding, next);
    map.setPadding({ ...next });
  }

  function watchSizes() {
    observer?.disconnect();
    observer = new ResizeObserver(updatePadding);
    for (const el of [...topEls, ...bottomEls]) observer.observe(el);
    observer.observe(document.body);
  }

  // CSS variables the layout needs: where the HUD strip ends (the feed, minimap and banners
  // hang under it) and how high the sheet reaches (the follow button sits above it).
  function measureLayout() {
    const body = document.body;
    if (!hud.classList.contains("expanded")) {
      const r = hud.getBoundingClientRect();
      if (r.height > 0) hudFoldedBottom = r.bottom;
    }
    if (hudFoldedBottom > 0) body.style.setProperty("--strip-bottom", `${Math.ceil(hudFoldedBottom)}px`);
    const sr = layout.sheet.getBoundingClientRect();
    body.style.setProperty("--sheet-top", sr.height > 0
      ? `${Math.ceil(window.innerHeight - sr.top)}px` : "0px");
    applyMini();
  }

  function padTop(el) { topEls.push(el); if (active) { observer.observe(el); updatePadding(); } }
  function padBottom(el) { bottomEls.push(el); if (active) { observer.observe(el); updatePadding(); } }

  // --- joystick and sprint ---------------------------------------------------------------
  // The joystick zone and the sprint button are siblings of the map container, so MapLibre
  // never sees their touches (a thumb on the stick plus a pinch on the map both work). CSS
  // shows them only on body.touch.playing. Neither one pads the map: the floating stick is
  // not permanent, and the ride toggle already sets the bottom padding.

  function el(tag, cls, parent) {
    const node = document.createElement(tag);
    node.className = cls;
    parent.appendChild(node);
    return node;
  }

  function buildControls() {
    const zone = el("div", "joy-zone", document.body);
    const base = el("div", "joy-base", document.body);
    const knob = el("div", "joy-knob", base);
    const sprint = el("button", "sprint-btn", document.body);
    sprint.type = "button";
    sprint.setAttribute("aria-label", "Sprint");
    el("span", "sprint-icon", sprint).textContent = "\u26a1";
    controls = { zone, base, knob, sprint };

    // Joystick
    let stickId = null;
    let center = { x: 0, y: 0 };
    let sector = -1;

    function setSector(next) {
      if (next === sector) return;
      sector = next;
      const want = new Set(next >= 0 ? DIRS[next] : []);
      let changed = false;
      for (const k of MOVE_KEYS) {
        if (ctx.keys[k] !== want.has(k)) { ctx.keys[k] = want.has(k); changed = true; }
      }
      if (changed) ctx.sendKeys();
    }

    function drag(ev) {
      let dx = ev.clientX - center.x;
      let dy = ev.clientY - center.y;
      const len = Math.hypot(dx, dy);
      setSector(stickSector(dx, dy, sector));
      if (len > STICK_RADIUS) { dx = (dx / len) * STICK_RADIUS; dy = (dy / len) * STICK_RADIUS; }
      knob.style.transform = `translate(${dx}px, ${dy}px)`;
    }

    function stickEnd() {
      stickId = null;
      base.classList.remove("on");
      knob.style.transform = "";
      setSector(-1);
    }

    zone.addEventListener("pointerdown", (ev) => {
      if (stickId !== null || !ctx.isPlaying()) return;
      ev.preventDefault();
      stickId = ev.pointerId;
      zone.setPointerCapture(ev.pointerId);
      const box = zone.getBoundingClientRect();
      // Keep the whole base inside the zone, even when the thumb lands at its edge.
      // (A short zone, under a departures sheet, is lower than the base: centre it.)
      const lo = box.top + STICK_RADIUS;
      const hi = box.bottom - STICK_RADIUS;
      center = {
        x: Math.min(Math.max(ev.clientX, box.left + STICK_RADIUS), box.right - STICK_RADIUS),
        y: lo > hi ? (box.top + box.bottom) / 2 : Math.min(Math.max(ev.clientY, lo), hi),
      };
      base.style.left = `${center.x}px`;
      base.style.top = `${center.y}px`;
      base.classList.add("on");
      drag(ev);
    });
    zone.addEventListener("pointermove", (ev) => { if (ev.pointerId === stickId) drag(ev); });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
      zone.addEventListener(type, (ev) => { if (ev.pointerId === stickId) stickEnd(); });
    }
    zone.addEventListener("contextmenu", (ev) => ev.preventDefault());
    releaseHooks.push(() => { if (stickId !== null) stickEnd(); else setSector(-1); });

    // Sprint: hold to run, like Shift.
    let sprintId = null;
    function sprintSet(on) {
      sprint.classList.toggle("held", on);
      if (ctx.keys.sprint !== on) { ctx.keys.sprint = on; ctx.sendKeys(); }
    }
    sprint.addEventListener("pointerdown", (ev) => {
      if (sprintId !== null || !ctx.isPlaying()) return;
      ev.preventDefault();
      sprintId = ev.pointerId;
      sprint.setPointerCapture(ev.pointerId);
      sprintSet(true);
    });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
      sprint.addEventListener(type, (ev) => {
        if (ev.pointerId !== sprintId) return;
        sprintId = null;
        sprintSet(false);
      });
    }
    sprint.addEventListener("contextmenu", (ev) => ev.preventDefault());
    releaseHooks.push(() => { sprintId = null; sprint.classList.remove("held"); });
  }

  // Stamina ring around the sprint button. `visible` is the rule the desktop bar uses:
  // walking and not full (or sprinting).
  function stamina(value, sprinting, visible) {
    if (!controls) return;
    const { sprint } = controls;
    sprint.style.setProperty("--stamina", String(Math.round(Math.max(0, Math.min(1, value)) * 100)));
    sprint.classList.toggle("low", value < 0.25);
    sprint.classList.toggle("tired", visible);
    sprint.classList.toggle("running", !!sprinting);
  }

  // --- top-right cluster, context buttons, long press -----------------------------------
  // All built here, so a desktop never has them. CSS shows them only on body.touch.playing.

  const icons = {};          // the button elements by name, built on first enable()
  let boundMap = null;       // the map the compass and long press listen to
  let needle = null;
  const wanted = { ticket: null, coffee: null, tag: null };
  let tagHeld = false;       // the Tags hold button is down (and the server was told)
  let tagId = null;          // the pointer holding it
  let prevTag = null;        // tags.here of the previous snapshot

  function button(cls, label, parent) {
    const b = el("button", cls, parent);
    b.type = "button";
    b.setAttribute("aria-label", label);
    b.addEventListener("contextmenu", (ev) => ev.preventDefault());
    return b;
  }

  function buildButtons() {
    const cluster = el("div", "touch-cluster", document.body);
    const menu = button("tb-btn", "Menu", cluster);
    menu.textContent = "\u2630";
    menu.addEventListener("click", () => ctx.leaveMatch());

    const sound = button("tb-btn", "Sound", cluster);
    const showSound = () => {
      sound.textContent = isMuted() ? "\u{1F507}" : "\u{1F50A}";
      sound.setAttribute("aria-pressed", String(!isMuted()));
    };
    sound.addEventListener("click", () => { unlock(); toggleMute(); showSound(); });

    const compass = button("tb-btn compass", "North up", cluster);
    compass.innerHTML =
      '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2 17 13H7Z" fill="#e03131"/>' +
      '<path d="M12 22 17 11H7Z" fill="#7a6a58"/></svg>';
    needle = compass.firstChild;
    compass.addEventListener("click", () => {
      const map = ctx.getMap();
      if (!map) return;
      map.setBearing(0);
      ctx.sendKeys();
    });

    let full = null;
    if (document.fullscreenEnabled) {
      full = button("tb-btn", "Fullscreen", cluster);
      const showFull = () => {
        const on = !!document.fullscreenElement;
        full.textContent = on ? "\u2715" : "\u26f6";
        full.setAttribute("aria-label", on ? "Leave fullscreen" : "Fullscreen");
      };
      full.addEventListener("click", () => {
        if (document.fullscreenElement) document.exitFullscreen?.();
        else document.documentElement.requestFullscreen?.().catch(() => {});
      });
      document.addEventListener("fullscreenchange", showFull);
      showFull();
    }
    showSound();

    // The "?" button: how the controls work (the keyboard help bar is hidden on touch).
    const help = button("tb-btn", "Help", cluster);
    help.textContent = "?";
    help.classList.add("help-btn");
    help.addEventListener("click", () => { layout.helpCard.hidden = !layout.helpCard.hidden; });

    // Ticket and coffee, next to the ride toggle. They show only where they apply.
    const ticket = button("ctx-btn ticket", "Buy a ticket", document.body);
    const coffee = button("ctx-btn coffee", "Buy a coffee", document.body);
    for (const [btn, type, face] of [[ticket, "ticket", "\u{1F3AB}"], [coffee, "coffee", "\u2615"]]) {
      el("span", "ctx-icon", btn).textContent = face;
      el("span", "ctx-price", btn);
      btn.hidden = true;
      btn.addEventListener("click", () => ctx.send({ type }));
    }
    // Tags: hold to tag a spot (Dodger) or scrub it (hunter). The ring fills with progress.
    const tag = button("ctx-btn tag", "Hold to tag", document.body);
    el("span", "ctx-icon", tag);
    el("span", "ctx-price", tag);
    tag.hidden = true;
    tag.addEventListener("pointerdown", (ev) => {
      if (tagId !== null || !ctx.isPlaying() || !wanted.tag) return;
      ev.preventDefault();
      tagId = ev.pointerId;
      tag.setPointerCapture(ev.pointerId);
      tagSet(true);
    });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
      tag.addEventListener(type, (ev) => {
        if (ev.pointerId !== tagId) return;
        tagId = null;
        tagSet(false);
      });
    }
    tag.addEventListener("contextmenu", (ev) => ev.preventDefault());
    Object.assign(icons, { cluster, sound, compass, full, ticket, coffee, tag, showSound });
    context(wanted);
  }

  // Down or up on the hold button. Only sent when it changes.
  function tagSet(on) {
    if (on === tagHeld) return;
    tagHeld = on;
    ctx.send({ type: "hold", on });
    drawTag(holdStep(prevTag, wanted.tag, tagHeld).button);
  }

  function drawTag(b) {
    const tag = icons.tag;
    if (!tag) return;
    tag.hidden = !b.visible;
    tag.classList.toggle("held", tagHeld);
    tag.setAttribute("aria-label", b.label);
    tag.style.setProperty("--prog", String(b.progress));
    tag.firstChild.textContent = b.icon;
    tag.lastChild.textContent = b.label;
  }

  // Screen lock, page hide, socket loss: let go (tell the server unless it is gone anyway).
  releaseHooks.push(() => {
    tagId = null;
    if (tagHeld) { tagHeld = false; ctx.send({ type: "hold", on: false }); }
    prevTag = null;
    drawTag(holdStep(null, wanted.tag, false).button);
  });

  // app.js calls this on every snapshot: the price when a button applies, else null.
  function context({ ticket = null, coffee = null, tag = null }) {
    wanted.ticket = ticket;
    wanted.coffee = coffee;
    wanted.tag = tag;
    if (!icons.ticket) return;
    const step = holdStep(prevTag, tag, tagHeld);
    if (step.release) { tagId = null; tagSet(false); }
    prevTag = tag;
    drawTag(step.button);
    for (const [name, price] of [["ticket", ticket], ["coffee", coffee]]) {
      const btn = icons[name];
      btn.hidden = price == null;
      if (price != null) btn.lastChild.textContent = `${price} Ft`;
    }
    icons.showSound();
    document.body.classList.toggle("has-ctx", ticket != null || coffee != null || step.button.visible);
  }

  // --- phone layout: departures sheet, HUD strip, minimap sizes, help card ----------------

  const HELP_TEXT = "Left thumb: move · hold ⚡ to sprint · tap a departure to see it, " +
    "tap again to wait · long press the map to ping · pinch to zoom, two fingers to turn · " +
    "Tags: stand on a spot and hold the brush button to tag it (hunters scrub it)";

  // The minimap is small, big (portrait only) or folded to an icon. Landscape starts folded.
  let miniChoice = null;
  function miniMode() {
    const land = phoneLandscape.matches;
    const mode = miniChoice ?? (land ? "icon" : "small");
    return land && mode === "big" ? "small" : mode;
  }
  function applyMini() { document.body.dataset.mini = miniMode(); }

  function buildLayout() {
    // Stop, café and package info in a bottom sheet (a column on the right in landscape).
    // #stop is moved in here while touch is on, and back into the HUD when it is off.
    const sheet = el("div", "sheet panel", document.body);
    const handle = button("sheet-handle", "Fold or unfold the stop info", sheet);
    el("span", "sheet-title", handle).textContent = "\u{1F68F} Stop info";
    el("i", "grip", handle);
    el("span", "sheet-caret", handle).textContent = "▾";
    const foldSheet = (folded) => {
      sheet.classList.toggle("folded", folded);
      handle.setAttribute("aria-expanded", String(!folded));
      handle.lastChild.textContent = folded ? "▴" : "▾";
    };
    handle.addEventListener("click", () => {
      foldSheet(!sheet.classList.contains("folded"));
      updatePadding();
    });
    handle.setAttribute("aria-expanded", "true");

    // Minimap: tap to grow, tap again to fold to an icon, tap the icon to bring it back.
    // The big one and a full sheet leave no room for the player, so growing folds the sheet.
    const miniIcon = button("mini-icon", "Show the minimap", document.body);
    miniIcon.textContent = "\u{1F5FA}";
    let foldedForMini = false;   // the sheet was folded by the big minimap, not by you
    minimap.addEventListener("click", () => {
      if (!active) return;
      miniChoice = miniMode() === "small" && !phoneLandscape.matches ? "big" : "icon";
      if (miniChoice === "big" && !sheet.classList.contains("folded")) {
        foldSheet(true);
        foldedForMini = true;
      } else if (miniChoice !== "big" && foldedForMini) {
        foldSheet(false);
        foldedForMini = false;
      }
      updatePadding();
    });
    miniIcon.addEventListener("click", () => { miniChoice = "small"; updatePadding(); });

    // HUD strip: tap to unfold the full HUD, tap again to fold.
    hud.addEventListener("click", () => {
      if (!active) return;
      hud.classList.toggle("expanded");
      updatePadding();
    });

    // Help card.
    const helpCard = el("div", "help-card", document.body);
    helpCard.hidden = true;
    const body = el("div", "panel help-body", helpCard);
    el("b", "", body).textContent = "Controls";
    el("p", "", body).textContent = HELP_TEXT;
    const ok = button("help-ok", "Close help", body);
    ok.textContent = "Got it";
    helpCard.addEventListener("click", () => { helpCard.hidden = true; });

    new MutationObserver(syncSheet).observe(stop, { childList: true });
    layout = { sheet, helpCard, miniIcon };
  }

  // The sheet shows while #stop has something in it.
  function syncSheet() {
    const has = active && stop.childElementCount > 0;
    if (document.body.classList.contains("has-sheet") === has) return;
    document.body.classList.toggle("has-sheet", has);
    updatePadding();
  }

  function showBearing() {
    if (needle && boundMap) needle.style.transform = `rotate(${-boundMap.getBearing()}deg)`;
  }

  // Long press: a ring fills at the finger, then {mark} goes out at that point. Fingers on
  // the map only count (a thumb on the stick is a different element). Moving, a second
  // finger or letting go cancels.
  function bindLongPress(map) {
    const box = map.getContainer();
    const ring = el("div", "hold-ring", document.body);
    const fingers = new Set();
    let press = null;   // { id, x, y, timer, wasFollowing }

    function cancel() {
      if (!press) return;
      clearTimeout(press.timer);
      press = null;
      ring.classList.remove("on");
    }

    function fire() {
      const { x, y, wasFollowing } = press;
      cancel();
      if (!ctx.isPlaying()) return;
      const r = box.getBoundingClientRect();
      const at = map.unproject([x - r.left, y - r.top]);
      ctx.send({ type: "mark", pos: [at.lat, at.lng] });
      navigator.vibrate?.(15);
      // Small jitter (under the slop) can still start a map pan: it was a press, so keep
      // following if we were.
      if (wasFollowing && !ctx.isFollowing()) ctx.setFollow(true);
    }

    box.addEventListener("pointerdown", (ev) => {
      if (!active || ev.pointerType !== "touch") return;
      fingers.add(ev.pointerId);
      if (fingers.size > 1 || !ctx.isPlaying()) { cancel(); return; }
      ring.style.left = `${ev.clientX}px`;
      ring.style.top = `${ev.clientY}px`;
      ring.classList.remove("on");
      void ring.offsetWidth;   // restart the animation
      ring.classList.add("on");
      press = {
        id: ev.pointerId, x: ev.clientX, y: ev.clientY, wasFollowing: ctx.isFollowing(),
        timer: setTimeout(fire, HOLD_MS),
      };
    });
    box.addEventListener("pointermove", (ev) => {
      if (press && ev.pointerId === press.id &&
          Math.hypot(ev.clientX - press.x, ev.clientY - press.y) > HOLD_SLOP) cancel();
    });
    const lift = (ev) => {
      fingers.delete(ev.pointerId);
      if (press && ev.pointerId === press.id) cancel();
    };
    for (const type of ["pointerup", "pointercancel"]) {
      box.addEventListener(type, lift);
      window.addEventListener(type, lift);
    }
    releaseHooks.push(() => { fingers.clear(); cancel(); });
  }

  // --- departures by tap -------------------------------------------------------------------
  // Tap a row: its line shows on the map and a Pick button appears in it. Tap it again, or
  // Pick, to wait for it. Tap anywhere else and the preview goes. The list is rebuilt every
  // snapshot, so a row is matched by its data-trip at pointerup (what is under the finger
  // now), never by the element that got the pointerdown. (The trip, not data-line: trips of
  // one pattern share a data-line.) A drag that moves more than TAP_SLOP
  // or scrolls the sheet is no tap. The mouse keeps its hover path in app.js.

  const presses = new Map();   // pointerId -> { x, y, trip, scroll }: every finger counts

  function rowAt(x, y) {
    const hit = document.elementFromPoint(x, y);
    return stop.contains(hit) ? hit : null;
  }

  function onPressDown(ev) {
    if (!active || ev.pointerType === "mouse") return;
    // A thumb on the stick or the sprint button is not a tap on the map or the sheet.
    if (ev.target.closest?.(".joy-zone, .sprint-btn")) return;
    const row = stop.contains(ev.target) ? ev.target.closest(".dep") : null;
    presses.set(ev.pointerId, {
      x: ev.clientX, y: ev.clientY, scroll: stop.scrollTop,
      trip: row && !row.classList.contains("waiting") ? row.dataset.trip : null,
    });
  }

  function onPressUp(ev) {
    const down = presses.get(ev.pointerId);
    if (!down) return;
    presses.delete(ev.pointerId);
    if (!active || ev.type === "pointercancel") return;
    if (!isTap(ev.clientX - down.x, ev.clientY - down.y, stop.scrollTop !== down.scroll)) return;
    const hit = rowAt(ev.clientX, ev.clientY);
    const row = hit?.closest(".dep");
    if (!row || !down.trip || row.dataset.trip !== down.trip) {
      if (!row || row.classList.contains("waiting")) ctx.selectTrip(null);
      return;
    }
    if (ctx.selectedTrip() === down.trip || hit.closest(".pick")) {
      if (ctx.waitForTrip(down.trip)) ctx.selectTrip(null);
    } else {
      ctx.selectTrip(down.trip);
    }
  }

  function bindDepartures() {
    window.addEventListener("pointerdown", onPressDown, true);
    window.addEventListener("pointerup", onPressUp, true);
    window.addEventListener("pointercancel", onPressUp, true);
  }

  // --- page: no zoom, no scroll, let go of everything when the page goes away -----------

  // Safari ignores touch-action for pinches: stop its page zoom during a match.
  function onGesture(ev) { if (ctx.isPlaying()) ev.preventDefault(); }

  // Mobile Safari does not always fire blur on lock: release everything and say so once.
  function releaseAll() {
    for (const k of Object.keys(ctx.keys)) ctx.keys[k] = false;
    for (const hook of releaseHooks) hook();
    ctx.sendKeys();
  }
  function onVisibility() { if (document.hidden) releaseAll(); }

  function enable() {
    if (active) return;
    active = true;
    if (!controls) {
      buildControls();
      buildLayout();   // before the buttons: the "?" button opens its help card
      buildButtons();
      bindDepartures();
      bottomEls.push(layout.sheet, controls.sprint);
    }
    layout.sheet.appendChild(stop);
    syncSheet();
    phoneLandscape.addEventListener("change", updatePadding);
    document.addEventListener("gesturestart", onGesture);
    document.addEventListener("gesturechange", onGesture);
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pagehide", releaseAll);
    window.addEventListener("resize", updatePadding);
    window.addEventListener("orientationchange", updatePadding);
    watchSizes();
    sync();
  }

  function disable() {
    if (!active) return;
    active = false;
    presses.clear();
    ctx.selectTrip(null);
    if (controls) releaseAll();
    hud.appendChild(stop);   // back to where the desktop layout has it
    hud.classList.remove("expanded");
    layout.helpCard.hidden = true;
    for (const name of ["has-sheet", "has-ctx"]) document.body.classList.remove(name);
    delete document.body.dataset.mini;
    phoneLandscape.removeEventListener("change", updatePadding);
    document.removeEventListener("gesturestart", onGesture);
    document.removeEventListener("gesturechange", onGesture);
    document.removeEventListener("visibilitychange", onVisibility);
    window.removeEventListener("pagehide", releaseAll);
    window.removeEventListener("resize", updatePadding);
    window.removeEventListener("orientationchange", updatePadding);
    observer?.disconnect();
    sync();
  }

  return {
    enable, disable, sync, updatePadding, padTop, padBottom, releaseAll, stamina, context,
    onRelease: (hook) => releaseHooks.push(hook),
    isActive: () => active,
    // The map padding while touch is on, else null (desktop keeps its fixed numbers).
    // (`right` is the width of the sheet column in landscape: it only bounds the edge arrows.)
    padding: () => (active ? frame : null),
  };
}
