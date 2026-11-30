# Architecture — Friday web research method

## Operating model

The active Market Intelligence workflow is the manual web-research process documented in [METHODE_WEB_DU_VENDREDI.md](METHODE_WEB_DU_VENDREDI.md) and enforced by [the public prompt](../prompts/market_intelligence_fr.md).

    Assistant web search + browser
                |
      Open public source pages
                |
      Evidence log + exact URLs
                |
      Cross-check / timestamp / status
                |
      Facts vs attributed explanations vs hypotheses
                |
      Structured JSON snapshot
                |
      Deterministic validation gate
                |
      A4 PDF + JSON
                |
      Research-only downstream use

The assistant uses only the ordinary web search and browser capabilities available in its session. This repository does not reproduce those browser capabilities or access hidden model internals.

## What the code does

- Creates a dated blank research workspace (standard-library Python only).
- Validates a structured snapshot supplied by the assistant/researcher.
- Checks source references, ISO timestamps, cutoff, market statuses, risks/events and portfolio status.
- Calculates portfolio weights/reconciliation only when a current, dated and authorized snapshot is explicitly supplied.
- Generates PDF and JSON from the validated report.

## What the code does not do

- It does not fetch market quotes, macro releases or news.
- It does not call FRED, SEC, Reuters or other external data APIs.
- It does not scrape pages, bypass paywalls or access licensed feeds.
- It does not connect to IBKR or any broker.
- It does not place orders or execute portfolio actions.
- It does not schedule or distribute daily reports by itself.

## Non-negotiable controls

- Market observations must be dated, source-linked and no later than the report cutoff.
- Unavailable values remain null and explicitly marked unavailable.
- Distinguish close, fixing, reference, intraday and delayed observations.
- Explanations must be attributed; hypotheses must be conditional.
- Never use old holdings as current positions.
- Do not expose account identifiers, tokens, cookies or private financial records.
- No trading actions.

## Run

```bash
python tools/new_research_workspace.py --date YYYY-MM-DD
python -m unittest discover -s tests -v
python -m market_intelligence.cli --input research/YYYY-MM-DD/snapshot.json --out reports/YYYY-MM-DD
```

The workspace script creates templates only. It performs no network requests. The report is only as reliable as the evidence entered into the snapshot.
