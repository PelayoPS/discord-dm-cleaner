import asyncio
import json
import aiohttp
import os
import base64
import re
import win32crypt
from PyQt6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout,
                            QHBoxLayout, QPushButton, QListWidget, QLabel,
                            QProgressBar, QMessageBox, QFrame, QStyle, QLineEdit,
                            QListWidgetItem, QAbstractItemView, QDialog, QLayout)
from PyQt6.QtCore import QThread, pyqtSignal, Qt, QSize, QTimer, QByteArray, QBuffer, QIODevice, QRectF, QEvent, QObject
from PyQt6.QtGui import QColor, QPixmap, QImage, QPainter, QPainterPath, QCursor
from Crypto.Cipher import AES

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
                    painter.setBrush(QColor("#2C2F33")) # Discord Dark BG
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
            print(f"Error al crear el avatar compuesto: {e}")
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

    async def get_dm_channels(self):
        headers = {
            "Authorization": await self.get_token(),
            "Content-Type": "application/json"
        }
        
        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
            self._session = session
            try:
                async with session.get("https://discord.com/api/v9/users/@me/channels", headers=headers) as resp:
                    if resp.status != 200:
                        self.error_occurred.emit(f"No se pudo obtener la lista de DMs: HTTP {resp.status}")
                        return
                    
                    channels = await resp.json()
                    
                    # Incluir todos los tipos de DM: directos, grupos y otros canales privados
                    dm_channels = []
                    for channel in channels:
                        channel_type = channel.get("type", 0)
                        # Tipo 1: DM directo, Tipo 3: grupo, Tipo 0: canal de texto (casos especiales)
                        if channel_type in [1, 3] or (channel_type == 0 and "recipients" in channel):
                            dm_channels.append(channel)
                    
                    total_channels = len(dm_channels)
                    
                    dm_list = []
                    for idx, channel in enumerate(dm_channels, 1):
                        try:
                            self.dm_loading_progress.emit(idx, total_channels)
                            
                            # Determinar el nombre según el tipo de canal
                            username = None
                            user_id = None
                            avatar_id = None
                            
                            if channel["type"] == 1:  # DM directo
                                if "recipients" in channel and len(channel["recipients"]) > 0:
                                    recipient = channel["recipients"][0]
                                    # Usar global_name si existe, si no el username
                                    username = recipient.get('global_name') or recipient.get('username', 'Usuario desconocido')
                                    user_id = recipient.get("id")
                                    avatar_id = recipient.get("avatar")
                            elif channel["type"] == 3:  # Grupo
                                # Para grupos, usar el campo name
                                username = channel.get("name")
                                if not username:
                                    # Si no hay name, formar el nombre con los destinatarios
                                    if "recipients" in channel and len(channel["recipients"]) > 0:
                                        recipient_names = [r.get('global_name') or r.get('username', 'Unknown') for r in channel["recipients"][:3]]
                                        username = f"Grupo: {', '.join(recipient_names)}"
                                        if len(channel["recipients"]) > 3:
                                            username += f" +{len(channel['recipients']) - 3} más"
                                    else:
                                        username = "Grupo desconocido"
                                user_id = None
                                avatar_id = channel.get("icon")
                            elif channel["type"] == 0 and "recipients" in channel:  # Canal DM privado
                                if len(channel["recipients"]) == 1:
                                    recipient = channel["recipients"][0]
                                    # Usar global_name si existe, si no el username
                                    username = recipient.get('global_name') or recipient.get('username', 'Usuario desconocido')
                                    user_id = recipient.get("id")
                                    avatar_id = recipient.get("avatar")
                                else:
                                    username = channel.get("name", "Chat de grupo")
                                    user_id = None
                                    avatar_id = channel.get("icon")
                            
                            # Valor por defecto si no hay nombre
                            if username is None:
                                username = "Canal desconocido"
                            
                            # Intentar obtener el avatar (personalizado o por defecto) si hay user_id
                            avatar_task = asyncio.create_task(
                                self.get_avatar(user_id, avatar_id, recipient.get("discriminator")) if user_id else (
                                    self.get_avatar(None, avatar_id, channel_id=channel["id"]) if avatar_id else (
                                        self.get_composite_avatar(channel.get("recipients", [])) if channel["type"] == 3 else asyncio.sleep(0)
                                    )
                                )
                            )
                            
                            
                            dm_list.append({
                                'username': username,
                                'id': channel['id'],
                                'user_id': user_id,  # Guardar también el ID del usuario
                                'avatar': await avatar_task if (user_id or avatar_id or channel["type"] == 3) else None,
                                'type': channel["type"],
                                'last_message_id': channel.get('last_message_id', '0')
                            })
                            
                            # Pequeña pausa para no bloquear la interfaz
                            await asyncio.sleep(0.05)

                        except Exception as e:
                            print(f"Error al procesar el canal {channel.get('id', 'desconocido')}: {e}")
                            continue
                    
                    # Ordenar como en Discord, por el mensaje más reciente
                    # Un last_message_id mayor significa un mensaje más nuevo
                    def sort_key(x):
                        last_msg_id = x.get('last_message_id', '0')
                        try:
                            return int(last_msg_id) if last_msg_id else 0
                        except (ValueError, TypeError):
                            return 0
                    
                    sorted_dm_list = sorted(dm_list, key=sort_key, reverse=True)
                    self.dm_list_ready.emit(sorted_dm_list)
                    
            except Exception as e:
                self.error_occurred.emit(f"Error al obtener la lista de DMs: {str(e)}")
            finally:
                self._session = None

    # ------------------------------------------------------------------
    # Motor de borrado rápido
    # ------------------------------------------------------------------
    # Discord limita el borrado de mensajes por canal. En vez de esperar un
    # tiempo fijo tras cada borrado, seguimos las cabeceras de límite de Discord
    # y adaptamos el ritmo: aceleramos mientras todo va bien y frenamos con un 429.
    # En "Borrar todo" procesamos varios DMs a la vez, porque cada canal tiene
    # su propio límite independiente.

    MIN_DELAY = 0.25          # ritmo más rápido permitido entre borrados en un canal (s)
    START_DELAY = 0.5         # ritmo inicial
    MAX_DELAY = 6.0           # ritmo más lento tras varios 429 seguidos
    PARALLEL_DMS = 3          # DMs procesados a la vez en "Borrar todo"
    MAX_LOG_LINES = 500       # limitar el registro para que la interfaz siga ágil

    async def _wait_global(self):
        """Esperar si Discord ha enviado un límite global."""
        loop = asyncio.get_running_loop()
        while self._is_running:
            remaining = getattr(self, "_global_pause_until", 0) - loop.time()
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

    async def delete_message(self, session, channel_id, message_id, pace):
        """Borrar un mensaje. `pace` guarda el ritmo actual de ese canal.
        Devuelve True si se borró, False si no."""
        url = f"https://discord.com/api/v9/channels/{channel_id}/messages/{message_id}"
        headers = {"Authorization": await self.get_token()}

        for attempt in range(8):
            if not self._is_running:
                return False
            await self._wait_global()
            try:
                async with session.delete(url, headers=headers) as resp:
                    if resp.status == 204:
                        # Acelerar poco a poco mientras todo va bien
                        pace["delay"] = max(self.MIN_DELAY, pace["delay"] * 0.93)
                        # Respetar el límite si Discord dice que está agotado
                        remaining = resp.headers.get("X-RateLimit-Remaining")
                        reset_after = resp.headers.get("X-RateLimit-Reset-After")
                        if remaining == "0" and reset_after:
                            pace["extra_wait"] = float(reset_after)
                        return True

                    if resp.status == 429:
                        try:
                            data = await resp.json()
                        except Exception:
                            data = {}
                        retry_after = float(data.get("retry_after") or resp.headers.get("Retry-After") or 1)
                        if data.get("global"):
                            loop = asyncio.get_running_loop()
                            self._global_pause_until = loop.time() + retry_after + 0.1
                        # Frenar este canal
                        pace["delay"] = min(self.MAX_DELAY, pace["delay"] * 1.5 + 0.2)
                        self._log(f"Límite de Discord: esperando {retry_after:.1f}s (ritmo ahora {pace['delay']:.2f}s/msg)")
                        await self._sleep_interruptible(retry_after + 0.1)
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

    def _log(self, text):
        self.message_deleted.emit(text)

    @staticmethod
    def _is_deletable(msg):
        """¿Puede el autor borrar este mensaje? Solo los tipos borrables
        (normal, respuesta y resultado de encuesta); el resto son de sistema."""
        return msg.get("type", 0) in DELETABLE_MESSAGE_TYPES

    async def _get_user_id(self, session):
        if getattr(self, "_user_id", None):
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
                        # 202 = Discord is still indexing this chat; 429 = rate limited
                        try:
                            data = await resp.json()
                        except Exception:
                            data = {}
                        retry_after = float(data.get("retry_after") or 2)
                        if resp.status == 429 and data.get("global"):
                            self._global_pause_until = asyncio.get_running_loop().time() + retry_after + 0.1
                        if resp.status == 202:
                            self._log(f"Discord está indexando este chat, esperando {retry_after:.0f}s...")
                        await self._sleep_interruptible(retry_after + 0.1)
                        continue
                    if resp.status >= 500:
                        await self._sleep_interruptible(1 + attempt)
                        continue
                    return None
            except (aiohttp.ClientError, asyncio.TimeoutError):
                await self._sleep_interruptible(1 + attempt)
        return None

    async def _count_all(self, session, channels, user_id, names):
        """Contar los mensajes del usuario en cada canal antes de borrar nada."""
        self._channel_totals = {}
        self._grand_total = 0
        self._processed = 0
        unknown = 0
        self.progress_update.emit(0, max(len(channels), 1))
        for i, ch in enumerate(channels, 1):
            if not self._is_running:
                return
            n = await self._count_my_messages(session, ch["id"], user_id)
            if n is None:
                unknown += 1
            else:
                self._channel_totals[ch["id"]] = n
                self._grand_total += n
            self.progress_update.emit(i, len(channels))
            if len(channels) > 1:
                self._log(f"Contando {i}/{len(channels)}: {names[i-1]} -> "
                          f"{'?' if n is None else n} mensajes (total {self._grand_total})")
        self._log(f"📊 Total de mensajes a borrar: {self._grand_total}"
                  + (f" (+ {unknown} chats no se pudieron contar)" if unknown else ""))
        self.progress_update.emit(0, max(self._grand_total, 1))

    def _emit_progress(self):
        if self._grand_total:
            # El conteo de la búsqueda puede no ser exacto; nunca pasar del 100%
            self.progress_update.emit(self._processed, max(self._grand_total, self._processed))

    async def _clean_channel(self, session, channel_id, user_id, label=""):
        """Borrar los mensajes del usuario en un DM/canal. Usa la búsqueda por
        autor de Discord, igual que en servidores: va directo a TUS mensajes en
        vez de paginar todo el historial (clave en chats enormes donde los tuyos
        están al fondo o son pocos). Devuelve cuántos se borraron."""
        deleted = 0
        max_id = None
        seen = set()
        pace = {"delay": self.START_DELAY, "extra_wait": 0.0}
        loop = asyncio.get_running_loop()
        prefix = f"[{label}] " if label else ""
        # Contador propio de este canal: en "Borrar todo" varios canales van en
        # paralelo y comparten self._processed, así que restar el compartido daría
        # un valor contaminado por los demás canales.
        handled = 0
        expected = self._channel_totals.get(channel_id)

        self._log(f"{prefix}Buscando tus mensajes...")
        while self._is_running:
            result = await self._search_channel(session, channel_id, user_id, max_id)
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

            mine = [m for m in msgs if self._is_deletable(m)]
            # Los no borrables (llamadas, sistema...) también cuentan en el total
            skipped = len(msgs) - len(mine)
            self._processed += skipped
            handled += skipped
            self._emit_progress()
            for msg in mine:
                if not self._is_running:
                    break
                started = loop.time()
                ok = await self.delete_message(session, channel_id, msg["id"], pace)
                if ok:
                    deleted += 1
                    self.total_deleted += 1
                    preview = (msg.get("content") or "[adjunto/embed]")[:40]
                    self._log(f"{prefix}✓ #{self.total_deleted} borrado: {preview}  "
                              f"(ritmo {pace['delay']:.2f}s/msg)")
                self._processed += 1
                handled += 1
                self._emit_progress()

                # Mantener el ritmo contando el tiempo que tardó la petición
                wait = max(pace["delay"] - (loop.time() - started), pace["extra_wait"])
                pace["extra_wait"] = 0.0
                if wait > 0:
                    await self._sleep_interruptible(wait)

        # Si la búsqueda contó de más, ajustar el total para poder llegar al 100%
        if expected is not None and self._is_running:
            if handled < expected:
                self._grand_total -= expected - handled
                self._emit_progress()
        return deleted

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

                dm_channels = [c for c in channels
                               if c.get("type", 0) in [1, 3] or (c.get("type", 0) == 0 and "recipients" in c)]
                self._log(f"Encontrados {len(dm_channels)} DMs. Contando primero tus mensajes...")
                await self._run_dm_deletion(session, dm_channels, user_id,
                                            [self._channel_name(c) for c in dm_channels])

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

    @staticmethod
    def _channel_name(channel):
        recipients = channel.get("recipients") or []
        if channel.get("type") == 3 or len(recipients) > 1:
            return channel.get("name") or "Chat de grupo"
        if recipients:
            r = recipients[0]
            return r.get("global_name") or r.get("username", "Usuario desconocido")
        return "Usuario desconocido"

    async def delete_messages(self, channel_id):
        self.total_deleted = 0
        timeout = aiohttp.ClientTimeout(total=30)
        async with aiohttp.ClientSession(timeout=timeout) as session:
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
                        try:
                            data = await resp.json()
                        except Exception:
                            data = {}
                        retry_after = float(data.get("retry_after") or 2)
                        if resp.status == 429 and data.get("global"):
                            self._global_pause_until = asyncio.get_running_loop().time() + retry_after + 0.1
                        if resp.status == 202:
                            self._log(f"Discord está indexando {place}, esperando {retry_after:.0f}s...")
                        else:
                            self._log(f"Límite de búsqueda: esperando {retry_after:.1f}s...")
                        await self._sleep_interruptible(retry_after + 0.1)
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

    async def _clean_guild(self, session, guild_id, user_id, label=""):
        """Borrar todos los mensajes del usuario en un servidor. Devuelve cuántos se borraron."""
        deleted = 0
        max_id = None
        seen = set()
        paces = {}          # un ritmo por canal: cada canal tiene su propio límite
        loop = asyncio.get_running_loop()
        prefix = f"[{label}] " if label else ""
        # Contador propio de este servidor (ver nota en _clean_channel): sus
        # canales van en paralelo y comparten self._processed.
        handled = 0
        expected = self._channel_totals.get(guild_id)

        async def delete_in_channel(channel_id, msgs):
            nonlocal deleted, handled
            pace = paces.setdefault(channel_id, {"delay": self.START_DELAY, "extra_wait": 0.0})
            for msg in msgs:
                if not self._is_running:
                    return
                started = loop.time()
                ok = await self.delete_message(session, channel_id, msg["id"], pace)
                if ok:
                    deleted += 1
                    self.total_deleted += 1
                    preview = (msg.get("content") or "[adjunto/embed]")[:40]
                    self._log(f"{prefix}✓ #{self.total_deleted} borrado: {preview}  "
                              f"(ritmo {pace['delay']:.2f}s/msg)")
                self._processed += 1
                handled += 1
                self._emit_progress()
                wait = max(pace["delay"] - (loop.time() - started), pace["extra_wait"])
                pace["extra_wait"] = 0.0
                if wait > 0:
                    await self._sleep_interruptible(wait)

        self._log(f"{prefix}Buscando tus mensajes...")
        while self._is_running:
            result = await self._search_guild(session, guild_id, user_id, max_id)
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
            skipped = len(msgs) - len(deletable)
            self._processed += skipped
            handled += skipped
            self._emit_progress()

            # Los canales tienen límites separados, así que se borra en paralelo
            by_channel = {}
            for m in deletable:
                by_channel.setdefault(m["channel_id"], []).append(m)
            await asyncio.gather(*(delete_in_channel(cid, ms) for cid, ms in by_channel.items()))

        if expected is not None and self._is_running:
            if handled < expected:
                self._grand_total -= expected - handled
                self._emit_progress()
        return deleted

    async def _count_guilds(self, session, guilds, user_id):
        self._channel_totals = {}
        self._grand_total = 0
        self._processed = 0
        unknown = 0
        self.progress_update.emit(0, max(len(guilds), 1))
        for i, g in enumerate(guilds, 1):
            if not self._is_running:
                return
            result = await self._search_guild(session, g["id"], user_id)
            n = None if result is None else result[0]
            if n is None:
                unknown += 1
            else:
                self._channel_totals[g["id"]] = n
                self._grand_total += n
            self.progress_update.emit(i, len(guilds))
            if len(guilds) > 1:
                self._log(f"Contando {i}/{len(guilds)}: {g['name']} -> "
                          f"{'?' if n is None else n} mensajes (total {self._grand_total})")
        self._log(f"📊 Total de mensajes a borrar: {self._grand_total}"
                  + (f" (+ {unknown} servidores no se pudieron contar)" if unknown else ""))
        self.progress_update.emit(0, max(self._grand_total, 1))

    async def delete_guilds(self, guilds):
        """guilds: lista de {"id", "name"}. Borra los mensajes del usuario en cada uno."""
        self.total_deleted = 0
        self.completed_dms = 0
        timeout = aiohttp.ClientTimeout(total=30)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            try:
                user_id = await self._get_user_id(session)
                if not user_id:
                    self.error_occurred.emit("No se pudo obtener la información del usuario")
                    return
                self._log(f"Contando tus mensajes en {len(guilds)} servidor(es)...")
                await self._count_guilds(session, guilds, user_id)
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

