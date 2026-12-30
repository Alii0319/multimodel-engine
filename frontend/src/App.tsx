import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  DEFAULT_TOP_K,
  getCategories,
  getProduct,
  getReadiness,
  MAX_IMAGE_BYTES,
  MAX_QUERY_CHARACTERS,
  searchImage,
  searchSimilar,
  searchText,
} from "./api";
import ProductDialog from "./components/ProductDialog";
import ResultsGrid from "./components/ResultsGrid";
import SearchWorkspace from "./components/SearchWorkspace";
import type {
  CategoryItem,
  HealthResponse,
  ProductDetail,
  ProductResult,
  SearchMode,
  SearchResponse,
  SearchSnapshot,
  TextSearchMode,
} from "./types";

type SearchStatus = "idle" | "loading" | "success" | "empty" | "error" | "cancelled";
type SearchInput =
  | { mode: "text"; textMode: TextSearchMode; query: string; topK: number; category: string | null }
  | { mode: "photo"; file: File; topK: number; category: string | null }
  | { mode: "similar"; itemId: string; title: string; topK: number; category: string | null };

interface DialogState {
  product: ProductResult;
  detail: ProductDetail | null;
  loading: boolean;
  error: string | null;
}

export default function App() {
  const [mode, setMode] = useState<SearchMode>("text");
  const [textMode, setTextMode] = useState<TextSearchMode>("semantic");
  const [query, setQuery] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const previewObjectUrl = useRef<string | null>(null);
  const [previewFailed, setPreviewFailed] = useState(false);
  const [category, setCategory] = useState("");
  const [categories, setCategories] = useState<CategoryItem[]>([]);
  const [categoriesLoading, setCategoriesLoading] = useState(true);
  const [categoriesError, setCategoriesError] = useState<string | null>(null);
  const [topK, setTopK] = useState(DEFAULT_TOP_K);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthLoading, setHealthLoading] = useState(true);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [status, setStatus] = useState<SearchStatus>("idle");
  const [results, setResults] = useState<ProductResult[]>([]);
  const [snapshot, setSnapshot] = useState<SearchSnapshot | null>(null);
  const [validationMessage, setValidationMessage] = useState<string | null>(null);
  const [searchError, setSearchError] = useState<ApiError | null>(null);
  const [lastSearchInput, setLastSearchInput] = useState<SearchInput | null>(null);
  const [dialog, setDialog] = useState<DialogState | null>(null);
  const requestCounter = useRef(0);
  const activeSearch = useRef<{ id: number; controller: AbortController } | null>(null);
  const searchBusy = useRef(false);
  const detailCounter = useRef(0);
  const detailController = useRef<AbortController | null>(null);
  const dialogOpener = useRef<HTMLButtonElement | null>(null);

  const loadCategories = useCallback(async () => {
    setCategoriesLoading(true);
    setCategoriesError(null);
    try {
      const response = await getCategories();
      setCategories(response.categories);
    } catch (error) {
      setCategoriesError(readableError(error));
    } finally {
      setCategoriesLoading(false);
    }
  }, []);

  const checkService = useCallback(async () => {
    setHealthLoading(true);
    setHealthError(null);
    try {
      const response = await getReadiness();
      setHealth(response);
    } catch (error) {
      setHealth(null);
      setHealthError(readableError(error));
    } finally {
      setHealthLoading(false);
    }
  }, []);

  useEffect(() => {
    let mounted = true;
    void getCategories()
      .then((response) => {
        if (mounted) setCategories(response.categories);
      })
      .catch((error: unknown) => {
        if (mounted) setCategoriesError(readableError(error));
      })
      .finally(() => {
        if (mounted) setCategoriesLoading(false);
      });
    void getReadiness()
      .then((response) => {
        if (mounted) setHealth(response);
      })
      .catch((error: unknown) => {
        if (mounted) {
          setHealth(null);
          setHealthError(readableError(error));
        }
      })
      .finally(() => {
        if (mounted) setHealthLoading(false);
      });
    return () => {
      mounted = false;
    };
  }, []);

  useEffect(
    () => () => {
      activeSearch.current?.controller.abort();
      detailController.current?.abort();
      if (previewObjectUrl.current) URL.revokeObjectURL(previewObjectUrl.current);
    },
    [],
  );

  const runSearch = useCallback(async (input: SearchInput) => {
    if (searchBusy.current) return;
    searchBusy.current = true;
    const id = ++requestCounter.current;
    const controller = new AbortController();
    activeSearch.current = { id, controller };
    setLastSearchInput(input);
    setValidationMessage(null);
    setSearchError(null);
    setResults([]);
    setStatus("loading");
    setSnapshot({
      mode: input.mode,
      textMode: input.mode === "text" ? input.textMode : undefined,
      query: input.mode === "text" ? input.query : null,
      fileName: input.mode === "photo" ? input.file.name : null,
      similarTitle: input.mode === "similar" ? input.title : null,
      category: input.category,
      topK: input.topK,
    });

    try {
      let response: SearchResponse;
      if (input.mode === "text") {
        response = await searchText(
          input.query,
          input.topK,
          input.category,
          controller.signal,
          input.textMode,
        );
      } else if (input.mode === "photo") {
        response = await searchImage(input.file, input.topK, input.category, controller.signal);
      } else {
        response = await searchSimilar(input.itemId, input.topK, input.category, controller.signal);
      }
      if (id !== requestCounter.current || controller.signal.aborted) return;
      setResults(response.results);
      if (response.timing) {
        setSnapshot((prev) => (prev ? { ...prev, timing: response.timing } : prev));
      }
      setStatus(response.results.length ? "success" : "empty");
    } catch (error) {
      if (id !== requestCounter.current) return;
      if (controller.signal.aborted) {
        setStatus("cancelled");
        return;
      }
      const normalized =
        error instanceof ApiError
          ? error
          : new ApiError(readableError(error), { code: "request_error" });
      setSearchError(normalized);
      setStatus("error");
    } finally {
      if (id === requestCounter.current) {
        searchBusy.current = false;
        activeSearch.current = null;
      }
    }
  }, []);

  function submitSearch() {
    if (status === "loading") return;
    const selectedCategory = category.trim() || null;
    if (mode === "text") {
      const cleaned = query.trim();
      if (!cleaned) {
        setValidationMessage("Enter a product description before searching.");
        return;
      }
      if (cleaned.length > MAX_QUERY_CHARACTERS) {
        setValidationMessage(`Keep your search to ${MAX_QUERY_CHARACTERS} characters or fewer.`);
        return;
      }
      void runSearch({
        mode: "text",
        textMode,
        query: cleaned,
        topK,
        category: selectedCategory,
      });
      return;
    }

    if (!file) {
      setValidationMessage("Choose one product photo before searching.");
      return;
    }
    if (file.size === 0) {
      setValidationMessage("That file is empty. Choose a different photo.");
      return;
    }
    if (file.size > MAX_IMAGE_BYTES) {
      setValidationMessage("This photo is larger than the 10 MiB upload limit.");
      return;
    }
    void runSearch({ mode: "photo", file, topK, category: selectedCategory });
  }

  function cancelSearch() {
    const active = activeSearch.current;
    if (!active) return;
    requestCounter.current += 1;
    active.controller.abort(new DOMException("Search cancelled", "AbortError"));
    activeSearch.current = null;
    searchBusy.current = false;
    setStatus("cancelled");
    setSearchError(null);
  }

  function changeMode(nextMode: SearchMode) {
    if (nextMode === mode) return;
    cancelSearch();
    setMode(nextMode);
    setResults([]);
    setSnapshot(null);
    setStatus("idle");
    setSearchError(null);
    setValidationMessage(null);
  }

  function clearSearch() {
    cancelSearch();
    setQuery("");
    removePhoto();
    setCategory("");
    setTopK(DEFAULT_TOP_K);
    setResults([]);
    setSnapshot(null);
    setStatus("idle");
    setSearchError(null);
    setValidationMessage(null);
  }

  function selectPhoto(selected: File) {
    setValidationMessage(null);
    if (selected.size === 0) {
      removePhoto();
      setValidationMessage("That file is empty. Choose a different photo.");
      return;
    }
    if (selected.size > MAX_IMAGE_BYTES) {
      removePhoto();
      setValidationMessage("This photo is larger than the 10 MiB upload limit.");
      return;
    }
    if (previewObjectUrl.current) URL.revokeObjectURL(previewObjectUrl.current);
    const objectUrl = URL.createObjectURL(selected);
    previewObjectUrl.current = objectUrl;
    setPreviewUrl(objectUrl);
    setPreviewFailed(false);
    setFile(selected);
  }

  function removePhoto() {
    if (previewObjectUrl.current) URL.revokeObjectURL(previewObjectUrl.current);
    previewObjectUrl.current = null;
    setPreviewUrl(null);
    setPreviewFailed(false);
    setFile(null);
  }

  async function inspectProduct(product: ProductResult, opener: HTMLButtonElement) {
    detailController.current?.abort();
    const id = ++detailCounter.current;
    const controller = new AbortController();
    detailController.current = controller;
    dialogOpener.current = opener;
    setDialog({ product, detail: null, loading: true, error: null });
    try {
      const detail = await getProduct(product.item_id, controller.signal);
      if (id === detailCounter.current && !controller.signal.aborted) {
        setDialog({ product, detail, loading: false, error: null });
      }
    } catch (error) {
      if (id === detailCounter.current && !controller.signal.aborted) {
        setDialog({ product, detail: null, loading: false, error: readableError(error) });
      }
    }
  }

  function closeDialog() {
    if (!dialog) return;
    detailCounter.current += 1;
    detailController.current?.abort();
    detailController.current = null;
    setDialog(null);
    window.setTimeout(() => dialogOpener.current?.focus({ preventScroll: true }), 0);
  }

  const isLoading = status === "loading";

  return (
    <div className="app-shell">
      <header className="site-header">
        <a className="brand" href="#top" aria-label="Multimodal Product Search home">
          <span className="brand-mark" aria-hidden="true">
            M
          </span>
          <span>
            Multimodal <strong>Product Search</strong>
          </span>
        </a>
        <div className="header-status">
          <span
            className={
              health
                ? "status-dot is-ready"
                : healthLoading
                  ? "status-dot is-checking"
                  : "status-dot is-offline"
            }
          />
          {health ? (
            <span>
              API ready{" "}
              <span className="status-detail">
                · {health.device ?? "local"} · {health.products?.toLocaleString() ?? "catalogue"}{" "}
                products
              </span>
            </span>
          ) : healthLoading ? (
            <span>Checking local API…</span>
          ) : (
            <>
              <span className="offline-label">API unavailable</span>
              <button
                className="text-button status-retry"
                type="button"
                onClick={() => void checkService()}
              >
                Check again
              </button>
            </>
          )}
        </div>
      </header>

      <main id="top" className="page-content">
        <section className="intro" aria-labelledby="page-title">
          <p className="eyebrow">
            <span className="intro-mark" aria-hidden="true">
              ✳
            </span>{" "}
            YOUR PRODUCT, FOUND
          </p>
          <h1 id="page-title">
            Find the product
            <br className="desktop-break" /> you have in mind.
          </h1>
          <p className="intro-copy">Describe it or upload a photo to find similar products.</p>
        </section>

        <SearchWorkspace
          mode={mode}
          textMode={textMode}
          query={query}
          file={file}
          previewUrl={previewUrl}
          previewFailed={previewFailed}
          category={category}
          categories={categories}
          categoriesLoading={categoriesLoading}
          categoriesError={categoriesError}
          topK={topK}
          loading={isLoading}
          validationMessage={validationMessage}
          onModeChange={changeMode}
          onTextModeChange={setTextMode}
          onQueryChange={(value) => {
            setQuery(value);
            setValidationMessage(null);
          }}
          onPhotoSelected={selectPhoto}
          onPhotoInvalid={(message) => setValidationMessage(message)}
          onPhotoRemove={() => {
            removePhoto();
            setValidationMessage(null);
          }}
          onPreviewError={() => setPreviewFailed(true)}
          onCategoryChange={setCategory}
          onCategoriesRetry={() => void loadCategories()}
          onTopKChange={setTopK}
          onSubmit={submitSearch}
          onCancel={cancelSearch}
          onClear={clearSearch}
        />

        {healthError && (
          <p className="service-message" role="status">
            {healthError} Search requests can be retried after the API is available.
          </p>
        )}

        <section className="results-section" aria-labelledby="results-title" aria-busy={isLoading}>
          <div className="results-heading">
            <div>
              <p className="eyebrow">THE CATALOGUE</p>
              <h2 id="results-title">Closest matches</h2>
              <p className="results-snapshot">
                {snapshot ? describeSnapshot(snapshot) : "Your search results will appear here."}
              </p>
            </div>
            {status === "success" && (
              <div className="results-meta">
                {snapshot?.timing && (
                  <span className="timing-badge" title="CLIP encoding + vector DB retrieval time">
                    {snapshot.timing.total_ms.toFixed(1)} ms
                    {snapshot.timing.encode_ms > 0
                      ? ` (CLIP ${snapshot.timing.encode_ms.toFixed(1)} ms · DB ${snapshot.timing.db_ms.toFixed(1)} ms)`
                      : ` (DB ${snapshot.timing.db_ms.toFixed(1)} ms)`}
                  </span>
                )}
                <span className="result-count">
                  {results.length} {results.length === 1 ? "match" : "matches"}
                </span>
              </div>
            )}
          </div>

          {status === "idle" && (
            <div className="results-placeholder">
              <span className="placeholder-orbit" aria-hidden="true">
                <SearchGlyph />
              </span>
              <div>
                <h3>Search the products you’re looking for</h3>
                <p>Results from the real catalogue will show up here.</p>
              </div>
            </div>
          )}
          {status === "loading" && (
            <div
              className="results-placeholder loading-placeholder"
              role="status"
              aria-live="polite"
            >
              <span className="spinner" aria-hidden="true" />
              <div>
                <h3>Looking through the catalogue</h3>
                <p>This can take a little longer while the local model is warming up.</p>
              </div>
            </div>
          )}
          {status === "empty" && (
            <div className="results-placeholder">
              <span className="placeholder-orbit" aria-hidden="true">
                <SearchGlyph />
              </span>
              <div>
                <h3>No products came back for this search</h3>
                <p>Try a different description or clear the category filter.</p>
              </div>
            </div>
          )}
          {status === "cancelled" && (
            <div className="inline-notice" role="status">
              <span>Search cancelled.</span>
              {lastSearchInput && (
                <button
                  type="button"
                  className="text-button"
                  onClick={() => void runSearch(lastSearchInput)}
                >
                  Try again
                </button>
              )}
            </div>
          )}
          {status === "error" && searchError && (
            <div className="error-panel" role="alert">
              <div className="error-icon" aria-hidden="true">
                !
              </div>
              <div className="error-copy">
                <h3>We couldn’t complete that search</h3>
                <p>{searchError.message}</p>
                {searchError.requestId && (
                  <small>
                    Request ID: <code>{searchError.requestId}</code>
                  </small>
                )}
              </div>
              {lastSearchInput && (
                <button
                  className="button button-secondary"
                  type="button"
                  onClick={() => void runSearch(lastSearchInput)}
                >
                  Try again
                </button>
              )}
            </div>
          )}
          {status === "success" && (
            <ResultsGrid
              results={results}
              onInspect={(product, opener) => void inspectProduct(product, opener)}
            />
          )}
        </section>
      </main>

      <footer className="site-footer">
        <span>Multimodal Product Search</span>
        <span>Real catalogue · Local model</span>
      </footer>

      <ProductDialog
        key={dialog?.product.item_id ?? "closed"}
        product={dialog?.product ?? null}
        detail={dialog?.detail ?? null}
        loading={dialog?.loading ?? false}
        error={dialog?.error ?? null}
        onClose={closeDialog}
        onFindSimilar={(item) => {
          closeDialog();
          void runSearch({
            mode: "similar",
            itemId: item.item_id,
            title: item.title_en?.trim() || item.item_id,
            topK,
            category: category.trim() || null,
          });
        }}
      />
    </div>
  );
}

function readableError(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return "The request could not be completed. Please try again.";
}

function describeSnapshot(snapshot: SearchSnapshot): string {
  let source: string;
  if (snapshot.mode === "text") {
    const engine = snapshot.textMode === "hybrid" ? "Hybrid" : "Semantic";
    source = `${engine} · “${snapshot.query ?? ""}”`;
  } else if (snapshot.mode === "photo") {
    source = `Photo · ${snapshot.fileName ?? "Uploaded image"}`;
  } else {
    source = `Similar to · ${snapshot.similarTitle ?? "Product"}`;
  }
  const filter = snapshot.category ? ` · ${snapshot.category}` : " · All categories";
  return `${source}${filter} · Top ${snapshot.topK}`;
}

function SearchGlyph() {
  return (
    <svg viewBox="0 0 24 24" aria-hidden="true">
      <circle cx="10.8" cy="10.8" r="6.4" />
      <path d="m16 16 4.2 4.2" />
    </svg>
  );
}
