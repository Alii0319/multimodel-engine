# Testing Patterns

**Analysis Date:** 2026-11-11

## Commands

Run from `backend/`:

```bash
../.venv/bin/ruff format --check app tests
../.venv/bin/ruff check app tests
../.venv/bin/mypy app
../.venv/bin/python -m pytest
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 \
  ../.venv/bin/python -m pytest -m integration -s tests/test_integration.py
```

Default fixtures use tiny parquet/vector/image assets and injected encoders. They cover API contracts, row alignment, ties, category isolation, image formats/limits, archive/cache safety, and gate/error recovery. Async HTTPX ASGI transport exercises the FastAPI app. The workspace's restricted thread wakeups are bypassed only in these test fixtures. Containerization is deferred to the later DevOps phase.

The marked integration test forces Hugging Face offline mode, loads the actual checkpoint/catalogue, runs text and image search, fetches the result photo URL, and compares five actual image/title encodings to saved vectors. Latest run passed: 65 fixture tests, 1 real integration test, 79% fixture branch-aware coverage; integration-mode overall coverage was 71%.
