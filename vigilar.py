#!/usr/bin/env python3
"""Repasa la página una vez por semana y cuenta solo lo que no se hubiera contado ya.

Uso:  python3 vigilar.py [--ya]     --ya: aunque no toque todavía

  enlaces    los DOI y los identificadores de RiUAL, en su registro; los demás, abriéndolos
  ORCID      DOI de la página que no están allí, y proyectos vivos que no coinciden
  OpenAlex   trabajos que le atribuye desde el año anterior y que no están en ORCID
  perfiles   si Scholarly Index cambia sus cifras o de edición, y si OSF enseña ya algo público
  fechas     lo que caduca, dos semanas antes, y los proyectos que terminan, un mes antes

Lo hallado sale entero en el resumen de la ejecución. Lo nuevo va además a revision.md, con el que
el flujo de GitHub abre una incidencia. Nada de esto cambia la página: cambiarla es cosa del titular.
"""
import json
import os
import re
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

import montar
from actualizar import AGENTE, OPENALEX, ORCID, dois_de, hoy_en_madrid, limpio, pedir

AQUI = Path(__file__).resolve().parent
CADA = 7
SCHOLARLY = "https://scholarlyindex.com/scholar/SI-8b6b501c6109a0b6"
OSF = "https://api.osf.io/v2/users/v3rhn/"
CADUCA = [("2027-05-30", "vence el enlace compartido del Europass: hay que generar otro y cambiarlo en la página")]


# ---------- enlaces ----------

def comprobar(url):
    """«bien», «roto» o «sin comprobar»: muchas webs rechazan a los programas, y eso no es un enlace roto."""
    registro = re.match(r"https://(?:doi\.org|hdl\.handle\.net)/(10.+)$", url)
    destino = f"https://doi.org/api/handles/{quote(registro.group(1))}" if registro else url
    for intento in range(2):
        try:
            with urlopen(Request(destino, headers={"User-Agent": AGENTE}), timeout=30) as respuesta:
                if registro:
                    return "bien" if json.load(respuesta)["responseCode"] == 1 else "roto"
                return "bien"
        except HTTPError as error:
            estado = "roto" if error.code in (404, 410) else "sin comprobar"
        except URLError as error:
            estado = "roto" if isinstance(error.reason, socket.gaierror) else "sin comprobar"
        except (OSError, ValueError):
            estado = "sin comprobar"
        if intento == 0:
            time.sleep(5)
    return estado


def enlaces(raiz):
    urls = sorted({n.attrs["href"] for n in raiz.todos() if n.tag == "a" and n.attrs.get("href", "").startswith("https:")})
    with ThreadPoolExecutor(6) as varios:
        estados = dict(zip(urls, varios.map(comprobar, urls)))
    print(f"enlaces: {len(urls)}; bien, {list(estados.values()).count('bien')}; sin comprobar: "
          + (", ".join(u for u, e in estados.items() if e == "sin comprobar") or "ninguno"))
    return [f"Enlace roto en la página: {u}" for u, e in estados.items() if e == "roto"]


# ---------- ORCID ----------

def mes(fecha):
    return "-".join(p["value"] for p in ((fecha or {}).get("year"), (fecha or {}).get("month")) if p)


def en_la_pagina(raiz):
    """Los DOI que enlaza la página."""
    return {n.attrs["href"].split("doi.org/")[1].lower() for n in raiz.todos()
            if n.tag == "a" and n.attrs.get("href", "").startswith("https://doi.org/")}


def en_orcid(obras):
    """Los DOI que hay en ORCID, también los de otras versiones y los de los libros."""
    return {d.lower() for g in obras for o in g["work-summary"] for r in ("self", "version-of", "part-of") for d in dois_de(o, r)}


def sin_apuntar(raiz, obras, trabajos):
    """Lo que OpenAlex le atribuye y no está en ORCID ni en la página, ni por su DOI ni por su título.

    No cuentan los conjuntos de datos ni las presentaciones de ResearchGate: esos llegan a la página por DataCite.
    """
    dois = en_la_pagina(raiz) | en_orcid(obras)
    titulos = [limpio(o["title"]["title"]["value"]) for g in obras for o in g["work-summary"]]
    hallado = []
    for t in trabajos:
        titulo, doi = limpio(t["title"]), (t["doi"] or "").removeprefix("https://doi.org/").lower()
        if titulo and doi not in dois and not doi.startswith(("10.13140/", "10.17632/")) and not any(montar.mismo_titulo(titulo, otro) for otro in titulos):
            hallado.append(f"OpenAlex te atribuye «{titulo[:120]}» ({doi or 'sin DOI'}) y no está en tu ORCID")
    return hallado


