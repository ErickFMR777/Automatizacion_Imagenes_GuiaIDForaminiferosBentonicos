# -*- coding: utf-8 -*-
"""Clasificador de licencias.

Reescrito desde cero. El regex heredado `cc[\\s\\-_]?by(?![\\s\\-_]?nc)` solo
excluia NC y dejaba pasar CC BY-ND como si fuera CC BY: un fallo grave, porque
NoDerivatives prohibe la obra derivada y recortar una lamina PARA extraer una
figura es exactamente una obra derivada.

Aqui el analisis es por cadena de modificadores, no por negacion puntual:
se extrae el codigo completo (by / by-sa / by-nc-nd / zero...) y se decide
sobre el conjunto de modificadores. Añadir un modificador nuevo no rompe nada.

Estados devueltos:
  'libre'      -> va al entregable principal
  'nc'         -> va a descartadas_NC.xlsx
  'rechazada'  -> no se lleva a ningun entregable
  'dudosa'     -> licencia plausible pero incompleta (p.ej. sin version)
"""
import re
import unicodedata

# ---------------------------------------------------------------- constantes
URL_CC0 = "https://creativecommons.org/publicdomain/zero/1.0/"
URL_PDM = "https://creativecommons.org/publicdomain/mark/1.0/"

# Solo existe una version de CC0 y de Public Domain Mark: la 1.0.
# Por eso fijar la version cuando la API devuelve "CC0" a secas es legitimo.
_NOMBRES = {
    "by": "CC BY", "by-sa": "CC BY-SA", "by-nd": "CC BY-ND",
    "by-nc": "CC BY-NC", "by-nc-sa": "CC BY-NC-SA", "by-nc-nd": "CC BY-NC-ND",
}

# frases que declaran dominio publico
_DOMINIO_PUBLICO = [
    "public domain", "publicdomain/mark", "dominio publico", "pd-old",
    "pd-us", "pd-art", "no known copyright restrictions",
    "sin restricciones de derechos", "cc-pd-mark", "pdm 1.0",
    "public domain mark", "works of the united states government",
]

# rechazo explicito
_RECHAZO = [
    ("all rights reserved", "todos los derechos reservados"),
    ("todos los derechos reservados", "todos los derechos reservados"),
    ("rights reserved", "derechos reservados"),
    ("usage conditions apply", "Smithsonian: 'Usage Conditions Apply', no liberada"),
    ("usage conditions", "condiciones de uso restrictivas"),
    ("in copyright", "en copyright"),
    ("odbl", "ODbL: licencia de BASE DE DATOS, no cubre la imagen"),
    ("open database license", "ODbL: licencia de BASE DE DATOS, no cubre la imagen"),
    ("database contents license", "licencia de contenidos de base de datos"),
    ("non-free", "no libre"),
    ("noncommercial-noderiv", "ND"),
]

_VACIO = {"", "none", "null", "unspecified", "unsupported", "unknown",
          "not applicable", "n/a", "na", "sin licencia", "not specified"}


def _normalizar(texto):
    """Minusculas, sin acentos, espacios colapsados, y modificadores CC
    escritos en palabras convertidos a sus siglas."""
    if texto is None:
        return ""
    t = str(texto)
    t = unicodedata.normalize("NFKD", t)
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.lower()
    t = re.sub(r"<[^>]+>", " ", t)          # fragmentos HTML (Commons)
    t = re.sub(r"\s+", " ", t).strip()
    # 'Attribution-NonCommercial-NoDerivatives 4.0' -> 'by-nc-nd 4.0'
    t = t.replace("creative commons", "cc")
    t = re.sub(r"no[\s\-]?derivative[s]?", "nd", t)
    t = re.sub(r"no[\s\-]?deriv[s]?\b", "nd", t)
    t = re.sub(r"non[\s\-]?commercial", "nc", t)
    t = re.sub(r"share[\s\-]?alike", "sa", t)
    t = re.sub(r"\battribution\b", "by", t)
    return t


def _version(t):
    # sin \b: 'cc_by_nd_4.0' no tiene frontera de palabra antes del 4
    m = re.search(r"(?<![\d.])(\d\.\d)(?![\d.])", t)
    return m.group(1) if m else ""


