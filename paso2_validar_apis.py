# -*- coding: utf-8 -*-
"""PASO 2 - Validacion de APIs. Una llamada de prueba por fuente con 'Uvigerina'.

No cosecha nada. Solo comprueba, contra la respuesta real:
  - que la peticion funciona
  - que el campo de licencia existe y se llama como esperamos
  - si la API devuelve VERSION de licencia y URL, o solo un nombre suelto

Vuelca el JSON crudo a salidas/validacion_apis/{fuente}.json
"""
import json
import os
import re
import sys

import forams_util as U

SONDA = "Uvigerina"
DESTINO = os.path.join(U.SALIDAS, "validacion_apis")

RE_VERSION = re.compile(r"\b\d\.\d\b")


def guardar(nombre, datos):
    os.makedirs(DESTINO, exist_ok=True)
    with open(os.path.join(DESTINO, f"{nombre}.json"), "w", encoding="utf-8") as fh:
        json.dump(datos, fh, indent=1, ensure_ascii=False)


def crudo(obj, limite=2600):
    t = json.dumps(obj, indent=1, ensure_ascii=False)
    return t if len(t) <= limite else t[:limite] + "\n... [recortado]"


def cab(titulo):
    print("\n" + "=" * 78)
    print(titulo)
    print("=" * 78)


def diagnostico(valores):
    """Informa si los textos de licencia traen version y URL."""
    valores = [v for v in valores if v]
    if not valores:
        return "  >> NO se obtuvo ningun valor de licencia en esta sonda"
    con_ver = sum(1 for v in valores if RE_VERSION.search(str(v)))
    con_url = sum(1 for v in valores if "http" in str(v).lower())
    return (f"  >> valores={len(valores)} | con version numerica={con_ver} "
            f"| con URL={con_url}")


# ---------------------------------------------------------------- Smithsonian
def sonda_smithsonian():
    cab("1. SMITHSONIAN OPEN ACCESS  -  campo esperado: usage.access")
    clave = os.environ.get("SI_API_KEY") or "DEMO_KEY"
    if clave == "DEMO_KEY":
        print("AVISO: SI_API_KEY no esta definida; se prueba con DEMO_KEY "
              "(limite muy bajo). Registrar clave en https://api.data.gov/signup/")
    d, _ = U.get_json("https://api.si.edu/openaccess/api/v1.0/search",
                      {"q": SONDA, "rows": 5, "api_key": clave},
                      espacio="probe_si", genero=SONDA)
    guardar("smithsonian", d)
    if not d:
        print("SIN RESPUESTA - revisar clave/red. Ver salidas/errores.log")
        return
    print(f"claves de nivel superior: {list(d.keys())}")
    resp = (d.get("response") or {})
    filas = resp.get("rows") or []
    print(f"rowCount={resp.get('rowCount')}  message={d.get('message')}  "
          f"filas devueltas={len(filas)}")
    if not filas:
        print("Sin filas.")
        return
    r0 = filas[0]
    print("\n--- JSON CRUDO, primer registro (recortado) ---")
    print(crudo(r0))
    descr = (r0.get("content") or {}).get("descriptiveNonRepeating") or {}
    print("\ncampos de interes del primer registro:")
    print(f"  content.descriptiveNonRepeating.online_media.mediaCount = "
          f"{(descr.get('online_media') or {}).get('mediaCount')}")
    medios = (descr.get("online_media") or {}).get("media") or []
    if medios:
        print("  online_media.media[0] CRUDO:")
        print(crudo(medios[0], 1200))
    usos = []
    for f in filas:
        dn = ((f.get("content") or {}).get("descriptiveNonRepeating") or {})
        for m in (dn.get("online_media") or {}).get("media") or []:
            usos.append(((m.get("usage") or {}).get("access")))
    print(f"\n  usage.access observados: {usos}")
    print(diagnostico(usos))
    print("  NOTA: 'CC0' aqui llega SIN version ni URL -> hay que fijar "
          "'CC0 1.0' + URL desde la ficha del objeto.")


# ----------------------------------------------------------------------- GBIF
def sonda_gbif():
    cab("2. GBIF  -  campo esperado: media[].license")
    d, _ = U.get_json("https://api.gbif.org/v1/occurrence/search",
                      {"q": SONDA, "mediaType": "StillImage", "limit": 5},
                      espacio="probe_gbif", genero=SONDA)
    guardar("gbif", d)
    if not d:
        print("SIN RESPUESTA.")
        return
    print(f"claves: {list(d.keys())}  count={d.get('count')}  "
          f"resultados={len(d.get('results') or [])}")
    res = d.get("results") or []
    if not res:
        print("Sin resultados.")
        return
    r0 = res[0]
    print(f"\nprimer registro: genus={r0.get('genus')} sp={r0.get('scientificName')} "
          f"inst={r0.get('institutionCode')} basis={r0.get('basisOfRecord')}")
    print(f"  license (nivel ocurrencia) = {r0.get('license')!r}")
    print("\n--- JSON CRUDO, media[0] del primer registro ---")
    print(crudo((r0.get("media") or [{}])[0], 1400))
    lics = [m.get("license") for r in res for m in (r.get("media") or [])]
    ocur = [r.get("license") for r in res]
    print(f"\n  media[].license observados : {lics}")
    print(f"  occurrence.license observados: {ocur}")
    print(diagnostico(lics + ocur))


