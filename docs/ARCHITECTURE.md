# Architecture — Friday web research method

## Operating model

The active Market Intelligence workflow is the manual web-research process documented in [METHODE_WEB_DU_VENDREDI.md](METHODE_WEB_DU_VENDREDI.md) and enforced by [the public prompt](../prompts/market_intelligence_fr.md).

    Assistant web search + browser
                |
      Open public source pages
                |
      Evidence log + exact URLs + collection log (failures included)
                |
      Cross-check / timestamp / status / origin of each source
                |
      Facts vs attributed explanations vs hypotheses
                |
      Structured JSON snapshot (schema 0.3)
                |
      Deterministic validation gate
                |
      Deterministic analysis (confidence, surprises, spreads, regime, co-movements, indicators, exposures)
                |
      JSON + text edition and A4 PDF (six parts)
                |
      Local history and forecast ledger (real 0.3 editions only, outside git)
                |
      Research-only downstream use

The assistant uses only the ordinary web search and browser capabilities available in its session. This repository does not reproduce those browser capabilities or access hidden model internals.

The five code stages (collection, validation, analysis, generation, evaluation), the 0.3 schema field by field and the public functions are described in [DOCUMENTATION_TECHNIQUE.md](DOCUMENTATION_TECHNIQUE.md) (French). The target contract is [ARCHITECTURE_CIBLE.md](ARCHITECTURE_CIBLE.md).

## What the code does

- Creates a dated blank research workspace (standard-library Python only): a schema 0.3 snapshot template and a research log; it refuses to overwrite an existing workspace unless `--force` is given, and then keeps a dated copy first.
- Validates a structured snapshot supplied by the assistant/researcher (schemas 0.1, 0.2 and 0.3; older editions still validate and render).
- Checks source references, ISO timestamps, cutoff, market statuses, risks/events and portfolio status.
- In schema 0.3, also checks the provenance of each source and market value (publication, retrieval and observation times, read mode, origin and independence of origins, verification status, data type, contract month, extract), the point-in-time rule at the cutoff, the collection log, macro releases with consensus, extended markets, cross-asset readings, three-path scenarios and their probabilities, sectors, market hypotheses, resolutions of past forecasts and a supplied portfolio statement.
- Computes, never takes from the snapshot: confidence level and data class, macro surprises and period changes, configured rate spreads, a descriptive market regime, configured co-movements (with a correlation on the local history when it is long enough), technical indicators cut at the edition cutoff, portfolio exposures with sourced currency rates.
- Calculates portfolio weights/reconciliation only when a current, dated and authorized snapshot is explicitly supplied.
- Generates JSON and, from one presentation model, a six-part text edition and a six-part A4 PDF (page 1 is the dashboard, with the data cutoff, the collection window and the generation time).
- For a real 0.3 edition, appends checked market values to the local price history (`history/`) and scenarios, market hypotheses and resolutions to the forecast ledger (`ledger/`), idempotently.
- Scores resolved forecasts (Brier, log-loss, hit rate, calibration) and measures hypothetical returns of market hypotheses, reported as conclusive only from a minimum sample (20 by default).

## What the code does not do

- It does not fetch market quotes, macro releases, consensus or news.
- It does not call FRED, SEC, Reuters or other external data APIs.
- It does not scrape pages, bypass paywalls or access licensed feeds.
- It does not connect to IBKR or any broker.
- It does not place orders or execute portfolio actions.
- It does not recommend buying or selling; market hypotheses are labelled as such.
- It does not guess outcomes of past forecasts: resolutions come from the snapshot, with sources.
- It does not schedule or distribute daily reports by itself.

## Non-negotiable controls

- Market observations must be dated, source-linked and no later than the report cutoff.
- Unavailable values remain null and explicitly marked unavailable.
- Distinguish close, fixing, reference, intraday and delayed observations.
- Explanations must be attributed; hypotheses must be conditional.
- Never use old holdings as current positions.
- Do not expose account identifiers, tokens, cookies or private financial records.
- No trading actions.
- A source published after the cutoff may not support a market value, a fact, an analysis or a realised value.
- Two sources of the same origin are not independent; a value is "confirmed" only by an official source or two independent origins.
- No invented consensus or probability; probabilities are all or none, integers, summing to 100, each justified.
- Real editions, price history and the forecast ledger stay outside git (`research/`, `history/`, `ledger/` are in `.gitignore`).

## Run

```bash
python tools/new_research_workspace.py --date YYYY-MM-DD [--budget-pages 60] [--force]
market-intelligence-eval --date YYYY-MM-DD
python -m unittest discover -s tests -v
python -m market_intelligence.cli --input research/YYYY-MM-DD/snapshot.json --out reports/YYYY-MM-DD
```

`market-intelligence` (installed script, same as `python -m market_intelligence.cli`) also accepts `--allow-synthetic`, `--config FILE.toml`, `--history-dir DIR`, `--ledger-dir DIR` and `--no-record`. The history is managed with `market-intelligence-history import` and `market-intelligence-history show`.

The workspace script creates templates only. It performs no network requests. The report is only as reliable as the evidence entered into the snapshot.
