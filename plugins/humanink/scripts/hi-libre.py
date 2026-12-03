#!/usr/bin/env python3
"""Un informe nuevo no escribe encima del anterior: el siguiente se llama « (2)», « (3)»… (2-dic-2026).

El número siempre sube (el más alto que haya + 1): si el autor borra el viejo, su hueco no se rellena,
así «el del número más alto» es siempre el último.

    hi-libre.py base <ruta sin extensión>     el nombre del siguiente informe, sin .md ni .docx
    hi-libre.py par <informe.md>              justo antes de hacer el Word: si ese Word ya existe, el .md que se
                                              acaba de escribir pasa a un nombre libre. Imprime el .md que vale
    hi-libre.py copia <original>              dónde guardar el texto humanizado de ese original
    hi-libre.py ultimo <carpeta> <patrón>…    el último de los que casan, sin las copias del Finder o de Windows
                                              (nada, si no hay ninguno)
    hi-libre.py vigente <carpeta> <nombre>    la biblia, el estilo, el perfil o la escaleta que vale: de «nombre» y
                                              «nombre (N)», en .md o en Word, el número más alto; a igual número, el
                                              Word (es lo que ve el autor). Nada, si no hay ninguno
    hi-libre.py vigentes < rutas              las mismas, sin los informes de HumanInk que ya tienen uno posterior

Solo Word para el autor (Club 2.4.1). Rais: «ningún escritor trabaja con ficheros MD».

    hi-libre.py documento <carpeta> <nombre>  como vigente, pero si lo que vale es un .md viejo del autor, hace su
                                              Word una vez (con nombre libre) y devuelve el Word. El .md no se toca
    hi-libre.py borrador <ruta sin extensión> dónde escribir el texto antes de hacer su Word: en
                                              .humanink/borradores/, con el nombre libre del Word que saldrá
    hi-libre.py word <texto.md>               el Word que sale de ese texto: en la carpeta del autor si el texto está
                                              en .humanink/borradores/ o .humanink/informes-md/; si no, al lado
    hi-libre.py interno <carpeta> <nombre>    la memoria de HumanInk (bitácora, promesas, canon, plan…): en
                                              .humanink/, salvo un proyecto viejo que ya la tenga a la vista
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


OCULTAS = ("informes-md", "borradores")


def _ficheros(base, exts):
    """Lo que ocuparía el nombre «base», contando su .md apartado por el informe integrado y su borrador."""
    hay = [base + e for e in exts]
    if ".md" in exts:
        for oculta in OCULTAS:
            hay.append(os.path.join(os.path.dirname(base), ".humanink", oculta, os.path.basename(base) + ".md"))
    return hay


def _carpeta_autor(md):
    """La carpeta del autor de un texto de trabajo: la de arriba de .humanink si está escondido."""
    arriba, cual = os.path.split(os.path.dirname(os.path.abspath(md)))
    if os.path.basename(arriba) == ".humanink" and cual in OCULTAS:
        return os.path.dirname(arriba)
    return os.path.dirname(md)


def word(md):
    tallo = os.path.splitext(os.path.basename(md))[0]
    return os.path.join(_carpeta_autor(md), tallo + ".docx")


def borrador(base):
    nombre = os.path.basename(libre(base, (".md", ".docx")))
    carpeta = os.path.join(os.path.dirname(base), ".humanink", "borradores")
    os.makedirs(carpeta, exist_ok=True)
    return os.path.join(carpeta, nombre + ".md")


def interno(carpeta, nombre):
    oculto = os.path.join(carpeta, ".humanink", nombre)
    a_la_vista = os.path.join(carpeta, nombre)
    hay = [x for x in (oculto, a_la_vista) if os.path.exists(x)]
    if hay:
        # Los dos (un plan del Studio a la vista y uno nuestro escondido): el más reciente.
        return max(hay, key=lambda x: (os.path.getmtime(x), x == oculto))
    os.makedirs(os.path.dirname(oculto), exist_ok=True)
    return oculto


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
    # El Word saldrá en la carpeta del autor aunque el .md esté escondido: el número se mira allí.
    raiz, n = _numero(os.path.splitext(word(md))[0])
    # Si ya hay un Word con ese número o uno posterior, este .md pasa delante.
    if not os.path.isfile(md) or _mayor(raiz, (".docx",)) < n:
        return md
    nuevo = os.path.join(os.path.dirname(md), os.path.basename(libre(raiz, (".md", ".docx"))) + ".md")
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


# «x copia.docx», «x copia 2.docx», «x - copia.docx», «x copy.docx», «Copia de x.docx»: un duplicado, no el último.
COPIA = re.compile(r"(?:^|[\s-])cop(?:ia|y)(?:\s+[0-9]+)?$|^cop(?:ia|y)\s+(?:de|of)\s", re.I)


def _es_copia(ruta):
    return bool(COPIA.search(os.path.splitext(os.path.basename(ruta))[0].strip()))


def vigente(carpeta, nombre):
    try:
        hay = os.listdir(carpeta)
    except OSError:
        return ""
    mejor = None
    for f in hay:
        tallo, ext = os.path.splitext(f)
        if _plano(ext) not in (".md", ".docx") or f.startswith((".", "~")):
            continue
        raiz, n = _numero(tallo)
        if _plano(raiz) != _plano(nombre) or not os.path.isfile(os.path.join(carpeta, f)):
            continue
        clave = (n, _plano(ext) == ".docx")
        if mejor is None or clave > mejor[0]:
            mejor = (clave, os.path.join(carpeta, f))
    return mejor[1] if mejor else ""


def documento(carpeta, nombre):
    """El que vale, siempre en Word. Un .md viejo del autor se pasa a Word una vez; el .md se queda como está."""
    ruta = vigente(carpeta, nombre)
    if not ruta or _plano(os.path.splitext(ruta)[1]) == ".docx":
        return ruta
    raiz = os.path.join(carpeta, _numero(os.path.splitext(os.path.basename(ruta))[0])[0])
    # Con el número del .md o uno mayor, para que este Word pase a ser el que vale.
    n = max(_numero(os.path.splitext(os.path.basename(ruta))[0])[1], _mayor(raiz, (".docx",)) + 1)
    while True:
        docx = (raiz if n == 1 else f"{raiz} ({n})") + ".docx"
        if not os.path.lexists(docx):
            break
        n += 1
    import subprocess
    r = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "md2docx.py"),
                        ruta, docx, ""], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode or not os.path.isfile(docx):
        print(f"ℹ️  No he podido hacer el Word de «{os.path.basename(ruta)}»: lo leo tal cual.", file=sys.stderr)
        return ruta
    print(f"ℹ️  Tu {nombre} estaba en «{os.path.basename(ruta)}». He hecho su Word, «{os.path.basename(docx)}», "
          f"y a partir de ahora uso ese. El otro fichero no lo he tocado.", file=sys.stderr)
    return docx


def orden(ruta):
    """Por nombre con los números como números (v10 va detrás de v9) y, a igualdad, por el « (N)»."""
    tallo, n = _numero(os.path.splitext(os.path.basename(ruta))[0])
    return [int(t) if i % 2 else t.lower() for i, t in enumerate(re.split(r"([0-9]+)", tallo))], n


def ultimo(carpeta, patrones):
    hay = [x for p in patrones for x in glob.glob(os.path.join(glob.escape(carpeta), p))
           if os.path.isfile(x) and not os.path.basename(x).startswith((".", "~")) and not _es_copia(x)]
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
    elif len(a) == 3 and a[0] == "vigente":
        ruta = vigente(a[1], a[2])
        if ruta:
            fuera(ruta)
    elif len(a) == 3 and a[0] == "documento":
        ruta = documento(a[1], a[2])
        if ruta:
            fuera(ruta)
    elif len(a) == 2 and a[0] == "borrador":
        fuera(borrador(a[1]))
    elif len(a) == 2 and a[0] == "word":
        fuera(word(a[1]))
    elif len(a) == 3 and a[0] == "interno":
        fuera(interno(a[1], a[2]))
    elif a == ["vigentes"]:
        for ruta in vigentes([x for x in sys.stdin.read().split("\n") if x]):
            fuera(ruta)
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
