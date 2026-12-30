#!/usr/bin/env python3
"""Escribe en la página lo que hay en datos.json y genera la versión inglesa.

Uso:  python3 montar.py            después de editar web/index.html
      python3 montar.py CARPETA    deja las dos páginas en CARPETA, sin tocar web/, y el canal RSS al lado (así se publican)

En web/index.html, lo que escribe este programa va dentro de un elemento con una de estas marcas:
  data-cifra="riual.descargas"        una cifra de datos.json
  data-dia="webs.ase"                 una fecha; «ultima» es la más reciente de todas
  data-citas="10.3390/soc15100266"    las citas de esa publicación en OpenAlex
  data-lista="indicadores"            la tabla, los trabajos recientes o los datos abiertos
Además, cada publicación que tenga copia en RiUAL y no la enlace, pasa a enlazarla.
"""
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from difflib import SequenceMatcher
from email.utils import format_datetime
from html import escape
from html.parser import HTMLParser
from pathlib import Path

import ingles

AQUI = Path(__file__).resolve().parent
PAGINA = "https://w3.ual.es/~jsprados/"
MESES = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
ABIERTO = '<span lang="es">Texto en abierto</span><span lang="en">Open-access text</span>'
SITIO = {"10.5281/zenodo.25206360": "https://atlasalmeria.es/"}    # conjuntos de datos con web propia

TABLA = [   # clave en datos.json, nombre, dirección, icono, y lo que dice cada celda debajo de su cifra
    ("wos", "Web of Science", "https://www.webofscience.com/wos/author/rid/C-4922-2011", "db",
     {"documentos": ("Core Collection", "Core Collection"), "otros": ("registros totales", "total records")}),
    ("scopus", "Scopus", "https://www.scopus.com/authid/detail.uri?authorId=6504753195", "db",
     {"otros": ("documentos citantes", "citing documents")}),
    ("scholar", "Google Scholar", "https://scholar.google.com/citations?user=01toA6kAAAAJ", "quote",
     {"otros": ("índice i10", "i10-index")}),
    ("openalex", "OpenAlex", "https://openalex.org/authors/A5086168356", "globe",
     {"documentos": ("obras", "works"), "otros": ("índice i10", "i10-index")}),
    ("researchgate", "ResearchGate", "https://www.researchgate.net/profile/Juan-Fernandez-Prados-2", "users",
     {"otros": ("lecturas", "reads")}),
    ("semantic", "Semantic Scholar", "https://www.semanticscholar.org/author/113007102", "search",
     {"otros": ("citas influyentes", "influential citations")}),
    ("scite", "scite", "https://scite.ai/users/juan-sebastian-fernandez-prados-Pz0vQ/public", "quote",
     {"documentos": ("con menciones", "with statements"), "citas": ("menciones recibidas", "statements received"),
      "otros": ("menciones de apoyo", "supporting statements")}),
]


# ---------- la página, como árbol ----------

class Nodo:
    """Un elemento. Su contenido ocupa texto[ini:fin] en el fichero, y el elemento entero, texto[a:b]."""

    def __init__(self, tag, attrs, padre, a=0, ini=0):
        self.tag, self.attrs, self.padre, self.hijos = tag, attrs, padre, []
        self.a = self.ini = self.fin = self.b = 0
        self.a, self.ini = a, ini

    def todos(self):
        for hijo in self.hijos:
            if isinstance(hijo, Nodo):
                yield hijo
                yield from hijo.todos()

    def texto(self):
        return "".join(h if isinstance(h, str) else h.texto() for h in self.hijos)

    def clases(self):
        return self.attrs.get("class", "").split()

    def lengua(self):
        """La lengua del trozo en el que está, o vacío si se ve en las dos."""
        if not self.padre or self.tag == "html":
            return ""
        return self.attrs.get("lang") or self.padre.lengua()

    def dentro(self, clase=None, tag=None):
        return [n for n in self.todos() if (clase is None or clase in n.clases()) and (tag is None or n.tag == tag)]


