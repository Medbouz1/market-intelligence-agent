# MIA: newsletter and equity research

MIA (Market Intelligence Agent) is an open-source Python engine. One command produces one daily market newsletter in French, with data stopped at 8:00 a.m. Paris time. The repository also holds a written method for the detailed analysis of one stock ([`equity_research/`](equity_research/README.md)).

It is a personal research tool: no advice in the newsletter, no order, no broker connection. French version of this page: [README_FR.md](README_FR.md).

## What it does

| Layer | Who | Work |
|---|---|---|
| 1. Collection and checks | Python | Reads official free sources and Yahoo Finance (through the yfinance library). Archives every document under its SHA-256. Keeps a market observation or an official statistic only with the extract that proves it. |
| 2. Calculations | Python | Changes, surprises, yield curves, sector rotation, market breadth, volatility, correlations, market regime. No AI computes a figure. |
| 3. Causes and writing | a Claude session of the owner's subscription | Answers two written orders through files: why markets moved (dated public pages, word-for-word extracts), then the texts. The code checks every element and removes what it cannot prove. |

The code decides the category of each published fact: established, statement (attributed to its author) or expectation. A rumour is never published. A hypothesis is always labelled as one.

This is the CLOUD mode: no API key, no API cost. Without AI the same command still produces an edition, marked as degraded. A HYBRID mode with local models comes later. API providers exist in the code and are off.

## Install (Python 3.11 or later)

```bash
git clone https://github.com/Medbouz1/market-intelligence-agent.git
cd market-intelligence-agent
python -m venv .venv
# activate the environment, then:
python -m pip install -e ".[market]"
```

The `market` extra adds yfinance. Without it, the Yahoo collector fails with a clear message and the edition comes out degraded. The `ai` extra (SDKs of API providers) is not needed. On a Windows console, set `PYTHONUTF8=1`.

## One command

```bash
market-intelligence-run --config deploy/cloud.toml
```

Nine stages: collect, normalise, research, check the data, analyse, write, final check, render, record. Each one is saved, so running the command again resumes where it stopped. It never starts before the cutoff.

| Exit code | Meaning |
|---|---|
| 0 | edition finished, complete or degraded (or already finished) |
| 1 | edition failed: nothing is published, a diagnosis is written |
| 2 | wrong arguments, unreadable configuration, or cutoff not reached yet |
| 3 | another run is using the same data folder |
| 10 | waiting for the answer of the Claude session: read `INDEX.md`, answer, run the same command again |

`--no-ai` produces the edition without any text. Everything the operator needs (the day, the folders, reruns, failures) is in [docs/OPERATIONS.md](docs/OPERATIONS.md) (French). The template of the scheduled task is in [deploy/](deploy/README.md).

## Outputs

`reports/YYYY-MM-DD/` receives `market_intelligence.pdf`, `.md` (same content as text) and `.json` (full data, sources and warnings). Set `MI_DELIVER_DIR` to also copy the PDF and the text to another folder.

The report has six parts: dashboard, macro, cross-asset, risks and scenarios, sectors with stocks and portfolio, agenda with sources and limits. The PDF aims at 10 to 12 pages.

An edition is **complete**, **degraded** (a banner on page 1 names what is missing, part 6 gives the causes) or **failed** (no report). A missing value is shown as missing and never replaced.

All working folders stay out of git: `raw/`, `runs/`, `reports/`, `history/`, `ledger/`, `ai_calls/`, `research/`.

## Limits

- **Data rights.** Yahoo data is for personal use: no redistribution, and nothing this engine collects from Yahoo goes into git. Yahoo's terms forbid automated collection without permission: the owner accepts that risk for personal use only. A licence must be bought before any commercial publication. The Bank of England curves are read under personal, non-commercial terms. See [docs/YAHOO_FINANCE.md](docs/YAHOO_FINANCE.md) and [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md).
- **Never used:** paid sources (subscription, paid key or tier, licence to buy); bypass of a paywall, captcha or block. Free keys are allowed; none is used yet. Some free sites forbid robots or AI in their terms: [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md) reports them, and reading those sites is the owner's decision, for personal use.
- **Not collected today:** US credit spreads (shown through bond ETFs, and labelled so), CSI 300, OAT-Bund and BTP-Bund spreads, MOVE, VSTOXX, CDS indices. Yahoo's calendar held no consensus when it was checked (2 December 2026): one appears only when the research finds a dated page.
- **Not in the daily run:** scheduling, notifications, deletion of old files. The server files are written and have never been run.
- **Track record.** One complete edition was produced in CLOUD mode, on the development machine, on 2 December 2026. A series of unattended editions has not been measured yet.

## Other commands

| Command | Use |
|---|---|
| `market-intelligence --input snapshot.json --out reports/…` | former path: manual editions, demos, old snapshots (schemas 0.1 to 0.6) |
| `market-intelligence-collect` | official collectors alone (no Yahoo), for checks |
| `market-intelligence-history import` or `show` | local price history |
| `market-intelligence-eval` | due forecasts and their scores |
| `python -m market_intelligence.quant …` | prints the computed block of an archived edition |

A snapshot is the JSON file that holds one edition. Tests: `python -m unittest discover -s tests` (no network, no key).

## Documents

| Subject | Where |
|---|---|
| Daily operation | [docs/OPERATIONS.md](docs/OPERATIONS.md), [deploy/README.md](deploy/README.md) |
| Architecture, data formats, modules | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/DATA_CONTRACT.md](docs/DATA_CONTRACT.md), [docs/DOCUMENTATION_TECHNIQUE.md](docs/DOCUMENTATION_TECHNIQUE.md), [docs/TECH_STACK.md](docs/TECH_STACK.md) |
| Sources | [SOURCES_REGISTRY.md](SOURCES_REGISTRY.md), [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md), [docs/YAHOO_FINANCE.md](docs/YAHOO_FINANCE.md), [docs/COLLECTE_AUTOMATISEE.md](docs/COLLECTE_AUTOMATISEE.md) |
| Methods | [editorial](docs/METHODE_WEB_DU_VENDREDI.md), [analysis](docs/METHODOLOGIE_ANALYSE.md), [calculations](docs/METHODE_QUANT.md), [learning](docs/LEARNING_METHODOLOGY.md), [checklist](docs/QUALITY_CHECKLIST.md) |
| AI layer and costs | [docs/AI_PROVIDER_INTERFACE.md](docs/AI_PROVIDER_INTERFACE.md), [docs/COST_CONTROL.md](docs/COST_CONTROL.md) |
| Former path (manual edition) | [prompts/market_intelligence_fr.md](prompts/market_intelligence_fr.md) |
| Plan and history | [ROADMAP.md](ROADMAP.md), [docs/DEVELOPMENT_ROADMAP.md](docs/DEVELOPMENT_ROADMAP.md), [CHANGELOG.md](CHANGELOG.md) |
| Security, contributing | [docs/SECURITY.md](docs/SECURITY.md), [CONTRIBUTING.md](CONTRIBUTING.md) |

Equity research keeps a BUY / HOLD / SELL conclusion as the output of a written method, never as personalised advice.

MIT licensed. The lists of index members in `src/market_intelligence/data/` come from Wikipedia (CC BY-SA 4.0).
