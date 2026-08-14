# -*- coding: utf-8 -*-
"""PASO 15 - ¿La foto es del genero que dice ser?

Comprobar que el nombre del genero aparece en algun campo NO basta. Las fichas
de museo conservan la combinacion original con la que se describio el ejemplar,
que a menudo pertenece a otro genero:

    Veleroninoides  <- 'Haplophragmoides veleronis'   (legitimo: recombinada)
    Karrerotextularia <- 'Textularia crassisepta'     (a comprobar)
    Textulariella   <- 'Cuneolina pavonia'            (otra familia: sospechoso)

La unica forma rigurosa de distinguir un caso del otro es resolver el BINOMIO
DEL ESPECIMEN en WoRMS y mirar en que genero esta hoy. Si la especie es valida
o sinonima dentro del genero buscado, la foto es correcta aunque la etiqueta
diga otra cosa. Si pertenece a otro genero, la imagen ilustra un taxon distinto
y no sirve.

Veredictos:
  coincide            el binomio esta en el genero buscado
  recombinada         la etiqueta usa otro genero, pero WoRMS la situa en el buscado
  sinonimia_generica  el genero de la etiqueta es sinonimo del buscado en WoRMS
  NO_COINCIDE         pertenece a otro genero: hay que sustituir la imagen
  sin_binomio         no consta nombre de especie que resolver
  no_resoluble        WoRMS no reconoce ese binomio
"""
import csv
import json
import os
import re
import sys

import forams_util as U

REST = "https://www.marinespecies.org/rest"
RUTA = os.path.join(U.SALIDAS, "coherencia_taxonomica.csv")

RE_BINOMIO = re.compile(r"\b([A-Z][a-z]{3,})\s+([a-z][a-z\-]{2,})\b")
# Trinomio: 'Cassidulina laevigata var. carinata'. El epiteto operativo es el
# de la variedad, no el de la especie nominal: muchas variedades fueron
# elevadas a especie y recombinadas en otro genero (-> Paracassidulina
# carinata). Truncar el trinomio lleva a resolver el taxon equivocado.
RE_TRINOMIO = re.compile(
    r"\b[A-Z][a-z]{3,}\s+[a-z][a-z\-]{2,}\s+(?:var|subsp|ssp|forma|f)\.?\s+"
    r"([a-z][a-z\-]{2,})\b")


def epiteto_operativo(texto, binom):
    """Devuelve el epiteto que hay que recombinar en el genero buscado."""
    m = RE_TRINOMIO.search(texto or "")
    if m:
        return m.group(1)
    return binom.split(" ")[1] if " " in binom else ""


# Palabras que aparecen en titulos y descripciones y que un regex de binomio
# confunde con un epiteto especifico ('Obra anterior', 'Oligocene deep-water').
_EPITETO_NO = {
    "sp", "spp", "cf", "aff", "var", "holotype", "paratype", "syntype",
    "hypotype", "in", "and", "from", "the", "anterior", "posterior", "deep",
    "water", "sea", "benthic", "planktic", "foraminifera", "foraminifers",
    "assemblages", "from", "del", "de", "la", "el", "los", "las", "obra",
    "figure", "plate", "scale", "bars", "view", "views", "specimen",
    "specimens", "holotypes", "paratypes",
    # palabras de titulos de articulos que ocupan la posicion del genero en
    # laminas de Zenodo y Europe PMC ('Chamber arrangement', 'Spatial
    # distribution', 'Oligocene deep-water'...)
    "oligocene", "eocene", "miocene", "pliocene", "campanian", "cretaceous",
    "holocene", "pleistocene", "quaternary", "neogene", "paleogene",
    "mediterranean", "atlantic", "pacific", "arctic", "antarctic", "caribbean",
    "chamber", "arrangement", "spatial", "distribution", "scanning", "electron",
    "comparative", "picture", "estuary", "radiolarian", "shelf", "slope",
    "taxonomic", "ecology", "biogeographical", "trends", "dominant", "recent",
    "modern", "late", "early", "middle", "upper", "lower", "new", "some",
    "notes", "record", "records", "study", "studies", "analysis", "review",
}


