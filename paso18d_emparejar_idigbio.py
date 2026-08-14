# -*- coding: utf-8 -*-
"""PASO 18d - Segunda declaracion de licencia, comprobable por cualquiera.

El paso 18b dejo las 27 fichas del Smithsonian apuntando a
www.si.edu/object/{record_ID}, que muestra el distintivo de licencia junto a
la imagen. Eso resuelve lo que pedia el autor: un enlace donde un humano ve
la licencia. Queda un problema de COMPROBACION, no de derechos: ese dominio
rechaza a los clientes automatizados y su filtro alcanza a ratos al propio
rastreador de Internet Archive, asi que en varias filas la unica prueba que
se puede reunir por medios automaticos es la respuesta de la API.

El NMNH publica esas mismas fotografias en iDigBio, cuya ficha si declara la
licencia en el HTML que sirve y no bloquea a nadie. Este paso localiza esa
ficha y la anota como segunda declaracion de licencia.

Por que NO se cambia la imagen a iDigBio, que seria lo aparentemente obvio:
la URL que publica iDigBio entrega la imagen REDUCIDA. Se comprobo
descargandolas: Psammosiphonella pasa de 1728x1464 a 1464x1241, Labrospira de
4460x2280 a 1999x1022. El TIFF de ids.si.edu es el fichero maestro a
resolucion completa. Cambiar de fuente para ganar comodidad de verificacion
habria costado hasta la mitad de la resolucion en una publicacion impresa de
micrografias, que es justo lo que no se puede permitir.

Asi que cada fila queda con:
    imagen        el TIFF del Smithsonian, a resolucion completa
    pagina fuente la ficha de Open Access, que declara la licencia al lector
    corroboracion la ficha de iDigBio, que declara la misma licencia sobre la
                  misma fotografia y que cualquiera puede comprobar

Como se demuestra que es la misma fotografia (las tres cosas, no una):
  1. Mismo numero de catalogo del NMNH.
  2. Mismas dimensiones en pixeles que el fichero maestro. Dos fotografias
     distintas del mismo ejemplar no coinciden al pixel.
  3. Mismo proveedor (Smithsonian NMNH) y licencia CC0 en el medio.
Si algo falla, la fila se queda sin corroboracion y se dice.
"""
import json
import os
import re
import sys
import time

import requests

import forams_util as U
from licencias import clasificar

RUTA_ELEGIDOS = os.path.join(U.SALIDAS, "elegidos.json")
RUTA_INFORME = os.path.join(U.SALIDAS, "corroboracion_idigbio.json")

_ses = requests.Session()
_ses.headers.update({"User-Agent": U.UA})

# Numeros de catalogo del NMNH tal como aparecen incrustados en el id de la
# imagen: PAL208949, PP9156, CC56632, MO_641208...
#
# Sin \b delante y sin re.I a proposito. El codigo va pegado al nombre de la
# especie sin separador ("...glabraPAL208949para"), de modo que ahi no hay
# frontera de palabra; y va siempre en mayusculas, lo que evita que 'mo' o
# 'cc' dentro de un epiteto se confundan con un codigo de coleccion.
RE_CAT = re.compile(r"(PAL|PP|CC|MO|MRC)[_\s-]*(\d{3,9})")


def catalogo(cand):
    """Numero de catalogo, del id de la imagen o del resto de la ficha."""
    crudo = cand.get("_crudo") or {}
    for texto in ((crudo.get("media") or {}).get("id") or "",
                  crudo.get("title") or "",
                  json.dumps(crudo, ensure_ascii=False)):
        m = RE_CAT.search(str(texto))
        if m:
            return f"{m.group(1).upper()}{m.group(2)}"
    return _catalogo_por_api(crudo.get("id") or "")


def _catalogo_por_api(id_edan):
    """El numero declarado por el museo, cuando el id de la imagen no lo trae.

    Nonionoides es el caso: su imagen se llama ...nonionoides237415holo1, con
    el numero pero sin el prefijo de coleccion, de modo que no hay forma de
    saber si es PAL, PP o CC. La ficha si lo dice, en freetext.identifier
    bajo la etiqueta 'USNM Number'.
    """
    clave = U.clave_smithsonian()
    if not (id_edan and clave):
        return ""
    try:
        r = _ses.get("https://api.si.edu/openaccess/api/v1.0/content/" + id_edan,
                     params={"api_key": clave}, timeout=60)
        if r.status_code != 200:
            return ""
        ft = (r.json().get("response", {}).get("content", {})
              .get("freetext", {}).get("identifier", []))
    except (requests.RequestException, ValueError):
        return ""
    for it in ft:
        if "usnm" in str(it.get("label", "")).lower():
            m = RE_CAT.search(str(it.get("content", "")).upper())
            if m:
                return f"{m.group(1)}{m.group(2)}"
    return ""


def medios_por_catalogo(cat):
    for consulta in (f"usnm {cat.lower()}", cat.lower()):
        try:
            r = _ses.get("https://search.idigbio.org/v2/search/media",
                         params={"rq": json.dumps({"catalognumber": consulta}),
                                 "limit": 25}, timeout=60)
            if r.status_code != 200:
                continue
            j = r.json()
            if j.get("itemCount"):
                return [it["uuid"] for it in j.get("items", [])]
        except (requests.RequestException, ValueError, KeyError):
            pass
        time.sleep(0.4)
    return []


