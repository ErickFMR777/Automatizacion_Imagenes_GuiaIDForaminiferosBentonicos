# -*- coding: utf-8 -*-
"""PASO 4 - Cosecha completa de los 321 generos, niveles 1 y 2.

Dos pasadas:
  1. Todas las fuentes con el nombre de la lista.
  2. Solo para los generos que quedaron vacios: se repite con los alias de
     WoRMS (nombre valido y sinonimos). El MEB moderno se publica bajo el
     nombre valido, asi que sin esto se pierden imagenes que si existen.

Reanudable: cada fuente escribe su propio JSONL y al arrancar salta lo hecho.
Un fallo de una fuente no aborta el genero; se anota y se sigue.
Una hebra por fuente: mantiene 1 peticion concurrente por host y reduce el
tiempo total al de la fuente mas lenta.
"""
import csv
import json
import os
import sys
import threading
import time
import traceback

import forams_util as U
import fuentes

DIR_CAND = os.path.join(U.SALIDAS, "candidatos")
MAX_POR_FUENTE = 12          # mejores candidatos conservados por genero y fuente
MAX_ALIAS = 4                # alias extra probados en la pasada de rescate

# Sin SI_API_KEY la API del Smithsonian responde con DEMO_KEY a ~5 min por
# peticion (estrangulamiento por cuota): 321 generos serian mas de un dia y
# bloquearia al resto. Se saca del camino critico y se deja como pasada final
# acotada sobre los generos que sigan vacios. iDigBio espeja el mismo material
# NMNH bajo CC0, asi que la perdida de cobertura es pequeña.
# Con clave propia de api.data.gov el Smithsonian entra en las pasadas
# generales. Sin ella se omite: DEMO_KEY resulto inservible (6 respuestas en
# 40 minutos antes de dejar de contestar).
HAY_CLAVE_SI = bool(U.clave_smithsonian())
MAX_SI_SIN_CLAVE = int(os.environ.get("SI_TOPE_SIN_CLAVE", "0"))


def fuentes_principales():
    return {k: v for k, v in fuentes.ADAPTADORES.items()
            if k != "smithsonian" or HAY_CLAVE_SI}

_impresion = threading.Lock()


def clave_orden(c):
    """Mejor primero. Nivel de imagen manda; dentro de el, la licencia.

    El encargo pide en el PASO 5 'nivel de licencia primero' y en el OBJETIVO
    'nunca nivel 2 si existe nivel 1 libre'. Se resuelve como orden lexicografico:
    la jerarquia de imagen es la restriccion dura (es calidad cientifica que no
    se puede arreglar despues) y la licencia ordena DENTRO de cada nivel (todas
    las aceptadas ya son legalmente utilizables).
    """
    try:
        pixeles = int(c.get("ancho") or 0) * int(c.get("alto") or 0)
    except (TypeError, ValueError):
        pixeles = 0
    orden_estado = {"aceptada": 0, "dudosa": 1, "nc": 2, "rechazada": 3}
    return (orden_estado.get(c.get("estado_final"), 9),
            c.get("nivel", 9),
            c.get("lic_nivel", 99),
            -pixeles)


def podar(cands):
    """Conserva lo util: los mejores aceptados y una muestra de cada descarte."""
    cands = sorted(cands, key=clave_orden)
    guardados, cupos = [], {"aceptada": MAX_POR_FUENTE, "dudosa": 6,
                            "nc": 6, "rechazada": 3}
    for c in cands:
        e = c.get("estado_final")
        if cupos.get(e, 0) > 0:
            cupos[e] -= 1
            if e == "rechazada":
                c.pop("_crudo", None)     # no vale la pena guardar su crudo
            guardados.append(c)
    return guardados


def ya_hechos(ruta):
    hechos = set()
    if not os.path.exists(ruta):
        return hechos
    with open(ruta, "r", encoding="utf-8") as fh:
        for linea in fh:
            try:
                d = json.loads(linea)
            except ValueError:
                continue
            hechos.add((d.get("genero"), d.get("nombre_buscado")))
    return hechos


