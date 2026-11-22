# WORKFLOW.md — how the [APP_NAME] agent pipeline works

The canonical reference for the multi-agent build pipeline: the idea behind it, how to drive it as a human, who the agents are, the order they run in, how the harness *mechanically* enforces that order (agents cannot skip gates by forgetting prose), and how to port it to another project.

**Document map.** This file explains the machinery. `docs/PRD.md` is the master product intent. `planning/prds/` holds the feature PRDs. `planning/HARNESS.md` holds the project-specific sensor commands and rules agents read at runtime. `planning/boards/<prd-key>.md` holds live state for one feature — its epic, tickets, build plan and statuses — and `planning/BOARD.md` holds the ticket format they follow. `planning/BOARD.md` carries a generated status block — refreshed by `scripts/advance-status.py` on every state change, so the at-a-glance overview is derived rather than maintained. `python3 scripts/status.py` prints the same view plus what is awaiting user confirmation. `CHANGELOG.md` holds document history.

**Who reads which sections** (token discipline — nobody needs all of this file): the **user** reads §1–2; the **conductor** (this session) works from §3 and the "who calls what" table in `WORKFLOW-ENFORCEMENT.md`; **agents** get their own definition files plus HARNESS.md and only the section an error message points them to. This full file is reference, not required reading per dispatch.

**Companion files** (this spine links out to two detail references, so it stays scannable):

- **`WORKFLOW-ENFORCEMENT.md`** — the hooks and scripts that make the order mechanical (was §6).
- **`GIT.md`** — branch topology, commit format, merge and release discipline (was §8).
- **`PATHWAYS.md`** — the three ways work enters the pipeline (scaffold/init, normal feature, lightspeed), each as a trigger → stages → agent → gate table.

## Contents

- **§1 — The core idea:** why the pipeline exists and the three ideas behind it.
- **§2 — User's guide:** your three touchpoints, how a decision is put to you (§2.1), starting the pipeline, reading state, what to do when something breaks.
- **§3 — The pipeline at a glance:** the handoff sequence, a worked example, the conductor.
- **§4 — The agents:** the roster table and the routing rules (agent + model).
- **§5 — The status state machine:** epic/ticket states, evidence gates, sub-epics, light/flash/patch lanes.
- **§6 — Mechanical enforcement:** → `WORKFLOW-ENFORCEMENT.md`.
- **§7 — Serial build on the feature branch:** one engineer, no worktrees.
- **§8 — Git strategy:** → `GIT.md`.
- **§9 — Testing discipline:** the four test layers and the compliance check.
- **§10 — Token-efficiency conventions.**
- **§11 — Porting this workflow to another project.**

---

## 1. The core idea

An LLM writing code alone degrades in a predictable way: it drifts from intent, marks its own homework, and quietly widens scope. This pipeline is built to make each of those failures *structurally impossible* rather than merely discouraged.

Three ideas do most of the work:

**Separate the author from the reviewer.** The agent that writes a document never approves it. A PRD is written by product-manager and gated by adversarial-reviewer; the engineer's build plan is gated by that same reviewer; the engineer's code is verified by qa-engineer, who re-runs everything rather than trusting a report. No agent is ever the last word on its own work — the engineer plans and builds, but never reviews its own plan or signs off its own build.

**Write the test before the code, from the spec — not from the plan.** The acceptance tests for an epic are authored by the reviewer *from the PRD*, before any builder exists, and are wired as failing tests by the epic's first ticket (T0). Builders inherit those tests as their done-bar. They cannot author, weaken, or reinterpret the bar they're measured against — which kills the most common LLM failure mode, writing a test that cannot fail.

**Make the process mechanical, not aspirational.** Prose instructions get forgotten in long sessions. So the order is enforced by hooks that intercept every agent dispatch and every status change: a builder physically cannot be spawned before the tests file exists; a reviewer physically cannot run before the user has confirmed the requirements. If an agent tries, the tool call is denied with the reason. Compliance is not a matter of the agent remembering.

Two principles run underneath all of it:

- **Guides feed forward.** Each artifact (PRD → plan → tests → dispatch prompt) removes a class of guessing from the next agent. *If a builder had to guess, the bug is upstream in a guide — fix the guide, not just the code.*
- **Sensors feed back at the cheapest layer that catches the failure.** Deterministic checks (analyze, format, tests) run constantly and cost nothing. Expensive judgment (adversarial review) runs exactly twice per epic, at the two points where a wrong document would poison everything downstream.

---

## 2. User's guide

### What you actually do

The pipeline is autonomous except for **three touchpoints where a human is structurally required**. Everything else runs without you.

