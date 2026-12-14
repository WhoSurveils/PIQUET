"""Discord and Telegram bots: chat channels a dossier sends to beside ntfy (or instead of it).

Every install makes its own bot in the Owner's own account (Discord's Developer Portal, Telegram's @BotFather) and
Piquet runs it itself, with no other host: sending is plain HTTPS from here (Discord's create message, Telegram's
sendMessage and sendDocument). Commands, when the Owner turns them on, are outgoing connections too: Telegram's
getUpdates long polling and Discord's Gateway websocket. They are read-only (/brief, /status, /flash) and answer only
in channels linked here.

Unique per install: each bot keeps the mark of the install that linked it, so a copied SD card or data folder holds
every bot until the Owner re-links it on that machine. The bot's own profile note carries this install's tag; a bot
already tagged by another Piquet is flagged before it is saved. One channel is linked once, and only one dossier
sends to it, so two dossiers never double-post into one channel.

Standard library only.
"""
import base64, hashlib, html, json, os, re, secrets, socket, ssl, threading, time
from urllib.error import HTTPError
from urllib.parse import urlencode, urlparse
from urllib.request import Request
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401

_SHARED = set(globals())

DISCORD_API = "https://discord.com/api/v10"
TELEGRAM_API = "https://api.telegram.org"
CHAT_PLATFORMS = {"discord": "Discord", "telegram": "Telegram"}
# What each takes, checked against their documentation 2026-12: Discord's upload limit without boosts is 10 MiB and a
# message 2,000 characters (an embed's text 4,096); Telegram's bot API takes documents up to 50 MB, a message 4,096
# characters and a caption 1,024.
CHAT_FILE_CAP = {"discord": 10 * 1024 * 1024, "telegram": 50 * 1024 * 1024}
CHAT_TEXT_CAP = {"discord": 4000, "telegram": 4000}
# Discord: about 5 messages per 5 seconds per channel. Telegram: about 1 a second per chat, 20 a minute in a group.
CHAT_GAP = {"discord": 1.2, "telegram": 1.1, "telegram_group": 3.1}
# The invite asks only for what sending needs: View Channel, Send Messages, Embed Links, Attach Files.
DISCORD_PERMS = 1024 | 2048 | 16384 | 32768
CHAT_COMMANDS = {"brief": "The newest brief in a few lines", "status": "Whether Piquet is running, and its counts",
                 "flash": "Flash events of the last 24 hours"}
CHAT_CMD_PER_HOUR = 30
# Kinds a chat channel never gets: answers to a phone's own request go back to that phone only.
CHAT_SKIP_KINDS = ("request",)
LEVEL_COLOUR = {"urgent": 0xC0392B, "high": 0xE67E22, "default": 0x2E6DA4, "low": 0x7F8C8D, "min": 0x7F8C8D}
CHAT_LOCK = threading.RLock()
CHAT_LAST = {}      # (bot id, chat id) -> when it was last sent to
CHAT_HOLD = {}      # bot id -> until when the service asked it to wait
CHAT_WORKERS = {}   # bot id -> its commands thread
CHAT_CMD_TIMES = {}  # bot id -> command answer times this hour


# ---------------------------------------------------------------- the records
def chat_tag():
    """This install's tag in a bot's profile note: from its install mark, so a copy has a tag of its own."""
    from piquet.notify import install_mark  # imported when called: defined later
    return hashlib.sha256(("piquet-bot|" + install_mark()).encode()).hexdigest()[:10]


def chat_note():
    return f"{APP} install {chat_tag()}. Run by its owner's own {APP}."


def chat_bots():
    return [dict(b) for b in kv_get("chatbots", []) or []]


def save_chat_bots(bots):
    with CHAT_LOCK:
        kv_set("chatbots", bots)


def chat_bot(bid):
    return next((b for b in chat_bots() if b["id"] == bid), None)


def chat_held(b):
    """A bot linked on another machine or folder (a copied install) sends nothing until re-linked here."""
    from piquet.notify import install_mark  # imported when called: defined later
    return b.get("mark") != install_mark()


def chat_channels():
    """Every linked channel: {key: (bot, channel)}, key being bot id:channel id."""
    return {f"{b['id']}:{c['id']}": (b, c) for b in chat_bots() for c in b.get("channels") or []}


def chat_label(b, c):
    return f"{CHAT_PLATFORMS[b['platform']]}: {c.get('label') or c['id']}"


