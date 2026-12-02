"""collect.fetch: https only, allowed hosts only, bounded size, statuses of the collection log. No network."""
import contextlib
import email.message
import io
import unittest
import urllib.error
import urllib.request
from datetime import datetime
from unittest import mock

from market_intelligence.collect import fetch as module
from market_intelligence.collect.fetch import FetchError, Response, USER_AGENT, fetch
from market_intelligence.provenance import LOG_STATUSES

HOSTS = ["data.example.org", "www.example.org"]
URL = "https://data.example.org/rates.xml"


class FakeReply(io.BytesIO):
    def __init__(self, body=b"<a/>", url=URL, status=200, headers=None):
        super().__init__(body)
        self.status, self._url = status, url
        self.headers = email.message.Message()
        for key, value in (headers or {"Content-Type": "application/xml"}).items():
            self.headers[key] = value

    def geturl(self):
        return self._url


class FakeOpener:
    def __init__(self, reply):
        self.reply, self.requests, self.timeouts = reply, [], []

    def open(self, request, timeout=None):
        self.requests.append(request)
        self.timeouts.append(timeout)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


@contextlib.contextmanager
def opened(reply):
    opener = FakeOpener(reply)
    with mock.patch.object(module, "_opener", return_value=opener):
        yield opener


def http_error(code):
    return urllib.error.HTTPError(URL, code, "refused", email.message.Message(), io.BytesIO(b""))


class FetchTest(unittest.TestCase):
    def test_returns_body_headers_and_aware_time(self):
        with opened(FakeReply(headers={"Content-Type": "application/xml; charset=utf-8",
                                       "Last-Modified": "Tue, 01 Dec 2026 23:30:17 GMT"})) as opener:
            response = fetch(URL, allowed_hosts=HOSTS, timeout_s=7)
        self.assertIsInstance(response, Response)
        self.assertEqual((response.status, response.body, response.url), (200, b"<a/>", URL))
        self.assertEqual(response.content_type, "application/xml; charset=utf-8")
        self.assertEqual(response.headers["last-modified"], "Tue, 01 Dec 2026 23:30:17 GMT")
        self.assertIsInstance(response.retrieved_at, datetime)
        self.assertIsNotNone(response.retrieved_at.utcoffset())
        self.assertEqual(opener.timeouts, [7])

    def test_generic_user_agent_and_no_cookie(self):
        with opened(FakeReply(headers={"Content-Type": "text/csv", "Set-Cookie": "id=1"})) as opener:
            response = fetch(URL, allowed_hosts=HOSTS)
        request = opener.requests[0]
        self.assertEqual(request.get_header("User-agent"), USER_AGENT)
        # generic on purpose: no name, account, project address or e-mail goes to the sources
        self.assertEqual(USER_AGENT, "official-data-collector/1.0 (automated, personal research)")
        self.assertNotIn("@", USER_AGENT)
        self.assertNotIn("http", USER_AGENT)
        self.assertIsNone(request.get_header("Cookie"))
        self.assertEqual(request.get_method(), "GET")
        self.assertNotIn("set-cookie", response.headers)

    def test_refuses_anything_but_https_on_an_allowed_host(self):
        for url in ("http://data.example.org/x", "ftp://data.example.org/x", "file:///etc/passwd",
                    "https://evil.example.com/x", "https://data.example.org.evil.com/x",
                    "https://user:pw@data.example.org/x", "https://data.example.org:8443/x",
                    "https://data.example.org:bad/x", "data.example.org/x"):
            with self.subTest(url), opened(FakeReply()) as opener, self.assertRaises(FetchError) as caught:
                fetch(url, allowed_hosts=HOSTS)
            self.assertEqual(caught.exception.status, "blocked")
            self.assertIsNone(caught.exception.http_status)
            self.assertEqual(opener.requests, [])

    def test_http_statuses(self):
        for code, status in ((404, "not_found"), (410, "not_found"), (401, "blocked"), (403, "blocked"),
                             (429, "blocked"), (451, "blocked"), (402, "paywall"), (500, "failed"), (503, "failed")):
            with self.subTest(code), opened(http_error(code)), self.assertRaises(FetchError) as caught:
                fetch(URL, allowed_hosts=HOSTS)
            self.assertEqual((caught.exception.status, caught.exception.http_status), (status, code))
            self.assertIn(status, LOG_STATUSES)

    def test_network_failures_are_reported_in_french(self):
        for error in (urllib.error.URLError("no route"), TimeoutError("slow"), ConnectionResetError("reset"),
                      ValueError("Invalid IPv6 URL")):                 # a malformed redirection
            with self.subTest(str(error)), opened(error), self.assertRaises(FetchError) as caught:
                fetch(URL, allowed_hosts=HOSTS)
            self.assertEqual((caught.exception.status, caught.exception.http_status), ("failed", None))
            self.assertIn("réseau", str(caught.exception))

    def test_too_large_empty_or_compressed_bodies_are_refused(self):
        for reply, word in ((FakeReply(b"x" * 11), "taille"), (FakeReply(b""), "vide"),
                            (FakeReply(headers={"Content-Type": "text/csv", "Content-Encoding": "gzip"}), "compress")):
            with self.subTest(word), opened(reply), self.assertRaises(FetchError) as caught:
                fetch(URL, allowed_hosts=HOSTS, max_bytes=10)
            self.assertEqual(caught.exception.status, "failed")
            self.assertIn(word, str(caught.exception))

    def test_slow_body_is_cut_at_the_deadline(self):
        clock = iter([0.0, 1000.0, 2000.0])
        with opened(FakeReply(b"x" * 10)), mock.patch.object(module.time, "monotonic", lambda: next(clock)), \
                self.assertRaises(FetchError) as caught:
            fetch(URL, allowed_hosts=HOSTS, timeout_s=5)
        self.assertEqual(caught.exception.status, "failed")


class RedirectTest(unittest.TestCase):
    def redirect(self, target):
        handler = module._Redirects(frozenset(HOSTS))
        request = urllib.request.Request(URL, headers={"User-Agent": USER_AGENT})
        return handler.redirect_request(request, io.BytesIO(), 302, "Found", email.message.Message(), target)

    def test_redirect_inside_the_allowed_hosts(self):
        self.assertEqual(self.redirect("https://www.example.org/new.xml").full_url, "https://www.example.org/new.xml")

    def test_redirect_outside_is_blocked(self):
        for target in ("https://evil.example.com/x", "http://www.example.org/x"):
            with self.subTest(target), self.assertRaises(FetchError) as caught:
                self.redirect(target)
            self.assertEqual(caught.exception.status, "blocked")

    def test_the_real_opener_only_speaks_https(self):
        kinds = {type(h) for h in module._opener(frozenset(HOSTS)).handlers}
        self.assertIn(module._Redirects, kinds)
        self.assertIn(urllib.request.HTTPSHandler, kinds)
        for kind in (urllib.request.FileHandler, urllib.request.FTPHandler, urllib.request.HTTPHandler,
                     urllib.request.HTTPCookieProcessor):
            self.assertNotIn(kind, kinds)


if __name__ == "__main__":
    unittest.main()
