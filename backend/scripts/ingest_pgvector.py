"""Ingest the validated CLIP catalogue and embeddings into PostgreSQL + pgvector."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import psycopg
from pgvector.psycopg import register_vector

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings  # noqa: E402
from app.services.catalog import CatalogIndex  # noqa: E402


def ingest(database_url: str, catalog_dir: Path, model_dir: Path, if_empty: bool = False) -> None:
    started = time.perf_counter()
    if if_empty:
        try:
            with psycopg.connect(database_url) as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT COUNT(*) FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name = 'products';"
                )
                exists = cur.fetchone()
                if exists and exists[0] > 0:
                    cur.execute("SELECT COUNT(*) FROM products;")
                    row_count = cur.fetchone()
                    if row_count and row_count[0] > 0:
                        print(
                            f"PostgreSQL products table already has {row_count[0]} rows; "
                            "skipping ingestion."
                        )
                        return
        except psycopg.Error:
            pass

    print(f"Loading and validating catalogue from {catalog_dir}...")
    catalog = CatalogIndex.load(catalog_dir, model_dir)
    dim = catalog.dimension
    print(f"Validated {catalog.count} products (dim={dim}). Connecting to PostgreSQL...")

    try:
        with psycopg.connect(database_url) as conn:
            with conn.cursor() as cur:
                cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
            conn.commit()
            register_vector(conn)

            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    CREATE TABLE IF NOT EXISTS products (
                        item_id TEXT PRIMARY KEY,
                        vector_row INTEGER NOT NULL UNIQUE,
                        title_en TEXT NOT NULL,
                        product_type TEXT NOT NULL,
                        image_id TEXT,
                        image_file TEXT NOT NULL UNIQUE,
                        image_embedding vector({dim}) NOT NULL,
                        text_embedding vector({dim}) NOT NULL
                    );
                    """
                )
                cur.execute("TRUNCATE TABLE products;")

                has_image_id = "image_id" in catalog.products.columns
                rows = catalog.products.itertuples(index=False)
                print("Streaming rows via COPY...")
                with cur.copy(
                    "COPY products (item_id, vector_row, title_en, product_type, "
                    "image_id, image_file, image_embedding, text_embedding) FROM STDIN"
                ) as copy:
                    for row in rows:
                        vrow = int(row.vector_row)
                        raw_image_id = getattr(row, "image_id", None) if has_image_id else None
                        image_id = str(raw_image_id) if isinstance(raw_image_id, str) else None
                        copy.write_row(
                            (
                                str(row.item_id),
                                vrow,
                                str(row.title_en),
                                str(row.product_type),
                                image_id,
                                str(row.image_file),
                                catalog.image_embeddings[vrow],
                                catalog.text_embeddings[vrow],
                            )
                        )

                print("Creating indexes (product_type + FTS GIN + HNSW cosine index)...")
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_products_product_type "
                    "ON products (product_type);"
                )
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_products_fts ON products "
                    "USING gin (to_tsvector('english', title_en || ' ' || product_type));"
                )
                cur.execute(
                    "CREATE INDEX IF NOT EXISTS idx_products_image_embedding_hnsw "
                    "ON products USING hnsw (image_embedding vector_cosine_ops) "
                    "WITH (m = 16, ef_construction = 64);"
                )
                cur.execute("ANALYZE products;")
            conn.commit()
    finally:
        catalog.close()

    elapsed = time.perf_counter() - started
    print(f"Done! Ingested {catalog.count} products into pgvector in {elapsed:.2f}s.")


def main() -> None:
    settings = Settings()
    parser = argparse.ArgumentParser(description="Ingest product catalogue into pgvector.")
    parser.add_argument(
        "--database-url",
        default=settings.database_url,
        help="PostgreSQL connection URL (defaults to MULTIMODEL_DATABASE_URL).",
    )
    parser.add_argument("--catalog-dir", type=Path, default=settings.catalog_dir)
    parser.add_argument("--model-dir", type=Path, default=settings.model_dir)
    parser.add_argument(
        "--if-empty",
        action="store_true",
        help="Skip ingestion if the products table already contains rows.",
    )
    args = parser.parse_args()
    if not args.database_url:
        raise SystemExit("Error: --database-url or MULTIMODEL_DATABASE_URL must be set.")
    ingest(args.database_url, args.catalog_dir, args.model_dir, if_empty=args.if_empty)


if __name__ == "__main__":
    main()
