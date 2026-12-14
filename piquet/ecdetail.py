"""What each close encounter involved, told in full: the craft on each side (how many, of what type, as the record
states them), what the answering side did, and how it ended. Read from the record's own words (Taiwan's daily
report, a Joint Staff release title, a command's release, a news headline and summary); the hand-kept history states
them by hand. A count stays a count, and nothing a record does not say is filled in: an outcome with no contact named
reads "no engagement noted", which is what the record shows.

Also the editor's choices of which encounter pages, pairs, kinds and records go into PROSE."""
import json, re, unicodedata
from piquet.core import *  # noqa: F401,F403
from piquet import core  # noqa: F401

# ---------------------------------------------------------------- craft types, with whose they are
# A type named without a side is the side that flies or sails it (an F-16 is whoever answered).
EC_TYPE_OF = (
    ("China", r"J-(?:7|8|10|11|15|16|20|35)\w*|H-6\w*|Y-(?:8|9|20)\w*|KJ-\d+\w*|WZ-\d+\w*|TB-001|BZK-\d+|GJ-\d+\w*|Z-(?:8|9|18|20)\w*|Shaanxi|Xian H-6"
              r"|Luyang\s*I*\w*|Renhai|Jiangkai\s*I*|Jiangdao|Type\s*0\d\d\w*|Liaoning|Shandong|Fujian|Dongdiao|Yuzhao|Fuchi|Fuyu|Shang|Yuan-class|Song-class"),
    ("Russia", r"Su-(?:24|25|27|30|33|34|35|57)\w*|Tu-(?:22|95|142|160|214)\w*|Il-(?:20|38|76|78)\w*|A-50\w*|MiG-(?:29|31)\w*|Be-12|Ka-(?:27|29|52)\w*"
               r"|Steregushchiy|Udaloy\s*I*|Slava|Sovremenny|Kilo|Akula|Borei|Yasen|Grisha\s*V?|Vishnya|Ropucha|Kuznetsov|Gorshkov|Neustrashimy|Tarantul\s*I*|Karakurt|Buyan"),
    ("Iran", r"Shahed-\d+|Mohajer-\d+|IRGC(?:N)? (?:fast )?boats?"),
    ("North Korea", r"Hwasong-\d+\w*"),
    ("", r"F-(?:15|16|18|22|35|2)\w*|F/A-18\w*|CF-18|P-8\w*|P-3\w*|RC-135\w*|E-3\w*|E-7\w*|EP-3\w*|MQ-(?:1|4|9)\w*|RQ-4\w*|B-(?:1|2|52)\w*|KC-\d+\w*"
           r"|Typhoons?|Rafales?|Gripens?|Mirage\s*\d+\w*|Tornado|Hornets?|Poseidon|Mitsubishi F-2|IDF|Ching-kuo|C-130\w*"),
)
EC_TYPE_RX = [(s, re.compile(r"\b(?:" + rx + r")\b", re.I)) for s, rx in EC_TYPE_OF]
# Plain words for craft, singular to plural.
EC_GENERIC = (("fighter jet", "fighter jets"), ("fighter", "fighters"), ("bomber", "bombers"), ("drone", "drones"), ("helicopter", "helicopters"),
              ("patrol aircraft", "patrol aircraft"), ("reconnaissance aircraft", "reconnaissance aircraft"), ("aircraft", "aircraft"), ("jet", "jets"),
              ("warship", "warships"), ("destroyer", "destroyers"), ("frigate", "frigates"), ("corvette", "corvettes"), ("submarine", "submarines"),
              ("carrier", "carriers"), ("coast guard ship", "coast guard ships"), ("coast guard vessel", "coast guard vessels"), ("vessel", "vessels"),
              ("ship", "ships"), ("boat", "boats"), ("sortie", "sorties"))
EC_NUM = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
          "eleven": 11, "twelve": 12, "a pair of": 2, "a pair": 2, "several": None, "multiple": None}
