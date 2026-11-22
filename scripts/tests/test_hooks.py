"""The five hooks: each refuses what it guards and lets normal work through."""
import json
import os
import unittest

from fixture import Project


def edit(path, old, new, **who):
    return {"tool_name": "Edit", "tool_input": {"file_path": path, "old_string": old,
                                                "new_string": new}, **who}


def write(path, content="x", **who):
    return {"tool_name": "Write", "tool_input": {"file_path": path, "content": content}, **who}


def bash(command, **who):
    return {"tool_name": "Bash", "tool_input": {"command": command}, **who}


BUILDER = {"agent_id": "b1", "agent_type": "builder"}
REVIEWER = {"agent_id": "r1", "agent_type": "reviewer"}


class HookCase(unittest.TestCase):
    def setUp(self):
        self.p = Project()

    def tearDown(self):
        self.p.cleanup()

    def allows(self, hook, payload):
        res = self.p.hook(hook, payload)
        self.assertEqual(res.returncode, 0, res.stderr)

    def denies(self, hook, payload, says=""):
        res = self.p.hook(hook, payload)
        self.assertEqual(res.returncode, 2, f"expected a deny: {res.stderr}")
        self.assertIn(says, res.stderr)


class ProtectBoard(HookCase):
    def test_status_edit_denied(self):
        self.denies("protect_board", edit("planning/board.md", "Status: draft",
                                          "Status: shipped"), "move.py")

    def test_new_ticket_at_entry_allowed(self):
        self.allows("protect_board", edit("planning/board.md", "done when: items can be created",
                    "done when: items can be created\n\n### S1-T2 — list\nstatus: todo\n"))

    def test_new_ticket_pre_advanced_denied(self):
        self.denies("protect_board", edit("planning/board.md", "done when: items can be created",
                    "done when: items can be created\n\n### S1-T2 — list\nstatus: built\n"),
                    "must start at 'todo'")

    def test_state_file_never_edited(self):
        self.denies("protect_board", write("planning/state.json", "{}"))

    def test_shell_write_denied(self):
        self.denies("protect_board", bash("sed -i '' 's/draft/shipped/' planning/board.md"))
        self.denies("protect_board", bash("python3 -c 'import kit; kit.write_state({})'"))

    def test_sanctioned_and_read_only_allowed(self):
        self.allows("protect_board", bash("python3 scripts/move.py S1 bar"))
        self.allows("protect_board", bash("cat planning/board.md"))
        self.allows("protect_board", bash(
            "git commit -m '📝 docs(board): draft S1' -m '- planning/board.md — draft the stage'"))


class GateDispatch(HookCase):
    def agent(self, kind, prompt):
        return {"tool_name": "Agent", "tool_input": {"subagent_type": kind, "prompt": prompt}}

    def test_nothing_before_approval(self):
        self.denies("gate_dispatch", self.agent("builder", "STAGE: S1"), "approved")

    def test_order_enforced(self):
        self.assertEqual(self.p.run("move.py", "approve").returncode, 0)
        self.denies("gate_dispatch", self.agent("reviewer", "STAGE: S1 MODE: bar"), "'bar'")
        self.denies("gate_dispatch", self.agent("builder", "STAGE: S1"), "not ready")
        self.assertEqual(self.p.run("move.py", "S1", "bar").returncode, 0)
        self.allows("gate_dispatch", self.agent("reviewer", "STAGE: S1\nMODE: bar"))
        self.denies("gate_dispatch", self.agent("reviewer", "STAGE: S1 MODE: final"))

    def test_helpers_pass(self):
        self.allows("gate_dispatch", self.agent("Explore", "find the router"))


