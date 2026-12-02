/* ============================================================
   app.js - logica de la interfaz web (vanilla JS, sin frameworks).
   ============================================================ */

// Usuario: se ELIGE en el desplegable del panel izquierdo o se crea uno nuevo (se recuerda en localStorage).
//  - user_id: etiqueta que separa lo publico de lo privado; propietaria de sus documentos y de su memoria.
//    (No hay contrasenas: es una demo de un solo equipo.)
// El HILO (thread_id) no se escribe: lo define la SESION que se abre.
//  - thread_id: conversacion; la memoria corta (stm) es solo de ese hilo.
const userInput = document.getElementById("user-input");   // es un <select>: .value = usuario activo
const NEW_USER = "__new__";
const USER_RE = /^[A-Za-z0-9][A-Za-z0-9_.@-]{0,39}$/;
const knownUsers = new Map();   // user_id -> {files, repos, sessions}, viene de GET /users
let activeUser = localStorage.getItem("user_id") || "demo-user";
// Administrador: el usuario reservado "admin" puede eliminar lo PUBLICO de cualquiera. La contrasena se comprueba
// en el servidor; aqui solo se guarda en la sesion del navegador (sessionStorage) y se envia como cabecera.
const ADMIN = "admin";
let adminEnabled = false;
const adminToken = () => sessionStorage.getItem("admin_token") || "";
const isAdmin = () => activeUser === ADMIN && !!adminToken();
const adminHeaders = () => (isAdmin() ? { "X-Admin-Token": adminToken() } : {});
if (activeUser === ADMIN && !adminToken()) activeUser = "demo-user";   // sin sesion de admin no se arranca como admin
const savedUsers = () => { try { return JSON.parse(localStorage.getItem("known_users") || "[]"); } catch (e) { return []; } };
const rememberUser = (u) => localStorage.setItem("known_users", JSON.stringify([...new Set([...savedUsers(), u])]));

