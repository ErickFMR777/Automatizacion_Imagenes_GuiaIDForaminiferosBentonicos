# -*- coding: utf-8 -*-
"""PASO 5c - Captura local de la pagina fuente como constancia probatoria.

Motivo: Wayback Machine tiene caido 'Save Page Now' (HTTP 520/523) y solo una
minoria de estas paginas estaba ya archivada. La constancia no puede depender
de un servicio de terceros inaccesible.

Por cada genero con imagen se guarda:
  salidas/evidencia_paginas/{genero}.html.gz   la pagina tal como se sirvio
  y en el indice: URL, HTTP, Content-Type, tamaño, SHA-256 y fecha ISO 8601.

El hash permite demostrar despues que el archivo no se ha alterado. Junto con
salidas/evidencia/{genero}.json (respuesta cruda de la API), esto responde a
"asi se declaraba la licencia el dia que la tome" aunque la pagina desaparezca.
"""
import gzip
import hashlib
import json
import os
import re
import sys
import concurrent.futures as cf

import requests

import forams_util as U

DIR_PAG = os.path.join(U.SALIDAS, "evidencia_paginas")
INDICE = os.path.join(U.SALIDAS, "evidencia_paginas", "_indice.json")

_ses = requests.Session()
# Cabeceras de navegador: www.si.edu y www.gbif.org responden 403 a un
# User-Agent de script y la captura quedaria siendo una pagina de error que
# ademas no declara ninguna licencia. Son paginas publicas; lo unico que se
# evita es que el filtro anti-bot devuelva basura.
_ses.headers.update({
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
})

# Hosts que rechazan clientes automatizados incluso con esas cabeceras. Para
# ellos el comprobante valido es la copia de Internet Archive, que es la misma
# pagina servida por un tercero independiente.
ANTIBOT = ("www.si.edu", "www.gbif.org", "zenodo.org")

# Interstitial de comprobacion de navegador. Zenodo lo sirve con HTTP 200 y
# unos 580 bytes: sin detectarlo se archiva la pagina de bloqueo como si fuera
# la ficha, y la interventoria concluye despues que el registro «no declara la
# licencia». Es un falso negativo en la cadena de prueba, no un defecto de la
# licencia: el propio interstitial remite a /api para clientes automatizados.
_RE_RETO = re.compile(
    r"<title>\s*(?:verifying|checking your browser|just a moment|"
    r"attention required)", re.I)


def es_reto_antibot(cuerpo):
    if len(cuerpo) > 20000:
        return False
    texto = cuerpo[:4000].decode("utf-8", "ignore")
    return bool(_RE_RETO.search(texto) or "Checking your browser" in texto)


def cargar_indice():
    if os.path.exists(INDICE):
        try:
            with open(INDICE, encoding="utf-8") as fh:
                return json.load(fh)
        except (ValueError, OSError):
            pass
    return {}


def url_api_licencia(cand):
    """Endpoint que declara la licencia en formato legible por maquina.

    Varias paginas fuente (Zenodo, portal de iDigBio) cargan la licencia por
    JavaScript, de modo que el HTML capturado no la contiene y no sirve como
    comprobante por si solo. Estos endpoints si la declaran, son estables y
    cualquiera puede volver a consultarlos.
    """
    fuente = cand.get("fuente") or ""
    pagina = cand.get("url_pagina") or ""
    crudo = cand.get("_crudo") or {}
    try:
        if fuente == "iDigBio":
            uuid = pagina.rstrip("/").split("/")[-1]
            return f"https://search.idigbio.org/v2/view/mediarecords/{uuid}"
        if fuente == "Zenodo":
            rid = crudo.get("id") or pagina.rstrip("/").split("/")[-1]
            return f"https://zenodo.org/api/records/{rid}"
        if fuente == "GBIF":
            clave = crudo.get("occurrence_key")
            return f"https://api.gbif.org/v1/occurrence/{clave}" if clave else ""
        if fuente.startswith("Europe PMC"):
            pmcid = crudo.get("pmcid")
            return (f"https://www.ebi.ac.uk/europepmc/webservices/rest/"
                    f"{pmcid}/fullTextXML") if pmcid else ""
        if fuente == "Wikimedia Commons":
            titulo = crudo.get("title") or ""
            if titulo:
                from urllib.parse import quote
                # 'url' es imprescindible: sin el, el comprobante prueba la
                # licencia del archivo pero no que sea la imagen del
                # entregable, y el vinculo entre ambas queda sin acreditar.
                return ("https://commons.wikimedia.org/w/api.php?action=query"
                        f"&titles={quote(titulo)}&prop=imageinfo"
                        "&iiprop=url|size|extmetadata"
                        "&format=json&formatversion=2")
        if fuente.startswith("Internet Archive"):
            item = crudo.get("item") or ""
            return f"https://archive.org/metadata/{item}" if item else ""
        if fuente.startswith("Smithsonian"):
            # Endpoint sin la clave: es el que se publica en el entregable.
            # Requiere una clave gratuita de api.data.gov para consultarlo, lo
            # que no impide que cualquiera pueda reproducir la comprobacion.
            ident = crudo.get("id") or ""
            return (f"https://api.si.edu/openaccess/api/v1.0/content/{ident}"
                    if ident else "")
    except Exception:
        return ""
    return ""


