#!/usr/bin/env python3
# STACK ADAPTER FIXTURES — these tests exercise a stack-specific sensor and
# reference its toolchain by name; adapt alongside the script they pin.
"""Fixtures for the case-execution check (scripts/verify-case-execution.py).

Run: python3 scripts/tests/test_case_execution.py

The check these pin exists because the ledger test answers the wrong question.
`test/acceptance/e6b_case_ledger_test.dart` proves every case id is *wired* —
that some test carries that name. E6b-66 was wired, and carried `tags:
'pending'` all the way to release, so `sensors.sh` (`--exclude-tags pending`)
ran 68 of 69 cases while a builder, a planner and a QA pass each reported
69/69. Nothing in the harness could tell the difference between "wired" and
"ran".

These fixtures deliberately cover exclusion by four different mechanisms, not
just the one marker that caused E6b-66 — the whole point of observing the run
rather than reading the source is that the check never has to know the
mechanism. HARNESS.md's own warning applies here: green fixtures written from
the same mental model as the check share its blind spot, so the check is ALSO
replayed against the real trees at bf86498 (broken) and 43f0724 (fixed) — see
the escalation table entry.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.dirname(HERE)
sys.path.insert(0, SCRIPTS)

import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location(
    "verify_case_execution", os.path.join(SCRIPTS, "verify-case-execution.py"))
vce = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vce)


def report(events):
    """A `flutter test --reporter json` stream from (id, name, done) triples.

    `done` is None for a case that never finished, or a dict of the testDone
    fields that matter.
    """
    lines = ['{"protocolVersion":"0.1.1","type":"start"}']
    for tid, name, done in events:
        lines.append(
            '{"type":"testStart","test":{"id":%d,"name":%s,"metadata":'
            '{"skip":false,"tags":[]}}}' % (tid, _json(name)))
        if done is not None:
            fields = {"type": "testDone", "testID": tid, "result": "success",
                      "skipped": False, "hidden": False}
            fields.update(done)
            lines.append(_json_obj(fields))
    lines.append('{"type":"done","success":true}')
    return lines


def _json(s):
    import json
    return json.dumps(s)


def _json_obj(d):
    import json
    return json.dumps(d)


LEDGER_5COL = """
# Acceptance tests — E6b

