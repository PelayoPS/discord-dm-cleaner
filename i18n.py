"""Textos que Python muestra al usuario, en cada idioma de la app.

La interfaz tiene su propio catálogo (ui/i18n.js) para lo que pinta ella; este
es el de lo que nace en Python: el registro, los errores y los nombres de skins
y ritmos. Python los manda ya traducidos al idioma elegido.

Los textos usan marcadores de `str.format` ("{count} DMs"). Los que dependen
de un número tienen dos formas, `.one` y `.other`: ver `tn`.
"""

import ctypes

# código -> nombre del idioma en ese mismo idioma (así lo reconoce quien lo habla)
LANGUAGES = {"es": "Español", "en": "English"}
DEFAULT_LANGUAGE = "es"            # el idioma original de la app, y el de los tests
SYSTEM_FALLBACK_LANGUAGE = "en"    # si Windows está en un idioma que la app no tiene

# Idioma principal de un LANGID de Windows (los 10 bits bajos) -> idioma de la app
_WINDOWS_PRIMARY_LANGUAGE_MASK = 0x3FF
_WINDOWS_PRIMARY_LANGUAGES = {0x0A: "es", 0x09: "en"}

MESSAGES = {
    "es": {
        "number.decimal_separator": ",",

        "skin.dark-aero": "Frutiger Aero (noche)",
        "skin.aero-sky": "Frutiger Aero (día)",
        "skin.frutiger-night": "Frutiger Night",
        "skin.frutiger-evil": "Frutiger Evil",
        "skin.frutiger-metro": "Frutiger Metro (Vectordelia)",
        "skin.glass": "Glassmorphism",
        "skin.win95": "Windows 95",

        "pace.max": "Máximo",
        "pace.normal": "Normal",
        "pace.careful": "Prudente",
        "pace.very-careful": "Muy prudente",
        "pace.pause_range": "Pausa de {min} a {max} s entre borrados.",
        "pace.no_pause": "Sin pausas: solo espera cuando Discord lo pide.",
        "pace.dms.one": "{count} DM",
        "pace.dms.other": "{count} DMs",
        "pace.channels.one": "{count} canal",
        "pace.channels.other": "{count} canales",
        "pace.all_channels": "todos los canales",
        "pace.summary": "{pause} {dms} a la vez; en servidores, {channels} a la vez.",

        "dm.unknown_user": "Usuario desconocido",
        "dm.unknown_member": "Desconocido",
        "dm.group_members": "Grupo: {names}",
        "dm.group_members_more": "Grupo: {names} +{count} más",
        "dm.unknown_group": "Grupo desconocido",
        "dm.group_chat": "Chat de grupo",
        "server.unknown": "Servidor desconocido",

        "error.empty_token": "Introduce un token o elige uno de la lista.",
        "error.find_accounts": "No se pudieron buscar los tokens: {error}",
        "error.unexpected": "Error inesperado: {error}",
        "error.dm_list_refused": "No se pudo obtener la lista de DMs: {error}",
        "error.dm_list_network": "Error al obtener la lista de DMs: {error}",
        "error.server_list_refused": "No se pudo obtener la lista de servidores: {error}",
        "error.server_list_network": "Error al obtener la lista de servidores: {error}",
        "error.user_info": "No se pudo obtener la información del usuario",
        "error.dms_failed": "Error durante el borrado de DMs",
        "error.servers_failed": "Error al borrar mensajes del servidor",

        "log.counting": "Contando {position}/{total}: {name} -> {found} mensajes (total {running_total})",
        "log.total_to_delete": "📊 Total de mensajes a borrar: {total}",
        "log.uncounted_dms": "(+ {count} chats no se pudieron contar)",
        "log.uncounted_servers": "(+ {count} servidores no se pudieron contar)",
        "log.searching": "Buscando tus mensajes...",
        "log.no_more": "No quedan más mensajes. Borrados {count}.",
        "log.attachment": "[adjunto/embed]",
        "log.deleted": "✓ #{number} borrado: {preview}",
        "log.deleting_dms": "Borrando en {count} DMs, {parallel} a la vez...",
        "log.dm_started": "→ Empezando DM con {name}",
        "log.dm_done": "✓ {count} mensajes borrados con {name} ({done}/{total} DMs terminados)",
        "log.server_started": "→ Servidor {position}/{total}: {name}",
        "log.server_done": "✓ {count} mensajes borrados en {name}",
        "log.done": "🎉 ¡Listo! ✓ Total de mensajes borrados: {count}",
        "log.stopped": "¡Proceso detenido! Total: {count} mensajes borrados.",
        "log.all_dms_done": ("🎉 ¡Todos los DMs limpios!\n"
                             "✓ DMs procesados: {done}/{total}\n"
                             "✓ Total de mensajes borrados: {count}"),
        "log.all_dms_stopped": ("¡Proceso detenido!\n"
                                "{done}/{total} DMs limpiados.\n"
                                "Total: {count} mensajes borrados."),
        "log.counting_selected_dms.one": "Contando tus mensajes en {count} DM seleccionado...",
        "log.counting_selected_dms.other": "Contando tus mensajes en {count} DMs seleccionados...",
        "log.found_dms": "Encontrados {count} DMs. Contando primero tus mensajes...",
        "log.counting_servers.one": "Contando tus mensajes en {count} servidor...",
        "log.counting_servers.other": "Contando tus mensajes en {count} servidores...",

        "api.indexing_chat": "Discord está indexando este chat, esperando {seconds:.0f}s...",
        "api.indexing_server": "Discord está indexando este servidor, esperando {seconds:.0f}s...",
        "api.search_rate_limit": "Límite de búsqueda: esperando {seconds:.1f}s...",
        "api.rate_limit": "Límite de Discord: esperando {seconds:.1f}s",
        "api.network_error_delete": "Error de red al borrar, reintentando: {error}",
        "api.network_error_search": "Error de red al buscar, reintentando: {error}",
        "api.delete_failed": "No se pudo borrar (HTTP {status}) - {message_id}: {body}",
        "api.search_failed": "No se pudo buscar: HTTP {status}",
        "api.search_unreadable": "No se pudo leer la respuesta de la búsqueda de Discord",
    },
    "en": {
        "number.decimal_separator": ".",

        "skin.dark-aero": "Frutiger Aero (night)",
        "skin.aero-sky": "Frutiger Aero (day)",
        "skin.frutiger-night": "Frutiger Night",
        "skin.frutiger-evil": "Frutiger Evil",
        "skin.frutiger-metro": "Frutiger Metro (Vectordelia)",
        "skin.glass": "Glassmorphism",
        "skin.win95": "Windows 95",

        "pace.max": "Maximum",
        "pace.normal": "Normal",
        "pace.careful": "Careful",
        "pace.very-careful": "Very careful",
        "pace.pause_range": "{min} to {max} s pause between deletions.",
        "pace.no_pause": "No pauses: it only waits when Discord asks.",
        "pace.dms.one": "{count} DM",
        "pace.dms.other": "{count} DMs",
        "pace.channels.one": "{count} channel",
        "pace.channels.other": "{count} channels",
        "pace.all_channels": "all channels",
        "pace.summary": "{pause} {dms} at a time; in servers, {channels} at a time.",

        "dm.unknown_user": "Unknown user",
        "dm.unknown_member": "Unknown",
        "dm.group_members": "Group: {names}",
        "dm.group_members_more": "Group: {names} +{count} more",
        "dm.unknown_group": "Unknown group",
        "dm.group_chat": "Group chat",
        "server.unknown": "Unknown server",

        "error.empty_token": "Enter a token or pick one from the list.",
        "error.find_accounts": "Couldn't search for tokens: {error}",
        "error.unexpected": "Unexpected error: {error}",
        "error.dm_list_refused": "Couldn't get the DM list: {error}",
        "error.dm_list_network": "Error while getting the DM list: {error}",
        "error.server_list_refused": "Couldn't get the server list: {error}",
        "error.server_list_network": "Error while getting the server list: {error}",
        "error.user_info": "Couldn't get the account information",
        "error.dms_failed": "Error while deleting DMs",
        "error.servers_failed": "Error while deleting server messages",

        "log.counting": "Counting {position}/{total}: {name} -> {found} messages (total {running_total})",
        "log.total_to_delete": "📊 Messages to delete: {total}",
        "log.uncounted_dms": "(+ {count} chats couldn't be counted)",
        "log.uncounted_servers": "(+ {count} servers couldn't be counted)",
        "log.searching": "Looking for your messages...",
        "log.no_more": "No messages left. Deleted {count}.",
        "log.attachment": "[attachment/embed]",
        "log.deleted": "✓ #{number} deleted: {preview}",
        "log.deleting_dms": "Deleting in {count} DMs, {parallel} at a time...",
        "log.dm_started": "→ Starting DM with {name}",
        "log.dm_done": "✓ {count} messages deleted with {name} ({done}/{total} DMs finished)",
        "log.server_started": "→ Server {position}/{total}: {name}",
        "log.server_done": "✓ {count} messages deleted in {name}",
        "log.done": "🎉 Done! ✓ Messages deleted: {count}",
        "log.stopped": "Process stopped! Total: {count} messages deleted.",
        "log.all_dms_done": ("🎉 All DMs clean!\n"
                             "✓ DMs processed: {done}/{total}\n"
                             "✓ Messages deleted: {count}"),
        "log.all_dms_stopped": ("Process stopped!\n"
                                "{done}/{total} DMs cleaned.\n"
                                "Total: {count} messages deleted."),
        "log.counting_selected_dms.one": "Counting your messages in {count} selected DM...",
        "log.counting_selected_dms.other": "Counting your messages in {count} selected DMs...",
        "log.found_dms": "Found {count} DMs. Counting your messages first...",
        "log.counting_servers.one": "Counting your messages in {count} server...",
        "log.counting_servers.other": "Counting your messages in {count} servers...",

        "api.indexing_chat": "Discord is indexing this chat, waiting {seconds:.0f}s...",
        "api.indexing_server": "Discord is indexing this server, waiting {seconds:.0f}s...",
        "api.search_rate_limit": "Search limit: waiting {seconds:.1f}s...",
        "api.rate_limit": "Discord limit: waiting {seconds:.1f}s",
        "api.network_error_delete": "Network error while deleting, retrying: {error}",
        "api.network_error_search": "Network error while searching, retrying: {error}",
        "api.delete_failed": "Couldn't delete (HTTP {status}) - {message_id}: {body}",
        "api.search_failed": "Search failed: HTTP {status}",
        "api.search_unreadable": "Couldn't read Discord's search response",
    },
}

