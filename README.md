# Multimodal Product Search (CLIP + PostgreSQL pgvector + React)

An end-to-end **Multimodal Product Search Engine** that lets users search a **28,999-product e-commerce catalogue** using either **natural-language text** or **uploaded product photos**, as well as **visual "Find Similar" recommendations** from any product card.

All AI inference runs **100% locally and offline** using a fine-tuned **CLIP (`epoch_02`)** model, paired with **PostgreSQL + `pgvector` (HNSW + Full-Text GIN Hybrid RRF)** for vector retrieval and **React 19 + TypeScript + FastAPI** for the web application.

---

## 1. How the System Works (End-to-End Architecture)

```mermaid
flowchart LR
    U["User Browser\n(React 19 + TypeScript + Vite)"]
    API["FastAPI Backend\n(Uvicorn + InferenceAdmission)"]
    CLIP["Local CLIP Encoder\n(epoch_02 · 512-dim · Offline)"]
    PG["PostgreSQL 16 + pgvector\n(HNSW Vector + GIN Full-Text)"]
    NP["In-Memory NumPy Fallback\n(Memory-mapped .npy)"]
    IMG["Static Image Cache\n(.cache/catalog-images)"]

    U -->|"Text / Image / Similar Query"| API
    API -->|"Encode query/image -> 512-d vector"| CLIP
    CLIP -->|"L2-normalized float32 vector"| API
    API -->|"Semantic HNSW / Hybrid RRF / Similar"| PG
    API -.->|"Fallback when DATABASE_URL unset"| NP
    U -->|"GET /assets/images/..."| IMG
```

### Core Concept: Shared Multimodal Embedding Space
1. **Offline Indexing (Already Done via `ingest_pgvector.py`):**
   - Each of the **28,999 products** in `model/catalog/products.parquet` has a pre-computed **512-dimensional L2-normalized `float32`** image embedding (`image_embeddings.npy`) and text embedding (`text_embeddings.npy`).
   - These vectors and product metadata (`item_id`, `vector_row`, `title_en`, `product_type`, `image_id`, `image_file`) are stored in PostgreSQL (`products` table) with:
     - **HNSW Vector Index** (`vector_cosine_ops`, `m=16`, `ef_construction=64`) for fast approximate nearest-neighbor search.
     - **GIN Full-Text Search Index** (`to_tsvector('english', title_en || ' ' || product_type)`) for keyword matching.
     - **B-tree Index** on `product_type` for exact category filtering.

2. **Query-Time Retrieval:**
   - **Text Search (`Semantic` mode):** CLIP's text encoder converts the user's description (e.g., `"black running shoes"`) into a 512-dim vector. `pgvector` queries the HNSW index (`hnsw.ef_search = 100`) using cosine distance (`<=>`) and ranks results by `1 - cosine_distance`.
   - **Text Search (`Hybrid` mode — CLIP + Keyword RRF):** Combines **dense CLIP vector search** (top candidates from HNSW) with **sparse PostgreSQL Full-Text Search** (`plainto_tsquery` + `ts_rank_cd`) using **Reciprocal Rank Fusion (RRF, $k=60$)** to fix edge cases where pure visual embeddings confuse similar-looking categories (e.g., watches vs. wall clocks).
   - **Image Search:** CLIP's vision encoder converts an uploaded photo into a 512-dim vector in the exact same space and retrieves visually matching products from `pgvector`.
   - **Find Visually Similar (`GET /api/v1/products/{item_id}/similar`):** Uses the product's already-stored `image_embedding` in `pgvector` — **zero model inference (`0.0 ms` encode time)** — to fetch the closest visual neighbors.

3. **Real-Time Latency Telemetry:**
   - Every search response includes `timing: { encode_ms, db_ms, total_ms }`, displayed live in the UI results header so evaluators can see the exact split between CLIP neural inference and `pgvector` retrieval.

---

## 2. Benchmark & Evaluation Results