# Señales de que el texto habla de una licencia Creative Commons. 'attribution'
# cuenta: es terminologia exclusiva de CC. Se evalua sobre el texto ORIGINAL
# porque la normalizacion convierte 'Attribution' en 'by' y borra la pista.
_SENAL_CC = re.compile(r"\bcc\b|\bccby\b|creative\s*commons|creativecommons"
                       r"|\battribution\b|\bcc[\s\-_]*by\b|\bcc[\s\-_]*0\b",
                       re.I)


def _codigo_desde_url(t):
    """Devuelve (codigo, version) leidos de una URL de creativecommons.org."""
    m = re.search(r"creativecommons\.org/licenses/([a-z][a-z\-]*)/(\d\.\d)", t)
    if m:
        return m.group(1), m.group(2)
    m = re.search(r"creativecommons\.org/licenses/([a-z][a-z\-]*)", t)
    if m:
        return m.group(1), ""
    if "creativecommons.org/publicdomain/zero" in t:
        return "zero", _version(t) or "1.0"
    if "creativecommons.org/publicdomain/mark" in t:
        return "mark", "1.0"
    return None, ""


def _codigo_desde_texto(t, senal_cc):
    """Extrae la cadena completa de modificadores tras 'cc by'.

    `senal_cc` evita que la preposicion inglesa 'by' de un texto cualquiera
    ('photo by John Smith') se interprete como licencia CC BY.
    """
    # 'cc-zero' es el identificador que usa Zenodo para CC0 1.0
    if re.search(r"\bcc[\s\-_]*(?:0|zero)\b", t):
        return "zero", _version(t) or "1.0"
    m = re.search(r"\b(?:cc[\s\-_]*)?by((?:[\s\-_]*(?:nc|sa|nd))+)", t)
    if not m:
        m = re.search(r"\b(?:cc[\s\-_]*)?by\b", t)
    if m and (senal_cc or m.group(0).replace(" ", "").startswith("cc")):
        mods = re.findall(r"nc|sa|nd", m.group(1) if m.lastindex else "")
        # orden canonico CC: by-nc-sa / by-nc-nd
        orden = [x for x in ("nc", "sa", "nd") if x in mods]
        return "-".join(["by"] + orden), _version(t)
    return None, ""


def clasificar(*textos):
    """Clasifica a partir de uno o varios textos (nombre, URL, terminos de uso).

    Devuelve dict con: estado, id, url, nivel, requiere_atribucion,
    share_alike, motivo.
    """
    partes = [str(x) for x in textos if x not in (None, "")]
    bruto = " | ".join(partes)
    t = _normalizar(bruto)

    if not t or t in _VACIO or all(_normalizar(p) in _VACIO for p in partes):
        return _res("rechazada", "", "", 99, motivo="sin licencia declarada")

    # 1) ND se decide ANTES que nada: ninguna otra senal lo rescata.
    senal_cc = bool(_SENAL_CC.search(bruto))
    codigo, version = _codigo_desde_url(t)
    if codigo is None:
        codigo, version = _codigo_desde_texto(t, senal_cc)

    if codigo and "nd" in codigo.split("-"):
        return _res("rechazada", _etiqueta(codigo, version),
                    _url_cc(codigo, version), 99,
                    motivo="NoDerivatives: prohibe la obra derivada; recortar "
                           "una figura de una lamina lo es")

    # 2) rechazos explicitos por frase (ODbL, todos los derechos reservados...)
    #
    # Una declaracion restrictiva NO puede ser anulada por una licencia
    # permisiva hallada en otro campo. Caso real: un registro de GBIF traia
    # media.license = 'Usage Conditions Apply' (la formula restrictiva del
    # Smithsonian para la IMAGEN) junto a license = CC0 del CONJUNTO DE DATOS.
    # Al concatenar ambos textos, la URL de CC0 ganaba y la imagen entraba en
    # el entregable como libre. La licencia del dataset no licencia la imagen.
    for aguja, motivo in _RECHAZO:
        if aguja in t:
            return _res("rechazada", "", "", 99, motivo=motivo)

    # 3) CC0 / dominio publico
    if codigo == "zero":
        return _res("libre", "CC0 1.0", URL_CC0, 1, motivo="",
                    atribucion=False)
    if codigo == "mark":
        return _res("libre", "Public Domain Mark 1.0", URL_PDM, 1,
                    atribucion=False)
    if any(f in t for f in _DOMINIO_PUBLICO):
        # Se da la URL del Public Domain Mark. No es una licencia -el dominio
        # publico no se licencia- pero es la referencia publica de lo que la
        # ficha declara, y sin ella la fila quedaba sin ningun enlace que
        # explicase su condicion. La jurisdiccion sigue siendo cosa aparte:
        # el PASO 19 exige que el plazo se sostenga en Colombia, no en EE. UU.
        return _res("libre", "Dominio publico", URL_PDM, 1, atribucion=False,
                    motivo="")

    # 4) familia CC BY
    if codigo and codigo.startswith("by"):
        mods = codigo.split("-")[1:]
        etiqueta = _etiqueta(codigo, version)
        url = _url_cc(codigo, version)
        if "nc" in mods:
            return _res("nc", etiqueta, url, 90,
                        motivo="NoComercial: fuera del entregable principal")
        if not version:
            return _res("dudosa", etiqueta, url,
                        3 if "sa" in mods else 2,
                        share_alike="sa" in mods,
                        motivo="licencia sin numero de version; hay que fijarla "
                               "en la pagina fuente")
        if "sa" in mods:
            return _res("libre", etiqueta, url, 3, share_alike=True,
                        motivo="ShareAlike: la obra derivada hereda la licencia")
        return _res("libre", etiqueta, url, 2)

    return _res("rechazada", "", "", 99,
                motivo=f"licencia no reconocida: {bruto[:80]!r}")


