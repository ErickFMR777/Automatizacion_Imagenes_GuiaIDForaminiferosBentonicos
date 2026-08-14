# -*- coding: utf-8 -*-
"""PASO 6 - Rescate con fuentes historicas. SOLO generos vacios tras el PASO 5.

Nivel 3, ultimo recurso. Dos vias:

A) Wikimedia Commons con consultas mas amplias (el genero solo, con 'plate',
   con el autor de la descripcion original).

B) archive.org: corpus acotado de obras anteriores a 1930 sobre foraminiferos.
   Se descarga UNA VEZ el OCR estructurado (_djvu.xml) de cada volumen y se
   busca en local, en vez de ir lamina por lamina. De ahi salen: la pagina del
   escaneo donde el genero esta figurado, la lamina citada, y la URL directa a
   la imagen de esa pagina.

Nota sobre 19thcenturyscience.org: tiene el Challenger Report completo y WoRMS
enlaza a ella, pero reclama copyright propio sobre la edicion electronica. Aqui
solo se usaria como indice; el archivo se toma de archive.org, que declara
possible-copyright-status = NOT_IN_COPYRIGHT.
"""
import json
import os
import re

import requests

import forams_util as U
import fuentes
import licencias
from paso4_cosecha import clave_orden
from paso5_consolidar import archivar, url_viva

DIR_OCR = os.path.join(U.CACHE, "archive_ocr")
_ses = requests.Session()
_ses.headers.update({"User-Agent": U.UA})

# Corpus de obras anteriores a 1930 sobre foraminiferos, con laminas.
# Todas verificadas en archive.org; el estado de copyright se comprueba en
# ejecucion, no se da por supuesto.
CORPUS = [
    "recentforaminife00flin",    # Flint 1899, Recent Foraminifera, USNM (federal)
    "foraminiferaintr00chap",    # Chapman 1902, The Foraminifera
    "foraminiferathei00cush",    # Cushman 1928, Foraminifera: their classification
    "synopsisofarctic00go",      # Goes 1894, Arctic and Scandinavian Foraminifera
    "foraminifera06herouoft",    # Heron-Allen & Earland 1922
    "introductiontost00carp",    # Carpenter 1862, Introduction to the study
]

RE_LAMINA = re.compile(r"\b(?:pl|plate|taf)\.?\s*([ivxlcdm]{1,7}|\d{1,3})\b", re.I)


# ------------------------------------------------------- archive.org: OCR
def metadatos_item(ident):
    d, _ = U.get_json(f"https://archive.org/metadata/{ident}",
                      espacio="archive", genero=ident)
    return d or {}


def es_dominio_publico(md):
    """(ok, etiqueta). No se asume: se lee lo que declara el repositorio."""
    m = md.get("metadata") or {}
    estado = str(m.get("possible-copyright-status") or "")
    url_lic = str(m.get("licenseurl") or "")
    if url_lic:
        lic = licencias.clasificar(url_lic)
        if lic["estado"] == "libre":
            return True, lic["id"]
    if estado.upper() == "NOT_IN_COPYRIGHT":
        return True, "Dominio publico"
    anio = str(m.get("year") or m.get("date") or "")[:4]
    if anio.isdigit() and int(anio) < 1930:
        return True, "Dominio publico"
    return False, estado or "sin declaracion de copyright"


def descargar_ocr(ident):
    """Baja el OCR estructurado UNA vez y lo guarda. Devuelve lista de paginas
    (indice de hoja -> texto)."""
    os.makedirs(DIR_OCR, exist_ok=True)
    ruta = os.path.join(DIR_OCR, f"{ident}.json")
    if os.path.exists(ruta):
        try:
            with open(ruta, encoding="utf-8") as fh:
                return json.load(fh)
        except (ValueError, OSError):
            pass
    url = f"https://archive.org/download/{ident}/{ident}_djvu.xml"
    try:
        r = _ses.get(url, timeout=300)
        if r.status_code != 200 or not r.content:
            U.log_error(ident, "archive", f"_djvu.xml HTTP {r.status_code}")
            return []
        xml = r.text
    except requests.RequestException as exc:
        U.log_error(ident, "archive", f"_djvu.xml {type(exc).__name__}")
        return []

    paginas = []
    for bloque in re.split(r"<OBJECT\b", xml)[1:]:
        palabras = re.findall(r"<WORD[^>]*>([^<]*)</WORD>", bloque)
        paginas.append(" ".join(palabras))
    if not paginas:                       # formato alternativo
        paginas = [re.sub(r"<[^>]+>", " ", b)
                   for b in re.split(r"<OBJECT\b", xml)[1:]]
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(paginas, fh, ensure_ascii=False)
    return paginas


