#!/usr/bin/env python3
"""Renueva datos.json con las fuentes públicas que se dejan leer por un programa.

Uso:  python3 actualizar.py [--aceptar]

  openalex   obras, citas, h e i10                                          cada día
  orcid      obras, revisiones verificadas y trabajos de los dos últimos años   cada día
  webs       fecha de la última edición de las cuatro webs                  cada día
  semantic   documentos, citas, h y citas influyentes                       cada semana
  scite      menciones recibidas y de apoyo, sumadas DOI a DOI              cada semana
  scholar    documentos, citas, h e i10, por SerpApi y solo si hay clave    cada semana
  citas      citas en OpenAlex de cada publicación de la página             cada semana
  riual      obras en el repositorio, sus descargas y sus identificadores   cada semana
  datacite   conjuntos de datos y presentaciones con DOI                    cada semana

Una cifra que cambia más de lo normal no se publica: se queda la anterior y el motivo
va a avisos.md, con el que el flujo de GitHub abre una incidencia. Con --aceptar se
publica igualmente, después de haberla comprobado en la fuente. Los trabajos nuevos van
a nuevas.md, para que el titular lo sepa.

Google Scholar no tiene API. Se lee por un servicio ajeno, SerpApi, con la clave del titular
en la variable SERPAPI_KEY; sin ella, la fila se cambia a mano, como las de ResearchGate (sus
condiciones prohíben los programas), Web of Science y Scopus (piden sesión o clave). De las que
se cambian a mano, aquí solo se avisa cuando llevan demasiado tiempo igual.
"""
import json
import os
import re
import sys
import time
import unicodedata
from collections import Counter
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from html import unescape
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ORCID = "0000-0002-7419-3998"
OPENALEX = "A5086168356"
SEMANTIC = "113007102"
SCHOLAR = "01toA6kAAAAJ"
RIUAL = "546239f6-e0d1-47f2-9c0b-173edd56bef4"
ATLAS = "10.5281/zenodo.25206360"
WEBS = {"ase": "https://www.ase.es/canales/diario.xml",
        "ciberactivismo": "https://www.ciberactivismo.es/rss/es.xml",
        "ciudadania": "https://www.ciudadaniaalgoritmica.es/feed.xml"}
FIRMA = "Fernández-Prados, J. S."
AGENTE = "cv-jsprados/1.0 (+https://github.com/jsprados/cv)"
AQUI = Path(__file__).resolve().parent

CADA = {"openalex": 1, "orcid": 1, "webs": 1, "semantic": 7, "scite": 7, "scholar": 7, "citas": 7, "riual": 7, "datacite": 7}
ALERTA = {1: 10, 7: 21}     # días sin lectura a partir de los que se avisa, según cada cuánto toca
A_MANO = 45                 # lo mismo, para las fuentes que se cambian a mano
PLAZO = 240                 # segundos para leer cada fuente: una muy lenta no debe dejar sin leer las demás
# Cambio normal entre dos lecturas: mínimo = previo * baja - resta; máximo = previo * sube + suma
MARGEN = {
    "documentos": (0.85, 0, 1.20, 10),
    "citas": (0.95, 0, 1.10, 25),
    "h": (1, 1, 1, 2),
    "otros": (0.95, 3, 1.10, 10),
    "obras": (0.90, 2, 1.20, 10),
    "revisiones": (0.95, 2, 1.20, 15),
    "revistas": (0.95, 2, 1.20, 10),
    "descargas": (0.95, 0, 1.30, 500),
    "conjuntos": (0.90, 1, 1.20, 5),
}
TIPOS = {"journal-article", "book-chapter", "book", "edited-book", "conference-paper", "preprint", "working-paper", "report", "other"}
PREPRINTS = ("10.21203/", "10.20944/", "10.2139/", "10.31234/", "10.31235/", "10.48550/")


# ---------- red ----------

