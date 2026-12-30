import { type ChangeEvent, type DragEvent, type FormEvent, useState } from "react";
import { MAX_QUERY_CHARACTERS, SUPPORTED_TOP_K } from "../api";
import type { CategoryItem, SearchMode, TextSearchMode } from "../types";
import CategoryFilter from "./CategoryFilter";

const ACCEPTED_IMAGE_TYPES = ".jpg,.jpeg,.png,.webp,.jxl,image/jpeg,image/png,image/webp,image/jxl";
const EXAMPLES = ["black running shoes", "water bottle", "wooden wardrobe"];

interface SearchWorkspaceProps {
  mode: SearchMode;
  textMode?: TextSearchMode;
  query: string;
  file: File | null;
  previewUrl: string | null;
  previewFailed: boolean;
  category: string;
  categories: CategoryItem[];
  categoriesLoading: boolean;
  categoriesError: string | null;
  topK: number;
  loading: boolean;
  validationMessage: string | null;
  onModeChange: (mode: SearchMode) => void;
  onTextModeChange?: (mode: TextSearchMode) => void;
  onQueryChange: (value: string) => void;
  onPhotoSelected: (file: File) => void;
  onPhotoInvalid: (message: string) => void;
  onPhotoRemove: () => void;
  onPreviewError: () => void;
  onCategoryChange: (value: string) => void;
  onCategoriesRetry: () => void;
  onTopKChange: (value: number) => void;
  onSubmit: () => void;
  onCancel: () => void;
  onClear: () => void;
}

