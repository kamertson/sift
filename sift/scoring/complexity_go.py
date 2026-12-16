"""Complexity-based quality scorer using gocyclo for Go."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from sift.extract import Chunk
from sift.scoring.base import Scorer
from sift.scoring.go_bin import require_gocyclo_bin

# gocyclo output: "<complexity> <package> <function> <file:line:column>"
_GOCYCLO_LINE_RE = re.compile(
    r"^\s*(\d+)\s+\S+\s+(.+)\s+([^:\s]+):(\d+):\d+\s*$",
    re.MULTILINE,
)


class GoComplexityScorer(Scorer):
    """Score Go chunks using gocyclo cyclomatic complexity per file.

    Complexity values are collected once per *whole file* via
    :meth:`prime_file`, keyed by the function declaration line gocyclo
    reports, then attributed to whichever chunk's ``[start_line, end_line]``
    range contains that line.

    Unlike JS/TS scorers, there is **no** isolated-snippet fallback: a bare
    Go function without its package declaration cannot be analyzed reliably.
    Callers MUST call :meth:`prime_file` before :meth:`score`; otherwise
    :meth:`score` raises :class:`RuntimeError`.
    """

    def __init__(self) -> None:
        self._complexity_by_file: dict[str, dict[int, int]] = {}
        self._primed_files: set[str] = set()

    @property
    def name(self) -> str:
        return "complexity"

    def prime_file(self, file_path: Path, relative_path: str) -> None:
        """Run gocyclo on the real file and cache line → complexity values.

        Args:
            file_path: Absolute path to the Go source file on disk.
            relative_path: Key to cache under; should match ``Chunk.file``.

        Raises:
            RuntimeError: If gocyclo is not installed.
        """
        gocyclo = require_gocyclo_bin()
        self._complexity_by_file[relative_path] = self._run_gocyclo(gocyclo, file_path)
        self._primed_files.add(relative_path)

    def score(self, chunk: Chunk) -> float:
        """Return a ``0–100`` complexity quality score for *chunk*."""
        if chunk.file not in self._primed_files:
            raise RuntimeError(
                f"GoComplexityScorer: file {chunk.file!r} was not primed. "
                "Call prime_file() before score()."
            )

        cached = self._complexity_by_file.get(chunk.file, {})
        matches = [
            complexity
            for line, complexity in cached.items()
            if chunk.start_line <= line <= chunk.end_line
        ]
        if not matches:
            raise RuntimeError(
                f"GoComplexityScorer: no complexity data for {chunk.function_name!r} "
                f"in {chunk.file!r} (lines {chunk.start_line}-{chunk.end_line})."
            )
        return _cyclomatic_score(max(matches))

    def _run_gocyclo(self, gocyclo: str, path: Path) -> dict[int, int]:
        """Run gocyclo on *path* and return declaration line → complexity."""
        result = subprocess.run(
            [gocyclo, str(path)],
            check=False,
            capture_output=True,
            text=True,
            cwd=path.parent,
        )
        return self._parse_gocyclo_output(result.stdout)

    @staticmethod
    def _parse_gocyclo_output(stdout: str) -> dict[int, int]:
        """Parse gocyclo plain-text output into line → complexity."""
        complexity_by_line: dict[int, int] = {}
        for match in _GOCYCLO_LINE_RE.finditer(stdout):
            complexity = int(match.group(1))
            line = int(match.group(4))
            complexity_by_line[line] = complexity
        return complexity_by_line


def _cyclomatic_score(complexity: int) -> float:
    """Map cyclomatic complexity to ``0–100`` (lower complexity → higher)."""
    return _clamp(110.0 - (complexity * 10.0))


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))
