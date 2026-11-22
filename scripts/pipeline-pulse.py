#!/usr/bin/env python3
"""Stall sensor: notices when the pipeline is idle while work is actionable.

The stall class this targets (owner directive): a stage finishes —
a verdict, a report, a transition — the next dispatch belongs to the
orchestrator, but nothing re-invokes it, so the handoff sits idle until a
human reprompts. Every gate hook in this harness constrains what agents MAY
do; this is the one sensor that fires when nothing is being done at all.

Modes:
  stop-hook      Session Stop hook (owner-authorized "B"): reads
                 hook JSON on stdin; exits 2 with the actionable items on
                 stderr, which BLOCKS the session from going idle until they
                 are dispatched or snoozed with a reason. Respects
                 stop_hook_active to never loop.
  check          Print actionable items; exit 1 if any (0 if healthy/idle-ok).
  cron           Silent; macOS notification when actionable (for launchd).
  snooze N "why" Suppress alerts N minutes (intentional idle, e.g. awaiting
                 the owner). Logged to pipeline.log.

An idle is LEGITIMATE when: work is in flight (last log event is a dispatch),
or everything actionable awaits a human (owner confirmations, holds,
deferrals are deliberately excluded), or a snooze is set.
"""
import json, os, re, subprocess, sys, time

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, "planning", ".state", "pipeline.log")
SNOOZE = os.path.join(ROOT, "planning", ".state", "pulse-snooze")
GRACE_MIN = 5          # a handoff younger than this is presumed being handled
AGENT_BLOCKS = (       # status.py blocks an AGENT can act on
    "!! READY TO DISPATCH",
    "STALLED",
    "!! FINISHED WORK AWAITING COLLECTION",
    "RELEASED BUT NOT ON",
)
# log events that end a stage and hand the baton onward
HANDOFF = re.compile(r"\|(reviewer\|verdict|qa\|verdict|pm\|report|planner\|report|script\|gate\d+)\|")
# Any actor's dispatch line counts: HARNESS.md asks the conductor to log a
# SendMessage resume as `|<agent>|dispatch|`, which the hook never writes, and
# a hook-only match flagged every resumed agent as a dropped baton.
DISPATCH = re.compile(r"^[^|]*\|[^|]+\|dispatch\|")

def snoozed():
    try:
        with open(SNOOZE) as f:
            until, reason = f.read().split("\n", 1)
        if time.time() < float(until):
            return reason.strip()
        os.remove(SNOOZE)
    except (OSError, ValueError):
        pass
    return None

def parse_ts(line):
    try:
        return time.mktime(time.strptime(line[:20], "%Y-%m-%dT%H:%M:%SZ")) - time.timezone
    except ValueError:
        return None

def dropped_baton():
    """A handoff event with no later dispatch, older than the grace window."""
    try:
        with open(LOG) as f:
            lines = [l.rstrip() for l in f.readlines()[-60:] if "|" in l]
    except OSError:
        return None
    last_handoff = last_dispatch = None
    for i, l in enumerate(lines):
        if HANDOFF.search(l):
            last_handoff = i
        if DISPATCH.search(l):
            last_dispatch = i
    if last_handoff is None or (last_dispatch is not None and last_dispatch > last_handoff):
        return None
    ts = parse_ts(lines[last_handoff])
    if ts is None or time.time() - ts < GRACE_MIN * 60:
        return None
    mins = int((time.time() - ts) / 60)
    return f"undispatched handoff, idle {mins}m: {lines[last_handoff]}"

def status_blocks():
    try:
        out = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "status.py")],
                             capture_output=True, text=True, timeout=120, cwd=ROOT).stdout
    except Exception as e:
        return [f"status.py unrunnable ({e}) — pipeline state unverifiable"]
    found, lines = [], out.splitlines()
    for i, l in enumerate(lines):
        if any(l.startswith(b) for b in AGENT_BLOCKS):
            found.append("; ".join(x.strip() for x in lines[i:i + 3] if x.strip()))
    return found

def main():
    if len(sys.argv) > 1 and sys.argv[1] == "snooze":
        mins, reason = int(sys.argv[2]), (sys.argv[3] if len(sys.argv) > 3 else "unstated")
        with open(SNOOZE, "w") as f:
            f.write(f"{time.time() + mins * 60}\n{reason}")
        with open(LOG, "a") as f:
            f.write(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                    + f"|hook|pulse-snooze|{mins}m|{' '.join(reason.split())}\n")
        print(f"pulse snoozed {mins}m: {reason}")
        return 0
    mode = sys.argv[1] if len(sys.argv) > 1 else "check"
    if mode == "stop-hook":
        try:
            payload = json.load(sys.stdin)
        except Exception:
            payload = {}
        if payload.get("stop_hook_active"):   # never loop the session
            return 0
    if snoozed():
        return 0
    items = status_blocks()
    baton = dropped_baton()
    if baton:
        items.append(baton)
    if not items:
        if mode == "check":
            print("pulse: healthy — nothing actionable is idle")
        return 0
    if mode == "cron":
        try:
            note = items[0][:120].replace('"', "'")
            subprocess.run(["osascript", "-e",
                            f'display notification "{note}" with title "Pipeline stalled"'],
                           timeout=10)
        except Exception:
            pass
        return 1
    out = sys.stderr if mode == "stop-hook" else sys.stdout
    print("PIPELINE PULSE: actionable work is idle — dispatch it, or snooze "
          "with a reason (python3 scripts/pipeline-pulse.py snooze <min> \"why\"):", file=out)
    for it in items:
        print(f"  - {it}", file=out)
    return 2 if mode == "stop-hook" else 1

if __name__ == "__main__":
    sys.exit(main())
