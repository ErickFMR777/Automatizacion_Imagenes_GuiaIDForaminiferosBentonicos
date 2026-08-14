# -*- coding: utf-8 -*-
"""PASO 5b - Archivado probatorio en Wayback Machine, resumible.

Se separa del PASO 5 porque el archivado con 6 hebras en paralelo provoco
HTTP 429 en 218 de 306 paginas. Wayback tolera mal la concurrencia: aqui va
una sola hebra, con pausa y con espera larga ante un 429.

Es reanudable: lo ya archivado se guarda en salidas/snapshots.json y no se
vuelve a pedir. Se puede ejecutar tantas veces como haga falta.

Que una pagina no llegue a archivarse NO invalida el candidato: la respuesta
cruda de la API queda en salidas/evidencia/{genero}.json con su marca de
tiempo, y esa es la constancia primaria. El snapshot es la constancia
secundaria, util cuando la pagina original desaparezca.
"""
import json
import os
import re
import sys
import time

import requests

import forams_util as U

RUTA_SNAP = os.path.join(U.SALIDAS, "snapshots.json")
PAUSA_NORMAL = 3.0
ESPERA_429 = 45.0
MAX_429_SEGUIDOS = 6

_ses = requests.Session()
_ses.headers.update({"User-Agent": U.UA})


def cargar():
    if os.path.exists(RUTA_SNAP):
        try:
            with open(RUTA_SNAP, encoding="utf-8") as fh:
                return json.load(fh)
        except (ValueError, OSError):
            pass
    return {}


def guardar(d):
    tmp = RUTA_SNAP + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, RUTA_SNAP)


def ya_archivada(url):
    """Consulta la API de disponibilidad: barata y poco limitada."""
    try:
        r = _ses.get("https://archive.org/wayback/available",
                     params={"url": url}, timeout=30)
        if r.status_code == 200:
            inst = ((r.json().get("archived_snapshots") or {}).get("closest") or {})
            if inst.get("available") and inst.get("url"):
                return inst["url"], f"instantánea previa de {inst.get('timestamp', '')}"
    except (requests.RequestException, ValueError):
        pass
    return "", ""


def pedir_guardado(url):
    """(snapshot, nota, fue_429)."""
    try:
        r = _ses.get(f"https://web.archive.org/save/{url}", timeout=90,
                     allow_redirects=True)
    except requests.RequestException as exc:
        return "", f"Wayback no respondió ({type(exc).__name__})", False
    if r.status_code == 429:
        return "", "Wayback HTTP 429 (límite de peticiones)", True
    if r.status_code in (200, 301, 302):
        m = re.search(r"https?://web\.archive\.org/web/\d+/\S+", r.url)
        if m:
            return m.group(0), "instantánea solicitada en esta verificación", False
        cl = r.headers.get("Content-Location") or ""
        if cl.startswith("/web/"):
            return ("https://web.archive.org" + cl,
                    "instantánea solicitada en esta verificación", False)
        return "", "Wayback aceptó pero no devolvió URL de instantánea", False
    return "", f"Wayback respondió HTTP {r.status_code}", False


