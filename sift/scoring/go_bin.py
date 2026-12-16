"""Shared helpers for resolving pinned Go analysis binaries."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

# Pinned tool versions (install via `go install ...@version` below).
GOCYCLO_VERSION = "v0.6.0"
GOLANGCI_LINT_VERSION = "v1.64.8"

GOCYCLO_INSTALL = f"github.com/fzipp/gocyclo/cmd/gocyclo@{GOCYCLO_VERSION}"
GOLANGCI_LINT_INSTALL = (
    f"github.com/golangci/golangci-lint/cmd/golangci-lint@{GOLANGCI_LINT_VERSION}"
)


def _candidate_bin_dirs() -> list[Path]:
    """Return directories to search for Go-installed binaries."""
    dirs: list[Path] = []
    gopath = os.environ.get("GOPATH")
    if gopath:
        dirs.append(Path(gopath) / "bin")
    dirs.append(Path.home() / "go" / "bin")
    return dirs


def require_gocyclo_bin() -> str:
    """Return the ``gocyclo`` executable path or raise with install instructions."""
    path = shutil.which("gocyclo")
    if path:
        return path
    for directory in _candidate_bin_dirs():
        candidate = directory / "gocyclo"
        if candidate.is_file():
            return str(candidate)
    raise RuntimeError(
        "gocyclo is not installed. Install the pinned version with:\n"
        f"  go install {GOCYCLO_INSTALL}\n"
        "Ensure $GOPATH/bin or ~/go/bin is on your PATH."
    )


def require_golangci_lint_bin() -> str:
    """Return the ``golangci-lint`` executable path or raise with install instructions."""
    path = shutil.which("golangci-lint")
    if path:
        return path
    for directory in _candidate_bin_dirs():
        candidate = directory / "golangci-lint"
        if candidate.is_file():
            return str(candidate)
    raise RuntimeError(
        "golangci-lint is not installed. Install the pinned version with:\n"
        f"  go install {GOLANGCI_LINT_INSTALL}\n"
        "Ensure $GOPATH/bin or ~/go/bin is on your PATH."
    )


def find_go_module_root(start: Path) -> Path | None:
    """Walk upward from *start* and return the directory containing ``go.mod``."""
    current = start.resolve()
    while True:
        if (current / "go.mod").is_file():
            return current
        parent = current.parent
        if parent == current:
            return None
        current = parent


def go_tools_available() -> bool:
    """Return True when both pinned Go analysis binaries are resolvable."""
    try:
        require_gocyclo_bin()
        require_golangci_lint_bin()
    except RuntimeError:
        return False
    return True
