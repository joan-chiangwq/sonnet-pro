#!/usr/bin/env python3
"""PreToolUse hook on the Agent tool: blocks pipeline-violating dispatches.

Every pipeline agent is gated — the full sequence is hook-enforced, not prose:

- product-manager      always allowed (pipeline entry point); dispatch is logged
                       and the logging footer injected.
- adversarial-reviewer prompt must carry 'GATE: 1', 'GATE: 2', 'GATE: audit', or
                       'GATE: ruling'.
                       GATE 1: needs 'PRD: <key>' + a recorded user confirmation
                         (scripts/advance-status.py confirm <key>) — the reviewer
                         can never run before the user has confirmed the PM's
                         requirements summary.
                       GATE 2: needs 'EPIC: E<n>' with epic Status: planned —
                         a build plan must exist before it can be reviewed.
                       GATE audit: needs 'EPIC: E<n>' with epic Status: released.
                       GATE ruling: needs 'EPIC: E<n>' with epic Status: building —
                         rules on held bar defects mid-build, owner approval only.
- engineer             needs 'EPIC: E<n>'; the epic must exist on a board AND its
                       '[source: ...md]' PRD must have a recorded Gate-1 approval
                       (scripts/advance-status.py gate1 <key> approved) — planning
                       never starts on an unreviewed PRD, and the approved text
                       must actually be on this branch (no silent PRD fork).
                       The engineer plans AND builds the epic (the old planner +
                       both builders are one Opus 5.5 role). If the prompt also
                       carries 'TICKET: E<n>-T<m>' it is a build dispatch: the
                       epic must be plan-approved/building and
                       planning/tests/<epic>.md must exist (no code before Gate 2
                       and written acceptance tests), and the ticket is moved to
                       `building` in the same act so dispatched work never reads
                       as not-started.
- qa-engineer          needs 'EPIC: E<n>' with epic Status: qa.

Parallel features (owner ruling 2026-10-29): a feature built in its own git
worktree is dispatched with a 'WORKTREE: <absolute path>' line. Every check
above then reads that worktree's boards and ledgers, and the dispatch is logged
there — the project root holds another feature's branch. The path must be a
worktree git has registered for this repository, or the dispatch is denied.

Across all of them: a target under a recorded hold (planning/.state/holds.json,
written only by `advance-status.py hold`) is never dispatched onto. The hold's
real teeth are in advance-status.py, which refuses to move a held target's status
however far along the agent already is — this hook only saves the wasted run.

ANY internal error denies (fail closed — this hook only fires for Agent calls).
On an allowed gated dispatch it appends the standard logging template to the
subagent prompt (updatedInput) and logs a 'dispatch' line; denials are logged
as 'deny' lines. Non-pipeline agent types pass untouched.

Registry side effect, for resume_log_reminder.py: every allowed gated dispatch
also records `description -> subagent_type` in
planning/.state/agent_registry.json. Root cause found once: six builder
dispatches were resumed mid-session via the SendMessage tool (not a fresh
Agent call) and none of them carried the LOG_FOOTER, because this hook is
registered only on the Agent tool matcher — SendMessage has no hook of its
own. SendMessage addresses agents by name, and an agent's name is the
`description` it was launched with (SendMessage tool docs: "Refer to agents
by name... names keep working after an agent completes"), so this registry is
what lets a *separate* hook on SendMessage recognise a resumed pipeline agent
and re-append the same footer. Best-effort: a registry write failure never
blocks the dispatch it's recording.
"""
import datetime
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import boards  # noqa: E402  (scripts/ added to the path above)

# The pipeline runs on four gated agents (one Opus 5.5 model throughout): the
# PM (entry), the reviewer (gates), the engineer (plans + builds), and QA.
GATED_EXACT = ("qa-engineer", "engineer", "adversarial-reviewer",
               "product-manager")

LOG_FOOTER = (
    "\n\nLOG (mandatory, token-minimal). Two streams, one line each, no prose:\n"
    '1. Pipeline events — `bash scripts/plog.sh <actor> <event> <ref> "<note>"`; '
    "events you log: report|verdict|gap|merge|note "
    "(transition/bounce/dispatch/deny/run/confirm/gate1/prd-edit are auto-logged); "
    "notes <=10 words.\n"
    '2. Document changes — `bash scripts/changelog.sh <actor> <scope> "<why>"`, <=12 words, '
    "when you change a PRD/board/harness doc in a way that embodies a decision. "
    "PRDs contain NO changelog sections; CHANGELOG.md is the only history. "
    "A PRD edit is auto-logged with a placeholder — your entry supersedes it.\n"
    "actor (both): pm|reviewer|engineer|qa|orchestrator."
)


