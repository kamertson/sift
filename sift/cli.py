"""Click CLI entrypoint for Sift."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import click

from sift import __version__
from sift.compare import build_comparison_table, load_report
from sift.extract import is_test_chunk
from sift.ingest import ingest
from sift.language import extract_chunks_for_file
from sift.output import scored_chunk_from_scores, write_outputs
from sift.scoring import ComplexityScorer, LintScorer, aggregate_scores
from sift.scoring.complexity_go import GoComplexityScorer
from sift.scoring.complexity_java import JavaComplexityScorer
from sift.scoring.complexity_js import JsComplexityScorer
from sift.scoring.lint_go import GoLintScorer
from sift.scoring.lint_java import JavaLintScorer
from sift.scoring.lint_js import JsLintScorer

_LANGUAGE_CHOICES = ("python", "javascript", "typescript", "go", "java")
_JS_TS_SUFFIXES = frozenset({".js", ".jsx", ".ts", ".tsx"})


def _parse_languages(
    _ctx: click.Context,
    _param: click.Parameter,
    value: tuple[str, ...],
) -> set[str]:
    """Accept repeatable ``--languages`` flags and/or comma-separated values."""
    languages: set[str] = set()
    for item in value:
        for part in item.split(","):
            language = part.strip().lower()
            if not language:
                continue
            if language not in _LANGUAGE_CHOICES:
                raise click.BadParameter(
                    f"invalid language {language!r}; choose from {', '.join(_LANGUAGE_CHOICES)}"
                )
            languages.add(language)
    return languages or {"python"}


@click.group()
@click.version_option(__version__, prog_name="sift")
def main() -> None:
    """Sift — score Python, JavaScript/TypeScript, Go, and Java functions and curate ranked datasets."""


@main.command("scan")
@click.argument(
    "path",
    type=click.Path(exists=True, file_okay=False, dir_okay=True, path_type=Path),
)
@click.option(
    "--output-dir",
    "-o",
    type=click.Path(file_okay=False, dir_okay=True, path_type=Path),
    default=Path("."),
    show_default=True,
    help="Directory for dataset.jsonl and report.json.",
)
@click.option(
    "--include-tests",
    is_flag=True,
    default=False,
    help="Include test chunks in scoring instead of excluding them by default.",
)
@click.option(
    "--languages",
    "-L",
    multiple=True,
    default=("python",),
    show_default=True,
    callback=_parse_languages,
    help=(
        "Languages to extract and score (repeatable or comma-separated): "
        "python, javascript, typescript, go, java."
    ),
)
def scan(path: Path, output_dir: Path, include_tests: bool, languages: set[str]) -> None:
    """Scan PATH, score function chunks, and write ranked dataset outputs."""
    root, source_files = ingest(path, languages=languages)
    click.echo(f"Scanning {root} ({len(source_files)} source file(s))...")

    python_scorers = [ComplexityScorer(), LintScorer()]
    js_scorers = [JsComplexityScorer(), JsLintScorer()]
    go_scorers = [GoComplexityScorer(), GoLintScorer()]
    java_scorers = [JavaComplexityScorer(), JavaLintScorer()]
    python_lint_scorer = next(s for s in python_scorers if isinstance(s, LintScorer))
    js_lint_scorer = next(s for s in js_scorers if isinstance(s, JsLintScorer))
    js_complexity_scorer = next(s for s in js_scorers if isinstance(s, JsComplexityScorer))
    go_lint_scorer = next(s for s in go_scorers if isinstance(s, GoLintScorer))
    go_complexity_scorer = next(s for s in go_scorers if isinstance(s, GoComplexityScorer))
    java_lint_scorer = next(s for s in java_scorers if isinstance(s, JavaLintScorer))
    java_complexity_scorer = next(
        s for s in java_scorers if isinstance(s, JavaComplexityScorer)
    )

    # golangci-lint requires package-level priming before per-file scoring.
    go_files_by_package: dict[Path, list[Path]] = defaultdict(list)
    for file_path in source_files:
        if file_path.suffix.lower() == ".go":
            go_files_by_package[file_path.parent].append(file_path)

    for package_dir, package_files in go_files_by_package.items():
        go_lint_scorer.prime_package(package_dir, root, package_files)

    # Checkstyle is JVM-heavy; batch all Java files instead of one process per file.
    # Skip module-info.java — Checkstyle aborts the whole batch on those files.
    java_files = [
        path
        for path in source_files
        if path.suffix.lower() == ".java" and path.name != "module-info.java"
    ]
    if java_files:
        java_lint_scorer.prime_files(root, java_files)
        java_complexity_scorer.prime_files(root, java_files)

    scored = []
    excluded_test_chunks = 0

    for file_path in source_files:
        relative = str(file_path.relative_to(root))
        suffix = file_path.suffix.lower()

        if suffix == ".py":
            python_lint_scorer.prime_file(file_path, relative)
            file_scorers = python_scorers
        elif suffix in _JS_TS_SUFFIXES:
            js_lint_scorer.prime_file(file_path, relative)
            js_complexity_scorer.prime_file(file_path, relative)
            file_scorers = js_scorers
        elif suffix == ".go":
            go_complexity_scorer.prime_file(file_path, relative)
            file_scorers = go_scorers
        elif suffix == ".java":
            if file_path.name == "module-info.java":
                continue
            file_scorers = java_scorers
        else:
            continue

        for chunk in extract_chunks_for_file(file_path, relative_to=root):
            if not include_tests and is_test_chunk(chunk):
                excluded_test_chunks += 1
                continue
            scores = aggregate_scores(chunk, file_scorers)
            scored.append(scored_chunk_from_scores(chunk, scores))

    scored.sort(key=lambda item: item.final_score, reverse=True)
    dataset_path, report_path = write_outputs(
        scored,
        output_dir,
        test_chunks_excluded=excluded_test_chunks,
    )

    click.echo(f"Scored {len(scored)} chunk(s).")
    click.echo(f"Wrote {dataset_path}")
    click.echo(f"Wrote {report_path}")


@main.command("compare")
@click.argument("report_a", type=click.Path(exists=True, file_okay=True, dir_okay=False, path_type=Path))
@click.argument("report_b", type=click.Path(exists=True, file_okay=True, dir_okay=False, path_type=Path))
@click.option("--label-a", default=None, help="Label to use for the first report.")
@click.option("--label-b", default=None, help="Label to use for the second report.")
def compare(report_a: Path, report_b: Path, label_a: str | None, label_b: str | None) -> None:
    """Compare two report.json files side by side."""
    report_a_data = load_report(report_a)
    report_b_data = load_report(report_b)

    label_a_name = label_a or report_a.name
    label_b_name = label_b or report_b.name
    click.echo(build_comparison_table(report_a_data, report_b_data, label_a=label_a_name, label_b=label_b_name))


if __name__ == "__main__":
    main()
