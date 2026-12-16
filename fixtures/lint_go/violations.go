// Fixture with one clean function and one with a known ineffassign violation.
package lint

var (
	_ = cleanAdd(1, 2)
	_ = dirtyUnused(1)
)

func cleanAdd(a, b int) int {
	return a + b
}

func dirtyUnused(x int) int {
	y := 1
	y = 2
	return x + y
}
