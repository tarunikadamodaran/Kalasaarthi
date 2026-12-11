/**
 * Lightweight History-API SPA router for /app routes.
 */
export class HistoryRouter {
  /**
   * @param {(path: string) => void} onRoute
   */
  constructor(onRoute) {
    /** @type {(path: string) => void} */
    this._onRoute = onRoute;
    this._handlePopState = () => {
      this._onRoute(window.location.pathname);
    };
  }

  /**
   * Start listening for popstate events and emit initial route.
   */
  start() {
    window.addEventListener("popstate", this._handlePopState);
    this._onRoute(window.location.pathname);
  }

  /**
   * Navigate programmatically using History.pushState.
   * @param {string} path
   */
  navigate(path) {
    if (window.location.pathname !== path) {
      window.history.pushState({}, "", path);
    }
    this._onRoute(path);
  }

  /**
   * Clean up event listeners.
   */
  destroy() {
    window.removeEventListener("popstate", this._handlePopState);
  }
}
