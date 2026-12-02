#!/usr/bin/env python3
"""figuras.py — las imágenes de un manuscrito, contadas en el documento y no en el texto convertido.

    python3 scripts/figuras.py <manuscrito.docx|.md> [--json]

Existe por un informe de lectura que dijo «faltan las 32 infografías (37 huecos «[]»)» y lo puso
como lo único que impedía publicar (4-nov-2026, «El que piensa lidera», v5). Era falso: el Word
llevaba sus 37 imágenes incrustadas. El lector había pasado el .docx a texto con pandoc, que pinta
cada imagen como «[]», y luego contó esos «[]» como huecos. Un texto plano no puede decir si una
imagen está o falta; el documento sí.

Así que aquí se miran las imágenes de verdad —las referencias `a:blip r:embed` (y las antiguas
`v:imagedata`) de `word/document.xml`, y los ficheros de `word/media/`— y los pies de figura
(«Infografía 3.1 · …», «Figura 2: …»). Un pie cuenta como hueco SOLO si no tiene ninguna imagen
cerca (a dos párrafos con contenido como mucho, por encima o por debajo). Una imagen sin pie (un
QR, un logo) no es un hueco: se cuenta aparte.

Sin dependencias: zipfile y ElementTree, como inventario.py.
"""
import json
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
V = "{urn:schemas-microsoft-com:vml}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

# Un pie de figura empieza el párrafo con su tipo, un número y un separador: «Infografía P1.0 · Mapa…»,
# «Figura 3: …», «Gráfico 2.1 — …». La mención de pasada («como muestra la infografía 1.2») no empieza
# el párrafo y no cuenta.
_TIPOS = r"(infograf[ií]a|figura|fig\.|gr[áa]fico|imagen|ilustraci[óo]n|diagrama|esquema|figure|chart|illustration)"
PIE = re.compile(rf"^\s*{_TIPOS}\s+[\w.\-]+\s*[·:.\-–—]", re.I)
# Lo que el autor deja escrito en lugar de la imagen: «[INFOGRAFÍA 3.2: …]», «[Figura pendiente]».
MARCADOR = re.compile(rf"^\s*\[\s*{_TIPOS}", re.I)
# A cuántos párrafos con contenido puede quedar la imagen de su pie.
CERCA = 2


def _parrafos_docx(ruta):
    """(texto, imágenes) de cada párrafo con contenido, en el orden del documento."""
    with zipfile.ZipFile(ruta) as z:
        raiz = ET.fromstring(z.read("word/document.xml"))
        media = sum(1 for n in z.namelist() if n.startswith("word/media/") and not n.endswith("/"))
    salida = []
    for p in raiz.iter(f"{W}p"):
        texto = "".join(t.text or "" for t in p.iter(f"{W}t")).strip()
        imgs = sum(1 for b in p.iter(f"{A}blip") if b.get(f"{R}embed") or b.get(f"{R}link"))
        imgs += sum(1 for v in p.iter(f"{V}imagedata") if v.get(f"{R}id"))
        if texto or imgs:
            salida.append((texto, imgs))
    return salida, media


_IMG_MD = re.compile(r"!\[[^\]]*\]\([^)]+\)|<img\b", re.I)


def _parrafos_md(ruta):
    salida = []
    for linea in Path(ruta).read_text(encoding="utf-8", errors="ignore").splitlines():
        imgs = len(_IMG_MD.findall(linea))
        texto = _IMG_MD.sub("", linea).strip()
        if texto or imgs:
            salida.append((texto, imgs))
    return salida, None


def figuras(ruta):
    ruta = str(ruta)
    parrafos, media = _parrafos_docx(ruta) if ruta.lower().endswith(".docx") else _parrafos_md(ruta)
    libres = {i: n for i, (_, n) in enumerate(parrafos) if n}   # imágenes aún sin pie, por párrafo
    total = sum(libres.values())
    pies, sin_imagen = [], []
    for i, (texto, imgs) in enumerate(parrafos):
        marcador = bool(MARCADOR.match(texto))
        if not (marcador or PIE.match(texto)):
            continue
        pies.append(texto)
        # El hueco que el autor marcó a mano es un hueco aunque haya otra imagen al lado.
        if marcador:
            sin_imagen.append({"parrafo": i, "pie": texto[:120]})
            continue
        # La imagen más cercana que nadie haya reclamado; a igual distancia, la de encima.
        cerca = sorted((abs(j - i), j > i, j) for j in libres
                       if libres[j] and abs(j - i) <= CERCA)
        if cerca:
            libres[cerca[0][2]] -= 1
        else:
            sin_imagen.append({"parrafo": i, "pie": texto[:120]})
    return {
        "fichero": Path(ruta).name,
        "imagenes": total,
        "ficheros_media": media,
        "pies": len(pies),
        "pies_con_imagen": len(pies) - len(sin_imagen),
        "pies_sin_imagen": sin_imagen,
        "imagenes_sin_pie": sum(libres.values()),
    }


def imprimir(d):
    media = f" ({d['ficheros_media']} ficheros en word/media)" if d["ficheros_media"] is not None else ""
    print(f"FIGURAS — {d['fichero']}")
    print(f"  Imágenes incrustadas: {d['imagenes']}{media}")
    print(f"  Pies de figura: {d['pies']} · con su imagen: {d['pies_con_imagen']} · "
          f"SIN imagen: {len(d['pies_sin_imagen'])}")
    for f in d["pies_sin_imagen"]:
        print(f"    - falta la imagen de: {f['pie']}")
    if d["imagenes_sin_pie"]:
        print(f"  Imágenes sin pie: {d['imagenes_sin_pie']} (un QR, un logo, una foto suelta: no son huecos)")
    if d["ficheros_media"] is not None:
        print("  Al pasar el Word a texto, cada imagen sale como «[]» o «![](media/…)»: es una imagen que ESTÁ.")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit(__doc__)
    ruta = Path(args[0]).expanduser()
    if not ruta.exists():
        sys.exit(f"No existe: {ruta}")
    try:
        d = figuras(ruta)
    except (zipfile.BadZipFile, KeyError, ET.ParseError) as e:
        sys.exit(f"No he podido leer las imágenes de {ruta.name}: {e}")
    if "--json" in sys.argv:
        print(json.dumps(d, ensure_ascii=False, indent=2))
    else:
        imprimir(d)


if __name__ == "__main__":
    # La salida, siempre en UTF-8: Windows la escribe en cp1252 y un «→» tumba el script (ver scripts/ooxml/_utf8.py).
    for _flujo in (sys.stdin, sys.stdout, sys.stderr):
        getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")
    main()
