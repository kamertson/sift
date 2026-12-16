from __future__ import annotations

from pathlib import Path

from sift.extract import is_test_chunk
from sift.extract_java import extract_java_chunks, extract_java_chunks_from_file

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "sample_repo_java"


def test_extract_java_chunks_from_fixture() -> None:
    path = FIXTURES / "src/main/java/com/example/Calculator.java"
    chunks = extract_java_chunks_from_file(path, relative_to=FIXTURES)

    assert [chunk.function_name for chunk in chunks] == [
        "Calculator.Calculator",
        "Calculator.add",
        "Calculator.multiply",
        "Calculator.Nested.identity",
    ]
    assert all(chunk.docstring is None for chunk in chunks)


def test_extract_java_skips_abstract_interface_methods() -> None:
    source = """
public interface Service {
  int compute(int x);
  default int twice(int x) { return compute(x) * 2; }
}
"""
    chunks = extract_java_chunks(source, "Service.java")

    assert [chunk.function_name for chunk in chunks] == ["Service.twice"]


def test_extract_java_chunks_from_invalid_file_returns_empty_list(tmp_path: Path) -> None:
    broken = tmp_path / "Broken.java"
    broken.write_text("public class Broken {\n  void oops( {\n", encoding="utf-8")

    assert extract_java_chunks_from_file(broken, relative_to=tmp_path) == []


def test_is_test_chunk_for_junit_test_file() -> None:
    path = FIXTURES / "src/test/java/com/example/CalculatorTest.java"
    chunk = extract_java_chunks_from_file(path, relative_to=FIXTURES)[0]

    assert is_test_chunk(chunk)


def test_is_test_chunk_for_production_java_method() -> None:
    path = FIXTURES / "src/main/java/com/example/Calculator.java"
    chunk = extract_java_chunks_from_file(path, relative_to=FIXTURES)[0]

    assert not is_test_chunk(chunk)
