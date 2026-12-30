"""Replaceable retrieval service connecting the model encoder and catalogue index."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from PIL import Image

from app.config import Settings
from app.errors import ArtifactError, InvalidQuery
from app.services.assets import prepare_image_cache
from app.services.catalog import CatalogIndex, SearchHit
from app.services.encoder import ClipEncoder
from app.services.pgvector_catalog import PgVectorCatalog


class CatalogBackend(Protocol):
    """Common interface implemented by in-memory NumPy and pgvector catalogues."""

    dimension: int
    count: int
    manifest: dict[str, Any]

    @property
    def image_paths(self) -> tuple[str, ...]: ...

    def resolve_category(self, category: str | None) -> str | None: ...

    def categories(self) -> list[dict[str, Any]]: ...

    def get_product(self, item_id: str) -> dict[str, Any]: ...

    def get_embedding(self, item_id: str) -> np.ndarray: ...

    def search(
        self, vector: np.ndarray, top_k: int, category: str | None = None
    ) -> tuple[str | None, list[SearchHit]]: ...

    def hybrid_search(
        self, query_text: str, vector: np.ndarray, top_k: int, category: str | None = None
    ) -> tuple[str | None, list[SearchHit]]: ...

    def close(self) -> None: ...


class ProductSearchService:
    """Routes depend on this service, not on NumPy matrix or SQL details."""

    def __init__(
        self, catalog: CatalogBackend, encoder: ClipEncoder, settings: Settings, image_dir: Path
    ) -> None:
        if catalog.dimension != encoder.projection_dim:
            raise ArtifactError(
                f"Model projection dimension {encoder.projection_dim} does not "
                f"match catalogue dimension {catalog.dimension}."
            )
        self.catalog = catalog
        self.encoder = encoder
        self.settings = settings
        self.image_dir = image_dir
        self.device_name = encoder.device_name
        self.model_name = "epoch_02"
        self.ready = True

    def categories(self) -> list[dict[str, Any]]:
        return self.catalog.categories()

    def get_product(self, item_id: str) -> dict[str, Any]:
        return self.catalog.get_product(item_id)

    def search_text(
        self, query: str, top_k: int, category: str | None, mode: str = "semantic"
    ) -> dict[str, Any]:
        total_start = time.perf_counter()
        self._validate_top_k(top_k)
        effective_category = self.catalog.resolve_category(category)

        encode_start = time.perf_counter()
        vector = self.encoder.encode_text(
            query,
            max_query_chars=self.settings.max_query_chars,
            cuda_autocast=self.settings.cuda_autocast,
        )
        encode_ms = round((time.perf_counter() - encode_start) * 1000.0, 2)

        db_start = time.perf_counter()
        if mode == "hybrid":
            resolved_category, hits = self.catalog.hybrid_search(
                query, vector, top_k, effective_category
            )
        else:
            resolved_category, hits = self.catalog.search(vector, top_k, effective_category)
        db_ms = round((time.perf_counter() - db_start) * 1000.0, 2)
        total_ms = round((time.perf_counter() - total_start) * 1000.0, 2)

        return {
            "count": len(hits),
            "category": resolved_category,
            "mode": mode,
            "timing": {"encode_ms": encode_ms, "db_ms": db_ms, "total_ms": total_ms},
            "results": hits,
        }

    def search_image(self, image: Image.Image, top_k: int, category: str | None) -> dict[str, Any]:
        total_start = time.perf_counter()
        self._validate_top_k(top_k)
        effective_category = self.catalog.resolve_category(category)

        encode_start = time.perf_counter()
        vector = self.encoder.encode_image(image, cuda_autocast=self.settings.cuda_autocast)
        encode_ms = round((time.perf_counter() - encode_start) * 1000.0, 2)

        db_start = time.perf_counter()
        resolved_category, hits = self.catalog.search(vector, top_k, effective_category)
        db_ms = round((time.perf_counter() - db_start) * 1000.0, 2)
        total_ms = round((time.perf_counter() - total_start) * 1000.0, 2)

        return {
            "count": len(hits),
            "category": resolved_category,
            "mode": "image",
            "timing": {"encode_ms": encode_ms, "db_ms": db_ms, "total_ms": total_ms},
            "results": hits,
        }

    def search_similar(
        self, item_id: str, top_k: int, category: str | None = None
    ) -> dict[str, Any]:
        total_start = time.perf_counter()
        self._validate_top_k(top_k)
        effective_category = self.catalog.resolve_category(category)

        db_start = time.perf_counter()
        vector = self.catalog.get_embedding(item_id)
        fetch_k = min(top_k + 1, self.settings.max_top_k)
        resolved_category, raw_hits = self.catalog.search(vector, fetch_k, effective_category)
        hits = [hit for hit in raw_hits if hit.item_id != item_id][:top_k]
        db_ms = round((time.perf_counter() - db_start) * 1000.0, 2)
        total_ms = round((time.perf_counter() - total_start) * 1000.0, 2)

        return {
            "count": len(hits),
            "category": resolved_category,
            "mode": "similar",
            "timing": {"encode_ms": 0.0, "db_ms": db_ms, "total_ms": total_ms},
            "results": hits,
        }

    def _validate_top_k(self, top_k: int) -> None:
        if top_k < 1 or top_k > self.settings.max_top_k:
            raise InvalidQuery(f"top_k must be between 1 and {self.settings.max_top_k}.")

    def close(self) -> None:
        self.ready = False
        self.encoder.close()
        self.catalog.close()


def build_search_service(settings: Settings) -> ProductSearchService:
    """Validate model/catalogue/image assets, prepare photos, then load CLIP locally."""

    catalog: CatalogBackend = (
        PgVectorCatalog.load(settings)
        if settings.database_url
        else CatalogIndex.load(settings.catalog_dir, settings.model_dir)
    )
    archive_name = catalog.manifest["images_archive"]
    archive_path = settings.catalog_dir / archive_name
    image_dir = prepare_image_cache(
        archive_path,
        settings.image_cache_dir,
        catalog.image_paths,
        lock_timeout_seconds=settings.cache_lock_timeout_seconds,
    )
    encoder = ClipEncoder.load(settings.model_dir, settings.device)
    return ProductSearchService(catalog, encoder, settings, image_dir=image_dir)
