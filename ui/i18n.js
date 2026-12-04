"use strict";
/* exported i18n */

// Textos de la interfaz en cada idioma. Los mensajes que nacen en Python
// (registro, errores, nombres de skins y ritmos) tienen su catálogo en i18n.py
// y llegan ya traducidos.
//
// El HTML estático se traduce con atributos (ver i18n.translatePage):
//   data-i18n="clave"             -> texto del elemento
//   data-i18n-title="clave"       -> atributo title
//   data-i18n-aria-label="clave"  -> atributo aria-label
//   data-i18n-placeholder="clave" -> atributo placeholder

const TRANSLATIONS = {
  es: {
    "language.label": "Idioma",
    "skin.label": "Skin de la app",

    "window.minimize": "Minimizar",
    "window.maximize": "Maximizar",
    "window.restore": "Restaurar",
    "window.close": "Cerrar",

    "zoom.out": "Reducir zoom (Ctrl -)",
    "zoom.in": "Aumentar zoom (Ctrl +)",
    "zoom.reset": "Restablecer zoom (Ctrl 0)",
    "zoom.level": "Zoom {percent}. Restablecer al {base}",

    "dialog.confirm": "Confirmación",
    "dialog.yes": "Sí",
    "dialog.no": "No",
    "dialog.ok": "OK",
    "dialog.error": "Error",
    "dialog.notice": "Aviso",

    "login.tokenLabel": "Introduce tu token de Discord o elige uno detectado:",
    "login.tokenPlaceholder": "Token de Discord",
    "login.submit": "Entrar",
    "login.accounts": "Tokens activos",
    "login.reloadAccounts": "Volver a buscar tokens",
    "login.accountList": "Cuentas detectadas",
    "login.loadingAccounts": "Cargando tokens...",
    "login.noAccounts": "No se encontró ningún token activo en el equipo.",
    "login.doubleClick": "Doble clic para entrar",

    "dms.title": "Lista de DMs",
    "dms.switch": "Servidores",
    "dms.deleteAllTip": "Borrar tus mensajes en todos los DMs",
    "dms.loading": "Cargando DMs...",
    "dms.loaded": "¡DMs cargados!",
    "dms.confirmDeleteOne": "Se borrarán todos tus mensajes con {name}. ¿Seguro?",
    "dms.confirmDeleteMany": "Se borrarán todos tus mensajes en los {count} DMs seleccionados. ¿Seguro?",
    "dms.confirmDeleteAll": "Se borrarán todos tus mensajes en todos los DMs. ¿Seguro?",

    "servers.title": "Lista de servidores",
    "servers.switch": "DMs",
    "servers.deleteAllTip": "Borrar tus mensajes en todos los servidores",
    "servers.loading": "Cargando servidores...",
    "servers.loaded": "¡Servidores cargados!",
    "servers.confirmDeleteOne":
      "Se borrarán todos tus mensajes en el servidor {name} (todos los canales e hilos). ¿Seguro?",
    "servers.confirmDeleteMany": "Se borrarán todos tus mensajes en los {count} servidores seleccionados. ¿Seguro?",
    "servers.confirmDeleteAll": "Se borrarán todos tus mensajes en TODOS los servidores en los que estás. ¿Seguro?",

    "main.switchTip": "Cambiar entre DMs y servidores",
    "main.search": "Buscar...",
    "main.searchLabel": "Buscar en la lista",
    "main.delete": "Borrar",
    "main.deleteTip": "Borra los elementos seleccionados (elige varios con Ctrl o Shift)",
    "main.deleteAll": "Borrar todo",
    "main.reload": "Recargar",
    "main.stop": "Detener",
    "main.pace": "Ritmo de borrado",
    "main.progress": "Progreso del borrado",
    "main.log": "Registro",
    "main.busy": "Espera a que termine el proceso actual (o pulsa Detener).",
    "main.selectSomething": "¡Selecciona al menos un DM o servidor!",
    "main.starting": "Espera, iniciando el proceso...",
  },

  en: {
    "language.label": "Language",
    "skin.label": "App skin",

    "window.minimize": "Minimize",
    "window.maximize": "Maximize",
    "window.restore": "Restore",
    "window.close": "Close",

    "zoom.out": "Zoom out (Ctrl -)",
    "zoom.in": "Zoom in (Ctrl +)",
    "zoom.reset": "Reset zoom (Ctrl 0)",
    "zoom.level": "Zoom {percent}. Reset to {base}",

    "dialog.confirm": "Confirmation",
    "dialog.yes": "Yes",
    "dialog.no": "No",
    "dialog.ok": "OK",
    "dialog.error": "Error",
    "dialog.notice": "Notice",

    "login.tokenLabel": "Enter your Discord token or pick a detected one:",
    "login.tokenPlaceholder": "Discord token",
    "login.submit": "Log in",
    "login.accounts": "Active tokens",
    "login.reloadAccounts": "Search for tokens again",
    "login.accountList": "Detected accounts",
    "login.loadingAccounts": "Loading tokens...",
    "login.noAccounts": "No active token was found on this computer.",
    "login.doubleClick": "Double-click to log in",

    "dms.title": "DM list",
    "dms.switch": "Servers",
    "dms.deleteAllTip": "Delete your messages in every DM",
    "dms.loading": "Loading DMs...",
    "dms.loaded": "DMs loaded!",
    "dms.confirmDeleteOne": "All your messages with {name} will be deleted. Are you sure?",
    "dms.confirmDeleteMany": "All your messages in the {count} selected DMs will be deleted. Are you sure?",
    "dms.confirmDeleteAll": "All your messages in every DM will be deleted. Are you sure?",

    "servers.title": "Server list",
    "servers.switch": "DMs",
    "servers.deleteAllTip": "Delete your messages in every server",
    "servers.loading": "Loading servers...",
    "servers.loaded": "Servers loaded!",
    "servers.confirmDeleteOne":
      "All your messages in the server {name} (every channel and thread) will be deleted. Are you sure?",
    "servers.confirmDeleteMany": "All your messages in the {count} selected servers will be deleted. Are you sure?",
    "servers.confirmDeleteAll": "All your messages in EVERY server you're in will be deleted. Are you sure?",

    "main.switchTip": "Switch between DMs and servers",
    "main.search": "Search...",
    "main.searchLabel": "Search the list",
    "main.delete": "Delete",
    "main.deleteTip": "Deletes the selected items (pick several with Ctrl or Shift)",
    "main.deleteAll": "Delete all",
    "main.reload": "Reload",
    "main.stop": "Stop",
    "main.pace": "Deletion pace",
    "main.progress": "Deletion progress",
    "main.log": "Log",
    "main.busy": "Wait for the current process to finish (or press Stop).",
    "main.selectSomething": "Select at least one DM or server!",
    "main.starting": "Please wait, starting the process...",
  },
};

