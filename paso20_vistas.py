# -*- coding: utf-8 -*-
"""PASO 20 - Una sola vista no representa al genero.

Lo detecto el autor revisando la base: Cibicidoides quedo ilustrado con una
micrografia MEB impecable... del lado espiral y nada mas. Con esa unica vista no
se distingue Cibicidoides de Cibicides ni de Lobatula: lo diagnostico esta en el
lado umbilical (ombligo abierto o tapado) y en la periferia (quilla, angulo).
La imagen es correcta, esta bien licenciada y es de nivel 1, pero no cumple lo
que se le pide a la figura de un genero.

Cuantas vistas hacen falta NO es una constante: depende de la arquitectura de la
concha, y por eso se deriva de la clasificacion de WoRMS que ya trae el PASO 1
(orden y familia), no de una lista escrita a mano genero por genero:

  trocoespiral  3  las dos caras son distintas entre si y la periferia tambien
                   (Cibicidoides, Ammonia, Eponides, los globigerinidos)
  miliolino     3  cada cara muestra camaras distintas y el diente apertural es
                   diagnostico (Quinqueloculina, Triloculina)
  planiespiral  2  las dos caras son iguales; hacen falta lateral y apertural
                   (Elphidium, Nonion, Melonis, Haplophragmoides)
  rectilineo    2  uniseriales, biseriales y triseriales: lateral y apertural
                   (Bolivina, Uvigerina, Nodosaria, Lagena)
  irregular     1  tubulares, incrustantes y monotalamos, sin orientacion fija
                   (Bathysiphon, Rhabdammina, Acervulina)

Como se mide lo que hay. Se cuentan los CUERPOS separados sobre el fondo
(umbral de Otsu, cierre morfologico y componentes conexas), descartando la
franja de rotulo y escala. Eso cuenta PANELES, que no es exactamente lo mismo
que vistas: por eso el veredicto es un indicador que ordena la revision, y la
confirmacion final es a ojo, igual que en el PASO 12.

Tres situaciones distintas que el recuento no separa por si solo:

  1 panel        una sola vista: es el defecto que se corrige aqui.
  2-4 paneles    la composicion tipica del NMNH (espiral / periferia /
                 umbilical). Ya cumple; se comprobo mirandola.
  >6 paneles     lamina de varios taxones. Cumple SOLO si al recortar se
                 conserva el grupo de vistas del taxon, no un panel suelto.
                 La instruccion de recorte del PASO 5 se ajusta para decirlo.

Modos:
  python paso20_vistas.py medir       mide las elegidas y escribe el informe
  python paso20_vistas.py candidatas  mide las alternativas de las que fallan
  python paso20_vistas.py aplicar     anota la preferencia para el PASO 5e
"""
import collections
import csv
import io
import json
import os
import re
import sys
import concurrent.futures as cf

import numpy as np
import requests
from PIL import Image
from scipy import ndimage

import forams_util as U
from paso4_cosecha import cargar_candidatos, clave_orden
from paso13_duplicados import dhash as _dhash, distancia as _distancia

# Dos miniaturas por debajo de esta distancia son la misma fotografia. El
# PASO 13 usa 25 para BUSCAR duplicados entre generos distintos; aqui, donde lo
# que se decide es si un panel aporta una vista nueva, se aprieta: 26 de los
# 76 pares de la primera pasada estaban por debajo de 9.
UMBRAL_COPIA = 16

DIR = os.path.join(U.SALIDAS, "vistas")
MIN_ELEG = os.path.join(U.SALIDAS, "revision_visual", "miniaturas")
MIN_CAND = os.path.join(DIR, "miniaturas_candidatas")
RUTA_PANELES = os.path.join(DIR, "paneles.json")
RUTA_INFORME = os.path.join(U.SALIDAS, "vistas_por_genero.csv")
RUTA_PREF = os.path.join(U.SALIDAS, "preferencia_vistas.json")
RUTA_OVERRIDE = os.path.join(U.BASE, "vistas_requeridas.json")
RUTA_REVISADAS = os.path.join(U.BASE, "vistas_revisadas.json")

_ses = requests.Session()
_ses.headers.update({"User-Agent": U.UA})


# --------------------------------------------------------------- requisito
# Requisito por defecto del orden. Se afina con la familia, que es donde de
# verdad se decide la arquitectura de la concha.
POR_ORDEN = {
    "Rotaliida": ("trocoespiral", 3),
    "Miliolida": ("miliolino", 3),
    "Robertinida": ("trocoespiral", 3),
    "Lituolida": ("planiespiral", 2),
    "Textulariida": ("rectilineo", 2),
    "Loftusiida": ("planiespiral", 2),
    "Polymorphinida": ("rectilineo", 2),
    "Nodosariida": ("rectilineo", 2),
    "Vaginulinida": ("rectilineo", 2),
    "Spirillinida": ("planiespiral", 2),
    "Astrorhizida": ("irregular", 1),
}

