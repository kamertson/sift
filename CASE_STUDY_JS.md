# Sift Case Study: Extending to JavaScript/TypeScript (Express)

**Three structural bugs, a real 141-file production repo, and the same
lesson from the first case study applied to a different layer of the
pipeline: real data finds what fixtures can't.**

## The problem

The [Werkzeug/httpie case study](./CASE_STUDY.md) validated Sift's scoring
approach — complexity and lint signals, combined into a single quality
score — against Python code. But Sift's premise (score code, filter for
quality, curate better fine-tuning data) is only useful as a general tool if
it generalizes past one language. This case study covers extending Sift to
JavaScript/TypeScript and validating it against
[Express](https://github.com/expressjs/express), a widely-used, real-world
Node.js web framework — not a synthetic fixture.

Where the first case study's bugs were about *scoring* (context loss, test
code bias), this one's bugs were about *extraction* — getting the parser to
correctly identify what a "chunk" even is in a language with far more
syntactic variety for defining a function than Python has.

## Methodology

JS/TS parsing uses `tree-sitter` (a real grammar-based parser, not regex)
to extract one chunk per function declaration, arrow function, class
method, or CommonJS-style property assignment (`obj.method = function(){}`
— extremely common in pre-ES6-class Node code, including most of Express's
own internals). Chunks are scored on the same two signals as the Python
pipeline, kept conceptually identical but re-implemented against
JS-appropriate tools:

- **Complexity**: ESLint's built-in `complexity` rule, run with its
  threshold forced to `0` so every function reports its true cyclomatic
  complexity rather than only ones already over some default limit.
- **Lint**: ESLint's standard diagnostics, run once per whole file (not per
  isolated chunk) and attributed to chunks by line range — the same
  fix-once-apply-everywhere lesson learned from the Python `ruff` scorer in
  the first case study, applied proactively this time instead of being
  rediscovered the hard way.

One deliberate infrastructure choice: complexity scoring uses ESLint's
built-in rule rather than a dedicated JS complexity package. The obvious
candidate, `escomplex`, and its would-be successors are unmaintained —
the last release of `complexity-report` is roughly a decade old. Given the
ABI-mismatch crash below, adding a second aging dependency into the parse
path wasn't worth the risk twice.

## What we found — and fixed

### Bug 1: A version-pinning crash (ABI mismatch)

The very first real-repo scan crashed outright — exit code 139, a segfault,
with no Python traceback to work from. Bisecting file-by-file traced it to
`lib/application.js`. The root cause: `tree-sitter` core had resolved to a
newer version (0.26.0) than `tree-sitter-typescript` (0.23.2, unmaintained
since late 2024) expected. Native tree-sitter grammars are compiled against
a specific ABI version and aren't forward-compatible with a newer core.

**Fix:** pin `tree-sitter`, `tree-sitter-javascript`, and
`tree-sitter-typescript` to a matching version range, with a comment
explaining why, so the pin doesn't look arbitrary to a future reader (or a
future dependency-bot PR).

**Why this only shows up on real data:** small hand-written fixtures never
exercised enough of the grammar to trigger the mismatch. It took a real,
large, actively-maintained TypeScript-adjacent codebase to hit the code
path that crashed.

### Bug 2: Massive silent undercoverage

The initial extractor found only 55 chunks across Express's 141 JS/TS
files — implausibly low for a framework of this size. The cause: Express's
own source leans heavily on a pattern the extractor didn't handle at all —
assigning a function directly to a property (`app.init = function(){}`,
`Router.prototype.dispatch = function(){}`, `exports.foo = function(){}`).
This is idiomatic pre-class-syntax Node.js, and it was invisible to a
parser only looking for named function declarations and object-method
shorthand.

**Fix:** handle assignment-expression-based method definitions explicitly,
deriving the chunk's name from the assigned property (stripping
`.prototype.` segments, special-casing `exports`/`module.exports`) rather
than the function's own (often absent) internal name.

**Effect:** chunk count jumped from 55 to 137, with core files like
`lib/application.js` going from producing almost nothing to correctly
yielding all ~15 of its real methods (`init`, `use`, `set`, `render`,
`handle`, and so on).

**Why this only shows up on real data:** a hand-written fixture reflects
whatever patterns the fixture's author already thought to test for. It
took a codebase Sift's author didn't write to reveal an entire category of
legitimate syntax the extractor had never considered.

### Bug 3: Corrupted chunk boundaries on nested assignments

