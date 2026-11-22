#!/usr/bin/env python3
"""PreToolUse hook on Bash: an epic-scoped commit must land on its own
feature's branch.

Why: E3a/E3b (feature 03-core-flows) were built commit-by-commit onto
feature/02-accounts, interleaved with E2a work. That cost a QA
merge-hold (E2a could not release to main because the branch carried
unreleased E3 work) and, earlier, a forked PRD that lost Gate-1 owner
decisions. The rule "features live on feature/<prd-key>" existed the whole
time — this hook makes it physical, like the board protections.

Mechanics: a commit whose message carries a Conventional-Commits scope of
E<n>… (e.g. "✨ feat(E3a-T2): …") maps its epic number to the feature board
planning/boards/<nn>-*.md, whose filename stem is the PRD key, whose branch
is feature/<prd-key>. The check fires only on feature/* branches: builder
worktrees (worktree-agent-*), chore/*, and main are out of scope — worktree
branches inherit their epic's feature branch at merge time, where the
planner's merge commit is checked instead.

Previously grandfathered, now expired: E3 commits on feature/02-accounts
were allowed while the histories were already interleaved and the owner had
chosen batch release over rewriting a branch a live session was working on.
03-core-flows released and both features merged to main once, so the
exception was removed the same day, as its own note required. The rule is now
unconditional — which is the point: an exemption that outlives its reason is
indistinguishable from the rule not existing.

Second rule, same hook: **an acceptance test may not be edited without a
recorded ruling.** The bar a builder is judged against is written by the
reviewer, and whoever implements the code never gets to move it. In practice
the edits that happen are not assertion changes but *arrangement* repairs — a
missing pumped frame, a stale fixture — and those are often genuinely correct.
The problem is not the edit, it is the edit nobody wrote down: E3b's T3 and T5
both restructured arrangements silently, while comparable calls at T1 and T6
were recorded as rulings R9 and R10. R10 could be audited precisely because it
was recorded; the other two could not (qa-engineer, once). So a commit
that touches `test/acceptance/` must either be the epic's T0 (whose whole job
is landing those files) or name a ruling in its message.

This deliberately does not try to judge whether the edit weakens the bar — a
hook cannot tell. It only insists the call is visible, so a human can. One
Corrected once (ruling R11's aftermath). The rule above read the *Bash
command string* for the epic scope and the ruling label, and returned before
looking at anything when it found neither. `git commit -m "…"` puts the message
in the command; `git commit -F <file>` does not — so with `-F` the rule saw no
scope, returned on its first line, and never looked at `test/acceptance/` at
all. That is how E6b-T4's `5855d684` added three new assertions to the
reviewer's bar unrecorded. Replaying all 160 acceptance-touching commits in
this repo's history: 52 denied with the message inline, 7 with it in a file.
Three changes: the message is now resolved from wherever git will read it and
an unresolvable one denies; the check starts from *what is staged* rather than
from what the message looks like, so an unscoped commit is judged too; and a
commit that only ADDS acceptance files is allowed, because landing the Gate-2
skeletons is authoring the bar, not moving it (the reviewer's own landing
commit was previously denied and had only ever passed through the same hole).

One narrow exception, added once: a ruling commit that *describes itself* as
the routine unpending (the R9-class shape) is making a purely mechanical
claim, and that claim is verified — every changed line must be exactly the
removal of a `tags: 'pending'` marker, standalone or inline, or the commit is
refused and the builder told to split it. A label that admitted any diff would
launder the edits the rule exists to surface.

Third rule, same hook: **a harness commit must land on `main`.** CLAUDE.md has
said "the harness changes on main only, features receive it" since the merge
strategy was written down — but the first rule above explicitly exempts
unscoped commits ("harness, docs and owner commits are outside the pipeline"),
so nothing ever checked this one. Once the orchestrator, the model
pinning and the roster watcher all landed as `chore(harness)` commits directly
on feature/02-accounts and sat there unmerged until the owner asked
whether they'd reached main. The rule was real; only the enforcement was
missing. A commit that stages a harness path (`.claude/agents/`, `WORKFLOW.md`,
`CLAUDE.md`, `scripts/`, `planning/HARNESS.md`) is refused unless HEAD is
`main` or a merge is in progress (`.git/MERGE_HEAD` exists) — a feature branch
receiving main's harness work by merging it in is exactly the sanctioned path,
not a violation of it.

Fails open on every internal error: a commit guard with a bug must not
block all committing.
"""
import glob
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cmdcwd  # noqa: E402  (a command's own cd / git -C)

