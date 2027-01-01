#!/usr/bin/env python3
"""Comprueba, sin conexión, la página: lo que se rompe solo o se pierde al editar a mano.

Uso:  python3 pruebas_web.py                      la de web/
      CARPETA=_site/vista python3 pruebas_web.py  la que se va a publicar, ya con los datos de hoy
"""
import json
import os
import re
import unittest
from pathlib import Path

import ingles
from montar import MESES, Arbol, Nodo, montar

AQUI = Path(__file__).resolve().parent
WEB = AQUI / os.environ.get("CARPETA", "web")
DATOS = json.loads((AQUI / "datos.json").read_text(encoding="utf-8"))
PAGINAS = {n: (WEB / n).read_text(encoding="utf-8") for n in ("index.html", "index-en.html")}

# Datos contrastados que ya se perdieron una vez, o que se copian mal. Si uno cambia de verdad, cámbialo aquí también.
TIENEN_QUE_ESTAR = [
    "La sociedad civil y el cambio cultural: la cultura política del voluntariado social",
    "Grupo Indalo de Sociología Aplicada", "WG10 Digital Sociology",
    "Centro de Estudio de las Migraciones y las Relaciones Interculturales (CEMyRI)",
    "(pp. 717-731)", "2026UI032 · enero de 2027 a abril de 2028",
    "Editor-in-Chief (director) entre 2012 y 2014", "Web Editor (1999-2004) y Deputy Editor (subdirector, 2004-2011)",
    "Associate Editor de <i>Frontiers in Human Dynamics</i> desde 2024",
    "Presidente de la Asociación Andaluza de Sociología (2022-2026)",
    "Fernández-Prados, J. S.", "0000-0002-7419-3998", "https://osf.io/v3rhn/", "https://www.iralis.org/#autor/22674", "https://scholarlyindex.com/scholar/SI-8b6b501c6109a0b6",
]
NO_PUEDEN_VOLVER = [
    "Sociedad civil y cambio social", "Indaliano", "TG10", "718-731", "Centro de Estudios sobre Migraciones",
    "fonts.googleapis.com", "/s2/favicons",
]
SERVICIOS = {"jsprados.github.io", "github.com", "gc.zgo.at", "w3.ual.es"}      # los que nombra la página, además de GoatCounter
ARBOLES = {n: list(Arbol(p).raiz.todos()) for n, p in PAGINAS.items()}


def con(nodos, atributo):
    return [n for n in nodos if atributo in n.attrs]


def en_lista(nodo):
    """Si está en una lista que escribe el programa con datos de fuera."""
    while nodo:
        if "data-lista" in nodo.attrs:
            return True
        nodo = nodo.padre
    return False


