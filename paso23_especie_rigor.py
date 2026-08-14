# -*- coding: utf-8 -*-
"""PASO 23 - La especie, con su combinacion vigente, su variedad y su autor.

Lo detecto el autor en Lobatula: la celda «Especie de la imagen usada» decia
«Truncatulina lobatula». Ese nombre existe, pero es la combinacion ORIGINAL, y
su genero es Truncatulina, no Lobatula. Presentarlo como la especie de la
figura de Lobatula es un error taxonomico: WoRMS da ese nombre como unaccepted
y su combinacion vigente es Lobatula lobatula (Walker & Jacob, 1798).

La etiqueta del museo conserva el nombre con el que se describio el ejemplar y
casi nunca se actualiza. Las dos cosas son ciertas y hacen falta las dos, pero
no son intercambiables:

  nombre vigente    el que corresponde al genero que se ilustra, con su autor
                    -> «Lobatula lobatula (Walker & Jacob, 1798)»
  nombre de etiqueta lo que dice literalmente la ficha del ejemplar, con la
                    variedad si la lleva
                    -> «Truncatulina lobatula var. ornata»

Sobre la autoria de las variedades. WoRMS no tiene registro para
«Truncatulina lobatula var. ornata», asi que su autor no se puede recuperar de
ahi y AQUI NO SE INVENTA: se deja el nombre verbatim y se marca que la autoria
de la variedad no consta. Resolver el epiteto de la variedad como si fuera una
especie seria peor que no hacer nada: «Truncatulina ornata» SI existe en WoRMS
y es un taxon distinto (valido: Planulina ornata), de modo que ese atajo
cambiaria el taxon de la ficha sin avisar.

Salida: salidas/especies_rigor.csv y los campos correspondientes en
elegidos.json, que consume el PASO 7.

  python paso23_especie_rigor.py            simula y muestra los cambios
  python paso23_especie_rigor.py --aplicar  escribe elegidos.json
"""
import collections
import csv
import json
import os
import re
import sys

import forams_util as U

REST = "https://www.marinespecies.org/rest"
RUTA_ELEGIDOS = os.path.join(U.SALIDAS, "elegidos.json")
RUTA = os.path.join(U.SALIDAS, "especies_rigor.csv")

# Rangos infraespecificos tal como aparecen en las fichas
_RANGOS = r"(?:var|subsp|ssp|forma|fma|f)\.?"

# 'Truncatulina lobatula var. ornata' y tambien 'Truncatulina lobatula ornata':
# el NMNH escribe la variedad sin el rango con mucha frecuencia.
RE_NOMBRE = re.compile(
    r"\b([A-Z][a-z]{3,})\s+([a-z][a-z\-]{2,})"
    r"(?:\s+(" + _RANGOS + r")?\s*([a-z][a-z\-]{2,}))?")

# Ruido de las fichas de museo que sigue al nombre
_CORTE = re.compile(
    r"\b(USNM|NMNH|holotype|paratype|syntype|hypotype|lectotype|neotype|"
    r"topotype|figured|specimen|slide|sample|station)\b", re.I)

# Palabras que no son epitetos (reutiliza el criterio del PASO 15)
_NO_EPITETO = {
    "sp", "spp", "cf", "aff", "var", "holotype", "paratype", "syntype",
    "hypotype", "type", "types", "and", "the", "from", "with", "new", "sensu",
    "figure", "figures", "plate", "scale", "bar", "bars", "view", "views",
    "specimen", "specimens", "det", "coll", "ex", "in",
}
# El PASO 15 ya mantiene la lista de palabras que ocupan la posicion de un
# epiteto en titulos de articulos ('Chamber arrangement', 'Oligocene deep-water'
# ...). Se reutiliza en vez de duplicarla y dejar que las dos se desincronicen:
# sin ella salian nombres como «Chamber arrangement var. versus».
try:
    from paso15_coherencia_taxonomica import _EPITETO_NO as _EPITETO_NO_15
    _NO_EPITETO |= set(_EPITETO_NO_15)
except ImportError:                                    # pragma: no cover
    pass

# Sin rango explicito ('var.', 'subsp.') un tercer termino en minusculas solo
# es variedad si no es una palabra corriente de titulo.
_NO_INFRA_SIN_RANGO = {
    "holotype", "paratype", "syntype", "hypotype", "lectotype", "neotype",
    "figured", "specimen", "slide", "sample", "station", "versus", "and",
    "from", "with", "the", "of", "in", "new", "sensu", "type",
}


