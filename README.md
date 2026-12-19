<p align="center"><img src="web/icon-192.png" width="72" alt=""></p>
<p align="center"><img src="web/logo.png" width="260" alt="Piquet"></p>
<p align="center"><b>keep watch.</b></p>

---

News aggregator. Pulls world + local news into one place, groups it, maps it, and lets you build your own reports and maps off of it. lots of cool stuff in there, go poke around.

DIY and plug and play. Best on a standalone box that's always on, a **Raspberry Pi 5** or **ZimaBoard**, hooked up to a monitor.

### Install it

**The easy way.** Clone or download Piquet, open the folder and double-click the installer:

| | |
|---|---|
| **Windows** | `win Install`. No Python yet? It offers to get Python and Git with winget. |
| **macOS** | `mac Install`. Needs Python 3.10+ from [python.org](https://www.python.org/downloads/macos/), it opens the page if it's missing. |
| **Linux / Pi** | `linux Install`, pick **Run** (or `sh "linux Install.sh"` in a terminal). |

It's a wizard: desktop and Start menu (or app menu) icons, how Piquet starts (when you open it, in the tray at sign-in, or as a service from boot), what closing the window does, what Piquet is for (just the news, everything, the parts you care about, or custom), and extras: Piquet's own window and tray icon, OSINT tools, git. Then Piquet opens and its Setup does the rest. Run it again any time to change those. `python3 tools/installer.py --text` runs the same thing in a terminal.

**To uninstall**, double-click `win Uninstall`, `mac Uninstall` or `linux Uninstall` in the same folder. It closes Piquet, takes out its shortcuts and how it starts, and either keeps the folder with your data or deletes it all (backup zip first unless you untick it). It can also remove the optional programs the installer added.

**By hand.**

**1. Get Python 3.10+ and git.** Chrome is recommended, nothing else is needed.

| | |
|---|---|
| **Raspberry Pi** (Pi OS Bookworm+) | `sudo apt install git` (Python is already there) |
| **Linux** | Debian/Ubuntu `sudo apt install python3 git` · Fedora `sudo dnf install python3 git` · Arch `sudo pacman -S python git` |
| **macOS** | Python from [python.org](https://www.python.org/downloads/) or `brew install python git`. The built-in `python3` is 3.9, too old. |
| **Windows** 10/11 | `winget install -e --id Python.Python.3.12`, `winget install -e --id Git.Git`, then open a **new** terminal. Optional: `py -m pip install tzdata` for world time zones. |

**2. Get Piquet and start it.** On Windows type `py` wherever this says `python3`.

```
git clone https://github.com/WhoSurveils/PIQUET.git
cd PIQUET
python3 intel.py run
```

**3. Set it up.** Open `http://localhost:8787` on that machine. Piquet opens its Setup and pulls nothing until you finish it and press **Start Piquet**. Windows (and macOS with its firewall on) asks whether Python may accept connections, allow it on private networks so your phone can reach Piquet.

Phones and laptops on the same Wi-Fi open `http://<device>:8787`. Default access key is `lahire`, the first sign-in makes you change it.

**4. Optional: start it on its own.** `run` keeps Piquet going only while that terminal is open. To have it start at boot (Linux, Pi) or sign-in (macOS, Windows) and come back if it stops, run this once instead:

```
python3 intel.py install-service
```

`uninstall-service` takes it out again. Skip this if you'd rather start Piquet by hand.

### Using it

- **stop / resume:** the power button, Stop Piquet, or `python3 intel.py stop` and `resume`. holds through restarts.
- **update:** the Update button, or by itself once a day (Settings, Updates). puts the old version back if the new one won't start. needs a `git clone` copy, a zip download runs the same but can't update.
- **backup:** `python3 intel.py backup` makes one zip of your settings + data. `restore FILE` puts it back into a stopped Piquet, old data gets moved aside, not deleted.
- **uninstall:** the Uninstall file for your system, or `python3 intel.py uninstall` takes out the service and launchers, keeps your data. `--delete-data` backs up first then deletes. then delete the folder.
- **check it:** `python3 intel.py qualify` checks this machine and install. Tests > Acceptance has the same per platform plus the stuff only you can check.
- **make stuff:** Create > Studio. editorials, graphics, maps, PROSE pages and spreads all start and open there, Ctrl+K finds anything. every mode has the same layout as an illustration app: menus up top, tools on the left, Properties / Layers / Libraries on the right, help bar and status bar at the bottom, right-click for the rest. Symbols & Icons has NATO, troop marks, places, Lucide, Tabler and your own icons (SVG, PNG, JPEG, WebP, checked first). pictures you put in a spread from the Library or edit there are kept in `data/writer_pics`, your own icons in `data/icons`.
- **own window:** `python3 intel.py app` opens Piquet in a window of its own with a tray icon (Open, Pause pulls, Status, Where it connects, Quit). first run asks: this computer, or another Piquet like the Pi by its address. closing the window keeps Piquet running, Quit stops it. needs `pip install pywebview pystray` (Linux also `python3-gi gir1.2-webkit2-4.1` or `4.0`); without them it opens the browser instead. installers that fetch Piquet with git and keep it updating: `tools/build-appimage.sh` (Linux AppImage), `tools\windows\build-installer.ps1` (Windows, Inno Setup; unsigned, so SmartScreen asks: More info, Run anyway), `tools/mac/build-app.sh` (macOS .app and .dmg, needs Python 3.10+ from python.org or brew; unsigned, so the first open is right-click, Open).
- **offline:** pages open without internet, pulls wait.
- **known limits:** [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

### Data use and storage

**internet.** Setup has you pick a mode, and every mode shows its estimate for your picks before anything runs. Roughly, a month:

| mode | about | what it does |
|---|---|---|
| Minimum | 4 GB | feed headlines before each brief, full pages only for the big stories |
| Slim | 12 GB | updates in the hour before each brief, your regions + AO + own sources. best for capped plans |
| Balanced | 50 GB | every site every few hours |
| Heavy | 130 GB | the full crawl, around the clock |

- **caps:** set a monthly and/or daily cap in GB, the day your plan's month starts, and a phone warning at a % of it. **Strict** stops everything within 2 seconds of a cap, even a pull already running. Briefs and pushes still go out either way.
- **nothing big without asking:** every Refresh, pull, new page or topic you press shows what it'll download first and only runs if you OK it. Settings > Configuration > Data use and caps shows what it really used, by day and by feature, and a $/GB if you set one.
- **light on the wire:** everything is asked for compressed, sites are paced under their rate limits, and a site or service that refuses gets backed off, not hammered.

**disk.** Piquet keeps itself to about 3 GB: 1.5 GB for everything it stores, 1.5 GB for fingerprints. Both limits are yours to change.

- **star what you want kept:** ☆ Star on an article, event, brief, report, handoff, trace, PROSE edition or issue, infographic or map. Starred stuff is never purged. Settings > Storage lists everything starred, and you can unstar from there.
- **size limit:** past 1.5 GB (Settings > Storage, Size limit) it deletes the oldest unstarred stuff first, whatever it is (articles, briefs, reports, handoffs, traces, PROSE, infographics, maps, caches), until it's back under. If your stars alone go over, it warns you and still won't touch them. It also purges early when the disk gets under 1.5 GB free.
- **fingerprints:** every article's fingerprint goes in its own database with its own 1.5 GB limit, oldest first, a starred article's kept. Fingerprints outlive the article text, so copies and borrowed sentences can still be matched later.
- **retention:** on top of the limit, full article text is kept 7 days (2 in Minimum and Slim), then only the headline, link, outlet and time stay, for 30 days (you can set 3 to 365). Briefs stay at least 60 days, saved reports 90, theater map incidents 180. Deleted stuff sits in Recently deleted for 30 days.
- **daily purge:** once a day it clears what's past retention, empties Chrome's caches (keeps its cookies, so passed bot checks stick), and compacts the database. Run it any time from the power button, Purge.
- **compression:** saved network replies, editor revisions and trace snapshots are stored compressed.
- **clean sweep:** power button > Clean sweep deletes everything stored (articles, briefs, reports, handoffs, logs, caches, Chrome's profile) and keeps your settings and dossiers.

Works with Home Assistant too, drop a Piquet widget in a dashboard card.

<p>
<img src="docs/screens/warroom.png" width="49%" alt="Piquet War Room">
<img src="docs/screens/cip.png" width="49%" alt="Piquet common intelligence picture">
<img src="docs/screens/editorial.png" width="49%" alt="Piquet editorial studio">
<img src="docs/screens/map-editor.png" width="49%" alt="Piquet map editor">
<img src="docs/screens/traces.png" width="49%" alt="Piquet story traces">
<img src="docs/screens/dossiers.png" width="49%" alt="Piquet dossiers">
</p>

[LICENSE](LICENSE)
