// Pure touch logic with no browser imports, so Node can test it (tests/js/). touch.js uses it.

// Joystick: the base is 120 px, so the radius is 60. Inside DEAD of it nothing moves.
// Hysteresis: a direction sticks until the thumb is STICKY degrees past the sector edge,
// and the dead zone is left at DEAD but only re-entered at DEAD_BACK.
export const STICK_RADIUS = 60;
export const DEAD = 0.25;
export const DEAD_BACK = 0.18;
export const SECTOR = 45;
export const STICKY = 6;
// Eight directions, counted clockwise from "right" in screen space (y points down).
export const DIRS = [
  ["right"], ["right", "down"], ["down"], ["down", "left"],
  ["left"], ["left", "up"], ["up"], ["up", "right"],
];
export const MOVE_KEYS = ["up", "down", "left", "right"];

// A tap on a departure: the finger may move this far between down and up.
export const TAP_SLOP = 10;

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

// Pure: is this pointerup a tap? The finger moved at most TAP_SLOP and the sheet did not scroll.
export function isTap(dx, dy, scrolled) {
  return Math.hypot(dx, dy) <= TAP_SLOP && !scrolled;
}