def partes_del_nombre(texto):
    """(genero, especie, rango, epiteto_infra) leidos de la etiqueta."""
    t = str(texto or "").strip()
    t = re.sub(r"^(FIG(?:URE)?\.?\s*\d+\w*\s*[.\-—]?\s*)", "", t, flags=re.I)
    corte = _CORTE.search(t)
    if corte:
        # El corte sirve para quitar la COLA de la etiqueta («Lobatula lobatula
        # USNM CC 123 holotype»), donde el numero de catalogo puede arrastrar
        # falsos epitetos. Cuando el catalogo va DELANTE del nombre («USNM PP
        # 9030 Cymbalopora poeyi var. bradyi») se llevaba el texto entero y no
        # quedaba nada que leer: dos paneles llegaban al entregable con la
        # celda «Especie» en blanco. El recorte solo se conserva si dentro
        # queda un nombre; si no, se lee el texto completo.
        cabeza = t[:corte.start()]
        if RE_NOMBRE.search(cabeza):
            t = cabeza
    m = RE_NOMBRE.search(t)
    if not m:
        return None
    genero, especie, rango, infra = m.group(1), m.group(2), m.group(3), m.group(4)
    if especie.lower() in _NO_EPITETO:
        return None
    if infra:
        # 'Acervulina chipolensis acervulina' no es una variedad: el titulo
        # repite el nombre del genero en minusculas y el regex lo tomaba como
        # epiteto infraespecifico, inventando variedades que no existen.
        if infra.lower() in _NO_EPITETO or infra.lower() == genero.lower():
            infra = None
        # sin rango explicito solo se admite variedad si el epiteto es
        # plausible; asi no entra el segundo termino de un titulo de articulo
        elif not rango and infra.lower() in _NO_INFRA_SIN_RANGO:
            infra = None
    return genero, especie, (rango or "").rstrip("."), infra


def nombre_etiqueta(partes):
    """Reconstruye el nombre de la etiqueta, normalizando el rango a 'var.'."""
    genero, especie, rango, infra = partes
    base = f"{genero} {especie}"
    if not infra:
        return base
    # Sin rango explicito en la ficha se asume variedad, que es la convencion
    # de estas colecciones; se escribe el rango para que quede inequivoco.
    r = (rango or "var").lower()
    r = {"ssp": "subsp", "fma": "forma", "f": "forma"}.get(r, r)
    return f"{base} {r}. {infra}"


def _consultar(nombre, genero_ref):
    d, _ = U.get_json(f"{REST}/AphiaRecordsByName/{nombre}",
                      {"like": "false", "marine_only": "false"},
                      espacio="worms_bin", genero=genero_ref)
    if not isinstance(d, list) or not d:
        return None
    forams = [r for r in d if (r.get("phylum") or "") == "Foraminifera"] or d
    forams.sort(key=lambda r: (
        (r.get("valid_name") or "").split(" ")[0].lower() != genero_ref.lower(),
        r.get("status") != "accepted"))
    return forams[0]


def resolver(partes, genero_ref):
    """Devuelve el registro de WoRMS del nombre de la etiqueta.

    Se prueba primero el nombre completo con la variedad; si WoRMS no lo tiene
    se cae al binomio. NUNCA se prueba el epiteto de la variedad como especie:
    'Truncatulina lobatula var. ornata' no esta en WoRMS pero
    'Truncatulina ornata' si, y es otro taxon (-> Planulina ornata).
    """
    genero, especie, rango, infra = partes
    if infra:
        r = _consultar(f"{genero} {especie} {(rango or 'var')}. {infra}", genero_ref)
        if r:
            return r, "trinomio"
    r = _consultar(f"{genero} {especie}", genero_ref)
    if r:
        return r, "binomio"
    # Concordancia de genero latino: la ficha escribe 'Cibicides floridana' y
    # WoRMS registra 'Cibicides floridanus'. Es la misma especie con la
    # terminacion ajustada al genero gramatical, un desajuste tan comun que el
    # propio WoRMS lo tipifica ('incorrect grammatical agreement'). Solo se
    # permutan las terminaciones -us/-a/-um sobre el MISMO radical: no es una
    # busqueda difusa y no puede saltar a otro epiteto.
    for term in ("us", "a", "um"):
        if especie.endswith(term):
            radical = especie[:-len(term)]
            for otra in ("us", "a", "um"):
                if otra == term:
                    continue
                r = _consultar(f"{genero} {radical}{otra}", genero_ref)
                if r:
                    return r, "concordancia"
            break
    return None, "no_resoluble"


