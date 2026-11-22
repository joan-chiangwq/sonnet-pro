#!/usr/bin/env python3
"""WORKFLOW.md's agent roster must match what the agent files actually say.

The failure this pins: once the roster table listed the planner as
`inherit` while its file said `fable`, and PM/reviewer as `inherit` after both
were pinned to opus — found only because the owner asked why a model looked
wrong. A table nobody checks is a table that drifts, and this one is what a
person reads to understand who runs on what, i.e. where the money goes.

This is the written-once-watched pattern (stall detector, unmerged-release
check): the ground truth is cheap to read — each agent file's `model:`
frontmatter line — so the sensor derives it fresh and compares. The table
stays hand-written because it carries prose the frontmatter doesn't; only the
model column is mechanical, so only the model column is enforced.

Run: python3 scripts/tests/test_doc_truth_sync.py
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))


def frontmatter_models(agents_dir):
    """Each agent's declared model, read from its file's frontmatter."""
    out = {}
    for name in sorted(os.listdir(agents_dir)):
        if not name.endswith(".md"):
            continue
        with open(os.path.join(agents_dir, name), encoding="utf-8") as f:
            text = f.read()
        m = re.search(r"^model:\s*(\S+)", text, re.M)
        if m:
            out[name[:-3]] = m.group(1)
    return out


def roster_models(workflow_text):
    """Each agent's model as the WORKFLOW.md roster table claims it.

    A roster row looks like `| <agent-name> | <model> | ... |`. Qualifiers in
    parentheses — e.g. `inherit (per-dispatch override)` — are the table
    explaining itself, not a different claim; only the first word is the model.
    """
    out = {}
    for m in re.finditer(
            r"^\|\s*([a-z][a-z-]+)\s*\|\s*([a-z][a-z0-9-]*)(?:\s*\([^)]*\))?\s*\|",
            workflow_text, re.M):
        out[m.group(1)] = m.group(2)
    return out


def drift(agents_dir, workflow_text):
    """Every disagreement between the roster and the files, named plainly."""
    truth = frontmatter_models(agents_dir)
    claimed = roster_models(workflow_text)
    problems = []
    for agent, model in sorted(truth.items()):
        if agent not in claimed:
            problems.append(
                f"{agent}: exists in .claude/agents/ but has no roster row "
                f"in WORKFLOW.md §4")
        elif claimed[agent] != model:
            problems.append(
                f"{agent}: roster says '{claimed[agent]}', the agent file "
                f"says '{model}' — the table has drifted from the truth")
    for agent in sorted(set(claimed) - set(truth)):
        problems.append(
            f"{agent}: has a roster row but no agent file — deleted agent, "
            f"surviving row")
    return problems


results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok and detail:
        print(f"        {detail[:400]}")


print("doc-truth-sync fixtures\n")

# 1. THE check: the real roster against the real files, right now.
with open(os.path.join(REPO, "WORKFLOW.md"), encoding="utf-8") as f:
    workflow = f.read()
agents_dir = os.path.join(REPO, ".claude", "agents")
problems = drift(agents_dir, workflow)
check("the live roster matches the live agent files",
      not problems, "; ".join(problems))

# 2. It fires on the exact drift that happened: table says inherit, file
#    says fable. Synthetic, so the check is proven live and not vacuous.
fake_workflow = "| engineering-planner | inherit | stuff | stuff |\n"
import tempfile
with tempfile.TemporaryDirectory() as tmp:
    with open(os.path.join(tmp, "engineering-planner.md"), "w") as f:
        f.write("---\nname: engineering-planner\nmodel: fable\n---\n")
    found = drift(tmp, fake_workflow)
    check("a model mismatch is caught and named",
          any("drifted" in p for p in found), str(found))

# 3. A qualifier in parentheses is explanation, not drift.
fake_workflow = "| engineering-builder-backend | inherit (per-dispatch override) | x | x |\n"
with tempfile.TemporaryDirectory() as tmp:
    with open(os.path.join(tmp, "engineering-builder-backend.md"), "w") as f:
        f.write("---\nname: engineering-builder-backend\nmodel: inherit\n---\n")
    check("a parenthesised qualifier does not read as drift",
          not drift(tmp, fake_workflow))

# 4. An agent with no roster row at all is drift of the missing-entry kind —
#    the orchestrator was added hours before its row was.
with tempfile.TemporaryDirectory() as tmp:
    with open(os.path.join(tmp, "orchestrator.md"), "w") as f:
        f.write("---\nname: orchestrator\nmodel: fable\n---\n")
    found = drift(tmp, "| product-manager | opus | x | x |\n")
    check("an agent missing from the roster is caught",
          any("no roster row" in p for p in found), str(found))

# 5. And the mirror image: a row surviving its agent's deletion.
with tempfile.TemporaryDirectory() as tmp:
    found = drift(tmp, "| ghost-agent | opus | x | x |\n")
    check("a roster row for a deleted agent is caught",
          any("surviving row" in p for p in found), str(found))

failed = [n for n, ok in results if not ok]
print()
if failed:
    print(f"{len(failed)} fixture(s) failed: {', '.join(failed)}")
    sys.exit(1)
print(f"all {len(results)} doc-truth-sync fixtures pass")
