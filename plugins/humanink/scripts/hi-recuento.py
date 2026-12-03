#!/usr/bin/env python3
"""El recuento de palabras y de párrafos de HumanInk: uno solo (Club 2.4.1, 2-dic-2026).

En la prueba con modelo de la 2.4.0 un mismo libro salió con cuatro cifras de palabras (25.592, 25.674, 25.666 y
24.350) y con 768 y 773 párrafos, según qué herramienta lo contara. Cada una contaba a su manera. Aquí está
la manera de todas.

    python3 hi-recuento.py <libro.docx|texto.md|texto.txt>      palabras y párrafos, una línea
    python3 hi-recuento.py <fichero> --palabras                 solo el número de palabras
    python3 hi-recuento.py <fichero.docx> --parrafos            solo el número de párrafos

    from hi_recuento import palabras, parrafos          (desde otro script: carga por ruta, el nombre lleva guion)

PALABRAS — `palabras(texto)`
  Una palabra es una racha de letras o cifras (`\\w+`) que puede llevar guiones y apóstrofos DENTRO:
  «mal-humorado», «d'Artagnan» y «cuándo» son una palabra cada una. No se cuenta partiendo por espacios
  (`split`): la lectura de Word pone las tablas como «| a | b |» y las barras y los «---» contarían como
  palabras. Tampoco cuenta el marcador «[imagen incrustada]» que la lectura de Word pone por cada imagen:
  una imagen no son dos palabras. El texto que se cuenta es el del Word con los cambios aceptados (lo
  insertado cuenta, lo borrado no, y el código de un índice o de un campo tampoco): el de
  `md2docx.read_docx_text`. Para un Word, `palabras_docx(ruta)`.

PÁRRAFOS — `parrafos(docx)`
  Es el número que da el motor (`scripts/ooxml`): TODOS los `w:p` del cuerpo, y con ese número se numeran
  los párrafos del autor (el «párrafo 245» de una corrección). Por eso cuenta, además de la prosa:
    · los párrafos VACÍOS (una línea en blanco que el autor puso con Intro),
    · cada párrafo de cada celda de una TABLA,
    · las líneas del ÍNDICE y de cualquier campo de Word que se muestre como párrafos,
    · los párrafos dentro de CUADROS DE TEXTO (un cuadro con doble copia, la de `mc:Fallback`, cuenta dos veces:
      es lo que hace el motor).
  Con los cambios aceptados, un párrafo cuya marca de fin está borrada se funde con el siguiente y no suma.
  `parrafos_con_texto(docx)` es lo mismo sin los vacíos (los «vivos»: los que da la lectura de fase 0).
  En un libro de prueba: 773 párrafos del motor, de ellos 768 con texto.

Solo usa la biblioteca estándar (el motor pide lxml; esto no).
"""
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")

AQUI = os.path.dirname(os.path.abspath(__file__))
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_PALABRA = re.compile(r"\w+(?:[-'’]\w+)*")
_IMAGEN = "[imagen incrustada]"


def palabras(texto):
    """Cuántas palabras tiene un texto. Ver el docstring del módulo: `\\w+` con guiones y apóstrofos dentro."""
    return len(_PALABRA.findall((texto or "").replace(_IMAGEN, " ")))


def _cuerpo(docx):
    with zipfile.ZipFile(docx) as z:
        raiz = ET.fromstring(z.read("word/document.xml"))
    cuerpo = raiz.find(W + "body")
    return raiz if cuerpo is None else cuerpo


def _texto_de(p):
    """El texto de un w:p con los cambios aceptados: sin lo borrado ni el código de campo."""
    partes = []

    def baja(nodo):
        for h in nodo:
            if h.tag in (W + "del", W + "delText", W + "instrText", W + "moveFrom"):
                continue
            if h.tag == W + "t":
                partes.append(h.text or "")
            elif h.tag in (W + "br", W + "cr", W + "tab"):
                partes.append(" ")
            else:
                baja(h)

    baja(p)
    return "".join(partes)


def _lista(docx):
    """[texto de cada párrafo] como lo arma el motor al aceptar cambios (docxtc.parrafos): todos los w:p del
    cuerpo, y el que lleva la marca de fin borrada se funde con el siguiente."""
    fuera, pendiente = [], None
    for p in _cuerpo(docx).iter(W + "p"):
        t = _texto_de(p)
        if pendiente is not None:
            t, pendiente = pendiente + t, None
        rpr = p.find(f"{W}pPr/{W}rPr")
        if rpr is not None and rpr.find(W + "del") is not None:
            pendiente = t
            continue
        fuera.append(t)
    if pendiente is not None:
        fuera.append(pendiente)
    return fuera


def parrafos(ruta):
    """Los párrafos de un Word, contados como los cuenta el motor (todos los w:p). Ver el docstring del módulo.
    De un .md o .txt: los bloques de texto separados por una línea en blanco (ahí no hay vacíos que contar)."""
    if not str(ruta).lower().endswith(".docx"):
        with open(ruta, encoding="utf-8", errors="replace") as h:
            return sum(1 for b in re.split(r"\n\s*\n", h.read()) if b.strip())
    return len(_lista(ruta))


def parrafos_con_texto(docx):
    """Los párrafos de un Word que tienen algo escrito (sin los vacíos)."""
    return sum(1 for t in _lista(docx) if t.strip())


def _md2docx():
    import importlib.util
    spec = importlib.util.spec_from_file_location("md2docx", os.path.join(AQUI, "md2docx.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def texto_de(ruta):
    """El texto que se cuenta de un fichero: un Word con los cambios aceptados, o el .md/.txt tal cual."""
    if ruta.lower().endswith(".docx"):
        return _md2docx().read_docx_text(ruta)
    with open(ruta, encoding="utf-8", errors="replace") as h:
        return h.read()


def palabras_docx(ruta):
    """Las palabras de un Word (o de un .md/.txt), con la misma regla que `palabras`."""
    return palabras(texto_de(ruta))


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    ruta = os.path.expanduser(argv[0])
    if not os.path.isfile(ruta):
        print(f"✗ No encuentro «{ruta}».")
        return 1
    try:
        pal = palabras_docx(ruta)
        par = parrafos(ruta) if ruta.lower().endswith(".docx") else None   # un .md no tiene «párrafos del motor»
    except Exception as e:
        print(f"✗ No he podido contar «{os.path.basename(ruta)}» ({type(e).__name__}).")
        return 1
    if "--palabras" in argv:
        print(pal)
    elif "--parrafos" in argv:
        print(par if par is not None else "(solo se cuentan los párrafos de un Word)")
    else:
        extra = f" · {par} párrafos ({parrafos_con_texto(ruta)} con texto)" if par is not None else ""
        print(f"{pal} palabras{extra}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
