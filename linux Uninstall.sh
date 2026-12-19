#!/bin/sh
# Piquet's uninstaller for Linux and the Raspberry Pi. Double-click it and pick Run (or Run in Terminal),
# or in a terminal: sh "linux Uninstall.sh"  (add --text for the uninstaller without a window)
cd "$(dirname "$0")" || exit 1

PY=""
for p in python3 python3.13 python3.12 python3.11 python3.10; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then PY=$p; break; fi
done
if [ -z "$PY" ]; then
  msg="Python 3.10 or newer is not here any more, so the uninstaller cannot run. Delete piquet.desktop from the desktop and ~/.local/share/applications, then delete this folder."
  if [ -t 1 ]; then echo "$msg"; elif command -v zenity >/dev/null 2>&1; then zenity --info --title="Uninstall Piquet" --text="$msg"; else echo "$msg"; fi
  exit 1
fi

# Started with no terminal and no Tkinter for the window: open a terminal for the text uninstaller.
if ! "$PY" -c 'import tkinter' 2>/dev/null && [ ! -t 0 ]; then
  for t in x-terminal-emulator gnome-terminal konsole xfce4-terminal lxterminal xterm; do
    if command -v "$t" >/dev/null 2>&1; then
      case "$t" in gnome-terminal) exec "$t" -- "$PY" tools/installer.py --uninstall --text ;; *) exec "$t" -e "$PY" tools/installer.py --uninstall --text ;; esac
    fi
  done
fi
exec "$PY" tools/installer.py --uninstall "$@"
