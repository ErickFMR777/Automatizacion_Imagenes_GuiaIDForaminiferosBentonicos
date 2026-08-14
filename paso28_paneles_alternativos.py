# -*- coding: utf-8 -*-
"""PASO 28 - Hasta cinco imagenes por genero, para poder elegir.

Peticion del autor: «la idea es que de cada genero tengamos al menos 4 o 5
imagenes para elegir (a, b, c, d, e), en las que se pueda». El destino de estas
imagenes es un trabajo posterior de ilustracion, y ahi la mejor representacion
visual de un genero se decide mirando, no leyendo metadatos. Tener varias
opciones ya verificadas evita que esa eleccion quede limitada a la unica foto
que el proceso automatico puso primera.

Lo que este paso NO hace: cambiar la imagen principal de ninguna fila, tocar el
orden ya curado ni alterar el estado de vistas. Solo AÑADE opciones hasta
completar cinco por genero.

Composicion y alternativa no son lo mismo, y se distinguen:

  rol = "composicion"   paneles del PASO 21. Se publican JUNTOS para reunir las
                        vistas que pide la morfologia, asi que hay que
                        acreditarlos todos en el pie de figura.
  rol = "alternativa"   opciones de las que se publicara UNA. Cada una lleva su
                        atribucion propia por si es la elegida, pero no entran
                        en el bloque de atribucion de la figura compuesta:
                        acreditar una foto que no se publica seria falso.

Cada opcion pasa exactamente la misma bateria que cualquier otra imagen del
entregable, en orden de coste creciente para no gastar red en lo que ya se cae
por un filtro local:

   1. licencia libre segun el clasificador (ND rechazado: recortar es derivar)
   2. no excluida a ojo, ni de fuente excluida, ni ya usada en otra fila
   3. la pagina de la ficha puede acreditar la licencia a un lector
      (el ark del Smithsonian redirige a un buscador que no la declara)
   4. la licencia acompana a ESA figura dentro de la respuesta cruda   (PASO 17)
   5. el ejemplar es del genero, con nombre aceptado en WoRMS   (PASO 20/24)
   6. el enlace de imagen responde y devuelve una imagen                (PASO 5)
   7. es una FOTOGRAFIA DISTINTA de las que ya tiene el genero  (dHash, PASO 13)
   8. la licencia se LEE en la pagina que se entrega             (PASO 18/26)

El punto 7 no es teorico: el NMNH publica la misma fotografia en iDigBio y en
el Smithsonian con URL distinta, y sin la huella perceptual el genero acabaria
con cinco «opciones» que son la misma imagen repetida (paso en 26 de 76 pares).

El punto 8 admite la copia archivada verificada cuando el servidor responde con
un interstitial de comprobacion de navegador (Zenodo, HTTP 200 y ~580 bytes).
Aqui NO se pide archivado nuevo: si no hay copia previa que muestre la
licencia, la candidata se descarta y se prueba la siguiente. Hay material de
sobra, y esperar a la Wayback Machine por cientos de fichas no compensa.

Lo que queda pendiente y se dice: estas opciones estan verificadas
documentalmente, no revisadas a ojo. La revision visual (PASO 12) es la que
descarta laminas de ultraestructura de pared, portaobjetos y fotos de
asociacion, que ninguna comprobacion de metadatos detecta.

  python paso28_paneles_alternativos.py            busca y simula
  python paso28_paneles_alternativos.py --aplicar  escribe elegidos.json

Es reanudable: el veredicto de cada URL examinada queda en
salidas/paneles_alternativos_veredictos.json y no se vuelve a comprobar.
"""
import collections
import csv
import json
import os
import sys

import requests

import forams_util as U
import licencias
from paso4_cosecha import cargar_candidatos, clave_orden
from paso5_consolidar import guardar_evidencia, url_viva
from paso5c_capturar import es_reto_antibot
from paso10_interventoria import patron_licencia
from paso17_licencia_por_figura import VERIFICADORES
from paso18_licencia_visible import declara
from paso20_vistas import (MIN_CAND, UMBRAL_COPIA, _bajar_y_medir, _slug,
                           huella, leer_taxonomia, pagina_acredita_licencia,
                           pertenece_al_genero)
