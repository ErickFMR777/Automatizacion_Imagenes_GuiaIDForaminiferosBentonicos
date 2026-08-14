# -*- coding: utf-8 -*-
"""PASO 22 - Los paneles se comprueban como cualquier otra imagen.

Cuando una figura se arma con varios paneles (PASO 21), cada panel es una
imagen publicada por su cuenta, con su licencia y su autor. La condicion que
puso el autor es explicita: «todas deben cumplir con todos los criterios y ser
documentadas como lo hemos hecho hasta ahora con todas las imagenes para evitar
problemas legales».

Asi que aqui se le pasa a cada panel la misma bateria que a una imagen
principal, reutilizando los verificadores ya escritos y probados:

  1. el enlace de la imagen responde y es una imagen   (PASO 5)
  2. se guarda la pagina fuente como constancia, con su SHA-256   (PASO 5c)
  3. la licencia se LEE en esa pagina, fuera de urls y arks   (PASO 18)
  4. la licencia acompana a ESA figura dentro de la respuesta de la API,
     no a otro fichero del mismo registro   (PASO 17)

Un panel que falle el punto 1 o el 4 no puede publicarse: se marca y hay que
sacarlo de la composicion. Fallar el 3 es menos grave (la licencia consta en la
respuesta cruda, que es la prueba primaria) pero queda registrado, porque un
editor querra abrir el enlace y leerla.

Salida: salidas/paneles_verificacion.csv
"""
import collections
import csv
import gzip
import json
import os
import concurrent.futures as cf

import forams_util as U
from paso5_consolidar import url_viva
from paso5c_capturar import DIR_PAG, capturar, cargar_indice, INDICE
from paso10_interventoria import patron_licencia
from paso17_licencia_por_figura import VERIFICADORES
from paso18_licencia_visible import declara

RUTA = os.path.join(U.SALIDAS, "paneles_verificacion.csv")


def paneles_de(elegidos):
    """(genero, etiqueta, panel) de toda figura compuesta.

    El panel 'a' tambien entra: es la imagen principal del genero y ya pasa
    por los pasos normales, pero comprobarlo aqui deja el informe completo y
    permite compararlo con el resto de paneles de su propia figura.
    """
    for g, c in sorted(elegidos.items()):
        for p in (c or {}).get("paneles") or []:
            yield g, p.get("etiqueta", "?"), p


def crudo_como_respuesta(panel):
    """Devuelve el _crudo del panel con la forma que espera el verificador.

    Los adaptadores no guardan la respuesta entera de la API: guardan el trozo
    que acredita a ESA imagen. En el Smithsonian eso es justamente el objeto de
    online_media.media que la contiene, con sus resources[] y su usage.access;
    en Commons, la pagina del archivo con su imageinfo. Es la prueba mas
    ajustada que hay, pero no encaja tal cual en los verificadores del PASO 17,
    que leen la respuesta completa.

    Se reenvuelve en lugar de escribir verificadores paralelos: la logica que
    decide si la licencia ampara a la figura tiene que ser exactamente la misma
    que se aplico a las imagenes principales, o el informe no seria comparable.
    """
    crudo = panel.get("_crudo")
    if not isinstance(crudo, dict):
        return crudo
    fuente = panel.get("fuente")
    if fuente == "Smithsonian Open Access" and "media" in crudo:
        return {"content": {"descriptiveNonRepeating":
                            {"online_media": {"media": [crudo["media"]]}}}}
    if fuente == "Wikimedia Commons" and "imageinfo" in crudo:
        ii = crudo["imageinfo"]
        return {"query": {"pages": [{"title": crudo.get("title"),
                                     "imageinfo": ii if isinstance(ii, list)
                                     else [ii]}]}}
    return crudo


