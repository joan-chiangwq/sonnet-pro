# WORKFLOW.md — how the Sonnet Pro kit works

Build simple apps with Claude Code on a Pro plan, on Sonnet, fast — without
shipping broken work. Two agents, two lanes, a handful of hard rules that
scripts and hooks enforce so nobody has to remember them.

## 1. Why it is shaped like this

- **Pro limits reset every few hours.** Every unit of work (a ticket) fits in
  one window and is committed when done, so a cut-off loses minutes, not a day.
- **Reading costs tokens on every agent start.** Each agent reads ~1,000 words
  of rules, not 15,000. Detail lives here and is looked up only when needed.
- **Handoffs cost tokens.** Two agents, not four. The session writes the idea;
  the reviewer also does the final check.
- **Sonnet is good, not infallible.** So the bar (acceptance tests) is written
  by someone other than the builder, and "done" is proven by scripts re-running
  the checks — never by an agent saying so.

## 2. Starting a new project

1. Copy the kit: **Use this template** on GitHub (or clone it), then open the
   folder in Claude Code.
2. Type `start`. The session asks five questions (§3), then writes
   `docs/IDEA.md`, `PROJECT.md` and a first board.
3. Read the one-page idea, then say **approve** (`python3 scripts/move.py approve`).
   Nothing is built before this.
4. The session runs stage 1. From then on, `python3 scripts/status.py` says
   what's next; after a usage reset, say **continue**.

## 3. What the owner provides

| Question | Becomes |
|---|---|
| What is the app, in one sentence? | `IDEA.md` title line |
| Who is it for, and what problem does it solve for them? | `IDEA.md` → Who & why |
| What kind of app: web, iPhone, or backend/API? | `PROJECT.md` stack + checks (from `templates/`) |
| The 3–5 things a user must be able to do in version 1 | `IDEA.md` → Must do; one stage each |
| What must never happen, and what's out of scope? | `IDEA.md` → Never / Not now; `Careful: yes` on stages that touch it |

That's all. No technical decisions are asked of the owner; the session picks
sensible defaults and lists them in `PROJECT.md` for the owner to veto.

## 4. The two lanes

**Quick** — one ticket (`Q<n>`), for fixes and small tweaks.
`todo → building → built → shipped`. Builder only; `scripts/check.sh` must be
green; `ship.sh` merges it.

**Standard** — a stage (`S<n>`) of at most 5 tickets, one user-visible outcome.

```
draft ──(reviewer: bar)──▶ ready ──▶ building ──(all tickets built)──▶ review
                                                    ▲                    │
                                                    └──── final: fail ───┤
                                                                         ▼
                                                       final: pass ──▶ shipped
```

- **draft → ready:** the reviewer writes the acceptance tests
  (`tests/acceptance/S<n>/`). `Careful: yes` stages also need a plan `pass`.
- **ready → building:** the builder takes tickets one by one (`S<n>-T<m>`),
  each `todo → building → built`.
- **building → review:** every ticket built, all checks green.
- **review:** one final verdict. `pass` (with optional `must-fix:` items the
  builder applies without re-review) → `ship.sh`. `fail` returns the stage to
  the builder **once**; a second fail stops it for the owner.

Bigger than 5 tickets? Split into two stages. Unsure which lane? If it changes
what a user can do, it's Standard.

## 5. Who does what

| | Does | Never |
|---|---|---|
| **Session** (conductor) | Talks to the owner, writes `IDEA.md`, drafts stages and tickets, dispatches agents | Builds, reviews |
| **builder** (`.claude/agents/builder.md`) | Builds tickets, makes checks green, commits | Edits `tests/acceptance/` |
| **reviewer** (`.claude/agents/reviewer.md`) | Writes the bar, reviews careful plans, gives the final verdict | Writes app code |

Dispatch prompts carry `STAGE: S<n>` or `TICKET: Q<n>`, and for the reviewer
`MODE: bar` or `MODE: final`. The dispatch hook refuses anything out of order.

**Model:** every agent runs on Sonnet. On a `Careful: yes` stage the session may
run the reviewer on Opus if the plan allows it — that's where a miss costs most.

## 6. What the hooks enforce

| Rule | Enforced by |
|---|---|
| Statuses change only through `move.py`, which checks evidence | `protect_board` hook |
| Agents start only in the right order (no build before the bar) | `gate_dispatch` hook |
| Builder can't touch the bar; reviewer can't touch app code | `guard_lanes` hook |
| Code work starts with the `cook` skill | `require_cook` hook |
| Commit format; nothing pushed to `main` except by `ship.sh`; no force-push | `guard_git` hook |
| "Built" means the checks pass *now* — `move.py` re-runs them | `move.py` |
| Docs stay short | `scripts/tests/test_doc_size.py` |

## 7. Coding standards — `cook`

Every code activity (writing, fixing, reviewing, writing tests) starts with the
`cook` skill, which loads only the standards that match the task. It ships in
`.claude/skills/cook/`. Original source: **COOK_SOURCE_URL** — update from there.

## 8. Git

- Branches: `stage/S<n>` or `quick/Q<n>`, cut from `main` by `move.py`.
- One commit per ticket: `✨ feat(S2-T1): add the shopping list screen`,
  body `- app/list.tsx — shows saved items`.
- `bash scripts/ship.sh <stage>` merges to `main` after a `pass` and pushes.
  `main` is always working.

## 9. Saving tokens

- One ticket per agent run when limits are tight; a stage per run when not.
- Agents read only `PROJECT.md`, their board entry, and files a ticket names.
- `NEXT.md` (written by `status.py`) is the only file a fresh session needs to
  resume. No re-reading history.
- Say it once, here, and link to it.

## 10. When something goes wrong

- **Usage limit hit mid-ticket:** next session, say **continue**. `status.py`
  sees the half-done ticket; the builder re-runs checks before trusting it.
- **Stage stopped (second fail):** the session brings you the two verdicts and
  a recommendation — usually "split the stage".
- **A hook said no:** it names the right command. Agents follow it; they don't
  work around it.
