#!/usr/bin/env python3
# STACK ADAPTER — this file is written for a specific toolchain and is kept
# as a worked example. Rewrite the toolchain-specific parts for your stack;
# the structure (what it checks and why it fails closed) is the reusable part.
"""Prove that every acceptance case an epic declares actually RAN.

Why this exists (a real incident in the source project). `test/acceptance/<epic>_case_ledger_test.dart`
proves every declared case id is *wired* — some test somewhere carries that name.
Nothing proved the case was *executed* in the run being used as evidence. The two
are different questions, and the gap is exactly the width of one marker:

    testWidgets('E6b-66 — signed out, expired ... run no check', tags: 'pending',

`sensors.sh` runs `flutter test --exclude-tags pending`, so that case silently
dropped out of every run. The ledger test stayed green (the case was wired), the
suite stayed green (68 of 69 passed), and three separate reports claimed 69/69.
A builder, a planner and a QA pass all went by before a human read the file.

The fix is to stop inferring execution and start observing it: run the suite with
the machine reporter, collect the case ids that actually produced a result, and
reconcile that set against the ledger. This catches exclusion by ANY mechanism,
because it never looks for a mechanism:

  * `tags: 'pending'` (or any tag the run excludes) — the case emits no events;
  * `skip:` / `skip: 'reason'` — the case reports `skipped: true`;
  * an extra `--exclude-tags` on the command line — same as the first;
  * a case never reached (wrapped in a condition, an early `return`, a `group`
    that was never registered) — no events either.

Usage:
    python3 scripts/verify-case-execution.py E6b [--exclude-tags "pending"]

Exit 0 = every declared, runnable case executed and passed. Exit 1 = at least
one did not, named individually. Exit 0 with a note when there is nothing to
check (no ledger, no toolchain) — this is a gate, not a toolchain installer.

Wired into `advance-status.py` at the two epic transitions where a false green
is expensive: `-> qa` (before QA spends a run on a suite that is lying) and
`-> released` (the irreversible one, and the one E6b's three reports were
written for).
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

# STACK: the runner invocation (machine-readable reporter mode); file paths
# and exclusion flags are appended by run_suite() below the adapter marker.
RUNNER_CMD = os.environ.get(
    "HARNESS_CASE_RUNNER", "flutter test --reporter json").split()

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))

# The tags column in planning/tests/<epic>.md marks cases this run genuinely
# cannot exercise: `sql` has no execution sensor at all (builders hold no
# database credential), `device` runs in a device environment under integration_test/,
# `manual` is a human checklist. Everything else — INCLUDING `pending` — is a
# case this run is expected to execute. `pending` is deliberately not on this
# list: "written, not implemented yet" is a legitimate state mid-epic and an
# indefensible one at `qa`, which is the only place this check runs.
NON_EXECUTABLE_TAGS = frozenset({"sql", "manual", "device"})

# The sensors.sh exclusion set, mirrored so this check runs the same suite the
# evidence run does. If they ever diverge, this check is measuring a different
# world than the one the gate accepted.
DEFAULT_EXCLUDE_TAGS = "pending"


def ledger_rows(text, epic):
    """Every `| E6b-12 | … | tag |` row of the epic's acceptance index.

    Returns [(case_id, tag)] in document order. The tags cell is the last
    column and is usually empty. Deliberately tolerant of column count: the
    boards have varied between four and five columns across epics, and a
    parser that silently matched nothing would be the same failure this file
    exists to stop.
    """
    row = re.compile(
        r"^\|\s*(" + re.escape(epic) + r"-\d+)\s*\|(.*)$", re.M)
    out = []
    for m in row.finditer(text):
        cells = [c.strip() for c in m.group(2).split("|")]
        # Drop the empty cell after the trailing pipe, if the row has one.
        while cells and cells[-1] == "":
            cells.pop()
        tag = cells[-1].lower() if cells else ""
        # A tag cell is a short bare word; anything longer is a prose column
        # in a table with no tags column at all.
        if not re.fullmatch(r"[a-z-]*", tag):
            tag = ""
        out.append((m.group(1), tag))
    return out


# ============================================================================
# STACK ADAPTER SEAM — everything between these markers is toolchain-specific.
# The generic machinery (ledger_rows, reconcile, main's fail-closed verdict)
# never changes per stack. To adapt: make run_suite() invoke YOUR test runner
# in machine-readable mode, and parse_report() turn its output into the same
# {case_id: status} mapping ("done", "skipped", "failed"). The current pair is
# the worked example for one stack; the fixtures in
# scripts/tests/test_case_execution.py pin the mapping's contract.
# ============================================================================
def parse_report(stream, epic):
    """Case ids that produced a real result, from `flutter test --reporter json`.

    Returns {case_id: {"result": str, "skipped": bool}}. Loading/tearDown
    entries are `hidden` and carry no case id, so they fall out naturally.

    A case that was excluded by tag emits nothing at all — it is absent from
    this map, which is precisely the signal. A case that was `skip:`ped emits a
    `testDone` with `skipped: true`, which is a different signal with the same
    consequence, so both are reported.

    The reported name is NOT the string in the source: `flutter test` prefixes
    every enclosing `group(...)` name to it, so E4b's cases arrive as
    "E4b sign-out — flush-then-clear … E4b-32 — syncing renders …". An anchored
    match therefore sees nothing at all for a grouped epic — which this file's
    first cut did, and its own fixtures (written with un-grouped names) all
    passed. Found by replaying real epics, not by the fixtures. So: search
    anywhere in the name and take the LAST match, because the leaf test name is
    the suffix and a group name is the prefix.
    """
    name_re = re.compile(r"\b(" + re.escape(epic) + r"-\d+)\s+—")
    starts, results = {}, {}
    for line in stream:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "testStart":
            t = event.get("test") or {}
            starts[t.get("id")] = t.get("name") or ""
        elif event.get("type") == "testDone":
            if event.get("hidden"):
                continue
            found = name_re.findall(starts.get(event.get("testID"), ""))
            if not found:
                continue
            results[found[-1]] = {
                "result": event.get("result") or "unknown",
                "skipped": bool(event.get("skipped")),
            }
    return results


def reconcile(rows, executed):
    """Split the ledger against what the run actually did.

    Returns (missing, skipped, failed, exempt) — four lists of case ids.
    `missing` is the E6b-66 shape: declared, runnable, and the run never
    mentioned it.
    """
    missing, skipped, failed, exempt = [], [], [], []
    for case_id, tag in rows:
        if tag in NON_EXECUTABLE_TAGS:
            exempt.append(case_id)
            continue
        got = executed.get(case_id)
        if got is None:
            missing.append(case_id)
        elif got["skipped"]:
            skipped.append(case_id)
        elif got["result"] != "success":
            failed.append(case_id)
    return missing, skipped, failed, exempt


def claiming_files(epic, root):
    """Files under test/ whose test names claim one of this epic's cases.

    Found by reading the tree rather than trusting the ledger's `file` column:
    a case moved to another file without its row being updated is exactly the
    drift that hides work, and the run is the authority on where a name lives.
    """
    name_re = re.compile(r"'" + re.escape(epic) + r"-\d+\s+—")
    found = []
    for dirpath, _dirs, files in os.walk(os.path.join(root, "test")):
        for f in files:
            if not f.endswith("_test.dart"):
                continue
            path = os.path.join(dirpath, f)
            try:
                with open(path, encoding="utf-8") as fh:
                    if name_re.search(fh.read()):
                        found.append(os.path.relpath(path, root))
            except OSError:
                continue
    return sorted(found)


def run_suite(paths, exclude_tags, root):
    """Run the claiming files with the machine reporter; return its lines.

    The command's exit code is deliberately ignored: a red suite is already
    `sensors.sh`'s job to report, and this check still has something useful to
    say about a run that failed. What it cannot survive is a run that produced
    no events at all — that is reported as a hard failure by the caller.
    """
    cmd = [*RUNNER_CMD,
           "--exclude-tags", exclude_tags, *paths]
    print("running: " + " ".join(cmd[:6]) + f" ({len(paths)} file(s))")
    proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True,
                          timeout=3600)
    return proc.stdout.splitlines(), proc.stderr


# --- Python adapter (NapStop data pipeline, feature 01) ----------------------
# The pipeline's runner (Tools/data-pipeline/run_tests.py, E1a-T0) writes
# `--json <path>` as [{"id": "E1a-12", "outcome": "passed"}], outcomes
# passed|failed|error|skipped-pending|skipped. It is run WITHOUT
# --include-pending on purpose: at `qa` a case still marked @pending is exactly
# the leftover-marker shape this file exists to catch, so it must surface as
# skipped, never quietly execute and pass.
PY_RUNNER = os.path.join("Tools", "data-pipeline", "run_tests.py")


def case_key(case_id):
    """`E1a-07` and `E1a-7` are the same case: compare (epic, number)."""
    m = re.fullmatch(r"(.+)-0*(\d+)", case_id)
    return (m.group(1), int(m.group(2))) if m else (case_id, -1)


def python_claiming_files(epic, root):
    """Python files under test/acceptance/<epic>/ defining a `test_<epic>_<n>_` case."""
    d = os.path.join(root, "test", "acceptance", epic)
    name_re = re.compile(r"def\s+test_" + re.escape(epic) + r"_\d+_")
    found = []
    for dirpath, _dirs, files in os.walk(d):
        for f in files:
            if not f.endswith(".py"):
                continue
            path = os.path.join(dirpath, f)
            try:
                with open(path, encoding="utf-8") as fh:
                    if name_re.search(fh.read()):
                        found.append(os.path.relpath(path, root))
            except OSError:
                continue
    return sorted(found)


def run_python_suite(epic, root):
    """Run the pipeline suite with its JSON report; return {case_id: result}.

    Ids are normalised to the ledger's unpadded form via case_key, so the
    reconcile step compares like with like.
    """
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "cases.json")
        cmd = [sys.executable, PY_RUNNER, "--json", out]
        print("running: " + " ".join(cmd[:2]) + " --json <tmp>")
        proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True,
                              timeout=3600)
        try:
            with open(out, encoding="utf-8") as fh:
                rows = json.load(fh)
        except (OSError, ValueError):
            return {}, proc.stdout[-400:] + proc.stderr[-400:]
    results = {}
    for row in rows if isinstance(rows, list) else []:
        cid, outcome = str(row.get("id", "")), str(row.get("outcome", ""))
        epic_part, n = case_key(cid)
        if epic_part != epic or n < 0:
            continue
        results[f"{epic}-{n}"] = {
            "result": "success" if outcome == "passed" else outcome,
            "skipped": outcome.startswith("skipped"),
        }
    return results, proc.stderr[-800:]


# --- Swift adapter (NapStop app packages, from E1c) ---------------------------
# `swift test --xunit-output <f>.xml` writes the Swift Testing results to
# `<f>-swift-testing.xml`: one <testcase name="test_E1c_07_…()"> per case, with
# a <skipped> child when a trait (`.pending`) disabled it and a <failure> child
# when it failed. Run with NAPSTOP_RUN_PENDING unset, for the same reason the
# Python runner skips --include-pending: a leftover marker must surface.


def swift_claiming_files(epic, root):
    """Swift files under test/acceptance/<epic>/ defining a `test_<epic>_<n>_` case."""
    d = os.path.join(root, "test", "acceptance", epic)
    name_re = re.compile(r"func\s+test_" + re.escape(epic) + r"_\d+_")
    found = []
    for dirpath, _dirs, files in os.walk(d):
        for f in files:
            if f.endswith(".swift"):
                path = os.path.join(dirpath, f)
                with open(path, encoding="utf-8") as fh:
                    if name_re.search(fh.read()):
                        found.append(os.path.relpath(path, root))
    return sorted(found)


def parse_swift_xunit(xml_text, epic):
    """{case_id: result} from a Swift Testing xunit report."""
    import xml.etree.ElementTree as ET
    name_re = re.compile(r"test_" + re.escape(epic) + r"_0*(\d+)_")
    results = {}
    for case in ET.fromstring(xml_text).iter("testcase"):
        m = name_re.search(case.get("name", ""))
        if not m:
            continue
        skipped = case.find("skipped") is not None
        failed = case.find("failure") is not None or case.find("error") is not None
        results[f"{epic}-{int(m.group(1))}"] = {
            "result": "skipped" if skipped else ("failure" if failed else "success"),
            "skipped": skipped,
        }
    return results


def run_swift_suite(epic, root):
    """Run `swift test` with an xunit report; return ({case_id: result}, stderr)."""
    import tempfile
    env = {k: v for k, v in os.environ.items() if k != "NAPSTOP_RUN_PENDING"}
    with tempfile.TemporaryDirectory() as tmp:
        out = os.path.join(tmp, "results.xml")
        cmd = ["swift", "test", "--xunit-output", out]
        print("running: swift test --xunit-output <tmp>")
        proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True,
                              env=env, timeout=3600)
        try:
            with open(os.path.join(tmp, "results-swift-testing.xml"), encoding="utf-8") as fh:
                return parse_swift_xunit(fh.read(), epic), proc.stderr[-800:]
        except (OSError, ValueError):
            return {}, proc.stdout[-400:] + proc.stderr[-400:]


def acceptance_languages(epic, root):
    """Every adapter language with files in test/acceptance/<epic>/, in run order.

    A list, not one answer: an epic can carry both (E1d has Python data cases
    and Swift app cases). Picking one silently left the other's cases "never
    ran" — the right refusal, for the wrong reason.
    """
    d = os.path.join(root, "test", "acceptance", epic)
    exts = {os.path.splitext(f)[1] for _, _, fs in os.walk(d) for f in fs}
    return [lang for lang, ext in (("python", ".py"), ("swift", ".swift")) if ext in exts]


def run_language(lang, epic, rows):
    """Run one adapter; return ({case_id: result}, None) or (None, refusal)."""
    if lang == "swift":
        # Fail closed at every step: no package or no claiming file means the
        # cases cannot have run, and falling through would pass vacuously.
        if not os.path.isfile(os.path.join(ROOT, "Package.swift")):
            return None, "no Package.swift — the Swift cases cannot have run."
        if not swift_claiming_files(epic, ROOT):
            return None, (f"{len(rows)} case(s) declared for {epic} and no Swift "
                          f"file under test/acceptance/{epic}/ defines any of them.")
        executed, stderr = run_swift_suite(epic, ROOT)
    else:
        if not os.path.isfile(os.path.join(ROOT, PY_RUNNER)):
            return None, (f"{PY_RUNNER} is missing — the pipeline's test runner "
                          "(E1a-T0) must exist before cases can be proven to run.")
        if not python_claiming_files(epic, ROOT):
            return None, (f"{len(rows)} case(s) declared for {epic} and no Python "
                          f"file under test/acceptance/{epic}/ defines any of them.")
        executed, stderr = run_python_suite(epic, ROOT)
    if not executed:
        return None, ("the run produced no results for any "
                      f"{epic} case — the suite did not start. Last output:\n{stderr}")
    return executed, None


# ======================== END STACK ADAPTER SEAM ============================


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("epic")
    ap.add_argument("--exclude-tags", default=DEFAULT_EXCLUDE_TAGS)
    args = ap.parse_args()
    epic = args.epic

    ledger = os.path.join(ROOT, "planning", "tests", f"{epic}.md")
    if not os.path.isfile(ledger):
        print(f"CASE EXECUTION: no planning/tests/{epic}.md — nothing to check")
        return 0
    with open(ledger, encoding="utf-8") as f:
        text = f.read()
    rows = ledger_rows(text, epic)
    if not rows:
        # Fail closed on ambiguity. A ledger with tables in it but no row this
        # parser recognises means the check measured nothing while reporting
        # success — the same false green it exists to stop, one level up. (E1
        # is the known case: its cases are lettered A1/G10/L4, not E1-<n>. It
        # is released, and `released` is terminal, so it never reaches here.)
        if re.search(r"^\|.*\|\s*$", text, re.M):
            print(f"CASE EXECUTION: planning/tests/{epic}.md has tables but no "
                  f"row matching `| {epic}-<n> | … |`. This check cannot tell "
                  "an epic with no cases from one whose ledger it cannot read, "
                  "so it refuses rather than reporting a green it did not "
                  "measure. Give the ledger the standard row shape, or say "
                  "here why this epic has none.", file=sys.stderr)
            return 1
        print(f"CASE EXECUTION: planning/tests/{epic}.md declares no case rows "
              "— nothing to check")
        return 0

    # Normalise the ledger's ids too, so a padded `E1a-07` row matches.
    rows = [(f"{epic}-{case_key(cid)[1]}" if case_key(cid)[1] >= 0 else cid, tag)
            for cid, tag in rows]

    langs = acceptance_languages(epic, ROOT)
    if langs and "HARNESS_CASE_RUNNER" not in os.environ:
        executed = {}
        for lang in langs:
            got, refusal = run_language(lang, epic, rows)
            if refusal:
                print(f"CASE EXECUTION: {refusal}", file=sys.stderr)
                return 1
            executed.update(got)
        return verdict(epic, rows, executed)

    if not shutil.which(RUNNER_CMD[0]):
        print(f"CASE EXECUTION: no {RUNNER_CMD[0]} toolchain — check skipped "
              "(pre-foundation tree)")
        return 0

    paths = claiming_files(epic, ROOT)
    if not paths:
        print(f"CASE EXECUTION: {len(rows)} case(s) declared for {epic} and NO "
              "test file under test/ claims any of them.", file=sys.stderr)
        return 1

    lines, stderr = run_suite(paths, args.exclude_tags, ROOT)
    executed = parse_report(lines, epic)
    if not executed:
        print("CASE EXECUTION: the run produced no results for any "
              f"{epic} case — the suite did not start. Last stderr:\n"
              f"{stderr[-800:]}", file=sys.stderr)
        return 1

    return verdict(epic, rows, executed)


def verdict(epic, rows, executed):
    """Reconcile and report; 0 only when every runnable case ran and passed."""
    missing, skipped, failed, exempt = reconcile(rows, executed)
    ran = len(rows) - len(exempt) - len(missing) - len(skipped)
    print(f"CASE EXECUTION {epic}: {ran}/{len(rows) - len(exempt)} runnable "
          f"case(s) executed ({len(exempt)} exempt by tag, {len(rows)} declared)")

    if not (missing or skipped or failed):
        return 0

    if missing:
        print(f"\nCASE EXECUTION: {len(missing)} case(s) declared in "
              f"planning/tests/{epic}.md never ran:\n  "
              + ", ".join(missing), file=sys.stderr)
        print(
            "  A case that does not run proves nothing, and a suite reporting "
            "\"all green\" while excluding it is worse than a red one — it "
            "manufactures confidence. This is the E6b-66 shape: a `tags: "
            "'pending'` marker left behind after the case was implemented, so "
            "every run was 68 of 69 while every report said 69/69.\n"
            "  Look for, in this order: a leftover `tags: 'pending'` on the "
            "case; a `skip:` argument; the case sitting inside a group or "
            "condition that never registers it; the name drifting out of the "
            "`'<id> — …'` shape the ledger matches on.", file=sys.stderr)
    if skipped:
        print(f"\nCASE EXECUTION: {len(skipped)} case(s) ran as skipped:\n  "
              + ", ".join(skipped)
              + "\n  A skipped case is an unproven promise. Remove the `skip:` "
                "or remove the case.", file=sys.stderr)
    if failed:
        print(f"\nCASE EXECUTION: {len(failed)} case(s) executed and did not "
              "pass:\n  " + ", ".join(failed)
              + "\n  (sensors.sh reports this too — repeated here so the "
                "count in this report is honest.)", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
