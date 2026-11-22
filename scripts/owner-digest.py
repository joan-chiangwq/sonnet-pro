#!/usr/bin/env python3
"""The owner's unfiltered view of the pipeline — generated straight from the log.

Why this exists. Every message between the owner and the pipeline flows through
one agent (the orchestrator's single-voice mandate). That monopoly is useful —
one consistent, plain-language channel — but it is also the one place where a
rule ("bad news is never filtered") is enforced by nothing. This script is the
counterweight: it reads planning/.state/pipeline.log, which is written by
scripts and hooks rather than by any agent, and summarises it in plain
language. If the orchestrator ever softened a stop, this digest contradicts it.

Two modes:

  python3 scripts/owner-digest.py [--since DAYS]
      The digest: every stop (bounce, hold, failed-qa, hold-override), every
      rule denial, and the sensor record for the period — default the last
      7 days. Written for the owner; no agent is involved in producing it.

  python3 scripts/owner-digest.py --audit <epic|prd|all>
      Compliance check 6 (planning/HARNESS.md): every stop in the log must
      have a LATER `orchestrator|report|<same ref>` line recording that the
      owner was told. Exits 1 naming each silence; 0 when clean. Run by
      qa-engineer at every epic boundary.

An unparseable log line is reported, never skipped silently — a log this
script cannot read is itself a finding.
"""

import argparse
import os
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))
DEFAULT_LOG = os.path.join(ROOT, "planning", ".state", "pipeline.log")

# The events that mean "the pipeline stopped and the owner's call is needed
# (or was overridden)". `transition` lines count when they enter failed-qa.
STOP_EVENTS = {"bounce", "hold", "hold-override"}


def parse_line(line):
    """One log line -> (utc_datetime, actor, event, ref, note), or None."""
    parts = line.rstrip("\n").split("|", 4)
    if len(parts) < 4:
        return None
    ts_raw, actor, event, ref = parts[:4]
    note = parts[4] if len(parts) == 5 else ""
    try:
        ts = datetime.strptime(ts_raw, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
    except ValueError:
        return None
    return ts, actor, event, ref, note


def is_stop(event, note):
    if event in STOP_EVENTS:
        return True
    return event == "transition" and note.strip().endswith("->failed-qa")


def read_log(path):
    """Returns (entries, bad_lines). A missing log is simply empty."""
    entries, bad = [], []
    if not os.path.exists(path):
        return entries, bad
    with open(path, encoding="utf-8", errors="replace") as fh:
        for n, line in enumerate(fh, 1):
            if not line.strip():
                continue
            parsed = parse_line(line)
            if parsed is None:
                bad.append((n, line.rstrip("\n")))
            else:
                entries.append(parsed)
    return entries, bad


def matches(ref, target):
    """Does a log ref belong to the audit target? `all` takes everything;
    an epic/prd key takes itself and its tickets (E6 covers E6-T1)."""
    if target == "all":
        return True
    return ref == target or ref.startswith(target + "-")


def audit(entries, target):
    """Every stop needs a later orchestrator|report line for the same ref."""
    silences = []
    for i, (ts, actor, event, ref, note) in enumerate(entries):
        if not is_stop(event, note) or not matches(ref, target):
            continue
        told = any(
            a == "orchestrator" and e == "report" and r == ref
            for (t2, a, e, r, n2) in entries[i + 1:]
        )
        if not told:
            silences.append((ts, event, ref, note))
    return silences


def digest(entries, bad, since_days):
    cutoff = datetime.now(timezone.utc) - timedelta(days=since_days)
    period = [e for e in entries if e[0] >= cutoff]
    print(f"OWNER DIGEST — last {since_days} day(s), "
          f"{len(period)} logged event(s). Straight from the log; "
          "no agent wrote this.")
    if not period and not bad:
        print("  Nothing happened in the period.")
        return 0

    stops = [e for e in period if is_stop(e[2], e[4])]
    print(f"\nStops needing (or overriding) your call: {len(stops)}")
    for ts, actor, event, ref, note in stops:
        label = "failed-qa" if event == "transition" else event
        print(f"  {ts:%Y-%m-%d %H:%M} · {label} · {ref} · {note.strip()}")

    # Silences are the headline: stops nobody recorded telling you about.
    silences = [s for s in audit(entries, "all")
                if s[0] >= cutoff]
    if silences:
        print(f"\n⚠ Stops with NO record that you were told: {len(silences)}")
        for ts, event, ref, note in silences:
            label = "failed-qa" if event == "transition" else event
            print(f"  {ts:%Y-%m-%d %H:%M} · {label} · {ref} · {note.strip()}")

    denies = [e for e in period if e[2] == "deny"]
    print(f"\nRule enforcement: {len(denies)} denied action(s)"
          + (" — each one is the machinery catching an out-of-order step:"
             if denies else ""))
    for ts, actor, event, ref, note in denies[-10:]:
        print(f"  {ts:%Y-%m-%d %H:%M} · {ref} · {note.strip()}")

    runs = [e for e in period if e[2] == "run"]
    green = sum(1 for e in runs if e[3] == "green")
    red = sum(1 for e in runs if e[3] == "red")
    vac = sum(1 for e in runs if e[3] == "vacuous")
    print(f"\nSensor record: {green} green · {red} red · {vac} vacuous")

    if bad:
        print(f"\n⚠ {len(bad)} log line(s) this script could not read "
              "(a log that cannot be read is itself a finding):")
        for n, line in bad[:5]:
            print(f"  line {n}: {line[:80]}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--since", type=int, default=7, metavar="DAYS",
                    help="digest period in days (default 7)")
    ap.add_argument("--audit", metavar="TARGET",
                    help="compliance check 6: 'all', an epic (E6), or a PRD key")
    ap.add_argument("--log", default=DEFAULT_LOG,
                    help="log path override (used by the fixture tests)")
    args = ap.parse_args()

    entries, bad = read_log(args.log)

    if args.audit:
        silences = audit(entries, args.audit)
        if bad:
            print(f"AUDIT: {len(bad)} unreadable log line(s) — fix the log "
                  "before trusting this audit.", file=sys.stderr)
            return 1
        if silences:
            print(f"AUDIT: {len(silences)} stop(s) with no record the owner "
                  f"was told (target: {args.audit}):")
            for ts, event, ref, note in silences:
                label = "failed-qa" if event == "transition" else event
                print(f"  {ts:%Y-%m-%d %H:%M} · {label} · {ref} · "
                      f"{note.strip()}")
            print("Each needs an `orchestrator|report|<ref>` line after the "
                  "stop — see planning/HARNESS.md, compliance check 6.")
            return 1
        print(f"AUDIT: clean — every stop under '{args.audit}' has a matching "
              "owner-report line.")
        return 0

    return digest(entries, bad, args.since)


if __name__ == "__main__":
    sys.exit(main())
