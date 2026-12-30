from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from httpx import ASGITransport, AsyncByteStream, AsyncClient

from app.api import create_app
from app.config import Settings
from app.services.assets import prepare_image_cache
from app.services.catalog import CatalogIndex
from app.services.search import ProductSearchService


class FakeEncoder:
    projection_dim = 2
    device_name = "cpu"

    def __init__(self) -> None:
        self.fail_once = False
        self.closed = False

    def encode_text(self, query: str, **_: Any) -> np.ndarray:
        if self.fail_once:
            self.fail_once = False
            raise RuntimeError("fake inference failure for recovery test")
        return np.asarray([1, 0], dtype=np.float32)

    def encode_image(self, image: Any, **_: Any) -> np.ndarray:
        return np.asarray([0, 1], dtype=np.float32)

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def app_bundle(asset_bundle: tuple[Path, Path, Path], tmp_path: Path):
    catalog_dir, model_dir, archive_path = asset_bundle
    settings = Settings(
        _env_file=None,
        model_dir=model_dir,
        catalog_dir=catalog_dir,
        image_cache_dir=tmp_path / "image-cache",
        device="cpu",
        cors_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        max_upload_bytes=1024 * 1024,
        max_upload_pixels=1_000_000,
        max_top_k=20,
        default_top_k=5,
        inference_concurrency=1,
        inference_queue_limit=2,
        inference_wait_seconds=0.05,
    )
    index = CatalogIndex.load(catalog_dir, model_dir)
    photos = prepare_image_cache(archive_path, settings.image_cache_dir, index.image_paths)
    encoder = FakeEncoder()
    service = ProductSearchService(index, encoder, settings, photos)
    app = create_app(settings, service_loader=lambda _: service)
    return app, service


@pytest.fixture
async def api_client(app_bundle, inline_asgi_offloads):
    app, _ = app_bundle
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as client,
    ):
        yield client


@pytest.mark.anyio
async def test_health_categories_products_and_readiness(api_client) -> None:
    client = api_client
    assert (await client.get("/health/live")).json() == {
        "status": "live",
        "device": None,
        "model": None,
        "products": None,
    }
    ready = await client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["products"] == 3

    categories = (await client.get("/api/v1/categories")).json()
    assert categories == {
        "count": 3,
        "categories": [
            {"name": "BOTTLE", "count": 1},
            {"name": "SWATCH", "count": 1},
            {"name": "WATCH", "count": 1},
        ],
    }
    product = await client.get("/api/v1/products/bottle-001")
    assert product.status_code == 200
    assert product.json() == {
        "item_id": "bottle-001",
        "title_en": "Steel water bottle",
        "product_type": "BOTTLE",
        "image_id": "img-bottle",
        "image_url": "/assets/images/000/bottle.jpg",
    }
    assert (await client.get("/api/v1/products/missing")).status_code == 404


@pytest.mark.anyio
async def test_text_search_contract_scores_and_category_request_isolation(api_client) -> None:
    client = api_client
    filtered = await client.post(
        "/api/v1/search/text",
        json={"query": "  black running shoes  ", "top_k": 5, "category": "watch"},
    )
    assert filtered.status_code == 200
    assert filtered.json()["category"] == "WATCH"
    assert [result["product_type"] for result in filtered.json()["results"]] == ["WATCH"]

    unfiltered = await client.post("/api/v1/search/text", json={"query": "black running shoes"})
    body = unfiltered.json()
    assert body["category"] is None
    assert body["count"] == 3
    assert [result["item_id"] for result in body["results"]] == [
        "watch-001",
        "swatch-001",
        "bottle-001",
    ]
    scores = [result["similarity"] for result in body["results"]]
    assert scores == sorted(scores, reverse=True)

    swatch = await client.post(
        "/api/v1/search/text", json={"query": "card", "category": " SWATCH "}
    )
    assert swatch.json()["category"] == "SWATCH"
    assert [item["product_type"] for item in swatch.json()["results"]] == ["SWATCH"]


@pytest.mark.parametrize(
    "payload",
    [
        {"query": ""},
        {"query": "   "},
        {"query": "some words", "top_k": 0},
        {"query": "some words", "top_k": 21},
        {"query": "some words", "category": "UNKNOWN"},
    ],
)
@pytest.mark.anyio
async def test_text_search_rejects_invalid_query_top_k_and_category(
    api_client, payload: dict[str, Any]
) -> None:
    response = await api_client.post("/api/v1/search/text", json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]


