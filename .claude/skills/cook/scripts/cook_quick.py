#!/usr/bin/env python3
"""cook quick — the cheap path for projects that already know their stack.

Why: the full protocol makes every agent read ~1,700 words of instructions and
pick rules by hand before it sees a single standard. A project whose
`.claude/kit.json` lists its `standards` (chosen once, at setup) can skip all of
that. This script filters first, then compiles:

  1. Must-read: only the P0 ("floor") sections of global + each listed domain.
  2. Task-specific: at most --max-refs refs, picked mechanically — a keyword
     from the task, or a *specific* file pattern (e.g. `**/*.test.tsx`) that one
     of the ticket's files matches. Generic patterns (`**/*.tsx`) never pull a
     ref in, or every ticket would load every ref.
  3. Anti-patterns. Steps 2–3 stop at the byte budget; step 1 always loads.
  4. Everything else is listed by path with a one-line "read when" note, so the
     agent opens a ref only if the work turns out to need it.

The payload is cached by content hash, so the reviewer and builder of the same
stage reuse one file.

Usage:
  python3 .claude/skills/cook/scripts/cook_quick.py --task "<one line>" \
      [--files <path> ...] [--budget 20000] [--max-refs 3] [--project <dir>]

Prints one line of JSON: path, words, loaded, on_demand. Exit 0 always — a
missing file shrinks the payload, it never blocks the agent.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import re
from pathlib import Path

COOK_ROOT = Path(__file__).resolve().parent.parent
STANDARDS = COOK_ROOT / "standards"
OUT_DIR = COOK_ROOT / ".agent-skills"
MUST = re.compile(r"P0|floor|CRITICAL", re.I)
ANTI = re.compile(r"anti-pattern", re.I)
ROW = re.compile(r"^\|\s*(?P<skill>[^|]+?)\s*\|\s*(?P<files>[^|]*?)\s*\|\s*(?P<keys>[^|]*?)\s*\|\s*$")
LOAD = re.compile(r"^>\s*Load\s+`<SKILLS>/(?P<path>[^`]+)`\s+(?P<when>.+)$")


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def sections(text: str) -> list[tuple[str, str]]:
    """(heading, body) for each `## ` section; frontmatter and intro dropped."""
    text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S)
    parts = re.split(r"^(## .+)$", text, flags=re.M)
    return [(parts[i].strip(), parts[i + 1].strip()) for i in range(1, len(parts) - 1, 2)]


def split_floor(domain: str) -> tuple[str, str]:
    """(must-read P0 text, anti-pattern text) from one domain's SKILL.md."""
    secs = [s for s in sections(read(STANDARDS / domain / "SKILL.md"))
            if not s[0].lower().startswith("## references")]
    must = [s for s in secs if MUST.search(s[0])] or [s for s in secs if not ANTI.search(s[0])]
    anti = [s for s in secs if ANTI.search(s[0])]
    join = lambda ss: "\n\n".join(f"#{h}\n\n{b}" for h, b in ss)  # demote to ###
    return join(must), join(anti)


def index_rows(domain: str) -> tuple[list[str], list[dict]]:
    """(the domain's own file patterns, one dict per ref) from its _INDEX.md."""
    text = read(STANDARDS / domain / "_INDEX.md")
    when = {m["path"]: m["when"] for m in map(LOAD.match, text.splitlines()) if m}
    own, refs = [], []
    for line in text.splitlines():
        m = ROW.match(line)
        if not m or m["skill"] in ("Skill", "-----") or set(m["skill"]) <= set("-: "):
            continue
        pats = re.findall(r"`([^`]+)`", m["files"])
        keys = [k.strip().lower() for k in m["keys"].split(",") if k.strip()]
        ref = re.search(r"→\s*(.+?)\s+ref\b", m["skill"])
        if not ref:
            own += pats
            continue
        rel = f"{domain}/refs/{ref.group(1).strip()}.md"
        refs.append({"path": rel, "pats": pats, "keys": keys,
                     "when": re.sub(r"^when\s+", "", when.get(rel, "")).rstrip(".")})
    return own, refs


