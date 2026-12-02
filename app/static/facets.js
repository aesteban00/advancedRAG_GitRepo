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
// Claves i18n (se traducen con t() en el momento de uso, no al cargar el script)
const FC_KIND = {
  entity_ids: "fx.kind.entity_ids", entity_types: "fx.kind.entity_types", taxon: "fx.kind.taxon",
  repo: "fx.kind.repo", metadata: "fx.kind.metadata", constant: "fx.kind.constant",
};

async function loadFacets() {
  try {
    FC = await fcCall("/facets");
    const admin = isAdmin();
    document.getElementById("fc-admin-note").hidden = admin;
    document.getElementById("fc-list").innerHTML = `<table class="ot-table"><tr><th>${t("fx.col.active")}</th><th>${t("fx.col.id")}</th><th>${t("fx.col.source")}</th><th>${t("fx.col.filters")}</th><th>${t("fx.col.chunks")}</th><th></th></tr>` +
      FC.facets.map((f) => `<tr><td><input type="checkbox" data-toggle="${fcEsc(f.id)}" ${f.enabled ? "checked" : ""} ${admin ? "" : "disabled"}></td>
        <td><b>${fcEsc(f.id)}</b><br><small>${fcEsc(f.label)}</small></td>
        <td>${t(FC_KIND[f.rule.kind])}${f.rule.field ? " · " + fcEsc(f.rule.field) : ""}${f.rule.kind === "constant" ? " = " + fcEsc(f.rule.value) : ""}${f.rule.types.length ? "<br><small>" + fcEsc(f.rule.types.join(", ")) + "</small>" : ""}</td>
        <td>${f.vector ? "vector" : ""} ${f.bm25 ? "BM25" : ""}</td><td>${f.chunks}</td>
        <td>${admin ? `<button type="button" class="btn" data-fcdel="${fcEsc(f.id)}" title="${t("fx.delete.title")}">×</button>` : ""}</td></tr>`).join("") + "</table>";
    document.getElementById("fc-form").hidden = !admin;
    document.getElementById("fc-kind").innerHTML = FC.kinds.map((k) => `<option value="${k}">${t(FC_KIND[k])}</option>`).join("");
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
  try { fcMsg(t("fx.working")); await fn(); fcMsg(t("fx.done")); loadFacets(); }
  catch (e) { fcMsg(e.message, true); }
}

document.getElementById("fc-list").addEventListener("change", (e) => {
  if (!e.target.dataset.toggle) return;
  fcRun(() => fcCall("/facets/toggle", { method: "POST", body: JSON.stringify({ id: e.target.dataset.toggle, enabled: e.target.checked, user_id: currentUser() }) }));
});
document.getElementById("fc-list").addEventListener("click", (e) => {
  const id = e.target.dataset.fcdel;
  if (!id || !confirm(t("fx.confirm.delete", { id }))) return;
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
