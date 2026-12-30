# Phase 2 Summary — Model and Retrieval

**Completed:** 2026-11-11

## Outcome

The backend now loads the saved CLIP checkpoint and processor locally during FastAPI lifespan with `local_files_only=True`, validates and memory-maps the matching catalogue, and encodes projected features into finite normalized 512D float32 vectors. It handles Transformers 5 structured `pooler_output` and tensor outputs without projecting twice. CPU inference is float32, inference mode is enabled, and unavailable explicit CUDA selection returns an actionable startup error.

`CatalogIndex` validates the manifest, model projection config, metadata, both arrays, category values, and image paths. Metadata is sorted by `vector_row`; the arrays are not reordered. Search calculates one query-to-gallery cosine vector, filters only for the current request, sorts by descending similarity, and resolves ties by ascending vector row.

## Verification

- Fixture catalog/retrieval tests cover shuffled metadata, ties, empty candidates, category matching, and invalid artifacts.
- Offline real startup loaded `epoch_02` and all 28,999 products on CPU.
- A deterministic five-row re-encoding sample matched stored image vectors at cosine 0.999969–0.999995 and title vectors at 0.999999–1.0.
- `model/catalog/` and `model/epoch_02/` source artifacts were not modified.

## Limitations

CUDA execution could not be tested because the host has no CUDA device. The explicit unavailable-CUDA behavior was tested.
