#!/usr/bin/env python3
"""status.py names a dead builder's committed-but-uncollected work.

Why this exists. A builder commits finished work to its own worktree branch
and dies before anyone merges it. The commits are safe — but reachable from no
feature branch and not from `main`, in a worktree nobody is watching. The
STALLED block notices the silence; nothing pointed at the stranded work itself,
so the honest next step ("collect it, don't rebuild it") depended on somebody
thinking to run `git worktree list` by hand.

These fixtures pin the FINISHED WORK AWAITING COLLECTION block: a worktree
branch with unmerged commits is reported (ticket, commit ids, age); a worktree
that is fully merged, or checked out on main / a feature branch, is not; and a
tree with no worktrees at all stays silent.

Run: python3 scripts/tests/test_orphaned_worktrees.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "status.py")


def git(root, *args):
    return subprocess.run(["git", "-C", root, "-c", "user.email=t@t",
                           "-c", "user.name=t", *args],
                          capture_output=True, text=True)


class OrphanedWorktrees(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="orphan_wt_")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        # A repo shaped like the project: main, one feature branch, and the
        # minimal planning tree status.py reads.
        os.makedirs(os.path.join(self.root, "planning", "boards"))
        with open(os.path.join(self.root, "planning", "boards",
                               "09-fixture.md"), "w") as f:
            f.write("### E9 — Fixture   [source: planning/prds/09-fixture.md]\n"
                    "Goal: fixture   Status: building\n")
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "base")
        git(self.root, "branch", "feature/09-fixture")

    def add_worktree(self, branch, start="feature/09-fixture"):
        path = os.path.join(self.root, ".wt", branch)
        git(self.root, "worktree", "add", "-q", "-b", branch, path, start)
        return path

    def commit_in(self, path, message):
        with open(os.path.join(path, "work.dart"), "a") as f:
            f.write("// increment\n")
        git(path, "add", "-A")
        git(path, "commit", "-qm", message)

    def run_status(self):
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.root)
        p = subprocess.run([sys.executable, SCRIPT], capture_output=True,
                           text=True, env=env, cwd=self.root, timeout=60)
        return p.stdout + p.stderr

    def test_stranded_commits_are_reported_with_ticket_and_ids(self):
        wt = self.add_worktree("worktree-agent-dead1")
        self.commit_in(wt, "✨ feat(E9-T1): the finished half of the screen")
        out = self.run_status()
        self.assertIn("FINISHED WORK AWAITING COLLECTION", out)
        self.assertIn("worktree-agent-dead1", out)
        self.assertIn("E9-T1", out)  # inferred from the commit scope
        sha = git(wt, "rev-parse", "--short", "HEAD").stdout.strip()
        self.assertIn(sha, out)
        self.assertIn("last commit", out)  # the age of the newest commit

    def test_a_merged_worktree_is_not_an_orphan(self):
        # The normal end of a builder's life: work collected, nothing to flag.
        wt = self.add_worktree("worktree-agent-done")
        self.commit_in(wt, "✨ feat(E9-T2): merged work")
        git(self.root, "switch", "-q", "feature/09-fixture")
        git(self.root, "merge", "-q", "--no-edit", "worktree-agent-done")
        git(self.root, "switch", "-q", "main")
        out = self.run_status()
        self.assertNotIn("FINISHED WORK AWAITING COLLECTION", out)

    def test_a_worktree_with_no_new_commits_stays_silent(self):
        self.add_worktree("worktree-agent-idle")
        out = self.run_status()
        self.assertNotIn("FINISHED WORK AWAITING COLLECTION", out)

    def test_feature_branch_worktrees_are_never_flagged(self):
        # A second checkout on the feature branch itself is normal working
        # state, however far ahead of main it is.
        path = os.path.join(self.root, ".wt", "feat")
        git(self.root, "worktree", "add", "-q", path, "feature/09-fixture")
        self.commit_in(path, "✨ feat(E9-T3): feature work ahead of main")
        out = self.run_status()
        self.assertNotIn("FINISHED WORK AWAITING COLLECTION", out)

    def test_no_worktrees_at_all_stays_silent(self):
        out = self.run_status()
        self.assertNotIn("FINISHED WORK AWAITING COLLECTION", out)

    def test_ticket_falls_back_to_the_branch_name(self):
        wt = self.add_worktree("builder-E9-T4")
        self.commit_in(wt, "🚧 wip: salvage snapshot, no scope")
        out = self.run_status()
        self.assertIn("FINISHED WORK AWAITING COLLECTION", out)
        self.assertIn("E9-T4", out)

    def test_a_broken_git_never_breaks_the_report(self):
        wt = self.add_worktree("worktree-agent-dead2")
        self.commit_in(wt, "✨ feat(E9-T5): stranded")
        shutil.rmtree(os.path.join(self.root, ".git"), ignore_errors=True)
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.root)
        p = subprocess.run([sys.executable, SCRIPT], capture_output=True,
                           text=True, env=env, cwd=self.root, timeout=60)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