def plog(actor, event, ref, note=""):
    try:
        root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
        d = os.path.join(root, "planning", ".state")
        os.makedirs(d, exist_ok=True)
        ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(os.path.join(d, "pipeline.log"), "a", encoding="utf-8") as f:
            f.write(f"{ts}|{actor}|{event}|{ref}|{' '.join(str(note).split())}\n")
    except Exception:
        pass  # logging must never take the gate down


def deny(ref, msg):
    plog("hook", "deny", ref, msg[:80])
    print(f"PIPELINE GATE: {msg}", file=sys.stderr)
    sys.exit(2)


# Author-side quality bars, injected at dispatch so the author sees the exact
# checklist its gate will apply — in-context every run, immune to long-session
# forgetting. Quality at the source beats faster bounce rounds.
QUALITY_FOOTERS = {
    "product-manager": (
        "\n\nQUALITY BAR (Gate 1 will check these — check them yourself first):"
        " lifecycle matrix for stateful features (every credential/session state"
        " × cold start/foreground/background/offline/force-quit has a specified"
        " behavior); every screen's states enumerated (loading/empty/error/"
        "signed-out); error and offline behavior named, not implied; epics sized"
        " ≤8 tickets (draft sub-epics E<n>a/E<n>b from the start if bigger)."
        " Run adversarial-reviewer's Gate-1 checklist against your own draft"
        " before writing the requirements summary."),
    "engineer": (
        "\n\nQUALITY BAR (Gate 2 will check these — check them yourself first):"
        " every contract member carries the data its consumers need and a"
        " specified behavior on expiry/failure/offline/foreground/force-quit;"
        " affected sites enumerated via scripts/dependents.py, never recall;"
        " every PRD MUST/SHOULD has exactly one owning ticket; T0 minimal;"
        " ≤8 tickets or propose a split; scripts/lint-plan.py clean before"
        " requesting review. When building: never author or weaken an"
        " acceptance test; sensors green with verbatim output before `built`."),
}


AGENT_REGISTRY = os.path.join("planning", ".state", "agent_registry.json")


def register_agent(root, ti, sub):
    """Best-effort: remember this dispatch's name -> subagent_type.

    Lets resume_log_reminder.py recognise a gated agent when it is resumed by
    name via SendMessage, which carries no subagent_type of its own. Never
    raises — a registry write must not be able to block a dispatch.
    """
    name = ti.get("description")
    if not name:
        return
    try:
        path = os.path.join(root, AGENT_REGISTRY)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        reg = {}
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                reg = json.load(f)
            if not isinstance(reg, dict):
                reg = {}
        reg[name] = sub  # latest wins — matches SendMessage's own name rule
        with open(path, "w", encoding="utf-8") as f:
            json.dump(reg, f, indent=2, sort_keys=True)
    except Exception:
        pass


def allow_gated(ti, sub, ref):
    updated = dict(ti)
    updated["prompt"] = ((ti.get("prompt") or "")
                         + QUALITY_FOOTERS.get(sub, "") + LOG_FOOTER)
    print(json.dumps({
        "suppressOutput": True,
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "allow",
            "permissionDecisionReason": f"pipeline gate passed for {ref}",
            "updatedInput": updated,
        },
    }))
    root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    register_agent(root, ti, sub)
    # The note carries agent AND routed model, so spend-report.py can total
    # cost per epic and stage without any agent bookkeeping.
    plog("hook", "dispatch", ref, f"{sub} model={ti.get('model') or 'default'}")
    sys.exit(0)


def prd_key(raw):
    k = os.path.basename(raw.strip().rstrip("/"))
    return k[:-3] if k.endswith(".md") else k


def load_gates(root, ref):
    path = os.path.join(root, "planning", ".state", "gates.json")
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("not a dict")
        return data
    except Exception as e:
        deny(ref, f"gate ledger planning/.state/gates.json is corrupt ({e}) — "
                  "repair or delete it deliberately (with the user) before dispatching")


