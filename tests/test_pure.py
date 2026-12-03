"""Tests de las funciones puras (sin red ni ventana).

Ejecutar desde la raíz del proyecto:

    .venv/Scripts/python.exe -m unittest discover -s tests
"""

import base64
import os
import sys
import unittest

from Crypto.Cipher import AES

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import settings
import tokens
from discord_api import DiscordApi, default_avatar_url
from worker import _dm_avatars, _dm_name, _snowflake

_extract_hits = DiscordApi._extract_hits


class TestSnowflake(unittest.TestCase):
    def test_entero_valido(self):
        self.assertEqual(_snowflake("123"), 123)

    def test_vacio_o_nulo_es_cero(self):
        self.assertEqual(_snowflake(None), 0)
        self.assertEqual(_snowflake(""), 0)

    def test_no_numerico_es_cero(self):
        self.assertEqual(_snowflake("abc"), 0)


class TestDmName(unittest.TestCase):
    def test_dm_usa_el_nombre_global(self):
        channel = {"type": 1, "recipients": [{"global_name": "Ana", "username": "ana98"}]}
        self.assertEqual(_dm_name(channel), "Ana")

    def test_dm_cae_al_username(self):
        channel = {"type": 1, "recipients": [{"username": "bob"}]}
        self.assertEqual(_dm_name(channel), "bob")

    def test_grupo_con_nombre(self):
        self.assertEqual(_dm_name({"type": 3, "name": "Equipo"}), "Equipo")

    def test_grupo_sin_nombre_lista_a_sus_miembros(self):
        channel = {"type": 3, "recipients": [{"username": u} for u in ("a", "b", "c", "d")]}
        self.assertEqual(_dm_name(channel), "Grupo: a, b, c +1 más")

    def test_grupo_sin_nombre_ni_miembros(self):
        self.assertEqual(_dm_name({"type": 3}), "Grupo desconocido")


class TestDmAvatars(unittest.TestCase):
    def test_un_destinatario_da_su_avatar(self):
        channel = {"type": 1, "recipients": [{"id": "7", "avatar": "abc"}]}
        avatars = _dm_avatars(channel)
        self.assertEqual(len(avatars), 1)
        self.assertIn("avatars/7/abc.png", avatars[0]["src"])

    def test_grupo_con_icono(self):
        channel = {"type": 3, "id": "9", "icon": "ic", "recipients": [{"id": "1"}, {"id": "2"}]}
        avatars = _dm_avatars(channel)
        self.assertEqual(len(avatars), 1)
        self.assertIn("channel-icons/9/ic.png", avatars[0]["src"])

    def test_grupo_sin_icono_limita_a_cuatro(self):
        channel = {"type": 3, "id": "9", "recipients": [{"id": str(i)} for i in range(6)]}
        self.assertEqual(len(_dm_avatars(channel)), 4)


class TestExtractHits(unittest.TestCase):
    def test_elige_el_acierto_del_grupo(self):
        data = {"messages": [[{"id": "1"}, {"id": "2", "hit": True}]]}
        self.assertEqual(_extract_hits(data), [{"id": "2", "hit": True}])

    def test_sin_acierto_toma_el_primero(self):
        data = {"messages": [[{"id": "1"}, {"id": "2"}]]}
        self.assertEqual(_extract_hits(data), [{"id": "1"}])

    def test_grupo_ya_plano(self):
        data = {"messages": [{"id": "5"}]}
        self.assertEqual(_extract_hits(data), [{"id": "5"}])

    def test_sin_mensajes(self):
        self.assertEqual(_extract_hits({}), [])


class TestDefaultAvatar(unittest.TestCase):
    def test_discriminador_clasico(self):
        # 1 % 5 == 1
        self.assertTrue(default_avatar_url("123", "0001").endswith("/1.png"))

    def test_sin_discriminador_usa_el_id(self):
        # (id >> 22) % 6
        expected = (int("123456789") >> 22) % 6
        self.assertTrue(default_avatar_url("123456789").endswith(f"/{expected}.png"))

    def test_valores_invalidos_caen_al_cero(self):
        self.assertTrue(default_avatar_url("no-es-un-id", "x").endswith("/0.png"))


class TestNearestZoom(unittest.TestCase):
    def test_nivel_exacto(self):
        self.assertEqual(settings._nearest_zoom(1.0), 1.0)

    def test_redondea_al_nivel_mas_cercano(self):
        self.assertEqual(settings._nearest_zoom(1.3), 1.25)

    def test_fuera_de_rango_se_limita(self):
        self.assertEqual(settings._nearest_zoom(5), 2.0)
        self.assertEqual(settings._nearest_zoom(0.1), 0.8)

    def test_no_numerico_es_el_por_defecto(self):
        self.assertEqual(settings._nearest_zoom("abc"), settings.DEFAULT_ZOOM)


class TestDecryptToken(unittest.TestCase):
    @staticmethod
    def _make_blob(key, plaintext):
        """Un blob como el que guarda Discord: 'v10' + nonce + cifrado + tag."""
        nonce = os.urandom(tokens.GCM_NONCE_LEN)
        ciphertext, tag = AES.new(key, AES.MODE_GCM, nonce).encrypt_and_digest(plaintext)
        blob = b"v10" + nonce + ciphertext + tag
        return base64.b64encode(blob).decode()

    def test_ida_y_vuelta(self):
        key = os.urandom(32)
        marked = self._make_blob(key, b"abc.def.ghi")
        self.assertEqual(tokens._decrypt_token(marked, key), "abc.def.ghi")

    def test_base64_invalido_es_none(self):
        self.assertIsNone(tokens._decrypt_token("esto no es base64 !!", os.urandom(32)))


if __name__ == "__main__":
    unittest.main()
