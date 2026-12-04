"""``python -m market_intelligence.read <url>``: the full text of a public page, with the time it was read.

For a session that has no browser: its reading tool gives a summary, which proves nothing. This one prints the page
as the code reads it (``ai.documents.plain_text``), so that an extract can be quoted word for word. https only,
redirects inside the same site only, no account, no bypass: a refused page is said refused.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from urllib.parse import urlsplit

from .ai.documents import plain_text
from .collect.fetch import FetchError, fetch

LIMIT = 60_000                                         # characters printed; the rest is said cut


def read(url, get=fetch, now=lambda: datetime.now(timezone.utc)):
    """(exit code, text to print): 0 and the page, or 1 and the reason in French."""
    host = (urlsplit(url).hostname or "").lower()
    hosts = {host, host[4:] if host.startswith("www.") else "www." + host}
    try:
        page = get(url, allowed_hosts=hosts)
    except (FetchError, ValueError) as exc:
        return 1, "PAGE NON LUE (" + now().isoformat(timespec="seconds") + ") : " + str(exc)
    kind = page.content_type.split(";")[0].strip().lower()
    head = ["Lu le " + page.retrieved_at.isoformat(timespec="seconds") + " (UTC), statut " + str(page.status) + ", "
            + (kind or "type inconnu"), "Adresse finale : " + page.url]
    if not (kind.startswith("text/") or "xml" in kind or "json" in kind or not kind):
        return 1, "\n".join(head + ["Document non textuel : il n'est pas lisible ici."])
    charset = page.content_type.partition("charset=")[2].split(";")[0].strip().strip('"') or "utf-8"
    try:
        raw = page.body.decode(charset, errors="replace")
    except LookupError:                                # a charset Python does not know
        raw = page.body.decode("utf-8", errors="replace")
    text = plain_text(raw)
    cut = len(text) > LIMIT
    return 0, "\n".join(head + ["Texte intégral" + (" (coupé à " + str(LIMIT) + " caractères)" if cut else "") + " :",
                                "", text[:LIMIT]])


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage : python -m market_intelligence.read <adresse https>")
        return 2
    code, text = read(args[0])
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
