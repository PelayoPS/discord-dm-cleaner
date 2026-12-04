"""Preferencias de la app que sobreviven entre arranques: idioma, skin, zoom y
ritmo de borrado.

Se guardan en %APPDATA%\\DiscordEvil\\settings.json. El token NUNCA se guarda.
"""

import json
import os

import i18n
from i18n import t, tn
from worker import Pace

# slug -> familia. La familia agrupa skins que comparten estructura en
# ui/skins/ (p. ej. los "aero" usan el mismo brillo glossy). El nombre visible
# de cada skin está en i18n.py ("skin.<slug>").
SKINS = {
    "dark-aero": "aero",
    "aero-sky": "aero",
    "frutiger-night": "aero",
    "frutiger-evil": "aero",
    "frutiger-metro": "vectordelia",
    "glass": "glass",
    "win95": "win95",
}
DEFAULT_SKIN = "dark-aero"

# Niveles de zoom que ofrece la interfaz (1.0 = 100 %)
ZOOM_LEVELS = (0.8, 0.9, 1.0, 1.1, 1.25, 1.5, 1.75, 2.0)
DEFAULT_ZOOM = 1.0

# Ritmos de borrado, del más rápido al más lento: slug -> ritmo. El nombre
# visible está en i18n.py ("pace.<slug>"). Discord no publica a partir de qué
# ritmo marca una cuenta: son estimaciones y ninguno es "seguro". "max" es el
# ritmo de la v2.0.0.
PACES = {
    "max": Pace(min_pause=0, max_pause=0, parallel_dms=3, parallel_channels=None),
    "normal": Pace(min_pause=0.5, max_pause=1, parallel_dms=2, parallel_channels=2),
    "careful": Pace(min_pause=1.5, max_pause=3, parallel_dms=1, parallel_channels=1),
    "very-careful": Pace(min_pause=4, max_pause=8, parallel_dms=1, parallel_channels=1),
}
DEFAULT_PACE = "normal"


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


def load_language():
    """Idioma elegido en sesiones anteriores o, si nunca se eligió, el de Windows."""
    language = _load().get("language")
    return language if language in i18n.LANGUAGES else i18n.system_language()


def save_language(language):
    """Recordar el idioma. Devuelve el idioma aplicado."""
    if language not in i18n.LANGUAGES:
        language = i18n.DEFAULT_LANGUAGE
    _save("language", language)
    return language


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


def load_pace():
    """Ritmo de borrado elegido en sesiones anteriores, o el de por defecto."""
    slug = _load().get("pace")
    return slug if slug in PACES else DEFAULT_PACE


def save_pace(slug):
    """Recordar el ritmo de borrado. Devuelve el ritmo aplicado."""
    if slug not in PACES:
        slug = DEFAULT_PACE
    _save("pace", slug)
    return slug


def pace(slug):
    """El `Pace` de un ritmo, o el de por defecto si `slug` no existe."""
    return PACES.get(slug, PACES[DEFAULT_PACE])


def describe_pace(pace):
    """Explicación de un ritmo para la interfaz, sacada de sus propios valores."""
    if pace.max_pause:
        pause = t("pace.pause_range", min=i18n.format_number(pace.min_pause),
                  max=i18n.format_number(pace.max_pause))
    else:
        pause = t("pace.no_pause")
    channels = (t("pace.all_channels") if pace.parallel_channels is None
                else tn("pace.channels", pace.parallel_channels))
    return t("pace.summary", pause=pause, dms=tn("pace.dms", pace.parallel_dms), channels=channels)
