from __future__ import annotations

import shutil
from pathlib import Path

from sift.ingest import ingest

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "sample_repo_go"


def test_ingest_includes_go_files_when_requested(tmp_path: Path) -> None:
    repo = tmp_path / "sample_repo_go"
    shutil.copytree(FIXTURES, repo)

    root, files = ingest(repo, languages={"go"})

    assert root == repo.resolve()
    suffixes = {path.suffix for path in files}
    assert suffixes == {".go"}
    relative = {str(path.relative_to(root)) for path in files}
    assert relative == {"pkg/math.go", "pkg/math_test.go"}


def test_ingest_defaults_to_python_only_excludes_go() -> None:
    mixed = Path(__file__).resolve().parent.parent / "fixtures" / "sample_repo_mixed"
    _, files = ingest(mixed)

    assert all(path.suffix == ".py" for path in files)
