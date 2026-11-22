#!/usr/bin/env python3
"""Create a feature board so the pipeline can actually see the epic.

Run: python3 scripts/draft-epic.py 03-core-flows E3 "Core Flows" \
         "ship the core loop on real screens"

Why this exists. E3's board was written by hand into a git worktree: thirteen
fully-specified tickets, Gate 1 approved — and invisible. The gate hook resolves
boards from the session's project directory, the file was untracked on a branch
nothing else had checked out, and `planning/BOARD.md` still read `not drafted`.
Every planner dispatch was denied for an epic that was, by any human reading,
ready to plan.

Status *transitions* have been scripted since E1. Epic *creation* was the one
step still done freehand, and it is the step with three separate things to get
right — the board file, the index row, and being committed somewhere the gates
look. So it gets a script too.

What it guarantees:
  - in a parallel feature's worktree, every dispatch must carry its WORKTREE: line
  - the epic starts at `Status: draft` and tickets at `status: planned`, the
    entry states the protection hook requires
  - `planning/BOARD.md`'s row is regenerated from state, not hand-typed
  - the file is `git add`ed, so it exists for anything that reads the branch

It deliberately does not commit. Staging is enough for the gates to see it, and
committing is the author's call.
"""
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boards  # noqa: E402

TEMPLATE = """# Board — {title}

**Feature PRD:** [`planning/prds/{key}.md`](../prds/{key}.md)
**Index:** [`planning/BOARD.md`](../BOARD.md) — pipeline-status table, build order, routing policy, ticket format

One feature board per feature PRD. Statuses here move **only** via
`python3 scripts/advance-status.py` — a PreToolUse hook denies direct status
edits in this file exactly as it does in the index.

---

### {epic} — {title}   [source: planning/prds/{key}.md]
Goal: {goal}   Status: draft
Tests: planning/tests/{epic}.md   (written by adversarial-reviewer at Gate 2)
Build plan: *(appended by the engineer; reviewed at Gate 2 before the build)*

<!-- contract-changes: none -->
<!-- Name every released symbol this epic changes, comma-separated, before
     requesting Gate 2. scripts/lint-plan.py resolves each one to its dependents
     and fails the plan if any is left without an owning ticket. `none` is a
     claim, not a default — an epic that amends released code and declares
     `none` is how E2 bounced twice. -->

*Tickets are drafted by product-manager below, each at `status: planned`.*
"""


def die(msg):
    print(f"DRAFT-EPIC: {msg}", file=sys.stderr)
    sys.exit(1)


def main():
    if len(sys.argv) != 5:
        print(__doc__, file=sys.stderr)
        sys.exit(1)
    key, epic, title, goal = sys.argv[1:5]

    if not re.fullmatch(r"E\d+[a-z]?", epic):
        die(f"epic id '{epic}' should look like E3, or E3b for a sub-epic")
    key = os.path.basename(key)
    key = key[:-3] if key.endswith(".md") else key

    root = boards.project_root()
    if "/.claude/worktrees/" in root.replace(os.sep, "/"):
        # A parallel feature (owner ruling 2026-10-29) lives in its own worktree;
        # the dispatch gate finds its epics through a WORKTREE: line.
        print(f"draft-epic: worktree {root} — dispatch this feature's agents "
              f"with 'WORKTREE: {root}'")

    prd = os.path.join(root, "planning", "prds", f"{key}.md")
    if not os.path.isfile(prd):
        die(f"no PRD at planning/prds/{key}.md — product-manager writes that first")

    existing_path, _, _ = boards.find_epic(epic, root)
    if existing_path:
        die(f"{epic} already exists in {os.path.relpath(existing_path, root)} — "
            "use Edit to add tickets, never a second board")

    path = os.path.join(boards.boards_dir(root), f"{key}.md")
    if os.path.exists(path):
        # The feature's board already exists: a sub-epic (E2b) or follow-up epic
        # for the same PRD is APPENDED as a new section, never a second file —
        # one board per feature PRD is what lets an agent read one file and see
        # the whole feature.
        section_start = TEMPLATE.index("### {epic}")
        section = TEMPLATE[section_start:].format(key=key, epic=epic,
                                                  title=title, goal=goal)
        with open(path, encoding="utf-8") as f:
            existing = f.read()
        with open(path, "a", encoding="utf-8") as f:
            f.write(("" if existing.endswith("\n\n") else "\n") + "---\n\n" + section)
        print(f"appended {epic} to existing board {os.path.relpath(path, root)}")
    else:
        os.makedirs(boards.boards_dir(root), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(TEMPLATE.format(key=key, epic=epic, title=title, goal=goal))

    try:
        import status
        status.write_board(status.rows())
        index_note = "planning/BOARD.md row regenerated"
    except Exception as e:  # noqa: BLE001
        index_note = f"WARNING: could not refresh BOARD.md ({e}) — run scripts/status.py"

    try:
        subprocess.run(["git", "add", path], cwd=root, check=True,
                       capture_output=True)
        staged = "staged"
    except Exception:  # noqa: BLE001
        staged = "WARNING: git add failed — stage it before dispatching a planner"

    rel = os.path.relpath(path, root)
    print(f"created {rel} — {epic} at Status: draft")
    print(f"  {index_note}")
    print(f"  {staged}")
    print(f"\nNext: product-manager drafts the tickets into {rel}, each at "
          "`status: planned`, then Gate 1 on the PRD if it has not run.")


if __name__ == "__main__":
    main()
