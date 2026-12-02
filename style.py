"""Estilo global de la app ("Frutiger Evil") y helpers de estilo compartidos.

Una sola hoja (APP_STYLE) para toda la app, más los fragmentos de QSS que se
repiten en las ventanas sin marco (marco exterior y barra de título de cristal).
"""

from PyQt6.QtWidgets import QPushButton


# Marco exterior con borde neón, compartido por la ventana de login y los diálogos.
GLASS_OUTER_FRAME_QSS = """
    QFrame#outerFrame {
        border: 1px solid #2ad17f;
        border-radius: 14px;
        background: qlineargradient(x1:0, y1:0, x2:0.3, y2:1,
            stop:0 #0d241a, stop:0.5 #071510, stop:1 #030806);
    }
"""

# Barra de título de cristal oscuro, compartida por login y diálogos.
GLASS_TITLE_BAR_QSS = """
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(26,62,47,0.9), stop:1 rgba(8,22,17,0.9));
    border-top-left-radius: 12px;
    border-top-right-radius: 12px;
"""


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
