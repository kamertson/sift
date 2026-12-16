# Sift

CLI tool that scans a codebase, scores each function for code quality, and outputs a curated, ranked dataset intended for ML fine-tuning data curation. Supports Python, JavaScript/TypeScript, Go, and Java.

**Case studies:** [Werkzeug vs. httpie (Python)](./CASE_STUDY.md) · [Express (JavaScript)](./CASE_STUDY_JS.md) · [Cobra (Go)](./CASE_STUDY_GO.md) · [picocli (Java)](./CASE_STUDY_JAVA.md)

## Install

Requires Python 3.11+. Using [`uv`](https://github.com/astral-sh/uv) (recommended):

```bash
uv sync --extra dev
```

Or with pip:

```bash
pip install -e ".[dev]"
```

JavaScript/TypeScript scoring additionally requires Node.js and the pinned local ESLint install:

```bash
npm install
```

Go scoring additionally requires the Go toolchain and pinned analysis binaries:

```bash
go install github.com/fzipp/gocyclo/cmd/gocyclo@v0.6.0
go install github.com/golangci/golangci-lint/cmd/golangci-lint@v1.64.8
```

Ensure `$GOPATH/bin` or `~/go/bin` is on your `PATH`.

Java scoring additionally requires a JDK 11+ (`java` on `PATH` or `JAVA_HOME`) and the pinned Checkstyle fat JAR:

```bash
mkdir -p vendor/checkstyle
curl -fsSL -o vendor/checkstyle/checkstyle-10.21.4-all.jar \
  https://github.com/checkstyle/checkstyle/releases/download/checkstyle-10.21.4/checkstyle-10.21.4-all.jar
```

Or set `CHECKSTYLE_JAR` to an existing `checkstyle-*-all.jar`. Sift ships `checkstyle.complexity.xml` (threshold forced to 0 so every method reports its real complexity) and a curated `checkstyle.lint.xml` (defect/control-flow checks — not google_checks, so scores are not dominated by missing Javadoc).

## Usage

Scan a local repository (Python by default):

```bash
sift scan ./path/to/repo
```

Include JavaScript/TypeScript, Go, or Java with `--languages`/`-L` (repeatable or comma-separated; default is `python`-only):

```bash
sift scan ./path/to/repo -L python,javascript,typescript,go,java
sift scan ./path/to/repo -L javascript
sift scan ./path/to/repo -L go
sift scan ./path/to/repo -L java
```

Other options:

```bash
sift scan ./path/to/repo --output-dir ./out
sift scan ./path/to/repo -o ./out
sift scan ./path/to/repo --include-tests
```

### Example

```bash
# From the repo root after install
sift scan ./fixtures/sample_repo -o ./out
```

This writes:

- `dataset.jsonl` — one scored function/method chunk per line
- `report.json` — summary stats plus top/bottom examples

### Output schema

Each JSONL record looks like:

```json
{
  "code": "def add(a, b):\n    return a + b\n",
  "file": "math_utils.py",
  "function_name": "add",
  "start_line": 1,
  "end_line": 2,
  "complexity_score": 95.0,
  "lint_score": 100.0,
  "final_score": 97.5
}
```

Scores are normalized to **0–100** (higher is better). The MVP averages complexity and lint signals with equal weight; weights should be calibrated later against an LLM-judge sample.

## Development

```bash
uv sync --extra dev
npm install   # required for JS/TS scorer tests and scans
# Go tools (see Install above) required for Go scorer tests and scans
# Java + Checkstyle JAR (see Install above) required for Java scorer tests and scans
uv run pytest
uv run sift scan ./fixtures/sample_repo -o ./out
uv run sift scan ./fixtures/sample_repo_mixed -L python,javascript -o ./out
uv run sift scan ./fixtures/sample_repo_go -L go -o ./out
uv run sift scan ./fixtures/sample_repo_java -L java -o ./out
```

## Architecture

| Module | Role |
| --- | --- |
| `sift.ingest` | Walk a tree (or git repo), find source files for the requested `--languages` — tracked files plus untracked files that `.gitignore` and the global excludes file do not drop |
| `sift.extract` | Parse Python with `ast`, emit function/method chunks |
| `sift.extract_js` | Parse JS/TS with `tree-sitter`, emit chunks (incl. CommonJS-style property assignments) |
| `sift.extract_go` | Parse Go with `tree-sitter-go`, emit function and method chunks |
| `sift.extract_java` | Parse Java with `tree-sitter-java`, emit method/constructor chunks |
| `sift.language` | Route each file to the right extractor by extension |
| `sift.scoring.*` | Pluggable scorers (Python: `radon`/`ruff`; JS/TS: ESLint; Go: `gocyclo`/`golangci-lint`; Java: Checkstyle) + weighted aggregation |
| `sift.output` | Write `dataset.jsonl` and `report.json` |
| `sift.cli` | Click entrypoint: `sift scan <path> [-L languages]` |

## Language support

| Language | Status | Complexity tooling | Lint tooling |
| --- | --- | --- | --- |
| **Python** | Shipped | `radon` | `ruff` |
| **JavaScript / TypeScript** | Shipped | ESLint's built-in `complexity` rule (forced to a 0 threshold so every function reports its real value) | ESLint |
| **Go** | Shipped | `gocyclo` (per file; same `clamp(110 - CC*10)` scale as the other languages) | `golangci-lint` (once per package directory — typecheck and similar linters need full package context) |
| **Java** | Shipped | Checkstyle `CyclomaticComplexity` with `max=0` (same threshold-forcing trick as ESLint) | Checkstyle via bundled `checkstyle.lint.xml` (per file; curated defect/control-flow checks) |
| **C** | Deferred | TBD | `cppcheck` / `clang-tidy` |

See [CASE_STUDY_JS.md](./CASE_STUDY_JS.md) for how JS/TS support was built
and validated against a real repository (Express) — including a
version-pinning crash, a silent extraction undercount, and a chunk-boundary
corruption bug, all caught by testing against real code rather than
fixtures alone.

See [CASE_STUDY_GO.md](./CASE_STUDY_GO.md) for how Go support was built and
validated against a real repository (spf13/cobra) — including a
file-discovery bug where uncommitted files were invisible to the scanner.

See [CASE_STUDY_JAVA.md](./CASE_STUDY_JAVA.md) for how Java support was built
and validated against picocli — including Checkstyle batching and a
`module-info.java` abort that truncated complexity reports.

Note: JS/TS complexity scoring intentionally does **not** use `escomplex` or
its successors (`typhonjs-escomplex`) — both are unmaintained (the last
release of the underlying `complexity-report` package is roughly a decade
old). ESLint's own `complexity` rule is actively maintained and avoids
adding a second aging native/parser dependency into the pipeline.

Note: Go linting is package-scoped, not per file or per chunk. `golangci-lint`
runs once per directory (one Go package), because linters such as `typecheck`
need `go.mod`, imports, and sibling files. Complexity stays per file via
`gocyclo`. Go scorers also have no isolated-snippet fallback: `score()` raises
if that file or package was not primed first, because a bare function with no
package clause or resolvable imports fails rather than degrading gracefully.

### Extending to a new language

The pipeline is architected to make this a contained addition:

1. **Extractor**: parse the language (tree-sitter has mature grammars for
   most mainstream languages) and emit `Chunk` objects — the same
   dataclass Python, JS/TS, Go, and Java extraction already use.
2. **Scorers**: implement the `Scorer` interface for the language's
   complexity/lint tooling. No changes needed to `aggregate.py` or
   `output.py`, since scoring and aggregation are already
   language-agnostic.
3. **Wire into `cli.py`**: route by file extension to the right
   extractor/scorer pair, keeping each language's scorers strictly gated
   to their own chunks (a scorer built for one language's syntax can
   silently produce wrong — not erroring — results on another's).

### Planned next

Java ships with a portable Checkstyle baseline; per-project Checkstyle/PMD
configs (and a second real-repo case study) are the natural follow-ups. C
is deferred: per-function complexity/lint scoring is a weaker fit for what
actually matters in C (memory safety, pointer discipline), and the
preprocessor means tree-sitter parses unexpanded source, which can make
chunk boundaries syntactically correct but semantically misleading (e.g.
`#ifdef`-gated function variants).
