import asyncio

import aiohttp
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QListWidget, QListWidgetItem, QFrame, QLayout)
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QPixmap, QImage

from app_core import (DiscordMessageManager, get_discord_token, glass_titlebar_button,
                      HTTP_TIMEOUT, show_info_dialog)

TOKEN_ROLE = Qt.ItemDataRole.UserRole


def make_user_widget(user_info):
    """Fila de un token: avatar + nombre de usuario (cristal oscuro)."""
    widget = QWidget()
    layout = QHBoxLayout(widget)
    layout.setContentsMargins(6, 4, 6, 4)
    layout.setSpacing(8)
    avatar_label = QLabel()
    avatar_label.setFixedSize(28, 28)
    avatar_label.setStyleSheet("background-color: rgba(10,26,20,0.85); border: 1px solid #1f8f63; border-radius: 6px;")
    image = QImage()
    if user_info.get('avatar') and image.loadFromData(user_info['avatar']):
        pixmap = QPixmap.fromImage(image)
        avatar_label.setPixmap(pixmap.scaled(28, 28, Qt.AspectRatioMode.KeepAspectRatio,
                                             Qt.TransformationMode.SmoothTransformation))
    else:
        avatar_label.setText("?")
        avatar_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.addWidget(avatar_label)
    name_label = QLabel(user_info['username'])
    name_label.setStyleSheet("color: #cdebdc; font-weight: bold;")
    name_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
    layout.addWidget(name_label)
    layout.addStretch()
    return widget


async def fetch_user_info(session, token):
    """Nombre y avatar de la cuenta de un token, o None si el token no vale."""
    try:
        async with session.get("https://discord.com/api/v9/users/@me",
                               headers={"Authorization": token}) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
        if data.get('avatar'):
            avatar_url = f"https://cdn.discordapp.com/avatars/{data['id']}/{data['avatar']}.png?size=64"
        else:
            # Avatar por defecto de Discord
            avatar_url = f"https://cdn.discordapp.com/embed/avatars/{(int(data['id']) >> 22) % 6}.png"
        avatar_data = None
        try:
            async with session.get(avatar_url) as avatar_resp:
                if avatar_resp.status == 200:
                    avatar_data = await avatar_resp.read()
        except (aiohttp.ClientError, asyncio.TimeoutError):
            pass
        return {"id": data["id"],
                "username": data.get("global_name") or data.get("username", "?"),
                "avatar": avatar_data, "token": token}
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError):
        return None


class TokenLoaderThread(QThread):
    """Busca los tokens del equipo y descarga nombre y avatar de cada cuenta,
    todo fuera del hilo de la interfaz para que la ventana no se congele."""
    tokens_loaded = pyqtSignal(list)

    def run(self):
        try:
            users = asyncio.run(self._load())
        except Exception:
            users = []
        self.tokens_loaded.emit(users)

    async def _load(self):
        tokens = await get_discord_token(should_stop=self.isInterruptionRequested)
        if not tokens or self.isInterruptionRequested():
            return []
        async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
            users = await asyncio.gather(*(fetch_user_info(session, t) for t in tokens))
        # Una fila por cuenta: una misma cuenta puede tener varios tokens válidos
        # (sesiones distintas, Canary/PTB, token rotado que aún no ha caducado).
        # Nos quedamos con el primer token válido de cada cuenta.
        unique = {}
        for u in users:
            if u and u["id"] not in unique:
                unique[u["id"]] = u
        return list(unique.values())


class LoginWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Discord Evil")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.tokens_loaded = False
        self.token_loader = None
        self.main_window = None
        self._drag_pos = None
        self.init_ui()

    def init_ui(self):
        # Marco exterior con borde neón
        self.outer_frame = QFrame(self)
        self.outer_frame.setObjectName("outerFrame")
        self.outer_frame.setFixedWidth(374)   # ancho fijo; el alto lo ajusta el layout
        self.outer_frame.setStyleSheet("""
            QFrame#outerFrame {
                border: 1px solid #2ad17f;
                border-radius: 14px;
                background: qlineargradient(x1:0, y1:0, x2:0.3, y2:1,
                    stop:0 #0d241a, stop:0.5 #071510, stop:1 #030806);
            }
        """)
        self.outer_layout = QVBoxLayout(self.outer_frame)
        self.outer_layout.setSpacing(0)
        self.outer_layout.setContentsMargins(3, 3, 3, 3)

        # Barra de título: cristal oscuro con texto neón
        self.title_bar = QWidget()
        self.title_bar.setFixedHeight(28)
        self.title_bar.setStyleSheet("""
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                stop:0 rgba(26,62,47,0.9), stop:1 rgba(8,22,17,0.9));
            border-top-left-radius: 12px;
            border-top-right-radius: 12px;
        """)
        title_bar_layout = QHBoxLayout(self.title_bar)
        title_bar_layout.setContentsMargins(10, 0, 4, 0)
        title_bar_layout.setSpacing(3)
        self.title_label = QLabel("Discord Evil")
        self.title_label.setStyleSheet("color: #39ff14; font-weight: bold; font-size: 13px; letter-spacing: 1px;")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        title_bar_layout.addWidget(self.title_label)
        title_bar_layout.addStretch()
        self.min_btn = glass_titlebar_button("–", 24, 18)
        self.min_btn.clicked.connect(self.showMinimized)
        title_bar_layout.addWidget(self.min_btn)
        self.close_btn = glass_titlebar_button("✕", 24, 18, danger=True)
        self.close_btn.clicked.connect(self.close)
        title_bar_layout.addWidget(self.close_btn)
        self.outer_layout.addWidget(self.title_bar)

        # Área de contenido
        self.inner_widget = QWidget()
        inner_layout = QVBoxLayout(self.inner_widget)
        inner_layout.setSpacing(10)
        inner_layout.setContentsMargins(12, 12, 12, 12)

        hint = QLabel("Introduce tu token de Discord o elige uno detectado:")
        hint.setWordWrap(True)
        inner_layout.addWidget(hint)

        self.token_input = QLineEdit()
        self.token_input.setPlaceholderText("Introduce el token...")
        self.token_input.setFixedHeight(26)
        self.token_input.returnPressed.connect(self.login)
        inner_layout.addWidget(self.token_input)

        self.login_btn = QPushButton("Entrar")
        self.login_btn.setFixedHeight(28)
        self.login_btn.clicked.connect(self.login)
        inner_layout.addWidget(self.login_btn)

        # Fila: botón de desplegar + botón de recargar (este último solo visible al abrir)
        tokens_row = QHBoxLayout()
        tokens_row.setSpacing(6)
        self.tokens_btn = QPushButton("Tokens activos")
        self.tokens_btn.setFixedHeight(28)
        self.tokens_btn.setCheckable(True)
        self.tokens_btn.clicked.connect(self.toggle_tokens_section)
        tokens_row.addWidget(self.tokens_btn)
        self.reload_tokens_btn = glass_titlebar_button("↻", 30, 28)
        self.reload_tokens_btn.setToolTip("Volver a buscar tokens")
        self.reload_tokens_btn.clicked.connect(self.reload_tokens)
        self.reload_tokens_btn.setVisible(False)
        tokens_row.addWidget(self.reload_tokens_btn)
        inner_layout.addLayout(tokens_row)

        # Sección de la lista de tokens (oculta por defecto)
        self.tokens_list = QListWidget()
        self.tokens_list.setMaximumHeight(220)
        self.tokens_list.itemDoubleClicked.connect(self.token_item_double_clicked)
        self.tokens_list.setVisible(False)
        inner_layout.addWidget(self.tokens_list)

        self.outer_layout.addWidget(self.inner_widget)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        main_layout.addWidget(self.outer_frame)
        # La ventana se ajusta EXACTA a su contenido y se encoge al colapsar la
        # lista: así no quedan huecos ni tamaños raros al expandir/recargar.
        main_layout.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)
        self.token_input.setFocus()

    # Permitir arrastrar la ventana desde la barra de título
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.title_bar.underMouse():
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_pos and event.buttons() == Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_pos = None

    def toggle_tokens_section(self):
        visible = not self.tokens_list.isVisible()
        self.tokens_list.setVisible(visible)
        self.reload_tokens_btn.setVisible(visible)
        self.tokens_btn.setChecked(visible)
        if visible and not self.tokens_loaded and not self._loader_running():
            self.load_tokens_async()

    def reload_tokens(self):
        """Volver a buscar los tokens del equipo (botón de recargar)."""
        if not self.tokens_list.isVisible():
            self.tokens_list.setVisible(True)
            self.reload_tokens_btn.setVisible(True)
            self.tokens_btn.setChecked(True)
        if self._loader_running():
            return
        self.tokens_loaded = False
        self.load_tokens_async()

    def _loader_running(self):
        return self.token_loader is not None and self.token_loader.isRunning()

    def load_tokens_async(self):
        self.tokens_list.clear()
        self.tokens_list.addItem(QListWidgetItem("Cargando tokens..."))
        self.tokens_list.setFixedHeight(40)
        self.tokens_loaded = False
        self.reload_tokens_btn.setEnabled(False)   # no recargar mientras ya busca
        self.token_loader = TokenLoaderThread()
        self.token_loader.tokens_loaded.connect(self.on_tokens_loaded)
        self.token_loader.start()

    def on_tokens_loaded(self, users):
        self.tokens_list.clear()
        self.tokens_loaded = True
        self.reload_tokens_btn.setEnabled(True)
        if not users:
            self.tokens_list.addItem(QListWidgetItem("No se encontró ningún token activo en el equipo."))
            self.tokens_list.setFixedHeight(40)
            return
        row_height = 40
        for user_info in users:
            item = QListWidgetItem()
            # El token va guardado en la propia fila: así nunca se desajusta con la lista
            item.setData(TOKEN_ROLE, user_info["token"])
            widget = make_user_widget(user_info)
            item.setSizeHint(widget.sizeHint())
            self.tokens_list.addItem(item)
            self.tokens_list.setItemWidget(item, widget)
            row_height = widget.sizeHint().height()
        visible_count = min(len(users), 5)
        self.tokens_list.setFixedHeight(visible_count * row_height + 8)

    def token_item_double_clicked(self, item):
        token = item.data(TOKEN_ROLE)
        if not token:       # filas de aviso ("Cargando...", "No se encontró...")
            return
        self.token_input.setText(token)
        self.login()

    def login(self):
        token = self.token_input.text().strip().strip('"').strip("'")
        if not token:
            show_info_dialog(self, "Error", "Introduce un token o elige uno de la lista.")
            return
        # Abrir la ventana principal con exactamente este token
        self.main_window = DiscordMessageManager(token)
        self.main_window.show()
        self.close()

    def closeEvent(self, event):
        # No dejar el hilo de búsqueda vivo al cerrar (Qt aborta si se destruye en marcha)
        if self._loader_running():
            self.token_loader.requestInterruption()
            self.token_loader.wait()
        super().closeEvent(event)
