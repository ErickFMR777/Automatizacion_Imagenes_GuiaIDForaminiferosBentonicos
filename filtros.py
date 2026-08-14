# -*- coding: utf-8 -*-
"""Filtros de calidad, nivel de imagen y deteccion de material de terceros."""
import re
import unicodedata


def norm(texto):
    if texto is None:
        return ""
    t = unicodedata.normalize("NFKD", str(texto))
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", t).strip().lower()


# ------------------------------------------------- calidad (niveles 1 y 2)
# Fotografia de documentacion curatorial, no figura publicable.
# Caso real: Amphicoryna meringella USNM PAL 470307, CC0 impecable, pero era el
# especimen ya recubierto de oro para MEB: mancha dorada sin caracter visible.
_BASURA = [
    (r"coated for sem", "espécimen recubierto para MEB, sin caracteres visibles"),
    (r"\bgold[\s\-]?coated\b", "espécimen recubierto de oro"),
    (r"\bsputter[\s\-]?coat", "espécimen recubierto"),
    (r"\btype slide\b", "foto de portaobjetos, no del espécimen"),
    (r"\bslides?\b", "foto de portaobjetos, no del espécimen"),
    (r"\blabels?\b", "foto de rótulo curatorial"),
    (r"\bin situ\b", "imagen in situ, no de espécimen aislado"),
    (r"\bdrawers?\b", "foto de cajón de colección"),
    (r"\bcabinet\b", "foto de mobiliario de colección"),
    (r"\bjar\b", "foto de envase de colección"),
    (r"\bledger\b", "foto de libro de registro"),
    (r"\bmap\b", "mapa, no espécimen"),
    (r"\bfield photo", "foto de campo"),
    (r"\boutcrop\b", "afloramiento, no espécimen"),
    # tipos de documentacion vistos en la revision visual del entregable
    (r"\bherbarium\b", "pliego de herbario, no es un foraminífero"),
    (r"\bsheet\b", "pliego o ficha de colección"),
    (r"\bregister\b", "libro de registro"),
    (r"\bcatalog(?:ue)? (?:page|book)\b", "página de catálogo"),
    (r"\bnotebook\b", "cuaderno de colección"),
    (r"\bhandwritten\b", "documento manuscrito"),
    (r"\bpackets?\b", "sobre de colección"),
    (r"\benvelope\b", "sobre de colección"),
    (r"\bbeach\b", "fotografía de playa o paisaje"),
    (r"\blandscape\b", "paisaje, no espécimen"),
    (r"\bcoastline\b", "línea de costa, no espécimen"),
]

ANCHO_MINIMO = 600


def evaluar_calidad(texto, ancho=None, alto=None):
    """Devuelve (apta: bool, motivo: str)."""
    t = norm(texto)
    for patron, motivo in _BASURA:
        if re.search(patron, t):
            return False, motivo
    if ancho and alto:
        if int(ancho) < ANCHO_MINIMO and int(alto) < ANCHO_MINIMO:
            return False, f"resolución insuficiente ({ancho}x{alto}, mínimo {ANCHO_MINIMO} px)"
    elif ancho and int(ancho) < ANCHO_MINIMO:
        return False, f"ancho insuficiente ({ancho} px, mínimo {ANCHO_MINIMO} px)"
    return True, ""


# ------------------------------------------------------- nivel de imagen
_MEB = [r"\bsem\b", r"scanning electron", r"electron micrograph",
        r"\besem\b", r"\bmeb\b", r"microscop\w* electronic\w*",
        r"microscopi[ao] electronic", r"electronmicrograph", r"\bfesem\b",
        r"secondary electron"]

