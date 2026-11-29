// Pure alert banner helpers for Tags (no DOM, Node can test them). `e` is a snapshot event
// {kind, text, spot, pos, by, dried, to_win}. `sound` names an entry of sound.js.

export const ALERT_MS = 2600;
export const QUEUE_MAX = 3;

const alert = (text, tone, sound, priority) => ({ text, tone, sound, priority });

// Pure: the banner for an event, or null when the existing toast is enough.
export function alertFor(e, role, tags, myName) {
  if (!e) return null;
  const c = e.spot;
  const dodger = role !== "hunter";
  const w = Math.round(tags?.wet_s ?? 15);
  const n = e.dried ?? tags?.dried ?? 0;
  const k = e.to_win ?? tags?.to_win ?? 2;
  switch (e.kind) {
    case "tag_done":
      return dodger
        ? alert(`${c} tagged! Hunters heading to ${c}`, "good", "ok", 2)
        : alert(`Tag at ${c}! ${w} s to scrub`, "bad", "inspection", 3);
    case "scrub_started":
      if (dodger) return alert(`Hunters scrubbing ${c}!`, "bad", "inspection", 3);
      if (myName != null && e.by === myName) return null;
      return alert(`Scrubbing ${c}`, "info", null, 1);
    case "scrub_cancelled":
      return dodger
        ? alert(`Scrub at ${c} stopped`, "good", "ok", 2)
        : alert(`Scrub at ${c} stopped!`, "bad", "ping", 2);
    case "tag_scrubbed":
      return dodger
        ? alert(`${c} was scrubbed`, "bad", "alight", 2)
        : alert(`${c} scrubbed!`, "good", "ok", 2);
    case "tag_dried":
      return dodger
        ? alert(`${c} dried! ${n} of ${k}`, "good", n >= k ? "escape" : "money", 3)
        : alert(`${c} dried: ${n} of ${k}`, "bad", "alight", 3);
    default:
      return null;
  }
}

// Pure: what to do with a new alert. Returns { current, queue } (new values, inputs are
// untouched). No current alert: the new one shows. Higher or equal priority replaces the
// current one. Lower priority waits in the queue (at most QUEUE_MAX, oldest dropped).
export function pickAlert(current, queue, next) {
  if (!next) return { current, queue };
  if (!current || next.priority >= current.priority) return { current: next, queue };
  return { current, queue: [...queue, next].slice(-QUEUE_MAX) };
}

// Pure: when the current alert ends, the next one to show. Highest priority first, the
// oldest among equals. Returns { current, queue }, current is null when the queue is empty.
export function nextAlert(queue) {
  if (queue.length === 0) return { current: null, queue: [] };
  let best = 0;
  queue.forEach((a, i) => { if (a.priority > queue[best].priority) best = i; });
  return { current: queue[best], queue: queue.filter((_, i) => i !== best) };
}
