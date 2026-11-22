#!/usr/bin/env python3
# STACK ADAPTER — this file is written for a specific toolchain and is kept
# as a worked example. Rewrite the toolchain-specific parts for your stack;
# the structure (what it checks and why it fails closed) is the reusable part.
# KEEP if your owner pastes SQL into a dashboard by hand; ADAPT the folder
# via HARNESS_SQL_DIR; DELETE if no such workflow exists (then remove the
# sensor row naming it).
"""SQL in this repo must survive the only runner it will ever have.

Run: python3 scripts/tests/test_sql_portability.py

Every other artefact here has a sensor. Dart has `dart analyze` and the suite;
the board has hooks and fixtures; the harness has its own fixtures. SQL had
none — it is written by a builder that deliberately holds no database
credential, and it is executed for the first time by the project owner pasting
it into the Supabase dashboard. So the *owner* was the sensor, and a mistake
cost them a manual round-trip.

This is the cheapest layer that can catch the class of mistake that actually
happened: `verify_rls.sql` opened `begin;`, created a temporary table, and
expected both to still be there many statements later. That holds under `psql`.
It does not hold in the Supabase dashboard, which reaches Postgres through a
connection pooler — statements are not guaranteed to share a session, so a
session-scoped temporary table can vanish between them. The script failed on its
first line of real work with `relation "_rls_check" does not exist`.

It cannot catch a policy that is subtly wrong. Only executing the SQL can do
that — deferred work for a local database runner. This check
closes the portability class today, with nothing to install.
"""
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(os.path.dirname(HERE))
# STACK: the folder your hand-applied SQL lives in (env-overridable).
SQL_DIR = os.path.join(ROOT, os.environ.get("HARNESS_SQL_DIR", "supabase"))

# Each rule is (name, regex, why it breaks, what to do instead).
RULES = [
    ("temporary table",
     re.compile(r"^\s*create\s+(temp|temporary)\s+table", re.I | re.M),
     "a temporary table is session-scoped, and the dashboard's pooler does not "
     "guarantee later statements run in the same session",
     "collect results inside a single statement — e.g. a function that returns "
     "a table, called once — or use a regular table you drop explicitly"),

    ("statement-spanning transaction",
     re.compile(r"^\s*(begin|start\s+transaction)\s*;", re.I | re.M),
     "an explicit transaction opened at the top of a pasted script may not span "
     "the statements that follow it, so neither its atomicity nor its rollback "
     "can be relied on",
     "make each statement independently valid, and clean up explicitly rather "
     "than by rolling back"),

    ("cleanup by rollback",
     re.compile(r"^\s*rollback\s*;", re.I | re.M),
     "a script that removes its own test data by rolling back is only as safe as "
     "the transaction it assumed — if that assumption fails, the data stays",
     "delete what you inserted, by statement, and assert it is gone"),
]


def scan(text):
    """Return [(rule_name, line_no, why, instead)] for one file's contents."""
    found = []
    for name, pattern, why, instead in RULES:
        for m in pattern.finditer(text):
            found.append((name, text[:m.start()].count("\n") + 1, why, instead))
    return sorted(found, key=lambda f: f[1])


def sql_files():
    if not os.path.isdir(SQL_DIR):
        return []
    out = []
    for dirpath, _dirs, files in os.walk(SQL_DIR):
        for f in files:
            if f.endswith(".sql"):
                out.append(os.path.join(dirpath, f))
    return sorted(out)


# ---------------------------------------------------------------- self-tests

FIXTURES = [
    ("the real bug: temp table inside a spanning transaction",
     "begin;\ncreate temporary table _rls_check (seq int) on commit drop;\n"
     "insert into _rls_check values (1);\nrollback;\n",
     ["temporary table", "statement-spanning transaction", "cleanup by rollback"]),

    ("a clean migration is not flagged",
     "create table if not exists public.tasks (id uuid primary key);\n"
     "alter table public.tasks enable row level security;\n"
     "create policy tasks_select_own on public.tasks for select using (true);\n",
     []),

    ("a function returning a table is the sanctioned shape",
     "create or replace function public._verify() returns table(name text, result text)\n"
     "language plpgsql as $$\nbegin\n  return query select 'x'::text, 'PASS'::text;\nend;\n$$;\n"
     "select * from public._verify();\n",
     []),

    ("BEGIN inside a plpgsql body is not a transaction and must not be flagged",
     "do $$\nbegin\n  perform 1;\nend;\n$$;\n",
     []),

    ("case does not matter",
     "BEGIN;\nCREATE TEMP TABLE t (a int);\nROLLBACK;\n",
     ["temporary table", "statement-spanning transaction", "cleanup by rollback"]),
]


def self_test():
    failures = []
    for name, sql, expected in FIXTURES:
        got = sorted({f[0] for f in scan(sql)})
        ok = got == sorted(expected)
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
        if not ok:
            failures.append(f"{name}: expected {sorted(expected)}, got {got}")
    return failures


def main():
    print("SQL portability — self-tests")
    failures = self_test()
    if failures:
        print(f"\nchecker is broken ({len(failures)}):", *failures, sep="\n  ", file=sys.stderr)
        sys.exit(1)

    files = sql_files()
    print(f"\nSQL portability — scanning {len(files)} file(s) under supabase/")
    violations = 0
    for path in files:
        with open(path, encoding="utf-8") as f:
            found = scan(f.read())
        rel = os.path.relpath(path, ROOT)
        if not found:
            print(f"  PASS  {rel}")
            continue
        violations += len(found)
        for rule, line, why, instead in found:
            print(f"  FAIL  {rel}:{line}  {rule}")
            print(f"          why:     {why}")
            print(f"          instead: {instead}")

    if violations:
        print(f"\n{violations} portability violation(s). This SQL is executed by the project "
              f"owner\npasting it into the Supabase dashboard — the only sanctioned runner. A "
              f"script\nthat needs psql semantics is not a deliverable.", file=sys.stderr)
        sys.exit(1)
    print(f"\nall SQL is portable to the dashboard runner")


if __name__ == "__main__":
    main()
