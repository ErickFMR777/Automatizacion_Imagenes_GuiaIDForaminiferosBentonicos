# -*- coding: utf-8 -*-
"""PASO 21 - Aplicar la correccion de vistas: sustituir o componer.

Ejecuta el plan del PASO 20 sobre elegidos.json. Tres desenlaces:

  sustituir          el genero pasa a una imagen distinta que SI reune las
                     vistas necesarias. Decision del autor: mandan las vistas
                     aunque se pierda tecnica (un MEB de una sola cara no
                     identifica un trocoespiral; una optica de tres caras si).
                     El MEB desplazado se conserva anotado como alternativa.

  componer           no existe ninguna imagen sola con las vistas necesarias:
                     la figura se arma con varios paneles. Cada panel es una
                     imagen mas, y por eso se documenta ENTERA: enlace directo,
                     pagina donde consta la licencia, repositorio, licencia,
                     atribucion y credito propios. La condicion es la misma que
                     para cualquier otra imagen del entregable: si un panel no
                     pasa el filtro de licencia, no entra.

  aceptar_una_vista  solo en formas rectilineas. Si no aparece ninguna con dos
                     vistas se conserva la lateral, porque en un uniseriado la
                     abertura terminal se aprecia en ella. La carencia se
                     escribe en Observaciones: no se promete lo que no hay.

Unicidad. El PASO 5e garantiza una imagen distinta por genero. Componer mete
mas imagenes en juego, asi que aqui se vuelve a imponer la misma regla sobre el
conjunto ampliado: ningun panel puede ser la imagen principal de otro genero ni
panel de otro. Un panel en conflicto se descarta y se prueba el siguiente.

  python paso21_componer.py              simula y muestra lo que haria
  python paso21_componer.py --aplicar    escribe elegidos.json y la evidencia
"""
import collections
import json
import os
import sys

import forams_util as U
from paso4_cosecha import cargar_candidatos, clave_orden
from paso5_consolidar import guardar_evidencia
from paso20_vistas import (cargar_overrides, leer_taxonomia, requisito,
                           RUTA_PREF)

RUTA_ELEGIDOS = os.path.join(U.SALIDAS, "elegidos.json")
ETIQUETAS = "abcdefg"


def cargar_plan():
    if not os.path.exists(RUTA_PREF):
        sys.exit("Falta el plan. Ejecutar antes:\n"
                 "  python paso20_vistas.py medir\n"
                 "  python paso20_vistas.py candidatas")
    with open(RUTA_PREF, encoding="utf-8") as fh:
        return (json.load(fh).get("plan") or {})


def _candidatos_por_genero():
    por = collections.defaultdict(dict)
    for c in cargar_candidatos():
        if c.get("estado_final") == "aceptada" and c.get("url_imagen"):
            por[c["genero"]][c["url_imagen"]] = c
    return por


def _nota_panel(paneles):
    """Texto para Observaciones: que es cada panel y de donde sale.

    Va en el entregable porque quien monte la figura tiene que saber que son
    imagenes distintas, con licencias que pueden no coincidir entre si.
    """
    trozos = []
    for p in paneles:
        trozos.append(f"{p['etiqueta']}) {p.get('especie') or p.get('titulo') or '?'} "
                      f"[{p.get('fuente')}, {p.get('lic_id')}]")
    return ("figura compuesta, montar con los paneles: " + "; ".join(trozos) +
            ". Cada panel conserva su propia licencia y su propio crédito; "
            "ver la hoja «Paneles» para los enlaces y la atribución de cada uno"
            # Lo que se ha comprobado y lo que no, dicho sin adornos: se sabe
            # que son fotografias DISTINTAS (huella perceptual) del genero, no
            # que muestren orientaciones distintas. Ninguna ficha declara la
            # orientacion, asi que eso no se puede afirmar por medios
            # automaticos y tiene que confirmarlo el ojo del especialista.
            ". COMPROBADO: son fotografías distintas entre sí y cada una cumple "
            "el filtro de licencia. POR CONFIRMAR A OJO: que entre ellas cubran "
            "las vistas necesarias; las fichas no declaran la orientación del "
            "ejemplar")


