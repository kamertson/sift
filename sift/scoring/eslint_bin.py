"""Shared helpers for resolving and invoking the pinned local ESLint binary."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
ESLINT_BIN = REPO_ROOT / "node_modules" / ".bin" / "eslint"


def require_eslint_bin() -> Path:
    """Return the pinned ESLint binary path or raise with install instructions."""
    if not ESLINT_BIN.is_file():
        raise RuntimeError(
            "ESLint is not installed. Run `npm install` in the Sift repository root "
            f"to install the pinned ESLint version expected at {ESLINT_BIN}."
        )
    return ESLINT_BIN
