// Tema claro/oscuro compartido con el panel (misma preferencia: c9_panel_tema).
// Cargar en <head>, antes del contenido. Un botón con data-c9-tema cambia el tema.
(function(){
  var CLAVE = "c9_panel_tema", raiz = document.documentElement, guardado = null;
  try { guardado = localStorage.getItem(CLAVE); } catch(e){}
  if (guardado !== "claro" && guardado !== "oscuro") {
    guardado = window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches ? "oscuro" : "claro";
  }
  raiz.dataset.tema = guardado;

  var SOL = '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>';
  var LUNA = '<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5Z"/>';
  function pintar(){
    var oscuro = raiz.dataset.tema === "oscuro";
    document.querySelectorAll("[data-c9-tema]").forEach(function(b){
      b.innerHTML = '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
        (oscuro ? SOL : LUNA) + '</svg><span class="txt">' + (oscuro ? "Claro" : "Oscuro") + '</span>';
      b.setAttribute("aria-label", oscuro ? "Cambiar a tema claro" : "Cambiar a tema oscuro");
    });
  }
  document.addEventListener("click", function(e){
    if (!e.target.closest || !e.target.closest("[data-c9-tema]")) return;
    raiz.dataset.tema = raiz.dataset.tema === "oscuro" ? "claro" : "oscuro";
    try { localStorage.setItem(CLAVE, raiz.dataset.tema); } catch(err){}
    pintar();
  });
  // Si se cambia en el panel o en otro módulo abierto, se actualiza acá también.
  window.addEventListener("storage", function(e){
    if (e.key === CLAVE && (e.newValue === "claro" || e.newValue === "oscuro")) { raiz.dataset.tema = e.newValue; pintar(); }
  });
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", pintar); else pintar();
})();
