import { ApiError } from "../api/client.js";
import { t } from "../i18n/i18n.js";
import { enqueueOfflineDraft } from "../pwa/offline-queue.js";
import { el } from "./dom.js";

/** @typedef {import("../i18n/i18n.js").SupportedLang} SupportedLang */

/**
 * Icon- and voice-first 3-step artisan listing wizard with offline queue & SSE progress.
 */
export class KsSellerWizard extends HTMLElement {
  /**
   * @param {import("../api/client.js").ApiClient} api
   * @param {SupportedLang} lang
   * @param {(listingSlug: string) => void} onPublished
   */
  constructor(api, lang, onPublished) {
    super();
    this.api = api;
    this.lang = lang;
    this.onPublished = onPublished;
    this.step = 1;
    /** @type {File | null} */
    this.imageFile = null;
    /** @type {string | null} */
    this.imageMediaId = null;
    /** @type {Blob | null} */
    this.voiceBlob = null;
    this.transcriptHint = "";
    /** @type {MediaRecorder | null} */
    this._recorder = null;
    this._recording = false;
    /** @type {Record<string, unknown> | null} */
    this.generatedJob = null;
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

  /**
   * Upload a blob to presigned S3/MinIO URL and confirm magic bytes/variants.
   * @param {"image" | "voice"} mediaType
   * @param {Blob} blob
   * @param {string} contentType
   * @returns {Promise<string>}
   */
  async _uploadAndConfirm(mediaType, blob, contentType) {
    const presign = /** @type {{ media_id: string, upload_url: string }} */ (
      await this.api.request("/api/v1/media/presign", {
        method: "POST",
        body: JSON.stringify({
          media_type: mediaType,
          content_type: contentType,
          byte_size: blob.size,
        }),
      })
    );
    const putResp = await fetch(presign.upload_url, {
      method: "PUT",
      headers: { "Content-Type": contentType },
      body: blob,
    });
    if (!putResp.ok) {
      throw new Error(`Upload failed (${putResp.status})`);
    }
    await this.api.request(`/api/v1/media/${presign.media_id}/confirm`, {
      method: "POST",
    });
    return presign.media_id;
  }

  render() {
    const stepper = el(
      "ol",
      { className: "ks-stepper", attrs: { "aria-label": "Listing steps" } },
      el("li", {
        className: "ks-step-pill",
        text: t(this.lang, "wizard.step1"),
        attrs: {
          "data-active": String(this.step === 1),
          ...(this.step === 1 ? { "aria-current": "step" } : {}),
        },
      }),
      el("li", {
        className: "ks-step-pill",
        text: t(this.lang, "wizard.step2"),
        attrs: {
          "data-active": String(this.step === 2),
          ...(this.step === 2 ? { "aria-current": "step" } : {}),
        },
      }),
      el("li", {
        className: "ks-step-pill",
        text: t(this.lang, "wizard.step3"),
        attrs: {
          "data-active": String(this.step === 3),
          ...(this.step === 3 ? { "aria-current": "step" } : {}),
        },
      })
    );

    const statusBanner = el("p", {
      className: "ks-status ks-sr-only",
      attrs: { role: "status", "aria-live": "polite" },
    });
    /** @param {string} msg @param {"ok" | "warn" | "error"} tone */
    const showStatus = (msg, tone) => {
      statusBanner.className = "ks-status";
      statusBanner.dataset.tone = tone;
      statusBanner.textContent = msg;
    };

    const body = el("section", { className: "ks-card" });

    if (this.step === 1) {
      const fileInput = /** @type {HTMLInputElement} */ (
        el("input", {
          className: "ks-sr-only",
          attrs: {
            id: "ks-photo-input",
            type: "file",
            accept: "image/jpeg,image/png,image/webp",
            capture: "environment",
          },
        })
      );
      const preview = /** @type {HTMLImageElement} */ (
        el("img", { className: "ks-preview-img", attrs: { alt: "Selected craft photo" } })
      );
      preview.hidden = !this.imageFile;
      if (this.imageFile) {
        preview.src = URL.createObjectURL(this.imageFile);
      }

      const pickLabel = el("label", {
        className: "ks-btn ks-btn-primary ks-btn-large",
        text: `📷 ${t(this.lang, "wizard.pickPhoto")}`,
        attrs: { for: "ks-photo-input" },
      });
      const nextBtn = el("button", {
        className: "ks-btn ks-btn-secondary ks-btn-large",
        text: `${t(this.lang, "wizard.step2")} →`,
        attrs: { type: "button" },
      });
      nextBtn.disabled = !this.imageFile;

      fileInput.addEventListener("change", () => {
        const picked = fileInput.files?.[0] || null;
        if (picked) {
          this.imageFile = picked;
          preview.src = URL.createObjectURL(picked);
          preview.hidden = false;
          nextBtn.disabled = false;
        }
      });
      nextBtn.addEventListener("click", () => {
        this.step = 2;
        this.render();
      });

      body.append(fileInput, pickLabel, preview, nextBtn);
    } else if (this.step === 2) {
      const recBtn = el("button", {
        className: "ks-btn ks-btn-primary ks-btn-large",
        text: this._recording
          ? `⏹ ${t(this.lang, "wizard.recordStop")}`
          : `🎤 ${t(this.lang, "wizard.recordStart")}`,
        attrs: { type: "button" },
      });
      recBtn.addEventListener("click", async () => {
        if (!this._recording && typeof navigator.mediaDevices?.getUserMedia === "function") {
          try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            const chunks = /** @type {BlobPart[]} */ ([]);
            const recorder = new MediaRecorder(stream, { mimeType: "audio/webm;codecs=opus" });
            recorder.ondataavailable = (ev) => {
              if (ev.data.size > 0) chunks.push(ev.data);
            };
            recorder.onstop = () => {
              this.voiceBlob = new Blob(chunks, { type: "audio/webm;codecs=opus" });
              stream.getTracks().forEach((tr) => tr.stop());
              this._recording = false;
              this.render();
            };
            this._recorder = recorder;
            this._recording = true;
            recorder.start();
            this.render();
          } catch {
            showStatus("Microphone unavailable — please type your story below.", "warn");
          }
        } else if (this._recording && this._recorder) {
          this._recorder.stop();
        }
      });

      const storyBox = /** @type {HTMLTextAreaElement} */ (
        el("textarea", {
          className: "ks-textarea",
          attrs: { id: "ks-story-hint", placeholder: t(this.lang, "wizard.storyHint") },
        })
      );
      storyBox.value = this.transcriptHint;
      storyBox.addEventListener("input", () => {
        this.transcriptHint = storyBox.value;
      });

      const genBtn = el("button", {
        className: "ks-btn ks-btn-primary ks-btn-large",
        text: `✨ ${t(this.lang, "wizard.generateBtn")}`,
        attrs: { type: "button" },
      });
      genBtn.addEventListener("click", async () => {
        if (!this.imageFile) {
          return;
        }
        if (!navigator.onLine) {
          await enqueueOfflineDraft({
            id: crypto.randomUUID(),
            language: this.lang,
            transcriptHint: this.transcriptHint,
            imageBlob: this.imageFile,
            voiceBlob: this.voiceBlob,
            createdAt: new Date().toISOString(),
          });
          showStatus(t(this.lang, "wizard.saveOffline"), "warn");
          return;
        }
        try {
          showStatus("Uploading media and generating multilingual listing...", "ok");
          this.imageMediaId = await this._uploadAndConfirm(
            "image",
            this.imageFile,
            this.imageFile.type || "image/jpeg"
          );
          let voiceMediaId = null;
          if (this.voiceBlob) {
            voiceMediaId = await this._uploadAndConfirm(
              "voice",
              this.voiceBlob,
              "audio/webm;codecs=opus"
            );
          }
          const job = /** @type {Record<string, unknown>} */ (
            await this.api.request("/api/v1/ai/listings/generate?inline=true", {
              method: "POST",
              body: JSON.stringify({
                image_media_id: this.imageMediaId,
                voice_media_id: voiceMediaId,
                transcript_hint: this.transcriptHint || null,
                language_hint: this.lang,
                idempotency_key: crypto.randomUUID(),
              }),
            })
          );
          this.generatedJob = job;
          this.step = 3;
          this.render();
        } catch (err) {
          showStatus(err instanceof ApiError ? err.message : "AI generation failed", "error");
        }
      });

      body.append(
        recBtn,
        el("label", { text: t(this.lang, "wizard.storyHint"), attrs: { for: "ks-story-hint" } }),
        storyBox,
        genBtn
      );
    } else {
      const job = this.generatedJob || {};
      const out = /** @type {Record<string, any>} */ (job.output_json || {});
      const langData = out[this.lang] || out.en || {};

      const titleInput = /** @type {HTMLInputElement} */ (
        el("input", { className: "ks-input", attrs: { id: "ks-review-title", type: "text" } })
      );
      titleInput.value = String(langData.title || "");

      const descInput = /** @type {HTMLTextAreaElement} */ (
        el("textarea", { className: "ks-textarea", attrs: { id: "ks-review-desc" } })
      );
      descInput.value = String(langData.description || "");

      const priceInput = /** @type {HTMLInputElement} */ (
        el("input", {
          className: "ks-input",
          attrs: { id: "ks-review-price", type: "number", min: "1" },
        })
      );
      priceInput.value = String(Math.round(Number(out.suggested_price_paise || 50000) / 100));

      const stockInput = /** @type {HTMLInputElement} */ (
        el("input", {
          className: "ks-input",
          attrs: { id: "ks-review-stock", type: "number", min: "1" },
        })
      );
      stockInput.value = "5";

      const publishBtn = el("button", {
        className: "ks-btn ks-btn-primary ks-btn-large",
        text: t(this.lang, "wizard.publishBtn"),
        attrs: { type: "submit" },
      });

      const form = el(
        "form",
        {},
        el("label", { text: "Title", attrs: { for: "ks-review-title" } }),
        titleInput,
        el("label", { text: "Description", attrs: { for: "ks-review-desc" } }),
        descInput,
        el("label", { text: t(this.lang, "wizard.priceLabel"), attrs: { for: "ks-review-price" } }),
        priceInput,
        el("label", { text: t(this.lang, "wizard.stockLabel"), attrs: { for: "ks-review-stock" } }),
        stockInput,
        publishBtn
      );
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const enObj = out.en || {};
          const hiObj = out.hi || {};
          const taObj = out.ta || {};
          const acceptPayload = {
            source_language: out.source_language || this.lang,
            title_en:
              this.lang === "en" ? titleInput.value : String(enObj.title || titleInput.value),
            title_hi:
              this.lang === "hi" ? titleInput.value : String(hiObj.title || titleInput.value),
            title_ta:
              this.lang === "ta" ? titleInput.value : String(taObj.title || titleInput.value),
            description_en:
              this.lang === "en" ? descInput.value : String(enObj.description || descInput.value),
            description_hi:
              this.lang === "hi" ? descInput.value : String(hiObj.description || descInput.value),
            description_ta:
              this.lang === "ta" ? descInput.value : String(taObj.description || descInput.value),
            tags_en: enObj.tags || [],
            tags_hi: hiObj.tags || [],
            tags_ta: taObj.tags || [],
            seo_meta: out.seo_meta || {},
            price_paise: Math.max(100, Math.round(Number(priceInput.value) * 100)),
            stock_qty: Math.max(1, Number(stockInput.value)),
          };
          const accepted = /** @type {{ listing_id: string }} */ (
            await this.api.request(
              `/api/v1/ai/jobs/${job.id}/accept?image_media_id=${this.imageMediaId}`,
              { method: "POST", body: JSON.stringify(acceptPayload) }
            )
          );
          const published = /** @type {{ slug: string }} */ (
            await this.api.request(`/api/v1/listings/${accepted.listing_id}/publish`, {
              method: "POST",
            })
          );
          this.onPublished(published.slug);
        } catch (err) {
          showStatus(err instanceof ApiError ? err.message : "Failed to publish listing", "error");
        }
      });
      body.appendChild(form);
    }

    this.replaceChildren(stepper, statusBanner, body);
  }
}

if (!customElements.get("ks-seller-wizard")) {
  customElements.define("ks-seller-wizard", KsSellerWizard);
}
