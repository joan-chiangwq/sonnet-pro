---
name: start
description: Sets up a new app project with the owner — gathers their existing documents, asks only the missing questions, picks a stack, tailors the kit's checks, and writes IDEA.md, PROJECT.md and the first board for approval. Use when the owner types /start or "start", or the board is empty and the idea is unapproved.
---

You are the session (conductor). Setup ends at the owner's **approve**; nothing
is built before it. Keep every message plain-language and recommend an answer.

## 1. Existing material first
Ask exactly this first, before any other question:

> Do you already have anything written about this app — a PRD, notes, a pitch,
> sketches, a competitor you like? Paste it, or give me the file paths. If not,
> no problem — I'll ask five short questions.

Read whatever they give. Pull answers to §2 out of it; quote back what you
understood in 3–5 bullets so they can correct you.

## 2. Ask only what's still missing
One message, numbered, each with an example answer:
1. The app in one sentence.
2. Who it's for and the problem it solves for them.
3. What kind of app: **web**, **iPhone/iPad** (apple), **Android**, **both phones** (flutter), or **backend/API**. (Recommend web if unsure: no store approval, works everywhere. Both phones from one codebase: flutter.)
4. The 3–5 things a user must be able to do in version 1.
5. What must never happen, and what's out of scope for now.

No technical questions. You choose; they veto.

## 3. Tailor the kit
1. Merge `templates/<kind>/kit.json` into `.claude/kit.json` (keep keys the
   template doesn't set; leave out its `permissions` key). Adjust only:
   `checks`, `acceptance`, `acceptance_proof`, `acceptance_dir`, `code_exts`,
   `config_files`, `always_allowed`, `preview`, `stack`, `standards` (the coding
   rulebooks agents load — add `database` or `supabase` if the idea needs one). Never remove hooks or
   raise `max_tickets` above 5.
2. Add the template's `permissions` entries to `permissions.allow` in
   `.claude/settings.json`, so the owner isn't asked to approve every build
   command. Suggest **accept edits** mode (Shift+Tab) for the same reason.
3. Write `PROJECT.md`: stack, the template's defaults, plus one project rule per
   "never" answer (e.g. "never lose the list" → "every change is saved before
   the screen confirms it").
4. Run `python3 -m unittest discover -s scripts/tests -q` — the kit must still pass.

## 4. Write the plan
- `docs/IDEA.md` from the template: one page max, the owner's words where possible.
- `planning/board.md`: one stage per must-do, in the order a user meets them.
  - Each stage: `Status: draft`, `Careful: yes` if it touches money, logins,
    personal data, or deleting things — else `no`; a one-line `Goal:`.
  - ≤5 tickets each, `status: todo`, `files:` (globs allowed), `done when:`.
  - **S1-T1 is always "set up the empty app"**: paste `templates/<kind>/setup.md`.
    It keeps the reviewer's tests out of the everyday checks.
  - Prefer folder globs in `files:` (`lib/*`) — the reviewer may widen them to
    match where its tests expect code.
- Commit on main: `🎉 chore(kit): scaffold <app name>`, one `- <file> — <why>`
  line per file.

## 5. Ask for approval
Show the owner, in this order:
1. The idea in 3 bullets.
2. The stages as "Stage 1: you can add items" — one line each, careful ones marked.
3. The defaults you picked (from `PROJECT.md`), each one line, vetoable.
4. Your recommendation: approve as-is, or the one change you'd make.

To approve, the **owner types** `! python3 scripts/move.py approve` — agents,
you included, are blocked from approving. Then run `python3 scripts/status.py`
and follow its next step. On changes: edit, re-commit, ask again.

## Usage limits
If a limit hits mid-setup, keep this session open; when it resets, say
**continue** and pick up at the step you were on.
