#!/usr/bin/env python3
"""PostToolUse hook on Edit/Write: spec-consistency guard + automatic changelog.

Fires whenever docs/PRD.md (scope: `master-prd`) or any planning/prds/*.md is edited:

- **Auto-logs the change to CHANGELOG.md** — one deduped line per document per day,
  at zero agent tokens. PRDs carry no changelog sections of their own; CHANGELOG.md
  is the single history. An agent that later runs
  `bash scripts/changelog.sh <actor> <scope> "<why>"` supersedes this placeholder
  with real context (the script removes the placeholder it replaces).
- Auto-logs a `prd-edit` line to planning/.state/pipeline.log (machine event stream,
  read by qa-engineer's compliance check).
- Injects the spec-consistency checklist as additionalContext, so whichever agent
  edited the PRD reconciles the change against the master and its siblings.

Advisory by design: PostToolUse runs after the edit landed, so this hook never
blocks. Internal errors fail open (the edit already happened) but are logged.
"""
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import boards  # noqa: E402  (scripts/ added to the path above)


def plog(actor, event, ref, note=""):
    try:
        root = os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
        d = os.path.join(root, "planning", ".state")
        os.makedirs(d, exist_ok=True)
        ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(os.path.join(d, "pipeline.log"), "a", encoding="utf-8") as f:
            f.write(f"{ts}|{actor}|{event}|{ref}|{' '.join(str(note).split())}\n")
    except Exception:
        pass


def gates_note(root, scope):
    """Staleness guard: warn when an already-confirmed / Gate-1-approved PRD changes.

    The confirm/gate1 ledger records are point-in-time; a material edit after them
    silently invalidates what the user confirmed. This can't block (PostToolUse),
    but it makes the staleness impossible to miss. Never raises.
    """
    try:
        with open(os.path.join(root, "planning", ".state", "gates.json"),
                  encoding="utf-8") as f:
            rec = json.load(f).get(scope, {})
        if rec.get("gate1") == "approved":
            return (" ⚠ STALENESS: this PRD is already user-confirmed AND Gate-1 approved — "
                    "if this edit is material, flag it to the user for re-confirmation and "
                    "tell the orchestrator Gate 1 must re-review before planning relies on it.")
        if rec.get("confirmed"):
            return (" ⚠ STALENESS: this PRD is already user-confirmed — if this edit is "
                    "material, the user must re-confirm before Gate 1 relies on it.")
    except Exception:
        pass
    return ""


def changelog_autolog(root, scope):
    """Append one deduped `hook` line per scope per day to CHANGELOG.md.

    Local dates/times — CHANGELOG.md is human-facing history (pipeline.log stays UTC).
    Returns (status_string, first_edit_today) — the bool drives checklist dedupe:
    the full spec-consistency checklist is injected only on a document's first
    edit of the day; later edits get a one-line reminder. Never raises.
    """
    path = os.path.join(root, "CHANGELOG.md")
    try:
        now = datetime.datetime.now()
        heading = f"## {now.strftime('%Y-%m-%d')}"
        entry = f"- {now.strftime('%H:%M')} · hook · {scope} · document updated"

        with open(path, encoding="utf-8") as f:
            content = f.read()
        lines = content.splitlines()

        # Any entry for this scope already today (placeholder or a real agent
        # line)? Then stay quiet — one line per document per day.
        in_day = False
        for line in lines:
            if line.strip() == heading:
                in_day = True
                continue
            if in_day and line.startswith("## "):
                break
            if in_day and f"· {scope} ·" in line:
                return "already recorded in CHANGELOG.md today", False

        if heading in content:
            # Newest-first within the day: insert directly under the heading,
            # swallowing the blank line that already followed it.
            out, inserted, skip_blank = [], False, False
            for line in lines:
                if skip_blank:
                    skip_blank = False
                    if line.strip() == "":
                        continue
                out.append(line)
                if not inserted and line.strip() == heading:
                    out.append("")
                    out.append(entry)
                    inserted = True
                    skip_blank = True
            new = "\n".join(out) + "\n"
        else:
            # Open a fresh dated section after the header separator.
            new = content.replace("\n---\n", f"\n---\n\n{heading}\n\n{entry}\n", 1)
            if new == content:
                new = content.rstrip("\n") + f"\n\n{heading}\n\n{entry}\n"

        tmp = f"{path}.tmp.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(new)
        os.replace(tmp, path)
        return "auto-recorded in CHANGELOG.md", True
    except Exception as e:
        # On error, err toward the full checklist — better redundant than absent.
        return f"could not auto-record in CHANGELOG.md ({type(e).__name__})", True


def main():
    data = json.load(sys.stdin)
    if data.get("tool_name") not in ("Edit", "Write"):
        return
    path = ((data.get("tool_input") or {}).get("file_path") or "").replace(os.sep, "/")
    if not path.endswith(".md"):
        return
    is_master = path.endswith("docs/PRD.md")
    is_feature = "/planning/prds/" in path or path.startswith("planning/prds/")
    if not (is_master or is_feature):
        return

    root = boards.adopt_worktree(path)
    scope = "master-prd" if is_master else os.path.basename(path)[:-3]

    plog("hook", "prd-edit", scope)
    cl_status, first_today = changelog_autolog(root, scope)
    staleness = gates_note(root, scope)

    if first_today:
        # First edit of this document today: the full checklist.
        ctx = (
            f"SPEC-CONSISTENCY CHECK (PRD '{scope}' was just edited — run this now, it is not optional): "
            "(1) Grep docs/PRD.md and every sibling in planning/prds/ for the topics this edit touched; "
            "resolve any contradiction — in your own document if the conflict is yours, otherwise flag "
            "it as a finding for the owning document's author. "
            "(2) Verify every task-model field, screen, and term you referenced actually exists in the "
            "master PRD (no silently invented concepts). "
            f"(3) Changelog: {cl_status}. PRDs carry NO changelog sections — if this change embodies a "
            "decision, record the why in one short line: "
            f'`bash scripts/changelog.sh <actor> {scope} "<=12 words>"`. '
            "(4) If the change ripples into drafted epics/tickets, update the epic's feature board "
            "(planning/boards/<prd-key>.md — one board per feature PRD; planning/BOARD.md is the "
            "index) and note it in that board's changelog — documents lead, work follows." + staleness
        )
    else:
        # Same document, same day: the checklist was already issued — one line only.
        ctx = (
            f"SPEC-CONSISTENCY (PRD '{scope}' edited again today — checklist already issued): keep "
            "master + siblings consistent; if this edit embodies a NEW decision, log it: "
            f'`bash scripts/changelog.sh <actor> {scope} "<=12 words>"`.' + staleness
        )
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PostToolUse",
            "additionalContext": ctx,
        }
    }))


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        plog("hook", "note", "prd_consistency", f"internal error: {type(e).__name__}")
        sys.exit(0)