_HISTORICA = [r"\blithograph", r"\bengrav", r"\bwoodcut\b", r"\bdrawing\b",
              r"\bdrawn\b", r"\bhand[\s\-]?colou?red\b", r"\bplate [ivxlc]+\b",
              r"\btaf\.\b", r"\bpl\.\s*[ivxlc\d]+", r"\bfigured by\b",
              r"\bdibujo\b", r"\blamina\b", r"\billustration\b",
              # categorias de Commons que datan la obra en el s. XIX / principios
              # del XX. OJO: 'public domain' a secas NO sirve, porque una foto
              # moderna liberada a dominio publico tambien lo lleva.
              r"\bpd-old\b", r"\bpd-art\b", r"pd-old-\d+", r"-expired\b",
              r"\bkunstformen\b", r"\bhaeckel\b"]

_OPTICA = [r"light micrograph", r"stereomicroscop", r"optical microscop",
           r"transmitted light", r"reflected light", r"binocular microscope",
           r"\bmicrograph\b", r"\bphotomicrograph\b"]


def detectar_nivel(*textos, anio_obra=None):
    """1 = MEB, 2 = optica, 3 = ilustracion historica.

    Devuelve (nivel, tipo_legible). Ante ambiguedad devuelve 2, que es el
    supuesto conservador: no promete MEB donde no consta.
    """
    t = norm(" ".join(str(x) for x in textos if x))
    if any(re.search(p, t) for p in _MEB):
        return 1, "MEB / SEM"
    if any(re.search(p, t) for p in _HISTORICA):
        return 3, "ilustración histórica"
    if anio_obra and str(anio_obra).isdigit() and int(anio_obra) < 1930:
        return 3, "ilustración histórica"
    if any(re.search(p, t) for p in _OPTICA):
        return 2, "micrografía óptica"
    # La ficha de museo casi nunca declara la tecnica. Decirlo asi es mas util
    # que fingir que se sabe: sigue siendo nivel 2 (espécimen real fotografiado).
    return 2, "fotografía de espécimen (técnica no declarada)"


# ------------------------------------ material de terceros dentro de OA
# Un articulo CC BY NO licencia CC BY todas sus figuras. Los atlas taxonomicos
# reproducen constantemente laminas de autores previos.
_TERCEROS_RECHAZO = [
    r"reproduced (?:from|with|by|courtesy)", r"reprinted (?:from|with|by)",
    r"adapted from", r"modified (?:from|after)", r"redrawn (?:from|after)",
    r"\bafter [A-Z][a-z]+", r"courtesy of", r"with (?:the )?(?:kind )?permission",
    r"by permission of", r"used with permission", r"permission of the",
    r"not covered by the cc", r"not included in the article'?s creative commons",
    r"copyright holder", r"all rights reserved",
    r"\bimage credit\b", r"\bphoto credit\b", r"taken from",
    r"con permiso de", r"reproducid[oa] de",
]

# senales mas debiles: no rechazan solos, marcan como dudoso
_TERCEROS_DUDA = [
    r"\bfrom [A-Z][a-z]+ \(\d{4}\)", r"\bsee \w+ \(\d{4}\)",
    r"\bcompiled from\b", r"\bbased on\b", r"\bcourtesy\b",
    r"\bcopyright\b", r"\(c\)\s*\d{4}", r"©",
]


def evaluar_terceros(pie, creditos=""):
    """Devuelve (veredicto, frase). veredicto: limpio | dudoso | rechazado.

    Se aplica al PIE DE FIGURA, no al articulo entero: el aviso de copyright
    del articulo aparece siempre y no dice nada de la figura concreta.
    OJO: 'Uvigerina peregrina Cushman, 1923' es la AUTORIDAD del taxon, no un
    credito de imagen. Por eso no se marca el patron autor-año a secas.
    """
    original = re.sub(r"<[^>]+>", " ", str(pie or "") + " " + str(creditos or ""))
    original = re.sub(r"\s+", " ", original).strip()
    for patron in _TERCEROS_RECHAZO:
        m = re.search(patron, original, re.I)
        if m:
            ini = max(0, m.start() - 45)
            return "rechazado", original[ini:m.end() + 45].strip()
    for patron in _TERCEROS_DUDA:
        m = re.search(patron, original, re.I)
        if m:
            ini = max(0, m.start() - 45)
            return "dudoso", original[ini:m.end() + 45].strip()
    return "limpio", ""