def con_autor(nombre, autor):
    nombre = (nombre or "").strip()
    autor = (autor or "").strip()
    return f"{nombre} {autor}".strip() if nombre else ""


def enriquecer(cand, genero_ref):
    """Calcula los campos taxonomicos de un candidato (imagen o panel)."""
    # La descripcion entra tambien, y no por completar: es la MISMA fuente que
    # mira binomio() en el PASO 15, que es quien decide si la imagen entra. Sin
    # ella, diez paneles admitidos por un binomio de la descripcion llegaban al
    # entregable con la celda «Especie» en blanco, porque su titulo es un
    # numero interno («IRN 3150173»), un nombre de fichero
    # («ammofrondicularia_compressa_PARA_CC_35819») o lleva el numero de
    # catalogo delante del nombre. El criterio del proyecto es que el nombre
    # que se JUZGA y el que se ENTREGA sean el mismo.
    fuente_texto = " ".join(str(cand.get(k) or "")
                            for k in ("especie", "titulo", "descripcion"))
    partes = partes_del_nombre(fuente_texto)
    if not partes:
        return {"especie_vigente": "", "especie_etiqueta": "",
                "especie_autor": "", "especie_estado": "sin_nombre",
                "especie_nota": "la ficha no trae un nombre de especie legible"}

    etiqueta = nombre_etiqueta(partes)
    reg, via = resolver(partes, genero_ref)
    if reg is None:
        # WoRMS no tiene la especie (mucha literatura de Cushman y Bermudez, y
        # formas fosiles, quedan fuera de su ambito). El nombre entregado sigue
        # siendo el de la ficha: si ya empieza por el genero de la fila cumple
        # el requisito y se da como esta, sin autor, en vez de dejar la celda
        # vacia.
        propio = partes[0].lower() == genero_ref.lower()
        return {"especie_vigente": etiqueta if propio else "",
                "especie_etiqueta": etiqueta, "especie_autor": "",
                "especie_estado": "no_resoluble",
                "especie_nota": (f"WoRMS no reconoce «{etiqueta}»; se conserva "
                                 f"el nombre de la ficha" if propio else
                                 f"WoRMS no reconoce «{etiqueta}»")}

    estado = (reg.get("status") or "").lower()
    valido = reg.get("valid_name") or reg.get("scientificname") or ""
    autor_valido = reg.get("valid_authority") or reg.get("authority") or ""
    autor_etiqueta = reg.get("authority") or ""

    nota = []
    # La autoria recuperada es la del nombre que WoRMS SI tiene. Si la ficha
    # lleva variedad y se resolvio por el binomio, esa autoria es la de la
    # especie nominal, no la de la variedad: hay que decirlo.
    if partes[3] and via in ("binomio", "concordancia"):
        nota.append("la autoría corresponde a la especie nominal; WoRMS no "
                    "tiene registro de la variedad y no se le atribuye autor")
        autor_etiqueta = ""
    if estado and estado != "accepted":
        nota.append(f"el nombre de la etiqueta está {estado} en WoRMS; la "
                    f"combinación vigente es «{con_autor(valido, autor_valido)}»")
    gen_vigente = valido.split(" ")[0] if valido else ""
    if gen_vigente and gen_vigente.lower() != genero_ref.lower():
        nota.append(f"ATENCIÓN: la combinación vigente pertenece a "
                    f"{gen_vigente}, no a {genero_ref}")

    # Si la combinacion vigente cae FUERA del genero ilustrado, no se toca la
    # celda: eso ya no es una cuestion de formato sino de que la foto podria
    # ser de otro taxon, y quien decide eso es el PASO 15 contra WoRMS con su
    # logica de epiteto operativo, mas cuidadosa que la de aqui. Se marca para
    # revision y se conserva lo que hubiera.
    # Genero de la etiqueta sinonimo del de la fila. No es un taxon ajeno: el
    # autor eligio un nombre y el museo uso el otro. La combinacion en el genero
    # de la lista muchas veces NO existe como nombre publicado, asi que aqui no
    # se fabrica: se entrega el nombre real y la columna de estado explica la
    # sinonimia. Caso: Nummulopyrgo con «Biloculina millettii», cuya vigente es
    # Pseudopyrgo millettii, y Pseudopyrgo es sinonimo de Nummulopyrgo.
    from paso20_vistas import generos_validos, leer_taxonomia as _lt
    _sinonimos = {n.lower() for n in generos_validos(genero_ref, _lt())}
    gen_mostrado = (valido or etiqueta).split(" ")[0]
    if (gen_mostrado.lower() != genero_ref.lower()
            and gen_mostrado.lower() in _sinonimos):
        return {"especie_vigente": con_autor(valido or etiqueta, autor_valido),
                "especie_etiqueta": con_autor(etiqueta, autor_etiqueta),
                "especie_autor": autor_valido,
                "especie_estado": "genero_sinonimo",
                "especie_nota": "; ".join(nota + [
                    f"{gen_mostrado} es sinónimo de {genero_ref} en WoRMS: el "
                    f"ejemplar es del mismo taxón, publicado bajo el otro "
                    f"nombre genérico"])}

    fuera = bool(gen_vigente and gen_vigente.lower() != genero_ref.lower())
    propio = partes[0].lower() == genero_ref.lower()
    if fuera:
        # La combinacion vigente esta en otro genero. Si la ETIQUETA ya es del
        # genero de la fila, se entrega la etiqueta: cumple el requisito de que
        # el nombre empiece por el genero, y la discrepancia con WoRMS queda
        # anotada para que la juzgue el especialista. Si ni siquiera la etiqueta
        # lo es, la celda no se rellena: seria afirmar un taxon que no es.
        return {"especie_vigente": etiqueta if propio else "",
                "especie_etiqueta": con_autor(etiqueta, autor_etiqueta),
                "especie_autor": "",
                "especie_estado": ("revisar_worms_otro_genero" if propio
                                   else "revisar_otro_genero"),
                "especie_nota": "; ".join(nota)}
    return {"especie_vigente": con_autor(valido, autor_valido),
            "especie_etiqueta": con_autor(etiqueta, autor_etiqueta),
            "especie_autor": autor_valido,
            "especie_estado": ("aceptado" if estado == "accepted"
                               else (estado or "desconocido")),
            "especie_nota": "; ".join(nota)}


