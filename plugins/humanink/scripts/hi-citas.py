#!/usr/bin/env python3
"""¿Están en el libro las citas del informe? (28-nov-2026)

Un informe que cita el manuscrito convence porque el autor reconoce sus frases. Si una cita está
retocada o inventada, el autor deja de fiarse del informe entero, y con razón. El extractor de fichas
(DUOC-09) lo demostró: con un verificador al lado, 560 citas comprobadas; sin él, se colaban frases
«casi» literales.

    hi-citas.py <manuscrito> <informe.md> [--min 4]

<manuscrito> es el .txt que deja `hi-manuscrito.py --a`, o la carpeta o el fichero del libro (se lee
igual que lo lee `hi-manuscrito.py`). Cuenta como cita todo lo que va entre «comillas españolas» con
al menos `--min` palabras (por defecto 4): así no salta con un «Thriller/Suspense» o un título.
Una cita con […] o ... vale si sus trozos están en el libro en ese orden y cerca, como palabras
enteras, y ninguno es de una sola palabra. Una « sin cerrar en su línea es un error: escondía citas.

Sale con código 1 si alguna no está. Lo que hay que hacer entonces: copiarla del manuscrito tal cual
o quitarla. Nunca «arreglar» el manuscrito para que case. Sale con 2 si no encuentra el manuscrito
(no hay nada contra qué comprobar: eso no es una cita falsa, y no debe frenar el Word).
"""
import importlib.util
import os
import re
import sys
import unicodedata

for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")

AQUI = os.path.dirname(os.path.abspath(__file__))


def norm(s):
    s = unicodedata.normalize("NFC", s)
    for a, b in (("’", "'"), ("‘", "'"), ("“", '"'), ("”", '"'), ("—", "-"), ("–", "-"), ("―", "-"),
                 (" ", " "), (" ", " "), (" ", " ")):
        s = s.replace(a, b)
    # Las comillas de dentro no cuentan: el informe cambia «» por "" y al revés sin mentir.
    s = re.sub(r'[«»"]', "", s)
    return re.sub(r"\s+", " ", s).strip().lower()


BLOQUE = re.compile(r"^\s*(?:#|\||[-*+]\s|\d+[.)]\s|```)")


def _unidades(md):
    """Las líneas del informe, juntando con la siguiente la que deja una « abierta si la siguiente la
    continúa (no es un título, una tabla ni una lista). Así una cita larga partida en dos líneas, o en
    un bloque `> `, se lee entera; y una « suelta no se come más que su párrafo. → [(nº de línea, texto)]"""
    salida, abierta = [], False
    for n, linea in enumerate(md.split("\n"), 1):
        t = re.sub(r"^\s*>\s?", "", linea)
        if abierta and t.strip() and not BLOQUE.match(t):
            salida[-1] = (salida[-1][0], salida[-1][1] + " " + t)
        else:
            salida.append((n, t))
        pila = 0
        for ch in salida[-1][1]:
            pila = pila + 1 if ch == "«" else max(0, pila - 1) if ch == "»" else pila
        abierta = pila > 0
    return salida


def citas(md):
    """Lo que va entre «», párrafo a párrafo, con las «» de dentro emparejadas («dijo «no» y se fue» es
    una cita). → (citas, abiertas): `abiertas` son las líneas donde empieza un párrafo con una « que no
    se cierra.

    Por párrafos, y no en el documento entero (equipo rojo, 28-nov-2026): una « suelta dejaba la pila
    abierta para siempre, ninguna cita posterior se comprobaba y la puerta salía en verde. En un párrafo
    con una « sin cerrar no se sabe qué cita es de fuera y cuál de dentro, así que se comprueban TODAS
    sus parejas, también lo que va de la « suelta al final, y el párrafo se señala.
    """
    salida, abiertas = [], []
    for n, linea in _unidades(md):
        pila, propias = [], []
        for i, ch in enumerate(linea):
            if ch == "«":
                pila.append(i)
            elif ch == "»" and pila:
                ini = pila.pop()
                propias.append((len(pila), linea[ini + 1:i]))
        if pila:
            abiertas.append(n)
            salida.extend(t for _, t in propias)
            salida.append(linea[pila[0] + 1:])
        else:
            salida.extend(t for prof, t in propias if prof == 0)
    return salida, abiertas


