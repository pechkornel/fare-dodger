// Pure context action for the Tags button, with no browser imports, so Node can test it
// (tests/js/). `s` is the snapshot; see docs/plans/03-first-minute.md, 3.4.

import { modeWord } from "./route-core.js";

function mss(seconds) {
  const s = Math.max(0, Math.round(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function holdAction(here, holding) {
  const tag = here.action === "tag";
  const pct = Math.round(Math.max(0, Math.min(1, here.progress ?? 0)) * 100);
  const label = holding && pct > 0
    ? `${tag ? "Tagging" : "Scrubbing"} ${here.spot} ${pct}%`
    : `Hold to ${tag ? "tag" : "scrub"} ${here.spot}`;
  return { kind: tag ? "tag" : "scrub", label, detail: "", hold: true, msg: null };
}

function ticketAction(s, opts) {
  const w = s.wallet;
  if (s.tags?.route?.next?.kind === "walk") return null;
  if (s.role === "hunter" || !w || w.tickets > 0 || w.money < opts.ticketPrice) return null;
  return { kind: "ticket", label: "Buy ticket", detail: `${opts.ticketPrice} Ft`, hold: false,
    msg: { type: "ticket" } };
}

// Returns null or { kind, label, detail, hold, msg }. `opts`: { holding, touch, ticketPrice }.
// `kind` is tag, scrub, get_off, stay_on, cancel, ticket or board. `hold` is true for tag and
// scrub (press sends hold on, release hold off); otherwise `msg` is sent once.
export function bestAction(s, opts) {
  if (!s || s.mode !== "tags" || s.status !== "running") return null;
  const state = s.player?.state;
  if (state === "caught" || state === "held" || s.held_s != null) return null;
  const departures = s.stop?.departures ?? [];

  if (s.plan) return departures.length ? ticketAction(s, opts) : null;

  const here = s.tags?.here;
  if (here) return holdAction(here, !!opts.holding);

  const ride = s.ride;
  if (ride) {
    if (ride.fined) return null;
    if (ride.alight_at) {
      return { kind: "stay_on", label: "Stay on", detail: "", hold: false,
        msg: { type: "use" } };
    }
    const next = s.tags?.route?.next;
    const off = next && next.trip === ride.trip && next.off_at ? `at ${next.off_at}` : "";
    return { kind: "get_off", label: "Get off", detail: off, hold: false, msg: { type: "use" } };
  }

  if (s.waiting) {
    const dep = departures.find((d) => d.waiting);
    const name = dep ? `${modeWord(dep.mode)} ${dep.route}` : s.waiting.route;
    return { kind: "cancel", label: "Cancel", detail: `${name} in ${mss(s.waiting.in_s)}`,
      hold: false, msg: { type: "use" } };
  }

  if (!departures.length) return null;
  const ticket = ticketAction(s, opts);
  if (ticket) return ticket;
  const next = s.tags?.route?.next;
  // A walk-only route offers no boarding; a route with a ride offers only that trip.
  if (next?.kind === "walk") return null;
  let index = departures.findIndex((d) => d.trip === next?.trip);
  if (index < 0) {
    if (next?.trip != null) return null;
    index = 0;
  }
  const dep = departures[index];
  return {
    kind: "board",
    label: `Board ${modeWord(dep.mode)} ${dep.route}`,
    detail: `to ${dep.headsign} · ${mss(dep.in_s)}`,
    hold: false,
    msg: { type: "wait", index, trip: dep.trip },
  };
}
