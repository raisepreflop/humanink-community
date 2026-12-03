#!/usr/bin/env python3
"""Una maqueta nueva no escribe encima de la anterior (2-dic-2026, Club 2.4.1).

    apartar_salida.py <carpeta output>

Antes de empezar, lo que dejó la maqueta anterior en output/ (el HTML, el PDF, el EPUB, styles.css y
manuscrito-completo.md) pasa entero a output/anteriores/<fecha y hora>/, y se dice dónde. Los Word de estudio
no se mueven: ya llevan número y el autor puede tenerlos abiertos con sus notas. Nada se borra.
"""
import os
import shutil
import sys
import time

for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")

EXTS = (".html", ".pdf", ".epub")
NOMBRES = ("styles.css", "manuscrito-completo.md")


def de_la_maqueta(nombre):
    return not nombre.startswith((".", "~")) and (nombre.lower().endswith(EXTS) or nombre in NOMBRES)


def apartar(out, ahora=None):
    try:
        hay = sorted(f for f in os.listdir(out) if de_la_maqueta(f) and os.path.isfile(os.path.join(out, f)))
    except OSError:
        return None, []
    if not hay:
        return None, []
    ahora = ahora or os.environ.get("HI_AHORA") or time.strftime("%Y-%m-%d %H%M%S")
    base = os.path.join(out, "anteriores", ahora)
    destino, n = base, 2
    while os.path.exists(destino):
        destino, n = f"{base} ({n})", n + 1
    os.makedirs(destino)
    for f in hay:
        shutil.move(os.path.join(out, f), os.path.join(destino, f))
    return destino, hay


def main(a):
    if len(a) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    destino, hay = apartar(a[0])
    if destino:
        rel = os.path.relpath(destino, os.path.dirname(os.path.abspath(a[0])))
        print(f"ℹ️  La maqueta anterior no se pisa: está en {rel}/ ({len(hay)} fichero/s).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
