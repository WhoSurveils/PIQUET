"""Stack Watch (piquet/stack.py): version order, matching, imports, levels and the findings' lifecycle.
Runs on test_piquet's copy of the program, so nothing here touches this copy's data or the network."""
import json, os, socket, subprocess, sys, threading, time, unittest
from unittest import mock

from test_piquet import intel
import test_prose
from piquet import stack as S


def setUpModule():
    # test_piquet's teardown removes the shared copy; put back its folder and database (as test_prose does).
    test_prose.setUpModule()


def tearDownModule():
    test_prose.tearDownModule()


def osv(rid, eco, name, events, aliases=(), score=None, versions=()):
    return {"id": rid, "aliases": list(aliases), "upstream": [], "summary": f"{name} flaw", "details": "", "published": "2026-01-01",
            "modified": "2026-01-02", "score": score, "withdrawn": "", "refs": ["https://example.org/a"],
            "affected": [{"eco": eco, "name": name, "versions": list(versions), "ranges": [["ECOSYSTEM", events]]}]}


class Versions(unittest.TestCase):
    def test_dpkg(self):
        c = S.dpkg_cmp
        self.assertEqual(c("3.0.13-1~deb12u1", "3.0.13-1"), -1)
        self.assertEqual(c("1:1.0", "2.0"), 1)
        self.assertEqual(c("2.36-9+deb12u4", "2.36-9+deb12u10"), -1)
        self.assertEqual(c("1.2.3", "1.2.3"), 0)
        self.assertEqual(c("1.0~rc1", "1.0"), -1)

    def test_generic(self):
        c = S.gen_cmp
        self.assertEqual(c("10.9.1", "10.10.0"), -1)
        self.assertEqual(c("2.0.0-rc1", "2.0.0"), -1)
        self.assertEqual(c("1.2.3-r10", "1.2.3-r4"), 1)
        self.assertEqual(c("7.2.2-72806", "7.2.1-69057"), 1)
        self.assertEqual(S.norm_ver("latest"), None)
        self.assertEqual(S.norm_ver("v1.4"), "1.4")


class Matching(unittest.TestCase):
    def test_osv_range(self):
        r = osv("PYSEC-1", "PyPI", "jinja2", [{"introduced": "0"}, {"fixed": "3.1.4"}])
        self.assertEqual(S.osv_affects(r, "PyPI", "Jinja2", "3.1.2"), ("exact", "3.1.4"))
        self.assertEqual(S.osv_affects(r, "PyPI", "jinja2", "3.1.4")[0], None)
        self.assertEqual(S.osv_affects(r, "PyPI", "jinja2", None), ("likely", "3.1.4"))
        self.assertEqual(S.osv_affects(r, "npm", "jinja2", "1.0")[0], None)

    def test_osv_distro_release(self):
        r = osv("DEBIAN-CVE-2026-1", "Debian:12", "openssl", [{"introduced": "0"}, {"fixed": "3.0.15-1~deb12u1"}])
        self.assertEqual(S.osv_affects(r, "Debian:12", "openssl", "3.0.13-1~deb12u1"), ("exact", "3.0.15-1~deb12u1"))
        self.assertEqual(S.osv_affects(r, "Debian:11", "openssl", "3.0.13-1")[0], None)
        self.assertEqual(S.osv_affects(r, "Debian", "openssl", "3.0.13-1")[0], "likely")
        self.assertEqual(S.cve_of({"id": "DEBIAN-CVE-2026-12345"}), "CVE-2026-12345")

    def test_nvd(self):
        rec = {"cpes": [["cpe:2.3:a:jellyfin:jellyfin:*:*:*:*:*:*:*:*", None, None, None, "10.9.2"],
                        ["cpe:2.3:o:synology:diskstation_manager:7.2.1:*:*:*:*:*:*:*", None, None, None, None]]}
        self.assertEqual(S.nvd_affects(rec, "jellyfin:jellyfin", "10.9.1"), ("exact", "10.9.2"))
        self.assertEqual(S.nvd_affects(rec, "jellyfin:jellyfin", "10.9.2")[0], None)
        self.assertEqual(S.nvd_affects(rec, "synology:diskstation_manager", "7.2.1")[0], "exact")
        self.assertEqual(S.nvd_affects(rec, "synology:diskstation_manager", "7.2.2")[0], None)
        self.assertEqual(S.nvd_affects(rec, "plex:media_server", "1")[0], None)

    def test_cvss(self):
        self.assertEqual(S.cvss3_score("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"), 9.8)
        self.assertEqual(S.cvss3_score("CVSS:3.1/AV:N/AC:L/PR:N/UI:R/S:C/C:L/I:L/A:N"), 6.1)

    def test_levels(self):
        self.assertEqual(S.level_for("exact", True, True, 9.8, .9), "FLASH")
        self.assertEqual(S.level_for("exact", True, False, None, None), "IMMEDIATE")
        self.assertEqual(S.level_for("likely", False, True, 9.1, None), "IMMEDIATE")
        self.assertEqual(S.level_for("exact", False, False, 7.5, None), "PRIORITY")
        self.assertEqual(S.level_for("component", True, False, None, None), "PRIORITY")
        self.assertEqual(S.level_for("component", False, True, 9.8, .01), "ROUTINE")
        self.assertEqual(S.level_for("exact", False, False, 4.0, .01), "ROUTINE")