fin = float("inf")          # hasta cuándo se puede pedir; lo pone renovar() antes de cada fuente


def pedir(url, cuerpo=None, json_=True):
    """Devuelve lo que responde una dirección. Repite dos veces los fallos pasajeros; el resto sale tal cual."""
    cabeceras = {"User-Agent": AGENTE, "Accept": "application/json" if json_ else "*/*"}
    datos = None
    if cuerpo is not None:
        cabeceras["Content-Type"] = "application/json"
        datos = json.dumps(cuerpo).encode()
    for intento in range(3):
        if time.monotonic() > fin:
            raise TimeoutError(f"más de {PLAZO} segundos")
        try:
            with urlopen(Request(url, data=datos, headers=cabeceras), timeout=60) as respuesta:
                contenido = respuesta.read()
            return json.loads(contenido) if json_ else contenido.decode("utf-8", "replace")
        except HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or intento == 2:
                raise
            pausa = error.headers.get("Retry-After") or ""
            time.sleep(min(int(pausa), 60) if pausa.isdigit() else 5 * 3 ** intento)
        except (URLError, TimeoutError, ConnectionError):
            if intento == 2:
                raise
            time.sleep(5 * 3 ** intento)


# ---------- nombres y títulos ----------

def limpio(texto):
    """Un texto de una API, sin etiquetas, entidades, caracteres rotos ni espacios de más."""
    return " ".join(unescape(re.sub(r"<[^>]+>", "", texto or "")).replace("\ufffd", " ").split())


def palabras(texto):
    return re.findall(r"[a-z]+", unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower())


def es_suyo(nombre, estricto=False):
    """Si un nombre es el del titular. En una búsqueda por nombre tiene que decir «Juan», porque hay homónimos."""
    partes = set(palabras(nombre))
    return {"fernandez", "prados"} <= partes and bool(partes & ({"juan"} if estricto else {"juan", "j", "js"}))


def firma(nombre):
    """«González Martín, Beatriz» pasa a «González Martín, B.». Sin coma no se sabe dónde acaba el nombre: queda igual."""
    if es_suyo(nombre):
        return FIRMA
    apellidos, _, propio = limpio(nombre).partition(",")
    iniciales = " ".join(f"{p[0]}." for p in re.findall(r"[^\W\d_]+", propio) if p[0].isupper())
    return f"{apellidos}, {iniciales}" if iniciales else limpio(nombre)


def reconocer(nombre, firmas):
    """La firma de un autor de ResearchGate, que parte mal los apellidos compuestos: «Díaz, Antonia Lozano».

    Si es alguien que firma otra de las obras, vale esa firma. Si no, el nombre se escribe seguido, que siempre es correcto.
    """
    if es_suyo(nombre):
        return FIRMA
    seguido = " ".join(reversed(limpio(nombre).split(", ", 1)))
    for suya in sorted(firmas, key=lambda f: (f.partition(",")[0] not in seguido, f)):    # antes, la que lleva o no lleva guion como él
        apellidos, _, iniciales = suya.partition(", ")
        propio = [p for p in palabras(seguido) if p not in palabras(apellidos)]
        if set(palabras(apellidos)) < set(palabras(seguido)) and [p[0] for p in propio] == palabras(iniciales):
            return suya
    return seguido


# ---------- fuentes ----------

def leer_openalex():
    autor = pedir(f"https://api.openalex.org/authors/{OPENALEX}"
                  "?select=id,orcid,works_count,cited_by_count,summary_stats")
    if not (autor.get("orcid") or "").endswith(ORCID):
        raise ValueError(f"el perfil {OPENALEX} de OpenAlex ya no lleva el ORCID {ORCID}")
    return {
        "documentos": autor["works_count"],
        "citas": autor["cited_by_count"],
        "h": autor["summary_stats"]["h_index"],
        "otros": autor["summary_stats"]["i10_index"],
    }


