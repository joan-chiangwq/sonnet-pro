#!/usr/bin/env python3
"""Report the live pipeline state, derived — never hand-maintained.

    python3 scripts/status.py            print the overview to the terminal
    python3 scripts/status.py --write    also refresh the block in planning/BOARD.md

The board carries the overview so it can be read at a glance without running
anything, but nobody types it: `--write` replaces the region between the
STATUS:BEGIN/END markers, and advance-status.py calls it after every transition,
confirmation, gate approval and bounce. So the board always shows current state
and still cannot drift — the copy is regenerated, not maintained.

Every fact here already exists in machine-readable form, so this reads it rather
than trusting a copy:

    planning/.state/gates.json     user confirmations, Gate-1 approvals
    planning/.state/bounces.json   bounce counts against the 2-bounce cap
    planning/boards/*.md           each epic's Status: and its tickets' status:
    planning/prds/*.md             which feature PRDs exist at all

The board used to carry a hand-written table of the same information. Two copies
of a fact drift, and the copy nobody validates is the one that lies — that table
was already stale. Generating it means the state you read is the state the hooks
gate on, by construction.
"""
import glob
import json
import os
import subprocess
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boards  # noqa: E402

ROOT = boards.project_root()
STATE = os.path.join(ROOT, "planning", ".state")

# The order an epic moves through, so we can render progress as a track.
EPIC_FLOW = ["draft", "planned", "plan-approved", "building", "qa", "released"]


def load_json(name):
    """Read a ledger, tolerating absence — nothing has happened yet is a state."""
    path = os.path.join(STATE, name)
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError) as e:
        print(f"WARNING: {name} unreadable ({e}) — treating as empty", file=sys.stderr)
        return {}


def prd_keys():
    """Every feature PRD, in build order (the filenames are numbered for this)."""
    return sorted(
        os.path.basename(p)[:-3]
        for p in glob.glob(os.path.join(ROOT, "planning", "prds", "*.md"))
    )


def epics_by_prd():
    """Map each PRD key to the epics that source from it, with ticket counts.

    A list per key, not a single record: a feature split into sub-epics
    (E2a, E2b) has several epics on one board, and a dict keyed by PRD alone
    would silently keep only the last one parsed.
    """
    found = {}
    for path in boards.board_files(ROOT):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        for m in re.finditer(r"^###\s+(E\d+[a-z]?)\s*—\s*(.+?)\s*\[source:\s*([\w./-]+)\]",
                             text, re.M):
            epic, name, src = m.group(1), m.group(2).strip(), m.group(3)
            block = boards.epic_block_re(epic).search(text)
            body = block.group(1) if block else ""
            sm = re.search(r"Status:\s*([a-z-]+)", body)
            # Count only real ticket lines — a bare `status:` match also hits
            # prose like the board template's "each at `status: planned`" note.
            tickets = re.findall(
                r"^\s*-\s*\[[ xX]\]\s*E\d+[a-z]?-T\d+\b.*?\bstatus:\s*([a-z-]+)",
                body, re.M)
            key = os.path.basename(src)[:-3] if src.endswith(".md") else src
            found.setdefault(key, []).append({
                "epic": epic,
                "name": name,
                "status": sm.group(1) if sm else "unknown",
                "tickets": tickets,
                "board": os.path.relpath(path, ROOT),
            })
    return found


def track(status):
    """Render an epic's position as a progress track, e.g. draft ▸▸···· planned."""
    if status not in EPIC_FLOW:
        return status
    i = EPIC_FLOW.index(status)
    return "".join("▸" if n <= i else "·" for n in range(len(EPIC_FLOW)))