# --------------------------------------------- procedencia en Wikimedia Commons
# Commons es subida por usuarios: la etiqueta sola no basta.
_INSTITUCIONAL = ["museum", "smithsonian", "nmnh", "usgs", "noaa", "natural history",
                  "institut", "university", "universidad", "survey", "bhl",
                  "biodiversity heritage", "internet archive", "nasa",
                  "senckenberg", "naturalis", "mnhn", "cnrs", "csic"]


def evaluar_procedencia_commons(artista, credito, descripcion, categorias=""):
    """Devuelve (veredicto, motivo). limpio | dudoso."""
    autor = norm(artista)
    fuente = norm(credito)
    todo = norm(" ".join([str(artista or ""), str(credito or ""),
                          str(descripcion or ""), str(categorias or "")]))
    if not autor:
        return "dudoso", "archivo de Commons sin autor identificable"
    if any(i in todo for i in _INSTITUCIONAL):
        return "limpio", ""
    if "own work" in todo or "trabajo propio" in todo or "obra propia" in todo:
        return "limpio", ""
    if not fuente:
        return "dudoso", "archivo de Commons sin fuente original declarada"
    if re.search(r"scan|scanned|from the book|from the publication|extracted from",
                 todo):
        return "dudoso", "la descripción sugiere extracción de una publicación"
    return "dudoso", ("archivo de Commons sin subida institucional ni 'own work' "
                      "verificable")


if __name__ == "__main__":
    pruebas_terceros = [
        ("SEM images of Uvigerina peregrina Cushman, 1923 from station 12.", "limpio"),
        ("Fig. 3. Reproduced from Brady (1884), plate 74.", "rechazado"),
        ("Photographs courtesy of the Natural History Museum.", "rechazado"),
        ("Modified after Loeblich & Tappan (1988).", "rechazado"),
        ("This figure is not covered by the CC licence.", "rechazado"),
        ("Scale bar 100 um. Specimens from IODP Exp. 323.", "limpio"),
        ("Base map accessed through Global Mapper Pro v26.2. © 2025", "dudoso"),
    ]
    print("--- material de terceros ---")
    fallos = 0
    for texto, esperado in pruebas_terceros:
        v, frase = evaluar_terceros(texto)
        ok = v == esperado
        fallos += not ok
        print(f"  [{'OK ' if ok else 'FALLO'}] {v:<10} {texto[:58]!r}")
    print("\n--- calidad ---")
    for texto, ancho, esperado in [
        ("Amphicoryna meringella, specimen coated for SEM", 2000, False),
        ("Uvigerina peregrina, SEM of holotype", 1912, True),
        ("Type slide USNM 12345", 1500, False),
        ("Uvigerina, apertural view", 400, False),
        ("Reophax scorpiurus scanning electron micrograph", 1024, True),
    ]:
        apta, motivo = evaluar_calidad(texto, ancho)
        ok = apta == esperado
        fallos += not ok
        print(f"  [{'OK ' if ok else 'FALLO'}] apta={apta!s:<5} {motivo:<45} {texto[:40]!r}")
    print("\n--- nivel ---")
    for texto, esperado in [
        ("SEM micrograph of the holotype", 1),
        ("Plate XXIV, lithograph by Brady", 3),
        ("Stereomicroscope photograph of specimen", 2),
        ("Uvigerina peregrina, specimen photo", 2),
    ]:
        n, tipo = detectar_nivel(texto)
        ok = n == esperado
        fallos += not ok
        print(f"  [{'OK ' if ok else 'FALLO'}] nivel={n} {tipo:<26} {texto[:42]!r}")
    print(f"\n{'TODO OK' if not fallos else str(fallos) + ' FALLO(S)'}")
