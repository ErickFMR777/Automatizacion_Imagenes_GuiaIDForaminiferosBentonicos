# -*- coding: utf-8 -*-
"""PASO 5 - Consolidacion: un candidato por genero + evidencia probatoria.

- Elige el mejor candidato por genero segun clave_orden (jerarquia de imagen
  primero, licencia despues, resolucion al final).
- COMPRUEBA que la URL de la imagen responde y es una imagen. Si esta rota,
  pasa al siguiente candidato: un enlace muerto en el entregable no sirve.
- Guarda la respuesta cruda de la API en salidas/evidencia/{genero}.json
- Pide instantanea a Wayback Machine y registra la URL resultante.

*** NO EJECUTAR SOBRE UN PROYECTO YA DEPURADO ***
Este paso hace la seleccion INICIAL por orden automatico. No conoce las
exclusiones visuales, las elecciones fijadas a mano ni las fuentes descartadas,
que viven en paso5e_unicidad.py. Ejecutarlo despues revierte esa depuracion.
Para reasignar conservandola:  python paso5e_unicidad.py
El propio script se detiene si detecta una seleccion curada; se puede forzar
con --sobrescribir, pero solo tiene sentido para empezar de cero.

Orden correcto tras la depuracion:
    paso5e -> paso5d -> paso5c -> paso7 -> paso11
    y luego paso8 (auditoria), paso10 (interventoria), paso15, paso17
"""
import concurrent.futures as cf
import json
import os
import re
import sys

import requests

import forams_util as U
from paso4_cosecha import cargar_candidatos, clave_orden

EVID = U.EVIDENCIA
_ses = requests.Session()
_ses.headers.update({"User-Agent": U.UA})


# ------------------------------------------------------------ verificacion
def url_viva(url):
    """(ok, detalle). Acepta solo HTTP 200 con Content-Type de imagen."""
    if not url or not str(url).startswith("http"):
        return False, "sin URL"
    try:
        r = _ses.head(url, timeout=30, allow_redirects=True)
        if r.status_code in (403, 405, 501) or not r.headers.get("Content-Type"):
            r = _ses.get(url, timeout=30, stream=True)
            r.close()
        tipo = (r.headers.get("Content-Type") or "").split(";")[0]
        if r.status_code == 200 and tipo.startswith("image/"):
            return True, tipo
        return False, f"HTTP {r.status_code} {tipo or 'sin tipo'}"
    except requests.RequestException as exc:
        return False, type(exc).__name__


# ------------------------------------------------------------- archivado
# El archivado vive en paso5b_archivar.py: pedirlo desde aqui, con 6 hebras,
# provoco HTTP 429 en 218 de 306 paginas. Aqui solo se consulta lo ya logrado.
def archivar(url_pagina):
    """Devuelve (url_snapshot, nota) leyendo salidas/snapshots.json."""
    if not url_pagina or not str(url_pagina).startswith("http"):
        return "", "sin página fuente que archivar"
    s = _snapshots().get(url_pagina)
    if s and s.get("snapshot"):
        return s["snapshot"], s.get("nota", "")
    return "", "pendiente de archivar (ejecutar paso5b_archivar.py)"


_cache_snaps = {}


def _snapshots():
    if not _cache_snaps:
        ruta = os.path.join(U.SALIDAS, "snapshots.json")
        if os.path.exists(ruta):
            try:
                with open(ruta, encoding="utf-8") as fh:
                    _cache_snaps.update(json.load(fh))
            except (ValueError, OSError):
                pass
        _cache_snaps.setdefault("__cargado__", True)
    return _cache_snaps


# ------------------------------------------------------------- atribucion
def texto_atribucion(c):
    """TASL listo para pegar: Titulo, Autor, Source, Licencia."""
    def t(clave):
        # los candidatos ya vienen normalizados, pero elegidos.json puede
        # arrastrar corridas anteriores: no fiarse del tipo
        v = c.get(clave)
        if isinstance(v, (list, tuple, set)):
            v = "; ".join(str(x) for x in v if x)
        return str(v or "").strip()

    titulo = t("titulo") or t("especie") or "Sin título"
    titulo = re.sub(r"\s+", " ", titulo)[:150]
    autor = t("autor") or t("institucion") or "autor no identificado"
    repo = t("fuente")
    lic = t("lic_id")
    url_lic = t("lic_url")
    partes = f'"{titulo}" por {autor}, vía {repo}, {lic}'
    if url_lic:
        partes += f" ({url_lic})"
    if c.get("url_pagina"):
        partes += f". Fuente: {c['url_pagina']}"
    # CC BY obliga a indicar si se hicieron cambios. El recordatorio va dentro
    # del propio texto que se pega, no en una nota aparte: asi no se olvida.
    if lic.lower().startswith("cc by"):
        partes += " [SI SE MODIFICÓ, indicar aquí el cambio: p. ej. recortada]"
    return partes


