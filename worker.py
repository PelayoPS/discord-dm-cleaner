"""Tareas de la app: cargar la lista de DMs/servidores, contar tus mensajes y
borrarlos, con su progreso. La red va por `discord_api.DiscordApi`.

No depende de ninguna interfaz: informa de lo que pasa llamando a
`emit(kind, **datos)`, y quien lo usa decide cómo mostrarlo.

Eventos que emite el worker:
- "list_loading" {mode}          empieza a cargarse la lista de DMs/servidores
- "list_ready"   {mode, items}   lista cargada (ver `_list_item`)
- "log"          {text}          línea para el registro
- "progress"     {current, total}
- "error"        {message}
- "finished"     {}              la tarea terminó (siempre, incluso tras un error)
"""

import asyncio
import random
import threading
import traceback
from dataclasses import dataclass

import aiohttp

from discord_api import ApiError, DiscordApi, group_icon, guild_icon, user_avatar

# Tipos de mensaje que el autor puede borrar: normal, respuesta y resultado de encuesta.
# El resto (llamadas, "se unió", fijados...) son mensajes de sistema.
DELETABLE_MESSAGE_TYPES = {0, 19, 46}

# Tipos de canal de Discord relevantes para la app.
GUILD_TEXT_CHANNEL = 0   # canal de texto de un servidor (o privado con destinatarios)
DM_CHANNEL = 1           # mensaje directo con una sola persona
GROUP_CHANNEL = 3        # grupo de varios destinatarios

MAX_GROUP_AVATARS = 4    # avatares que se combinan en el icono de un grupo sin icono
MESSAGE_PREVIEW_CHARS = 40

# Prefijo del error que se muestra si un borrado falla de forma inesperada
DM_FAILURE = "Error durante el borrado de DMs"
GUILD_FAILURE = "Error al borrar mensajes del servidor"

# Errores de red al pedir una lista a Discord
NETWORK_ERRORS = (aiohttp.ClientError, asyncio.TimeoutError, ValueError)


def _list_item(item_id, name, avatars):
    """Elemento de la lista de DMs/servidores tal y como lo recibe la interfaz.
    `avatars` tiene 0..4 imágenes: varias se combinan en un icono de grupo."""
    return {"id": item_id, "name": name, "avatars": avatars}


def _snowflake(value):
    """ID de Discord como entero (0 si falta o no es válido); sirve para ordenar."""
    try:
        return int(value) if value else 0
    except (ValueError, TypeError):
        return 0


# ----------------------------------------------------------------------
# Canales DM: qué se muestra de cada uno
# ----------------------------------------------------------------------
def _is_dm_channel(channel):
    """¿Es un canal que mostramos como DM? DM directo, grupo, o canal de
    texto privado con destinatarios."""
    ctype = channel.get("type", GUILD_TEXT_CHANNEL)
    return (ctype in (DM_CHANNEL, GROUP_CHANNEL)
            or (ctype == GUILD_TEXT_CHANNEL and "recipients" in channel))


def _dm_name(channel):
    """Nombre visible de un canal DM/grupo."""
    ctype = channel.get("type", GUILD_TEXT_CHANNEL)
    recipients = channel.get("recipients") or []
    if ctype == DM_CHANNEL or (ctype == GUILD_TEXT_CHANNEL and len(recipients) == 1):
        if recipients:
            person = recipients[0]
            return person.get("global_name") or person.get("username", "Usuario desconocido")
        return "Usuario desconocido"
    if channel.get("name"):
        return channel["name"]
    if ctype == GROUP_CHANNEL and recipients:
        names = [p.get("global_name") or p.get("username", "Unknown") for p in recipients[:3]]
        name = f"Grupo: {', '.join(names)}"
        if len(recipients) > 3:
            name += f" +{len(recipients) - 3} más"
        return name
    return "Grupo desconocido" if ctype == GROUP_CHANNEL else "Chat de grupo"


def _dm_avatars(channel):
    """Avatares de un canal DM/grupo: el del usuario, el icono del grupo o,
    si el grupo no tiene icono, los de sus primeros miembros."""
    recipients = [p for p in channel.get("recipients") or [] if isinstance(p, dict)]
    if len(recipients) == 1 and channel.get("type") != GROUP_CHANNEL:
        person = recipients[0]
        return [user_avatar(person.get("id"), person.get("avatar"), person.get("discriminator"))]
    if channel.get("icon"):
        return [group_icon(channel["id"], channel["icon"])]
    return [user_avatar(p.get("id"), p.get("avatar"), p.get("discriminator"))
            for p in recipients[:MAX_GROUP_AVATARS]]


