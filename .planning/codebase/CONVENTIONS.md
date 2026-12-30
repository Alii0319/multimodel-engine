# Code Conventions

**Analysis Date:** 2026-11-11

- Python code lives under `backend/app`; tests live under `backend/tests`.
- Ruff uses a 100-column line length and selects E/F/I/UP/B/SIM rules. Run `ruff format --check app tests` and `ruff check app tests` from `backend/`.
- Mypy checks the app package; the two pandas imports are marked `import-untyped` because compatible pandas stubs were unavailable in the restricted package index.
- Pydantic settings and schemas validate environment and HTTP input; service errors expose stable `code`, `message`, and `request_id` fields.
- Model and catalogue validation raises actionable `ArtifactError` exceptions. Transformers and Torch import lazily inside the model loader.
- Use `vector_row` as the only join between metadata and vectors. Never use the original dataset `image_row` as a vector index.
- Category filtering is request-local: strip, uppercase, then exact match.
- User uploads are decoded by file content, corrected for EXIF orientation, converted to RGB, and not persisted.
- Keep user-visible logs structured and avoid logging request bodies or image bytes.