EC_ADJ = {"Chinese": "China", "PLA": "China", "PLAN": "China", "PLAAF": "China", "Russian": "Russia", "Taiwanese": "Taiwan", "ROC": "Taiwan",
          "Japanese": "Japan", "JASDF": "Japan", "JMSDF": "Japan", "American": "United States", "U.S.": "United States", "US": "United States",
          "Australian": "Australia", "RAAF": "Australia", "Canadian": "Canada", "RCAF": "Canada", "South Korean": "South Korea", "ROK": "South Korea",
          "North Korean": "North Korea", "Philippine": "Philippines", "Filipino": "Philippines", "British": "United Kingdom", "RAF": "United Kingdom",
          "Royal Navy": "United Kingdom", "NATO": "NATO", "Dutch": "Netherlands", "German": "Germany", "French": "France", "Italian": "Italy",
          "Norwegian": "Norway", "Swedish": "Sweden", "Finnish": "Finland", "Polish": "Poland", "Romanian": "Romania", "Turkish": "Turkey",
          "Estonian": "Estonia", "Latvian": "Latvia", "Lithuanian": "Lithuania", "Iranian": "Iran", "IRGC": "Iran", "Vietnamese": "Vietnam", "Indian": "India"}
_ADJ = "|".join(sorted((re.escape(k) for k in EC_ADJ), key=len, reverse=True))
_NUMW = "|".join(sorted((re.escape(k) for k in EC_NUM), key=len, reverse=True))
_TYPES = "|".join(rx for _, rx in EC_TYPE_OF)
_GEN = "|".join(sorted({re.escape(w) for p in EC_GENERIC for w in p}, key=len, reverse=True))
# "2 Chinese J-16s", "three Russian Tu-95MS bombers", "a U.S. Navy P-8A Poseidon", "four Taiwanese fighter jets"
EC_CRAFT_RX = re.compile(r"\b(?P<n>\d{1,3}|" + _NUMW + r")\s+(?:(?P<adj>" + _ADJ + r")\s+)?(?:(?:Navy|Air Force|air force|navy|military|naval|coast guard)\s+)?"
                         r"(?P<type>(?:" + _TYPES + r")(?:\s+(?:" + _GEN + r"))?|" + _GEN + r")\b", re.I)


def ec_side_of_type(t):
    for s, rx in EC_TYPE_RX:
        if rx.search(t):
            return s
    return ""


def ec_craft_text(text, a, b):
    """[{side, n, type}] the text names, in order, each craft once: the count as written (None for "several"), the
    side from the word before it, else from the type, else none (left for the reader rather than guessed)."""
    out, seen = [], set()
    for m in EC_CRAFT_RX.finditer(text or ""):
        n_raw, adj, typ = m.group("n"), m.group("adj") or "", m.group("type").strip()
        n = int(n_raw) if n_raw.isdigit() else EC_NUM.get(n_raw.lower())
        if n_raw.isdigit() and int(n_raw) > 400:
            continue
        side = EC_ADJ.get(adj) or EC_ADJ.get(adj.upper()) or ec_side_of_type(typ)
        if not side:
            continue
        if side not in (a, b) and not (b == "China/Russia" and side in ("China", "Russia")) and side != "NATO":
            continue
        key = (side, typ.lower())
        if key in seen:
            continue
        seen.add(key)
        out.append({"side": side, "n": n, "type": typ})
    return out[:6]


