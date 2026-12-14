"""The printed PDF's own text, read with the standard library only (the same on every device:
Pi, Linux, macOS, Windows), so PIQB has an inventory of the issue that does not come from the pipeline's issue.json.

Reads what Chrome (Skia) and most writers produce: indirect objects (object streams too), Flate streams, a page tree, Type0 (two-byte, Identity-H)
and simple fonts with ToUnicode maps, and the text operators (BT/ET, Tf, Tm, Td, TD, T*, TL, Tj, TJ, ', ") under the
graphics state (q/Q, cm). Returns, per page, its text runs with their place in points from the top left. What it cannot
read it says (pdf_pages raises PdfUnread): an unread page is never taken as an empty one."""
import re, zlib


class PdfUnread(ValueError):
    pass


_OBJ = re.compile(rb"(\d+)\s+(\d+)\s+obj\b(.*?)\bendobj", re.S)
_REF = re.compile(rb"(\d+)\s+\d+\s+R")


def _objects(pdf):
    out = {}
    for m in _OBJ.finditer(pdf):
        out[int(m.group(1))] = m.group(3)          # a later copy (an incremental update) replaces an earlier one
    # Objects packed in object streams (PDF 1.5+, /Type /ObjStm): a header of "number offset" pairs, then the objects'
    # bodies one after another from /First. An object written plainly as well keeps its plain copy.
    for body in list(out.values()):
        d = _dict_part(body)
        if not re.search(rb"/Type\s*/ObjStm\b", d):
            continue
        n_, first = re.search(rb"/N\s+(\d+)", d), re.search(rb"/First\s+(\d+)", d)
        if not (n_ and first):
            continue
        try:
            data = _stream(body, out)
        except (PdfUnread, zlib.error):
            continue
        f = int(first.group(1))
        nums = data[:f].split()
        pairs = [(int(nums[i]), int(nums[i + 1])) for i in range(0, min(len(nums) - 1, 2 * int(n_.group(1))), 2)]
        for k, (num, off) in enumerate(pairs):
            end = f + pairs[k + 1][1] if k + 1 < len(pairs) else len(data)
            out.setdefault(num, data[f + off:end])
    return out


def _dict_part(body):
    i = body.find(b"stream")
    return body[:i] if i >= 0 else body


def _stream(body, objs):
    i = body.find(b"stream")
    if i < 0:
        return b""
    head = body[:i]
    start = i + 6
    if body[start:start + 2] == b"\r\n":
        start += 2
    elif body[start:start + 1] in (b"\n", b"\r"):
        start += 1
    m = re.search(rb"/Length\s+(\d+)(\s+\d+\s+R)?", head)
    data = None
    if m:
        n = int(m.group(1))
        if m.group(2):
            ref = objs.get(int(m.group(1)), b"").strip()
            n = int(ref) if ref.isdigit() else -1
        if n >= 0:
            data = body[start:start + n]
    if data is None:
        end = body.rfind(b"endstream")
        data = body[start:end].rstrip(b"\r\n")
    if b"/FlateDecode" in head:
        try:
            data = zlib.decompress(data)
        except zlib.error:
            data = zlib.decompressobj().decompress(data)
    elif b"/Filter" in head:
        raise PdfUnread("a stream filter other than Flate")
    return data


def _ref(d, key):
    m = re.search(rb"/" + key + rb"\s+(\d+)\s+\d+\s+R", d)
    return int(m.group(1)) if m else None


def _hexstr(h):
    h = re.sub(rb"\s+", b"", h)
    if len(h) % 2:
        h += b"0"
    return bytes.fromhex(h.decode("ascii"))


