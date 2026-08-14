# -*- coding: utf-8 -*-
"""Adaptadores de fuentes. Cada uno devuelve una lista de candidatos crudos
ya evaluados (licencia + calidad + terceros + procedencia).

El mapa de campos de licencia sale de lo COMPROBADO en el PASO 2, no de lo
supuesto. En particular:
  - Smithsonian: la licencia de la imagen es media[].usage.access.
    'metadata_usage.access' es la licencia del REGISTRO y no sirve.
  - Europe PMC: el campo 'license' del buscador llega sin version ('cc by');
    la version esta en el bloque <permissions> del fullTextXML.
  - PANGAEA: la busqueda no trae licencia; hay que ir por OAI-PMH datacite4.
"""
import html
import os
import re

import filtros
import licencias
import forams_util as U

EXT_IMAGEN = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".gif", ".webp")

# Servidores cuyo contenido es documentacion curatorial, no el especimen.
# Comprobado visualmente sobre las imagenes ya seleccionadas: portaobjetos con
# rotulos manuscritos y paginas de libros de registro, sin ningun caracter
# diagnostico visible. La ficha solo indica el taxon y el numero de catalogo,
# de modo que ningun filtro por texto los detecta.
#
# La regla vive aqui, en el evaluador comun, y no dentro de un adaptador: los
# agregadores se espejan entre si y las mismas imagenes de Naturalis entraban
# por GBIF y por iDigBio indistintamente. Filtrarlas en una sola fuente solo
# cambia la puerta por la que pasan.
DOMINIOS_DOCUMENTALES = ("medialib.naturalis.nl", "data.nhm.ac.uk")


def es_documental(url):
    return any(d in str(url or "") for d in DOMINIOS_DOCUMENTALES)


def _limpiar(texto):
    """Commons devuelve HTML en Artist/Credit/ObjectName."""
    if not texto:
        return ""
    t = re.sub(r"<[^>]+>", " ", str(texto))
    t = html.unescape(t)
    return re.sub(r"\s+", " ", t).strip()


def _especie(texto, genero):
    """Extrae 'Genero especie' de un titulo o nombre cientifico."""
    if not texto:
        return ""
    m = re.search(rf"\b({genero}\s+[a-z][a-z\-]{{2,}})", str(texto))
    if m:
        return m.group(1)
    m = re.search(rf"\b({genero})\b\s*(sp+\.?|spp\.?)", str(texto), re.I)
    if m:
        return f"{genero} {m.group(2)}"
    return genero if genero.lower() in str(texto).lower() else ""


_CAMPOS_TEXTO = ("genero", "nombre_buscado", "especie", "fuente", "institucion",
                 "url_imagen", "url_pagina", "titulo", "autor", "descripcion",
                 "lic_texto", "anio_obra")


def _txt(v):
    """Aplana a texto. Varias APIs devuelven listas donde cabria una cadena
    (p.ej. dc:creator con varios autores); dejarlas pasar rompe mas adelante."""
    if v is None:
        return ""
    if isinstance(v, (list, tuple, set)):
        return "; ".join(_txt(x) for x in v if x not in (None, ""))
    if isinstance(v, dict):
        return "; ".join(f"{k}: {_txt(x)}" for k, x in v.items() if x)
    return str(v)


def nuevo_candidato(**kw):
    base = {
        "genero": "", "nombre_buscado": "", "especie": "", "fuente": "",
        "institucion": "", "url_imagen": "", "url_pagina": "", "titulo": "",
        "autor": "", "descripcion": "", "lic_texto": "", "ancho": "", "alto": "",
        "anio_obra": "",
    }
    base.update(kw)
    for c in _CAMPOS_TEXTO:
        base[c] = _txt(base.get(c))
    return base


