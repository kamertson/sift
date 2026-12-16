"""Lint-based quality scorer using Checkstyle for Java."""

from __future__ import annotations

import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from sift.extract import Chunk
from sift.scoring.base import Scorer
from sift.scoring.checkstyle_bin import (
    LINT_CONFIG,
    require_checkstyle_jar,
    require_java_bin,
)

# Each violation knocks this many points off a perfect 100 baseline.
_POINTS_PER_VIOLATION = 10.0
_CHECKSTYLE_BATCH_SIZE = 100


class JavaLintScorer(Scorer):
    """Score Java chunks by counting Checkstyle violations in their line ranges.

    Prefer :meth:`prime_files` (one JVM per batch). Uses bundled
    ``checkstyle.lint.xml`` (defect/control-flow oriented, not google_checks).
    Metric checks are omitted — complexity is a separate signal.

    There is **no** isolated-snippet fallback. Callers MUST prime before
    :meth:`score`; otherwise :meth:`score` raises.
    """

    def __init__(self, *, points_per_violation: float = _POINTS_PER_VIOLATION) -> None:
        self._points_per_violation = points_per_violation
        self._violation_lines_by_file: dict[str, list[int]] = {}
        self._primed_files: set[str] = set()

    @property
    def name(self) -> str:
        return "lint"

    def prime_file(self, file_path: Path, relative_path: str) -> None:
        """Run Checkstyle on a single file (thin wrapper around :meth:`prime_files`)."""
        del relative_path
        self.prime_files(file_path.parent, [file_path])

    def prime_files(self, scan_root: Path, file_paths: list[Path]) -> None:
        """Run Checkstyle once per batch and cache violation lines per relative path."""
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
            for relative_path, lines in by_relative.items():
                existing = self._violation_lines_by_file.setdefault(relative_path, [])
                existing.extend(lines)

        for path in file_paths:
            self._primed_files.add(str(path.resolve().relative_to(resolved_root)))

    def score(self, chunk: Chunk) -> float:
        """Return a ``0–100`` lint quality score for *chunk*."""
        if chunk.file not in self._primed_files:
            raise RuntimeError(
                f"JavaLintScorer: file {chunk.file!r} was not primed. "
                "Call prime_files()/prime_file() before score()."
            )

        cached_lines = self._violation_lines_by_file.get(chunk.file, [])
        violation_count = sum(
            1 for line in cached_lines if chunk.start_line <= line <= chunk.end_line
        )
        return max(0.0, 100.0 - violation_count * self._points_per_violation)

    def _run_checkstyle_batch(
        self,
        java: str,
        jar: Path,
        paths: list[Path],
        relative_by_resolved: dict[Path, str],
    ) -> dict[str, list[int]]:
        """Run Checkstyle lint config on *paths* and return relative path → lines."""
        with tempfile.NamedTemporaryFile(
            prefix="sift-checkstyle-lint-",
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
                    str(LINT_CONFIG),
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
        return self._parse_violation_lines(xml_text, relative_by_resolved)

    def _parse_violation_lines(
        self,
        xml_text: str,
        relative_by_resolved: dict[Path, str],
    ) -> dict[str, list[int]]:
        """Parse Checkstyle XML into relative path → violation lines."""
        root = _parse_checkstyle_xml(xml_text)
        if root is None:
            return {}

        by_file: dict[str, list[int]] = {}
        for file_el in root.findall("file"):
            raw_name = file_el.get("name")
            if not raw_name:
                continue
            relative = relative_by_resolved.get(Path(raw_name).resolve())
            if relative is None:
                continue
            lines = by_file.setdefault(relative, [])
            for error in file_el.findall("error"):
                line_raw = error.get("line")
                if not line_raw:
                    continue
                try:
                    lines.append(int(line_raw))
                except ValueError:
                    continue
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