from paso22_verificar_paneles import crudo_como_respuesta
from paso26_pagina_licencia import _declara as declara_en_copia
from paso26_pagina_licencia import _snapshot_existente

RUTA_ELEGIDOS = os.path.join(U.SALIDAS, "elegidos.json")
RUTA = os.path.join(U.SALIDAS, "paneles_alternativos.csv")
RUTA_VEREDICTOS = os.path.join(U.SALIDAS, "paneles_alternativos_veredictos.json")

ETIQUETAS = "abcde"
OBJETIVO = 5

# Tope de candidatas examinadas por genero. Sin el, un genero con doscientas
# fichas de la misma coleccion consume la sesion entera comprobando en WoRMS
# binomios que ya se sabe que no valen. Con cuarenta se llega de sobra a cinco
# cuando hay material, y cuando no lo hay se nota igual.
MAX_EXAMINAR = 40

# Claves que describen la FILA, no la imagen. Al convertir la imagen principal
# en el panel «a» hay que dejarlas fuera: un panel no tiene estado de vistas ni
# lista de paneles propia.
_CLAVES_DE_FILA = ("paneles", "vistas_requeridas", "vistas_clase",
                   "vistas_estado", "vistas_reunidas", "vistas_paneles",
                   "vistas_prueba", "nota_vistas")

_ses = requests.Session()
_ses.headers.update({"User-Agent": U.UA})


def _contexto():
    ruta = os.path.join(U.BASE, "exclusiones_visuales.json")
    excl, fuera = set(), set()
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as fh:
            d = json.load(fh)
        excl = set((d.get("por_url") or {}).keys())
        fuera = set((d.get("fuentes_excluidas") or {}).keys())
    verificadas = {}
    rv = os.path.join(U.SALIDAS, "urls_verificadas.json")
    if os.path.exists(rv):
        with open(rv, encoding="utf-8") as fh:
            verificadas = json.load(fh)
    return excl, fuera, verificadas


def cargar_veredictos():
    if os.path.exists(RUTA_VEREDICTOS):
        try:
            with open(RUTA_VEREDICTOS, encoding="utf-8") as fh:
                return json.load(fh)
        except ValueError:
            pass
    return {}


def guardar_veredictos(d):
    tmp = RUTA_VEREDICTOS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=1, ensure_ascii=False)
    os.replace(tmp, RUTA_VEREDICTOS)


def panel_desde_fila(c):
    """La imagen principal, vista como el panel «a».

    Se copia entera menos las claves que describen la fila: el panel «a» tiene
    que seguir siendo, campo por campo, la misma imagen que las columnas D y E,
    porque todo paso que lea solo el nivel superior sigue leyendo esa.
    """
    p = {k: v for k, v in c.items() if k not in _CLAVES_DE_FILA}
    p["etiqueta"] = "a"
    p["rol"] = "principal"
    return p


def licencia_libre(c):
    est = licencias.clasificar(c.get("lic_texto") or c.get("lic_id") or "")["estado"]
    return est == "libre", est


def licencia_ligada(c):
    """La licencia ampara a ESA figura dentro de la respuesta cruda."""
    fn = VERIFICADORES.get(c.get("fuente"))
    if fn is None:
        return False, f"sin verificador para {c.get('fuente')}"
    crudo = crudo_como_respuesta(c)
    if crudo is None:
        return False, "no conserva su respuesta cruda"
    try:
        res, det = fn(c, json.dumps(crudo, ensure_ascii=False))
    except Exception as exc:
        return False, f"error al verificar: {type(exc).__name__}"
    if res is True or res == "articulo":
        return True, det
    return False, det or "la licencia no acompaña a esta figura"