def evaluar(cand, textos_licencia=None, pie="", creditos="", commons=False,
            categorias="", texto_nivel_extra=""):
    """Aplica licencia, calidad, terceros y procedencia. Fija estado_final.

    `creditos` es SOLO para procedencia/atribucion. No se usa en la deteccion
    de terceros: el aviso de derechos del articulo es formulario y aparece en
    todo CC BY, de modo que meterlo ahi rechazaria el 100% de las figuras.
    """
    textos = textos_licencia or [cand.get("lic_texto")]
    lic = licencias.clasificar(*textos)
    cand.update({
        "lic_id": lic["id"], "lic_url": lic["url"], "lic_estado": lic["estado"],
        "lic_nivel": lic["nivel"], "requiere_atribucion": lic["requiere_atribucion"],
        "share_alike": lic["share_alike"], "lic_motivo": lic["motivo"],
    })

    texto_todo = " ".join(str(cand.get(k, "")) for k in
                          ("titulo", "descripcion", "especie")) + " " + str(pie)
    nivel, tipo = filtros.detectar_nivel(texto_todo, texto_nivel_extra,
                                         anio_obra=cand.get("anio_obra"))
    cand["nivel"] = nivel
    cand["tipo_imagen"] = tipo

    notas = []
    estado = None

    if lic["estado"] == "rechazada":
        estado, motivo = "rechazada", lic["motivo"] or "licencia no aceptable"
    elif lic["estado"] == "nc":
        estado, motivo = "nc", lic["motivo"]
    else:
        motivo = ""

    if es_documental(cand.get("url_imagen")):
        estado = "rechazada"
        motivo = ("el servidor de origen publica documentación curatorial "
                  "(portaobjetos y libros de registro), no fotografía del "
                  "espécimen; comprobado visualmente")

    apta, motivo_calidad = filtros.evaluar_calidad(
        texto_todo, cand.get("ancho"), cand.get("alto"))
    if not apta and estado is None:
        estado, motivo = "rechazada", motivo_calidad
    elif not apta:
        notas.append(motivo_calidad)

    ver_terceros, frase = filtros.evaluar_terceros(pie or cand.get("descripcion"),
                                                   creditos)
    cand["terceros"] = ver_terceros
    cand["terceros_frase"] = frase
    if ver_terceros == "rechazado" and estado is None:
        estado = "rechazada"
        motivo = f"material de terceros dentro de obra abierta: \"{frase[:110]}\""
    elif ver_terceros == "dudoso" and estado is None:
        estado = "dudosa"
        motivo = f"procedencia de la figura poco clara: \"{frase[:110]}\""

    if commons:
        ver_proc, motivo_proc = filtros.evaluar_procedencia_commons(
            cand.get("autor"), creditos, cand.get("descripcion"), categorias)
        cand["procedencia"] = ver_proc
        cand["procedencia_motivo"] = motivo_proc
        if ver_proc == "dudoso" and estado is None:
            estado, motivo = "dudosa", motivo_proc
    else:
        cand["procedencia"] = "limpio"
        cand["procedencia_motivo"] = ""

    if lic["estado"] == "dudosa" and estado is None:
        estado, motivo = "dudosa", lic["motivo"]

    cand["estado_final"] = estado or "aceptada"
    cand["motivo"] = motivo
    cand["notas"] = "; ".join(notas)
    cand["fecha_verificacion"] = U.ahora_iso()
    return cand


