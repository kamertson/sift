/** Fixture with known cyclomatic complexities for JsComplexityScorer tests. */

export function trivial() {
  return 1;
}

/**
 * Exactly three sequential if-statements → cyclomatic complexity 4
 * (1 base path + 3 branches).
 */
export function threeBranches(a, b, c) {
  let total = 0;
  if (a) {
    total += 1;
  }
  if (b) {
    total += 2;
  }
  if (c) {
    total += 4;
  }
  return total;
}