Measured locally on CPU (28,999 products, 512-dim CLIP `epoch_02`, `backend/scripts/benchmark.py` across 10 multi-category queries):

| Metric | Measured Result |
| :--- | :--- |
| **CLIP Text Encode Latency (mean)** | `25.38 ms` |
| **In-Memory NumPy Exact Cosine (mean)** | `19.08 ms` |
| **pgvector HNSW Retrieval (mean)** | `166.62 ms` |
| **pgvector Hybrid RRF Retrieval (mean)** | `110.11 ms` |
| **HNSW Recall@5 vs. Exact Cosine** | **`100.0%`** |
| **HNSW Recall@10 vs. Exact Cosine** | **`100.0%`** |
| **Category Precision@5 (Semantic CLIP)** | `46.0%` |
| **Category Precision@5 (Hybrid CLIP + Keyword RRF)** | **`52.0%`** (`+6.0%` gain) |

Run the benchmark yourself anytime:
```bash
cd backend
OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 ../.venv/bin/python scripts/benchmark.py
```

---

## 3. Repository Structure

```text
Multimodel/
├── docker-compose.yml              # PostgreSQL 16 + pgvector container (port 5433)
├── .env / .env.example             # Environment config (MULTIMODEL_DATABASE_URL, paths, limits)
├── model/
│   ├── epoch_02/                   # Fine-tuned CLIP checkpoint (safetensors + config + tokenizer)
│   └── catalog/                    # 28,999 products.parquet, .npy embeddings, manifest.json, product_images.zip
├── backend/
│   ├── app/
│   │   ├── api.py                  # FastAPI routes, lifespan, streaming upload limit, static /assets
│   │   ├── config.py               # Pydantic Settings (MULTIMODEL_* env vars)
│   │   ├── schemas.py              # Request/Response schemas (including SearchTiming & SearchMode)
│   │   ├── admission.py            # Bounded concurrency & queue guard (503 Retry-After on overload)
│   │   ├── middleware.py           # Request ID & structured logging
│   │   ├── errors.py               # Uniform {"error": {"code", "message", "request_id"}} responses
│   │   └── services/
│   │       ├── encoder.py          # Offline CLIP text & image encoder
│   │       ├── pgvector_catalog.py # PostgreSQL + pgvector (HNSW + Hybrid RRF + get_embedding)
│   │       ├── catalog.py          # In-memory NumPy fallback (CatalogIndex)
│   │       ├── search.py           # ProductSearchService + CatalogBackend Protocol + timing
│   │       └── assets.py           # Safe decoded-byte image validation & ZIP cache extraction
│   ├── scripts/
│   │   ├── ingest_pgvector.py      # Validates catalogue & streams 28,999 rows via COPY + builds indexes
│   │   └── benchmark.py            # Evaluates latency, HNSW Recall@K, and Semantic vs Hybrid P@5
│   └── tests/                      # Unit & integration test suite (pytest)
└── frontend/
    └── src/
        ├── App.tsx                 # Main state, search orchestration, latency badge, Find Similar flow
        ├── api.ts                  # Typed API client with timeouts & AbortController cancellation
        ├── types.ts                # TypeScript interfaces
        └── components/
            ├── SearchWorkspace.tsx # Text/Photo tabs, Semantic/Hybrid toggle, drag-and-drop upload
            ├── CategoryFilter.tsx  # Exact product_type filter
            ├── ResultsGrid.tsx     # Product cards with cosine similarity scores
            └── ProductDialog.tsx   # Metadata modal + "Find visually similar" button
```

---

## 4. Engineering & Security Highlights

