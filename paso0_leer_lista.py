# -*- coding: utf-8 -*-
"""PASO 0 - Lectura y parseo de la lista de generos.

Entrada : Lista de generos_EM_Ordenada.xlsx  (solo columna A)
Salida  : salidas/generos.csv   -> orden, genero, autoridad, anio, pagina, crudo
"""
import csv
import glob
import os
import re
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
SALIDAS = os.path.join(BASE, "salidas")


def localizar_lista():
    exacto = os.path.join(BASE, "Lista de generos_EM_Ordenada.xlsx")
    if os.path.exists(exacto):
        return exacto
    cand = [p for p in glob.glob(os.path.join(BASE, "Lista*generos*.xlsx"))
            if not os.path.basename(p).startswith("~$")]
    if not cand:
        sys.exit("No se encontro el archivo de lista en el directorio del proyecto.")
    return cand[0]


# Genero (Autoridad, anio). pagina
RE_FILA = re.compile(
    r"^\s*([A-Z][a-zA-Z]+)\s*\(\s*(.*?)\s*\)\s*\.?\s*(\d+)?\s*$"
)
RE_ANIO = re.compile(r"(1[6-9]\d{2}|20\d{2})")


def parsear(crudo):
    """Devuelve (genero, autoridad, anio, pagina) o None si no encaja."""
    texto = str(crudo).strip()
    m = RE_FILA.match(texto)
    if m:
        genero, autoridad, pagina = m.group(1), m.group(2), m.group(3) or ""
    else:
        # tolerancia: al menos extraer el genero antes del parentesis
        m2 = re.match(r"^\s*([A-Z][a-zA-Z]+)\s*\(", texto)
        if not m2:
            return None
        genero = m2.group(1)
        resto = texto[m2.end(1):]
        autoridad = resto.strip(" ().")
        pagina = ""
    anios = RE_ANIO.findall(autoridad)
    anio = anios[-1] if anios else ""
    return genero, autoridad, anio, pagina


def main():
    from openpyxl import load_workbook

    ruta = localizar_lista()
    print(f"Archivo: {os.path.basename(ruta)}")
    wb = load_workbook(ruta, read_only=True, data_only=True)
    ws = wb.active
    print(f"Hoja activa: {ws.title!r}")

    registros = []
    sin_parsear = []
    vistos = {}

    for i, fila in enumerate(ws.iter_rows(values_only=True)):
        if i == 0:
            print(f"Encabezados: {fila}")
            continue
        if not fila or not fila[0] or not str(fila[0]).strip():
            continue
        crudo = str(fila[0]).strip()
        res = parsear(crudo)
        if res is None:
            sin_parsear.append((i + 1, crudo))
            continue
        genero, autoridad, anio, pagina = res
        if genero in vistos:
            print(f"  [dup] fila {i+1}: {genero} (ya en fila {vistos[genero]})")
        else:
            vistos[genero] = i + 1
        registros.append({
            "orden": len(registros) + 1,
            "genero": genero,
            "autoridad": autoridad,
            "anio": anio,
            "pagina": pagina,
            "crudo": crudo,
            # columnas B y C de la lista original: escala del especimen y su
            # fuente bibliografica. Se arrastran tal cual al entregable.
            "escala": str(fila[1]).strip() if len(fila) > 1 and fila[1] else "",
            "fuente_escala": str(fila[2]).strip() if len(fila) > 2 and fila[2] else "",
        })
    wb.close()

    print(f"\nFilas parseadas : {len(registros)}")
    print(f"Generos unicos  : {len(vistos)}")
    if sin_parsear:
        print(f"NO PARSEADAS ({len(sin_parsear)}):")
        for nfila, txt in sin_parsear:
            print(f"  fila {nfila}: {txt!r}")

    os.makedirs(SALIDAS, exist_ok=True)
    destino = os.path.join(SALIDAS, "generos.csv")
    with open(destino, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["orden", "genero", "autoridad",
                                           "anio", "pagina", "crudo",
                                           "escala", "fuente_escala"])
        w.writeheader()
        w.writerows(registros)
    print(f"\nEscrito: {destino}")

    print("\nPrimeros 5:")
    for r in registros[:5]:
        print(f"  {r['orden']:>3}. {r['genero']:<22} | {r['autoridad']:<32} | "
              f"anio={r['anio']} pag={r['pagina']}")
    print("Ultimos 5:")
    for r in registros[-5:]:
        print(f"  {r['orden']:>3}. {r['genero']:<22} | {r['autoridad']:<32} | "
              f"anio={r['anio']} pag={r['pagina']}")

    # decadas, para el informe de cobertura posterior
    from collections import Counter
    dec = Counter((r["anio"][:3] + "0s") if r["anio"] else "sin anio"
                  for r in registros)
    print("\nDistribucion por decada:")
    for k in sorted(dec):
        print(f"  {k}: {dec[k]}")

    if len(registros) != 321:
        print(f"\n*** AVISO: se esperaban 321 generos, se leyeron {len(registros)} ***")
    return registros


if __name__ == "__main__":
    main()