class Imports(unittest.TestCase):
    def test_compose(self):
        r = S.sw_import_read("docker-compose.yml", "services:\n  jellyfin:\n    image: jellyfin/jellyfin:10.9.1\n    ports: ['8096:8096']\n  proxy:\n    image: traefik:v3.1\nvolumes:\n  x:\n")
        self.assertEqual(r["kind"], "compose")
        self.assertEqual([(i["name"], i["version"], i["cpe"]) for i in r["items"]], [("Jellyfin", "10.9.1", "jellyfin:jellyfin"), ("Traefik", "v3.1", "traefik:traefik")])

    def test_dpkg_list(self):
        t = "Desired=Unknown\n||/ Name Version Arch Desc\nii  openssl  3.0.13-1~deb12u1 arm64  Secure Sockets\nii  libc6:arm64 2.36-9+deb12u4 arm64 GNU C\n"
        r = S.sw_import_read("pkgs.txt", t, "debian", "12")
        self.assertEqual(r["eco"], "Debian:12")
        self.assertEqual([(p["n"], p["v"]) for p in r["parts"]], [("openssl", "3.0.13-1~deb12u1"), ("libc6", "2.36-9+deb12u4")])

    def test_dpkg_query_source_names(self):
        r = S.parse_pkglist("libssl3\t3.0.13-1~deb12u1\topenssl\t3.0.13-1~deb12u1\n", "Debian:12")
        self.assertEqual(r, [{"n": "openssl", "v": "3.0.13-1~deb12u1", "eco": "Debian:12"}])

    def test_sbom_and_lockfiles(self):
        cdx = {"bomFormat": "CycloneDX", "metadata": {"component": {"name": "app", "version": "1.0"}},
               "components": [{"name": "requests", "version": "2.31.0", "purl": "pkg:pypi/requests@2.31.0"},
                              {"name": "musl", "purl": "pkg:apk/alpine/musl@1.2.4-r2?distro=alpine-3.19.1"}]}
        r = S.sw_import_read("bom.json", json.dumps(cdx))
        self.assertEqual([(p["n"], p["v"], p["eco"]) for p in r["parts"]], [("requests", "2.31.0", "PyPI"), ("musl", "1.2.4-r2", "Alpine:v3.19")])
        self.assertEqual(S.sw_import_read("requirements.txt", "Django==4.2.1\nrequests[socks]==2.31.0 ; python_version>'3'\n")["parts"][1]["n"], "requests")
        self.assertEqual(S.parse_lockfile("go.sum", "golang.org/x/net v0.17.0 h1:x\ngolang.org/x/net v0.17.0/go.mod h1:y\n"),
                         [{"n": "golang.org/x/net", "v": "0.17.0", "eco": "Go"}])
        with self.assertRaises(ValueError):
            S.sw_import_read("x.bin", "\x00garbage")
        self.assertEqual(S.distro_eco("ubuntu", "22.04"), "Ubuntu:22.04:LTS")


