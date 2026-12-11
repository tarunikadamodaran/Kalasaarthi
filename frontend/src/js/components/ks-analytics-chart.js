import { BarController, BarElement, CategoryScale, Chart, LinearScale, Tooltip } from "chart.js";
import { t } from "../i18n/i18n.js";
import { el } from "./dom.js";

Chart.register(BarController, BarElement, CategoryScale, LinearScale, Tooltip);

/** @typedef {import("../i18n/i18n.js").SupportedLang} SupportedLang */

/**
 * Tree-shaken Chart.js seller listing stock/price visualization.
 */
export class KsAnalyticsChart extends HTMLElement {
  /**
   * @param {SupportedLang} lang
   * @param {Array<{ title_en: string, stock_qty: number, price_paise: number }>} listings
   */
  constructor(lang, listings) {
    super();
    this.lang = lang;
    this.listings = listings;
    /** @type {Chart | null} */
    this._chart = null;
  }

  connectedCallback() {
    this.render();
  }

  disconnectedCallback() {
    if (this._chart) {
      this._chart.destroy();
      this._chart = null;
    }
  }

  render() {
    if (this._chart) {
      this._chart.destroy();
      this._chart = null;
    }

    const canvas = /** @type {HTMLCanvasElement} */ (
      el("canvas", { attrs: { "aria-label": t(this.lang, "analytics.title"), role: "img" } })
    );
    const card = el(
      "section",
      { className: "ks-card" },
      el("h2", { text: t(this.lang, "analytics.title") }),
      el("p", { text: t(this.lang, "analytics.totalListings", { count: this.listings.length }) }),
      canvas
    );
    this.replaceChildren(card);

    const ctx = canvas.getContext("2d");
    if (ctx && this.listings.length > 0) {
      this._chart = new Chart(ctx, {
        type: "bar",
        data: {
          labels: this.listings.map((item) => (item.title_en || "Craft").slice(0, 18)),
          datasets: [
            {
              label: "Stock",
              data: this.listings.map((item) => item.stock_qty),
              backgroundColor: "#9a3412",
            },
          ],
        },
        options: {
          responsive: true,
          plugins: {
            tooltip: { enabled: true },
          },
        },
      });
    }
  }
}

if (!customElements.get("ks-analytics-chart")) {
  customElements.define("ks-analytics-chart", KsAnalyticsChart);
}
