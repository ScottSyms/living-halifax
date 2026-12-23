/** A bridge deck held well above the ground: points x, z, y in metres along its middle, and how far to either side it reaches. */
export interface Deck { w: number; p: number[] }
/** Height of the deck at a place, or null when none is there. With a direction (tx, tz) only a deck running that way counts,
 *  so a bus on the street that passes beneath stays on the street. */
export function deckAt(decks: Deck[] | undefined, x: number, z: number, tx?: number, tz?: number): number | null {
  let best: number | null = null, bd = Infinity;
  for (const d of decks ?? []) for (let i = 0; i + 5 < d.p.length; i += 3) {
    const ax = d.p[i], az = d.p[i + 1], ux = d.p[i + 3] - ax, uz = d.p[i + 4] - az, l2 = ux * ux + uz * uz; if (!l2) continue;
    const t = ((x - ax) * ux + (z - az) * uz) / l2; if (t < 0 || t > 1) continue;
    const q = Math.hypot(x - ax - ux * t, z - az - uz * t); if (q > d.w || q >= bd) continue;
    if (tx !== undefined && tz !== undefined && Math.abs(tx * ux + tz * uz) < 0.82 * Math.sqrt(l2) * Math.hypot(tx, tz)) continue;
    bd = q; best = d.p[i + 2] + (d.p[i + 5] - d.p[i + 2]) * t;
  }
  return best;
}