EC_RESPONSE_RX = (
    (r"employed ([^.;]{4,90}?) in response", lambda m: f"employed {m.group(1)} in response"),
    (r"\b(scrambl\w+ [^.;]{0,60}?)(?:[.;]|$)", lambda m: m.group(1)),
    (r"\b(intercept(?:ed|s) [^.;]{0,60}?)(?:[.;]|$)", lambda m: m.group(1)),
    (r"\b(escort\w* [^.;]{0,60}?)(?:[.;]|$)", lambda m: m.group(1)),
    (r"\b(radio (?:warnings?|challenges?)[^.;]{0,50})", lambda m: m.group(1)),
    (r"\b(warn(?:ed|ing) [^.;]{0,60}?)(?:[.;]|$)", lambda m: m.group(1)),
    (r"\b(shadow(?:ed|ing) [^.;]{0,60}?)(?:[.;]|$)", lambda m: m.group(1)),
    (r"\b(monitor(?:ed|ing) [^.;]{0,60}?)(?:[.;]|$)", lambda m: m.group(1)),
)


def ec_response_text(text):
    """What the answering side did, in the record's words, or ""."""
    t = re.sub(r"\s+", " ", text or "")
    for rx, fn in EC_RESPONSE_RX:
        m = re.search(rx, t, re.I)
        if m:
            return fn(m).strip(" ,")[:120]
    return ""


EC_OUTCOME = (
    ("collision", "contact: the craft collided"),
    ("water-cannon", "water cannon used"),
    ("laser", "a laser was aimed"),
    ("flares", "flares or chaff released"),
)
EC_LEFT_RX = re.compile(r"\b(?:left|departed|turned back|exited|withdrew|flew away|sailed away|moved away)\b", re.I)


def ec_outcome_of(r):
    """How it ended: contact or a weapon-adjacent act when the kind is one, the craft leaving when the record says
    so, else no engagement noted."""
    for k, words in EC_OUTCOME:
        if r.get("kind") == k:
            return words
    if EC_LEFT_RX.search(" ".join([r.get("title") or "", r.get("words") or ""])):
        return "the craft left; no engagement noted"
    return "no engagement noted"


# ---------------------------------------------------------------- Japan's Joint Staff release titles, in English
EC_JA_MORE = {
    "ロシア艦載ヘリ": "Russian shipborne helicopter", "情報収集艦": "intelligence ship", "ミサイル駆逐艦": "destroyer", "駆逐艦": "destroyer",
    "小型フリゲート": "corvette", "フリゲート": "frigate", "フリーゲート": "frigate", "ミサイル巡洋艦": "cruiser", "空母": "aircraft carrier",
    "原子力潜水艦": "nuclear submarine", "潜水艦": "submarine", "測量艦": "survey ship", "補給艦": "supply ship", "爆撃機": "bomber",
    "戦車揚陸艦": "tank landing ship", "救難えい船": "rescue tug", "潜水艦救難艦": "submarine rescue ship", "ミサイル護衛哨戒艇": "missile patrol boat",
    "シュパン": "Shupang survey ship", "バルザム": "Balzam intelligence ship", "タランタルⅢ": "Tarantul III missile boat", "アクラ": "Akula submarine",
    "ボレイ": "Borei submarine", "ジャンウェイⅡ": "Jiangwei II frigate", "ロプチャーⅠ": "Ropucha I landing ship", "イングル": "Ingul rescue tug",
    "ダカイ": "Dakai submarine rescue ship", "ハイジウ101": "Haijiu 101", "アルタイ改": "Altay tanker", "ユーシェン": "Yushen landing ship",
    "ネデリン": "Marshal Nedelin tracking ship", "アムガ": "Amga supply ship", "ベロウソフ": "Belousov rescue ship", "ステレグシチーⅡ": "Steregushchiy II frigate",
    "ステレグシチーⅢ": "Steregushchiy III frigate", "ウダロイⅢ": "Udaloy III destroyer", "ジャンカイⅢ": "Jiangkai III frigate", "キロ改": "Improved Kilo submarine",
    "クズネツォフ": "aircraft carrier", "中露共同航行": "China–Russia joint sailing", "中露共同飛行": "China–Russia joint flight", "ロシア": "Russian aircraft",
    "無人機": "drone", "推定中国無人機": "presumed Chinese drone",
}
# Words in a release title that are a place, a heading or the patrol itself, not a craft.
EC_NOT_CRAFT = re.compile(r"\b(?:Sea|Strait|Pacific|between|heading|joint (?:flight|sailing))\b|^Okinawa", re.I)
_CJK = re.compile(r"[　-鿿＀-￯]")


