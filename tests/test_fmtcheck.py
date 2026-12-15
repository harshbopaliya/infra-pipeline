from __future__ import annotations

from tfpolicy.fmtcheck import format_text
from tfpolicy.fmtcheck import main as fmt_main

from .conftest import ROOT


def test_aligns_equals_in_a_chain_and_breaks_on_blank_lines():
    src = 'resource "a" "b" {\n  name = "x"\n  description = "y"\n\n  id = 1\n}\n'
    assert format_text(src) == 'resource "a" "b" {\n  name        = "x"\n  description = "y"\n\n  id = 1\n}\n'


def test_multiline_value_is_not_aligned_and_ends_the_chain():
    src = 'x {\n  a = 1\n  long_name = 2\n  tags = {\n    Name = "n"\n  }\n}\n'
    assert format_text(src) == 'x {\n  a         = 1\n  long_name = 2\n  tags = {\n    Name = "n"\n  }\n}\n'


def test_fixes_indentation_and_trailing_comments():
    src = "x {\n      a = 1 # one\n  bb = 2   # two\n}\n"
    assert format_text(src) == "x {\n  a  = 1 # one\n  bb = 2 # two\n}\n"


def test_heredoc_and_comparisons_untouched():
    src = 'x {\n  c = var.a == "b"\n  p = <<EOT\n  {"k":   "v"}\nEOT\n}\n'
    assert format_text(src) == src


def test_is_idempotent_on_the_repo():
    for f in [*ROOT.glob("**/*.tf"), *ROOT.glob("**/*.tfvars")]:
        text = f.read_text(encoding="utf-8")
        assert format_text(text) == text, f


def test_cli_reports_clean_repo():
    assert fmt_main([str(ROOT / d) for d in ("bootstrap", "modules", "envs", "examples")]) == 0
