# Codebase Structure

**Analysis Date:** 2026-11-11

```text
Multimodel/
├── .agents/                      # Project-local GSD Core installation
├── .planning/                    # GSD plans, decisions, evidence, and codebase map
├── .github/workflows/            # Backend fixture CI
├── backend/
│   ├── app/                      # FastAPI, settings, schemas, model/index/assets services
│   ├── tests/                    # Fixtures, API/service tests, marked real-asset test
│   ├── README.md
│   ├── pyproject.toml
│   └── requirements*.in / *.lock
├── frontend/                     # Reserved; unchanged
├── model/epoch_02/               # Supplied CLIP checkpoint
└── model/catalog/                # Metadata, vectors, manifest, product photo ZIP
```

Entry point: `backend/app/main.py`. From repository root, use Uvicorn with `--app-dir backend`; from `backend/`, use `app.main:app`. Default paths resolve from the project root rather than the current directory.