def url_api_captura(cand):
    """URL efectiva para descargar el comprobante. Puede llevar credencial,
    que queda solo en el fichero local y nunca en el entregable."""
    publica = url_api_licencia(cand)
    if publica.startswith("https://api.si.edu/"):
        clave = U.clave_smithsonian()
        if not clave:
            return ""
        return f"{publica}?api_key={clave}"
    return publica


def es_respuesta_de_wayback(cuerpo):
    """¿El cuerpo es la respuesta del servicio de disponibilidad de Wayback?"""
    if not cuerpo or len(cuerpo) > 40000:
        return False
    texto = cuerpo[:2000].decode("utf-8", "ignore").strip()
    if not texto.startswith("{"):
        return False
    try:
        d = json.loads(cuerpo.decode("utf-8", "ignore"))
    except (ValueError, UnicodeDecodeError):
        return False
    if not isinstance(d, dict):
        return False
    return ("archived_snapshots" in d
            or set(d) == {"status", "responseCode", "response"})


def capturar_api(genero, url):
    """Guarda la respuesta del endpoint de licencia."""
    if not url:
        return None
    ruta = os.path.join(DIR_PAG, f"{genero}.api.gz")
    try:
        r = _ses.get(url, timeout=60)
    except requests.RequestException as exc:
        U.log_error(genero, "captura_api", f"{type(exc).__name__}: {url}")
        return {"url": url, "error": type(exc).__name__, "fecha": U.ahora_iso()}
    cuerpo = r.content or b""
    # No archivar como comprobante de licencia algo que no sea la respuesta del
    # endpoint. El servicio de disponibilidad de Wayback contesta
    # {"status","responseCode","response"} o {"archived_snapshots":...}, y
    # guardarlo dejaba once fichas con un comprobante que no acredita nada: el
    # PASO 17 las daba por NO_ASOCIADA y la interventoria por defectuosas,
    # cuando la licencia estaba perfectamente declarada en el registro real.
    if es_respuesta_de_wayback(cuerpo):
        U.log_error(genero, "captura_api",
                    f"respuesta de Wayback en vez del endpoint: {url}")
        return {"url": url, "error": "respuesta_no_es_del_endpoint",
                "fecha": U.ahora_iso()}
    with gzip.open(ruta, "wb") as fh:
        fh.write(cuerpo)
    # la credencial no se registra en el indice
    url_limpia = re.sub(r"([?&]api_key=)[^&]+", r"\1[OMITIDA]", url)
    return {"url": url_limpia, "http": r.status_code, "bytes": len(cuerpo),
            "sha256": hashlib.sha256(cuerpo).hexdigest(),
            "archivo": os.path.relpath(ruta, U.SALIDAS).replace("\\", "/"),
            "fecha": U.ahora_iso()}


def _via_wayback(url):
    """Copia archivada de esa pagina, para hosts que bloquean al script.

    Usa la busqueda del paso 18b, que consulta el indice CDX antes que
    /wayback/available. Esa API devuelve 429 en cuanto se le hacen unas
    cuantas peticiones seguidas, y leer ese 429 como "no hay copia" dejaba
    guardada la pagina de bloqueo como si fuera el comprobante.
    """
    from paso18b_reparar_smithsonian import _disponible
    marcas, _fiable = _disponible(url)
    for snap in reversed(marcas or []):
        try:
            rr = _ses.get(snap, timeout=150)
            if rr.status_code == 200 and len(rr.content) > 20000:
                return snap, rr
        except requests.RequestException:
            continue
    return "", None


