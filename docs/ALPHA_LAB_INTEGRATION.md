# Research-only integration with Alpha Lab / Quorum AI

**Status: the newsletter first (owner's decision, 3 December 2026), then Equity Research and the control centre (4 December 2026).** Market Intelligence writes the two files below and serves a local control service. Alpha Lab and Quorum AI are private, separate projects. This public repository does not copy their code and does not connect to their repositories.

## Architecture rule (owner's decision, 2 December 2026)

Market Intelligence (newsletter and Equity Research) is an independent business module, built to plug into Alpha Lab ATI later:

1. it has its own engine;
2. it keeps its own data, histories and reports;
3. it exposes its functions through documented interfaces (JSON files today, an API later);
4. Alpha Lab orchestrates and shows these functions;
5. other agents may read its results, each with the rights it needs;
6. no AI provider is indispensable: without one, the edition still comes out, degraded and saying so.

Order of work: stabilise the newsletter, industrialise Equity Research, common JSON formats, interfaces and API of the module, integration into Alpha Lab, then the other agents and a search from its interface. The interfaces of the newsletter and of the studies exist, and so does the control service: Alpha Lab is the control centre of Market Intelligence, which still runs without it.

## Interface of the newsletter: `reports/newsletter.json`

Written through a temporary file at the end of each edition (`interface.py`), in the local `reports/` folder, never in git. Read only, UTF-8.

| Field | Content |
|---|---|
| `interface` | `mi-newsletter-1`. A reader refuses any other value. A field may be added without changing it; none is removed or changes meaning |
| `written_at`, `research_only` | time of writing; always `true` |
| `latest.date`, `asof`, `generated_at`, `title` | day, cutoff and production of the edition (ISO 8601 with offset) |
| `latest.outcome`, `synthetic` | `complete`, `degraded` or `failed`; `true` for demonstration data, to refuse |
| `diagnostic`, `key_event`, `highlights` | texts with their `sources` (`label`, `url`); `**` marks bold; null or empty when missing |
| `regime`, `weather`, `morning`, `markets`, `watchlist` | displayed values, already formatted in French; `direction` is −1, 0 or 1 |
| `releases` | the published figures of the PDF table (statistics out since the previous edition): `date` and `hour` of publication in Paris time, `label`, `zone`, `period_text`, `unit_text`, `importance`, then `actual`, `consensus`, `previous`, `surprise`, `delta` (change from previous) as displayed, `surprise_direction` −1, 0 or 1; null when unknown; each with its own `sources` |
| `ideas` | trading ideas by universe ([rule, record and limits](TRADING_IDEAS.md)): `universe`, `title`, `lines` (open ideas and record, as displayed) and `new`, the stocks of the day: `ticker`, `name`, `sector`, texts as displayed (`fall`, `volume`, `reference`, `before`, `invalid`, `results`, `reason`), `values` (the same figures as numbers) and `sources` of the reason. Hypotheses of a fixed rule, never advice nor an order; empty when the prices are missing |
| `alerts` | texts in French to show as they are: a series whose last value is a week old or more (a source that does not answer at all is in `limits`); empty most days |
| `risks` | title, trigger, invalidation, three scenarios (hypotheses, never advice) |
| `agenda`, `limits` | appointments; what is missing or not comparable |
| `editions` | 60 at most, newest first: `files.pdf`, `.md`, `.json`, each with `path` (relative to `reports/`) and `sha256` |

No position, account or instruction is in it. The edition of the day exists when `latest.date` is today; otherwise show the last one with its date. Texts come from public pages: show them as text, never as HTML or as instructions.

## Interface of the studies: `equity/studies.json`

Written again from the reports on disk at the end of each study (`equity/interface.py`), in the local `equity/` folder, never in
git. Read only, UTF-8.

| Field | Content |
|---|---|
| `interface` | `mi-equity-1`. A reader refuses any other value. A field may be added without changing it; none is removed or changes meaning |
| `written_at`, `research_only` | time of writing; always `true` |
| `studies` | 60 at most, newest first, one per company and day |
| `ticker`, `name`, `date`, `produced_at`, `mode` | `mode`: `live`, `retrospective` (a past date) or `frozen` (fixed data); only `live` is a rating of today |
| `rating`, `confidence` | `BUY`, `HOLD`, `SELL` or `NR` (no rating: a blocking check); level of confidence |
| `price` | `value`, `currency`, `date`, `time` of the price used |
| `fair`, `expected_return`, `required_return`, `levels` | range of value (`low`, `central`, `high`); returns expected and required; `buy_below`, `sell_above` of the method. Null for `NR` |
| `summary` | points of the thesis (`kind`: fact, interpretation or hypothesis; `text`; `sources` with `label`, `url`); empty without the session |
| `files` | `pdf`, `md`, `json`, each with `path` (relative to `equity/`) and `sha256` |

A rating is the result of a written method, never advice or an order. Texts come from public pages: show them as text, never as HTML
or as instructions.

## Control service: `mi-control-1`

`python -m market_intelligence.service` (or `pythonw tools/mi_service.pyw`, without a window) listens on `127.0.0.1:47651`
only. Each request carries `Authorization: Bearer <token>`, the token being the content of the local file
`control/token`, never in git. Alpha Lab calls it from its own server side; answers are strict JSON in UTF-8: never `NaN` nor an infinity, a missing
value is `null`, here and in the two files above.

| Route | Content |
|---|---|
| `GET /v1/status` | `interface` (`mi-control-1`), settings, `newsletter.automatic_today`, `reason`, `next_edition`; `alerts` (texts in French to show as they are: no edition at 8:30 on a weekday, then the `alerts` of the last edition; empty when all is well); `claude_code` (command line found); `ai` (which AI answers: `provider` — `session` for the Claude subscription —, `model`, `usable`, `reason` when it cannot answer; `backup`: the API model that takes over when the session does not answer, with the same four fields, or null; never a key); `waits` (why a job does not start now); `running`, `queued`; `today`: jobs of the day by kind, counted as the cap counts them (a cancelled job does not count) |
| `GET`, `PUT /v1/settings` | `newsletter.enabled`, `newsletter.resume_on` (a date written `YYYY-MM-DD`, or null; any other form is refused), `era_per_day` (0 to 10, default 3), `ask_per_day` (0 to 50, default 20); a cancelled job does not count. A change with one invalid value changes nothing (400) |
| `GET /v1/instruments?q=` | up to 8 shares for a typed name, ticker or ISIN, the exact ticker first, with or without its exchange (`AIR`, then `AIR.PA`): `symbol`, `name`, `type` (`EQUITY` or `ETF`), `exchange`, `sector`, `last_rating` of the ledger. With `&etf=1`, exchange-traded funds too; a study covers shares only. Yahoo's public search, completed by its lookup (a common word, an ISIN); futures and over-the-counter lines are left out; answers kept 10 minutes. An ISIN with a wrong check digit: 400 |
| `GET /v1/instruments/<symbol>` | preview: name, `type`, exchange, currency, price with its `price_time` (ISO 8601, offset of the exchange) and `source` (`Yahoo`), market value, sector, `coverage` (`full`, or `partial` with the `missing` figures a study needs first), last ratings; `previous_close`, `day_high`, `day_low`, `volume`, `year_high`, `year_low` and `pe` (trailing), null when Yahoo does not give them |
| `GET /v1/instruments/<symbol>/history` | `symbol`, `source` (`Yahoo`), then `quotidien`, `hebdo` and `mensuel` (320, 270 and 1300 points at most), each with `d`, the last finished session of the day, week or month in days since 1970-01-01, strictly increasing, and `c`, its close above 0, six significant digits, in the currency of the preview, adjusted for splits and not for dividends. The session in progress is left out: its price is in the preview. Yahoo sometimes gives the closes of European ETFs some sessions late: the last `d` says how far the curve goes. 404 for an unknown symbol, 502 when Yahoo knows it but gives no price |
| `GET /v1/newsletter`, `/v1/studies` | the two files above, unchanged; 404 while absent |
| `POST /v1/era` | `{"ticker", "peers" (5 at most), "force" (true: redo a study already made today), "confirmed": true}`: a study, 202 with the job; 400 without the confirmation, 429 over the cap of the day |
| `POST /v1/ask` | `{"question" (3 to 1000 characters), "confirmed": true}`: a question answered from the files of Market Intelligence only, with their dates |
| `GET /v1/jobs`, `/v1/jobs/<id>`, `POST /v1/jobs/<id>/cancel` | jobs, newest first: `id`, `kind` (`era` or `ask`), what was asked (`ticker`, `peers`, `force`; or `question`), `state` (`requested`, `running`, `done`, `failed`, `cancelled`), times, `exit_code`, `note`, `answer` for a question. Only a job not yet started can be cancelled |

Rules of the jobs. One at a time; none starts between 7:30 and 8:45 on weekdays, while the newsletter is written: it waits.
A job is carried out by the Claude Code command line, logged in to the owner's subscription (no API key), in its restricted mode (no user settings) with no MCP
server, web search for a study only (pages read in full text by `python -m market_intelligence.read`, with the time of reading), and file writing limited to the studies folder (`equity/`). A study whose session fails
still ends, without its texts, and its note says so. When an API model is connected as the backup ([AI_PROVIDER_INTERFACE.md](AI_PROVIDER_INTERFACE.md) §4, in French), it writes
what a failed or absent session left, study or question, and the note says so; connected alone, it does every job, without Claude Code. A finished study is also copied to `MI_EQUITY_DELIVER_DIR` when set, named `Equity_Research_<TICKER>_<date>`; the service
reads this computer's `MI_` variables in `control/local.json` (`{"env": {...}}`), never in git. The scheduled newsletter runs with `--auto`: switched off, it stops
at once with code 4.

## The full edition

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
