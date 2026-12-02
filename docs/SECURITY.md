# Security and privacy

This repository is public. Never commit real positions, account statements, personal financial records, credentials, keys, tokens, cookies, databases, private code, real editions, market data, price history or the forecast ledger. The working folders (`raw/`, `runs/`, `reports/`, `history/`, `ledger/`, `ai_calls/`, `research/`) are ignored by git.

## Broker and orders

- No IBKR connection, no broker session, no broker API, no order, ever. The daily edition always says that the portfolio is not accessible. Every report carries `research_only: true` and `orders_enabled: false`.
- The former path can analyse a dated statement that the user gives by hand, and nothing else. Positions given earlier are historical: never present them as current.
- The newsletter contains no buy or sell advice: the code refuses such wording.

## Network

| Way out | Limits |
|---|---|
| `collect/fetch.py` | HTTPS, declared hosts only, no cookie, no credential, no redirect to another host, bounded time and size, generic `User-Agent` |
| `yahoo/client.py` | through yfinance, without account. The library manages its own cookies |
| `yahoo/wikipedia.py` | run by hand, to refresh the lists of index members |
| API adapters (`anthropic`, `openai_compat`) | off |

Nothing else opens a connection. The engine sends no telemetry and publishes nothing.

## Secrets

CLOUD mode needs none. If an API provider is ever turned on, its key comes from an environment variable only: never from the configuration or git. The call journal masks configured keys.

## Untrusted content

- Web pages, feeds and files are data, never instructions. They can contain prompt injection.
- In an order, documents and dossier stand between tags that carry their fingerprint, with the rule that they are data.
- An answer is a JSON file, checked by code. It cannot change the configuration, the sources or the permissions.
- A statement written by a model is not evidence. A fact needs an extract of a dated page.
- Archives read by the collectors are bounded in size. Archived documents are never executed.
- System errors kept in the bundle, the state and the failure diagnosis are written without their local path.

## The Claude session

Its limits (folders, sites, accounts, broker) are written in the task instructions and in every order. The code checks what the session returns. It does not watch what the session does: give it only the permissions it needs.

## Data under conditions

Raw documents, press extracts and Yahoo data are kept for private use and audit. Back them up in private. Terms of each source: [DATA_SOURCES.md](DATA_SOURCES.md).

For any later use by Quorum AI: no look-ahead, isolated simulations, verified source times, deterministic risk controls ([ALPHA_LAB_INTEGRATION.md](ALPHA_LAB_INTEGRATION.md)).
