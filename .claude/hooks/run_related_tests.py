#!/usr/bin/env python3
"""PostToolUse hook: after a .py file is edited, run the tests that cover it.

- test_X.py edited            -> run that test file
- X.py edited, test_X.py next to it -> run test_X.py
- other file in gres_engine/   -> run the gres_engine suite (modules there are shared)
- other root module (main.py, gres_routes.py, ...) -> run the root suite

Silent when tests pass. On failure, exits 2 so the failure output goes back to Claude.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

try:
    data = json.load(sys.stdin)
except ValueError:
    sys.exit(0)

file_path = (data.get("tool_input") or {}).get("file_path") or ""
if not file_path.endswith(".py"):
    sys.exit(0)

root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2]).resolve()
path = Path(file_path).resolve()
try:
    rel = path.relative_to(root)
except ValueError:
    sys.exit(0)
if rel.parts[0] in (".claude", ".github") or not path.exists():
    sys.exit(0)

folder = path.parent
in_engine = rel.parts[0] == "gres_engine"
if not in_engine and folder != root:
    sys.exit(0)

if path.name.startswith("test_"):
    args, label = [path.stem], rel.as_posix()
elif (folder / f"test_{path.name}").exists():
    args, label = [f"test_{path.stem}"], (rel.parent / f"test_{path.name}").as_posix()
else:
    args, label = ["discover"], ("gres_engine suite" if in_engine else "root suite")

# gres_engine tests import their modules top-level, so they run from inside that folder.
cwd = root / "gres_engine" if in_engine else root
proc = subprocess.run([sys.executable, "-m", "unittest", *args], cwd=cwd,
                      capture_output=True, text=True, timeout=170)
if proc.returncode != 0:
    out = (proc.stdout + proc.stderr)[-6000:]
    print(f"Tests failed after editing {rel.as_posix()} ({label}):\n{out}", file=sys.stderr)
    sys.exit(2)
sys.exit(0)
