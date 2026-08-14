# -*- coding: utf-8 -*-
"""PASO 5d - Resolver el taxon de la imagen contra el campo autoritativo.

Problema detectado en la revision del entregable: 58 filas salian sin 'Especie
de la imagen usada' y en algunas el credito mostraba OTRO genero. Ejemplo:
Rhabdamminella con el titulo 'Marsipella cylindrica Brady, 1882'.

No era un error de asignacion sino de campo leido:
  - GBIF  : 'scientificName' es el nombre VERBATIM de la etiqueta; el nombre
            vigente esta en 'acceptedScientificName' / 'species'. Para ese
            registro: acceptedScientificName = 'Rhabdamminella cylindrica',
            taxonomicStatus = SYNONYM. El ejemplar SI es del genero buscado.
  - iDigBio: el registro de especimen lleva indexTerms.genus con la
            determinacion vigente, mientras dcterms:title conserva la etiqueta
            original del museo ('Haplophragmoides veleronis' para un
            Veleroninoides).

Aqui se consulta ese campo, se rellena la especie y se anota la discrepancia de
etiqueta, que es informacion util para el pie de figura. Si el genero
autoritativo NO coincide con el buscado ni con sus alias, se marca para
revision manual en vez de darlo por bueno.
"""
import csv
import json
import os
import re

import forams_util as U


def alias_por_genero():
    ruta = os.path.join(U.SALIDAS, "alias_taxonomicos.csv")
    d = {}
    with open(ruta, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            d[r["genero_lista"]] = {a.strip().lower()
                                    for a in r["alias"].split("|") if a.strip()}
    return d


def _binomio(texto, genero=None):
    if not texto:
        return ""
    t = re.sub(r"\s+", " ", str(texto)).strip()
    m = re.match(r"^([A-Z][a-z]+)\s+([a-z][a-z\-]{2,})", t)
    if m:
        return f"{m.group(1)} {m.group(2)}"
    return t[:60]


def taxon_gbif(cand):
    clave = (cand.get("_crudo") or {}).get("occurrence_key")
    if not clave:
        return None
    d, _ = U.get_json(f"https://api.gbif.org/v1/occurrence/{clave}",
                      espacio="gbif_tax", genero=cand.get("genero", "-"))
    if not d:
        return None
    return {
        "genero_api": (d.get("genus") or "").strip(),
        "nombre_vigente": (d.get("species") or d.get("acceptedScientificName")
                           or "").strip(),
        "etiqueta": (d.get("scientificName") or "").strip(),
        "estado": (d.get("taxonomicStatus") or "").strip(),
        "campo": "GBIF acceptedScientificName/species",
    }


def taxon_idigbio(cand):
    crudo = cand.get("_crudo") or {}
    recs = ((crudo.get("indexTerms") or {}).get("records")) or []
    if not recs:
        return None
    d, _ = U.get_json(f"https://search.idigbio.org/v2/view/records/{recs[0]}",
                      espacio="idigbio_tax", genero=cand.get("genero", "-"))
    if not d:
        return None
    idx = d.get("indexTerms") or {}
    dat = d.get("data") or {}
    gen = (idx.get("genus") or "").strip()
    # OJO: indexTerms.scientificname es el binomio de la ETIQUETA, no el
    # nombre vigente. El genero vigente vive en indexTerms.genus. Confundirlos
    # hace que la columna de especie muestre otro genero sin explicacion.
    etiqueta = (dat.get("dwc:scientificName")
                or idx.get("scientificname") or "").strip()
    return {
        "genero_api": gen.capitalize(),
        "nombre_vigente": etiqueta,      # no se inventa una combinacion nueva
        "etiqueta": etiqueta,
        "estado": "",
        "campo": "iDigBio indexTerms.genus del registro de espécimen",
    }


RESOLUTORES = {"GBIF": taxon_gbif, "iDigBio": taxon_idigbio}


def main():
    U.asegurar_dirs()
    ruta = os.path.join(U.SALIDAS, "elegidos.json")
    with open(ruta, encoding="utf-8") as fh:
        elegidos = json.load(fh)
    alias = alias_por_genero()

    n_resueltos = n_rellenados = n_discrepancia = n_revisar = 0
    for genero, c in elegidos.items():
        if not c:
            continue
        fn = RESOLUTORES.get(c.get("fuente"))
        if not fn:
            continue
        try:
            t = fn(c)
        except Exception as exc:
            U.log_error(genero, "paso5d", f"{type(exc).__name__}: {exc}")
            continue
        if not t:
            continue
        n_resueltos += 1
        # idempotencia: quitar las notas que puso una ejecucion anterior de
        # este mismo paso, para no acumularlas al reejecutar
        previas = c.get("obs_extra") or []
        if isinstance(previas, str):
            previas = [previas]
        c["obs_extra"] = [n for n in previas
                          if "etiquetado como" not in n
                          and "REVISAR: el género declarado" not in n]

        nombres = alias.get(genero, set()) | {genero.lower()}
        gen_api = (t["genero_api"] or "").lower()
        coincide = gen_api in nombres if gen_api else False

        vigente = _binomio(t["nombre_vigente"])
        etiqueta = _binomio(t["etiqueta"])
        if vigente and not c.get("especie"):
            c["especie"] = vigente
            n_rellenados += 1
        elif vigente:
            c["especie"] = vigente

        notas = []
        # La comparacion que importa es GENERO DE LA ETIQUETA vs GENERO VIGENTE
        # que declara la fuente. Comparar dos veces el mismo campo no detecta
        # nada: en iDigBio la etiqueta y 'scientificname' son lo mismo.
        gen_etiqueta = etiqueta.split()[0] if etiqueta else ""
        if (gen_etiqueta and t["genero_api"]
                and gen_etiqueta.lower() != t["genero_api"].lower()):
            n_discrepancia += 1
            notas.append(f"el ejemplar está etiquetado como «{etiqueta}» "
                         f"(combinación original); {t['campo']} lo sitúa en el "
                         f"género {t['genero_api']}. Citar la imagen indicando "
                         f"ambas denominaciones")
        if not coincide:
            n_revisar += 1
            notas.append(f"REVISAR: el género declarado por la fuente "
                         f"({t['genero_api'] or 'sin dato'}) no coincide con "
                         f"{genero} ni con sus sinónimos en WoRMS; confirmar "
                         f"la determinación antes de publicar")
        if notas:
            c.setdefault("obs_extra", [])
            if isinstance(c["obs_extra"], str):
                c["obs_extra"] = [c["obs_extra"]]
            c["obs_extra"].extend(notas)
        c["taxon_fuente"] = t

    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(elegidos, fh, indent=1, ensure_ascii=False, default=str)

    con = sum(1 for c in elegidos.values() if c)
    sin_esp = sum(1 for c in elegidos.values()
                  if c and not str(c.get("especie") or "").strip())
    print(f"{'=' * 74}")
    print(f"Candidatos de GBIF/iDigBio resueltos      : {n_resueltos}")
    print(f"Celdas 'Especie' rellenadas               : {n_rellenados}")
    print(f"Con etiqueta de museo en otra combinación : {n_discrepancia}")
    print(f"MARCADOS PARA REVISIÓN (género no cuadra) : {n_revisar}")
    print(f"Filas con imagen aún sin especie          : {sin_esp} / {con}")
    print("=" * 74)


if __name__ == "__main__":
    main()
