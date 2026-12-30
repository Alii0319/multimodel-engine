# Requirements: Multimodal E-Commerce Product Search Backend

**Defined:** 2026-11-11  
**Core Value:** Return correctly aligned real catalogue products for text and image queries using the saved local CLIP model and embeddings.

## v1 Requirements

### Artifacts and Model

- [x] **ART-01**: Validate the supplied manifest, checkpoint projection dimension, product metadata, embedding row counts, dtype, finiteness, and L2 normalization against actual files.
- [x] **ART-02**: Align metadata to the embedding matrices by `vector_row`, require unique nonempty `item_id`, and verify every safe relative photo path exists in the archive.
- [x] **MOD-01**: Load `CLIPModel` and `AutoProcessor` from the saved checkpoint locally once per worker during application lifespan, with clear device behavior and clean shutdown.
- [x] **MOD-02**: Encode text and image queries into the same 512D projected space, validate outputs, and normalize only the projected tensor.

### Search and API

- [x] **RET-01**: Search image vectors by exact cosine similarity with stable descending scores and ascending `vector_row` tie order.
- [x] **RET-02**: Support request-local exact category filters, actual category counts, valid top-k limits, empty results, and stable product/image alignment.
- [x] **API-01**: Provide typed health, category, product, text search, image search, and catalogue image routes with documented JSON errors and OpenAPI examples.
- [x] **API-02**: Return relative image URLs and only real catalogue metadata; do not invent business attributes.

### Images and Reliability

- [x] **IMG-01**: Validate and decode JPEG, PNG, WebP, and JXL by bytes; enforce bounded upload and pixel limits, EXIF correction, RGB conversion, and a documented single-frame policy.
- [x] **IMG-02**: Safely and repeatably prepare archive photos into a versioned configurable cache; prevent traversal, symlink exposure, stale-cache selection, and concurrent extraction races.
- [x] **REL-01**: Resolve typed environment configuration from the project/package location and support launch from the project root or `backend/`.
- [x] **REL-02**: Bound inference admission/waiting, return retryable busy errors, preserve event-loop responsiveness, and log structured request IDs/status/latency without request content.
- [x] **REL-03**: Keep liveness lightweight; readiness must reflect usable model, catalogue, and photo assets; startup errors must identify the missing or invalid asset.

### Verification and Handoff

- [x] **TST-01**: Provide fast fixture-based pytest/API tests for contracts, row alignment, categories, deterministic ties, malformed artifacts, image decoding, archive safety, errors, and concurrency recovery.
- [x] **TST-02**: Run separate real-checkpoint/catalogue integration tests, including offline local load, sample embedding comparison, text/image requests, served photos, and measured latency.
- [x] **PKG-01**: Provide pinned/resolved dependencies, formatting/lint/type-check/test config, `.env.example`, `.gitignore`, and backend GitHub Actions CI.
- [ ] **PKG-02 (deferred)**: Prepare CPU Docker packaging. The project owner requested that containerization remain with the later DevOps work.
- [x] **DOC-01**: Document setup, launch, API examples, artifact identity/checksums, worker memory, cache behavior, upload limits, and known ranking limitations.

## Out of Scope