def _genero_panel_worms(genero, panel, tax):
    """Mismo criterio que el PASO 20: lo decide WoRMS, no la cadena literal.

    La etiqueta del museo conserva la combinacion original, que a menudo es una
    recombinacion legitima dentro del genero buscado. Comparar el primer termino
    marcaba como ajenos paneles perfectamente correctos y dejaba el informe en
    desacuerdo con el filtro que de verdad los admitio.
    """
    from paso20_vistas import pertenece_al_genero
    ok, det = pertenece_al_genero(panel, genero, tax)
    if ok:
        return "coincide" if not det else "coincide (recombinada)"
    return "REVISAR: " + det[:70]


def _generos_validos(genero, alias_csv):
    """El genero buscado mas sus sinonimos en WoRMS.

    Comparar solo con el nombre de la lista daria falsas alarmas: la ficha de
    museo conserva la combinacion original, que a menudo esta bajo un sinonimo
    perfectamente valido del mismo taxon (es lo que ya resuelve el PASO 15).
    """
    fila = alias_csv.get(genero) or {}
    nombres = {genero, (fila.get("nombre_valido") or "").strip()}
    for a in (fila.get("alias") or "").split("|"):
        nombres.add(a.strip())
    return {n for n in nombres if n}


def _genero_panel(genero, panel, alias_csv):
    """Genero que declara la etiqueta del panel, comparado con el buscado.

    Si `especie` viene vacia se recurre al titulo: dar por bueno un panel sin
    especie seria justo lo contrario de comprobar (paso real: Rotaliammina
    llevaba un panel etiquetado 'Tiphotrocha concava', otro genero).
    """
    texto = str(panel.get("especie") or panel.get("titulo") or "").strip()
    if not texto:
        return "sin etiqueta"
    primero = texto.split()[0]
    if primero in _generos_validos(genero, alias_csv):
        return "coincide"
    return f"OTRO: {primero}"


def _leer_captura(clave):
    p = os.path.join(DIR_PAG, f"{clave}.html.gz")
    if not os.path.exists(p):
        return None
    try:
        with gzip.open(p, "rb") as fh:
            return fh.read().decode("utf-8", "ignore")
    except OSError:
        return None


