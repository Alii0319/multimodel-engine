"""Expected service errors and a stable public JSON error contract."""

from __future__ import annotations

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class ServiceError(Exception):
    status_code = 500
    code = "service_error"
    message = "The request could not be completed."

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.message)
        self.public_message = message or self.message


class ArtifactError(ServiceError):
    code = "artifact_error"
    message = "Required model or catalogue assets are missing or invalid."


class InvalidQuery(ServiceError):
    status_code = 422
    code = "invalid_query"
    message = "The query is invalid."


class UnknownCategory(ServiceError):
    status_code = 422
    code = "unknown_category"
    message = "The requested category is not present in the catalogue."


class ProductNotFound(ServiceError):
    status_code = 404
    code = "product_not_found"
    message = "The requested product was not found."


class UnsupportedImage(ServiceError):
    status_code = 415
    code = "unsupported_image"
    message = "Upload a single-frame JPEG, PNG, WebP, or JPEG XL image."


class InvalidImage(ServiceError):
    status_code = 422
    code = "invalid_image"
    message = "The uploaded file is not a valid supported image."


class ImageTooLarge(ServiceError):
    status_code = 413
    code = "image_too_large"
    message = "The uploaded image exceeds a configured size limit."


class ServiceBusy(ServiceError):
    status_code = 503
    code = "service_busy"
    message = "Search capacity is busy; retry the request shortly."


def _error_payload(request: Request, code: str, message: str) -> dict[str, object]:
    request_id = getattr(request.state, "request_id", "unknown")
    return {"error": {"code": code, "message": message, "request_id": request_id}}


async def service_error_handler(request: Request, exc: ServiceError) -> JSONResponse:
    headers = {"Retry-After": "1"} if exc.status_code == 503 else None
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_payload(request, exc.code, exc.public_message),
        headers=headers,
    )


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    del exc  # Input values and parser internals are intentionally not echoed.
    return JSONResponse(
        status_code=422,
        content=_error_payload(
            request,
            "validation_error",
            "Request fields are invalid. Check the documented request schema.",
        ),
    )


async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    messages = {
        404: "The requested resource was not found.",
        405: "The HTTP method is not supported for this resource.",
    }
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_payload(
            request,
            "http_error",
            messages.get(exc.status_code, "The request could not be completed."),
        ),
        headers=exc.headers,
    )
