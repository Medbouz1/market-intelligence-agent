"""The one way out to the network: an HTTPS GET to a declared host, bounded in time and size.

No cookie, no credential, no redirect outside the allowed hosts. A failure is a ``FetchError``
whose ``status`` is a status of the collection log (``provenance.LOG_STATUSES``).
"""
from __future__ import annotations

import http.client
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import urlsplit

# Generic on purpose: no name, account, project address or e-mail is sent to the sources.
USER_AGENT = "official-data-collector/1.0 (automated, personal research)"
KEPT_HEADERS = ("content-type", "last-modified", "etag", "date", "content-language", "cache-control")
_CHUNK = 65536
_BY_CODE = {404: "not_found", 410: "not_found", 401: "blocked", 403: "blocked", 407: "blocked",
            429: "blocked", 451: "blocked", 402: "paywall"}


class FetchError(Exception):
    """A document that could not be read; ``status`` goes to the collection log."""

    def __init__(self, message, status="failed", http_status=None):
        super().__init__(message)
        self.status = status
        self.http_status = http_status


@dataclass(frozen=True)
class Response:
    url: str
    status: int
    content_type: str
    headers: dict
    body: bytes
    retrieved_at: datetime


def check_url(url, allowed_hosts):
    """Refuse a URL that is not plain https on one of the allowed hosts."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except (ValueError, TypeError, AttributeError) as exc:
        raise FetchError("URL invalide : " + str(url), "blocked") from exc
    if parts.scheme != "https" or port not in (None, 443) or parts.username or parts.password:
        raise FetchError("URL refusée (HTTPS simple obligatoire) : " + url, "blocked")
    if parts.hostname not in allowed_hosts:
        raise FetchError("Hôte non autorisé : " + str(parts.hostname), "blocked")


class _Redirects(urllib.request.HTTPRedirectHandler):
    """Follow a redirect only to https on an allowed host."""

    max_redirections = 5

    def __init__(self, allowed_hosts):
        self.allowed_hosts = allowed_hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl, self.allowed_hosts)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _opener(allowed_hosts):
    opener = urllib.request.OpenerDirector()
    for handler in (urllib.request.ProxyHandler(), urllib.request.UnknownHandler(),
                    urllib.request.HTTPDefaultErrorHandler(), _Redirects(allowed_hosts),
                    urllib.request.HTTPErrorProcessor(),
                    urllib.request.HTTPSHandler(context=ssl.create_default_context())):
        opener.add_handler(handler)
    return opener


def _read(reply, max_bytes, deadline):
    """The body, refused when it is larger than ``max_bytes`` or still coming at the deadline."""
    parts, size = [], 0
    while True:
        chunk = reply.read(_CHUNK)
        if not chunk:
            return b"".join(parts)
        size += len(chunk)
        if size > max_bytes:
            raise FetchError("taille maximale dépassée (" + str(max_bytes) + " octets)")
        if time.monotonic() > deadline:
            raise FetchError("erreur réseau : lecture trop lente")
        parts.append(chunk)


def _headers(reply):
    return {key: str(reply.headers[key]) for key in KEPT_HEADERS if reply.headers.get(key)}


def fetch(url, *, allowed_hosts, timeout_s=20, max_bytes=8_000_000, user_agent=USER_AGENT):
    """GET ``url``: a ``Response``, or a ``FetchError``. https only, redirects only inside ``allowed_hosts``."""
    hosts = frozenset(allowed_hosts)
    check_url(url, hosts)
    request = urllib.request.Request(url, headers={"User-Agent": user_agent, "Accept": "*/*",
                                                   "Accept-Encoding": "identity"})
    deadline = time.monotonic() + 3 * timeout_s
    try:
        with _opener(hosts).open(request, timeout=timeout_s) as reply:
            if (reply.headers.get("Content-Encoding") or "identity").lower() != "identity":
                raise FetchError("réponse compressée non demandée")
            body = _read(reply, max_bytes, deadline)
            response = Response(reply.geturl(), reply.status, str(reply.headers.get("Content-Type") or ""),
                                _headers(reply), body, datetime.now(timezone.utc))
    except urllib.error.HTTPError as exc:
        raise FetchError("réponse HTTP " + str(exc.code), _BY_CODE.get(exc.code, "failed"), exc.code) from exc
    except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as exc:
        raise FetchError("erreur réseau : " + str(getattr(exc, "reason", None) or exc)) from exc
    if not body:
        raise FetchError("réponse vide", http_status=response.status)
    return response