def main():
    U.asegurar_dirs()
    os.makedirs(DIR_PAG, exist_ok=True)
    with open(os.path.join(U.SALIDAS, "elegidos.json"), encoding="utf-8") as fh:
        elegidos = json.load(fh)

    from paso20_vistas import leer_taxonomia
    tax = leer_taxonomia()

    trabajo = [(g, e, p) for g, e, p in paneles_de(elegidos)]
    print(f"Paneles por verificar: {len(trabajo)} "
          f"en {len({g for g, _, _ in trabajo})} figuras compuestas\n")

    # 1) enlaces vivos, en paralelo
    urls = sorted({p.get("url_imagen") for _, _, p in trabajo if p.get("url_imagen")})
    vivos = {}
    with cf.ThreadPoolExecutor(max_workers=12) as ex:
        for u, ok in zip(urls, ex.map(url_viva, urls)):
            vivos[u] = ok
    print(f"Enlaces de imagen vivos: {sum(1 for v in vivos.values() if v)}/{len(urls)}")

    # 2) capturas de las paginas fuente que falten
    # La captura se rehace tambien cuando la URL de la ficha CAMBIA. Antes
    # solo se miraba si el fichero existia, de modo que un panel trasladado de
    # portal conservaba la pagina anterior: 17 paneles de iDigBio figuraban sin
    # licencia visible teniendo guardada la vieja ficha del ark del Smithsonian
    # (20 741 bytes) en lugar de la suya (42 KB), que si la declara.
    indice = cargar_indice()
    pendientes = []
    for g, e, p in trabajo:
        if e == "a":
            continue
        url = p.get("url_pagina") or ""
        if not url.startswith("http"):
            continue
        clave = f"{g}__{e}"
        ruta = os.path.join(DIR_PAG, f"{clave}.html.gz")
        previo = indice.get(clave) or {}
        if not os.path.exists(ruta) or previo.get("url") != url:
            pendientes.append((clave, url))
    if pendientes:
        print(f"Capturando {len(pendientes)} páginas de paneles...")
        hecho = 0
        with cf.ThreadPoolExecutor(max_workers=6) as ex:
            for clave, reg in ex.map(lambda t: capturar(*t), pendientes):
                indice[clave] = reg
                hecho += 1
                if hecho % 25 == 0:
                    print(f"  {hecho}/{len(pendientes)}", flush=True)
        with open(INDICE, "w", encoding="utf-8") as fh:
            json.dump(indice, fh, indent=1, ensure_ascii=False)

    filas = []
    for g, e, p in trabajo:
        url_img = p.get("url_imagen") or ""
        lic = p.get("lic_id") or ""
        pat = patron_licencia(lic)
        # el panel 'a' reutiliza la captura del genero; los demas la suya
        clave = g if e == "a" else f"{g}__{e}"
        pagina = _leer_captura(clave)

        if pagina is None:
            visible, det_vis = "sin_captura", "no hay página guardada"
        elif not pat:
            visible, det_vis = "sin_patron", f"licencia no reconocida: {lic}"
        else:
            ok, det = declara(pagina, pat, p.get("url_pagina") or "")
            visible = "visible" if ok else "ausente"
            det_vis = det

        # licencia ligada a ESA figura, contra la respuesta cruda del panel
        fn = VERIFICADORES.get(p.get("fuente"))
        crudo = crudo_como_respuesta(p)
        if fn is None:
            ligada, det_lig = "sin_verificador", f"fuente {p.get('fuente')}"
        elif crudo is None:
            ligada, det_lig = "sin_comprobante", "el panel no conserva _crudo"
        else:
            try:
                res, det_lig = fn(p, json.dumps(crudo, ensure_ascii=False))
                ligada = {True: "confirmada", "articulo": "confirmada_articulo",
                          False: "NO_ASOCIADA", None: "sin_comprobante"}[res]
            except Exception as exc:
                ligada, det_lig = "error", f"{type(exc).__name__}"

        filas.append({
            "genero": g, "panel": e, "especie": p.get("especie", ""),
            "fuente": p.get("fuente", ""), "licencia": lic,
            "enlace_vivo": "sí" if vivos.get(url_img) else "NO",
            "licencia_visible_en_pagina": visible, "prueba_visible": det_vis,
            "licencia_ligada_a_la_figura": ligada, "prueba_ligada": det_lig,
            "genero_del_panel": _genero_panel_worms(g, p, tax),
            "requiere_atribucion": p.get("requiere_atribucion", ""),
            "credito": p.get("autor") or p.get("institucion") or "",
            "url_imagen": url_img, "url_pagina": p.get("url_pagina", ""),
        })

    with open(RUTA, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)

    print("\n" + "=" * 74)
    print(f"Paneles verificados: {len(filas)}")
    for campo in ("enlace_vivo", "licencia_visible_en_pagina",
                  "licencia_ligada_a_la_figura", "genero_del_panel"):
        c = collections.Counter(f[campo] for f in filas)
        print(f"  {campo:<28} {dict(c.most_common())}")
    graves = [f for f in filas if f["enlace_vivo"] == "NO"
              or f["licencia_ligada_a_la_figura"] == "NO_ASOCIADA"]
    if graves:
        print(f"\nPANELES QUE NO PUEDEN PUBLICARSE ({len(graves)}):")
        for f in graves:
            print(f"  {f['genero']}/{f['panel']:<3} {f['fuente']:<20} "
                  f"vivo={f['enlace_vivo']} ligada={f['licencia_ligada_a_la_figura']}")
    else:
        print("\nNingún panel falla el enlace ni la vinculación licencia-figura.")
    print(f"\nEscrito: {RUTA}")
    print("=" * 74)


if __name__ == "__main__":
    main()