def main():
    aplicar = "--aplicar" in sys.argv
    with open(RUTA_ELEGIDOS, encoding="utf-8") as fh:
        elegidos = json.load(fh)

    filas, cambios, avisos = [], 0, []
    for g in sorted(elegidos):
        c = elegidos[g]
        if not c:
            continue
        datos = enriquecer(c, g)
        antes = c.get("especie") or ""
        if datos["especie_vigente"] and datos["especie_vigente"] != antes:
            cambios += 1
        if "ATENCIÓN" in datos["especie_nota"]:
            avisos.append((g, datos["especie_nota"]))
        if aplicar:
            c.update(datos)
        filas.append({"genero": g, "panel": "", "especie_antes": antes,
                      **datos})
        # los paneles llevan su propio nombre: el pie de figura los cita uno a uno
        for p in c.get("paneles") or []:
            dp = enriquecer(p, g)
            if aplicar:
                p.update(dp)
            filas.append({"genero": g, "panel": p.get("etiqueta", ""),
                          "especie_antes": p.get("especie") or "", **dp})

    with open(RUTA, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)

    if aplicar:
        tmp = RUTA_ELEGIDOS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(elegidos, fh, indent=1, ensure_ascii=False, default=str)
        os.replace(tmp, RUTA_ELEGIDOS)

    cuenta = collections.Counter(f["especie_estado"] for f in filas)
    print("=" * 74)
    print(f"Nombres procesados: {len(filas)} "
          f"({sum(1 for f in filas if f['panel'])} de paneles)")
    for k, v in cuenta.most_common():
        print(f"  {k:<16} {v}")
    print(f"\nCeldas «Especie» que cambian: {cambios}")
    recomb = [f for f in filas if f["especie_estado"] not in
              ("aceptado", "sin_nombre", "no_resoluble")]
    print(f"Nombres de etiqueta que NO son la combinación vigente: {len(recomb)}")
    for f in recomb[:12]:
        print(f"  {f['genero']:<20} {f['especie_etiqueta'][:34]:<36} -> "
              f"{f['especie_vigente'][:40]}")
    if avisos:
        print(f"\nLA COMBINACIÓN VIGENTE ES DE OTRO GÉNERO ({len(avisos)}):")
        for g, nota in avisos:
            print(f"  {g:<20} {nota[:96]}")
    print(f"\nDetalle: {RUTA}")
    print("=" * 74)
    if not aplicar:
        print("SIMULACIÓN. Para escribir: python paso23_especie_rigor.py --aplicar")


if __name__ == "__main__":
    main()