class Pagina(unittest.TestCase):
    def cada(self):
        return [(PAGINAS[nombre], ARBOLES[nombre]) for nombre in PAGINAS]

    def test_inglesa_al_dia(self):
        self.assertEqual(ingles.traducir(PAGINAS["index.html"]), PAGINAS["index-en.html"], "ejecuta: python3 montar.py")
        self.assertFalse([n for n in ARBOLES["index-en.html"] if n.attrs.get("lang") == "es"])

    def test_montar(self):
        """Montar otra vez lo montado no cambia nada, y la que se publica lleva los datos de datos.json."""
        montada = montar(PAGINAS["index.html"], DATOS)
        self.assertEqual(montar(montada, DATOS), montada)
        if "CARPETA" in os.environ:
            self.assertEqual(montada, PAGINAS["index.html"])

    def test_textos(self):
        for texto in TIENEN_QUE_ESTAR:
            self.assertIn(texto, PAGINAS["index.html"])
        for pagina, nodos in self.cada():
            for texto in NO_PUEDEN_VOLVER:
                self.assertNotIn(texto, pagina)
            for nodo in nodos:      # un título de fuera sí puede llevar una raya
                if any(isinstance(h, str) and "\u2014" in h for h in nodo.hijos):
                    self.assertTrue(en_lista(nodo), nodo.texto()[:80])

    def test_las_dos_lenguas(self):
        """Cada texto en español tiene al lado su versión inglesa."""
        for nodo in ARBOLES["index.html"]:
            lengua = nodo.attrs.get("lang")
            if lengua in ("es", "en") and nodo.tag != "html" and not any(h.attrs.get("id") == "avisoEn" for h in nodo.todos()):
                hermanos = [h.attrs.get("lang") for h in nodo.padre.hijos if isinstance(h, Nodo)]
                self.assertIn("en" if lengua == "es" else "es", hermanos, nodo.texto()[:80])

    def test_marcas(self):
        """Lo que se escribe desde datos.json está en su sitio y tiene la forma debida."""
        for _, nodos in self.cada():
            cifras = con(nodos, "data-cifra")
            self.assertGreaterEqual(len(cifras), 20)
            for nodo in cifras:
                self.assertRegex(nodo.texto(), r"^\d+$|^\d{1,3}([.,]\d{3})+$")
            for nodo in con(nodos, "data-citas"):
                self.assertRegex(nodo.texto(), r"^(\d[\d.]* citas?)?(\d[\d,]* citations?)?$")
            dias = con(nodos, "data-dia")
            self.assertLessEqual({"ultima", "webs.ase", "webs.ciberactivismo", "webs.ciudadania", "webs.atlas"},
                                 {n.attrs["data-dia"] for n in dias})
            for nodo in dias:
                self.assertRegex(nodo.texto(), r"^\d\d/\d\d/20\d\d$|^\d\d? [A-Z][a-z]{2} 20\d\d$")
            listas = {n.attrs["data-lista"]: n for n in con(nodos, "data-lista")}
            self.assertEqual(set(listas), {"indicadores", "recientes", "conjuntos"})
            self.assertEqual(len(listas["indicadores"].dentro(tag="tr")), len(DATOS["indicadores"]))
            self.assertGreaterEqual(len(listas["conjuntos"].dentro(tag="p")), 5)      # «recientes» puede quedarse corta en enero

    def test_fechas(self):
        for _, nodos in self.cada():
            tiempos = [n for n in nodos if n.tag == "time"]
            self.assertEqual(len(tiempos), len(DATOS["indicadores"]))
            for nodo in tiempos:
                a, m, d = nodo.attrs["datetime"].split("-")
                for h in nodo.hijos:
                    self.assertEqual(h.texto(), f"{d}/{m}/{a}" if h.attrs["lang"] == "es" else f"{int(d)} {MESES[int(m) - 1]} {a}")
            for nodo in con(nodos, "data-fin"):
                self.assertLess(nodo.attrs.get("data-ini", ""), nodo.attrs["data-fin"])

    def test_enlaces(self):
        for _, nodos in self.cada():
            ids = [n.attrs["id"] for n in con(nodos, "id")]
            self.assertEqual(len(ids), len(set(ids)), "identificadores repetidos")
            for nodo in nodos:
                for atributo in ("href", "src"):
                    destino = nodo.attrs.get(atributo, "https:")
                    if destino.startswith("#"):
                        self.assertIn(destino[1:], ids)
                    elif destino != "./" and not re.match(r"https:|mailto:|tel:|data:", destino):
                        self.assertTrue((WEB / destino).is_file(), destino)
                if nodo.tag == "a" and nodo.texto().startswith(("doi.org/", "hdl.handle.net/")):
                    self.assertEqual(nodo.attrs["href"], "https://" + nodo.texto())

    def test_publicaciones(self):
        for _, nodos in self.cada():
            fichas = [n for n in nodos if "pub" in n.clases()]
            anios = [int(f.dentro("y")[0].hijos[0]) for f in fichas]
            self.assertEqual(anios, sorted(anios, reverse=True))
            self.assertLessEqual(len([f for f in fichas if not f.dentro("oa")]), 1, "solo RAEM (2005) sigue sin copia en abierto")
            for ficha in fichas:
                self.assertIn("Fernández-Prados, J. S.", ficha.texto())
                for marca in ficha.dentro("y")[0].dentro(tag="small"):     # un capítulo con el DOI del libro no la lleva
                    self.assertIn("https://doi.org/" + marca.attrs["data-citas"].lower(),
                                  [n.attrs["href"].lower() for n in ficha.dentro(tag="a")])

    def test_puesta_al_dia(self):
        """La copia de la UAL acepta todo lo que usa la página, y nada que pueda ejecutar algo o llevar a otro sitio."""
        lista = lambda nombre: re.compile(re.search(rf"var {nombre} = /(.+)/;", PAGINAS["index.html"]).group(1).replace(r"\/", "/"))
        etiquetas, atributos, direcciones = lista("ETIQUETAS"), lista("ATRIBUTOS"), lista("DIRECCIONES")
        for mala in ("script", "style", "iframe", "object", "embed", "form", "input", "link", "meta", "base", "foreignObject", "animate", "set"):
            self.assertIsNone(etiquetas.search(mala), mala)
        for malo in ("onclick", "onerror", "style", "srcdoc", "srcset", "action", "formaction", "xlink:href", "target", "ping"):
            self.assertIsNone(atributos.search(malo), malo)
        for mala in ("javascript:alert(1)", " javascript:alert(1)", "JAVASCRIPT:x", "data:text/html,x", "http://a.es/", "//a.es/", "vbscript:x"):
            self.assertIsNone(direcciones.search(mala), mala)
        trozos = [n for n in ARBOLES["index.html"] if "data-trozo" in n.attrs or n.tag == "section" and n.padre.attrs.get("id") == "main"]
        self.assertGreaterEqual(len(trozos), 12)
        for nodo in (x for t in trozos for x in (t, *t.todos())):
            if nodo.tag == "canvas":        # el sociograma no se cambia: lo dibuja el programa de la página
                continue
            self.assertIsNotNone(etiquetas.search(nodo.tag), f"<{nodo.tag}> no llegaría a la página de la UAL")
            for atributo in (x.replace("viewbox", "viewBox") for x in nodo.attrs):     # Python los lee en minúsculas; el navegador, no
                self.assertIsNotNone(atributos.search(atributo), f"{atributo} no llegaría a la página de la UAL")
            if "href" in nodo.attrs:
                self.assertIsNotNone(direcciones.search(nodo.attrs["href"]), nodo.attrs["href"])

    def test_terceros(self):
        """La página no pide nada a nadie más: ni tipografías, ni logotipos, ni cookies."""
        for pagina, nodos in self.cada():
            for nodo in nodos:
                if nodo.tag in ("script", "img", "iframe", "source", "video", "audio"):
                    self.assertNotRegex(nodo.attrs.get("src", ""), r"^(https?:)?//")
                if nodo.tag == "link" and nodo.attrs["rel"] not in ("canonical", "alternate"):
                    self.assertNotRegex(nodo.attrs["href"], r"^(https?:)?//")
            guiones = " ".join(n.texto() for n in nodos if n.tag == "script" and "type" not in n.attrs)
            self.assertLessEqual(set(re.findall(r"https?://([\w.-]+)", guiones)), SERVICIOS)
            self.assertNotRegex(pagina, r"url\(\s*[\"']?(https?:)?//|@import")
            self.assertNotRegex(guiones, r"(inner|outer)HTML\s*\+?=[^=]|insertAdjacentHTML|document\.write|\beval\(|document\.cookie|sessionStorage")
            # lo único que se guarda en el navegador de quien lee es el fondo que elija
            self.assertEqual(set(re.findall(r"localStorage\b[^;]*?\((\w+|\"[^\"]*\")", guiones)), {"K"})
            self.assertEqual(guiones.count('K = "fondo"'), 1)

    def test_datos_personales(self):
        for pagina, _ in self.cada():
            self.assertNotRegex(pagina, r"\b\d{8}[- ]?[A-Za-z]\b", "parece un DNI")
            self.assertNotRegex(pagina, r"(?<!\d)(\+34[ .-]?)?[67]\d{2}[ .-]\d{3}[ .-]\d{3}(?!\d)", "parece un móvil")
            self.assertNotRegex(pagina, r"(?i)nacid[oa] (en|el)|fecha de nacimiento|birthDate|born (in|on)")

    def test_datos_estructurados(self):
        for nombre, propia, lengua in (("index.html", "https://w3.ual.es/~jsprados/", "es"),
                                       ("index-en.html", "https://w3.ual.es/~jsprados/index-en.html", "en")):
            ficha = json.loads(next(n for n in ARBOLES[nombre] if n.attrs.get("type") == "application/ld+json").texto())
            self.assertEqual((ficha["url"], ficha["inLanguage"]), (propia, lengua))
            self.assertRegex(ficha["dateModified"], r"^20\d\d-\d\d-\d\d$")
            self.assertEqual(ficha["mainEntity"]["@id"], "https://w3.ual.es/~jsprados/#persona")
            self.assertIn("https://orcid.org/0000-0002-7419-3998", ficha["mainEntity"]["sameAs"])
            enlaces = {(n.attrs["rel"], n.attrs.get("hreflang")): n.attrs["href"] for n in ARBOLES[nombre] if n.tag == "link"}
            self.assertEqual(enlaces["canonical", None], propia)
            self.assertEqual(enlaces["alternate", "es"], "https://w3.ual.es/~jsprados/")
            self.assertEqual(enlaces["alternate", "en"], "https://w3.ual.es/~jsprados/index-en.html")


if __name__ == "__main__":
    unittest.main()
