import { ApiError } from "../api/client.js";
import { formatINR, t } from "../i18n/i18n.js";
import { el } from "./dom.js";

/** @typedef {import("../i18n/i18n.js").SupportedLang} SupportedLang */

/**
 * Buyer shopping cart and checkout Web Component with Indian PIN code validation.
 */
export class KsBuyerCart extends HTMLElement {
  /**
   * @param {import("../api/client.js").ApiClient} api
   * @param {SupportedLang} lang
   */
  constructor(api, lang) {
    super();
    this.api = api;
    this.lang = lang;
    /** @type {{ items: Array<{ listing_id: string, title_en: string, quantity: number, line_total_paise: number }>, total_paise: number }} */
    this.cart = { items: [], total_paise: 0 };
  }

  connectedCallback() {
    void this.refresh();
  }

  async refresh() {
    try {
      this.cart =
        /** @type {{ items: Array<{ listing_id: string, title_en: string, quantity: number, line_total_paise: number }>, total_paise: number }} */ (
          await this.api.request("/api/v1/cart")
        );
    } catch {
      this.cart = { items: [], total_paise: 0 };
    }
    this.render();
  }

  render() {
    const statusBox = el("p", {
      className: "ks-status ks-sr-only",
      attrs: { role: "status", "aria-live": "polite" },
    });
    const list = el("ul", {});
    for (const item of this.cart.items) {
      list.appendChild(
        el("li", {
          text: `${item.title_en} × ${item.quantity} — ${formatINR(item.line_total_paise, this.lang)}`,
        })
      );
    }

    const nameInput = /** @type {HTMLInputElement} */ (
      el("input", { className: "ks-input", attrs: { id: "ks-ship-name", required: "true" } })
    );
    const phoneInput = /** @type {HTMLInputElement} */ (
      el("input", { className: "ks-input", attrs: { id: "ks-ship-phone", required: "true" } })
    );
    const addrInput = /** @type {HTMLInputElement} */ (
      el("input", { className: "ks-input", attrs: { id: "ks-ship-addr", required: "true" } })
    );
    const pinInput = /** @type {HTMLInputElement} */ (
      el("input", {
        className: "ks-input",
        attrs: { id: "ks-ship-pin", pattern: "^[1-9][0-9]{5}$", required: "true" },
      })
    );

    const form = el(
      "form",
      {},
      el("label", { text: "Recipient Name", attrs: { for: "ks-ship-name" } }),
      nameInput,
      el("label", { text: "Phone", attrs: { for: "ks-ship-phone" } }),
      phoneInput,
      el("label", { text: "Address", attrs: { for: "ks-ship-addr" } }),
      addrInput,
      el("label", { text: "Indian PIN Code (6 digits)", attrs: { for: "ks-ship-pin" } }),
      pinInput,
      el("button", {
        className: "ks-btn ks-btn-primary ks-btn-large",
        text: `${t(this.lang, "cart.checkout")} (${formatINR(this.cart.total_paise, this.lang)})`,
        attrs: { type: "submit" },
      })
    );
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const order = /** @type {{ order_number: string }} */ (
          await this.api.request("/api/v1/orders/checkout", {
            method: "POST",
            body: JSON.stringify({
              shipping_name: nameInput.value,
              shipping_phone: phoneInput.value,
              shipping_address: addrInput.value,
              shipping_pincode: pinInput.value,
              idempotency_key: crypto.randomUUID(),
            }),
          })
        );
        statusBox.className = "ks-status";
        statusBox.dataset.tone = "ok";
        statusBox.textContent = `Order ${order.order_number} placed.`;
        this.cart = { items: [], total_paise: 0 };
      } catch (err) {
        statusBox.className = "ks-status";
        statusBox.dataset.tone = "error";
        statusBox.textContent = err instanceof ApiError ? err.message : "Checkout failed";
      }
    });

    const card = el(
      "section",
      { className: "ks-card" },
      el("h2", { text: t(this.lang, "cart.title") }),
      statusBox,
      this.cart.items.length === 0 ? el("p", { text: t(this.lang, "cart.empty") }) : list,
      form
    );
    this.replaceChildren(card);
  }
}

if (!customElements.get("ks-buyer-cart")) {
  customElements.define("ks-buyer-cart", KsBuyerCart);
}
