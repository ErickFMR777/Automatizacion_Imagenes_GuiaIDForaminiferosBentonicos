# -*- coding: utf-8 -*-
"""PASO 27 - Coherencia total de la base, fila a fila e imagen a imagen.

Los controles del proyecto estan repartidos: el PASO 8 audita el Excel, el 10
lo reconstruye desde fuera, el 17 liga licencia y figura, el 18 comprueba que se
lea en la pagina, el 22 hace lo propio con los paneles y el 24 con el genero.
Cada uno mira su parte. Este paso mira la fila ENTERA y, sobre todo, mira que
las partes concuerden entre si, que es donde se han colado los defectos de esta
sesion: una imagen sustituida y una captura que seguia describiendo la anterior,
un panel trasladado de portal con la ficha vieja guardada, un endpoint que
archivaba la respuesta de Wayback en vez del registro.

Para CADA imagen del entregable (principal y panel) comprueba:

  1. enlace de imagen vivo y que devuelva una imagen de verdad
  2. pagina fuente viva
  3. licencia libre segun el clasificador (no NC, no ND)
  4. licencia legible en esa pagina, o en la copia archivada verificada
  5. licencia ligada a ESA figura en la respuesta cruda
  6. el ejemplar es del genero de la fila, con especie aceptada
  7. la evidencia describe la imagen y la pagina que se entregan, y conserva
     su _crudo
  8. la captura existe, corresponde a esa URL y su SHA-256 cuadra con el indice
  9. la imagen no se repite en otro genero
 10. los campos de la fila (credito, atribucion, URL de licencia, repositorio)
     estan rellenos y son coherentes con la licencia declarada

Salida: salidas/coherencia_total.csv con una linea por imagen y el detalle de
cada incumplimiento. No corrige nada; para eso estan los pasos 24, 25 y 26.
"""
import collections
import csv
import gzip
import hashlib
import json
import os
import re
import sys
import time
import concurrent.futures as cf

import requests

import forams_util as U
import licencias
from paso5_consolidar import url_viva
from paso5c_capturar import DIR_PAG, INDICE
from paso10_interventoria import patron_licencia
from paso17_licencia_por_figura import VERIFICADORES
from paso18_licencia_visible import declara
from paso20_vistas import leer_taxonomia, pertenece_al_genero
from paso22_verificar_paneles import crudo_como_respuesta

RUTA = os.path.join(U.SALIDAS, "coherencia_total.csv")

_ses = requests.Session()
_ses.headers.update({"User-Agent": U.UA})


def _leer(clave, sufijo=".html.gz"):
    p = os.path.join(DIR_PAG, f"{clave}{sufijo}")
    if not os.path.exists(p):
        return None
    try:
        with gzip.open(p, "rb") as fh:
            return fh.read().decode("utf-8", "ignore")
    except OSError:
        return None