# (epic number, branch) pairs allowed despite the mismatch. Empty by design —
# see the docstring for the one entry this ever held and why it is gone.
GRANDFATHERED: set[tuple[str, str]] = set()

SCOPE_RE = re.compile(r"\((E(\d+)[a-z]?(?:-T\d+)?)\)")

# The reviewer's territory: the executable bar, written before any builder runs.
ACCEPTANCE_DIR = os.path.join("test", "acceptance")
# "R10", "ruling R9" — a board ruling the reviewer can later ratify or reject.
RULING_RE = re.compile(r"\bR\d+\b")
# T0 lands the skeletons, so it is the one ticket that owns these files.
# Both scope shapes: the Conventional "(E6b-T0)" and the bare "E6b-T0:" prefix
# the E1 and early-E6b commits used. The bare form used to be allowed by
# accident — it matched no scope pattern, so the rule returned before it ever
# looked — which meant "E6b-T4: fix" got T0's free pass just by dropping the
# brackets. Recognised deliberately now, so the allowance is on merit.
T0_RE = re.compile(r"\bE\d+[a-z]?-T0\b")
# Deliberately looser than SCOPE_RE, which matches only ticket scopes like
# (E3b-T5). Acceptance-case commits are scoped to the *case* — (E3b-43) — and
# that is precisely the shape the two unrecorded E3b edits wore, so a guard
# using the strict pattern would never fire on the commits it exists for.
# The bracket-free alternative ("E1-T12: wire the session gate") is matched
# too: every E1-era pipeline commit wore it, and it used to buy a free pass
# purely by not having brackets.
EPIC_ANY_RE = re.compile(r"\(E\d+[a-z]?[^)]*\)|\bE\d+[a-z]?-(?:T)?\d+\b")
# `tags: 'pending'` — the marker meaning "written, not implemented yet".
PENDING_RE = re.compile(r"tags:\s*['\"]pending['\"]")
# Deleting the marker from inside a line: `, tags: 'pending'` as one argument
# among others. Used to compute what a line looks like with the marker gone.
PENDING_STRIP_RE = re.compile(r",?\s*tags:\s*['\"]pending['\"]\s*,?")
# The Python acceptance suites' marker: a standalone `@pending` decorator line.
PY_PENDING_RE = re.compile(r"^\s*@pending\s*$")
# A commit message claiming its acceptance edit is the routine unpending —
# the justification the R9-class ruling commits carry. When a ruling says
# this, the diff is verified against the claim rather than trusted.
UNPEND_CLAIM_RE = re.compile(r"\bun-?pend\w*\b|\bpending\b", re.I)

# Infrastructure paths: CLAUDE.md's "the harness changes on main only".
HARNESS_PREFIXES = (
    ".claude/agents/",
    "WORKFLOW.md",
    "WORKFLOW-ENFORCEMENT.md",
    "GIT.md",
    "PATHWAYS.md",
    "CLAUDE.md",
    "scripts/",
    "planning/HARNESS.md",
)


def staged_acceptance_files(root):
    """The staged paths that live under test/acceptance/, if any."""
    out = subprocess.run(
        ["git", "diff", "--cached", "--name-only"],
        cwd=root, capture_output=True, text=True, timeout=10,
    )
    if out.returncode != 0:
        return []
    return [
        line for line in out.stdout.splitlines()
        if line.strip().startswith(ACCEPTANCE_DIR.replace(os.sep, "/"))
    ]


# A Swift `.pending` trait inside `@Test(…)`, wherever the formatter put it:
# `, .pending` (possibly on a line of its own after a wrapped title),
# `.pending, ` first among several traits, or the only trait `(.pending)`.
SWIFT_MARKER_RE = re.compile(r",\s*\.pending\b|\.pending\s*,\s*|\(\s*\.pending\s*\)")
# `@Test(…)` (optional arguments, one level of nested parentheses) then its func.
SWIFT_TEST_RE = re.compile(r"@Test(\((?:[^()]|\([^()]*\))*\))?\s*func\s+(\w+)")


