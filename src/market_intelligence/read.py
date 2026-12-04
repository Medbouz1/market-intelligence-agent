"""``python -m market_intelligence.read <url> [--part N]``: the full text of a public page, with the time it was read.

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

LIMIT = 60_000                                         # characters per part; a long filing is read part by part


def read(url, get=fetch, now=lambda: datetime.now(timezone.utc), part=1):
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
    parts = max(1, -(-len(text) // LIMIT))
    if not 1 <= part <= parts:
        return 1, "\n".join(head + ["Partie " + str(part) + " absente : la page a " + str(parts) + " partie(s)."])
    title = "Texte intégral" + (", partie " + str(part) + " sur " + str(parts) if parts > 1 else "") + " :"
    after = ["", "Suite : --part " + str(part + 1)] if part < parts else []
    return 0, "\n".join(head + [title, "", text[(part - 1) * LIMIT:part * LIMIT]] + after)


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) not in (1, 3) or (len(args) == 3 and (args[1] != "--part" or not args[2].isdigit())):
        print("usage : python -m market_intelligence.read <adresse https> [--part N]")
        return 2
    code, text = read(args[0], part=int(args[2]) if len(args) == 3 else 1)
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
