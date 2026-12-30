# Phase 7 Context: Search, Results, and Product Details

**Milestone**: v1.0 React/Vite Frontend  
**Date**: 2026-11-12

## Decisions

- Text requests are explicit submit/Enter, trimmed, nonblank, at most 300 characters; the API may still reject tokenizer overflow at 77 tokens.
- Photo uploads preserve original bytes, allow JPEG/PNG/WebP/JXL based on server decoding, enforce empty/10 MiB client checks, and do not reject on `File.type` or failed browser preview.
- Use live categories with exact canonical values, default unfiltered; use top-k 5/10/20 and no invented pagination.
- Results follow API order exactly. Missing image fallbacks stay attached to the same result.
- Details fetch from the real product endpoint and display only item ID, title, type, image ID, image and result cosine score when available.
- Similarity remains raw cosine, never shown as a probability or accuracy. The known one-word `bottle` ranking issue remains an honest model limitation.
- User query edits and unsent filter changes do not relabel already submitted results; mode switch and clear action have explicit clearing behavior.

## Acceptance

- Both modes submit the correct request shape; category clearing sends an unfiltered request.
- Upload replace/remove/reselect/drop works and all visible controls have an accessible name.
- Returned product identity is consistent in grid and dialog; Escape closes and focus returns to the initiating card.