def _sha(clave, sufijo=".html.gz"):
    p = os.path.join(DIR_PAG, f"{clave}{sufijo}")
    if not os.path.exists(p):
        return None
    with gzip.open(p, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def imagenes(elegidos):
    """(genero, etiqueta, candidato, clave_de_captura) de todo lo que se entrega."""
    for g, c in sorted(elegidos.items()):
        if not c:
            continue
        paneles = c.get("paneles") or []
        yield g, "", c, g
        for p in paneles:
            if p.get("etiqueta") == "a":
                continue          # duplica la principal
            yield g, p["etiqueta"], p, f"{g}__{p['etiqueta']}"


def main():
    with open(os.path.join(U.SALIDAS, "elegidos.json"), encoding="utf-8") as fh:
        elegidos = json.load(fh)
    tax = leer_taxonomia()
    indice = {}
    if os.path.exists(INDICE):
        with open(INDICE, encoding="utf-8") as fh:
            indice = json.load(fh)

    trabajo = list(imagenes(elegidos))
    print(f"Imágenes a comprobar: {len(trabajo)} "
          f"({sum(1 for _, e, _, _ in trabajo if not e)} principales, "
          f"{sum(1 for _, e, _, _ in trabajo if e)} paneles)\n")

    # 1 y 2: enlaces, en paralelo y una sola vez por URL
    urls_img = sorted({c.get("url_imagen") for _, _, c, _ in trabajo
                       if c.get("url_imagen")})
    urls_pag = sorted({c.get("url_pagina") for _, _, c, _ in trabajo
                       if c.get("url_pagina")})

    def _pagina_viva(u):
        try:
            r = _ses.head(u, timeout=45, allow_redirects=True)
            if r.status_code in (403, 405, 501):
                r = _ses.get(u, timeout=45, stream=True)
                r.close()
            return r.status_code
        except requests.RequestException:
            return 0

    vivas_img, vivas_pag = {}, {}
    with cf.ThreadPoolExecutor(max_workers=12) as ex:
        for u, ok in zip(urls_img, ex.map(url_viva, urls_img)):
            vivas_img[u] = ok
    print(f"  enlaces de imagen vivos : "
          f"{sum(1 for v in vivas_img.values() if v)}/{len(urls_img)}")
    with cf.ThreadPoolExecutor(max_workers=10) as ex:
        for u, cod in zip(urls_pag, ex.map(_pagina_viva, urls_pag)):
            vivas_pag[u] = cod
    # 429 = «vas demasiado rapido», no «la pagina no esta». Comprobar en
    # paralelo las 55 fichas de Zenodo agota su cuota y las devolvia todas
    # como defectuosas: 55 fallos inventados sobre paginas perfectamente
    # vivas. Es la misma distincion que hace get_json() entre 'vacio' y
    # 'fallo', y aqui se resuelve reintentando en serie y sin prisa.
    # Una sola ronda con pausa corta no basta: Zenodo sigue devolviendo 429 a
    # ocho de ellas y volvian a contarse como defectuosas. Se reintenta en
    # varias rondas, con la pausa creciendo, hasta que la cuota se libera; solo
    # si aguanta el 429 despues de eso se da por fallo.
    for ronda, pausa in enumerate((3, 8, 15), 1):
        limitadas = [u for u, c in vivas_pag.items() if c == 429]
        if not limitadas:
            break
        print(f"  ronda {ronda}: {len(limitadas)} páginas con HTTP 429 "
              f"(límite de peticiones); reintentando en serie cada {pausa}s...")
        for i, u in enumerate(limitadas, 1):
            time.sleep(pausa)
            vivas_pag[u] = _pagina_viva(u)
            if i % 20 == 0:
                print(f"    {i}/{len(limitadas)}", flush=True)
    print(f"  páginas fuente vivas    : "
          f"{sum(1 for v in vivas_pag.values() if v == 200)}/{len(urls_pag)}")

    # 9: unicidad
    cuenta_url = collections.Counter(c.get("url_imagen") for _, _, c, _ in trabajo)

    filas = []
    for g, et, c, clave in trabajo:
        fallos = []
        url_img = c.get("url_imagen") or ""
        url_pag = c.get("url_pagina") or ""
        lic = c.get("lic_id") or ""

        if not vivas_img.get(url_img):
            fallos.append("el enlace de la imagen no responde o no es imagen")
        if vivas_pag.get(url_pag) != 200:
            fallos.append(f"la página fuente responde {vivas_pag.get(url_pag)}")

        est = licencias.clasificar(c.get("lic_texto") or lic)["estado"]
        if est != "libre":
            fallos.append(f"licencia no libre: {lic} ({est})")

        pat = patron_licencia(lic)
        pagina = _leer(clave)
        visible = False
        if pat and pagina:
            visible = declara(pagina, pat, url_pag)[0]
        if not visible:
            alt = c.get("pagina_licencia_alterna") or c.get("licencia_2a_pagina")
            if alt:
                visible = "por copia archivada"
            else:
                fallos.append("la licencia no se lee en su página ni hay copia "
                              "archivada verificada")

        fn = VERIFICADORES.get(c.get("fuente"))
        crudo = crudo_como_respuesta(c)
        if fn is None:
            fallos.append(f"sin verificador para la fuente {c.get('fuente')}")
        elif crudo is None:
            fallos.append("la imagen no conserva su respuesta cruda (_crudo)")
        else:
            try:
                res, _det = fn(c, json.dumps(crudo, ensure_ascii=False))
                if res is False:
                    fallos.append("la licencia no acompaña a esta figura en la "
                                  "respuesta cruda")
            except Exception as exc:
                fallos.append(f"error al verificar la figura: {type(exc).__name__}")

        if not c.get("genero_sinonimo"):
            ok_gen, det_gen = pertenece_al_genero(c, g, tax)
            if not ok_gen:
                fallos.append(f"taxón: {det_gen}")

        if not et:
            pe = os.path.join(U.EVIDENCIA, f"{g}.json")
            if not os.path.exists(pe):
                fallos.append("no hay fichero de evidencia")
            else:
                with open(pe, encoding="utf-8") as fh:
                    ev = json.load(fh)
                el = ev.get("elegido") or {}
                if el.get("url_imagen") != url_img:
                    fallos.append("la evidencia describe OTRA imagen")
                if el.get("url_pagina") != url_pag:
                    fallos.append("la evidencia describe OTRA página fuente")
                if "_crudo" not in el:
                    fallos.append("la evidencia no conserva _crudo")

        reg = indice.get(clave) or {}
        if pagina is None:
            fallos.append("no hay captura de la página")
        else:
            if reg.get("url") and reg["url"] != url_pag:
                fallos.append("la captura guardada es de OTRA página")
            if reg.get("sha256") and _sha(clave) != reg["sha256"]:
                fallos.append("el SHA-256 de la captura no cuadra con el índice")

        if cuenta_url.get(url_img, 0) > 1:
            fallos.append("esta imagen se usa en más de una fila")

        # El panel «a» duplica la imagen principal: si divergen, la hoja
        # «Paneles» y la fila entregan cosas distintas para la MISMA imagen.
        # Bolivinella y Candeina conservaban en su «a» el ark del Smithsonian
        # anterior al traslado a iDigBio, una página que no acredita la
        # licencia, mientras la fila daba la buena.
        if not et:
            pa = next((p for p in (c.get("paneles") or [])
                       if p.get("etiqueta") == "a"), None)
            if pa and any((pa.get(k) or "") != (c.get(k) or "")
                          for k in ("url_imagen", "url_pagina", "lic_id",
                                    "fuente")):
                fallos.append("el panel «a» no coincide con la fila que duplica")

        if str(c.get("requiere_atribucion") or "").lower().startswith("s") \
                and not (c.get("autor") or c.get("institucion")):
            fallos.append("exige atribución y no hay crédito")
        if not c.get("lic_url"):
            fallos.append("sin URL de licencia")

        filas.append({"genero": g, "panel": et or "principal",
                      "fuente": c.get("fuente", ""), "licencia": lic,
                      "licencia_visible": ("sí" if visible is True else
                                           (visible or "NO")),
                      "n_fallos": len(fallos),
                      "fallos": " | ".join(fallos),
                      "url_imagen": url_img, "url_pagina": url_pag})

    with open(RUTA, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)

    malas = [f for f in filas if f["n_fallos"]]
    print(f"\n{'=' * 74}")
    print(f"Imágenes comprobadas : {len(filas)}")
    print(f"SIN NINGÚN FALLO     : {len(filas) - len(malas)}")
    print(f"Con algún fallo      : {len(malas)}")
    if malas:
        motivos = collections.Counter()
        for f in malas:
            for m in f["fallos"].split(" | "):
                motivos[m[:60]] += 1
        print("\nPor motivo:")
        for m, n in motivos.most_common():
            print(f"  {n:>3}  {m}")
        print("\nDetalle (primeras 25):")
        for f in malas[:25]:
            print(f"  {f['genero']:<20} {f['panel']:<10} {f['fallos'][:88]}")
    print(f"\nInforme: {RUTA}")
    print("=" * 74)
    return 0 if not malas else 1


if __name__ == "__main__":
    sys.exit(main())
