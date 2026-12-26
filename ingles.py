#!/usr/bin/env python3
"""Genera web/index-en.html a partir de web/index.html, que lleva los textos en las dos lenguas.

Uso:  python3 ingles.py

Quita lo que está en español (lang="es"), pone en inglés los atributos marcados con data-en
y cambia la dirección propia de la página. La versión inglesa no se edita a mano.
"""
import sys
from html import escape
from html.parser import HTMLParser
from pathlib import Path

WEB = Path(__file__).resolve().parent / "web"
VACIAS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
ATRIBUTO = {"meta": "content", "link": "href", "img": "alt"}    # el que traduce data-en; en los demás, aria-label
DATOS = [   # los datos estructurados no son HTML: se cambian tal cual
    ('"url": "https://w3.ual.es/~jsprados/",\n  "inLanguage": "es"', '"url": "https://w3.ual.es/~jsprados/index-en.html",\n  "inLanguage": "en"'),
    ('"jobTitle": "Catedrático de Sociología"', '"jobTitle": "Full Professor of Sociology"'),
    ('["Sociología digital", "Inteligencia artificial y sociedad", "Ciudadanía digital", "Metodología de encuestas", "Migraciones"]',
     '["Digital sociology", "Artificial intelligence and society", "Digital citizenship", "Survey methodology", "Migration"]'),
]


class Lector(HTMLParser):
    """Apunta qué tramos del fichero hay que cambiar, con su posición exacta."""

    def __init__(self, texto):
        super().__init__(convert_charrefs=False)
        self.texto, self.lineas = texto, [0]
        for linea in texto.splitlines(keepends=True):
            self.lineas.append(self.lineas[-1] + len(linea))
        self.pila, self.cambios, self.titulo = [], [], None
        self.feed(texto)
        self.close()

    def aqui(self):
        linea, columna = self.getpos()
        return self.lineas[linea - 1] + columna

    def handle_startendtag(self, tag, attrs):
        self.etiqueta(tag, dict(attrs))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.etiqueta(tag, attrs)
        if tag not in VACIAS:
            fuera = tag != "html" and attrs.get("lang") == "es" and not any(f for _, _, f in self.pila)
            self.pila.append((tag, self.aqui(), fuera))

    def etiqueta(self, tag, attrs):
        entera, a = self.get_starttag_text(), self.aqui()
        if tag == "html":
            self.cambios.append((a, a + len(entera), entera.replace('lang="es"', 'lang="en"')))
        elif "data-en" in attrs:
            ingles, nueva = attrs["data-en"], entera.replace(f' data-en="{escape(attrs["data-en"])}"', "")
            assert nueva != entera, entera
            if tag == "title":
                self.titulo = (a + len(entera), ingles)
            else:
                campo = ATRIBUTO.get(tag, "aria-label")
                antes = f'{campo}="{escape(attrs[campo])}"'
                assert nueva.count(antes) == 1, entera
                nueva = nueva.replace(antes, f'{campo}="{escape(ingles)}"')
            self.cambios.append((a, a + len(entera), nueva))

    def handle_endtag(self, tag):
        a = self.aqui()
        if tag == "title" and self.titulo:
            self.cambios.append((self.titulo[0], a, escape(self.titulo[1], quote=False)))
        while self.pila:
            suya, inicio, fuera = self.pila.pop()
            if fuera:
                self.cambios.append((inicio, self.texto.index(">", a) + 1, ""))
            if suya == tag:
                break


def traducir(texto):
    """Devuelve la página inglesa que corresponde a la página en dos lenguas."""
    for antes, despues in DATOS:
        assert texto.count(antes) == 1, antes
        texto = texto.replace(antes, despues)
    trozos, fin = [], 0
    for a, b, nuevo in sorted(Lector(texto).cambios):
        if a < fin:     # ya estaba dentro de un tramo que se quita
            continue
        if not nuevo:   # si la línea se queda vacía, se va entera
            principio = texto.rfind("\n", 0, a) + 1
            if not texto[principio:a].strip() and principio >= fin and texto[b:b + 1] == "\n":
                a, b = principio, b + 1
        trozos += [texto[fin:a], nuevo]
        fin = b
    return "".join(trozos) + texto[fin:]


if __name__ == "__main__":
    ingles = traducir((WEB / "index.html").read_text(encoding="utf-8"))
    (WEB / "index-en.html").write_text(ingles, encoding="utf-8")
    print(f"web/index-en.html: {len(ingles.encode())} bytes", file=sys.stderr)
