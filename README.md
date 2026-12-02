# Market Intelligence Agent

**Open-source workflow for French-language macro-financial briefings using ordinary web research, followed by deterministic validation, analysis and A4 PDF/JSON/text generation — plus, on request, a detailed single-stock analysis ([`equity_research/`](equity_research/)).**

This is a public, reproducible reference implementation. It is not an export of ChatGPT's hidden instructions, private reasoning or proprietary search internals.

## Active workflow

The daily process is documented in:
- [Friday 27 November web research method](docs/METHODE_WEB_DU_VENDREDI.md)
- [Operational French prompt](prompts/market_intelligence_fr.md)
- [French setup guide](README_FR.md)
- [Permanent source registry](SOURCES_REGISTRY.md)
- [Technical documentation (French)](docs/DOCUMENTATION_TECHNIQUE.md)
- Target architecture (QUORUM AI, French): [architecture](docs/ARCHITECTURE.md), [tech stack](docs/TECH_STACK.md), [data contract](docs/DATA_CONTRACT.md), [AI providers](docs/AI_PROVIDER_INTERFACE.md), [data sources](docs/DATA_SOURCES.md), [cost control](docs/COST_CONTROL.md), [operations](docs/OPERATIONS.md), [learning](docs/LEARNING_METHODOLOGY.md), [development roadmap](docs/DEVELOPMENT_ROADMAP.md), [changelog](CHANGELOG.md)

The assistant performs targeted web searches, opens public pages, verifies timestamps and source status, cross-checks figures, attributes explanations and separates facts from hypotheses.

**No FRED/SEC/Reuters APIs, API keys, extra accounts, subscriptions or connectors are required or used by this workflow.** No scraping or paywall bypass. No IBKR access. No trading orders. No buy or sell recommendations.

## Setup (Python 3.11+)

```bash
git clone https://github.com/Medbouz1/market-intelligence-agent.git
cd market-intelligence-agent
python -m venv .venv
# Activate the environment, then:
python -m pip install -e .
python tools/new_research_workspace.py --date YYYY-MM-DD
```

The workspace generator uses only the Python standard library. It creates a blank research log and a schema 0.3 JSON snapshot template; it does not fetch prices, news or macro data. It refuses to overwrite an existing workspace; `--force` replaces the files after keeping a dated copy, and `--budget-pages N` sets the research budget. The draft snapshot is marked `synthetic=true` and the CLI blocks publication until the assistant has completed and verified real research and the field is changed to `false`.

After the assistant has completed web research and populated the snapshot:

```bash
python -m unittest discover -s tests -v
market-intelligence --input research/YYYY-MM-DD/snapshot.json --out reports/YYYY-MM-DD
```

(`python -m market_intelligence.cli` is equivalent.) The CLI validates the supplied snapshot and writes `market_intelligence.json`, `market_intelligence.md` (text edition) and `market_intelligence.pdf`. It is not a live market-data collector.

CLI options:
- `--allow-synthetic`: render a fictitious edition (demos and tests only; never recorded);
- `--config FILE.toml`: configuration merged over the packaged defaults (also `MI_CONFIG`);
- `--history-dir DIR`, `--ledger-dir DIR`: local price history and forecast ledger folders (default: `history/` and `ledger/`);
- `--no-record`: do not feed the history or the ledger.

For a real (non-synthetic) schema 0.3 edition, the CLI then appends the checked market values to the local history and the scenarios, market hypotheses and resolutions to the forecast ledger. Both writes are idempotent. `generated_at` and `code_version` are set by the CLI, never typed in the snapshot.

Two more commands, also without network access:

```bash
market-intelligence-history import --instrument "UST 10Y" --csv my_closes.csv   # user CSV: date,close[,high,low,volume]
market-intelligence-history show --instrument "UST 10Y" [--until YYYY-MM-DD]     # history summary and indicators
market-intelligence-eval --date YYYY-MM-DD                                       # due forecasts, scores, market hypotheses
```

## Local folders outside git

| Folder | Content | Written by |
|---|---|---|
| `research/` | dated snapshots and research logs of real editions | the assistant, from `tools/new_research_workspace.py` templates |
| `reports/` | generated JSON, text and PDF reports | `market-intelligence` |
| `history/` | one CSV per instrument (local price history) | `market-intelligence` (real 0.3 editions) and `market-intelligence-history import` |
| `ledger/` | `forecasts.jsonl`, `hypotheses.jsonl`, `resolutions.jsonl` | `market-intelligence` (real 0.3 editions) |

