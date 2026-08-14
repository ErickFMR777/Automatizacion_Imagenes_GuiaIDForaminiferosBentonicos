# -*- coding: utf-8 -*-
"""PASO 1 - Resolucion taxonomica en WoRMS (World Foraminifera Database).

Para cada genero de la lista:
  1. AphiaRecordsByName (exacto, marine_only=false) -> filtra phylum Foraminifera
  2. Si el nombre es sinonimo, sigue valid_AphiaID hasta el nombre valido
  3. AphiaSynonymsByAphiaID sobre el nombre valido -> todos los sinonimos

Salida: salidas/alias_taxonomicos.csv
El campo 'alias' es la lista de nombres bajo los que hay que buscar imagenes.
Reanudable: todas las llamadas quedan cacheadas en salidas/cache/worms.
"""
import csv
import os
import sys

import forams_util as U

REST = "https://www.marinespecies.org/rest"
CAMPOS = [
    "orden", "genero_lista", "autoridad_lista", "anio_lista",
    "estado_worms", "aphia_id", "autoridad_worms",
    "nombre_valido", "autoridad_valida", "aphia_id_valido",
    "razon_no_aceptado", "clase", "orden_tax", "familia", "extinto",
    "n_alias", "alias", "url_worms",
]


def registros_por_nombre(nombre):
    """Devuelve (registros, desenlace). desenlace: cache|ok|vacio|fallo."""
    est = {}
    d, _ = U.get_json(f"{REST}/AphiaRecordsByName/{nombre}",
                      {"like": "false", "marine_only": "false"},
                      espacio="worms", genero=nombre, estado=est)
    return (d if isinstance(d, list) else []), est.get("resultado", "fallo")


def registro_por_id(aphia_id):
    d, _ = U.get_json(f"{REST}/AphiaRecordByAphiaID/{aphia_id}",
                      espacio="worms", genero=str(aphia_id))
    return d if isinstance(d, dict) else None


def sinonimos_por_id(aphia_id):
    d, _ = U.get_json(f"{REST}/AphiaSynonymsByAphiaID/{aphia_id}",
                      espacio="worms", genero=str(aphia_id))
    return d if isinstance(d, list) else []


def es_foram(reg):
    return (reg.get("phylum") == "Foraminifera"
            or reg.get("kingdom") == "Chromista" and reg.get("class") in (
                "Globothalamea", "Tubothalamea", "Monothalamea"))


def elegir(regs, nombre):
    """Prioriza: foraminifero > coincidencia exacta de nombre > estado aceptado."""
    if not regs:
        return None, "no encontrado en WoRMS"
    forams = [r for r in regs if es_foram(r)]
    aviso = ""
    if not forams:
        forams = regs
        aviso = "sin phylum Foraminifera en WoRMS (posible homonimo)"
    exactos = [r for r in forams if r.get("scientificname") == nombre] or forams
    exactos.sort(key=lambda r: (r.get("status") != "accepted",
                                r.get("status") != "unaccepted"))
    if len(exactos) > 1:
        aviso = (aviso + "; " if aviso else "") + \
                f"{len(exactos)} registros homonimos en WoRMS"
    return exactos[0], aviso


