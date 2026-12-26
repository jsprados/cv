# La página y las cifras del CV de Juan Sebastián Fernández-Prados

Aquí están la copia maestra de <https://w3.ual.es/~jsprados/> y las cifras que esa página lee al abrirse, [`datos.json`](https://jsprados.github.io/cv/datos.json). Las cifras se renuevan sin tocar la web. La página se cambia aquí y se sube por FTP.

## La página

- **`web/index.html`** es la única copia que se edita. Lleva los textos en español y en inglés.
- **`web/index-en.html`** es la versión inglesa. No se edita: la escribe `python3 ingles.py` a partir de la anterior.
- **[Vista previa](https://jsprados.github.io/cv/vista/)**: cómo quedará, antes de subirla. No sale en los buscadores ni cuenta visitas.

Para publicar un cambio, sube por FTP a la carpeta `WWW` de la UAL los ficheros de `web/` que hayan cambiado, y deja los `index` para el final. `OFL.txt`, la licencia de las tipografías, no hace falta subirlo.

Cada día, `comparar.py` mira si lo publicado es lo de `web/`. El resultado sale en Actions, al final de cada ejecución. Si alguien ha tocado un fichero en el servidor, abre una incidencia, porque ese cambio se perdería en la próxima subida.

## Las cifras

| Fuente | Cómo | Cada cuánto |
|---|---|---|
| OpenAlex | `actualizar.py`, con su API pública | Un día |
| scite | `actualizar.py`: suma los recuentos públicos de menciones de los DOI que hay en ORCID | Siete días |
| Google Scholar | A mano. A un programa le pide demostrar que no es un robot | Cuando el titular quiera |
| ResearchGate | A mano. Sus [condiciones](https://www.researchgate.net/terms-of-service) no permiten leerlo con programas, robots ni extensiones del navegador | Cuando el titular quiera |
| Web of Science y Scopus | A mano | Cuando el titular quiera |
| Totales (`produccion`) | A mano, con el historial académico delante | Cuando cambie el historial |

Cada fila lleva la fecha de su lectura. Una cifra más antigua que su fila lleva además la suya, en `fechas`. Si una fila pasa de 45 días, la página dice cuántos tiene y aquí se abre una incidencia.

### Cambiar una cifra a mano

1. Abre [`datos.json`](datos.json) y pulsa el lápiz.
2. Cambia las cifras, sin puntos de millar, y la `fecha`, con la forma `2026-12-25`.
3. Guarda con «Commit changes». En unos minutos está en la web.

`documentos`, `citas`, `h` y `otros` son las columnas de la tabla. En `otros` va, por fuente: registros totales (Web of Science), documentos citantes (Scopus), índice i10 (Google Scholar y OpenAlex), lecturas (ResearchGate) y menciones hechas (scite).

## Qué pasa si algo falla

- Si una cifra cambia más de lo normal, no se publica: se queda la anterior y se abre una incidencia en este repositorio, asignada al titular. Lo mismo si la renovación falla.
- Si `datos.json` está mal escrito, `pruebas.py` detiene la publicación.
- Si en `web/` falta un texto contrastado, se rompe un enlace o aparece un servicio ajeno, `pruebas_web.py` lo dice al guardar.
- Si la página no puede leer `datos.json`, enseña las cifras que lleva escritas desde la última subida.
- La página recibe solo números y fechas, y los escribe como texto. Nada de lo que haya en `datos.json` puede ejecutar código en ella.

## Ficheros

- `datos.json`: las cifras.
- `web/`: la página, tal como se sube.
- `bloque.html`: el fragmento que renueva las cifras. Va en la página justo antes de `</body>`; si cambia, cambia en los dos sitios.
- `actualizar.py`, `comparar.py` e `ingles.py`: los programas. `pruebas.py` y `pruebas_web.py`: sus comprobaciones. Solo usan la biblioteca estándar de Python.
- `index.html`: lo que se ve en <https://jsprados.github.io/cv/>, que lleva a la página.
- `.github/workflows/actualizar.yml`: el horario y la publicación. Para pararlo: Actions, «Renovar los datos», «Disable workflow».
