"""Complexity-based quality scorer using ESLint's built-in complexity rule."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

from sift.extract import Chunk
from sift.scoring.base import Scorer
from sift.scoring.eslint_bin import REPO_ROOT, require_eslint_bin

# Heuristic shared with ComplexityScorer._cyclomatic_score:
# CC 1 → 100, CC 10 → ~10, CC ≥ 11 → approaching 0.
_COMPLEXITY_MESSAGE_RE = re.compile(r"complexity of (\d+)", re.IGNORECASE)
_COMPLEXITY_CONFIG = REPO_ROOT / "eslint.complexity.config.js"


class JsComplexityScorer(Scorer):
    """Score JS/TS chunks using ESLint's cyclomatic-complexity rule.

    ESLint's ``complexity`` rule only emits when a function exceeds a configured
    threshold. This scorer therefore runs ESLint with a dedicated config
    (``eslint.complexity.config.js``) that sets the threshold to ``0``, forcing
    every function to report its actual complexity in the diagnostic message
    (e.g. ``Function 'foo' has a complexity of 6. Maximum allowed is 0.``).

    Complexity values are collected once per *whole file* via :meth:`prime_file`,
    keyed by the function declaration line ESLint reports, then attributed to
    whichever chunk's ``[start_line, end_line]`` range contains that line.

    Callers SHOULD call :meth:`prime_file` for a chunk's file before calling
    :meth:`score`. Unprimed files (or chunks whose declaration line was not
    found in the cache) fall back to running ESLint on an isolated snippet,
    which is less accurate when surrounding module context matters but keeps
    the scorer usable standalone in unit tests.

    The ESLint binary is resolved from ``node_modules/.bin/eslint`` at the
    Sift repository root. If ``node_modules`` is missing, :meth:`prime_file`
    raises :class:`RuntimeError` rather than silently falling back to a global
    or auto-fetched ESLint.
    """

    def __init__(self) -> None:
        self._complexity_by_file: dict[str, dict[int, int]] = {}

    @property
    def name(self) -> str:
        return "complexity"

    def prime_file(self, file_path: Path, relative_path: str) -> None:
        """Run ESLint complexity extraction and cache line → complexity values.

        Args:
            file_path: Absolute (or otherwise runnable) path to the real
                source file on disk — NOT a temp copy of an isolated chunk.
            relative_path: Key to cache under; should match ``Chunk.file`` for
                chunks extracted from this file so :meth:`score` can find it.

        Raises:
            RuntimeError: If the pinned local ESLint binary is not installed.
        """
        eslint = require_eslint_bin()
        self._complexity_by_file[relative_path] = self._run_eslint_get_complexity(
            eslint, file_path
        )

    def score(self, chunk: Chunk) -> float:
        """Return a ``0–100`` complexity quality score for *chunk*."""
        cached = self._complexity_by_file.get(chunk.file)
        if cached is not None:
            matches = [
                complexity
                for line, complexity in cached.items()
                if chunk.start_line <= line <= chunk.end_line
            ]
            if matches:
                # Normally exactly one declaration line; take max if multiple.
                return _cyclomatic_score(max(matches))
            # File was primed but this chunk's declaration wasn't found —
            # fall back to an isolated re-run rather than inventing a score.
            return _cyclomatic_score(self._complexity_isolated(chunk))

        # Fallback for chunks scored without a prior prime_file() call.
        return _cyclomatic_score(self._complexity_isolated(chunk))

    def _run_eslint_get_complexity(self, eslint: Path, path: Path) -> dict[int, int]:
        """Run ESLint complexity config on *path* and return line → complexity."""
        result = subprocess.run(
            [
                str(eslint),
                "--config",
                str(_COMPLEXITY_CONFIG),
                "--format",
                "json",
                path.name,
            ],
            check=False,
            capture_output=True,
            text=True,
            cwd=path.parent,
        )
        return self._parse_complexity_results(result.stdout)

    def _complexity_isolated(self, chunk: Chunk) -> int:
        """Fallback: extract complexity from a bare snippet with no file context.

        Less accurate than whole-file priming when surrounding scope matters,
        but keeps the scorer usable when no file has been primed (or when a
        primed file somehow lacks a matching declaration line).
        """
        eslint = require_eslint_bin()
        suffix = Path(chunk.file).suffix.lower()
        if suffix not in {".js", ".jsx", ".ts", ".tsx"}:
            suffix = ".js"

        with tempfile.TemporaryDirectory(prefix="sift-eslint-", dir=REPO_ROOT) as tmp:
            path = Path(tmp) / f"chunk{suffix}"
            path.write_text(chunk.code, encoding="utf-8")
            result = subprocess.run(
                [
                    str(eslint),
                    "--config",
                    str(_COMPLEXITY_CONFIG),
                    "--format",
                    "json",
                    str(path),
                ],
                check=False,
                capture_output=True,
                text=True,
                cwd=REPO_ROOT,
            )
        values = list(self._parse_complexity_results(result.stdout).values())
        if not values:
            # No complexity message parsed — treat as simplest possible function.
            return 1
        return max(values)

    @staticmethod
    def _parse_complexity_results(stdout: str) -> dict[int, int]:
        """Parse ESLint JSON into a mapping of declaration line → complexity."""
        if not stdout.strip():
            return {}
        try:
            file_results = json.loads(stdout)
        except json.JSONDecodeError:
            return {}
        if not isinstance(file_results, list):
            return {}

        complexity_by_line: dict[int, int] = {}
        for file_result in file_results:
            if not isinstance(file_result, dict):
                continue
            messages = file_result.get("messages")
            if not isinstance(messages, list):
                continue
            for message in messages:
                if not isinstance(message, dict):
                    continue
                # Dedicated config only enables `complexity`; ignore any other noise.
                if message.get("ruleId") != "complexity":
                    continue
                line = message.get("line")
                text = message.get("message")
                if not isinstance(line, int) or not isinstance(text, str):
                    continue
                match = _COMPLEXITY_MESSAGE_RE.search(text)
                if not match:
                    continue
                complexity_by_line[line] = int(match.group(1))
        return complexity_by_line


def _cyclomatic_score(complexity: int) -> float:
    """Map cyclomatic complexity to ``0–100`` (lower complexity → higher)."""
    return _clamp(110.0 - (complexity * 10.0))


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))
