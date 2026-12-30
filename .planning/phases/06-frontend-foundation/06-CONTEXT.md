# Phase 6 Context: Frontend Foundation and Visual System

**Milestone**: v1.0 React/Vite Frontend  
**Date**: 2026-11-12

## Goal

Create a reproducible React/TypeScript/Vite shell and establish the visual/API foundation using the current FastAPI contract.

## Locked decisions

- Keep React, TypeScript, Vite, and npm; Node.js 22.23.1/npm 10.9.8 are installed.
- Configure the browser API origin with `VITE_API_BASE_URL`, default `http://127.0.0.1:8000`; never include secrets in Vite variables.
- Use the actual `/health/ready`, `/api/v1/categories`, `/api/v1/products/{item_id}`, `/api/v1/search/text`, `/api/v1/search/image`, and `/assets/...` contracts.
- Keep model inference, checkpoint, embeddings, product table, and source image archive in the backend/model paths.
- Visual direction: warm near-white background, white image surfaces, charcoal text, restrained forest-green accent, clear spacing and compact search-first layout.
- Match the React prompt's control labels/copy and do not add commerce, account, theme-toggle, or generated product content.
- No DevOps, CI/CD, deployment, container, or infrastructure edits.

## Acceptance

- Vite production build starts from `frontend/` using the committed lockfile.
- Typed API client centralizes URL resolution, JSON/error handling, and relative catalogue image URLs.
- Responsive shell displays genuine backend readiness/category state without stale fake data.
