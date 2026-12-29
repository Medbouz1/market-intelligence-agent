"""Filings with the SEC offered to the research of a study: which ones, under which title, at which address."""
import json
import unittest
from datetime import timedelta, timezone

from test_ai_pages import Site
from test_equity_support import ASOF

from market_intelligence.equity import filings

FOLDER = "https://www.sec.gov/Archives/edgar/data/7/00000000073000000"
RELEASE = ("<html><body><p>Test Corp announces its results.</p><p>Revenue was $80 million from products and $53 million from "
           "services.</p><p>" + "Forward-looking statements are subject to risks named in our annual report. " * 8 + "</p></body></html>")
COLUMNS = ("accessionNumber", "acceptanceDateTime", "form", "items", "primaryDocument")


def sec(asof):
    """The SEC of a fictitious company « TEST »: results 20 days ago, other filings around them."""
    def at(days):
        return (asof - timedelta(days=days)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    rows = [("0000000007-30-000009", at(-1), "8-K", "8.01", "later.htm"), ("0000000007-30-000008", at(3), "4", "", "form4.xml"),
            ("0000000007-30-000007", at(20), "8-K", "2.02,9.01", "test-8k.htm"),
            ("0000000007-30-000006", at(30), "8-K", "5.02", "chief.htm"), ("0000000007-30-000005", at(40), "8-K", "5.07", "votes.htm"),
            ("0000000007-30-000004", at(60), "10-Q", "", "quarter.htm"), ("0000000007-30-000003", at(150), "10-Q", "", "older.htm"),
            ("0000000007-30-000002", at(200), "8-K", "2.02,9.01", "old-8k.htm"), ("0000000007-30-000001", at(320), "10-K", "", "year.htm")]
    names = ["0000000007-30-000007-index.html", "0000000007-30-000007-index-headers.html", "test-8k.htm", "q4pr.htm", "R1.htm", "logo.jpg"]
    return Site({
        "https://www.sec.gov/files/company_tickers.json": json.dumps({"0": {"cik_str": 7, "ticker": "TEST", "title": "Test Corp"}}),
        "https://data.sec.gov/submissions/CIK0000000007.json": json.dumps(
            {"name": "TEST CORP", "filings": {"recent": dict(zip(COLUMNS, map(list, zip(*rows))))}}),
        FOLDER + "7/index.json": json.dumps({"directory": {"item": [{"name": name} for name in names]}}),
        FOLDER + "7/q4pr.htm": RELEASE}, asof)


class FilingTests(unittest.TestCase):
    def test_the_release_of_the_results_comes_first_then_the_events_and_the_reports(self):
        out = filings.leads("TEST", ASOF, sec(ASOF))
        self.assertEqual([lead["url"] for lead in out],
                         [FOLDER + n for n in ("7/q4pr.htm", "6/chief.htm", "4/quarter.htm", "1/year.htm")])
        self.assertEqual([lead["id"] for lead in out], ["HL1", "HL2", "HL3", "HL4"])
        self.assertEqual({(lead["publisher"], lead["kind"], lead["published_precision"]) for lead in out}, {("TEST CORP", "official", "exact")})
        self.assertEqual(out[0]["title"], "Résultats publiés, pièce q4pr.htm du dépôt 8-K du 21/12/2029")
        self.assertIn("Dirigeants", out[1]["title"])

    def test_a_company_that_does_not_file_costs_nothing_or_one_request(self):
        site = sec(ASOF)
        self.assertEqual((filings.leads("SU.PA", ASOF, site), site.asked), ([], []))
        self.assertEqual((filings.leads("OTHER", ASOF, site), len(site.asked)), ([], 1))


if __name__ == "__main__":
    unittest.main()
