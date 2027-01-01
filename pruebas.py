#!/usr/bin/env python3
"""Comprueba, sin conexión, los datos que se van a publicar y las reglas de los programas."""
import copy
import json
import re
import subprocess
import unittest
import xml.dom.minidom
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

import actualizar as a
import comparar as c
import montar as m
import vigilar as v

AQUI = Path(__file__).resolve().parent
DATOS = json.loads((AQUI / "datos.json").read_text(encoding="utf-8"))
HOY = datetime.now(ZoneInfo("Europe/Madrid")).date()
FUENTES = {"wos", "scopus", "scholar", "openalex", "researchgate", "semantic", "scite"}
CAMPOS = {"documentos", "citas", "h", "otros"}
TOTALES = {"articulos", "libros", "capitulos", "comunicaciones", "comunicaciones_internacionales",
           "proyectos", "proyectos_europeos", "proyectos_nacionales", "proyectos_andaluces", "proyectos_ip",
           "contratos", "contratos_ip", "prestaciones", "prestaciones_ip"}
COMUNES = {"id", "doi", "titulo", "anio", "autores", "editorial", "alta"}
OBRA = COMUNES | {"tipo", "en", "doi_libro"}
CONJUNTO = COMUNES | {"version", "fecha"}


class Datos(unittest.TestCase):
    """Un dato mal escrito a mano no debe llegar a la web."""

    def pasada(self, fecha):
        self.assertLessEqual(date.fromisoformat(fecha), HOY)

    def test_fuentes_y_cifras(self):
        self.assertEqual(set(DATOS["indicadores"]), FUENTES)
        for fuente, f in DATOS["indicadores"].items():
            with self.subTest(fuente):
                self.assertLessEqual(CAMPOS | {"fecha", "via"}, set(f))
                self.assertLessEqual(set(f), CAMPOS | {"fecha", "fechas", "via", "desde", "interes"})
                for campo in CAMPOS:
                    if not (campo == "h" and fuente == "scite"):
                        self.assertIs(type(f[campo]), int, campo)
                        self.assertTrue(0 <= f[campo] < 10**7, campo)
                self.assertLessEqual(f["h"] or 0, f["documentos"])
                self.pasada(f["fecha"])
                self.assertLessEqual(set(f.get("fechas", {})), CAMPOS)
                for suya in f.get("fechas", {}).values():
                    self.assertLess(date.fromisoformat(suya), date.fromisoformat(f["fecha"]))
        self.assertIsNone(DATOS["indicadores"]["scite"]["h"])

    def test_totales(self):
        p = DATOS["produccion"]
        self.assertEqual(set(p), TOTALES | {"fecha"})
        self.pasada(p["fecha"])
        for clave in TOTALES:
            self.assertIs(type(p[clave]), int, clave)
            self.assertTrue(0 < p[clave] < 10**4, clave)
        self.assertEqual(p["proyectos"], p["proyectos_europeos"] + p["proyectos_nacionales"] + p["proyectos_andaluces"])
        for parte, todo in (("comunicaciones_internacionales", "comunicaciones"), ("proyectos_ip", "proyectos"),
                            ("contratos_ip", "contratos"), ("prestaciones_ip", "prestaciones")):
            self.assertLessEqual(p[parte], p[todo], parte)

    def test_registros(self):
        r = DATOS["registros"]
        self.assertEqual(set(r), {"orcid", "riual", "datacite", "citas", "webs"})
        for ficha in r.values():
            self.pasada(ficha["fecha"])
        for web in ("ase", "ciberactivismo", "ciudadania", "atlas"):
            self.pasada(r["webs"][web])
        self.assertEqual(r["riual"]["obras"], len(r["riual"]["copias"]))
        self.assertTrue(all(re.fullmatch(r"10835/\d+", x["handle"]) for x in r["riual"]["copias"]))
        self.assertEqual(r["datacite"]["conjuntos"], len(r["datacite"]["lista"]))
        for lista, campos in ((r["orcid"]["recientes"], OBRA), (r["datacite"]["textos"], OBRA), (r["datacite"]["lista"], CONJUNTO)):
            self.assertEqual(len({o["id"] for o in lista}), len(lista))
            for o in lista:
                with self.subTest(o["titulo"]):
                    self.assertEqual(set(o), campos)
                    self.pasada(o["alta"])
                    self.assertTrue(o["titulo"])
                    self.assertIn(a.FIRMA, o["autores"])
                    self.assertTrue(1990 < o["anio"] <= HOY.year + 1)
                    for doi in (o["doi"], o.get("doi_libro", "")):
                        self.assertRegex(doi, r"^(10\.\d{4,9}/\S+)?$")

    def test_no_mostrar(self):
        """Cada entrada quita algo. Una que ya no quita nada está mal escrita o sobra."""
        todas = copy.deepcopy(DATOS)
        todas["no_mostrar"] = []
        for entrada in DATOS["no_mostrar"]:
            uno = dict(todas, no_mostrar=[entrada])
            quitadas = len(m.trabajos(todas)) - len(m.trabajos(uno))
            pendientes = [t for t in DATOS["registros"]["orcid"]["pendientes"] if m.norma(t).startswith(m.norma(entrada))]
            self.assertLessEqual(quitadas, 2, f"«{entrada}» quita {quitadas} trabajos: es demasiado corta")
            if not quitadas and not pendientes:
                print(f"no_mostrar: «{entrada}» ya no quita nada")


