"""Tests del bucle de borrado del worker con una API de Discord falsa (sin red).

Ejecutar desde la raíz del proyecto:

    .venv/Scripts/python.exe -m unittest discover -s tests
"""

import asyncio
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from worker import DiscordWorker, Pace, _gather_limited

SYSTEM_MESSAGE = 3   # tipo de mensaje de sistema (p. ej. "se unió"): no se borra


def _message(message_id, channel_id="c1", message_type=0):
    return {"id": message_id, "channel_id": channel_id, "type": message_type,
            "content": f"mensaje {message_id}"}


class FakeApi:
    """Sirve las páginas de búsqueda dadas, en orden, y apunta cada borrado."""

    def __init__(self, pages, failing_ids=(), wait=0):
        self._pages = list(pages)
        self._failing_ids = set(failing_ids)
        self._wait = wait
        self.deleted = []       # (canal, id) de cada petición de borrado
        self.sleeps = []

    async def search(self, _max_id):
        if not self._pages:
            return (0, [])
        return self._pages.pop(0)

    async def delete_message(self, channel_id, message_id):
        self.deleted.append((channel_id, message_id))
        return message_id not in self._failing_ids, self._wait

    async def sleep(self, seconds):
        self.sleeps.append(seconds)


class DeletionTestCase(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.worker = DiscordWorker(lambda kind, **data: self.events.append((kind, data)))

    def run_deletion(self, api, expected_total, group_by_channel=False):
        self.worker._target_totals = {"destino": expected_total}
        self.worker._grand_total = expected_total
        return asyncio.run(self.worker._paginate_and_delete(
            api, api.search, "destino", "", group_by_channel))

    def last_progress(self):
        progress = [data for kind, data in self.events if kind == "progress"]
        return progress[-1]["current"], progress[-1]["total"]


class TestBorradoEnDm(DeletionTestCase):
    def test_borra_todas_las_paginas(self):
        api = FakeApi([(3, [_message("3"), _message("2")]), (3, [_message("1")])])
        deleted = self.run_deletion(api, expected_total=3)
        self.assertEqual(deleted, 3)
        self.assertEqual(api.deleted, [("destino", "3"), ("destino", "2"), ("destino", "1")])

    def test_no_borra_los_mensajes_de_sistema_pero_los_cuenta(self):
        api = FakeApi([(2, [_message("2"), _message("1", message_type=SYSTEM_MESSAGE)])])
        deleted = self.run_deletion(api, expected_total=2)
        self.assertEqual(deleted, 1)
        self.assertEqual(api.deleted, [("destino", "2")])
        self.assertEqual(self.last_progress(), (2, 2))

    def test_un_borrado_fallido_cuenta_como_procesado(self):
        api = FakeApi([(2, [_message("2"), _message("1")])], failing_ids={"1"})
        deleted = self.run_deletion(api, expected_total=2)
        self.assertEqual(deleted, 1)
        self.assertEqual(self.last_progress(), (2, 2))

    def test_ignora_mensajes_repetidos_entre_paginas(self):
        api = FakeApi([(2, [_message("2"), _message("1")]), (2, [_message("1")])])
        self.assertEqual(self.run_deletion(api, expected_total=2), 2)
        self.assertEqual(len(api.deleted), 2)

    def test_respeta_la_espera_de_discord(self):
        api = FakeApi([(1, [_message("1")])], wait=1.5)
        self.run_deletion(api, expected_total=1)
        self.assertEqual(api.sleeps, [1.5])

    def test_sin_pausa_no_espera(self):
        api = FakeApi([(2, [_message("2"), _message("1")])])
        self.run_deletion(api, expected_total=2)
        self.assertEqual(api.sleeps, [])

    def test_hace_la_pausa_del_ritmo_tras_cada_borrado(self):
        self.worker._pace = Pace(min_pause=2, max_pause=2)
        api = FakeApi([(2, [_message("2"), _message("1")])])
        self.run_deletion(api, expected_total=2)
        self.assertEqual(api.sleeps, [2, 2])

    def test_espera_lo_mayor_entre_el_ritmo_y_discord(self):
        self.worker._pace = Pace(min_pause=1, max_pause=1)
        api = FakeApi([(1, [_message("1")])], wait=2.5)
        self.run_deletion(api, expected_total=1)
        self.assertEqual(api.sleeps, [2.5])

    def test_si_la_busqueda_conto_de_mas_ajusta_el_total(self):
        api = FakeApi([(10, [_message("2"), _message("1")])])
        self.run_deletion(api, expected_total=10)
        self.assertEqual(self.last_progress(), (2, 2))

    def test_si_la_busqueda_falla_no_borra_nada(self):
        api = FakeApi([])
        api.search = lambda _max_id: asyncio.sleep(0, result=None)
        self.assertEqual(self.run_deletion(api, expected_total=0), 0)
        self.assertEqual(api.deleted, [])

    def test_detener_para_tras_el_mensaje_actual(self):
        api = FakeApi([(3, [_message("3"), _message("2"), _message("1")])])
        original_delete = api.delete_message

        async def delete_and_stop(channel_id, message_id):
            self.worker.stop()
            return await original_delete(channel_id, message_id)

        api.delete_message = delete_and_stop
        self.assertEqual(self.run_deletion(api, expected_total=3), 1)


class TestBorradoEnServidor(DeletionTestCase):
    def test_borra_cada_mensaje_en_su_canal(self):
        page = [_message("4", "a"), _message("3", "b"), _message("2", "a"), _message("1", "b")]
        api = FakeApi([(4, page)])
        deleted = self.run_deletion(api, expected_total=4, group_by_channel=True)
        self.assertEqual(deleted, 4)
        self.assertCountEqual(api.deleted, [("a", "4"), ("a", "2"), ("b", "3"), ("b", "1")])
        self.assertEqual(self.last_progress(), (4, 4))

    def max_channels_at_once(self, parallel_channels):
        """Cuántos canales llegan a borrar a la vez con ese tope."""
        self.worker._pace = Pace(parallel_channels=parallel_channels)
        page = [_message(str(i), channel) for i, channel in enumerate("abcabc")]
        api = FakeApi([(6, page)])
        busy, peak = set(), 0
        original_delete = api.delete_message

        async def delete_slowly(channel_id, message_id):
            nonlocal peak
            busy.add(channel_id)
            peak = max(peak, len(busy))
            await asyncio.sleep(0)      # cede el turno a los otros canales
            busy.discard(channel_id)
            return await original_delete(channel_id, message_id)

        api.delete_message = delete_slowly
        self.run_deletion(api, expected_total=6, group_by_channel=True)
        self.assertEqual(len(api.deleted), 6)
        return peak

    def test_sin_tope_borra_en_todos_los_canales_a_la_vez(self):
        self.assertEqual(self.max_channels_at_once(None), 3)

    def test_respeta_el_tope_de_canales_a_la_vez(self):
        self.assertEqual(self.max_channels_at_once(1), 1)
        self.assertEqual(self.max_channels_at_once(2), 2)


class TestGatherLimited(unittest.TestCase):
    def test_devuelve_los_resultados_en_orden(self):
        async def double(n):
            return n * 2

        results = asyncio.run(_gather_limited([double(n) for n in range(5)], 2))
        self.assertEqual(results, [0, 2, 4, 6, 8])


if __name__ == "__main__":
    unittest.main()
