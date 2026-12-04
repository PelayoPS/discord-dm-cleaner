"use strict";

// Interfaz de Discord Evil. Toda la lógica de red vive en Python (bridge.py);
// aquí solo se pinta y se llama a `api.<método>()`, que devuelve una Promise.
// Lo que pasa en segundo plano (registro, progreso...) se recoge con pollEvents.
// Los textos salen de i18n.js (`i18n.t`); los de cada modo, de "dms.*" y "servers.*".

const $ = (id) => document.getElementById(id);
const t = (key, params) => i18n.t(key, params);
let api = null;   // window.pywebview.api, disponible tras "pywebviewready"

const MAX_LOG_LINES = 500;          // miles de líneas ralentizan la interfaz
const POLL_INTERVAL_MS = 120;
const LOADED_LABEL_MS = 2000;

// ---------------------------------------------------------------------------
// Utilidades de DOM
// ---------------------------------------------------------------------------
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

/** Avatar: una imagen, un icono de grupo (2-4 imágenes) o la inicial del nombre. */
function avatarElement(avatars, name, large = false) {
  const box = el("span", `avatar n${avatars.length}${large ? " large" : ""}`);
  const showInitial = () => {
    box.className = `avatar n0${large ? " large" : ""}`;
    box.textContent = (name || "?").trim().charAt(0).toUpperCase() || "?";
  };
  if (!avatars.length) {
    showInitial();
    return box;
  }
  for (const { src, fallback } of avatars) {
    const img = el("img");
    img.alt = "";
    img.addEventListener("error", () => {
      if (fallback && img.src !== fallback) {
        img.src = fallback;
        return;
      }
      img.remove();
      if (!box.querySelector("img")) showInitial();
    });
    img.src = src;
    box.append(img);
  }
  return box;
}

function noticeItem(text) {
  return el("li", "item notice", text);
}

/** Rellenar un <select> con `options` ({value, label}) sin perder el valor elegido. */
function fillSelect(select, options) {
  const chosen = select.value;
  select.replaceChildren(...options.map(({ value, label }) => {
    const option = el("option", "", label);
    option.value = value;
    return option;
  }));
  if (chosen) select.value = chosen;
}

// ---------------------------------------------------------------------------
// Diálogo con el estilo de la app
// ---------------------------------------------------------------------------
const dialog = {
  /** Muestra el diálogo modal y resuelve con el valor del botón pulsado (o null). */
  open(title, message, buttons, danger = true) {
    const box = $("dialog");
    $("dialog-title").textContent = title;
    $("dialog-message").textContent = message;
    $("dialog-icon").hidden = !danger;
    $("dialog-buttons").replaceChildren(...buttons.map(({ label, value, primary }) => {
      const btn = el("button", primary ? "btn primary" : "btn", label);
      btn.value = String(value);
      btn.addEventListener("click", () => box.close(btn.value));
      if (primary) btn.autofocus = true;
      return btn;
    }));
    $("dialog-close-btn").onclick = () => box.close("");
    box.returnValue = "";
    box.showModal();   // Escape cierra con returnValue "" (= null)
    return new Promise((resolve) => {
      box.addEventListener("close", () => {
        const chosen = buttons.find(({ value }) => String(value) === box.returnValue);
        resolve(chosen ? chosen.value : null);
      }, { once: true });
    });
  },

  async confirm(message) {
    const answer = await this.open(t("dialog.confirm"), message, [
      { label: t("dialog.yes"), value: true, primary: true },
      { label: t("dialog.no"), value: false },
    ]);
    return answer === true;   // cerrar con la X o Escape equivale a "No"
  },

  info(title, message) {
    return this.open(title, message, [{ label: t("dialog.ok"), value: true, primary: true }]);
  },
};