function renderUserSelect() {
  userInput.replaceChildren();
  // Usuarios con datos (servidor) + creados aqui aunque aun no tengan datos + el activo.
  for (const u of [...new Set([...knownUsers.keys(), ...savedUsers(), activeUser])].filter((x) => x !== ADMIN).sort()) {
    const s = knownUsers.get(u);
    userInput.add(new Option(s ? `${u} · ${s.files} docs · ${s.repos} repos` : `${u} · ${t("app.user_new")}`, u));
  }
  if (adminEnabled) userInput.add(new Option(t("app.admin_label"), ADMIN));
  userInput.add(new Option(t("app.new_user"), NEW_USER));
  userInput.value = activeUser;
  document.getElementById("admin-note").hidden = !isAdmin();
}
async function loadUsers() {
  try { adminEnabled = !!(await (await fetch("/config")).json()).admin_enabled; } catch (e) { /* sin servidor */ }
  try {
    const list = await (await fetch("/users")).json();
    if (Array.isArray(list)) { knownUsers.clear(); list.forEach((u) => knownUsers.set(u.user_id, u)); }
  } catch (e) { /* sin servidor: se usan los recordados */ }
  renderUserSelect();
}
function showAdminLogin(show) {
  document.getElementById("admin-login").hidden = !show;
  document.getElementById("user-msg").textContent = "";
  if (show) { document.getElementById("user-new").hidden = true; const i = document.getElementById("admin-pass"); i.value = ""; i.focus(); }
}
async function adminLogin() {
  const token = document.getElementById("admin-pass").value;
  try {
    const res = await fetch("/admin/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token }) });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.statusText);
    sessionStorage.setItem("admin_token", token);
    showAdminLogin(false); switchUser(ADMIN);
  } catch (err) { document.getElementById("user-msg").textContent = err.message; }
}
function showNewUser(show) {
  if (show) document.getElementById("admin-login").hidden = true;
  document.getElementById("user-new").hidden = !show;
  document.getElementById("user-msg").textContent = "";
  if (show) { const i = document.getElementById("user-new-name"); i.value = ""; i.focus(); }
}
// Cambia de usuario: las sesiones y los documentos privados son por usuario.
function switchUser(u) { activeUser = u; renderUserSelect(); saveIds(); loadDocuments(); loadChatFacets(); openThread(newThreadId()); }
function createUser() {
  const name = document.getElementById("user-new-name").value.trim();
  if (name.toLowerCase() === ADMIN) { document.getElementById("user-msg").textContent = t("app.reserved_name"); return; }
  if (!USER_RE.test(name)) {
    document.getElementById("user-msg").textContent = t("app.user_rule");
    return;
  }
  rememberUser(name); showNewUser(false); switchUser(name);
}
userInput.addEventListener("change", () => {
  if (userInput.value === NEW_USER) { userInput.value = activeUser; showNewUser(true); return; }
  if (userInput.value === ADMIN && !isAdmin()) { userInput.value = activeUser; showAdminLogin(true); return; }   // pide la contrasena
  showNewUser(false); showAdminLogin(false); switchUser(userInput.value);
});
document.getElementById("admin-ok").addEventListener("click", adminLogin);
document.getElementById("admin-cancel").addEventListener("click", () => showAdminLogin(false));
document.getElementById("admin-pass").addEventListener("keydown", (e) => {
  if (e.key === "Enter") { e.preventDefault(); adminLogin(); }
  if (e.key === "Escape") showAdminLogin(false);
});
document.getElementById("user-new-ok").addEventListener("click", createUser);
document.getElementById("user-new-cancel").addEventListener("click", () => showNewUser(false));
document.getElementById("user-new-name").addEventListener("keydown", (e) => {
  if (e.key === "Enter") { e.preventDefault(); createUser(); }
  if (e.key === "Escape") showNewUser(false);
});
renderUserSelect();
renderUserSelect();   // el <select> debe tener ya el usuario activo ANTES de la primera peticion (documentos, hilos…)
loadUsers();

let threadId = localStorage.getItem("thread_id") || newThreadId();
const saveIds = () => {
  localStorage.setItem("user_id", activeUser);          // NO el valor del <select>: al cargar aun esta vacio
  localStorage.setItem("thread_id", threadId);
};
function newThreadId() {
  return "hilo-" + Date.now().toString(36).slice(-6);
}
saveIds();

// Memoria: ON/OFF. Estado global del toggle. Empieza activada.
let useMemory = true;
// Indica si la memoria de Agent Engine esta configurada en el backend.
let memoryAvailable = true;

const currentUser = () => userInput.value.trim() || activeUser;

// --- Visibilidad del PDF a indexar: publico / privado ---
let visibility = "public";
const visToggle = document.getElementById("visibility-toggle");
visToggle.addEventListener("click", () => {
  visibility = visibility === "public" ? "private" : "public";
  visToggle.dataset.visibility = visibility;
  visToggle.textContent = visibility === "public" ? t("app.vis_public") : t("app.vis_private");
});

// --- Lista de documentos (pestañas Publicos / Mis privados) ---
let activeTab = "public";
let docs = { public: [], private: [] };

// Elementos marcados para borrar: claves "kind\u0001source".
const selected = new Set();
const docKey = (d) => `${d.kind || "file"}\u0001${d.source}`;
// Se puede eliminar lo propio; el administrador, ademas, lo PUBLICO de cualquiera. El servidor lo vuelve a comprobar.
const isMine = (d) => d.owner === currentUser() || (isAdmin() && d.visibility === "public");

function updateDeleteButton() {
  const n = selected.size;
  const btn = document.getElementById("doc-delete");
  btn.textContent = t("app.delete_btn", { n });
  btn.disabled = n === 0;
  const mine = docs[activeTab].filter(isMine);
  const all = document.getElementById("doc-select-all");
  all.checked = mine.length > 0 && mine.every((d) => selected.has(docKey(d)));
  all.disabled = mine.length === 0;
}

function renderDocuments() {
  const list = document.getElementById("doc-list");
  list.innerHTML = "";
  const items = docs[activeTab];
  document.getElementById("doc-actions").hidden = !items.length;
  if (!items.length) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = activeTab === "public" ? t("app.no_public_docs") : t("app.no_private_docs");
    list.appendChild(li);
    return;
  }
  for (const d of items) {
    const li = document.createElement("li");
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = selected.has(docKey(d));
    cb.disabled = !isMine(d);
    if (cb.disabled) cb.title = isAdmin() ? t("app.own_only_admin")
                                          : t("app.own_only", { owner: d.owner });
    cb.addEventListener("change", () => {
      cb.checked ? selected.add(docKey(d)) : selected.delete(docKey(d));
      updateDeleteButton();
    });
    const txt = document.createElement("span");
    txt.textContent = d.kind === "repo"
      ? t("app.doc_repo", { source: d.source, lang: d.language ? " · " + d.language : "", chunks: d.chunks, owner: d.owner })
      : t("app.doc_file", { source: d.source, chunks: d.chunks, owner: d.owner });
    li.append(cb, txt);
    list.appendChild(li);
  }
  updateDeleteButton();
}

document.getElementById("doc-select-all").addEventListener("change", (e) => {
  for (const d of docs[activeTab].filter(isMine)) e.target.checked ? selected.add(docKey(d)) : selected.delete(docKey(d));
  renderDocuments();
});

