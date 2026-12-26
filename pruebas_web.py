#!/usr/bin/env python3
"""Comprueba, sin conexión, la página de web/: lo que se rompe solo o se pierde al editar a mano."""
import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

import ingles

AQUI = Path(__file__).resolve().parent
WEB = AQUI / "web"
DATOS = json.loads((AQUI / "datos.json").read_text(encoding="utf-8"))
BLOQUE = (AQUI / "bloque.html").read_text(encoding="utf-8")
PAGINAS = {n: (WEB / n).read_text(encoding="utf-8") for n in ("index.html", "index-en.html")}
MESES = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()

# Datos contrastados que ya se perdieron una vez, o que se copian mal. Si uno cambia de verdad, cámbialo aquí también.
TIENEN_QUE_ESTAR = [
    "La sociedad civil y el cambio cultural: la cultura política del voluntariado social",
    "Grupo Indalo de Sociología Aplicada", "WG10 Digital Sociology",
    "Centro de Estudio de las Migraciones y las Relaciones Interculturales (CEMyRI)",
    "(pp. 717-731)", "2026UI032 · enero de 2027 a abril de 2028",
    "Editor-in-Chief (director) entre 2012 y 2014", "Web Editor (1999-2004) y Deputy Editor (subdirector, 2004-2011)",
    "Associate Editor de <i>Frontiers in Human Dynamics</i> desde 2024",
    "Presidente de la Asociación Andaluza de Sociología (2022-2026)",
    "Fernández-Prados, J. S.", "0000-0002-7419-3998",
]
NO_PUEDEN_VOLVER = [
    "Sociedad civil y cambio social", "Indaliano", "TG10", "718-731", "Centro de Estudios sobre Migraciones",
    "fonts.googleapis.com", "/s2/favicons", "\u2014",
]
SERVICIOS = {"jsprados.github.io", "gc.zgo.at", "w3.ual.es"}      # los únicos a los que llama la página, con GoatCounter


class Nodo:
    def __init__(self, tag, attrs, padre):
        self.tag, self.attrs, self.padre, self.hijos = tag, attrs, padre, []

    def todos(self):
        for hijo in self.hijos:
            if isinstance(hijo, Nodo):
                yield hijo
                yield from hijo.todos()

    def texto(self):
        return "".join(h if isinstance(h, str) else h.texto() for h in self.hijos)

    def lengua(self):
        return self.attrs.get("lang") or (self.padre.lengua() if self.padre else "")


class Arbol(HTMLParser):
    def __init__(self, pagina):
        super().__init__()
        self.raiz = self.actual = Nodo("", {}, None)
        self.feed(pagina)

    def handle_starttag(self, tag, attrs):
        nodo = Nodo(tag, dict(attrs), self.actual)
        self.actual.hijos.append(nodo)
        if tag not in ingles.VACIAS:
            self.actual = nodo

    def handle_startendtag(self, tag, attrs):
        self.actual.hijos.append(Nodo(tag, dict(attrs), self.actual))

    def handle_endtag(self, tag):
        nodo = self.actual
        while nodo.padre and nodo.tag != tag:
            nodo = nodo.padre
        assert nodo.padre, f"</{tag}> sin abrir en la línea {self.getpos()[0]}"
        assert nodo is self.actual, f"<{self.actual.tag}> sin cerrar antes de la línea {self.getpos()[0]}"
        self.actual = nodo.padre

    def handle_data(self, texto):
        self.actual.hijos.append(texto)


ARBOLES = {n: list(Arbol(p).raiz.todos()) for n, p in PAGINAS.items()}


def con(nodos, atributo):
    return [n for n in nodos if atributo in n.attrs]


