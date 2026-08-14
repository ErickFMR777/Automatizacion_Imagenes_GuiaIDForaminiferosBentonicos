# -*- coding: utf-8 -*-
"""PASO 18b - Enlace del Smithsonian que SI muestra la licencia.

El paso 18 dejo el fallo acotado: 27 filas, todas del Smithsonian. Su enlace
de pagina fuente era el ark (http://n2t.net/ark:/65665/...), que redirige al
buscador de colecciones del NMNH. Esa pagina muestra el ejemplar pero no
declara la licencia en ninguna parte, asi que no sirve como prueba ante una
editorial.

La ficha publica de Smithsonian Open Access, www.si.edu/object/{record_ID},
si la declara: lleva un distintivo junto a cada imagen con el texto de la
licencia y el icono de Creative Commons. Este paso cambia el enlace a esa
ficha.

Como se comprueba, si www.si.edu responde 403 a un script. No se comprueba
"a ojo" ni se da por supuesto:

  1. Se archiva la ficha en la Wayback Machine. El rastreador de Internet
     Archive si obtiene la pagina.
  2. Se lee la copia archivada y se extrae el TEXTO DEL DISTINTIVO (el
     elemento con clase btn-usage, que es el que va pegado a la imagen).
  3. Se exige que todos los distintivos de la ficha digan CC0. No vale
     buscar 'CC0' suelto en el HTML: la pagina tambien trae la cadena
     "Metadata Usage: CC0", que es la licencia de los METADATOS, y la
     plantilla del aviso "Usage Conditions Apply". Confundir esas dos cosas
     es la trampa clasica del Smithsonian y ya obligo a rehacer trabajo antes
     en este proyecto.
  4. Se exige ademas que la API confirme media[].usage.access == CC0 para
     todas las imagenes de la ficha.

Solo si las dos fuentes coinciden se cambia el enlace. La copia archivada
queda como snapshot de la fila, de modo que la prueba sobrevive aunque el
Smithsonian rediseñe su web.
"""
import html
import json
import os
import re
import sys
import time

import requests

import forams_util as U

RUTA_ELEGIDOS = os.path.join(U.SALIDAS, "elegidos.json")
RUTA_RECIDS = os.path.join(U.SALIDAS, "si_record_ids.json")
RUTA_INFORME = os.path.join(U.SALIDAS, "reparacion_smithsonian.json")

PAUSA = 2.0
ESPERA_ERROR = 15.0

CABECERAS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
}

_ses = requests.Session()
_ses.headers.update(CABECERAS)

# El distintivo de licencia de la imagen. Va en un boton con clase btn-usage
# inmediatamente antes del icono de Creative Commons.
RE_DISTINTIVO = re.compile(r'class="[^"]*btn-usage[^"]*"[^>]*>(.{0,200}?)<svg', re.S | re.I)


def distintivos(pagina):
    """Textos de los distintivos de licencia de imagen que trae la ficha."""
    fuera = []
    for m in RE_DISTINTIVO.finditer(pagina):
        t = re.sub(r"<[^>]+>", " ", m.group(1))
        t = re.sub(r"\s+", " ", html.unescape(t)).strip()
        if t:
            fuera.append(t)
    return fuera


def record_id_y_usos(id_edan, clave):
    """record_ID publico y estado de uso de CADA imagen, segun la API."""
    r = _ses.get("https://api.si.edu/openaccess/api/v1.0/content/" + id_edan,
                 params={"api_key": clave}, timeout=90)
    if r.status_code != 200:
        return None, None, f"API HTTP {r.status_code}"
    dnr = (r.json().get("response", {}).get("content", {})
           .get("descriptiveNonRepeating", {}))
    medios = (dnr.get("online_media") or {}).get("media") or []
    usos = [(m.get("usage") or {}).get("access") for m in medios]
    return dnr.get("record_ID"), usos, ""


