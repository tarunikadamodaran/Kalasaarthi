import "../css/app.css";
import { ApiClient } from "./api/client.js";
import { el } from "./components/dom.js";
import { KsAnalyticsChart } from "./components/ks-analytics-chart.js";
import { KsAuthPanel } from "./components/ks-auth-panel.js";
import { KsBuyerCart } from "./components/ks-buyer-cart.js";
import { KsSellerWizard } from "./components/ks-seller-wizard.js";
import { formatINR, t } from "./i18n/i18n.js";
import { HistoryRouter } from "./router/router.js";
import { Store } from "./state/store.js";

/** @typedef {import("./i18n/i18n.js").SupportedLang} SupportedLang */

/**
 * @typedef {object} AppState
 * @property {boolean} ready
 * @property {SupportedLang} lang
 * @property {{ id: string, role: string, full_name: string } | null} user
 * @property {string} route
 */

/** @type {Store<AppState>} */
export const appStore = new Store(
  /** @type {AppState} */ ({
    ready: false,
    lang: "en",
    user: null,
    route: "/app",
  })
);

export const apiClient = new ApiClient({
  onUnauthorized: () => {
    appStore.setState({ user: null });
  },
});

/**
 * Render the active route inside the given root element without unsafe HTML.
 * @param {HTMLElement | null} root
 */
export function mountApp(root) {
  if (!root) {
    return;
  }

  const router = new HistoryRouter((path) => {
    appStore.setState({ route: path });
  });

  const render = async () => {
    const state = appStore.getState();
    const lang = state.lang;

    const langSelect = /** @type {HTMLSelectElement} */ (
      el(
        "select",
        { className: "ks-select", attrs: { "aria-label": "Language" } },
        el("option", { text: "English", attrs: { value: "en" } }),
        el("option", { text: "हिन्दी", attrs: { value: "hi" } }),
        el("option", { text: "தமிழ்", attrs: { value: "ta" } })
      )
    );
    langSelect.value = lang;
    langSelect.addEventListener("change", () => {
      appStore.setState({ lang: /** @type {SupportedLang} */ (langSelect.value) });
    });

    const navItems = [
      el("a", {
        className: "ks-btn ks-btn-secondary",
        text: t(lang, "nav.marketplace"),
        attrs: { href: `/?lang=${lang}` },
      }),
      el("button", {
        className: "ks-btn ks-btn-primary",
        text: t(lang, "nav.newListing"),
        attrs: { type: "button" },
      }),
      el("button", {
        className: "ks-btn ks-btn-secondary",
        text: t(lang, "nav.myListings"),
        attrs: { type: "button" },
      }),
      el("button", {
        className: "ks-btn ks-btn-secondary",
        text: t(lang, "nav.analytics"),
        attrs: { type: "button" },
      }),
      el("button", {
        className: "ks-btn ks-btn-secondary",
        text: t(lang, "nav.cart"),
        attrs: { type: "button" },
      }),
      langSelect,
    ];
    navItems[1].addEventListener("click", () => router.navigate("/app/seller/new"));
    navItems[2].addEventListener("click", () => router.navigate("/app/seller/listings"));
    navItems[3].addEventListener("click", () => router.navigate("/app/seller/analytics"));
    navItems[4].addEventListener("click", () => router.navigate("/app/cart"));

    if (state.user) {
      const logoutBtn = el("button", {
        className: "ks-btn ks-btn-secondary",
        text: t(lang, "nav.logout"),
        attrs: { type: "button" },
      });
      logoutBtn.addEventListener("click", async () => {
        await apiClient.request("/api/v1/auth/logout", { method: "POST" });
        appStore.setState({ user: null });
      });
      navItems.push(logoutBtn);
    }

    const header = el(
      "header",
      { className: "ks-header" },
      el(
        "div",
        { className: "ks-header-inner" },
        el("h1", { text: t(lang, "app.title") }),
        el(
          "nav",
          { className: "ks-nav", attrs: { "aria-label": "Studio navigation" } },
          ...navItems
        )
      )
    );

    const main = el("main", { className: "ks-shell", attrs: { id: "main-content" } });
    if (!state.user) {
      main.appendChild(
        new KsAuthPanel(apiClient, lang, (user) => {
          appStore.setState({
            user: /** @type {{ id: string, role: string, full_name: string }} */ (user),
          });
        })
      );
    } else if (state.route.endsWith("/cart")) {
      main.appendChild(new KsBuyerCart(apiClient, lang));
    } else if (state.route.endsWith("/analytics")) {
      const listings =
        /** @type {Array<{ title_en: string, stock_qty: number, price_paise: number }>} */ (
          await apiClient.request("/api/v1/listings/mine").catch(() => [])
        );
      main.appendChild(new KsAnalyticsChart(lang, listings));
    } else if (state.route.endsWith("/listings")) {
      const listings =
        /** @type {Array<{ slug: string, title_en: string, price_paise: number, stock_qty: number, status: string }>} */ (
          await apiClient.request("/api/v1/listings/mine").catch(() => [])
        );
      const grid = el("section", { className: "ks-grid" });
      for (const item of listings) {
        grid.appendChild(
          el(
            "article",
            { className: "ks-card" },
            el("h2", { text: item.title_en || item.slug }),
            el("p", { text: `${formatINR(item.price_paise, lang)} • ${item.status}` }),
            el("a", {
              className: "ks-btn ks-btn-secondary",
              text: "View",
              attrs: { href: `/products/${item.slug}?lang=${lang}` },
            })
          )
        );
      }
      main.appendChild(grid);
    } else {
      main.appendChild(
        new KsSellerWizard(apiClient, lang, (slug) => {
          window.location.assign(`/products/${slug}?lang=${lang}`);
        })
      );
    }

    root.replaceChildren(header, main);
  };

  appStore.subscribe(() => {
    void render();
  });
  appStore.setState({ ready: true });
  router.start();
}

if (typeof document !== "undefined") {
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/app/sw.js").catch(() => {});
    });
  }
  const root = document.getElementById("app");
  if (root) {
    apiClient
      .request("/api/v1/auth/me")
      .then((user) => {
        appStore.setState({
          user: /** @type {{ id: string, role: string, full_name: string }} */ (user),
        });
      })
      .catch(() => {})
      .finally(() => {
        mountApp(root);
      });
  }
}
