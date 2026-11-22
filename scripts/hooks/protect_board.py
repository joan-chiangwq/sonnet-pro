#!/usr/bin/env python3
"""PreToolUse (Edit|Write|Bash): statuses change only through move.py / ship.py.

- planning/state.json and planning/log.txt are never edited by hand.
- planning/board.md may be edited (new stages, tickets, gap notes), but an
  existing status may not change, a new item must start at its entry status,
  and a ticket's `files:` list is frozen once its stage is past 'bar'.
- Shell commands may not write to those files or call the kit core directly;
  only the kit's own scripts and read-only commands may touch them.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _hook import bare, deny, kit, read_input, rel, single_git  # noqa: E402

RULE = "protect_board"
PROTECTED = re.compile(r"planning/(board\.md|state\.json|log\.txt)|\bimport kit\b|\bfrom kit\b|scripts/kit\.py")
SANCTIONED = re.compile(r"^\s*python3\s+scripts/(move|status|check|ship)\.py(\s+[^;&|<>`$()]*)?$")
READ_ONLY = re.compile(r"^\s*(cat|head|tail|grep|rg|wc|less|git\s+(log|diff|show|status|blame))\b")
WRITES = re.compile(r">|\btee\b|\bsed\s+-i|\bperl\s+-i|\bmv\b|\bcp\b|\brm\b|\btruncate\b")


FROZEN_FROM = ("ready", "building", "review", "stopped", "shipped")


def statuses(text):
    return {i["id"]: (i["kind"], i["fields"].get("status", "").lower())
            for i in kit.parse_board(text)}


def files_lists(text):
    return {i["id"]: i["fields"].get("files", "") for i in kit.parse_board(text)}


def check_files(old, new, state):
    before, after = files_lists(old), files_lists(new)
    for item_id, files in after.items():
        if item_id not in before or before[item_id] == files:
            continue
        owner = item_id.split("-")[0] if "-T" in item_id else item_id
        status = state["items"].get(owner, {}).get("status", "")
        frozen = status in FROZEN_FROM or (owner.startswith("Q") and status != "todo")
        if frozen:
            return f"{item_id}'s files: list is frozen ({owner} is '{status}'). A ticket that " \
                   "needs more files is a gap for the session to raise with the owner."
    return None


def check_board(old, new):
    before, after = statuses(old), statuses(new)
    for item_id, (kind, status) in after.items():
        if item_id in before and before[item_id][1] != status:
            return f"{item_id}'s status changed by hand ('{before[item_id][1]}' → '{status}'). " \
                   f"Use `python3 scripts/move.py {item_id} <status>`."
        if item_id not in before and status != kit.ENTRY[kind]:
            return f"new item {item_id} must start at '{kit.ENTRY[kind]}', not '{status}'."
    for item_id, (kind, status) in before.items():
        if item_id not in after and status != kit.ENTRY[kind]:
            return f"{item_id} is '{status}' and can't be removed from the board."
    return None


def main():
    data = read_input()
    tool, ti = data.get("tool_name", ""), data.get("tool_input") or {}
    if tool == "Bash":
        cmd = ti.get("command", "")
        if not PROTECTED.search(cmd) or SANCTIONED.match(bare(cmd)) or single_git(cmd):
            sys.exit(0)
        if READ_ONLY.match(cmd) and not WRITES.search(cmd):
            sys.exit(0)
        deny(RULE, "this command touches the board/state or the kit core directly. "
             "Statuses change only via `python3 scripts/move.py`.", "bash")
    if tool not in ("Edit", "Write"):
        sys.exit(0)
    path_ = rel(ti.get("file_path", ""))
    if path_ in (kit.STATE, kit.LOG):
        deny(RULE, f"{path_} is written only by the kit's scripts.", path_)
    if path_ != kit.BOARD:
        sys.exit(0)
    try:
        old = kit.read_board() if os.path.exists(kit.path(kit.BOARD)) else ""
        if tool == "Write":
            new = ti.get("content", "")
        else:
            a, b = ti.get("old_string", ""), ti.get("new_string", "")
            new = old.replace(a, b) if ti.get("replace_all") else old.replace(a, b, 1)
        problem = check_board(old, new) or check_files(old, new, kit.read_state())
    except Exception as exc:  # fail closed: this call is known to touch the board
        deny(RULE, f"could not verify the board edit ({exc}).", path_)
    if problem:
        deny(RULE, problem, path_)
    sys.exit(0)


if __name__ == "__main__":
    main()