def ec_ja_item(item):
    """One type from a release title, in English: {n, type, more} (more: the other ships "and 2 others" names), or
    None when it holds no type Piquet can name."""
    from piquet.signals import JS_WORDS  # imported when called: defined in a sibling module
    s = unicodedata.normalize("NFKC", item or "").strip()
    more = None
    m = re.search(r"(?:他|ほか)\s*(\d+)\s*隻", s)
    if m:
        more, s = int(m.group(1)), s[:m.start()] + s[m.end():]
    elif re.search(r"(?:他|ほか|を含む複数隻)", s):
        more, s = 0, re.sub(r"(?:他|ほか|を含む複数隻).*$", "", s)
    n = None
    m = re.search(r"[×x]\s*(\d+)\s*機?|(\d+)\s*[隻機]", s)
    if m:
        n, s = int(m.group(1) or m.group(2)), s[:m.start()] + s[m.end():]
    s = re.sub(r"\s+(?:沖宮|東シナ|与那台|対馬海峡|沖縄本島-宮古島間)\S*", "", s).strip()
    s = re.sub(r"発着艦.*$|東シナ海発着艦開始", "", s).strip()
    named = re.findall(r"「([^」]+)」", s)
    words = {unicodedata.normalize("NFKC", k): v for k, v in {**EC_JA_MORE, **JS_WORDS}.items()}
    if named:
        en = " and ".join(words.get(x, x) for x in named)
    else:
        base = s.split("級")[0].strip() if "級" in s else s
        en = words.get(base) or words.get(s)
        if not en and "級" in s:
            rest = s.split("級", 1)[1].strip()
            en = (words.get(base, base) + " " + words.get(rest, rest)).strip()
        en = en or s
    if _CJK.search(en):
        # word by word: "H-6爆撃機" is an H-6 bomber
        for k in sorted(words, key=len, reverse=True):
            if k and k in en:
                en = en.replace(k, " " + words[k] + " ")
        en = re.sub(r"\s+", " ", en.replace("級", " ")).strip()
    if _CJK.search(en) or not en.strip() or EC_NOT_CRAFT.search(en):
        return None
    return {"n": n, "type": en.replace("  ", " ").strip(), "more": more}


def ec_craft_japan(types, side):
    out = []
    for t in types or []:
        x = ec_ja_item(t)
        if x:
            out.append({"side": side, "n": x["n"], "type": x["type"], "more": x["more"]})
    return out


# ---------------------------------------------------------------- the details and the sentence
def ec_details(r):
    """Fill a record's craft, response and outcome from its own words where it does not state them."""
    text = f"{r.get('title') or ''}. {r.get('words') or ''}"
    if not r.get("craft"):
        r["craft"] = ec_craft_text(text, r.get("side_a", ""), r.get("side_b", ""))
    if not r.get("response"):
        r["response"] = ec_response_text(text)
    if not r.get("outcome"):
        r["outcome"] = ec_outcome_of(r)
    return r


EC_ADJ_OF = {v: k for k, v in EC_ADJ.items() if " " not in k and k[0].isupper() and not k.isupper()}
EC_ADJ_OF.update({"United States": "U.S.", "China/Russia": "Chinese and Russian", "NATO": "NATO", "South Korea": "South Korean", "North Korea": "North Korean"})
EC_DID = {"adiz": "entered {a_s} air defence identification zone", "airspace": "violated {a_s} airspace", "waters": "entered {a_s} territorial or contiguous waters",
          "intercept": "flew near {a}", "shadowing": "sailed near {a}", "unsafe": "made an unsafe intercept of {a_s} craft", "collision": "collided with {a_s} craft",
          "water-cannon": "fired water cannon at {a_s} vessels", "laser": "aimed a laser at {a_s} craft", "flares": "released flares near {a_s} craft",
          "radar": "aimed fire-control radar at {a_s} craft", "seizure": "seized {a_s} craft", "missile": "landed missiles near {a}"}
