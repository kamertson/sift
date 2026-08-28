# Sift

CLI tool that scans a codebase, scores each function for code quality, and outputs a curated, ranked dataset intended for ML fine-tuning data curation. Supports Python and JavaScript/TypeScript.

**Case studies:** [Werkzeug vs. httpie (Python)](./CASE_STUDY.md) · [Express (JavaScript)](./CASE_STUDY_JS.md)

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

## Usage

Scan a local repository (Python by default):

```bash
sift scan ./path/to/repo
```

Include JavaScript/TypeScript files with `--languages`/`-L` (repeatable or comma-separated; default is `python`-only):

```bash
sift scan ./path/to/repo -L python,javascript,typescript
sift scan ./path/to/repo -L javascript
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
uv run pytest
uv run sift scan ./fixtures/sample_repo -o ./out
uv run sift scan ./fixtures/sample_repo_mixed -L python,javascript -o ./out
```

## Architecture

| Module | Role |
| --- | --- |
| `sift.ingest` | Walk a tree (or git repo), find source files for the requested `--languages`, respect `.gitignore` |
| `sift.extract` | Parse Python with `ast`, emit function/method chunks |
| `sift.extract_js` | Parse JS/TS with `tree-sitter`, emit chunks (incl. CommonJS-style property assignments) |
| `sift.language` | Route each file to the right extractor by extension |
| `sift.scoring.*` | Pluggable scorers (Python: `radon`/`ruff`; JS/TS: ESLint) + weighted aggregation |
| `sift.output` | Write `dataset.jsonl` and `report.json` |
| `sift.cli` | Click entrypoint: `sift scan <path> [-L languages]` |

## Language support

| Language | Status | Complexity tooling | Lint tooling |
| --- | --- | --- | --- |
| **Python** | Shipped | `radon` | `ruff` |
| **JavaScript / TypeScript** | Shipped | ESLint's built-in `complexity` rule (forced to a 0 threshold so every function reports its real value) | ESLint |
| **Go** | Planned | `gocyclo` | `golangci-lint` |
| **Java** | Planned | TBD | Checkstyle / PMD |
| **C** | Deferred | TBD | `cppcheck` / `clang-tidy` |

See [CASE_STUDY_JS.md](./CASE_STUDY_JS.md) for how JS/TS support was built
and validated against a real repository (Express) — including a
version-pinning crash, a silent extraction undercount, and a chunk-boundary
corruption bug, all caught by testing against real code rather than
fixtures alone.

Note: JS/TS complexity scoring intentionally does **not** use `escomplex` or
its successors (`typhonjs-escomplex`) — both are unmaintained (the last
release of the underlying `complexity-report` package is roughly a decade
old). ESLint's own `complexity` rule is actively maintained and avoids
adding a second aging native/parser dependency into the pipeline.

### Extending to a new language

The pipeline is architected to make this a contained addition:

1. **Extractor**: parse the language (tree-sitter has mature grammars for
   most mainstream languages) and emit `Chunk` objects — the same
   dataclass Python and JS/TS extraction both already use.
2. **Scorers**: implement the `Scorer` interface for the language's
   complexity/lint tooling. No changes needed to `aggregate.py` or
   `output.py`, since scoring and aggregation are already
   language-agnostic.
3. **Wire into `cli.py`**: route by file extension to the right
   extractor/scorer pair, keeping each language's scorers strictly gated
   to their own chunks (a scorer built for one language's syntax can
   silently produce wrong — not erroring — results on another's).

### Planned next: Go

Go is next in priority order: a simple, well-behaved toolchain
(`gocyclo` + `golangci-lint`) with no macro/preprocessor complications,
making it a fairly direct extension of the pattern JS/TS already
established. Java is planned after that (strengthens the enterprise/B2B
pitch, but needs more per-project rule configuration to be meaningful). C
is deferred: per-function complexity/lint scoring is a weaker fit for what
actually matters in C (memory safety, pointer discipline), and the
preprocessor means tree-sitter parses unexpanded source, which can make
chunk boundaries syntactically correct but semantically misleading (e.g.
`#ifdef`-gated function variants).
