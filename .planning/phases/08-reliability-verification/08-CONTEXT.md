# Phase 8 Context: Reliability, Verification, and Handoff

**Milestone**: v1.0 React/Vite Frontend  
**Date**: 2026-11-12

## Decisions

- Busy/error states must handle 413, 415, 422, 503, network errors, HTML/non-JSON responses, timeout and cancellation.
- Search requests are protected from duplicates and stale overwrites; every visible result heading identifies the submitted snapshot.
- Category/readiness failures show retry affordances; a failed readiness check is never presented as ready.
- Add deterministic mocked UI tests and a separate real-browser test path. Reuse the existing backend process when available to avoid loading the model twice.
- Save actual browser screenshot evidence in the frontend evidence directory; never claim a browser or live integration check if it did not run.
- Cleanup is focused and only removes files verified unused. Preserve model, backend, planning history, caches, user settings and all DevOps assets.
- Provide local frontend commands and troubleshooting; do not create CI or deployment/container files.

## Acceptance

- Type, lint, unit test and production build commands pass after cleanup.
- Real backend/browser run covers text, photo, image serving, details, filter clearing, recovery, and 1440/768/390 px layouts when sandbox access allows.
- README and final milestone state list actual outcomes and limitations.