| # | Your touchpoint | Why it can't be automated |
|---|---|---|
| 1 | **Confirm each PRD's requirements summary** | The cheapest sensor in the system. You reading one plain-language summary catches misunderstandings no downstream agent can, because every agent downstream inherits the same misreading. The dispatch hook physically blocks review until your confirmation is recorded. |
| 2 | **Resolve ⚠️ flags** | The PM marks costly-to-reverse calls rather than silently deciding them. These are genuine product judgments — verification strictness, data retention, privacy posture. |
| 3 | **Break bounce-cap deadlocks** | If a document bounces twice *on disagreement* between author and reviewer — or **three times in total, whatever each round found** — the pipeline stops and asks you rather than looping forever burning tokens. The total cap exists because a real epic proved a reviewer can honestly find a *new* real defect every round in a plan that is simply too big to review; eight rounds of "the process worked" still cost a day. When the total cap trips, the usual right answer is to split the epic (see §5, sub-epics), not to authorize round nine. |

### 2.1 How a decision must be put to you

**Binding on every agent, and on the orchestrator.** When the pipeline needs a human decision — a bounce-cap stop, a ⚠️ flag, a just-in-time resource, an escalated design call — it is asked in **plain, non-technical language**. The owner of this project is not required to read Swift, know what an actor or a sealed type is, or infer what a finding implies. An escalation that cannot be understood cannot be answered, and an unanswerable escalation stops the pipeline just as hard as a deadlock.

Every request for a decision states four things, in this order:

1. **What is happening**, in one or two sentences a non-engineer can follow. Name the effect on the product or the schedule, not the mechanism. "Signing in would send returning users back through account setup" — not "the `CurrentAccount`-scoped repository resolves before session emission."
2. **Why it needs a human.** What genuinely cannot be settled without a judgment, preference, or external resource that no agent holds.
3. **The options**, each with its **cost and consequence** — time, money, rework, risk carried forward. Two or three, not a survey. If one is recommended, say which and why in a sentence.
4. **What happens next** under each option, so the choice is between outcomes rather than between vocabularies.

Jargon is permitted only when it is the name of a thing the user must act on — a file they open, a service they log into, a setting they change. Everywhere else, use the plain word. Technical detail belongs in the artifact (the board, the plan, the findings list), which stays as precise as it needs to be; the *escalation* is the plain-language layer over it.

**When the decision comes with a task, ship the task with it.** A request that leaves the user to work out *how* is only half delivered. Anything asking for an external resource — a credential, a dashboard setting, a pasted script — is accompanied by:

- **the decision**, if there is one, stated as a choice with a recommended default;
- **numbered steps**, in the order they are performed, naming the site or file at each step. Exact button labels drift, so describe the destination as well as the label;
- **how they will know it worked** — the observable result, not an assumption of success;
- **what to send back**, and in what form;
- **what it unblocks**, so the task has a visible reason.

**Ask at the moment of need, and not before.** This is a rule about timing, not only about content. A prerequisite is raised with the user **when the ticket that consumes it is being dispatched** — not when it is first identified, not as a to-do list assembled in advance, and not as a nudge to get ahead. An agent that front-loads requests hands the user a backlog of chores for work that may still be re-planned, and asks them to hold context they will have to rebuild anyway.

`planning/OWNER-TASKS.md` is the reference an **agent** consults to write that request. It is not a checklist for the user to work through, and pointing them at it is not a substitute for asking properly at the right time.

A ticket whose prerequisite is not yet satisfied moves to `blocked` with the reason stated (§5), the request goes out then, and every other ticket carries on. That is what the `blocked` state is for: an external dependency stalls one ticket, visibly, instead of being pre-empted by a standing chore list.

The only permitted exception is a prerequisite with a lead time longer than the work queue ahead of it — a paid membership, a hardware order, an approval with a review period. Raise those early, say plainly why that one is early, and do not bundle anything else with it.

**Never ask for a secret that is not needed.** Publishable/anon keys and project URLs are fine to hold. Database passwords and service-role keys are never requested, and if one is offered it is declined and not recorded.

This is not a courtesy. The most expensive decisions in the project this kit was extracted from — releasing an epic with an unrun test suite, reversing a Non-Goal, authorizing a review cycle past the bounce cap — were each made by someone relying entirely on how the trade-off was described to them. The quality of that description is a load-bearing part of the pipeline.

Optionally, you'll also want to read release notes at each epic boundary — they include **screenshots of every new surface** (in `planning/releases/E<n>/`), so you watch the app grow visually without touching developer tools. Occasionally the pipeline will also **request a decision or resource from you just-in-time**: identity choices like the app's bundle id and display name, an Apple developer account and any entitlements, and asset approvals (app icon, launch screen). These are asked when reached, never invented by an agent.

### Starting the pipeline

The `product-manager` agent always runs first. From a fresh session:

> "Run the product-manager on the foundation PRD" — or, if no feature PRDs exist yet, "have the PM decompose the master PRD into feature PRDs."

