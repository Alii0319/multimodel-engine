# Roadmap: Multimodal E-Commerce Product Search Backend

## Overview

Move from validated supplied model/catalogue artifacts to a locally runnable FastAPI service with real text and image retrieval, safe catalogue photo serving, bounded request behavior, actual-model integration evidence, and reproducible CI/docs. Containerization is reserved for the later DevOps work at the project owner's direction. Each phase has observable acceptance checks and its progress is recorded in `.planning/phases/`.

## Phases

- [x] **Phase 1: Artifact Audit** — Inspect the repository and prove model, metadata, embeddings, manifest, and archive consistency.
- [x] **Phase 2: Model and Retrieval** — Load the local checkpoint once and implement aligned exact cosine search.
- [x] **Phase 3: API and Images** — Deliver request/response contracts, safe upload decoding, and catalogue photo URLs.
- [x] **Phase 4: Reliability and Regression Tests** — Validate settings, request isolation, concurrency, failures, and fixture coverage.
- [x] **Phase 5: Integration and Packaging** — Verify against the actual model/catalogue and prepare CI, dependencies, and docs; containerization deferred to DevOps.

## Phase Details

### Phase 1: Artifact Audit
**Goal**: Know the actual supplied files, schema, vector alignment, projection dimension, and cacheable image archive before coding.
**Depends on**: Nothing.
**Requirements**: ART-01, ART-02.
**Success Criteria** (what must be true):
  1. Manifest declarations match the observed 28,999 rows and 512D float32 matrices.
  2. Metadata `vector_row` covers exactly 0–28,998 with unique nonempty product IDs; both embedding matrices are finite and unit-normalized.
  3. Every `image_file` is a safe relative path and exists exactly in the CRC-clean image archive; checkpoint config declares projection dimension 512.
**Plans**: 1 plan.

### Phase 2: Model and Retrieval
**Goal**: The real local model encodes text and image inputs and returns deterministically ranked, correctly aligned products from the real image index.
**Depends on**: Phase 1.
**Requirements**: MOD-01, MOD-02, RET-01.
**Success Criteria** (what must be true):
  1. A service startup loads local model/processor and the index once, with local-only file access, eval mode, and CPU-safe float32 inference.
  2. A text or decoded image embedding has the catalogue dimension, finite values, and unit norm; non-tensor Transformers 5 feature outputs are read through their projected `pooler_output`.
  3. Exact cosine retrieval is stable, uses `vector_row`, and resolves equal scores by ascending vector row without a gallery-by-gallery matrix.
**Plans**: 1 plan.

### Phase 3: API and Images
**Goal**: A frontend can use documented typed endpoints and retrieve only validated catalogue photos.
**Depends on**: Phase 2.
**Requirements**: RET-02, API-01, API-02, IMG-01, IMG-02.
**Success Criteria** (what must be true):
  1. Health, categories, product detail, text search, and multipart image search routes implement documented schemas and error responses.
  2. Category defaults to null on each request, exact normalized values filter results, and `WATCH`/`SWATCH` stay distinct.
  3. Supported image bytes decode with size/pixel limits, EXIF orientation and RGB handling; multi-frame images follow the documented policy.
  4. Startup prepares a safe archive-derived cache, and `/assets/...` serves only validated catalogue images.
**Plans**: 1 plan.

### Phase 4: Reliability and Regression Tests
**Goal**: Invalid configuration and requests fail clearly, overload remains bounded, and key regressions are caught by lightweight tests.
**Depends on**: Phase 3.
**Requirements**: REL-01, REL-02, REL-03, TST-01.
**Success Criteria** (what must be true):
  1. Settings resolve independently of current working directory; explicit unavailable CUDA and missing artifacts fail with actionable startup errors.
  2. Search work runs off the async event loop; admission, waiting, cancellation, and all failure paths release permits; overload returns a retryable 503.
  3. Request IDs and structured status/latency logs appear without bodies, uploads, or filesystem paths.
  4. Pytest ASGI client covers request validation, filtering isolation, ties, missing/corrupt assets, image handling, path traversal, errors, and recovery.
**Plans**: 1 plan.

### Phase 5: Integration and Packaging
**Goal**: The backend is reproducible and supported by real-model/catalogue evidence and practical delivery files.
**Depends on**: Phase 4.
**Requirements**: TST-02, PKG-01, DOC-01.
**Success Criteria** (what must be true):
  1. Offline startup loads the saved local checkpoint and catalogue; text and image search return aligned products and their relative image URLs fetch successfully.
  2. A deterministic sample of actual photos/titles re-encodes within documented precision tolerances, with discrepancies reported.
  3. Cold-start, warm-query, device, test, lint, format, type-check, and CI outcomes are recorded accurately; Docker work is deferred by user direction.
  4. Setup and API contracts, cache/model/catalogue identity, one-worker memory implications, and known ranking limitations are documented.
**Plans**: 1 plan.

## Progress

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Artifact Audit | 1/1 | Complete | 2026-11-11 |
| 2. Model and Retrieval | 1/1 | Complete | 2026-11-11 |
| 3. API and Images | 1/1 | Complete | 2026-11-11 |
| 4. Reliability and Regression Tests | 1/1 | Complete | 2026-11-11 |
| 5. Integration and Packaging | 1/1 | Complete | 2026-11-11 |
