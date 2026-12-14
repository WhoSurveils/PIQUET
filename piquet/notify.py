"""Reaching the reader: QR codes for subscribing a phone, and the dossiers with their pushes, email and texts.

Part of intel.py's program: imported by it, and reading the shared state in piquet/core.py. A call into
a part still in intel.py, or in a file imported after this one, imports it inside the function."""
# stdlib
import base64, hashlib, html, io, json, math, os, re, secrets, socket, sqlite3, ssl, threading, time, traceback
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401
from piquet.evidence import *  # noqa: F401,F403
from piquet.sources import *  # noqa: F401,F403
from piquet.politics import *  # noqa: F401,F403
from piquet.military import *  # noqa: F401,F403
from piquet.spoken import *  # noqa: F401,F403
from piquet.analysis import *  # noqa: F401,F403
from piquet.warroom import *  # noqa: F401,F403
from piquet.cip import *  # noqa: F401,F403
from piquet.pages import *  # noqa: F401,F403
from piquet.reports import *  # noqa: F401,F403

_SHARED = set(globals())


# ================================================================ QR codes (for subscribing a phone)

# Error correction level M, byte mode, versions 1 to 10. Per version: (EC codewords per block,
# [(number of blocks, data codewords per block), ...]).
QR_M = {1: (10, [(1, 16)]), 2: (16, [(1, 28)]), 3: (26, [(1, 44)]), 4: (18, [(2, 32)]),
        5: (24, [(2, 43)]), 6: (16, [(4, 27)]), 7: (18, [(4, 31)]), 8: (22, [(2, 38), (2, 39)]),
        9: (22, [(3, 36), (2, 37)]), 10: (26, [(4, 43), (1, 44)])}
QR_ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34], 7: [6, 22, 38],
            8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50]}
_GF_EXP, _GF_LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a, b):
    return 0 if a == 0 or b == 0 else _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_ec(data, n):
    """Reed-Solomon error correction codewords for one block."""
    gen = [1]
    for i in range(n):
        nxt = [0] * (len(gen) + 1)
        for j, g in enumerate(gen):
            nxt[j] ^= g
            nxt[j + 1] ^= _gf_mul(g, _GF_EXP[i])
        gen = nxt
    rem = list(data) + [0] * n
    for i in range(len(data)):
        c = rem[i]
        if c:
            for j in range(1, len(gen)):
                rem[i + j] ^= _gf_mul(gen[j], c)
    return rem[len(data):]


def qr_matrix(text):
    """QR code for a short string, as rows of booleans (True is dark)."""
    data = text.encode("utf-8")
    for ver in range(1, 11):
        ecn, groups = QR_M[ver]
        cap = sum(n * k for n, k in groups)
        if 4 + (8 if ver < 10 else 16) + 8 * len(data) <= cap * 8:
            break
    else:
        raise ValueError("Text too long for a QR code here")
    # Bit stream: byte mode, length, data, terminator, padding.
    bits = [0, 1, 0, 0] + [int(b) for b in format(len(data), "08b" if ver < 10 else "016b")]
    for byte in data:
        bits += [int(b) for b in format(byte, "08b")]
    bits += [0] * min(4, cap * 8 - len(bits))
    bits += [0] * (-len(bits) % 8)
    words = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    pad = 0
    while len(words) < cap:
        words.append((0xEC, 0x11)[pad % 2])
        pad += 1
    # Split into blocks, add error correction, interleave.
    blocks, k = [], 0
    for n, size in groups:
        for _ in range(n):
            blocks.append(words[k:k + size])
            k += size
    ecs = [_rs_ec(b, ecn) for b in blocks]
    final = []
    for i in range(max(len(b) for b in blocks)):
        final += [b[i] for b in blocks if i < len(b)]
    for i in range(ecn):
        final += [e[i] for e in ecs]
    size = ver * 4 + 17
    mods = [[False] * size for _ in range(size)]
    func = [[False] * size for _ in range(size)]

    def setf(x, y, dark):
        mods[y][x] = dark
        func[y][x] = True

    for i in range(size):  # timing patterns
        setf(6, i, i % 2 == 0)
        setf(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):  # finders with separators
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < size and 0 <= y < size:
                    setf(x, y, max(abs(dx), abs(dy)) not in (2, 4))
    al = QR_ALIGN[ver]
    for i, ax in enumerate(al):
        for j, ay in enumerate(al):
            if (i, j) in ((0, 0), (0, len(al) - 1), (len(al) - 1, 0)):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    setf(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)

    def draw_format(mask):
        d = (0 << 3) | mask  # level M is 00
        rem = d
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        b = ((d << 10) | rem) ^ 0x5412
        bit = lambda i: (b >> i) & 1 == 1
        for i in range(6):
            setf(8, i, bit(i))
        setf(8, 7, bit(6))
        setf(8, 8, bit(7))
        setf(7, 8, bit(8))
        for i in range(9, 15):
            setf(14 - i, 8, bit(i))
        for i in range(8):
            setf(size - 1 - i, 8, bit(i))
        for i in range(8, 15):
            setf(8, size - 15 + i, bit(i))
        setf(8, size - 8, True)

    draw_format(0)  # reserve the format areas before placing data
    if ver >= 7:
        rem = ver
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        vb = (ver << 12) | rem
        for i in range(18):
            dark = (vb >> i) & 1 == 1
            a, b2 = size - 11 + i % 3, i // 3
            setf(a, b2, dark)
            setf(b2, a, dark)
    # Data, in two-column zigzags from the bottom right, skipping the vertical timing column.
    i, right, total = 0, size - 1, len(final) * 8
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                y = size - 1 - vert if ((right + 1) & 2) == 0 else vert
                if not func[y][x] and i < total:
                    mods[y][x] = (final[i >> 3] >> (7 - (i & 7))) & 1 == 1
                    i += 1
        right -= 2
    masks = [lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0,
             lambda x, y: (x + y) % 3 == 0, lambda x, y: (x // 3 + y // 2) % 2 == 0,
             lambda x, y: x * y % 2 + x * y % 3 == 0, lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0,
             lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0]

    def apply(m):
        for y in range(size):
            for x in range(size):
                if not func[y][x] and masks[m](x, y):
                    mods[y][x] = not mods[y][x]

    def penalty():
        p = 0
        for line in mods + [list(c) for c in zip(*mods)]:
            run = 1
            for a, b in zip(line, line[1:]):
                if a == b:
                    run += 1
                else:
                    p += run - 2 if run >= 5 else 0
                    run = 1
            p += run - 2 if run >= 5 else 0
        for y in range(size - 1):
            for x in range(size - 1):
                if mods[y][x] == mods[y][x + 1] == mods[y + 1][x] == mods[y + 1][x + 1]:
                    p += 3
        dark = sum(map(sum, mods))
        p += abs(dark * 20 - size * size * 10) // (size * size) * 10
        return p

    best = None
    for m in range(8):
        apply(m)
        draw_format(m)
        score = penalty()
        if best is None or score < best[0]:
            best = (score, m)
        apply(m)  # masking twice undoes it
    apply(best[1])
    draw_format(best[1])
    return mods


def qr_svg(text, scale=6, border=4):
    m = qr_matrix(text)
    n = len(m) + 2 * border
    path = "".join(f"M{x + border},{y + border}h1v1h-1z" for y, row in enumerate(m) for x, d in enumerate(row) if d)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" width="{n * scale}" height="{n * scale}" '
            f'shape-rendering="crispEdges"><rect width="{n}" height="{n}" fill="#fff"/>'
            f'<path d="{path}" fill="#000"/></svg>')


def qr_terminal(text):
    """Two rows per line with half blocks, dark on light, for printing in a terminal."""
    m = qr_matrix(text)
    n = len(m)
    pad = [[False] * (n + 4)] * 2
    rows = pad + [[False, False] + r + [False, False] for r in m] + pad + [[False] * (n + 4)]
    out = []
    for y in range(0, len(rows) - 1, 2):
        line = ""
        for x in range(n + 4):
            top, bot = rows[y][x], rows[y + 1][x]
            line += "█" if not top and not bot else "▀" if not top else "▄" if not bot else " "
        out.append(line)
    return "\n".join(out)


# ================================================================ notifications (email, push, text)

def req_stamps():
    """The phone limiter's request stamps; anything else left under the key (a saved timing table) is ignored."""
    v = kv_get("req_times", []) or []
    return [t for t in v if isinstance(t, (int, float))] if isinstance(v, list) else []


import smtplib  # noqa: E402
from email.message import EmailMessage  # noqa: E402

NOTIFY_DEFAULT = {"email_on": False, "smtp_host": "smtp.gmail.com", "smtp_port": 587, "smtp_user": "",
                  "smtp_pass": "", "from": "", "to": "", "sms_to": "", "ntfy_topic": "", "ntfy_server": "https://ntfy.sh",
                  "briefs": ["AM", "MD", "PM"], "alert_levels": ["FLASH"], "alert_min_sources": 3,
                  "alert_local": True, "modules": [], "hot_topics": False, "quiet": "", "channels_alert": ["email"],
                  "channels_brief": ["email"], "ntfy_token": "", "handoffs": True, "updates": True,
                  "ntfy_req_topic": "", "brief_bar": "notable"}


def brief_times():
    """When the pre-brief (AM) and post-brief (PM) are built and sent. Set in Settings,
    What to send, which overrides brief_times in config.json."""
    t = dict(CFG["brief_times"])
    t.update({k: v for k, v in (kv_get("brief_times", {}) or {}).items() if k in t and valid_hhmm(v)})
    return t


def brief_slot(hhmm, now=None):
    """The latest time this brief was due: today, or yesterday when today's time is still ahead.
    A 23:30 brief caught up at 00:10 belongs to yesterday, under yesterday's id."""
    now = now or datetime.now(TZ)
    day = lambda d: d.replace(hour=int(hhmm[:2]), minute=int(hhmm[3:]), second=0, microsecond=0)
    return day(now) if day(now) <= now else day(now - timedelta(days=1))


def brief_id(kind, due):
    return due.strftime("%Y-%m-%d-") + kind


def valid_hhmm(v):
    return bool(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(v or "")))


def notify_cfg():
    n = dict(NOTIFY_DEFAULT)
    n.update(kv_get("notify", {}) or {})
    return n


@counted_as("phones")
def send_email(subject, text, to=None, html_body=None, what="email", attach=None):
    """attach: (filename, text) sent as a text file with the message."""
    try:
        _send_email(subject, text, to, html_body, attach)
    except Exception as e:
        record("email", what, "fail", f"Email failed: {subject or text[:60]}: {e}", traceback.format_exc())
        raise
    record("email", what, "ok", f"Emailed: {subject or text[:60]}", to=to or notify_cfg()["to"])


def _send_email(subject, text, to=None, html_body=None, attach=None):
    n = notify_cfg()
    to = to or n["to"]
    if not (n["smtp_host"] and n["smtp_user"] and to):
        raise RuntimeError("Email is not set up. Add the SMTP server, login and a To address in Settings.")
    msg = EmailMessage()
    # A header may not hold a line break (a headline with one would stop the email), so fold whitespace.
    msg["Subject"], msg["From"], msg["To"] = " ".join(str(subject or "").split())[:200], n["from"] or n["smtp_user"], to
    msg.set_content(text)
    if html_body:
        msg.add_alternative(html_body, subtype="html")
    if attach:
        msg.add_attachment(attach[1], subtype="plain", filename=attach[0])
    port = int(n["smtp_port"] or 587)
    # Check the server's certificate, so nobody in between can read the login.
    tls = ssl.create_default_context()
    if port == 465:
        s = smtplib.SMTP_SSL(n["smtp_host"], port, timeout=30, context=tls)
    else:
        s = smtplib.SMTP(n["smtp_host"], port, timeout=30)
    with s:
        if port != 465:
            s.starttls(context=tls)
        s.login(n["smtp_user"], n["smtp_pass"])
        s.send_message(msg)
    size = len(msg.as_bytes())
    meter(int(size * FRAMING) + TCP_BYTES + TLS_BYTES + 3000)
    net_note({"method": "SMTP", "url": f"smtp://{n['smtp_host']}:{port}", "site": n["smtp_host"], "ok": True, "status": 250, "up": size,
              "fields": "login (hidden), From, To, Subject, text" + (", HTML" if html_body else "") + (f", attachment {attach[0]}" if attach else "")
              + f"; message {size / 1024:.1f} KB"})


def logo_file(name=None):
    """The logo's file for documents: the dark-ink copy, for light paper (a dark page or tone turns it light).
    There is one logo; a layout that wants none never asks."""
    return os.path.join(ROOT, "web", "logo-ink.svg")


def lan_url():
    """This machine's address on the local network, for links the phone opens. Set public_url
    in config.local.json (a Tailscale name, say) so the links work away from home Wi-Fi too."""
    if CFG.get("public_url"):
        return CFG["public_url"].rstrip("/")
    port = CFG.get("port", 8787)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
            sk.connect(("10.255.255.255", 1))
            return f"http://{sk.getsockname()[0]}:{port}"
    except OSError:
        return f"http://localhost:{port}"


def push_icon():
    """The card logo the phone shows on each push (ntfy on Android). The phone fetches it itself,
    so it loads wherever the push's links do. push_icon in config.local.json points elsewhere."""
    return CFG.get("push_icon") or f"{lan_url()}/favicon.png"


# ---------------------------------------------------------------- sealed pushes (AES-256-CBC)
# A dossier can seal what it sends. The text is encrypted here, before it leaves the machine,
# so ntfy.sh and anyone holding the topic name see only ciphertext. The format is the one
# `openssl enc -aes-256-cbc -pbkdf2 -md sha256` writes ("Salted__", an 8-byte salt, then the
# blocks), so the phone side can open it with Piquet's decoder page or with openssl itself.
# Standard library only, so AES is written out here. Only encryption is needed on this side.

SEAL_ITER = 100_000


def _rotl8(x, n):
    return ((x << n) | (x >> (8 - n))) & 0xFF


def _xt(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else a << 1


def _aes_sbox():
    sbox, p, q = [0] * 256, 1, 1
    while True:
        p = p ^ ((p << 1) & 0xFF) ^ (0x1B if p & 0x80 else 0)
        q ^= (q << 1) & 0xFF
        q ^= (q << 2) & 0xFF
        q ^= (q << 4) & 0xFF
        if q & 0x80:
            q ^= 0x09
        sbox[p] = q ^ _rotl8(q, 1) ^ _rotl8(q, 2) ^ _rotl8(q, 3) ^ _rotl8(q, 4) ^ 0x63
        if p == 1:
            break
    sbox[0] = 0x63
    return sbox


SBOX = _aes_sbox()


def _aes_keys(key):
    """AES-256 key schedule: 15 round keys of 16 bytes."""
    w = [list(key[i:i + 4]) for i in range(0, 32, 4)]
    rcon = 1
    for i in range(8, 60):
        t = list(w[i - 1])
        if i % 8 == 0:
            t = [SBOX[b] for b in t[1:] + t[:1]]
            t[0] ^= rcon
            rcon = _xt(rcon)
        elif i % 8 == 4:
            t = [SBOX[b] for b in t]
        w.append([w[i - 8][j] ^ t[j] for j in range(4)])
    return [sum(w[r * 4:r * 4 + 4], []) for r in range(15)]


def _aes_block(rk, s):
    s = [s[i] ^ rk[0][i] for i in range(16)]
    for rnd in range(1, 15):
        s = [SBOX[b] for b in s]
        s = [s[((c + r) % 4) * 4 + r] for c in range(4) for r in range(4)]
        if rnd != 14:
            m = []
            for c in range(4):
                a0, a1, a2, a3 = s[c * 4:c * 4 + 4]
                t = a0 ^ a1 ^ a2 ^ a3
                m += [a0 ^ t ^ _xt(a0 ^ a1), a1 ^ t ^ _xt(a1 ^ a2), a2 ^ t ^ _xt(a2 ^ a3), a3 ^ t ^ _xt(a3 ^ a0)]
            s = m
        s = [s[i] ^ rk[rnd][i] for i in range(16)]
    return s


def seal(text, cipher, iters=SEAL_ITER):
    """Encrypt text with the cipher phrase. Returns base64 that openssl and the decoder open."""
    salt = os.urandom(8)
    dk = hashlib.pbkdf2_hmac("sha256", cipher.encode("utf-8"), salt, iters, 48)
    rk, prev = _aes_keys(dk[:32]), list(dk[32:])
    data = text.encode("utf-8")
    data += bytes([16 - len(data) % 16]) * (16 - len(data) % 16)
    out = bytearray()
    for i in range(0, len(data), 16):
        prev = _aes_block(rk, [data[i + j] ^ prev[j] for j in range(16)])
        out += bytes(prev)
    return base64.b64encode(b"Salted__" + salt + bytes(out)).decode("ascii")


def cipher_of(enc):
    """The phrase a sealed push is opened with: key, value and phrase, joined."""
    return f"{enc['key']}-{enc['value']}-{enc['phrase']}"


def cipher_fp(cipher):
    """A short fingerprint shown on each sealed push, so the reader knows which cipher opens it."""
    return hashlib.sha256(("piquet:" + cipher).encode("utf-8")).hexdigest()[:6].upper()


# What a publication can seal. AES needs the key to open; the others are classic ciphers to solve for
# fun and protect nothing, and each is undone the same way on the decoder page.
MORSE = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", (".- -... -.-. -.. . ..-. --. .... .. .--- -.- .-.. -- -. --- .--. --.- .-. ... - ..- ...- .-- -..- -.-- --.. "
             "----- .---- ..--- ...-- ....- ..... -.... --... ---.. ----.").split()))


def shift_text(text, step):
    """Each letter moved along the alphabet by step(n), n counting letters only; the rest stays."""
    out, n = [], 0
    for ch in text:
        base = 65 if "A" <= ch <= "Z" else 97 if "a" <= ch <= "z" else 0
        if base:
            ch = chr((ord(ch) - base + step(n)) % 26 + base)
            n += 1
        out.append(ch)
    return "".join(out)


def rail_fence(text, rails):
    rows = [[] for _ in range(rails)]
    r, down = 0, 1
    for ch in text:
        rows[r].append(ch)
        if rails > 1:
            down = 1 if r == 0 else -1 if r == rails - 1 else down
            r += down
    return "".join("".join(x) for x in rows)


def vigenere(text, key):
    ks = [ord(c) - 97 for c in key.lower() if "a" <= c <= "z"]
    if not ks:
        raise ValueError("A Vigenère key needs letters")
    return shift_text(text, lambda n: ks[n % len(ks)])


def seal_num(key, low, high, what):
    try:
        n = int(str(key).strip())
    except ValueError:
        raise ValueError(f"{what} key is a number from {low} to {high}")
    if not low <= n <= high:
        raise ValueError(f"{what} key is a number from {low} to {high}")
    return n


SEAL_METHODS = {
    "aes": ("AES-256", lambda t, k: seal(t, k) if k else (_ for _ in ()).throw(ValueError("AES needs a key"))),
    "vigenere": ("Vigenère", vigenere),
    "caesar": ("Caesar shift", lambda t, k: shift_text(t, lambda n: seal_num(k, 1, 25, "A Caesar"))),
    "atbash": ("Atbash", lambda t, k: "".join(chr(155 - ord(c)) if "A" <= c <= "Z" else chr(219 - ord(c)) if "a" <= c <= "z" else c for c in t)),
    "rail": ("Rail fence", lambda t, k: rail_fence(t, seal_num(k, 2, 12, "A rail fence"))),
    "morse": ("Morse code", lambda t, k: " ".join("/" if c.isspace() else MORSE[c] for c in t.upper() if c.isspace() or c in MORSE)),
}


def seal_block(method, text, key=""):
    """A message sealed for a publication. The message and the key go no further than this call."""
    from piquet.briefs import known  # imported when called: defined later
    if not known(method, SEAL_METHODS):
        raise ValueError("No such cipher")
    if not str(text or "").strip():
        raise ValueError("There is nothing to seal")
    return SEAL_METHODS[method][1](str(text)[:4000], str(key or ""))


def openssl_line(enc, blob="PASTE-THE-MESSAGE-HERE"):
    c = cipher_of(enc).replace("'", "'\\''")
    return (f"echo '{blob}' | openssl enc -d -aes-256-cbc -pbkdf2 -iter {enc.get('iter', SEAL_ITER)} "
            f"-md sha256 -a -A -pass 'pass:{c}'")


# ---------------------------------------------------------------- ntfy, with rate limits
# Every push goes through ntfy_publish: one at a time, at least 1.2 s apart, at most 60 an hour and
# 240 a day across every dossier, and a 429 from ntfy holds all pushes for as long as it asks
# (10 minutes when it does not say). Well inside ntfy.sh's free limits, so this install never gets
# its address throttled. Every push ends with where these shared counts stand, itself included, so
# each phone sees how close all dossiers together are to the caps.

NTFY_LOCK = threading.RLock()
NTFY_STATE = {"last": 0.0, "until": 0.0}
PUSH_PER_HOUR, PUSH_PER_DAY = 60, 240


def since_midnight():
    """Local midnight today, as a timestamp: "today" in the push counts starts there."""
    return datetime.now(TZ).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()


def push_counts():
    now, m0 = time.time(), since_midnight()
    t = [x for x in kv_get("push_times", []) or [] if now - x < 86400]
    return {"hour": sum(1 for x in t if now - x < 3600), "day": sum(1 for x in t if x >= m0), "hold": max(0, int(NTFY_STATE["until"] - now)),
            "per_hour": PUSH_PER_HOUR, "per_day": PUSH_PER_DAY}


# Pushes carry no emoji but flags: no ntfy tags, and any other pictograph in a heading or headline is
# dropped. A flag is a pair of regional letters; a stray one on its own is dropped too.
EMOJI = re.compile("[\U0001F000-\U0001F1E5\U0001F200-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\u2300-\u23FF\uFE0F\u200D\u20E3]"
                   "|(?<![\U0001F1E6-\U0001F1FF])[\U0001F1E6-\U0001F1FF](?![\U0001F1E6-\U0001F1FF])")


# Zero-width marks some wires put inside words as watermarks. Invisible, but they break search on the phone.
ZERO_WIDTH = re.compile("[\u200B\u200C\u200E\u200F\u2060\uFEFF\u00AD]")


def no_emoji(text):
    # Runs of spaces inside a line fold to one; a line's leading indent is kept.
    return re.sub(r"(?<=\S)[ \t]{2,}", " ", ZERO_WIDTH.sub("", EMOJI.sub("", text))) if text else text


def limits_line():
    """The shared counts as the next push will make them: that push counted, every dossier's
    pushes and phone requests in, whichever dossier sent or asked. Call it under NTFY_LOCK."""
    pc = push_counts()
    reqs = sum(1 for x in req_stamps() if time.time() - x < 3600)
    return (f"Limits: requests {reqs}/{REQ_MAX_PER_HOUR} this hour · pushes "
            f"{pc['hour'] + 1}/{PUSH_PER_HOUR} this hour, {pc['day'] + 1}/{PUSH_PER_DAY} today")


@counted_as("phones")
def ntfy_publish(server, topic, title, message, priority="default", click=None, actions=None,
                 markdown=False, file=None, filename=None, limits=True):
    """limits: end the message with the shared counts. False when the caller put them in already
    (a sealed push carries them inside the seal)."""
    if standby():
        raise RuntimeError(f"{APP} is stopped; nothing is pushed until it is resumed on the System page")
    if topics_held():
        raise RuntimeError("This install looks copied: its dossiers share topics with another one. Pick on Dossiers first.")
    with NTFY_LOCK:
        now = time.time()
        if now < NTFY_STATE["until"]:
            raise RuntimeError(f"ntfy asked {APP} to slow down; pushes resume in {int(NTFY_STATE['until'] - now) // 60 + 1} min")
        times = [x for x in kv_get("push_times", []) or [] if now - x < 86400]
        if sum(1 for x in times if now - x < 3600) >= PUSH_PER_HOUR:
            raise RuntimeError(f"Push limit: {PUSH_PER_HOUR} an hour already sent. Held to protect the ntfy quota.")
        if sum(1 for x in times if x >= since_midnight()) >= PUSH_PER_DAY:
            raise RuntimeError(f"Push limit: {PUSH_PER_DAY} a day already sent. Held to protect the ntfy quota.")
        wait = NTFY_STATE["last"] + 1.2 - now
        if wait > 0:
            time.sleep(wait)
        title, message = no_emoji(title).strip(), no_emoji(message)
        tail = "\n\n" + limits_line() if limits else ""
        q = {"title": title[:200], "priority": priority, "icon": push_icon()}
        if click:
            q["click"] = click
        if actions:
            q["actions"] = "; ".join(actions)
        if markdown:
            q["markdown"] = "yes"
        if file is not None:
            q.update(message=message[:3200 - len(tail)] + tail, filename=filename or "brief.txt")
            body, method = (file if isinstance(file, bytes) else no_emoji(file).encode("utf-8")), "PUT"
        else:
            body = message.encode("utf-8")[:3900 - len(tail.encode("utf-8"))].decode("utf-8", "ignore") + tail
            body, method = body.encode("utf-8"), "POST"
        req = Request(f"{server.rstrip('/')}/{quote(topic)}?{urlencode(q)}", data=body, method=method,
                      headers={"User-Agent": f"{APP}/{VERSION['commit']}"})
        try:
            with OPENER.open(req, timeout=60) as r:
                code = r.status
        except HTTPError as e:
            if e.code == 429:
                try:
                    hold = int(e.headers.get("Retry-After") or 600)
                except (TypeError, ValueError):
                    hold = 600
                NTFY_STATE["until"] = time.time() + max(60, min(3600, hold))
            raise
        finally:
            NTFY_STATE["last"] = time.time()
        kv_set("push_times", times + [time.time()])
        return code


NTFY_LIMITS = {}  # server -> (checked, limits)
NTFY_FILE_DEFAULT = 2 * 1024 * 1024  # what ntfy.sh takes from a phone without an account


@counted_as("phones")
def ntfy_limits(server):
    """What this ntfy server takes as attachments, in bytes: {"file": one file, "left": what is left of
    the visitor's total}. Read from its /v1/account (no account needed), at most once an hour; ntfy.sh's
    figure when the server does not say."""
    server = server.rstrip("/")
    hit = NTFY_LIMITS.get(server)
    if hit and time.time() - hit[0] < 3600:
        return hit[1]
    out = {"file": NTFY_FILE_DEFAULT, "left": None}
    try:
        with OPENER.open(Request(f"{server}/v1/account", headers={"User-Agent": APP}), timeout=15) as r:
            a = json.loads(r.read(20_000))
        out = {"file": int(a["limits"]["attachment_file_size"]) or NTFY_FILE_DEFAULT,
               "left": (a.get("stats") or {}).get("attachment_total_size_remaining")}
    except Exception as e:
        log(f"push: could not read the attachment limit of {server} ({e}); taking {NTFY_FILE_DEFAULT // 1048576} MB")
    NTFY_LIMITS[server] = (time.time(), out)
    return out


def size_mb(n):
    return f"{n / 1048576:.1f} MB"


@counted_as("phones")
def topic_in_use(server, topic):
    """True when ntfy already holds messages on this topic, so a new topic never lands on one
    another install or device is using. One small request, made only when a topic is issued."""
    try:
        with OPENER.open(Request(f"{server.rstrip('/')}/{quote(topic)}/json?poll=1&since=all",
                                 headers={"User-Agent": APP}), timeout=15) as r:
            raw = r.read(20_000).decode("utf-8", "replace")
        return any('"event":"message"' in x.replace(" ", "") for x in raw.splitlines())
    except Exception as e:
        log(f"dossiers: could not check {topic[:12]}… on ntfy ({e}); its 192 random bits stand on their own")
        return False