class Renovar(unittest.TestCase):
    def setUp(self):
        self.d = copy.deepcopy(DATOS)
        self.d["indicadores"]["openalex"].update(documentos=174, citas=2250, h=20, otros=35, fecha="2026-12-24")
        self.d["indicadores"]["scite"].update(documentos=35, citas=848, otros=29, fecha="2026-12-12")
        self.d["indicadores"]["scite"].pop("fechas", None)
        self.antes = copy.deepcopy(self.d)

    def renovar(self, hoy="2026-12-25", aceptar=False, **lectores):
        return a.renovar(self.d, date.fromisoformat(hoy), lectores, aceptar)

    def test_lectura_normal(self):
        _, avisos, nuevos = self.renovar(openalex=lambda: {"documentos": 175, "citas": 2252, "h": 20, "otros": 35})
        f = self.d["indicadores"]["openalex"]
        self.assertEqual((f["documentos"], f["citas"], f["fecha"], avisos, nuevos), (175, 2252, "2026-12-25", [], []))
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
                _, avisos, _ = self.renovar(openalex=lambda: dict(malo))
                self.assertEqual(self.d, self.antes)
                self.assertEqual(len(avisos), 1)

    def test_cambio_brusco_aceptado_a_mano(self):
        _, avisos, _ = self.renovar(aceptar=True, openalex=lambda: {"documentos": 174, "citas": 1200, "h": 15, "otros": 20})
        self.assertEqual((self.d["indicadores"]["openalex"]["citas"], avisos), (1200, []))

    def test_listas_vacias_y_citas_que_se_hunden(self):
        previas = DATOS["registros"]["citas"]["por_doi"]
        self.assertTrue(a.cambios_raros({"recientes": [1]}, {"recientes": []}))
        self.assertTrue(a.cambios_raros({"por_doi": previas}, {"por_doi": {d: 0 for d in previas}}))
        self.assertFalse(a.cambios_raros({"por_doi": previas}, {"por_doi": dict(previas, **{"10.1/nuevo": 3})}))

    def test_fuente_caida(self):
        def cae():
            raise OSError("sin conexión")
        hecho, avisos, _ = self.renovar(openalex=cae)
        self.assertEqual((self.d, avisos, len(hecho)), (self.antes, [], 1))
        _, avisos, _ = self.renovar("2027-01-10", openalex=cae)
        self.assertEqual((self.d, len(avisos)), (self.antes, 1))

    def test_no_se_lee_antes_de_tiempo(self):
        self.d["indicadores"]["scite"]["fecha"] = "2026-12-20"
        self.antes = copy.deepcopy(self.d)
        def lee():
            raise AssertionError("no tocaba")
        self.assertIn("no toca", self.renovar(scite=lee)[0][0])
        self.assertEqual(self.d, self.antes)

    def test_trabajo_nuevo(self):
        """Lo nuevo se cuenta una vez, y conserva el día en que se vio."""
        self.d["registros"]["orcid"]["fecha"] = "2026-12-24"
        obra = dict(self.d["registros"]["orcid"]["recientes"][0], id="1", titulo="Uno")
        lee = lambda: dict(obras=208, revisiones=167, revistas=54, pendientes=[],
                           recientes=[dict(o) for o in DATOS["registros"]["orcid"]["recientes"]] + [dict(obra)])
        _, _, nuevos = self.renovar(orcid=lee)
        self.assertEqual([(o["titulo"], o["alta"]) for o in nuevos], [("Uno", "2026-12-25")])
        _, _, nuevos = self.renovar("2026-12-26", orcid=lee)
        self.assertEqual((nuevos, self.d["registros"]["orcid"]["recientes"][-1]["alta"]), ([], "2026-12-25"))

    def test_aviso_de_filas_a_mano(self):
        for f in self.d["indicadores"].values():
            f["fecha"] = "2026-12-25"
        mano = {"wos", "scopus", "researchgate"}
        sin_clave = {f: leer for f, leer in a.LECTORES.items() if f != "scholar"}
        for lectores, salen in ((sin_clave, mano | {"scholar"}), (dict(sin_clave, scholar=a.leer_scholar), mano)):
            with patch.object(a, "LECTORES", lectores):
                self.assertEqual(a.atrasadas(self.d, date(2027, 2, 8)), [])
                avisos = a.atrasadas(self.d, date(2027, 2, 9))
                self.assertEqual({x.split(":")[0] for x in avisos}, salen)