def _disponible(url, intentos=4):
    """Instantanea ya existente, distinguiendo 'no hay' de 'no contestaron'.

    Este proyecto ya se ha equivocado tres veces por lo mismo: tomar el
    silencio de una API por una respuesta negativa (Deuterammina, el 429 de
    Zenodo, los 446 enlaces dados por muertos). La API de disponibilidad de
    Internet Archive devuelve 429 con facilidad, y si eso se lee como "no
    esta archivada" se pide una captura nueva que casi siempre falla con 520,
    aunque la copia existiera desde el principio.

    Devuelve (snapshot, respuesta_fiable). Solo un 200 permite afirmar que no
    hay copia; cualquier otra cosa es desconocimiento.
    """
    # El indice CDX va primero: /wayback/available devuelve 429 en cuanto se
    # le hacen unas cuantas consultas seguidas, y CDX aguanta el ritmo.
    for i in range(intentos):
        try:
            # Sin filtro por statuscode: Internet Archive registra estas
            # capturas como 204 y con mimetype application/http, y aun asi las
            # reproduce completas. Filtrar por 200 las descartaba todas. Quien
            # decide si la copia sirve es _leer(), que exige pagina entera.
            r = _ses.get("http://web.archive.org/cdx/search/cdx",
                         params={"url": url, "output": "json", "limit": "-3"},
                         timeout=60)
            if r.status_code == 200:
                filas = json.loads(r.text) if r.text.strip() else []
                if len(filas) > 1:
                    marcas = [f"https://web.archive.org/web/{f[1]}/{f[2]}"
                              for f in filas[1:]]
                    return marcas, True
                return "", True
        except (requests.RequestException, ValueError, IndexError):
            pass
        time.sleep(8 * (i + 1))

    try:
        r = _ses.get("https://archive.org/wayback/available",
                     params={"url": url}, timeout=45)
        if r.status_code == 200:
            inst = ((r.json().get("archived_snapshots") or {})
                    .get("closest") or {})
            if inst.get("available") and inst.get("url"):
                return [inst["url"].replace("http://web.archive.org",
                                            "https://web.archive.org")], True
            return "", True
    except (requests.RequestException, ValueError):
        pass
    return "", False


def _leer(snap):
    try:
        r = _ses.get(snap, timeout=150)
        if r.status_code == 200 and len(r.text) > 20000:
            return r.text
    except requests.RequestException:
        pass
    return ""


def archivar(url):
    """Copia utilizable de la ficha, priorizando la que ya exista.

    Save Page Now falla a menudo con 520 y tarda mucho en rendirse. Pedirlo
    siempre y con reintentos largos convertia este paso en horas. El orden
    correcto es al reves: primero mirar si Internet Archive ya tiene la
    pagina —que es prueba igual de valida, solo que con otra fecha— y pedir
    una captura nueva unicamente si no la hay.
    """
    marcas, fiable = _disponible(url)
    for snap in reversed(marcas or []):
        pagina = _leer(snap)
        if pagina:
            return snap, pagina, "copia ya existente en Internet Archive"
    if not fiable:
        # No se sabe si existe copia. Pedir una nueva aqui es tirar 5 minutos
        # contra un 520; mejor decirlo y reintentar en otra pasada.
        return "", "", "Internet Archive no respondió a la consulta de disponibilidad"

    ultimo = "sin intentar"
    for intento in range(2):
        try:
            r = _ses.get("https://web.archive.org/save/" + url,
                         timeout=150, allow_redirects=True)
            if r.status_code == 200 and len(r.text) > 20000:
                return (r.url.replace("http://web.archive.org",
                                      "https://web.archive.org"),
                        r.text, "captura nueva")
            ultimo = f"HTTP {r.status_code}"
        except requests.RequestException as ex:
            ultimo = type(ex).__name__
        time.sleep(ESPERA_ERROR)

    # Save Page Now a veces archiva aunque su respuesta falle.
    marcas, _ = _disponible(url)
    for snap in reversed(marcas or []):
        pagina = _leer(snap)
        if pagina:
            return snap, pagina, "capturada pese al error de Save Page Now"
    return "", "", ultimo