# -------------------------------------------------------------------- PANGAEA
def sonda_pangaea():
    cab("3. PANGAEA  -  licencia a nivel de dataset")
    intentos = [
        ("busqueda JSON", "https://www.pangaea.de/advanced/search.php",
         {"q": SONDA, "count": 5, "offset": 0, "mime": "application/json"}),
        ("busqueda JSON alt", "https://www.pangaea.de/advanced/search.php",
         {"q": SONDA, "count": 5, "offset": 0, "format": "json"}),
    ]
    d = None
    for etiqueta, url, params in intentos:
        d, _ = U.get_json(url, params, espacio="probe_pangaea", genero=SONDA)
        print(f"  intento '{etiqueta}': {'OK' if d else 'sin JSON'}")
        if d:
            break
    guardar("pangaea_busqueda", d)
    if d:
        print(f"claves: {list(d.keys()) if isinstance(d, dict) else type(d)}")
        print("\n--- JSON CRUDO (recortado) ---")
        print(crudo(d, 2200))
    else:
        print("  La busqueda no devolvio JSON utilizable.")

    # metadatos de un dataset concreto via OAI-PMH (Dublin Core -> dc:rights)
    oai, _ = U.get_json("https://ws.pangaea.de/oai/provider",
                        {"verb": "GetRecord", "metadataPrefix": "datacite4",
                         "identifier": "oai:pangaea.de:doi:10.1594/PANGAEA.745371"},
                        espacio="probe_pangaea", genero=SONDA, esperar_json=False)
    guardar("pangaea_oai", {"xml": oai[:6000] if oai else None})
    print("\n--- OAI-PMH GetRecord (XML crudo, recortado) ---")
    if oai:
        print(oai[:1800])
        print("\n  etiquetas de derechos presentes: "
              f"{re.findall(r'<(rights[^ >]*)', oai)[:8]}")
        print(f"  rightsURI observados: {re.findall(r'rightsURI=\"([^\"]+)\"', oai)[:5]}")
    else:
        print("  OAI-PMH no respondio.")


# ----------------------------------------------------------------- Europe PMC
def sonda_europepmc():
    cab("4. EUROPE PMC  -  campo esperado: license")
    d, _ = U.get_json("https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                      {"query": f'"{SONDA}" AND OPEN_ACCESS:y AND HAS_FT:y',
                       "format": "json", "resultType": "core", "pageSize": 5},
                      espacio="probe_epmc", genero=SONDA)
    guardar("europepmc_busqueda", d)
    if not d:
        print("SIN RESPUESTA.")
        return
    res = ((d.get("resultList") or {}).get("result")) or []
    print(f"hitCount={d.get('hitCount')}  resultados={len(res)}")
    if not res:
        return
    r0 = res[0]
    claves = ["id", "source", "pmcid", "title", "license", "isOpenAccess",
              "inEPMC", "inPMC", "authorString", "journalTitle",
              "firstPublicationDate", "copyrightStatement"]
    print("\n--- JSON CRUDO, campos relevantes del primer resultado ---")
    print(crudo({k: r0.get(k) for k in claves if k in r0}, 1800))
    lics = [r.get("license") for r in res]
    print(f"\n  license observados: {lics}")
    print(diagnostico(lics))
    print("  NOTA: llega como 'cc by' / 'cc-by' SIN version ni URL -> la version "
          "hay que leerla del articulo (ali:license_ref en el fullTextXML).")

    # como se localizan las figuras y su declaracion de derechos
    pmcid = next((r.get("pmcid") for r in res if r.get("pmcid")), None)
    if pmcid:
        xml, _ = U.get_json(
            f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML",
            espacio="probe_epmc", genero=SONDA, esperar_json=False)
        guardar("europepmc_fulltext", {"pmcid": pmcid,
                                       "xml_recorte": xml[:8000] if xml else None})
        print(f"\n--- fullTextXML de {pmcid} ---")
        if xml:
            print(f"  longitud XML: {len(xml)} car.")
            print(f"  <license> presente: {'<license' in xml}")
            print(f"  license_ref: {re.findall(r'license_ref[^>]*>([^<]+)<', xml)[:3]}")
            print(f"  xlink:href de licencia: "
                  f"{re.findall(r'<license[^>]*xlink:href=\"([^\"]+)\"', xml)[:3]}")
            graficos = re.findall(r'<graphic[^>]*xlink:href="([^"]+)"', xml)
            print(f"  graphic xlink:href (n={len(graficos)}): {graficos[:5]}")
            fig = re.search(r"<fig\b.*?</fig>", xml, re.S)
            print("\n  --- primer bloque <fig> CRUDO (aqui se lee el pie y la "
                  "posible nota de derechos de terceros) ---")
            print((fig.group(0)[:1500] + " ...") if fig else "  sin <fig>")
        else:
            print("  fullTextXML no disponible.")


