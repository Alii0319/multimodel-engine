import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

const mocks = vi.hoisted(() => {
  class MockApiError extends Error {
    status: number | undefined;
    code: string | undefined;
    requestId: string | undefined;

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

  return {
    ApiError: MockApiError,
    getCategories: vi.fn(),
    getProduct: vi.fn(),
    getReadiness: vi.fn(),
    searchImage: vi.fn(),
    searchText: vi.fn(),
  };
});

vi.mock("./api", () => ({
  ApiError: mocks.ApiError,
  API_BASE_URL: "http://127.0.0.1:8000",
  DEFAULT_TOP_K: 5,
  MAX_IMAGE_BYTES: 10 * 1024 * 1024,
  MAX_QUERY_CHARACTERS: 300,
  SUPPORTED_TOP_K: [5, 10, 20],
  getCategories: mocks.getCategories,
  getProduct: mocks.getProduct,
  getReadiness: mocks.getReadiness,
  resolveImageUrl: (path: string) => `http://127.0.0.1:8000${path}`,
  searchImage: mocks.searchImage,
  searchText: mocks.searchText,
}));

const bottle: ProductResultLike = {
  item_id: "BOTTLE-01",
  title_en: "Solimo Water Bottle, 1 Litre",
  product_type: "BOTTLE",
  similarity: 0.286,
  image_url: "/assets/images/001/bottle.jpg",
};

const result = { count: 1, category: null, results: [bottle] };

describe("search experience", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.getReadiness.mockResolvedValue({
      status: "ready",
      device: "cpu",
      model: "epoch_02",
      products: 28_999,
    });
    mocks.getCategories.mockResolvedValue({
      count: 3,
      categories: [
        { name: "BOTTLE", count: 420 },
        { name: "WATCH", count: 50 },
        { name: "SWATCH", count: 12 },
      ],
    });
    mocks.getProduct.mockImplementation(async (itemId: string) => ({
      item_id: itemId,
      title_en: bottle.title_en,
      product_type: bottle.product_type,
      image_id: "IMG-01",
      image_url: bottle.image_url,
    }));
    mocks.searchText.mockResolvedValue(result);
    mocks.searchImage.mockResolvedValue(result);
  });

  it("submits trimmed text on Enter and keeps result labels tied to the submitted query", async () => {
    const user = userEvent.setup();
    render(<App />);
    await screen.findByText(/API ready/);
    const query = screen.getByRole("searchbox", { name: "Describe the product" });
    await user.type(query, "  water bottle  ");
    await user.keyboard("{Enter}");

    expect(await screen.findByRole("heading", { name: bottle.title_en })).toBeVisible();
    expect(mocks.searchText).toHaveBeenCalledWith("water bottle", 5, null, expect.any(AbortSignal));
    expect(screen.getByText(/Text · “water bottle” · All categories · Top 5/)).toBeVisible();
    await user.clear(query);
    await user.type(query, "wooden chair");
    expect(screen.getByText(/Text · “water bottle” · All categories · Top 5/)).toBeVisible();
  });

  it("examples fill the query without submitting it", async () => {
    const user = userEvent.setup();
    render(<App />);
    const example = await screen.findByRole("button", { name: "wooden wardrobe" });
    await user.click(example);
    expect(screen.getByRole("searchbox", { name: "Describe the product" })).toHaveValue(
      "wooden wardrobe",
    );
    expect(mocks.searchText).not.toHaveBeenCalled();
  });

  it("blocks blank and over-limit text before making a request", async () => {
    render(<App />);
    const query = screen.getByRole("searchbox", { name: "Describe the product" });
    const form = query.closest("form");
    expect(form).not.toBeNull();
    if (!form) throw new Error("Text search form was not rendered.");

    fireEvent.submit(form);
    expect(await screen.findByRole("alert")).toHaveTextContent("Enter a product description");
    fireEvent.change(query, { target: { value: "x".repeat(301) } });
    fireEvent.submit(form);
    expect(await screen.findByRole("alert")).toHaveTextContent("300 characters or fewer");
    expect(mocks.searchText).not.toHaveBeenCalled();
  });

  it("does not send duplicate requests while inference is pending", async () => {
    const user = userEvent.setup();
    let finish: ((value: typeof result) => void) | undefined;
    mocks.searchText.mockReturnValueOnce(
      new Promise((resolve) => {
        finish = resolve;
      }),
    );
    render(<App />);
    await user.type(screen.getByRole("searchbox", { name: "Describe the product" }), "bottle");
    const form = screen.getByRole("searchbox", { name: "Describe the product" }).closest("form");
    if (!form) throw new Error("Text search form was not rendered.");
    fireEvent.submit(form);
    fireEvent.submit(form);
    expect(mocks.searchText).toHaveBeenCalledTimes(1);
    finish?.(result);
    expect(await screen.findByRole("heading", { name: bottle.title_en })).toBeVisible();
  });

  it("allows a file with a failed preview and uploads its original File", async () => {
    const user = userEvent.setup();
    const original = new File([new Uint8Array([0, 1, 2])], "photo.jxl", { type: "" });
    render(<App />);
    await user.click(screen.getByRole("button", { name: "Photo" }));
    const input = screen.getByLabelText("Choose photo");
    fireEvent.change(input, { target: { files: [original] } });
    expect(await screen.findByText("photo.jxl")).toBeVisible();
    fireEvent.error(screen.getByAltText("Preview of photo.jxl"));
    expect(screen.getByRole("img", { name: "Photo preview unavailable" })).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Find similar products" }));

    expect(await screen.findByRole("heading", { name: bottle.title_en })).toBeVisible();
    expect(mocks.searchImage).toHaveBeenCalledWith(original, 5, null, expect.any(AbortSignal));
    expect(screen.getByText(/Photo · photo.jxl · All categories · Top 5/)).toBeVisible();
  });

  it("enforces empty and over-limit uploads, then permits a same-name replacement", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByRole("button", { name: "Photo" }));
    const input = screen.getByLabelText("Choose photo");

    fireEvent.change(input, { target: { files: [new File([], "empty.png")] } });
    expect(await screen.findByRole("alert")).toHaveTextContent("file is empty");
    fireEvent.change(input, {
      target: { files: [new File([new Uint8Array(10 * 1024 * 1024 + 1)], "large.jpg")] },
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("10 MiB upload limit");

    const photo = new File(["first"], "same-name.jpg", { type: "image/jpeg" });
    fireEvent.change(input, { target: { files: [photo] } });
    expect(await screen.findByText("same-name.jpg")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Remove" }));
    const replacement = new File(["second"], "same-name.jpg", { type: "image/jpeg" });
    fireEvent.change(input, { target: { files: [replacement] } });
    expect(await screen.findByText("same-name.jpg")).toBeVisible();
    expect(URL.revokeObjectURL).toHaveBeenCalled();
  });

  it("accepts one dropped photo and rejects multiple dropped files", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.click(screen.getByRole("button", { name: "Photo" }));
    const dropZone = screen.getByText("Drop a product photo here").closest("fieldset");
    expect(dropZone).not.toBeNull();
    if (!dropZone) throw new Error("Photo drop zone was not rendered.");

    const first = new File(["image"], "bottle.png", { type: "image/png" });
    fireEvent.drop(dropZone, { dataTransfer: { files: [first] } });
    expect(await screen.findByText("bottle.png")).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Remove" }));

    fireEvent.drop(dropZone, {
      dataTransfer: {
        files: [first, new File(["image"], "cup.png", { type: "image/png" })],
      },
    });
    expect(await screen.findByRole("alert")).toHaveTextContent("one photo at a time");
  });

  it("sends a selected API category, and clearing it restores an unfiltered search", async () => {
    const user = userEvent.setup();
    mocks.searchText.mockResolvedValueOnce({ count: 0, category: "WATCH", results: [] });
    render(<App />);
    const query = screen.getByRole("searchbox", { name: "Describe the product" });
    await user.type(query, "bottle");
    await user.type(screen.getByRole("combobox", { name: "Category filter" }), "WATCH");
    await user.click(screen.getByRole("button", { name: "Search products" }));
    expect(await screen.findByText("No products came back for this search")).toBeVisible();
    expect(mocks.searchText).toHaveBeenLastCalledWith(
      "bottle",
      5,
      "WATCH",
      expect.any(AbortSignal),
    );

    await user.click(screen.getByRole("button", { name: "Clear category filter" }));
    await user.click(screen.getByRole("button", { name: "Search products" }));
    await waitFor(() =>
      expect(mocks.searchText).toHaveBeenLastCalledWith("bottle", 5, null, expect.any(AbortSignal)),
    );
    expect(await screen.findByRole("heading", { name: bottle.title_en })).toBeVisible();
  });

  it("shows a retry action after a service error and recovers on the next request", async () => {
    const user = userEvent.setup();
    mocks.searchText
      .mockRejectedValueOnce(new mocks.ApiError("The search service is busy.", { status: 503 }))
      .mockResolvedValueOnce(result);
    render(<App />);
    await user.type(screen.getByRole("searchbox", { name: "Describe the product" }), "bottle");
    await user.click(screen.getByRole("button", { name: "Search products" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("couldn’t complete that search");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: bottle.title_en })).toBeVisible();
    expect(mocks.searchText).toHaveBeenCalledTimes(2);
  });

  it("opens actual product details and shows cosine as a ranking signal, not a percentage", async () => {
    const user = userEvent.setup();
    render(<App />);
    await user.type(
      screen.getByRole("searchbox", { name: "Describe the product" }),
      "bottle{Enter}",
    );
    await screen.findByRole("heading", { name: bottle.title_en });
    const opener = screen.getByRole("button", { name: `Inspect ${bottle.title_en}` });
    await user.click(opener);
    expect(await screen.findByRole("dialog", { name: "Product information" })).toBeVisible();
    expect(await screen.findByText("IMG-01")).toBeVisible();
    expect(screen.getByText("0.286")).toBeVisible();
    expect(
      screen.getByText("Used to rank these results. This is not a confidence percentage."),
    ).toBeVisible();

    fireEvent(screen.getByRole("dialog"), new Event("cancel", { cancelable: true }));
    await waitFor(() => expect(opener).toHaveFocus());
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("ignores an older response after cancellation and a newer search", async () => {
    const user = userEvent.setup();
    let finishOld: ((value: typeof result) => void) | undefined;
    let finishNew: ((value: typeof result) => void) | undefined;
    mocks.searchText
      .mockReturnValueOnce(
        new Promise((resolve) => {
          finishOld = resolve;
        }),
      )
      .mockReturnValueOnce(
        new Promise((resolve) => {
          finishNew = resolve;
        }),
      );
    const newResult = {
      count: 1,
      category: null,
      results: [{ ...bottle, item_id: "NEW-01", title_en: "New desk lamp" }],
    };
    render(<App />);
    const query = screen.getByRole("searchbox", { name: "Describe the product" });
    await user.type(query, "old query");
    await user.click(screen.getByRole("button", { name: "Search products" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await user.clear(query);
    await user.type(query, "new query");
    await user.click(screen.getByRole("button", { name: "Search products" }));
    finishNew?.(newResult);
    expect(await screen.findByRole("heading", { name: "New desk lamp" })).toBeVisible();
    finishOld?.(result);
    await waitFor(() =>
      expect(screen.queryByRole("heading", { name: bottle.title_en })).not.toBeInTheDocument(),
    );
    expect(screen.getByText(/Text · “new query”/)).toBeVisible();
  });
});

type ProductResultLike = {
  item_id: string;
  title_en: string;
  product_type: string;
  similarity: number;
  image_url: string;
};
