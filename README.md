# Sonnet Pro

A starter kit for building simple apps with **Claude Code on a Claude Pro plan,
using Sonnet** — fast, inside usage limits, and without shipping broken work.

Two agents (a builder and a reviewer), two lanes (Quick and Standard), and a few
hard rules that scripts and hooks enforce, so quality doesn't depend on the
model remembering.

## Quick start

1. Click **Use this template** (or clone), open the folder in Claude Code.
2. Type `/start`. Share any documents you already have (a PRD, notes, a pitch);
   answer the few questions they don't cover.
3. Read the one-page idea, then approve it by typing
   `! python3 scripts/move.py approve` (only you can approve).
4. Turn on **accept edits** mode (Shift+Tab) so you're not asked about every file.

From then on it builds stage by stage and tells you what now works. If a usage
limit hits, keep the session open and say **continue** when it resets.

## How it works

```
 You ──▶ /start ──▶ idea + plan ──▶ you approve
                                        │
             ┌──────────────────────────┘
             ▼            for each stage (one thing a user can do)
   reviewer sets the bar ──▶ builder builds ──▶ reviewer's verdict ──▶ shipped
   (tests written first)     (one ticket at a    pass ─▶ ship, you see it
                              time, saved each)   fail ─▶ back to builder (once)
```

1. **Set up.** `/start` turns your idea into a one-page `docs/IDEA.md` and a
   plan of stages: one stage per thing a user must be able to do.
2. **You approve.** Nothing is built until you do.
3. **Each stage** goes: the reviewer writes the tests that prove it works → the
   builder builds until they pass → the reviewer checks it and gives a verdict →
   it ships, and you're told how to see it.
4. **Small fixes** take the **Quick** lane: the builder alone, and every check
   must still pass.
5. **Two failed verdicts** stop the stage and bring it to you to decide. The
   session comes with a recommendation (usually "split it").

Stages touching money, logins, personal data or deleting things are marked
**careful**: the reviewer also checks the plan before any code is written.

## Who does what

| Role | Does | Never |
|---|---|---|
| **You (owner)** | Decide *what* to build; approve the idea; decide when a stage gets stuck | Need to make technical choices (you can veto any default) |
| **Session** (the chat you talk to) | Asks you questions, writes the idea and plan, sends work to the agents, ships | Writes app code or tests |
| **reviewer** agent | Writes the tests before building; reviews careful plans; gives the final pass/fail | Writes app code |
| **builder** agent | Builds one ticket at a time, makes every check pass, saves each ticket | Touches the reviewer's tests |

Scripts, not agents, decide when something is done: every step re-runs the
checks, and only you can type the approval. Full detail: `WORKFLOW.md`.

## You need

- Claude Code with a Claude Pro (or higher) plan
- `git` and Python 3
- For a web app or backend: Node.js.
- For an iPhone app: Xcode and XcodeGen (`brew install xcodegen`).
- For an Android app: Android Studio and Gradle (`brew install gradle`).
- For one app on both phones (Flutter): the Flutter SDK, plus Xcode and/or Android Studio.

## What's inside

| Path | What it is |
|---|---|
| `CLAUDE.md`, `WORKFLOW.md` | The rules (short) and how it all works (one page) |
| `.claude/agents/` | `builder` and `reviewer` |
| `.claude/skills/start/` | The setup conversation |
| `.claude/skills/cook/` | Coding standards, from [ndisisnd/cook](https://github.com/ndisisnd/cook) |
| `.claude/kit.json` | The project's checks — tailored during setup |
| `scripts/` | `move.py` (status changes), `status.py`, `check.py`, `ship.py`, hooks, tests |
| `templates/` | Starting settings for web, iPhone (apple), Android, both phones (flutter) and backend apps |
| `docs/IDEA.md`, `PROJECT.md`, `planning/board.md` | Filled in by `start` |

Check the kit itself: `python3 -m unittest discover -s scripts/tests`.

## Credits

Coding standards by [cook](https://github.com/ndisisnd/cook).
