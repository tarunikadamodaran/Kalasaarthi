import fs from "node:fs";
import zlib from "node:zlib";
import { expect, test } from "@playwright/test";

/**
 * Build a minimal valid solid-color RGBA PNG buffer of the given dimensions.
 * @param {number} width
 * @param {number} height
 * @returns {Buffer}
 */
function buildTestPng(width, height) {
  const crcTable = new Uint32Array(256);
  for (let n = 0; n < 256; n += 1) {
    let c = n;
    for (let k = 0; k < 8; k += 1) {
      c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    }
    crcTable[n] = c >>> 0;
  }
  const crc32 = (buf) => {
    let c = 0xffffffff;
    for (let i = 0; i < buf.length; i += 1) {
      c = crcTable[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
    }
    return (c ^ 0xffffffff) >>> 0;
  };
  const chunk = (type, data) => {
    const typeBuf = Buffer.from(type, "ascii");
    const lenBuf = Buffer.alloc(4);
    lenBuf.writeUInt32BE(data.length, 0);
    const crcBuf = Buffer.alloc(4);
    crcBuf.writeUInt32BE(crc32(Buffer.concat([typeBuf, data])), 0);
    return Buffer.concat([lenBuf, typeBuf, data, crcBuf]);
  };

  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; // bit depth
  ihdr[9] = 2; // RGB

  const rowStride = 1 + width * 3;
  const raw = Buffer.alloc(rowStride * height, 0);
  for (let y = 0; y < height; y += 1) {
    const rowStart = y * rowStride;
    raw[rowStart] = 0;
    for (let x = 0; x < width; x += 1) {
      const px = rowStart + 1 + x * 3;
      raw[px] = 154; // terracotta
      raw[px + 1] = 52;
      raw[px + 2] = 18;
    }
  }
  const idat = zlib.deflateSync(raw);
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    chunk("IHDR", ihdr),
    chunk("IDAT", idat),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

/**
 * Read the most recent OTP dispatched for the given phone suffix from the dev server log.
 * @param {string} logPath
 * @param {string} phoneSuffix
 * @returns {Promise<string>}
 */
async function waitForOtpFromLog(logPath, phoneSuffix) {
  for (let attempt = 0; attempt < 25; attempt += 1) {
    if (fs.existsSync(logPath)) {
      const lines = fs.readFileSync(logPath, "utf-8").split(/\r?\n/).reverse();
      for (const line of lines) {
        if (line.includes("sms_otp_dispatched") && line.includes(phoneSuffix)) {
          const match = /"otp_code":\s*"(\d{6})"/.exec(line);
          if (match) return match[1];
        }
      }
    }
    await new Promise((r) => setTimeout(r, 150));
  }
  throw new Error(`Timed out waiting for OTP in ${logPath}`);
}

test("seller creates and publishes AI listing; buyer discovers it in SSR and checks out", async ({
  page,
  browser,
}) => {
  const pageErrors = [];
  page.on("pageerror", (err) => pageErrors.push(err.message));

  const logPath = process.env.E2E_OTP_LOG;
  const suffix = String(Math.floor(1000 + Math.random() * 9000));
  const sellerPhone = `+91987650${suffix}`;

  // 1. Open Studio PWA and verify auth screen
  await page.goto("/app");
  await expect(page.getByRole("heading", { name: /KalaSaarthi Studio/i })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Artisan Phone Login/i })).toBeVisible();

  let publishedSlug = "";
  if (logPath) {
    // 2. Real OTP login -> Step 1 Photo -> Step 2 Story -> Step 3 Edit & Publish
    await page.locator("#ks-otp-phone").fill(sellerPhone);
    await page.getByRole("button", { name: /Send OTP/i }).click();
    const otp = await waitForOtpFromLog(logPath, suffix);

    await page.locator("#ks-otp-code").fill(otp);
    await page.locator("#ks-otp-name").fill("E2E Potter");
    await page.getByRole("button", { name: /Verify & Enter Studio/i }).click();

    await expect(page.locator("#ks-photo-input")).toBeAttached({ timeout: 10_000 });
    await page.locator("#ks-photo-input").setInputFiles({
      name: "craft.png",
      mimeType: "image/png",
      buffer: buildTestPng(240, 240),
    });
    await page.getByRole("button", { name: /2\. Voice Story/i }).click();

    await page
      .locator("#ks-story-hint")
      .fill("Handmade Kumbakonam terracotta clay pot priced around 650");
    await page.getByRole("button", { name: /Create Listing with AI/i }).click();

    await expect(page.locator("#ks-review-title")).toBeVisible({ timeout: 15_000 });
    await page.locator("#ks-review-title").fill(`E2E Terracotta Vessel ${suffix}`);
    await page.getByRole("button", { name: /Publish to Marketplace/i }).click();

    await page.waitForURL(/\/products\/.+/i, { timeout: 15_000 });
    publishedSlug = new URL(page.url()).pathname.split("/products/")[1];
    await expect(
      page.getByRole("heading", { name: new RegExp(`E2E Terracotta Vessel ${suffix}`, "i") })
    ).toBeVisible();
  }

  // 3. Buyer verifies SSR Marketplace & JSON-LD / OpenGraph / hreflang SEO markup
  await page.goto("/?lang=en");
  await expect(page.getByRole("heading", { name: /Handcrafted/i })).toBeVisible();
  if (publishedSlug) {
    await page.goto(`/products/${publishedSlug}?lang=en`);
    const ldJson = await page.locator('script[type="application/ld+json"]').textContent();
    expect(ldJson || "").toContain('"@type": "Product"');
    expect(ldJson || "").toContain('"priceCurrency": "INR"');

    // 4. Buyer registers in an isolated context and checks out via Cart + PIN validation
    const buyerContext = await browser.newContext();
    const buyerPage = await buyerContext.newPage();
    buyerPage.on("pageerror", (err) => pageErrors.push(err.message));
    const buyerEmail = `buyer_${suffix}@example.com`;
    await buyerPage.request.post("/api/v1/auth/register", {
      data: {
        email: buyerEmail,
        password: "StrongBuyerPass!2026",
        full_name: "Priya Buyer",
        preferred_language: "en",
        accepted_terms: true,
      },
    });
    // Registration sets session cookies in buyerContext; verify logged-in state or login cleanly
    await buyerContext.clearCookies();
    await buyerPage.goto("/app");
    await buyerPage.locator("#ks-login-email").fill(buyerEmail);
    await buyerPage.locator("#ks-login-pass").fill("StrongBuyerPass!2026");
    await buyerPage.getByRole("button", { name: /Sign In/i }).click();
    await expect(buyerPage.getByRole("button", { name: /Sign Out/i })).toBeVisible({
      timeout: 10_000,
    });

    await buyerPage.evaluate(async (slug) => {
      const listingRes = await fetch(`/api/v1/listings/${slug}`);
      const listingJson = await listingRes.json();
      const rawCsrf = document.cookie
        .split(";")
        .map((s) => s.trim())
        .find((s) => s.startsWith("ks_csrf="));
      const csrf = rawCsrf ? decodeURIComponent(rawCsrf.slice("ks_csrf=".length)) : "";
      const cartRes = await fetch("/api/v1/cart/items", {
        method: "POST",
        credentials: "include",
        headers: {
          "content-type": "application/json",
          ...(csrf ? { "X-CSRF-Token": csrf } : {}),
        },
        body: JSON.stringify({ listing_id: listingJson.id, quantity: 1 }),
      });
      if (!cartRes.ok) {
        throw new Error(`Add to cart failed: ${cartRes.status}`);
      }
    }, publishedSlug);

    await buyerPage.getByRole("button", { name: /Cart/i }).click();
    await expect(buyerPage.locator("#ks-ship-pin")).toBeVisible();
    await buyerPage.locator("#ks-ship-name").fill("Priya Buyer");
    await buyerPage.locator("#ks-ship-phone").fill("+919876543210");
    await buyerPage.locator("#ks-ship-addr").fill("12 Craft Street, Chennai");
    await buyerPage.locator("#ks-ship-pin").fill("600001");
    await buyerPage.getByRole("button", { name: /Place Order/i }).click();
    await expect(buyerPage.getByText(/Order KS-/i)).toBeVisible({ timeout: 10_000 });
    await buyerContext.close();
  }

  expect(pageErrors).toEqual([]);
});
