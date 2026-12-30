from __future__ import annotations

import asyncio
import io
import json
import sys
import zipfile
from pathlib import Path

import anyio
import numpy as np
import pandas as pd
import pytest
from PIL import Image

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def inline_asgi_offloads(monkeypatch) -> None:
    """Keep ASGI fixture work single-threaded in the restricted workspace runner."""

    async def run_inline(callable_, *args, **kwargs):
        return callable_(*args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", run_inline)
    monkeypatch.setattr(anyio.to_thread, "run_sync", run_inline)

    class InlineAsyncFile:
        def __init__(self, path: str | Path, mode: str) -> None:
            del mode
            self._file = io.BytesIO(Path(path).read_bytes())

        async def read(self, size: int = -1) -> bytes:
            return self._file.read(size)

        async def aclose(self) -> None:
            self._file.close()

    async def open_file(path: str | Path, mode: str = "r") -> InlineAsyncFile:
        return InlineAsyncFile(path, mode)

    monkeypatch.setattr(anyio, "open_file", open_file)


def make_image_bytes(
    size: tuple[int, int] = (16, 12),
    color: tuple[int, int, int] = (20, 80, 180),
    image_format: str = "JPEG",
    exif_orientation: int | None = None,
) -> bytes:
    image = Image.new("RGB", size, color)
    if exif_orientation is not None:
        exif = Image.Exif()
        exif[274] = exif_orientation
        image.info["exif"] = exif.tobytes()
    output = io.BytesIO()
    image.save(output, format=image_format, exif=image.info.get("exif", b""))
    image.close()
    return output.getvalue()


def write_asset_bundle(
    root: Path,
    *,
    metadata_order: tuple[int, ...] = (2, 0, 1),
    image_vectors: np.ndarray | None = None,
    text_vectors: np.ndarray | None = None,
    image_paths: tuple[str, ...] = (
        "images/000/watch.jpg",
        "images/000/swatch.jpg",
        "images/000/bottle.jpg",
    ),
) -> tuple[Path, Path, Path]:
    catalog_dir = root / "catalog"
    model_dir = root / "model" / "epoch_02"
    catalog_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    records = [
        {
            "vector_row": 0,
            "item_id": "watch-001",
            "title_en": "Blue analog watch",
            "product_type": "WATCH",
            "image_id": "img-watch",
            "image_row": 900,
            "image_file": image_paths[0],
        },
        {
            "vector_row": 1,
            "item_id": "swatch-001",
            "title_en": "Color swatch card",
            "product_type": "SWATCH",
            "image_id": "img-swatch",
            "image_row": 4,
            "image_file": image_paths[1],
        },
        {
            "vector_row": 2,
            "item_id": "bottle-001",
            "title_en": "Steel water bottle",
            "product_type": "BOTTLE",
            "image_id": "img-bottle",
            "image_row": 127,
            "image_file": image_paths[2],
        },
    ]
    frame = pd.DataFrame([records[index] for index in metadata_order])
    frame.to_parquet(catalog_dir / "products.parquet", index=False)
    if image_vectors is None:
        image_vectors = np.asarray([[1, 0], [1, 0], [0, 1]], dtype=np.float32)
    if text_vectors is None:
        text_vectors = np.asarray([[1, 0], [1, 0], [0, 1]], dtype=np.float32)
    np.save(catalog_dir / "image_embeddings.npy", image_vectors)
    np.save(catalog_dir / "text_embeddings.npy", text_vectors)
    manifest = {
        "checkpoint": "epoch_02",
        "products": 3,
        "embedding_dim": int(image_vectors.shape[1]) if image_vectors.ndim == 2 else 2,
        "normalized": True,
        "dtype": "float32",
        "images_archive": "product_images.zip",
        "image_path_column": "image_file",
    }
    (catalog_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    dimension = int(manifest["embedding_dim"])
    model_config = {
        "model_type": "clip",
        "architectures": ["CLIPModel"],
        "text_config": {"projection_dim": dimension, "max_position_embeddings": 77},
        "vision_config": {"projection_dim": dimension},
    }
    (model_dir / "config.json").write_text(json.dumps(model_config), encoding="utf-8")
    archive_path = catalog_dir / "product_images.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        image_bytes = [
            make_image_bytes(color=(200, 30, 30)),
            make_image_bytes(color=(30, 200, 30)),
            make_image_bytes(color=(30, 30, 200)),
        ]
        for path, content in zip(image_paths, image_bytes, strict=True):
            archive.writestr(path, content)
    return catalog_dir, model_dir, archive_path


@pytest.fixture
def asset_bundle(tmp_path: Path) -> tuple[Path, Path, Path]:
    return write_asset_bundle(tmp_path)


@pytest.fixture
def image_bytes() -> bytes:
    return make_image_bytes()
