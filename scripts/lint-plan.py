#!/usr/bin/env python3
"""Mechanical checks on a build plan, before a reviewer spends an hour on it.

Run: python3 scripts/lint-plan.py E2

Why this exists. E2's two Gate-2 bounces cost roughly three hours of wall clock
and two full Opus review passes. Re-reading the twelve findings afterwards, most
were not judgment at all — a plan claiming nine providers where the file has
seven, "five commits behind" where git said six, a port placed in a directory
the architecture rules forbid importing from, released test files that appear
nowhere in the plan. A reviewer had to grep to find them. A script can.

So this is the cheap sensor that was missing between "plan written" and "plan
reviewed". It does not judge design — that is adversarial-reviewer's job and
always will be. It proves the plan's *factual* claims about the tree, so the
expensive review is spent on the parts only judgment can settle.

Checks:
  L1  a `<!-- contract-changes: ... -->` declaration exists (or `none`)
  L2  every dependent of every declared symbol is named somewhere in the plan
  L3  every `path:line` citation resolves to a file that long
  L4  ticket deps reference real tickets and form a DAG
  L5  (retired 2026-10-23: one engineer, one model — tickets carry no routing fields)
  L6  the epic fits one review pass (<= 8 tickets, or a recorded size-waiver)

L2 is the one that matters. It is the closed loop against enumeration-by-recall:
scripts/dependents.py finds what references a changed symbol, and this refuses a
plan that forgot any of it. Both E2 bounces were exactly that omission.

Exit 0 = clean. Exit 1 = findings, printed with the fix.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boards  # noqa: E402
import dependents  # noqa: E402

PLAN_RE = re.compile(r"^##\s+Build plan\b.*?(?=\Z)", re.M | re.S)
CONTRACT_RE = re.compile(r"<!--\s*contract-changes:\s*(.*?)\s*-->", re.I | re.S)
# A citation is a path with a line number: lib/app/bootstrap.<ext>:74. Trailing
# STACK: extend the root list / extensions below for your source layout.
# punctuation and ranges (:74-80) are tolerated; only the first number is checked.
CITATION_RE = re.compile(r"\b((?:lib|test|tool|integration_test)/[\w/.-]+\.\w+):(\d+)")
# The whole ticket line, captured intact — the fields are then pulled out of it
# individually. An earlier version tried to capture them positionally in one
# pattern; the optional deps group let the non-greedy middle collapse to empty,
# so every ticket read as unrouted. Parse the line, then the fields.
TICKET_RE = re.compile(r"^-\s*\[[ x]\]\s*(E\d+[a-z]?-T\d+)\b(.*)$", re.M)
SIZE_WAIVER_RE = re.compile(r"<!--\s*size-waiver:\s*(.+?)\s*-->", re.I | re.S)
# Past this, one adversarial pass cannot hold the whole plan, and Gate 2 stops
# converging: each round surfaces the layer below the last. E2 (16 tickets)
# bounced 7 times — every bounce a genuinely new defect that had been there
# from round one. The fix is a smaller epic, not a longer review.
MAX_TICKETS = 8
DEPS_RE = re.compile(r"deps:\s*\[([^\]]*)\]")
SEAM_RE = re.compile(r"<!--\s*seam:\s*(.*?)\s*-->", re.I | re.S)
FILES_RE = re.compile(r"files:\s*\[([^\]]*)\]")
# A ticket declaring more than this many files is an epic wearing a ticket's
# clothes — the L6 count can't see it, so L8 bounds the other axis. These are
# the same file sets the file-overlap concurrency rule schedules waves by.
MAX_TICKET_FILES = 10


class Findings:
    def __init__(self):
        self.items = []

    def add(self, check, message, fix=""):
        self.items.append((check, message, fix))

    def report(self):
        if not self.items:
            print("lint-plan: clean — no mechanical findings.")
            print("Design, contracts and ownership still need adversarial-reviewer.")
            return 0
        print(f"lint-plan: {len(self.items)} finding(s)\n")
        for check, message, fix in self.items:
            print(f"  [{check}] {message}")
            if fix:
                print(f"         fix: {fix}")
        print("\nThese are mechanical and cheap to fix. Do so before requesting Gate 2 — "
              "a reviewer's hour is for design, not for counting.")
        return 1


def check_citations(text, root, f):
    """L3 — a `file:line` citation is a claim about the tree. Verify it."""
    seen = set()
    for path, lineno in CITATION_RE.findall(text):
        key = (path, lineno)
        if key in seen:
            continue
        seen.add(key)
        full = os.path.join(root, path)
        if not os.path.isfile(full):
            f.add("L3", f"cited file does not exist: {path}:{lineno}",
                  "correct the path, or mark the file as one this epic creates")
            continue
        try:
            with open(full, encoding="utf-8") as fh:
                count = sum(1 for _ in fh)
        except (OSError, UnicodeDecodeError):
            continue
        if int(lineno) > count:
            f.add("L3", f"citation past end of file: {path}:{lineno} "
                        f"(file has {count} lines)",
                  "re-read the file and cite the current line")


def check_contracts(plan_text, board_text, root, f):
    """L1/L2 — declared contract changes, and whether the plan owns their fallout."""
    m = CONTRACT_RE.search(board_text)
    if not m:
        f.add("L1", "no `<!-- contract-changes: ... -->` declaration found",
              "add one naming every released symbol this epic changes, or "
              "`<!-- contract-changes: none -->` if it changes none")
        return
    raw = m.group(1).strip()
    if raw.lower() in ("none", "-", ""):
        return
    symbols = [s.strip() for s in re.split(r"[,\s]+", raw) if s.strip()]
    for symbol in symbols:
        hits = dependents.find(symbol, root)
        if not hits:
            f.add("L2", f"declared contract change `{symbol}` has no references "
                        "anywhere in the tree",
                  "check the spelling — a typo here silently disables this check")
            continue
        for relpath in sorted(hits):
            base = os.path.basename(relpath)
            if relpath in board_text or base in board_text:
                continue
            kind = dependents.classify(relpath)
            f.add("L2", f"`{symbol}` is referenced by {relpath} ({kind}), which the "
                        "plan never mentions",
                  f"give it an owning ticket. A '{kind}' dependent "
                  + ("passes CI and fails at run time" if kind == "runtime" else
                     "is prose no compiler checks" if kind == "prose" else
                     "breaks the build")
                  + " — which is how both E2 bounces happened.")


def check_tickets(board_text, f):
    """L4 — the dependency graph."""
    tickets = {}
    for tid, line in TICKET_RE.findall(board_text):
        if "status:" not in line:
            continue  # a mention in prose, not a ticket declaration
        deps_m = DEPS_RE.search(line)
        tickets[tid] = ([d.strip() for d in deps_m.group(1).split(",") if d.strip()]
                        if deps_m else [])

    for tid, deps in tickets.items():
        for dep in deps:
            if dep not in tickets:
                f.add("L4", f"{tid} depends on {dep}, which no ticket declares",
                      "fix the id, or add the missing ticket")

    # Cycle detection: iterative DFS with a colour map, so a cycle is reported
    # once with its path rather than as a recursion error.
    WHITE, GREY, BLACK = 0, 1, 2
    colour = {t: WHITE for t in tickets}

    def visit(start):
        stack = [(start, iter(tickets.get(start, [])))]
        path = [start]
        colour[start] = GREY
        while stack:
            node, it = stack[-1]
            advanced = False
            for dep in it:
                if dep not in tickets:
                    continue
                if colour[dep] == GREY:
                    cycle = " -> ".join(path[path.index(dep):] + [dep])
                    f.add("L4", f"ticket dependency cycle: {cycle}",
                          "a cycle means no valid build order exists")
                    return
                if colour[dep] == WHITE:
                    colour[dep] = GREY
                    path.append(dep)
                    stack.append((dep, iter(tickets.get(dep, []))))
                    advanced = True
                    break
            if not advanced:
                colour[node] = BLACK
                stack.pop()
                if path:
                    path.pop()

    for tid in tickets:
        if colour[tid] == WHITE:
            visit(tid)

    return tickets


def check_seam(epic, block, f):
    """L7 — a later sub-epic declares its seam. The split's location is the
    one judgment L6 cannot check: it verifies that you split, not where. The
    seam declaration is what the reviewer's seam-crossing acceptance cases
    are written against, and what makes a bad cut visible at draft time
    instead of at merge time."""
    m = re.fullmatch(r"E\d+([b-z])", epic)
    if not m:
        return  # not a later sub-epic — no predecessor, no seam to declare
    seam = SEAM_RE.search(block)
    if seam and seam.group(1).strip():
        return
    pred = epic[:-1] + "a"
    f.add("L7", f"{epic} is a later sub-epic with no `<!-- seam: ... -->` "
                "declaration — where the split falls is the one judgment "
                "nothing else checks, and an undeclared seam is found at "
                "merge time instead of draft time",
          f"declare what {epic} needs from its predecessor as a named "
          f"interface list on the board: `<!-- seam: needs from {pred}: "
          "AuthSession, login() -->` — or `<!-- seam: none -->` as an "
          "explicit claim. The reviewer's seam-crossing acceptance cases "
          f"index to {epic}-T0 against this list")


def check_ticket_files(block, tickets, f):
    """L8 — the mega-ticket tripwire. Eight tiny tickets pass L6; so does one
    ticket hiding a subsystem. Bound the per-ticket file set instead."""
    matches = list(TICKET_RE.finditer(block))
    plan_start = block.find("## Build plan")
    end_default = plan_start if plan_start != -1 else len(block)
    declared_any = False
    for i, m in enumerate(matches):
        seg_end = matches[i + 1].start() if i + 1 < len(matches) else end_default
        segment = block[m.start():seg_end]
        fm = FILES_RE.search(segment)
        if not fm:
            continue
        declared_any = True
        files = [x.strip() for x in fm.group(1).split(",") if x.strip()]
        if len(files) > MAX_TICKET_FILES:
            f.add("L8", f"{m.group(1)} declares {len(files)} files — past "
                        f"{MAX_TICKET_FILES}, this is an epic wearing a "
                        "ticket's clothes, and the L6 count cannot see it",
                  "split the ticket (its file list is the seam map), or move "
                  "the epic to sub-epics if the scope is real")
    if len(matches) > 1 and not declared_any:
        print("  note: no ticket declares `files: [...]` — the file-overlap "
              "concurrency rule has nothing to schedule waves by")


def check_size(epic, board_text, tickets, f):
    """L6 — an epic must fit inside one review pass, or say why it can't."""
    if len(tickets) <= MAX_TICKETS:
        return
    waiver = SIZE_WAIVER_RE.search(board_text)
    if waiver:
        print(f"  note: {len(tickets)} tickets over the {MAX_TICKETS}-ticket line, "
              f"waived on the board: {waiver.group(1).strip()[:80]}")
        return
    f.add("L6", f"{len(tickets)} tickets — past {MAX_TICKETS}, one review pass "
                "cannot hold the plan and Gate 2 stops converging (E2: 16 tickets, "
                "7 bounces, every one a real defect present from round one)",
          f"split into sub-epics ({epic}a, {epic}b — scripts/draft-epic.py accepts "
          "them) with a one-way dependency between them, or add "
          "`<!-- size-waiver: <why this epic cannot be split> -->` to the board")


