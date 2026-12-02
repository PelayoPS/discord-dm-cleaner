"""Lógica de red y borrado: el motor DiscordWorker y la búsqueda de tokens de
las instalaciones de Discord. No depende de ninguna interfaz: informa de lo que
pasa llamando a `emit(kind, **datos)`, y quien lo usa decide cómo mostrarlo.

Eventos que emite el worker:
- "list_loading" {mode}          empieza a cargarse la lista de DMs/servidores
- "list_ready"   {mode, items}   lista cargada (ver `_list_item`)
- "log"          {text}          línea para el registro
- "progress"     {current, total}
- "error"        {message}
- "finished"     {}              la tarea terminó (siempre, incluso tras un error)
"""

import asyncio
import base64
import json
import os
import re
import threading
import traceback

import aiohttp
import win32crypt
from Crypto.Cipher import AES

# Tiempo máximo de cualquier petición: sin esto una conexión colgada bloquea el hilo para siempre
HTTP_TIMEOUT = aiohttp.ClientTimeout(total=30)

API = "https://discord.com/api/v9"
CDN = "https://cdn.discordapp.com"

# Tipos de mensaje que el autor puede borrar: normal, respuesta y resultado de encuesta.
# El resto (llamadas, "se unió", fijados...) son mensajes de sistema.
DELETABLE_MESSAGE_TYPES = {0, 19, 46}

# Tipos de canal de Discord relevantes para la app.
GUILD_TEXT_CHANNEL = 0   # canal de texto de un servidor (o privado con destinatarios)
DM_CHANNEL = 1           # mensaje directo con una sola persona
GROUP_CHANNEL = 3        # grupo de varios destinatarios

MAX_GROUP_AVATARS = 4    # avatares que se combinan en el icono de un grupo sin icono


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


def _list_item(item_id, name, avatars, sort_key=0):
    """Elemento de la lista de DMs/servidores tal y como lo recibe la interfaz.
    `avatars` tiene 0..4 imágenes: varias se combinan en un icono de grupo."""
    return {"id": item_id, "name": name, "avatars": avatars, "sort_key": sort_key}


def _snowflake(value):
    """ID de Discord como entero (0 si falta o no es válido); sirve para ordenar."""
    try:
        return int(value) if value else 0
    except (ValueError, TypeError):
        return 0


