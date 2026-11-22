#!/usr/bin/env python3
"""Shared-tree drift detector — builders working outside their sandbox.

Why this exists. The dispatch gate guarantees every builder is *given* its own
worktree, but nothing can stop an agent that is already running from wandering
into the shared checkout — that exact drift once went unnoticed for a whole
epic and cost three builder sessions. Prevention is impossible mid-flight;
early detection is not, because the drift has a git fingerprint: builder work
is supposed to arrive on a feature branch **as merge commits** from worktree
branches, so a ticket-scoped commit sitting directly on the feature branch's
first-parent line (not a merge, not pipeline bookkeeping) means someone built
in the shared tree.

  python3 scripts/drift-check.py                 # every feature/* branch
  python3 scripts/drift-check.py feature/02-accounts

Detection only — it flags, names the commits, and exits 1; a human (or the
orchestrator, which runs this in its wake-up sweep) judges. The planner's own
legitimate first-parent commits (merges, state churn, docs) don't match the
fingerprint: they are merge commits or carry no ticket scope.
"""
import os
import re
import subprocess
import sys

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))

# A builder commit is ticket-scoped: type(E<n>-T<m>): ... (bracket-free too).
TICKET_SCOPE = re.compile(r"\(?(E\d+[a-z]?-T\d+)\)?:")
# Salvage commits are the orchestrator's sanctioned rescue of a dead builder —
# they land on the BUILDER's branch and reach the feature via merge; one found
# directly on first-parent is still drift, so they are deliberately not exempt.


def git(*args):
    p = subprocess.run(["git", "-C", ROOT, *args],
                       capture_output=True, text=True, timeout=30)
    return p.returncode, p.stdout


def feature_branches():
    code, out = git("for-each-ref", "--format=%(refname:short)",
                    "refs/heads/feature/")
    return [b for b in out.splitlines() if b.strip()] if code == 0 else []


def drift_on(branch):
    """Ticket-scoped, non-merge commits on the branch's first-parent line."""
    code, out = git("log", "--first-parent", "--no-merges",
                    "--format=%h|%s", branch)
    if code != 0:
        return None  # branch unreadable — reported, not swallowed
    hits = []
    for line in out.splitlines():
        h, _, subject = line.partition("|")
        m = TICKET_SCOPE.search(subject)
        if m:
            hits.append((h, m.group(1), subject.strip()[:70]))
    return hits


def main():
    branches = sys.argv[1:] or feature_branches()
    if not branches:
        print("DRIFT: no feature branches — nothing to check.")
        return 0
    drifted = False
    for branch in branches:
        hits = drift_on(branch)
        if hits is None:
            print(f"DRIFT: cannot read '{branch}' — check the branch name.")
            drifted = True
            continue
        if not hits:
            print(f"DRIFT: {branch} clean — builder work arrives as merges.")
            continue
        drifted = True
        print(f"DRIFT: {branch} has {len(hits)} ticket commit(s) built in the "
              "shared checkout (should have arrived as worktree merges):")
        for h, ticket, subject in hits[:10]:
            print(f"  {h} · {ticket} · {subject}")
        print("  A builder is (or was) working outside its sandbox. Find it "
              "before it dies there: the next agent inherits its half-written "
              "tree. This is a flag, not a wall — judge it.")
    return 1 if drifted else 0


if __name__ == "__main__":
    sys.exit(main())
