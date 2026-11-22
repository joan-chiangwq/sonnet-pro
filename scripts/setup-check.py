#!/usr/bin/env python3
"""Is this kit wired to a real project yet? Run this first, and until it's clean.

The kit ships with two kinds of blank: `[square-bracket placeholders]` in the
documents (your app, your stack, your rules) and `STACK TODO` / `STACK ADAPTER`
markers in the scripts (your analyzer, test runner, checkers). A pipeline
started while the essentials are blank enforces nothing about your actual code
— sensors run vacuously green and every agent reasons about an app called
[APP_NAME]. This script walks the tree and reports every blank, split into:

  ESSENTIAL — the pipeline is not safe to start until these are filled:
              planning/HARNESS.md, scripts/sensors.sh, CLAUDE.md.
  ADVISORY  — worth filling, but the pipeline runs correctly without them:
              agent-definition placeholders, labeled stack-adapter scripts.

Exits 1 while any ESSENTIAL blank remains, 0 otherwise. Wire it into your
first session: run it, fill what it names, run it again.
"""

import os
import re
import sys

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))

ESSENTIAL_FILES = {"planning/HARNESS.md", "scripts/sensors.sh", "CLAUDE.md"}
SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", "node_modules", ".claude"}
SKIP_FILES = {"scripts/setup-check.py", "scripts/tests/test_setup_check.py"}

# A placeholder is a [bracketed phrase] that reads as an instruction, not as
# markdown link syntax or an index like [E1]. Heuristic: brackets containing a
# lowercase word of 3+ letters and at least one space or 'your'/'APP_NAME'.
PLACEHOLDER = re.compile(
    r"\[(?:APP_NAME[^\]]*|YOUR[ _][^\]]{2,60}|your [^\]]{2,60}|one[- ]line[^\]]{2,60}"
    r"|square brackets[^\]]*|placeholder[^\]]*|one paragraph:[^\]]*)\]")
STACK_TODO = re.compile(r"STACK TODO|^# STACK ADAPTER", re.M)


def scan(root):
    found = {}  # rel path -> list of (line_no, excerpt)
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root)
            if rel in SKIP_FILES or fn.endswith((".png", ".jpg", ".lock")):
                continue
            try:
                with open(full, encoding="utf-8") as fh:
                    text = fh.read()
            except (UnicodeDecodeError, OSError):
                continue
            hits = []
            for n, line in enumerate(text.splitlines(), 1):
                if PLACEHOLDER.search(line) or "STACK TODO" in line:
                    hits.append((n, line.strip()[:90]))
            if STACK_TODO.search(text) and not hits:
                hits.append((1, "STACK ADAPTER file — rewrite for your stack"))
            if hits:
                found[rel] = hits
    return found


def main():
    found = scan(ROOT)
    essential = {p: h for p, h in found.items() if p in ESSENTIAL_FILES}
    advisory = {p: h for p, h in found.items() if p not in ESSENTIAL_FILES}

    if not found:
        print("SETUP: clean — no placeholders or stack blanks remain.")
        return 0

    if essential:
        print("SETUP: NOT READY — essential blanks remain. The pipeline "
              "enforces nothing real until these are filled:\n")
        for path in sorted(essential):
            print(f"  {path}")
            for n, excerpt in essential[path][:8]:
                print(f"    line {n}: {excerpt}")
            more = len(essential[path]) - 8
            if more > 0:
                print(f"    … and {more} more")
            print()

    if advisory:
        print(f"Advisory blanks ({sum(len(h) for h in advisory.values())} "
              f"across {len(advisory)} file(s)) — fill as you go:")
        for path in sorted(advisory):
            print(f"  {path} ({len(advisory[path])})")

    if essential:
        print("\nFill the essentials (see README 'Setting it up'), then "
              "re-run this until it reports clean.")
        return 1
    print("\nSETUP: ready — essentials are filled; advisory blanks remain.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
