# -*- coding: utf-8 -*-
"""Utilidades comunes: HTTP con cache reanudable, backoff y log de errores."""
import csv
import hashlib
import json
import os
import threading
import time
import datetime

import requests

BASE = os.path.dirname(os.path.abspath(__file__))
SALIDAS = os.path.join(BASE, "salidas")
CACHE = os.path.join(SALIDAS, "cache")
EVIDENCIA = os.path.join(SALIDAS, "evidencia")
ERRORES = os.path.join(SALIDAS, "errores.log")

PAUSA = 0.4

# Identificarse ante las APIs es buena practica y algunas penalizan al cliente
# que no lo hace. La direccion sale de la variable de entorno FORAMS_CONTACTO
# en vez de estar escrita aqui: el repositorio es publico y un correo en el
# codigo acaba en los rastreadores de spam.
#   Windows:  set FORAMS_CONTACTO=tu@correo
#   bash:     export FORAMS_CONTACTO=tu@correo
_CONTACTO = os.environ.get("FORAMS_CONTACTO", "").strip()
UA = ("ForamsUsoLibre/1.0 (investigacion academica"
      + (f"; contacto: {_CONTACTO}" if _CONTACTO else "") + ")")

_SESION = requests.Session()
_SESION.headers.update({"User-Agent": UA})


def ahora_iso():
    """Marca temporal ISO 8601 con zona horaria local."""
    return datetime.datetime.now().astimezone().replace(microsecond=0).isoformat()


def asegurar_dirs():
    for d in (SALIDAS, CACHE, EVIDENCIA):
        os.makedirs(d, exist_ok=True)


# Marca por hebra de que alguna peticion fallo. Permite distinguir "la fuente
# no tiene nada para este genero" de "la fuente no contesto": lo primero es un
# resultado, lo segundo es una consulta pendiente que hay que reintentar.
_local = threading.local()


def reiniciar_fallos():
    _local.fallos = 0


def anotar_fallo():
    _local.fallos = getattr(_local, "fallos", 0) + 1


def hubo_fallos():
    return getattr(_local, "fallos", 0) > 0


def log_error(genero, fuente, motivo):
    anotar_fallo()
    asegurar_dirs()
    with open(ERRORES, "a", encoding="utf-8") as fh:
        fh.write(f"{ahora_iso()}\t{genero}\t{fuente}\t{motivo}\n")


def _ruta_cache(espacio, clave):
    h = hashlib.sha1(clave.encode("utf-8")).hexdigest()[:20]
    d = os.path.join(CACHE, espacio)
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, f"{h}.json")


def get_json(url, params=None, espacio="gen", genero="-", intentos=4,
             headers=None, esperar_json=True, estado=None):
    """GET con cache en disco. Devuelve (datos, desde_cache).

    Un fallo no lanza excepcion: registra en errores.log y devuelve (None, False).
    Los 404 y respuestas vacias tambien se cachean, para no repetirlas.

    `estado` es un dict opcional donde se deposita el desenlace real:
        'cache' | 'ok' | 'vacio' (404/204: el recurso NO existe)
        | 'fallo' (red/HTTP: no sabemos si existe -> NO concluir ausencia)
    Distinguir 'vacio' de 'fallo' es imprescindible: un timeout interpretado
    como ausencia se convierte en un hueco de cobertura ficticio.
    """
    def _marca(v):
        if estado is not None:
            estado["resultado"] = v

    _marca("fallo")
    asegurar_dirs()
    clave = url + "|" + json.dumps(params or {}, sort_keys=True)
    ruta = _ruta_cache(espacio, clave)
    if os.path.exists(ruta):
        try:
            with open(ruta, "r", encoding="utf-8") as fh:
                envoltura = json.load(fh)
            _marca("cache" if envoltura.get("datos") is not None else "vacio")
            return envoltura.get("datos"), True
        except (ValueError, OSError):
            pass  # cache corrupta -> se vuelve a pedir

    espera = 2.0
    for intento in range(1, intentos + 1):
        try:
            r = _SESION.get(url, params=params, timeout=45, headers=headers)
        except requests.RequestException as exc:
            if intento == intentos:
                log_error(genero, espacio, f"red: {type(exc).__name__}: {exc}")
                return None, False
            time.sleep(espera)
            espera *= 2
            continue

        if r.status_code in (429, 500, 502, 503, 504):
            if intento == intentos:
                log_error(genero, espacio, f"HTTP {r.status_code} tras {intentos} intentos {r.url}")
                return None, False
            reintento = r.headers.get("Retry-After")
            time.sleep(float(reintento) if (reintento or "").isdigit() else espera)
            espera *= 2
            continue

        if r.status_code == 404 or r.status_code == 204 or not r.content:
            _guardar_cache(ruta, url, params, None, r.status_code)
            _marca("vacio")
            time.sleep(PAUSA)
            return None, False

        if r.status_code != 200:
            log_error(genero, espacio, f"HTTP {r.status_code} {r.url}")
            time.sleep(PAUSA)
            return None, False

        if esperar_json:
            try:
                datos = r.json()
            except ValueError:
                log_error(genero, espacio, f"respuesta no-JSON {r.url}")
                time.sleep(PAUSA)
                return None, False
        else:
            datos = r.text

        _guardar_cache(ruta, url, params, datos, r.status_code)
        _marca("ok")
        time.sleep(PAUSA)
        return datos, False

    return None, False


def _guardar_cache(ruta, url, params, datos, codigo):
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"url": url, "params": params, "http": codigo,
                   "obtenido": ahora_iso(), "datos": datos},
                  fh, ensure_ascii=False)
    os.replace(tmp, ruta)


def clave_smithsonian():
    """Clave de api.data.gov para el Smithsonian.

    Prioridad: variable de entorno SI_API_KEY > fichero si_api_key.txt del
    proyecto. Se mantiene fuera del codigo para no incrustar una credencial
    en los scripts. Si no hay ninguna, devuelve '' y la fuente se omite:
    DEMO_KEY resulto inservible (6 respuestas en 40 minutos).
    """
    clave = os.environ.get("SI_API_KEY", "").strip()
    if clave:
        return clave
    ruta = os.path.join(BASE, "si_api_key.txt")
    if os.path.exists(ruta):
        with open(ruta, encoding="utf-8") as fh:
            return fh.read().strip()
    return ""


def leer_generos():
    """Lee salidas/generos.csv producido por el PASO 0."""
    ruta = os.path.join(SALIDAS, "generos.csv")
    with open(ruta, "r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))
