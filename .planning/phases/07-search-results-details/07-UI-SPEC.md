# UI Design Contract: Search and Product Inspection

- Search card remains compact; mode tabs are semantic buttons with selected state and keyboard access.
- Text examples are quiet chips; selecting one only fills the input. Text input shows a 300-character counter and validation beside its label.
- Photo drop zone has a visible keyboard file-picker button, filename/size, preview fallback, and distinct Replace/Remove actions. Drop target indicates focus/drag without color-only cues.
- Filters are a searchable live category combobox (All categories is empty/null) and top-k selector with 5, 10, 20 options.
- Search states are announced via one polite live region; loading uses an indeterminate indicator and Cancel.
- Results use four/three/two/one responsive columns as width allows. Cards show real image, title, type, ID, and Inspect; score remains in details.
- Details use native modal dialog semantics where supported, dialog heading, single close control, robust photo fallback, real metadata, raw score and concise explanation.
- Empty, offline, validation, unsupported image, busy, and timeout states use plain language and an explicit retry path; no placeholder products.