# ============================================================== iDigBio
def idigbio(genero, nombre):
    """Espeja NMNH y otras colecciones. Sin clave. Trae licencia + px + URL.

    El filtro por phylum es imprescindible: muchos nombres de genero de
    foraminiferos son HOMONIMOS de generos de plantas (Carpenteria, Operculina,
    Pullenia, Tritaxis...). Sin el, la busqueda devuelve pliegos de herbario.
    Para 'Carpenteria', 34 de 40 registros eran plantas.
    """
    import json as _json
    datos, _ = U.get_json(
        "https://search.idigbio.org/v2/search/media",
        {"rq": _json.dumps({"genus": nombre.lower(),
                            "phylum": "foraminifera"}), "limit": 60},
        espacio="idigbio", genero=genero)
    salida = []
    for it in (datos or {}).get("items", []):
        d = it.get("data") or {}
        idx = it.get("indexTerms") or {}
        url_img = d.get("ac:accessURI") or idx.get("accessuri") or ""
        if not url_img:
            continue
        titulo = d.get("dcterms:title") or ""
        descr = d.get("dcterms:description") or ""
        sci = d.get("dwc:scientificName") or ""
        cand = nuevo_candidato(
            genero=genero, nombre_buscado=nombre,
            especie=_especie(sci or titulo or descr, nombre),
            fuente="iDigBio", institucion=d.get("ac:providerLiteral") or "",
            url_imagen=url_img,
            # El portal vive en portal.idigbio.org; www.idigbio.org/portal/...
            # devuelve 404. Con el host equivocado, la pagina donde se confirma
            # la licencia no existe para quien revise el trabajo.
            url_pagina=f"https://portal.idigbio.org/portal/mediarecords/{it.get('uuid')}",
            titulo=titulo, autor=d.get("dc:creator") or "",
            descripcion=descr,
            lic_texto=d.get("xmpRights:UsageTerms") or idx.get("rights") or "",
            ancho=idx.get("xpixels") or "", alto=idx.get("ypixels") or "")
        cand["_crudo"] = it
        salida.append(evaluar(cand, textos_licencia=[
            d.get("xmpRights:UsageTerms"), d.get("dcterms:rights"),
            d.get("dc:rights"), _vocab_idigbio(idx.get("rights"))]))
    return salida


# iDigBio normaliza la licencia a un vocabulario propio sin prefijo ni version:
# 'CC0', 'BY', 'BY-NC-SA'... Un 'BY' pelado no es CC BY confirmado, pero
# tampoco es basura: traducido, el clasificador lo mandara a 'dudosa' por
# falta de version, que es donde debe estar.
_RE_VOCAB = re.compile(r"^(cc0|by(?:-(?:nc|sa|nd))*)$", re.I)


def _vocab_idigbio(valor):
    if not valor:
        return ""
    v = str(valor).strip()
    if _RE_VOCAB.match(v):
        return v if v.upper().startswith("CC") else f"CC {v.upper()}"
    return v


# ================================================================= GBIF
_BASIS_OK = {"PRESERVED_SPECIMEN", "FOSSIL_SPECIMEN", "MATERIAL_SAMPLE",
             "MATERIAL_CITATION"}


def gbif(genero, nombre):
    datos, _ = U.get_json("https://api.gbif.org/v1/occurrence/search",
                          {"q": nombre, "mediaType": "StillImage", "limit": 60},
                          espacio="gbif", genero=genero)
    salida = []
    for r in (datos or {}).get("results", []):
        if (r.get("genus") or "").lower() != nombre.lower():
            continue
        # Homonimos entre reinos: 'Carpenteria' devolvia 40 de 40 plantas.
        # Sin comprobar el filo se ilustra un foraminifero con un herbario.
        if (r.get("phylum") or "").lower() != "foraminifera":
            continue
        if r.get("basisOfRecord") not in _BASIS_OK:
            continue          # HUMAN_OBSERVATION = foto de campo, no figura
        for m in r.get("media") or []:
            if m.get("type") and m.get("type") != "StillImage":
                continue
            url_img = m.get("identifier") or ""
            if not url_img:
                continue
            if any(d in url_img for d in _DOMINIOS_DOCUMENTALES):
                continue
            cand = nuevo_candidato(
                genero=genero, nombre_buscado=nombre,
                especie=_especie(r.get("scientificName") or "", nombre),
                fuente="GBIF", institucion=r.get("institutionCode") or
                m.get("publisher") or "",
                url_imagen=url_img,
                url_pagina=m.get("references") or
                f"https://www.gbif.org/occurrence/{r.get('key')}",
                titulo=m.get("title") or r.get("scientificName") or "",
                autor=m.get("creator") or m.get("rightsHolder") or "",
                descripcion=m.get("description") or "",
                lic_texto=m.get("license") or r.get("license") or "")
            cand["_crudo"] = {"occurrence_key": r.get("key"),
                              "basisOfRecord": r.get("basisOfRecord"),
                              "scientificName": r.get("scientificName"),
                              "datasetKey": r.get("datasetKey"),
                              "license_occurrence": r.get("license"), "media": m}
            # La licencia que vale es la de la IMAGEN (media[].license).
            # occurrence.license es la del CONJUNTO DE DATOS y no licencia la
            # imagen: mezclarlas dejo pasar un 'Usage Conditions Apply' del
            # Smithsonian como si fuera CC0. Si la imagen no declara licencia
            # propia, no se acepta: se marca dudosa para revision manual.
            lic_media = m.get("license")
            c = evaluar(cand, textos_licencia=[lic_media])
            if not lic_media:
                c["estado_final"] = "dudosa"
                c["motivo"] = ("la imagen no declara licencia propia; solo consta "
                               f"la del conjunto de datos ({r.get('license') or 'sin dato'}), "
                               "que no licencia la imagen")
                c["lic_texto"] = f"[dataset] {r.get('license') or ''}"
            salida.append(c)
    return salida