def swift_layout_free(text):
    """The file with every `.pending` marker removed and the formatter's moves
    erased: line breaks and the indentation after them, and a trailing comma
    before `)`. Single-line Swift string literals cannot hold a raw newline, so
    erasing line breaks never touches an expectation's text."""
    text = SWIFT_MARKER_RE.sub("", text)
    text = re.sub(r"[ \t]*\n\s*", "", text)
    return re.sub(r",\s*\)", ")", text)


def swift_pending_cases(text):
    """Names of the test functions whose `@Test(…)` carries `.pending`."""
    return {m.group(2) for m in SWIFT_TEST_RE.finditer(text)
            if m.group(1) and SWIFT_MARKER_RE.search(m.group(1))}


def swift_only_unpends(root, path):
    """Whether a staged Swift acceptance file differs from HEAD only by
    switching cases on. Two checks, both required:

      * with markers removed and the formatter's moves erased (line breaks,
        indentation, a trailing comma before `)`), old and new are identical —
        no assertion, title or helper changed; and
      * the set of parked cases strictly shrank — none was parked that wasn't
        before, so a case cannot be quietly switched OFF in exchange.

    The formatter is required (sensors run `swift format lint`), and taking a
    marker off a long title can make it re-wrap the line: E1c-15 and E1c-29.
    A rule that admitted deletions only could not express that, so it pushed
    an honest unpending towards a ruling, which devalues rulings.
    """
    def blob(rev):
        out = subprocess.run(["git", "show", f"{rev}:{path}"], cwd=root,
                             capture_output=True, text=True, timeout=10)
        return out.stdout if out.returncode == 0 else None

    old, new = blob("HEAD"), blob("")
    if old is None or new is None:
        return False  # a new or deleted file is not an unpending
    if swift_layout_free(old) != swift_layout_free(new):
        return False
    before, after = swift_pending_cases(old), swift_pending_cases(new)
    return after < before


def only_enables_pending_cases(root, paths):
    """Whether the staged acceptance change does nothing but switch cases on.

    `tags: 'pending'` means "written, not yet implemented", and `sensors.sh`
    excludes it. Deleting that marker as the behaviour lands is the normal
    shape of a builder's work — it makes the suite stricter, and E3b finished
    with zero pending cases precisely because builders removed them one by
    one. Blocking that would fire this guard on routine progress several times
    per epic, and a guard that cries wolf is a guard somebody switches off.

    The exemption is therefore narrow and mechanical: every changed line must
    be the removal of a pending marker, in either of the two shapes the
    marker takes. One altered assertion anywhere in the diff and the whole
    commit goes back to needing a ruling — which is what caught E2b-T2
    relaxing a visibility check to `skipOffstage: false` alongside its
    pending removals (once).

    The shapes (plus the Python suites' standalone `@pending` decorator line,
    removed with nothing replacing it):
      * standalone argument — the whole removed line is `tags: 'pending',`
        and nothing replaces it;
      * inline — `, tags: 'pending'` sat inside a longer line, so the diff
        shows that line removed and re-added; the re-added line must be
        exactly the removed one with the marker deleted, nothing else.
    """
    swift = [p for p in paths if p.endswith(".swift")]
    if swift:
        if not all(swift_only_unpends(root, p) for p in swift):
            return False
        paths = [p for p in paths if not p.endswith(".swift")]
        if not paths:
            return True
    diff = subprocess.run(
        ["git", "diff", "--cached", "-U0", "--", *paths],
        cwd=root, capture_output=True, text=True, timeout=10,
    )
    if diff.returncode != 0:
        return False  # cannot tell — fall through to demanding a ruling
    removed, added = [], []
    for line in diff.stdout.splitlines():
        if line.startswith(("+++", "---", "@@", "diff ", "index ")):
            continue
        if line.startswith("-"):
            removed.append(line[1:])
        elif line.startswith("+"):
            added.append(line[1:])
    saw_removal = False
    # Every added line must be an old line with only its marker deleted.
    for new_line in added:
        for i, old_line in enumerate(removed):
            stripped, n = PENDING_STRIP_RE.subn("", old_line, count=1)
            if n and stripped == new_line:
                del removed[i]  # matched — this pair is one inline removal
                saw_removal = True
                break
        else:
            return False  # an addition that is not explained by a marker
    # Every remaining removed line must be the marker and nothing but.
    for old_line in removed:
        if PY_PENDING_RE.match(old_line):
            saw_removal = True
            continue
        stripped, n = PENDING_STRIP_RE.subn("", old_line, count=1)
        if not n or stripped.strip():
            return False
        saw_removal = True
    return saw_removal


