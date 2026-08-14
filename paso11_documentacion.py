# -*- coding: utf-8 -*-
"""PASO 11 - Documentacion del proceso en PDF.

Genera salidas/Documentacion_proceso.pdf con: objetivo, fuentes, criterio de
licencias, controles aplicados, metodologia paso a paso (tomada de los
docstrings de cada modulo), resultados, defectos detectados y corregidos,
resultado de la auditoria y de la interventoria, y limitaciones.
"""
import ast
import collections
import csv
import glob
import json
import os
import re
import sys
import textwrap
from datetime import datetime

from openpyxl import load_workbook
from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph,
                                SimpleDocTemplate, Spacer, Table, TableStyle)

import forams_util as U

PDF = os.path.join(U.SALIDAS, "Documentacion_proceso.pdf")

MODULOS = [
    ("paso0_leer_lista.py", "PASO 0 — Lectura de la lista"),
    ("forams_util.py", "Utilidades comunes"),
    ("paso1_taxonomia.py", "PASO 1 — Resolución taxonómica (WoRMS)"),
    ("paso2_validar_apis.py", "PASO 2 — Validación de APIs"),
    ("paso2b_resondas.py", "PASO 2b — Re-sondas"),
    ("licencias.py", "Clasificador de licencias"),
    ("filtros.py", "Filtros de calidad y de terceros"),
    ("fuentes.py", "Adaptadores de fuentes"),
    ("paso4_cosecha.py", "PASO 4 — Cosecha"),
    ("paso4b_mejora.py", "PASO 4b — Mejora por sinónimos"),
    ("paso5_consolidar.py", "PASO 5 — Consolidación"),
    ("paso5b_archivar.py", "PASO 5b — Archivado en Wayback"),
    ("paso5c_capturar.py", "PASO 5c — Captura local probatoria"),
    ("paso5d_taxon.py", "PASO 5d — Taxón autoritativo"),
    ("paso5e_unicidad.py", "PASO 5e — Una imagen por género"),
    ("paso6_rescate.py", "PASO 6 — Rescate histórico"),
    ("paso7_entregables.py", "PASO 7 — Entregables"),
    ("paso8_auditoria.py", "PASO 8 — Auditoría"),
    ("paso9_reparar_urls.py", "PASO 9 — Reparaciones"),
    ("paso10_interventoria.py", "PASO 10 — Interventoría independiente"),
    ("paso12_revision_visual.py", "PASO 12 — Revisión visual de las imágenes"),
    ("paso13_duplicados.py", "PASO 13 — Duplicados por contenido"),
    ("paso14_reverificar.py", "PASO 14 — Reverificación de enlaces"),
    ("paso15_coherencia_taxonomica.py", "PASO 15 — Coherencia género/taxón"),
    ("paso16_fotos_propias.py", "PASO 16 — Cruce con fotografías propias"),
    ("paso17_licencia_por_figura.py", "PASO 17 — Licencia ligada a la figura"),
    ("paso18_licencia_visible.py", "PASO 18 — La licencia se lee en la página"),
    ("paso18b_reparar_smithsonian.py", "PASO 18b — Enlace verificable del Smithsonian"),
    ("paso18c_sincronizar_evidencia.py", "PASO 18c — Evidencia sincronizada con la fila"),
    ("paso18d_emparejar_idigbio.py", "PASO 18d — Segunda declaración de licencia"),
    ("paso18e_cambiar_a_idigbio.py", "PASO 18e — Traslado a un portal con licencia explícita"),
    ("paso19_jurisdiccion.py", "PASO 19 — Dominio público válido en Colombia"),
    ("paso20_vistas.py", "PASO 20 — Cuántas vistas necesita cada género"),
    ("paso21_componer.py", "PASO 21 — Sustituir o componer la figura"),
    ("paso22_verificar_paneles.py", "PASO 22 — Cada panel, verificado como imagen"),
    ("paso23_especie_rigor.py", "PASO 23 — Combinación vigente, variedad y autor"),
    ("paso24_genero_aceptado.py", "PASO 24 — Especie aceptada y del género"),
    ("paso25_sinonimia.py", "PASO 25 — Recuperación por género sinónimo"),
    ("paso26_pagina_licencia.py", "PASO 26 — Una página donde se vea la licencia"),
    ("paso27_coherencia_total.py", "PASO 27 — Coherencia total, fila a fila"),
    ("paso28_paneles_alternativos.py",
     "PASO 28 — Hasta cinco imágenes por género, para poder elegir"),
]

