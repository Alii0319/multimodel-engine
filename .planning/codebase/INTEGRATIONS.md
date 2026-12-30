# Integration Points

**Analysis Date:** 2026-11-11

## Local model/catalogue

- Checkpoint: `model/epoch_02/`; load via `CLIPModel` and `AutoProcessor` with `local_files_only=True`. `training_state.pt` is not loaded.
- Catalogue: `model/catalog/manifest.json`, `products.parquet`, both `.npy` matrices, and `product_images.zip`. Runtime validates dimensions, dtype, finite values, unit norms, and row alignment.
- Photo cache: external configurable path, archive SHA-256 version, file lock, safe relative paths, transactional extraction, and only the prepared directory mounted.

## HTTP

- `GET /health/live`, `GET /health/ready`, `GET /api/v1/categories`, `GET /api/v1/products/{item_id}`, `POST /api/v1/search/text`, `POST /api/v1/search/image`, `GET /assets/...`.
- Search returns relative photo URLs and cosine similarity. Categories are actual `product_type` values; `WATCH` and `SWATCH` are distinct.
- CORS defaults to React/Vite localhost origins; environment settings can replace them.
- Requests carry an `X-Request-ID`; JSON errors include it.

## External systems

No database, cloud model download, or remote service is required at runtime. Containerization is reserved for the later DevOps phase at the project owner's direction.
