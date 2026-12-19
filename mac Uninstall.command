#!/bin/bash
# Piquet's uninstaller for macOS. Double-click it: Terminal opens and the uninstaller's window follows.
cd "$(dirname "$0")" || exit 1
PY=""
for p in /Library/Frameworks/Python.framework/Versions/3.*/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 python3; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then PY=$p; fi
done
if [ -z "$PY" ]; then
  osascript -e 'display dialog "Python is not on this Mac any more, so the uninstaller cannot run. Drag Piquet out of Applications and delete this folder." buttons {"OK"} default button 1 with title "Uninstall Piquet"' >/dev/null 2>&1
  exit 1
fi
# Homebrew's Python has no Tkinter without python-tk: then the uninstaller runs here in Terminal.
"$PY" tools/installer.py --uninstall "$@"