// Elimina lo marcado: pide confirmacion (no se puede deshacer) y muestra el resumen.
async function deleteSelected() {
  const items = [...selected].map((k) => { const [kind, source] = k.split("\u0001"); return { kind, source }; });
  if (!items.length) return;
  const names = items.map((i) => (i.kind === "repo" ? "[repo] " : "") + i.source).join("\n");
  const others = isAdmin() ? [...docs.public, ...docs.private].filter((d) => selected.has(docKey(d)) && d.owner !== ADMIN).length : 0;
  const warn = others ? "\n\n" + t("app.delete_others_warn", { n: others }) : "";
  if (!confirm(t("app.confirm_delete", { n: items.length, names, warn }))) return;
  const status = document.getElementById("doc-status");
  const btn = document.getElementById("doc-delete");
  btn.disabled = true;
  status.className = "doc-status"; status.textContent = t("app.deleting");
  try {
    const { results } = await apiJson("/documents/delete", {
      method: "POST", headers: { "Content-Type": "application/json", ...adminHeaders() },
      body: JSON.stringify({ items, user_id: currentUser() }),
    });
    const ok = results.filter((r) => !r.error), bad = results.filter((r) => r.error);
    const sum = (k) => ok.reduce((n, r) => n + (r[k] || 0), 0);
    status.replaceChildren();
    const line = (cls, text) => { const p = document.createElement("div"); p.className = cls; p.textContent = text; status.appendChild(p); };
    if (ok.length) line("ok", t("app.deleted", { n: ok.length, c: sum("chunks_deleted"), e: sum("entities_deleted"), r: sum("edges_removed") }));
    bad.forEach((r) => line("error", `${r.source}: ${r.error}`));
  } catch (err) {
    status.className = "doc-status error"; status.textContent = t("app.error", { m: err.message });
  }
  selected.clear();
  loadDocuments(); loadStatus(); loadOverviewGraph(); loadUsers();
}
document.getElementById("doc-delete").addEventListener("click", deleteSelected);

async function loadDocuments() {
  try {
    const res = await fetch("/documents?user_id=" + encodeURIComponent(currentUser()));
    docs = await res.json();
    if (!res.ok) throw new Error(docs.detail || res.statusText);
  } catch (err) {
    console.error("loadDocuments:", err);
    docs = { public: [], private: [] };
  }
  const present = new Set([...docs.public, ...docs.private].map(docKey));
  for (const k of [...selected]) if (!present.has(k)) selected.delete(k);
  renderDocuments();
}

document.querySelectorAll(".tab").forEach((tab) =>
  tab.addEventListener("click", () => {
    activeTab = tab.dataset.tab;
    document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === tab));
    renderDocuments();
  })
);

// Utilidad: agrega un mensaje al cuadro de chat.
// Etiqueta de ORIGEN de cada respuesta (debe quedar claro si viene de dentro o de fuera).
// Valor: [clave i18n de la etiqueta, clase CSS]. La etiqueta se resuelve con t() al pintarla.
const ORIGINS = {
  internal: ["app.origin_internal", "o-internal"],
  partial: ["app.origin_partial", "o-partial"],
  none: ["app.origin_none", "o-none"],
  external: ["app.origin_external", "o-external"],
  memory: ["app.origin_memory", "o-memory"],
};
// Quita la primera linea si es una etiqueta de origen entre corchetes, p. ej. "[Conocimiento interno]".
// Las etiquetas que escribe el SERVIDOR en el texto de la respuesta estan en español (dato, no UI): por eso
// esta expresion regular no se traduce. Las citas [fuente · pág. N] del cuerpo no se tocan.
const ORIGIN_TAG_RE = /^\s*\[(Conocimiento interno|Interno · parcial|Sin información interna|Fuente externa[^\]]*|Memoria de conversaciones[^\]]*)\]\s*/;
function stripOriginTag(text) { return (text || "").replace(ORIGIN_TAG_RE, ""); }
function addMessage(role, text, memory = null, documents = null, origin = "") {
  // Devuelve el div creado (para poder asociarle su flujo).
  const box = document.getElementById("chat-box");
  const div = document.createElement("div");
  div.className = "msg " + role;
  // Flags explicitos segun el tipo de memoria que aporto contexto:
  //  - stm: lo dicho antes en ESTA conversacion (memoria a corto plazo)
  //  - episodic/semantic: recuerdos consolidados de conversaciones pasadas
  if (memory) {
    const flags = [
      ["stm", t("app.mem_stm")],
      ["episodic", t("app.mem_episodic")],
      ["semantic", t("app.mem_semantic")],
    ];
    const wrap = document.createElement("div");
    for (const [key, label] of flags) {
      if (!memory[key]) continue;
      const tag = document.createElement("span");
      tag.className = "mem-flag " + key;
      tag.textContent = `${label}: ${memory[key]}`;
      wrap.appendChild(tag);
    }
    if (wrap.children.length) div.appendChild(wrap);
  }
  // Flag de origen: fragmentos recuperados de la BBDD (Atlas Vector Search).
  if (documents !== null) {
    let wrap = div.querySelector("div") || div.appendChild(document.createElement("div"));
    const tag = document.createElement("span");
    if (documents > 0) {
      tag.className = "mem-flag db";
      tag.textContent = t("app.db_frags", { n: documents });
    } else if (!wrap.children.length) {
      tag.className = "mem-flag llm";
      tag.textContent = t("app.llm_only");
    }
    if (tag.className) wrap.appendChild(tag);
  }
  if (ORIGINS[origin]) {
    const o = document.createElement("span");
    o.className = "origin-badge " + ORIGINS[origin][1];
    o.textContent = t(ORIGINS[origin][0]);
    div.prepend(o);
  }
  const body = document.createElement("div");
  // La etiqueta de origen ya aparece como icono: se quita la linea de texto repetida (solo la primera linea).
  body.textContent = ORIGINS[origin] ? stripOriginTag(text) : text;
  div.appendChild(body);
  box.appendChild(div);
  box.scrollTop = box.scrollHeight; // auto-scroll hacia abajo
  return div;
}