def approved_prd_present(root, key, gates):
    """Is the Gate-1-approved text of this PRD actually on the working branch?

    Returns (ok, detail). Answers True whenever it cannot tell — this check
    exists to catch an accident, and a git hiccup must never brick every
    planner dispatch in the session.

    The failure it catches, which cost roughly three hours once: a
    PRD's approved revision lived only on another branch, was never an ancestor
    of the branch the work happened on, and every downstream artifact — boards,
    build plan, 42 acceptance cases — was built on a stale draft that had
    silently lost two owner decisions. Nothing checked.

    Compares content fingerprints (git blob hashes), never commit ids, so a
    rebase of the feature branch does not read as divergence. A PRD that has
    been *edited* since approval still passes: the approved blob remains in the
    file's history. Only a PRD whose approved text never appeared on this
    branch at all fails.
    """
    approved = (gates.get(key) or {}).get("gate1_prd_blob")
    if not approved:
        return True, "no fingerprint recorded (approved before this check existed)"
    rel = f"planning/prds/{key}.md"
    path = os.path.join(root, rel)
    if not os.path.isfile(path):
        return True, "PRD file not found — other checks own that"
    try:
        cur = subprocess.run(["git", "hash-object", path], cwd=root,
                             capture_output=True, text=True, timeout=10)
        if cur.returncode == 0 and cur.stdout.strip() == approved:
            return True, "working copy is the approved text, unchanged"

        log = subprocess.run(["git", "log", "--format=%H", "--", rel], cwd=root,
                             capture_output=True, text=True, timeout=20)
        if log.returncode != 0:
            return True, "git log unavailable — check skipped"
        for commit in log.stdout.split():
            blob = subprocess.run(["git", "rev-parse", f"{commit}:{rel}"], cwd=root,
                                  capture_output=True, text=True, timeout=10)
            if blob.returncode == 0 and blob.stdout.strip() == approved:
                return True, f"approved text is in this branch's history ({commit[:8]})"
        return False, ("the approved text appears nowhere in this branch's history "
                       f"for {rel}")
    except Exception:  # noqa: BLE001 — never brick a dispatch over a git hiccup
        return True, "fingerprint check errored — skipped"


def held(root, target, ref):
    """Deny any dispatch aimed at a target under a recorded hold.

    The hold itself is enforced where it matters most — advance-status.py, which
    refuses to move a held target's status, so a hold cannot be walked past even
    by an agent already running. This is the cheaper half: don't spend an agent's
    whole run discovering at the end that it was never allowed to record anything.

    A hold on an epic covers its tickets (planning/.state/holds.json is the
    ledger; `advance-status.py hold/unhold` is the only sanctioned way to write
    it). Unreadable ledger denies — a stop nobody can parse is still a stop.
    """
    path = os.path.join(root, "planning", ".state", "holds.json")
    if not os.path.exists(path):
        return
    try:
        with open(path, encoding="utf-8") as f:
            holds = json.load(f)
        if not isinstance(holds, dict):
            raise ValueError("not a dict")
    except Exception as e:
        deny(ref, f"hold ledger planning/.state/holds.json is corrupt ({e}) — a stop "
                  "nobody can read is still a stop. Repair it with the owner first.")
    key = target
    if key not in holds:
        m = re.fullmatch(r"(E\d+[a-z]?)-T\d+", target)
        key = m.group(1) if m and m.group(1) in holds else None
    if key:
        rec = holds.get(key) or {}
        deny(ref, f"{target} is ON HOLD via {key}: {rec.get('reason', 'no reason recorded')} "
                  f"(set {rec.get('at', 'unknown')}). No agent is dispatched onto held work, "
                  "and advance-status.py would refuse to record anything it produced. "
                  f"A human lifts it: python3 scripts/advance-status.py unhold {key}")


def require_epic(prompt, ref):
    m = re.search(r"EPIC:\s*(E\d+[a-z]?)", prompt)
    if not m:
        deny(ref, f"dispatch prompt for {ref} must contain an 'EPIC: E<n>' line "
                  "(planning/HARNESS.md, Mechanical enforcement)")
    return m.group(1)


def git_out(root, *args, timeout=15):
    """A git command's stdout, or None if it failed. Never raises."""
    try:
        p = subprocess.run(["git", "-C", root, *args], capture_output=True,
                           text=True, timeout=timeout)
    except Exception:  # noqa: BLE001 — a git hiccup must not brick the gate
        return None
    return p.stdout if p.returncode == 0 else None


def feature_branches(root):
    """Every local feature/* branch, in name order."""
    out = git_out(root, "for-each-ref", "--format=%(refname:short)",
                  "refs/heads/feature")
    return sorted(out.split()) if out else []