// ---------------------------------------------------------------------------
// Ventana sin marco: barra de título, maximizar y redimensionar por los bordes
// ---------------------------------------------------------------------------
const windowChrome = {
  maximized: false,

  init() {
    $("minimize-btn").addEventListener("click", () => api.minimize());
    $("close-btn").addEventListener("click", () => api.close());
    $("maximize-btn").addEventListener("click", () => this.toggleMaximize());
    // Solo el doble clic en la barra en sí: dos clics rápidos en la lupa o en
    // un botón de título no deben maximizar la ventana.
    $("titlebar").addEventListener("dblclick", (e) => {
      const onControl = e.target.closest("button, select, label");
      if (document.body.dataset.view === "main" && !onControl) this.toggleMaximize();
    });
    for (const handle of document.querySelectorAll(".resize")) {
      handle.addEventListener("pointerdown", (e) => this.startResize(e, handle.dataset.edge));
    }
  },

  async toggleMaximize() {
    this.showMaximized(await api.toggle_maximize());
  },

  /** Maximizada no se redimensiona por los bordes (body.maximized los oculta). */
  showMaximized(maximized) {
    this.maximized = maximized;
    const button = $("maximize-btn");
    const label = t(maximized ? "window.restore" : "window.maximize");
    document.body.classList.toggle("maximized", maximized);
    button.querySelector("use").setAttribute("href", maximized ? "#i-restore" : "#i-maximize");
    button.setAttribute("aria-label", label);
    button.title = label;
  },

  relabel() {
    this.showMaximized(this.maximized);
  },

  /** Arrastrar un borde: se calcula el tamaño nuevo y Python mantiene fijo el lado opuesto. */
  startResize(event, edges) {
    event.preventDefault();
    const handle = event.currentTarget;
    handle.setPointerCapture(event.pointerId);
    const start = { x: event.screenX, y: event.screenY,
                    width: window.outerWidth, height: window.outerHeight };
    let pending = null;
    let inFlight = false;

    const sizeFor = (e) => {
      const dx = e.screenX - start.x;
      const dy = e.screenY - start.y;
      let { width, height } = start;
      if (edges.includes("e")) width += dx;
      if (edges.includes("w")) width -= dx;
      if (edges.includes("s")) height += dy;
      if (edges.includes("n")) height -= dy;
      const minimum = windowSize.mainMinimum();
      return { width: Math.max(width, minimum.width),
               height: Math.max(height, minimum.height) };
    };
    // Una sola petición en vuelo: si el ratón va más rápido que la ventana,
    // se descartan los tamaños intermedios y se aplica el último.
    const flush = async () => {
      if (inFlight || !pending) return;
      inFlight = true;
      const size = pending;
      pending = null;
      await api.resize_window(size.width, size.height, edges);
      inFlight = false;
      flush();
    };
    const onMove = (e) => { pending = sizeFor(e); flush(); };
    const onUp = () => {
      handle.removeEventListener("pointermove", onMove);
      handle.removeEventListener("pointerup", onUp);
    };
    handle.addEventListener("pointermove", onMove);
    handle.addEventListener("pointerup", onUp);
  },
};

// ---------------------------------------------------------------------------
// Skins
// ---------------------------------------------------------------------------
const skins = {
  families: {},

  init(active, available) {
    const select = $("skin-select");
    this.relabel(available);
    select.value = active;
    this.apply(active);
    select.addEventListener("change", async () => this.apply(await api.set_skin(select.value)));
  },

  /** `available`: [{slug, name, family}] con los nombres en el idioma actual. */
  relabel(available) {
    this.families = Object.fromEntries(available.map(({ slug, family }) => [slug, family]));
    fillSelect($("skin-select"), available.map(({ slug, name }) => ({ value: slug, label: name })));
  },

  /** El skin decide la paleta; la familia, la estructura (ver ui/skins/). */
  apply(slug) {
    document.body.dataset.skin = slug;
    document.body.dataset.family = this.families[slug];
  },
};

