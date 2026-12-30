from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from conftest import write_asset_bundle

from app.errors import ArtifactError, InvalidQuery, ProductNotFound, UnknownCategory
from app.services.catalog import CatalogIndex, safe_relative_path


def test_catalog_aligns_shuffled_metadata_to_vector_row(
    asset_bundle: tuple[Path, Path, Path],
) -> None:
    catalog_dir, model_dir, _ = asset_bundle
    index = CatalogIndex.load(catalog_dir, model_dir)

    assert index.products["vector_row"].tolist() == [0, 1, 2]
    assert index.products["item_id"].tolist() == ["watch-001", "swatch-001", "bottle-001"]
    assert index.products["image_row"].tolist() == [900, 4, 127]
    assert index.image_embeddings.shape == (3, 2)
    index.close()


def test_search_orders_cosine_scores_and_breaks_ties_by_vector_row(
    asset_bundle: tuple[Path, Path, Path],
) -> None:
    catalog_dir, model_dir, _ = asset_bundle
    index = CatalogIndex.load(catalog_dir, model_dir)

    category, hits = index.search(np.asarray([1, 0], dtype=np.float32), top_k=20)

    assert category is None
    assert [hit.item_id for hit in hits] == ["watch-001", "swatch-001", "bottle-001"]
    assert [hit.similarity for hit in hits] == pytest.approx([1.0, 1.0, 0.0])
    assert all(hit.image_url.startswith("/assets/") for hit in hits)
    index.close()


def test_category_matching_is_request_local_and_watch_is_not_swatch(
    asset_bundle: tuple[Path, Path, Path],
) -> None:
    catalog_dir, model_dir, _ = asset_bundle
    index = CatalogIndex.load(catalog_dir, model_dir)

    effective, watch = index.search(np.asarray([1, 0]), 5, " watch ")
    no_filter, all_hits = index.search(np.asarray([1, 0]), 5, None)
    swatch_category, swatch = index.search(np.asarray([1, 0]), 5, "swatch")

    assert effective == "WATCH"
    assert [hit.product_type for hit in watch] == ["WATCH"]
    assert no_filter is None
    assert {hit.product_type for hit in all_hits} == {"WATCH", "SWATCH", "BOTTLE"}
    assert swatch_category == "SWATCH"
    assert [hit.item_id for hit in swatch] == ["swatch-001"]
    index.close()


def test_category_counts_and_product_detail_use_real_metadata(
    asset_bundle: tuple[Path, Path, Path],
) -> None:
    catalog_dir, model_dir, _ = asset_bundle
    index = CatalogIndex.load(catalog_dir, model_dir)

    assert index.categories() == [
        {"name": "BOTTLE", "count": 1},
        {"name": "SWATCH", "count": 1},
        {"name": "WATCH", "count": 1},
    ]
    detail = index.get_product("bottle-001")
    assert detail["title_en"] == "Steel water bottle"
    assert detail["image_id"] == "img-bottle"
    assert detail["image_url"] == "/assets/images/000/bottle.jpg"
    with pytest.raises(ProductNotFound):
        index.get_product("missing")
    index.close()


@pytest.mark.parametrize("vector", [[float("nan"), 0], [float("inf"), 0], [0, 0]])
def test_query_vector_must_be_finite_nonzero_and_correct_dimension(
    asset_bundle: tuple[Path, Path, Path], vector: list[float]
) -> None:
    catalog_dir, model_dir, _ = asset_bundle
    index = CatalogIndex.load(catalog_dir, model_dir)
    with pytest.raises(InvalidQuery):
        index.search(np.asarray(vector, dtype=np.float32), 5)
    with pytest.raises(InvalidQuery):
        index.search(np.asarray([1, 2, 3], dtype=np.float32), 5)
    index.close()


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("images/000/a.jpg", "images/000/a.jpg"),
        ("../secret", None),
        ("/absolute/file.jpg", None),
        ("C:/private/file.jpg", None),
        ("images\\secret.jpg", None),
        ("images//file.jpg", None),
        (".", None),
    ],
)
def test_safe_relative_path(path: str, expected: str | None) -> None:
    if expected is None:
        with pytest.raises(ArtifactError):
            safe_relative_path(path)
    else:
        assert safe_relative_path(path) == expected


@pytest.mark.parametrize("corruption", ["nan", "inf", "wrong_dimension", "wrong_dtype"])
def test_invalid_embedding_assets_fail_startup(tmp_path: Path, corruption: str) -> None:
    vectors = np.asarray([[1, 0], [1, 0], [0, 1]], dtype=np.float32)
    if corruption == "nan":
        vectors[1, 0] = np.nan
    elif corruption == "inf":
        vectors[1, 0] = np.inf
    elif corruption == "wrong_dimension":
        vectors = np.ones((3, 3), dtype=np.float32) / np.sqrt(3)
    elif corruption == "wrong_dtype":
        vectors = vectors.astype(np.float64)
    catalog_dir, model_dir, _ = write_asset_bundle(tmp_path, image_vectors=vectors)

    with pytest.raises(ArtifactError):
        CatalogIndex.load(catalog_dir, model_dir)


@pytest.mark.parametrize("corruption", ["duplicate_id", "duplicate_vector_row", "manifest_count"])
def test_invalid_metadata_or_manifest_fails_startup(tmp_path: Path, corruption: str) -> None:
    catalog_dir, model_dir, _ = write_asset_bundle(tmp_path)
    parquet_path = catalog_dir / "products.parquet"
    frame = pd.read_parquet(parquet_path)
    if corruption == "duplicate_id":
        frame.loc[frame.index[0], "item_id"] = frame.loc[frame.index[1], "item_id"]
        frame.to_parquet(parquet_path, index=False)
    elif corruption == "duplicate_vector_row":
        frame.loc[frame.index[0], "vector_row"] = frame.loc[frame.index[1], "vector_row"]
        frame.to_parquet(parquet_path, index=False)
    else:
        manifest_path = catalog_dir / "manifest.json"
        manifest = json.loads(manifest_path.read_text())
        manifest["products"] = 4
        manifest_path.write_text(json.dumps(manifest))

    with pytest.raises(ArtifactError):
        CatalogIndex.load(catalog_dir, model_dir)


def test_missing_model_or_catalogue_asset_fails_with_actionable_error(tmp_path: Path) -> None:
    catalog_dir, model_dir, _ = write_asset_bundle(tmp_path)
    (model_dir / "config.json").unlink()
    with pytest.raises(ArtifactError, match="model configuration"):
        CatalogIndex.load(catalog_dir, model_dir)

    catalog_dir, model_dir, _ = write_asset_bundle(tmp_path / "second")
    (catalog_dir / "text_embeddings.npy").unlink()
    with pytest.raises(ArtifactError, match="text_embeddings.npy"):
        CatalogIndex.load(catalog_dir, model_dir)


def test_category_and_top_k_errors_are_not_silently_ignored(
    asset_bundle: tuple[Path, Path, Path],
) -> None:
    catalog_dir, model_dir, _ = asset_bundle
    index = CatalogIndex.load(catalog_dir, model_dir)
    with pytest.raises(UnknownCategory):
        index.search(np.asarray([1, 0]), 5, "NO_SUCH_CATEGORY")
    for value in (0, 21):
        with pytest.raises(InvalidQuery):
            index.search(np.asarray([1, 0]), value)
    index.close()