The main session acts as **conductor**: it dispatches each agent with the right tag lines, relays outputs onward, and records your confirmations. You don't need to know the tag syntax — just say which stage you want to run, or let the session continue the chain.

### The commands you'll actually type

Almost everything is run by agents. These are the ones a human uses directly:

```bash
# Where am I? — the fastest orientation
grep -E "Status:|status:" planning/boards/*.md   # epic + ticket states
tail -20 planning/.state/pipeline.log            # what just happened
tail -20 CHANGELOG.md                            # why documents changed

# Are the sensors green? (safe to run any time)
bash scripts/sensors.sh

# Record your confirmation of a PRD (unblocks Gate 1)
python3 scripts/advance-status.py confirm <prd-key>

# Override a stopped pipeline after you've made the call
python3 scripts/advance-status.py <target> <status> --escalated

# A validation you can't run right now (e.g. no disk for the device suite):
# record a temporary pass and move on; it stays visible until re-verified
python3 scripts/advance-status.py defer E2 "device suite needs disk space"
python3 scripts/advance-status.py undefer E2     # once it has actually run
```

Deferrals are temporary passes, not waivers: they appear in `status.py` and the
release note, and the pipeline re-raises them **only when the stage that
consumes them is being coded** — you are never handed the chore early.

PRD keys are filename stems: `planning/prds/03-core-flows.md` → `03-core-flows`; the master `docs/PRD.md` → `master`. Feature PRDs are numbered in build order (`01-` … `07-`), so the filename tells you both what it is and when it ships.

### Reading the state

The feature boards in `planning/boards/` are the single source of truth for progress (`planning/BOARD.md` indexes them). An epic's `Status:` tells you exactly where it is, and because statuses only advance on *verified evidence*, you can trust them:

```
draft → planned → plan-approved → building → qa → released
```

If you open a stale session or come back tomorrow, you lose nothing: anything at `building` is by definition unverified (re-run sensors to find out where it really is), and anything at or before `plan-approved` resumes from its documents alone.

### When something goes wrong

| Symptom | What it means | What to do |
|---|---|---|
| `PIPELINE GATE: …` on a dispatch | An agent tried to run out of order | Read the reason — it names the missing precondition. Usually a step was skipped. |
| `BOARD PROTECTION: …` | Something tried to hand-edit a status | Correct: statuses move only via `advance-status.py` |
| "has bounced 2 times on disagreement — rework is capped" | Author and reviewer disagree twice about the same thing | The pipeline is asking for your judgment. Whoever escalates must explain it per §2.1 — plainly, with options and costs. Decide, then re-run with `--escalated` |
| "has bounced 3 times in total — the review is not converging" | Every round finds something real and new — the artifact is too big to review in one pass, or its spec kept changing underneath the gate | Usually: split the epic into sub-epics (E2a, E2b) and re-plan the parts. Alternatively authorize one final scoped round with `--escalated` |
| `PRD FREEZE: …` on a PRD edit | Something tried to edit a PRD while its epic's Gate 2 review is open | If the change is needed now: `advance-status.py suspend <prd>`, batch every PRD change at once, `resume`, then one plan revision + one re-review. If it can wait, note it on the board |
| `lint-plan` findings on `plan-approved` | The plan makes a claim about the code that isn't true | Mechanical and cheap. The engineer fixes them; no decision needed from you |
| The engineer stalls mid-build | Possible hang | The session stops it, inspects the feature branch for partial commits, and resumes from the last committed ticket |
| Sensors red on a ticket | A real regression | The engineer resolves it before that ticket reaches `built` — this is the protocol working |

### What it costs

The whole pipeline runs on **one model, Opus 5.5** — no routing decision, no tiering. The token and time savings come from *fewer agents*, not a cheaper model: the old planner and two builders are one **engineer** that plans and builds in a single context, serially, so nothing is re-derived from cold across a handoff. Expensive adversarial review still happens at its two gates per epic, and small work skips a review *round* via the flash/patch lanes (§5) — never an evidence gate.

---

## 3. The pipeline at a glance

Every epic moves through exactly this sequence. Each arrow is a real handoff with a machine-checked precondition, not a suggestion.

