/* chatfacets.js - selector de facetas bajo la caja del chat.
   Lo elegido se envia con la pregunta (campo "facets") y restringe la busqueda en documentos:
   OR entre los valores de una faceta y AND entre facetas. No toca ningun indice. */
let CF = {};            // {faceta: {label, values:[{value, chunks}]}}
const CF_SEL = {};      // {faceta: Set(valores)}
const cfEsc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function cfSelected() {
  const out = {};
  Object.entries(CF_SEL).forEach(([k, s]) => { if (s.size) out[k] = [...s]; });
  return out;
}
function cfRender() {
  const n = Object.values(CF_SEL).reduce((a, s) => a + s.size, 0);
  document.getElementById("cf-count").textContent = n ? `(${n} activos)` : "";
  document.getElementById("cf-clear").hidden = !n;
  const body = document.getElementById("cf-body");
  const keys = Object.keys(CF);
  if (!keys.length) { body.innerHTML = '<span class="status">Sin facetas con datos: ingesta algo y pulsa «Recalcular» en Configuración.</span>'; return; }
  // Un desplegable por faceta con TODOS sus valores (casillas). Se conserva cuales estaban abiertos.
  const open = new Set([...body.querySelectorAll("details[open]")].map((d) => d.dataset.f));
  body.innerHTML = keys.map((k) => {
    const sel = CF_SEL[k]?.size || 0, vals = CF[k].values;
    return `<details class="cf-dd" data-f="${cfEsc(k)}" ${open.has(k) ? "open" : ""}>
      <summary>${cfEsc(CF[k].label)} <small>${vals.length} valores</small>${sel ? ` <b class="cf-sel">${sel} elegidos</b>` : ""}</summary>
      <div class="cf-menu">${vals.length > 10 ? `<input type="search" class="cf-find" placeholder="buscar valor…" data-f="${cfEsc(k)}">` : ""}
        <div class="cf-list">${vals.map((v) => `<label class="cf-opt"><input type="checkbox" data-f="${cfEsc(k)}" data-v="${cfEsc(v.value)}" ${CF_SEL[k]?.has(v.value) ? "checked" : ""}> ${cfEsc(v.value)} <small>${v.chunks}</small></label>`).join("")}</div></div></details>`;
  }).join("");
}
async function loadChatFacets() {
  try {
    const res = await fetch("/facets/available?user_id=" + encodeURIComponent(currentUser()));
    CF = res.ok ? await res.json() : {};
  } catch (e) { CF = {}; }
  // Descarta lo elegido que ya no existe (cambio de usuario, faceta borrada...)
  Object.keys(CF_SEL).forEach((k) => { if (!CF[k]) delete CF_SEL[k]; });
  cfRender();
}
document.getElementById("cf-body").addEventListener("change", (e) => {
  const c = e.target;
  if (c.type !== "checkbox") return;
  const s = (CF_SEL[c.dataset.f] ||= new Set());
  c.checked ? s.add(c.dataset.v) : s.delete(c.dataset.v);
  cfRender();
});
// Buscador dentro del desplegable: oculta los valores que no coinciden (sin repintar, para no perder el foco).
document.getElementById("cf-body").addEventListener("input", (e) => {
  if (!e.target.classList.contains("cf-find")) return;
  const q = e.target.value.toLowerCase();
  e.target.parentElement.querySelectorAll(".cf-opt").forEach((l) => (l.hidden = !l.textContent.toLowerCase().includes(q)));
});
document.getElementById("cf-clear").addEventListener("click", () => { Object.keys(CF_SEL).forEach((k) => delete CF_SEL[k]); cfRender(); });
