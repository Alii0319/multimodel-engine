# Technology Stack

**Analysis Date:** 2026-11-11

## Runtime

| Technology | Version | Use |
| --- | --- | --- |
| Python | 3.14.4 verified; project accepts 3.12–3.14 | Runtime |
| FastAPI | 0.162.4 | HTTP API and OpenAPI |
| Uvicorn | 0.54.0 | ASGI server |
| Pydantic / pydantic-settings | 2.14.3 / 2.16.2 | Contracts and environment settings |
| PyTorch CPU | 2.15.0+cpu | CLIP inference |
| Transformers | 5.20.2 | Saved CLIP model/processor |
| NumPy / pandas / PyArrow | 2.5.4 / 3.1.1 / 26.0.1 | Vectors and Parquet |
| Pillow / pillow-jxl-plugin | 13.0.0 / 1.3.8 | JPEG, PNG, WebP, JPEG XL |

Exact runtime, development, and CI package closures are pinned in `backend/requirements.lock`, `backend/requirements-dev.lock`, and `backend/requirements-ci.lock`.

## Test and quality tools

Pytest 9.2.0 with pytest-cov 7.1.0, HTTPX 0.28.1, Ruff 0.17.4, and mypy 2.4.1. Fixture CI omits the large Torch/Transformers runtime.

## Packaging

`.github/workflows/backend-ci.yml` runs fixture checks. Container packaging is deferred to the later DevOps phase at the project owner's direction.