class Lectores(unittest.TestCase):
    """Lo que se hace con lo que responde cada fuente."""

    def con(self, respuestas):
        """Cambia la red por un diccionario: principio de la dirección, respuesta."""
        def pedir(url, cuerpo=None, json_=True):
            for principio, r in respuestas.items():
                if url.startswith(principio):
                    if isinstance(r, Exception):
                        raise r
                    return copy.deepcopy(r)
            raise AssertionError(url)
        return patch.object(a, "pedir", pedir)

    def scholar(self, n=197, nombre="Juan Sebastián Fernández-Prados", **cambios):
        """Lo que responde SerpApi a un perfil con «n» documentos, página a página."""
        tabla = {"citations": {"all": 3950, "since_2022": 2100}, "h_index": {"all": 26, "since_2022": 21},
                 "i10_index": {"all": 51, "since_2022": 40}}
        tabla.update(cambios)
        def pedir(url, cuerpo=None, json_=True):
            self.assertIn("&hl=en&", url)
            inicio = int(url.split("&start=")[1])
            pagina = {"search_metadata": {"status": "Success"}, "author": {"name": nombre},
                      "cited_by": {"table": [{c: v} for c, v in tabla.items()]}}
            quedan = min(100, n - inicio)
            return dict(pagina, articles=[{}] * quedan) if quedan > 0 else dict(pagina, error="no results")
        return patch.object(a, "pedir", pedir)

    def test_scholar(self):
        for n in (197, 200, 99):
            with self.scholar(n):
                self.assertEqual(a.leer_scholar(), {"documentos": n, "citas": 3950, "h": 26, "otros": 51, "via": "programa",
                                                    "desde": {"anio": 2022, "citas": 2100, "h": 21}})
        with self.scholar(n=0), self.assertRaises(ValueError):
            a.leer_scholar()
        with self.scholar(nombre="Manuel Fernández Prados"), self.assertRaises(ValueError):
            a.leer_scholar()
        with self.scholar(h_index={"all": 26, "since_2022": 27}), self.assertRaises(ValueError):
            a.leer_scholar()

    def test_scholar_que_falla_no_toca_la_fila(self):
        """Ni un error de SerpApi ni otros nombres de campos ni media lista cambian lo publicado."""
        otros_nombres = {"search_metadata": {"status": "Success"}, "author": {"name": "Juan Sebastián Fernández-Prados"},
                         "articles": [{}] * 9, "cited_by": {"table": [{"citas": {"all": 1}}, {"indice_h": {"all": 1}}]}}
        for malo in ({"error": "x"}, {"search_metadata": {"status": "Error"}}, {}, otros_nombres, HTTPError("", 401, "", {}, None)):
            d = copy.deepcopy(DATOS)
            with self.subTest(str(malo)[:40]), self.con({"https://serpapi.com/": malo}):
                a.renovar(d, date(2027, 6, 1), {"scholar": a.leer_scholar})
                self.assertEqual(d, DATOS)
        d = copy.deepcopy(DATOS)
        d["indicadores"]["scholar"].update(documentos=197, citas=3909, h=26, otros=50, fecha="2026-12-25")
        antes = copy.deepcopy(d)
        with self.scholar(n=100):
            _, avisos, _ = a.renovar(d, date(2027, 1, 1), {"scholar": a.leer_scholar})
        self.assertEqual((d, len(avisos)), (antes, 1))

    def test_la_clave_de_serpapi_no_sale_en_los_errores(self):
        """Los avisos son públicos. Una clave pegada con espacios o saltos no debe romper la dirección, que saldría en el error."""
        d = copy.deepcopy(DATOS)
        d["indicadores"]["scholar"]["fecha"] = "2026-01-01"
        for fallo in (HTTPError("https://serpapi.com/?api_key=SECRETA", 401, "Unauthorized", {}, None), None):
            with patch.dict("os.environ", SERPAPI_KEY=" SECRETA\nDOS "), patch.object(a.time, "sleep"), \
                 patch.object(a, "urlopen", side_effect=fallo or (lambda p, timeout: BytesIO(b'{"error": "SECRETA"}'))) as red:
                hecho, avisos, _ = a.renovar(d, date(2027, 1, 1), {"scholar": a.leer_scholar})
            self.assertEqual((len(avisos), "SECRETA" in "".join(hecho + avisos)), (1, False))
            self.assertRegex(red.call_args[0][0].full_url, r"^[!-~]+$")

    def test_nombres(self):
        for nombre, sale in (("Fernández-Prados, Juan Sebastián", a.FIRMA), ("Juan S. Fernández Prados", a.FIRMA),
                             ("FERNANDEZ-PRADOS, J.S.", a.FIRMA), ("González Martín, Beatriz", "González Martín, B."),
                             ("Lozano-Díaz, Antonia María", "Lozano-Díaz, A. M."), ("María Pérez Gil", "María Pérez Gil")):
            self.assertEqual(a.firma(nombre), sale)
        self.assertFalse(a.es_suyo("Fernández Prados, J.", estricto=True))
        self.assertFalse(a.es_suyo("Fernández Prados, Manuel"))

    def test_doi_repetidos_ajenos_y_mal_puestos(self):
        ident = lambda valor, relacion="self", tipo="doi": {
            "external-id-type": tipo, "external-id-value": valor, "external-id-relationship": relacion}
        obra = {"external-ids": {"external-id": [ident("https://doi.org/10.1/ABC"), ident("10.1/libro", "part-of"),
                                                 ident("https://doi.org/10.1/uri", tipo="uri"), ident("978-84", tipo="isbn")]}}
        self.assertEqual(a.dois_de(obra), ["10.1/ABC", "10.1/uri"])
        self.assertEqual(a.dois_de(obra, "part-of"), ["10.1/libro"])
        self.assertEqual(a.dois_de({"external-ids": None}), [])
        obras = {"group": [{"work-summary": [obra, obra]}]}
        with self.con({"https://pub.orcid.org": obras, "https://api.scite.ai": {"tallies": {
                "10.1/abc": {"total": 4, "supporting": 1}, "10.1/uri": {"total": 0, "supporting": 0}}}}):
            self.assertEqual(a.leer_scite(), {"documentos": 1, "citas": 4, "otros": 1})

    def ficha(self, propia=True, doi="10.1/x", autores=("Fernández-Prados, Juan Sebastián",)):
        ident = [{"external-id-type": "doi", "external-id-value": doi, "external-id-relationship": "self"}] if doi else []
        return {"put-code": 7, "type": "book-chapter", "title": {"title": {"value": "Un <i>título</i> &amp; más"}},
                "journal-title": None, "publication-date": {"year": {"value": "2026"}}, "external-ids": {"external-id": ident},
                "source": {"source-orcid": {"path": a.ORCID}} if propia else {"source-orcid": None},
                "contributors": {"contributor": [{"credit-name": {"value": n}} for n in autores]},
                "citation": {"citation-value": "@incollection{x, publisher={Dykinson}}"}}

    def test_obra_de_orcid(self):
        obra = a.obra_reciente(self.ficha())
        self.assertEqual((obra["titulo"], obra["editorial"], obra["autores"], obra["anio"], obra["doi"]),
                         ("Un título & más", "Dykinson", [a.FIRMA], 2026, "10.1/x"))
        self.assertIsNone(a.obra_reciente(self.ficha(autores=())), "sin autoría no se enseña")
        self.assertIsNone(a.obra_reciente(self.ficha(propia=False, doi="")), "llegada sola y sin DOI, no se enseña")
        self.assertEqual(a.obra_reciente(self.ficha(doi="10.21203/rs.1"))["tipo"], "preprint")

    def test_obra_que_llega_sola(self):
        """Se lee en Crossref, y si el titular no está entre los autores no se enseña."""
        crossref = {"message": {"title": ["Otro título"], "container-title": ["Revista"], "type": "journal-article",
                                "author": [{"family": "Fernández-Prados", "given": "Juan Sebastián"}, {"family": "Gil", "given": "Ana"}]}}
        with self.con({"https://api.crossref.org": crossref}):
            obra = a.obra_reciente(self.ficha(propia=False, autores=("Prados, J.",)))
            self.assertEqual((obra["titulo"], obra["en"], obra["autores"], obra["editorial"]),
                             ("Otro título", "Revista", [a.FIRMA, "Gil, A."], ""))
            crossref["message"]["author"].pop(0)
        with self.con({"https://api.crossref.org": crossref}):
            self.assertIsNone(a.obra_reciente(self.ficha(propia=False)))
        with self.con({"https://api.crossref.org": HTTPError("", 404, "", {}, None)}):
            self.assertIsNone(a.obra_reciente(self.ficha(propia=False)))

    def test_datacite(self):
        """Lo que ya se conocía se pide uno a uno si la búsqueda no lo trae, y sale solo si su DOI ya no existe."""
        ficha = lambda titulo, quien="Fernández-Prados, Juan Sebastián", tipo="Dataset": {
            "titles": [{"title": titulo}], "publicationYear": 2026, "creators": [{"name": quien}], "publisher": "Zenodo",
            "types": {"resourceTypeGeneral": tipo}, "dates": [], "registered": "2026-05-04T10:00:00Z"}
        ponencia = ficha("Ponencia", "Prados, Juan Sebastián Fernández", "Text")
        ponencia["creators"].append({"name": "Díaz, Antonia Lozano"})
        red = {"https://api.datacite.org/dois?query=": {"data": [
                   {"id": "10.5281/A", "attributes": ficha("Uno")}, {"id": "10.5281/b", "attributes": ficha("Ajeno", "Fernández Prados, Ana")},
                   {"id": "10.13140/rg.1", "attributes": ponencia}]},
               "https://api.datacite.org/dois/10.5281/c": {"data": {"attributes": ficha("Conocido")}},
               "https://api.datacite.org/dois/10.5281/d": HTTPError("", 404, "", {}, None)}
        registros = {"orcid": {"recientes": [{"autores": ["Lozano-Díaz, A.", a.FIRMA]}]},
                     "datacite": {"lista": [{"doi": "10.5281/c"}], "textos": [{"doi": "10.5281/d"}]}}
        with self.con(red):
            r = a.leer_datacite(date(2027, 5, 4), registros)
            un_dia_despues = a.leer_datacite(date(2027, 5, 5), registros)
        self.assertEqual(sorted(x["doi"] for x in r["lista"]), ["10.5281/a", "10.5281/c"])
        self.assertEqual((r["conjuntos"], r["lista"][0]["fecha"]), (2, "2026-05-04"))
        self.assertEqual([(t["doi"], t["autores"]) for t in r["textos"]], [("10.13140/rg.1", [a.FIRMA, "Lozano-Díaz, A."])])
        self.assertEqual(un_dia_despues["textos"], [], "las presentaciones salen al año")

    def test_reconocer(self):
        firmas = {"López Rodríguez, M. D.", "López-Rodríguez, M. D.", "Lozano-Díaz, A.", "Lozano Díaz, A.", "Bellido Cáceres, J. M.", "Torres-Haro, M. J."}
        for nombre, sale in (("María D. López-Rodríguez", "López-Rodríguez, M. D."), ("Díaz, Antonia Lozano", "Lozano Díaz, A."),
                             ("Cáceres, Juan Manuel Bellido", "Bellido Cáceres, J. M."), ("Prados, Juan Sebastián Fernández", a.FIRMA),
                             ("María Torres Haro", "María Torres Haro"), ("Rodríguez, Jesús Muyor", "Jesús Muyor Rodríguez")):
            self.assertEqual(a.reconocer(nombre, firmas), sale)