# ---------------------------------------------------------------- calls to the services
def chat_call(platform, token, method, path, body=None, files=None, timeout=60):
    """One call. JSON back; HTTPError turned into what the service said. A 429 holds the bot as long as asked."""
    if platform == "discord":
        url, h = DISCORD_API + path, {"Authorization": f"Bot {token}", "User-Agent": f"DiscordBot ({APP}, 1)"}
    else:
        url, h = f"{TELEGRAM_API}/bot{token}/{path.lstrip('/')}", {"User-Agent": APP}
    data = None
    if files:
        from piquet.editions import multipart  # imported when called: defined later
        fields = {"payload_json": json.dumps(body)} if platform == "discord" else {k: str(v) for k, v in (body or {}).items()}
        data, ct = multipart(fields, files)
        h["Content-Type"] = ct
    elif body is not None:
        data, h["Content-Type"] = json.dumps(body).encode(), "application/json"
    try:
        raw, _ = logged_call(Request(url, data=data, headers=h, method=method), timeout, feat="phones")
    except HTTPError as e:
        txt = e.read()[:400].decode("utf-8", "ignore")
        try:
            j = json.loads(txt)
        except ValueError:
            j = {}
        if e.code == 429:
            wait = j.get("retry_after") or (j.get("parameters") or {}).get("retry_after") or 30
            CHAT_HOLD[hashlib.sha1(token.encode()).hexdigest()[:12]] = time.time() + min(3600, float(wait))
        why = j.get("description") or j.get("message") or txt[:160] or str(e)
        raise RuntimeError(f"{CHAT_PLATFORMS[platform]} answered {e.code}: {why}") from None
    j = json.loads(raw) if raw[:1] in (b"{", b"[") else {}
    if platform == "telegram" and isinstance(j, dict):
        if not j.get("ok"):
            raise RuntimeError(f"Telegram refused: {j.get('description') or 'no reason given'}")
        return j.get("result")
    return j


def _held_key(b):
    return hashlib.sha1(b["token"].encode()).hexdigest()[:12]


def chat_whoami(platform, token):
    """The bot behind a token: {bot_id, name, app_id, note}. One call to Telegram's getMe, two to Discord."""
    if platform == "telegram":
        me = chat_call(platform, token, "GET", "getMe")
        try:
            note = (chat_call(platform, token, "GET", "getMyShortDescription") or {}).get("short_description", "")
        except Exception:
            note = ""
        return {"bot_id": str(me["id"]), "name": "@" + (me.get("username") or str(me["id"])), "app_id": str(me["id"]), "note": note,
                "groups": bool(me.get("can_join_groups"))}
    me = chat_call(platform, token, "GET", "/users/@me")
    app = chat_call(platform, token, "GET", "/applications/@me")
    return {"bot_id": str(me["id"]), "name": me.get("username") or str(me["id"]), "app_id": str(app.get("id") or me["id"]),
            "note": app.get("description") or ""}


def chat_tag_of(note):
    m = re.search(rf"{re.escape(APP)} install ([0-9a-f]{{10}})", note or "")
    return m.group(1) if m else ""


def chat_set_note(platform, token):
    """Write this install's tag into the bot's profile note."""
    if platform == "telegram":
        chat_call(platform, token, "POST", "setMyShortDescription", {"short_description": chat_note()[:120]})
    else:
        chat_call(platform, token, "PATCH", "/applications/@me", {"description": chat_note()[:400]})


def discord_invite(app_id):
    return f"https://discord.com/oauth2/authorize?{urlencode({'client_id': app_id, 'scope': 'bot applications.commands', 'permissions': DISCORD_PERMS})}"


# ---------------------------------------------------------------- setup
def chat_add(b):
    """Add a bot from its token. A token already linked, or a bot tagged by another Piquet (unless force), is refused."""
    from piquet.notify import install_mark  # imported when called: defined later
    platform, token = str(b.get("platform") or ""), str(b.get("token") or "").strip()
    if platform not in CHAT_PLATFORMS:
        raise ValueError("Pick Discord or Telegram")
    if not re.fullmatch(r"[\w.:\-]{30,120}", token):
        raise ValueError("That does not look like a bot token. Copy it again from "
                         + ("the Developer Portal, Bot, Reset Token" if platform == "discord" else "@BotFather"))
    who = chat_whoami(platform, token)
    bots = chat_bots()
    if any(x["platform"] == platform and x["bot_id"] == who["bot_id"] for x in bots):
        raise ValueError(f"{who['name']} is linked here already")
    tag = chat_tag_of(who["note"])
    if tag and tag != chat_tag() and not b.get("force"):
        return {"clash": True, "name": who["name"], "tag": tag}
    chat_set_note(platform, token)
    rec = {"id": "b" + secrets.token_hex(4), "platform": platform, "token": token, "bot_id": who["bot_id"], "name": who["name"],
           "app_id": who["app_id"], "mark": install_mark(), "created": time.time(), "checked": time.time(), "health": "ok",
           "channels": [], "commands": False}
    with CHAT_LOCK:
        save_chat_bots(chat_bots() + [rec])
    record("chat", who["name"], "ok", f"Chat bot {who['name']} ({CHAT_PLATFORMS[platform]}) linked")
    return {"ok": True, "bot": chat_public(rec)}


