"""Shared helpers for resolving pinned Checkstyle + Java for Java scoring."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# Pin the Checkstyle fat JAR used by complexity and lint scorers.
CHECKSTYLE_VERSION = "10.21.4"
CHECKSTYLE_JAR_NAME = f"checkstyle-{CHECKSTYLE_VERSION}-all.jar"
CHECKSTYLE_JAR = REPO_ROOT / "vendor" / "checkstyle" / CHECKSTYLE_JAR_NAME
CHECKSTYLE_DOWNLOAD_URL = (
    "https://github.com/checkstyle/checkstyle/releases/download/"
    f"checkstyle-{CHECKSTYLE_VERSION}/{CHECKSTYLE_JAR_NAME}"
)

COMPLEXITY_CONFIG = REPO_ROOT / "checkstyle.complexity.xml"
LINT_CONFIG = REPO_ROOT / "checkstyle.lint.xml"


def require_java_bin() -> str:
    """Return a ``java`` executable path or raise with install instructions."""
    path = shutil.which("java")
    if path:
        return path
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidate = Path(java_home) / "bin" / "java"
        if candidate.is_file():
            return str(candidate)
    raise RuntimeError(
        "Java is not installed (or not on PATH). Install a JDK 11+ and ensure "
        "`java` is available, or set JAVA_HOME."
    )


def require_checkstyle_jar() -> Path:
    """Return the pinned Checkstyle JAR path or raise with download instructions."""
    env_jar = os.environ.get("CHECKSTYLE_JAR")
    if env_jar:
        candidate = Path(env_jar)
        if candidate.is_file():
            return candidate
        raise RuntimeError(
            f"CHECKSTYLE_JAR is set to {env_jar!r} but that file does not exist."
        )
    if CHECKSTYLE_JAR.is_file():
        return CHECKSTYLE_JAR
    raise RuntimeError(
        "Checkstyle JAR is not installed. Download the pinned version with:\n"
        f"  mkdir -p vendor/checkstyle && curl -fsSL -o {CHECKSTYLE_JAR} \\\n"
        f"    {CHECKSTYLE_DOWNLOAD_URL}\n"
        "Or set CHECKSTYLE_JAR to an existing checkstyle-*-all.jar path."
    )


def checkstyle_tools_available() -> bool:
    """Return True when both Java and the pinned Checkstyle JAR are resolvable."""
    try:
        require_java_bin()
        require_checkstyle_jar()
    except RuntimeError:
        return False
    return True
