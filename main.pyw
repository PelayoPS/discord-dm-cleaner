import gc
import sys
from PyQt6.QtWidgets import QApplication
from app_core import APP_STYLE
from login import LoginWindow


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")          # base neutra sobre la que aplicar el estilo
    app.setStyleSheet(APP_STYLE)

    window = LoginWindow()
    window.show()
    exit_code = app.exec()

    # Destruir las ventanas (y sus hilos Qt) de forma determinista con el
    # intérprete aún vivo. Si se dejan para la finalización de Python, el orden
    # de destrucción de los objetos Qt/C++ puede provocar un fallo al cerrar.
    window = None
    gc.collect()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
