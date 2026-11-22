#!/usr/bin/env python3
"""guard_commit_scope.py — an acceptance case may not be edited unrecorded.

The failure these fixtures pin: across E3b, four separate commits altered the
reviewer's acceptance cases. Two named a ruling (R9 at T1, R10 at T6) and two
did not (T3's `5685373`, T5's `bb1d500`). Every one of the four was a
legitimate arrangement repair and not one changed an assertion — but only the
recorded pair could be audited afterwards, and R10 was audited, at the epic
boundary, precisely because it was written down (qa-engineer, once).

So what is enforced here is *visibility*, not correctness. A hook cannot tell a
sound arrangement repair from a quietly lowered bar; a human can, but only if
the call was named. The refusals matter more than the passes: a guard that
waves through an unrecorded edit is worse than none, because it implies a check
that is not happening.

Run: python3 scripts/tests/test_acceptance_ruling.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
HOOK = os.path.join(REPO, "scripts", "hooks", "guard_commit_scope.py")


def git(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)


def build_repo(tmp, staged=(), added=()):
    """A repo on a feature branch with `staged` paths modified and staged.

    `staged` paths already exist in history and are CHANGED — an edit, which is
    what almost every fixture here is about. `added` paths are brand new.

    The distinction was missing until once and it mattered: every "an
    unrecorded acceptance edit is refused" fixture actually staged a freshly
    *created* file, so none of them exercised an edit at all. That went
    unnoticed because the guard treated the two identically — and when a real
    allowance for authoring new cases was added (the reviewer's own Gate-2
    landing commit was being denied), the fixtures turned red and revealed that
    they had never tested what their names claimed. Same family of mistake as
    the guard's original blind spot: the fixture was written from the same
    mental model as the code.
    """
    os.makedirs(os.path.join(tmp, "planning", "boards"), exist_ok=True)
    with open(os.path.join(tmp, "planning", "boards", "09-fixture.md"), "w") as f:
        f.write("### E9 — Fixture\n")
    for path in staged:
        full = os.path.join(tmp, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write("// fixture — the committed baseline\n")

    git("init", "-q", cwd=tmp)
    git("config", "user.email", "t@example.com", cwd=tmp)
    git("config", "user.name", "T", cwd=tmp)
    git("add", "-A", cwd=tmp)
    git("commit", "-qm", "base", cwd=tmp)
    git("checkout", "-q", "-b", "feature/09-fixture", cwd=tmp)

    for path in staged:
        full = os.path.join(tmp, path)
        with open(full, "w") as f:
            f.write("// fixture — changed by this commit\n")
        git("add", "--", path, cwd=tmp)
    for path in added:
        full = os.path.join(tmp, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write("// fixture — a brand new file\n")
        git("add", "--", path, cwd=tmp)


def run_hook(tmp, command):
    payload = {"tool_name": "Bash", "tool_input": {"command": command}}
    env = dict(os.environ, CLAUDE_PROJECT_DIR=tmp)
    p = subprocess.run(
        [sys.executable, HOOK], input=json.dumps(payload),
        capture_output=True, text=True, env=env, cwd=tmp, timeout=30,
    )
    return p.returncode, p.stdout + p.stderr


results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    if not ok and detail:
        print(f"        {detail[:400]}")


print("acceptance-ruling fixtures\n")

ACC = "test/acceptance/E9/journeys_test.dart"

# 1. THE case: a builder edits the bar and says nothing about it.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=[ACC])
    code, out = run_hook(tmp, f'git commit -m "✨ feat(E9-T3): make the sheet save"')
    check("an unrecorded acceptance edit is refused", code == 2, out)
    check("it names the file it is objecting to", ACC in out, out)
    check("it says how to proceed legitimately", "Record a ruling" in out, out)
    check("and forbids the thing that actually matters",
          "assertion" in out and "make your own work pass" in out, out)

# 1b. The shape the real ones wore. An acceptance edit is normally scoped to
#     the CASE, not the ticket — "(E3b-43)" — which the branch-scope rule's
#     stricter pattern does not match. A first cut of this guard checked the
#     ticket shape only and would have sailed straight past every commit it
#     exists to catch. Pinned so that cannot come back.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=[ACC])
    code, out = run_hook(
        tmp, 'git commit -m "🧪 test(E9-43): pump a frame so the button works"')
    check("a CASE-scoped edit is refused, not just a ticket-scoped one",
          code == 2, out)

# 1c. Turning a case ON is a builder's normal work, not moving the bar.
#     `tags: 'pending'` means "written, not implemented yet"; deleting it as
#     the behaviour lands makes the suite stricter. Blocking that would fire
#     several times per epic on routine progress, and a guard that cries wolf
#     gets switched off — the lesson this repo has already paid for twice.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    full = os.path.join(tmp, ACC)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as f:
        f.write("testWidgets('a case', (t) async {},\n  tags: 'pending',\n);\n")
    git("add", "-A", cwd=tmp)
    git("commit", "-qm", "base case", cwd=tmp)
    with open(full, "w") as f:
        f.write("testWidgets('a case', (t) async {},\n);\n")
    git("add", "--", ACC, cwd=tmp)
    code, out = run_hook(tmp, 'git commit -m "✨ feat(E9-T3): implement it"')
    check("removing only a pending marker is allowed", code == 0, out)

# 1d. But a weakened assertion smuggled in alongside a pending removal is
#     exactly the shape that has to be caught. Observed for real on
#     once: a dead E2b-T2 builder removed pending markers AND relaxed a
#     visibility check to skipOffstage: false so its screen would match while
#     off screen.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    full = os.path.join(tmp, ACC)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as f:
        f.write("expect(find.byKey(k), findsOneWidget);\n  tags: 'pending',\n")
    git("add", "-A", cwd=tmp)
    git("commit", "-qm", "base case", cwd=tmp)
    with open(full, "w") as f:
        f.write("expect(find.byKey(k, skipOffstage: false), findsOneWidget);\n")
    git("add", "--", ACC, cwd=tmp)
    code, out = run_hook(tmp, 'git commit -m "✨ feat(E9-T2): make it pass"')
    check("a weakened assertion beside a pending removal is still refused",
          code == 2, out)

# 2. Naming a ruling is the sanctioned path through.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=[ACC])
    code, out = run_hook(
        tmp, 'git commit -m "🧪 test(E9-43): pump a frame — ruling R11"')
    check("a named ruling is allowed through", code == 0, out)

# 3. T0 owns these files; it must not need a ruling to land them.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=[ACC])
    code, out = run_hook(
        tmp, 'git commit -m "🧪 test(E9-T0): land acceptance skeletons"')
    check("T0 may author the cases without a ruling", code == 0, out)

# 4. The common case must stay silent, or the guard gets disabled.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=["lib/ui/sheets/edit_task_sheet.dart"])
    code, out = run_hook(tmp, 'git commit -m "✨ feat(E9-T3): the edit sheet"')
    check("a commit touching no acceptance case is unaffected", code == 0, out)

# 5. Ordinary tests are the builder's own; only the reviewer's bar is fenced.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=["test/ui/sheets/edit_task_sheet_test.dart"])
    code, out = run_hook(tmp, 'git commit -m "✨ feat(E9-T3): the edit sheet"')
    check("a builder's own widget test is not fenced", code == 0, out)

# 6. A mixed commit still trips it — hiding the edit among real work is
#    exactly the shape that went unnoticed twice in E3b.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=["lib/ui/sheets/edit_task_sheet.dart", ACC])
    code, out = run_hook(tmp, 'git commit -m "✨ feat(E9-T5): delete and undo"')
    check("an acceptance edit buried in a feature commit is still refused",
          code == 2, out)

# 7. It must fire in a worktree too: a builder edits its cases there, long
#    before anything merges. (The branch-scope rule deliberately skips
#    worktrees; this one must not inherit that exemption.)
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=[ACC])
    git("checkout", "-q", "-b", "worktree-agent-abc123", cwd=tmp)
    code, out = run_hook(tmp, 'git commit -m "✨ feat(E9-T5): delete and undo"')
    check("it fires in a builder worktree, not only on feature branches",
          code == 2, out)

# 8. Unscoped commits (harness, docs, owner) are out of the pipeline's remit.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=[ACC])
    code, out = run_hook(tmp, 'git commit -m "🔧 chore(harness): tidy fixtures"')
    check("an unscoped commit is left alone, as with branch scope", code == 0, out)

# 10. A ruling label is a record, not a key (added once). A ruling
#     commit that calls itself the routine unpending is making a mechanical
#     claim, so the claim is checked: the diff must be pending-marker removals
#     and nothing else. First, the honest case passes.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    full = os.path.join(tmp, ACC)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as f:
        f.write("testWidgets('a case', (t) async {},\n  tags: 'pending',\n);\n")
    git("add", "-A", cwd=tmp)
    git("commit", "-qm", "base case", cwd=tmp)
    with open(full, "w") as f:
        f.write("testWidgets('a case', (t) async {},\n);\n")
    git("add", "--", ACC, cwd=tmp)
    code, out = run_hook(
        tmp, 'git commit -m "🧪 test(E9-24): unpend the restore case — ruling R12"')
    check("a ruling whose unpending claim is true is allowed", code == 0, out)

# 10a. The Python suites' marker is a standalone `@pending` decorator line.
#      The exemption first knew only the Dart `tags:` shapes, so E1b-T7's
#      routine unpending of 13 cases was refused and needed a ruling.
PY_ACC = "test/acceptance/E9/test_E9_cases.py"
PY_BASE = "    @pending\n    def test_E9_01_x(self):\n        self.assertEqual(f(), 1)\n"
for new_body, want, name in (
    ("    def test_E9_01_x(self):\n        self.assertEqual(f(), 1)\n", 0,
     "removing only a python @pending line is allowed"),
    ("    def test_E9_01_x(self):\n        self.assertEqual(f(), 2)\n", 2,
     "a python @pending removal hiding an assertion change is refused"),
):
    with tempfile.TemporaryDirectory() as tmp:
        build_repo(tmp)
        full = os.path.join(tmp, PY_ACC)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write(PY_BASE)
        git("add", "-A", cwd=tmp)
        git("commit", "-qm", "base case", cwd=tmp)
        with open(full, "w") as f:
            f.write(new_body)
        git("add", "--", PY_ACC, cwd=tmp)
        code, out = run_hook(
            tmp, 'git commit -m "✨ feat(E9-T3): implement the python case"')
        check(name, code == want, out)

# 10a-swift. The Swift suites' marker is a `.pending` trait inside `@Test(…)`.
SW_ACC = "test/acceptance/E9/E9Tests.swift"
SW_BASE = ('    @Test("E9-01 — a case", .pending)\n    func test_E9_01_x() {\n'
           '        #expect(f() == 1)\n    }\n    @Test(.pending) func test_E9_02_y() {}\n')
for new_body, want, name in (
    ('    @Test("E9-01 — a case")\n    func test_E9_01_x() {\n'
     '        #expect(f() == 1)\n    }\n    @Test func test_E9_02_y() {}\n', 0,
     "removing only swift .pending traits is allowed"),
    ('    @Test("E9-01 — a case")\n    func test_E9_01_x() {\n'
     '        #expect(f() == 2)\n    }\n    @Test(.pending) func test_E9_02_y() {}\n', 2,
     "a swift .pending removal hiding an assertion change is refused"),
):
    with tempfile.TemporaryDirectory() as tmp:
        build_repo(tmp)
        full = os.path.join(tmp, SW_ACC)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write(SW_BASE)
        git("add", "-A", cwd=tmp)
        git("commit", "-qm", "base case", cwd=tmp)
        with open(full, "w") as f:
            f.write(new_body)
        git("add", "--", SW_ACC, cwd=tmp)
        code, out = run_hook(
            tmp, 'git commit -m "✨ feat(E9-T3): implement the swift case"')
        check(name, code == want, out)

# 10a-swift-wrapped. `swift format` wraps a long title, leaving the marker on a
#      line of its own — E1c-T1 hit it on 12 of 30 cases. The line-pairing rule
#      cannot see `",` + `.pending)` -> `")`, so Swift files are compared
#      character by character: deletions only, each exactly a marker.
SW_WRAPPED = ('    @Test(\n        "E9-01 — a long title that the formatter had to wrap",\n'
              '        .pending)\n    func test_E9_01_x() {\n        #expect(f() == 1)\n    }\n')
for new_body, want, name in (
    ('    @Test(\n        "E9-01 — a long title that the formatter had to wrap")\n'
     '    func test_E9_01_x() {\n        #expect(f() == 1)\n    }\n', 0,
     "removing a swift .pending the formatter put on its own line is allowed"),
    ('    @Test(\n        "E9-01 — a long title that the formatter had to wrap")\n'
     '    func test_E9_01_x() {\n    }\n', 2,
     "a wrapped .pending removal that also deletes an assertion is refused"),
    (SW_WRAPPED.replace("func test_E9_01_x() {", "func test_E9_01_x() {\n        return"), 2,
     "an insertion into a swift acceptance file is refused"),
    # E1c-15/29: with the marker gone the title line is too long, so the
    # formatter drops the trailing comma and puts `)` on its own line.
    ('    @Test(\n        "E9-01 — a long title that the formatter had to wrap"\n    )\n'
     '    func test_E9_01_x() {\n        #expect(f() == 1)\n    }\n', 0,
     "an unpending the formatter re-wrapped (comma gone, paren moved) is allowed"),
    ('    @Test(\n        "E9-01 — a long title that the formatter had to wrap"\n    )\n'
     '    func test_E9_01_x() {\n        #expect(f() == 1 )\n    }\n', 2,
     "a re-wrap that also changes code on the same line is refused"),
):
    with tempfile.TemporaryDirectory() as tmp:
        build_repo(tmp)
        full = os.path.join(tmp, SW_ACC)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write(SW_WRAPPED)
        git("add", "-A", cwd=tmp)
        git("commit", "-qm", "base case", cwd=tmp)
        with open(full, "w") as f:
            f.write(new_body)
        git("add", "--", SW_ACC, cwd=tmp)
        code, out = run_hook(
            tmp, 'git commit -m "✨ feat(E9-T3): implement the swift case"')
        check(name, code == want, out)

# 10a-swift-swap. Switching one case on while parking another keeps the text
#      identical once markers are erased — so the parked set must shrink.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    full = os.path.join(tmp, SW_ACC)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as f:
        f.write('    @Test(.pending) func test_E9_01_x() {}\n    @Test func test_E9_02_y() {}\n')
    git("add", "-A", cwd=tmp)
    git("commit", "-qm", "base case", cwd=tmp)
    with open(full, "w") as f:
        f.write('    @Test func test_E9_01_x() {}\n    @Test(.pending) func test_E9_02_y() {}\n')
    git("add", "--", SW_ACC, cwd=tmp)
    code, out = run_hook(tmp, 'git commit -m "✨ feat(E9-T3): implement the swift case"')
    check("switching one swift case on while parking another is refused", code == 2, out)

# 10b. The inline marker shape — `, tags: 'pending'` inside a longer line —
#      is the same routine act, and must pass whether or not a ruling is
#      named. (The first cut of the pending exemption only knew the
#      standalone-line shape, so honest inline unpending needed a ruling
#      label just to get through — which is how labels get devalued.)
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    full = os.path.join(tmp, ACC)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as f:
        f.write("testWidgets('a case', (t) async {}, tags: 'pending');\n")
    git("add", "-A", cwd=tmp)
    git("commit", "-qm", "base case", cwd=tmp)
    with open(full, "w") as f:
        f.write("testWidgets('a case', (t) async {});\n")
    git("add", "--", ACC, cwd=tmp)
    code, out = run_hook(tmp, 'git commit -m "✨ feat(E9-T3): implement it"')
    check("an inline pending removal is routine work, no ruling needed",
          code == 0, out)

# 10c. THE case the verification exists for: an "unpending" ruling that also
#      rewrites an assertion. The label used to admit any diff; now the diff
#      is held to the claim and the builder told to split the commit.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    full = os.path.join(tmp, ACC)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as f:
        f.write("expect(find.byKey(k), findsOneWidget);\n  tags: 'pending',\n")
    git("add", "-A", cwd=tmp)
    git("commit", "-qm", "base case", cwd=tmp)
    with open(full, "w") as f:
        f.write("expect(find.byKey(k, skipOffstage: false), findsOneWidget);\n")
    git("add", "--", ACC, cwd=tmp)
    code, out = run_hook(
        tmp, 'git commit -m "🧪 test(E9-24): unpend the case — ruling R12"')
    check("an unpending ruling hiding an assertion change is refused",
          code == 2, out)
    check("and the refusal says to split the commit", "Split the commit" in out, out)

# 10d. A ruling that does NOT claim to be an unpending keeps the path it
#      always had — rulings legitimately change cases (R9's sentinel, R10's
#      pumped frame), and a human audits those, not this hook.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    full = os.path.join(tmp, ACC)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as f:
        f.write("expect(find.byKey(k), findsOneWidget);\n")
    git("add", "-A", cwd=tmp)
    git("commit", "-qm", "base case", cwd=tmp)
    with open(full, "w") as f:
        f.write("await tester.pump();\nexpect(find.byKey(k), findsOneWidget);\n")
    git("add", "--", ACC, cwd=tmp)
    code, out = run_hook(
        tmp, 'git commit -m "🧪 test(E9-43): pump a frame first — ruling R13"')
    check("a ruling that changes a case, and says so, still passes",
          code == 0, out)

# 9. A guard with a bug must never wedge all committing.
with tempfile.TemporaryDirectory() as tmp:
    code, out = run_hook(tmp, 'git commit -m "✨ feat(E9-T3): in a non-repo"')
    check("a broken environment fails open rather than blocking", code == 0, out)

# --- once, ruling R11: the guard did not fire on a real commit. --------
#
# E6b-T4's `5855d684` ("🐛 fix(E6b-T4): drop the timing sleep and the second
# tally of ticks") staged three new assertions into
# test/acceptance/E6b/rollover_controller_test.dart with no ruling named, and
# was allowed. The rule was correct; it was reading the wrong text. It searched
# the *Bash command string* for the scope and the ruling label, so a message
# passed with `-F <file>` was invisible: no scope found, return on line one,
# nothing under test/acceptance/ ever examined. Replaying every one of this
# repo's 160 acceptance-touching commits: 52 denied with the message inline, 7
# with it in a file — same commits, same diffs.

# 11. THE R11 case, in the shape it actually wore: message in a file.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=[ACC])
    msg_path = os.path.join(tmp, "COMMIT_MSG")
    with open(msg_path, "w") as f:
        f.write("🐛 fix(E9-T4): drop the timing sleep and the second tally\n\n"
                "- test/acceptance/E9/journeys_test.dart — E9-38 settles the "
                "stream like every other case\n")
    code, out = run_hook(tmp, "git commit -F COMMIT_MSG")
    check("an acceptance edit whose message is in a -F file is refused",
          code == 2, out)

# 11b. And the same message inline still refuses, so the two paths agree.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=[ACC])
    code, out = run_hook(
        tmp, 'git commit -m "🐛 fix(E9-T4): drop the timing sleep"')
    check("the -m and -F paths reach the same verdict", code == 2, out)

# 11c. A ruling in a -F message is honoured, exactly as an inline one is —
#      closing the hole must not turn a recorded call into a refusal.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=[ACC])
    msg_path = os.path.join(tmp, "COMMIT_MSG")
    with open(msg_path, "w") as f:
        f.write("🧪 test(E9-43): pump a frame first — ruling R13\n")
    code, out = run_hook(tmp, "git commit -F COMMIT_MSG")
    check("a ruling recorded in a -F message is still honoured", code == 0, out)

# 11d. A message that does not exist yet (bare `git commit` opens an editor)
#      cannot be checked, so it is refused. Fail closed: the whole rule is
#      that a human sees the edit, and a message nobody can read is not that.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=[ACC])
    code, out = run_hook(tmp, "git commit")
    check("an unreadable commit message denies rather than guesses",
          code == 2, out)
    check("and it says why the message could not be read",
          "not visible to this check" in out, out)

# 11e. `--amend --no-edit` reuses HEAD's message, so it can be resolved.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp)
    full = os.path.join(tmp, ACC)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "w") as f:
        f.write("expect(find.byKey(k), findsOneWidget);\n")
    git("add", "-A", cwd=tmp)
    git("commit", "-qm", "🐛 fix(E9-T4): tighten the sheet", cwd=tmp)
    with open(full, "w") as f:
        f.write("expect(find.byKey(k, skipOffstage: false), findsOneWidget);\n")
    git("add", "--", ACC, cwd=tmp)
    code, out = run_hook(tmp, "git commit --amend --no-edit")
    check("an amend resolves its message from HEAD and is judged on it",
          code == 2, out)

# 12. Landing NEW cases is authoring the bar, not moving it — there is no
#     previous version to weaken. The reviewer's own Gate-2 commit
#     (E6b's `b16c4c5b`, "acceptance bar — 69 cases across six files") was
#     denied by the strict reading and had only ever landed through the -F
#     hole, so closing that hole without this allowance would block the one
#     agent the rule exists to protect.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, added=[ACC, "test/acceptance/E9/sheet_test.dart"])
    code, out = run_hook(
        tmp, 'git commit -m "🧪 test(E9): acceptance bar — 24 cases"')
    check("landing brand-new acceptance files needs no ruling", code == 0, out)

# 12b. But adding a file while changing an existing one is not authoring.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=[ACC], added=["test/acceptance/E9/sheet_test.dart"])
    code, out = run_hook(
        tmp, 'git commit -m "🧪 test(E9-T4): add a case and fix another"')
    check("adding one case while editing another is still refused",
          code == 2, out)

# 13. The bracket-free scope form. Every E1-era pipeline commit wore it
#     ("E1-T12: wire the session gate"), and it used to buy a total exemption
#     purely by not matching a pattern that required brackets.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=[ACC])
    code, out = run_hook(tmp, 'git commit -m "E9-T4: wire the session gate"')
    check("a bracket-free ticket scope is checked, not waved through",
          code == 2, out)

# 13b. …and T0 keeps its allowance in that form, on merit rather than by
#      accident of punctuation.
with tempfile.TemporaryDirectory() as tmp:
    build_repo(tmp, staged=[ACC])
    code, out = run_hook(tmp, 'git commit -m "E9-T0: wire the cases red"')
    check("bracket-free T0 keeps its authoring allowance", code == 0, out)

# --- once, R11's second and larger root cause ---------------------------
#
# Fixture 7 above proves the rule fires on a worktree-shaped BRANCH NAME. That
# is not the same claim as firing inside a worktree CHECKOUT, and the second
# claim was false: the hook resolved its repository from CLAUDE_PROJECT_DIR,
# which points at the project root, while a builder dispatched with
# `isolation: "worktree"` runs somewhere else. `git diff --cached` was asked
# about the wrong tree, saw nothing staged, and returned — so every builder
# commit, in the exact place builders edit the bar, was unguarded. Reported by
# the planner once, confirmed the same day, still open when E6b-T4's
# `5855d684` went through it.

def _worktree_case(payload_cwd):
    """Stage an acceptance edit in a real worktree; return the hook's verdict."""
    tmp = tempfile.mkdtemp(prefix="acc_wt_")
    try:
        main = os.path.join(tmp, "main")
        os.makedirs(main)
        build_repo(main, staged=[ACC])
        git("commit", "-qm", "🧪 test(E9-T0): land the cases", cwd=main)
        wt = os.path.join(tmp, "worktree-agent-abc123")
        git("worktree", "add", "--detach", wt, "HEAD", cwd=main)
        full = os.path.join(wt, ACC)
        with open(full, "a") as f:
            f.write("// a builder edits the bar\n")
        git("add", "-A", cwd=wt)
        payload = {"tool_name": "Bash",
                   "tool_input": {"command":
                                  'git commit -m "🐛 fix(E9-T4): tweak"'}}
        if payload_cwd:
            payload["cwd"] = wt
        env = dict(os.environ, CLAUDE_PROJECT_DIR=main)
        p = subprocess.run([sys.executable, HOOK], input=json.dumps(payload),
                           capture_output=True, text=True, env=env, cwd=wt,
                           timeout=30)
        return p.returncode, p.stdout + p.stderr
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# 14. THE bypass: the command runs in the worktree, CLAUDE_PROJECT_DIR names
#     the project root, and the staged edit lives in the worktree.
code, out = _worktree_case(payload_cwd=True)
check("an acceptance edit staged inside a builder worktree is refused",
      code == 2, out)

# 14b. And without the payload's cwd (an older client, or a direct call) the
#      hook still finds the worktree from its own working directory rather
#      than reporting on the project root.
code, out = _worktree_case(payload_cwd=False)
check("the worktree is found from cwd even with no cwd in the payload",
      code == 2, out)

failed = [n for n, ok in results if not ok]
print()
if failed:
    print(f"{len(failed)} fixture(s) failed: {', '.join(failed)}")
    sys.exit(1)
print(f"all {len(results)} acceptance-ruling fixtures pass")