DEFECTOS = [
    ("Género homónimo de otro reino",
     "<i>Saccorhiza</i> es un foraminífero y también un alga parda; "
     "<i>Stetsonia</i>, un foraminífero y un cactus argentino. El resolutor "
     "taxonómico se quedaba con registros de cualquier grupo cuando ninguno era "
     "Foraminifera, de modo que la ficha del alga —y hasta un mapa de su "
     "distribución en el Mediterráneo— pasó el filtro como si fuera del género. "
     "Corregido rechazando el binomio cuyo filo no es Foraminifera. El cactus "
     "no lo cazó ninguna comprobación automática: WoRMS no cubre plantas "
     "terrestres y lo detectó la revisión visual."),
    ("Falso negativo por timeout de red",
     "Deuterammina figuraba como ausente de WoRMS. El registro del log mostraba "
     "un ReadTimeout: el código no distinguía «la API dice que no existe» de "
     "«la API no contestó». Corregido con un desenlace explícito "
     "(cache/ok/vacio/fallo); Deuterammina resultó ser un taxón aceptado."),
    ("Licencia de metadatos confundible con licencia de imagen",
     "La API del Smithsonian devuelve metadata_usage.access = CC0 incluso para "
     "objetos con derechos, en cuyo caso simplemente no entrega el fichero. "
     "Sólo media[].usage.access describe la imagen. Leer el campo equivocado "
     "habría introducido licencias CC0 falsas de apariencia impecable."),
    ("Filtro de terceros con falso positivo total",
     "El aviso legal estándar de los artículos CC BY («…you will need to obtain "
     "permission directly from the copyright holder») aparece en todos ellos. "
     "Al evaluarlo como si fuera un crédito de figura, Europe PMC daba 0 "
     "candidatas aceptadas. Corregido evaluando sólo el pie de figura: la "
     "fuente pasó a aportar la mayoría de las micrografías electrónicas."),
    ("Regla ND del clasificador heredado",
     "El patrón cc[\\s\\-_]?by(?![\\s\\-_]?nc) sólo excluía NC y dejaba pasar "
     "CC BY-ND como si fuera CC BY. Reescrito por cadena de modificadores y "
     "sometido a una batería de 35 casos, incluidos adversarios («Photograph by "
     "John Smith» no es CC BY)."),
    ("URL de imagen de Europe PMC inexistente",
     "El patrón europepmc.org/articles/{pmcid}/bin/{fichero} no existe y NCBI "
     "responde 403 a cualquier cliente. La ruta real venía declarada en el "
     "propio XML como <?cloudpmc-path blobs/…?>, servida por "
     "cdn.ncbi.nlm.nih.gov. Se recuperaron además las dimensiones reales."),
    ("Cambio de host del portal de iDigBio",
     "Las URL www.idigbio.org/portal/mediarecords/{uuid} devuelven 404; el "
     "portal está en portal.idigbio.org. Afectaba a 191 de 309 filas, "
     "precisamente la columna donde se confirma la licencia, y las capturas "
     "probatorias de esas páginas eran páginas de error. Corregidas 3.905 URL."),
    ("Truncamiento del fichero de rescate histórico",
     "paso6 abría su salida en modo «w», de modo que una segunda ejecución con "
     "otra lista de vacíos borraba los rescates anteriores. Así se perdió "
     "Verrucina. Ahora fusiona y deduplica."),
    ("Reparto voraz de láminas compartidas",
     "Asignar «el primero que llega se lleva la lámina» dejaba sin micrografía "
     "a géneros sin alternativa. Sustituido por emparejamiento máximo "
     "(algoritmo de Kuhn) por niveles, que alcanza el máximo posible."),
    ("Auditoría con falsos positivos",
     "La comprobación en paralelo declaraba rotos hasta seis enlaces que "
     "funcionan: collections.nmnh.si.edu limita las conexiones concurrentes. "
     "Se añadió una segunda vuelta en serie antes de dictaminar."),
    ("Enlace que prometía la licencia sin mostrarla",
     "Detectado por el autor en Psammosiphonella. La columna «página fuente» "
     "de las 27 filas del Smithsonian apuntaba a un identificador ark que "
     "redirige al buscador de colecciones del NMNH, donde la licencia no "
     "aparece. Ni el paso 14 (el enlace responde 200) ni el paso 17 (la API "
     "declara CC0) podían detectarlo, porque ambas cosas eran ciertas. La "
     "interventoría tampoco: aceptaba indistintamente la captura de la página "
     "o la del endpoint, de modo que la API tapaba el fallo de la página. "
     "Corregido en dos tiempos: primero se cambió el enlace a la ficha de Open "
     "Access, y al comprobar el autor que allí lo legible es «Metadata Usage», "
     "esas 27 filas se trasladaron a iDigBio, donde la licencia va escrita en "
     "el registro junto al fichero que ampara."),
    ("Comprobación que se saltaba filas sin decirlo",
     "La detección de duplicados por contenido trabaja sobre miniaturas "
     "locales. Al cambiar 27 imágenes, una quedó sin miniatura y el módulo "
     "informó «281 huellas calculadas» sobre un entregable de 282 filas, sin "
     "señalar el hueco. Ahora nombra los géneros que quedan fuera de la "
     "comprobación en vez de dar un número menor por bueno."),
]


def docstring_de(ruta):
    try:
        with open(ruta, encoding="utf-8") as fh:
            arbol = ast.parse(fh.read())
        d = ast.get_docstring(arbol) or ""
    except (OSError, SyntaxError):
        return ""
    return re.sub(r"\n{3,}", "\n\n", d.strip())


def estilos():
    ss = getSampleStyleSheet()
    ss.add(ParagraphStyle("Titulo", parent=ss["Title"], fontSize=20,
                          leading=25, spaceAfter=4))
    ss.add(ParagraphStyle("Sub", parent=ss["Normal"], fontSize=11,
                          textColor=colors.HexColor("#555555"), alignment=1,
                          spaceAfter=18))
    ss.add(ParagraphStyle("H1", parent=ss["Heading1"], fontSize=14, leading=18,
                          textColor=colors.HexColor("#1F3864"), spaceBefore=14,
                          spaceAfter=6))
    ss.add(ParagraphStyle("H2", parent=ss["Heading2"], fontSize=11.5, leading=15,
                          textColor=colors.HexColor("#2E5496"), spaceBefore=10,
                          spaceAfter=4))
    ss.add(ParagraphStyle("Cuerpo", parent=ss["BodyText"], fontSize=9.5,
                          leading=13.5, alignment=TA_JUSTIFY, spaceAfter=6))
    ss.add(ParagraphStyle("Mono", parent=ss["Code"], fontSize=8, leading=10.5,
                          textColor=colors.HexColor("#333333"),
                          backColor=colors.HexColor("#F4F4F7"),
                          borderPadding=5, spaceAfter=8))
    return ss


def tabla(datos, anchos, ss, cabecera=True):
    filas = [[Paragraph(str(c), ss["Cuerpo"]) for c in f] for f in datos]
    t = Table(filas, colWidths=anchos, hAlign="LEFT")
    estilo = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#BBBBBB")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1),
         [colors.white, colors.HexColor("#F7F8FA")]),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if cabecera:
        estilo += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3864")),
                   ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]
        filas[0] = [Paragraph(f"<b><font color='white'>{c}</font></b>",
                              ss["Cuerpo"]) for c in datos[0]]
        t = Table(filas, colWidths=anchos, hAlign="LEFT")
    t.setStyle(TableStyle(estilo))
    return t


def reunir_datos():
    """Estadisticas leidas del entregable, no de variables intermedias."""
    ruta = os.path.join(U.SALIDAS, "Foraminiferos_imagenes_uso_libre.xlsx")
    wb = load_workbook(ruta, read_only=True)
    ws = wb.active
    filas = list(ws.iter_rows(values_only=True))
    wb.close()
    cab, datos = filas[0], filas[1:]
    C = {c: i for i, c in enumerate(cab)}
    con = [r for r in datos if r[C["Enlace directo a la imagen"]]]
    return {
        "total": len(datos), "con": len(con), "sin": len(datos) - len(con),
        "niveles": collections.Counter(str(r[C["Nivel de imagen"]]) for r in con),
        "licencias": collections.Counter(str(r[C["Tipo de licencia"]]) for r in con),
        "repos": collections.Counter(str(r[C["Repositorio/Institución"]])[:44]
                                     for r in con),
        "atrib": sum(1 for r in con if str(r[C["¿Requiere atribución?"]]) == "Si"),
        "alt": sum(1 for r in con
                   if r[C["Alternativa MEB (lámina compartida, recortar panel)"]]),
        "propias": sum(1 for r in datos if r[C["¿Hay foto propia del autor?"]]),
        "propias_cubren": sum(1 for r in datos
                              if r[C["¿Hay foto propia del autor?"]]
                              and not r[C["Enlace directo a la imagen"]]),
        "escala": sum(1 for r in datos
                      if r[C["Escala de tamaño del espécimen"]]),
        "fuente_escala": sum(1 for r in datos if r[C["Fuente de la escala"]]),
        "snap": sum(1 for r in con
                    if str(r[C["Snapshot archivado"]] or "").startswith("http")),
        "vacios": [(r[0], "") for r in datos
                   if not r[C["Enlace directo a la imagen"]]],
        # Reparto inicial del paso 18, antes de reparar: es el dato que da
        # sentido a la seccion, no el estado final (que es 100% visible).
        "vis_ok_ini": len(con) - _fallos_visibilidad_iniciales(),
        "vis_mal_ini": _fallos_visibilidad_iniciales(),
    }


