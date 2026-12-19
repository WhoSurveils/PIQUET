#!/bin/sh
# Piquet's installer for Linux and the Raspberry Pi. Double-click it and pick Run (or Run in Terminal),
# or in a terminal: sh "linux Install.sh"  (add --text for the installer without a window)
cd "$(dirname "$0")" || exit 1

say() {
  if [ -t 1 ]; then echo "$1"
  elif command -v zenity >/dev/null 2>&1; then zenity --info --title="Install Piquet" --text="$1"
  elif command -v notify-send >/dev/null 2>&1; then notify-send "Install Piquet" "$1"
  else echo "$1"; fi
}

PY=""
for p in python3 python3.13 python3.12 python3.11 python3.10; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then PY=$p; break; fi
done
if [ -z "$PY" ]; then
  say "Piquet needs Python 3.10 or newer. Debian, Ubuntu or Raspberry Pi OS: sudo apt install python3. Fedora: sudo dnf install python3. Arch: sudo pacman -S python. Then run this again."
  exit 1
fi

# The installer's window needs Tkinter, which Debian and Ubuntu keep in python3-tk.
if ! "$PY" -c 'import tkinter' 2>/dev/null && command -v apt-get >/dev/null 2>&1; then
  if [ -t 0 ]; then
    echo "The installer's window needs python3-tk. Installing it (your password may be asked for)..."
    sudo apt-get install -y python3-tk
  elif command -v pkexec >/dev/null 2>&1; then
    pkexec apt-get install -y python3-tk
  fi
fi

# Started with no terminal and still no window: open a terminal for the text installer.
if ! "$PY" -c 'import tkinter' 2>/dev/null && [ ! -t 0 ]; then
  for t in x-terminal-emulator gnome-terminal konsole xfce4-terminal lxterminal xterm; do
    if command -v "$t" >/dev/null 2>&1; then
      case "$t" in gnome-terminal) exec "$t" -- "$PY" tools/installer.py --text ;; *) exec "$t" -e "$PY" tools/installer.py --text ;; esac
    fi
  done
fi
exec "$PY" tools/installer.py "$@"