# Familias que se apartan del defecto de su orden.
POR_FAMILIA = {
    # --- Rotaliida que NO son trocoespirales
    "Elphidiidae": ("planiespiral", 2),
    "Cribroelphidiidae": ("planiespiral", 2),
    "Nonionidae": ("planiespiral", 2),
    "Astrononionidae": ("planiespiral", 2),
    "Melonidae": ("planiespiral", 2),
    "Pulleniidae": ("planiespiral", 2),
    "Chilostomellidae": ("planiespiral", 2),
    "Sphaeroidinidae": ("planiespiral", 2),
    "Nummulitidae": ("planiespiral", 2),
    "Cassidulinidae": ("planiespiral", 2),
    "Planorbulinidae": ("planiespiral", 2),
    "Bolivinitidae": ("rectilineo", 2),
    "Bolivinellidae": ("rectilineo", 2),
    "Buliminidae": ("rectilineo", 2),
    "Buliminellidae": ("rectilineo", 2),
    "Buliminoididae": ("rectilineo", 2),
    "Globobuliminidae": ("rectilineo", 2),
    "Uvigerinidae": ("rectilineo", 2),
    "Siphogenerinoididae": ("rectilineo", 2),
    "Reussellidae": ("rectilineo", 2),
    "Pavoninidae": ("rectilineo", 2),
    # incrustantes y adheridas: no tienen dos caras exponibles
    "Acervulinidae": ("irregular", 1),
    "Homotrematidae": ("irregular", 1),
    "Victoriellidae": ("irregular", 1),
    # --- Miliolida que no son quinqueloculinos
    "Cornuspiridae": ("planiespiral", 2),
    "Ophthalmidiidae": ("planiespiral", 2),
    "Fischerinidae": ("planiespiral", 2),
    "Spiroloculinidae": ("planiespiral", 2),
    "Peneroplidae": ("planiespiral", 2),
    "Soritidae": ("planiespiral", 2),
    "Alveolinidae": ("planiespiral", 2),
    "Nubeculariidae": ("irregular", 1),
    # --- Lituolida
    "Trochamminidae": ("trocoespiral", 3),
    "Lituotubidae": ("irregular", 1),
    "Spiroplectamminidae": ("rectilineo", 2),
    "Prolixoplectidae": ("rectilineo", 2),
    "Verneuilinidae": ("rectilineo", 2),
    # --- Spirillinida
    "Patellinidae": ("trocoespiral", 3),
    # --- sin orden en WoRMS: aglutinados uniseriales e irregulares
    "Hormosinidae": ("irregular", 1),
    "Hormosinellidae": ("irregular", 1),
    "Reophacidae": ("irregular", 1),
    "Ammolagenidae": ("irregular", 1),
    "Glaucoamminidae": ("irregular", 1),
    "Dusenburyinidae": ("rectilineo", 2),
}

_CLASES = {"trocoespiral", "miliolino", "planiespiral", "rectilineo", "irregular"}


def cargar_overrides():
    """Correccion por genero, decidida por el especialista.

    El requisito sale de la familia, que acierta en la inmensa mayoria pero no
    puede acertar siempre: dentro de una misma familia hay generos adheridos al
    sustrato que solo exponen una cara. Este fichero manda sobre la tabla.
    """
    if not os.path.exists(RUTA_OVERRIDE):
        return {}
    try:
        with open(RUTA_OVERRIDE, encoding="utf-8") as fh:
            d = json.load(fh)
    except (ValueError, OSError):
        return {}
    salida = {}
    for g, v in (d.get("por_genero") or {}).items():
        if isinstance(v, dict) and v.get("vistas"):
            salida[g] = (v.get("clase", "manual"), int(v["vistas"]),
                         v.get("motivo", ""))
    return salida


def cargar_revisadas():
    """Recuento de paneles confirmado a ojo, para lo que el contador no resuelve.

    Cuando los paneles de una lamina se tocan, el cuadro entero sale como un
    unico cuerpo y eso es geometricamente indistinguible de un ejemplar
    fotografiado a sangre: Ammobaculites da 0.931 de ocupacion y 0.951 de
    rectangularidad, y Cornuspira, que si es mosaico, 0.939 y 0.96. El veredicto
    'revisar' del PASO 20 es honesto, no un fallo; lo que faltaba era un sitio
    donde dejar escrita la revision para no repetirla.
    """
    if not os.path.exists(RUTA_REVISADAS):
        return {}
    try:
        with open(RUTA_REVISADAS, encoding="utf-8") as fh:
            d = json.load(fh)
    except (ValueError, OSError):
        return {}
    return {g: v for g, v in (d.get("por_genero") or {}).items()
            if isinstance(v, dict) and v.get("paneles") is not None}


def leer_taxonomia():
    ruta = os.path.join(U.SALIDAS, "alias_taxonomicos.csv")
    with open(ruta, encoding="utf-8-sig", newline="") as fh:
        return {r["genero_lista"]: r for r in csv.DictReader(fh)}


def requisito(genero, tax, overrides=None):
    """Devuelve (clase, n_vistas, regla_que_decidio)."""
    ov = (overrides or {}).get(genero)
    if ov:
        return ov[0], ov[1], f"override manual: {ov[2]}" if ov[2] else "override manual"
    fila = (tax or {}).get(genero) or {}
    fam = (fila.get("familia") or "").strip()
    orden = (fila.get("orden_tax") or "").strip()
    if fam in POR_FAMILIA:
        c, n = POR_FAMILIA[fam]
        return c, n, f"familia {fam}"
    if orden in POR_ORDEN:
        c, n = POR_ORDEN[orden]
        return c, n, f"orden {orden}"
    # Sin clasificacion no se puede afirmar el requisito. Se pide lo minimo
    # (2: lateral y apertural) y se marca, en vez de inventar una morfologia.
    return "sin_clasificar", 2, "sin orden ni familia en WoRMS"


# ------------------------------------------------------------ recuento
def _otsu(g):
    hist, _ = np.histogram(g, bins=256, range=(0, 256))
    total = g.size
    suma = float(np.dot(np.arange(256), hist))
    sumB = wB = 0.0
    mejor, umbral = -1.0, 127
    for i in range(256):
        wB += hist[i]
        if wB == 0:
            continue
        wF = total - wB
        if wF == 0:
            break
        sumB += i * hist[i]
        var = wB * wF * ((sumB / wB) - ((suma - sumB) / wF)) ** 2
        if var > mejor:
            mejor, umbral = var, i
    return umbral


