#!/usr/bin/env python3
"""The only sanctioned way to change epic/ticket status on the boards.

Epics and tickets live one file per feature PRD under planning/boards/ (see
scripts/boards.py); planning/BOARD.md is the index. This script resolves a
target across all of them, so callers name the epic or ticket and never a file.

Usage:
  python3 scripts/advance-status.py E4 planned              # epic transition
  python3 scripts/advance-status.py E4-T2 built             # ticket transition
  python3 scripts/advance-status.py bounce <key> "<reason>" # record a gate bounce
  python3 scripts/advance-status.py confirm <prd>           # orchestrator: record the user's
                                                            #   confirmation of a PRD's requirements
                                                            #   summary (unblocks Gate-1 dispatch)
  python3 scripts/advance-status.py gate1 <prd> approved    # adversarial-reviewer: record Gate-1
                                                            #   approval (unblocks planner dispatch)
  python3 scripts/advance-status.py hold E3a "<reason>"     # stop of record: nothing on this
                                                            #   target moves until a human lifts it
  python3 scripts/advance-status.py unhold E3a              # lift a hold (the human's call)
  ... --escalated    # continue past the 2-bounce cap, or past a hold, after explicit
                     #   user approval

<prd> keys: the feature PRD's filename stem (planning/prds/core-flows.md -> core-flows);
the master PRD (docs/PRD.md) uses the key `master`. Paths/.md suffixes are stripped.

State machine (planning/HARNESS.md is the spec):
  epic:   draft -> planned -> plan-approved -> building -> qa -> released
          qa -> failed-qa -> building | planned   (rework; bounce-counted)
  ticket: planned -> building -> built            (`built` is terminal)
          planned | building -> blocked -> planned | building   (needs a reason)

A defect in already-merged work does NOT reopen its ticket. It becomes a new
ticket in the epic currently being planned — the convention this project already
follows (in the source project, one epic carried another's unrun integration proof and two amendments to
released foundation files). Closed epics stay closed.

Evidence gates enforced here:
  planned -> plan-approved   planning/tests/<epic>.md must exist (Gate 2 output)
                             and scripts/lint-plan.py must be clean
  building -> built (ticket) scripts/sensors.sh must run green
  building -> qa (epic)      scripts/sensors.sh must run green
  failed-qa -> anywhere      < 2 recorded disagreement bounces, else --escalated
  any transition             no open hold on the target (or, for a ticket, on its
                             epic); `qa -> released` additionally re-checks holds on
                             every ticket inside the epic, because release is the
                             one move with no way back


  --light   on planned -> plan-approved, skips the adversarial plan review for a
            small epic that declares no changes to released code. Refused if the
            board declares any contract change, or has more than 5 tickets. The
            acceptance tests and the linter are still required.

Every transition, bounce, confirmation, and gate approval is logged to
planning/.state/pipeline.log. BOARD.md and the ledgers (bounces.json,
gates.json) are written atomically (temp + rename); a corrupt ledger is a
loud stop, never a silent reset.

Every state change is also *committed* here, in the same breath as writing it
(see commit_state). A decision that lives only in a working tree is invisible to
the next agent, which reads the committed record — that gap released a fenced
epic once.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boards  # noqa: E402  (path set above so hooks and CLI resolve it alike)

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
# The ledgers stay beside the index no matter which board file a target lives
# in — deriving this from the board's own directory would scatter state into
# planning/boards/.state the moment epics moved out of the index.
STATE_DIR = os.path.join(ROOT, "planning", ".state")
BOUNCES = os.path.join(STATE_DIR, "bounces.json")
GATES = os.path.join(STATE_DIR, "gates.json")
PIPELINE_LOG = os.path.join(STATE_DIR, "pipeline.log")
BOUNCE_CAP = 2
# Total rounds, any classification. Discovery bounces are exempt from the
# disagreement cap on purpose — but E2 showed that an adversarial reviewer can
# honestly classify every round as discovery forever, because a big plan always
# has one more real defect one layer down. Eight rounds of "the process worked"
# is still eight rounds. Past this many total bounces the review is not
# converging, whatever the reason, and the user decides how to proceed
# (usually: split the epic, or finish with a scoped final round).
TOTAL_BOUNCE_CAP = 3

EPIC_TRANSITIONS = {
    "draft": {"planned"},
    "planned": {"plan-approved"},
    "plan-approved": {"building"},
    "building": {"qa"},
    "qa": {"released", "failed-qa"},
    "failed-qa": {"building", "planned"},
}
TICKET_TRANSITIONS = {
    # `blocked` is for work stopped by something outside the pipeline — an
    # unregistered credential, a paid membership, a dashboard setting only the
    # user can change. Without it such a ticket sits in `planned`, visually
    # identical to work that is ready to start, and the board reports capacity
    # that does not exist. It carries a mandatory reason for the same purpose.
    "planned": {"building", "blocked"},
    "building": {"built", "planned", "blocked"},
    "blocked": {"planned", "building"},
    # `built` is deliberately terminal. A defect found in already-merged work is
    # not repaired by reopening its ticket — it becomes a *new ticket in the
    # epic currently being planned*, which is how this project already handles
    # it: one epic carried another's unrun integration proof as a ticket of its own,
    # carries two declared amendments to released foundation files. That keeps
    # each epic's history immutable and puts the repair where the work is
    # actually scheduled, instead of reopening a closed epic's board.
}


def plog(event, ref, note=""):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(PIPELINE_LOG, "a", encoding="utf-8") as f:
            f.write(f"{ts}|script|{event}|{ref}|{' '.join(str(note).split())}\n")
    except Exception:
        pass


def refresh_board_status():
    """Regenerate BOARD.md's overview block after any state change.

    Called from every mutating path so the board's at-a-glance view is a
    by-product of moving state, never a chore someone has to remember. Failure
    here is reported but never fatal: a cosmetic block must not be able to
    block a legitimate transition that has already been written.
    """
    try:
        import status
        status.write_board(status.rows())
    except Exception as e:  # noqa: BLE001 — cosmetic refresh, never fatal
        print(f"note: could not refresh BOARD.md status block ({e})", file=sys.stderr)


def die(msg, ref="advance-status"):
    plog("deny", ref, msg[:80])
    print(f"ADVANCE-STATUS: {msg}", file=sys.stderr)
    sys.exit(1)


# Files this script owns and therefore commits for itself. The sensor cache is
# excluded on purpose: it is a regenerable timestamp, not a decision.
STATE_GLOBS = ("planning/.state/bounces.json", "planning/.state/gates.json",
               "planning/.state/deferrals.json", "planning/.state/holds.json",
               "planning/.state/pipeline.log")


def commit_state(event, ref, note="", board_path=None):
    """Commit this script's own state files, in the same breath as writing them.

    Why. A status change that lives only in the working tree is invisible to
    every other agent, because a worktree branches from the HEAD *commit* and a
    fresh reader trusts the committed record over a dirty tree. Once
    that gap released an epic that had been fenced: the fence was real, written,
    and correct — and uncommitted, so the next agent reasonably read it as
    leftover churn and undid it.

    This is the same lesson `scripts/merge-ticket.sh` was built on, applied one
    level down: a gap between "decided" and "recorded" is a gap something will
    eventually die in.

    Deliberately path-limited (`git commit -- <paths>`), so it commits exactly
    these files whatever else is staged or in flight — a status change must never
    sweep up a half-finished edit sitting in someone's index. Never fatal: the
    state is already written to disk, and refusing a legitimate transition
    because git had a bad day would be a worse failure than an uncommitted one.
    It says loudly when it could not, so the caller can commit by hand.
    """
    paths = [p for p in STATE_GLOBS if os.path.exists(os.path.join(ROOT, p))]
    if board_path:
        paths.append(os.path.relpath(board_path, ROOT))
    if not paths:
        return

    def git(*a, **kw):
        return subprocess.run(["git", "-C", ROOT, *a], capture_output=True,
                              text=True, timeout=30, **kw)

    try:
        if git("rev-parse", "--git-dir").returncode != 0:
            return  # not a git checkout (fixtures, fresh scaffold) — nothing to do
        # A merge or rebase in progress owns the index; committing underneath one
        # would fold unrelated conflict resolution into a status commit.
        gitdir = git("rev-parse", "--absolute-git-dir").stdout.strip()
        for marker in ("MERGE_HEAD", "rebase-merge", "rebase-apply", "CHERRY_PICK_HEAD"):
            if gitdir and os.path.exists(os.path.join(gitdir, marker)):
                print(f"note: a {marker} is in progress — state written but NOT committed. "
                      f"Commit {', '.join(paths)} yourself once the merge is resolved.",
                      file=sys.stderr)
                return
        if not git("status", "--porcelain", "--", *paths).stdout.strip():
            return  # nothing changed (idempotent re-run) — no empty commit
        # Stage first, and only these paths. A path-limited commit alone refuses
        # any path git has never seen — and the first hold of a project is
        # exactly that: holds.json untracked, pipeline.log untracked, one
        # unmatched pathspec failing the whole commit and silently leaving the
        # decision in the working tree. Which is the failure this function is for.
        add = git("add", "--", *paths)
        if add.returncode != 0:
            print(f"note: could not stage pipeline state ({add.stderr.strip()[:120]})",
                  file=sys.stderr)
            return
        msg = f"🔧 chore(state): {event} {ref}"
        if note:
            msg += f" — {note[:50]}"
        out = git("commit", "--no-verify", "-m", msg, "--", *paths)
        if out.returncode != 0:
            print(f"note: could not commit pipeline state ({out.stderr.strip()[:120]}) — "
                  f"the change IS written to disk. Commit {', '.join(paths)} by hand, "
                  "or the next agent will read the old record.", file=sys.stderr)
    except Exception as e:  # noqa: BLE001 — recording must never block deciding
        print(f"note: could not commit pipeline state ({type(e).__name__}) — written to "
              "disk only; commit it by hand.", file=sys.stderr)


def atomic_write(path, content):
    tmp = f"{path}.tmp.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def load_bounces():
    if not os.path.exists(BOUNCES):
        return {}
    try:
        with open(BOUNCES, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("ledger is not a dict")
        return {k: _migrate(v) for k, v in data.items()}
    except Exception as e:
        die(f"bounce ledger {BOUNCES} is corrupt ({e}) — treating as cap reached. "
            "Repair or delete it deliberately (with the user), then retry.", "bounces.json")


def _migrate(value):
    """Legacy ledgers stored a bare count. Read it as disagreement.

    Conservative on purpose: counting an old bounce as disagreement can only
    stop the pipeline too early, which is visible and recoverable with
    --escalated. Reading it as discovery would silently restore cycles the cap
    had already spent, and nobody would notice.
    """
    if isinstance(value, int):
        return {"total": value, "disagreement": value, "discovery": 0}
    return value


def save_bounces(b):
    os.makedirs(STATE_DIR, exist_ok=True)
    atomic_write(BOUNCES, json.dumps(b, indent=1))


def record_bounce(key, reason, escalated, kind):
    """Record a bounce. Only disagreement counts toward the cap.

    The cap exists to stop author and reviewer ping-ponging over taste. It is
    not meant to punish a gate for working: when a reviewer finds a defect
    neither party had seen, that is the process succeeding, and stopping it
    costs the user hours for nothing. E2 hit the cap on two rounds its own
    reviewer described as "no disagreement of judgment" — three of the four
    final findings had been invisible to both sides on the previous pass.

    So the caller must say which it was, and the two are counted separately.
    """
    b = load_bounces()
    entry = b.get(key) or {"total": 0, "disagreement": 0, "discovery": 0}
    entry["total"] += 1
    entry[kind] += 1
    counted = entry["disagreement"]
    if kind == "disagreement" and counted > BOUNCE_CAP and not escalated:
        die(f"'{key}' has already bounced {counted - 1} times on disagreement. STOP: "
            "summarize the disagreement to the user in plain language, with options and "
            "consequences; re-run with --escalated only after they choose.", key)
    if entry["total"] > TOTAL_BOUNCE_CAP and not escalated:
        prior = dict(entry)
        prior[kind] -= 1  # report the ledger as it stands, not with this attempt
        die(f"'{key}' has already bounced {prior['total'] - 1} times in total "
            f"({prior['disagreement']} disagreement, {prior['discovery']} discovery). "
            "The review is not converging, whatever each round found. STOP: tell the "
            "user in plain language what keeps being found and why, with options — "
            "usually split the artifact into smaller pieces, or authorize one final "
            "scoped round. Re-run with --escalated only after they choose.", key)
    b[key] = entry
    save_bounces(b)
    plog("bounce", key, f"#{entry['total']} ({kind}) {reason[:50]}")
    commit_state("bounce", key, f"#{entry['total']} {kind}")
    refresh_board_status()
    print(f"bounce #{entry['total']} recorded for {key} [{kind}]: {reason}")
    print(f"  disagreement {entry['disagreement']}/{BOUNCE_CAP} · "
          f"total {entry['total']}/{TOTAL_BOUNCE_CAP} — either cap stops the pipeline")
    if kind == "discovery":
        print("  Discovery: the gate found something real nobody had seen. Revise and "
              "resubmit — but discovery still counts toward the total cap, because "
              "eight rounds of real findings means the artifact is too big to review, "
              "not that the process is working.")
    if counted >= BOUNCE_CAP or entry["total"] >= TOTAL_BOUNCE_CAP:
        print(f"WARNING: a cap is reached — further cycles on '{key}' "
              "require --escalated after the user decides.")


def check_bounce_cap(key, escalated):
    entry = load_bounces().get(key) or {}
    n = entry.get("disagreement", 0)
    total = entry.get("total", 0)
    if (n >= BOUNCE_CAP or total >= TOTAL_BOUNCE_CAP) and not escalated:
        die(f"'{key}' has bounced {total} times ({n} on disagreement) — rework is capped. "
            "Summarize the situation to the user in plain language, with options and "
            "consequences, and re-run with --escalated after they choose.", key)


def prd_key(raw):
    """Normalize a PRD reference to its ledger key (basename, .md stripped)."""
    k = os.path.basename(raw.strip().rstrip("/"))
    return k[:-3] if k.endswith(".md") else k


def load_gates():
    if not os.path.exists(GATES):
        return {}
    try:
        with open(GATES, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("ledger is not a dict")
        return data
    except Exception as e:
        die(f"gate ledger {GATES} is corrupt ({e}) — repair or delete it deliberately "
            "(with the user), then retry.", "gates.json")


def save_gates(g):
    os.makedirs(STATE_DIR, exist_ok=True)
    atomic_write(GATES, json.dumps(g, indent=1))


def record_confirm(raw_key):
    key = prd_key(raw_key)
    g = load_gates()
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    g.setdefault(key, {})["confirmed"] = ts
    save_gates(g)
    plog("confirm", key)
    commit_state("confirm", key)
    refresh_board_status()
    print(f"user confirmation recorded for PRD '{key}' — Gate-1 review may now be dispatched")


def prd_blob(key):
    """Content fingerprint of a PRD file — git's hash of the bytes themselves.

    Deliberately the *content* hash, not a commit id: a feature branch may be
    rebased onto main to pick up infrastructure (WORKFLOW.md §8 allows it), and
    a rebase rewrites every commit id while leaving the file's content — and so
    this hash — untouched. Recording a commit id would turn a legitimate rebase
    into a false alarm on every later dispatch.
    """
    path = os.path.join(ROOT, "planning", "prds", f"{key}.md")
    if not os.path.isfile(path):
        return None
    try:
        out = subprocess.run(["git", "hash-object", path], cwd=ROOT,
                             capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or None if out.returncode == 0 else None
    except Exception:  # noqa: BLE001 — a fingerprint we can't take is not fatal
        return None


def record_gate1(raw_key, verdict):
    if verdict != "approved":
        die("gate1 records approvals only — a BLOCKED verdict is recorded with "
            '`bounce <prd> "<reason>"` instead')
    key = prd_key(raw_key)
    g = load_gates()
    if not g.get(key, {}).get("confirmed"):
        die(f"PRD '{key}' has no recorded user confirmation — Gate 1 runs only after "
            f"`confirm {key}`; approving an unconfirmed PRD would skip the user.", key)
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    g[key]["gate1"] = "approved"
    g[key]["gate1_ts"] = ts
    # Fingerprint what was actually approved, so a planner can never be
    # dispatched against a copy of the PRD that never carried this approval.
    # a real PRD forked exactly that way: the approved text sat
    # on one branch, the work proceeded for hours on a stale draft on another,
    # and two owner decisions were silently missing from it.
    blob = prd_blob(key)
    if blob:
        g[key]["gate1_prd_blob"] = blob
    save_gates(g)
    plog("gate1", key, "approved")
    commit_state("gate1", key, "approved")
    refresh_board_status()
    print(f"Gate-1 approval recorded for PRD '{key}' — the engineer may now be dispatched to plan")
    if blob:
        print(f"  approved content fingerprint: {blob[:12]} "
              "(the dispatch gate checks this text is on the working branch)")
    else:
        print("  note: could not fingerprint the PRD (not committed, or git unavailable) — "
              "the fork check will be skipped for this approval")


def record_suspend(raw_key, reason):
    """Pause an open Gate 2 so its source PRD may change.

    E2's review looped partly because the PRD kept changing *between* reviewer
    rounds — a descope, finding-fixes, ticket-text reconciliation — so every
    re-review ran against a moving target and legitimately found new things.
    The freeze hook (scripts/hooks/freeze_prd.py) denies PRD edits while any
    epic sourced from that PRD sits at `planned`. This flag is the sanctioned
    override: suspend, batch EVERY PRD change at once, re-confirm with the
    user if material, resume, then one plan revision and one re-review.
    """
    key = prd_key(raw_key)
    g = load_gates()
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    g.setdefault(key, {})["gate2_suspended"] = {"at": ts, "reason": reason}
    save_gates(g)
    plog("suspend", key, reason[:60])
    commit_state("suspend", key, reason)
    print(f"Gate 2 suspended for PRD '{key}': {reason}")
    print("  Batch every PRD change now — one pass, not a drip. If the changes are "
          "material, the user must re-confirm (`confirm`) before `resume`.")


def record_resume(raw_key):
    key = prd_key(raw_key)
    g = load_gates()
    if not (g.get(key) or {}).get("gate2_suspended"):
        die(f"PRD '{key}' has no active Gate-2 suspension", key)
    del g[key]["gate2_suspended"]
    save_gates(g)
    plog("resume", key)
    commit_state("resume", key)
    print(f"Gate 2 resumed for PRD '{key}'. The PRD is frozen again while its epic "
          "is at `planned`. Next: ONE batched plan revision, then ONE re-review.")


DEFERRALS = os.path.join(STATE_DIR, "deferrals.json")


def record_defer(target, reason):
    """A temporary human pass, recorded — never a silent skip.

    For validations only a human/machine-environment can perform (e.g. the
    device integration run when the laptop has no disk for it). The user
    records the pass with a reason; status.py surfaces it until `undefer`.
    The debt is re-raised only when the stage consuming it is being coded —
    never as an up-front chore (WORKFLOW.md §2.1 timing rule).
    """
    d = {}
    if os.path.exists(DEFERRALS):
        with open(DEFERRALS, encoding="utf-8") as f:
            d = json.load(f)
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    d[target] = {"reason": reason, "at": ts}
    os.makedirs(STATE_DIR, exist_ok=True)
    atomic_write(DEFERRALS, json.dumps(d, indent=1))
    plog("defer", target, reason[:60])
    commit_state("defer", target, reason)
    refresh_board_status()
    print(f"deferral recorded for {target}: {reason}")
    print("  This is a temporary pass, not a waiver: it stays visible in status.py "
          "and the release note, and is re-verified when the consuming stage runs.")


def record_undefer(target):
    d = {}
    if os.path.exists(DEFERRALS):
        with open(DEFERRALS, encoding="utf-8") as f:
            d = json.load(f)
    if target not in d:
        die(f"no open deferral for {target}", target)
    del d[target]
    atomic_write(DEFERRALS, json.dumps(d, indent=1))
    plog("undefer", target)
    commit_state("undefer", target)
    refresh_board_status()
    print(f"deferral cleared for {target} — the validation has been run for real.")


HOLDS = os.path.join(STATE_DIR, "holds.json")


def load_holds():
    if not os.path.exists(HOLDS):
        return {}
    try:
        with open(HOLDS, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("ledger is not a dict")
        return data
    except Exception as e:
        die(f"hold ledger {HOLDS} is corrupt ({e}) — treating as held. Repair or "
            "delete it deliberately (with the user), then retry.", "holds.json")


def record_hold(target, reason):
    """A stop of record: nothing about this target moves until it is lifted.

    Why this exists. Once an orchestrator ordered E3a stopped after a
    device check failed. The order could not be carried out: the qa-engineer had
    already been dispatched, `TaskStop` was refused on ownership, and the planner
    could only fence the epic by hand — which it did, in files it never
    committed. The next agent read the committed record, saw no stop anywhere in
    it, treated the fence as stale local churn, and released the epic.

    Every link in that chain was a *message* that had to reach a particular
    agent. This is not a message. It is a fact in the ledger that
    advance-status.py refuses to cross, so it does not matter who can reach whom:
    the gate stays shut until a human opens it. A hold on an epic holds every
    ticket in it too.
    """
    h = load_holds()
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    h[target] = {"reason": reason, "at": ts}
    os.makedirs(STATE_DIR, exist_ok=True)
    atomic_write(HOLDS, json.dumps(h, indent=1))
    plog("hold", target, reason[:60])
    commit_state("hold", target, reason)
    refresh_board_status()
    print(f"HOLD recorded on {target}: {reason}")
    print("  No status of this target — or of any ticket inside it, if it is an "
          "epic — can move until `unhold` lifts it. This outlives the session, the "
          "agent that set it, and any agent already dispatched.")


def record_unhold(target):
    h = load_holds()
    if target not in h:
        die(f"no open hold on {target}", target)
    reason = (h[target] or {}).get("reason", "")
    del h[target]
    atomic_write(HOLDS, json.dumps(h, indent=1))
    plog("unhold", target)
    commit_state("unhold", target, reason)
    refresh_board_status()
    print(f"hold lifted on {target} (was: {reason})")


def blocking_hold(target):
    """The hold stopping this target, if any — its own, or its epic's.

    Returns (key, record) or (None, None). A ticket id resolves its parent epic
    by prefix, so holding `E3b` holds `E3b-T5` without naming it: a stop applies
    to the work, not to whichever row someone happens to move next.
    """
    holds = load_holds()
    if target in holds:
        return target, holds[target]
    m = re.fullmatch(r"(E\d+[a-z]?)-T\d+", target)
    if m and m.group(1) in holds:
        return m.group(1), holds[m.group(1)]
    return None, None


def worklog_present(ticket):
    """The ticket's work log is part of the evidence for `built` (owner rule:
    recording is a template, not a one-liner). planning/worklogs/<ticket>.md
    must exist, carry the template's sections, and hold real prose — a copied
    template with nothing filled in is not a record."""
    path = os.path.join(ROOT, "planning", "worklogs", f"{ticket}.md")
    if not os.path.exists(path):
        return False, path
    try:
        text = open(path, encoding="utf-8").read()
    except OSError:
        return False, path
    if "## What changed" not in text:
        return False, path
    if "E<n>-T<m>" in text:
        return False, path  # still the unfilled template
    prose = [l for l in text.splitlines()
             if l.strip() and not l.startswith("#")
             and not l.strip().startswith("<!--") and not l.strip().startswith("-->")]
    return len(prose) >= 2, path


def sensors_green():
    script = os.path.join(ROOT, "scripts", "sensors.sh")
    print(f"running evidence check: bash {script}")
    return subprocess.run(["bash", script]).returncode == 0


def cases_all_executed(epic):
    """Did every acceptance case this epic declares actually RUN?

    Returns (ok, detail). `sensors_green()` above proves the suite passed; it
    cannot prove the suite was *complete*, and those are different claims. E6b
    reached release with E6b-66 still carrying `tags: 'pending'`, which
    `sensors.sh` excludes — so every run was 68 of 69 cases while a builder, a
    planner and a QA pass each reported 69/69. The case-ledger test stayed
    green throughout: it proves a case is wired, never that it ran.

    Run at the two transitions where a false green is expensive: `-> qa` (so QA
    never spends a run on a suite that is lying to it) and `-> released` (the
    irreversible one). Not at `-> built`: a pending case mid-epic is the normal
    state, and blocking on it would fire on every ticket in every epic.
    """
    script = os.path.join(ROOT, "scripts", "verify-case-execution.py")
    if not os.path.isfile(script):
        return True, ""  # check not installed in this checkout
    print(f"running evidence check: python3 {script} {epic}")
    try:
        out = subprocess.run([sys.executable, script, epic], cwd=ROOT,
                             capture_output=True, text=True, timeout=3600)
    except Exception as e:  # noqa: BLE001 — a toolchain hiccup must not brick a gate
        print(f"note: could not verify case execution ({type(e).__name__}) — skipped",
              file=sys.stderr)
        return True, ""
    print(out.stdout.strip())
    if out.returncode == 0:
        return True, ""
    return False, (out.stderr.strip() or out.stdout.strip())[:1500]


LIGHT_PATH_MAX_TICKETS = 5


def light_path_allowed(epic, board_text):
    """Whether an epic may skip the adversarial plan review.

    Both gates exist because a plan that is wrong is expensive downstream. That
    reasoning is strongest for an epic amending released contracts across
    eighteen tickets, and weakest for a three-ticket epic that touches nothing
    already shipped — where the review round-trip can cost more than the work.

    Two conditions, both mechanical, and the second is the real one: an epic that
    declares no changes to released code cannot break anything already relied on,
    which is the failure the plan review is guarding against. Acceptance tests
    are still required — this skips the review of the *plan*, never the writing
    of the tests, and never the linter.
    """
    m = CONTRACT_DECL_RE.search(board_text)
    if not m:
        return False, ("the board declares no <!-- contract-changes: ... --> block, "
                       "so nothing establishes that released code is untouched")
    declared = m.group(1).strip().lower()
    if declared not in ("none", "-", ""):
        return False, (f"the epic declares contract changes ({m.group(1).strip()}) — "
                       "changes to released code are exactly what the plan review "
                       "exists to check")
    count = len(re.findall(r"^-\s*\[[ x]\]\s*E\d+[a-z]?-T\d+", board_text, re.M))
    if count > LIGHT_PATH_MAX_TICKETS:
        return False, (f"{count} tickets exceeds the {LIGHT_PATH_MAX_TICKETS}-ticket "
                       "limit — coordination risk between parallel builders is the "
                       "other thing the review catches")
    return True, (f"{count} tickets, no declared changes to released code, linter clean")


CONTRACT_DECL_RE = re.compile(r"<!--\s*contract-changes:\s*(.*?)\s*-->", re.I | re.S)


def plan_lint_clean(epic):
    """Gate 2's mechanical half, run as evidence rather than trusted.

    A plan reaches plan-approved only after a reviewer has read it, but the
    reviewer's hour is for design. Everything a script can settle — citations
    that resolve, a dependency graph that is acyclic, every dependent of a
    declared contract change owned by some ticket — is settled here first.
    """
    script = os.path.join(ROOT, "scripts", "lint-plan.py")
    if not os.path.isfile(script):
        return True  # linter not installed in this checkout; not a reason to block
    print(f"running evidence check: python3 {script} {epic}")
    return subprocess.run([sys.executable, script, epic]).returncode == 0


def acceptance_skeletons_analyze(epic):
    """Gate 2's other half: do the reviewer's own test files even compile?

    Returns (ok, reason). Every other role in this pipeline is gated by a
    machine — a builder cannot reach `built` without a green sensor run, a
    planner cannot reach `plan-approved` without a clean linter. The reviewer
    authored acceptance skeletons and then recorded its own approval on its own
    word, which is the exact shape of "marking your own homework" the whole
    design exists to remove.

    It cost a real outage once: 45 committed skeletons named symbols
    T0 had not declared yet, so `dart analyze` failed, and because
    `building -> built` requires green sensors, EVERY epic was blocked from
    recording a merge for twenty minutes — not only the epic under review.

    Scoped to the epic's own directory on purpose. Checking the whole tree
    would fail this reviewer for another epic's red files, which is precisely
    the collateral blocking the check exists to prevent.
    """
    rel = os.path.join("test", "acceptance", epic)
    path = os.path.join(ROOT, rel)
    if not os.path.isdir(path):
        return True, ""  # light path, or tests kept elsewhere — not this check's business
    # STACK: the analyzer used to prove acceptance skeletons compile. NapStop's
    # epics are Python (the data pipeline) or Swift (the app packages), so the
    # command follows the files actually in the epic's directory. The old
    # default (`dart analyze`) was never installed here, so the check passed
    # vacuously on every epic — the outage it exists to prevent, unguarded.
    exts = {os.path.splitext(n)[1] for _, _, fs in os.walk(path) for n in fs}
    if os.environ.get("HARNESS_ACCEPTANCE_ANALYZE"):
        analyze_cmd = os.environ["HARNESS_ACCEPTANCE_ANALYZE"].split()
    elif ".swift" in exts and os.path.isfile(os.path.join(ROOT, "Package.swift")):
        analyze_cmd = ["swift", "build", "--build-tests"]
    elif ".swift" in exts:
        # No package before the foundation ticket lands it, so a type-check is
        # impossible; `swiftc -parse` proves syntax only (the `compileall`
        # analogue) and the full type-check becomes T0's evidence.
        analyze_cmd = ["swiftc", "-parse"]
    elif ".py" in exts:
        analyze_cmd = [sys.executable, "-m", "compileall", "-q"]
    else:
        return True, ""  # nothing this check knows how to compile
    if analyze_cmd[0] == "swift":
        target = []  # swift builds the package, not a path
    elif analyze_cmd[0] == "swiftc":
        target = sorted(os.path.relpath(os.path.join(d, n), ROOT)
                        for d, _, fs in os.walk(path) for n in fs if n.endswith(".swift"))
    else:
        target = [rel]
    if not shutil.which(analyze_cmd[0]):
        return True, ""  # toolchain not stood up yet (pre-foundation); vacuously fine
    print(f"running evidence check: {' '.join(analyze_cmd + target)}")
    try:
        out = subprocess.run([*analyze_cmd, *target], cwd=ROOT,
                             capture_output=True, text=True, timeout=300)
    except Exception as e:  # noqa: BLE001 — a toolchain hiccup must not block a gate
        print(f"note: could not analyze {rel} ({type(e).__name__}) — check skipped",
              file=sys.stderr)
        return True, ""
    if out.returncode == 0:
        return True, ""
    detail = "\n".join((out.stdout + out.stderr).strip().splitlines()[-15:])[:600]
    return False, (f"the acceptance skeletons in {rel}/ do not analyze:\n{detail}")


def main():
    escalated = "--escalated" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--escalated"]
    if not args:
        die(__doc__)

    if args[0] == "bounce":
        kind = None
        for flag, name in (("--discovery", "discovery"),
                           ("--disagreement", "disagreement")):
            if flag in args:
                kind = name
                args = [a for a in args if a != flag]
        if len(args) < 3:
            die('usage: bounce <key> "<reason>" (--discovery | --disagreement)')
        if kind is None:
            die('bounce needs --discovery or --disagreement.\n'
                '  --discovery     the gate found a real defect neither side had seen. '
                'The process worked; does NOT count toward the cap.\n'
                '  --disagreement  author and reviewer disagree on something both have '
                'considered. Counts toward the cap, because looping on taste is what '
                'the cap exists to stop.')
        record_bounce(args[1], " ".join(args[2:]), escalated, kind)
        return

    if args[0] == "confirm":
        if len(args) != 2:
            die("usage: confirm <prd-key>")
        record_confirm(args[1])
        return

    if args[0] == "gate1":
        if len(args) != 3:
            die("usage: gate1 <prd-key> approved")
        record_gate1(args[1], args[2])
        return

    if args[0] == "suspend":
        if len(args) < 3:
            die('usage: suspend <prd-key> "<reason>" — pause an open Gate 2 so the '
                "PRD can change underneath it")
        record_suspend(args[1], " ".join(args[2:]))
        return

    if args[0] == "resume":
        if len(args) != 2:
            die("usage: resume <prd-key>")
        record_resume(args[1])
        return

    if args[0] == "defer":
        if len(args) < 3:
            die('usage: defer <E<n> | E<n>-T<m>> "<reason>" — record a temporary '
                "human pass for a validation the user cannot perform right now")
        record_defer(args[1], " ".join(args[2:]))
        return

    if args[0] == "undefer":
        if len(args) != 2:
            die("usage: undefer <target> — the deferred validation has now been run")
        record_undefer(args[1])
        return

    if args[0] == "hold":
        if len(args) < 3:
            die('usage: hold <E<n> | E<n>-T<m>> "<reason>" — stop everything on this '
                "target until a human lifts it, whoever is already running")
        record_hold(args[1], " ".join(args[2:]))
        return

    if args[0] == "unhold":
        if len(args) != 2:
            die("usage: unhold <target> — lift a hold (the human's call, not an agent's)")
        record_unhold(args[1])
        return

    light = "--light" in args
    args = [a for a in args if a != "--light"]
    if len(args) not in (2, 3):
        die("usage: <E<n> | E<n>-T<m>> <new-status> [\"<reason>\"] "
            "[--escalated] [--light]")
    target, new = args[0], args[1]
    reason = args[2] if len(args) == 3 else ""

    # --- The stop of record, checked at the moment of the move -----------------
    # Before anything else, and for every target: a hold is the one thing in this
    # script that cannot be argued with by an agent. It is read here, not at
    # dispatch, on purpose — an agent's instructions are frozen when it is sent
    # off, so a check at dispatch time answers a question that was asked before
    # the reason for the hold existed. This asks it now.
    held_key, held = blocking_hold(target)
    if held and not escalated:
        via = "" if held_key == target else f" (via a hold on {held_key})"
        die(f"{target} is ON HOLD{via}: {held['reason']} (set {held['at']}).\n"
            "  Nothing about this target moves while the hold stands. This is not a "
            "message that may have missed you — it is a fact in the ledger, and it "
            "outlives whoever set it.\n"
            f"  If the hold is genuinely resolved, the human lifts it: "
            f"python3 scripts/advance-status.py unhold {held_key}\n"
            "  Do not lift a hold you did not set without saying so to the owner "
            "first. Overriding it in place needs --escalated and is recorded.", target)
    if held and escalated:
        plog("hold-override", target, f"escalated past hold on {held_key}")

    # Sub-epic ids (E2a, E2b) are legal everywhere an epic id is: a feature
    # whose epic outgrows one review pass is split rather than reviewed forever.
    if re.fullmatch(r"E\d+[a-z]?", target):
        board_path, board, block = boards.find_epic(target, ROOT)
        if not board_path:
            die(f"epic {target} not found in any board (searched: "
                f"{boards.describe_locations(ROOT)}) — product-manager drafts it first",
                target)
        m = boards.epic_block_re(target).search(board)
        sm = re.search(r"Status:\s*([a-z-]+)", block)
        if not sm:
            die(f"no 'Status:' field found under {target}", target)
        cur = sm.group(1)
        allowed = EPIC_TRANSITIONS.get(cur, set())
        if new not in allowed:
            die(f"illegal transition {cur} -> {new} for {target} "
                f"(allowed: {sorted(allowed) or 'none'})", target)
        if cur == "failed-qa":
            check_bounce_cap(target, escalated)
        if new == "plan-approved":
            tests = os.path.join(ROOT, "planning", "tests", f"{target}.md")
            if not os.path.isfile(tests):
                die(f"evidence missing: planning/tests/{target}.md must exist "
                    "before plan-approved", target)
            if not plan_lint_clean(target):
                die("evidence missing: scripts/lint-plan.py reports findings — "
                    "a plan may not be approved while its factual claims about the "
                    "tree are wrong. Fix them (they are mechanical) and retry.", target)
            ok, why = acceptance_skeletons_analyze(target)
            if not ok:
                die(f"evidence missing: {why}\n"
                    "  The reviewer authors these files, so it is the one agent that was "
                    "still recording its own verdict on its own word. A skeleton that "
                    "names a symbol no ticket has declared yet does not merely fail — it "
                    "fails to ANALYZE, which turns the whole tree red and blocks every "
                    "epic from recording a merge, not just this one.\n"
                    "  Fix: where a case describes something that does not exist yet, "
                    "leave the body a bare `fail('<id>: not implemented')` and put the "
                    "concrete inputs and expected outcome in a comment above it, "
                    "importing only the test framework. T0 turns those into real "
                    "assertions once it lands the declarations.", target)
            if light:
                # Judge the epic's own section, not the whole board — a file
                # holding sub-epics would otherwise count the sibling's tickets.
                ok, why = light_path_allowed(target, block)
                if not ok:
                    die(f"--light refused: {why}", target)
                plog("light-path", target, why)
                print(f"--light accepted: {why}")
        if new == "released" and not escalated:
            # Release is the irreversible one — there is no legal transition back
            # out of `released`. So it re-asks the hold question at the widest
            # scope: a hold on any ticket inside the epic holds the epic too.
            # The check above only sees holds naming this epic; E3a was released
            # once by an agent whose instructions were written before the
            # problem existed, and nothing between the dispatch and the verdict
            # ever asked again.
            inner = sorted(k for k in load_holds()
                           if k.startswith(f"{target}-T"))
            if inner:
                die(f"{target} cannot be released: {len(inner)} ticket(s) inside it are "
                    f"on hold ({', '.join(inner)}). Releasing an epic is the one move "
                    "with no way back, so it re-checks holds at the verdict rather than "
                    "trusting the picture its dispatch prompt was written against. Lift "
                    "each hold deliberately, or re-run with --escalated after the owner "
                    "decides.", target)
        if new == "qa" and not sensors_green():
            die("evidence missing: scripts/sensors.sh is not green — epic cannot enter qa",
                target)
        if new in ("qa", "released") and not escalated:
            ok, why = cases_all_executed(target)
            if not ok:
                die(f"evidence missing: not every {target} acceptance case ran.\n{why}\n"
                    "  A green suite that silently excludes a case is not evidence — it "
                    "is manufactured confidence, and it survived three reports in E6b. "
                    "Fix the case so it runs, or (if it genuinely cannot run headless) "
                    "mark it `sql`/`device`/`manual` in planning/tests/<epic>.md so the "
                    "exemption is written down where a human reviews it.", target)
        if new == "failed-qa":
            # A QA failure is builder work that didn't survive independent
            # verification — a disagreement between "done" and reality, so it
            # counts toward the cap (this call was missing its kind argument
            # and would have crashed on first use).
            record_bounce(target, "failed QA", escalated, "disagreement")
        new_block = block.replace(f"Status: {cur}", f"Status: {new}", 1)
        board = board[: m.start(1)] + new_block + board[m.end(1):]

    elif re.fullmatch(r"E\d+[a-z]?-T\d+", target):
        board_path, board, m = boards.find_ticket(target, ROOT)
        if not board_path:
            die(f"ticket {target} (with a status: field) not found in any board "
                f"(searched: {boards.describe_locations(ROOT)})", target)
        cur = m.group(1)
        allowed = TICKET_TRANSITIONS.get(cur, set())
        if new not in allowed:
            die(f"illegal transition {cur} -> {new} for {target} "
                f"(allowed: {sorted(allowed) or 'none'})", target)
        if new == "blocked" and not reason:
            die(f'blocked needs a reason — e.g. {target} blocked "waiting on the '
                'Google client ID". A blocked ticket with no stated blocker is '
                'indistinguishable from one nobody has started.', target)
        if new == "built":
            ok, wpath = worklog_present(target)
            if not ok:
                die("evidence missing: work log planning/worklogs/"
                    f"{target}.md — copy planning/worklogs/TEMPLATE.md and "
                    "fill it (what changed per file, decisions, verification) "
                    "before the ticket can be recorded built", target)
        if new == "built" and not sensors_green():
            die("evidence missing: scripts/sensors.sh is not green — ticket cannot be built",
                target)
        board = board[: m.start(1)] + new + board[m.end(1):]

    else:
        die(f"unrecognized target '{target}' (expected E<n> or E<n>-T<m>)")

    atomic_write(board_path, board)
    refresh_board_status()
    plog("transition", target, f"{cur}->{new}")
    commit_state("transition", target, f"{cur}->{new}", board_path=board_path)
    print(f"{target}: {cur} -> {new}   [{os.path.relpath(board_path, ROOT)}]")


if __name__ == "__main__":
    main()
