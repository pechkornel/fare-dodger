// Everything that is touch only. app.js loads this module (dynamic import) on coarse
// pointers and calls enable() and disable() as the media query changes, so a desktop never
// runs any of it. Later touch features (joystick, buttons, long press) hook in here.
//
// ctx, from app.js: { keys, sendKeys, send, setFollow, zoomBy, getMap(), isPlaying() }.

const PHONE_PIXEL_RATIO = 1;
const DESKTOP_PIXEL_RATIO_CAP = 1.5;   // same as MAX_PIXEL_RATIO in app.js

export function initTouch(ctx) {
  let active = false;
  let observer = null;
  const padding = { top: 0, right: 0, bottom: 0, left: 0 };
  // Elements whose size sets the map padding. Later tasks push their own with
  // `padTop(el)` or `padBottom(el)`; hidden ones (zero height) are ignored.
  const topEls = [document.getElementById("topbar")];
  const bottomEls = [document.getElementById("ride-toggle")];
  const releaseHooks = [];   // called when every held input must let go (screen lock, hide)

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
    enable, disable, sync, updatePadding, padTop, padBottom, releaseAll,
    onRelease: (hook) => releaseHooks.push(hook),
    isActive: () => active,
    // The map padding while touch is on, else null (desktop keeps its fixed numbers).
    padding: () => (active ? padding : null),
  };
}
