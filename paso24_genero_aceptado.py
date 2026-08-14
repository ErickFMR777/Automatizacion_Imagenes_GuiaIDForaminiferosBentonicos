# -*- coding: utf-8 -*-
"""PASO 24 - Comprobacion FINAL: especie aceptada y del genero.

Requisito del autor: «las especies deben tener nombre aceptado y pertenecer al
genero», siendo el genero la primera palabra del binomio o trinomio. Eso deja
fuera dos cosas distintas:

  - la etiqueta es de otro genero            (Orbitolina concava para Gypsina)
  - la etiqueta es del genero pero su nombre YA NO esta aceptado y la
    combinacion vigente esta en otro sitio  (Rhizammina indivisa, hoy
    Testulosiphon indivisus; Bigenerina arenacea, hoy Vulvulina arenacea)

Se admiten las recombinaciones que caen DENTRO del genero, porque entonces el
nombre que se entrega es el aceptado y empieza por el genero: Truncatulina
lobatula -> Lobatula lobatula.

Por que este paso existe aparte del PASO 20. El filtro del PASO 20 se aplica
al elegir, pero despues la fila sigue cambiando: el PASO 5d reescribe el campo
'especie' con la determinacion autoritativa y los PASOS 18b/18d/18e cambian la
imagen de portal. Cualquiera de esos pasos puede dejar en la fila un nombre que
no habria pasado el filtro. Comprobarlo solo al elegir daba por bueno lo que ya
no lo era: aqui se vuelve a comprobar sobre el estado FINAL y se repara, y se
repite hasta que no quede ninguna fila incumpliendo.

  python paso24_genero_aceptado.py            informa
  python paso24_genero_aceptado.py --aplicar  repara (sustituye o retira)
"""
import collections
import csv
import json
import os
import sys

import forams_util as U
from paso4_cosecha import cargar_candidatos, clave_orden
from paso5_consolidar import guardar_evidencia
from paso20_vistas import pertenece_al_genero, leer_taxonomia

