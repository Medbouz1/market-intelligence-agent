"""Collector modules: pure parsers on real excerpts of official documents (tests/fixtures/collect), and on a
synthetic workbook for the Bank of England, whose files are not freely reusable. No network."""
import io
import unittest
import zipfile
from datetime import date, datetime
from pathlib import Path

from market_intelligence.collect import boe, bundesbank, ecb_fx, eurostat, ical, mof_jgb, rss, ust
from market_intelligence.collect.base import Request, last_modified, next_business_day, number_or_none, universe
from market_intelligence.collect.bundle import quotes_value
from market_intelligence.collect.store import decode
from market_intelligence.config import instrument_spec, load_config

FIXTURES = Path(__file__).parent / "fixtures" / "collect"
ASOF = datetime.fromisoformat("2026-12-02T08:00:00+01:00")
BOE_DAYS = ((date(2026, 11, 27), "4.1", "5.1", "5.6"),
            (date(2026, 11, 30), "4.2000000000000002", "5.2345678901234567", "-0.25"))


def body(name):
    return (FIXTURES / name).read_bytes()


def settings(ident):
    section = load_config()["collect"]
    series = {sid: s for sid, s in section["statistics"].items() if s["collector"] == ident}
    return {"history_days": section["history_days"], "series": series, **section["collectors"][ident]}


