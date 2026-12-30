import type { CategoryItem } from "../types";

interface CategoryFilterProps {
  value: string;
  categories: CategoryItem[];
  loading: boolean;
  error: string | null;
  onChange: (value: string) => void;
  onRetry: () => void;
}

export default function CategoryFilter({
  value,
  categories,
  loading,
  error,
  onChange,
  onRetry,
}: CategoryFilterProps) {
  return (
    <div className="filter-field">
      <label htmlFor="category-filter">Category</label>
      <div className="filter-control">
        <input
          id="category-filter"
          aria-label="Category filter"
          aria-autocomplete="list"
          list="catalog-category-options"
          placeholder="All categories"
          value={value}
          onChange={(event) => onChange(event.currentTarget.value)}
          autoComplete="off"
        />
        <datalist id="catalog-category-options">
          {categories.map((category) => (
            <option
              key={category.name}
              value={category.name}
              label={`${category.name} (${category.count.toLocaleString()})`}
            />
          ))}
        </datalist>
        {value && (
          <button
            className="filter-clear"
            type="button"
            aria-label="Clear category filter"
            onClick={() => onChange("")}
          >
            ×
          </button>
        )}
      </div>
      {loading && <span className="field-note">Loading catalogue categories…</span>}
      {error && (
        <span className="field-note field-note-error">
          {error}{" "}
          <button type="button" className="text-button" onClick={onRetry}>
            Retry
          </button>
        </span>
      )}
    </div>
  );
}