def con_orcid(raiz, obras, proyectos, hoy):
    """Lo que la página y el registro público de ORCID dicen de distinta manera."""
    hallado = [f"El DOI {d} está en la página y no en tu ORCID" for d in sorted(en_la_pagina(raiz) - en_orcid(obras))]

    fichas = []
    for g in proyectos:
        f = g["funding-summary"][0]
        codigos = [i["external-id-value"] for i in (f.get("external-ids") or {}).get("external-id", [])]
        fichas.append((limpio(f["title"]["title"]["value"]), codigos, mes(f.get("start-date")), mes(f.get("end-date"))))
    seccion = next(n for n in raiz.todos() if n.attrs.get("id") == "proyectos")
    vistas = [n for n in seccion.todos() if n.tag == "li"]

    def es_el_mismo(li, ficha):
        texto = li.texto()
        return any(c in texto for c in ficha[1] if len(c) > 5) or montar.norma(ficha[0])[:60] in montar.norma(texto)

    for li in vistas:
        rotulo = next((n for n in li.todos() if "data-ini" in n.attrs), None)
        if rotulo is None:
            continue
        nombre = limpio(li.hijos[0].texto()).split(".")[0][:70]
        ini, fin = rotulo.attrs["data-ini"], rotulo.attrs["data-fin"]
        ficha = next((f for f in fichas if es_el_mismo(li, f)), None)
        if ficha is None:
            hallado.append(f"Proyecto «{nombre}»: está en la página y no en tu ORCID")
        elif (ini[:7], fin[:7]) != ficha[2:]:
            hallado.append(f"Proyecto «{nombre}»: la página dice {ini[:7]} a {fin[:7]} y ORCID, {ficha[2]} a {ficha[3] or 'sin fin'}")
        if hoy <= date.fromisoformat(fin) <= hoy + timedelta(days=30):
            hallado.append(f"Proyecto «{nombre}»: termina el {montar.dia(fin)[0]}. Ese día la página le quita sola el rótulo «En curso»")
    hallado += [f"Proyecto «{f[0][:70]}», en curso según ORCID hasta {f[3]}: la página no lo enseña" for f in fichas
                if f[3] >= hoy.isoformat()[:7] and not any(es_el_mismo(li, f) for li in vistas)]
    return hallado


# ---------- perfiles y fechas ----------

def leer_scholarly(html):
    """Las cifras y la edición que enseña la ficha de Scholarly Index."""
    cifra = lambda rotulo: re.search(r'metric-val">\s*([\d,]+)\s*</div>\s*<div class="metric-label">' + rotulo + "<", html).group(1)
    edicion = re.search(r"(20\d\d) Official Edition", html).group(1)
    return (f"Scholarly Index, edición {edicion}: {cifra('Total publications')} obras, {cifra('Total citations')} citas "
            f"e índice h {cifra('H-index')}")


def scholarly():
    return [leer_scholarly(pedir(SCHOLARLY, json_=False))]


def osf():
    totales = {n: len(pedir(f"{OSF}{p}/?page%5Bsize%5D=100")["data"]) for n, p in
               (("proyectos", "nodes"), ("registros", "registrations"), ("preprints", "preprints"))}
    print("OSF: " + ", ".join(f"{v} {k}" for k, v in totales.items()))
    return [f"OSF tiene ya {v} {k} a la vista: quizá convenga decirlo en la página" for k, v in totales.items() if v]


def caducidades(hoy):
    return [f"El {montar.dia(d)[0]} {que}" for d, que in CADUCA if hoy <= date.fromisoformat(d) <= hoy + timedelta(days=14)]


# ---------- todo junto ----------

def revisar(raiz, datos, hoy):
    """Devuelve (lo hallado, lo que no se ha podido mirar)."""
    base = f"https://pub.orcid.org/v3.0/{ORCID}/"
    partes = {
        "enlaces": lambda: enlaces(raiz),
        "ORCID": lambda: con_orcid(raiz, pedir(base + "works")["group"], pedir(base + "fundings")["group"], hoy),
        "OpenAlex": lambda: sin_apuntar(raiz, pedir(base + "works")["group"], pedir(
            f"https://api.openalex.org/works?filter=author.id:{OPENALEX},from_publication_date:{hoy.year - 1}-01-01"
            "&select=doi,title&per-page=200")["results"]),
        "Scholarly Index": scholarly,
        "OSF": osf,
        "fechas": lambda: caducidades(hoy),
        "obras sin datos": lambda: [f"ORCID tiene «{t}» sin autoría o sin DOI, y por eso no sale en la página"
                                    for t in datos["registros"]["orcid"]["pendientes"]
                                    if not any(montar.norma(t).startswith(montar.norma(x)) for x in datos["no_mostrar"])],
    }
    hallado, fallos = [], []
    for nombre, mirar in partes.items():
        try:
            hallado += mirar()
        except Exception as error:      # una fuente caída no impide mirar las demás
            fallos.append(f"{nombre}: sin mirar ({type(error).__name__}: {error})")
    return hallado, fallos


def main():
    fichero = AQUI / "estado.json"
    estado = json.loads(fichero.read_text(encoding="utf-8"))
    hoy = hoy_en_madrid()
    if "--ya" not in sys.argv[1:] and (hoy - date.fromisoformat(estado["revision"])).days < CADA:
        print(f"La última revisión es del {estado['revision']}: no toca")
        return
    datos = json.loads((AQUI / "datos.json").read_text(encoding="utf-8"))
    raiz = montar.Arbol(montar.montar((AQUI / "web" / "index.html").read_text(encoding="utf-8"), datos)).raiz
    hallado, fallos = revisar(raiz, datos, hoy)
    nuevo = [h for h in hallado if h not in estado["conocidas"]]
    # Lo que ha fallado hoy no se olvida: sigue contando como conocido hasta que se pueda volver a mirar.
    estado["conocidas"] = sorted(set(hallado) | (set(estado["conocidas"]) if fallos else set()))
    estado["revision"] = hoy.isoformat()
    fichero.write_text(json.dumps(estado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (AQUI / "revision.md").write_text("".join(f"- {h}\n" for h in nuevo), encoding="utf-8")
    informe = "### Revisión semanal\n\n" + "".join(
        f"- {'**Nuevo.** ' if h in nuevo else ''}{h}\n" for h in hallado) + "".join(f"- _{f}_\n" for f in fallos)
    print(informe)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as resumen:
            resumen.write(informe)


if __name__ == "__main__":
    main()
