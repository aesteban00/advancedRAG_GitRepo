/* facets.js - tarjeta "6. Campos dinámicos (facetas)" de Configuración.
   REGLA DE ORO: añadir o cambiar una faceta NO toca los índices (vectorial ni BM25). Los índices ya
   declaran search_facets_kv / search_facets como campos de filtro; una faceta nueva solo escribe valores. */
let FC = null;
const fcEsc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fcMsg = (t, err) => { const el = document.getElementById("fc-msg"); el.textContent = t; el.style.color = err ? "#c0392b" : ""; };
async function fcCall(url, opts = {}) {
  const res = await fetch(url, { ...opts, headers: { "Content-Type": "application/json", ...adminHeaders(), ...(opts.headers || {}) } });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) { const d = data.detail; throw new Error(Array.isArray(d) ? d.map((e) => e.loc.slice(1).join(".") + ": " + e.msg).join(" · ") : d || res.statusText); }
  return data;
}
const fcUser = () => encodeURIComponent(currentUser());
const FC_KIND = {
  entity_ids: "Entidades del grafo (id)", entity_types: "Tipos de entidad", taxon: "Taxón de las entidades",
  repo: "Repositorio de origen", metadata: "Campo de metadata", constant: "Valor fijo",
};

async function loadFacets() {
  try {
    FC = await fcCall("/facets");
    const admin = isAdmin();
    document.getElementById("fc-admin-note").hidden = admin;
    document.getElementById("fc-list").innerHTML = `<table class="ot-table"><tr><th>Activa</th><th>Id</th><th>Origen del valor</th><th>Filtra en</th><th>Chunks</th><th></th></tr>` +
      FC.facets.map((f) => `<tr><td><input type="checkbox" data-toggle="${fcEsc(f.id)}" ${f.enabled ? "checked" : ""} ${admin ? "" : "disabled"}></td>
        <td><b>${fcEsc(f.id)}</b><br><small>${fcEsc(f.label)}</small></td>
        <td>${FC_KIND[f.rule.kind]}${f.rule.field ? " · " + fcEsc(f.rule.field) : ""}${f.rule.kind === "constant" ? " = " + fcEsc(f.rule.value) : ""}${f.rule.types.length ? "<br><small>" + fcEsc(f.rule.types.join(", ")) + "</small>" : ""}</td>
        <td>${f.vector ? "vector" : ""} ${f.bm25 ? "BM25" : ""}</td><td>${f.chunks}</td>
        <td>${admin ? `<button type="button" class="btn" data-fcdel="${fcEsc(f.id)}" title="Borrar definición y quitarla de los chunks">×</button>` : ""}</td></tr>`).join("") + "</table>";
    document.getElementById("fc-form").hidden = !admin;
    document.getElementById("fc-kind").innerHTML = FC.kinds.map((k) => `<option value="${k}">${FC_KIND[k]}</option>`).join("");
  } catch (e) { fcMsg(e.message, true); }
}

// Sigue un trabajo en segundo plano (mismo GET /jobs/{id} que la ingesta).
async function fcJob(job_id) {
  for (;;) {
    await new Promise((r) => setTimeout(r, 1500));
    const j = await fcCall("/jobs/" + job_id);
    document.getElementById("fc-log").textContent = j.log.join("\n");
    if (j.status !== "running") { if (j.status === "error") throw new Error(j.error); return j; }
  }
}
async function fcRun(fn) {
  try { fcMsg("Trabajando…"); await fn(); fcMsg("Hecho. Los índices no se han modificado."); loadFacets(); }
  catch (e) { fcMsg(e.message, true); }
}

document.getElementById("fc-list").addEventListener("change", (e) => {
  if (!e.target.dataset.toggle) return;
  fcRun(() => fcCall("/facets/toggle", { method: "POST", body: JSON.stringify({ id: e.target.dataset.toggle, enabled: e.target.checked, user_id: currentUser() }) }));
});
document.getElementById("fc-list").addEventListener("click", (e) => {
  const id = e.target.dataset.fcdel;
  if (!id || !confirm(`¿Borrar la faceta «${id}» y quitarla de todos los chunks? (No se toca ningún índice)`)) return;
  fcRun(async () => { const { job_id } = await fcCall(`/facets/${id}?user_id=${fcUser()}`, { method: "DELETE" }); await fcJob(job_id); });
});
document.getElementById("fc-add").addEventListener("click", () => {
  const kind = document.getElementById("fc-kind").value, v = (i) => document.getElementById(i).value.trim();
  const facet = { id: v("fc-id"), label: v("fc-label"), enabled: true, vector: true, bm25: true,
    rule: { kind, types: v("fc-types") ? v("fc-types").split(",").map((x) => x.trim()) : [], field: kind === "metadata" ? v("fc-extra") : null, value: kind === "constant" ? v("fc-extra") : null } };
  fcRun(() => fcCall("/facets", { method: "POST", body: JSON.stringify({ facet, user_id: currentUser() }) }));
});
document.getElementById("fc-backfill").addEventListener("click", () =>
  fcRun(async () => { const { job_id } = await fcCall("/facets/backfill?user_id=" + fcUser(), { method: "POST" }); await fcJob(job_id); }));
document.getElementById("fc-preview").addEventListener("click", async () => {
  try {
    const r = await fcCall("/facets/preview?source=" + encodeURIComponent(document.getElementById("fc-source").value.trim()));
    document.getElementById("fc-preview-out").textContent = JSON.stringify(r, null, 2);
  } catch (e) { fcMsg(e.message, true); }
});
