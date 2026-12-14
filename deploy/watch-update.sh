#!/bin/bash
# Install the newest Piquet from GitHub and restart Piquet on it. The Update button runs this
# (through watch-update.service), and the Pi's watch-update.timer when Settings, Updates has
# "Install new versions by themselves" on.
# data/ and config.local.json are git-ignored, so a reset never touches them.
# New code must load before it replaces the running one, and Piquet must stay up after the
# restart; otherwise the previous version is put back, so a bad push never leaves the Pi dark.
# Piquet keeps this file in its repo (deploy/) and installs it here when it changes.
set -euo pipefail
REPO=${PIQUET_REPO:-/opt/watch}
BRANCH=main
command -v git >/dev/null || { apt-get update -qq && apt-get install -y -qq git; }
# Run git and Python as whoever owns the install (pi on the image), never as root.
OWNER=$(stat -c %U "$REPO")
g() { runuser -u "$OWNER" -- git -C "$REPO" "$@"; }
loads() { (cd "$REPO" && runuser -u "$OWNER" -- timeout 180 python3 -c "import intel" >/dev/null 2>&1); }
# Signature checks (Settings, Updates) are optional: off installs updates without checking who signed them.
VERIFY=$(python3 -c 'import json,sys
try: print("no" if json.load(open(sys.argv[1])).get("verify_updates") is False else "yes")
except Exception: print("yes")' "$REPO/config.local.json")
rollback() {
    echo "update to $new failed ($1), back to $old"
    g reset -q --hard "$old"
    rm -rf "$REPO/__pycache__"
    systemctl restart watch.service
    exit 1
}
# Under a strict data cap Piquet leaves this flag, and nothing is downloaded until it clears.
if [ -f "$REPO/data/cap-reached" ]; then
    echo "strict data cap reached ($(cat "$REPO/data/cap-reached")), update check skipped"
    systemctl is-active -q watch.service || systemctl restart watch.service
    exit 0
fi
# Signed updates: deploy/trusted-signers in the version already running lists who may publish
# updates. With keys in it, the new commit must be signed by one of them or it is held, never
# installed. With none, updates are not verified. Either way the verdict goes to data/update-check,
# which the System page shows.
note() {
    printf '{"state":"%s","commit":"%s","why":"%s","at":%s}\n' "$1" "${2:0:7}" "$(printf '%s' "$3" | tr -d '"\\' | tr '\n' ' ')" "$(date +%s)" \
        > "$REPO/data/update-check"
    chown "$OWNER": "$REPO/data/update-check" 2>/dev/null || true
}
verify() {
    local signers out
    signers=$(mktemp)
    g show "HEAD:deploy/trusted-signers" 2>/dev/null | grep -v '^[[:space:]]*#' | grep -v '^[[:space:]]*$' > "$signers" || true
    chmod 644 "$signers"
    if [ "$VERIFY" = no ]; then
        note unverified "$1" "Not verified: signature checks are off (Settings, Updates)."
        rm -f "$signers"
        return 0
    fi
    if [ ! -s "$signers" ]; then
        note unverified "$1" "Not verified: deploy/trusted-signers lists no trusted signers."
        rm -f "$signers"
        return 0
    fi
    if out=$(g -c gpg.format=ssh -c gpg.ssh.allowedSignersFile="$signers" verify-commit "$1" 2>&1); then
        note verified "$1" "$(printf '%s\n' "$out" | grep -m1 '^Good' || echo 'Signed by a trusted key.')"
        rm -f "$signers"
        return 0
    fi
    out=$(printf '%s\n' "$out" | tail -1)
    note held "$1" "Update ${1:0:7} held: it is not signed by a key in deploy/trusted-signers${out:+ ($out)}."
    rm -f "$signers"
    return 1
}
# Where updates come from (Settings, Updates): origin's main, or the reader's fork ("fork BRANCH" in data/update-source).
REMOTE=origin
if [ -f "$REPO/data/update-source" ]; then
    read -r r b < "$REPO/data/update-source" || true
    if [ "${r:-}" = fork ] && [[ "${b:-}" =~ ^[A-Za-z0-9][A-Za-z0-9._/-]*$ ]] && [[ "$b" != *..* ]] && g remote get-url fork >/dev/null 2>&1; then
        REMOTE=fork; BRANCH=$b
    fi
fi
g fetch -q "$REMOTE" "$BRANCH"
old=$(g rev-parse HEAD)
new=$(g rev-parse "$REMOTE/$BRANCH")
# Never backwards: a copy with commits GitHub does not have yet stays where it is.
if [ "$old" != "$new" ] && g merge-base --is-ancestor "$new" "$old"; then new=$old; fi
# Never sideways: a copy with commits the source lacks (a fork's, or made here) waits for a merge by hand.
if [ "$old" != "$new" ] && ! g merge-base --is-ancestor "$old" "$new"; then
    note held "$new" "This copy has commits the update source does not have. Merge them by hand (git fetch, then git merge), then press Update."
    echo "update to ${new:0:7} held: this copy has commits $REMOTE/$BRANCH does not"
    systemctl is-active -q watch.service || systemctl restart watch.service
    exit 0
fi
# A pull running (Piquet's data/pull-busy, "name started-at"): the timer's update waits for it, up to 45 minutes,
# so a restart never throws away a crawl half done. The Update button (data/update-now) installs at once.
if [ "$old" != "$new" ] && [ -f "$REPO/data/pull-busy" ] && [ ! -f "$REPO/data/update-now" ]; then
    read -r busy since < "$REPO/data/pull-busy" || true
    if [ -n "${since:-}" ] && [ $(( $(date +%s) - since )) -lt 2700 ]; then
        echo "update to ${new:0:7} waits: ${busy:-a pull} is running"
        systemctl is-active -q watch.service || systemctl restart watch.service
        exit 0
    fi
fi
rm -f "$REPO/data/update-now"
if [ "$old" != "$new" ]; then
    if ! verify "$new"; then
        echo "update to $new held: not signed by a trusted key"
        systemctl is-active -q watch.service || systemctl restart watch.service
        exit 0
    fi
    g reset -q --hard "$new"
    rm -rf "$REPO/__pycache__"  # never judge (or run) the new code by bytecode cached from the old
    loads || rollback "the new code does not load"
    echo "updated $old -> $new, restarting watch"
    systemctl restart watch.service
    sleep 30
    systemctl is-active -q watch.service || rollback "Piquet did not stay up after the restart"
fi
systemctl is-active -q watch.service || systemctl restart watch.service
