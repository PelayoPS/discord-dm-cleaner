import os
import sys

import webview

from bridge import AppBridge, create_window


def _ui_dir():
    """Carpeta ui/ junto al código, o dentro del ejecutable de PyInstaller."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, "ui")


def main():
    # Solo arrastra quien tenga la clase de región de arrastre (la barra de
    # título), no sus botones: así un clic en "cerrar" no mueve la ventana.
    webview.settings["DRAG_REGION_DIRECT_TARGET_ONLY"] = True
    create_window(AppBridge(), os.path.join(_ui_dir(), "index.html"))
    webview.start()


if __name__ == "__main__":
    main()
