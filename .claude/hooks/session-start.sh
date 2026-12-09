#!/bin/bash
# Installs the Python dependencies so the test suites run in Claude Code cloud sessions.
# Local sessions are left alone (use your own venv there).
set -euo pipefail

if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then
  exit 0
fi

cd "${CLAUDE_PROJECT_DIR:-.}"
python3 -m pip install --quiet --disable-pip-version-check -r requirements-dev.txt >&2
if ! command -v pdftotext >/dev/null 2>&1; then
  echo "Warning: pdftotext (poppler-utils) is missing; PDF analyzer tests will fail." >&2
fi
