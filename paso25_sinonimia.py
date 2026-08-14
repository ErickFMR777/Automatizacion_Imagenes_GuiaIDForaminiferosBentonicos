# -*- coding: utf-8 -*-
"""PASO 25 - Recuperar por sinonimia los generos que quedaron SIN foto.

El criterio del PASO 24 exige que el nombre entregado empiece por el genero de
la lista, y eso deja fuera un caso que el autor considera recuperable: el
ejemplar es del taxon correcto, pero publicado bajo un genero SINONIMO. Ocurre
con Nummulopyrgo, cuya unica imagen libre es 'Biloculina milletti', nombre
aceptado Pseudopyrgo millettii (Cushman, 1917), y Pseudopyrgo es sinonimo de
Nummulopyrgo en WoRMS.

No se fabrica la combinacion. «Nummulopyrgo millettii» no es un nombre
publicado y escribirlo seria inventar nomenclatura, asi que se entrega el
nombre real y la celda «Especie de la imagen usada» lleva DEBAJO, en la misma
casilla, la aclaracion de que ese genero es sinonimo del de la lista.

Solo se aplica a los generos que a estas alturas NO tienen imagen: es una
excepcion para no perder cobertura, no una via para relajar el criterio en
filas que ya cumplen.

  python paso25_sinonimia.py            informa
  python paso25_sinonimia.py --aplicar  asigna las imagenes recuperadas
"""
import collections
import csv
import json
import os
import sys

import forams_util as U
from paso4_cosecha import cargar_candidatos, clave_orden
from paso5_consolidar import guardar_evidencia
from paso20_vistas import (generos_validos, leer_taxonomia,
                           pertenece_al_genero)

RUTA_ELEGIDOS = os.path.join(U.SALIDAS, "elegidos.json")
RUTA = os.path.join(U.SALIDAS, "sinonimia_recuperada.csv")

# Fuentes cuya ficha declara la licencia en el HTML que sirve (PASO 18). Se
# prefieren: recuperar cobertura no puede costar la comprobabilidad.
FUENTES_CON_PRUEBA = ("iDigBio",)


def _contexto():
    excl, fuera = {}, set()
    ruta = os.path.join(U.BASE, "exclusiones_visuales.json")
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as fh:
            d = json.load(fh)
        excl = dict(d.get("por_url") or {})
        fuera = set((d.get("fuentes_excluidas") or {}).keys())
    verificadas = {}
    rv = os.path.join(U.SALIDAS, "urls_verificadas.json")
    if os.path.exists(rv):
        with open(rv, encoding="utf-8") as fh:
            verificadas = json.load(fh)
    return excl, fuera, verificadas


def _genero_sinonimo(det):
    """Extrae el genero sinonimo del motivo de rechazo del PASO 24."""
    # «X» queda en Pseudopyrgo, sinónimo de Nummulopyrgo: ...
    import re
    m = re.search(r"queda en (\w+), sinónimo de", det or "")
    return m.group(1) if m else ""


def main():
    aplicar = "--aplicar" in sys.argv
    with open(RUTA_ELEGIDOS, encoding="utf-8") as fh:
        elegidos = json.load(fh)
    tax = leer_taxonomia()
    excl, fuera, verificadas = _contexto()

    por = collections.defaultdict(list)
    for c in cargar_candidatos():
        if c.get("estado_final") == "aceptada" and c.get("url_imagen"):
            por[c["genero"]].append(c)
    for g in por:
        por[g].sort(key=clave_orden)

    usadas = {c["url_imagen"]: g for g, c in elegidos.items()
              if c and c.get("url_imagen")}
    for g, c in elegidos.items():
        for p in (c or {}).get("paneles") or []:
            usadas.setdefault(p.get("url_imagen", ""), g)

    sin_foto = [g for g, c in elegidos.items() if not c]
    filas, recuperados = [], []

    for g in sin_foto:
        opciones = [x for x in por.get(g, [])
                    if x["url_imagen"] not in excl
                    and x.get("fuente") not in fuera
                    and verificadas.get(x["url_imagen"], True)
                    and usadas.get(x["url_imagen"], g) == g]
        # las de fuente comprobable primero, sin alterar el orden de calidad
        opciones.sort(key=lambda x: (x.get("fuente") not in FUENTES_CON_PRUEBA,
                                     clave_orden(x)))
        elegida = None
        for x in opciones[:20]:
            ok, det = pertenece_al_genero(x, g, tax)
            if ok:
                continue                    # lo habria cogido el PASO 24
            syn = _genero_sinonimo(det)
            if syn:
                elegida = (x, syn, det)
                break
        if not elegida:
            filas.append({"genero": g, "estado": "sin_opcion", "especie": "",
                          "genero_sinonimo": "", "detalle":
                          f"{len(opciones)} candidatas libres, ninguna del "
                          f"género ni de un sinónimo suyo"})
            continue

        x, syn, det = elegida
        nuevo = dict(x)
        nuevo["genero_sinonimo"] = syn
        # La nota va DENTRO de la celda de especie, debajo del nombre: quien
        # lee la fila tiene que ver ahi mismo por que el nombre no empieza por
        # el genero de la lista.
        nuevo["especie_sinonimia_nota"] = (
            f"({syn} es sinónimo de {g} en WoRMS: el ejemplar es del mismo "
            f"taxón, publicado bajo el otro nombre genérico)")
        if aplicar:
            elegidos[g] = nuevo
            usadas[x["url_imagen"]] = g
            guardar_evidencia(g, nuevo, por.get(g, []))
        recuperados.append((g, syn, x.get("especie") or x.get("titulo") or "?",
                            x.get("fuente"), x.get("lic_id")))
        filas.append({"genero": g, "estado": "recuperado",
                      "especie": x.get("especie") or "",
                      "genero_sinonimo": syn, "detalle": det})

    if aplicar:
        tmp = RUTA_ELEGIDOS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(elegidos, fh, indent=1, ensure_ascii=False, default=str)
        os.replace(tmp, RUTA_ELEGIDOS)

    with open(RUTA, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["genero", "estado", "especie",
                                           "genero_sinonimo", "detalle"])
        w.writeheader()
        w.writerows(filas)

    print("=" * 74)
    print(f"Géneros sin foto examinados : {len(sin_foto)}")
    print(f"RECUPERADOS por sinonimia   : {len(recuperados)}")
    for g, syn, esp, fuente, lic in recuperados:
        print(f"  {g:<20} {esp[:32]:<34} ({syn} = {g})  {fuente} {lic}")
    print(f"Sin opción                  : {len(sin_foto) - len(recuperados)}")
    print(f"\nDetalle: {RUTA}")
    print("=" * 74)
    if not aplicar:
        print("SIMULACIÓN. Para escribir: python paso25_sinonimia.py --aplicar")


if __name__ == "__main__":
    main()
