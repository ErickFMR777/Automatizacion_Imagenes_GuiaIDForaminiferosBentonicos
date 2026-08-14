# Imágenes de uso libre para una guía de foraminíferos bentónicos

Canalización de scripts en Python que, partiendo de una lista de **321 géneros
de foraminíferos bentónicos**, busca en repositorios abiertos fotografías con
licencia libre, **verifica cada licencia con evidencia probatoria** y produce un
Excel entregable más un PDF que documenta el proceso.

El resultado son **1.033 imágenes** verificadas para 271 géneros, con hasta
cinco opciones por género para poder elegir la mejor al ilustrar.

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
