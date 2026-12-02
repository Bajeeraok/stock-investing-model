// Share of saved nightly levels (Mar–Dec 2026, weekly sample, n≈2,400) whose price low reached the level
// within 10 trading days, by how far below the close it sat. docs/research/findings/2026-12-02-staged-entry.md
const FILL_10D: [maxGapPct: number, pct: number][] = [[1, 81], [2, 68], [4, 56], [8, 50], [Infinity, 36]];

export function fillOddsFromGap(gapPct: number | null | undefined): number | null {
  if (gapPct == null || !(gapPct > 0)) return null;
  return FILL_10D.find(([max]) => gapPct <= max)![1];
}

export function bandFillOddsPct(price: number | null | undefined, level: number | null | undefined): number | null {
  if (!price || !level || !(level < price)) return null;
  return fillOddsFromGap((price / level - 1) * 100);
}