class Arbol(HTMLParser):
    def __init__(self, pagina):
        super().__init__()
        self.lineas = [0]
        for linea in pagina.splitlines(keepends=True):
            self.lineas.append(self.lineas[-1] + len(linea))
        self.pagina, self.raiz = pagina, Nodo("", {}, None)
        self.actual = self.raiz
        self.feed(pagina)
        self.close()
        assert self.actual is self.raiz, f"<{self.actual.tag}> sin cerrar"

    def abrir(self, tag, attrs):
        linea, columna = self.getpos()
        a = self.lineas[linea - 1] + columna
        nodo = Nodo(tag, dict(attrs), self.actual, a, a + len(self.get_starttag_text()))
        self.actual.hijos.append(nodo)
        return nodo

    def handle_starttag(self, tag, attrs):
        nodo = self.abrir(tag, attrs)
        if tag not in ingles.VACIAS:
            self.actual = nodo

    def handle_startendtag(self, tag, attrs):
        self.abrir(tag, attrs)

    def handle_endtag(self, tag):
        nodo = self.actual
        assert nodo.tag == tag, f"</{tag}> no casa con <{nodo.tag}> en la línea {self.getpos()[0]}"
        linea, columna = self.getpos()
        nodo.fin = self.lineas[linea - 1] + columna
        nodo.b = self.pagina.index(">", nodo.fin) + 1
        self.actual = nodo.padre

    def handle_data(self, texto):
        self.actual.hijos.append(texto)


# ---------- textos ----------

def dos(es, en):
    return es if es == en else f'<span lang="es">{es}</span><span lang="en">{en}</span>'


def en_lengua(par, lengua):
    """De un par (español, inglés), el que toca donde se escribe, o los dos."""
    if not lengua:
        return dos(*par)
    return par[1] if lengua.startswith("en") else par[0]


def numero(n):
    return f"{n:,}".replace(",", "."), f"{n:,}"


def dia(iso):
    a, m, d = iso.split("-")
    return f"{d}/{m}/{a}", f"{int(d)} {MESES[int(m) - 1]} {a}"


def citas(n):
    if not n:
        return "", ""
    es, en = numero(n)
    return f"{es} cita{'s' * (n > 1)}", f"{en} citation{'s' * (n > 1)}"


def norma(texto):
    """Un título sin tildes, mayúsculas ni signos, para comparar."""
    plano = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", plano))


def mismo_titulo(uno, otro):
    uno, otro = norma(uno), norma(otro)
    corto, largo = sorted((uno, otro), key=len)
    return uno == otro or len(corto) > 40 and (largo.startswith(corto) or SequenceMatcher(None, uno, otro).ratio() > 0.92)


def lengua_de(titulo):
    """La lengua de un título, para que un lector de pantalla lo pronuncie bien. Vacío si no está claro."""
    palabras = f" {norma(titulo)} ".split()
    es = sum(p in {"de", "la", "el", "los", "las", "y", "en", "del", "un", "una", "al", "con", "por"} for p in palabras)
    en = sum(p in {"of", "the", "and", "in", "on", "for", "to", "with", "among", "from", "at"} for p in palabras)
    return "es-ES" if es > en else "en-GB" if en > es else ""


def titulo_marcado(titulo, tag="span"):
    lengua = lengua_de(titulo)
    texto = escape(titulo.rstrip("."), quote=False)
    if not lengua and tag == "span":
        return texto
    return f'<{tag} lang="{lengua}">{texto}</{tag}>' if lengua else f"<{tag}>{texto}</{tag}>"


def firmantes(autores):
    """Autoría al modo APA. Con nombres sin dividir en apellidos y nombre, se escriben como vienen."""
    texto = autores[0] if len(autores) == 1 else ", ".join(autores[:-1]) + ", & " + autores[-1]
    return escape(texto, quote=False)


def enlace_doi(doi):
    return f'<a class="doi" href="https://doi.org/{escape(doi)}">doi.org/{escape(doi, quote=False)}</a>'


def enlace_abierto(handle):
    return f'<a class="doi oa" href="https://hdl.handle.net/{escape(handle)}">{ABIERTO}</a>'


# ---------- lo que sale de datos.json ----------

def valor(datos, ruta):
    """El dato de una ruta como «scholar.desde.citas». La fuente puede ir en la tabla o en los registros."""
    fuente, *resto = ruta.split(".")
    dato = datos[fuente] if fuente in datos else datos["indicadores"].get(fuente) or datos["registros"][fuente]
    for clave in resto:
        dato = dato[clave]
    return dato


def ultima(datos):
    """La fecha más reciente de datos.json: el día en que la página se puso al día."""
    return max(f["fecha"] for f in [datos["produccion"], *datos["indicadores"].values(), *datos["registros"].values()])