def glass_titlebar_button(text, w=30, h=22, danger=False):
    """Botón pequeño de la barra de título (cristal oscuro con borde neón)."""
    btn = QPushButton(text)
    btn.setFixedSize(w, h)
    hover = "#ff3b3b" if danger else "#39ff14"
    hover_bg = "rgba(120,20,20,0.85)" if danger else "rgba(24,58,44,0.85)"
    btn.setStyleSheet(f"""
        QPushButton {{
            background: rgba(10,26,20,0.80);
            color: #8ef5c0;
            font-weight: bold;
            border: 1px solid #1f8f63;
            border-radius: 6px;
            padding: 0;
        }}
        QPushButton:hover {{ border: 1px solid {hover}; color: #ffffff; background: {hover_bg}; }}
        QPushButton:pressed {{ background: rgba(8,22,17,0.9); }}
    """)
    return btn


class _TitleBar(QWidget):
    """Barra de título arrastrable; doble clic para maximizar/restaurar."""
    def __init__(self, win):
        super().__init__()
        self._win = win

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self._win.isMaximized():
            handle = self._win.windowHandle()
            if handle is not None:
                handle.startSystemMove()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._win._toggle_max()


class _ResizeFilter(QObject):
    """Permite redimensionar una ventana sin marco arrastrando los bordes."""
    MARGIN = 6

    def __init__(self, win):
        super().__init__(win)
        self._win = win

    def _edges_at(self, pos):
        rect = self._win.rect()
        m = self.MARGIN
        edges = Qt.Edge(0)
        if pos.x() <= m:
            edges |= Qt.Edge.LeftEdge
        elif pos.x() >= rect.width() - m:
            edges |= Qt.Edge.RightEdge
        if pos.y() <= m:
            edges |= Qt.Edge.TopEdge
        elif pos.y() >= rect.height() - m:
            edges |= Qt.Edge.BottomEdge
        return edges

    def _cursor_for(self, edges):
        L, R = Qt.Edge.LeftEdge, Qt.Edge.RightEdge
        T, B = Qt.Edge.TopEdge, Qt.Edge.BottomEdge
        if edges in (L | T, R | B):
            return Qt.CursorShape.SizeFDiagCursor
        if edges in (R | T, L | B):
            return Qt.CursorShape.SizeBDiagCursor
        if edges in (L, R):
            return Qt.CursorShape.SizeHorCursor
        if edges in (T, B):
            return Qt.CursorShape.SizeVerCursor
        return Qt.CursorShape.ArrowCursor

    def eventFilter(self, obj, event):
        if self._win.isMaximized():
            return False
        etype = event.type()
        if etype == QEvent.Type.MouseMove:
            pos = self._win.mapFromGlobal(QCursor.pos())
            self._win.setCursor(self._cursor_for(self._edges_at(pos)))
        elif etype == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            edges = self._edges_at(self._win.mapFromGlobal(QCursor.pos()))
            if edges != Qt.Edge(0):
                handle = self._win.windowHandle()
                if handle is not None:
                    handle.startSystemResize(edges)
                    return True
        return False


