#!/usr/bin/env python3
"""Where epics and tickets live, and how the pipeline finds them.

The board is split one file per feature PRD:

    planning/BOARD.md                        index only — pipeline-status table,
                                             build order, routing policy, ticket
                                             format. No epics, no tickets.
    planning/boards/01-foundation.md   E1: epic header + its tickets
    planning/boards/02-accounts.md          E2: ...

Rationale: an agent working E1 reads one feature board instead of every epic in
the project. Splitting also means a status field can now live in several files,
so every consumer must resolve across all of them — that is what this module is
for, and it is imported by advance-status.py and by both PreToolUse hooks so
there is exactly one definition of "a board file".

Search order is boards/ first, then BOARD.md. The BOARD.md fallback is
deliberate: it keeps an epic drafted into the index (or a project that never
split) working rather than silently invisible.
"""
import glob
import os
import re
import subprocess


def stage_branch(prd_key, epic):
    """The per-stage build branch for one epic (owner ruling 2026-10-24).

    Planning (PRD, board, Gate 1/2) happens on `feature/<prd-key>`; each epic is
    built, verified and released on its own `feature/<prd-key>-<epic>`, which
    is pushed and then merged into main at release.
    """
    return f"feature/{prd_key}-{epic}"


def epic_branch(prd_key, epic, root=None):
    """Where an epic's work lives now: its stage branch once cut, else the feature branch."""
    sb = stage_branch(prd_key, epic)
    try:
        r = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{sb}"],
                           cwd=root or project_root(), capture_output=True, timeout=10)
        return sb if r.returncode == 0 else f"feature/{prd_key}"
    except Exception:
        return f"feature/{prd_key}"


def project_root():
    """The repo root, whether we're called from a hook or the command line."""
    return os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()


WORKTREE_RE = re.compile(r"^(.*/\.claude/worktrees/[^/]+)/")


def adopt_worktree(path):
    """Point CLAUDE_PROJECT_DIR at the worktree holding `path`, if it is in one.

    Hooks get the project root in CLAUDE_PROJECT_DIR, but a parallel feature
    (owner ruling 2026-10-29) edits its files inside .claude/worktrees/<name>/.
    Without this, a hook guarding that edit would read — and log into — the
    other feature's checkout. Returns the root now in force.
    """
    m = WORKTREE_RE.match((path or "").replace(os.sep, "/"))
    if m and os.path.isdir(m.group(1)):
        os.environ["CLAUDE_PROJECT_DIR"] = m.group(1)
    return project_root()


def boards_dir(root=None):
    """The directory holding per-feature boards."""
    return os.path.join(root or project_root(), "planning", "boards")


def index_path(root=None):
    """The board index — conventions and the pipeline-status table."""
    return os.path.join(root or project_root(), "planning", "BOARD.md")


def board_files(root=None):
    """Every file a status field may legitimately live in, boards/ first.

    Sorted so the numbering (01-, 02-, ...) reads in build order, which makes
    any error message listing these files predictable rather than arbitrary.
    """
    root = root or project_root()
    files = sorted(glob.glob(os.path.join(boards_dir(root), "*.md")))
    idx = index_path(root)
    if os.path.isfile(idx):
        files.append(idx)
    return files


def is_board_path(path):
    """True for the index or any per-feature board.

    Used by the protection hook to decide what it guards. Kept generous on
    purpose: a new board file is protected the moment it is created, with no
    hook edit required.
    """
    p = (path or "").replace(os.sep, "/")
    return p.endswith("planning/BOARD.md") or (
        "planning/boards/" in p and p.endswith(".md")
    )


def epic_block_re(epic):
    """Matches an epic's whole section: its '### E<n>' header through the next.

    One epic per feature board is the convention, but the lookahead still stops
    at a following epic so a file holding two of them can't bleed one into the
    other.
    """
    return re.compile(rf"(^###\s+{epic}\b.*?)(?=^###\s+E\d|\Z)", re.M | re.S)


def find_epic(epic, root=None):
    """Locate an epic across the boards.

    Returns (path, full_text, block_text), or (None, None, None) if no board
    declares it. Callers decide whether absence is an error — the hook denies a
    dispatch, the status script refuses a transition.
    """
    for path in board_files(root):
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        m = epic_block_re(epic).search(text)
        if m:
            return path, text, m.group(1)
    return None, None, None


def find_ticket(ticket, root=None):
    """Locate the board file declaring a ticket id with a status: field.

    Returns (path, full_text, match) where match's group(1) is the current
    status, or (None, None, None). The regex requires the status field on the
    same line as the ticket id, which is the format BOARD.md's "Ticket format"
    section mandates.
    """
    # The id must be the line's own declared id (the first token after the
    # bullet/checkbox), not a mention in another ticket's `deps: [...]` —
    # E1b-T6 listing E1b-T7 once moved T6 when T7's build was dispatched.
    pattern = re.compile(
        rf"^\s*[-*]\s*(?:\[[ xX]\]\s*)?{ticket}\b.*?status:\s*([a-z-]+)", re.M)
    for path in board_files(root):
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        m = pattern.search(text)
        if m:
            return path, text, m
    return None, None, None


def describe_locations(root=None):
    """Human-readable list of searched files, for error messages."""
    root = root or project_root()
    files = board_files(root)
    if not files:
        return "planning/boards/*.md (none found)"
    return ", ".join(os.path.relpath(f, root) for f in files)
