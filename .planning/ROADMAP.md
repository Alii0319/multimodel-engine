# Roadmap: Multimodal E-Commerce Product Search — v1.0 Frontend

## Overview

Build a complete, locally runnable React/Vite search interface over the existing FastAPI contract. The work is split into an app/API foundation, end-to-end search and product inspection, then reliability, browser validation, documentation, and verified cleanup. The model, backend retrieval behavior, and owner-managed DevOps files remain unchanged.

## Phases

- [x] **Phase 6: Frontend Foundation and Visual System** — Establish the React/TypeScript/Vite app, API configuration/client, live service/category status, and the responsive visual foundation. (completed 2026-11-12)
- [x] **Phase 7: Search, Results, and Product Details** — Implement separate text/photo flows, explicit filters, true server results, upload behavior, and the accessible product detail dialog. (completed 2026-11-12)
- [x] **Phase 8: Reliability, Verification, and Handoff** — Complete error/retry/race behavior, tests, real browser/live-backend checks, responsive inspection, README, and verified frontend cleanup. (completed 2026-11-12)

## Phase Details

### Phase 6: Frontend Foundation and Visual System

**Goal**: Create a reproducible frontend shell that connects to the actual API without exposing or duplicating model/catalogue assets.
**Depends on**: Backend milestone complete.
**Requirements**: FE-01, API-03, UI-01.
**Success Criteria**:
1. `frontend/` is a TypeScript React/Vite app with a checked-in npm lockfile, documented scripts, `.env.example`, and build-time `VITE_API_BASE_URL` defaulting to `http://127.0.0.1:8000`.
2. Typed client functions match the inspected health, categories, product, text-search, and image-search contracts; relative `/assets/...` paths resolve against the API origin.
3. The page establishes the responsive visual system and accurate readiness/categories states without mock products or query inference.
4. Backend CORS already allows Vite's default localhost origins; no backend change is made unless a live test proves one necessary.

**Plan**: 06-01 (scaffold, API client, layout and visual foundation).

### Phase 7: Search, Results, and Product Details

**Goal**: Let people search with text or one original photo, narrow by real API filters, inspect actual products, and understand raw ranking scores.
**Depends on**: Phase 6.
**Requirements**: SEARCH-01, SEARCH-02, FILTER-01, RESULT-01, DETAIL-01.
**Success Criteria**:
1. Text search validates blank/over-limit input, submits only on Enter or button, and example chips only populate the input.
2. Photo selection/drop accepts exactly one original file, enforces empty/10 MiB checks, previews where possible, preserves unsupported preview files for backend validation, and supports replace/remove/reselect.
3. Category and top-k filters use actual backend values and supported bounds; clear returns to unfiltered results without hidden rules.
4. Returned product IDs, titles, image URLs, categories, order, and raw similarity values remain connected to their real API records; missing photos fail gracefully.
5. Product details come from `/api/v1/products/{item_id}` and expose only actual fields in an accessible, responsive dialog.

**Plan**: 07-01 (search workspace, upload, filters, result cards and details).

### Phase 8: Reliability, Verification, and Handoff

**Goal**: Make failure and recovery behavior understandable, verify the app through tests and a real browser, and leave concise local documentation.
**Depends on**: Phase 7.
**Requirements**: REL-04, TEST-03, DOC-02.
**Success Criteria**:
1. The UI handles loading, timeout, cancellation, offline/not-ready, 413/415/422/503 and non-JSON failures with retry; duplicate and stale requests cannot corrupt the visible snapshot.
2. Unit/component/API tests exercise request payloads, files, filters, keyboard use, details, races and recovery.
3. A real browser checks real backend text/photo searches, actual result data and image HTTP loads, detail identity, cleared filters, and 1440/768/390 px layouts; screenshots and unexecuted checks are recorded honestly.
4. Lint, type-check, test and production build pass after cleanup; `frontend/README.md` contains exact setup/run/test commands.
5. Cleanup removes only frontend files/dependencies proved unused and records each path and reason; backend, model/data, planning history, caches, and owner DevOps assets are preserved.

**Plan**: 08-01 (state/error hardening, tests, live browser review, docs and cleanup).

## Progress

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 6. Frontend Foundation and Visual System | 1/1 | Complete    | 2026-11-12 |
| 7. Search, Results, and Product Details | 1/1 | Complete    | 2026-11-12 |
| 8. Reliability, Verification, and Handoff | 1/1 | Complete    | 2026-11-12 |
