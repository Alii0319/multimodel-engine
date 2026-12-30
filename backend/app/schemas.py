"""Typed request and response models for the public API."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

TextSearchMode = Literal["semantic", "hybrid"]


def normalize_category(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip().upper()
    return normalized or None


class TextSearchRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"query": "black running shoes", "top_k": 5, "category": None}]
        }
    )

    query: Annotated[
        str, Field(min_length=1, max_length=300, description="Text query; at most 300 characters.")
    ]
    top_k: Annotated[int, Field(default=5, ge=1, le=20, description="Number of results (1–20).")]
    category: Annotated[
        str | None, Field(default=None, description="Optional exact catalogue product_type filter.")
    ]
    mode: Annotated[
        TextSearchMode,
        Field(
            default="semantic",
            description="Retrieval mode: semantic (CLIP) or hybrid (CLIP + keyword RRF).",
        ),
    ]

    @field_validator("query")
    @classmethod
    def trim_query(cls, value: str) -> str:
        query = value.strip()
        if not query:
            raise ValueError("query must not be blank")
        if len(query) > 300:
            raise ValueError("query must be at most 300 characters")
        return query

    @field_validator("category")
    @classmethod
    def clean_category(cls, value: str | None) -> str | None:
        return normalize_category(value)


class ImageSearchFields(BaseModel):
    top_k: Annotated[int, Field(default=5, ge=1, le=20)] = 5
    category: str | None = None

    @field_validator("category")
    @classmethod
    def clean_category(cls, value: str | None) -> str | None:
        return normalize_category(value)


class ProductResult(BaseModel):
    item_id: str
    title_en: str | None
    product_type: str
    similarity: float = Field(description="Cosine similarity, not a confidence percentage.")
    image_url: str


class SearchTiming(BaseModel):
    encode_ms: float = Field(ge=0.0)
    db_ms: float = Field(ge=0.0)
    total_ms: float = Field(ge=0.0)


class SearchResponse(BaseModel):
    count: int
    category: str | None = Field(description="Effective category filter; null means unfiltered.")
    mode: str = Field(default="semantic", description="Retrieval mode used for this search.")
    timing: SearchTiming | None = Field(
        default=None, description="Server-side latency breakdown in milliseconds."
    )
    results: list[ProductResult]


class CategoryItem(BaseModel):
    name: str
    count: int


class CategoriesResponse(BaseModel):
    count: int
    categories: list[CategoryItem]


class ProductDetail(BaseModel):
    item_id: str
    title_en: str | None
    product_type: str
    image_id: str | None = None
    image_url: str


class HealthResponse(BaseModel):
    status: str
    device: str | None = None
    model: str | None = None
    products: int | None = None


class ErrorPayload(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorResponse(BaseModel):
    error: ErrorPayload


def schema_example(value: dict[str, Any]) -> dict[str, Any]:
    """Return a named OpenAPI example object for route decorators."""

    return {"example": value}
