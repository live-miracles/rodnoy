// The audio meter's rules, as in Live Gallery (github.com/live-miracles/live-gallery): its colour
// ranges, where a level sits on the bar, and the peak line.

export const FLOOR_DB = -91;

// Each range takes a fixed share of the bar, so the loud end gets more room than its dB span.
export const RANGES = [
  { min: -91, max: -90, fraction: 0.07, color: "#006a00" },
  { min: -90, max: -36, fraction: 0.28, color: "#006a00" },
  { min: -36, max: -18, fraction: 0.25, color: "#00b000" },
  { min: -18, max: -6, fraction: 0.25, color: "#00ff00" },
  { min: -6, max: -1, fraction: 0.12, color: "#ffff00" },
  { min: -1, max: 0, fraction: 0.03, color: "#ff0000" },
];

/** The height of a level, from 0 (bottom) to 1 (top), and the colour of the range it is in. */
export function meterPosition(db) {
  let height = 0;
  let { color } = RANGES[0];
  for (const range of RANGES) {
    if (db <= range.min) break;
    const filled =
      (Math.min(db, range.max) - range.min) / (range.max - range.min);
    height += filled * range.fraction;
    ({ color } = range);
  }
  return { height, color };
}

const HOLD_MS = 3000;
const FALL_DB_PER_SECOND = 10;

/** A peak stays where the level reached, then sinks until it meets the level again. */
export function nextPeak(peak, level, now, elapsedMs) {
  if (level >= peak.db) return { db: level, heldUntil: now + HOLD_MS };
  if (now < peak.heldUntil) return peak;
  const db = peak.db - (elapsedMs / 1000) * FALL_DB_PER_SECOND;
  return { db: Math.max(level, db), heldUntil: peak.heldUntil };
}
