"""cook's fast path picks the right rules for every template and stays small."""
import glob
import json
import os
import subprocess
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, ".claude/skills/cook/scripts/cook_quick.py")
STANDARDS = os.path.join(ROOT, ".claude/skills/cook/standards")


def run(standards, task, files=()):
    with tempfile.TemporaryDirectory() as proj:
        os.makedirs(os.path.join(proj, ".claude"))
        with open(os.path.join(proj, ".claude/kit.json"), "w") as f:
            json.dump({"standards": standards}, f)
        out = subprocess.run(["python3", SCRIPT, "--project", proj, "--task", task,
                              "--files", *files], capture_output=True, text=True, check=True)
    result = json.loads(out.stdout)
    path = result["path"] if os.path.isabs(result["path"]) else os.path.join(proj, result["path"])
    with open(path, encoding="utf-8") as f:
        result["text"] = f.read()
    os.remove(path)
    return result


class CookQuick(unittest.TestCase):
    def test_every_template_names_real_rulebooks(self):
        for kit_json in glob.glob(os.path.join(ROOT, "templates/*/kit.json")):
            with open(kit_json) as f:
                std = json.load(f).get("standards")
            self.assertTrue(std, f"{kit_json} has no `standards` list")
            for d in std:
                self.assertTrue(os.path.exists(os.path.join(STANDARDS, d, "SKILL.md")),
                                f"{kit_json} names missing rulebook {d}")

    def test_must_follow_rules_always_load(self):
        r = run(["typescript", "react"], "rename a button")
        for d in ("global", "typescript", "react"):
            self.assertIn(f"{d} — must follow", r["loaded"])

    def test_test_files_pull_in_testing_rules(self):
        r = run(["typescript", "react"], "acceptance tests for adding items",
                ["tests/acceptance/S1/items.test.tsx"])
        self.assertIn("react/refs/testing.md", r["loaded"])

    def test_generic_files_do_not_pull_in_every_ref(self):
        r = run(["typescript", "react"], "rename a button", ["app/page.tsx"])
        self.assertFalse([x for x in r["loaded"] if x.startswith("react/refs/")])

    def test_stays_small(self):
        r = run(["typescript", "react", "nextjs", "css"], "add the list screen", ["app/list/page.tsx"])
        self.assertLess(r["words"], 4000)
        self.assertIn("Read only if the work needs it", r["text"])


if __name__ == "__main__":
    unittest.main()
