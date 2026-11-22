---
name: cook
description: React, Next.js, Flutter, Swift, iOS, macOS, TypeScript, Node.js, SQL, PostgreSQL, Supabase, GraphQL and CSS coding standards for refactor, audit, bug fix, feature and code review work — this keyword-driven orchestrator receives a code-task summary from the invoking agent, extracts keywords, matches them against the global concern index and the relevant domain indexes, loads only the matched rules, and returns a single compiled standards payload.
metadata:
  triggers:
    files:
      - '**/*.ts'
      - '**/*.tsx'
      - '**/*.js'
      - '**/*.jsx'
      - '**/*.cjs'
      - 'server.{ts,js,mjs,cjs}'
      - 'app.{ts,js,mjs,cjs}'
      - '**/*.server.{ts,js,mjs,cjs}'
      - '**/*.dart'
      - '**/*.sql'
      - '**/*.graphql'
      - 'supabase/**'
    keywords:
      - audit
      - refactor
      - bug
      - feature
      - frontend
      - backend
      - full-stack
      - critique
      - regression
      - diff
      - react
      - nextjs
      - next.js
      - flutter
      - graphql
      - typescript
      - node
      - nodejs
      - node.js
      - dart
      - supabase
      - prisma
      - apollo
      - migration
      - schema
      - auth
      - api
      - endpoint
      - component
      - hook
      - resolver
---

# Cook Orchestrator

## Fast path — use this first when the project lists its standards

If `.claude/kit.json` has a non-empty `standards` list (set once at project
setup), do **not** read the protocol files. Run one command and read its output:

```
python3 .claude/skills/cook/scripts/cook_quick.py --task "<one-line task>" --files <the ticket's files>
```

Then Read the `path` it prints — the must-follow (P0) rules for the stack, plus
the few refs this task needs. Open a ref from its "Read only if the work needs
it" list only when the work actually touches that area. That's the whole step.

Use the full protocol below only when there is no `standards` list, or the
invocation asks for an audit or a specific flag.

## Full protocol

Cook is the single entry point for standards. It does not hold rules of its own — it detects what a task touches and composes a payload from the rule libraries under `standards/`. There are no mode flags (`--frontend` / `--backend` / `--full-stack`); layer concerns are matched by keyword, so a task that touches both UI and server simply matches concerns and domains from both sides.

**Before doing anything, read [`refs/protocol-cook.md`](refs/protocol-cook.md) and follow it exactly.** It holds the mode branch table and the default (auto) protocol; when the invocation carries flags or prose it will direct you to [`refs/protocol-explicit.md`](refs/protocol-explicit.md). Do not act on this skill without it; the protocol is mandatory, not a reference aside.
