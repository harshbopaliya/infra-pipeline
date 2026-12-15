from __future__ import annotations

import textwrap
from collections.abc import Callable
from pathlib import Path

import pytest

from tfpolicy import Finding, check_module, load_module

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def scan(tmp_path: Path) -> Callable[[str], list[Finding]]:
    """Write an HCL snippet to a temp module and return the findings for it."""

    def _scan(hcl: str, *rules: str) -> list[Finding]:
        (tmp_path / "main.tf").write_text(textwrap.dedent(hcl), encoding="utf-8")
        return check_module(load_module(tmp_path), rules or None)

    return _scan