export default function SearchWorkspace(props: SearchWorkspaceProps) {
  const [dragging, setDragging] = useState(false);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    props.onSubmit();
  }

  function acceptFiles(files: FileList | null) {
    if (!files?.length) return;
    if (files.length !== 1) {
      props.onPhotoInvalid("Choose or drop one photo at a time.");
      return;
    }
    props.onPhotoSelected(files[0]);
  }

  function fileChanged(event: ChangeEvent<HTMLInputElement>) {
    acceptFiles(event.currentTarget.files);
    // Let the same filename be picked again after Remove or a failed selection.
    event.currentTarget.value = "";
  }

  function dropped(event: DragEvent<HTMLFieldSetElement>) {
    event.preventDefault();
    setDragging(false);
    acceptFiles(event.dataTransfer.files);
  }

  return (
    <section className="search-panel" aria-label="Product search">
      <div className="search-panel-top">
        <div>
          <p className="eyebrow">SEARCH THE CATALOGUE</p>
          <h2>Start with a description or photo</h2>
        </div>
        <fieldset className="mode-switch">
          <legend className="visually-hidden">Search mode</legend>
          <button
            type="button"
            aria-pressed={props.mode === "text"}
            className={props.mode === "text" ? "mode-button active" : "mode-button"}
            onClick={() => props.onModeChange("text")}
          >
            <TextIcon /> Text
          </button>
          <button
            type="button"
            aria-pressed={props.mode === "photo"}
            className={props.mode === "photo" ? "mode-button active" : "mode-button"}
            onClick={() => props.onModeChange("photo")}
          >
            <PhotoIcon /> Photo
          </button>
        </fieldset>
      </div>

      <form onSubmit={submit} noValidate>
        {props.mode === "text" ? (
          <div className="text-search">
            <label htmlFor="product-query">Describe the product</label>
            <div className="query-row">
              <div className="query-input-wrap">
                <SearchIcon />
                <input
                  id="product-query"
                  name="query"
                  type="search"
                  autoComplete="off"
                  maxLength={MAX_QUERY_CHARACTERS}
                  placeholder="Try ‘black running shoes’ or ‘water bottle’"
                  value={props.query}
                  onChange={(event) => props.onQueryChange(event.currentTarget.value)}
                  aria-describedby="query-help query-count"
                  aria-invalid={Boolean(props.validationMessage)}
                />
                <span id="query-count" className="character-count" aria-live="off">
                  {props.query.length}/{MAX_QUERY_CHARACTERS}
                </span>
              </div>
              <button
                className="button button-primary search-button"
                type="submit"
                disabled={props.loading}
              >
                <SearchIcon /> {props.loading ? "Searching" : "Search products"}
              </button>
            </div>
            <div className="text-help-row">
              <span id="query-help" className="field-note">
                Use a short description. Press Enter to search.
              </span>
              <fieldset className="example-queries">
                <legend className="visually-hidden">Example search suggestions</legend>
                {EXAMPLES.map((example) => (
                  <button type="button" key={example} onClick={() => props.onQueryChange(example)}>
                    {example}
                  </button>
                ))}
              </fieldset>
            </div>
            {props.onTextModeChange && (
              <div className="retrieval-mode-row">
                <span className="field-note">Retrieval engine:</span>
                <fieldset className="retrieval-pills">
                  <legend className="visually-hidden">Retrieval mode</legend>
                  <button
                    type="button"
                    aria-pressed={(props.textMode ?? "semantic") === "semantic"}
                    className={
                      (props.textMode ?? "semantic") === "semantic"
                        ? "retrieval-pill active"
                        : "retrieval-pill"
                    }
                    onClick={() => props.onTextModeChange?.("semantic")}
                  >
                    Semantic (CLIP)
                  </button>
                  <button
                    type="button"
                    aria-pressed={props.textMode === "hybrid"}
                    className={
                      props.textMode === "hybrid" ? "retrieval-pill active" : "retrieval-pill"
                    }
                    onClick={() => props.onTextModeChange?.("hybrid")}
                  >
                    Hybrid (CLIP + Keyword)
                  </button>
                </fieldset>
              </div>
            )}
          </div>
        ) : (
          <div className="photo-search">
            <fieldset
              className={dragging ? "drop-zone is-dragging" : "drop-zone"}
              onDragEnter={(event) => {
                event.preventDefault();
                setDragging(true);
              }}
              onDragOver={(event) => event.preventDefault()}
              onDragLeave={(event) => {
                if (!event.currentTarget.contains(event.relatedTarget as Node | null))
                  setDragging(false);
              }}
              onDrop={dropped}
            >
              <legend className="visually-hidden">Product photo upload drop zone</legend>
              <input
                className="visually-hidden"
                id="product-photo"
                type="file"
                accept={ACCEPTED_IMAGE_TYPES}
                onChange={fileChanged}
                aria-describedby="photo-help"
              />
              {props.file ? (
                <div className="selected-photo">
                  <div className="photo-preview">
                    {props.previewUrl && !props.previewFailed ? (
                      <img
                        src={props.previewUrl}
                        alt={`Preview of ${props.file.name}`}
                        onError={props.onPreviewError}
                      />
                    ) : (
                      <div
                        className="preview-fallback"
                        role="img"
                        aria-label="Photo preview unavailable"
                      >
                        <PhotoIcon />
                        <span>Preview unavailable</span>
                      </div>
                    )}
                  </div>
                  <div className="selected-photo-copy">
                    <span className="file-kicker">PHOTO SELECTED</span>
                    <strong title={props.file.name}>{props.file.name}</strong>
                    <span>
                      {formatBytes(props.file.size)} ·{" "}
                      {props.file.type || "Type checked by the server"}
                    </span>
                    <div className="photo-actions">
                      <label className="button button-secondary" htmlFor="product-photo">
                        Replace photo
                      </label>
                      <button
                        className="button button-quiet"
                        type="button"
                        onClick={props.onPhotoRemove}
                      >
                        Remove
                      </button>
                    </div>
                  </div>
                </div>
              ) : (
                <div className="drop-content">
                  <span className="upload-mark">
                    <UploadIcon />
                  </span>
                  <div>
                    <strong>Drop a product photo here</strong>
                    <p id="photo-help">JPEG, PNG, WebP, or JPEG XL · up to 10 MiB</p>
                  </div>
                  <label className="button button-secondary" htmlFor="product-photo">
                    Choose photo
                  </label>
                </div>
              )}
            </fieldset>
            {props.file && (
              <div className="photo-search-actions">
                <span id="photo-help" className="field-note">
                  JPEG, PNG, WebP, or JPEG XL · up to 10 MiB. The server checks the actual image
                  bytes.
                </span>
                <button
                  className="button button-primary search-button"
                  type="submit"
                  disabled={props.loading}
                >
                  <SearchIcon /> {props.loading ? "Searching" : "Find similar products"}
                </button>
              </div>
            )}
          </div>
        )}

        <div className="filter-row">
          <CategoryFilter
            value={props.category}
            categories={props.categories}
            loading={props.categoriesLoading}
            error={props.categoriesError}
            onChange={props.onCategoryChange}
            onRetry={props.onCategoriesRetry}
          />
          <div className="filter-field top-k-field">
            <label htmlFor="result-count">Results</label>
            <select
              id="result-count"
              value={props.topK}
              onChange={(event) => props.onTopKChange(Number(event.currentTarget.value))}
            >
              {SUPPORTED_TOP_K.map((count) => (
                <option key={count} value={count}>
                  {count} results
                </option>
              ))}
            </select>
          </div>
          <button className="clear-search" type="button" onClick={props.onClear}>
            Clear search
          </button>
        </div>
      </form>

      {props.validationMessage && (
        <p className="validation-message" role="alert">
          {props.validationMessage}
        </p>
      )}
      {props.loading && (
        <div className="request-progress" role="status" aria-live="polite">
          <span className="spinner" aria-hidden="true" />
          <span>Searching the catalogue…</span>
          <button type="button" className="text-button" onClick={props.onCancel}>
            Cancel
          </button>
        </div>
      )}
    </section>
  );
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MiB`;
}

function SearchIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="10.8" cy="10.8" r="6.3" />
      <path d="m16 16 4.2 4.2" />
    </svg>
  );
}

function PhotoIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <rect x="3" y="4" width="18" height="16" rx="2" />
      <circle cx="8.2" cy="9" r="1.4" />
      <path d="m4 17 5-5 3.4 3.2L16 11l4 4" />
    </svg>
  );
}

function UploadIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M12 15V3m0 0L7.5 7.5M12 3l4.5 4.5" />
      <path d="M5 13v6a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6" />
    </svg>
  );
}

function TextIcon() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <path d="M4 6h16M4 12h16M4 18h10" />
    </svg>
  );
}
