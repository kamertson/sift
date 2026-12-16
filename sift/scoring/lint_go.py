"""Lint-based quality scorer using golangci-lint for Go packages."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from sift.extract import Chunk
from sift.scoring.base import Scorer
from sift.scoring.go_bin import find_go_module_root, require_golangci_lint_bin

# Each violation knocks this many points off a perfect 100 baseline.
_POINTS_PER_VIOLATION = 10.0


class GoLintScorer(Scorer):
    """Score Go chunks by counting golangci-lint violations in their line ranges.

    Violations are collected by running ``golangci-lint`` once per *package
    directory* via :meth:`prime_package`, then attributing each diagnostic to
    chunks by matching ``Chunk.file`` and checking whether the issue's line
    falls within ``[start_line, end_line]``.

    Package-level analysis is required: several golangci-lint linters (notably
    ``typecheck``) need full package compilation context, imports, and sibling
    files — running per-file or per-chunk would produce misleading results.

    There is **no** isolated-snippet fallback. Callers MUST call
    :meth:`prime_package` before :meth:`score`; otherwise :meth:`score` raises
    :class:`RuntimeError`.
    """

    def __init__(self, *, points_per_violation: float = _POINTS_PER_VIOLATION) -> None:
        self._points_per_violation = points_per_violation
        self._violation_lines_by_file: dict[str, list[int]] = {}
        self._primed_files: set[str] = set()

    @property
    def name(self) -> str:
        return "lint"

    def prime_package(
        self,
        package_dir: Path,
        scan_root: Path,
        package_files: list[Path],
    ) -> None:
        """Run golangci-lint once on a package directory and cache issue lines.

        Args:
            package_dir: Absolute path to the Go package directory.
            scan_root: Scan root used to normalize issue paths to ``Chunk.file``.
            package_files: Go files in this package (used to mark files primed).

        Raises:
            RuntimeError: If golangci-lint is not installed.
        """
        golangci_lint = require_golangci_lint_bin()
        module_root = find_go_module_root(package_dir) or scan_root
        try:
            rel_package = package_dir.resolve().relative_to(module_root.resolve())
        except ValueError:
            rel_package = package_dir.resolve().relative_to(scan_root.resolve())

        rel_posix = rel_package.as_posix()
        if rel_posix in (".", ""):
            package_arg = "./..."
        else:
            package_arg = f"./{rel_posix}/..."
        result = subprocess.run(
            [
                golangci_lint,
                "run",
                "--out-format",
                "json",
                package_arg,
            ],
            check=False,
            capture_output=True,
            text=True,
            cwd=module_root,
        )
        violations = self._parse_issues(result.stdout, scan_root=scan_root)
        for relative_path in violations:
            existing = self._violation_lines_by_file.setdefault(relative_path, [])
            existing.extend(violations[relative_path])

        for file_path in package_files:
            self._primed_files.add(str(file_path.relative_to(scan_root)))

    def score(self, chunk: Chunk) -> float:
        """Return a ``0–100`` lint quality score for *chunk*."""
        if chunk.file not in self._primed_files:
            raise RuntimeError(
                f"GoLintScorer: file {chunk.file!r} was not primed. "
                "Call prime_package() before score()."
            )

        cached_lines = self._violation_lines_by_file.get(chunk.file, [])
        violation_count = sum(
            1 for line in cached_lines if chunk.start_line <= line <= chunk.end_line
        )
        return max(0.0, 100.0 - (violation_count * self._points_per_violation))

    @staticmethod
    def _parse_issues(stdout: str, *, scan_root: Path) -> dict[str, list[int]]:
        """Parse golangci-lint JSON into relative-file → violation lines."""
        if not stdout.strip():
            return {}
        try:
            payload = json.loads(stdout)
        except json.JSONDecodeError:
            return {}

        issues = payload.get("Issues")
        if not isinstance(issues, list):
            return {}

        violations: dict[str, list[int]] = {}
        scan_root = scan_root.resolve()
        for issue in issues:
            if not isinstance(issue, dict):
                continue
            pos = issue.get("Pos")
            if not isinstance(pos, dict):
                continue
            filename = pos.get("Filename")
            line = pos.get("Line")
            if not isinstance(filename, str) or not isinstance(line, int):
                continue
            path = Path(filename)
            if path.is_absolute():
                try:
                    relative = str(path.resolve().relative_to(scan_root))
                except ValueError:
                    continue
            else:
                relative = filename.lstrip("./")
            violations.setdefault(relative, []).append(line)
        return violations