All four are listed in `.gitignore`: real editions, price history and the forecast ledger are never published in this repository.

## Report structure

1. Executive summary.
2. S&P 500, Nasdaq 100, CAC 40, EURO STOXX 50, U.S. Treasury 2Y/10Y, German Bund 2Y/10Y, EUR/USD, gold, Brent and WTI.
3. Macro and financial analysis with facts, attributed explanations and hypotheses separated.
4. Three major risks and conditional scenarios.
5. Three upcoming events with verified dates, times and time zones.
6. Sources actually consulted.
7. IBKR portfolio impact — inaccessible by default; no broker connection.

The report (text edition and A4 PDF, built from one presentation model) places these seven sections in six parts: 1. Dashboard, 2. Macro intelligence, 3. Cross-asset analysis, 4. Risks and scenarios, 5. Sectors, names and portfolio, 6. Agenda, sources and limits. This holds for 0.1, 0.2 and 0.3 snapshots; absent blocks are omitted, unavailable ones are stated in one line, never filled in. In the PDF, part 1 is page 1 (banner with the data cutoff, the collection window and the generation time), and later parts start on a new page when little space is left.

## Implemented

- Dated blank research workspace generator (schema 0.3 template, no overwrite without `--force`).
- Snapshot validation for schemas 0.1, 0.2 and 0.3 (older editions still validate and render).
- Schema 0.3 provenance rules: publication, retrieval and observation times, read mode, origin of each source and independence of origins, verification status, data type and contract month, point-in-time rule at the cutoff, collection log with failures. Confidence level and data class are computed, never typed.
- Macro releases: consensus, previous and revised values; surprise and period change computed separately.
- Cross-asset: optional extended universe (`markets_ext`), configured spreads, a descriptive market-regime rule, configured co-movements with a correlation on local history when it is long enough, and cross-asset readings checked for causal or affirmative wording.
- Risks with three scenarios (central, favourable, adverse) and probability discipline: all or none, integers summing to 100, each justified. These rules apply as soon as one risk carries a `scenarios` block.
- Sectors of interest and market hypotheses (or an explicit "none"), always labelled as hypotheses, never recommendations.
- No-recommendation guard on written texts, extended to the 0.3 blocks.
- Portfolio analysis only for a newly supplied, dated statement: maximum age, currency conversion with sourced rates, exposures, top-5 and HHI concentration, rate sensitivity when durations are given, links with scenario assets.
- Local price history (CSV per instrument), user CSV import, series breaks, descriptive technical indicators (moving averages, RSI, MACD, ATR, volatility, momentum, 20-day high and low) only when the history is long enough, cut at the edition cutoff.
- Forecast ledger: recording, resolutions with sources, Brier score, log-loss, hit rate and calibration, hypothetical returns of market hypotheses; measures are reported as conclusive only from 20 resolved cases (configurable).
- Text edition and A4 PDF in six parts; JSON report with `provenance` and `analytics` blocks.
- Configuration file (`default_config.toml`) with deep-merged overrides.
- Unit tests and GitHub Actions test workflow.

## Not implemented

- Automatic market-data or news collection.
- Browser/search automation inside this repository.
- Broker integration or IBKR access.
- Automatic daily scheduling or distribution.

See [ROADMAP.md](ROADMAP.md).

## Detailed single-stock analysis (`equity_research/`)

[`equity_research/`](equity_research/) holds the institutional single-stock research method imported on 30 November 2026, with its history, from the former `equity-research-method` repository: fundamentals, valuation (multiples and three-scenario DCF), technical analysis, risk statistics, cycles, look-ahead-free backtests, 6/12-month scenarios and a BUY/HOLD/SELL conclusion. Reference example: [NVIDIA (NVDA), November 2026](equity_research/examples/NVDA_2026-11/).

It is separate from the daily briefing: like the NVDA example, it collects its data with the yfinance library (Yahoo Finance), while the daily briefing keeps the web research method above. See [equity_research/README.md](equity_research/README.md) and [equity_research/METHODOLOGY.md](equity_research/METHODOLOGY.md).

## Principles

**No invented numbers, consensus or probabilities. No unsourced causality. No stale holdings presented as current. No secrets. No orders. No recommendations in the daily briefing.**

MIT licensed. See [SECURITY.md](docs/SECURITY.md).
