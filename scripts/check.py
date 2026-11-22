#!/usr/bin/env python3
"""Run the project's checks from .claude/kit.json (lint, tests, build, in order).

  python3 scripts/check.py            the everyday checks
  python3 scripts/check.py S1         plus stage S1's acceptance tests
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kit  # noqa: E402

if __name__ == "__main__":
    try:
        ok, out = kit.run_checks(sys.argv[1] if len(sys.argv) > 1 else None)
    except kit.KitError as exc:
        ok, out = False, f"REFUSED: {exc}"
    print(out)
    print("ALL GREEN" if ok else "NOT GREEN")
    sys.exit(0 if ok else 1)
