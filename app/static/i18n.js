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

// Traduce el texto ESTATICO del HTML en los dos sentidos. El español del HTML es la clave; se guarda el
// original de cada nodo para poder volver al español sin recargar. Si JS cambió el nodo, no se toca.
const _txtOrig = new WeakMap();    // nodo de texto -> {orig, applied}
const _attrOrig = new WeakMap();   // elemento -> {atributo: {orig, applied}}
function translateStatic(root = document.body) {
  const norm = (s) => s.replace(/\s+/g, " ").trim();
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) {
    const p = walker.currentNode.parentElement;
    if (p && !/^(SCRIPT|STYLE|TEXTAREA)$/.test(p.tagName)) nodes.push(walker.currentNode);
  }
  for (const n of nodes) {
    let rec = _txtOrig.get(n);
    if (rec && n.nodeValue !== rec.applied && n.nodeValue !== rec.orig) { _txtOrig.delete(n); continue; }   // lo cambió JS
    if (!rec) { if (!n.nodeValue.trim()) continue; rec = { orig: n.nodeValue, applied: n.nodeValue }; _txtOrig.set(n, rec); }
    const en = LANG === "en" && I18N.html[norm(rec.orig)];
    const next = en ? rec.orig.replace(rec.orig.trim(), en) : rec.orig;
    n.nodeValue = next; rec.applied = next;
  }
  root.querySelectorAll("[placeholder],[title],[aria-label]").forEach((el) => {
    const recs = _attrOrig.get(el) || {}; _attrOrig.set(el, recs);
    for (const a of ["placeholder", "title", "aria-label"]) {
      const v = el.getAttribute(a);
      if (v === null) continue;
      let r = recs[a];
      if (r && v !== r.applied && v !== r.orig) { delete recs[a]; continue; }
      if (!r) r = recs[a] = { orig: v, applied: v };
      const next = LANG === "en" && I18N.html[norm(r.orig)] ? I18N.html[norm(r.orig)] : r.orig;
      el.setAttribute(a, next); r.applied = next;
    }
  });
}

// Cambio de idioma EN CALIENTE: no recarga la pagina (se conserva el hilo, los documentos, el usuario…).
// Traduce lo estatico y avisa con el evento "langchange" para que cada modulo repinte SU texto dinamico.
function setLang(lang) {
  if (lang === LANG) return;
  LANG = lang;
  localStorage.setItem("lang", lang);
  translateStatic(document.body);
  applyI18n(document);
  document.dispatchEvent(new Event("langchange"));
}

I18N.add({
  es: {
    "lang.title": "Idioma",
    "lang.es": "Español", "lang.en": "English",
    "lang.aria": "Idioma de la interfaz",
    "panel.left.hide": "Ocultar panel izquierdo", "panel.left.show": "Mostrar panel izquierdo",
    "panel.right.hide": "Ocultar panel derecho", "panel.right.show": "Mostrar panel derecho",
    "side.hide": "Ocultar panel",
    "side.show": "Panel",
    "flow.title": "Flujo de la petición",
    "tokens.title": "Tokens LLM del turno",
  },
  en: {
    "lang.title": "Language",
    "lang.es": "Español", "lang.en": "English",
    "lang.aria": "Interface language",
    "panel.left.hide": "Hide left panel", "panel.left.show": "Show left panel",
    "panel.right.hide": "Hide right panel", "panel.right.show": "Show right panel",
    "side.hide": "Hide panel",
    "side.show": "Panel",
    "flow.title": "Request flow",
    "tokens.title": "LLM tokens for this turn",
  },
});
