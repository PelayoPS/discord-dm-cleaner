# Discord Evil

Herramienta de escritorio para **borrar tus propios mensajes de Discord**, tanto de mensajes directos (DMs) como de servidores, con interfaz HTML/CSS (varios skins: Frutiger Aero, Frutiger Evil, Glassmorphism, Windows 95) sobre un backend Python, unidos con pywebview.

![Versión](https://img.shields.io/badge/Versión-1.0-39ff14) ![Python](https://img.shields.io/badge/Python-3.8+-green) ![Plataforma](https://img.shields.io/badge/SO-Windows-0a7d55) ![Licencia](https://img.shields.io/badge/Licencia-MIT-yellow)

<p align="left">
  <img src="images/gui.png" alt="Interfaz de Discord Evil">
</p>

---

## 📑 Índice

- [Funciones](#-funciones)
- [Seguridad y privacidad](#-seguridad-y-privacidad)
- [Requisitos](#-requisitos)
- [Instalación](#-instalación)
- [Ejecutar la app](#-ejecutar-la-app)
- [Uso](#-uso)
- [Crear un ejecutable (.exe)](#️-crear-un-ejecutable-exe)
- [Ajustes de velocidad](#-ajustes-de-velocidad)
- [Resolución de problemas](#-resolución-de-problemas)
- [Aviso legal](#-aviso-legal)
- [Licencia y créditos](#-licencia-y-créditos)

---

## ✨ Funciones

- 💬 **DMs y servidores** — borra tus mensajes en un DM, en un servidor concreto (todos sus canales e hilos) o en todos a la vez.
- 📊 **Porcentaje real** — cuenta tus mensajes antes de empezar usando la búsqueda de Discord, así la barra muestra el progreso real.
- ⚡ **Rápido** — ritmo adaptativo según los límites de Discord y borrado en paralelo por canal.
- 📝 **Registro en vivo** — ves cada mensaje borrado y los avisos de Discord.
- 🔍 **Búsqueda** — encuentra rápido un DM o servidor en la lista.
- 🔐 **Detección del token** — detecta tu token de Discord automáticamente, o lo introduces a mano.
- 🟢 **Skins** — Frutiger Aero (noche/día), Frutiger Evil, Glassmorphism y Windows 95, con barra de título propia. La app recuerda el último elegido.

---

## 🔒 Seguridad y privacidad

> **TL;DR:** la app se ejecuta **por completo en tu equipo**, solo se comunica con los **servidores oficiales de Discord** y **nunca guarda ni envía tu token a ningún otro sitio**. Y lo mejor: no tienes que fiarte de mi palabra, todo esto es **comprobable** leyendo el código y mirando el tráfico de red.

### Cómo se maneja el token

- **De dónde sale:** se lee de los archivos locales del propio Discord en tu equipo (`%APPDATA%\Discord\Local State` y la carpeta `Local Storage\leveldb`). La app **solo los abre en modo lectura**.
- **Cómo se descifra:** Discord guarda el token cifrado. Se descifra en tu máquina en dos pasos, sin salir del equipo:
  1. La clave maestra se desprotege con **DPAPI de Windows** (`win32crypt.CryptUnprotectData`), que solo funciona bajo tu propia sesión de usuario de Windows.
  2. Con esa clave se descifra el token con **AES-GCM** (`pycryptodome`).
- **Dónde vive:** únicamente **en memoria** mientras la app está abierta. **No se escribe a disco en ningún momento** — no hay base de datos, `keyring` ni logs con el token. El único fichero que escribe la app es `%APPDATA%\DiscordEvil\settings.json`, y solo guarda el skin elegido.
- **A dónde se envía:** solo a Discord, en la cabecera `Authorization` de las peticiones **HTTPS** a `discord.com`. A ningún otro sitio.
- **Al cerrar:** desaparece con el proceso; no queda rastro.

### Qué se comunica con el exterior

Estos son los **únicos** destinos de red que existen en todo el código:

```
discord.com/api/v9/...        → API oficial de Discord (listas, búsqueda y borrado)
cdn.discordapp.com/...        → avatares e iconos (los carga directamente la interfaz)
```

No hay **ningún** servidor de terceros, ni telemetría, ni analítica, ni "phone home".

### Cómo verificarlo tú mismo

No hace falta confiar a ciegas. Puedes comprobar todo esto:

1. **Lee el código.** Es Python plano, sin ofuscar, repartido en módulos claros: `main.pyw` (arranque), `bridge.py` (puente entre la interfaz y Python), `core.py` (red y borrado), `settings.py` (skin elegido) y la carpeta `ui/` (HTML, CSS y JavaScript de la interfaz).
2. **Comprueba los destinos de red** (debe salir solo `discord.com` y `cdn.discordapp.com`):
   ```powershell
   Select-String -Path *.py,*.pyw,ui\* -Pattern "https?://" | ForEach-Object { $_.Matches.Value } | Sort-Object -Unique
   ```
3. **Comprueba que no persiste nada** (la única escritura es la del skin en `settings.py`; no hay escritura de token):
   ```powershell
   Select-String -Path *.py,*.pyw -Pattern "open\(|keyring|json.dump|pickle"
   ```
4. **Míralo en vivo.** Abre la app con un monitor de red (Wireshark, Fiddler o el Monitor de recursos de Windows) y verás que solo habla con `discord.com` y `cdn.discordapp.com`.
5. **Constrúyelo tú.** Genera el `.exe` desde el código (ver abajo) en vez de usar un binario de terceros.

### Qué NO te protege (sé honesto contigo mismo)

- **El token es una credencial muy potente:** da acceso total a tu cuenta de Discord. Cualquier app que lo lea —esta incluida— se ejecuta con confianza; la garantía aquí es que puedes leer el código y ver que no lo filtra.
- **El borrado es irreversible:** no hay papelera, lo borrado no se recupera.
- **Solo descifra bajo tu usuario de Windows:** DPAPI ata el descifrado a tu sesión, pero si alguien ya controla tu sesión de Windows, también tiene tu Discord.
- **Riesgo para la cuenta:** ver el [aviso legal](#-aviso-legal).

---

## 📋 Requisitos

- **Windows** 10 u 11 (la extracción del token usa funciones propias de Windows).
- **Python 3.8** o superior.
- La aplicación de escritorio de **Discord** instalada y con sesión iniciada (para la detección automática del token).
- Conexión a internet.

---

## 🚀 Instalación

```bash
# 1. Clona el repositorio
git clone https://github.com/PelayoPS/discord-dm-cleaner.git
cd discord-dm-cleaner

# 2. (Recomendado) crea un entorno virtual
python -m venv .venv
.venv\Scripts\activate

# 3. Instala las dependencias
pip install -r requirements.txt
```

Dependencias (todas públicas en PyPI):

| Paquete        | Para qué                          |
|----------------|-----------------------------------|
| `pywebview`    | Ventana con la interfaz HTML/CSS  |
| `aiohttp`      | Peticiones HTTPS a Discord        |
| `pycryptodome` | Descifrado AES del token          |
| `pywin32`      | DPAPI de Windows (clave del token)|
| `pyinstaller`  | (Opcional) crear el `.exe`        |

---

## ▶️ Ejecutar la app

```bash
python main.pyw
```

Se abre la ventana de inicio de sesión. Desde ahí:

- **Tokens activos** → detecta y lista los tokens de tu Discord instalado; haz doble clic en uno para entrar.
- O pega tu token en el campo y pulsa **Entrar**.

---

## 🖱️ Uso

Una vez dentro:

- **Servidores / DMs** (arriba a la derecha de la lista) → cambia entre tus DMs y tus servidores.
- **Borrar** → borra tus mensajes en el DM o servidor seleccionado.
- **Borrar todo** → borra tus mensajes en **todos** los DMs o en **todos** los servidores. Pide confirmación.
- **Detener** → para el proceso de forma segura tras el mensaje actual.
- **Recargar** → vuelve a cargar la lista.

Antes de borrar, la app **cuenta** tus mensajes para mostrar el porcentaje real. En el **Registro** ves cada paso; en la **barra de progreso**, el avance.

La ventana no tiene marco de Windows: **arrastra desde la barra de título** para moverla, **doble clic** en ella para maximizar, y **arrastra los bordes** para redimensionar.

---

## 🛠️ Crear un ejecutable (.exe)

```bash
pyinstaller --onefile --windowed --add-data="ui;ui" --name="Discord Evil" main.pyw
```

El resultado queda en `dist/Discord Evil.exe`.

> ⚠️ Es normal que algún antivirus marque el `.exe` como sospechoso: PyInstaller empaqueta un intérprete de Python y el programa lee el token de Discord, dos cosas que los antivirus vigilan. Es un **falso positivo**. Si no te fías de un binario, **construye el tuyo desde el código** o ejecuta directamente con `python main.pyw`.

---

## 🎚️ Ajustes de velocidad

El borrado va sin espera entre mensajes y solo frena cuando Discord lo pide:
espera lo que indican sus cabeceras `X-RateLimit` cuando el límite del canal se
agota, y lo que marca un `429` (o `Retry-After`) cuando aún así salta un límite.

Si quieres ir más conservador, edita esta constante en la clase `DiscordWorker`
dentro de `core.py`:

| Constante      | Valor por defecto | Qué hace                                             |
|----------------|-------------------|------------------------------------------------------|
| `PARALLEL_DMS` | `3`               | DMs borrados a la vez en "Borrar todo"               |

> Cuanto más rápido vayas, más avisos de **límite de Discord** verás y más riesgo hay de que marquen la cuenta. Si ves muchos "límite" seguidos, **baja `PARALLEL_DMS`**.

---

## 🧯 Resolución de problemas

### No se encuentra el token / "¡No se encontró el token!"
- Asegúrate de que la **app de escritorio de Discord** está instalada y con **sesión iniciada**.
- Cierra y vuelve a abrir Discord y reintenta.
- Como alternativa, **introduce el token a mano** en la ventana de login.
- La detección no funciona con Discord en el **navegador**, solo con la app de escritorio.

### `ModuleNotFoundError: No module named 'win32crypt'`
- Falta `pywin32`: `pip install pywin32`.
- Si sigue fallando tras instalarlo, ejecuta el post-instalador:
  ```bash
  python .venv\Scripts\pywin32_postinstall.py -install
  ```

### `ModuleNotFoundError: No module named 'Crypto'`
- Instala **pycryptodome** (no `pycrypto`, que está obsoleto): `pip install pycryptodome`.
- Si tienes `crypto` o `pycrypto` antiguos que entran en conflicto, desinstálalos primero:
  ```bash
  pip uninstall crypto pycrypto -y
  pip install pycryptodome
  ```

### pywebview no instala o la ventana no aparece
- Actualiza pip: `python -m pip install --upgrade pip`.
- Reinstala: `pip install --force-reinstall pywebview`.
- La interfaz usa **Microsoft Edge WebView2**, que ya viene con Windows 10/11. Si falta, instala el *WebView2 Runtime* de Microsoft.
- Comprueba la versión de Python: `python --version` (debe ser 3.8+).

### Muchos mensajes de "límite de Discord" / va lento
- Es el comportamiento normal: la app frena sola para respetar a Discord.
- Para reducirlos, **baja `PARALLEL_DMS`** (ver [Ajustes de velocidad](#-ajustes-de-velocidad)).

### "Discord está indexando este servidor/chat..."
- Discord aún no tiene indexados los mensajes de ese chat. La app **espera y reintenta sola**; solo tienes que darle tiempo (más probable en servidores nuevos o muy grandes).

### Hay mensajes que no se borran
- Es esperable: no se pueden borrar los de **hilos archivados o bloqueados**, los de **canales a los que ya no tienes acceso** ni los **mensajes de sistema** (avisos de llamadas, de que te uniste, etc.). La app los marca como procesados y sigue.
- Solo encuentra mensajes de servidores en los que **sigues dentro**. Si te fuiste de un servidor, tendrías que volver a entrar para borrar tus mensajes de allí.

### El antivirus bloquea el .exe
- Falso positivo (ver la nota en [Crear un ejecutable](#️-crear-un-ejecutable-exe)). Construye el tuyo desde el código o ejecuta con `python main.pyw`.

### La ventana no se mueve o no puedo redimensionarla
- La ventana usa barra de título propia: **arrástrala desde la franja superior** para moverla y **desde los bordes/esquinas** para redimensionar. Doble clic en la barra para maximizar.

---

## ⚠️ Aviso legal

Esta herramienta es para **uso personal** y solo borra **tus propios mensajes**.

Automatizar una cuenta de usuario (self-bot) **va en contra de los Términos de Servicio de Discord**, independientemente de lo seguro que sea el programa en tu equipo. Usar esta herramienta puede hacer que Discord **marque o sancione tu cuenta**. **La usas bajo tu propia responsabilidad.** Los autores no se hacen responsables del mal uso ni de las consecuencias sobre tu cuenta.

---

## 📝 Licencia y créditos

Proyecto bajo licencia **MIT**; consulta el archivo [LICENSE](LICENSE).

**Desarrollado por:** PelayoPS