class DiscordMessageManager(QMainWindow):
    def __init__(self, token):
        super().__init__()
        self.setWindowTitle("Discord Evil")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setMinimumSize(1000, 700)
        self._maximized = False
        self.dm_channels = {}
        self.all_users = []
        self.token = token
        self.mode = "dms"            # "dms" or "servers"
        self._list_cache = {}        # mode -> last loaded list, so switching is instant
        # Hilo de trabajo (el token llega ya elegido desde la ventana de login)
        self.worker = DiscordWorker(self)
        self.worker.dm_list_ready.connect(self.update_dm_list)
        self.worker.message_deleted.connect(self.log_message)
        self.worker.progress_update.connect(self.update_progress)
        self.worker.error_occurred.connect(self.show_error)
        self.worker.dm_loading_progress.connect(self.update_loading_progress)
        self.worker.finished_deletion.connect(self.on_deletion_finished)
        # Red de seguridad: pase lo que pase (incluido un fallo de red que no
        # emita finished_deletion), reactivar los botones cuando el hilo acabe.
        self.worker.finished.connect(self.on_deletion_finished)
        self.init_ui()
        self.worker.set_token(token)
        # Cargar la lista de DMs nada más abrir la ventana
        self.load_dm_list()

    def init_ui(self):
        central_widget = QWidget()
        central_widget.setObjectName("centralwidget")
        self.setCentralWidget(central_widget)
        layout = QVBoxLayout(central_widget)
        layout.setSpacing(0)
        layout.setContentsMargins(1, 1, 1, 1)
        # Barra de título propia (estilo de la app)
        layout.addWidget(self._build_title_bar())
        # Contenedor principal
        content = QWidget()
        main_container = QHBoxLayout(content)
        main_container.setContentsMargins(12, 12, 12, 12)
        main_container.setSpacing(15)
        # Panel izquierdo: lista de DMs
        dm_frame = ModernFrame()
        dm_layout = QVBoxLayout(dm_frame)
        dm_layout.setSpacing(8)
        dm_layout.setContentsMargins(10, 10, 10, 10)
        # Título y caja de búsqueda
        header_layout = QVBoxLayout()
        header_layout.setSpacing(5)
        self.dm_label = QLabel("Lista de DMs:")
        self.dm_label.setStyleSheet("color: #8ef5c0; font-size: 13px; font-weight: bold;")
        title_row = QHBoxLayout()
        title_row.addWidget(self.dm_label)
        title_row.addStretch()
        self.mode_btn = ModernButton("Servidores", QStyle.StandardPixmap.SP_DirIcon)
        self.mode_btn.setFixedHeight(26)
        self.mode_btn.setToolTip("Cambiar entre DMs y servidores")
        self.mode_btn.clicked.connect(self.toggle_mode)
        title_row.addWidget(self.mode_btn)
        header_layout.addLayout(title_row)
        self.loading_label = QLabel("")
        self.loading_label.setStyleSheet("color: #0bd3b6; font-size: 11px;")
        header_layout.addWidget(self.loading_label)
        self.search_box = ModernSearchBox()
        self.search_box.setFixedHeight(26)
        self.search_box.textChanged.connect(self.filter_dm_list)
        header_layout.addWidget(self.search_box)
        dm_layout.addLayout(header_layout, 0)
        self.dm_list = ModernListWidget()
        self.dm_list.setMinimumWidth(300)
        # Selección múltiple: elegir varios DMs/servidores con Ctrl o Shift
        self.dm_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        dm_layout.addWidget(self.dm_list, 1)
        main_container.addWidget(dm_frame, 40)
        right_panel = QVBoxLayout()
        right_panel.setSpacing(10)
        button_frame = ModernFrame()
        button_layout = QHBoxLayout(button_frame)
        button_layout.setSpacing(10)
        button_layout.setContentsMargins(10, 10, 10, 10)
        self.delete_selected_btn = ModernButton("Borrar", QStyle.StandardPixmap.SP_DialogOkButton)
        self.delete_selected_btn.setToolTip("Borra los elementos seleccionados (elige varios con Ctrl o Shift)")
        self.delete_all_btn = ModernButton("Borrar todo", QStyle.StandardPixmap.SP_DialogYesButton)
        self.refresh_btn = ModernButton("Recargar", QStyle.StandardPixmap.SP_BrowserReload)
        self.stop_btn = ModernButton("Detener", QStyle.StandardPixmap.SP_DialogCancelButton)
        for btn in [self.delete_selected_btn, self.delete_all_btn, self.refresh_btn, self.stop_btn]:
            btn.setFixedHeight(26)
        self.stop_btn.setEnabled(False)
        button_layout.addWidget(self.delete_selected_btn)
        button_layout.addWidget(self.delete_all_btn)
        button_layout.addWidget(self.refresh_btn)
        button_layout.addWidget(self.stop_btn)
        right_panel.addWidget(button_frame, 0)
        progress_frame = ModernFrame()
        progress_layout = QVBoxLayout(progress_frame)
        progress_layout.setContentsMargins(10, 10, 10, 10)
        self.progress_bar = ModernProgressBar()
        self.progress_bar.setFixedHeight(25)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setFormat("%v / %m  (%p%)")
        self.progress_bar.setVisible(False)
        progress_layout.addWidget(self.progress_bar)
        right_panel.addWidget(progress_frame, 0)
        log_frame = ModernFrame()
        log_layout = QVBoxLayout(log_frame)
        log_layout.setSpacing(8)
        log_layout.setContentsMargins(10, 10, 10, 10)
        log_label = QLabel("Registro")
        log_label.setStyleSheet("color: #8ef5c0; font-size: 13px; font-weight: bold;")
        log_layout.addWidget(log_label, 0)
        self.log_list = ModernListWidget(is_log=True)
        log_layout.addWidget(self.log_list, 1)
        right_panel.addWidget(log_frame, 1)
        main_container.addLayout(right_panel, 60)
        layout.addWidget(content, 1)
        # Redimensionar la ventana (sin marco) arrastrando los bordes
        self._resizer = _ResizeFilter(self)
        central_widget.setMouseTracking(True)
        content.setMouseTracking(True)
        central_widget.installEventFilter(self._resizer)
        content.installEventFilter(self._resizer)
        self.delete_selected_btn.clicked.connect(self.delete_selected_messages)
        self.delete_all_btn.clicked.connect(self.delete_all_messages)
        self.refresh_btn.clicked.connect(self.load_dm_list)
        self.stop_btn.clicked.connect(self.stop_deletion)

    def _build_title_bar(self):
        bar = _TitleBar(self)
        bar.setObjectName("titleBar")
        bar.setFixedHeight(34)
        bar.setStyleSheet("""
            QWidget#titleBar {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                    stop:0 rgba(26,62,47,0.65), stop:1 rgba(8,22,17,0.30));
                border-bottom: 1px solid #1a7d57;
            }
        """)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(12, 0, 8, 0)
        lay.setSpacing(4)
        title = QLabel("Discord Evil")
        title.setStyleSheet("color: #39ff14; font-size: 15px; font-weight: bold; letter-spacing: 2px; background: transparent;")
        lay.addWidget(title)
        lay.addStretch()
        self._min_btn = glass_titlebar_button("–", 34, 22)
        self._min_btn.setToolTip("Minimizar")
        self._min_btn.clicked.connect(self.showMinimized)
        self._max_btn = glass_titlebar_button("□", 34, 22)
        self._max_btn.setToolTip("Maximizar")
        self._max_btn.clicked.connect(self._toggle_max)
        self._close_btn = glass_titlebar_button("✕", 34, 22, danger=True)
        self._close_btn.setToolTip("Cerrar")
        self._close_btn.clicked.connect(self.close)
        for b in (self._min_btn, self._max_btn, self._close_btn):
            lay.addWidget(b)
        return bar

    def _toggle_max(self):
        if self.isMaximized():
            self.showNormal()
            self._max_btn.setText("□")
        else:
            self.showMaximized()
            self._max_btn.setText("❐")

    def toggle_mode(self):
        if self.worker.isRunning():
            self.log_message("Espera a que termine el proceso actual (o pulsa Detener).")
            return
        self.mode = "servers" if self.mode == "dms" else "dms"
        servers = self.mode == "servers"
        self.dm_label.setText("Lista de servidores:" if servers else "Lista de DMs:")
        self.mode_btn.setText("DMs" if servers else "Servidores")
        self.delete_all_btn.setToolTip("Borrar tus mensajes en todos los servidores" if servers else "Borrar tus mensajes en todos los DMs")
        self.search_box.clear()
        if self.mode in self._list_cache:
            self.update_dm_list(self._list_cache[self.mode])
        else:
            self.load_dm_list()

    def load_dm_list(self):
        if not self.token:
            self.show_error("¡No se encontró el token!")
            return
        if self.worker.isRunning():
            return

        self.dm_list.clear()
        self.log_list.clear()
        self.progress_bar.setVisible(False)
        self.worker.configure(self.mode)
        self.worker.start()

    def update_dm_list(self, dm_list):
        # Guardar en caché según el tipo de lista (los servidores llevan 'guild')
        kind = "servers" if dm_list and dm_list[0].get('type') == 'guild' else self.mode
        self._list_cache[kind] = dm_list
        if kind != self.mode:
            return
        self.dm_channels = {}
        self.all_users = []
        self.dm_list.clear()
        for dm in dm_list:
            # Clave única: nombre de usuario + user_id (si existe)
            unique_key = dm['username']
            if 'user_id' in dm and dm['user_id']:
                unique_key = f"{dm['username']}#{dm['user_id']}"
            
            self.dm_channels[unique_key] = dm['id']
            self.all_users.append(dm['username'])
            
            item = QListWidgetItem()
            user_widget = UserListItem(dm['username'], dm['avatar'])
            item.setSizeHint(user_widget.sizeHint())
            
            # Guardar el ID del canal en el propio elemento
            item.setData(Qt.ItemDataRole.UserRole, dm['id'])
            
            self.dm_list.addItem(item)
            self.dm_list.setItemWidget(item, user_widget)
        

    def filter_dm_list(self, search_text):
        search_text = search_text.lower()
        for i in range(self.dm_list.count()):
            item = self.dm_list.item(i)
            widget = self.dm_list.itemWidget(item)
            username = widget.username_label.text()
            item.setHidden(search_text not in username.lower())
        visible_items = [i for i in range(self.dm_list.count()) if not self.dm_list.item(i).isHidden()]
        if len(visible_items) == 1:
            self.dm_list.setCurrentRow(visible_items[0])

    def _warn(self, text):
        show_info_dialog(self, "Aviso", text)

    def delete_selected_messages(self):
        items = self.dm_list.selectedItems()
        if not items:
            self._warn("¡Selecciona al menos un DM o servidor!")
            return
        # Recoger id + nombre de cada elemento seleccionado
        selected = []
        for it in items:
            channel_id = it.data(Qt.ItemDataRole.UserRole)
            widget = self.dm_list.itemWidget(it)
            if channel_id and widget:
                selected.append({"id": channel_id, "name": widget.username_label.text()})
        if not selected:
            self._warn("¡No se encontró el ID de los elementos seleccionados!")
            return

        if len(selected) == 1:
            name = selected[0]["name"]
            if self.mode == "servers":
                question = f"Se borrarán todos tus mensajes en el servidor {name} (todos los canales e hilos). ¿Seguro?"
            else:
                question = f"Se borrarán todos tus mensajes con {name}. ¿Seguro?"
        else:
            where = "servidores" if self.mode == "servers" else "DMs"
            question = f"Se borrarán todos tus mensajes en los {len(selected)} {where} seleccionados. ¿Seguro?"

        reply = show_confirmation_dialog(self, "Confirmación", question)
        if reply != QMessageBox.StandardButton.Yes:
            return
        self.log_message("Espera, iniciando el proceso...")
        if len(selected) == 1:
            self.start_deletion(selected[0]["id"], name=selected[0]["name"])
        else:
            self.start_deletion_multi(selected)

    def delete_all_messages(self):
        if not self.token:
            self.show_error("¡No se encontró el token! Reinicia Discord.")
            return
        where = "TODOS los servidores en los que estás" if self.mode == "servers" else "todos los DMs"
        reply = show_confirmation_dialog(self, "Confirmación", f"Se borrarán todos tus mensajes en {where}. ¿Seguro?")
        if reply == QMessageBox.StandardButton.Yes:
            self.log_message("Espera, iniciando el proceso...")
            self.start_deletion(None, delete_all=True)

    def _set_controls_busy(self, busy):
        # Un único sitio para habilitar/deshabilitar los botones según si hay
        # un borrado en marcha (evita repetir las cuatro líneas en cada sitio).
        self.delete_selected_btn.setEnabled(not busy)
        self.delete_all_btn.setEnabled(not busy)
        self.refresh_btn.setEnabled(not busy)
        self.stop_btn.setEnabled(busy)

    def start_deletion(self, channel_id=None, delete_all=False, name=None):
        self.progress_bar.setVisible(True)
        self.log_list.clear()
        self.worker.configure(self.mode, channel_id, delete_all, name=name)
        self.worker.start()
        self._set_controls_busy(True)

    def start_deletion_multi(self, channels):
        """Borrar varios DMs/servidores seleccionados a la vez."""
        self.progress_bar.setVisible(True)
        self.log_list.clear()
        self.worker.configure(self.mode, channels=channels)
        self.worker.start()
        self._set_controls_busy(True)

    def stop_deletion(self):
        self.worker.stop()
        self.stop_btn.setEnabled(False)

    def log_message(self, message):
        self.log_list.addItem(message)
        # Limitar el registro: miles de líneas ralentizan la interfaz
        overflow = self.log_list.count() - DiscordWorker.MAX_LOG_LINES
        for _ in range(overflow):
            item = self.log_list.takeItem(0)
            del item
        self.log_list.scrollToBottom()

    def update_progress(self, current, total):
        self.progress_bar.setMaximum(total)
        self.progress_bar.setValue(current)

    def show_error(self, error_message):
        show_info_dialog(self, "Error", error_message)

    def update_loading_progress(self, current, total):
        what = "servidores" if self.mode == "servers" else "DMs"
        self.loading_label.setText(f"Cargando {what}... ({current}/{total})")
        if current == total:
            self.loading_label.setText(f"¡{what} cargados!")
            QTimer.singleShot(2000, lambda: self.loading_label.setText(""))

    def on_deletion_finished(self):
        self._set_controls_busy(False)

    def closeEvent(self, event):
        # No dejar el borrado corriendo al cerrar: pedir parada y esperar al hilo
        # (Qt aborta el proceso si se destruye un QThread todavía en marcha).
        if self.worker.isRunning():
            self.worker.stop()
            self.worker.wait()
        super().closeEvent(event)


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