def ficha_medio(uuid):
    try:
        r = _ses.get(f"https://search.idigbio.org/v2/view/mediarecords/{uuid}",
                     timeout=60)
        if r.status_code == 200:
            return r.json()
    except (requests.RequestException, ValueError):
        pass
    return None


def evaluar(cand):
    cat = catalogo(cand)
    if not cat:
        return {"estado": "sin_catalogo"}
    uuids = medios_por_catalogo(cat)
    if not uuids:
        return {"estado": "sin_medio_en_idigbio", "catalogo": cat}

    quiero = (int(cand.get("ancho") or 0), int(cand.get("alto") or 0))
    if not all(quiero):
        return {"estado": "ficha_sin_dimensiones", "catalogo": cat}

    # Cuando el numero de catalogo devuelve varios medios (el ejemplar tiene
    # varias vistas), la coincidencia exacta de dimensiones desempata. Solo se
    # acepta si sobrevive UNO: si dos vistas midieran igual no habria forma de
    # saber cual es, y adivinar aqui seria peor que no corroborar.
    candidatos = []
    for uu in uuids[:25]:
        m = ficha_medio(uu)
        if not m:
            continue
        d = m.get("data", {})
        try:
            px = (int(d.get("exif:PixelXDimension") or 0),
                  int(d.get("exif:PixelYDimension") or 0))
        except ValueError:
            continue
        if px == quiero:
            candidatos.append((uu, d))
        time.sleep(0.2)

    if not candidatos:
        return {"estado": "ninguna_coincide_en_pixeles", "catalogo": cat,
                "medios_revisados": len(uuids), "buscado": f"{quiero[0]}x{quiero[1]}"}
    if len(candidatos) > 1:
        return {"estado": "varias_coinciden_en_pixeles", "catalogo": cat,
                "cuantas": len(candidatos)}

    uu, d = candidatos[0]
    prov = str(d.get("ac:providerLiteral") or "")
    if "smithsonian" not in prov.lower():
        return {"estado": "otro_proveedor", "catalogo": cat, "proveedor": prov}

    lic = clasificar(str(d.get("dcterms:rights") or ""),
                     str(d.get("xmpRights:UsageTerms") or ""))
    if lic.get("estado") != "libre" or not str(lic.get("id", "")).startswith("CC0"):
        return {"estado": "licencia_no_cc0", "catalogo": cat,
                "clasificada": lic.get("id")}

    return {
        "estado": "corroborado",
        "catalogo": cat,
        "uuid": uu,
        "pagina": f"https://portal.idigbio.org/portal/mediarecords/{uu}",
        "endpoint": f"https://search.idigbio.org/v2/view/mediarecords/{uu}",
        "titulo": d.get("dcterms:title") or "",
        "lic_id": lic.get("id"),
        "px": f"{quiero[0]}x{quiero[1]}",
        "imagen_idigbio": str(d.get("ac:accessURI") or ""),
        "proveedor": prov,
    }


def main():
    aplicar = "--aplicar" in sys.argv
    with open(RUTA_ELEGIDOS, encoding="utf-8") as fh:
        elegidos = json.load(fh)

    objetivo = [g for g, d in elegidos.items()
                if d and d.get("url_imagen")
                and (d.get("fuente") == "Smithsonian Open Access"
                     or "si.edu/object/" in str(d.get("url_pagina") or ""))]
    print(f"fichas del Smithsonian: {len(objetivo)}   "
          f"modo: {'APLICAR' if aplicar else 'ensayo (sin escribir)'}\n")

    informe, n_ok = {}, 0
    for i, genero in enumerate(objetivo, 1):
        res = evaluar(elegidos[genero])
        informe[genero] = res
        if res["estado"] == "corroborado":
            n_ok += 1
            print(f"[{i:2}/{len(objetivo)}] {genero:18} OK  {res['catalogo']:10} "
                  f"{res['px']:12} {res['titulo'][:42]}")
        else:
            print(f"[{i:2}/{len(objetivo)}] {genero:18} --  {res['estado']} "
                  f"{res.get('catalogo', '')}")

    print(f"\ncorroboradas en iDigBio: {n_ok} / {len(objetivo)}")

    if aplicar:
        for genero, res in informe.items():
            if res["estado"] != "corroborado":
                continue
            c = elegidos[genero]
            c["licencia_2a_pagina"] = res["pagina"]
            c["licencia_2a_endpoint"] = res["endpoint"]
            c["licencia_2a_nota"] = (
                f"la misma fotografía ({res['catalogo']}, {res['px']} px) está "
                f"publicada por el NMNH en iDigBio, cuya ficha declara "
                f"{res['lic_id']} de forma legible y comprobable")
        tmp = RUTA_ELEGIDOS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(elegidos, fh, indent=1, ensure_ascii=False)
        os.replace(tmp, RUTA_ELEGIDOS)
        print("selección actualizada")

    with open(RUTA_INFORME, "w", encoding="utf-8") as fh:
        json.dump(informe, fh, indent=1, ensure_ascii=False)
    print(f"informe: {RUTA_INFORME}")


if __name__ == "__main__":
    main()
