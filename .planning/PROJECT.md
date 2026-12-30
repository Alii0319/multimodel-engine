# Multimodal E-Commerce Product Search

## What This Is

This repository contains a React/Vite search interface and a FastAPI service for text-to-product and image-to-product search over a supplied fine-tuned CLIP checkpoint and serving catalogue. Inference remains local to the backend; the frontend presents real catalogue results and product photos.

## Core Value

Let users find correctly aligned real catalogue products through a clear, responsive text and photo search experience powered by the saved local CLIP model and embeddings.

## Current Milestone

**v1.0 — React/Vite Frontend** (completed 2026-11-12)

Deliver an accessible product discovery interface, typed integration with the existing FastAPI API, real text/photo search, explicit category and result-count filters, product details, resilient request handling, browser verification, and concise local setup documentation.

## Requirements

### Validated

- [x] The supplied model and serving catalogue are present and internally consistent at the row, dimension, dtype, and normalization levels — Phase 1, 2026-11-11.

### Complete

- [x] Load the checkpoint and catalogue once during FastAPI lifespan and retrieve deterministically in the shared CLIP embedding space.
- [x] Expose documented, typed HTTP contracts with exact optional category filtering, safe upload processing, and catalogue photo URLs.
- [x] Validate settings, errors, request concurrency, and meaningful regression behavior.
- [x] Run the real-asset integration checks and prepare CI and developer documentation.

### Out of Scope

- PostgreSQL/pgvector implementation — the retrieval service must allow this later, but current serving uses the supplied exact NumPy index.
- Retraining, changing checkpoint weights, or substituting a base model — the supplied `model/epoch_02` remains the serving model.
- Publishing, pull requests, pushing, and deployment — reserved for later project work.
- Containerization — explicitly reserved for the DevOps phase by the project owner.
- Prices, ratings, stock, and availability — not present in the catalogue and must not be fabricated.

## Context

- Project root: `Multimodel/`; backend starts empty in `backend/`; frontend starts empty in `frontend/`.
- Model: local CLIP ViT-B/32 fine-tuned checkpoint in `model/epoch_02/`; projection dimension 512; saved processor/tokenizer limit 77.
- Catalogue: 28,999 products in `model/catalog/`, with image and text arrays of shape `(28999, 512)`.
- The `image_row` column identifies a source dataset row. Serving vectors are addressed only by `vector_row`.
- The real category values include both `WATCH` and `SWATCH`. Each request must start with no category filter unless one is supplied.
- Available machine: Python 3.14.4, 12-core AMD Ryzen 5 7430U, 14 GiB RAM, no NVIDIA CUDA device.
- Frontend: React, TypeScript, and Vite app is implemented under `frontend/`; verified with Node.js 22.23.1, npm 10.9.8, Chromium 157, and a production build.
- The browser reads only public API origin configuration (`VITE_API_BASE_URL`); model weights, catalogue archives, arrays, and product tables stay in backend/model storage.

## Constraints

- **Model loading**: Read local checkpoint files with `local_files_only=True`; never download from Hugging Face during service startup.
- **Data integrity**: Keep model weights and catalogue source files unchanged; generated image caches live outside the model directories.
- **Serving**: CPU must work; CUDA is optional and an explicitly requested unavailable device must fail clearly.
- **Retrieval**: Exact cosine similarity over normalized image vectors; deterministic ties sort by ascending `vector_row`.
- **Security**: Do not expose checkpoint, embeddings, environment files, arbitrary local files, or query uploads.
- **Workers**: Default to one process because each worker loads its own model and catalogue memory.

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Use the local epoch_02 CLIP checkpoint and current NumPy image index | This is the supplied, selected serving artifact set | ✓ Offline integration passed |
| Use `vector_row` as the only metadata-to-embedding join key | `image_row` indexes the source dataset, not this serving matrix | ✓ Confirmed by artifact inspection |
| Normalize category input with trim plus uppercase, then match exact catalogue names | Supports typical input casing while preserving distinct values such as WATCH and SWATCH | ✓ Regression tests passed |
| Prepare photos into a separately configurable, content-versioned cache | Keeps generated data out of source model directories and makes stale cache selection explicit | ✓ Integration passed |
| Keep retrieval behind a service boundary | Makes an eventual PostgreSQL/pgvector backend replaceable without changing routes | ✓ Implemented and exercised |
| Keep search inference in the single backend process | Avoid duplicate model loads on a 16 GB laptop | ✓ Backend lifecycle verified |
| Treat returned cosine values as ranking signals, never confidence | Scores differ across text-to-image and image-to-image searches and are not calibrated | ✓ Documented and displayed in product details |
| Keep filters explicit and use API-provided categories | Prevent hidden query rewrites and preserve exact values such as WATCH and SWATCH | ✓ Implemented and tested |

## Evolution

This document evolves at phase transitions and milestone boundaries.

**After each phase transition**:
1. Move invalidated requirements to Out of Scope with a reason.
2. Move validated requirements to Validated with their phase reference.
3. Add newly discovered requirements and decisions.
4. Confirm that the Core Value remains accurate.

**After each milestone**:
1. Review all sections and the Core Value.
2. Recheck Out of Scope decisions.
3. Update project context and record the milestone outcome.

---
*Last updated: 2026-11-12 after frontend milestone completion; containerization and deployment remain owner-managed DevOps work.*
