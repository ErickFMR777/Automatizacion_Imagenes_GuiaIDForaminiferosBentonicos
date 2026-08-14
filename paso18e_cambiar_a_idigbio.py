# -*- coding: utf-8 -*-
"""PASO 18e - Las 27 fichas del Smithsonian pasan a iDigBio.

Decision del autor, tomada tras abrir la ficha de Open Access y comprobar que
lo que se lee en «Object Details» es «Metadata Usage: CC0», es decir, la
licencia de los METADATOS. La licencia de la imagen esta en un distintivo
junto a la fotografia, que es lo que verifico el paso 18b, pero no es lo que
un editor encuentra al mirar la ficha. Textualmente: «es mejor poner la del
otro portal donde si aparece explicita la licencia, asi baje algo de calidad,
para evitar inconvenientes o cosas inesperadas».

Es la decision correcta para el objetivo del trabajo. En iDigBio la licencia
va escrita en el propio registro del medio, en dcterms:rights y
xmpRights:UsageTerms, junto al fichero que ampara (ac:accessURI). No hay
distintivo que interpretar ni riesgo de confundirla con la de los metadatos.

Que cambia y que no:
  - La fila pasa a tener como imagen la URL que iDigBio declara y ampara, y
    como pagina fuente la ficha de iDigBio.
  - Es LA MISMA fotografia: el paso 18d lo demostro por numero de catalogo del
    NMNH, dimensiones identicas al pixel y proveedor. No cambia el ejemplar ni
    el taxon, de modo que la revision visual y la coherencia taxonomica siguen
    valiendo.
  - El coste es de resolucion: iDigBio sirve la imagen reducida. Se midio una
    a una descargandolas; ninguna baja de 953 px en su lado menor y la mayoria
    queda entre 1500 y 2000 px, holgadamente suficiente para imprenta. El
    fichero maestro del Smithsonian queda anotado en «Observaciones» por si
    hiciera falta pedirlo.
  - _crudo pasa a ser el registro de iDigBio, porque es el que ahora acredita
    la licencia. El del Smithsonian se conserva como _crudo_smithsonian: es la
    constancia de como se llego hasta aqui y no se tira.
"""
import io
import json
import os
import sys
import time

import requests

import forams_util as U
from licencias import clasificar

RUTA_ELEGIDOS = os.path.join(U.SALIDAS, "elegidos.json")
RUTA_CORROB = os.path.join(U.SALIDAS, "corroboracion_idigbio.json")
RUTA_INFORME = os.path.join(U.SALIDAS, "cambio_a_idigbio.json")

_ses = requests.Session()
_ses.headers.update({"User-Agent": U.UA})


def medida_real(url):
    """Dimensiones que ENTREGA la URL, no las que declara la ficha.

    iDigBio publica en exif:PixelXDimension el tamaño del original, pero su
    accessURI lleva un parametro de escala. Anotar el tamaño declarado seria
    prometer al lector una resolucion que el enlace no da.
    """
    try:
        from PIL import Image
        r = _ses.get(url, timeout=150)
        if r.status_code != 200:
            return 0, 0, ""
        im = Image.open(io.BytesIO(r.content))
        return im.size[0], im.size[1], (im.format or "")
    except Exception:
        return 0, 0, ""


