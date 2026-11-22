"""move.py and ship.py: every step demands its evidence, end to end."""
import unittest

from fixture import Project


class StageFlow(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def tearDown(self):
        self.p.cleanup()

    def ok(self, script, *args):
        res = self.p.run(script, *args)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res

    def refused(self, script, *args, says=""):
        res = self.p.run(script, *args)
        self.assertNotEqual(res.returncode, 0, res.stdout)
        self.assertIn(says, res.stderr)
        return res

    def to_building(self):
        self.ok("move.py", "approve")
        self.ok("move.py", "S1", "bar")
        self.p.write("tests/acceptance/S1/add.test.js", "// S1-1 adding an item shows it\n")
        self.p.commit_all("✅ test(S1): add the bar")
        self.ok("move.py", "S1", "ready")
        self.ok("move.py", "S1", "building")
        self.ok("move.py", "S1-T1", "building")

    def build_ticket(self):
        self.p.write("src/item.js", "export const item = 1\n")
        self.p.commit_all("✨ feat(S1-T1): add the item model")
        self.ok("move.py", "S1-T1", "built")

    def test_nothing_before_owner_approval(self):
        self.refused("move.py", "S1", "bar", says="approved")

    def test_blank_idea_cannot_be_approved(self):
        self.p.write("docs/IDEA.md", "# IDEA — <app name>\n")
        self.p.commit_all("📝 docs: blank")
        self.refused("move.py", "approve", says="blank template")

    def test_cannot_skip_a_step(self):
        self.ok("move.py", "approve")
        self.refused("move.py", "S1", "building", says="next step is 'bar'")

    def test_bar_needs_tests(self):
        self.ok("move.py", "approve")
        self.ok("move.py", "S1", "bar")
        self.assertEqual(self.p.git("rev-parse", "--abbrev-ref", "HEAD"), "stage/S1")
        self.refused("move.py", "S1", "ready", says="no acceptance tests")

    def test_careful_stage_needs_plan_pass(self):
        self.p.write("planning/board.md", self.p.read("planning/board.md").replace(
            "Careful: no", "Careful: yes"))
        self.p.commit_all("📝 docs(board): mark careful")
        self.ok("move.py", "approve")
        self.ok("move.py", "S1", "bar")
        self.p.write("tests/acceptance/S1/a.test.js", "//\n")
        self.p.commit_all("✅ test(S1): bar")
        self.refused("move.py", "S1", "ready", says="plan 'pass'")
        self.ok("move.py", "verdict", "S1", "plan", "pass", "1. fine")
        self.ok("move.py", "S1", "ready")

    def test_built_needs_a_scoped_commit(self):
        self.to_building()
        self.refused("move.py", "S1-T1", "built", says="no commit with scope")

    def test_built_refuses_out_of_scope_files(self):
        self.to_building()
        self.p.write("src/item.js", "x\n")
        self.p.write("src/other.js", "y\n")
        self.p.commit_all("✨ feat(S1-T1): add the item model")
        self.refused("move.py", "S1-T1", "built", says="outside its 'files:'")

    def test_built_reruns_checks(self):
        self.p.config(checks=["false"])
        self.p.commit_all("🔧 chore(kit): break checks")
        self.to_building()
        self.p.write("src/item.js", "x\n")
        self.p.commit_all("✨ feat(S1-T1): add the item model")
        self.refused("move.py", "S1-T1", "built", says="checks failed")

    def test_weakened_bar_is_caught(self):
        self.to_building()
        self.build_ticket()
        self.p.write("tests/acceptance/S1/add.test.js", "// gutted\n")
        self.p.commit_all("✨ feat(S1): tweak")
        self.refused("move.py", "S1", "review", says="changed after the reviewer froze")

    def test_hand_edited_status_blocks_everything(self):
        self.ok("move.py", "approve")
        self.p.write("planning/board.md", self.p.read("planning/board.md").replace(
            "Status: draft", "Status: building"))
        self.refused("move.py", "S1", "bar", says="Statuses change only via move.py")

    def test_two_fails_stop_for_owner_then_ship(self):
        self.to_building()
        self.build_ticket()
        self.ok("move.py", "S1", "review")
        self.ok("move.py", "verdict", "S1", "final", "fail", "1. broken")
        self.assertEqual(self.p.state()["items"]["S1"]["status"], "building")
        self.ok("move.py", "S1", "review")
        self.ok("move.py", "verdict", "S1", "final", "fail", "1. still broken")
        self.assertEqual(self.p.state()["items"]["S1"]["status"], "stopped")
        self.refused("move.py", "S1", "review")
        self.ok("move.py", "owner", "S1", "resume", "owner: try once more")
        self.ok("move.py", "S1", "review")
        self.refused("ship.py", "S1", says="final 'pass'")
        self.ok("move.py", "verdict", "S1", "final", "pass", "none")
        self.ok("ship.py", "S1")
        self.assertEqual(self.p.git("rev-parse", "--abbrev-ref", "HEAD"), "main")
        self.assertIn("Status: shipped", self.p.read("planning/board.md"))
        self.assertIn("src/item.js", self.p.git("ls-files"))

    def test_shipped_is_only_via_ship(self):
        self.to_building()
        self.build_ticket()
        self.ok("move.py", "S1", "review")
        self.refused("move.py", "S1", "shipped")


class QuickFlow(unittest.TestCase):
    def setUp(self):
        self.p = Project(board="# Board\n\n## Q1 — fix typo\nStatus: todo\n"
                               "files: src/a.js\ndone when: typo gone\n")

    def tearDown(self):
        self.p.cleanup()

    def test_quick_ticket_end_to_end(self):
        run = self.p.run
        self.assertEqual(run("move.py", "approve").returncode, 0)
        self.assertEqual(run("move.py", "Q1", "building").returncode, 0)
        self.p.write("src/a.js", "fixed\n")
        self.p.commit_all("🐛 fix(Q1): correct the heading typo")
        res = run("move.py", "Q1", "built")
        self.assertEqual(res.returncode, 0, res.stderr)
        res = run("ship.py", "Q1")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.p.state()["items"]["Q1"]["status"], "shipped")