def status_on_branch(root, branch, rel_path, epic):
    """The epic's status as recorded in `rel_path` on `branch`, or None."""
    text = git_out(root, "show", f"{branch}:{rel_path}")
    if not text:
        return None
    m = boards.epic_block_re(epic).search(text)
    if not m:
        return None
    sm = re.search(r"Status:\s*([a-z-]+)", m.group(1))
    return sm.group(1) if sm else "unknown"


def epic_status(root, epic):
    """Find the epic on whichever feature board declares it, and read its status.

    Epics live one file per feature PRD under planning/boards/ (scripts/boards.py);
    absence from all of them means the epic was never drafted, which is a denial
    rather than a default status.

    …but only from the checkout you happen to be standing in, which was the bug.
    An epic's transitions are recorded on its own feature branch, so a session
    on `main` reads a board that stopped being true the moment the feature
    branched. Once E6b's release dispatch was denied with "E6b is
    'draft' — qa-engineer runs only at status 'qa'" while E6b was genuinely at
    `qa` on feature/06-scheduling: main's copy of the board still said
    `draft`, because that is what it said when the branch was cut.

    The failure is asymmetric and the harmless direction is the one that
    happened. Read the other way — a branch that says `released` while the
    checkout says `building` — and the gate waves through a dispatch that no
    real state supports. So a disagreement is never resolved by preferring one
    side; it denies, names both readings, and says which branch to stand on.
    """
    path, _text, block = boards.find_epic(epic, root)
    if not block:
        # Before saying "never drafted", look where it would actually live.
        # The old message sent a human to product-manager to draft an epic
        # that was already at `qa` two branches away.
        elsewhere = []
        for branch in feature_branches(root):
            names = git_out(root, "ls-tree", "-r", "--name-only",
                            f"{branch}:planning/boards") or ""
            for name in names.split():
                st = status_on_branch(root, branch,
                                      f"planning/boards/{name}", epic)
                if st:
                    elsewhere.append(f"{branch} (status '{st}')")
                    break
        if elsewhere:
            deny(epic, f"epic {epic} is not on any board in this checkout, but it is "
                       f"declared on: {', '.join(elsewhere)}. You are standing on the "
                       "wrong branch — the epic's transitions are recorded on its own "
                       "feature branch, and dispatching from here would run an agent "
                       "against a tree that does not contain the work. Switch to that "
                       "branch and dispatch again.")
        deny(epic, f"epic {epic} not found in any board (searched: "
                   f"{boards.describe_locations(root)}) — product-manager drafts it first")
    sm = re.search(r"Status:\s*([a-z-]+)", block)
    status = sm.group(1) if sm else "unknown"

    # Cross-check against the epic's own feature branch, when that is not
    # simply where we already are.
    srcm = re.search(r"source:\s*([\w./-]+\.md)", block)
    rel = os.path.relpath(path, root).replace(os.sep, "/")
    if srcm:
        branch = boards.epic_branch(prd_key(srcm.group(1)), epic, root)
        here = (git_out(root, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
        if branch != here:
            other = status_on_branch(root, branch, rel, epic)
            if other and other != status:
                deny(epic, f"{epic} reads '{status}' on this checkout ('{here or 'unknown'}') "
                           f"and '{other}' on {branch}, which is where its transitions are "
                           "recorded. A gate that trusted either reading would be guessing, "
                           "and guessing the wrong way lets a dispatch through that no real "
                           f"state supports — so it stops here. Switch to {branch} (or "
                           "reconcile the boards deliberately) and dispatch again.")
    return status, block


# advance-status.py lives beside this hook's parent directory — resolved from
# this file, not from the project root, so the fixtures (which point
# CLAUDE_PROJECT_DIR at a bare temp repo) still find the real script.
ADVANCE_STATUS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "advance-status.py")


def mark_ticket_building(root, ticket):
    """Move the ticket to `building` in the same act as allowing its dispatch.

    Why. Dispatching a builder and moving its ticket used to be two separate
    acts, and the second was the agent remembering to run advance-status.py.
    E2b-T5's builder died once having never done so, and the board
    went on saying `planned` about work that had been dispatched — the one
    detector for a dead builder pointed away from it. Doing the move here,
    before the allow is printed, means no moment exists in which a dispatched
    ticket reads as not started.

    The move goes through advance-status.py itself — the only sanctioned way
    a status changes — so it inherits the legal-transition rules, the hold
    check, the pipeline log line, and the commit-when-decided behaviour, and
    this hook never edits a board. A ticket already at `building` (a
    re-dispatch after a death) is left alone. Any refusal denies the dispatch:
    a dispatch whose status move failed would recreate exactly the gap this
    exists to close.
    """
    _path, _text, m = boards.find_ticket(ticket, root)
    if not m:
        deny(ticket, f"ticket {ticket} (with a status: field) not found in any board "
                     f"(searched: {boards.describe_locations(root)}) — a builder is "
                     "never dispatched onto a ticket the boards do not declare")
    if m.group(1) == "building":
        return  # already marked — a resumed or re-dispatched builder
    adv = subprocess.run(
        [sys.executable, ADVANCE_STATUS, ticket, "building"],
        capture_output=True, text=True, timeout=120,
        env={**os.environ, "CLAUDE_PROJECT_DIR": root}, cwd=root,
    )
    if adv.returncode != 0:
        detail = (adv.stderr.strip() or adv.stdout.strip())[:300]
        deny(ticket, f"could not mark {ticket} as building ({detail}) — the dispatch "
                     "and the status move are one act, so a move that is refused "
                     "refuses the dispatch with it")


def dispatch_root(prompt):
    """The checkout whose state this dispatch is judged against.

    The project root by default. A 'WORKTREE: <path>' line names a parallel
    feature's checkout instead; it is honoured only if git lists it as a
    worktree of this repository, so a prompt cannot point the gate at an
    arbitrary directory holding forged ledgers. The choice is exported to
    CLAUDE_PROJECT_DIR so plog and the advance-status.py call follow it.
    """
    base = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    m = re.search(r"WORKTREE:\s*(\S+)", prompt)
    if not m:
        return base
    want = os.path.realpath(m.group(1))
    out = subprocess.run(["git", "worktree", "list", "--porcelain"], cwd=base,
                         capture_output=True, text=True, timeout=30)
    listed = {os.path.realpath(line[len("worktree "):])
              for line in out.stdout.splitlines() if line.startswith("worktree ")}
    if out.returncode != 0 or want not in listed:
        deny("worktree", f"WORKTREE {m.group(1)} is not a registered git worktree of this "
                         "repository (git worktree list) — create it with git worktree add")
    os.environ["CLAUDE_PROJECT_DIR"] = want
    return want


def main():
    data = json.load(sys.stdin)
    if data.get("tool_name") != "Agent":
        sys.exit(0)
    ti = data.get("tool_input") or {}
    sub = ti.get("subagent_type") or ""
    prompt = ti.get("prompt") or ""
    if sub not in GATED_EXACT:
        sys.exit(0)

    root = dispatch_root(prompt)

    # --- product-manager: entry point, no preconditions; logged + footer ---
    if sub == "product-manager":
        pm_ref = re.search(r"PRD:\s*([\w./-]+)", prompt)
        allow_gated(ti, sub, prd_key(pm_ref.group(1)) if pm_ref else "pm")

    # --- adversarial-reviewer: gated per review mode ---
    if sub == "adversarial-reviewer":
        gm = re.search(r"GATE:\s*(1|2|audit|ruling)", prompt)
        if not gm:
            deny(sub, "reviewer dispatch prompt must contain 'GATE: 1' (+ 'PRD: <key>'), "
                      "'GATE: 2' (+ 'EPIC: E<n>'), 'GATE: audit' (+ 'EPIC: E<n>'), or "
                      "'GATE: ruling' (+ 'EPIC: E<n>') — WORKFLOW.md §4")
        gate = gm.group(1)
        if gate == "1":
            pm_ = re.search(r"PRD:\s*([\w./-]+)", prompt)
            if not pm_:
                deny(sub, "Gate-1 dispatch prompt must contain a 'PRD: <key>' line "
                          "naming the PRD under review")
            key = prd_key(pm_.group(1))
            if not load_gates(root, key).get(key, {}).get("confirmed"):
                deny(key, f"PRD '{key}' has no recorded user confirmation — Gate 1 runs only "
                          "after the user confirms product-manager's requirements summary "
                          f"(then: python3 scripts/advance-status.py confirm {key})")
            allow_gated(ti, sub, key)
        epic = require_epic(prompt, sub)
        held(root, epic, sub)
        status, _ = epic_status(root, epic)
        if gate == "2" and status != "planned":
            deny(epic, f"{epic} is '{status}' — Gate 2 reviews a drafted build plan "
                       "(the engineer sets 'planned' at the end of Phase A)")
        if gate == "audit" and status != "released":
            deny(epic, f"{epic} is '{status}' — post-release audits run only on released epics")
        if gate == "ruling" and status != "building":
            deny(epic, f"{epic} is '{status}' — a mid-build ruling runs only while the epic "
                       "is 'building'")
        allow_gated(ti, sub, epic)

    # --- engineer: plans AND builds the epic (one Opus 5.5 role) ---
    # Two dispatch shapes. A prompt naming a TICKET is a BUILD dispatch: the
    # epic must be past Gate 2 (plan-approved/building) with its tests file
    # present, and the ticket is moved to `building` in the same act. A prompt
    # with EPIC only is a PLAN dispatch: it inherits the old planner bar — the
    # epic names its source PRD, that PRD passed Gate 1, and the approved text
    # is actually on this branch (no silent fork). Building already implies
    # Gate 1 passed, so the build path does not re-check it.
    if sub == "engineer":
        epic = require_epic(prompt, sub)
        held(root, epic, sub)
        status, block = epic_status(root, epic)
        tm = re.search(r"TICKET:\s*(E\d+[a-z]?-T\d+)", prompt)
        if tm:
            ref = tm.group(1)
            held(root, ref, ref)
            if status not in ("plan-approved", "building"):
                deny(ref, f"{epic} is '{status}' — the engineer builds only after Gate 2 "
                          "(epic plan-approved/building via scripts/advance-status.py)")
            tests = os.path.join(root, "planning", "tests", f"{epic}.md")
            if not os.path.isfile(tests):
                deny(ref, f"planning/tests/{epic}.md missing — adversarial-reviewer writes "
                          "acceptance tests at Gate 2 before any code is built")
            # Moving the ticket to `building` in the same act as the dispatch
            # means no moment exists in which dispatched work reads as not-started.
            mark_ticket_building(root, ref)
            allow_gated(ti, sub, ref)
        # PLAN dispatch (EPIC only):
        srcm = re.search(r"source:\s*([\w./-]+\.md)", block)
        if not srcm:
            deny(epic, f"{epic} has no '[source: <prd>.md]' line in its board header — "
                       "the epic must name the feature PRD it comes from")
        key = prd_key(srcm.group(1))
        gates = load_gates(root, epic)
        if gates.get(key, {}).get("gate1") != "approved":
            deny(epic, f"source PRD '{key}' has no recorded Gate-1 approval — planning never "
                       "starts on an unreviewed PRD (adversarial-reviewer records it with: "
                       f"python3 scripts/advance-status.py gate1 {key} approved)")
        ok, detail = approved_prd_present(root, key, gates)
        if not ok:
            deny(epic, f"PRD '{key}' has forked: {detail}. The text Gate 1 approved is not on "
                       "this branch, so planning here would build on a draft that never "
                       "carried the approval — and any owner decision recorded only in the "
                       "approved revision is silently missing. Reconcile the document first "
                       "(product-manager: restore the approved text as the base, re-apply any "
                       "later changes on top, and have the owner re-confirm if it materially "
                       "moved). Re-approving the stale copy would hide the fork, not fix it.")
        allow_gated(ti, sub, epic)

    # --- qa-engineer: epic must be at qa ---
    if sub == "qa-engineer":
        epic = require_epic(prompt, sub)
        held(root, epic, sub)
        status, _ = epic_status(root, epic)
        if status != "qa":
            deny(epic, f"{epic} is '{status}' — qa-engineer runs only at status 'qa' "
                       "(planner sets it after the full acceptance suite is green)")
        allow_gated(ti, sub, epic)

    # Unreachable for gated agents; fail closed if a new gated name slips through.
    deny(sub, f"no dispatch rule defined for gated agent '{sub}' — "
              "add one to scripts/hooks/gate_dispatch.py")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        # Fail closed: this hook only fires for Agent-tool calls, so denying on an
        # internal error can never brick unrelated work — but it keeps the gate a gate.
        plog("hook", "deny", "gate_dispatch", f"internal error: {type(e).__name__}")
        print(f"PIPELINE GATE: internal hook error ({type(e).__name__}: {e}) — "
              "failing closed; fix scripts/hooks/gate_dispatch.py", file=sys.stderr)
        sys.exit(2)
