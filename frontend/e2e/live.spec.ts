import { mkdir, readdir } from "node:fs/promises";
import { dirname, extname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test } from "@playwright/test";

test.describe("actual local API integration", () => {
  test.skip(
    !process.env.PW_LIVE_API,
    "Set PW_LIVE_API=1 to use the actual local model/catalogue API.",
  );

  test("searches text and photo, loads catalogue photos/details, clears filters, and fits three viewports", async ({
    page,
  }) => {
    await mkdir("evidence", { recursive: true });
    const pageErrors: string[] = [];
    const failedAssets: string[] = [];
    page.on("pageerror", (error) => pageErrors.push(error.message));
    page.on("response", (response) => {
      if (new URL(response.url()).pathname.startsWith("/assets/") && !response.ok()) {
        failedAssets.push(`${response.status()} ${response.url()}`);
      }
    });
    await page.setViewportSize({ width: 1440, height: 1000 });
    await page.goto("/");
    await expect(page.getByText(/API ready/)).toBeVisible({ timeout: 150_000 });

    const query = page.getByRole("searchbox", { name: "Describe the product" });
    await query.fill("water bottle");
    const textResponse = page.waitForResponse((response) =>
      response.url().endsWith("/api/v1/search/text"),
    );
    await page.getByRole("button", { name: "Search products" }).click();
    const textPayload = (await (await textResponse).json()) as SearchResponseLike;
    expect(textPayload.results.length).toBeGreaterThan(0);
    await expect(
      page.getByRole("heading", { name: textPayload.results[0].title_en ?? "Untitled product" }),
    ).toBeVisible();
    await waitForProductPhoto(page);
    await page.screenshot({ path: resolve("evidence", "live-desktop.png"), fullPage: true });

    const first = textPayload.results[0];
    const inspectButton = page.getByRole("button", {
      name: `Inspect ${first.title_en ?? "Untitled product"}`,
    });
    await inspectButton.click();
    await expect(page.getByRole("dialog", { name: "Product information" })).toBeVisible();
    await expect(page.getByRole("dialog").getByText(first.item_id, { exact: true })).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toBeHidden();

    const sample = process.env.PW_LIVE_IMAGE_PATH || (await findCachedProductImage());
    await page.getByRole("button", { name: "Photo" }).click();
    await page.locator("#product-photo").setInputFiles(sample);
    const imageResponse = page.waitForResponse((response) =>
      response.url().endsWith("/api/v1/search/image"),
    );
    await page.getByRole("button", { name: "Find similar products" }).click();
    const imagePayload = (await (await imageResponse).json()) as SearchResponseLike;
    expect(imagePayload.results.length).toBeGreaterThan(0);
    await expect(
      page.getByRole("heading", { name: imagePayload.results[0].title_en ?? "Untitled product" }),
    ).toBeVisible();
    await waitForProductPhoto(page);

    await page.getByRole("button", { name: "Text" }).click();
    await query.fill("bottle");
    await page.getByRole("combobox", { name: "Category filter" }).fill("BOTTLE");
    await page.getByRole("button", { name: "Search products" }).click();
    await expect(page.getByText(/BOTTLE · Top 5/)).toBeVisible();
    await page.getByRole("button", { name: "Clear category filter" }).click();
    await page.getByRole("button", { name: "Search products" }).click();
    await expect(page.getByText(/All categories · Top 5/)).toBeVisible();

    for (const width of [1440, 768, 390]) {
      await page.setViewportSize({ width, height: 900 });
      await expect
        .poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
        .toBe(true);
      await page.screenshot({ path: resolve("evidence", `live-${width}.png`), fullPage: true });
    }
    expect(failedAssets).toEqual([]);
    expect(pageErrors).toEqual([]);
  });
});

async function waitForProductPhoto(page: import("@playwright/test").Page) {
  const image = page.locator(".product-image-wrap img").first();
  await expect(image).toBeVisible();
  await expect
    .poll(() =>
      image.evaluate((element: HTMLImageElement) => element.complete && element.naturalWidth > 0),
    )
    .toBe(true);
}

async function findCachedProductImage(): Promise<string> {
  const frontendDir = dirname(fileURLToPath(import.meta.url));
  const cacheDir = resolve(frontendDir, "../../.cache/catalog-images");
  const walk = async (directory: string): Promise<string | null> => {
    for (const entry of await readdir(directory, { withFileTypes: true })) {
      const path = resolve(directory, entry.name);
      if (entry.isDirectory()) {
        const found = await walk(path);
        if (found) return found;
      } else if ([".jpg", ".jpeg", ".png", ".webp"].includes(extname(entry.name).toLowerCase())) {
        return path;
      }
    }
    return null;
  };
  const image = await walk(cacheDir);
  if (!image)
    throw new Error(
      `No cached JPEG/PNG/WebP product photo found under ${cacheDir}. Set PW_LIVE_IMAGE_PATH.`,
    );
  return image;
}

interface SearchResponseLike {
  count: number;
  category: string | null;
  results: Array<{
    item_id: string;
    title_en: string | null;
    product_type: string;
    similarity: number;
    image_url: string;
  }>;
}
