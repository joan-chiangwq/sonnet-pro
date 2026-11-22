#!/usr/bin/env python3
"""A stop of record stops things, and a decision is committed when it is made.

Why these exist. Once an orchestrator ordered E3a stopped after a
device check failed, and the epic was released anyway. Three separate links
failed, and each of the three fixtures below pins the fix for one of them:

1. The planner fenced the epic in files it never committed. The next agent read
   the committed record, found no fence, and treated the working tree as stale
   churn — so it restored what git said and carried on. Fix: advance-status.py
   commits its own state files in the same breath as writing them.
2. The stop was a *message* aimed at an agent that had already been dispatched,
   and `TaskStop` was refused on ownership. Nothing about a message makes it
   arrive. Fix: a hold in the ledger that advance-status.py will not cross,
   whoever is running and however far along they are.
3. The qa-engineer's instructions were written before the device check failed,
   so its picture of the world was correct at launch and wrong at the verdict.
   Fix: `qa -> released` re-reads the holds at the moment it is asked, and looks
   at the epic's tickets too — release is the one move with no way back.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "advance-status.py")
HOOK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "hooks", "gate_dispatch.py")

BOARD = """# Board — fixture

### E9 — Fixture epic   [source: planning/prds/99-fixture.md]
Goal: fixture   Status: qa
Tests: planning/tests/E9.md

- [ ] E9-T1 fixture ticket — agent: backend — model: sonnet (fixture) — deps: [] — status: building
      Spec: fixture.
"""


def git(root, *args):
    return subprocess.run(["git", "-C", root, "-c", "user.email=t@t",
                           "-c", "user.name=t", *args],
                          capture_output=True, text=True)


class HoldsAndStateCommits(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="holds_fixture_")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self._write("planning/boards/99-fixture.md", BOARD)
        self._write("planning/tests/E9.md", "# E9 tests\n")
        os.makedirs(os.path.join(self.root, "planning", ".state"), exist_ok=True)
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "fixture")

    def _write(self, rel, content):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)

    def run_status(self, *args):
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.root)
        p = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True,
                           text=True, env=env, cwd=self.root, timeout=60)
        return p.returncode, p.stdout + p.stderr

    def run_hook(self, prompt, subagent):
        payload = json.dumps({"tool_name": "Agent",
                              "tool_input": {"subagent_type": subagent,
                                             "prompt": prompt}})
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.root)
        p = subprocess.run([sys.executable, HOOK], input=payload,
                           capture_output=True, text=True, env=env, timeout=30)
        return p.returncode, p.stderr

    def status_of(self, ticket_or_epic):
        with open(os.path.join(self.root, "planning/boards/99-fixture.md"),
                  encoding="utf-8") as f:
            return f.read()

    # --- 1. a decision is committed when it is made --------------------------

    def test_hold_is_committed_not_merely_written(self):
        # The exact failure: a fence that existed only in the working tree.
        code, out = self.run_status("hold", "E9", "device check failed")
        self.assertEqual(code, 0, out)
        dirty = git(self.root, "status", "--porcelain",
                    "--", "planning/.state/holds.json").stdout
        self.assertEqual(dirty.strip(), "",
                         "holds.json must be committed, not left dirty")
        show = git(self.root, "show", "HEAD:planning/.state/holds.json").stdout
        self.assertIn("device check failed", show,
                      "the reason must be readable from the committed record")

    def test_transition_commits_the_board_too(self):
        code, out = self.run_status("E9-T1", "planned")
        self.assertEqual(code, 0, out)
        dirty = git(self.root, "status", "--porcelain", "--",
                    "planning/boards/99-fixture.md").stdout
        self.assertEqual(dirty.strip(), "", f"board left uncommitted: {dirty}")

    def test_commit_is_path_limited_and_leaves_other_work_alone(self):
        # A status change must never sweep somebody's half-finished edit into a
        # commit — including one already staged.
        self._write("lib/unrelated.dart", "// mid-edit, not mine to commit\n")
        git(self.root, "add", "lib/unrelated.dart")
        code, out = self.run_status("hold", "E9", "unrelated work must survive")
        self.assertEqual(code, 0, out)
        staged = git(self.root, "diff", "--cached", "--name-only").stdout
        self.assertIn("lib/unrelated.dart", staged,
                      "the unrelated staged file must still be staged, uncommitted")

    def test_missing_git_never_blocks_the_decision(self):
        # Recording must not depend on git behaving; the state is what matters.
        shutil.rmtree(os.path.join(self.root, ".git"))
        code, out = self.run_status("hold", "E9", "no repo here")
        self.assertEqual(code, 0, out)
        with open(os.path.join(self.root, "planning/.state/holds.json"),
                  encoding="utf-8") as f:
            self.assertIn("no repo here", f.read())

    # --- 2. the hold cannot be walked past -----------------------------------

    def test_hold_blocks_the_epics_own_transition(self):
        self.run_status("hold", "E9", "restart survival unproven on device")
        code, out = self.run_status("E9", "released")
        self.assertEqual(code, 1)
        self.assertIn("ON HOLD", out)
        self.assertIn("restart survival unproven", out)

    def test_hold_on_an_epic_blocks_its_tickets(self):
        # A stop applies to the work, not to whichever row someone moves next.
        self.run_status("hold", "E9", "epic-wide stop")
        code, out = self.run_status("E9-T1", "built")
        self.assertEqual(code, 1)
        self.assertIn("via a hold on E9", out)

    def test_escalated_crosses_the_hold_and_is_recorded(self):
        self.run_status("hold", "E9", "owner will decide")
        code, out = self.run_status("E9-T1", "planned", "--escalated")
        self.assertEqual(code, 0, out)
        with open(os.path.join(self.root, "planning/.state/pipeline.log"),
                  encoding="utf-8") as f:
            self.assertIn("hold-override", f.read())

    def test_unhold_restores_movement(self):
        self.run_status("hold", "E9", "temporary")
        self.run_status("unhold", "E9")
        code, out = self.run_status("E9-T1", "planned")
        self.assertEqual(code, 0, out)

    def test_unhold_without_a_hold_is_an_error(self):
        code, out = self.run_status("unhold", "E9")
        self.assertEqual(code, 1)
        self.assertIn("no open hold", out)

    def test_corrupt_hold_ledger_is_treated_as_held(self):
        # A stop nobody can parse is still a stop — never a silent open gate.
        self._write("planning/.state/holds.json", "{not json")
        code, out = self.run_status("E9-T1", "planned")
        self.assertEqual(code, 1)
        self.assertIn("corrupt", out)

    def test_dispatch_onto_held_work_is_denied(self):
        self.run_status("hold", "E9", "stopped pending owner")
        code, err = self.run_hook("EPIC: E9", "qa-engineer")
        self.assertEqual(code, 2)
        self.assertIn("ON HOLD", err)

    def test_dispatch_is_unaffected_when_nothing_is_held(self):
        code, err = self.run_hook("EPIC: E9", "qa-engineer")
        self.assertEqual(code, 0, f"unheld epic at qa must dispatch: {err}")

    # --- 3. release re-asks the question at the verdict ----------------------

    def test_release_is_blocked_by_a_hold_on_a_ticket_inside_the_epic(self):
        # The epic itself is not held — only a ticket in it. Release still stops,
        # because release is the transition with no way back.
        self.run_status("hold", "E9-T1", "its device check never ran")
        code, out = self.run_status("E9", "released")
        self.assertEqual(code, 1)
        self.assertIn("E9-T1", out)
        self.assertIn("no way back", out)

    def test_release_proceeds_when_no_hold_stands(self):
        code, out = self.run_status("E9", "released")
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
