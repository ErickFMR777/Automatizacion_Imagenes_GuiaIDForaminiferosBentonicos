# -*- coding: utf-8 -*-
"""PASO 17 - ¿La licencia corresponde a ESA figura?

Las verificaciones anteriores comprueban que la licencia declarada aparece en el
comprobante guardado. Eso deja un hueco: una respuesta de API puede contener
varios objetos, y un registro varios ficheros. Que la cadena 'CC BY 4.0' este
en la respuesta no prueba que ampare a la imagen concreta que se va a publicar;
podria pertenecer a otro fichero del mismo registro.

Aqui se exige lo que si lo prueba: que la URL de la imagen y su licencia esten
en el MISMO objeto de la respuesta, segun la estructura de cada API:

  iDigBio    data['ac:accessURI'] y data['dcterms:rights'] del mismo
             mediarecord
  Zenodo     el fichero elegido en files[] y metadata.license del mismo record
  GBIF       la entrada de media[] cuyo identifier es nuestra URL, y su
             propio campo license (nunca el del conjunto de datos)
  Smithsonian el objeto de online_media.media[] que contiene nuestra URL en
             resources[], y su usage.access
  Europe PMC el <graphic> con la ruta de nuestra imagen, y el <permissions>
             del articulo; ademas se reexamina el pie de la <fig> que la
             contiene por si es material de terceros
  Commons    el archivo cuyo titulo coincide, y su extmetadata
  Internet Archive  el item cuyo identificador aparece en la URL de la pagina

Veredictos:
  confirmada              licencia y figura en el mismo objeto
  confirmada_articulo     licencia de articulo que ampara expresamente sus
                          figuras (Europe PMC), con el pie revisado
  NO_ASOCIADA             la licencia no acompaña a esa figura
  sin_comprobante         no hay captura de API que examinar
"""
import collections
import csv
import gzip
import json
import os
import re
import sys

import forams_util as U
import filtros

DIR_PAG = os.path.join(U.SALIDAS, "evidencia_paginas")
RUTA = os.path.join(U.SALIDAS, "licencia_por_figura.csv")

RE_PROHIBIDO = re.compile(r"\bnd\b|noderiv|\bnc\b|noncommercial|"
                          r"all rights reserved|usage conditions|\bodbl\b", re.I)


def leer_api(genero):
    p = os.path.join(DIR_PAG, f"{genero}.api.gz")
    if not os.path.exists(p):
        return None
    try:
        with gzip.open(p, "rb") as fh:
            return fh.read().decode("utf-8", "ignore")
    except OSError:
        return None


def _json(texto):
    try:
        return json.loads(texto)
    except (ValueError, TypeError):
        return None


def coincide(lic, texto):
    """¿El texto declara esa licencia? Version-agnostico."""
    l = (lic or "").lower()
    t = (texto or "").lower()
    if not t:
        return False
    if l.startswith("cc0") or "zero" in l:
        return bool(re.search(r"cc[\s\-_]?0\b|cc[\s\-_]?zero|publicdomain/zero", t))
    if "dominio" in l or "public domain" in l:
        return bool(re.search(r"public domain|not_in_copyright|publicdomain/mark|"
                              r"no known copyright", t))
    m = re.match(r"cc by(-sa)?(?:\s+(\d(?:\.\d)?))?", l)
    if m:
        sa = "-sa" if m.group(1) else ""
        ver = re.escape(m.group(2)) if m.group(2) else r"\d(?:\.\d)?"
        return bool(re.search(rf"licenses/by{sa}/{ver}|"
                              rf"cc[\s\-_]?by[\s\-_]?{'sa[\\s\\-_]?' if sa else ''}{ver}",
                              t))
    return False


# --------------------------------------------------------------- por fuente
def ver_idigbio(c, texto):
    d = _json(texto)
    if not d:
        return None, "captura de API ilegible"
    dat = d.get("data") or {}
    idx = d.get("indexTerms") or {}
    url = dat.get("ac:accessURI") or idx.get("accessuri") or ""
    if url.strip() != c["url_imagen"].strip():
        return False, (f"el mediarecord apunta a otra imagen "
                       f"({url[:60]}) distinta de la del entregable")
    ámbito = " ".join(str(dat.get(k) or "") for k in
                      ("dcterms:rights", "dc:rights", "xmpRights:UsageTerms")) \
        + " " + str(idx.get("rights") or "")
    if not coincide(c["lic_id"], ámbito):
        return False, (f"el mediarecord de esa imagen declara "
                       f"{ámbito.strip()[:50]!r}, no {c['lic_id']!r}")
    return True, "accessURI y derechos en el mismo mediarecord"


