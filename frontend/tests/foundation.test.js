import { describe, expect, it, vi, beforeEach } from "vitest";
import { ApiClient, ApiError, readCookie } from "../src/js/api/client.js";
import { Store } from "../src/js/state/store.js";
import { mountApp, appStore } from "../src/js/main.js";

describe("Store", () => {
  it("notifies subscribers on state updates and supports unsubscribe", () => {
    const store = new Store({ count: 0 });
    /** @type {number[]} */
    const events = [];
    const unsub = store.subscribe((state) => events.push(state.count));

    store.setState({ count: 1 });
    store.setState((prev) => ({ count: prev.count + 2 }));
    unsub();
    store.setState({ count: 10 });

    expect(events).toEqual([1, 3]);
    expect(store.getState().count).toBe(10);
  });
});

describe("ApiClient", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    document.cookie = "ks_csrf=csrf-token-123";
  });

  it("reads cookies accurately", () => {
    expect(readCookie("ks_csrf")).toBe("csrf-token-123");
    expect(readCookie("missing")).toBeNull();
  });

  it("injects CSRF header on POST and handles single-flight 401 refresh", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "Expired" }), {
          status: 401,
          headers: { "content-type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { "content-type": "application/json" },
        })
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ saved: true }), {
          status: 200,
          headers: { "content-type": "application/json" },
        })
      );
    vi.stubGlobal("fetch", fetchMock);

    const client = new ApiClient();
    const res = await client.request("/api/v1/listings", {
      method: "POST",
      body: JSON.stringify({ title: "Pot" }),
    });

    expect(res).toEqual({ saved: true });
    expect(fetchMock).toHaveBeenCalledTimes(3);
    const firstHeaders = fetchMock.mock.calls[0][1].headers;
    expect(firstHeaders.get("X-CSRF-Token")).toBe("csrf-token-123");
  });

  it("calls onUnauthorized when refresh fails", async () => {
    const onUnauthorized = vi.fn();
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(() =>
        Promise.resolve(
          new Response(JSON.stringify({ message: "Unauthorized" }), {
            status: 401,
            headers: { "content-type": "application/json" },
          })
        )
      )
    );
    const client = new ApiClient({ onUnauthorized });
    await expect(client.request("/api/v1/protected")).rejects.toMatchObject({
      status: 401,
      message: "Unauthorized",
    });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it("maps AbortError to REQUEST_TIMEOUT and generic errors to NETWORK_ERROR", async () => {
    const abortErr = new Error("Aborted");
    abortErr.name = "AbortError";
    vi.stubGlobal("fetch", vi.fn().mockRejectedValueOnce(abortErr));
    const client = new ApiClient();
    await expect(client.request("/api/v1/slow")).rejects.toMatchObject({
      status: 408,
      code: "REQUEST_TIMEOUT",
    });

    vi.stubGlobal("fetch", vi.fn().mockRejectedValueOnce(new Error("Offline")));
    await expect(client.request("/api/v1/offline")).rejects.toMatchObject({
      status: 0,
      code: "NETWORK_ERROR",
      message: "Offline",
    });
  });

  it("throws normalized ApiError on non-ok text and json responses", async () => {
    vi.stubGlobal(
      "fetch",
      vi
        .fn()
        .mockResolvedValueOnce(
          new Response(JSON.stringify({ code: "BAD_INPUT", detail: "Invalid price" }), {
            status: 422,
            headers: { "content-type": "application/json" },
          })
        )
        .mockResolvedValueOnce(new Response("Bad Gateway", { status: 502 }))
    );
    const client = new ApiClient();
    await expect(client.request("/api/v1/test")).rejects.toBeInstanceOf(ApiError);
    await expect(client.request("/api/v1/gateway")).rejects.toMatchObject({
      status: 502,
      code: "HTTP_502",
    });
  });

  it("mounts app safely using textContent", () => {
    const el = document.createElement("div");
    mountApp(el);
    expect(el.textContent).toContain("KalaSaarthi");
    expect(appStore.getState().ready).toBe(true);
    mountApp(null);
  });
});
