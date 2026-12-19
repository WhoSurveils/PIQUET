"""The PROSE Editor's symbols beyond the book's pictograms: flat silhouettes in the book's ink (armour, aircraft,
missiles and blasts, ships, places), any colour and facing either way; and NATO symbols (MIL-STD-2525 / APP-6) drawn
in the browser by milsymbol, which ships with Piquet, checked here before they go into a page: only plain drawing
elements and attributes, nothing that links, styles or runs.

A symbol on a page is a group 24 units tall centred on its point, data-sym its key ("sil-tank", "ms-SHGPUCA----F---"),
data-symname its name for the page's key and data-symw its width in those units."""
import html, math, re
import xml.etree.ElementTree as ET

W = "#FFFFFF"
SIDE, TOP = 48, 24     # the width of a side view and of a top view, 24 units tall


def _star(n, ro, ri, cx=12, cy=12):
    p = []
    for i in range(n * 2):
        r, a = (ri if i % 2 else ro), math.pi * i / n - math.pi / 2
        p.append(f"{cx + r * math.cos(a):.1f},{cy + r * math.sin(a):.1f}")
    return " ".join(p)


def _wheels(xs, y, r=2.6):
    return "".join(f'<circle cx="{x}" cy="{y}" r="{r}"/><circle cx="{x}" cy="{y}" r="{r * .38:.2f}" fill="{W}"/>' for x in xs)


def _holes(xs, y):
    return "".join(f'<circle cx="{x}" cy="{y}" r="1.5" fill="{W}"/>' for x in xs)


ORANGE, RED, BLUE, GREY = "#E07F12", "#D93A2B", "#2F5DB5", "#AEB4BD"

