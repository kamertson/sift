"""Tests for GoComplexityScorer (gocyclo-based scoring)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from sift.extract import Chunk
from sift.language import extract_chunks_for_file
from sift.scoring.complexity_go import GoComplexityScorer
from sift.scoring.go_bin import go_tools_available, require_gocyclo_bin

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "complexity_go"
GO_TOOLS = go_tools_available()


@pytest.mark.skipif(not GO_TOOLS, reason="Go tools not installed (see README)")
def test_trivial_function_scores_100() -> None:
    """A branch-free function has complexity 1 and maps to score 100."""
    path = FIXTURES / "known.go"
    chunks = extract_chunks_for_file(path, relative_to=FIXTURES)
    trivial = next(chunk for chunk in chunks if chunk.function_name == "trivial")

    scorer = GoComplexityScorer()
    scorer.prime_file(path, "known.go")

    assert scorer._complexity_by_file["known.go"][trivial.start_line] == 1
    assert scorer.score(trivial) == 100.0


@pytest.mark.skipif(not GO_TOOLS, reason="Go tools not installed (see README)")
def test_three_branches_has_exact_complexity_four() -> None:
    """Three sequential ifs → complexity 4 (1 base + 3 branches), score 70."""
    path = FIXTURES / "known.go"
    chunks = extract_chunks_for_file(path, relative_to=FIXTURES)
    branched = next(chunk for chunk in chunks if chunk.function_name == "threeBranches")

    scorer = GoComplexityScorer()
    scorer.prime_file(path, "known.go")

    assert scorer._complexity_by_file["known.go"][branched.start_line] == 4
    # clamp(110 - 4*10) = 70
    assert scorer.score(branched) == 70.0


@pytest.mark.skipif(not GO_TOOLS, reason="Go tools not installed (see README)")
def test_score_raises_without_prime_file() -> None:
    """Go has no isolated-snippet fallback; score() requires prime_file()."""
    chunk = Chunk(
        code="func noop() int { return 1 }\n",
        file="known.go",
        function_name="noop",
        start_line=1,
        end_line=1,
    )
    scorer = GoComplexityScorer()

    with pytest.raises(RuntimeError, match="prime_file"):
        scorer.score(chunk)


def test_prime_file_raises_when_gocyclo_missing(tmp_path: Path) -> None:
    """Missing gocyclo must fail loudly, not silently return a score."""
    fake_file = tmp_path / "sample.go"
    fake_file.write_text("package p\nfunc noop() int { return 1 }\n", encoding="utf-8")

    scorer = GoComplexityScorer()
    with patch("sift.scoring.complexity_go.require_gocyclo_bin", side_effect=RuntimeError("go install")):
        with pytest.raises(RuntimeError, match="go install"):
            scorer.prime_file(fake_file, "sample.go")


@pytest.mark.skipif(not GO_TOOLS, reason="Go tools not installed (see README)")
def test_scorer_name_matches_python_complexity_scorer() -> None:
    """GoComplexityScorer uses the same signal name for uniform report.json schema."""
    assert GoComplexityScorer().name == "complexity"


@pytest.mark.skipif(not GO_TOOLS, reason="Go tools not installed (see README)")
def test_require_gocyclo_bin_resolves() -> None:
    """Pinned gocyclo binary is available on PATH or ~/go/bin."""
    assert require_gocyclo_bin()