// ---------------------------------------------------------------------------
// Ritmo de borrado: cuánto se espera entre borrados (ver PACES en settings.py)
// ---------------------------------------------------------------------------
const pace = {
  descriptions: {},

  init(active, available) {
    const select = $("pace-select");
    this.relabel(available);
    this.show(active);
    select.addEventListener("change", async () => this.show(await api.set_pace(select.value)));
  },

  /** `available`: [{slug, name, description}] con los textos en el idioma actual. */
  relabel(available) {
    this.descriptions = Object.fromEntries(available.map(({ slug, description }) => [slug, description]));
    fillSelect($("pace-select"), available.map(({ slug, name }) => ({ value: slug, label: name })));
    this.show($("pace-select").value);
  },

  show(slug) {
    $("pace-select").value = slug;
    $("pace-hint").textContent = this.descriptions[slug];
  },

  /** El ritmo se fija al empezar un borrado: no se cambia a mitad. */
  setEnabled(enabled) {
    $("pace-select").disabled = !enabled;
  },
};

// ---------------------------------------------------------------------------
// Zoom de la interfaz (Ctrl + / Ctrl - / Ctrl 0, Ctrl + rueda o los botones)
// ---------------------------------------------------------------------------
const zoom = {
  level: 1,
  levels: [1],

  init(level, levels) {
    this.levels = levels;
    this.apply(level);
    $("zoom-in-btn").addEventListener("click", () => this.step(+1));
    $("zoom-out-btn").addEventListener("click", () => this.step(-1));
    $("zoom-reset-btn").addEventListener("click", () => this.set(1));
    document.addEventListener("keydown", (e) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey) return;
      const direction = this.directionForKey(e);
      if (direction === null) return;
      e.preventDefault();
      direction === 0 ? this.set(1) : this.step(direction);
    });
    window.addEventListener("wheel", (e) => {
      if (!e.ctrlKey) return;
      e.preventDefault();
      this.step(e.deltaY < 0 ? +1 : -1);
    }, { passive: false });
  },

  /** +1 acercar, -1 alejar, 0 restablecer, null si la tecla no es de zoom. */
  directionForKey(e) {
    if (e.key === "+" || e.key === "=" || e.code === "NumpadAdd") return +1;
    if (e.key === "-" || e.code === "NumpadSubtract") return -1;
    if (e.key === "0" || e.code === "Numpad0") return 0;
    return null;
  },

  step(direction) {
    const index = this.levels.indexOf(this.level);
    const next = this.levels[Math.min(this.levels.length - 1, Math.max(0, index + direction))];
    if (next !== this.level) this.set(next);
  },

  /** Aplicar ya (pulsaciones seguidas encadenan bien) y guardar en segundo plano. */
  set(level) {
    this.apply(level);
    api.set_zoom(level);
  },

  /** Escalar el contenido (.zoomable en app.css). La ventana no cambia de tamaño. */
  apply(level) {
    this.level = level;
    document.documentElement.style.setProperty("--zoom", level);
    const percent = i18n.percent(level);
    $("zoom-reset-btn").textContent = percent;
    $("zoom-reset-btn").setAttribute("aria-label", t("zoom.level", { percent, base: i18n.percent(1) }));
    $("zoom-out-btn").disabled = level <= this.levels[0];
    $("zoom-in-btn").disabled = level >= this.levels.at(-1);
  },

  relabel() {
    this.apply(this.level);
  },
};

