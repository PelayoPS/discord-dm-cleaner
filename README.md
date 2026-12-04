# Discord Evil

**English** | [Español](README.es.md)

A Windows desktop tool that **deletes your own Discord messages**: in a DM
or group chat, across a whole server (every channel and thread) or
everywhere at once. HTML/CSS interface with seven skins on top of a Python
backend, glued together with pywebview.

![Python](https://img.shields.io/badge/Python-3.10+-green)
![Platform](https://img.shields.io/badge/OS-Windows_10_|_11-0a7d55)
![License](https://img.shields.io/badge/License-MIT-yellow)

![Discord Evil interface](images/gui.png)

> The repository is called `discord-dm-cleaner`; the app, **Discord Evil**.
> They are the same thing.
>
> The app's interface is in **Spanish**. This README quotes buttons and
> messages as they appear on screen, with an English translation.

---

## Contents

- [Quick start](#quick-start)
- [Features](#features)
- [Security and privacy](#security-and-privacy)
- [Requirements](#requirements)
- [Installation](#installation)
- [Usage](#usage)
- [How deletion works](#how-deletion-works)
- [Skins](#skins)
- [Zoom](#zoom)
- [Deletion pace](#deletion-pace)
- [Building an executable (.exe)](#building-an-executable-exe)
- [Development](#development)
- [Troubleshooting](#troubleshooting)
- [Legal notice](#legal-notice)
- [License and credits](#license-and-credits)

---

## Quick start

```powershell
git clone https://github.com/PelayoPS/discord-dm-cleaner.git
cd discord-dm-cleaner
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.pyw
```

With Discord open on your computer, click **Active tokens**, double-click
your account, pick a DM or server and click **Delete**.

---

## Features

- 💬 **DMs, group chats and servers**: delete in one, in several selected
  ones or in all of them at once. In a server it goes through every channel
  and thread.
- 📊 **Real percentage**: before deleting, it counts your messages with
  Discord's search, so the progress bar shows real progress.
- 🐢 **You choose the pace**: from "Maximum", with no pauses, to "Very
  careful", with several seconds between deletions.
  See [Deletion pace](#deletion-pace).
- 🛑 **Stop whenever you want**: stops safely after the current message.
- 📝 **Live log**: every deleted message, rate-limit warnings and errors.
- 🔍 **Search and multi-select**: filter the list and select with `Ctrl`,
  `Shift` or `Ctrl` + `A`.
- 🔐 **Token detection**: finds the accounts logged in to Discord, Discord
  PTB and Discord Canary, or lets you paste the token by hand.
- 🎨 **Seven skins**: each one changes the whole look, not just the colours.
  See [Skins](#skins).
- 🔎 **Zoom from 80 % to 200 %**: scales the content without resizing the
  window.
- 🌐 **English or Spanish**: switch with the flag selector in the title bar.
  The first time, it follows the Windows display language.
- 💾 **Remembers your preferences**: the language, the skin, the zoom and the
  pace, never the token.

---

## Security and privacy

> **TL;DR:** the app runs **entirely on your computer**, only talks to
> **Discord's official servers** and **never stores your token or sends it
> anywhere else**. You don't have to take my word for it: all of this is
> **verifiable** by reading the code and watching the network traffic.

### How the token is handled

- **Where it comes from:** Discord's local files on your computer
  (`%APPDATA%\Discord\Local State` and the `Local Storage\leveldb` folder,
  plus their PTB and Canary equivalents). The app **only opens them for
  reading**.
- **How it is decrypted:** Discord stores the token encrypted. It is
  decrypted on your machine in two steps, without leaving it:
  1. The master key is unprotected with **Windows DPAPI**
     (`win32crypt.CryptUnprotectData`), which only works under your own
     Windows user session.
  1. That key decrypts the token with **AES-GCM** (`pycryptodome`).
- **How it is validated:** when you click **Tokens activos**, each token
  found is checked with a request to `discord.com/api/v9/users/@me`, which
  returns its account's name and avatar. If an account has several valid
  tokens, it is shown only once.
- **Where it lives:** **in memory only**, while the app is open. **It is
  never written to disk**: no database, no `keyring`, no logs with the
  token.
- **Where it is sent:** only to Discord, in the `Authorization` header of
  the **HTTPS** requests to `discord.com`. Nowhere else.
- **On close:** it disappears with the process; nothing is left behind.

The only file the app writes is `%APPDATA%\DiscordEvil\settings.json`, with
the chosen skin, zoom and pace.

### What it talks to

These are the **only** network destinations in the whole codebase:

```text
discord.com/api/v9/...  → official API (accounts, lists, search, deletion)
cdn.discordapp.com/...  → avatars and icons (loaded by the interface)
```

There is **no** third-party server, telemetry, analytics or
"phone home".

### How to check it yourself

1. **Read the code.** It is plain Python and JavaScript, not obfuscated or
   compiled. See [Architecture](#architecture) for what each module does.
1. **Check the network destinations.** Only `discord.com` and
   `cdn.discordapp.com` should show up:

   ```powershell
   Select-String -Path *.py,*.pyw,ui\* -Pattern "https?://" |
       ForEach-Object { $_.Matches.Value } |
       Sort-Object -Unique
   ```

1. **Check that nothing is persisted.** The only write is the preferences
   one in `settings.py`; the token is never written:

   ```powershell
   Select-String -Path *.py,*.pyw -Pattern "open\(|keyring|json.dump|pickle"
   ```

1. **Watch it live.** Run the app with a network monitor (Wireshark,
   Fiddler or Windows Resource Monitor) and you will see it only talks to
   `discord.com` and `cdn.discordapp.com`.
1. **Build it yourself.** Build the `.exe` from source (see
   [Building an executable](#building-an-executable-exe)) instead of using a
   third-party binary.

Also, the bridge to the interface (`bridge.py`) keeps the window and the
worker in private attributes on purpose: pywebview exposes everything public
to JavaScript, so this way the page only sees the methods it needs.

### What it does NOT protect you from

- **The token is a very powerful credential:** it gives full access to your
  Discord account. Any app that reads it (this one included) runs on trust;
  the guarantee here is that you can read the code and see it doesn't leak
  it.
- **Deletion is irreversible:** there is no recycle bin; deleted messages
  cannot be recovered.
- **It only decrypts under your Windows user:** DPAPI ties decryption to
  your session, but if someone already controls your Windows session, they
  also have your Discord.
- **Risk to your account:** see the [legal notice](#legal-notice).

---

## Requirements

- **Windows 10 or 11**: token extraction uses DPAPI and the interface uses
  Microsoft Edge WebView2, which ships with the system.
- **Python 3.10** or later (required by `aiohttp`).
- The **Discord** desktop app, logged in, only if you want the token to be
  detected automatically.
- An internet connection.

---

## Installation

```powershell
# 1. Clone the repository
git clone https://github.com/PelayoPS/discord-dm-cleaner.git
cd discord-dm-cleaner

# 2. (Recommended) create a virtual environment
python -m venv .venv
.venv\Scripts\activate

# 3. Install the dependencies
pip install -r requirements.txt
```

Versions are pinned to the tested ones. All of them are public on PyPI:

| Package | File | Used for |
| --- | --- | --- |
| `pywebview` | `requirements.txt` | Window with the HTML/CSS interface |
| `aiohttp` | `requirements.txt` | HTTPS requests to Discord |
| `pycryptodome` | `requirements.txt` | AES decryption of the token |
| `pywin32` | `requirements.txt` | Windows DPAPI (token key) |
| `pyinstaller` | `requirements-dev.txt` | Only to build the `.exe` |

To develop or package, install `requirements-dev.txt`, which already
includes the app's dependencies.

---

## Usage

```powershell
python main.pyw
```

### Logging in

- **Active tokens**: lists the accounts logged in to your
  installed Discord, with their name and avatar. **Double-click** one to log
  in. The reload button searches again.
- Or paste your token in the field and click **Log in**, or press `Enter`.

### Main window

| Button | What it does |
| --- | --- |
| **Servers / DMs** | Switches between DMs and servers |
| **Delete** | Deletes your messages in the selection |
| **Delete all** | Deletes in **all** DMs or servers; asks |
| **Reload** | Reloads the list |
| **Stop** | Stops safely after the current message |

Below the buttons, the **Deletion pace** dropdown
decides how long to wait between deletions (see
[Deletion pace](#deletion-pace)).

The **Log** shows every step and the **progress bar** shows the
real progress.

### Selecting in the list

| Action | How |
| --- | --- |
| Pick one | Click |
| Add or remove one | `Ctrl` + click |
| Pick a range | `Shift` + click |
| Pick all visible | `Ctrl` + `A` with the list focused |
| Filter | Type in **Search...** |

### The window

The window has no Windows frame: **drag the title bar** to move it,
**double-click** it to maximize and **drag the edges or corners** to resize.

---

## How deletion works

1. **Load the list.** Asks Discord's API for your DMs and group chats, or
   your servers.
1. **Count.** Uses Discord's search by author to know how many of your
   messages are in each place. That way the percentage is real from the
   start, and places where you have nothing are skipped.
1. **Search and delete page by page.** Fetches your messages from newest to
   oldest and deletes them:
   - In **DMs**, it handles several at once, depending on the chosen pace.
   - In **servers**, it goes one at a time, because search has a strict
     limit, and inside each server it deletes in several channels at once,
     because each channel has its own limit.
1. **Keep the chosen pace.** After each deletion it waits for the
   [pace](#deletion-pace)'s pause or for what Discord asks, whichever is
   longer.
1. **Respect Discord.** It waits when the `X-RateLimit` headers say the
   limit is used up or a `429` comes back. A global `429` pauses every
   request. If Discord answers that it is still indexing the chat (`202`),
   it waits and retries on its own.
1. **Skip what can't be deleted.** System messages (calls, "joined",
   pins...) count towards progress but are not deleted.

---

## Skins

Pick the skin from the dropdown in the main window's **title bar**. The
change is instant and remembered for the next launch, in the login window
too.

| Skin | Family | In one sentence |
| --- | --- | --- |
| Frutiger Aero (night) | `aero` | Vista/7 at night, aurora and glass |
| Frutiger Aero (day) | `aero` | Blue sky, green hills and bubbles |
| Frutiger Night | `aero` | Piano black, reflected city and bokeh |
| Frutiger Evil | `aero` | Radioactive green, toxic fog and CRT |
| Frutiger Metro (Vectordelia) | `vectordelia` | 2005-2012 vector art |
| Glassmorphism | `glass` | Colour blobs behind frosted glass |
| Windows 95 | `win95` | Classic grey with 3D bevels |

*Screenshots taken with sample data. Animated backgrounds move in the app.*

### Frutiger Aero (night)

The default skin. The Vista/7 desktop at night: deep blue with moving
aurora ribbons, frosted glass panels, glossy pill-shaped buttons, the red
Windows 7 close button and Vista's green progress bar.

![Frutiger Aero (night) skin](images/skins/dark-aero.png)

### Frutiger Aero (day)

Blue sky with sun and light rays, bright green hills, glossy aqua buttons
and transparent bubbles floating up.

![Frutiger Aero (day) skin](images/skins/aero-sky.png)

### Frutiger Night

Aero in the small hours: glossy piano black, a lit-up city reflected on a
polished floor, bokeh lights that float and twinkle, and electric blue and
violet glows. The glass is less frosted than in the other Aero skins so the
city shows through the panels.

![Frutiger Night skin](images/skins/frutiger-night.png)

### Frutiger Evil

The dark side of Aero: radioactive green on black, breathing toxic fog,
warping bubbles, a flickering neon title, blood-red delete buttons, hazard
stripes on the progress bar and CRT monitor scanlines.

![Frutiger Evil skin](images/skins/frutiger-evil.png)

### Frutiger Metro (Vectordelia)

What the internet calls "Frutiger Metro" is actually
[Vectordelia](https://aesthetics.fandom.com/wiki/Vectordelia): the
maximalist vector art of 2005-2012 (iPod silhouette ads, the Xbox 360
dashboard, Just Dance menus), not the flat Metro of Windows 8.

- **Background:** black with the CMYK palette (cyan, magenta, lime and
  orange), sunbursts spinning from a central point, vines with swirls and
  sparkles in the corners, striped circles, glossy bubbles and halftone
  dots.
- **Controls:** glossy pill buttons, panels with a gradient border that pop
  in with a bounce, and italic titles with a coloured shadow.
- **List and progress:** round avatars with a coloured ring, a cyan to
  magenta gradient selection and a bar that cycles through the palette with
  moving stripes.

![Frutiger Metro (Vectordelia) skin](images/skins/frutiger-metro.png)

Alerts and confirmations are a card with a gradient border and rays in the
corner:

![Vectordelia dialog](images/skins/frutiger-metro-dialog.png)

### Glassmorphism

Bright colour blobs floating behind frosted glass panels with real blur,
thin light borders and white text.

![Glassmorphism skin](images/skins/glass.png)

### Windows 95

Classic grey with 3D bevels, a navy title bar, dotted focus outlines,
patterned scrollbars with arrows and a block progress bar. No animations.

![Windows 95 skin](images/skins/win95.png)

### Reduced motion

If **reduce animations** is turned on in Windows (*Settings → Accessibility
→ Visual effects*), the skins keep their backgrounds and effects still.

### Creating your own skin

Skins are plain CSS in `ui/skins/`; Python only needs to register them.

1. **Create** `ui/skins/my-skin.css`. Wrap it in `@layer skin` and use the
   `[data-skin="my-skin"]` selector. The minimum is to redefine the colour
   variables from `ui/app.css` (`--text`, `--accent`, `--window-bg`,
   `--surface`, `--control-bg`...); from there you can change the shape of
   any component.
1. **Link it** in `ui/index.html` next to the others:

   ```html
   <link rel="stylesheet" href="skins/my-skin.css">
   ```

1. **Register it** in `SKINS` inside `settings.py`, with its family:

   ```python
   "my-skin": "family",
   ```

1. **Name it** in each language in `MESSAGES` inside `i18n.py`:

   ```python
   "skin.my-skin": "My skin",
   ```

The **family** groups skins that share a structure: the skin sets the
palette and the family, the shape of the components.

- **`aero` family:** the glossy look lives in `ui/skins/aero.css` and each
  skin only sets its colours (`--aero-*` variables) and its background.
  Copy `aero-night.css` and change the palette.
- **`vectordelia` family:** in `ui/skins/vectordelia.css`, add a
  `[data-skin="..."]` block that only defines its palette (`--vd-cyan`,
  `--vd-magenta`, `--vd-lime`, `--vd-orange` and `--vd-ink`), for example a
  pastel version or a black and red "grunge" one.
- **Your own family:** use a new name, like `glass` and `win95` do.

---

## Zoom

| Action | Shortcut |
| --- | --- |
| Zoom in | `Ctrl` + `+` or `Ctrl` + wheel up |
| Zoom out | `Ctrl` + `-` or `Ctrl` + wheel down |
| Back to 100 % | `Ctrl` + `0`, or click the percentage |

There are also magnifier buttons in the title bar. It goes from **80 % to
200 %** and is remembered between sessions.

Zoom only scales the content: **the window doesn't change size** and
neither does the title bar. If the content doesn't fit at high zoom, the two
columns stack and a vertical scrollbar appears.

---

## Deletion pace

Pick how much risk you want to take in the **Deletion pace** dropdown,
below the delete buttons. The chosen pace is explained
underneath and remembered for next time. It can't be changed while
deleting.

| Pace | Pause between deletions | DMs at once | Channels at once (server) |
| --- | --- | --- | --- |
| Maximum | None | 3 | All |
| Normal (default) | 0.5–1 s | 2 | 2 |
| Careful | 1.5–3 s | 1 | 1 |
| Very careful | 4–8 s | 1 | 1 |

- The pause is **random** within the range, so deletions don't happen at
  exact intervals.
- If Discord asks to wait longer than the pause, it waits as long as
  Discord asks.
- Servers always go **one at a time**, whatever the pace.
- "Maximum" is how v2.0.0 behaved.

> Discord doesn't publish at what pace it flags an account: these values are
> an **estimate** and no pace is safe (see the
> [legal notice](#legal-notice)). The faster you go, the more **rate-limit**
> warnings you'll see and the higher the risk. If you see many "limit"
> messages in a row, **pick a slower pace**.

The paces live in `PACES` inside `settings.py`; each one is a `Pace` from
`worker.py` with the minimum and maximum pause and the DMs and channels at
once. Their names are in `i18n.py` (`"pace.<slug>"`).

---

## Building an executable (.exe)

```powershell
pip install -r requirements-dev.txt
pyinstaller --onefile --windowed --add-data="ui;ui" `
    --name="Discord Evil" main.pyw
```

The result ends up in `dist/Discord Evil.exe`.

> ⚠️ It's normal for some antivirus software to flag the `.exe` as
> suspicious: PyInstaller bundles a Python interpreter and the program reads
> the Discord token, two things antivirus software watches for. It's a
> **false positive**. If you don't trust a binary, **build it yourself from
> source** or run it directly with `python main.pyw`.

---

## Development

### Architecture

```text
ui/ (HTML, CSS, JS)
   │  window.pywebview.api.<method>()          ▲  poll_events()
   ▼                                           │
bridge.py ─────────────────────────────── event queue
   │                                           ▲
   ├─► tokens.py    (DPAPI + AES-GCM, local)   │  emit(kind, ...)
   ├─► settings.py  (language, skin, zoom...)  │
   └─► worker.py ──────────────────────────────┘
          │
          ▼
       discord_api.py ──► discord.com/api/v9
```

| Module | Responsibility |
| --- | --- |
| `main.pyw` | Startup: creates the window and loads `ui/index.html` |
| `bridge.py` | Bridge between the interface and Python; methods the JS calls |
| `worker.py` | Background tasks: listing, counting, deleting and progress |
| `discord_api.py` | Discord requests, retries and rate limits; network only |
| `tokens.py` | Finds and decrypts tokens; sole user of Windows libraries |
| `settings.py` | Skins, paces and preferences (language, skin, zoom and pace) |
| `i18n.py` | Python's texts (log, errors, skin and pace names) |
| `ui/app.js` | Interface: login, list, selection, zoom, language and dialogs |
| `ui/i18n.js` | The interface's texts in each language |
| `ui/app.css` | Layout and components; default design tokens |
| `ui/skins/` | One CSS file per skin or family |

Each layer ignores the ones above it: `discord_api.py` knows nothing about
tasks or the interface, and `worker.py` knows nothing about the window. The
worker reports with `emit(kind, **data)` and the interface collects those
events with `poll_events()`.

| Event | Data | When |
| --- | --- | --- |
| `list_loading` | `mode` | The list starts loading |
| `list_ready` | `mode`, `items` | List loaded |
| `log` | `text` | A line for the log |
| `progress` | `current`, `total` | Deletion progress |
| `error` | `message` | Something failed |
| `finished` | — | The task ended, always, even after an error |

### Repository layout

```text
discord-dm-cleaner/
├── main.pyw              Startup
├── bridge.py             Interface ↔ Python bridge
├── worker.py             Tasks and progress
├── discord_api.py        Discord API client
├── tokens.py             Token detection and decryption
├── settings.py           Skins and preferences
├── i18n.py               Python's texts in Spanish and English
├── requirements.txt      App dependencies
├── requirements-dev.txt  Plus PyInstaller and Ruff
├── pyproject.toml        Ruff configuration
├── package.json          ESLint and Stylelint (development only)
├── eslint.config.js      ESLint configuration
├── .stylelintrc.json     Stylelint configuration
├── tests/
│   ├── test_pure.py      Pure function tests
│   └── test_borrado.py   Deletion loop tests
├── ui/
│   ├── index.html
│   ├── i18n.js           Interface texts in Spanish and English
│   ├── app.js
│   ├── app.css
│   └── skins/            aero, aero-night, aero-day, frutiger-night,
│                         frutiger-evil, vectordelia, glass, win95
├── images/               README screenshots
├── README.md             English README
└── README.es.md          Spanish README
```

### Tests

None of them need the network or a window:

- `test_pure.py`: pure functions. Discord IDs, DM and group chat names and
  avatars, search results, default avatars, zoom levels, deletion paces and
  AES token decryption.
- `test_borrado.py`: the deletion loop against a fake Discord API. Pages,
  system messages, failed deletions, rate-limit waits, pace pauses, total
  adjustment, Stop and per-channel deletion in servers, with its cap on
  channels at once.

With the dependencies installed, from the project root:

```powershell
python -m unittest discover -s tests
```

### Linters

Each language has its own:

| Language | Tool | Configuration |
| --- | --- | --- |
| Python | [Ruff](https://docs.astral.sh/ruff/) | `pyproject.toml` |
| JavaScript | [ESLint](https://eslint.org/) | `eslint.config.js` |
| CSS | [Stylelint](https://stylelint.io/) | `.stylelintrc.json` |
| Markdown | [markdownlint](https://github.com/DavidAnson/markdownlint-cli2) | Default rules |

Ruff is installed with `requirements-dev.txt`. ESLint and Stylelint need
[Node.js](https://nodejs.org/) for development only; the app doesn't use
Node:

```powershell
pip install -r requirements-dev.txt
npm install
```

To run them all:

```powershell
ruff check .
npm run lint
npx markdownlint-cli2 README.md README.es.md
```

`ruff check --fix .` and `npx stylelint "ui/**/*.css" --fix` fix the
mechanical issues on their own. The rules are tuned to the project's style:
lines up to 110 characters in Python, alpha values as numbers (`.5`) and
compact CSS blocks without mandatory blank lines.

### Contributing

- Run the [linters](#linters) and the [tests](#tests) before sending
  changes.
- Code, comments, interface text and commits are written in **Spanish**.
- If you change the README, update the Spanish version (`README.es.md`)
  too.
- Keep the layers apart: no networking outside `discord_api.py` and
  `tokens.py`, and no interface code outside `ui/`.
- For a new skin, follow [Creating your own skin](#creating-your-own-skin)
  and add its screenshots to `images/skins/` (1000 × 700, with sample data):
  `<slug>.png` in English and `<slug>.es.png` in Spanish.

---

## Troubleshooting

### The token isn't found

If you see "No active token was found on this computer":

- Make sure the **Discord desktop app** is installed and **logged in**.
- Close and reopen Discord, then try again.
- Alternatively, **enter the token by hand** in the login window.
- Detection doesn't work with Discord in the **browser**, only with the
  desktop app.

### The win32crypt module is missing

If you see `ModuleNotFoundError: No module named 'win32crypt'`:

- `pywin32` is missing: `pip install pywin32`.
- If it still fails after installing it, run the post-install script:

  ```powershell
  python .venv\Scripts\pywin32_postinstall.py -install
  ```

### The Crypto module is missing

If you see `ModuleNotFoundError: No module named 'Crypto'`:

- Install **pycryptodome** (not `pycrypto`, which is obsolete):
  `pip install pycryptodome`.
- If old `crypto` or `pycrypto` packages conflict with it, uninstall them
  first:

  ```powershell
  pip uninstall crypto pycrypto -y
  pip install pycryptodome
  ```

### Dependencies won't install

- Check your Python version: `python --version` must be **3.10** or later.
- Upgrade pip: `python -m pip install --upgrade pip`.

### The window doesn't appear

- Reinstall pywebview: `pip install --force-reinstall pywebview`.
- The interface uses **Microsoft Edge WebView2**, which ships with Windows
  10 and 11. If it's missing, install Microsoft's *WebView2 Runtime*.

### Many rate-limit warnings or it's slow

- That's expected: the app slows down on its own to respect Discord.
- To reduce them, **pick a slower pace** (see
  [Deletion pace](#deletion-pace)).

### Discord is indexing the chat

If you see "Discord is indexing this server/chat...":

- Discord hasn't indexed that chat's messages yet. The app **waits and
  retries on its own**; just give it time (it happens more in new or very
  large servers).

### Some messages aren't deleted

- That's expected: messages in **archived or locked threads**, in
  **channels you no longer have access to** and **system messages** (call
  notices, join notices, etc.) can't be deleted. The app marks them as
  processed and moves on.
- It only finds messages in servers you are **still a member of**. If you
  left a server, you would have to rejoin it to delete your messages there.

### The antivirus blocks the .exe

- False positive (see the note in
  [Building an executable](#building-an-executable-exe)). Build it yourself
  from source or run it with `python main.pyw`.

### I can't move or resize the window

- The window uses its own title bar: **drag it from the top strip** to move
  it and **from the edges or corners** to resize it. Double-click the bar
  to maximize.

---

## Legal notice

This tool is for **personal use** and only deletes **your own messages**.

Automating a user account (self-bot) **is against Discord's Terms of
Service**, no matter how safe the program is on your computer. Using this
tool may get your account **flagged or banned** by Discord. **Use it at your
own risk.** The authors are not responsible for misuse or for any
consequences to your account.

---

## License and credits

Licensed under **MIT**; see the [LICENSE](LICENSE) file.

**Developed by:** PelayoPS