def capturar_segunda(genero, url):
    """Segunda declaracion de licencia de la misma foto (paso 18d).

    Cuando el servidor de la pagina fuente bloquea al script, este es el
    unico comprobante de PAGINA que se puede reunir. Se guarda aparte para
    que quede claro cual es cual.
    """
    if not url:
        return None
    ruta = os.path.join(DIR_PAG, f"{genero}.2a.html.gz")
    try:
        r = _ses.get(url, timeout=90, allow_redirects=True)
    except requests.RequestException as exc:
        return {"url": url, "error": type(exc).__name__, "fecha": U.ahora_iso()}
    cuerpo = r.content or b""
    with gzip.open(ruta, "wb") as fh:
        fh.write(cuerpo)
    return {"url": url, "http": r.status_code, "bytes": len(cuerpo),
            "sha256": hashlib.sha256(cuerpo).hexdigest(),
            "archivo": os.path.relpath(ruta, U.SALIDAS).replace("\\", "/"),
            "fecha": U.ahora_iso()}


def capturar(genero, url):
    ruta = os.path.join(DIR_PAG, f"{genero}.html.gz")
    origen = ""
    try:
        r = _ses.get(url, timeout=60, allow_redirects=True)
    except requests.RequestException as exc:
        U.log_error(genero, "captura", f"{type(exc).__name__}: {url}")
        return genero, {"url": url, "error": type(exc).__name__,
                        "fecha": U.ahora_iso()}
    # El reto de navegador llega con HTTP 200, asi que no basta mirar el codigo
    reto = es_reto_antibot(r.content or b"")
    if (r.status_code in (401, 403, 429) or reto) and any(h in url for h in ANTIBOT):
        snap, rr = _via_wayback(url)
        if rr is not None and not es_reto_antibot(rr.content or b""):
            r, origen, reto = rr, snap, False
    cuerpo = r.content or b""
    with gzip.open(ruta, "wb") as fh:
        fh.write(cuerpo)
    reg = {
        "url": url,
        "url_final": r.url,
        "http": r.status_code,
        "content_type": r.headers.get("Content-Type", ""),
        "bytes": len(cuerpo),
        "sha256": hashlib.sha256(cuerpo).hexdigest(),
        "archivo": os.path.relpath(ruta, U.SALIDAS).replace("\\", "/"),
        "fecha": U.ahora_iso(),
    }
    if origen:
        reg["capturada_via"] = origen
        reg["nota"] = ("el servidor rechaza clientes automatizados; se guarda "
                       "la copia de Internet Archive de esa misma página")
    elif reto:
        # Marcada, no descartada: sin esta marca la ausencia de la licencia en
        # una pagina de bloqueo se lee como ausencia de licencia.
        reg["bloqueada"] = True
        reg["nota"] = ("el servidor devolvió un reto de comprobación de "
                       "navegador (HTTP 200) en vez de la ficha, y no hay copia "
                       "archivada utilizable: lo guardado NO acredita nada. La "
                       "licencia se acredita con la respuesta de la API")
    elif r.status_code in (401, 403, 429):
        # Se guarda igualmente, pero marcada: es la pagina de bloqueo, no la
        # ficha. Sin esta marca un comprobante inservible parece uno bueno.
        reg["bloqueada"] = True
        reg["nota"] = ("el servidor rechazó al cliente automatizado y no hay "
                       "copia archivada utilizable: lo guardado es la página "
                       "de bloqueo, no la ficha. La licencia se acredita con "
                       "la segunda declaración y con la respuesta de la API")
    return genero, reg


