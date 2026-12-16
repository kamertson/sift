package pkg

// Add returns the sum of two integers.
func Add(a, b int) int {
	return a + b
}

// Calculator performs arithmetic with a running total.
type Calculator struct {
	total int
}

// Multiply scales the calculator total by n.
func (c *Calculator) Multiply(n int) int {
	c.total *= n
	return c.total
}

// Server groups handlers; Handler is a function-typed field, not a method.
type Server struct {
	Handler func(int) int
}
