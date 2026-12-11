import { ApiError } from "../api/client.js";
import { t } from "../i18n/i18n.js";
import { el } from "./dom.js";

/** @typedef {import("../i18n/i18n.js").SupportedLang} SupportedLang */

/**
 * Dual authentication panel: Artisan Phone OTP + Buyer Email/Password.
 */
export class KsAuthPanel extends HTMLElement {
  /**
   * @param {import("../api/client.js").ApiClient} api
   * @param {SupportedLang} lang
   * @param {(user: unknown) => void} onAuthenticated
   */
  constructor(api, lang, onAuthenticated) {
    super();
    this.api = api;
    this.lang = lang;
    this.onAuthenticated = onAuthenticated;
    this.otpSent = false;
  }

  connectedCallback() {
    this.render();
  }

  /**
   * @param {SupportedLang} lang
   */
  setLanguage(lang) {
    this.lang = lang;
    this.render();
  }

  render() {
    const statusBox = el("p", {
      className: "ks-status ks-sr-only",
      attrs: { role: "status", "aria-live": "polite" },
    });

    /** @param {string} msg @param {"ok" | "error"} tone */
    const setStatus = (msg, tone) => {
      statusBox.className = "ks-status";
      statusBox.dataset.tone = tone;
      statusBox.textContent = msg;
    };

    const phoneInput = /** @type {HTMLInputElement} */ (
      el("input", {
        className: "ks-input",
        attrs: { id: "ks-otp-phone", type: "tel", placeholder: "+919876543210", required: "true" },
      })
    );
    const otpInput = /** @type {HTMLInputElement} */ (
      el("input", {
        className: "ks-input",
        attrs: {
          id: "ks-otp-code",
          type: "text",
          inputmode: "numeric",
          maxlength: "6",
          placeholder: "123456",
        },
      })
    );
    const nameInput = /** @type {HTMLInputElement} */ (
      el("input", {
        className: "ks-input",
        attrs: { id: "ks-otp-name", type: "text", placeholder: "Lakshmi Devi" },
      })
    );

    const otpSection = el("div", { className: "ks-card" });
    const sendOtpBtn = el("button", {
      className: "ks-btn ks-btn-primary ks-btn-large",
      text: t(this.lang, "auth.sendOtp"),
      attrs: { type: "button" },
    });
    const verifyOtpBtn = el("button", {
      className: "ks-btn ks-btn-primary ks-btn-large",
      text: t(this.lang, "auth.verifyOtp"),
      attrs: { type: "submit" },
    });
    const verifyFields = el(
      "div",
      { attrs: { hidden: this.otpSent ? "" : "true" } },
      el("label", { text: t(this.lang, "auth.otpLabel"), attrs: { for: "ks-otp-code" } }),
      otpInput,
      el("label", { text: "Name (optional)", attrs: { for: "ks-otp-name" } }),
      nameInput,
      verifyOtpBtn
    );
    if (!this.otpSent) {
      verifyFields.hidden = true;
    }

    sendOtpBtn.addEventListener("click", async () => {
      try {
        await this.api.request("/api/v1/auth/otp/request", {
          method: "POST",
          body: JSON.stringify({ phone: phoneInput.value, preferred_language: this.lang }),
        });
        this.otpSent = true;
        verifyFields.hidden = false;
        setStatus("OTP sent to your phone.", "ok");
      } catch (err) {
        setStatus(err instanceof ApiError ? err.message : "Failed to send OTP", "error");
      }
    });

    const otpForm = el(
      "form",
      {},
      el("h2", { text: t(this.lang, "auth.sellerOtpTitle") }),
      el("label", { text: t(this.lang, "auth.phoneLabel"), attrs: { for: "ks-otp-phone" } }),
      phoneInput,
      sendOtpBtn,
      verifyFields
    );
    otpForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = /** @type {{ user: unknown }} */ (
          await this.api.request("/api/v1/auth/otp/verify", {
            method: "POST",
            body: JSON.stringify({
              phone: phoneInput.value,
              code: otpInput.value,
              full_name: nameInput.value || null,
              preferred_language: this.lang,
            }),
          })
        );
        this.onAuthenticated(res.user);
      } catch (err) {
        setStatus(err instanceof ApiError ? err.message : "OTP verification failed", "error");
      }
    });
    otpSection.appendChild(otpForm);

    // Buyer login form
    const emailInput = /** @type {HTMLInputElement} */ (
      el("input", {
        className: "ks-input",
        attrs: { id: "ks-login-email", type: "email", required: "true" },
      })
    );
    const passInput = /** @type {HTMLInputElement} */ (
      el("input", {
        className: "ks-input",
        attrs: { id: "ks-login-pass", type: "password", required: "true" },
      })
    );
    const buyerForm = el(
      "form",
      { className: "ks-card" },
      el("h2", { text: t(this.lang, "auth.buyerTitle") }),
      el("label", { text: t(this.lang, "auth.emailLabel"), attrs: { for: "ks-login-email" } }),
      emailInput,
      el("label", { text: t(this.lang, "auth.passwordLabel"), attrs: { for: "ks-login-pass" } }),
      passInput,
      el("button", {
        className: "ks-btn ks-btn-secondary",
        text: t(this.lang, "auth.signIn"),
        attrs: { type: "submit" },
      })
    );
    buyerForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = /** @type {{ user: unknown }} */ (
          await this.api.request("/api/v1/auth/login", {
            method: "POST",
            body: JSON.stringify({ email: emailInput.value, password: passInput.value }),
          })
        );
        this.onAuthenticated(res.user);
      } catch (err) {
        setStatus(err instanceof ApiError ? err.message : "Sign in failed", "error");
      }
    });

    const grid = el("div", { className: "ks-grid" }, otpSection, buyerForm);
    this.replaceChildren(statusBox, grid);
  }
}

if (!customElements.get("ks-auth-panel")) {
  customElements.define("ks-auth-panel", KsAuthPanel);
}
