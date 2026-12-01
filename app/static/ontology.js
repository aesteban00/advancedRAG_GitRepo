/* ontology.js - pestaña "Ontología": define QUE tipos de entidad y relación acepta el grafo.
   Flujo: se edita un BORRADOR en memoria -> Previsualizar (que cambia y que dejaria de ser valido)
   -> Guardar borrador -> Activar (MongoDB aplica el $jsonSchema al grafo con collMod).
   Todas las funciones empiezan por "ot" para no chocar con las de otros ficheros (son globales). */
let OT = null;            // borrador que se esta editando (copia de una version)
let OT_META = null;       // respuesta de GET /ontology: versiones y recuentos

const otEsc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const otMsg = (t, err) => { const el = document.getElementById("ot-msg"); el.textContent = t; el.style.color = err ? "#c0392b" : ""; };
const otHeaders = () => ({ "Content-Type": "application/json", ...adminHeaders() });
const otUser = () => encodeURIComponent(currentUser());

// Los errores 422 de Pydantic llegan como lista: mostramos el campo y el motivo.
async function otCall(url, opts) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = data.detail;
    throw new Error(Array.isArray(d) ? d.map((e) => e.loc.slice(1).join(".") + ": " + e.msg).join(" · ") : d || res.statusText);
  }
  return data;
}

async function loadOntology(id) {
  try {
    OT_META = await otCall("/ontology");
    OT = JSON.parse(JSON.stringify(id ? await otCall("/ontology/version?id=" + encodeURIComponent(id)) : OT_META.active));
    otRender();
    otMsg("");
  } catch (e) { otMsg(e.message, true); }
}

// ---------- Pintado ----------
function otRender() {
  const sel = document.getElementById("ot-version");
  sel.innerHTML = OT_META.versions.map((v) => `<option value="${otEsc(v.id)}">v${v.version} · ${v.status}</option>`).join("");
  const cur = OT_META.versions.find((v) => v.version === OT.version);
  if (cur) sel.value = cur.id;
  const admin = isAdmin();
  ["ot-save", "ot-activate"].forEach((i) => (document.getElementById(i).disabled = !admin));
  document.getElementById("ot-admin-note").hidden = admin;
  const c = OT_META.counts;
  const active = OT_META.active.version;
  document.getElementById("ot-count").innerHTML = `${c.entities} entidades · ` + (OT.version === active
    ? `<b>v${active} es la ACTIVA</b>` : `<b style="color:#c0392b">v${OT.version} es solo un borrador: la activa es v${active}. Pulsa «Activar» para aplicarla.</b>`);

  const inp = (k, v, ph = "", w = "") => `<input data-k="${k}" value="${otEsc(v)}" placeholder="${ph}" ${w} ${admin ? "" : "disabled"}>`;
  const del = (k) => (admin ? `<button type="button" class="btn" data-del="${k}" title="Quitar">×</button>` : "");

  document.getElementById("ot-tax").innerHTML = `<table class="ot-table"><tr><th>Ruta</th><th>Etiqueta</th><th>Descripción</th><th>Entidades</th><th></th></tr>` +
    OT.taxonomy.map((n, i) => `<tr><td>${inp(`taxonomy.${i}.path`, n.path, "Tecnologia/BaseDeDatos")}</td><td>${inp(`taxonomy.${i}.label`, n.label)}</td>
      <td>${inp(`taxonomy.${i}.description`, n.description)}</td><td>${c.taxons[n.path] || 0}</td><td>${del("taxonomy." + i)}</td></tr>`).join("") + `</table>`;

  const paths = OT.taxonomy.map((n) => n.path);
  document.getElementById("ot-types").innerHTML = `<table class="ot-table"><tr><th>Tipo</th><th>Descripción</th><th>Taxón por defecto</th><th>Atributos (nombre:tipo, ! = obligatorio)</th><th>Regla de _id</th><th>Ent.</th><th></th></tr>` +
    OT.entity_types.map((t, i) => `<tr><td>${inp(`entity_types.${i}.name`, t.name, "Library")}</td><td>${inp(`entity_types.${i}.description`, t.description)}</td>
      <td><select data-k="entity_types.${i}.taxon" ${admin ? "" : "disabled"}><option value="">—</option>${paths.map((p) => `<option ${p === t.taxon ? "selected" : ""}>${otEsc(p)}</option>`).join("")}</select></td>
      <td><input data-attrs="${i}" value="${otEsc(t.attributes.map((a) => a.name + ":" + a.type + (a.required ? "!" : "")).join(", "))}" placeholder="version:string, stars:number" ${admin ? "" : "disabled"}></td>
      <td>${inp(`entity_types.${i}.id_rule`, t.id_rule)}</td><td>${c.types[t.name] || 0}</td><td>${del("entity_types." + i)}</td></tr>`).join("") + `</table>`;

  document.getElementById("ot-rels").innerHTML = `<table class="ot-table"><tr><th>Relación</th><th>Origen (coma, * = cualquiera)</th><th>Destino</th><th>Descripción</th><th>Aristas</th><th></th></tr>` +
    OT.relation_types.map((r, i) => `<tr><td>${inp(`relation_types.${i}.name`, r.name, "DEPENDS_ON")}</td>
      <td><input data-list="relation_types.${i}.domain" value="${otEsc(r.domain.join(", "))}" ${admin ? "" : "disabled"}></td>
      <td><input data-list="relation_types.${i}.range" value="${otEsc(r.range.join(", "))}" ${admin ? "" : "disabled"}></td>
      <td>${inp(`relation_types.${i}.description`, r.description)}</td><td>${c.relations[r.name] || 0}</td><td>${del("relation_types." + i)}</td></tr>`).join("") + `</table>`;
  document.querySelectorAll(".ot-add").forEach((b) => (b.hidden = !admin));
  document.getElementById("ot-strict").checked = OT.strict;
  document.getElementById("ot-strict").disabled = !admin;
}

