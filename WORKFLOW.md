# WORKFLOW.md — how the Sonnet Pro kit works

Build simple apps with Claude Code on a Pro plan, on Sonnet, fast — without
shipping broken work. Two agents, two lanes, and a few hard rules that scripts
and hooks enforce so nobody has to remember them.

## 1. Why it is shaped like this

- **Pro limits reset every few hours.** Each ticket fits in one window and is
  committed when done, so a cut-off costs minutes, not a day.
- **Reading costs tokens on every agent start.** Each agent reads ~1,000 words
  of rules, not 15,000. Detail lives here, looked up only when needed.
- **Handoffs cost tokens.** Two agents, not four: the session writes the idea;
  the reviewer also gives the final verdict.
- **Sonnet is good, not infallible.** The bar (acceptance tests) is written by
  someone other than the builder, and "done" is proven by scripts re-running
  the checks — never by an agent saying so.

## 2. Starting a new project

1. Copy the kit (**Use this template** on GitHub, or clone), open the folder in
   Claude Code.
2. Type `/start` (`.claude/skills/start/`). The session first asks for any
   **existing documents** — a PRD, notes, a pitch — and pulls answers from them.
3. It asks only the questions still unanswered (§3), then tailors the kit (§7)
   and writes `docs/IDEA.md`, `PROJECT.md` and the board.
4. **Approve by typing** `! python3 scripts/move.py approve` yourself. No agent
   can approve for you (hook-enforced), and nothing is built before it.
5. The session runs stage by stage and, after each ships, tells you how to see
   the app. `python3 scripts/status.py` always names the next step.
6. Tip: turn on **accept edits** mode (Shift+Tab) so you aren't asked about
   every file the agents write. The safety rules still apply.

## 3. What the owner provides

| Question | Becomes |
|---|---|
| Existing documents (PRD, notes, sketches)? | Read first; fills the rest where it can |
| The app in one sentence | `IDEA.md` title line |
| Who it's for, and the problem it solves | `IDEA.md` → Who & why |
| Web, iPhone, Android, both phones, or backend/API? | Stack, checks, defaults (from `templates/`) |
| The 3–5 things a user must be able to do in v1 | One stage each |
| What must never happen; what's out of scope | Project rules; `Careful: yes` stages |

No technical questions. The session picks defaults and lists them in
`PROJECT.md` for the owner to veto.

## 4. The two lanes

**Quick** — one ticket (`Q<n>`) for fixes and small tweaks:
`todo → building → built → shipped`. Builder only; checks must pass.

**Standard** — a stage (`S<n>`) of at most 5 tickets, one user-visible outcome:

```
draft ─▶ bar ─▶ ready ─▶ building ─▶ review ─(final pass)─▶ shipped
                            ▲           │
                            └─ final fail (once; twice = stopped for the owner)
```
A careful stage's plan may fail review once; a second plan fail also stops it.

