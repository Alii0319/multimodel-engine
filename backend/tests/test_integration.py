from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import pytest
from httpx import ASGITransport, AsyncClient

from app.api import create_app
from app.config import Settings

pytestmark = [
    pytest.mark.integration,
    pytest.mark.anyio,
    pytest.mark.usefixtures("inline_asgi_offloads"),
]


async def test_real_local_model_catalog_search_and_photo_url(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    settings = Settings(
        _env_file=None,
        device="cpu",
        image_cache_dir=tmp_path / "real-image-cache",
        inference_concurrency=1,
    )
    app = create_app(settings)
    started = time.perf_counter()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as client,
    ):
        startup_seconds = time.perf_counter() - started
        ready = (await client.get("/health/ready")).json()
        assert ready["status"] == "ready"
        assert ready["products"] == 28_999
        assert ready["device"] == "cpu"

        warm_started = time.perf_counter()
        text = await client.post(
            "/api/v1/search/text", json={"query": "black running shoes", "top_k": 5}
        )
        warm_seconds = time.perf_counter() - warm_started
        assert text.status_code == 200
        assert text.json()["count"] == 5
        assert all(result["product_type"] for result in text.json()["results"])

        photo_path = Path(settings.image_cache_dir)
        first_catalogue_photo = next(photo_path.glob("*/photos/images/**/*.jpg"))
        uploaded = first_catalogue_photo.read_bytes()
        image = await client.post(
            "/api/v1/search/image",
            files={"file": ("catalog-query.jpg", uploaded, "image/jpeg")},
            data={"top_k": "3"},
        )
        assert image.status_code == 200
        image_url = image.json()["results"][0]["image_url"]
        fetched = await client.get(image_url)
        assert fetched.status_code == 200
        assert fetched.headers["content-type"].startswith("image/")

        # Compare a deterministic, evenly spread sample against the saved image vectors.
        service = app.state.service
        rows = np.linspace(0, service.catalog.count - 1, num=5, dtype=np.int64)
        image_cosines: list[float] = []
        title_cosines: list[float] = []
        for row in rows.tolist():
            metadata = service.catalog.products.iloc[row]
            photo_file = service.image_dir / metadata["image_file"]
            from PIL import Image

            with Image.open(photo_file) as image_asset:
                rgb_image = image_asset.convert("RGB")
            try:
                actual_image_vector = service.encoder.encode_image(rgb_image)
            finally:
                rgb_image.close()
            actual_title_vector = service.encoder.encode_text(str(metadata["title_en"]))
            stored_image = np.asarray(service.catalog.image_embeddings[row], dtype=np.float32)
            stored_text = np.asarray(service.catalog.text_embeddings[row], dtype=np.float32)
            image_cosines.append(float(actual_image_vector @ stored_image))
            title_cosines.append(float(actual_title_vector @ stored_text))

        print(
            {
                "device": ready["device"],
                "cold_start_seconds": round(startup_seconds, 3),
                "warm_text_query_seconds": round(warm_seconds, 3),
                "sample_rows": rows.tolist(),
                "image_cosines": image_cosines,
                "title_cosines": title_cosines,
            }
        )
        assert min(image_cosines) >= 0.98
        assert min(title_cosines) >= 0.98