# --- End DiscordMessageManager and get_discord_token --- 

# ----------------------------------------------------------------------
# Estilo global "Frutiger Evil"
# ----------------------------------------------------------------------
# Cristal oscuro, verde tóxico de neón y brillos glossy sobre un fondo
# negro-verdoso. Una sola hoja para toda la app: así todo comparte aspecto.
APP_STYLE = """
* {
    font-family: "Segoe UI", "Tahoma", sans-serif;
    font-size: 12px;
    color: #cdebdc;
}
QMainWindow, QDialog {
    background-color: #05100b;
}
QWidget#centralwidget {
    background: qlineargradient(x1:0, y1:0, x2:0.3, y2:1,
        stop:0 #0b1f17, stop:0.5 #06100b, stop:1 #020705);
    border: 1px solid #2ad17f;
}
QLabel { background: transparent; color: #cdebdc; }
QToolTip {
    background-color: #0a1a14;
    color: #39ff14;
    border: 1px solid #2ad17f;
    padding: 3px;
}

/* Botones: cristal oscuro glossy con borde neón */
QPushButton {
    color: #d8ffe8;
    border: 1px solid #1f8f63;
    border-radius: 9px;
    padding: 5px 14px;
    min-height: 18px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(46,104,80,0.75),
        stop:0.5 rgba(18,44,33,0.80),
        stop:0.51 rgba(10,26,20,0.88),
        stop:1 rgba(6,16,12,0.92));
}
QPushButton:hover {
    border: 1px solid #39ff14;
    color: #eaffee;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(64,140,106,0.80),
        stop:0.5 rgba(26,62,47,0.85),
        stop:0.51 rgba(14,38,29,0.92),
        stop:1 rgba(8,22,17,0.96));
}
QPushButton:pressed {
    border: 1px solid #2ad17f;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(8,22,17,0.96), stop:1 rgba(24,58,44,0.82));
}
QPushButton:disabled { color: #4d6b5d; border: 1px solid #163a2b; }

/* Campos de texto: cristal hundido */
QLineEdit {
    background: rgba(4,12,9,0.88);
    color: #d8ffe8;
    border: 1px solid #1f8f63;
    border-radius: 9px;
    padding: 4px 9px;
    selection-background-color: #0bd3b6;
    selection-color: #04100b;
}
QLineEdit:focus { border: 1px solid #39ff14; }

/* Listas: vidrio oscuro */
QListWidget {
    background: rgba(4,12,9,0.82);
    color: #cdebdc;
    border: 1px solid #1f8f63;
    border-radius: 11px;
    outline: 0;
    padding: 3px;
}
QListWidget::item { padding: 4px 6px; border-radius: 7px; }
QListWidget::item:hover { background: rgba(57,255,20,0.08); }
QListWidget::item:selected {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(11,211,182,0.38), stop:1 rgba(57,255,20,0.22));
    color: #eaffee;
    border: 1px solid #39ff14;
}

/* Barra de progreso: relleno verde neón glossy */
QProgressBar {
    background: rgba(4,12,9,0.88);
    color: #eaffee;
    border: 1px solid #1f8f63;
    border-radius: 10px;
    text-align: center;
    font-weight: bold;
}
QProgressBar::chunk {
    border-radius: 9px;
    margin: 1px;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #7dffb0, stop:0.5 #2fe08a, stop:0.51 #19c074, stop:1 #0a7d55);
}

/* Paneles de cristal */
ModernFrame {
    border: 1px solid #1a7d57;
    border-radius: 13px;
    background: qlineargradient(x1:0, y1:0, x2:0.2, y2:1,
        stop:0 rgba(20,46,36,0.55),
        stop:0.5 rgba(9,24,18,0.60),
        stop:1 rgba(5,13,10,0.72));
}

/* Barras de desplazamiento */
QScrollBar:vertical {
    background: rgba(4,12,9,0.6); width: 12px; margin: 0; border-radius: 6px;
}
QScrollBar::handle:vertical {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0a7d55, stop:1 #2fe08a);
    min-height: 26px; border-radius: 6px;
}
QScrollBar::handle:vertical:hover { background: #39ff14; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: none; height: 0; border: none;
}
QScrollBar:horizontal {
    background: rgba(4,12,9,0.6); height: 12px; margin: 0; border-radius: 6px;
}
QScrollBar::handle:horizontal {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0a7d55, stop:1 #2fe08a);
    min-width: 26px; border-radius: 6px;
}
QScrollBar::handle:horizontal:hover { background: #39ff14; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal,
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: none; width: 0; border: none;
}
"""