def trabajar_fuente(nombre_fuente, funcion, tareas, etiqueta):
    """tareas = lista de (genero, nombre_a_buscar)."""
    os.makedirs(DIR_CAND, exist_ok=True)
    ruta = os.path.join(DIR_CAND, f"{nombre_fuente}.jsonl")
    hechos = ya_hechos(ruta)
    pendientes = [t for t in tareas if t not in hechos]
    with _impresion:
        print(f"  [{nombre_fuente}] {etiqueta}: {len(pendientes)} pendientes "
              f"de {len(tareas)} ({len(tareas) - len(pendientes)} en cache)",
              flush=True)

    hecho = fallidos = 0
    for genero, nombre in pendientes:
        U.reiniciar_fallos()
        try:
            cands = funcion(genero, nombre)
        except Exception as exc:
            U.log_error(genero, nombre_fuente,
                        f"{nombre} -> {type(exc).__name__}: {exc}")
            with _impresion:
                print(f"  [{nombre_fuente}] ERROR {genero}/{nombre}: "
                      f"{type(exc).__name__}: {exc}", flush=True)
            cands = []
        cands = podar(cands)

        # Sin candidatos Y con peticiones fallidas: la consulta no llego a
        # hacerse. NO se deja marca, para que una reejecucion la reintente.
        # Marcarla como 'sin_resultados' inventaria un hueco de cobertura.
        if not cands and U.hubo_fallos():
            fallidos += 1
            continue

        with open(ruta, "a", encoding="utf-8") as fh:
            if not cands:
                fh.write(json.dumps({"genero": genero, "nombre_buscado": nombre,
                                     "fuente": nombre_fuente,
                                     "estado_final": "sin_resultados"},
                                    ensure_ascii=False) + "\n")
            for c in cands:
                fh.write(json.dumps(c, ensure_ascii=False, default=str) + "\n")
        hecho += 1
        if hecho % 25 == 0:
            with _impresion:
                print(f"  [{nombre_fuente}] {hecho}/{len(pendientes)}", flush=True)
    with _impresion:
        aviso = (f" | {fallidos} SIN RESOLVER por fallo de consulta, "
                 f"reejecutar para reintentar" if fallidos else "")
        print(f"  [{nombre_fuente}] {etiqueta} COMPLETADA ({hecho}){aviso}",
              flush=True)
    return fallidos


def lanzar(tareas_por_fuente, etiqueta, adaptadores=None):
    hilos = []
    for nombre_fuente, funcion in (adaptadores or fuentes.ADAPTADORES).items():
        tareas = tareas_por_fuente.get(nombre_fuente)
        if not tareas:
            continue
        h = threading.Thread(target=trabajar_fuente, daemon=False,
                             args=(nombre_fuente, funcion, tareas, etiqueta))
        h.start()
        hilos.append(h)
        time.sleep(0.3)
    for h in hilos:
        h.join()


def cargar_candidatos():
    """Lee todos los JSONL cosechados."""
    fila = []
    if not os.path.isdir(DIR_CAND):
        return fila
    for f in sorted(os.listdir(DIR_CAND)):
        if not f.endswith(".jsonl"):
            continue
        with open(os.path.join(DIR_CAND, f), "r", encoding="utf-8") as fh:
            for linea in fh:
                try:
                    fila.append(json.loads(linea))
                except ValueError:
                    continue
    return fila


def leer_alias():
    ruta = os.path.join(U.SALIDAS, "alias_taxonomicos.csv")
    with open(ruta, "r", encoding="utf-8-sig", newline="") as fh:
        return {r["genero_lista"]: r for r in csv.DictReader(fh)}


def reparar_marcas_falsas():
    """Borra marcas 'sin_resultados' de pares genero/fuente que aparecen en
    errores.log: se escribieron antes de distinguir fallo de ausencia real.
    Al quitarlas, la siguiente pasada vuelve a consultarlos."""
    if not os.path.exists(U.ERRORES):
        return 0
    sospechosos = set()
    with open(U.ERRORES, encoding="utf-8") as fh:
        for linea in fh:
            partes = linea.rstrip("\n").split("\t")
            if len(partes) >= 3 and partes[2] in fuentes.ADAPTADORES:
                sospechosos.add((partes[1], partes[2]))
    if not sospechosos:
        return 0
    quitadas = 0
    for nombre_fuente in fuentes.ADAPTADORES:
        ruta = os.path.join(DIR_CAND, f"{nombre_fuente}.jsonl")
        if not os.path.exists(ruta):
            continue
        conservadas, cambio = [], False
        with open(ruta, encoding="utf-8") as fh:
            for linea in fh:
                try:
                    d = json.loads(linea)
                except ValueError:
                    continue
                if (d.get("estado_final") == "sin_resultados"
                        and (d.get("genero"), nombre_fuente) in sospechosos):
                    cambio = True
                    quitadas += 1
                    continue
                conservadas.append(linea)
        if cambio:
            tmp = ruta + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.writelines(conservadas)
            os.replace(tmp, ruta)
    if quitadas:
        print(f"Reparadas {quitadas} marca(s) 'sin_resultados' escritas tras un "
              f"fallo de consulta; se reintentaran.")
    return quitadas