// ---------- Edicion (delegacion de eventos sobre toda la vista) ----------
function otSet(path, value) {
  const ks = path.split("."); let o = OT;
  ks.slice(0, -1).forEach((k) => (o = o[k]));
  o[ks.at(-1)] = value;
}
const otParseAttrs = (s) => s.split(",").map((x) => x.trim()).filter(Boolean).map((x) => {
  const req = x.endsWith("!"); const [name, type] = x.replace("!", "").split(":");
  return { name: name.trim(), type: (type || "string").trim(), required: req, description: "" };
});
document.getElementById("view-ontology").addEventListener("change", (e) => {
  const t = e.target;
  if (t.dataset.k) otSet(t.dataset.k, t.tagName === "SELECT" && !t.value ? null : t.value);
  else if (t.dataset.list) otSet(t.dataset.list, t.value.split(",").map((x) => x.trim()).filter(Boolean));
  else if (t.dataset.attrs) OT.entity_types[+t.dataset.attrs].attributes = otParseAttrs(t.value);
  else if (t.id === "ot-strict") OT.strict = t.checked;
  if (t.dataset.k && /taxonomy\.\d+\.path/.test(t.dataset.k)) otRender();   // refresca los desplegables de taxon
});
document.getElementById("view-ontology").addEventListener("click", (e) => {
  const d = e.target.dataset.del, a = e.target.dataset.add;
  if (d) { const [k, i] = d.split("."); OT[k].splice(+i, 1); otRender(); }
  if (a === "taxonomy") { OT.taxonomy.push({ path: "", label: "", description: "" }); otRender(); }
  if (a === "entity_types") { OT.entity_types.push({ name: "", description: "", taxon: null, attributes: [], id_rule: "" }); otRender(); }
  if (a === "relation_types") { OT.relation_types.push({ name: "", domain: ["*"], range: ["*"], description: "" }); otRender(); }
});
document.getElementById("ot-version").addEventListener("change", (e) => loadOntology(e.target.value));

