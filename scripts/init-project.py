#!/usr/bin/env python3
"""Open the pipeline's on-ramp for a fresh project. Run this once, at the start.

Run: python3 scripts/init-project.py

Why this exists. Every other entry into the pipeline assumes a feature PRD
already exists. A brand-new project has none — just the owner's master intent in
docs/PRD.md — and nothing named the path from "I dropped in my PRD" to "the
pipeline is decomposing it into features." The steps existed (setup-check, then
product-manager in its decompose mode, then a feature board per feature); they
were folklore. This makes the on-ramp a checkable gate: it refuses to hand off
until the kit is actually wired and a real master PRD is present, then prints the
exact sequence for the orchestrator to run.

What it checks, in order:
  - not a builder worktree (scaffolding happens in the main checkout)
  - setup-check is clean — the essentials (planning/HARNESS.md, scripts/sensors.sh,
    CLAUDE.md) are filled, so the pipeline enforces something real
  - docs/PRD.md exists and is a real master PRD, not the shipped placeholder

It deliberately does not dispatch agents or commit. Starting stages is the
orchestrator's job; this only proves the project is ready and shows the way.
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import boards  # noqa: E402


def _load_setup_check():
    """setup-check.py has a hyphen, so it can't be a normal import."""
    path = os.path.join(HERE, "setup-check.py")
    spec = importlib.util.spec_from_file_location("setup_check", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def die(msg):
    print(f"INIT: {msg}", file=sys.stderr)
    sys.exit(1)


def main():
    root = boards.project_root()
    if "/.claude/worktrees/" in root.replace(os.sep, "/"):
        die("this is a builder worktree — scaffold from the main checkout.")

    setup_check = _load_setup_check()
    found = setup_check.scan(root)
    essential = {p: h for p, h in found.items()
                 if p in setup_check.ESSENTIAL_FILES}
    if essential:
        print("INIT: not ready — the kit is not wired to this project yet. The "
              "pipeline enforces nothing real until these are filled:\n",
              file=sys.stderr)
        for path in sorted(essential):
            print(f"  {path}", file=sys.stderr)
        print("\nRun `python3 scripts/setup-check.py` for the full list, fill "
              "them, then re-run this.", file=sys.stderr)
        sys.exit(1)

    master = os.path.join(root, "docs", "PRD.md")
    if not os.path.isfile(master):
        die("no docs/PRD.md — drop your app's master PRD there first. It is the "
            "single product intent this pathway decomposes into features.")
    with open(master, encoding="utf-8") as f:
        text = f.read()
    if not text.strip():
        die("docs/PRD.md is empty — it needs your app's master PRD.")
    if setup_check.PLACEHOLDER.search(text):
        die("docs/PRD.md still holds the shipped placeholders ([APP_NAME], "
            "'[one-line …]'). Replace them with your real product intent.")

    print("INIT: ready to scaffold — kit wired, master PRD present.\n")
    print("The scaffold pathway from here (orchestrator runs it; see PATHWAYS.md §1):")
    print("  1. product-manager reviews docs/PRD.md and runs an ideation pass —")
    print("     surfacing gaps and additional ideas for you to confirm.")
    print("  2. For each feature it identifies, in build order:")
    print('       python3 scripts/draft-feature-prd.py <nn>-<slug> "<Title>" "<goal>"')
    print("     then it fills that feature PRD in and takes it through Gate 1.")
    print("  3. Each approved feature enters the Normal pathway (start-feature →")
    print("     epics → Gate 2 → build → QA → release).")
    print("\nNothing is dispatched or committed here — hand this to the orchestrator.")


if __name__ == "__main__":
    main()
