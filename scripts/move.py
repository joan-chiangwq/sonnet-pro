#!/usr/bin/env python3
"""The one way a status changes. Each move checks its evidence itself.

  python3 scripts/move.py approve                       owner approved docs/IDEA.md
  python3 scripts/move.py <S1|S1-T2|Q1> <status>        move an item forward
  python3 scripts/move.py verdict <S1> plan|final pass|fail "<findings>"
  python3 scripts/move.py rebar <S1> "<why>"            reviewer re-froze a fixed test
  python3 scripts/move.py owner <S1> resume "<call>"    owner restarts a stopped stage
  python3 scripts/move.py catchup                       bring main into this branch

approve and owner are typed by the owner (`! python3 scripts/move.py approve`);
the guard_lanes hook refuses them from any agent, the session included.

Stage:  draft -> bar -> ready -> building -> review -> (ship.py) shipped
Ticket: todo -> building -> built          Quick: todo -> building -> built -> (ship.py)
Who may run which command is enforced by the guard_lanes hook.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kit  # noqa: E402
from kit import KitError  # noqa: E402

FORWARD = {
    kit.STAGE: {"draft": "bar", "bar": "ready", "ready": "building", "building": "review"},
    kit.TICKET: {"todo": "building", "building": "built"},
    kit.QUICK: {"todo": "building", "building": "built"},
}
BRANCH_PREFIX = {kit.STAGE: "stage/", kit.QUICK: "quick/"}


def require(cond, msg):
    if not cond:
        raise KitError(msg)


def require_clean():
    stray = kit.dirty()
    require(not stray, "uncommitted changes: " + ", ".join(stray[:8]) +
            " — commit (or remove) them first.")


def on_branch(name):
    require(kit.branch() == name, f"switch to {name} first (now on {kit.branch()}).")


def bar_unchanged(stage_id, rec):
    acc = f"{kit.config()['acceptance_dir']}/{stage_id}"
    require(rec.get("bar_sha"), f"{stage_id} has no frozen bar.")
    require(not kit.git("diff", "--name-only", rec["bar_sha"], "HEAD", "--", acc),
            f"acceptance tests in {acc} changed after the reviewer froze them. Only the "
            "reviewer may change the bar (move.py rebar).")


def checks(stage=None):
    ok, out = kit.run_checks(stage)
    print(out)
    require(ok, "checks failed — fix them, then try again.")


def ticket_evidence(item, rec):
    """A built ticket = committed, in scope, checks green now."""
    require_clean()
    base = rec.get("base_sha")
    require(base, f"{item['id']} has no start point; it was never moved to building.")
    tag = f"({item['id']})"
    require(any(tag in s for s in kit.subjects_since(base)),
            f"no commit with scope {tag} since {item['id']} started.")
    allowed = kit.ticket_files(item) + list(kit.RECORDS) + kit.config()["always_allowed"]
    stray = [p for p in kit.changed_since(base) if not kit.within(p, allowed)]
    require(not stray, f"{item['id']} changed files outside its 'files:' list: "
            + ", ".join(stray[:8]) + ". Revert them or ask the session to widen the ticket.")
    checks()


def move_stage(item, rec, new, items, state):
    sid, cfg = item["id"], kit.config()
    if new == "bar":
        require(state["approved"], "the owner hasn't approved docs/IDEA.md yet.")
        tickets = kit.children(items, sid)
        require(item["fields"].get("goal"), f"{sid} needs a 'Goal:' line.")
        require(1 <= len(tickets) <= cfg["max_tickets"],
                f"{sid} has {len(tickets)} tickets; a stage holds 1–{cfg['max_tickets']}. Split it.")
        for t in tickets:
            require(kit.ticket_files(t) and t["fields"].get("done when"),
                    f"{t['id']} needs 'files:' and 'done when:' lines.")
        busy = [i for i, r in state["items"].items()
                if r["status"] in ("bar", "ready", "building", "review", "stopped")
                and kit.kind_of(i) != kit.TICKET]
        require(not busy, f"{', '.join(busy)} is still open; the kit builds one at a time.")
        require_clean()
        main = cfg["main_branch"]
        on_branch(main)
        name = BRANCH_PREFIX[kit.STAGE] + sid
        require(not kit.branch_exists(name), f"branch {name} already exists.")
        kit.git("switch", "-q", "-c", name)
    elif new == "ready":
        on_branch(BRANCH_PREFIX[kit.STAGE] + sid)
        acc = f"{cfg['acceptance_dir']}/{sid}"
        require(os.path.isdir(kit.path(acc)) and os.listdir(kit.path(acc)),
                f"no acceptance tests in {acc}.")
        require_clean()
        if item["fields"].get("careful", "").lower().startswith("y"):
            require(rec["verdicts"].get("plan", {}).get("result") == "pass",
                    f"{sid} is Careful: yes — it needs a plan 'pass' verdict first.")
        rec["bar_sha"] = kit.git("rev-parse", "HEAD")
    elif new == "building":
        on_branch(BRANCH_PREFIX[kit.STAGE] + sid)
        require_clean()
    elif new == "review":
        on_branch(BRANCH_PREFIX[kit.STAGE] + sid)
        open_ = [t["id"] for t in kit.children(items, sid)
                 if state["items"][t["id"]]["status"] != "built"]
        require(not open_, "tickets not built yet: " + ", ".join(open_))
        require_clean()
        bar_unchanged(sid, rec)
        checks(stage=sid)


def move_ticket(item, rec, new, items, state):
    stage = state["items"][item["parent"]]
    on_branch(BRANCH_PREFIX[kit.STAGE] + item["parent"])
    if new == "building":
        require(stage["status"] == "building", f"{item['parent']} isn't building yet.")
        busy = [i for i, r in state["items"].items()
                if r["status"] == "building" and kit.kind_of(i) != kit.STAGE]
        require(not busy, f"{', '.join(busy)} is mid-build; one ticket at a time.")
        require_clean()
        rec["base_sha"] = kit.git("rev-parse", "HEAD")
    elif new == "built":
        bar_unchanged(item["parent"], stage)
        ticket_evidence(item, rec)


def move_quick(item, rec, new, items, state):
    qid = item["id"]
    if new == "building":
        require(state["approved"], "the owner hasn't approved docs/IDEA.md yet.")
        require(kit.ticket_files(item) and item["fields"].get("done when"),
                f"{qid} needs 'files:' and 'done when:' lines.")
        busy = [i for i, r in state["items"].items()
                if r["status"] in ("bar", "ready", "building", "review", "stopped")]
        require(not busy, f"{', '.join(busy)} is still open; one at a time.")
        require_clean()
        on_branch(kit.config()["main_branch"])
        kit.git("switch", "-q", "-c", BRANCH_PREFIX[kit.QUICK] + qid)
        rec["base_sha"] = kit.git("rev-parse", "HEAD")
    elif new == "built":
        on_branch(BRANCH_PREFIX[kit.QUICK] + qid)
        ticket_evidence(item, rec)


def save(items_text, item_id, status, state, actor, note=""):
    text = kit.set_board_status(items_text, item_id, status)
    state["items"][item_id]["status"] = status
    with open(kit.path(kit.BOARD), "w", encoding="utf-8") as f:
        f.write(text)
    kit.write_state(state)
    kit.log(actor, "move", item_id, f"{status} {note}".strip())
    kit.commit_records(item_id, f"move to {status}")
    print(f"{item_id} -> {status}")


def cmd_move(item_id, new):
    text = kit.read_board()
    items, state = kit.load()
    item = kit.find(items, item_id)
    rec = state["items"][item_id]
    cur = rec["status"]
    require(FORWARD[item["kind"]].get(cur) == new,
            f"{item_id} is '{cur}'; the next step is "
            f"'{FORWARD[item['kind']].get(cur, 'ship.py (or an owner/verdict command)')}'.")
    {kit.STAGE: move_stage, kit.TICKET: move_ticket, kit.QUICK: move_quick}[item["kind"]](
        item, rec, new, items, state)
    save(text, item_id, new, state, "move")


def cmd_approve():
    idea = kit.path("docs/IDEA.md")
    require(os.path.exists(idea), "docs/IDEA.md is missing.")
    with open(idea, encoding="utf-8") as f:
        body = f.read()
    require("placeholder" not in body and "<app name>" not in body,
            "docs/IDEA.md is still the blank template.")
    items, state = kit.load()
    state["approved"] = True
    kit.write_state(state)
    kit.log("owner", "approve", "IDEA", "")
    kit.commit_records("idea", "owner approved the idea")
    print("idea approved")


def cmd_verdict(stage_id, kind, result, findings):
    require(kind in ("plan", "final") and result in ("pass", "fail"),
            "usage: verdict <S1> plan|final pass|fail \"<findings>\"")
    text = kit.read_board()
    items, state = kit.load()
    item = kit.find(items, stage_id)
    require(item["kind"] == kit.STAGE, "verdicts are for stages.")
    rec = state["items"][stage_id]
    if kind == "plan":
        require(rec["status"] == "bar", f"{stage_id} must be at 'bar' for a plan verdict.")
        require(item["fields"].get("careful", "").lower().startswith("y"),
                f"{stage_id} isn't Careful: yes; it has no plan review.")
    else:
        require(rec["status"] == "review", f"{stage_id} must be at 'review'.")
        ok, out = kit.run_checks(stage=stage_id)
        print(out)
        require(result == "fail" or ok, "checks fail — a pass verdict needs them green.")
    rec["verdicts"][kind] = {"result": result, "findings": findings}
    if kind == "plan" and result == "fail":
        rec["plan_fails"] = rec.get("plan_fails", 0) + 1
        if rec["plan_fails"] >= kit.config()["max_plan_fails"]:
            rec["resume_to"] = "bar"
            save(text, stage_id, "stopped", state, "reviewer", f"plan fail #{rec['plan_fails']}")
            print("STOPPED: the plan failed review twice. The session brings this to the owner.")
            return
    if kind == "final" and result == "fail":
        rec["bounces"] = rec.get("bounces", 0) + 1
        new = "stopped" if rec["bounces"] >= 2 else "building"
        rec["resume_to"] = "building"
        save(text, stage_id, new, state, "reviewer", f"final fail #{rec['bounces']}")
        if new == "stopped":
            print("STOPPED: second fail. The session must bring this to the owner.")
        return
    kit.write_state(state)
    kit.log("reviewer", "verdict", stage_id, f"{kind} {result}")
    kit.commit_records(stage_id, f"{kind} verdict {result}")
    print(f"{stage_id} {kind} verdict: {result}")


def cmd_rebar(stage_id, why):
    items, state = kit.load()
    rec = state["items"][kit.find(items, stage_id)["id"]]
    require(rec["status"] in ("building", "review"), f"{stage_id} isn't being built.")
    require_clean()
    rec["bar_sha"] = kit.git("rev-parse", "HEAD")
    kit.write_state(state)
    kit.log("reviewer", "rebar", stage_id, why)
    kit.commit_records(stage_id, "reviewer re-froze the bar")
    print(f"{stage_id} bar re-frozen")


def cmd_owner(stage_id, action, call):
    require(action == "resume", "usage: owner <S1> resume \"<owner's call>\"")
    text = kit.read_board()
    items, state = kit.load()
    rec = state["items"][kit.find(items, stage_id)["id"]]
    require(rec["status"] == "stopped", f"{stage_id} isn't stopped.")
    rec["bounces"] = rec["plan_fails"] = 0
    save(text, stage_id, rec.pop("resume_to", "building"), state, "owner", call)


def cmd_catchup():
    """Bring main into the current stage/quick branch. Conflicts are left for the
    builder to resolve, then commit with `🔀 merge(<id>): bring main in`."""
    here, main = kit.branch(), kit.config()["main_branch"]
    require(here.startswith(("stage/", "quick/")), "catchup runs on a stage/ or quick/ branch.")
    require_clean()
    res = kit.git("merge", "--no-edit", "-q", main, check=False)
    conflicts = kit.git("diff", "--name-only", "--diff-filter=U")
    if conflicts:
        print("CONFLICTS — resolve these, `git add` them, then commit "
              f"`🔀 merge({here.split('/')[1]}): bring main in`:\n  " + conflicts.replace("\n", "\n  "))
        return 1
    require(not kit.merging(), f"merging {main} failed: {res}")
    print(f"{main} brought into {here}")
    return 0


def main(argv):
    try:
        if argv == ["approve"]:
            cmd_approve()
        elif argv == ["catchup"]:
            return cmd_catchup()
        elif len(argv) == 5 and argv[0] == "verdict":
            cmd_verdict(*argv[1:])
        elif len(argv) == 3 and argv[0] == "rebar":
            cmd_rebar(argv[1], argv[2])
        elif len(argv) == 4 and argv[0] == "owner":
            cmd_owner(*argv[1:])
        elif len(argv) == 2 and kit.HEADER_RE.match(f"## {argv[0]} — x"):
            cmd_move(*argv)
        else:
            print(__doc__)
            return 2
    except KitError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
