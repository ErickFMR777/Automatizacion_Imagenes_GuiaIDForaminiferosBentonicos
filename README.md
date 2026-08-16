# Imágenes de uso libre para una guía de foraminíferos bentónicos

Canalización de scripts en Python que, partiendo de una lista de **321 géneros
de foraminíferos bentónicos**, busca en repositorios abiertos fotografías con
licencia libre, **verifica cada licencia con evidencia probatoria** y produce un
Excel entregable más un PDF que documenta el proceso.

El resultado son **1.033 imágenes** verificadas para 271 géneros, con hasta
cinco opciones por género para poder elegir la mejor al ilustrar.

Lo que distingue a este trabajo no es la lista de enlaces, sino que **cada
licencia queda probada**: se conserva la respuesta cruda de la API y el HTML
íntegro de la página fuente, con su huella SHA-256 y su marca de tiempo, de
modo que dentro de años se pueda demostrar qué decía esa página el día en que
se descargó la imagen —aunque para entonces el enlace haya muerto. Son 321
respuestas crudas y 1.100 capturas selladas. Ver
[Que la licencia decía eso](#que-la-licencia-decía-eso-y-poder-demostrarlo-años-después).

## Qué hay aquí

| Entregable | Contenido |
| --- | --- |
| `salidas/Foraminiferos_imagenes_uso_libre.xlsx` | La base de datos: 321 filas (una por género) y una hoja «Paneles» con las 990 imágenes que acompañan a las principales. |
| `salidas/Documentacion_proceso.pdf` | 34 páginas: criterio de licencias, controles aplicados, defectos detectados y corregidos, jurisdicción. |
| `salidas/informe_cobertura.md` | Cobertura por nivel de imagen, licencia y repositorio. |
| `salidas/descartadas_NC.xlsx` | Candidatas NoComercial, apartadas por si la revista de destino las admite. |
| `salidas/dudosas.xlsx` | Candidatas con licencia o procedencia poco clara, con el motivo. |
| `salidas/evidencia/` | Respuesta cruda de la API para cada género: la prueba primaria de la licencia. |
| `salidas/evidencia_paginas/` | Captura de la página fuente con su SHA-256, para acreditar cómo se declaraba la licencia el día de la consulta. |

## Cada imagen lleva su propia documentación

La unidad documentada es **la imagen, no la fila**. Un género con figura
compuesta publica dos o tres fotografías distintas, y cada una necesita su
enlace, su página de licencia, su licencia y su texto de atribución: acreditar
solo la principal dejaría las demás sin atribución, que es justo lo que CC BY
prohíbe. Por eso las 1.033 imágenes tienen las cuatro cosas, y los 8.038
enlaces del Excel son hipervínculos pulsables.

## Que la licencia decía eso, y poder demostrarlo años después

Una licencia no es un dato estable: un repositorio puede cambiarla, retirar la
ficha o caerse. Decir «esta imagen era CC0» no vale nada si dentro de tres años
el enlace está muerto. Por eso el proyecto no guarda solo el resultado, sino
**la prueba de cómo estaban las cosas en el momento de mirarlas**.

Cada imagen deja tres rastros, y cada uno demuestra algo distinto:

| Rastro | Qué contiene | Qué demuestra |
| --- | --- | --- |
| `salidas/evidencia/{género}.json` | La **respuesta cruda de la API**, tal como la devolvió el servidor, con su marca ISO 8601 y huso horario | Qué declaraba la fuente sobre esa figura concreta |
| `salidas/evidencia_paginas/{clave}.html.gz` | El **HTML íntegro** de la página fuente, comprimido | Lo que un editor habría visto al abrir el enlace ese día |
| `salidas/evidencia_paginas/_indice.json` | Por cada captura: URL pedida, URL final tras redirecciones, código HTTP, tipo de contenido, tamaño, **SHA-256** y fecha | Que la captura **no se ha tocado** desde entonces |

Son **321 respuestas crudas** y **1.100 capturas de página**, todas con su
huella SHA-256. Las 1.033 imágenes llevan fecha de verificación; las consultas
se hicieron entre el 29 de julio y el 11 de agosto de 2026.

### Cómo lo comprueba cualquiera

El hash es lo que convierte el archivo en prueba: si alguien edita una captura
para que diga otra licencia, deja de cuadrar con el índice.

```bash
python paso10_interventoria.py    # reconstruye el entregable desde cero y
                                  # verifica las 1.100 capturas contra su hash
```

`paso10` es deliberadamente **interventoría, no auditoría**: no comprueba el
Excel contra las estructuras que lo generaron —eso heredaría sus errores—, sino
que lo reconstruye desde fuentes ajenas al proceso, relee la licencia en la
respuesta cruda, descarga la imagen y la comprueba por sus *magic bytes*, y abre
la página capturada.

### Tres niveles, y hasta dónde llega cada uno

Conviene ser exacto sobre lo que prueba cada cosa:

1. **Integridad de cada captura** — el SHA-256 del índice detecta cualquier
   alteración posterior del HTML guardado.
2. **Sellado del conjunto** — el commit de Git cubre los 1.850 ficheros con un
   hash del árbol completo: cambiar un solo byte de una captura cambia el hash
   del commit. La fecha del *push* la registra GitHub, que es un tercero.
3. **Testigo independiente** — para **75 imágenes** hay instantánea en la
   [Wayback Machine](https://web.archive.org) (42 archivadas y 33 con copia
   verificada donde se lee la licencia). Aquí quien da fe de la fecha es un
   archivo ajeno al proyecto y al repositorio.

El primer nivel protege frente a la corrupción y la edición accidental; el
segundo, frente a la modificación silenciosa una vez publicado; el tercero es
el único que no depende de este repositorio en absoluto. Para las imágenes sin
instantánea de Wayback, la fecha se apoya en el registro propio y en el sellado
de Git desde la publicación, no en un notario externo: eso se dice tal cual, en
vez de dar a entender una garantía que no existe.

## Criterio de licencias

Se aceptan **CC0, dominio público, CC BY y CC BY-SA**. Se rechaza **toda
variante ND** sin excepción: recortar una figura de una lámina es obra
derivada. Las NoComercial se apartan en un fichero propio.

No basta con que la licencia aparezca en la respuesta de la API. Cada imagen
pasa por comprobaciones que verifican **cosas distintas**:

1. la licencia acompaña a **esa** figura dentro de la respuesta cruda, no a
   otro fichero del mismo registro;
2. la licencia **se lee** en la página que se entrega, fuera de URLs y códigos;
3. el ejemplar es del género, con nombre de especie **aceptado** en WoRMS;
4. la fotografía es **distinta** de las demás del género (huella perceptual);
5. la imagen se descarga y se comprueba por sus *magic bytes* y dimensiones.

## Lo que solo se ve mirando

Las comprobaciones automáticas no ven qué es la fotografía. La revisión visual
de las 724 opciones nuevas encontró 21 imágenes inservibles que habían superado
todos los filtros documentales: dos **homónimos de otro reino** (el alga
*Saccorhiza polyschides* y el cactus *Stetsonia coryne*, uno representado por un
mapa de distribución y el otro por un collage de plantas), micrografías de la
ultraestructura de la pared en vez del ejemplar, bandejas de lote, una ficha de
colección, un cuadro bioestratigráfico, un espectro Raman y una imagen negra.

Todas quedaron registradas con su motivo en `exclusiones_visuales.json`.

## Jurisdicción

El entregable se publica en **Colombia** (vida del autor + 80 años, Ley 23 de
1982, art. 21), no en Estados Unidos. CC0 es una renuncia expresa del titular y
vale en cualquier jurisdicción; 17 USC 105 (obra del gobierno federal
estadounidense) **no**. Las filas afectadas lo llevan anotado.

## Ejecutar la canalización

Cada `pasoN_*.py` es un ejecutable independiente que consume y actualiza el
estado compartido en `salidas/`. El orden general está en el PDF y en
`CLAUDE.md`.

```bash
pip install requests openpyxl Pillow reportlab   # probado con Python 3.14

python paso0_leer_lista.py      # los pasos se lanzan por separado, en orden
python licencias.py             # única batería de pruebas: el clasificador
                                # (sale 0 si pasa, 1 si falla)
```

### Configuración

| Variable | Para qué |
| --- | --- |
| `SI_API_KEY` | Clave del Smithsonian, gratuita en [api.si.edu](https://api.si.edu). Sin ella, `paso4_cosecha.py` omite esa fuente por completo: `DEMO_KEY` es inservible en la práctica. |
| `FORAMS_CONTACTO` | Correo de contacto para el `User-Agent`. Identificarse es buena práctica y algunas APIs penalizan al cliente que no lo hace. |

**La caché de las consultas y el registro de errores no están en el
repositorio**: guardan la URL consultada, que lleva la clave dentro. Se
regeneran solos al ejecutar la canalización.

## Reproducibilidad

Todo paso de red es **reanudable e idempotente**: caché en disco, `.jsonl` por
fuente y marcas de trabajo hecho. Reejecutar no cuesta red ni duplica trabajo.

Las carpetas de miniaturas y la cosecha bruta no se versionan por tamaño; se
reconstruyen con `paso4_cosecha.py`, `paso20_vistas.py medir` y
`paso12_revision_visual.py`.

## Licencia

El **código** se publica bajo licencia MIT (ver `LICENSE`).

Las **imágenes** no son de este repositorio: cada una conserva la licencia de
su titular, declarada fila a fila en el Excel junto al enlace donde puede
comprobarse. Quien las use debe respetar esa licencia y acreditar según el
texto de atribución que acompaña a cada imagen.
