"""Tests for JavaComplexityScorer (Checkstyle-based scoring)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from sift.extract import Chunk
from sift.language import extract_chunks_for_file
from sift.scoring.checkstyle_bin import checkstyle_tools_available, require_checkstyle_jar
from sift.scoring.complexity_java import JavaComplexityScorer

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "complexity_java"
JAVA_TOOLS = checkstyle_tools_available()


@pytest.mark.skipif(not JAVA_TOOLS, reason="Java/Checkstyle not installed (see README)")
def test_trivial_method_scores_100() -> None:
    """A branch-free method has complexity 1 and maps to score 100."""
    path = FIXTURES / "KnownComplexity.java"
    chunks = extract_chunks_for_file(path, relative_to=FIXTURES)
    simple = next(chunk for chunk in chunks if chunk.function_name == "KnownComplexity.simple")

    scorer = JavaComplexityScorer()
    scorer.prime_file(path, "KnownComplexity.java")

    assert scorer._complexity_by_file["KnownComplexity.java"][simple.start_line] == 1
    assert scorer.score(simple) == 100.0


@pytest.mark.skipif(not JAVA_TOOLS, reason="Java/Checkstyle not installed (see README)")
def test_branchy_method_has_exact_complexity_four() -> None:
    """Nested/else-if branches → complexity 4, score 70."""
    path = FIXTURES / "KnownComplexity.java"
    chunks = extract_chunks_for_file(path, relative_to=FIXTURES)
    branchy = next(chunk for chunk in chunks if chunk.function_name == "KnownComplexity.branchy")

    scorer = JavaComplexityScorer()
    scorer.prime_file(path, "KnownComplexity.java")

    assert scorer._complexity_by_file["KnownComplexity.java"][branchy.start_line] == 4
    assert scorer.score(branchy) == 70.0


@pytest.mark.skipif(not JAVA_TOOLS, reason="Java/Checkstyle not installed (see README)")
def test_score_raises_without_prime_file() -> None:
    """Java has no isolated-snippet fallback; score() requires prime_file()."""
    chunk = Chunk(
        code="public int noop() { return 1; }\n",
        file="KnownComplexity.java",
        function_name="KnownComplexity.noop",
        start_line=1,
        end_line=1,
    )
    scorer = JavaComplexityScorer()

    with pytest.raises(RuntimeError, match="prime_file"):
        scorer.score(chunk)


def test_prime_file_raises_when_checkstyle_missing(tmp_path: Path) -> None:
    """Missing Checkstyle must fail loudly, not silently return a score."""
    fake_file = tmp_path / "Sample.java"
    fake_file.write_text("public class Sample { int noop() { return 1; } }\n", encoding="utf-8")

    scorer = JavaComplexityScorer()
    with patch(
        "sift.scoring.complexity_java.require_checkstyle_jar",
        side_effect=RuntimeError("curl"),
    ):
        with pytest.raises(RuntimeError, match="curl"):
            scorer.prime_file(fake_file, "Sample.java")


@pytest.mark.skipif(not JAVA_TOOLS, reason="Java/Checkstyle not installed (see README)")
def test_scorer_name_matches_python_complexity_scorer() -> None:
    assert JavaComplexityScorer().name == "complexity"


@pytest.mark.skipif(not JAVA_TOOLS, reason="Java/Checkstyle not installed (see README)")
def test_require_checkstyle_jar_resolves() -> None:
    assert require_checkstyle_jar().is_file()