def leer_semantic():
    base = f"https://api.semanticscholar.org/graph/v1/author/{SEMANTIC}"
    autor = pedir(base + "?fields=externalIds,paperCount,citationCount,hIndex")
    if (autor.get("externalIds") or {}).get("ORCID") != ORCID:
        raise ValueError(f"el perfil {SEMANTIC} de Semantic Scholar ya no lleva el ORCID {ORCID}")
    papeles = pedir(base + "/papers?fields=influentialCitationCount&limit=1000")["data"]
    return {
        "documentos": autor["paperCount"],
        "citas": autor["citationCount"],
        "h": autor["hIndex"],
        "otros": sum(p.get("influentialCitationCount") or 0 for p in papeles),
    }


def dois_de(obra, relacion="self"):
    """Los DOI de una obra de ORCID: los suyos o, con «part-of», los del libro que la contiene."""
    dois = []
    for ident in (obra.get("external-ids") or {}).get("external-id", []):
        valor = ident["external-id-value"].strip()
        if ident["external-id-relationship"] == relacion and (ident["external-id-type"] == "doi" or "doi.org/" in valor):
            dois.append(valor.split("doi.org/")[-1])
    return dois


def leer_scite():
    """Menciones recibidas: la suma de los recuentos públicos de scite para los DOI propios que hay en ORCID."""
    grupos = pedir(f"https://pub.orcid.org/v3.0/{ORCID}/works")["group"]
    dois = sorted({d.lower() for g in grupos for obra in g["work-summary"] for d in dois_de(obra)})
    if not dois:
        raise ValueError("ORCID no devuelve ningún DOI")
    recuentos = [r for i in range(0, len(dois), 100)
                 for r in pedir("https://api.scite.ai/tallies", dois[i:i + 100])["tallies"].values()]
    return {
        "documentos": sum(r["total"] > 0 for r in recuentos),
        "citas": sum(r["total"] for r in recuentos),
        "otros": sum(r["supporting"] for r in recuentos),
    }


def leer_scholar():
    """Las cifras del perfil de Google Scholar, por SerpApi. Los documentos se cuentan, de cien en cien.

    La clave no puede salir en ningún error: los avisos van a una incidencia, que es pública.
    """
    clave = os.environ.get("SERPAPI_KEY", "").strip()
    base = (f"https://serpapi.com/search.json?engine=google_scholar_author&author_id={SCHOLAR}"
            f"&hl=en&num=100&api_key={quote(clave, safe='')}")      # con otro «hl» cambian los nombres de los campos
    documentos, tabla = 0, {}
    for inicio in range(0, 1000, 100):
        pagina = pedir(f"{base}&start={inicio}")
        estado = (pagina.get("search_metadata") or {}).get("status")
        if estado != "Success" or (not inicio and pagina.get("error")):
            raise ValueError(f"SerpApi no da el perfil (estado: {estado})")
        if not inicio:
            if not es_suyo((pagina.get("author") or {}).get("name") or "", estricto=True):
                raise ValueError(f"el perfil {SCHOLAR} de Google Scholar no lleva el nombre del titular")
            tabla = {campo: cifras for fila in pagina["cited_by"]["table"] for campo, cifras in fila.items()}
        articulos = pagina.get("articles") or []
        documentos += len(articulos)
        if len(articulos) < 100:
            break
    desde = next(c for c in tabla["citations"] if re.fullmatch(r"since_\d{4}", c))
    recientes = {"citas": tabla["citations"][desde], "h": tabla["h_index"][desde]}
    cifras = {"documentos": documentos, "citas": tabla["citations"]["all"],
              "h": tabla["h_index"]["all"], "otros": tabla["i10_index"]["all"]}
    for campo, valor in recientes.items():
        if type(valor) is not int or not 0 <= valor <= cifras[campo]:
            raise ValueError(f"{campo} desde {desde[-4:]}: {valor!r} no encaja con el total")
    return dict(cifras, desde={"anio": int(desde[-4:]), **recientes}, via="programa")


