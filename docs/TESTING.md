# Testing Piquet

Thanks for trying Piquet. This copy only changes when a new version is published, so everyone testing it
runs the same code.

## 1. Install

Follow the README: clone the repo, then `python3 intel.py run` (or `install-service` to start it at boot).
Use `git clone`, not the zip, so the Update button works. Open `http://localhost:8787` on that machine.

## 2. First steps

- **Set your own access key.** Phones and laptops sign in with `lahire` the first time, and that first
  sign-in makes you pick a new key. Do it before anything else: until then, anyone on your Wi-Fi can claim it.
  You can also set it on the machine itself, under Devices.
- **Go through setup.** A new install opens Setup and pulls nothing until its last step, *Start Piquet*.
  Every key, tool and download in it is optional.
- **Expect a quiet start.** Start shows what the first run will download, then fills your pages as it goes. To pause everything, use the power button
  in the top bar, Stop Piquet, or run `python3 intel.py stop` (`resume` starts it again).

## 3. What to try

Your settings and data stay on your machine. Nothing is sent to us.

| Area | Try |
|---|---|
| **HUB, War Room, Commands** | The overview, the theater dashboards and their maps, after the first pulls finish. |
| **Brief** | The AM, mid-day and PM briefs, or a brief on demand. |
| **Dossiers** | Make a dossier and scan its QR code with the free ntfy app. Each install makes its own private topics, never shared with anyone else's. |
| **Editorial, Maps, Graphics** | Build a page, a map or a graphic, then export or send it. |
| **PROSE** | Build an issue, look at its PIQB score, edit a page, sign it off or send it as a DRAFT. |
| **Traces and profiles** | Follow a story or look up an agency or company. |
| **Devices** | Sign in from a phone, try a guest or kiosk link, change a device's access. |
| **Settings, Tests** | Keys for optional sources, display options, and the checks under Tests > Acceptance. |

The things least tested so far: other browsers, macOS and Windows, touch and screen readers, and real sends
to a phone or email. See [LIMITATIONS.md](LIMITATIONS.md).

## 4. Reporting a problem

Open an issue on this repo with:

- what you pressed and what you expected,
- your system (Pi, Linux, macOS or Windows) and browser,
- the line from the Log page, if one appeared, and the output of `python3 intel.py qualify`.

Leave out your access key, your ntfy topics and any API keys.

## 5. Updates

New versions arrive through the Update button, or by themselves once a day (Settings, Updates). If a new
version won't start, the old one is put back. `python3 intel.py backup` saves your settings and data first,
if you want a copy of your own.
