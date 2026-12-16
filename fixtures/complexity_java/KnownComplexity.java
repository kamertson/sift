public class KnownComplexity {
  public int simple(int a, int b) {
    return a + b;
  }

  public int branchy(int x) {
    if (x > 0) {
      if (x > 10) {
        return 1;
      }
      return 2;
    } else if (x < 0) {
      return -1;
    }
    return 0;
  }
}