def anio_de(obra):
    return int((((obra.get("publication-date") or {}).get("year")) or {}).get("value") or 0)


def de_crossref(doi):
    """Título, revista o libro, autoría y tipo de un DOI, según lo depositó la editorial."""
    m = pedir(f"https://api.crossref.org/works/{quote(doi)}")["message"]
    return {
        "titulo": limpio((m.get("title") or [""])[0]),
        "en": limpio((m.get("container-title") or [""])[0]),
        "autores": [firma(f"{a['family']}, {a.get('given', '')}") for a in m.get("author", []) if a.get("family")],
        "tipo": {"posted-content": "preprint", "proceedings-article": "conference-paper"}.get(m["type"], m["type"]),
    }


def obra_reciente(ficha):
    """La ficha de un trabajo, lista para la página, o None si no se puede enseñar bien.

    Lo que el titular escribió en ORCID se usa tal cual. Lo que llegó solo, de Scopus o de Web of Science,
    se lee en Crossref por su DOI: allí están los coautores con el nombre y los apellidos separados.
    """
    dois, libro = dois_de(ficha), dois_de(ficha, "part-of")
    propia = (ficha["source"].get("source-orcid") or {}).get("path") == ORCID
    bibtex = (ficha.get("citation") or {}).get("citation-value") or ""
    editorial = re.search(r"publisher\s*=\s*\{([^{}]+)\}", bibtex)
    contribuciones = (ficha.get("contributors") or {}).get("contributor") or []
    obra = {
        "id": str(ficha["put-code"]), "anio": anio_de(ficha), "tipo": ficha["type"],
        "titulo": limpio(ficha["title"]["title"]["value"]), "en": limpio((ficha.get("journal-title") or {}).get("value")),
        "autores": [firma(c["credit-name"]["value"]) for c in contribuciones if c.get("credit-name")],
        "editorial": limpio(editorial.group(1)) if editorial else "",
        "doi": dois[0] if dois else "", "doi_libro": libro[0] if libro else "",
    }
    if not propia:
        if not dois:
            return None
        try:
            obra.update({c: v for c, v in de_crossref(dois[0]).items() if v}, editorial="")
        except HTTPError as error:
            if error.code != 404:
                raise
            return None
    if obra["doi"].startswith(PREPRINTS):
        obra["tipo"] = "preprint"
    return obra if FIRMA in obra["autores"] and obra["titulo"] else None


def leer_orcid(desde=None):
    """Recuentos del registro público y los trabajos publicados desde el año anterior."""
    desde = desde or hoy_en_madrid().year - 1
    base = f"https://pub.orcid.org/v3.0/{ORCID}/"
    grupos = pedir(base + "works")["group"]
    preferidas = [max(g["work-summary"], key=lambda o: int(o.get("display-index") or 0)) for g in grupos]
    claves = [str(o["put-code"]) for o in preferidas if anio_de(o) >= desde and o["type"] in TIPOS]
    recientes, pendientes = [], []
    for i in range(0, len(claves), 100):
        for lote in pedir(base + "works/" + ",".join(claves[i:i + 100]))["bulk"]:
            obra = obra_reciente(lote["work"])
            recientes += [obra] if obra else []
            pendientes += [] if obra else [limpio(lote["work"]["title"]["title"]["value"])]
    # Una revisión puede llegar por dos vías, la revista y Web of Science. En cada revista cuenta la vía que más trae.
    revistas = pedir(base + "peer-reviews")["group"]
    via = lambda r: re.sub(r" (Researcher )?Profiles?( Sync)?$", "", r["peer-review-summary"][0]["source"]["source-name"]["value"])
    return {
        "obras": len(grupos),
        "revisiones": sum(max(Counter(via(r) for r in g["peer-review-group"]).values()) for g in revistas),
        "revistas": len(revistas),
        "recientes": recientes, "pendientes": pendientes,
    }


