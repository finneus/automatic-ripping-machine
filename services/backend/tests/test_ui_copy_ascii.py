"""Backend strings the UI shows unchanged follow ui-neu's copy rule
(services/ui-neu/frontend/eslint-rules/no-banned-copy-chars.js): plain ASCII
punctuation, accented letters allowed, plus the no-break space and the degree
sign. Docstrings and comments are not UI copy and are not checked."""

import ast
import unicodedata
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]

# Modules whose string literals reach the UI as they are.
UI_COPY_MODULES = [
    "packages/arm_common/arm_common/config_metadata.py",
    "services/backend/arm_backend/makemkv_status.py",
    "services/backend/arm_backend/notification_format.py",
    "services/backend/arm_backend/session_eviction.py",
    "services/ripper/arm_ripper/scan/makemkv_key_probe.py",
    "services/transcode/arm_transcode/main.py",
]

_ALLOWED_NON_ASCII = {"\u00a0", "\u00b0"}


def banned_char(text: str) -> str | None:
    """The first character UI copy may not contain, or None."""
    for ch in text:
        if ord(ch) < 0x80 or ch in _ALLOWED_NON_ASCII or unicodedata.category(ch)[0] in "LM":
            continue
        return ch
    return None


def copy_strings(source: str) -> list[tuple[int, str]]:
    """(line, value) of every string literal in `source` that is not a bare
    string statement (docstring)."""
    tree = ast.parse(source)
    docstrings = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
    return [
        (node.lineno, node.value)
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings
    ]


@pytest.mark.parametrize("text", ["plain: ascii...", "Español, Français", "a\u00a0b", "12\u00b0C", "e\u0301"])
def test_allowed_copy_has_no_banned_char(text: str) -> None:
    assert banned_char(text) is None


@pytest.mark.parametrize(("text", "ch"), [("a — b", "—"), ("more…", "…"), ("A › B", "›"), ("x · y", "·")])
def test_banned_char_finds_unicode_punctuation(text: str, ch: str) -> None:
    assert banned_char(text) == ch


def test_copy_strings_skip_docstrings_and_keep_other_literals() -> None:
    source = '"""module — doc"""\ndef f():\n    """fn — doc"""\n    return "shown — here", f"{1}…"\n'
    assert [value for _, value in copy_strings(source)] == ["shown — here", "…"]


@pytest.mark.parametrize("module", UI_COPY_MODULES)
def test_ui_copy_module_uses_plain_ascii_punctuation(module: str) -> None:
    source = (REPO / module).read_text(encoding="utf-8")
    offenders = [(line, value) for line, value in copy_strings(source) if banned_char(value)]
    assert offenders == []
