"""Unit tests for PgVectorCatalog using an in-memory fake psycopg pool."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any

import numpy as np
import pytest

from app.config import Settings
from app.errors import InvalidQuery, ProductNotFound, UnknownCategory
from app.services.pgvector_catalog import PgVectorCatalog


class _FakeCursor:
    def __init__(self, rows: list[tuple[Any, ...]] | None = None) -> None:
        self._rows = rows or []
        self.executed: list[tuple[str, Any]] = []

    def execute(self, sql: str, params: Any = None) -> None:
        self.executed.append((sql, params))

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)

    def __enter__(self) -> _FakeCursor:
        return self

    def __exit__(self, *args: object) -> None:
        return None


class _FakeConnection:
    def __init__(self, cursor: _FakeCursor) -> None:
        self._cursor = cursor

    def cursor(self) -> _FakeCursor:
        return self._cursor


class _FakePool:
    def __init__(self, cursor: _FakeCursor) -> None:
        self._cursor = cursor
        self.closed = False

    @contextmanager
    def connection(self) -> Any:
        yield _FakeConnection(self._cursor)

    def close(self) -> None:
        self.closed = True


def _make_catalog(cursor: _FakeCursor) -> PgVectorCatalog:
    return PgVectorCatalog(
        pool=_FakePool(cursor),  # type: ignore[arg-type]
        manifest={"checkpoint": "epoch_02", "images_archive": "product_images.zip"},
        model_dimension=4,
        category_counts=[{"name": "SHOES", "count": 2}, {"name": "WATCH", "count": 1}],
        category_names={"SHOES": "SHOES", "WATCH": "WATCH"},
        image_paths=("images/001/a.jpg", "images/001/b.jpg", "images/001/c.jpg"),
        count=3,
        hnsw_ef_search=120,
    )


def test_pgvector_catalog_categories_and_resolve() -> None:
    catalog = _make_catalog(_FakeCursor())
    assert catalog.categories() == [{"name": "SHOES", "count": 2}, {"name": "WATCH", "count": 1}]
    assert catalog.resolve_category("  shoes ") == "SHOES"
    assert catalog.resolve_category("  ") is None
    assert catalog.resolve_category(None) is None
    with pytest.raises(UnknownCategory):
        catalog.resolve_category("HATS")


def test_pgvector_catalog_get_product_found_and_missing() -> None:
    found_cursor = _FakeCursor(
        rows=[("B001", "Running Shoe", "SHOES", "img-1", "images/001/a.jpg")]
    )
    catalog = _make_catalog(found_cursor)
    product = catalog.get_product("B001")
    assert product == {
        "item_id": "B001",
        "title_en": "Running Shoe",
        "product_type": "SHOES",
        "image_id": "img-1",
        "image_url": "/assets/images/001/a.jpg",
    }

    missing_catalog = _make_catalog(_FakeCursor(rows=[]))
    with pytest.raises(ProductNotFound):
        missing_catalog.get_product("NOPE")


def test_pgvector_catalog_search_executes_hnsw_and_normalizes_query() -> None:
    cursor = _FakeCursor(rows=[("B001", "Running Shoe", "SHOES", "images/001/a.jpg", 0.9125)])
    catalog = _make_catalog(cursor)
    category, hits = catalog.search(np.array([3.0, 4.0, 0.0, 0.0], dtype=np.float32), 5, "shoes")

    assert category == "SHOES"
    assert len(hits) == 1
    assert hits[0].item_id == "B001"
    assert hits[0].similarity == pytest.approx(0.9125)
    assert hits[0].image_url == "/assets/images/001/a.jpg"

    assert cursor.executed[0][0] == "SET LOCAL hnsw.ef_search = 120"
    sql, params = cursor.executed[1]
    assert "WHERE product_type = %s" in sql
    assert params[1] == "SHOES"
    assert np.allclose(params[0], np.array([0.6, 0.8, 0.0, 0.0], dtype=np.float32))


def test_pgvector_catalog_search_rejects_invalid_vectors() -> None:
    catalog = _make_catalog(_FakeCursor())
    with pytest.raises(InvalidQuery):
        catalog.search(np.zeros(4, dtype=np.float32), 5)
    with pytest.raises(InvalidQuery):
        catalog.search(np.array([1.0, 2.0], dtype=np.float32), 5)
    with pytest.raises(InvalidQuery):
        catalog.search(np.array([1.0, np.nan, 0.0, 0.0], dtype=np.float32), 5)
    with pytest.raises(InvalidQuery):
        catalog.search(np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32), 0)


def test_pgvector_catalog_close_closes_pool() -> None:
    cursor = _FakeCursor()
    catalog = _make_catalog(cursor)
    catalog.close()
    assert catalog._pool.closed is True  # type: ignore[attr-defined]


def test_settings_database_pool_validation() -> None:
    with pytest.raises(ValueError, match="database_pool_min"):
        Settings(database_pool_min=6, database_pool_max=2)


def test_pgvector_catalog_get_embedding_and_hybrid_search() -> None:
    class _FakeVector:
        def __init__(self, arr: np.ndarray) -> None:
            self._arr = arr

        def to_numpy(self) -> np.ndarray:
            return self._arr

    emb = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
    emb_cursor = _FakeCursor(rows=[(_FakeVector(emb),)])
    catalog = _make_catalog(emb_cursor)
    loaded = catalog.get_embedding("B001")
    assert np.allclose(loaded, emb)

    missing_catalog = _make_catalog(_FakeCursor(rows=[]))
    with pytest.raises(ProductNotFound):
        missing_catalog.get_embedding("MISSING")

    hybrid_cursor = _FakeCursor(rows=[("B001", "Running Shoe", "SHOES", "images/001/a.jpg", 0.88)])
    hybrid_catalog = _make_catalog(hybrid_cursor)
    cat, hits = hybrid_catalog.hybrid_search(
        "running shoe", np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32), 5, "shoes"
    )
    assert cat == "SHOES"
    assert len(hits) == 1
    assert hits[0].item_id == "B001"
    assert "FULL OUTER JOIN keyword" in hybrid_cursor.executed[1][0]