def leer_riual():
    """Obras propias en el repositorio de la UAL, con sus descargas y sus DOI."""
    base = "https://repositorio.ual.es/server/api/"
    copias, descargas = [], 0
    for obra in pedir(base + f"core/items/{RIUAL}")["metadata"]["relation.isPublicationOfAuthor"]:
        ficha = pedir(base + f"core/items/{obra['value']}")
        campos = [ficha["metadata"].get(c, []) for c in
                  ("dc.identifier.doi", "dc.identifier.citation", "dc.relation.publisherversion", "dc.source")]
        dois = {d.rstrip(".,;)").lower() for c in campos for v in c for d in re.findall(r"10\.\d{4,9}/[^\s\"<>]+", v["value"])}
        copias.append({"handle": ficha["handle"], "titulo": limpio(ficha["metadata"]["dc.title"][0]["value"]), "dois": sorted(dois)})
        informe = pedir(base + f"statistics/usagereports/{obra['value']}_TotalDownloads")
        descargas += sum(p["values"].get("views", 0) for p in informe["points"])
    return {"obras": len(copias), "descargas": descargas, "copias": sorted(copias, key=lambda c: c["handle"])}


def de_datacite(doi):
    """La ficha de un DOI en DataCite, o None si ya no existe."""
    try:
        return pedir(f"https://api.datacite.org/dois/{quote(doi)}")["data"]["attributes"]
    except HTTPError as error:
        if error.code == 404:
            return None
        raise


def emitido(ficha):
    """El día de la última versión de lo que tiene ese DOI."""
    return next((f["date"] for f in ficha["dates"] if f["dateType"] == "Issued" and len(f["date"]) >= 10), ficha["registered"])[:10]


def leer_datacite(hoy=None, registros=None):
    """Conjuntos de datos con DOI, y presentaciones a las que ResearchGate ha puesto DOI en el último año.

    La búsqueda de DataCite no devuelve siempre lo mismo: solo sirve para encontrar fichas nuevas.
    Las que ya se conocen y no vengan en ella se piden una a una, y solo salen de la lista si su DOI deja de existir.
    """
    hoy = hoy or hoy_en_madrid()
    registros = registros or json.loads((AQUI / "datos.json").read_text(encoding="utf-8"))["registros"]
    fichas = {}
    for nombre in ("Fernández Prados", "Prados, Juan Sebastián Fernández"):
        busqueda = pedir("https://api.datacite.org/dois?query=" + quote(f'creators.name:"{nombre}"') + "&page%5Bsize%5D=500")
        fichas.update({f["id"].lower(): f["attributes"] for f in busqueda["data"]})
    conocidos = [c["doi"] for c in registros["datacite"]["lista"] + registros["datacite"]["textos"]]
    fichas.update({doi: de_datacite(doi) for doi in conocidos if doi not in fichas})
    lista, textos = [], []
    for doi, f in fichas.items():
        version = f and any(r["relationType"] == "IsVersionOf" for r in f.get("relatedIdentifiers") or [])
        if not f or version or not any(es_suyo(c["name"], estricto=True) for c in f["creators"]):
            continue
        base = {"id": doi, "doi": doi, "titulo": limpio(f["titles"][0]["title"]), "anio": int(f["publicationYear"]),
                "autores": [firma(c["name"]) for c in f["creators"]], "editorial": limpio(f["publisher"])}
        if f["types"].get("resourceTypeGeneral") in ("Dataset", "Software"):
            conjunto = dict(base, version=str(f.get("version") or ""), fecha=emitido(f))
            if doi.startswith("10.17632/"):     # en los antiguos, DataCite solo nombra a quien los depositó
                m = pedir("https://data.mendeley.com/public-api/datasets/" + doi.split("/")[1])
                conjunto.update(titulo=limpio(m["name"]), version=str(m["version"]), fecha=m["publish_date"][:10],
                                anio=int(m["publish_date"][:4]), editorial="Mendeley Data",
                                autores=[firma(f"{c['last_name']}, {c['first_name']}") for c in m["contributors"]])
            lista.append(conjunto)
        elif doi.startswith("10.13140/") and (hoy - date.fromisoformat(f["registered"][:10])).days <= 365:
            textos.append(dict(base, tipo="documento", en="", editorial="ResearchGate", doi_libro=""))
    firmas = {a for o in registros["orcid"]["recientes"] + lista for a in o["autores"]}
    for t in textos:
        t["autores"] = [reconocer(c["name"], firmas) for c in fichas[t["doi"]]["creators"]]
    return {"conjuntos": len(lista), "lista": sorted(lista, key=lambda c: (c["fecha"], c["doi"]), reverse=True),
            "textos": sorted(textos, key=lambda d: d["doi"])}


