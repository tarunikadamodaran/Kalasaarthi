import { ApiClient } from "./api/client.js";
import { Store } from "./state/store.js";

/** @type {Store<{ ready: boolean }>} */
export const appStore = new Store(/** @type {{ ready: boolean }} */ ({ ready: false }));
export const apiClient = new ApiClient();

/**
 * Mount the foundational application shell safely without unsafe HTML injection.
 * @param {HTMLElement | null} root
 */
export function mountApp(root) {
  if (!root) {
    return;
  }
  const heading = document.createElement("h1");
  heading.textContent = "KalaSaarthi";
  root.replaceChildren(heading);
  appStore.setState({ ready: true });
}

if (typeof document !== "undefined") {
  const root = document.getElementById("app");
  if (root) {
    mountApp(root);
  }
}