# ------------------------------------------------------------ Wikimedia Commons
def sonda_commons():
    cab("5. WIKIMEDIA COMMONS  -  campo esperado: extmetadata.LicenseShortName")
    d, _ = U.get_json("https://commons.wikimedia.org/w/api.php",
                      {"action": "query", "generator": "search",
                       "gsrsearch": f"{SONDA} foraminifera", "gsrnamespace": 6,
                       "gsrlimit": 5, "prop": "imageinfo",
                       "iiprop": "url|size|mime|extmetadata|user",
                       "format": "json", "formatversion": 2},
                      espacio="probe_commons", genero=SONDA)
    guardar("commons", d)
    if not d:
        print("SIN RESPUESTA.")
        return
    paginas = (d.get("query") or {}).get("pages") or []
    print(f"paginas devueltas: {len(paginas)}")
    if not paginas:
        print("Sin resultados.")
        return
    p0 = paginas[0]
    ii = (p0.get("imageinfo") or [{}])[0]
    em = ii.get("extmetadata") or {}
    print(f"\ntitulo: {p0.get('title')}  {ii.get('width')}x{ii.get('height')} "
          f"{ii.get('mime')}")
    print("\n--- JSON CRUDO: extmetadata completo del primer archivo ---")
    print(crudo(em, 2600))
    print(f"\n  claves de extmetadata: {sorted(em.keys())}")
    for k in ("LicenseShortName", "License", "UsageTerms", "LicenseUrl",
              "Artist", "Credit", "ObjectName", "Attribution", "AttributionRequired",
              "Copyrighted", "Restrictions"):
        v = (em.get(k) or {}).get("value")
        print(f"  {k:<20} = {str(v)[:110]!r}")
    cortos = [((pg.get('imageinfo') or [{}])[0].get('extmetadata') or {})
              .get('LicenseShortName', {}).get('value') for pg in paginas]
    print(f"\n  LicenseShortName observados: {cortos}")
    print(diagnostico(cortos))
    urls = [((pg.get('imageinfo') or [{}])[0].get('extmetadata') or {})
            .get('LicenseUrl', {}).get('value') for pg in paginas]
    print(f"  LicenseUrl observados      : {urls}")


# --------------------------------------------------------------------- Zenodo
def sonda_zenodo():
    cab("6. ZENODO  -  campo esperado: metadata.license")
    d, _ = U.get_json("https://zenodo.org/api/records",
                      {"q": SONDA, "size": 5, "type": "image"},
                      espacio="probe_zenodo", genero=SONDA)
    guardar("zenodo", d)
    if not d:
        print("SIN RESPUESTA.")
        return
    hits = ((d.get("hits") or {}).get("hits")) or []
    print(f"total={((d.get('hits') or {}).get('total'))}  devueltos={len(hits)}")
    if not hits:
        return
    md = (hits[0].get("metadata") or {})
    print("\n--- JSON CRUDO: metadata.license y campos vecinos ---")
    print(crudo({"title": md.get("title"), "license": md.get("license"),
                 "rights": md.get("rights"),
                 "resource_type": md.get("resource_type"),
                 "creators": md.get("creators")}, 1600))
    lics = [json.dumps((h.get("metadata") or {}).get("license")) for h in hits]
    print(f"\n  license observados: {lics}")
    print(diagnostico(lics))


# -------------------------------------------------------------------- iDigBio
def sonda_idigbio():
    cab("7. iDigBio  -  campo esperado: indexTerms/data de media records")
    d, _ = U.get_json("https://search.idigbio.org/v2/search/media",
                      {"rq": json.dumps({"genus": SONDA.lower()}), "limit": 5},
                      espacio="probe_idigbio", genero=SONDA)
    guardar("idigbio", d)
    if not d:
        print("SIN RESPUESTA.")
        return
    items = d.get("items") or []
    print(f"itemCount={d.get('itemCount')}  devueltos={len(items)}")
    if not items:
        return
    print("\n--- JSON CRUDO, primer item ---")
    print(crudo(items[0], 2000))
    idx = items[0].get("indexTerms") or {}
    print(f"\n  claves indexTerms: {sorted(idx.keys())}")
    print(f"  rights/license: {idx.get('rights')!r} / {idx.get('license')!r}")


def main():
    U.asegurar_dirs()
    os.makedirs(DESTINO, exist_ok=True)
    sondas = [sonda_smithsonian, sonda_gbif, sonda_pangaea, sonda_europepmc,
              sonda_commons, sonda_zenodo, sonda_idigbio]
    for s in sondas:
        try:
            s()
        except Exception as exc:
            print(f"\n!! FALLO en {s.__name__}: {type(exc).__name__}: {exc}")
            U.log_error(SONDA, s.__name__, f"{type(exc).__name__}: {exc}")
    print("\n" + "=" * 78)
    print(f"JSON crudo completo guardado en: {DESTINO}")
    print("PARADA OBLIGATORIA - revisar antes de construir el cosechador.")


if __name__ == "__main__":
    main()