def pagina_con_licencia(c):
    """(url_donde_se_lee, via) o (None, motivo).

    Un editor tiene que poder abrir un enlace y ver la licencia. Si la ficha la
    muestra, es esa. Si el servidor devuelve el interstitial de comprobacion de
    navegador, se acepta la copia archivada YA EXISTENTE en la que se compruebe
    que aparece; no se pide archivado nuevo porque hay candidatas de sobra y
    esperar a Save Page Now por cada una no compensa.
    """
    url = c.get("url_pagina") or ""
    pat = patron_licencia(c.get("lic_id") or "")
    if not pat:
        return None, f"licencia no reconocida: {c.get('lic_id')}"
    try:
        r = _ses.get(url, timeout=60)
    except requests.RequestException:
        return None, "fallo_red"
    if r.status_code != 200:
        return None, f"la página responde HTTP {r.status_code}"
    if es_reto_antibot(r.text):
        snap = _snapshot_existente(url)
        if not snap:
            return None, "interstitial anti-bot y sin copia archivada previa"
        try:
            rs = _ses.get(snap, timeout=90)
        except requests.RequestException:
            return None, "fallo_red"
        if rs.status_code == 200 and declara_en_copia(rs.text, pat):
            return snap, "copia archivada"
        return None, "la copia archivada tampoco muestra la licencia"
    ok, _det = declara(r.text, pat, url)
    if ok:
        return url, "ficha del repositorio"
    return None, "la licencia no se lee en la página"


def _huella(url):
    """Huella perceptual de ESA url, descargando la miniatura si aun no esta.

    Se pide la derivada pequeña, no el maestro: para saber si dos fotos son la
    misma no hace falta el TIFF de decenas de megabytes.

    Nunca se indexa por genero. La miniatura de `revision_visual/miniaturas`
    lleva el nombre del genero y sobrevive a un cambio de imagen, de modo que
    usarla aqui compararia contra la fotografia ANTIGUA y daria por distinta
    una copia de la actual. Solo el indice por sha1(url) responde a la pregunta
    que se esta haciendo.
    """
    h = huella(url)
    if h is not None:
        return h
    os.makedirs(MIN_CAND, exist_ok=True)
    _bajar_y_medir(_slug(url), url, MIN_CAND)
    return huella(url)


def distinta_de(url, huellas):
    """¿Es otra fotografia, o la misma servida por otro portal?"""
    h = _huella(url)
    if h is None:
        return False, "no se pudo obtener la imagen para comparar"
    for otra, ref in huellas:
        if ref is None:
            continue
        d = bin(h ^ ref).count("1")
        if d <= UMBRAL_COPIA:
            return False, f"es la misma fotografía que {otra} (distancia {d})"
    return True, ""


def evaluar(c, genero, tax, huellas):
    """Bateria completa sobre una candidata. (True, via) o (False, motivo)."""
    ok, est = licencia_libre(c)
    if not ok:
        return False, f"licencia {est}"
    if not pagina_acredita_licencia(c):
        return False, "su única página no puede acreditar la licencia"
    ok, det = licencia_ligada(c)
    if not ok:
        return False, det
    ok, det = pertenece_al_genero(c, genero, tax)
    if not ok:
        return False, f"taxón: {det}"
    if not url_viva(c["url_imagen"]):
        return False, "el enlace de la imagen no responde o no es imagen"
    ok, det = distinta_de(c["url_imagen"], huellas)
    if not ok:
        return False, det
    pag, via = pagina_con_licencia(c)
    if not pag:
        return False, via
    return True, (pag, via)