// Atributo data-i18n-* -> atributo que rellena
const TRANSLATED_ATTRIBUTES = {
  "data-i18n-title": "title",
  "data-i18n-aria-label": "aria-label",
  "data-i18n-placeholder": "placeholder",
};

const i18n = {
  // Provisional hasta que Python diga el idioma guardado (suele coincidir:
  // WebView2 toma el idioma de Windows, igual que i18n.system_language()).
  language: navigator.language.startsWith("es") ? "es" : "en",

  /** Texto de `key` en el idioma actual, con sus {marcadores} sustituidos por `params`. */
  t(key, params = {}) {
    const template = TRANSLATIONS[this.language]?.[key];
    if (template === undefined) {
      console.warn(`Falta la traducción "${key}" (${this.language})`);
      return key;
    }
    return template.replace(/\{(\w+)\}/g, (marker, name) => (name in params ? String(params[name]) : marker));
  },

  /** Porcentaje con el formato del idioma: "100 %" en español, "100%" en inglés. */
  percent(ratio) {
    return new Intl.NumberFormat(this.language, { style: "percent", maximumFractionDigits: 0 }).format(ratio);
  },

  /** Traducir todo el HTML marcado con data-i18n y data-i18n-*. */
  translatePage() {
    for (const node of document.querySelectorAll("[data-i18n]")) {
      node.textContent = this.t(node.dataset.i18n);
    }
    for (const [source, target] of Object.entries(TRANSLATED_ATTRIBUTES)) {
      for (const node of document.querySelectorAll(`[${source}]`)) {
        node.setAttribute(target, this.t(node.getAttribute(source)));
      }
    }
  },
};