// --- Boton de Memoria (ON/OFF) ---
const memoryToggle = document.getElementById("memory-toggle");
memoryToggle.addEventListener("click", () => {
  if (!memoryAvailable) return; // si no hay memoria, no se puede alternar
  useMemory = !useMemory;
  memoryToggle.textContent = useMemory ? t("app.mem_on") : t("app.mem_off");
  memoryToggle.setAttribute("aria-pressed", useMemory);
});

// Al cargar, preguntamos al backend si la memoria esta configurada.
// Si no lo esta, desactivamos el boton (queda en gris) y el chat va sin memoria.
async function initMemoryToggle() {
  try {
    const res = await fetch("/config");
    const data = await res.json();
    memoryAvailable = data.memory_available === true;
  } catch (err) {
    memoryAvailable = false;
  }

  if (!memoryAvailable) {
    useMemory = false;
    memoryToggle.disabled = true;
    memoryToggle.textContent = t("app.mem_na");
    memoryToggle.setAttribute("aria-pressed", "false");
  }
}
initMemoryToggle();

// --- Chat ---
document.getElementById("chat-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const input = document.getElementById("message-input");
  const question = input.value.trim();
  if (!question) return;

  userBubble = addMessage("user", question);
  input.value = "";

  resetFlow();
  stepsSeen = {};
  window.__streaming = true;      // mientras se responde, un cambio de idioma no debe repintar el hilo
  try {
    const res = await fetch("/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: question,
        thread_id: threadId,
        user_id: currentUser(),
        use_memory: useMemory, // envia el estado del toggle
        facets: cfSelected(),  // facetas elegidas bajo la caja (vacio = sin filtro manual)
      }),
    });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.statusText);

    // El servidor envia una linea JSON por evento: la leemos segun llega.
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop(); // la ultima puede estar incompleta
      for (const line of lines) {
        if (line.trim()) handleEvent(JSON.parse(line));
      }
    }
  } catch (err) {
    addMessage("assistant", t("app.error", { m: err.message }));
  } finally {
    window.__streaming = false;
  }
});

// --- Panel "Flujo de la peticion" ---
const ICONS = { running: "", done: "✓", error: "!", skipped: "–" };

// Tokens del turno mostrado: total + desglose por llamada al LLM.
function showTokens(tokens, steps) {
  const box = document.getElementById("token-box");
  if (!tokens || !tokens.total) {
    box.innerHTML = `<span class="status">${t("app.tokens_none")}</span>`;
    return;
  }
  const row = (k, v, cls = "") => `<div class="row ${cls}"><span>${k}</span><span>${v}</span></div>`;
  let html = "";
  for (const st of steps || []) {
    if (st.tokens) html += row(st.label.replace(/^LLM · /, ""), `${st.tokens.prompt} → ${st.tokens.completion}`);
  }
  html += row(t("app.tok_input"), tokens.prompt) + row(t("app.tok_output"), tokens.completion) + row(t("app.tok_total"), tokens.total, "total");
  box.innerHTML = html;
}

// Fragmentos recuperados y COMO se encontraron: por significado (vector), por palabras (BM25) o por ambos.
function showChunks(chunks) {
  const box = document.getElementById("chunks-box");
  box.replaceChildren();
  if (!chunks || !chunks.length) return;
  const det = document.createElement("details"); det.open = true;
  const sum = document.createElement("summary"); sum.textContent = t("app.chunks_found", { n: chunks.length }); det.appendChild(sum);
  for (const c of chunks) {
    const row = document.createElement("div"); row.className = "chunk";
    const head = document.createElement("div"); head.className = "chunk-head";
    const name = document.createElement("span"); name.className = "chunk-src";
    name.textContent = `${c.source}${c.page ? " · pág. " + c.page : ""}`; head.appendChild(name);
    for (const m of c.found_by || []) {
      const b = document.createElement("span"); b.className = "tag " + m;
      b.textContent = (m === "bm25" ? "BM25" : "vector") + (c.ranks && c.ranks[m] ? " #" + c.ranks[m] : "");
      head.appendChild(b);
    }
    const sc = document.createElement("span"); sc.className = "chunk-score"; sc.textContent = c.score; head.appendChild(sc);
    row.appendChild(head);
    const txt = document.createElement("div"); txt.className = "chunk-text"; txt.textContent = (c.text || "").replace(/\s+/g, " "); row.appendChild(txt);
    det.appendChild(row);
  }
  box.appendChild(det);
}