RUTA_ELEGIDOS = os.path.join(U.SALIDAS, "elegidos.json")
RUTA = os.path.join(U.SALIDAS, "genero_aceptado.csv")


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

    # Filas que la interventoria da por defectuosas porque su pagina fuente no
    # acredita la licencia (solo lo hace el endpoint). Si existe alternativa
    # cuya pagina si la declara, se cambia: el entregable promete que quien
    # abra el enlace lee alli la licencia.
    sin_prueba = set()
    ruta_int = os.path.join(U.SALIDAS, "interventoria.csv")
    if os.path.exists(ruta_int):
        with open(ruta_int, encoding="utf-8-sig", newline="") as fh:
            sin_prueba = {r["genero"] for r in csv.DictReader(fh)
                          if r.get("categoria") == "captura"}
    # Y, directamente, toda fila cuya pagina no muestre la licencia. Es el
    # requisito del autor: «todas deben tener la pagina para ver la licencia,
    # esto es vital». Zenodo entra aqui aunque la interventoria no la marque,
    # porque sirve un interstitial al cliente automatizado.
    ruta_lv = os.path.join(U.SALIDAS, "licencia_visible.csv")
    if os.path.exists(ruta_lv):
        with open(ruta_lv, encoding="utf-8-sig", newline="") as fh:
            sin_prueba |= {r["genero"] for r in csv.DictReader(fh)
                           if r.get("estado") != "visible"}
    # Fuentes cuya ficha declara la licencia en el HTML que sirve, comprobado
    # en el PASO 18: son las que pueden sustituir a una que no lo hace.
    FUENTES_CON_PRUEBA = ("iDigBio",)

    # Paneles cuya pagina no acredita la licencia, segun el PASO 22.
    sin_licencia_visible = set()
    ruta_pv = os.path.join(U.SALIDAS, "paneles_verificacion.csv")
    if os.path.exists(ruta_pv):
        with open(ruta_pv, encoding="utf-8-sig", newline="") as fh:
            sin_licencia_visible = {
                (r["genero"], r["panel"]) for r in csv.DictReader(fh)
                if r.get("licencia_visible_en_pagina") != "visible"}

    filas, sustituidos, retirados, paneles_podados = [], [], [], []
    for g in sorted(elegidos):
        c = elegidos[g]
        if not c or not c.get("url_imagen"):
            continue
        # Excepcion aprobada por el autor (PASO 25): el genero solo tiene
        # imagenes publicadas bajo un genero SINONIMO. El ejemplar es del mismo
        # taxon y la celda «Especie» lo declara debajo del nombre, asi que la
        # fila no se retira aqui; retirarla dejaria al genero sin foto teniendo
        # material valido.
        if c.get("genero_sinonimo"):
            filas.append({"genero": g, "estado": "cumple_por_sinonimia",
                          "detalle": f"publicada bajo {c['genero_sinonimo']}, "
                                     f"sinónimo de {g}",
                          "especie": c.get("especie", "")})
            continue
        # Imagen descartada al mirarla (exclusiones_visuales.json). Ningun
        # filtro de metadatos la habria detectado: son figuras de
        # ultraestructura de pared a escala micrometrica, fotos de portaobjetos
        # o paneles de otro taxon, todas con licencia y taxonomia correctas.
        # Los paneles excluidos se retiran de la composicion; si la figura se
        # queda con menos de dos, deja de serlo.
        if c.get("paneles"):
            # Un panel se publica como imagen propia, asi que se le exige lo
            # mismo que a una principal: no estar descartado a la vista, ser
            # del genero con especie aceptada, y PODER MOSTRAR SU LICENCIA en
            # una pagina. Los paneles del Smithsonian con enlace ark no pueden:
            # el ark redirige al buscador del NMNH, que no la declara, y su
            # copia archivada tampoco. Sin esa prueba no entran.
            limpios = [p for p in c["paneles"]
                       if p.get("url_imagen") not in excl
                       and pertenece_al_genero(p, g, tax)[0]
                       and (p.get("etiqueta") == "a"
                            or (g, p.get("etiqueta")) not in sin_licencia_visible)]
            if len(limpios) != len(c["paneles"]):
                if aplicar:
                    if len(limpios) >= 2:
                        c["paneles"] = limpios
                    else:
                        c.pop("paneles", None)
                        c["vistas_estado"] = "revisar"
                paneles_podados.append((g, len(c.get("paneles") or [])))

        if c.get("url_imagen") in excl:
            mejor = next((x for x in por.get(g, [])
                          if x["url_imagen"] not in excl
                          and x.get("fuente") not in fuera
                          and verificadas.get(x["url_imagen"], True)
                          and usadas.get(x["url_imagen"], g) == g
                          and pertenece_al_genero(x, g, tax)[0]), None)
            if mejor is not None:
                nuevo = dict(mejor)
                nuevo["nota_genero"] = ("sustituida: la anterior se descartó al "
                                        "mirarla (ver exclusiones_visuales.json)")
                if aplicar:
                    usadas.pop(c.get("url_imagen", ""), None)
                    usadas[mejor["url_imagen"]] = g
                    elegidos[g] = nuevo
                    guardar_evidencia(g, nuevo, por.get(g, []))
                sustituidos.append((g, c.get("especie") or "?",
                                    mejor.get("especie") or "?"))
                filas.append({"genero": g, "estado": "sustituida_visual",
                              "detalle": excl.get(c["url_imagen"], "")[:90],
                              "especie": mejor.get("especie", "")})
            else:
                if aplicar:
                    usadas.pop(c.get("url_imagen", ""), None)
                    elegidos[g] = None
                retirados.append((g, c.get("especie") or "?",
                                  "descartada al mirarla y sin recambio válido"))
                filas.append({"genero": g, "estado": "retirada",
                              "detalle": "descartada al mirarla, sin recambio",
                              "especie": c.get("especie", "")})
            continue

        ok, det = pertenece_al_genero(c, g, tax)
        if ok and g in sin_prueba and c.get("fuente") not in FUENTES_CON_PRUEBA:
            mejor = next((x for x in por.get(g, [])
                          if x.get("fuente") in FUENTES_CON_PRUEBA
                          and x["url_imagen"] not in excl
                          and verificadas.get(x["url_imagen"], True)
                          and usadas.get(x["url_imagen"], g) == g
                          and pertenece_al_genero(x, g, tax)[0]), None)
            if mejor is not None:
                nuevo = dict(mejor)
                for k in ("vistas_requeridas", "vistas_clase", "vistas_estado",
                          "nota_vistas"):
                    if c.get(k):
                        nuevo[k] = c[k]
                nuevo["nota_genero"] = (
                    f"sustituida: la página de {c.get('fuente')} no acredita la "
                    f"licencia al lector; la de {mejor.get('fuente')} sí")
                if aplicar:
                    usadas.pop(c.get("url_imagen", ""), None)
                    usadas[mejor["url_imagen"]] = g
                    elegidos[g] = nuevo
                    guardar_evidencia(g, nuevo, por.get(g, []))
                sustituidos.append((g, c.get("especie") or "?",
                                    mejor.get("especie") or "?"))
                filas.append({"genero": g, "estado": "sustituida_por_prueba",
                              "detalle": "la página fuente no declaraba la licencia",
                              "especie": mejor.get("especie", "")})
                continue
        if ok:
            filas.append({"genero": g, "estado": "cumple", "detalle": det,
                          "especie": c.get("especie", "")})
            continue

        # buscar recambio que si cumpla, con los mismos filtros de siempre
        alt = next((x for x in por.get(g, [])
                    if x["url_imagen"] not in excl
                    and x.get("fuente") not in fuera
                    and verificadas.get(x["url_imagen"], True)
                    and usadas.get(x["url_imagen"], g) == g
                    and pertenece_al_genero(x, g, tax)[0]), None)
        if alt is not None:
            nuevo = dict(alt)
            for k in ("vistas_requeridas", "vistas_clase", "vistas_estado",
                      "nota_vistas"):
                if c.get(k):
                    nuevo[k] = c[k]
            nuevo["nota_genero"] = (
                f"sustituida: el ejemplar anterior («{c.get('especie') or '?'}») "
                f"no es una especie aceptada de {g}")
            if aplicar:
                usadas.pop(c.get("url_imagen", ""), None)
                usadas[alt["url_imagen"]] = g
                elegidos[g] = nuevo
                guardar_evidencia(g, nuevo, por.get(g, []))
            sustituidos.append((g, c.get("especie") or "?", alt.get("especie") or "?"))
            filas.append({"genero": g, "estado": "sustituida", "detalle": det,
                          "especie": alt.get("especie", "")})
        else:
            if aplicar:
                usadas.pop(c.get("url_imagen", ""), None)
                elegidos[g] = None
            retirados.append((g, c.get("especie") or "?", det))
            filas.append({"genero": g, "estado": "retirada", "detalle": det,
                          "especie": c.get("especie", "")})

    if aplicar:
        tmp = RUTA_ELEGIDOS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(elegidos, fh, indent=1, ensure_ascii=False, default=str)
        os.replace(tmp, RUTA_ELEGIDOS)

    with open(RUTA, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["genero", "estado", "especie", "detalle"])
        w.writeheader()
        w.writerows(filas)

    cuenta = collections.Counter(f["estado"] for f in filas)
    print("=" * 74)
    for k, v in cuenta.most_common():
        print(f"  {k:<12} {v}")
    if sustituidos:
        print(f"\nSustituidas ({len(sustituidos)}):")
        for g, antes, ahora in sustituidos[:30]:
            print(f"  {g:<20} {antes[:28]:<30} -> {ahora[:30]}")
    if paneles_podados:
        print(f"\nPaneles retirados ({len(paneles_podados)} figuras afectadas):")
        for g, n in paneles_podados:
            print(f"  {g:<20} quedan {n} paneles"
                  f"{'  (deja de ser figura compuesta)' if n < 2 else ''}")
    if retirados:
        print(f"\nRetiradas por no haber especie aceptada del género "
              f"({len(retirados)}):")
        for g, esp, det in retirados:
            print(f"  {g:<20} {esp[:30]:<32} {det[:44]}")
    print(f"\nDetalle: {RUTA}")
    print("=" * 74)
    # codigo de salida util para encadenar: 0 = ya no queda nada que reparar
    return 0 if not (sustituidos or retirados) else 1


if __name__ == "__main__":
    sys.exit(main())
