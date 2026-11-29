// Pure look of a spot beacon in the 3D town, with no browser imports so Node can test it.
// world3d.js draws it; the colours follow tags-core.js spotStyle so the flat and toy views agree.
import { spotStyle } from "./tags-core.js";

export const BEACON_HEIGHT_M = 45;    // a full beam, in metres
const DRY_FACTOR = 0.5;               // a dry spot is done, so its beam is half as tall
const PULSING = new Set(["tagging", "wet", "scrubbing"]);

// How a beacon looks for a spot: {color, beamOpacity, height, pulse, label, key}.
// `key` changes only when the look does, so the caller can recolour only when needed.
export function beaconLook(spot) {
  const state = spot.state;
  const color = spotStyle(spot).fill;
  const dry = state === "dry";
  const scrubbed = state === "scrubbed";
  const beamOpacity = dry ? 0.18 : scrubbed ? 0.22 : 0.4;
  const height = BEACON_HEIGHT_M * (dry ? DRY_FACTOR : 1);
  const pulse = PULSING.has(state);
  const label = spot.letter;
  return { color, beamOpacity, height, pulse, label, key: `${label}|${state}` };
}

// Pure: the beam opacity at time `t` seconds. Steady unless the look pulses.
export function beaconOpacity(look, t) {
  if (!look.pulse) return look.beamOpacity;
  return look.beamOpacity * (0.65 + 0.35 * Math.sin(t * 5));
}