class Lifecycle(unittest.TestCase):
    def setUp(self):
        c = S.sw_db()
        for t in ("sw_items", "sw_findings", "sw_vulns", "sw_vidx", "sw_epss"):
            c.execute(f"DELETE FROM {t}")
        c.commit()
        c.close()
        intel.kv_set("stack_hosts", [])
        intel.kv_set("stack_cfg", {"self": False})
        self.h = S.sw_host_save({"name": "pve1"})
        c = S.sw_db()
        r = osv("GHSA-x", "PyPI", "jinja2", [{"introduced": "0"}, {"fixed": "3.1.4"}], aliases=["CVE-2026-1111"], score=7.5)
        S.vidx_put(c, r["id"], "osv", r["modified"], r, S.osv_keys(r))
        c.commit()
        c.close()
        self.it = S.sw_item_save({"name": "web", "kind": "app", "version": "1.0", "host": self.h["id"], "exposure": "lan"})
        self.it["parts"] = [{"n": "jinja2", "v": "3.1.2", "eco": "PyPI"}]
        S._item_put(self.it)
        self.kev = {}
        self.p = mock.patch.object(S, "kev_index", lambda: self.kev)
        self.p.start()

    def tearDown(self):
        self.p.stop()

    def test_open_close_reopen(self):
        new = S.sw_match()
        self.assertEqual(len(new), 1)
        f = S.sw_findings(state="open")[0]
        self.assertEqual((f["key"], f["match"], f["fixed"], f["level"]), ("CVE-2026-1111", "component", "3.1.4", "ROUTINE"))
        self.assertEqual(S.sw_match(), [])                        # nothing new the second time
        with self.assertRaises(ValueError):
            S.sw_close([f["id"]], "accepted")                     # a reason is needed
        S.sw_close([f["id"]], "accepted", "Only on the LAN")
        self.assertEqual(S.sw_findings(state="open"), [])
        # Added to CISA's exploited list: opened again, and a check is asked for.
        self.kev = {"CVE-2026-1111": {"cve": "CVE-2026-1111", "vendor": "Pallets", "product": "Jinja", "added": "2026-12-10", "due": "2026-12-31"}}
        new = S.sw_match()
        f = S.sw_findings(state="open")[0]
        self.assertEqual(new, [f["id"]])
        self.assertIn("exploited", f["raised"])
        self.assertTrue(f["check"]["need"])
        self.assertEqual(f["level"], "PRIORITY")
        with self.assertRaises(ValueError):
            S.sw_close([f["id"]], "patched", version="3.1.4")     # the checks come first
        S.sw_check(f["id"], "", skip="Rebuilt from scratch")
        S.sw_close([f["id"]], "patched", version="3.1.4")
        it = S.sw_item(self.it["id"])
        self.assertEqual(it["parts"][0]["v"], "3.1.4")            # the part takes the version
        self.assertEqual(S.sw_match(), [])
        self.assertEqual(S.sw_findings(state="open"), [])

    def test_auto_close_and_retire(self):
        S.sw_match()
        self.it = S.sw_item(self.it["id"])
        self.it["parts"][0]["v"] = "3.1.5"
        S._item_put(self.it)
        S.sw_match()
        f = S.sw_findings()[0]
        self.assertEqual((f["state"], f["how"], f["by"]), ("closed", "patched", "Piquet"))
        self.it["parts"][0]["v"] = "3.1.2"
        S._item_put(self.it)
        S.sw_match()
        self.assertEqual(S.sw_findings()[0]["state"], "new")      # downgraded: open again
        S.sw_item_retire(self.it["id"], "Moved to a VM")
        self.assertEqual(S.sw_findings()[0]["how"], "discontinued")
        self.assertEqual(S.sw_items(), [])
        v = S.sw_view("history")
        self.assertEqual(v["retired"][0]["name"], "web")

    def test_views_and_routes(self):
        S.sw_match()
        v = S.sw_view()
        self.assertEqual(v["groups"][0]["part"], "jinja2")
        w = S.sw_widget()
        self.assertEqual(w["counts"]["ROUTINE"], 1)
        self.assertIsNone(S.sw_display())                          # only Routine open: no slide
        intel.kv_set("stack_cfg", {"self": False, "slide": "always"})
        self.assertIsNotNone(S.sw_display())
        for m, p in (("GET", "/api/stack"), ("GET", "/api/stack/widget"), ("POST", "/api/stack/close"), ("POST", "/api/stack/item/save"), ("GET", "/api/display/show")):
            self.assertIsNotNone(intel.route_need(m, p), p)
        self.assertEqual(intel.route_need("POST", "/api/stack/cfg"), ("ab:settings",))

    def test_checkin(self):
        with self.assertRaises(PermissionError):
            S.sw_checkin("nope" * 8, {})
        tok = S.sw_hosts()[0]["token"]
        r = S.sw_checkin(tok, {"os": 'ID=debian\nVERSION_ID="12"\nPRETTY_NAME="Debian GNU/Linux 12 (bookworm)"\n', "fmt": "dpkg",
                               "pkgs": "libssl3\t3.0.13-1~deb12u1\topenssl\t3.0.13-1~deb12u1\n", "containers": "jf\tjellyfin/jellyfin:10.9.1\n"})
        self.assertEqual((r["packages"], r["containers"]), (1, 1))
        items = {i["name"]: i for i in S.sw_items(host=self.h["id"])}
        self.assertEqual(items["Debian GNU/Linux 12 (bookworm)"]["parts"][0]["eco"], "Debian:12")
        self.assertEqual(items["Jellyfin"]["cpe"], "jellyfin:jellyfin")
        self.assertIn(tok, S.sw_script(self.h["id"], "http://pi:8787"))


