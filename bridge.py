"""Puente entre la interfaz HTML (ui/) y el backend Python.

pywebview expone los métodos públicos de `AppBridge` en JavaScript como
`window.pywebview.api.<método>()`, que devuelven una Promise. Cada llamada se
ejecuta en un hilo propio, así que aquí nada debe tocar la interfaz: lo que
ocurre en segundo plano (registro, progreso, fin de tarea...) se encola y la
interfaz lo recoge con `poll_events()`.

Los atributos son privados (prefijo `_`) a propósito: pywebview recorre y
publica también los atributos públicos, y la ventana o el worker no deben
quedar accesibles desde la página.
"""

import asyncio
import queue
import traceback

import webview
from webview.window import FixPoint

import i18n
import settings
from i18n import t
from tokens import find_accounts
from worker import DiscordWorker

# Tamaños base de la ventana, en píxeles lógicos de pantalla. La interfaz los
# ajusta al área de trabajo; el zoom no los cambia, solo escala el contenido.
LOGIN_WIDTH = 400     # cabe la barra de título con el selector de idioma en todos los skins
MAIN_MIN_SIZE = (1000, 700)     # tamaño mínimo legible de la ventana principal


class AppBridge:
    def __init__(self):
        self._window = None
        self._events = queue.SimpleQueue()
        self._worker = DiscordWorker(self._push_event)
        self._maximized = False
        i18n.set_language(settings.load_language())

    def attach(self, window):
        """Asociar la ventana una vez creada (la ventana necesita el puente al
        crearse, y el puente la ventana para minimizar, mover...)."""
        self._window = window
        window.events.maximized += lambda: self._set_maximized(True)
        window.events.restored += lambda: self._set_maximized(False)

    def _push_event(self, kind, **data):
        self._events.put({"kind": kind, **data})

    def _set_maximized(self, value):
        """Windows avisa de cada cambio, también de los que no vienen de la
        app (Win + flecha, arrastrar la ventana arriba): la interfaz necesita
        saberlo para ocultar los bordes de redimensionar."""
        self._maximized = value
        self._push_event("window_state", maximized=value)

    # ------------------------------------------------------------------
    # Estado y preferencias
    # ------------------------------------------------------------------
    def get_preferences(self):
        """Todo lo que la interfaz necesita para arrancar: idioma, skins, zoom,
        ritmos de borrado y tamaños."""
        return {
            **self._localized_options(),
            "languages": [{"code": code, "name": name} for code, name in i18n.LANGUAGES.items()],
            "skin": settings.load_skin(),
            "zoom": settings.load_zoom(),
            "zoom_levels": list(settings.ZOOM_LEVELS),
            "pace": settings.load_pace(),
            "login_width": LOGIN_WIDTH,
            "main_min_size": list(MAIN_MIN_SIZE),
        }

    @staticmethod
    def _localized_options():
        """El idioma y las opciones cuyo texto depende de él (skins y ritmos)."""
        return {
            "language": i18n.current_language(),
            "skins": [{"slug": slug, "name": t(f"skin.{slug}"), "family": family}
                      for slug, family in settings.SKINS.items()],
            "paces": [{"slug": slug, "name": t(f"pace.{slug}"), "description": settings.describe_pace(pace)}
                      for slug, pace in settings.PACES.items()],
        }

    def set_language(self, language):
        """Cambiar y recordar el idioma. Devuelve el idioma aplicado y las
        opciones ya traducidas, para que la interfaz las vuelva a rotular."""
        i18n.set_language(settings.save_language(language))
        return self._localized_options()

    def set_skin(self, slug):
        return settings.save_skin(slug)

    def set_zoom(self, zoom):
        return settings.save_zoom(zoom)

    def set_pace(self, slug):
        return settings.save_pace(slug)

    def poll_events(self):
        """Eventos pendientes del worker, en orden de llegada."""
        events = []
        while True:
            try:
                events.append(self._events.get_nowait())
            except queue.Empty:
                return events

    # ------------------------------------------------------------------
    # Login
    # ------------------------------------------------------------------
    def find_accounts(self):
        """Cuentas con sesión abierta en el Discord de este equipo.
        Devuelve {"accounts": [...]} o {"error": "..."} si la búsqueda falló,
        para que el login distinga "no hay cuentas" de un fallo de verdad."""
        try:
            return {"accounts": asyncio.run(find_accounts())}
        except Exception as e:  # noqa: BLE001 - el login debe mostrar el motivo, sea cual sea
            # La traza va a stderr para depurar; al usuario, el motivo.
            traceback.print_exc()
            return {"error": t("error.find_accounts", error=e)}

    def login(self, token):
        """Entrar con `token`. Devuelve un mensaje de error, o None si vale.
        No toca la ventana: la interfaz cambia antes de vista y luego la coloca
        con place_window (si se agrandaba aquí, el ajuste de alto del login
        podía reaccionar al cambio y volver a encogerla)."""
        token = (token or "").strip().strip('"').strip("'")
        if not token:
            return t("error.empty_token")
        self._worker.set_token(token)
        return None

    # ------------------------------------------------------------------
    # Tareas del worker (el resultado llega por poll_events)
    # ------------------------------------------------------------------
    def load_list(self, mode):
        return self._worker.start(mode)

    def delete(self, mode, channels):
        """Borrar tus mensajes en `channels` (lista de {id, name}) al ritmo guardado."""
        return self._worker.start(mode, channels=channels, pace=self._saved_pace())

    def delete_all(self, mode):
        return self._worker.start(mode, delete_all=True, pace=self._saved_pace())

    @staticmethod
    def _saved_pace():
        """El ritmo elegido en la interfaz; se lee al empezar cada borrado."""
        return settings.pace(settings.load_pace())

    def stop(self):
        self._worker.stop()

    # ------------------------------------------------------------------
    # Ventana sin marco: la barra de título y los bordes son HTML
    # ------------------------------------------------------------------
    def minimize(self):
        self._window.minimize()

    def toggle_maximize(self):
        # maximize()/restore() disparan el evento que actualiza _maximized
        # antes de volver: el resultado se decide antes de llamarlas.
        maximize = not self._maximized
        if maximize:
            self._window.maximize()
        else:
            self._window.restore()
        self._set_maximized(maximize)
        return maximize

    def close(self):
        self._worker.stop()
        self._window.destroy()

    def resize_window(self, width, height, edges="se"):
        """Redimensionar desde el borde `edges` ("n", "se", "w"...): el lado
        opuesto queda fijo, como en una ventana con marco."""
        vertical = FixPoint.SOUTH if "n" in edges else FixPoint.NORTH
        horizontal = FixPoint.EAST if "w" in edges else FixPoint.WEST
        self._window.resize(int(width), int(height), vertical | horizontal)

    def place_window(self, x, y, width, height):
        """Mover y redimensionar la ventana (coordenadas lógicas de pantalla)."""
        self._window.resize(int(width), int(height))
        self._window.move(int(x), int(y))


def create_window(bridge, index_path):
    window = webview.create_window(
        "Discord Evil", index_path, js_api=bridge,
        width=LOGIN_WIDTH, height=240, min_size=(LOGIN_WIDTH, 120),
        frameless=True, easy_drag=False, background_color="#060a12")
    bridge.attach(window)
    return window
