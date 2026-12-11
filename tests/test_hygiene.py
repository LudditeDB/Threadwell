"""Repository hygiene checks for terminology, privacy, and secret safety."""

from __future__ import annotations

import re
from pathlib import Path

from tests.conftest import REPO_ROOT

_BANNED_WORD_RE = re.compile(r"\b" + "pro" + r"files?\b", re.IGNORECASE)
_SECRET_OR_PII_RE = re.compile(
    r"(?:"
    r"\bsk-[A-Za-z0-9]{16,}\b|"
    r"\bxai-[A-Za-z0-9]{16,}\b|"
    r"\bghp_[A-Za-z0-9]{20,}\b|"
    r"[A-Za-z0-9._%+-]+@(?:gmail|yahoo|hotmail|outlook|icloud|proton)\.com"
    r")",
    re.IGNORECASE,
)


_BINARY_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".ico",
    ".wav",
    ".m4a",
    ".mp3",
    ".webm",
    ".ogg",
}


def _iter_checked_files() -> list[Path]:
    files: list[Path] = []
    for rel in ("pyproject.toml", "README.md"):
        candidate = REPO_ROOT / rel
        if candidate.is_file():
            files.append(candidate)
    for folder in ("threadwell", "tests", "examples", ".github"):
        root = REPO_ROOT / folder
        if root.exists():
            for path in sorted(root.rglob("*")):
                if (
                    path.is_file()
                    and "__pycache__" not in path.parts
                    and path.suffix.lower() not in _BINARY_SUFFIXES
                ):
                    files.append(path)
    return files


def test_no_forbidden_terminology_in_code_examples_tests_or_readme() -> None:
    violations: list[str] = []
    for path in _iter_checked_files():
        text = path.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if _BANNED_WORD_RE.search(line):
                violations.append(f"{path.relative_to(REPO_ROOT)}:{lineno}: {line.strip()}")
    assert violations == []


def test_no_personal_emails_or_api_keys_committed() -> None:
    violations: list[str] = []
    for path in _iter_checked_files():
        text = path.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if _SECRET_OR_PII_RE.search(line):
                violations.append(f"{path.relative_to(REPO_ROOT)}:{lineno}")
    assert violations == []
