# -*- coding: utf-8 -*-
"""PASO 3 - Prueba del cosechador con 5 generos antes de lanzar los 321.

Comprueba, ademas del conteo: que las URL de imagen aceptadas RESPONDEN y son
realmente imagenes. Una URL construida a mano que devuelve 404 seria un enlace
muerto en el entregable.
"""
import collections
import sys

import requests

import fuentes
import forams_util as U

PRUEBA = ["Uvigerina", "Reophax", "Elphidium", "Bolivina", "Cibicides"]


def verificar_url(url):
    """HEAD y, si no lo admiten, GET parcial. Devuelve (ok, detalle)."""
    if not url:
        return False, "sin URL"
    try:
        r = requests.head(url, timeout=25, allow_redirects=True,
                          headers={"User-Agent": U.UA})
        if r.status_code in (405, 403, 501) or (r.status_code == 200 and
                                                not r.headers.get("Content-Type")):
            r = requests.get(url, timeout=25, stream=True,
                             headers={"User-Agent": U.UA})
            r.close()
        tipo = r.headers.get("Content-Type", "")
        largo = r.headers.get("Content-Length", "?")
        ok = r.status_code == 200 and tipo.startswith("image/")
        return ok, f"HTTP {r.status_code} {tipo} {largo}B"
    except requests.RequestException as exc:
        return False, f"{type(exc).__name__}"


def main():
    U.asegurar_dirs()
    resumen = collections.Counter()
    por_fuente = collections.defaultdict(collections.Counter)
    aceptadas_muestra = []

    for genero in PRUEBA:
        print(f"\n{'=' * 78}\n{genero}\n{'=' * 78}")
        for nombre_fuente, funcion in fuentes.ADAPTADORES.items():
            try:
                cands = funcion(genero, genero)
            except Exception as exc:
                print(f"  {nombre_fuente:<14} EXCEPCION {type(exc).__name__}: {exc}")
                U.log_error(genero, nombre_fuente, f"{type(exc).__name__}: {exc}")
                continue
            cuenta = collections.Counter(c["estado_final"] for c in cands)
            for k, v in cuenta.items():
                por_fuente[nombre_fuente][k] += v
                resumen[k] += v
            print(f"  {nombre_fuente:<14} total={len(cands):<4} {dict(cuenta)}")
            for c in cands:
                if c["estado_final"] == "aceptada":
                    aceptadas_muestra.append(c)
            # ejemplos de rechazo, para ver que el filtro decide bien
            for c in cands[:60]:
                if c["estado_final"] in ("rechazada", "dudosa") and c.get("motivo"):
                    print(f"       [{c['estado_final']}] {c['motivo'][:96]}")
                    break

    print(f"\n{'=' * 78}\nRESUMEN DE LA PRUEBA\n{'=' * 78}")
    print(f"totales: {dict(resumen)}")
    for f, c in por_fuente.items():
        print(f"  {f:<14} {dict(c)}")

    print(f"\n--- muestra de ACEPTADAS ({len(aceptadas_muestra)}) ---")
    vistos = set()
    muestra = []
    for c in aceptadas_muestra:
        clave = (c["genero"], c["fuente"])
        if clave in vistos:
            continue
        vistos.add(clave)
        muestra.append(c)
    for c in muestra[:14]:
        print(f"\n  {c['genero']} | {c['fuente']} | nivel {c['nivel']} ({c['tipo_imagen']})")
        print(f"    especie   : {c['especie']}")
        print(f"    licencia  : {c['lic_id']}  {c['lic_url']}")
        print(f"    titulo    : {str(c['titulo'])[:88]}")
        print(f"    autor     : {str(c['autor'])[:88]}")
        print(f"    imagen    : {c['url_imagen'][:110]}")
        print(f"    pagina    : {c['url_pagina'][:110]}")

    print(f"\n--- verificacion de que las URL de imagen RESPONDEN ---")
    fallos = 0
    for c in muestra[:14]:
        ok, detalle = verificar_url(c["url_imagen"])
        if not ok:
            fallos += 1
        print(f"  [{'OK   ' if ok else 'FALLO'}] {c['fuente']:<22} {detalle:<34} "
              f"{c['url_imagen'][:70]}")
    print(f"\nURL rotas: {fallos}/{len(muestra[:14])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
