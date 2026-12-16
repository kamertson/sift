package com.example;

/** Simple calculator used by Sift Java fixtures. */
public class Calculator {
  private int total;

  public Calculator(int initial) {
    this.total = initial;
  }

  public int add(int a, int b) {
    return a + b;
  }

  public int multiply(int n) {
    this.total *= n;
    return this.total;
  }

  public static class Nested {
    public int identity(int value) {
      return value;
    }
  }
}