// ---------- Acciones ----------
document.getElementById("ot-preview").addEventListener("click", async () => {
  try {
    const r = await otCall("/ontology/preview", { method: "POST", headers: otHeaders(), body: JSON.stringify(OT) });
    const d = r.diff, line = (n, x) => (x.added.length || x.removed.length ? `<li>${n}: ${x.added.map((a) => `<b class="ot-add-t">+${otEsc(a)}</b>`).join(" ")} ${x.removed.map((a) => `<b class="ot-del-t">−${otEsc(a)}</b>`).join(" ")}</li>` : "");
    document.getElementById("ot-preview-out").innerHTML = `<ul>${line("Tipos", d.entity_types)}${line("Relaciones", d.relation_types)}${line("Taxonomía", d.taxonomy)}</ul>` +
      (!d.entity_types.added.length && !d.entity_types.removed.length && !d.relation_types.added.length && !d.relation_types.removed.length && !d.taxonomy.added.length && !d.taxonomy.removed.length ? "<p class='status'>Sin cambios de estructura respecto a la activa.</p>" : "") +
      `<p class="status">Entidades actuales que incumplirían este borrador: <b>${Object.values(r.report.summary).reduce((a, b) => a + b, 0)}</b> incidencias.</p>`;
    otMsg("");
  } catch (e) { otMsg(e.message, true); }
});
document.getElementById("ot-save").addEventListener("click", async () => {
  try {
    const r = await otCall("/ontology/draft?user_id=" + otUser(), { method: "POST", headers: otHeaders(), body: JSON.stringify(OT) });
    await loadOntology(r.id); otMsg("Borrador guardado como " + r.id);
  } catch (e) { otMsg(e.message, true); }
});
document.getElementById("ot-activate").addEventListener("click", async () => {
  const id = document.getElementById("ot-version").value;
  if (!confirm("¿Activar " + id + "? MongoDB aplicará su $jsonSchema al grafo (los documentos nuevos que no cumplan se rechazarán).")) return;
  try {
    await otCall("/ontology/activate", { method: "POST", headers: otHeaders(), body: JSON.stringify({ id, user_id: currentUser() }) });
    await loadOntology(); otMsg("Versión activada. Valida el grafo para ver si algo existente no encaja.");
  } catch (e) { otMsg(e.message, true); }
});
let OT_SCHEMA = "";
document.getElementById("ot-schema").addEventListener("click", async () => {
  try {
    const s = await otCall("/ontology/json-schema?id=" + encodeURIComponent(document.getElementById("ot-version").value));
    OT_SCHEMA = JSON.stringify(s.validator, null, 2);
    document.getElementById("ot-schema-out").textContent = OT_SCHEMA;
    document.getElementById("ot-schema-where").innerHTML = `Pégalo en Compass: base <b>${otEsc(s.database)}</b> → colección <b>${otEsc(s.collection)}</b> → pestaña <b>Validation</b>.`;
    return OT_SCHEMA;
  } catch (e) { otMsg(e.message, true); }
});