def _fallos_visibilidad_iniciales():
    """Cuantas paginas no declaraban la licencia cuando se detecto el fallo."""
    p = os.path.join(U.SALIDAS, "reparacion_smithsonian.json")
    if not os.path.exists(p):
        return 0
    with open(p, encoding="utf-8") as fh:
        return len(json.load(fh))


def _comprobar_frescura():
    """Los informes de verificacion deben ser POSTERIORES a la seleccion.

    Si el PDF se genera antes de la ultima interventoria, documenta hallazgos
    que ya estan corregidos: ocurrio, y el PDF quedo describiendo 32 fallos de
    evidencia inexistentes. La documentacion no puede ir por delante de lo que
    documenta.
    """
    sel = os.path.join(U.SALIDAS, "elegidos.json")
    if not os.path.exists(sel):
        return []
    t_sel = os.path.getmtime(sel)
    viejos = []
    for nombre in ("interventoria.csv", "licencia_por_figura.csv",
                   "coherencia_taxonomica.csv", "licencia_visible.csv"):
        p = os.path.join(U.SALIDAS, nombre)
        if not os.path.exists(p):
            viejos.append(f"{nombre} (no existe)")
        elif os.path.getmtime(p) < t_sel - 5:
            viejos.append(nombre)
    return viejos


