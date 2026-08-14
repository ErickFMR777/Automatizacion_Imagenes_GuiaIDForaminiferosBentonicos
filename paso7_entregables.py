# -*- coding: utf-8 -*-
"""PASO 7 - Entregables: Excel final, descartadas_NC, dudosas e informe."""
import collections
import csv
import json
import os
import re

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import forams_util as U
from paso4_cosecha import cargar_candidatos, clave_orden
from paso5_consolidar import observaciones, texto_atribucion

# Orden en que se CONSTRUYE la fila. El orden en que se ENTREGA sale de
# _mover_propia(): la columna «¿Hay foto propia del autor?» va en la C, a la
# vista junto al género y la especie, porque es la que decide si hay que buscar
# imagen o el autor ya la tiene. Separar las dos cosas evita renumerar a mano
# los treinta valores de fila() cada vez que se mueve una columna.
_COLUMNAS_BASE = [
    "Género (según mi lista)",
    "Especie de la imagen usada",
    "Enlace directo a la imagen",
    "Enlace a la página fuente (donde se confirma la licencia)",
    "Repositorio/Institución",
    "Tipo de licencia",
    "Modificaciones: ¿hay que declararlas? / ¿cuáles se hicieron?",
    "¿Requiere atribución?",
    "Crédito / Autor",
    "Observaciones",
    # columnas B y C de la lista original del autor, arrastradas tal cual.
    # Van despues del bloque de 9 columnas pactado, para no alterar su orden.
    "Escala de tamaño del espécimen",
    "Fuente de la escala",
    # columnas de trabajo
    "Nivel de imagen",
    "Tipo de imagen",
    "Nombre bajo el que se encontró",
    "URL de la licencia",
    "Fecha verificación",
    "Snapshot archivado",
    "Texto de atribución listo para usar",
    "¿Hay foto propia del autor?",
    "Alternativa MEB (lámina compartida, recortar panel)",
    "Licencia de la alternativa MEB",
    "Endpoint de licencia (JSON/XML verificable)",
    # Vistas (PASO 20/21). Una micrografia impecable de una sola cara no
    # identifica un trocoespiral: lo diagnostico esta en la otra cara y en la
    # periferia. Estas columnas dicen cuantas vistas pide la morfologia del
    # genero y cuantas trae la figura que se entrega.
    "Vistas requeridas (morfología)",
    "Vistas que muestra la figura",
    "Paneles: composición y alternativas",
] + [c for _et in ("b", "c", "d", "e") for c in (
    # Cada panel es una fotografia distinta, con su autor, su licencia y su
    # pagina: usarla obliga a acreditarla igual que a la principal. Antes
    # vivian amontonados en una sola celda («a) url | b) url»), y una celda de
    # Excel admite UN hipervinculo, de modo que no habia manera de pulsar cada
    # enlace: habia que copiarlo a mano. Cada panel pasa a tener sus propias
    # celdas, con una sola URL en cada una, y ademas la pagina donde SE LEE su
    # licencia y su texto de atribucion, que es lo que hace falta para
    # publicar la figura. El panel «a» duplica la imagen principal, que ya
    # ocupa sus columnas propias, asi que aqui solo van b y c.
    f"Panel {_et} — enlace directo a la imagen",
    f"Panel {_et} — página donde se lee la licencia",
    f"Panel {_et} — tipo de licencia",
    f"Panel {_et} — texto de atribución listo para usar",
)] + [
    # Taxonomia (PASO 23). La etiqueta del museo conserva la combinacion
    # original y casi nunca se actualiza: «Truncatulina lobatula» es correcto
    # como nombre historico pero su genero es Truncatulina, no Lobatula. Se
    # dan las dos cosas, sin mezclarlas.
    "Nombre en la etiqueta del ejemplar (verbatim)",
    "Estado taxonómico del nombre",
    # Zenodo sirve un interstitial de navegador al cliente automatizado, asi
    # que en esas fichas la licencia no se puede comprobar en vivo. Aqui va la
    # copia archivada en la que SI se ha verificado que aparece (PASO 26): el
    # requisito es poder VER la licencia de la foto, no solo afirmarla.
    "Página archivada donde se lee la licencia",
]

# Paneles que reciben columnas propias en la hoja principal. El objetivo del
# PASO 28 son cinco imagenes por genero (a-e) y «a» duplica la principal, asi
# que aqui van de la b a la e. main() avisa si algun genero se sale de aqui:
# la hoja «Paneles» los lleva todos igualmente.
_PANELES_EXTRA = ("b", "c", "d", "e")

_ORIGEN_PROPIA = _COLUMNAS_BASE.index("¿Hay foto propia del autor?")
_DESTINO_PROPIA = 2                      # columna C (0-based)


