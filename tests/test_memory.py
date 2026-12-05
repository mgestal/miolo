"""🧠 Memoria personal: selección de notas y sugerencias repetidas."""
import json
import unittest

import _env  # noqa: F401  (debe ir antes que los módulos de Miolo)
import memory


class MemoryTest(unittest.TestCase):
    def setUp(self):
        memory.init(_env.TMP / f"data-{self.id()}")
        self.u = "zzmem"

    def test_add_rejects_duplicates_and_empty(self):
        memory.add(self.u, "Vivo en A Coruña")
        with self.assertRaises(ValueError):
            memory.add(self.u, "  vivo en a coruña ")
        with self.assertRaises(ValueError):
            memory.add(self.u, "   ")

    def test_select_pinned_related_and_local(self):
        memory.add(self.u, "Prefiero respuestas cortas", pin=True)
        memory.add(self.u, "Tengo una Raspberry Pi 5 con 8 GB")
        memory.add(self.u, "Mi dirección es calle Falsa 123", local=True)
        memory.add(self.u, "Me gusta el café sin azúcar")
        blk, info = memory.select(self.u, "¿Qué modelo cabe en mi Raspberry?", local_ok=False)
        texts = [x["text"] for x in info["items"]]
        self.assertIn("Prefiero respuestas cortas", texts)          # 📌 siempre
        self.assertIn("Tengo una Raspberry Pi 5 con 8 GB", texts)   # relacionada
        self.assertNotIn("Me gusta el café sin azúcar", texts)      # no viene al caso
        self.assertTrue(blk.startswith(memory.HEADER))
        _, info = memory.select(self.u, "¿Cuál es mi dirección?", local_ok=False)
        self.assertEqual(info["hidden_local"], 1)                   # 🔒 nunca a la nube
        _, info = memory.select(self.u, "¿Cuál es mi dirección?", local_ok=True)
        self.assertIn("Mi dirección es calle Falsa 123", [x["text"] for x in info["items"]])

    def test_select_respects_budget(self):
        for i in range(12):
            memory.add(self.u, f"Nota fija número {i}: " + "palabra " * 60, pin=True)
        _, info = memory.select(self.u, "hola", local_ok=True, count=False)
        self.assertLessEqual(info["tokens"], memory.BUDGET)
        self.assertGreater(info["cut"], 0)

    def test_inactive_notes_are_never_sent(self):
        it = memory.add(self.u, "Prefiero respuestas cortas", pin=True)
        memory.update(self.u, it["id"], {"on": False})
        self.assertEqual(memory.select(self.u, "hola", local_ok=True)[0], "")

    def test_suggestions_skip_reworded_notes(self):
        memory.add(self.u, "Mi nombre completo es Ana Pérez López")
        reply = json.dumps({"notes": [{"text": "Nombre completo: Ana Pérez López"},
                                      {"text": "Tengo dos gatos llamados Luna y Sol"}]})
        out = [x["text"] for x in memory.parse_suggestions(self.u, reply)]
        self.assertEqual(out, ["Tengo dos gatos llamados Luna y Sol"])

    def test_suggestions_skip_dismissed_and_garbage(self):
        memory.dismiss(self.u, "Trabajo como profesor de informática")
        reply = '```json\n{"notes": [{"text": "Trabajo de profesor de informática"}]}\n```'
        self.assertEqual(memory.parse_suggestions(self.u, reply), [])
        self.assertEqual(memory.parse_suggestions(self.u, "no es JSON"), [])

    def test_short_suggestions_are_not_fuzzy_matched(self):
        memory.add(self.u, "Uso Linux")
        out = memory.parse_suggestions(self.u, '{"notes": ["Uso Windows"]}')
        self.assertEqual([x["text"] for x in out], ["Uso Windows"])


if __name__ == "__main__":
    unittest.main()
