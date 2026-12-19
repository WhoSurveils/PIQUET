"""PROSE cartographic checks, run on the machine-readable issue's maps (prosemr.mr_geojson),
so a map is checked from its data, never from a picture.

Checks per map: every point inside the frame and inside the projection's extent; labels that collide with each other
or sit on another marker; a label naming a known place drawn far from that place's coordinates (gazetteer distance);
a point inside a disputed or occupied territory on a page that says nothing of its status (the sourced table below);
a legend missing for a map that draws more than one symbol class. Each problem names its page and is a check, not a
verdict: PIQB scores, this lists.

Pure functions, so every rule has fixtures."""
import json, math, os

# Disputed or occupied territories, each with the UN record that states its status (rough boxes: lon0, lat0, lon1, lat1),
# kept in disputed.json (this Piquet's own build under data/views when it has one; the same rule as core.fact_path,
# repeated here so the checks stay free of the rest of Piquet).
# A point inside one needs the page to say so ("occupied", "disputed", "annexed", "control" or the territory's name).
def disputed():
    """The territories a map must state the status of (disputed.json, this Piquet's own copy when it has one)."""
    try:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        own = os.path.join(root, "data", "views", "disputed.json")
        with open(own if os.path.exists(own) else os.path.join(root, "facts", "disputed.json"), encoding="utf-8") as f:
            return [dict(x, box=tuple(x["box"])) for x in json.load(f).get("territories") or []]
    except (OSError, ValueError, KeyError):
        return []
STATUS_WORDS = ("occupied", "disputed", "annex", "control", "administered", "self-governing", "status")


def _boxes_hit(a, b, pad=0.0):
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0] or a[3] + pad <= b[1] or b[3] + pad <= a[1])


def km(a, b):
    """Great-circle distance in km between (lat, lon) pairs."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371.0 * 2 * math.asin(min(1.0, math.sqrt(h)))


def in_box(lat, lon, box):
    return box[0] <= lon <= box[2] and box[1] <= lat <= box[3]


def map_checks(m, page_text="", gazetteer=None, page=None, marker_r=7.0, far_km=150.0):
    """The problems one map shows: [{page, check, ...}]. m: one map of the issue (GeoJSON with frame, bounds,
    features, labels, legend); page_text: every word printed on its page; gazetteer: {place name: (lat, lon)}."""
    out = []
    add = lambda **k: out.append(dict(k, page=page))
    lon0, lat0, lon1, lat1 = m.get("bounds") or (-180, -90, 180, 90)
    feats = m.get("features") or []
    if not feats:
        add(check="map-without-features")
    for f in feats:
        lon, lat = f["geometry"]["coordinates"]
        p = f.get("properties") or {}
        if not p.get("in_frame", True):
            add(check="point-outside-frame", coordinates=[lon, lat])
        if not (lon0 - 1e-6 <= lon <= lon1 + 1e-6 and lat0 - 1e-6 <= lat <= lat1 + 1e-6):
            add(check="extent-misses-point", coordinates=[lon, lat])
    labels = m.get("labels") or []
    for i, a in enumerate(labels):
        for b in labels[i + 1:]:
            if a["text"] != b["text"] and _boxes_hit(a["bbox"], b["bbox"], -0.5):
                add(check="label-collision", texts=[a["text"], b["text"]], el=[a.get("el"), b.get("el")])
    # A label on a marker that is not its own: a marker's own label is the one nearest it (mr_geojson's pick).
    own = {(f["properties"].get("px"), f["properties"].get("py")): f["properties"].get("label") for f in feats if f.get("properties")}
    for (px, py), lab in own.items():
        if px is None:
            continue
        mk = (px - marker_r, py - marker_r, px + marker_r, py + marker_r)
        for t in labels:
            if t["text"] != lab and not t["text"].replace(",", "").isdigit() and _boxes_hit(mk, t["bbox"]):
                add(check="label-over-marker", text=t["text"], marker=[px, py], el=[t.get("el")])
    if gazetteer:
        for f in feats:
            lab = (f.get("properties") or {}).get("label") or ""
            if lab in gazetteer:
                lon, lat = f["geometry"]["coordinates"]
                d = km((lat, lon), gazetteer[lab])
                if d > far_km:
                    add(check="place-mismatch", label=lab, km=round(d))
    low = (page_text or "").lower()
    for t in disputed():
        if any(in_box(f["geometry"]["coordinates"][1], f["geometry"]["coordinates"][0], t["box"]) for f in feats):
            if not any(w in low for w in STATUS_WORDS) and t["name"].split(" ")[0].lower() not in low:
                add(check="disputed-without-note", territory=t["name"], src=t["src"])
    classes = {(f.get("properties") or {}).get("class") for f in feats} - {None, ""}
    if len(classes) > 1 and not m.get("legend"):
        add(check="legend-missing", classes=sorted(classes))
    return out


def page_checks(p, gazetteer=None):
    """Every map check on one page of the issue."""
    text = " ".join(t["t"] for t in p.get("texts") or [])
    return [c for m in p.get("maps") or [] for c in map_checks(m, text, gazetteer, p.get("no"))]
