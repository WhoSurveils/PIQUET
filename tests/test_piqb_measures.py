"""PIQB 2.1 measures, planted-error sensitivity, dated matches, carried decisions' expiry and feed records."""
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from piqb import engine, measures, seeded  # noqa: E402

PAGE = ("Defence ministry figures released on Tuesday. The navy said 4,500 sailors are deployed to the region this year, "
        "and the air force added that its squadrons flew routine patrols over the strait. Officials gave no further detail "
        "on the size of the deployment, which has grown over the past months according to the statement released to press. "
        "A spokesman described the posture as defensive and said the arrangement would be reviewed at the end of the season. "
        "Observers said the numbers were in line with earlier published estimates from the ministry's annual review.")
URL = "https://example.org/navy"
OTHER = "https://example.org/weather"


class Fixture(unittest.TestCase):
    def setUp(self):
        self.snap = tempfile.mkdtemp()
        engine.snap_keep(self.snap, URL, PAGE)
        engine.snap_keep(self.snap, OTHER, "Weather for the coast this week. " * 30)

    def claim(self, **k):
        c = {"id": "p1-s1", "page": 1, "figure": "sailors deployed", "value": "4,500 sailors", "source": "Navy", "url": URL,
             "times": {"published": "2026-12-07"}, "el": ["1"]}
        c.update(k)
        return c

    def verdict(self, c, **issue):
        rows = engine.claim_rows(dict({"claims": [c], "verifications": []}, **issue), None, self.snap)
        return [r for r in rows if not r["id"].endswith("-S")][0]


class SeededTest(Fixture):
    def test_true_claim_verified_and_planted_mistakes_caught(self):
        self.assertEqual(self.verdict(self.claim())["verdict"], "VERIFIED")
        res = seeded.sensitivity({"claims": [self.claim(), self.claim(id="p1-s2", figure="weather", value="calm", url=OTHER)], "verifications": []}, self.snap)
        self.assertEqual(res["base"], 1)
        for kind in ("number", "digits", "source"):
            self.assertEqual((res[kind]["tried"], res[kind]["caught"]), (1, 1), kind)

    def test_plant(self):
        c = self.claim()
        self.assertEqual(seeded.plant(c, "number")["value"], "6,166 sailors")
        self.assertEqual(seeded.plant(c, "digits")["value"], "4,050 sailors")
        self.assertEqual(seeded.plant(dict(c, times={"occurred": "2026-11-30"}), "date")["times"]["occurred"], "2021-11-30")
        self.assertIsNone(seeded.plant(dict(c, value="none"), "number"))


class OwnWordingTest(Fixture):
    def test_piquets_own_summary_is_listed_outside_the_weighted_domains(self):
        c = self.claim(figure="2013-12-05: Unsafe or unprofessional intercept, United States and China",
                       value="A Chinese warship nearly collides with the U.S. cruiser Cowpens", source="Piquet's summary of the record (VOA)")
        r = self.verdict(c)
        self.assertEqual((r["domain"], r["verdict"], r["risk"]), ("own", "QUALIFIED", "minor"))
        self.assertNotIn("own", engine.DOMAINS)
        n = self.verdict(self.claim(figure="Encounters this week", value="12", source="Piquet's count of its records"))
        self.assertEqual(n["domain"], "number")       # its own counts stay numbers


class DatedMatchTest(Fixture):
    def test_other_year_in_the_sentence(self):
        span = "The navy said in 2019 that 4,500 sailors were deployed."
        self.assertEqual(engine.other_year(span, {"value": "4,500 sailors", "times": {"occurred": "2026-11-30"}}), "2019")
        self.assertEqual(engine.other_year(span, {"value": "4,500 sailors", "times": {"occurred": "2019-05-01"}}), "")
        self.assertEqual(engine.other_year(span, {"value": "4,500 sailors in 2019", "times": {"occurred": "2026-11-30"}}), "")
        self.assertEqual(engine.other_year("Before 2019. Now 4,500 sailors.", {"value": "4,500 sailors", "times": {"occurred": "2026-11-30"}}), "")
        self.assertEqual(engine.other_year(span, {"value": "4,500 sailors", "times": {}}), "")

    def test_a_one_digit_count_or_a_years_digits_or_a_menu_never_date_a_match(self):
        occ = {"occurred": "2014-04-12"}
        # "1" is everywhere on a page, and the "1" inside "2014" is no count
        self.assertEqual(engine.other_year("DVIDS - 2026 news. Russia Su-27: 1 jet intercepted", {"value": "Russia Su-27: 1", "times": occ}), "")
        # a page's links and menus without full stops are not the number's sentence
        menu = "Home News Video 2026 Archive " + "x " * 60 + "A Russian Su-24 made 12 passes near the USS Donald Cook in April 2014"
        self.assertEqual(engine.other_year(menu, {"value": "12 passes", "times": occ}), "")
        self.assertEqual(engine.other_year("The ship saw 12 passes in 2026, officials said.", {"value": "12 passes", "times": occ}), "2026")