def leer_citas():
    """Citas en OpenAlex de las publicaciones que la página marca con data-citas."""
    pagina = (AQUI / "web" / "index.html").read_text(encoding="utf-8")
    dois = sorted({d.lower() for d in re.findall(r'data-citas="([^"]+)"', pagina)})
    return {"por_doi": {d: pedir(f"https://api.openalex.org/works/doi:{quote(d)}?select=cited_by_count")["cited_by_count"]
                        for d in dois}}


def leer_webs():
    """El día de la última edición de cada web, según su canal RSS. El Atlas, según su última versión en Zenodo."""
    hoy, dias = hoy_en_madrid(), {}
    for web, canal in WEBS.items():
        fechas = [parsedate_to_datetime(f).date() for f in re.findall(r"<pubDate>([^<]+)</pubDate>", pedir(canal, json_=False))]
        dias[web] = max(f for f in fechas if f <= hoy).isoformat()
    dias["atlas"] = emitido(de_datacite(ATLAS))
    return dias


LECTORES = {"openalex": leer_openalex, "orcid": leer_orcid, "webs": leer_webs, "semantic": leer_semantic,
            "scite": leer_scite, "citas": leer_citas, "riual": leer_riual, "datacite": leer_datacite}
if os.environ.get("SERPAPI_KEY", "").strip():
    LECTORES["scholar"] = leer_scholar


# ---------- reglas ----------

def hoy_en_madrid():
    return datetime.now(ZoneInfo("Europe/Madrid")).date()


def ficha_de(datos, fuente):
    return datos["indicadores"].get(fuente) or datos["registros"][fuente]


def cambios_raros(antes, ahora):
    """Lista de datos que no tienen la forma debida o que se salen de su margen."""
    raros = []
    for campo, valor in ahora.items():
        previo = antes.get(campo)
        if campo in MARGEN:
            if type(valor) is not int or valor < 0:
                raros.append(f"{campo}: {valor!r} no es un recuento")
            elif previo is not None:
                baja, resta, sube, suma = MARGEN[campo]
                if not previo * baja - resta <= valor <= previo * sube + suma:
                    raros.append(f"{campo}: de {previo} a {valor}")
        elif campo == "por_doi":
            comunes = set(valor) & set(previo or {})
            if comunes:
                raros += cambios_raros({"citas": sum(previo[d] for d in comunes)}, {"citas": sum(valor[d] for d in comunes)})
        elif campo in ("recientes", "lista", "copias") and previo and not valor:
            raros.append(f"{campo}: la lista viene vacía")
    return raros


def novedades(antes, ahora, hoy):
    """Pone a cada trabajo el día en que se vio por primera vez. Devuelve los que no estaban."""
    nuevos = []
    for campo in ("recientes", "textos", "lista"):
        previos = {o["id"]: o["alta"] for o in antes.get(campo, [])}
        for obra in ahora.get(campo, []):
            obra["alta"] = previos.get(obra["id"], hoy.isoformat())
            if campo in antes and obra["id"] not in previos:
                nuevos.append(obra)
    return nuevos


