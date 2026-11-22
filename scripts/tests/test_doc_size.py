#!/usr/bin/env python3
"""The document-size ratchet — "documents stay succinct," enforced.

Long documents breed hallucination and churn: agents pay to re-read them on
every dispatch, and prose that grows without limit is where duplicated and
stale rules hide. This test pins a line-count ceiling on every core document.

The ratchet principle: **shrinking is always free; growing past the ceiling is
a deliberate act** — whoever needs the room moves the ceiling here, in the
same commit, where the diff makes the trade visible to review. A failure of
this test is never fixed by deleting the test's line; it is fixed by cutting
the document (move history to an archive, say it once and link) or by
consciously raising the ceiling with the reasoning in the commit message.

Ceilings start ~10% above each document's size at introduction, so normal
editing has headroom and sustained growth does not.
"""

import glob
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# path (or glob) -> max lines
CEILINGS = {
    "WORKFLOW.md": 490,            # slimmed to a spine; §6→WORKFLOW-ENFORCEMENT, §8→GIT
    "WORKFLOW-ENFORCEMENT.md": 290,  # extracted §6 (hooks + scripts)
    "GIT.md": 200,                # extracted §8 (branches, commits, merges)
    "PATHWAYS.md": 150,           # the three entry pathways as trigger→stage tables
    "HARNESS-README.md": 290,
    "CLAUDE.md": 110,
    "README.md": 130,
    "planning/HARNESS.md": 300,   # headroom for a filled-in template
    "planning/BOARD.md": 120,
    ".claude/agents/*.md": 90,   # per file
}

failures = []
checked = 0

for pattern, ceiling in CEILINGS.items():
    paths = sorted(glob.glob(os.path.join(ROOT, pattern)))
    if not paths and "*" not in pattern:
        failures.append(f"{pattern}: file missing — the ratchet guards it, "
                        "so its removal must be deliberate (delete its line "
                        "here in the same commit)")
        continue
    for path in paths:
        rel = os.path.relpath(path, ROOT)
        with open(path, encoding="utf-8") as fh:
            lines = sum(1 for _ in fh)
        checked += 1
        status = "PASS" if lines <= ceiling else "FAIL"
        print(f"  {status}  {rel}: {lines}/{ceiling} lines")
        if lines > ceiling:
            failures.append(
                f"{rel}: {lines} lines exceeds its ceiling of {ceiling}. "
                "Cut it (archive history, say it once and link) or raise the "
                "ceiling in scripts/tests/test_doc_size.py in this commit, "
                "with the reasoning in the commit message.")

print()
if failures:
    print(f"{len(failures)} document(s) over their ceiling:", file=sys.stderr)
    for f in failures:
        print(f"  {f}", file=sys.stderr)
    sys.exit(1)
print(f"all {checked} core documents are within their ceilings")
