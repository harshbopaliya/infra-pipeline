"""python -m tfpolicy [--json] [--rule ID ...] PATH... -- exit 1 if any finding."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict

from tfpolicy.hcl import discover
from tfpolicy.rules import RULES, check_paths


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="tfpolicy", description=__doc__)
    ap.add_argument("paths", nargs="*", default=["bootstrap", "modules", "envs"])
    ap.add_argument("--rule", action="append", help="run only these rule IDs")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--list", action="store_true", help="list rules and exit")
    args = ap.parse_args(argv)

    if args.list:
        for rid, (title, _fn) in RULES.items():
            print(f"{rid:9} {title}")
        return 0

    modules = discover(args.paths)
    findings = check_paths(args.paths, args.rule)
    if args.json:
        print(json.dumps([asdict(f) for f in findings], indent=2))
    else:
        for f in findings:
            print(f)
        by_rule: dict[str, int] = {}
        for f in findings:
            by_rule[f.rule] = by_rule.get(f.rule, 0) + 1
        rules_run = len(args.rule) if args.rule else len(RULES)
        summary = ", ".join(f"{k}={v}" for k, v in sorted(by_rule.items())) or "none"
        print(f"\n{len(modules)} modules, {rules_run} rules, {len(findings)} findings ({summary})")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
