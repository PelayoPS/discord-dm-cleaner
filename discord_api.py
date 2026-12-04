"""Cliente de la API de Discord: peticiones autenticadas, reintentos y límites.

Solo red. No sabe nada de tareas, progreso ni interfaz: los avisos para el
usuario (esperas por límite, errores al borrar) salen por la función `log`, y
quien lo usa decide si parar con `should_stop`.

Discord limita el borrado de mensajes por canal. Se borra sin espera, salvo
cuando las cabeceras X-RateLimit dicen que el límite está agotado (hay que
esperar a su reinicio) o cuando llega un 429. Un 429 global pausa todas las
peticiones de este cliente.
"""

import asyncio
import json
from dataclasses import dataclass
from typing import NamedTuple

import aiohttp

from i18n import t

# Tiempo máximo de cualquier petición: sin esto una conexión colgada bloquea el hilo para siempre
HTTP_TIMEOUT = aiohttp.ClientTimeout(total=30)

API = "https://discord.com/api/v9"
CDN = "https://cdn.discordapp.com"

RATE_LIMIT_MARGIN = 0.1     # segundos de más sobre lo que pide Discord
SLEEP_STEP = 0.5            # cada cuánto se comprueba `should_stop` al esperar
ERROR_PREVIEW_CHARS = 120   # parte de la respuesta de error que va al registro


# ----------------------------------------------------------------------
# URLs de avatares (la interfaz las carga directamente del CDN de Discord)
# ----------------------------------------------------------------------
def default_avatar_url(user_id, discriminator=None):
    """Avatar por defecto de Discord para un usuario."""
    try:
        if discriminator and str(discriminator) != "0":
            index = int(discriminator) % 5
        else:
            index = (int(user_id) >> 22) % 6
    except (ValueError, TypeError):
        index = 0
    return f"{CDN}/embed/avatars/{index}.png"


def user_avatar(user_id, avatar_hash, discriminator=None):
    """{src, fallback} del avatar de un usuario; `fallback` es el avatar por
    defecto, que la interfaz usa si el personalizado no carga."""
    fallback = default_avatar_url(user_id, discriminator)
    if not avatar_hash:
        return {"src": fallback, "fallback": None}
    return {"src": f"{CDN}/avatars/{user_id}/{avatar_hash}.png?size=64", "fallback": fallback}


def group_icon(channel_id, icon_hash):
    return {"src": f"{CDN}/channel-icons/{channel_id}/{icon_hash}.png?size=64", "fallback": None}


def guild_icon(guild_id, icon_hash):
    return {"src": f"{CDN}/icons/{guild_id}/{icon_hash}.png?size=64", "fallback": None}


# ----------------------------------------------------------------------
# Reintentos
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class RetryPolicy:
    """Cómo reintentar un tipo de petición. Los avisos son claves de i18n.py."""
    attempts: int                 # intentos antes de darla por perdida
    wait_statuses: tuple          # estados en los que Discord pide esperar y reintentar
    default_wait: float           # espera si Discord no dice cuánto
    network_error_message: str    # aviso de un fallo de red
    indexing_message: str | None = None  # aviso de "Discord está indexando" (solo búsquedas)

    @property
    def is_search(self):
        return self.indexing_message is not None


# Borrar: solo el 429 pide esperar; cualquier otro estado ya es la respuesta.
DELETE_RETRY = RetryPolicy(8, (429,), 1.0, "api.network_error_delete")
# Buscar: además, el 202 avisa de que Discord aún está indexando el chat.
CHANNEL_SEARCH_RETRY = RetryPolicy(10, (202, 429), 2.0, "api.network_error_search", "api.indexing_chat")
GUILD_SEARCH_RETRY = RetryPolicy(10, (202, 429), 2.0, "api.network_error_search", "api.indexing_server")


class Reply(NamedTuple):
    """Respuesta definitiva de Discord, ya leída (la conexión está cerrada)."""
    status: int
    headers: object
    text: str


# ----------------------------------------------------------------------
# Cliente
# ----------------------------------------------------------------------
class ApiError(Exception):
    """Discord respondió a una consulta con un estado distinto de 200."""

    def __init__(self, status):
        super().__init__(f"HTTP {status}")
        self.status = status