def tickets(root=None):
    """Every ticket on every board, with its dependencies and status.

    Parsed from the ticket line the BOARD.md "Ticket format" section mandates:
        - [ ] E1-T7 <title> — … — deps: [E1-T0, E1-T6] — status: planned
    A ticket whose line does not match is reported as unparsed rather than
    silently skipped — a ticket this tool cannot see is a ticket it cannot
    report as idle, which is the failure this whole check exists to prevent.
    """
    out, unparsed = [], []
    line_re = re.compile(r"^\s*-\s*\[[ xX]\]\s*(E\d+[a-z]?-T\d+)\b(.*)$", re.M)
    for path in boards.board_files(root):
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        for m in line_re.finditer(text):
            tid, rest = m.group(1), m.group(2)
            sm = re.search(r"status:\s*([a-z-]+)", rest)
            dm = re.search(r"deps:\s*\[([^\]]*)\]", rest)
            if not sm:
                unparsed.append(tid)
                continue
            deps = [d.strip() for d in (dm.group(1) if dm else "").split(",") if d.strip()]
            epic = tid.split("-")[0]
            out.append({"id": tid, "epic": epic, "status": sm.group(1), "deps": deps})
    return out, unparsed


def ready_to_dispatch(epic_status, root=None):
    """Tickets that could be building right now and are not.

    A ticket is ready when it is still `planned` and every dependency is
    `built`. While its epic is `building`, a ready ticket is pure waste: the
    planner's contract is to dispatch every unblocked ticket immediately and to
    pick up newly-unblocked ones as branches merge. Nothing in the harness
    denies under-dispatch — hooks catch running too early, never too late — so
    this report is the only thing that catches it.
    """
    tks, unparsed = tickets(root)
    by_id = {t["id"]: t for t in tks}
    ready = []
    for t in tks:
        if t["status"] != "planned":
            continue
        if epic_status.get(t["epic"]) != "building":
            continue  # the epic itself is not dispatching yet — not waste
        unmet = [d for d in t["deps"] if by_id.get(d, {}).get("status") != "built"]
        if not unmet:
            ready.append(t["id"])
    return ready, unparsed


def rows():
    """One record per epic (or per undrafted PRD) — shared by both renderings."""
    gates, bounces = load_json("gates.json"), load_json("bounces.json")
    epics = epics_by_prd()
    out = []
    for key in prd_keys():
        g = gates.get(key, {})
        for e in (epics.get(key) or [None]):
            counts = {}
            for t in (e or {}).get("tickets", []):
                counts[t] = counts.get(t, 0) + 1
            ekey = (e or {}).get("epic", "")
            out.append({
                "key": key,
                "confirmed": (g.get("confirmed") or "")[:10],
                "gate1": "approved" if g.get("gate1") == "approved" else "",
                "epic": ekey,
                "status": (e or {}).get("status", "not drafted"),
                "board": (e or {}).get("board", ""),
                "tickets": ", ".join(f"{n} {s}" for s, n in sorted(counts.items())),
                "bounces": bounce_count(bounces.get(ekey) or bounces.get(key)),
                "bounces_total": bounce_total(bounces.get(ekey) or bounces.get(key)),
            })
    return out


def bounce_count(entry):
    """The disagreement count, from either ledger shape.

    Bounces used to be a bare integer. They are now a dict splitting
    disagreement from discovery — see advance-status.py's record_bounce. Both
    shapes appear in the wild: a ledger written before the split, and one
    written after. Reading the dict as a number is what made BOARD.md's
    refresh fail silently while the bounce itself recorded fine.
    """
    if isinstance(entry, dict):
        return entry.get("disagreement", 0)
    return entry or 0


def bounce_total(entry):
    """All bounces, any kind — capped at 3 total (advance-status.py)."""
    if isinstance(entry, dict):
        return entry.get("total", 0)
    return entry or 0


BEGIN = "<!-- STATUS:BEGIN — generated by scripts/status.py; do not edit by hand -->"
END = "<!-- STATUS:END -->"


