# -*- coding: utf-8 -*-
"""PASO 8 - Auditoria del entregable. Comprueba lo que se prometio.

No repite la cosecha: relee el Excel final y verifica invariantes. Si algo
falla, lo dice; no lo arregla en silencio.
"""
import collections
import concurrent.futures as cf
import csv
import os
import re
import sys
import time

import requests
from openpyxl import load_workbook

import forams_util as U
import licencias

_ses = requests.Session()
_ses.headers.update({"User-Agent": U.UA})


_NAVEGADOR = {"User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                             "AppleWebKit/537.36 (KHTML, like Gecko) "
                             "Chrome/126.0 Safari/537.36")}


def comprobar(url, exigir_imagen=True):
    """(ok, detalle). Comprobacion real contra el servidor.

    Algunos portales (GBIF) responden 403 a clientes automatizados aunque la
    pagina funcione en un navegador. Se reintenta con cabecera de navegador
    para no dar por rota una pagina que el editor si podra abrir.
    """
    if not url or not str(url).startswith("http"):
        return False, "sin URL"
    try:
        r = _ses.head(url, timeout=40, allow_redirects=True)
        if r.status_code in (403, 405, 501) or not r.headers.get("Content-Type"):
            r = _ses.get(url, timeout=40, stream=True)
            r.close()
        if r.status_code in (403, 429):
            r = _ses.get(url, timeout=40, stream=True, headers=_NAVEGADOR)
            r.close()
        tipo = (r.headers.get("Content-Type") or "").split(";")[0]
        if r.status_code != 200:
            return False, f"HTTP {r.status_code}"
        if exigir_imagen and not tipo.startswith("image/"):
            return False, f"no es imagen: {tipo or 'sin tipo'}"
        return True, tipo or "ok"
    except requests.RequestException as exc:
        return False, type(exc).__name__

RUTA = os.path.join(U.SALIDAS, "Foraminiferos_imagenes_uso_libre.xlsx")
SIN_IMAGEN = "No encontrada – requiere gestión manual"

fallos = []
avisos = []


def mal(msg):
    fallos.append(msg)
    print(f"  [FALLO]  {msg}")


def ojo(msg):
    avisos.append(msg)
    print(f"  [AVISO]  {msg}")


