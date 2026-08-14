# -*- coding: utf-8 -*-
"""PASO 2b - Re-sondas de los tres puntos donde la sonda inicial NO hallo
el campo de licencia donde se esperaba.

A) Smithsonian : 'usage.access' no aparecio. Solo salio 'metadata_usage.access',
                 que es la licencia de los METADATOS, no la de la imagen.
                 Hay que forzar registros CON media y ver donde vive la licencia
                 de la imagen.
B) Europe PMC  : el <license> existe en el fullTextXML pero los regex de version
                 devolvieron vacio. Hay que ver el bloque crudo.
C) PANGAEA     : la busqueda devuelve HTML sin licencia. Verificar que el paso
                 OAI-PMH sobre un DOI REAL de la busqueda si la trae.
"""
import json
import os
import re

import forams_util as U

SONDA = "Uvigerina"
DESTINO = os.path.join(U.SALIDAS, "validacion_apis")


def guardar(nombre, datos):
    os.makedirs(DESTINO, exist_ok=True)
    with open(os.path.join(DESTINO, f"{nombre}.json"), "w", encoding="utf-8") as fh:
        json.dump(datos, fh, indent=1, ensure_ascii=False)


def crudo(obj, limite=2200):
    t = json.dumps(obj, indent=1, ensure_ascii=False)
    return t if len(t) <= limite else t[:limite] + "\n... [recortado]"


def cab(t):
    print("\n" + "=" * 78)
    print(t)
    print("=" * 78)


# ------------------------------------------------------------------------- A
def resonda_smithsonian():
    cab("A. SMITHSONIAN - buscar registros QUE SI TENGAN media")
    clave = os.environ.get("SI_API_KEY") or "DEMO_KEY"
    print(f"clave usada: {'SI_API_KEY del entorno' if clave != 'DEMO_KEY' else 'DEMO_KEY (limitada)'}")

    consultas = [
        ('q con filtro de media', f'{SONDA} AND online_media_type:"Images"'),
        ('q con unidad NMNHPALEO', f'{SONDA} AND unit_code:"NMNHPALEO" AND online_media_type:"Images"'),
        ('q simple', SONDA),
    ]
    hallazgo = None
    for etiqueta, q in consultas:
        d, _ = U.get_json("https://api.si.edu/openaccess/api/v1.0/search",
                          {"q": q, "rows": 20, "api_key": clave},
                          espacio="probe_si2", genero=SONDA)
        if not d:
            print(f"  [{etiqueta}] SIN RESPUESTA")
            continue
        resp = d.get("response") or {}
        filas = resp.get("rows") or []
        con_media = []
        for f in filas:
            dn = ((f.get("content") or {}).get("descriptiveNonRepeating") or {})
            om = dn.get("online_media") or {}
            if om.get("media"):
                con_media.append((f, om))
        print(f"  [{etiqueta}] rowCount={resp.get('rowCount')} filas={len(filas)} "
              f"con online_media={len(con_media)}")
        if con_media and hallazgo is None:
            hallazgo = (etiqueta, q, d, con_media)

    if not hallazgo:
        print("\n  >> Ningun registro con online_media. Con DEMO_KEY el indice "
              "devuelto es parcial; hace falta SI_API_KEY real para concluir.")
        return
    etiqueta, q, d, con_media = hallazgo
    guardar("smithsonian_con_media", d)
    f, om = con_media[0]
    print(f"\n  consulta que funciono: {q!r}")
    print(f"  titulo: {f.get('title')}")
    print(f"  mediaCount = {om.get('mediaCount')}")
    print("\n--- JSON CRUDO: online_media.media[0] ---")
    print(crudo(om["media"][0], 1800))
    accesos = []
    for f2, om2 in con_media:
        for m in om2.get("media") or []:
            accesos.append((m.get("usage") or {}).get("access"))
    print(f"\n  media[].usage.access observados: {accesos}")
    metas = [(((x.get('content') or {}).get('descriptiveNonRepeating') or {})
              .get('metadata_usage') or {}).get('access')
             for x, _ in con_media]
    print(f"  metadata_usage.access observados: {metas}")
    print("\n  >> DISTINCION CRITICA: metadata_usage.access es la licencia del "
          "REGISTRO; media[].usage.access es la de la IMAGEN. Solo vale la segunda.")