_RE_BINOMIAL = re.compile(r"\b[A-Z][a-z]{3,}\s+[a-z]{3,}\b")


def _es_lamina_multiple(c):
    """Las figuras de artículos suelen ser láminas con varios taxones.
    Detectarlo no descalifica la imagen: indica que hay que recortar un panel."""
    texto = str(c.get("descripcion") or "") + " " + str(c.get("titulo") or "")
    binomios = {m.group(0) for m in _RE_BINOMIAL.finditer(texto)}
    return len(binomios) >= 4


def observaciones(c, extra=None):
    obs = []
    if _es_lamina_multiple(c):
        obs.append(f"lámina múltiple: incluye varios taxones; recortar el panel "
                   f"correspondiente a {c.get('especie') or c.get('genero')}")
    if c.get("share_alike"):
        obs.append("ShareAlike: la obra derivada debe publicarse bajo la misma "
                   "licencia (marcar en el pie de figura)")
    if (c.get("lic_id") or "").startswith("CC0"):
        obs.append("CC0: sin restricciones de copyright")
    if c.get("lic_id") == "Dominio publico":
        obs.append("Dominio público: verificar la jurisdicción de la revista")
    if c.get("nivel") == 3:
        obs.append("Ilustración histórica – último recurso, no se halló foto/MEB libre")
    if c.get("nombre_buscado") and c["nombre_buscado"] != c.get("genero"):
        obs.append(f"encontrada bajo el nombre {c['nombre_buscado']}, "
                   f"no bajo {c['genero']}")
    if c.get("terceros") == "dudoso":
        obs.append(f"revisar procedencia de la figura: {c.get('terceros_frase','')[:90]}")
    if c.get("procedencia") == "dudoso" and c.get("procedencia_motivo"):
        obs.append(c["procedencia_motivo"])
    if c.get("notas"):
        obs.append(c["notas"])
    if c.get("tipo_imagen", "").startswith("fotografía de espécimen (técnica"):
        obs.append("la ficha no declara la técnica; se clasifica como nivel 2")
    if c.get("licencia_2a_pagina"):
        # Segunda declaracion publica de la licencia sobre la MISMA fotografia
        # (paso 18d). Sirve a quien no pueda o no quiera fiarse de una sola
        # fuente, y es la unica de las dos que un script puede comprobar.
        obs.append(f"{c.get('licencia_2a_nota') or 'segunda declaración de licencia'}: "
                   f"{c['licencia_2a_pagina']}")
    if c.get("ark_coleccion"):
        # El enlace de la columna 4 se cambio a la ficha de Open Access porque
        # es la que muestra la licencia. El ark sigue siendo util: es el
        # registro de colecciones del NMNH, con los datos del ejemplar.
        obs.append(f"registro de colecciones del NMNH: {c['ark_coleccion']}")
    if extra:
        obs.extend(extra if isinstance(extra, list) else [extra])
    return "; ".join(x for x in obs if x)


# ------------------------------------------------------------- evidencia
def guardar_evidencia(genero, elegido, alternativas):
    os.makedirs(EVID, exist_ok=True)
    paquete = {
        "genero": genero,
        "fecha_verificacion": U.ahora_iso(),
        "elegido": {k: v for k, v in elegido.items()} if elegido else None,
        "alternativas_consideradas": [
            {k: alt.get(k) for k in ("fuente", "nombre_buscado", "especie",
                                     "url_imagen", "url_pagina", "lic_id",
                                     "estado_final", "nivel", "motivo")}
            for alt in alternativas[:12]],
    }
    ruta = os.path.join(EVID, f"{genero}.json")
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(paquete, fh, indent=1, ensure_ascii=False, default=str)
    os.replace(tmp, ruta)