function resetFlow() {
  document.getElementById("flow-steps").innerHTML = "";
  document.getElementById("flow-summary").innerHTML = "";
  document.getElementById("flow-empty").style.display = "none";
  document.getElementById("token-box").innerHTML = `<span class="status">${t("app.no_data")}</span>`;
  document.getElementById("chunks-box").replaceChildren();
}

// Crea o actualiza el paso con ese id (running -> done/error/skipped).
function updateStep(ev) {
  const list = document.getElementById("flow-steps");
  let li = document.getElementById("step-" + ev.id);
  if (!li) {
    li = document.createElement("li");
    li.id = "step-" + ev.id;
    list.appendChild(li);
  }
  li.className = ev.status;
  li.innerHTML = "";
  const dot = document.createElement("span");
  dot.className = "dot";
  dot.textContent = ICONS[ev.status] || "";
  const title = document.createElement("div");
  title.className = "title";
  title.textContent = ev.label;
  if (ev.ms !== undefined) {
    const ms = document.createElement("span");
    ms.className = "ms";
    ms.textContent = ev.ms + " ms";
    title.appendChild(ms);
  }
  li.append(dot, title);
  if (ev.detail) {
    const d = document.createElement("div");
    d.className = "detail";
    d.textContent = ev.detail;
    li.appendChild(d);
  }
}

// Resumen del ORIGEN de la respuesta (memoria / BBDD / solo LLM).
function showOrigin(memory, documents) {
  const fromMemory = memory.stm + memory.episodic + memory.semantic > 0;
  const parts = [];
  if (fromMemory) parts.push(t("app.src_mem"));
  if (documents > 0) parts.push(t("app.src_db"));
  const el = document.createElement("div");
  el.className = "origin";
  el.textContent = t("app.origin_ctx", { src: parts.length ? parts.join(" + ") : t("app.src_llm") });
  document.getElementById("flow-summary").appendChild(el);
}

// Facetas que filtraron la busqueda (modo graph_first): que valores salieron del grafo.
function showFacets(ff) {
  if (!ff) return;
  const el = document.createElement("div");
  el.className = "origin";
  const vals = Object.entries(ff.values || {}).map(([k, v]) => `${k}: ${v.slice(0, 6).join(", ")}${v.length > 6 ? "…" : ""}`).join(" · ");
  el.textContent = t("app.facet_filter", { f: vals || t("app.facet_none") }) + (ff.fallback ? t("app.facet_fallback") : "");
  document.getElementById("flow-summary").appendChild(el);
}

// Burbuja de la pregunta en curso: al terminar le asociamos su flow_id.
let userBubble = null;

// Hace clicable una pregunta para ver su flujo en el panel derecho.
function attachFlow(bubble, flowId) {
  bubble.classList.add("has-flow");
  bubble.title = t("app.flow_hover");
  bubble.addEventListener("click", () => showFlow(flowId, bubble));
}

// --- Historial de sesiones (hilos), panel izquierdo ---
const currentThread = () => threadId;

async function loadSessions() {
  const list = document.getElementById("session-list");
  let sessions = [];
  try {
    const res = await fetch("/threads?user_id=" + encodeURIComponent(currentUser()));
    sessions = await res.json();
  } catch (err) {}
  list.innerHTML = "";
  if (!sessions.length) {
    const li = document.createElement("li");
    li.className = "empty";
    li.textContent = t("app.no_sessions");
    list.appendChild(li);
    return;
  }
  for (const s of sessions) {
    const li = document.createElement("li");
    // Etiqueta: usuario_hilo_fecha (la primera pregunta va en el tooltip).
    const fecha = new Date(s.first).toLocaleDateString("sv-SE"); // AAAA-MM-DD
    li.textContent = `${currentUser()}_${s.thread_id}_${fecha}`;
    li.title = t("app.questions_tip", { title: s.title, n: s.count });
    li.classList.toggle("active", s.thread_id === currentThread());
    li.addEventListener("click", () => openThread(s.thread_id));
    list.appendChild(li);
  }
}

// Carga los mensajes de un hilo en el chat (y fija el hilo activo).
async function openThread(id) {
  threadId = id;
  saveIds();
  document.getElementById("chat-box").innerHTML = "";
  resetFlow();
  document.getElementById("flow-empty").style.display = "";
  try {
    const res = await fetch(`/threads/${encodeURIComponent(id)}?user_id=` + encodeURIComponent(currentUser()));
    const msgs = await res.json();
    for (const m of msgs) {
      attachFlow(addMessage("user", m.question), m.id);
      addMessage("assistant", m.reply || t("app.resp_not_saved"), m.memory, m.documents, m.origin);
    }
  } catch (err) {}
  loadSessions();
}