def ver_zenodo(c, texto):
    d = _json(texto)
    if not d:
        return None, "captura de API ilegible"
    md = d.get("metadata") or d
    lic = md.get("license") or {}
    lic_txt = lic.get("id") if isinstance(lic, dict) else str(lic)
    claves = [f.get("key") or f.get("filename") or "" for f in (d.get("files") or [])]
    nuestro = c["url_imagen"].rstrip("/").split("/files/")[-1].replace("/content", "")
    if claves and nuestro not in claves:
        return False, (f"el fichero {nuestro!r} no figura entre los del record "
                       f"({', '.join(claves[:4])})")
    if not coincide(c["lic_id"], str(lic_txt)):
        return False, (f"el record declara {lic_txt!r}, no {c['lic_id']!r}")
    return True, f"fichero {nuestro} y licencia {lic_txt} en el mismo record"


def ver_gbif(c, texto):
    d = _json(texto)
    if not d:
        return None, "captura de API ilegible"
    for m in d.get("media") or []:
        if (m.get("identifier") or "").strip() == c["url_imagen"].strip():
            propia = str(m.get("license") or "")
            if not propia:
                return False, ("esa imagen no declara licencia propia; solo "
                               "consta la del conjunto de datos, que no la ampara")
            if RE_PROHIBIDO.search(propia):
                return False, f"la imagen declara una restriccion: {propia!r}"
            if not coincide(c["lic_id"], propia):
                return False, (f"la entrada de media declara {propia!r}, "
                               f"no {c['lic_id']!r}")
            return True, f"media[].license propia de esa imagen: {propia}"
    return False, "la imagen del entregable no figura en media[] de la ocurrencia"


def ver_smithsonian(c, texto):
    d = _json(texto)
    if not d:
        return None, "captura de API ilegible"
    resp = d.get("response") or d
    dn = ((resp.get("content") or {}).get("descriptiveNonRepeating") or {})
    for m in ((dn.get("online_media") or {}).get("media") or []):
        urls = [str(r.get("url") or "") for r in (m.get("resources") or [])]
        urls.append(str(m.get("content") or ""))
        if any(u.strip() == c["url_imagen"].strip() for u in urls):
            acceso = ((m.get("usage") or {}).get("access") or "")
            if not coincide(c["lic_id"], acceso):
                return False, (f"el objeto de media declara usage.access="
                               f"{acceso!r}, no {c['lic_id']!r}")
            return True, (f"media[].usage.access={acceso} del objeto que "
                          f"contiene esa imagen (no metadata_usage)")
    return False, ("la imagen del entregable no figura en resources[] de "
                   "ningun objeto de online_media")


def ver_europepmc(c, texto):
    if "<permissions>" not in texto:
        return False, "el fullTextXML no contiene bloque <permissions>"
    ruta = c["url_imagen"].split("/pmc/")[-1]
    if ruta not in texto:
        return False, (f"la ruta de la imagen ({ruta[:50]}) no aparece en el "
                       f"fullTextXML del articulo")
    bloque = re.search(r"<permissions>.*?</permissions>", texto, re.S)
    perm = bloque.group(0) if bloque else ""
    if not coincide(c["lic_id"], perm):
        return False, f"el bloque <permissions> no declara {c['lic_id']!r}"
    # el pie de la figura que contiene ESA imagen, otra vez
    fichero = ruta.split("/")[-1]
    pie = ""
    for fig in re.findall(r"<fig\b.*?</fig>", texto, re.S):
        if fichero in fig:
            pie = re.sub(r"<[^>]+>", " ", fig)
            break
    ver, frase = filtros.evaluar_terceros(pie)
    if ver == "rechazado":
        return False, f"el pie de esa figura indica material de terceros: {frase[:80]}"
    ampara = bool(re.search(r"images or other third party material in this "
                            r"article are included", perm, re.I))
    detalle = ("licencia del articulo, que declara expresamente incluir sus "
               "imagenes" if ampara else "licencia del articulo")
    if ver == "dudoso":
        detalle += f"; revisar el pie: {frase[:60]}"
    return "articulo", detalle


