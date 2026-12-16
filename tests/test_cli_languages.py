"""CLI scan tests for multi-language extraction and language-specific scoring."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from sift.cli import main
from sift.extract import Chunk
from sift.scoring.checkstyle_bin import checkstyle_tools_available
from sift.scoring.complexity_go import GoComplexityScorer
from sift.scoring.complexity_java import JavaComplexityScorer
from sift.scoring.eslint_bin import ESLINT_BIN, REPO_ROOT
from sift.scoring.go_bin import go_tools_available
from sift.scoring.lint_go import GoLintScorer
from sift.scoring.lint_java import JavaLintScorer

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "sample_repo_mixed"
MISSING_ESLINT = REPO_ROOT / "node_modules" / ".bin" / "eslint-does-not-exist"
GO_TOOLS = go_tools_available()
JAVA_TOOLS = checkstyle_tools_available()


def test_scan_default_python_only_scores_python_only(tmp_path: Path) -> None:
    """Default scan (no --languages) scores Python only; JS file is ignored."""
    repo = tmp_path / "mixed"
    shutil.copytree(FIXTURES, repo)
    out = tmp_path / "out"

    result = CliRunner().invoke(main, ["scan", str(repo), "-o", str(out)])

    assert result.exit_code == 0, result.output
    assert "Scored 2 chunk(s)." in result.output

    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    assert report["total_chunks"] == 2

    records = [
        json.loads(line)
        for line in (out / "dataset.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert all(record["file"].endswith(".py") for record in records)
    assert {record["function_name"] for record in records} == {"add", "clamp"}


@pytest.mark.skipif(not ESLINT_BIN.is_file(), reason="ESLint not installed (run npm install)")
def test_scan_routes_scorers_by_language(tmp_path: Path) -> None:
    """Python scorers score .py chunks; JS scorers score .js chunks — never crossed."""
    repo = tmp_path / "mixed"
    shutil.copytree(FIXTURES, repo)
    out = tmp_path / "out"

    scored_by_language: list[tuple[str, set[str]]] = []
    python_primed: list[str] = []
    js_lint_primed: list[str] = []
    js_complexity_primed: list[str] = []

    real_aggregate = __import__("sift.scoring", fromlist=["aggregate_scores"]).aggregate_scores

    def tracking_aggregate(chunk: Chunk, scorers, weights=None):
        scorer_names = {type(s).__name__ for s in scorers}
        scored_by_language.append((chunk.file, scorer_names))
        if chunk.file.endswith(".py"):
            assert scorer_names == {"ComplexityScorer", "LintScorer"}, (
                f"Python chunk got wrong scorers: {scorer_names}"
            )
        elif chunk.file.endswith(".js"):
            assert scorer_names == {"JsComplexityScorer", "JsLintScorer"}, (
                f"JS chunk got wrong scorers: {scorer_names}"
            )
        else:
            raise AssertionError(f"unexpected chunk file: {chunk.file}")
        return real_aggregate(chunk, scorers, weights)

    with (
        patch("sift.cli.aggregate_scores", side_effect=tracking_aggregate) as mock_aggregate,
        patch("sift.cli.LintScorer.prime_file", autospec=True) as mock_py_lint_prime,
        patch("sift.cli.JsLintScorer.prime_file", autospec=True) as mock_js_lint_prime,
        patch("sift.cli.JsComplexityScorer.prime_file", autospec=True) as mock_js_cc_prime,
    ):
        def tracking_py_lint_prime(self, file_path: Path, relative_path: str) -> None:
            python_primed.append(relative_path)
            assert str(file_path).endswith(".py")

        def tracking_js_lint_prime(self, file_path: Path, relative_path: str) -> None:
            js_lint_primed.append(relative_path)
            assert str(file_path).endswith(".js")

        def tracking_js_cc_prime(self, file_path: Path, relative_path: str) -> None:
            js_complexity_primed.append(relative_path)
            assert str(file_path).endswith(".js")

        mock_py_lint_prime.side_effect = tracking_py_lint_prime
        mock_js_lint_prime.side_effect = tracking_js_lint_prime
        mock_js_cc_prime.side_effect = tracking_js_cc_prime

        result = CliRunner().invoke(
            main,
            [
                "scan",
                str(repo),
                "-o",
                str(out),
                "--languages",
                "python,javascript",
            ],
        )

    assert result.exit_code == 0, result.output
    assert mock_aggregate.call_count == 4
    assert python_primed == ["math_utils.py"]
    assert js_lint_primed == ["math_utils.js"]
    assert js_complexity_primed == ["math_utils.js"]

    py_calls = [item for item in scored_by_language if item[0].endswith(".py")]
    js_calls = [item for item in scored_by_language if item[0].endswith(".js")]
    assert len(py_calls) == 2
    assert len(js_calls) == 2


@pytest.mark.skipif(not ESLINT_BIN.is_file(), reason="ESLint not installed (run npm install)")
def test_scan_scores_js_chunks_in_ranked_dataset(tmp_path: Path) -> None:
    """Mixed scan end-to-end: JS chunks land in dataset.jsonl with real scores."""
    repo = tmp_path / "mixed"
    shutil.copytree(FIXTURES, repo)
    out = tmp_path / "out"

    result = CliRunner().invoke(
        main,
        ["scan", str(repo), "-o", str(out), "--languages", "python,javascript"],
    )

    assert result.exit_code == 0, result.output
    assert "Scored 4 chunk(s)." in result.output

    records = [
        json.loads(line)
        for line in (out / "dataset.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(records) == 4

    js_records = [record for record in records if record["file"].endswith(".js")]
    py_records = [record for record in records if record["file"].endswith(".py")]
    assert len(js_records) == 2
    assert len(py_records) == 2
    assert {record["function_name"] for record in js_records} == {"multiply", "double"}
    assert {record["function_name"] for record in py_records} == {"add", "clamp"}

    for record in js_records:
        assert 0.0 <= record["complexity_score"] <= 100.0
        assert 0.0 <= record["lint_score"] <= 100.0
        assert 0.0 <= record["final_score"] <= 100.0
        assert record["complexity_score"] == 100.0  # trivial one-liner functions
        # Top-level unexported functions trigger no-unused-vars in eslint:recommended.
        assert record["lint_score"] < 100.0


def test_scan_js_fails_loudly_when_eslint_missing(tmp_path: Path) -> None:
    """Missing node_modules/eslint must abort the scan with install instructions."""
    repo = tmp_path / "mixed"
    shutil.copytree(FIXTURES, repo)
    out = tmp_path / "out"

    with patch("sift.scoring.eslint_bin.ESLINT_BIN", MISSING_ESLINT):
        result = CliRunner().invoke(
            main,
            ["scan", str(repo), "-o", str(out), "--languages", "python,javascript"],
        )

    assert result.exit_code != 0
    assert "npm install" in str(result.exception)


@pytest.mark.skipif(not GO_TOOLS, reason="Go tools not installed (see README)")
def test_scan_routes_go_scorers_by_language(tmp_path: Path) -> None:
    """Go scorers score .go chunks only; Python/JS scorers never see Go chunks."""
    repo = tmp_path / "mixed"
    shutil.copytree(FIXTURES, repo)
    out = tmp_path / "out"

    scored_by_language: list[tuple[str, set[str]]] = []
    go_lint_primed: list[Path] = []
    go_complexity_primed: list[str] = []

    real_aggregate = __import__("sift.scoring", fromlist=["aggregate_scores"]).aggregate_scores
    real_go_lint_prime = GoLintScorer.prime_package
    real_go_cc_prime = GoComplexityScorer.prime_file

    def tracking_aggregate(chunk: Chunk, scorers, weights=None):
        scorer_names = {type(s).__name__ for s in scorers}
        scored_by_language.append((chunk.file, scorer_names))
        if chunk.file.endswith(".go"):
            assert scorer_names == {"GoComplexityScorer", "GoLintScorer"}, (
                f"Go chunk got wrong scorers: {scorer_names}"
            )
        else:
            raise AssertionError(f"unexpected chunk file in go-only scan: {chunk.file}")
        return real_aggregate(chunk, scorers, weights)

    with (
        patch("sift.cli.aggregate_scores", side_effect=tracking_aggregate) as mock_aggregate,
        patch.object(GoLintScorer, "prime_package", autospec=True) as mock_go_lint_prime,
        patch.object(GoComplexityScorer, "prime_file", autospec=True) as mock_go_cc_prime,
    ):
        def tracking_go_lint_prime(self, package_dir: Path, scan_root: Path, package_files):
            go_lint_primed.append(package_dir)
            assert all(str(path).endswith(".go") for path in package_files)
            return real_go_lint_prime(self, package_dir, scan_root, package_files)

        def tracking_go_cc_prime(self, file_path: Path, relative_path: str) -> None:
            go_complexity_primed.append(relative_path)
            assert str(file_path).endswith(".go")
            return real_go_cc_prime(self, file_path, relative_path)

        mock_go_lint_prime.side_effect = tracking_go_lint_prime
        mock_go_cc_prime.side_effect = tracking_go_cc_prime

        result = CliRunner().invoke(
            main,
            ["scan", str(repo), "-o", str(out), "--languages", "go"],
        )

    assert result.exit_code == 0, result.output
    assert mock_aggregate.call_count == 1
    assert len(go_lint_primed) == 1
    assert go_complexity_primed == ["math_utils.go"]


@pytest.mark.skipif(not GO_TOOLS, reason="Go tools not installed (see README)")
def test_scan_scores_go_chunks_in_ranked_dataset(tmp_path: Path) -> None:
    """Go-only scan end-to-end: chunks land in dataset.jsonl with real scores."""
    repo = tmp_path / "mixed"
    shutil.copytree(FIXTURES, repo)
    out = tmp_path / "out"

    result = CliRunner().invoke(main, ["scan", str(repo), "-o", str(out), "--languages", "go"])

    assert result.exit_code == 0, result.output
    assert "Scored 1 chunk(s)." in result.output

    records = [
        json.loads(line)
        for line in (out / "dataset.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(records) == 1
    assert records[0]["file"].endswith(".go")
    assert records[0]["function_name"] == "triple"
    assert 0.0 <= records[0]["complexity_score"] <= 100.0
    assert 0.0 <= records[0]["lint_score"] <= 100.0
    assert 0.0 <= records[0]["final_score"] <= 100.0


def test_scan_go_fails_loudly_when_golangci_lint_missing(tmp_path: Path) -> None:
    """Missing golangci-lint must abort the scan with install instructions."""
    repo = tmp_path / "mixed"
    shutil.copytree(FIXTURES, repo)
    out = tmp_path / "out"

    with patch(
        "sift.scoring.lint_go.require_golangci_lint_bin",
        side_effect=RuntimeError("go install github.com/golangci/golangci-lint/..."),
    ):
        result = CliRunner().invoke(
            main,
            ["scan", str(repo), "-o", str(out), "--languages", "go"],
        )

    assert result.exit_code != 0
    assert "go install" in str(result.exception)


@pytest.mark.skipif(not JAVA_TOOLS, reason="Java/Checkstyle not installed (see README)")
def test_scan_routes_java_scorers_by_language(tmp_path: Path) -> None:
    """Java scorers score .java chunks only."""
    repo = tmp_path / "mixed"
    shutil.copytree(FIXTURES, repo)
    out = tmp_path / "out"

    scored_by_language: list[tuple[str, set[str]]] = []
    java_lint_batches: list[list[str]] = []
    java_complexity_batches: list[list[str]] = []

    real_aggregate = __import__("sift.scoring", fromlist=["aggregate_scores"]).aggregate_scores
    real_java_lint_prime = JavaLintScorer.prime_files
    real_java_cc_prime = JavaComplexityScorer.prime_files

    def tracking_aggregate(chunk: Chunk, scorers, weights=None):
        scorer_names = {type(s).__name__ for s in scorers}
        scored_by_language.append((chunk.file, scorer_names))
        if chunk.file.endswith(".java"):
            assert scorer_names == {"JavaComplexityScorer", "JavaLintScorer"}, (
                f"Java chunk got wrong scorers: {scorer_names}"
            )
        else:
            raise AssertionError(f"unexpected chunk file in java-only scan: {chunk.file}")
        return real_aggregate(chunk, scorers, weights)

    with (
        patch("sift.cli.aggregate_scores", side_effect=tracking_aggregate) as mock_aggregate,
        patch.object(JavaLintScorer, "prime_files", autospec=True) as mock_java_lint_prime,
        patch.object(JavaComplexityScorer, "prime_files", autospec=True) as mock_java_cc_prime,
    ):
        def tracking_java_lint_prime(self, scan_root: Path, file_paths: list[Path]) -> None:
            java_lint_batches.append([path.name for path in file_paths])
            assert all(str(path).endswith(".java") for path in file_paths)
            return real_java_lint_prime(self, scan_root, file_paths)

        def tracking_java_cc_prime(self, scan_root: Path, file_paths: list[Path]) -> None:
            java_complexity_batches.append([path.name for path in file_paths])
            assert all(str(path).endswith(".java") for path in file_paths)
            return real_java_cc_prime(self, scan_root, file_paths)

        mock_java_lint_prime.side_effect = tracking_java_lint_prime
        mock_java_cc_prime.side_effect = tracking_java_cc_prime

        result = CliRunner().invoke(
            main,
            ["scan", str(repo), "-o", str(out), "--languages", "java"],
        )

    assert result.exit_code == 0, result.output
    assert mock_aggregate.call_count == 1
    assert java_lint_batches == [["MathUtils.java"]]
    assert java_complexity_batches == [["MathUtils.java"]]



@pytest.mark.skipif(not JAVA_TOOLS, reason="Java/Checkstyle not installed (see README)")
def test_scan_scores_java_chunks_in_ranked_dataset(tmp_path: Path) -> None:
    """Java-only scan end-to-end: chunks land in dataset.jsonl with real scores."""
    repo = tmp_path / "mixed"
    shutil.copytree(FIXTURES, repo)
    out = tmp_path / "out"

    result = CliRunner().invoke(main, ["scan", str(repo), "-o", str(out), "--languages", "java"])

    assert result.exit_code == 0, result.output
    assert "Scored 1 chunk(s)." in result.output

    records = [
        json.loads(line)
        for line in (out / "dataset.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert len(records) == 1
    assert records[0]["file"].endswith(".java")
    assert records[0]["function_name"] == "MathUtils.triple"
    assert 0.0 <= records[0]["complexity_score"] <= 100.0
    assert 0.0 <= records[0]["lint_score"] <= 100.0
    assert 0.0 <= records[0]["final_score"] <= 100.0


def test_scan_java_fails_loudly_when_checkstyle_missing(tmp_path: Path) -> None:
    """Missing Checkstyle must abort the scan with install instructions."""
    repo = tmp_path / "mixed"
    shutil.copytree(FIXTURES, repo)
    out = tmp_path / "out"

    with patch(
        "sift.scoring.lint_java.require_checkstyle_jar",
        side_effect=RuntimeError("curl ... checkstyle"),
    ):
        result = CliRunner().invoke(
            main,
            ["scan", str(repo), "-o", str(out), "--languages", "java"],
        )

    assert result.exit_code != 0
    assert "checkstyle" in str(result.exception).lower() or "curl" in str(result.exception)


