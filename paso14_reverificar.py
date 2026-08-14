# -*- coding: utf-8 -*-
"""PASO 14 - Reverificacion de los enlaces marcados como muertos.

La comprobacion masiva del PASO 5e usa espera corta y sin reintentos, para
poder revisar miles de enlaces en un tiempo razonable. El efecto secundario es
que un fallo transitorio (un 504 de Zenodo, un timeout de un servidor de museo
bajo carga) queda grabado como si el enlace estuviera muerto, y esa candidata
desaparece del reparto para siempre.

Caso que lo destapo: una lamina MEB de Zenodo elegida a mano para Reussoolina
figuraba como no viva en la cache; comprobada de nuevo devolvia HTTP 200.

Aqui se repasan SOLO las marcadas como muertas, en serie y con espera larga.
Las que resucitan vuelven al reparto.
"""
import json
import os
import time

import requests

import forams_util as U

RUTA = os.path.join(U.SALIDAS, "urls_verificadas.json")
_ses = requests.Session()
_ses.headers.update({"User-Agent": U.UA})
NAV = {"User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/126.0 Safari/537.36")}


def viva(url):
    for cabeceras in ({}, NAV):
        try:
            r = _ses.head(url, timeout=45, allow_redirects=True,
                          headers=cabeceras)
            if r.status_code in (403, 405, 501) or not r.headers.get("Content-Type"):
                r = _ses.get(url, timeout=45, stream=True, headers=cabeceras)
                r.close()
            tipo = (r.headers.get("Content-Type") or "").split(";")[0]
            if r.status_code == 200 and tipo.startswith("image/"):
                return True
        except requests.RequestException:
            continue
    return False


def main():
    with open(RUTA, encoding="utf-8") as fh:
        ver = json.load(fh)
    muertas = [u for u, ok in ver.items() if not ok]
    print(f"Enlaces en caché      : {len(ver)}")
    print(f"Marcados como muertos : {len(muertas)}")
    if not muertas:
        return

    resucitados = 0
    for i, u in enumerate(muertas, 1):
        if viva(u):
            ver[u] = True
            resucitados += 1
            print(f"  [{i}/{len(muertas)}] RESUCITA {u[:88]}", flush=True)
        if i % 25 == 0:
            with open(RUTA, "w", encoding="utf-8") as fh:
                json.dump(ver, fh)
            print(f"  ...{i}/{len(muertas)}  resucitados={resucitados}", flush=True)
        time.sleep(0.4)

    with open(RUTA, "w", encoding="utf-8") as fh:
        json.dump(ver, fh)
    print(f"\n{'=' * 70}")
    print(f"RESUCITADOS: {resucitados} de {len(muertas)} que figuraban muertos")
    print(f"Enlaces vivos ahora: {sum(1 for v in ver.values() if v)} / {len(ver)}")
    if resucitados:
        print("Ejecutar de nuevo paso5e_unicidad.py para que vuelvan al reparto.")
    print("=" * 70)


if __name__ == "__main__":
    main()
