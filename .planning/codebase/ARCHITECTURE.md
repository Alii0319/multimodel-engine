# Architecture

**Analysis Date:** 2026-11-11

## System Overview

```mermaid
flowchart LR
  HTTP[FastAPI routes] --> Gate[Bounded inference admission]
  Gate --> Search[ProductSearchService]
  Search --> Encoder[Local CLIP encoder]
  Search --> Index[Exact cosine CatalogIndex]
  Index --> Metadata[products.parquet]
  Index --> Vectors[image_embeddings.npy]
  Cache[Safe ZIP photo cache] --> Static[/assets photo mount/]
  Routes --> Static
```

The backend runs locally against the supplied `model/epoch_02/` checkpoint and `model/catalog/` assets. Model and index are loaded once during FastAPI lifespan; importing the app creates routes without loading model weights.

## Components

| Component | Responsibility | File |
| --- | --- | --- |
| ASGI entry point | Create the application factory instance | `backend/app/main.py` |
| Application/API | Lifespan, routes, CORS, request/body limits, readiness | `backend/app/api.py` |
| Configuration | Typed environment settings and project-root-relative paths | `backend/app/config.py` |
| Catalogue index | Validate manifest/model config/matrices, align metadata by `vector_row`, exact retrieval | `backend/app/services/catalog.py` |
| Model encoder | Load local CLIP/processor, extract normalized projected features | `backend/app/services/encoder.py` |
| Search service | Join encoder, catalogue index, and request filters | `backend/app/services/search.py` |
| Image assets | Safe versioned extraction and upload decoding | `backend/app/services/assets.py` |
| Admission/logging | Bound active and queued searches; request IDs and latency records | `backend/app/admission.py`, `backend/app/middleware.py` |

## Request Data Flow

1. The lifespan validates local model/catalogue declarations and both embedding arrays.
2. It extracts referenced photos from the matching ZIP into a configurable SHA-256-versioned cache.
3. `ClipEncoder` loads `CLIPModel` and `AutoProcessor` with `local_files_only=True`; CPU uses float32.
4. Text/image routes decode/encode the query, apply an optional exact normalized category filter, and calculate query-to-image-gallery cosine scores.
5. Results sort by descending similarity and ascending `vector_row` for ties. Relative photo paths are served only by the `/assets/` mount.

The service boundary allows the retrieval implementation to be replaced later; PostgreSQL/pgvector is out of scope.