def copia_en_riual(datos, titulo, doi=""):
    """El identificador de su copia en RiUAL, si la tiene. Primero por título: el DOI puede ser el del libro."""
    copias = datos["registros"]["riual"]["copias"]
    return next((c["handle"] for c in copias if mismo_titulo(c["titulo"], titulo)),
                next((c["handle"] for c in copias if doi and doi.lower() in c["dois"]), None))


def tabla(datos):
    filas = []
    for clave, nombre, direccion, icono, notas in TABLA:
        f = datos["indicadores"][clave]
        celdas = []
        for campo in ("documentos", "citas", "h", "otros"):
            clase = ' class="big"' if campo in ("citas", "h") and f[campo] is not None else ""
            if f[campo] is None:
                celdas.append(f'<td><small>{dos("sin índice h", "no h-index")}</small></td>')
                continue
            texto = dos(*numero(f[campo]))
            if campo in notas:
                texto += f"<small>{dos(*notas[campo])}</small>"
            if campo in f.get("fechas", {}):
                texto += f'<span class="dia">{dos(*dia(f["fechas"][campo]))}</span>'
            celdas.append(f"<td{clase}>{texto}</td>")
        filas.append(
            f'<tr><td><a href="{escape(direccion)}"><svg class="ico" aria-hidden="true"><use href="#i-{icono}"/></svg>{nombre}</a></td>'
            + "".join(celdas) + f'<td><time datetime="{f["fecha"]}">{dos(*dia(f["fecha"]))}</time></td></tr>')
    return filas


def trabajos(datos):
    """Los trabajos de este año y del anterior, sin los que el titular no quiere enseñar. Los más nuevos, primero."""
    ocultos = [norma(x) for x in datos["no_mostrar"] if norma(x)]
    todos = datos["registros"]["orcid"]["recientes"] + datos["registros"]["datacite"]["textos"]
    return [o for o in sorted(todos, key=lambda o: (-o["anio"], norma(o["titulo"])))
            if not any(norma(o["titulo"]).startswith(x) or norma(o["doi"]) == x for x in ocultos)]


def recientes(datos, titulos, dois):
    """Los trabajos que la página no lleva ya en otro sitio."""
    parrafos = []
    for o in trabajos(datos):
        if o["doi"] and o["doi"].lower() in dois or any(mismo_titulo(o["titulo"], t) for t in titulos):
            continue
        p = f"{firmantes(o['autores'])} ({o['anio']}). {titulo_marcado(o['titulo'])}{' [preprint]' if o['tipo'] == 'preprint' else ''}."
        if o["en"]:
            capitulo = o["tipo"] in ("book-chapter", "conference-paper")
            p += (" " + dos("En", "In") if capitulo else "") + f" {titulo_marcado(o['en'], 'i')}."
        if o["editorial"]:
            p += f" {escape(o['editorial'], quote=False)}."
        if o["doi"]:
            p += " " + enlace_doi(o["doi"])
        elif o["doi_libro"]:
            p += f" {dos('DOI del libro:', 'Book DOI:')} {enlace_doi(o['doi_libro'])}"
        handle = copia_en_riual(datos, o["titulo"], o["doi"])
        if handle:
            p += (" · " if o["doi"] or o["doi_libro"] else " ") + enlace_abierto(handle)
        parrafos.append(f"<p>{p}</p>")
    return parrafos


def conjuntos(datos):
    """Los conjuntos de datos y programas con DOI, del más reciente al más antiguo."""
    parrafos = []
    for c in datos["registros"]["datacite"]["lista"]:
        version = f" ({dos('versión', 'version')} {escape(c['version'])})" if c["version"] not in ("", "1") else ""
        p = (f"{firmantes(c['autores'])} ({c['anio']}). {titulo_marcado(c['titulo'], 'i')}{version}. "
             f"{escape(c['editorial'], quote=False)}. {enlace_doi(c['doi'])}")
        if c["doi"] in SITIO:
            p += f' · <a class="doi" href="{SITIO[c["doi"]]}">{SITIO[c["doi"]].split("/")[2]}</a>'
        parrafos.append(f"<p>{p}</p>")
    return parrafos