def new_topic(server=NTFY, prefix="watch-"):
    """A topic in the usual format (watch- and 32 random characters, 192 bits) that this install
    has never issued and ntfy has no messages on. Every topic issued is remembered for good, so
    one is never handed out twice, even after its dossier is deleted."""
    issued = set(kv_get("topics_issued", []) or [])
    for d in kv_get("dossiers", []) or []:
        issued |= {d.get("topic"), d.get("req_topic")}
    for _ in range(8):
        t = prefix + secrets.token_urlsafe(24)
        if t in issued or topic_in_use(server, t):
            continue
        kv_set("topics_issued", sorted(issued - {None, ""} | {t}))
        return t
    raise RuntimeError("Could not issue a unique topic. Try again.")


# ---------------------------------------------------------------- a copied install
# Every topic is issued on its own install, but a copied SD card or data folder carries the same dossiers and so the
# same topics: two installs would push to the same phones and answer the same requests. Each install keeps a mark of
# the machine and folder it runs on; when the mark changes and there are dossiers, their topics are held (nothing is
# sent, no request is read) until the host picks New topics for this copy or This is the same install, on Dossiers.
def install_mark():
    """What tells this install apart from a copy of it: the board's serial (a Raspberry Pi's), the system's machine id,
    the network card's address where there is no board serial, and the data folder's full path."""
    import uuid

    def rd(p):
        try:
            with open(p, "rb") as f:
                return f.read().strip(b"\0\n ").decode("ascii", "replace")
        except OSError:
            return ""
    serial = rd("/sys/firmware/devicetree/base/serial-number")
    if not serial:
        m = re.search(r"^Serial\s*:\s*(\w+)", rd("/proc/cpuinfo"), re.M)
        serial = m.group(1) if m and m.group(1).strip("0") else ""
    mid = rd("/etc/machine-id") or rd("/var/lib/dbus/machine-id")
    node = uuid.getnode()
    mac = "" if serial or node >> 40 & 1 else f"{node:012x}"     # a made-up address (no card found) changes every run
    return hashlib.sha256("|".join((serial, mid, mac, os.path.realpath(DATA))).encode()).hexdigest()[:32]


def install_check():
    """At start: the first run keeps this install's mark; a changed mark with dossiers on hand holds their topics."""
    mark, kept = install_mark(), kv_get("install_mark")
    has = any(d.get("topic") for d in kv_get("dossiers", []) or [])
    if kept == mark:
        return
    if kept and has:
        if not kv_get("install_moved"):
            kv_set("install_moved", {"at": time.time()})
            log("dossiers: this install was copied or moved; pushes held until a choice is made on Dossiers")
        return
    kv_set("install_mark", mark)


def topics_held():
    return bool(kv_get("install_moved"))


def install_resolve(how):
    """new: every dossier gets new topics, the old ones left to the install this was copied from (no last notice,
    since that install still uses them). same: the topics stay, the machine or folder only changed."""
    if how not in ("new", "same"):
        raise ValueError("Pick new or same")
    if how == "new":
        with DOSSIER_LOCK:
            ds = dossiers()
            for d in ds:
                if d.get("topic"):
                    d.update(topic=new_topic(d["server"], "watch-"), req_topic=new_topic(d["server"], "watchreq-"), token=secrets.token_urlsafe(18))
                    kv_set("alerted:" + d["id"], None)
            save_dossiers(ds)
        kv_set("req_seen", [])
        kv_set("req_since_ts", None)
    kv_set("install_mark", install_mark())
    kv_set("install_moved", None)
    return {"ok": True, "how": how}


# ---------------------------------------------------------------- dossiers
# A dossier is one ntfy subscription with its own topic, its own choice of what to send and its
# own layout: heading, links, summaries, attachments, priority, and optional sealing. Each has a
# private request topic too, so "brief" sent from one phone answers that phone's dossier only.
# Dossiers never share a topic, so phones and installs never cross.

DOSSIER_KINDS = [("alert", "Flash, Immediate and local alerts"), ("brief", "Scheduled briefs"),
                 ("handoff", "Weekly and monthly handoffs"), ("update", f"{APP} updates"),
                 ("social", "Social posts you marked Push"), ("sc", "Simply Cyber daily report"),
                 ("module", "Your pages")]
HEADINGS = ("teletype", "plain", "custom")
PRIORITIES_NTFY = ("auto", "min", "low", "default", "high", "urgent")
ATTACH_AS = ("text", "pdf")
# The brief push, part by part, in the order the reader sets. Unticked parts are left out.
PUSH_SECTIONS = {"header": ("Header", "A teletype line: app, brief, time of the brief and dossier"),
                 "warn": ("Warnings", "May be missing news, and data cap notices"),
                 "bluf": ("BLUF", "Your highest ranked event in one line, and the window's counts"),
                 "changes": ("What changed", "New, escalated and faded since the last brief, in one line"),
                 "homefront": ("HOMEFRONT", "Your area: its events and the nearest hazard"),
                 "conus": ("CONUS", "The rest of your country"),
                 "oconus": ("OCONUS", "Everywhere else"),
                 "top": ("Top events", "The next highest ranked events in one list, whatever the zone"),
                 "shows": ("Shows", "New episodes of the shows you follow, one line each"),
                 "radio": ("Radio", "Stories heard on your stations, your area first, one line each"),
                 "footer": ("Footer", "When ages are counted from, and what the attachment holds")}
PUSH_SIGNS = ("prosign", "word", "none")
# Which push priority each kind of message gets: auto keeps Piquet's choice (alerts high, a tripwire
# close by urgent, briefs default).
PUSH_PRIO_KINDS = {"brief": "Briefs", "flash": "Flash alerts", "immediate": "Immediate alerts",
                   "tripwire": "Tripwires (danger nearby)", "other": "Other alerts (local, pages, flags)",
                   "notice": "Notices (updates, data cap, missing news)"}
PUSH_DEFAULT = {"sections": ["header", "bluf"], "per_zone": 3, "summary": True, "flags": True,
                "sign": "prosign", "where": True, "age": True, "source": False, "figures": False, "counts": True,
                "hazards": True, "alert_why": True, "alert_posted": True, "alert_gist": True, "alert_figures": False,
                "click": True, "prio": {k: "auto" for k in PUSH_PRIO_KINDS}}
# A dossier's own focus: what it reads and receives instead of the shared picture. Its picks' outlets and
# searches are pulled for it alone and never reach the briefs, the pages or any other dossier. Its
# priorities follow the general ones, or its own.
FOCUS_DEFAULT = {"on": False, "religion": {"faiths": [], "scope": []},
                 "sports": {"sports": [], "scope": []}, "leans": [], "pol": {"d": [], "w": [], "k": [], "t": []}, "topics": [], "words": [], "outlets": [],
                 "alert": True, "min_sources": 1, "rank_mode": "general",
                 "rank": {"topics": {}, "zones": {}, "regions": {}, "words": []}}
# Starting points for a new dossier: what it carries and how it reads. The editor can change any of it.
DOSSIER_RECIPES = {
    "briefs": {"label": "Daily briefs", "about": "The pre-brief, mid-day and post-brief, plus Flash alerts.",
               "sends": {"briefs": ["AM", "MD", "PM"], "alert_levels": ["FLASH"], "local": False, "tripwire": True}},
    "breaking": {"label": "Breaking alerts", "about": "Flash and Immediate events, your area and danger nearby. No scheduled briefs.",
                 "sends": {"briefs": [], "alert_levels": ["FLASH", "IMMEDIATE"], "local": True, "tripwire": True}},
    "local": {"label": "My area", "about": "The morning brief, events that name your area and danger nearby.",
              "sends": {"briefs": ["AM"], "alert_levels": [], "local": True, "tripwire": True}},
    "beat": {"label": "A beat", "about": "Only events naming your words, regions or groups: briefs and alerts on them.",
             "sends": {"briefs": ["AM", "PM"], "alert_levels": ["FLASH", "IMMEDIATE"], "local": False, "tripwire": False},
             "filter": {"min_sources": 1}},
    "focus": {"label": "Its own topic", "about": "Only what you pick for it (a faith, a sport, a political lean, your words), "
                       "pulled for it alone, with its own priorities if you like. Your briefs and other dossiers are untouched.",
              "sends": {"briefs": ["AM", "PM"], "alert_levels": [], "local": False, "tripwire": False}, "focus": True},
    "faith": {"label": "A faith", "about": "Pick the faith and it is built for you: its own outlets and its dioceses or bodies read for it, "
                       "Today's readings, its news by itself, nothing sports.",
              "sends": {"briefs": ["AM", "PM"], "alert_levels": [], "local": False, "tripwire": False}, "focus": True, "faith": True},
    "publication": {"label": "Print publication", "about": "The morning brief as a paper to print: a PDF set like a newspaper, sent with its push.",
                    "sends": {"briefs": ["AM"], "alert_levels": [], "local": False, "tripwire": False},
                    "layout": "publication", "attach": "pdf"},
    "radio": {"label": "Local radio", "about": "The morning and evening briefs led by the stories heard on the stations you pick on the Radio page.",
              "sends": {"briefs": ["AM", "PM"], "alert_levels": [], "local": False, "tripwire": False},
              "layout": {"preset": "custom", "sections": ["radio", "homefront", "conus", "oconus"], "page": "phone", "detail": "compact"},
              "push": ["header", "radio", "bluf"]},
    "everything": {"label": "Everything", "about": "Every brief and alert, handoffs, your pages, social posts and the Simply Cyber report.",
                   "sends": {"briefs": ["AM", "MD", "PM"], "alert_levels": ["FLASH", "IMMEDIATE"], "local": True,
                             "tripwire": True, "handoff": True, "social": True, "sc": True, "modules": "all"}},
}
DOSSIER_LOOKS = {
    "short": {"label": "Short", "about": "The header and BLUF. No outlets or links in the push.",
              "format": {"max_items": 4, "links": False, "outlets": False, "basis": False, "markdown": False},
              "push": {"sections": ["header", "bluf"], "per_zone": 2, "where": True, "age": True,
                       "alert_gist": False, "alert_posted": False}},
    "standard": {"label": "Standard", "about": "As Piquet sends it out of the box: the header and BLUF.",
                 "format": {"max_items": 6, "links": True, "outlets": True, "basis": False}, "push": {}},
    "detailed": {"label": "Detailed", "about": "The header and BLUF with outlets and figures, and the basis on alerts.",
                 "format": {"max_items": 10, "links": True, "outlets": True, "basis": True, "markdown": True},
                 "push": {"per_zone": 5, "source": True, "figures": True, "alert_figures": True}},
}


# The tearline brief: a fax-style sheet of plain type and no pictures, a page or a few, of what the editor
# picked by rule, sent on its own times or with the briefs. A cover sheet before it may carry pictures.
TEAR_RULES = {"stories": "Stories", "figures": "Figures", "deps": "Troop counts", "coms": "Commands", "dates": "Dates ahead", "note": "Note"}
TEAR_WHEN = {"own": "On its own times", "with": "With each brief", "both": "Both"}
TEAR_UNITS = {"chars": "Characters", "lines": "Lines"}
TEAR_LINE_CHARS = 78  # what a line of the sheet holds, for a limit set in lines
TEAR_HEAD = ("from", "to", "subject", "handling")
TEAR_DEFAULT = {"on": False, "when": "own", "times": ["06:00"], "pages": 1, "unit": "chars", "len": 240, "cover": False,
                "head": {"from": "", "to": "", "subject": "", "handling": ""},
                "rules": [{"k": "stories", "lv": "PRIORITY", "n": 5, "secs": [], "look": "lines"}, {"k": "figures"}]}


def clean_tear(t, cur=None):
    """A dossier's tearline settings, checked field by field."""
    from piquet.briefs import DOC_SECTIONS  # imported when called: defined later
    t = t if isinstance(t, dict) else {}
    c = json.loads(json.dumps(cur or TEAR_DEFAULT))
    times = t.get("times", c.get("times") or [])
    times = times.split(",") if isinstance(times, str) else times if isinstance(times, list) else []
    good = []
    for x in times[:6]:
        m = re.fullmatch(r"\s*(\d{1,2}):?(\d{2})\s*", str(x))
        if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
            good.append(f"{int(m.group(1)):02d}:{m.group(2)}")
    rules = []
    for r in (t.get("rules") if isinstance(t.get("rules"), list) else c.get("rules") or [])[:12]:
        if not isinstance(r, dict) or r.get("k") not in TEAR_RULES:
            continue
        k = r["k"]
        one = {"k": k}
        if k == "stories":
            one.update(lv=r.get("lv") if r.get("lv") in LEVELS else "ROUTINE", n=max(1, min(30, as_int(r.get("n"), 5))),
                       secs=[x for x in dict.fromkeys(r.get("secs") if isinstance(r.get("secs"), list) else []) if x in DOC_SECTIONS][:12],
                       look="line" if r.get("look") == "line" else "lines")
        elif k == "deps":
            one["n"] = max(1, min(12, as_int(r.get("n"), 5)))
        elif k == "coms":
            one["n"] = max(1, min(11, as_int(r.get("n"), 6)))
        elif k == "dates":
            one.update(days=max(1, min(60, as_int(r.get("days"), 7))), n=max(1, min(20, as_int(r.get("n"), 5))))
        elif k == "note":
            one["text"] = clean(str(r.get("text") or ""))[:600]
        rules.append(one)
    head = t.get("head") if isinstance(t.get("head"), dict) else c.get("head") or {}
    return {"on": bool(t.get("on", c.get("on"))), "when": t.get("when") if t.get("when") in TEAR_WHEN else c.get("when", "own"),
            "times": list(dict.fromkeys(good)), "pages": max(1, min(6, as_int(t.get("pages", c.get("pages")), 1))),
            "unit": t.get("unit") if t.get("unit") in TEAR_UNITS else c.get("unit", "chars"),
            "len": max(20, min(2000, as_int(t.get("len", c.get("len")), 240))), "cover": bool(t.get("cover", c.get("cover"))),
            "head": {k: clean(str(head.get(k) or ""))[:120] for k in TEAR_HEAD}, "rules": rules}


def tear_items(d, b, t):
    """What the sheet prints, rule by rule: (heading, [entries]), each entry (level, text)."""
    from piquet.briefs import DOC_SECTIONS, brief_doc, tidy_url  # imported when called: defined later
    doc = brief_doc(b, False, tidy_url, {"preset": "piquet"}, d)
    cap = t["len"] if t["unit"] == "chars" else t["len"] * TEAR_LINE_CHARS
    def clipt(x):
        x = re.sub(r"\s+", " ", x or "").strip()
        return x if len(x) <= cap else x[:cap].rsplit(" ", 1)[0].rstrip(",;:") + "..."
    out, seen = [], set()
    for r in t["rules"]:
        k = r["k"]
        if k == "stories":
            rows = []
            for sec in doc["sections"]:
                if r["secs"] and sec["key"] not in r["secs"]:
                    continue
                for e in sec["items"]:
                    key = e.get("id") or e.get("headline") or e.get("name")
                    if e.get("kind") != "event" or key in seen or LEVELS.index(e["level"]) > LEVELS.index(r["lv"]):
                        continue
                    seen.add(key)
                    rows.append(e)
            rows.sort(key=lambda e: (LEVELS.index(e["level"]), -e.get("rank", 0)))
            ents = []
            for e in rows[:r["n"]]:
                meta = " / ".join(x for x in (e.get("meta") or [])[:1] if x)
                text = e["headline"].upper() + (f" ({meta})" if meta else "")
                if r["look"] == "lines" and (e.get("gist") or e.get("summary")):
                    text += " -- " + (e.get("gist") or e.get("summary"))
                ents.append((e["level"], clipt(text)))
            name = "STORIES" + (f": {', '.join(DOC_SECTIONS[x][0].upper() for x in r['secs'])}" if r["secs"] else "") \
                + ("" if r["lv"] == "ROUTINE" else f" ({r['lv']} AND ABOVE)")
            out.append((name, ents))
        elif k == "figures":
            lv = doc.get("levels") or {}
            ents = [("", "  ".join(f"{x}: {lv.get(x, 0):,}" for x in LEVELS))]
            ents += [("", clipt(f"{v} {k_}".upper())) for v, k_ in (doc.get("stats") or [])[:6]]
            out.append(("FIGURES", ents))
        elif k == "deps":
            snap = deps_snapshot() or {}
            ents = [("", clipt(f"{f['force'].upper()}: {f['troops']:,} TROOPS" + (f" ACROSS {f['n']} POSTS" if f["n"] > 1 else "")
                               + f" -- {'; '.join(f['posts'][:3])}" + (f" (AS OF {f['asof']})" if f.get("asof") else "")))
                    for f in (snap.get("forces") or [])[:r["n"]]]
            out.append(("TROOP COUNTS (OFFICIAL COUNTS AND NEWS ESTIMATES)", ents))
        elif k == "coms":
            snap = coms_snapshot() or {}
            ents = [("", clipt(f"{x['short']}: {'; '.join(com_lines(x, False))}".upper())) for x in (snap.get("commands") or []) if x["kind"] == "area"][:r["n"]]
            out.append(("COMBATANT COMMANDS", ents))
        elif k == "dates":
            try:
                items = cal_view("all", r["days"]).get("items") or []
            except Exception:
                items = []
            out.append((f"DATES AHEAD ({r['days']} DAYS)", [("", clipt(f"{x.get('day') or x.get('date')}: {x['name']}".upper())) for x in items[:r["n"]]]))
        elif k == "note" and r.get("text"):
            out.append(("NOTE", [("", clipt(r["text"]))]))
    return doc, [x for x in out if x[1]]


TEAR_CSS = ("@page{size:215.9mm 279.4mm;margin:0}*{box-sizing:border-box}html,body{margin:0;background:#fff;color:#000}"
            "body{font:10.5pt/1.32 'P Courier Prime','Courier New',monospace}"
            ".tp{width:215.9mm;height:279.4mm;padding:14mm 16mm;display:flex;flex-direction:column;break-after:page;overflow:hidden}"
            ".tp:last-child{break-after:auto}.th{border:1.4px solid #000;padding:2mm 3mm;display:grid;grid-template-columns:1fr 1fr;gap:.6mm 6mm}"
            ".th div{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.th b{font-weight:700}.th .w{grid-column:1/-1}"
            ".tl{margin:3mm 0 2mm;text-align:center;letter-spacing:.2em;font-size:8.5pt;border-top:1.4px dashed #000;padding-top:1mm}"
            ".tb{flex:1;min-height:0;overflow:hidden}.tb h2{font-size:10.5pt;margin:3mm 0 1mm;letter-spacing:.06em;text-decoration:underline}"
            ".tb p{margin:0 0 1.6mm;padding-left:9mm;text-indent:-9mm;overflow-wrap:anywhere}.tb .lv{font-weight:700}"
            ".tf{font-size:8.5pt;display:flex;justify-content:space-between;border-top:1.4px solid #000;padding-top:1mm;margin-top:2mm}"
            ".cv{width:215.9mm;height:279.4mm;padding:16mm;display:flex;flex-direction:column;gap:5mm;break-after:page;overflow:hidden}"
            ".cv h1{font-size:30pt;letter-spacing:.12em;margin:0;border-bottom:3px double #000;padding-bottom:2mm}"
            ".cv .cvp{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;overflow:hidden}.cv .cvp img{max-width:100%;max-height:100%;object-fit:contain}"
            ".cv .lg{height:16mm;width:auto}.cv table{border-collapse:collapse;font-size:11pt}.cv td{padding:1mm 4mm 1mm 0;vertical-align:top}")

# Pages are filled entry by entry; what the page count cannot hold is counted on the last one.
TEAR_JS = r"""(function(){var d=document,src=d.getElementById("src"),tpl=d.getElementById("tpl"),max=+d.body.getAttribute("data-pages")||1,pages=[];
function page(){var p=tpl.content.firstElementChild.cloneNode(true);d.body.appendChild(p);pages.push(p);return p.querySelector(".tb");}
function over(b){return b.scrollHeight>b.clientHeight+1;}
var b=page(),items=Array.prototype.slice.call(src.children),left=0;
for(var i=0;i<items.length;i++){var it=items[i];b.appendChild(it);if(over(b)){b.removeChild(it);
if(pages.length>=max){left=items.slice(i).filter(function(x){return x.tagName==="P";}).length;break;}
var h=b.lastElementChild&&b.lastElementChild.tagName==="H2"?b.lastElementChild:null;b=page();if(h)b.appendChild(h);b.appendChild(it);}}
if(left){while(b.lastElementChild&&b.lastElementChild.tagName==="H2")b.removeChild(b.lastElementChild);var m=d.createElement("p");m.innerHTML="<b>+"+left+" MORE NOT SHOWN.</b>";while(b.lastChild&&over((b.appendChild(m),b))){b.removeChild(m);var x=b.lastChild;if(!x)break;b.removeChild(x);left++;m.innerHTML="<b>+"+left+" MORE NOT SHOWN.</b>";}}
src.parentNode.removeChild(src);var n=pages.length+(d.querySelector(".cv")?1:0),o=d.querySelector(".cv")?1:0;
pages.forEach(function(p,j){Array.prototype.forEach.call(p.querySelectorAll(".pgn"),function(x){x.textContent="PAGE "+(j+1+o)+" OF "+n;});});
Array.prototype.forEach.call(d.querySelectorAll(".cv .pgn"),function(x){x.textContent="PAGE 1 OF "+n;});})();"""


def tear_html(d, b, t=None):
    """The tearline sheet: a header of who, when and how urgent, a tear line, and the picked entries
    numbered, in typewriter type; a cover sheet first when asked for, which may carry pictures."""
    from piquet.briefs import stamp_fixed  # imported when called: defined later
    from piquet.briefs import PROSIGN, font_face, run_after_fonts  # imported when called: defined later
    t = t or clean_tear((d or {}).get("tear"))
    e_ = html.escape
    doc, parts = tear_items(d, b, t)
    prec = doc.get("precedence") or "ROUTINE"
    h = t["head"]
    name = (d or {}).get("name") or doc.get("app") or "Piquet"
    rows = [("FROM", h["from"] or doc.get("app", "").upper() or "PIQUET"), ("TO", h["to"] or name.upper()),
            ("DTG", doc.get("dtg") or ""), ("PRECEDENCE", f"{PROSIGN.get(prec, 'R')} / {prec}"),
            ("SUBJECT", h["subject"] or f"{doc.get('title', 'BRIEF').upper()} TEARLINE")]
    head = ("<div class=th>" + "".join(f"<div><b>{k}:</b> {e_(v)}</div>" for k, v in rows) + "<div><b class=pgn>PAGE 1 OF 1</b></div>"
            + (f"<div class=w><b>HANDLING:</b> {e_(h['handling'])}</div>" if h["handling"] else "") + "</div>")
    page = (f"<template id=tpl><section class=tp>{head}<div class=tl>- - - - - - - - TEAR HERE - - - - - - - -</div><div class=tb></div>"
            f"<div class=tf><span>{e_(doc.get('dtg') or '')}</span><span class=pgn></span></div></section></template>")
    body, n = [], 0
    for title, ents in parts:
        body.append(f"<h2>{e_(title)}</h2>")
        for lv, text in ents:
            n += 1
            body.append(f"<p>{n}. " + (f"<span class=lv>[{e_(lv)}]</span> " if lv else "") + f"{e_(text)}</p>")
    if not body:
        body.append("<p>NOTHING MET THE RULES THIS TIME.</p>")
    cover = ""
    if t["cover"]:
        img = ""
        evs = [e for s_ in doc["sections"] for e in s_["items"] if e.get("kind") == "event"]
        for e in sorted(evs, key=lambda e: -e.get("rank", 0))[:6]:
            r_ = b["reports"].get(e.get("id")) if e.get("id") else None
            img = e.get("img") or (event_image(r_) if r_ else "")
            if img:
                break
        lg = ""
        try:
            # The app's mark (the P), as on an editorial's covers; a layout set to no logo shows none.
            want = (((d or {}).get("format") or {}).get("layout") or {}).get("logo")
            if want != "none":
                with open(os.path.join(ROOT, "web", "favicon-ink.svg"), "rb") as f:
                    lg = "data:image/svg+xml;base64," + base64.b64encode(f.read()).decode("ascii")
        except OSError:
            pass
        cover = (f"<section class=cv>{f'<img class=lg src={chr(39)}{lg}{chr(39)} alt={chr(39)}{chr(39)}>' if lg else ''}<h1>TEARLINE</h1>"
                 f"<table>" + "".join(f"<tr><td><b>{k}</b></td><td>{e_(v)}</td></tr>" for k, v in rows) + "<tr><td><b>PAGES</b></td><td class=pgn></td></tr></table>"
                 + (f"<div class=cvp><img src='{img}' alt=''></div>" if img else "<div class=cvp></div>") + "</section>")
    js = run_after_fonts(TEAR_JS, {"type"})
    return (f"<!doctype html><html lang=en><meta charset=utf-8><title>Tearline {e_(doc.get('dtg') or '')}</title><style>{font_face('type')}{TEAR_CSS}</style>"
            f"<body data-pages={t['pages']}>{cover}{page}<div id=src style='position:absolute;left:-9999px;width:183mm'>{''.join(body)}</div>{stamp_fixed()}<script>{js}</script></body></html>")


def tear_brief():
    """The brief a tearline on its own times is made from: the newest scheduled one if it is from the
    last 12 hours, or a current one built now."""
    from piquet.briefs import make_brief  # imported when called: defined later
    r = db().execute("SELECT data, created FROM briefs WHERE kind != 'CUR' ORDER BY created DESC LIMIT 1").fetchone()
    if r and time.time() - r[1] < 12 * 3600:
        return json.loads(r[0])
    return make_brief("CUR")


def tear_send(d, b):
    """Send a dossier its tearline sheet: the PDF, or the text file of the same entries when no PDF can be made."""
    from piquet.briefs import html_pdf  # imported when called: defined later
    t = d.get("tear") or {}
    page = tear_html(d, b, clean_tear(t))
    pdf = None if d["encrypt"].get("on") else html_pdf(page)
    doc, parts = tear_items(d, b, clean_tear(t))
    stamp = datetime.now(TZ).strftime("%Y-%m-%d-%H%M")
    if pdf:
        att, name = pdf, f"tearline-{stamp}.pdf"
    else:
        txt = "\n".join([f"TEARLINE {doc.get('dtg') or ''}", ""] + [l for title, ents in parts for l in [title] + [f"  {(f'[{lv}] ' if lv else '')}{x}" for lv, x in ents] + [""]])
        att, name = txt.encode(), f"tearline-{stamp}.txt"
    n = sum(len(e) for _, e in parts)
    return deliver(d, "brief", f"Tearline {doc.get('dtg') or ''}".strip(), f"{n} item{'s' if n != 1 else ''}, {doc.get('precedence', 'ROUTINE').title()}.", None, att, name)


def tear_cycle():
    """Tearlines on their own times: each dossier's, once for each time, within three hours of it."""
    now = datetime.now(TZ)
    for d in dossiers():
        t = d.get("tear") or {}
        if not d.get("active") or not t.get("on") or t.get("when") not in ("own", "both") or not d.get("topic"):
            continue
        sent = kv_get("tear_sent:" + d["id"]) or 0
        for hhmm in t.get("times") or []:
            hh, mm = map(int, hhmm.split(":"))
            slot = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if slot > now:
                slot -= timedelta(days=1)
            if (now - slot).total_seconds() < 3 * 3600 and slot.timestamp() > sent:
                kv_set("tear_sent:" + d["id"], now.timestamp())
                try:
                    tear_send(d, tear_brief())
                    record("push", d["name"], "ok", f"Tearline sent to {d['name']}")
                except Exception as e:
                    record("push", d["name"], "fail", f"Tearline for {d['name']} could not be sent: {e}", traceback.format_exc())
                break


# Scheduled sends: on the weekdays picked (Monday is 0), at a time, a dossier gets the War Room brief and/or
# the PROSE theater report, besides its briefs. Sent by sched_cycle (piquet/editions.py), once per slot, within 3 hours.
SCHED_WHAT = {"war": "War Room brief", "prose": "PROSE theater report"}


