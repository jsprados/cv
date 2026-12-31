"""Prueba: qué responde Scopus desde GitHub sin token institucional. No escribe nada ni enseña la clave."""
import json, os, time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

CLAVE, AUTOR = os.environ.get("SCOPUS_API_KEY", "").strip(), "6504753195"


def pedir(ruta):
    try:
        with urlopen(Request("https://api.elsevier.com/content/" + ruta, headers={"X-ELS-APIKey": CLAVE, "Accept": "application/json"}), timeout=60) as r:
            return r.status, json.load(r)
    except HTTPError as e:
        texto = e.read().decode("utf-8", "replace").replace(CLAVE, "***")
        return e.code, " ".join(texto.split())[:300]


if not CLAVE:
    raise SystemExit("El secreto SCOPUS_API_KEY no existe o está vacío")
estado, r = pedir(f"author/author_id/{AUTOR}?view=METRICS")
print("perfil de autor:", estado, r if estado != 200 else "responde")
if estado == 200:
    ficha = r["author-retrieval-response"][0]
    print("  ", ficha.get("h-index"), {c: v for c, v in ficha.get("coredata", {}).items() if "count" in c})
citas, inicio, total = {}, 0, 1
while inicio < total:
    estado, r = pedir(f"search/scopus?query=AU-ID({AUTOR})&count=25&start={inicio}")
    print("búsqueda:", estado, r if estado != 200 else "responde")
    if estado != 200:
        break
    r = r["search-results"]
    total = int(r["opensearch:totalResults"])
    citas.update({d["dc:identifier"]: d.get("citedby-count") for d in r["entry"] if "dc:identifier" in d})
    inicio += 25
    time.sleep(1)
if citas:
    n = sorted((int(c) for c in citas.values() if c is not None), reverse=True)
    print(f"documentos {len(citas)} de {total}, con citas leídas {len(n)}, citas {sum(n)}, h {sum(c >= i for i, c in enumerate(n, 1))}")

for nombre, ruta in {
    "búsqueda simple": "search/scopus?query=TITLE(sociology)&count=1",
    "búsqueda, vista STANDARD": f"search/scopus?query=AU-ID({AUTOR})&count=1&view=STANDARD",
    "búsqueda por ORCID": "search/scopus?query=ORCID(0000-0002-7419-3998)&count=1",
    "búsqueda por DOI": "search/scopus?query=DOI(10.1016/j.chb.2020.106589)&count=1",
    "ficha por DOI": "abstract/doi/10.1016/j.chb.2020.106589?view=META",
}.items():
    time.sleep(1)
    estado, r = pedir(ruta)
    print("variante,", nombre + ":", estado, r if estado != 200 else "responde")
