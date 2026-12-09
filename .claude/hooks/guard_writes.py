#!/usr/bin/env python3
"""PreToolUse hook: block risky writes and commits.

Blocks:
- Edit/Write to data/ (private users, AutoCAD key hashes, GRES approvals) or .env files
- git add / git commit that would put data/, .env, or a NEW .zip/.dll/.pdf into the repo
  (the binaries already tracked, such as GoldenRockBridge.dll, can still be updated).

Exits 2 with a reason so Claude sees why. Ask the user if one of these is really intended.
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

try:
    data = json.load(sys.stdin)
except ValueError:
    sys.exit(0)

root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2]).resolve()
tool = data.get("tool_name", "")
tin = data.get("tool_input") or {}
BINARY = (".zip", ".dll", ".pdf")


def private(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    return rel == "data" or rel.startswith("data/") or name == ".env" or name.startswith(".env.")


def block(msg: str) -> None:
    print(f"Blocked by .claude/hooks/guard_writes.py: {msg}", file=sys.stderr)
    sys.exit(2)


if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
    p = tin.get("file_path") or tin.get("notebook_path") or ""
    try:
        rel = Path(p).resolve().relative_to(root).as_posix()
    except ValueError:
        sys.exit(0)
    if private(rel):
        block(f"{rel} is private runtime data or secrets and must not be written by Claude.")
    sys.exit(0)

if tool != "Bash":
    sys.exit(0)
cmd = tin.get("command") or ""
# Only the `git add` / `git commit` segments of a compound command matter.
segments = [s.strip() for s in re.split(r"&&|\|\||[;|\n]", cmd)]
git_segs = [s for s in segments if re.match(r"git\s+(-\S+\s+)*(add|commit)\b", s)]
if not git_segs:
    sys.exit(0)


def git(*args: str) -> list[str]:
    r = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    return [line for line in r.stdout.splitlines() if line]


bad: list[str] = []
# 1. Already staged.
for rel in git("diff", "--cached", "--name-only", "--diff-filter=A"):
    if private(rel) or rel.lower().endswith(BINARY):
        bad.append(f"{rel} (staged)")
for rel in git("diff", "--cached", "--name-only"):
    if private(rel) and f"{rel} (staged)" not in bad:
        bad.append(f"{rel} (staged)")
# 2. Named explicitly in the command (also catches `git add -f data/...`).
broad = False
for seg in git_segs:
    is_add = re.match(r"git\s+(-\S+\s+)*add\b", seg) is not None
    if is_add:
        for tok in seg.split()[2:]:
            if tok.startswith("-"):
                broad |= tok in ("-A", "--all", "-u", "--update")
                continue
            t = tok.strip("'\"").removeprefix("./")
            broad |= t in (".", "*")
            if private(t) or (t.lower().endswith(BINARY) and not git("ls-files", "--", t)):
                bad.append(f"{t} (named in command)")
    # `git commit -a` only stages tracked files, so it cannot add a new binary.
# 3. A broad add would pick up untracked new binaries.
if broad:
    for rel in git("ls-files", "--others", "--exclude-standard"):
        if rel.lower().endswith(BINARY):
            bad.append(f"{rel} (untracked, would be added)")

if bad:
    block("this would commit private data, secrets or a new binary deliverable: "
          + ", ".join(dict.fromkeys(bad))
          + ". Unstage it / add files by name, or ask the user to confirm it belongs in git.")
sys.exit(0)