def _mover_propia(valores):
    """Coloca el valor de «¿Hay foto propia del autor?» en la columna C.

    Se aplica igual a los encabezados, a los anchos y a cada fila, de modo que
    los tres no pueden desalinearse entre si.
    """
    v = list(valores)
    v.insert(_DESTINO_PROPIA, v.pop(_ORIGEN_PROPIA))
    return v


COLUMNAS = _mover_propia(_COLUMNAS_BASE)

# Columnas de la hoja «Paneles»: cuando una figura se arma con varias
# imagenes, cada panel es una imagen mas y se documenta igual que cualquier
# otra del entregable. Sin esto, la atribucion de los paneles b y c no
# constaria en ninguna parte.
COLUMNAS_PANELES = [
    "Género (según mi lista)",
    "Panel",
    # Sin esto, la hoja no distingue una imagen que HAY que publicar (parte de
    # la figura compuesta) de una que es solo una opcion. La diferencia decide
    # a quien se acredita en el pie.
    "Papel del panel",
    "Especie del panel",
    "Enlace directo a la imagen",
    "Enlace a la página fuente (donde se confirma la licencia)",
    # La ficha del repositorio y la pagina donde se LEE la licencia coinciden
    # casi siempre, pero no por definicion: Zenodo sirve un interstitial al
    # cliente automatizado y ahi la prueba legible es la copia archivada del
    # PASO 26. Se da en columna propia la que de verdad la enseña, y al lado
    # el resultado de haberlo comprobado, no la suposicion.
    "Página donde se lee la licencia (verificada)",
    "¿La licencia se lee en esa página?",
    "Repositorio/Institución",
    "Tipo de licencia",
    "¿Requiere atribución?",
    "Crédito / Autor",
    "Modificaciones: ¿hay que declararlas?",
    "URL de la licencia",
    "Nivel de imagen",
    "Texto de atribución listo para usar",
    "Fecha verificación",
]

SIN_LIBRE_CON_PROPIA = ("Sin imagen de uso libre localizada; el autor dispone "
                        "de fotografía propia de este género")

# CC BY no solo exige acreditar al autor: obliga a «indicar si se hicieron
# cambios». Recortar un panel o eliminar el fondo son cambios. CC0 y dominio
# publico no imponen esa obligacion.
DECLARAR_OBLIGATORIO = ("OBLIGATORIO declarar el cambio (CC BY). Anotar aquí lo "
                        "que se hizo, p. ej.: recortada del original · panel "
                        "aislado de la lámina · fondo eliminado · contraste "
                        "ajustado")
DECLARAR_NO = "No obligatorio (CC0 / dominio público); anotarlo es buena práctica"


def obligacion_modificacion(lic):
    l = str(lic or "").strip().lower()
    if not l:
        return ""
    if l.startswith("cc0") or "dominio" in l or "public domain" in l:
        return DECLARAR_NO
    if l.startswith("cc by"):
        return DECLARAR_OBLIGATORIO
    return ""

NIVEL_TXT = {1: "1 MEB", 2: "2 óptica", 3: "3 histórica"}

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _limpio(v):
    """Excel rechaza caracteres de control."""
    if v is None:
        return ""
    return _CTRL.sub(" ", str(v))


# Valores que Commons y algunos proveedores ponen en el credito y que no
# identifican a ninguna institucion. En esos casos la respuesta correcta para
# la columna «Repositorio/Institución» es el repositorio.
_CREDITO_GENERICO = {"own work", "self", "self-photographed", "trabajo propio",
                     "obra propia", "unknown", "desconocido", "n/a", "-",
                     "author", "autor", "wis"}


def _repositorio(c):
    inst = str(c.get("institucion") or "").strip()
    if not inst or inst.lower() in _CREDITO_GENERICO or len(inst) < 4:
        return str(c.get("fuente") or "").strip()
    return inst


def _endpoint(c):
    """Endpoint de licencia, avisando si no se puede abrir tal cual.

    El del Smithsonian responde 403 API_KEY_MISSING a quien lo abra sin clave.
    Dejarlo sin aviso reproduce en pequeño el fallo que motivo el paso 18: un
    enlace que promete la licencia y no la enseña. La prueba legible para un
    tercero es la ficha de Open Access de la columna «pagina fuente»; este
    endpoint es la constancia tecnica.
    """
    url = str(c.get("url_licencia_api") or "")
    if "api.si.edu" in url:
        return (url + "  ·  requiere añadir ?api_key=… (gratuita en api.si.edu). "
                "Alternativa sin clave, sobre la misma fotografía: "
                + str(c.get("licencia_2a_endpoint") or "").strip()).strip()
    return url


