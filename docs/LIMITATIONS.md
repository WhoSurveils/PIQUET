# Known limitations

What Piquet does not do, by design or not yet built. Updated 2026-12-13.

## By design or accepted

- **Default access key.** Other devices sign in with `lahire` until you set your own key, and the first sign-in asks for a new one. The computer running Piquet never needs a key.
- **Updates are not signed.** Updates install automatically. Signature checks run only when `deploy/trusted-signers` lists a key, and right now it lists none, so an update is installed without checking who made it. Turn auto-install off in Settings if that matters to you.
- **Home network only.** Piquet listens on every network card (`0.0.0.0`) so phones on your Wi-Fi can reach it. It has no HTTPS of its own: for access from outside your home, use a tunnel such as Tailscale, never port forwarding.
- **Page scripts.** Pages may run inline scripts (the security policy allows `unsafe-inline`). Text from feeds is escaped before it reaches a page, but the policy is no backstop if a place is ever missed.
- **One pull at a time.** Pulls run one after another, and the briefs wait for the pull that is running. A GDELT search stops after 45 minutes and picks up from there 10 minutes later (`gdelt.search_budget_minutes`). If one pull still runs past a brief's three-hour window, that brief is skipped and the Log says which pull held it.
- **Fetched caches.** Some downloaded files (ISW front lines, ADIZ zones, agency offices, the province index) are written in place. After a power cut in the middle of a write, the file is treated as missing and downloaded again.

## Sources

- Terms for the 14 services left open earlier were checked on 2026-11-29 (Sources > Outside services shows each verdict). Still open:
  - **Changed 2026-11-29:** Google News searches moved to Bing News (Google's robots.txt refuses its feeds); Bing has no date ranges, so a profile's searches of old windows rely on GDELT. Taiwan's defence ministry is never read: its daily reports come from pages you save and import on the Taiwan Strait theater. Simply Cyber's show notes are linked, not copied.
  - **Kept by choice though the site refuses automated reads:** YouTube channel feeds; X, Threads and Facebook through Chrome.
  - **Not readable by the check (terms pages refused or blank):** USNI, ISW (terms and map-use policy), AAA, AmmoSeek, TinyURL, UKMTO, MARAD, Japan's defence ministry site policy.
  - **Updates are unsigned by choice**.
- Some official sites refuse automated reads. Piquet uses a dated archive copy or a file you save yourself, never a workaround. Their coverage depends on you.
- Forces for Colombia, Mexico, India, South Korea and Ukraine need documents you save and import.

## Not built

- **The phone app.** Deferred. ntfy is how dossiers and briefs reach a phone.