def main():
    aplicar = "--aplicar" in sys.argv
    with open(RUTA_ELEGIDOS, encoding="utf-8") as fh:
        elegidos = json.load(fh)
    with open(RUTA_CORROB, encoding="utf-8") as fh:
        corrob = json.load(fh)

    objetivo = [g for g, r in corrob.items()
                if r.get("estado") == "corroborado" and elegidos.get(g)]
    print(f"fichas a trasladar: {len(objetivo)}   "
          f"modo: {'APLICAR' if aplicar else 'ensayo (sin escribir)'}\n")

    informe = {}
    for i, genero in enumerate(objetivo, 1):
        c = elegidos[genero]
        r = corrob[genero]
        uuid = r["uuid"]

        resp = _ses.get(r["endpoint"], timeout=90)
        if resp.status_code != 200:
            print(f"[{i:2}/{len(objetivo)}] {genero:18} -- no se pudo leer el "
                  f"registro de iDigBio (HTTP {resp.status_code})")
            informe[genero] = {"estado": "sin_registro"}
            continue
        reg = resp.json()
        d = reg.get("data", {})
        acceso = str(d.get("ac:accessURI") or "")

        lic = clasificar(str(d.get("dcterms:rights") or ""),
                         str(d.get("xmpRights:UsageTerms") or ""))
        if lic.get("estado") != "libre":
            print(f"[{i:2}/{len(objetivo)}] {genero:18} -- la licencia de "
                  f"iDigBio no es libre: {lic.get('id')}")
            informe[genero] = {"estado": "licencia_no_libre", "lic": lic.get("id")}
            continue

        ancho, alto, formato = medida_real(acceso)
        if not (ancho and alto):
            print(f"[{i:2}/{len(objetivo)}] {genero:18} -- la imagen de iDigBio "
                  f"no se pudo descargar")
            informe[genero] = {"estado": "imagen_no_descargable"}
            continue

        antes = {"fuente": c.get("fuente"), "url_imagen": c.get("url_imagen"),
                 "url_pagina": c.get("url_pagina"),
                 "px": f"{c.get('ancho')}x{c.get('alto')}"}
        informe[genero] = {"estado": "trasladado", "antes": antes,
                           "ahora": {"fuente": "iDigBio", "url_imagen": acceso,
                                     "url_pagina": r["pagina"],
                                     "px": f"{ancho}x{alto}",
                                     "formato": formato},
                           "maestro_smithsonian": antes["url_imagen"],
                           "titulo": d.get("dcterms:title") or ""}
        print(f"[{i:2}/{len(objetivo)}] {genero:18} OK  {antes['px']:12} -> "
              f"{ancho}x{alto} {formato}")

        if aplicar:
            maestro = c.get("url_imagen")
            px_maestro = f"{c.get('ancho')}x{c.get('alto')}"
            c["_crudo_smithsonian"] = c.get("_crudo")
            c["url_imagen_smithsonian"] = maestro
            c["_crudo"] = reg
            c["fuente"] = "iDigBio"
            c["institucion"] = (str(d.get("ac:providerLiteral") or "")
                                or "Smithsonian Institution, NMNH, Paleobiology")
            c["url_imagen"] = acceso
            c["url_pagina"] = r["pagina"]
            c["url_licencia_api"] = r["endpoint"]
            c["titulo"] = d.get("dcterms:title") or c.get("titulo") or ""
            c["descripcion"] = d.get("dcterms:description") or ""
            c["autor"] = d.get("dc:creator") or c.get("institucion")
            c["ancho"], c["alto"] = ancho, alto
            c["lic_texto"] = (str(d.get("xmpRights:UsageTerms") or "")
                              or str(d.get("dcterms:rights") or ""))
            c["lic_id"] = lic.get("id")
            c["lic_url"] = lic.get("url")
            c["lic_estado"] = lic.get("estado")
            c["lic_nivel"] = lic.get("nivel")
            c["requiere_atribucion"] = lic.get("requiere_atribucion")
            c["share_alike"] = lic.get("share_alike")
            c["fecha_verificacion"] = U.ahora_iso()
            c["snapshot"] = ""
            c["snapshot_nota"] = "pendiente de archivar"
            c["notas"] = (f"trasladada del portal del Smithsonian a iDigBio "
                          f"porque allí la licencia de la imagen aparece "
                          f"escrita en el registro; fichero maestro del NMNH "
                          f"({px_maestro}) en {maestro}")
            # Ya no procede: la pagina fuente declara ahora la licencia por si
            # misma y no hay servidor anti-bot que compensar.
            for k in ("licencia_2a_pagina", "licencia_2a_endpoint",
                      "licencia_2a_nota", "ark_coleccion", "licencia_prueba",
                      "licencia_visible_en", "url_pagina_anterior"):
                c.pop(k, None)
        time.sleep(0.3)

    if aplicar:
        tmp = RUTA_ELEGIDOS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(elegidos, fh, indent=1, ensure_ascii=False)
        os.replace(tmp, RUTA_ELEGIDOS)
        print("\nselección actualizada")

    with open(RUTA_INFORME, "w", encoding="utf-8") as fh:
        json.dump(informe, fh, indent=1, ensure_ascii=False)
    n = sum(1 for v in informe.values() if v.get("estado") == "trasladado")
    print(f"trasladadas: {n} / {len(objetivo)}")
    print(f"informe: {RUTA_INFORME}")


if __name__ == "__main__":
    main()
