"""☁️ Proveedores (automático / sólo a mano / desinstalado) y elección de Miolo automático."""
import json
import time
import unittest

import _env  # noqa: F401  (debe ir antes que los módulos de Miolo)
import providers
import router

DATA = _env.TMP / "data-router"


class Fake(providers.Provider):
    """Proveedor de prueba con clave y dos modelos; `left` simula el cupo diario que le queda."""
    def __init__(self, pid, models=("modelo-a", "modelo-b"), left=None):
        super().__init__()
        self.id, self.prefix, self.name = pid, pid + ":", "Prueba " + pid
        self._models = [{"id": m, "name": m, "context": 131072} for m in models]
        self.left = left

    def available(self):
        return True

    def models(self, force=False):
        return self._models if self.available() else []

    def usage(self, force=False, mid=None):
        return None if self.left is None else {"used": 15 - self.left, "limit": 15, "remaining": self.left}


def setUpModule():
    DATA.mkdir(parents=True, exist_ok=True)
    providers.PROVIDERS.clear()
    providers._states.clear()
    providers.init(DATA)
    for p in providers.PROVIDERS.values():  # los reales no cuentan (ni se conectan): Kilo, p. ej., no necesita clave
        p.available = lambda: False
    router.init(lambda: [], lambda pid, mid, tz: 0, lambda: None, lambda: {"ready": False})


class Limits(unittest.TestCase):
    """Lo que se dice a los programas externos de los límites de un modelo."""
    def test_told_by_the_provider(self):
        d = router.limits(Fake("zz", left=4), "modelo-a")
        self.assertEqual((d["remaining"], d["limit"], d["window"], d["estimated"], d["per_minute"]), (4, 15, "day", False, None))
        self.assertTrue(0 < d["resets_at"] - time.time() <= 86400)

    def test_counted_by_miolo(self):
        p = Fake("zz")
        p.limits_per_model, p.limits = True, {"modelo-a": {"rpd": 250, "rpm": 10}}
        d = router.limits(p, "modelo-a")
        self.assertEqual((d["remaining"], d["limit"], d["estimated"], d["per_minute"]), (250, 250, True, 10))

    def test_unknown(self):
        p = Fake("zz")
        p.rpm_limit = 40
        d = router.limits(p, "modelo-a")
        self.assertEqual((d["remaining"], d["limit"], d["resets_at"], d["per_minute"]), (None, None, None, 40))
        self.assertNotIn("used_today", d)
        p.limits_per_model = True
        self.assertEqual(router.limits(p, "modelo-a")["used_today"], 0)


def keys(a):
    return {c["key"] for c in router.candidates(a)}


class ProviderStateTest(unittest.TestCase):
    def setUp(self):
        for pid in list(providers._states):
            providers.set_provider_state(pid, "auto")
        self.zz = providers.register(Fake("zz"))
        router.cooldown.clear()

    def tearDown(self):
        providers.PROVIDERS.pop("zz:", None)
        providers._states.pop("zz", None)

    def test_only_available_providers_are_candidates(self):
        self.assertEqual(keys(router.analyze([{"role": "user", "content": "hola"}])), {"zz:modelo-a", "zz:modelo-b"})

    def test_manual_is_kept_out_of_auto(self):
        providers.set_provider_state("zz", "manual")
        self.assertTrue(self.zz.available())        # se puede elegir a mano
        self.assertFalse(self.zz.in_auto())
        self.assertEqual(keys(router.analyze([{"role": "user", "content": "hola"}])), set())
        self.assertIn(self.zz, providers.installed())

    def test_off_hides_provider_but_keeps_key(self):
        providers.set_provider_state("zz", "off")
        self.assertFalse(self.zz.available())
        self.assertTrue(self.zz.configured())       # la clave sigue ahí
        self.assertNotIn(self.zz, providers.installed())
        self.assertEqual(keys(router.analyze([{"role": "user", "content": "hola"}])), set())

    def test_state_is_saved_and_auto_is_the_default(self):
        providers.set_provider_state("or", "manual")
        self.assertEqual(json.loads((DATA / "providers.json").read_text()), {"or": "manual"})
        providers.set_provider_state("or", "auto")
        self.assertEqual(json.loads((DATA / "providers.json").read_text()), {})
        self.assertEqual(providers.provider_state("gm"), "auto")

    def test_invalid_states_are_rejected(self):
        with self.assertRaises(ValueError):
            providers.set_provider_state("or", "apagado")
        with self.assertRaises(ValueError):
            providers.set_provider_state("noexiste", "off")

    def test_cooldown_and_spent_quota_skip_models(self):
        a = router.analyze([{"role": "user", "content": "hola"}])
        router.penalize("zz", "modelo-a", 429)
        self.assertTrue(router.cooling("zz", "modelo-a"))
        self.assertEqual(keys(a), {"zz:modelo-b"})
        self.zz.left = 0
        self.assertEqual(keys(a), set())


