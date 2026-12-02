"""Ventana principal de la app: lista de DMs/servidores, botones de borrado,
barra de progreso y registro. Incluye la barra de título arrastrable y el
filtro para redimensionar la ventana sin marco.
"""

from PyQt6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
                             QMessageBox, QStyle, QListWidgetItem, QAbstractItemView)
from PyQt6.QtCore import Qt, QTimer, QEvent, QObject
from PyQt6.QtGui import QCursor

from core import DiscordWorker
from style import glass_titlebar_button
from widgets import (ModernFrame, ModernButton, ModernListWidget, ModernProgressBar,
                     ModernSearchBox, UserListItem, show_confirmation_dialog, show_info_dialog)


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
