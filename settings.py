"""Preferencias de la app que sobreviven entre arranques: skin y zoom.

Se guardan en %APPDATA%\\DiscordEvil\\settings.json. El token NUNCA se guarda.
"""

import json
import os

# slug -> (nombre visible, familia). La familia agrupa skins que comparten
# estructura en ui/skins/ (p. ej. los "aero" usan el mismo brillo glossy).
SKINS = {
    "dark-aero": ("Frutiger Aero (noche)", "aero"),
    "aero-sky": ("Frutiger Aero (día)", "aero"),
    "frutiger-night": ("Frutiger Night", "aero"),
    "frutiger-evil": ("Frutiger Evil", "aero"),
    "frutiger-metro": ("Frutiger Metro (Vectordelia)", "vectordelia"),
    "glass": ("Glassmorphism", "glass"),
    "win95": ("Windows 95", "win95"),
}
DEFAULT_SKIN = "dark-aero"

# Niveles de zoom que ofrece la interfaz (1.0 = 100 %)
ZOOM_LEVELS = (0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0)
DEFAULT_ZOOM = 1.0


def _settings_path():
    base = os.getenv("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "DiscordEvil", "settings.json")


def _load():
    try:
        with open(_settings_path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(key, value):
    data = _load()
    data[key] = value
    path = _settings_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except OSError:
        pass    # no poder recordar una preferencia no debe romper la app


def load_skin():
    """Skin elegido en sesiones anteriores, o el de por defecto."""
    skin = _load().get("skin")
    return skin if skin in SKINS else DEFAULT_SKIN


def save_skin(skin):
    """Recordar el skin para el próximo arranque. Devuelve el skin aplicado."""
    if skin not in SKINS:
        skin = DEFAULT_SKIN
    _save("skin", skin)
    return skin


def _nearest_zoom(value):
    try:
        value = float(value)
    except (TypeError, ValueError):
        return DEFAULT_ZOOM
    return min(ZOOM_LEVELS, key=lambda level: abs(level - value))


def load_zoom():
    """Zoom elegido en sesiones anteriores (uno de ZOOM_LEVELS)."""
    return _nearest_zoom(_load().get("zoom", DEFAULT_ZOOM))


def save_zoom(zoom):
    """Recordar el zoom. Devuelve el nivel aplicado (el más cercano válido)."""
    zoom = _nearest_zoom(zoom)
    _save("zoom", zoom)
    return zoom
