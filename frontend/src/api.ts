import type {
  CategoriesResponse,
  HealthResponse,
  ProductDetail,
  SearchResponse,
  TextSearchMode,
} from "./types";

const rawBase = import.meta.env.VITE_API_BASE_URL;
const configuredBase = rawBase === undefined ? "http://127.0.0.1:8000" : rawBase.trim();
export const API_BASE_URL = configuredBase.replace(/\/+$/, "");

function buildApiUrl(path: string): string {
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  if (!API_BASE_URL) return normalizedPath;
  return new URL(normalizedPath, `${API_BASE_URL}/`).toString();
}
export const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
export const MAX_QUERY_CHARACTERS = 300;
export const DEFAULT_TOP_K = 5;
export const SUPPORTED_TOP_K = [5, 10, 20] as const;
export const REQUEST_TIMEOUT_MS = 120_000;

interface ErrorBody {
  error?: { code?: unknown; message?: unknown; request_id?: unknown };
  detail?: unknown;
}

export class ApiError extends Error {
  readonly status: number | undefined;
  readonly code: string | undefined;
  readonly requestId: string | undefined;

  constructor(
    message: string,
    options: { status?: number; code?: string; requestId?: string } = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.status = options.status;
    this.code = options.code;
    this.requestId = options.requestId;
  }
}

export function resolveImageUrl(imageUrl: string): string {
  return buildApiUrl(imageUrl);
}

function statusMessage(status: number): string | undefined {
  switch (status) {
    case 413:
      return "This image is too large. The maximum upload size is 10 MiB.";
    case 415:
      return "This image format is not supported. Try JPEG, PNG, WebP, or JPEG XL.";
    case 503:
      return "The search service is busy or not ready yet. Please try again shortly.";
    default:
      return undefined;
  }
}

function detailMessage(detail: unknown): string | undefined {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const first = detail.find(
      (item): item is { msg: string } =>
        typeof item === "object" && item !== null && "msg" in item && typeof item.msg === "string",
    );
    return first?.msg;
  }
  return undefined;
}

async function responseJson(response: Response): Promise<unknown> {
  const contentType = response.headers.get("content-type")?.toLowerCase() ?? "";
  if (!contentType.includes("application/json") && !contentType.includes("+json")) return null;
  try {
    return await response.json();
  } catch {
    return null;
  }
}

async function request<T>(
  path: string,
  init: RequestInit = {},
  timeoutMs = REQUEST_TIMEOUT_MS,
): Promise<T> {
  const controller = new AbortController();
  const parentSignal = init.signal;
  const abortFromParent = () =>
    controller.abort(parentSignal?.reason ?? new DOMException("Search cancelled", "AbortError"));
  if (parentSignal?.aborted) abortFromParent();
  else parentSignal?.addEventListener("abort", abortFromParent, { once: true });

  let timedOut = false;
  const timer = globalThis.setTimeout(() => {
    timedOut = true;
    controller.abort(new DOMException("The request timed out", "TimeoutError"));
  }, timeoutMs);

  try {
    let response: Response;
    try {
      response = await fetch(buildApiUrl(path), {
        ...init,
        signal: controller.signal,
      });
    } catch (error) {
      if (timedOut) {
        throw new ApiError(
          "The search took too long. You can retry it when the service is ready.",
          {
            code: "timeout",
          },
        );
      }
      if (controller.signal.aborted) throw error;
      throw new ApiError(
        `Cannot reach the search API at ${API_BASE_URL}. Start the FastAPI backend, then retry.`,
        { code: "network_error" },
      );
    }

    const body = await responseJson(response);
    if (!response.ok) {
      const parsed = body as ErrorBody | null;
      const apiError = parsed?.error;
      const message =
        statusMessage(response.status) ??
        (typeof apiError?.message === "string" ? apiError.message : undefined) ??
        detailMessage(parsed?.detail) ??
        `The search service returned an error (${response.status}). Please try again.`;
      throw new ApiError(message, {
        status: response.status,
        code: typeof apiError?.code === "string" ? apiError.code : undefined,
        requestId: typeof apiError?.request_id === "string" ? apiError.request_id : undefined,
      });
    }
    if (body === null) {
      throw new ApiError("The search service returned an unreadable response. Please retry.", {
        status: response.status,
        code: "invalid_response",
      });
    }
    return body as T;
  } finally {
    globalThis.clearTimeout(timer);
    parentSignal?.removeEventListener("abort", abortFromParent);
  }
}

export function getReadiness(signal?: AbortSignal): Promise<HealthResponse> {
  return request<HealthResponse>("/health/ready", { signal });
}

export function getCategories(signal?: AbortSignal): Promise<CategoriesResponse> {
  return request<CategoriesResponse>("/api/v1/categories", { signal });
}

export function getProduct(itemId: string, signal?: AbortSignal): Promise<ProductDetail> {
  return request<ProductDetail>(`/api/v1/products/${encodeURIComponent(itemId)}`, { signal });
}

export function searchText(
  query: string,
  topK: number,
  category: string | null,
  signal?: AbortSignal,
  mode: TextSearchMode = "semantic",
): Promise<SearchResponse> {
  return request<SearchResponse>("/api/v1/search/text", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      query,
      top_k: topK,
      category,
      ...(mode !== "semantic" ? { mode } : {}),
    }),
    signal,
  });
}

export function searchSimilar(
  itemId: string,
  topK: number,
  category: string | null,
  signal?: AbortSignal,
): Promise<SearchResponse> {
  const params = new URLSearchParams({ top_k: String(topK) });
  if (category) params.set("category", category);
  return request<SearchResponse>(
    `/api/v1/products/${encodeURIComponent(itemId)}/similar?${params.toString()}`,
    { signal },
  );
}

export function searchImage(
  file: File,
  topK: number,
  category: string | null,
  signal?: AbortSignal,
): Promise<SearchResponse> {
  const body = new FormData();
  body.append("file", file, file.name);
  body.append("top_k", String(topK));
  if (category) body.append("category", category);
  return request<SearchResponse>("/api/v1/search/image", {
    method: "POST",
    body,
    signal,
  });
}
