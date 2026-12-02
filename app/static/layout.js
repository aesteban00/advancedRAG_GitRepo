/* layout.js - controles de la cabecera y del panel izquierdo: idioma, ocultar panel izquierdo.
   (Las secciones del panel de flujo son <details> plegables: no necesitan JS.) */
(function () {
  // Idioma: el texto estatico del HTML se traduce al cargar; el cambio recarga (ver i18n.js).
  translateStatic(document.body);
  applyI18n(document);
  document.querySelectorAll("[data-lang-btn]").forEach((b) =>
    b.addEventListener("click", () => setLang(b.dataset.langBtn)));

  // Panel izquierdo (usuario, sesiones, documentos): ocultable. Se recuerda entre recargas.
  const SIDE_KEY = "side_hidden";
  const sideBtn = document.getElementById("side-toggle");
  function applySide() {
    const hidden = localStorage.getItem(SIDE_KEY) === "1";
    document.body.classList.toggle("side-hidden", hidden);
    sideBtn.setAttribute("aria-pressed", String(!hidden));
  }
  sideBtn.addEventListener("click", () => {
    localStorage.setItem(SIDE_KEY, localStorage.getItem(SIDE_KEY) === "1" ? "0" : "1");
    applySide();
  });
  applySide();
  // El boton solo tiene sentido en el Chat (las demas pestañas usan el panel izquierdo a su manera).
  const syncSideBtn = () => {
    const chat = !document.getElementById("view-chat").hidden;
    sideBtn.hidden = !chat;
  };
  document.querySelectorAll(".main-tabs button").forEach((b) => b.addEventListener("click", () => setTimeout(syncSideBtn, 0)));
  syncSideBtn();
})();