def renovar(datos, hoy, lectores=None, aceptar=False):
    """Cambia «datos» con lo que toque leer hoy. Devuelve (lo hecho, los avisos, los trabajos nuevos)."""
    global fin
    hecho, avisos, nuevos = [], [], []
    for fuente, leer in (lectores or LECTORES).items():
        ficha = ficha_de(datos, fuente)
        dias = (hoy - date.fromisoformat(ficha["fecha"])).days
        if dias < CADA[fuente]:
            hecho.append(f"{fuente}: leída hace {dias} días, no toca")
            continue
        fin = time.monotonic() + PLAZO
        try:
            ahora = leer()
        except Exception as error:  # cualquier fallo de la fuente deja la cifra anterior, y se cuenta
            texto = f"{fuente}: sin lectura ({type(error).__name__}: {error}); sigue la del {ficha['fecha']}"
            (avisos if dias >= ALERTA[CADA[fuente]] else hecho).append(texto)
            continue
        raros = [] if aceptar else cambios_raros(ficha, ahora)
        if raros:
            avisos.append(f"{fuente}: cambio fuera de lo normal ({'; '.join(raros)}); sigue la cifra del {ficha['fecha']}. "
                          "Si la nueva es correcta: Actions, «Renovar la página», Run workflow, con la casilla marcada.")
            continue
        nuevos += novedades(ficha, ahora, hoy)
        # Las cifras que esta lectura no trae conservan su propia fecha.
        fechas = dict(ficha.get("fechas", {}))
        for campo in MARGEN:
            if campo in ahora:
                fechas.pop(campo, None)
            elif ficha.get(campo) is not None:
                fechas.setdefault(campo, ficha["fecha"])
        cifras = {c: v for c, v in ahora.items() if type(v) in (int, str)}
        antes = {c: ficha.get(c) for c in cifras}
        ficha.update(ahora, fecha=hoy.isoformat())
        ficha.pop("fechas", None)
        if fechas:
            ficha["fechas"] = fechas
        hecho.append(f"{fuente}: " + (", ".join(
            f"{c} {cifras[c]}" + ("" if antes[c] == cifras[c] else f" (antes, {antes[c]})") for c in cifras) or "leída"))
    return hecho, avisos, nuevos


def atrasadas(datos, hoy):
    """Avisos de las filas que se cambian a mano y llevan demasiado tiempo igual."""
    avisos = []
    for fuente, ficha in datos["indicadores"].items():
        dias = (hoy - date.fromisoformat(ficha["fecha"])).days
        if fuente not in LECTORES and dias > A_MANO:
            avisos.append(f"{fuente}: la cifra es del {ficha['fecha']}, hace {dias} días, y la página ya lo dice. "
                          "Se cambia a mano en datos.json, con su fecha.")
    return avisos


def main():
    fichero = AQUI / "datos.json"
    datos = json.loads(fichero.read_text(encoding="utf-8"))
    hoy = hoy_en_madrid()
    hecho, avisos, nuevos = renovar(datos, hoy, aceptar="--aceptar" in sys.argv[1:])
    avisos += atrasadas(datos, hoy)
    fichero.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (AQUI / "avisos.md").write_text("".join(f"- {a}\n" for a in avisos), encoding="utf-8")
    (AQUI / "nuevas.md").write_text("".join(
        f"- **{o['titulo']}** ({o['anio']}). {', '.join(o['autores'])}. "
        + (f"https://doi.org/{o['doi']}" if o["doi"] else "Sin DOI propio.") + "\n" for o in nuevos), encoding="utf-8")
    print("\n".join(hecho + [f"NUEVA, {o['titulo']}" for o in nuevos] + [f"AVISO, {a}" for a in avisos]))


if __name__ == "__main__":
    main()
