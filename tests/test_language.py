from __future__ import annotations

from pathlib import Path

from sift.language import extract_chunks_for_file

FIXTURES_JS = Path(__file__).resolve().parent.parent / "fixtures" / "sample_repo_js"
FIXTURES_GO = Path(__file__).resolve().parent.parent / "fixtures" / "sample_repo_go"


def test_extract_chunks_for_file_routes_js_files() -> None:
    chunks = extract_chunks_for_file(FIXTURES_JS / "component.jsx", relative_to=FIXTURES_JS)

    assert [chunk.function_name for chunk in chunks] == ["Widget", "noop"]


def test_extract_chunks_for_file_routes_go_files() -> None:
    chunks = extract_chunks_for_file(FIXTURES_GO / "pkg/math.go", relative_to=FIXTURES_GO)

    assert [chunk.function_name for chunk in chunks] == ["Add", "Calculator.Multiply"]
