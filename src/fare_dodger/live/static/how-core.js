// The "How to play" cards for Tags (docs/plans/03-first-minute.md, 3.8) as plain data, so Node
// can test them (tests/js/). app.js renders them. `art.kind` picks a CSS shape and `art.glyph`
// is the emoji or letters drawn in it. No image files.

export const HOW_CARDS = {
  dodger: {
    tab: "🏃 Dodger",
    cards: [
      { title: "Pick a spot", art: { kind: "letters", glyph: "ⒶⒷⒸⒹ" },
        text: "Four spots, A to D. The dotted line shows the quickest way and when your ride leaves." },
      { title: "Hold to tag", art: { kind: "ring-fill", glyph: "🏃" },
        text: "Stand on a spot and hold the big button (or Space) for 3\u00a0s. Moving cancels." },
      { title: "Keep it wet", art: { kind: "ring-drain", glyph: "💧" },
        text: "Every hunter hears about a tag. If it stays wet for 15\u00a0s it dries. Two dry tags win." },
    ],
  },
  hunter: {
    tab: "🤠 Bounty Hunter",
    cards: [
      { title: "Guard", art: { kind: "between", glyph: "🤠" },
        text: "Spread over the spots. You see Dodgers only up close." },
      { title: "Rush the alarm", art: { kind: "alarm", glyph: "🚨➜" },
        text: "A wet tag gives you 15\u00a0s. Follow the arrow at the screen edge." },
      { title: "Scrub or catch", art: { kind: "scrub", glyph: "🧽" },
        text: "Hold 3\u00a0s on a wet tag to scrub it. Catch every Dodger or hold out until time is up." },
    ],
  },
};

// Pure: the tab to open first, "hunter" for a known hunter role, else "dodger".
export function defaultHowTab(nextRole) {
  return nextRole === "hunter" ? "hunter" : "dodger";
}
