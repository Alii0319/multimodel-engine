"""PostgreSQL + pgvector retrieval backend matching the CatalogIndex interface."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from pgvector.psycopg import register_vector
from psycopg import Connection
from psycopg import Error as PsycopgError
from psycopg_pool import ConnectionPool

from app.config import Settings
from app.errors import ArtifactError, InvalidQuery, ProductNotFound, UnknownCategory
from app.services.catalog import SearchHit, _image_url, safe_relative_path


class PgVectorCatalog:
    """Pgvector-backed serving view of product metadata and normalized image vectors."""

    def __init__(
        self,
        pool: ConnectionPool[Connection[Any]],
        manifest: dict[str, Any],
        model_dimension: int,
        category_counts: list[dict[str, Any]],
        category_names: dict[str, str],
        image_paths: tuple[str, ...],
        count: int,
        hnsw_ef_search: int = 100,
    ) -> None:
        self._pool = pool
        self.manifest = manifest
        self.dimension = model_dimension
        self.category_counts = category_counts
        self._category_names = category_names
        self._image_paths = image_paths
        self.count = count
        self.hnsw_ef_search = hnsw_ef_search

    @classmethod
    def load(cls, settings: Settings) -> PgVectorCatalog:
        if not settings.database_url:
            raise ArtifactError("MULTIMODEL_DATABASE_URL must be set to use PgVectorCatalog.")

        manifest, dimension = _read_manifest_and_model_dim(settings.catalog_dir, settings.model_dir)

        def configure_conn(conn: Connection[Any]) -> None:
            register_vector(conn)

        pool: ConnectionPool[Connection[Any]] = ConnectionPool(
            conninfo=settings.database_url,
            min_size=settings.database_pool_min,
            max_size=settings.database_pool_max,
            configure=configure_conn,
            open=True,
        )
        try:
            with pool.connection() as conn, conn.cursor() as cur:
                cur.execute(
                    "SELECT product_type, COUNT(*) FROM products "
                    "GROUP BY product_type ORDER BY product_type"
                )
                cat_rows = cur.fetchall()
                cur.execute("SELECT image_file FROM products ORDER BY vector_row ASC")
                path_rows = cur.fetchall()
        except PsycopgError as exc:
            pool.close()
            raise ArtifactError(
                "Could not load catalogue from PostgreSQL/pgvector; ensure the database is "
                f"running and seeded via backend/scripts/ingest_pgvector.py: {exc}"
            ) from exc

        if not path_rows:
            pool.close()
            raise ArtifactError(
                "PostgreSQL products table is empty; run backend/scripts/ingest_pgvector.py."
            )

        category_counts: list[dict[str, Any]] = []
        category_names: dict[str, str] = {}
        for raw_name, raw_count in cat_rows:
            name = str(raw_name)
            normalized = name.strip().upper()
            if normalized in category_names:
                pool.close()
                raise ArtifactError(
                    "Catalogue product_type values collide after trim/uppercase normalization."
                )
            category_names[normalized] = name
            category_counts.append({"name": name, "count": int(raw_count)})

        image_paths = tuple(safe_relative_path(row[0]) for row in path_rows)
        return cls(
            pool=pool,
            manifest=manifest,
            model_dimension=dimension,
            category_counts=category_counts,
            category_names=category_names,
            image_paths=image_paths,
            count=len(image_paths),
            hnsw_ef_search=settings.hnsw_ef_search,
        )

    @property
    def image_paths(self) -> tuple[str, ...]:
        return self._image_paths

    def resolve_category(self, category: str | None) -> str | None:
        if category is None:
            return None
        normalized = category.strip().upper()
        if not normalized:
            return None
        actual = self._category_names.get(normalized)
        if actual is None:
            raise UnknownCategory(
                f"Unknown category {normalized!r}; use a value returned by /api/v1/categories."
            )
        return actual

    def categories(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self.category_counts]

    def get_product(self, item_id: str) -> dict[str, Any]:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT item_id, title_en, product_type, image_id, image_file "
                "FROM products WHERE item_id = %s",
                (item_id,),
            )
            row = cur.fetchone()
        if row is None:
            raise ProductNotFound(f"Product {item_id!r} was not found.")
        raw_item_id, title_en, product_type, image_id, image_file = row
        return {
            "item_id": str(raw_item_id),
            "title_en": str(title_en),
            "product_type": str(product_type),
            "image_id": str(image_id) if isinstance(image_id, str) else None,
            "image_url": _image_url(str(image_file)),
        }

    def get_embedding(self, item_id: str) -> np.ndarray:
        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT image_embedding FROM products WHERE item_id = %s", (item_id,))
            row = cur.fetchone()
        if row is None:
            raise ProductNotFound(f"Product {item_id!r} was not found.")
        raw = row[0]
        if hasattr(raw, "to_numpy"):
            return np.asarray(raw.to_numpy(), dtype=np.float32)
        return np.asarray(raw, dtype=np.float32)

    def search(
        self, vector: np.ndarray, top_k: int, category: str | None = None
    ) -> tuple[str | None, list[SearchHit]]:
        if top_k < 1 or top_k > 20:
            raise InvalidQuery("top_k must be between 1 and 20.")
        query = np.asarray(vector, dtype=np.float32)
        if query.ndim != 1 or query.shape[0] != self.dimension:
            raise InvalidQuery(
                f"Query embedding must be a 1D vector of dimension {self.dimension}."
            )
        if not np.isfinite(query).all():
            raise InvalidQuery("Query embedding contains non-finite values.")
        norm = float(np.linalg.norm(query))
        if not math.isfinite(norm) or norm <= 0:
            raise InvalidQuery("Query embedding has zero or invalid norm.")
        query = query / norm

        effective_category = self.resolve_category(category)

        with self._pool.connection() as conn, conn.cursor() as cur:
            # SET LOCAL scopes hnsw.ef_search to the current transaction.
            cur.execute(f"SET LOCAL hnsw.ef_search = {int(self.hnsw_ef_search)}")
            if effective_category is None:
                cur.execute(
                    "SELECT item_id, title_en, product_type, image_file, "
                    "1.0 - (image_embedding <=> %s::vector) AS similarity "
                    "FROM products "
                    "ORDER BY image_embedding <=> %s::vector ASC, vector_row ASC "
                    "LIMIT %s",
                    (query, query, top_k),
                )
            else:
                cur.execute(
                    "SELECT item_id, title_en, product_type, image_file, "
                    "1.0 - (image_embedding <=> %s::vector) AS similarity "
                    "FROM products "
                    "WHERE product_type = %s "
                    "ORDER BY image_embedding <=> %s::vector ASC, vector_row ASC "
                    "LIMIT %s",
                    (query, effective_category, query, top_k),
                )
            rows = cur.fetchall()

        hits = [
            SearchHit(
                item_id=str(item_id),
                title_en=str(title_en),
                product_type=str(product_type),
                similarity=float(similarity),
                image_url=_image_url(str(image_file)),
            )
            for item_id, title_en, product_type, image_file, similarity in rows
        ]
        return effective_category, hits

    def hybrid_search(
        self, query_text: str, vector: np.ndarray, top_k: int, category: str | None = None
    ) -> tuple[str | None, list[SearchHit]]:
        """Fuse pgvector HNSW cosine ranking with PostgreSQL full-text search via RRF."""

        if top_k < 1 or top_k > 20:
            raise InvalidQuery("top_k must be between 1 and 20.")
        query = _validate_query_vector(vector, self.dimension)
        effective_category = self.resolve_category(category)
        pool_limit = max(top_k * 5, 50)

        with self._pool.connection() as conn, conn.cursor() as cur:
            cur.execute(f"SET LOCAL hnsw.ef_search = {int(self.hnsw_ef_search)}")
            if effective_category is None:
                cur.execute(
                    """
                    WITH semantic AS (
                        SELECT item_id, vector_row,
                               ROW_NUMBER() OVER (
                                   ORDER BY image_embedding <=> %s::vector ASC, vector_row ASC
                               ) AS r
                        FROM products
                        ORDER BY image_embedding <=> %s::vector ASC, vector_row ASC
                        LIMIT %s
                    ),
                    keyword AS (
                        SELECT item_id,
                               ROW_NUMBER() OVER (
                                   ORDER BY ts_rank_cd(
                                       to_tsvector('english', title_en || ' ' || product_type),
                                       plainto_tsquery('english', %s)
                                   ) DESC, vector_row ASC
                               ) AS r
                        FROM products
                        WHERE to_tsvector('english', title_en || ' ' || product_type)
                              @@ plainto_tsquery('english', %s)
                        LIMIT %s
                    ),
                    fused AS (
                        SELECT COALESCE(s.item_id, k.item_id) AS item_id,
                               COALESCE(1.0 / (60.0 + s.r), 0.0)
                               + COALESCE(1.0 / (60.0 + k.r), 0.0) AS rrf_score
                        FROM semantic s
                        FULL OUTER JOIN keyword k ON s.item_id = k.item_id
                    )
                    SELECT p.item_id, p.title_en, p.product_type, p.image_file,
                           1.0 - (p.image_embedding <=> %s::vector) AS similarity
                    FROM fused f
                    JOIN products p ON p.item_id = f.item_id
                    ORDER BY f.rrf_score DESC, similarity DESC, p.vector_row ASC
                    LIMIT %s
                    """,
                    (query, query, pool_limit, query_text, query_text, pool_limit, query, top_k),
                )
            else:
                cur.execute(
                    """
                    WITH semantic AS (
                        SELECT item_id, vector_row,
                               ROW_NUMBER() OVER (
                                   ORDER BY image_embedding <=> %s::vector ASC, vector_row ASC
                               ) AS r
                        FROM products
                        WHERE product_type = %s
                        ORDER BY image_embedding <=> %s::vector ASC, vector_row ASC
                        LIMIT %s
                    ),
                    keyword AS (
                        SELECT item_id,
                               ROW_NUMBER() OVER (
                                   ORDER BY ts_rank_cd(
                                       to_tsvector('english', title_en || ' ' || product_type),
                                       plainto_tsquery('english', %s)
                                   ) DESC, vector_row ASC
                               ) AS r
                        FROM products
                        WHERE product_type = %s
                          AND to_tsvector('english', title_en || ' ' || product_type)
                              @@ plainto_tsquery('english', %s)
                        LIMIT %s
                    ),
                    fused AS (
                        SELECT COALESCE(s.item_id, k.item_id) AS item_id,
                               COALESCE(1.0 / (60.0 + s.r), 0.0)
                               + COALESCE(1.0 / (60.0 + k.r), 0.0) AS rrf_score
                        FROM semantic s
                        FULL OUTER JOIN keyword k ON s.item_id = k.item_id
                    )
                    SELECT p.item_id, p.title_en, p.product_type, p.image_file,
                           1.0 - (p.image_embedding <=> %s::vector) AS similarity
                    FROM fused f
                    JOIN products p ON p.item_id = f.item_id
                    ORDER BY f.rrf_score DESC, similarity DESC, p.vector_row ASC
                    LIMIT %s
                    """,
                    (
                        query,
                        effective_category,
                        query,
                        pool_limit,
                        query_text,
                        effective_category,
                        query_text,
                        pool_limit,
                        query,
                        top_k,
                    ),
                )
            rows = cur.fetchall()

        hits = [
            SearchHit(
                item_id=str(item_id),
                title_en=str(title_en),
                product_type=str(product_type),
                similarity=float(similarity),
                image_url=_image_url(str(image_file)),
            )
            for item_id, title_en, product_type, image_file, similarity in rows
        ]
        return effective_category, hits

    def close(self) -> None:
        self._pool.close()


def _validate_query_vector(vector: np.ndarray, dimension: int) -> np.ndarray:
    query = np.asarray(vector, dtype=np.float32)
    if query.ndim != 1 or query.shape[0] != dimension:
        raise InvalidQuery(f"Query embedding must be a 1D vector of dimension {dimension}.")
    if not np.isfinite(query).all():
        raise InvalidQuery("Query embedding contains non-finite values.")
    norm = float(np.linalg.norm(query))
    if not math.isfinite(norm) or norm <= 0:
        raise InvalidQuery("Query embedding has zero or invalid norm.")
    return query / norm


def _read_manifest_and_model_dim(catalog_dir: Path, model_dir: Path) -> tuple[dict[str, Any], int]:
    manifest_path = catalog_dir.expanduser() / "manifest.json"
    config_path = model_dir.expanduser() / "config.json"
    if not manifest_path.is_file():
        raise ArtifactError(f"Required catalogue manifest is missing: {manifest_path}")
    if not config_path.is_file():
        raise ArtifactError(f"Required model configuration is missing: {config_path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        model_config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ArtifactError(
            f"Could not read the catalogue manifest or model config: {exc}"
        ) from exc

    if not isinstance(manifest, dict):
        raise ArtifactError("manifest.json must contain a JSON object.")
    if manifest.get("checkpoint") != "epoch_02":
        raise ArtifactError(
            "manifest checkpoint must identify the supplied epoch_02 serving checkpoint."
        )
    declared_dimension = manifest.get("embedding_dim")
    text_config = model_config.get("text_config", {})
    text_projection = text_config.get("projection_dim") if isinstance(text_config, dict) else None
    projection_dimension = model_config.get("projection_dim") or text_projection
    if not isinstance(declared_dimension, int) or declared_dimension < 1:
        raise ArtifactError("manifest.json must declare a positive integer embedding_dim.")
    if projection_dimension != declared_dimension:
        raise ArtifactError(
            "Model projection_dim and manifest embedding_dim disagree; "
            "use a matching model/catalogue set."
        )
    return manifest, declared_dimension