def clean_sched(v):
    out = []
    for x in (v if isinstance(v, list) else [])[:6]:
        if not isinstance(x, dict):
            continue
        days = sorted({int(d) for d in x.get("days") or [] if str(d).isdigit() and 0 <= int(d) <= 6})
        m = re.fullmatch(r"\s*(\d{1,2}):?(\d{2})\s*", str(x.get("time") or ""))
        what = [k for k in SCHED_WHAT if k in (x.get("what") or [])]
        if days and what and m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
            out.append({"days": days, "time": f"{int(m.group(1)):02d}:{m.group(2)}", "what": what})
    return out


def dossier_default():
    from piquet.briefs import BRIEF_NAMES  # imported when called: defined later
    return {"id": "", "name": "New dossier", "active": True, "server": NTFY, "topic": "", "req_topic": "", "token": "",
            "created": 0, "sends": {"briefs": list(BRIEF_NAMES), "alert_levels": ["FLASH"], "local": False, "modules": [],
                                    "handoff": False, "handoff_enc": False, "update": False, "social": False, "sc": False,
                                    "requests": True, "tripwire": True},
            "filter": {"words": [], "regions": [], "groups": [], "min_sources": 1, "min_level": "ROUTINE", "tripwire_km": 50, "trip_layers": list(TRIP_LAYERS),
                       "fresh_hours": 6},
            "format": {"heading": "teletype", "custom": "{app} // {title} // {dtg}", "links": True,
                       "outlets": True, "basis": False, "max_items": 6, "attach": True, "attach_as": "text", "markdown": False, "runon": False,
                       "priority": "auto", "control_page": False, "offer": False, "skip_empty": False, "layout": {"preset": "piquet"},
                       "push": json.loads(json.dumps(PUSH_DEFAULT))},
            "encrypt": {"on": False, "key": "", "value": "", "phrase": "", "fp": "", "iter": SEAL_ITER},
            "focus": json.loads(json.dumps(FOCUS_DEFAULT)), "quiet": "", "stats": {}, "tear": json.loads(json.dumps(TEAR_DEFAULT)), "sched": [], "route": {"own": True, "to": []},
            "dest": {"ntfy": True, "chats": []}}


def _merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = _merge(base[k], v) if isinstance(base.get(k), dict) and isinstance(v, dict) else v
    return out


def dossiers():
    """All dossiers. The first call after this update turns the old single phone topic into the
    first dossier, keeping its topic, so a phone already subscribed keeps getting its briefs."""
    ds = kv_get("dossiers")
    if ds is None:
        ds = []
        n = notify_cfg()
        if n.get("ntfy_topic"):
            d = dossier_default()
            d.update(id="d" + secrets.token_hex(4), name="Primary", server=n.get("ntfy_server") or NTFY,
                     topic=n["ntfy_topic"], req_topic=n.get("ntfy_req_topic") or new_topic(n.get("ntfy_server") or NTFY, "watchreq-"), token=n.get("ntfy_token") or secrets.token_urlsafe(18),
                     created=time.time())
            d["sends"].update(briefs=list(n.get("briefs") or []), alert_levels=list(n.get("alert_levels") or []),
                              local=bool(n.get("alert_local")), modules=[m for m in n.get("modules") or [] if m != "simplycyber"],
                              handoff=bool(n.get("handoffs")), update=bool(n.get("updates")),
                              social=True, sc="simplycyber" in (n.get("modules") or []))
            d["filter"]["min_sources"] = int(n.get("alert_min_sources") or 1)
            d["quiet"] = n.get("quiet") or ""
            ds.append(d)
            kv_set("topics_issued", sorted({x for x in (d["topic"], d["req_topic"]) if x}))
            log("dossiers: your phone topic is now the dossier Primary")
        kv_set("dossiers", ds)
    if ds and not kv_get("push_header_bluf"):
        # Brief pushes became a header and the BLUF. Dossiers made before then move to it once.
        for d in ds:
            d.setdefault("format", {}).setdefault("push", {})["sections"] = list(PUSH_DEFAULT["sections"])
        kv_set("dossiers", ds)
        kv_set("push_header_bluf", True)
        log("dossiers: brief pushes are now the header and the BLUF")
    if ds and not kv_get("layout_piquet"):
        # Piquet became the default layout. Dossiers on the old default (Standard) move to it once;
        # one that picked another layout keeps it.
        for d in ds:
            f = d.setdefault("format", {})
            if (f.get("layout") or {}).get("preset", "standard") == "standard":
                f["layout"] = {"preset": "piquet"}
        kv_set("dossiers", ds)
        kv_set("layout_piquet", True)
        log("dossiers: briefs now use the Piquet layout")
    return [_merge(dossier_default(), d) for d in ds]


# Every change to the dossier list reads and writes it under this lock, so a push finishing its
# bookkeeping at the same moment can never write back a dossier that was just deleted or changed.
DOSSIER_LOCK = threading.RLock()


def save_dossiers(ds):
    with DOSSIER_LOCK:
        kv_set("dossiers", ds)


def dossier(did):
    return next((d for d in dossiers() if d["id"] == did), None)


def clean_dossier(b, cur=None):
    """A dossier from the Dossiers page, checked field by field."""
    from piquet.briefs import BRIEF_NAMES, clean_layout  # imported when called: defined later
    d = _merge(dossier_default(), cur or {})
    s, f, fm = b.get("sends") or {}, b.get("filter") or {}, b.get("format") or {}
    d["name"] = clean(str(b.get("name") or d["name"]))[:40] or "Dossier"
    srv = str(b.get("server") or d["server"] or NTFY).strip().rstrip("/")
    if not re.fullmatch(r"https?://[\w.\-]+(:\d+)?(/[\w.\-/]*)?", srv):
        raise ValueError("The ntfy server is an address like https://ntfy.sh")
    d["server"] = srv
    d["sends"].update(
        briefs=[k for k in s.get("briefs", d["sends"]["briefs"]) if k in BRIEF_NAMES],
        alert_levels=[k for k in s.get("alert_levels", d["sends"]["alert_levels"]) if k in LEVELS[:2]],
        modules=[k for k in s.get("modules", d["sends"]["modules"]) if k in MODULES and k != "simplycyber"],
        **{k: bool(s.get(k, d["sends"][k])) for k in ("local", "handoff", "handoff_enc", "update", "social", "sc", "requests", "tripwire")})
    words = f.get("words", d["filter"]["words"])
    words = words.split(",") if isinstance(words, str) else words
    d["filter"].update(words=[clean(str(w))[:40] for w in words if clean(str(w))][:20],
                       regions=[r for r in f.get("regions", d["filter"]["regions"]) if r in LEX["regions"]],
                       groups=[x for x in f.get("groups", d["filter"].get("groups") or []) if x in {g["id"] for g in load_groups()}],
                       min_sources=max(1, min(50, int(f.get("min_sources", d["filter"]["min_sources"]) or 1))),
                       min_level=f.get("min_level") if f.get("min_level") in LEVELS else d["filter"]["min_level"],
                       tripwire_km=max(5, min(500, as_int(f.get("tripwire_km", d["filter"]["tripwire_km"]), 50))),
                       fresh_hours=max(1, min(48, as_int(f.get("fresh_hours", d["filter"].get("fresh_hours", 6)), 6))),
                       trip_layers=[k for k in TRIP_LAYERS if k in (f.get("trip_layers") if isinstance(f.get("trip_layers"), list)
                                                                     else d["filter"].get("trip_layers") or list(TRIP_LAYERS))])
    d["format"]["push"] = clean_push(fm.get("push") if isinstance(fm.get("push"), dict) else {}, d["format"].get("push"))
    if isinstance(b.get("focus"), dict):
        d["focus"] = clean_focus(b["focus"], d.get("focus"))
    if isinstance(b.get("tear"), dict):
        d["tear"] = clean_tear(b["tear"], d.get("tear"))
    d["sched"] = clean_sched(b["sched"] if isinstance(b.get("sched"), list) else d.get("sched"))
    d["route"] = clean_route(b.get("route"), d.get("route"))
    from piquet.chatbots import clean_dest  # imported when called: defined later
    d["dest"] = clean_dest(b.get("dest"), d.get("dest"), d.get("id") or "")
    d["format"].update(
        heading=fm.get("heading") if fm.get("heading") in HEADINGS else d["format"]["heading"],
        custom=clean(str(fm.get("custom", d["format"]["custom"])))[:80],
        max_items=max(1, min(15, int(fm.get("max_items", d["format"]["max_items"]) or 6))),
        priority=fm.get("priority") if fm.get("priority") in PRIORITIES_NTFY else d["format"]["priority"],
        attach_as=fm.get("attach_as") if fm.get("attach_as") in ATTACH_AS else d["format"]["attach_as"],
        layout=clean_layout(fm.get("layout") if isinstance(fm.get("layout"), dict) else d["format"].get("layout")),
        **{k: bool(fm.get(k, d["format"].get(k, False))) for k in ("links", "outlets", "basis", "attach", "markdown", "control_page", "offer", "skip_empty", "runon")})
    q = str(b.get("quiet", d["quiet"]) or "").strip()
    if q and not re.fullmatch(r"\d{1,2}:?\d{0,2}\s*-\s*\d{1,2}:?\d{0,2}", q):
        raise ValueError("Quiet hours look like 22:00-06:00")
    d["quiet"] = q
    e = b.get("encrypt")
    if isinstance(e, dict):
        if not e.get("on"):
            d["encrypt"] = dict(dossier_default()["encrypt"])
        elif any(e.get(k) for k in ("key", "value", "phrase")):
            parts = {k: str(e.get(k) or "").strip() for k in ("key", "value", "phrase")}
            if not all(parts.values()):
                raise ValueError("Sealing needs a key, a value and a phrase.")
            if len(parts["phrase"]) < 8:
                raise ValueError("Make the phrase at least 8 characters. Longer is stronger.")
            if any(len(v) > 120 or "\n" in v for v in parts.values()):
                raise ValueError("Key, value and phrase are one line each, 120 characters at most.")
            d["encrypt"] = dict(parts, on=True, iter=SEAL_ITER, fp=cipher_fp(cipher_of(parts)))
        elif not d["encrypt"].get("on"):
            raise ValueError("Sealing needs a key, a value and a phrase.")
    return d


def clean_push(b, cur=None):
    """The push options from the Dossiers page, checked field by field."""
    out = _merge(PUSH_DEFAULT, cur or {})
    if isinstance(b.get("sections"), list):
        out["sections"] = [k for k in dict.fromkeys(b["sections"]) if k in PUSH_SECTIONS]
    if "per_zone" in b:
        out["per_zone"] = max(1, min(10, as_int(b["per_zone"], out["per_zone"])))
    if b.get("sign") in PUSH_SIGNS:
        out["sign"] = b["sign"]
    for k in ("where", "age", "source", "figures", "counts", "summary", "flags", "hazards", "alert_why", "alert_posted", "alert_gist",
              "alert_figures", "click"):
        if k in b:
            out[k] = bool(b[k])
    for k, v in (b.get("prio") or {}).items():
        if k in PUSH_PRIO_KINDS and v in PRIORITIES_NTFY:
            out["prio"][k] = v
    return out


def clean_focus(b, cur=None):
    """A dossier's focus from the Dossiers page, checked field by field."""
    from piquet.briefs import POL_WHERE  # imported when called: defined later
    f = _merge(FOCUS_DEFAULT, cur or {})
    if not isinstance(b, dict):
        return f
    if "on" in b:
        f["on"] = bool(b["on"])
    for kind, key, cat in (("religion", "faiths", faiths()), ("sports", "sports", sports_list())):
        x = b.get(kind)
        if isinstance(x, dict):
            # A scope means something only with a pick: with none picked none is kept, so nothing shows
            # as chosen. A pick with no scope ticked takes the page's own default.
            picks = [k for k in x.get(key) or [] if k in cat][:40]
            scope = [k for k in x.get("scope") or [] if k in INTEREST_SCOPES[kind]]
            f[kind] = {key: picks, "scope": (scope or (["global"] if kind == "religion" else ["national"])) if picks else []}
    if isinstance(b.get("leans"), list):
        f["leans"] = [k for k in b["leans"] if k in leans()]
    if isinstance(b.get("pol"), dict):
        ok = {"d": desks(), "w": {**POL_WHERE, **POL_STATES}, "k": POL_KINDS, "t": POL_TOPICS}
        f["pol"] = {k: [x for x in dict.fromkeys(b["pol"].get(k) or []) if isinstance(x, str) and x in ok[k]][:60] for k in ok}
    if isinstance(b.get("topics"), list):
        f["topics"] = [k for k in b["topics"] if k in dict(RANK_TOPICS)]
    if "words" in b:
        w = b["words"]
        w = w.split(",") if isinstance(w, str) else w or []
        f["words"] = [clean(str(x))[:60] for x in w if len(clean(str(x))) >= 2][:30]
    if isinstance(b.get("outlets"), list):
        f["outlets"] = clean_outlets(b["outlets"])
    for k in ("alert",):
        if k in b:
            f[k] = bool(b[k])
    if "min_sources" in b:
        f["min_sources"] = max(1, min(20, as_int(b["min_sources"], 1)))
    if b.get("rank_mode") in ("general", "own"):
        f["rank_mode"] = b["rank_mode"]
    if isinstance(b.get("rank"), dict):
        f["rank"] = rank_clean(b["rank"])
    return f


def focus_on(d):
    f = d.get("focus") or {}
    return bool(f.get("on") and (f["religion"]["faiths"] or f["sports"]["sports"] or f["leans"] or f["topics"] or f["words"] or pol_picked(f)))


def pol_picked(f):
    return any((f.get("pol") or {}).get(k) for k in "dwkt")


def pol_tags(r, c):
    """What the Politics page makes of one event under settings c: its places, kinds, subjects and
    desks, or None when it is not political news there."""
    cats, focus = r.get("categories") or {}, pol_focus(r)
    if "political" not in cats and "crime" not in cats and not elex_named(focus):
        return None
    us = us_event(r)
    m = pol_match(focus, c, None, us)
    if not m and not us and "political" in sorted(cats, key=lambda k: -cats[k])[:2]:
        low = " " + focus + " "
        kinds, topics = [k for k in (c["kinds"] or POL_KINDS) if pol_rx("k:" + k).search(low)], pol_subject(low, c)
        if (kinds or not c["kinds"]) and topics is not None:
            m = {"scopes": ["oconus"], "kinds": kinds, "topics": topics}
    if not m:
        return None
    m["desks"] = [k for k in desks() if desk_rx(k).search(" " + focus + " ")]
    for _, o in elex_named(focus):
        m["desks"] += [k for k in ("campaigns", {"S": "senate", "H": "house", "G": "governors"}[o]) if k in desks() and k not in m["desks"]]
    return m


def pol_focus_match(f, r):
    """Whether an event meets a dossier's Politics picks: any desk picked, any place, any kind and any
    subject; a group left empty takes all. A label for why, or ""."""
    from piquet.briefs import POL_WHERE  # imported when called: defined later
    P = f.get("pol") or {}
    w = P.get("w") or []
    c = {"national": not w or "national" in w, "states": [x for x in w if x in POL_STATES], "kinds": P.get("k") or [],
         "topics": P.get("t") or [], "words": "", "desks": [], "leans": [], "lean_only": False, "flags": []}
    if w and not c["national"] and not c["states"] and "oconus" not in w:
        return ""
    m = pol_tags(r, c)
    if not m:
        return ""
    if w and not set(w) & set(m["scopes"]):
        return ""
    if P.get("d") and not set(P["d"]) & set(m["desks"]):
        return ""
    bits = [desks()[k]["name"] for k in P.get("d") or [] if k in m["desks"]] + [POL_WHERE.get(x, x) for x in w if x in m["scopes"]] \
        + [POL_KINDS[k][0] for k in P.get("k") or [] if k in m["kinds"]] + [POL_TOPICS[k][0] for k in P.get("t") or [] if k in m["topics"]]
    return "Politics" + (": " + ", ".join(bits[:3]) if bits else "")


def focus_picks(d):
    """[(label, terms, local words)] for each Religion and Sports pick of a dossier's focus."""
    f, out = d["focus"], []
    for k in f["religion"]["faiths"]:
        x = faiths().get(k)
        if x:
            out.append(("religion", k, x["name"], x.get("terms", []) if "global" in f["religion"]["scope"] else [],
                        x.get("local", []) if "local" in f["religion"]["scope"] else []))
    for k in f["sports"]["sports"]:
        x = sports_list().get(k)
        if x:
            sc = f["sports"]["scope"]
            out.append(("sports", k, x["name"], (x.get("national", []) if "national" in sc or "local" in sc else [])
                        + (x.get("international", []) if "international" in sc else []), x.get("local", []) if "local" in sc else []))
    return out


def focus_sources():
    """The outlets dossiers' focuses read, each marked with the dossiers it is for."""
    out = {}
    for d in dossiers():
        if not (d["active"] and focus_on(d)):
            continue
        f = d["focus"]
        cats = []
        if "global" in f["religion"]["scope"] and f["religion"]["faiths"]:
            cats += [("religion", x) for x in interests().get("religion", {}).get("general", [])]
            cats += [("religion", x) for k in f["religion"]["faiths"] for x in faiths().get(k, {}).get("sources", [])]
        sc = set(f["sports"]["scope"]) - {"local"}
        if sc and f["sports"]["sports"]:
            cats += [("sports", x) for x in interests().get("sports", {}).get("general", []) if sc & set(x.get("scope") or ["national"])]
            cats += [("sports", x) for k in f["sports"]["sports"] for x in sports_list().get(k, {}).get("sources", [])
                     if sc & set(x.get("scope") or ["national"])]
        cats += [("politics", x) for k in f["leans"] for x in leans().get(k, {}).get("sources", [])]
        cats += [("dossier", x) for x in f.get("outlets") or []]
        for kind, x in cats:
            s = out.setdefault(x["domain"], interest_src(x, interest=kind, dossier_only=[]))
            if d["id"] not in s["dossier_only"]:
                s["dossier_only"].append(d["id"])
    return list(out.values())


def clean_outlets(xs):
    """A dossier's own outlets: a site, by its address or a feed's, with a name. One per site."""
    out, seen = [], set()
    for x in xs[:40]:
        x = {"domain": x} if isinstance(x, str) else x if isinstance(x, dict) else {}
        raw = str(x.get("feed") or x.get("domain") or "").strip()
        u = raw if "://" in raw else "https://" + raw
        host = (urlparse(u).hostname or "").lower().removeprefix("www.")
        if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", host) or host in seen or blocked(host):
            continue
        seen.add(host)
        o = {"domain": host, "name": clean(str(x.get("name") or ""))[:60] or host}
        # A full address past the site itself is taken as its feed.
        if urlparse(u).path.strip("/") and (x.get("feed") or "://" in raw):
            o["feed"] = u[:300]
        out.append(o)
    return out


def focus_terms(d):
    """The words a dossier's focus searches for: every pick's and its own."""
    return list(dict.fromkeys([t for _, _, _, terms, loc in focus_picks(d) for t in terms + loc] + d["focus"]["words"]))


def discover_outlets(d):
    """Outlets that covered this dossier's focus in the last three days and that Piquet does not read:
    a GDELT search and a Bing News search for its words, counted by site, most reports first."""
    REG.load()
    terms = focus_terms(d)
    if not terms:
        raise ValueError("Pick what this dossier follows first: a faith, a sport, a lean or your own words.")
    mine = {o["domain"] for o in d["focus"].get("outlets") or []}
    hits, names, eg = Counter(), {}, {}

    def note(host, name, title):
        dom = base_domain(host.lower().removeprefix("www."))
        if not dom or dom in mine or blocked(dom) or REG.for_host(dom) or dom in ("news.google.com", "google.com"):
            return
        hits[dom] += 1
        names.setdefault(dom, name or dom)
        eg.setdefault(dom, title)
    errs = []
    try:
        for g in gdelt_doc(terms[:16], 72, max_records=250):
            note(host_of(g.get("url", "")), "", clean(g.get("title", "")))
    except Exception as e:
        errs.append(f"GDELT: {e}")
    try:
        q = " OR ".join(f'"{w}"' if " " in w else w for w in terms[:8])
        for a in gnews_items(q, time.time() - 72 * 3600):
            ou = a["extra"].get("outlet_url") or ""
            if ou:
                note(host_of(ou), a["source"], a["title"])
    except Exception as e:
        errs.append(f"Bing News: {e}")
    if not hits and len(errs) == 2:
        raise RuntimeError("Both searches failed: " + "; ".join(errs))
    return {"terms": terms[:16], "outlets": [{"domain": k, "name": names[k], "hits": n, "example": eg[k]}
                                            for k, n in hits.most_common(20)]}


_FRX = {}


def pick_outlets(kind, key):
    """The names and sites of a faith's or sport's own outlets (Vatican News for Catholic), lowercased:
    everything they publish is about it, whatever words it uses."""
    x = (faiths() if kind == "religion" else sports_list()).get(key) or {}
    names, sites = set(), set()
    for o in x.get("sources") or []:
        names |= {n.lower() for n in [o.get("name", "")] + list(o.get("aka") or []) if n}
        if o.get("domain"):
            sites.add(o["domain"].lower().removeprefix("www."))
    return names, sites


def from_outlets(r, outs, rx=None):
    """Whether one of an event's reports comes from these outlets, by name or by site, or from an outlet
    whose name is one of the pick's own words (Catholic Standard, Baptist Press)."""
    names, sites = outs
    return any((m.get("source") or "").lower() in names or base_domain(host_of(m.get("url") or "")) in sites
               or (rx is not None and rx.own is not None and rx.own.search(m.get("source") or "")) for m in r["members"])


def focus_rx(d):
    """Matchers for a dossier's focus, built once per change."""
    key = (d["id"], json.dumps(d["focus"], sort_keys=True), _INT["at"])
    if key not in _FRX:
        if len(_FRX) > 50:
            _FRX.clear()
        picks = [(kind, name, PickMatch(terms) if terms else None, PickMatch(loc) if loc else None, pick_outlets(kind, key))
                 for kind, key, name, terms, loc in focus_picks(d)]
        _FRX[key] = (picks, PickMatch(d["focus"]["words"]) if d["focus"]["words"] else None)
    return _FRX[key]


# The subject each kind of pick is about, and the subjects an event can be about instead. A pick
# named only in passing (a Catholic high school's football game, a senator's faith in a story on a
# vote) is not news about it.
FOCUS_SUBJECT = {"religion": "religious", "sports": "sports"}
OFF_SUBJECTS = {"sports", "entertainment", "lifestyle"}
# A game or a score, by its headline: "Chaparral vs. Regis Jesuit", "High school roundup/scores", "State XC".
SPORT_HEAD = re.compile(r"\b(?:vs?\.|versus|scores?|roundup|preview|boys|girls|varsity|basketball|football|soccer|volleyball|baseball|softball|hockey|"
                        r"wrestling|lacrosse|swimming|track and field|XC|cross[- ]country|playoffs?|semifinals?|quarterfinals?|state title|team title|"
                        r"tournament|high school|prep sports|class [1-6]a?|[1-6]A|\d-\dA|wins? (?:over|against)|downs?|rally|matchup|QB|quarterback|players|"
                        r"playoff berth|game|championships?|champs|title game|\d(?:st|nd|rd|th)[- ]quarter|overtime|halftime|back-to-back|repeat|"
                        r"undefeated|unbeaten|D[1-8]|division [1-8]|MHSAA|CIF|state finals?)\b", re.I)
# A school or team that carries a faith's name: "Regis Jesuit", "Central Catholic", "Springfield Catholic". Not the
# church's own bodies, which can share the pattern ("Steuben Catholic Charities", "Polish Catholic bishops").
FAITH_SCHOOL = re.compile(r"\b(?:Catholic|Christian|Lutheran|Baptist)\s+(?:Central|Memorial|High|Prep|Academy|North|South|East|West)\b"
                          r"|\bJesuit\b(?!\s+(?:priests?|Father|Fr\.|order|superior|provincial|[Bb]rothers?))"
                          r"|\b[A-Z][\w.'’-]*\s+(?:Catholic|Jesuit|Christian|Lutheran|Baptist|Adventist|Episcopal|Methodist|Hebrew|Islamic)\b"
                          r"(?!\s+(?:Church|Charities|[Bb]ishops?|Conference|University|News|Herald|Register|Reporter|Diocese|Archdiocese|faithful|leaders?|priests?|"
                          r"clergy|parish\w*|community|communities|voters?))")


def faith_in_a_name(r, rx):
    """Whether a sports headline names the faith only inside a school's or a team's name: their game is not news of the faith."""
    h = r.get("headline") or ""
    return bool(SPORT_HEAD.search(h)) and not rx.any.search(FAITH_SCHOOL.sub(" ", h))


def mainly_about(r, k, topics=None):
    """Whether an event is mainly about a topic: a category must be its main one; an interest
    (sports and the like) must be named in its headline or two of its reports."""
    return k in (topics or event_topics(r)) and (k not in r["categories"] or k == r.get("primary"))


def named_in(rx, r):
    """How plainly an event names a pick: 2 in its headline, or in two report titles (one when it has
    a single report); 1 in a report title or the opening of two reports' text; 0.5 the opening of
    one report's text; 0 not at all, or only deep in its reports."""
    if rx.search(r["headline"]):
        return 2
    ms = r["members"]
    titles = sum(1 for m in ms[:10] if rx.search(m["title"]))
    if titles >= min(2, len(ms)):
        return 2
    ledes = sum(1 for m in ms[:5] if m.get("lede") and rx.search(m["lede"][:300]))
    return 1 if titles or ledes >= min(2, len(ms)) else 0.5 if ledes else 0


def focus_match(d, r, hay="", t=None):
    """Why an event is in this dossier's focus, as a list of reasons; empty when it is not. Its own
    pulls are held to the same test: a search or an outlet's feed brings in more than the pick."""
    f = d["focus"]
    why = []
    picks, wrx = focus_rx(d)
    tops = event_topics(r)
    for kind, name, rx, lrx, outs in picks:
        subj = FOCUS_SUBJECT[kind]
        if kind == "religion" and ((rx and faith_in_a_name(r, rx)) or is_sports(r) or "sports" in tops):
            continue  # a faith's dossier carries no sports, even a Catholic school's game in a diocesan paper
        on = subj in tops
        if kind == "religion" and not on and rx and not rx.named(r, hay):
            # Carried by the faith's own outlets but neither naming it nor about religion: their world news (Vatican News
            # on a blast in Afghanistan) is not the faith's news (only Catholic news).
            continue
        if not on and tops & (OFF_SUBJECTS - {subj}):
            # About another subject altogether (sports, celebrity) and only naming this one.
            continue
        if rx and (rx.named(r, hay) == 2 or (on and rx.named(r, hay)) or from_outlets(r, outs, rx)):
            why.append(name)
        elif lrx and (lrx.named(r, hay) == 2 or (on and lrx.named(r, hay))) and (t or tailor(r, profile(), hay))["local"]:
            why.append(f"{name} near you")
    if wrx and wrx.named(r, hay) >= 1:
        why.append("your words")
    if f["leans"]:
        ln = event_leans(r)
        hit = [k for k in f["leans"] if ln.get(k)]
        if hit:
            why.append(" and ".join(leans()[k]["name"] for k in hit) + " coverage")
    if pol_picked(f):
        got = pol_focus_match(f, r)
        if got:
            why.append(got)
    if f["topics"]:
        hit = [k for k in f["topics"] if mainly_about(r, k, tops)]
        if hit:
            why += [dict(RANK_TOPICS)[k] for k in hit]
    if why and r.get("n_sources", 1) < f["min_sources"] and not r.get("only_for"):
        return []
    return list(dict.fromkeys(why))


def focus_events(d, start=0):
    """Every event in this dossier's focus since start: from the shared picture and its own private pulls."""
    hay, phay = PICTURE.get("hay", {}), PICTURE.get("phay", {})
    out = []
    for r in PICTURE.get("clusters", []):
        if r["last_seen"] >= start and focus_match(d, r, hay.get(r["id"], "")):
            out.append(r)
    for r in PICTURE.get("private", []):
        if r["last_seen"] >= start and d["id"] in (r.get("only_for") or []) and focus_match(d, r, phay.get(r["id"], "")):
            out.append(r)
    return out