EC_THE = ("United States", "Philippines", "United Kingdom", "Netherlands")


def ec_name(s):
    """A side named in a sentence: "the United States", "Japan"."""
    return f"the {s}" if s in EC_THE else s


def ec_poss(s):
    """"Japan's", "the United States'"."""
    n = ec_name(s)
    return n + ("'" if n.endswith("s") else "'s")


def ec_plural(n, typ):
    if n and n > 1 and not re.search(r"(?:s|aircraft|craft|[A-Z]{2})$", typ) and not re.search(r"\b(?:sorties|ships|aircraft)\b", typ):
        return typ + ("es" if typ.endswith("ch") else "s")
    return typ


def ec_craft_words(craft, side):
    """"2 Chinese J-16s and 3 Russian Tu-95MS" for one side's craft, or ""."""
    parts, said = [], set()
    for c in craft:
        if c["side"] != side and not (side == "China/Russia" and c["side"] in ("China", "Russia")):
            continue
        adj = EC_ADJ_OF.get(c["side"], c["side"])
        if adj in said or re.match(r"(?:PLA|PLAN|PLAAF)\b", c["type"]):
            said.add(adj)
            adj = ""            # "Chinese Y-9 and TB-001", the side said once; "PLA aircraft" says it already
        said.add(adj)
        t = ec_plural(c.get("n") or (2 if c.get("many") else None), c["type"])
        if adj.lower() in t.lower():
            adj = ""
        w = f"{c['n']:,} " if c.get("n") else ""
        w += f"{adj} {t}".strip()
        if c.get("more"):
            w += f" and {c['more']} other{'s' if c['more'] != 1 else ''}"
        elif c.get("more") == 0:
            w += " and others"
        parts.append(w)
    if len(parts) > 1:
        return ", ".join(parts[:-1]) + " and " + parts[-1]
    return parts[0] if parts else ""


def ec_story(r):
    """One sentence, sometimes two, telling the encounter: the craft and what they did, where, the response and the
    outcome. "2 Chinese J-16s and 3 Russian Tu-95MS entered Taiwan's air defence identification zone; Taiwan
    scrambled 4 F-16s; no engagement noted." A record holding only a headline keeps its headline in front."""
    a, b = r.get("side_a") or "", r.get("side_b") or ""
    craft = r.get("craft") or []
    theirs = ec_craft_words(craft, b)
    ours = ec_craft_words(craft, a)
    if r.get("source") == "taiwan-mnd":
        lead = r.get("title") or ""
    elif theirs:
        tpl = (r.get("did") or "").replace("{", "(").replace("}", ")") or EC_DID.get(r.get("kind"), "met {a_s} craft")
        if r.get("did"):
            ours = ""          # a hand-kept record says what was met in its own words
        if ours and "{a_s} craft" in tpl:
            # the craft met, named: "an unsafe intercept of a U.S. EP-3 Aries"
            obj = re.sub(r"^1 ", "an " if re.match(r"1 [AEIO]", ours) else "a ", ours)
            tpl, ours = tpl.replace("{a_s} craft", obj).replace("{a_s} vessels", obj), ""
        did = tpl.format(a=ec_name(a), a_s=ec_poss(a))
        route = (r.get("title") or "").split(";", 1)[1].strip() if r.get("source") == "japan-js" and ";" in (r.get("title") or "") else ""
        if route and _CJK.search(route):
            # a release read before its place names were on the word list: put into English again, and a part still in
            # Japanese left out rather than printed as it stands
            from piquet.signals import js_words  # imported when called: defined in a sibling module
            route = "; ".join(p_ for p_ in (js_words(x) for x in route.split(";")) if p_ and not _CJK.search(p_))
        if route and r.get("kind") in ("shadowing", "intercept"):
            verb = "sailed" if r.get("kind") == "shadowing" else "flew"
            did = f"{verb} {route}" if route.startswith("between") else f"{verb} through the {route}" if re.search(r"Strait|Channel", route) else f"{verb} in the {route}"
        lead = f"{theirs} {did}"
        if r.get("place") and r["place"].lower() not in lead.lower() and not route:
            pl = f"the {r['place']}" if re.search(r"\b(?:Sea|Strait|Ocean|Gulf|Channel)$", r["place"]) else r["place"]
            lead += f" near {pl}" if r.get("kind") not in ("adiz", "airspace", "waters") else f" ({r['place']})"
    else:
        lead = (r.get("title") or "").rstrip(". ")
    if not lead:
        from piquet.encounters import EC_KIND_NAME  # imported when called: encounters imports this module
        lead = f"{EC_KIND_NAME.get(r.get('kind'), 'Encounter')}, {ec_name(a)} and {ec_name(b)}"
    resp = (r.get("response") or "").strip()
    if resp and resp.lower()[:30] in lead.lower():
        resp = ""               # a headline that already says what was done
    if resp and not resp[0].isupper():
        resp = f"{ec_name(a)} {resp}" if a else resp
    if ours and ours.lower() not in resp.lower() and ours.lower() not in lead.lower():
        resp = (resp + f" with {ours}") if resp else f"{ec_name(a)} answered with {ours}"
    out = lead.rstrip(". ")
    if resp:
        out += "; " + resp
    out += f"; {r.get('outcome') or 'no engagement noted'}."
    return out[0].upper() + out[1:]


