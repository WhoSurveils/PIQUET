"""Feed records: each feed claim's stored row, looked up from the feed's own store and checked by PIQB."""
import os, sqlite3, sys, unittest
from datetime import datetime
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from piquet import feedrec  # noqa: E402
from piquet.prosetrace import entail  # noqa: E402
from piqb import engine  # noqa: E402

DMDC_URL = "https://dwp.dmdc.osd.mil/dwp/app/dod-data-reports/workforce-reports"
DEP_OFF = {"dmdc_asof": "2026-09-01", "un_asof": "2026-08-31",
           "dmdc": [{"where": "Germany", "count": 37479, "detail": "Army 21,000, Air Force 12,000", "guard": 900, "civ": 11000, "asof": "2026-09-01"}],
           "un": [{"where": "Cyprus", "mission": "UNFICYP", "count": 784, "detail": "Troops 682, Individual Police 60"}]}


def bal():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE bal_deal(id TEXT, recipient TEXT, recipient_name TEXT, supplier TEXT, supplier_name TEXT)")
    c.execute("CREATE TABLE bal_deliv(deal TEXT, year INT, n INT, tiv REAL, unsure INT)")
    c.execute("CREATE TABLE bal_fig(country TEXT, year INT, measure TEXT, value REAL, src TEXT)")
    c.executemany("INSERT INTO bal_deal VALUES(?,?,?,?,?)", [("a", "Ukraine", "Ukraine", "United States", "United States"),
                                                            ("b", "Ukraine", "Ukraine", "United States", "United States"),
                                                            ("c", "Lebanon", "Lebanon", "United States", "United States"),
                                                            ("h", "Hezbollah (Lebanon)", "Hezbollah (Lebanon)", "Iran", "Iran")])
    c.executemany("INSERT INTO bal_deliv VALUES(?,?,?,?,?)", [("a", 2022, 1, 4000, 0), ("b", 2024, 1, 2095, 0), ("b", 2019, 1, 50, 0),
                                                             ("c", 2023, 1, 81, 0), ("h", 2023, 1, 0.8, 0)])
    c.executemany("INSERT INTO bal_fig VALUES(?,?,?,?,?)", [("United States", 2025, "usd_const", 929162.9, "SIPRI"),
                                                           ("United States", 2025, "usd_cur", 954387.0, "SIPRI"),
                                                           ("United States", 2025, "gdp_share", 3.1173, "SIPRI")])
    return c


def aid():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE aid_kiel(donor TEXT, kind TEXT, committed REAL, allocated REAL, donor_name TEXT)")
    c.executemany("INSERT INTO aid_kiel VALUES(?,?,?,?,?)", [("EU (Commission and Council)", "financial", 144753.5, 99849.0, "EU (Commission and Council)"),
                                                            ("EU (Commission and Council)", "military", 72246.5, 13851.0, "EU (Commission and Council)"),
                                                            ("Germany", "military", 61800.0, 35100.0, "Germany")])
    return c


def unsc():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE unsc_meet(rec TEXT, day TEXT, topic TEXT)")
    c.executemany("INSERT INTO unsc_meet VALUES(?,?,?)", [("S/PV.1", "2026-09-21", "Peace and security in Africa"),
                                                         ("S/PV.2", "2026-09-23", "The situation in the Middle East"),
                                                         ("S/PV.3", "2026-09-28", "Non-proliferation"),
                                                         ("S/PV.4", "2026-11-30", "The situation in the Middle East, including the Palestinian question")])
    return c