def _manuscrito(ruta):
    if os.path.isfile(ruta) and ruta.lower().endswith(".txt"):
        return open(ruta, encoding="utf-8", errors="replace").read()
    spec = importlib.util.spec_from_file_location("hi_manuscrito", os.path.join(AQUI, "hi-manuscrito.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return "\n\n".join(m.texto(f) for f in m.ficheros(ruta))


HUECO = 3000   # lo más que puede saltarse un […] entre dos trozos de la misma cita, en letras


def _esta(trozos, libro):
    """¿Están los trozos en el libro, EN ESE ORDEN, cerca unos de otros y como palabras enteras?

    Antes cada trozo se buscaba suelto en el libro entero (equipo rojo, 28-nov-2026): «la … a … de …
    se … no» salía como cita buena. Ahora el segundo trozo tiene que venir detrás del primero, a menos
    de HUECO letras, y ninguno vale si corta una palabra por la mitad.
    """
    pats = [re.compile(r"(?<!\w)" + re.escape(t) + r"(?!\w)") for t in trozos]
    for m in pats[0].finditer(libro):
        pos, bien = m.end(), True
        for p in pats[1:]:
            sig = p.search(libro, pos, pos + HUECO + 1000)
            if not sig or sig.start() - pos > HUECO:
                bien = False
                break
            pos = sig.end()
        if bien:
            return True
    return False


def comprobar(texto_libro, md, minimo=4):
    """→ (buenas, malas, abiertas). Una cita con un trozo de una sola palabra entre […] no se puede
    comprobar («Marta […] la puerta» casa con cualquier libro): cuenta como mala, y se reescribe entera."""
    libro = norm(texto_libro)
    buenas, malas = [], []
    lista, abiertas = citas(md)
    for c in lista:
        trozos = [norm(t).strip(" .,;:") for t in re.split(r"\[…\]|\[\.\.\.\]|…|\.\.\.", c)]
        trozos = [t for t in trozos if t]
        if not trozos or sum(len(t.split()) for t in trozos) < minimo:
            continue
        cortos = len(trozos) > 1 and any(len(t.split()) < 2 for t in trozos)
        (malas if cortos or not _esta(trozos, libro) else buenas).append(c)
    return buenas, malas, abiertas


def main(argv):
    if len(argv) < 2 or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    minimo = 4
    if "--min" in argv:
        i = argv.index("--min")
        minimo = int(argv[i + 1])
    libro = _manuscrito(os.path.expanduser(argv[0]))
    if not libro.strip():
        print(f"⚠️ No hay manuscrito en «{argv[0]}»: no se pueden comprobar las citas.")
        return 2
    md = open(os.path.expanduser(argv[1]), encoding="utf-8").read()
    buenas, malas, abiertas = comprobar(libro, md, minimo)
    total = len(buenas) + len(malas)
    print(f"=== CITAS: {total} comprobadas · {len(buenas)} están en el libro · {len(malas)} NO ===")
    for c in malas:
        corta = re.sub(r"\s+", " ", c)
        print(f"  ✗ «{corta[:140]}{'…' if len(corta) > 140 else ''}»")
    if malas:
        print("Cópialas del manuscrito tal cual o quítalas del informe, y vuelve a pasar esta comprobación.")
    if abiertas:
        print(f"  ✗ Una « sin cerrar en la(s) línea(s) {', '.join(map(str, abiertas[:12]))} del informe: ciérrala o quítala.")
    return 1 if (malas or abiertas) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
