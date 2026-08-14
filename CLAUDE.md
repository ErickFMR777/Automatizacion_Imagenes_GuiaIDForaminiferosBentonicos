# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

> El código, los comentarios y las salidas de este proyecto están en español. Mantener ese idioma al escribir o modificar código aquí.

## Qué es esto

Canalización (pipeline) de scripts Python que, partiendo de una lista de 321 géneros de foraminíferos bentónicos en un `.xlsx`, busca en repositorios abiertos una imagen de uso libre por género, verifica su licencia con evidencia probatoria y produce un Excel entregable más un PDF de documentación del proceso.

No hay sistema de compilación, ni gestor de dependencias, ni framework de pruebas. Cada `pasoN_*.py` es un ejecutable independiente que se lanza a mano y consume/actualiza el estado compartido en `salidas/`.

## Ejecución

```bash
python paso0_leer_lista.py          # cada paso se ejecuta por separado, en orden
python licencias.py                 # ÚNICA suite de pruebas: batería del clasificador
                                    # (sale 0 si pasa, 1 si falla)
```

Dependencias (instalar con pip, no hay requirements.txt): `requests`, `openpyxl`, `Pillow`, `reportlab`. Probado con Python 3.14.

Credencial del Smithsonian: variable de entorno `SI_API_KEY` o fichero `si_api_key.txt` (ya presente). Sin ella, `paso4_cosecha.py` omite esa fuente por completo — `DEMO_KEY` es inservible en la práctica.

Flags relevantes:

| Comando | Efecto |
| --- | --- |
| `python paso5_consolidar.py --sobrescribir` | fuerza la selección inicial aunque exista una curada (**ver aviso abajo**) |
| `python paso11_documentacion.py --igual` | genera el PDF aunque los informes de verificación estén desfasados |
| `python paso12_revision_visual.py descargar\|mosaicos\|candidatos <Genero>...` | subcomandos de revisión visual |
| `python paso18d_...`, `paso18e_...`, `paso19_...` con `--aplicar` | sin el flag solo simulan; con él escriben `elegidos.json` |
| `python paso5b_archivar.py --solo-consulta` | consulta Wayback sin pedir archivado |
| `python paso18b_reparar_smithsonian.py --recopia` | fuerza reobtención de las copias archivadas |

## Arquitectura

### Módulos base (no son pasos)

- **`forams_util.py`** — `get_json()`: GET con caché en disco (`salidas/cache/<espacio>/<sha1>.json`), backoff exponencial, respeto de `Retry-After`. **Nunca lanza excepción**: registra en `salidas/errores.log` y devuelve `None`. El parámetro `estado` distingue `cache` / `ok` / `vacio` (404, el recurso no existe) / `fallo` (red o HTTP, no se sabe). Esa distinción es estructural: tratar un timeout como ausencia inventa huecos de cobertura falsos, y `paso4_cosecha.trabajar_fuente()` se apoya en `hubo_fallos()` para no dejar marca de "hecho" sobre una consulta que nunca llegó a hacerse.
- **`fuentes.py`** — un adaptador por repositorio en `ADAPTADORES`: `idigbio`, `gbif`, `commons`, `zenodo`, `europepmc`, `smithsonian` (más `pangaea`, no registrado). Todos devuelven listas de dicts creados con `nuevo_candidato()` y evaluados con `evaluar()`. El mapa de campos de licencia procede de lo comprobado en el PASO 2, no de la documentación de las APIs (p. ej. en Smithsonian la licencia de la imagen es `media[].usage.access`, nunca `metadata_usage.access`, que es la de los metadatos).
- **`licencias.py`** — `clasificar(*textos)` devuelve `estado` ∈ `libre` / `nc` / `rechazada` / `dudosa`. Analiza la **cadena completa de modificadores** (`by-nc-nd`), no por negaciones puntuales; el regex heredado dejaba pasar ND como si fuera CC BY. Recortar una lámina es obra derivada, así que ND se rechaza siempre. `BATERIA` y `BATERIA_PRECEDENCIA` son las pruebas de regresión.
- **`filtros.py`** — `detectar_nivel()` (1 = MEB, 2 = óptica, 3 = ilustración histórica; ante duda, 2), `evaluar_calidad()` (descarta portaobjetos, rótulos, ejemplares metalizados, ancho < 600 px), `evaluar_terceros()` (una figura dentro de un artículo CC BY puede ser material reproducido de otro autor) y `evaluar_procedencia_commons()`.