class Records(unittest.TestCase):
    def setUp(self):
        self.b, self.a, self.u = bal(), aid(), unsc()
        self.p = [mock.patch.object(feedrec, "kv_get", lambda k, d=None: DEP_OFF if k == "dep_off" else d),
                  mock.patch("piquet.balance.bal_db", lambda: self.b), mock.patch("piquet.balance.aid_db", lambda: self.a),
                  mock.patch("piquet.signals.unsc_db", lambda: self.u)]
        for p in self.p:
            p.start()

    def tearDown(self):
        for p in self.p:
            p.stop()

    def check(self, figure, value, url, source="feed"):
        rec = feedrec.feed_record({"figure": figure, "value": value, "url": url, "source": source})
        self.assertTrue(rec, figure)
        return entail(figure, value, rec)["verdict"]

    def test_dmdc_row_by_country(self):
        self.assertEqual(self.check("U.S. assigned (permanent), Germany", "37,479", DMDC_URL), "entailed")
        c = {"id": "p1-s1", "page": 1, "figure": "U.S. assigned (permanent), Germany", "value": "37,497", "source": "DMDC, 2026-09-01", "url": DMDC_URL}
        feedrec.attach_records([c])
        r = [x for x in engine.claim_rows({"claims": [c], "verifications": []}, None, None) if not x["id"].endswith("-S")][0]
        self.assertEqual(r["verdict"], "FALSE")     # within 0.5%, but not the record's number
        self.assertEqual(feedrec.feed_record({"figure": "U.S. assigned (permanent), Mars", "value": "1", "url": DMDC_URL}), "")

    def test_piquet_sums_get_no_record(self):
        self.assertEqual(feedrec.feed_record({"figure": "U.S. assigned (permanent), Germany", "value": "1", "url": DMDC_URL,
                                              "source": "Piquet's sum of the counted rows below"}), "")

    def test_un_mission(self):
        u = "https://peacekeeping.un.org/en/troop-and-police-contributors"
        self.assertEqual(self.check("United Nations troops in Cyprus (UNFICYP)", "784", u), "entailed")

    def test_arms_sum_in_years_and_nested_name(self):
        u = "https://armstransfers.sipri.org/"
        self.assertEqual(self.check("Arms to Ukraine, state, party from United States, 2021 to 2025", "6,095 TIV m", u), "entailed")
        self.assertEqual(self.check("Arms to Lebanon, state, not a party from United States, 2021 to 2025", "81 TIV m", u), "entailed")
        self.assertEqual(self.check("Arms to Hezbollah (SIPRI: Hezbollah (Lebanon)), non-state armed group, party from Iran, 2021 to 2025", "0.8 TIV m", u), "entailed")

    def test_milex_and_gdp_share(self):
        u = "https://www.sipri.org/databases/milex"
        self.assertEqual(self.check("United States: military spending, 2025", "$929.2 bn", u), "entailed")
        self.assertEqual(self.check("United States: military spending, share of GDP, 2025", "3.1%", u), "entailed")

    def test_kiel_donor_alias_and_total(self):
        u = "https://www.ifw-kiel.de/topics/war-against-ukraine/ukraine-support-tracker/"
        self.assertEqual(self.check("Aid to Ukraine from EU institutions", "$113.7 bn allocated of $217 bn committed", u), "entailed")
        self.assertEqual(self.check("Aid to Ukraine, all donors", "$148.8 bn allocated of $278.8 bn committed", u), "entailed")

    def test_unsc_day_and_week(self):
        u = "https://research.un.org/en/docs/sc/quick/meetings/2026"
        self.assertEqual(self.check("Mon 30", "The situation in the Middle East, including the Palestinian question", u), "entailed")
        self.assertEqual(self.check("Meetings, week of 21 Sep 2026", "2", u), "entailed")
        self.assertEqual(self.check("Meetings, week of 21 Sep 2026", "3", u), "conflict")

    def test_engine_checks_arms_lead_only(self):
        u = "https://armstransfers.sipri.org/"
        c = {"id": "p1-s1", "page": 1, "figure": "Arms to Ukraine, state, party from United States, 2021 to 2025",
             "value": "6,095 TIV m; all since the war began in 2022, 2022 to 2025, GMLRS (guided rocket)", "source": "SIPRI Arms Transfers Database", "url": u}
        feedrec.attach_records([c])
        rows = engine.claim_rows({"claims": [c], "verifications": []}, None, None)
        r = [x for x in rows if not x["id"].endswith("-S")][0]
        self.assertEqual(r["verdict"], "VERIFIED")
        self.assertIn("notes after it not checked", r["evidence"])
        self.assertFalse(r.get("cite_only"))


class Exact(unittest.TestCase):
    def test_exact_means_equal_at_printed_places(self):
        from piquet.prosetrace import exact_to_print
        self.assertTrue(exact_to_print(929.1629e9, 929.2e9, "$929.2 bn"))
        self.assertFalse(exact_to_print(37479, 37497, "37,497"))
        self.assertFalse(exact_to_print(4512, 4500, "4,500"))

    def test_near_number_on_a_page_is_not_exact(self):
        r = entail("sailors deployed", "4,500 sailors", "The navy said 4,512 sailors are deployed to the region.")
        self.assertEqual(r["verdict"], "entailed")
        self.assertFalse(r.get("exact"))


