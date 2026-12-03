# Discord Evil

Herramienta de escritorio para **borrar tus propios mensajes de Discord**,
tanto de mensajes directos (DMs) como de servidores. La interfaz es HTML/CSS
con varios skins (Frutiger Aero, Night, Evil y Metro, Glassmorphism,
Windows 95) sobre un backend Python, unidos con pywebview.

![Versión](https://img.shields.io/badge/Versión-1.0-39ff14)
![Python](https://img.shields.io/badge/Python-3.8+-green)
![Plataforma](https://img.shields.io/badge/SO-Windows-0a7d55)
![Licencia](https://img.shields.io/badge/Licencia-MIT-yellow)

![Interfaz de Discord Evil](images/gui.png)

---

## Índice

- [Funciones](#funciones)
- [Seguridad y privacidad](#seguridad-y-privacidad)
- [Requisitos](#requisitos)
- [Instalación](#instalación)
- [Ejecutar la app](#ejecutar-la-app)
- [Uso](#uso)
- [Skins y zoom](#skins-y-zoom)
- [Crear un ejecutable (.exe)](#crear-un-ejecutable-exe)
- [Ajustes de velocidad](#ajustes-de-velocidad)
- [Resolución de problemas](#resolución-de-problemas)
- [Aviso legal](#aviso-legal)
- [Licencia y créditos](#licencia-y-créditos)

---

## Funciones

- 💬 **DMs y servidores**: borra tus mensajes en un DM, en un servidor
  concreto (todos sus canales e hilos) o en todos a la vez.
- 📊 **Porcentaje real**: cuenta tus mensajes antes de empezar usando la
  búsqueda de Discord, así la barra muestra el progreso real.
- ⚡ **Rápido**: ritmo adaptativo según los límites de Discord y borrado en
  paralelo por canal.
- 📝 **Registro en vivo**: ves cada mensaje borrado y los avisos de Discord.
- 🔍 **Búsqueda**: encuentra rápido un DM o servidor en la lista.
- 🔐 **Detección del token**: detecta tu token de Discord automáticamente, o
  lo introduces a mano.
- 🎨 **Siete skins**: Frutiger Aero (noche y día), Frutiger Night, Frutiger
  Evil, Frutiger Metro, Glassmorphism y Windows 95, cada uno con su propio
  aspecto completo (no solo colores). Ver [Skins y zoom](#skins-y-zoom).
- 🔎 **Zoom**: agranda o reduce el contenido sin cambiar el tamaño de la
  ventana.

---

## Seguridad y privacidad

> **TL;DR:** la app se ejecuta **por completo en tu equipo**, solo se comunica
> con los **servidores oficiales de Discord** y **nunca guarda ni envía tu
> token a ningún otro sitio**. Y lo mejor: no tienes que fiarte de mi palabra,
> todo esto es **comprobable** leyendo el código y mirando el tráfico de red.

### Cómo se maneja el token

- **De dónde sale:** se lee de los archivos locales del propio Discord en tu
  equipo (`%APPDATA%\Discord\Local State` y la carpeta
  `Local Storage\leveldb`). La app **solo los abre en modo lectura**.
- **Cómo se descifra:** Discord guarda el token cifrado. Se descifra en tu
  máquina en dos pasos, sin salir del equipo:
  1. La clave maestra se desprotege con **DPAPI de Windows**
     (`win32crypt.CryptUnprotectData`), que solo funciona bajo tu propia
     sesión de usuario de Windows.
  1. Con esa clave se descifra el token con **AES-GCM** (`pycryptodome`).
- **Dónde vive:** únicamente **en memoria** mientras la app está abierta.
  **No se escribe a disco en ningún momento**: no hay base de datos,
  `keyring` ni logs con el token. El único fichero que escribe la app es
  `%APPDATA%\DiscordEvil\settings.json`, y solo guarda el skin y el zoom
  elegidos.
- **A dónde se envía:** solo a Discord, en la cabecera `Authorization` de las
  peticiones **HTTPS** a `discord.com`. A ningún otro sitio.
- **Al cerrar:** desaparece con el proceso; no queda rastro.

### Qué se comunica con el exterior

Estos son los **únicos** destinos de red que existen en todo el código:

```text
discord.com/api/v9/...    → API oficial de Discord (listas, búsqueda, borrado)
cdn.discordapp.com/...    → avatares e iconos (los carga la interfaz)
```

No hay **ningún** servidor de terceros, ni telemetría, ni analítica, ni
"phone home".

### Cómo verificarlo tú mismo

No hace falta confiar a ciegas. Puedes comprobar todo esto:

1. **Lee el código.** Es Python plano, sin ofuscar, repartido en módulos
   claros:
   - `main.pyw`: arranque.
   - `bridge.py`: puente entre la interfaz y Python.
   - `discord_api.py`: las peticiones a Discord, con sus reintentos y
     límites.
   - `worker.py`: las tareas (listar, contar y borrar) y el progreso.
   - `tokens.py`: la búsqueda del token en tu equipo; es lo único que usa
     las librerías de cifrado de Windows.
   - `settings.py`: skin y zoom elegidos.
   - `ui/`: HTML, CSS y JavaScript de la interfaz.
1. **Comprueba los destinos de red.** Debe salir solo `discord.com` y
   `cdn.discordapp.com`:

   ```powershell
   Select-String -Path *.py,*.pyw,ui\* -Pattern "https?://" |
       ForEach-Object { $_.Matches.Value } |
       Sort-Object -Unique
   ```

1. **Comprueba que no persiste nada.** La única escritura es la de las
   preferencias en `settings.py`; no hay escritura de token:

   ```powershell
   Select-String -Path *.py,*.pyw -Pattern "open\(|keyring|json.dump|pickle"
   ```

1. **Míralo en vivo.** Abre la app con un monitor de red (Wireshark, Fiddler o
   el Monitor de recursos de Windows) y verás que solo habla con
   `discord.com` y `cdn.discordapp.com`.
1. **Constrúyelo tú.** Genera el `.exe` desde el código (ver
   [Crear un ejecutable](#crear-un-ejecutable-exe)) en vez de usar un binario
   de terceros.

### Qué NO te protege (sé honesto contigo mismo)

- **El token es una credencial muy potente:** da acceso total a tu cuenta de
  Discord. Cualquier app que lo lea (esta incluida) se ejecuta con confianza;
  la garantía aquí es que puedes leer el código y ver que no lo filtra.
- **El borrado es irreversible:** no hay papelera, lo borrado no se recupera.
- **Solo descifra bajo tu usuario de Windows:** DPAPI ata el descifrado a tu
  sesión, pero si alguien ya controla tu sesión de Windows, también tiene tu
  Discord.
- **Riesgo para la cuenta:** ver el [aviso legal](#aviso-legal).

---

## Requisitos

- **Windows** 10 u 11 (la extracción del token usa funciones propias de
  Windows).
- **Python 3.8** o superior.
- La aplicación de escritorio de **Discord** instalada y con sesión iniciada
  (para la detección automática del token).
- Conexión a internet.

---

## Instalación

```powershell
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

| Paquete | Para qué |
| --- | --- |
| `pywebview` | Ventana con la interfaz HTML/CSS |
| `aiohttp` | Peticiones HTTPS a Discord |
| `pycryptodome` | Descifrado AES del token |
| `pywin32` | DPAPI de Windows (clave del token) |
| `pyinstaller` | (Opcional) crear el `.exe` |

---

## Ejecutar la app

```powershell
python main.pyw
```

Se abre la ventana de inicio de sesión. Desde ahí:

- **Tokens activos**: detecta y lista los tokens de tu Discord instalado; haz
  doble clic en uno para entrar.
- O pega tu token en el campo y pulsa **Entrar**.

---

## Uso

Una vez dentro:

- **Servidores / DMs** (arriba a la derecha de la lista): cambia entre tus DMs
  y tus servidores.
- **Borrar**: borra tus mensajes en el DM o servidor seleccionado.
- **Borrar todo**: borra tus mensajes en **todos** los DMs o en **todos** los
  servidores. Pide confirmación.
- **Detener**: para el proceso de forma segura tras el mensaje actual.
- **Recargar**: vuelve a cargar la lista.

Antes de borrar, la app **cuenta** tus mensajes para mostrar el porcentaje
real. En el **Registro** ves cada paso; en la **barra de progreso**, el
avance.

La ventana no tiene marco de Windows: **arrastra desde la barra de título**
para moverla, **doble clic** en ella para maximizar, y **arrastra los bordes**
para redimensionar.

---

## Skins y zoom

### Skins

Elige el skin en el desplegable de la **barra de título** de la ventana
principal. El cambio es inmediato y la app lo recuerda para el próximo
arranque (también en la ventana de login).

#### Frutiger Aero (noche)

El escritorio de Vista/7 de noche: azul profundo con cintas de aurora en
movimiento, paneles de cristal esmerilado, botones glossy tipo píldora, botón
de cerrar rojo de Windows 7 y la barra de progreso verde de Vista.

![Skin Frutiger Aero (noche)](images/skins/dark-aero.png)

#### Frutiger Aero (día)

Cielo azul con sol y rayos de luz, colinas verdes brillantes, botones aqua
glossy y burbujas transparentes subiendo.

![Skin Frutiger Aero (día)](images/skins/aero-sky.png)

#### Frutiger Night

El Aero de madrugada: negro piano brillante, una ciudad iluminada que se
refleja en un suelo pulido, luces de bokeh que flotan y titilan, y brillos
azul eléctrico y violeta. El cristal está menos esmerilado que en los demás
Aero para que la ciudad se vea a través de los paneles.

![Skin Frutiger Night](images/skins/frutiger-night.png)

#### Frutiger Evil

El lado oscuro del Aero: verde radiactivo sobre negro, niebla tóxica,
burbujas que se deforman, botones de borrar rojo sangre, rayas de peligro en
el progreso y scanlines de monitor CRT.

![Skin Frutiger Evil](images/skins/frutiger-evil.png)

#### Frutiger Metro (Vectordelia)

Lo que en internet se conoce como "Frutiger Metro" es en realidad
[Vectordelia](https://aesthetics.fandom.com/wiki/Vectordelia): el arte
vectorial maximalista de 2005-2012 (anuncios de siluetas del iPod, dashboard
de la Xbox 360, menús de Just Dance), no el Metro plano de Windows 8. Fondo
negro con la paleta CMYK (cian, magenta, lima y naranja), rayos de sol que
giran desde un punto central, enredaderas con espirales y chispas en las
esquinas, círculos de rayas, burbujas glossy y tramas de puntos. Botones en
píldora con reflejo, paneles con borde degradado que aparecen con un rebote,
títulos en cursiva con sombra de color y progreso con los colores de la
paleta y rayas que avanzan.

![Skin Frutiger Metro](images/skins/frutiger-metro.png)

Los avisos y confirmaciones son una tarjeta con borde degradado y rayos en
la esquina:

![Diálogo en Frutiger Metro](images/skins/frutiger-metro-dialog.png)

#### Glassmorphism

Manchas de color vivo que flotan detrás de paneles de cristal esmerilado con
desenfoque real, bordes finos de luz y texto blanco.

![Skin Glassmorphism](images/skins/glass.png)

#### Windows 95

Gris clásico con biseles 3D, barra de título azul marino, foco con línea de
puntos, scrollbars con trama y flechas y progreso a bloques. Sin animaciones.

![Skin Windows 95](images/skins/win95.png)

*Capturas hechas con datos de ejemplo. Los fondos animados (aurora, burbujas,
bokeh, niebla, manchas de color) se ven en movimiento en la app.*

Si en Windows tienes activado **reducir animaciones** (*Configuración →
Accesibilidad → Efectos visuales*), los skins dejan quietos sus fondos y
efectos.

### Zoom

| Acción | Atajo |
| --- | --- |
| Acercar | `Ctrl` + `+` o `Ctrl` + rueda hacia arriba |
| Alejar | `Ctrl` + `-` o `Ctrl` + rueda hacia abajo |
| Volver al 100 % | `Ctrl` + `0`, o clic en el porcentaje |

También tienes los botones de lupa en la barra de título. Va del **80 % al
200 %** y se recuerda entre sesiones.

El zoom solo escala el contenido: **la ventana no cambia de tamaño** y la
barra de título tampoco. Si con mucho zoom el contenido no cabe, las dos
columnas se apilan y aparece scroll vertical.

### Crear tu propio skin

Los skins son CSS puro en `ui/skins/`; no hace falta tocar Python más allá de
registrarlo.

1. **Crea** `ui/skins/mi-skin.css`. Envuélvelo en `@layer skin` y usa el
   selector `[data-skin="mi-skin"]`. Lo mínimo es redefinir las variables de
   color de `ui/app.css` (`--text`, `--accent`, `--window-bg`, `--surface`,
   `--control-bg`...); a partir de ahí puedes cambiar la forma de cualquier
   componente.
1. **Enlázalo** en `ui/index.html` junto a los demás:

   ```html
   <link rel="stylesheet" href="skins/mi-skin.css">
   ```

1. **Regístralo** en `SKINS` dentro de `settings.py`:

   ```python
   "mi-skin": ("Mi skin", "familia"),
   ```

La **familia** agrupa skins que comparten estructura. Los cuatro de tipo Aero
(noche, día, Night y Evil) usan la familia `aero`, cuyo aspecto glossy vive en
`ui/skins/aero.css`, y cada uno solo pone sus colores (variables `--aero-*`) y
su fondo:

- **Skin de la familia Aero:** copia `aero-night.css` y cambia la paleta.
- **Skin de la familia Vectordelia:** en `ui/skins/vectordelia.css`, añade
  un bloque `[data-skin="..."]` que solo defina su paleta (`--vd-cyan`,
  `--vd-magenta`, `--vd-lime`, `--vd-orange` y `--vd-ink`), por ejemplo una
  versión pastel o una "grunge" en negro y rojo.
- **Skin con estructura propia:** usa una familia nueva, como hacen `glass`,
  `vectordelia` y `win95`.

---

## Crear un ejecutable (.exe)

```powershell
pyinstaller --onefile --windowed --add-data="ui;ui" `
    --name="Discord Evil" main.pyw
```

El resultado queda en `dist/Discord Evil.exe`.

> ⚠️ Es normal que algún antivirus marque el `.exe` como sospechoso:
> PyInstaller empaqueta un intérprete de Python y el programa lee el token de
> Discord, dos cosas que los antivirus vigilan. Es un **falso positivo**. Si
> no te fías de un binario, **construye el tuyo desde el código** o ejecuta
> directamente con `python main.pyw`.

---

## Ajustes de velocidad

El borrado va sin espera entre mensajes y solo frena cuando Discord lo pide:
espera lo que indican sus cabeceras `X-RateLimit` cuando el límite del canal
se agota, y lo que marca un `429` (o `Retry-After`) cuando aún así salta un
límite.

Si quieres ir más conservador, edita esta constante en la clase
`DiscordWorker` dentro de `worker.py`:

| Constante | Por defecto | Qué hace |
| --- | --- | --- |
| `PARALLEL_DMS` | `3` | DMs borrados a la vez en "Borrar todo" |

> Cuanto más rápido vayas, más avisos de **límite de Discord** verás y más
> riesgo hay de que marquen la cuenta. Si ves muchos "límite" seguidos,
> **baja `PARALLEL_DMS`**.

---

## Resolución de problemas

### No se encuentra el token

Si ves "¡No se encontró el token!":

- Asegúrate de que la **app de escritorio de Discord** está instalada y con
  **sesión iniciada**.
- Cierra y vuelve a abrir Discord y reintenta.
- Como alternativa, **introduce el token a mano** en la ventana de login.
- La detección no funciona con Discord en el **navegador**, solo con la app de
  escritorio.

### Falta el módulo win32crypt

Si ves `ModuleNotFoundError: No module named 'win32crypt'`:

- Falta `pywin32`: `pip install pywin32`.
- Si sigue fallando tras instalarlo, ejecuta el post-instalador:

  ```powershell
  python .venv\Scripts\pywin32_postinstall.py -install
  ```

### Falta el módulo Crypto

Si ves `ModuleNotFoundError: No module named 'Crypto'`:

- Instala **pycryptodome** (no `pycrypto`, que está obsoleto):
  `pip install pycryptodome`.
- Si tienes `crypto` o `pycrypto` antiguos que entran en conflicto,
  desinstálalos primero:

  ```powershell
  pip uninstall crypto pycrypto -y
  pip install pycryptodome
  ```

### pywebview no instala o la ventana no aparece

- Actualiza pip: `python -m pip install --upgrade pip`.
- Reinstala: `pip install --force-reinstall pywebview`.
- La interfaz usa **Microsoft Edge WebView2**, que ya viene con Windows 10/11.
  Si falta, instala el *WebView2 Runtime* de Microsoft.
- Comprueba la versión de Python: `python --version` (debe ser 3.8+).

### Muchos avisos de límite o va lento

- Es el comportamiento normal: la app frena sola para respetar a Discord.
- Para reducirlos, **baja `PARALLEL_DMS`** (ver
  [Ajustes de velocidad](#ajustes-de-velocidad)).

### Discord está indexando el chat

Si ves "Discord está indexando este servidor/chat...":

- Discord aún no tiene indexados los mensajes de ese chat. La app **espera y
  reintenta sola**; solo tienes que darle tiempo (más probable en servidores
  nuevos o muy grandes).

### Hay mensajes que no se borran

- Es esperable: no se pueden borrar los de **hilos archivados o bloqueados**,
  los de **canales a los que ya no tienes acceso** ni los **mensajes de
  sistema** (avisos de llamadas, de que te uniste, etc.). La app los marca
  como procesados y sigue.
- Solo encuentra mensajes de servidores en los que **sigues dentro**. Si te
  fuiste de un servidor, tendrías que volver a entrar para borrar tus mensajes
  de allí.

### El antivirus bloquea el .exe

- Falso positivo (ver la nota en
  [Crear un ejecutable](#crear-un-ejecutable-exe)). Construye el tuyo desde el
  código o ejecuta con `python main.pyw`.

### La ventana no se mueve o no puedo redimensionarla

- La ventana usa barra de título propia: **arrástrala desde la franja
  superior** para moverla y **desde los bordes o esquinas** para
  redimensionar. Doble clic en la barra para maximizar.

---

## Aviso legal

Esta herramienta es para **uso personal** y solo borra **tus propios
mensajes**.

Automatizar una cuenta de usuario (self-bot) **va en contra de los Términos de
Servicio de Discord**, independientemente de lo seguro que sea el programa en
tu equipo. Usar esta herramienta puede hacer que Discord **marque o sancione
tu cuenta**. **La usas bajo tu propia responsabilidad.** Los autores no se
hacen responsables del mal uso ni de las consecuencias sobre tu cuenta.

---

## Licencia y créditos

Proyecto bajo licencia **MIT**; consulta el archivo [LICENSE](LICENSE).

**Desarrollado por:** PelayoPS