Fixing Bug 2 introduced a subtler bug, caught while manually verifying the
new chunk output rather than trusting the fix's own unit tests. The
property-assignment detection searched *recursively* through all
descendants of a statement with no depth limit — so an assignment buried
several callback levels deep (a common pattern in test files using Mocha's
`describe`/`it` nesting) was detected, and the *entire outer statement* got
captured as the "chunk." On `test/app.request.js`, this produced a single
chunk spanning 137 lines — an entire `describe` block — mislabeled with the
name of a function assigned somewhere deep inside it.

**Fix:** restrict assignment detection to a statement's *direct* child
only, with no recursion into nested function bodies or callback arguments.

**Effect:** the three files exhibiting this pattern
(`test/app.request.js`, `test/app.response.js`, `test/exports.js`) dropped
out of the chunk list entirely — correctly, since none of them has a
genuine top-level assignment once the false positive is removed. Final
count: 133 chunks.

**Why this only shows up on real data:** deeply nested callback structures
are near-universal in real JS test suites and near-absent from small,
hand-written extraction fixtures — exactly the kind of gap that only
appears once you throw messy, real code at the parser.

## Results

Running the full pipeline — extraction, scoring, ranking — against Express:

| Metric | Value |
|---|---|
| JS/TS files scanned | 141 |
| Total chunks extracted | 133 |
| Test chunks excluded | 28 |
| **Test chunk ratio** | **21.1%** |
| Chunks scored (production code) | 105 |
| Mean score | 88.2 |
| Median score | 95.0 |
| Min score | 10.0 |
| Max score | 100.0 |

### What the lowest-scoring code actually looks like

The same sanity check from the first case study — do the flagged low
scorers actually look complex to a human reader? — holds up here too:

- **`lib/response.js`'s `send`** (final score 45.0): a large `switch` over
  the response body's type, plus several sequential conditionals handling
  ETags, content length, and status-code edge cases. Legitimately dense
  orchestration logic.
- **`examples/mvc/lib/boot.js`'s route-generation function** (final score
  10.0, the lowest in the dataset): a nested loop over an object's keys,
  containing its own `switch` statement mapping route conventions to HTTP
  methods, plus real lint violations (shadowed variable names). This is
  exactly the kind of "high complexity *and* real quality issues" chunk a
  filter should be catching.
- **`lib/application.js`'s `render`** (final score 55.0): view-cache
  lookup with several nested conditionals and a fallback error path —
  dense but purposeful.

None of these read as false positives. They're the same category of
finding as the first case study's `raw_main`/`Rule._parse_rule` examples:
orchestration-heavy, branch-heavy code that a human reviewer would also
flag as worth a closer look.

## Limitations

- **Same two-signal limitation as the Python pipeline.** Complexity and
  lint violations remain proxies, not a full quality judgment — see the
  first case study's limitations section, which applies unchanged here.
- **One repository.** Express is a real, actively-maintained, widely-used
  codebase, but a single-repo validation is narrower evidence than the
  two-repo Werkzeug/httpie comparison. A second JS/TS repo (ideally a
  TypeScript-heavy one, since Express itself is almost entirely plain JS)
  would strengthen this further.
- **Test-file detection is still Python-shaped.** `is_test_chunk()` checks
  for a `test_*.py`/`*_test.py` naming convention that doesn't match
  common JS/TS conventions like `*.test.js` or `*.spec.ts`. It still
  correctly excludes anything under a `test/`/`tests/` directory, so the
  21.1% test-chunk ratio above is a reasonable floor, but a JS-aware
  filename check would likely raise it further.

## Why this matters

Every bug in this case study was a structural, extraction-level bug — not
a scoring-methodology bug like the first case study's. That's a meaningful
distinction: it means the core scoring *approach* (whole-file priming,
line-range attribution, test-code exclusion) transferred to a new language
cleanly, once the underlying tooling was swapped for JS-appropriate
equivalents. What didn't transfer for free was the much harder problem of
correctly identifying "what is a function" across a language with
significantly more ways to define one than Python has.

All three bugs here share the same root cause as both bugs in the first
case study: something that looked complete against small, hand-written
test fixtures broke — sometimes loudly (a segfault), sometimes silently (a
2.4x undercount, a mislabeled 137-line chunk) — the moment it met a real,
messy, actively-maintained codebase. That's the throughline across both
case studies: a code-quality tool is only as trustworthy as the real data
it's been checked against, and every fixture-only test suite has already
passed before the real bug is found.