// ---------------------------------------------------------------------------
// Idioma: la interfaz se traduce con i18n.js; Python traduce sus propios
// mensajes (ver i18n.py) y devuelve ya traducidos los nombres de skins y ritmos.
// ---------------------------------------------------------------------------
const language = {
  init(active, available) {
    const select = $("language-select");
    fillSelect(select, available.map(({ code, name }) => ({ value: code, label: name })));
    this.show(active);
    select.addEventListener("change", () => this.change(select.value));
  },

  async change(code) {
    const localized = await api.set_language(code);
    skins.relabel(localized.skins);
    pace.relabel(localized.paces);
    this.show(localized.language);
  },

  /** Poner la interfaz entera en el idioma `code`. Lo que ya está en el
      registro se queda como se escribió. */
  show(code) {
    i18n.language = code;
    document.documentElement.lang = code;
    $("language-select").value = code;
    $("language-flag").querySelector("use").setAttribute("href", `#flag-${code}`);
    i18n.translatePage();
    windowChrome.relabel();
    zoom.relabel();
    login.relabel();
    mainView.relabel();
  },
};

// ---------------------------------------------------------------------------
// Tamaño y posición de la ventana, en píxeles lógicos de pantalla. Los tamaños
// vienen de bridge.py y NO dependen del zoom: el zoom nunca redimensiona.
// ---------------------------------------------------------------------------
const windowSize = {
  loginWidth: 400,
  mainMin: { width: 1000, height: 700 },

  init(loginWidth, [mainWidth, mainHeight]) {
    this.loginWidth = loginWidth;
    this.mainMin = { width: mainWidth, height: mainHeight };
  },

  /** Área útil de la pantalla donde está la ventana (sin la barra de tareas). */
  workArea() {
    return { x: screen.availLeft ?? 0, y: screen.availTop ?? 0,
             width: screen.availWidth, height: screen.availHeight };
  },

  /** Tamaño mínimo legible de la ventana principal, sin pasarse de la pantalla. */
  mainMinimum() {
    const area = this.workArea();
    return { width: Math.min(this.mainMin.width, area.width),
             height: Math.min(this.mainMin.height, area.height) };
  },

  /** Poner la ventana a ese tamaño, centrada donde estaba y sin salirse de la pantalla. */
  place({ width, height }) {
    const area = this.workArea();
    const clamp = (value, min, max) => Math.min(Math.max(value, min), Math.max(min, max));
    const x = clamp(Math.round(window.screenX + (window.outerWidth - width) / 2),
                    area.x, area.x + area.width - width);
    const y = clamp(Math.round(window.screenY + (window.outerHeight - height) / 2),
                    area.y, area.y + area.height - height);
    return api.place_window(x, y, width, height);
  },

  openMain() {
    return this.place(this.mainMinimum());
  },

  /** Ajustar el alto de la ventana de login a su contenido. Se llama solo
      cuando cambia el contenido (abrir la lista, cargar cuentas), nunca al
      cambiar el zoom: con zoom, lo que no quepa hace scroll. */
  fitLogin() {
    // Una búsqueda de cuentas puede terminar después de entrar: ya no hay login que ajustar
    if (document.body.dataset.view !== "login") return Promise.resolve();
    // Lo que sobra o falta es la diferencia entre el hueco del login y su
    // contenido (ambos medidos ya con el zoom aplicado).
    const box = $("login-view").getBoundingClientRect().height;
    const content = $("login-content").getBoundingClientRect().height;
    const height = Math.ceil(window.outerHeight - box + content);
    return api.resize_window(this.loginWidth, Math.min(height, this.workArea().height), "se");
  },
};

