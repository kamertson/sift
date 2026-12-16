from __future__ import annotations

from pathlib import Path

from sift.extract import is_test_chunk
from sift.extract_go import extract_go_chunks, extract_go_chunks_from_file

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "sample_repo_go"


def test_extract_go_chunks_from_fixture() -> None:
    chunks = extract_go_chunks_from_file(FIXTURES / "pkg/math.go", relative_to=FIXTURES)

    assert [chunk.function_name for chunk in chunks] == ["Add", "Calculator.Multiply"]
    assert [(chunk.start_line, chunk.end_line) for chunk in chunks] == [(4, 6), (14, 17)]
    assert all(chunk.docstring is None for chunk in chunks)


def test_extract_go_ignores_function_type_struct_field() -> None:
    source = (FIXTURES / "pkg/math.go").read_text(encoding="utf-8")

    chunks = extract_go_chunks(source, "pkg/math.go")

    assert "Server.Handler" not in {chunk.function_name for chunk in chunks}
    assert "Handler" not in {chunk.function_name for chunk in chunks}


def test_extract_go_chunks_from_invalid_file_returns_empty_list(tmp_path: Path) -> None:
    broken = tmp_path / "broken.go"
    broken.write_text("func broken( {\n", encoding="utf-8")

    assert extract_go_chunks_from_file(broken, relative_to=tmp_path) == []


def test_is_test_chunk_for_go_test_file() -> None:
    chunk = extract_go_chunks_from_file(FIXTURES / "pkg/math_test.go", relative_to=FIXTURES)[0]

    assert is_test_chunk(chunk)


def test_is_test_chunk_for_production_go_function() -> None:
    chunk = extract_go_chunks_from_file(FIXTURES / "pkg/math.go", relative_to=FIXTURES)[0]

    assert not is_test_chunk(chunk)