document.getElementById("new-session").addEventListener("click", () => {
  openThread(newThreadId());
});

// Pinchar una pregunta -> carga su flujo guardado y lo pinta a la derecha.
async function showFlow(flowId, bubble) {
  document.querySelectorAll(".msg.user.selected").forEach((b) => b.classList.remove("selected"));
  bubble.classList.add("selected");
  try {
    const res = await fetch(`/flows/${flowId}?user_id=` + encodeURIComponent(currentUser()));
    if (!res.ok) throw new Error(t("app.flow_not_found"));
    const flow = await res.json();
    resetFlow();
    flow.steps.forEach(updateStep);
    showOrigin(flow.memory, flow.documents);
    showFacets(flow.facet_filter);
    showTokens(flow.tokens, flow.steps);
    showChunks(flow.chunks);
    showChatGraph(flow.graph);
  } catch (err) {
    resetFlow();
    document.getElementById("flow-summary").textContent = t("app.error", { m: err.message });
  }
}

let stepsSeen = {}; // ultimo estado de cada paso del turno en curso

function handleEvent(ev) {
  if (ev.type === "step") { updateStep(ev); stepsSeen[ev.id] = ev; }
  else if (ev.type === "result") {
    addMessage("assistant", ev.reply, ev.memory, ev.documents, ev.origin);
    showOrigin(ev.memory, ev.documents);
    showFacets(ev.facet_filter);
    showTokens(ev.tokens, Object.values(stepsSeen));
    showChunks(ev.chunks);
    showChatGraph(ev.graph);
    if (ev.flow_id && userBubble) {
      attachFlow(userBubble, ev.flow_id);
      userBubble.classList.add("selected");
    }
    loadSessions(); // refresca el historial (nueva sesion / orden)
  } else if (ev.type === "error") {
    addMessage("assistant", t("app.error", { m: ev.message }));
  }
}

// Carga inicial: documentos, historial y mensajes del hilo activo.
loadDocuments();
loadChatFacets();
openThread(currentThread());



// ====================== Pestanas (Chat / Configuracion) ======================
function showView(name) {
  document.body.dataset.view = name;
  document.getElementById("view-chat").hidden = name !== "chat";
  document.getElementById("view-config").hidden = name !== "config";
  document.getElementById("view-graph").hidden = name !== "graph";
  document.getElementById("view-explain").hidden = name !== "explain";
  document.getElementById("view-autoembed").hidden = name !== "autoembed";
  document.getElementById("view-ontology").hidden = name !== "ontology";
  document.body.classList.toggle("ontology-active", name === "ontology");
  if (name === "ontology") loadOntology();
  document.body.classList.toggle("autoembed-active", name === "autoembed");
  if (name === "autoembed") loadAutoembed();
  document.body.classList.toggle("explain-active", name === "explain");
  if (name === "explain") loadExplain();
  document.querySelectorAll(".main-tabs button").forEach((b) => b.classList.toggle("active", b.dataset.view === name));
  localStorage.setItem("view", name);
  if (name === "chat") loadChatFacets();
  if (name === "config") { loadStatus(); loadFacets(); }
  if (name === "graph" && !document.getElementById("gv-svg").childElementCount) loadOverviewGraph();
}
document.querySelectorAll(".main-tabs button").forEach((b) => b.addEventListener("click", () => showView(b.dataset.view)));

// ====================== Configuracion ======================
let cfg = null;
const $ = (id) => document.getElementById(id);
const radio = (name) => document.querySelector(`input[name=${name}]:checked`).value;
async function apiJson(url, opts) {
  const res = await fetch(url, opts);
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || res.statusText);
  return data;
}

function fillEmbeddingSelect() {
  const s = radio("strategy");
  const sel = $("emb-model");
  sel.replaceChildren();
  for (const m of cfg.options.embedding_models[s]) sel.add(new Option(m, m));
  sel.value = cfg.embedding[s];
  $("emb-strategy-name").textContent = s;
  $("emb-help").textContent = s === "auto_embed" ? t("app.emb_auto") : t("app.emb_app");
}

function updateChunkControls() {
  const auto = radio("strategy") === "auto_embed";
  const [lo, hi] = cfg.options.chunk_size_range;
  const size = $("chunk-size"), ov = $("chunk-overlap");
  size.min = lo; size.max = hi;
  size.disabled = ov.disabled = !auto;
  if (!auto) {
    const [fs, fo] = cfg.options.fixed_chunk;
    size.value = fs; ov.value = fo;
    $("chunk-help").textContent = t("app.chunk_fixed");
  } else {
    $("chunk-help").textContent = t("app.chunk_auto");
  }
  ov.max = Math.floor(Number(size.value) / 2) - 1;
  if (Number(ov.value) > Number(ov.max)) ov.value = ov.max;
  $("chunk-size-val").textContent = size.value;
  $("chunk-overlap-val").textContent = ov.value;
}

