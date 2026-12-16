# Sift Case Study: Extending to Java (picocli)

**Checkstyle for both signals, a curated lint ruleset instead of google_checks,
and a batching bug that only shows up when you point the scanner at hundreds
of real files.**

## The problem

The [Werkzeug/httpie](./CASE_STUDY.md), [Express](./CASE_STUDY_JS.md), and
[Cobra](./CASE_STUDY_GO.md) case studies showed the same two-signal scoring
model — complexity and lint, averaged into one quality score — transferring
across Python, JavaScript/TypeScript, and Go. This case study covers Java,
validated against [picocli](https://github.com/remkop/picocli), the CLI
library behind many Java command-line tools. picocli is a multi-module Maven
tree (`src/main/java` plus codegen and shell integrations), with nested and
inner classes, constructors, and a large JUnit suite under `src/test`.

Java differs from the earlier pipelines in tooling shape more than in
extraction. There is no small `gocyclo`-style binary: Checkstyle is a fat JAR
that needs a JDK, and starting one JVM per source file is unusably slow on a
real repo. Checkstyle's built-in `google_checks` is also a poor default for
quality ranking — missing Javadoc dominates the signal. And `module-info.java`
files can abort a whole Checkstyle batch mid-XML, which silently empties the
complexity cache if reports are read from a truncated stdout pipe.

## Methodology

Java parsing uses `tree-sitter-java` 0.23.5, pinned to the same 0.23 ABI range
as `tree-sitter` core (the Express case study already segfaulted when a newer
core was paired with an older grammar). The extractor emits one chunk per
concrete method, constructor, or compact record constructor, named
`Owner.method` / `Owner.Owner` for constructors, with nested types as
`Outer.Inner.method`. Abstract interface methods with no body are skipped.
Test exclusion follows JUnit layout: `*Test.java` / `*Tests.java`, and any
path under `src/test/`.

Chunks are scored on the same two signals, both via pinned Checkstyle
10.21.4:

- **Complexity**: `CyclomaticComplexity` with `max=0` (same threshold-forcing
  trick as ESLint's complexity rule), so every method reports its real value.
  The message is parsed and mapped through `clamp(110 - CC*10)`.
- **Lint**: a curated `checkstyle.lint.xml` (empty blocks, fall-through,
  nested depth, string `==`, braces, return count, …) — not `google_checks`,
  so scores are not dominated by missing Javadoc. Each violation deducts 10
  points from 100, floored at 0.

Both scorers require priming (`prime_files` / `prime_file`) and have no
isolated-snippet fallback: a bare method without its enclosing type is not
valid input for Checkstyle. Missing Checkstyle or `java` raises with install
instructions rather than skipping the signal.

## What we found — and fixed

### Bug 1: One JVM per file does not scale

A first picocli scan (418 `.java` files) spent ten minutes with no output:
each file started Checkstyle twice (complexity + lint). Batching files into
groups of 100 cut the run to roughly one minute.

### Bug 2: `module-info.java` aborts the batch and truncates stdout

Checkstyle throws on some `module-info.java` files and can leave an incomplete
XML document on stdout. Capturing that pipe produced a 64 KiB truncated
report; the XML parser then returned no complexity data for an entire batch,
while files were still marked primed — so scoring failed with
"no complexity data" on the first affected chunk.

**Fix:** write Checkstyle XML to a temp file via `-o`, skip `module-info.java`
in the Java scan path, and recover truncated reports by closing the last
complete `</file>` when needed.

**Effect:** picocli went from a hard failure to 2383 scored production chunks.

## Results

Full pipeline against picocli (418 `.java` files discovered; `module-info`
skipped at score time):

| Metric | Value |
| --- | --- |
| Java files discovered | 418 |
| Total chunks extracted (prod + test) | 5905 |
| Test chunks excluded | 3522 |
| **Test chunk ratio** | **59.6%** |
| Chunks scored (production code) | 2383 |
| Mean score | 94.1 |
| Median score | 100.0 |
| Min score | 40.0 |
| Max score | 100.0 |
| Chunks with lint &lt; 100 | 20 |

Unlike the Cobra checkout (lint-clean on scored chunks), picocli's curated
Checkstyle ruleset fired on a small set of methods. The bottom of the ranking
is therefore complexity floor plus lint deductions — min final score 40.0,
below the 50.0 complexity-only floor seen in Go.

### What the lowest-scoring code actually looks like

- **`CommandLine.Interpreter.applyValueToSingleValuedField`** (final 40.0,
  complexity 0, lint 80): a large reflective assignment helper in
  `CommandLine.java` — high cyclomatic complexity plus lint hits. Same class
  of finding as Express's `send` / Cobra's `execute`: orchestration-heavy
  control flow a reviewer would also flag.
- Several other bottom ranks sit at 45.0 (complexity floor 0 + one lint
  violation): visitors, completers, and option-resemblance checks — again
  branch-heavy methods, not extraction misses.

## Limitations

- **Same two-signal limitation as the other pipelines.** Complexity and lint
  remain proxies. See the first case study.
- **Bundled lint ruleset, not the project's.** picocli may use different
  Checkstyle/PMD settings in CI. Per-project config is the natural follow-up
  called out in the README.
- **`module-info.java` is skipped.** Fine for method-level scoring; JPMS
  descriptors are not function chunks.
- **No snippet fallback, on purpose.** Same rationale as Go.
- **JVM startup still dominates.** Batching helps; a long-lived Checkstyle
  server or incremental mode would help more on very large monorepos.

## Why this matters

The scoring approach transferred again once the Java-specific tooling shape
was respected: batch the fat JAR, force complexity reports with `max=0`, and
use a lint config that measures defects rather than Javadoc. Extraction matched
nested types and constructors; test exclusion matched JUnit layout.

The bugs that showed up were operational, not grammatical: per-file JVM
startup, and a batch-aborting `module-info` that corrupted the complexity
cache. Both only appear at real-repo scale — fixtures with a handful of files
cannot reveal them.