class Montar(unittest.TestCase):
    def test_canal(self):
        entradas = xml.dom.minidom.parseString(m.canal(DATOS)).getElementsByTagName("item")
        self.assertEqual(len(entradas), min(40, len(m.trabajos(DATOS)) + DATOS["registros"]["datacite"]["conjuntos"]))
        for e in entradas:
            self.assertTrue(e.getElementsByTagName("link")[0].firstChild.data.startswith("https://"))

    def test_lo_de_fuera_no_trae_etiquetas(self):
        """Un título o un DOI con código dentro se escribe como texto."""
        d = copy.deepcopy(DATOS)
        malo = '<img src=x onerror=alert(1)>"\'&'
        d["registros"]["orcid"]["recientes"] = [dict(DATOS["registros"]["orcid"]["recientes"][0], titulo=malo, en=malo, editorial=malo,
                                                     autores=[malo, a.FIRMA], doi='10.1/"><script>x</script>', doi_libro="")]
        d["registros"]["datacite"]["lista"] = [dict(DATOS["registros"]["datacite"]["lista"][0], titulo=malo, version=malo, editorial=malo)]
        for trozo in (*m.recientes(d, [], set()), *m.conjuntos(d)):
            etiquetas = {n.tag for n in m.Arbol(trozo).raiz.todos()}
            self.assertLessEqual(etiquetas, {"p", "span", "i", "a"})
        xml.dom.minidom.parseString(m.canal(d))

    def test_no_repite_ni_ensena_lo_que_no_debe(self):
        obras = m.trabajos(DATOS)
        uno = next(o for o in obras if o["doi"] and len(m.norma(o["titulo"])) > 40)
        todas = len(m.recientes(DATOS, [], set()))
        self.assertEqual(todas, len(obras))
        self.assertLess(len(m.recientes(DATOS, [uno["titulo"].upper()], set())), todas)
        self.assertLess(len(m.recientes(DATOS, [], {uno["doi"].lower()})), todas)
        self.assertNotIn(uno, m.trabajos(dict(DATOS, no_mostrar=[uno["titulo"][:45]])))

    def test_textos(self):
        self.assertEqual((m.citas(0), m.citas(1), m.citas(1234)),
                         (("", ""), ("1 cita", "1 citation"), ("1.234 citas", "1,234 citations")))
        self.assertEqual(m.dia("2026-09-05"), ("05/09/2026", "5 Sep 2026"))
        self.assertTrue(m.mismo_titulo("La IA, ¿una amiga? Usos y abusos en la universidad española", "La IA ¿una amiga? Usos y abusos en la Universidad española."))
        self.assertFalse(m.mismo_titulo("Almería", "Almería por secciones"))
        self.assertEqual((m.lengua_de("La vida en la ciudad"), m.lengua_de("The city and the people"), m.lengua_de("Almería")), ("es-ES", "en-GB", ""))