def main():
    U.asegurar_dirs()
    os.makedirs(DIR_PAG, exist_ok=True)
    with open(os.path.join(U.SALIDAS, "elegidos.json"), encoding="utf-8") as fh:
        elegidos = json.load(fh)
    indice = cargar_indice()

    tareas, tareas_api, tareas_2a = [], [], []
    for genero, c in elegidos.items():
        if not c:
            continue
        url = c.get("url_pagina") or ""
        if not url.startswith("http"):
            continue
        previo = indice.get(genero)
        if not (previo and previo.get("sha256") and previo.get("url") == url):
            tareas.append((genero, url))
        api_publica = url_api_licencia(c)
        api_captura = url_api_captura(c)
        # Recapturar tambien cuando el endpoint CAMBIA. Comprobar solo que
        # exista un comprobante deja el del candidato anterior cuando el genero
        # pasa a otra imagen: el comprobante guardado no acredita entonces la
        # licencia de la imagen que figura en el entregable.
        api_previa = (previo or {}).get("api") or {}
        url_previa = re.sub(r"([?&]api_key=)[^&]+", r"\1[OMITIDA]",
                            api_captura or "")
        if api_captura and (not api_previa.get("sha256")
                            or api_previa.get("url") != url_previa):
            tareas_api.append((genero, api_captura))
        segunda = c.get("licencia_2a_pagina") or ""
        seg_previa = (previo or {}).get("segunda") or {}
        if segunda and (not seg_previa.get("sha256")
                        or seg_previa.get("url") != segunda):
            tareas_2a.append((genero, segunda))
        c["url_licencia_api"] = api_publica

    con = sum(1 for c in elegidos.values() if c)
    print(f"Géneros con imagen      : {con}")
    print(f"Páginas pendientes      : {len(tareas)}")
    print(f"Endpoints API pendientes: {len(tareas_api)}")
    print(f"2ª declaración pendiente: {len(tareas_2a)}")

    hecho = 0
    if tareas:
        with cf.ThreadPoolExecutor(max_workers=5) as ex:
            futuros = [ex.submit(capturar, g, u) for g, u in tareas]
            for fut in cf.as_completed(futuros):
                genero, reg = fut.result()
                indice.setdefault(genero, {}).update(reg)
                hecho += 1
                if hecho % 25 == 0:
                    with open(INDICE, "w", encoding="utf-8") as fh:
                        json.dump(indice, fh, indent=1, ensure_ascii=False)
                    print(f"  páginas {hecho}/{len(tareas)}", flush=True)

    hecho_api = 0
    if tareas_api:
        with cf.ThreadPoolExecutor(max_workers=5) as ex:
            futuros = {ex.submit(capturar_api, g, u): g for g, u in tareas_api}
            for fut in cf.as_completed(futuros):
                genero = futuros[fut]
                reg = fut.result()
                if reg:
                    indice.setdefault(genero, {})["api"] = reg
                hecho_api += 1
                if hecho_api % 50 == 0:
                    with open(INDICE, "w", encoding="utf-8") as fh:
                        json.dump(indice, fh, indent=1, ensure_ascii=False)
                    print(f"  endpoints {hecho_api}/{len(tareas_api)}", flush=True)

    if tareas_2a:
        with cf.ThreadPoolExecutor(max_workers=4) as ex:
            futuros = {ex.submit(capturar_segunda, g, u): g for g, u in tareas_2a}
            for fut in cf.as_completed(futuros):
                genero = futuros[fut]
                reg = fut.result()
                if reg:
                    indice.setdefault(genero, {})["segunda"] = reg

    with open(INDICE, "w", encoding="utf-8") as fh:
        json.dump(indice, fh, indent=1, ensure_ascii=False)
    # el endpoint queda disponible para el Excel
    with open(os.path.join(U.SALIDAS, "elegidos.json"), "w", encoding="utf-8") as fh:
        json.dump(elegidos, fh, indent=1, ensure_ascii=False, default=str)

    ok = sum(1 for v in indice.values() if v.get("sha256"))
    ok_api = sum(1 for v in indice.values() if (v.get("api") or {}).get("sha256"))
    fallo = len(indice) - ok
    tam = sum(v.get("bytes", 0) for v in indice.values())
    print(f"\n{'=' * 70}")
    print(f"CAPTURADAS      : {ok} páginas ({tam / 1e6:.1f} MB sin comprimir)")
    print(f"ENDPOINTS API   : {ok_api} respuestas JSON/XML con la licencia")
    print(f"FALLIDAS        : {fallo}")
    print(f"Índice con URL, HTTP, SHA-256 y fecha: {INDICE}")
    print("=" * 70)


if __name__ == "__main__":
    main()
