import axe from "axe-core";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiClient } from "../src/js/api/client.js";
import { KsAnalyticsChart } from "../src/js/components/ks-analytics-chart.js";
import { KsAuthPanel } from "../src/js/components/ks-auth-panel.js";
import { KsBuyerCart } from "../src/js/components/ks-buyer-cart.js";
import { KsSellerWizard } from "../src/js/components/ks-seller-wizard.js";
import { formatINR, t } from "../src/js/i18n/i18n.js";
import { appStore, mountApp } from "../src/js/main.js";
import {
  enqueueOfflineDraft,
  listOfflineDrafts,
  removeOfflineDraft,
} from "../src/js/pwa/offline-queue.js";
import { HistoryRouter } from "../src/js/router/router.js";

function installInMemoryIndexedDb() {
  /** @type {Map<string, unknown>} */
  const records = new Map();
  const makeRequest = (/** @type {() => unknown} */ exec) => {
    /** @type {{ result: unknown, error: unknown, onsuccess: ((ev: unknown) => void) | null, onerror: ((ev: unknown) => void) | null }} */
    const req = { result: undefined, error: null, onsuccess: null, onerror: null };
    setTimeout(() => {
      req.result = exec();
      if (req.onsuccess) req.onsuccess({});
    }, 0);
    return req;
  };
  const fakeDb = {
    objectStoreNames: { contains: () => true },
    createObjectStore: () => ({}),
    close: () => {},
    transaction: () => {
      /** @type {{ oncomplete: ((ev: unknown) => void) | null, onerror: ((ev: unknown) => void) | null, objectStore: () => unknown }} */
      const tx = {
        oncomplete: null,
        onerror: null,
        objectStore: () => ({
          put: (/** @type {{ id: string }} */ val) => {
            records.set(val.id, val);
            setTimeout(() => tx.oncomplete && tx.oncomplete({}), 0);
          },
          getAll: () => makeRequest(() => Array.from(records.values())),
          delete: (/** @type {string} */ key) => {
            records.delete(key);
            setTimeout(() => tx.oncomplete && tx.oncomplete({}), 0);
          },
        }),
      };
      return tx;
    },
  };
  vi.stubGlobal("indexedDB", {
    open: () => {
      /** @type {{ result: unknown, error: unknown, onupgradeneeded: (() => void) | null, onsuccess: (() => void) | null, onerror: (() => void) | null }} */
      const req = {
        result: fakeDb,
        error: null,
        onupgradeneeded: null,
        onsuccess: null,
        onerror: null,
      };
      setTimeout(() => {
        if (req.onupgradeneeded) req.onupgradeneeded();
        if (req.onsuccess) req.onsuccess();
      }, 0);
      return req;
    },
  });
}

describe("i18n and currency formatting", () => {
  it("translates en/hi/ta and formats INR with plurals and fallbacks", () => {
    expect(t("en", "nav.marketplace")).toBe("Marketplace");
    expect(t("hi", "nav.marketplace")).toBe("बाज़ार");
    expect(t("ta", "nav.marketplace")).toBe("சந்தை");
    expect(t("en", "missing.key")).toBe("missing.key");
    expect(t(/** @type {"en"} */ ("fr"), "nav.marketplace")).toBe("Marketplace");
    expect(t("en", "analytics.totalListings", { count: 1 })).toBe("1 listing");
    expect(t("en", "analytics.totalListings", { count: 4 })).toBe("4 listings");
    expect(t("en", "analytics.totalListings")).toBe("0 listings");
    expect(t("hi", "analytics.totalListings", { count: 2 })).toBe("2 शिल्प");
    expect(formatINR(45000, "en")).toContain("450");
    expect(formatINR(45000)).toContain("450");
  });
});

describe("HistoryRouter", () => {
  it("navigates via pushState and responds to popstate", () => {
    /** @type {string[]} */
    const visited = [];
    const router = new HistoryRouter((path) => visited.push(path));
    router.start();
    router.navigate("/app/seller/new");
    router.navigate("/app/seller/new");
    window.dispatchEvent(new Event("popstate"));
    router.destroy();
    expect(visited).toContain("/app/seller/new");
  });
});