def main():
    if len(sys.argv) != 2 or not re.fullmatch(r"E\d+[a-z]?", sys.argv[1]):
        print("usage: python3 scripts/lint-plan.py E<n>", file=sys.stderr)
        sys.exit(1)
    epic = sys.argv[1]
    root = boards.project_root()

    board_path, board_text, block = boards.find_epic(epic, root)
    if not board_path:
        print(f"lint-plan: epic {epic} not found (searched: "
              f"{boards.describe_locations(root)})", file=sys.stderr)
        sys.exit(1)

    # Lint the epic's own section, not the whole file: a board holding
    # sub-epics (E2a + E2b) would otherwise count the sibling's tickets and
    # match the first contract-changes declaration regardless of owner.
    plan_m = PLAN_RE.search(block)
    if not plan_m:
        print(f"lint-plan: no '## Build plan' section under {epic} in "
              f"{os.path.relpath(board_path, root)} — nothing to lint yet.")
        sys.exit(0)
    plan_text = plan_m.group(0)

    f = Findings()
    check_contracts(plan_text, block, root, f)
    check_citations(plan_text, root, f)
    tickets = check_tickets(block, f)
    check_size(epic, block, tickets, f)
    check_seam(epic, block, f)
    check_ticket_files(block, tickets, f)
    print(f"lint-plan: {epic} — {len(tickets)} ticket(s), "
          f"{len(plan_text.splitlines())} plan lines "
          f"[{os.path.relpath(board_path, root)}]\n")
    sys.exit(f.report())


if __name__ == "__main__":
    main()