def main():
    U.asegurar_dirs()
    ruta_eleg = os.path.join(U.SALIDAS, "elegidos.json")
    with open(ruta_eleg, encoding="utf-8") as fh:
        elegidos = json.load(fh)

    snaps = cargar()
    # rescatar las instantaneas que ya consiguio la primera corrida del PASO 5
    # antes de que el archivado se separase a este script
    sembradas = 0
    for genero, c in elegidos.items():
        if not c or not c.get("snapshot"):
            continue
        url = c.get("url_pagina") or ""
        if url and not snaps.get(url, {}).get("snapshot"):
            snaps[url] = {"snapshot": c["snapshot"],
                          "nota": c.get("snapshot_nota", ""),
                          "fecha": c.get("fecha_verificacion", U.ahora_iso()),
                          "genero": genero}
            sembradas += 1
    if sembradas:
        guardar(snaps)
        print(f"Recuperadas {sembradas} instantáneas de la corrida anterior.")

    pendientes = []
    for genero, c in elegidos.items():
        if not c:
            continue
        url = c.get("url_pagina") or ""
        if not url.startswith("http"):
            continue
        if snaps.get(url, {}).get("snapshot"):
            continue
        pendientes.append((genero, url))

    total_con = sum(1 for c in elegidos.values() if c)
    ya = sum(1 for c in elegidos.values()
             if c and snaps.get(c.get("url_pagina", ""), {}).get("snapshot"))
    print(f"Géneros con imagen : {total_con}")
    print(f"Ya archivados      : {ya}")
    print(f"Pendientes         : {len(pendientes)}")
    if not pendientes:
        print("Nada que archivar.")
        aplicar(elegidos, snaps, ruta_eleg)
        return

    # Dos fases separadas a proposito. La consulta de disponibilidad usa otro
    # endpoint y sigue en pie aunque 'Save Page Now' este caido (520/523), asi
    # que primero se recoge gratis todo lo ya archivado por otros rastreos.
    solo_consulta = "--solo-consulta" in sys.argv
    print("\nFASE 1: instantáneas ya existentes (sin pedir guardado)")
    nuevas = 0
    for i, (genero, url) in enumerate(pendientes, 1):
        snap, nota = ya_archivada(url)
        if snap:
            nuevas += 1
            snaps[url] = {"snapshot": snap, "nota": nota,
                          "fecha": U.ahora_iso(), "genero": genero}
            print(f"  [{i}/{len(pendientes)}] OK  {genero:<20} {nota[:52]}",
                  flush=True)
        if i % 25 == 0:
            guardar(snaps)
            print(f"  ...{i}/{len(pendientes)} consultados, {nuevas} hallados",
                  flush=True)
        time.sleep(0.8)
    guardar(snaps)
    print(f"FASE 1: {nuevas} instantáneas preexistentes recuperadas")

    if solo_consulta:
        aplicar(elegidos, snaps, ruta_eleg)
        return

    restantes = [(g, u) for g, u in pendientes if not snaps.get(u, {}).get("snapshot")]
    print(f"\nFASE 2: solicitar guardado de {len(restantes)} páginas")
    fallos_seguidos = 0
    for i, (genero, url) in enumerate(restantes, 1):
        snap, nota, fue_429 = pedir_guardado(url)
        if snap:
            fallos_seguidos = 0
        else:
            fallos_seguidos += 1
            # 429 = limite; 5xx = el servicio esta caido. En ambos casos
            # insistir no sirve de nada y solo alarga la corrida.
            if fallos_seguidos >= MAX_429_SEGUIDOS:
                print(f"\n{MAX_429_SEGUIDOS} fallos seguidos de 'Save Page Now' "
                      f"({nota}). Se detiene: el servicio no está atendiendo. "
                      f"Volver a ejecutar más tarde reanuda desde aquí.")
                break
            if fue_429:
                time.sleep(ESPERA_429)
        snaps[url] = {"snapshot": snap, "nota": nota,
                      "fecha": U.ahora_iso(), "genero": genero}
        if i % 10 == 0:
            guardar(snaps)
        print(f"  [{i}/{len(restantes)}] {'OK ' if snap else '-- '} "
              f"{genero:<20} {nota[:52]}", flush=True)
        time.sleep(PAUSA_NORMAL)

    guardar(snaps)
    aplicar(elegidos, snaps, ruta_eleg)


def aplicar(elegidos, snaps, ruta_eleg):
    """Vuelca los snapshots conseguidos sobre elegidos.json."""
    n = 0
    for c in elegidos.values():
        if not c:
            continue
        s = snaps.get(c.get("url_pagina", ""))
        if s and s.get("snapshot"):
            c["snapshot"] = s["snapshot"]
            c["snapshot_nota"] = s["nota"]
            n += 1
        elif s:
            c["snapshot_nota"] = s.get("nota", "")
    with open(ruta_eleg, "w", encoding="utf-8") as fh:
        json.dump(elegidos, fh, indent=1, ensure_ascii=False, default=str)
    con = sum(1 for c in elegidos.values() if c)
    print(f"\n{'=' * 70}")
    print(f"ARCHIVADOS: {n} / {con} géneros con imagen "
          f"({100 * n / max(1, con):.0f} %)")
    print("Los no archivados conservan su constancia primaria en "
          "salidas/evidencia/{género}.json")
    print("=" * 70)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nInterrumpido; snapshots.json conserva lo hecho.")
        sys.exit(1)
