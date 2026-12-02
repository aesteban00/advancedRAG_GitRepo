/* prompts.js - pop-ups con los prompts de los LLM de chat y de grafo (Configuracion -> Modelos).
   Todos pueden VERLOS; solo el administrador puede editarlos o restaurarlos. Se guardan en MongoDB (coleccion
   app_prompts); si no hay edicion, vale el texto del codigo. Funciones con prefijo "pe" (son globales). */
let PE_LLM = "chat";
const peEl = (tag, cls, text) => Object.assign(document.createElement(tag), { className: cls || "", textContent: text ?? "" });
const peModal = () => document.getElementById("prompt-modal");

async function peCall(url, opts = {}) {
  const res = await fetch(url, { ...opts, headers: { "Content-Type": "application/json", ...adminHeaders(), ...(opts.headers || {}) } });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : res.statusText);
  return data;
}

async function peOpen(llm, e) {
  if (e) e.preventDefault();
  PE_LLM = llm;
  document.getElementById("prompt-title").textContent = llm === "chat" ? "Prompts del LLM de chat" : "Prompts del LLM de grafo";
  peModal().hidden = false;
  await peRender();
  document.getElementById("prompt-close").focus();
}

async function peRender() {
  const body = document.getElementById("prompt-body");
  body.replaceChildren(peEl("p", "status", "Cargando…"));
  try {
    const v = await peCall("/prompts?llm=" + PE_LLM);
    const admin = isAdmin();
    body.replaceChildren();
    body.appendChild(peEl("p", "status", admin
      ? "Modo administrador: puedes editar cada prompt. Los cambios se aplican a la siguiente pregunta" + (PE_LLM === "graph" ? " o ingesta." : ".")
      : "Solo lectura. Entra como administrador para editarlos."));
    v.prompts.forEach((p) => {
      const sec = peEl("div", "pe-sec");
      const h = peEl("h3", "", p.title);
      h.appendChild(peEl("span", "pe-badge" + (p.overridden ? " on" : ""), p.overridden ? "editado" : "por defecto"));
      sec.append(h, peEl("p", "status", p.hint));
      const ta = Object.assign(document.createElement("textarea"), { className: "pe-text", value: p.text, readOnly: !admin, spellcheck: false });
      sec.appendChild(ta);
      const msg = peEl("span", "pe-msg");
      if (admin) {
        const act = peEl("div", "pe-actions");
        const save = peEl("button", "btn primary", "Guardar");
        const reset = peEl("button", "btn", "Restaurar por defecto");
        reset.disabled = !p.overridden;
        save.type = reset.type = "button";
        save.addEventListener("click", async () => {
          try {
            const r = await peCall("/prompts/" + p.key, { method: "PUT", body: JSON.stringify({ text: ta.value, user_id: currentUser() }) });
            await peRender();
            const m = document.querySelector(`[data-pk="${p.key}"]`);
            if (m) { m.className = "pe-msg " + (r.warnings.length ? "warn" : "ok"); m.textContent = "Guardado." + (r.warnings.length ? " Avisos: " + r.warnings.join(" · ") : ""); }
          } catch (err) { msg.className = "pe-msg err"; msg.textContent = err.message; }
        });
        reset.addEventListener("click", async () => {
          if (!confirm("¿Restaurar el prompt por defecto del código? Se pierde lo editado.")) return;
          try { await peCall(`/prompts/${p.key}?user_id=${encodeURIComponent(currentUser())}`, { method: "DELETE" }); await peRender(); }
          catch (err) { msg.className = "pe-msg err"; msg.textContent = err.message; }
        });
        msg.dataset.pk = p.key;
        act.append(save, reset, msg);
        if (p.updated_by) act.appendChild(peEl("span", "status", `Última edición: ${p.updated_by}`));
        sec.appendChild(act);
      }
      body.appendChild(sec);
    });
    if (PE_LLM === "chat") body.appendChild(peEl("p", "status", `Etiquetas de origen: ${v.tags.join(" · ")}. Si el contexto interno no basta, el modelo termina con «${v.offer}»; un «sí» en el turno siguiente activa el prompt 2.`));
  } catch (err) { body.replaceChildren(peEl("p", "status", "Error: " + err.message)); }
}

const peClose = () => { peModal().hidden = true; };
document.getElementById("prompt-link").addEventListener("click", (e) => peOpen("chat", e));
document.getElementById("prompt-graph-link").addEventListener("click", (e) => peOpen("graph", e));
document.getElementById("prompt-graph-link2").addEventListener("click", (e) => peOpen("graph", e));
document.getElementById("prompt-close").addEventListener("click", peClose);
peModal().addEventListener("click", (e) => { if (e.target.id === "prompt-modal") peClose(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !peModal().hidden) peClose(); });