### Estado compartido en `salidas/`

- **`elegidos.json`** — la selección vigente, un candidato por género. Es el eje: casi todos los pasos ≥ 5 lo leen y varios lo reescriben.
- `generos.csv` (paso 0), `alias_taxonomicos.csv` (paso 1, nombres bajo los que buscar), `candidatos/{fuente}.jsonl` (cosecha bruta, reanudable), `evidencia/{genero}.json` (respuesta cruda de la API + copia del candidato), `evidencia_paginas/{genero}.html.gz` (captura de la página fuente con SHA-256), `urls_verificadas.json`, `huellas_imagen.json` (dHash), `snapshots.json`.
- Entregables: `Foraminiferos_imagenes_uso_libre.xlsx`, `descartadas_NC.xlsx`, `dudosas.xlsx`, `informe_cobertura.md`, `Documentacion_proceso.pdf`.

- **Figuras compuestas** (PASO 21): una entrada de `elegidos.json` puede llevar `paneles: [...]`, una lista de candidatos completos con `etiqueta` (a, b, c…). El panel `a` **duplica la imagen principal**, de modo que todo paso que lea solo los campos de nivel superior sigue funcionando sin cambios. Campos asociados: `vistas_requeridas`, `vistas_clase`, `vistas_estado`, `nota_vistas`.

**`exclusiones_visuales.json`** vive en la raíz, no en `salidas/`: es entrada curada a mano, no salida generada. Claves: `por_genero` / `por_url` (imágenes descartadas al mirarlas), `forzados` (elección fijada a mano cuando el orden automático no puede distinguir lo que sí distingue el ojo), `sin_imagen_aceptable` (géneros vetados), `fuentes_excluidas` (p. ej. Europe PMC: la licencia es del artículo, no de la figura).

### Orden de la canalización

`paso11_documentacion.py:34` mantiene la lista canónica de módulos y genera el PDF a partir de los docstrings de cada uno — **el docstring de un módulo es documentación publicada**, no una nota interna.

Flujo general: 0 (lista) → 1 (WoRMS) → 2/2b (validar APIs) → 3 (prueba) → 4/4b (cosecha) → 5 (consolidar) → 5b/5c (evidencia) → 5d (taxón) → 5e (unicidad) → 6 (rescate histórico) → 7 (entregables) → 8 (auditoría) → 9 (reparaciones) → 10 (interventoría) → 12–22 (controles y correcciones posteriores).

## Reglas que hay que respetar

**No ejecutar `paso5_consolidar.py` sobre un proyecto ya depurado.** Hace la selección *inicial* por orden automático y desconoce exclusiones visuales, elecciones forzadas y fuentes descartadas. Para reasignar conservando la curación: `python paso5e_unicidad.py`. El propio script se detiene si detecta selección curada.

**Tras cualquier corrección de la selección, ejecutar `paso18c_sincronizar_evidencia.py`.** Los `evidencia/{genero}.json` guardan una copia del candidato que queda desfasada cuando otro paso cambia un enlace, y la evidencia pasa a documentar una fila inexistente. Ya ocurrió con 50 comprobantes.

**Nunca modificar el campo `_crudo` de la evidencia.** Es la prueba primaria: debe conservar exactamente lo que devolvió el servidor el día de la consulta. Cuando el paso 18e cambió la fuente, guardó el registro anterior como `_crudo_smithsonian` en vez de sobrescribirlo.

