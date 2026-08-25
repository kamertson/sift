import tseslint from "typescript-eslint";

/**
 * Minimal flat config whose only purpose is cyclomatic-complexity extraction.
 *
 * ESLint's `complexity` rule only emits when complexity EXCEEDS the configured
 * threshold. Setting the threshold to 0 forces every function to report its
 * actual complexity in the message text (e.g. "Function 'foo' has a complexity
 * of 6. Maximum allowed is 0."), which JsComplexityScorer then parses.
 */
/** @type {import("eslint").Linter.Config[]} */
export default [
  { ignores: ["node_modules/**", "out/**", "out_*/**", ".sift-eslint-*/**"] },
  {
    files: ["**/*.{js,jsx}"],
    languageOptions: {
      ecmaVersion: "latest",
      sourceType: "module",
    },
    rules: {
      complexity: ["error", 0],
    },
  },
  {
    files: ["**/*.{ts,tsx}"],
    languageOptions: {
      parser: tseslint.parser,
      parserOptions: {
        ecmaVersion: "latest",
        sourceType: "module",
      },
    },
    rules: {
      complexity: ["error", 0],
    },
  },
];