// ---------------------------------------------------------------------------
// Login
// ---------------------------------------------------------------------------
const login = {
  accounts: null,     // cuentas detectadas; null hasta la primera búsqueda que funcione
  loading: false,

  init() {
    $("login-btn").addEventListener("click", () => this.submit($("token-input").value));
    $("token-input").addEventListener("keydown", (e) => {
      if (e.key === "Enter") this.submit($("token-input").value);
    });
    $("accounts-btn").addEventListener("click", () => this.toggleAccounts());
    $("reload-accounts-btn").addEventListener("click", () => this.loadAccounts());
    windowSize.fitLogin();
    $("token-input").focus();
  },

  toggleAccounts() {
    const open = $("account-list").hidden;
    $("account-list").hidden = !open;
    $("reload-accounts-btn").hidden = !open;
    $("accounts-btn").setAttribute("aria-pressed", String(open));
    windowSize.fitLogin();
    if (open && !this.accounts) this.loadAccounts();
  },

  async loadAccounts() {
    if (this.loading) return;
    this.loading = true;
    this.showLoadingNotice();
    $("reload-accounts-btn").disabled = true;
    windowSize.fitLogin();
    try {
      const result = await api.find_accounts();
      if (result.error) {
        $("account-list").replaceChildren(noticeItem(result.error));
      } else {
        this.accounts = result.accounts;
        this.renderAccounts();
      }
    } finally {
      this.loading = false;
      $("reload-accounts-btn").disabled = false;
      windowSize.fitLogin();
    }
  },

  showLoadingNotice() {
    $("account-list").replaceChildren(noticeItem(t("login.loadingAccounts")));
  },

  renderAccounts() {
    const list = $("account-list");
    if (!this.accounts.length) {
      list.replaceChildren(noticeItem(t("login.noAccounts")));
      return;
    }
    list.replaceChildren(...this.accounts.map((account) => {
      const item = el("li", "item");
      item.title = t("login.doubleClick");
      item.append(avatarElement([account.avatar], account.username, true),
                  el("span", "", account.username));
      item.addEventListener("dblclick", () => this.submit(account.token));
      return item;
    }));
  },

  /** Volver a pintar la lista en el idioma nuevo. Un error de la búsqueda se
      queda como lo escribió Python. El alto del login sigue al texto nuevo. */
  relabel() {
    if (this.loading) {
      this.showLoadingNotice();
    } else if (this.accounts) {
      this.renderAccounts();
    }
    windowSize.fitLogin();
  },

  async submit(token) {
    const error = await api.login(token);
    if (error) {
      dialog.info(t("dialog.error"), error);
      return;
    }
    // Primero cambiar de vista y luego agrandar la ventana, para que nada
    // ligado al login la vuelva a encoger por el camino.
    $("token-input").value = "";
    mainView.show();
    await windowSize.openMain();
  },
};

// ---------------------------------------------------------------------------
// Lista de DMs/servidores con selección múltiple (Ctrl/Shift)
// ---------------------------------------------------------------------------
const channelList = {
  items: [],          // [{id, name, avatars}] del modo actual
  selected: new Set(),
  anchorIndex: null,  // inicio del rango para Shift+clic

  render(items) {
    this.items = items;
    this.selected.clear();
    this.anchorIndex = null;
    $("channel-list").replaceChildren(...items.map((item, index) => {
      const li = el("li", "item");
      li.setAttribute("role", "option");
      li.setAttribute("aria-selected", "false");
      li.dataset.index = index;
      li.append(avatarElement(item.avatars, item.name), el("span", "", item.name));
      return li;
    }));
    this.filterRows($("search-input").value);
  },

  clear() {
    this.render([]);
  },

  rows() {
    return [...$("channel-list").children];
  },

  visibleRows() {
    return this.rows().filter((row) => !row.hidden);
  },

  init() {
    $("channel-list").addEventListener("click", (e) => {
      const row = e.target.closest(".item");
      if (row) this.onClick(row, e);
    });
    $("channel-list").addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a") {
        e.preventDefault();
        this.setSelection(this.visibleRows());
      }
    });
    $("search-input").addEventListener("input", (e) => this.search(e.target.value));
  },

  onClick(row, event) {
    const visible = this.visibleRows();
    if (event.shiftKey && this.anchorIndex !== null) {
      const anchorRow = this.rows()[this.anchorIndex];
      const [from, to] = [visible.indexOf(anchorRow), visible.indexOf(row)].sort((a, b) => a - b);
      if (from >= 0) {
        this.setSelection(visible.slice(from, to + 1));
        return;
      }
    }
    this.anchorIndex = Number(row.dataset.index);
    if (event.ctrlKey || event.metaKey) {
      this.toggle(row);
    } else {
      this.setSelection([row]);
    }
  },

  toggle(row) {
    const index = Number(row.dataset.index);
    const on = !this.selected.has(index);
    on ? this.selected.add(index) : this.selected.delete(index);
    row.setAttribute("aria-selected", String(on));
  },

  setSelection(rows) {
    this.selected = new Set(rows.map((row) => Number(row.dataset.index)));
    for (const row of this.rows()) {
      row.setAttribute("aria-selected", String(this.selected.has(Number(row.dataset.index))));
    }
  },

  /** Mostrar solo las filas cuyo nombre contiene `text`; no toca la selección. */
  filterRows(text) {
    const needle = text.toLowerCase();
    for (const row of this.rows()) {
      row.hidden = !this.items[row.dataset.index].name.toLowerCase().includes(needle);
    }
  },

  /** Al escribir en el buscador: filtrar y, si queda un único resultado, seleccionarlo. */
  search(text) {
    this.filterRows(text);
    const visible = this.visibleRows();
    if (text && visible.length === 1) this.setSelection(visible);
  },

  /** Elementos seleccionados que siguen visibles, como {id, name}. */
  selection() {
    return this.visibleRows()
      .filter((row) => this.selected.has(Number(row.dataset.index)))
      .map((row) => {
        const { id, name } = this.items[row.dataset.index];
        return { id, name };
      });
  },
};