# ------------------------------------------------------------------------- B
def resonda_europepmc():
    cab("B. EUROPE PMC - bloque <license> crudo y como sacar la version")
    d, _ = U.get_json("https://www.ebi.ac.uk/europepmc/webservices/rest/search",
                      {"query": f'"{SONDA}" AND OPEN_ACCESS:y AND HAS_FT:y',
                       "format": "json", "resultType": "core", "pageSize": 5},
                      espacio="probe_epmc", genero=SONDA)
    res = ((d or {}).get("resultList") or {}).get("result") or []
    for r in res[:3]:
        pmcid = r.get("pmcid")
        if not pmcid:
            continue
        xml, _ = U.get_json(
            f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML",
            espacio="probe_epmc", genero=SONDA, esperar_json=False)
        if not xml:
            print(f"  {pmcid}: sin fullTextXML")
            continue
        print(f"\n  --- {pmcid} | license del search = {r.get('license')!r} ---")
        bloque = re.search(r"<permissions>.*?</permissions>", xml, re.S)
        if bloque:
            print("  --- <permissions> CRUDO ---")
            print("  " + bloque.group(0)[:1400].replace("\n", "\n  "))
        else:
            lic = re.search(r"<license\b.*?</license>", xml, re.S)
            print("  --- <license> CRUDO ---")
            print("  " + (lic.group(0)[:1200] if lic else "no hallado"))
        # atributos reales del tag <license>
        tag = re.search(r"<license\b([^>]*)>", xml)
        print(f"  atributos del tag <license>: {tag.group(1)!r}" if tag else
              "  sin tag <license>")
        urls = re.findall(r"https?://creativecommons\.org/[^\s\"'<>]+", xml)
        print(f"  URLs creativecommons.org en el XML: {sorted(set(urls))[:5]}")
        guardar(f"europepmc_permissions_{pmcid}",
                {"license_search": r.get("license"),
                 "permissions_xml": bloque.group(0) if bloque else None,
                 "cc_urls": sorted(set(urls))})


# ------------------------------------------------------------------------- C
def resonda_pangaea():
    cab("C. PANGAEA - OAI-PMH sobre un DOI REAL de la busqueda de Uvigerina")
    d, _ = U.get_json("https://www.pangaea.de/advanced/search.php",
                      {"q": SONDA, "count": 5, "offset": 0,
                       "mime": "application/json"},
                      espacio="probe_pangaea", genero=SONDA)
    uris = [r.get("URI") for r in (d or {}).get("results", []) if r.get("URI")]
    print(f"  DOIs devueltos por la busqueda: {uris}")
    if not uris:
        print("  sin DOIs")
        return
    doi = uris[0].replace("doi:", "")
    oai, _ = U.get_json("https://ws.pangaea.de/oai/provider",
                        {"verb": "GetRecord", "metadataPrefix": "datacite4",
                         "identifier": f"oai:pangaea.de:doi:{doi}"},
                        espacio="probe_pangaea", genero=SONDA, esperar_json=False)
    if not oai:
        print("  OAI no respondio")
        return
    print(f"\n  --- {doi} ---")
    bloque = re.search(r"<rightsList>.*?</rightsList>", oai, re.S)
    print("  --- <rightsList> CRUDO ---")
    print("  " + (bloque.group(0) if bloque else "NO HAY rightsList en este dataset"))
    print(f"  rightsURI: {re.findall(r'rightsURI=\"([^\"]+)\"', oai)}")
    guardar("pangaea_oai_uvigerina",
            {"doi": doi, "rightsList": bloque.group(0) if bloque else None})
    print("\n  >> La licencia PANGAEA es del DATASET. Requiere 2 pasos: "
          "buscar -> OAI GetRecord por DOI.")


def main():
    U.asegurar_dirs()
    for f in (resonda_smithsonian, resonda_europepmc, resonda_pangaea):
        try:
            f()
        except Exception as exc:
            print(f"\n!! FALLO {f.__name__}: {type(exc).__name__}: {exc}")
            U.log_error(SONDA, f.__name__, f"{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    main()
