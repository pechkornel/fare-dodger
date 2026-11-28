// Everything that is touch only. app.js loads this module (dynamic import) on coarse
// pointers and calls enable() and disable() as the media query changes, so a desktop never
// runs any of it. Touch features (joystick, sprint, buttons, long press) hook in here.
//
// ctx, from app.js: { keys, sendKeys, send, setFollow, zoomBy, getMap(), isPlaying() }.

const PHONE_PIXEL_RATIO = 1;
const DESKTOP_PIXEL_RATIO_CAP = 1.5;   // same as MAX_PIXEL_RATIO in app.js

// Joystick: the base is 120 px, so the radius is 60. Inside DEAD of it nothing moves.
// Hysteresis: a direction sticks until the thumb is STICKY degrees past the sector edge,
// and the dead zone is left at DEAD but only re-entered at DEAD_BACK.
const STICK_RADIUS = 60;
const DEAD = 0.25;
const DEAD_BACK = 0.18;
const SECTOR = 45;
const STICKY = 6;
// Eight directions, counted clockwise from "right" in screen space (y points down).
const DIRS = [
  ["right"], ["right", "down"], ["down"], ["down", "left"],
  ["left"], ["left", "up"], ["up"], ["up", "right"],
];
const MOVE_KEYS = ["up", "down", "left", "right"];

// Pure: the sector index (0..7) for a thumb offset, or -1 in the dead zone. `current` is the
// sector held now (or -1), which gives the hysteresis.
export function stickSector(dx, dy, current) {
  const dist = Math.hypot(dx, dy) / STICK_RADIUS;
  if (dist < (current >= 0 ? DEAD_BACK : DEAD)) return -1;
  const angle = (Math.atan2(dy, dx) * 180) / Math.PI;   // -180..180, 0 = right, 90 = down
  if (current >= 0) {
    let diff = Math.abs(angle - current * SECTOR) % 360;
    if (diff > 180) diff = 360 - diff;
    if (diff <= SECTOR / 2 + STICKY) return current;
  }
  return (Math.round(angle / SECTOR) + 8) % 8;
}

export function initTouch(ctx) {
  let active = false;
  let observer = null;
  const padding = { top: 0, right: 0, bottom: 0, left: 0 };
  // Elements whose size sets the map padding. Later tasks push their own with
  // `padTop(el)` or `padBottom(el)`; hidden ones (zero height) are ignored.
  const topEls = [document.getElementById("topbar")];
  const bottomEls = [document.getElementById("ride-toggle")];
  const releaseHooks = [];   // called when every held input must let go (screen lock, hide)
  let controls = null;       // joystick and sprint elements, built on first enable()

  // --- map: gestures, pixel ratio, padding ----------------------------------------------

  // Applies the touch settings to the map. app.js calls it again once the map exists.
  function sync() {
    const map = ctx.getMap();
    if (!map) return;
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
    if (!map) return;
    const next = { top: 0, right: 0, bottom: 0, left: 0 };
    if (active) {
      const height = map.getContainer().clientHeight;
      for (const el of topEls) {
        const r = el.getBoundingClientRect();
        if (r.height > 0) next.top = Math.max(next.top, Math.ceil(r.bottom));
      }
      for (const el of bottomEls) {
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
      center = {
        x: Math.min(Math.max(ev.clientX, box.left + STICK_RADIUS), box.right - STICK_RADIUS),
        y: Math.min(Math.max(ev.clientY, box.top + STICK_RADIUS), box.bottom - STICK_RADIUS),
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
    if (!controls) buildControls();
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
    if (controls) releaseAll();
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
    enable, disable, sync, updatePadding, padTop, padBottom, releaseAll, stamina,
    onRelease: (hook) => releaseHooks.push(hook),
    isActive: () => active,
    // The map padding while touch is on, else null (desktop keeps its fixed numbers).
    padding: () => (active ? padding : null),
  };
}