def render_markdown(data):
    """The board's overview block. Regenerated wholesale, never patched."""
    lines = [
        BEGIN,
        "",
        "| Feature PRD | Confirmed | Gate 1 | Epic | Status | Tickets | Bounces |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in data:
        board = f"[{r['epic']}]({os.path.relpath(r['board'], 'planning')})" if r["board"] else "—"
        total = r.get("bounces_total", r["bounces"])
        capped = r["bounces"] >= 2 or total >= 3
        bounce = "—" if not total else (
            f"**{total} (capped)**" if capped else str(total))
        lines.append(
            f"| `{r['key']}` | {r['confirmed'] or '—'} | {r['gate1'] or '—'} | {board} "
            f"| {r['status']} | {r['tickets'] or '—'} | {bounce} |")
    lines += [
        "",
        f"*Epic flow: {' → '.join(EPIC_FLOW)}. Two disagreement bounces — or three "
        "total, any kind — stop the pipeline for the user's call. Refreshed by "
        "`scripts/advance-status.py` on every transition; run "
        "`python3 scripts/status.py` for the same view plus what is awaiting "
        "confirmation.*",
        "",
        END,
    ]
    return "\n".join(lines)


def write_board(data):
    """Splice the generated block into planning/BOARD.md, creating it if absent."""
    path = boards.index_path(ROOT)
    if not os.path.isfile(path):
        return False
    with open(path, encoding="utf-8") as f:
        text = f.read()
    block = render_markdown(data)
    if BEGIN in text and END in text:
        start, end = text.index(BEGIN), text.index(END) + len(END)
        new = text[:start] + block + text[end:]
    else:
        # First run: park it under the generated-state heading if one exists,
        # else append — so this works on a board that never had the block.
        anchor = "## Live state"
        if anchor in text:
            nxt = text.find("\n## ", text.index(anchor) + 1)
            cut = nxt if nxt != -1 else len(text)
            new = text[:cut].rstrip() + "\n\n" + block + "\n" + text[cut:]
        else:
            new = text.rstrip() + "\n\n" + block + "\n"
    if new == text:
        return False
    tmp = f"{path}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(new)
    os.replace(tmp, path)
    return True


def stalled_tickets(threshold_minutes=60):
    """Tickets sitting at `building` with no sign of life for a while.

    The gap this closes: a builder that dies at its session limit leaves the
    board reading `building` forever. Nothing goes red, no gate complains, and
    the epic simply idles — once overnight, and once for three hours
    with nine finished screens sitting uncommitted in a dead worktree. Every
    detector until now was a human happening to look.

    "Alive" is deliberately generous: the newest of the ticket's last pipeline
    log line and its newest commit anywhere, including agent branches. A
    builder mid-thought writes neither, but one merely slow at least commits,
    and a false alarm on a working builder would teach everyone to ignore this.
    """
    import datetime

    now = datetime.datetime.now(datetime.timezone.utc)
    cutoff = now - datetime.timedelta(minutes=threshold_minutes)

    last_seen = {}
    log = os.path.join(STATE, "pipeline.log")
    if os.path.isfile(log):
        with open(log, encoding="utf-8", errors="replace") as f:
            for line in f:
                parts = line.split("|")
                if len(parts) < 4:
                    continue
                try:
                    when = datetime.datetime.fromisoformat(
                        parts[0].strip().replace("Z", "+00:00"))
                except ValueError:
                    continue
                target = parts[3].strip()
                if re.fullmatch(r"E\d+[a-z]?-T\d+", target):
                    prev = last_seen.get(target)
                    if prev is None or when > prev:
                        last_seen[target] = when

    out = []
    for path in boards.board_files(ROOT):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        for m in re.finditer(
                r"^\s*-\s*\[[ xX]\]\s*(E\d+[a-z]?-T\d+)\b.*?\bstatus:\s*building",
                text, re.M):
            ticket = m.group(1)
            seen = last_seen.get(ticket)
            commit = subprocess.run(
                ["git", "log", "--all", "-1", "--format=%cI",
                 f"--grep={ticket}"],
                capture_output=True, text=True,
            ).stdout.strip()
            if commit:
                try:
                    c = datetime.datetime.fromisoformat(commit)
                    if seen is None or c > seen:
                        seen = c
                except ValueError:
                    pass
            if seen is not None and seen < cutoff:
                mins = int((now - seen).total_seconds() // 60)
                out.append((ticket, mins))
    return out


def orphaned_worktrees():
    """Finished work sitting in a worktree that nothing has collected.

    A builder commits to its own worktree branch; the planner merges that
    branch when the ticket lands. A builder that dies after committing leaves
    the commits safe but invisible — reachable from no feature branch and not
    from `main`, in a worktree nobody is watching. The board says `building`,
    the STALLED block eventually notices the silence, but nothing pointed at
    the finished work itself until this did. Committed-but-unmerged work has
    been the difference between losing minutes and losing a whole session
    (four builder deaths so far).

    Mechanics: every worktree whose checked-out branch is not `main` or a
    `feature/*` branch is asked for commits those branches cannot reach. Any
    hit is reported with the ticket (inferred from the branch name or the
    commit scopes), the commit ids, and the age of the newest commit. Errors
    return empty — this is a detector, and a git hiccup must not take the
    whole status report down.
    """
    import datetime

    def git(*args):
        return subprocess.run(["git", *args], capture_output=True, text=True,
                              cwd=ROOT, timeout=30)

    try:
        wt = git("worktree", "list", "--porcelain")
        refs = git("for-each-ref", "--format=%(refname:short)",
                   "refs/heads/main", "refs/heads/feature")
    except Exception:  # noqa: BLE001 — a detector never breaks the report
        return []
    keep = [r for r in refs.stdout.split() if r]
    if wt.returncode != 0 or not keep:
        return []  # no repo, or nothing to compare against — cannot judge

    # `--porcelain` prints one block per worktree, blank-line separated.
    entries, entry = [], {}
    for line in wt.stdout.splitlines() + [""]:
        if not line.strip():
            if entry:
                entries.append(entry)
            entry = {}
        elif line.startswith("worktree "):
            entry["path"] = line[len("worktree "):]
        elif line.startswith("branch refs/heads/"):
            entry["branch"] = line[len("branch refs/heads/"):]
        elif line.startswith("HEAD "):
            entry["head"] = line[len("HEAD "):]

    now = datetime.datetime.now(datetime.timezone.utc)
    out = []
    for e in entries:
        tip = e.get("branch") or e.get("head")  # detached worktrees still count
        if not tip or tip in keep:
            continue
        lost = git("log", "--format=%h %ct %s", "--max-count=20",
                   tip, "--not", *keep, "--")
        lines = [l for l in lost.stdout.splitlines() if l.strip()]
        if lost.returncode != 0 or not lines:
            continue
        commits = []
        newest = None
        for l in lines:
            sha, ct, subject = l.split(" ", 2)
            commits.append((sha, subject))
            try:
                when = datetime.datetime.fromtimestamp(
                    int(ct), datetime.timezone.utc)
                if newest is None or when > newest:
                    newest = when
            except ValueError:
                pass
        # The ticket, if the branch or any commit scope names one.
        ticket = None
        m = re.search(r"E\d+[a-z]?-T\d+", tip)
        if not m:
            m = re.search(r"\((E\d+[a-z]?-T\d+)", " ".join(s for _, s in commits))
        if m:
            ticket = m.group(1) if m.lastindex else m.group(0)
        age_min = int((now - newest).total_seconds() // 60) if newest else None
        out.append({"path": e.get("path", ""), "branch": tip, "ticket": ticket,
                    "commits": commits, "age_min": age_min})
    return out


def unmerged_releases():
    """Released epics whose release commit `main` does not contain.

    Asks the precise question — "did this release reach `main`?" — rather than
    "does this branch have anything main lacks". The loose version cries wolf
    on every feature branch that keeps working after one of its epics ships,
    which is the normal case (02-accounts still owes E2b and E2c), and a
    check that cries wolf gets ignored and then disabled.

    The anchor is the `qa->released` state commit `advance-status.py` writes.
    Releases predating that mechanism have no anchor, so nothing is claimed
    about them: silence here means "cannot establish", never "verified fine".
    """
    out = {}
    for prd, epics in sorted(epics_by_prd().items()):
        for entry in epics:
            if entry["status"] != "released":
                continue
            epic = entry["epic"]
            found = subprocess.run(
                ["git", "log", "--all", "--format=%H", "-1",
                 f"--grep=transition {epic} — qa->released"],
                capture_output=True, text=True,
            )
            sha = found.stdout.strip()
            if not sha:
                continue  # released before state commits existed — unknowable
            merged = subprocess.run(
                ["git", "merge-base", "--is-ancestor", sha, "main"],
                capture_output=True, text=True,
            )
            if merged.returncode != 0:
                out.setdefault(f"feature/{prd}", []).append(epic)
    return out


def main():
    data = rows()
    if "--write" in sys.argv:
        changed = write_board(data)
        print(f"planning/BOARD.md status block {'refreshed' if changed else 'already current'}")
        if "--quiet" in sys.argv:
            return

    gates, bounces = load_json("gates.json"), load_json("bounces.json")
    epics = epics_by_prd()
    keys = prd_keys()

    print("PIPELINE STATUS — derived from gates.json, bounces.json and the feature boards")
    print(f"epic flow: {' → '.join(EPIC_FLOW)}")
    print()
    head = f"{'feature PRD':<32} {'confirmed':<11} {'gate 1':<10} {'epic':<5} {'progress':<8} {'status':<13} tickets"
    print(head)
    print("-" * len(head))

    for key in keys:
        g = gates.get(key, {})
        confirmed = (g.get("confirmed") or "—")[:10]
        gate1 = "approved" if g.get("gate1") == "approved" else "—"
        found = epics.get(key)
        if found:
            for e in found:
                counts = {}
                for t in e["tickets"]:
                    counts[t] = counts.get(t, 0) + 1
                summary = ", ".join(f"{n} {s}" for s, n in sorted(counts.items())) or "none"
                print(f"{key:<32} {confirmed:<11} {gate1:<10} {e['epic']:<5} "
                      f"{track(e['status']):<8} {e['status']:<13} {summary}")
        else:
            print(f"{key:<32} {confirmed:<11} {gate1:<10} {'—':<5} {'':<8} {'not drafted':<13} —")

    # Under-dispatch is invisible to every hook, so it is surfaced here first.
    epic_status = {r["epic"]: r["status"] for r in data if r["epic"]}
    ready, unparsed = ready_to_dispatch(epic_status)
    if ready:
        print()
        print("!! READY TO DISPATCH — unblocked, not started, epic is building:")
        for t in sorted(ready, key=lambda s: (len(s), s)):
            print(f"     {t}   all dependencies are built; nothing is waiting on it")
        print("   Every one of these could be running now. The planner's contract is to")
        print("   dispatch unblocked tickets immediately and to pick up newly-unblocked")
        print("   ones after each merge. If one is held deliberately, the reason belongs")
        print("   on the board — a ticket held without a written reason is indistinguishable")
        print("   from one forgotten.")
    if unparsed:
        print()
        print(f"WARNING: {len(unparsed)} ticket line(s) could not be parsed for status/deps: "
              f"{', '.join(unparsed)}")
        print("   Fix the line to match BOARD.md's ticket format — an unparsed ticket is")
        print("   invisible to the readiness check above.")

    # Only disagreement bounces count toward the cap; discovery bounces mean the
    # gate found something real and are reported separately. Entries may be a
    # bare int (written before the split) or a dict — bounce_count reads both.
    flagged = {k: v for k, v in bounces.items() if bounce_total(v)}
    if flagged:
        print()
        print("BOUNCES (2 on disagreement, or 3 total of any kind, stops the pipeline)")
        for k, v in sorted(flagged.items()):
            n = bounce_count(v)
            total = bounce_total(v)
            note = "  ← CAPPED: needs --escalated" if (n >= 2 or total >= 3) else ""
            print(f"  {k}: {total} total ({n} disagreement, {total - n} discovery){note}")

    # Holds print before everything else that is merely informational: a stop of
    # record is the one thing a reader must not scroll past. It is deliberately
    # louder than a deferral — a deferral is a pass, this is a wall.
    holds = load_json("holds.json")
    if holds:
        print()
        print("ON HOLD — nothing moves on these until a human lifts the hold "
              "(`advance-status.py unhold <target>`):")
        for k, v in sorted(holds.items()):
            print(f"  {k}: {v.get('reason', '')}  (since {v.get('at', '')[:10]})")

    # A released epic whose feature branch never reached `main` is invisible
    # every other way: the board says released, the tests are green, and
    # nothing anywhere contradicts it. E3a/E3b sat unmerged for days behind a
    # hold whose expiry nothing tracked, and it surfaced only because the owner
    # asked (once). qa-engineer performs this merge at release — so
    # anything listed here is a release that did not finish.
    stalled = stalled_tickets()
    if stalled:
        print()
        print("STALLED — at `building` with no commit or log line for over an "
              "hour. A builder that dies at its session limit leaves exactly "
              "this and nothing else complains:")
        for ticket, mins in sorted(stalled):
            hrs = mins // 60
            age = f"{hrs}h {mins % 60}m" if hrs else f"{mins}m"
            print(f"  {ticket}: silent for {age}")
        print("  Check for uncommitted work before restarting anything:")
        print("    git worktree list      # then `git -C <path> status`")
        print("  Salvage it as a `🚧 wip(<ticket>): salvage — …` commit on the "
              "builder's own branch, then resume from there rather than from "
              "scratch.")

    # The other half of the dead-builder picture: STALLED says a ticket went
    # quiet; this names the finished, committed work the death left stranded.
    # A commit here cost minutes to salvage; an uncommitted one cost a session.
    orphans = orphaned_worktrees()
    if orphans:
        print()
        print("!! FINISHED WORK AWAITING COLLECTION — commits in a worktree that no")
        print("   feature branch (and not `main`) can reach. This is what a dead")
        print("   builder's committed work looks like; collect it, don't rebuild it:")
        for o in sorted(orphans, key=lambda x: x["branch"]):
            who = o["ticket"] or "ticket unknown"
            age = "age unknown" if o["age_min"] is None else (
                f"last commit {o['age_min'] // 60}h {o['age_min'] % 60}m ago"
                if o["age_min"] >= 60 else f"last commit {o['age_min']}m ago")
            print(f"  {o['branch']}  ({who}, {age})")
            print(f"    worktree: {o['path']}")
            for sha, subject in o["commits"][:5]:
                print(f"    {sha}  {subject}")
            more = len(o["commits"]) - 5
            if more > 0:
                print(f"    … and {more} more")
        print("  Review the diff, then merge the branch into its epic's feature")
        print("  branch (scripts/merge-ticket.sh) before dispatching any replacement.")

    unmerged = unmerged_releases()
    if unmerged:
        print()
        print("RELEASED BUT NOT ON `main` — the release did not finish "
              "(qa-engineer merges at release; WORKFLOW.md 'When a feature "
              "merges to `main`'):")
        for branch, epics in sorted(unmerged.items()):
            print(f"  {branch}: {', '.join(epics)} released, branch unmerged")
            print(f"    git switch main && git merge --no-ff {branch}")

    deferrals = load_json("deferrals.json")
    if deferrals:
        print()
        print("DEFERRED VALIDATIONS (temporary human passes — re-verify at the "
              "consuming stage, then `advance-status.py undefer <target>`):")
        for k, v in sorted(deferrals.items()):
            print(f"  {k}: {v.get('reason', '')}  (since {v.get('at', '')[:10]})")

    # This block used to sit stranded after a return statement inside a helper,
    # so it never printed — keep it at the end of main(), where it runs.
    blocked = [k for k in keys if not gates.get(k, {}).get("confirmed")]
    if blocked:
        print()
        print("AWAITING USER CONFIRMATION (Gate 1 is hook-blocked until recorded):")
        for k in blocked:
            print(f"  python3 scripts/advance-status.py confirm {k}")


if __name__ == "__main__":
    main()