// ---------------------------------------------------------------------------
// Registro y barra de progreso
// ---------------------------------------------------------------------------
const logView = {
  append(text) {
    const list = $("log-list");
    const atBottom = list.scrollHeight - list.scrollTop - list.clientHeight < 30;
    list.append(el("li", "item", text));
    while (list.childElementCount > MAX_LOG_LINES) list.firstElementChild.remove();
    if (atBottom) list.scrollTop = list.scrollHeight;
  },

  clear() {
    $("log-list").replaceChildren();
  },
};

const progress = {
  show() { $("progress").hidden = false; this.set(0, 1); },
  hide() { $("progress").hidden = true; },

  set(current, total) {
    const ratio = total > 0 ? Math.min(1, current / total) : 0;
    const percent = Math.round(ratio * 100);
    const bar = $("progress");
    bar.style.setProperty("--progress", ratio);
    bar.setAttribute("aria-valuemax", String(total));
    bar.setAttribute("aria-valuenow", String(Math.min(current, total)));
    $("progress-label").textContent = `${current} / ${total}  (${percent}%)`;
  },
};

// ---------------------------------------------------------------------------
// Ventana principal
// ---------------------------------------------------------------------------
const mainView = {
  mode: "dms",
  busy: false,
  listCache: {},       // modo -> última lista cargada, para cambiar al instante
  loadedTimer: null,

  init() {
    $("mode-btn").addEventListener("click", () => this.toggleMode());
    $("reload-btn").addEventListener("click", () => this.loadList());
    $("delete-btn").addEventListener("click", () => this.deleteSelected());
    $("delete-all-btn").addEventListener("click", () => this.deleteAll());
    $("stop-btn").addEventListener("click", () => {
      api.stop();
      $("stop-btn").disabled = true;
    });
  },

  show() {
    document.body.dataset.view = "main";
    $("login-view").hidden = true;
    $("main-view").hidden = false;
    $("skin-select").hidden = false;
    $("maximize-btn").hidden = false;
    this.applyMode();
    this.loadList();
  },

  /** Texto del modo actual ("dms.*" o "servers.*" en i18n.js). */
  modeText(key, params) {
    return t(`${this.mode}.${key}`, params);
  },

  applyMode() {
    $("list-title").textContent = this.modeText("title");
    $("mode-btn").textContent = this.modeText("switch");
    $("delete-all-btn").title = this.modeText("deleteAllTip");
  },

  relabel() {
    this.applyMode();
  },

  toggleMode() {
    if (this.busy) {
      logView.append(t("main.busy"));
      return;
    }
    this.mode = this.mode === "dms" ? "servers" : "dms";
    this.applyMode();
    $("search-input").value = "";
    if (this.listCache[this.mode]) {
      channelList.render(this.listCache[this.mode]);
    } else {
      this.loadList();
    }
  },

  async loadList() {
    if (this.busy) return;
    channelList.clear();
    logView.clear();
    progress.hide();
    await api.load_list(this.mode);
  },

  setBusy(busy) {
    this.busy = busy;
    $("delete-btn").disabled = busy;
    $("delete-all-btn").disabled = busy;
    $("reload-btn").disabled = busy;
    $("stop-btn").disabled = !busy;
    pace.setEnabled(!busy);
  },

  async deleteSelected() {
    const selected = channelList.selection();
    if (!selected.length) {
      dialog.info(t("dialog.notice"), t("main.selectSomething"));
      return;
    }
    if (!(await dialog.confirm(this.deleteQuestion(selected)))) return;
    this.startDeletion(() => api.delete(this.mode, selected));
  },

  deleteQuestion(selected) {
    if (selected.length > 1) return this.modeText("confirmDeleteMany", { count: selected.length });
    return this.modeText("confirmDeleteOne", { name: selected[0].name });
  },

  async deleteAll() {
    if (!(await dialog.confirm(this.modeText("confirmDeleteAll")))) return;
    this.startDeletion(() => api.delete_all(this.mode));
  },

  async startDeletion(launch) {
    logView.clear();
    progress.show();
    this.setBusy(true);
    logView.append(t("main.starting"));
    if (!(await launch())) this.setBusy(false);   // ya había otra tarea en marcha
  },

  showLoading(mode) {
    clearTimeout(this.loadedTimer);
    $("loading-label").textContent = t(`${mode}.loading`);
  },

  showLoaded(mode) {
    $("loading-label").textContent = t(`${mode}.loaded`);
    this.loadedTimer = setTimeout(() => { $("loading-label").textContent = ""; }, LOADED_LABEL_MS);
  },

  showList(mode, items) {
    this.listCache[mode] = items;
    if (mode === this.mode) channelList.render(items);
    this.showLoaded(mode);
  },

  showError(message) {
    $("loading-label").textContent = "";
    dialog.info(t("dialog.error"), message);
  },
};