@pytest.mark.anyio
async def test_invalid_json_uses_documented_error_shape(api_client) -> None:
    response = await api_client.post(
        "/api/v1/search/text", content="{", headers={"content-type": "application/json"}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert "input" not in response.text


@pytest.mark.anyio
async def test_image_search_decodes_bytes_and_serves_returned_photo(
    api_client, image_bytes: bytes
) -> None:
    client = api_client
    response = await client.post(
        "/api/v1/search/image",
        files={"file": ("watch.jpg", image_bytes, "image/jpeg")},
        data={"top_k": "2"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 2
    assert body["results"][0]["item_id"] == "bottle-001"
    photo = await client.get(body["results"][0]["image_url"])
    assert photo.status_code == 200
    assert photo.headers["content-type"].startswith("image/jpeg")
    assert photo.headers["cache-control"] == "public, max-age=86400"


@pytest.mark.parametrize(
    ("content", "filename", "mime", "expected"),
    [
        (b"", "empty.png", "image/png", 422),
        (b"plain text", "fake.jpg", "image/jpeg", 415),
    ],
)
@pytest.mark.anyio
async def test_unsupported_or_empty_uploads_return_clear_status(
    api_client, content: bytes, filename: str, mime: str, expected: int
) -> None:
    response = await api_client.post(
        "/api/v1/search/image", files={"file": (filename, content, mime)}
    )
    assert response.status_code == expected
    assert response.json()["error"]["code"] in {"invalid_image", "unsupported_image"}


@pytest.mark.anyio
async def test_upload_byte_pixel_and_multipart_field_limits(api_client, image_bytes: bytes) -> None:
    client = api_client
    oversized_bytes = await client.post(
        "/api/v1/search/image",
        files={"file": ("large.jpg", image_bytes * 2000, "image/jpeg")},
    )
    too_many_fields = await client.post(
        "/api/v1/search/image",
        files={"file": ("image.jpg", image_bytes, "image/jpeg")},
        data={"top_k": "5", "category": "WATCH", "unexpected": "1"},
    )
    assert oversized_bytes.status_code == 413
    assert too_many_fields.status_code in {400, 422}

    class MissingLengthOversizedBody(AsyncByteStream):
        async def __aiter__(self):
            yield b"x" * (1024 * 1024 + 64 * 1024 + 1)

        async def aclose(self) -> None:
            return None

    streamed_request = client.build_request(
        "POST",
        "/api/v1/search/image",
        headers={"Content-Type": "multipart/form-data; boundary=limited"},
        content=MissingLengthOversizedBody(),
    )
    assert "content-length" not in streamed_request.headers
    streamed_response = await client.send(streamed_request)
    assert streamed_response.status_code == 413


@pytest.mark.anyio
async def test_cors_and_request_id_headers(api_client) -> None:
    response = await api_client.options(
        "/api/v1/search/text",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert response.headers["x-request-id"]


@pytest.mark.anyio
async def test_failed_inference_returns_safe_500_and_gate_recovers(app_bundle, api_client) -> None:
    app, service = app_bundle
    service.encoder.fail_once = True
    failed = await api_client.post("/api/v1/search/text", json={"query": "first"})
    recovered = await api_client.post("/api/v1/search/text", json={"query": "second"})
    assert failed.status_code == 500
    assert failed.json()["error"]["code"] == "internal_error"
    assert "fake inference failure" not in failed.text
    assert recovered.status_code == 200


@pytest.mark.anyio
async def test_saturated_inference_gate_returns_retryable_503(app_bundle, api_client) -> None:
    from app.admission import InferenceAdmission

    app, _ = app_bundle

    app.state.inference_gate = InferenceAdmission(concurrency=1, queue_limit=0, wait_seconds=0)
    await app.state.inference_gate.__aenter__()
    try:
        response = await api_client.post("/api/v1/search/text", json={"query": "busy"})
    finally:
        await app.state.inference_gate.__aexit__(None, None, None)
    assert response.status_code == 503
    assert response.headers["retry-after"] == "1"


def test_inference_admission_releases_after_exception() -> None:
    from app.admission import InferenceAdmission

    async def exercise() -> int:
        gate = InferenceAdmission(concurrency=1, queue_limit=0, wait_seconds=0)
        with pytest.raises(RuntimeError):
            async with gate:
                raise RuntimeError("fail")
        async with gate:
            return 1

    assert asyncio.run(exercise()) == 1
