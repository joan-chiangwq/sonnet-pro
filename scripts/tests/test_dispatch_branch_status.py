#!/usr/bin/env python3
"""The dispatch gate must not read an epic's status off the wrong branch.

Why this exists. `gate_dispatch.py` resolved an epic's status from the board
file in whatever checkout the session happened to be standing in. An epic's
transitions are recorded on its own feature branch, so `main`'s copy of the
board stopped being true the moment that branch was cut.

The real denial, once: E6b's release dispatch was refused with
"PIPELINE GATE: E6b is 'draft' — qa-engineer runs only at status 'qa'", while
E6b was genuinely at `qa` on feature/06-scheduling. `main`'s board still
said `draft` — correctly, for `main`.

The direction that actually happened is the harmless one. Read the other way —
a branch that says `released` while this checkout says `building` — and the
gate waves a dispatch through that no real state supports. So neither reading
wins a disagreement: it denies, names both, and says which branch to stand on.
Both directions are pinned below.

Run: python3 scripts/tests/test_dispatch_branch_status.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HOOK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                    "hooks", "gate_dispatch.py")


def board(status):
    return f"""# Board — fixture

### E9 — Fixture epic   [source: planning/prds/09-fixture.md]
Goal: fixture   Status: {status}
Tests: planning/tests/E9.md

- [ ] E9-T1 fixture ticket — agent: backend — model: sonnet (fixture) — deps: [] — status: building
      Spec: fixture.
"""


def git(root, *args):
    return subprocess.run(["git", "-C", root, "-c", "user.email=t@t",
                           "-c", "user.name=t", *args],
                          capture_output=True, text=True)


class BranchStatus(unittest.TestCase):
    BOARD = "planning/boards/09-fixture.md"

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="dispatch_branch_")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self._write("planning/tests/E9.md", "# E9 tests\n")
        self._write("test/acceptance/E9/fixture_test.dart", "// skeleton\n")

    def _write(self, rel, content):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)

    def build(self, main_status, feature_status, stand_on="main",
              board_on_main=True):
        """A repo with the board saying different things on two branches."""
        git(self.root, "init", "-q", "-b", "main")
        if board_on_main:
            self._write(self.BOARD, board(main_status))
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")
        git(self.root, "checkout", "-q", "-b", "feature/09-fixture")
        self._write(self.BOARD, board(feature_status))
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "feature state")
        git(self.root, "checkout", "-q", stand_on)
        if stand_on == "main" and not board_on_main:
            # `main` genuinely does not carry this feature's board.
            p = os.path.join(self.root, self.BOARD)
            if os.path.exists(p):
                os.remove(p)

    def dispatch(self, subagent="qa-engineer", prompt="EPIC: E9"):
        ti = {"subagent_type": subagent, "prompt": prompt}
        if subagent.startswith("engineering-builder"):
            ti["isolation"] = "worktree"
            ti["prompt"] = prompt + "\nTICKET: E9-T1"
        payload = json.dumps({"tool_name": "Agent", "tool_input": ti})
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.root)
        p = subprocess.run([sys.executable, HOOK], input=payload,
                           capture_output=True, text=True, env=env, timeout=60)
        return p.returncode, p.stderr

    # --- the direction that actually happened -----------------------------
    def test_the_real_e6b_case_is_no_longer_a_misleading_denial(self):
        # main says draft, the feature branch says qa. Still a denial — the
        # work is not in this checkout — but one that names the truth.
        self.build(main_status="draft", feature_status="qa")
        code, err = self.dispatch()
        self.assertEqual(code, 2, err)
        self.assertIn("feature/09-fixture", err)
        self.assertIn("qa", err)
        # The old message claimed the epic simply was not at 'qa'.
        self.assertNotIn("runs only at status 'qa'", err)

    def test_standing_on_the_right_branch_dispatches(self):
        self.build(main_status="draft", feature_status="qa",
                   stand_on="feature/09-fixture")
        code, err = self.dispatch()
        self.assertEqual(code, 0, err)

    # --- the dangerous direction ------------------------------------------
    def test_a_further_along_branch_never_waves_a_dispatch_through(self):
        # This checkout says building; the feature branch says qa. Believing
        # the branch would start a QA run on state nothing here supports.
        self.build(main_status="building", feature_status="qa")
        code, err = self.dispatch()
        self.assertEqual(code, 2, err)
        self.assertIn("building", err)
        self.assertIn("qa", err)

    def test_a_further_along_checkout_is_refused_too(self):
        # And the mirror image: this checkout claims released, the branch
        # says building. Neither reading wins.
        self.build(main_status="released", feature_status="building")
        code, err = self.dispatch(subagent="adversarial-reviewer",
                                  prompt="GATE: audit\nEPIC: E9")
        self.assertEqual(code, 2, err)
        self.assertIn("released", err)
        self.assertIn("building", err)

    # --- agreement and absence --------------------------------------------
    def test_agreeing_branches_are_not_disturbed(self):
        self.build(main_status="qa", feature_status="qa")
        code, err = self.dispatch()
        self.assertEqual(code, 0, err)

    def test_an_epic_absent_here_but_present_on_a_branch_says_so(self):
        # The old message sent a human to product-manager to draft an epic
        # that was already at qa one branch away.
        self.build(main_status="draft", feature_status="qa",
                   board_on_main=False)
        code, err = self.dispatch()
        self.assertEqual(code, 2, err)
        self.assertIn("feature/09-fixture", err)
        self.assertNotIn("product-manager drafts it first", err)

    def test_a_genuinely_undrafted_epic_still_reads_as_undrafted(self):
        self.build(main_status="qa", feature_status="qa")
        code, err = self.dispatch(prompt="EPIC: E8")
        self.assertEqual(code, 2, err)
        self.assertIn("not found in any board", err)

    def test_no_feature_branch_at_all_is_not_an_error(self):
        # A tree that never branched (or a fresh clone with only main) must
        # still dispatch normally.
        git(self.root, "init", "-q", "-b", "main")
        self._write(self.BOARD, board("qa"))
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")
        code, err = self.dispatch()
        self.assertEqual(code, 0, err)


if __name__ == "__main__":
    unittest.main(verbosity=2)