def _etiqueta(codigo, version):
    base = _NOMBRES.get(codigo, "CC " + codigo.upper())
    return f"{base} {version}".strip()


def _url_cc(codigo, version):
    if codigo == "zero":
        return URL_CC0
    if codigo == "mark":
        return URL_PDM
    if not version:
        return f"https://creativecommons.org/licenses/{codigo}/"
    return f"https://creativecommons.org/licenses/{codigo}/{version}/"


def _res(estado, ident, url, nivel, motivo="", atribucion=True,
         share_alike=False):
    return {
        "estado": estado,
        "id": ident,
        "url": url,
        "nivel": nivel,
        "requiere_atribucion": "Si" if atribucion and estado != "rechazada" else "No",
        "share_alike": share_alike,
        "motivo": motivo,
    }


# ------------------------------------------------------- obra federal EE.UU.
_FEDERALES = ("usgs", "u.s. geological survey", "united states geological survey",
              "noaa", "usnm", "smithsonian", "national museum of natural history",
              "u.s. national museum", "united states national museum")


def es_agencia_federal_eeuu(*textos):
    t = _normalizar(" ".join(str(x) for x in textos if x))
    return any(f in t for f in _FEDERALES)


# --------------------------------------------------------------- bateria
BATERIA = [
    # (entrada, estado esperado, id esperado)
    ("CC0 1.0", "libre", "CC0 1.0"),
    ("CC BY 4.0", "libre", "CC BY 4.0"),
    ("CC BY-SA 3.0", "libre", "CC BY-SA 3.0"),
    ("CC BY-ND 4.0", "rechazada", None),
    ("CC BY-NC-ND 4.0", "rechazada", None),
    ("CC BY-NC 4.0", "nc", "CC BY-NC 4.0"),
    ("ODbL", "rechazada", None),
    ("All rights reserved", "rechazada", None),
    ("", "rechazada", None),
    # variantes reales vistas en las sondas del PASO 2
    ("http://creativecommons.org/licenses/by-nc/4.0/", "nc", "CC BY-NC 4.0"),
    ("http://creativecommons.org/licenses/by/4.0/legalcode", "libre", "CC BY 4.0"),
    ("https://creativecommons.org/publicdomain/zero/1.0/", "libre", "CC0 1.0"),
    ("CC0", "libre", "CC0 1.0"),
    ("Public domain", "libre", "Dominio publico"),
    ("cc by", "dudosa", "CC BY"),
    ("cc-by-4.0", "libre", "CC BY 4.0"),
    ("Creative Commons Attribution 4.0 International", "libre", "CC BY 4.0"),
    ("Attribution-NonCommercial-NoDerivatives 4.0 International",
     "rechazada", None),
    ("Attribution-NoDerivs 3.0 Unported", "rechazada", None),
    ("Attribution-ShareAlike 4.0 International", "libre", "CC BY-SA 4.0"),
    ("https://creativecommons.org/licenses/by-nc-sa/3.0/", "nc", "CC BY-NC-SA 3.0"),
    ("Usage Conditions Apply", "rechazada", None),
    ("No known copyright restrictions", "libre", "Dominio publico"),
    ("UNSPECIFIED", "rechazada", None),
    ("CC BY-ND", "rechazada", None),
    ("cc_by_nd_4.0", "rechazada", None),
    ("Open Database License (ODbL) v1.0", "rechazada", None),
    ("PD-old-100-expired", "libre", "Dominio publico"),
    # adversarios: 'by' en prosa NO puede leerse como CC BY
    ("Photograph by John Smith", "rechazada", None),
    ("Image provided by the author", "rechazada", None),
    ("Reproduced by permission of the publisher", "rechazada", None),
    ("cc_by_nd_4.0", "rechazada", "CC BY-ND 4.0"),
    ("CC BY-NC-SA", "nc", "CC BY-NC-SA"),
    ("Free Art License", "rechazada", None),
    ("GNU FDL", "rechazada", None),
]