# ------------------------------------------------------------------ main
def elegir_para_genero(genero, cands):
    """Devuelve (elegido, notas). Verifica la URL y cae al siguiente si rompe."""
    aceptadas = sorted([c for c in cands if c.get("estado_final") == "aceptada"],
                       key=clave_orden)
    notas = []
    for i, c in enumerate(aceptadas[:6]):
        ok, detalle = url_viva(c.get("url_imagen"))
        if ok:
            if i:
                notas.append(f"se descartaron {i} candidata(s) mejor situada(s) "
                             f"por enlace de imagen no accesible")
            return c, notas
        U.log_error(genero, c.get("fuente", "?"),
                    f"URL de imagen no accesible ({detalle}): {c.get('url_imagen')}")
    if aceptadas:
        notas.append("ninguna de las candidatas aceptadas tenía un enlace de "
                     "imagen accesible en la verificación")
    return None, notas


def procesar(genero, cands):
    elegido, notas = elegir_para_genero(genero, cands)
    guardar_evidencia(genero, elegido, sorted(cands, key=clave_orden))
    if elegido:
        snap, nota_snap = archivar(elegido.get("url_pagina"))
        elegido["snapshot"] = snap
        elegido["snapshot_nota"] = nota_snap
        elegido["obs_extra"] = notas
    return genero, elegido


def _hay_seleccion_curada():
    """¿Existe ya una seleccion depurada a mano que este paso destruiria?

    Este modulo elige por orden automatico y NO conoce las exclusiones
    visuales, las elecciones fijadas ni las fuentes descartadas: todo eso vive
    en el PASO 5e. Ejecutarlo sobre un proyecto ya depurado revierte semanas de
    revision sin avisar. De ahi la comprobacion.
    """
    ruta = os.path.join(U.BASE, "exclusiones_visuales.json")
    if not os.path.exists(ruta):
        return None
    try:
        with open(ruta, encoding="utf-8") as fh:
            d = json.load(fh)
    except (ValueError, OSError):
        return None
    partes = []
    if d.get("por_url"):
        partes.append(f"{len(d['por_url'])} imágenes excluidas tras revisión visual")
    if d.get("forzados"):
        partes.append(f"{len(d['forzados'])} elecciones fijadas a mano")
    if d.get("fuentes_excluidas"):
        partes.append(f"{len(d['fuentes_excluidas'])} fuente(s) descartada(s)")
    if d.get("sin_imagen_aceptable"):
        partes.append(f"{len(d['sin_imagen_aceptable'])} géneros sin imagen aceptable")
    return partes or None


def main():
    curada = _hay_seleccion_curada()
    if curada and "--sobrescribir" not in sys.argv:
        print("=" * 74)
        print("DETENIDO: hay una selección depurada que este paso destruiría.")
        print("=" * 74)
        for p in curada:
            print(f"  · {p}")
        print("\nEste módulo elige por orden automático y NO conoce las "
              "exclusiones\nvisuales, las elecciones fijadas ni las fuentes "
              "descartadas.")
        print("Para reasignar respetando todo eso, ejecutar:  "
              "python paso5e_unicidad.py")
        print("Si de verdad se quiere partir de cero:  "
              "python paso5_consolidar.py --sobrescribir")
        sys.exit(2)

    U.asegurar_dirs()
    generos = [g["genero"] for g in U.leer_generos()]
    todos = cargar_candidatos()
    por_genero = {}
    for c in todos:
        if c.get("estado_final") == "sin_resultados":
            continue
        por_genero.setdefault(c.get("genero"), []).append(c)

    print(f"candidatos cargados: {len(todos)} | generos con candidatos: "
          f"{len(por_genero)}")

    elegidos = {}
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        futuros = {ex.submit(procesar, g, por_genero.get(g, [])): g
                   for g in generos}
        hecho = 0
        for fut in cf.as_completed(futuros):
            g, elegido = fut.result()
            elegidos[g] = elegido
            hecho += 1
            if hecho % 20 == 0:
                print(f"  {hecho}/{len(generos)}", flush=True)

    ruta = os.path.join(U.SALIDAS, "elegidos.json")
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(elegidos, fh, indent=1, ensure_ascii=False, default=str)

    vacios = [g for g in generos if not elegidos.get(g)]
    print(f"\n{'=' * 78}")
    print(f"CON IMAGEN : {len(generos) - len(vacios)} / {len(generos)}")
    print(f"VACIOS     : {len(vacios)}")
    print("=" * 78)
    if vacios:
        print("\nGENEROS SIN IMAGEN tras niveles 1 y 2:")
        for i, g in enumerate(vacios, 1):
            print(f"  {i:>3}. {g}")
    print(f"\nEscrito: {ruta}")
    return vacios


if __name__ == "__main__":
    main()