**Orden tras la depuración:** `paso5e → paso5d → paso5c → paso7 → paso11`, y luego los controles (`paso8`, `paso10`, `paso15`, `paso17`, `paso18`). `paso11` se niega a generar el PDF si los informes de verificación son anteriores a `elegidos.json`.

**Tras `paso21`, NO ejecutar `paso5e`.** La corrección de vistas es una selección curada que `paso5e` desconoce: recalcularía el emparejamiento y la desharía. La cadena correcta después de `paso21 --aplicar` es `paso22 → paso5d → paso5c → paso7 → controles → paso11`.

**Las miniaturas se cachean por URL, no por género.** `salidas/revision_visual/miniaturas/{genero}.jpg` sobrevive a un cambio de imagen, y usarla como caché hace medir la fotografía antigua (ya produjo un informe que daba por insuficientes géneros ya corregidos). `paso20` indexa por `sha1(url)` en `salidas/vistas/miniaturas_candidatas/`.

**Un panel nuevo tiene que ser otra fotografía y del mismo género.** El NMNH publica la misma imagen en iDigBio y en el Smithsonian con URL distinta: sin comprobar la huella perceptual (`paso13.dhash`, umbral 16) una «composición» resulta ser la misma vista repetida — pasó en 26 de 76 pares. Y la etiqueta del ejemplar puede ser de otro género (*Rotaliammina* con un panel `Tiphotrocha concava`): se compara contra el género y sus sinónimos de WoRMS.

**La etiqueta del museo no es la combinación vigente.** «Truncatulina lobatula» es un nombre correcto, pero su género es *Truncatulina*: presentarlo como la especie de la figura de *Lobatula* es un error taxonómico (WoRMS lo da `unaccepted`, vigente *Lobatula lobatula* (Walker & Jacob, 1798)). `paso23` da las dos cosas en columnas separadas y **nunca resuelve el epíteto de una variedad como si fuera especie**: «Truncatulina lobatula var. ornata» no está en WoRMS pero «Truncatulina ornata» sí, y es otro taxón (→ *Planulina ornata*). Si la combinación vigente cae fuera del género ilustrado, la celda no se sobrescribe: se marca `revisar_otro_genero`, porque eso es un problema de elección de imagen y lo decide `paso15`.

**La especie debe tener nombre aceptado y ser del género** (`paso24`). El género es la primera palabra del binomio. Se aceptan las recombinaciones que caen dentro (*Truncatulina lobatula* → *Lobatula lobatula*) y se rechaza lo que hoy está en otro género aunque la etiqueta empiece bien (*Bigenerina arenacea* → *Vulvulina arenacea*). Cuando el género de la etiqueta es **sinónimo** del de la lista, se entrega el nombre real y se declara la sinonimia: no se fabrica la combinación, porque «*Eponidella venezuelanum*» no es un nombre publicado.

**Si `paso7` falla, parar la cadena.** El `.xlsx` se bloquea cuando está abierto en Excel o mientras OneDrive lo sincroniza, y `paso7` muere con `PermissionError`. Seguir adelante hace que `paso8` y `paso10` —que reconstruyen desde el Excel— comparen la selección nueva contra el entregable viejo: ocho fallos inventados que no son de datos. Comprobar la fecha del `.xlsx` frente a la de `elegidos.json` antes de creerse un informe de control.

**Comprobar al elegir no basta: hay que volver a comprobar al final.** `paso5d` reescribe `especie` y `paso18b/d/e` cambian el portal de la imagen, así que una fila válida al elegirse deja de serlo después. `paso24` se ejecuta en bucle sobre el estado final hasta que nada incumple, y **otra vez después del traslado a iDigBio**.

