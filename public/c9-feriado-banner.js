/**
 * c9-feriado-banner.js v1.1.0 — Banner de feriado en la barra superior
 * --------------------------------------------------------------------
 * Cuando la fecha activa del módulo coincide con un feriado nacional
 * cargado en CompensaDías, muestra un cartelito amarillo pulsante en
 * la barra superior. Si no es feriado, no muestra nada.
 *
 * Soporta varios layouts de barra superior:
 *   .topbar .brand   → Tape, Video, Sonido, Camara, Iluminacion
 *   .hdr             → Estudios_admin
 *   header           → fallback genérico
 *
 * Requiere: c9-rrhh.js cargado antes (con autenticación funcionando).
 *
 * Cómo incluirlo:
 *   <script src="c9-rrhh.js"></script>
 *   <script src="c9-feriado-banner.js"></script>
 *
 * No toca nada del HTML existente. Se auto-inyecta cuando el DOM está listo.
 */
(function () {
  'use strict';

  // === Estilos del banner ===
  const css = `
    .c9-feriado-banner {
      display: none;
      align-items: center;
      gap: 8px;
      padding: 6px 14px;
      margin-left: 12px;
      border-radius: 999px;
      background: linear-gradient(90deg, #fde68a 0%, #fbbf24 100%);
      color: #78350f;
      font-weight: 800;
      font-size: 13px;
      letter-spacing: 0.02em;
      border: 1px solid #f59e0b;
      box-shadow: 0 2px 4px rgba(245, 158, 11, 0.25);
      animation: c9FeriadoPulse 2.5s ease-in-out infinite;
      white-space: nowrap;
      max-width: 100%;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .c9-feriado-banner.visible { display: inline-flex; }
    @keyframes c9FeriadoPulse {
      0%, 100% { box-shadow: 0 2px 4px rgba(245, 158, 11, 0.25); }
      50%      { box-shadow: 0 2px 12px rgba(245, 158, 11, 0.55); }
    }
    .c9-feriado-banner .c9-feriado-icon { font-size: 16px; }
    .c9-feriado-banner .c9-feriado-label { text-transform: uppercase; }
    .c9-feriado-banner .c9-feriado-name { font-weight: 700; }
  `;

  function injectStyles() {
    if (document.getElementById('c9-feriado-banner-styles')) return;
    const style = document.createElement('style');
    style.id = 'c9-feriado-banner-styles';
    style.textContent = css;
    document.head.appendChild(style);
  }

  // === Inyección del banner en la barra superior ===
  function injectBanner() {
    if (document.getElementById('c9FeriadoBanner')) return document.getElementById('c9FeriadoBanner');

    // Buscar el contenedor de la barra superior — soporta varios layouts:
    //   .topbar .brand     (Tape, Video, Sonido, Camara, Iluminacion)
    //   .hdr               (Estudios_admin)
    //   header             (fallback genérico)
    const target =
      document.querySelector('.topbar .brand') ||
      document.querySelector('.hdr') ||
      document.querySelector('header');

    if (!target) {
      console.warn('[C9-Feriado] No se encontró barra superior para colgar el banner.');
      return null;
    }

    const banner = document.createElement('div');
    banner.id = 'c9FeriadoBanner';
    banner.className = 'c9-feriado-banner';
    banner.innerHTML = `
      <span class="c9-feriado-icon">🎉</span>
      <span class="c9-feriado-label">FERIADO —</span>
      <span class="c9-feriado-name"></span>
    `;
    target.appendChild(banner);
    return banner;
  }

  // === Lógica de chequeo de fecha ===
  async function checkFecha(fecha) {
    if (!window.C9RRHH || typeof C9RRHH.esFeriado !== 'function') {
      return; // c9-rrhh.js no cargado, salir silencioso
    }
    const banner = document.getElementById('c9FeriadoBanner') || injectBanner();
    if (!banner) return;

    try {
      const feriado = await C9RRHH.esFeriado(fecha);
      if (feriado && feriado.name) {
        banner.querySelector('.c9-feriado-name').textContent = feriado.name;
        banner.classList.add('visible');
        banner.title = `${feriado.date} — ${feriado.name}`;
      } else {
        banner.classList.remove('visible');
      }
    } catch (e) {
      console.warn('[C9-Feriado] Error consultando feriado:', e.message || e);
      banner.classList.remove('visible');
    }
  }

  // === Detectar la fecha activa del módulo ===
  function getCurrentFecha() {
    if (typeof window.state !== 'undefined' && window.state && window.state.fecha) {
      return window.state.fecha;
    }
    const candidatos = ['fFecha', 'fecha', 'f-fecha', 'fechaInput', 'inputFecha'];
    for (const id of candidatos) {
      const inp = document.getElementById(id);
      if (inp && inp.value) return inp.value;
    }
    const anyDate = document.querySelector('input[type="date"]');
    if (anyDate && anyDate.value) return anyDate.value;
    return null;
  }

  // === Engancharse a los cambios de fecha ===
  function bindListeners() {
    const idsFecha = ['fFecha', 'fecha', 'f-fecha', 'fechaInput', 'inputFecha'];
    idsFecha.forEach(id => {
      const inp = document.getElementById(id);
      if (inp && !inp.dataset.c9FeriadoBound) {
        inp.addEventListener('change', () => checkFecha(inp.value));
        inp.dataset.c9FeriadoBound = '1';
      }
    });

    if (typeof window.syncAllDates === 'function' && !window.syncAllDates.__c9Hooked) {
      const original = window.syncAllDates;
      window.syncAllDates = function (newFecha) {
        const result = original.apply(this, arguments);
        checkFecha(newFecha);
        return result;
      };
      window.syncAllDates.__c9Hooked = true;
    }

    document.querySelectorAll('input[type="date"]').forEach(inp => {
      if (!inp.dataset.c9FeriadoBound) {
        inp.addEventListener('change', () => checkFecha(inp.value));
        inp.dataset.c9FeriadoBound = '1';
      }
    });
  }

  // === Inicialización ===
  function init() {
    injectStyles();
    injectBanner();
    bindListeners();

    setTimeout(async () => {
      try {
        if (window.C9RRHH && typeof C9RRHH.ready === 'function') {
          await C9RRHH.ready();
        }
        const fecha = getCurrentFecha();
        if (fecha) checkFecha(fecha);
      } catch (e) { /* silencioso */ }
    }, 1500);

    setTimeout(bindListeners, 3000);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  // === API pública para debug ===
  window.C9FeriadoBanner = {
    check: checkFecha,
    refresh: () => {
      const f = getCurrentFecha();
      if (f) checkFecha(f);
    },
    _version: '1.1.0'
  };

  console.log('[C9-Feriado] Banner cargado v1.1.0. Probá: C9FeriadoBanner.refresh()');
})();
