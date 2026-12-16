"""Extract Java method and constructor chunks with tree-sitter."""

from __future__ import annotations

from pathlib import Path

from tree_sitter import Language, Parser
import tree_sitter_java

from sift.extract import Chunk

_JAVA_LANGUAGE = Language(tree_sitter_java.language())

_TYPE_DECLARATIONS = frozenset(
    {
        "class_declaration",
        "interface_declaration",
        "enum_declaration",
        "record_declaration",
    }
)
_CALLABLE_DECLARATIONS = frozenset(
    {
        "method_declaration",
        "constructor_declaration",
        "compact_constructor_declaration",
    }
)


def extract_java_chunks(source: str, file_path: str) -> list[Chunk]:
    """Parse Java source and return extracted method/constructor chunks in source order."""
    parser = Parser(_JAVA_LANGUAGE)
    try:
        source_bytes = source.encode("utf-8")
        tree = parser.parse(source_bytes)
    except Exception:
        return []

    if tree.root_node.has_error:
        return []

    chunks: list[Chunk] = []
    _walk_type_body(tree.root_node, source_bytes, file_path, qualifier=None, chunks=chunks)
    chunks.sort(key=lambda item: (item.start_line, item.end_line, item.function_name))
    return chunks


def extract_java_chunks_from_file(path: Path, *, relative_to: Path | None = None) -> list[Chunk]:
    """Read a Java file from disk and extract chunks."""
    source = path.read_text(encoding="utf-8", errors="replace")
    display = str(path.relative_to(relative_to)) if relative_to is not None else str(path)
    try:
        return extract_java_chunks(source, display)
    except Exception:
        return []


def _walk_type_body(node, source_bytes: bytes, file_path: str, qualifier: str | None, chunks: list[Chunk]) -> None:
    """Recurse through type declarations and collect concrete callables."""
    if node.type in _TYPE_DECLARATIONS:
        name = _node_text(node.child_by_field_name("name"), source_bytes)
        if not name:
            return
        nested_qualifier = f"{qualifier}.{name}" if qualifier else name
        body = _type_body(node)
        if body is None:
            return
        for child in body.named_children:
            if child.type in _CALLABLE_DECLARATIONS:
                chunk = _chunk_from_callable(child, source_bytes, file_path, nested_qualifier)
                if chunk is not None:
                    chunks.append(chunk)
            elif child.type in _TYPE_DECLARATIONS:
                _walk_type_body(child, source_bytes, file_path, nested_qualifier, chunks)
        return

    for child in node.named_children:
        _walk_type_body(child, source_bytes, file_path, qualifier, chunks)


def _type_body(node):
    """Return the body node for a type declaration, if present."""
    for child in node.named_children:
        if child.type in {"class_body", "interface_body", "enum_body", "annotation_type_body"}:
            return child
    return node.child_by_field_name("body")


def _chunk_from_callable(node, source_bytes: bytes, file_path: str, owner: str) -> Chunk | None:
    """Build a chunk for a concrete method/constructor; skip abstract stubs."""
    if not _has_body(node):
        return None

    name = _node_text(node.child_by_field_name("name"), source_bytes)
    if not name:
        return None

    qualified = f"{owner}.{name}"
    start = node.start_point[0] + 1
    end = node.end_point[0] + 1
    code = source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")
    return Chunk(
        code=code,
        file=file_path,
        function_name=qualified,
        start_line=start,
        end_line=end,
        docstring=None,
    )


def _has_body(node) -> bool:
    """Return True when the callable has an executable body (not a semicolon stub)."""
    for child in node.named_children:
        if child.type in {"block", "constructor_body"}:
            return True
    return False


def _node_text(node, source_bytes: bytes) -> str | None:
    if node is None:
        return None
    text = source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")
    return text or None
