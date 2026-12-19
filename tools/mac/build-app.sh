#!/bin/sh
# Builds Piquet.app and Piquet.dmg for macOS: a small launcher, not a copy of Piquet. On first open it clones Piquet's
# git repository into ~/Library/Application Support/Piquet/watch (or $PIQUET_HOME), installs pywebview and pystray
# for its window and menu bar icon, and from then on runs `intel.py app` from there, so Piquet updates the way any git
# copy does. The Mac needs Python 3.10 or newer (python.org or `brew install python`; the built-in one is 3.9) and git
# (`xcode-select --install`).
#
#   tools/mac/build-app.sh [repository URL] [--app-only]
#
# The repository defaults to Piquet's public one, so a build made from any copy fetches the public code. Run on a Mac: iconutil makes the icon and hdiutil the .dmg
# (--app-only stops after build/Piquet.app, and anywhere else the icon is left out). The app is unsigned, so the
# first open is right-click, Open.
set -eu
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
REPO=""
ONLY=0
for a in "$@"; do
  case "$a" in
    --app-only) ONLY=1 ;;
    -h|--help) sed -n '2,13p' "$0"; exit 0 ;;
    *) REPO="$a" ;;
  esac
done
[ -n "$REPO" ] || REPO="https://github.com/WhoSurveils/PIQUET.git"
case "$REPO" in
  https://*|http://*|git@*|ssh://*) ;;
  *) echo "Give the repository's address: tools/mac/build-app.sh https://github.com/you/piquet.git" >&2; exit 1 ;;
esac
OUT="$ROOT/build"
APP="$OUT/Piquet.app"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
printf '%s\n' "$REPO" > "$APP/Contents/Resources/piquet-repo"
cat > "$APP/Contents/Info.plist" <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Piquet</string>
  <key>CFBundleDisplayName</key><string>Piquet</string>
  <key>CFBundleIdentifier</key><string>com.piquet.app</string>
  <key>CFBundleVersion</key><string>1.0</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleExecutable</key><string>Piquet</string>
  <key>CFBundleIconFile</key><string>piquet</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict></plist>
EOF
cat > "$APP/Contents/MacOS/Piquet" <<'EOF'
#!/bin/sh
# Piquet: runs the git copy kept in Application Support, fetching it the first time.
RES="$(cd "$(dirname "$0")/../Resources" && pwd)"
REPO="$(cat "$RES/piquet-repo")"
DIR="${PIQUET_HOME:-$HOME/Library/Application Support/Piquet/watch}"
PATH="/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:$PATH"
say() { osascript -e "display dialog \"$1\" with title \"Piquet\" buttons {\"OK\"} default button 1" >/dev/null 2>&1 || echo "$1" >&2; }
PY=""
for p in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then PY="$(command -v "$p")"; break; fi
done
[ -n "$PY" ] || { say "Piquet needs Python 3.10 or newer: get it from python.org, or brew install python."; exit 1; }
if [ ! -f "$DIR/intel.py" ]; then
  command -v git >/dev/null 2>&1 && git --version >/dev/null 2>&1 || { say "Piquet needs git to fetch itself: run xcode-select --install in Terminal."; exit 1; }
  mkdir -p "$(dirname "$DIR")"
  say "Getting Piquet for the first time. It opens when it is here."
  git clone "$REPO" "$DIR" || { say "Piquet could not be fetched from $REPO"; exit 1; }
  "$PY" -m pip install --user --upgrade pywebview pystray >/dev/null 2>&1 || true
fi
cd "$DIR" || exit 1
exec "$PY" "$DIR/intel.py" app "$@"
EOF
chmod 755 "$APP/Contents/MacOS/Piquet"
if command -v iconutil >/dev/null 2>&1 && command -v sips >/dev/null 2>&1; then
  SET="$OUT/piquet.iconset"; rm -rf "$SET"; mkdir -p "$SET"
  for s in 16 32 128 256 512; do
    sips -z $s $s "$ROOT/web/icon-512.png" --out "$SET/icon_${s}x${s}.png" >/dev/null
    d=$((s * 2)); [ $d -le 512 ] && sips -z $d $d "$ROOT/web/icon-512.png" --out "$SET/icon_${s}x${s}@2x.png" >/dev/null
  done
  iconutil -c icns "$SET" -o "$APP/Contents/Resources/piquet.icns"; rm -rf "$SET"
fi
echo "Made $APP (repository $REPO)"
[ "$ONLY" = 1 ] && exit 0
command -v hdiutil >/dev/null 2>&1 || { echo "hdiutil is macOS's own: build the .dmg on a Mac." >&2; exit 2; }
rm -f "$OUT/Piquet.dmg"
hdiutil create -volname Piquet -srcfolder "$APP" -ov -format UDZO "$OUT/Piquet.dmg" >/dev/null
echo "Made $OUT/Piquet.dmg"
