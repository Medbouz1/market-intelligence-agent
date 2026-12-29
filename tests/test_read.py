"""Lecture intégrale d'une page pour une session sans navigateur."""
import unittest
from datetime import datetime, timezone

from market_intelligence.collect.fetch import FetchError, Response
from market_intelligence.read import LIMIT, read

AT = datetime(2030, 1, 11, 18, 0, tzinfo=timezone.utc)


def page(body, kind="text/html; charset=utf-8"):
    return lambda url, allowed_hosts: Response(url, 200, kind, {}, body, AT)


class ReadTests(unittest.TestCase):
    def test_a_page_is_printed_in_full_with_its_time_of_reading(self):
        html = "<html><script>x()</script><h1>Résultats</h1><p>Chiffre d&#39;affaires : 19,3 Md$</p></html>"
        code, text = read("https://example.com/news", get=page(html.encode()))
        self.assertEqual(code, 0)
        self.assertTrue(text.startswith("Lu le 2030-01-11T18:00:00+00:00 (UTC), statut 200, text/html"))
        self.assertIn("Résultats\nChiffre d'affaires : 19,3 Md$", text)
        self.assertNotIn("x()", text)
        filing = page(("a" * LIMIT + "b" * 10).encode(), "text/plain")
        first, second = (read("https://example.com/a", get=filing, part=n)[1] for n in (1, 2))
        self.assertIn("partie 1 sur 2", first)
        self.assertTrue(first.endswith("Suite : --part 2"))
        self.assertTrue(second.endswith("partie 2 sur 2 :\n\nbbbbbbbbbb"))
        self.assertEqual(read("https://example.com/a", get=filing, part=3)[0], 1)

    def test_a_refused_or_binary_page_is_said_unread(self):
        def refused(url, allowed_hosts):
            self.assertEqual(allowed_hosts, {"example.com", "www.example.com"})
            if url.endswith("/robots.txt"):
                raise FetchError("réponse HTTP 404", "not_found")
            raise FetchError("réponse HTTP 403")
        code, text = read("https://example.com/x", get=refused, now=lambda: AT)
        self.assertEqual((code, text), (1, "PAGE NON LUE (2030-01-11T18:00:00+00:00) : réponse HTTP 403"))
        code, text = read("https://example.com/r.pdf", get=page(b"%PDF", "application/pdf"))
        self.assertEqual(code, 1)
        self.assertIn("non textuel", text)
        self.assertEqual(read("https://example.com/w", get=page("é".encode("latin-1"), "text/plain; charset=x-inconnu"))[0], 0)

    def test_a_page_that_robots_txt_closes_is_not_opened(self):
        asked = []

        def site(url, allowed_hosts):
            asked.append(url)
            return page(b"User-agent: *\nDisallow: /", "text/plain")(url, allowed_hosts)
        code, text = read("https://example.com/x", get=site)
        self.assertEqual((code, asked), (1, ["https://example.com/robots.txt"]))
        self.assertIn("robots.txt", text)


if __name__ == "__main__":
    unittest.main()