# =================================================== Wikimedia Commons
def commons(genero, nombre, consulta=None):
    datos, _ = U.get_json("https://commons.wikimedia.org/w/api.php",
                          {"action": "query", "generator": "search",
                           "gsrsearch": consulta or f"{nombre} foraminifera",
                           "gsrnamespace": 6, "gsrlimit": 30,
                           "prop": "imageinfo",
                           "iiprop": "url|size|mime|extmetadata|user",
                           "format": "json", "formatversion": 2},
                          espacio="commons", genero=genero)
    salida = []
    for p in ((datos or {}).get("query") or {}).get("pages", []):
        ii = (p.get("imageinfo") or [{}])[0]
        if not str(ii.get("mime", "")).startswith("image/"):
            continue          # PDFs y DjVu del BHL no son la figura
        em = ii.get("extmetadata") or {}

        def v(clave):
            return _limpiar((em.get(clave) or {}).get("value"))

        titulo = v("ObjectName") or p.get("title", "")
        descr = v("ImageDescription")
        cats = v("Categories")
        contexto = " ".join([titulo, descr, p.get("title", ""), cats]).lower()
        if nombre.lower() not in contexto:
            continue
        # Commons no tiene taxonomia estructurada: el nombre del genero solo
        # no basta. 'Pyrgo' devolvia la fotografia de una playa. Se exige que
        # el archivo se declare de foraminiferos en algun campo.
        if not re.search(r"foraminifer|foraminífer|forams?\b|micropale",
                         contexto):
            continue
        cand = nuevo_candidato(
            genero=genero, nombre_buscado=nombre,
            especie=_especie(titulo + " " + descr + " " + p.get("title", ""), nombre),
            fuente="Wikimedia Commons",
            institucion=v("Credit")[:120],
            url_imagen=ii.get("url") or "",
            url_pagina=ii.get("descriptionurl") or
            f"https://commons.wikimedia.org/wiki/{p.get('title','').replace(' ', '_')}",
            titulo=titulo, autor=v("Artist") or ii.get("user") or "",
            descripcion=descr,
            lic_texto=v("LicenseShortName"),
            ancho=ii.get("width") or "", alto=ii.get("height") or "")
        cand["_crudo"] = {"title": p.get("title"), "imageinfo": ii}
        cats = v("Categories")
        salida.append(evaluar(
            cand,
            textos_licencia=[v("LicenseShortName"), v("LicenseUrl"),
                             v("UsageTerms"), v("License")],
            pie=descr, creditos=v("Credit"), commons=True,
            categorias=cats,
            # las categorias de Commons declaran la tecnica sin ambiguedad:
            # 'Scanning electron microscopic images of Elphidium' -> nivel 1;
            # 'PD-old-100-expired' -> lamina decimononica -> nivel 3
            texto_nivel_extra=cats + " " + p.get("title", "")))
    return salida


# =============================================================== Zenodo
_LIC_ZENODO = {
    "cc-by-4.0": "CC BY 4.0", "cc-by-3.0": "CC BY 3.0",
    "cc-by-sa-4.0": "CC BY-SA 4.0", "cc-zero": "CC0 1.0", "cc0-1.0": "CC0 1.0",
}