// ---------------------------------------------------------------------------
// Eventos del worker de Python (ver worker.py): cada tipo va a su módulo.
// ---------------------------------------------------------------------------
const workerEvents = {
  list_loading: (e) => mainView.showLoading(e.mode),
  list_ready: (e) => mainView.showList(e.mode, e.items),
  log: (e) => logView.append(e.text),
  progress: (e) => progress.set(e.current, e.total),
  error: (e) => mainView.showError(e.message),
  finished: () => mainView.setBusy(false),
  window_state: (e) => windowChrome.showMaximized(e.maximized),
};

function handleWorkerEvent(event) {
  workerEvents[event.kind]?.(event);
}

// ---------------------------------------------------------------------------
// Arranque
// ---------------------------------------------------------------------------
async function pollEvents() {
  try {
    for (const event of await api.poll_events()) handleWorkerEvent(event);
  } finally {
    setTimeout(pollEvents, POLL_INTERVAL_MS);
  }
}

window.addEventListener("pywebviewready", async () => {
  api = window.pywebview.api;
  const prefs = await api.get_preferences();
  language.init(prefs.language, prefs.languages);
  skins.init(prefs.skin, prefs.skins);
  windowSize.init(prefs.login_width, prefs.main_min_size);
  zoom.init(prefs.zoom, prefs.zoom_levels);
  pace.init(prefs.pace, prefs.paces);
  windowChrome.init();
  login.init();
  channelList.init();
  mainView.init();
  pollEvents();
});

i18n.translatePage();   // idioma provisional mientras arranca el puente con Python