class Routes(unittest.TestCase):
    """The real server on the real routes, as this computer (an Owner)."""
    def setUp(self):
        srv = intel.ThreadingHTTPServer(("127.0.0.1", 0), intel.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.port = srv.server_address[1]

    def http(self, method, path, body=None, extra=""):
        s = socket.socket()
        s.settimeout(20)
        s.connect(("127.0.0.1", self.port))
        data = json.dumps(body or {}).encode() if method == "POST" else b""
        s.sendall((f"{method} {path} HTTP/1.1\r\nHost: localhost\r\nX-Piquet: 1\r\nContent-Type: application/json\r\n{extra}"
                   f"Content-Length: {len(data)}\r\nConnection: close\r\n\r\n").encode() + data)
        got = b""
        while True:
            x = s.recv(65536)
            if not x:
                break
            got += x
        s.close()
        head, _, rest = got.partition(b"\r\n\r\n")
        try:
            return int(head.split()[1]), json.loads(rest or b"null")
        except ValueError:
            return int(head.split()[1]), rest.decode("utf-8", "replace")

    def test_stack_routes(self):
        intel.kv_set("stack_cfg", {"self": False})
        code, h = self.http("POST", "/api/stack/host/save", {"name": "nas"})
        self.assertEqual(code, 200, h)
        self.assertNotIn("token", h)
        code, it = self.http("POST", "/api/stack/item/save", {"name": "Jellyfin", "version": "10.9.1", "host": h["id"], "cpe": "jellyfin:jellyfin"})
        self.assertEqual(code, 200, it)
        code, v = self.http("GET", "/api/stack?tab=history")
        self.assertEqual(code, 200, v)
        self.assertIn(it["id"], [i["id"] for i in v["items"]])
        self.assertEqual(self.http("POST", "/api/stack/cfg", {"push": {"on": True, "levels": []}})[0], 400)
        self.assertEqual(self.http("GET", "/api/stack/widget")[0], 200)
        code, txt = self.http("GET", f"/api/stack/script?host={h['id']}")
        self.assertEqual(code, 200)
        self.assertIn("X-Piquet-Stack", txt)
        self.assertEqual(self.http("POST", "/api/stack/checkin", {}, "X-Piquet-Stack: " + "x" * 30 + "\r\n")[0], 403)
        self.assertEqual(self.http("POST", "/api/stack/import/preview", {"file": "x.txt", "text": "nothing useful"})[0], 400)

    def test_display_routes(self):
        code, d = self.http("GET", "/api/display/show")
        self.assertEqual(code, 200, d)
        self.assertEqual(d["program"]["rotation"][0]["kind"], "brief")
        code, ds = self.http("GET", "/api/displays")
        self.assertEqual(code, 200, ds)
        self.assertEqual(ds["displays"][0]["id"], "host")
        code, r = self.http("POST", "/api/displays/send", {"devs": ["host"], "item": {"kind": "stack", "title": "Stack Watch"}, "how": "now"})
        self.assertEqual(code, 200, r)
        p = self.http("GET", "/api/display/show")[1]["program"]
        self.assertEqual(p["takeover"]["kind"], "stack")
        code, c = self.http("GET", f"/api/display/item?i={p['takeover']['id']}")
        self.assertEqual((code, c["kind"]), (200, "stack"))
        self.assertGreater(self.http("GET", "/api/display/v")[1]["v"], 0)
        self.assertEqual(self.http("POST", "/api/displays/send", {"devs": ["host"], "item": {"kind": "stack"}, "how": "add"})[0], 200)
        self.assertEqual(len(intel.disp_program("host")["rotation"]), 2)
        self.assertEqual(self.http("POST", "/api/displays/save", {"dev": "host", "rotation": []})[0], 400)
        self.assertEqual(self.http("POST", "/api/displays/save", {"dev": "host", "crawl": {"on": False, "secs": 40}, "secs": 9})[0], 200)
        q = intel.disp_program("host")
        self.assertEqual((q["crawl"]["on"], q["crawl"]["secs"], q["secs"]), (False, 40, 9))
        self.assertEqual(self.http("POST", "/api/displays/clear", {"dev": "host"})[0], 200)
        self.assertIsNone(intel.disp_program("host")["takeover"])
        self.assertEqual(self.http("POST", "/api/displays/send", {"devs": ["nobody"], "item": {"kind": "stack"}})[0], 400)
        self.assertEqual(self.http("GET", "/api/display/item?i=nope")[0], 404)
        intel.kv_set("display_programs", {})


class DisplayPages(unittest.TestCase):
    """The Display's pages: its dashboard, its previews and Send to Display on the pages that send."""
    def read(self, f):
        import os
        return open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "js", f), encoding="utf-8").read()

    def test_pages(self):
        dj, bj = self.read("displays.js"), self.read("briefshow.js")
        for s_ in ("async function dpDash()", "/api/displays/send", "/api/displays/save", "/api/displays/clear", "/api/displays/add", "#briefshow=dev:", "Show now", "Add to rotation"):
            self.assertIn(s_, dj)
        for s_ in ('hv === "dash"', "/api/display/v", "function bsTick(", "dpFill(cur)", "crawl.levels"):
            self.assertIn(s_, bj)
        for f in ("brief.js", "library.js", "graphics.js", "mapstudio.js", "views.js", "report.js", "stack.js"):
            self.assertIn("dpBtn(", self.read(f), f)
        self.assertIn("DP_FRAME", self.read("start.js"))
        self.assertIn("!DP_FRAME", self.read("sleep.js"))


