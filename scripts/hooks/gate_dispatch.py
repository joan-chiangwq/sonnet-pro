#!/usr/bin/env python3
"""PreToolUse (Agent): builder and reviewer start only in the right order.

  reviewer  needs `STAGE: S<n>` + `MODE: bar`   (stage at 'bar')
                                 or `MODE: fix`   (stage 'building' or 'review': repair a test)
                                 or `MODE: final` (stage at 'review')
  builder   needs `STAGE: S<n>` (stage 'ready' or 'building', or 'review' after a
                 final pass, to apply its must-fix items)
                 or `TICKET: Q<n>` (quick ticket 'todo' or 'building')
Both need the owner's approval of docs/IDEA.md and a board that agrees with
state.json. Other agent types (search, planning helpers) pass untouched.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _hook import deny, kit, read_input  # noqa: E402

RULE = "gate_dispatch"
GATED = ("builder", "reviewer")


def field(prompt, name, pattern):
    m = re.search(rf"\b{name}:\s*({pattern})\b", prompt)
    return m.group(1) if m else None


def main():
    data = read_input()
    ti = data.get("tool_input") or {}
    agent = (ti.get("subagent_type") or "").split(":")[-1]
    if agent not in GATED:
        sys.exit(0)
    prompt = ti.get("prompt", "")
    try:
        items, state = kit.load()
    except kit.KitError as exc:
        deny(RULE, f"{exc}\nFix the board before dispatching.", agent)
    if not state["approved"]:
        deny(RULE, "the owner hasn't approved docs/IDEA.md (`move.py approve`).", agent)

    def status_of(item_id):
        rec = state["items"].get(item_id)
        if rec is None:
            deny(RULE, f"{item_id} is not on the board.", item_id)
        return rec["status"]

    stage = field(prompt, "STAGE", r"S\d+")
    if agent == "reviewer":
        mode = field(prompt, "MODE", r"bar|fix|final")
        if not stage or not mode:
            deny(RULE, "reviewer prompts need `STAGE: S<n>` and `MODE: bar|fix|final`.", agent)
        need = {"bar": ("bar",), "fix": ("building", "review"), "final": ("review",)}[mode]
        if status_of(stage) not in need:
            deny(RULE, f"MODE: {mode} needs {stage} at {' or '.join(need)} (it is "
                 f"'{status_of(stage)}'). Run `python3 scripts/status.py` for the next step.", stage)
        sys.exit(0)

    ticket = field(prompt, "TICKET", r"Q\d+")
    if stage and status_of(stage) in ("ready", "building"):
        sys.exit(0)
    final = state["items"].get(stage or "", {}).get("verdicts", {}).get("final", {})
    if stage and status_of(stage) == "review" and final.get("result") == "pass":
        sys.exit(0)  # applying the pass verdict's must-fix items
    if ticket and status_of(ticket) in ("todo", "building"):
        sys.exit(0)
    target = stage or ticket
    if not target:
        deny(RULE, "builder prompts need `STAGE: S<n>` or `TICKET: Q<n>`.", agent)
    deny(RULE, f"{target} is '{status_of(target)}' — not ready for the builder. "
         "Run `python3 scripts/status.py` for the next step.", target)


if __name__ == "__main__":
    main()
