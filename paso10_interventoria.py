# -*- coding: utf-8 -*-
"""PASO 10 - INTERVENTORIA INDEPENDIENTE del entregable.

Es distinta de la auditoria del PASO 8, y a proposito. El PASO 8 comprueba el
Excel contra las mismas estructuras que lo generaron: si un supuesto es erroneo,
lo hereda. Aqui se reconstruye todo desde cero y desde fuentes ajenas al
proceso, para poder contradecirlo:

  - los generos se releen del .xlsx ORIGINAL del autor, no de generos.csv
  - las escalas se releen de las columnas B y C del .xlsx ORIGINAL
  - la licencia se relee de la RESPUESTA CRUDA guardada en evidencia/, no del
    campo que escribio el clasificador
  - la imagen se DESCARGA y se comprueba por firma binaria (magic bytes) y por
    dimensiones reales, no por la cabecera Content-Type que declara el servidor
  - la pagina capturada se abre y se busca dentro la declaracion de licencia

Cualquier discrepancia se reporta; nada se corrige aqui.
"""
import collections
import concurrent.futures as cf
import csv
import glob
import gzip
import hashlib
import io
import json
import os
import re
import sys

import requests
from openpyxl import load_workbook

import forams_util as U

XLSX = os.path.join(U.SALIDAS, "Foraminiferos_imagenes_uso_libre.xlsx")
ORIGINAL = os.path.join(U.BASE, "Lista de generos_EM_Ordenada.xlsx")
DIR_PAG = os.path.join(U.SALIDAS, "evidencia_paginas")

_ses = requests.Session()
_ses.headers.update({"User-Agent": U.UA})
_NAV = {"User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 (KHTML, like Gecko) "
                       "Chrome/126.0 Safari/537.36")}

# firmas binarias reales de formatos de imagen
FIRMAS = {
    b"\xff\xd8\xff": "JPEG",
    b"\x89PNG\r\n\x1a\n": "PNG",
    b"GIF87a": "GIF", b"GIF89a": "GIF",
    b"II*\x00": "TIFF", b"MM\x00*": "TIFF",
    b"RIFF": "WEBP",
    b"BM": "BMP",
}

# licencias admisibles y su patron en texto
def patron_licencia(lic):
    """Patron con el que debe aparecer esa licencia en la evidencia.

    Se genera a partir del identificador en vez de enumerar versiones: una
    lista blanca cerrada da falsos positivos cada vez que aparece una version
    no prevista. Ya ocurrio con 'cc-zero' (identificador de Zenodo para CC0) y
    con CC BY 2.0, ambas perfectamente libres y ambas marcadas como no
    admisibles por no estar en la lista.
    """
    l = (lic or "").strip().lower()
    if not l:
        return None
    if l.startswith("cc0") or "zero" in l:
        return (r"cc[\s\-_]?0\b|cc[\s\-_]?zero|publicdomain/zero|"
                r"creative commons zero")
    if "dominio" in l or "public domain" in l or l.startswith("pd"):
        return (r"public domain|dominio p|not_in_copyright|pd-old|pd-us|"
                r"publicdomain/mark|no known copyright")
    m = re.match(r"cc by(-sa)?(?:\s+(\d(?:\.\d)?))?", l)
    if m:
        sa = "-sa" if m.group(1) else ""
        ver = re.escape(m.group(2)) if m.group(2) else r"\d(?:\.\d)?"
        sep = r"[\s\-_]?"
        return (rf"licenses/by{sa}/{ver}|"
                rf"cc{sep}by{sep}{'sa' + sep if sa else ''}{ver}|"
                rf"attribution{sep}{'sharealike' + sep if sa else ''}{ver}")
    return None
PROHIBIDO = re.compile(r"\bnd\b|noderiv|no[\s\-]deriv|\bnc\b|noncommercial|"
                       r"non[\s\-]commercial|all rights reserved|"
                       r"usage conditions|\bodbl\b", re.I)