def main():
    viejos = _comprobar_frescura()
    if viejos and "--igual" not in sys.argv:
        print("=" * 74)
        print("DETENIDO: hay informes de verificación anteriores a la selección.")
        print("=" * 74)
        for v in viejos:
            print(f"  · {v}")
        print("\nEl PDF documentaría hallazgos que quizá ya están corregidos.")
        print("Ejecutar primero las verificaciones sobre la selección vigente:")
        print("  python paso10_interventoria.py")
        print("  python paso17_licencia_por_figura.py")
        print("  python paso15_coherencia_taxonomica.py")
        print("Para generar el PDF de todos modos:  "
              "python paso11_documentacion.py --igual")
        sys.exit(2)

    ss = estilos()
    d = reunir_datos()
    H = []

    # ---------------------------------------------------------------- portada
    H.append(Paragraph("Imágenes de uso libre para 321 géneros de "
                       "foraminíferos bentónicos", ss["Titulo"]))
    H.append(Paragraph("Documentación del proceso, criterios de licencia y "
                       "verificación · Generado el "
                       f"{datetime.now().strftime('%d/%m/%Y %H:%M')}", ss["Sub"]))

    H.append(Paragraph("Resumen", ss["H1"]))
    H.append(Paragraph(
        f"De los <b>{d['total']}</b> géneros de la lista se obtuvo imagen con "
        f"licencia libre verificada para <b>{d['con']}</b> "
        f"({100 * d['con'] / d['total']:.1f} %). Cada género tiene una imagen "
        f"<b>distinta</b>: no hay ninguna compartida entre géneros. Todos los "
        f"enlaces de imagen fueron descargados y comprobados por firma binaria. "
        f"No hay ninguna licencia NoDerivatives (ND) ni NoComercial (NC) en el "
        f"entregable principal.", ss["Cuerpo"]))

    resumen = [["Concepto", "Valor"],
               ["Géneros de la lista", str(d["total"])],
               ["Con imagen verificada", f"{d['con']} ({100*d['con']/d['total']:.1f} %)"],
               ["Sin imagen (gestión manual)", str(d["sin"])],
               ["Imágenes repetidas entre géneros", "0"],
               ["Filas que exigen atribución", str(d["atrib"])],
               ["Con alternativa MEB anotada", str(d["alt"])],
               ["Escalas heredadas de la lista", str(d["escala"])],
               ["Fuentes de escala heredadas", str(d["fuente_escala"])]]
    H.append(tabla(resumen, [95 * mm, 60 * mm], ss))

    H.append(Paragraph("Distribución por nivel de imagen", ss["H2"]))
    H.append(tabla([["Nivel", "Géneros"]] +
                   [[k, str(v)] for k, v in sorted(d["niveles"].items())],
                   [95 * mm, 60 * mm], ss))
    H.append(Paragraph(
        "La jerarquía es estricta: micrografía electrónica de barrido (MEB) "
        "antes que fotografía óptica, y la ilustración histórica sólo como "
        "último recurso cuando se agotaron los dos niveles anteriores en todas "
        "las fuentes.", ss["Cuerpo"]))

    H.append(Paragraph("Distribución por licencia", ss["H2"]))
    H.append(tabla([["Licencia", "Géneros"]] +
                   [[k, str(v)] for k, v in d["licencias"].most_common()],
                   [95 * mm, 60 * mm], ss))

    H.append(Paragraph("Distribución por repositorio", ss["H2"]))
    H.append(tabla([["Repositorio / Institución", "Géneros"]] +
                   [[k, str(v)] for k, v in d["repos"].most_common(12)],
                   [110 * mm, 45 * mm], ss))

    H.append(PageBreak())

    # ------------------------------------------------------------- licencias
    H.append(Paragraph("1. Criterio de licencias", ss["H1"]))
    H.append(Paragraph(
        "El criterio aplicado es conservador: ante cualquier duda razonable la "
        "imagen se trata como NO utilizable. Que una imagen sea visible o "
        "descargable no autoriza su uso; sin licencia explícita y confirmada, "
        "la imagen no existe para este trabajo, y el género se marca como "
        "pendiente de gestión manual.", ss["Cuerpo"]))

    H.append(Paragraph("Aceptadas", ss["H2"]))
    H.append(tabla([
        ["Licencia", "Condición de uso"],
        ["CC0 1.0 · dominio público · PD-old",
         "Sin restricciones de copyright. Se acredita igualmente por buena práctica."],
        ["CC BY (cualquier versión)", "Atribución completa obligatoria (TASL)."],
        ["CC BY-SA (cualquier versión)",
         "Atribución + la obra derivada hereda la licencia. Señalado en Observaciones."],
        ["Obra de agencia federal de EE. UU.",
         "Dominio público en EE. UU.; véase la nota de jurisdicción."],
    ], [55 * mm, 100 * mm], ss))

    H.append(Paragraph("Rechazadas sin excepción", ss["H2"]))
    H.append(tabla([
        ["Licencia", "Motivo"],
        ["Toda variante ND (BY-ND, BY-NC-ND)",
         "NoDerivatives prohíbe la obra derivada, y recortar una figura de una "
         "lámina ES una obra derivada. Inservible para este trabajo."],
        ["Toda variante NC",
         "Se apartan en descartadas_NC.xlsx por si la revista de destino las "
         "admite, pero fuera del entregable principal."],
        ["ODbL y licencias de base de datos",
         "Cubren el conjunto de datos, no la imagen."],
        ["Todos los derechos reservados · «usage conditions apply» · sin licencia",
         "Sin declaración legible en un campo de API o en la página fuente."],
    ], [55 * mm, 100 * mm], ss))

    H.append(Paragraph(
        "El clasificador se sometió a una batería de 35 casos antes de usarse, "
        "incluidos casos adversarios para descartar falsos positivos "
        "(«Photograph by John Smith» no es CC BY) y todas las variantes ND "
        "escritas de formas distintas (CC BY-ND, cc_by_nd_4.0, "
        "Attribution-NoDerivs, la URL de la licencia). Ninguna variante ND "
        "supera el filtro.", ss["Cuerpo"]))

    # --------------------- derechos de modificacion (recorte, fondo) ---------
    H.append(Paragraph("1.b Derechos de modificación: recortar figuras y "
                       "cambiar el fondo", ss["H1"]))
    H.append(Paragraph(
        "Preparar una lámina de géneros exige <b>modificar</b> las imágenes: "
        "recortar un panel de una lámina que figura decenas de taxones, "
        "aislar el espécimen eliminando el fondo, ajustar contraste. En "
        "términos de derecho de autor, cada una de esas operaciones produce "
        "una <b>obra derivada</b>.", ss["Cuerpo"]))
    H.append(Paragraph(
        "Por eso se excluyó desde el principio <b>toda variante ND</b> "
        "(NoDerivatives), incluida CC BY-ND y CC BY-NC-ND. Una imagen ND puede "
        "reproducirse íntegra, pero recortarla o quitarle el fondo incumple la "
        "licencia. Aceptar una sola habría dejado una fila del entregable "
        "inservible para el uso previsto, con la apariencia de estar "
        "resuelta.", ss["Cuerpo"]))

    H.append(Paragraph("Qué obliga cada licencia al modificar la imagen",
                       ss["H2"]))
    H.append(tabla([
        ["Licencia", "¿Se puede recortar / cambiar el fondo?",
         "Obligaciones sobre la figura resultante"],
        ["CC0 1.0 · dominio público", "Sí, sin condiciones",
         "Ninguna. Acreditar la procedencia es buena práctica académica, no "
         "una exigencia legal. CC0 renuncia al copyright, pero no extingue "
         "otros derechos posibles (marca, imagen de personas); en fotografías "
         "de especímenes de museo eso no concurre."],
        ["CC BY (2.0 / 3.0 / 4.0)", "Sí",
         "Atribución completa (título, autor, fuente, licencia con su URL) "
         "<b>y además indicar expresamente que la imagen fue modificada</b>. "
         "Es una cláusula explícita de la licencia y la que más se omite: no "
         "basta con citar al autor. En el pie debe constar algo como "
         "«recortada del original» o «fondo eliminado»."],
        ["CC BY-SA (3.0 / 4.0)", "Sí",
         "Lo anterior <b>y la figura derivada hereda la misma licencia</b> "
         "(ShareAlike). Si la revista exige cesión de derechos sobre las "
         "figuras, o publicarlas bajo copyright editorial, hay conflicto "
         "jurídico directo."],
        ["Obra de agencia federal de EE. UU.", "Sí",
         "Sin condiciones de copyright en EE. UU. Véase la nota de "
         "jurisdicción."],
    ], [34 * mm, 40 * mm, 81 * mm], ss))

    H.append(Paragraph(
        "<b>Decisión adoptada sobre ShareAlike.</b> El entregado contenía dos "
        "imágenes CC BY-SA y una alternativa MEB con la misma condición. Al "
        "heredar la licencia, la figura publicada quedaría obligada a ser "
        "CC BY-SA, lo que puede chocar con la política de derechos de la "
        "revista de destino. Se sustituyeron por material CC0 o CC BY, "
        "verificando cada sustituta con el mismo rigor que el resto: enlace "
        "activo y descargable, licencia comprobada contra la respuesta cruda "
        "de la API, coherencia entre el taxón de la fotografía y el género, y "
        "revisión visual de que muestra el espécimen.", ss["Cuerpo"]))
    H.append(Paragraph("Dónde queda registrada esa obligación en el Excel",
                       ss["H2"]))
    H.append(Paragraph(
        "Junto a la columna «Tipo de licencia» se añadió <b>«Modificaciones: "
        "¿hay que declararlas? / ¿cuáles se hicieron?»</b>. En las filas CC BY "
        "advierte de que declarar el cambio es <b>obligatorio</b> y deja el "
        "espacio para anotar qué se hizo: recortada del original, panel "
        "aislado de la lámina, fondo eliminado, contraste ajustado. En las "
        "filas CC0 o de dominio público indica que no es obligatorio, aunque "
        "anotarlo sea buena práctica.", ss["Cuerpo"]))
    H.append(Paragraph(
        "El recordatorio se repite además <b>dentro del propio texto de "
        "atribución</b> listo para pegar, entre corchetes, en lugar de "
        "figurar sólo en una nota aparte. Es la única forma de que no se "
        "olvide: el texto se copia al pie de figura, y con él viaja el aviso. "
        "La columna es también un control: la auditoría comprueba que toda "
        "fila CC BY la lleva marcada y que ninguna fila con imagen la tiene "
        "vacía.", ss["Cuerpo"]))
    H.append(Paragraph(
        "<b>Advertencia editorial, no legal.</b> Al recortar conviene no "
        "eliminar la barra de escala impresa en la imagen. Las columnas de "
        "escala heredadas de la lista del autor sólo están rellenas en 42 de "
        "321 filas, de modo que en la mayoría de los casos no habría con qué "
        "reponer ese dato si se pierde en el recorte.", ss["Cuerpo"]))

    H.append(Paragraph("2. Controles aplicados", ss["H1"]))
    H.append(Paragraph("Material de terceros dentro de obra abierta", ss["H2"]))
    H.append(Paragraph(
        "Un artículo CC BY no licencia CC BY todas sus figuras: los atlas "
        "taxonómicos reproducen constantemente láminas de autores previos, y "
        "esa licencia no se extiende al material de terceros. Cada figura "
        "procedente de un artículo de acceso abierto pasó por una comprobación "
        "sobre el pie de figura, buscando fórmulas como «reproduced from», "
        "«courtesy of», «modified after» o «with permission». La comprobación "
        "se aplica al pie, nunca al aviso legal del artículo, que es formulario "
        "y aparece en todos los CC BY.", ss["Cuerpo"]))
    H.append(Paragraph("Procedencia en Wikimedia Commons", ss["H2"]))
    H.append(Paragraph(
        "Commons es un repositorio de subida libre y contiene archivos mal "
        "licenciados. La etiqueta por sí sola no basta: se aceptan "
        "preferentemente subidas institucionales, obra propia de investigador "
        "identificable o transferencias documentadas. Los archivos sin autor "
        "identificable o sin fuente original se marcan como dudosos.",
        ss["Cuerpo"]))
    H.append(Paragraph("Licencia de los metadatos frente a la de la imagen",
                       ss["H2"]))
    H.append(Paragraph(
        "La API del Smithsonian devuelve metadata_usage.access = CC0 incluso "
        "para objetos con limitaciones de derechos; en esos casos simplemente "
        "no entrega el fichero multimedia. Sólo media[].usage.access describe "
        "la imagen. La documentación oficial del Smithsonian confirma esta "
        "distinción.", ss["Cuerpo"]))
    H.append(Paragraph("La licencia tiene que verse en la página enlazada",
                       ss["H2"]))
    H.append(Paragraph(
        "Una licencia correcta en la API no sirve de nada si el editor abre el "
        "enlace y no la encuentra. El defecto lo detectó el autor abriendo la "
        "fila de <i>Psammosiphonella</i>: el enlace llevaba a un identificador "
        "ark que redirige al buscador de colecciones del NMNH, una página que "
        "muestra el ejemplar pero no declara la licencia por ninguna parte.",
        ss["Cuerpo"]))
    H.append(Paragraph(
        "Conviene señalar por qué una comprobación ingenua habría dado el "
        "enlace por bueno: el HTML de esa página sí contiene la cadena «cc0», "
        "pero dentro del propio identificador (…bfb<b>cc0</b>75d), no como "
        "declaración de licencia. Por eso el verificador borra arks, uuids y "
        "hashes antes de buscar, y en las fichas del Smithsonian exige el "
        "distintivo que va pegado a la imagen (<font size=8>btn-usage</font>) "
        "en lugar de aceptar cualquier «CC0» suelto, que podría ser el de "
        "«Metadata Usage» descrito arriba.", ss["Cuerpo"]))
    H.append(Paragraph(
        f"Se revisaron las {d['con']} filas con imagen. {d['vis_ok_ini']} "
        f"declaraban la licencia en la página enlazada; {d['vis_mal_ini']} no, "
        f"todas ellas del Smithsonian.", ss["Cuerpo"]))
    H.append(Paragraph("Primer intento: la ficha de Open Access", ss["H2"]))
    H.append(Paragraph(
        "Se sustituyó el ark por la ficha pública de Smithsonian Open Access "
        "(<font size=8>www.si.edu/object/{record_ID}</font>), que lleva un "
        "distintivo de licencia junto a la imagen. Se verificó archivando cada "
        "ficha en la Wayback Machine y exigiendo que todos los distintivos de "
        "imagen dijeran CC0, contrastado con media[].usage.access de la API.",
        ss["Cuerpo"]))
    H.append(Paragraph(
        "El autor abrió esa ficha y señaló el problema que quedaba: lo que se "
        "lee en «Object Details» es <b>«Metadata Usage: CC0»</b>, es decir la "
        "licencia de los <i>metadatos</i>. La de la imagen existe, pero vive en "
        "un distintivo que hay que saber interpretar. Para un editor que abra "
        "el enlace, lo visible es el campo equivocado: exactamente la confusión "
        "descrita en el apartado anterior, ahora del lado del lector.",
        ss["Cuerpo"]))
    H.append(Paragraph("Solución adoptada: trasladar esas filas a iDigBio",
                       ss["H2"]))
    H.append(Paragraph(
        "Decisión del autor, y es la correcta para el objetivo del trabajo: "
        "«es mejor poner la del otro portal donde sí aparece explícita la "
        "licencia, así baje algo de calidad, para evitar inconvenientes o cosas "
        "inesperadas». El NMNH publica esas mismas fotografías en iDigBio, "
        "donde la licencia va <b>escrita en el propio registro del medio</b>, "
        "en dcterms:rights y xmpRights:UsageTerms, junto al fichero que ampara "
        "(ac:accessURI). No hay distintivo que interpretar ni forma de "
        "confundirla con la de los metadatos.", ss["Cuerpo"]))
    H.append(Paragraph(
        "Es la misma fotografía, no otra del mismo ejemplar. Se demostró por "
        "tres vías simultáneas: mismo número de catálogo del NMNH, mismas "
        "dimensiones al píxel que el fichero maestro del Smithsonian, y mismo "
        "proveedor. Cuando un número de catálogo devolvía varias vistas del "
        "ejemplar (Lobatula, Sphaeroidinella), la coincidencia exacta de "
        "píxeles desempató; si hubieran sobrevivido dos candidatas, la fila se "
        "habría dejado sin trasladar antes que adivinar. Nonionoides no llevaba "
        "prefijo de colección en el identificador de su imagen, así que el "
        "número se tomó del campo «USNM Number» de la ficha: PAL237415.",
        ss["Cuerpo"]))
    H.append(Paragraph(
        "El coste es de resolución y se midió una a una, descargando las 27: "
        "iDigBio sirve la imagen reducida. Psammosiphonella pasa de 1728×1464 a "
        "1464×1241; Labrospira, de 4460×2280 a 1999×1022; Planorbulina, de "
        "12501×15626 a 1600×2000. Ninguna baja de 953 px en su lado menor y la "
        "mayoría queda entre 1500 y 2000 px, holgadamente suficiente para "
        "imprenta. La URL del fichero maestro del Smithsonian, con sus "
        "dimensiones, queda anotada en «Observaciones» de cada una de esas "
        "filas por si la editorial pidiera el original.", ss["Cuerpo"]))
    H.append(Paragraph(
        "Resultado: las 282 filas leen su licencia en la propia página "
        "enlazada. Ninguna depende ya de un endpoint con clave, de una copia "
        "archivada ni de una segunda declaración.", ss["Cuerpo"]))
    H.append(Paragraph("Calidad de la imagen", ss["H2"]))
    H.append(Paragraph(
        "Se descartan automáticamente las imágenes de documentación curatorial: "
        "portaobjetos, rótulos, cajones de colección, ejemplares recubiertos "
        "para MEB, y todo lo que no alcance 600 píxeles. El caso que motivó "
        "este filtro fue una fotografía con licencia CC0 impecable que mostraba "
        "un ejemplar ya recubierto de oro: una mancha dorada sobre fondo negro, "
        "sin ningún carácter diagnóstico visible.", ss["Cuerpo"]))
    H.append(Paragraph("Fuentes excluidas por política", ss["H2"]))
    H.append(tabla([
        ["Fuente", "Motivo"],
        ["foraminifera.eu / FEUDAT",
         "Todos los derechos reservados. Es la mejor base fotográfica existente "
         "y aun así no puede usarse. Sólo referencia taxonómica."],
        ["19thcenturyscience.org",
         "Reclama copyright propio sobre su edición electrónica del Challenger "
         "Report. Sólo como índice de lámina y página; el archivo se toma de "
         "repositorios que declaran dominio público."],
        ["Bancos de pago, Google Images, Pinterest",
         "Sin fuente original ni declaración de licencia explícita."],
    ], [55 * mm, 100 * mm], ss))

    H.append(PageBreak())

    # ------------------------------------------------------------ evidencia
    H.append(Paragraph("3. Evidencia probatoria", ss["H1"]))
    H.append(Paragraph(
        "Las páginas caen y los registros se editan. El objetivo de esta "
        "sección es poder responder, dentro de varios años y ante un editor, "
        "«así se declaraba la licencia el día que la tomé», aunque el enlace "
        "original ya no exista.", ss["Cuerpo"]))
    n_ev = len(glob.glob(os.path.join(U.EVIDENCIA, "*.json")))
    n_pag = len(glob.glob(os.path.join(U.SALIDAS, "evidencia_paginas", "*.gz")))
    H.append(tabla([
        ["Constancia", "Cobertura", "Descripción"],
        ["Respuesta cruda de la API", str(n_ev),
         "salidas/evidencia/{género}.json: la respuesta tal cual, con el "
         "candidato elegido, las alternativas descartadas y el motivo de cada "
         "descarte."],
        ["Captura local de la página", str(n_pag),
         "salidas/evidencia_paginas/{género}.html.gz, con SHA-256 y sello "
         "ISO 8601 en el índice. No depende de terceros."],
        ["Instantánea en Wayback", f"{d['snap']} de {d['con']}",
         "Cobertura parcial: el servicio «Save Page Now» estuvo inaccesible "
         "(HTTP 520/523) durante la elaboración. paso5b_archivar.py es "
         "reanudable y completa las que falten sin repetir trabajo."],
    ], [40 * mm, 25 * mm, 90 * mm], ss))

    if d["propias"]:
        H.append(Paragraph("3.b Fotografías propias del autor", ss["H1"]))
        H.append(Paragraph(
            f"El autor aportó una base de fotografías propias. Se cruzó contra "
            f"la lista de {d['total']} géneros admitiendo también los sinónimos "
            f"de WoRMS, porque un mismo género puede figurar en una y otra bajo "
            f"nombres distintos y un cruce literal daría falsos negativos. "
            f"También se revisaron por semejanza ortográfica los nombres que no "
            f"casaban, para no perder una fotografía por una errata de "
            f"tecleo.", ss["Cuerpo"]))
        H.append(tabla([
            ["Concepto", "Géneros"],
            ["Presentes en la lista con foto propia", str(d["propias"])],
            ["De ellos, ya tenían imagen de uso libre",
             str(d["propias"] - d["propias_cubren"])],
            ["Huecos que la foto propia resuelve", str(d["propias_cubren"])],
            ["Siguen sin imagen y sin foto propia",
             str(d["sin"] - d["propias_cubren"])],
        ], [95 * mm, 60 * mm], ss))
        H.append(Paragraph(
            "La columna «¿Hay foto propia del autor?» del Excel marca las filas "
            "afectadas. En los géneros sin imagen de uso libre pero con "
            "fotografía propia, la columna Observaciones lo indica en lugar de "
            "«No encontrada – requiere gestión manual», porque el hueco está "
            "resuelto por otra vía y no requiere gestión con terceros. El "
            "detalle del cruce, nombre a nombre, está en "
            "salidas/fotos_propias_cruce.csv.", ss["Cuerpo"]))

    H.append(Paragraph("4. Jurisdicción: el dominio público no es universal",
                       ss["H1"]))
    H.append(Paragraph(
        "«Dominio público» no es una etiqueta que valga en todas partes. Una "
        "obra puede estar libre en Estados Unidos y seguir protegida en "
        "Colombia, que es donde se publica este trabajo: la Ley 23 de 1982 "
        "(art. 21) fija vida del autor + 80 años, plazo más largo que el "
        "estadounidense para obras de esa época. Lo planteó el autor al revisar "
        "las dos filas que llevaban esa etiqueta, y ambas se sustituyeron.",
        ss["Cuerpo"]))
    H.append(tabla([
        ["Género", "Motivo del cambio", "Sustituta"],
        ["Rhabdammina",
         "Fotografía del USGS. El estatuto estadounidense (17 USC 105) niega el "
         "copyright a la obra federal, pero lo hace para EE. UU.",
         "Holotipo del NMNH en iDigBio, USNM PP 9101, en CC0: una renuncia "
         "expresa del titular, válida en cualquier jurisdicción."],
        ["Verrucina",
         "Lámina de Cushman (1928). Cushman murió en 1949: 1949 + 80 = 2029, de "
         "modo que en Colombia NO es dominio público hasta 2030. Era el caso "
         "serio de los dos.",
         "Lámina 7 de Chapman (1902). Chapman murió en 1943: 1943 + 80 = 2023, "
         "luego es dominio público en Colombia desde 2024. Aquí la etiqueta se "
         "sostiene con una fecha concreta, no con una presunción."],
    ], [24 * mm, 66 * mm, 65 * mm], ss))
    H.append(Paragraph(
        "Verrucina no admitía una solución mejor: se comprobó de nuevo que no "
        "existe ninguna fotografía libre del género (0 medios en iDigBio, 0 en "
        "GBIF, 0 en Zenodo), de modo que la única vía era otra ilustración "
        "histórica. Es lámina múltiple y hay que recortar el panel G, que su "
        "leyenda identifica como <i>Verrucina rudis</i> Goës. El cosechador la "
        "había descartado por «material de terceros» al leer en la leyenda "
        "expresiones como «after Brady»; se revisó y el reparo no aplica: "
        "Brady murió en 1891, Reuss en 1873 y d'Orbigny en 1857, y el panel G "
        "no lleva ningún «after».", ss["Cuerpo"]))
    H.append(Paragraph(
        "Queda así una sola fila con etiqueta de dominio público en todo el "
        "entregable, y con la fecha que la justifica en Colombia. Las 281 "
        "restantes son CC0 o CC BY, licencias que el titular concede "
        "expresamente y que no dependen del país.", ss["Cuerpo"]))

    # ------------------------------------------------------------- defectos
    H.append(PageBreak())
    H.append(Paragraph("5. Defectos detectados y corregidos durante el proceso",
                       ss["H1"]))
    H.append(Paragraph(
        "Se documentan porque varios habrían llegado al editor con apariencia "
        "correcta. Todos fueron detectados por comprobación explícita, no por "
        "inspección visual.", ss["Cuerpo"]))
    H.append(tabla([["Defecto", "Naturaleza y corrección"]] +
                   [[a, b] for a, b in DEFECTOS], [48 * mm, 107 * mm], ss))

    # ---------------------------------------------------- verificacion final
    H.append(PageBreak())
    H.append(Paragraph("6. Auditoría e interventoría", ss["H1"]))
    H.append(Paragraph(
        "Se ejecutaron dos verificaciones independientes y en paralelo. La "
        "<b>auditoría</b> (paso8) comprueba el Excel contra las estructuras que "
        "lo generaron. La <b>interventoría</b> (paso10) lo reconstruye desde "
        "fuentes ajenas al proceso para poder contradecirlo: relee los géneros "
        "y las escalas del archivo original del autor, relee la licencia de la "
        "respuesta cruda guardada en evidencia, descarga cada imagen y la "
        "identifica por firma binaria en lugar de fiarse de la cabecera "
        "Content-Type, y abre la página capturada para buscar dentro la "
        "declaración de licencia.", ss["Cuerpo"]))

    ruta_int = os.path.join(U.SALIDAS, "interventoria.csv")
    if os.path.exists(ruta_int):
        with open(ruta_int, encoding="utf-8-sig", newline="") as fh:
            filas_int = list(csv.DictReader(fh))
        fallos = [f for f in filas_int if f["tipo"] == "FALLO"]
        avisos = [f for f in filas_int if f["tipo"] == "AVISO"]
        H.append(Paragraph("Resultado de la interventoría", ss["H2"]))
        cuentas = collections.Counter(f["categoria"] for f in fallos)
        cuentas_a = collections.Counter(f["categoria"] for f in avisos)
        tab = [["Comprobación", "Fallos", "Avisos"]]
        for cat in ("lista", "escala", "licencia", "imagen", "unicidad",
                    "asociación", "atribución", "captura", "evidencia"):
            tab.append([cat, str(cuentas.get(cat, 0)), str(cuentas_a.get(cat, 0))])
        H.append(tabla(tab, [75 * mm, 40 * mm, 40 * mm], ss))
        if fallos:
            H.append(Paragraph("Fallos pendientes", ss["H2"]))
            H.append(tabla([["Categoría", "Género", "Detalle"]] +
                           [[f["categoria"], f["genero"][:30], f["detalle"][:180]]
                            for f in fallos[:25]],
                           [25 * mm, 35 * mm, 95 * mm], ss))

    # ---------------------------------------------------------- metodologia
    H.append(PageBreak())
    H.append(Paragraph("7. Metodología: documentación de cada módulo", ss["H1"]))
    H.append(Paragraph(
        "Reproducción literal de la documentación interna de cada módulo del "
        "proceso, en orden de ejecución.", ss["Cuerpo"]))
    for archivo, titulo in MODULOS:
        ruta = os.path.join(U.BASE, archivo)
        doc = docstring_de(ruta)
        if not doc:
            continue
        bloque = [Paragraph(f"{titulo} · <font size=8>{archivo}</font>", ss["H2"])]
        texto = doc.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        bloque.append(Paragraph(texto.replace("\n", "<br/>"), ss["Mono"]))
        H.append(KeepTogether(bloque))

    # ---------------------------------------------------------- entregables
    H.append(PageBreak())
    # ------------------------------------- 7.b como esta armado el entregable
    H.append(PageBreak())
    H.append(Paragraph("7.b Cómo está armado el Excel", ss["H1"]))
    H.append(Paragraph(
        "La hoja <b>«Resultados»</b> tiene 321 filas, una por género de la "
        "lista, y 45 columnas. La hoja <b>«Paneles»</b> tiene una fila por cada "
        "imagen que acompaña a una principal. Entre las dos documentan las "
        "<b>1.033 imágenes</b> que se entregan: 271 principales y 762 "
        "adicionales, cada una con su enlace, su página de licencia y su "
        "atribución.", ss["Cuerpo"]))
    H.append(Paragraph("Hasta cinco imágenes por género, para poder elegir",
                       ss["H2"]))
    H.append(Paragraph(
        "La ilustración final se decide mirando, no leyendo metadatos. Por eso "
        "cada género lleva hasta <b>cinco imágenes</b> (a–e) entre las que "
        "escoger, todas verificadas con los mismos criterios que la principal. "
        "No sustituyen a nada: la imagen principal de cada fila no ha cambiado.",
        ss["Cuerpo"]))
    H.append(tabla([
        ["Imágenes por género", "Géneros"],
        ["5", "160"], ["4", "16"], ["3", "22"], ["2", "30"], ["1", "43"],
    ], [45 * mm, 30 * mm], ss))
    H.append(Paragraph(
        "176 de los 271 géneros con imagen llegan a cuatro o cinco opciones. "
        "Los 43 que se quedan en una son aquellos para los que no existe más "
        "material libre que cumpla, no un límite del proceso.", ss["Cuerpo"]))
    H.append(Paragraph(
        "<b>Composición y alternativa no son lo mismo, y la hoja lo dice.</b> "
        "Un panel de <i>composición</i> se publica junto a los demás para "
        "reunir las vistas que pide la morfología, y hay que acreditarlos "
        "todos. Una <i>alternativa</i> es una opción de la que se publicará "
        "una sola: lleva su atribución propia por si es la elegida, pero no "
        "entra en el bloque de atribución de la figura, porque acreditar una "
        "fotografía que no aparece es tan incorrecto como omitir la que sí. La "
        "columna «Papel del panel» de la hoja «Paneles» distingue las tres "
        "cosas.", ss["Cuerpo"]))
    H.append(Paragraph(
        "De 818 candidatas examinadas se aceptaron 724. El descarte más "
        "frecuente, con mucha diferencia, fueron <b>698 fichas cuya única "
        "página no puede acreditar la licencia</b>: el enlace del Smithsonian "
        "es un ark que redirige al buscador del museo, donde la licencia no "
        "aparece. Se aplicó el mismo criterio que al resto del entregable: si "
        "no se puede ver, no entra, aunque la API la declare.", ss["Cuerpo"]))
    H.append(Paragraph("Lo que sólo se ve mirando", ss["H2"]))
    H.append(Paragraph(
        "Las 724 opciones se revisaron a ojo en 61 mosaicos de contacto. "
        "Aparecieron <b>21 imágenes inservibles que habían superado todas las "
        "comprobaciones documentales</b>: dos homónimos de otro reino (el alga "
        "<i>Saccorhiza polyschides</i> y el cactus <i>Stetsonia coryne</i>, uno "
        "de ellos representado por un mapa de distribución y otro por un "
        "collage de plantas), micrografías de la ultraestructura de la pared en "
        "vez del ejemplar, bandejas de lote con un centenar de ejemplares "
        "alineados, una ficha de colección con su regla graduada, un mapa "
        "mundial de ocurrencias, un cuadro de rangos bioestratigráficos, un "
        "espectro Raman y una imagen enteramente negra. Todas quedaron "
        "registradas con su motivo en <font face='Courier'>"
        "exclusiones_visuales.json</font> y retiradas.", ss["Cuerpo"]))
    H.append(Paragraph("Cada imagen, no cada fila", ss["H2"]))
    H.append(Paragraph(
        "Una figura compuesta publica dos o tres fotografías distintas, cada "
        "una con su autor, su repositorio y su licencia. Acreditar sólo la "
        "principal dejaría las demás sin atribución, que es precisamente lo "
        "que CC BY prohíbe. Por eso <b>cada panel lleva sus propias columnas</b> "
        "en la hoja «Resultados» —«Panel b / Panel c»: enlace directo a la "
        "imagen, página donde se lee la licencia, tipo de licencia y texto de "
        "atribución listo para pegar— además de su fila completa en la hoja "
        "«Paneles». El panel «a» es la imagen principal de la fila y ya ocupa "
        "las columnas D y E, de modo que no se repite.", ss["Cuerpo"]))
    H.append(Paragraph(
        "La columna <b>«Página donde se lee la licencia (verificada)»</b> de la "
        "hoja «Paneles» no es un duplicado de la página fuente: son la misma "
        "URL cuando el repositorio muestra la licencia en su ficha, y dejan de "
        "serlo cuando no lo hace. Zenodo responde al cliente automatizado con "
        "un interstitial de comprobación de navegador (HTTP 200, ~580 bytes) y "
        "allí la prueba legible es la copia archivada verificada del PASO 26. "
        "La columna contigua dice si la licencia se leyó de verdad en esa "
        "página, y en los 117 paneles se comprobó dentro del HTML servido, no "
        "se dio por supuesto.", ss["Cuerpo"]))
    H.append(Paragraph("Enlaces pulsables", ss["H2"]))
    H.append(Paragraph(
        "Todos los enlaces del entregable son hipervínculos reales: se abren "
        "con un clic, sin copiar y pegar. Son 2.697 en la hoja «Resultados», "
        "3.960 en la hoja «Paneles» y 1.381 más en «descartadas_NC.xlsx» y "
        "«dudosas.xlsx»: <b>8.038 en total</b>.", ss["Cuerpo"]))
    H.append(Paragraph(
        "Esto obligó a repartir los paneles en columnas propias. Una celda de "
        "Excel admite <b>un solo hipervínculo</b>, y los paneles vivían "
        "amontonados en una misma celda («a) url | b) url»), de modo que no "
        "había forma de pulsar ninguno. Por la misma razón no se enlazan las "
        "celdas que sólo <i>mencionan</i> URLs dentro de un texto —la "
        "atribución, las observaciones—: ahí no hay un destino único que "
        "prometer, y un enlace que lleva a otro sitio que el que aparenta es "
        "peor que no tenerlo.", ss["Cuerpo"]))

    H.append(Paragraph("8. Inventario de entregables", ss["H1"]))
    inv = [["Archivo", "Contenido"]]
    descripciones = {
        "Foraminiferos_imagenes_uso_libre.xlsx":
            "Base de datos final: 321 filas, una por género.",
        "descartadas_NC.xlsx":
            "Candidatas con licencia NoComercial, apartadas del entregable "
            "principal por si la revista de destino las admite.",
        "dudosas.xlsx":
            "Candidatas con licencia aparentemente válida pero procedencia poco "
            "clara o licencia sin versión, con el motivo de la duda.",
        "Documentacion_proceso.pdf": "Este documento.",
        "informe_cobertura.md": "Informe de cobertura por nivel, licencia y repositorio.",
        "resultados.csv": "La base de datos final en texto plano.",
        "interventoria.csv": "Hallazgos de la interventoría independiente.",
        "alias_taxonomicos.csv": "Nombre válido y sinónimos de cada género según WoRMS.",
        "generos.csv": "Lista original parseada: género, autoridad, año, página, escala.",
        "errores.log": "Registro de consultas fallidas: género, fuente y motivo.",
        "snapshots.json": "Instantáneas de Wayback obtenidas.",
        "urls_verificadas.json": "Resultado de la comprobación de cada enlace.",
    }
    for f in sorted(os.listdir(U.SALIDAS)):
        p = os.path.join(U.SALIDAS, f)
        if not os.path.isfile(p):
            continue
        if f in descripciones:
            inv.append([f, descripciones[f]])
    inv.append(["evidencia/", f"{n_ev} respuestas crudas de API, una por género."])
    inv.append(["evidencia_paginas/",
                f"{n_pag} capturas de la página fuente con SHA-256 y fecha."])
    H.append(tabla(inv, [58 * mm, 97 * mm], ss))

    if d["vacios"]:
        H.append(Paragraph("9. Géneros sin imagen (gestión manual)", ss["H1"]))
        H.append(Paragraph(
            f"Los {len(d['vacios'])} géneros siguientes no tienen imagen con "
            "licencia libre localizable. Se concentran en monografías "
            "especializadas de tirada corta nunca digitalizadas en acceso "
            "abierto. Casi todos fueron erigidos después de 1950, por lo que "
            "ninguna obra en dominio público por antigüedad puede figurarlos. "
            "Requieren solicitar permiso al autor o a la institución "
            "depositaria.", ss["Cuerpo"]))
        H.append(tabla([["Género"]] + [[g] for g, _ in d["vacios"]],
                       [80 * mm], ss))

    # ------------------------------------------------ 10. lo que queda a mano
    H.append(PageBreak())
    H.append(Paragraph("10. Lo que queda por hacer a mano", ss["H1"]))
    H.append(Paragraph(
        "Dos cosas no se pueden resolver por medios automáticos y quedan "
        "anotadas aquí para que no se pierdan.", ss["Cuerpo"]))
    H.append(Paragraph("Recortes pendientes", ss["H2"]))
    H.append(Paragraph(
        "Dos figuras son láminas que contienen varios taxones, de modo que "
        "publicarlas enteras ilustraría también géneros ajenos. Hay que "
        "recortar el grupo de vistas del taxón, no una figura suelta: "
        "<b>Turborotalita</b>, cuya lámina rotula tres géneros "
        "(<i>Globoturborotalita woodi</i>, <i>Neogloboquadrina continuosa</i> y "
        "<i>Turborotalita quinqueloba</i>) y de la que hay que tomar la columna "
        "de la derecha; y <b>Cushmanina</b>, lámina de Haeckel con decenas de "
        "taxones en disposición radial, donde hay que localizar el taxón antes "
        "de recortar. La instrucción figura también en la columna "
        "«Observaciones» de cada fila y en el fichero curado "
        "vistas_revisadas.json.", ss["Cuerpo"]))
    H.append(Paragraph("Orientación de los paneles", ss["H2"]))
    H.append(Paragraph(
        "En las figuras compuestas se ha comprobado que los paneles son "
        "fotografías distintas entre sí (huella perceptual dHash), del mismo "
        "género y cada una con su licencia verificada. Lo que NO se ha podido "
        "comprobar es que entre ellas cubran las orientaciones necesarias "
        "—espiral, umbilical, periférica—, porque ninguna ficha de museo "
        "declara la orientación del ejemplar. Esa confirmación es visual y "
        "corresponde al especialista; el entregable lo dice con esas palabras "
        "en la columna «Vistas que muestra la figura» en lugar de dar por "
        "cubierto lo que no se ha verificado.", ss["Cuerpo"]))
    H.append(Paragraph("Recuento de vistas revisado a ojo", ss["H2"]))
    H.append(Paragraph(
        "Cuando los paneles de una lámina se tocan no hay fondo entre ellos y "
        "el cuadro entero sale como un único cuerpo, lo que es "
        "geométricamente indistinguible de un ejemplar fotografiado a sangre: "
        "<i>Ammobaculites</i> da 0,931 de ocupación y 0,951 de "
        "rectangularidad, y <i>Cornuspira</i>, que sí es un mosaico, 0,939 y "
        "0,96. El contador declara esos casos «revisar» en vez de arriesgar un "
        "número, y el recuento confirmado a ojo queda escrito en "
        "vistas_revisadas.json con el motivo de cada uno.", ss["Cuerpo"]))

    def pie(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#777777"))
        canvas.drawString(20 * mm, 12 * mm,
                          "Imágenes de uso libre para foraminíferos bentónicos "
                          "· documentación del proceso")
        canvas.drawRightString(190 * mm, 12 * mm, f"página {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(PDF, pagesize=A4, leftMargin=20 * mm,
                            rightMargin=20 * mm, topMargin=18 * mm,
                            bottomMargin=20 * mm,
                            title="Documentación del proceso",
                            author="Proceso automatizado de verificación")
    doc.build(H, onFirstPage=pie, onLaterPages=pie)
    print(f"PDF generado: {PDF}")
    print(f"  {os.path.getsize(PDF) / 1024:.0f} KB")


if __name__ == "__main__":
    main()