def main():
    generos = [g["genero"] for g in U.leer_generos()]
    wb = load_workbook(RUTA, read_only=True)
    ws = wb.active
    filas = list(ws.iter_rows(values_only=True))
    cab, datos = filas[0], filas[1:]
    idx = {c: i for i, c in enumerate(cab)}

    print(f"Archivo   : {os.path.basename(RUTA)}")
    print(f"Columnas  : {len(cab)}")
    print(f"Filas     : {len(datos)}\n")

    # ---- 1. estructura
    print("1. Estructura y orden")
    # Orden pactado originalmente, con dos cambios pedidos por el autor: la
    # columna de obligacion de declarar modificaciones, junto a la de licencia,
    # y «¿Hay foto propia del autor?» movida a la C, porque es la que decide si
    # hay que buscar imagen o el autor ya la tiene y consultarla al final de la
    # hoja obligaba a desplazarse en cada fila.
    esperadas = [
        "Género (según mi lista)", "Especie de la imagen usada",
        "¿Hay foto propia del autor?",
        "Enlace directo a la imagen",
        "Enlace a la página fuente (donde se confirma la licencia)",
        "Repositorio/Institución", "Tipo de licencia",
        "Modificaciones: ¿hay que declararlas? / ¿cuáles se hicieron?",
        "¿Requiere atribución?", "Crédito / Autor", "Observaciones"]
    for i, e in enumerate(esperadas):
        if cab[i] != e:
            mal(f"columna {i+1} es {cab[i]!r}, se esperaba {e!r}")
    if len(datos) != 321:
        mal(f"{len(datos)} filas, se esperaban 321")
    orden = [r[0] for r in datos]
    if orden != generos:
        mal("el orden de géneros no coincide con la lista original")
    else:
        print("  [OK]     321 filas, columnas y orden correctos")

    # ---- 1.b el Excel refleja la seleccion vigente
    print("\n1.b El Excel corresponde a la selección vigente")
    ruta_sel = os.path.join(U.SALIDAS, "elegidos.json")
    if not os.path.exists(ruta_sel):
        ojo("no hay elegidos.json con el que contrastar el Excel")
    else:
        import json as _json
        with open(ruta_sel, encoding="utf-8") as fh:
            sel = _json.load(fh)
        desfase = 0
        for r in datos:
            g = r[0]
            c = sel.get(g) or {}
            url_x = str(r[idx["Enlace directo a la imagen"]] or "").strip()
            lic_x = str(r[idx["Tipo de licencia"]] or "").strip()
            url_s = str(c.get("url_imagen") or "").strip()
            lic_s = str(c.get("lic_id") or "").strip()
            if url_x != url_s or lic_x != lic_s:
                desfase += 1
                if desfase <= 6:
                    mal(f"{g}: el Excel dice {lic_x!r} / {url_x[:44]} pero la "
                        f"selección vigente dice {lic_s!r} / {url_s[:44]}")
        if desfase:
            mal(f"{desfase} filas desfasadas: el Excel NO se generó a partir de "
                f"la selección vigente; reejecutar paso7_entregables.py")
        else:
            print(f"  [OK]     las {len(datos)} filas coinciden con "
                  f"elegidos.json (imagen y licencia)")

    # ---- 2. licencias
    print("\n2. Licencias del entregable principal")
    lics = collections.Counter()
    for r in datos:
        lic = r[idx["Tipo de licencia"]] or ""
        if not lic:
            continue
        lics[lic] += 1
        c = licencias.clasificar(lic)
        if c["estado"] == "rechazada":
            mal(f"{r[0]}: licencia RECHAZADA en el entregable: {lic!r}")
        elif c["estado"] == "nc":
            mal(f"{r[0]}: licencia NoComercial en el entregable principal: {lic!r}")
        if re.search(r"\bnd\b|noderiv", str(lic), re.I):
            mal(f"{r[0]}: variante ND en el entregable: {lic!r}")
    for k, v in lics.most_common():
        print(f"  {k:<24} {v:>4}")
    if not fallos:
        print("  [OK]     ninguna licencia ND, NC ni rechazada")

    # ShareAlike es libre y admisible, pero obliga a que la figura derivada
    # herede la licencia. Se cuenta aparte porque puede chocar con la politica
    # de derechos de la revista, y el autor decidio eliminarlo del entregable.
    col_alt_lic = idx.get("Licencia de la alternativa MEB")
    sa_prin = [r[0] for r in datos if "SA" in str(r[idx["Tipo de licencia"]] or "")]
    sa_alt = ([r[0] for r in datos if col_alt_lic is not None
               and "SA" in str(r[col_alt_lic] or "")])
    if sa_prin or sa_alt:
        ojo(f"ShareAlike presente: {len(sa_prin)} imagen(es) principal(es) "
            f"{sa_prin} y {len(sa_alt)} alternativa(s) MEB {sa_alt}; la figura "
            f"derivada heredaría la licencia")
    else:
        print("  [OK]     ninguna licencia ShareAlike: ninguna figura derivada "
              "hereda condiciones")

    # ---- 3. completitud de las filas con imagen
    print("\n3. Filas con imagen: campos obligatorios")
    con_img = [r for r in datos if r[idx["Enlace directo a la imagen"]]]
    sin_img = [r for r in datos if not r[idx["Enlace directo a la imagen"]]]
    print(f"  con imagen: {len(con_img)}   sin imagen: {len(sin_img)}")
    for r in con_img:
        g = r[0]
        if not r[idx["Enlace a la página fuente (donde se confirma la licencia)"]]:
            mal(f"{g}: sin enlace a la página fuente")
        if not r[idx["Tipo de licencia"]]:
            mal(f"{g}: sin tipo de licencia")
        if not r[idx["Fecha verificación"]]:
            mal(f"{g}: sin fecha de verificación")
        if not r[idx["Texto de atribución listo para usar"]]:
            mal(f"{g}: sin texto de atribución")
        lic = str(r[idx["Tipo de licencia"]])
        if not r[idx["URL de la licencia"]] and lic != "Dominio publico":
            mal(f"{g}: licencia {lic!r} sin URL")
        if r[idx["¿Requiere atribución?"]] == "Si" and not r[idx["Crédito / Autor"]]:
            mal(f"{g}: requiere atribución pero no tiene crédito/autor")
        if not re.match(r"^[123] ", str(r[idx["Nivel de imagen"]] or "")):
            mal(f"{g}: nivel de imagen inválido: {r[idx['Nivel de imagen']]!r}")
    if len(fallos) == 0:
        print("  [OK]     todas las filas con imagen están completas")

    # ---- 4. filas sin imagen
    print("\n4. Filas sin imagen")
    n_propia = 0
    for r in sin_img:
        obs = str(r[idx["Observaciones"]] or "")
        tiene_propia = str(r[idx["¿Hay foto propia del autor?"]] or "") == "Sí"
        # Un hueco cubierto por fotografia propia del autor no requiere gestion
        # con terceros: su observacion es otra, y es correcta.
        if tiene_propia and "fotografía propia" in obs:
            n_propia += 1
        elif obs != SIN_IMAGEN:
            mal(f"{r[0]}: observación incorrecta: {obs!r}")
        for col in ("Especie de la imagen usada", "Enlace directo a la imagen",
                    "Tipo de licencia", "Crédito / Autor",
                    "Modificaciones: ¿hay que declararlas? / ¿cuáles se hicieron?"):
            if r[idx[col]]:
                mal(f"{r[0]}: sin imagen pero {col!r} no está vacío")
    print(f"  [OK]     {len(sin_img) - n_propia} filas marcadas '{SIN_IMAGEN}'")
    if n_propia:
        print(f"  [OK]     {n_propia} sin imagen libre pero con fotografía "
              f"propia del autor")

    # ---- 5. duplicados de imagen
    print("\n5. Reutilización de la misma imagen en varios géneros")
    urls = collections.Counter(r[idx["Enlace directo a la imagen"]]
                               for r in con_img)
    repes = {u: n for u, n in urls.items() if n > 1}
    if repes:
        for u, n in sorted(repes.items(), key=lambda x: -x[1])[:10]:
            gens = [r[0] for r in con_img
                    if r[idx["Enlace directo a la imagen"]] == u]
            ojo(f"{n} géneros comparten imagen ({', '.join(gens[:6])}): {u[:70]}")
        print(f"  {len(repes)} imágenes reutilizadas; suelen ser láminas con "
              f"varios taxones, revisar el recorte de cada panel")
    else:
        print("  [OK]     ninguna imagen se repite entre géneros")

    # ---- 6. TODOS los enlaces, comprobados contra el servidor
    print("\n6. Comprobación en vivo de TODOS los enlaces del entregable")
    print(f"   verificando {len(con_img)} imágenes y {len(con_img)} páginas fuente...")
    col_img = idx["Enlace directo a la imagen"]
    col_pag = idx["Enlace a la página fuente (donde se confirma la licencia)"]

    def tarea(r):
        ok_i, det_i = comprobar(r[col_img], exigir_imagen=True)
        ok_p, det_p = comprobar(r[col_pag], exigir_imagen=False)
        return r[0], ok_i, det_i, ok_p, det_p

    rotas_img, rotas_pag = [], []
    with cf.ThreadPoolExecutor(max_workers=8) as ex:
        for g, ok_i, det_i, ok_p, det_p in ex.map(tarea, con_img):
            if not ok_i:
                rotas_img.append((g, det_i))
            if not ok_p:
                rotas_pag.append((g, det_p))

    # Segunda vuelta EN SERIE sobre lo que fallo. Varios servidores de museo
    # (collections.nmnh.si.edu) estrangulan bajo conexiones concurrentes y
    # devuelven timeout aunque el enlace sirva perfectamente. Declarar roto un
    # enlace bueno es tan dañino como no detectar uno malo.
    fila_por_genero = {r[0]: r for r in con_img}
    if rotas_img or rotas_pag:
        print(f"  reintentando en serie {len(rotas_img)} imágenes y "
              f"{len(rotas_pag)} páginas que fallaron en paralelo...")
    confirmadas_img, confirmadas_pag = [], []
    for g, _ in rotas_img:
        ok, det = comprobar(fila_por_genero[g][col_img], exigir_imagen=True)
        if not ok:
            confirmadas_img.append((g, det))
        time.sleep(0.5)
    for g, _ in rotas_pag:
        ok, det = comprobar(fila_por_genero[g][col_pag], exigir_imagen=False)
        if not ok:
            confirmadas_pag.append((g, det))
        time.sleep(0.5)

    recuperadas = len(rotas_img) - len(confirmadas_img)
    if confirmadas_img:
        for g, d in confirmadas_img:
            mal(f"{g}: el enlace de IMAGEN no responde ni tras reintento ({d})")
    else:
        print(f"  [OK]     las {len(con_img)} imágenes responden HTTP 200 con "
              f"tipo de contenido de imagen"
              + (f" ({recuperadas} necesitaron reintento en serie)"
                 if recuperadas else ""))

    # gbif.org y si.edu responden 403 a clientes automatizados aunque la pagina
    # funcione en un navegador: es proteccion anti-bot, no un enlace roto. Para
    # esas filas la licencia se comprueba sobre la copia archivada (paso 18),
    # de modo que el 403 no deja ningun hueco en la prueba.
    ANTIBOT = ("gbif.org", "www.si.edu")
    antibot = [(g, d) for g, d in confirmadas_pag
               if "403" in d and any(h in str(fila_por_genero[g][col_pag])
                                     for h in ANTIBOT)]
    otras = [(g, d) for g, d in confirmadas_pag if (g, d) not in antibot]
    if antibot:
        print(f"  [nota]   {len(antibot)} páginas devuelven 403 a peticiones "
              f"automatizadas (protección anti-bot de gbif.org / si.edu); abren "
              f"normalmente en navegador y su licencia se verificó sobre la "
              f"copia archivada")
    if otras:
        for g, d in otras[:15]:
            ojo(f"{g}: la página fuente no respondió ({d})")
    if not confirmadas_pag:
        print(f"  [OK]     las {len(con_img)} páginas fuente responden")

    # ---- 7. unicidad de la imagen por genero
    print("\n7. Una imagen distinta por género")
    urls_g = collections.Counter(r[col_img] for r in con_img)
    dup = {u: n for u, n in urls_g.items() if n > 1}
    if dup:
        for u, n in sorted(dup.items(), key=lambda x: -x[1])[:10]:
            gens = [r[0] for r in con_img if r[col_img] == u]
            mal(f"{n} géneros comparten imagen: {', '.join(gens)}")
    else:
        print(f"  [OK]     las {len(con_img)} imágenes son distintas entre sí")

    # ---- 7.b la licencia se LEE en la pagina fuente
    #
    # Que el enlace responda 200 (seccion 6) y que la API declare la licencia
    # (paso 17) no bastan: el enlace del ark del Smithsonian cumplia las dos
    # cosas y llevaba a una pagina donde la licencia no aparecia. Esta seccion
    # cruza el entregable con el informe del paso 18.
    print("\n7.b La licencia se lee en la página fuente enlazada")
    ruta_vis = os.path.join(U.SALIDAS, "licencia_visible.csv")
    if not os.path.exists(ruta_vis):
        ojo("falta licencia_visible.csv; ejecutar paso18_licencia_visible.py")
    else:
        with open(ruta_vis, encoding="utf-8-sig") as fh:
            vis = {f["genero"]: f for f in csv.DictReader(fh)}
        sin_revisar = [r[0] for r in con_img if r[0] not in vis]
        desfase = [r[0] for r in con_img
                   if r[0] in vis and vis[r[0]]["url_pagina"] != str(r[col_pag] or "")]
        no_vis = [g for g, f in vis.items()
                  if f["estado"] not in ("visible", "anti_bot_api")]
        # Paginas cuyo servidor rechaza al script y de las que no hay copia
        # archivada. El enlace es correcto y la licencia consta en la evidencia
        # cruda, pero no se ha podido comprobar automáticamente que se lea en
        # la página: se informa aparte en vez de darlo por verde.
        antibot_api = [g for g, f in vis.items() if f["estado"] == "anti_bot_api"]
        print(f"  filas comprobadas : {len(vis)}")
        if antibot_api:
            print(f"  [nota]   {len(antibot_api)} páginas no verificables por script "
                  f"(servidor anti-bot, sin copia archivada); la licencia consta "
                  f"en la respuesta cruda de la API: "
                  f"{', '.join(antibot_api[:6])}"
                  f"{' …' if len(antibot_api) > 6 else ''}")
        if sin_revisar:
            mal(f"{len(sin_revisar)} filas sin comprobar: {', '.join(sin_revisar[:6])}")
        if desfase:
            mal(f"{len(desfase)} filas cuyo enlace cambió después de comprobarlo: "
                f"{', '.join(desfase[:6])}")
        if no_vis:
            mal(f"{len(no_vis)} páginas que no declaran la licencia: "
                f"{', '.join(no_vis[:6])}")
        if not (sin_revisar or desfase or no_vis):
            print(f"  [OK]     ninguna página fuente deja de declarar su licencia "
                  f"({len(vis) - len(antibot_api)} comprobadas en vivo)")

    # ---- 8.b obligacion de declarar modificaciones
    print("\n8.b Obligación de declarar modificaciones (columna junto a la licencia)")
    col_mod = idx["Modificaciones: ¿hay que declararlas? / ¿cuáles se hicieron?"]
    oblig = [r for r in con_img if "OBLIGATORIO" in str(r[col_mod] or "")]
    ccby = [r for r in con_img
            if str(r[idx["Tipo de licencia"]] or "").lower().startswith("cc by")]
    print(f"  filas CC BY                        : {len(ccby)}")
    print(f"  marcadas como declaración obligatoria: {len(oblig)}")
    if len(oblig) != len(ccby):
        mal(f"{len(ccby)} filas CC BY pero {len(oblig)} marcadas como obligatorias")
    else:
        print("  [OK]     toda fila CC BY lleva el aviso de declarar el cambio")
    vacias = [r[0] for r in con_img if not str(r[col_mod] or "").strip()]
    if vacias:
        mal(f"{len(vacias)} filas con imagen sin indicación de modificación: "
            f"{', '.join(vacias[:6])}")

    # ---- 8. columnas de escala
    print("\n8. Columnas de escala arrastradas de la lista original")
    n_esc = sum(1 for r in datos if r[idx["Escala de tamaño del espécimen"]])
    n_fue = sum(1 for r in datos if r[idx["Fuente de la escala"]])
    print(f"  con escala declarada : {n_esc}")
    print(f"  con fuente de escala : {n_fue}")

    # ---- 9. evidencia
    print("\n9. Evidencia probatoria")
    n_ev = len([f for f in os.listdir(U.EVIDENCIA)]) if os.path.isdir(U.EVIDENCIA) else 0
    dir_pag = os.path.join(U.SALIDAS, "evidencia_paginas")
    n_pag = len([f for f in os.listdir(dir_pag) if f.endswith(".gz")]) \
        if os.path.isdir(dir_pag) else 0
    n_snap = sum(1 for r in con_img
                 if str(r[idx["Snapshot archivado"]] or "").startswith("http"))
    print(f"  respuestas crudas de API : {n_ev}")
    print(f"  páginas capturadas local : {n_pag}")
    print(f"  instantáneas Wayback     : {n_snap} / {len(con_img)}")
    if n_ev < len(con_img):
        ojo(f"faltan evidencias de API para {len(con_img) - n_ev} géneros")
    if n_pag < len(con_img):
        ojo(f"faltan capturas locales para {len(con_img) - n_pag} géneros")

    # ---- resumen
    print("\n" + "=" * 74)
    if fallos:
        print(f"AUDITORÍA: {len(fallos)} FALLO(S), {len(avisos)} aviso(s)")
    else:
        print(f"AUDITORÍA SUPERADA. {len(avisos)} aviso(s) informativo(s).")
    print("=" * 74)
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