def mosaicos():
    """Mosaicos de contacto de las alternativas, para revisarlas a ojo.

    La verificacion documental no ve lo que es la fotografia. Las laminas de
    ultraestructura de pared (escalas de 1 um), los portaobjetos y las fotos de
    asociacion pasan todos los filtros de licencia y taxon, y solo se caen al
    mirarlas: asi apareceron los siete defectos de la revision anterior. Se
    reutilizan las miniaturas que ya bajo el calculo de huellas, indexadas por
    sha1(url) y NUNCA por genero, para no acabar mirando la imagen que la fila
    tenia antes.
    """
    from paso12_revision_visual import POR_MOSAICO, _mosaico
    with open(RUTA_ELEGIDOS, encoding="utf-8") as fh:
        elegidos = json.load(fh)
    dir_m = os.path.join(U.SALIDAS, "revision_visual", "alternativas")
    os.makedirs(dir_m, exist_ok=True)

    items, etiquetas, faltan = [], {}, 0
    for g, c in sorted(elegidos.items()):
        for p in (c or {}).get("paneles") or []:
            if p.get("rol") != "alternativa":
                continue
            url = p.get("url_imagen") or ""
            ruta = os.path.join(MIN_CAND, _slug(url) + ".jpg")
            if not os.path.exists(ruta):
                _bajar_y_medir(_slug(url), url, MIN_CAND)
            if not os.path.exists(ruta):
                faltan += 1
                continue
            clave = f"{g}__{p['etiqueta']}"
            items.append((clave, ruta))
            etiquetas[clave] = (f"{g} {p['etiqueta']} · "
                                f"{str(p.get('especie') or p.get('titulo') or '?')[:26]}")

    hechos = []
    for i in range(0, len(items), POR_MOSAICO):
        ruta = os.path.join(dir_m, f"alt_{i // POR_MOSAICO + 1:03d}.png")
        _mosaico(items[i:i + POR_MOSAICO], ruta, etiquetas)
        hechos.append(ruta)
    print(f"{len(items)} alternativas en {len(hechos)} mosaicos -> {dir_m}")
    if faltan:
        print(f"  {faltan} sin miniatura descargable")
    return hechos