def dossier_prefs(d, p=None):
    """The priorities this dossier ranks by: the general ones, or its own."""
    f = d.get("focus") or {}
    if f.get("rank_mode") == "own":
        p = p or profile()
        own = f.get("rank") or {}
        return rank_prefs(dict(p, rank={"topics": own.get("topics") or {}, "zones": own.get("zones") or {},
                                        "regions": own.get("regions") or {}, "words": own.get("words") or []}))
    return rank_prefs(p)


FOCUS_PULLS = ("tier1", "focus")   # what a focus dossier's brief is built from: its outlets ride the core crawl, plus its own pull


def focus_brief(d, b):
    """This dossier's own brief over the general brief's window: only events in its focus, its own
    pulls included, in the order its priorities give. Built for it alone and never saved as a brief."""
    from piquet.briefs import make_brief  # imported when called: defined later
    prev = kv_get("focusbrief:" + d["id"])
    # Counted from the last issue it was sent, as own_brief counts any other dossier's: one that takes only the 06:00
    # brief covers the day since yesterday's 06:00, not just the night since the 18:00 brief (a faith dossier's
    # Religion's issues held 12 hours of news). A phone request keeps the window it asked for.
    if prev and b["kind"] != "CUR" and not b.get("request") and prev.get("id") not in (b["id"], f"{b['id']}-{d['id']}"):
        start, end = b["window"]
        b = dict(b, window=[min(start, max(prev["created"], end - 36 * 3600)), end])
    evs = focus_events(d, b["window"][0])
    hay = dict(PICTURE.get("hay", {}), **PICTURE.get("phay", {}))
    pic = {"clusters": evs, "hay": hay, "war": {}, "groups": []}
    # A request (brief 24h flash topic:cyber) narrows the focus the same way it narrows the general brief.
    req = {k: v for k, v in (b.get("request") or {}).items() if k in ("flash", "pri", "mine", "words", "match", "layout")}
    fb = make_brief(b["kind"], pic=pic, opts=dict(req, window=b["window"], prefs=dossier_prefs(d), save=False,
                                                  all=True, prev=prev, label=d["name"]),
                    due=datetime.fromtimestamp(b["created"], TZ))
    # Only the focus: the War Room, Groups, CIP, exploited vulnerabilities and The Wire belong to the general brief.
    # Its health is its own: the pulls that feed it (the core sites, where its outlets are read, and its focus pull),
    # not The Wire's or the AO's, which it never carries.
    from piquet.briefs import brief_health  # imported when called: defined later
    gh = b.get("health") or {}
    own = dict(brief_health(b["window"][0], fb.get("health", {}).get("below", 0), gh.get("all", False), pulls=FOCUS_PULLS),
               articles=gh.get("articles", 0))
    fb.update(id=f"{b['id']}-{d['id']}", title=f"{b['title']}: {d['name']}", health=own,
              war=None, groups=None, cip=None, kev=None, wire=None, ao_hazards=[], focus=True, request=b.get("request"))
    # It becomes the baseline the next brief compares with only once it is sent (deliver_brief): a preview, the
    # attachment's size, the dossier's editorial or a dry run builds it too and must not move what the reader got.
    return fb


def brief_keep(b):
    """What a later brief compares with: when this one was built, and its events in brief."""
    keep = {k: b[k] for k in ("id", "created", "title")}
    keep["reports"] = {i: dict({k: r.get(k) for k in ("id", "level", "n_sources", "headline", "headline_source", "headline_url",
                                                      "last_seen", "first_seen", "n_reports")},
                               members=[{k: m.get(k) for k in ("url", "published", "source", "title", "est")} for m in r["members"][:3]])
                       for i, r in b["reports"].items()}
    return keep


def own_brief(d, b):
    """The brief as this dossier reads it: counted from the last scheduled brief it received, not the
    last one built. A dossier that takes only the pre-brief gets that brief's window widened back to
    yesterday's pre-brief, and its What changed and Nothing new count from it; a phone request
    compares with the brief that dossier was last sent. The general brief when they are the same."""
    from piquet.briefs import make_brief  # imported when called: defined later
    last = kv_get("ownbrief:" + d["id"])
    if not last or b.get("only") or last["id"] in ((b.get("prev") or {}).get("id"), b["id"]):
        return b
    start, end = b["window"]
    if b["kind"] != "CUR":
        start = min(start, max(last["created"], end - 36 * 3600))
    req = {k: v for k, v in (b.get("request") or {}).items() if k in REQ_KEEP}
    ob = make_brief(b["kind"], pic=PICTURE if PICTURE.get("clusters") else None,
                    opts=dict(req, window=[start, end], prev=last, save=False),
                    due=datetime.fromtimestamp(b["created"], TZ))
    ob.update(id=b["id"], title=b["title"], request=b.get("request"))
    return ob


def dossier_from_recipe(recipe, look, b):
    """A new dossier from the quick setup: a recipe for what it carries and a look for how it reads,
    with the name, words, regions, quiet hours and attachment the reader gave."""
    d = dossier_default()
    r, lk = DOSSIER_RECIPES.get(recipe) or DOSSIER_RECIPES["briefs"], DOSSIER_LOOKS.get(look) or DOSSIER_LOOKS["standard"]
    sends = dict(r["sends"])
    if sends.get("modules") == "all":
        sends["modules"] = [m for m in enabled_modules() if m != "simplycyber"]
    d["sends"].update(sends)
    d["filter"].update(r.get("filter", {}))
    if r.get("focus"):
        d["focus"]["on"] = True
    if r.get("faith"):
        # The faith preset: the faiths picked, read worldwide and near the reader when an AO is set, from
        # one outlet up (a faith's own news rarely reaches a second), no sports (focus_match), Today in its layout.
        fs = [k for k in (b.get("faiths") or []) if k in faiths()][:6]
        if not fs:
            raise ValueError("Pick the faith this dossier follows.")
        p_ = profile()
        d["focus"]["religion"] = {"faiths": fs, "scope": ["global"] + (["local"] if (p_.get("city") or p_.get("state")) else [])}
        d["focus"]["min_sources"] = 1
        d["focus"]["alert"] = False
    for k in ("words", "regions", "groups"):
        if b.get(k):
            d["filter"][k] = b[k]
    d["format"].update(lk["format"])
    d["format"]["push"] = clean_push(lk["push"])
    att = r.get("attach") or b.get("attach")
    d["format"].update(attach=att in ("text", "pdf"), attach_as=att if att in ATTACH_AS else "text")
    if r.get("layout"):
        d["format"]["layout"] = r["layout"] if isinstance(r["layout"], dict) else {"preset": r["layout"], "cover": False}
    if r.get("push"):
        d["format"]["push"]["sections"] = list(r["push"])
    if r.get("faith") and not b.get("name"):
        b = dict(b, name=" and ".join(faiths()[k]["name"] for k in d["focus"]["religion"]["faiths"][:2])[:40])
    return dict(d, name=b.get("name") or r["label"], quiet=b.get("quiet") or "",
                encrypt={"on": False})


def dossier_create(b):
    d = clean_dossier(b)
    d.update(id="d" + secrets.token_hex(4), created=time.time(), token=secrets.token_urlsafe(18))
    d["topic"] = new_topic(d["server"], "watch-")
    d["req_topic"] = new_topic(d["server"], "watchreq-")
    d["v"] = 1
    with DOSSIER_LOCK:
        save_dossiers(dossiers() + [d])
    kv_set("alerted:" + d["id"], None)
    record("push", d["name"], "info", f"Dossier {d['name']} created on {d['topic'][:14]}…")
    rev_put("dossier", d["id"], dossier_rev_doc(d))
    return d


# a dossier's revisions keep what the page edits, never its topics, token or seal; a restore keeps the ones it has.
DOSSIER_REV_SKIP = ("topic", "req_topic", "token", "encrypt", "stats", "server")


def dossier_rev_doc(d):
    return {k: v for k, v in d.items() if k not in DOSSIER_REV_SKIP}


def _dossier_rev_put(did, doc, actor=""):
    cur = dossier(did)
    if not cur:
        raise LookupError("No such dossier")
    return dossier_rev_doc(dossier_update(did, dict({k: v for k, v in doc.items() if k not in DOSSIER_REV_SKIP}, force=True)))


def _dossier_back(did, row):
    d = row.get("dossier") or {}
    with DOSSIER_LOCK:
        ds = dossiers()
        if any(x["id"] == did for x in ds):
            raise ValueError("Something with that id is already there.")
        # Its phone was told it was deleted, so it comes back paused: turn it on when its reader is subscribed again.
        save_dossiers(ds + [dict(d, active=False)])
    record("push", d.get("name") or did, "info", f"Dossier {d.get('name') or did} restored from Recently deleted, paused")
    REG.load()


REV_KINDS["dossier"] = {"label": "Dossier", "need": "ab:dossiers", "fold": False,
                        "get": lambda did: dossier_rev_doc(dossier(did) or (_ for _ in ()).throw(LookupError("No such dossier"))), "put": _dossier_rev_put}
TRASH_HOOKS["dossier"] = {"restore": _dossier_back}


# The layouts a dossier has had, newest last, so one saved by mistake can be put back.
LAYOUT_HISTORY, LAYOUTS_SAVED, LAYOUT_SAVED_MAX = 12, 40, 12_000_000
# What a saved layout leaves behind: what belongs to one issue, not to how it looks.
LAYOUT_OWN = ("articles", "sign", "affs", "mast", "solo", "extra", "desk", "special", "maps")


def layout_keep(did, lay):
    """Files a dossier's layout before it is replaced."""
    rows = kv_get(f"layout_history:{did}", []) or []
    if not rows or rows[-1]["layout"] != lay:
        kv_set(f"layout_history:{did}", (rows + [{"ts": time.time(), "layout": lay}])[-LAYOUT_HISTORY:])


def plan_state(lay):
    """""With no editorial pages; "first" when they are only the first arrangement, as made by opening
    editorial mode and pressing Done; "hand" when someone has worked on them."""
    from piquet.briefs import PLAN_COLS  # imported when called: defined later
    plan = (lay or {}).get("plan")
    if not plan:
        return ""
    if plan.get("auto"):
        return "first"
    stock = all(b["k"] in ("head", "part") and (b["id"] == "head" or b["id"].startswith("part:")) and b["x"] == 0 and b["w"] == PLAN_COLS and not b["tone"] and not b["z"] and not b["r"]
                and not b["title"] and not b["o"]["off"] and not b["o"]["order"] and not b["o"]["each"] for b in plan.get("blocks") or [])
    return "first" if stock and not plan.get("notes") and not plan.get("hide") else "hand"


def layouts_state():
    """For the Dossiers page: each dossier's editorial pages and the versions it can go back to."""
    from piquet.briefs import doc_layout  # imported when called: defined later
    from piquet.editions import pubs  # imported when called: defined later
    eds = {q.get("of") for q in pubs().values() if q.get("of")}
    return [{"id": d["id"], "name": d["name"], "state": plan_state(d["format"].get("layout")), "label": doc_layout(d["format"].get("layout"))["label"],
             "editorial": d["id"] in eds,
             "was": [{"ts": x["ts"], "label": doc_layout(x["layout"])["label"], "state": plan_state(x["layout"])} for x in reversed(kv_get(f"layout_history:{d['id']}", []) or [])]} for d in dossiers()]


def layout_set(did, lay):
    """Gives a dossier a layout, keeping the one it had."""
    from piquet.briefs import clean_layout  # imported when called: defined later
    with DOSSIER_LOCK:
        ds = dossiers()
        d = next((x for x in ds if x["id"] == did), None)
        if not d:
            raise KeyError("No such dossier")
        layout_keep(did, d["format"].get("layout"))
        d["format"]["layout"] = clean_layout(lay)
        save_dossiers(ds)


def layout_back(picks):
    """Takes dossiers back: each to the layout under its editorial pages, or to a version it had."""
    done = []
    for x in picks if isinstance(picks, list) else []:
        d = dossier(x.get("id")) if isinstance(x, dict) else None
        if not d:
            continue
        rows, at = kv_get(f"layout_history:{d['id']}", []) or [], x.get("at")
        lay = next((r["layout"] for r in rows if r["ts"] == at), None) if at else dict(d["format"].get("layout") or {}, plan=None)
        if lay:
            layout_set(d["id"], lay)
            done.append(d["id"])
    return done


def saved_layouts():
    return kv_get("layouts_saved", []) or []


def _starter_part(i, p, x, y, w, h, s_, look, title="", **rule):
    """A section spot for a starter layout: a rule on its section, in a ready-made look."""
    from piquet.briefs import SECTION_LOOKS  # imported when called: defined later
    L = SECTION_LOOKS[look]
    return {"id": i, "k": "part", "s": s_, "p": p, "x": x, "y": y, "w": w, "h": h, "img": L["img"], "title": title,
            "o": dict(L["set"], rule={"on": True, "from": [{"s": s_}], **rule})}


def _starter_cover(style):
    from piquet.briefs import COVER_PLANS  # imported when called: defined later
    return [dict(q, id=f"cv{i}", p=0) for i, q in enumerate(COVER_PLANS[style])]


# Layouts that ship with Piquet, each a template of spots that pick their own stories by rule.
def starter_layouts():
    return {
    "morning": {"name": "Morning brief", "about": "Magazine cover, the top three Priority and higher with pictures, then home and abroad as headlines",
                "layout": {"preset": "piquet", "plan": {"pages": 2, "sheets": [{"id": "sc", "t": "cover", "n": 1}, {"id": "s1", "t": "article", "n": 1}],
                    "blocks": _starter_cover("magazine") + [
                        _starter_part("top", 1, 0, 0, 12, 12, "bluf", "cards", "Top stories", lv="PRIORITY", n=3, pic=True),
                        _starter_part("home", 1, 0, 12, 6, 12, "conus", "headlines", "At home", n=8),
                        _starter_part("away", 1, 6, 12, 6, 12, "oconus", "headlines", "Abroad", n=8)]}}},
    "flash": {"name": "One-page flash", "about": "The bottom line, then Immediate and higher in the analyst's words, on one page",
              "layout": {"preset": "piquet", "plan": {"pages": 1, "sheets": [{"id": "s0", "t": "article", "n": 1}],
                  "blocks": [{"id": "bl", "k": "head", "p": 0, "x": 0, "y": 0, "w": 12, "h": 8},
                             _starter_part("hot", 0, 0, 8, 12, 16, "bluf", "analyst", "Immediate and higher", lv="IMMEDIATE", n=5)]}}},
    "weekly": {"name": "Analyst weekly", "about": "Report cover, a lead story in full, then the week by region in two columns",
               "layout": {"preset": "piquet", "plan": {"pages": 3, "sheets": [{"id": "sc", "t": "cover", "n": 1}, {"id": "s1", "t": "article", "n": 1}, {"id": "s2", "t": "section", "n": 1}],
                   "blocks": _starter_cover("report") + [
                       _starter_part("lead", 1, 0, 0, 12, 24, "bluf", "feature", "The lead", lv="PRIORITY", n=1),
                       _starter_part("home", 2, 0, 0, 6, 24, "conus", "briefing", "At home", n=10),
                       _starter_part("away", 2, 6, 0, 6, 24, "oconus", "briefing", "Abroad", n=10)]}}},
}


def saved_public():
    from piquet.briefs import doc_layout  # imported when called: defined later
    return [{k: x[k] for k in ("id", "name", "ts")} | {"label": doc_layout(x["layout"])["label"], "pages": ((x["layout"].get("plan") or {}).get("pages") or 0)} for x in saved_layouts()]


def layout_save(b):
    """Keeps a layout under a name, to use on any editorial or dossier. The same name replaces the old one."""
    from piquet.briefs import clean_layout  # imported when called: defined later
    name = str(b.get("name") or "").strip()[:60]
    if not name:
        raise ValueError("Name this layout first")
    lay = {k: v for k, v in clean_layout(b.get("layout")).items() if k not in LAYOUT_OWN}
    if lay.get("plan"):
        lay["plan"] = {**lay["plan"], "notes": {}, "hide": [], "by": {}, "drop": []}
    rows = [x for x in saved_layouts() if x["name"].lower() != name.lower()]
    rows = (rows + [{"id": "lay" + secrets.token_hex(4), "name": name, "ts": time.time(), "layout": lay}])[-LAYOUTS_SAVED:]
    if len(json.dumps(rows)) > LAYOUT_SAVED_MAX:
        raise ValueError("Saved layouts are full. Delete one first, or take the pictures out of this one.")
    kv_set("layouts_saved", rows)
    return saved_public()


def layout_use(b):
    """A saved layout, or another dossier's editorial ("dossier:<id>"), on the editorials of the dossiers
    picked, not on what they send: Make dossier attachment does that. What belongs to each editorial stays with it."""
    from piquet.editions import clean_pub, pub_for_dossier, pub_save, pubs  # imported when called: defined later
    src = str(b.get("id") or "")
    if src.startswith("dossier:"):
        mine = [q for q in pubs().values() if q.get("of") == src[8:]]
        x = {"layout": max(mine, key=lambda q: q["updated"])["layout"]} if mine else None
    else:
        x = next((q for q in saved_layouts() if q["id"] == src), None)
    if not x:
        raise LookupError("No such layout")
    ids = [i for i in (b.get("dossiers") if isinstance(b.get("dossiers"), list) else []) if i != src[8:] or not src.startswith("dossier:")]
    used, moved = 0, []
    for did in ids:
        if not dossier(did):
            continue
        p, made = pub_for_dossier(did)
        mine = p["layout"]
        own = mine.get("plan") or {}
        plan = dict(x["layout"]["plan"], **{k: own.get(k) or ({} if k in ("notes", "by") else []) for k in ("notes", "hide", "by", "drop")}) if x["layout"].get("plan") else None
        pub_save(clean_pub({**p, "layout": {**{k: mine[k] for k in LAYOUT_OWN if k in mine}, **x["layout"], "plan": plan}}, p))
        used += 1
        if made:
            moved.append(did)
    return {"used": used, "moved": moved}


def dossier_update(did, b):
    cur = dossier(did)
    if not cur:
        raise KeyError("No such dossier")
    v = edit_v(cur, b)
    nd = clean_dossier(b, cur)
    nd["v"] = v
    if nd["format"].get("layout") != cur["format"].get("layout"):
        layout_keep(did, cur["format"].get("layout"))
    if nd["server"] != cur["server"]:
        nd["topic"], nd["req_topic"] = new_topic(nd["server"], "watch-"), new_topic(nd["server"], "watchreq-")
    with DOSSIER_LOCK:
        ds = dossiers()
        for i, d in enumerate(ds):
            if d["id"] == did:
                nd["stats"] = d.get("stats") or {}
                ds[i] = nd
                save_dossiers(ds)
                rev_put("dossier", did, dossier_rev_doc(nd))
                return nd
    raise KeyError("No such dossier")


def dossier_reissue(did):
    """A fresh topic for a dossier. The old one is retired: it gets one last notice, then nothing."""
    cur = dossier(did)
    if not cur:
        raise KeyError("No such dossier")
    topic, req = new_topic(cur["server"], "watch-"), new_topic(cur["server"], "watchreq-")
    with DOSSIER_LOCK:
        ds = dossiers()
        for d in ds:
            if d["id"] == did:
                farewell(dict(d), f"{APP}: this topic is retired",
                         "This dossier moved to a new topic. Subscribe to the new one; you can delete this subscription.")
                d.update(topic=topic, req_topic=req, token=secrets.token_urlsafe(18), active=True)
                save_dossiers(ds)
                kv_set("alerted:" + did, None)
                return d
    raise KeyError("No such dossier")


def farewell(d, title, text):
    """A last notice to a dossier's phone, sent in the background so the page never waits on ntfy."""
    if not (d.get("topic") and d.get("active")):
        return

    def go():
        try:
            ntfy_publish(d["server"], d["topic"], title, text)
        except Exception as e:
            log(f"dossiers: last notice to {d['name']} not sent: {e}")
    threading.Thread(target=go, daemon=True).start()


def dossier_set_active(did, on, notify=True):
    with DOSSIER_LOCK:
        ds = dossiers()
        for d in ds:
            if d["id"] == did:
                if not on and d["active"] and notify:
                    farewell(dict(d), f"{APP}: dossier paused", f"{d['name']} is paused. Nothing more arrives until it is turned back on.")
                d["active"] = bool(on)
                if on:
                    kv_set("alerted:" + did, None)
        save_dossiers(ds)


def dossier_delete(did):
    """Delete a dossier at once; its phone gets one last notice in the background. It sits in Recently deleted and
    comes back paused."""
    with DOSSIER_LOCK:
        ds = dossiers()
        gone = next((d for d in ds if d["id"] == did), None)
        if not gone:
            raise KeyError("That dossier is already deleted.")
        save_dossiers([d for d in ds if d["id"] != did])
    trash_keep("dossier", did, gone.get("name") or did, dossier=gone)    # Recently deleted, for TRASH_DAYS 
    farewell(gone, f"{APP}: dossier deleted", f"{gone['name']} was deleted. Nothing more arrives on this topic; you can remove the subscription.")
    with db() as c:
        for k in ("alerted:", "alertlvl:", "alertheld:", "alertsent:", "tripwire:", "focusbrief:", "ownbrief:"):
            c.execute("DELETE FROM kv WHERE k=?", (k + did,))
    record("push", gone["name"], "info", f"Dossier {gone['name']} deleted")
    REG.load()  # outlets read only for its focus stop being crawled


def dossier_stat(did, ok, what):
    with DOSSIER_LOCK:
        ds = kv_get("dossiers", []) or []
        for d in ds:
            if d.get("id") == did:
                st = d.setdefault("stats", {})
                st["sent" if ok else "failed"] = st.get("sent" if ok else "failed", 0) + 1
                st["last_at"], st["last_what"], st["last_ok"] = time.time(), what[:80], ok
                kv_set("dossiers", ds)


def wants(d, kind):
    s = d["sends"]
    return d["active"] and d["topic"] and {"alert": bool(s["alert_levels"] or s["local"] or s["modules"]
                                                         or (focus_on(d) and d["focus"]["alert"])),
                                           "brief": bool(s["briefs"]), "handoff": s["handoff"], "update": s["update"],
                                           "social": s["social"], "sc": s["sc"], "module": bool(s["modules"]),
                                           "request": True, "test": True}.get(kind, False)


class _Blank(dict):
    def __missing__(self, k):
        return ""


def heading(d, title, level="ROUTINE", ts=None, count=None):
    from piquet.briefs import PROSIGN, dtg  # imported when called: defined later
    fm = d["format"]
    if fm["heading"] == "plain":
        return title
    if fm["heading"] == "custom" and fm["custom"]:
        return fm["custom"].format_map(_Blank(app=APP.upper(), title=title, level=level, prosign=PROSIGN.get(level, "R"),
                                              dtg=dtg(ts or time.time()), dossier=d["name"], count="" if count is None else count))[:200]
    return f"{PROSIGN.get(level, 'R')} {level} // {title.upper()} // {dtg(ts or time.time())}"


URL_RX = re.compile(r"\s*(?:·\s*)?(?:Read at [^:\n]{1,60}:\s*)?https?://\S+")


def strip_links(text):
    return "\n".join(ln for ln in (URL_RX.sub("", x).rstrip(" ·:") for x in text.splitlines())
                     if ln.strip() or not ln)


def item_ok(d, r, hay=""):
    """Whether an event passes the dossier's filter: precedence, outlets, regions and words."""
    f = d["filter"]
    if LEVELS.index(r["level"]) > LEVELS.index(f["min_level"]):
        return False
    if f.get("groups") and not set(f["groups"]) & set(r.get("groups") or []):
        return False
    # A dossier with its own focus sets its outlet minimum there; niche news often has one outlet.
    if r.get("n_sources", 1) < f["min_sources"] and not r.get("wire") and not focus_on(d):
        return False
    if f["regions"] and not set(f["regions"]) & set(r.get("regions") or []):
        return False
    if f["words"]:
        text = _ci(" ".join([r["headline"], hay or "", *(r.get("countries") or []), *(r.get("topics") or [])]))
        if not any(_ci(w) in text for w in f["words"]):
            return False
    return True


def dossier_ok(d, r, hay="", prefs=None):
    """Whether an event belongs in this dossier's briefs: it passes the filter and, with priorities
    of its own, is not one they set to Off. prefs: the dossier's priorities, when worked out already."""
    if not item_ok(d, r, hay):
        return False
    if (d.get("focus") or {}).get("rank_mode") != "own":
        return True
    prefs = prefs or dossier_prefs(d)
    return not rank_event(r, tailor(r, profile(), hay), prefs, hay)["off"]


def event_lines(d, r):
    from piquet.briefs import PROSIGN, gist, md_link, outlets_text, posted_at, read_url, stamp, tidy_url  # imported when called: defined later
    fm, md = d["format"], d["format"]["markdown"]
    po = fm.get("push") or PUSH_DEFAULT
    head = (f"**{r['level']}** {r['headline']}" if md else
            f"({PROSIGN[r['level']]}) {r['headline']}" if fm["heading"] == "teletype" else f"[{r['level']}] {r['headline']}")
    out = [head]
    if po["alert_posted"]:
        out.append(f"Posted {stamp(posted_at(r))}"
                   + (f" · first report {stamp(r['first_seen'])}" if r.get("first_seen") and posted_at(r) - r["first_seen"] > 300 else ""))
    if fm["outlets"]:
        out.append(outlets_text(r))
    g = gist(r, 260) if po["alert_gist"] else ""
    if g:
        out.append(g)
    if po["alert_figures"] and push_figures(r):
        out.append("Figures: " + "; ".join(push_figures(r)))
    if fm["basis"] and r.get("why"):
        out.append("Basis: " + ", ".join(r["why"][:3]))
    if fm["links"]:
        link = tidy_url(read_url(r))
        out.append(md_link(f"Read at {r['headline_source']}", link) if md else link)
    return out