def contar_paneles(ruta_o_imagen):
    """Cuenta cuerpos separados sobre el fondo. Devuelve (n, detalle)."""
    if isinstance(ruta_o_imagen, Image.Image):
        im = ruta_o_imagen.convert("L")
        im = im.copy()
        im.thumbnail((420, 420))
        g = np.asarray(im, dtype=np.uint8)
    else:
        with Image.open(ruta_o_imagen) as im:
            im = im.convert("L")
            im.thumbnail((420, 420))
            g = np.asarray(im, dtype=np.uint8)

    alto, ancho = g.shape
    u = _otsu(g)
    borde = np.concatenate([g[0, :], g[-1, :], g[:, 0], g[:, -1]])
    fondo_claro = float(np.mean(borde)) > u
    obj = (g < u) if fondo_claro else (g > u)

    # cerrar poros y grietas: sin esto un especimen muy porado se parte en
    # decenas de trozos y el recuento de paneles se dispara
    obj = ndimage.binary_closing(obj, structure=np.ones((5, 5)))
    obj = ndimage.binary_fill_holes(obj)
    obj = ndimage.binary_opening(obj, structure=np.ones((3, 3)))

    etiq, n = ndimage.label(obj)
    if n == 0:
        return 0, {"fracs": [], "fondo_claro": bool(fondo_claro)}
    area_total = alto * ancho
    piezas = []
    for i, sl in enumerate(ndimage.find_objects(etiq), start=1):
        area = int((etiq[sl] == i).sum())
        ys, xs = sl
        h, w = ys.stop - ys.start, xs.stop - xs.start
        rel = w / max(1, h)
        # franja de rotulo o barra de escala: muy alargada, baja y en un borde
        franja = (rel > 6 and h < 0.12 * alto and
                  (ys.start > 0.80 * alto or ys.stop < 0.20 * alto))
        piezas.append({"frac": area / area_total, "rel": round(rel, 2),
                       "rect": area / max(1, h * w), "franja": franja})
    piezas.sort(key=lambda p: -p["frac"])
    mayor = piezas[0]["frac"]
    cuerpos = [p for p in piezas
               if not p["franja"] and p["frac"] > 0.015 and p["frac"] > 0.15 * mayor]

    # Lamina en mosaico de recuadros: los paneles se tocan, no hay fondo entre
    # ellos y todo el cuadro sale como un unico cuerpo rectangular. Contarlo
    # como "una vista" seria un falso defecto (le paso a Gaudryina, Karrerulina
    # y Hoeglundina, que traen mas de veinte figuras). Un especimen aislado no
    # pasa de 0.70 de rectangularidad; estas laminas quedan por encima de 0.88.
    sin_fondo = bool(mayor > 0.80 and piezas[0]["rect"] > 0.88)
    return len(cuerpos), {"fracs": [round(p["frac"], 4) for p in cuerpos],
                          "fondo_claro": bool(fondo_claro),
                          "sin_fondo": sin_fondo,
                          "mayor": round(mayor, 4)}


# ------------------------------------------------------- senales de texto
_VISTAS = [
    (r"\bdorsal\b", "dorsal"), (r"\bventral\b", "ventral"),
    (r"\bspiral (?:side|view)\b|\blado espiral\b", "espiral"),
    (r"\bumbilical\b", "umbilical"),
    (r"\bapertural\b|\bvista apertural\b", "apertural"),
    (r"\bedge view\b|\bperipheral view\b|\bvista periferica\b", "periferica"),
    (r"\bside view\b|\blateral view\b|\bvista lateral\b", "lateral"),
    (r"\boblique\b", "oblicua"),
    (r"\bsection\b|\bcorte\b", "seccion"),
]
_RE_SERIE = re.compile(r"\b(?:figs?|figuras?)\.?\s*\d+\s*[-–]\s*\d+", re.I)
_RE_LETRAS = re.compile(r"\b\d+\s*[a-e]\s*[-–,]\s*\d*\s*[b-e]\b", re.I)


def senales_texto(cand):
    t = " ".join(str(cand.get(k) or "") for k in
                 ("titulo", "descripcion", "especie")).lower()
    halladas = {nom for pat, nom in _VISTAS if re.search(pat, t)}
    serie = bool(_RE_SERIE.search(t) or _RE_LETRAS.search(t))
    return sorted(halladas), serie


def veredicto(med, vistas_txt, serie, requeridas):
    """suficiente / INSUFICIENTE / revisar. `med` es la medida de la imagen."""
    if requeridas <= 1:
        return "suficiente", "el género se representa con una vista"
    declaradas = len(vistas_txt)
    if declaradas >= requeridas:
        return "suficiente", (f"la ficha nombra {declaradas} vistas: "
                              f"{', '.join(vistas_txt)}")
    if not med or med.get("paneles") is None:
        return "revisar", "no se pudo medir la imagen"
    paneles = med["paneles"]
    if med.get("sin_fondo"):
        return "revisar", ("lámina en mosaico: los paneles se tocan y no se "
                           "pueden contar; vale solo si el recorte conserva el "
                           "grupo de vistas del taxón")
    if paneles >= requeridas:
        if paneles > 6:
            return "revisar", (f"{paneles} paneles: lámina de varios taxones; "
                               f"vale solo si el recorte conserva el grupo de "
                               f"vistas del taxón")
        return "suficiente", f"{paneles} paneles distintos en la figura"
    if paneles <= 1:
        return "INSUFICIENTE", (f"un solo panel; el género necesita "
                                f"{requeridas} vistas")
    return "INSUFICIENTE", f"{paneles} paneles y se necesitan {requeridas}"


# ---------------------------------------------------------------- medicion
_RE_IIIF = re.compile(r"(/full/)(full|![\d,]+|[\d,]+)(/\d+/)")


def url_para_medir(url):
    """Derivada pequeña de la misma imagen, SOLO para contar paneles.

    Medir el mosaico no necesita resolucion: se reduce a 420 px antes de
    segmentar. Pedir el TIFF maestro del Smithsonian para eso son decenas de
    megabytes por candidata y mas de tres horas para las 1081 alternativas,
    ademas de una carga innecesaria para el servidor del museo.

    Ojo: esto NO cambia lo que se entrega. La URL que va al Excel sigue siendo
    la original a resolucion completa; aqui solo se mira la disposicion de la
    figura.
    """
    if "collections.nmnh.si.edu/media/" in url:
        return re.sub(r"([?&]h=)\d+", r"\g<1>700", url) if "h=" in url \
            else url + "&h=700"
    if "ids.si.edu/ids/download" in url:
        return url.replace("/ids/download", "/ids/deliveryService") + "&max=700"
    if _RE_IIIF.search(url):
        return _RE_IIIF.sub(r"\g<1>!700,700\g<3>", url)
    return url