def _cmap(data):
    """A ToUnicode map: {code bytes: text}, and the code width in bytes."""
    m, width = {}, 1
    for blk in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
        for src, dst in re.findall(rb"<([0-9A-Fa-f\s]+)>\s*<([0-9A-Fa-f\s]*)>", blk):
            s = _hexstr(src)
            width = max(width, len(s))
            m[s] = _hexstr(dst).decode("utf-16-be", "replace")
    for blk in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
        for lo, hi, rest in re.findall(rb"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(\[[^\]]*\]|<[0-9A-Fa-f]+>)", blk):
            a, b = _hexstr(lo), _hexstr(hi)
            width = max(width, len(a))
            ia, ib = int.from_bytes(a, "big"), int.from_bytes(b, "big")
            if rest.startswith(b"["):
                for k, d in enumerate(re.findall(rb"<([0-9A-Fa-f]+)>", rest)):
                    m[(ia + k).to_bytes(len(a), "big")] = _hexstr(d).decode("utf-16-be", "replace")
            else:
                base = int.from_bytes(_hexstr(rest[1:-1]), "big")
                for k in range(ib - ia + 1):
                    m[(ia + k).to_bytes(len(a), "big")] = (base + k).to_bytes(2 if base + k < 0x10000 else 4, "big").decode("utf-16-be", "replace")
    return m, width


def _fonts(res, objs):
    """{font name: (map, code width)} for a page's resources dictionary."""
    fd = re.search(rb"/Font\s*(<<.*?>>|\d+\s+\d+\s+R)", res, re.S)
    if not fd:
        return {}
    body = fd.group(1)
    if not body.startswith(b"<<"):
        body = objs.get(int(_REF.match(body).group(1)), b"")
    out = {}
    for name, num in re.findall(rb"/([\w.+-]+)\s+(\d+)\s+\d+\s+R", body):
        fobj = objs.get(int(num), b"")
        tu = _ref(fobj, b"ToUnicode")
        cm, w = _cmap(_stream(objs.get(tu, b""), objs)) if tu else ({}, 1)
        if b"/Type0" in fobj:
            w = 2
        out[name.decode()] = (cm, w)
    return out


_TOK = re.compile(rb"\((?:\\.|[^\\)])*\)|<[0-9A-Fa-f\s]*>|\[|\]|/[^\s/\[\]()<>]+|[-+]?\d*\.?\d+|[A-Za-z'\"*]+|<<|>>", re.S)


def _pdfstr(tok):
    if tok.startswith(b"<"):
        return _hexstr(tok[1:-1])
    s = tok[1:-1]
    out, i = bytearray(), 0
    esc = {b"n": 10, b"r": 13, b"t": 9, b"b": 8, b"f": 12, b"(": 40, b")": 41, b"\\": 92}
    while i < len(s):
        c = s[i:i + 1]
        if c == b"\\" and i + 1 < len(s):
            n = s[i + 1:i + 2]
            if n in esc:
                out.append(esc[n])
                i += 2
                continue
            o = re.match(rb"[0-7]{1,3}", s[i + 1:i + 4])
            if o:
                out.append(int(o.group(0), 8) & 255)
                i += 1 + len(o.group(0))
                continue
            i += 1
            continue
        out += c
        i += 1
    return bytes(out)


def _decode(raw, font):
    cm, w = font or ({}, 1)
    if not cm:
        return raw.decode("latin-1")
    out = []
    for i in range(0, len(raw) - w + 1, w):
        out.append(cm.get(raw[i:i + w], ""))
    return "".join(out)


def _mul(a, b):
    return [a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3],
            a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]]


def _xobjects(res, objs):
    """{name: object number} of a resources dictionary's XObjects."""
    xd = re.search(rb"/XObject\s*(<<.*?>>|\d+\s+\d+\s+R)", res, re.S)
    if not xd:
        return {}
    body = xd.group(1)
    if not body.startswith(b"<<"):
        body = objs.get(int(_REF.match(body).group(1)), b"")
    return {n.decode(): int(k) for n, k in re.findall(rb"/([\w.+-]+)\s+(\d+)\s+\d+\s+R", body)}


def _resources(d, objs):
    res = re.search(rb"/Resources\s*(<<(?:[^<>]|<<(?:[^<>]|<<[^<>]*>>)*>>)*>>|\d+\s+\d+\s+R)", d, re.S)
    if not res:
        return None
    r = res.group(1)
    return objs.get(int(_REF.match(r).group(1)), b"") if not r.startswith(b"<<") else r


