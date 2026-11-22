#!/usr/bin/env python3
"""Where the money goes — dispatches by model, per epic and per agent.

Reads planning/.state/pipeline.log (dispatch lines carry `model=<routed>`,
written by the dispatch gate at zero agent cost) and totals them. The point:
routing is uncapped by owner ruling, justified per ticket in writing — this
report is the data side of that bargain, so the mix gets revisited on numbers
instead of feel. Include its epic line in the release note.

  python3 scripts/spend-report.py            # all epics
  python3 scripts/spend-report.py E4         # one epic (tickets included)
"""
import os
import re
import sys
from collections import defaultdict

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, "planning", ".state", "pipeline.log")

DISPATCH_RE = re.compile(
    r"^[^|]*\|[^|]*\|dispatch\|([^|]+)\|(\S+)(?:\s+model=(\S+))?")


def epic_of(ref):
    m = re.match(r"(E\d+[a-z]?)(?:-T\d+)?$", ref)
    return m.group(1) if m else ref


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else None
    if not os.path.exists(LOG):
        print("SPEND: no pipeline log yet — nothing dispatched.")
        return 0
    # epic -> (agent, model) -> count
    tally = defaultdict(lambda: defaultdict(int))
    with open(LOG, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = DISPATCH_RE.match(line)
            if not m:
                continue
            ref, agent, model = m.group(1), m.group(2), m.group(3) or "default"
            epic = epic_of(ref)
            if target and epic != target:
                continue
            tally[epic][(agent, model)] += 1
    if not tally:
        print(f"SPEND: no dispatches recorded"
              + (f" for {target}" if target else "") + ".")
        return 0
    for epic in sorted(tally):
        rows = tally[epic]
        total = sum(rows.values())
        models = defaultdict(int)
        for (_a, mdl), n in rows.items():
            models[mdl] += n
        mix = " · ".join(f"{n} {mdl}" for mdl, n in sorted(models.items()))
        print(f"{epic}: {total} dispatch(es) — {mix}")
        for (agent, mdl), n in sorted(rows.items()):
            print(f"    {agent} ({mdl}): {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