def concern_refs() -> list[dict]:
    """Global concern refs, matched by the vocabulary's aliases (no file patterns)."""
    try:
        tags = json.loads(read(COOK_ROOT / "vocab/tag-vocabulary.json"))["tags"]
    except (ValueError, KeyError):
        return []
    out: dict[str, dict] = {}
    for name, tag in tags.items():
        for route in tag.get("routes_to", []):
            if route.startswith("concern:"):
                c = route.split(":", 1)[1]
                ref = out.setdefault(c, {"path": f"global/refs/{c}.md", "pats": [], "keys": [c],
                                         "when": f"the work touches {c.replace('-', ' ')}"})
                ref["keys"] += [a.lower() for a in tag.get("aliases", [])] + [name.lower()]
    return list(out.values())


def short(when: str, words: int = 9) -> str:
    w = when.split()
    return " ".join(w[:words]) + ("…" if len(w) > words else "") if w else "see the file"


def match(path: str, pat: str) -> bool:
    return fnmatch.fnmatch(path, pat) or (pat.startswith("**/") and fnmatch.fnmatch(path, pat[3:]))


def score(ref: dict, task: str, files: list[str], generic: set[str]) -> int:
    hits = sum(1 for k in ref["keys"] if len(k) > 2 and re.search(rf"(?<!\w){re.escape(k)}(?!\w)", task))
    specific = [p for p in ref["pats"] if p not in generic]
    return hits + 2 * any(match(f, p) for f in files for p in specific)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True)
    ap.add_argument("--files", nargs="*", default=[])
    ap.add_argument("--budget", type=int, default=20000, help="payload cap in bytes")
    ap.add_argument("--max-refs", type=int, default=3)
    ap.add_argument("--project", default=".")
    a = ap.parse_args()

    try:
        kit = json.loads(read(Path(a.project) / ".claude/kit.json") or "{}")
    except ValueError:
        kit = {}
    domains = [d for d in kit.get("standards", []) if (STANDARDS / d / "SKILL.md").exists()]
    task, files = a.task.lower(), [f.strip().lstrip("./") for f in a.files]

    must, anti, refs, generic = [], [], concern_refs(), set()
    for d in ["global", *domains]:
        p0, ap_text = split_floor(d)
        if p0:
            must.append((f"{d} — must follow", p0))
        if ap_text:
            anti.append((f"{d} — avoid", ap_text))
        if d != "global":
            own, d_refs = index_rows(d)
            generic |= set(own)
            refs += d_refs
    ranked = sorted(((score(r, task, files, generic), r) for r in refs), key=lambda x: -x[0])
    picked = [r for s, r in ranked if s > 0][: a.max_refs]
    chosen = must + [(r["path"], "\n\n".join(b for _, b in sections(read(STANDARDS / r["path"])))
                      or read(STANDARDS / r["path"])) for r in picked] + anti

    body, loaded = [], []
    size = 0
    for i, (title, text) in enumerate(chosen):
        chunk = f"## {title}\n\n{text}\n"
        if i >= len(must) and size + len(chunk.encode()) > a.budget:
            continue  # P0 always loads; over budget, skip this extra (a smaller one may fit)
        body.append(chunk)
        loaded.append(title)
        size += len(chunk.encode())
    rest = [r for r in refs if r["path"] not in loaded]
    if rest:
        body.append("## Read only if the work needs it\n\nPaths are under "
                    "`.claude/skills/cook/standards/`.\n\n" + "\n".join(
            f"- `{r['path']}` — {short(r['when'])}"
            for r in rest) + "\n")

    payload = "# Standards for this task\n\n" + "\n".join(body)
    digest = hashlib.sha1(payload.encode()).hexdigest()[:10]
    OUT_DIR.mkdir(exist_ok=True)
    out = OUT_DIR / f"payload-quick-{digest}.md"
    if not out.exists():
        out.write_text(payload, encoding="utf-8")
    print(json.dumps({"path": str(out.relative_to(Path(a.project).resolve()))
                      if out.is_relative_to(Path(a.project).resolve()) else str(out),
                      "words": len(payload.split()), "loaded": loaded, "on_demand": len(rest)}))


if __name__ == "__main__":
    main()