class UpdateSource(unittest.TestCase):
    """Updates from origin or the reader's fork; a copy with commits the source lacks waits for a merge by hand."""
    def tearDown(self):
        intel.kv_set("update_source", None)
        intel.kv_set("update_available", None)

    def test_source(self):
        self.assertEqual(intel.update_ref(), ("origin", "main"))
        for url, branch in (("https://me:tok@github.com/me/p.git", "main"), ("ftp://x/y", "main"), ("https://github.com/me/p.git", "a..b"), ("https://github.com/me/p.git", "-x")):
            with self.assertRaises(ValueError):
                intel.update_source_set({"from": "fork", "url": url, "branch": branch})
        with self.assertRaises(ValueError):
            intel.update_source_set({"from": "elsewhere"})
        with mock.patch.object(sys.modules["piquet.system"], "git", return_value=subprocess.CompletedProcess([], 0, "", "")), \
             mock.patch.object(sys.modules["piquet.system"].os.path, "isdir", return_value=True):
            v = intel.update_source_set({"from": "fork", "url": "https://github.com/me/p.git", "branch": "mine"})
        self.assertEqual((v["from"], v["branch"]), ("fork", "mine"))
        self.assertEqual(intel.update_ref(), ("fork", "mine"))
        self.assertEqual(open(os.path.join(intel.DATA, "update-source")).read().split(), ["fork", "mine"])
        intel.update_source_set({"from": "origin"})
        self.assertEqual(intel.update_ref(), ("origin", "main"))
        sh = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "deploy", "watch-update.sh")).read()
        self.assertIn('merge-base --is-ancestor "$old" "$new"', sh)
        self.assertIn('g fetch -q "$REMOTE" "$BRANCH"', sh)
        self.assertEqual(intel.route_need("POST", "/api/updatesource"), "owner")

    def test_turnover_shows_update(self):
        intel.kv_set("update_available", {"commit": "abc1234", "date": "2026-12-11", "changes": 2, "titles": ["x", "y"], "at": time.time()})
        intel.kv_set("tb_since", {"host": time.time() - 7200})
        self.addCleanup(intel.kv_set, "tb_since", {})
        v = intel.tb_view("host", {"owner": True})
        self.assertEqual(v["update"]["commit"], "abc1234")
        self.assertIn("auto", v["update"])
        self.assertIsNone(intel.tb_view("host", {"owner": False})["update"])


if __name__ == "__main__":
    unittest.main()