```
product-manager        FIRST: create the feature's branch — git switch -c
                       feature/<prd-key> off main. Nothing about a feature is
                       ever committed to main, documents included.
                       THEN: REVIEW an existing PRD (or CREATE one), clarify
                       inconsistencies, summarize requirements to the USER →
                       user confirms → session (conductor) records it
                       (advance-status.py confirm <prd>)
→ adversarial-reviewer Gate 1: PRD review (dispatch hook-blocked until the confirmation
                       record exists). BLOCKING findings bounce back (bounce-counted);
                       APPROVED is recorded (advance-status.py gate1 <prd> approved)
→ product-manager      fix findings; draft epics + tickets onto the feature
                       board planning/boards/<prd-key>.md              [epic: draft]
→ engineer (plan)      Phase A: build plan — design, interface contracts,
                       dependency graph, T0 ticket                         [epic: planned]
→ adversarial-reviewer Gate 2: plan review + writes acceptance tests to
                       planning/tests/<epic>.md                            [epic: plan-approved]
→ engineer (build)     Phase B/C: revise per findings, then build every
                       ticket serially on the feature branch — T0 first,
                       acceptance tests + sensors green per ticket,
                       committing a working increment each                 [tickets: built]
                                                                           [epic: qa]
→ qa-engineer          independent re-verification + own whole-app suite
                       + pipeline-compliance check                         [epic: released
                                                                             or failed-qa]
```

### A worked example