MESSAGE_FILE_RE = re.compile(r"(?:-F|--file)[=\s]+(\S+)")
INLINE_MESSAGE_RE = re.compile(r"(?:^|\s)(?:-m|--message)[=\s]")


def commit_message(cmd, root):
    """The text git will actually commit — not just what the command shows.

    Returns (text, resolved). `resolved` is False when the message is not
    knowable at PreToolUse time, and the caller fails closed on that.

    This is the bug that let E6b-T4's `5855d684` add three new assertions to
    the reviewer's bar unrecorded (ruling R11, written after the fact). The
    rule below was reading the *Bash command string* for its scope and its
    ruling label. `git commit -m "…"` puts the message there; `git commit -F
    <file>` does not. With `-F`, the command carried no epic scope at all, the
    rule returned on its first line, and nothing under `test/acceptance/` was
    ever looked at. Replaying all 160 acceptance-touching commits in this
    repo's history: 52 were denied when the message was inline and only 7 when
    it came from a file — the same commits, the same diffs, a different way of
    typing them.

    So the message is resolved from wherever git will read it:
      * `-m` / `--message` and heredocs are already in the command;
      * `-F <path>` / `--file <path>` is read off disk;
      * `--amend --no-edit` reuses HEAD's message;
      * a bare `git commit` opens an editor, and the text does not exist yet —
        unresolvable, so the caller denies rather than guesses.
    """
    parts = [cmd]
    resolved = bool(INLINE_MESSAGE_RE.search(cmd))
    for path in MESSAGE_FILE_RE.findall(cmd):
        if path == "-":
            # `-F -` reads stdin; a heredoc body is already inside cmd.
            resolved = resolved or "<<" in cmd
            continue
        try:
            full = path if os.path.isabs(path) else os.path.join(root, path)
            with open(full, encoding="utf-8", errors="replace") as f:
                parts.append(f.read())
            resolved = True
        except OSError:
            pass  # unreadable — stays unresolved, which denies
    if not resolved and "--amend" in cmd and "--no-edit" in cmd:
        out = subprocess.run(["git", "log", "-1", "--format=%B"], cwd=root,
                             capture_output=True, text=True, timeout=10)
        if out.returncode == 0:
            parts.append(out.stdout)
            resolved = True
    return "\n".join(parts), resolved


def all_acceptance_files_are_new(root, paths):
    """Whether this commit only ADDS acceptance files, never changes one.

    Landing the Gate-2 skeletons is authoring the bar, not moving it — there
    is no previous version to weaken. The reviewer's own `b16c4c5b`
    ("acceptance bar — 69 cases across six files") was denied by the strict
    reading, which is why it only ever landed through the `-F` hole; closing
    that hole without this allowance would block the one agent whose job the
    rule exists to protect. A commit that adds a new file *and* touches an
    existing one is not authoring, and stays on the recorded path.
    """
    out = subprocess.run(
        ["git", "diff", "--cached", "--name-status", "--", *paths],
        cwd=root, capture_output=True, text=True, timeout=10,
    )
    if out.returncode != 0 or not out.stdout.strip():
        return False
    return all(line.split("\t", 1)[0].startswith("A")
               for line in out.stdout.splitlines() if line.strip())


