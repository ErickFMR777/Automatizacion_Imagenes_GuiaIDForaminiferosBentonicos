# -*- coding: utf-8 -*-
"""PASO 13 - Duplicados por CONTENIDO, no por URL.

La comprobacion de unicidad del PASO 5e compara URLs, y eso deja pasar un caso
real: dos generos ilustrados con la MISMA fotografia del MISMO ejemplar servida
desde repositorios distintos. Detectado a ojo en seis pares, por ejemplo
Lagenosolenia y Sigmoidella, ambos con 'Entosolenia sigmoidella var.
timmsensis USNM CC 47142', uno via iDigBio y otro via Smithsonian.

Aqui se calcula una huella perceptual (dHash de 8x8 sobre gradiente horizontal)
de cada miniatura ya descargada y se agrupan las que distan poco. dHash es
robusto a recompresion y a cambios de tamaño, que es justo lo que diferencia
las dos copias de una misma foto.

Cuando un grupo comparte huella, se conserva la imagen para el genero cuyo
nombre aparece en el nombre del especimen (Sigmoidella para
'Entosolenia sigmoidella') y se anota el resto para que el PASO 5e les asigne
otra. Si ningun nombre coincide, se conserva el primero por orden alfabetico y
se deja constancia.
"""
import json
import os
import sys

from PIL import Image

import forams_util as U

MIN = os.path.join(U.SALIDAS, "revision_visual", "miniaturas")
RUTA_HUELLAS = os.path.join(U.SALIDAS, "huellas_imagen.json")
RUTA_EXCL = os.path.join(U.BASE, "exclusiones_visuales.json")

# Lado de la huella y umbral, calibrados contra pares verificados a ojo.
# Con 8x8 (64 bits) NO sirve: las fichas del NMNH comparten composicion
# (ejemplar claro centrado sobre fondo negro) y especimenes distintos distaban
# 4-6, indistinguible del 0 de los duplicados reales. Agrupaba 24 taxones
# distintos como si fueran el mismo.
# Con 16x16 (256 bits) la separacion es amplia:
#     misma foto verificada : 0, 0, 0, 2, 4, 9
#     especimenes distintos : 58, 59, 60, 67, 72, 83, 83, 93
#     pares al azar         : minimo 50, mediana 127
LADO = 16
UMBRAL = 25         # holgadamente entre 9 y 58


def dhash(ruta, lado=LADO):
    """Huella perceptual: compara cada pixel con el de su derecha."""
    with Image.open(ruta) as im:
        g = im.convert("L").resize((lado + 1, lado), Image.LANCZOS)
        px = list(g.getdata())
    bits = 0
    for fila in range(lado):
        base = fila * (lado + 1)
        for col in range(lado):
            bits = (bits << 1) | (1 if px[base + col] > px[base + col + 1] else 0)
    return bits


def distancia(a, b):
    return bin(a ^ b).count("1")


def main():
    if not os.path.isdir(MIN):
        sys.exit("No hay miniaturas. Ejecutar antes: "
                 "python paso12_revision_visual.py descargar")
    with open(os.path.join(U.SALIDAS, "elegidos.json"), encoding="utf-8") as fh:
        elegidos = json.load(fh)

    huellas = {}
    for f in sorted(os.listdir(MIN)):
        if not f.endswith(".jpg"):
            continue
        g = f[:-4]
        if not elegidos.get(g):
            continue
        try:
            huellas[g] = dhash(os.path.join(MIN, f))
        except Exception as exc:
            U.log_error(g, "dhash", f"{type(exc).__name__}")
    with open(RUTA_HUELLAS, "w", encoding="utf-8") as fh:
        json.dump({g: str(h) for g, h in huellas.items()}, fh, indent=1)
    print(f"Huellas calculadas: {len(huellas)}")

    # Un genero sin miniatura queda FUERA de la deteccion de duplicados sin
    # que se note. Decir solo "281 huellas" cuando el entregable tiene 282
    # filas deja pasar por bueno un hueco en la comprobacion, asi que se
    # nombran los que faltan.
    con_imagen = {g for g, c in elegidos.items() if c and c.get("url_imagen")}
    sin_huella = sorted(con_imagen - set(huellas))
    if sin_huella:
        print(f"SIN COMPROBAR: {len(sin_huella)} géneros no tienen miniatura y "
              f"quedan fuera de esta comprobación: {', '.join(sin_huella)}")
        print("  (regenerarlas con: python paso12_revision_visual.py descargar)")

    # agrupar por cercania
    nombres = sorted(huellas)
    grupo_de, grupos = {}, []
    for i, g in enumerate(nombres):
        if g in grupo_de:
            continue
        grupo = [g]
        grupo_de[g] = len(grupos)
        for h in nombres[i + 1:]:
            if h in grupo_de:
                continue
            if distancia(huellas[g], huellas[h]) <= UMBRAL:
                grupo.append(h)
                grupo_de[h] = len(grupos)
        grupos.append(grupo)

    repetidos = [gr for gr in grupos if len(gr) > 1]
    print(f"Grupos con la misma imagen: {len(repetidos)}")

    a_excluir = {}
    for gr in repetidos:
        # se conserva el genero cuyo nombre aparece en el nombre del especimen
        def puntua(x):
            c = elegidos[x]
            texto = (str(c.get("especie") or "") + " " +
                     str(c.get("titulo") or "")).lower()
            return (0 if x.lower() in texto else 1, x)
        gr_ord = sorted(gr, key=puntua)
        conserva, resto = gr_ord[0], gr_ord[1:]
        print(f"\n  conserva {conserva}")
        print(f"    {str(elegidos[conserva].get('titulo'))[:80]}")
        for x in resto:
            a_excluir[elegidos[x]["url_imagen"]] = (
                f"{x}: misma fotografía que la usada para {conserva} "
                f"({str(elegidos[x].get('titulo'))[:60]}); un atlas de géneros "
                f"no puede ilustrar dos géneros con el mismo ejemplar")
            print(f"    reasignar {x}")

    if not a_excluir:
        print("\nNo hay duplicados por contenido.")
        return

    # fusionar con las exclusiones visuales existentes
    datos = {}
    if os.path.exists(RUTA_EXCL):
        with open(RUTA_EXCL, encoding="utf-8") as fh:
            datos = json.load(fh)
    datos.setdefault("por_url", {}).update(a_excluir)
    with open(RUTA_EXCL, "w", encoding="utf-8") as fh:
        json.dump(datos, fh, indent=1, ensure_ascii=False)
    print(f"\n{len(a_excluir)} imágenes marcadas para reasignar en "
          f"{os.path.basename(RUTA_EXCL)}")
    print("Ejecutar ahora: python paso5e_unicidad.py")


if __name__ == "__main__":
    main()