class DiscordApi:
    """Sesión autenticada con la API de Discord. Se usa como contexto asíncrono:

        async with DiscordApi(token, should_stop, log) as api:
            channels = await api.dm_channels()
    """

    def __init__(self, token, should_stop, log, max_connections=None):
        self._token = token
        self._should_stop = should_stop
        self._log = log
        self._max_connections = max_connections
        self._session = None
        self._global_pause_until = 0.0

    async def __aenter__(self):
        connector = aiohttp.TCPConnector(limit=self._max_connections) if self._max_connections else None
        self._session = aiohttp.ClientSession(
            timeout=HTTP_TIMEOUT, connector=connector, headers={"Authorization": self._token})
        return self

    async def __aexit__(self, *exc_info):
        await self._session.close()

    # ------------------------------------------------------------------
    # Consultas sencillas (lanzan ApiError, aiohttp.ClientError o TimeoutError)
    # ------------------------------------------------------------------
    async def _get_json(self, path):
        async with self._session.get(f"{API}{path}") as resp:
            if resp.status != 200:
                raise ApiError(resp.status)
            return await resp.json()

    async def current_user_id(self):
        """ID de la cuenta del token, o None si Discord no lo da."""
        try:
            return (await self._get_json("/users/@me"))["id"]
        except ApiError:
            return None

    async def dm_channels(self):
        return await self._get_json("/users/@me/channels")

    async def guilds(self):
        return await self._get_json("/users/@me/guilds")

    # ------------------------------------------------------------------
    # Esperas
    # ------------------------------------------------------------------
    async def sleep(self, seconds):
        """Esperar `seconds`, pero cortar en cuanto se pida parar."""
        loop = asyncio.get_running_loop()
        end = loop.time() + seconds
        while not self._should_stop():
            remaining = end - loop.time()
            if remaining <= 0:
                return
            await asyncio.sleep(min(remaining, SLEEP_STEP))

    async def _wait_global(self):
        """Esperar si Discord ha enviado un límite global. Se relee en cada
        vuelta: otro canal puede alargar la pausa mientras se espera."""
        loop = asyncio.get_running_loop()
        while not self._should_stop():
            remaining = self._global_pause_until - loop.time()
            if remaining <= 0:
                return
            await asyncio.sleep(min(remaining, SLEEP_STEP))

    async def _handle_rate_limit(self, resp, policy):
        """Esperar lo que pida Discord en un 202 (indexando) o un 429 (límite).
        Si el límite es global, pausa todas las peticiones."""
        try:
            data = await resp.json()
        except (aiohttp.ClientError, ValueError):
            # Cuerpo ausente o no-JSON: seguimos con los valores de cabecera.
            data = {}
        retry_after = float(data.get("retry_after") or resp.headers.get("Retry-After")
                            or policy.default_wait)
        if resp.status == 429 and data.get("global"):
            self._global_pause_until = asyncio.get_running_loop().time() + retry_after + RATE_LIMIT_MARGIN
        if resp.status == 202:
            self._log(t(policy.indexing_message or "api.indexing_chat", seconds=retry_after))
        elif policy.is_search:
            self._log(t("api.search_rate_limit", seconds=retry_after))
        else:
            self._log(t("api.rate_limit", seconds=retry_after))
        await self.sleep(retry_after + RATE_LIMIT_MARGIN)

    async def _request_with_retry(self, method, url, policy):
        """Hacer la petición hasta tener una respuesta definitiva. Reintenta
        cuando Discord pide esperar (`policy.wait_statuses`), con los errores
        5xx y con los fallos de red, esperando un poco más en cada intento.
        Devuelve un `Reply`, o None si se pidió parar o se agotaron los intentos."""
        for attempt in range(policy.attempts):
            if self._should_stop():
                return None
            await self._wait_global()
            try:
                async with self._session.request(method, url) as resp:
                    if resp.status in policy.wait_statuses:
                        await self._handle_rate_limit(resp, policy)
                        continue
                    if resp.status >= 500:
                        await self.sleep(1 + attempt)
                        continue
                    return Reply(resp.status, resp.headers, await resp.text())
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                self._log(t(policy.network_error_message, error=e))
                await self.sleep(1 + attempt)
        return None

    # ------------------------------------------------------------------
    # Borrado
    # ------------------------------------------------------------------
    async def delete_message(self, channel_id, message_id):
        """Borrar un mensaje. Devuelve (borrado, espera): `espera` son los
        segundos que hay que dejar pasar antes del siguiente borrado en ese
        canal, porque las cabeceras X-RateLimit dicen que el límite se agotó.
        Un 404 cuenta como borrado: el mensaje ya no está."""
        url = f"{API}/channels/{channel_id}/messages/{message_id}"
        reply = await self._request_with_retry("DELETE", url, DELETE_RETRY)
        if reply is None:
            return False, 0.0
        if reply.status == 204:
            return True, self._reset_wait(reply.headers)
        if reply.status == 404:
            return True, 0.0
        self._log(t("api.delete_failed", status=reply.status, message_id=message_id,
                    body=reply.text[:ERROR_PREVIEW_CHARS]))
        return False, 0.0

    @staticmethod
    def _reset_wait(headers):
        """Segundos hasta que se reinicie el límite del canal, si se ha agotado."""
        if headers.get("X-RateLimit-Remaining") != "0":
            return 0.0
        return float(headers.get("X-RateLimit-Reset-After") or 0.0)

    # ------------------------------------------------------------------
    # Búsqueda por autor
    # ------------------------------------------------------------------
    async def search_channel(self, channel_id, user_id, max_id=None):
        """Página de mensajes del usuario en un DM/canal concreto."""
        base = f"{API}/channels/{channel_id}/messages/search?author_id={user_id}"
        return await self._search(base, max_id, CHANNEL_SEARCH_RETRY)

    async def search_guild(self, guild_id, user_id, max_id=None):
        """Página de mensajes del usuario en un servidor (todos sus canales e hilos)."""
        base = f"{API}/guilds/{guild_id}/messages/search?author_id={user_id}&include_nsfw=true"
        return await self._search(base, max_id, GUILD_SEARCH_RETRY)

    async def _search(self, base_url, max_id, policy):
        """Una página (25) de resultados de la búsqueda por autor, del más nuevo
        al más viejo. `base_url` ya trae los filtros (?author_id=...).
        Devuelve (total_resultados, mensajes) o None si falla."""
        url = base_url + (f"&max_id={max_id}" if max_id else "")
        reply = await self._request_with_retry("GET", url, policy)
        if reply is None:
            return None
        if reply.status != 200:
            self._log(t("api.search_failed", status=reply.status))
            return None
        try:
            data = json.loads(reply.text)
            return int(data.get("total_results", 0)), self._extract_hits(data)
        except ValueError:
            # Una respuesta que no es JSON no se arregla reintentando: se deja
            # este chat o servidor y se sigue con los demás.
            self._log(t("api.search_unreadable"))
            return None

    @staticmethod
    def _extract_hits(data):
        """Los resultados vienen en grupos de mensajes; se toma el acierto real de cada uno."""
        hits = []
        for group in data.get("messages", []):
            if isinstance(group, dict):
                hits.append(group)
                continue
            hit = next((m for m in group if m.get("hit")), None)
            hits.append(hit or group[0])
        return hits
