#!/usr/bin/env python3
"""Stub a numbered feature PRD so the pipeline (and the owner) can see it.

Run: python3 scripts/draft-feature-prd.py 01-foundation "Foundation" \
         "stand up the stack and the first vertical slice"

Why this exists. Decomposing the master PRD (docs/PRD.md) into feature PRDs is
product-manager judgment — which features, in what build order, is a call no
script should make. But *creating* each feature PRD is the same three-part chore
epic creation was before draft-epic.py: a file in the right place, in the
numbered build-order name, staged where the gates look. draft-epic.py already
refuses to run without a feature PRD present; this is the step that puts one
there, so the scaffold pathway is scripted end to end without a script ever
guessing the product.

What it guarantees:
  - the file is created in the real checkout, never a worktree
  - the name is <nn>-<slug> — the digits are build order, the stem is the
    prd-key that start-feature.sh and draft-epic.py key off
  - the master docs/PRD.md exists (a feature refines the master; there must be
    a master to refine)
  - it never overwrites an existing feature PRD
  - the file is `git add`ed, so it exists for anything that reads the branch

It deliberately does not commit, and does not create a board — the board is
draft-epic.py's job, after the PRD clears Gate 1. Staging is enough for the next
stage to see it; committing is the author's call.
"""
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boards  # noqa: E402

TEMPLATE = """# Feature PRD — {title}

**Master:** [`docs/PRD.md`](../../docs/PRD.md) — the product intent this refines
**Board:** created by `scripts/draft-epic.py` after this PRD clears Gate 1

Goal: {goal}

## Purpose
*(What user-facing outcome this feature delivers, and why it is its own feature.)*

## In scope
-

## Out of scope
-

## Decisions (with rationale)
- *(Make the call a competent founder would; mark costly-to-reverse ones ⚠️.)*

## Edge cases (with resolutions)
-

## Dependencies on sibling PRDs
- *(Named feature PRDs this one builds on; one-way, in build order.)*
"""


def die(msg):
    print(f"DRAFT-FEATURE-PRD: {msg}", file=sys.stderr)
    sys.exit(1)


def main():
    if len(sys.argv) != 4:
        print(__doc__, file=sys.stderr)
        sys.exit(1)
    key, title, goal = sys.argv[1:4]

    key = os.path.basename(key)
    key = key[:-3] if key.endswith(".md") else key
    if not re.fullmatch(r"\d\d-[a-z0-9][a-z0-9-]*", key):
        die(f"key '{key}' should look like 01-foundation — two digits of build "
            "order, then a lowercase slug")

    root = boards.project_root()
    if "/.claude/worktrees/" in root.replace(os.sep, "/"):
        # A parallel feature (owner ruling 2026-10-29) lives in its own
        # worktree; the dispatch gate finds it through a WORKTREE: line.
        print(f"draft-feature-prd: worktree {root} — dispatch this feature's "
              f"agents with 'WORKTREE: {root}'")

    master = os.path.join(root, "docs", "PRD.md")
    if not os.path.isfile(master):
        die("no docs/PRD.md — a feature PRD refines the master, so there must be "
            "a master first. Run scripts/init-project.py.")

    prds_dir = os.path.join(root, "planning", "prds")
    path = os.path.join(prds_dir, f"{key}.md")
    if os.path.exists(path):
        die(f"{os.path.relpath(path, root)} already exists — Edit it, never a "
            "second file for the same feature.")

    os.makedirs(prds_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(TEMPLATE.format(title=title, goal=goal))

    try:
        subprocess.run(["git", "add", path], cwd=root, check=True,
                       capture_output=True)
        staged = "staged"
    except Exception:  # noqa: BLE001
        staged = "WARNING: git add failed — stage it before the PM fills it in"

    rel = os.path.relpath(path, root)
    print(f"created {rel} — feature PRD stub for {key}")
    print(f"  {staged}")
    print(f"\nNext: product-manager fills in {rel} from docs/PRD.md, then "
          f"`bash scripts/start-feature.sh {key}` and Gate 1 on the PRD.")


if __name__ == "__main__":
    main()
