# UI Design Contract

## Product and visual system

- Product: **Multimodal Product Search**.
- Canvas `#FAF9F6`; paper `#FFFFFF`; ink `#202423`; muted `#626B65`; border `#E1E4DE`; accent `#195447`.
- Use system UI typography, thin borders, restrained shadows, small consistent radii, visible focus, and short transitions with reduced-motion support.
- Keep the content near 1,240 px wide. On desktop use a compact header, introduction, search workspace, filter row, and results immediately below.
- Product images sit on white, stable 1:1 photo surfaces with `object-fit: contain`.

## Search workspace

- Separate accessible **Text** and **Photo** modes; never imply combined search.
- Text mode: labeled input, Search button, Enter submission, optional examples that only fill the input.
- Photo mode: keyboard file picker plus one-file drag/drop; selected filename/size, preview or honest unsupported-preview fallback, Replace and Remove, and no input-byte rewriting.
- Show a searchable category selector from the live API and supported top-k options. Filters apply only on explicit search.
- Show connection/readiness state quietly in the header, with useful unavailable/retry text when needed.

## Results and details

- Heading “Closest matches”; show submitted query/filter snapshot and actual returned count.
- Preserve backend order and link each card's title, photo, ID, and category. No fabricated prices, pagination, labels, scores, or replacement photos.
- Keep raw similarity secondary in the detail panel, labeled “Cosine similarity: 0.293” with help that it is a ranking signal, not a confidence percentage.
- Inspect action opens a responsive accessible dialog with real product fields, Escape handling, focus management, and focus restoration.

## Responsive and accessible behavior

- Grid adapts naturally from four columns on wide screens to three/two/one at narrower widths.
- No horizontal overflow at 1440, 768, or 390 px; readable long titles/filenames; comfortable touch targets.
- Semantic landmarks, explicit labels, keyboard controls, status announcements, visible focus, meaningful image alt text, reduced motion.
- Loading is indeterminate. Failed previews/images show fallbacks and never crash the app.
