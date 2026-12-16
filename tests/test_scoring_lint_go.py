"""Tests for GoLintScorer (golangci-lint-based scoring)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from sift.extract import Chunk
from sift.language import extract_chunks_for_file
from sift.scoring.go_bin import go_tools_available, require_golangci_lint_bin
from sift.scoring.lint_go import GoLintScorer

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "lint_go"
GO_TOOLS = go_tools_available()


@pytest.mark.skipif(not GO_TOOLS, reason="Go tools not installed (see README)")
def test_prime_package_attributes_violations_to_chunk_line_ranges() -> None:
    """Violations in a chunk's line range reduce its score; clean chunks stay at 100."""
    path = FIXTURES / "violations.go"
    chunks = extract_chunks_for_file(path, relative_to=FIXTURES)
    by_name = {chunk.function_name: chunk for chunk in chunks}

    scorer = GoLintScorer()
    scorer.prime_package(FIXTURES, FIXTURES, [path])

    clean_score = scorer.score(by_name["cleanAdd"])
    dirty_score = scorer.score(by_name["dirtyUnused"])

    assert clean_score == 100.0
    assert dirty_score < 100.0


@pytest.mark.skipif(not GO_TOOLS, reason="Go tools not installed (see README)")
def test_prime_package_deducts_ten_points_per_violation() -> None:
    """Each violation in a chunk's line range costs 10 points off a 100 baseline."""
    path = FIXTURES / "violations.go"
    chunks = extract_chunks_for_file(path, relative_to=FIXTURES)
    dirty_chunk = next(chunk for chunk in chunks if chunk.function_name == "dirtyUnused")

    scorer = GoLintScorer()
    scorer.prime_package(FIXTURES, FIXTURES, [path])

    assert scorer.score(dirty_chunk) == 90.0


@pytest.mark.skipif(not GO_TOOLS, reason="Go tools not installed (see README)")
def test_score_raises_without_prime_package() -> None:
    """Go has no isolated-snippet fallback; score() requires prime_package()."""
    chunk = Chunk(
        code="func sample() int { return 0 }\n",
        file="violations.go",
        function_name="sample",
        start_line=1,
        end_line=1,
    )
    scorer = GoLintScorer()

    with pytest.raises(RuntimeError, match="prime_package"):
        scorer.score(chunk)


def test_prime_package_raises_when_golangci_lint_missing(tmp_path: Path) -> None:
    """Missing golangci-lint must fail loudly, not silently return a score."""
    fake_file = tmp_path / "sample.go"
    fake_file.write_text("package p\nfunc noop() int { return 1 }\n", encoding="utf-8")
    go_mod = tmp_path / "go.mod"
    go_mod.write_text("module example.com/tmp\n\ngo 1.21\n", encoding="utf-8")

    scorer = GoLintScorer()
    with patch(
        "sift.scoring.lint_go.require_golangci_lint_bin",
        side_effect=RuntimeError("go install"),
    ):
        with pytest.raises(RuntimeError, match="go install"):
            scorer.prime_package(tmp_path, tmp_path, [fake_file])


@pytest.mark.skipif(not GO_TOOLS, reason="Go tools not installed (see README)")
def test_scorer_name_matches_python_lint_scorer() -> None:
    """GoLintScorer uses the same signal name for uniform report.json schema."""
    assert GoLintScorer().name == "lint"


@pytest.mark.skipif(not GO_TOOLS, reason="Go tools not installed (see README)")
def test_require_golangci_lint_bin_resolves() -> None:
    """Pinned golangci-lint binary is available on PATH or ~/go/bin."""
    assert require_golangci_lint_bin()
