// Fare Dodger live client: draws server snapshots on a MapLibre map and sends input. Zoomed
// out the map is flat with DOM markers; zoomed in it tilts into the 3D toy town (world3d.js).
import { toonStyle } from "./toon-style.js";
import { MAX_PITCH, SWITCH_ZOOM, ToyTown, pitchForZoom } from "./world3d.js";
import { play, toggleMute, unlock } from "./sound.js";
import { feedRules, trimFeed } from "./feed.js";
import { bankText, holdChanged, holdHint, normalizeMode, pingEvery,
  roundStarted, spotStyle, spreadPoints } from "./tags-core.js";
import {
  coachStep, flyPlan, markTutorialDone, planKicker, roundLabel, startBanner, tutorialDone,
} from "./intro-core.js";
import { bestAction } from "./action-core.js";
import { ALERT_MS, alertFor, nextAlert, pickAlert } from "./alerts-core.js";
import { trackerModel } from "./tracker-core.js";
import { HOW_CARDS, defaultHowTab } from "./how-core.js";
import { DODGER_COLOR, HUNTER_COLOR, fitProjection, recapLayers, recapLine, recapPoints } from
  "./recap-core.js";
import { arrowTargets, routeGeoJSON, routeLine } from "./route-core.js";
import { alertTop, avoidRects, inFrame, shouldToast } from "./layout-core.js";

const KEYMAP = {
  KeyW: "up", ArrowUp: "up", KeyS: "down", ArrowDown: "down",
  KeyA: "left", ArrowLeft: "left", KeyD: "right", ArrowRight: "right",
  ShiftLeft: "sprint", ShiftRight: "sprint",
};
const MODE_COLORS = { metro: "#7950f2", tram: "#fcc419", trolleybus: "#fd7e14", bus: "#339af0",
  suburban_rail: "#2f9e44" };
const MODE_ICONS = { metro: "🚇", tram: "🚋", trolleybus: "🚎", bus: "🚌", suburban_rail: "🚆" };
const INK = "#2b2118";
const MIN_ZOOM = 12.5;
const MAX_ZOOM = 19;
const START_ZOOM = 17.2;
// Budapest and a little around it ([west, south], [east, north]): the camera never leaves it,
// so no map tiles are fetched for the rest of the world.
const MAP_BOUNDS = [[18.86, 47.33], [19.36, 47.63]];
const MAX_PIXEL_RATIO = 1.5;
// The camera covers this share of the way to you in a 60th of a second (time-based, so a
// dropped frame doesn't jerk it).
const FOLLOW_RATE = -Math.log(1 - 0.2) * 60;

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const mmss = (s) => {
  s = Math.max(0, Math.round(s));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};
const pill = (mode, route) =>
  `<span class="pill ${mode}">${MODE_ICONS[mode] || ""}${esc(route)}</span>`;
// How to play: the tabs and the three cards of the chosen side, from how-core.js.
function renderHow(side) {
  const tabs = $("how-tabs");
  tabs.innerHTML = "";
  for (const [key, def] of Object.entries(HOW_CARDS)) {
    const b = document.createElement("button");
    b.type = "button";
    b.role = "tab";
    b.textContent = def.tab;
    b.className = key === side ? "chosen" : "";
    b.setAttribute("aria-selected", String(key === side));
    b.addEventListener("click", () => renderHow(key));
    tabs.append(b);
  }
  const box = $("how-cards");
  box.innerHTML = "";
  HOW_CARDS[side].cards.forEach((card, i) => {
    const el = document.createElement("div");
    el.className = "how-card";
    const art = document.createElement("div");
    art.className = `how-art ${card.art.kind}`;
    const glyph = document.createElement("span");
    glyph.textContent = card.art.glyph;
    art.append(glyph);
    const h = document.createElement("h3");
    h.textContent = `${i + 1}. ${card.title}`;
    const p = document.createElement("p");
    p.textContent = card.text;
    el.append(art, h, p);
    box.append(el);
  });
  box.scrollLeft = 0;
  const dots = $("how-dots");
  dots.innerHTML = "";
  HOW_CARDS[side].cards.forEach(() => dots.append(document.createElement("i")));
  markHowDot();
}
// The carousel dot of the card nearest the left edge (phones only; CSS hides the dots elsewhere).
function markHowDot() {
  const box = $("how-cards");
  const cards = box.children;
  const w = cards.length > 1 ? cards[1].offsetLeft - cards[0].offsetLeft : 0;
  const at = w > 0 ? Math.min(cards.length - 1, Math.max(0, Math.round(box.scrollLeft / w))) : 0;
  [...$("how-dots").children].forEach((d, i) => d.classList.toggle("on", i === at));
}
$("how-cards").addEventListener("scroll", markHowDot, { passive: true });
renderHow(defaultHowTab(null));

const ROLE_LABEL = { dodger: "🏃 Dodger", hunter: "🤠 Bounty Hunter" };
const lngLat = ([lat, lon]) => [lon, lat];

let world = null;        // static data of the district being played
let district = -1;       // its index, or -1 before the first one is loaded
let loading = false;
let map = null;
let town = null;         // the 3D layer
let ws = null;
let follow = true;
let dragging = false;
let rotating = false;
let pressed = false;       // a mouse button or finger is down on the map
let shownRound = null;   // round whose result overlay is showing
let burstTimer = null;
let match = null;
const keys = { up: false, down: false, left: false, right: false, sprint: false };
const last = { money: null, tickets: null };
// Camera: zoom eases towards cam.zoom, the tilt follows the zoom, and the centre follows you.
const cam = { zoom: START_ZOOM, target: null };
let tutorialRoom = false; // the room is a guided first round
let cinematic = null;    // the plan-phase fly-over in progress ({ timer }), or null
let flownRound = null;   // round whose fly-over has been played (or skipped)

// Detail level: ?detail=low|high, else the menu's choice (remembered), else low on phones
// and high elsewhere. The map and its 3D layer take it at creation, so the menu reloads.
const DETAIL_KEY = "fare-dodger-detail";
const coarsePointer = window.matchMedia("(pointer: coarse)").matches;
function pickDetail() {
  const asked = new URLSearchParams(location.search).get("detail");
  if (asked === "low" || asked === "high") return asked;
  try {
    const saved = localStorage.getItem(DETAIL_KEY);
    if (saved === "low" || saved === "high") return saved;
  } catch { /* private mode */ }
  return coarsePointer ? "low" : "high";
}
const detail = pickDetail();

const markers = { vehicles: new Map(), hunters: [], player: null, dodger: null };

// Touch: only on coarse pointers (phones, tablets), decided by the pointer, never by the
// screen width. touch.js is loaded then and owns what is touch only. A tablet that gets a
// keyboard and a trackpad switches back through the media query's change event.
const coarse = window.matchMedia("(pointer: coarse)");
const touchContext = {
  keys, sendKeys, send, setFollow, zoomBy, leaveMatch,
  isFollowing: () => follow,
  getMap: () => map,
  // Tap a departure (touch): preview its line, then wait for it.
  selectedTrip: () => selectedTrip,
  selectTrip: (trip) => { selectedTrip = trip; },
  waitForTrip,
  isPlaying: () => document.body.classList.contains("playing"),
};
let touch = null;        // the touch.js API once it is loaded
let touchLoading = null;

// Button text from one place: the desktop string keeps its key names, touch drops them.
const label = (desktop, touchText) =>
  document.body.classList.contains("touch") ? touchText : desktop;

async function applyPointer() {
  document.body.classList.toggle("touch", coarse.matches);
  $("follow").textContent = label("Follow me (F)", "Follow me");
  if (coarse.matches) {
    touchLoading ??= import("./touch.js").then((m) => {
      touch = m.initTouch(touchContext);
      touch.padBottom($("action-btn"));
      touch.onRelease(() => { actionPointer = null; setHold(false); });
    });
    await touchLoading;
    if (coarse.matches) touch.enable();
  } else if (touch) {
    touch.disable();
  }
}
coarse.addEventListener("change", applyPointer);

// The main menu shows over the first district's map; a match starts from there.
let leaving = false;     // closing the connection on purpose (back to the menu)
let pending = null;      // newest snapshot not drawn yet
let pendingEvents = [];  // messages from every snapshot since the last frame
let shownDepartures = []; // the departures on screen, for the 1-6 keys
let hoverLine = null;      // "pattern:pos" of the departure under the mouse
let selectedTrip = null;   // the departure tapped on touch, by trip (touch.js sets it). Not by
                           // line: several trips of one pattern share "pattern:pos".
const aheadPaths = new Map(); // "district:pattern:pos" -> the line ahead ([lat, lon] points)
let aheadShown = null;     // what the "ahead" layer shows now
let lastState = null;      // the player's state in the previous snapshot (walk, ride...)
let nextBeat = 0;          // when the heartbeat sounds next (performance.now() ms)
let lastPingS = null;

function init() {
  applyPointer();
  setupMinimap();
  showMenu();
  loadBackdrop();
  requestAnimationFrame(frame);
}

function showMenu() {
  document.body.classList.add("in-menu");
  document.body.classList.remove("playing");
  $("menu").hidden = false;
  $("overlay").hidden = true;
  $("countdown").hidden = true;
  keepAwake(false);
  showRejoin();
}

// --- menu and lobby --------------------------------------------------------------------

function playerName() {
  const name = $("player-name").value.trim();
  try { localStorage.setItem("fare-dodger-name", name); } catch { /* private mode */ }
  return name;
}

function menuError(message) {
  $("menu-error").textContent = message;
  $("menu-error").hidden = !message;
}

// Opens a connection and says what we want: {type: "solo" | "create" | "join", ...}.
// A seat saved from an earlier game is given up first, so the server does not keep it.
let opening = false;   // a game is being opened (ignores a second tap while we wait)
async function openGame(hello) {
  if (opening) return;
  opening = true;
  try {
    menuError("");
    const old = loadSession();
    if (old) await leaveSeat(old);
    clearSession();
    lastRecap = null;
    shownRound = null;
    flownRound = null;
    match = null;
    connect(hello);
  } finally {
    opening = false;
  }
}

function showLobby(lobby) {
  $("menu").hidden = true;
  $("lobby").hidden = false;
  $("lobby-code").textContent = lobby.code;
  $("lobby-size").textContent = `${lobby.size}v${lobby.size} · best of ${lobby.rounds}` +
    (lobby.mode ? ` · ${lobby.mode === "tags" ? "Tags" : "Classic"}` : "");
  lobby.teams.forEach((team, t) => {
    const rows = team.players.map((name) => `<div>👤 ${esc(name)}</div>`)
      .concat(Array.from({ length: team.bots }, () => '<div class="bot">🤖 bot</div>'));
    const el = $(`lobby-team-${t}`);
    el.className = `lobby-team${t === lobby.team ? " mine" : ""}`;
    el.innerHTML = `<h4>Team ${"AB"[t]}${t === lobby.team ? " (you)" : ""}</h4>${rows.join("")}`;
  });
  $("start-game").hidden = !lobby.host || lobby.starting;
  $("lobby-wait").hidden = lobby.host && !lobby.starting;
  $("lobby-wait").textContent = lobby.starting ? "Loading the district…"
    : `Waiting for ${lobby.host_name || "the host"} to start…`;
}

function enterGame() {
  if (!$("lobby").hidden || !$("menu").hidden) {
    $("lobby").hidden = true;
    $("menu").hidden = true;
    document.body.classList.remove("in-menu");
    document.body.classList.add("playing");
    keepAwake(true);
  }
}

// Esc and the touch menu button: ask first, unless the match is already decided.
function leaveMatch() {
  if (match && match.winner) quitToMenu();
  else if (confirm("Leave the match and go back to the main menu?")) quitToMenu();
}

// The player chose to leave: tell the server so the seat is freed at once, then go.
function quitToMenu() {
  if (reconnect.on) {
    // Away and reconnecting: this socket is not ours yet, so free the saved seat on a new
    // one (fire and forget). goToMenu stops the reconnect loop and clears the token.
    const session = loadSession();
    if (session) leaveSeat(session);
  } else if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: "leave" }));
  }
  goToMenu();
}

// --- Tags: plan-phase fly-over (3.6) --------------------------------------------------------

// Ends the fly-over at once: the camera goes back to following the player.
function endFlyOver() {
  if (!cinematic) return;
  clearTimeout(cinematic.timer);
  cinematic = null;
  if (map) map.stop();
}

function flyStep(steps, i) {
  if (!cinematic) return;
  if (i >= steps.length) { endFlyOver(); return; }
  const st = steps[i];
  map.easeTo({ center: lngLat(st.center), zoom: st.zoom, bearing: st.bearing,
    pitch: pitchForZoom(st.zoom), duration: st.ms, essential: true });
  cinematic.timer = setTimeout(() => flyStep(steps, i + 1), st.ms);
}

// Once per round, on the first Tags plan snapshot: the board, spots A to D, then you.
function startFlyOver(s, round) {
  if (flownRound === round || !map || cinematic) return;
  flownRound = round;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const planS = s.freeze_s || 0;
  if (planS < 4 || !s.tags?.spots?.length || !s.player?.pos) return;
  const steps = flyPlan(s.tags.spots, s.player.pos, planS, $("map").clientWidth);
  if (!steps.length) return;
  cinematic = { timer: null };
  flyStep(steps, 0);
}

// Back to the menu: drop the connection and the saved place (the match is over for us).
function goToMenu() {
  endFlyOver();
  flownRound = null;
  lastRecap = null;
  dropConnection();
  clearSession();
  for (const k of Object.keys(keys)) keys[k] = false;
  holding = false;
  holdRound = null;
  $("lobby").hidden = true;
  $("replaced").hidden = true;
  showMenu();
  district = -1;
  loadBackdrop();
}

