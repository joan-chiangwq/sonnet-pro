#!/usr/bin/env python3
"""Open a patch-lane micro-epic — the one-ticket fix, machinery included.

Run: python3 scripts/draft-patch.py 02-accounts E12 "fix reset-link copy" \\
         "The reset email screen shows the wrong helper text." \\
         --files "lib/ui/reset_screen.txt"

Why this exists. WORKFLOW.md §5 defines the patch lane — a true one-ticket fix
rides a one-paragraph plan template through the light path — but a lane that
must be assembled by hand (board section, contract declaration, plan
paragraph, T0, the ticket) is a lane nobody takes when they are in a hurry,
which is precisely when it is needed. This script builds the whole shape in
one act, on top of draft-epic.py's guarantees (real checkout, entry states,
regenerated index, staged file).

What it writes onto the feature's board, beyond draft-epic's skeleton:
  - `<!-- contract-changes: none -->` — the patch lane's qualifying claim,
    which lint-plan holds the epic to
  - T0 (the reviewer's single acceptance case, landed red) and T1 (the fix),
    with the declared `files: [...]` the overlap gate and L8 read
  - the one-paragraph `## Build plan` from the template: what changes, the
    files touched, how the acceptance case will prove it

Evidence gates are untouched: the reviewer still authors the case, sensors
still gate `built`, QA still re-verifies. The lane removes rounds, never
evidence. Next steps print on success.
"""
import argparse
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import boards  # noqa: E402


def die(msg):
    print(f"DRAFT-PATCH: {msg}", file=sys.stderr)
    sys.exit(1)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("prd_key")
    ap.add_argument("epic")
    ap.add_argument("title")
    ap.add_argument("what", help="one paragraph: the defect or change, plainly")
    ap.add_argument("--files", default="",
                    help="comma-separated files the fix touches (feeds the "
                         "overlap gate and linter L8)")
    a = ap.parse_args()

    if not re.fullmatch(r"E\d+[a-z]?", a.epic):
        die(f"'{a.epic}' is not an epic id (expected E12 or E12b)")

    # draft-epic does the load-bearing part: real checkout, entry states,
    # index regeneration, staging. Reuse it rather than re-implementing.
    p = subprocess.run(
        [sys.executable, os.path.join(HERE, "draft-epic.py"),
         a.prd_key, a.epic, a.title, f"patch: {a.title}"],
        capture_output=True, text=True)
    if p.returncode != 0:
        die(f"draft-epic refused:\n{p.stderr.strip() or p.stdout.strip()}")

    root = boards.project_root()
    board_path, _text, block = boards.find_epic(a.epic, root)
    if not board_path:
        die(f"{a.epic} not found after drafting — draft-epic wrote somewhere "
            "this checkout cannot see")

    files = ", ".join(x.strip() for x in a.files.split(",") if x.strip())
    files_line = f"\n      files: [{files}]" if files else ""
    # One engineer builds every ticket (no agent/model routing), and
    # draft-epic already wrote the `contract-changes: none` line this lane
    # claims — a second copy made lint and readers see two declarations.
    section = f"""
- [ ] {a.epic}-T0 — land the reviewer's acceptance case (compile + recorded red run) — deps: [] — status: planned
      Spec: wire the single acceptance case for this patch as a failing test.
- [ ] {a.epic}-T1 — {a.title} — deps: [{a.epic}-T0] — status: planned{files_line}
      Spec: {a.what}

## Build plan — {a.epic}

**Patch lane (one-paragraph plan, WORKFLOW.md §5).** What changes: {a.what}
Files touched: {files or "[declare before dispatch — the overlap gate reads this]"}.
Proof: the single acceptance case the reviewer authors at Gate 2 (`--light`),
red at T0, green when T1 lands. `contract-changes: none` is the lane's
qualifying claim — if that stops being true, this is not a patch; take the
flash lane or the full path.
"""
    with open(board_path, encoding="utf-8") as f:
        text = f.read()
    # Insert after the epic's whole header block (header, Goal/Tests/Build
    # plan lines, the contract-changes declaration) — inserting after the
    # first line split that block and stranded its Tests/Build-plan lines.
    m = re.search(rf"^###\s+{re.escape(a.epic)}\s+—[^\n]*\n(?:(?!###)[^\n]*\n)*?"
                  r"<!-- contract-changes:[^\n]*\n", text, re.M)
    if not m:
        die(f"could not locate {a.epic}'s header block in {board_path}")
    text = text[:m.end()] + section + text[m.end():]
    with open(board_path, "w", encoding="utf-8") as f:
        f.write(text)
    subprocess.run(["git", "-C", root, "add", os.path.relpath(board_path, root)],
                   capture_output=True)

    print(f"DRAFT-PATCH: {a.epic} opened on {os.path.relpath(board_path, root)}.")
    print("Next: lint it (python3 scripts/lint-plan.py " + a.epic + "), request "
          "Gate 2 with --light (the reviewer authors the one case), then the "
          "normal build/QA path. Evidence gates are unchanged.")


if __name__ == "__main__":
    main()
