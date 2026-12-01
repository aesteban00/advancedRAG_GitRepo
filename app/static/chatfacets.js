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
  body.innerHTML = keys.map((k) => `<div class="cf-group"><b>${cfEsc(CF[k].label)}</b>
    <div class="cf-chips">${CF[k].values.map((v) => `<button type="button" class="cf-chip ${CF_SEL[k]?.has(v.value) ? "on" : ""}" data-f="${cfEsc(k)}" data-v="${cfEsc(v.value)}">${cfEsc(v.value)} <small>${v.chunks}</small></button>`).join("")}</div></div>`).join("");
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
document.getElementById("cf-body").addEventListener("click", (e) => {
  const b = e.target.closest(".cf-chip");
  if (!b) return;
  const s = (CF_SEL[b.dataset.f] ||= new Set());
  s.has(b.dataset.v) ? s.delete(b.dataset.v) : s.add(b.dataset.v);
  cfRender();
});
document.getElementById("cf-clear").addEventListener("click", () => { Object.keys(CF_SEL).forEach((k) => delete CF_SEL[k]); cfRender(); });