_ESTADO_TAX = {
    "aceptado": "nombre vigente",
    "unaccepted": "la etiqueta usa la combinación original; se da la vigente",
    "superseded combination": "combinación superada; se da la vigente",
    "revisar_otro_genero": ("REVISAR: la combinación vigente pertenece a otro "
                            "género (ver Observaciones)"),
    "revisar_worms_otro_genero": ("nombre de la ficha; WoRMS sitúa hoy esa "
                                 "especie en otro género (ver Observaciones)"),
    "no_resoluble": "no resuelto en WoRMS; se conserva el nombre de la ficha",
    "sin_nombre": "la ficha no trae nombre de especie",
    "genero_sinonimo": ("el género de la etiqueta es sinónimo del de la lista "
                        "en WoRMS (ver Observaciones)"),
}

_VISTAS_TXT = {
    "suficiente": "sí, en una sola imagen",
    # No se promete que los paneles cubran las orientaciones: se sabe que son
    # fotografias distintas del genero, y eso es lo que se dice.
    "compuesta": "montando los paneles (orientaciones por confirmar a ojo)",
    "compuesta_incompleta": "parcialmente (ver Observaciones)",
    "una_vista_declarada": "no: vista única, aceptada para esta morfología",
    "sin_remedio": "NO: vista única, no hay material libre con más vistas",
    "lamina_por_recortar": "sí, pero hay que recortar el grupo de vistas del taxón",
    "revisar": "por confirmar a ojo (ver Observaciones)",
}


def _composicion(c):
    """Paneles que se publican JUNTOS, es decir, la figura de verdad.

    Las alternativas del PASO 28 estan en la misma lista pero no son parte de
    la figura: son opciones de las que se publicara una. Meterlas aqui haria
    que el pie acreditase fotografias que no aparecen, que es tan incorrecto
    como omitir las que si.
    """
    return [p for p in (c.get("paneles") or []) if p.get("rol") != "alternativa"]


def _atribucion(c):
    """Texto de atribucion listo para pegar.

    En una figura compuesta no vale la atribucion de la imagen principal: se
    publican DOS o TRES fotografias distintas, cada una con su autor, su
    repositorio y su licencia, y CC BY obliga a acreditar cada obra usada. Se
    da una linea por panel, rotulada como el panel, para que el pie de figura
    se arme copiando el bloque entero.
    """
    paneles = _composicion(c)
    if len(paneles) < 2:
        return texto_atribucion(c)
    lineas = [f"{p.get('etiqueta')}) {texto_atribucion(p)}" for p in paneles]
    return ("Figura compuesta — acreditar los "
            f"{len(paneles)} paneles:\n" + "\n".join(lineas))


def pagina_licencia(c):
    """Página donde SE VE la licencia de esa imagen.

    Casi siempre es la propia ficha del repositorio. Cuando el servidor
    responde con un interstitial de comprobacion de navegador al cliente
    automatizado (Zenodo, HTTP 200 y ~580 bytes) la prueba legible es la copia
    archivada que el PASO 26 verifico leyendo dentro. Se entrega la que de
    verdad enseña la licencia, no la que deberia enseñarla.
    """
    return (c.get("pagina_licencia_alterna") or c.get("licencia_2a_pagina")
            or c.get("url_pagina") or "")


def _estado_licencia_paneles():
    """{(genero, panel): estado} de la comprobacion del PASO 22.

    Se lee del informe en vez de recalcularlo: el entregable no debe afirmar
    que la licencia se lee en una pagina si nadie lo ha comprobado. Si el
    informe no existe, la celda queda vacia y se ve que falta ejecutar el
    PASO 22, que es la verdad del momento.
    """
    ruta = os.path.join(U.SALIDAS, "paneles_verificacion.csv")
    if not os.path.exists(ruta):
        return {}
    with open(ruta, encoding="utf-8-sig", newline="") as fh:
        return {(r["genero"], r["panel"]): r.get("licencia_visible_en_pagina", "")
                for r in csv.DictReader(fh)}


_VISIBLE_TXT = {"visible": "sí, comprobado en el HTML de la página"}


def _texto_visible(p, est):
    """Si la licencia se lee en la página que ESTA fila entrega.

    El estado del PASO 22 se refiere a la ficha del repositorio. Cuando la
    ficha sirve un interstitial y lo que se entrega es la copia archivada, ese
    estado describe una página distinta de la que hay en la columna de al lado:
    la celda decia «ausente» junto a un enlace donde la licencia SI se lee. Se
    responde por la página que se da, que es la que el lector va a abrir.
    """
    if p.get("pagina_licencia_alterna") or p.get("licencia_2a_pagina"):
        return ("sí, en la copia archivada verificada (la ficha del repositorio "
                "sirve un interstitial al cliente automatizado)")
    return _VISIBLE_TXT.get(est, est)

