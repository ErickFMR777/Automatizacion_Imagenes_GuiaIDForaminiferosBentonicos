# -*- coding: utf-8 -*-
"""PASO 12 - Revision visual de las imagenes elegidas.

Motivo: el filtro por texto no basta. Las fichas de museo suelen titularse solo
con el nombre del taxon y el numero de catalogo aunque la fotografia sea del
PORTAOBJETOS, de la ETIQUETA o incluso del LIBRO DE REGISTRO. En una muestra de
37 imagenes aparecieron 10 inservibles: portaobjetos con rotulos, fichas de
coleccion, libros de registro abiertos, una pagina de texto y hasta una
fotografia de una playa.

Este modulo descarga las imagenes, calcula indicadores que delatan una foto de
documentacion (fondo claro y uniforme tipo papel, poca saturacion, formato de
pagina) y arma mosaicos etiquetados para revisarlas a ojo. La decision final es
visual: los indicadores solo ordenan la revision por sospecha.

  python paso12_revision_visual.py descargar   -> baja y mide las 309
  python paso12_revision_visual.py mosaicos    -> arma los mosaicos
  python paso12_revision_visual.py candidatos <Genero> ... -> mosaico de
        alternativas de esos generos, para elegir sustituta
"""
import io
import json
import os
import sys
import concurrent.futures as cf

import requests
from PIL import Image, ImageDraw

import forams_util as U
from paso4_cosecha import cargar_candidatos, clave_orden

DIR = os.path.join(U.SALIDAS, "revision_visual")
MIN = os.path.join(DIR, "miniaturas")
INDICE = os.path.join(DIR, "indicadores.json")
CELDA, COLS, POR_MOSAICO = 300, 4, 12

_ses = requests.Session()
_ses.headers.update({"User-Agent": U.UA})


def indicadores(im):
    """Senales que distinguen una foto de documentacion de una de especimen.

    Una foto de especimen de museo suele ser un objeto claro sobre fondo
    oscuro; una de documentacion (etiqueta, libro, portaobjetos sobre papel)
    es mayoritariamente clara y uniforme.
    """
    g = im.convert("L").resize((160, 160))
    px = list(g.getdata())
    n = len(px)
    media = sum(px) / n
    var = sum((p - media) ** 2 for p in px) / n
    claros = sum(1 for p in px if p > 200) / n
    oscuros = sum(1 for p in px if p < 40) / n
    rgb = im.convert("RGB").resize((80, 80))
    sat = 0
    for r, v, b in rgb.getdata():
        mx, mn = max(r, v, b), min(r, v, b)
        sat += 0 if mx == 0 else (mx - mn) / mx
    sat /= 6400
    return {"media": round(media, 1), "desv": round(var ** 0.5, 1),
            "frac_claros": round(claros, 3), "frac_oscuros": round(oscuros, 3),
            "saturacion": round(sat, 3),
            "ancho": im.width, "alto": im.height,
            "relacion": round(im.width / max(1, im.height), 2)}


def sospecha(ind):
    """Puntuacion 0-100. Alta = probablemente foto de documentacion."""
    p = 0
    if ind["frac_claros"] > 0.45:
        p += 45                      # dominan tonos de papel
    elif ind["frac_claros"] > 0.30:
        p += 25
    if ind["frac_oscuros"] < 0.10:
        p += 25                      # sin fondo oscuro de microscopio
    if ind["media"] > 170:
        p += 20
    if ind["saturacion"] > 0.25:
        p += 10                      # color vivo: escena, no microscopia
    if ind["desv"] < 35:
        p += 10                      # imagen plana
    return min(100, p)


def bajar(genero, url):
    ruta = os.path.join(MIN, f"{genero}.jpg")
    if os.path.exists(ruta):
        try:
            with Image.open(ruta) as im:
                im.load()
                return genero, indicadores(im), None
        except Exception:
            pass
    try:
        r = _ses.get(url, timeout=120)
        r.raise_for_status()
        with Image.open(io.BytesIO(r.content)) as im:
            im.load()
            ind = indicadores(im)
            th = im.convert("RGB")
            th.thumbnail((700, 700))
            th.save(ruta, "JPEG", quality=82)
        return genero, ind, None
    except Exception as exc:
        return genero, None, f"{type(exc).__name__}"


def descargar():
    os.makedirs(MIN, exist_ok=True)
    with open(os.path.join(U.SALIDAS, "elegidos.json"), encoding="utf-8") as fh:
        elegidos = json.load(fh)
    tareas = [(g, c["url_imagen"]) for g, c in elegidos.items()
              if c and c.get("url_imagen")]
    print(f"Descargando {len(tareas)} imágenes elegidas...")
    datos, fallos = {}, []
    hecho = 0
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        for g, ind, err in ex.map(lambda t: bajar(*t), tareas):
            hecho += 1
            if err:
                fallos.append((g, err))
            else:
                datos[g] = ind
            if hecho % 50 == 0:
                print(f"  {hecho}/{len(tareas)}", flush=True)
    for g, err in fallos:                      # reintento en serie
        c = elegidos[g]
        g2, ind, err2 = bajar(g, c["url_imagen"])
        if not err2:
            datos[g] = ind
        else:
            print(f"  no descargada: {g} ({err2})")
    with open(INDICE, "w", encoding="utf-8") as fh:
        json.dump(datos, fh, indent=1, ensure_ascii=False)
    print(f"\nMiniaturas: {len(datos)}  ->  {MIN}")
    ordenadas = sorted(datos.items(), key=lambda x: -sospecha(x[1]))
    print("\nMás sospechosas de ser foto de documentación:")
    for g, ind in ordenadas[:25]:
        print(f"  {sospecha(ind):>3}  {g:<22} claros={ind['frac_claros']:.2f} "
              f"oscuros={ind['frac_oscuros']:.2f} media={ind['media']:.0f} "
              f"sat={ind['saturacion']:.2f}")