def _is_deletable(message):
    """¿Puede el autor borrar este mensaje? Solo los tipos borrables
    (normal, respuesta y resultado de encuesta); el resto son de sistema."""
    return message.get("type", 0) in DELETABLE_MESSAGE_TYPES


async def _search_total(search):
    """Total de resultados de una página de búsqueda, o None si falló."""
    result = await search
    return None if result is None else result[0]


async def _gather_limited(coroutines, limit):
    """Ejecutar `coroutines` con como mucho `limit` a la vez (None = todas)."""
    if limit is None:
        return await asyncio.gather(*coroutines)
    slots = asyncio.Semaphore(limit)

    async def run(coroutine):
        async with slots:
            return await coroutine

    return await asyncio.gather(*(run(c) for c in coroutines))


@dataclass(frozen=True)
class Pace:
    """Ritmo de borrado: cuánto esperar entre borrados y cuántos van a la vez.
    Cuanto más rápido, más límites de Discord y más riesgo de que marque la
    cuenta. El valor por defecto es el más rápido: sin pausas propias."""
    min_pause: float = 0.0               # segundos entre borrados de un mismo canal
    max_pause: float = 0.0               # (se elige al azar entre los dos)
    parallel_dms: int = 3                # DMs a la vez
    parallel_channels: int | None = None  # canales a la vez en un servidor (None = todos)

    def pause(self):
        """Pausa antes del próximo borrado, al azar dentro del rango para que
        los borrados no vayan a intervalos exactos."""
        return random.uniform(self.min_pause, self.max_pause)  # noqa: S311 - no es criptografía


@dataclass
class _Tally:
    """Recuento propio de un DM o servidor mientras se borra. Hace falta
    aparte de los totales del worker porque varios destinos se procesan en
    paralelo y comparten esos totales."""
    deleted: int = 0    # mensajes borrados
    handled: int = 0    # mensajes procesados: borrados, fallidos o de sistema