@counted_as("phones")
def deliver(d, kind, title, body, url=None, attach=None, filename=None, priority="default", pkey=None,
            force_attach=False, lighter=None, chat=True):
    """Send one message to one dossier, laid out and sealed the way it asks. Raises on failure.
    pkey: which kind of push this is for the dossier's priorities (brief, flash, immediate, tripwire,
    other, notice); left out, it follows from kind. force_attach: attach even when the dossier
    attaches nothing (an Analyst brief asked for from the phone is the attachment). lighter: when ntfy
    says the attachment is too large (413), a function yielding smaller ones to try in turn, each as
    (attachment, filename, line added to the push). chat: also to the chat channels the dossier ticks
    (their own copy, never sealed: Discord and Telegram see what they carry)."""
    fm, enc = d["format"], d["encrypt"]
    po = fm.get("push") or PUSH_DEFAULT
    if not fm["links"]:
        # Links off is the push text only: the attachment links every article it lists.
        body = strip_links(body)
        url = None
    if not po["click"]:
        url = None
    pk = pkey or {"brief": "brief", "alert": "other"}.get(kind, "notice")
    if kind == "custom":
        pass  # the host's own message goes at the priority the host picked
    elif po["prio"].get(pk, "auto") != "auto":
        priority = po["prio"][pk]
    elif fm["priority"] != "auto":
        priority = fm["priority"]
    # A dossier set up for it carries one button, Control page, sent to its request topic so it works
    # away from home. The reply is the control page: every command, and the other dossiers on offer to
    # subscribe to. Pausing is done on the host alone, so no push carries a way to pause.
    md = fm["markdown"]
    actions = ([f"http, Control page, {request_url(d)}, method=POST, body=controls, clear=true"]
               if control_ok(d) else [])
    body = no_emoji(body)
    attach = no_emoji(attach) if isinstance(attach, str) else attach
    if not push_once(d["topic"], title, body):
        record("push", d["name"], "skip", f"Repeat dropped (same message within 2 hours): {title}")
        return True
    # The chat channels' copy: the dossier's layout and links, before any seal or ntfy's attachment swaps.
    plain = (title, body, url, attach if (fm["attach"] or force_attach) else None, filename, priority)
    sent_ntfy, nerr = False, None
    if (d.get("dest") or {}).get("ntfy", True):
        try:
            sealed = bool(enc.get("on"))
            # Held from here to the send, so the counts sealed inside a push are the ones it makes.
            with NTFY_LOCK:
                if sealed:
                    c = cipher_of(enc)
                    # A sealed message grows by a third in base64. Keep it under ntfy's message size.
                    cap = 2200 if attach and fm["attach"] else 2700
                    tail = "\n\n" + limits_line()
                    blob = seal(body.encode("utf-8")[:cap - len(tail.encode("utf-8"))].decode("utf-8", "ignore") + tail, c)
                    sealed_file = seal(attach, c) if isinstance(attach, str) and fm["attach"] else None
                    title, body, md = f"Sealed dispatch · {enc['fp']}", blob, False
                    dec = f"{lan_url()}/decode" + (f"#{blob}" if len(blob) < 1500 else "")
                    actions.append(f"view, Open decoder, {dec}")
                    url = None
                    attach = sealed_file
                    filename = (filename or "brief.txt").rsplit(".", 1)[0] + ".sealed.txt"
                elif not fm["attach"] and not force_attach:
                    attach = None
                # Only an unsealed attachment can be swapped: a sealed one is already the small text file.
                smaller = iter(lighter() if lighter and attach and not sealed else ())
                cap = ntfy_limits(d["server"])["file"] if attach is not None else 0
                try:
                    while True:
                        size = len(attach.encode("utf-8") if isinstance(attach, str) else attach) if attach is not None else 0
                        # A file over the server's limit is not sent to be refused: the next smaller one goes instead.
                        nxt = next(smaller, None) if size > cap else None
                        if not nxt:
                            try:
                                code = ntfy_publish(d["server"], d["topic"], title, body, priority, url, actions[:3], md,
                                                    attach, filename, limits=not sealed)
                                break
                            except HTTPError as e:
                                if e.code != 413:
                                    raise
                                nxt = next(smaller, None)
                                if not nxt:
                                    raise RuntimeError(f"ntfy refused {filename} ({size_mb(size)}) as too large; it takes "
                                                       f"{size_mb(cap)} a file") from e
                        log(f"push: {filename} is {size_mb(size)}, over the {size_mb(cap)} ntfy takes; sending {nxt[1]}")
                        attach, filename, why = nxt
                        body += why
                except Exception as e:
                    dossier_stat(d["id"], False, title)
                    record("push", d["name"], "fail", f"Push to {d['name']} failed: {title}: {e}", body[:3000], type=kind)
                    raise
            dossier_stat(d["id"], True, title)
            record("push", d["name"], "ok", f"Pushed to {d['name']}: {title}" + (" (sealed)" if enc.get("on") else "")
                   + (f", {filename} attached" if attach else ""), body[:3000], http=code, type=kind)
            sent_ntfy = True
        except Exception as e:
            nerr = e
    # A failed push still lets the chat channels have it; the failure is raised after.
    from piquet.chatbots import chat_send  # imported when called: defined later
    csent, cerrs = chat_send(d, kind, *plain[:5], plain[5], lighter) if chat else ([], [])
    if nerr:
        raise nerr
    if not sent_ntfy and not csent:
        if cerrs:
            dossier_stat(d["id"], False, title)
            raise RuntimeError("; ".join(cerrs))
        return False
    if not sent_ntfy:
        dossier_stat(d["id"], True, title)
    return True


def fan_out(kind, title, body, url=None, attach=None, filename=None, priority="default", only=None, attach_for=None, force_attach=False):
    """Send a message to every dossier that takes this kind. Returns (names sent, errors).
    attach_for: a function giving a dossier its own (attachment, filename); body and url may be functions of the
    dossier too."""
    sent, errs = [], []
    for d in dossiers():
        if (only and d["id"] != only) or not wants(d, kind):
            continue
        if kind in ("alert", "social", "module") and quiet_now({"quiet": d["quiet"] or notify_cfg().get("quiet")}):
            continue
        try:
            att, name = attach_for(d) if attach_for else (attach, filename)
            deliver(d, kind, heading(d, title), body(d) if callable(body) else body, url(d) if callable(url) else url, att, name, priority,
                    force_attach=force_attach and att is not None)
            sent.append(d["name"])
        except Exception as e:
            errs.append(f"{d['name']}: {e}"[:200])
    return sent, errs


CUSTOM_PRIORITIES = ("min", "low", "default", "high", "urgent")


def dossier_message(b):
    """The host's own push: a title, a message, a priority and an optional link, to the dossiers picked.
    Each goes the dossier's way (sealed if it is sealed, links off if it takes none) and counts toward the
    shared limits. Paused dossiers are left out. Returns the names sent, skipped and failed."""
    title = no_emoji(clean(str(b.get("title") or "")))[:120]
    text = str(b.get("text") or "").replace("\r\n", "\n").strip()[:3000]
    prio = str(b.get("priority") or "default")
    link = str(b.get("link") or "").strip()
    ids = [str(x) for x in (b.get("ids") or []) if x][:50]
    if not title and not text:
        raise ValueError("Write a title or a message")
    if prio not in CUSTOM_PRIORITIES:
        raise ValueError("Priority is one of " + ", ".join(CUSTOM_PRIORITIES))
    if link and not re.fullmatch(r"https?://\S{3,2000}", link):
        raise ValueError("The link must start with http:// or https://")
    if not ids:
        raise ValueError("Pick at least one dossier")
    by = {d["id"]: d for d in dossiers()}
    sent, skipped, failed = [], [], []
    for i in ids:
        d = by.get(i)
        if not d:
            continue
        if not (d.get("active") and d.get("topic")):
            skipped.append(d["name"])
            continue
        try:
            deliver(d, "custom", title or text.split("\n", 1)[0][:120], text or title, link or None, priority=prio)
            sent.append(d["name"])
        except Exception as e:
            failed.append(f"{d['name']}: {e}"[:200])
    return {"sent": sent, "skipped": skipped, "failed": failed}


PUSH_LOCK = threading.Lock()


def push_once(topic, title, text):
    """True the first time this exact message goes to this topic in 2 hours. A repeat is dropped,
    so a retry or a second run of the same job never reaches the phone twice."""
    key = hashlib.sha1(f"{topic}\n{title}\n{text}".encode()).hexdigest()[:16]
    with PUSH_LOCK:
        sent = {k: t for k, t in (kv_get("push_sent", {}) or {}).items() if time.time() - t < 7200}
        if key in sent:
            log(f"push: dropped a repeat of '{title[:60]}'")
            return False
        sent[key] = time.time()
        kv_set("push_sent", sent)
    return True


@counted_as("phones")
def send_push(title, text, url=None, priority="default", stop=True, what="update", only=None):
    """A plain message to the dossiers that take this kind (update, social and the like)."""
    if not any(wants(d, what) for d in dossiers() if not only or d["id"] == only):
        record("push", what, "skip", f"Not sent, no dossier takes this: {title}")
        return False
    sent, errs = fan_out(what, title, text, url, priority=priority, only=only)
    if errs and not sent:
        raise RuntimeError("; ".join(errs))
    return bool(sent)


EXPORT_AS = ("pdf", "text", "md", "none")


def event_doc_text(r):
    """One event as a file to send: its headline, its basis and every article on it, oldest first."""
    from piquet.briefs import dtg, stamp, unique_members  # imported when called: defined later
    L = [f"//{APP.upper()}//{r['level']}//{dtg(time.time())}//", "", r["headline"], "",
         f"{r['n_sources']} outlets, {r['n_reports']} reports. First report {stamp(r['first_seen'])}, latest {stamp(r['last_seen'])}."]
    if r.get("countries") or r.get("regions"):
        L.append("Where: " + ", ".join(r.get("countries") or r.get("regions")))
    if r.get("figures"):
        L.append("Figures reported: " + ", ".join(f"{f['figure']} ({f['source']})" for f in r["figures"][:6]))
    if r.get("why"):
        L.append("Basis: " + ", ".join(r["why"]))
    L += ["", "Articles, oldest first:", ""]
    for m in unique_members(sorted(r["members"], key=lambda m: m["published"])):
        L.append(f"- {stamp(m['published'])} {m['source']}" + (f" (also {', '.join(m['also'])})" if m["also"] else "") + f": {m['title']}")
        L.append(f"  {m['url']}")
    return "\n".join(L)


def export_doc(what, iid):
    """(title, summary, files, link) of what the page sends to the phone. files maps each format it can
    go as (text, md, and pdf, which is made only when asked for) to (content or a maker, filename)."""
    from piquet.briefs import brief_pdf, brief_phone_text, html_pdf  # imported when called: defined later
    from piquet.editions import handoff_short, handoff_text, handoff_mag_pdf  # imported when called: defined later
    c = db()
    if what == "report":
        r = c.execute("SELECT data FROM reports WHERE id=?", (iid,)).fetchone()
        if not r:
            raise LookupError("No report with that id")
        rep = json.loads(r[0])
        lines = [ln for ln in report_text(rep, "txt").splitlines() if re.match(r"\s*(-|\d+\.)\s", ln)]
        return (rep["title"], "\n".join(lines[:10]) or rep["title"],
                {"text": (report_text(rep, "txt"), f"report-{iid}.txt"), "md": (report_text(rep, "md"), f"report-{iid}.md"),
                 "pdf": (lambda: html_pdf(report_html(rep)), f"report-{iid}.pdf")}, None)
    if what == "brief":
        r = c.execute("SELECT data FROM briefs WHERE id=?", (iid,)).fetchone()
        if not r:
            raise LookupError("No brief with that id")
        b = json.loads(r[0])
        R = b["reports"]
        summary = "\n".join(f"{i}. [{R[x]['level']}] {R[x]['headline']}" for i, x in enumerate(b["bluf"][:6], 1) if x in R)
        return (f"{b['title']} {b['dtg']}", summary,
                {"text": (brief_phone_text(b), f"brief-{b['id']}.txt"), "pdf": (lambda: brief_pdf(b), f"brief-{b['id']}.pdf")},
                None)
    if what == "handoff":
        r = c.execute("SELECT data FROM handoffs WHERE id=?", (iid,)).fetchone()
        if not r:
            raise LookupError("No handoff with that id")
        h = json.loads(r[0])
        return (h["title"], handoff_short(h),
                # A handoff goes as its magazine, never as a text file.
                {"pdf": (lambda: handoff_mag_pdf(h), f"handoff-{h['id']}.pdf")},
                None)
    if what == "event":
        r = PICTURE.get("index", {}).get(iid) or PICTURE.get("pindex", {}).get(iid)
        if not r:
            raise LookupError("That event has aged out of the window.")
        t = event_doc_text(r)
        fl = push_flags(r)
        return (f"[{r['level']}] {fl + ' ' if fl else ''}{r['headline']}"[:200],
                f"{r['n_sources']} outlets, {r['n_reports']} reports.\nRead at {r['headline_source']}: {r['headline_url']}",
                {"text": (t, f"event-{iid}.txt"), "pdf": (lambda: html_pdf(report_html({"title": r["headline"], "img": event_image(r) if r["level"] in IMG_LEVELS else ""}, t)), f"event-{iid}.pdf")},
                r["headline_url"])
    raise ValueError("what is brief, report, handoff or event")


def push_export(title, summary, files, url=None, only=None, as_=None):
    """Send a document to the phone: the summary as the message and the whole thing attached, through
    each dossier's own heading and sealing. as_: pdf, text, md or none; left out, each dossier's own
    attachment setting. A sealed dossier gets the text file, since only text can be sealed."""
    targets = [d for d in dossiers() if d["active"] and d["topic"] and (not only or d["id"] == only)]
    if not targets:
        raise ValueError("No dossier is set up. Open Dossiers and make one.")
    if as_ and as_ not in EXPORT_AS:
        raise ValueError("as is pdf, text, md or none")
    made, errs = {}, []

    def file(k):
        if k not in made:
            body, name = files[k]
            made[k] = (body() if callable(body) else body, name)
        return made[k]
    for d in targets:
        want = as_ or (d["format"]["attach_as"] if d["format"]["attach"] else "none")
        if want != "none" and (d["encrypt"].get("on") or want not in files):
            want = "text"
        try:
            att, name = file(want) if want != "none" else (None, None)
            if want == "pdf" and not att:
                if as_ == "pdf":
                    raise RuntimeError("Chrome could not print the PDF" if browser_bin() else "PDFs need Chrome or Chromium on this machine")
                att, name = file("text")
            # ntfy refused the PDF as too large: the text file instead.
            lighter = ((lambda: iter([(*file("text"), "\n\nThe PDF was too large to send, so the text file is attached instead.")]))
                       if name and name.endswith(".pdf") and "text" in files else None)
            deliver(d, "test", heading(d, title), summary or title, url, att, name, force_attach=bool(as_ and att),
                    lighter=lighter)
        except Exception as e:
            errs.append(f"{d['name']}: {e}")
    if errs and len(errs) == len(targets):
        raise RuntimeError("; ".join(errs))
    return True


# ---------------------------------------------------------------- one-time sends after an update
# Asked for once: when this version first runs, every dossier gets a brief from what is
# already held, under its own attachment settings, then a politics brief and the election results
# map. A flag in the database keeps it to that one time. Remove this block in a later update.
ONCE_SEND = "once:2026-11-04-briefs"


def once_map_doc():
    """The election map for the Senate, House and governors as one document, or None without results."""
    from piquet.briefs import GRID_CSS, TONE_CSS, html_pdf  # imported when called: defined later
    data = elex_data()
    if not data:
        return None
    css = "".join(re.findall(r"\.el[a-z]+[^{}]*\{[^}]*\}", GRID_CSS + TONE_CSS))
    page = ("<!doctype html><meta charset=utf-8><title>Election results</title><style>body{font:13px/1.4 system-ui,sans-serif;"
            "margin:12mm;color:#17202C}h2{font-size:16px;margin:8mm 0 1mm}.elmap{display:block;width:100%;height:auto}" + css + "</style>"
            + "".join(elex_block({"o": o, "show": "map"}) for o in ("S", "H", "G")))
    text = "\n".join(elex_summary(data, o) for o in ("S", "H", "G")) + f"\nAP, updated {elex_when(data)}."
    return ("Election results map", text, {"text": (text, "election-map.txt"), "pdf": (lambda: html_pdf(page), "election-map.pdf")}, None)


def once_after_update():
    from piquet.briefs import make_brief  # imported when called: defined later
    if kv_get(ONCE_SEND):
        return
    for _ in range(60):
        if PICTURE.get("clusters"):
            break
        time.sleep(5)
    if standby() or not PICTURE.get("clusters"):
        log("one-time briefs: held for the next start (stopped, or no picture yet)")
        return
    kv_set(ONCE_SEND, time.time())
    targets = [d for d in dossiers() if d["active"] and d["topic"]]
    for d in targets:
        for req in ("brief cached", "brief 24h cached topic:political"):
            try:
                deliver_brief(d, make_brief("CUR", pic=PICTURE, opts=parse_request(req)))
            except Exception as e:
                record("push", d["name"], "fail", f"One-time {req} not sent to {d['name']}: {e}", traceback.format_exc())
    try:
        doc = once_map_doc()
        if doc and targets:
            push_export(*doc)
        elif not doc:
            log("one-time briefs: no election results held, so no map")
    except Exception as e:
        record("push", "map", "fail", f"One-time election map not sent: {e}", traceback.format_exc())
    record("push", "once", "info", f"One-time briefs sent to {len(targets)} dossier{'s' if len(targets) != 1 else ''}")


def preview_brief(d):
    """What this dossier would send for the latest brief, built but not sent."""
    from piquet.briefs import doc_layout  # imported when called: defined later
    r = db().execute("SELECT data FROM briefs ORDER BY created DESC LIMIT 1").fetchone()
    if not r:
        return {"title": heading(d, "Post-brief", "PRIORITY"), "body": "No brief yet. Build one on the Brief page to preview it here."}
    b = json.loads(r[0])
    if focus_on(d):
        b = focus_brief(d, b)
    m = dossier_brief(d, b)
    if not m:
        return {"title": "(not sent)", "body": "Nothing in the latest brief passes this dossier's filter, and it skips empty briefs."}
    title, body = m
    if not d["format"]["links"]:
        body = strip_links(body)
    pdf = d["format"]["attach_as"] == "pdf" and not d["encrypt"].get("on")
    out = {"title": title, "body": body, "attach": bool(d["format"]["attach"]) and ("PDF" if pdf else "text file"),
           "chars": len(body), "markdown": d["format"]["markdown"], "layout": doc_layout(d["format"].get("layout"))["label"]}
    # A sample alert in this dossier's layout: the highest event in the picture, whatever its filter says.
    ev = next(iter(sorted(PICTURE.get("clusters", []), key=lambda r: (LEVELS.index(r["level"]), -r["n_sources"]))), None)
    if ev:
        why = ev["level"] if ev["level"] in ("FLASH", "IMMEDIATE") else "Sample"
        ab = alert_body(d, ev, why)
        out["alert"] = {"title": alert_title(d, ev, why), "body": strip_links(ab) if not d["format"]["links"] else ab}
    if d["encrypt"].get("on"):
        out.update(sealed_title=f"{APP} sealed dispatch · {d['encrypt']['fp']}",
                   sealed=seal(body[:2700], cipher_of(d["encrypt"]))[:400] + "…")
    return out


# Flags in pushes are the phone's own flag emoji, made from the country's two letters. Kosovo has none.
NO_EMOJI_FLAG = {"xk"}


def flag_emoji(country):
    cc = FLAG_CC.get(country, "")
    if len(cc) != 2 or cc in NO_EMOJI_FLAG:
        return ""
    return "".join(chr(0x1F1E6 + ord(ch) - ord("a")) for ch in cc)


def push_flags(r, n=2):
    """The flags of an event's first countries, for a push line, or an empty string."""
    return "".join(f for f in (flag_emoji(c) for c in r.get("countries", [])[:n]) if f)


def where_text(r):
    return ", ".join(r["countries"][:3]) or ", ".join(r["regions"][:2]) or "Location unclear"


def bluf_line(b, events):
    """The window in one sentence, built from the events this dossier gets, so a filtered
    dossier's BLUF speaks to its own slice."""
    n = len(events)
    pri = sum(1 for r in events if r["level"] != "ROUTINE")
    say = f"{n} event{'s' if n != 1 else ''}, " + (f"{pri} at Priority or above." if pri else "none above Routine.")
    dev = {x["id"] for x in b.get("developing", [])}
    grow = sum(1 for r in events if r["id"] in dev)
    if grow:
        say += f" {grow} growing since the last brief."
    return say


# How much each precedence weighs when the big picture picks the window's themes and places.
SUMMARY_WEIGHT = {"FLASH": 8, "IMMEDIATE": 4, "PRIORITY": 2, "ROUTINE": 1}


def brief_summary(b, events=None, leads=True):
    """The big picture of a brief in a few sentences, from the events it carries, so a filtered
    dossier's summary speaks to its own slice: what the window was mostly about and where, the most
    serious events, home, and what is growing. leads=False leaves out the most serious events, for a
    push whose BLUF line already names the first."""
    evs = list(events if events is not None else (b.get("reports") or {}).values())
    if not evs:
        return []
    names = {k: v.lower() for k, v in RANK_TOPICS}
    themes, places = Counter(), Counter()
    for r in evs:
        w = SUMMARY_WEIGHT.get(r["level"], 1)
        if r.get("primary") and r["primary"] != "uncategorized":
            themes[r["primary"]] += w
        if r.get("regions"):
            places[r["regions"][0]] += w
    out = []
    th = [names.get(k, k) for k, _ in themes.most_common(2)]
    pl = [k for k, _ in places.most_common(2)]
    if th:
        out.append(f"Mostly {', then '.join(th)}" + (f"; centered on {' and '.join(pl)}" if pl else "") + ".")
    elif pl:
        out.append(f"Centered on {' and '.join(pl)}.")
    rank = lambda r: (b.get("rank") or {}).get(r["id"], LEVEL_RANK[r["level"]] + r.get("score", 0))
    top = sorted((r for r in evs if r["level"] != "ROUTINE"), key=rank, reverse=True)
    if leads and top:
        out.append("Most serious: " + "; ".join(f"{r['headline'].strip().rstrip('.')} ({r['level'].title()})" for r in top[:2]) + ".")
    if b.get("ao_label"):
        ao = set(b.get("ao") or [])
        home = sorted((r for r in evs if r["id"] in ao), key=rank, reverse=True)
        if home and home[0]["level"] != "ROUTINE":
            out.append(f"At home: {home[0]['headline'].strip().rstrip('.')}.")
        elif home:
            out.append(f"At home: {len(home)} routine event{'s' if len(home) != 1 else ''}, nothing above Routine.")
        elif not b.get("ao_hazards"):
            out.append("Nothing reported in your AO.")
        if b.get("ao_hazards"):
            out.append(f"{len(b['ao_hazards'])} hazard{'s' if len(b['ao_hazards']) != 1 else ''} near you.")
    dev = {x["id"] for x in b.get("developing", [])}
    grow = sorted((r for r in evs if r["id"] in dev), key=rank, reverse=True)
    if grow:
        out.append(f"{len(grow)} event{'s' if len(grow) != 1 else ''} gaining outlets since the last brief"
                   + (", most of all: " if len(grow) > 1 else ": ") + f"{grow[0]['headline'].strip().rstrip('.')}.")
    return out


def push_figures(r, n=3):
    """An event's numbers, cleaned for a push: one way of writing each, one of each value and kind,
    and no percentages over 100, which are ids and prices read out of links, not shares."""
    out, seen = [], set()
    for f in r.get("figures") or []:
        x = fig_norm(f["figure"].strip())
        pct = re.match(r"(\d+(?:\.\d+)?)\s?(?:%|percent|per cent)", x, re.I)
        if pct and float(pct.group(1)) > 100:
            continue
        if fig_key(x) not in seen:
            seen.add(fig_key(x))
            out.append(x)
    return out[:n]


def summary_line(r, md=False, ref=None, po=None):
    """One event in a brief push, on one line: prosign, headline, where and how old its report was
    when the brief was built. No links; those live in the attachment. po: the dossier's push options."""
    from piquet.briefs import PROSIGN, ages_text, posted_at  # imported when called: defined later
    po = po or PUSH_DEFAULT
    mark = {"prosign": PROSIGN[r["level"]], "word": r["level"].title(), "none": ""}[po["sign"]]
    sign = (f"**{mark}**" if md else f"({mark})" if po["sign"] == "prosign" else f"[{mark}]") if mark else ""
    fl = push_flags(r) if po.get("flags", True) else ""
    if fl:
        sign = (sign + " " if sign else "") + fl
    parts = [r["headline"].strip().rstrip(".")]
    if r.get("heavy"):
        parts.append("heavy coverage")
    if po["where"]:
        parts.append(where_text(r))
    if po["source"]:
        parts.append(r["headline_source"] + (f" +{r['n_sources'] - 1}" if r.get("n_sources", 1) > 1 else ""))
    if po["figures"]:
        parts += push_figures(r, 2)
    age = ages_text(posted_at(r), r.get("last_seen"), ref) if po["age"] else ""
    return (sign + " " if sign else "") + " · ".join(parts) + (f" · {age}" if age else "")


def brief_zone(b, i):
    """HOMEFRONT, CONUS or OCONUS for an event in a brief. Briefs from before zones were stored
    go by the list the event sits in."""
    z = (b.get("zones") or {}).get(i)
    return z or ("homefront" if i in b.get("ao", []) else "conus" if i in b.get("homefront", []) else "oconus")


def brief_rank(b, i):
    r = b["reports"][i]
    return (b.get("rank") or {}).get(i, LEVEL_RANK[r["level"]] + r["score"])


def push_header(d, b):
    """'PIQUET // POST-BRIEF // 161800 EDT OCT 26 // MORNING DESK', the first line of a brief push."""
    return f"{APP.upper()} // {b['title'].upper()} // {b['dtg']} // {d['name'].upper()}"


def war_bluf(b, md=False, po=None):
    """The War Room in one line: the hottest theater and its lead report, then the others."""
    from piquet.briefs import PROSIGN, age_text  # imported when called: defined later
    po = po or PUSH_DEFAULT
    ts = b.get("war") or []
    if not ts:
        return "No active War Room theaters in this window."
    t = ts[0]
    lv = t["level"] or "ROUTINE"
    mark = {"prosign": PROSIGN.get(lv, "R"), "word": lv.title(), "none": ""}[po["sign"]]
    sign = (f"**{mark}**" if md else f"({mark})" if po["sign"] == "prosign" else f"[{mark}]") if mark else ""
    parts = [t["name"] + (f": {t['lead'].strip().rstrip('.')}" if t.get("lead") else ""),
             f"{t['events']} events, {t['outlets']} outlets"]
    age = age_text(t.get("last_seen"), b["created"]) if po["age"] and t.get("last_seen") else ""
    if age:
        parts.append(age)
    more = f" {len(ts)} active theaters: " + ", ".join(x["name"] for x in ts) + "." if len(ts) > 1 else ""
    trk = sum(x.get("n_tracks") or 0 for x in ts)
    if trk:
        lead = next((x for x in ts for p in x.get("tracks") or [] if not p["claims"]), None) or next((x for x in ts if x.get("tracks")), None)
        p = lead["tracks"][0] if lead else None
        more += f" Trackers: {trk} post{'s' if trk != 1 else ''}" + (f", latest {p['name']}: {p['title'].rstrip('.')}" if p else "") + "."
    return (sign + " " if sign else "") + " · ".join(parts) + "." + more


def cip_bluf(b):
    """S2's CIP in one line: the counts, the busiest layers, what is near and the latest incident."""
    cip = b.get("cip")
    if not cip or not (cip["incidents"] or cip["hazards"]):
        return "No S2 CIP reports in this window."
    say = (f"{cip['incidents']} incidents, {cip['hazards']} hazards in the last {cip['hours']} hours"
           + (f", {cip['killed']} killed, {cip['wounded']} wounded" if cip["killed"] or cip["wounded"] else "") + ".")
    if cip["layers"]:
        say += " Busiest: " + ", ".join(f"{k} ({v})" for k, v in cip["layers"][:3]) + "."
    if cip["near"]:
        say += f" {cip['near']} near your area."
    if cip.get("latest"):
        x = cip["latest"][0]
        say += f" Latest: {x['title'].strip().rstrip('.')}" + (f" ({x['country']})" if x.get("country") else "") + "."
    return say