def zenodo(genero, nombre):
    datos, _ = U.get_json("https://zenodo.org/api/records",
                          {"q": f'"{nombre}"', "size": 25},
                          espacio="zenodo", genero=genero)
    salida = []
    for h in ((datos or {}).get("hits") or {}).get("hits", []):
        md = h.get("metadata") or {}
        lic = md.get("license") or {}
        lic_txt = lic.get("id") if isinstance(lic, dict) else str(lic)
        titulo = md.get("title") or ""
        descr = _limpiar(md.get("description"))
        if nombre.lower() not in (titulo + " " + descr).lower():
            continue
        autores = ", ".join(c.get("name", "") for c in (md.get("creators") or []))
        rid = h.get("id") or h.get("conceptrecid")
        pagina = ((h.get("links") or {}).get("self_html")
                  or f"https://zenodo.org/records/{rid}")
        for f in h.get("files") or []:
            clave = f.get("key") or f.get("filename") or ""
            if not clave.lower().endswith(EXT_IMAGEN):
                continue
            enlace = ((f.get("links") or {}).get("self")
                      or (f.get("links") or {}).get("download") or "")
            cand = nuevo_candidato(
                genero=genero, nombre_buscado=nombre,
                especie=_especie(titulo + " " + descr, nombre),
                fuente="Zenodo", institucion=md.get("publisher") or "Zenodo",
                url_imagen=enlace, url_pagina=pagina, titulo=titulo,
                autor=autores, descripcion=descr[:600],
                lic_texto=lic_txt or "",
                anio_obra=(md.get("publication_date") or "")[:4])
            cand["_crudo"] = {"id": rid, "license": lic, "title": titulo,
                              "creators": md.get("creators"), "file": clave}
            salida.append(evaluar(cand,
                                  textos_licencia=[lic_txt,
                                                   _LIC_ZENODO.get(str(lic_txt))],
                                  pie=descr))
    return salida


# ========================================================== Europe PMC
_RE_FIG = re.compile(r"<fig\b.*?</fig>", re.S)
_RE_ETIQ = re.compile(r"<label>(.*?)</label>", re.S)
# Un <graphic> puede venir cerrado o autocerrado; las pistas utiles van dentro
# como instrucciones de proceso.
_RE_GRAFICO = re.compile(r"<graphic\b([^>]*?)(?:/>|>(.*?)</graphic>)", re.S)
_RE_RUTA_CDN = re.compile(r"<\?cloudpmc-path\s+([^?]+)\?>")
_RE_CUBO = re.compile(r"<\?cloudpmc-bucket\s+([^?]+)\?>")
_RE_ALTO = re.compile(r"<\?original-height\s+(\d+)\?>")
_RE_ANCHO = re.compile(r"<\?original-width\s+(\d+)\?>")


def _imagen_de_figura(bloque_fig):
    """Devuelve (url, ancho, alto, nombre) de la figura, o (None, ...).

    La URL construida a mano `europepmc.org/articles/{pmcid}/bin/{fichero}` NO
    existe, y NCBI devuelve 403 a cualquier cliente. La ruta que si sirve es la
    del CDN, declarada en el propio XML como <?cloudpmc-path blobs/...?>.
    De paso, <?original-width?>/<?original-height?> dan el tamaño real, que
    permite aplicar el minimo de 600 px sin descargar la imagen.
    """
    for attrs, dentro in _RE_GRAFICO.findall(bloque_fig):
        dentro = dentro or ""
        href = re.search(r'xlink:href="([^"]+)"', attrs)
        nombre = href.group(1) if href else ""
        tipo = re.search(r'content-type="([^"]+)"', attrs)
        if (tipo and tipo.group(1) == "thumb") or nombre.lower().endswith(".gif"):
            continue                      # miniatura, no la figura
        ruta = _RE_RUTA_CDN.search(dentro)
        if not ruta:
            continue
        cubo = _RE_CUBO.search(dentro)
        if cubo and cubo.group(1).strip() != "cdn":
            continue
        ancho = _RE_ANCHO.search(dentro)
        alto = _RE_ALTO.search(dentro)
        return ("https://cdn.ncbi.nlm.nih.gov/pmc/" + ruta.group(1).strip(),
                ancho.group(1) if ancho else "",
                alto.group(1) if alto else "",
                nombre)
    return None, "", "", ""


