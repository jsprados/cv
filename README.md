# Cifras del CV de Juan Sebastián Fernández-Prados

La tabla de indicadores de <https://w3.ual.es/~jsprados/> lee sus cifras de [`datos.json`](https://jsprados.github.io/cv/datos.json), que se publica desde aquí. Así se renueva sin subir la página por FTP.

## Quién renueva cada fila

| Fuente | Cómo | Cada cuánto |
|---|---|---|
| OpenAlex | `actualizar.py`, con su API pública | Un día |
| scite | `actualizar.py`: suma los recuentos públicos de menciones de los DOI que hay en ORCID | Siete días |
| Google Scholar | A mano. A un programa le pide demostrar que no es un robot | Cuando el titular quiera |
| ResearchGate | A mano. Sus [condiciones](https://www.researchgate.net/terms-of-service) no permiten leerlo con programas, robots ni extensiones del navegador | Cuando el titular quiera |
| Web of Science y Scopus | A mano | Cuando el titular quiera |

Cada fila lleva la fecha de su lectura. Una cifra más antigua que su fila lleva además la suya, en `fechas`.

## Cambiar una cifra a mano

1. Abre [`datos.json`](datos.json) y pulsa el lápiz.
2. Cambia las cifras, sin puntos de millar, y la `fecha`, con la forma `2026-12-25`.
3. Guarda con «Commit changes». En unos minutos está en la web.

`documentos`, `citas`, `h` y `otros` son las columnas de la tabla. En `otros` va, por fuente: registros totales (Web of Science), documentos citantes (Scopus), índice i10 (Google Scholar y OpenAlex), lecturas (ResearchGate) y menciones hechas (scite).

## Qué pasa si algo falla

- Si una cifra cambia más de lo normal, no se publica: se queda la anterior y se abre una incidencia en este repositorio, asignada al titular. Lo mismo si la renovación falla.
- Si `datos.json` está mal escrito, `pruebas.py` detiene la publicación.
- Si la página no puede leer `datos.json`, enseña las cifras que lleva escritas desde la última subida.
- La página recibe solo números y fechas, y los escribe como texto. Nada de lo que haya aquí puede ejecutar código en ella.

## Ficheros

- `datos.json`: las cifras.
- `actualizar.py` y `pruebas.py`: el programa y sus comprobaciones. Solo usan la biblioteca estándar de Python.
- `bloque.html`: el fragmento que va en la página, justo antes de `</body>`.
- `.github/workflows/actualizar.yml`: el horario y la publicación. Para pararlo: Actions, «Renovar los datos», «Disable workflow».