def _page_text(content, fonts, height, xobj=None, ctm=None, depth=0):
    """Text runs of one content stream: [{t, x, y, size}] in points, y from the page's top. xobj(name) gives a form's
    (content, fonts, xobj, matrix) to draw where it is called (Do), under the current transform."""
    runs, stack, ops = [], [], []
    ctm, gs = list(ctm or [1, 0, 0, 1, 0, 0]), []
    tm = lm = [1, 0, 0, 1, 0, 0]
    font, size, lead = None, 0.0, 0.0

    def show(text):
        if not text.strip():
            return
        m = _mul(tm, ctm)
        runs.append({"t": text, "x": round(m[4], 1), "y": round(height - m[5], 1), "size": round(abs(size * (m[3] or m[0])), 2)})
    for tok in _TOK.findall(content):
        if tok[:1] in b"(<" and tok not in (b"<<",):
            stack.append(_pdfstr(tok))
        elif tok == b"[":
            ops.append(len(stack))
            stack.append(b"[")
        elif tok == b"]":
            i = ops.pop() if ops else 0
            arr = stack[i + 1:]
            del stack[i:]
            stack.append(arr)
        elif re.fullmatch(rb"[-+]?\d*\.?\d+", tok):
            stack.append(float(tok))
        elif tok.startswith(b"/"):
            stack.append(tok[1:].decode("latin-1"))
        else:
            op = tok.decode("latin-1")
            a = stack
            try:
                if op == "q":
                    gs.append(list(ctm))
                elif op == "Q" and gs:
                    ctm = gs.pop()
                elif op == "cm" and len(a) >= 6:
                    ctm = _mul([float(x) for x in a[-6:]], ctm)
                elif op == "BT":
                    tm = lm = [1, 0, 0, 1, 0, 0]
                elif op == "Tf" and len(a) >= 2:
                    font, size = fonts.get(str(a[-2])), float(a[-1])
                elif op == "TL" and a:
                    lead = float(a[-1])
                elif op == "Tm" and len(a) >= 6:
                    tm = lm = [float(x) for x in a[-6:]]
                elif op in ("Td", "TD") and len(a) >= 2:
                    if op == "TD":
                        lead = -float(a[-1])
                    lm = _mul([1, 0, 0, 1, float(a[-2]), float(a[-1])], lm)
                    tm = list(lm)
                elif op == "T*":
                    lm = _mul([1, 0, 0, 1, 0, -lead], lm)
                    tm = list(lm)
                elif op == "Tj" and a and isinstance(a[-1], bytes):
                    show(_decode(a[-1], font))
                elif op in ("'", '"') and a and isinstance(a[-1], bytes):
                    lm = _mul([1, 0, 0, 1, 0, -lead], lm)
                    tm = list(lm)
                    show(_decode(a[-1], font))
                elif op == "Do" and a and xobj and depth < 8:
                    form = xobj(str(a[-1]))
                    if form:
                        fc, ff, fx, fm = form
                        runs += _page_text(fc, ff, height, fx, _mul(fm, ctm), depth + 1)
                elif op == "TJ" and a and isinstance(a[-1], list):
                    parts = []
                    for x in a[-1]:
                        if isinstance(x, bytes):
                            parts.append(_decode(x, font))
                        elif isinstance(x, float) and x < -200:
                            parts.append(" ")          # a wide negative kern is a space the writer did not print
                    show("".join(parts))
            finally:
                stack = []
    return runs


def _forms(res, objs):
    """A lookup of a resources dictionary's form XObjects: name -> (content, fonts, nested lookup, matrix), or None."""
    names = _xobjects(res, objs)

    def get(name):
        num = names.get(name)
        body = objs.get(num, b"") if num is not None else b""
        d = _dict_part(body)
        if not re.search(rb"/Subtype\s*/Form\b", d):
            return None
        fres = _resources(d, objs) or res
        mm = re.search(rb"/Matrix\s*\[\s*([-\d.\s]+)\]", d)
        m = [float(x) for x in mm.group(1).split()][:6] if mm else [1, 0, 0, 1, 0, 0]
        return _stream(body, objs), _fonts(fres, objs), _forms(fres, objs), m
    return get