class CarryAndFeedTest(Fixture):
    def test_carried_decision_lapses_after_90_days(self):
        c = self.claim(figure="submarines in port", value="3 submarines")
        built = "2026-12-07T00:00:00+00:00"
        ts = engine._built_ts({"built_utc": built})
        fresh = {"claim_id": "p1-s1", "source": URL, "editor": "ed", "at": ts - 10 * 86400, "snap": "", "carried": "x"}
        old = dict(fresh, at=ts - 120 * 86400)
        self.assertEqual(self.verdict(c, built_utc=built, verifications=[fresh])["verdict"], "VERIFIED")
        self.assertNotEqual(self.verdict(c, built_utc=built, verifications=[old])["verdict"], "VERIFIED")

    def test_feed_record(self):
        url = "https://armstransfers.sipri.org/ArmsTransfer/TransferRegister"
        c = self.claim(url=url, figure="TIV to Ukraine", value="6,095 TIV m", source="SIPRI")
        r = self.verdict(c)
        self.assertEqual((r["verdict"], r.get("cite_only")), ("VERIFIED", True))
        r = self.verdict(dict(c, record="Ukraine, from United States, 2021-2025: TIV to Ukraine 6,095 TIV m"))
        self.assertEqual(r["verdict"], "VERIFIED")
        self.assertFalse(r.get("cite_only"))
        r = self.verdict(dict(c, record="Ukraine, from United States, 2021-2025: TIV to Ukraine 5,212 TIV m"))
        self.assertNotEqual(r["verdict"], "VERIFIED")


class MeasuresTest(unittest.TestCase):
    def row(self, i, verdict, risk="major", **k):
        return dict({"id": f"C{i:04}", "verdict": verdict, "risk": risk, "evidence": ""}, **k)

    def test_accuracy_and_coverage_apart(self):
        rows = [self.row(1, "VERIFIED"), self.row(2, "VERIFIED"), self.row(3, "UNTESTED"),
                self.row(4, "VERIFIED", evidence="verified by ed", engine_verdict="QUALIFIED"), self.row(5, "VERIFIED", cite_only=True)]
        m = measures.measures(rows)
        self.assertEqual(m["accuracy"], 10.0)            # every claim read was verified
        self.assertEqual(m["coverage"], 80.0)            # one of five not read
        self.assertEqual(m["engine_agreement"]["editor_verified"], 1)
        self.assertEqual(m["engine_agreement"]["engine_verified"], 0)
        self.assertEqual(m["citation_only"], 1)

    def test_claim_coverage(self):
        issue = {"claims": [{"page": 2, "el": ["7"]}], "pages": [
            {"no": 1, "sheet": "fm:cover", "texts": [{"t": "1,234", "attrs": {"data-pq": "1"}}]},
            {"no": 2, "sheet": "pg:x", "texts": [{"t": "4,500 sailors", "attrs": {"data-pq": "7"}}, {"t": "Donors gave $301.4 bn", "attrs": {"data-pq": "8"}},
                                                  {"t": "p. 40", "attrs": {}}, {"t": "12", "attrs": {}}, {"t": "7 Dec 2026", "attrs": {}},
                                                  {"t": "NORAD (archived copy of 18 Sep 2024, 810 days)", "attrs": {}}]}]}
        total, inside, out = measures.claim_coverage(issue)
        self.assertEqual((total, inside), (2, 1))
        self.assertEqual(out, [(2, "Donors gave $301.4 bn")])


if __name__ == "__main__":
    unittest.main()