class AnalyzeTest(unittest.TestCase):
    def cat(self, text, **kw):
        return router.analyze([{"role": "user", "content": text}], **kw)["category"]

    def test_categories(self):
        self.assertEqual(self.cat("hola, ¿qué tal?"), "pregunta sencilla")
        self.assertEqual(self.cat("¿Por qué falla este código en Python?\n```python\nprint(1/0)\n```"), "programación")
        self.assertEqual(self.cat("Demuestra paso a paso que la raíz de 2 es irracional"), "razonamiento")
        self.assertEqual(self.cat("¿Qué hay en la foto?", has_images=True), "imagen")

    def test_code_thread_continues(self):
        msgs = [{"role": "user", "content": "Hazme una función"},
                {"role": "assistant", "content": "```python\ndef f(): pass\n```"},
                {"role": "user", "content": "y ahora que devuelva 2"}]
        self.assertTrue(router.analyze(msgs)["code"])

    def test_context_need_grows_with_history(self):
        small = router.analyze([{"role": "user", "content": "hola"}])
        big = router.analyze([{"role": "user", "content": "palabra " * 20000}])
        self.assertGreater(big["need_ctx"], small["need_ctx"])
        self.assertTrue(big["long"])


class PlanTest(unittest.TestCase):
    def setUp(self):
        router.cooldown.clear()
        self.fakes = [providers.register(Fake("zz")), providers.register(Fake("zy", ("otro-1", "otro-2", "otro-3")))]

    def tearDown(self):
        for f in self.fakes:
            providers.PROVIDERS.pop(f.prefix, None)
            providers._states.pop(f.id, None)

    def test_plan_orders_and_explains(self):
        out = router.plan("balanced" if "balanced" in router.BY_ID else router.PROFILES[0]["id"],
                          router.analyze([{"role": "user", "content": "hola"}]))
        self.assertTrue(out)
        self.assertTrue(all(c.get("reason") for c in out))
        scores = [c["score"] for c in out if "score" in c]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_medical_questions(self):
        for q in ("En caso de una fisura en una falange de un pie, cuál es el tratamiento más adecuado", "Tengo fiebre y tos",
                  "Dosis de ibuprofeno para un niño", "¿Cómo se cura una herida en la mano?", "Tengo el pie hinchado"):
            self.assertTrue(router.looks_medical(q), q)
        for q in ("Una fisura en la pared de casa", "Tratamiento de aguas residuales", "Mi ordenador tiene un virus", "Ruta a pie por el centro",
                  "Cuello de botella en una base de datos", "Receta de tortilla", "¿Cuál es la capital de Francia?",
                  "Un informe largo que menciona una vez la palabra hospital " + "y sigue hablando de otras cosas " * 40):
            self.assertFalse(router.looks_medical(q), q)
        self.assertTrue(router.medical_topic(["¿Cómo se trata un esguince?", "¿y cuánto tarda en curar?"]))   # sigue con el tema
        self.assertFalse(router.medical_topic(["¿Cómo se trata un esguince?", "¿Cuál es la capital de Francia?"]))

    def test_no_openrouter_fallback_without_key(self):
        out = router.plan(router.PROFILES[0]["id"], router.analyze([{"role": "user", "content": "hola"}]))
        self.assertFalse(any(c["pid"] == "or" for c in out))


if __name__ == "__main__":
    unittest.main()
