"""FastAPI application factory, routes, and lifespan-managed model resources."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.formparsers import MultiPartException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.admission import InferenceAdmission
from app.config import Settings
from app.errors import (
    ArtifactError,
    ImageTooLarge,
    InvalidImage,
    ServiceBusy,
    ServiceError,
    UnsupportedImage,
    http_error_handler,
    service_error_handler,
    validation_error_handler,
)
from app.middleware import RequestLogMiddleware, configure_logging
from app.schemas import (
    CategoriesResponse,
    ErrorResponse,
    HealthResponse,
    ImageSearchFields,
    ProductDetail,
    SearchResponse,
    TextSearchRequest,
)
from app.services.assets import decode_uploaded_image
from app.services.search import ProductSearchService, build_search_service

logger = logging.getLogger("multimodel.api")


class DynamicCatalogueAssets:
    """Static photo server whose directory is assigned after startup validation."""

    def __init__(self) -> None:
        self._static: StaticFiles | None = None

    def set_directory(self, directory: Path) -> None:
        self._static = StaticFiles(directory=str(directory), check_dir=True, follow_symlink=False)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self._static is None:
            response = JSONResponse(
                status_code=503,
                content={
                    "error": {"code": "not_ready", "message": "Catalogue photos are unavailable."}
                },
            )
            await response(scope, receive, send)
            return

        async def send_with_cache(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers.append((b"cache-control", b"public, max-age=86400"))
                message["headers"] = headers
            await send(message)

        await self._static(scope, receive, send_with_cache)


class RequestBodyLimitMiddleware:
    """Bound image request parsing even when Content-Length is absent or inaccurate."""

    def __init__(self, app: ASGIApp, max_request_bytes: int) -> None:
        self.app = app
        self.max_request_bytes = max_request_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http" or scope.get("path") != "/api/v1/search/image":
            await self.app(scope, receive, send)
            return

        received_bytes = 0

        async def receive_limited() -> Message:
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > self.max_request_bytes:
                    raise ImageTooLarge(
                        "Multipart request exceeds the configured request byte limit."
                    )
            return message

        await self.app(scope, receive_limited, send)


def create_app(
    settings: Settings | None = None,
    service_loader: Callable[[Settings], ProductSearchService] = build_search_service,
) -> FastAPI:
    """Create an app; model and index loading occurs only inside the lifespan."""

    configured = settings or Settings()
    configure_logging(configured.log_level)
    assets_app = DynamicCatalogueAssets()
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.service = None
        app.state.inference_gate = None
        logger.info("Loading model and catalogue assets from configured local paths.")
        try:
            service = await asyncio.to_thread(service_loader, configured)
        except Exception:
            logger.exception("Backend startup failed while loading required local assets.")
            raise
        if not getattr(service, "ready", False):
            service.close()
            raise ArtifactError("Search service did not reach its ready state during startup.")
        image_dir = getattr(service, "image_dir", None)
        if image_dir is None or not Path(image_dir).is_dir():
            service.close()
            raise ArtifactError("Prepared catalogue photo directory is missing after startup.")
        assets_app.set_directory(Path(image_dir))
        app.state.service = service
        app.state.inference_gate = InferenceAdmission(
            configured.inference_concurrency,
            configured.inference_queue_limit,
            configured.inference_wait_seconds,
        )
        logger.info(
            "Backend ready: model=%s device=%s products=%s",
            getattr(service, "model_name", "local"),
            getattr(service, "device_name", "unknown"),
            getattr(getattr(service, "catalog", None), "count", "unknown"),
        )
        try:
            yield
        finally:
            app.state.service = None
            app.state.inference_gate = None
            await asyncio.to_thread(service.close)
            logger.info("Backend resources released.")

    app = FastAPI(
        title="Multimodal Product Search API",
        description=(
            "Search the supplied local CLIP product catalogue by text or image. "
            "Similarity values are cosine similarity, not confidence percentages."
        ),
        version="1.0.0",
        debug=configured.debug,
        lifespan=lifespan,
    )
    app.add_middleware(
        RequestBodyLimitMiddleware,
        max_request_bytes=configured.max_upload_bytes + 64 * 1024,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=configured.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )
    app.add_middleware(RequestLogMiddleware)
    app.add_exception_handler(ServiceError, cast(Any, service_error_handler))
    app.add_exception_handler(RequestValidationError, cast(Any, validation_error_handler))
    app.add_exception_handler(StarletteHTTPException, cast(Any, http_error_handler))

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled request error request_id=%s",
            getattr(request.state, "request_id", "unknown"),
            exc_info=exc,
        )
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "internal_error",
                    "message": (
                        "An internal error occurred. Retry later or provide the request_id "
                        "to the service operator."
                    ),
                    "request_id": getattr(request.state, "request_id", "unknown"),
                }
            },
        )

    @app.get("/health/live", response_model=HealthResponse, tags=["health"])
    async def live() -> dict[str, str]:
        return {"status": "live"}

    @app.get(
        "/health/ready",
        response_model=HealthResponse,
        responses={503: {"model": ErrorResponse}},
        tags=["health"],
    )
    async def ready(request: Request) -> dict[str, Any]:
        service = getattr(request.app.state, "service", None)
        if service is None or not getattr(service, "ready", False):
            raise ServiceBusy("The model, catalogue, or photo cache is not ready.")
        catalog = getattr(service, "catalog", None)
        return {
            "status": "ready",
            "device": getattr(service, "device_name", None),
            "model": getattr(service, "model_name", None),
            "products": getattr(catalog, "count", None),
        }

    @app.get(
        "/api/v1/categories",
        response_model=CategoriesResponse,
        tags=["catalogue"],
        summary="List actual catalogue categories and product counts",
    )
    async def categories(request: Request) -> dict[str, Any]:
        values = request.app.state.service.categories()
        return {"count": len(values), "categories": values}

    @app.get(
        "/api/v1/products/{item_id}",
        response_model=ProductDetail,
        responses={404: {"model": ErrorResponse}},
        tags=["catalogue"],
        summary="Get available metadata for one catalogue product",
    )
    async def product(item_id: str, request: Request) -> dict[str, Any]:
        return cast(dict[str, Any], request.app.state.service.get_product(item_id))

    @app.get(
        "/api/v1/products/{item_id}/similar",
        response_model=SearchResponse,
        responses={404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
        tags=["search"],
        summary="Find visually similar products using a stored product embedding",
    )
    async def similar_products(
        item_id: str,
        request: Request,
        top_k: int = configured.default_top_k,
        category: str | None = None,
    ) -> dict[str, Any]:
        service: ProductSearchService = request.app.state.service
        return await asyncio.to_thread(service.search_similar, item_id, top_k, category)

    @app.post(
        "/api/v1/search/text",
        response_model=SearchResponse,
        responses={
            422: {"model": ErrorResponse},
            503: {"model": ErrorResponse},
        },
        tags=["search"],
        summary="Search catalogue products with a text query",
    )
    async def search_text(payload: TextSearchRequest, request: Request) -> dict[str, Any]:
        service: ProductSearchService = request.app.state.service
        async with request.app.state.inference_gate:
            result = await asyncio.to_thread(
                service.search_text,
                payload.query,
                payload.top_k,
                payload.category,
                payload.mode,
            )
        return result

    @app.post(
        "/api/v1/search/image",
        response_model=SearchResponse,
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {
                    "multipart/form-data": {
                        "schema": {
                            "type": "object",
                            "required": ["file"],
                            "properties": {
                                "file": {"type": "string", "format": "binary"},
                                "top_k": {
                                    "type": "integer",
                                    "minimum": 1,
                                    "maximum": 20,
                                    "default": 5,
                                },
                                "category": {"type": "string", "nullable": True},
                            },
                        },
                        "examples": {
                            "productPhoto": {
                                "summary": "Search with one product photo",
                                "value": {"file": "catalog-photo.jpg", "top_k": "5"},
                            }
                        },
                    }
                },
            }
        },
        responses={
            413: {"model": ErrorResponse},
            415: {"model": ErrorResponse},
            422: {"model": ErrorResponse},
            503: {"model": ErrorResponse},
        },
        tags=["search"],
        summary="Search catalogue products with one still image upload",
        description=(
            "Multipart fields: `file` (required), `top_k` (1–20, default 5), and `category` "
            "(optional). JPEG, PNG, WebP, and JPEG XL bytes are detected by decoding; "
            "animated images are rejected."
        ),
    )
    async def search_image(request: Request) -> dict[str, Any]:
        content_type = request.headers.get("content-type", "").lower()
        if not content_type.startswith("multipart/form-data"):
            raise UnsupportedImage("Use multipart/form-data with a file field.")
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                declared_body_size = int(content_length)
            except ValueError as exc:
                raise InvalidImage("Content-Length must be a valid integer.") from exc
            if declared_body_size > configured.max_upload_bytes + 64 * 1024:
                raise ImageTooLarge("Multipart request exceeds the configured upload byte limit.")

        gate: InferenceAdmission = request.app.state.inference_gate
        async with gate:
            try:
                form = await request.form(max_files=1, max_fields=2, max_part_size=64 * 1024)
            except (MultiPartException, ValueError) as exc:
                raise InvalidImage(
                    "The multipart request is malformed or has too many fields."
                ) from exc
            try:
                allowed_fields = {"file", "top_k", "category"}
                if not set(form.keys()).issubset(allowed_fields):
                    raise InvalidImage(
                        "Only file, top_k, and category multipart fields are supported."
                    )
                uploads = form.getlist("file")
                if len(uploads) != 1 or not isinstance(uploads[0], UploadFile):
                    raise InvalidImage("Provide exactly one file field containing an image.")
                top_k_values = form.getlist("top_k")
                category_values = form.getlist("category")
                if len(top_k_values) > 1 or len(category_values) > 1:
                    raise InvalidImage("Provide top_k and category at most once each.")
                raw_top_k = top_k_values[0] if top_k_values else configured.default_top_k
                if not isinstance(raw_top_k, (int, str)):
                    raise InvalidImage("top_k must be an integer between 1 and 20.")
                try:
                    top_k_value = int(raw_top_k)
                except (TypeError, ValueError) as exc:
                    raise InvalidImage("top_k must be an integer between 1 and 20.") from exc
                try:
                    raw_category = category_values[0] if category_values else None
                    if raw_category is not None and not isinstance(raw_category, str):
                        raise InvalidImage("category must be a text value.")
                    fields = ImageSearchFields(top_k=top_k_value, category=raw_category)
                except ValueError as exc:
                    raise InvalidImage("top_k or category is invalid.") from exc
                if fields.top_k > configured.max_top_k:
                    raise InvalidImage(
                        f"top_k must not exceed the configured maximum of {configured.max_top_k}."
                    )
                upload = uploads[0]
                upload_bytes = await upload.read(configured.max_upload_bytes + 1)
                if len(upload_bytes) > configured.max_upload_bytes:
                    raise ImageTooLarge(
                        f"Image uploads are limited to {configured.max_upload_bytes} bytes."
                    )
            finally:
                await form.close()

            image = await asyncio.to_thread(
                decode_uploaded_image,
                upload_bytes,
                configured.max_upload_pixels,
            )
            try:
                service: ProductSearchService = request.app.state.service
                result = await asyncio.to_thread(
                    service.search_image,
                    image,
                    fields.top_k,
                    fields.category,
                )
            finally:
                image.close()
        return result

    app.mount("/assets", assets_app, name="catalog-assets")
    return app