class Comparar(unittest.TestCase):
    def test_estados(self):
        self.assertEqual(c.estado("nueva", None, {"vieja"}), "falta subirlo")
        self.assertEqual(c.estado("nueva", "nueva", {"vieja", "nueva"}), "al día")
        self.assertEqual(c.estado("nueva", "vieja", {"vieja", "nueva"}), "falta subirlo")
        self.assertEqual(c.estado("nueva", "otra", {"vieja", "nueva"}), "cambiado allí")
        self.assertEqual(c.huella("a.html", b"uno\ndos\n"), c.huella("a.html", b"\xef\xbb\xbfuno\r\ndos"))
        self.assertNotEqual(c.huella("a.png", b"uno\r\n"), c.huella("a.png", b"uno\n"))

    @unittest.skipUnless((AQUI / ".git").exists(), "sin el historial de git")
    def test_versiones_anteriores(self):
        guardada = subprocess.run(["git", "show", "HEAD:web/index.html"], cwd=AQUI, capture_output=True, check=True).stdout
        self.assertIn(c.huella("index.html", guardada), c.anteriores("index.html"))

    def test_aviso_a_buscadores(self):
        """Uno por cada versión publicada, y solo si la clave está en el servidor."""
        self.assertEqual((AQUI / "web" / f"{c.CLAVE}.txt").read_text().strip(), c.CLAVE)
        enviados = []

        class Respuesta(BytesIO):
            status = 202

        def enviar(peticion, timeout):
            enviados.append(json.loads(peticion.data))
            return Respuesta()

        memoria = {}
        c.avisar_buscadores([("index.html", "", "h1"), (c.CLAVE + ".txt", "", None)], memoria, enviar)
        self.assertEqual((enviados, memoria), ([], {}))
        filas = [("index.html", "", "h1"), (c.CLAVE + ".txt", "", "k")]
        for _ in range(2):
            c.avisar_buscadores(filas, memoria, enviar)
        self.assertEqual((len(enviados), memoria), (1, {"buscadores": "h1"}))
        self.assertTrue(all(u.startswith(c.DIRECCION) for u in enviados[0]["urlList"]))

        def cae(peticion, timeout):
            raise HTTPError("", 403, "", {}, None)
        c.avisar_buscadores([("index.html", "", "h2"), filas[1]], memoria, cae)
        self.assertEqual(memoria, {"buscadores": "h1"}, "si no lo aceptan, se repite otro día")