class DiscordWorker:
    """Ejecuta una tarea (cargar lista o borrar) en un hilo propio con su bucle
    asyncio. Solo hay una tarea a la vez; `stop()` la detiene cooperativamente."""

    def __init__(self, emit):
        self._emit = emit
        self._thread = None
        self._stop_requested = False
        self._pace = Pace()         # ritmo de la tarea actual (ver `start`)
        self.token = None
        self.total_deleted = 0
        self.total_targets = 0      # DMs o servidores de la tarea de borrado actual
        self.completed_targets = 0  # de esos, los ya terminados
        self._processed = 0
        self._grand_total = 0
        self._target_totals = {}    # id de DM/servidor -> mensajes contados
        self._user_id = None

    def set_token(self, token):
        self.token = token
        self._user_id = None        # el ID guardado era de la cuenta anterior

    def is_busy(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self, mode, channels=None, delete_all=False, pace=None):
        """Lanzar una tarea en `mode` ("dms" o "servers"): borrar en `channels`
        (lista de {"id","name"}), borrar en todos (`delete_all`) o, sin nada de
        eso, cargar la lista. `pace` es el ritmo de borrado (por defecto, el
        más rápido). Devuelve False si ya hay otra tarea en marcha."""
        if self.is_busy():
            return False
        self._stop_requested = False
        self._pace = pace or Pace()
        self._thread = threading.Thread(
            target=self._run, args=(mode, channels, delete_all), daemon=True)
        self._thread.start()
        return True

    def stop(self):
        self._stop_requested = True

    def _run(self, mode, channels, delete_all):
        try:
            asyncio.run(self._run_task(mode, channels, delete_all))
        except Exception as e:  # noqa: BLE001 - nada debe matar el hilo en silencio
            # Cualquier fallo inesperado se muestra en vez de matar el hilo en silencio.
            # La traza completa va a stderr para depurar; al usuario, solo el resumen.
            traceback.print_exc()
            self._error(f"Error inesperado: {e}")
        finally:
            self._emit("finished")

    async def _run_task(self, mode, channels, delete_all):
        if not self.token:
            return
        servers = mode == "servers"
        if channels:
            await (self.delete_guilds(channels) if servers else self.delete_dms(channels))
        elif delete_all:
            await (self.delete_all_guilds() if servers else self.delete_all_dms())
        else:
            self._emit("list_loading", mode=mode)
            await (self.load_server_list(mode) if servers else self.load_dm_list(mode))

    def _api(self, max_connections=None):
        """Cliente de Discord para esta tarea; se para cuando se pulsa Detener."""
        return DiscordApi(self.token, lambda: self._stop_requested, self._log, max_connections)

    async def _user_id_for(self, api):
        """ID de la cuenta, guardado para no pedirlo en cada tarea."""
        if not self._user_id:
            self._user_id = await api.current_user_id()
        return self._user_id

    def _log(self, text):
        self._emit("log", text=text)

    def _error(self, message):
        self._emit("error", message=message)

    def _progress(self, current, total):
        self._emit("progress", current=current, total=total)

    def _list_ready(self, mode, items):
        self._emit("list_ready", mode=mode, items=items)

    # ------------------------------------------------------------------
    # Listas de DMs y servidores
    # ------------------------------------------------------------------
    async def _fetch_dm_channels(self, api):
        """Canales DM de la cuenta, o None (tras avisar) si Discord no los da."""
        try:
            return [c for c in await api.dm_channels() if _is_dm_channel(c)]
        except ApiError as e:
            self._error(f"No se pudo obtener la lista de DMs: {e}")
        except NETWORK_ERRORS as e:
            self._error(f"Error al obtener la lista de DMs: {e}")
        return None

    async def _fetch_guilds(self, api):
        """Servidores de la cuenta, o None (tras avisar) si Discord no los da."""
        try:
            return await api.guilds()
        except ApiError as e:
            self._error(f"No se pudo obtener la lista de servidores: {e}")
        except NETWORK_ERRORS as e:
            self._error(f"Error al obtener la lista de servidores: {e}")
        return None

    async def load_dm_list(self, mode):
        async with self._api() as api:
            channels = await self._fetch_dm_channels(api)
        if channels is None:
            return
        # Ordenar como en Discord: el chat con el mensaje más reciente primero
        channels.sort(key=lambda c: _snowflake(c.get("last_message_id")), reverse=True)
        items = [_list_item(c["id"], _dm_name(c), _dm_avatars(c)) for c in channels]
        self._list_ready(mode, items)

    async def load_server_list(self, mode):
        async with self._api() as api:
            guilds = await self._fetch_guilds(api)
        if guilds is None:
            return
        self._list_ready(mode, [
            _list_item(g["id"], g.get("name", "Servidor desconocido"),
                       [guild_icon(g["id"], g["icon"])] if g.get("icon") else [])
            for g in guilds])

    # ------------------------------------------------------------------
    # Conteo previo (para que la barra muestre el porcentaje real)
    # ------------------------------------------------------------------
    async def _count_items(self, items, count_fn, noun):
        """Contar los mensajes del usuario en cada elemento ({id, name}) antes de
        borrar nada. count_fn: corrutina item -> int|None. noun: palabra para el
        aviso final."""
        self._target_totals = {}
        self._grand_total = 0
        self._processed = 0
        unknown = 0
        self._progress(0, max(len(items), 1))
        for position, item in enumerate(items, 1):
            if self._stop_requested:
                return
            found = await count_fn(item)
            if found is None:
                unknown += 1
            else:
                self._target_totals[item["id"]] = found
                self._grand_total += found
            self._progress(position, len(items))
            if len(items) > 1:
                self._log(f"Contando {position}/{len(items)}: {item['name']} -> "
                          f"{'?' if found is None else found} mensajes (total {self._grand_total})")
        self._log(f"📊 Total de mensajes a borrar: {self._grand_total}"
                  + (f" (+ {unknown} {noun} no se pudieron contar)" if unknown else ""))
        self._progress(0, max(self._grand_total, 1))

    async def _count_dms(self, api, channels, user_id):
        async def count(channel):
            return await _search_total(api.search_channel(channel["id"], user_id))
        await self._count_items(channels, count, "chats")

    async def _count_guilds(self, api, guilds, user_id):
        async def count(guild):
            return await _search_total(api.search_guild(guild["id"], user_id))
        await self._count_items(guilds, count, "servidores")

    def _emit_progress(self):
        if self._grand_total:
            # El conteo de la búsqueda puede no ser exacto; nunca pasar del 100%
            self._progress(self._processed, max(self._grand_total, self._processed))

    # ------------------------------------------------------------------
    # Borrado
    # ------------------------------------------------------------------
    async def _paginate_and_delete(self, api, search_fn, total_key, label, group_by_channel):
        """Bucle común de borrado por búsqueda de autor, compartido por DMs y
        servidores. search_fn(max_id) devuelve (total, mensajes) o None. En DMs
        se borra en un solo canal; en servidores se agrupa por canal y se borra
        en paralelo (cada canal tiene su propio límite). Devuelve cuántos se borraron."""
        prefix = f"[{label}] " if label else ""
        tally = _Tally()
        expected = self._target_totals.get(total_key)
        max_id = None
        seen = set()

        self._log(f"{prefix}Buscando tus mensajes...")
        while not self._stop_requested:
            result = await search_fn(max_id)
            if result is None:
                break
            messages = [m for m in result[1] if m["id"] not in seen]
            if not messages:
                self._log(f"{prefix}No quedan más mensajes. Borrados {tally.deleted}.")
                break
            seen.update(m["id"] for m in messages)
            # Siguiente página: todo lo anterior al mensaje más antiguo de esta página
            max_id = min(messages, key=lambda m: int(m["id"]))["id"]
            await self._delete_page(api, messages, total_key, group_by_channel, tally, prefix)

        self._settle_total(expected, tally)
        return tally.deleted

    async def _delete_page(self, api, messages, total_key, group_by_channel, tally, prefix):
        """Borrar una página de resultados de búsqueda. Los mensajes de sistema
        (llamadas, "se unió"...) no se borran, pero cuentan como procesados.
        En servidores se agrupan por canal y los canales van en paralelo, hasta
        lo que permita el ritmo."""
        deletable = [m for m in messages if _is_deletable(m)]
        self._mark_processed(tally, len(messages) - len(deletable))
        if not group_by_channel:
            await self._delete_in_channel(api, total_key, deletable, tally, prefix)
            return
        by_channel = {}
        for message in deletable:
            by_channel.setdefault(message["channel_id"], []).append(message)
        await _gather_limited(
            [self._delete_in_channel(api, channel_id, channel_messages, tally, prefix)
             for channel_id, channel_messages in by_channel.items()],
            self._pace.parallel_channels)

    async def _delete_in_channel(self, api, channel_id, messages, tally, prefix):
        """Borrar `messages` de un canal uno a uno, con la pausa del ritmo
        elegido o la que pida Discord, la que sea mayor."""
        for message in messages:
            if self._stop_requested:
                return
            was_deleted, rate_limit_wait = await api.delete_message(channel_id, message["id"])
            if was_deleted:
                tally.deleted += 1
                self.total_deleted += 1
                preview = (message.get("content") or "[adjunto/embed]")[:MESSAGE_PREVIEW_CHARS]
                self._log(f"{prefix}✓ #{self.total_deleted} borrado: {preview}")
            self._mark_processed(tally, 1)
            pause = max(rate_limit_wait, self._pace.pause())
            if pause > 0:
                await api.sleep(pause)

    def _mark_processed(self, tally, count):
        """Sumar `count` mensajes procesados al total global y al del destino."""
        self._processed += count
        tally.handled += count
        self._emit_progress()

    def _settle_total(self, expected, tally):
        """Si la búsqueda contó de más, ajustar el total para poder llegar al 100%."""
        if expected is not None and not self._stop_requested and tally.handled < expected:
            self._grand_total -= expected - tally.handled
            self._emit_progress()

    async def _clean_channel(self, api, channel_id, user_id, label=""):
        """Borrar los mensajes del usuario en un DM/canal (búsqueda por autor)."""
        return await self._paginate_and_delete(
            api, lambda max_id: api.search_channel(channel_id, user_id, max_id),
            channel_id, label, group_by_channel=False)

    async def _clean_guild(self, api, guild_id, user_id, label=""):
        """Borrar todos los mensajes del usuario en un servidor (todos sus canales)."""
        return await self._paginate_and_delete(
            api, lambda max_id: api.search_guild(guild_id, user_id, max_id),
            guild_id, label, group_by_channel=True)

    async def _delete_in_dms(self, api, channels, user_id):
        """Cuenta primero y luego borra en paralelo en los DMs dados ({id, name})."""
        await self._count_dms(api, channels, user_id)
        # Saltar los chats donde la búsqueda dice que no hay nada (los no contados sí se procesan)
        channels = [c for c in channels if self._target_totals.get(c["id"], 1) > 0]
        self.total_targets = len(channels)
        self._log(f"Borrando en {self.total_targets} DMs, {self._pace.parallel_dms} a la vez...")

        async def clean(channel):
            if self._stop_requested:
                return
            name = channel["name"]
            self._log(f"→ Empezando DM con {name}")
            count = await self._clean_channel(api, channel["id"], user_id, label=name)
            self.completed_targets += 1
            if count > 0:
                self._log(f"✓ {count} mensajes borrados con {name} "
                          f"({self.completed_targets}/{self.total_targets} DMs terminados)")

        await _gather_limited([clean(c) for c in channels], self._pace.parallel_dms)

    async def _delete_in_guilds(self, api, guilds, user_id):
        """Cuenta primero y luego borra en los servidores dados ({id, name}).
        La búsqueda tiene un límite estricto, así que los servidores van de uno
        en uno; dentro de cada servidor, los canales en paralelo."""
        await self._count_guilds(api, guilds, user_id)
        guilds = [g for g in guilds if self._target_totals.get(g["id"], 1) > 0]
        self.total_targets = len(guilds)
        for position, guild in enumerate(guilds, 1):
            if self._stop_requested:
                break
            self._log(f"→ Servidor {position}/{self.total_targets}: {guild['name']}")
            count = await self._clean_guild(api, guild["id"], user_id, label=guild["name"])
            self.completed_targets += 1
            if count:
                self._log(f"✓ {count} mensajes borrados en {guild['name']}")

    async def _run_deletion(self, load_targets, delete_in, failure, summary=None, max_connections=None):
        """Lo común a todos los borrados: abrir la sesión, poner a cero los
        contadores, obtener los destinos ({id, name}) y el ID de la cuenta,
        borrar y escribir el resumen. Cualquier error se muestra con `failure`
        delante en vez de cortar el hilo.

        load_targets(api) -> lista de destinos, o None si no se pudo (ya avisó).
        delete_in(api, destinos, user_id) cuenta y borra."""
        self.total_deleted = 0
        self.total_targets = 0
        self.completed_targets = 0
        async with self._api(max_connections) as api:
            try:
                targets = await load_targets(api)
                if targets is None:
                    return
                user_id = await self._user_id_for(api)
                if not user_id:
                    self._error("No se pudo obtener la información del usuario")
                    return
                await delete_in(api, targets, user_id)
                self._log((summary or self._summary)())
            except Exception as e:  # noqa: BLE001 - último recurso: el fallo se muestra en el registro
                traceback.print_exc()
                self._error(f"{failure}: {e}")

    def _summary(self):
        if not self._stop_requested:
            return f"🎉 ¡Listo! ✓ Total de mensajes borrados: {self.total_deleted}"
        return f"¡Proceso detenido! Total: {self.total_deleted} mensajes borrados."

    def _all_dms_summary(self):
        if not self._stop_requested:
            return (f"🎉 ¡Todos los DMs limpios!\n"
                    f"✓ DMs procesados: {self.completed_targets}/{self.total_targets}\n"
                    f"✓ Total de mensajes borrados: {self.total_deleted}")
        return (f"¡Proceso detenido!\n"
                f"{self.completed_targets}/{self.total_targets} DMs limpiados.\n"
                f"Total: {self.total_deleted} mensajes borrados.")

    def _selected(self, targets, default_name, announcement):
        """Destinos elegidos en la interfaz, como `load_targets` de _run_deletion."""
        async def load(_api):
            self._log(announcement)
            return [{"id": t["id"], "name": t.get("name", default_name)} for t in targets]
        return load

    def _dm_connections(self):
        """Conexiones abiertas al borrar DMs: el doble de los DMs a la vez."""
        return self._pace.parallel_dms * 2

    # ------------------------------------------------------------------
    # Las cuatro formas de borrar
    # ------------------------------------------------------------------
    async def delete_dms(self, channels):
        """channels: lista de {"id","name"}. Borra tus mensajes en cada DM seleccionado."""
        announcement = f"Contando tus mensajes en {len(channels)} DM(s) seleccionados..."
        await self._run_deletion(self._selected(channels, "DM", announcement), self._delete_in_dms,
                                 DM_FAILURE, max_connections=self._dm_connections())

    async def delete_all_dms(self):
        async def all_dms(api):
            channels = await self._fetch_dm_channels(api)
            if channels is None:
                return None
            self._log(f"Encontrados {len(channels)} DMs. Contando primero tus mensajes...")
            return [{"id": c["id"], "name": _dm_name(c)} for c in channels]

        await self._run_deletion(all_dms, self._delete_in_dms, DM_FAILURE,
                                 summary=self._all_dms_summary, max_connections=self._dm_connections())

    async def delete_guilds(self, guilds):
        """guilds: lista de {"id", "name"}. Borra los mensajes del usuario en cada uno."""
        announcement = f"Contando tus mensajes en {len(guilds)} servidor(es)..."
        await self._run_deletion(self._selected(guilds, "Servidor desconocido", announcement),
                                 self._delete_in_guilds, GUILD_FAILURE)

    async def delete_all_guilds(self):
        async def all_guilds(api):
            guilds = await self._fetch_guilds(api)
            if guilds is None:
                return None
            self._log(f"Contando tus mensajes en {len(guilds)} servidor(es)...")
            return [{"id": g["id"], "name": g.get("name", "Servidor desconocido")} for g in guilds]

        await self._run_deletion(all_guilds, self._delete_in_guilds, GUILD_FAILURE)