| id | behavior | ticket | file | tags |
|---|---|---|---|---|
| E6b-1 | first thing | E6b-T1 | test/acceptance/E6b/a_test.dart | |
| E6b-2 | second thing | E6b-T2 | test/acceptance/E6b/a_test.dart | |
| E6b-3 | a database rule | E6b-T3 | supabase/migrations/x.sql | sql |
| E6b-4 | a phone-only thing | E6b-T4 | integration_test/x_test.dart | device |
| E6b-5 | a human checklist | qa-engineer | manual checklist | manual |
"""

# The real E6b table shape, trimmed: five columns, empty tags cell.
LEDGER_REAL = """
| id | behavior | ticket | file | tags |
|---|---|---|---|---|
| E6b-65 | a foreground while the prompt is up leaves it alone | E6b-T5 | test/acceptance/E6b/rollover_entry_test.dart | |
| E6b-66 | signed out, expired, unverified and onboarding run no check | E6b-T5 | test/acceptance/E6b/rollover_entry_test.dart | |
| E6b-67 | the prompt goes with the shell on sign-out | E6b-T5 | test/acceptance/E6b/rollover_entry_test.dart | |
"""


def check(name, got, want):
    ok = got == want
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok:
        print(f"         got  {got}\n         want {want}")
    return ok


def main():
    failures = []

    def assert_(name, got, want):
        if not check(name, got, want):
            failures.append(name)

    print("ledger parsing")
    rows = vce.ledger_rows(LEDGER_5COL, "E6b")
    assert_("every declared row is read, with its tag",
            rows, [("E6b-1", ""), ("E6b-2", ""), ("E6b-3", "sql"),
                   ("E6b-4", "device"), ("E6b-5", "manual")])
    assert_("another epic's rows are not picked up",
            vce.ledger_rows(LEDGER_5COL, "E6a"), [])
    assert_("the real E6b table shape parses (three rows, no tags)",
            vce.ledger_rows(LEDGER_REAL, "E6b"),
            [("E6b-65", ""), ("E6b-66", ""), ("E6b-67", "")])

    print("\nreport parsing")
    stream = report([
        (1, "loading /x/y_test.dart", {"hidden": True}),
        (2, "E6b-1 — first thing", {}),
        (3, "E6b-2 — second thing", {"result": "error"}),
    ])
    assert_("results are keyed by case id, hidden loading entries dropped",
            vce.parse_report(stream, "E6b"),
            {"E6b-1": {"result": "success", "skipped": False},
             "E6b-2": {"result": "error", "skipped": False}})
    assert_("a stream with no events for this epic reads as nothing executed",
            vce.parse_report(report([(2, "E6a-1 — other epic", {})]), "E6b"), {})
    # The shape the first cut of this check got wrong, taken verbatim from a
    # real `flutter test --reporter json` run of test/acceptance/E4b/.
    # `flutter test` prefixes every enclosing group name to the reported test
    # name, so a case nested in a group does NOT arrive with its id at
    # position 0. An anchored match saw zero E4b cases and every fixture here
    # still passed, because they were all written with un-grouped names —
    # HARNESS.md's exact warning, reproduced. Caught by replaying real epics.
    grouped = report([
        (48, "E4b sign-out — flush-then-clear, and the no-clear-on-failure "
             "guard E4b-28 — Cancel during checking → nothing cleared", {}),
        (51, "E4b indicator — the one quiet status line, four states "
             "E4b-32 — syncing renders the \"Syncing…\" whisper", {}),
    ])
    assert_("a case nested in a group is found (the leaf name is the suffix)",
            vce.parse_report(grouped, "E4b"),
            {"E4b-28": {"result": "success", "skipped": False},
             "E4b-32": {"result": "success", "skipped": False}})
    # And the converse: a group whose own name carries a case id must not let
    # the group's id shadow the leaf's.
    assert_("when both group and leaf name an id, the leaf wins",
            vce.parse_report(report([
                (1, "E6b-1 — group about the first case E6b-7 — the leaf", {})]),
                "E6b"),
            {"E6b-7": {"result": "success", "skipped": False}})

    assert_("non-JSON noise on stdout (pub output, warnings) is ignored",
            vce.parse_report(
                ["Resolving dependencies...", "", "not json at all"]
                + report([(2, "E6b-1 — first thing", {})]), "E6b"),
            {"E6b-1": {"result": "success", "skipped": False}})

    print("\nreconciliation — the four ways a case hides")
    rows = vce.ledger_rows(LEDGER_5COL, "E6b")

    # 1. Everything ran. The only shape that is allowed to pass.
    executed = vce.parse_report(report([
        (1, "E6b-1 — first thing", {}), (2, "E6b-2 — second thing", {})]), "E6b")
    assert_("all runnable cases executed and passed → clean",
            vce.reconcile(rows, executed),
            ([], [], [], ["E6b-3", "E6b-4", "E6b-5"]))

    # 2. The E6b-66 shape: excluded by tag, so it emits no events at all.
    executed = vce.parse_report(report([(1, "E6b-1 — first thing", {})]), "E6b")
    missing, skipped, failed, exempt = vce.reconcile(rows, executed)
    assert_("a case excluded by --exclude-tags (the E6b-66 shape) is missing",
            (missing, skipped, failed), (["E6b-2"], [], []))

    # 3. `skip:` — the case runs, reports, and proves nothing.
    executed = vce.parse_report(report([
        (1, "E6b-1 — first thing", {}),
        (2, "E6b-2 — second thing", {"skipped": True})]), "E6b")
    missing, skipped, failed, _ = vce.reconcile(rows, executed)
    assert_("a `skip:`ped case is reported as skipped, not as passing",
            (missing, skipped, failed), ([], ["E6b-2"], []))

    # 4. Never reached — a case inside a group or condition that never
    #    registers. Indistinguishable from (2) in the report, which is the
    #    point: the check never asks how, only whether.
    executed = vce.parse_report(report([]), "E6b")
    missing, _s, _f, _e = vce.reconcile(rows, executed)
    assert_("a case that never registers is missing too",
            missing, ["E6b-1", "E6b-2"])

    # 5. Ran and failed — reported separately so the printed count is honest.
    executed = vce.parse_report(report([
        (1, "E6b-1 — first thing", {}),
        (2, "E6b-2 — second thing", {"result": "failure"})]), "E6b")
    missing, skipped, failed, _ = vce.reconcile(rows, executed)
    assert_("a case that ran and failed is reported as failed",
            (missing, skipped, failed), ([], [], ["E6b-2"]))

    print("\nexemptions")
    # sql/device/manual cases have no execution sensor in `flutter test`, and
    # the ledger says so. They must not be demanded.
    executed = vce.parse_report(report([
        (1, "E6b-1 — first thing", {}), (2, "E6b-2 — second thing", {})]), "E6b")
    _m, _s, _f, exempt = vce.reconcile(rows, executed)
    assert_("sql, device and manual are the only exempt tags",
            exempt, ["E6b-3", "E6b-4", "E6b-5"])
    # The one that matters: `pending` is a tag, but it is NOT an exemption.
    # Treating it as one would rebuild the exact hole this check closes.
    pending_ledger = LEDGER_5COL.replace(
        "| E6b-2 | second thing | E6b-T2 | test/acceptance/E6b/a_test.dart | |",
        "| E6b-2 | second thing | E6b-T2 | test/acceptance/E6b/a_test.dart | pending |")
    prows = vce.ledger_rows(pending_ledger, "E6b")
    missing, _s, _f, _e = vce.reconcile(
        prows, vce.parse_report(report([(1, "E6b-1 — first thing", {})]), "E6b"))
    assert_("a case the LEDGER marks pending is still demanded at this gate",
            missing, ["E6b-2"])
    assert_("`pending` is not in the exemption set",
            "pending" in vce.NON_EXECUTABLE_TAGS, False)

    print()
    if failures:
        print(f"{len(failures)} failed:", *failures, sep="\n  ", file=sys.stderr)
        sys.exit(1)
    print("all case-execution fixtures pass")


if __name__ == "__main__":
    main()