function createMap(w) {
  const low = detail === "low";
  map = new maplibregl.Map({
    container: "map",
    style: toonStyle(w.tiles.url, w.tiles.glyphs),
    center: lngLat(w.center), zoom: cam.zoom, pitch: pitchForZoom(cam.zoom),
    minZoom: MIN_ZOOM, maxZoom: MAX_ZOOM, maxPitch: MAX_PITCH, maxBounds: MAP_BOUNDS,
    attributionControl: { compact: true },
    // Retina and 4K screens: the houses' shader runs per pixel, so cap the pixels drawn.
    // Phones draw at 1: a 3x screen would be nine times the pixels.
    pixelRatio: coarse.matches ? 1 : Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO),
    // Low detail: no tile cross-fades, and no multisampling (MapLibre 4 draws without it by
    // default, so this only pins that down). Both are creation options, hence the reload.
    ...(low ? { fadeDuration: 0, antialias: false } : {}),
    // Right-click drag (or Ctrl+drag) turns the map; the tilt still follows the zoom.
    dragRotate: true, pitchWithRotate: false, touchPitch: false, keyboard: false,
    scrollZoom: false, doubleClickZoom: false, boxZoom: false,
  });
  map.on("dragstart", (ev) => {
    dragging = true;
    // Two fingers (pinch, turn) keep following you: only a one-finger pan lets go.
    if (ev.originalEvent?.touches?.length > 1) return;
    setFollow(false);
  });
  // The middle mouse button (pressing the scroll wheel) pings that spot for your team.
  map.on("mousedown", (ev) => {
    if (ev.originalEvent.button !== 1) return;
    ev.originalEvent.preventDefault();   // no auto-scroll
    send({ type: "mark", pos: [ev.lngLat.lat, ev.lngLat.lng] });
  });
  // WASD are relative to the screen: tell the server whenever the map turns under held keys.
  map.on("rotate", () => {
    if (keys.up || keys.down || keys.left || keys.right) sendKeys();
  });
  map.on("dragend", () => { dragging = false; });
  map.on("move", respotArrows);
  // The camera loop's jumpTo stops any gesture in progress (even before MapLibre starts
  // it), so the loop pauses while a mouse button or a finger is down on the map.
  map.on("rotatestart", () => { rotating = true; });
  map.on("rotateend", () => { rotating = false; });
  const container = map.getCanvasContainer();
  container.addEventListener("mousedown", () => { pressed = true; });
  container.addEventListener("touchstart", () => { pressed = true; }, { passive: true });
  window.addEventListener("mouseup", () => { pressed = false; });
  // A lifted finger is not the last one: only the fingers on the map count (a joystick
  // finger elsewhere must not freeze the camera).
  const onTouchEnd = (ev) => {
    pressed = Array.from(ev.touches).some((t) => container.contains(t.target));
  };
  window.addEventListener("touchend", onTouchEnd);
  window.addEventListener("touchcancel", onTouchEnd);
  container.addEventListener("contextmenu", (ev) => ev.preventDefault());
  map.on("zoom", (ev) => { if (ev.originalEvent) cam.zoom = map.getZoom(); }); // pinch
  map.getCanvasContainer().addEventListener("wheel", (ev) => {
    ev.preventDefault();
    zoomBy(-ev.deltaY * (ev.deltaMode ? 0.12 : 0.006));   // a wheel notch: about 0.6
  }, { passive: false });
  touch?.sync();
  return new Promise((resolve) => map.on("load", () => {
    addOverlays();
    town = new ToyTown(map, detail);
    // Below "street-names" (and so below "places" and "station-names", which come after it)
    // so the names stay readable over the houses.
    map.addLayer(town, "street-names");
    resolve();
  }));
}

function zoomBy(delta) {
  cam.zoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, cam.zoom + delta));
}

function frame() {
  requestAnimationFrame(frame);
  if (pending) {
    const snapshot = { ...pending, events: pendingEvents };
    pending = null;
    pendingEvents = [];
    render(snapshot);
  }
  if (!map || dragging || rotating || pressed) return;
  if (cinematic) {
    // The fly-over drives the camera: no follow, no zoom easing, only the toy town switch.
    $("map").classList.toggle("toy", map.getZoom() >= SWITCH_ZOOM);
    cam.last = performance.now();
    return;
  }
  const z = map.getZoom();
  const now = performance.now();
  const dt = Math.min(0.1, (now - (cam.last || now)) / 1000);
  cam.last = now;
  // Ease quickly (about 90% of the way in a quarter of a second), independent of frame rate.
  const ease = 1 - Math.exp(-dt * 10);
  const zoom = Math.abs(cam.zoom - z) < 0.002 ? cam.zoom : z + (cam.zoom - z) * ease;
  const view = {};
  if (zoom !== z) view.zoom = zoom;
  const pitch = pitchForZoom(zoom);
  if (Math.abs(pitch - map.getPitch()) > 0.01) view.pitch = pitch;
  if (follow && cam.target) {
    const c = map.getCenter();
    const [lon, lat] = lngLat(cam.target);
    if (Math.abs(lon - c.lng) + Math.abs(lat - c.lat) > 1e-7) {
      const f = 1 - Math.exp(-dt * FOLLOW_RATE);
      view.center = [c.lng + (lon - c.lng) * f, c.lat + (lat - c.lat) * f];
    }
  }
  if (Object.keys(view).length) map.jumpTo(view);
  $("map").classList.toggle("toy", zoom >= SWITCH_ZOOM);
}

let backdropFailed = false; // the last try to load the menu's district failed
// Behind the menu: a district the server has ready, not necessarily the first one.
async function loadBackdrop() {
  let index = 0;
  try { index = (await (await fetch("api/backdrop")).json()).district; } catch { /* first one */ }
  try {
    await loadDistrict(index);
    backdropFailed = false;
  } catch {
    // Offline (or the server is gone): the menu works without its map; retried when the
    // network is back (the "online" event) and on the next menu show.
    backdropFailed = true;
  }
}

async function loadDistrict(index) {
  loading = true;
  try {
    const next = await (await fetch(`api/world/${index}`)).json();
    if (!map) await createMap(next);
    world = next;
    district = index;
    clearDynamic();
    drawStatic(world);
    town.setDistrict(world);
    cam.target = null;
    map.jumpTo({ center: lngLat(world.center) });
    setFollow(true);
  } finally {
    loading = false;
  }
}

// --- ground overlays (GeoJSON layers under the labels and the 3D town) --------------------

const fc = (features) => ({ type: "FeatureCollection", features });
const feature = (geometry, properties = {}) => ({ type: "Feature", geometry, properties });