// ---------- Validacion del grafo ----------
const OT_RULES = {
  tipo_desconocido: "Entidad con un tipo que la ontología no define",
  relacion_desconocida: "Arista con un tipo de relación no definido",
  dominio_rango: "Relación entre tipos que su dominio/rango no permite",
  destino_inexistente: "Arista que apunta a una entidad que no existe",
  atributo_obligatorio: "Falta un atributo obligatorio",
  sin_taxon: "Entidad sin taxón",
};
async function otValidate() {
  try {
    const r = await otCall("/ontology/validate");
    const admin = isAdmin();
    const act = OT_META ? OT_META.active.version : "?";
    const bulk0 = `<p class="status">Se valida contra la ontología <b>ACTIVA (v${act})</b>, no contra el borrador que estás editando.</p>`;
    const bulk = bulk0 + (admin && r.summary.sin_taxon ? `<p><button type="button" class="btn primary" id="ot-defaults">Asignar el taxón por defecto de cada tipo a las ${r.summary.sin_taxon} entidades sin taxón</button>
      <span class="status">Usa los valores de la versión ACTIVA: guarda y activa antes tus cambios.</span></p>` : "");
    document.getElementById("ot-valid").innerHTML = bulk + (r.valid ? "<p class='status'>El grafo cumple la ontología activa.</p>" : "") +
      Object.entries(r.summary).map(([k, n]) => `<div class="ot-rule ${n ? "bad" : "ok"}"><b>${n}</b> ${OT_RULES[k] || k}
        ${(r.samples[k] || []).map((s) => `<div class="ot-sample"><code>${otEsc(JSON.stringify(s))}</code>${admin ? otFixButtons(k, s) : ""}</div>`).join("")}</div>`).join("");
  } catch (e) { otMsg(e.message, true); }
}
// Cada incidencia ofrece las reparaciones que tienen sentido; todas se auditan en el servidor.
function otFixButtons(rule, s) {
  const b = (label, fix) => `<button type="button" class="btn" data-fix='${otEsc(JSON.stringify(fix))}'>${label}</button>`;
  const out = [];
  if (rule === "tipo_desconocido") out.push(b("Cambiar tipo", { action: "retype", id: s.id, type: "?" }));
  if (rule === "sin_taxon") out.push(b("Asignar taxón", { action: "set_taxon", id: s.id, taxon: "?" }));
  if (s.index !== undefined) out.push(b("Quitar relación", { action: "drop_relation", id: s.id, index: s.index }));
  out.push(b("Borrar entidad", { action: "delete_entity", id: s.id }));
  return out.join(" ");
}
document.getElementById("ot-valid").addEventListener("click", async (e) => {
  if (e.target.id === "ot-defaults") {
    try {
      const r = await otCall("/ontology/default-taxons", { method: "POST", headers: otHeaders(), body: JSON.stringify({ id: "", user_id: currentUser() }) });
      otMsg("Taxones asignados: " + (Object.entries(r.updated).map(([k, v]) => `${k} ${v}`).join(", ") || "ninguno (¿activaste la versión con el taxón por defecto?)"));
      otValidate(); loadOntology(document.getElementById("ot-version").value);
    } catch (err) { otMsg(err.message, true); }
    return;
  }
  if (!e.target.dataset.fix) return;
  const fix = JSON.parse(e.target.dataset.fix);
  if (fix.type === "?") { fix.type = prompt("Nuevo tipo (debe existir en la ontología):"); if (!fix.type) return; }
  if (fix.taxon === "?") { fix.taxon = prompt("Taxón (ruta, p. ej. Tecnologia/Codigo):"); if (!fix.taxon) return; }
  if (fix.action === "delete_entity" && !confirm("¿Borrar la entidad " + fix.id + "?")) return;
  try {
    const r = await otCall("/ontology/fixes", { method: "POST", headers: otHeaders(), body: JSON.stringify({ fixes: [fix], user_id: currentUser() }) });
    const x = r.results[0]; otMsg(x.ok ? "Reparación aplicada." : x.error, !x.ok);
    otValidate(); loadOntology(document.getElementById("ot-version").value);
  } catch (err) { otMsg(err.message, true); }
});
document.getElementById("ot-validate").addEventListener("click", otValidate);

// Copia el $jsonSchema (envuelto en {"$jsonSchema": ...}, listo para la pestaña Validation de Compass).
document.getElementById("ot-schema-copy").addEventListener("click", async () => {
  try {
    if (!OT_SCHEMA) document.getElementById("ot-schema").click(), await new Promise((r) => setTimeout(r, 600));
    await navigator.clipboard.writeText(OT_SCHEMA);
    otMsg("$jsonSchema copiado al portapapeles.");
  } catch (e) { otMsg("No se pudo copiar: " + e.message, true); }
});