def chat_update(bid, fn):
    with CHAT_LOCK:
        bots = chat_bots()
        b = next((x for x in bots if x["id"] == bid), None)
        if not b:
            raise LookupError("No such bot")
        out = fn(b)
        save_chat_bots(bots)
    return out


def chat_test(bid):
    """Check the token with one call, and keep how it went."""
    b = chat_bot(bid)
    if not b:
        raise LookupError("No such bot")
    try:
        who = chat_whoami(b["platform"], b["token"])
        health, why = "ok", ""
    except Exception as e:
        who, health, why = None, "fail", str(e)[:200]

    def put(x):
        x.update(checked=time.time(), health=health, why=why)
        if who:
            x["name"] = who["name"]
    chat_update(bid, put)
    return {"ok": health == "ok", "why": why}


def chat_relink(bid):
    """Take a held bot back on this machine: its token checked, this install's tag written, its mark renewed."""
    from piquet.notify import install_mark  # imported when called: defined later
    b = chat_bot(bid)
    if not b:
        raise LookupError("No such bot")
    chat_whoami(b["platform"], b["token"])
    chat_set_note(b["platform"], b["token"])
    chat_update(bid, lambda x: x.update(mark=install_mark(), health="ok", checked=time.time(), held_noted=0))
    record("chat", b["name"], "ok", f"Chat bot {b['name']} re-linked on this machine")
    return {"ok": True}


def chat_remove(bid):
    b = chat_bot(bid)
    if not b:
        raise LookupError("No such bot")
    keys = {f"{bid}:{c['id']}" for c in b.get("channels") or []}
    with CHAT_LOCK:
        save_chat_bots([x for x in chat_bots() if x["id"] != bid])
    _drop_from_dossiers(keys)
    record("chat", b["name"], "info", f"Chat bot {b['name']} removed; make a new token in "
           + ("the Developer Portal" if b["platform"] == "discord" else "@BotFather") + " to retire the old one")
    return {"ok": True}


def _drop_from_dossiers(keys):
    from piquet.notify import DOSSIER_LOCK, dossiers, save_dossiers  # imported when called: defined later
    if not keys:
        return
    with DOSSIER_LOCK:
        ds = dossiers()
        for d in ds:
            dest = d.get("dest") or {}
            dest["chats"] = [k for k in dest.get("chats") or [] if k not in keys]
        save_dossiers(ds)


def chat_find(bid):
    """Telegram chats the bot has seen (someone wrote to it, or it was added to a group or channel). Read from its
    updates now when commands are off; the commands thread keeps them as they come when on."""
    b = chat_bot(bid)
    if not b or b["platform"] != "telegram":
        raise LookupError("No such Telegram bot")
    if not (b.get("commands") and bid in CHAT_WORKERS):
        ups = chat_call("telegram", b["token"], "GET", "getUpdates?" + urlencode({"timeout": 0, "allowed_updates": json.dumps(TG_UPDATES)}), timeout=30) or []
        _tg_seen(b, ups)
        if ups:
            chat_call("telegram", b["token"], "GET", "getUpdates?" + urlencode({"offset": ups[-1]["update_id"] + 1, "timeout": 0}), timeout=30)
    linked = {c["id"] for c in b.get("channels") or []}
    return {"chats": [dict(c, linked=c["id"] in linked) for c in (kv_get("chatseen:" + bid, {}) or {}).values()]}


TG_UPDATES = ["message", "channel_post", "my_chat_member"]


def _tg_seen(b, ups):
    seen = kv_get("chatseen:" + b["id"], {}) or {}
    for u in ups:
        m = u.get("message") or u.get("channel_post") or u.get("my_chat_member") or {}
        c = m.get("chat") or {}
        if c.get("id") is None:
            continue
        name = c.get("title") or " ".join(x for x in (c.get("first_name"), c.get("last_name")) if x) or c.get("username") or str(c["id"])
        seen[str(c["id"])] = {"id": str(c["id"]), "label": name[:60], "type": c.get("type", "")}
    kv_set("chatseen:" + b["id"], dict(list(seen.items())[-40:]))