def podar(aplicar):
    """Retira las opciones que no superan la revision visual o la licencia.

    Dos motivos, y los dos exigen mirar algo que la cosecha no mira:

      exclusion visual  la fotografia no sirve aunque la ficha sea impecable.
                        En esta tanda: dos homonimos de otro reino (el alga
                        Saccorhiza polyschides y el cactus Stetsonia coryne, con
                        su mapa de distribucion y su collage de plantas), laminas
                        de ultraestructura de pared, bandejas de lote, fichas de
                        coleccion, un mapa mundial, un cuadro bioestratigrafico,
                        un espectro Raman y una imagen enteramente negra.

      sin licencia      el requisito del autor es poder VER la licencia de cada
        legible         foto. Se intenta antes la copia archivada verificada,
                        que es como se resolvieron las fichas de Zenodo, y solo
                        si tampoco ahi aparece se retira la opcion.

    Las alternativas se retiran; los paneles de composicion y la imagen
    principal NO: esos no son prescindibles y su carencia se documenta, que es
    lo que ya hacia el PASO 26. Al final se reetiquetan en orden (a, b, c...)
    para que no queden huecos en las columnas del entregable.
    """
    from paso26_pagina_licencia import prueba_visible
    with open(RUTA_ELEGIDOS, encoding="utf-8") as fh:
        elegidos = json.load(fh)
    excl, _fuera, _ver = _contexto()

    sin_licencia = set()
    ruta = os.path.join(U.SALIDAS, "paneles_verificacion.csv")
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                if r.get("licencia_visible_en_pagina") != "visible":
                    sin_licencia.add((r["genero"], r["panel"]))

    quitados, rescatados, quedan_sin, resinc = [], [], [], []
    for g, c in sorted(elegidos.items()):
        paneles = c.get("paneles") if c else None
        if not paneles:
            continue
        # El panel «a» tiene que ser la imagen principal campo por campo. Se
        # desincroniza cuando otro paso cambia el enlace de la fila y no toca
        # la lista de paneles: Bolivinella y Candeina conservaban en su «a» el
        # ark del Smithsonian anterior al traslado a iDigBio del PASO 18e, de
        # modo que la hoja «Paneles» daba una pagina que no acredita la
        # licencia mientras la fila daba la buena. Es el mismo desfase que el
        # PASO 18c corrige en la evidencia, aplicado aqui.
        for p in paneles:
            if p.get("etiqueta") != "a":
                continue
            if any((p.get(k) or "") != (c.get(k) or "")
                   for k in ("url_imagen", "url_pagina", "lic_id", "fuente")):
                resinc.append((g, str(p.get("url_pagina"))[:46]))
                p.clear()
                p.update(panel_desde_fila(c))
        nuevos = []
        for p in paneles:
            alt = p.get("rol") == "alternativa"
            if p.get("url_imagen") in excl:
                if alt:
                    quitados.append((g, p.get("etiqueta"), "excluida a ojo"))
                    continue
                quedan_sin.append((g, p.get("etiqueta"), "excluida a ojo pero "
                                   "NO es alternativa: revisar a mano"))
            elif (g, p.get("etiqueta")) in sin_licencia:
                # ya lleva prueba archivada de una pasada anterior
                if p.get("pagina_licencia_alterna"):
                    nuevos.append(p)
                    continue
                snap, via = prueba_visible(p.get("url_pagina", ""),
                                           p.get("lic_id", ""))
                if snap:
                    p["pagina_licencia_alterna"] = snap
                    p["pagina_licencia_via"] = via
                    p["licencia_2a_pagina"] = snap
                    p["licencia_2a_nota"] = (
                        "copia archivada de la ficha, donde se lee la licencia "
                        "(el repositorio sirve un interstitial al cliente "
                        "automatizado)")
                    rescatados.append((g, p.get("etiqueta"), via))
                elif alt:
                    quitados.append((g, p.get("etiqueta"),
                                     "sin página donde se lea la licencia"))
                    continue
                else:
                    quedan_sin.append((g, p.get("etiqueta"), via))
            nuevos.append(p)
        for i, p in enumerate(nuevos):
            p["etiqueta"] = ETIQUETAS[i] if i < len(ETIQUETAS) else str(i)
        # una lista de un solo panel es la imagen principal y nada mas: se
        # borra para que la fila no figure como compuesta sin serlo
        c["paneles"] = nuevos if len(nuevos) > 1 else []
        if not c["paneles"]:
            c.pop("paneles", None)

    if aplicar:
        tmp = RUTA_ELEGIDOS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(elegidos, fh, indent=1, ensure_ascii=False, default=str)
        os.replace(tmp, RUTA_ELEGIDOS)

    # los generos sin imagen valen None: cuentan 0, no revientan el recuento
    hist = collections.Counter(len((c or {}).get("paneles") or []) or (1 if c else 0)
                               for c in elegidos.values())
    print("=" * 74)
    if resinc:
        print(f"Paneles «a» resincronizados con su fila: {len(resinc)}")
        for g, u in resinc:
            print(f"  {g:<22} llevaba {u}")
        print()
    print(f"Opciones retiradas : {len(quitados)}")
    for g, e, m in quitados:
        print(f"  {g:<22} {e}  {m}")
    print(f"\nRescatadas con copia archivada verificada: {len(rescatados)}")
    for g, e, v in rescatados:
        print(f"  {g:<22} {e}  {v}")
    if quedan_sin:
        print(f"\nSIN prueba de licencia y NO retirables ({len(quedan_sin)}):")
        for g, e, m in quedan_sin:
            print(f"  {g:<22} {e}  {m}")
    print("\nImágenes por género tras la poda:")
    for k in sorted(hist, reverse=True):
        print(f"  {k}: {hist[k]}")
    print("=" * 74)
    if not aplicar:
        print("SIMULACIÓN. Para escribir: "
              "python paso28_paneles_alternativos.py podar --aplicar")


