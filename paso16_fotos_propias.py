# -*- coding: utf-8 -*-
"""PASO 16 - Cruce con la base de fotografias propias del autor.

Lee fotos_propias.txt (un genero por linea) y marca la columna «¿Hay foto
propia del autor?» de los generos de la lista.

Se marca UNICAMENTE el genero que figura en la lista, por su nombre. Antes se
admitian tambien los sinonimos de WoRMS, y eso producia dos errores:

  - de atribucion: el indice se construia recorriendo la lista con setdefault,
    de modo que un sinonimo de un genero anterior se quedaba con el nombre
    antes de que llegara su dueño legitimo. La foto de 'Elphidium' marcaba
    Cribrononion —que lo tiene como sinonimo y va antes en la lista— y dejaba
    Elphidium sin marcar, estando los dos en la lista.
  - de alcance: 'Mesorotalia' no esta en la lista y aun asi marcaba Buccella.

Los nombres que no estan en la lista se informan en el CSV, indicando si son
sinonimo de alguno que si esta, pero no marcan casilla. Ademas se sugieren
correcciones por semejanza ortografica, porque una errata al teclear
('Hazawaia' por 'Hanzawaia') haria perder una fotografia que si existe.

Salida: salidas/fotos_propias_cruce.csv y el diccionario que consume el PASO 7
para rellenar la columna «¿Hay foto propia del autor?».
"""
import csv
import difflib
import json
import os
import re
import sys

import forams_util as U

ENTRADA = os.path.join(U.BASE, "fotos_propias.txt")
SALIDA = os.path.join(U.SALIDAS, "fotos_propias_cruce.csv")
MAPA = os.path.join(U.SALIDAS, "fotos_propias_mapa.json")


def leer_lista_propia():
    nombres = []
    with open(ENTRADA, encoding="utf-8") as fh:
        for linea in fh:
            linea = linea.strip()
            if not linea or linea.startswith("#"):
                continue
            for parte in re.split(r"[,;]", linea):
                parte = parte.strip()
                if parte:
                    nombres.append(parte)
    return nombres


def main():
    U.asegurar_dirs()
    generos = [g["genero"] for g in U.leer_generos()]
    alias = {}
    with open(os.path.join(U.SALIDAS, "alias_taxonomicos.csv"),
              encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            alias[r["genero_lista"]] = {a.strip().lower()
                                        for a in r["alias"].split("|") if a.strip()}
    with open(os.path.join(U.SALIDAS, "elegidos.json"), encoding="utf-8") as fh:
        elegidos = json.load(fh)
    vacios = {g for g in generos if not elegidos.get(g)}

    # Criterio del autor: se marca UNICAMENTE el genero que figura en su lista.
    # «Si no está ahí pues no se pone, a pesar de que yo tenga fotos».
    #
    # El cruce por sinonimos que habia antes producia dos errores. Uno de
    # atribucion: el indice se llenaba con setdefault recorriendo la lista, de
    # modo que un sinonimo de un genero anterior se quedaba con el nombre antes
    # de que llegara su dueño legitimo — la foto de 'Elphidium' marcaba
    # Cribrononion (que lo tiene como sinonimo y va antes) y dejaba Elphidium
    # sin marcar, estando los dos en la lista. Otro de alcance: 'Mesorotalia',
    # que NO esta en la lista, marcaba Buccella.
    #
    # El indice de sinonimos se conserva, pero solo para INFORMAR en el CSV de
    # que ese nombre corresponde a un genero de la lista; no marca la casilla.
    indice = {g.lower(): g for g in generos}
    indice_sinonimos = {}
    for g in generos:
        for a in alias.get(g, set()):
            if a not in indice:
                indice_sinonimos.setdefault(a, g)

    propios = leer_lista_propia()
    print(f"Géneros en tu base : {len(propios)}")
    print(f"Géneros de la lista: {len(generos)}  (vacíos: {len(vacios)})")

    filas, mapa = [], {}
    sin_casar = []
    for nombre in propios:
        clave = nombre.lower()
        g = indice.get(clave)
        if not g:
            # No esta en la lista. Si es sinonimo de uno que si esta, se dice
            # -es informacion util para el autor-, pero NO se marca la casilla.
            syn = indice_sinonimos.get(clave)
            if syn:
                filas.append({"nombre_en_tu_base": nombre,
                              "genero_de_la_lista": "",
                              "correspondencia": f"sinónimo de {syn}, que sí "
                                                 f"está en tu lista; NO se marca",
                              "sugerencia": syn, "estado_del_genero": ""})
                sin_casar.append((nombre, syn))
                continue
            # errata probable: se sugiere el mas parecido
            cerca = difflib.get_close_matches(nombre, list(indice), n=1,
                                              cutoff=0.85)
            sugerido = indice[cerca[0]] if cerca else ""
            sin_casar.append((nombre, sugerido))
            filas.append({"nombre_en_tu_base": nombre, "genero_de_la_lista": "",
                          "correspondencia": "NO CASA",
                          "sugerencia": sugerido,
                          "estado_del_genero": ""})
            continue
        via = "nombre de la lista"
        estado = "SIN IMAGEN — tu foto lo resuelve" if g in vacios else \
                 "ya tiene imagen de uso libre"
        mapa[g] = nombre
        filas.append({"nombre_en_tu_base": nombre, "genero_de_la_lista": g,
                      "correspondencia": via, "sugerencia": "",
                      "estado_del_genero": estado})

    cubiertos = sorted(g for g in mapa if g in vacios)
    ya_tenian = sorted(g for g in mapa if g not in vacios)

    with open(SALIDA, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)
    with open(MAPA, "w", encoding="utf-8") as fh:
        json.dump(mapa, fh, indent=1, ensure_ascii=False)

    print(f"\n{'=' * 74}")
    print(f"GÉNEROS SIN IMAGEN QUE TU BASE RESUELVE: {len(cubiertos)}")
    print("=" * 74)
    for g in cubiertos:
        n = mapa[g]
        extra = "" if n == g else f"  (en tu base como «{n}»)"
        print(f"  {g}{extra}")

    print(f"\nGéneros de tu base que ya tenían imagen libre: {len(ya_tenian)}")
    print(f"Siguen sin imagen y sin foto propia: "
          f"{len(vacios) - len(cubiertos)}")
    for g in sorted(vacios - set(mapa)):
        print(f"  {g}")

    if sin_casar:
        print(f"\n*** {len(sin_casar)} nombres de tu base NO corresponden a "
              f"ningún género de la lista:")
        for n, s in sin_casar:
            print(f"  {n:<24} {'¿quisiste decir ' + s + '?' if s else ''}")
    print(f"\nDetalle: {SALIDA}")


if __name__ == "__main__":
    main()