def canal(datos):
    """El canal RSS: trabajos y conjuntos de datos, por el día en que este programa los vio por primera vez."""
    entradas = []
    for o in sorted(trabajos(datos) + datos["registros"]["datacite"]["lista"], key=lambda o: o["alta"], reverse=True)[:40]:
        doi = o["doi"] or o.get("doi_libro")
        alta = format_datetime(datetime.fromisoformat(o["alta"]).replace(hour=8, tzinfo=timezone.utc))
        donde = " ".join(f"{x}." for x in (o.get("en"), o["editorial"]) if x)
        entradas.append(
            f"<item><title>{escape(o['titulo'], quote=False)}</title>"
            f"<link>{escape('https://doi.org/' + doi if doi else PAGINA + '#recientes')}</link>"
            f'<guid isPermaLink="false">{escape(o["id"])}</guid><pubDate>{alta}</pubDate>'
            f"<description>{firmantes(o['autores'])} ({o['anio']}). {escape(donde, quote=False)}</description></item>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
            f"<title>Juan Sebastián Fernández-Prados: trabajos recientes</title><link>{PAGINA}</link><language>es</language>"
            "<description>Publicaciones, conjuntos de datos y presentaciones, según ORCID y DataCite.</description>\n"
            + "\n".join(entradas) + "\n</channel></rss>\n")


def montar(pagina, datos):
    """La página, con los datos puestos. Montar dos veces lo mismo no cambia nada."""
    raiz = Arbol(pagina).raiz
    nodos = list(raiz.todos())
    fichas = [n for n in nodos if "pub" in n.clases()]
    titulos = {}
    for f in fichas:
        t = f.dentro("t")[0]
        titulos[f] = "".join(h if isinstance(h, str) else "" if "new" in h.clases() else h.texto() for h in t.hijos).strip()
    actividad = [n for n in nodos if n.attrs.get("id") == "actividad"]
    enlazados = {n.attrs["href"].split("doi.org/")[1].lower() for x in fichas + actividad for n in x.dentro(tag="a")
                 if n.attrs["href"].startswith("https://doi.org/")}
    sangria = lambda n: "\n" + " " * (n.a - pagina.rfind("\n", 0, n.a) - 1)
    cambios = []

    for n in nodos:
        if "data-cifra" in n.attrs:
            ruta = n.attrs["data-cifra"]
            dato = valor(datos, ruta)
            nuevo = str(dato) if ruta.endswith(".anio") else en_lengua(numero(dato), n.lengua())
        elif "data-dia" in n.attrs:
            ruta = n.attrs["data-dia"]
            nuevo = en_lengua(dia(ultima(datos) if ruta == "ultima" else valor(datos, ruta)), n.lengua())
        elif "data-citas" in n.attrs:
            nuevo = en_lengua(citas(valor(datos, "citas.por_doi").get(n.attrs["data-citas"].lower(), 0)), n.lengua())
        elif "data-lista" in n.attrs:
            filas = {"indicadores": lambda: tabla(datos), "conjuntos": lambda: conjuntos(datos),
                     "recientes": lambda: recientes(datos, titulos.values(), enlazados)}[n.attrs["data-lista"]]()
            margen = sangria(n)
            nuevo = "".join(margen + "  " + f for f in filas) + margen
        else:
            continue
        cambios.append((n.ini, n.fin, nuevo))

    for f in fichas:    # la copia en RiUAL, donde falte
        enlaces = f.dentro(tag="a")
        if any("hdl.handle.net" in a.attrs["href"] for a in enlaces):
            continue
        handle = copia_en_riual(datos, titulos[f], enlaces[0].attrs["href"].split("doi.org/")[-1])
        if handle:
            otra = [n for n in f.dentro("oa")]
            a, b = (otra[0].a, otra[0].b) if otra else (enlaces[-1].b, enlaces[-1].b)
            cambios.append((a, b, ("" if otra else " · ") + enlace_abierto(handle)))

    for a, b, nuevo in sorted(cambios, reverse=True):
        pagina = pagina[:a] + nuevo + pagina[b:]
    return re.sub(r'("dateModified": ")[\d-]+', rf"\g<1>{ultima(datos)}", pagina, count=1)


def main():
    destino = Path(sys.argv[1]) if len(sys.argv) > 1 else AQUI / "web"
    datos = json.loads((AQUI / "datos.json").read_text(encoding="utf-8"))
    pagina = montar((AQUI / "web" / "index.html").read_text(encoding="utf-8"), datos)
    destino.mkdir(parents=True, exist_ok=True)
    for nombre, texto in (("index.html", pagina), ("index-en.html", ingles.traducir(pagina))):
        (destino / nombre).write_text(texto, encoding="utf-8")
        print(f"{destino.name}/{nombre}: {len(texto.encode())} bytes", file=sys.stderr)
    if len(sys.argv) > 1:
        (destino.parent / "novedades.xml").write_text(canal(datos), encoding="utf-8")


if __name__ == "__main__":
    main()