def chat_link(bid, chan, label=""):
    """Link a channel or chat to a bot, after checking the bot can reach it. Each channel once."""
    b = chat_bot(bid)
    if not b:
        raise LookupError("No such bot")
    chan = str(chan or "").strip()
    if b["platform"] == "discord":
        if not re.fullmatch(r"\d{15,22}", chan):
            raise ValueError("A Discord channel id is the long number from right-click, Copy Channel ID")
        info = chat_call("discord", b["token"], "GET", f"/channels/{chan}")
        name = "#" + (info.get("name") or chan)
    else:
        if not re.fullmatch(r"-?\d{3,20}|@\w{4,40}", chan):
            raise ValueError("A Telegram chat is its number (from Find chats) or a public channel's @name")
        info = chat_call("telegram", b["token"], "GET", "getChat?" + urlencode({"chat_id": chan}))
        chan = str(info.get("id") or chan)
        name = info.get("title") or info.get("username") or " ".join(x for x in (info.get("first_name"), info.get("last_name")) if x) or chan
    for x in chat_bots():
        if any(c["id"] == chan for c in x.get("channels") or []) and x["platform"] == b["platform"]:
            raise ValueError(f"{name} is linked already, to {x['name']}")

    def put(x):
        x.setdefault("channels", []).append({"id": chan, "label": (clean(label) or name)[:60], "group": chan.startswith("-"),
                                             "linked": time.time()})
    chat_update(bid, put)
    record("chat", b["name"], "ok", f"{name} linked to {b['name']}")
    return {"ok": True, "key": f"{bid}:{chan}", "label": name}


def chat_unlink(bid, chan):
    def put(x):
        x["channels"] = [c for c in x.get("channels") or [] if c["id"] != str(chan)]
    chat_update(bid, put)
    _drop_from_dossiers({f"{bid}:{chan}"})
    return {"ok": True}


def chat_dossier_of(key):
    """The one dossier that sends to this channel, or None."""
    from piquet.notify import dossiers  # imported when called: defined later
    return next((d for d in dossiers() if key in ((d.get("dest") or {}).get("chats") or [])), None)


def clean_dest(v, cur=None, did=""):
    """A dossier's Where it goes: ntfy on or off, and the linked channels it sends to. A channel another dossier sends
    to is refused, and a dossier always sends somewhere."""
    v = v if isinstance(v, dict) else (cur or {})
    have = chat_channels()
    chats = [str(k) for k in dict.fromkeys(v.get("chats") or []) if str(k) in have][:10]
    for k in chats:
        other = chat_dossier_of(k)
        if other and other["id"] != did:
            raise ValueError(f"{chat_label(*have[k])} already gets {other['name']}. A channel takes one dossier.")
    ntfy = bool(v.get("ntfy", True))
    if not ntfy and not chats:
        raise ValueError("Pick at least one place it goes: ntfy or a chat channel")
    return {"ntfy": ntfy, "chats": chats}


def chat_public(b):
    """A bot for the page: never its token."""
    out = {k: v for k, v in b.items() if k != "token"}
    out.update(held=chat_held(b), token_end=b["token"][-4:], commands_live=b["id"] in CHAT_WORKERS,
               invite=discord_invite(b["app_id"]) if b["platform"] == "discord" else "",
               dossiers={c["id"]: (chat_dossier_of(f"{b['id']}:{c['id']}") or {}).get("name", "") for c in b.get("channels") or []})
    return out


