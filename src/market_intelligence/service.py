"""Local service of Market Intelligence for Alpha Lab: ``python -m market_intelligence.service``.

Listens on 127.0.0.1 only, and each request carries the token of ``control/token``. Market Intelligence runs without
it: the newsletter keeps its scheduled task and a study its command line. Contract ``mi-control-1``
(docs/ALPHA_LAB_INTEGRATION.md). Nothing in it is a position, an account or an order.
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import shutil
import sys
import threading
import urllib.parse
from datetime import datetime, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import alerts, control
from .ai import connect
from .config import load_config
from .equity import catalogue, ledger
from .equity.run import folders_of
from .fmt import PARIS
from .run import cause, folders_from
from .runstate import read_json, strict

MAX_BODY = 8192


def _now():
    return datetime.now(PARIS)


class Api:
    """The routes, apart from HTTP: (status code, JSON body)."""

    def __init__(self, root, cfg, now=_now, search=catalogue._search, lookup=catalogue._lookup, info=catalogue._info,
                 which=None, lookup_all=catalogue._lookup_all, daily=catalogue._daily):
        self.root, self.cfg, self.conf, self.now = Path(root), cfg, cfg["control"], now
        self.search, self.lookup, self.info, self.which = search, lookup, info, which or shutil.which
        self.lookup_all, self.daily = lookup_all, daily
        self.folders = folders_from(cfg, root, os.environ)
        self.files = {"newsletter": self.folders.reports / "newsletter.json",
                      "studies": folders_of(cfg, root).runs / "studies.json"}

    def _ledger(self):
        return ledger.load(folders_of(self.cfg, self.root).ledger)

    def status(self):
        now, found = self.now(), control.jobs(self.root)
        on, why = control.newsletter_on(self.root, now.date())
        upcoming = control.next_edition(self.root, now, time.fromisoformat(self.conf["newsletter_time"]))
        claude = bool(self.which(self.conf["claude"]))
        return {"interface": control.VERSION, "written_at": now.isoformat(timespec="seconds"), "research_only": True,
                "settings": control.settings(self.root),
                "newsletter": {"automatic_today": on, "reason": why,
                               "next_edition": upcoming.isoformat(timespec="minutes") if upcoming else None},
                "alerts": alerts.current(self.root, self.folders, self.conf, now),
                "claude_code": claude, "ai": connect.state(self.root, claude), "waits": control.waits(self.root, now),
                "running": [j for j in found if j["state"] == "running"],
                "queued": [j for j in found if j["state"] == "requested"],
                "today": {kind: control.used(found, kind, now.date()) for kind in ("era", "ask")}}

    def route(self, method, parts, query, body):
        now = self.now()
        match (method, parts):
            case ("GET", ["v1", "status"]):
                return 200, self.status()
            case ("GET", ["v1", "settings"]):
                return 200, control.settings(self.root)
            case ("PUT", ["v1", "settings"]):
                return 200, control.update(self.root, body, now)
            case ("GET", ["v1", "instruments"]):
                text, funds = query.get("q", [""])[0], query.get("etf") == ["1"]
                return 200, {"query": text, "results": catalogue.suggest(
                    text, self._ledger(), self.search, self.lookup_all if funds else self.lookup,
                    kinds=("EQUITY", "ETF") if funds else ("EQUITY",))}
            case ("GET", ["v1", "instruments", symbol]) if control.TICKER.fullmatch(symbol.upper()):
                return 200, catalogue.preview(symbol.upper(), self._ledger(), self.info)
            case ("GET", ["v1", "instruments", symbol, "history"]) if control.TICKER.fullmatch(symbol.upper()):
                return 200, catalogue.history(symbol.upper(), self.cfg, self.daily, self.info)
            case ("GET", ["v1", ("newsletter" | "studies") as name]):
                if not self.files[name].is_file():
                    raise LookupError(name)
                return 200, read_json(self.files[name])
            case ("GET", ["v1", "jobs"]):
                return 200, {"jobs": control.jobs(self.root)[::-1][:50]}
            case ("GET", ["v1", "jobs", ident]):
                return 200, control.job(self.root, ident)
            case ("POST", ["v1", "jobs", ident, "cancel"]):
                return 200, control.cancel(self.root, ident, now)
            case ("POST", ["v1", ("era" | "ask") as kind]):
                found = control.request(self.root, kind, body, now)
                return 202, found | {"waits": control.waits(self.root, now)}
        raise LookupError("/".join(parts))


def handler(api, key):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):                     # quiet: no console under pythonw
            pass

        def _send(self, code, body):
            data = json.dumps(strict(body), ensure_ascii=False, allow_nan=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _serve(self, method):
            if not hmac.compare_digest(self.headers.get("Authorization", ""), "Bearer " + key):
                return self._send(401, {"error": "jeton absent ou faux"})
            url = urllib.parse.urlsplit(self.path)
            try:
                body = None
                if method in ("POST", "PUT"):
                    size = int(self.headers.get("Content-Length") or 0)
                    if size > MAX_BODY:
                        return self._send(413, {"error": "requête trop longue"})
                    body = json.loads(self.rfile.read(size) or b"{}")
                code, out = api.route(method, [p for p in url.path.split("/") if p],
                                      urllib.parse.parse_qs(url.query), body)
            except control.Capped as exc:
                code, out = 429, {"error": str(exc)}
            except LookupError as exc:
                code, out = 404, {"error": "introuvable : " + str(exc)}
            except ValueError as exc:                     # JSON errors included
                code, out = 400, {"error": str(exc)}
            except Exception as exc:                      # Yahoo down, a file being written
                code, out = 502, {"error": cause(exc)}
            self._send(code, out)

        def do_GET(self):
            self._serve("GET")

        def do_POST(self):
            self._serve("POST")

        def do_PUT(self):
            self._serve("PUT")
    return Handler


def main(argv=None):
    """Serve until stopped; 3 when another service holds the port."""
    parser = argparse.ArgumentParser(description="Service local de Market Intelligence (Alpha Lab)")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="dossier des données (défaut : dossier courant)")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--port", type=int)
    args = parser.parse_args(argv)
    cfg, root = load_config(args.config), args.root.resolve()
    port = args.port or cfg["control"]["port"]
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), handler(Api(root, cfg), control.token(root)))
    except OSError:
        print("ARRÊT : le port " + str(port) + " est déjà pris (service déjà lancé ?)")
        return 3
    stop = threading.Event()
    threading.Thread(target=control.work, args=(root, cfg["control"], _now, stop), daemon=True).start()
    if os.name == "nt":
        threading.Thread(target=alerts.watch, args=(root, folders_from(cfg, root, os.environ), cfg["control"], _now, stop),
                         daemon=True).start()
    print("Service MI : http://127.0.0.1:" + str(port) + " ; jeton dans control/token")
    try:
        server.serve_forever()
    finally:
        stop.set()
    return 0


if __name__ == "__main__":
    sys.exit(main())
