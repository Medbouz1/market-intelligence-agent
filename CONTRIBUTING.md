# Contributing

Use feature branches and pull requests. Keep private data out of git. Test data is fictitious, or a short extract of a freely reusable official document.

Before a pull request:
- run `python -m unittest discover -s tests` (no network, no key);
- for a new source: check its terms, write them in [docs/DATA_SOURCES.md](docs/DATA_SOURCES.md), add it to [SOURCES_REGISTRY.md](SOURCES_REGISTRY.md);
- test missing data, stale data and a source that contradicts another;
- a change of the snapshot comes with a schema version, regression tests and a line in [CHANGELOG.md](CHANGELOG.md);
- a changed AI task gets a new version and a new fingerprint;
- keep `research_only: true` and `orders_enabled: false`; add no order, no broker connection, no real statement;
- update the one document that covers the subject (table in the [README](README.md)); never write that something works without having run it.
