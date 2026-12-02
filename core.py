"""Lógica de red y borrado: el hilo de trabajo DiscordWorker y la búsqueda de
tokens de las instalaciones de Discord. Sin dependencias de la interfaz salvo
las clases de imagen de Qt que se usan para componer avatares.
"""

import asyncio
import base64
import json
import os
import re

import aiohttp
import win32crypt
from Crypto.Cipher import AES
from PyQt6.QtCore import QThread, pyqtSignal, Qt, QByteArray, QBuffer, QIODevice, QRectF
from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath

# Tiempo máximo de cualquier petición: sin esto una conexión colgada bloquea el hilo para siempre
HTTP_TIMEOUT = aiohttp.ClientTimeout(total=30)

# Tipos de mensaje que el autor puede borrar: normal, respuesta y resultado de encuesta.
# El resto (llamadas, "se unió", fijados...) son mensajes de sistema.
DELETABLE_MESSAGE_TYPES = {0, 19, 46}


class DiscordWorker(QThread):
    dm_list_ready = pyqtSignal(list)
    message_deleted = pyqtSignal(str)
    progress_update = pyqtSignal(int, int)
    error_occurred = pyqtSignal(str)
    dm_loading_progress = pyqtSignal(int, int)
    finished_deletion = pyqtSignal()

    PARALLEL_DMS = 3          # DMs procesados a la vez en "Borrar todo"
    MAX_LOG_LINES = 500       # limitar el registro para que la interfaz siga ágil

    def __init__(self, parent=None):
        super().__init__(parent)
        self.selected_channel = None
        self.delete_all = False
        self._is_running = True
        self._session = None
        self.token = None
        self.total_deleted = 0
        self.total_dm_count = 0
        self.completed_dms = 0
        self._processed = 0
        self._grand_total = 0
        self._channel_totals = {}
        self._user_id = None
        self._global_pause_until = 0.0
        self.mode = "dms"           # "dms" or "servers"
        self.selected_name = None
        self.selected_channels = None   # lista de {"id","name"} para borrar varios a la vez

    def set_token(self, token):
        self.token = token
        self._user_id = None        # el ID guardado era de la cuenta anterior

    def configure(self, mode, channel_id=None, delete_all=False, name=None, channels=None):
        """Preparar la siguiente tarea antes de llamar a start().
        channels: lista de {"id","name"} cuando se han seleccionado varios DMs/servidores."""
        self.mode = mode
        self.selected_channel = channel_id
        self.delete_all = delete_all
        self.selected_name = name
        self.selected_channels = channels
        self._is_running = True

    def stop(self):
        self._is_running = False

    def run(self):
        try:
            asyncio.run(self.main())
        except Exception as e:
            # Cualquier fallo inesperado se muestra en vez de matar el hilo en silencio
            self.error_occurred.emit(f"Error inesperado: {e}")

    async def get_token(self):
        return self.token

    def _log(self, text):
        self.message_deleted.emit(text)

    # ------------------------------------------------------------------
    # Avatares
    # ------------------------------------------------------------------
    async def get_composite_avatar(self, recipients):
        if not recipients or not self._session:
            return None

        try:
            # Usar como máximo 4 destinatarios
            target_recipients = recipients[:4]
            avatars = []

            for recipient in target_recipients:
                if not isinstance(recipient, dict):
                    continue
                user_id = recipient.get('id')
                avatar_id = recipient.get('avatar')
                discriminator = recipient.get('discriminator')

                # Descargar el avatar
                avatar_data = await self.get_avatar(user_id, avatar_id, discriminator)
                if avatar_data:
                    img = QImage()
                    img.loadFromData(avatar_data)
                    # Escalar a un tamaño estándar (64x64)
                    if not img.isNull():
                        avatars.append(img.scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

            if not avatars:
                # Si no hay avatares, usar el avatar azul por defecto
                # Así evitamos devolver None y mostrar un cuadro vacío
                default_data = await self.get_avatar("0", None, "0")  # Forzar el avatar por defecto
                if default_data:
                    return default_data
                return None

            # Crear la imagen compuesta (lienzo de 128x128)
            size = 128
            final_image = QImage(size, size, QImage.Format.Format_ARGB32)
            final_image.fill(Qt.GlobalColor.transparent)

            painter = QPainter(final_image)
            try:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)

                count = len(avatars)

                if count == 1:
                    # Normalmente no pasa en grupos, pero se contempla
                    painter.drawImage(QRectF(0, 0, size, size), avatars[0])
                elif count == 2:
                    # Estilo Discord: dos círculos superpuestos
                    # Avatar 1: arriba a la izquierda (fondo)
                    rect1 = QRectF(0, 0, size*0.66, size*0.66)
                    path1 = QPainterPath()
                    path1.addEllipse(rect1)

                    painter.save()
                    painter.setClipPath(path1)
                    painter.drawImage(rect1, avatars[0])
                    painter.restore()

                    # Avatar 2: abajo a la derecha (primer plano)
                    rect2 = QRectF(size*0.34, size*0.34, size*0.66, size*0.66)

                    # Dibujar el borde (recorte)
                    border_radius = (size * 0.66) / 2 + (size * 0.05)
                    path_border = QPainterPath()
                    path_border.addEllipse(rect2.center(), border_radius, border_radius)

                    painter.save()
                    painter.setClipPath(path_border)
                    painter.setBrush(QColor("#2C2F33"))  # Discord Dark BG
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.drawRect(QRectF(0, 0, size, size))
                    painter.restore()

                    # Dibujar el avatar 2
                    path2 = QPainterPath()
                    path2.addEllipse(rect2)

                    painter.save()
                    painter.setClipPath(path2)
                    painter.drawImage(rect2, avatars[1])
                    painter.restore()

                elif count == 3:
                    # 1 a la izquierda, 2 cuartos a la derecha
                    painter.drawImage(QRectF(0, 0, size/2, size), avatars[0])
                    painter.drawImage(QRectF(size/2, 0, size/2, size/2), avatars[1])
                    painter.drawImage(QRectF(size/2, size/2, size/2, size/2), avatars[2])

                elif count >= 4:
                    # Cuadrícula 2x2
                    painter.drawImage(QRectF(0, 0, size/2, size/2), avatars[0])
                    painter.drawImage(QRectF(size/2, 0, size/2, size/2), avatars[1])
                    painter.drawImage(QRectF(0, size/2, size/2, size/2), avatars[2])
                    painter.drawImage(QRectF(size/2, size/2, size/2, size/2), avatars[3])

            finally:
                painter.end()
                del painter

            # Convertir la imagen a bytes (PNG)
            byte_array = QByteArray()
            buffer = QBuffer(byte_array)
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            final_image.save(buffer, "PNG")
            return byte_array.data()
        except Exception as e:
            self._log(f"Error al crear el avatar compuesto: {e}")
            return None

    async def get_avatar(self, user_id, avatar_id, discriminator=None, channel_id=None):
        if not self._session:
            return None

        url = None
        if user_id:
            if avatar_id:
                # Avatar personalizado del usuario
                url = f"https://cdn.discordapp.com/avatars/{user_id}/{avatar_id}.png?size=128"
            else:
                # Avatar por defecto
                try:
                    if discriminator and str(discriminator) != "0":
                        index = int(discriminator) % 5
                    else:
                        index = (int(user_id) >> 22) % 6
                    url = f"https://cdn.discordapp.com/embed/avatars/{index}.png"
                except (ValueError, TypeError):
                    return None
        elif avatar_id and channel_id:
            # Icono de grupo (los grupos usan el endpoint channel-icons)
            url = f"https://cdn.discordapp.com/channel-icons/{channel_id}/{avatar_id}.png?size=128"

        if not url:
            # Si no hay URL (p. ej. grupo sin icono), devolver None
            return None

        try:
            async with self._session.get(url) as resp:
                if resp.status == 200:
                    return await resp.read()
                elif resp.status == 404 and user_id and avatar_id:
                    # Usar el avatar por defecto si falta el personalizado
                    return await self.get_avatar(user_id, None, discriminator)
        except (aiohttp.ClientError, asyncio.TimeoutError):
            # Usar también el avatar por defecto si hay error de conexión
            if user_id and avatar_id:
                return await self.get_avatar(user_id, None, discriminator)
        return None

    # ------------------------------------------------------------------
    # Clasificación de canales DM
    # ------------------------------------------------------------------
    @staticmethod
    def _is_dm_channel(channel):
        """¿Es un canal que mostramos como DM? DM directo, grupo, o canal de
        texto privado con destinatarios."""
        ctype = channel.get("type", 0)
        return ctype in (1, 3) or (ctype == 0 and "recipients" in channel)

    @staticmethod
    def _classify_dm(channel):
        """Único sitio que decide nombre, usuario y avatar de un canal DM/grupo.
        Devuelve (name, user_id, avatar_id, discriminator)."""
        ctype = channel.get("type", 0)
        recipients = channel.get("recipients") or []

        # DM directo (tipo 1) o canal privado con un único destinatario
        if ctype == 1 or (ctype == 0 and len(recipients) == 1):
            if recipients:
                r = recipients[0]
                name = r.get("global_name") or r.get("username", "Usuario desconocido")
                return name, r.get("id"), r.get("avatar"), r.get("discriminator")
            return "Usuario desconocido", None, None, None

        # Grupo (tipo 3) o canal con varios destinatarios
        name = channel.get("name")
        if not name:
            if ctype == 3 and recipients:
                names = [r.get("global_name") or r.get("username", "Unknown") for r in recipients[:3]]
                name = f"Grupo: {', '.join(names)}"
                if len(recipients) > 3:
                    name += f" +{len(recipients) - 3} más"
            else:
                name = "Grupo desconocido" if ctype == 3 else "Chat de grupo"
        return name, None, channel.get("icon"), None

    def _resolve_avatar(self, channel, user_id, avatar_id, discriminator):
        """Corrutina que descarga el avatar adecuado para un canal, o None si no
        hay nada que pedir."""
        if user_id:
            return self.get_avatar(user_id, avatar_id, discriminator)
        if avatar_id:
            return self.get_avatar(None, avatar_id, channel_id=channel["id"])
        if channel.get("type") == 3:
            return self.get_composite_avatar(channel.get("recipients", []))
        return None

    async def get_dm_channels(self):
        headers = {
            "Authorization": await self.get_token(),
            "Content-Type": "application/json",
        }

        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
            self._session = session
            try:
                async with session.get("https://discord.com/api/v9/users/@me/channels", headers=headers) as resp:
                    if resp.status != 200:
                        self.error_occurred.emit(f"No se pudo obtener la lista de DMs: HTTP {resp.status}")
                        return
                    channels = await resp.json()

                dm_channels = [c for c in channels if self._is_dm_channel(c)]
                total_channels = len(dm_channels)

                dm_list = []
                for idx, channel in enumerate(dm_channels, 1):
                    try:
                        self.dm_loading_progress.emit(idx, total_channels)

                        name, user_id, avatar_id, discriminator = self._classify_dm(channel)
                        avatar_coro = self._resolve_avatar(channel, user_id, avatar_id, discriminator)
                        avatar = await avatar_coro if avatar_coro is not None else None

                        dm_list.append({
                            'username': name,
                            'id': channel['id'],
                            'user_id': user_id,
                            'avatar': avatar,
                            'type': channel.get("type", 0),
                            'last_message_id': channel.get('last_message_id', '0'),
                        })

                        # Pequeña pausa para no bloquear la interfaz
                        await asyncio.sleep(0.05)
                    except Exception as e:
                        self._log(f"Error al procesar el canal {channel.get('id', 'desconocido')}: {e}")
                        continue

                # Ordenar como en Discord, por el mensaje más reciente
                # Un last_message_id mayor significa un mensaje más nuevo
                def sort_key(x):
                    last_msg_id = x.get('last_message_id', '0')
                    try:
                        return int(last_msg_id) if last_msg_id else 0
                    except (ValueError, TypeError):
                        return 0

                self.dm_list_ready.emit(sorted(dm_list, key=sort_key, reverse=True))
            except Exception as e:
                self.error_occurred.emit(f"Error al obtener la lista de DMs: {str(e)}")
            finally:
                self._session = None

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
        except Exception:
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
        url = f"https://discord.com/api/v9/channels/{channel_id}/messages/{message_id}"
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
        async with session.get("https://discord.com/api/v9/users/@me", headers=headers) as resp:
            if resp.status != 200:
                return None
            self._user_id = (await resp.json())["id"]
            return self._user_id

    async def _count_my_messages(self, session, channel_id, user_id):
        """Preguntar a la búsqueda de Discord cuántos mensajes escribió el usuario en este canal.
        Devuelve un número, o None si Discord no lo facilita."""
        url = (f"https://discord.com/api/v9/channels/{channel_id}/messages/search"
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
        self.progress_update.emit(0, max(len(items), 1))
        for i, item in enumerate(items, 1):
            if not self._is_running:
                return
            n = await count_fn(item)
            if n is None:
                unknown += 1
            else:
                self._channel_totals[item["id"]] = n
                self._grand_total += n
            self.progress_update.emit(i, len(items))
            if len(items) > 1:
                self._log(f"Contando {i}/{len(items)}: {names[i-1]} -> "
                          f"{'?' if n is None else n} mensajes (total {self._grand_total})")
        self._log(f"📊 Total de mensajes a borrar: {self._grand_total}"
                  + (f" (+ {unknown} {noun} no se pudieron contar)" if unknown else ""))
        self.progress_update.emit(0, max(self._grand_total, 1))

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
            self.progress_update.emit(self._processed, max(self._grand_total, self._processed))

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
                async with session.get("https://discord.com/api/v9/users/@me/channels", headers=headers) as resp:
                    if resp.status != 200:
                        self.error_occurred.emit(f"No se pudo obtener la lista de DMs: HTTP {resp.status}")
                        return
                    channels = await resp.json()

                user_id = await self._get_user_id(session)
                if not user_id:
                    self.error_occurred.emit("No se pudo obtener la información del usuario")
                    return

                dm_channels = [c for c in channels if self._is_dm_channel(c)]
                self._log(f"Encontrados {len(dm_channels)} DMs. Contando primero tus mensajes...")
                await self._run_dm_deletion(session, dm_channels, user_id,
                                            [self._classify_dm(c)[0] for c in dm_channels])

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
                self.error_occurred.emit(f"Error durante el borrado de DMs: {str(e)}")
            finally:
                self.finished_deletion.emit()

    async def delete_dms(self, channels):
        """channels: lista de {"id","name"}. Borra tus mensajes en cada DM seleccionado."""
        self.total_deleted = 0
        self.completed_dms = 0
        connector = aiohttp.TCPConnector(limit=self.PARALLEL_DMS * 2)
        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT, connector=connector) as session:
            try:
                user_id = await self._get_user_id(session)
                if not user_id:
                    self.error_occurred.emit("No se pudo obtener la información del usuario")
                    return
                self._log(f"Contando tus mensajes en {len(channels)} DM(s) seleccionados...")
                await self._run_dm_deletion(session, channels, user_id,
                                            [c.get("name", "DM") for c in channels])
                if self._is_running:
                    self._log(f"🎉 ¡Listo! ✓ Total de mensajes borrados: {self.total_deleted}")
                else:
                    self._log(f"¡Proceso detenido! Total: {self.total_deleted} mensajes borrados.")
            except Exception as e:
                self.error_occurred.emit(f"Error durante el borrado de DMs: {str(e)}")
            finally:
                self.finished_deletion.emit()

    async def delete_messages(self, channel_id):
        self.total_deleted = 0
        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
            try:
                user_id = await self._get_user_id(session)
                if not user_id:
                    self.error_occurred.emit("No se pudo obtener la información del usuario")
                    return
                self._log("Contando tus mensajes en este DM...")
                await self._count_all(session, [{"id": channel_id}], user_id, [""])
                count = await self._clean_channel(session, channel_id, user_id)
                if self._is_running:
                    self._log(f"¡Borrado del DM completado!\n✓ Mensajes borrados: {count}")
                else:
                    self._log(f"¡Proceso detenido! Total: {count} mensajes borrados.")
            except Exception as e:
                self.error_occurred.emit(f"Error al borrar mensajes: {str(e)}")
            finally:
                self.finished_deletion.emit()

    # ------------------------------------------------------------------
    # Servidores
    # ------------------------------------------------------------------
    # Usa la búsqueda por servidor de Discord filtrada por autor, que devuelve
    # solo tus mensajes en todos los canales e hilos del servidor.

    async def get_server_list(self):
        headers = {"Authorization": await self.get_token()}
        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
            self._session = session
            try:
                async with session.get("https://discord.com/api/v9/users/@me/guilds", headers=headers) as resp:
                    if resp.status != 200:
                        self.error_occurred.emit(f"No se pudo obtener la lista de servidores: HTTP {resp.status}")
                        return
                    guilds = await resp.json()

                server_list = []
                for idx, g in enumerate(guilds, 1):
                    self.dm_loading_progress.emit(idx, len(guilds))
                    icon = None
                    if g.get("icon"):
                        try:
                            url = f"https://cdn.discordapp.com/icons/{g['id']}/{g['icon']}.png?size=128"
                            async with session.get(url) as r:
                                if r.status == 200:
                                    icon = await r.read()
                        except Exception:
                            icon = None
                    server_list.append({
                        'username': g.get("name", "Servidor desconocido"),
                        'id': g["id"],
                        'user_id': None,
                        'avatar': icon,
                        'type': 'guild',
                    })
                self.dm_list_ready.emit(server_list)
            except Exception as e:
                self.error_occurred.emit(f"Error al obtener la lista de servidores: {str(e)}")
            finally:
                self._session = None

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
        base = (f"https://discord.com/api/v9/guilds/{guild_id}/messages/search"
                f"?author_id={user_id}&include_nsfw=true")
        return await self._search_messages(session, base, max_id, "este servidor")

    async def _search_channel(self, session, channel_id, user_id, max_id=None):
        """Página de mensajes del usuario en un DM/canal concreto."""
        base = (f"https://discord.com/api/v9/channels/{channel_id}/messages/search"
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
                    self.error_occurred.emit("No se pudo obtener la información del usuario")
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
                self.error_occurred.emit(f"Error al borrar mensajes del servidor: {str(e)}")
            finally:
                self.finished_deletion.emit()

    async def delete_all_guilds(self):
        headers = {"Authorization": await self.get_token()}
        try:
            async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
                async with session.get("https://discord.com/api/v9/users/@me/guilds", headers=headers) as resp:
                    if resp.status != 200:
                        self.error_occurred.emit(f"No se pudo obtener la lista de servidores: HTTP {resp.status}")
                        self.finished_deletion.emit()
                        return
                    guilds = [{"id": g["id"], "name": g.get("name", "Servidor desconocido")} for g in await resp.json()]
        except Exception as e:
            # Un fallo de red aquí ocurre antes de delete_guilds, que es quien
            # normalmente emite finished_deletion; emitirlo para no dejar los
            # botones bloqueados.
            self.error_occurred.emit(f"Error al obtener la lista de servidores: {e}")
            self.finished_deletion.emit()
            return
        await self.delete_guilds(guilds)

    async def main(self):
        if not await self.get_token():
            return

        if self.mode == "servers":
            if self.selected_channels:
                await self.delete_guilds(self.selected_channels)
            elif not self.selected_channel and not self.delete_all:
                await self.get_server_list()
            elif self.delete_all:
                await self.delete_all_guilds()
            else:
                await self.delete_guilds([{"id": self.selected_channel,
                                           "name": self.selected_name or "Servidor"}])
            return

        if self.selected_channels:
            await self.delete_dms(self.selected_channels)
        elif not self.selected_channel and not self.delete_all:
            await self.get_dm_channels()
        elif self.delete_all:
            await self.delete_all_dms()
        else:
            await self.delete_messages(self.selected_channel)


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
                                except Exception:
                                    continue
                                await try_add(decrypted)
                            # Tokens en texto plano (formato antiguo)
                            for candidate in re.findall(r"[\w-]{24}\.[\w-]{6}\.[\w-]{27}|mfa\.[\w-]{84}", line):
                                if cancelled():
                                    break
                                await try_add(candidate)
                except Exception:
                    # Un archivo ilegible no corta el resto de la carpeta
                    continue
        except Exception:
            continue

    return tokens


async def validate_token(token):
    try:
        headers = {"Authorization": token}
        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
            async with session.get("https://discord.com/api/v9/users/@me", headers=headers) as response:
                return response.status == 200
    except (aiohttp.ClientError, asyncio.TimeoutError):
        return False