def _texto_xml(fragmento):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragmento))).strip()


def _licencia_epmc(xml):
    """La version esta en <permissions>, no en el campo 'license' del buscador."""
    bloque = re.search(r"<permissions>.*?</permissions>", xml, re.S)
    if not bloque:
        return "", ""
    b = bloque.group(0)
    m = re.search(r"https?://creativecommons\.org/licenses/[a-z\-]+/\d\.\d/?", b)
    if not m:
        m = re.search(r"https?://creativecommons\.org/publicdomain/[a-z]+/\d\.\d/?", b)
    return (m.group(0) if m else ""), _texto_xml(b)[:900]


def europepmc(genero, nombre, max_articulos=3):
    datos, _ = U.get_json(
        "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
        {"query": f'"{nombre}" AND OPEN_ACCESS:y AND IN_EPMC:y AND HAS_FT:y',
         "format": "json", "resultType": "core", "pageSize": 10},
        espacio="epmc", genero=genero)
    resultados = ((datos or {}).get("resultList") or {}).get("result") or []
    salida = []
    revisados = 0
    for r in resultados:
        if revisados >= max_articulos:
            break
        pmcid = r.get("pmcid")
        if not pmcid:
            continue
        lic_buscador = (r.get("license") or "").lower()
        if lic_buscador and "nd" in lic_buscador.split("-"):
            continue                      # ND: ni descargar el XML
        xml, _ = U.get_json(
            f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML",
            espacio="epmc", genero=genero, esperar_json=False)
        if not xml:
            continue
        revisados += 1
        url_lic, texto_permisos = _licencia_epmc(xml)
        for fig in _RE_FIG.findall(xml):
            pie = _texto_xml(fig)
            if nombre.lower() not in pie.lower():
                continue
            url_img, ancho, alto, fichero = _imagen_de_figura(fig)
            if not url_img:
                continue
            etiqueta = _RE_ETIQ.search(fig)
            cand = nuevo_candidato(
                genero=genero, nombre_buscado=nombre,
                especie=_especie(pie, nombre), fuente="Europe PMC (PMC OA)",
                institucion=r.get("journalTitle") or "",
                url_imagen=url_img,
                url_pagina=f"https://europepmc.org/article/PMC/{pmcid}",
                titulo=f"{_texto_xml(etiqueta.group(1)) if etiqueta else 'Figura'} "
                       f"- {r.get('title', '')}".strip(),
                autor=r.get("authorString") or "",
                descripcion=pie[:900],
                lic_texto=url_lic or lic_buscador,
                ancho=ancho, alto=alto,
                anio_obra=(r.get("firstPublicationDate") or "")[:4])
            cand["_crudo"] = {"pmcid": pmcid, "doi": r.get("doi"),
                              "license_buscador": r.get("license"),
                              "permissions": texto_permisos,
                              "journal": r.get("journalTitle"),
                              "fichero_figura": fichero,
                              "dimensiones_declaradas": f"{ancho}x{alto}",
                              "pie_figura": pie[:1500]}
            # el chequeo de terceros va sobre el PIE, nunca sobre <permissions>:
            # ese texto es formulario y esta en todos los CC BY de Springer/BMC
            salida.append(evaluar(cand,
                                  textos_licencia=[url_lic, lic_buscador],
                                  pie=pie))
    return salida