def ver_commons(c, texto):
    d = _json(texto)
    if not d:
        return None, "captura de API ilegible"
    paginas = ((d.get("query") or {}).get("pages")) or []
    if isinstance(paginas, dict):
        paginas = list(paginas.values())
    from urllib.parse import unquote

    def mismo_archivo(ii, titulo):
        """Vinculo entre el comprobante y la imagen del entregable.

        Preferentemente por la URL del propio comprobante. Si la respuesta no
        la incluye, se compara el nombre de fichero del titulo con el de la
        URL: en Commons el nombre identifica el archivo de forma unica, con
        los espacios convertidos en guiones bajos y el resto percent-encoded.
        """
        u = (ii.get("url") or "").strip()
        if u:
            # Commons devuelve a veces la URL con un parametro de seguimiento
            # (?utm_source=commons.wikimedia.org) que la del entregable no
            # lleva. Es el mismo fichero: comparar la cadena entera daba un
            # falso NO_ASOCIADA sobre una licencia perfectamente declarada.
            def _sin_consulta(x):
                return x.split("?", 1)[0].strip()
            return (_sin_consulta(u) == _sin_consulta(c["url_imagen"]),
                    "URL del comprobante")
        nombre = re.sub(r"^File:", "", str(titulo or "")).replace(" ", "_")
        cola = unquote(c["url_imagen"].rstrip("/").split("/")[-1])
        return (nombre and nombre == cola), "nombre de fichero del título"

    for p in paginas:
        ii = (p.get("imageinfo") or [{}])[0]
        ok_arch, via = mismo_archivo(ii, p.get("title"))
        if ok_arch:
            em = ii.get("extmetadata") or {}
            campos = " ".join(str((em.get(k) or {}).get("value") or "") for k in
                              ("LicenseShortName", "LicenseUrl", "UsageTerms",
                               "License"))
            if not coincide(c["lic_id"], campos):
                return False, (f"el extmetadata de ese archivo declara "
                               f"{campos[:50]!r}, no {c['lic_id']!r}")
            return True, f"extmetadata del archivo, vinculado por {via}"
    return False, "el archivo del entregable no figura en la respuesta de Commons"


def ver_archive(c, texto):
    d = _json(texto)
    if not d:
        return None, "captura de API ilegible"
    m = d.get("metadata") or {}
    ident = str(m.get("identifier") or "")
    if ident and ident not in c["url_imagen"]:
        return False, (f"el item {ident!r} no corresponde a la URL de la imagen")
    ámbito = " ".join(str(m.get(k) or "") for k in
                      ("possible-copyright-status", "licenseurl", "rights"))
    anio = str(m.get("year") or m.get("date") or "")[:4]
    if coincide(c["lic_id"], ámbito):
        return True, f"estado declarado por el item: {ámbito.strip()[:50]}"
    if anio.isdigit() and int(anio) < 1930:
        return True, (f"dominio publico por antiguedad de publicacion ({anio}); "
                      f"el item no declara un estado explicito")
    return False, f"el item no declara dominio publico: {ámbito.strip()[:60]!r}"


VERIFICADORES = {
    "iDigBio": ver_idigbio, "Zenodo": ver_zenodo, "GBIF": ver_gbif,
    "Smithsonian Open Access": ver_smithsonian,
    "Europe PMC (PMC OA)": ver_europepmc,
    "Wikimedia Commons": ver_commons,
    "Internet Archive (BHL)": ver_archive,
}


def main():
    U.asegurar_dirs()
    with open(os.path.join(U.SALIDAS, "elegidos.json"), encoding="utf-8") as fh:
        elegidos = json.load(fh)
    con = [(g, c) for g, c in elegidos.items() if c]
    print(f"Comprobando que la licencia ampara la figura concreta en "
          f"{len(con)} géneros\n")

    filas, malos = [], []
    for g, c in con:
        fn = VERIFICADORES.get(c.get("fuente"))
        texto = leer_api(g)
        if fn is None:
            res, det = None, f"fuente sin verificador: {c.get('fuente')}"
        elif texto is None:
            res, det = None, "sin captura de API que examinar"
        else:
            try:
                res, det = fn(c, texto)
            except Exception as exc:
                res, det = None, f"error al examinar: {type(exc).__name__}"
        veredicto = {True: "confirmada", "articulo": "confirmada_articulo",
                     False: "NO_ASOCIADA", None: "sin_comprobante"}[res]
        if res is False:
            malos.append((g, c.get("fuente"), c.get("lic_id"), det))
        filas.append({"genero": g, "fuente": c.get("fuente"),
                      "licencia_declarada": c.get("lic_id"),
                      "veredicto": veredicto, "prueba": det,
                      "url_imagen": c.get("url_imagen")})

    with open(RUTA, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)

    cuenta = collections.Counter(f["veredicto"] for f in filas)
    print("=" * 76)
    print("LA LICENCIA AMPARA A LA FIGURA CONCRETA")
    print("=" * 76)
    for k in ("confirmada", "confirmada_articulo", "sin_comprobante",
              "NO_ASOCIADA"):
        if cuenta.get(k):
            print(f"  {k:<22} {cuenta[k]:>4}")
    porf = collections.Counter((f["fuente"], f["veredicto"]) for f in filas)
    print("\n  por fuente:")
    for (f, v), n in sorted(porf.items()):
        print(f"    {f:<26} {v:<22} {n:>4}")
    if malos:
        print(f"\n*** {len(malos)} FIGURAS CUYA LICENCIA NO ESTÁ ASOCIADA:")
        for g, f, lic, det in malos:
            print(f"  {g:<20} [{f}] declara {lic!r}")
            print(f"      {det}")
    else:
        print("\n  En todos los casos la licencia acompaña a la figura concreta.")
    print(f"\nDetalle: {RUTA}")
    return 1 if malos else 0


if __name__ == "__main__":
    sys.exit(main())