def main():
    U.asegurar_dirs()
    generos = [g["genero"] for g in U.leer_generos()]
    alias = leer_alias()
    reparar_marcas_falsas()
    inicio = time.time()

    principales = fuentes_principales()
    print("=" * 78)
    print("PASADA 1 - nombre de la lista")
    print(f"fuentes: {', '.join(principales)}")
    if not HAY_CLAVE_SI:
        print("Smithsonian queda fuera de las pasadas generales: sin SI_API_KEY "
              "la cuota de DEMO_KEY lo hace inviable. Se usara al final, "
              "acotado, solo sobre generos vacios.")
    print("=" * 78)
    lanzar({f: [(g, g) for g in generos] for f in principales}, "pasada 1",
           principales)

    # --- que generos siguen sin ninguna candidata aceptada
    cands = cargar_candidatos()
    con_aceptada = {c["genero"] for c in cands if c.get("estado_final") == "aceptada"}
    vacios = [g for g in generos if g not in con_aceptada]
    print(f"\nTras la pasada 1: {len(con_aceptada)} generos con candidata "
          f"aceptada, {len(vacios)} vacios")

    if vacios:
        print("\n" + "=" * 78)
        print(f"PASADA 2 - alias de WoRMS para los {len(vacios)} generos vacios")
        print("=" * 78)
        tareas = []
        for g in vacios:
            fila = alias.get(g, {})
            otros = [a.strip() for a in (fila.get("alias") or "").split("|")]
            otros = [a for a in otros if a and a != g][:MAX_ALIAS]
            for a in otros:
                tareas.append((g, a))
        print(f"  {len(tareas)} pares genero/alias a consultar")
        if tareas:
            lanzar({f: tareas for f in principales}, "pasada 2", principales)

    # --- Smithsonian acotado, solo si sigue habiendo vacios y no hay clave
    if not HAY_CLAVE_SI and MAX_SI_SIN_CLAVE > 0:
        cands = cargar_candidatos()
        con_aceptada = {c["genero"] for c in cands
                        if c.get("estado_final") == "aceptada"}
        aun_vacios = [g for g in generos if g not in con_aceptada]
        if aun_vacios:
            objetivo = aun_vacios[:MAX_SI_SIN_CLAVE]
            print("\n" + "=" * 78)
            print(f"SMITHSONIAN acotado - {len(objetivo)} de {len(aun_vacios)} "
                  f"generos vacios (tope sin clave: {MAX_SI_SIN_CLAVE})")
            print("=" * 78)
            trabajar_fuente("smithsonian", fuentes.smithsonian,
                            [(g, g) for g in objetivo], "vacios")

    # --- PANGAEA: pistas de datasets con licencia verificada
    print("\n" + "=" * 78)
    print("PANGAEA - pistas de datasets con imagen y licencia libre")
    print("=" * 78)
    pistas = []
    cands = cargar_candidatos()
    con_aceptada = {c["genero"] for c in cands if c.get("estado_final") == "aceptada"}
    objetivo = [g for g in generos if g not in con_aceptada]
    print(f"  se consulta solo para los {len(objetivo)} generos aun vacios")
    for i, g in enumerate(objetivo, 1):
        try:
            pistas.extend(fuentes.pangaea(g, g))
        except Exception as exc:
            U.log_error(g, "pangaea", f"{type(exc).__name__}: {exc}")
        if i % 20 == 0:
            print(f"  pangaea {i}/{len(objetivo)}", flush=True)
    if pistas:
        ruta = os.path.join(U.SALIDAS, "pangaea_pistas.csv")
        with open(ruta, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=list(pistas[0].keys()))
            w.writeheader()
            w.writerows(pistas)
        print(f"  {len(pistas)} pistas -> {ruta}")
    else:
        print("  PANGAEA no aporto datasets de imagen con licencia libre "
              "para los generos vacios (es un repositorio tabular).")

    cands = cargar_candidatos()
    con_aceptada = {c["genero"] for c in cands if c.get("estado_final") == "aceptada"}
    print("\n" + "=" * 78)
    print(f"COSECHA TERMINADA en {(time.time() - inicio) / 60:.1f} min")
    print(f"  registros cosechados : {len(cands)}")
    print(f"  generos con aceptada : {len(con_aceptada)} / {len(generos)}")
    print(f"  generos vacios       : {len(generos) - len(con_aceptada)}")
    print("=" * 78)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrumpido. La cache y los JSONL conservan lo hecho; "
              "volver a ejecutar reanuda.")
        sys.exit(1)
    except Exception:
        traceback.print_exc()
        sys.exit(1)
