/* i18n.js - idioma de la interfaz (Español / English).
   Uso en JS:   t("clave")  o  t("clave", { n: 3 })  ->  "… {n} …" sustituido.
   Uso en HTML: <span data-i18n="clave">Texto en español (fallback)</span>
                data-i18n-ph="clave" (placeholder) · data-i18n-title="clave" (title)
   Cada módulo registra SUS claves con I18N.add({ es: {...}, en: {...} }) en su propio fichero i18n_*.js.
   Cambiar de idioma recarga la página: así todo el texto (también el generado en runtime) cambia a la vez. */
const I18N = {
  es: {}, en: {}, html: {},   // html: texto estatico de index.html en español -> inglés (ver translateStatic)
  add(dict) {
    for (const lang of ["es", "en"]) Object.assign(this[lang], (dict && dict[lang]) || {});
    if (dict && dict.html) Object.assign(this.html, dict.html);
  },
};
let LANG = localStorage.getItem("lang") === "en" ? "en" : "es";

function t(key, vars) {
  let s = (I18N[LANG] && I18N[LANG][key]) ?? I18N.es[key] ?? key;
  if (vars) for (const k of Object.keys(vars)) s = s.split("{" + k + "}").join(String(vars[k]));
  return s;
}

function applyI18n(root = document) {
  root.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
  root.querySelectorAll("[data-i18n-ph]").forEach((el) => { el.placeholder = t(el.dataset.i18nPh); });
  root.querySelectorAll("[data-i18n-title]").forEach((el) => { el.title = t(el.dataset.i18nTitle); });
  root.querySelectorAll("[data-i18n-aria]").forEach((el) => { el.setAttribute("aria-label", t(el.dataset.i18nAria)); });
  document.documentElement.lang = LANG;
  document.querySelectorAll("[data-lang-btn]").forEach((b) => b.classList.toggle("active", b.dataset.langBtn === LANG));
}

// Traduce el texto ESTATICO del HTML (nodos de texto y atributos) cuando el idioma es English.
// El español del HTML es la clave: si no hay traducción, se queda tal cual.
function translateStatic(root = document.body) {
  if (LANG === "es") return;
  const norm = (s) => s.replace(/\s+/g, " ").trim();
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) {
    const p = walker.currentNode.parentElement;
    if (!p || /^(SCRIPT|STYLE|TEXTAREA)$/.test(p.tagName)) continue;
    nodes.push(walker.currentNode);
  }
  for (const n of nodes) {
    const k = norm(n.nodeValue);
    if (k && I18N.html[k]) n.nodeValue = n.nodeValue.replace(n.nodeValue.trim(), I18N.html[k]);
  }
  root.querySelectorAll("[placeholder],[title],[aria-label]").forEach((el) => {
    for (const a of ["placeholder", "title", "aria-label"]) {
      const v = el.getAttribute(a);
      if (v && I18N.html[norm(v)]) el.setAttribute(a, I18N.html[norm(v)]);
    }
  });
}

function setLang(lang) {
  if (lang === LANG) return;
  localStorage.setItem("lang", lang);
  location.reload();   // recargar: todo el texto (incluido el generado al vuelo) cambia a la vez
}

I18N.add({
  es: {
    "lang.title": "Idioma",
    "lang.es": "Español", "lang.en": "English",
    "lang.aria": "Idioma de la interfaz",
    "side.toggle": "Mostrar u ocultar el panel de usuario y documentos",
    "side.hide": "Ocultar panel",
    "side.show": "Panel",
    "flow.title": "Flujo de la petición",
    "tokens.title": "Tokens LLM del turno",
  },
  en: {
    "lang.title": "Language",
    "lang.es": "Español", "lang.en": "English",
    "lang.aria": "Interface language",
    "side.toggle": "Show or hide the user and documents panel",
    "side.hide": "Hide panel",
    "side.show": "Panel",
    "flow.title": "Request flow",
    "tokens.title": "LLM tokens for this turn",
  },
});