| Feature | Reason |
|---------|--------|
| Frontend changes | Completed in the v1.0 React/Vite frontend milestone. |
| PostgreSQL/pgvector deployment | The current backend uses local exact NumPy retrieval; the service boundary should permit a future adapter. |
| Retraining or replacing model weights | The supplied `epoch_02` checkpoint is the required serving model. |
| Publishing, pushing, PRs, deployment | Reserved for the later delivery/DevOps phase. |
| Prices, ratings, stock, availability | No supporting fields exist in the serving catalogue. |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| ART-01 | Phase 1 | Complete |
| ART-02 | Phase 1 | Complete |
| MOD-01 | Phase 2 | Complete |
| MOD-02 | Phase 2 | Complete |
| RET-01 | Phase 2 | Complete |
| RET-02 | Phase 3 | Complete |
| API-01 | Phase 3 | Complete |
| API-02 | Phase 3 | Complete |
| IMG-01 | Phase 3 | Complete |
| IMG-02 | Phase 3 | Complete |
| REL-01 | Phase 4 | Complete |
| REL-02 | Phase 4 | Complete |
| REL-03 | Phase 4 | Complete |
| TST-01 | Phase 4 | Complete |
| TST-02 | Phase 5 | Complete |
| PKG-01 | Phase 5 | Complete |
| DOC-01 | Phase 5 | Complete |
| PKG-02 | DevOps | Deferred by user |
| FE-01 | Phase 6 | Complete |
| API-03 | Phase 6 | Complete |
| UI-01 | Phase 6 | Complete |
| SEARCH-01 | Phase 7 | Complete |
| SEARCH-02 | Phase 7 | Complete |
| FILTER-01 | Phase 7 | Complete |
| RESULT-01 | Phase 7 | Complete |
| DETAIL-01 | Phase 7 | Complete |
| REL-04 | Phase 8 | Complete |
| TEST-03 | Phase 8 | Complete |
| DOC-02 | Phase 8 | Complete |

**Coverage:** 29 requirements; 29 mapped; 28 complete and PKG-02 deferred by user.

---
*Requirements defined: 2026-11-11*  
*Last updated: 2026-11-11 after final integration and packaging checks*

## v1.0 Frontend Requirements (2026-11-12)

### Application and API integration

- [x] **FE-01**: Provide a reproducible React/TypeScript/Vite app in `frontend/`, npm lockfile and scripts, and public `VITE_API_BASE_URL` example configuration.
- [x] **API-03**: Derive typed frontend contracts from the existing FastAPI routes, support readiness/categories/product detail/text/image endpoints, and resolve returned asset paths against the configured API origin.
- [x] **UI-01**: Present a polished, responsive, accessible product-search workspace with separate text and photo modes and no fabricated catalogue content.

### Search and product discovery

- [x] **SEARCH-01**: Submit trimmed text only on explicit submit/Enter, validate blank and >300-character queries, and provide examples that only fill the input.
- [x] **SEARCH-02**: Upload exactly one original image file, accept backend-supported JPEG/PNG/WebP/JXL bytes without trusting browser MIME/preview support, enforce empty/10 MiB limits, and provide preview fallback plus replace/remove/drag-drop controls.
- [x] **FILTER-01**: Use categories and counts from `/api/v1/categories`, support exact canonical category filtering and clearing, and offer supported top-k values without fake pagination.
- [x] **RESULT-01**: Preserve server ordering and result identity; show real photos, titles, categories, and an inspect action with honest missing-image fallbacks.
- [x] **DETAIL-01**: Fetch real product details and show actual metadata, product ID and raw cosine similarity in an accessible responsive dialog with Escape/focus handling.

### Reliability and delivery

- [x] **REL-04**: Handle initial/ready/error/empty/loading states, retry/cancel/timeout, duplicate submissions and stale responses; never allow obsolete results to overwrite newer state.
- [x] **TEST-03**: Cover API payloads, validation, multipart uploads, filters, request races, failures, results/details, keyboard behavior, and responsive layouts; run a real-browser integration against the actual backend when available.
- [x] **DOC-02**: Document frontend install, API origin, frontend/backend start, checks, browser verification, and troubleshooting.

### v1.0 Traceability

The frontend requirement rows in the unified traceability table above map FE-01/API-03/UI-01 to Phase 6, SEARCH-01/02/FILTER-01/RESULT-01/DETAIL-01 to Phase 7, and REL-04/TEST-03/DOC-02 to Phase 8.

Containerization, CI/CD, deployment, monitoring, model changes, and backend ranking changes remain outside this milestone per owner direction and the React prompt.
