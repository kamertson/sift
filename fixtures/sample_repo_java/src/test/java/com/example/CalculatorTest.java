package com.example;

import static org.junit.jupiter.api.Assertions.assertEquals;

import org.junit.jupiter.api.Test;

public class CalculatorTest {
  @Test
  void addsNumbers() {
    Calculator calc = new Calculator(0);
    assertEquals(5, calc.add(2, 3));
  }
}
