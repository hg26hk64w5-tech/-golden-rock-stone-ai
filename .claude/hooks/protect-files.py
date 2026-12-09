#!/usr/bin/env python3
"""PreToolUse guard for Edit/Write/NotebookEdit.

Blocks (exit 2, reason on stderr) when Claude tries to:
  * change the prebuilt AutoCAD bridge, packaged ZIPs, or reference PDFs;
  * write into data/ (users, password hashes, GRES approvals);
  * write a real-looking GR_SECRET_KEY / GR_ADMIN_PASSWORD value into a non-test file.
"""
import json
import os
import re
import sys

PROTECTED_SUFFIXES = ('.dll', '.zip', '.pdf')
SECRET = re.compile(
    r"GR_(SECRET_KEY|ADMIN_PASSWORD)['\"]?\s*[:=]\s*['\"]?[A-Za-z0-9_\-+/]{12,}")


def block(reason: str) -> None:
    print(reason, file=sys.stderr)
    sys.exit(2)


def main() -> None:
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    tool_input = data.get('tool_input') or {}
    path = tool_input.get('file_path') or tool_input.get('notebook_path') or ''
    if not path:
        return
    project = os.environ.get('CLAUDE_PROJECT_DIR') or data.get('cwd') or os.getcwd()
    rel = os.path.relpath(os.path.abspath(path), os.path.abspath(project)).replace(os.sep, '/')
    name = os.path.basename(rel)

    if name.lower().endswith(PROTECTED_SUFFIXES):
        block(f'{rel} is a delivered binary/reference file (AutoCAD bridge, package or '
              'architect PDF). Do not modify it; ask the user to supply a new version.')
    if rel == 'data' or rel.startswith('data/'):
        block(f'{rel} is private runtime data (users, password hashes, approvals). '
              'Do not edit it by hand.')

    text = ' '.join(str(tool_input.get(k) or '') for k in ('content', 'new_string', 'new_source'))
    for edit in tool_input.get('edits') or []:
        text += ' ' + str(edit.get('new_string') or '')
    if not name.startswith('test_') and SECRET.search(text):
        block('This writes a GR_SECRET_KEY / GR_ADMIN_PASSWORD value into a file. Secrets '
              'belong only in Railway variables, never in the repository.')


if __name__ == '__main__':
    main()
