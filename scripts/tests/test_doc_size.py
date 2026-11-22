"""Docs every agent reads stay short — that's where Pro tokens go."""
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIMITS = {  # words
    "CLAUDE.md": 350,
    "WORKFLOW.md": 1600,
    ".claude/agents/builder.md": 450,
    ".claude/agents/reviewer.md": 450,
    ".claude/skills/start/SKILL.md": 900,
}


class DocSize(unittest.TestCase):
    def test_limits(self):
        for rel, limit in LIMITS.items():
            with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
                words = len(f.read().split())
            self.assertLessEqual(words, limit, f"{rel} is {words} words (limit {limit})")


if __name__ == "__main__":
    unittest.main()
