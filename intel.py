#!/usr/bin/env python3
"""Piquet (installed as watch): local global intel picture. Crawl, extract, cluster, score, brief.
Standard library only. No AI, no RSS.

  python3 intel.py run            server + scheduler (crawls, GDELT, The Wire, briefs)
  python3 intel.py crawl [1|2]    one crawl of tier 1 (default) or tier 2
  python3 intel.py gdelt          pull the latest GDELT files
  python3 intel.py wire           pull The Wire (Obsidian + YouTube)
  python3 intel.py shows          read the shows you follow and transcribe what is new
  python3 intel.py topic "a, b"   crawl one topic now (add --watch to keep crawling it)
  python3 intel.py status         what has run, how many articles, which sources are walled
  python3 intel.py promote        check discovered domains for promotion to tier 2
  python3 intel.py analyze        rebuild the picture
  python3 intel.py brief AM|PM    build a brief now and print it
  python3 intel.py serve          server only
  python3 intel.py app            Piquet in its own window with a tray icon (pip install pywebview pystray)
  python3 intel.py cip            pull S2 Underground's Common Intelligence Picture layers
  python3 intel.py modules        run the opt-in pages (surveillance, prices, traffic and the rest)
  python3 intel.py purge [days]   delete old data, clear Chrome caches and compact the database
  python3 intel.py notify-test    send a test alert on the channels set up in Settings
  python3 intel.py handoff week|month [current|last]   build a handoff report and print it
  python3 intel.py simplycyber [YYYY-MM-DD]   build the Simply Cyber report if that day streamed live
  python3 intel.py push-setup     make a private phone alert topic and print its QR code (show: reprint)
  python3 intel.py push-remove    pause every dossier
  python3 intel.py stop|resume    stop all pulls and pushes (through updates and reboots), or start them again
  python3 intel.py fingerprint    fingerprint every cached article the store lacks, and show its size
  python3 intel.py sweep          clean sweep: delete all stored data except settings and dossiers
  python3 intel.py install-service | uninstall-service   start Piquet at boot or sign-in (systemd, launchd, a Windows task), or stop that
  python3 intel.py backup [file|folder]   one zip of your settings and data, caches left out (safe while Piquet runs)
  python3 intel.py restore FILE   put a backup back into a stopped Piquet; what was there is moved aside, not deleted
  python3 intel.py install-choices [--show]   for the installer: shortcuts, startup and what Piquet is for, as JSON on stdin
  python3 intel.py uninstall [--delete-data]   take out the service and launchers; data kept unless asked (backed up first)
  python3 intel.py qualify        check this machine and this install (Python, service, updates, tools, network log, code map)
"""
# The standard library as the package uses it, so intel.json, intel.socket and the rest work for anyone importing intel.
import base64, csv, difflib, pathlib, gzip, hashlib, hmac, html, io, ipaddress, json, math, os, re, secrets, select, shutil, signal, socket, sqlite3, ssl, subprocess, sys, tempfile, threading, time, zipfile, zlib
if sys.version_info < (3, 10):
    sys.exit(f"Piquet needs Python 3.10 or newer; this is {sys.version.split()[0]}. "
             "macOS: install Python from python.org or brew install python. Raspberry Pi: use Raspberry Pi OS Bookworm or "
             "newer. Windows: winget install -e --id Python.Python.3.12. Then run it again with the new python3 (py on Windows).")
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone, tzinfo
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, quote_plus, urlencode, urljoin, urlparse, urlunparse
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, Request, build_opener, urlopen
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import atexit, queue, traceback

