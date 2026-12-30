# Codebase Concerns

**Analysis Date:** 2026-11-11

## Known Limitations

- The host has no NVIDIA/CUDA device. CPU behavior and the unavailable-CUDA error path were checked; CUDA execution remains unverified.
- Visual searches can confuse visually similar watches and clocks. A user-selected WATCH filter narrows candidates but does not improve the model ranking.
- Each process loads its own checkpoint. Keep one worker on a laptop; more workers multiply model memory.
- Prices, stock, ratings, and availability are absent from the supplied catalogue and are intentionally not returned.
- Local timings are smoke-test results, not throughput guarantees.
- No PostgreSQL/pgvector adapter, deployment, or frontend is part of this phase.

## Operational Considerations

- Runtime needs read access to model/catalogue assets and write access to the configured photo cache.
- Image requests are bounded by both file and total multipart body limits; reverse proxies should also set a body-size cap.
- Keep the cache outside source model directories. Its directory must be writable by the running account.
- The project directory has no Git metadata, so changes cannot be reported through `git status` or committed.
- GSD Core 1.20.1 installed and verified through its documented installer; the host Node 22.23.1 emitted the package's Node >=24 engine warning.

## Verification State

- Fixture suite: 65 passed; 1 marked real-asset test deselected by default; 79% branch-aware coverage.
- Real local integration: passed offline with the actual 28,999-item catalogue, API searches, photo fetch, and five-vector re-encoding sample.
- Ruff formatting/lint, mypy, and dependency consistency passed. A temporary Docker build/run smoke passed before the owner deferred containerization; its image was removed and no Dockerfile remains in scope.
