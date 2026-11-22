#!/usr/bin/env python3
"""Ship a finished stage or quick ticket to main. The only path to main.

  python3 scripts/ship.py S1      (stage at 'review' with a final 'pass')
  python3 scripts/ship.py Q1      (quick ticket at 'built')

Order matters and is fixed: bring main in, re-run checks, record 'shipped',
then merge to main and push. Records never trail the code.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kit  # noqa: E402
from kit import KitError  # noqa: E402


def ship(item_id):
    cfg = kit.config()
    text = kit.read_board()
    items, state = kit.load()
    item = kit.find(items, item_id)
    rec = state["items"][item_id]
    if item["kind"] == kit.STAGE:
        branch = f"stage/{item_id}"
        if rec["status"] != "review" or rec["verdicts"].get("final", {}).get("result") != "pass":
            raise KitError(f"{item_id} needs status 'review' and a final 'pass' verdict.")
        stage_arg = item_id
    elif item["kind"] == kit.QUICK:
        branch = f"quick/{item_id}"
        if rec["status"] != "built":
            raise KitError(f"{item_id} must be 'built' first.")
        stage_arg = None
    else:
        raise KitError("ship a stage or a quick ticket, not a single stage ticket.")

    if kit.branch() != branch:
        raise KitError(f"switch to {branch} first.")
    if kit.dirty():
        raise KitError("uncommitted changes; commit them first.")

    main = cfg["main_branch"]
    kit.git("merge", "--no-edit", "-q", main, check=False)
    if kit.git("diff", "--name-only", "--diff-filter=U"):
        kit.git("merge", "--abort", check=False)
        raise KitError(f"{main} conflicts with {branch}; the builder resolves it on {branch}.")

    ok, out = kit.run_checks(stage_arg)
    print(out)
    if not ok:
        raise KitError("checks fail after bringing main in; nothing was shipped.")

    rec["status"] = "shipped"
    with open(kit.path(kit.BOARD), "w", encoding="utf-8") as f:
        f.write(kit.set_board_status(text, item_id, "shipped"))
    kit.write_state(state)
    kit.log("ship", "move", item_id, "shipped")
    kit.commit_records(item_id, "ship")

    kit.git("switch", "-q", main)
    kit.git("merge", "--no-ff", "-q", "-m", f"🔀 merge({item_id}): ship {item['title']}", branch)
    if kit.git("remote", check=False):
        res = kit.git("push", "-q", "origin", main, check=False)
        print(res or f"pushed {main}")
    print(f"{item_id} shipped to {main}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    try:
        ship(sys.argv[1])
    except KitError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        sys.exit(1)