Take a feature `03-core-flows` (the app's main screen and its create/edit flows). What actually happens:

1. **PM** creates `feature/03-core-flows` off `main` — its first act, before it opens a single document — then drafts `planning/prds/03-core-flows.md` and ends with a plain summary of what the feature builds, in words the owner can confirm. It flags nothing costly here.
2. **You** confirm. The session (conductor) runs `advance-status.py confirm 03-core-flows`, writing a record into `gates.json`.
3. **Reviewer (Gate 1)** now unblocks — before your confirmation, the dispatch hook would have denied it. It checks the PRD against the master and siblings, then records `gate1 03-core-flows approved`.
4. **PM** drafts epic `E2` with tickets `T0`–`T5` onto `planning/boards/03-core-flows.md`. New epics may only be inserted at `Status: draft`; the board hook rejects anything pre-advanced.
5. **Engineer (Phase A)** writes the build plan: the core model shapes, the store method signatures the screen tickets will code against, the dependency graph, and T0. Sets `E2 planned`.
6. **Reviewer (Gate 2)** reviews the plan and writes the acceptance-test skeletons to `test/acceptance/E2/` (indexed in `planning/tests/E2.md`) — derived from the *PRD*, not the plan. Sets `E2 plan-approved`. The script refuses this transition if the index file doesn't exist.
7. **Engineer (Phase C)** sets `E2 building`, builds `T0` first (wiring every acceptance case as a *failing* test — the recorded red run), then each remaining ticket in dependency order on the feature branch, committing a working increment per ticket.
8. Per ticket the engineer runs `sensors.sh` + that ticket's acceptance cases to green and reports verbatim sensor output — prose like "all green" is a compliance failure. `advance-status.py E2-T<n> built` re-runs sensors itself as evidence. When all tickets are built and the full suite is green, it sets `E2 qa`.
9. **QA** re-runs everything independently, spot-checks that today's green was genuinely red before the ticket (via git history), runs its own whole-app suite derived from a *different* source, runs the compliance checks, and either releases or fails the epic back.

Note what's load-bearing: at step 6 the tests exist before any code, and the engineer can never author or weaken them.

### The conductor (this session)

There is no separate orchestrator agent. **The main Claude session is the conductor**, with an owner-granted mandate in three parts:

- **The dispatcher.** It alone decides which epic starts work, in what order, and when anything resumes after a gap. The engineer designs and builds *within* the epic it is handed; it does not start epics.
- **The enforcer.** Pacing (one epic stream at a time; the engineer builds its tickets serially), salvage-before-restart, evidence gates, and mechanical holds. Restraint is half the mandate: every expensive failure comes from work starting too eagerly or too wide.
- **The owner's single voice.** All pipeline communication to and from the owner flows through it — status, findings, §2.1 decision requests — with two duties the monopoly implies: bad news is never filtered, and the owner's answers are relayed unreinterpreted. The conductor logs its owner reports as actor `orchestrator`, which is what the §9 compliance audit checks.

The conductor records the owner's confirmation (`advance-status.py confirm <prd-key>`) after they reply, but does not edit pipeline documents, advance statuses outside the sanctioned paths, or substitute judgment for a gate — the hooks hold it to the same sequence as every agent.

**Lanes do not overlap (owner ruling).** The bar-setter (reviewer) never builds; the engineer builds but never edits the reviewer's tests; the verifier (QA) never fixes; the conductor never does the work it supervises. A mid-build ruling on the reviewer's own artifact is handled by the conductor summoning the reviewer outside the formal gates.

---

## 4. The agents (`.claude/agents/`)

| Agent | Model | Role | May not |
|---|---|---|---|
| product-manager | claude-opus-5-5 | **Creates the feature's branch `feature/<prd-key>` as its first act** — every later stage inherits it; owns every PRD as a living document; drafts epics/tickets; ends every PRD pass with a requirements summary the **user must confirm** | Commit anything about a feature to `main`; advance past user confirmation |
| adversarial-reviewer | claude-opus-5-5 | The two gates. Gate 1: PRD review. Gate 2: build-plan review + authors the epic's acceptance tests. Findings are BLOCKING (bounce) or NON-BLOCKING (logged) | Rewrite documents (authors fix their own); bounce for taste |
| engineer | claude-opus-5-5 | **Plans AND builds the epic** — build plan, interface contracts, dependency graph, T0; then builds every ticket serially (backend + frontend) on the feature branch, runs the acceptance tests + sensors to green, hands to QA | Dispatch its own build before Gate 2 (hook-blocked); author or weaken the reviewer's acceptance tests; edit the harness on a feature branch |
| qa-engineer | claude-opus-5-5 | Independent re-verification, its own whole-app suite, pipeline-compliance check, release/fail decision | Fix application code; trust anything it didn't run |

**One model, one builder, no routing.** The whole pipeline runs on **Opus 5.5** (owner ruling: fastest + most token-efficient) — there is no opus/sonnet tiering and no per-ticket model decision. The old planner and the two domain builders are collapsed into one **engineer** that plans and builds the epic in a single context, serially, committing a working increment per ticket. Fewer agent spawns means less context re-derived from cold, which is where the token cost lived; the evidence gates (acceptance tests, sensors, independent QA) are kept intact because this is a safety-critical alarm app. The **session itself is the conductor** (the old orchestrator role): it starts epics, relays the owner's decisions per §2.1, records confirmations, and logs as actor `orchestrator` so the compliance audit (§9, check 6) still holds. The dispatch-gate hook gates the engineer by name: an `EPIC:`-only prompt is a plan dispatch (needs the source PRD Gate-1-approved, unforked), and a prompt also naming a `TICKET:` is a build dispatch (needs the epic plan-approved/building + its tests file, and moves the ticket to `building` in the same act).

---

## 5. The status state machine

All pipeline state lives on the feature boards — `planning/boards/<prd-key>.md`, one per feature PRD — as `Status:` (epic) and `status:` (ticket) fields. `planning/BOARD.md` is the index and holds no statuses of its own. `scripts/boards.py` is the one definition of where a status may live; the status script and both hooks resolve through it, so a new feature board is found and protected with no machinery change. Statuses are the machine-readable truth the hooks gate on, so they only move through `scripts/advance-status.py` — never by direct edit.

```
epic:    draft → planned → plan-approved → building → qa → released
                                                       qa → failed-qa → building | planned
ticket:  planned → building → built          (built is terminal)
         planned | building → blocked → planned | building     (needs a reason)
```

**A defect in already-merged work never reopens its ticket.** It becomes a new
ticket in the epic currently being planned. That is already this project's
practice, and it is the
rule: a closed epic's board is history and stays immutable, while the repair is
scheduled where the work actually is. An epic that changes released code says so
in its `<!-- contract-changes: … -->` declaration, which is what makes the repair
visible to the linter and to the reviewer.

**A released epic's detail is archived off the board.** At release, qa-engineer
moves the epic's ticket specs, build-plan revisions and superseded QA history —
verbatim, statuses and release notes staying put — to
`planning/releases/E<n>/board-archive.md`, leaving a pointer. Reason: boards ride
in dispatch prompts, and a closed epic's 600-line build plan is pure token cost
for every later agent that opens the file (board 01 was 840 lines, 76% of it a
released epic's plan). "History stays immutable" means unforgeable, not
carried in working documents forever — the archive file is the same bytes in a
cheaper place.

`blocked` is for work stopped by something outside the pipeline — a credential,
a paid membership, a dashboard setting only the user can change. Without it such
a ticket sits in `planned` looking exactly like work that is ready to start, and
the board reports capacity that does not exist.

Transitions that assert "work is done" require evidence, checked by the script itself:

| Transition | Evidence required |
|---|---|
| planned → plan-approved (epic) | `planning/tests/<epic>.md` exists (Gate 2 actually produced tests), `scripts/lint-plan.py` is clean, **and static analysis of `test/acceptance/<epic>/` is clean** — the reviewer's own skeletons must compile. Scoped to that epic's directory, so one reviewer is never blocked by another's red files. Added after 45 skeletons naming undeclared symbols turned the tree red and blocked every epic from recording a merge for twenty minutes: the reviewer authored the artifacts *and* recorded its own verdict, the last place in the pipeline where an agent marked its own homework. Fixtures: `scripts/tests/test_skeleton_gate.py` |
| building → built (ticket) | `planning/worklogs/<ticket>.md` exists and is filled (the engineer's work-log template: what changed per file, decisions, verification — recording is a template, not a one-liner), **and** `scripts/sensors.sh` runs green — the full suite, deliberately. `--quick` exists for iterating mid-ticket, never for a gate |
| building → qa (epic) | `scripts/sensors.sh` runs green |
| planned/building → blocked | a stated reason naming the external blocker |
| failed-qa → building/planned | fewer than 2 recorded **disagreement** bounces, else `--escalated` (user approval) |

**Sub-epics.** An epic over ~8 tickets (enforced by `lint-plan.py` L6) is split,
not reviewed forever: `E2a`, `E2b` — legal ids everywhere — drafted with
`scripts/draft-epic.py`, which appends to the feature's existing board. Each
sub-epic has its own build plan, Gate 2, tests file and T0, with a **one-way**
dependency between parts. **Every later part declares its seam** — the
interfaces it needs from its predecessor, on the board (`<!-- seam: needs
from E2a: AuthSession, login() -->`; linter rule L7) — and the reviewer
writes **seam-crossing acceptance cases** against that list, indexed to the
later part's T0, so the ground between fragments is tested first-class
instead of waiting for QA's boundary pass. `<!-- size-waiver: <reason> -->` on the board is the
deliberate exception.

**Gate-2 convergence rules** (born from one epic's eight review rounds): (1) the reviewer's
round 1 is exhaustive, re-reviews are delta-only; (2) the PRD freezes while
Gate 2 is open (`scripts/hooks/freeze_prd.py`) — a needed PRD change goes
through `suspend` → batch all changes → `resume` → one revision → one
re-review; (3) 2 disagreement or 3 total bounces stop the pipeline.

**The light path.** `plan-approved --light` skips the adversarial review of the
*plan* for an epic that declares `contract-changes: none` and has five tickets
or fewer — where the round-trip can cost more than the work. Acceptance tests
and the linter are still required.

**The flash lane — small work at full quality.** Small changes and small
reversals ride a micro-epic (≤5 tickets, `contract-changes: none`) through the
light path, with the reviewer's `APPROVED PENDING EDITS` closing small findings
without another round. Never skipped at any size: user confirmation when
requirements change, acceptance tests, `lint-plan.py`, sensors green, QA's
independent re-verification. The lane removes review *rounds*, never
*evidence*. A reversal of merged work stays a new ticket (§5), through this
lane.

**The patch lane — the flash lane at its floor.** A defect fix or cosmetic
change that is genuinely one ticket (`contract-changes: none`, one ticket plus
its T0) does not pay for a full build plan: its plan is a fixed one-paragraph
template on the board — *what changes, the files touched, how the acceptance
case will prove it*. It rides `--light` past the Gate-2 round; the reviewer
still authors the acceptance case (one is usually enough), and nothing
downstream changes — linter, sensors green, QA's independent re-verification.
Open it with one command — `python3 scripts/draft-patch.py <prd-key> E<n> "<title>" "<what changes>" --agent backend|frontend --files "..."` — which writes the whole shape (entry states, `contract-changes: none`, T0 + the fix ticket with its files, the plan paragraph), lint-clean. The lane exists so a typo fix costs minutes of process, not an hour; the moment a "patch" needs a second ticket or touches a contract, it is not a patch and takes the flash lane or the full path.

**Trivia batches.** Cosmetic nits with no behavior change do not each buy a
lane of their own: they accumulate under a `## Trivia` heading on the relevant
feature board, and ship either as one patch-lane ticket when the list
justifies the trip, or folded into the next epic that touches those files —
whichever comes first. An item that sits there across two releases is
escalated to the owner as "worth doing or worth deleting," never carried
silently forever.

Because a status can only advance on verified evidence, **crash recovery is free**: on any session resume, anything sitting at `building` is by definition unverified — re-run `scripts/sensors.sh` and the epic's acceptance slice to decide where it really is. Anything at or before `plan-approved` resumes from its documents alone.

---

## 6. Mechanical enforcement — hooks and scripts

Prose instructions tell agents what to do; hooks and scripts make violations
*fail* instead of depending on memory. The full detail — every hook, every
script, the "who calls what" table, and the fail-closed error handling — lives in
its own reference:

**→ `WORKFLOW-ENFORCEMENT.md`**

At a glance, the machinery is:

- **`gate_dispatch.py`** (PreToolUse on Agent) — gates every subagent spawn; no agent runs out of order.
- **`protect_board.py`** (PreToolUse on Edit/Write) — statuses move only via the script, never by hand-edit.
- **`advance-status.py`** — the only sanctioned status mutation; enforces the state machine, evidence gates, and bounce caps.
- **`dependents.py`** — enumerate what depends on a symbol before changing it.
- **`lint-plan.py`** — the cheap factual sensor (L2–L8) before the expensive review.
- **`merge-ticket.sh`** — merge + record as one resumable act.
- **`draft-epic.py`** — create a board the gates can see.
- **`sensors.sh`** — the single computational-sensor entry point; "green" means one thing everywhere.
- **`freeze_prd.py`** / **`prd_consistency.py`** — Gate-2 freeze and PRD alignment/CHANGELOG auto-logging.
- **`changelog.sh`** + **`plog.sh`** — standardised document history and audit log.

---

## 7. Serial build on the feature branch

The pipeline builds with **one engineer, serially** — no worktrees, no parallel instances, no cross-builder merge. For a solo app on one model this is both the fastest and the most token-efficient shape: parallelism buys wall-clock at the cost of extra agent spawns (each re-deriving context from cold) and a whole merge/collision failure class, and buys nothing in tokens.

The engineer works directly on `feature/<prd-key>`:

1. It builds `T0` first (the reviewer's acceptance skeletons wired to a recorded red run), then each remaining ticket in dependency order.
2. Per ticket: implement only that ticket's named files, run `scripts/sensors.sh` + that ticket's acceptance cases to green, write the work log, then `advance-status.py <ticket> built` (which re-runs sensors as evidence). **Commit a working increment per ticket** with the ticket id as the commit scope — a death with commits costs minutes, without them the session.
3. When every ticket is `built` and the full acceptance suite is green, `advance-status.py E<n> qa`.

Because there is a single writer in a single tree, logical divergence between tickets cannot arise from parallelism; the remaining risk — a later ticket mis-using an earlier ticket's interface — is caught by the shared Swift types at compile time (`swift build -Xswiftc -warnings-as-errors`) and by the acceptance suite on each `built`. Collisions as merge conflicts simply do not occur.

---

## 8. Git strategy — branches, commits, merges

Branch topology, the five merge-to-`main` rules, commit format, the who-does-what
table, and the full rule set live in their own reference:

**→ `GIT.md`**

The essentials:

- **One planning branch per feature** (`feature/<prd-key>`, created by product-manager as its first act) and **one build branch per stage** (`feature/<prd-key>-<epic>`, cut by `scripts/start-stage.sh` when the epic moves to `building`; owner ruling 2026-10-24). The engineer builds every ticket on the stage branch, one commit per ticket — no ticket branches, no worktrees. At release the stage branch is pushed, merged to `main`, `main` pushed, and `main` merged back into the planning branch.
- **`main` is always releasable** — only released features and infrastructure land there.
- **Merge the day you release, never batch;** pull `main` into the feature branch at every epic boundary and resolve there, never while merging *into* `main`.
- **The harness changes on `main` only** (`scripts/`, hooks, `WORKFLOW.md`, `WORKFLOW-ENFORCEMENT.md`, `GIT.md`, HARNESS/BOARD, master PRD); features receive it, never edit it.
- **Nothing is pushed until release** (one exception: a device-check branch), and only qa-engineer pushes — `guard_push.py` refuses ad-hoc `main` pushes and all force-pushes.
- **Conventional Commits, ticket id as scope, no AI attribution;** `guard_commit_detail.py` refuses a commit that under-records its files.

---

## 9. Testing discipline — four layers

1. **Acceptance tests (feedforward spec).** Written by adversarial-reviewer at Gate 2 as **executable Swift skeletons** under `test/acceptance/<epic>/`, derived from the PRD — never from the plan's implementation choices — with `planning/tests/<epic>.md` as a thin index (id, behavior, ticket, file). Coverage is **risk-based**: PRD-named behaviors (correct wake station, nudge timing, same-line reachability, missed-stop recovery), data-integrity holes, lifecycle edges — not cosmetics; the smallest suite that catches an expensive defect.
2. **T0 — land the skeletons.** Every epic's first ticket is `E<n>-T0: make the reviewer's skeletons compile and record the red run`. All other tickets depend on T0 and *inherit* these tests as their done-bar — the engineer never authors its own acceptance bar, which kills the "write a test that can't fail" failure mode. T0's recorded red run is what makes every later green a true red-to-green transition. *(The foundation epic carves out one exception: its T0 also scaffolds the SPM workspace, because no test runner exists until it does — see HARNESS.md.)*
3. **qa-suite.md (independent blind-spot check).** qa-engineer maintains its own whole-app suite derived from the master PRD's journeys and the design prototype — deliberately *not* from the per-epic test files, because two suites derived from the same document share the same blind spots. Covers cross-epic interactions and the seams between concurrently-built tickets. Runs at every epic boundary.

4. **Device / UI suite — XCUITest (does the assembled app actually run?).** Layers 1–3 all execute headless (the engine replays recorded sensor logs with no device) — they prove the *logic* is right, never that the product launches and works on a real iPhone. This layer drives the real app (tap, force-quit, relaunch, gestures, the slide-to-stop alarm, the Live Activity on the Lock Screen) and is the only thing exercising real app lifecycle, on-device storage, background location/motion, and navigation. Run by **qa-engineer only, once per feature boundary** — the whole PRD, not each sub-epic (owner ruling) — under `scripts/build-lock.sh`. Deliberately kept **out of `sensors.sh`**: it is slow and needs the owner's iPhone 17 Pro (no simulator — owner ruling; 03 alone runs on one iOS simulator, its phone checks deferred to 04 — owner, 2026-10-30), so the engineer keeps a fast headless per-ticket loop while the assembled product still gets proven once per feature. NapStop has no backend, so there is no staging project — R1 (alarm over silent) is a phone-only ticket in feature 04; R2 underground accuracy and battery are recorded as deferrals, re-verified from shared ride recordings (PRD §8), not automated here.

Passing tests prove the code *works*; they say nothing about whether it is code you can live with. So qa-engineer also runs a **code-quality rating** at each epic boundary: it invokes the `cook` skill with a summary of what the epic touched, gets back the compiled Swift/SwiftUI standards for exactly that surface, and rates the merged diff against them — including **comprehensibility for a non-technical reader**, since the project owner reads this code to understand the product. Findings follow the reviewer's discipline: correctness, data-loss, security, boundary violations, and missing file headers are **BLOCKING**; naming, structure, idiom, and comment polish are **NON-BLOCKING** and recorded for the next cycle. Quality opinions never block a release on taste; defects always do.

**Cook before any code activity (owner ruling, 2026-10-23).** Every agent loads the standards from `cook` *before* it writes, fixes, reviews, audits or rates code — the engineer per ticket and per fix, the reviewer before writing acceptance-test skeletons or auditing shipped code, qa-engineer before verifying and rating. So the rating measures against the rules the builder was given, not QA's preferences discovered after the fact. Enforced by `scripts/hooks/require_cook.py` (WORKFLOW-ENFORCEMENT.md).

On top of these, qa-engineer runs the **pipeline-compliance check** each epic boundary — the pipeline testing itself, all six items mechanical:

1. Every engineer report contains verbatim sensor output (not "all green" prose).
2. Every status at/after `built` has matching sensor evidence.
3. Every PRD edit in the epic has a corresponding CHANGELOG.md entry under that date (a missing line means the auto-logging hook failed; a line still reading `hook · … · document updated` for a substantive change means the agent never recorded its reasoning).
4. `planning/tests/<epic>.md` predates the first build dispatch (git log).
5. No merged commit touches files outside its ticket's declared scope (git log --stat vs the plan).
6. Every stop reached the owner: each `bounce`, `hold`, `hold-override`, and `failed-qa` in the log has a later `orchestrator|report|` line for the same ref (`scripts/owner-digest.py --audit <epic>`). The single-voice monopoly (§3) is only safe while it is audited — this is the audit.

Compliance failures are process bugs: they go in HARNESS.md's escalation table and produce a new guide or sensor, so the third occurrence is impossible.

---

## 10. Token-efficiency conventions

- **One model, fewer agents.** The whole pipeline runs on Opus 5.5 with no routing; the old planner and two builders are one engineer, so the token cost of re-deriving context across handoffs is gone. Expensive adversarial review still happens at its two gates per epic.
- **Build in self-contained slices.** The engineer builds from the ticket spec, the plan's interface contracts, that ticket's acceptance cases, and the PRD sections quoted inline — a missing input is a spec gap to report, not licence to wander the planning tree re-reading long documents.
- **One canonical copy of everything.** The pipeline is specified here and referenced elsewhere; sensor commands live only in `sensors.sh`; project rules live only in HARNESS.md; document history lives only in CHANGELOG.md. Duplication is what makes documents drift and what makes every agent pay twice to read the same thing.
- **PM reads siblings surgically.** When reviewing a PRD, product-manager reads the target and the master in full but greps sibling PRDs' dependency/decision sections for the topic at hand instead of reading all of them.
- **Statuses make resumption cheap.** A new session reads the feature boards' status fields and knows exactly what is verified-done without re-reading transcripts or re-verifying released work.

---

## 11. Porting this workflow to another project

Everything project-specific is quarantined in two places — HARNESS.md's project-rules/sensor sections and the PRDs themselves. The roles, gates, state machine, hooks, and scripts are generic. To reuse:

1. Copy `.claude/agents/`, `.claude/settings.json`, `scripts/`, and this file.
2. Create empty skeletons of `planning/BOARD.md` (header + status-table + ticket-format sections) and the `planning/boards/` directory, `planning/HARNESS.md`, and `CHANGELOG.md`.
3. Fill in, for the new stack: HARNESS.md's **project rules** (language, conventions, architectural boundaries), the **sensor commands** inside `scripts/sensors.sh`, and the **structural checks** (the fail-hard architecture rules).
4. Point the pipeline at the new master PRD (`docs/PRD.md`) and start it: product-manager runs first, always.

The state machine, hooks, bounce cap, serial-build protocol, T0 convention, and compliance checklist need no changes — they are the reusable core.