# ---------------------------------------------------------------- what goes into PROSE
EC_PROSE_PAGES = (("week", "A theater's week"), ("bysea", "By sea and by pair"), ("taiwan", "Taiwan's two pages"),
                  ("nato", "Russia and NATO since 1990"), ("tally", "The tally"),
                  ("act-china", "China since 1990"), ("act-russia", "Russia since 1990"), ("act-nato", "NATO since 1990"),
                  ("act-us", "United States since 1990"), ("act-taiwan", "Taiwan since 1990"))
EC_PROSE_DEF = {"pages": {k: True for k, _ in EC_PROSE_PAGES}, "pairs_off": [], "kinds_off": [], "news": True, "off": []}


def ec_prose_cfg():
    c = kv_get("ec_prose") or {}
    out = json.loads(json.dumps(EC_PROSE_DEF))
    out["pages"].update({k: bool(v) for k, v in (c.get("pages") or {}).items() if k in out["pages"]})
    for k in ("pairs_off", "kinds_off", "off"):
        out[k] = [str(x) for x in (c.get(k) or [])][:2000]
    out["news"] = c.get("news", True) is not False
    return out


def ec_prose_save(b):
    cur = ec_prose_cfg()
    if isinstance(b.get("pages"), dict):
        cur["pages"].update({k: bool(v) for k, v in b["pages"].items() if k in cur["pages"]})
    for k in ("pairs_off", "kinds_off", "off"):
        if isinstance(b.get(k), list):
            cur[k] = [str(x)[:80] for x in b[k]][:2000]
    if "news" in b:
        cur["news"] = bool(b["news"])
    kv_set("ec_prose", cur)
    return cur


def ec_prose_page(key):
    return ec_prose_cfg()["pages"].get(key, True)


def ec_prose_ok(r, cfg=None):
    """Whether a record goes into PROSE: its pair, its kind and itself not left out, and a news-only report only when
    news reports are in."""
    cfg = cfg or ec_prose_cfg()
    if r.get("id") in cfg["off"] or r.get("kind") in cfg["kinds_off"]:
        return False
    if f"{r.get('side_a')}|{r.get('side_b')}" in cfg["pairs_off"]:
        return False
    if not cfg["news"] and r.get("stance") == "reported":
        return False
    return True
