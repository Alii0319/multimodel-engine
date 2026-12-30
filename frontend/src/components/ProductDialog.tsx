import { type SyntheticEvent, useEffect, useRef, useState } from "react";
import { resolveImageUrl } from "../api";
import type { ProductDetail, ProductResult } from "../types";

interface ProductDialogProps {
  product: ProductResult | null;
  detail: ProductDetail | null;
  loading: boolean;
  error: string | null;
  onClose: () => void;
  onFindSimilar?: (product: ProductResult) => void;
}

export default function ProductDialog({
  product,
  detail,
  loading,
  error,
  onClose,
  onFindSimilar,
}: ProductDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const ignoreNextCloseEvent = useRef(false);
  const [imageFailed, setImageFailed] = useState(false);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog || !product) return;
    setImageFailed(false);
    if (!dialog.open) {
      if (typeof dialog.showModal === "function") dialog.showModal();
      else dialog.setAttribute("open", "");
    }
    return () => {
      if (dialog.open && typeof dialog.close === "function") {
        ignoreNextCloseEvent.current = true;
        dialog.close();
      } else dialog.removeAttribute("open");
    };
  }, [product]);

  if (!product) return null;

  const title = detail?.title_en?.trim() || product.title_en?.trim() || "Untitled product";
  const productType = detail?.product_type || product.product_type;
  const imageUrl = detail?.image_url || product.image_url;

  function imageError(event: SyntheticEvent<HTMLImageElement>) {
    event.currentTarget.hidden = true;
    setImageFailed(true);
  }

  return (
    <dialog
      ref={dialogRef}
      className="product-dialog"
      aria-labelledby="product-dialog-title"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClose={() => {
        if (ignoreNextCloseEvent.current) {
          ignoreNextCloseEvent.current = false;
          return;
        }
        onClose();
      }}
    >
      <div className="dialog-header">
        <div>
          <p className="eyebrow">PRODUCT DETAILS</p>
          <h2 id="product-dialog-title">Product information</h2>
        </div>
        <button
          className="dialog-close"
          type="button"
          aria-label="Close product details"
          onClick={onClose}
        >
          ×
        </button>
      </div>
      <div className="dialog-body">
        <div className="dialog-image">
          {!imageFailed ? (
            <img src={resolveImageUrl(imageUrl)} alt={title} onError={imageError} />
          ) : (
            <div
              className="image-fallback"
              role="img"
              aria-label={`Photo unavailable for ${title}`}
            >
              <span className="fallback-mark">M</span>
              <span>Photo unavailable</span>
            </div>
          )}
        </div>
        <div className="dialog-information">
          <span className="category-chip dialog-category">{productType}</span>
          <h3>{title}</h3>
          <dl className="product-metadata">
            <div>
              <dt>Product ID</dt>
              <dd>{product.item_id}</dd>
            </div>
            <div>
              <dt>Category</dt>
              <dd>{productType}</dd>
            </div>
            {detail?.image_id && (
              <div>
                <dt>Image ID</dt>
                <dd>{detail.image_id}</dd>
              </div>
            )}
          </dl>
          <div className="similarity-note">
            <span>Cosine similarity</span>
            <strong>{product.similarity.toFixed(3)}</strong>
            <p>Used to rank these results. This is not a confidence percentage.</p>
          </div>
          {onFindSimilar && (
            <button
              type="button"
              className="button button-primary similar-button"
              onClick={() => onFindSimilar(product)}
            >
              Find visually similar
            </button>
          )}
          {loading && (
            <p className="detail-state" role="status">
              Loading product details…
            </p>
          )}
          {error && (
            <p className="detail-state detail-error" role="status">
              {error}
            </p>
          )}
        </div>
      </div>
    </dialog>
  );
}