def check_acceptance_ruling(cmd, root):
    """Deny an unrecorded edit to the reviewer's acceptance cases."""
    touched = staged_acceptance_files(root)
    if not touched:
        return  # none of the reviewer's territory is staged

    msg, resolved = commit_message(cmd, root)
    if not resolved:
        print(
            "ACCEPTANCE BAR: this commit stages the reviewer's acceptance "
            f"cases:\n  {chr(10).join('  ' + p for p in touched[:5]).strip()}\n"
            "…and its message is not visible to this check (no -m, no readable "
            "-F file, no heredoc), so whether it records a ruling cannot be "
            "known. The rule is that a human gets to see this edit; a message "
            "nobody can read is not that. Re-run the commit with the message "
            "inline (-m, or -F with a file path this hook can read).",
            file=sys.stderr,
        )
        sys.exit(2)

    if not EPIC_ANY_RE.search(msg):
        return  # harness, docs and owner commits are outside the pipeline
    if T0_RE.search(msg):
        return  # T0 authors these files; that is the ticket's whole job.
    if all_acceptance_files_are_new(root, touched):
        return  # landing new cases, not editing existing ones — see the helper
    if RULING_RE.search(msg):
        # The call is named, so it can be audited — but a ruling whose stated
        # justification is the routine unpending is making a checkable claim,
        # and a label that waves through any diff would launder exactly the
        # edits this guard exists to surface. So the claim is verified: the
        # staged diff must be pending-marker removals and nothing else. A
        # ruling that legitimately changes a case simply doesn't claim to be
        # an unpending, and keeps the human-audited path it always had.
        if not UNPEND_CLAIM_RE.search(msg):
            return
        if only_enables_pending_cases(root, touched):
            return
        print(
            "ACCEPTANCE BAR: this commit names a ruling and calls itself a "
            "routine unpending, but the staged acceptance diff does more than "
            "remove `tags: 'pending'` markers:\n"
            f"  {chr(10).join('  ' + p for p in touched[:5]).strip()}\n"
            "A pending removal is mechanical, so it is checked mechanically — "
            "and this diff fails the check. Split the commit: the pure marker "
            "removals in one commit, and report the rest to your dispatcher "
            "(or record what it actually changes as its own ruling, described "
            "as what it is). A ruling label is a record, not a key.",
            file=sys.stderr,
        )
        sys.exit(2)

    if only_enables_pending_cases(root, touched):
        return  # turning a case ON is not moving the bar — see the helper.

    listed = "\n  ".join(touched[:5])
    print(
        "ACCEPTANCE BAR: this commit edits the reviewer's acceptance cases:\n"
        f"  {listed}\n"
        "Whoever implements the code does not get to move the bar it is judged "
        "against. Arrangement repairs (a missing pumped frame, a stale fixture) "
        "are often legitimate — but they must be visible, because the reason a "
        "past one could be audited is that it was written down.\n"
        "Do one of:\n"
        "  1. Record a ruling on the epic's board (see R9/R10 in "
        "planning/boards/03-core-flows.md for the shape) and name it in this "
        "commit message, e.g. 'ruling R11'.\n"
        "  2. Report the problem to your dispatcher and let the reviewer fix "
        "it — a spec gap is a report, not licence to edit the bar.\n"
        "Never: change an assertion or expectation to make your own work pass.",
        file=sys.stderr,
    )
    sys.exit(2)


def repo_root(data):
    """The checkout the command will actually run in — not the project root.

    These two are the same thing in the main tree and different things in a
    builder's worktree, and the difference silently disabled every rule in this
    file for every builder. `CLAUDE_PROJECT_DIR` points at the project root; a
    builder dispatched with `isolation: "worktree"` runs somewhere else
    entirely, so `git diff --cached` was being asked about the WRONG TREE — it
    reported nothing staged, and the acceptance rule returned before it looked
    at anything. Every builder commit, in the exact place builders edit the bar
    (their own worktree, long before any merge), was unguarded.

    Reported by the planner once ("worktree commits bypass acceptance
    guard") and confirmed by the orchestrator the same day as a main-only fix;
    it stayed on the backlog, and E6b-T4's `5855d684` went through it. This is
    the second root cause of ruling R11 and, in practice, the first one to
    fire: fixture 7 below has always proved the rule fires on a worktree
    *branch name*, which is not the same as firing in a worktree *checkout*.

    The hook payload's `cwd` is where the Bash command runs, so it is the
    authority. Falls back to the old resolution when it is absent (the
    fixtures, which run the hook directly).
    """
    # Order matters: the payload's cwd, then this process's own cwd, and only
    # then the project root. CLAUDE_PROJECT_DIR is last precisely because it is
    # the one that is wrong in a worktree.
    named = cmdcwd.command_dir((data.get("tool_input") or {}).get("command"),
                               data.get("cwd"))
    for candidate in (named, data.get("cwd"),
                      os.getcwd(),
                      os.environ.get("CLAUDE_PROJECT_DIR")):
        if not candidate or not os.path.isdir(candidate):
            continue
        out = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                             cwd=candidate, capture_output=True, text=True,
                             timeout=10)
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    return os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


