#!/usr/bin/env python3
"""Compara lo publicado en https://w3.ual.es/~jsprados/ con la copia maestra de web/.

Uso:  python3 comparar.py

Cada fichero queda en uno de estos estados:
  al día           el publicado es el de web/
  falta subirlo    no está, o es una versión anterior de este repositorio
  cambiado allí    no coincide con ninguna versión: alguien lo tocó en el servidor
  sin leer         la UAL no ha contestado; mañana será otro día
Solo «cambiado allí» va a avisos.md, con el que el flujo de GitHub abre una incidencia,
porque ese cambio se perdería en la próxima subida.
"""
import os
import subprocess
import time
from hashlib import sha256
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

DIRECCION = "https://w3.ual.es/~jsprados/"
AGENTE = "cv-jsprados/1.0 (+https://github.com/jsprados/cv)"
AQUI = Path(__file__).resolve().parent
NO_SE_SUBE = {"OFL.txt"}
PLAZO = 150     # segundos para toda la comparación: el servidor a veces corta la conexión


def huella(nombre, datos):
    """Identifica un contenido. En los textos no cuenta el fin de línea, que el FTP puede cambiar."""
    if nombre.endswith(".html"):
        datos = datos.removeprefix(b"\xef\xbb\xbf").replace(b"\r\n", b"\n").rstrip()
    return sha256(datos).hexdigest()


def leer(nombre, hasta):
    """Lo publicado, o None si no está. Insiste hasta que se acaba el plazo."""
    while True:
        try:
            with urlopen(Request(DIRECCION + nombre, headers={"User-Agent": AGENTE}), timeout=12) as respuesta:
                return respuesta.read()
        except HTTPError as error:
            if error.code == 404:
                return None
            fallo = error
        except OSError as error:
            fallo = error
        if time.monotonic() + 3 > hasta:
            raise fallo
        time.sleep(3)


def anteriores(nombre):
    """Huellas de todas las versiones de web/nombre que guarda git."""
    git = lambda *orden: subprocess.run(["git", *orden], cwd=AQUI, capture_output=True, check=True).stdout
    huellas = set()
    for version in git("log", "--format=%H", "--diff-filter=AM", "--", f"web/{nombre}").decode().split():
        huellas.add(huella(nombre, git("show", f"{version}:web/{nombre}")))
    return huellas


def estado(maestra, publicado, versiones):
    if publicado is None:
        return "falta subirlo"
    if publicado == maestra:
        return "al día"
    return "falta subirlo" if publicado in versiones else "cambiado allí"


def comparar():
    """Devuelve (fichero, estado) de cada fichero de web/."""
    filas, hasta = [], time.monotonic() + PLAZO
    for fichero in sorted((AQUI / "web").iterdir()):
        nombre = fichero.name
        if nombre in NO_SE_SUBE:
            continue
        try:
            publicado = leer("" if nombre == "index.html" else nombre, hasta)
        except OSError as error:    # HTTPError también lo es
            filas.append((nombre, f"sin leer ({type(error).__name__})"))
            continue
        suya = None if publicado is None else huella(nombre, publicado)
        filas.append((nombre, estado(huella(nombre, fichero.read_bytes()), suya, anteriores(nombre))))
    return filas


def main():
    filas = comparar()
    tabla = "| Fichero de web/ | En la UAL |\n|---|---|\n" + "".join(f"| {n} | {e} |\n" for n, e in filas)
    print(tabla)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as resumen:
            resumen.write(tabla)
    tocados = [n for n, e in filas if e == "cambiado allí"]
    if tocados:
        with open(AQUI / "avisos.md", "a", encoding="utf-8") as avisos:
            avisos.write(f"- {', '.join(tocados)}: lo publicado en la UAL no coincide con ninguna versión de este repositorio. "
                         "Si el cambio es tuyo, pásalo a la carpeta web antes de la próxima subida o se perderá.\n")


if __name__ == "__main__":
    main()
