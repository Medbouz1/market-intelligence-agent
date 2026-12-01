# Market Intelligence Agent

**Open-source workflow for French-language macro-financial briefings using ordinary web research, followed by deterministic validation and A4 PDF/JSON generation — plus, on request, a detailed single-stock analysis ([`equity_research/`](equity_research/)).**

This is a public, reproducible reference implementation. It is not an export of ChatGPT's hidden instructions, private reasoning or proprietary search internals.

## Active workflow

The daily process is documented in:
- [Friday 27 November web research method](docs/METHODE_WEB_DU_VENDREDI.md)
- [Operational French prompt](prompts/market_intelligence_fr.md)
- [French setup guide](README_FR.md)
- [Permanent source registry](SOURCES_REGISTRY.md)

The assistant performs targeted web searches, opens public pages, verifies timestamps and source status, cross-checks figures, attributes explanations and separates facts from hypotheses.

**No FRED/SEC/Reuters APIs, API keys, extra accounts, subscriptions or connectors are required or used by this workflow.** No scraping or paywall bypass. No IBKR access. No trading orders.

## Setup (Python 3.11+)

```bash
git clone https://github.com/Medbouz1/market-intelligence-agent.git
cd market-intelligence-agent
python -m venv .venv
# Activate the environment, then:
python -m pip install -e .
python tools/new_research_workspace.py --date YYYY-MM-DD
```

The workspace generator uses only the Python standard library. It creates a blank research log and JSON snapshot template; it does not fetch prices, news or macro data. The draft snapshot is marked `synthetic=true` and the CLI blocks publication until the assistant has completed and verified real research and the field is changed to `false`.

After the assistant has completed web research and populated the snapshot:

```bash
python -m unittest discover -s tests -v
python -m market_intelligence.cli --input research/YYYY-MM-DD/snapshot.json --out reports/YYYY-MM-DD
```

The CLI validates the supplied snapshot and creates a PDF and JSON. It is not a live market-data collector.
With a 0.2 snapshot, the PDF opens with a one-page visual summary (colour-coded tiles with arrows and signs, market weather, key event of the day, names to watch), and the CLI also writes the text edition `market_intelligence.md` from the same data.

## Report structure

1. Executive summary.
2. S&P 500, Nasdaq 100, CAC 40, EURO STOXX 50, U.S. Treasury 2Y/10Y, German Bund 2Y/10Y, EUR/USD, gold, Brent and WTI.
3. Macro and financial analysis with facts, attributed explanations and hypotheses separated.
4. Three major risks and conditional scenarios.
5. Three upcoming events with verified dates, times and time zones.
6. Sources actually consulted.
7. IBKR portfolio impact — inaccessible by default; no broker connection.

## Implemented

- Dated blank research workspace generator.
- Snapshot validation and provenance checks.
- Portfolio reconciliation only for a newly supplied, dated and authorized snapshot.
- A4 PDF and JSON generation.
- Unit tests and GitHub Actions test workflow.

## Not implemented

- Automatic market-data or news collection.
- Browser/search automation inside this repository.
- Broker integration or IBKR access.
- Automatic daily scheduling or distribution.

## Detailed single-stock analysis (`equity_research/`)

[`equity_research/`](equity_research/) holds the institutional single-stock research method imported on 30 November 2026, with its history, from the former `equity-research-method` repository: fundamentals, valuation (multiples and three-scenario DCF), technical analysis, risk statistics, cycles, look-ahead-free backtests, 6/12-month scenarios and a BUY/HOLD/SELL conclusion. Reference example: [NVIDIA (NVDA), November 2026](equity_research/examples/NVDA_2026-11/).

It is separate from the daily briefing: like the NVDA example, it collects its data with the yfinance library (Yahoo Finance), while the daily briefing keeps the web research method above. See [equity_research/README.md](equity_research/README.md) and [equity_research/METHODOLOGY.md](equity_research/METHODOLOGY.md).

## Principles

**No invented numbers. No unsourced causality. No stale holdings presented as current. No secrets. No orders.**

MIT licensed. See [SECURITY.md](docs/SECURITY.md).
