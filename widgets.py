"""Widgets reutilizables con el estilo de la app (el QSS vive en style.py).

Incluye los contenedores "Modern*", el elemento de lista con avatar y el
diálogo de cristal sin marco que sustituye a QMessageBox.
"""

from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
                             QListWidget, QProgressBar, QFrame,
                             QLineEdit, QDialog, QLayout, QMessageBox)
from PyQt6.QtCore import Qt, QSize
from PyQt6.QtGui import QImage, QPixmap

from style import glass_titlebar_button, GLASS_OUTER_FRAME_QSS, GLASS_TITLE_BAR_QSS


class ModernFrame(QFrame):
    """Panel de cristal (el estilo lo pone APP_STYLE)."""
    def __init__(self, parent=None):
        super().__init__(parent)


class ModernButton(QPushButton):
    """Botón de la app. Se mantiene icon_name por compatibilidad, pero no se
    usa icono para conservar un aspecto limpio."""
    def __init__(self, text, icon_name=None, parent=None):
        super().__init__(text, parent)


class UserListItem(QWidget):
    def __init__(self, username, avatar_url=None, parent=None):
        super().__init__(parent)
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
            scaled_pixmap = pixmap.scaled(24, 24, Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation)
            self.avatar_label.setPixmap(scaled_pixmap)
        except Exception:
            pass

    def setSelected(self, selected):
        # El fondo de la selección lo pinta la propia lista; aquí solo
        # cambiamos el color del texto para que se lea sobre el resaltado.
        self.username_label.setStyleSheet(
            "color: #eaffee; font-weight: bold;" if selected else "color: #cdebdc;")


class ModernListWidget(QListWidget):
    def __init__(self, is_log=False, parent=None):
        super().__init__(parent)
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
        super().__init__(parent)


class ModernSearchBox(QLineEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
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
        outer.setStyleSheet(GLASS_OUTER_FRAME_QSS)
        outer_layout = QVBoxLayout(outer)
        outer_layout.setSpacing(0)
        outer_layout.setContentsMargins(3, 3, 3, 3)

        # Barra de título (cristal oscuro con texto neón), igual que las ventanas
        self._title_bar = QWidget()
        self._title_bar.setFixedHeight(28)
        self._title_bar.setStyleSheet(GLASS_TITLE_BAR_QSS)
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
