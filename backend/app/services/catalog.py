"""Validated, vector-row-aligned serving catalogue and exact cosine search."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

import numpy as np
import pandas as pd  # type: ignore[import-untyped]
from pandas.api.types import is_integer_dtype  # type: ignore[import-untyped]

from app.errors import ArtifactError, InvalidQuery, ProductNotFound, UnknownCategory

_REQUIRED_FILES = (
    "products.parquet",
    "image_embeddings.npy",
    "text_embeddings.npy",
    "manifest.json",
    "product_images.zip",
)
_REQUIRED_COLUMNS = ("vector_row", "item_id", "title_en", "product_type", "image_file")


def safe_relative_path(value: Any) -> str:
    """Validate a catalogue path using archive/POSIX rules, independent of host OS."""

    if not isinstance(value, str) or not value or "\x00" in value or "\\" in value:
        raise ArtifactError("Catalogue image_file values must be nonempty safe POSIX paths.")
    path = PurePosixPath(value)
    if (
        path.is_absolute()
        or value.startswith("/")
        or re.match(r"^[A-Za-z]:", value)
        or path.as_posix() != value
        or not path.parts
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise ArtifactError(
            f"Unsafe catalogue image path {value!r}; expected a relative POSIX path."
        )
    return value


@dataclass(frozen=True, slots=True)
class SearchHit:
    item_id: str
    title_en: str | None
    product_type: str
    similarity: float
    image_url: str


class CatalogIndex:
    """Immutable serving view of product metadata and normalized image vectors."""

    def __init__(
        self,
        products: pd.DataFrame,
        image_embeddings: np.ndarray,
        text_embeddings: np.ndarray,
        manifest: dict[str, Any],
        model_dimension: int,
    ) -> None:
        self.products = products
        self.image_embeddings = image_embeddings
        self.text_embeddings = text_embeddings
        self.manifest = manifest
        self.dimension = model_dimension
        self.count = len(products)
        self._item_rows = {item_id: row for row, item_id in enumerate(products["item_id"].tolist())}
        self._product_types = products["product_type"].to_numpy(dtype=object)
        raw_names = [str(value) for value in self._product_types]
        normalized_names = [name.strip().upper() for name in raw_names]
        self._category_names = dict(zip(normalized_names, raw_names, strict=True))
        if len(self._category_names) != len(set(raw_names)):
            raise ArtifactError(
                "Catalogue product_type values collide after trim/uppercase normalization."
            )
        counts = Counter(raw_names)
        self._category_rows = {
            normalized: np.flatnonzero(np.asarray(normalized_names, dtype=object) == normalized)
            for normalized in self._category_names
        }
        self.category_counts = [{"name": name, "count": counts[name]} for name in sorted(counts)]

    @classmethod
    def load(cls, catalog_dir: Path, model_dir: Path) -> CatalogIndex:
        catalog_dir = catalog_dir.expanduser()
        model_dir = model_dir.expanduser()
        for name in _REQUIRED_FILES:
            path = catalog_dir / name
            if not path.is_file():
                raise ArtifactError(f"Required catalogue asset is missing: {path}")
        config_path = model_dir / "config.json"
        if not config_path.is_file():
            raise ArtifactError(f"Required model configuration is missing: {config_path}")

        try:
            manifest = json.loads((catalog_dir / "manifest.json").read_text(encoding="utf-8"))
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
        if model_config.get("model_type") != "clip" or "CLIPModel" not in model_config.get(
            "architectures", []
        ):
            raise ArtifactError(
                "Saved model config must describe the supplied Transformers CLIPModel checkpoint."
            )
        declared_count = manifest.get("products")
        if (
            not isinstance(declared_count, int)
            or isinstance(declared_count, bool)
            or declared_count < 1
        ):
            raise ArtifactError("manifest.json must declare a positive integer products count.")
        declared_dimension = manifest.get("embedding_dim")
        text_config = model_config.get("text_config", {})
        vision_config = model_config.get("vision_config", {})
        text_projection = (
            text_config.get("projection_dim") if isinstance(text_config, dict) else None
        )
        vision_projection = (
            vision_config.get("projection_dim") if isinstance(vision_config, dict) else None
        )
        projection_dimension = model_config.get("projection_dim") or text_projection
        if not isinstance(declared_dimension, int) or declared_dimension < 1:
            raise ArtifactError("manifest.json must declare a positive integer embedding_dim.")
        if (
            not isinstance(projection_dimension, int)
            or projection_dimension != declared_dimension
            or text_projection != declared_dimension
            or vision_projection != declared_dimension
        ):
            raise ArtifactError(
                "Model projection_dim and manifest embedding_dim disagree; "
                "use a matching model/catalogue set."
            )
        if manifest.get("dtype") != "float32":
            raise ArtifactError(
                "Only manifest dtype float32 is supported for this serving catalogue."
            )
        if manifest.get("normalized") is not True:
            raise ArtifactError("manifest.json must declare normalized=true for cosine retrieval.")
        if manifest.get("image_path_column") != "image_file":
            raise ArtifactError(
                "manifest image_path_column must match the serving photo column 'image_file'."
            )
        archive_declaration = manifest.get("images_archive")
        if archive_declaration != "product_images.zip":
            raise ArtifactError(
                "manifest images_archive must identify the supplied "
                "product_images.zip catalogue asset."
            )

        try:
            products = pd.read_parquet(catalog_dir / "products.parquet")
        except (OSError, ValueError, ImportError) as exc:
            raise ArtifactError(
                f"Could not read products.parquet; install a Parquet engine "
                f"and verify the file: {exc}"
            ) from exc
        missing_columns = sorted(set(_REQUIRED_COLUMNS) - set(products.columns))
        if missing_columns:
            raise ArtifactError(
                f"products.parquet is missing serving columns: {', '.join(missing_columns)}"
            )
        row_count = len(products)
        if row_count == 0 or row_count != declared_count:
            raise ArtifactError(
                f"Catalogue row count ({row_count}) does not match manifest "
                f"products ({declared_count})."
            )
        vector_rows = products["vector_row"]
        if vector_rows.isna().any() or not is_integer_dtype(vector_rows.dtype):
            raise ArtifactError("vector_row must contain non-null integer row indexes.")
        vector_numbers = vector_rows.to_numpy(dtype=np.int64, copy=False)
        if len(np.unique(vector_numbers)) != row_count:
            raise ArtifactError("vector_row contains duplicate embedding row indexes.")
        expected_rows = np.arange(row_count, dtype=np.int64)
        if not np.array_equal(np.sort(vector_numbers), expected_rows):
            raise ArtifactError("vector_row must cover exactly the contiguous range 0 through N-1.")

        ids = products["item_id"]
        if ids.isna().any() or any(
            not isinstance(value, str) or not value.strip() for value in ids
        ):
            raise ArtifactError("item_id values must be nonempty strings.")
        if ids.duplicated().any():
            raise ArtifactError("item_id values must be unique.")
        if products["product_type"].isna().any() or any(
            not isinstance(value, str) or not value.strip() for value in products["product_type"]
        ):
            raise ArtifactError(
                "product_type values must be nonempty strings for category filtering."
            )
        if products["title_en"].isna().any() or any(
            not isinstance(value, str) for value in products["title_en"]
        ):
            raise ArtifactError("title_en values must be non-null strings for product results.")
        paths = [safe_relative_path(value) for value in products["image_file"].tolist()]
        if len(set(paths)) != row_count:
            raise ArtifactError("image_file paths must be unique in the serving catalogue.")

        # Metadata alone is sorted by vector_row; matrices remain in their original row order.
        products = products.assign(_validated_image_file=paths)
        products = products.sort_values("vector_row", kind="stable").reset_index(drop=True)
        products["image_file"] = products.pop("_validated_image_file")

        arrays: dict[str, np.ndarray] = {}
        for name in ("image_embeddings.npy", "text_embeddings.npy"):
            try:
                matrix = np.load(catalog_dir / name, allow_pickle=False, mmap_mode="r")
            except (OSError, ValueError) as exc:
                raise ArtifactError(
                    f"Could not safely load {name} with allow_pickle=False: {exc}"
                ) from exc
            if matrix.ndim != 2 or matrix.shape != (row_count, declared_dimension):
                raise ArtifactError(
                    f"{name} has shape {matrix.shape}; expected "
                    f"({row_count}, {declared_dimension})."
                )
            if matrix.dtype != np.dtype("float32"):
                raise ArtifactError(f"{name} has dtype {matrix.dtype}; expected float32.")
            _validate_embeddings(name, matrix)
            arrays[name] = matrix

        archive_column = manifest.get("image_path_column")
        if archive_column != "image_file":
            raise ArtifactError("Manifest photo column must be image_file.")
        return cls(
            products=products,
            image_embeddings=arrays["image_embeddings.npy"],
            text_embeddings=arrays["text_embeddings.npy"],
            manifest=manifest,
            model_dimension=declared_dimension,
        )

    @property
    def image_paths(self) -> tuple[str, ...]:
        return tuple(self.products["image_file"].tolist())

    @property
    def product_types(self) -> tuple[str, ...]:
        return tuple(self.products["product_type"].tolist())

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
        row = self._item_rows.get(item_id)
        if row is None:
            raise ProductNotFound(f"Product {item_id!r} was not found.")
        product = self.products.iloc[row]
        image_id = product.get("image_id")
        return {
            "item_id": str(product["item_id"]),
            "title_en": str(product["title_en"]),
            "product_type": str(product["product_type"]),
            "image_id": str(image_id) if isinstance(image_id, str) else None,
            "image_url": _image_url(str(product["image_file"])),
        }

    def get_embedding(self, item_id: str) -> np.ndarray:
        row = self._item_rows.get(item_id)
        if row is None:
            raise ProductNotFound(f"Product {item_id!r} was not found.")
        return np.asarray(self.image_embeddings[row], dtype=np.float32)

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
        if effective_category is None:
            candidates = np.arange(self.count, dtype=np.int64)
        else:
            candidates = self._category_rows.get(
                effective_category.strip().upper(), np.empty(0, dtype=np.int64)
            )
        if len(candidates) == 0:
            return effective_category, []
        # One query against the gallery: never form a gallery-by-gallery matrix.
        scores = np.asarray(self.image_embeddings[candidates] @ query, dtype=np.float32)
        if not np.isfinite(scores).all():
            raise ArtifactError(
                "Cosine scoring produced non-finite values from the loaded image index."
            )
        order = np.lexsort((candidates, -scores))
        selected = order[: min(top_k, len(order))]
        hits: list[SearchHit] = []
        for position in selected.tolist():
            row = int(candidates[position])
            product = self.products.iloc[row]
            hits.append(
                SearchHit(
                    item_id=str(product["item_id"]),
                    title_en=str(product["title_en"]),
                    product_type=str(product["product_type"]),
                    similarity=float(scores[position]),
                    image_url=_image_url(str(product["image_file"])),
                )
            )
        return effective_category, hits

    def hybrid_search(
        self, query_text: str, vector: np.ndarray, top_k: int, category: str | None = None
    ) -> tuple[str | None, list[SearchHit]]:
        """Fuse semantic cosine ranking with keyword overlap via Reciprocal Rank Fusion."""

        effective_category, semantic_hits = self.search(
            vector, min(max(top_k * 5, 50), 20), category
        )
        # Re-use full candidate scoring for keyword + semantic fusion over top-100 semantic.
        query = np.asarray(vector, dtype=np.float32)
        norm = float(np.linalg.norm(query))
        if norm > 0:
            query = query / norm
        if effective_category is None:
            candidates = np.arange(self.count, dtype=np.int64)
        else:
            candidates = self._category_rows.get(
                effective_category.strip().upper(), np.empty(0, dtype=np.int64)
            )
        if len(candidates) == 0:
            return effective_category, []

        scores = np.asarray(self.image_embeddings[candidates] @ query, dtype=np.float32)
        semantic_order = np.lexsort((candidates, -scores))
        semantic_ranks: dict[int, int] = {
            int(candidates[pos]): rank + 1
            for rank, pos in enumerate(semantic_order[: max(top_k * 5, 50)].tolist())
        }

        tokens = [tok for tok in re.findall(r"[a-z0-9]+", query_text.lower()) if len(tok) > 1]
        keyword_scores: list[tuple[int, int, float]] = []
        if tokens:
            titles = self.products["title_en"].tolist()
            types = self.products["product_type"].tolist()
            for row_idx in candidates.tolist():
                haystack = f"{titles[row_idx]} {types[row_idx]}".lower()
                matches = sum(1 for tok in tokens if tok in haystack)
                if matches > 0:
                    keyword_scores.append(
                        (
                            matches,
                            -row_idx,
                            float(scores[row_idx == candidates][0])
                            if effective_category
                            else float(scores[row_idx]),
                        )
                    )
            keyword_scores.sort(key=lambda item: (item[0], item[2], item[1]), reverse=True)

        keyword_ranks: dict[int, int] = {
            -neg_row: rank + 1
            for rank, (_, neg_row, _) in enumerate(keyword_scores[: max(top_k * 5, 50)])
        }

        score_by_row = {int(candidates[idx]): float(scores[idx]) for idx in range(len(candidates))}
        candidate_pool = set(semantic_ranks) | set(keyword_ranks)
        fused: list[tuple[float, float, int]] = []
        for row_idx in candidate_pool:
            rrf = 0.0
            if row_idx in semantic_ranks:
                rrf += 1.0 / (60.0 + semantic_ranks[row_idx])
            if row_idx in keyword_ranks:
                rrf += 1.0 / (60.0 + keyword_ranks[row_idx])
            fused.append((rrf, score_by_row[row_idx], -row_idx))
        fused.sort(reverse=True)

        hits: list[SearchHit] = []
        for _, sim, neg_row in fused[:top_k]:
            row = -neg_row
            product = self.products.iloc[row]
            hits.append(
                SearchHit(
                    item_id=str(product["item_id"]),
                    title_en=str(product["title_en"]),
                    product_type=str(product["product_type"]),
                    similarity=sim,
                    image_url=_image_url(str(product["image_file"])),
                )
            )
        return effective_category, hits if hits else semantic_hits[:top_k]

    def close(self) -> None:
        for matrix in (self.image_embeddings, self.text_embeddings):
            mmap = getattr(matrix, "_mmap", None)
            if mmap is not None:
                mmap.close()


def _validate_embeddings(name: str, matrix: np.ndarray) -> None:
    chunk_size = 2048
    for start in range(0, matrix.shape[0], chunk_size):
        block = np.asarray(matrix[start : start + chunk_size])
        if not np.isfinite(block).all():
            raise ArtifactError(f"{name} contains NaN or infinite values in rows {start} onward.")
        norms = np.linalg.norm(block, axis=1)
        if not np.all(np.isfinite(norms)) or not np.allclose(norms, 1.0, atol=1e-3, rtol=0.0):
            raise ArtifactError(
                f"{name} must contain L2-normalized vectors; invalid norms near row {start}."
            )


def _image_url(image_file: str) -> str:
    return f"/assets/{image_file}"