# ========================================================= Smithsonian
def smithsonian(genero, nombre):
    """Requiere clave de api.data.gov (env SI_API_KEY o si_api_key.txt).

    La documentacion del Smithsonian confirma la trampa detectada en el PASO 2:
    los metadatos son CC0 incluso cuando la obra tiene limitaciones de derechos,
    y en esos casos simplemente no se entrega el fichero multimedia. Por eso la
    licencia valida es media[].usage.access, nunca metadata_usage.access.
    """
    clave = U.clave_smithsonian()
    if not clave:
        return []
    datos, _ = U.get_json("https://api.si.edu/openaccess/api/v1.0/search",
                          {"q": f'{nombre} AND online_media_type:"Images"',
                           "rows": 20, "api_key": clave},
                          espacio="si", genero=genero)
    salida = []
    for f in ((datos or {}).get("response") or {}).get("rows", []):
        dn = ((f.get("content") or {}).get("descriptiveNonRepeating") or {})
        om = dn.get("online_media") or {}
        titulo = f.get("title") or ""
        if nombre.lower() not in titulo.lower():
            continue
        # Sin comprobar el filo, NMNHBOTANY devuelve pliegos de herbario para
        # los nombres homonimos (Carpenteria, Operculina...).
        ix = ((f.get("content") or {}).get("indexedStructured") or {})
        filos = [str(x).lower() for x in (ix.get("tax_phylum") or [])]
        if "foraminifera" not in filos:
            continue
        for m in om.get("media") or []:
            # media[].usage.access, NO metadata_usage.access
            acceso = (m.get("usage") or {}).get("access") or ""
            recursos = m.get("resources") or []
            alta = next((x for x in recursos
                         if "high" in str(x.get("label", "")).lower()),
                        recursos[0] if recursos else {})
            cand = nuevo_candidato(
                genero=genero, nombre_buscado=nombre,
                especie=_especie(titulo, nombre),
                fuente="Smithsonian Open Access",
                institucion=dn.get("data_source") or "NMNH",
                url_imagen=alta.get("url") or m.get("content") or "",
                url_pagina=dn.get("record_link") or dn.get("guid") or "",
                titulo=titulo, autor=dn.get("data_source") or "",
                descripcion=m.get("altTextAccessibility") or "",
                lic_texto=acceso,
                ancho=alta.get("width") or "", alto=alta.get("height") or "")
            cand["_crudo"] = {"id": f.get("id"), "title": titulo,
                              "media": m,
                              "metadata_usage": dn.get("metadata_usage")}
            salida.append(evaluar(cand, textos_licencia=[acceso]))
    return salida


# ============================================================== PANGAEA
def pangaea(genero, nombre):
    """La busqueda devuelve HTML sin licencia -> OAI-PMH datacite4 por DOI.

    PANGAEA es tabular: rara vez expone una imagen directa. Se registran
    los datasets pertinentes CON licencia verificada como PISTAS, sin inventar
    una URL de imagen que no consta.
    """
    datos, _ = U.get_json("https://www.pangaea.de/advanced/search.php",
                          {"q": f'{nombre} foraminifera', "count": 10,
                           "offset": 0, "mime": "application/json"},
                          espacio="pangaea", genero=genero)
    pistas = []
    for r in (datos or {}).get("results", [])[:4]:
        uri = r.get("URI") or ""
        htm = r.get("html") or ""
        texto = _texto_xml(htm)
        if not re.search(r"image|photograph|micrograph|\bsem\b|scanning electron",
                         texto, re.I):
            continue
        doi = uri.replace("doi:", "")
        oai, _ = U.get_json("https://ws.pangaea.de/oai/provider",
                            {"verb": "GetRecord", "metadataPrefix": "datacite4",
                             "identifier": f"oai:pangaea.de:doi:{doi}"},
                            espacio="pangaea", genero=genero, esperar_json=False)
        url_lic = ""
        if oai:
            m = re.search(r'rightsURI="([^"]+)"', oai)
            url_lic = m.group(1) if m else ""
        lic = licencias.clasificar(url_lic)
        if lic["estado"] != "libre":
            continue
        pistas.append({"genero": genero, "nombre_buscado": nombre, "doi": doi,
                       "url_pagina": f"https://doi.pangaea.de/{doi}",
                       "licencia": lic["id"], "url_licencia": lic["url"],
                       "titulo": texto[:220],
                       "fecha_verificacion": U.ahora_iso()})
    return pistas


ADAPTADORES = {
    "idigbio": idigbio,
    "gbif": gbif,
    "commons": commons,
    "zenodo": zenodo,
    "europepmc": europepmc,
    "smithsonian": smithsonian,
}
