"""Tests for JsComplexityScorer (ESLint complexity-rule based scoring)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from sift.extract import Chunk
from sift.language import extract_chunks_for_file
from sift.scoring.complexity_js import JsComplexityScorer
from sift.scoring.eslint_bin import ESLINT_BIN, REPO_ROOT

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "complexity_js"
MISSING_ESLINT = REPO_ROOT / "node_modules" / ".bin" / "eslint-does-not-exist"


@pytest.mark.skipif(not ESLINT_BIN.is_file(), reason="ESLint not installed (run npm install)")
def test_trivial_function_scores_100() -> None:
    """A branch-free function has complexity 1 and maps to score 100."""
    path = FIXTURES / "known.js"
    chunks = extract_chunks_for_file(path, relative_to=FIXTURES)
    trivial = next(chunk for chunk in chunks if chunk.function_name == "trivial")

    scorer = JsComplexityScorer()
    scorer.prime_file(path, "known.js")

    assert scorer._complexity_by_file["known.js"][trivial.start_line] == 1
    assert scorer.score(trivial) == 100.0


@pytest.mark.skipif(not ESLINT_BIN.is_file(), reason="ESLint not installed (run npm install)")
def test_three_branches_has_exact_complexity_four() -> None:
    """Three sequential ifs → complexity 4 (1 base + 3 branches), score 70."""
    path = FIXTURES / "known.js"
    chunks = extract_chunks_for_file(path, relative_to=FIXTURES)
    branched = next(chunk for chunk in chunks if chunk.function_name == "threeBranches")

    scorer = JsComplexityScorer()
    scorer.prime_file(path, "known.js")

    assert scorer._complexity_by_file["known.js"][branched.start_line] == 4
    # clamp(110 - 4*10) = 70
    assert scorer.score(branched) == 70.0


@pytest.mark.skipif(not ESLINT_BIN.is_file(), reason="ESLint not installed (run npm install)")
def test_isolated_fallback_scores_without_prime_file() -> None:
    """Isolated-snippet fallback works for unit tests without a prior prime_file()."""
    chunk = Chunk(
        code=(
            "export function threeBranches(a, b, c) {\n"
            "  let total = 0;\n"
            "  if (a) { total += 1; }\n"
            "  if (b) { total += 2; }\n"
            "  if (c) { total += 4; }\n"
            "  return total;\n"
            "}\n"
        ),
        file="sample.js",
        function_name="threeBranches",
        start_line=1,
        end_line=7,
    )
    scorer = JsComplexityScorer()

    assert scorer.score(chunk) == 70.0


def test_prime_file_raises_when_eslint_binary_missing(tmp_path: Path) -> None:
    """Missing node_modules/eslint must fail loudly, not silently return a score."""
    fake_file = tmp_path / "sample.js"
    fake_file.write_text("function noop() { return 1; }\n", encoding="utf-8")

    scorer = JsComplexityScorer()
    with patch("sift.scoring.eslint_bin.ESLINT_BIN", MISSING_ESLINT):
        with pytest.raises(RuntimeError, match="npm install"):
            scorer.prime_file(fake_file, "sample.js")


def test_isolated_fallback_raises_when_eslint_binary_missing() -> None:
    """Isolated fallback also requires the pinned ESLint binary."""
    chunk = Chunk(
        code="function noop() { return 1; }\n",
        file="noop.js",
        function_name="noop",
        start_line=1,
        end_line=1,
    )
    scorer = JsComplexityScorer()

    with patch("sift.scoring.eslint_bin.ESLINT_BIN", MISSING_ESLINT):
        with pytest.raises(RuntimeError, match="npm install"):
            scorer.score(chunk)


@pytest.mark.skipif(not ESLINT_BIN.is_file(), reason="ESLint not installed (run npm install)")
def test_scorer_name_matches_python_complexity_scorer() -> None:
    """JsComplexityScorer uses the same signal name for uniform report.json schema."""
    assert JsComplexityScorer().name == "complexity"


@pytest.mark.skipif(not ESLINT_BIN.is_file(), reason="ESLint not installed (run npm install)")
def test_prime_file_works_on_typescript_fixture() -> None:
    """TypeScript files parse via typescript-eslint and report complexity 1."""
    ts_fixture = FIXTURES / "clean.ts"
    chunks = extract_chunks_for_file(ts_fixture, relative_to=FIXTURES)
    clean_chunk = next(chunk for chunk in chunks if chunk.function_name == "typedTrivial")

    scorer = JsComplexityScorer()
    scorer.prime_file(ts_fixture, "clean.ts")

    assert scorer._complexity_by_file["clean.ts"][clean_chunk.start_line] == 1
    assert scorer.score(clean_chunk) == 100.0