def _bajar_y_medir(clave, url, dir_min):
    ruta = os.path.join(dir_min, f"{clave}.jpg")
    if os.path.exists(ruta):
        try:
            n, det = contar_paneles(ruta)
            return clave, n, det, None
        except Exception:
            pass
    try:
        r = _ses.get(url_para_medir(url), timeout=120)
        r.raise_for_status()
        with Image.open(io.BytesIO(r.content)) as im:
            im.load()
            n, det = contar_paneles(im)
            th = im.convert("RGB")
            th.thumbnail((700, 700))
            th.save(ruta, "JPEG", quality=82)
        return clave, n, det, None
    except Exception as exc:
        return clave, None, None, f"{type(exc).__name__}"


def cargar_paneles():
    if os.path.exists(RUTA_PANELES):
        try:
            with open(RUTA_PANELES, encoding="utf-8") as fh:
                return json.load(fh)
        except (ValueError, OSError):
            pass
    return {}


def guardar_paneles(d):
    os.makedirs(DIR, exist_ok=True)
    tmp = RUTA_PANELES + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, RUTA_PANELES)


def medir():
    """Mide las imagenes elegidas y escribe salidas/vistas_por_genero.csv."""
    os.makedirs(DIR, exist_ok=True)
    os.makedirs(MIN_ELEG, exist_ok=True)
    with open(os.path.join(U.SALIDAS, "elegidos.json"), encoding="utf-8") as fh:
        elegidos = json.load(fh)
    tax = leer_taxonomia()
    overrides = cargar_overrides()
    revisadas = cargar_revisadas()
    medidos = cargar_paneles()

    # las miniaturas del PASO 12 ya estan en disco: solo se baja lo que falte
    pendientes = []
    for g, c in elegidos.items():
        if not c or not c.get("url_imagen"):
            continue
        clave = "eleg:" + c["url_imagen"]
        if clave in medidos:
            continue
        # La cache se indexa por URL, no por genero. Con el nombre del genero
        # la miniatura del PASO 12 sobrevive a un cambio de imagen y se acaba
        # midiendo la fotografia ANTIGUA: es lo que hacia parecer insuficientes
        # a generos ya corregidos.
        ruta = os.path.join(MIN_CAND, _slug(c["url_imagen"]) + ".jpg")
        if os.path.exists(ruta):
            try:
                n, det = contar_paneles(ruta)
                medidos[clave] = {"paneles": n, **det}
                continue
            except Exception:
                pass
        pendientes.append((g, c["url_imagen"]))

    if pendientes:
        print(f"Descargando {len(pendientes)} imágenes no medidas...")
        with cf.ThreadPoolExecutor(max_workers=6) as ex:
            tareas = [(g, u) for g, u in pendientes]
            for (g, u), res in zip(tareas, ex.map(
                    lambda t: _bajar_y_medir(_slug(t[1]), t[1], MIN_CAND),
                    tareas)):
                _, n, det, err = res
                if err:
                    print(f"  no medida: {g} ({err})")
                    continue
                medidos["eleg:" + u] = {"paneles": n, **det}
        guardar_paneles(medidos)
    guardar_paneles(medidos)

    filas = []
    for g in [x["genero"] for x in U.leer_generos()]:
        c = elegidos.get(g)
        clase, req, regla = requisito(g, tax, overrides)
        if not c or not c.get("url_imagen"):
            filas.append({"genero": g, "clase_morfologica": clase,
                          "vistas_requeridas": req, "regla": regla,
                          "paneles_detectados": "", "vistas_en_ficha": "",
                          "veredicto": "sin_imagen", "motivo": "el género no tiene imagen",
                          "fuente": "", "url_imagen": ""})
            continue
        med = medidos.get("eleg:" + c["url_imagen"]) or {}
        n = med.get("paneles")
        vistas_txt, serie = senales_texto(c)
        rev = revisadas.get(g)
        if rev and not c.get("paneles"):
            n = rev["paneles"]
            ver = "suficiente" if n >= req else "INSUFICIENTE"
            motivo = f"revisado a ojo: {n} paneles. {rev.get('nota', '')}"
        elif c.get("paneles"):
            # Figura compuesta (PASO 21): lo que se entrega no es la imagen
            # principal sino el conjunto de paneles. Medir solo la principal
            # daria por insuficiente una figura que ya se corrigio.
            n = sum(max(1, p.get("paneles_detectados") or 1)
                    for p in c["paneles"])
            ver = "suficiente" if n >= req else "INSUFICIENTE"
            motivo = (f"figura compuesta de {len(c['paneles'])} paneles "
                      f"({n} vistas reunidas); orientaciones por confirmar a ojo")
        elif c.get("vistas_estado") == "lamina_por_recortar":
            ver, motivo = "suficiente", (
                "lámina cuyo pie declara las vistas necesarias; recortar el "
                "grupo de vistas del taxón")
        else:
            ver, motivo = veredicto(med, vistas_txt, serie, req)
        filas.append({"genero": g, "clase_morfologica": clase,
                      "vistas_requeridas": req, "regla": regla,
                      "paneles_detectados": "" if n is None else n,
                      "vistas_en_ficha": ", ".join(vistas_txt),
                      "veredicto": ver, "motivo": motivo,
                      "fuente": c.get("fuente", ""),
                      "url_imagen": c.get("url_imagen", "")})

    with open(RUTA_INFORME, "w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)

    cuenta = collections.Counter(f["veredicto"] for f in filas)
    porclase = collections.Counter(f["clase_morfologica"] for f in filas
                                   if f["veredicto"] == "INSUFICIENTE")
    print(f"\n{'=' * 74}")
    print(f"Informe: {RUTA_INFORME}")
    for k, v in cuenta.most_common():
        print(f"  {k:<14} {v}")
    if porclase:
        print("\nINSUFICIENTES por clase morfológica:")
        for k, v in porclase.most_common():
            print(f"  {k:<16} {v}")
    print("=" * 74)
    return filas


def fallidos():
    """Generos que hay que rehacer: por vistas o por genero.

    El requisito del autor es que el nombre del ejemplar empiece por el genero
    que ilustra ('el genero es la primera palabra del binomio o trinomio'). Una
    imagen del taxon equivocado no sirve por muchas vistas que tenga, asi que
    las dos causas entran en la misma cola de correccion.
    """
    if not os.path.exists(RUTA_INFORME):
        sys.exit("Falta el informe. Ejecutar primero: python paso20_vistas.py medir")
    with open(RUTA_INFORME, encoding="utf-8-sig", newline="") as fh:
        filas = list(csv.DictReader(fh))

    tax = leer_taxonomia()
    with open(os.path.join(U.SALIDAS, "elegidos.json"), encoding="utf-8") as fh:
        elegidos = json.load(fh)

    salida = []
    for r in filas:
        c = elegidos.get(r["genero"])
        if not c or not c.get("url_imagen"):
            continue
        r["por_genero"] = "no"
        if not pertenece_al_genero(c, r["genero"], tax)[0]:
            r["por_genero"] = "sí"
            salida.append(r)
        elif r["veredicto"] == "INSUFICIENTE":
            salida.append(r)
    n_gen = sum(1 for r in salida if r["por_genero"] == "sí")
    print(f"a rehacer: {len(salida)}  ({n_gen} por género, "
          f"{len(salida) - n_gen} por vistas)")
    return salida


def candidatas():
    """Mide las alternativas de los generos que fallan, hasta hallar una que
    cumpla. Solo se descargan las necesarias: se para en cuanto una sirve."""
    os.makedirs(MIN_CAND, exist_ok=True)
    tax = leer_taxonomia()
    overrides = cargar_overrides()
    malos = fallidos()
    print(f"Géneros con vista insuficiente: {len(malos)}")

    verificadas = {}
    ruta_v = os.path.join(U.SALIDAS, "urls_verificadas.json")
    if os.path.exists(ruta_v):
        with open(ruta_v, encoding="utf-8") as fh:
            verificadas = json.load(fh)
    excl = {}
    ruta_e = os.path.join(U.BASE, "exclusiones_visuales.json")
    if os.path.exists(ruta_e):
        with open(ruta_e, encoding="utf-8") as fh:
            d = json.load(fh)
        excl = dict(d.get("por_url") or {})
        fuera = set((d.get("fuentes_excluidas") or {}).keys())
    else:
        fuera = set()

    por_genero = collections.defaultdict(list)
    for c in cargar_candidatos():
        if c.get("estado_final") == "aceptada" and c.get("url_imagen"):
            por_genero[c["genero"]].append(c)
    for g in por_genero:
        por_genero[g].sort(key=clave_orden)

    medidos = cargar_paneles()

    # Medir en serie seria de horas: cada genero fallido aporta hasta 14
    # alternativas. Se juntan todas las URL sin medir y se bajan en paralelo
    # una sola vez; la eleccion posterior sale de la cache.
    # Imagenes que ya ilustran a OTRO genero: no se pueden proponer sin romper
    # la unicidad que impone el PASO 5e. Descartarlas aqui, y no al aplicar,
    # deja que la busqueda siga hasta la siguiente alternativa util en vez de
    # quedarse sin plan para ese genero.
    with open(os.path.join(U.SALIDAS, "elegidos.json"), encoding="utf-8") as fh:
        _eleg = json.load(fh)
    duenio_actual = {c["url_imagen"]: g for g, c in _eleg.items()
                     if c and c.get("url_imagen")}

    opciones_de = {}
    for fila in malos:
        g = fila["genero"]
        actual = fila["url_imagen"]
        opciones_de[g] = [c for c in por_genero.get(g, [])
                          if c["url_imagen"] != actual
                          and c["url_imagen"] not in excl
                          and c.get("fuente") not in fuera
                          and verificadas.get(c["url_imagen"], True)
                          and duenio_actual.get(c["url_imagen"], g) == g
                          # sin pagina que acredite la licencia no entra:
                          # es requisito del autor y no es negociable por
                          # una vista mas
                          and pagina_acredita_licencia(c)][:14]
    faltan, vistas_url = [], set()
    for lista in opciones_de.values():
        for c in lista:
            u = c["url_imagen"]
            if "cand:" + u not in medidos and u not in vistas_url:
                vistas_url.add(u)
                faltan.append(u)
    if faltan:
        print(f"Midiendo {len(faltan)} alternativas...")
        hecho = 0
        with cf.ThreadPoolExecutor(max_workers=8) as ex:
            for u, res in zip(faltan, ex.map(
                    lambda x: _bajar_y_medir(_slug(x), x, MIN_CAND), faltan)):
                _, n, det, err = res
                medidos["cand:" + u] = ({"paneles": None, "error": err}
                                        if err else {"paneles": n, **det})
                hecho += 1
                if hecho % 100 == 0:
                    print(f"  {hecho}/{len(faltan)}", flush=True)
                    guardar_paneles(medidos)
        guardar_paneles(medidos)

    # ------------------------------------------------------------- el plan
    # Tres desenlaces, decididos por el autor:
    #   sustituir           hay UNA imagen que reune las vistas necesarias
    #   componer            no la hay: se arma la figura con varios paneles,
    #                       y cada panel se documenta como una imagen mas
    #   aceptar_una_vista   solo para las formas rectilineas: si no aparece
    #                       ninguna con dos vistas, la lateral basta y la
    #                       carencia se declara en vez de forzar un montaje
    plan = {}
    for i, fila in enumerate(malos, 1):
        g = fila["genero"]
        clase, req, _ = requisito(g, tax, overrides)
        actual = fila["url_imagen"]
        opciones = opciones_de.get(g, [])

        def paneles_de(c):
            m = medidos.get("cand:" + c["url_imagen"]) or {}
            if m.get("sin_fondo") or m.get("paneles") is None:
                return None                      # no contable con garantias
            return m["paneles"]

        # 1) una sola imagen que ya cumpla. Dos pasadas, y el orden importa:
        #    primero la composicion de 2-6 paneles, que es la del NMNH y se
        #    comprueba MIRANDO la imagen; solo si no hay, la lamina de decenas
        #    de figuras, que se acepta por lo que dice su pie. El pie es prueba
        #    mas debil y ademas obliga a recortar el grupo de vistas del taxon,
        #    asi que no se prefiere pudiendo evitarla.
        unica = None
        for c in opciones:
            med_c = medidos.get("cand:" + c["url_imagen"]) or {}
            n = med_c.get("paneles")
            if med_c.get("sin_fondo") or n is None:
                continue
            if not pertenece_al_genero(c, g, tax)[0]:
                continue
            if req <= n <= 6:
                unica = (c, n, f"{n} paneles distintos en la figura", "imagen")
                break
        if unica is None:
            for c in opciones:
                med_c = medidos.get("cand:" + c["url_imagen"]) or {}
                if not pertenece_al_genero(c, g, tax)[0]:
                    continue
                vistas_txt, serie = senales_texto(c)
                ver, motivo = veredicto(med_c, vistas_txt, serie, req)
                if ver == "suficiente":
                    unica = (c, med_c.get("paneles"), motivo, "pie de figura")
                    break
        if unica:
            c, n, motivo, prueba = unica
            plan[g] = {"accion": "sustituir", "clase": clase,
                       "vistas_requeridas": req, "sustituye_a": actual,
                       "paneles": [_resumen_panel(c, n, "a")],
                       "prueba_vistas": prueba, "motivo": motivo}
            print(f"  [{i}/{len(malos)}] {g:<22} sustituir  <- {c['fuente']}"
                  f" ({n} paneles, prueba: {prueba})")
            continue

        # 2) componer: se acumulan imagenes distintas hasta reunir las vistas.
        #    Se prefiere la misma especie, para que la figura ilustre un solo
        #    taxon; si no alcanza, se completa con otra especie del genero y
        #    queda anotado, porque el pie de figura tiene que decirlo.
        actual_cand = next((c for c in por_genero.get(g, [])
                            if c["url_imagen"] == actual), None)
        especie_ref = (actual_cand or {}).get("especie") or ""
        #    Un panel solo suma si es OTRA fotografia. El NMNH publica la misma
        #    imagen en iDigBio y en el Smithsonian, con URL distinta y hasta
        #    resolucion distinta: juntarlas daria una figura con la misma vista
        #    dos veces, que es exactamente el defecto que se venia a corregir.
        #    Se comprueba por huella perceptual, como en el PASO 13.
        acumulado, firmas = [], []

        def distinta(c):
            h = huella(c["url_imagen"], g)
            if h is None:
                return True, None        # sin miniatura no se puede afirmar copia
            for h0 in firmas:
                if _distancia(h, h0) <= UMBRAL_COPIA:
                    return False, h
            return True, h

        vistas = 0
        if actual_cand is not None:
            n0 = paneles_de(actual_cand)
            n0 = 1 if n0 is None else max(1, n0)
            acumulado.append((actual_cand, n0))
            vistas += n0
            h0 = huella(actual_cand["url_imagen"], g)
            if h0 is not None:
                firmas.append(h0)
        # Orden de preferencia: mismo EJEMPLAR primero (casi con seguridad otra
        # orientacion del mismo individuo), luego misma especie, luego el resto.
        cat_ref = catalogo(actual_cand) if actual_cand is not None else ""

        def prioridad(c):
            mismo_ejemplar = bool(cat_ref) and catalogo(c) == cat_ref
            misma_especie = (c.get("especie") or "") == especie_ref
            return (0 if mismo_ejemplar else (1 if misma_especie else 2),
                    clave_orden(c))

        for c in sorted(opciones, key=prioridad):
            if vistas >= req:
                break
            n = paneles_de(c)
            if n is None or n < 1:
                continue
            if not pertenece_al_genero(c, g, tax)[0]:
                continue
            ok, h = distinta(c)
            if not ok:
                continue
            acumulado.append((c, n))
            vistas += n
            if h is not None:
                firmas.append(h)
        if vistas >= req and len(acumulado) > 1:
            etiquetas = "abcdefg"
            plan[g] = {
                "accion": "componer", "clase": clase, "vistas_requeridas": req,
                "vistas_reunidas": vistas, "sustituye_a": actual,
                "paneles": [_resumen_panel(c, n, etiquetas[j])
                            for j, (c, n) in enumerate(acumulado)],
                "especies_mezcladas": len({(c.get("especie") or "")
                                           for c, _ in acumulado}) > 1,
                "motivo": (f"ninguna imagen sola reúne {req} vistas; se compone "
                           f"con {len(acumulado)} imágenes ({vistas} paneles)")}
            print(f"  [{i}/{len(malos)}] {g:<22} componer   "
                  f"{len(acumulado)} paneles / {vistas} vistas")
            continue

        # 2b) El genero manda sobre las vistas. Si la fila se rehace porque su
        #     ejemplar es de otro taxon, cualquier imagen CORRECTA del genero es
        #     preferible a la que hay, tenga las vistas que tenga: una figura del
        #     taxon equivocado no ilustra nada aunque traiga tres caras.
        if fila.get("por_genero") == "sí":
            mejor = next((c for c in sorted(opciones, key=clave_orden)
                          if pertenece_al_genero(c, g, tax)[0]), None)
            if mejor is not None:
                n = paneles_de(mejor)
                plan[g] = {"accion": "sustituir", "clase": clase,
                           "vistas_requeridas": req, "sustituye_a": actual,
                           "paneles": [_resumen_panel(mejor, n, "a")],
                           "prueba_vistas": "imagen", "por_genero": True,
                           "motivo": (f"el ejemplar anterior no era del género; se "
                                      f"toma el mejor que sí lo es ({n} paneles "
                                      f"para {req} vistas necesarias)")}
                print(f"  [{i}/{len(malos)}] {g:<22} sustituir POR GÉNERO "
                      f"<- {mejor['fuente']} ({n} paneles)")
                continue
            plan[g] = {"accion": "sin_imagen_del_genero", "clase": clase,
                       "vistas_requeridas": req, "sustituye_a": actual,
                       "paneles": [], "motivo":
                       (f"ninguna de las {len(opciones)} imágenes libres de este "
                        f"género retrata un ejemplar que WoRMS sitúe hoy en él")}
            print(f"  [{i}/{len(malos)}] {g:<22} SIN IMAGEN DEL GÉNERO")
            continue

        # 3) sin remedio
        if clase == "rectilineo":
            plan[g] = {"accion": "aceptar_una_vista", "clase": clase,
                       "vistas_requeridas": req, "sustituye_a": actual,
                       "paneles": [], "motivo":
                       (f"no hay ninguna imagen libre con {req} vistas "
                        f"({len(opciones)} alternativas revisadas); en una forma "
                        f"rectilínea la abertura terminal se aprecia en la vista "
                        f"lateral, así que se conserva y se declara")}
            print(f"  [{i}/{len(malos)}] {g:<22} 1 vista (rectilíneo, aceptado)")
        else:
            plan[g] = {"accion": "sin_remedio", "clase": clase,
                       "vistas_requeridas": req, "sustituye_a": actual,
                       "paneles": [], "motivo":
                       (f"no hay material libre para reunir {req} vistas: "
                        f"{len(opciones)} alternativas revisadas")}
            print(f"  [{i}/{len(malos)}] {g:<22} SIN REMEDIO "
                  f"({len(opciones)} alternativas)")
    guardar_paneles(medidos)

    os.makedirs(DIR, exist_ok=True)
    with open(RUTA_PREF, "w", encoding="utf-8") as fh:
        json.dump({"_nota": "Plan de corrección de vistas. Lo aplica el "
                            "PASO 21 sobre elegidos.json.",
                   "_fecha": U.ahora_iso(), "plan": plan}, fh, indent=1,
                  ensure_ascii=False)
    cuenta = collections.Counter(v["accion"] for v in plan.values())
    print(f"\n{'=' * 74}")
    for k, v in cuenta.most_common():
        print(f"  {k:<20} {v}")
    sin = [g for g, v in plan.items() if v["accion"] == "sin_remedio"]
    if sin:
        print("\nSin remedio: " + ", ".join(sin))
    print(f"\nEscrito: {RUTA_PREF}")
    print("=" * 74)


# Numero de catalogo tal como lo escriben las fichas del NMNH:
#   'USNM MO 687467'   'MO 687466'   'CC56640'   'USNM PAL 418614'
# El prefijo de institucion es opcional y NO forma parte de la clave: la misma
# concha aparece unas veces con el y otras sin el.
RE_CATALOGO = re.compile(
    r"\b(?:USNM|NMNH|YPM|MCZ|BMNH|NHMUK|PRI|UF|ANSP)?\s*"
    r"\b(MO|CC|PAL|PR|FF|IZ|EO|IN)\s*-?\s*(\d{3,})\b", re.I)


def catalogo(c):
    """Numero de catalogo del ejemplar, si la ficha lo trae.

    Es la mejor pista de que dos fotografias son del MISMO especimen, y por
    tanto de que se tomaron en orientaciones distintas: asi es como el museo
    fotografia una concha (espiral, umbilical, periferia). Dos especies
    distintas del mismo genero pueden estar las dos de canto y no aportar mas
    que una.
    """
    m = RE_CATALOGO.search(" ".join(str(c.get(k) or "")
                                    for k in ("titulo", "descripcion")))
    return f"{m.group(1)} {m.group(2)}".upper() if m else ""



def generos_validos(genero, tax):
    fila = (tax or {}).get(genero) or {}
    nombres = {genero, (fila.get("nombre_valido") or "").strip()}
    for a in (fila.get("alias") or "").split("|"):
        nombres.add(a.strip())
    return {n for n in nombres if n}


# Paginas que NO pueden acreditar la licencia a un lector. El ark del
# Smithsonian redirige al buscador de colecciones del NMNH, que no la declara,
# y su copia archivada tampoco: se comprobo sobre las siete que quedaban. Una
# imagen cuya unica pagina sea esta no puede entrar en el entregable, ni como
# principal ni como panel.
PAGINAS_SIN_LICENCIA = ("n2t.net/ark:",)


def pagina_acredita_licencia(c):
    url = str(c.get("url_pagina") or "")
    if not url.startswith("http"):
        return False
    return not any(m in url for m in PAGINAS_SIN_LICENCIA)


def pertenece_al_genero(c, genero, tax):
    """¿El ejemplar es del genero buscado, segun WoRMS?

    No basta con que la etiqueta empiece por el nombre del genero ni con
    descartar la que no lo haga: la ficha de museo conserva la combinacion
    original y muchas son recombinaciones legitimas. Lo que decide es donde
    situa WoRMS ese binomio HOY.

    Sin esta comprobacion se colaron dos errores que detecto el autor:
    Cibicidoides quedo ilustrado con «Cibicides floridana var. compressa»
    (vigente Cibicides floridanus, que WoRMS mantiene en Cibicides) y
    Cibicides con «Cibicides concentricus» (vigente Hanzawaia concentrica).
    Ambos entraron por la via de SUSTITUCION, que no pasaba por ningun
    control taxonomico.
    """
    from paso15_coherencia_taxonomica import binomio, genero_valido_de
    nombres = {n.lower() for n in generos_validos(genero, tax)}
    # Se juzga el nombre que se ENTREGA, no el mejor que se pueda encontrar en
    # el registro. binomio() rastrea titulo, especie y descripcion y prefiere el
    # que ya es del genero, asi que daba por buenas fichas cuya celda «Especie»
    # acababa mostrando otra cosa (Eponidella entregaba «Paranonion
    # venezuelanum» y aun asi pasaba el filtro).
    entregado = str(c.get("especie_vigente") or c.get("especie") or "").strip()
    m = re.match(r"([A-Z][a-z]{2,})\s+([a-z][a-z\-]{2,})", entregado)
    binom = f"{m.group(1)} {m.group(2)}" if m else binomio(c, nombres)
    if not binom:
        return False, "la ficha no trae un binomio que resolver"
    etiqueta_propia = binom.split(" ")[0].lower() in nombres
    gen_actual, estado, valido = genero_valido_de(binom, genero)
    if estado == "otro_phylum":
        # El binomio existe en WoRMS pero no como foraminifero. Hay que
        # rechazarlo AQUI y no dejarlo caer al final: la ultima rama admite el
        # nombre cuando la etiqueta empieza por el genero de la lista, y con un
        # homonimo de otro grupo eso se cumple siempre (el alga Saccorhiza
        # polyschides «empieza por Saccorhiza»).
        return False, (f"«{binom}» no es un foraminífero: WoRMS lo sitúa en "
                       f"otro filo (género homónimo)")
    if not gen_actual:
        # Terminacion del epiteto en -i / -ii. Las fichas de museo escriben
        # 'Biloculina milletti' y WoRMS registra 'Biloculina millettii'; es la
        # misma especie y sin esta variante el taxon queda por resolver. Solo
        # se toca la terminacion, no el radical: no es busqueda difusa.
        gen_, esp_ = (binom.split(" ", 1) + [""])[:2]
        alternativas = ([esp_[:-2] + "i"] if esp_.endswith("ii")
                        else ([esp_ + "i"] if esp_.endswith("i") else []))
        for alt in alternativas:
            gen_actual, estado, valido = genero_valido_de(f"{gen_} {alt}", genero)
            if gen_actual:
                binom = f"{gen_} {alt}"
                break

    # Criterio del autor: «el género es la primera palabra del binomio o
    # trinomio». Se cumple de dos maneras, y las dos valen porque en ambas el
    # nombre que se entrega empieza por el género de la fila:
    #   a) la etiqueta ya lo lleva            -> se entrega la etiqueta
    #   b) WoRMS recombina el taxon en el     -> se entrega la combinacion
    #                                            vigente (Truncatulina lobatula
    #                                            -> Lobatula lobatula)
    if gen_actual:
        # WoRMS conoce el taxon: manda el NOMBRE ACEPTADO, y su genero tiene que
        # ser EXACTAMENTE el de la lista. No vale un genero sinonimo: el nombre
        # que se entrega debe empezar por el genero de la fila, y con un
        # sinonimo la celda acabaria mostrando otro (Nummulopyrgo entregando
        # «Pseudopyrgo millettii»). Las recombinaciones que caen dentro del
        # genero de la lista si valen: Truncatulina lobatula -> Lobatula
        # lobatula empieza por Lobatula.
        if gen_actual.lower() == genero.lower():
            return True, ("" if etiqueta_propia
                          else f"recombinada: «{binom}» -> {valido}")
        if gen_actual.lower() in nombres:
            return False, (f"«{binom}» queda en {gen_actual}, sinónimo de "
                           f"{genero}: el nombre entregado no empezaría por "
                           f"{genero}")
        return False, (f"«{binom}» no es especie aceptada de {genero}: "
                       f"su nombre vigente es {valido} ({gen_actual})")
    # WoRMS no tiene el taxon. Buena parte de la literatura de Cushman y
    # Bermudez y las formas fosiles quedan fuera de su ambito, y el emparejador
    # difuso tampoco los encuentra (HTTP 204). No se puede certificar que el
    # nombre este aceptado, pero tampoco consta que no lo este: se admite solo
    # si la etiqueta ya es del genero, y queda marcado como no verificable.
    if binom.split(" ")[0].lower() == genero.lower():
        return True, f"WoRMS no tiene «{binom}»; aceptación no verificable"
    return False, f"WoRMS no reconoce «{binom}» y la etiqueta no es de {genero}"


def etiqueta_de_otro_genero(c, genero, tax):
    """¿La etiqueta del ejemplar apunta a OTRO genero?

    Para la imagen principal esta pregunta la resuelve el PASO 15 contra WoRMS,
    porque una etiqueta de otro genero puede ser una recombinacion legitima. Un
    panel no pasa por ahi, asi que aqui se aplica el criterio conservador: si la
    etiqueta no cae dentro del genero ni de sus sinonimos, no se mete en la
    figura. Caso real: Rotaliammina llevaba un panel etiquetado
    'Tiphotrocha concava', que es otro genero.
    """
    texto = str(c.get("especie") or c.get("titulo") or "").strip()
    if not texto:
        return True                      # sin etiqueta no se puede afirmar nada
    return texto.split()[0] not in generos_validos(genero, tax)


def huella(url, genero=None):
    """Huella perceptual de la miniatura ya descargada, o None si no hay.

    Se reutiliza el dHash del PASO 13 en vez de inventar otra medida: es el
    mismo problema (¿son dos imágenes la MISMA fotografía?) y conviene que la
    respuesta sea la misma en todo el proyecto.
    """
    rutas = [os.path.join(MIN_CAND, _slug(url) + ".jpg")]
    if genero:
        rutas.append(os.path.join(MIN_ELEG, f"{genero}.jpg"))
    for r in rutas:
        if os.path.exists(r):
            try:
                return _dhash(r)
            except Exception:
                continue
    return None


def _resumen_panel(c, n, etiqueta):
    """Lo que hay que saber de un panel para documentarlo como imagen propia."""
    return {"etiqueta": etiqueta, "url_imagen": c.get("url_imagen", ""),
            "url_pagina": c.get("url_pagina", ""), "fuente": c.get("fuente", ""),
            "institucion": c.get("institucion", ""),
            "especie": c.get("especie", ""), "titulo": c.get("titulo", ""),
            "autor": c.get("autor", ""), "lic_id": c.get("lic_id", ""),
            "lic_url": c.get("lic_url", ""), "nivel": c.get("nivel"),
            "requiere_atribucion": c.get("requiere_atribucion"),
            "paneles_detectados": n}


def _slug(url):
    import hashlib
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:20]


def main():
    orden = sys.argv[1] if len(sys.argv) > 1 else "medir"
    if orden == "medir":
        medir()
    elif orden == "candidatas":
        candidatas()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
