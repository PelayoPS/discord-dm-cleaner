"""Búsqueda de tokens de las instalaciones de Discord del equipo.

Es lo único de la app que necesita librerías de Windows: la clave de Discord
se desprotege con DPAPI (`win32crypt`) y los tokens se descifran con AES-GCM
(`Crypto`). Todo ocurre en local; a la red solo sale la comprobación de cada
token contra la API oficial de Discord, al pedir los datos de su cuenta.
"""

import asyncio
import base64
import json
import os
import re

import aiohttp
import pywintypes
import win32crypt
from Crypto.Cipher import AES

from discord_api import API, HTTP_TIMEOUT, user_avatar

# Ediciones de Discord que pueden tener sesión abierta (carpetas en %APPDATA%)
DISCORD_DIRS = ("Discord", "discordcanary", "discordptb")

# La clave maestra viene en base64, protegida con DPAPI y con el prefijo "DPAPI"
# (5 bytes) por delante, que hay que quitar antes de desprotegerla.
DPAPI_PREFIX_LEN = 5

# Los tokens cifrados van marcados con este prefijo, seguido del blob AES-GCM en
# base64: 3 bytes de versión ("v10"), 12 de nonce, el texto cifrado y 16 de tag.
ENCRYPTED_TOKEN_MARKER = "dQw4w9WgXcQ:"  # noqa: S105 - prefijo fijo de Discord, no una credencial
GCM_VERSION_LEN = 3
GCM_NONCE_LEN = 12
GCM_TAG_LEN = 16

# Formas en que aparece un token en los archivos de Discord
ENCRYPTED_TOKEN_RE = re.compile(re.escape(ENCRYPTED_TOKEN_MARKER) + r'([^"]*)')
PLAINTEXT_TOKEN_RE = re.compile(r"[\w-]{24}\.[\w-]{6}\.[\w-]{27}|mfa\.[\w-]{84}")

# Archivos de la base de datos local donde Discord deja los tokens
TOKEN_FILE_SUFFIXES = (".log", ".ldb")


# ----------------------------------------------------------------------
# Lectura local: carpetas, clave maestra y descifrado
# ----------------------------------------------------------------------
def _discord_dirs():
    """Carpetas de instalaciones de Discord presentes en este equipo."""
    roaming = os.getenv("APPDATA")
    if not roaming:
        return []
    return [os.path.join(roaming, name) for name in DISCORD_DIRS
            if os.path.isdir(os.path.join(roaming, name))]


def _master_key(discord_dir):
    """Clave con la que esa instalación cifra sus tokens, o None si no se lee.
    Un fallo en una instalación (archivo corrupto, clave de otro usuario de
    Windows...) la salta sin cortar la búsqueda en las demás."""
    try:
        with open(os.path.join(discord_dir, "Local State"), encoding="utf-8") as file:
            encrypted_key = json.load(file)["os_crypt"]["encrypted_key"]
        blob = base64.b64decode(encrypted_key)[DPAPI_PREFIX_LEN:]
        return win32crypt.CryptUnprotectData(blob, None, None, None, 0)[1]
    except (OSError, ValueError, KeyError, pywintypes.error):
        return None


def _decrypt_token(blob_b64, key):
    """Descifrar un token marcado (AES-GCM), o None si el blob no es legible."""
    try:
        blob = base64.b64decode(blob_b64)
        nonce = blob[GCM_VERSION_LEN:GCM_VERSION_LEN + GCM_NONCE_LEN]
        ciphertext = blob[GCM_VERSION_LEN + GCM_NONCE_LEN:]
        return AES.new(key, AES.MODE_GCM, nonce).decrypt(ciphertext)[:-GCM_TAG_LEN].decode()
    except (ValueError, KeyError, IndexError):
        # base64/AES/decode inválidos: no es un token legible
        return None


def _tokens_in_line(line, key):
    """Tokens que aparecen en una línea: los cifrados (se descifran con `key`)
    y los que están en texto plano (formato antiguo)."""
    for marked in ENCRYPTED_TOKEN_RE.findall(line):
        token = _decrypt_token(marked, key)
        if token:
            yield token
    yield from PLAINTEXT_TOKEN_RE.findall(line)


def _tokens_in_dir(discord_dir):
    """Tokens de una instalación de Discord. Sin clave maestra no hay nada que
    leer; un archivo ilegible no corta el resto de la carpeta."""
    key = _master_key(discord_dir)
    if key is None:
        return
    leveldb = os.path.join(discord_dir, "Local Storage", "leveldb")
    try:
        file_names = os.listdir(leveldb)
    except OSError:
        return
    for file_name in file_names:
        if not file_name.endswith(TOKEN_FILE_SUFFIXES):
            continue
        try:
            with open(os.path.join(leveldb, file_name), errors="ignore") as file:
                for line in file:
                    yield from _tokens_in_line(line, key)
        except OSError:
            continue


def find_tokens():
    """Tokens candidatos de las instalaciones de Discord del equipo, en orden de
    aparición y sin repetir. No se validan aquí: `find_accounts` lo hace al
    pedir los datos de la cuenta, con una sola petición por token."""
    tokens = []
    for discord_dir in _discord_dirs():
        for token in _tokens_in_dir(discord_dir):
            if token not in tokens:
                tokens.append(token)
    return tokens


# ----------------------------------------------------------------------
# Cuentas: una petición por token a la API oficial de Discord
# ----------------------------------------------------------------------
async def _fetch_account(session, token):
    """Cuenta de un token ({id, username, avatar, token}) o None si no vale."""
    try:
        async with session.get(f"{API}/users/@me", headers={"Authorization": token}) as resp:
            if resp.status != 200:
                return None
            data = await resp.json()
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        return None
    return {"id": data["id"],
            "username": data.get("global_name") or data.get("username", "?"),
            "avatar": user_avatar(data["id"], data.get("avatar"), data.get("discriminator")),
            "token": token}


async def find_accounts():
    """Cuentas de Discord con sesión abierta en este equipo, una por cuenta.

    Una misma cuenta puede tener varios tokens válidos (sesiones distintas,
    Canary/PTB, token rotado que aún no ha caducado); se queda el primero."""
    tokens = find_tokens()
    if not tokens:
        return []
    async with aiohttp.ClientSession(timeout=HTTP_TIMEOUT) as session:
        accounts = await asyncio.gather(*(_fetch_account(session, t) for t in tokens))
    unique = {}
    for account in accounts:
        if account and account["id"] not in unique:
            unique[account["id"]] = account
    return list(unique.values())
