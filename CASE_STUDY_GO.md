# Sift Case Study: Extending to Go (Cobra)

**A package-scoped linter, a real multi-package Go repo, and a file-discovery
bug that only shows up when the code you want to score has not been committed
yet.**

## The problem

The [Werkzeug/httpie case study](./CASE_STUDY.md) validated Sift's scoring
approach on Python, and the [Express case study](./CASE_STUDY_JS.md) showed
the same two signals — complexity and lint, averaged into one quality score —
could be reimplemented for JavaScript/TypeScript once extraction was right.
This case study covers the next language: Go, validated against
[Cobra](https://github.com/spf13/cobra), the CLI library behind `kubectl`,
`hugo`, and `gh`. Cobra is a single module with more than one package
(`doc/` sits next to the root package), a mix of plain functions and
receiver methods, and a large `*_test.go` suite living beside the production
files rather than under a `tests/` directory.

Go is close to the JS/TS pipeline in shape and different in two places that
matter. `golangci-lint` needs a real package — `go.mod`, imports, sibling
files — because some of its linters compile the package. And a bare function
snippet, the fallback Python and JS/TS scorers use when a file was never
primed, is not valid Go: there is no package clause and no resolvable
imports, so the tools fail instead of returning a worse-but-usable score.

## Methodology

Go parsing uses `tree-sitter-go`, pinned to the same 0.23 ABI range as
`tree-sitter` core (`tree-sitter-go` 0.23.4). That pin was checked before
the dependency was added. The Express case study had already segfaulted when
a newer tree-sitter core was paired with an older grammar, so the Go grammar
was not assumed compatible just because the package name looked current.

The extractor emits one chunk per top-level function declaration and one per
method declaration (a function with a receiver). Methods are named
`Receiver.Method`, with a pointer `*` stripped, the same way JS class
methods are named `ClassName.method`. A struct field whose type is a
function (`Handler func(int) int`) is not a method and is not extracted.
Test files follow Go's own convention (`*_test.go`), not the Python
`test_*.py` / `*_test.py` check. Cobra's tests sit in the same directories
as production code, so a `tests/` directory check alone would not have
excluded them.

Chunks are scored on the same two signals, with Go-specific tools:

- **Complexity**: `gocyclo`, run once per file. It lists every function with
  its cyclomatic complexity, so there is no threshold-forcing trick like
  ESLint's complexity rule. The number maps through the same formula as the
  Python and JS scorers, `clamp(110 - CC*10)`, so a complexity of 1 scores
  100 and a complexity of 11 or more scores 0.
- **Lint**: `golangci-lint` with JSON output, run once per package directory
  (files grouped by their containing directory — standard Go layout), not
  once per file and not once for the whole repo. Issues are cached by
  `(filename, line)` and attributed to a chunk when the filename matches and
  the line falls inside `[start_line, end_line]`. Each violation deducts 10
  points from 100, floored at 0, matching the other lint scorers.

Both scorers raise `RuntimeError` if `score()` is called before priming
(`prime_file()` for `gocyclo`, `prime_package()` for `golangci-lint`). That
is a scope decision: an isolated snippet fallback would look like a score
and usually just be a tool failure.

Pinned binaries, installed with `go install` rather than a Python or npm
package: `gocyclo` v0.6.0 and `golangci-lint` v1.64.8. A missing binary
raises with those install instructions. It does not silently skip the
signal.

## What we found — and fixed

### Bug 1: Untracked files were invisible

The first scan of the Go fixtures, `sift scan ./fixtures/sample_repo_go -L go`,
reported **0 source files**. The fixtures were on disk. They had not been
`git add`ed. `ingest.py` preferred `git ls-files` whenever the path sat
inside a git working tree, and `git ls-files` with no extra flags lists only
tracked files. Sift's own repository is a git repo, so a brand-new
`fixtures/sample_repo_go/` was invisible. The same thing happens in any
project mid-workflow: a file you just created, and have not committed, never
enters the scan.

This is not a Go-only bug. The Go fixtures were simply the first untracked
tree we pointed the scanner at. Python and JS/TS fixtures in the same repo
were already committed, so their scans never showed the hole.

**Fix:** keep the tracked listing, and merge it with
`git ls-files -o --exclude-standard`, de-duplicated. `--exclude-standard`
applies the repo's `.gitignore` files, `.git/info/exclude`, and the user's
global excludes file (`core.excludesFile`). Editor swap files and
`.DS_Store` stay out; uncommitted `.go` sources stay in.

**Effect:** the fixture scan went from 0 files to 2 (`pkg/math.go` and
`pkg/math_test.go`). A clean Cobra checkout, which has no untracked files,
stayed at 36 files and 270 scored chunks — the same numbers as before the
fix, so the merge did not inflate a fully tracked tree.

**Why this only shows up on real data:** a unit test that copies fixtures
into a temporary directory with no `.git` takes the filesystem-walk path
and finds every file. The bug needs a git working tree and a file that
exists only in the worktree. That is the normal state of a repo someone is
actively editing, and it is exactly the state a quality scan is often asked
to look at.

## Results

Running the full pipeline — extraction, scoring, ranking — against Cobra
(36 tracked `.go` files: 25 at the repo root, 11 under `doc/`):

| Metric | Value |
|---|---|
| Go files scanned | 36 |
| Total chunks extracted | 595 |
| Test chunks excluded | 325 |
| **Test chunk ratio** | **54.6%** |
| Chunks scored (production code) | 270 |
| Mean score | 89.8 |
| Median score | 95.0 |
| Min score | 50.0 |
| Max score | 100.0 |

Production chunks extracted and production chunks scored were the same 270.
Nothing that `gocyclo` considered a function was dropped on the way into the
dataset, and the function-typed struct field in the fixtures stayed
unextracted when checked against tree-sitter's grammar.

Cobra's `golangci-lint` run, on this checkout, attributed no violations to
the scored chunks. The bottom of the ranking is therefore complexity alone.

### What the lowest-scoring code actually looks like

A complexity score of 0.0 here is the shared formula hitting its floor
(`CC >= 11` → 0), not a missing `gocyclo` line. Lint is 100 on each of
these, so the averaged final score ties at 50.0 even though the underlying
complexities differ. The five lowest, all in `command.go`, checked against
`gocyclo` and against the source:

- **`stripFlags`** (lines 674–710, cyclomatic complexity 14, final score
  50.0): a loop over the argument list with a multi-branch `switch` that
  distinguishes `--`, long flags, short flags, and positional commands, and
  consumes the following argument when a flag takes a value.
- **`Command.argsMinusFirstX`** (lines 715–748, complexity 13, final score
  50.0): the same flag-walking shape, plus a search for one specific
  positional argument so a command name is not stripped when it collides
  with a flag value.
- **`Command.Traverse`** (lines 821–860, complexity 12, final score 50.0):
  walks the arg list with a flag/value state flag, a `switch` over long
  flags, short flags, flag values, and positionals, then recurses into the
  next subcommand.
- **`Command.execute`** (lines 905–1045, complexity 37, final score 50.0):
  the command-execution body, on the order of 140 lines — deprecation
  warnings, help and version flags, flag parsing, help short-circuit,
  argument validation, and the run hooks. A complexity of 37 is plausible
  for that control flow, and it is the densest function `gocyclo` reported
  in the file.
- **`Command.ExecuteC`** (lines 1084–1170, complexity 18, final score
  50.0): the public execute entry point. It redirects to the root command,
  initializes help and shell completion, and sets up args before dispatch.

None of these read as false positives. They are the same category of
finding as Express's `send` / `render` and Werkzeug's `Rule._parse_rule`:
orchestration-heavy, branch-heavy functions a reviewer would also flag as
worth a closer look. The tie at 50.0 is the score floor, not five functions
that the extractor failed to measure.

## Limitations

- **Same two-signal limitation as the Python and JS/TS pipelines.**
  Complexity and lint violations remain proxies, not a judgment of design,
  naming, or correctness. See the first case study's limitations section.
- **One repository.** Cobra is real, actively maintained, and has more than
  one package, but a single-repo validation is narrower than the
  Werkzeug/httpie comparison. A second Go module with a noisier
  `golangci-lint` result would show whether the 10-points-per-violation
  lint signal separates chunks the way it did on Python and JS. On this
  checkout it did not fire.
- **The complexity floor ties clean, branchy code together.** Once
  cyclomatic complexity reaches 11, further complexity cannot lower the
  complexity score, and a lint-clean chunk cannot score below 50. `execute`
  (complexity 37) and `Traverse` (complexity 12) land on the same final
  score. The ranking still surfaces them; it does not order them past that
  floor.
- **No snippet fallback, on purpose.** Scoring a chunk whose file was never
  primed raises. That is stricter than the Python and JS/TS scorers, which
  will re-run the tool on the chunk alone. It is also the behavior we want:
  a Go snippet without its package is not a degraded measurement, it is a
  broken one.

## Why this matters

The scoring approach transferred. Whole-file complexity, line-range
attribution, and test-chunk exclusion all worked once the tools were Go's
and the two Go-specific differences were respected: lint a package, not a
snippet, and refuse to score a chunk that was never primed. Extraction
matched the repo: 270 production chunks in, 270 scored chunks out, methods
named `Receiver.Method`, test files excluded by `*_test.go`.

The bug that did show up was not in the parser or the scorers. It was in
file discovery, one layer earlier, and it was silent: a scan can report a
clean, plausible "0 files" or a slightly-too-small file count when the
missing files are simply uncommitted. Cobra, fully tracked, could not reveal
it. A fixture directory that existed only in the worktree could. The check
that matters is the same one as the earlier case studies — run the tool on
real code, including code that has not been committed yet, and compare the
count to what is actually on disk.