def hoja_de_lamina(paginas, lamina):
    """Busca la hoja que ES la lamina indicada: pagina casi sin texto cuyo
    contenido es la leyenda 'PLATE XXIV'."""
    if not lamina:
        return None
    patron = re.compile(rf"\b(?:pl|plate|taf)\.?\s*{re.escape(lamina)}\b", re.I)
    mejor = None
    for i, texto in enumerate(paginas):
        if len(texto) > 900:              # pagina de texto corrido, no lamina
            continue
        if patron.search(texto):
            mejor = i if mejor is None else mejor
    return mejor


def buscar_en_corpus(genero, corpus_cargado):
    """Devuelve candidatos nivel 3 desde archive.org."""
    salida = []
    for ident, paginas, etiqueta_lic, md in corpus_cargado:
        m = md.get("metadata") or {}
        patron = re.compile(rf"\b{re.escape(genero)}\b")
        for i, texto in enumerate(paginas):
            if not patron.search(texto):
                continue
            mencion = RE_LAMINA.search(texto)
            lamina = mencion.group(1) if mencion else ""
            hoja = hoja_de_lamina(paginas, lamina) if lamina else None
            hoja_final = hoja if hoja is not None else i
            es_lamina = hoja is not None
            cand = fuentes.nuevo_candidato(
                genero=genero, nombre_buscado=genero,
                especie=fuentes._especie(texto[:400], genero) or genero,
                fuente="Internet Archive (BHL)",
                institucion=m.get("contributor") or m.get("sponsor") or
                "Internet Archive",
                url_imagen=f"https://archive.org/download/{ident}/page/n{hoja_final}.jpg",
                url_pagina=f"https://archive.org/details/{ident}",
                titulo=f"{m.get('title') or ident}"
                       f"{' — lámina ' + lamina.upper() if lamina else ''}",
                autor=m.get("creator") or "",
                descripcion=(f"Obra anterior a 1930. Hoja n{hoja_final} del escaneo"
                             + (f"; lámina {lamina.upper()} localizada por el OCR"
                                if es_lamina else
                                "; página donde el género aparece figurado")),
                lic_texto=etiqueta_lic,
                anio_obra=str(m.get("year") or m.get("date") or "")[:4])
            cand["_crudo"] = {"item": ident, "hoja": hoja_final,
                              "lamina": lamina, "es_pagina_de_lamina": es_lamina,
                              "copyright_status": m.get("possible-copyright-status"),
                              "contexto_ocr": re.sub(r"\s+", " ", texto[:600])}
            c = fuentes.evaluar(cand, textos_licencia=[etiqueta_lic],
                                texto_nivel_extra="lithograph plate historical")
            # el rescate historico es nivel 3 por definicion
            c["nivel"], c["tipo_imagen"] = 3, "ilustración histórica"
            c["prefiere_lamina"] = es_lamina
            salida.append(c)
            break                          # una entrada por obra basta
    return salida


# ---------------------------------------------------------------- Commons
def commons_amplio(genero, autoridad=""):
    apellido = re.sub(r"[^A-Za-z ].*$", "", str(autoridad)).strip().split(" ")[0]
    consultas = [f'"{genero}"', f"{genero} plate", f"{genero} foraminifera plate"]
    if apellido and len(apellido) > 3:
        consultas.append(f"{genero} {apellido}")
    vistos, salida = set(), []
    for q in consultas:
        try:
            for c in fuentes.commons(genero, genero, consulta=q):
                if c["url_imagen"] in vistos:
                    continue
                vistos.add(c["url_imagen"])
                salida.append(c)
        except Exception as exc:
            U.log_error(genero, "commons_amplio", f"{type(exc).__name__}: {exc}")
    return salida