| Step | Who | Evidence `move.py` demands |
|---|---|---|
| draft → bar | session | idea approved, ≤5 tickets each with `files:` and `done when:`; cuts `stage/S<n>` from main |
| bar → ready | reviewer | tests committed in `<acceptance_dir>/S<n>/` plus a `Contract:` line (where code goes); careful stages need a plan `pass`; freezes the bar and the tickets' `files:` |
| ready → building | builder | clean tree on the stage branch |
| ticket todo → building → built | builder | one at a time; a commit scoped to the ticket; only its `files:` (plus lock files) changed; checks green now |
| building → review | builder | every ticket built; bar unchanged; checks + acceptance green, with proof at least one test ran |
| verdict final | reviewer | re-runs everything; `pass` may list `must-fix:` items — the builder applies them, no re-review |
| review → shipped | session (`ship.py`) | final `pass`; main merged in (stops loudly if it can't) and checks green again; then merge, push, and "show the owner" |

Bigger than 5 tickets? Two stages. Changes what a user can do? Standard.

## 5. Who does what

| | Does | Never |
|---|---|---|
| **Session** | Talks to the owner, writes the idea and board, dispatches, ships | Writes app code or tests |
| **builder** | Builds tickets, makes checks green, commits | Touches `tests/acceptance/` or the kit |
| **reviewer** | Writes the bar, reviews careful plans, final verdict | Writes app code |

Dispatch prompts carry `STAGE: S<n>` or `TICKET: Q<n>`; the reviewer also gets
`MODE: bar`, `MODE: fix` (repair one of its tests mid-build) or `MODE: final`.
The **owner** alone types `approve` and `owner … resume` (with `!`). All agents run on Sonnet; on a careful stage the
session may run the reviewer on Opus if the plan allows — a miss costs most there.

## 6. What enforces the rules

| Rule | Where |
|---|---|
| Statuses change only via `move.py`/`ship.py`; `state.json` is the truth, the board a copy | `protect_board` hook + `kit.load()` |
| Agents start only in order; nothing before approval | `gate_dispatch` hook |
| Builder can't touch the bar; reviewer can't write app code or settings files; session can't build; only the owner approves | `guard_lanes` hook (edits *and* commits) |
| Ticket `files:` lists freeze once the bar is set | `protect_board` hook |
| Code work starts with the `cook` skill | `require_cook` hook |
| Commit format; no amend, rebase, reset or force-push; nothing pushed to main by hand | `guard_git` hook |
| Kit stays correct | `python3 -m unittest discover -s scripts/tests` |
| Agent-read docs stay short | `scripts/tests/test_doc_size.py` |

A hook that says no names the right command. Agents follow it; they never work
around it.

## 7. Tailoring the rules to a project

The hooks are general. Setup tailors them through `.claude/kit.json` only:
`checks` (lint → types → tests → build), `acceptance` (runs one stage's bar;
`{stage}` is replaced), `acceptance_proof` (text proving tests ran),
`acceptance_dir`, `code_exts`, `config_files` (treated as code), `always_allowed`
(lock files), `preview` (how the owner sees the app), `stack`, `standards` (which
coding rulebooks agents load). Setup also adds
the stack's tools to the allow list in `.claude/settings.json`. Starting points
live in `templates/web|apple|android|flutter|backend/`. Project-specific rules (folder layout,
"never" rules) go in `PROJECT.md`. Loosening a hook or raising `max_tickets`
above 5 is not tailoring — it needs the owner, and the kit tests must still pass.

## 8. Coding standards — `cook`

Every code activity (writing, fixing, reviewing, writing tests) starts with the
`cook` skill. Agents take its **fast path**: `cook_quick.py` reads the
project's `standards` list and hands back only the must-follow (P0) rules for
that stack, plus at most three rule files the task clearly needs (picked by
keywords and file names), within a size cap. Everything else is listed by name,
to open only if needed. Agents never read cook's full protocol (~1,700 words).
It ships in `.claude/skills/cook/`; the `android` rulebook and `cook_quick.py`
are kit additions. Source and updates: https://github.com/ndisisnd/cook

## 9. Git

- Branches `stage/S<n>` / `quick/Q<n>`, cut from main by `move.py`.
- One commit per ticket: `✨ feat(S2-T1): add the shopping list screen` with
  body `- app/list.tsx — shows saved items`. Record commits are `chore(board)`.
- `python3 scripts/ship.py <id>` is the only way to main. Main always works.

## 10. Usage limits and saving tokens

- **Limit hit mid-work: stay in the same session.** When it resets, say
  **continue** — the context is still there, nothing is re-read. The builder
  re-runs the checks before trusting a half-done ticket.
- **New session** (closed the app, or context was compacted): run
  `python3 scripts/status.py` — it writes `NEXT.md`, the only file needed to resume.
- Agents read only `PROJECT.md`, their board entry, and files a ticket names.
- Tight on usage? Dispatch the builder one ticket at a time.

## 11. When something goes wrong

- **Stage stopped (second fail):** the session brings both verdicts and a
  recommendation — usually "split the stage" — then the owner types
  `! python3 scripts/move.py owner S<n> resume "<decision>"`.
- **Bad acceptance test:** the builder reports it; the session dispatches the
  reviewer with `MODE: fix`; it fixes the test and runs `move.py rebar S<n>`.
- **Main moved on / merge clash:** the builder runs `move.py catchup`, resolves,
  and commits `🔀 merge(S<n>): bring main in`.
- **Board and state disagree:** someone edited a status by hand. Restore
  `planning/board.md` from git; scripts refuse until it matches.
