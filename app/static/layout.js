/* layout.js - controles de la cabecera: idioma (en caliente), paneles laterales ocultables (franjas).
   (Las secciones del panel de flujo son <details> plegables: no necesitan JS.) */
(function () {
  // ---------- Idioma: el texto estatico se traduce al cargar y al cambiar (sin recargar la pagina) ----------
  translateStatic(document.body);
  applyI18n(document);
  document.querySelectorAll("[data-lang-btn]").forEach((b) =>
    b.addEventListener("click", () => setLang(b.dataset.langBtn)));

  // Al cambiar de idioma cada zona repinta su texto DINAMICO. Los datos (hilo, documentos, usuario) no se pierden:
  // viven en el servidor y en localStorage; solo se vuelven a pintar.
  const safe = (fn) => { try { const r = fn(); if (r && r.catch) r.catch(() => {}); } catch (e) { /* zona no cargada aun */ } };
  document.addEventListener("langchange", () => {
    safe(() => renderUserSelect());
    safe(() => loadDocuments());
    safe(() => { if (!window.__streaming) return openThread(threadId); });        // vuelve a pintar el hilo desde el servidor
    safe(() => { memoryToggle.textContent = !memoryAvailable ? t("app.mem_na") : (useMemory ? t("app.mem_on") : t("app.mem_off")); });
    safe(() => cfRender());                                                       // facetas del chat
    // Configuracion: solo se repintan los textos de ayuda (no se tocan los valores que el usuario esté editando).
    safe(() => { if (typeof cfg !== "undefined" && cfg) { updateSearchHelp(); updateChunkControls(); applyLlmVisibility(); } });
    safe(() => { if (!document.getElementById("view-config").hidden) { loadStatus(); loadFacets(); } });
    safe(() => { if (!document.getElementById("view-ontology").hidden) loadOntology(document.getElementById("ot-version").value); });
    safe(() => { if (!document.getElementById("view-explain").hidden) loadExplain(); });
    safe(() => { if (!document.getElementById("prompt-modal").hidden) peRender(); });
    safe(() => { if (!document.getElementById("view-graph").hidden) loadOverviewGraph(); });
  });

  // ---------- Paneles laterales ocultables: franja fina con icono (izquierda y derecha), en todas las pestañas ----------
  // Un mismo estado para cada lado en todas las pestañas (izquierdo: usuario/documentos; derecho: flujo en Chat, ficha en Grafo).
  const PANELS = [
    { btn: "toggle-left", key: "side_hidden", cls: "side-hidden", side: "left" },
    { btn: "toggle-right", key: "right_hidden", cls: "right-hidden", side: "right" },
  ];
  function applyPanels() {
    for (const p of PANELS) {
      const hidden = localStorage.getItem(p.key) === "1";
      document.body.classList.toggle(p.cls, hidden);
      const b = document.getElementById(p.btn);
      b.setAttribute("aria-pressed", String(!hidden));
      b.title = b.ariaLabel = t(`panel.${p.side}.${hidden ? "show" : "hide"}`);
    }
  }
  for (const p of PANELS) {
    document.getElementById(p.btn).addEventListener("click", () => {
      localStorage.setItem(p.key, localStorage.getItem(p.key) === "1" ? "0" : "1");
      applyPanels();
    });
  }
  document.addEventListener("langchange", applyPanels);   // los tooltips cambian de idioma
  applyPanels();
})();