# Los paneles anteriores al PASO 28 no llevan `rol`: son todos de composicion,
# que es de donde salieron (PASO 21).
_PAPEL = {
    "principal": "imagen principal de la fila",
    "composicion": "panel de la figura compuesta: se publica junto a los demás",
    "alternativa": "alternativa para elegir: se publica sólo si es la elegida",
}


def _celdas_paneles(c):
    """Las cuatro columnas de cada panel extra: imagen, licencia y atribución.

    Todo lo que hace falta para publicar ese panel sin volver a la hoja
    «Paneles»: donde esta la foto, donde se lee su licencia, cual es, y el
    texto con el que hay que acreditarla.
    """
    porets = {p.get("etiqueta"): p for p in (c.get("paneles") or [])}
    celdas = []
    for et in _PANELES_EXTRA:
        p = porets.get(et)
        if not p:
            celdas += ["", "", "", ""]
            continue
        celdas += [p.get("url_imagen") or "", pagina_licencia(p),
                   p.get("lic_id") or "", texto_atribucion(p)]
    return celdas


def _especie_con_sinonimia(c):
    """Nombre de la especie y, debajo, la nota de sinonimia si la hay."""
    nombre = c.get("especie_vigente") or c.get("especie") or ""
    nota = c.get("especie_sinonimia_nota")
    return f"{nombre}\n{nota}" if (nombre and nota) else nombre


def _celdas_vistas(c):
    """Las tres columnas de vistas. Vacias si el PASO 20 no ha pasado aun."""
    req = c.get("vistas_requeridas")
    if not req:
        return ["", "", ""]
    clase = c.get("vistas_clase") or ""
    paneles = c.get("paneles") or []
    # Aqui ya no se repiten las URL: amontonarlas en una celda era lo que
    # impedia pulsarlas. Cada panel tiene sus propias columnas y su fila en la
    # hoja «Paneles». Lo que si hace falta decir es QUE es cada uno, porque de
    # ello depende a quien hay que acreditar al publicar.
    comp = [p for p in paneles if p.get("rol") != "alternativa"]
    alt = [p for p in paneles if p.get("rol") == "alternativa"]
    trozos = []
    if len(comp) >= 2:
        trozos.append("figura compuesta: hay que montar y acreditar los paneles "
                      + ", ".join(str(p.get("etiqueta")) for p in comp)
                      + " (el «a» es la imagen principal de esta fila)")
    if alt:
        trozos.append(f"{len(alt)} alternativa(s) del mismo género para elegir "
                      "la mejor al ilustrar: "
                      + ", ".join(str(p.get("etiqueta")) for p in alt)
                      + ". Se publica UNA; acreditar sólo la elegida, con el "
                        "texto de su propia columna")
    compuesta = ". ".join(trozos)
    return [f"{req} ({clase})",
            _VISTAS_TXT.get(c.get("vistas_estado"), ""),
            compuesta]


def fila(genero, c, obs_extra=None, escala="", fuente_escala="", propia=False):
    marca_propia = "Sí" if propia else ""
    if not c:
        # Se rellena por NOMBRE de columna, no contando huecos: la fila sin
        # imagen se desalineaba en silencio cada vez que se añadia una columna
        # nueva, y una fila desalineada es peor que una vacia.
        v = [""] * len(_COLUMNAS_BASE)
        v[_COLUMNAS_BASE.index("Género (según mi lista)")] = genero
        v[_COLUMNAS_BASE.index("Observaciones")] = (
            SIN_LIBRE_CON_PROPIA if propia
            else "No encontrada – requiere gestión manual")
        v[_COLUMNAS_BASE.index("Escala de tamaño del espécimen")] = escala
        v[_COLUMNAS_BASE.index("Fuente de la escala")] = fuente_escala
        v[_COLUMNAS_BASE.index("¿Hay foto propia del autor?")] = marca_propia
        return _mover_propia(v)
    extra = (c.get("obs_extra") or []) + (obs_extra or [])
    if c.get("nota_vistas"):
        extra = extra + [c["nota_vistas"]]
    if c.get("especie_nota"):
        extra = extra + [c["especie_nota"]]
    obs = observaciones(c, extra)
    return _mover_propia([
        genero,
        # combinacion vigente en el genero ilustrado, con su autor; si el
        # PASO 23 no la pudo establecer se conserva lo que hubiera.
        # Cuando la imagen se recupero por sinonimia (PASO 25) la aclaracion va
        # DEBAJO del nombre, en la misma celda: quien lee la fila tiene que ver
        # ahi mismo por que el nombre no empieza por el genero de la lista.
        _especie_con_sinonimia(c),
        c.get("url_imagen") or "",
        c.get("url_pagina") or "",
        _repositorio(c),
        c.get("lic_id") or "",
        obligacion_modificacion(c.get("lic_id")),
        c.get("requiere_atribucion") or "",
        c.get("autor") or c.get("institucion") or "",
        obs,
        escala,
        fuente_escala,
        NIVEL_TXT.get(c.get("nivel"), c.get("nivel") or ""),
        c.get("tipo_imagen") or "",
        c.get("nombre_buscado") or "",
        c.get("lic_url") or "",
        c.get("fecha_verificacion") or "",
        c.get("snapshot") or (c.get("snapshot_nota") or ""),
        _atribucion(c),
        marca_propia,
        c.get("alt_meb_url") or "",
        c.get("alt_meb_lic") or "",
        _endpoint(c),
    ] + _celdas_vistas(c) + _celdas_paneles(c) + [
        c.get("especie_etiqueta") or "",
        _ESTADO_TAX.get(c.get("especie_estado"), c.get("especie_estado") or ""),
        c.get("pagina_licencia_alterna") or "",
    ])