class ModernFrame(QFrame):
    """Panel de cristal (el estilo lo pone APP_STYLE)."""
    def __init__(self, parent=None):
        QFrame.__init__(self, parent)


class ModernButton(QPushButton):
    """Botón de la app. Se mantiene icon_name por compatibilidad, pero no se
    usa icono para conservar un aspecto limpio."""
    def __init__(self, text, icon_name=None, parent=None):
        QPushButton.__init__(self, text, parent)


class UserListItem(QWidget):
    def __init__(self, username, avatar_url=None, parent=None):
        QWidget.__init__(self, parent)
        layout = QHBoxLayout()
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(8)
        self.avatar_label = QLabel(self)
        self.avatar_label.setFixedSize(24, 24)
        self.avatar_label.setStyleSheet(
            "background-color: rgba(10,26,20,0.85); border: 1px solid #1f8f63; border-radius: 6px;")
        if avatar_url:
            self.load_avatar(avatar_url)
        layout.addWidget(self.avatar_label)
        self.username_label = QLabel(username, self)
        self.username_label.setStyleSheet("color: #cdebdc;")
        layout.addWidget(self.username_label)
        layout.addStretch()
        self.setLayout(layout)

    def load_avatar(self, avatar_url):
        try:
            image = QImage()
            image.loadFromData(avatar_url)
            pixmap = QPixmap.fromImage(image)
            scaled_pixmap = pixmap.scaled(24, 24, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
            self.avatar_label.setPixmap(scaled_pixmap)
        except Exception:
            pass

    def setSelected(self, selected):
        # El fondo azul de la selección lo pinta la propia lista; aquí solo
        # cambiamos el color del texto para que se lea sobre el azul.
        self.username_label.setStyleSheet(
            "color: #eaffee; font-weight: bold;" if selected else "color: #cdebdc;")


class ModernListWidget(QListWidget):
    def __init__(self, is_log=False, parent=None):
        QListWidget.__init__(self, parent)
        self.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setWordWrap(True)
        if not is_log:
            self.setIconSize(QSize(24, 24))
            self.itemSelectionChanged.connect(self.updateSelection)

    def updateSelection(self):
        for i in range(self.count()):
            item = self.item(i)
            widget = self.itemWidget(item)
            if isinstance(widget, UserListItem):
                widget.setSelected(item.isSelected())


class ModernProgressBar(QProgressBar):
    def __init__(self, parent=None):
        QProgressBar.__init__(self, parent)


class ModernSearchBox(QLineEdit):
    def __init__(self, parent=None):
        QLineEdit.__init__(self, parent)
        self.setPlaceholderText("Buscar...")


class GlassDialog(QDialog):
    """Diálogo modal sin marco con el estilo de la app (cristal oscuro + neón).
    Reemplaza a QMessageBox, que salía con el marco y los iconos nativos de
    Windows y rompía con el resto de la interfaz sin marco."""
    def __init__(self, parent, title, text, buttons, danger=False):
        super().__init__(parent)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setModal(True)
        self.chosen = None          # valor del botón pulsado (None si se cierra con la X)
        self._drag_pos = None
        self._build_ui(title, text, buttons, danger)

    def _build_ui(self, title, text, buttons, danger):
        outer = QFrame(self)
        outer.setObjectName("outerFrame")
        outer.setFixedWidth(360)
        outer.setStyleSheet("""
            QFrame#outerFrame {
                border: 1px solid #2ad17f;
                border-radius: 14px;
                background: qlineargradient(x1:0, y1:0, x2:0.3, y2:1,
                    stop:0 #0d241a, stop:0.5 #071510, stop:1 #030806);
            }
        """)
        outer_layout = QVBoxLayout(outer)
        outer_layout.setSpacing(0)
        outer_layout.setContentsMargins(3, 3, 3, 3)

        # Barra de título (cristal oscuro con texto neón), igual que las ventanas
        self._title_bar = QWidget()
        self._title_bar.setFixedHeight(28)
        self._title_bar.setStyleSheet("""
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                stop:0 rgba(26,62,47,0.9), stop:1 rgba(8,22,17,0.9));
            border-top-left-radius: 12px;
            border-top-right-radius: 12px;
        """)
        tb = QHBoxLayout(self._title_bar)
        tb.setContentsMargins(10, 0, 4, 0)
        tlabel = QLabel(title)
        tlabel.setStyleSheet("color: #39ff14; font-weight: bold; font-size: 13px; letter-spacing: 1px; background: transparent;")
        tb.addWidget(tlabel)
        tb.addStretch()
        close_btn = glass_titlebar_button("✕", 24, 18, danger=True)
        close_btn.clicked.connect(self.reject)
        tb.addWidget(close_btn)
        outer_layout.addWidget(self._title_bar)

        # Contenido: icono opcional + mensaje
        content = QWidget()
        cl = QVBoxLayout(content)
        cl.setContentsMargins(16, 16, 16, 16)
        cl.setSpacing(16)
        msg_row = QHBoxLayout()
        msg_row.setSpacing(12)
        if danger:
            icon = QLabel("⚠")
            icon.setStyleSheet("color: #39ff14; font-size: 24px; background: transparent;")
            icon.setAlignment(Qt.AlignmentFlag.AlignTop)
            msg_row.addWidget(icon)
        msg = QLabel(text)
        msg.setWordWrap(True)
        msg.setStyleSheet("color: #cdebdc; font-size: 12px; background: transparent;")
        msg_row.addWidget(msg, 1)
        cl.addLayout(msg_row)

        # Botones (usan el estilo glass global de QPushButton)
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_row.setSpacing(8)
        for label, value, primary in buttons:
            b = QPushButton(label)
            b.setMinimumWidth(72)
            b.setFixedHeight(28)
            if primary:
                b.setDefault(True)
            b.clicked.connect(lambda _, v=value: self._choose(v))
            btn_row.addWidget(b)
        cl.addLayout(btn_row)
        outer_layout.addWidget(content)

        main = QVBoxLayout(self)
        main.setContentsMargins(0, 0, 0, 0)
        main.addWidget(outer)
        main.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)

    def _choose(self, value):
        self.chosen = value
        self.accept()

    # Permitir arrastrar el diálogo desde su barra de título
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._title_bar.underMouse():
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_pos and event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_pos = None


def show_confirmation_dialog(parent, title, message):
    dlg = GlassDialog(parent, title, message,
                      [("Sí", QMessageBox.StandardButton.Yes, True),
                       ("No", QMessageBox.StandardButton.No, False)])
    dlg.exec()
    # Cerrar con la X equivale a "No"
    return dlg.chosen if dlg.chosen is not None else QMessageBox.StandardButton.No


def show_info_dialog(parent, title, text, danger=True):
    """Aviso/error con el estilo de la app (sustituye a QMessageBox.warning/information)."""
    GlassDialog(parent, title, text, [("OK", "ok", True)], danger=danger).exec()
