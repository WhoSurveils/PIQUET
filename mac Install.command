#!/bin/bash
# Piquet's installer for macOS. Double-click it: Terminal opens and the installer's window follows.
cd "$(dirname "$0")" || exit 1
PY=""
for p in /Library/Frameworks/Python.framework/Versions/3.*/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 python3; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then PY=$p; fi
done
if [ -z "$PY" ]; then
  osascript -e 'display dialog "Piquet needs Python 3.10 or newer. Install it from python.org (the page opens now), then double-click mac Install again." buttons {"OK"} default button 1 with title "Install Piquet"' >/dev/null 2>&1
  open "https://www.python.org/downloads/macos/"
  exit 1
fi
# Homebrew's Python has no Tkinter without python-tk: then the installer runs here in Terminal.
"$PY" tools/installer.py "$@"
