#!/usr/bin/env python3
"""List the stable diagnostic codes of tools/stj_validate.py (spec §12).

    python tools/diagnostic_codes.py            print docs/diagnostic_codes.md
    python tools/diagnostic_codes.py --write    rewrite it

The codes are the `code=` arguments of the validator's `error`, `warn` and `note` calls, read from the source, so the list
cannot drift from the code. A code never changes meaning: a message that is reworded keeps its code, and a code that
is no longer raised stays in the list."""
import ast
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VALIDATOR = HERE / "stj_validate.py"
DOC = HERE.parent / "docs" / "diagnostic_codes.md"

HEADER = """# Diagnostic codes

Every finding of `tools/stj_validate.py` carries a `code`, a short stable identifier (`--json` prints it as `code`;
spec §12). A consumer keys on the code, not on the message, which may be reworded. `schema-<keyword>` is a finding of
the JSON Schema (`schema-required`, `schema-type`, ...) and is not listed.

This file is generated: `python tools/diagnostic_codes.py --write`. A test fails when it is out of date. The message
column shows the text with `{}` where the validator fills in a value.

| Code | Level | Message |
|---|---|---|
"""


def _text(n):
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return n.value
    if isinstance(n, ast.JoinedStr):
        return "".join(_text(v) if isinstance(v, ast.Constant) else "{}" for v in n.values)
    if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
        return _text(n.left) + _text(n.right)
    if isinstance(n, ast.IfExp):
        return _text(n.body) + " / " + _text(n.orelse)
    return "{}"


LEVELS = {"error": "ERROR", "warn": "WARN", "note": "NOTE"}


def findings(source=None):
    """[(code, level, message template, line)] of every error/warn/note call in the validator, in source order.
    A call without a `code=` has code None."""
    tree = ast.parse(source if source is not None else VALIDATOR.read_text(encoding="utf-8"))
    out = []
    for n in ast.walk(tree):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in LEVELS
                and len(n.args) >= 2):
            code = next((_text(k.value) for k in n.keywords if k.arg == "code"), None)
            out.append((code, LEVELS[n.func.attr], _text(n.args[1]), n.lineno))
    return sorted(out, key=lambda f: f[3])


def render():
    rows = {}
    for code, level, msg, _line in findings():
        if code is None or code.startswith("schema-"):
            continue
        row = rows.setdefault(code, [set(), []])
        row[0].add(level)
        if msg not in row[1]:
            row[1].append(msg)
    lines = []
    for code in sorted(rows):
        levels, msgs = rows[code]
        text = " <br> ".join(m.replace("|", "\\|") for m in msgs)
        lines.append(f"| `{code}` | {' / '.join(l for l in ('ERROR', 'WARN', 'NOTE') if l in levels)} | {text} |")
    return HEADER + "\n".join(lines) + "\n"


def main(argv):
    text = render()
    if "--write" in argv:
        DOC.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {DOC} ({text.count(chr(10))} lines)")
    else:
        sys.stdout.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
