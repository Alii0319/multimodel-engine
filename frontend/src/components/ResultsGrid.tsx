import { type SyntheticEvent, useState } from "react";
import { resolveImageUrl } from "../api";
import type { ProductResult } from "../types";

interface ResultsGridProps {
  results: ProductResult[];
  onInspect: (product: ProductResult, opener: HTMLButtonElement) => void;
}

export default function ResultsGrid({ results, onInspect }: ResultsGridProps) {
  return (
    <ul className="results-grid" aria-label="Product matches">
      {results.map((product) => (
        <ProductCard key={product.item_id} product={product} onInspect={onInspect} />
      ))}
    </ul>
  );
}

function ProductCard({
  product,
  onInspect,
}: {
  product: ProductResult;
  onInspect: ResultsGridProps["onInspect"];
}) {
  const [imageFailed, setImageFailed] = useState(false);
  const title = product.title_en?.trim() || "Untitled product";

  function imageError(event: SyntheticEvent<HTMLImageElement>) {
    event.currentTarget.hidden = true;
    setImageFailed(true);
  }

  return (
    <li className="product-card">
      <div className="product-image-wrap">
        {!imageFailed ? (
          <img
            src={resolveImageUrl(product.image_url)}
            alt={title}
            loading="lazy"
            onError={imageError}
          />
        ) : (
          <div className="image-fallback" role="img" aria-label={`Photo unavailable for ${title}`}>
            <span className="fallback-mark">M</span>
            <span>Photo unavailable</span>
          </div>
        )}
        <span className="category-chip">{product.product_type}</span>
      </div>
      <div className="product-card-copy">
        <p className="product-id">{product.item_id}</p>
        <h3>{title}</h3>
        <button
          className="inspect-link"
          type="button"
          aria-label={`Inspect ${title}`}
          onClick={(event) => onInspect(product, event.currentTarget)}
        >
          Inspect product <span aria-hidden="true">↗</span>
        </button>
      </div>
    </li>
  );
}