**Juzgar el nombre que se ENTREGA, no el mejor del registro.** `paso15.binomio()` rastrea título, especie y descripción y prefiere el que ya es del género; usarlo como filtro daba por buenas fichas cuya celda «Especie» mostraba otra cosa (*Eponidella* entregando «Paranonion venezuelanum»).

**Un comprobante puede archivar la respuesta equivocada.** `paso5c` llegó a guardar como endpoint de licencia la respuesta del servicio de disponibilidad de Wayback (`{status,responseCode,response}`) en 11 fichas: el PASO 17 las daba por `NO_ASOCIADA` con la licencia perfectamente declarada. Hay guarda (`es_respuesta_de_wayback`). Verificar también que el SHA-256 del fichero capturado coincide con el del índice: 9 páginas quedaron desfasadas respecto a él tras cambiar de portal.

**Un HTTP 200 puede ser una página de bloqueo.** Zenodo sirve un interstitial de ~580 bytes («Checking your browser») con código 200; archivarlo como si fuera la ficha hace concluir que el registro no declara su licencia — 59 filas dadas por defectuosas sin serlo. `paso5c.es_reto_antibot()` lo detecta y lo usan también `paso18` y la captura.

**Medir para decidir, no para entregar.** `paso20.url_para_medir()` pide derivadas de 700 px (`h=`, `deliveryService&max=`, IIIF `!700,700`) para contar paneles: el TIFF maestro son decenas de MB y más de tres horas para 1081 candidatas. La URL del entregable sigue siendo la original a resolución completa.

**Auditoría ≠ interventoría, y es a propósito.** `paso8` comprueba el Excel contra las mismas estructuras que lo generaron (hereda cualquier supuesto erróneo). `paso10` lo reconstruye desde cero y desde fuentes ajenas al proceso: relee el `.xlsx` original del autor, relee la licencia de la respuesta cruda, descarga la imagen y la comprueba por *magic bytes* y dimensiones reales, abre la página capturada. Reporta discrepancias; no corrige nada.

**Todo paso de red debe ser reanudable e idempotente.** La caché de `get_json()`, los `.jsonl` por fuente y los `ya_hechos()` existen para que reejecutar no cueste red ni duplique trabajo. Al añadir un paso, seguir el mismo patrón (y ojo: `paso6` tuvo un fallo real por abrir su salida en modo `"w"`).

**Verificar lo que se afirma, con la prueba que corresponde.** Es el criterio recurrente del proyecto: que una cadena `CC BY` aparezca en una respuesta no prueba que ampare a esa figura (paso 17: licencia y URL en el *mismo* objeto); que la API declare la licencia no prueba que un editor la lea al abrir el enlace (paso 18: patrón visible en el HTML y **fuera** de URLs, arks y hashes); que el nombre del género aparezca en la ficha no prueba que la foto sea de ese género (paso 15: resolver el binomio del espécimen en WoRMS); comparar URLs no detecta la misma foto servida por dos repositorios (paso 13: dHash perceptual).

**La unidad documentada es la IMAGEN, no la fila.** Un género con figura compuesta publica dos o tres fotografías distintas y cada una necesita enlace, página donde se lee su licencia, licencia y texto de atribución propios: acreditar solo la principal deja las demás sin atribución, que es lo que CC BY prohíbe. En la hoja «Resultados» eso son las columnas `Panel b … Panel e` (el panel `a` es la imagen principal y ya ocupa D y E); en la hoja «Paneles», una fila por panel.

**El género puede ser homónimo de otro reino.** *Saccorhiza* es un foraminífero **y** un alga parda; *Stetsonia*, un foraminífero **y** un cactus argentino. `paso15.genero_valido_de()` tenía `[r for r in d if phylum == "Foraminifera"] or d`: ese `or d` aceptaba los registros de cualquier grupo cuando ninguno era foraminífero, y coló la ficha del alga (y su mapa de distribución) como si fuera del género. Ahora devuelve estado `otro_phylum` y `paso20.pertenece_al_genero()` lo rechaza **antes** de la rama final — esa rama admite lo no resoluble si la etiqueta empieza por el género, y un homónimo siempre cumple eso. WoRMS no cubre plantas terrestres, así que el cactus solo lo caza el ojo: **de un género con material de fuentes que no son colecciones de museo, mirar las imágenes**.

