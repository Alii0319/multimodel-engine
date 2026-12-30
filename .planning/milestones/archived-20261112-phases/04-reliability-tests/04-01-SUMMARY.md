# Phase 4 Summary — Reliability and Regression Tests

**Completed:** 2026-11-11

## Outcome

Environment paths resolve from the project root; model loading and inference stay off the async event loop in production. A bounded semaphore/admission counter rejects overload with 503 and `Retry-After: 1`; permits recover after exceptions. Request logs include IDs, status, and latency, without request bodies or image bytes. Liveness is lightweight, while readiness checks the loaded service and photo directory.

## Verification

- `python -m pytest`: **65 passed, 1 integration test deselected**, in 3.52 s.
- Branch-aware fixture coverage: **79%**.
- `ruff format --check app tests`: passed.
- `ruff check app tests`: passed.
- `mypy app`: passed on 13 source files; pandas runtime imports are locally marked `import-untyped` because matching stubs were unavailable from the restricted package index.
- `python -m pip check`: no broken requirements.

Fixture API tests use HTTPX's async ASGI transport and inline fake-service offloads so they run in the restricted workspace event loop. The later actual Uvicorn container smoke test exercised the production offloading path before containerization was deferred.
