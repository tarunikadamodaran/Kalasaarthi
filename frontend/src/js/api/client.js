/**
 * Normalized API error taxonomy.
 */
export class ApiError extends Error {
  /**
   * @param {object} params
   * @param {number} params.status
   * @param {string} params.code
   * @param {string} params.message
   * @param {unknown} [params.details]
   */
  constructor({ status, code, message, details = null }) {
    super(message);
    this.name = "ApiError";
    /** @type {number} */
    this.status = status;
    /** @type {string} */
    this.code = code;
    /** @type {unknown} */
    this.details = details;
  }
}

/**
 * Read a cookie value by name.
 * @param {string} name
 * @returns {string | null}
 */
export function readCookie(name) {
  const prefix = `${name}=`;
  const parts = document.cookie.split(";");
  for (const raw of parts) {
    const trimmed = raw.trim();
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length));
    }
  }
  return null;
}

/**
 * Fetch wrapper with AbortController timeouts, CSRF header injection,
 * and single-flight 401 refresh-and-retry queue.
 */
export class ApiClient {
  /**
   * @param {object} [options]
   * @param {string} [options.baseUrl]
   * @param {number} [options.timeoutMs]
   * @param {() => void} [options.onUnauthorized]
   */
  constructor({ baseUrl = "", timeoutMs = 15000, onUnauthorized = () => {} } = {}) {
    /** @type {string} */
    this.baseUrl = baseUrl;
    /** @type {number} */
    this.timeoutMs = timeoutMs;
    /** @type {() => void} */
    this.onUnauthorized = onUnauthorized;
    /** @type {Promise<boolean> | null} */
    this._refreshPromise = null;
  }

  /**
   * Execute an HTTP request with automatic timeout and single-flight 401 refresh.
   * @template T
   * @param {string} path
   * @param {RequestInit & { timeoutMs?: number, retryOn401?: boolean }} [options]
   * @returns {Promise<T>}
   */
  async request(path, options = {}) {
    const { timeoutMs = this.timeoutMs, retryOn401 = true, ...init } = options;
    const method = (init.method || "GET").toUpperCase();
    const headers = new Headers(init.headers || {});

    if (!headers.has("Accept")) {
      headers.set("Accept", "application/json");
    }
    if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
      const csrf = readCookie("ks_csrf");
      if (csrf) {
        headers.set("X-CSRF-Token", csrf);
      }
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);

    let response;
    try {
      response = await fetch(`${this.baseUrl}${path}`, {
        ...init,
        method,
        headers,
        credentials: "include",
        signal: controller.signal,
      });
    } catch (err) {
      clearTimeout(timer);
      if (err instanceof Error && err.name === "AbortError") {
        throw new ApiError({
          status: 408,
          code: "REQUEST_TIMEOUT",
          message: "Request timed out",
        });
      }
      throw new ApiError({
        status: 0,
        code: "NETWORK_ERROR",
        message: err instanceof Error ? err.message : "Network request failed",
      });
    }
    clearTimeout(timer);

    if (response.status === 401 && retryOn401 && !path.endsWith("/auth/refresh")) {
      const refreshed = await this._refreshSession();
      if (refreshed) {
        return this.request(path, { ...options, retryOn401: false });
      }
      this.onUnauthorized();
    }

    const contentType = response.headers.get("content-type") || "";
    const isJson = contentType.includes("application/json");
    const payload = isJson ? await response.json() : await response.text();

    if (!response.ok) {
      const obj = typeof payload === "object" && payload !== null ? payload : {};
      const detail = "detail" in obj ? obj.detail : undefined;
      const code =
        "code" in obj && typeof obj.code === "string" ? obj.code : `HTTP_${response.status}`;
      const message =
        typeof detail === "string"
          ? detail
          : "message" in obj && typeof obj.message === "string"
            ? obj.message
            : `Request failed with status ${response.status}`;
      throw new ApiError({
        status: response.status,
        code,
        message,
        details: payload,
      });
    }

    return /** @type {T} */ (payload);
  }

  /**
   * Deduplicate concurrent token refresh calls into one in-flight request.
   * @returns {Promise<boolean>}
   */
  async _refreshSession() {
    if (!this._refreshPromise) {
      this._refreshPromise = (async () => {
        try {
          await this.request("/api/v1/auth/refresh", {
            method: "POST",
            retryOn401: false,
          });
          return true;
        } catch {
          return false;
        } finally {
          this._refreshPromise = null;
        }
      })();
    }
    return this._refreshPromise;
  }
}