class Pagina(unittest.TestCase):
    def cada(self):
        return [(PAGINAS[nombre], ARBOLES[nombre]) for nombre in PAGINAS]

    def test_inglesa_al_dia(self):
        self.assertEqual(ingles.traducir(PAGINAS["index.html"]), PAGINAS["index-en.html"], "ejecuta: python3 ingles.py")
        self.assertFalse([n for n in ARBOLES["index-en.html"] if n.attrs.get("lang") == "es"])

    def test_bloque_integrado(self):
        for pagina, _ in self.cada():
            self.assertEqual(pagina.count(BLOQUE + "</body>"), 1, "bloque.html y la página no coinciden")

    def test_textos(self):
        for texto in TIENEN_QUE_ESTAR:
            self.assertIn(texto, PAGINAS["index.html"])
        for pagina, _ in self.cada():
            for texto in NO_PUEDEN_VOLVER:
                self.assertNotIn(texto, pagina)

    def test_las_dos_lenguas(self):
        """Cada texto en español tiene al lado su versión inglesa."""
        for nodo in ARBOLES["index.html"]:
            lengua = nodo.attrs.get("lang")
            if lengua in ("es", "en") and nodo.tag != "html" and not any(h.attrs.get("id") == "avisoEn" for h in nodo.todos()):
                hermanos = [h.attrs.get("lang") for h in nodo.padre.hijos if isinstance(h, Nodo)]
                self.assertIn("en" if lengua == "es" else "es", hermanos, nodo.texto()[:80])

    def test_cifras(self):
        """Lo escrito en la página coincide con datos.json mientras tengan la misma fecha."""
        for _, nodos in self.cada():
            fecha = next(n for n in nodos if n.attrs.get("id") == "indicadores").attrs["data-produccion"]
            fuentes = dict(DATOS["indicadores"], produccion=DATOS["produccion"])
            self.assertGreaterEqual(len(con(nodos, "data-cifra")), 20)
            for nodo in con(nodos, "data-cifra"):
                grupo, *ruta = nodo.attrs["data-cifra"].split(".")
                valor = fuentes[grupo]
                for clave in ruta:
                    valor = valor[clave]
                self.assertRegex(nodo.texto(), r"^\d+$|^\d{1,3}([.,]\d{3})+$")
                if grupo == "produccion" and DATOS["produccion"]["fecha"] == fecha:
                    self.assertEqual(int(re.sub(r"\D", "", nodo.texto())), valor, nodo.attrs["data-cifra"])

    def test_fechas(self):
        for _, nodos in self.cada():
            tiempos = [n for n in nodos if n.tag == "time"]
            self.assertEqual(len(tiempos), 6)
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
            fichas = [n for n in nodos if n.attrs.get("class") == "pub"]
            anios = [int(next(x for x in f.todos() if x.attrs.get("class") == "y").texto()) for f in fichas]
            self.assertEqual(anios, sorted(anios, reverse=True))
            cerradas = [f for f in fichas if not any("oa" in x.attrs.get("class", "").split() for x in f.todos())]
            self.assertLessEqual(len(cerradas), 1, "solo RAEM (2005) sigue sin copia en abierto")
            for ficha in fichas:
                self.assertIn("Fernández-Prados, J. S.", ficha.texto())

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
            self.assertNotRegex(guiones, r"innerHTML|insertAdjacentHTML|document\.write|\beval\(|document\.cookie|localStorage")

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
            self.assertEqual(ficha["mainEntity"]["@id"], "https://w3.ual.es/~jsprados/#persona")
            self.assertIn("https://orcid.org/0000-0002-7419-3998", ficha["mainEntity"]["sameAs"])
            enlaces = {(n.attrs["rel"], n.attrs.get("hreflang")): n.attrs["href"] for n in ARBOLES[nombre] if n.tag == "link"}
            self.assertEqual(enlaces["canonical", None], propia)
            self.assertEqual(enlaces["alternate", "es"], "https://w3.ual.es/~jsprados/")
            self.assertEqual(enlaces["alternate", "en"], "https://w3.ual.es/~jsprados/index-en.html")


if __name__ == "__main__":
    unittest.main()
