# -*- coding: utf-8 -*-
"""PASO 18c - La evidencia debe describir la fila que se entrega.

Los ficheros salidas/evidencia/{genero}.json guardan, ademas de la respuesta
cruda de la API, una copia del candidato elegido. Cuando un paso posterior
corrige un campo de la seleccion —como hizo el paso 18b con la pagina fuente
de las 27 fichas del Smithsonian— esa copia se queda descrita con el valor
antiguo y la evidencia pasa a documentar una fila que ya no existe.

Ya ocurrio antes en este proyecto: 50 comprobantes quedaron apuntando a una
URL que la seleccion habia dejado atras, y la interventoria solo detecto 7,
los unicos en que ademas fallaba el texto. Por eso este paso es explicito y
se ejecuta despues de cualquier correccion de la seleccion.

Solo se tocan los campos de enlace y constancia. La respuesta cruda de la API
(_crudo) NO se toca nunca: es la prueba primaria y tiene que conservar
exactamente lo que devolvio el servidor el dia de la consulta.
"""
import json
import os
import sys

import forams_util as U

CAMPOS = ("url_pagina", "url_imagen", "fuente", "institucion", "autor",
          "titulo", "descripcion", "ancho", "alto",
          "lic_id", "lic_texto", "lic_url", "lic_estado", "lic_nivel",
          "requiere_atribucion", "share_alike", "notas",
          "snapshot", "snapshot_nota", "ark_coleccion",
          "url_pagina_anterior", "licencia_visible_en", "licencia_prueba",
          "licencia_2a_pagina", "licencia_2a_endpoint", "licencia_2a_nota",
          "url_imagen_smithsonian", "url_licencia_api", "fecha_verificacion")

# _crudo solo se sincroniza cuando la fila ha cambiado de FUENTE. Mientras la
# fuente es la misma, la respuesta cruda es la prueba primaria y tiene que
# conservar literalmente lo que devolvio el servidor el dia de la consulta.
# Cuando la fuente cambia (paso 18e: del portal del Smithsonian a iDigBio) esa
# respuesta ya no acredita nada de la fila que se entrega, y dejarla ahi haria
# que la interventoria validase la licencia contra un registro que no es el
# que ampara la imagen. El registro anterior no se pierde: viaja en
# _crudo_smithsonian.
CAMPOS_SI_CAMBIA_FUENTE = ("_crudo", "_crudo_smithsonian")


def main():
    ruta = os.path.join(U.SALIDAS, "elegidos.json")
    with open(ruta, encoding="utf-8") as fh:
        elegidos = json.load(fh)

    tocados, ausentes, sin_cambio = [], [], 0
    for genero, c in elegidos.items():
        if not c or not c.get("url_imagen"):
            continue
        p = os.path.join(U.EVIDENCIA, f"{genero}.json")
        if not os.path.exists(p):
            ausentes.append(genero)
            continue
        try:
            with open(p, encoding="utf-8") as fh:
                ev = json.load(fh)
        except (ValueError, OSError):
            ausentes.append(genero)
            continue
        el = ev.get("elegido")
        if not el:
            ausentes.append(genero)
            continue

        cambios = {}
        campos = list(CAMPOS)
        if el.get("fuente") and c.get("fuente") and el["fuente"] != c["fuente"]:
            campos += list(CAMPOS_SI_CAMBIA_FUENTE)
        for campo in campos:
            nuevo = c.get(campo)
            if nuevo is not None and el.get(campo) != nuevo:
                # Los crudos son grandes: en el registro de correcciones se
                # anota que cambiaron, no su contenido entero.
                antes = el.get(campo)
                cambios[campo] = ("(respuesta cruda anterior)", "(respuesta cruda nueva)") \
                    if campo.startswith("_crudo") else (antes, nuevo)
                el[campo] = nuevo
        if not cambios:
            sin_cambio += 1
            continue

        ev.setdefault("correcciones", []).append({
            "fecha": U.ahora_iso(),
            "motivo": ("la selección cambió después de escribir esta "
                       "evidencia; se sincronizan los campos afectados"),
            "campos": {k: {"antes": v[0], "ahora": v[1]}
                       for k, v in cambios.items()},
        })
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(ev, fh, indent=1, ensure_ascii=False)
        os.replace(tmp, p)
        tocados.append((genero, sorted(cambios)))

    print(f"evidencias actualizadas : {len(tocados)}")
    print(f"ya coincidían           : {sin_cambio}")
    if ausentes:
        print(f"sin evidencia utilizable: {len(ausentes)} -> "
              f"{', '.join(ausentes[:8])}")
    for g, campos in tocados[:10]:
        print(f"   {g:20} {', '.join(campos)}")
    if len(tocados) > 10:
        print(f"   … y {len(tocados) - 10} más")


if __name__ == "__main__":
    main()
