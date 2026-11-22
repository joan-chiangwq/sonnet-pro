"""Shared core for the kit's scripts and hooks: settings, board, state, git, log.

The board (planning/board.md) is what people read. planning/state.json is the
truth the scripts trust; the board's status lines are a copy of it. If the two
disagree, someone edited a status by hand, and every script refuses to proceed.
"""
import datetime
import fnmatch
import json
import os
import re
import subprocess

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))
BOARD = "planning/board.md"
STATE = "planning/state.json"
LOG = "planning/log.txt"
CONFIG = ".claude/kit.json"
RECORDS = (BOARD, STATE, LOG)

STAGE, TICKET, QUICK = "stage", "ticket", "quick"
ENTRY = {STAGE: "draft", TICKET: "todo", QUICK: "todo"}
HEADER_RE = re.compile(r"^(#{2,3})\s+(S\d+-T\d+|S\d+|Q\d+)\s+[—–-]\s+(.+?)\s*$")
FIELD_RE = re.compile(r"^([A-Za-z][A-Za-z ]*?):\s*(.*)$")
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)

DEFAULT_CONFIG = {
    "stack": "unset",
    "checks": [],
    "acceptance": "",
    "acceptance_dir": "tests/acceptance",
    "harness_paths": ["scripts/", ".claude/", "templates/", "CLAUDE.md", "WORKFLOW.md"],
    "code_exts": [".py", ".sh", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx",
                  ".swift", ".m", ".h", ".kt", ".java", ".dart", ".go", ".rs",
                  ".rb", ".sql", ".css", ".scss", ".html", ".vue", ".svelte"],
    "config_files": ["package.json", "tsconfig*.json", "*.config.*", ".eslintrc*",
                     "Package.swift", "pyproject.toml", "*.xcodeproj/*"],
    "always_allowed": ["package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock",
                       "Package.resolved"],
    "acceptance_proof": "",
    "preview": "",
    "max_tickets": 5,
    "max_plan_fails": 2,
    "main_branch": "main",
}


class KitError(Exception):
    """A refusal with a message meant for the agent or owner to act on."""


def path(rel):
    return os.path.join(ROOT, rel)


def config():
    cfg = dict(DEFAULT_CONFIG)
    try:
        with open(path(CONFIG), encoding="utf-8") as f:
            cfg.update(json.load(f))
    except FileNotFoundError:
        pass
    except ValueError as exc:
        raise KitError(f"{CONFIG} is not valid JSON ({exc}); fix it before continuing.")
    return cfg


# ---------- board ----------

def kind_of(item_id):
    if item_id.startswith("Q"):
        return QUICK
    return TICKET if "-T" in item_id else STAGE


def _masked(text):
    """Text with HTML comments blanked out (same length), so the template's
    examples are never mistaken for real items."""
    return COMMENT_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


def parse_board(text):
    """Ordered list of items: id, kind, title, fields (lower-case keys), parent."""
    items, current = [], None
    for line in _masked(text).splitlines():
        m = HEADER_RE.match(line)
        if m:
            item_id = m.group(2)
            current = {"id": item_id, "kind": kind_of(item_id), "title": m.group(3),
                       "fields": {}, "parent": item_id.split("-")[0] if "-T" in item_id else None}
            items.append(current)
            continue
        if line.startswith("#"):
            current = None
            continue
        f = FIELD_RE.match(line.strip())
        if current is not None and f:
            current["fields"].setdefault(f.group(1).strip().lower(), f.group(2).strip())
    return items