def _zip(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return out.getvalue()


def boe_archive(days=BOE_DAYS, title="UK nominal spot curve", sheet="4. spot curve"):
    """FICTITIOUS archive in the format of the Bank of England: a workbook inside a ZIP."""
    def cell(ref, value):
        return '<c r="' + ref + '" s="1"><v>' + value + "</v></c>"
    rows = ['<row r="1" spans="1:4"><c r="B1" s="1" t="s"><v>1</v></c></row>', '<row r="2" spans="1:4"/>',
            '<row r="4"><c r="A4" t="s"><v>0</v></c>' + cell("B4", "0.5") + cell("C4", "2") + cell("D4", "10")
            + cell("E4", "30") + "</row>",
            '<row r="5"><c r="A5" t="e"><v>#VALUE!</v></c><c r="B5" s="1"/></row>']
    for n, (day, *figures) in enumerate(days, 6):
        serial = str((day - date(1899, 12, 30)).days)
        rows.append('<row r="' + str(n) + '">' + cell("A" + str(n), serial) + cell("B" + str(n), "3.9")
                    + "".join(cell(col + str(n), f) for col, f in zip("CDE", figures) if f) + "</row>")
    rows.append('<row r="99"><c r="A99" s="2"/></row>')
    workbook = _zip({
        "xl/workbook.xml": '<workbook><sheets><sheet name="info" sheetId="7" r:id="rId1"/><sheet name="' + sheet
                           + '" sheetId="10" r:id="rId5"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": '<Relationships><Relationship Id="rId5" Type="t" '
                                      'Target="worksheets/sheet5.xml"/></Relationships>',
        "xl/sharedStrings.xml": "<sst><si><t>years:</t></si><si><t>" + title + "</t></si></sst>",
        "xl/worksheets/sheet5.xml": "<worksheet><sheetData>" + "".join(rows) + "</sheetData></worksheet>"})
    return _zip({"GLC Nominal daily data current month.xlsx": workbook, "readme.txt": "EXEMPLE FICTIF"})


def rows(parsed, instrument):
    """[(observed_at, value)] of an instrument, oldest first."""
    found = [i.data for i in parsed.items if i.data.get("instrument") == instrument]
    return sorted((o["observed_at"], o["value"]) for o in found)


def latest(parsed, instrument):
    found = [i for i in parsed.items if i.data.get("instrument") == instrument]
    return max(found, key=lambda i: datetime.fromisoformat(i.data["observed_at"]))


class ProofMixin:
    def check_proofs(self, parsed, document, kind=""):
        text = decode(document if isinstance(document, bytes) else body(document), kind)
        self.assertTrue(parsed.items)
        for item in parsed.items:
            self.assertIn(item.data["extract"], text)
            for key in ("value", "actual"):
                if key in item.data:
                    self.assertTrue(quotes_value(item.data[key], item.data["extract"]), item.data)


class UstTest(ProofMixin, unittest.TestCase):
    def setUp(self):
        self.parsed = ust.parse(body("ust_par_yield_2026.xml"), settings("ust_par_yield"), asof=ASOF)

    def test_values_dates_and_proofs(self):
        self.assertEqual(rows(self.parsed, "UST 10Y")[-1], ("2026-12-01T15:30:00-05:00", 5.06))
        self.assertEqual(rows(self.parsed, "UST 2Y")[-1][1], 4.84)
        self.assertEqual(rows(self.parsed, "UST 30Y")[-1][1], 5.41)
        self.assertEqual([r[0][:10] for r in rows(self.parsed, "UST 10Y")],
                         ["2026-11-25", "2026-11-27", "2026-11-30", "2026-12-01"])
        self.check_proofs(self.parsed, "ust_par_yield_2026.xml")

    def test_definition_and_times(self):
        item = latest(self.parsed, "UST 10Y")
        self.assertEqual((item.data["data_type"], item.data["asof_precision"]), ("yield_curve", "convention"))
        self.assertEqual((item.data["published_at"], item.data["published_precision"]),
                         ("2026-12-01T20:44:54+00:00", "exact"))
        self.assertIn("2026-12-01T00:00:00", item.data["extract"])
        self.assertIn("BC_10YEAR", item.data["extract"])

    def test_an_entry_updated_later_keeps_the_documented_hour(self):
        text = body("ust_par_yield_2026.xml").replace(b"2026-12-01T20:44:54Z", b"2026-12-20T08:00:00Z")
        item = latest(ust.parse(text, settings("ust_par_yield"), asof=ASOF), "UST 10Y")
        self.assertEqual(item.known_at.isoformat(), "2026-12-01T18:00:00-05:00")
        self.assertEqual(item.data["published_precision"], "date")

    def test_missing_maturity_is_not_invented(self):
        text = body("ust_par_yield_2026.xml").replace(b"BC_10YEAR", b"BC_11YEAR")
        parsed = ust.parse(text, settings("ust_par_yield"), asof=ASOF)
        self.assertEqual(rows(parsed, "UST 10Y"), [])
        self.assertTrue(rows(parsed, "UST 2Y"))

    def test_unexpected_document(self):
        for text in (b"<html>maintenance</html>", b"<?xml?><feed><entry><x/></entry></feed>"):
            with self.subTest(text), self.assertRaises(ValueError):
                ust.parse(text, settings("ust_par_yield"), asof=ASOF)

    def test_requests_cover_the_history(self):
        years = [r.url[-8:-4] for r in ust.requests(settings("ust_par_yield"), ASOF)]
        self.assertEqual(years, ["2026", "2025"])
        self.assertEqual(len(ust.requests(dict(settings("ust_par_yield"), history_days=30), ASOF)), 1)


class EcbTest(ProofMixin, unittest.TestCase):
    def setUp(self):
        wanted = dict(settings("ecb_fx"), instruments={"EUR/USD": "USD", "EUR/JPY": "JPY", "EUR/CHF": "CHF"})
        self.parsed = ecb_fx.parse(body("ecb_eurofxref_90d.xml"), wanted, asof=ASOF)

    def test_values_dates_and_proofs(self):
        self.assertEqual(rows(self.parsed, "EUR/USD")[-1], ("2026-12-01T14:10:00+01:00", 1.0907))
        self.assertEqual(rows(self.parsed, "EUR/CHF")[-1][1], 0.9193)
        self.assertEqual(len(rows(self.parsed, "EUR/USD")), 3)
        self.check_proofs(self.parsed, "ecb_eurofxref_90d.xml")

    def test_definition_and_times(self):
        item = latest(self.parsed, "EUR/JPY")
        self.assertEqual(item.data["data_type"], "reference_rate")
        self.assertEqual(item.known_at.isoformat(), "2026-12-01T16:00:00+01:00")
        self.assertEqual((item.data["published_at"], item.data["published_precision"]), ("2026-12-01", "date"))
        self.assertIn('time="2026-12-01"', item.data["extract"])

    def test_unexpected_document(self):
        for text in (b"<html/>", b"<gesmes:name>European Central Bank</gesmes:name>"):
            with self.subTest(text), self.assertRaises(ValueError):
                ecb_fx.parse(text, settings("ecb_fx"), asof=ASOF)


class BundesbankTest(ProofMixin, unittest.TestCase):
    def parse(self, name="bundesbank_bund_10y.xml", instrument="Bund 10Y", change=None):
        text = body(name)
        return bundesbank.parse(change(text) if change else text, settings("bundesbank"),
                                request=Request("https://x", key=instrument), asof=ASOF)

    def test_values_dates_and_proofs(self):
        self.assertEqual(rows(self.parse(), "Bund 10Y")[-2:],
                         [("2026-11-30T12:00:00+01:00", 3.26), ("2026-12-01T12:00:00+01:00", 3.28)])
        parsed = self.parse("bundesbank_bund_2y.xml", "Bund 2Y")
        self.assertEqual(rows(parsed, "Bund 2Y")[-1][1], 3.08)
        self.check_proofs(parsed, "bundesbank_bund_2y.xml")

    def test_definition_and_times(self):
        item = latest(self.parse(), "Bund 10Y")
        self.assertEqual((item.data["data_type"], item.data["asof_precision"]), ("bond_yield", "convention"))
        self.assertEqual((item.data["published_at"][:19], item.data["published_precision"]),
                         ("2026-12-01T12:42:05", "exact"))
        self.assertIn("2026-12-01", item.data["extract"])

    def test_days_without_value_are_skipped(self):
        self.assertNotIn("2026-11-29T12:00:00+01:00", [r[0] for r in rows(self.parse(), "Bund 10Y")])

    def test_without_update_time_only_the_day_is_known(self):
        for change in (lambda t: t.replace(b"validFromDate", b"other"),
                       lambda t: t.replace(b'validFromDate="2026', b'validFromDate="x2026')):
            item = latest(self.parse(change=change), "Bund 10Y")
            self.assertEqual((item.data["published_at"], item.data["published_precision"]), ("2026-12-01", "date"))

    def test_another_or_an_empty_series_is_refused(self):
        with self.assertRaisesRegex(ValueError, "série inattendue"):
            self.parse("bundesbank_bund_2y.xml", "Bund 10Y")
        with self.assertRaisesRegex(ValueError, "aucune observation"):
            self.parse(change=lambda t: t.replace(b"generic:ObsValue", b"generic:Other"))

    def test_requests(self):
        urls = {r.key: r.url for r in bundesbank.requests(settings("bundesbank"), ASOF)}
        self.assertEqual(set(urls), {"Bund 2Y", "Bund 10Y", "Bund 30Y"})
        self.assertIn("BBSSY/D.REN.EUR.A610.000000WT0202.A?startPeriod=2025-10-28", urls["Bund 2Y"])


class BoeTest(ProofMixin, unittest.TestCase):
    MODIFIED = {"last-modified": "Tue, 01 Dec 2026 11:44:44 GMT"}

    def parse(self, archive=None, headers=MODIFIED):
        return boe.parse(boe_archive() if archive is None else archive, settings("boe_gilts"), headers=headers)

    def test_values_dates_and_proofs(self):
        parsed = self.parse()
        self.assertEqual(rows(parsed, "Gilt 10Y"), [("2026-11-27T12:00:00+00:00", 5.1),
                                                    ("2026-11-30T12:00:00+00:00", 5.2345678901234567)])
        self.assertEqual(rows(parsed, "Gilt 2Y")[-1][1], 4.2)
        self.assertEqual(rows(parsed, "Gilt 30Y")[-1][1], -0.25)
        self.check_proofs(parsed, boe_archive())

    def test_definition_and_times(self):
        parsed = self.parse()
        item = latest(parsed, "Gilt 10Y")
        self.assertEqual((item.data["data_type"], item.data["asof_precision"]), ("yield_curve", "date"))
        self.assertEqual((item.data["published_at"], item.data["published_precision"]),
                         ("2026-12-01T11:44:44+00:00", "exact"))
        friday = [i for i in parsed.items if i.data["observed_at"].startswith("2026-11-27")][0]
        self.assertEqual((friday.known_at.isoformat(), friday.data["published_precision"]),
                         ("2026-11-30T12:00:00+00:00", "date"))
        self.assertEqual(latest(self.parse(headers={}), "Gilt 10Y").data["published_at"], "2026-12-01")

    def test_the_extract_goes_from_the_date_to_the_value(self):
        extract = latest(self.parse(), "Gilt 10Y").data["extract"]
        self.assertTrue(extract.startswith('<c r="A7"'))
        self.assertTrue(extract.endswith("<v>5.2345678901234567</v></c>"))

    def test_missing_maturity_is_not_invented(self):
        parsed = self.parse(boe_archive(days=((date(2026, 11, 30), "4.2", "", "5.6"),)))
        self.assertEqual(rows(parsed, "Gilt 10Y"), [])
        self.assertEqual(rows(parsed, "Gilt 30Y")[0][1], 5.6)

    def test_unexpected_document(self):
        for archive, word in ((b"<html/>", "illisible"), (_zip({"other.txt": "x"}), "absent de l'archive"),
                              (boe_archive(title="UK nominal forward curve"), "feuille inattendue"),
                              (boe_archive(sheet="5. autre"), "feuille absente"),
                              (boe_archive(days=()), "aucune courbe"),
                              (_zip({"GLC Nominal daily data current month.xlsx": b"x"}), "illisible")):
            with self.subTest(word), self.assertRaisesRegex(ValueError, word):
                self.parse(archive)


class MofTest(ProofMixin, unittest.TestCase):
    def parse(self, name, role="current", headers=None, **kw):
        return mof_jgb.parse(body(name), dict(settings("mof_jgb"), **kw), request=Request("https://x", role=role),
                             headers=headers, asof=ASOF)

    def test_values_dates_and_proofs(self):
        parsed = self.parse("mof_jgbcme.csv")
        self.assertEqual(rows(parsed, "JGB 10Y"), [("2026-12-01T15:00:00+09:00", 2.724)])
        self.assertEqual(rows(parsed, "JGB 2Y")[0][1], 1.81)
        self.assertEqual(rows(parsed, "JGB 30Y")[0][1], 3.937)
        self.check_proofs(parsed, "mof_jgbcme.csv")

    def test_history_is_bounded_and_dashes_are_missing(self):
        parsed = self.parse("mof_jgbcme_all.csv", "history")
        self.assertEqual([r[0][:10] for r in rows(parsed, "JGB 10Y")],
                         ["2026-11-25", "2026-11-26", "2026-11-27", "2026-11-30"])
        old = self.parse("mof_jgbcme_all.csv", "history", history_days=20000)
        self.assertEqual(rows(old, "JGB 2Y")[0], ("1974-09-24T15:00:00+09:00", 9.362))
        self.assertEqual(rows(old, "JGB 10Y")[0][0][:4], "2026")

    def test_publication_on_the_next_business_day(self):
        item = latest(self.parse("mof_jgbcme.csv"), "JGB 10Y")
        self.assertEqual((item.known_at.isoformat(), item.data["published_precision"]),
                         ("2026-12-02T09:30:00+09:00", "date"))
        self.assertLess(item.known_at, ASOF)
        friday = [i for i in self.parse("mof_jgbcme_all.csv", "history").items
                  if i.data["observed_at"].startswith("2026-11-27")][0]
        self.assertEqual(friday.known_at.date().isoformat(), "2026-11-30")

    def test_publication_waits_for_the_end_of_japanese_holidays(self):
        """The next date of the two files when it is later than the next weekday: 23 November, end of the year."""
        def known(day, role, state, *dates):
            text = "Date,1Y,2Y,10Y,30Y\n" + "".join(d + ",1,1,2,3\n" for d in dates)
            parsed = mof_jgb.parse(text.encode(), settings("mof_jgb"), request=Request("https://x", role=role),
                                   asof=ASOF, state=state)
            return next(i.known_at.date().isoformat() for i in parsed.items if i.data["observed_at"].startswith(day))
        state = {}
        self.assertEqual(known("2026-11-20", "current", {}, "2026/11/20", "2026/11/24"), "2026-11-24")
        self.assertEqual(known("2027-01-04", "current", state, "2027/1/4"), "2027-01-05")
        self.assertEqual(known("2026-12-30", "history", state, "2026/12/29", "2026/12/30"), "2027-01-04")

    def test_the_file_time_dates_the_last_row_of_the_current_month_only(self):
        headers = {"last-modified": "Tue, 01 Dec 2026 23:30:17 GMT"}
        item = latest(self.parse("mof_jgbcme.csv", headers=headers), "JGB 10Y")
        self.assertEqual((item.data["published_at"], item.data["published_precision"]),
                         ("2026-12-01T23:30:17+00:00", "exact"))
        item = latest(self.parse("mof_jgbcme_all.csv", "history", headers=headers), "JGB 10Y")
        self.assertEqual(item.data["published_precision"], "date")

    def test_unexpected_document(self):
        for text in (b"<html/>", b"Date,1Y,5Y\n2026/12/1,1,2\n", b"Date,1Y,2Y,10Y,30Y\n2026/12/1,a,b,c,d\n"):
            with self.subTest(text), self.assertRaises(ValueError):
                mof_jgb.parse(text, settings("mof_jgb"), asof=ASOF)

    def test_requests(self):
        self.assertEqual([r.role for r in mof_jgb.requests(settings("mof_jgb"), ASOF)], ["current", "history"])


class RssTest(ProofMixin, unittest.TestCase):
    def test_fed(self):
        parsed = rss.parse(body("fed_press_all.xml"), settings("fed_press"), asof=ASOF)
        item = parsed.items[0]
        self.assertEqual(item.kind, "headlines")
        self.assertTrue(item.data["title"].startswith("Federal Reserve Board finalizes rule"))
        self.assertIn("FedNow® Service", item.data["title"])
        self.assertEqual(item.data["published_at"], "2026-12-01T21:00:00+00:00")
        self.assertEqual(item.data["url"],
                         "https://www.federalreserve.gov/newsevents/pressreleases/other20261201a.htm")
        self.assertEqual((item.data["publisher"], item.data["lang"]), ("Federal Reserve Board", "en"))
        self.check_proofs(parsed, "fed_press_all.xml")

    def test_old_items_are_left_out(self):
        short = dict(settings("fed_press"), max_age_days=1)
        self.assertEqual(len(rss.parse(body("fed_press_all.xml"), short, asof=ASOF).items), 1)

    def test_ecb(self):
        parsed = rss.parse(body("ecb_press.xml"), settings("ecb_press"), asof=ASOF)
        self.assertEqual(len(parsed.items), 4)
        self.assertEqual(parsed.items[0].data["title"], "ECB publishes new digital euro progress report")
        self.assertGreater(parsed.items[0].known_at, ASOF)
        self.check_proofs(parsed, "ecb_press.xml")

    def test_a_title_of_the_press_is_a_lead_never_an_official_release(self):
        section = load_config()["collect"]["collectors"]
        press = [ident for ident, conf in section.items() if conf["module"] == "rss" and conf["kind"] == "press"]
        self.assertGreater(len(press), 3)
        for ident in press:
            data = rss.parse(body("ecb_press.xml"), settings(ident), asof=ASOF).items[0].data
            self.assertEqual((data["kind"], data["publisher"]), ("lead", section[ident]["publisher"]))
        self.assertNotIn("kind", rss.parse(body("ecb_press.xml"), settings("ecb_press"), asof=ASOF).items[0].data)

    def test_incomplete_items_are_noted_not_guessed(self):
        feed = (b"<rss><channel><item><title>A</title><link>https://x.org/a</link></item>"
                b"<item><title>B</title><link>http://x.org/b</link>"
                b"<pubDate>Tue, 01 Dec 2026 09:00:00 +0100</pubDate></item></channel></rss>")
        parsed = rss.parse(feed, settings("ecb_press"), asof=ASOF)
        self.assertEqual((parsed.items, len(parsed.notes)), ([], 2))

    def test_unexpected_document(self):
        with self.assertRaises(ValueError):
            rss.parse(b"<html/>", settings("ecb_press"), asof=ASOF)


class IcalTest(ProofMixin, unittest.TestCase):
    def test_window_dates_and_importance(self):
        parsed = ical.parse(body("eurostat_calendar.ics"), settings("eurostat_calendar"), asof=ASOF)
        items = {i.data["title"]: i.data for i in parsed.items}
        self.assertNotIn("Flash estimate inflation euro area", items)      # 1 December, before the edition
        self.assertEqual(items["Unemployment"]["date"], "2026-12-02")
        self.assertFalse(items["Unemployment"]["time_verified"])
        self.assertNotIn("start", items["Unemployment"])
        self.assertEqual(items["Unemployment"]["importance"], "medium")
        self.assertEqual(items["Industrial producer prices, domestic market"]["importance"], "low")
        self.assertNotIn("Inflation (HICP)", items)                        # 17 December, after 14 days
        self.check_proofs(parsed, "eurostat_calendar.ics")

    def calendar(self, *lines):
        text = "\r\n".join(("BEGIN:VCALENDAR", "BEGIN:VEVENT") + lines + ("END:VEVENT", "END:VCALENDAR")) + "\r\n"
        return ical.parse(text.encode(), settings("eurostat_calendar"), asof=ASOF).items

    def test_times_are_kept_when_the_file_gives_them(self):
        item = self.calendar("DTSTART;TZID=Europe/Luxembourg:20261203T110000", "SUMMARY:Retail\\, trade")[0]
        self.assertEqual((item.data["start"], item.data["time_verified"]), ("2026-12-03T11:00:00+01:00", True))
        self.assertEqual(item.data["title"], "Retail, trade")
        utc = self.calendar("SUMMARY:A long", "  folded title", "DTSTART:20261203T100000Z")[0]
        self.assertEqual((utc.data["start"], utc.data["title"]), ("2026-12-03T10:00:00+00:00", "A long folded title"))

    def test_a_local_time_without_zone_is_not_guessed(self):
        for start in ("DTSTART:20261203T110000", "DTSTART;TZID=Nowhere/City:20261203T110000"):
            self.assertEqual(self.calendar(start, "SUMMARY:X"), [])

    def test_unexpected_document(self):
        with self.assertRaises(ValueError):
            ical.parse(b"<html/>", settings("eurostat_calendar"), asof=ASOF)


class EurostatTest(ProofMixin, unittest.TestCase):
    def setUp(self):
        self.settings, self.state = settings("eurostat"), {}
        calendar = eurostat.parse(body("eurostat_calendar.ics"), self.settings,
                                  request=Request("https://x", role="calendar"), asof=ASOF, state=self.state)
        self.assertEqual(calendar.items, [])

    def parse(self, name, key, state=None):
        parsed = eurostat.parse(body(name), self.settings, request=Request("https://x", key=key), asof=ASOF,
                                state=self.state if state is None else state)
        self.check_proofs(parsed, name)
        return parsed.items[0]

    def test_flash_inflation(self):
        item = self.parse("eurostat_hicp.csv", "EZ-HICP-YOY")
        self.assertEqual((item.data["actual"], item.data["previous"], item.data["period"]), (3.7, 4.0, "2026-11"))
        self.assertEqual((item.data["unit"], item.data["decimals"], item.data["flag"]), ("%", 1, "e"))
        self.assertEqual((item.data["released_at"], item.data["released_precision"]),
                         ("2026-12-01T11:00:00+01:00", "exact"))
        self.assertEqual(item.data["vintage"], "2026-12-01T11:00:00+01:00")
        self.assertEqual(len(item.data["extract"].splitlines()), 2)

    def test_release_dated_by_the_calendar_not_by_the_dataset(self):
        item = self.parse("eurostat_gdp.csv", "EZ-GDP-QOQ")
        self.assertEqual((item.data["actual"], item.data["previous"], item.data["period"]), (0.4, 0.6, "2026-Q3"))
        self.assertEqual((item.data["released_at"], item.data["released_precision"]),
                         ("2026-11-13T11:00:00+01:00", "convention"))
        self.assertEqual(item.known_at.isoformat(), "2026-12-01T23:00:00+01:00")

    def test_dataset_updated_after_the_cutoff(self):
        item = self.parse("eurostat_unemployment.csv", "EZ-UNEMPLOYMENT")
        self.assertEqual(item.data["actual"], 6.6)
        self.assertGreater(item.known_at, ASOF)

    def test_negative_previous_value(self):
        item = self.parse("eurostat_indprod.csv", "EZ-INDPROD-MOM")
        self.assertEqual((item.data["actual"], item.data["previous"]), (0.2, -0.5))
        self.assertTrue(quotes_value(-0.5, item.data["extract"]))

    def test_a_gap_leaves_no_previous_value(self):
        text = b"".join(line for line in body("eurostat_hicp.csv").splitlines(True) if b"2026-10" not in line)
        item = eurostat.parse(text, self.settings, request=Request("https://x", key="EZ-HICP-YOY"), asof=ASOF,
                              state=self.state).items[0]
        self.assertIsNone(item.data["previous"])
        self.assertEqual(len(item.data["extract"].splitlines()), 1)

    def test_refusals(self):
        for name, key, state, word in (("eurostat_hicp.csv", "EZ-UNEMPLOYMENT", None, "série inattendue"),
                                       ("eurostat_hicp.csv", "EZ-HICP-YOY", {}, "calendrier"),
                                       ("eurostat_hicp.csv", "EZ-HICP-YOY", {"calendar": []}, "date de publication"),
                                       ("mof_jgbcme.csv", "EZ-HICP-YOY", None, "inattendu")):
            with self.subTest(word), self.assertRaisesRegex(ValueError, word):
                self.parse(name, key, state)

    def test_period_before(self):
        for period, before in (("2026-11", "2026-10"), ("2026-01", "2025-12"), ("2026-Q1", "2025-Q4"),
                               ("2026-Q3", "2026-Q2"), ("2026", None)):
            self.assertEqual(eurostat.period_before(period), before)

    def test_requests_start_with_the_calendar(self):
        found = eurostat.requests(self.settings, ASOF)
        self.assertEqual(found[0].role, "calendar")
        self.assertEqual({r.key for r in found[1:]}, set(self.settings["series"]))


class BaseTest(unittest.TestCase):
    def test_number_or_none(self):
        self.assertEqual([number_or_none(x) for x in (" 4.30 ", "-0.5", ".", "-", ":", "")],
                         [4.3, -0.5, None, None, None, None])
        with self.assertRaises(ValueError):
            number_or_none("n/a")

    def test_quotes_value(self):
        row = "2026/12/1,1.678,1.81,-0.25"
        for value, expected in ((1.81, True), (1.678, True), (-0.25, True), (0.25, False), (-1.81, False),
                                (1.8, False), (81, False), (1.82, False)):
            with self.subTest(value):
                self.assertEqual(quotes_value(value, row), expected)
        self.assertTrue(quotes_value(0.0, "x,0.0,"))
        self.assertTrue(quotes_value(3.7, "value=\"3.70\""))
        self.assertTrue(quotes_value(5.2345678901234567, "<v>5.2345678901234567</v>"))
        self.assertTrue(quotes_value(1010.5, "1 010,50 points"))
        self.assertTrue(quotes_value(-1010.5, "variation : −1 010,50"))
        self.assertFalse(quotes_value(-1010.5, "1 010,50 points"))

    def test_last_modified(self):
        self.assertEqual(last_modified({"last-modified": "Tue, 01 Dec 2026 23:30:17 GMT"}).isoformat(),
                         "2026-12-01T23:30:17+00:00")
        for headers in (None, {}, {"last-modified": "hier"}, {"last-modified": "Tue, 01 Dec 2026 23:30:17 -0000"}):
            self.assertIsNone(last_modified(headers))

    def test_next_business_day(self):
        self.assertEqual(next_business_day(date(2026, 11, 27)), date(2026, 11, 30))
        self.assertEqual(next_business_day(date(2026, 11, 30)), date(2026, 12, 1))

    def test_universe_joins_the_instruments_of_0_4(self):
        spec = {"label": "X", "unit": "%", "decimals": 2}
        cfg = load_config()
        cfg["instruments"]["extended_v4"] = {"X 10Y": spec, "DAX": {"label": "autre"}}
        merged = universe(cfg)
        self.assertEqual(instrument_spec("X 10Y", merged)["unit"], "%")
        self.assertEqual(instrument_spec("DAX", merged)["label"], "DAX")
        self.assertIsNone(instrument_spec("X 10Y", cfg))


if __name__ == "__main__":
    unittest.main()
