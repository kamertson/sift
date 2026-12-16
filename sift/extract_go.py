"""Extract Go function and method chunks with tree-sitter."""

from __future__ import annotations

from pathlib import Path

from tree_sitter import Language, Parser
import tree_sitter_go

from sift.extract import Chunk

_GO_LANGUAGE = Language(tree_sitter_go.language())


def extract_go_chunks(source: str, file_path: str) -> list[Chunk]:
    """Parse Go source and return extracted function/method chunks in source order."""
    parser = Parser(_GO_LANGUAGE)
    try:
        source_bytes = source.encode("utf-8")
        tree = parser.parse(source_bytes)
    except Exception:
        return []

    if tree.root_node.has_error:
        return []

    chunks: list[Chunk] = []
    for node in tree.root_node.named_children:
        if node.type == "function_declaration":
            name = _node_text(node.child_by_field_name("name"), source_bytes)
            if name:
                chunks.append(_chunk_from_node(node, source_bytes, file_path, name))
        elif node.type == "method_declaration":
            name = _method_name(node, source_bytes)
            if name:
                chunks.append(_chunk_from_node(node, source_bytes, file_path, name))

    chunks.sort(key=lambda item: (item.start_line, item.end_line, item.function_name))
    return chunks


def extract_go_chunks_from_file(path: Path, *, relative_to: Path | None = None) -> list[Chunk]:
    """Read a Go file from disk and extract chunks."""
    source = path.read_text(encoding="utf-8", errors="replace")
    display = str(path.relative_to(relative_to)) if relative_to is not None else str(path)
    try:
        return extract_go_chunks(source, display)
    except Exception:
        return []


def _method_name(node, source_bytes: bytes) -> str | None:
    """Return ``Receiver.Method`` for a method declaration node."""
    method = _node_text(node.child_by_field_name("name"), source_bytes)
    if not method:
        return None
    receiver = node.child_by_field_name("receiver")
    if receiver is None:
        return method
    receiver_type = _receiver_type_name(receiver, source_bytes)
    if not receiver_type:
        return method
    return f"{receiver_type}.{method}"


def _receiver_type_name(receiver_node, source_bytes: bytes) -> str | None:
    """Extract the receiver type name, stripping a leading pointer ``*``."""
    for child in receiver_node.named_children:
        if child.type == "parameter_declaration":
            type_node = child.child_by_field_name("type")
            if type_node is None:
                continue
            if type_node.type == "pointer_type":
                inner = type_node.named_children[0] if type_node.named_children else None
                if inner is not None:
                    return _node_text(inner, source_bytes)
            return _node_text(type_node, source_bytes)
    return None


def _chunk_from_node(node, source_bytes: bytes, file_path: str, name: str) -> Chunk:
    start = node.start_point[0] + 1
    end = node.end_point[0] + 1
    code = source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")
    return Chunk(
        code=code,
        file=file_path,
        function_name=name,
        start_line=start,
        end_line=end,
        docstring=None,
    )


def _node_text(node, source_bytes: bytes) -> str | None:
    if node is None:
        return None
    text = source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")
    return text or None