class DiscordWorker:
    """Ejecuta una tarea (cargar lista o borrar) en un hilo propio con su bucle
    asyncio. Solo hay una tarea a la vez; `stop()` la detiene cooperativamente."""

    PARALLEL_DMS = 3          # DMs procesados a la vez en "Borrar todo"

    def __init__(self, emit):
        self._emit = emit
        self._thread = None
        self.delete_all = False
        self._is_running = True
        self.token = None
        self.total_deleted = 0
        self.total_dm_count = 0
        self.completed_dms = 0
        self._processed = 0
        self._grand_total = 0
        self._channel_totals = {}
        self._user_id = None
        self._global_pause_until = 0.0
        self.mode = "dms"           # "dms" o "servers"
        self.selected_channels = None   # lista de {"id","name"} donde borrar

    def set_token(self, token):
        self.token = token
        self._user_id = None        # el ID guardado era de la cuenta anterior

    def is_busy(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self, mode, channels=None, delete_all=False):
        """Lanzar una tarea en `mode` ("dms" o "servers"): borrar en `channels`
        (lista de {"id","name"}), borrar en todos (`delete_all`) o, sin nada de
        eso, cargar la lista. Devuelve False si ya hay otra tarea en marcha."""
        if self.is_busy():
            return False
        self.mode = mode
        self.delete_all = delete_all
        self.selected_channels = channels
        self._is_running = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self._is_running = False

    def _run(self):
        try:
            asyncio.run(self.main())
        except Exception as e:
            # Cualquier fallo inesperado se muestra en vez de matar el hilo en silencio.
            # La traza completa va a stderr para depurar; al usuario, solo el resumen.
            traceback.print_exc()
            self._error(f"Error inesperado: {e}")
        finally:
            self._emit("finished")

    async def get_token(self):
        return self.token

    def _log(self, text):
        self._emit("log", text=text)

    def _error(self, message):
        self._emit("error", message=message)

    def _progress(self, current, total):
        self._emit("progress", current=current, total=total)

    def _list_ready(self, items):
        self._emit("list_ready", mode=self.mode, items=items)

    # ------------------------------------------------------------------
    # Lista de DMs
    # ------------------------------------------------------------------
    @staticmethod
    def _is_dm_channel(channel):
        """¿Es un canal que mostramos como DM? DM directo, grupo, o canal de
        texto privado con destinatarios."""
        ctype = channel.get("type", GUILD_TEXT_CHANNEL)
        return (ctype in (DM_CHANNEL, GROUP_CHANNEL)
                or (ctype == GUILD_TEXT_CHANNEL and "recipients" in channel))

    @staticmethod
    def _dm_name(channel):
        """Nombre visible de un canal DM/grupo."""
        ctype = channel.get("type", GUILD_TEXT_CHANNEL)
        recipients = channel.get("recipients") or []
        if ctype == DM_CHANNEL or (ctype == GUILD_TEXT_CHANNEL and len(recipients) == 1):
            if recipients:
                r = recipients[0]
                return r.get("global_name") or r.get("username", "Usuario desconocido")
            return "Usuario desconocido"
        if channel.get("name"):
            return channel["name"]
        if ctype == GROUP_CHANNEL and recipients:
            names = [r.get("global_name") or r.get("username", "Unknown") for r in recipients[:3]]
            name = f"Grupo: {', '.join(names)}"
            if len(recipients) > 3:
                name += f" +{len(recipients) - 3} más"
            return name
        return "Grupo desconocido" if ctype == GROUP_CHANNEL else "Chat de grupo"

    @staticmethod
    def _dm_avatars(channel):
        """Avatares de un canal DM/grupo: el del usuario, el icono del grupo o,
        si el grupo no tiene icono, los de sus primeros miembros."""
        recipients = [r for r in channel.get("recipients") or [] if isinstance(r, dict)]
        if len(recipients) == 1 and channel.get("type") != GROUP_CHANNEL:
            r = recipients[0]
            return [user_avatar(r.get("id"), r.get("avatar"), r.get("discriminator"))]
        if channel.get("icon"):
            return [group_icon(channel["id"], channel["icon"])]
        return [user_avatar(r.get("id"), r.get("avatar"), r.get("discriminator"))
                for r in recipients[:MAX_GROUP_AVATARS]]

    async def get_dm_channels(self):
        headers = {"Authorization": await self.get_token()}
        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
            try:
                async with session.get(f"{API}/users/@me/channels", headers=headers) as resp:
                    if resp.status != 200:
                        self._error(f"No se pudo obtener la lista de DMs: HTTP {resp.status}")
                        return
                    channels = await resp.json()
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
                self._error(f"Error al obtener la lista de DMs: {e}")
                return

        items = [_list_item(c["id"], self._dm_name(c), self._dm_avatars(c),
                            _snowflake(c.get("last_message_id")))
                 for c in channels if self._is_dm_channel(c)]
        # Ordenar como en Discord: el chat con el mensaje más reciente primero
        items.sort(key=lambda item: item["sort_key"], reverse=True)
        self._list_ready(items)


    # ------------------------------------------------------------------
    # Motor de borrado rápido
    # ------------------------------------------------------------------
    # Discord limita el borrado de mensajes por canal. Borramos sin espera,
    # salvo cuando las cabeceras X-RateLimit dicen que el límite está agotado
    # (esperamos hasta su reinicio) o cuando llega un 429. En "Borrar todo"
    # procesamos varios DMs a la vez, porque cada canal tiene su propio límite.

    async def _wait_global(self):
        """Esperar si Discord ha enviado un límite global."""
        loop = asyncio.get_running_loop()
        while self._is_running:
            remaining = self._global_pause_until - loop.time()
            if remaining <= 0:
                return
            await asyncio.sleep(min(remaining, 0.5))

    async def _sleep_interruptible(self, seconds):
        loop = asyncio.get_running_loop()
        end = loop.time() + seconds
        while self._is_running:
            remaining = end - loop.time()
            if remaining <= 0:
                return
            await asyncio.sleep(min(remaining, 0.5))

    async def _handle_rate_limit(self, resp, place=None, default=2.0):
        """Esperar lo que pida Discord en un 202 (indexando) o un 429 (límite).
        Si el límite es global, pausa todos los canales. `place` describe el sitio
        para el aviso de indexado; None indica que la llamada es un borrado."""
        try:
            data = await resp.json()
        except (aiohttp.ClientError, ValueError):
            # Cuerpo ausente o no-JSON: seguimos con los valores de cabecera.
            data = {}
        retry_after = float(data.get("retry_after") or resp.headers.get("Retry-After") or default)
        if resp.status == 429 and data.get("global"):
            self._global_pause_until = asyncio.get_running_loop().time() + retry_after + 0.1
        if resp.status == 202:
            self._log(f"Discord está indexando {place or 'este chat'}, esperando {retry_after:.0f}s...")
        elif place is not None:
            self._log(f"Límite de búsqueda: esperando {retry_after:.1f}s...")
        else:
            self._log(f"Límite de Discord: esperando {retry_after:.1f}s")
        await self._sleep_interruptible(retry_after + 0.1)

    async def delete_message(self, session, channel_id, message_id, rate_state):
        """Borrar un mensaje. `rate_state` guarda la espera pendiente del canal
        (de las cabeceras X-RateLimit). Devuelve True si se borró, False si no."""
        url = f"{API}/channels/{channel_id}/messages/{message_id}"
        headers = {"Authorization": await self.get_token()}

        for attempt in range(8):
            if not self._is_running:
                return False
            await self._wait_global()
            try:
                async with session.delete(url, headers=headers) as resp:
                    if resp.status == 204:
                        # Si Discord dice que el límite del canal está agotado,
                        # esperar hasta su reinicio antes del siguiente borrado.
                        if resp.headers.get("X-RateLimit-Remaining") == "0":
                            reset_after = resp.headers.get("X-RateLimit-Reset-After")
                            if reset_after:
                                rate_state["extra_wait"] = float(reset_after)
                        return True

                    if resp.status == 429:
                        await self._handle_rate_limit(resp, default=1.0)
                        continue

                    if resp.status in (403, 404, 400):
                        if resp.status != 404:
                            error_text = await resp.text()
                            self._log(f"No se pudo borrar (HTTP {resp.status}) - {message_id}: {error_text[:120]}")
                        # 404 = already gone, count as handled
                        return resp.status == 404

                    if resp.status >= 500:
                        await self._sleep_interruptible(1 + attempt)
                        continue

                    error_text = await resp.text()
                    self._log(f"No se pudo borrar: HTTP {resp.status} - {message_id}: {error_text[:120]}")
                    return False
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                self._log(f"Error de red, reintentando: {e}")
                await self._sleep_interruptible(1 + attempt)
        return False

    @staticmethod
    def _is_deletable(msg):
        """¿Puede el autor borrar este mensaje? Solo los tipos borrables
        (normal, respuesta y resultado de encuesta); el resto son de sistema."""
        return msg.get("type", 0) in DELETABLE_MESSAGE_TYPES

    async def _get_user_id(self, session):
        if self._user_id:
            return self._user_id
        headers = {"Authorization": await self.get_token()}
        async with session.get(f"{API}/users/@me", headers=headers) as resp:
            if resp.status != 200:
                return None
            self._user_id = (await resp.json())["id"]
            return self._user_id

    async def _count_my_messages(self, session, channel_id, user_id):
        """Preguntar a la búsqueda de Discord cuántos mensajes escribió el usuario en este canal.
        Devuelve un número, o None si Discord no lo facilita."""
        url = (f"{API}/channels/{channel_id}/messages/search"
               f"?author_id={user_id}")
        headers = {"Authorization": await self.get_token()}
        for attempt in range(10):
            if not self._is_running:
                return None
            await self._wait_global()
            try:
                async with session.get(url, headers=headers) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return int(data.get("total_results", 0))
                    if resp.status in (202, 429):
                        await self._handle_rate_limit(resp, "este chat")
                        continue
                    if resp.status >= 500:
                        await self._sleep_interruptible(1 + attempt)
                        continue
                    return None
            except (aiohttp.ClientError, asyncio.TimeoutError):
                await self._sleep_interruptible(1 + attempt)
        return None

    async def _count_items(self, items, count_fn, names, noun):
        """Contar los mensajes del usuario en cada elemento antes de borrar nada.
        count_fn: corrutina item -> int|None. noun: palabra para el aviso final."""
        self._channel_totals = {}
        self._grand_total = 0
        self._processed = 0
        unknown = 0
        self._progress(0, max(len(items), 1))
        for i, item in enumerate(items, 1):
            if not self._is_running:
                return
            n = await count_fn(item)
            if n is None:
                unknown += 1
            else:
                self._channel_totals[item["id"]] = n
                self._grand_total += n
            self._progress(i, len(items))
            if len(items) > 1:
                self._log(f"Contando {i}/{len(items)}: {names[i-1]} -> "
                          f"{'?' if n is None else n} mensajes (total {self._grand_total})")
        self._log(f"📊 Total de mensajes a borrar: {self._grand_total}"
                  + (f" (+ {unknown} {noun} no se pudieron contar)" if unknown else ""))
        self._progress(0, max(self._grand_total, 1))

    async def _count_all(self, session, channels, user_id, names):
        async def count(ch):
            return await self._count_my_messages(session, ch["id"], user_id)
        await self._count_items(channels, count, names, "chats")

    async def _count_guilds(self, session, guilds, user_id, names):
        async def count(g):
            result = await self._search_guild(session, g["id"], user_id)
            return None if result is None else result[0]
        await self._count_items(guilds, count, names, "servidores")

    def _emit_progress(self):
        if self._grand_total:
            # El conteo de la búsqueda puede no ser exacto; nunca pasar del 100%
            self._progress(self._processed, max(self._grand_total, self._processed))

    async def _paginate_and_delete(self, session, search_fn, total_key, label, group_by_channel):
        """Bucle común de borrado por búsqueda de autor, compartido por DMs y
        servidores. search_fn(max_id) devuelve (total, mensajes) o None. En DMs
        se borra en un solo canal; en servidores se agrupa por canal y se borra
        en paralelo (cada canal tiene su propio límite). Devuelve cuántos se borraron."""
        deleted = 0
        max_id = None
        seen = set()
        paces = {}          # channel_id -> {"extra_wait": s}: la espera pendiente de cada canal
        prefix = f"[{label}] " if label else ""
        # Contador propio: en paralelo varios canales comparten self._processed,
        # así que restar el compartido daría un valor contaminado por los demás.
        handled = 0
        expected = self._channel_totals.get(total_key)

        async def delete_in_channel(channel_id, msgs):
            nonlocal deleted, handled
            rate_state = paces.setdefault(channel_id, {"extra_wait": 0.0})
            for msg in msgs:
                if not self._is_running:
                    return
                if await self.delete_message(session, channel_id, msg["id"], rate_state):
                    deleted += 1
                    self.total_deleted += 1
                    preview = (msg.get("content") or "[adjunto/embed]")[:40]
                    self._log(f"{prefix}✓ #{self.total_deleted} borrado: {preview}")
                self._processed += 1
                handled += 1
                self._emit_progress()
                # Respetar la espera que pidieron las cabeceras X-RateLimit
                wait = rate_state["extra_wait"]
                rate_state["extra_wait"] = 0.0
                if wait > 0:
                    await self._sleep_interruptible(wait)

        self._log(f"{prefix}Buscando tus mensajes...")
        while self._is_running:
            result = await search_fn(max_id)
            if result is None:
                break
            _, msgs = result
            msgs = [m for m in msgs if m["id"] not in seen]
            if not msgs:
                self._log(f"{prefix}No quedan más mensajes. Borrados {deleted}.")
                break
            seen.update(m["id"] for m in msgs)
            # Siguiente página: todo lo anterior al mensaje más antiguo de esta página
            max_id = min(msgs, key=lambda m: int(m["id"]))["id"]

            deletable = [m for m in msgs if self._is_deletable(m)]
            # Los no borrables (llamadas, sistema...) también cuentan en el total
            skipped = len(msgs) - len(deletable)
            self._processed += skipped
            handled += skipped
            self._emit_progress()

            if group_by_channel:
                by_channel = {}
                for m in deletable:
                    by_channel.setdefault(m["channel_id"], []).append(m)
                await asyncio.gather(*(delete_in_channel(cid, ms) for cid, ms in by_channel.items()))
            else:
                await delete_in_channel(total_key, deletable)

        # Si la búsqueda contó de más, ajustar el total para poder llegar al 100%
        if expected is not None and self._is_running and handled < expected:
            self._grand_total -= expected - handled
            self._emit_progress()
        return deleted

    async def _clean_channel(self, session, channel_id, user_id, label=""):
        """Borrar los mensajes del usuario en un DM/canal (búsqueda por autor)."""
        return await self._paginate_and_delete(
            session,
            lambda max_id: self._search_channel(session, channel_id, user_id, max_id),
            channel_id, label, group_by_channel=False)

    async def _clean_guild(self, session, guild_id, user_id, label=""):
        """Borrar todos los mensajes del usuario en un servidor (todos sus canales)."""
        return await self._paginate_and_delete(
            session,
            lambda max_id: self._search_guild(session, guild_id, user_id, max_id),
            guild_id, label, group_by_channel=True)

    async def _run_dm_deletion(self, session, channels, user_id, names):
        """Cuenta primero y luego borra en paralelo los DMs dados.
        Compartido por 'Borrar todo' y 'borrar varios seleccionados'.
        channels: lista de dicts con al menos 'id'. names: nombre legible de cada uno."""
        name_by_id = {c["id"]: n for c, n in zip(channels, names)}
        self.total_dm_count = len(channels)
        await self._count_all(session, channels, user_id, names)
        # Saltar los chats donde la búsqueda dice que no hay nada (los no contados sí se procesan)
        channels = [c for c in channels if self._channel_totals.get(c["id"], 1) > 0]
        self.total_dm_count = len(channels)
        self._log(f"Borrando en {self.total_dm_count} DMs, {self.PARALLEL_DMS} a la vez...")

        sem = asyncio.Semaphore(self.PARALLEL_DMS)

        async def worker(channel):
            async with sem:
                if not self._is_running:
                    return
                name = name_by_id.get(channel["id"], "DM")
                self._log(f"→ Empezando DM con {name}")
                count = await self._clean_channel(session, channel["id"], user_id, label=name)
                self.completed_dms += 1
                if count > 0:
                    self._log(f"✓ {count} mensajes borrados con {name} "
                              f"({self.completed_dms}/{self.total_dm_count} DMs terminados)")

        await asyncio.gather(*(worker(c) for c in channels))

    async def delete_all_dms(self):
        headers = {"Authorization": await self.get_token()}
        self.total_deleted = 0
        self.completed_dms = 0

        connector = aiohttp.TCPConnector(limit=self.PARALLEL_DMS * 2)
        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT, connector=connector) as session:
            try:
                async with session.get(f"{API}/users/@me/channels", headers=headers) as resp:
                    if resp.status != 200:
                        self._error(f"No se pudo obtener la lista de DMs: HTTP {resp.status}")
                        return
                    channels = await resp.json()

                user_id = await self._get_user_id(session)
                if not user_id:
                    self._error("No se pudo obtener la información del usuario")
                    return

                dm_channels = [c for c in channels if self._is_dm_channel(c)]
                self._log(f"Encontrados {len(dm_channels)} DMs. Contando primero tus mensajes...")
                await self._run_dm_deletion(session, dm_channels, user_id,
                                            [self._dm_name(c) for c in dm_channels])

                if self._is_running:
                    self._log(
                        f"🎉 ¡Todos los DMs limpios!\n"
                        f"✓ DMs procesados: {self.completed_dms}/{self.total_dm_count}\n"
                        f"✓ Total de mensajes borrados: {self.total_deleted}"
                    )
                else:
                    self._log(
                        f"¡Proceso detenido!\n"
                        f"{self.completed_dms}/{self.total_dm_count} DMs limpiados.\n"
                        f"Total: {self.total_deleted} mensajes borrados."
                    )
            except Exception as e:
                self._error(f"Error durante el borrado de DMs: {str(e)}")

    async def delete_dms(self, channels):
        """channels: lista de {"id","name"}. Borra tus mensajes en cada DM seleccionado."""
        self.total_deleted = 0
        self.completed_dms = 0
        connector = aiohttp.TCPConnector(limit=self.PARALLEL_DMS * 2)
        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT, connector=connector) as session:
            try:
                user_id = await self._get_user_id(session)
                if not user_id:
                    self._error("No se pudo obtener la información del usuario")
                    return
                self._log(f"Contando tus mensajes en {len(channels)} DM(s) seleccionados...")
                await self._run_dm_deletion(session, channels, user_id,
                                            [c.get("name", "DM") for c in channels])
                if self._is_running:
                    self._log(f"🎉 ¡Listo! ✓ Total de mensajes borrados: {self.total_deleted}")
                else:
                    self._log(f"¡Proceso detenido! Total: {self.total_deleted} mensajes borrados.")
            except Exception as e:
                self._error(f"Error durante el borrado de DMs: {str(e)}")

    # ------------------------------------------------------------------
    # Servidores
    # ------------------------------------------------------------------
    # Usa la búsqueda por servidor de Discord filtrada por autor, que devuelve
    # solo tus mensajes en todos los canales e hilos del servidor.

    async def _fetch_guilds(self):
        """Servidores de la cuenta, o None (tras avisar) si Discord no los da."""
        headers = {"Authorization": await self.get_token()}
        try:
            async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
                async with session.get(f"{API}/users/@me/guilds", headers=headers) as resp:
                    if resp.status != 200:
                        self._error(f"No se pudo obtener la lista de servidores: HTTP {resp.status}")
                        return None
                    return await resp.json()
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
            self._error(f"Error al obtener la lista de servidores: {e}")
            return None

    async def get_server_list(self):
        guilds = await self._fetch_guilds()
        if guilds is None:
            return
        self._list_ready([
            _list_item(g["id"], g.get("name", "Servidor desconocido"),
                       [guild_icon(g["id"], g["icon"])] if g.get("icon") else [])
            for g in guilds])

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

    async def _search_messages(self, session, base_url, max_id, place):
        """Una página (25) de resultados de la búsqueda por autor, del más nuevo
        al más viejo. `base_url` ya trae los filtros (?author_id=...); `place` es
        el texto para los avisos de indexado.
        Devuelve (total_resultados, mensajes) o None si falla."""
        url = base_url + (f"&max_id={max_id}" if max_id else "")
        headers = {"Authorization": await self.get_token()}
        for attempt in range(10):
            if not self._is_running:
                return None
            await self._wait_global()
            try:
                async with session.get(url, headers=headers) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return int(data.get("total_results", 0)), self._extract_hits(data)
                    if resp.status in (202, 429):
                        await self._handle_rate_limit(resp, place)
                        continue
                    if resp.status >= 500:
                        await self._sleep_interruptible(1 + attempt)
                        continue
                    self._log(f"No se pudo buscar: HTTP {resp.status}")
                    return None
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                self._log(f"Error de red al buscar, reintentando: {e}")
                await self._sleep_interruptible(1 + attempt)
        return None

    async def _search_guild(self, session, guild_id, user_id, max_id=None):
        """Página de mensajes del usuario en un servidor (todos sus canales e hilos)."""
        base = (f"{API}/guilds/{guild_id}/messages/search"
                f"?author_id={user_id}&include_nsfw=true")
        return await self._search_messages(session, base, max_id, "este servidor")

    async def _search_channel(self, session, channel_id, user_id, max_id=None):
        """Página de mensajes del usuario en un DM/canal concreto."""
        base = (f"{API}/channels/{channel_id}/messages/search"
                f"?author_id={user_id}")
        return await self._search_messages(session, base, max_id, "este chat")

    async def delete_guilds(self, guilds):
        """guilds: lista de {"id", "name"}. Borra los mensajes del usuario en cada uno."""
        self.total_deleted = 0
        self.completed_dms = 0
        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
            try:
                user_id = await self._get_user_id(session)
                if not user_id:
                    self._error("No se pudo obtener la información del usuario")
                    return
                self._log(f"Contando tus mensajes en {len(guilds)} servidor(es)...")
                await self._count_guilds(session, guilds, user_id, [g["name"] for g in guilds])
                guilds = [g for g in guilds if self._channel_totals.get(g["id"], 1) > 0]

                # La búsqueda tiene un límite estricto, así que los servidores van
                # de uno en uno; dentro de cada servidor, los canales en paralelo.
                for i, g in enumerate(guilds, 1):
                    if not self._is_running:
                        break
                    self._log(f"→ Servidor {i}/{len(guilds)}: {g['name']}")
                    count = await self._clean_guild(session, g["id"], user_id, label=g["name"])
                    self.completed_dms += 1
                    if count:
                        self._log(f"✓ {count} mensajes borrados en {g['name']}")

                if self._is_running:
                    self._log(f"🎉 ¡Listo! ✓ Total de mensajes borrados: {self.total_deleted}")
                else:
                    self._log(f"¡Proceso detenido! Total: {self.total_deleted} mensajes borrados.")
            except Exception as e:
                self._error(f"Error al borrar mensajes del servidor: {str(e)}")

    async def delete_all_guilds(self):
        guilds = await self._fetch_guilds()
        if guilds is None:
            return
        await self.delete_guilds([{"id": g["id"], "name": g.get("name", "Servidor desconocido")}
                                  for g in guilds])

    async def main(self):
        if not await self.get_token():
            return
        servers = self.mode == "servers"
        if self.selected_channels:
            await (self.delete_guilds(self.selected_channels) if servers
                   else self.delete_dms(self.selected_channels))
        elif self.delete_all:
            await (self.delete_all_guilds() if servers else self.delete_all_dms())
        else:
            self._emit("list_loading", mode=self.mode)
            await (self.get_server_list() if servers else self.get_dm_channels())