def pdf_pages(pdf):
    """Every page's text runs, in page order: [[{t, x, y, size}], ...]. Raises PdfUnread when the PDF cannot be read."""
    if not pdf.startswith(b"%PDF"):
        raise PdfUnread("not a PDF")
    objs = _objects(pdf)
    root = None
    for m in re.finditer(rb"/Root\s+(\d+)\s+\d+\s+R", pdf):
        root = int(m.group(1))
    if root is None or root not in objs:
        raise PdfUnread("no document catalogue found (an object stream or encryption this reader does not open)")
    pages = []

    def walk(num, inherited):
        d = _dict_part(objs.get(num, b""))
        res = re.search(rb"/Resources\s*(<<(?:[^<>]|<<(?:[^<>]|<<[^<>]*>>)*>>)*>>|\d+\s+\d+\s+R)", d, re.S)
        if res:
            r = res.group(1)
            inherited = dict(inherited, res=objs.get(int(_REF.match(r).group(1)), b"") if not r.startswith(b"<<") else r)
        mb = re.search(rb"/MediaBox\s*\[\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*\]", d)
        if mb:
            inherited = dict(inherited, h=float(mb.group(4)) - float(mb.group(2)))
        if re.search(rb"/Type\s*/Pages\b", d):
            kids = re.search(rb"/Kids\s*\[([^\]]*)\]", d)
            for k in _REF.findall(kids.group(1) if kids else b""):
                walk(int(k), inherited)
        elif re.search(rb"/Type\s*/Page\b", d):
            c = re.search(rb"/Contents\s*(\[[^\]]*\]|\d+\s+\d+\s+R)", d)
            nums = [int(x) for x in _REF.findall(c.group(1))] if c else []
            content = b"\n".join(_stream(objs.get(n, b""), objs) for n in nums)
            res = inherited.get("res", b"")
            pages.append(_page_text(content, _fonts(res, objs), inherited.get("h", 792.0), _forms(res, objs)))
    cat = _dict_part(objs[root])
    top = _ref(cat, b"Pages")
    if top is None:
        raise PdfUnread("no page tree")
    walk(top, {})
    if not pages:
        raise PdfUnread("no pages found")
    return pages


def _lines(runs, tol=2.0):
    """The page's runs gathered into lines by baseline within tol points, each line's runs left to right. A run drawn
    twice in one place (a halo's stroke, then its fill) is counted once, and so is text drawn both letter by letter
    and as words (a halo drawn glyph by glyph under its label): the single letters a word run on the same line covers,
    in order from the word's own start, are dropped."""
    seen, uniq = set(), []
    for r in runs:
        k = (r["t"], round(r["x"], 1), round(r["y"], 1))
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    lines = []
    for r in sorted(uniq, key=lambda r: r["y"]):
        if lines and abs(r["y"] - lines[-1][0]) <= tol:
            lines[-1][1].append(r)
        else:
            lines.append([r["y"], [r]])
    out = []
    for _y, ln in lines:
        ln.sort(key=lambda r: r["x"])
        glyphs = [r for r in ln if len(r["t"]) == 1]
        drop = set()
        for w in ln:
            chars = [c for c in w["t"] if not c.isspace()]
            if len(chars) < 2:
                continue
            at = [g for g in glyphs if id(g) not in drop and g["x"] >= w["x"] - 0.5]
            if not at or abs(at[0]["x"] - w["x"]) > 0.5:
                continue
            got, i = [], 0
            for g in at:
                if i == len(chars):
                    break
                if g["t"] == chars[i]:
                    got.append(g)
                    i += 1
                else:
                    break
            if i == len(chars):
                drop |= {id(g) for g in got}
        out.append([r for r in ln if id(r) not in drop])
    return out


def page_lines(runs, tol=2.0):
    """The page's printed lines, each as its runs' text left to right (see _lines for what is counted once)."""
    return [" ".join(r["t"] for r in ln) for ln in _lines(runs, tol)]


def in_line(text, line, gap=3):
    """Whether text's characters run through one printed line in order, at most gap other characters between any two
    (a pin's number printed through a name)."""
    i, since = 0, 0
    for ch in line:
        if i < len(text) and ch == text[i]:
            i, since = i + 1, 0
        elif i:
            since += 1
            if since > gap:
                i, since = (1, 0) if ch == text[0] else (0, 0)
    return i == len(text)


def page_words(runs, tol=2.0):
    """A page's text as one string, runs in reading order: lines gathered by baseline within tol points, each line left
    to right (see _lines for what is counted once)."""
    return " ".join(page_lines(runs, tol))
