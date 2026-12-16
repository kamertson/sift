// Fixture with known cyclomatic complexities for GoComplexityScorer tests.
package complexity

func trivial() int {
	return 1
}

// Exactly three sequential if-statements → cyclomatic complexity 4
// (1 base path + 3 branches).
func threeBranches(a, b, c bool) int {
	total := 0
	if a {
		total += 1
	}
	if b {
		total += 2
	}
	if c {
		total += 4
	}
	return total
}
