"""One study from end to end: data set in, dictionary of results out (the JSON of the report), without any prose.

Everything is computed from the archived documents of the bundle and the parameters of ``[equity]``; the hash of those
parameters is printed, so that two ratings are comparable only when they used the same method.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime

from .. import __version__
from . import METHOD_VERSION, backtest, capm, checks, events, rating, scores, signals, technical
from . import fundamentals as fu
from . import returns as rt
from . import valuation as va
from .dataset import fiscal_label
from .forecast import eps_consensus
from .universe import KIND_LABELS, settings

REPORT_VERSION = "equity-report-1"
YEARS = (1, 3, 5, 10)
_IDENTITY = ("longName", "fullExchangeName", "sector", "industry", "country", "currency", "financialCurrency", "website",
             "longBusinessSummary", "shortPercentOfFloat", "heldPercentInsiders")
_NOT_METHOD = ("output_dir", "raw_dir", "history_dir", "ledger_dir", "ai_calls_dir", "max_minutes", "yahoo", "prose")


def parameters_hash(cfg):
    """Short hash of the parameters that can change a figure or a rating."""
    section = {key: value for key, value in settings(cfg).items() if key not in _NOT_METHOD}
    return hashlib.sha256(json.dumps(section, sort_keys=True).encode("utf-8")).hexdigest()[:12]


# --- blocks ------------------------------------------------------------------------------------------------

def risk_block(ds):
    """Performance and risk of the share, its benchmark and its sector fund over several years."""
    own, riskfree = rt.series(ds.company.prices), ds.rate["value"] if ds.rate else 0.0
    others = [("benchmark", ds.benchmark), ("sector", ds.sector_etf)]
    out = {"performance": {y: rt.performance(own, y, riskfree) for y in YEARS},
           "var": rt.value_at_risk(own), "var99": rt.value_at_risk(own, level=0.99),
           "distribution": rt.distribution(own),
           "episodes": rt.drawdown_episodes([(r["date"], r["close"]) for r in ds.company.prices], -0.25)}
    out["performance"] = {y: row for y, row in out["performance"].items() if row}
    for name, company in others:
        if company is None:
            continue
        points = rt.series(company.prices)
        out[name] = {"performance": {y: row for y in YEARS if (row := rt.performance(points, y, riskfree))},
                     "correlation": rt.weekly_correlation(own, points)}
    return out


def peer_rows(ds, valuation):
    """Table of the peers: multiples, growth and margins, the company first."""
    rows = [{"ticker": ds.company.ticker, "name": ds.company.name, "own": True} | _peer_view(valuation["relative"]["own"])] \
        if valuation["relative"].get("own") else []
    for peer in valuation["relative"].get("peers") or []:
        rows.append({"ticker": peer["ticker"], "name": peer["name"], "own": False} | _peer_view(peer))
    return rows


def _peer_view(row):
    return {key: row.get(key) for key in ("market_value", "pe_forward", "pe_trailing", "ev_ebitda", "ev_sales", "price_book",
                                          "operating_margin", "roe", "revenue_growth", "dividend_yield")}


def chart_block(ds, valuation):
    """Series drawn in the report: closes and means of three years, drawdown and earnings multiple by week."""
    rows = ds.company.prices
    closes = [r["close"] for r in rows]
    s50, s200 = technical.sma_series(closes, 50), technical.sma_series(closes, 200)
    recent = range(max(0, len(rows) - 756), len(rows))
    peak, falls = 0.0, []
    for row in rows:
        peak = max(peak, row["close"])
        falls.append((row["date"], row["close"] / peak - 1))
    history = valuation["relative"].get("history")
    return {"price": [[rows[i]["date"], closes[i], s50[i], s200[i]] for i in recent],
            "drawdown": [list(p) for p in rt.weekly(falls)],
            "pe": [list(p) for p in rt.weekly(history["series"])] if history else []}


def _dividends(ds):
    """Dividends of the last twelve months and the yield on the last close."""
    last = [d for d in ds.dividends if rt.add_year(d["date"], 1) > ds.price_date]
    total = sum(d["value"] for d in last)
    return {"last_12m": total, "yield": total / ds.price if ds.price else None, "count": len(last)}


def _strip(valuation):
    """Valuation as stored: without the daily series of the earnings multiple (the chart holds the weekly one)."""
    out = dict(valuation)
    relative = dict(out["relative"])
    if relative.get("history"):
        relative["history"] = {key: value for key, value in relative["history"].items() if key != "series"}
    out["relative"] = relative
    return out


# --- the study ------------------------------------------------------------------------------------------------

def analyse(ds, cfg, entries=()):
    """Results of the study as of ``ds.asof``. ``entries``: ledger of the earlier ratings."""
    found = checks.run(ds, cfg)
    profile, tech, risk = fu.profile(ds.company), technical.snapshot(ds), risk_block(ds)
    valuation = va.evaluate(ds, profile, cfg)
    signs, moves = signals.evaluate(ds, profile, valuation["kind"], cfg), events.reactions(ds)
    revisions, eps = events.revisions(ds), eps_consensus(ds)
    ctx = scores.Context(ds, profile, valuation, tech, risk, signs, moves, capm.peers_operating_margin(ds), eps, revisions,
                         cfg)
    marks = scores.evaluate(ctx)
    conf = settings(cfg)["rating"]
    before = rating.previous_rating(entries, ds.company.ticker, ds.price_date, conf)
    facts = {"valuation": valuation, "scores": marks, "signs": signs, "technical": tech, "price": ds.price, "checks": found,
             "blocking": checks.blocking(found), "eps": eps, "operating_margin": profile["operating_margin"][0],
             "deterioration_max": conf["deterioration_max"]}
    decision = rating.decide(facts, cfg, before)
    if decision["rating"] != rating.NOT_RATED:
        decision["confidence"] = rating.confidence(facts, decision, cfg)
        decision["invalidation"] = rating.invalidation(facts)
    decision["horizon"] = "douze mois"
    return {"report_version": REPORT_VERSION, "method": METHOD_VERSION, "code_version": __version__,
            "parameters": parameters_hash(cfg), "ticker": ds.company.ticker, "name": ds.company.name,
            "asof": ds.asof.isoformat(), "mode": ds.mode, "region": ds.region,
            "kind": valuation["kind"], "kind_label": KIND_LABELS[valuation["kind"]],
            "price": {"value": ds.price, "date": ds.price_date, "time": ds.price_time.isoformat(),
                      "currency": ds.company.currency},
            "identity": {key: ds.company.sheet.get(key) for key in _IDENTITY},
            "fiscal": {"last": profile["fiscal_years"][0], "current": profile["fiscal_years"][1],
                       "label": fiscal_label(profile["fiscal_years"][0]) if profile["fiscal_years"][0] else None,
                       "reporting_months": profile["reporting_months"]},
            "checks": found, "missing": ds.missing, "fundamentals": profile, "dividends": _dividends(ds), "signs": signs,
            "valuation": _strip(valuation), "peers": {"origin": ds.peers_origin, "rows": peer_rows(ds, valuation)},
            "consensus": {"eps": eps, "revisions": revisions, "recommendations": events.recommendations(ds),
                          "targets": _targets(ds)},
            "technical": tech, "risk": risk, "events": {"reactions": moves, "summary": events.summary(moves),
                                                        "next": events.next_announcement(ds)},
            "backtest": backtest.study(ds), "scores": marks, "rating": decision, "charts": chart_block(ds, valuation),
            "benchmark": {"ticker": ds.benchmark.ticker if ds.benchmark else None, "label": ds.benchmark_label},
            "sector_etf": {"ticker": ds.sector_etf.ticker} if ds.sector_etf else None,
            "rate": ds.rate, "documents": ds.bundle.get("documents") or [], "library": ds.bundle.get("library")}


def _targets(ds):
    """Analysts' price targets of the sheet: printed as information, never used."""
    sheet = ds.company.sheet
    return {"mean": sheet.get("targetMeanPrice"), "low": sheet.get("targetLowPrice"), "high": sheet.get("targetHighPrice"),
            "count": sheet.get("numberOfAnalystOpinions")}


