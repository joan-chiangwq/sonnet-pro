"""A throwaway project with the kit installed, for the harness tests."""
import json
import os
import shutil
import subprocess
import tempfile

KIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

BOARD = """# Board

<!-- example, ignored:
## S9 — example
Status: shipped
-->

## S1 — add items
Status: draft
Careful: no
Goal: a user can add an item

### S1-T1 — item model
status: todo
files: src/item.js
done when: items can be created
"""

IDEA = "# IDEA — Groceries\n\n**In one sentence:** a shared grocery list.\n"


class Project:
    def __init__(self, checks=("true",), board=BOARD):
        self.root = tempfile.mkdtemp(prefix="kit-test-")
        shutil.copytree(os.path.join(KIT, "scripts"), os.path.join(self.root, "scripts"),
                        ignore=shutil.ignore_patterns("__pycache__", "tests"))
        os.makedirs(os.path.join(self.root, ".claude"))
        os.makedirs(os.path.join(self.root, "planning"))
        os.makedirs(os.path.join(self.root, "docs"))
        self.config(checks=list(checks), acceptance="test -d tests/acceptance/{stage}")
        self.write("planning/board.md", board)
        self.write("docs/IDEA.md", IDEA)
        self.write(".gitignore", "__pycache__/\nNEXT.md\n")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "t@example.com")
        self.git("config", "user.name", "t")
        self.commit_all("🎉 chore(kit): start the test project")

    def config(self, **overrides):
        path = os.path.join(self.root, ".claude", "kit.json")
        cfg = {}
        if os.path.exists(path):
            with open(path) as f:
                cfg = json.load(f)
        cfg.update(overrides)
        with open(path, "w") as f:
            json.dump(cfg, f)

    def write(self, rel, text):
        full = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write(text)

    def read(self, rel):
        with open(os.path.join(self.root, rel)) as f:
            return f.read()

    def env(self):
        return {**os.environ, "CLAUDE_PROJECT_DIR": self.root}

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.root, capture_output=True,
                              text=True, check=True).stdout.strip()

    def commit_all(self, subject):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", subject)

    def run(self, script, *args):
        return subprocess.run(["python3", f"scripts/{script}", *args], cwd=self.root,
                              env=self.env(), capture_output=True, text=True)

    def hook(self, name, payload):
        return subprocess.run(["python3", f"scripts/hooks/{name}.py"], cwd=self.root,
                              env=self.env(), input=json.dumps(payload),
                              capture_output=True, text=True)

    def state(self):
        return json.loads(self.read("planning/state.json"))

    def cleanup(self):
        shutil.rmtree(self.root, ignore_errors=True)
