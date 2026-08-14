# -*- coding: utf-8 -*-
"""PASO 5e - Una imagen DISTINTA por genero.

Sin esta restriccion, una lamina de conjunto gana para varios generos a la vez
(una figura de Zenodo cubria Rhizammina, Bathysiphon, Psammosiphonella,
Rhabdammina y Saccammina). Correcto segun la jerarquia, pero inservible para
ilustrar generos uno a uno.

Asignacion: los generos con menos candidatas eligen primero. Si el que tiene 3
opciones eligiera despues que el que tiene 40, se quedaria sin ninguna. Dentro
de cada genero se respeta el orden de siempre: nivel de imagen, licencia,
resolucion.

La unicidad se impone sobre la URL de imagen. Todas las candidatas siguen
pasando por el mismo filtro de licencia: no se relaja nada para lograrla.
"""
import collections
import concurrent.futures as cf
import json
import os
import sys

import forams_util as U
from paso4_cosecha import cargar_candidatos, clave_orden
from paso5_consolidar import guardar_evidencia, url_viva

RUTA_URLS = os.path.join(U.SALIDAS, "urls_verificadas.json")
RUTA_EXCL = os.path.join(U.BASE, "exclusiones_visuales.json")
RUTA_HUELLAS = os.path.join(U.SALIDAS, "huellas_imagen.json")


def cargar_exclusiones():
    """URLs descartadas tras mirarlas: mapas, cartas de color, ejemplares
    metalizados, paginas de texto. Ninguna era detectable por metadatos."""
    if not os.path.exists(RUTA_EXCL):
        return {}
    try:
        with open(RUTA_EXCL, encoding="utf-8") as fh:
            d = json.load(fh)
    except (ValueError, OSError):
        return {}
    # el fichero se escribe por genero; se traduce a URL con la seleccion vigente
    ruta_eleg = os.path.join(U.SALIDAS, "elegidos.json")
    urls = {}
    if os.path.exists(ruta_eleg):
        with open(ruta_eleg, encoding="utf-8") as fh:
            eleg = json.load(fh)
        for g, motivo in (d.get("por_genero") or {}).items():
            c = eleg.get(g)
            if c and c.get("url_imagen"):
                urls[c["url_imagen"]] = f"{g}: {motivo}"
    urls.update(d.get("por_url") or {})
    return urls


def cargar_fuentes_excluidas():
    """Fuentes descartadas por la naturaleza de su licencia, no por la calidad
    de sus imagenes.

    Caso: Europe PMC. En un articulo cientifico la licencia es del ARTICULO, no
    de cada figura; no existe un campo de licencia por imagen y no puede
    existir. La figura queda amparada por la licencia del articulo, pero el
    comprobante nunca vincula licencia e imagen con la misma fuerza que un
    registro de museo, donde el propio registro de la imagen declara sus
    derechos. Excluir la fuente entera evita que al reasignar entre otra
    imagen con el mismo tipo de prueba.
    """
    if not os.path.exists(RUTA_EXCL):
        return {}
    try:
        with open(RUTA_EXCL, encoding="utf-8") as fh:
            return (json.load(fh).get("fuentes_excluidas") or {})
    except (ValueError, OSError):
        return {}


def cargar_vetados():
    """Generos sin ninguna imagen aceptable, comprobado revisando TODAS sus
    alternativas. Excluir sus candidatas de una en una no sirve: la siguiente
    es igual de inservible, porque el problema es que la coleccion solo tiene
    documentacion de ese taxon."""
    if not os.path.exists(RUTA_EXCL):
        return {}
    try:
        with open(RUTA_EXCL, encoding="utf-8") as fh:
            return (json.load(fh).get("sin_imagen_aceptable") or {})
    except (ValueError, OSError):
        return {}


def cargar_forzados():
    """Eleccion fijada a mano tras comparar visualmente las alternativas.

    Se usa cuando el orden automatico no puede distinguir lo que si distingue
    el ojo: p.ej. entre varios ejemplares del mismo genero, unos estan
    metalizados y otros no, y eso no consta en ninguna ficha.
    """
    if not os.path.exists(RUTA_EXCL):
        return {}
    try:
        with open(RUTA_EXCL, encoding="utf-8") as fh:
            return (json.load(fh).get("forzados") or {})
    except (ValueError, OSError):
        return {}