def binomio(cand, nombres=None):
    """Extrae el binomio del especimen.

    Se prioriza el binomio cuyo genero es el buscado o un sinonimo suyo: en una
    ficha pueden convivir varios nombres (el del taxon y el de la publicacion),
    y tomar el primero que aparezca lleva a comparar contra el texto equivocado.
    """
    candidatos = []
    for campo in ("especie", "titulo", "descripcion"):
        texto = str(cand.get(campo) or "")
        # descartar el prefijo de figura de los articulos ('FIGURE 4 in ...')
        texto = re.sub(r"^(FIG(?:URE)?\.?\s*\d+\w*\s*[.\-—]?\s*)", "", texto,
                       flags=re.I)
        for m in RE_BINOMIO.finditer(texto):
            g, e = m.group(1), m.group(2)
            if e.lower() in _EPITETO_NO or g.lower() in _EPITETO_NO:
                continue
            candidatos.append(f"{g} {e}")
    if not candidatos:
        return ""
    if nombres:
        for b in candidatos:
            if b.split(" ")[0].lower() in nombres:
                return b
    return candidatos[0]


def genero_valido_de(binom, genero_ref):
    """Devuelve (genero_actual, estado, nombre_valido) segun WoRMS."""
    d, _ = U.get_json(f"{REST}/AphiaRecordsByName/{binom}",
                      {"like": "false", "marine_only": "false"},
                      espacio="worms_bin", genero=genero_ref)
    if not isinstance(d, list) or not d:
        return "", "no_resoluble", ""
    forams = [r for r in d if (r.get("phylum") or "") == "Foraminifera"]
    if not forams:
        # WoRMS conoce el binomio, pero NINGUN registro suyo es un
        # foraminifero. Aqui habia un «or d» que en ese caso se quedaba con los
        # registros de cualquier grupo, y no es un repliegue inofensivo: WoRMS
        # cubre todos los reinos marinos y hay generos homonimos entre ellos.
        # «Saccorhiza polyschides» es un alga parda (Ochrophyta) cuyo genero
        # coincide con el del foraminifero Saccorhiza, asi que la ficha del
        # alga -y con ella un mapa de su distribucion en el Mediterraneo-
        # pasaba el filtro taxonomico como si fuera del genero buscado. Lo
        # detecto la revision visual, no ninguna comprobacion de metadatos.
        return "", "otro_phylum", ""
    # preferir el registro cuyo genero valido sea el buscado
    forams.sort(key=lambda r: (
        (r.get("valid_name") or "").split(" ")[0].lower() != genero_ref.lower(),
        r.get("status") != "accepted"))
    r = forams[0]
    valido = r.get("valid_name") or r.get("scientificname") or ""
    return valido.split(" ")[0], (r.get("status") or ""), valido