class GuardLanes(HookCase):
    def test_builder_cannot_touch_bar(self):
        self.denies("guard_lanes", write("tests/acceptance/S1/a.test.js", **BUILDER), "reviewer")

    def test_reviewer_cannot_write_app_code(self):
        self.denies("guard_lanes", write("src/app.js", **REVIEWER), "builder")
        self.allows("guard_lanes", write("tests/acceptance/S1/a.test.js", **REVIEWER))

    def test_session_conducts_only(self):
        self.denies("guard_lanes", write("src/app.js"), "builder")
        self.allows("guard_lanes", write("scripts/kit_extra.py"))
        self.allows("guard_lanes", write("docs/IDEA.md"))

    def test_agents_cannot_change_harness(self):
        self.denies("guard_lanes", write(".claude/kit.json", "{}", **BUILDER), "session")

    def test_unknown_agent_least_trusted(self):
        self.denies("guard_lanes", write("src/app.js", agent_id="x9"))

    def test_agent_type_from_meta_file(self):
        session = os.path.join(self.p.root, "t", "sess")
        os.makedirs(os.path.join(session, "subagents"))
        with open(os.path.join(session, "subagents", "agent-z1.meta.json"), "w") as f:
            json.dump({"agentType": "builder"}, f)
        self.allows("guard_lanes", write("src/app.js", agent_id="z1",
                                         transcript_path=session + ".jsonl"))

    def test_command_lanes(self):
        self.denies("guard_lanes", bash("python3 scripts/move.py verdict S1 final pass ok",
                                        **BUILDER), "reviewer")
        self.denies("guard_lanes", bash("python3 scripts/ship.py S1", **REVIEWER), "session-only")
        self.denies("guard_lanes", bash("python3 scripts/move.py approve", **BUILDER))
        self.allows("guard_lanes", bash("python3 scripts/move.py S1-T1 built", **BUILDER))

    def test_commit_backstop(self):
        self.p.write("tests/acceptance/S1/a.test.js", "x")
        self.p.git("add", "-A")
        self.denies("guard_lanes", bash("git commit -m 'x'", **BUILDER), "commit refused")


class RequireCook(HookCase):
    def transcript(self, with_cook):
        path = os.path.join(self.p.root, "t.jsonl")
        block = {"type": "tool_use", "name": "Skill", "input": {"skill": "cook"}}
        with open(path, "w") as f:
            f.write(json.dumps({"message": {"content": [block] if with_cook else "hi cook"}}) + "\n")
        return path

    def test_code_needs_cook(self):
        self.denies("require_cook", {**write("src/a.js"), "transcript_path": self.transcript(False)},
                    "cook")
        self.allows("require_cook", {**write("src/a.js"), "transcript_path": self.transcript(True)})

    def test_docs_never_need_cook(self):
        self.allows("require_cook", write("docs/IDEA.md"))

    def test_missing_transcript_fails_closed(self):
        self.denies("require_cook", {**write("src/a.js"), "transcript_path": "/nope.jsonl"})


class GuardGit(HookCase):
    def stage_file(self, rel="src/item.js"):
        self.p.write(rel, "x")
        self.p.git("add", rel)

    def test_subject_and_body_enforced(self):
        self.stage_file("docs/notes.md")
        self.denies("guard_git", bash("git commit -m 'update stuff'"), "subject")
        self.denies("guard_git", bash("git commit -m '📝 docs(notes): add the setup notes'"),
                    "notes.md")
        self.allows("guard_git", bash("git commit -m '📝 docs(notes): add the setup notes' "
                                      "-m '- docs/notes.md — explains how to run it'"))

    def test_heredoc_message_read(self):
        self.stage_file("docs/notes.md")
        cmd = ("git commit -F - <<'EOF'\n📝 docs(notes): add the setup notes\n\n"
               "- docs/notes.md — explains how to run it\nEOF")
        self.allows("guard_git", bash(cmd))

    def test_ticket_scope_must_be_building(self):
        self.stage_file()
        self.denies("guard_git", bash("git commit -m '✨ feat(S1-T1): add the item model' "
                                      "-m '- src/item.js — the item model'"), "never commits on main")

    def test_history_and_main_protected(self):
        self.denies("guard_git", bash("git commit --amend -m '📝 docs(x): change the words here'"))
        self.denies("guard_git", bash("git push origin main"), "ship.py")
        self.denies("guard_git", bash("git push"), "ship.py")
        self.denies("guard_git", bash("git push --force origin stage/S1"))
        self.denies("guard_git", bash("git reset --hard HEAD~1"))
        self.allows("guard_git", bash("git push -u origin stage/S1"))


if __name__ == "__main__":
    unittest.main()