def merge_in_progress(root):
    """Whether a merge is being finished here.

    Asked of git rather than of the filesystem: in a worktree `.git` is a file
    and MERGE_HEAD lives in the worktree's own gitdir, so the old
    `os.path.exists(root/.git/MERGE_HEAD)` was always False there.
    """
    out = subprocess.run(["git", "rev-parse", "--git-dir"], cwd=root,
                         capture_output=True, text=True, timeout=10)
    if out.returncode != 0:
        return False
    gitdir = out.stdout.strip()
    if not os.path.isabs(gitdir):
        gitdir = os.path.join(root, gitdir)
    return os.path.exists(os.path.join(gitdir, "MERGE_HEAD"))


def check_harness_on_main(root):
    """Deny a harness-path commit that isn't landing on main."""
    if merge_in_progress(root):
        return  # finishing a merge — this is main's work arriving, not leaving

    branch = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=root, capture_output=True, text=True, timeout=10,
    ).stdout.strip()
    if branch == "main":
        return

    out = subprocess.run(
        ["git", "diff", "--cached", "--name-only"],
        cwd=root, capture_output=True, text=True, timeout=10,
    )
    if out.returncode != 0:
        return
    touched = [
        line for line in out.stdout.splitlines()
        if line.startswith(HARNESS_PREFIXES)
    ]
    if not touched:
        return

    listed = "\n  ".join(touched[:5])
    print(
        "HARNESS ON MAIN: this commit touches infrastructure files while on "
        f"'{branch}':\n  {listed}\n"
        "CLAUDE.md: 'the harness changes on main only, features receive it, "
        "never edit it.' Commit this on main, then bring it into the feature "
        "branch with a merge (which this hook will not block).\n"
        "  git switch main && git commit ...\n"
        "  git switch - && git merge main",
        file=sys.stderr,
    )
    sys.exit(2)


def main():
    data = json.loads(sys.stdin.read())
    if data.get("tool_name") != "Bash":
        return
    cmd = (data.get("tool_input") or {}).get("command") or ""
    if "git commit" not in cmd:
        return
    root = repo_root(data)

    # The bar first, and before SCOPE_RE's early return: it applies on every
    # branch (a builder edits its cases in its own worktree long before any
    # merge) and to case-scoped commits that SCOPE_RE deliberately ignores.
    check_acceptance_ruling(cmd, root)
    check_harness_on_main(root)

    m = SCOPE_RE.search(cmd)
    if not m:
        return  # non-epic scopes (harness, owner, docs) are unconstrained
    scope, epic_n = m.group(1), m.group(2)

    branch = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"],
        cwd=root, capture_output=True, text=True, timeout=10,
    ).stdout.strip()
    if not branch.startswith("feature/"):
        return
    if (epic_n, branch) in GRANDFATHERED:
        return

    boards_dir = os.path.join(root, "planning", "boards")
    matches = glob.glob(os.path.join(boards_dir, f"{int(epic_n):02d}-*.md"))
    if len(matches) != 1:
        return  # no (or ambiguous) board for this epic — nothing to enforce
    prd_key = os.path.splitext(os.path.basename(matches[0]))[0]
    # Once an epic's stage branch exists (scripts/start-stage.sh), its work
    # belongs there and nowhere else; before that, on the planning branch.
    epic_id = re.match(r"E\d+[a-z]?", scope).group(0)
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    import boards  # noqa: E402
    expected = boards.epic_branch(prd_key, epic_id, root)
    if branch == expected:
        return

    print(
        f"BRANCH SCOPE: commit is scoped ({scope}) but HEAD is on '{branch}' — "
        f"epic E{epic_n} work belongs on '{expected}'. Committing it here "
        "entangles two features' histories, which blocks the earlier feature "
        "from releasing to main and risks forking its PRD (both have happened). "
        f"Switch first: git switch {expected}",
        file=sys.stderr,
    )
    sys.exit(2)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        pass
    sys.exit(0)
