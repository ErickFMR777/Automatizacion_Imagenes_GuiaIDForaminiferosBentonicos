# -*- coding: utf-8 -*-
"""PASO 19 - Quitar del entregable el dominio publico que solo vale en EE. UU.

Lo planteo el autor: «dominio publico» no es una etiqueta universal. Una obra
puede estar libre en Estados Unidos y seguir protegida en Colombia, que es
donde el trabajo se publica. Colombia aplica vida del autor + 80 años (Ley 23
de 1982, art. 21), un plazo mas largo que el estadounidense para obras de esa
epoca.

El entregable tenia dos filas con esa etiqueta, y cada una por un motivo
distinto:

  Rhabdammina  Fotografia del USGS tomada de Wikimedia Commons. El estatuto
               estadounidense (17 USC 105) niega el copyright a las obras del
               gobierno federal, pero lo hace para EE. UU.; fuera de alli el
               argumento es mas debil. Se sustituye por una fotografia CC0 del
               NMNH: CC0 es una renuncia expresa del titular, valida en
               cualquier jurisdiccion, de modo que la duda desaparece en vez
               de trasladarse.

  Verrucina    Lamina de Cushman (1928). Cushman murio en 1949: 1949 + 80 =
               2029, con lo que su obra NO entra en dominio publico en
               Colombia hasta el 1 de enero de 2030. Era el caso mas serio de
               los dos. No existe ninguna fotografia libre de este genero: se
               comprobo de nuevo contra iDigBio (0 medios), GBIF (0) y Zenodo
               (0). La unica via es otra ilustracion historica, y se elige la
               lamina 7 de Chapman (1902): Chapman murio en 1943, luego
               1943 + 80 = 2023 y su obra ES de dominio publico en Colombia
               desde el 1 de enero de 2024. Aqui la etiqueta «dominio publico»
               se sostiene con una fecha concreta, no con una presuncion.

Sobre la lamina de Chapman: es una lamina multiple (paneles A a L de la
familia Lituolidae) y hay que recortar el panel G, que es Verrucina rudis
segun su leyenda. El cosechador la habia descartado por «material de
terceros» al leer en esa leyenda expresiones como «after Brady» o «after
Reuss». Se revisa y se descarta el reparo: Brady murio en 1891, Reuss en 1873
y d'Orbigny en 1857, todos fuera de plazo en cualquier jurisdiccion; y el
panel G no lleva ningun «after», su autoria es de Goes (m. 1897). El aviso
era correcto como regla general y no aplica a este caso concreto.
"""
import io
import json
import os
import sys

import requests

import forams_util as U
from licencias import clasificar

RUTA_ELEGIDOS = os.path.join(U.SALIDAS, "elegidos.json")
RUTA_EXCL = os.path.join(U.BASE, "exclusiones_visuales.json")
RUTA_INFORME = os.path.join(U.SALIDAS, "cambio_jurisdiccion.json")

_ses = requests.Session()
_ses.headers.update({"User-Agent": U.UA})

# Sustituto de Rhabdammina: holotipo del NMNH en iDigBio, CC0. Se elige entre
# los cinco candidatos CC0 disponibles por ser el mas diagnostico del genero
# —Rhabdammina abyssorum var. radiata, USNM PP 9101, que muestra la forma
# radiada caracteristica— y venir con barra de escala. Se identifica por su
# uuid, tomado del candidato ya cosechado: buscar de nuevo por numero de
# catalogo es fragil porque el NMNH lo escribe con y sin espacios.
UUID_RHABDAMMINA = "3edc72ed-b9ff-4a81-bac3-a47a67525e2f"

# Sustituto de Verrucina: lamina 7 de Chapman 1902 en Commons.
TITULO_VERRUCINA = ("File:The foraminifera- an introduction to the study of "
                    "the protozoa (1902) (14783054955).jpg")


def ficha_idigbio(uuid):
    m = _ses.get(f"https://search.idigbio.org/v2/view/mediarecords/{uuid}",
                 timeout=90)
    m.raise_for_status()
    return uuid, m.json()