describe("Offline IndexedDB draft queue", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("enqueues, lists, and deletes drafts offline", async () => {
    installInMemoryIndexedDb();
    await enqueueOfflineDraft({
      id: "draft-1",
      language: "ta",
      transcriptHint: "Clay pot",
      imageBlob: null,
      voiceBlob: null,
      createdAt: "2026-12-11T00:00:00Z",
    });
    const list1 = await listOfflineDrafts();
    expect(list1).toHaveLength(1);
    expect(list1[0].id).toBe("draft-1");
    await removeOfflineDraft("draft-1");
    const list2 = await listOfflineDrafts();
    expect(list2).toHaveLength(0);
  });
});

describe("Web Components and WCAG 2.2 AA accessibility", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    document.body.replaceChildren();
    document.cookie = "ks_csrf=test-csrf";
    appStore.setState({ ready: false, lang: "en", user: null, route: "/app" });
  });

  it("renders KsAuthPanel with zero axe violations and handles OTP, buyer login, and errors", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ sent: true, expires_in_seconds: 300 }), {
          status: 200,
          headers: { "content-type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ user: { id: "u1", role: "seller", full_name: "Lakshmi" } }), {
          status: 200,
          headers: { "content-type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Invalid credentials" }), {
          status: 401,
          headers: { "content-type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Invalid credentials" }), {
          status: 401,
          headers: { "content-type": "application/json" },
        })
      );
    vi.stubGlobal("fetch", fetchMock);

    const onAuth = vi.fn();
    const panel = new KsAuthPanel(new ApiClient(), "en", onAuth);
    document.body.appendChild(panel);

    const results = await axe.run(panel);
    expect(results.violations).toEqual([]);

    const phone = /** @type {HTMLInputElement} */ (panel.querySelector("#ks-otp-phone"));
    phone.value = "+919876543210";
    const sendBtn = /** @type {HTMLButtonElement} */ (
      Array.from(panel.querySelectorAll("button")).find((b) => b.type === "button")
    );
    sendBtn.click();
    await new Promise((r) => setTimeout(r, 10));

    const code = /** @type {HTMLInputElement} */ (panel.querySelector("#ks-otp-code"));
    code.value = "123456";
    const forms = panel.querySelectorAll("form");
    forms[0].dispatchEvent(new Event("submit", { cancelable: true }));
    await new Promise((r) => setTimeout(r, 10));
    expect(onAuth).toHaveBeenCalledTimes(1);

    // Buyer login failure surfaces status banner, then success calls onAuth
    const email = /** @type {HTMLInputElement} */ (panel.querySelector("#ks-login-email"));
    const pass = /** @type {HTMLInputElement} */ (panel.querySelector("#ks-login-pass"));
    email.value = "buyer@example.com";
    pass.value = "wrong";
    forms[1].dispatchEvent(new Event("submit", { cancelable: true }));
    await new Promise((r) => setTimeout(r, 20));
    expect(panel.textContent).toContain("Invalid credentials");

    fetchMock.mockResolvedValueOnce(
      new Response(JSON.stringify({ user: { id: "b1", role: "buyer", full_name: "Ananya" } }), {
        status: 200,
        headers: { "content-type": "application/json" },
      })
    );
    pass.value = "correct";
    forms[1].dispatchEvent(new Event("submit", { cancelable: true }));
    await new Promise((r) => setTimeout(r, 20));
    expect(onAuth).toHaveBeenCalledTimes(2);

    panel.setLanguage("ta");
    expect(panel.textContent).toContain("OTP");
  });

  it("completes 3-step KsSellerWizard flow with zero axe violations and handles offline queueing", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ media_id: "m1", upload_url: "http://minio/put" }), {
          status: 201,
          headers: { "content-type": "application/json" },
        })
      )
      .mockResolvedValueOnce(new Response("", { status: 200 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: "m1", status: "ready" }), {
          status: 200,
          headers: { "content-type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ media_id: "v1", upload_url: "http://minio/put-v" }), {
          status: 201,
          headers: { "content-type": "application/json" },
        })
      )
      .mockResolvedValueOnce(new Response("", { status: 200 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: "v1", status: "ready" }), {
          status: 200,
          headers: { "content-type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            id: "job1",
            status: "completed",
            output_json: {
              source_language: "en",
              suggested_price_paise: 55000,
              en: { title: "Clay Pot", description: "Handmade pot", tags: ["pot"] },
              hi: { title: "मटका", description: "हाथ से बना", tags: ["मटका"] },
              ta: { title: "பானை", description: "கையால் செய்தது", tags: ["பானை"] },
              seo_meta: { meta_title: "Clay Pot", meta_description: "Pot", keywords: ["pot"] },
            },
          }),
          { status: 202, headers: { "content-type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ listing_id: "l1", edit_distance: 2 }), {
          status: 200,
          headers: { "content-type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ slug: "clay-pot-abc1" }), {
          status: 200,
          headers: { "content-type": "application/json" },
        })
      );
    vi.stubGlobal("fetch", fetchMock);
    if (!URL.createObjectURL) {
      Object.defineProperty(URL, "createObjectURL", {
        configurable: true,
        writable: true,
        value: () => "blob:mock",
      });
    } else {
      vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:mock");
    }

    const onPublished = vi.fn();
    const wizard = new KsSellerWizard(new ApiClient(), "en", onPublished);
    document.body.appendChild(wizard);

    const axeStep1 = await axe.run(wizard);
    expect(axeStep1.violations).toEqual([]);

    const fileInput = /** @type {HTMLInputElement} */ (wizard.querySelector("#ks-photo-input"));
    const sampleFile = new File([new Uint8Array([1, 2, 3])], "pot.png", { type: "image/png" });
    Object.defineProperty(fileInput, "files", { value: [sampleFile] });
    fileInput.dispatchEvent(new Event("change"));

    const nextBtn = /** @type {HTMLButtonElement} */ (
      wizard.querySelector("button.ks-btn-secondary")
    );
    nextBtn.click();

    // Step 2: test voice MediaRecorder start + stop, then story & offline draft
    class FakeRecorder {
      /** @param {unknown} _stream @param {unknown} _opts */
      constructor(_stream, _opts) {
        /** @type {((ev: { data: Blob }) => void) | null} */
        this.ondataavailable = null;
        /** @type {(() => void) | null} */
        this.onstop = null;
      }
      start() {}
      stop() {
        if (this.ondataavailable) {
          this.ondataavailable({ data: new Blob(["opus"], { type: "audio/webm" }) });
        }
        if (this.onstop) this.onstop();
      }
    }
    vi.stubGlobal("MediaRecorder", FakeRecorder);
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: vi.fn().mockResolvedValue({
          getTracks: () => [{ stop: vi.fn() }],
        }),
      },
    });
    const recBtnStart = /** @type {HTMLButtonElement} */ (
      Array.from(wizard.querySelectorAll("button")).find((b) =>
        (b.textContent || "").includes("Start Speaking")
      )
    );
    recBtnStart.click();
    await new Promise((r) => setTimeout(r, 15));
    const recBtnStop = /** @type {HTMLButtonElement} */ (
      Array.from(wizard.querySelectorAll("button")).find((b) =>
        (b.textContent || "").includes("Stop Recording")
      )
    );
    recBtnStop.click();
    await new Promise((r) => setTimeout(r, 15));

    const story = /** @type {HTMLTextAreaElement} */ (wizard.querySelector("#ks-story-hint"));
    story.value = "Handmade terracotta clay pot";
    story.dispatchEvent(new Event("input"));

    // Offline draft save branch
    installInMemoryIndexedDb();
    vi.spyOn(navigator, "onLine", "get").mockReturnValueOnce(false);
    const genBtnOffline = /** @type {HTMLButtonElement} */ (
      Array.from(wizard.querySelectorAll("button")).find((b) =>
        (b.textContent || "").includes("Create Listing")
      )
    );
    genBtnOffline.click();
    await new Promise((r) => setTimeout(r, 30));
    expect(wizard.textContent).toContain("Offline");

    // Online generation flow
    const genBtn = /** @type {HTMLButtonElement} */ (
      Array.from(wizard.querySelectorAll("button")).find((b) =>
        (b.textContent || "").includes("Create Listing")
      )
    );
    genBtn.click();
    await new Promise((r) => setTimeout(r, 40));

    const publishForm = /** @type {HTMLFormElement} */ (wizard.querySelector("form"));
    expect(publishForm).not.toBeNull();
    publishForm.dispatchEvent(new Event("submit", { cancelable: true }));
    await new Promise((r) => setTimeout(r, 30));
    expect(onPublished).toHaveBeenCalledWith("clay-pot-abc1");

    wizard.setLanguage("hi");
    expect(wizard.textContent).toContain("फ़ोटो");
  });

  it("handles KsSellerWizard error branches and localized step 3 editing", async () => {
    const wizard = new KsSellerWizard(new ApiClient(), "ta", vi.fn());
    document.body.appendChild(wizard);
    wizard.imageFile = new File([new Uint8Array([1])], "p.png", { type: "image/png" });
    wizard.imageMediaId = "m1";
    wizard.step = 2;
    wizard.render();

    // Mic denied warning branch
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: vi.fn().mockRejectedValue(new Error("Denied")) },
    });
    const recBtn = /** @type {HTMLButtonElement} */ (
      Array.from(wizard.querySelectorAll("button")).find(
        (b) => (b.textContent || "").includes("குரல்") || (b.textContent || "").includes("பேச")
      )
    );
    recBtn.click();
    await new Promise((r) => setTimeout(r, 15));
    expect(wizard.textContent).toContain("Microphone unavailable");

    // Step 3 publish error branch
    wizard.step = 3;
    wizard.generatedJob = {
      id: "j-err",
      output_json: {
        source_language: "ta",
        en: { title: "En", description: "En desc", tags: [] },
        hi: { title: "Hi", description: "Hi desc", tags: [] },
        ta: { title: "Ta", description: "Ta desc", tags: [] },
      },
    };
    wizard.render();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "Publish blocked" }), {
          status: 422,
          headers: { "content-type": "application/json" },
        })
      )
    );
    const form = /** @type {HTMLFormElement} */ (wizard.querySelector("form"));
    form.dispatchEvent(new Event("submit", { cancelable: true }));
    await new Promise((r) => setTimeout(r, 20));
    expect(wizard.textContent).toContain("Publish blocked");

    // Step 2 AI error branch (S3 PUT fails)
    wizard.step = 2;
    wizard.render();
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(
          new Response(JSON.stringify({ media_id: "m1", upload_url: "http://minio/put" }), {
            status: 201,
            headers: { "content-type": "application/json" },
          })
        )
        .mockResolvedValueOnce(new Response("Forbidden", { status: 403 }))
    );
    const genBtnErr = /** @type {HTMLButtonElement} */ (
      Array.from(wizard.querySelectorAll("button")).find((b) =>
        (b.textContent || "").includes("AI")
      )
    );
    genBtnErr.click();
    await new Promise((r) => setTimeout(r, 20));
    expect(wizard.textContent).toContain("AI generation failed");

    // Missing imageFile guard on step 2
    wizard.imageFile = null;
    genBtnErr.click();
    await new Promise((r) => setTimeout(r, 5));

    // Step 3 generic non-ApiError branch
    wizard.step = 3;
    wizard.render();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("Network down")));
    const form2 = /** @type {HTMLFormElement} */ (wizard.querySelector("form"));
    form2.dispatchEvent(new Event("submit", { cancelable: true }));
    await new Promise((r) => setTimeout(r, 20));
    expect(wizard.textContent).toContain("Network down");
  });

  it("mounts authenticated shell routes, language switcher, and analytics chart", async () => {
    const fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(
        new Response(
          JSON.stringify([
            {
              slug: "clay-pot-1",
              title_en: "Clay Pot",
              price_paise: 45000,
              stock_qty: 5,
              status: "published",
            },
          ]),
          { status: 200, headers: { "content-type": "application/json" } }
        )
      )
    );
    vi.stubGlobal("fetch", fetchMock);

    const root = document.createElement("div");
    document.body.appendChild(root);
    appStore.setState({ user: { id: "s1", role: "seller", full_name: "Lakshmi" } });
    mountApp(root);
    await new Promise((r) => setTimeout(r, 20));
    expect(root.querySelector("header")).not.toBeNull();

    // Navigate to My Crafts & Analytics routes
    const buttons = /** @type {HTMLButtonElement[]} */ (
      Array.from(root.querySelectorAll("nav button"))
    );
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        unobserve() {}
        disconnect() {}
      }
    );
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockImplementation(
      /** @this {HTMLCanvasElement} */
      function () {
        return /** @type {CanvasRenderingContext2D} */ (
          /** @type {unknown} */ ({
            canvas: this,
            clearRect: vi.fn(),
            save: vi.fn(),
            restore: vi.fn(),
            scale: vi.fn(),
            translate: vi.fn(),
            beginPath: vi.fn(),
            closePath: vi.fn(),
            moveTo: vi.fn(),
            lineTo: vi.fn(),
            stroke: vi.fn(),
            fill: vi.fn(),
            fillRect: vi.fn(),
            strokeRect: vi.fn(),
            fillText: vi.fn(),
            measureText: () => ({ width: 20 }),
            setTransform: vi.fn(),
            resetTransform: vi.fn(),
          })
        );
      }
    );
    buttons[1].click();
    await new Promise((r) => setTimeout(r, 20));
    expect(root.textContent).toContain("Clay Pot");

    buttons[2].click();
    await new Promise((r) => setTimeout(r, 20));
    expect(root.querySelector("ks-analytics-chart")).not.toBeNull();

    // Language switch
    const select = /** @type {HTMLSelectElement} */ (root.querySelector("nav select"));
    select.value = "ta";
    select.dispatchEvent(new Event("change"));
    await new Promise((r) => setTimeout(r, 20));
    expect(appStore.getState().lang).toBe("ta");

    // Standalone chart with cleanup + logout
    const chart = new KsAnalyticsChart("en", [
      { title_en: "Pot", stock_qty: 3, price_paise: 10000 },
    ]);
    root.appendChild(chart);
    chart.render();
    chart.remove();

    const logoutBtn = /** @type {HTMLButtonElement | undefined} */ (
      Array.from(root.querySelectorAll("nav button")).find(
        (b) =>
          (b.textContent || "").includes("Sign Out") || (b.textContent || "").includes("வெளியேறு")
      )
    );
    if (logoutBtn) {
      logoutBtn.click();
      await new Promise((r) => setTimeout(r, 20));
    }
  });

  it("renders KsBuyerCart and completes checkout", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(
          new Response(
            JSON.stringify({
              items: [
                {
                  listing_id: "l1",
                  title_en: "Clay Lamp",
                  quantity: 1,
                  line_total_paise: 45000,
                },
              ],
              total_paise: 45000,
            }),
            { status: 200, headers: { "content-type": "application/json" } }
          )
        )
        .mockResolvedValueOnce(
          new Response(JSON.stringify({ order_number: "KS-20261211-ABC123" }), {
            status: 201,
            headers: { "content-type": "application/json" },
          })
        )
    );
    const cart = new KsBuyerCart(new ApiClient(), "en");
    document.body.appendChild(cart);
    await new Promise((r) => setTimeout(r, 20));
    expect(cart.textContent).toContain("Clay Lamp");

    /** @type {HTMLInputElement} */ (cart.querySelector("#ks-ship-name")).value = "Priya";
    /** @type {HTMLInputElement} */ (cart.querySelector("#ks-ship-phone")).value = "+919800011122";
    /** @type {HTMLInputElement} */ (cart.querySelector("#ks-ship-addr")).value = "Chennai";
    /** @type {HTMLInputElement} */ (cart.querySelector("#ks-ship-pin")).value = "600001";
    /** @type {HTMLFormElement} */ (cart.querySelector("form")).dispatchEvent(
      new Event("submit", { cancelable: true })
    );
    await new Promise((r) => setTimeout(r, 20));
    expect(cart.textContent).toContain("KS-20261211-ABC123");

    // Checkout failure + cart refresh failure branches
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValueOnce(new Response("Unavailable", { status: 503 }))
    );
    await cart.refresh();
    expect(cart.textContent).toContain("empty");

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Invalid PIN" }), {
          status: 422,
          headers: { "content-type": "application/json" },
        })
      )
    );
    /** @type {HTMLFormElement} */ (cart.querySelector("form")).dispatchEvent(
      new Event("submit", { cancelable: true })
    );
    await new Promise((r) => setTimeout(r, 20));
    expect(cart.textContent).toContain("Invalid PIN");
  });

  it("handles offline-queue sync branches, analytics canvas ctx, and main cart route", async () => {
    installInMemoryIndexedDb();
    Object.defineProperty(navigator, "serviceWorker", {
      configurable: true,
      value: {
        ready: Promise.resolve({ sync: { register: vi.fn().mockResolvedValue(undefined) } }),
      },
    });
    const { enqueueOfflineDraft, listOfflineDrafts, removeOfflineDraft } =
      await import("../src/js/pwa/offline-queue.js");
    await enqueueOfflineDraft({
      id: "draft-sync-1",
      language: "hi",
      transcriptHint: "मिट्टी का दीपक",
      imageBlob: null,
      voiceBlob: null,
      createdAt: new Date().toISOString(),
    });
    expect(await listOfflineDrafts()).toHaveLength(1);
    await removeOfflineDraft("draft-sync-1");
    expect(await listOfflineDrafts()).toHaveLength(0);

    // Background sync registration error fallback branch
    Object.defineProperty(navigator, "serviceWorker", {
      configurable: true,
      value: {
        get ready() {
          return Promise.reject(new Error("SW unavailable"));
        },
      },
    });
    await enqueueOfflineDraft({
      id: "draft-sync-2",
      language: "ta",
      transcriptHint: "கைவினை",
      imageBlob: null,
      voiceBlob: null,
      createdAt: new Date().toISOString(),
    });

    // Cover OTP request & verify failure branches in KsAuthPanel
    const authPanel = new KsAuthPanel(new ApiClient(), "en", vi.fn());
    document.body.appendChild(authPanel);
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("network down")));
    const sendOtp = /** @type {HTMLButtonElement} */ (
      Array.from(authPanel.querySelectorAll("button")).find((b) =>
        (b.textContent || "").includes("Send OTP")
      )
    );
    sendOtp.click();
    await new Promise((r) => setTimeout(r, 20));
    expect(authPanel.textContent).toContain("network down");

    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "OTP expired" }), {
          status: 400,
          headers: { "content-type": "application/json" },
        })
      )
    );
    const otpForm = /** @type {HTMLFormElement} */ (authPanel.querySelector("form"));
    otpForm.dispatchEvent(new Event("submit", { cancelable: true }));
    await new Promise((r) => setTimeout(r, 20));
    expect(authPanel.textContent).toContain("OTP expired");

    // Cover cart route & analytics Chart.js construction when 2d context is stubbed
    const fakeCtx = /** @type {CanvasRenderingContext2D} */ (
      /** @type {unknown} */ ({
        canvas: { width: 300, height: 150, style: {} },
        save: vi.fn(),
        restore: vi.fn(),
        scale: vi.fn(),
        clearRect: vi.fn(),
        fillRect: vi.fn(),
        beginPath: vi.fn(),
        moveTo: vi.fn(),
        lineTo: vi.fn(),
        stroke: vi.fn(),
        fill: vi.fn(),
        closePath: vi.fn(),
        measureText: () => ({ width: 20 }),
        fillText: vi.fn(),
        setTransform: vi.fn(),
      })
    );
    const getCtxSpy = vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(fakeCtx);
    const chartWithCtx = new KsAnalyticsChart("en", [
      { title_en: "", stock_qty: 5, price_paise: 25000 },
    ]);
    document.body.appendChild(chartWithCtx);
    chartWithCtx.remove();
    getCtxSpy.mockRestore();

    // Cart route navigation in mountApp
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ items: [], total_paise: 0 }), {
          status: 200,
          headers: { "content-type": "application/json" },
        })
      )
    );
    window.history.replaceState({}, "", "/app/cart");
    const root = document.createElement("div");
    document.body.appendChild(root);
    appStore.setState({ user: { id: "b1", role: "buyer", full_name: "Priya" } });
    mountApp(root);
    await new Promise((r) => setTimeout(r, 20));
    expect(root.textContent).toContain("Place Order");

    // Step-2 mic rejection & empty-payload Tamil fallback + publish failure in KsSellerWizard
    const taWiz = new KsSellerWizard(new ApiClient(), "ta", vi.fn());
    document.body.appendChild(taWiz);
    taWiz.step = 2;
    taWiz.imageFile = new File([new Uint8Array([1])], "x.jpg", { type: "" });
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: vi.fn().mockRejectedValue(new Error("mic denied")) },
    });
    taWiz.render();
    const taMic = /** @type {HTMLButtonElement} */ (
      Array.from(taWiz.querySelectorAll("button")).find((b) => (b.textContent || "").includes("🎤"))
    );
    taMic.click();
    await new Promise((r) => setTimeout(r, 15));
    expect(taWiz.textContent).toContain("Microphone unavailable");

    taWiz.step = 3;
    taWiz.generatedJob = { id: "j-ta", output_json: {} };
    taWiz.render();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("publish network error")));
    /** @type {HTMLFormElement} */ (taWiz.querySelector("form")).dispatchEvent(
      new Event("submit", { cancelable: true })
    );
    await new Promise((r) => setTimeout(r, 15));
    expect(taWiz.textContent).toContain("publish network error");
  });
});
