# -*- coding: utf-8 -*-
"""PASO 26 - Toda fila con una pagina donde SE VEA la licencia.

Requisito del autor: «todas deben tener la pagina para ver la licencia, esto es
vital, poder ver la licencia de la foto».

Quedan filas de Zenodo cuya ficha declara la licencia pero que sirven un
interstitial de comprobacion de navegador al cliente automatizado (HTTP 200,
~580 bytes). La licencia esta ahi para una persona, pero el proyecto no puede
limitarse a afirmarlo: hay que dar un enlace donde se compruebe.

Aqui se busca esa prueba en dos escalones y se VERIFICA que el patron de la
licencia aparece de verdad en lo que se entrega:

  1. copia archivada en la Wayback Machine de la MISMA ficha. Es la misma
     pagina servida por un tercero independiente y sin el interstitial.
  2. si no hay copia, se pide su creacion (Save Page Now) y se relee.

La URL verificada se guarda en 'pagina_licencia_alterna' y se publica en una
columna propia del entregable. No sustituye a la pagina fuente: la acompaña,
igual que hizo el PASO 18d con la segunda declaracion del Smithsonian.

Lo que NO se hace: dar por buena una copia archivada sin mirarla. Si la copia
tampoco muestra la licencia, la fila se declara sin prueba visible y se dice,
en vez de publicar un enlace que promete algo que no cumple.

  python paso26_pagina_licencia.py            informa
  python paso26_pagina_licencia.py --aplicar  escribe elegidos.json
"""
import csv
import json
import os
import re
import sys
import time

import requests

import forams_util as U
from paso5c_capturar import capturar_segunda
from paso10_interventoria import patron_licencia
from paso18_licencia_visible import texto_util, texto_json

RUTA_ELEGIDOS = os.path.join(U.SALIDAS, "elegidos.json")
RUTA = os.path.join(U.SALIDAS, "pagina_licencia.csv")

_ses = requests.Session()
_ses.headers.update({
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/126.0.0.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
})


def _declara(html, pat):
    return bool(re.search(pat, texto_util(html), re.I)
                or re.search(pat, texto_json(html), re.I))


def _snapshot_existente(url):
    try:
        r = _ses.get("https://archive.org/wayback/available",
                     params={"url": url}, timeout=60)
        d = r.json()
        return ((d.get("archived_snapshots") or {}).get("closest") or {}).get("url")
    except (requests.RequestException, ValueError):
        return None


def _pedir_archivado(url):
    try:
        r = _ses.get("https://web.archive.org/save/" + url, timeout=180,
                     allow_redirects=True)
        if r.status_code == 200 and "/web/" in r.url:
            return r.url
    except requests.RequestException:
        pass
    return None


def prueba_visible(url, lic):
    """(url_verificada, via) o (None, motivo) para esa ficha."""
    pat = patron_licencia(lic)
    if not pat:
        return None, f"licencia no reconocida: {lic}"
    for via, obtener in (("copia archivada", _snapshot_existente),
                         ("copia archivada (creada ahora)", _pedir_archivado)):
        snap = obtener(url)
        if not snap:
            continue
        try:
            r = _ses.get(snap, timeout=120)
        except requests.RequestException:
            continue
        if r.status_code == 200 and _declara(r.text, pat):
            return snap, via
        time.sleep(1)
    return None, "ni la ficha ni su copia archivada muestran la licencia"


def main():
    aplicar = "--aplicar" in sys.argv
    with open(RUTA_ELEGIDOS, encoding="utf-8") as fh:
        elegidos = json.load(fh)

    ruta_lv = os.path.join(U.SALIDAS, "licencia_visible.csv")
    if not os.path.exists(ruta_lv):
        sys.exit("Falta licencia_visible.csv. Ejecutar antes paso18.")
    with open(ruta_lv, encoding="utf-8-sig", newline="") as fh:
        pendientes = [r["genero"] for r in csv.DictReader(fh)
                      if r.get("estado") != "visible"]
    print(f"Filas sin licencia visible en su página: {len(pendientes)}\n")

    filas, resueltas, sin = [], [], []
    for i, g in enumerate(pendientes, 1):
        c = elegidos.get(g)
        if not c:
            continue
        url, lic = c.get("url_pagina", ""), c.get("lic_id", "")
        snap, via = prueba_visible(url, lic)
        if snap:
            if aplicar:
                c["pagina_licencia_alterna"] = snap
                c["pagina_licencia_via"] = via
                # Se rellena tambien el campo de segunda declaracion que ya
                # conocen el PASO 7 (Observaciones) y el PASO 10: para ellos
                # esto es exactamente eso, otra pagina publica donde consta la
                # licencia de ESTA imagen. Sin conectarlo, la interventoria
                # seguia dando la fila por defectuosa aunque la prueba
                # existiera y estuviera verificada.
                c["licencia_2a_pagina"] = snap
                c["licencia_2a_nota"] = (
                    "copia archivada de la ficha, donde se lee la licencia "
                    "(el repositorio sirve un interstitial al cliente "
                    "automatizado)")
                # Y se GUARDA esa copia como comprobante en disco. La
                # interventoria no se fia de un campo del JSON: abre el
                # fichero .2a.html.gz y busca la licencia dentro. Sin la
                # captura, la fila seguia contando como acreditada solo por
                # el endpoint aunque la prueba de pagina existiera.
                capturar_segunda(g, snap)
            resueltas.append((g, via))
            print(f"  [{i}/{len(pendientes)}] {g:<20} OK  {via}")
        else:
            sin.append((g, via))
            print(f"  [{i}/{len(pendientes)}] {g:<20} --  {via}")
        filas.append({"genero": g, "fuente": c.get("fuente", ""),
                      "licencia": lic, "url_pagina": url,
                      "pagina_verificada": snap or "", "via": via})

    if aplicar:
        tmp = RUTA_ELEGIDOS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(elegidos, fh, indent=1, ensure_ascii=False, default=str)
        os.replace(tmp, RUTA_ELEGIDOS)

    with open(RUTA, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["genero", "fuente", "licencia",
                                           "url_pagina", "pagina_verificada",
                                           "via"])
        w.writeheader()
        w.writerows(filas)

    print(f"\n{'=' * 74}")
    print(f"Con página verificada : {len(resueltas)}")
    print(f"Sin prueba visible    : {len(sin)}")
    for g, m in sin:
        print(f"  {g:<20} {m}")
    print(f"\nDetalle: {RUTA}")
    print("=" * 74)
    if not aplicar:
        print("SIMULACIÓN. Para escribir: python paso26_pagina_licencia.py --aplicar")


if __name__ == "__main__":
    main()