def cargar_huellas():
    if os.path.exists(RUTA_HUELLAS):
        try:
            with open(RUTA_HUELLAS, encoding="utf-8") as fh:
                return json.load(fh)
        except (ValueError, OSError):
            pass
    return {}

import requests

_ses = requests.Session()
_ses.headers.update({"User-Agent": U.UA})


def _viva_rapida(url):
    """Comprobacion de enlace para la fase masiva: espera corta y sin
    reintentos. La verificacion definitiva del enlace elegido la hace el
    PASO 8 sobre el Excel final."""
    if not url or not str(url).startswith("http"):
        return False
    try:
        r = _ses.head(url, timeout=15, allow_redirects=True)
        if r.status_code in (403, 405, 501) or not r.headers.get("Content-Type"):
            r = _ses.get(url, timeout=15, stream=True)
            r.close()
        tipo = (r.headers.get("Content-Type") or "").split(";")[0]
        return r.status_code == 200 and tipo.startswith("image/")
    except requests.RequestException:
        return False


def cargar_verificadas():
    if os.path.exists(RUTA_URLS):
        try:
            with open(RUTA_URLS, encoding="utf-8") as fh:
                return json.load(fh)
        except (ValueError, OSError):
            pass
    return {}


def main():
    U.asegurar_dirs()
    generos = [g["genero"] for g in U.leer_generos()]
    ruta_eleg = os.path.join(U.SALIDAS, "elegidos.json")
    with open(ruta_eleg, encoding="utf-8") as fh:
        elegidos = json.load(fh)

    por_genero = {}
    for c in cargar_candidatos():
        if c.get("estado_final") == "aceptada":
            por_genero.setdefault(c["genero"], []).append(c)
    # el rescate historico va aparte
    ruta_r = os.path.join(U.SALIDAS, "candidatos", "rescate_historico.jsonl")
    if os.path.exists(ruta_r):
        with open(ruta_r, encoding="utf-8") as fh:
            for linea in fh:
                try:
                    c = json.loads(linea)
                except ValueError:
                    continue
                if c.get("estado_final") == "aceptada":
                    por_genero.setdefault(c["genero"], []).append(c)

    for g in por_genero:
        por_genero[g] = sorted(por_genero[g], key=clave_orden)

    verificadas = cargar_verificadas()

    # --- emparejamiento por niveles ------------------------------------
    # Repartir "el que llega primero se lleva la lamina" desperdicia MEB: si un
    # genero que ya tiene otro MEB propio se queda con la lamina compartida,
    # deja sin MEB a otro que no tenia alternativa. Es un problema de
    # emparejamiento maximo (generos <-> imagenes distintas), y resolverlo bien
    # maximiza cuantos generos conservan nivel 1.
    # 25 opciones por genero bastan: el conflicto mayor implicaba 7 generos.
    MAX_OPCIONES = 25
    # Verificacion en paralelo: cada genero puede aportar decenas de opciones y
    # en serie son horas. Se comprueba cada URL una sola vez y se cachea.
    urls_unicas = []
    vistas = set()
    for g in generos:
        for c in por_genero.get(g, [])[:MAX_OPCIONES]:
            u = c.get("url_imagen") or ""
            if u and u not in vistas and u not in verificadas:
                vistas.add(u)
                urls_unicas.append(u)
    print(f"Enlaces distintos por comprobar: {len(urls_unicas)} "
          f"({len(verificadas)} ya en caché)")

    if urls_unicas:
        hecho = 0
        # Los enlaces se reparten entre varios servidores distintos (zenodo,
        # idigbio, ncbi, si.edu, naturalis...), asi que 24 hebras no cargan a
        # ninguno en exceso. Espera corta: un enlace que tarda mas de 15 s en
        # dar cabecera tampoco sirve como enlace del entregable.
        with cf.ThreadPoolExecutor(max_workers=24) as ex:
            for u, ok in zip(urls_unicas, ex.map(_viva_rapida, urls_unicas)):
                verificadas[u] = ok
                hecho += 1
                if hecho % 250 == 0:
                    print(f"  {hecho}/{len(urls_unicas)} "
                          f"({sum(1 for v in verificadas.values() if v)} vivas)",
                          flush=True)
                    with open(RUTA_URLS, "w", encoding="utf-8") as fh:
                        json.dump(verificadas, fh)
        with open(RUTA_URLS, "w", encoding="utf-8") as fh:
            json.dump(verificadas, fh)

    excluidas = cargar_exclusiones()
    if excluidas:
        print(f"Excluidas por revisión visual: {len(excluidas)}")
        for u, motivo in list(excluidas.items())[:8]:
            print(f"  {motivo[:96]}")

    vetados = cargar_vetados()
    if vetados:
        print(f"Géneros sin imagen aceptable (revisadas todas sus "
              f"alternativas): {len(vetados)}")
        for g, motivo in vetados.items():
            print(f"  {g}: {motivo[:88]}")

    fuera = cargar_fuentes_excluidas()
    if fuera:
        print("Fuentes excluidas por el tipo de prueba de licencia:")
        for f, motivo in fuera.items():
            print(f"  {f}: {motivo[:92]}")

    opciones = {g: ([] if g in vetados else
                    [c for c in por_genero.get(g, [])[:MAX_OPCIONES]
                     if verificadas.get(c.get("url_imagen") or "")
                     and c.get("url_imagen") not in excluidas
                     and c.get("fuente") not in fuera])
                for g in generos}
    print(f"Enlaces vivos: {sum(1 for v in verificadas.values() if v)} de "
          f"{len(verificadas)} comprobados")

    sys.setrecursionlimit(10000)
    duenio = {}          # url -> genero
    elegido_de = {}      # genero -> candidato
    nivel_de = {}        # genero -> nivel en que quedo emparejado

    def emparejar(g, adj, visitadas, nivel):
        """Camino aumentante de Kuhn. Si la imagen esta cogida, se intenta
        mover a su dueño actual a otra suya. Solo se desplaza a quien quedo
        emparejado en ESTE mismo nivel: mover a uno de nivel mejor lo
        degradaria, que es justo lo que se quiere evitar."""
        for c in adj.get(g, []):
            url = c["url_imagen"]
            if url in visitadas:
                continue
            visitadas.add(url)
            otro = duenio.get(url)
            if otro is None or (nivel_de.get(otro) == nivel
                                and emparejar(otro, adj, visitadas, nivel)):
                duenio[url] = g
                elegido_de[g] = c
                nivel_de[g] = nivel
                return True
        return False

    for nivel in (1, 2, 3):
        pendientes = [g for g in generos if g not in elegido_de]
        # La adyacencia incluye tambien imagenes ya asignadas EN ESTE nivel:
        # sin eso no hay caminos aumentantes y esto degenera en reparto voraz.
        adj = {}
        for g in pendientes:
            adj[g] = [c for c in opciones.get(g, [])
                      if c.get("nivel") == nivel
                      and (c["url_imagen"] not in duenio
                           or nivel_de.get(duenio[c["url_imagen"]]) == nivel)]
        # los mas restringidos primero: acelera y no altera la optimalidad
        for g in sorted(pendientes, key=lambda x: len(adj.get(x, []))):
            if adj.get(g):
                emparejar(g, adj, set(), nivel)
        logrados = sum(1 for v in nivel_de.values() if v == nivel)
        print(f"  nivel {nivel}: {logrados} géneros con imagen única de este nivel")

    # elecciones fijadas a mano: se aplican por encima del emparejamiento
    forzados = cargar_forzados()
    for g, url in forzados.items():
        cand = next((c for c in opciones.get(g, []) if c.get("url_imagen") == url),
                    None)
        if cand is None:
            print(f"  [aviso] elección fijada para {g} no está entre sus "
                  f"candidatas vivas: {url[:70]}")
            continue
        anterior = elegido_de.get(g)
        if anterior and anterior.get("url_imagen") != url:
            duenio.pop(anterior.get("url_imagen"), None)
        duenio[url] = g
        elegido_de[g] = cand
        nivel_de[g] = cand.get("nivel", 2)
        print(f"  elección fijada: {g} -> {cand['fuente']} "
              f"{str(cand.get('especie'))[:34]}")

    nuevos, compartidas_forzadas = {}, []
    for g in generos:
        c = elegido_de.get(g)
        if c is None and opciones.get(g):
            # ninguna imagen libre: antes que dejar el genero vacio se repite
            # una, pero queda marcado de forma visible
            c = dict(opciones[g][0])
            compartidas_forzadas.append((g, duenio.get(c["url_imagen"])))
        if c is not None:
            c = dict(c)
            # Si el genero pierde el MEB por la restriccion de unicidad, se
            # guarda la lamina como ALTERNATIVA. Recortada al panel del taxon
            # deja de ser una imagen compartida, y CC BY/CC0 permiten el
            # recorte (por eso se excluyo toda variante ND desde el principio).
            if c.get("nivel") != 1:
                meb = next((x for x in opciones.get(g, [])
                            if x.get("nivel") == 1), None)
                if meb:
                    c["alt_meb_url"] = meb.get("url_imagen", "")
                    c["alt_meb_pagina"] = meb.get("url_pagina", "")
                    c["alt_meb_lic"] = meb.get("lic_id", "")
                    c["alt_meb_titulo"] = meb.get("titulo", "")
        nuevos[g] = c

    # --- comparar con la seleccion anterior
    cambios = subidas = bajadas = 0
    for g in generos:
        antes, ahora = elegidos.get(g), nuevos.get(g)
        if not ahora:
            continue
        if not antes:
            cambios += 1
            continue
        if antes.get("url_imagen") != ahora.get("url_imagen"):
            cambios += 1
            if ahora.get("nivel", 9) < antes.get("nivel", 9):
                subidas += 1
            elif ahora.get("nivel", 9) > antes.get("nivel", 9):
                bajadas += 1

    # conservar snapshot/obs previos cuando la imagen no cambia
    for g in generos:
        antes, ahora = elegidos.get(g), nuevos.get(g)
        if ahora and antes and antes.get("url_imagen") == ahora.get("url_imagen"):
            for k in ("snapshot", "snapshot_nota", "obs_extra", "especie",
                      "taxon_fuente"):
                if antes.get(k):
                    ahora[k] = antes[k]
        if ahora:
            ahora["fecha_verificacion"] = ahora.get("fecha_verificacion") or U.ahora_iso()
        elegidos[g] = ahora

    for g in generos:
        if elegidos.get(g):
            guardar_evidencia(g, elegidos[g], por_genero.get(g, []))

    with open(ruta_eleg, "w", encoding="utf-8") as fh:
        json.dump(elegidos, fh, indent=1, ensure_ascii=False, default=str)

    con = sum(1 for c in elegidos.values() if c)
    urls = [c["url_imagen"] for c in elegidos.values() if c]
    repetidas = {u: n for u, n in collections.Counter(urls).items() if n > 1}
    niveles = collections.Counter(c["nivel"] for c in elegidos.values() if c)

    print(f"\n{'=' * 74}")
    print(f"Géneros con imagen        : {con} / {len(generos)}")
    print(f"IMÁGENES REPETIDAS        : {len(repetidas)}")
    print(f"Selecciones cambiadas     : {cambios}")
    print(f"  de ellas, mejoran nivel : {subidas}")
    print(f"  de ellas, bajan nivel   : {bajadas}")
    print(f"Por nivel: {dict(sorted(niveles.items()))}")
    if compartidas_forzadas:
        print(f"\nSin alternativa única ({len(compartidas_forzadas)}):")
        for g, otro in compartidas_forzadas:
            print(f"  {g} (comparte con {otro})")
    print("=" * 74)


if __name__ == "__main__":
    main()