def filas_paneles(generos, elegidos):
    """Una fila por panel, solo para los generos de figura compuesta."""
    visible = _estado_licencia_paneles()
    filas = []
    for g in generos:
        c = elegidos.get(g)
        for p in (c or {}).get("paneles") or []:
            est = visible.get((g, p.get("etiqueta", "")), "")
            filas.append([
                g,
                p.get("etiqueta", ""),
                _PAPEL.get(p.get("rol"), _PAPEL["composicion"]),
                # La combinacion vigente, no la etiqueta del museo. Es el mismo
                # criterio que en la fila: «Ammobaculites salsus» es un nombre
                # correcto, pero su genero es Ammobaculites, y presentarlo como
                # la especie de un panel de Ammotium es el error taxonomico que
                # el autor ya corrigio una vez. La etiqueta verbatim se
                # conserva en la evidencia y en el CSV del PASO 23.
                p.get("especie_vigente") or p.get("especie") or "",
                p.get("url_imagen") or "",
                p.get("url_pagina") or "",
                pagina_licencia(p),
                _texto_visible(p, est),
                _repositorio(p),
                p.get("lic_id") or "",
                p.get("requiere_atribucion") or "",
                p.get("autor") or p.get("institucion") or "",
                obligacion_modificacion(p.get("lic_id")),
                p.get("lic_url") or "",
                NIVEL_TXT.get(p.get("nivel"), p.get("nivel") or ""),
                texto_atribucion(p),
                p.get("fecha_verificacion") or "",
            ])
    return filas


# Ancho por NOMBRE de columna, no por posicion. La lista posicional habia que
# reordenarla a mano cada vez que se movia o se añadia una columna, y un
# descuadre ahi pasa inadvertido hasta que alguien abre el fichero. Sirve para
# las dos hojas, que comparten la mayoria de los nombres.
_ANCHO = {
    "Género (según mi lista)": 24, "Especie de la imagen usada": 26,
    "Enlace directo a la imagen": 46,
    "Enlace a la página fuente (donde se confirma la licencia)": 46,
    "Repositorio/Institución": 28, "Tipo de licencia": 20,
    "Modificaciones: ¿hay que declararlas? / ¿cuáles se hicieron?": 44,
    "Modificaciones: ¿hay que declararlas?": 44,
    "¿Requiere atribución?": 12, "Crédito / Autor": 30, "Observaciones": 62,
    "Escala de tamaño del espécimen": 26, "Fuente de la escala": 26,
    "Nivel de imagen": 12, "Tipo de imagen": 30,
    "Nombre bajo el que se encontró": 24, "URL de la licencia": 40,
    "Fecha verificación": 24, "Snapshot archivado": 46,
    "Texto de atribución listo para usar": 78,
    "¿Hay foto propia del autor?": 16,
    "Alternativa MEB (lámina compartida, recortar panel)": 46,
    "Licencia de la alternativa MEB": 20,
    "Endpoint de licencia (JSON/XML verificable)": 48,
    "Vistas requeridas (morfología)": 24, "Vistas que muestra la figura": 30,
    "Paneles: composición y alternativas": 62,
    "Nombre en la etiqueta del ejemplar (verbatim)": 38,
    "Estado taxonómico del nombre": 40,
    "Página archivada donde se lee la licencia": 52,
    "Panel": 8, "Especie del panel": 26, "Papel del panel": 34,
    "Página donde se lee la licencia (verificada)": 46,
    "¿La licencia se lee en esa página?": 30,
    "Motivo de la duda": 40,
}
_ANCHO.update({f"Panel {et} — {sufijo}": ancho
               for et in _PANELES_EXTRA
               for sufijo, ancho in (("enlace directo a la imagen", 46),
                                     ("página donde se lee la licencia", 46),
                                     ("tipo de licencia", 20),
                                     ("texto de atribución listo para usar", 78))})

