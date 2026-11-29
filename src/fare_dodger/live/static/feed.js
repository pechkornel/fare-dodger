// Pure rules of the toast feed (no browser imports, so Node can test it, tests/js/).
// The feed sits under the minimap and covers the map, so it stays short and fades quickly.

// Per viewport: the most toasts shown at once and how long each stays (ms).
export function feedRules(phone) {
  return phone ? { max: 2, ms: 4000 } : { max: 3, ms: 5000 };
}

// How many of the oldest toasts to remove when `count` are shown and `max` is the limit.
export function trimFeed(count, max) {
  return Math.max(0, count - max);
}