_current = DEFAULT_LANGUAGE


def current_language():
    return _current


def set_language(language):
    """Cambiar el idioma de los mensajes que se generen a partir de ahora."""
    global _current
    _current = language if language in LANGUAGES else DEFAULT_LANGUAGE


def t(key, **params):
    """Texto de `key` en el idioma actual, con sus marcadores rellenos."""
    return MESSAGES[_current][key].format(**params)


def tn(key, count, **params):
    """Como `t`, pero eligiendo la forma singular (`key.one`) o plural
    (`key.other`) según `count`, que también llega al texto como {count}.
    En español y en inglés el singular es solo el 1."""
    form = "one" if count == 1 else "other"
    return t(f"{key}.{form}", count=count, **params)


def format_number(value):
    """1.5 -> "1,5" en español y "1.5" en inglés; 4.0 -> "4"."""
    return f"{value:g}".replace(".", t("number.decimal_separator"))


def system_language():
    """Idioma de la interfaz de Windows, si la app lo tiene; si no, inglés."""
    try:
        langid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
    except (AttributeError, OSError):    # fuera de Windows no hay `windll`
        return SYSTEM_FALLBACK_LANGUAGE
    primary = langid & _WINDOWS_PRIMARY_LANGUAGE_MASK
    return _WINDOWS_PRIMARY_LANGUAGES.get(primary, SYSTEM_FALLBACK_LANGUAGE)