# Piquet is the piquet/ package beside this file; this file is the program you run. Every name in the
# package is this file's too, so `import intel` reaches all of it, as the tests and the Pi's updater do.
# core.py: settings, shared state, activity and network logs, fetching, parsing, pictures
# sources.py: outlets, feeds, social accounts, GDELT, topics   politics.py: politics, elections, calendar
# military.py: deployments, conflicts, commands   spoken.py: The Wire, shows, radio
# analysis.py: clustering, scoring, profile, priorities, hot topics   warroom.py: War Room, groups, theater maps
# cip.py: S2's CIP layers   pages.py: opt-in pages, your AO   reports.py: event pictures, purge, reports
# notify.py: QR codes, dossiers, pushes, email   settings.py: data use, Words, Scoring, GDELT
# briefs.py: the briefs   editions.py: handoffs, publications, Wormhole, magazines, accounts, Simply Cyber
# traces.py: story traces   fingerprints.py: article fingerprints   profiles.py: profiles   balance.py: the military balance (SIPRI, World Bank)
# strikes.py: strike counts, matched across S2, the news, ACLED and official figures
# signals.py: what changed in 24h and the sources that feed it
# advisor.py: the search advisor, proposals from refusals, drops and slowdowns, decided by the owner
# turnover.py: the Turnover Brief, a copy of what came in while a screen was away, read and cleared per device
# stack.py: Stack Watch, the reader's own stack and the vulnerabilities that touch it, tracked until closed
# displays.py: every screen showing the Display, its own program, and Send to Display
# inventory.py: every outside service, for the Sources page   instance.py: backup, restore, uninstall, platform checks
# system.py: updates, Log and Network pages, the service,
# restart and stop, the code map   scheduler.py: what runs when   access.py: the access key, sign-ins, connections
# server.py: the web server and the commands
from piquet.core import *  # noqa: E402,F401,F403
from piquet import core  # noqa: E402
from piquet.evidence import *  # noqa: E402,F401,F403
from piquet.sources import *  # noqa: E402,F401,F403
from piquet.politics import *  # noqa: E402,F401,F403
from piquet.military import *  # noqa: E402,F401,F403
from piquet.spoken import *  # noqa: E402,F401,F403
from piquet.analysis import *  # noqa: E402,F401,F403
from piquet.warroom import *  # noqa: E402,F401,F403
from piquet.cip import *  # noqa: E402,F401,F403
from piquet.pages import *  # noqa: E402,F401,F403
from piquet.reports import *  # noqa: E402,F401,F403
from piquet.notify import *  # noqa: E402,F401,F403
from piquet.settings import *  # noqa: E402,F401,F403
from piquet.briefs import *  # noqa: E402,F401,F403
from piquet.editions import *  # noqa: E402,F401,F403
from piquet.traces import *  # noqa: E402,F401,F403
from piquet.fingerprints import *  # noqa: E402,F401,F403
from piquet.profiles import *  # noqa: E402,F401,F403
from piquet.acled import *  # noqa: E402,F401,F403
from piquet.provinces import *  # noqa: E402,F401,F403
from piquet.balance import *  # noqa: E402,F401,F403
from piquet.strikes import *  # noqa: E402,F401,F403
from piquet.signals import *  # noqa: E402,F401,F403
from piquet.encounters import *  # noqa: E402,F401,F403
from piquet.ecreaders import *  # noqa: E402,F401,F403
from piquet.advisor import *  # noqa: E402,F401,F403
from piquet.turnover import *  # noqa: E402,F401,F403
from piquet.stack import *  # noqa: E402,F401,F403
from piquet.system import *  # noqa: E402,F401,F403
from piquet.scheduler import *  # noqa: E402,F401,F403
from piquet.baseplan import *  # noqa: E402,F401,F403
from piquet.mapstudio import *  # noqa: E402,F401,F403
from piquet.graphics import *  # noqa: E402,F401,F403
from piquet.gfxpush import *  # noqa: E402,F401,F403
from piquet.chatbots import *  # noqa: E402,F401,F403
from piquet.encyclopedia import *  # noqa: E402,F401,F403
from piquet.encpages import *  # noqa: E402,F401,F403
from piquet.encscopes import *  # noqa: E402,F401,F403
from piquet.encstory import *  # noqa: E402,F401,F403
from piquet.proseissue import *  # noqa: E402,F401,F403
from piquet.prosestudio import *  # noqa: E402,F401,F403
from piquet.browse import *  # noqa: E402,F401,F403
from piquet.symbols import *  # noqa: E402,F401,F403
from piquet.inventory import *  # noqa: E402,F401,F403
from piquet.instance import *  # noqa: E402,F401,F403
from piquet.acceptance import *  # noqa: E402,F401,F403
from piquet.access import *  # noqa: E402,F401,F403
from piquet.displays import *  # noqa: E402,F401,F403
from piquet.desktop import *  # noqa: E402,F401,F403
from piquet.server import *  # noqa: E402,F401,F403


if __name__ == "__main__":
    main(__doc__)