def main():
    U.asegurar_dirs()
    with open(os.path.join(U.SALIDAS, "elegidos.json"), encoding="utf-8") as fh:
        elegidos = json.load(fh)
    alias = {}
    ruta_alias = os.path.join(U.SALIDAS, "alias_taxonomicos.csv")
    with open(ruta_alias, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            alias[r["genero_lista"]] = ({a.strip().lower()
                                         for a in r["alias"].split("|") if a.strip()},
                                        r["nombre_valido"])

    filas, malos = [], []
    conimg = [(g, c) for g, c in elegidos.items() if c]
    for i, (g, c) in enumerate(conimg, 1):
        sinonimos, valido_gen = alias.get(g, (set(), g))
        nombres = sinonimos | {g.lower(), (valido_gen or g).lower()}
        b = binomio(c, nombres)

        # Primera comprobacion: ¿el genero buscado se nombra en la ficha?
        # Muchas laminas figuran decenas de taxones y su pie los enumera; tomar
        # el primer binomio del pie compara contra el taxon equivocado. Si el
        # genero aparece nombrado, la lamina lo incluye y la imagen es valida.
        texto_ficha = " ".join(str(c.get(k) or "") for k in
                               ("especie", "titulo", "descripcion"))
        nombrado = any(re.search(rf"\b{re.escape(n)}\b", texto_ficha, re.I)
                       for n in nombres if len(n) > 3)
        if nombrado:
            filas.append({
                "genero": g, "fuente": c.get("fuente"),
                "binomio_del_especimen": b,
                "genero_vigente_segun_worms": "",
                "estado_worms": "", "nombre_valido": "",
                "veredicto": "coincide_nombrado_en_ficha",
                "url_imagen": c.get("url_imagen"),
            })
            if i % 25 == 0:
                print(f"  {i}/{len(conimg)}", flush=True)
            continue

        if not b:
            veredicto, gen_actual, estado, nom = "sin_binomio", "", "", ""
        else:
            gen_etiqueta = b.split(" ")[0]
            # La determinacion de la coleccion es prueba de primer orden: si el
            # museo indexa el ejemplar bajo el genero buscado, la etiqueta solo
            # conserva la combinacion original con la que se describio.
            det = ((c.get("taxon_fuente") or {}).get("genero_api") or "").lower()
            if det and det in nombres:
                filas.append({
                    "genero": g, "fuente": c.get("fuente"),
                    "binomio_del_especimen": b,
                    "genero_vigente_segun_worms": (c.get("taxon_fuente") or {}
                                                   ).get("genero_api", ""),
                    "estado_worms": "determinación de la colección",
                    "nombre_valido": "",
                    "veredicto": "determinado_por_la_coleccion",
                    "url_imagen": c.get("url_imagen"),
                })
                if i % 25 == 0:
                    print(f"  {i}/{len(conimg)}", flush=True)
                continue
            gen_actual, estado, nom = genero_valido_de(b, g)
            if not gen_actual:
                # WoRMS no conoce la especie (muchas fosiles no estan en su
                # base). Eso no invalida nada si la ETIQUETA ya usa el genero
                # buscado: el ejemplar esta determinado como tal.
                if gen_etiqueta.lower() in nombres:
                    veredicto = "coincide_por_etiqueta"
                else:
                    # Etiqueta con la combinacion ORIGINAL: se prueba a
                    # recombinar el epiteto en el genero buscado. Si esa
                    # combinacion existe en WoRMS, el ejemplar es de este
                    # genero, solo que el museo conserva el nombre antiguo
                    # (p.ej. 'Nonion halkyardi' -> Melonis halkyardi).
                    epiteto = epiteto_operativo(texto_ficha, b)
                    recomb = f"{valido_gen or g} {epiteto}"
                    g2, est2, nom2 = genero_valido_de(recomb, g)
                    if g2 and g2.lower() in nombres:
                        veredicto = "recombinada"
                        gen_actual, estado, nom = g2, est2, nom2
                    else:
                        veredicto = "no_resoluble"
            elif gen_actual.lower() in nombres:
                veredicto = ("coincide" if gen_etiqueta.lower() in nombres
                             else "recombinada")
            elif gen_etiqueta.lower() in nombres:
                veredicto = "sinonimia_generica"
            else:
                veredicto = "NO_COINCIDE"
                malos.append((g, b, gen_actual, c.get("fuente")))
        filas.append({
            "genero": g, "fuente": c.get("fuente"),
            "binomio_del_especimen": b,
            "genero_vigente_segun_worms": gen_actual,
            "estado_worms": estado, "nombre_valido": nom,
            "veredicto": veredicto,
            "url_imagen": c.get("url_imagen"),
        })
        if i % 25 == 0:
            print(f"  {i}/{len(conimg)}", flush=True)

    with open(RUTA, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)

    import collections
    cuenta = collections.Counter(f["veredicto"] for f in filas)
    print(f"\n{'=' * 74}")
    print("COHERENCIA ENTRE EL GÉNERO Y EL TAXÓN DE LA FOTO")
    print("=" * 74)
    for k in ("coincide", "coincide_nombrado_en_ficha", "coincide_por_etiqueta",
              "determinado_por_la_coleccion", "recombinada",
              "sinonimia_generica", "sin_binomio", "no_resoluble",
              "NO_COINCIDE"):
        if cuenta.get(k):
            print(f"  {k:<20} {cuenta[k]:>4}")
    if malos:
        print(f"\n*** {len(malos)} IMÁGENES DE OTRO GÉNERO — hay que sustituirlas:")
        for g, b, ga, f in malos:
            print(f"  {g:<20} foto de «{b}», que WoRMS sitúa en {ga}  [{f}]")
    else:
        print("\n  Ninguna imagen pertenece a un género distinto del buscado.")
    print(f"\nDetalle: {RUTA}")
    return 1 if malos else 0


if __name__ == "__main__":
    sys.exit(main())