# (key, name, group, width, the drawing in 0..width x 0..24 with the ink left to the group's fill)
PX_SILS = (
    # land
    ("tank", "Tank", "Land", SIDE, f'<rect x="4" y="16" width="38" height="6" rx="3"/><polygon points="3,16 44,16 42,12.5 6,12.5"/><polygon points="13,12.5 13,9 17,6.5 31,6.5 34,9 34,12.5"/><rect x="33" y="7.8" width="14" height="1.6"/>{_holes([8, 14, 20, 26, 32, 38], 19)}'),
    ("ifv", "Fighting vehicle", "Land", SIDE, f'<rect x="5" y="17" width="36" height="5" rx="2.5"/><polygon points="4,17 44,17 44,13 38,8 6,8 4,11"/><rect x="16" y="5" width="10" height="3"/><rect x="25" y="5.8" width="11" height="1.2"/>{_holes([9, 15, 21, 27, 33, 38], 19.5)}'),
    ("apc", "Armoured carrier", "Land", SIDE, f'<polygon points="3,17 45,17 45,13 39,8 5,8 3,11"/><rect x="14" y="6" width="5" height="2"/>{_wheels([9, 17, 31, 39], 19.5, 3)}'),
    ("spg", "Self-propelled gun", "Land", SIDE, f'<rect x="3" y="17" width="40" height="5" rx="2.5"/><polygon points="2,17 44,17 42,13 4,13"/><polygon points="8,13 8,7 26,7 30,10 30,13"/><polygon points="28,9.5 47,3 47.5,4.6 28.5,11"/>{_holes([7, 13, 19, 25, 31, 37], 19.5)}'),
    ("towed", "Towed gun", "Land", SIDE, f'<circle cx="22" cy="18" r="4"/><circle cx="22" cy="18" r="1.4" fill="{W}"/><polygon points="20,17 4,21 4,22.5 22,19"/><polygon points="21,13.5 46,7.5 46.4,9.1 22,15.5"/><rect x="18" y="10.5" width="5" height="6"/>'),
    ("mlrs", "Rocket launcher", "Land", SIDE, f'<polygon points="36,10 43,10 46,14 46,17 36,17"/><rect x="3" y="15" width="43" height="3"/><polygon points="5,14 29,5 31.5,10.5 8,15.5"/><path d="M8 13.4L29.6 5.6M9 14.6L30.6 7.4M10 15.3L31 9" stroke="{W}" stroke-width=".5"/>{_wheels([9, 16, 40], 19.5)}'),
    ("patriot", "Patriot launcher", "Land", SIDE, f'<polygon points="37,10 43,10 47,14 47,17 37,17"/><rect x="2" y="15" width="36" height="2.4"/><polygon points="5,14.5 27,3 30.5,8.6 9,16"/><path d="M6.3 14.8L28 3.9M7.6 15.4L29.2 5.6M8.6 15.8L30 7.2" stroke="{W}" stroke-width=".6"/>{_wheels([6, 11, 41], 19.5)}'),
    ("battery", "Patriot battery", "Land", SIDE, f'<rect x="1" y="14" width="12" height="4"/><polygon points="3,14 8,3 13.5,5.5 10,14"/>{_wheels([4, 10], 19.5, 2)}<g transform="translate(16 3) scale(.66)"><polygon points="37,10 43,10 47,14 47,17 37,17"/><rect x="2" y="15" width="36" height="2.4"/><polygon points="5,14.5 27,3 30.5,8.6 9,16"/>{_wheels([6, 11, 41], 19.5)}</g><g transform="translate(16 13) scale(.45)" opacity=".75"><polygon points="37,10 43,10 47,14 47,17 37,17"/><rect x="2" y="15" width="36" height="2.4"/><polygon points="5,14.5 27,3 30.5,8.6 9,16"/></g>'),
    ("radar", "Air defence radar", "Land", SIDE, f'<polygon points="34,10 42,10 46,14 46,17 34,17"/><rect x="3" y="15" width="43" height="2.6"/><rect x="18" y="10" width="2" height="5"/><polygon points="8,11 22,2 26,5 13,13"/>{_wheels([8, 14, 40], 19.5)}'),
    ("tel", "Missile launcher (TEL)", "Land", SIDE, f'<rect x="2" y="15" width="44" height="3"/><polygon points="38,9 44,9 46,13 46,15 38,15"/><polygon points="6,14 33,4.6 34,6.6 7,16"/><polygon points="33,4.6 37,4 34,6.6"/>{_wheels([7, 13, 19, 33, 41], 19.5, 2.4)}'),
    ("lorry", "Truck", "Land", SIDE, f'<polygon points="33,8 41,8 46,13 46,17 33,17"/><rect x="3" y="6" width="29" height="10" rx="1"/><rect x="3" y="16" width="43" height="2"/>{_wheels([9, 15, 39], 19.5)}'),
    ("troops", "Group of soldiers", "Land", TOP, '<g transform="translate(-3 -6.6) scale(.75)"><circle cx="9" cy="17" r="3.3"/><path d="M4 39v-9.5a5 5 0 0 1 10 0V39z"/>'
     '<circle cx="31" cy="17" r="3.3"/><path d="M26 39v-9.5a5 5 0 0 1 10 0V39z"/><circle cx="20" cy="14.5" r="3.8"/><path d="M14 39V26.5a6 6 0 0 1 12 0V39z"/>'
     '<path d="M25.5 20l6-9 1.3.9-6 9z"/></g>'),
    ("car", "Car", "Land", SIDE, f'<polygon points="3,18 3,14 10,12.5 17,7 31,7 38,12.5 45,14 45,18"/><polygon points="18.5,9 23,9 23,12.5 14,12.5" fill="{W}"/>'
     f'<polygon points="25,9 30,9 35,12.5 25,12.5" fill="{W}"/>{_wheels([12, 36], 18.5, 3.2)}'),
    ("soldier", "Soldier", "Land", TOP, '<circle cx="12" cy="4" r="2.6"/><polygon points="9.4,7.2 14.6,7.2 15.2,15 13.6,15 13.6,23 10.4,23 10.4,15 8.8,15"/><path d="M6.5 13.5L18 6" stroke-width="1.5"/>'),
    # air
    ("fighter", "Fighter jet", "Air", TOP, '<polygon points="12,1 13.2,6 13.5,10 21,15 21,17 13.5,15.5 13.3,19 16,21.5 16,23 12,22 8,23 8,21.5 10.7,19 10.5,15.5 3,17 3,15 10.5,10 10.8,6"/>'),
    ("bomber", "Bomber", "Air", TOP, '<rect x="11" y="1" width="2" height="21" rx="1"/><polygon points="12,6 23.5,15.5 23.5,17 12,11.5 0.5,17 0.5,15.5"/><polygon points="12,18.5 17,21.6 17,22.8 12,21.4 7,22.8 7,21.6"/><rect x="5" y="12.6" width="1.4" height="3"/><rect x="8" y="10.4" width="1.4" height="3"/><rect x="14.6" y="10.4" width="1.4" height="3"/><rect x="17.6" y="12.6" width="1.4" height="3"/>'),
    ("stealth", "Stealth bomber", "Air", TOP, '<polygon points="12,6 23.5,15 21.5,16.6 18,15 15,17 12,15.4 9,17 6,15 2.5,16.6 0.5,15"/>'),
    ("transport", "Transport", "Air", TOP, '<rect x="10.8" y="1" width="2.4" height="21" rx="1.2"/><polygon points="1.5,11 12,8 22.5,11 22.5,12.6 12,10.4 1.5,12.6"/><polygon points="7.5,21 12,19 16.5,21 16.5,22.3 12,21.2 7.5,22.3"/><rect x="5" y="11.2" width="1.4" height="2.4"/><rect x="8" y="10.2" width="1.4" height="2.4"/><rect x="14.6" y="10.2" width="1.4" height="2.4"/><rect x="17.6" y="11.2" width="1.4" height="2.4"/>'),
    ("aew", "Early warning", "Air", TOP, f'<rect x="10.8" y="1" width="2.4" height="21" rx="1.2"/><polygon points="12,7 22.5,13 22.5,14.4 12,10.5 1.5,14.4 1.5,13"/><polygon points="8,21 12,19 16,21 16,22.3 12,21.2 8,22.3"/><circle cx="12" cy="15" r="4" stroke="{W}" stroke-width=".9"/>'),
    ("attackheli", "Attack helicopter", "Air", SIDE, '<polygon points="6,13 13,10 29,10 33,13 32,16 14,17 8,16"/><polygon points="30,11.6 45,11 45,13 30,14"/><rect x="43.6" y="6.5" width="2" height="7.5"/><rect x="6" y="6" width="34" height="1.2"/><rect x="20" y="7" width="2" height="3"/><rect x="15" y="14.4" width="10" height="1.4"/><path d="M9 19.5H31M12 17V19.5M27 17V19.5" stroke-width="1"/>'),
    ("heavyheli", "Transport helicopter", "Air", SIDE, f'<rect x="5" y="9" width="38" height="8" rx="3"/><polygon points="34,9 41,5 43,5 43,9"/><rect x="1" y="6" width="18" height="1.1"/><rect x="29" y="2.6" width="18" height="1.1"/><rect x="9" y="7" width="1.6" height="2"/><rect x="37" y="3.6" width="1.6" height="2"/>{_wheels([11, 37], 19, 1.8)}'),
    ("uav", "Drone", "Air", TOP, '<rect x="11.2" y="3" width="1.6" height="17" rx=".8"/><circle cx="12" cy="4" r="1.6"/><rect x="0.5" y="9" width="23" height="1.6" rx=".8"/><polygon points="12,18.6 6.6,22 7.2,23 12,20.6 16.8,23 17.4,22"/>'),
    ("owa", "Attack drone", "Air", TOP, '<polygon points="12,2 22.5,18.5 18,18.5 16,17 8,17 6,18.5 1.5,18.5"/><rect x="1.3" y="15.5" width="1.2" height="4.5"/><rect x="21.5" y="15.5" width="1.2" height="4.5"/><rect x="11.4" y="17" width="1.2" height="3"/>'),
    ("quad", "Quadcopter", "Air", TOP, '<path d="M6 6L18 18M18 6L6 18" stroke-width="1.8"/><rect x="9.5" y="9.5" width="5" height="5" rx="1"/>'
     + "".join(f'<circle cx="{x}" cy="{y}" r="3.6" fill="none" stroke-width="1.2"/>' for x, y in ((5, 5), (19, 5), (5, 19), (19, 19)))),
    ("airliner", "Airliner", "Air", TOP, '<rect x="10.9" y="1" width="2.2" height="21" rx="1.1"/><polygon points="12,8 22.5,14 22.5,15.4 12,12 1.5,15.4 1.5,14"/><polygon points="8,21 12,19.4 16,21 16,22.2 12,21.2 8,22.2"/><rect x="6.4" y="12.6" width="1.6" height="2.6" rx=".6"/><rect x="16" y="12.6" width="1.6" height="2.6" rx=".6"/>'),
    # missiles and blasts
    ("cruise", "Cruise missile", "Missiles and blasts", SIDE, '<rect x="5" y="10.5" width="37" height="3" rx="1.5"/><polygon points="41,10.5 46.5,12 41,13.5"/><polygon points="6,10.5 3,6 8.5,10.5"/><polygon points="6,13.5 3,18 8.5,13.5"/><polygon points="19,13.5 27,13.5 22,17"/>'),
    ("ballistic", "Ballistic missile", "Missiles and blasts", TOP, f'<rect x="10.2" y="5" width="3.6" height="14"/><polygon points="10.2,5 12,0.8 13.8,5"/><polygon points="10.2,15 6.8,21 10.2,19.5"/><polygon points="13.8,15 17.2,21 13.8,19.5"/><rect x="10.2" y="9" width="3.6" height=".8" fill="{W}"/>'),
    ("interceptor", "Interceptor launch", "Missiles and blasts", TOP, f'<rect x="10.5" y="4" width="3" height="12"/><polygon points="10.5,4 12,1 13.5,4"/><polygon points="10,17 12,23 14,17" fill="{ORANGE}"/><polygon points="{_star(8, 3, 1.4, 19, 5)}" fill="{ORANGE}"/>'),
    ("blast", "Explosion", "Missiles and blasts", TOP, f'<polygon points="{_star(10, 11, 5)}" fill="{ORANGE}"/><polygon points="{_star(8, 6, 3)}" fill="{RED}"/>'),
    ("airstrike", "Airstrike", "Missiles and blasts", TOP, f'<path d="M12 2l1.4 5.5L20 11v1.8l-6.6-1.8v4L16 17v1.6L12 17.6 8 18.6V17l2.6-2v-4L4 12.8V11l6.6-3.5z"/><polygon points="{_star(8, 4.5, 2, 12, 21)}" fill="{ORANGE}"/>'),
    ("shelling", "Shelling", "Missiles and blasts", TOP, f'<circle cx="7" cy="16" r="3"/><path d="M8 15L20 6l1 1.5L9 16.5z"/><polygon points="{_star(7, 4, 1.8, 19, 5)}" fill="{ORANGE}"/>'),
    ("impact", "Impact", "Missiles and blasts", TOP, f'<path d="M4 3l9 9-2 2-9-9z"/><polygon points="{_star(10, 7, 3, 16, 16)}" fill="{RED}"/>'),
    ("fire", "Fire", "Missiles and blasts", TOP, f'<path d="M12 2c1 4 6 6 6 12a6 6 0 0 1-12 0c0-3 2-5 3-7 0 3 1 4 2 4 0-3-1-6 1-9z" fill="{ORANGE}"/><path d="M12 12c1 2 3 3 3 5a3 3 0 0 1-6 0c0-2 2-3 3-5z" fill="{RED}"/>'),
    ("mine", "Mine", "Missiles and blasts", TOP, '<circle cx="12" cy="13" r="6"/><path d="M11 3h2v4h-2zM11 19h2v3h-2zM3 12h4v2H3zM17 12h4v2h-4z"/>'),
    ("navalmine", "Naval mine", "Missiles and blasts", TOP, f'<circle cx="12" cy="11" r="6"/><path d="M11.4 17h1.2v5h-1.2z"/><path d="M6 3l2 3M18 3l-2 3M12 2v3" stroke-width="1.6"/><path d="M2 21h20" stroke="{BLUE}" stroke-width="1.5"/>'),
    # sea
    ("destroyer", "Destroyer", "Sea", SIDE, '<polygon points="1,14 47,12 44,19 5,19"/><polygon points="14,14 14,9 22,9 24,7 29,7 31,9 34,9 34,14"/><rect x="25.6" y="1.5" width="1.2" height="5.5"/><rect x="23.5" y="3" width="5.4" height=".9"/><rect x="37" y="11.6" width="3" height="2"/><rect x="39" y="12" width="5" height=".9"/>'),
    ("frigate", "Frigate", "Sea", SIDE, '<polygon points="3,14 45,12.5 42,19 6,19"/><polygon points="16,14 16,9.5 30,9.5 32,14"/><rect x="23" y="3" width="1.2" height="6.5"/><rect x="36" y="11.8" width="2.4" height="1.6"/>'),
    ("flattop", "Carrier", "Sea", SIDE, '<polygon points="2,13 46,12 44,19 5,19"/><rect x="0" y="11" width="48" height="2"/><rect x="30" y="5" width="5" height="6"/><rect x="32" y="1.5" width="1" height="3.5"/>'),
    ("sub", "Submarine", "Sea", SIDE, f'<path d="M3 15Q3 12 10 12H40Q46 12 46 15Q46 18 40 18H10Q3 18 3 15Z"/><polygon points="18,12 19,7 26,7 27,12"/><rect x="3" y="11" width="1.8" height="8"/><path d="M0 13.4H48" stroke="{BLUE}" stroke-width=".6"/>'),
    ("patrolboat", "Patrol boat", "Sea", SIDE, '<polygon points="5,15 44,13 41,19 7,19"/><polygon points="19,15 21,10 31,10 33,14"/><rect x="25" y="5" width="1" height="5"/>'),
    ("coastguard", "Coast guard ship", "Sea", SIDE, f'<polygon points="2,14 46,12.5 43,19 5,19"/><polygon points="12,14 12,9 28,9 30,13.6"/><rect x="21" y="3" width="1.2" height="6"/><polygon points="34,12.8 37,12.7 33,19 30,19" fill="{W}"/><polygon points="38.5,12.6 40,12.6 36,19 34.6,19" fill="{W}"/>'),
    ("cargo", "Cargo ship", "Sea", SIDE, '<polygon points="1,13 47,13 44,19 4,19"/><rect x="2" y="5" width="5" height="8"/><rect x="9" y="9" width="8" height="4"/><rect x="18" y="8" width="8" height="5"/><rect x="27" y="9" width="8" height="4"/><rect x="36" y="10" width="6" height="3"/>'),
    ("tanker", "Oil tanker", "Sea", SIDE, '<polygon points="1,14 47,14 45,19 3,19"/><rect x="3" y="7" width="6" height="7"/><rect x="5" y="4" width="1.2" height="3"/><path d="M12 13H44" stroke-width="1.4"/>'),
    ("fishing", "Fishing boat", "Sea", SIDE, '<polygon points="10,15 40,14 37,19 13,19"/><rect x="14" y="10" width="7" height="5"/><path d="M28 14V3M28 4L40 12" stroke-width="1"/>'),
    # places
    ("factory", "Factory", "Places", TOP, '<polygon points="2,22 2,12 7,15 7,12 12,15 12,12 17,15 17,5 20,5 20,22"/>'),
    ("powerplant", "Power plant", "Places", TOP, f'<path d="M3 22Q6.5 14 4.5 6H12Q10 14 13.5 22Z"/><path d="M13 22Q15.5 16 14.5 10H20Q19 16 21.5 22Z"/><circle cx="8" cy="3.5" r="2" fill="{GREY}"/><circle cx="11" cy="2.5" r="1.6" fill="{GREY}"/>'),
    ("oilrig", "Oil rig", "Places", TOP, f'<rect x="3" y="12" width="18" height="2"/><rect x="5" y="14" width="1.6" height="8"/><rect x="17.4" y="14" width="1.6" height="8"/><path d="M10 12L14 2L18 12M11.5 8H16.5" stroke-width="1.2" fill="none"/><path d="M1 20H23" stroke="{BLUE}" stroke-width="1.2"/>'),
    ("crane", "Port crane", "Places", TOP, '<rect x="5" y="8" width="1.6" height="14"/><rect x="13" y="8" width="1.6" height="14"/><rect x="2" y="6" width="21" height="2.2"/><path d="M19 8V14" stroke-width=".8"/><rect x="17.5" y="14" width="3" height="2"/>'),
    ("bridge", "Bridge", "Places", TOP, '<rect x="1" y="11" width="22" height="2"/><path d="M3 22Q12 4 21 22" stroke-width="1.8" fill="none"/>'),
    ("city", "City", "Places", TOP, '<rect x="2" y="12" width="4" height="10"/><rect x="7" y="6" width="4" height="16"/><rect x="12" y="9" width="4" height="13"/><rect x="17" y="3" width="5" height="19"/>'),
    ("hospital", "Hospital", "Places", TOP, f'<rect x="3" y="7" width="18" height="15"/><rect x="10.5" y="9.5" width="3" height="9" fill="{W}"/><rect x="7.5" y="12.5" width="9" height="3" fill="{W}"/>'),
    ("house", "House", "Places", TOP, f'<polygon points="12,3 22.5,11.5 19.5,11.5 19.5,22 4.5,22 4.5,11.5 1.5,11.5"/><rect x="10" y="15" width="4" height="7" fill="{W}"/>'),
    ("tent", "Tent", "Places", TOP, f'<polygon points="12,3 23,22 1,22"/><polygon points="12,11 15.5,22 8.5,22" fill="{W}"/>'),
    ("flag", "Flag", "Places", TOP, '<rect x="4" y="2" width="1.8" height="21"/><path d="M5.8 3h14.5l-3.2 4.6 3.2 4.6H5.8z"/>'),
    ("checkpoint", "Checkpoint", "Places", TOP, f'<rect x="3" y="7" width="2.6" height="15"/><rect x="1.5" y="21" width="5.6" height="2"/><rect x="5.6" y="8.5" width="17" height="3.4"/>'
     f'<rect x="9" y="8.5" width="3" height="3.4" fill="{W}"/><rect x="15" y="8.5" width="3" height="3.4" fill="{W}"/>'),
    ("port", "Port", "Places", TOP, '<circle cx="12" cy="4.6" r="2.4" fill="none" stroke-width="1.8"/><rect x="11" y="7" width="2" height="14.5"/><rect x="7" y="9.5" width="10" height="2"/>'
     '<path d="M4 13.5q.5 8.5 8 8.5t8-8.5" fill="none" stroke-width="2"/>'),
    ("airport", "Airport", "Places", TOP, '<rect x="2" y="16" width="20" height="3" rx="1"/><path d="M8 8l6 2 4-2 1 .8-3 2.6 3 1v1l-4-.6-2 2.2h-1l.6-2.6-4-1-1.6.8-.8-.4 1.6-1.6z"/>'),
)
PX_SIL = {k: (n, g, w, d) for k, n, g, w, d in PX_SILS}


