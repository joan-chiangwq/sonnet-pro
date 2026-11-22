#!/usr/bin/env python3
"""Every place that depends on a symbol — code and released acceptance prose.

Run: python3 scripts/dependents.py AuthSession [AuthFailure ...]
     python3 scripts/dependents.py --json AuthSession

Why this exists. E2 amended a released `sealed` type and twice shipped a build
plan whose list of affected sites was incomplete. The first list was written
from memory; the second from `grep switch`, which finds every switch and
therefore feels exhaustive — but a released test that merely *asserts*
`expect(slot.mode, AuthSlotMode.signIn)` still compiles after the amendment and
goes red only when it runs. Two different methods, the same class of miss, two
bounces.

Enumeration by recall or by one syntactic shape is the failure. This script
enumerates by *reference*: anything naming the symbol, in any of the trees a
change can break, including `planning/tests/*.md`, where E1's acceptance cases
are prose that a code grep will never see and that no compiler will ever check.

The output is meant to be pasted into a build plan and given owners — see
scripts/lint-plan.py, which fails a plan that leaves any of these files
unmentioned. Together they close the loop: the tool finds the sites, the linter
proves the plan accounted for them.

Deliberately dumb. A word-boundary text match over-reports (a comment naming the
type counts) and that is the right direction to err: an over-report costs one
line in the ownership table, an under-report costs a bounce.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boards  # noqa: E402

# Every tree a contract change can reach. planning/tests is not decoration: it
# holds the acceptance cases the ledger test binds to, so prose there is as
# load-bearing as code.
SEARCH_ROOTS = ("lib", "test", "integration_test", "tool", "Tools", "Network", "Engine", "AppCore", "App",
                "LiveActivity", "Intents",
                "planning/tests")
# STACK: add your source-file extensions here.
SUFFIXES = (".dart", ".md", ".sql", ".yaml", ".py", ".swift")
SKIP_DIRS = {".git", "build", ".dart_tool", "__pycache__", ".claude"}


def walk(root):
    for base in SEARCH_ROOTS:
        top = os.path.join(root, base)
        if not os.path.isdir(top):
            continue
        for dirpath, dirnames, filenames in os.walk(top):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for name in filenames:
                if name.endswith(SUFFIXES):
                    yield os.path.join(dirpath, name)


def find(symbol, root):
    """Files referencing `symbol`, each with its matching line numbers."""
    pattern = re.compile(rf"\b{re.escape(symbol)}\b")
    hits = {}
    for path in walk(root):
        try:
            with open(path, encoding="utf-8") as f:
                lines = f.readlines()
        except (OSError, UnicodeDecodeError):
            continue
        matched = [i for i, line in enumerate(lines, 1) if pattern.search(line)]
        if matched:
            hits[os.path.relpath(path, root)] = matched
    return hits


def classify(relpath):
    """A one-word hint at how this dependent breaks, so a plan can triage.

    'compile' sites announce themselves; 'runtime' and 'prose' are the ones that
    pass CI and fail later, which is exactly how both E2 bounces happened.
    """
    if relpath.startswith("planning/tests/"):
        return "prose"
    if relpath.startswith(("test/", "integration_test/")):
        return "runtime"
    return "compile"


def main():
    argv = [a for a in sys.argv[1:] if a != "--json"]
    as_json = "--json" in sys.argv
    if not argv:
        print(__doc__, file=sys.stderr)
        sys.exit(1)

    root = boards.project_root()
    report = {sym: find(sym, root) for sym in argv}

    if as_json:
        print(json.dumps(report, indent=1, sort_keys=True))
        return

    total_files = set()
    for symbol, hits in report.items():
        print(f"\n=== {symbol} — {len(hits)} file(s) ===")
        if not hits:
            print("  (no references — check the spelling before trusting this)")
            continue
        for relpath in sorted(hits):
            lines = hits[relpath]
            shown = ",".join(str(n) for n in lines[:8])
            more = f" (+{len(lines) - 8} more)" if len(lines) > 8 else ""
            print(f"  [{classify(relpath):<7}] {relpath}:{shown}{more}")
            total_files.add(relpath)

    print(f"\n{len(total_files)} distinct file(s) across {len(report)} symbol(s).")
    print("Every one of them needs an owning ticket in the build plan. "
          "scripts/lint-plan.py fails the plan if any is left unmentioned.")


if __name__ == "__main__":
    main()
