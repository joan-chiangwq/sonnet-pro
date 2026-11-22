#!/usr/bin/env python3
"""Where things are and the one next step. Also writes NEXT.md.

  python3 scripts/status.py

NEXT.md is the backup for a brand-new session; within the same session after a
usage reset, just say "continue".
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kit  # noqa: E402

OPEN = ("bar", "ready", "building", "review", "stopped")


def next_step(items, state):
    if not state["approved"]:
        return ("Owner: read docs/IDEA.md. To approve, type `! python3 scripts/move.py approve` "
                "yourself (agents can't approve for you).")
    recs = state["items"]
    for item in items:
        if item["kind"] == kit.TICKET:
            continue
        iid, st = item["id"], recs[item["id"]]["status"]
        if item["kind"] == kit.QUICK:
            if st in ("todo", "building"):
                return f"Session: dispatch builder with `TICKET: {iid}`."
            if st == "built":
                return f"Session: `python3 scripts/ship.py {iid}`."
            continue
        verdict = recs[iid]["verdicts"].get("final", {}).get("result")
        steps = {
            "draft": f"Session: `python3 scripts/move.py {iid} bar`, then dispatch reviewer "
                     f"with `STAGE: {iid}` `MODE: bar`.",
            "bar": f"Session: dispatch reviewer with `STAGE: {iid}` `MODE: bar`.",
            "ready": f"Session: dispatch builder with `STAGE: {iid}`.",
            "building": f"Session: dispatch builder with `STAGE: {iid}` (it resumes where it stopped).",
            "review": (f"Session: if the pass listed `must-fix:` items, dispatch builder with "
                       f"`STAGE: {iid}` to apply them; then `python3 scripts/ship.py {iid}`."
                       if verdict == "pass" else
                       f"Session: dispatch reviewer with `STAGE: {iid}` `MODE: final`."),
            "stopped": f"Owner: {iid} failed review twice. Session brings both verdicts and "
                       "a recommendation (usually: split the stage). To continue, the owner "
                       f"types `! python3 scripts/move.py owner {iid} resume \"<decision>\"`.",
        }
        if st in steps:
            return steps[st]
    return "Everything on the board is shipped. Session: draft the next stage with the owner."


def render(items, state):
    rows = [f"- **{i['id']}** {i['title']} — `{state['items'][i['id']]['status']}`"
            if i["kind"] != kit.TICKET else
            f"  - {i['id']} {i['title']} — `{state['items'][i['id']]['status']}`"
            for i in items]
    half = [i["id"] for i in items if state["items"][i["id"]]["status"] == "building"
            and i["kind"] != kit.STAGE]
    stray = kit.dirty()
    lines = ["# NEXT", "", f"Idea approved: {'yes' if state['approved'] else 'no'}  ",
             f"Branch: `{kit.branch()}`", "", "## Board", *(rows or ["(empty)"]), ""]
    if half and stray:
        lines += [f"**Half-done:** {half[0]} has uncommitted changes — the builder re-runs "
                  "checks before trusting them.", ""]
    lines += ["## Next", next_step(items, state), ""]
    return "\n".join(lines)


if __name__ == "__main__":
    try:
        items, state = kit.load()
        out = render(items, state)
    except kit.KitError as exc:
        out = f"# NEXT\n\nREFUSED: {exc}\n\nFix this before anything else.\n"
    with open(kit.path("NEXT.md"), "w", encoding="utf-8") as f:
        f.write(out)
    print(out)
