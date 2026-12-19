#!/bin/sh
# Builds Piquet's Linux AppImage: a small launcher, not a copy of Piquet. On first open it clones Piquet's git
# repository into the user's data folder (~/.local/share/piquet/watch, or $PIQUET_HOME) and from then on runs
# `intel.py app` from there, so Piquet updates the way any git copy does. The machine needs python3 (3.10 or newer)
# and git; pywebview and pystray give the window and the tray icon, else it opens the browser.
#
#   tools/build-appimage.sh [repository URL] [--appdir-only]
#
# The repository defaults to Piquet's public one, so a build made from any copy fetches the public code. appimagetool (https://github.com/AppImage/appimagetool/releases)
# must be on PATH to pack the AppImage; --appdir-only stops after making build/Piquet.AppDir.
set -eu
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REPO=""
ONLY=0
for a in "$@"; do
  case "$a" in
    --appdir-only) ONLY=1 ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) REPO="$a" ;;
  esac
done
[ -n "$REPO" ] || REPO="https://github.com/WhoSurveils/PIQUET.git"
case "$REPO" in
  https://*|http://*|git@*|ssh://*) ;;
  *) echo "Give the repository's address: tools/build-appimage.sh https://github.com/you/piquet.git" >&2; exit 1 ;;
esac
OUT="$ROOT/build"
APPDIR="$OUT/Piquet.AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR"
printf '%s\n' "$REPO" > "$APPDIR/piquet-repo"
cp "$ROOT/web/icon-512.png" "$APPDIR/piquet.png"
cp "$ROOT/web/icon-512.png" "$APPDIR/.DirIcon"
cat > "$APPDIR/piquet.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Piquet
Comment=Piquet in its own window
Exec=AppRun
Icon=piquet
Terminal=false
Categories=Network;News;
EOF
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
# Piquet: runs the git copy kept in the user's data folder, cloning it the first time.
HERE="$(dirname "$(readlink -f "$0")")"
REPO="$(cat "$HERE/piquet-repo")"
DIR="${PIQUET_HOME:-${XDG_DATA_HOME:-$HOME/.local/share}/piquet/watch}"
say() {
  if command -v zenity >/dev/null 2>&1; then zenity --info --title=Piquet --text="$1" 2>/dev/null
  elif command -v notify-send >/dev/null 2>&1; then notify-send Piquet "$1"
  fi
  echo "$1" >&2
}
command -v python3 >/dev/null 2>&1 || { say "Piquet needs Python 3.10 or newer: sudo apt install python3"; exit 1; }
if [ ! -f "$DIR/intel.py" ]; then
  command -v git >/dev/null 2>&1 || { say "Piquet needs git to fetch itself: sudo apt install git"; exit 1; }
  mkdir -p "$(dirname "$DIR")"
  say "Getting Piquet for the first time. It opens when it is here."
  git clone "$REPO" "$DIR" || { say "Piquet could not be fetched from $REPO"; exit 1; }
fi
cd "$DIR" || exit 1
exec python3 "$DIR/intel.py" app "$@"
EOF
chmod 755 "$APPDIR/AppRun"
echo "Made $APPDIR (repository $REPO)"
[ "$ONLY" = 1 ] && exit 0
if ! command -v appimagetool >/dev/null 2>&1; then
  echo "appimagetool is not on PATH: get it from https://github.com/AppImage/appimagetool/releases, then run this again." >&2
  exit 2
fi
ARCH="$(uname -m)" appimagetool "$APPDIR" "$OUT/Piquet-$(uname -m).AppImage"
echo "Made $OUT/Piquet-$(uname -m).AppImage"
