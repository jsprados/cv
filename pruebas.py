#!/usr/bin/env python3
"""Comprueba, sin conexión, los datos que se van a publicar y las reglas del programa."""
import copy
import json
import re
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import actualizar as a

AQUI = Path(__file__).resolve().parent
DATOS = json.loads((AQUI / "datos.json").read_text(encoding="utf-8"))
FUENTES = {"wos", "scopus", "scholar", "openalex", "researchgate", "scite"}
CAMPOS = {"documentos", "citas", "h", "otros"}


class Datos(unittest.TestCase):
    """Un dato mal escrito a mano no debe llegar a la web."""

    def test_fuentes_y_cifras(self):
        self.assertEqual(set(DATOS["indicadores"]), FUENTES)
        for fuente, f in DATOS["indicadores"].items():
            with self.subTest(fuente):
                self.assertLessEqual(CAMPOS | {"fecha", "via"}, set(f))
                self.assertLessEqual(set(f), CAMPOS | {"fecha", "fechas", "via", "desde", "interes"})
                for c in CAMPOS:
                    if not (c == "h" and fuente == "scite"):
                        self.assertIs(type(f[c]), int, c)
                        self.assertTrue(0 <= f[c] < 10**7, c)
                self.assertLessEqual(f["h"] or 0, f["documentos"])
        self.assertIsNone(DATOS["indicadores"]["scite"]["h"])

    def test_fechas(self):
        hoy = datetime.now(ZoneInfo("Europe/Madrid")).date()
        for fuente, f in DATOS["indicadores"].items():
            with self.subTest(fuente):
                self.assertLessEqual(date.fromisoformat(f["fecha"]), hoy)
                self.assertLessEqual(set(f.get("fechas", {})), CAMPOS)
                for suya in f.get("fechas", {}).values():
                    self.assertLess(date.fromisoformat(suya), date.fromisoformat(f["fecha"]))

    def test_bloque(self):
        bloque = (AQUI / "bloque.html").read_text(encoding="utf-8")
        self.assertTrue(bloque.isascii(), "el bloque debe poder pegarse con cualquier editor")
        for fuente in FUENTES:
            self.assertRegex(bloque, rf"\b{fuente}: \"")
        self.assertIsNone(re.search(r"innerHTML|insertAdjacentHTML|document\.write|eval\(", bloque))


class Programa(unittest.TestCase):
    def setUp(self):
        self.d = copy.deepcopy(DATOS)
        self.d["indicadores"]["openalex"].update(documentos=174, citas=2250, h=20, otros=35, fecha="2026-12-24")
        self.d["indicadores"]["scite"].update(documentos=55, citas=848, otros=890, fecha="2026-12-12")
        self.d["indicadores"]["scite"].pop("fechas", None)
        self.antes = copy.deepcopy(self.d)

    def renovar(self, hoy="2026-12-25", aceptar=False, **lectores):
        def falla():
            raise AssertionError("no debía leerse")
        todos = {"openalex": falla, "scite": falla, **lectores}
        usar = {k: v for k, v in todos.items() if k in lectores}
        return a.renovar(self.d, date.fromisoformat(hoy), usar, aceptar)

    def test_lectura_normal(self):
        _, avisos = self.renovar(openalex=lambda: {"documentos": 175, "citas": 2252, "h": 20, "otros": 35})
        f = self.d["indicadores"]["openalex"]
        self.assertEqual((f["documentos"], f["citas"], f["fecha"], avisos), (175, 2252, "2026-12-25", []))
        self.assertNotIn("fechas", f)

    def test_lo_no_leido_conserva_su_fecha(self):
        self.renovar(scite=lambda: {"citas": 849})
        self.renovar("2027-01-01", scite=lambda: {"citas": 850})
        f = self.d["indicadores"]["scite"]
        self.assertEqual((f["citas"], f["fecha"]), (850, "2027-01-01"))
        self.assertEqual(f["fechas"], {"documentos": "2026-12-12", "otros": "2026-12-12"})

    def test_cambio_brusco_no_se_publica(self):
        for malo in ({"documentos": 174, "citas": 1200, "h": 20, "otros": 35},
                     {"documentos": 174, "citas": 22520, "h": 20, "otros": 35},
                     {"documentos": 174, "citas": 2252, "h": 12, "otros": 35},
                     {"documentos": 174, "citas": None, "h": 20, "otros": 35},
                     {"documentos": 174, "citas": True, "h": 20, "otros": 35}):
            with self.subTest(malo):
                _, avisos = self.renovar(openalex=lambda: dict(malo))
                self.assertEqual(self.d, self.antes)
                self.assertEqual(len(avisos), 1)

    def test_cambio_brusco_aceptado_a_mano(self):
        _, avisos = self.renovar(aceptar=True, openalex=lambda: {"documentos": 174, "citas": 1200, "h": 15, "otros": 20})
        self.assertEqual((self.d["indicadores"]["openalex"]["citas"], avisos), (1200, []))

    def test_fuente_caida(self):
        def cae():
            raise OSError("sin conexión")
        hecho, avisos = self.renovar(openalex=cae)
        self.assertEqual((self.d, avisos, len(hecho)), (self.antes, [], 1))
        _, avisos = self.renovar("2027-01-10", openalex=cae)
        self.assertEqual((self.d, len(avisos)), (self.antes, 1))

    def test_no_se_lee_antes_de_tiempo(self):
        self.d["indicadores"]["scite"]["fecha"] = "2026-12-20"
        self.antes = copy.deepcopy(self.d)
        def lee():
            raise AssertionError("no tocaba")
        self.renovar(scite=lee)
        self.assertEqual(self.d, self.antes)

    def test_doi_ajenos_y_repetidos(self):
        ident = lambda v, r="self": {"external-id-type": "doi", "external-id-value": v, "external-id-relationship": r}
        orcid = {"group": [{"work-summary": [
            {"external-ids": {"external-id": [ident("https://doi.org/10.1/ABC"), ident("10.1/libro", "part-of")]}},
            {"external-ids": {"external-id": [ident("10.1/abc")]}}, {"external-ids": None}]}]}
        pedir, a.pedir = a.pedir, lambda url, cuerpo=None: orcid
        try:
            self.assertEqual(a.dois_de_orcid(), ["10.1/abc"])
        finally:
            a.pedir = pedir


if __name__ == "__main__":
    unittest.main()
