#!/usr/bin/env python3
"""Un informe nuevo no escribe encima del anterior: el siguiente se llama « (2)», « (3)»… (2-dic-2026).

El número siempre sube (el más alto que haya + 1): si el autor borra el viejo, su hueco no se rellena,
así «el del número más alto» es siempre el último.

    hi-libre.py base <ruta sin extensión>     el nombre del siguiente informe, sin .md ni .docx
    hi-libre.py par <informe.md>              justo antes de hacer el Word: si ese Word ya existe, el .md que se
                                              acaba de escribir pasa a un nombre libre. Imprime el .md que vale
    hi-libre.py copia <original>              dónde guardar el texto humanizado de ese original
    hi-libre.py ultimo <carpeta> <patrón>…    el último de los que casan (nada, si no hay ninguno)
    hi-libre.py vigentes < rutas              las mismas, sin los informes de HumanInk que ya tienen uno posterior
"""
import glob
import os
import re
import sys
import unicodedata

# La salida, siempre en UTF-8: Windows la escribe en cp1252 y una tilde tumba el script (ver scripts/ooxml/_utf8.py).
for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")

NUMERO = re.compile(r" \(([0-9]+)\)$")
# Los nombres que pone HumanInk. Un fichero del autor con un «(1)» no sustituye a otro suyo.
# «analisis-<género>» es el de mercado cuando aún no hay libro.
NUESTRO = re.compile(r"informe-(?:lectura|editor|beta|estilo|mercado|integrado)-|analisis-")


def _plano(s):
    """Para comparar nombres como los compara el disco del Mac y de Windows."""
    return unicodedata.normalize("NFC", s).casefold()


def _numero(tallo):
    """«x (3)» → («x», 3). Sin número, es el 1."""
    n = NUMERO.search(tallo)
    return (tallo[:n.start()], int(n[1])) if n else (tallo, 1)


def _ficheros(base, exts):
    """Lo que ocuparía el nombre «base», contando su .md apartado por el informe integrado."""
    hay = [base + e for e in exts]
    if ".md" in exts:
        hay.append(os.path.join(os.path.dirname(base), ".humanink", "informes-md", os.path.basename(base) + ".md"))
    return hay


def _mayor(base, exts):
    """El número más alto que ya hay de «base»; 0 si no hay ninguno."""
    carpeta, nombre = os.path.split(base)
    mayor = 0
    for cual in _ficheros(base, exts):
        try:
            hay = os.listdir(os.path.dirname(cual) or ".")
        except OSError:
            continue
        for f in hay:
            tallo, ext = os.path.splitext(f)
            raiz, n = _numero(tallo)
            if _plano(raiz) == _plano(nombre) and _plano(ext) == _plano(os.path.splitext(cual)[1]):
                mayor = max(mayor, n)
    return mayor


def libre(base, exts):
    """«base» si no hay ninguno; si no, «base (N)» con N uno más que el más alto."""
    n = _mayor(base, exts) + 1
    while True:
        cada = base if n == 1 else f"{base} ({n})"
        if not any(os.path.lexists(x) for x in _ficheros(cada, exts)):
            return cada
        n += 1


def par(md):
    raiz, n = _numero(os.path.splitext(md)[0])
    # Si ya hay un Word con ese número o uno posterior, este .md pasa delante.
    if not os.path.isfile(md) or _mayor(raiz, (".docx",)) < n:
        return md
    nuevo = libre(raiz, (".md", ".docx")) + ".md"
    os.rename(md, nuevo)
    return nuevo


def copia(original):
    base, ext = os.path.splitext(original)
    base = re.sub(r"-humanizado(?: \([0-9]+\))?$", "", base, flags=re.I) + "-humanizado"
    ext = ext if ext.lower() in (".md", ".txt") else ".docx"
    return libre(base, (ext,)) + ext


def vigentes(rutas):
    """«…», «… (2)» y «… (3)» son el mismo informe, estén donde estén y sean .md o Word: queda el último."""
    claves = []
    for r in rutas:
        raiz, n = _numero(_plano(os.path.splitext(os.path.basename(r))[0]))
        claves.append((raiz, n) if NUESTRO.match(raiz) else (r, 1))
    mayor = {}
    for raiz, n in claves:
        mayor[raiz] = max(n, mayor.get(raiz, 0))
    return [r for r, (raiz, n) in zip(rutas, claves) if n == mayor[raiz]]


def orden(ruta):
    """Por nombre con los números como números (v10 va detrás de v9) y, a igualdad, por el « (N)»."""
    tallo, n = _numero(os.path.splitext(os.path.basename(ruta))[0])
    return [int(t) if i % 2 else t.lower() for i, t in enumerate(re.split(r"([0-9]+)", tallo))], n


def ultimo(carpeta, patrones):
    hay = [x for p in patrones for x in glob.glob(os.path.join(glob.escape(carpeta), p))
           if os.path.isfile(x) and not os.path.basename(x).startswith((".", "~"))]
    return max(hay, key=orden) if hay else ""


def fuera(texto):
    # En bytes: la ruta sale tal como está en el disco y, en Windows (Git Bash), sin el «\r» que print añade y se
    # quedaría pegado al final del nombre.
    sys.stdout.buffer.write(os.fsencode(texto) + b"\n")


def main(a):
    if len(a) == 2 and a[0] == "base":
        fuera(libre(a[1], (".md", ".docx")))
    elif len(a) == 2 and a[0] == "par":
        fuera(par(a[1]))
    elif len(a) == 2 and a[0] == "copia":
        fuera(copia(a[1]))
    elif len(a) >= 3 and a[0] == "ultimo":
        fuera(ultimo(a[1], a[2:]))
    elif a == ["vigentes"]:
        for ruta in vigentes([x for x in sys.stdin.read().split("\n") if x]):
            fuera(ruta)
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