def chats_view():
    return {"bots": [chat_public(b) for b in chat_bots()], "platforms": CHAT_PLATFORMS, "commands": CHAT_COMMANDS,
            "caps": {k: v // 1048576 for k, v in CHAT_FILE_CAP.items()}, "tag": chat_tag()}


def chat_targets():
    """Channels for a dossier's Where it goes: key, label, the dossier now on it."""
    return [{"key": k, "label": chat_label(b, c), "bot": b["name"], "platform": b["platform"], "held": chat_held(b),
             "dossier": (chat_dossier_of(k) or {}).get("id", "")} for k, (b, c) in chat_channels().items()]


# ---------------------------------------------------------------- sending
def _md_tg(text):
    """ntfy-style text for Telegram's HTML: escaped, **bold** and [text](link) kept."""
    t = html.escape(text, quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    return re.sub(r"\[([^\]\n]{1,200})\]\((https?://[^\s)]{3,2000})\)", lambda m: f'<a href="{html.escape(m.group(2))}">{m.group(1)}</a>', t)


def _space(b, c):
    """Keep to the service's pace for this channel; wait out a hold the service asked for."""
    until = CHAT_HOLD.get(_held_key(b), 0)
    if until > time.time():
        raise RuntimeError(f"{CHAT_PLATFORMS[b['platform']]} asked {APP} to wait; sends resume in {int(until - time.time()) + 1} s")
    gap = CHAT_GAP["telegram_group" if b["platform"] == "telegram" and c.get("group") else b["platform"]]
    k = (b["id"], c["id"])
    wait = CHAT_LAST.get(k, 0) + gap - time.time()
    if wait > 0:
        time.sleep(wait)
    CHAT_LAST[k] = time.time()


def chat_post(b, c, title, body, url=None, priority="default", file=None, filename=None, image=None):
    """One message to one channel, a file with it if given. image: (name, png bytes) shown with it (a QR code)."""
    p = b["platform"]
    _space(b, c)
    files = {}
    if file is not None:
        files["files[0]" if p == "discord" else "document"] = (filename or "file.txt", "application/pdf" if str(filename).endswith(".pdf")
                                                               else "text/plain", file if isinstance(file, bytes) else file.encode("utf-8"))
    if image:
        files["files[1]" if p == "discord" else "photo"] = (image[0], "image/png", image[1])
    if p == "discord":
        em = {"title": title[:256], "description": body[:CHAT_TEXT_CAP["discord"]], "color": LEVEL_COLOUR.get(priority, LEVEL_COLOUR["default"]),
              "timestamp": datetime.now(timezone.utc).isoformat()}
        if url:
            em["url"] = url
        if image:
            em["image"] = {"url": f"attachment://{image[0]}"}
        chat_call(p, b["token"], "POST", f"/channels/{c['id']}/messages", {"embeds": [em], "allowed_mentions": {"parse": []}}, files or None)
        return
    text = f"<b>{html.escape(title[:200], quote=False)}</b>\n{_md_tg(body[:3500])}" + (f"\n{html.escape(url, quote=False)}" if url and url not in body else "")
    chat_call(p, b["token"], "POST", "sendMessage", {"chat_id": c["id"], "text": text[:CHAT_TEXT_CAP["telegram"]], "parse_mode": "HTML",
                                                     "disable_web_page_preview": True})
    if image:
        _space(b, c)
        chat_call(p, b["token"], "POST", "sendPhoto", {"chat_id": c["id"], "caption": "Scan to open the file"},
                  {"photo": files.pop("photo")})
    if "document" in files:
        _space(b, c)
        chat_call(p, b["token"], "POST", "sendDocument", {"chat_id": c["id"], "caption": title[:1000]}, {"document": files["document"]})


def chat_send(d, kind, title, body, url=None, attach=None, filename=None, priority="default", lighter=None):
    """Send what a dossier sends to each chat channel it ticks. Returns (labels sent, errors). An attachment over a
    channel's cap goes lighter (the PDF without pictures, then text) and, when nothing fits, as a Wormhole link and QR."""
    keys = (d.get("dest") or {}).get("chats") or []
    if not keys or kind in CHAT_SKIP_KINDS:
        return [], []
    if standby():
        return [], ["stopped"]
    have, sent, errs, worm = chat_channels(), [], [], {}
    lite = None  # the lighter copies, made only when a channel's cap needs them (a PDF print is not free)
    for k in keys:
        if k not in have:
            continue
        b, c = have[k]
        where = chat_label(b, c)
        if chat_held(b):
            errs.append(f"{where}: held, this install looks copied; re-link {b['name']} in Settings, Chat bots")
            record("chat", where, "warn", f"Not sent to {where}: {b['name']} is held until it is re-linked on this machine", type=kind)
            continue
        a, name, extra, img, how = attach, filename, "", None, ""
        cap = CHAT_FILE_CAP[b["platform"]]
        size = len(a.encode("utf-8") if isinstance(a, str) else a) if a is not None else 0
        if size > cap:
            if lite is None:
                lite = list(lighter()) if lighter else []
            fit = next(((x, n, why) for x, n, why in lite if len(x.encode("utf-8") if isinstance(x, str) else x) <= cap), None)
            if fit and fit[1].endswith(".pdf"):
                a, name, extra, how = fit[0], fit[1], fit[2], "lighter"
            else:
                try:
                    if "url" not in worm:
                        from piquet.editions import qr_png, wormhole_publish  # imported when called: defined later
                        raw = a if isinstance(a, bytes) else a.encode("utf-8")
                        w = wormhole_publish(raw, name or "file")
                        worm.update(url=w["url"], qr=qr_png(w["url"]), expires=w["expires"])
                    a, extra, how = None, f"\n\n{name} is {size / 1048576:.1f} MB, over the {cap // 1048576} MB {CHAT_PLATFORMS[b['platform']]} takes: " \
                                          f"open it on Wormhole (encrypted, until {datetime.fromtimestamp(worm['expires'], TZ):%d %b %H:%M}): {worm['url']}", "wormhole"
                    img = ("wormhole-qr.png", worm["qr"]) if worm.get("qr") else None
                except Exception as e:
                    a, extra, how = None, f"\n\n{name} ({size / 1048576:.1f} MB) was too large to send here and could not be put on Wormhole.", "refused"
                    log(f"chat: Wormhole for {where} failed: {e}")
        try:
            chat_post(b, c, title, body + extra, url, priority, a, name, img)
            sent.append(where)
            record("chat", where, "ok", f"Sent to {where}: {title}" + (f", {name} attached" if a is not None else "")
                   + {"lighter": " (lighter copy)", "wormhole": " (file as a Wormhole link)", "refused": " (file left out: too large)"}.get(how, ""),
                   body[:2000], nbytes=size, type=kind, platform=b["platform"])
        except Exception as e:
            errs.append(f"{where}: {e}"[:200])
            record("chat", where, "fail", f"Send to {where} failed: {title}: {e}", body[:2000], type=kind, platform=b["platform"])
    return sent, errs


def chat_test_send(key):
    have = chat_channels()
    if key not in have:
        raise LookupError("No such channel")
    b, c = have[key]
    if chat_held(b):
        raise ValueError(f"{b['name']} is held: this install looks copied. Re-link it first.")
    chat_post(b, c, f"{APP} is connected", f"{b['name']} sends here for {APP}. Nothing else is needed.")
    record("chat", chat_label(b, c), "ok", f"Test sent to {chat_label(b, c)}")
    return {"ok": True}


# ---------------------------------------------------------------- commands: read-only, linked channels only
def cmd_brief():
    from piquet.notify import brief_summary, push_title  # imported when called: defined later
    r = db().execute("SELECT data, created FROM briefs WHERE kind != 'CUR' ORDER BY created DESC LIMIT 1").fetchone()
    if not r:
        return "No brief yet."
    b = json.loads(r[0])
    return f"{push_title(b)}\nBuilt {datetime.fromtimestamp(r[1], TZ):%d %b %H:%M}.\n\n{brief_summary(b)}"


def cmd_status():
    from piquet.notify import brief_times, push_counts, status_counts  # imported when called: defined later
    s, pc = status_counts(), push_counts()
    return (f"{APP} is {'stopped (standby)' if standby() else 'running'}.\n"
            f"Events in the last 24 h: {s['events']} ({s['flash']} Flash, {s['immediate']} Immediate).\n"
            f"Briefs at {', '.join(brief_times().values())}. Pushes today: {pc['day']}. Failures today: {s['fails']}.\n"
            f"Active dossiers: {s['dossiers']}.")


def cmd_flash():
    now = time.time()
    evs = sorted((r for r in PICTURE.get("slim", []) if r.get("level") == "FLASH" and now - (r.get("last_seen") or 0) < 86400),
                 key=lambda r: -(r.get("last_seen") or 0))[:8]
    if not evs:
        return "No Flash events in the last 24 hours."
    return "\n".join(f"- {r['headline']} ({r.get('n_sources') or 1} source{'s' if (r.get('n_sources') or 1) != 1 else ''}, "
                     f"{int((now - r['last_seen']) // 3600)} h ago){' ' + r['headline_url'] if r.get('headline_url') else ''}" for r in evs)


CMD_ANSWER = {"brief": cmd_brief, "status": cmd_status, "flash": cmd_flash}


def chat_answer(b, chan, word):
    """The answer to a command, or None when it is not one, or the channel is not linked."""
    word = word.lstrip("/").split("@", 1)[0].lower()
    if word not in CMD_ANSWER:
        return None
    if str(chan) not in {c["id"] for c in b.get("channels") or []}:
        return f"{APP} answers only in channels its owner linked."
    times = [t for t in CHAT_CMD_TIMES.get(b["id"], []) if time.time() - t < 3600]
    if len(times) >= CHAT_CMD_PER_HOUR:
        return f"At most {CHAT_CMD_PER_HOUR} commands an hour. Try again later."
    CHAT_CMD_TIMES[b["id"]] = times + [time.time()]
    try:
        out = CMD_ANSWER[word]()
    except Exception as e:
        out = f"Could not answer: {e}"[:300]
    record("chat", b["name"], "info", f"Answered /{word} in {chan}")
    return out


def chat_commands_set(bid, on):
    """Turn a bot's commands on or off, and list them with the service so they show in the chat's menu."""
    b = chat_bot(bid)
    if not b:
        raise LookupError("No such bot")
    if on and chat_held(b):
        raise ValueError(f"{b['name']} is held: this install looks copied. Re-link it first.")
    cmds = [{"command": k, "description": v} for k, v in CHAT_COMMANDS.items()]
    if b["platform"] == "telegram":
        chat_call("telegram", b["token"], "POST", "setMyCommands" if on else "deleteMyCommands", {"commands": cmds} if on else {})
    else:
        chat_call("discord", b["token"], "PUT", f"/applications/{b['app_id']}/commands",
                  [{"name": c["command"], "description": c["description"], "type": 1} for c in cmds] if on else [])
    chat_update(bid, lambda x: x.update(commands=bool(on)))
    record("chat", b["name"], "info", f"Commands {'on' if on else 'off'} for {b['name']}")
    return {"ok": True}


def _wanted(bid):
    b = chat_bot(bid)
    return b if b and b.get("commands") and not chat_held(b) and not standby() else None


def tg_loop(bid):
    """Telegram commands: getUpdates held open 50 seconds at a time, from here, while commands stay on."""
    off, fails = None, 0
    try:
        while True:
            b = _wanted(bid)
            if not b:
                return
            try:
                q = {"timeout": 50, "allowed_updates": json.dumps(TG_UPDATES)}
                if off is not None:
                    q["offset"] = off
                ups = chat_call("telegram", b["token"], "GET", "getUpdates?" + urlencode(q), timeout=70) or []
                fails = 0
            except Exception as e:
                fails += 1
                log(f"chat: {b['name']} could not read its updates ({e})")
                time.sleep(min(600, 30 * fails))
                continue
            _tg_seen(b, ups)
            for u in ups:
                off = u["update_id"] + 1
                m = u.get("message") or u.get("channel_post") or {}
                t = (m.get("text") or "").strip()
                if not t.startswith("/"):
                    continue
                ans = chat_answer(b, (m.get("chat") or {}).get("id"), t.split()[0])
                if ans:
                    try:
                        chat_call("telegram", b["token"], "POST", "sendMessage", {"chat_id": m["chat"]["id"], "text": ans[:4000],
                                                                               "reply_to_message_id": m.get("message_id"), "disable_web_page_preview": True})
                    except Exception as e:
                        log(f"chat: answer in {m['chat']['id']} not sent ({e})")
    finally:
        CHAT_WORKERS.pop(bid, None)


# A websocket client, enough for Discord's Gateway: one TLS connection, text frames, ping and close.
class _WS:
    def __init__(self, url):
        u = urlparse(url)
        self.host = u.hostname
        raw = socket.create_connection((self.host, u.port or 443), timeout=30)
        self.s = ssl.create_default_context().wrap_socket(raw, server_hostname=self.host)
        key = base64.b64encode(os.urandom(16)).decode()
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        self.s.sendall((f"GET {path} HTTP/1.1\r\nHost: {self.host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nUser-Agent: {APP}\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            got = self.s.recv(4096)
            if not got:
                raise ConnectionError("The Gateway closed during the handshake")
            head += got
        head, self.buf = head.split(b"\r\n\r\n", 1)
        want = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        if b" 101 " not in head.split(b"\r\n", 1)[0] or want.encode() not in head:
            raise ConnectionError("The Gateway did not accept the websocket")
        self.lock, self.parts = threading.Lock(), []
        self.s.settimeout(2)

    def send(self, obj, op=1):
        data = json.dumps(obj).encode() if op == 1 else obj
        n, m = len(data), os.urandom(4)
        head = bytes([0x80 | op]) + (bytes([0x80 | n]) if n < 126 else bytes([0xFE]) + n.to_bytes(2, "big") if n < 65536
                                     else bytes([0xFF]) + n.to_bytes(8, "big")) + m
        mask = (m * (n // 4 + 1))[:n]
        body = (int.from_bytes(data, "big") ^ int.from_bytes(mask, "big")).to_bytes(n, "big") if n else b""
        with self.lock:
            self.s.sendall(head + body)

    def frames(self):
        """Whole messages read so far (dicts), after waiting up to 2 seconds for more."""
        try:
            got = self.s.recv(65536)
            if not got:
                raise ConnectionError("The Gateway closed the connection")
            self.buf += got
        except (socket.timeout, ssl.SSLWantReadError):
            pass
        out = []
        while len(self.buf) >= 2:
            b0, b1 = self.buf[0], self.buf[1]
            n, i = b1 & 0x7F, 2
            if n == 126:
                if len(self.buf) < 4:
                    break
                n, i = int.from_bytes(self.buf[2:4], "big"), 4
            elif n == 127:
                if len(self.buf) < 10:
                    break
                n, i = int.from_bytes(self.buf[2:10], "big"), 10
            if len(self.buf) < i + n:
                break
            payload, self.buf = self.buf[i:i + n], self.buf[i + n:]
            op = b0 & 0x0F
            if op == 8:
                raise ConnectionError(f"The Gateway closed ({int.from_bytes(payload[:2], 'big') if len(payload) >= 2 else 0})")
            if op == 9:
                self.send(payload, 10)
                continue
            if op in (0, 1):
                self.parts.append(payload)
                if b0 & 0x80:
                    msg, self.parts = b"".join(self.parts), []
                    try:
                        out.append(json.loads(msg))
                    except ValueError:
                        pass
        return out

    def close(self):
        try:
            self.send(b"\x03\xe8", 8)
            self.s.close()
        except Exception:
            pass


def dc_reply(b, ev, text, quiet=False):
    chat_call("discord", b["token"], "POST", f"/interactions/{ev['id']}/{ev['token']}/callback",
              {"type": 4, "data": {"content": text[:1990], "flags": 64 if quiet else 0, "allowed_mentions": {"parse": []}}})


def dc_loop(bid):
    """Discord commands: the Gateway websocket, opened from here only while commands are on. Slash commands come
    as interactions; no message content is read (intents 0)."""
    fails = 0
    try:
        while _wanted(bid):
            b = _wanted(bid)
            ws = None
            try:
                url = (chat_call("discord", b["token"], "GET", "/gateway/bot") or {}).get("url") or "wss://gateway.discord.gg"
                ws = _WS(url + "/?v=10&encoding=json")
                every, nxt, seq, acked = 41.25, 0, None, True
                while _wanted(bid):
                    now = time.time()
                    if nxt and now >= nxt:
                        if not acked:
                            raise ConnectionError("No heartbeat answer from the Gateway")
                        ws.send({"op": 1, "d": seq})
                        acked, nxt = False, now + every
                    for f in ws.frames():
                        seq = f.get("s") if f.get("s") is not None else seq
                        op = f.get("op")
                        if op == 10:
                            every = f["d"]["heartbeat_interval"] / 1000
                            nxt = time.time() + every * secrets.randbelow(1000) / 1000
                            ws.send({"op": 2, "d": {"token": b["token"], "intents": 0,
                                                    "properties": {"os": "linux", "browser": APP, "device": APP}}})
                        elif op == 11:
                            acked = True
                        elif op == 1:
                            ws.send({"op": 1, "d": seq})
                        elif op in (7, 9):
                            raise ConnectionError("The Gateway asked to reconnect")
                        elif op == 0 and f.get("t") == "READY":
                            fails = 0
                            log(f"chat: {b['name']} connected to Discord's Gateway for commands")
                        elif op == 0 and f.get("t") == "INTERACTION_CREATE":
                            ev = f["d"]
                            chan = ev.get("channel_id") or (ev.get("channel") or {}).get("id")
                            ans = chat_answer(b, chan, (ev.get("data") or {}).get("name", ""))
                            try:
                                dc_reply(b, ev, ans or "Not a command this bot knows.", quiet=not ans or ans.startswith(f"{APP} answers only"))
                            except Exception as e:
                                log(f"chat: answer in {chan} not sent ({e})")
            except Exception as e:
                fails += 1
                log(f"chat: {b['name']}'s Gateway connection dropped ({e}); trying again")
                time.sleep(min(600, 15 * fails))
            finally:
                if ws:
                    ws.close()
    finally:
        CHAT_WORKERS.pop(bid, None)


def chat_watch():
    """Once a day each bot's token is checked; a bot held on a copied install, or a token that stopped working, is
    noted once in the log (and so in the Turnover Brief)."""
    for b in chat_bots():
        if chat_held(b):
            if not b.get("held_noted"):
                record("chat", b["name"], "warn", f"Chat bot {b['name']} is held: this install looks copied. Re-link it in Settings, Chat bots.")
                chat_update(b["id"], lambda x: x.update(held_noted=time.time()))
            continue
        if time.time() - (b.get("checked") or 0) > 86400 and not standby():
            was = b.get("health")
            r = chat_test(b["id"])
            if not r["ok"] and was == "ok":
                record("chat", b["name"], "warn", f"Chat bot {b['name']}'s token stopped working: {r['why']}")


def chat_loop():
    """Keeps a commands thread for each bot that has commands on, and none for the rest."""
    n = 0
    while True:
        n += 1
        if n % 60 == 1:
            try:
                chat_watch()
            except Exception as e:
                log(f"chat: {e}")
        try:
            for b in chat_bots():
                if b["id"] not in CHAT_WORKERS and _wanted(b["id"]):
                    t = threading.Thread(target=tg_loop if b["platform"] == "telegram" else dc_loop, args=(b["id"],), daemon=True,
                                         name=f"chat-{b['id']}")
                    CHAT_WORKERS[b["id"]] = t
                    t.start()
        except Exception as e:
            log(f"chat: {e}")
        time.sleep(10)


__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
