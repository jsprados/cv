# La página del CV de Juan Sebastián Fernández-Prados

Copia maestra de <https://w3.ual.es/~jsprados/> y de los programas que la mantienen al día.

## Cómo funciona

1. Cada día, un programa lee las fuentes públicas y guarda lo leído en [`datos.json`](datos.json).
2. Otro escribe esos datos en la página, en las dos lenguas, y la comprueba. Si pasa las pruebas, la publica en [la copia maestra](https://jsprados.github.io/cv/vista/). Si no, sigue la anterior y se abre una incidencia.
3. Al abrirse, la página de la UAL pide la copia maestra y cambia los trozos que sean distintos. Si GitHub no contesta, enseña lo que lleva escrito.

**Lo que se guarda en la rama `main` sale en la web de la UAL en unos minutos, sin FTP.** Quien pueda escribir en este repositorio puede cambiar lo que dice la página. No puede hacer que ejecute código: de la copia maestra solo se toman textos, tablas, enlaces seguros y estilos.

## Lo que se renueva solo

| Qué | De dónde | Cada cuánto |
|---|---|---|
| Fila de OpenAlex | API de OpenAlex | Un día |
| «Otros trabajos recientes», número de obras y revisiones | Registro público de ORCID. Lo que llega allí solo se lee en Crossref | Un día |
| Última edición de ase.es, ciberactivismo.es, ciudadaniaalgoritmica.es y atlasalmeria.es | Sus canales RSS y Zenodo | Un día |
| Filas de Semantic Scholar y de scite | Sus API. En scite se suman los DOI que hay en ORCID | Siete días |
| Fila de Google Scholar | [SerpApi](https://serpapi.com/google-scholar-author-api), un servicio ajeno a Google, con la clave del secreto `SERPAPI_KEY` | Siete días |
| Citas de cada publicación | API de OpenAlex | Siete días |
| Trabajos y descargas en RiUAL, y enlace «Texto en abierto» donde falte | API de RiUAL | Siete días |
| Datos abiertos, y presentaciones con DOI del último año | DataCite y Mendeley Data | Siete días |
| Rótulos «Concedido», «En curso» y «Nuevo», y aviso de cifra antigua | La fecha del día | Al abrir la página |
| [Canal RSS](https://jsprados.github.io/cv/novedades.xml) | Los trabajos y los datos de arriba | Un día |

Una cifra que cambia más de lo normal no se publica: se queda la anterior y se abre una incidencia. Un trabajo nuevo sale solo y también se avisa, por si hay que quitarlo.

## Lo que se cambia a mano

| Qué | Por qué | Dónde |
|---|---|---|
| ResearchGate | Sus [condiciones](https://www.researchgate.net/terms-of-service) no permiten leerlo con programas | `indicadores.researchgate`, en `datos.json` |
| Google Scholar, solo si se quita el secreto `SERPAPI_KEY` | No tiene API propia | `indicadores.scholar` |
| Web of Science y Scopus | Piden sesión o clave | `indicadores.wos` e `indicadores.scopus` |
| Totales de artículos, libros, capítulos, comunicaciones, proyectos y contratos | Salen del historial académico | `produccion` |
| Trabajos que no deben salir | Lo decide el titular | `no_mostrar`: el DOI o el principio del título |
| Los textos | Los escribe el titular | [`web/index.html`](web/index.html) |

Para cambiar algo: abre el fichero en GitHub, pulsa el lápiz, cámbialo y guarda con «Commit changes». Las cifras van sin puntos de millar, y la `fecha`, con la forma `2026-12-25`. Si una fila pasa de 45 días, la página dice cuántos tiene y aquí se abre una incidencia.

En `otros` va, por fuente: registros totales (Web of Science), documentos citantes (Scopus), índice i10 (Google Scholar y OpenAlex), lecturas (ResearchGate), citas influyentes (Semantic Scholar) y menciones de apoyo (scite).

En `web/index.html` cada texto va en español y en inglés, uno al lado del otro. Lo que lleva `data-cifra`, `data-dia`, `data-citas` o `data-lista` lo escribe el programa: no se toca. La versión inglesa se genera sola al publicar.

## La revisión semanal

`vigilar.py` mira una vez por semana los enlaces de la página, lo que no coincide con ORCID (trabajos y proyectos), lo que OpenAlex atribuye al titular y no está en ORCID, las cifras de Scholarly Index, si OSF tiene ya algo público, y lo que está a punto de caducar. Solo abre una incidencia cuando hay algo que no estaba la vez anterior. El informe completo está en Actions, al final de cada ejecución.

## Subir la página a la UAL

Hace falta solo cuando cambian los programas de la página, sus imágenes o sus tipografías, o para que la copia escrita allí no se quede vieja. Los textos y las cifras no lo necesitan.

1. En un ordenador con Python: `python3 montar.py`, que pone en `web/` los datos del día y genera la versión inglesa.
2. Sube a la carpeta `WWW` los ficheros de `web/`, con `index.html` e `index-en.html` los últimos. `OFL.txt`, la licencia de las tipografías, no hace falta.

Cada día, `comparar.py` mira si lo publicado es lo de `web/` y lo cuenta en Actions. Si alguien ha tocado un fichero en el servidor, abre una incidencia. Cuando cambia lo publicado, avisa a los buscadores por [IndexNow](https://www.indexnow.org/) con la clave del fichero `.txt` de `web/`.

## Ficheros

- `web/`: la página. `web/index-en.html` no se edita.
- `web/icono.svg` es el original de `web/favicon.ico` y de `web/apple-touch-icon.png`. El botón de fondo claro u oscuro va en la cabecera de `web/index.html`, y lo elegido se guarda solo en el navegador de quien lee. Los iconos y el botón no viajan desde la copia maestra: hay que subirlos a la UAL.
- `datos.json`: lo leído en las fuentes y lo que se cambia a mano. `estado.json`: lo que recuerdan `vigilar.py` y `comparar.py`.
- `actualizar.py` lee las fuentes; `montar.py` escribe los datos en la página; `ingles.py` genera la inglesa; `vigilar.py` y `comparar.py` revisan.
- `pruebas.py` y `pruebas_web.py`: sus comprobaciones. Nada necesita más que la biblioteca estándar de Python.
- `index.html`: lo que se ve en <https://jsprados.github.io/cv/>, que lleva a la página.
- `.github/workflows/actualizar.yml`: el horario y la publicación. Para pararlo: Actions, «Renovar la página», «Disable workflow».