# Azul de hipervinculo de Office, para que se vean como lo que son.
_FUENTE_ENLACE = Font(color="0563C1", underline="single")
_RE_URL_INICIAL = re.compile(r"https?://[^\s]+")


def _enlazar(celda):
    """Convierte en hipervínculo real la celda que EMPIEZA por una URL.

    El autor tenia que seleccionar cada enlace y pegarlo en el navegador. Una
    celda de Excel admite un solo hipervinculo, asi que se enlaza la celda cuyo
    texto empieza por una URL, y a esa URL: es la que espera abrir quien pulsa.
    Las celdas que solo mencionan enlaces dentro de un texto (la atribucion,
    las observaciones, la nota de segunda declaracion) se dejan como estan,
    porque ahi no hay un unico destino que prometer.
    """
    v = celda.value
    if not isinstance(v, str):
        return
    m = _RE_URL_INICIAL.match(v.strip())
    if not m:
        return
    celda.hyperlink = m.group(0).rstrip(".,;")
    celda.font = _FUENTE_ENLACE


def _rellenar(ws, columnas, filas):
    ws.append(columnas)
    relleno = PatternFill("solid", fgColor="1F3864")
    for i, _ in enumerate(columnas, 1):
        celda = ws.cell(row=1, column=i)
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = relleno
        celda.alignment = Alignment(wrap_text=True, vertical="center")
    for f in filas:
        ws.append([_limpio(v) for v in f])
    for i, col in enumerate(columnas, 1):
        ws.column_dimensions[get_column_letter(i)].width = _ANCHO.get(col, 26)
    for r in ws.iter_rows(min_row=2):
        for celda in r:
            celda.alignment = Alignment(wrap_text=True, vertical="top")
            _enlazar(celda)
    ws.freeze_panes = "A2"
    if ws.max_row > 1:
        ws.auto_filter.ref = ws.dimensions


def escribir_excel(ruta, filas, titulo_hoja, columnas=None, hojas_extra=None):
    """hojas_extra: lista de (titulo, columnas, filas) para hojas adicionales."""
    columnas = columnas or COLUMNAS
    wb = Workbook()
    ws = wb.active
    ws.title = titulo_hoja[:31]
    _rellenar(ws, columnas, filas)
    for titulo, cols, fils in (hojas_extra or []):
        _rellenar(wb.create_sheet(titulo[:31]), cols, fils)
    wb.save(ruta)
    return ruta


