# -*- coding: utf-8 -*-
"""PASO 9 - Reparaciones detectadas por la auditoria del PASO 8.

1. Host del portal de iDigBio. Las URL construidas como
   www.idigbio.org/portal/mediarecords/{uuid} devuelven 404; el portal esta en
   portal.idigbio.org. Afectaba a 191 de 309 filas: la pagina donde se confirma
   la licencia no existia, y las capturas probatorias de esas paginas eran
   paginas de error.

2. Enlaces de imagen caidos. Se marcan como no validos para que la reasignacion
   del PASO 5e elija otra candidata.

3. Capturas invalidas. Se borran las que guardaron un 404/403/5xx para que se
   vuelvan a tomar contra la URL correcta.
"""
import json
import os
import sys

import forams_util as U

VIEJO = "https://www.idigbio.org/portal/"
NUEVO = "https://portal.idigbio.org/portal/"


def reparar_jsonl():
    d = os.path.join(U.SALIDAS, "candidatos")
    total = 0
    for f in sorted(os.listdir(d)):
        if not f.endswith(".jsonl"):
            continue
        ruta = os.path.join(d, f)
        with open(ruta, encoding="utf-8") as fh:
            texto = fh.read()
        n = texto.count(VIEJO)
        if not n:
            continue
        tmp = ruta + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(texto.replace(VIEJO, NUEVO))
        os.replace(tmp, ruta)
        total += n
        print(f"  {f}: {n} URL corregidas")
    return total


def reparar_elegidos():
    ruta = os.path.join(U.SALIDAS, "elegidos.json")
    with open(ruta, encoding="utf-8") as fh:
        texto = fh.read()
    n = texto.count(VIEJO)
    if n:
        with open(ruta, "w", encoding="utf-8") as fh:
            fh.write(texto.replace(VIEJO, NUEVO))
    return n


def invalidar_imagenes(urls_rotas):
    ruta = os.path.join(U.SALIDAS, "urls_verificadas.json")
    ver = {}
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as fh:
            ver = json.load(fh)
    for u in urls_rotas:
        ver[u] = False
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(ver, fh)
    return len(urls_rotas)


def limpiar_capturas():
    """Borra las capturas que guardaron una pagina de error."""
    d = os.path.join(U.SALIDAS, "evidencia_paginas")
    indice = os.path.join(d, "_indice.json")
    if not os.path.exists(indice):
        return 0
    with open(indice, encoding="utf-8") as fh:
        idx = json.load(fh)
    fuera = [g for g, v in idx.items()
             if str(v.get("http")) != "200" or VIEJO in str(v.get("url"))]
    for g in fuera:
        p = os.path.join(d, f"{g}.html.gz")
        if os.path.exists(p):
            os.remove(p)
        idx.pop(g, None)
    with open(indice, "w", encoding="utf-8") as fh:
        json.dump(idx, fh, indent=1, ensure_ascii=False)
    return len(fuera)


def main():
    U.asegurar_dirs()
    print("1. Host del portal de iDigBio")
    n1 = reparar_jsonl()
    n2 = reparar_elegidos()
    print(f"   candidatos: {n1} URL | elegidos.json: {n2} URL")

    print("\n2. Enlaces de imagen caidos detectados por la auditoria")
    with open(os.path.join(U.SALIDAS, "elegidos.json"), encoding="utf-8") as fh:
        elegidos = json.load(fh)
    rotas = []
    for g in sys.argv[1:]:
        c = elegidos.get(g)
        if c and c.get("url_imagen"):
            rotas.append(c["url_imagen"])
            print(f"   {g}: {c['url_imagen'][:88]}")
    if rotas:
        invalidar_imagenes(rotas)
        print(f"   {len(rotas)} marcadas como no validas; el PASO 5e elegira otra")
    else:
        print("   ninguna indicada")

    print("\n3. Capturas probatorias invalidas")
    n3 = limpiar_capturas()
    print(f"   {n3} borradas; se volveran a tomar contra la URL correcta")


if __name__ == "__main__":
    main()
