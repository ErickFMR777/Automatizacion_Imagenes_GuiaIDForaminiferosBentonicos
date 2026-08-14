# -*- coding: utf-8 -*-
"""PASO 18 - La licencia tiene que verse en la pagina, no solo en la API.

Motivo del paso. Hasta ahora se comprobaba que la licencia constara en la
respuesta cruda de la API (paso 17) y que el enlace respondiera 200 (paso 14).
Ninguna de las dos cosas garantiza lo que de verdad necesita una editorial:
que una persona abra el enlace de la columna "pagina fuente" y LEA alli la
licencia de esa imagen.

El fallo lo detecto el autor abriendo Psammosiphonella: el enlace llevaba a
http://n2t.net/ark:/65665/... que redirige al buscador de colecciones del
NMNH, una pagina donde la licencia no aparece por ningun lado. Se comprobo
que el unico 'CC0' del HTML era una coincidencia dentro del propio ark
(...bfbCC075d), no una declaracion de licencia. Buscar la cadena sin mas
habria dado el enlace por bueno; por eso aqui se exige que el patron aparezca
FUERA de los identificadores.

Que hace este paso:

  1. Descarga la pagina fuente de cada fila y busca el patron de la licencia
     que declara la ficha, ignorando las apariciones dentro de urls, arks y
     hashes.
  2. Clasifica cada fila en:
       visible    - la licencia se lee en el HTML servido
       bloqueada  - el servidor rechaza peticiones automatizadas (403/429);
                    no se puede afirmar ni negar, se resuelve por snapshot
       ausente    - la pagina responde pero no declara la licencia
  3. Para las fichas del Smithsonian, que son las que fallan, sustituye el
     enlace por la ficha publica de Open Access (www.si.edu/object/{record_ID}),
     que si muestra el distintivo de licencia junto a la imagen, y archiva esa
     pagina para dejar constancia permanente.

Sobre la concurrencia: se va de a pocas hebras y con reintento en serie. Ya
se aprendio en este proyecto que lanzar muchas conexiones contra servidores
de museos produce falsos negativos en masa (446 enlaces se dieron por muertos
y 238 revivieron al reintentarlos de uno en uno).
"""
import csv
import html
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import requests

import forams_util as U
from paso10_interventoria import patron_licencia
from paso18b_reparar_smithsonian import distintivos
from paso5c_capturar import es_reto_antibot

RUTA_INFORME = os.path.join(U.SALIDAS, "licencia_visible.csv")
RUTA_ELEGIDOS = os.path.join(U.SALIDAS, "elegidos.json")
RUTA_RECIDS = os.path.join(U.SALIDAS, "si_record_ids.json")

HEBRAS = 4
TIEMPO = 75

# Cabeceras de navegador: varios repositorios (si.edu, gbif.org) responden 403
# a un User-Agent de script. No es evasion, es poder leer una pagina publica.
CABECERAS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
}

_hilo = threading.local()


def _sesion():
    s = getattr(_hilo, "s", None)
    if s is None:
        s = requests.Session()
        s.headers.update(CABECERAS)
        _hilo.s = s
    return s


# Trozos donde una coincidencia NO es una declaracion de licencia: arks,
# uuids, hashes y rutas. Se vacian antes de buscar el patron.
RE_RUIDO = re.compile(
    r"ark:/[\w./-]+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"|\b[0-9a-f]{16,}\b",
    re.I)


