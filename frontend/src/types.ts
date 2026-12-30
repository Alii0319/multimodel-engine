export type SearchMode = "text" | "photo";
export type TextSearchMode = "semantic" | "hybrid";

export interface CategoryItem {
  name: string;
  count: number;
}

export interface CategoriesResponse {
  count: number;
  categories: CategoryItem[];
}

export interface HealthResponse {
  status: string;
  device: string | null;
  model: string | null;
  products: number | null;
}

export interface ProductResult {
  item_id: string;
  title_en: string | null;
  product_type: string;
  similarity: number;
  image_url: string;
}

export interface SearchTiming {
  encode_ms: number;
  db_ms: number;
  total_ms: number;
}

export interface SearchResponse {
  count: number;
  category: string | null;
  mode?: string;
  timing?: SearchTiming | null;
  results: ProductResult[];
}

export interface ProductDetail {
  item_id: string;
  title_en: string | null;
  product_type: string;
  image_id?: string | null;
  image_url: string;
}

export interface ApiErrorPayload {
  code: string;
  message: string;
  request_id: string;
}

export interface ApiErrorResponse {
  error: ApiErrorPayload;
}

export interface SearchSnapshot {
  mode: SearchMode | "similar";
  textMode?: TextSearchMode;
  query: string | null;
  fileName: string | null;
  similarTitle?: string | null;
  category: string | null;
  topK: number;
  timing?: SearchTiming | null;
}
