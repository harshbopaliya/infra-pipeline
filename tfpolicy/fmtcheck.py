"""Approximate `terraform fmt -check` for machines without the terraform binary.

Re-implements the layout rules of hclwrite's formatter that hand-written HCL usually gets wrong:

* indentation: two spaces per line that net-opens brackets, closing lines dedent themselves;
* `=` alignment: consecutive single-line attribute lines (a "chain") put `=` one column past the
  longest key. A blank line, a comment-only line, a block header, or an attribute whose value
  opens a multi-line bracket ends the chain (hclwrite: net-positive brackets after `=`);
* trailing `#` comments on consecutive lines are aligned the same way;
* no tabs, no trailing whitespace, file ends with exactly one newline.

It does NOT re-space expressions, normalise quotes, or sort anything, so it is weaker than real
`terraform fmt`. CI runs the real one; this is the local gate. `--fix` rewrites files in place.
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

OPEN, CLOSE = "{[(", "}])"
_HEREDOC_START = re.compile(r"<<-?([A-Za-z_][A-Za-z0-9_]*)\s*$")


@dataclass
class Line:
    text: str  # without indentation and trailing whitespace
    eq: int | None = None  # index of the alignment `=` in text
    comment: int | None = None  # index of a trailing `#` comment in text
    net: int = 0  # bracket change across the whole line
    raw: bool = False  # inside a heredoc: never touched


def _scan(text: str) -> Line:
    """Find the first top-level `=`, a trailing comment, and bracket balance, ignoring strings."""
    line = Line(text)
    in_str = False
    i = 0
    seen_token = False
    eq_net_after = 0
    while i < len(text):
        c = text[i]
        if in_str:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                in_str = False
        elif c == '"':
            in_str = True
            seen_token = True
        elif c == "#" or text.startswith("//", i):
            line.comment = i if seen_token else None
            break
        elif c in OPEN:
            line.net += 1
            seen_token = True
            if line.eq is not None:
                eq_net_after += 1
        elif c in CLOSE:
            line.net -= 1
            if line.eq is not None:
                eq_net_after -= 1
        elif c == "=" and line.eq is None and seen_token:
            prev = text[i - 1] if i else ""
            nxt = text[i + 1] if i + 1 < len(text) else ""
            if prev not in "=!<>" and nxt not in "=>":
                line.eq = i
        elif c == "<" and text.startswith("<<", i) and _HEREDOC_START.search(text[i:]):
            break  # heredoc opener: the rest of the line is its marker
        elif not c.isspace():
            seen_token = True
        i += 1
    if line.eq is not None and eq_net_after != 0:
        line.eq = None  # value opens a multi-line bracket: not part of an alignment chain
    return line


def format_text(src: str) -> str:
    out: list[str] = []
    lines: list[tuple[int, Line]] = []
    indents: list[int] = []
    heredoc_end: str | None = None
    for raw in src.replace("\t", "  ").splitlines():
        if heredoc_end is not None:
            lines.append((0, Line(raw, raw=True)))
            if raw.strip() == heredoc_end:
                heredoc_end = None
            continue
        text = raw.strip()
        ln = _scan(text)
        # hclwrite: a line with net-open brackets pushes ONE indent level (however many brackets it
        # opened); a net-closing line pops what it closes, and is itself indented after the pop.
        if ln.net > 0:
            lines.append((len(indents), ln))
            indents.append(ln.net)
        else:
            closed = -ln.net
            while closed > 0 and indents:
                if closed >= indents[-1]:
                    closed -= indents.pop()
                else:
                    indents[-1] -= closed
                    closed = 0
            lines.append((len(indents), ln))
        m = _HEREDOC_START.search(text.split("#")[0]) if "<<" in text else None
        if m:
            heredoc_end = m.group(1)

    # alignment chains for `=`
    def key_width(indent: int, ln: Line) -> int:
        return indent * 2 + len(ln.text[: ln.eq].rstrip())

    rendered: list[str] = []
    i = 0
    while i < len(lines):
        indent, ln = lines[i]
        if ln.raw:
            rendered.append(ln.text)
            i += 1
            continue
        if ln.eq is None:
            rendered.append(" " * indent * 2 + ln.text if ln.text else "")
            i += 1
            continue
        j = i
        while j < len(lines) and not lines[j][1].raw and lines[j][1].eq is not None:
            j += 1
        width = max(key_width(ind, l2) for ind, l2 in lines[i:j])
        for ind, l2 in lines[i:j]:
            key = l2.text[: l2.eq].rstrip()
            rest = l2.text[l2.eq + 1 :].lstrip()
            pad = width - (ind * 2 + len(key)) + 1
            rendered.append(" " * ind * 2 + key + " " * pad + "= " + rest)
        i = j

    # trailing-comment chains
    def comment_pos(s: str) -> int | None:
        ln = _scan(s.strip())
        if ln.comment is None:
            return None
        return len(s) - len(s.lstrip()) + ln.comment

    i = 0
    while i < len(rendered):
        if comment_pos(rendered[i]) is None or lines[i][1].raw:
            out.append(rendered[i])
            i += 1
            continue
        j = i
        while j < len(rendered) and not lines[j][1].raw and comment_pos(rendered[j]) is not None:
            j += 1
        parts = []
        for s in rendered[i:j]:
            p = comment_pos(s)
            parts.append((s[:p].rstrip(), s[p:]))
        col = max(len(code) for code, _ in parts) + 1
        out.extend(code + " " * (col - len(code)) + com for code, com in parts)
        i = j

    text = "\n".join(s.rstrip() if not lines[k][1].raw else s for k, s in enumerate(out))
    return text.rstrip("\n") + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="*", default=["."])
    ap.add_argument("--fix", action="store_true")
    args = ap.parse_args(argv)
    files = sorted(
        f
        for p in map(Path, args.paths)
        for f in ([p] if p.is_file() else [*p.rglob("*.tf"), *p.rglob("*.tfvars")])
        if ".terraform" not in f.parts
    )
    bad = []
    for f in files:
        src = f.read_text(encoding="utf-8")
        formatted = format_text(src)
        if formatted != src:
            bad.append(f)
            if args.fix:
                f.write_text(formatted, encoding="utf-8", newline="\n")
    for f in bad:
        print(("fixed " if args.fix else "would reformat ") + f.as_posix())
    print(f"{len(files)} files checked, {len(bad)} {'fixed' if args.fix else 'need formatting'}")
    return 1 if bad and not args.fix else 0


if __name__ == "__main__":
    sys.exit(main())
