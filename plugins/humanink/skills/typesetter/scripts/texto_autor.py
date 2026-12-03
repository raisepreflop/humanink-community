#!/usr/bin/env python3
"""El texto de un documento del autor (dedicatoria, epígrafe, agradecimientos…), esté en Word o en .md viejo.

    texto_autor.py <ruta>                      el texto, tal cual
    texto_autor.py <ruta> --pagina "<título>"  como página final del libro: «# Título», línea en blanco y el texto.
                                               Si el documento ya trae su título, manda el suyo.

En un Word los títulos llegan sin «#»: la primera línea es el título del autor si es corta, no acaba en
puntuación y va seguida de más texto. En un .md manda el «#» (como siempre).
(2-dic-2026, Club 2.4.1: el autor trabaja en Word, no en .md.)
"""
import os
import re
import subprocess
import sys

for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")


def md2docx():
    aqui = os.path.dirname(os.path.abspath(__file__))
    for c in (os.path.join(aqui, "..", "..", "..", "scripts", "md2docx.py"),
              os.path.join(os.path.expanduser("~"), ".humanink", "scripts", "md2docx.py")):
        if os.path.isfile(c):
            return c
    return None


def leer(ruta):
    if ruta.lower().endswith(".docx"):
        r = subprocess.run([sys.executable, md2docx(), "--read", ruta], capture_output=True, text=True, encoding="utf-8")
        return r.stdout if r.returncode == 0 else ""
    with open(ruta, encoding="utf-8") as f:
        return f.read()


def pagina(texto, titulo, es_word):
    lineas = texto.strip("\n").splitlines()
    if not any(l.strip() for l in lineas):
        return ""
    primera = lineas[0].strip()
    if primera.startswith("#"):
        lineas[0] = "# " + primera.lstrip("#").strip()
        return "\n".join(lineas)
    resto = [l for l in lineas[1:] if l.strip()]
    if es_word and resto and len(primera) <= 60 and not re.search(r"[.,;:!?]$", primera):
        return "# " + primera + "\n\n" + "\n".join(lineas[1:]).strip("\n")
    return f"# {titulo}\n\n" + "\n".join(lineas)


def main(a):
    if not a:
        print(__doc__)
        return 2
    texto = leer(a[0])
    if len(a) >= 3 and a[1] == "--pagina":
        texto = pagina(texto, a[2], a[0].lower().endswith(".docx"))
    print(texto.strip("\n"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
