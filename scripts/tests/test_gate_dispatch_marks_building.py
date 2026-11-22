#!/usr/bin/env python3
"""An allowed builder dispatch marks its ticket `building` in the same act.

Why this exists. Dispatching a builder and moving its ticket's status used to
be two separate acts, and the second was an agent remembering to run
advance-status.py. Once E2b-T5's builder was dispatched and died with
the second act never performed, so the board went on saying `planned` about
work that had in fact been started — the one place anyone looks for a dead
builder pointed away from it.

These fixtures pin the closing change in scripts/hooks/gate_dispatch.py: an
allowed builder dispatch moves the ticket to `building` through
advance-status.py (never by editing a board directly), a refused move refuses
the dispatch with it, and nothing else — denials, other agents, an already
`building` ticket — touches the board at all.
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

BOARD = """# Board — fixture

### E9 — Fixture epic   [source: planning/prds/99-fixture.md]
Goal: fixture   Status: building
Tests: planning/tests/E9.md

- [ ] E9-T1 fixture ticket — agent: backend — model: sonnet (fixture) — deps: [] — status: planned
      Spec: fixture.
"""


def run_hook(root, prompt="EPIC: E9\nTICKET: E9-T1",
             subagent="engineer"):
    """Feed the hook one dispatch event; return (exit_code, stderr)."""
    payload = json.dumps({
        "tool_name": "Agent",
        # An engineer BUILD dispatch (prompt names a TICKET) moves the ticket
        # to `building` in the same act as the allow.
        "tool_input": {"subagent_type": subagent, "prompt": prompt},
    })
    env = dict(os.environ, CLAUDE_PROJECT_DIR=root)
    proc = subprocess.run([sys.executable, HOOK], input=payload,
                          capture_output=True, text=True, env=env, timeout=60)
    return proc.returncode, proc.stderr


def git(root, *args):
    return subprocess.run(["git", "-C", root, "-c", "user.email=t@t",
                           "-c", "user.name=t", *args],
                          capture_output=True, text=True)


class DispatchMarksTicketBuilding(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="gate_dispatch_marks_")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        # Minimal repo shaped like the project: a board declaring E9 at
        # 'building' with T1 still 'planned', the tests index, one skeleton.
        self._write("planning/boards/99-fixture.md", BOARD)
        self._write("planning/tests/E9.md", "# E9 tests\n")
        self._write("test/acceptance/E9/fixture_test.dart", "// skeleton\n")
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "fixture")

    def _write(self, rel, content):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)

    def board(self):
        with open(os.path.join(self.root, "planning/boards/99-fixture.md"),
                  encoding="utf-8") as f:
            return f.read()

    def test_allowed_dispatch_moves_the_ticket_to_building(self):
        # The E2b-T5 gap: after this, no moment exists in which a dispatched
        # ticket still reads as not started.
        code, err = run_hook(self.root)
        self.assertEqual(code, 0, f"dispatch must be allowed, got: {err}")
        self.assertIn("E9-T1", self.board())
        self.assertIn("status: building", self.board())
        self.assertNotIn("status: planned", self.board())

    def test_the_move_goes_through_advance_status_not_a_board_edit(self):
        # advance-status.py logs every transition; a direct board edit would
        # not. The log line is the proof the sanctioned path was used.
        run_hook(self.root)
        log = os.path.join(self.root, "planning", ".state", "pipeline.log")
        self.assertTrue(os.path.isfile(log))
        with open(log, encoding="utf-8") as f:
            self.assertIn("transition|E9-T1|planned->building", f.read())

    def test_the_move_is_committed_like_any_other_transition(self):
        # commit-when-decided is advance-status.py's behaviour; inheriting it
        # is the point of going through that script.
        run_hook(self.root)
        dirty = git(self.root, "status", "--porcelain", "--",
                    "planning/boards/99-fixture.md").stdout
        self.assertEqual(dirty.strip(), "",
                         f"board left uncommitted after dispatch: {dirty}")

    def test_an_already_building_ticket_dispatches_untouched(self):
        # A re-dispatch after a builder death is the normal recovery path and
        # must not trip the illegal building->building transition.
        self._write("planning/boards/99-fixture.md",
                    BOARD.replace("status: planned", "status: building"))
        git(self.root, "commit", "-aqm", "already building")
        code, err = run_hook(self.root)
        self.assertEqual(code, 0, f"re-dispatch must pass, got: {err}")
        self.assertIn("status: building", self.board())

    def test_a_refused_move_refuses_the_dispatch(self):
        # `built` is terminal — advance-status refuses building, so the
        # dispatch is denied rather than allowed with the board left wrong.
        self._write("planning/boards/99-fixture.md",
                    BOARD.replace("status: planned", "status: built"))
        git(self.root, "commit", "-aqm", "already built")
        code, err = run_hook(self.root)
        self.assertEqual(code, 2)
        self.assertIn("could not mark E9-T1 as building", err)

    def test_an_undeclared_ticket_is_denied(self):
        code, err = run_hook(self.root, prompt="EPIC: E9\nTICKET: E9-T7")
        self.assertEqual(code, 2)
        self.assertIn("E9-T7", err)
        self.assertIn("not found", err)

    def test_a_denied_dispatch_never_moves_the_ticket(self):
        # Deny (missing tests index) fires before the move — dispatch and
        # mark are one act, so no dispatch means no mark.
        os.remove(os.path.join(self.root, "planning", "tests", "E9.md"))
        git(self.root, "commit", "-aqm", "drop index")
        code, _ = run_hook(self.root)
        self.assertEqual(code, 2)
        self.assertIn("status: planned", self.board())

    def test_non_builder_agents_move_nothing(self):
        # product-manager is always allowed and owns no ticket — the board
        # must come through its dispatch untouched.
        code, err = run_hook(self.root, prompt="PRD: 99-fixture",
                             subagent="product-manager")
        self.assertEqual(code, 0, err)
        self.assertIn("status: planned", self.board())


if __name__ == "__main__":
    unittest.main(verbosity=2)
