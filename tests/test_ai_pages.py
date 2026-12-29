"""Pages opened by the code: robots.txt, paid articles, text of the article, changes after the cutoff."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from market_intelligence.ai import pages
from market_intelligence.collect.fetch import FetchError, Response
from market_intelligence.schema_v2 import find_advice

AT = datetime(2026, 12, 1, 7, 5, tzinfo=timezone.utc)
CUTOFF = datetime(2026, 12, 1, 7, 0, tzinfo=timezone.utc)
BODY = "Crude futures settled 2.1% lower after higher exports from the Gulf. " * 8
HTML = ("<html><nav>Menu</nav><article><h2>Other story</h2></article><article><h1>Oil falls</h1><p>" + BODY
        + "</p></article><footer>Legal</footer></html>")


class Site:
    """Fictitious web: {url: text, the error to raise, or a list of them, one per request}; the addresses asked are kept in order."""

    def __init__(self, answers, at=AT):
        self.answers, self.asked, self.at = answers, [], at

    def __call__(self, url, **_kw):
        self.asked.append(url)
        answer = self.answers.get(url, FetchError("réponse HTTP 404", "not_found", 404))
        if isinstance(answer, list):
            answer = answer.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return Response(url, 200, "text/html; charset=utf-8", {}, answer.encode("utf-8"), self.at)


def opened(answers, *urls):
    site = Site(answers)
    return pages.open_pages(urls, CUTOFF, get=site), site


class OpenTest(unittest.TestCase):
    def test_the_text_is_the_article_without_the_menu_nor_the_other_stories(self):
        found, _site = opened({"https://a.example/x": HTML}, "https://a.example/x")
        page = found["https://a.example/x"]
        self.assertEqual((page.status, page.at), ("ok", AT))
        self.assertTrue(page.text.startswith("Oil falls\nCrude futures settled 2.1% lower"))
        for word in ("Menu", "Legal", "Other story"):
            self.assertNotIn(word, page.text)
        self.assertEqual(page.body, HTML.encode("utf-8"))

    def test_a_page_without_article_is_read_in_its_main_part_else_whole(self):
        main = "<body><p>Cookies</p><main><p>" + BODY + "</p></main></body>"
        found, _site = opened({"https://a.example/m": main, "https://a.example/w": "<body><p>" + BODY + "</p></body>"},
                              "https://a.example/m", "https://a.example/w")
        self.assertNotIn("Cookies", found["https://a.example/m"].text)
        self.assertEqual(found["https://a.example/w"].status, "ok")

    def test_robots_txt_is_read_once_per_site_and_obeyed(self):
        rules = "User-agent: *\nDisallow: /private\n"
        found, site = opened({"https://a.example/robots.txt": rules, "https://a.example/x": HTML, "https://a.example/private/y": HTML},
                             "https://a.example/x", "https://a.example/private/y")
        self.assertEqual([found[u].status for u in ("https://a.example/x", "https://a.example/private/y")], ["ok", "blocked"])
        self.assertIn("robots.txt", found["https://a.example/private/y"].note)
        self.assertEqual(site.asked, ["https://a.example/robots.txt", "https://a.example/x"])

    def test_robots_txt_is_read_as_its_standard_says(self):
        """RFC 9309: the longest rule decides, the groups of every robot add up, a blank line or a byte order mark means nothing."""
        every, private = "User-agent: *\n", "Disallow: /private\n"
        for rules, expected in ((every + "Allow: /\n" + private, "blocked"), ("\ufeff" + every + private, "blocked"),
                                (every + "\n" + private, "blocked"), (every + "Disallow: /a\n\n" + every + private, "blocked"),
                                ("User-agent: Other\n" + every + "Disallow: /", "blocked"), (every + "Disallow: /*/y$", "blocked"),
                                (every + "Disallow: /*.pdf$\nDisallow: /*?", "ok"), (every + private + "Allow: /private/y", "ok"),
                                (every + "Disallow:", "ok"), ("User-agent: Other\nDisallow: /", "ok")):
            found, _site = opened({"https://a.example/robots.txt": rules, "https://a.example/private/y": HTML}, "https://a.example/private/y")
            self.assertEqual(found["https://a.example/private/y"].status, expected, rules)

    def test_a_site_whose_robots_txt_cannot_be_read_stays_closed(self):
        for error, times in ((FetchError("réponse HTTP 403", "blocked", 403), 1), (FetchError("réponse HTTP 500", "failed", 500), 3)):
            with mock.patch.object(pages, "PAUSES", (0, 0)):
                found, site = opened({"https://a.example/robots.txt": error, "https://a.example/x": HTML}, "https://a.example/x")
            self.assertEqual(found["https://a.example/x"].status, "blocked")
            self.assertEqual(site.asked, ["https://a.example/robots.txt"] * times)
        empty = FetchError("réponse vide", http_status=200)
        found, _site = opened({"https://a.example/robots.txt": empty, "https://a.example/x": HTML}, "https://a.example/x")
        self.assertEqual(found["https://a.example/x"].status, "ok", "an empty file forbids nothing")

    def test_a_passing_failure_of_robots_txt_does_not_close_the_site(self):
        answers = [FetchError("réponse HTTP 500", "failed", 500), "User-agent: *\nDisallow: /private\n"]
        with mock.patch.object(pages, "PAUSES", (0, 0)):
            found, _site = opened({"https://a.example/robots.txt": answers, "https://a.example/x": HTML}, "https://a.example/x")
        self.assertEqual(found["https://a.example/x"].status, "ok")

    def test_a_paid_article_stays_closed(self):
        for mark in ('"isAccessibleForFree": false', '"isAccessibleForFree":"False"'):
            paid = HTML.replace("<nav>", '<script type="application/ld+json">{' + mark + "}</script><nav>")
            found, _site = opened({"https://a.example/x": paid}, "https://a.example/x")
            self.assertEqual((found["https://a.example/x"].status, found["https://a.example/x"].text), ("paywall", ""))
        for mark, expected in (('<meta property="article:content_tier" content="locked">', "paywall"),
                               ("<meta content='false' itemprop='isAccessibleForFree'/>", "paywall"),
                               ('<script>{"isAccessibleForFree":"http://schema.org/False"}</script>', "paywall"),
                               ('<meta property="article:content_tier" content="free"><meta name="x" content="false">', "ok")):
            found, _site = opened({"https://a.example/x": HTML.replace("<nav>", mark + "<nav>")}, "https://a.example/x")
            self.assertEqual(found["https://a.example/x"].status, expected, mark)

    def test_a_page_changed_after_the_cutoff_proves_nothing(self):
        def page(moment):
            return HTML.replace("<nav>", '<script>{"dateModified": "' + moment + '"}</script><nav>')
        late, early = ((CUTOFF + timedelta(minutes=m)).isoformat() for m in (3, -3))
        found, _site = opened({"https://a.example/late": page(late), "https://a.example/early": page(early),
                               "https://a.example/odd": page("hier")},
                              "https://a.example/late", "https://a.example/early", "https://a.example/odd")
        self.assertEqual([found["https://a.example/" + name].status for name in ("late", "early", "odd")], ["stale", "ok", "ok"])

    def test_a_page_with_almost_no_text_or_that_is_not_text_is_not_read(self):
        found, _site = opened({"https://a.example/x": "<article><p>Subscribe to read.</p></article>"}, "https://a.example/x")
        self.assertEqual(found["https://a.example/x"].status, "summary_only")

        def pdf(url, allowed_hosts):
            return Response(url, 200, "application/pdf", {}, b"%PDF", AT)
        self.assertEqual(pages.open_pages(["https://a.example/r"], CUTOFF, get=pdf)["https://a.example/r"].status, "failed")

    def test_an_odd_page_costs_neither_the_others_nor_hours(self):
        def odd(url, **_kw):
            if url.endswith("robots.txt"):
                raise FetchError("réponse HTTP 404", "not_found", 404)
            return Response(url, 200, "text/html; charset=undefined", {}, ("<a " * 9_000 + ">" * 5_000 if "slow" in url else HTML).encode(), AT)
        found = pages.open_pages(["https://a.example/x", "https://b.example/slow"], CUTOFF, get=odd)
        self.assertEqual([page.status for page in found.values()], ["ok", "failed"])
        self.assertIn("illisible", found["https://b.example/slow"].note)

    def test_a_note_that_reads_as_an_advice_is_not_kept(self):
        """The page log refuses it, and every fact of the research with it."""
        moved = FetchError("URL refusée (HTTPS simple obligatoire) : http://a.example/5-stocks-to-buy-now", "blocked")
        found, _site = opened({"https://a.example/x": moved}, "https://a.example/x")
        self.assertEqual((found["https://a.example/x"].status, find_advice(found["https://a.example/x"].note)), ("blocked", None))

    def test_a_failure_is_said_and_the_other_pages_are_read(self):
        found, _site = opened({"https://a.example/x": FetchError("réponse HTTP 403", "blocked", 403), "https://b.example/y": HTML},
                              "https://a.example/x", "https://b.example/y")
        self.assertEqual((found["https://a.example/x"].status, found["https://a.example/x"].note), ("blocked", "réponse HTTP 403"))
        self.assertEqual(found["https://b.example/y"].status, "ok")


if __name__ == "__main__":
    unittest.main()
