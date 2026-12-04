# Discord Evil

[English](README.md) | **Español**

Herramienta de escritorio para Windows que **borra tus propios mensajes de
Discord**: en un DM o grupo, en un servidor entero (todos sus canales e
hilos) o en todos a la vez. Interfaz HTML/CSS con siete skins sobre un
backend Python, unidos con pywebview.

![Python](https://img.shields.io/badge/Python-3.10+-green)
![Plataforma](https://img.shields.io/badge/SO-Windows_10_|_11-0a7d55)
![Licencia](https://img.shields.io/badge/Licencia-MIT-yellow)

![Interfaz de Discord Evil](images/gui.es.png)

> El repositorio se llama `discord-dm-cleaner`; la aplicación, **Discord
> Evil**. Son lo mismo.

---

## Índice

- [Inicio rápido](#inicio-rápido)
- [Funciones](#funciones)
- [Seguridad y privacidad](#seguridad-y-privacidad)
- [Requisitos](#requisitos)
- [Instalación](#instalación)
- [Uso](#uso)
- [Cómo funciona el borrado](#cómo-funciona-el-borrado)
- [Skins](#skins)
- [Zoom](#zoom)
- [Ritmo de borrado](#ritmo-de-borrado)
- [Crear un ejecutable (.exe)](#crear-un-ejecutable-exe)
- [Desarrollo](#desarrollo)
- [Resolución de problemas](#resolución-de-problemas)
- [Aviso legal](#aviso-legal)
- [Licencia y créditos](#licencia-y-créditos)

---

## Inicio rápido

```powershell
git clone https://github.com/PelayoPS/discord-dm-cleaner.git
cd discord-dm-cleaner
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.pyw
```

Con Discord abierto en el equipo, pulsa **Tokens activos**, haz doble clic en
tu cuenta, elige un DM o servidor y pulsa **Borrar**.

---

## Funciones

- 💬 **DMs, grupos y servidores**: borra en uno, en varios seleccionados o en
  todos a la vez. En un servidor recorre todos sus canales e hilos.
- 📊 **Porcentaje real**: antes de borrar cuenta tus mensajes con la búsqueda
  de Discord, así la barra muestra el avance de verdad.
- 🐢 **Tú eliges el ritmo**: de "Máximo", sin pausas, a "Muy prudente", con
  varios segundos entre borrados. Ver [Ritmo de borrado](#ritmo-de-borrado).
- 🛑 **Detener cuando quieras**: para de forma segura tras el mensaje actual.
- 📝 **Registro en vivo**: cada mensaje borrado, los avisos de límite y los
  errores.
- 🔍 **Búsqueda y selección múltiple**: filtra la lista y selecciona con
  `Ctrl`, `Shift` o `Ctrl` + `A`.
- 🔐 **Detección del token**: encuentra las cuentas con sesión abierta en
  Discord, Discord PTB y Discord Canary, o pega el token a mano.
- 🎨 **Siete skins**: cada uno cambia el aspecto completo, no solo los
  colores. Ver [Skins](#skins).
- 🔎 **Zoom del 80 % al 200 %**: escala el contenido sin cambiar el tamaño de
  la ventana.
- 🌐 **Español o inglés**: cámbialo con el selector de la bandera en la barra
  de título. La primera vez sigue el idioma de Windows.
- 💾 **Recuerda tus preferencias**: el idioma, el skin, el zoom y el ritmo,
  nunca el token.

---

## Seguridad y privacidad

> **TL;DR:** la app se ejecuta **por completo en tu equipo**, solo se comunica
> con los **servidores oficiales de Discord** y **nunca guarda ni envía tu
> token a ningún otro sitio**. No tienes que fiarte de mi palabra: todo esto
> es **comprobable** leyendo el código y mirando el tráfico de red.

### Cómo se maneja el token

- **De dónde sale:** de los archivos locales de Discord en tu equipo
  (`%APPDATA%\Discord\Local State` y la carpeta `Local Storage\leveldb`, y
  sus equivalentes de PTB y Canary). La app **solo los abre para leer**.
- **Cómo se descifra:** Discord guarda el token cifrado. Se descifra en tu
  máquina en dos pasos, sin salir del equipo:
  1. La clave maestra se desprotege con **DPAPI de Windows**
     (`win32crypt.CryptUnprotectData`), que solo funciona bajo tu propia
     sesión de usuario de Windows.
  1. Con esa clave se descifra el token con **AES-GCM** (`pycryptodome`).
- **Cómo se valida:** al pulsar **Tokens activos**, cada token encontrado se
  comprueba con una petición a `discord.com/api/v9/users/@me`, que devuelve
  el nombre y el avatar de su cuenta. Si una cuenta tiene varios tokens
  válidos, se muestra una sola vez.
- **Dónde vive:** únicamente **en memoria** mientras la app está abierta.
  **No se escribe a disco en ningún momento**: no hay base de datos,
  `keyring` ni logs con el token.
- **A dónde se envía:** solo a Discord, en la cabecera `Authorization` de las
  peticiones **HTTPS** a `discord.com`. A ningún otro sitio.
- **Al cerrar:** desaparece con el proceso; no queda rastro.

El único fichero que escribe la app es
`%APPDATA%\DiscordEvil\settings.json`, con el skin, el zoom y el ritmo
elegidos.

### Qué se comunica con el exterior

Estos son los **únicos** destinos de red que existen en todo el código:

```text
discord.com/api/v9/...  → API oficial (cuentas, listas, búsqueda, borrado)
cdn.discordapp.com/...  → avatares e iconos (los carga la interfaz)
```

No hay **ningún** servidor de terceros, ni telemetría, ni analítica, ni
"phone home".

### Cómo verificarlo tú mismo

1. **Lee el código.** Es Python y JavaScript planos, sin ofuscar ni compilar.
   Ver [Arquitectura](#arquitectura) para saber qué hace cada módulo.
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

Además, el puente con la interfaz (`bridge.py`) guarda la ventana y el worker
en atributos privados a propósito: pywebview publica en JavaScript todo lo
público, y así la página solo ve los métodos que necesita.

### Qué NO te protege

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

- **Windows 10 u 11**: la extracción del token usa DPAPI y la interfaz usa
  Microsoft Edge WebView2, que ya viene con el sistema.
- **Python 3.10** o superior (lo exige `aiohttp`).
- La app de escritorio de **Discord** con sesión iniciada, solo si quieres
  que detecte el token sola.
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

Las versiones están fijadas a las probadas. Todas son públicas en PyPI:

| Paquete | Archivo | Para qué |
| --- | --- | --- |
| `pywebview` | `requirements.txt` | Ventana con la interfaz HTML/CSS |
| `aiohttp` | `requirements.txt` | Peticiones HTTPS a Discord |
| `pycryptodome` | `requirements.txt` | Descifrado AES del token |
| `pywin32` | `requirements.txt` | DPAPI de Windows (clave del token) |
| `pyinstaller` | `requirements-dev.txt` | Solo para crear el `.exe` |

Para desarrollar o empaquetar, instala `requirements-dev.txt`, que ya
incluye las de la app.

---

## Uso

```powershell
python main.pyw
```

### Iniciar sesión

- **Tokens activos**: lista las cuentas con sesión abierta en tu Discord
  instalado, con su nombre y avatar. Haz **doble clic** en una para entrar.
  El botón de recargar vuelve a buscarlas.
- O pega tu token en el campo y pulsa **Entrar** (o `Enter`).

### Ventana principal

| Botón | Qué hace |
| --- | --- |
| **Servidores / DMs** | Cambia la lista entre tus DMs y tus servidores |
| **Borrar** | Borra tus mensajes en lo seleccionado |
| **Borrar todo** | Borra en **todos** los DMs o servidores; pide confirmar |
| **Recargar** | Vuelve a cargar la lista |
| **Detener** | Para de forma segura tras el mensaje actual |

Debajo de los botones, el desplegable **Ritmo de borrado** decide cuánto se
espera entre borrados (ver [Ritmo de borrado](#ritmo-de-borrado)).

En el **Registro** ves cada paso y en la **barra de progreso**, el avance
real.

### Selección en la lista

| Acción | Cómo |
| --- | --- |
| Elegir uno | Clic |
| Añadir o quitar uno | `Ctrl` + clic |
| Elegir un rango | `Shift` + clic |
| Elegir todos los visibles | `Ctrl` + `A` con la lista enfocada |
| Filtrar | Escribe en **Buscar...** |

### La ventana

La ventana no tiene marco de Windows: **arrastra desde la barra de título**
para moverla, haz **doble clic** en ella para maximizar y **arrastra los
bordes o esquinas** para redimensionar.

---

## Cómo funciona el borrado

1. **Cargar la lista.** Pide tus DMs y grupos, o tus servidores, a la API de
   Discord.
1. **Contar.** Usa la búsqueda de Discord por autor para saber cuántos
   mensajes tuyos hay en cada sitio. Así el porcentaje es real desde el
   principio, y se saltan los sitios donde no tienes nada.
1. **Buscar y borrar por páginas.** Pide tus mensajes de más nuevo a más
   antiguo y los va borrando:
   - En **DMs**, procesa varios a la vez, según el ritmo elegido.
   - En **servidores**, va de uno en uno, porque la búsqueda tiene un límite
     estricto, y dentro de cada servidor borra en varios canales a la vez,
     porque cada canal tiene su propio límite.
1. **Ir al ritmo elegido.** Tras cada borrado hace la pausa del
   [ritmo](#ritmo-de-borrado) o la que pida Discord, la que sea mayor.
1. **Respetar a Discord.** Espera cuando las cabeceras `X-RateLimit` dicen
   que el límite está agotado o llega un `429`. Un `429` global pausa todas
   las peticiones. Si Discord responde que aún está indexando el chat
   (`202`), espera y reintenta solo.
1. **Saltar lo que no se puede borrar.** Los mensajes de sistema (llamadas,
   "se unió", fijados...) cuentan en el progreso pero no se intentan borrar.

---

## Skins

Elige el skin en el desplegable de la **barra de título** de la ventana
principal. El cambio es inmediato y se recuerda para el próximo arranque,
también en la ventana de login.

| Skin | Familia | En una frase |
| --- | --- | --- |
| Frutiger Aero (noche) | `aero` | Vista/7 de noche, aurora y cristal |
| Frutiger Aero (día) | `aero` | Cielo azul, colinas verdes y burbujas |
| Frutiger Night | `aero` | Negro piano, ciudad reflejada y bokeh |
| Frutiger Evil | `aero` | Verde radiactivo, niebla tóxica y CRT |
| Frutiger Metro (Vectordelia) | `vectordelia` | Arte vectorial de 2005-2012 |
| Glassmorphism | `glass` | Manchas de color tras cristal esmerilado |
| Windows 95 | `win95` | Gris clásico con biseles 3D |

*Capturas hechas con datos de ejemplo. Los fondos animados se ven en
movimiento en la app.*

### Frutiger Aero (noche)

El skin por defecto. El escritorio de Vista/7 de noche: azul profundo con
cintas de aurora en movimiento, paneles de cristal esmerilado, botones glossy
en forma de píldora, botón de cerrar rojo de Windows 7 y la barra de progreso
verde de Vista.

![Skin Frutiger Aero (noche)](images/skins/dark-aero.es.png)

### Frutiger Aero (día)

Cielo azul con sol y rayos de luz, colinas verdes brillantes, botones aqua
glossy y burbujas transparentes subiendo.

![Skin Frutiger Aero (día)](images/skins/aero-sky.es.png)

### Frutiger Night

El Aero de madrugada: negro piano brillante, una ciudad iluminada que se
refleja en un suelo pulido, luces de bokeh que flotan y titilan, y brillos
azul eléctrico y violeta. El cristal está menos esmerilado que en los demás
Aero para que la ciudad se vea a través de los paneles.

![Skin Frutiger Night](images/skins/frutiger-night.es.png)

### Frutiger Evil

El lado oscuro del Aero: verde radiactivo sobre negro, niebla tóxica que
respira, burbujas que se deforman, título de neón que parpadea, botones de
borrar rojo sangre, rayas de peligro en el progreso y scanlines de monitor
CRT.

![Skin Frutiger Evil](images/skins/frutiger-evil.es.png)

### Frutiger Metro (Vectordelia)

Lo que en internet se conoce como "Frutiger Metro" es en realidad
[Vectordelia](https://aesthetics.fandom.com/wiki/Vectordelia): el arte
vectorial maximalista de 2005-2012 (anuncios de siluetas del iPod, dashboard
de la Xbox 360, menús de Just Dance), no el Metro plano de Windows 8.

- **Fondo:** negro con la paleta CMYK (cian, magenta, lima y naranja), rayos
  de sol que giran desde un punto central, enredaderas con espirales y
  chispas en las esquinas, círculos de rayas, burbujas glossy y tramas de
  puntos.
- **Controles:** botones en píldora con reflejo, paneles con borde degradado
  que aparecen con un rebote y títulos en cursiva con sombra de color.
- **Lista y progreso:** avatares redondos con anillo de color, selección en
  degradado de cian a magenta y una barra que va mostrando la paleta con
  rayas que avanzan.

![Skin Frutiger Metro (Vectordelia)](images/skins/frutiger-metro.es.png)

Los avisos y confirmaciones son una tarjeta con borde degradado y rayos en la
esquina:

![Diálogo en Vectordelia](images/skins/frutiger-metro-dialog.es.png)

### Glassmorphism

Manchas de color vivo que flotan detrás de paneles de cristal esmerilado con
desenfoque real, bordes finos de luz y texto blanco.

![Skin Glassmorphism](images/skins/glass.es.png)

### Windows 95

Gris clásico con biseles 3D, barra de título azul marino, foco con línea de
puntos, scrollbars con trama y flechas y progreso a bloques. Sin animaciones.

![Skin Windows 95](images/skins/win95.es.png)

### Animaciones reducidas

Si en Windows tienes activado **reducir animaciones** (*Configuración →
Accesibilidad → Efectos visuales*), los skins dejan quietos sus fondos y
efectos.

### Crear tu propio skin

Los skins son CSS puro en `ui/skins/`; en Python solo hay que registrarlos.

1. **Crea** `ui/skins/mi-skin.css`. Envuélvelo en `@layer skin` y usa el
   selector `[data-skin="mi-skin"]`. Lo mínimo es redefinir las variables de
   color de `ui/app.css` (`--text`, `--accent`, `--window-bg`, `--surface`,
   `--control-bg`...); a partir de ahí puedes cambiar la forma de cualquier
   componente.
1. **Enlázalo** en `ui/index.html` junto a los demás:

   ```html
   <link rel="stylesheet" href="skins/mi-skin.css">
   ```

1. **Regístralo** en `SKINS` dentro de `settings.py`, con su familia:

   ```python
   "mi-skin": "familia",
   ```

1. **Ponle nombre** en cada idioma en `MESSAGES` dentro de `i18n.py`:

   ```python
   "skin.mi-skin": "Mi skin",
   ```

La **familia** agrupa skins que comparten estructura: el skin pone la paleta
y la familia, la forma de los componentes.

- **Familia `aero`:** el aspecto glossy vive en `ui/skins/aero.css` y cada
  skin solo pone sus colores (variables `--aero-*`) y su fondo. Copia
  `aero-night.css` y cambia la paleta.
- **Familia `vectordelia`:** en `ui/skins/vectordelia.css`, añade un bloque
  `[data-skin="..."]` que solo defina su paleta (`--vd-cyan`, `--vd-magenta`,
  `--vd-lime`, `--vd-orange` y `--vd-ink`), por ejemplo una versión pastel o
  una "grunge" en negro y rojo.
- **Familia propia:** usa un nombre nuevo, como hacen `glass` y `win95`.

---

## Zoom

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

---

## Ritmo de borrado

Elige en el desplegable **Ritmo de borrado**, bajo los botones de borrar,
cuánto riesgo quieres asumir. Debajo se explica el ritmo elegido, que se
recuerda para la próxima vez. No se puede cambiar mientras se borra.

| Ritmo | Pausa entre borrados | DMs a la vez | Canales a la vez (servidor) |
| --- | --- | --- | --- |
| Máximo | Ninguna | 3 | Todos |
| Normal (por defecto) | 0,5–1 s | 2 | 2 |
| Prudente | 1,5–3 s | 1 | 1 |
| Muy prudente | 4–8 s | 1 | 1 |

- La pausa es **aleatoria** dentro del rango, para que los borrados no vayan
  a intervalos exactos.
- Si Discord pide esperar más que la pausa, se espera lo que pide Discord.
- Los servidores siempre van **de uno en uno**, sea cual sea el ritmo.
- "Máximo" es el comportamiento de la v2.0.0.

> Discord no publica a partir de qué ritmo marca una cuenta: los valores son
> una **estimación** y ningún ritmo es seguro (ver el
> [aviso legal](#aviso-legal)). Cuanto más rápido, más avisos de **límite**
> verás y más riesgo hay. Si ves muchos "límite" seguidos, **baja el ritmo**.

Los ritmos están en `PACES` dentro de `settings.py`; cada uno es un `Pace`
de `worker.py` con la pausa mínima y máxima y los DMs y canales a la vez.
Sus nombres están en `i18n.py` (`"pace.<slug>"`).

---

## Crear un ejecutable (.exe)

```powershell
pip install -r requirements-dev.txt
pyinstaller --onefile --windowed --add-data="ui;ui" `
    --name="Discord Evil" main.pyw
```

El resultado queda en `dist/Discord Evil.exe`.

> ⚠️ Es normal que algún antivirus marque el `.exe` como sospechoso:
> PyInstaller empaqueta un intérprete de Python y el programa lee el token de
> Discord, dos cosas que los antivirus vigilan. Es un **falso positivo**. Si
> no te fías de un binario, **constrúyelo tú desde el código** o ejecuta
> directamente con `python main.pyw`.

---

## Desarrollo

### Arquitectura

```text
ui/ (HTML, CSS, JS)
   │  window.pywebview.api.<método>()          ▲  poll_events()
   ▼                                           │
bridge.py ─────────────────────────────── cola de eventos
   │                                           ▲
   ├─► tokens.py    (DPAPI + AES-GCM, local)   │  emit(kind, ...)
   ├─► settings.py  (idioma, skin, zoom...)    │
   └─► worker.py ──────────────────────────────┘
          │
          ▼
       discord_api.py ──► discord.com/api/v9
```

| Módulo | Responsabilidad |
| --- | --- |
| `main.pyw` | Arranque: crea la ventana y carga `ui/index.html` |
| `bridge.py` | Puente entre la interfaz y Python; métodos que llama el JS |
| `worker.py` | Tareas en segundo plano: listar, contar, borrar y progreso |
| `discord_api.py` | Peticiones a Discord, reintentos y límites; solo red |
| `tokens.py` | Busca y descifra tokens; único que usa librerías de Windows |
| `settings.py` | Skins, ritmos y preferencias (idioma, skin, zoom y ritmo) |
| `i18n.py` | Textos de Python (registro, errores, skins y ritmos) |
| `ui/app.js` | Interfaz: login, lista, selección, zoom, idioma y diálogos |
| `ui/i18n.js` | Textos de la interfaz en cada idioma |
| `ui/app.css` | Estructura y componentes; tokens de diseño por defecto |
| `ui/skins/` | Un CSS por skin o familia |

Cada capa ignora a las de arriba: `discord_api.py` no sabe nada de tareas ni
de interfaz, y `worker.py` no sabe nada de la ventana. El worker avisa con
`emit(kind, **datos)` y la interfaz recoge esos eventos con `poll_events()`.

| Evento | Datos | Cuándo |
| --- | --- | --- |
| `list_loading` | `mode` | Empieza a cargarse la lista |
| `list_ready` | `mode`, `items` | Lista cargada |
| `log` | `text` | Línea para el registro |
| `progress` | `current`, `total` | Avance del borrado |
| `error` | `message` | Algo falló |
| `finished` | — | La tarea terminó, siempre, incluso tras un error |

### Estructura del repositorio

```text
discord-dm-cleaner/
├── main.pyw              Arranque
├── bridge.py             Puente interfaz ↔ Python
├── worker.py             Tareas y progreso
├── discord_api.py        Cliente de la API de Discord
├── tokens.py             Detección y descifrado de tokens
├── settings.py           Skins y preferencias
├── i18n.py               Textos de Python en español e inglés
├── requirements.txt      Dependencias de la app
├── requirements-dev.txt  Más PyInstaller y Ruff
├── pyproject.toml        Configuración de Ruff
├── package.json          ESLint y Stylelint (solo desarrollo)
├── eslint.config.js      Configuración de ESLint
├── .stylelintrc.json     Configuración de Stylelint
├── tests/
│   ├── test_pure.py      Tests de funciones puras
│   └── test_borrado.py   Tests del bucle de borrado
├── ui/
│   ├── index.html
│   ├── i18n.js           Textos de la interfaz en español e inglés
│   ├── app.js
│   ├── app.css
│   └── skins/            aero, aero-night, aero-day, frutiger-night,
│                         frutiger-evil, vectordelia, glass, win95
├── images/               Capturas del README
├── README.md             README en inglés
└── README.es.md          README en español
```

### Tests

Ninguno necesita red ni ventana:

- `test_pure.py`: funciones puras. IDs de Discord, nombres y avatares de DMs
  y grupos, resultados de la búsqueda, avatares por defecto, niveles de zoom,
  ritmos de borrado y descifrado AES de tokens.
- `test_borrado.py`: el bucle de borrado con una API de Discord falsa.
  Páginas, mensajes de sistema, borrados fallidos, esperas por límite,
  pausas del ritmo, ajuste del total, Detener y borrado por canal en
  servidores, con su tope de canales a la vez.

Con las dependencias instaladas, desde la raíz del proyecto:

```powershell
python -m unittest discover -s tests
```

### Linters

Cada lenguaje tiene el suyo:

| Lenguaje | Herramienta | Configuración |
| --- | --- | --- |
| Python | [Ruff](https://docs.astral.sh/ruff/) | `pyproject.toml` |
| JavaScript | [ESLint](https://eslint.org/) | `eslint.config.js` |
| CSS | [Stylelint](https://stylelint.io/) | `.stylelintrc.json` |
| Markdown | [markdownlint](https://github.com/DavidAnson/markdownlint-cli2) | Reglas por defecto |

Ruff se instala con `requirements-dev.txt`. ESLint y Stylelint necesitan
[Node.js](https://nodejs.org/) solo para desarrollar; la app no usa Node:

```powershell
pip install -r requirements-dev.txt
npm install
```

Para pasarlos todos:

```powershell
ruff check .
npm run lint
npx markdownlint-cli2 README.md README.es.md
```

`ruff check --fix .` y `npx stylelint "ui/**/*.css" --fix` corrigen solos lo
que es mecánico. Las reglas se han ajustado al estilo del proyecto: líneas
de hasta 110 caracteres en Python, transparencias como número (`.5`) y
bloques CSS compactos sin líneas en blanco obligatorias.

### Contribuir

- Pasa los [linters](#linters) y los [tests](#tests) antes de enviar cambios.
- El código, los comentarios, los mensajes de la interfaz y los commits van
  en **español**.
- Si cambias el README, actualiza también la versión en inglés
  (`README.md`).
- Mantén la separación de capas: nada de red fuera de `discord_api.py` y
  `tokens.py`, y nada de interfaz fuera de `ui/`.
- Para un skin nuevo, sigue [Crear tu propio skin](#crear-tu-propio-skin) y
  añade sus capturas a `images/skins/` (1000 × 700, con datos de ejemplo):
  `<slug>.png` en inglés y `<slug>.es.png` en español.

---

## Resolución de problemas

### No se encuentra el token

Si ves "No se encontró ningún token activo en el equipo":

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

### Las dependencias no instalan

- Comprueba la versión de Python: `python --version` debe ser **3.10** o
  superior.
- Actualiza pip: `python -m pip install --upgrade pip`.

### La ventana no aparece

- Reinstala pywebview: `pip install --force-reinstall pywebview`.
- La interfaz usa **Microsoft Edge WebView2**, que ya viene con Windows 10 y
  11. Si falta, instala el *WebView2 Runtime* de Microsoft.

### Muchos avisos de límite o va lento

- Es el comportamiento normal: la app frena sola para respetar a Discord.
- Para reducirlos, **elige un ritmo más lento** (ver
  [Ritmo de borrado](#ritmo-de-borrado)).

### Discord está indexando el chat

Si ves "Discord está indexando este servidor/chat...":

- Discord aún no tiene indexados los mensajes de ese chat. La app **espera y
  reintenta sola**; solo tienes que darle tiempo (pasa más en servidores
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
  [Crear un ejecutable](#crear-un-ejecutable-exe)). Constrúyelo tú desde el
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
