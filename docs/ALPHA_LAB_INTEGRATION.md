# Research-only integration with Alpha Lab / Quorum AI

**Status: later (owner's decision, 2 December 2026).** Nothing is connected today. Alpha Lab and Quorum AI are private, separate projects. This public repository does not copy their code and does not connect to their repositories.

## Architecture rule (owner's decision, 2 December 2026)

Market Intelligence (newsletter and Equity Research) is an independent business module, built to plug into Alpha Lab ATI later:

1. it has its own engine;
2. it keeps its own data, histories and reports;
3. it exposes its functions through documented interfaces (JSON files today, an API later);
4. Alpha Lab orchestrates and shows these functions;
5. other agents may read its results, each with the rights it needs;
6. no AI provider is indispensable: without one, the edition still comes out, degraded and saying so.

Order of work: stabilise the newsletter, industrialise Equity Research, common JSON formats, interfaces and API of the module, integration into Alpha Lab, then the other agents and a search from its interface. Only the first two are under way.

## What a consumer could read

`reports/YYYY-MM-DD/market_intelligence.json` holds one edition:

| Field | Content |
|---|---|
| `schema_version`, `edition.asof` | version of the schema; cutoff in ISO 8601 with offset |
| `edition.production` (0.4 and later) | pipeline, mode (complete or degraded), missing blocks with their cause |
| `markets`, `markets_ext` | value, unit, type, contract, change, status, `asof`, `source_id` |
| `quant` (0.6) | computed measures ([METHODE_QUANT.md](METHODE_QUANT.md)) |
| `summary`, `macro` | fact, interpretation or hypothesis; category decided by the code; sources |
| `risks`, `events` | three conditional risks and up to three main appointments; fewer, or none, in a degraded edition |
| `portfolio` | `inaccessible` in the daily edition |
| `quality_warnings`, `synthetic`, `research_only`, `orders_enabled` | the last two are always `true` and `false` |

Raw documents and bundles stay in the local folders `raw/` and `runs/`, with their fingerprints ([DATA_CONTRACT.md](DATA_CONTRACT.md)).

## Safe data flow

    Validated JSON of one edition
          ↓
      Private read-only ingestion
          ↓
    Time-aware historical store
          ↓
      Research features / regimes
          ↓
        Equity Desk backtesting
          ↓
      Human review, no order execution

The consumer must refuse: `synthetic = true`, a failed edition, an observation that arrives after its own backtest cutoff, an unknown source id, a portfolio whose value does not reconcile, and any payload that asks for a trading action.

## Point in time

The collection keeps observation, publication, retrieval and vintage times apart, and never rewrites a document. Two limits remain:
- some publication times are known to the day only (`published_precision: "date"`);
- Yahoo's price adjustments are those of the day of reading, so a replay of a past date can differ.

A backtest must set aside any item without a proven availability date. Nothing goes directly to an order executor. Yahoo data is for personal use and is not redistributed ([YAHOO_FINANCE.md](YAHOO_FINANCE.md)).

Possible research subjects: macro surprises, sector rotation, sensitivity to oil, currencies and rates, event volatility, dispersion between stocks. None has a proven edge until it is tested out of sample, after realistic costs.