function applyLlmVisibility() {
  const same = $("llm-same").checked;
  $("llm-graph").hidden = same;
  $("llm-chat-title").textContent = same ? t("app.llm_both") : t("app.llm_chat");
  $("prompt-graph-link").hidden = !same;      // con LLM distintos, el enlace del grafo va en su propio bloque
}

function fillConfigForm() {
  // Los limites de los deslizadores van ANTES que el valor: un range sin max recorta cualquier valor a 100.
  const [lo, hi] = cfg.options.chunk_size_range;
  $("chunk-size").min = lo; $("chunk-size").max = hi;
  $("chunk-overlap").min = 0; $("chunk-overlap").max = Math.floor(hi / 2);
  document.querySelector(`input[name=strategy][value=${cfg.ingest.strategy}]`).checked = true;
  document.querySelector(`input[name=mode][value=${cfg.retrieval.mode}]`).checked = true;
  document.querySelector(`input[name=search_mode][value=${cfg.retrieval.search_mode}]`).checked = true;
  updateSearchHelp();
  $("chunk-size").value = cfg.ingest.chunk_size;
  $("chunk-overlap").value = cfg.ingest.chunk_overlap;
  $("build-graph").checked = cfg.ingest.build_graph;
  $("top-k").value = cfg.retrieval.top_k;
  $("graph-depth").value = cfg.retrieval.graph_depth;
  $("llm-same").checked = cfg.llm.same_for_all;
  for (const r of ["chat", "graph"]) {
    $(r + "-base-url").value = cfg.llm[r].base_url;
    $(r + "-model").value = cfg.llm[r].model;
    $(r + "-api-key").placeholder = cfg.llm[r].has_key ? t("app.key_set") : t("app.key_none");
  }
  fillEmbeddingSelect(); updateChunkControls(); applyLlmVisibility();
}

async function loadSettings() {
  try { cfg = await apiJson("/settings"); fillConfigForm(); } catch (err) { $("settings-status").textContent = t("app.error", { m: err.message }); }
}

document.querySelectorAll("input[name=strategy]").forEach((r) => r.addEventListener("change", () => {
  if (radio("strategy") === "auto_embed") { $("chunk-size").value = cfg.ingest.chunk_size; $("chunk-overlap").value = cfg.ingest.chunk_overlap; }
  fillEmbeddingSelect(); updateChunkControls();
}));
// Textos de ayuda por modo de busqueda: funciones para resolver t() en el momento de uso.
const SEARCH_HELP = {
  hybrid: () => t("app.search_hybrid"),
  vector: () => t("app.search_vector"),
  bm25: () => t("app.search_bm25"),
};
function updateSearchHelp() { $("search-help").textContent = (SEARCH_HELP[radio("search_mode")] || (() => ""))(); }
document.querySelectorAll("input[name=search_mode]").forEach((r) => r.addEventListener("change", updateSearchHelp));
$("chunk-size").addEventListener("input", updateChunkControls);
$("chunk-overlap").addEventListener("input", updateChunkControls);
$("llm-same").addEventListener("change", applyLlmVisibility);