class UnscWeeks(unittest.TestCase):
    def test_weeks_across_the_clock_change_are_seven_days(self):
        from piquet import encpages
        c = unsc()
        with mock.patch.object(encpages, "db", lambda: c):
            weeks = encpages.th_unsc_weeks(datetime(2026, 12, 7, tzinfo=encpages.TZ).timestamp())
        got = {f"{d:%-d %b}": n for d, n in weeks}
        self.assertEqual(got["21 Sep"], 2)       # the 28 Sep meeting belongs to the next week only
        self.assertEqual(got["28 Sep"], 1)
        self.assertEqual(got["30 Nov"], 1)


class FiguresAsOf(unittest.TestCase):
    def test_the_notice_names_the_saved_date_and_each_sources_own(self):
        from piquet import encscopes as S
        fa = {"at": "2026-12-07", "src": [("DMDC", "2026-09-01"), ("UN Peacekeeping", "2026-08-31"), ("NATO", "2026-06")]}
        self.assertEqual(S.sc_figs_asof_line(fa), "Figures included as of 7 Dec 2026. Published: DMDC 1 Sep 2026, UN Peacekeeping 31 Aug 2026, NATO Jun 2026.")
        self.assertEqual(S.sc_figs_asof_line({}), "")
        with mock.patch.object(S, "kv_get", lambda k, d=None: {"dmdc_at": 1796837170.3, "un_at": 1796696129.7, "dmdc_asof": "2026-09-01", "un_asof": "2026-08-31"}):
            got = S.sc_figs_asof()
        self.assertEqual(got["src"], [("DMDC", "2026-09-01"), ("UN Peacekeeping", "2026-08-31")])
        self.assertTrue(got["at"].startswith("2026-12-"))

    def test_a_month_takes_the_un_posts_as_last_saved_and_keeps_the_rest(self):
        from piquet import encscopes as S
        week = [{"force": "United Nations", "troops": 784, "post_srcs": [{"figure": "United Nations troops in Cyprus (UNFICYP)", "count": 784}]},
                {"force": "United Kingdom", "troops": 2000}]
        now = {"others": [{"force": "United Nations", "troops": 791, "post_srcs": [{"figure": "United Nations troops in Cyprus (UNFICYP)", "count": 791}]},
                          {"force": "United Kingdom", "troops": 2100}]}
        with mock.patch.object(S, "com_forces", lambda cid: now):
            out = S.sc_un_current("eucom", week)
        self.assertEqual([x["troops"] for x in out], [791, 2000])     # the week's other forces stay the week's
        with mock.patch.object(S, "com_forces", lambda cid: now):
            self.assertEqual(S.sc_un_current("eucom", week[1:]), week[1:])  # no UN post that week: none added


class StopAfterMonths(Exception):
    pass


def stop_after_months(label, *a):
    if label == "Commands and groups":
        raise StopAfterMonths()


class RebuildMonths(unittest.TestCase):
    def test_rebuild_builds_the_commands_and_groups_months_too(self):
        from piquet import encpages as E
        got = []
        with mock.patch("piquet.encounters.ec_cycle", lambda **k: None), \
             mock.patch.object(E, "load_theaters", lambda: [{"id": "t1"}]), \
             mock.patch.object(E, "enc_list", lambda tid: [{"kind": "month", "id": "month-2026-11"}]), \
             mock.patch.object(E, "enc_week", lambda: ("2026-W49", 0, 0)), \
             mock.patch.object(E, "enc_build", lambda *a, **k: {"made": 0}), \
             mock.patch.object(E, "enc_build_month", lambda ym, tids, why="": got.append((ym, list(tids))) or {"made": 1}), \
             mock.patch("piquet.encscopes.sc_owners", lambda: [("c:eucom", 1), ("g:nato", 2)]), \
             mock.patch.object(E, "job_part", stop_after_months):
            with self.assertRaises(StopAfterMonths):   # nothing after the months runs: no data touched
                E.dp_rebuild_all()
        self.assertIn(("2026-11", ["t1", "c:eucom", "g:nato"]), got)


if __name__ == "__main__":
    unittest.main()