def read_board():
    try:
        with open(path(BOARD), encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        raise KitError(f"{BOARD} is missing; the kit needs it.")


def set_board_status(text, item_id, status):
    """Rewrite one item's status line; everything else is left byte-for-byte."""
    masked, lines = _masked(text), text.split("\n")
    in_item = False
    for i, line in enumerate(masked.split("\n")):
        m = HEADER_RE.match(line)
        if m:
            in_item = m.group(2) == item_id
            continue
        if in_item and re.match(r"^\s*status:", line, re.I):
            key = lines[i].split(":", 1)[0]
            lines[i] = f"{key}: {status}"
            return "\n".join(lines)
    raise KitError(f"{item_id} has no status line on the board.")


def ticket_files(item):
    return [p.strip() for p in item["fields"].get("files", "").split(",") if p.strip()]


def children(items, stage_id):
    return [i for i in items if i["parent"] == stage_id]


# ---------- state ----------

def read_state():
    try:
        with open(path(STATE), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"approved": False, "items": {}}
    except ValueError as exc:
        raise KitError(f"{STATE} is not valid JSON ({exc}). It is only written by scripts; "
                       "restore it from git.")


def write_state(state):
    with open(path(STATE), "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, sort_keys=True)
        f.write("\n")


def sync(items, state):
    """Register new board items at their entry status; return any mismatches.

    A mismatch means a status was changed outside move.py — never trusted.
    """
    problems, seen = [], set()
    for item in items:
        seen.add(item["id"])
        shown = item["fields"].get("status", "").lower()
        rec = state["items"].get(item["id"])
        if rec is None:
            if shown != ENTRY[item["kind"]]:
                problems.append(f"{item['id']} is new but shows '{shown}'; new items start "
                                f"at '{ENTRY[item['kind']]}'.")
                continue
            state["items"][item["id"]] = {"status": shown, "bounces": 0, "verdicts": {}}
        elif shown != rec["status"]:
            problems.append(f"{item['id']} shows '{shown}' on the board but is "
                            f"'{rec['status']}' in {STATE}. Statuses change only via move.py.")
    for item_id, rec in state["items"].items():
        if item_id not in seen and rec["status"] != ENTRY[kind_of(item_id)]:
            problems.append(f"{item_id} ({rec['status']}) was removed from the board.")
    return problems


def load():
    """Board items + synced state, or a KitError naming every mismatch."""
    items = parse_board(read_board())
    state = read_state()
    problems = sync(items, state)
    if problems:
        raise KitError("board and state disagree:\n  - " + "\n  - ".join(problems))
    return items, state


def find(items, item_id):
    for item in items:
        if item["id"] == item_id:
            return item
    raise KitError(f"{item_id} is not on the board.")


# ---------- git ----------

def git(*args, check=True, raw=False):
    res = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    if check and res.returncode != 0:
        raise KitError(f"git {' '.join(args)} failed: {res.stderr.strip() or res.stdout.strip()}")
    return res.stdout if raw else res.stdout.strip()


def branch():
    return git("rev-parse", "--abbrev-ref", "HEAD")


def dirty(exclude=RECORDS):
    lines = git("status", "--porcelain", "--untracked-files=all", raw=True).splitlines()
    return [ln[3:] for ln in lines if ln[3:] not in exclude]


def branch_exists(name):
    return git("rev-parse", "--verify", "--quiet", f"refs/heads/{name}", check=False) != ""


def changed_since(sha):
    """Files changed by this branch's own commits since sha — merges bringing
    main in are left out, since that work was already shipped."""
    main = config()["main_branch"]
    exclude = [f"^{main}"] if branch_exists(main) else []
    out = git("log", "--no-merges", "--name-only", "--format=", "HEAD", f"^{sha}", *exclude)
    return sorted({p for p in out.splitlines() if p})


def subjects_since(sha):
    return git("log", "--format=%s", f"{sha}..HEAD").splitlines()


def within(path_, patterns):
    return any(path_ == p or fnmatch.fnmatch(path_, p) or
               (p.endswith("/") and path_.startswith(p)) for p in patterns)


def commit_records(item_id, note):
    """Commit the board/state/log so records always land before anything else."""
    if not git("status", "--porcelain", "--", *RECORDS):
        return
    git("add", "--", *RECORDS)
    body = "\n".join(f"- {r} — {note}" for r in RECORDS)
    git("commit", "-q", "-m", f"🔧 chore(board): {item_id} {note}", "-m", body, "--", *RECORDS)


# ---------- log ----------

def log(actor, event, ref, note=""):
    try:
        os.makedirs(os.path.dirname(path(LOG)), exist_ok=True)
        ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with open(path(LOG), "a", encoding="utf-8") as f:
            f.write(f"{ts}|{actor}|{event}|{ref}|{' '.join(str(note).split())}\n")
    except OSError:
        pass  # the log is an aid; state.json and git hold the evidence


# ---------- checks ----------

def run_checks(stage=None):
    """Run the configured checks (plus the stage's acceptance tests when given).
    Returns (ok, transcript)."""
    cfg = config()
    if not cfg["checks"]:
        return False, (f"No checks configured in {CONFIG}. Run the `start` setup, or add "
                       "the lint/test/build commands for this project.")
    commands = list(cfg["checks"])
    if stage:
        if not cfg["acceptance"]:
            return False, f"No 'acceptance' command in {CONFIG}; stage tests can't run."
        commands.append(cfg["acceptance"].replace("{stage}", stage))
    out = []
    for i, cmd in enumerate(commands):
        res = subprocess.run(cmd, shell=True, cwd=ROOT, capture_output=True, text=True)
        full = res.stdout + res.stderr
        tail = "\n".join(full.strip().splitlines()[-15:])
        ok = res.returncode == 0
        is_acceptance = stage and i == len(commands) - 1
        if ok and is_acceptance and cfg["acceptance_proof"] and \
                not re.search(cfg["acceptance_proof"], full):
            ok = False
            tail += ("\n[kit] the stage tests passed without proving any test ran "
                     f"(no match for acceptance_proof). A bar that runs nothing is no bar.")
        out.append(f"$ {cmd}\n{tail}\n[{'PASS' if ok else 'FAIL'}]")
        if not ok:
            return False, "\n".join(out)
    return True, "\n".join(out)


def merging():
    """True while a merge (bringing main in) is half-done."""
    return git("rev-parse", "-q", "--verify", "MERGE_HEAD", check=False) != ""