def dossier_brief(d, b):
    """(title, body) of one brief push in this dossier's layout, or None to skip it. The push is
    the bottom line at a glance, no links: a teletype header, then the BLUF naming the highest
    ranked event and the window's counts. The detail lives in the attachment. A War Room or CIP
    brief's BLUF speaks to that instead."""
    from piquet.briefs import changes_line  # imported when called: defined later
    R, fm, hay = b["reports"], d["format"], PICTURE.get("hay", {})
    md = fm["markdown"]
    bold = (lambda t: f"**{t}**") if md else (lambda t: t)
    po = fm.get("push") or PUSH_DEFAULT
    if b.get("only") in ("war", "cip"):
        lines = [push_header(d, b)] if "header" in po["sections"] else []
        lines += ([""] if lines else []) + [bold("BLUF:") + " " + (war_bluf(b, md, po) if b["only"] == "war" else cip_bluf(b))]
        return (push_title(b) if fm["heading"] == "teletype" else heading(d, b["title"], b["precedence"], b["created"])), "\n".join(lines)
    f = d["filter"]
    filtered = bool(f["words"] or f["regions"] or f.get("groups") or f["min_sources"] > 1 or f["min_level"] != "ROUTINE")
    passing, heads, dp = [], set(), dossier_prefs(d)
    for i in sorted(R, key=lambda i: -brief_rank(b, i)):
        k = norm_title(R[i]["headline"]) or i
        if k not in heads and dossier_ok(d, R[i], hay.get(i, ""), dp):
            heads.add(k)
            passing.append(R[i])
    secs = po["sections"]
    cap = max(1, min(fm["max_items"], po["per_zone"]))
    zones = {z: [r for r in passing[1:] if brief_zone(b, r["id"]) == z][:cap] if z in secs else [] for z, _, _ in ZONES}
    top = [r for r in passing[1:] if not any(r in v for v in zones.values())][:fm["max_items"]] if "top" in secs else []
    # Never more events than the dossier allows in all, highest ranked first.
    room = max(0, fm["max_items"] - 1)
    for z in [k for k in secs if k in zones or k == "top"]:
        lst = top if z == "top" else zones[z]
        lst[:] = lst[:room]
        room -= len(lst)
    hz = [] if filtered or not po["hazards"] else (b.get("ao_hazards") or [])[:1]
    lines = warn_lines(b) if "warn" in secs else []
    if not passing:
        empty = nothing_new(b, links=False)
        if filtered and not empty:
            if fm["skip_empty"]:
                return None
            lines.append("Nothing in this brief passes this dossier's filter.")
        elif empty:
            lines = empty
        if "shows" in secs and b.get("shows"):
            lines += ["", bold("SHOWS")] + [f"{e['name']}: {e['title']}" for e in b["shows"][:cap]]
        if "radio" in secs and b.get("radio"):
            lines += ["", bold("RADIO")] + [f"{x['station']}: {x['title']}" for x in b["radio"][:cap]]
    else:
        labels = {z: label for z, label, _ in ZONES}
        for sec in secs:
            if sec == "bluf":
                lines += ([""] if lines else []) + [bold("BLUF:") + " " + summary_line(passing[0], md, b["created"], po) + "."
                                                    + (" " + bluf_line(b, passing) if po["counts"] else "")]
                if po["summary"]:
                    big = brief_summary(b, passing, leads=False)
                    if big:
                        lines.append(bold("Big picture:") + " " + " ".join(big))
            elif sec == "changes" and changes_line(b) and not filtered:
                lines.append(changes_line(b))
            elif sec in labels:
                items = [f"Hazard: {h['title']}" + (f" ({h['km']} km)" if h.get("km") is not None else "")
                         for h in (hz if sec == "homefront" else [])] + [summary_line(r, md, b["created"], po) for r in zones[sec]]
                if items:
                    lines += ["", bold(labels[sec])] + items
            elif sec == "top" and top:
                lines += ["", bold("TOP EVENTS")] + [summary_line(r, md, b["created"], po) for r in top]
            elif sec == "shows" and b.get("shows"):
                lines += ["", bold("SHOWS")] + [f"{e['name']}: {e['title']}" for e in b["shows"][:cap]]
            elif sec == "radio" and b.get("radio"):
                lines += ["", bold("RADIO")] + [f"{x['station']}: {x['title']}" for x in b["radio"][:cap]]
            elif sec == "footer":
                foot = " ".join(x for x in (f"Ages are hours old at {datetime.fromtimestamp(b['created'], TZ):%H:%M %Z}." if po["age"] else "",
                                            "Full brief attached, with times and links for every report." if fm["attach"] else "") if x)
                if foot:
                    lines += ["", foot]
    if not any(x.strip() for x in lines):
        lines = ["No notable events in this brief."]
    if "header" in secs:
        lines = [push_header(d, b), ""] + lines
    if fm["heading"] == "teletype":
        title = push_title(b)
    else:
        title = heading(d, b["title"], b["precedence"], b["created"], min(1, len(passing)) + sum(map(len, zones.values())) + len(top)) \
            + (" (may be missing news)" if brief_stale(b) else "")
    return title, "\n".join(lines).strip()


def dossier_scope(d, b):
    """The brief as far as this dossier's filter lets it, so the attachment carries what the push
    does and nothing else: only the events that pass the filter. A filter by words, regions or groups
    keeps a theater or group only while reporting in it passes, and leaves out the CIP, exploited
    vulnerabilities and The Wire, which it cannot sort. With priorities of its own, what they set to
    Off is left out too. The brief itself when there is no filter."""
    f, own = d["filter"], (d.get("focus") or {}).get("rank_mode") == "own"
    subject = bool(f["words"] or f["regions"] or f.get("groups"))
    if b.get("only") or not (subject or own or f["min_sources"] > 1 or f["min_level"] != "ROUTINE"):
        return b
    hay, dp = dict(PICTURE.get("hay", {}), **PICTURE.get("phay", {})), dossier_prefs(d)
    R = {i: r for i, r in b["reports"].items() if dossier_ok(d, r, hay.get(i, ""), dp)}
    out = dict(b, reports=R)
    if subject:
        def kept(leads):
            return any(isinstance(x, dict) and x.get("id") in R for x in leads or [])
        out.update(war=[t for t in b.get("war") or [] if kept(t.get("leads") or [t.get("lead")])],
                   groups=[g for g in b.get("groups") or [] if g.get("id") in (f.get("groups") or []) or kept(g.get("lead"))],
                   cip=None, kev=None, wire=None, shows=show_scope(b.get("shows"), f["words"]), radio=radio_scope(b.get("radio"), f["words"]))
    return out


def dossier_attach_layout(d):
    """The dossier's attachment layout as it prints: with pages laid out, a story that has no place on them is cut,
    not run on over extra pages, unless the dossier ticks Run on stories that don't fit."""
    lay = d["format"].get("layout")
    if isinstance(lay, dict) and lay.get("plan"):
        lay = dict(lay, solo=not d["format"].get("runon", False))
    return lay


def brief_attachment(d, b, pdf=True, images=True):
    """(content, filename) of the brief attached to this dossier's push: the PDF when the dossier
    asks for one (or the request asked for the Analyst layout) and Chrome can print it, else the
    text file. A sealed dossier always gets text. pdf=False: the text file. images=False: the PDF
    without its pictures."""
    from piquet.briefs import DOC_LAYOUTS, brief_pdf, brief_phone_text, doc_layout, short_url  # imported when called: defined later
    # Every article in the attachment carries its link, whatever the dossier's Links setting.
    links, lay = True, dossier_attach_layout(d)
    want = (b.get("request") or {}).get("layout")
    if want in DOC_LAYOUTS:
        lay = {"preset": want, **{k: (lay or {}).get(k) for k in ("cover", "back", "foot", "articles", "desk")}}
    if b.get("only") in ONLY_TITLES:
        lay = dict(doc_layout(lay), preset="custom", sections=[b["only"]], cover=False, back="", plan=None, tear=None, articles=[])
    b = dossier_scope(d, b)
    if pdf and (d["format"]["attach_as"] == "pdf" or want == "analyst") and not d["encrypt"].get("on"):
        data = brief_pdf(b, links, lay, d, images)
        if data:
            return data, f"brief-{b['id']}.pdf"
    return brief_phone_text(b, links, short_url, lay, d), f"brief-{b['id']}.txt"


def route_of(d):
    """(send to its own phone, [other dossiers its briefs also go to]) for a dossier."""
    r = d.get("route") or {}
    ids = [i for i in r.get("to") or [] if i != d.get("id")]
    targets = [x for x in dossiers() if x["id"] in ids and x.get("active") and x.get("topic")]
    return bool(r.get("own", True)), targets


def clean_route(r, cur=None):
    r = r if isinstance(r, dict) else (cur or {})
    return {"own": bool(r.get("own", True)), "to": [str(i)[:20] for i in (r.get("to") or []) if isinstance(i, str)][:8]}


def deliver_brief(d, b, note=""):
    """Push a brief to one dossier. note: a line added to its push (a requested brief says how
    many requests are left this hour)."""
    from piquet.briefs import PDF_ERR  # imported when called: defined later
    # A War Room or CIP brief is the general picture's: a focus has no theaters or CIP of its own.
    if focus_on(d) and not b.get("only"):
        b = focus_brief(d, b)
    else:
        b = own_brief(d, b)
    m = dossier_brief(d, b)
    if not m:
        record("push", d["name"], "skip", f"{b['title']} not sent to {d['name']}: nothing passed its filter")
        return False
    title, body = m
    analyst = (b.get("request") or {}).get("layout") == "analyst"
    attach, name = brief_attachment(d, b) if d["format"]["attach"] or analyst else (None, None)
    if name and name.endswith(".txt") and (d["format"]["attach_as"] == "pdf" or analyst) and not d["encrypt"].get("on"):
        # The PDF was wanted but could not be printed: say so, and why, instead of a silent swap.
        body += f"\n\nThe PDF could not be made ({PDF_ERR.get('why') or 'Chrome is not set up'}), so the text file is attached instead."
    if note:
        body += f"\n{note}"

    def lighter():
        # ntfy refused the file as too large: the PDF without its pictures, then the text file.
        if name.endswith(".pdf"):
            a, n = brief_attachment(d, b, images=False)
            if n.endswith(".pdf"):
                yield a, n, "\n\nThe PDF was too large to send, so it goes without its pictures."
        a, n = brief_attachment(d, b, pdf=False)
        yield a, n, "\n\nThe PDF was too large to send, so the text file is attached instead."
    lite = lighter if name and name.endswith(".pdf") else None
    own, targets = route_of(d)
    if b.get("request"):
        own, targets = True, []      # a brief asked for from a phone answers that phone
    sent = deliver(d, "brief", title, body, None, attach, name, force_attach=analyst, lighter=lite) if own else False
    for t in targets:
        # The same brief, attachment and all, to another dossier's phone (a dossier's brief may go
        # to another dossier, with or without its own). Its own format and seal stay this dossier's; the phone is that one's.
        if sent:
            time.sleep(3)            # pushes in a row go a few seconds apart
        try:
            ok = deliver(dict(d, topic=t["topic"], server=t["server"], token=t.get("token") or "", encrypt=t["encrypt"], quiet=t.get("quiet") or "", dest=t.get("dest"),
                              name=f"{t['name']} (for {d['name']})"),
                         "brief", title, body + f"\n\nThe {d['name']} dossier's brief, sent to {t['name']}.", None, attach, name,
                         force_attach=analyst, lighter=lite)
            record("push", d["name"], "ok" if ok else "fail", f"{title} sent to {t['name']} in place of or beside {d['name']}'s own")
            sent = sent or ok
        except Exception as e:
            record("push", d["name"], "fail", f"{title} could not be sent to {t['name']}: {e}", traceback.format_exc())
    if sent and b["kind"] != "CUR" and not focus_on(d) and not b.get("only"):
        # What this dossier was sent is what its next brief and its requests count from.
        kv_set("ownbrief:" + d["id"], brief_keep(b))
    if sent and b["kind"] != "CUR" and focus_on(d) and not b.get("only") and not b.get("request"):
        # A focus dossier's own brief, as sent, is what its next one says is new against (never one asked for by phone).
        kv_set("focusbrief:" + d["id"], brief_keep(b))
    t = d.get("tear") or {}
    if sent and t.get("on") and t.get("when") in ("with", "both") and not b.get("request"):
        try:
            tear_send(d, b)
        except Exception as e:
            record("push", d["name"], "fail", f"Tearline for {d['name']} could not be sent: {e}", traceback.format_exc())
    return sent


# ---------------------------------------------------------------- briefs requested from the phone
# Each dossier has a private request topic. The phone sends "brief 6h politics" to it, by a link
# on the control page (the reply to a push's Control page button), and the answer comes back on that
# dossier only. All request topics are checked together, once a minute, in one request. At most 6
# requests an hour across every dossier, the control page included.

REQ_MAX_PER_HOUR = 6
REQ_HELP = ("Send one of: controls | handoff | brief | brief 6h | brief 24h analyst | brief mine | brief priority | brief flash | "
            "brief all | brief cached | warroom | cip | brief 24h faith:catholic, lean:republican, desk:senate, sport:football, "
            "topic:military or region:middle-east | brief ukraine (any words) | combine them, like brief 24h flash topic:cyber")
ONLY_TITLES = {"war": "War Room brief", "cip": "CIP brief"}
# What a request names with kind:key, and the label each kind takes in a brief's title.
REQ_KINDS = {"faith": "Faith", "lean": "Lean", "desk": "Desk", "sport": "Sport", "topic": "Topic", "region": "Region"}
# The parts of a request a brief keeps, so a dossier's own focus brief answers the same request.
REQ_KEEP = ("hours", "mine", "flash", "pri", "all", "words", "match", "layout")


def slug(x):
    return re.sub(r"[^a-z0-9]+", "-", _ci(x)).strip("-")


def req_catalog():
    """kind -> {key: (name, terms or None)} for the kind:key filters a request can name."""
    from piquet.settings import CC_REGION  # imported when called: defined later
    regions = sorted({x for r in PICTURE.get("clusters", []) for x in r.get("regions") or []} | set(CC_REGION.values()))
    # Keys go by slug (white_house -> white-house), the form a command carries.
    return {"faith": {slug(k): (v["name"], v.get("terms") or [], k) for k, v in faiths().items()},
            "lean": {slug(k): (v["name"], None, k) for k, v in leans().items()},
            "desk": {slug(k): (v["name"], v.get("terms") or [], k) for k, v in desks().items()},
            "sport": {slug(k): (v["name"], (v.get("national") or []) + (v.get("international") or []), k) for k, v in sports_list().items()},
            "topic": {slug(k): (name, None, k) for k, name in RANK_TOPICS},
            "region": {slug(x): (x, None, x) for x in regions}}


def request_url(d):
    return f"{d['server'].rstrip('/')}/{quote(d['req_topic'])}" if d and d.get("req_topic") else ""


def control_ok(d):
    """True when this dossier's pushes carry the Control page button: the host turned it on and the
    dossier answers requests on its own request topic."""
    return bool(d["format"].get("control_page") and d["sends"]["requests"] and request_url(d))


def trigger_url(d, cmd):
    """A link that sends this command to the dossier when opened (ntfy publishes a GET to /publish)."""
    base = request_url(d)
    return f"{base}/publish?{urlencode({'message': cmd})}" if base else ""


def dossier_kinds(d):
    """What a dossier is about, from its focus, filter and priorities: religion, politics, war,
    sports, or general. A dossier can be more than one."""
    f, flt, prefs = d["focus"], d["filter"], dossier_prefs(d)
    topics = set(f["topics"]) if focus_on(d) else set()
    high = {k for k, v in (prefs.get("topics") or {}).items() if v in ("high", "top")}
    words = _ci(" ".join(flt["words"] + f["words"]))
    out = []
    if f["religion"]["faiths"] or "religious" in topics | high:
        out.append("religion")
    if f["leans"] or pol_picked(f) or "political" in topics | high or any(w in words for w in ("congress", "senate", "election", "politic")):
        out.append("politics")
    if topics & WARLIKE or high & WARLIKE or flt.get("groups") or any(w in words for w in ("war", "military", "ukraine", "israel", "iran")):
        out.append("war")
    if f["sports"]["sports"] or "sports" in topics:
        out.append("sports")
    return out or ["general"]


def dossier_triggers(d):
    """[(group, [(label, command)])]: every command this dossier answers, from briefs to briefs
    aimed at what it follows. They make the control page and go on the Dossiers page. Labels are
    short: the command printed under each says the rest. Help is left out: the control page is the
    list of commands."""
    f, cat = d["focus"], req_catalog()
    groups = [("Briefs", [("Current brief, 12h", "brief"), ("Last 6h", "brief 6h"), ("Last 24h", "brief 24h"),
                          ("Analyst 24h (PDF, with The Wire)", "brief 24h analyst"), ("Flash and Immediate", "brief flash"),
                          ("Everything, even one outlet", "brief all"), ("Cached, at once", "brief cached")]),
              ("Handoff", [("Weekly handoff", "handoff")]),
              ("War Room and CIP", [("War Room", "warroom"), ("War Room 24h", "warroom 24h"),
                                    ("War Room, cached", "warroom cached"), ("S2 CIP", "cip"), ("S2 CIP, cached", "cip cached")]),
              ("Priorities", [("My priorities", "brief mine"), ("Priority and up, 24h", "brief 24h priority"),
                              ("My priorities, Analyst 24h", "brief 24h mine analyst")])]
    prefs = dossier_prefs(d)
    ranked = [k for k, v in sorted((prefs.get("topics") or {}).items(), key=lambda kv: kv[1] != "top")
              if v in ("high", "top") and slug(k) in cat["topic"]]
    groups[-1][1].extend((f"{cat['topic'][slug(k)][0]}, 24h", f"brief 24h topic:{slug(k)}") for k in ranked[:4])
    aimed = []
    for kind in dossier_kinds(d):
        if kind == "religion":
            picks = [slug(k) for k in f["religion"]["faiths"]] or ["catholic", "protestant", "jewish", "muslim"]
            aimed.append(("Religion", [(f"{cat['faith'][k][0]}, 24h", f"brief 24h faith:{k}") for k in picks[:8] if k in cat["faith"]]
                          + ([("Religious freedom, 48h", "brief 48h faith:freedom")] if "freedom" in cat["faith"] else [])
                          + [("Religion, Analyst 24h", "brief 24h topic:religious analyst")]))
        elif kind == "politics":
            aimed.append(("Politics", [(f"{cat['lean'][slug(k)][0]} coverage, 24h", f"brief 24h lean:{slug(k)}")
                                       for k in f["leans"] if slug(k) in cat["lean"]]
                          + [(f"{v[0]}, 24h", f"brief 24h desk:{k}") for k, v in list(cat["desk"].items())[:6]]
                          + [("Politics, Analyst 24h", "brief 24h topic:political analyst")]))
        elif kind == "war":
            aimed.append(("War and conflict", [("Conflict, 6h", "brief 6h topic:conflict-terror"),
                                               ("Military, 24h", "brief 24h topic:military"),
                                               ("Flash conflict, 24h", "brief 24h flash topic:conflict-terror"),
                                               ("Middle East, 24h", "brief 24h region:middle-east"),
                                               ("Conflict, Analyst 24h", "brief 24h topic:conflict-terror analyst")]))
        elif kind == "sports":
            aimed.append(("Sports", [(f"{cat['sport'][slug(k)][0]}, 24h", f"brief 24h sport:{slug(k)}")
                                     for k in f["sports"]["sports"][:8] if slug(k) in cat["sport"]]))
        else:
            aimed.append(("General", [("Politics, 24h", "brief 24h topic:political"),
                                      ("Conflict, 24h", "brief 24h topic:conflict-terror"),
                                      ("Economy, 24h", "brief 24h topic:financial"),
                                      ("Disasters, 24h", "brief 24h topic:disaster"),
                                      ("Cyber, 24h", "brief 24h topic:cyber"),
                                      ("Health, 24h", "brief 24h topic:health")]))
    words = [w for w in dict.fromkeys(d["filter"]["words"] + f["words"]) if re.fullmatch(r"[\w'-]{2,30}", w)][:6]
    if words:
        aimed.append(("Your words", [("Your words, 24h", "brief 24h " + " ".join(words))]))
    for r in d["filter"]["regions"][:4]:
        if slug(r) in cat["region"]:
            aimed.append(("Your regions", [(f"{r}, 24h", f"brief 24h region:{slug(r)}")]))
    merged = {}
    for g, items in groups + aimed:
        merged.setdefault(g, [])
        merged[g] += [x for x in items if x[1] not in {c for _, c in merged[g]}]
    return [(g, items) for g, items in merged.items() if items]


REQ_USUAL = 4


def note_request_use(d, text):
    """Count each command a dossier sends, for the Your usual row of its control page."""
    k = " ".join(_ci(clean(text)).lstrip("/").split())[:120]
    use = kv_get("req_use", {}) or {}
    mine = use.get(d["id"], {})
    mine[k] = mine.get(k, 0) + 1
    # The 40 most used are kept, so the count stays small.
    use[d["id"]] = dict(sorted(mine.items(), key=lambda kv: -kv[1])[:40])
    kv_set("req_use", use)


def request_page(d):
    """[(group, [(label, command)])] for the control page: the commands this dossier sends most
    (twice or more) lead as Your usual, then every other command, none twice."""
    groups = dossier_triggers(d)
    known = {cmd: label for _, items in groups for label, cmd in items}
    use = (kv_get("req_use", {}) or {}).get(d["id"], {})
    top = [c for c, n in sorted(use.items(), key=lambda kv: -kv[1]) if n >= 2 and c not in ("controls", "help")][:REQ_USUAL]
    if not top:
        return groups
    rest = [(g, [x for x in items if x[1] not in top]) for g, items in groups]
    return [("Your usual", [(known.get(c, c), c) for c in top])] + [x for x in rest if x[1]]


def req_left(times):
    """How many requests are left this hour, said for a reply."""
    n = max(0, REQ_MAX_PER_HOUR - len(times))
    return f"{n} of {REQ_MAX_PER_HOUR} requests left this hour."


def req_wait(times):
    """When the oldest request this hour drops off, said for a reply."""
    mins = max(1, math.ceil((min(times) + 3600 - time.time()) / 60)) if times else 1
    return f"The next one frees up in {mins} min."


def request_links(d=None):
    """Every command this dossier answers as a link, flat, for the Dossiers page and the brief's text."""
    d = d or next((x for x in dossiers() if x["active"] and x["req_topic"] and x["sends"]["requests"]), None)
    if not (d and d["sends"]["requests"] and request_url(d)):
        return []
    return [{"group": g, "label": label, "command": cmd, "url": trigger_url(d, cmd)}
            for g, items in dossier_triggers(d) for label, cmd in items]


# ---------------------------------------------------------------- the control page
# The reply to a push's Control page button, sent to that dossier alone: every command it answers as
# a tappable cell, then the other dossiers the host offers, each with a QR code, a link that subscribes
# the ntfy app to it, and its topic set out to type (ntfy will not take a pasted one). Sealed dossiers
# are never offered: their pushes cannot be read without the cipher.

def offered_dossiers(d):
    """The dossiers d's control page offers to subscribe to."""
    return [x for x in dossiers() if x["id"] != d["id"] and x["active"] and x["topic"]
            and x["format"].get("offer") and not x["encrypt"].get("on")]


def dossier_carries(x):
    """One line on what a dossier sends, for its cell on the subscribe page."""
    from piquet.briefs import BRIEF_NAMES  # imported when called: defined later
    s, out = x["sends"], []
    if s["briefs"]:
        out.append(", ".join(BRIEF_NAMES[k] for k in s["briefs"] if k in BRIEF_NAMES))
    if s["alert_levels"]:
        out.append(" and ".join(k.title() for k in s["alert_levels"]) + " alerts")
    if s["local"]:
        out.append("events in your AO")
    if s["handoff"]:
        out.append("weekly and monthly handoffs")
    if focus_on(x):
        out.append("its own focus")
    return "; ".join(out) or "Notices only"


def topic_typed(t):
    """A topic set out to type: its prefix whole, the random part in fours."""
    pre, _, rest = t.partition("-")
    return (pre + "-" if pre else "") + " ".join(rest[i:i + 4] for i in range(0, len(rest), 4))


def control_doc(d):
    """The control page as a document for doc_html and doc_text."""
    from piquet.briefs import doc_layout, dtg, when_text  # imported when called: defined later
    now = time.time()
    subs = []
    for x in offered_dossiers(d):
        lk = push_links(x["topic"], x["server"])
        subs.append({"name": x["name"], "carries": dossier_carries(x), "link": lk["android"], "qr": qr_svg(lk["android"]),
                     "server": x["server"], "default": x["server"].rstrip("/") == NTFY, "topic": x["topic"],
                     "typed": topic_typed(x["topic"])})
    lay = dict(doc_layout(d["format"].get("layout")), paged=False, breaks="flow")
    return {"kind": "controls", "app": APP.upper(), "title": "CONTROL PAGE", "precedence": "ROUTINE", "dtg": dtg(now),
            "window": d["name"], "built": when_text(now), "ref": now, "layout": lay, "empty": [], "levels": {},
            "stale": None, "warn": [], "end": [], "bottom": [], "sections": [], "subscribe": subs,
            "controls": {"dossier": d["name"], "address": request_url(d),
                         "groups": [(g, [(label, cmd, trigger_url(d, cmd)) for label, cmd in items])
                                    for g, items in request_page(d)]}}


def deliver_controls(d):
    """Send d its control page: a PDF, or the text file when sealed or when Chrome cannot print."""
    from piquet.briefs import doc_html, doc_text, html_pdf  # imported when called: defined later
    doc = control_doc(d)
    pdf = None if d["encrypt"].get("on") else html_pdf(no_emoji(doc_html(doc)))
    att, name = (pdf, "control-page.pdf") if pdf else (doc_text(doc), "control-page.txt")
    n = len(doc["subscribe"])
    deliver(d, "request", f"{APP}: control page",
            f"{d['name']}: tap a cell in the attachment to send that command"
            + (f", or subscribe to {n} other dossier{'s' if n != 1 else ''}" if n else "")
            # The time keeps a second tap within 2 hours from being dropped as a repeat.
            + f". Built {datetime.now(TZ):%H:%M:%S}.",
            None, att, name, priority="low", force_attach=True)


def parse_request(text):
    """'brief 6h mine flash ukraine iran' -> options for a current brief, or None.
    'controls', 'help' and 'handoff' come back as {"cmd": ...}; 'stop' and the like come back as
    {"cmd": "pause"}, answered with where pausing is done. A kind:key the catalog does not
    know comes back as {"bad": ...}, so a typo is answered, never read as a search word."""
    # _ci, not lower(): "İstanbul".lower() carries a combining dot that dropped the word. Commas split too.
    w = _ci(clean(text)).lstrip("/").replace(",", " ")
    w = re.sub(r"-?(\d+(?:\.\d+)?)\s+(hours?|hrs?|h|days?|d|weeks?|w)\b", r"\1\2", w).split()  # "1 day" -> "1day"
    if w and w[0] in ("controls", "control", "menu", "stop", "pause", "unsubscribe", "start", "resume", "help", "?",
                      "commands", "handoff", "weekly"):
        return {"cmd": {"control": "controls", "menu": "controls", "stop": "pause", "unsubscribe": "pause",
                        "start": "pause", "resume": "pause", "?": "help", "commands": "help",
                        "weekly": "handoff"}.get(w[0], w[0]), "cached": "cached" in w[1:]}
    only = {"warroom": "war", "war": "war", "cip": "cip"}
    if not w or w[0] not in ("brief", "current", "b", "analyst", "ana", *only):
        return None
    o, words, match, cat = {"hours": 12}, [], {}, None
    if w[0] in only:
        o["only"] = only[w[0]]
    if w[0] in ("analyst", "ana"):
        o.update(layout="analyst", hours=24)
    for x in w[1:]:
        m = re.fullmatch(r"-?(\d+(?:\.\d+)?)(h|hours?|hrs?|d|days?|w|weeks?)", x)
        if m:
            # The picture holds 48 hours, so longer asks get all of it.
            n = float(m.group(1)) * {"d": 24, "w": 168}.get(m.group(2)[0], 1)
            o["hours"] = max(1, min(48, round(n)))
        elif x in ("mine", "me", "local", "priorities", "prio"):
            o["mine"] = True
        elif x in ("flash", "urgent", "top"):
            o["flash"] = True
        elif x in ("priority", "pri"):
            o["pri"] = True
        elif x in ("all", "everything"):
            o["all"] = True
        elif x in ("cached", "quick", "fast"):
            o["cached"] = True
        elif x in ("analyst", "ana", "full"):
            o["layout"] = "analyst"
        elif x in only:
            o["only"] = only[x]
        elif ":" in x:
            k, _, v = x.partition(":")
            cat = cat or req_catalog()
            if k not in REQ_KINDS or slug(v) not in cat.get(k, {}):
                return {"bad": x, "known": sorted(cat.get(k, {}))[:20] if k in REQ_KINDS else sorted(REQ_KINDS)}
            match.setdefault(k, []).append(slug(v))
        elif re.fullmatch(r"[\w'-]{2,30}", x):
            words.append(x)
    if words:
        o["words"] = words[:6]
    if match:
        o["match"] = match
    names = [cat[k][v][0] for k, vs in match.items() for v in vs] if match else []
    o["label"] = ", ".join([f"{o['hours']}h"] + [k for k in ("mine", "flash", "all", "cached") if o.get(k)]
                           + (["Priority and above"] if o.get("pri") else []) + names + words[:6]
                           + (["Analyst"] if o.get("layout") == "analyst" else []))
    return o