def ficha_commons(titulo):
    r = _ses.get("https://commons.wikimedia.org/w/api.php",
                 params={"action": "query", "titles": titulo,
                         "prop": "imageinfo",
                         "iiprop": "url|size|extmetadata",
                         "format": "json", "formatversion": 2}, timeout=90)
    r.raise_for_status()
    pg = r.json()["query"]["pages"][0]
    return pg


def medida(url):
    from PIL import Image
    r = _ses.get(url, timeout=180)
    r.raise_for_status()
    im = Image.open(io.BytesIO(r.content))
    return im.size[0], im.size[1], (im.format or ""), len(r.content)


def main():
    aplicar = "--aplicar" in sys.argv
    with open(RUTA_ELEGIDOS, encoding="utf-8") as fh:
        elegidos = json.load(fh)
    informe = {}

    # ------------------------------------------------------- Rhabdammina
    uuid, reg = ficha_idigbio(UUID_RHABDAMMINA)
    d = reg.get("data", {})
    acceso = str(d.get("ac:accessURI") or "")
    lic = clasificar(str(d.get("dcterms:rights") or ""),
                     str(d.get("xmpRights:UsageTerms") or ""))
    ancho, alto, formato, peso = medida(acceso)
    if not str(lic.get("id", "")).startswith("CC0"):
        raise SystemExit(f"la sustituta de Rhabdammina no es CC0: {lic.get('id')}")
    if "rhabdammina" not in str(d.get("dwc:scientificName", "")).lower():
        raise SystemExit(f"el taxón no es Rhabdammina: {d.get('dwc:scientificName')}")
    print(f"Rhabdammina -> {d.get('dcterms:title')}")
    print(f"   {lic.get('id')}  {ancho}x{alto} {formato} {peso // 1024} KB")
    informe["Rhabdammina"] = {
        "antes": {"lic": elegidos["Rhabdammina"].get("lic_id"),
                  "url": elegidos["Rhabdammina"].get("url_imagen"),
                  "motivo": "obra del USGS: dominio público por estatuto de EE. UU."},
        "ahora": {"lic": lic.get("id"), "url": acceso,
                  "motivo": "CC0: renuncia expresa del titular, válida en cualquier "
                            "jurisdicción"}}

    if aplicar:
        c = elegidos["Rhabdammina"]
        c["_crudo"] = reg
        c["fuente"] = "iDigBio"
        c["institucion"] = (str(d.get("ac:providerLiteral") or "")
                            or "Smithsonian Institution, NMNH, Paleobiology")
        c["autor"] = d.get("dc:creator") or c["institucion"]
        c["url_imagen"] = acceso
        c["url_pagina"] = f"https://portal.idigbio.org/portal/mediarecords/{uuid}"
        c["url_licencia_api"] = f"https://search.idigbio.org/v2/view/mediarecords/{uuid}"
        c["titulo"] = d.get("dcterms:title") or ""
        c["descripcion"] = d.get("dcterms:description") or ""
        c["especie"] = d.get("dwc:scientificName") or c.get("especie")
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
        c["notas"] = ("sustituye a una fotografía del USGS que era de dominio "
                      "público sólo por el estatuto de EE. UU.; CC0 es una "
                      "renuncia del titular válida también en Colombia")

    # ---------------------------------------------------------- Verrucina
    pg = ficha_commons(TITULO_VERRUCINA)
    ii = (pg.get("imageinfo") or [{}])[0]
    em = ii.get("extmetadata", {})
    lic2 = clasificar(em.get("LicenseShortName", {}).get("value", ""),
                      em.get("UsageTerms", {}).get("value", ""))
    a2, al2, f2, p2 = medida(ii["url"])
    print(f"Verrucina   -> {pg.get('title')}")
    print(f"   {lic2.get('id')}  {a2}x{al2} {f2} {p2 // 1024} KB")
    informe["Verrucina"] = {
        "antes": {"lic": elegidos["Verrucina"].get("lic_id"),
                  "url": elegidos["Verrucina"].get("url_imagen"),
                  "motivo": "Cushman murió en 1949: protegida en Colombia hasta 2030"},
        "ahora": {"lic": lic2.get("id"), "url": ii.get("url"),
                  "motivo": "Chapman murió en 1943: dominio público en Colombia "
                            "desde 2024 (vida + 80 años)"}}

    if aplicar:
        c = elegidos["Verrucina"]
        c["_crudo"] = {"title": pg.get("title"), "imageinfo": ii}
        c["fuente"] = "Wikimedia Commons"
        c["institucion"] = ("Harvard University, Museum of Comparative Zoology, "
                            "Ernst Mayr Library (vía Internet Archive Book Images)")
        c["autor"] = "Chapman, Frederick, 1864-1943"
        c["url_imagen"] = ii["url"]
        c["url_pagina"] = ii["descriptionurl"]
        c["url_licencia_api"] = (
            "https://commons.wikimedia.org/w/api.php?action=query&titles="
            + requests.utils.quote(TITULO_VERRUCINA)
            + "&prop=imageinfo&iiprop=url|size|extmetadata&format=json"
              "&formatversion=2")
        c["titulo"] = ("The foraminifera: an introduction to the study of the "
                       "protozoa (1902) — lámina 7, familia Lituolidae")
        c["descripcion"] = "Lituolidae, lámina 7; panel G: Verrucina rudis Goës"
        c["especie"] = "Verrucina rudis"
        c["anio_obra"] = "1902"
        c["ancho"], c["alto"] = a2, al2
        c["lic_texto"] = em.get("UsageTerms", {}).get("value", "")
        c["lic_id"] = lic2.get("id")
        c["lic_url"] = lic2.get("url")
        c["lic_estado"] = lic2.get("estado")
        c["lic_nivel"] = lic2.get("nivel")
        c["requiere_atribucion"] = lic2.get("requiere_atribucion")
        c["share_alike"] = lic2.get("share_alike")
        c["nivel"] = 3
        c["tipo_imagen"] = "ilustración histórica"
        c["fecha_verificacion"] = U.ahora_iso()
        c["snapshot"] = ""
        c["snapshot_nota"] = "pendiente de archivar"
        c["terceros"] = "limpio"
        c["terceros_frase"] = ""
        c["notas"] = (
            "lámina múltiple: recortar el panel G, que es Verrucina rudis según "
            "la leyenda de la lámina; dominio público en Colombia porque "
            "Chapman murió en 1943 y la Ley 23 de 1982 (art. 21) fija vida + 80 "
            "años, cumplidos en 2023; sustituye a una lámina de Cushman (m. 1949), "
            "que en Colombia no será de dominio público hasta 2030")

    if aplicar:
        # Que un futuro reparto automatico no las reintroduzca.
        with open(RUTA_EXCL, encoding="utf-8") as fh:
            excl = json.load(fh)
        excl.setdefault("por_url", {})
        excl["por_url"][informe["Rhabdammina"]["antes"]["url"]] = (
            "Rhabdammina: obra del USGS, dominio público sólo por el estatuto "
            "de EE. UU.; el trabajo se publica en Colombia")
        excl["por_url"][informe["Verrucina"]["antes"]["url"]] = (
            "Verrucina: lámina de Cushman (m. 1949); en Colombia sigue "
            "protegida hasta 2030 por el plazo de vida + 80 años")
        with open(RUTA_EXCL, "w", encoding="utf-8") as fh:
            json.dump(excl, fh, indent=1, ensure_ascii=False)

        tmp = RUTA_ELEGIDOS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(elegidos, fh, indent=1, ensure_ascii=False)
        os.replace(tmp, RUTA_ELEGIDOS)
        print("\nselección y exclusiones actualizadas")

    with open(RUTA_INFORME, "w", encoding="utf-8") as fh:
        json.dump(informe, fh, indent=1, ensure_ascii=False)
    print(f"informe: {RUTA_INFORME}")


if __name__ == "__main__":
    main()
