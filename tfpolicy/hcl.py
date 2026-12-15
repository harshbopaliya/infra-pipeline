"""Parse a Terraform module directory with python-hcl2 and normalise the result.

python-hcl2 (v8) keeps HCL quoting in its output: string literals come back as '"text"',
expressions as '${expr}', block labels as '"label"', plus '__is_block__' markers. We turn that
into plain Python values, keeping expressions distinguishable from literals via the Expr type,
because "storage_encrypted = true" and "storage_encrypted = var.x" mean very different things
to a policy check.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import hcl2


class Expr(str):
    """An HCL expression that is not a plain literal (reference, function call, interpolation)."""

    __slots__ = ()


_HEREDOC = re.compile(r"^<<-?([A-Za-z_][A-Za-z0-9_]*)\n(.*)\n\s*\1$", re.S)


def _norm_str(value: str) -> Any:
    if len(value) >= 2 and value.startswith('"') and value.endswith('"'):
        inner = value[1:-1]
        heredoc = _HEREDOC.match(inner)
        if heredoc:
            return heredoc.group(2)
        if "${" in inner:
            return Expr(inner)  # interpolated string: partly dynamic
        return inner
    if value.startswith("${") and value.endswith("}"):
        return Expr(value[2:-1])
    return Expr(value)


def normalise(value: Any) -> Any:
    if isinstance(value, dict):
        return {_unquote(k): normalise(v) for k, v in value.items() if not k.startswith("__")}
    if isinstance(value, list):
        return [normalise(v) for v in value]
    if isinstance(value, str):
        return _norm_str(value)
    return value


def _unquote(key: str) -> str:
    if len(key) >= 2 and key.startswith('"') and key.endswith('"'):
        return key[1:-1]
    return key


@dataclass(frozen=True)
class Block:
    kind: str  # resource | data | provider | module | terraform | variable | output
    type: str  # e.g. aws_s3_bucket ("" for terraform blocks)
    name: str
    body: dict[str, Any]
    file: str

    @property
    def address(self) -> str:
        if self.kind == "resource":
            return f"{self.type}.{self.name}"
        if self.kind == "data":
            return f"data.{self.type}.{self.name}"
        if self.kind == "provider":
            return f"provider.{self.type}"
        return f"{self.kind}.{self.name}" if self.name else self.kind


@dataclass
class Module:
    path: Path
    blocks: list[Block] = field(default_factory=list)

    def of(self, kind: str, *types: str) -> Iterator[Block]:
        for b in self.blocks:
            if b.kind == kind and (not types or b.type in types):
                yield b

    def resources(self, *types: str) -> Iterator[Block]:
        return self.of("resource", *types)

    def data(self, *types: str) -> Iterator[Block]:
        return self.of("data", *types)


def _labelled(kind: str, entries: list[dict], file: str, two_labels: bool) -> Iterator[Block]:
    for entry in entries:
        for label1, inner in normalise(entry).items():
            if two_labels:
                for label2, body in inner.items():
                    yield Block(kind, label1, label2, body, file)
            else:
                yield Block(kind, label1 if kind == "provider" else "", label1, inner, file)


def load_file(path: Path) -> list[Block]:
    with path.open(encoding="utf-8") as fh:
        raw = hcl2.load(fh)
    rel = path.as_posix()
    blocks: list[Block] = []
    for kind, entries in raw.items():
        if kind in ("resource", "data"):
            blocks.extend(_labelled(kind, entries, rel, two_labels=True))
        elif kind in ("provider", "module", "variable", "output"):
            blocks.extend(_labelled(kind, entries, rel, two_labels=False))
        elif kind == "terraform":
            blocks.extend(Block("terraform", "", "", normalise(e), rel) for e in entries)
        elif kind == "locals":
            blocks.extend(Block("locals", "", "", normalise(e), rel) for e in entries)
    return blocks


def load_module(path: str | Path) -> Module:
    path = Path(path)
    module = Module(path)
    for tf in sorted(path.glob("*.tf")):
        module.blocks.extend(load_file(tf))
    return module


def discover(paths: list[str | Path]) -> list[Path]:
    """Every directory under `paths` that contains .tf files (skipping .terraform caches)."""
    found: set[Path] = set()
    for p in map(Path, paths):
        candidates = [p] if p.is_file() else p.rglob("*.tf")
        for tf in candidates:
            if ".terraform" not in tf.parts:
                found.add(tf.parent if tf.is_file() else tf)
    return sorted(found)


# ---------------------------------------------------------------------------
# Helpers shared by rules
# ---------------------------------------------------------------------------
def blocks_named(body: dict[str, Any], name: str) -> Iterator[dict[str, Any]]:
    """Static nested blocks called `name`, plus the `content` of dynamic "name" blocks."""
    for b in _as_list(body.get(name)):
        if isinstance(b, dict):
            yield b
    for dyn in _as_list(body.get("dynamic")):
        if isinstance(dyn, dict) and name in dyn:
            for content in _as_list(dyn[name].get("content")):
                if isinstance(content, dict):
                    yield content


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def as_list(value: Any) -> list[Any]:
    return _as_list(value)


def is_true(value: Any) -> bool:
    return value is True or (isinstance(value, str) and not isinstance(value, Expr) and value.lower() == "true")


def is_false(value: Any) -> bool:
    return value is False or (isinstance(value, str) and not isinstance(value, Expr) and value.lower() == "false")
