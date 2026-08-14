# -*- coding: utf-8 -*-
"""PASO 4b - Pasada de mejora: subir de nivel 2 a nivel 1 usando los alias.

La pasada 2 del PASO 4 solo consultaba alias para generos SIN ninguna imagen.
Pero el MEB moderno se publica bajo el nombre valido actual, asi que un genero
resuelto con una foto de museo bajo su nombre antiguo puede tener MEB publicado
bajo el nombre valido. Esta pasada busca justamente eso.

Solo toca generos cuyo mejor candidato es nivel 2 y que tienen algun alias
distinto del nombre de la lista. Si el alias coincide con el nombre ya
consultado, la cache responde sin gasto de red.
"""
import csv
import json
import os

import forams_util as U
import fuentes
from paso4_cosecha import (DIR_CAND, MAX_ALIAS, cargar_candidatos, lanzar,
                           reparar_marcas_falsas)


def leer_alias():
    ruta = os.path.join(U.SALIDAS, "alias_taxonomicos.csv")
    with open(ruta, "r", encoding="utf-8-sig", newline="") as fh:
        return {r["genero_lista"]: r for r in csv.DictReader(fh)}


def main():
    U.asegurar_dirs()
    reparar_marcas_falsas()
    with open(os.path.join(U.SALIDAS, "elegidos.json"), encoding="utf-8") as fh:
        elegidos = json.load(fh)
    alias = leer_alias()

    # generos ya resueltos pero sin MEB
    objetivo = [g for g, c in elegidos.items()
                if c and c.get("nivel", 9) >= 2]
    tareas, con_alias = [], 0
    for g in objetivo:
        otros = [a.strip() for a in (alias.get(g, {}).get("alias") or "").split("|")]
        otros = [a for a in otros if a and a != g][:MAX_ALIAS]
        if otros:
            con_alias += 1
        for a in otros:
            tareas.append((g, a))

    print(f"Generos resueltos sin MEB      : {len(objetivo)}")
    print(f"De ellos, con alias en WoRMS   : {con_alias}")
    print(f"Pares genero/alias a consultar : {len(tareas)}")
    if not tareas:
        print("Nada que mejorar por esta via.")
        return

    principales = {k: v for k, v in fuentes.ADAPTADORES.items()
                   if k != "smithsonian"}
    lanzar({f: tareas for f in principales}, "mejora", principales)

    # cuantos generos ganan una candidata de nivel 1
    cands = cargar_candidatos()
    con_meb = {}
    for c in cands:
        if c.get("estado_final") == "aceptada" and c.get("nivel") == 1:
            con_meb.setdefault(c["genero"], set()).add(c.get("nombre_buscado"))
    nuevos = [g for g in objetivo if g in con_meb]
    print(f"\n{'=' * 74}")
    print(f"Generos que ahora tienen una candidata MEB: {len(nuevos)}")
    for g in nuevos[:40]:
        bajo = ", ".join(sorted(con_meb[g]))
        print(f"  {g:<22} hallado bajo: {bajo}")
    if len(nuevos) > 40:
        print(f"  ... y {len(nuevos) - 40} mas")
    print("Reejecutar paso5_consolidar.py para que la seleccion los recoja.")
    print("=" * 74)


if __name__ == "__main__":
    main()