def main():
    U.asegurar_dirs()
    generos_meta = U.leer_generos()
    generos = [g["genero"] for g in generos_meta]
    meta = {g["genero"]: g for g in generos_meta}

    with open(os.path.join(U.SALIDAS, "elegidos.json"), encoding="utf-8") as fh:
        elegidos = json.load(fh)

    # ---------------------------------------------------------- Excel final
    ruta_propias = os.path.join(U.SALIDAS, "fotos_propias_mapa.json")
    propias = {}
    if os.path.exists(ruta_propias):
        with open(ruta_propias, encoding="utf-8") as fh:
            propias = json.load(fh)
    filas = [fila(g, elegidos.get(g),
                  escala=meta[g].get("escala", ""),
                  fuente_escala=meta[g].get("fuente_escala", ""),
                  propia=g in propias)
             for g in generos]
    ruta_final = os.path.join(U.SALIDAS, "Foraminiferos_imagenes_uso_libre.xlsx")
    paneles = filas_paneles(generos, elegidos)
    # Las columnas por panel de la hoja principal llegan hasta _PANELES_EXTRA.
    # Si algun dia se compone una figura con mas, la hoja «Paneles» lo recoge
    # igual, pero conviene saberlo en vez de perderlo en silencio.
    fuera = sorted({f[1] for f in paneles
                    if f[1] not in ("a",) + _PANELES_EXTRA})
    if fuera:
        print(f"AVISO: paneles sin columna propia en la hoja principal: "
              f"{', '.join(fuera)} (sí constan en la hoja «Paneles»)")
    extra = ([("Paneles", COLUMNAS_PANELES, paneles)] if paneles else [])
    escribir_excel(ruta_final, filas, "Resultados", hojas_extra=extra)

    # -------------------------------------------------- NC y dudosas
    todos = cargar_candidatos()
    por_genero_nc = collections.defaultdict(list)
    por_genero_dudosa = collections.defaultdict(list)
    for c in todos:
        if c.get("estado_final") == "nc":
            por_genero_nc[c["genero"]].append(c)
        elif c.get("estado_final") == "dudosa":
            por_genero_dudosa[c["genero"]].append(c)

    filas_nc = []
    for g in generos:
        for c in sorted(por_genero_nc.get(g, []), key=clave_orden)[:2]:
            filas_nc.append(fila(g, c, ["licencia NoComercial: fuera del "
                                        "entregable principal; usable solo si "
                                        "la revista de destino lo admite"],
                                 escala=meta[g].get("escala", ""),
                                 fuente_escala=meta[g].get("fuente_escala", "")))
    ruta_nc = os.path.join(U.SALIDAS, "descartadas_NC.xlsx")
    escribir_excel(ruta_nc, filas_nc, "CC BY-NC")

    cols_dudosas = COLUMNAS + ["Motivo de la duda"]
    filas_dudosas = []
    for g in generos:
        for c in sorted(por_genero_dudosa.get(g, []), key=clave_orden)[:3]:
            motivo = c.get("motivo") or c.get("lic_motivo") or \
                c.get("procedencia_motivo") or "procedencia o licencia incompleta"
            filas_dudosas.append(
                fila(g, c, escala=meta[g].get("escala", ""),
                     fuente_escala=meta[g].get("fuente_escala", "")) + [motivo])
    ruta_dud = os.path.join(U.SALIDAS, "dudosas.xlsx")
    escribir_excel(ruta_dud, filas_dudosas, "Dudosas", cols_dudosas)

    # ------------------------------------------------------------- informe
    con = {g: c for g, c in elegidos.items() if c}
    vacios = [g for g in generos if not elegidos.get(g)]
    por_nivel = collections.Counter(NIVEL_TXT.get(c.get("nivel"), "?")
                                    for c in con.values())
    por_lic = collections.Counter(c.get("lic_id") or "?" for c in con.values())
    por_fuente = collections.Counter(c.get("fuente") or "?" for c in con.values())
    dec_vacios = collections.Counter(
        (meta[g]["anio"][:3] + "0s") if meta[g]["anio"] else "sin año"
        for g in vacios)
    aut_vacios = collections.Counter(
        re.sub(r",?\s*\d{4}.*$", "", meta[g]["autoridad"]).strip()
        for g in vacios)
    dec_todos = collections.Counter(
        (m["anio"][:3] + "0s") if m["anio"] else "sin año" for m in generos_meta)

    L = []
    A = L.append
    A("# Informe de cobertura — imágenes de uso libre para 321 géneros de "
      "foraminíferos bentónicos\n")
    A(f"Generado: {U.ahora_iso()}\n")
    A("## Resumen\n")
    A(f"- **Géneros con imagen verificada: {len(con)} / {len(generos)} "
      f"({100 * len(con) / len(generos):.1f} %)**")
    A(f"- Géneros sin imagen: {len(vacios)}")
    A(f"- Candidatos CC BY-NC apartados: {sum(len(v) for v in por_genero_nc.values())} "
      f"en {len(por_genero_nc)} géneros")
    A(f"- Candidatos dudosos apartados: "
      f"{sum(len(v) for v in por_genero_dudosa.values())} "
      f"en {len(por_genero_dudosa)} géneros\n")

    A("## Por nivel de imagen\n")
    A("| Nivel | Géneros | % del total resuelto |")
    A("|---|---:|---:|")
    for k in ("1 MEB", "2 óptica", "3 histórica"):
        n = por_nivel.get(k, 0)
        A(f"| {k} | {n} | {100 * n / max(1, len(con)):.1f} % |")

    A("\n## Por licencia\n")
    A("| Licencia | Géneros |")
    A("|---|---:|")
    for k, v in por_lic.most_common():
        A(f"| {k} | {v} |")

    A("\n## Por repositorio\n")
    A("| Repositorio | Géneros |")
    A("|---|---:|")
    for k, v in por_fuente.most_common():
        A(f"| {k} | {v} |")

    A("\n## Dónde se concentran los huecos\n")
    if vacios:
        A("### Por década de la autoridad\n")
        A("| Década | Vacíos | Total en la lista | % vacío |")
        A("|---|---:|---:|---:|")
        for k in sorted(dec_vacios, key=lambda x: (x == "sin año", x)):
            tot = dec_todos.get(k, 0)
            A(f"| {k} | {dec_vacios[k]} | {tot} | "
              f"{100 * dec_vacios[k] / max(1, tot):.0f} % |")
        A("\n### Por autoridad\n")
        A("| Autoridad | Vacíos |")
        A("|---|---:|")
        for k, v in aut_vacios.most_common(15):
            A(f"| {k} | {v} |")
        A("\n### Lista de géneros sin imagen\n")
        for g in vacios:
            A(f"- *{g}* ({meta[g]['autoridad']})")
    else:
        A("Sin huecos: los 321 géneros tienen imagen verificada.")

    if propias:
        cubiertos = [g for g in propias if not elegidos.get(g)]
        A("\n## Fotografías propias del autor\n")
        A(f"Se cruzó la base de fotografías propias del autor "
          f"({len(propias)} géneros) contra la lista de {len(generos)}, "
          f"admitiendo también los sinónimos de WoRMS.\n")
        A(f"- Géneros de la base propia presentes en la lista: **{len(propias)}**")
        A(f"- De ellos, ya tenían imagen de uso libre: "
          f"**{len(propias) - len(cubiertos)}**")
        A(f"- **Huecos que la base propia resuelve: {len(cubiertos)}**"
          + (f" ({', '.join('*' + g + '*' for g in sorted(cubiertos))})"
             if cubiertos else ""))
        A(f"- Géneros que siguen sin imagen y sin foto propia: "
          f"**{len(vacios) - len(cubiertos)}**\n")
        A("La columna «¿Hay foto propia del autor?» del Excel marca las filas "
          "afectadas. Para el hueco cubierto, Observaciones indica que no se "
          "localizó imagen de uso libre pero el autor dispone de fotografía "
          "propia.\n")

    A("\n## Criterio de licencias aplicado\n")
    A("Aceptadas: CC0 / dominio público, CC BY, CC BY-SA, y obra de agencia "
      "federal de EE.UU.\n")
    A("Rechazadas sin excepción: **toda variante ND** (NoDerivatives prohíbe la "
      "obra derivada, y recortar una figura de una lámina lo es), ODbL y demás "
      "licencias de base de datos, «all rights reserved», «usage conditions "
      "apply» y cualquier imagen sin licencia legible en un campo de API o en "
      "la página fuente.\n")
    A("Las CC BY-NC se apartan en `descartadas_NC.xlsx` por si la revista de "
      "destino las admite.\n")
    A("Cada figura procedente de un artículo de acceso abierto pasó por la "
      "comprobación de material de terceros sobre el pie de figura "
      "(«reproduced from», «courtesy of», «modified after»…): un artículo CC BY "
      "no licencia CC BY las láminas que reproduce de autores previos.\n")

    A("## Jurisdicción\n")
    A("Las obras de agencias federales de EE.UU. son dominio público **en "
      "EE.UU.** El dominio público por antigüedad varía por país; en Colombia "
      "rige vida del autor + 80 años. Brady (†1891) no plantea problema. "
      "**Cushman (†1949) sí**: sus obras son dominio público en EE.UU. por ser "
      "obra federal y por publicación anterior a 1930, pero el cómputo por vida "
      "del autor no se cumple todavía en jurisdicciones de vida+80. Las filas "
      "afectadas lo llevan anotado en Observaciones. **Es una decisión del autor "
      "y de la revista, no de este proceso.**\n")

    A("## Evidencia probatoria\n")
    A("- `salidas/evidencia/{género}.json`: respuesta cruda de la API para el "
      "candidato elegido y las alternativas consideradas.")
    A("- Columna «Snapshot archivado»: instantánea en Wayback Machine de la "
      "página donde se confirma la licencia, para poder acreditar cómo se "
      "declaraba el día de la verificación aunque el enlace original caiga.")
    A("- Columna «Fecha verificación»: marca ISO 8601 del momento de la consulta.")
    A("- Todo enlace de imagen del entregable fue comprobado: responde HTTP 200 "
      "con tipo de contenido de imagen.\n")

    A("## Fuentes excluidas por política\n")
    A("- **foraminifera.eu / FEUDAT**: todos los derechos reservados. Solo "
      "referencia taxonómica.")
    A("- **19thcenturyscience.org**: reclama copyright propio sobre la edición "
      "electrónica del Challenger Report. Solo como índice de lámina y página.")
    A("- Bancos de pago, Google Images y Pinterest sin fuente original, y sitios "
      "personales sin declaración de licencia explícita.\n")

    ruta_inf = os.path.join(U.SALIDAS, "informe_cobertura.md")
    with open(ruta_inf, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L))

    # CSV plano de apoyo
    ruta_csv = os.path.join(U.SALIDAS, "resultados.csv")
    with open(ruta_csv, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNAS)
        w.writerows(filas)

    print(f"Excel final : {ruta_final}  ({len(filas)} filas)")
    print(f"NC          : {ruta_nc}  ({len(filas_nc)} filas)")
    print(f"Dudosas     : {ruta_dud}  ({len(filas_dudosas)} filas)")
    print(f"Informe     : {ruta_inf}")
    print(f"CSV         : {ruta_csv}")
    print(f"\nCON IMAGEN: {len(con)}/{len(generos)}   VACIOS: {len(vacios)}")
    print(f"Por nivel: {dict(por_nivel)}")
    print(f"Por licencia: {dict(por_lic.most_common(8))}")


if __name__ == "__main__":
    main()