**El panel `a` tiene que seguir a su fila, campo por campo.** Se desincroniza cuando otro paso cambia el enlace de la fila y no toca la lista de paneles: *Bolivinella* y *Candeina* conservaban en su `a` el ark del Smithsonian anterior al traslado a iDigBio (paso 18e), así que la hoja «Paneles» entregaba una página que **no acredita la licencia** mientras la fila daba la buena. `paso28 podar` lo resincroniza y `paso27` lo comprueba. Es el mismo desfase que el paso 18c corrige en la evidencia.

**Un 429 no es una página caída, es «vas demasiado rápido».** Zenodo limita por tasa: comprobar sus fichas en paralelo devolvía 55 páginas vivas como defectuosas, y una sola ronda de reintento dejaba 8. `paso27` reintenta en serie en rondas con pausa creciente (3 s, 8 s, 15 s). Misma distinción que `get_json()` entre `vacio` y `fallo`.

**La celda de estado responde por la página que se ENTREGA.** «¿La licencia se lee en esa página?» tomaba el veredicto del paso 22, que juzga la ficha del repositorio; cuando lo entregado es la copia archivada, esa celda decía «ausente» junto a un enlace donde la licencia sí se lee. Ver `paso7._texto_visible()`.

**Composición y alternativa no son lo mismo** (campo `rol` del panel). `composicion` = paneles del paso 21, que se publican **juntos** para reunir las vistas y hay que acreditar todos. `alternativa` = opciones del paso 28, de las que se publica **una**; llevan su atribución propia por si son la elegida, pero no entran en el bloque de atribución de la figura (`paso7._composicion()`), porque acreditar una foto que no se publica es tan incorrecto como omitir la que sí. Verificarlas, en cambio, es idéntico: paso 22 y paso 27 no distinguen roles.

**Una celda de Excel admite un solo hipervínculo.** Por eso los paneles no pueden vivir amontonados en una celda (`a) url | b) url`): así no hay forma de pulsar ninguno. Una URL por celda. `paso7._enlazar()` enlaza la celda que **empieza** por una URL y a esa URL; las que solo mencionan enlaces dentro de un texto (atribución, observaciones) se dejan planas, porque un enlace que lleva a otro sitio del que aparenta es peor que no tenerlo.

**Los anchos de columna van por nombre, no por posición** (`paso7._ANCHO`). La lista posicional había que reordenarla a mano en cada cambio de columna y el descuadre no se nota hasta abrir el fichero. Por lo mismo, la fila sin imagen se rellena por `_COLUMNAS_BASE.index(...)`, no contando huecos.

**«Dominio público» no es universal.** El entregable se publica en Colombia (vida + 80 años, Ley 23 de 1982 art. 21), no en EE. UU. Ver `paso19_jurisdiccion.py`: CC0 es renuncia expresa del titular y vale en cualquier jurisdicción; 17 USC 105 (obras del gobierno federal estadounidense) no.

## Convenciones de código

- Identificadores, comentarios y docstrings **sin tildes**; el texto dirigido al usuario (mensajes, columnas del Excel, motivos de descarte) **con tildes**.
- Los CSV se escriben con `encoding="utf-8-sig"` (Excel en Windows); los JSON con `ensure_ascii=False`.
- Escritura atómica donde importa: fichero `.tmp` + `os.replace()` (ver `forams_util._guardar_cache`).
- Los comentarios explican **por qué**, casi siempre citando el caso real que motivó la decisión (un género concreto, un número de catálogo, una medición). Al modificar código aquí, mantener ese registro en vez de borrarlo.
