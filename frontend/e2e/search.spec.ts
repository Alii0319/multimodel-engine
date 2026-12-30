import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { expect, test } from "@playwright/test";

const product = {
  item_id: "BOTTLE-01",
  title_en: "Reusable Water Bottle, Green",
  product_type: "BOTTLE",
  similarity: 0.284,
  image_url: "/assets/images/test/bottle.svg",
};

test.beforeEach(async ({ page }) => {
  await page.route("http://127.0.0.1:8000/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (request.method() === "OPTIONS") {
      await route.fulfill({
        status: 204,
        headers: {
          "access-control-allow-origin": "*",
          "access-control-allow-methods": "GET, POST",
          "access-control-allow-headers": "content-type",
        },
      });
      return;
    }
    if (url.pathname === "/health/ready") {
      await apiJson(route, { status: "ready", device: "cpu", model: "epoch_02", products: 28_999 });
    } else if (url.pathname === "/api/v1/categories") {
      await apiJson(route, {
        count: 2,
        categories: [
          { name: "BOTTLE", count: 420 },
          { name: "KITCHEN", count: 2_000 },
        ],
      });
    } else if (url.pathname === "/api/v1/products/BOTTLE-01") {
      await apiJson(route, {
        item_id: product.item_id,
        title_en: product.title_en,
        product_type: product.product_type,
        image_id: "IMAGE-01",
        image_url: product.image_url,
      });
    } else if (url.pathname.startsWith("/api/v1/search/")) {
      await apiJson(route, { count: 1, category: null, results: [product] });
    } else if (url.pathname.endsWith("bottle.svg")) {
      await route.fulfill({
        status: 200,
        contentType: "image/svg+xml",
        body: '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="120" viewBox="0 0 120 120"><rect x="42" y="12" width="36" height="18" rx="4" fill="#195447"/><path d="M40 29h40v70a8 8 0 0 1-8 8H48a8 8 0 0 1-8-8z" fill="#bdd7c8"/><path d="M46 62h28v31H46z" fill="#e6f0e8"/></svg>',
      });
    } else {
      await apiJson(
        route,
        { error: { code: "not_found", message: "Not found", request_id: "e2e" } },
        404,
      );
    }
  });
});

test("text and photo search show real-shaped results, served photos, and details", async ({
  page,
}) => {
  const consoleErrors: string[] = [];
  page.on("pageerror", (error) => consoleErrors.push(error.message));
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.goto("/");
  await expect(page.getByText(/API ready/)).toBeVisible();
  await page.getByRole("searchbox", { name: "Describe the product" }).fill("water bottle");
  await page.getByRole("button", { name: "Search products" }).click();
  await expect(page.getByRole("heading", { name: product.title_en })).toBeVisible();
  await expect(page.locator(".product-image-wrap img")).toHaveJSProperty("naturalWidth", 120);

  const screenshotDir = resolve("evidence");
  mkdirSync(screenshotDir, { recursive: true });
  await page.screenshot({ path: resolve(screenshotDir, "mock-desktop.png"), fullPage: true });

  const inspectButton = page.getByRole("button", { name: `Inspect ${product.title_en}` });
  await inspectButton.click();
  await expect(page.getByRole("dialog", { name: "Product information" })).toBeVisible();
  await expect(page.getByText("IMAGE-01")).toBeVisible();
  await expect(page.getByText("0.284")).toBeVisible();
  await page.getByRole("button", { name: "Close product details" }).click();
  await expect(inspectButton).toBeFocused();

  await page.setViewportSize({ width: 390, height: 844 });
  await inspectButton.click();
  await expect(page.getByRole("dialog", { name: "Product information" })).toBeVisible();
  await expect
    .poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
    .toBe(true);
  await page.screenshot({ path: resolve(screenshotDir, "mock-dialog-390.png"), fullPage: true });
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();
  await expect(inspectButton).toBeFocused();

  await page.getByRole("button", { name: "Photo" }).click();
  await page.locator("#product-photo").setInputFiles({
    name: "sample.png",
    mimeType: "image/png",
    buffer: Buffer.from(
      "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/T3sAAAAASUVORK5CYII=",
      "base64",
    ),
  });
  await page.getByRole("button", { name: "Find similar products" }).click();
  await expect(page.getByText(/Photo · sample\.png/)).toBeVisible();
  await expect(page.getByRole("heading", { name: product.title_en })).toBeVisible();
  expect(consoleErrors).toEqual([]);
});

test("filter clearing works and the result grid fits tablet and mobile viewports", async ({
  page,
}) => {
  mkdirSync("evidence", { recursive: true });
  await page.goto("/");
  await page.getByRole("searchbox", { name: "Describe the product" }).fill("water bottle");
  await page.getByRole("combobox", { name: "Category filter" }).fill("BOTTLE");
  await page.getByRole("button", { name: "Search products" }).click();
  await expect(page.getByText(/BOTTLE · Top 5/)).toBeVisible();
  await page.getByRole("button", { name: "Clear category filter" }).click();
  await page.getByRole("button", { name: "Search products" }).click();
  await expect(page.getByText(/All categories · Top 5/)).toBeVisible();

  for (const width of [768, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await expect
      .poll(() => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
      .toBe(true);
    await page.screenshot({ path: resolve("evidence", `mock-${width}.png`), fullPage: true });
  }
});

async function apiJson(route: import("@playwright/test").Route, json: unknown, status = 200) {
  await route.fulfill({
    status,
    json,
    headers: { "access-control-allow-origin": "*" },
  });
}
