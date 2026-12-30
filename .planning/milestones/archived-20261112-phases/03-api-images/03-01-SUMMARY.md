# Phase 3 Summary — API and Images

**Completed:** 2026-11-11

## Outcome

Implemented `/health/live`, `/health/ready`, category/product endpoints, text/image search, and a photo-only `/assets/` mount. Pydantic schemas document request limits, examples, cosine semantics, and result metadata. Errors return a stable JSON contract with request IDs. Request-local filters keep WATCH and SWATCH distinct.

Image uploads support JPEG, PNG, WebP, and JPEG XL by bytes, enforce a file-size limit plus a multipart body cap even without `Content-Length`, enforce a decoded-pixel bound, apply EXIF orientation, convert to RGB, and reject multi-frame images. Query images are not persisted. Catalogue photos are prepared from a SHA-256-versioned archive cache with path/symlink validation, a file lock, and transactional extraction.

## Verification

- API tests pass for health, categories, products, text and image queries, upload errors/limits, CORS, request IDs, safe server errors, and retryable overload.
- Asset tests pass for JPEG/PNG/WebP/JXL, misleading JXL extension, EXIF, malformed/multi-frame inputs, traversal, symlinks, stale cache, missing files, and concurrent preparation.
- Photo URL tests confirm HTTP 200, `image/jpeg`, and cache headers. The real-model integration fetched an actual returned product photo.
- Multipart stream test proves oversized bodies are rejected when `Content-Length` is absent.
