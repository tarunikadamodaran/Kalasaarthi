import enCatalog from "./en.json";
import hiCatalog from "./hi.json";
import taCatalog from "./ta.json";

/** @typedef {"en" | "hi" | "ta"} SupportedLang */

/** @type {Record<SupportedLang, Record<string, string>>} */
const CATALOGS = {
  en: enCatalog,
  hi: hiCatalog,
  ta: taCatalog,
};

/** @type {Record<SupportedLang, string>} */
const LOCALE_MAP = {
  en: "en-IN",
  hi: "hi-IN",
  ta: "ta-IN",
};

/**
 * Translate a key with simple plural & placeholder interpolation.
 * @param {SupportedLang} lang
 * @param {string} key
 * @param {Record<string, string | number>} [vars]
 * @returns {string}
 */
export function t(lang, key, vars = {}) {
  const catalog = CATALOGS[lang] || CATALOGS.en;
  let template = catalog[key] ?? CATALOGS.en[key] ?? key;

  const pluralMatch = template.match(
    /\{(\w+),\s*plural,\s*one\s*\{([^}]*)\}\s*other\s*\{([^}]*)\}\}/
  );
  if (pluralMatch) {
    const varName = pluralMatch[1];
    const countVal = Number(vars[varName] ?? 0);
    const rules = new Intl.PluralRules(LOCALE_MAP[lang] || "en-IN");
    const chosen = rules.select(countVal) === "one" ? pluralMatch[2] : pluralMatch[3];
    template = chosen.replaceAll("#", String(countVal));
  }

  for (const [k, v] of Object.entries(vars)) {
    template = template.replaceAll(`{${k}}`, String(v));
  }
  return template;
}

/**
 * Format INR paise as localized currency using Intl.NumberFormat.
 * @param {number} paise
 * @param {SupportedLang} [lang]
 * @returns {string}
 */
export function formatINR(paise, lang = "en") {
  return new Intl.NumberFormat(LOCALE_MAP[lang] || "en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 2,
  }).format(paise / 100);
}