# ------------------------------------------------------------------- main
def main():
    U.asegurar_dirs()
    ruta_eleg = os.path.join(U.SALIDAS, "elegidos.json")
    with open(ruta_eleg, encoding="utf-8") as fh:
        elegidos = json.load(fh)
    generos_meta = {g["genero"]: g for g in U.leer_generos()}
    vacios = [g for g in generos_meta if not elegidos.get(g)]

    print(f"Generos vacios tras el PASO 5: {len(vacios)}")
    if not vacios:
        print("Nada que rescatar.")
        return
    print(", ".join(vacios))

    # --- corpus historico: se carga una sola vez
    print(f"\nCargando corpus de archive.org ({len(CORPUS)} obras)...")
    corpus = []
    for ident in CORPUS:
        md = metadatos_item(ident)
        ok, etiqueta = es_dominio_publico(md)
        if not ok:
            print(f"  [omitida] {ident}: {etiqueta}")
            U.log_error(ident, "archive", f"no verificable como PD: {etiqueta}")
            continue
        paginas = descargar_ocr(ident)
        print(f"  [{ident}] {len(paginas)} páginas OCR | {etiqueta} | "
              f"{str((md.get('metadata') or {}).get('title'))[:52]}")
        if paginas:
            corpus.append((ident, paginas, etiqueta, md))

    rescatados, filas_todas = {}, []
    for i, g in enumerate(vacios, 1):
        cands = []
        try:
            cands.extend(commons_amplio(g, generos_meta[g].get("autoridad", "")))
        except Exception as exc:
            U.log_error(g, "paso6_commons", f"{type(exc).__name__}: {exc}")
        try:
            cands.extend(buscar_en_corpus(g, corpus))
        except Exception as exc:
            U.log_error(g, "paso6_archive", f"{type(exc).__name__}: {exc}")

        aceptadas = [c for c in cands if c.get("estado_final") == "aceptada"]
        # dentro del rescate se prefiere la pagina que ES la lamina
        aceptadas.sort(key=lambda c: (not c.get("prefiere_lamina", False),
                                      clave_orden(c)))
        filas_todas.extend(cands)
        elegido = None
        for c in aceptadas[:5]:
            ok, detalle = url_viva(c["url_imagen"])
            if ok:
                elegido = c
                break
            U.log_error(g, c["fuente"], f"URL no accesible ({detalle})")
        if elegido:
            snap, nota = archivar(elegido["url_pagina"])
            elegido["snapshot"], elegido["snapshot_nota"] = snap, nota
            elegido["obs_extra"] = ["Ilustración histórica – último recurso, "
                                    "no se halló foto/MEB libre"]
            rescatados[g] = elegido
        print(f"  [{i}/{len(vacios)}] {g:<22} candidatos={len(cands):<3} "
              f"{'RESCATADO: ' + elegido['fuente'] if elegido else 'sin resultado'}",
              flush=True)

    # fusionar en elegidos.json
    for g, c in rescatados.items():
        elegidos[g] = c
    with open(ruta_eleg, "w", encoding="utf-8") as fh:
        json.dump(elegidos, fh, indent=1, ensure_ascii=False, default=str)

    # FUSIONAR, no sobrescribir: cada ejecucion trabaja solo sobre los generos
    # vacios de ese momento. Truncar el fichero borraria los rescates de
    # corridas anteriores, que es como se perdio Verrucina.
    ruta_c = os.path.join(U.SALIDAS, "candidatos", "rescate_historico.jsonl")
    previos = []
    if os.path.exists(ruta_c):
        with open(ruta_c, encoding="utf-8") as fh:
            for linea in fh:
                try:
                    previos.append(json.loads(linea))
                except ValueError:
                    continue
    fusionadas, vistos = [], set()
    for c in previos + filas_todas:
        clave = (c.get("genero"), c.get("url_imagen"), c.get("fuente"))
        if clave in vistos:
            continue
        vistos.add(clave)
        fusionadas.append(c)
    tmp = ruta_c + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        for c in fusionadas:
            fh.write(json.dumps(c, ensure_ascii=False, default=str) + "\n")
    os.replace(tmp, ruta_c)
    print(f"  rescate_historico.jsonl: {len(fusionadas)} candidatas "
          f"({len(previos)} previas conservadas)")

    print(f"\n{'=' * 78}")
    print(f"RESCATADOS: {len(rescatados)} de {len(vacios)}")
    print(f"SIGUEN VACIOS: {len(vacios) - len(rescatados)}")
    print("=" * 78)
    for g in vacios:
        if g not in rescatados:
            print(f"  {g} ({generos_meta[g]['autoridad']})")


if __name__ == "__main__":
    main()