# Casos de PRECEDENCIA: cuando conviven varios textos, la declaracion
# restrictiva de la IMAGEN manda sobre la licencia permisiva del CONJUNTO DE
# DATOS. Se prueban con clasificar(*varios).
BATERIA_PRECEDENCIA = [
    (("Usage Conditions Apply",
      "http://creativecommons.org/publicdomain/zero/1.0/legalcode"), "rechazada"),
    (("All rights reserved", "https://creativecommons.org/licenses/by/4.0/"),
     "rechazada"),
    (("CC0", "http://creativecommons.org/publicdomain/zero/1.0/legalcode"),
     "libre"),
    (("", "http://creativecommons.org/licenses/by/4.0/"), "libre"),
    (("cc-zero",), "libre"),
    (("cc-by-sa-4.0",), "libre"),
]


def probar():
    fallos = 0
    print(f"{'entrada':<52} {'estado':<10} {'id':<20} ok")
    print("-" * 92)
    for entrada, esp_estado, esp_id in BATERIA:
        r = clasificar(entrada)
        ok = (r["estado"] == esp_estado) and (esp_id is None or r["id"] == esp_id)
        if not ok:
            fallos += 1
        print(f"{entrada[:50]!r:<52} {r['estado']:<10} {r['id']:<20} "
              f"{'OK' if ok else 'FALLO esperaba ' + esp_estado + '/' + str(esp_id)}")
    print("-" * 92)
    if fallos:
        print(f"*** {fallos} FALLO(S) - no usar el clasificador hasta corregir")
    else:
        print(f"Bateria superada: {len(BATERIA)}/{len(BATERIA)}")
    # comprobacion clave: ninguna variante ND puede pasar como libre
    for nd in ("CC BY-ND 4.0", "CC BY-NC-ND 4.0", "by-nd", "cc by nd 2.0",
               "Attribution-NoDerivatives 4.0",
               "https://creativecommons.org/licenses/by-nd/3.0/"):
        r = clasificar(nd)
        assert r["estado"] == "rechazada", f"ND colado como {r['estado']}: {nd}"
    print("Verificacion anti-ND: ninguna variante ND se cuela como libre.")

    print("\n--- precedencia entre textos (imagen frente a conjunto de datos) ---")
    for entradas, esperado in BATERIA_PRECEDENCIA:
        r = clasificar(*entradas)
        ok = r["estado"] == esperado
        if not ok:
            fallos += 1
        print(f"  [{'OK ' if ok else 'FALLO'}] {str(entradas)[:64]:<66} "
              f"-> {r['estado']}/{r['id']}")
    if fallos:
        print(f"\n*** {fallos} FALLO(S)")
    return fallos == 0


if __name__ == "__main__":
    import sys
    sys.exit(0 if probar() else 1)
