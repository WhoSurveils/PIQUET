<p align="center"><img src="web/icon-192.png" width="72" alt=""></p>
<p align="center"><img src="web/logo.png" width="260" alt="Piquet"></p>
<p align="center"><b>keep watch.</b></p>

<p>
<img src="docs/screens/warroom.png" width="49%" alt="Piquet War Room">
<img src="docs/screens/cip.png" width="49%" alt="Piquet common intelligence picture">
<img src="docs/screens/editorial.png" width="49%" alt="Piquet editorial studio">
<img src="docs/screens/map-editor.png" width="49%" alt="Piquet map editor">
<img src="docs/screens/traces.png" width="49%" alt="Piquet story traces">
<img src="docs/screens/dossiers.png" width="49%" alt="Piquet dossiers">
</p>

<p><a href="web/tour/overview.webm"><img src="docs/screens/overview.webp" width="100%" alt="Piquet in 15 seconds"></a></p>

News aggregator. Pulls world + local news into one place, groups it, maps it, and lets you build your own reports and maps off of it. Works with Home Assistant too. lots of cool stuff in there, go poke around.

Runs on Windows, macOS, Linux and the Pi. Best on a box that's always on, like a Raspberry Pi 5 or a ZimaBoard hooked up to a monitor.

### Install

Clone it (a zip download runs but can't update itself):

```
git clone https://github.com/WhoSurveils/PIQUET.git
```

then open the folder and double-click `win Install`, `mac Install` or `linux Install`. It sets up the icons, how Piquet starts, what you want it for and a few extras, then opens Piquet. Windows gets Python and Git for you if they're missing. macOS needs Python 3.10+ from [python.org](https://www.python.org/downloads/macos/) first. On Linux pick Run, or `sh "linux Install.sh"`.

no installer? get Python 3.10+ and git, then `cd PIQUET` and `python3 intel.py run` (`py` instead of `python3` on Windows) and open `http://localhost:8787`. `python3 intel.py install-service` makes it start on its own at boot or sign-in.

Piquet walks you through setup the first time and pulls nothing until you press Start Piquet. Learn Piquet has short videos of everything, open it again any time from Settings, Setup and tour. Phones and laptops on the same Wi-Fi open `http://<device>:8787`, the access key is `lahire` until you change it (the first sign-in makes you).

### Use

Read the news on the HUB and the War Room, **make stuff:** Create > Studio (editorials, maps, graphics, PROSE pages). `python3 intel.py app` opens Piquet in its own window with a tray icon, more in [docs/DESKTOP.md](docs/DESKTOP.md). Stop and Resume are on the power button. Updates check once a day, and you pick in setup whether they install by themselves (Settings > Updates to change it). If an update won't start, the old version comes back. `python3 intel.py backup` makes a zip of your settings and data, `restore FILE` puts it back.

Data use: setup has you pick how much it pulls, and shows the estimate first. About a month: Minimum 4 GB, Slim 12 GB, Balanced 50 GB, Heavy 130 GB. You can set caps too. Anything big you press asks first.

Disk: it keeps itself around 3 GB, oldest stuff goes first. Star anything you want kept (☆ Star), starred stuff never gets deleted. Limits are in Settings > Storage. What it keeps and for how long is in [docs/STORAGE.md](docs/STORAGE.md), known limits in [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

### Uninstall

Double-click `win Uninstall`, `mac Uninstall` or `linux Uninstall`. It keeps your data or deletes it all, and makes a backup zip first unless you untick it. Or `python3 intel.py uninstall` (add `--delete-data` to wipe it), then delete the folder.

[LICENSE](LICENSE)