$("save-settings").addEventListener("click", async () => {
  const s = radio("strategy");
  const body = {
    ingest: { strategy: s, build_graph: $("build-graph").checked },
    embedding: { [s]: $("emb-model").value },
    llm: { same_for_all: $("llm-same").checked,
           chat: { base_url: $("chat-base-url").value.trim(), model: $("chat-model").value.trim() },
           graph: { base_url: $("graph-base-url").value.trim(), model: $("graph-model").value.trim() } },
    retrieval: { mode: radio("mode"), search_mode: radio("search_mode"), top_k: Number($("top-k").value), graph_depth: Number($("graph-depth").value) },
    llm_keys: { chat: $("chat-api-key").value, graph: $("graph-api-key").value },
  };
  if (s === "auto_embed") { body.ingest.chunk_size = Number($("chunk-size").value); body.ingest.chunk_overlap = Number($("chunk-overlap").value); }
  try {
    cfg = await apiJson("/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    $("chat-api-key").value = $("graph-api-key").value = ""; // la clave no se queda en el DOM
    fillConfigForm(); loadStatus();
    $("settings-status").textContent = t("app.saved");
  } catch (err) { $("settings-status").textContent = t("app.error", { m: err.message }); }
});

// ---- Fuentes: ficheros, carpeta y repos ----
function logIngest(data) {
  const log = $("ingest-log");
  const add = (cls, txt) => { const li = document.createElement("li"); li.className = cls; li.textContent = txt; log.appendChild(li); };
  for (const r of data.results) {
    add("ok", r.repo
      ? t("app.ing_repo", { repo: r.repo, entities: r.entities, docs: r.docs, chunks: r.chunks })
      : t("app.ing_file", { source: r.source, strategy: r.strategy, model: r.model, chunks: r.chunks, entities: r.entities }));
    (r.warnings || []).forEach((w) => add("warn", "⚠ " + w));
  }
  (data.skipped || []).forEach((f) => add("skip", t("app.ing_ignored", { f })));
  (data.errors || []).forEach((e) => add("error", `${e.file}: ${e.error}`));
}
// Lanza una ingesta en segundo plano y muestra su progreso (GET /jobs/{id}).
// Si se corta la conexion, se reintenta: el trabajo sigue en el servidor.
async function runIngest(_btn, url, opts) {
  const log = $("ingest-log");
  const line = (cls, text) => { const li = document.createElement("li"); li.className = cls; li.textContent = text; log.appendChild(li); return li; };
  log.replaceChildren();
  line("step", t("app.sending"));
  document.querySelectorAll("#view-config button").forEach((b) => (b.disabled = true));
  try {
    const { job_id } = await apiJson(url, opts);
    let job;
    for (;;) {
      await new Promise((r) => setTimeout(r, 2000));
      try {
        job = await apiJson("/jobs/" + job_id);
      } catch (err) {
        if (!(err instanceof TypeError)) throw err;          // error de red: reintentamos
        line("warn", t("app.reconnecting"));
        continue;
      }
      log.replaceChildren();
      const details = document.createElement("details"); details.open = true;
      details.appendChild(Object.assign(document.createElement("summary"), { textContent: t("app.progress", { s: job.status === "running" ? t("app.job_running") : job.status }) }));
      const pre = document.createElement("pre"); pre.className = "job-log"; pre.textContent = job.log.join("\n");
      details.appendChild(pre); log.appendChild(details);
      pre.scrollTop = pre.scrollHeight;
      if (job.status !== "running") break;
    }
    if (job.status === "error") throw new Error(job.error);
    const done = job.result || { results: [], errors: [] };
    if (job.status === "done") { line("ok", t("app.completed")); }
    logIngest(done);
  } catch (err) {
    line("error", t("app.error", { m: err.message || err }));
  }
  document.querySelectorAll("#view-config button").forEach((b) => (b.disabled = false));
  loadDocuments(); loadStatus(); loadOverviewGraph(); loadUsers();
}
$("ingest-files").addEventListener("click", () => {
  const fd = new FormData();
  const files = [...$("files-input").files, ...$("folder-input").files];
  if (!files.length) return;
  // webkitRelativePath: el navegador sube todos los ficheros de la carpeta.
  files.forEach((f) => fd.append("files", f, f.webkitRelativePath || f.name));
  fd.append("user_id", currentUser()); fd.append("visibility", visibility);
  runIngest($("ingest-files"), "/ingest/files", { method: "POST", body: fd, headers: adminHeaders() });
});
$("ingest-github").addEventListener("click", () => {
  const urls = $("repo-urls").value.split("\n").map((u) => u.trim()).filter(Boolean);
  if (!urls.length) return;
  runIngest($("ingest-github"), "/ingest/github", { method: "POST", headers: { "Content-Type": "application/json", ...adminHeaders() },
    body: JSON.stringify({ urls, user_id: currentUser(), visibility }) });
});

// ---- Estado de Atlas ----
async function loadStatus() {
  const box = $("status-box");
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
  box.replaceChildren();
  try {
    const st = await apiJson("/status");
    // Indices de busqueda
    box.appendChild(el("h3", "", t("app.idx_title")));
    if (st.indexes.length) {
      const t_ = el("table", "status-table"); const head = t_.createTHead().insertRow();
      [t("app.col_collection"), t("app.col_index"), t("app.col_type"), t("app.col_status"), t("app.col_queryable")].forEach((c) => head.appendChild(el("th", "", c)));
      const body = t_.createTBody();
      for (const i of st.indexes) {
        const r = body.insertRow();
        r.appendChild(el("td", "", i.collection)); r.appendChild(el("td", "mono", i.name)); r.appendChild(el("td", "", i.type));
        const td = el("td"); td.appendChild(el("span", "pill " + (i.status === "READY" ? "ok" : "wait"), i.status || "?")); r.appendChild(td);
        r.appendChild(el("td", i.queryable ? "yes" : "no", i.queryable ? "✓" : "✗"));
      }
      box.appendChild(t_);
    } else box.appendChild(el("p", "status", t("app.no_indexes")));
    // Recuentos
    box.appendChild(el("h3", "", t("app.content")));
    const tiles = el("div", "tiles");
    for (const [k, v] of Object.entries(st.counts)) { const tile = el("div", "tile"); tile.appendChild(el("b", "", String(v))); tile.appendChild(el("span", "", k)); tiles.appendChild(tile); }
    box.appendChild(tiles);
    if (st.error) box.appendChild(el("p", "warn", t("app.error", { m: st.error })));
  } catch (err) { box.appendChild(el("p", "warn", t("app.error", { m: err.message }))); }
}
$("refresh-status").addEventListener("click", loadStatus);

loadSettings();
showView(localStorage.getItem("view") || "chat");

// (Pop-ups de prompts: ver prompts.js)
