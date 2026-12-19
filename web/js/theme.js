// Theme: a palette plus dark or light, remembered on this device. Applied before the page draws.
const THEMES = {
  console: { label: "Console",
    dark: { base: "#0D1017", side: "#090C11", panel: "#131822", panel2: "#19202C", line: "#222A39", line2: "#2E384B", text: "#E6E9F0", muted: "#96A1B6", faint: "#64708A", accent: "#6EA8FE" , accent2: "#B08CFF" },
    light: { base: "#F3F5F9", side: "#E9EDF3", panel: "#FFFFFF", panel2: "#F7F9FC", line: "#E0E5EE", line2: "#CBD3E0", text: "#121826", muted: "#4F5B72", faint: "#8590A6", accent: "#2357C6" , accent2: "#7A4FD6" } },
  dispatch: { label: "Dispatch",
    dark: { base: "#15130E", side: "#100E0A", panel: "#1D1A14", panel2: "#25211A", line: "#3A3428", line2: "#4C4434", text: "#E9E0C9", muted: "#AA9E81", faint: "#7B7159", accent: "#D6A54B" , accent2: "#C4553F" },
    light: { base: "#ECE4CF", side: "#E3D9C0", panel: "#F3EDDC", panel2: "#F9F5E8", line: "#CBBF9F", line2: "#AE9F7B", text: "#1C1913", muted: "#5B5242", faint: "#857A61", accent: "#8E1F1B" , accent2: "#2F5D50" } },
  graphite: { label: "Graphite",
    dark: { base: "#17181B", side: "#111214", panel: "#1F2125", panel2: "#272A30", line: "#33363D", line2: "#41454E", text: "#E6E7EA", muted: "#9A9FA9", faint: "#6C717B", accent: "#9DB4D0" , accent2: "#E0A86E" },
    light: { base: "#ECEDEF", side: "#E2E4E7", panel: "#F8F8F9", panel2: "#FFFFFF", line: "#D3D5DA", line2: "#BCC0C7", text: "#1B1D21", muted: "#565B64", faint: "#80858E", accent: "#3B5B85" , accent2: "#9A5B1E" } },
  field: { label: "Field",
    dark: { base: "#1A1D17", side: "#141611", panel: "#22261E", panel2: "#2B3025", line: "#373D30", line2: "#454C3C", text: "#E5E8DF", muted: "#9CA391", faint: "#6F7666", accent: "#B5C97A" , accent2: "#E0B256" },
    light: { base: "#ECEEE6", side: "#E2E5DA", panel: "#F7F8F3", panel2: "#FFFFFF", line: "#D2D6C8", line2: "#BDC2B0", text: "#1E2219", muted: "#575E4C", faint: "#7F8673", accent: "#4F6B1F" , accent2: "#8A5A12" } },
  ocean: { label: "Ocean",
    dark: { base: "#0F1D21", side: "#0A1518", panel: "#15272C", panel2: "#1B3238", line: "#24414A", line2: "#2E505A", text: "#E0EEF0", muted: "#8FB0B7", faint: "#648A92", accent: "#5FD0D8" , accent2: "#F0A070" },
    light: { base: "#E6F0F1", side: "#DAE7E9", panel: "#F5FAFA", panel2: "#FFFFFF", line: "#C7DADD", line2: "#AFC9CD", text: "#102428", muted: "#4B6A70", faint: "#74929A", accent: "#0E7C86" , accent2: "#B4542A" } },
  midnight: { label: "Midnight",
    dark: { base: "#0C0B1A", side: "#080712", panel: "#141329", panel2: "#1B1A36", line: "#29274A", line2: "#37345E", text: "#ECEAFB", muted: "#A7A3CC", faint: "#726E9A", accent: "#8C7BFF", accent2: "#4FD1E8" },
    light: { base: "#F2F1FA", side: "#E7E5F5", panel: "#FFFFFF", panel2: "#F8F7FD", line: "#DEDBF0", line2: "#C8C3E6", text: "#16142E", muted: "#55507A", faint: "#8A85AE", accent: "#5B45E0", accent2: "#0B8AA5" } },
  ember: { label: "Ember",
    dark: { base: "#161010", side: "#100B0B", panel: "#1F1716", panel2: "#28201E", line: "#3A2D2A", line2: "#4C3B37", text: "#F2E7E3", muted: "#BCA49D", faint: "#8A746E", accent: "#FF7A45", accent2: "#F2C14E" },
    light: { base: "#F8F0EC", side: "#F0E4DE", panel: "#FFFBF9", panel2: "#FFFFFF", line: "#EAD8CF", line2: "#D9BFB2", text: "#2A1712", muted: "#6E4F45", faint: "#9C7F75", accent: "#C8481A", accent2: "#A07400" } },
  aurora: { label: "Aurora",
    dark: { base: "#0B1416", side: "#071012", panel: "#11201F", panel2: "#172A29", line: "#21393A", line2: "#2C4A4A", text: "#E4F4F0", muted: "#97BDB5", faint: "#678E86", accent: "#3EE0A8", accent2: "#C792FF" },
    light: { base: "#EEF6F3", side: "#E2EEEA", panel: "#FBFEFD", panel2: "#FFFFFF", line: "#D2E5DF", line2: "#B6D3CA", text: "#0F2421", muted: "#4A6B64", faint: "#7D9A93", accent: "#0F9A6E", accent2: "#8146D0" } },
  arctic: { label: "Arctic",
    dark: { base: "#0E1420", side: "#0A0F18", panel: "#141C2B", panel2: "#1A2436", line: "#25324A", line2: "#31405D", text: "#EAF1FB", muted: "#A0B2CC", faint: "#6E819E", accent: "#7CC4FF", accent2: "#A5F0E0" },
    light: { base: "#F4F8FC", side: "#E9F0F8", panel: "#FFFFFF", panel2: "#F9FBFE", line: "#DCE6F2", line2: "#C3D3E6", text: "#0E1A2B", muted: "#4C607C", faint: "#8395AE", accent: "#1C74D4", accent2: "#0F8F7A" } },
  rose: { label: "Rose",
    dark: { base: "#150F14", side: "#0F0A0E", panel: "#1E161D", panel2: "#271D26", line: "#3A2B38", line2: "#4C3A4A", text: "#F6E9F2", muted: "#C2A3B8", faint: "#8D7186", accent: "#FF6FAE", accent2: "#FFB86B" },
    light: { base: "#FAF1F5", side: "#F3E5EC", panel: "#FFFBFD", panel2: "#FFFFFF", line: "#EDD7E2", line2: "#DDBCCD", text: "#2A1422", muted: "#714E63", faint: "#A07F92", accent: "#C2266E", accent2: "#B05E00" } },
  crimson: { label: "Crimson",
    dark: { base: "#140B0D", side: "#0E0709", panel: "#1D1013", panel2: "#27161A", line: "#3D2127", line2: "#552D35", text: "#F7E8EA", muted: "#C9A3A9", faint: "#93727A", accent: "#FF4D5E", accent2: "#FFB4A2" },
    light: { base: "#FAF0F1", side: "#F3E2E4", panel: "#FFFBFB", panel2: "#FFFFFF", line: "#EDD3D7", line2: "#DDB2B9", text: "#2B0F14", muted: "#74434C", faint: "#A2737B", accent: "#B3122B", accent2: "#8A4B00" } },
  cardinal: { label: "Cardinal",
    dark: { base: "#0D1018", side: "#090B12", panel: "#141824", panel2: "#1B2030", line: "#28304A", line2: "#363F5E", text: "#EEF0F7", muted: "#A6AEC6", faint: "#737C98", accent: "#F2545B", accent2: "#7FB2FF" },
    light: { base: "#F3F5FA", side: "#E8ECF4", panel: "#FFFFFF", panel2: "#F9FAFD", line: "#DCE1EC", line2: "#C2CADB", text: "#121829", muted: "#4E5873", faint: "#8690A8", accent: "#C41E3A", accent2: "#1F4FA8" } },
  scarlet: { label: "Scarlet",
    dark: { base: "#121212", side: "#0B0B0B", panel: "#1A1A1A", panel2: "#232323", line: "#333333", line2: "#444444", text: "#F2F2F2", muted: "#B3B3B3", faint: "#7F7F7F", accent: "#FF3B30", accent2: "#FFD166" },
    light: { base: "#F5F5F5", side: "#EBEBEB", panel: "#FFFFFF", panel2: "#FAFAFA", line: "#DDDDDD", line2: "#C4C4C4", text: "#141414", muted: "#545454", faint: "#8A8A8A", accent: "#D7261E", accent2: "#9A6B00" } },
  oxblood: { label: "Oxblood",
    dark: { base: "#170D0B", side: "#100907", panel: "#21130F", panel2: "#2B1A15", line: "#432A22", line2: "#5A3A2F", text: "#F3E6DF", muted: "#C4A596", faint: "#8F7366", accent: "#E0604A", accent2: "#D9B26F" },
    light: { base: "#F6EEE9", side: "#EEE1D9", panel: "#FFFAF7", panel2: "#FFFFFF", line: "#E6D2C6", line2: "#D3B4A4", text: "#2A140E", muted: "#6F4A3D", faint: "#9E7D70", accent: "#8E2A1E", accent2: "#7A5A12" } },
  contrast: { label: "High contrast",
    dark: { base: "#000000", side: "#000000", panel: "#0B0B0B", panel2: "#151515", line: "#4A4A4A", line2: "#6A6A6A", text: "#FFFFFF", muted: "#D0D0D0", faint: "#A8A8A8", accent: "#FFD400", accent2: "#00E5FF" },
    light: { base: "#FFFFFF", side: "#F2F2F2", panel: "#FFFFFF", panel2: "#F6F6F6", line: "#5A5A5A", line2: "#2A2A2A", text: "#000000", muted: "#222222", faint: "#444444", accent: "#0033CC", accent2: "#8A0060" } },
};
const MODE_COLORS = {
  dark: { priority: "#E2C541", routine: "#6E8BB0", ok: "#3FB27F", cip: "#B190F0", you: "#3FB27F", shadow: "0 10px 30px rgba(0,0,0,.4)" },
  light: { priority: "#A88A00", routine: "#4F6E95", ok: "#1F8A57", cip: "#7048C8", you: "#1F8A57", shadow: "0 10px 30px rgba(20,30,50,.14)" },
};
// CONTRAST-BEGIN
// Meaningful small text (muted and faint) is kept readable on every surface of every theme: at least 4.5:1, or 7:1 when
// the system asks for more contrast. A colour that falls short is moved toward the text colour, keeping its hue.
const hexRgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16));
const rgbHex = c => "#" + c.map(v => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, "0")).join("").toUpperCase();
const relLum = h => { const c = hexRgb(h).map(v => v / 255).map(v => v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4); return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]; };
const contrastOf = (a, b) => { const x = relLum(a), y = relLum(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); };
function themeReadable(pal, min = 4.5) {
  const out = { ...pal }, under = ["base", "panel", "panel2", "side"].map(k => pal[k]).filter(Boolean);
  for (const k of ["muted", "faint"]) {
    const from = hexRgb(pal[k]), to = hexRgb(pal.text);
    let c = pal[k];
    for (let f = 0; f <= 1.0001 && Math.min(...under.map(u => contrastOf(c, u))) < min; f += .04) c = rgbHex(from.map((v, i) => v + (to[i] - v) * f));
    out[k] = c;
  }
  return out;
}
// CONTRAST-END
function themePref() { try { return JSON.parse(localStorage.getItem("piquet-theme") || localStorage.getItem("watch-theme")) || {}; } catch (_) { return {}; } }
function applyTheme(p = themePref()) {
  const mode = p.mode === "dark" || p.mode === "light" ? p.mode : matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
  const name = THEMES[p.name] ? p.name : "console", root = document.documentElement;
  const pal = themeReadable(THEMES[name][mode], matchMedia("(prefers-contrast: more)").matches ? 7 : 4.5);
  root.dataset.theme = name;
  // Dispatch sets type like a teletype and a broadsheet. The faces load once, and Courier stands in offline.
  if (name === "dispatch" && !document.getElementById("dfonts")) {
    const l = document.createElement("link"); l.id = "dfonts"; l.rel = "stylesheet";
    l.href = "https://fonts.googleapis.com/css2?family=Courier+Prime:ital,wght@0,400;0,700;1,400&family=Special+Elite&family=Old+Standard+TT:wght@400;700&display=swap";
    document.head.appendChild(l);
  }
  for (const [k, v] of Object.entries({ ...MODE_COLORS[mode], accent2: pal.accent, ...pal, link: pal.accent, focus: pal.accent })) root.style.setProperty("--" + k, v);
  // Text on the accent (a selected button, a primary one): white or near-black, whichever reads better on it.
  root.style.setProperty("--onaccent", contrastOf("#FFFFFF", pal.accent) >= contrastOf("#0A0D13", pal.accent) ? "#FFFFFF" : "#0A0D13");
  root.style.colorScheme = mode; root.dataset.mode = mode;
  const meta = document.querySelector('meta[name="theme-color"]'); if (meta) meta.content = pal.side;
  const b = document.getElementById("modebtn");
  if (b) { b.innerHTML = mode === "dark" ? ICON.sun : ICON.moon; b.title = b.ariaLabel = mode === "dark" ? "Switch to light" : "Switch to dark"; }
}
function setTheme(p) { try { localStorage.setItem("piquet-theme", JSON.stringify(p)); } catch (_) {} applyTheme(p); }
// Line icons, drawn with the text color.
const I = d => `<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;
const ICON = {
  brief: I("M6 3h9l4 4v14H6zM14 3v5h5M9 12h7M9 16h7"), overview: I("M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z"),
  studio: I("M4 20l1-5L16 4l4 4L9 19zM14 6l4 4M4 20h16"),
  map: I("M9 4 3 6v14l6-2 6 2 6-2V4l-6 2zM9 4v14M15 6v14"),
  book: I("M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3zM5 17a3 3 0 0 1 3-3h11M9 8h6"),
  graphics: I("M4 4h16v16H4zM4 9h16M8 13a2 2 0 1 0 0 .01M13 17a3 3 0 1 0 0-.01"),
  cip: I("M12 21s-7-6.2-7-11.5A7 7 0 0 1 19 9.5C19 14.8 12 21 12 21zM12 12a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z"),
  war: I("M4 20 20 4M14 4h6v6M4 14l6 6M7 17l-3 3"), commands: I("M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 6.5l3 5.5-3 5.5-3-5.5z"), groups: I("M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c3.5 3.5 3.5 14.5 0 18M12 3c-3.5 3.5-3.5 14.5 0 18"), handoffs: I("M4 7h16M4 12h16M4 17h10M17 15l3 2-3 2"),
  mod: I("M5 5h14v14H5zM9 9h6v6H9z"), social: I("M8 12a3 3 0 1 0 0-.01M16 7a3 3 0 1 0 0-.01M16 17a3 3 0 1 0 0-.01M10.6 10.6l2.8-1.8M10.6 13.4l2.8 1.8"),
  radio: I("M4 9h16v11H4zM7 9l10-5M15 14.5a2.5 2.5 0 1 0 0-.01M7 13h4M7 16h4"), wire: I("M3 12h4l3-8 4 16 3-8h4"), sources: I("M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"),
  log: I("M5 4h14v16H5zM8 8h8M8 12h8M8 16h5"), check: I("M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.7 3h10.6a2 2 0 0 0 1.7-3l-5-9V3M7.5 14h9"), dossiers: I("M4 6h16v12H4zM4 7l8 6 8-6"),
  system: I("M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 13a7.5 7.5 0 0 0 0-2l2-1.6-2-3.4-2.4 1a7.6 7.6 0 0 0-1.7-1L15 3.5h-4l-.4 2.5a7.6 7.6 0 0 0-1.7 1l-2.4-1-2 3.4 2 1.6a7.5 7.5 0 0 0 0 2l-2 1.6 2 3.4 2.4-1a7.6 7.6 0 0 0 1.7 1l.4 2.5h4l.4-2.5a7.6 7.6 0 0 0 1.7-1l2.4 1 2-3.4z"),
  settings: I("M4 7h10M18 7h2M4 17h4M12 17h8M14 4v6M8 14v6"), menu: I("M4 7h16M4 12h16M4 17h16"),
  refresh: I("M20 12a8 8 0 1 1-2.3-5.7M20 4v5h-5"), report: I("M12 4v11M7 10l5 5 5-5M5 20h14"),
  power: I("M12 3v9M6.3 6.3a8 8 0 1 0 11.4 0"), sun: I("M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 1v2M12 21v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M1 12h2M21 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4"),
  moon: I("M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"), search: I("M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM21 21l-5-5"), more: I("M5 12h.01M12 12h.01M19 12h.01"),
  update: I("M12 3v12M7 10l5 5 5-5M4 21h16"), close: I("M6 6l12 12M18 6 6 18"), lock: I("M6 11h12v10H6zM8 11V7a4 4 0 0 1 8 0v4"),
  plus: I("M12 5v14M5 12h14"), gauge: I("M4 17a8 8 0 1 1 16 0M12 17l4-6M8 17h.01M16 17h.01"),
  bell: I("M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 20a2 2 0 0 0 4 0"), pin: I("M12 21s-6-5.3-6-10a6 6 0 0 1 12 0c0 4.7-6 10-6 10zM12 13a2 2 0 1 0 0-4 2 2 0 0 0 0 4z"),
  radar: I("M12 12 19 5M12 3a9 9 0 1 0 9 9M12 7a5 5 0 1 0 5 5M12 12h.01"), alert: I("M12 4 2.5 20h19zM12 10v4M12 17h.01"),
  people: I("M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21v-1a6 6 0 0 1 12 0v1M16 3.5a4 4 0 0 1 0 7M22 21v-1a6 6 0 0 0-4-5.6"),
  phone: I("M8 2h8a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H8a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1zM11 18.5h2"),
  tablet: I("M5 3h14a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1zM11 18h2"),
  computer: I("M3 4h18v12H3zM8 20h8M12 16v4"), host: I("M3 7h18v10H3zM8 21h8M12 17v4M8 12l2.5-3 1.5 2 1.5-2L16 12z"),
  hourglass: I("M7 3h10M7 21h10M8 3c0 5 8 5 8 9s-8 4-8 9M16 3c0 5-8 5-8 9s8 4 8 9"), trace: I("M4 18c3 0 3-12 6-12s3 8 5 8 2-4 5-4M4 18h.01M20 10h.01"),
};
applyTheme();
matchMedia("(prefers-color-scheme: light)").addEventListener("change", () => applyTheme());
matchMedia("(prefers-contrast: more)").addEventListener("change", () => applyTheme());

// A phone, not a tablet: html.phone, before the page draws (phone.js and the phone's styles). An iPad says
// Macintosh and has a wide screen, so it is never one; an Android phone says Mobile, an Android tablet does not.
(function () {
  const ua = navigator.userAgent, small = Math.min(screen.width, screen.height) < 600;
  const coarse = window.matchMedia && matchMedia("(pointer: coarse)").matches;
  if (/iPhone|iPod|Windows Phone/.test(ua) || (/Android/.test(ua) && /Mobile/.test(ua)) || (small && coarse)) document.documentElement.classList.add("phone");
})();