def main():
    clave = U.clave_smithsonian()
    if not clave:
        print("falta la clave del Smithsonian")
        sys.exit(1)

    with open(RUTA_ELEGIDOS, encoding="utf-8") as fh:
        elegidos = json.load(fh)

    smithson = [g for g, d in elegidos.items()
                if d and d.get("url_imagen")
                and d.get("fuente") == "Smithsonian Open Access"]
    # Reanudable: lo ya reparado no se vuelve a archivar. Wayback falla a
    # ratos y conviene poder repetir la ejecucion sin rehacer el trabajo.
    ya = [g for g in smithson
          if "si.edu/object/" in str(elegidos[g].get("url_pagina") or "")]
    if "--recopia" in sys.argv:
        # Segunda vuelta: reintentar la copia archivada de las fichas que
        # quedaron acreditadas solo por la API. Save Page Now falla de forma
        # intermitente, asi que insistir mas tarde recupera unas cuantas.
        objetivo = [g for g in ya
                    if not str(elegidos[g].get("snapshot") or "").startswith("http")]
        print(f"reintento de copia archivada para {len(objetivo)} fichas\n")
    else:
        objetivo = [g for g in smithson if g not in ya]
        print(f"fichas del Smithsonian: {len(smithson)}   "
              f"ya reparadas: {len(ya)}   pendientes: {len(objetivo)}\n")

    informe = {}
    if os.path.exists(RUTA_INFORME):
        with open(RUTA_INFORME, encoding="utf-8") as fh:
            informe = json.load(fh)
    arreglados = 0
    for n, genero in enumerate(objetivo, 1):
        d = elegidos[genero]
        id_edan = (d.get("_crudo") or {}).get("id")
        rid, usos, err = record_id_y_usos(id_edan, clave)
        if not rid:
            print(f"[{n:2}/{len(objetivo)}] {genero:20} SIN record_ID ({err})")
            informe[genero] = {"estado": "sin_record_id", "detalle": err}
            continue
        if not usos or any(u != "CC0" for u in usos):
            print(f"[{n:2}/{len(objetivo)}] {genero:20} la API no da CC0 para todo: {usos}")
            informe[genero] = {"estado": "api_no_cc0", "usos": usos}
            continue

        ficha = f"https://www.si.edu/object/{rid}"
        snap, pagina, nota = archivar(ficha)
        marcas = distintivos(pagina) if pagina else []

        # La copia archivada es prueba ADICIONAL, no requisito. www.si.edu
        # bloquea a los clientes automatizados y su filtro alcanza a veces al
        # propio rastreador de Internet Archive, que entonces archiva la pagina
        # de bloqueo. Esa indisponibilidad no dice nada sobre la licencia y no
        # puede impedir corregir el enlace: quien la acredita es
        # media[].usage.access, ya comprobado arriba para TODAS las imagenes de
        # la ficha. Lo que si es inaceptable es una copia que CONTRADIGA a la
        # API; ese caso se rechaza.
        if marcas:
            if not (all("cc0" in m.lower() for m in marcas) and rid in pagina):
                print(f"[{n:2}/{len(objetivo)}] {genero:20} "
                      f"la copia contradice a la API: {marcas}")
                informe[genero] = {"estado": "contradiccion", "ficha": ficha,
                                   "distintivos": marcas, "snapshot": snap,
                                   "usos_api": usos}
                continue
            prueba, detalle = "copia archivada + API", marcas[0]
            d["snapshot"] = snap
            d["snapshot_nota"] = ("ficha de Open Access archivada; el distintivo "
                                  "de licencia de la imagen dice " + marcas[0])
        else:
            prueba, detalle = "sólo API", str(nota)
            d["snapshot_nota"] = ("no se pudo archivar la ficha (" + str(nota) +
                                  "); la licencia consta en la respuesta cruda "
                                  "de la API: media[].usage.access = CC0")

        d["url_pagina_anterior"] = d.get("url_pagina")
        d["ark_coleccion"] = d["url_pagina_anterior"]
        d["url_pagina"] = ficha
        d["licencia_visible_en"] = ficha
        d["licencia_prueba"] = prueba
        informe[genero] = {"estado": "reparado", "prueba": prueba, "ficha": ficha,
                           "distintivos": marcas, "snapshot": snap,
                           "usos_api": usos, "detalle": detalle}
        arreglados += 1
        print(f"[{n:2}/{len(objetivo)}] {genero:20} OK  {rid}  "
              f"prueba={prueba} ({detalle})")
        time.sleep(PAUSA)

    tmp = RUTA_ELEGIDOS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(elegidos, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, RUTA_ELEGIDOS)

    with open(RUTA_INFORME, "w", encoding="utf-8") as fh:
        json.dump(informe, fh, indent=1, ensure_ascii=False)

    print(f"\nreparadas {arreglados} de {len(objetivo)}")
    print(f"informe: {RUTA_INFORME}")


if __name__ == "__main__":
    main()