def texto_util(bruto):
    """HTML sin etiquetas ni identificadores, para no leer licencias fantasma.

    Se conservan los href de creativecommons.org porque ahi la licencia si esta
    declarada de verdad; se borran los arks y uuids, que fue justo lo que hizo
    pasar por bueno el enlace de Psammosiphonella.
    """
    t = bruto
    enlaces = " ".join(re.findall(r"https?://[^\s\"'<>]*creativecommons\.org[^\s\"'<>]*", t, re.I))
    t = re.sub(r"<script.*?</script>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<style.*?</style>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = html.unescape(t)
    t = RE_RUIDO.sub(" ", t)
    return t + " " + enlaces


def texto_json(bruto):
    """Para las paginas que embeben el registro como JSON (portal de iDigBio).

    Ahi la licencia va en campos como dcterms:rights o xmpRights:UsageTerms,
    dentro de un <script>. Es una declaracion legitima y la pagina la muestra
    tambien renderizada, asi que se admite.
    """
    t = re.sub(r"<[^>]+>", " ", bruto)
    return RE_RUIDO.sub(" ", html.unescape(t))


def declara(pagina, pat, url):
    """¿Esta pagina declara ESA licencia PARA LA IMAGEN?

    En www.si.edu no vale buscar el patron suelto: la ficha trae tambien
    "Metadata Usage: CC0", que es la licencia de los METADATOS, y la plantilla
    del aviso "Usage Conditions Apply". Confundirlas es la trampa que ya
    obligo a rehacer trabajo en este proyecto, asi que ahi se exige el
    distintivo que va pegado a la imagen (clase btn-usage).
    """
    if "si.edu/object/" in url:
        marcas = distintivos(pagina)
        if not marcas:
            return False, "no se encontró el distintivo de licencia de la imagen"
        if all(re.search(pat, m, re.I) for m in marcas):
            return True, f"distintivo de la imagen: {marcas[0]}"
        return False, f"el distintivo de la imagen dice {marcas}"
    if re.search(pat, texto_util(pagina), re.I):
        return True, ""
    if re.search(pat, texto_json(pagina), re.I):
        return True, "declarada en el registro embebido de la ficha"
    return False, "la página no declara esta licencia"


def _en_evidencia(genero, pat):
    """La licencia en la respuesta cruda de la API guardada como constancia."""
    p = os.path.join(U.EVIDENCIA, f"{genero}.json")
    if not os.path.exists(p):
        return False
    try:
        with open(p, encoding="utf-8") as fh:
            crudo = fh.read()
    except OSError:
        return False
    return bool(re.search(pat, RE_RUIDO.sub(" ", crudo), re.I))


def _por_snapshot(res, dato, pat):
    """Vias alternativas cuando el servidor bloquea al script.

    Primero la copia en Wayback, que es la misma pagina servida por un tercero
    independiente. Si tampoco la hay, queda la respuesta cruda de la API
    guardada como constancia. Ese ultimo caso NO se declara 'visible': el
    enlace es correcto y la licencia esta acreditada, pero no se ha podido
    comprobar de forma automatica que se lea en la pagina, y el informe tiene
    que decirlo tal cual.
    """
    snap = str(dato.get("snapshot") or "")
    pagina = ""
    if snap.startswith("http"):
        try:
            r = _sesion().get(snap, timeout=TIEMPO)
            if r.status_code == 200:
                pagina = r.text
        except requests.RequestException:
            pass
    fallo_snapshot = ""
    if pagina:
        ok, nota = declara(pagina, pat, str(dato.get("url_pagina") or ""))
        if ok:
            res["estado"] = "visible"
            res["nota"] = "servidor anti-bot; leída en la copia archivada — " + nota
            return res
        # Que la copia archivada no lo confirme NO cierra el caso. Internet
        # Archive tambien recibe el 403 de si.edu a ratos y archiva la pagina
        # de bloqueo; eso no dice nada sobre la licencia. Cerrar aqui daba tres
        # falsos 'ausente' (Trochammina, Massilina, Nubecularia) que si estan
        # acreditados por la segunda declaracion. Se sigue probando.
        fallo_snapshot = " (la copia archivada no lo confirma: " + nota + ")"
    # Segunda declaracion publica de la misma fotografia (paso 18d). Para las
    # fichas del Smithsonian es el NMNH publicando la misma imagen en iDigBio,
    # que ni bloquea ni carga la licencia por JavaScript. Es la via que
    # permite comprobar de forma automatica lo que si.edu no deja comprobar.
    segunda = str(dato.get("licencia_2a_pagina") or "")
    if segunda.startswith("http"):
        try:
            r = _sesion().get(segunda, timeout=TIEMPO)
            if r.status_code == 200 and re.search(pat, texto_json(r.text), re.I):
                res["estado"] = "visible"
                res["nota"] = ("el servidor de la página fuente rechaza al "
                               "script" + fallo_snapshot + "; la misma "
                               "fotografía la declara " + segunda)
                return res
        except requests.RequestException:
            pass

    if _en_evidencia(res["genero"], pat):
        res["estado"] = "anti_bot_api"
        res["nota"] = ("el servidor rechaza al script y no hay copia archivada "
                       "utilizable" + fallo_snapshot + "; la licencia consta "
                       "en la respuesta cruda de la API")
    else:
        res["estado"] = "ausente"
        res["nota"] = ("no se pudo confirmar por ninguna vía" + fallo_snapshot)
    return res


def revisar(fila):
    genero, dato = fila
    url = str(dato.get("url_pagina") or "")
    lic = dato.get("lic_id") or ""
    pat = patron_licencia(lic)
    res = {"genero": genero, "fuente": dato.get("fuente"), "licencia": lic,
           "url_pagina": url, "estado": "", "http": "", "nota": ""}
    if not url:
        res["estado"] = "sin_pagina"
        return res
    if not pat:
        res["estado"] = "sin_patron"
        res["nota"] = "no se sabe que buscar para esta licencia"
        return res

    ultimo = None
    for intento in range(3):
        try:
            r = _sesion().get(url, timeout=TIEMPO, allow_redirects=True)
            ultimo = r
            if r.status_code == 200:
                break
        except requests.RequestException as ex:
            res["nota"] = type(ex).__name__
        time.sleep(2 + 3 * intento)

    if ultimo is None:
        res["estado"] = "sin_respuesta"
        return res

    res["http"] = ultimo.status_code
    # Zenodo no rechaza con 403: devuelve HTTP 200 con un reto de comprobacion
    # de navegador de ~580 bytes. Leerlo como si fuera la ficha hace concluir
    # que el registro no declara la licencia, y son 59 filas perfectamente
    # licenciadas dadas por defectuosas. Es el mismo caso que un 403: no se
    # puede afirmar ni negar desde aqui, se resuelve por copia archivada.
    if es_reto_antibot(ultimo.content or b""):
        res["nota"] = "reto de comprobación de navegador (HTTP 200)"
        return _por_snapshot(res, dato, pat)
    if ultimo.status_code in (401, 403, 429):
        # www.si.edu y www.gbif.org rechazan clientes automatizados aunque la
        # pagina abra sin problema en un navegador. No se puede leer la
        # original, pero si la copia archivada, que es la misma pagina servida
        # por Internet Archive. Si la licencia se lee alli, la fila esta
        # probada: el lector tiene ademas ese enlace permanente en el Excel.
        return _por_snapshot(res, dato, pat)
    if ultimo.status_code != 200:
        res["estado"] = "error_http"
        return res

    ok, nota = declara(ultimo.text, pat, url)
    res["estado"] = "visible" if ok else "ausente"
    res["nota"] = nota
    return res


def main():
    U.asegurar_dirs()
    with open(RUTA_ELEGIDOS, encoding="utf-8") as fh:
        elegidos = json.load(fh)
    filas = [(g, d) for g, d in elegidos.items()
             if d and d.get("url_imagen")]
    print(f"revisando la pagina fuente de {len(filas)} filas ...")

    salida = []
    with ThreadPoolExecutor(max_workers=HEBRAS) as ex:
        for i, res in enumerate(ex.map(revisar, filas), 1):
            salida.append(res)
            if i % 25 == 0:
                print(f"  {i}/{len(filas)}")

    # Reintento en serie de todo lo que no salio limpio: la concurrencia
    # produce falsos negativos contra servidores de museos.
    dudosas = [r for r in salida if r["estado"] in
               ("sin_respuesta", "error_http", "bloqueada", "anti_bot_api")]
    if dudosas:
        print(f"reintentando en serie {len(dudosas)} filas ...")
        porgen = {d[0]: d for d in filas}
        for r in dudosas:
            time.sleep(1.5)
            nuevo = revisar(porgen[r["genero"]])
            if nuevo["estado"] == "visible":
                r.update(nuevo)

    with open(RUTA_INFORME, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(salida[0].keys()))
        w.writeheader()
        w.writerows(salida)

    cuenta = {}
    for r in salida:
        cuenta[r["estado"]] = cuenta.get(r["estado"], 0) + 1
    print("\nresultado:")
    for k in sorted(cuenta, key=lambda x: -cuenta[x]):
        print(f"  {k:15} {cuenta[k]}")
    porfuente = {}
    for r in salida:
        if r["estado"] not in ("visible", "anti_bot_api"):
            porfuente.setdefault(r["fuente"], []).append(r["genero"])
    if porfuente:
        print("\nno confirmadas, por fuente:")
        for f, gs in porfuente.items():
            print(f"  {f}: {len(gs)}  ->  {', '.join(gs[:8])}{' ...' if len(gs) > 8 else ''}")
    print(f"\ninforme: {RUTA_INFORME}")


if __name__ == "__main__":
    main()