def ledger_entry(report, now):
    """Line of the ledger for a report; None when the study is not a real, dated rating."""
    decision, fair = report["rating"], report["valuation"]["fair"]
    if decision["rating"] == rating.NOT_RATED or report["mode"] != "live":
        return None
    return {"ticker": report["ticker"], "name": report["name"], "rating": decision["rating"],
            "confidence": decision["confidence"]["level"], "price": report["price"]["value"],
            "price_date": report["price"]["date"], "price_time": report["price"]["time"],
            "currency": report["price"]["currency"], "fair_low": fair["low"], "fair_central": fair["central"],
            "fair_high": fair["high"], "expected_return": decision["expected_return"],
            "required_return": decision["required_return"], "buy_below": decision["levels"]["buy_below"],
            "sell_above": decision["levels"]["sell_above"], "benchmark": report["benchmark"]["ticker"],
            "sector_etf": (report["sector_etf"] or {}).get("ticker"), "method": report["method"],
            "parameters": report["parameters"], "recorded_at": now.isoformat(timespec="seconds"),
            "horizon": decision["horizon"]}


def produced(report, now):
    """Stamp of the production of the report."""
    return report | {"produced_at": now.isoformat(timespec="seconds"),
                     "delay_days": (now.date() - datetime.fromisoformat(report["price"]["time"]).date()).days}
