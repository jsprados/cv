#!/usr/bin/env python3
"""Renueva en datos.json las fuentes que ofrecen una API pública: OpenAlex y scite.

Uso:  python3 actualizar.py [--aceptar]

Una cifra que cambia más de lo normal no se publica: se queda la anterior y el motivo
va a avisos.md, con el que el flujo de GitHub abre una incidencia. Con --aceptar se
publica igualmente, después de haberla comprobado en la fuente.

No lee Google Scholar (a un programa le pide demostrar que no es un robot) ni
ResearchGate (sus condiciones lo prohíben). Esas filas no se tocan aquí: solo avisa
cuando llevan demasiado tiempo sin cambiarse a mano.
"""
import json
import sys
import time
from datetime import date, datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ORCID = "0000-0002-7419-3998"
OPENALEX = "A5086168356"
AGENTE = "cv-jsprados/1.0 (+https://github.com/jsprados/cv)"
AQUI = Path(__file__).resolve().parent

CADA = {"openalex": 1, "scite": 7}        # días entre lecturas
ALERTA = {"openalex": 10, "scite": 21}    # días sin lectura a partir de los que se avisa
A_MANO = 45                               # lo mismo, para las fuentes que se cambian a mano
# Cambio normal entre dos lecturas: mínimo = previo * baja - resta; máximo = previo * sube + suma
MARGEN = {
    "documentos": (0.85, 0, 1.20, 10),
    "citas": (0.95, 0, 1.10, 25),
    "h": (1, 1, 1, 2),
    "otros": (1, 3, 1, 5),
}


def pedir(url, cuerpo=None):
    """Devuelve el JSON de una API. Repite dos veces los fallos pasajeros; el resto sale tal cual."""
    cabeceras = {"User-Agent": AGENTE, "Accept": "application/json"}
    datos = None
    if cuerpo is not None:
        cabeceras["Content-Type"] = "application/json"
        datos = json.dumps(cuerpo).encode()
    for intento in range(3):
        try:
            with urlopen(Request(url, data=datos, headers=cabeceras), timeout=60) as respuesta:
                return json.load(respuesta)
        except HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or intento == 2:
                raise
            pausa = error.headers.get("Retry-After") or ""
            time.sleep(min(int(pausa), 60) if pausa.isdigit() else 5 * 3 ** intento)
        except (URLError, TimeoutError):
            if intento == 2:
                raise
            time.sleep(5 * 3 ** intento)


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


def dois_de_orcid():
    """DOI propios de las obras públicas de ORCID; no los del libro o la revista que las contiene."""
    grupos = pedir(f"https://pub.orcid.org/v3.0/{ORCID}/works")["group"]
    dois = set()
    for grupo in grupos:
        for obra in grupo["work-summary"]:
            for ident in (obra.get("external-ids") or {}).get("external-id", []):
                if ident["external-id-type"] == "doi" and ident["external-id-relationship"] == "self":
                    doi = ident["external-id-value"].strip().lower()
                    dois.add(doi.split("doi.org/")[-1])
    if not dois:
        raise ValueError("ORCID no devuelve ningún DOI")
    return sorted(dois)


def leer_scite():
    """Menciones recibidas: la suma de los recuentos públicos de scite para esos DOI."""
    dois = dois_de_orcid()
    return {"citas": sum(pedir("https://api.scite.ai/tallies/aggregate", dois[i:i + 100])["total"]
                         for i in range(0, len(dois), 100))}


LECTORES = {"openalex": leer_openalex, "scite": leer_scite}


def cambios_raros(antes, ahora):
    """Lista de cifras que no son un recuento o que se salen de su margen."""
    raros = []
    for campo, valor in ahora.items():
        previo = antes.get(campo)
        if type(valor) is not int or valor < 0:
            raros.append(f"{campo}: {valor!r} no es un recuento")
        elif previo is not None:
            baja, resta, sube, suma = MARGEN[campo]
            if not previo * baja - resta <= valor <= previo * sube + suma:
                raros.append(f"{campo}: de {previo} a {valor}")
    return raros


def renovar(datos, hoy, lectores=None, aceptar=False):
    """Cambia «datos» con lo que toque leer hoy. Devuelve (lo hecho, los avisos)."""
    hecho, avisos = [], []
    for fuente, leer in (lectores or LECTORES).items():
        ficha = datos["indicadores"][fuente]
        dias = (hoy - date.fromisoformat(ficha["fecha"])).days
        if dias < CADA[fuente]:
            hecho.append(f"{fuente}: leída hace {dias} días, no toca")
            continue
        try:
            ahora = leer()
        except Exception as error:  # cualquier fallo de la fuente deja la cifra anterior, y se cuenta
            texto = f"{fuente}: sin lectura ({type(error).__name__}: {error}); sigue la del {ficha['fecha']}"
            (avisos if dias >= ALERTA[fuente] else hecho).append(texto)
            continue
        raros = [] if aceptar else cambios_raros(ficha, ahora)
        if raros:
            avisos.append(f"{fuente}: cambio fuera de lo normal ({'; '.join(raros)}); sigue la cifra del {ficha['fecha']}. "
                          "Si la nueva es correcta: Actions, «Renovar los datos», Run workflow, con la casilla marcada.")
            continue
        # Las cifras que esta lectura no trae conservan su propia fecha.
        fechas = dict(ficha.get("fechas", {}))
        for campo in MARGEN:
            if campo in ahora:
                fechas.pop(campo, None)
            elif ficha.get(campo) is not None:
                fechas.setdefault(campo, ficha["fecha"])
        antes = {c: ficha[c] for c in ahora}
        ficha.update(ahora, fecha=hoy.isoformat())
        ficha.pop("fechas", None)
        if fechas:
            ficha["fechas"] = fechas
        hecho.append(f"{fuente}: " + ", ".join(
            f"{c} {ahora[c]}" + ("" if antes[c] == ahora[c] else f" (antes, {antes[c]})") for c in ahora))
    return hecho, avisos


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
    hoy = datetime.now(ZoneInfo("Europe/Madrid")).date()
    hecho, avisos = renovar(datos, hoy, aceptar="--aceptar" in sys.argv[1:])
    avisos += atrasadas(datos, hoy)
    fichero.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (AQUI / "avisos.md").write_text("".join(f"- {a}\n" for a in avisos), encoding="utf-8")
    print("\n".join(hecho + [f"AVISO, {a}" for a in avisos]))


if __name__ == "__main__":
    main()