if __name__ == "__main__":
    unittest.main()


class Fixes(unittest.TestCase):
    """Cases added after the pre-trial review."""

    def setUp(self):
        self.p = Project()

    def tearDown(self):
        self.p.cleanup()

    def run_ok(self, *args):
        res = self.p.run("move.py", *args)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def to_building(self):
        self.run_ok("approve")
        self.run_ok("S1", "bar")
        self.p.write("tests/acceptance/S1/add.test.js", "//\n")
        self.p.commit_all("✅ test(S1): add the bar")
        self.run_ok("S1", "ready")
        self.run_ok("S1", "building")
        self.run_ok("S1-T1", "building")

    def test_plan_fails_capped_then_resume_returns_to_bar(self):
        self.p.write("planning/board.md", self.p.read("planning/board.md").replace(
            "Careful: no", "Careful: yes"))
        self.p.commit_all("📝 docs(board): mark careful")
        self.run_ok("approve")
        self.run_ok("S1", "bar")
        self.run_ok("verdict", "S1", "plan", "fail", "1. missing undo")
        self.assertEqual(self.p.state()["items"]["S1"]["status"], "bar")
        self.run_ok("verdict", "S1", "plan", "fail", "1. still missing undo")
        self.assertEqual(self.p.state()["items"]["S1"]["status"], "stopped")
        self.run_ok("owner", "S1", "resume", "owner: drop undo")
        self.assertEqual(self.p.state()["items"]["S1"]["status"], "bar")

    def test_lock_files_always_allowed(self):
        self.to_building()
        self.p.write("src/item.js", "x\n")
        self.p.write("package-lock.json", "{}\n")
        self.p.commit_all("✨ feat(S1-T1): add the item model")
        self.run_ok("S1-T1", "built")

    def test_bar_must_prove_tests_ran(self):
        self.p.config(acceptance="echo 'ran 0 tests'", acceptance_proof="ran [1-9]\\d* tests")
        self.p.commit_all("🔧 chore(kit): proof")
        self.to_building()
        self.p.write("src/item.js", "x\n")
        self.p.commit_all("✨ feat(S1-T1): add the item model")
        self.run_ok("S1-T1", "built")
        res = self.p.run("move.py", "S1", "review")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("without proving any test ran", res.stdout)

    def test_catchup_brings_main_in_without_breaking_scope(self):
        self.to_building()
        self.p.git("switch", "-q", "main")
        self.p.write("docs/notes.md", "from main\n")
        self.p.commit_all("📝 docs: add notes on main")
        self.p.git("switch", "-q", "stage/S1")
        res = self.p.run("move.py", "catchup")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.p.write("src/item.js", "x\n")
        self.p.commit_all("✨ feat(S1-T1): add the item model")
        self.run_ok("S1-T1", "built")  # docs/notes.md came from main, not this ticket

    def test_ship_stops_loudly_when_main_conflicts(self):
        self.to_building()
        self.p.write("src/item.js", "stage\n")
        self.p.commit_all("✨ feat(S1-T1): add the item model")
        self.run_ok("S1-T1", "built")
        self.run_ok("S1", "review")
        self.p.git("switch", "-q", "main")
        self.p.write("src/item.js", "main\n")
        self.p.commit_all("🐛 fix: clash on main")
        self.p.git("switch", "-q", "stage/S1")
        self.run_ok("verdict", "S1", "final", "pass", "none")
        res = self.p.run("ship.py", "S1")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("nothing was shipped", res.stderr)
        self.assertEqual(self.p.state()["items"]["S1"]["status"], "review")