def request_filter(evs, o, hay):
    """The events a request's kind:key filters keep: every kind named must match, any key within it."""
    match = o.get("match") or {}
    if not match:
        return evs
    cat = req_catalog()
    rx = {(k, v): TermMatch(cat[k][v][1]) for k, vs in match.items() if k in ("faith", "desk", "sport")
          for v in vs if v in cat[k] and cat[k][v][1]}

    def ok(r):
        text = r["headline"] + " " + hay.get(r["id"], "")
        for k, vs in match.items():
            if k in ("faith", "desk", "sport"):
                hit = any(rx.get((k, v)) and rx[(k, v)].search(text) for v in vs)
            elif k == "lean":
                ln = {slug(x): n for x, n in event_leans(r).items()}
                hit = any(ln.get(v) for v in vs)
            elif k == "topic":
                ts = {slug(t) for t in event_topics(r)} | {slug(t) for t in r.get("categories") or {}}
                hit = bool(ts & set(vs))
            else:
                hit = bool({slug(x) for x in r.get("regions") or []} & set(vs))
            if not hit:
                return False
        return True
    return [r for r in evs if ok(r)]


def handle_request(text, d):
    from piquet.briefs import make_brief  # imported when called: defined later
    from piquet.editions import send_handoff_to  # imported when called: defined later
    t0 = time.time()
    o = parse_request(text)
    if o is None or o.get("bad"):
        why = (f"'{o['bad']}' is not one I know. Try one of: {', '.join(o['known'])}." if o and o.get("bad")
               else f"'{text[:80]}'. {REQ_HELP}")
        record("request", "phone", "warn", f'Did not understand "{text[:80]}" ({d["name"]})', "Replied with the list of commands.")
        deliver(d, "request", f"{APP} did not understand that", why, priority="low")
        return
    if not d["active"]:
        # A paused dossier answers nothing: only the host turns it back on.
        record("request", "phone", "skip", f'"{text[:80]}" ignored: {d["name"]} is paused')
        return
    if o.get("cmd") == "pause":
        # Others may share this topic, so no phone pauses it for everyone. The host does, on the Dossiers page.
        record("request", "phone", "info", f'"{text[:80]}" on {d["name"]}: pausing is done on the host')
        deliver(d, "request", f"{APP}: pausing is done on the host",
                f"{d['name']} can only be paused from the Dossiers page on the machine running {APP}. "
                "To stop getting it on this phone, delete the subscription in the ntfy app.", priority="low")
        return
    if o.get("cmd") == "help":
        deliver(d, "request", f"{APP}: commands", REQ_HELP + ". Send controls for the control page, which has them all as links.", priority="low")
        return
    times = [t for t in req_stamps() if time.time() - t < 3600]
    if len(times) >= REQ_MAX_PER_HOUR:
        record("request", "phone", "warn", f'Refused "{text[:80]}": {REQ_MAX_PER_HOUR} requests already this hour')
        deliver(d, "request", f"{APP}: too many requests", f"At most {REQ_MAX_PER_HOUR} an hour. {req_wait(times)}",
                priority="low")
        return
    stamp_at = time.time()
    times.append(stamp_at)
    kv_set("req_times", times)
    note_request_use(d, text)
    try:
        if o.get("cmd") == "controls":
            deliver_controls(d)
            record("request", "phone", "ok", f'Answered "{text[:80]}" on {d["name"]} with the control page', secs=time.time() - t0)
            return
        if o.get("cmd") == "handoff":
            send_handoff_to(d, o, req_left(times))
            record("request", "phone", "ok", f'Answered "{text[:80]}" on {d["name"]} with a weekly handoff', secs=time.time() - t0)
            return
        record("request", "phone", "info", f'Received "{text[:80]}" on {d["name"]}', json.dumps(o))
        fresh_pull(o, d, req_left(times))
        if PICTURE.get("clusters"):
            b = make_brief("CUR", pic=PICTURE, opts=o)
        else:
            # No picture yet (just restarted). Build one under the lock so it never runs beside a pull's.
            with WORK:
                b = make_brief("CUR", opts=o)
        deliver_brief(d, b, req_left(times))
    except Exception as e:
        # A request that failed is not counted against the hour, and the phone is told why.
        left = list(req_stamps())
        if stamp_at in left:
            left.remove(stamp_at)
        kv_set("req_times", left)
        record("request", "phone", "fail", f'Answer to "{text[:80]}" failed: {e}', traceback.format_exc(), secs=time.time() - t0)
        request_failed(d, text, e)
        return
    record("request", "phone", "ok", f'Answered "{text[:80]}" on {d["name"]} with {b["id"]}: {len(b["reports"])} events'
           + (", nothing matched" if not b["reports"] else ""), "\n".join(warn_lines(b)), secs=time.time() - t0)


def request_failed(d, text, err):
    """Tell the phone a request could not be answered, why, and what to send instead."""
    why = re.sub(r"\s+", " ", str(err) or type(err).__name__)[:200]
    try:
        deliver(d, "request", f"{APP}: request failed",
                f'"{text[:80]}" could not be answered: {why}. It did not count against the hour. '
                "Send it again, or send: brief cached", priority="default")
    except Exception as e:
        log(f"request: failure notice not sent: {e}")


def fresh_pull(o, d, left=""):
    """Before a requested brief, pull The Wire, GDELT and the core sites if any has not succeeded
    in the last 15 minutes, so the brief is current. Off under Settings, or 'brief cached',
    builds from what is already here. Nothing is pulled once the monthly cap is reached.
    An Analyst brief always looks for the newest Wire report first, since it carries The Wire."""
    from piquet.scheduler import TASKS, paused_pulls, pull_label, pulls_paused, task  # imported when called: defined later
    from piquet.settings import NEWS_PULLS, over_budget, usage_cfg  # imported when called: defined later
    if o.get("cached") or over_budget() or pulls_paused():
        return
    analyst = o.get("layout") == "analyst"
    if not usage_cfg()["request_pull"] and not analyst:
        return
    pulls = NEWS_PULLS if usage_cfg()["request_pull"] else ("wire",)
    held = paused_pulls()
    stale = [(n, f) for n, every, f in TASKS
             if n in pulls and n not in held and (every() or (analyst and n == "wire")) and time.time() - (kv_get("ok:" + n) or 0) > 900]
    if not stale:
        return
    record("request", "phone", "info", "Pulling fresh news first: " + ", ".join(pull_label(n) for n, _ in stale))
    try:
        deliver(d, "request", f"{APP}: pulling fresh news", "Your brief follows in a few minutes. For one right away "
                f"from what {APP} already has, send: brief cached. {left}".rstrip(), priority="low")
    except Exception as e:
        log(f"request: notice not sent: {e}")
    for n, f in stale:
        if task(n, f, wait=900) is None:
            log(f"request: {n} could not start, another pull held on for 15 minutes")


@counted_as("phones")
def poll_requests(since):
    """One look at every dossier's request topic, in one request per ntfy server. Handles each
    new message once. Returns how many."""
    # Paused dossiers are left out: only the host turns one back on. A copied install reads none until the host picks.
    if topics_held():
        return 0
    ds = [d for d in dossiers() if d["active"] and d["topic"] and d["req_topic"] and d["sends"]["requests"]]
    if not ds:
        return 0
    seen = list(kv_get("req_seen", []) or [])
    after = int(kv_get("req_since_ts") or since)
    newest, done = after, 0
    by_server = defaultdict(list)
    for d in ds:
        by_server[d["server"]].append(d)
    for server, group in by_server.items():
        topics = {d["req_topic"]: d for d in group}
        url = f"{server.rstrip('/')}/{','.join(quote(t) for t in topics)}/json?poll=1&since={after}"
        with OPENER.open(Request(url, headers={"User-Agent": APP}), timeout=30) as r:
            raw = read_body(r, 200_000)
        for x in raw.decode("utf-8", "replace").splitlines():
            m = json.loads(x) if x.strip() else {}
            if m.get("event") != "message" or m.get("id") in seen or m.get("topic") not in topics:
                continue
            seen.append(m["id"])
            newest = max(newest, int(m.get("time") or after))
            kv_set("req_seen", seen[-200:])
            done += 1
            try:
                handle_request(m.get("message") or "", topics[m["topic"]])
            except Exception as e:
                record("request", "phone", "fail", f'Request "{(m.get("message") or "")[:80]}" failed: {e}', traceback.format_exc())
                log(f"request: {e}")
                request_failed(topics[m["topic"]], m.get("message") or "", e)
    kv_set("req_since_ts", newest)
    return done


def request_loop():
    """Check the request topics every minute. Requests sent before this start are ignored.
    After a failure the next check waits longer, up to 10 minutes, so an outage costs nothing."""
    kv_set("req_since_ts", int(time.time()))
    gap = 60
    while True:
        db_close_thread()
        time.sleep(gap)
        if standby():
            # Requests sent while stopped are not answered later in a burst.
            kv_set("req_since_ts", int(time.time()))
            continue
        try:
            poll_requests(int(time.time()))
            gap = 60
        except Exception as e:
            gap = min(600, gap * 2)
            record("request", "check", "warn" if "timed out" in str(e) else "fail",
                   f"Could not check the request topics: {e}. Next check in {gap // 60} min.")


def push_links(topic, server=NTFY):
    host = urlparse(server).netloc
    return {"android": f"ntfy://{host}/{topic}?display={APP}", "web": f"{server.rstrip('/')}/{topic}"}


def push_setup():
    """Command line: make a dossier (or return the first) and turn phone pushes on."""
    ds = [d for d in dossiers() if d["active"]]
    return ds[0] if ds else dossier_create({"name": "Primary"})


def push_remove():
    """Command line: pause every dossier. Their topics get one last notice, then nothing."""
    for d in dossiers():
        dossier_set_active(d["id"], False)


def send_sms(text):
    """Email-to-text through the carrier's gateway (number@vtext.com and the like). Free,
    but carriers throttle and some have shut theirs down."""
    n = notify_cfg()
    if n["sms_to"]:
        send_email("", text[:150], to=n["sms_to"], what="text")
        return True
    return False


def quiet_now(n):
    m = re.match(r"(\d{1,2}):?(\d\d)?\s*-\s*(\d{1,2}):?(\d\d)?", (n or {}).get("quiet") or "")
    if not m:
        return False
    now = datetime.now(TZ)
    a = int(m.group(1)) * 60 + int(m.group(2) or 0)
    b = int(m.group(3)) * 60 + int(m.group(4) or 0)
    t = now.hour * 60 + now.minute
    return a <= t < b if a < b else t >= a or t < b


def dispatch(kind, subject, text, url=None, html_body=None, push_text=None, push_file=None, push_full=None, email=True, attach_for=None, force_attach=False):
    """Send one message by email and text (as set in Settings) and to every dossier that takes
    this kind. push_file: the push carries push_text and the full text attached."""
    n = notify_cfg()
    sent, errs = [], []
    chans = (n.get("channels_" + ("alert" if kind == "alert" else "brief")) or []) if email else []
    for ch in chans:
        try:
            if ch == "email" and n["email_on"]:
                send_email(subject, text, html_body=html_body, what=kind)
                sent.append("email")
            elif ch == "sms" and send_sms(subject + ": " + text):
                sent.append("text")
        except Exception as e:
            errs.append(f"{ch}: {e}"[:200])
    names, perrs = fan_out(kind, subject, push_text or text, url, push_full or (text if push_file else None),
                           push_file, "high" if kind == "alert" else "default", attach_for=attach_for, force_attach=force_attach)
    sent += names
    errs += perrs
    if not sent and not errs:
        record("push", kind, "skip", f"Not sent, nothing is set to take this kind of message: {subject}")
    log_n = kv_get("notify_log", [])
    log_n.append({"at": time.time(), "kind": kind, "subject": subject[:120], "sent": sent, "errors": errs})
    kv_set("notify_log", log_n[-100:])
    return sent, errs


def empty_reason(h):
    """Why a brief has no events, from its health record."""
    if not h:
        return "No event in this window reached two outlets or Priority."
    reports = f"{h['articles']} report{'s' if h['articles'] != 1 else ''} came in during this window"
    if not h["articles"]:
        return "No reports came in during this window."
    if h.get("filtered") and not h.get("below"):
        return f"{reports}, but none matched what you asked for."
    if h.get("below"):
        return (f"{reports}, making {h['below']} event{'s' if h['below'] != 1 else ''}, but none reached two "
                f"outlets or Priority. Send 'brief all' to see every one.")
    return f"{reports}, and none made an event."


def brief_stale(b):
    """Why a brief may be missing news, or "": news pulls failing or overdue, a data cap, or no new
    report anywhere for 3 hours."""
    from piquet.briefs import age_text  # imported when called: defined later
    h = b.get("health") or {}
    bad = [w for w in h.get("warn", []) if " overdue" in w or " failed at " in w]
    cap = any("data cap" in w for w in h.get("warn", []))
    newest = h.get("newest")
    old = bool(newest) and b["created"] - newest > 3 * 3600
    parts = ([f"{len(bad)} news pull{'s' if len(bad) != 1 else ''} failing or overdue"] if bad else []) \
        + (["the data cap paused the pulls"] if cap else []) + ([f"the newest report is {age_text(newest, b['created'])}"] if old else [])
    return "; ".join(parts)


def warn_lines(b):
    """Warnings that go above a brief's events, so a thin brief is never mistaken for a quiet day."""
    h = b.get("health") or {}
    st = brief_stale(b)
    out = ([f"MAY BE MISSING NEWS: {st}. Do not read a quiet brief as all clear."] if st else []) \
        + [f"Warning: {w}" for w in h.get("warn", [])]
    if b.get("kind") == "CUR" and h.get("news_at"):
        out.append(f"News as of {datetime.fromtimestamp(h['news_at'], TZ):%H:%M}.")
    return out


def push_title(b):
    """'O IMMEDIATE // MID-DAY BRIEF // 081200 EDT OCT 26', or '... // NOTHING NEW'."""
    from piquet.briefs import PROSIGN  # imported when called: defined later
    miss = " // MAY BE MISSING NEWS" if brief_stale(b) else ""
    if nothing_new(b):
        return f"R // {b['title'].upper()} // {b['dtg']} // NOTHING NEW" + miss
    return f"{PROSIGN[b['precedence']]} {b['precedence']} // {b['title'].upper()} // {b['dtg']}" + miss


def nothing_new(b, links=True):
    """The lines a brief opens with when it found no notable events, or [] when it did."""
    if b.get("reports") or b.get("ao_hazards"):
        return []
    pv = b.get("prev")
    since = (f"the {pv['title'].lower()} at {datetime.fromtimestamp(pv['created'], TZ):%H:%M}"
             if pv else "the start of this window")
    h = b.get("health") or {}
    hrs = round((b['window'][1] - b['window'][0]) / 3600)
    head = (f"Nothing matches that request in the last {hrs} hour{'s' if hrs != 1 else ''}."
            if b.get("kind") == "CUR" else f"Nothing new since {since}.")
    out = [f"{head} " + empty_reason(h)] + warn_lines(b)
    req = {x["command"]: x for x in request_links()} if links else {}
    want = [k for k in ("brief all", "brief 24h") if k in req]
    if want:
        out += [""] + [f"{req[k]['label']}: {req[k]['url']}" for k in want]
    return out


def brief_email(b):
    """send_email arguments for a brief. The body is the quick-read brief; the full record, every
    report and source, rides along as a text file (it can pass a megabyte, and mail apps clip
    long messages)."""
    from piquet.briefs import brief_phone_text, brief_text  # imported when called: defined later
    return {"text": brief_phone_text(b), "what": "brief", "attach": (f"piquet-{b['id']}-full.txt", brief_text(b))}


def notify_brief(b):
    """A scheduled brief: by email if Settings asks for it, and to each dossier that takes it. What
    actually went out, and to whom, is kept and logged: a brief built is not a brief sent."""
    from piquet.briefs import BRIEF_NAMES  # imported when called: defined later
    n = notify_cfg()
    res = {"at": time.time(), "to": [], "skipped": [], "failed": []}
    if b["kind"] in n.get("briefs", []) and n.get("email_on"):
        dispatch_email = [c for c in n.get("channels_brief") or [] if c == "email"]
        if dispatch_email:
            try:
                send_email(push_title(b), **brief_email(b))
                res["to"].append("email")
            except Exception as e:
                res["failed"].append("email")
                log(f"brief email: {e}")
    targets = [d for d in dossiers() if wants(d, "brief") and b["kind"] in d["sends"]["briefs"]]
    for d in targets:
        try:
            (res["to"] if deliver_brief(d, b) else res["skipped"]).append(d["name"])
        except Exception as e:
            res["failed"].append(d["name"])
            log(f"brief push to {d['name']}: {e}")
    done = kv_get("brief_delivery", {}) or {}
    done[b["id"]] = res
    kv_set("brief_delivery", dict(sorted(done.items())[-60:]))
    name = BRIEF_NAMES.get(b["kind"], b["title"])
    record("brief", b["kind"], "ok" if res["to"] else "fail" if res["failed"] else "skip", delivery_text(name, res))


def delivery_text(name, res):
    """'Pre-brief sent to Primary', or why it was not sent at all."""
    if not res:
        return f"{name} not sent"
    parts = ([f"sent to {', '.join(res['to'])}"] if res["to"] else [])
    if res["skipped"]:
        parts.append(f"nothing passed the filter of {', '.join(res['skipped'])}")
    if res["failed"]:
        parts.append(f"failed for {', '.join(res['failed'])} (see Log)")
    if not parts:
        parts.append("not sent: no dossier takes it")
    elif not res["to"]:
        parts[0] = "not sent: " + parts[0]
    return f"{name} " + "; ".join(parts)


def alert_reason(levels, local, mods, pc, r, t):
    """Why an event deserves an alert under these choices, or None."""
    if any(w.startswith("Held at Priority") for w in r.get("why") or []):
        return None  # machine-heard speech alone reaches the briefs, never a phone
    if r["level"] in levels:
        return r["level"]
    if local and t["local"] and r["level"] != "ROUTINE" and r["n_sources"] >= 2:
        return f"Local ({t['local']})"
    flags = sorted(x for x in mods & set(r.get("topics", [])) if x.startswith("Flag: "))
    if flags:
        # A flag the reader set to alert goes out with one outlet: a bill's first mention is the news.
        return "Flagged: " + ", ".join(x[6:] for x in flags)
    if mods & set(r.get("topics", [])) and r["n_sources"] >= 2:
        return ", ".join(sorted(mods & set(r["topics"])))
    if pc and (pc["topics"] or pc["words"]) and ("political" in r["categories"] or "crime" in r["categories"]):
        pm = pol_match(pol_focus(r), pc, None, us_event(r))
        if pm:
            return "Politics: " + ", ".join(([POL_TOPICS[k][0] for k in pm["topics"] if k in pc["topics"]]
                                             or [POL_KINDS[k][0] for k in pm["kinds"]])[:2])
    return None


def alert_text(r):
    from piquet.briefs import first_by, posted_at, stamp  # imported when called: defined later
    return (f"{r['level']}: {r['headline']}\n{r['n_sources']} sources, {r['n_reports']} reports. "
            f"Posted {stamp(posted_at(r))}. First report {stamp(r['first_seen'])} by {first_by(r) or r['members'][0]['source']}.\n"
            f"Read at {r['headline_source']}: {r['headline_url']}\n\nBasis: " + ", ".join(r["why"]))


# ---------------------------------------------------------------- alert pacing
# One story is one alert. It alerts again only when it escalates: its precedence rises, or its
# outlets double (and grow by at least 4). Past ALERT_BURST alerts in an hour, or in quiet hours,
# alerts are held and sent together as one roll-up push.
ALERT_BURST = 3


def alerted_keep(done):
    """The alerted list to store: every event still in the picture, so none of them alerts twice, and
    the latest 2,000 that have left it. A plain cap shorter than the picture let old events alert again."""
    idx = PICTURE.get("index", {})
    ids = list(done)
    return [x for x in ids if x in idx] + [x for x in ids if x not in idx][-2000:]


def escalated(r, was):
    lv, outlets = was
    return LEVELS.index(r["level"]) < lv or r["n_sources"] >= 2 * outlets and r["n_sources"] - outlets >= 4


def alert_title(d, r, why, was=None):
    fl = push_flags(r) if (d["format"].get("push") or PUSH_DEFAULT).get("flags", True) else ""
    head = (f"{fl} " if fl else "") + r["headline"][:110]
    if was:
        head = f"ESCALATED: {head}"
    return f"[{why}] {head}" if d["format"]["heading"] == "plain" else heading(d, head, r["level"])


def alert_body(d, r, why, was=None):
    lines = [f"Why: {why}"] if (d["format"].get("push") or PUSH_DEFAULT)["alert_why"] else []
    if was:
        lines.append(f"Escalated: {LEVELS[was[0]].title()} with {was[1]} outlets when last sent, now "
                     f"{r['level'].title()} with {r['n_sources']}")
    return "\n".join(lines + event_lines(d, r))


def alert_rollup(d, held, idx):
    """(title, body) of one push for the alerts held back: each a line, most severe first."""
    rows = []
    for h in held:
        r = idx.get(h["id"])
        if r:
            rows.append((LEVELS.index(r["level"]), -r["n_sources"], r, h))
    rows.sort(key=lambda x: x[:2])
    top = LEVELS[rows[0][0]] if rows else "ROUTINE"
    lines = [f"{len(held)} alert{'s' if len(held) != 1 else ''} held back"
             + (" in quiet hours" if any(h.get("quiet") for h in held) else " to keep pushes to a few an hour")
             + ", most severe first:", ""]
    for _, _, r, h in rows[:15]:
        lines.append(("ESCALATED " if h.get("was") else "") + summary_line(r) + f" · {h['why']}")
    if len(rows) > 15:
        lines.append(f"and {len(rows) - 15} more")
    title = f"{len(held)} held alerts"
    return (title if d["format"]["heading"] == "plain" else heading(d, title.upper(), top)), "\n".join(lines)


# ---------------------------------------------------------------- local tripwires
# A CIP incident or a hazard (NOAA warning, wildfire, quake) reported within the dossier's fresh hours
# (6 by default) and inside its tripwire radius is pushed at once, in quiet hours too and past the hourly
# limit. One already sent is sent again only if it comes a fifth closer and at least 5 km. What was seen
# is remembered for a week, so an item that drops off the map for a pull and comes back is not new.
TRIP_KEEP = 7 * 86400
# A second layer against repeats: every tripwire sent is logged for a day with where it was and what it
# was, so the same danger reported by another layer (S2's map and the NWS, two feeds of one fire) or
# under a new id is not sent again.
TRIP_SAME_KM, TRIP_SAME_HOURS = 8, 24


def trip_key(i):
    """What a tripwire item is, for matching across layers: its type, or else its title, in plain words."""
    name = i.get("type") or i.get("title") or i.get("layer") or ""
    return re.sub(r"[^a-z]+", " ", name.lower()).strip()


def trip_repeat(sent, i):
    """The earlier tripwire this item repeats, or None: one sent within the day, as close as
    TRIP_SAME_KM to it, of the same kind or with the same title."""
    now, key, title = time.time(), trip_key(i), re.sub(r"\W+", " ", (i.get("title") or "").lower()).strip()
    for x in sent:
        if now - x["at"] > TRIP_SAME_HOURS * 3600 or x.get("lat") is None:
            continue
        if km((x["lat"], x["lon"]), (i["lat"], i["lon"])) <= TRIP_SAME_KM and (
                (key and x.get("key") == key) or (title and x.get("title") == title)):
            return x
    return None


def trip_brief_ref(d, i):
    """Where the last day's briefs mentioned this item, as a line for the tripwire, or None: the brief, its
    time and the section, saying whether this dossier's phone got that brief."""
    title = (i.get("title") or "").strip().lower()
    name = (title if title not in ("", "unknown") else (i.get("type") or i.get("layer") or "")).strip().lower()
    got = kv_get("brief_delivery", {}) or {}
    rows = db().execute("SELECT id, created, data FROM briefs WHERE created>=? AND kind != 'CUR' ORDER BY created DESC LIMIT 4",
                        (time.time() - 86400,)).fetchall()
    for bid, created, data in rows:
        b = json.loads(data)
        where = None
        for n, h in enumerate(b.get("ao_hazards") or [], 1):
            if (h.get("title") or "").strip().lower() == name:
                where = f"HOMEFRONT, hazard {n}"
                break
        if not where:
            for h in ((b.get("cip") or {}).get("nearest") or []):
                if (h.get("title") or "").strip().lower() == title and title:
                    where = "CIP, nearest to you"
                    break
        if where:
            sent = d["name"] in ((got.get(bid) or {}).get("to") or [])
            return (f"In the {b.get('title', 'brief').lower()} at {datetime.fromtimestamp(created, TZ):%H:%M} ({where})"
                    + ("." if sent else ", which this dossier did not get."))
    return None

# What can set a tripwire off. Each dossier picks its own; the tripwire pull reads only the layers
# some dossier picked, only within the largest radius, on its own schedule (Data use, Tripwires).
TRIP_LAYERS = {"incidents": "Incidents on S2's map", "weather": "Severe weather warnings", "fires": "Wildfires",
               "quakes": "Earthquakes", "power": "Large power outages"}
TRIP_ITEMS = {"at": 0, "items": []}


def trip_kind(i):
    """Which tripwire layer a CIP or official item belongs to, or ""."""
    L = i.get("layer") or ""
    if L == "NWS alerts" or L.startswith("NOAA "):
        return "weather"
    return {"Power outages": "power", "Events by Magnitude": "quakes", "Current Incidents": "fires"}.get(L) or \
        ("incidents" if i.get("s2") and i.get("kind") == "incident" else "")


def trip_dossiers():
    return [d for d in dossiers() if d["active"] and d["topic"] and d["sends"].get("tripwire") and d["filter"].get("trip_layers")]


def trip_cycle():
    """The tripwires' own check: only the layers the dossiers' tripwires watch, and only what lies within
    their largest radius, then the tripwire pushes. S2's map is asked for what is near (a few KB a
    layer); NWS warnings and power outages come from their feeds for the states nearby."""
    p = profile()
    here, ds = profile_point(p), trip_dossiers()
    if not here or not ds:
        return 0
    want = {k for d in ds for k in d["filter"]["trip_layers"]}
    radius = max(d["filter"].get("tripwire_km") or 50 for d in ds)
    fresh = max(d["filter"].get("fresh_hours") or 6 for d in ds)
    items, errs = [], []
    if want & {"incidents", "fires", "quakes", "weather"}:
        for L in cip_layers():
            k = trip_kind({"layer": L["title"], "s2": L["s2"], "kind": "hazard" if L["hazard"] else "incident"})
            if k not in want:
                continue
            try:
                items += cip_layer(L, time.time() - fresh * 3600, near=(here[0], here[1], radius))[2]
            except DataCapReached:
                raise
            except Exception as e:
                errs.append(f"{L['title']}: {e}")
    if want & {"weather", "power"} and (p.get("country") or "United States") == "United States":
        abbrs = states_near(here, radius, p)
        for k, fn in (("weather", nws_items), ("power", power_items)):
            if k in want:
                try:
                    items += fn(abbrs, here)
                except DataCapReached:
                    raise
                except Exception as e:
                    errs.append(f"{k}: {e}")
    if errs:
        log("tripwires: " + "; ".join(errs)[:300])
    TRIP_ITEMS.update(at=time.time(), items=items)
    return notify_tripwires(p)


