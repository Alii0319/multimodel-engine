"""Benchmark CLIP encoding, exact NumPy cosine, pgvector HNSW, and Hybrid RRF retrieval."""

from __future__ import annotations

import os
import statistics
import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

from app.config import Settings  # noqa: E402
from app.services.catalog import CatalogIndex  # noqa: E402
from app.services.encoder import ClipEncoder  # noqa: E402
from app.services.pgvector_catalog import PgVectorCatalog  # noqa: E402

BENCHMARK_QUERIES: list[tuple[str, set[str]]] = [
    ("black running shoes", {"SHOES", "SANDAL", "BOOT"}),
    ("analog wristwatch", {"WATCH"}),
    ("stainless steel water bottle", {"DRINKING_CUP", "BOTTLE", "WATER_BOTTLE", "PITCHER"}),
    ("wooden wardrobe", {"WARDROBE", "CABINET", "FURNITURE"}),
    ("leather backpack", {"BACKPACK", "HANDBAG", "BAG"}),
    ("polarized sunglasses", {"SUNGLASSES", "EYEGLASSES"}),
    ("wireless headphones", {"HEADPHONES", "SPEAKER"}),
    ("office desk chair", {"CHAIR", "STOOL"}),
    ("ceramic coffee mug", {"DRINKING_CUP", "MUG", "CUP"}),
    ("mens cotton t-shirt", {"SHIRT", "T_SHIRT", "APPAREL"}),
]


def run_benchmark() -> None:
    settings = Settings()
    if not settings.database_url:
        raise SystemExit("MULTIMODEL_DATABASE_URL must be set to benchmark pgvector.")

    print("Loading CLIP encoder, NumPy CatalogIndex, and PgVectorCatalog...")
    encoder = ClipEncoder.load(settings.model_dir, settings.device)
    numpy_cat = CatalogIndex.load(settings.catalog_dir, settings.model_dir)
    pg_cat = PgVectorCatalog.load(settings)

    try:
        # Warmup one query so caches/JIT/pools are hot
        warm_vec = encoder.encode_text(
            "warmup query",
            max_query_chars=settings.max_query_chars,
            cuda_autocast=settings.cuda_autocast,
        )
        numpy_cat.search(warm_vec, 10)
        pg_cat.search(warm_vec, 10)
        pg_cat.hybrid_search("warmup query", warm_vec, 10)

        encode_times: list[float] = []
        numpy_times: list[float] = []
        hnsw_times: list[float] = []
        hybrid_times: list[float] = []
        recall_at_5: list[float] = []
        recall_at_10: list[float] = []
        sem_cat_prec5: list[float] = []
        hyb_cat_prec5: list[float] = []

        for query, expected_cats in BENCHMARK_QUERIES:
            t0 = time.perf_counter()
            vec = encoder.encode_text(
                query,
                max_query_chars=settings.max_query_chars,
                cuda_autocast=settings.cuda_autocast,
            )
            encode_times.append((time.perf_counter() - t0) * 1000.0)

            t0 = time.perf_counter()
            _, exact_10 = numpy_cat.search(vec, 10)
            numpy_times.append((time.perf_counter() - t0) * 1000.0)

            t0 = time.perf_counter()
            _, hnsw_10 = pg_cat.search(vec, 10)
            hnsw_times.append((time.perf_counter() - t0) * 1000.0)

            t0 = time.perf_counter()
            _, hybrid_5 = pg_cat.hybrid_search(query, vec, 5)
            hybrid_times.append((time.perf_counter() - t0) * 1000.0)

            exact_ids_5 = {h.item_id for h in exact_10[:5]}
            hnsw_ids_5 = {h.item_id for h in hnsw_10[:5]}
            exact_ids_10 = {h.item_id for h in exact_10}
            hnsw_ids_10 = {h.item_id for h in hnsw_10}

            recall_at_5.append(len(exact_ids_5 & hnsw_ids_5) / 5.0)
            recall_at_10.append(len(exact_ids_10 & hnsw_ids_10) / 10.0)

            sem_cat_prec5.append(
                sum(1 for h in hnsw_10[:5] if h.product_type in expected_cats) / 5.0
            )
            hyb_cat_prec5.append(
                sum(1 for h in hybrid_5[:5] if h.product_type in expected_cats) / 5.0
            )

        print("\n=== Benchmark Summary (28,999 products, 512-dim CLIP, CPU) ===")
        print(f"Queries evaluated       : {len(BENCHMARK_QUERIES)}")
        print(f"CLIP encode mean        : {statistics.mean(encode_times):.2f} ms")
        print(f"NumPy exact cosine mean : {statistics.mean(numpy_times):.2f} ms")
        print(f"pgvector HNSW mean      : {statistics.mean(hnsw_times):.2f} ms")
        print(f"pgvector Hybrid RRF mean: {statistics.mean(hybrid_times):.2f} ms")
        print(f"HNSW Recall@5 vs Exact  : {statistics.mean(recall_at_5) * 100:.1f}%")
        print(f"HNSW Recall@10 vs Exact : {statistics.mean(recall_at_10) * 100:.1f}%")
        print(f"Semantic Category P@5   : {statistics.mean(sem_cat_prec5) * 100:.1f}%")
        print(f"Hybrid Category P@5     : {statistics.mean(hyb_cat_prec5) * 100:.1f}%")
    finally:
        pg_cat.close()
        numpy_cat.close()
        encoder.close()


if __name__ == "__main__":
    run_benchmark()