def _mosaico(items, ruta, etiquetas=None):
    filas = (len(items) + COLS - 1) // COLS
    lienzo = Image.new("RGB", (COLS * CELDA, filas * (CELDA + 24)), "white")
    d = ImageDraw.Draw(lienzo)
    for k, (clave, ruta_img) in enumerate(items):
        try:
            with Image.open(ruta_img) as im:
                th = im.convert("RGB")
                th.thumbnail((CELDA - 8, CELDA - 8))
        except Exception:
            continue
        x = (k % COLS) * CELDA + (CELDA - th.width) // 2
        y = (k // COLS) * (CELDA + 24) + 22
        lienzo.paste(th, (x, y))
        texto = (etiquetas or {}).get(clave, clave)
        d.text(((k % COLS) * CELDA + 4, (k // COLS) * (CELDA + 24) + 5),
               texto[:52], fill="black")
    lienzo.save(ruta)
    return ruta


def mosaicos():
    with open(INDICE, encoding="utf-8") as fh:
        datos = json.load(fh)
    with open(os.path.join(U.SALIDAS, "elegidos.json"), encoding="utf-8") as fh:
        elegidos = json.load(fh)
    # las mas sospechosas primero: asi los fallos aparecen en los primeros
    orden = sorted(datos, key=lambda g: -sospecha(datos[g]))
    etiquetas = {g: f"{g} [{(elegidos[g] or {}).get('fuente','')[:12]}] "
                    f"s={sospecha(datos[g])}" for g in orden}
    items = [(g, os.path.join(MIN, f"{g}.jpg")) for g in orden]
    hechos = []
    for i in range(0, len(items), POR_MOSAICO):
        p = os.path.join(DIR, f"revision_{i // POR_MOSAICO + 1:02d}.png")
        _mosaico(items[i:i + POR_MOSAICO], p, etiquetas)
        hechos.append(p)
    print(f"{len(hechos)} mosaicos en {DIR}")
    for p in hechos:
        print("  " + os.path.basename(p))


def candidatos(generos):
    """Mosaico con las alternativas de cada genero, para elegir sustituta."""
    os.makedirs(os.path.join(DIR, "alternativas"), exist_ok=True)
    por = {}
    for c in cargar_candidatos():
        if c.get("estado_final") == "aceptada":
            por.setdefault(c["genero"], []).append(c)
    ruta_r = os.path.join(U.SALIDAS, "candidatos", "rescate_historico.jsonl")
    if os.path.exists(ruta_r):
        with open(ruta_r, encoding="utf-8") as fh:
            for linea in fh:
                try:
                    c = json.loads(linea)
                except ValueError:
                    continue
                if c.get("estado_final") == "aceptada":
                    por.setdefault(c["genero"], []).append(c)
    with open(os.path.join(U.SALIDAS, "elegidos.json"), encoding="utf-8") as fh:
        elegidos = json.load(fh)
    usadas = {c["url_imagen"] for c in elegidos.values() if c}

    for g in generos:
        cands = sorted(por.get(g, []), key=clave_orden)
        vistas, items, etiquetas = set(), [], {}
        for i, c in enumerate(cands):
            u = c.get("url_imagen") or ""
            if not u or u in vistas:
                continue
            vistas.add(u)
            clave = f"{g}#{i}"
            ruta = os.path.join(DIR, "alternativas", f"{g}_{i}.jpg")
            if not os.path.exists(ruta):
                _, ind, err = bajar(clave, u)
                tmp = os.path.join(MIN, f"{clave}.jpg")
                if os.path.exists(tmp):
                    os.replace(tmp, ruta)
                elif err:
                    continue
            marca = "USADA " if u in usadas else ""
            etiquetas[clave] = (f"{marca}#{i} {c['fuente'][:11]} n{c.get('nivel')} "
                                f"{c.get('lic_id','')[:9]}")
            items.append((clave, ruta))
            if len(items) >= 16:
                break
        if items:
            p = os.path.join(DIR, "alternativas", f"ALT_{g}.png")
            _mosaico(items, p, etiquetas)
            print(f"  {g}: {len(items)} alternativas -> {os.path.basename(p)}")
        else:
            print(f"  {g}: sin alternativas descargables")


if __name__ == "__main__":
    os.makedirs(DIR, exist_ok=True)
    orden = sys.argv[1] if len(sys.argv) > 1 else "descargar"
    if orden == "descargar":
        descargar()
    elif orden == "mosaicos":
        mosaicos()
    elif orden == "candidatos":
        candidatos(sys.argv[2:])
    else:
        print(__doc__)