def resolver(nombre):
    regs, desenlace = registros_por_nombre(nombre)
    reg, aviso = elegir(regs, nombre)
    if reg is None:
        # 'fallo' = la API no contesto. NO es lo mismo que ausencia del taxon:
        # marcarlo como "no encontrado" seria un hueco de cobertura inventado.
        if desenlace == "fallo":
            U.log_error(nombre, "WoRMS",
                        "consulta fallida - taxonomia SIN RESOLVER (reintentar)")
            return {"estado_worms": "consulta fallida",
                    "razon_no_aceptado": "la API no respondio; requiere reintento",
                    "alias": [nombre]}
        U.log_error(nombre, "WoRMS", "sin registro para el nombre")
        return {"estado_worms": "no encontrado", "razon_no_aceptado": aviso,
                "alias": [nombre]}

    estado = reg.get("status") or ""
    valido = reg
    # seguir la cadena hasta el nombre valido (max 5 saltos, evita bucles)
    visto = {reg.get("AphiaID")}
    saltos = 0
    while (valido.get("valid_AphiaID")
           and valido.get("valid_AphiaID") != valido.get("AphiaID")
           and saltos < 5):
        vid = valido["valid_AphiaID"]
        if vid in visto:
            break
        visto.add(vid)
        siguiente = registro_por_id(vid)
        if not siguiente:
            U.log_error(nombre, "WoRMS", f"valid_AphiaID {vid} no resoluble")
            break
        valido = siguiente
        saltos += 1

    alias = {nombre}
    nombre_valido = valido.get("scientificname") or reg.get("valid_name") or nombre
    alias.add(nombre_valido)
    for s in sinonimos_por_id(valido.get("AphiaID")):
        if s.get("scientificname"):
            alias.add(s["scientificname"])
    # sinonimos declarados bajo el propio nombre de la lista, por si difiere
    if reg.get("AphiaID") != valido.get("AphiaID"):
        for s in sinonimos_por_id(reg.get("AphiaID")):
            if s.get("scientificname"):
                alias.add(s["scientificname"])

    # solo alias de rango genero (una sola palabra capitalizada)
    alias = {a for a in alias if a and a[:1].isupper() and " " not in a.strip()}

    return {
        "estado_worms": estado or "desconocido",
        "aphia_id": reg.get("AphiaID", ""),
        "autoridad_worms": reg.get("authority") or "",
        "nombre_valido": nombre_valido,
        "autoridad_valida": valido.get("authority") or "",
        "aphia_id_valido": valido.get("AphiaID", ""),
        "razon_no_aceptado": "; ".join(x for x in
                                       [reg.get("unacceptreason") or "", aviso] if x),
        "clase": valido.get("class") or "",
        "orden_tax": valido.get("order") or "",
        "familia": valido.get("family") or "",
        "extinto": {1: "si", 0: "no"}.get(valido.get("isExtinct"), ""),
        "alias": sorted(alias, key=lambda a: (a != nombre, a)),
        "url_worms": reg.get("url") or "",
    }


def main():
    U.asegurar_dirs()
    generos = U.leer_generos()
    destino = os.path.join(U.SALIDAS, "alias_taxonomicos.csv")

    filas = []
    n_sin = n_sinonimo = n_extra = 0
    fallidos = []
    for i, g in enumerate(generos, 1):
        nombre = g["genero"]
        try:
            r = resolver(nombre)
        except Exception as exc:  # ningun genero puede abortar la corrida
            U.log_error(nombre, "WoRMS", f"excepcion: {type(exc).__name__}: {exc}")
            r = {"estado_worms": "error", "razon_no_aceptado": str(exc),
                 "alias": [nombre]}
        alias = r.get("alias", [nombre])
        extra = [a for a in alias if a != nombre]
        n_extra += len(extra)
        if r["estado_worms"] == "no encontrado":
            n_sin += 1
        if r["estado_worms"] in ("consulta fallida", "error"):
            fallidos.append(nombre)
        if r.get("nombre_valido") and r["nombre_valido"] != nombre:
            n_sinonimo += 1
        fila = {
            "orden": g["orden"], "genero_lista": nombre,
            "autoridad_lista": g["autoridad"], "anio_lista": g["anio"],
            "n_alias": len(alias), "alias": " | ".join(alias),
        }
        for c in CAMPOS:
            if c not in fila:
                fila[c] = r.get(c, "")
        filas.append(fila)

        marca = ""
        if r["estado_worms"] == "no encontrado":
            marca = "  <-- SIN REGISTRO EN WoRMS"
        elif r["estado_worms"] in ("consulta fallida", "error"):
            marca = "  <-- CONSULTA FALLIDA, reejecutar"
        elif r.get("nombre_valido") != nombre:
            marca = f"  -> {r.get('nombre_valido')}"
        print(f"[{i:>3}/321] {nombre:<24} {r['estado_worms']:<14}"
              f"alias={len(alias)}{marca}", flush=True)

        if i % 25 == 0 or i == len(generos):
            _escribir(destino, filas)

    _escribir(destino, filas)
    print(f"\n--- PASO 1 ---")
    print(f"Generos procesados        : {len(filas)}")
    print(f"Sin registro en WoRMS     : {n_sin}  (ausencia confirmada por la API)")
    print(f"Nombre valido != lista    : {n_sinonimo}")
    print(f"Alias adicionales totales : {n_extra}")
    if fallidos:
        print(f"\n*** {len(fallidos)} CONSULTA(S) FALLIDA(S), taxonomia sin resolver: "
              f"{', '.join(fallidos)}")
        print("*** Volver a ejecutar este script: la cache conserva lo ya resuelto "
              "y solo se repiten estas.")
    else:
        print("Consultas fallidas        : 0")
    print(f"Escrito: {destino}")


def _escribir(destino, filas):
    tmp = destino + ".tmp"
    with open(tmp, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=CAMPOS)
        w.writeheader()
        w.writerows(filas)
    os.replace(tmp, destino)


if __name__ == "__main__":
    main()