def main():
    if "mosaicos" in sys.argv:
        mosaicos()
        return
    if "podar" in sys.argv:
        podar("--aplicar" in sys.argv)
        return
    aplicar = "--aplicar" in sys.argv
    U.asegurar_dirs()
    with open(RUTA_ELEGIDOS, encoding="utf-8") as fh:
        elegidos = json.load(fh)
    tax = leer_taxonomia()
    excl, fuera, verificadas = _contexto()
    veredictos = cargar_veredictos()

    por = collections.defaultdict(list)
    for c in cargar_candidatos():
        if c.get("estado_final") == "aceptada" and c.get("url_imagen"):
            por[c["genero"]].append(c)
    for g in por:
        por[g].sort(key=clave_orden)

    # URLs comprometidas en cualquier fila: principal o panel. La unicidad se
    # mantiene sobre el conjunto ampliado, igual que hizo el PASO 21.
    usadas = {}
    for g, c in elegidos.items():
        if not c:
            continue
        usadas[c.get("url_imagen")] = g
        for p in c.get("paneles") or []:
            usadas.setdefault(p.get("url_imagen"), g)

    con_img = sorted(g for g, c in elegidos.items() if c)
    filas, resumen, motivos = [], collections.Counter(), collections.Counter()
    nuevos_por_genero = {}

    for i, g in enumerate(con_img, 1):
        c = elegidos[g]
        paneles = [dict(p) for p in (c.get("paneles") or [])]
        for p in paneles:
            p.setdefault("rol", "composicion")
        if not paneles:
            paneles = [panel_desde_fila(c)]
        faltan = OBJETIVO - len(paneles)
        if faltan <= 0:
            resumen["ya_completo"] += 1
            continue

        huellas = [(p.get("etiqueta"), _huella(p["url_imagen"]))
                   for p in paneles]
        nuevos, examinadas = [], 0
        for cand in por.get(g, []):
            if len(nuevos) >= faltan or examinadas >= MAX_EXAMINAR:
                break
            u = cand["url_imagen"]
            duenio = usadas.get(u)
            if duenio is not None and duenio != g:
                continue
            if duenio == g:
                continue                       # ya es la principal o un panel
            if u in excl or cand.get("fuente") in fuera:
                continue
            if not verificadas.get(u, True):
                continue
            # Veredicto ya emitido para esta URL y este genero: no se repite la
            # comprobacion. Se exceptua el fallo de red, que no dice nada sobre
            # la candidata (tratarlo como rechazo inventaria huecos, que es el
            # mismo error que get_json() evita distinguiendo vacio de fallo).
            previo = veredictos.get(u)
            if previo and previo.get("genero") == g and \
                    previo.get("motivo") != "fallo_red":
                if not previo.get("ok"):
                    motivos[previo["motivo"][:52]] += 1
                    continue
                if previo.get("pagina"):
                    ok, res = True, (previo["pagina"], previo["motivo"])
                else:
                    ok, res = evaluar(cand, g, tax, huellas)
            else:
                examinadas += 1
                ok, res = evaluar(cand, g, tax, huellas)
            if not ok:
                veredictos[u] = {"ok": False, "motivo": res, "genero": g}
                motivos[res[:52]] += 1
                filas.append({"genero": g, "etiqueta": "", "estado": "descartada",
                              "motivo": res, "fuente": cand.get("fuente", ""),
                              "licencia": cand.get("lic_id", ""),
                              "especie": cand.get("especie", ""),
                              "url_imagen": u,
                              "url_pagina": cand.get("url_pagina", ""),
                              "pagina_licencia": ""})
                continue
            pag, via = res
            nuevo = dict(cand)
            nuevo["etiqueta"] = ETIQUETAS[len(paneles) + len(nuevos)]
            nuevo["rol"] = "alternativa"
            if via == "copia archivada":
                nuevo["pagina_licencia_alterna"] = pag
                nuevo["licencia_2a_pagina"] = pag
                nuevo["licencia_2a_nota"] = (
                    "copia archivada de la ficha, donde se lee la licencia "
                    "(el repositorio sirve un interstitial al cliente "
                    "automatizado)")
            veredictos[u] = {"ok": True, "motivo": via, "pagina": pag,
                             "genero": g}
            usadas[u] = g
            huellas.append((nuevo["etiqueta"], _huella(u)))
            nuevos.append(nuevo)
            filas.append({"genero": g, "etiqueta": nuevo["etiqueta"],
                          "estado": "aceptada", "motivo": via,
                          "fuente": cand.get("fuente", ""),
                          "licencia": cand.get("lic_id", ""),
                          "especie": cand.get("especie", ""),
                          "url_imagen": u,
                          "url_pagina": cand.get("url_pagina", ""),
                          "pagina_licencia": pag})

        if nuevos:
            nuevos_por_genero[g] = paneles + nuevos
            resumen[f"quedan_en_{len(paneles) + len(nuevos)}"] += 1
        else:
            resumen[f"quedan_en_{len(paneles)}"] += 1
        if i % 10 == 0:
            guardar_veredictos(veredictos)
            print(f"  [{i}/{len(con_img)}] {g:<22} "
                  f"{len(paneles)} -> {len(paneles) + len(nuevos)}", flush=True)

    guardar_veredictos(veredictos)

    if aplicar:
        for g, paneles in nuevos_por_genero.items():
            c = elegidos[g]
            c["paneles"] = paneles
            # La nota de la fila tiene que decir que son opciones, no partes de
            # una misma figura: confundirlas llevaria a acreditar en el pie
            # fotografias que no se publican.
            alt = [p for p in paneles if p.get("rol") == "alternativa"]
            c["nota_alternativas"] = (
                f"{len(alt)} imagen(es) alternativa(s) del mismo género, "
                f"verificadas con los mismos criterios, para elegir la mejor "
                f"al ilustrar: " +
                "; ".join(f"{p['etiqueta']}) {p.get('especie') or p.get('titulo') or '?'} "
                          f"[{p.get('fuente')}, {p.get('lic_id')}]" for p in alt) +
                ". Se publica UNA; la elegida es la que hay que acreditar")
        tmp = RUTA_ELEGIDOS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(elegidos, fh, indent=1, ensure_ascii=False, default=str)
        os.replace(tmp, RUTA_ELEGIDOS)
        # Cada panel nuevo es una imagen mas del entregable y necesita su
        # constancia: sin esto la evidencia describiria una fila que ya no es.
        for g in nuevos_por_genero:
            guardar_evidencia(g, elegidos[g], por.get(g, []))
            pe = os.path.join(U.EVIDENCIA, f"{g}.json")
            try:
                with open(pe, encoding="utf-8") as fh:
                    ev = json.load(fh)
            except (ValueError, OSError):
                continue
            ev["paneles"] = [dict(p) for p in elegidos[g]["paneles"]]
            ev["nota_paneles"] = (
                "cada panel es una imagen distinta con su propia licencia y su "
                "propia respuesta cruda en _crudo; los de rol «alternativa» son "
                "opciones para elegir, no partes de una misma figura")
            tmp = pe + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(ev, fh, indent=1, ensure_ascii=False, default=str)
            os.replace(tmp, pe)

    with open(RUTA, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=["genero", "etiqueta", "estado",
                                           "motivo", "fuente", "licencia",
                                           "especie", "url_imagen",
                                           "url_pagina", "pagina_licencia"])
        w.writeheader()
        w.writerows(filas)

    aceptadas = [f for f in filas if f["estado"] == "aceptada"]
    print("\n" + "=" * 74)
    print(f"Géneros con imagen           : {len(con_img)}")
    print(f"IMÁGENES NUEVAS aceptadas    : {len(aceptadas)} "
          f"en {len(nuevos_por_genero)} géneros")
    print("\nCuántas imágenes queda teniendo cada género:")
    for k in sorted(resumen, reverse=True):
        if k.startswith("quedan_en_") or k == "ya_completo":
            print(f"  {k:<16} {resumen[k]}")
    print(f"\nPor fuente: "
          f"{dict(collections.Counter(f['fuente'] for f in aceptadas))}")
    print(f"Por licencia: "
          f"{dict(collections.Counter(f['licencia'] for f in aceptadas))}")
    print("\nMotivos de descarte más frecuentes:")
    for m, n in motivos.most_common(12):
        print(f"  {n:>4}  {m}")
    print(f"\nDetalle: {RUTA}")
    print("=" * 74)
    if not aplicar:
        print("SIMULACIÓN. Para escribir: "
              "python paso28_paneles_alternativos.py --aplicar")
    else:
        print("elegidos.json actualizado. Ejecutar ahora:")
        print("  python paso22_verificar_paneles.py")
        print("  python paso27_coherencia_total.py")
        print("  python paso7_entregables.py")


if __name__ == "__main__":
    main()
