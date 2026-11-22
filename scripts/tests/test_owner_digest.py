#!/usr/bin/env python3
"""Fixtures for scripts/owner-digest.py — compliance check 6 and the digest.

The property under test: a stop (bounce, hold, hold-override, or a transition
into failed-qa) with no LATER `orchestrator|report|<same ref>` line is a
silence, and the audit names it. The check exists to audit the orchestrator's
single-voice mandate, so its own fixtures must cover the ways a silence could
hide: a report logged *before* the stop, a report for a *different* ref, and a
log the script cannot parse.
"""

import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "owner-digest.py")

failures = []


def check(name, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        failures.append(f"{name}: {detail}")


def run(log_text, *args):
    with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False) as fh:
        fh.write(log_text)
        path = fh.name
    try:
        p = subprocess.run(
            [sys.executable, SCRIPT, "--log", path, *args],
            capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr
    finally:
        os.unlink(path)


L = "2026-08-20T10:{m:02d}:00Z|{actor}|{event}|{ref}|{note}\n"


def line(m, actor, event, ref, note=""):
    return L.format(m=m, actor=actor, event=event, ref=ref, note=note)


print("owner-digest fixtures\n")

# --- audit: the four stop shapes, told and untold ---------------------------
told = (line(1, "script", "bounce", "E6", "#1 gate2 blocked")
        + line(2, "orchestrator", "report", "E6", "owner informed"))
code, out = run(told, "--audit", "E6")
check("a bounce with a later owner-report is clean", code == 0, out)

untold = line(1, "script", "bounce", "E6", "#1 gate2 blocked")
code, out = run(untold, "--audit", "E6")
check("a bounce with no report is a silence", code == 1, out)
check("the silence names the ref", "E6" in out, out)
check("and points at the remedy", "orchestrator|report" in out, out)

early = (line(1, "orchestrator", "report", "E6", "status update")
         + line(2, "script", "bounce", "E6", "#1 blocked"))
code, out = run(early, "--audit", "E6")
check("a report BEFORE the stop does not count", code == 1, out)

wrong_ref = (line(1, "script", "hold", "E6", "device check failed")
             + line(2, "orchestrator", "report", "E7", "owner informed"))
code, out = run(wrong_ref, "--audit", "all")
check("a report for a different ref does not count", code == 1, out)

fq = (line(1, "script", "transition", "E2a", "qa->failed-qa")
      + line(2, "orchestrator", "report", "E2a", "owner informed"))
code, out = run(fq, "--audit", "E2a")
check("a failed-qa transition is a stop, and told is clean", code == 0, out)

fq_untold = line(1, "script", "transition", "E2a", "qa->failed-qa")
code, out = run(fq_untold, "--audit", "E2a")
check("an untold failed-qa is a silence", code == 1, out)

ov = line(1, "script", "hold-override", "E3a", "owner authorized crossing")
code, out = run(ov, "--audit", "all")
check("a hold-override needs a report too", code == 1, out)

benign = (line(1, "script", "transition", "E5", "building->qa")
          + line(2, "script", "run", "green", ""))
code, out = run(benign, "--audit", "all")
check("ordinary transitions and sensor runs are not stops", code == 0, out)

# --- audit: scoping ---------------------------------------------------------
scoped = (line(1, "script", "bounce", "E6-T2", "ticket-level stop")
          + line(2, "script", "bounce", "E7", "other epic"))
code, out = run(scoped, "--audit", "E6")
check("an epic target covers its tickets", code == 1 and "E6-T2" in out, out)
check("and does not drag in other epics", "E7" not in out, out)

# --- robustness -------------------------------------------------------------
code, out = run("this is not a log line at all\n", "--audit", "all")
check("an unreadable log fails the audit rather than passing it",
      code == 1, out)

code, out = run("", "--audit", "all")
check("an empty log audits clean", code == 0, out)

p = subprocess.run(
    [sys.executable, SCRIPT, "--log", "/nonexistent/pipeline.log"],
    capture_output=True, text=True)
check("a missing log file produces an empty digest, not a crash",
      p.returncode == 0, p.stdout + p.stderr)

# --- digest -----------------------------------------------------------------
code, out = run(untold, "--since", "3650")
check("the digest runs and flags the untold stop",
      code == 0 and "NO record" in out, out)
check("the digest says no agent wrote it", "no agent wrote this" in out, out)

print()
if failures:
    print(f"{len(failures)} fixture(s) failed:", file=sys.stderr)
    for f in failures:
        print(f"  {f}", file=sys.stderr)
    sys.exit(1)
print("all owner-digest fixtures pass")