def sil_markup(key, fill):
    """A silhouette's drawing, centred on 0 and 24 units tall, its ink in fill (currentColor follows it). (markup, width)"""
    n, _g, w, d = PX_SIL[key]
    # the ink is the group's fill and stroke (stroke-width 0: only the lines that set a width draw it), so one colour change
    # recolours the whole silhouette; white details and fixed colours keep theirs
    return (f'<g data-silink="1" fill="{fill}" stroke="{fill}" stroke-width="0" transform="translate({-w / 2:g} -12)">{d}</g>', w)


def sil_catalog():
    """What the picker lists: [{id, name, group, svg}] (svg: the silhouette on its own, for its tile)."""
    return [{"id": f"sil-{k}", "name": n, "group": g,
             "svg": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} 24" fill="#16191D" stroke="#16191D" stroke-width="0">{d}</svg>'} for k, n, g, w, d in PX_SILS]


# ---------------------------------------------------------------- NATO symbols from the browser, checked
MS_TAGS = {"svg", "g", "path", "circle", "ellipse", "rect", "line", "polyline", "polygon", "text", "tspan"}
MS_ATTRS = {"d", "points", "x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "width", "height", "viewBox", "transform", "fill", "stroke",
            "stroke-width", "stroke-dasharray", "stroke-linecap", "stroke-linejoin", "stroke-miterlimit", "fill-opacity", "stroke-opacity", "opacity",
            "font-size", "font-family", "font-weight", "text-anchor", "dx", "dy", "fill-rule"}
MS_VALUE_BAD = re.compile(r"url\s*\(|javascript:|expression|[<>]|&#", re.I)
MS_MAX = 60_000
MS_SIDC = re.compile(r"[A-Z0-9\-]{10,30}")


def ms_clean(markup):
    """(drawing, width, height): milsymbol's SVG with only drawing elements and attributes kept, its own <svg> root
    dropped for its viewBox. ValueError for anything else (a link, a style, a script, an event, an entity)."""
    s = str(markup or "")
    if not s or len(s) > MS_MAX:
        raise ValueError("That symbol could not be read.")
    if re.search(r"<!|<\?|&(?!amp;|lt;|gt;|quot;|apos;)", s):
        raise ValueError("That symbol could not be read.")
    try:
        root = ET.fromstring(s)
    except ET.ParseError:
        raise ValueError("That symbol could not be read.")

    def tag(e):
        return e.tag.split("}")[-1]

    if tag(root) != "svg":
        raise ValueError("That symbol could not be read.")
    vb = root.get("viewBox") or f"0 0 {root.get('width') or 100} {root.get('height') or 100}"
    try:
        x0, y0, vw, vh = [float(v) for v in re.split(r"[\s,]+", vb.strip())]
    except ValueError:
        raise ValueError("That symbol could not be read.")

    def out(e):
        t = tag(e)
        if t not in MS_TAGS or t == "svg":
            raise ValueError("That symbol holds something other than a drawing.")
        attrs = []
        for k, v in e.attrib.items():
            k = k.split("}")[-1]
            if k not in MS_ATTRS:
                continue
            if MS_VALUE_BAD.search(v):
                raise ValueError("That symbol holds something other than a drawing.")
            attrs.append(f' {k}="{html.escape(v, quote=True)}"')
        inner = html.escape(e.text or "", quote=False) + "".join(out(c) + html.escape(c.tail or "", quote=False) for c in e)
        return f"<{t}{''.join(attrs)}>{inner}</{t}>"

    body = "".join(out(c) for c in root)
    if not body:
        raise ValueError("That symbol is empty.")
    return body, (x0, y0, vw, vh)


def ms_markup(markup):
    """A checked NATO symbol, centred on 0 and 24 units tall. (markup, width)"""
    body, (x0, y0, vw, vh) = ms_clean(markup)
    w = 24 * vw / vh if vh else 24
    return (f'<svg x="{-w / 2:.2f}" y="-12" width="{w:.2f}" height="24" viewBox="{x0:g} {y0:g} {vw:g} {vh:g}" overflow="visible">{body}</svg>', w)