def notify_tripwires(p):
    from piquet.briefs import first_sentence, stamp  # imported when called: defined later
    here = profile_point(p)
    items = cip_items()
    if not here or not items:
        return 0
    now, total = time.time(), 0
    for d in dossiers():
        if not (d["active"] and d["topic"] and d["sends"].get("tripwire")):
            continue
        radius = d["filter"].get("tripwire_km") or 50
        fresh = (d["filter"].get("fresh_hours") or 6) * 3600
        layers = set(d["filter"].get("trip_layers") or TRIP_LAYERS)
        key = "tripwire:" + d["id"]
        seen = kv_get(key)
        # {id: [closest km, last seen]}; older saves kept only the distance.
        first, hits = seen is None, []
        seen = {k: v if isinstance(v, list) else [v, now] for k, v in (seen or {}).items()}
        for i in items:
            if i.get("lat") is None or i["kind"] not in ("incident", "hazard") or trip_kind(i) not in layers:
                continue
            was = (seen.get(i["id"]) or [None])[0]
            if i["id"] in seen:
                seen[i["id"]][1] = now
            # Only what is happening now: an incident needs its time, and anything reported before the
            # dossier's fresh hours is old news, however late it reached the map.
            if (i["kind"] == "incident" and not i.get("ts")) or (i.get("ts") and now - i["ts"] > fresh):
                continue
            if i.get("group") == "Official" and not (i.get("extra") or {}).get("tripwire"):
                continue
            dist = km(here, (i["lat"], i["lon"]))
            if dist > radius:
                continue
            if was is None:
                hits.append((i, dist, None))
            elif dist < was * 0.8 and was - dist >= 5:
                hits.append((i, dist, was))
            seen[i["id"]] = [round(dist if was is None else min(dist, was), 1), now]
        kv_set(key, {k: v for k, v in seen.items() if now - v[1] < TRIP_KEEP})
        if first:
            continue  # what is already near when tripwires are turned on counts as seen
        log_key = "tripsent:" + d["id"]
        sent = [x for x in kv_get(log_key, []) or [] if now - x["at"] < TRIP_SAME_HOURS * 3600]
        go = []
        for i, dist, was in hits:
            # A closer approach of the same item still goes; a new id for a danger already sent does not.
            if was is None and trip_repeat(sent, i):
                continue
            go.append((i, dist, was))
            sent.append({"id": i["id"], "key": trip_key(i), "title": re.sub(r"\W+", " ", (i.get("title") or "").lower()).strip(),
                         "lat": i["lat"], "lon": i["lon"], "at": now})
        kv_set(log_key, sent[-200:])
        for i, dist, was in go[:5]:
            lines = [(f"Closer: {dist:.0f} km from you, was {was:.0f} km" if was else f"{dist:.0f} km from you")
                     + (f" ({i['state']})" if i.get("state") else ""),
                     f"{i['layer']}" + (f" · {i['type']}" if i.get("type") else ""),
                     f"Reported {stamp(i['ts'])}" if i.get("ts") else "Time not given"]
            if i.get("killed") or i.get("wounded"):
                lines.append(f"{i.get('killed') or 0} killed, {i.get('wounded') or 0} wounded")
            if i.get("notes"):
                lines.append(first_sentence(i["notes"], 240))
            ref = trip_brief_ref(d, i)
            if ref:
                lines.append(ref)
            lines += (i.get("links") or [])[:1]
            name = i["title"] if (i.get("title") or "").strip().lower() not in ("", "unknown") else (i.get("type") or i["layer"])
            title = f"NEARBY: {name}"[:120]
            try:
                deliver(d, "alert", title if d["format"]["heading"] == "plain" else heading(d, title, "IMMEDIATE"),
                        "\n".join(lines), (i.get("links") or [None])[0], priority="urgent" if dist < radius / 3 else "high",
                        pkey="tripwire")
                total += 1
            except Exception as e:
                log(f"tripwire to {d['name']}: {e}")
    return total


def notify_alerts():
    """Flash or Immediate events, local events and the reader's pages, once each per channel:
    by email as set in Settings, and to each dossier by its own choices and filter."""
    p = profile()
    hay = PICTURE.get("hay", {})
    live = [r for r in PICTURE.get("clusters", []) if time.time() - r["last_seen"] <= 6 * 3600]
    # Topics, zones and words set to Off under Settings, Priorities never alert.
    prefs = rank_prefs(p)
    live = [r for r in live if not rank_event(r, tailor(r, p, hay.get(r["id"], "")), prefs, hay.get(r["id"], ""))["off"]]
    pc_all = pol_cfg(p) if "politics" in enabled_modules(p) else None
    if pc_all and not (pc_all["topics"] or pc_all["words"]):
        pc_all = None
    tags = {m: module_tags(m, p) for m in MODULES}
    total = 0
    tailored = {}

    def tl(r):
        if r["id"] not in tailored:
            tailored[r["id"]] = tailor(r, p, hay.get(r["id"], ""))
        return tailored[r["id"]]

    # Email and texts, as set under Settings.
    n = notify_cfg()
    if (n["email_on"] or n["sms_to"]) and not quiet_now(n):
        if kv_get("alerted") is None:
            kv_set("alerted", [r["id"] for r in PICTURE.get("clusters", [])])
        else:
            done = dict.fromkeys(kv_get("alerted", []) or [])  # in the order seen, so the oldest are trimmed first
            mods = set().union(*[tags[m] for m in n.get("modules", []) if m in MODULES])
            pc = pc_all if "politics" in n.get("modules", []) else None
            picks = [(w, r) for r in live if r["id"] not in done
                     and time.time() - (r.get("first_seen") or r["last_seen"]) <= 6 * 3600 for w in
                     [alert_reason(n.get("alert_levels", []) if r["n_sources"] >= int(n.get("alert_min_sources") or 1) else [],
                                   n.get("alert_local"), mods, pc, r, tl(r))] if w]
            for why, r in picks[:5]:
                for ch in n.get("channels_alert") or []:
                    try:
                        if ch == "email" and n["email_on"]:
                            send_email(f"[{why}] {r['headline'][:110]}", alert_text(r), what="alert")
                        elif ch == "sms":
                            send_sms(f"[{why}] {r['headline'][:110]}")
                    except Exception as e:
                        log(f"alert {ch}: {e}")
                done[r["id"]] = None
            kv_set("alerted", alerted_keep(done))
            total += len(picks)
    # Each dossier, by its own choices. A story alerts once, and again only when it escalates. At
    # most ALERT_BURST alerts go out in an hour; the rest, and everything in quiet hours, are held
    # and sent together as one roll-up.
    now = time.time()
    idx = dict(PICTURE.get("pindex", {}), **PICTURE.get("index", {}))
    for d in dossiers():
        if not wants(d, "alert"):
            continue
        quiet = quiet_now({"quiet": d["quiet"] or n.get("quiet")})
        key = "alerted:" + d["id"]
        if kv_get(key) is None:
            # First look after a dossier is made or turned on: what is already up counts as seen.
            kv_set(key, [r["id"] for r in PICTURE.get("clusters", [])])
            continue
        done = dict.fromkeys(kv_get(key, []) or [])  # in the order seen, so the oldest are trimmed first
        state = kv_get("alertlvl:" + d["id"], {}) or {}  # id -> [precedence index, outlets] when last alerted
        held = kv_get("alertheld:" + d["id"], []) or []
        sent = [t for t in kv_get("alertsent:" + d["id"], []) or [] if now - t < 3600]
        s = d["sends"]
        mods = set().union(*[tags[m] for m in s["modules"] if m in MODULES])
        pc = pc_all if "politics" in s["modules"] else None
        picks = []
        pool, own = live, (d.get("focus") or {}).get("rank_mode") == "own"
        hx = lambda r: hay.get(r["id"]) or PICTURE.get("phay", {}).get(r["id"], "")
        if focus_on(d) or own:
            # A dossier with its own focus alerts only on events in it, its own pulls included; one with
            # its own priorities leaves out what those set to Off, not what the general ones do.
            dp = dossier_prefs(d, p)
            base = focus_events(d, now - 6 * 3600) if focus_on(d) else \
                [r for r in PICTURE.get("clusters", []) if now - r["last_seen"] <= 6 * 3600]
            pool = [r for r in base if not rank_event(r, tl(r), dp, hx(r))["off"]]
        for r in pool:
            if not item_ok(d, r, hx(r)):
                continue
            why = alert_reason(s["alert_levels"], s["local"], mods, pc, r, tl(r))
            if not why and focus_on(d) and d["focus"]["alert"]:
                fm = focus_match(d, r, hx(r), tl(r))
                why = ("Focus: " + ", ".join(fm[:2])) if fm else None
            if not why:
                continue
            if r["id"] not in done:
                # An event first reported before the fresh hours is old news, even if a new report
                # just joined it or it was regrouped under a new id. Escalations still alert.
                if now - (r.get("first_seen") or r["last_seen"]) <= (d["filter"].get("fresh_hours") or 6) * 3600:
                    picks.append((why, r, None))
                else:
                    done[r["id"]] = None
            elif r["id"] in state and escalated(r, state[r["id"]]):
                picks.append((why, r, state[r["id"]]))
        for why, r, was in picks:
            done[r["id"]] = None
            state[r["id"]] = [LEVELS.index(r["level"]), r["n_sources"]]
            if quiet or len(sent) >= ALERT_BURST:
                held = [h for h in held if h["id"] != r["id"]] + [{"id": r["id"], "why": why, "was": was, "at": now, "quiet": quiet}]
                continue
            try:
                deliver(d, "alert", alert_title(d, r, why, was), alert_body(d, r, why, was), r["headline_url"], priority="high",
                        pkey=r["level"].lower() if r["level"] in ("FLASH", "IMMEDIATE") else "other")
                sent.append(now)
            except Exception as e:
                log(f"alert to {d['name']}: {e}")
        held = held[-40:]
        # The roll-up goes once quiet hours end, or an hour after the first alert was held.
        if held and not quiet and (any(h.get("quiet") for h in held) or now - held[0]["at"] >= 3600):
            try:
                deliver(d, "alert", *alert_rollup(d, held, idx), priority="high" if any(
                    (idx.get(h["id"]) or {}).get("level") == "FLASH" for h in held) else "default")
                sent.append(now)
                held = []
            except Exception as e:
                log(f"alert roll-up to {d['name']}: {e}")
        kv_set(key, alerted_keep(done))
        kv_set("alertlvl:" + d["id"], {k: v for k, v in state.items() if k in idx or k in done})
        kv_set("alertheld:" + d["id"], held)
        kv_set("alertsent:" + d["id"], sent)
        total += len(picks)
    try:
        total += notify_tripwires(p)
    except Exception as e:
        log(f"tripwires: {e}")
    return total


def dossier_public(d):
    """A dossier for the page: everything but the cipher itself, plus its subscribe links and codes."""
    out = json.loads(json.dumps(d))
    out["encrypt"] = {"on": bool(d["encrypt"].get("on")), "fp": d["encrypt"].get("fp", "")}
    if d["topic"]:
        links = push_links(d["topic"], d["server"])
        out.update(links=links, qr_android=qr_svg(links["android"]), qr_web=qr_svg(links["web"]))
        reqs = request_links(d)
        # The QR asks for a current brief.
        out.update(requests=reqs, request_url=request_url(d), request_qr=qr_svg(trigger_url(d, "brief")) if reqs else "")
    out.pop("token", None)
    out["focus_live"], out["focus_mb"] = focus_on(d), focus_estimate(d) if focus_on(d) else 0
    out["focus_shared"] = focus_jobs(d)[1] if focus_on(d) else []
    return out


def cipher_card(d):
    """What the reader needs to open this dossier's sealed pushes on the phone."""
    e = d["encrypt"]
    return {"cipher": cipher_of(e), "fp": e["fp"], "key": e["key"], "value": e["value"], "phrase": e["phrase"],
            "algorithm": f"AES-256-CBC, key from PBKDF2-HMAC-SHA256 with {e.get('iter', SEAL_ITER):,} rounds (OpenSSL format)",
            "decoder": f"{lan_url()}/decode", "openssl": openssl_line(e)}


def dossiers_view():
    from piquet.briefs import BRIEF_NAMES, POL_WHERE, layouts_meta  # imported when called: defined later
    from piquet.settings import usage_cfg  # imported when called: defined later
    from piquet.chatbots import chat_targets  # imported when called: defined later
    return {"dossiers": [dossier_public(d) for d in dossiers()], "moved": topics_held(), "chats": chat_targets(), "kinds": DOSSIER_KINDS, "headings": HEADINGS,
            "priorities": PRIORITIES_NTFY, "levels": LEVELS, "regions": list(LEX["regions"]),
            "modules": {k: module_def(k)["name"] for k in MODULE_IDS if k != "simplycyber"},
            "groups": [{"id": g["id"], "name": g["name"]} for g in load_groups()],
            "briefs": BRIEF_NAMES, "push": push_counts(), "server": NTFY, "pdf_ok": bool(browser_bin()), "trip_layers": TRIP_LAYERS,
            "layouts": layouts_meta(),
            "push_meta": {"sections": {k: {"label": a, "about": b} for k, (a, b) in PUSH_SECTIONS.items()},
                          "signs": PUSH_SIGNS, "prio": PUSH_PRIO_KINDS, "default": PUSH_DEFAULT},
            "recipes": {k: {"label": v["label"], "about": v["about"], "sends": v["sends"], "focus": bool(v.get("focus")), "faith": bool(v.get("faith")),
                            "filter": v.get("filter", {})} for k, v in DOSSIER_RECIPES.items()},
            "focus_meta": {"faiths": {k: v["name"] for k, v in faiths().items()},
                           "sports": {k: v["name"] for k, v in sports_list().items()},
                           "leans": {k: {"name": v["name"], "about": v.get("about", "")} for k, v in leans().items()},
                           "pol": {"d": {k: v["name"] for k, v in desks().items()}, "w": {**POL_WHERE, **{k: k for k in POL_STATES}},
                                   "k": {k: v[0] for k, v in POL_KINDS.items()}, "t": {k: v[0] for k, v in POL_TOPICS.items()}},
                           "scopes": INTEREST_SCOPES, "topics": RANK_TOPICS, "zones": ZONES, "regions": list(LEX["regions"]),
                           "word_kinds": WORD_KINDS, "levels": list(RANK_LEVELS), "general": rank_prefs(),
                           "default": FOCUS_DEFAULT, "fetch": FOCUS_FETCH,
                           "runs_month": round(per_month_runs(usage_cfg()["every"].get("focus")), 1)},
            "looks": {k: {"label": v["label"], "about": v["about"], "format": v["format"], "push": v["push"]} for k, v in DOSSIER_LOOKS.items()},
            "apps": {"android": "https://play.google.com/store/apps/details?id=io.heckel.ntfy",
                     "ios": "https://apps.apple.com/us/app/ntfy/id1625396347", "fdroid": "https://f-droid.org/en/packages/io.heckel.ntfy/"},
            "ao": ao_label(profile())}


def status_counts():
    """Small numbers for the sidebar: Flash and Immediate events up now, and failures today."""
    lv = Counter(s["level"] for s in PICTURE.get("slim", []) if time.time() - s["last_seen"] < 24 * 3600)
    try:
        fails = db().execute("SELECT COALESCE(SUM(n), 0) FROM events WHERE status='fail' AND kind!='console' AND ts>=?",
                             (time.time() - 86400,)).fetchone()[0]
    except sqlite3.Error:
        fails = 0
    return {"flash": lv["FLASH"], "immediate": lv["IMMEDIATE"], "events": sum(lv.values()), "fails": fails,
            "dossiers": sum(1 for d in dossiers() if d["active"])}


# ---- notifications on the menu, per device: each page's badge counts what is new since this device last saw or cleared
# it; visiting the page or tapping the badge clears it, and a page's badges can be turned off and on again.
NOTE_PAGES = {"overview": "HUB: new Flash and Immediate events", "log": "Log: new failures", "dossiers": "Dossiers: active dossiers changed"}


def notes_items():
    """For each page with notifications: (the times of its items, its level, how many in all)."""
    now = time.time()
    hot = [s for s in PICTURE.get("slim", []) if now - s["last_seen"] < 24 * 3600 and s["level"] in ("FLASH", "IMMEDIATE")]
    try:
        fails = [ts for (ts,) in db().execute("SELECT ts FROM events WHERE status='fail' AND kind!='console' AND ts>=?", (now - 86400,))]
    except sqlite3.Error:
        fails = []
    return {"overview": ([s.get("first_seen") or s["last_seen"] for s in hot], "fl" if any(s["level"] == "FLASH" for s in hot) else "warn", len(hot)),
            "log": (fails, "warn", len(fails)),
            "dossiers": ([], "", sum(1 for d in dossiers() if d["active"]))}


def notes_view(dev):
    """The badges this device should see: {page: {n, cls, title}}. A page cleared or visited shows only what came
    after; Dossiers (a count, not a stream) shows again only when the count changes; a page turned off shows none."""
    seen = (kv_get("notes_seen") or {}).get(dev or "host") or {}
    off = set(seen.get("off") or [])
    out = {}
    for page, (times, cls, total) in notes_items().items():
        if page in off:
            continue
        s = seen.get(page) or {}
        if page == "dossiers":
            if total and total != s.get("n"):
                out[page] = {"n": total, "cls": cls, "title": "Active dossiers"}
            continue
        n_ = sum(1 for t in times if t > (s.get("at") or 0))
        if n_:
            out[page] = {"n": n_, "cls": cls, "title": {"overview": "New Flash and Immediate events", "log": "New failures"}[page] + " (tap to clear)"}
    return out


def notes_clear(dev, pages=None):
    """Clear this device's badges on these pages (all when None): only what comes after shows again."""
    allp = kv_get("notes_seen") or {}
    seen = allp.get(dev or "host") or {}
    items = notes_items()
    for p in (pages or list(NOTE_PAGES)):
        if p in NOTE_PAGES:
            seen[p] = {"at": time.time(), "n": items[p][2]}
    allp[dev or "host"] = seen
    kv_set("notes_seen", allp)
    return notes_view(dev)


def notes_switch(dev, page, on):
    """Turn a page's badges off or on again for this device."""
    if page not in NOTE_PAGES:
        raise LookupError("No such page.")
    allp = kv_get("notes_seen") or {}
    seen = allp.get(dev or "host") or {}
    off = set(seen.get("off") or [])
    (off.discard if on else off.add)(page)
    seen["off"] = sorted(off)
    allp[dev or "host"] = seen
    kv_set("notes_seen", allp)
    return {"off": seen["off"], "pages": NOTE_PAGES, "notes": notes_view(dev)}


# ---- What's changed: everything Piquet recorded between going to sleep and waking, for the popup on waking.
# Built only from what is already kept (events, running totals, incidents, the log, briefs, the balance, ISW's date):
# a BLUF of two or three sentences, the most important first, then a section for each kind of change, every line a
# link to the page that holds it.

def whats_changed(since, now=None):
    now = now or time.time()
    since = float(since or now - 3600)
    lv_order = {"FLASH": 0, "IMMEDIATE": 1, "PRIORITY": 2}
    idx = PICTURE.get("index") or {}
    hot = sorted((r for i, r in idx.items() if (r.get("first_seen") or 0) > since and r.get("level") in ("FLASH", "IMMEDIATE")),
                 key=lambda r: (lv_order.get(r["level"], 9), -(r.get("n_sources") or 0)))
    sections, bluf = [], []

    def where(r):
        return ", ".join((r.get("countries") or [])[:2]) or ", ".join((r.get("regions") or [])[:1])
    if hot:
        items = [{"text": r.get("headline") or "Event", "meta": " · ".join(x for x in (r["level"].title(), f"{r.get('n_sources') or 1} outlet{'s' if (r.get('n_sources') or 1) != 1 else ''}", where(r)) if x),
                  "href": f"#event={r['id']}", "level": r["level"]} for r in hot[:12]]
        sections.append({"key": "events", "title": "Flash and Immediate events", "items": items, "more": max(0, len(hot) - 12), "href": "#overview"})
        nf = sum(1 for r in hot if r["level"] == "FLASH")
        bluf.append(f"{nf} Flash and {len(hot) - nf} Immediate event{'s' if len(hot) - nf != 1 else ''} came in while Piquet slept; the most reported: "
                    f"{hot[0].get('headline')}" + (f" ({where(hot[0])})." if where(hot[0]) else "."))
    # Theaters: what each recorded in its running totals, and the incidents placed in it.
    names = {t["id"]: t["name"] for t in load_theaters()}
    th = {}
    for tid, d in db().execute("SELECT theater, data FROM battle WHERE ts > ? AND ts <= ?", (since, now)):
        x = json.loads(d)
        t = th.setdefault(tid, {"events": 0, "killed": 0, "strikes": 0, "incidents": 0})
        t["events"] += 1
        t["killed"] += 0 if withheld("tolls") else x.get("killed", 0) if x.get("killed", 0) <= battle_cap("killed") else 0
        t["strikes"] += 1 if x.get("strikes") else 0
    for tid, n_ in ([] if withheld("attacks") else db().execute("SELECT theater, COUNT(*) FROM incidents WHERE ts > ? AND ts <= ? GROUP BY theater", (since, now))):
        th.setdefault(tid, {"events": 0, "killed": 0, "strikes": 0, "incidents": 0})["incidents"] = n_
    rows = sorted(((tid, v) for tid, v in th.items() if tid in names), key=lambda kv: -(kv[1]["events"] * 3 + kv[1]["incidents"] + kv[1]["killed"] / 10))
    if rows:
        items = [{"text": names[tid], "meta": ", ".join(x for x in (f"{v['events']} event{'s' if v['events'] != 1 else ''}" if v["events"] else "",
                                                                 f"{v['killed']:,} killed as reported" if v["killed"] else "", f"{v['strikes']} with strikes" if v["strikes"] else "",
                                                                 f"{v['incidents']} incident{'s' if v['incidents'] != 1 else ''} placed" if v["incidents"] else "") if x),
                  "href": f"#theater={tid}"} for tid, v in rows[:10]]
        sections.append({"key": "theaters", "title": "Theaters", "items": items, "more": max(0, len(rows) - 10), "href": "#war"})
        tid, v = rows[0]
        bluf.append(f"Fighting was reported in {len(rows)} theater{'s' if len(rows) != 1 else ''}, most in {names[tid]}"
                    + (f" ({v['events']} events" + (f", {v['killed']:,} killed as reported" if v["killed"] else "") + ")." if v["events"] else "."))
    # The front lines, the balance and the briefs.
    more = []
    isw = isw_data() or {}
    try:
        pub = datetime.strptime(str(isw.get("pub_date") or "")[:10], "%Y-%m-%d").replace(tzinfo=TZ).timestamp()
    except ValueError:
        pub = 0
    if pub > since - 86400 and (isw.get("at") or pub) > since:
        more.append({"text": "ISW's front lines updated", "meta": str(isw.get("pub_date") or "")[:10], "href": "#theater=russia-ukraine"})
    try:
        from piquet.balance import bal_meta  # imported when called: defined later
        if (bal_meta().get("checked") or 0) > since:
            more.append({"text": "The military balance was read again", "meta": "Counts and Balance", "href": "#counts"})
    except Exception:
        pass
    bnames = {"AM": "pre-brief", "MD": "mid-day brief", "PM": "post-brief", "CUR": "current brief"}
    for bid, created, kind in db().execute("SELECT id, created, kind FROM briefs WHERE created > ? AND created <= ? ORDER BY created DESC LIMIT 4", (since, now)):
        more.append({"text": f"Brief built: {bnames.get(kind, 'brief')} {bid}", "meta": datetime.fromtimestamp(created, TZ).strftime("%H:%M"), "href": "#overview"})
    if more:
        sections.append({"key": "more", "title": "Front lines, balance and briefs", "items": more, "more": 0, "href": ""})
    # From the log: dossiers sent, traces, and failures.
    log = list(db().execute("SELECT kind, name, status, summary, ts FROM events WHERE ts > ? AND ts <= ? AND kind != 'console' ORDER BY ts DESC", (since, now)))
    sent = [r for r in log if r[0] == "push" and r[2] == "ok"]
    if sent:
        by = Counter(r[1] for r in sent)
        sections.append({"key": "dossiers", "title": "Sent to dossiers", "items": [{"text": name, "meta": f"{n_} send{'s' if n_ != 1 else ''}", "href": "#dossiers"} for name, n_ in by.most_common(8)],
                         "more": max(0, len(by) - 8), "href": "#dossiers"})
    tr = [r for r in log if r[0] == "trace"]
    if tr:
        by = {}
        for r in tr:
            by.setdefault(r[1], r)
        sections.append({"key": "traces", "title": "Traces", "items": [{"text": name, "meta": r[3][:120], "href": "#traces"} for name, r in list(by.items())[:8]],
                         "more": max(0, len(by) - 8), "href": "#traces"})
    ipr = [r for r in log if r[0] == "system" and r[1] == "ip reputation"]
    if ipr:
        sections.insert(0, {"key": "ipr", "title": "IP reputation", "items": [{"text": r[3][:200], "meta": datetime.fromtimestamp(r[4], TZ).strftime("%a %H:%M"),
                                                                              "href": "#settings=crawling", "level": "warn"} for r in ipr[:8]],
                            "more": max(0, len(ipr) - 8), "href": "#settings=crawling"})
        acted = [r for r in ipr if "guard" in r[3]]
        bluf.insert(0, (f"The IP reputation guard {'stopped Piquet' if any('stopped' in r[3] for r in acted) else 'paused pulls'}. " if acted else "")
                    + f"The IP reputation estimate fell fast {sum(1 for r in ipr if 'guard' not in r[3])} time(s).")
    fails = [r for r in log if r[2] == "fail"]
    if fails:
        by = Counter(f"{r[0]}: {r[1]}" for r in fails)
        sections.append({"key": "fails", "title": "Failed", "items": [{"text": k, "meta": f"{n_} time{'s' if n_ != 1 else ''}", "href": "#log"} for k, n_ in by.most_common(8)],
                         "more": max(0, len(by) - 8), "href": "#log"})
        bluf.append(f"{len(fails)} thing{'s' if len(fails) != 1 else ''} failed (the Log has each).")
    if not bluf:
        bluf.append("Nothing of note came in while Piquet slept." if not sections else "Quiet while Piquet slept: no Flash or Immediate events and no fighting reported.")
    return {"since": since, "now": now, "bluf": bluf[:3], "sections": sections, "quiet": not sections}


_TRAY = {"at": 0, "near": 0}


def tray_view(p=None):
    """The top bar's icons: the line's rate now, today's and this month's use, Flash and Immediate
    events up now, hazards and incidents near you, tripwires sent in the last day, the newest Wire
    report, GDELT's cooldown and today's failures. Kept cheap: the nearby count is redone a minute at most."""
    from piquet.settings import budget_state, usage_cfg  # imported when called: defined later
    now = time.time()
    rec = [x for x in BW["recent"] if now - x[0] <= 10]
    rate = sum(x[1] for x in rec) / max(2, now - rec[0][0]) if rec else 0
    if now - _TRAY["at"] > 60:
        p = p or profile()
        here, radius = profile_point(p), max(1, as_int(p.get("radius_km"), 300))
        _TRAY["near"] = sum(1 for i in cip_items() if here and i.get("lat") is not None and i["kind"] in ("incident", "hazard")
                            and (not i.get("ts") or now - i["ts"] < 86400) and km(here, (i["lat"], i["lon"])) <= radius) if here else 0
        _TRAY["trips"] = sum(1 for d in dossiers() for x in kv_get("tripsent:" + d["id"], []) or [] if now - x["at"] < 86400)
        try:
            _TRAY["wire"] = db().execute("SELECT MAX(ts) FROM wire").fetchone()[0] or 0
        except sqlite3.Error:
            _TRAY["wire"] = 0
        _TRAY["at"] = now
    st = budget_state(usage_cfg())
    return {"rate": round(rate), "day_gb": round(st["day"] / 1e9, 2), "near": _TRAY["near"], "trips": _TRAY.get("trips", 0),
            "wire": _TRAY.get("wire", 0), "gdelt_wait": int(gdelt_cooling()), "blocked": BW["block"]}


# What this file adds, for `from piquet.notify import *`: every name defined here, underscored ones too.
__all__ = [k for k, v in list(globals().items()) if k not in _SHARED and k != '_SHARED' and not k.startswith('__') and type(v).__name__ != 'module']