- **Swappable Retrieval Backend (`CatalogBackend` Protocol):** FastAPI routes never couple to NumPy or SQL. Setting `MULTIMODEL_DATABASE_URL` activates `PgVectorCatalog`; leaving it unset falls back to memory-mapped `CatalogIndex`.
- **Strict Image Upload Validation:** `RequestBodyLimitMiddleware` caps multipart bodies (`10 MiB + 64 KiB`) even without a `Content-Length` header. `decode_uploaded_image` inspects actual decoded bytes (JPEG, PNG, WebP, JPEG XL), rejects animated/multi-frame images and decompression bombs (`> 40M pixels`), applies EXIF orientation, converts to RGB, and **never writes user uploads to disk**.
- **Overload Protection (`InferenceAdmission`):** Limits concurrent model inference so CPU/RAM never thrash; excess traffic receives a clean, retryable `503 Service Unavailable` with `Retry-After: 1`.
- **SHA-256 Verified Image Cache:** Catalogue photos are extracted from `product_images.zip` into `.cache/catalog-images` under a file lock and served read-only at `/assets/...`.

---

## 5. API Reference

| Method & Path | Purpose |
| :--- | :--- |
| `GET /health/live` | Process liveness probe. |
| `GET /health/ready` | Model, `pgvector`/catalogue, and image cache readiness. |
| `GET /api/v1/categories` | All `product_type` categories and product counts. |
| `GET /api/v1/products/{item_id}` | Product metadata and `/assets/...` image URL. |
| `GET /api/v1/products/{item_id}/similar` | Visually similar products using the stored `pgvector` embedding (`top_k`, `category`). |
| `POST /api/v1/search/text` | JSON `{"query", "top_k", "category", "mode": "semantic" \| "hybrid"}`. |
| `POST /api/v1/search/image` | Multipart `file`, optional `top_k`, optional `category`. |
| `GET /assets/{path}` | Serves validated catalogue product photos. |

Interactive Swagger UI is available at `http://127.0.0.1:8000/docs` when the backend is running.

---

## 6. Setup & Run Commands

### Option A: Full Stack with Docker Compose (Recommended — One Command)
Starts PostgreSQL + `pgvector`, auto-ingests the 28,999 products if empty (`db-init`), starts the non-root FastAPI backend, and serves the React + Nginx frontend.

If cloning fresh on a new machine, make sure Git LFS is installed so the model & catalogue binaries download automatically:
```bash
git lfs install
git clone https://github.com/Alii0319/multimodel-engine.git
cd multimodel-engine
docker compose up -d
```

- **Web App (Nginx + React):** `http://localhost:3000`
- **API Docs (Swagger):** `http://localhost:3000/docs` (or `http://127.0.0.1:8000/docs`)
- **Stop all containers:** `docker compose down`

### Option B: Local Development (Without Docker for App)

#### Prerequisites
- **Docker** (for PostgreSQL + `pgvector`)
- **Python 3.12–3.14** (`.venv` already configured)
- **Node.js 22.12+** (for frontend unit tests; `npm run dev` / `build` work on Node 20+)

#### Step 1: Start PostgreSQL + pgvector
From the project root:
```bash
docker compose up -d postgres --wait
```
*(First-time only — ingest the 28,999 products and build HNSW + GIN indexes):*
```bash
.venv/bin/python backend/scripts/ingest_pgvector.py --if-empty
```

#### Step 2: Start the FastAPI Backend (Terminal 1)
From the project root:
```bash
OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 .venv/bin/python -m uvicorn --app-dir backend app.main:app --host 127.0.0.1 --port 8000 --workers 1
```
*(Keep `--workers 1` on a laptop so the ~605 MB CLIP model is loaded once.)*

#### Step 3: Start the React Frontend (Terminal 2)
```bash
cd frontend
npm run dev
```
Open **`http://localhost:5173`** in your browser.

---

## 7. Verification & Tests

### Backend Checks
From `backend/`:
```bash
../.venv/bin/ruff format --check app tests scripts
../.venv/bin/ruff check app tests scripts
../.venv/bin/mypy app
../.venv/bin/python -m pytest
```
*(Real local model integration test):*
```bash
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 \
  ../.venv/bin/python -m pytest -m integration -s tests/test_integration.py
```

### Frontend Checks
From `frontend/`:
```bash
npm run typecheck
npm run lint
npm run build
npm test
```