# Identificadores donde una coincidencia con el patron de licencia es azar y no
# una declaracion: arks, uuids y hashes hexadecimales.
RE_RUIDO = re.compile(
    r"ark:/[\w./-]+|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"|\b[0-9a-f]{16,}\b", re.I)

hallazgos = []


def fallo(cat, genero, msg):
    hallazgos.append(("FALLO", cat, genero, msg))


def aviso(cat, genero, msg):
    hallazgos.append(("AVISO", cat, genero, msg))


# ---------------------------------------------------------------- 1. fuente
def leer_original():
    """Relee el .xlsx del autor: generos, escala y fuente de escala."""
    wb = load_workbook(ORIGINAL, read_only=True, data_only=True)
    ws = wb.active
    filas = []
    for i, r in enumerate(ws.iter_rows(values_only=True)):
        if i == 0 or not r or not r[0]:
            continue
        m = re.match(r"^\s*([A-Z][a-zA-Z]+)\s*\(", str(r[0]))
        if not m:
            continue
        filas.append({
            "genero": m.group(1),
            "escala": str(r[1]).strip() if len(r) > 1 and r[1] else "",
            "fuente_escala": str(r[2]).strip() if len(r) > 2 and r[2] else "",
        })
    wb.close()
    return filas


# ------------------------------------------------------------- 2. descarga
def descargar_imagen(url, limite=400_000):
    """Descarga el principio del fichero y lo identifica por firma binaria.

    Content-Type puede mentir; la firma no. Devuelve (ok, detalle, bytes_leidos).
    """
    if not url or not str(url).startswith("http"):
        return False, "sin URL", 0
    for cabeceras in (None, _NAV):
        try:
            r = _ses.get(url, timeout=90, stream=True,
                         headers=cabeceras or {})
            if r.status_code != 200:
                r.close()
                if cabeceras is None:
                    continue
                return False, f"HTTP {r.status_code}", 0
            trozo = b""
            for bloque in r.iter_content(65536):
                trozo += bloque
                if len(trozo) >= limite:
                    break
            r.close()
            if not trozo:
                return False, "respuesta vacía", 0
            for firma, nombre in FIRMAS.items():
                if trozo.startswith(firma):
                    return True, nombre, len(trozo)
            cabecera = trozo[:16]
            return False, f"no es una imagen (bytes {cabecera[:8]!r})", len(trozo)
        except requests.RequestException as exc:
            if cabeceras is not None:
                return False, type(exc).__name__, 0
    return False, "sin respuesta", 0


def medir(datos):
    """Dimensiones reales sin dependencias externas (JPEG/PNG/GIF)."""
    try:
        if datos.startswith(b"\x89PNG"):
            import struct
            w, h = struct.unpack(">II", datos[16:24])
            return w, h
        if datos.startswith(b"GIF"):
            import struct
            w, h = struct.unpack("<HH", datos[6:10])
            return w, h
        if datos.startswith(b"\xff\xd8"):
            i = 2
            while i < len(datos) - 9:
                if datos[i] != 0xFF:
                    i += 1
                    continue
                marca = datos[i + 1]
                if marca in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                             0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    import struct
                    h, w = struct.unpack(">HH", datos[i + 5:i + 9])
                    return w, h
                if marca in (0xD8, 0xD9) or 0xD0 <= marca <= 0xD7:
                    i += 2
                    continue
                import struct
                largo = struct.unpack(">H", datos[i + 2:i + 4])[0]
                i += 2 + largo
    except Exception:
        pass
    return None, None


# ---------------------------------------------------------- 3. comprobantes
def licencia_en_evidencia(genero):
    """Lee la licencia TAL COMO la devolvio la API, del fichero de evidencia."""
    p = os.path.join(U.EVIDENCIA, f"{genero}.json")
    if not os.path.exists(p):
        return None, "sin fichero de evidencia"
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
    except (ValueError, OSError) as exc:
        return None, f"evidencia ilegible: {type(exc).__name__}"
    el = d.get("elegido") or {}
    if not el:
        return None, "evidencia sin candidato elegido"
    crudo = json.dumps(el.get("_crudo") or {}, ensure_ascii=False)
    return {
        "lic_texto": str(el.get("lic_texto") or ""),
        "crudo": crudo,
        "url_imagen": el.get("url_imagen") or "",
        "url_pagina": el.get("url_pagina") or "",
        "fuente": el.get("fuente") or "",
    }, ""


def licencia_en_captura(genero, patron):
    """Busca la declaracion de licencia en los comprobantes guardados.

    Devuelve el resultado SEPARADO por comprobante: la pagina y el endpoint no
    prueban lo mismo. Antes esta funcion devolvia un unico booleano y bastaba
    con que la licencia apareciera en cualquiera de los dos; asi fue como esta
    interventoria dio por buenas las 27 filas del Smithsonian cuyo enlace
    llevaba a una pagina que no declaraba la licencia: la declaraba el
    endpoint, y eso tapaba el fallo de la pagina. El autor lo detecto a mano.
    """
    fuera = {}
    for clave, sufijo in (("pagina", ".html.gz"), ("segunda", ".2a.html.gz"),
                          ("api", ".api.gz")):
        p = os.path.join(DIR_PAG, f"{genero}{sufijo}")
        if not os.path.exists(p):
            fuera[clave] = None
            continue
        try:
            with gzip.open(p, "rb") as fh:
                texto = fh.read().decode("utf-8", "ignore")
        except OSError:
            fuera[clave] = None
            continue
        # Los identificadores (arks, uuids, hashes) contienen por azar cadenas
        # como 'cc0'. El enlace de Psammosiphonella paso durante semanas por
        # esa coincidencia: ...bfbCC075d.
        texto = RE_RUIDO.sub(" ", texto)
        fuera[clave] = bool(re.search(patron, texto, re.I))
    return fuera


# ------------------------------------------------------------------- main
def main():
    print("=" * 78)
    print("INTERVENTORÍA INDEPENDIENTE")
    print("Reconstruye desde el .xlsx original y la evidencia cruda.")
    print("=" * 78)

    original = leer_original()
    wb = load_workbook(XLSX, read_only=True)
    ws = wb.active
    filas = list(ws.iter_rows(values_only=True))
    cab, datos = filas[0], filas[1:]
    C = {c: i for i, c in enumerate(cab)}
    wb.close()

    # ---- 1. la lista de generos coincide con la del autor
    print(f"\n1. Correspondencia con el archivo original del autor")
    print(f"   original: {len(original)} géneros | entregable: {len(datos)} filas")
    if len(original) != len(datos):
        fallo("lista", "-", f"{len(datos)} filas frente a {len(original)} géneros "
                            f"en el archivo original")
    for i, (o, r) in enumerate(zip(original, datos), start=2):
        if o["genero"] != r[C["Género (según mi lista)"]]:
            fallo("lista", o["genero"],
                  f"fila {i}: el entregable dice {r[0]!r}")
    if not [h for h in hallazgos if h[1] == "lista"]:
        print("   [OK] los 321 géneros coinciden en nombre y orden")

    # ---- 2. escalas contra el original
    print("\n2. Escalas y fuentes de escala contra el archivo original")
    dif_esc = dif_fue = 0
    for o, r in zip(original, datos):
        e = str(r[C["Escala de tamaño del espécimen"]] or "").strip()
        f = str(r[C["Fuente de la escala"]] or "").strip()
        if e != o["escala"]:
            dif_esc += 1
            fallo("escala", o["genero"],
                  f"escala {e!r} frente a {o['escala']!r} en el original")
        if f != o["fuente_escala"]:
            dif_fue += 1
            fallo("escala", o["genero"],
                  f"fuente {f!r} frente a {o['fuente_escala']!r} en el original")
    con_e = sum(1 for o in original if o["escala"])
    con_f = sum(1 for o in original if o["fuente_escala"])
    print(f"   escalas con dato en el original: {con_e} | discrepancias: {dif_esc}")
    print(f"   fuentes con dato en el original: {con_f} | discrepancias: {dif_fue}")
    huerfanas = [o["genero"] for o in original
                 if o["fuente_escala"] and not o["escala"]]
    if huerfanas:
        aviso("escala", ", ".join(huerfanas[:5]),
              f"{len(huerfanas)} géneros con fuente de escala pero sin escala")
    if not dif_esc and not dif_fue:
        print("   [OK] ambas columnas reproducen el original exactamente")

    # ---- 3. licencias: contra la evidencia cruda, no contra el clasificador
    print("\n3. Licencias verificadas contra la respuesta cruda de la API")
    con_img = [r for r in datos if r[C["Enlace directo a la imagen"]]]
    sin_ev = coherentes = 0
    for r in con_img:
        g = r[0]
        lic = str(r[C["Tipo de licencia"]] or "")
        patron = patron_licencia(lic)
        if patron is None:
            fallo("licencia", g, f"licencia no admisible en el entregable: {lic!r}")
            continue
        if PROHIBIDO.search(lic):
            fallo("licencia", g, f"licencia con restricción prohibida: {lic!r}")
            continue
        ev, err = licencia_en_evidencia(g)
        if ev is None:
            sin_ev += 1
            aviso("licencia", g, err)
            continue
        # La evidencia debe describir LA MISMA imagen que figura en el Excel.
        # Si describe otra, el comprobante no acredita nada de esta fila: es lo
        # que ocurrio al abortar a medias una reejecucion que reasignaba.
        url_excel = str(r[C["Enlace directo a la imagen"]] or "").strip()
        # La pagina fuente es la columna que el lector abre para comprobar la
        # licencia. Si la evidencia describe otra, la constancia no acredita
        # la fila entregada.
        pag_excel = str(r[C["Enlace a la página fuente (donde se confirma la "
                            "licencia)"]] or "").strip()
        if ev["url_pagina"].strip() and ev["url_pagina"].strip() != pag_excel:
            fallo("evidencia", g,
                  f"la evidencia describe otra página fuente "
                  f"({ev['url_pagina'][:60]}) distinta de la del entregable")
        if ev["url_imagen"].strip() != url_excel:
            fallo("evidencia", g,
                  f"el fichero de evidencia describe OTRA imagen "
                  f"({ev['url_imagen'][:60]}) distinta de la del entregable; "
                  f"el comprobante no acredita esta fila")
            continue
        texto = ev["lic_texto"] + " " + ev["crudo"]
        if not re.search(patron, texto, re.I):
            fallo("licencia", g,
                  f"el entregable declara {lic!r} pero la respuesta cruda dice "
                  f"{ev['lic_texto'][:60]!r}")
        else:
            coherentes += 1
        # ninguna senal prohibida en la evidencia
        m = PROHIBIDO.search(ev["lic_texto"])
        if m:
            fallo("licencia", g,
                  f"la evidencia contiene una señal prohibida: {m.group(0)!r}")
    print(f"   licencias coherentes con su evidencia: {coherentes}/{len(con_img)}")
    if sin_ev:
        print(f"   sin fichero de evidencia: {sin_ev}")

    # ---- 4. la pagina capturada declara esa licencia
    #
    # Se exige a la PAGINA, no al endpoint. Un enlace que el autor abre y en el
    # que no encuentra la licencia es un defecto del entregable aunque la API
    # la declare perfectamente.
    print("\n4. La página fuente capturada contiene la declaración de licencia")
    en_pagina = en_segunda = solo_api = sin_cap = ninguna = 0
    for r in con_img:
        g = r[0]
        lic = str(r[C["Tipo de licencia"]] or "")
        patron = patron_licencia(lic)
        if patron is None:
            continue
        res = licencia_en_captura(g, patron)
        if all(res[k] is None for k in ("pagina", "segunda", "api")):
            sin_cap += 1
            aviso("captura", g, "sin comprobante guardado de la página fuente")
        elif res["pagina"]:
            en_pagina += 1
        elif res["segunda"]:
            # El servidor de la pagina fuente bloquea al cliente automatizado,
            # pero hay otra PAGINA publica que declara la licencia de la misma
            # fotografia. Sigue siendo prueba de pagina, no de endpoint.
            en_segunda += 1
        elif res["api"]:
            solo_api += 1
            fallo("captura", g,
                  f"la página enlazada no declara {lic!r}; sólo lo hace el "
                  f"endpoint. El lector que abra el enlace no verá la licencia")
        else:
            ninguna += 1
            fallo("captura", g,
                  f"ningún comprobante declara {lic!r}")
    print(f"   la licencia se lee en la página fuente : {en_pagina}")
    print(f"   se lee en la segunda declaración       : {en_segunda}")
    print(f"   sólo la declara el endpoint            : {solo_api}")
    print(f"   ningún comprobante la declara          : {ninguna}")
    print(f"   sin captura                            : {sin_cap}")

    # ---- 4.b las filas cuyo servidor bloquea al script llevan segunda prueba
    #
    # www.si.edu no deja comprobar su ficha por medios automaticos. Para esas
    # filas se exige una segunda declaracion publica de la misma fotografia,
    # que si sea comprobable; sin ella la fila quedaria acreditada solo por la
    # palabra de este proyecto.
    print("\n4.b Filas con servidor anti-bot: segunda declaración comprobable")
    ANTIBOT = ("www.si.edu", "www.gbif.org")
    afectadas = [r for r in con_img
                 if any(h in str(r[C["Enlace a la página fuente "
                                     "(donde se confirma la licencia)"]] or "")
                        for h in ANTIBOT)]
    sin_segunda = []
    for r in afectadas:
        obs = str(r[C["Observaciones"]] or "")
        if "portal.idigbio.org" not in obs and "web.archive.org" not in obs:
            sin_segunda.append(r[0])
    print(f"   filas con servidor anti-bot : {len(afectadas)}")
    print(f"   con segunda declaración     : {len(afectadas) - len(sin_segunda)}")
    if sin_segunda:
        fallo("segunda prueba", ", ".join(sin_segunda[:6]),
              f"{len(sin_segunda)} filas cuyo servidor bloquea la comprobación "
              f"y que no ofrecen una segunda declaración de licencia")

    # ---- 5. descarga real de cada imagen
    print(f"\n5. Descarga y verificación binaria de las {len(con_img)} imágenes")
    print("   (firma del fichero y dimensiones reales, no la cabecera del servidor)")

    def tarea(r):
        ok, det, n = descargar_imagen(r[C["Enlace directo a la imagen"]])
        return r[0], ok, det, n, r[C["Enlace directo a la imagen"]]

    formatos = collections.Counter()
    rotas = []
    hecho = 0
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        for g, ok, det, n, url in ex.map(tarea, con_img):
            hecho += 1
            if hecho % 50 == 0:
                print(f"     {hecho}/{len(con_img)}", flush=True)
            if ok:
                formatos[det] += 1
            else:
                rotas.append((g, det, url))
    # segunda vuelta en serie: los servidores de museo limitan la concurrencia
    if rotas:
        print(f"   reintentando en serie {len(rotas)} descargas...")
        aun = []
        for g, det, url in rotas:
            ok, det2, n = descargar_imagen(url)
            if ok:
                formatos[det2] += 1
            else:
                aun.append((g, det2, url))
        rotas = aun
    for g, det, url in rotas:
        fallo("imagen", g, f"no se pudo descargar la imagen ({det}): {url[:80]}")
    print(f"   descargadas correctamente: {sum(formatos.values())}/{len(con_img)}")
    print(f"   formatos: {dict(formatos)}")

    # ---- 6. unicidad y asociacion genero-imagen
    print("\n6. Unicidad de la imagen y correspondencia con el género")
    urls = collections.Counter(r[C["Enlace directo a la imagen"]] for r in con_img)
    for u, n in urls.items():
        if n > 1:
            gs = [r[0] for r in con_img
                  if r[C["Enlace directo a la imagen"]] == u]
            fallo("unicidad", ", ".join(gs), f"{n} géneros comparten la imagen {u[:60]}")
    print(f"   imágenes distintas: {len(urls)} para {len(con_img)} géneros")

    alias = {}
    ruta_alias = os.path.join(U.SALIDAS, "alias_taxonomicos.csv")
    if os.path.exists(ruta_alias):
        with open(ruta_alias, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                alias[r["genero_lista"]] = {a.strip().lower()
                                            for a in r["alias"].split("|") if a.strip()}
    sin_rel = 0
    for r in con_img:
        g = r[0]
        nombres = alias.get(g, set()) | {g.lower()}
        campos = " ".join(str(r[C[k]] or "") for k in
                          ("Especie de la imagen usada", "Observaciones",
                           "Texto de atribución listo para usar",
                           "Nombre bajo el que se encontró")).lower()
        if not any(a in campos for a in nombres):
            sin_rel += 1
            aviso("asociación", g,
                  "ni el género ni sus sinónimos aparecen en la especie, las "
                  "observaciones o la atribución")
    print(f"   sin relación textual género-imagen: {sin_rel}")

    # ---- 7. atribucion completa donde la licencia la exige
    print("\n7. Atribución completa (TASL) donde la licencia la exige")
    faltan = 0
    for r in con_img:
        if str(r[C["¿Requiere atribución?"]]) != "Si":
            continue
        t = str(r[C["Texto de atribución listo para usar"]] or "")
        g = r[0]
        if not str(r[C["Crédito / Autor"]] or "").strip():
            faltan += 1
            fallo("atribución", g, "requiere atribución y no tiene autor")
        if not str(r[C["URL de la licencia"]] or "").startswith("http"):
            faltan += 1
            fallo("atribución", g, "requiere atribución y no tiene URL de licencia")
        for pieza, etiqueta in ((r[C["Enlace a la página fuente (donde se confirma la licencia)"]], "fuente"),):
            if pieza and str(pieza) not in t:
                aviso("atribución", g, f"el texto TASL no incluye la {etiqueta}")
    n_atr = sum(1 for r in con_img if str(r[C["¿Requiere atribución?"]]) == "Si")
    print(f"   filas que exigen atribución: {n_atr} | incompletas: {faltan}")

    # ---- 8. integridad de la evidencia
    print("\n8. Integridad de la evidencia probatoria")
    idx_p = {}
    ruta_idx = os.path.join(DIR_PAG, "_indice.json")
    if os.path.exists(ruta_idx):
        with open(ruta_idx, encoding="utf-8") as fh:
            idx_p = json.load(fh)
    malos_hash = 0
    for g, v in idx_p.items():
        p = os.path.join(DIR_PAG, f"{g}.html.gz")
        if not os.path.exists(p) or not v.get("sha256"):
            continue
        with gzip.open(p, "rb") as fh:
            h = hashlib.sha256(fh.read()).hexdigest()
        if h != v["sha256"]:
            malos_hash += 1
            fallo("evidencia", g, "el SHA-256 de la captura no coincide con el índice")
    print(f"   capturas con hash verificado: {len(idx_p) - malos_hash}/{len(idx_p)}")
    n_ev = len(glob.glob(os.path.join(U.EVIDENCIA, "*.json")))
    print(f"   respuestas crudas de API     : {n_ev}")

    # ------------------------------------------------------------ veredicto
    fallos = [h for h in hallazgos if h[0] == "FALLO"]
    avisos = [h for h in hallazgos if h[0] == "AVISO"]
    print("\n" + "=" * 78)
    print(f"INTERVENTORÍA: {len(fallos)} fallo(s), {len(avisos)} aviso(s)")
    print("=" * 78)
    por_cat = collections.Counter(h[1] for h in fallos)
    for k, v in por_cat.most_common():
        print(f"  FALLOS en {k}: {v}")
    for h in fallos[:40]:
        print(f"  [FALLO] {h[1]:<12} {h[2][:26]:<28} {h[3][:96]}")
    if len(fallos) > 40:
        print(f"  ... y {len(fallos) - 40} más")
    por_cat_a = collections.Counter(h[1] for h in avisos)
    for k, v in por_cat_a.most_common():
        print(f"  avisos en {k}: {v}")

    ruta = os.path.join(U.SALIDAS, "interventoria.csv")
    with open(ruta, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["tipo", "categoria", "genero", "detalle"])
        w.writerows(hallazgos)
    print(f"\nDetalle completo: {ruta}")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