class Vigilar(unittest.TestCase):
    def test_enlaces(self):
        """Un 403 no es un enlace roto, y un DOI se mira en su registro."""
        casos = {"https://a.es/": (HTTPError("", 404, "", {}, None), "roto"), "https://b.es/": (HTTPError("", 403, "", {}, None), "sin comprobar"),
                 "https://c.es/": (TimeoutError(), "sin comprobar"), "https://d.es/": (b"", "bien"),
                 "https://doi.org/10.1/si": (b'{"responseCode": 1}', "bien"), "https://hdl.handle.net/10835/1": (b'{"responseCode": 1}', "bien"),
                 "https://doi.org/10.1/no": (HTTPError("", 404, "", {}, None), "roto")}
        vistos = []

        def abrir(peticion, timeout):
            vistos.append(peticion.full_url)
            url = next(u for u in casos if peticion.full_url in (u, "https://doi.org/api/handles/" + u.split("/", 3)[3]))
            if isinstance(casos[url][0], Exception):
                raise casos[url][0]
            return BytesIO(casos[url][0])

        with patch.object(v, "urlopen", abrir), patch.object(v.time, "sleep"):
            for url, (_, sale) in casos.items():
                with self.subTest(url):
                    self.assertEqual(v.comprobar(url), sale)
        self.assertIn("https://doi.org/api/handles/10.1/si", vistos)

    def test_proyectos(self):
        """Lo que no coincide con ORCID, lo que falta en la página y lo que está a punto de terminar."""
        pagina = m.Arbol(
            '<section id="proyectos"><ul>'
            '<li><b>Uno. Algo <span data-ini="2026-01-01" data-fin="2028-12-31">En curso</span></b> REF-000001</li>'
            '<li><b>Dos. Algo <span data-ini="2026-01-01" data-fin="2027-01-20">En curso</span></b> REF-000002</li>'
            '<li><b>Tres. Algo <span data-ini="2026-01-01" data-fin="2028-12-31">En curso</span></b> REF-000003</li>'
            '</ul></section>').raiz
        ficha = lambda titulo, codigo, fin: {"funding-summary": [{
            "title": {"title": {"value": titulo}}, "external-ids": {"external-id": [{"external-id-value": codigo}]},
            "start-date": {"year": {"value": "2026"}, "month": {"value": "01"}},
            "end-date": {"year": {"value": fin[:4]}, "month": {"value": fin[5:]}}}]}
        fichas = [ficha("Uno", "REF-000001", "2028-12"), ficha("Dos", "REF-000002", "2027-02"), ficha("Cuatro", "REF-000004", "2029-01"),
                  ficha("Viejo", "REF-000005", "2020-01")]
        hallado = v.con_orcid(pagina, [], fichas, date(2027, 1, 5))
        self.assertEqual([h.split("»")[0].split("«")[1] for h in hallado], ["Dos. Algo".split(".")[0], "Dos", "Tres", "Cuatro"])

    def test_trabajos_que_faltan_en_orcid(self):
        """Uno que está con otro DOI o en la página no se cuenta: solo el que no aparece por ningún lado."""
        obras = [{"work-summary": [{"title": {"title": {"value": "Un trabajo con el título bastante largo para comparar"}}, "external-ids": {
            "external-id": [{"external-id-type": "doi", "external-id-value": "10.1/a", "external-id-relationship": "self"}]}}]}]
        pagina = m.Arbol('<p><a href="https://doi.org/10.1/B">b</a></p>').raiz
        trabajo = lambda titulo, doi: {"title": titulo, "doi": doi and "https://doi.org/" + doi}
        hallado = v.sin_apuntar(pagina, obras, [
            trabajo("Otro título", "10.1/A"), trabajo("Otro más", "10.1/b"), trabajo(None, "10.1/d"),
            trabajo("Un trabajo con el título bastante largo para comparar / Autor", "10.5281/copia"), trabajo("Nuevo", "10.1/c"), trabajo("Sin DOI", None)])
        self.assertEqual([h.split("«")[1].split("»")[0] for h in hallado], ["Nuevo", "Sin DOI"])

    def test_scholarly_y_caducidades(self):
        celda = lambda valor, rotulo: f'<div class="metric-cell">\n <div class="metric-val">{valor}</div>\n <div class="metric-label">{rotulo}</div>'
        html = "2026 Official Edition" + celda("1,076", "Total citations") + celda("132", "Total publications") + celda("16", "H-index")
        self.assertEqual(v.leer_scholarly(html), "Scholarly Index, edición 2026: 132 obras, 1,076 citas e índice h 16")
        vence = date.fromisoformat(v.CADUCA[0][0])
        self.assertEqual([len(v.caducidades(vence - timedelta(days=n))) for n in (15, 14, 0, -1)], [0, 1, 1, 0])

    def test_osf(self):
        with patch.object(v, "pedir", lambda url: {"data": [{}, {}] if "/nodes/" in url else []}), redirect_stdout(StringIO()):
            self.assertEqual(v.osf(), ["OSF tiene ya 2 proyectos a la vista: quizá convenga decirlo en la página"])

    def test_una_fuente_caida_no_impide_las_demas(self):
        def cae(*_, **__):
            raise OSError("sin conexión")
        with patch.object(v, "pedir", cae), patch.object(v, "urlopen", cae), patch.object(v.time, "sleep"), redirect_stdout(StringIO()):
            hallado, fallos = v.revisar(m.Arbol('<a href="https://a.es/">a</a>').raiz, DATOS, HOY)
        self.assertEqual(sorted(f.split(":")[0] for f in fallos), ["ORCID", "OSF", "OpenAlex", "Scholarly Index"])


if __name__ == "__main__":
    unittest.main()
