"""Tests for JavaLintScorer (Checkstyle-based scoring)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from sift.extract import Chunk
from sift.language import extract_chunks_for_file
from sift.scoring.checkstyle_bin import checkstyle_tools_available
from sift.scoring.lint_java import JavaLintScorer

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "lint_java"
JAVA_TOOLS = checkstyle_tools_available()


@pytest.mark.skipif(not JAVA_TOOLS, reason="Java/Checkstyle not installed (see README)")
def test_prime_file_attributes_violations_to_chunk_line_ranges() -> None:
    """Violations in a chunk's line range reduce its score."""
    path = FIXTURES / "Violations.java"
    chunks = extract_chunks_for_file(path, relative_to=FIXTURES)
    dirty = next(chunk for chunk in chunks if chunk.function_name == "Violations.messy")

    scorer = JavaLintScorer()
    scorer.prime_file(path, "Violations.java")

    assert scorer.score(dirty) < 100.0


@pytest.mark.skipif(not JAVA_TOOLS, reason="Java/Checkstyle not installed (see README)")
def test_prime_file_deducts_ten_points_per_violation() -> None:
    """Each violation in a chunk's line range costs 10 points off a 100 baseline."""
    path = FIXTURES / "Violations.java"
    chunks = extract_chunks_for_file(path, relative_to=FIXTURES)
    dirty = next(chunk for chunk in chunks if chunk.function_name == "Violations.messy")

    scorer = JavaLintScorer()
    scorer.prime_file(path, "Violations.java")

    cached = scorer._violation_lines_by_file["Violations.java"]
    in_range = [line for line in cached if dirty.start_line <= line <= dirty.end_line]
    expected = max(0.0, 100.0 - 10.0 * len(in_range))
    assert scorer.score(dirty) == expected
    assert len(in_range) >= 2


@pytest.mark.skipif(not JAVA_TOOLS, reason="Java/Checkstyle not installed (see README)")
def test_score_raises_without_prime_file() -> None:
    chunk = Chunk(
        code="public int sample() { return 0; }\n",
        file="Violations.java",
        function_name="Violations.sample",
        start_line=1,
        end_line=1,
    )
    scorer = JavaLintScorer()

    with pytest.raises(RuntimeError, match="prime_file"):
        scorer.score(chunk)


def test_prime_file_raises_when_checkstyle_missing(tmp_path: Path) -> None:
    fake_file = tmp_path / "Sample.java"
    fake_file.write_text("public class Sample { int noop() { return 1; } }\n", encoding="utf-8")

    scorer = JavaLintScorer()
    with patch(
        "sift.scoring.lint_java.require_checkstyle_jar",
        side_effect=RuntimeError("curl"),
    ):
        with pytest.raises(RuntimeError, match="curl"):
            scorer.prime_file(fake_file, "Sample.java")


@pytest.mark.skipif(not JAVA_TOOLS, reason="Java/Checkstyle not installed (see README)")
def test_scorer_name_matches_python_lint_scorer() -> None:
    assert JavaLintScorer().name == "lint"
