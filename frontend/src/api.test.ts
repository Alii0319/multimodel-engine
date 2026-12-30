import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, getCategories, resolveImageUrl, searchImage, searchText } from "./api";

const searchResponse = { count: 0, category: null, results: [] };

describe("frontend API client", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("sends the documented JSON text request and preserves a null unfiltered category", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(searchResponse));
    vi.stubGlobal("fetch", fetchMock);

    await searchText("water bottle", 5, null);

    const [url, options] = fetchMock.mock.calls[0] as [URL, RequestInit];
    expect(url.toString()).toBe("http://127.0.0.1:8000/api/v1/search/text");
    expect(options.method).toBe("POST");
    expect(options.headers).toEqual({ "Content-Type": "application/json" });
    expect(JSON.parse(String(options.body))).toEqual({
      query: "water bottle",
      top_k: 5,
      category: null,
    });
  });

  it("sends the original image bytes as multipart without setting Content-Type", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(searchResponse));
    vi.stubGlobal("fetch", fetchMock);
    const originalBytes = new Uint8Array([0, 1, 2, 254]);
    const image = new File([originalBytes], "photo.jxl", { type: "" });

    await searchImage(image, 10, "BOTTLE");

    const [, options] = fetchMock.mock.calls[0] as [URL, RequestInit];
    expect(options.headers).toBeUndefined();
    expect(options.body).toBeInstanceOf(FormData);
    const form = options.body as FormData;
    expect(form.get("file")).toMatchObject({ name: "photo.jxl", type: "" });
    expect(form.get("top_k")).toBe("10");
    expect(form.get("category")).toBe("BOTTLE");
    expect(Array.from(new Uint8Array(await (form.get("file") as File).arrayBuffer()))).toEqual([
      ...originalBytes,
    ]);
  });

  it("omits the optional image category when the request is unfiltered", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse(searchResponse));
    vi.stubGlobal("fetch", fetchMock);
    await searchImage(new File(["x"], "a.png"), 5, null);
    const [, options] = fetchMock.mock.calls[0] as [URL, RequestInit];
    expect((options.body as FormData).has("category")).toBe(false);
  });

  it("parses actual category data and resolves relative photos against the API origin", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      jsonResponse({
        count: 1,
        categories: [{ name: "BOTTLE", count: 20 }],
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(getCategories()).resolves.toMatchObject({
      categories: [{ name: "BOTTLE", count: 20 }],
    });
    expect(resolveImageUrl("/assets/images/001/item.jpg")).toBe(
      "http://127.0.0.1:8000/assets/images/001/item.jpg",
    );
    expect(resolveImageUrl("https://cdn.example.test/photo.jpg")).toBe(
      "https://cdn.example.test/photo.jpg",
    );
  });

  it.each([
    [413, "This image is too large."],
    [415, "This image format is not supported."],
    [503, "The search service is busy or not ready yet."],
  ])("maps HTTP %i to useful recovery text", async (status, message) => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          {
            error: {
              code: "request_error",
              message: "backend message",
              request_id: "req-1",
            },
          },
          status,
        ),
      ),
    );

    await expect(getCategories()).rejects.toMatchObject({
      name: "ApiError",
      status,
      message: expect.stringContaining(message),
      requestId: "req-1",
    });
  });

  it("uses the backend 422 message and safely handles non-JSON failures", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(
          jsonResponse(
            {
              error: {
                code: "unknown_category",
                message: "Unknown category 'STRING'.",
                request_id: "req-2",
              },
            },
            422,
          ),
        )
        .mockResolvedValueOnce(
          new Response("<html>proxy failure</html>", {
            status: 502,
            headers: { "content-type": "text/html" },
          }),
        ),
    );

    await expect(getCategories()).rejects.toMatchObject({
      status: 422,
      message: "Unknown category 'STRING'.",
    });
    await expect(getCategories()).rejects.toMatchObject({
      status: 502,
      message: expect.stringContaining("502"),
    });
  });

  it("turns network failure into an actionable API error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(getCategories()).rejects.toBeInstanceOf(ApiError);
    await expect(getCategories()).rejects.toMatchObject({ code: "network_error" });
  });
});

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json" },
  });
}
