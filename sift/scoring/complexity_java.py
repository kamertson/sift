"""Complexity-based quality scorer using Checkstyle CyclomaticComplexity for Java."""

from __future__ import annotations

import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from sift.extract import Chunk
from sift.scoring.base import Scorer
from sift.scoring.checkstyle_bin import (
    COMPLEXITY_CONFIG,
    require_checkstyle_jar,
    require_java_bin,
)

# Message shape: "Cyclomatic Complexity is 4 (max allowed is 0)."
_COMPLEXITY_MESSAGE_RE = re.compile(
    r"Cyclomatic Complexity is (\d+)",
    re.IGNORECASE,
)

# Cap argv length: one Checkstyle JVM per batch instead of per file.
_CHECKSTYLE_BATCH_SIZE = 100


class JavaComplexityScorer(Scorer):
    """Score Java chunks using Checkstyle cyclomatic complexity.

    Checkstyle's ``CyclomaticComplexity`` check only emits when complexity
    exceeds a configured ``max``. This scorer therefore runs Checkstyle with
    ``checkstyle.complexity.xml``, which sets ``max`` to ``0``, forcing every
    method/constructor to report its actual complexity (same threshold-forcing
    trick as the JS ESLint complexity scorer).

    Prefer :meth:`prime_files` (one JVM per batch of files). :meth:`prime_file`
    remains for single-file tests. Values are keyed by declaration line, then
    attributed to chunks whose ``[start_line, end_line]`` contains that line.

    There is **no** isolated-snippet fallback. Callers MUST prime before
    :meth:`score`; otherwise :meth:`score` raises.
    """

    def __init__(self) -> None:
        self._complexity_by_file: dict[str, dict[int, int]] = {}
        self._primed_files: set[str] = set()

    @property
    def name(self) -> str:
        return "complexity"

    def prime_file(self, file_path: Path, relative_path: str) -> None:
        """Run Checkstyle on a single file (thin wrapper around :meth:`prime_files`)."""
        # relative_path is ignored in favor of path-relative resolution in prime_files;
        # keep the signature for CLI/test symmetry with other language scorers.
        del relative_path
        self.prime_files(file_path.parent, [file_path])

    def prime_files(self, scan_root: Path, file_paths: list[Path]) -> None:
        """Run Checkstyle once per batch and cache line → complexity per relative path."""
        if not file_paths:
            return
        java = require_java_bin()
        jar = require_checkstyle_jar()
        resolved_root = scan_root.resolve()
        relative_by_resolved = {
            path.resolve(): str(path.resolve().relative_to(resolved_root))
            for path in file_paths
        }

        for index in range(0, len(file_paths), _CHECKSTYLE_BATCH_SIZE):
            batch = file_paths[index : index + _CHECKSTYLE_BATCH_SIZE]
            by_relative = self._run_checkstyle_batch(java, jar, batch, relative_by_resolved)
            for relative_path, by_line in by_relative.items():
                existing = self._complexity_by_file.setdefault(relative_path, {})
                for line, complexity in by_line.items():
                    previous = existing.get(line)
                    existing[line] = (
                        complexity if previous is None else max(previous, complexity)
                    )

        for path in file_paths:
            self._primed_files.add(str(path.resolve().relative_to(resolved_root)))

    def score(self, chunk: Chunk) -> float:
        """Return a ``0–100`` complexity quality score for *chunk*."""
        if chunk.file not in self._primed_files:
            raise RuntimeError(
                f"JavaComplexityScorer: file {chunk.file!r} was not primed. "
                "Call prime_files()/prime_file() before score()."
            )

        cached = self._complexity_by_file.get(chunk.file, {})
        matches = [
            complexity
            for line, complexity in cached.items()
            if chunk.start_line <= line <= chunk.end_line
        ]
        if not matches:
            raise RuntimeError(
                f"JavaComplexityScorer: no complexity data for {chunk.function_name!r} "
                f"in {chunk.file!r} (lines {chunk.start_line}-{chunk.end_line})."
            )
        return _cyclomatic_score(max(matches))

    def _run_checkstyle_batch(
        self,
        java: str,
        jar: Path,
        paths: list[Path],
        relative_by_resolved: dict[Path, str],
    ) -> dict[str, dict[int, int]]:
        """Run Checkstyle on *paths* and return relative path → line → complexity."""
        # Write XML to a temp file: large reports truncate on stdout pipes, and
        # Checkstyle may abort mid-stream on files like module-info.java.
        with tempfile.NamedTemporaryFile(
            prefix="sift-checkstyle-cc-",
            suffix=".xml",
            delete=False,
        ) as handle:
            report_path = Path(handle.name)
        try:
            subprocess.run(
                [
                    java,
                    "-jar",
                    str(jar),
                    "-c",
                    str(COMPLEXITY_CONFIG),
                    "-f",
                    "xml",
                    "-o",
                    str(report_path),
                    *[str(path) for path in paths],
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            xml_text = report_path.read_text(encoding="utf-8", errors="replace")
        finally:
            report_path.unlink(missing_ok=True)
        return self._parse_complexity_xml(xml_text, relative_by_resolved)

    def _parse_complexity_xml(
        self,
        xml_text: str,
        relative_by_resolved: dict[Path, str],
    ) -> dict[str, dict[int, int]]:
        """Parse Checkstyle XML into relative path → declaration line → complexity."""
        root = _parse_checkstyle_xml(xml_text)
        if root is None:
            return {}

        by_file: dict[str, dict[int, int]] = {}
        for file_el in root.findall("file"):
            raw_name = file_el.get("name")
            if not raw_name:
                continue
            relative = relative_by_resolved.get(Path(raw_name).resolve())
            if relative is None:
                # Checkstyle may emit absolute paths that still match after resolve.
                continue
            by_line = by_file.setdefault(relative, {})
            for error in file_el.findall("error"):
                source = error.get("source") or ""
                if "CyclomaticComplexity" not in source:
                    continue
                message = error.get("message") or ""
                match = _COMPLEXITY_MESSAGE_RE.search(message)
                if not match:
                    continue
                line_raw = error.get("line")
                if not line_raw:
                    continue
                try:
                    line = int(line_raw)
                    complexity = int(match.group(1))
                except ValueError:
                    continue
                previous = by_line.get(line)
                by_line[line] = complexity if previous is None else max(previous, complexity)
        return by_file


def _parse_checkstyle_xml(xml_text: str) -> ET.Element | None:
    """Parse Checkstyle XML, recovering truncated reports when possible."""
    if not xml_text.strip():
        return None
    try:
        return ET.fromstring(xml_text)
    except ET.ParseError:
        end = xml_text.rfind("</file>")
        if end == -1:
            return None
        clipped = xml_text[: end + len("</file>")] + "</checkstyle>"
        try:
            return ET.fromstring(clipped)
        except ET.ParseError:
            return None


def _cyclomatic_score(complexity: int) -> float:
    """Map cyclomatic complexity to a 0–100 quality score (higher is better)."""
    return float(max(0, min(100, 110 - complexity * 10)))