# ----------------------------------------------------------------------
# Búsqueda de tokens
# ----------------------------------------------------------------------
async def get_discord_token(should_stop=None):
    """Buscar y validar los tokens de las instalaciones de Discord del equipo.

    should_stop: función opcional sin argumentos que devuelve True para cancelar
    la búsqueda (por ejemplo, al cerrar la ventana de login).
    Devuelve la lista de tokens válidos encontrados.
    """
    def cancelled():
        return should_stop is not None and should_stop()

    roaming = os.getenv('APPDATA')
    if not roaming:
        return []
    discord_paths = [
        os.path.join(roaming, "Discord"),
        os.path.join(roaming, "discordcanary"),
        os.path.join(roaming, "discordptb"),
    ]

    tokens = []              # tokens válidos, en orden de aparición
    seen_candidates = set()  # tokens ya comprobados: no validar dos veces el mismo

    async def try_add(candidate):
        if candidate in seen_candidates:
            return
        seen_candidates.add(candidate)
        if await validate_token(candidate):
            tokens.append(candidate)

    for discord_path in discord_paths:
        if cancelled():
            break
        # Un fallo en una instalación no debe cortar la búsqueda en las demás
        try:
            if not os.path.exists(discord_path):
                continue
            local_state_path = os.path.join(discord_path, "Local State")
            if not os.path.exists(local_state_path):
                continue
            with open(local_state_path, "r", encoding="utf-8") as file:
                encrypted_key = json.loads(file.read())["os_crypt"]["encrypted_key"]
            key = win32crypt.CryptUnprotectData(base64.b64decode(encrypted_key)[5:], None, None, None, 0)[1]

            leveldb_path = os.path.join(discord_path, "Local Storage", "leveldb")
            if not os.path.exists(leveldb_path):
                continue

            for file_name in os.listdir(leveldb_path):
                if cancelled():
                    break
                if not (file_name.endswith(".log") or file_name.endswith(".ldb")):
                    continue
                try:
                    with open(os.path.join(leveldb_path, file_name), "r", errors="ignore") as file:
                        for line in file:
                            if cancelled():
                                break
                            # Tokens cifrados (formato nuevo de Discord)
                            for enc in re.findall(r"dQw4w9WgXcQ:[^\"]*", line):
                                if cancelled():
                                    break
                                try:
                                    raw = base64.b64decode(enc.split('dQw4w9WgXcQ:')[1].encode())
                                    cipher = AES.new(key, AES.MODE_GCM, raw[3:15])
                                    decrypted = cipher.decrypt(raw[15:])[:-16].decode()
                                except (ValueError, KeyError, IndexError):
                                    # base64/AES/decode inválidos: no es un token legible
                                    continue
                                await try_add(decrypted)
                            # Tokens en texto plano (formato antiguo)
                            for candidate in re.findall(r"[\w-]{24}\.[\w-]{6}\.[\w-]{27}|mfa\.[\w-]{84}", line):
                                if cancelled():
                                    break
                                await try_add(candidate)
                except OSError:
                    # Un archivo ilegible no corta el resto de la carpeta
                    continue
        except Exception:
            continue

    return tokens


async def validate_token(token):
    try:
        headers = {"Authorization": token}
        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
            async with session.get(f"{API}/users/@me", headers=headers) as response:
                return response.status == 200
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return False


async def _fetch_account(session, token):
    """Cuenta de un token ({id, username, avatar, token}) o None si no vale."""
    try:
        async with session.get(f"{API}/users/@me", headers={"Authorization": token}) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        return None
    return {"id": data["id"],
            "username": data.get("global_name") or data.get("username", "?"),
            "avatar": user_avatar(data["id"], data.get("avatar"), data.get("discriminator")),
            "token": token}


async def find_accounts():
    """Cuentas de Discord con sesión abierta en este equipo, una por cuenta.

    Una misma cuenta puede tener varios tokens válidos (sesiones distintas,
    Canary/PTB, token rotado que aún no ha caducado); se queda el primero."""
    tokens = await get_discord_token()
    if not tokens:
        return []
    async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
        accounts = await asyncio.gather(*(_fetch_account(session, t) for t in tokens))
    unique = {}
    for account in accounts:
        if account and account["id"] not in unique:
            unique[account["id"]] = account
    return list(unique.values())