def main():
    aplicar = "--aplicar" in sys.argv
    plan = cargar_plan()
    with open(RUTA_ELEGIDOS, encoding="utf-8") as fh:
        elegidos = json.load(fh)
    por_genero = _candidatos_por_genero()
    tax = leer_taxonomia()
    overrides = cargar_overrides()

    # URLs ya comprometidas: las principales de todos los generos
    usadas = {}
    for g, c in elegidos.items():
        if c and c.get("url_imagen"):
            usadas[c["url_imagen"]] = g

    resumen = collections.Counter()
    cambios, compuestos, conflictos, retirados = [], [], [], []

    for g, p in sorted(plan.items()):
        accion = p["accion"]
        actual = elegidos.get(g)
        clase, req, _ = requisito(g, tax, overrides)

        if accion == "sustituir":
            info = p["paneles"][0]
            url = info["url_imagen"]
            cand = por_genero.get(g, {}).get(url)
            if cand is None:
                conflictos.append((g, "la alternativa ya no está entre las candidatas"))
                resumen["omitido"] += 1
                continue
            duenio = usadas.get(url)
            if duenio and duenio != g:
                conflictos.append((g, f"la alternativa ya ilustra a {duenio}"))
                resumen["omitido"] += 1
                continue
            nuevo = dict(cand)
            # el desplazado se conserva anotado: puede tener mas resolucion
            if actual and actual.get("url_imagen") != url:
                nuevo["alt_vista_unica_url"] = actual.get("url_imagen", "")
                nuevo["alt_vista_unica_nivel"] = actual.get("nivel")
                nuevo["alt_vista_unica_lic"] = actual.get("lic_id", "")
                usadas.pop(actual.get("url_imagen", ""), None)
            nuevo["vistas_requeridas"] = req
            nuevo["vistas_clase"] = clase
            nuevo["vistas_paneles"] = info.get("paneles_detectados")
            nuevo["vistas_prueba"] = p.get("prueba_vistas", "imagen")
            if p.get("prueba_vistas") == "pie de figura":
                # La imagen es una lamina de decenas de figuras. Que reune las
                # vistas necesarias consta en su pie, no en el recuento: hay
                # que localizar las figuras de ESTE genero y recortar ese
                # grupo, no un panel suelto. Recortar uno solo devolveria el
                # defecto que este paso corrige.
                nuevo["vistas_estado"] = "lamina_por_recortar"
                nuevo["nota_vistas"] = (
                    f"lámina de varios taxones: su pie declara {req} o más "
                    f"vistas. Localizar en el pie las figuras de {g} y recortar "
                    f"EL GRUPO COMPLETO de sus vistas, no una sola; comprobar a "
                    f"ojo antes de publicar")
            else:
                nuevo["vistas_estado"] = "suficiente"
                nuevo["nota_vistas"] = (
                    f"imagen elegida por mostrar las {req} vistas que requiere "
                    f"una forma {clase}; sustituye a una de vista única")
            if aplicar:
                elegidos[g] = nuevo
            usadas[url] = g
            cambios.append((g, actual.get("nivel") if actual else None,
                            nuevo.get("nivel"), nuevo.get("fuente")))
            resumen["sustituido"] += 1

        elif accion == "componer":
            paneles, vistas = [], 0
            for info in p["paneles"]:
                url = info["url_imagen"]
                duenio = usadas.get(url)
                if duenio and duenio != g:
                    continue                       # ya ilustra a otro genero
                cand = por_genero.get(g, {}).get(url)
                if cand is None:
                    continue
                pan = dict(cand)
                pan["etiqueta"] = ETIQUETAS[len(paneles)]
                pan["paneles_detectados"] = info.get("paneles_detectados")
                paneles.append(pan)
                vistas += max(1, info.get("paneles_detectados") or 1)
                usadas[url] = g
            if len(paneles) < 2:
                conflictos.append((g, "los paneles chocan con otros géneros"))
                resumen["omitido"] += 1
                continue
            principal = dict(paneles[0])
            principal["paneles"] = paneles
            principal["vistas_requeridas"] = req
            principal["vistas_clase"] = clase
            principal["vistas_reunidas"] = vistas
            principal["vistas_estado"] = ("compuesta" if vistas >= req
                                          else "compuesta_incompleta")
            nota = _nota_panel(paneles)
            if vistas < req:
                nota += (f". Reúne {vistas} de las {req} vistas necesarias: no "
                         f"hay más material libre de este género")
            if p.get("especies_mezcladas"):
                nota += (". Los paneles no son todos de la misma especie: "
                         "indicar la especie de cada uno en el pie de figura")
            principal["nota_vistas"] = nota
            if aplicar:
                elegidos[g] = principal
            compuestos.append((g, len(paneles), vistas, req))
            resumen["compuesto"] += 1

        elif accion == "sin_imagen_del_genero":
            # Ninguna imagen libre de este genero retrata un ejemplar que WoRMS
            # situe hoy en el. Entregar la que hay seria ilustrar el genero con
            # otro taxon, que es peor que no ilustrarlo: se retira y se explica.
            # La descartada queda anotada para poder revisar la decision.
            if aplicar:
                elegidos[g] = None
            retirados.append((g, (actual or {}).get("especie") or
                              (actual or {}).get("titulo") or "?",
                              (actual or {}).get("url_imagen", "")))
            resumen["retirado_por_genero"] += 1

        else:                                       # aceptar_una_vista / sin_remedio
            if not actual:
                resumen["sin_imagen"] += 1
                continue
            nuevo = dict(actual)
            nuevo["vistas_requeridas"] = req
            nuevo["vistas_clase"] = clase
            nuevo["vistas_estado"] = ("una_vista_declarada"
                                      if accion == "aceptar_una_vista"
                                      else "sin_remedio")
            nuevo["nota_vistas"] = (
                f"vista única; una forma {clase} se documenta idealmente con "
                f"{req} vistas. {p.get('motivo', '')}")
            if aplicar:
                elegidos[g] = nuevo
            resumen[accion] += 1

    # Los generos que ya cumplian tambien se sellan: si la columna «vistas» del
    # entregable solo se rellenara en los corregidos, un lector no sabria si el
    # resto se comprobo o se paso por alto.
    import csv as _csv
    from paso20_vistas import RUTA_INFORME
    if os.path.exists(RUTA_INFORME):
        with open(RUTA_INFORME, encoding="utf-8-sig", newline="") as fh:
            for r in _csv.DictReader(fh):
                g = r["genero"]
                c = elegidos.get(g)
                # los ya procesados por el plan llevan su sello; los que el
                # plan no pudo resolver (conflicto de unicidad) caen aqui y se
                # marcan como lo que son, no se dejan en blanco
                if not c or c.get("vistas_estado") or r["veredicto"] == "sin_imagen":
                    continue
                c["vistas_requeridas"] = int(r["vistas_requeridas"])
                c["vistas_clase"] = r["clase_morfologica"]
                c["vistas_paneles"] = r["paneles_detectados"]
                if r["veredicto"] == "suficiente":
                    c["vistas_estado"] = "suficiente"
                    resumen["ya_cumplia"] += 1
                elif r["veredicto"] == "INSUFICIENTE":
                    c["vistas_estado"] = "sin_remedio"
                    c["nota_vistas"] = (
                        f"vista única; una forma {r['clase_morfologica']} se "
                        f"documenta idealmente con {r['vistas_requeridas']} "
                        f"vistas. La alternativa hallada ya ilustra a otro "
                        f"género y no puede reutilizarse sin romper la unicidad")
                    resumen["sin_remedio"] += 1
                else:
                    c["vistas_estado"] = "revisar"
                    c["nota_vistas"] = f"vistas por confirmar a ojo: {r['motivo']}"
                    resumen["por_revisar"] += 1

    if aplicar:
        tmp = RUTA_ELEGIDOS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(elegidos, fh, indent=1, ensure_ascii=False, default=str)
        os.replace(tmp, RUTA_ELEGIDOS)
        # La evidencia se reescribe AQUI, no se parchea despues: al sustituir
        # cambia la imagen entera y con ella la respuesta cruda que acredita su
        # licencia. Dejar la anterior haria que la interventoria validase la
        # licencia contra un registro que ya no es el de la imagen entregada.
        for g in sorted(plan):
            c = elegidos.get(g)
            if not c:
                continue
            guardar_evidencia(g, c, sorted(por_genero.get(g, {}).values(),
                                           key=clave_orden))
            # cada panel es una imagen mas y necesita su propia constancia
            if c.get("paneles"):
                pe = os.path.join(U.EVIDENCIA, f"{g}.json")
                try:
                    with open(pe, encoding="utf-8") as fh:
                        ev = json.load(fh)
                except (ValueError, OSError):
                    continue
                ev["paneles"] = [dict(p) for p in c["paneles"]]
                ev["nota_paneles"] = (
                    "figura compuesta: cada panel es una imagen distinta, con "
                    "su propia licencia y su propia respuesta cruda en _crudo")
                tmp = pe + ".tmp"
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(ev, fh, indent=1, ensure_ascii=False, default=str)
                os.replace(tmp, pe)

    print("=" * 74)
    for k, v in resumen.most_common():
        print(f"  {k:<22} {v}")
    if cambios:
        print(f"\nSustituciones ({len(cambios)}):")
        for g, antes, ahora, fuente in cambios[:40]:
            flecha = "=" if antes == ahora else ("baja" if (ahora or 9) > (antes or 9)
                                                 else "sube")
            print(f"  {g:<22} nivel {antes} -> {ahora} ({flecha})  {fuente}")
        if len(cambios) > 40:
            print(f"  ... y {len(cambios) - 40} más")
    if compuestos:
        print(f"\nFiguras compuestas ({len(compuestos)}):")
        for g, n, v, req in compuestos[:40]:
            marca = "" if v >= req else "  << incompleta"
            print(f"  {g:<22} {n} paneles, {v}/{req} vistas{marca}")
        if len(compuestos) > 40:
            print(f"  ... y {len(compuestos) - 40} más")
    if retirados:
        print(f"\nRETIRADOS por no ser del género ({len(retirados)}):")
        for g, nom, url in retirados:
            print(f"  {g:<22} llevaba «{str(nom)[:40]}»")
        print("  (quedan como «no encontrada» en el entregable; la imagen "
              "descartada consta en salidas/preferencia_vistas.json)")
    if conflictos:
        print(f"\nOmitidos por conflicto de unicidad ({len(conflictos)}):")
        for g, motivo in conflictos:
            print(f"  {g:<22} {motivo}")
    print("=" * 74)
    if not aplicar:
        print("SIMULACIÓN. Para escribir: python paso21_componer.py --aplicar")
    else:
        print("elegidos.json actualizado.")
        print("Ejecutar ahora: python paso18c_sincronizar_evidencia.py")


if __name__ == "__main__":
    main()