function addOverlays() {
  for (const id of ["area", "lines", "stations", "dynamic"]) {
    map.addSource(id, { type: "geojson", data: fc([]) });
  }
  const add = (layer) => map.addLayer(layer, "street-names");
  add({ id: "area-dim", type: "fill", source: "area", filter: ["==", ["get", "kind"], "dim"],
    paint: { "fill-color": INK, "fill-opacity": 0.3 } });
  add({ id: "area-edge", type: "line", source: "area", filter: ["==", ["get", "kind"], "edge"],
    paint: { "line-color": INK, "line-width": 3, "line-dasharray": [3, 2.5] } });
  const surface = ["!", ["get", "underground"]];
  add({ id: "lines-casing", type: "line", source: "lines", filter: surface,
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": INK, "line-width": 8, "line-opacity": 0.18 } });
  add({ id: "lines", type: "line", source: "lines", filter: surface,
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": ["get", "color"], "line-width": 5, "line-opacity": 0.75 } });
  // Underground runs (metro in a tunnel): a thin dashed line, no casing.
  add({ id: "lines-underground", type: "line", source: "lines",
    filter: ["get", "underground"],
    paint: { "line-color": ["get", "color"], "line-width": 3, "line-dasharray": [2, 2],
      "line-opacity": 0.5 } });
  // The way the chosen departure (or your ride) goes next: a white-cased line with arrows.
  map.addSource("ahead", { type: "geojson", data: fc([]) });
  add({ id: "ahead-casing", type: "line", source: "ahead",
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": "#fff", "line-width": 13, "line-opacity": 0.95 } });
  add({ id: "ahead", type: "line", source: "ahead",
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": ["get", "color"], "line-width": 7 } });
  add({ id: "ahead-arrows", type: "symbol", source: "ahead",
    layout: { "symbol-placement": "line", "symbol-spacing": 60, "text-field": ">",
      "text-font": ["Noto Sans Bold"], "text-size": 20, "text-keep-upright": false,
      "text-rotation-alignment": "map", "text-allow-overlap": true },
    paint: { "text-color": "#fff", "text-halo-color": INK, "text-halo-width": 1.5 } });
  // Tags: the suggested route to the best spot. Walking is dashed, a ride is solid in its mode colour.
  map.addSource("route", { type: "geojson", data: fc([]) });
  const rideColor = ["match", ["get", "mode"], ...Object.entries(MODE_COLORS).flat(), "#888"];
  add({ id: "route-casing", type: "line", source: "route",
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": "#fff", "line-width": 11, "line-opacity": 0.9 } });
  add({ id: "route-ride", type: "line", source: "route", filter: ["==", ["get", "kind"], "ride"],
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": rideColor, "line-width": 6 } });
  add({ id: "route-walk", type: "line", source: "route", filter: ["!=", ["get", "kind"], "ride"],
    layout: { "line-join": "round" },
    paint: { "line-color": INK, "line-width": 4, "line-dasharray": [1.2, 1.6] } });
  add({ id: "sight", type: "fill", source: "dynamic", filter: ["==", ["get", "kind"], "sight"],
    paint: { "fill-color": "#fa5252", "fill-opacity": 0.1 } });
  add({ id: "sight-edge", type: "line", source: "dynamic",
    filter: ["==", ["get", "kind"], "sight"],
    paint: { "line-color": "#fa5252", "line-width": 2, "line-opacity": 0.6,
      "line-dasharray": [3, 3] } });
  add({ id: "ping", type: "fill", source: "dynamic", filter: ["==", ["get", "kind"], "ping"],
    paint: { "fill-color": "#e03131", "fill-opacity": ["*", 0.15, ["get", "fade"]] } });
  add({ id: "ping-edge", type: "line", source: "dynamic", filter: ["==", ["get", "kind"], "ping"],
    paint: { "line-color": "#e03131", "line-width": 3, "line-opacity": ["get", "fade"],
      "line-dasharray": [1.5, 2] } });
  add({ id: "stations", type: "circle", source: "stations",
    paint: { "circle-radius": 5, "circle-color": "#fff", "circle-stroke-color": INK,
      "circle-stroke-width": 3 } });
  map.addLayer({ id: "station-names", type: "symbol", source: "stations", minzoom: 16,
    layout: { "text-field": ["get", "name"], "text-font": ["Noto Sans Bold"], "text-size": 13,
      "text-offset": [0, 1.2], "text-anchor": "top", "text-optional": true },
    paint: { "text-color": INK, "text-halo-color": "#fff", "text-halo-width": 2.5 } });
}

function drawStatic(w) {
  const area = w.area;
  let ring;
  if (area.kind === "polygon") ring = area.vertices.map(lngLat);
  else if (area.kind === "circle") ring = circle([area.center_lat, area.center_lon], area.radius_m);
  else {
    ring = [[area.min_lon, area.min_lat], [area.max_lon, area.min_lat],
      [area.max_lon, area.max_lat], [area.min_lon, area.max_lat]];
  }
  ring = [...ring, ring[0]];
  // Dim everything outside the play area: a world-sized ring with the area as a hole.
  const outside = [[-179, -85], [179, -85], [179, 85], [-179, 85], [-179, -85]];
  map.getSource("area").setData(fc([
    feature({ type: "Polygon", coordinates: [outside, ring] }, { kind: "dim" }),
    feature({ type: "LineString", coordinates: ring }, { kind: "edge" }),
  ]));
  map.getSource("lines").setData(fc(w.lines.map((line) => feature(
    { type: "LineString", coordinates: line.path.map(lngLat) },
    { color: MODE_COLORS[line.mode] || "#888", underground: !!line.underground }))));
  map.getSource("stations").setData(fc(w.stations.map((st) => feature(
    { type: "Point", coordinates: lngLat(st.pos) }, { name: st.name }))));
  // Café signs stay visible in the 3D town too (they are not ``.entity`` markers).
  for (const m of cafeMarkers) m.remove();
  cafeMarkers = (w.cafes || []).map((cafe) => {
    const el = document.createElement("div");
    el.className = "cafe-sign";
    el.title = `${cafe.name}: coffee ${w.coffee_price_ft} Ft (C)`;
    el.textContent = "☕";
    return new maplibregl.Marker({ element: el }).setLngLat(lngLat(cafe.pos)).addTo(map);
  });
}

let cafeMarkers = [];
let jailMarker = null;

// The jail on the flat map (the 3D town draws its own cell): a police badge that flashes
// while someone is locked in.
function renderJail(jail) {
  if (!jail) return;
  if (!jailMarker) {
    const el = document.createElement("div");
    el.className = "entity";
    el.innerHTML = '<div class="jail-sign"><span class="bars">🚔</span>BÖRTÖN</div>';
    jailMarker = new maplibregl.Marker({ element: el }).setLngLat(lngLat(jail.pos)).addTo(map);
  }
  jailMarker.setLngLat(lngLat(jail.pos));
  const sign = jailMarker.getElement().firstChild;
  sign.title = `Jail: ${jail.name}`;
  sign.classList.toggle("busy", jail.busy);
}

const parcels = { markers: [], goal: null };
// Package destinations: an icon per kind of landmark (a flag for a plain street spot).
const LANDMARK_ICONS = {
  statue: "🗿", monument: "🗽", castle: "🏰", church: "⛪", building: "🏛️", fountain: "⛲",
  mural: "🎨", museum: "🏛️", attraction: "⭐", viewpoint: "👀", theatre: "🎭",
};
const landmarkIcon = (kind) => LANDMARK_ICONS[kind] || "🏁";
// "Szabadság-szobor (near Gellért tér)", or "near Gellért tér" for a street spot.
const destination = (d) =>
  d.landmark ? `<b>${esc(d.landmark)}</b> <span class="muted">near ${esc(d.near)}</span>`
    : `near <b>${esc(d.near)}</b>`;
const metres = (m) => (m >= 1000 ? `${(m / 1000).toFixed(1)} km` : `${m} m`);

function renderParcels(s) {
  const list = s.packages || [];
  while (parcels.markers.length > list.length) parcels.markers.pop().remove();
  list.forEach((pos, i) => {
    if (!parcels.markers[i]) {
      const el = document.createElement("div");
      el.className = "parcel-sign";
      el.title = "A package: walk here and press E";
      el.textContent = "📦";
      parcels.markers[i] = new maplibregl.Marker({ element: el }).setLngLat(lngLat(pos)).addTo(map);
    }
    parcels.markers[i].setLngLat(lngLat(pos));
    showIfOnScreen(parcels.markers[i], pos);
  });
  if (s.delivery) {
    if (!parcels.goal) {
      const el = document.createElement("div");
      el.className = "goal-sign";
      el.textContent = landmarkIcon(s.delivery.kind);
      parcels.goal = new maplibregl.Marker({ element: el }).setLngLat(lngLat(s.delivery.pos))
        .addTo(map);
    }
    parcels.goal.setLngLat(lngLat(s.delivery.pos));
    showIfOnScreen(parcels.goal, s.delivery.pos);
    parcels.goal.getElement().textContent = landmarkIcon(s.delivery.kind);
    parcels.goal.getElement().title = s.delivery.landmark
      ? `Deliver here: ${s.delivery.landmark} (near ${s.delivery.near})`
      : `Deliver here (near ${s.delivery.near})`;
  } else if (parcels.goal) {
    parcels.goal.remove();
    parcels.goal = null;
  }
}

/** Ring of [lon, lat] approximating a circle of ``radius`` metres. */
function circle([lat, lon], radius) {
  const dLat = radius / 111320;
  const dLon = dLat / Math.cos((lat * Math.PI) / 180);
  const ring = [];
  for (let i = 0; i <= 48; i++) {
    const a = (i / 48) * 2 * Math.PI;
    ring.push([lon + dLon * Math.cos(a), lat + dLat * Math.sin(a)]);
  }
  return ring;
}

function clearDynamic() {
  groundKey = null;
  for (const m of markers.vehicles.values()) m.remove();
  markers.vehicles.clear();
  for (const m of markers.hunters) m.remove();
  markers.hunters = [];
  for (const m of markers.marks || []) m.remove();
  markers.marks = [];
  for (const key of ["player", "dodger"]) {
    if (markers[key]) { markers[key].remove(); markers[key] = null; }
  }
  if (jailMarker) { jailMarker.remove(); jailMarker = null; }
  last.money = last.tickets = null;
  for (const m of parcels.markers) m.remove();
  parcels.markers = [];
  if (parcels.goal) { parcels.goal.remove(); parcels.goal = null; }
  clearTags();
}

// --- connection: connect, resume after a drop, watchdog -------------------------------------
//
// The server sends `welcome` {pid, token, code, grace_s} after create, join, solo and resume.
// We keep {code, token} in sessionStorage: after a dropped connection (or a reload) `resume`
// takes the seat back, as long as the server still holds it (grace_s). A socket that a resume
// from another tab replaced is closed with code 4001: we do not resume on our own then (two
// tabs would take the seat back and forth), only when the player taps "Play here".

const SESSION_KEY = "fare-dodger-session";
const WATCHDOG_TICK_MS = 1000;
const WATCHDOG_MS = 3000;          // no message this long during a match: the socket is dead
const RETRY_MS = [500, 1000, 2000, 4000]; // then every 5 s
const RETRY_LAST_MS = 5000;
const ATTEMPT_TIMEOUT_MS = 5000;   // a connecting socket that says nothing is dropped
// The server tells us its grace in `welcome.grace_s`; we give up a little after it. These
// are only for a server that does not send it.
const GIVE_UP_MARGIN_MS = 10000;
const GIVE_UP_FALLBACK_MS = { multi: 70000, solo: 600000 };
const CLOSE_REPLACED = 4001;      // the server closed this socket: another tab took the seat
const LEAVE_WAIT_MS = 2000;       // how long to wait for the server to free a seat
const REFUSED = "Could not reconnect to the game.";

let lastMessageAt = 0;      // performance.now() of the last message from the server
let seenSnapshot = false;   // this connection is in a match (the watchdog only runs then)
let wasSolo = false;        // the current game is solo (picks the fallback give-up limit)
let giveUpMs = GIVE_UP_FALLBACK_MS.multi; // how long a reconnect keeps trying
const reconnect = { on: false, since: 0, tries: 0, timer: null, attemptTimer: null };

function loadSession() {
  try {
    const s = JSON.parse(sessionStorage.getItem(SESSION_KEY));
    if (s && typeof s.code === "string" && typeof s.token === "string") return s;
  } catch { /* unavailable or garbage */ }
  return null;
}

function saveSession(session) {
  try { sessionStorage.setItem(SESSION_KEY, JSON.stringify(session)); } catch { /* private mode */ }
}

function clearSession() {
  try { sessionStorage.removeItem(SESSION_KEY); } catch { /* private mode */ }
}

// The "Rejoin game ABCD" button at the top of the menu, after a reload during a match.
function showRejoin() {
  const session = loadSession();
  $("rejoin").hidden = !session;
  if (session) $("rejoin-code").textContent = session.code;
}

// Gives up a saved seat on a fresh socket: the `leave` hello with its code and token. Resolves
// when the server has closed the socket, or after LEAVE_WAIT_MS, whichever comes first.
function leaveSeat(session) {
  return new Promise((resolve) => {
    let socket;
    const done = () => {
      clearTimeout(timer);
      try { socket?.close(); } catch { /* already closed */ }
      resolve();
    };
    const timer = setTimeout(done, LEAVE_WAIT_MS);
    try {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      socket = new WebSocket(`${proto}://${location.host}/ws`);
    } catch { done(); return; }
    socket.onopen = () => socket.send(JSON.stringify(
      { type: "leave", code: session.code, token: session.token }));
    socket.onclose = done;
    socket.onerror = done;
  });
}

function connect(hello) {
  wasSolo = hello.type === "solo" || (hello.type === "resume" && !!hello.solo);
  const { solo: _solo, ...message } = hello; // `solo` is only for us, not for the server
  stopReconnect();
  giveUpMs = GIVE_UP_FALLBACK_MS[wasSolo ? "solo" : "multi"];
  leaving = false;
  seenSnapshot = false;
  openSocket(message);
}

function openSocket(hello) {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const socket = new WebSocket(`${proto}://${location.host}/ws`);
  ws = socket;
  lastMessageAt = performance.now();
  socket.onopen = () => socket.send(JSON.stringify(hello));
  socket.onmessage = (ev) => {
    if (ws !== socket) return;
    // First thing: when the handler ran. After a freeze or throttling that is later than the
    // arrival, so the stall detector and the visibilitychange reset cover for it.
    lastMessageAt = performance.now();
    const msg = JSON.parse(ev.data);
    if (msg.type === "welcome") {
      saveSession({ code: msg.code, token: msg.token, solo: wasSolo });
      if (typeof msg.grace_s === "number") giveUpMs = msg.grace_s * 1000 + GIVE_UP_MARGIN_MS;
      if (reconnect.on) {
        stopReconnect();
        holding = false; // the server released the hold with the old socket
        sendKeys(); // the server cleared our keys while we were away: say what is held now
      }
    } else if (msg.type === "error" || msg.type === "closed") {
      refused(msg.message);
    } else if (msg.type === "lobby") {
      seenSnapshot = false;
      showLobby(msg);
    } else if (msg.type === "snapshot") {
      seenSnapshot = true;
      // Draw only the newest snapshot (on the next frame), so a slow frame never builds up
      // a queue of stale ones; keep every snapshot's messages.
      pendingEvents.push(...msg.events);
      pending = msg;
    }
  };
  socket.onclose = (ev) => {
    if (leaving || ws !== socket) return;
    if (ev.code === CLOSE_REPLACED) { showReplaced(); return; }
    if (reconnect.on) scheduleRetry();
    else if (loadSession()) startReconnect();
    else refused("Lost the connection to the server.");
  };
}

// Another tab took the seat. Nothing reconnects by itself; "Play here" takes it back.
function showReplaced() {
  stopReconnect();
  seenSnapshot = false;
  for (const k of Object.keys(keys)) keys[k] = false;
  touch?.releaseAll();
  $("replaced").hidden = false;
}

// The server said no (or the game is over): the saved place is useless, show why.
function refused(message) {
  goToMenu();
  menuError(message);
}

// Closes the current socket without its close handler reacting to it.
function dropConnection() {
  stopReconnect();
  leaving = true;
  if (ws) {
    const socket = ws;
    ws = null;
    socket.onclose = null;
    try { socket.close(); } catch { /* already closed */ }
  }
}

function startReconnect() {
  if (reconnect.on || leaving) return;
  reconnect.on = true;
  reconnect.since = performance.now();
  reconnect.tries = 0;
  for (const k of Object.keys(keys)) keys[k] = false; // nothing stays held while we are away
  touch?.releaseAll(); // and the stick, its knob and the sprint button let go too
  $("reconnect").hidden = false;
  tryResume();
}

function stopReconnect() {
  reconnect.on = false;
  clearTimeout(reconnect.timer);
  clearTimeout(reconnect.attemptTimer);
  $("reconnect").hidden = true;
}

// One attempt: a new socket that opens with `resume`. Its failure schedules the next one.
function tryResume() {
  clearTimeout(reconnect.timer);
  clearTimeout(reconnect.attemptTimer);
  const session = loadSession();
  if (!reconnect.on || !session) return;
  if (performance.now() - reconnect.since > giveUpMs) {
    refused(REFUSED);
    return;
  }
  if (ws) {
    ws.onclose = null;
    try { ws.close(); } catch { /* already closed */ }
  }
  reconnect.tries += 1;
  openSocket({ type: "resume", code: session.code, token: session.token });
  const socket = ws;
  reconnect.attemptTimer = setTimeout(() => {
    // Still no welcome: a dead network can leave a socket connecting for a minute.
    if (!reconnect.on || ws !== socket) return;
    socket.onclose = null;
    try { socket.close(); } catch { /* already closed */ }
    scheduleRetry();
  }, ATTEMPT_TIMEOUT_MS);
}

function scheduleRetry() {
  clearTimeout(reconnect.timer);
  clearTimeout(reconnect.attemptTimer);
  const wait = RETRY_MS[reconnect.tries - 1] ?? RETRY_LAST_MS;
  reconnect.timer = setTimeout(() => {
    // A hidden page does not retry (it would be throttled anyway); it retries on return.
    if (!document.hidden) tryResume();
  }, wait);
}

// Snapshots come about 20 times a second: 3 s of silence in a match is a half-open socket
// (a network change). Not in the lobby, where messages only come when something changes.
// A frozen or throttled page (screen lock, backgrounded tab) has snapshots queued that it has
// not processed yet, so a late tick of this timer is no proof the socket is dead: give the
// queue one more period instead.
let lastWatchdogTick = performance.now();
function checkWatchdog() {
  const now = performance.now();
  const stalled = now - lastWatchdogTick > WATCHDOG_TICK_MS * 2;
  lastWatchdogTick = now;
  if (stalled) lastMessageAt = now;
  if (reconnect.on || leaving || !ws || ws.readyState !== WebSocket.OPEN || !seenSnapshot) return;
  if (now - lastMessageAt > WATCHDOG_MS) startReconnect();
}
setInterval(checkWatchdog, WATCHDOG_TICK_MS);

// Back on the page or the network: try again at once instead of waiting for the backoff.
function retryNow() {
  if (reconnect.on) tryResume();
  else checkWatchdog();
}
window.addEventListener("online", () => {
  if (backdropFailed && !loading && !$("menu").hidden) loadBackdrop();
  retryNow();
});
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState !== "visible") return;
  if (reconnect.on) tryResume();
  else lastMessageAt = performance.now(); // queued snapshots first, the watchdog one period later
  if (wantAwake) keepAwake(true); // the browser releases the wake lock when the page hides
});

// --- keep the screen awake while a match is on screen (desktop and touch alike) ------------

let wakeLock = null;
let wantAwake = false;

async function keepAwake(on) {
  wantAwake = on;
  if (!on) {
    const lock = wakeLock;
    wakeLock = null;
    if (lock) {
      try { await lock.release(); } catch { /* already released */ }
    }
    return;
  }
  if (wakeLock || !navigator.wakeLock || document.visibilityState !== "visible") return;
  try {
    const lock = await navigator.wakeLock.request("screen");
    if (!wantAwake || wakeLock) {
      lock.release().catch(() => {});
      return;
    }
    wakeLock = lock;
    lock.addEventListener("release", () => { if (wakeLock === lock) wakeLock = null; });
  } catch { /* unsupported, refused (low battery) or page hidden: play on */ }
}

function send(msg) {
  if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg));
}

function setFollow(on) {
  follow = on;
  $("follow").hidden = on;
}

// --- rendering --------------------------------------------------------------------------

// Flat-view marker; hidden by CSS once the map is zoomed into the toy town.
function divMarker(pos, html, z) {
  const el = document.createElement("div");
  el.className = "entity";
  el.innerHTML = html;
  el.style.zIndex = z;
  return new maplibregl.Marker({ element: el }).setLngLat(lngLat(pos)).addTo(map);
}

function render(s) {
  enterGame();
  match = s.match;
  if (match.district !== district) {
    if (!loading) loadDistrict(match.district);
    return; // draw once the district's map is in
  }
  const alertsOn = s.mode === "tags" && !!s.tags;
  if (s.status === "running") lastRecap = null;   // a recap is only for the round just ended
  for (const e of s.events) {
    if (e.kind === "recap" && e.recap) {
      lastRecap = { round: match.round, recap: e.recap };
      if (!$("overlay").hidden) drawRecap(s);
    }
    // The action button already shows the tag percentage: no "Tagging A" toast, and no toast
    // that repeats the alert banner.
    const banner = alertsOn ? alertFor(e, s.role, s.tags, s.player?.name) : null;
    if (e.text && !(alertsOn && e.kind === "tag_started") && shouldToast(e, banner, coarsePointer)) {
      toast(e.kind, e.text);
    }
    // A Bounty Hunter's tag alert: the arrow to that spot flashes for 2 s.
    if (alertsOn && e.kind === "tag_done" && s.role === "hunter" && e.spot) {
      spotFlash.set(e.spot, performance.now() + 2000);
    }
    // A Tags alert banner brings its own sound: nothing else plays for that event.
    if (banner && showAlert(banner)) continue;
    if (e.kind === "inspection") {
      const ok = e.text.includes("valid");
      burst(ok ? "good" : "bad");
      play(ok ? "ok" : "inspection");
    } else if (e.kind === "caught") {
      burst("caught", `🚨 ${e.text}`, 2600);
      shake();
      play("caught");
    } else if (e.kind === "end" && s.player.state === "caught") {
      burst("bad", "CAUGHT! 🚨", 2600);
    } else if (e.kind === "end" && s.role === "dodger" &&
        (s.status === "escaped" || s.status === "tagged")) {
      play("escape");
    } else if (e.kind === "board") play("board");
    else if (e.kind === "alight") play("alight");
    else if (e.kind === "coffee" && e.text.startsWith("☕")) play("coffee");
    else if (e.kind === "package" || e.kind === "ticket") play("money");
  }
  renderDanger(s);
  renderAhead(s);
  renderJailBanner(s);
  // Zoomed into the toy town the flat markers are hidden: drop them instead of moving them
  // (MapLibre repositions every marker on every frame).
  const toy = $("map").classList.contains("toy");
  if (toy) clearFlatMarkers();
  else {
    renderVehicles(s.vehicles, s.ride ? s.ride.trip : null);
    renderHunters(s.hunters, s.role);
    renderDodgers(s.dodgers, s.role);
    renderPlayer(s.player, s.role);
  }
  renderMarks(s.marks || []);
  renderGround(s, toy);
  town.update(s);
  renderScore(match, inTutorial(s));
  renderHud(s);
  renderTimer(s, match);
  renderCountdown(s, match);
  renderToggle(s);
  renderAction(s);
  drawMinimap(s);
  renderPingArrow(s);
  renderParcels(s);
  renderTags(s, match.round);
  renderJail(s.jail);
  cam.target = s.player.pos;
  if (s.mode === "tags" && s.plan) startFlyOver(s, match.round);
  else endFlyOver();
  tutorialRoom = inTutorial(s);
  renderCoach(s);
  if (match.round_over && shownRound !== match.round) showResult(s, match);
  if (match.round_over && s.room && s.room.loading) {
    $("again").textContent = "Loading the next district…";
  } else if (match.round_over && s.room && s.room.next_round_in !== null && !s.room.host) {
    $("again").textContent = `Next round in ${Math.ceil(s.room.next_round_in)}…`;
  } else if (match.round_over && s.room && s.room.next_round_in !== null) {
    $("again").textContent = label(`Next round in ${Math.ceil(s.room.next_round_in)} · Enter: now`,
        `Next round in ${Math.ceil(s.room.next_round_in)} · tap: now`);
  }
  if (!match.round_over) { $("overlay").hidden = true; shownRound = null; }
}

function renderVehicles(list, myTrip) {
  const seen = new Set();
  for (const [trip, lat, lon, mode, route, , shown = 1] of list) {
    seen.add(trip);
    let m = markers.vehicles.get(trip);
    if (!m) {
      m = divMarker([lat, lon], `<div class="vehicle">${pill(mode, route)}</div>`, 1);
      markers.vehicles.set(trip, m);
    } else {
      m.setLngLat([lon, lat]);
    }
    const el = m.getElement();
    el.firstChild.classList.toggle("mine", trip === myTrip);
    el.style.opacity = shown;  // fading in before its first stop, out after its last
    el.style.zIndex = trip === myTrip ? 900 : 1;
  }
  for (const [trip, m] of markers.vehicles) {
    if (!seen.has(trip)) { m.remove(); markers.vehicles.delete(trip); }
  }
}

function renderHunters(list, role) {
  // As the Dodger these are the enemy (only the close ones); as a Bounty Hunter, the team.
  const team = role === "hunter" ? " team" : "";
  while (markers.hunters.length > list.length) markers.hunters.pop().remove();
  list.forEach((hunter, i) => {
    const cls = `toon hunter${team}${hunter.riding ? " riding" : ""}` +
      `${hunter.chasing ? " chasing" : ""}`;
    if (!markers.hunters[i]) {
      markers.hunters[i] = divMarker(hunter.pos, `<div class="${cls}">🤠</div>`, 800);
    }
    markers.hunters[i].setLngLat(lngLat(hunter.pos));
    markers.hunters[i].getElement().firstChild.className = cls;
  });
}

// Other Dodgers: your teammates when you run, the ones in sight when you hunt.
function renderDodgers(list, role) {
  markers.dodgers = markers.dodgers || [];
  while (markers.dodgers.length > list.length) markers.dodgers.pop().remove();
  list.forEach((d, i) => {
    const kind = role === "hunter" ? "wanted" : "mate";
    const cls = `toon ${kind}${d.held ? " held" : ""}${d.caught ? " out" : ""}`;
    if (!markers.dodgers[i]) {
      markers.dodgers[i] = divMarker(d.pos, `<div class="${cls}" title="${esc(d.name)}">🏃</div>`, 950);
    }
    markers.dodgers[i].setLngLat(lngLat(d.pos));
    markers.dodgers[i].getElement().firstChild.className = cls;
  });
}

// Your team's pings (the middle mouse button): a pulsing pin with who put it there.
function renderMarks(list) {
  markers.marks = markers.marks || [];
  while (markers.marks.length > list.length) markers.marks.pop().remove();
  list.forEach((m, i) => {
    const html = `<div class="mark">📍<small>${esc(m.name)}</small></div>`;
    if (!markers.marks[i]) markers.marks[i] = divMarker(m.pos, html, 1200);
    const marker = markers.marks[i];
    marker.setLngLat(lngLat(m.pos));
    const el = marker.getElement();
    if (el.dataset.key !== `${m.name}|${m.pos}`) {
      el.dataset.key = `${m.name}|${m.pos}`;
      el.innerHTML = html;
    }
    el.style.opacity = Math.min(1, Math.max(0, (8 - m.age_s) / 2));  // fades out at the end
  });
}

function clearFlatMarkers() {
  for (const m of markers.vehicles.values()) m.remove();
  markers.vehicles.clear();
  for (const m of markers.hunters) m.remove();
  markers.hunters = [];
  for (const m of markers.dodgers || []) m.remove();
  markers.dodgers = [];
  if (markers.player) { markers.player.remove(); markers.player = null; }
}

// --- Tags: spot markers, status line, hint and the hold key (Q) ----------------------------

const tagMarkers = new Map();   // letter -> maplibre marker
let tagsMode = false;           // the round being shown is Tags (Q is only active then)
let holding = false;            // Q is down
let prevHere = null;            // tags.here of the previous snapshot
let holdRound = null;           // round the hold state belongs to

function clearTags() {
  for (const m of tagMarkers.values()) m.remove();
  tagMarkers.clear();
  clearRoute();
  arrowSnap = null;
  for (const el of spotArrows) el.hidden = true;
}

// --- Tags: the suggested route (line on the map, label at the next stop) ---------------------

let routeKey = null;      // the route.key drawn now
let routePos = "";        // the player position the first walk leg was drawn from
let routeLabel = null;    // maplibre marker with "Tram 4 leaves in 20 s"

function clearRoute() {
  routeKey = null;
  routePos = "";
  if (map?.getSource("route")) map.getSource("route").setData(fc([]));
  if (routeLabel) { routeLabel.remove(); routeLabel = null; }
}

function renderRoute(route, pos) {
  if (!route) { clearRoute(); return; }
  // The line is redrawn when the route changes, or while the first leg is a walk and you
  // move (its start follows you, so the line shortens). Not on every snapshot otherwise.
  const walking = route.legs?.[0]?.kind === "walk" && pos ? pos.join() : "";
  if (route.key !== routeKey || walking !== routePos) {
    routeKey = route.key;
    routePos = walking;
    map.getSource("route")?.setData(routeGeoJSON(route, walking ? pos : null));
  }
  // The label sits at the stop and counts down; while riding the line alone is enough.
  const next = route.next;
  const text = next && !next.riding && next.kind === "ride"
    ? routeLine(route, document.body.classList.contains("touch")) : "";
  if (!text) {
    if (routeLabel) { routeLabel.remove(); routeLabel = null; }
    return;
  }
  if (!routeLabel) {
    const el = document.createElement("div");
    el.className = "route-label";
    routeLabel = new maplibregl.Marker({ element: el, anchor: "bottom" })
      .setLngLat(lngLat(next.pos)).addTo(map);
  }
  const el = routeLabel.getElement();
  if (el.textContent !== text) el.textContent = text;
  if (el.dataset.at !== next.pos.join()) {
    el.dataset.at = next.pos.join();
    routeLabel.setLngLat(lngLat(next.pos));
  }
}

// --- Tags: edge arrows towards the spots (arrowTargets picks which) --------------------------

const spotArrows = [];    // the .edge-arrow.spot elements: #spot-arrow first, others on demand
const spotFlash = new Map();   // letter -> time (ms) the flash ends

function spotArrowEl(i) {
  while (spotArrows.length <= i) {
    if (!spotArrows.length) { spotArrows.push($("spot-arrow")); continue; }
    const el = $("spot-arrow").cloneNode(true);
    el.removeAttribute("id");
    for (const n of el.querySelectorAll("[id]")) n.removeAttribute("id");
    el.hidden = true;
    $("spot-arrow").after(el);
    spotArrows.push(el);
  }
  return spotArrows[i];
}

let arrowSnap = null;     // the snapshot the spot arrows were last drawn for
let arrowFrame = 0;       // pending requestAnimationFrame of a move-driven redraw

// The camera moved (follow, drag, zoom, fly-over): redraw the spot arrows, at most once a
// frame, so a spot that came on screen loses its arrow without waiting for a snapshot.
function respotArrows() {
  if (arrowFrame || !arrowSnap) return;
  arrowFrame = requestAnimationFrame(() => {
    arrowFrame = 0;
    if (arrowSnap && map) renderSpotArrows(arrowSnap);
  });
}

function renderSpotArrows(s) {
  arrowSnap = s;
  // The fly-over shows the spots itself: no arrows while it runs.
  const running = s.mode === "tags" && s.status === "running" && s.tags && !cinematic;
  const here = s.tags?.here?.spot;
  const touchOn = document.body.classList.contains("touch");
  const targets = running
    ? arrowTargets(s.tags, s.role, s.tags.route, touchOn).filter((sp) => sp.letter !== here)
    : [];
  const now = performance.now();
  const n = Math.max(targets.length, spotArrows.length, 1);
  for (let i = 0; i < n; i++) {
    const el = spotArrowEl(i);
    const spot = targets[i];
    edgeArrow(el, el.querySelector("i"), el.querySelector("span:last-child"),
      spot ? spot.pos : null, s,
      spot ? `${spot.letter} · ${fmtDist(spot.distance_m ?? metresBetween(s.player.pos, spot.pos))}` : "");
    el.classList.toggle("flash", !!spot && (spotFlash.get(spot.letter) ?? 0) > now);
  }
  separateArrows(spotArrows.filter((el) => !el.hidden));
}

// Arrows for spots in the same direction would sit on top of each other: slide each one
// along its screen edge until it clears the ones placed before it.
function separateArrows(els) {
  const W = 92;
  const H = 76;
  const width = map.getContainer().clientWidth;
  const height = map.getContainer().clientHeight;
  const placed = [];
  for (const el of els) {
    let x = parseFloat(el.style.left);
    let y = parseFloat(el.style.top);
    const horiz = el.dataset.edge !== "v";
    const clash = (cx, cy) => placed.some((p) => Math.abs(p.x - cx) < W && Math.abs(p.y - cy) < H);
    if (clash(x, y)) {
      const x0 = x;
      const y0 = y;
      for (let i = 1; i <= 8; i++) {
        const d = i * (horiz ? W : H) * (i % 2 ? 1 : -1);
        const cx = horiz ? x0 + d : x0;
        const cy = horiz ? y0 : y0 + d;
        if (cx < W / 2 || cx > width - W / 2 || cy < H / 2 || cy > height - H / 2) continue;
        if (!clash(cx, cy)) { x = cx; y = cy; break; }
      }
      el.style.left = `${x}px`;
      el.style.top = `${y}px`;
    }
    placed.push({ x, y });
  }
}

// Q down or up. Only sent when it changes (key repeat is ignored).
function setHold(on) {
  if (on === holding) return;
  if (on && !tagsMode) return;
  holding = on;
  send({ type: "hold", on });
}

function renderTags(s, round) {
  if (roundStarted(holdRound, round)) {
    // A new round is a new game on the server with no hold: start from "not holding" so a
    // Q still held down is sent again by its key repeat.
    holding = false;
    prevHere = null;
  }
  holdRound = round ?? holdRound;
  tagsMode = s.mode === "tags" && !!s.tags;
  const tags = tagsMode ? s.tags : null;
  $("help-tag").hidden = !tagsMode;
  document.body.classList.toggle("tags", tagsMode);   // phone layout rules (style.css)
  $("tag-line").hidden = true;   // the tracker row replaced the status line
  renderTracker(tags ? s : null);
  renderRoute(tags && s.status === "running" ? tags.route : null, s.player?.pos);
  if (!tags) {
    clearTags();
    clearAlerts();
    $("tag-hint").hidden = true;
    if (holding) holding = false;
    prevHere = null;
    return;
  }
  // The spot went away under a held key: let go (the server stopped it as well).
  if (holdChanged(prevHere, tags.here, holding)) setHold(false);
  prevHere = tags.here;
  // The action button says the same as the hint, so the hint only shows without it.
  const hint = s.status === "running" && !currentAction
    ? holdHint(tags, s.role, document.body.classList.contains("touch")) : null;
  $("tag-hint").hidden = !hint;
  if (hint) $("tag-hint").textContent = hint;
  const seen = new Set();
  for (const spot of tags.spots) {
    seen.add(spot.letter);
    const st = spotStyle(spot);
    let m = tagMarkers.get(spot.letter);
    if (!m) {
      const el = document.createElement("div");
      el.className = "tag-spot";
      m = new maplibregl.Marker({ element: el, anchor: "bottom" }).setLngLat(lngLat(spot.pos)).addTo(map);
      tagMarkers.set(spot.letter, m);
    }
    const el = m.getElement();
    const key = `${spot.state}|${st.icon}`;
    if (el.dataset.key !== key) {
      el.dataset.key = key;
      el.style.setProperty("--fill", st.fill);
      el.style.setProperty("--ring", st.ring);
      el.style.color = spot.state === "dry" || spot.state === "open" ? "#fff" : INK;
      el.classList.toggle("pulse", st.pulse);
      // An open spot is just its letter; the other states add a readable icon.
      el.innerHTML = `<b>${esc(spot.letter)}</b>` +
        (spot.state === "open" ? "" : `<i>${esc(st.icon)}</i>`);
    }
    el.title = `${spot.letter}: ${spot.name} (near ${spot.near})`;
    showIfOnScreen(m, spot.pos);
  }
  for (const [letter, m] of tagMarkers) {
    if (!seen.has(letter)) { m.remove(); tagMarkers.delete(letter); }
  }
}

// Sight circles of the Bounty Hunters on foot and the last radar pings, drawn on the ground.
// In the toy town the sight circles are discs in the 3D layer; here the GeoJSON source (which
// MapLibre re-processes on every update) changes only when what it shows does, and with
// moving circles at most GROUND_HZ times a second.
const GROUND_HZ = 5;
let groundKey = null;
let groundAt = 0;
function renderGround(s, toy) {
  // A Dodger sees the Bounty Hunters (and so their circles) only zoomed in close.
  const sight = toy ? [] : s.hunters.filter((h) => !h.riding && s.role === "hunter");
  const pings = (s.pings || []).map((ping) => ({ pos: ping.pos,
    fade: Math.round(Math.max(0.15, 1 - ping.age_s / pingEvery(s, world)) * 20) / 20 }));
  const key = JSON.stringify([sight.map((h) => h.pos), pings]);
  const now = performance.now();
  if (key === groundKey || (sight.length && now - groundAt < 1000 / GROUND_HZ)) return;
  groundKey = key;
  groundAt = now;
  const features = sight.map((h) => feature(
    { type: "Polygon", coordinates: [circle(h.pos, world.sight_radius_m)] }, { kind: "sight" }));
  // Every Dodger's last report, not just the newest (as on the minimap).
  for (const ping of pings) {
    features.push(feature({ type: "Polygon", coordinates: [circle(ping.pos, 60)] },
      { kind: "ping", fade: ping.fade }));
  }
  map.getSource("dynamic").setData(fc(features));
}

function renderPlayer(p, role) {
  const moving = keys.up || keys.down || keys.left || keys.right;
  const state = p.state === "walk" && !moving ? "idle" : p.state;
  let face = { held: "😬", wait: "🧍", idle: "🧍" }[state] || "🏃";
  if (role === "hunter") face = "🤠";
  const cls = `toon player ${role} ${state}`;
  if (!markers.player) {
    markers.player = divMarker(p.pos, `<div class="${cls}">${face}</div>`, 1000);
  }
  markers.player.setLngLat(lngLat(p.pos));
  const el = markers.player.getElement().firstChild;
  el.className = cls;
  if (el.textContent !== face) el.textContent = face;
}

function renderScore(m, tutorial) {
  $("score-you").textContent = m.score.you;
  $("score-bots").textContent = m.score.them;
  $("them-name").textContent = m.names.them;
  document.querySelector("#topbar .team.you").hidden = tutorial;
  document.querySelector("#topbar .team.bots").hidden = tutorial;
  $("round").textContent = roundLabel(m, tutorial);
  $("role").textContent = ROLE_LABEL[m.role];
  $("role").className = `chip role ${m.role}`;
  $("district").textContent = `📍 ${world.name}`;
}

function setChip(id, value) {
  if (last[id] === value) return;
  const el = $(id);
  el.textContent = value;
  if (last[id] !== null) {
    const chip = el.parentElement;
    chip.classList.remove("bump");
    void chip.offsetWidth; // restart the animation
    chip.classList.add("bump");
  }
  last[id] = value;
}

function renderHud(s) {
  const hunter = s.role === "hunter";
  const hour = Number(s.clock.slice(0, 2)) % 24;
  const night = hour >= 21 || hour < 5;  // night buses only, mostly
  $("clock").textContent = `${night ? "🌙" : "🕗"} ${s.clock.slice(0, 5)}`; // small: the timer counts
  $("remaining").textContent = `⏳ ${mmss(s.remaining_s / world.time_scale)}`;
  $("wallet").hidden = !s.wallet;
  if (s.wallet) {
    setChip("money", s.wallet.money);
    setChip("tickets", s.wallet.tickets);
  }
  const coffee = s.coffee || {};
  $("boost").hidden = coffee.boost_s == null;
  if (coffee.boost_s != null) $("boost-s").textContent = mmss(coffee.boost_s / world.time_scale);
  // (The word sits in a span so the phone's HUD strip can show the emoji alone.)
  $("radar-label").innerHTML = hunter
    ? '📡<span class="rl"> next report</span>' : '🤠<span class="rl"> radar</span>';
  const frac = 1 - s.next_ping_s / pingEvery(s, world);
  $("ping-bar").style.width = `${Math.min(100, Math.max(0, frac * 100))}%`;
  $("ping-in").textContent = mmss(s.next_ping_s / world.time_scale);
  if (hunter) {
    $("nearest").textContent = s.seen
      ? "👀 The Dodger is in sight. Get them!"
      : "The Dodger is hidden. Follow the reports.";
    $("nearest").className = s.seen ? "danger" : "";
  } else {
    const near = s.nearest_hunter_m;
    const far = near >= 1000 ? (near / 1000).toFixed(1) + " km" : near + " m";
    $("nearest").textContent = `Nearest Bounty Hunter ${far}`;
    $("nearest").className = near <= world.sight_radius_m * 2 ? "danger" : "";
  }
  // The Dodger's top-bar sense of danger: red close, green far, neutral between.
  const threat = $("threat");
  threat.hidden = hunter || s.status !== "running" || s.nearest_hunter_m === null;
  if (!threat.hidden) {
    const near = s.nearest_hunter_m;
    threat.textContent = `🤠 ${near >= 1000 ? (near / 1000).toFixed(1) + " km" : near + " m"}`;
    threat.className = "threat" +
      (near <= world.see_radius_m * 1.5 ? " danger" : near >= world.see_radius_m * 4 ? " safe" : "");
  }

  let status;
  let held = false;
  if (s.player.state === "caught") {
    held = true;
    status = "🚨 You were caught. Watching your team…";
  } else if (s.ride) {
    const r = s.ride;
    const ticket = hunter ? "" :
      r.fined ? " · 🚨 fined" : r.ticket ? " · 🎫 valid" : " · 🙈 no ticket";
    const then = r.via.map(esc).join(", ");
    status = `Riding ${pill(r.mode, r.route)} ${arrow(r.bearing)} ${esc(r.headsign)}<br>` +
      `<span class="muted">Next: <b>${esc(r.next_stop)}</b>${then ? `, then ${then}` : ""}` +
      `${ticket}` +
      (r.alight_at ? ` · off at ${esc(r.alight_at)}` : label(" · E to get off", " · tap the switch to get off")) + "</span>";
  } else if (s.held_s !== null && s.jailed) {
    held = true;
    status = `🚔 In jail at ${esc(s.jail.name)}… <b>${mmss(s.held_s / world.time_scale)}</b><br>` +
      '<span class="muted">The Bounty Hunters know you\'re here. Run when the door opens!</span>';
  } else if (s.held_s !== null) {
    held = true;
    status = `📝 The inspectors are writing your fine… ` +
      `<b>${mmss(s.held_s / world.time_scale)}</b><br>` +
      `<span class="muted">${world.fine_ft} Ft. The Bounty Hunters know where you are!</span>`;
  } else if (coffee.brewing_s != null) {
    status = `☕ Making your coffee… <b>${mmss(coffee.brewing_s / world.time_scale)}</b><br>` +
      '<span class="muted">Stand still. Keep an eye out for Bounty Hunters!</span>';
  } else if (s.waiting) {
    status = `Waiting for ${esc(s.waiting.route)} → ${esc(s.waiting.headsign)} ` +
      `<span class="muted">(${mmss(s.waiting.in_s / world.time_scale)}, ${label("E to cancel", "tap the switch to cancel")})</span>` +
      (s.wallet && !s.wallet.tickets ? '<br><span class="danger">No ticket: risky!</span>' : "");
  } else {
    status = (coffee.boost_s != null ? "☕ Running on coffee" : "On foot") +
      (s.stop || coffee.cafe ? "" : ' <span class="muted">· walk to a stop to ride</span>');
  }
  // A space before each line break: the phone strip shows the status on one line.
  $("status").innerHTML = status.replaceAll("<br>", " <br>");
  $("status").className = held ? "status held" : "status";

  let parcel = "";
  if (s.delivery) {
    const d = s.delivery;
    parcel = `<div class="parcel-row">📦 → ${landmarkIcon(d.kind)} ${destination(d)} · ` +
      `${metres(d.distance_m)} · +${d.reward} Ft</div>`;
  } else if (s.package_here) {
    const p = s.package_here;
    parcel = `<h3><span>📦 A package</span><span class="chip" id="take-parcel">${label("E · ", "Take · ")}` +
      `+${p.reward} Ft</span></h3>` +
      `<div>→ ${landmarkIcon(p.kind)} ${destination(p)} · ${metres(p.distance_m)}</div>`;
  }
  const cafe = parcel + (coffee.cafe && coffee.brewing_s == null
    ? `<h3><span>☕ ${esc(coffee.cafe)}</span>` +
      `<span class="chip" id="coffee">${label("C · ", "")}☕ ${world.coffee_price_ft} Ft</span></h3>` +
      `<div class="muted">Runs you almost bus-fast for ` +
      `${mmss(world.coffee_boost_s / world.time_scale)}.</div>`
    : "");
  // The touch buttons for T and C: the same conditions as the chips below.
  // In Tags the action button replaces the ticket and hold buttons (the coffee one stays).
  const tagsNow = s.mode === "tags" && !!s.tags;
  touch?.context({
    ticket: !tagsNow && s.stop && s.wallet && s.status === "running" ? world.ticket_price_ft : null,
    coffee: coffee.cafe && coffee.brewing_s == null && s.status === "running"
      ? world.coffee_price_ft : null,
    tag: tagsNow ? null : s.tags?.here ?? null,  // the hold button (touch.js, task 12)
  });
  shownDepartures = s.stop ? s.stop.departures : [];
  if (!s.stop) { $("stop").innerHTML = cafe; return; }
  // A tapped departure that left, or that you now wait for, is no longer a preview.
  if (selectedTrip && !s.stop.departures.some((d) => String(d.trip) === selectedTrip && !d.waiting)) {
    selectedTrip = null;
  }
  const rows = s.stop.departures.map((d, i) =>
    `<div class="dep${d.waiting ? " waiting" : ""}` +
    `${lineKey(d) === hoverLine || String(d.trip) === selectedTrip ? " hover" : ""}` +
    `${String(d.trip) === selectedTrip ? " selected" : ""}" ` +
    `data-line="${lineKey(d)}" data-trip="${d.trip}"><span class="key">${i + 1}</span>` +
    pill(d.mode, d.route) + arrow(d.bearing) +
    `<span class="headsign">${esc(d.headsign)}` +
    (d.via.length ? `<small>via ${d.via.map(esc).join(" · ")}</small>` : "") + "</span>" +
    `<span class="in">${d.in_s <= 0 ? "now" : mmss(d.in_s / world.time_scale)}</span>` +
    (String(d.trip) === selectedTrip ? '<span class="pick" role="button">Pick</span>' : "") + "</div>");
  const buy = s.wallet
    ? `<span class="chip" id="buy">${label("T · ", "")}🎫 ${world.ticket_price_ft} Ft</span>` : "";
  $("stop").innerHTML = cafe + `<h3><span>🚏 ${esc(s.stop.name)}</span>${buy}</h3>` +
    (rows.length ? rows.join("") : '<div class="muted">No departures soon.</div>');
}

// Wait for the departure on screen with this trip (the same message as keys 1 to 6).
// Looked up now, not when the row was drawn: the list moves on every snapshot.
function waitForTrip(trip) {
  const index = shownDepartures.findIndex((d) => String(d.trip) === trip);
  if (index < 0) return false;
  send({ type: "wait", index, trip: shownDepartures[index].trip });
  return true;
}

const lineKey = (d) => `${d.pattern}:${d.pos}`;

// Which way a vehicle goes, as an arrow on the screen (it turns with the map).
function arrow(bearing) {
  if (bearing == null) return '<span class="dir"></span>';
  const turn = bearing - (map ? map.getBearing() : 0);
  return `<span class="dir" title="Heads ${compass(bearing)}">` +
    `<i style="transform: rotate(${Math.round(turn)}deg)">⬆</i></span>`;
}
const compass = (b) => ["north", "north-east", "east", "south-east", "south", "south-west",
  "west", "north-west"][Math.round(b / 45) % 8];

// The line ahead on the map: of the departure under the mouse, else the one you wait for,
// else your ride's (from where you are).
function renderAhead(s) {
  let want = null;
  let from = null;
  const deps = s.stop ? s.stop.departures : [];
  const hovered = hoverLine
    ? deps.find((d) => lineKey(d) === hoverLine)
    : deps.find((d) => String(d.trip) === selectedTrip);
  const waited = deps.find((d) => d.waiting);
  const dep = hovered || waited;
  if (dep) want = { key: lineKey(dep), mode: dep.mode };
  else if (s.ride && s.ride.bearing != null) {
    want = { key: lineKey(s.ride), mode: s.ride.mode };
    from = s.player.pos;
  }
  const id = want ? `${district}:${want.key}` : null;
  if (!id) {
    if (aheadShown !== null) map.getSource("ahead").setData(fc([]));
    aheadShown = null;
    return;
  }
  const path = aheadPaths.get(id);
  if (path === undefined) {
    aheadPaths.set(id, null); // asked for
    const [pattern, pos] = want.key.split(":");
    fetch(`api/ahead/${district}/${pattern}/${pos}`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((body) => aheadPaths.set(id, body.path))
      .catch(() => setTimeout(() => aheadPaths.delete(id), 2000));   // ask again later
    return;
  }
  if (!path || path.length < 2) return;
  const shown = `${id}|${from ? from.join(",") : ""}`;
  if (shown === aheadShown) return;
  aheadShown = shown;
  const coords = (from ? [from, ...path] : path).map(lngLat);
  map.getSource("ahead").setData(fc([feature({ type: "LineString", coordinates: coords },
    { color: MODE_COLORS[want.mode] || "#888" })]));
}

// Danger: a heartbeat that quickens and a red screen edge as a Bounty Hunter closes in (the
// Dodger); a blip on every report (the Bounty Hunters). Also the whoosh of a sprint.
function renderDanger(s) {
  const running = s.status === "running" && s.player.state !== "caught";
  const near = s.nearest_hunter_m;
  const red = world.see_radius_m * 1.5;
  let level = 0;
  if (running && s.role === "dodger" && near !== null && near <= red) level = 1 - near / red;
  $("vignette").style.opacity = level ? String(0.35 + 0.65 * level) : "0";
  if (level) {
    const now = performance.now();
    if (now >= nextBeat) {
      play("heartbeat");
      nextBeat = now + 1100 - 650 * level;
      const v = $("vignette");
      v.classList.remove("beat");
      void v.offsetWidth;
      v.classList.add("beat");
    }
  }
  if (s.role === "hunter" && running && lastPingS !== null && s.next_ping_s > lastPingS + 5) {
    play("ping");
  }
  lastPingS = s.next_ping_s;
  if (s.player.sprinting && lastState !== "sprint") play("sprint");
  lastState = s.player.sprinting ? "sprint" : s.player.state;
  const st = $("stamina");
  st.hidden = !running || s.player.state !== "walk" ||
    (s.player.stamina >= 1 && !s.player.sprinting);
  $("stamina-bar").style.width = `${Math.round(s.player.stamina * 100)}%`;
  st.classList.toggle("low", s.player.stamina < 0.25);
  touch?.stamina(s.player.stamina, s.player.sprinting, !st.hidden);
}

function shake() {
  const el = $("map");
  el.classList.remove("shake");
  void el.offsetWidth;
  el.classList.add("shake");
}

// In jail: a big countdown if it's you, and who is locked in (and for how long) for the rest.
function renderJailBanner(s) {
  const el = $("jail-banner");
  const running = s.status === "running";
  if (running && s.jailed && s.held_s !== null) {
    el.className = "me";
    el.innerHTML = '<div class="title">🚔 IN JAIL</div>' +
      `<div class="clock">${mmss(s.held_s / world.time_scale)}</div>` +
      `<div class="where">${esc(s.jail.name)} · the Bounty Hunters know you're here. ` +
      "Run when the door opens!</div>";
    el.hidden = false;
    return;
  }
  const inmates = running ? (s.jail.inmates || []) : [];
  if (!inmates.length) { el.hidden = true; return; }
  el.className = "";
  el.innerHTML = inmates.map((m) => `🚔 ${esc(m.name)} is in jail at ${esc(s.jail.name)} · ` +
    `door opens in <b>${mmss(m.open_s / world.time_scale)}</b>`).join("<br>");
  el.hidden = false;
}

function toast(kind, text) {
  const el = document.createElement("div");
  el.className = `toast ${kind}`;
  el.textContent = text;
  $("feed").prepend(el);
  // A short stack that fades quickly (feed.js): the toasts cover the map.
  const rules = feedRules(document.body.classList.contains("touch"));
  setTimeout(() => el.remove(), rules.ms);
  for (let n = trimFeed($("feed").children.length, rules.max); n > 0; n--) {
    $("feed").lastChild.remove();
  }
}

function burst(kind, text = null, ms = 1600) {
  $("burst-text").textContent = text ?? (kind === "good" ? "Ticket OK! 🎫" : "KONTROLL! 🚨");
  $("burst").className = kind;
  $("burst").hidden = false;
  clearTimeout(burstTimer);
  burstTimer = setTimeout(() => { $("burst").hidden = true; }, ms);
}

function showResult(s, m) {
  shownRound = m.round;
  const score = `You ${m.score.you} : ${m.score.them} ${m.names.them}`;
  const roundWon = s.won;
  const last = m.history[m.history.length - 1];
  const points = last ? ` This round: ${last.you}:${last.them}.` : "";
  let text = (s.message ||
    (s.runners.total > 1
      ? `${s.runners.total - s.runners.caught} of ${s.runners.total} Dodgers got away.`
      : s.role === "dodger"
        ? `You gave the Bounty Hunters the slip with ${s.stats.money} Ft left in your pocket.`
        : "The Dodger got away.")) + points;
  const host = s.room ? s.room.host : true;
  if (inTutorial(s)) {
    // The tutorial has no match winner: the overlay comes from the round result.
    const won = s.won === true || s.status === "tagged";
    $("result-emoji").textContent = won ? "🎉" : "🚨";
    $("result-title").textContent = "Tutorial done!";
    $("result-text").textContent = won
      ? "You tagged the spot. Now try a real match against bots."
      : "Not this time. Play a real match to try again.";
    $("again").textContent = "Play a real match";
    $("again").disabled = false;
    $("again").dataset.action = "tutorial";
    $("to-menu").hidden = false;
    $("result-stats").textContent = "";
    $("result-bank").hidden = true;
    $("history").innerHTML = "";
    $("recap").hidden = true;
    $("recap-line").hidden = true;
    $("overlay").hidden = false;
    return;
  }
  if (m.winner) {
    const won = m.winner === "you";
    $("result-emoji").textContent = won ? "🏆" : "💀";
    $("result-title").textContent = won ? "Match won!" : "Match lost!";
    $("result-text").textContent = `${text} Final score: ${score}.`;
    $("again").textContent = host ? label("Back to the lobby (R)", "Back to the lobby") : "Waiting for the host…";
    $("again").disabled = !host;
    $("again").dataset.action = "restart";
    $("to-menu").hidden = false;
  } else {
    $("result-emoji").textContent = roundWon ? "🎉" : roundWon === null ? "🤝" : "🚨";
    $("result-title").textContent =
      roundWon ? "Round won!" : roundWon === null ? "Round drawn" : "Round lost!";
    if (m.next_role && m.next_role !== s.role) {
      const why = m.round === Math.floor(m.regulation / 2) ? "Halftime! "
        : m.round === m.regulation ? "Overtime: win by two! " : "";
      text += ` ${why}You switch sides: next round you are the ${ROLE_LABEL[m.next_role]}.`;
    }
    $("result-text").textContent = `${text} ${score}.`;
    $("again").textContent = host ? label("Next round now (Enter)", "Next round now") : "Next round soon…";
    $("again").disabled = !host;
    $("again").dataset.action = "next";
    $("to-menu").hidden = true;
  }
  $("result-stats").textContent = s.role === "dodger"
    ? `${s.clock} · ${s.stats.rides} rides · ${s.stats.tickets_bought} tickets · ` +
      `${s.stats.fines} fines · walked ${s.stats.walked_m} m`
    : `${s.clock} · ${s.stats.rides} rides · walked ${s.stats.walked_m} m`;
  const bank = bankText(m.money);
  $("result-bank").textContent = bank;
  $("result-bank").hidden = !bank;
  $("history").innerHTML = m.history
    .map((r) => `<span class="dot ${r.won ? "won" : r.you === r.them ? "" : "lost"}" ` +
      `title="${ROLE_LABEL[r.role]} · ${r.you}:${r.them}">` +
      `${r.role === "dodger" ? "🏃" : "🤠"}</span>`)
    .join("");
  drawRecap(s);
  $("overlay").hidden = false;
}

// The round-end recap (Tags only): trails, spots and tag marks on the minimap base.
let lastRecap = null;   // { round, recap } from the "recap" event, kept for the result card

function drawRecap(s) {
  const canvas = $("recap");
  const line = $("recap-line");
  const data = lastRecap && match && lastRecap.round === match.round ? lastRecap.recap : null;
  const show = !!data && s.mode === "tags" && !!s.tags && !!world;
  canvas.hidden = line.hidden = !show;
  if (!show) return;
  const d = window.devicePixelRatio || 1;
  const size = 220 * d;
  canvas.width = canvas.height = size;
  const c = canvas.getContext("2d");
  const layers = recapLayers(data, s.role, playerName() || "You");
  // Fit the view to what happened (tracks, spots, marks), not to the whole district.
  const fit = fitProjection(recapPoints(layers), size, 24 * d,
    Math.cos((world.center[0] * Math.PI) / 180));
  const project = fit.project;
  const path = (pts) => {
    c.beginPath();
    pts.forEach((p, i) => {
      const [x, y] = project(p);
      if (i) c.lineTo(x, y); else c.moveTo(x, y);
    });
  };
  c.fillStyle = "#fffaf0";
  c.fillRect(0, 0, size, size);
  c.lineCap = c.lineJoin = "round";
  // The transit lines, faint, for orientation.
  c.globalAlpha = 0.3;
  c.lineWidth = 2 * d;
  for (const ln of world.lines) {
    path(ln.path);
    c.strokeStyle = MODE_COLORS[ln.mode] || "#888";
    c.stroke();
  }
  c.globalAlpha = 1;
  // Trails with a white casing so they read on top of the lines.
  for (const t of layers.tracks) {
    path(t.points);
    c.lineWidth = (t.width + 3) * d;
    c.strokeStyle = "#fff";
    c.globalAlpha = 0.9;
    c.stroke();
    path(t.points);
    c.lineWidth = t.width * d;
    c.strokeStyle = t.color;
    c.globalAlpha = t.mine ? 1 : 0.85;
    c.stroke();
  }
  c.globalAlpha = 1;
  c.textAlign = "center";
  c.textBaseline = "middle";
  for (const sp of layers.spots) {
    const [x, y] = project(sp.pos);
    c.beginPath();
    c.arc(x, y, 8 * d, 0, 2 * Math.PI);
    c.fillStyle = sp.state === "dry" ? "#8ce99a" : "#fff";
    c.fill();
    c.lineWidth = 2 * d;
    c.strokeStyle = INK;
    c.stroke();
    c.font = `700 ${10 * d}px Fredoka, sans-serif`;
    c.fillStyle = INK;
    c.fillText(sp.letter, x, y + 0.5 * d);
  }
  c.font = `${14 * d}px sans-serif`;
  for (const m of layers.marks) {
    const [x, y] = project(m.pos);
    c.fillText(m.icon, x, y - 11 * d);
  }
  // Legend: you (thick), then the other trails by team.
  const mine = layers.tracks.find((t) => t.mine);
  const items = [
    ...(mine ? [{ label: "You", color: mine.color, width: mine.width }] : []),
    ...(layers.tracks.some((t) => !t.mine && t.team === "dodger")
      ? [{ label: "Dodgers", color: DODGER_COLOR, width: 2.5 }] : []),
    ...(layers.tracks.some((t) => !t.mine && t.team === "hunter")
      ? [{ label: "Hunters", color: HUNTER_COLOR, width: 2.5 }] : []),
  ];
  c.font = `600 ${10 * d}px Fredoka, sans-serif`;
  c.textAlign = "left";
  let lx = 8 * d;
  const ly = size - 10 * d;
  for (const it of items) {
    c.beginPath();
    c.moveTo(lx, ly);
    c.lineTo(lx + 14 * d, ly);
    c.lineWidth = it.width * d;
    c.strokeStyle = it.color;
    c.stroke();
    c.fillStyle = INK;
    c.fillText(it.label, lx + 18 * d, ly + 0.5 * d);
    lx += 18 * d + c.measureText(it.label).width + 10 * d;
  }
  line.textContent = recapLine(data);
}

function nextRound() {
  if (tutorialRoom) leaveTutorialForMatch();
  else if (match && match.winner) restart();
  else send({ type: "next" });
}

function restart() {
  flownRound = null;
  lastRecap = null;
  setFollow(true);
  send({ type: "restart" });
}

// --- input ------------------------------------------------------------------------------

function sendKeys() {
  send({ type: "keys", ...keys, bearing: map ? map.getBearing() : 0 });
}

window.addEventListener("keydown", (ev) => {
  unlock();
  endFlyOver();
  if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
  if (ev.target instanceof HTMLInputElement) return; // typing a name or a code
  if (!$("menu").hidden || !$("lobby").hidden) return;
  const dir = KEYMAP[ev.code];
  if (dir) {
    ev.preventDefault();
    if (!keys[dir]) { keys[dir] = true; sendKeys(); }
    return;
  }
  if (ev.repeat) return;
  if (ev.code === "KeyM") { toast("info", toggleMute() ? "🔇 Sound off (M)" : "🔊 Sound on (M)"); return; }
  if (ev.code === "Escape") {
    leaveMatch();
    return;
  }
  if (ev.code === "Enter" || ev.code === "NumpadEnter") { ev.preventDefault(); nextRound(); }
  else if (ev.code === "Space" && tagsMode) {
    ev.preventDefault();
    spaceHeld = true;
    pressAction();
  }
  else if (ev.code === "KeyE" || ev.code === "Space") {
    ev.preventDefault(); send({ type: "use" });
  }
  else if (/^Digit[1-6]$/.test(ev.code)) {
    // Send the trip on screen: by the time this arrives, the list may have moved on.
    const index = Number(ev.code.slice(5)) - 1;
    send({ type: "wait", index, trip: shownDepartures[index]?.trip });
  }
  else if (ev.code === "KeyT") send({ type: "ticket" });
  else if (ev.code === "KeyC") send({ type: "coffee" });
  else if (ev.code === "KeyQ" && tagsMode) setHold(true);
  else if (ev.code === "KeyF") setFollow(true);
  else if (ev.code === "KeyN" && map) { map.setBearing(0); sendKeys(); }
  else if (ev.code === "Equal" || ev.code === "NumpadAdd") zoomBy(1);
  else if (ev.code === "Minus" || ev.code === "NumpadSubtract") zoomBy(-1);
  else if (ev.code === "KeyR") restart();
});

window.addEventListener("pointerdown", () => { unlock(); endFlyOver(); }, true);

window.addEventListener("keyup", (ev) => {
  const dir = KEYMAP[ev.code];
  if (dir && keys[dir]) { keys[dir] = false; sendKeys(); }
  if (ev.code === "KeyQ") setHold(false);
  if (ev.code === "Space" && spaceHeld) { spaceHeld = false; setHold(false); }
});

window.addEventListener("blur", () => {
  for (const k of Object.keys(keys)) keys[k] = false;
  sendKeys();
  actionPointer = null;
  spaceHeld = false;
  setHold(false);
});

// The stop panel is redrawn every snapshot, so a click (down and up on one element) can miss.
$("stop").addEventListener("pointerdown", (ev) => {
  if (ev.target.closest("#buy")) send({ type: "ticket" });
  if (ev.target.closest("#coffee")) send({ type: "coffee" });
  if (ev.target.closest("#take-parcel")) send({ type: "use" });
});
// Hovering a departure draws where it goes.
// Not on touch: a tap makes the browser fake mouse events, and the rows redrawn under the
// finger fire more of them. Taps are handled by touch.js there.
$("stop").addEventListener("mouseover", (ev) => {
  if (document.body.classList.contains("touch")) { hoverLine = null; return; }
  hoverLine = ev.target.closest(".dep")?.dataset.line ?? null;
});
$("stop").addEventListener("mouseleave", () => { hoverLine = null; });
$("again").addEventListener("click", () => {
  if ($("again").dataset.action === "tutorial") leaveTutorialForMatch();
  else if ($("again").dataset.action === "restart") restart();
  else nextRound();
});
$("follow").addEventListener("click", () => setFollow(true));
$("to-menu").addEventListener("click", () => quitToMenu());
$("ride-toggle").addEventListener("click", () => send({ type: "use" }));
try { $("player-name").value = localStorage.getItem("fare-dodger-name") || ""; } catch { /* */ }
// Match length (best of 3 or 6), remembered like the name.
let rounds = 3;
try { rounds = Number(localStorage.getItem("fare-dodger-rounds")) || 3; } catch { /* */ }
function pickRounds(n) {
  rounds = n;
  for (const b of document.querySelectorAll("#match-length [data-rounds]")) {
    b.classList.toggle("chosen", Number(b.dataset.rounds) === n);
  }
  try { localStorage.setItem("fare-dodger-rounds", String(n)); } catch { /* */ }
}
for (const button of document.querySelectorAll("#match-length [data-rounds]")) {
  button.addEventListener("click", () => pickRounds(Number(button.dataset.rounds)));
}
pickRounds(rounds);
// Mode (Tags or Classic): remembered, sent as `mode` in create and solo.
const MODE_KEY = "fare-dodger-mode";
let gameMode = "tags";
try { gameMode = normalizeMode(localStorage.getItem(MODE_KEY)); } catch { /* */ }
function pickMode(m) {
  gameMode = normalizeMode(m);
  for (const b of document.querySelectorAll("#mode-row [data-mode]")) {
    b.classList.toggle("chosen", b.dataset.mode === gameMode);
  }
  try { localStorage.setItem(MODE_KEY, gameMode); } catch { /* */ }
  $("play-tutorial").hidden = gameMode !== "tags";
  // How to play: the cards and the short list for Tags, the long list for Classic.
  $("how-tags").hidden = gameMode !== "tags";
  $("how-tags-list").hidden = gameMode !== "tags";
  $("how-classic-list").hidden = gameMode === "tags";
}
for (const button of document.querySelectorAll("#mode-row [data-mode]")) {
  button.addEventListener("click", () => pickMode(button.dataset.mode));
}
pickMode(gameMode);
// Detail (low or high): remembered; switching reloads the page, as the map is made once.
for (const b of document.querySelectorAll("#detail [data-detail]")) {
  b.classList.toggle("chosen", b.dataset.detail === detail);
  b.addEventListener("click", () => {
    if (b.dataset.detail === detail) return;
    playerName();   // keeps the typed name over the reload
    const url = new URL(location.href);
    url.searchParams.delete("detail");
    try { localStorage.setItem(DETAIL_KEY, b.dataset.detail); } catch {
      url.searchParams.set("detail", b.dataset.detail);   // storage is off: say it in the URL
    }
    location.href = url.href;
  });
}

// ?fps=1: a small frame-rate readout (median over the last second), for tuning on a phone.
if (new URLSearchParams(location.search).get("fps") === "1") {
  const el = $("fps");
  el.hidden = false;
  const stamps = [];
  let shown = 0;
  const tick = (now) => {
    requestAnimationFrame(tick);
    stamps.push(now);
    while (stamps.length > 1 && now - stamps[0] > 1000) stamps.shift();
    if (now - shown < 500 || stamps.length < 3) return;
    shown = now;
    const gaps = stamps.slice(1).map((t, i) => t - stamps[i]).sort((a, b) => a - b);
    const fps = 1000 / gaps[Math.floor(gaps.length / 2)];
    const counts = town ? ` · ${town.treeCount} trees · ${town.houseCount} houses` : "";
    el.textContent = `${fps.toFixed(0)} fps · ${detail}${counts}`;
  };
  requestAnimationFrame(tick);
}
// --- Tags: the guided first round (3.7) ---------------------------------------------------

const tutorialStore = (() => { try { return localStorage; } catch { return null; } })();
let tutorialSeen = false;   // done in memory, for when storage is off (once per page load)
const isTutorialDone = () => tutorialSeen || tutorialDone(tutorialStore);
function finishTutorial() {
  tutorialSeen = true;
  markTutorialDone(tutorialStore);
}
const startTutorial = () =>
  openGame({ type: "solo", mode: "tags", tutorial: true, name: playerName() });
const startNormalSolo = () =>
  openGame({ type: "solo", rounds, mode: gameMode, name: playerName() });

// Leaves the tutorial room and opens a normal Tags solo (Skip, "Play a real match").
async function leaveTutorialForMatch() {
  finishTutorial();
  quitToMenu();
  await startNormalSolo();
}

const inTutorial = (s) => !!s?.room?.tutorial;
let coachKey = "";
function renderCoach(s) {
  const el = $("coach");
  const tutorial = inTutorial(s) && s.mode === "tags" && !!s.tags;
  const over = !!s.status && s.status !== "running";
  // The round ends the tutorial, whatever the result (the match winner stays null). The
  // result overlay takes over from the prompt.
  if (tutorial && over) finishTutorial();
  const on = tutorial && !over;
  el.hidden = !on;
  document.body.classList.toggle("coaching", on);
  if (!on) { coachKey = ""; return; }
  const text = coachStep(s, currentAction, document.body.classList.contains("touch"), !!cinematic);
  $("coach-text").hidden = !text;
  if (text !== coachKey) {
    coachKey = text;
    $("coach-text").textContent = text;
  }
}

$("coach-skip").addEventListener("click", () => { leaveTutorialForMatch(); });
$("play-tutorial").addEventListener("click", startTutorial);
$("play-solo").addEventListener("click", () => {
  if (gameMode === "tags" && !isTutorialDone()) startTutorial();
  else startNormalSolo();
});
for (const button of document.querySelectorAll("#menu [data-size]")) {
  button.addEventListener("click", () =>
    openGame({ type: "create", size: Number(button.dataset.size), rounds, mode: gameMode,
      name: playerName() }));
}
$("join").addEventListener("click", () => {
  const code = $("join-code").value.trim().toUpperCase();
  if (code.length !== 4) { menuError("Type the 4-letter code of the game."); return; }
  openGame({ type: "join", code, name: playerName() });
});
$("join-code").addEventListener("keydown", (ev) => { if (ev.key === "Enter") $("join").click(); });
$("switch-team").addEventListener("click", () => send({ type: "team" }));
$("start-game").addEventListener("click", () => send({ type: "start" }));
$("leave-lobby").addEventListener("click", () => quitToMenu());
$("play-here").addEventListener("click", () => {
  const session = loadSession();
  $("replaced").hidden = true;
  if (!session) { goToMenu(); return; }
  connect({ type: "resume", code: session.code, token: session.token, solo: session.solo });
});
// The other tab holds the seat: leave it alone (no `leave`), just forget it here.
$("replaced-menu").addEventListener("click", () => {
  $("replaced").hidden = true;
  goToMenu();
});
$("rejoin").addEventListener("click", () => {
  const session = loadSession();
  if (!session) { showRejoin(); return; }
  menuError("");
  shownRound = null;
  match = null;
  connect({ type: "resume", code: session.code, token: session.token, solo: session.solo });
});

// --- round timer and countdown ------------------------------------------------------------

function renderTimer(s, m) {
  $("topbar").hidden = false;
  const real = s.remaining_s / world.time_scale;
  $("round-timer").textContent = mmss(real);
  $("round-timer").parentElement.classList.toggle("low", real <= 30 && s.status === "running");
  const free = s.runners.total > 1
    ? ` · ${s.runners.total - s.runners.caught}/${s.runners.total} free` : "";
  $("round-label").textContent = roundLabel(m, inTutorial(s), true) + free;
}

function renderCountdown(s, m) {
  const left = s.freeze_s || 0;
  // The plan class goes first: the early return below must not leave a stale banner style.
  $("countdown").classList.toggle("plan", s.mode === "tags");
  $("countdown").hidden = left <= 0;
  if (left <= 0) return;
  const n = String(Math.ceil(left));
  const el = $("countdown-number");
  if (el.textContent !== n) {
    el.textContent = n;
    el.style.animation = "none";
    void el.offsetWidth; // restart the pop
    el.style.animation = "";
  }
  // Tags: a small top banner (the map stays visible to plan on); classic: the full overlay.
  const what = $("countdown-what");
  if (s.mode === "tags") {
    const b = startBanner(m.role, s.tags, m.round);
    const key = `${b.title}|${b.line}|${b.round}|${m.role}|${inTutorial(s)}`;
    if (what.dataset.key !== key) {
      what.dataset.key = key;
      what.innerHTML = `<small>${esc(planKicker(inTutorial(s), b.round, ROLE_LABEL[m.role],
        world.name))}</small><b>${esc(b.title)}</b><span>${esc(b.line)}</span>`;
    }
  } else {
    delete what.dataset.key;
    what.textContent = `Round ${m.round} · you are the ${ROLE_LABEL[m.role]} · ${world.name}`;
  }
}

// --- Tags: objective tracker (#tracker in the top bar) --------------------------------------

const RING_COLOR = { tag: "#e0a800", wet: "#1f78d1" };
let trackerKey = "";

function renderTracker(s) {
  const el = $("tracker");
  el.hidden = !s;
  document.body.classList.toggle("has-tracker", !!s);
  if (!s) { trackerKey = ""; return; }
  const m = trackerModel(s.tags, s.runners, s.role);
  const spots = $("tr-spots");
  const key = m.spots.map((c) => c.letter).join("");
  if (key !== trackerKey) {   // one chip per spot, built once per round
    trackerKey = key;
    spots.innerHTML = m.spots.map(() => '<span class="tr-chip"><b></b><i></i></span>').join("");
  }
  m.spots.forEach((c, i) => {
    const chip = spots.children[i];
    chip.className = `tr-chip ${c.state}${c.pulse ? " pulse" : ""}`;
    chip.title = c.title;
    chip.style.setProperty("--p", c.ring == null ? "0" : String(Math.round(c.ring * 100)));
    chip.style.setProperty("--ringc", c.ringKind ? RING_COLOR[c.ringKind] : "var(--ink)");
    chip.classList.toggle("ringed", c.ring != null);
    const fill = spotStyle(s.tags.spots[i]);
    chip.style.setProperty("--fill", fill.fill);
    chip.style.setProperty("--edge", fill.ring);
    // Open and tagging chips show the letter, wet ones the drop and seconds, dry a check.
    const main = c.state === "open" || c.state === "tagging" || c.state === "scrubbed"
      ? c.letter : c.icon;
    chip.firstChild.textContent = main;
    chip.lastChild.textContent = main === c.letter ? "" : c.letter;
  });
  const { free, caught } = m.dodgers;
  $("tr-dodgers").innerHTML =
    `<span class="full">${"🏃".repeat(free)}<span class="gone">${"🏃".repeat(caught)}</span></span>` +
    `<span class="short">🏃${free}/${free + caught}</span>`;
  $("tr-goal").textContent = m.goal;
  $("tr-hunters").innerHTML = `<span class="full">🤠 ×${m.hunters}</span>` +
    `<span class="short">🤠${m.hunters}</span>`;
}

// --- Tags: alert banners (#alert) -------------------------------------------------------------

let alertNow = null;       // the alert on screen
let alertQueue = [];       // lower priority ones waiting
let alertTimer = null;

function drawAlert() {
  const el = $("alert");
  el.hidden = !alertNow;
  if (!alertNow) return;
  el.textContent = alertNow.text;
  el.className = alertNow.tone;
  void el.offsetWidth;   // restart the pop animation for a replacing alert
  el.classList.add("pop");
  const bar = ($("tracker").hidden ? $("topbar") : $("tracker")).getBoundingClientRect();
  // The phone HUD strip sits under the tracker: clear it too, when it is in the banner's way
  // (landscape keeps it in a column on the left).
  const h = $("hud").hidden ? null : $("hud").getBoundingClientRect();
  const a = el.getBoundingClientRect();
  const hud = h && h.left < a.right && h.right > a.left ? h.bottom : null;
  el.style.top = `${alertTop({ touch: document.body.classList.contains("touch"),
    barBottom: bar.bottom, hudBottom: hud })}px`;
}

function alertEnded() {
  ({ current: alertNow, queue: alertQueue } = nextAlert(alertQueue));
  drawAlert();
  if (alertNow) alertTimer = setTimeout(alertEnded, ALERT_MS);
}

// Shows (or queues) an alert. Returns true when the event has one, so that its own sound
// is played here and nowhere else.
function showAlert(a) {
  if (!a) return false;
  ({ current: alertNow, queue: alertQueue } = pickAlert(alertNow, alertQueue, a));
  if (alertNow === a) {
    drawAlert();
    clearTimeout(alertTimer);
    alertTimer = setTimeout(alertEnded, ALERT_MS);
    if (a.sound) play(a.sound);
  }
  return true;
}

function clearAlerts() {
  clearTimeout(alertTimer);
  alertNow = null;
  alertQueue = [];
  $("alert").hidden = true;
}

// --- Tags: the context action button (#action-btn) ---------------------------------------------

let currentAction = null;   // bestAction() of the last snapshot, or null
let actionPointer = null;   // the pointer holding the button
let spaceHeld = false;      // Space is down in Tags

function renderAction(s) {
  const btn = $("action-btn");
  const on = s.mode === "tags" && !!s.tags;
  const a = on ? bestAction(s, { holding, touch: document.body.classList.contains("touch"),
    ticketPrice: world.ticket_price_ft }) : null;
  currentAction = a;
  btn.hidden = !a;
  if (!a) return;
  btn.className = `${a.kind}${a.hold ? " hold" : ""}${holding && a.hold ? " held" : ""}`;
  $("action-title").textContent = a.label;
  $("action-detail").textContent = a.detail;
  $("action-detail").hidden = !a.detail;
  const here = s.tags.here;
  btn.style.setProperty("--p", String(a.hold && here ? Math.round((here.progress ?? 0) * 100) : 0));
}

// Press: a hold starts, anything else is sent once.
function pressAction() {
  const a = currentAction;
  if (!a) return;
  if (a.hold) setHold(true);
  else if (a.msg) send(a.msg);
}

let heldByPointer = false;   // this pointer started a hold, so its click is not a press
{
  const btn = $("action-btn");
  btn.addEventListener("pointerdown", (ev) => {
    ev.preventDefault();   // no focus: Space would click the button a second time
    unlock();
    heldByPointer = false;
    const a = currentAction;
    if (!a || !a.hold || actionPointer !== null) return;
    heldByPointer = true;
    actionPointer = ev.pointerId;
    btn.setPointerCapture(ev.pointerId);
    pressAction();
  });
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
    btn.addEventListener(type, (ev) => {
      if (ev.pointerId !== actionPointer) return;
      actionPointer = null;
      setHold(false);
    });
  }
  btn.addEventListener("click", () => {
    // The click after a hold ends must not press whatever one-shot action came next.
    if (heldByPointer) { heldByPointer = false; return; }
    if (currentAction && !currentAction.hold) pressAction();
  });
  btn.addEventListener("contextmenu", (ev) => ev.preventDefault());
}

// --- get on / get off switch (blue: riding or getting on, red: getting off) ----------------

function renderToggle(s) {
  const el = $("ride-toggle");
  if (s.mode === "tags" && s.tags) { el.hidden = true; return; }   // #action-btn does this
  let state = null;
  let title = "";
  let detail = "";
  if (s.ride) {
    const r = s.ride;
    if (r.fined) {
      state = "off-req locked"; title = "GETTING OFF";
      detail = `Inspectors: off at ${r.alight_at}`;
    } else if (r.alight_at) {
      state = "off-req"; title = "GETTING OFF"; detail = `at ${r.alight_at} · tap to stay on`;
    } else {
      state = "on"; title = "ON BOARD"; detail = `${r.route} → ${r.headsign} · tap to get off`;
    }
  } else if (s.waiting) {
    state = "on"; title = "GETTING ON";
    detail = `${s.waiting.route} in ${mmss(s.waiting.in_s / world.time_scale)} · tap to cancel`;
  } else if (s.stop && s.stop.departures.length && s.player.state === "walk") {
    state = ""; title = "GET ON";
    const d = s.stop.departures[0];
    detail = label(`${d.route} → ${d.headsign} · tap or E`,
      `${d.route} → ${d.headsign} · tap`);
  }
  el.hidden = state === null || s.status !== "running";
  if (el.hidden) return;
  el.className = state;
  $("ride-title").textContent = title;
  $("ride-detail").textContent = detail;
}

// --- minimap: the district, you, and for Bounty Hunters the reports and the team ----------

const mini = { canvas: null, ctx: null, base: null, district: -1, project: null, dpr: 1 };

function setupMinimap() {
  mini.canvas = $("minimap");
  mini.dpr = window.devicePixelRatio || 1;
  mini.canvas.width = 220 * mini.dpr;
  mini.canvas.height = 220 * mini.dpr;
  mini.ctx = mini.canvas.getContext("2d");
}

function minimapPath(c, points) {
  c.beginPath();
  points.forEach((p, i) => {
    const [x, y] = mini.project(p);
    if (i) c.lineTo(x, y); else c.moveTo(x, y);
  });
}

// The district's outline as [lat, lon] points: its polygon, or its circle (most districts).
function areaRing(area) {
  if (area.kind === "polygon") return area.vertices;
  const dLat = area.radius_m / 111320;
  const dLon = dLat / Math.cos((area.center_lat * Math.PI) / 180);
  return Array.from({ length: 64 }, (_, i) => {
    const a = (i / 64) * 2 * Math.PI;
    return [area.center_lat + dLat * Math.sin(a), area.center_lon + dLon * Math.cos(a)];
  });
}

function minimapBase() {
  // The district outline, lines, stations and cafés, drawn once per district. Sized to the
  // whole district: before, circle districts were sized to their stations only, so you
  // could walk off the minimap's edge.
  const size = 220 * mini.dpr;
  const pad = 14 * mini.dpr;
  const ring = areaRing(world.area);
  const kx = Math.cos((world.center[0] * Math.PI) / 180);
  const xs = ring.map(([, lon]) => lon * kx);
  const ys = ring.map(([lat]) => lat);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const scale = (size - 2 * pad) / Math.max(x1 - x0, y1 - y0);
  const ox = (size - (x1 - x0) * scale) / 2;
  const oy = (size - (y1 - y0) * scale) / 2;
  mini.project = ([lat, lon]) => [ox + (lon * kx - x0) * scale, oy + (y1 - lat) * scale];
  mini.perMetre = scale / 111320;

  const base = document.createElement("canvas");
  base.width = base.height = size;
  const c = base.getContext("2d");
  c.fillStyle = "#e9dcc0";
  c.fillRect(0, 0, size, size);
  minimapPath(c, ring);
  c.closePath();
  c.fillStyle = "#fffaf0";
  c.fill();
  c.lineWidth = 2 * mini.dpr;
  c.setLineDash([6 * mini.dpr, 4 * mini.dpr]);
  c.strokeStyle = INK;
  c.stroke();
  c.setLineDash([]);
  c.lineCap = c.lineJoin = "round";
  c.globalAlpha = 0.7;
  c.lineWidth = 2.2 * mini.dpr;
  for (const line of world.lines) {
    minimapPath(c, line.path);
    c.strokeStyle = MODE_COLORS[line.mode] || "#888";
    c.setLineDash(line.underground ? [3 * mini.dpr, 3 * mini.dpr] : []);
    c.stroke();
  }
  c.setLineDash([]);
  c.globalAlpha = 1;
  for (const st of world.stations) {
    const [x, y] = mini.project(st.pos);
    c.beginPath();
    c.arc(x, y, 2.2 * mini.dpr, 0, 2 * Math.PI);
    c.fillStyle = "#fff";
    c.fill();
    c.lineWidth = 1.2 * mini.dpr;
    c.strokeStyle = INK;
    c.stroke();
  }
  c.fillStyle = "#8b5a2b";
  for (const cafe of world.cafes || []) {
    const [x, y] = mini.project(cafe.pos);
    c.fillRect(x - 3 * mini.dpr, y - 3 * mini.dpr, 6 * mini.dpr, 6 * mini.dpr);
  }
  mini.base = base;
  mini.district = district;
}

function miniDot(c, pos, color, radius, ring = INK) {
  const [x, y] = mini.project(pos);
  c.beginPath();
  c.arc(x, y, radius * mini.dpr, 0, 2 * Math.PI);
  c.fillStyle = color;
  c.fill();
  c.lineWidth = 2 * mini.dpr;
  c.strokeStyle = ring;
  c.stroke();
}

function drawMinimap(s) {
  mini.canvas.hidden = false;
  if (mini.district !== district) minimapBase();
  const c = mini.ctx;
  c.drawImage(mini.base, 0, 0);
  if (s.jail) miniDot(c, s.jail.pos, s.jail.busy ? "#e03131" : "#1971c2", 4.5, "#fff");
  miniTags(c, s);
  if (s.role === "hunter") {
    for (const ping of s.pings || []) {
      // Where each Dodger was last reported: a circle that fades and grows with its age.
      const [x, y] = mini.project(ping.pos);
      const fresh = Math.max(0, 1 - ping.age_s / pingEvery(s, world));
      const r = Math.max(6 * mini.dpr, (60 + ping.age_s * 1.4) * mini.perMetre);
      c.beginPath();
      c.arc(x, y, r, 0, 2 * Math.PI);
      c.fillStyle = `rgba(224, 49, 49, ${0.12 + 0.2 * fresh})`;
      c.fill();
      c.lineWidth = 2 * mini.dpr;
      c.strokeStyle = `rgba(224, 49, 49, ${0.4 + 0.6 * fresh})`;
      c.stroke();
      c.font = `700 ${13 * mini.dpr}px Fredoka, sans-serif`;
      c.textAlign = "center";
      c.textBaseline = "middle";
      c.fillStyle = INK;
      c.fillText("?", x, y);
    }
    for (const h of s.hunters) miniDot(c, h.pos, "#ffa8a8", 4);
    for (const m of s.marks || []) miniDot(c, m.pos, "#fff", 4, "#7950f2");
    miniDot(c, s.player.pos, "#fa5252", 5.5, "#fff");
  } else {
    for (const pos of s.packages || []) miniDot(c, pos, "#ffd43b", 3.5);
    for (const m of s.marks || []) miniDot(c, m.pos, "#fff", 4, "#7950f2");
    if (s.delivery) miniDot(c, s.delivery.pos, "#2f9e44", 5, "#fff");
    // The Dodgers' map shows their own team, never the Bounty Hunters.
    for (const d of s.dodgers) miniDot(c, d.pos, d.caught ? "#adb5bd" : "#8ce99a", 4);
    miniDot(c, s.player.pos, "#40c057", 5.5, "#fff");
  }
}

// Tags spots as lettered dots (both roles), in the colour of their state.
function miniTags(c, s) {
  if (s.mode !== "tags" || !s.tags) return;
  const r = 8 * mini.dpr;
  // Spots can lie close together on the small map: push the dots apart so every letter reads.
  const placed = spreadPoints(
    s.tags.spots.map((spot) => { const [x, y] = mini.project(spot.pos); return { x, y }; }),
    2 * r + 2 * mini.dpr);
  s.tags.spots.forEach((spot, i) => {
    const st = spotStyle(spot);
    const { x, y } = placed[i];
    c.beginPath();
    c.arc(x, y, r, 0, 2 * Math.PI);
    c.fillStyle = st.fill;
    c.fill();
    c.lineWidth = 2.5 * mini.dpr;
    c.strokeStyle = st.ring;
    c.stroke();
    c.font = `700 ${11 * mini.dpr}px Fredoka, sans-serif`;
    c.textAlign = "center";
    c.textBaseline = "middle";
    c.fillStyle = spot.state === "dry" ? "#fff" : INK;
    c.fillText(spot.letter, x, y + 0.5 * mini.dpr);
  });
}

// --- arrow at the screen edge towards the latest report (Bounty Hunters) -------------------

function metresBetween([lat1, lon1], [lat2, lon2]) {
  const k = Math.cos((((lat1 + lat2) / 2) * Math.PI) / 180);
  return Math.hypot((lat2 - lat1) * 111320, (lon2 - lon1) * 111320 * k);
}

function fmtDist(m) {
  return m >= 1000 ? `${(m / 1000).toFixed(1)} km` : `${Math.round(m)} m`;
}

function renderPingArrow(s) {
  const show = s.role === "hunter" && s.ping && s.status === "running";
  edgeArrow($("ping-arrow"), $("ping-pointer"), $("ping-dist"), show ? s.ping.pos : null, s);
  const goal = s.delivery && s.status === "running" ? s.delivery.pos : null;
  edgeArrow($("goal-arrow"), $("goal-pointer"), $("goal-dist"), goal, s);
  // Tags: the nearest spot worth walking to (open for Dodgers, wet for hunters).
  renderSpotArrows(s);
}

// Zoomed in and tilted, a far point can lie beyond the horizon, where project() returns
// nonsense: projecting back and comparing tells whether it really is in view.
function inView(pos, margin = 0) {
  const box = map.getContainer().getBoundingClientRect();
  const p = map.project(lngLat(pos));
  if (p.x < margin || p.y < margin || p.x > box.width - margin || p.y > box.height - margin) {
    return false;
  }
  const back = map.unproject(p);
  return metresBetween([back.lat, back.lng], pos) < 25;
}

function showIfOnScreen(marker, pos) {
  marker.getElement().style.visibility = inView(pos) ? "" : "hidden";
}

const ARROW_HW = 44;   // half the size of an arrow with its label
const ARROW_HH = 36;

// The HUD parts that float over the map: arrows keep clear of them (container pixels).
function noGoRects(box) {
  const out = [];
  const els = [$("topbar"), $("tracker"), $("minimap"), document.querySelector(".mini-icon"),
    document.querySelector(".maplibregl-ctrl-attrib"), ...$("feed").children];
  for (const el of els) {
    if (!el || el.hidden) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 1 || r.height < 1) continue;
    out.push({ left: r.left - box.left, right: r.right - box.left, top: r.top - box.top,
      bottom: r.bottom - box.top });
  }
  return out;
}

// An arrow at the screen edge pointing at ``target`` (lat, lon) when it is off screen.
// `text` replaces the plain distance label (Tags: the spot letter and distance).
function edgeArrow(el, pointer, label, target, s, text = "") {
  if (!target) { el.hidden = true; return; }
  const box = map.getContainer().getBoundingClientRect();
  // The frame the arrow runs along: clear of the top bar and the bottom controls.
  // On touch the frame follows the measured overlays (the map padding).
  const pad = touch?.padding();
  const side = pad && document.body.classList.contains("tags") ? 64 : 34;   // room for the label
  let left = pad ? pad.left + side : 60;
  // Desktop Tags: up to four spot arrows, so keep them off the HUD panel on the left.
  if (!pad && document.body.classList.contains("tags") && !$("hud").hidden) {
    left = Math.max(left, $("hud").getBoundingClientRect().right - box.left + 34);
  }
  const right = box.width - (pad ? pad.right + side : 60);
  // Tags: the status line (and on a phone the toast row) sits under the top strip.
  const tagRows = document.body.classList.contains("tags") ? 44 : 0;
  let top = (pad ? pad.top + 34 : 110) + tagRows;
  // Desktop Tags: the tracker row makes the top bar tall; the arrow (with its label) hangs
  // 36 px around its anchor, so keep the anchor that far under the bar.
  if (!pad && tagRows && !$("tracker").hidden) {
    top = Math.max(top, $("tracker").getBoundingClientRect().bottom - box.top + 48);
  }
  // Desktop: whatever the top bar's height, the arrow's box stays under it.
  if (!pad && tagRows && !$("topbar").hidden) {
    top = Math.max(top, $("topbar").getBoundingClientRect().bottom - box.top + ARROW_HH + 4);
  }
  // Desktop Tags: the arrow's label hangs below its anchor, clear of the help panel.
  let bottom = box.height - (pad ? pad.bottom + 34 : tagRows ? 160 : 120);
  if (tagRows && matchMedia("(orientation: portrait)").matches) {
    // The padding is scaled down when the overlays are tall: keep the label above the sheet.
    const sheet = parseFloat(document.body.style.getPropertyValue("--sheet-top")) || 0;
    if (sheet > 0) bottom = Math.min(bottom, box.height - sheet - 48);
  }
  // On screen? Zoomed in and tilted, a far point can lie beyond the horizon, where
  // project() returns nonsense; projecting back and comparing catches that.
  // On screen means anywhere in the map, not only inside the arrow frame (a spot under the
  // top bar or near the edge is on screen).
  const p = map.project(lngLat(target));
  const back = map.unproject(p);
  const tagsUi = document.body.classList.contains("tags");   // Classic keeps its old frame
  const real = metresBetween([back.lat, back.lng], target) < 25;
  const onScreen = tagsUi
    ? inFrame(p, box.width, box.height, 6) && real
    : p.x > left && p.x < right && p.y > top && p.y < bottom && real;
  if (onScreen) { el.hidden = true; return; }
  // The direction from you to the target, turned with the map (not from the projection).
  const from = s.player.pos;
  const k = Math.cos((from[0] * Math.PI) / 180);
  const east = (target[1] - from[1]) * 111320 * k;
  const north = (target[0] - from[0]) * 111320;
  const b = (map.getBearing() * Math.PI) / 180;
  const sx = east * Math.cos(b) - north * Math.sin(b);
  const sy = -(east * Math.sin(b) + north * Math.cos(b)); // screen y grows downwards
  if (!sx && !sy) { el.hidden = true; return; }
  const me = map.project(lngLat(from));
  const cx = Math.min(right - 1, Math.max(left + 1, me.x));
  const cy = Math.min(bottom - 1, Math.max(top + 1, me.y));
  const tx = sx > 0 ? (right - cx) / sx : sx < 0 ? (left - cx) / sx : Infinity;
  const ty = sy > 0 ? (bottom - cy) / sy : sy < 0 ? (top - cy) / sy : Infinity;
  const t = Math.min(tx, ty);
  const edge = ty <= tx ? "h" : "v";   // which screen edge it sits on
  // Slide along the edge off the HUD parts that float over the map.
  const at = tagsUi ? avoidRects({ x: cx + sx * t, y: cy + sy * t }, edge, noGoRects(box),
    ARROW_HW, ARROW_HH, edge === "h" ? [left, right] : [top, bottom])
    : { x: cx + sx * t, y: cy + sy * t };
  el.style.left = `${at.x}px`;
  el.style.top = `${at.y}px`;
  el.dataset.edge = edge;
  pointer.style.transform = `rotate(${Math.atan2(sy, sx)}rad)`;
  label.textContent = text || fmtDist(metresBetween(from, target));
  el.hidden = false;
}

init();
