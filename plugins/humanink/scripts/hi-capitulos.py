#!/usr/bin/env python3
"""Qué ficheros son los capítulos del libro, en qué orden, y cómo se llama la versión siguiente (28-nov-2026).

Lo usan latest-chapters.sh (qué se lee) y next-output.sh (dónde se escribe). Antes cada uno lo hacía
a su manera y solo valían los que llevan «-vN»: los «cap-01.docx» que trae el autor no se leían, y en
una carpeta con unos y otros desaparecían capítulos. Además, una copia, lo que queda «para ti» o el
«~$…» que deja Word al abrir un fichero pasaban por capítulos. Y nada de eso se avisaba.

    hi-capitulos.py <capitulos/>                     los capítulos, uno por línea, en el orden del libro
    hi-capitulos.py <capitulos/> --siguiente <cap>   SOURCE= el capítulo pedido · OUT= su versión siguiente
    hi-capitulos.py <capitulos/> --pedido <cap>      ¿se sabe cuál es? Sale con 4 y da la lista si no hay número
                                                     o ese número es de varios ficheros
    hi-capitulos.py <fichero.docx> --version-de      MODE= · SOURCE= ese fichero · OUT= su versión siguiente
    hi-capitulos.py <fichero.docx> --texto-aparte <cap>
                                                     lo mismo, pero si ese fichero es el libro entero OUT es un
                                                     documento aparte («… - texto nuevo.docx»), no una versión
    hi-capitulos.py <carpeta del libro> --donde     la carpeta de los capítulos: «capitulos», «Capítulos»…,
                                                     o ella misma, si es la que se llama así
    hi-capitulos.py <ruta> --libro                   el libro de esa ruta: con un capítulo, o con la carpeta de
                                                     los capítulos, la que los contiene; si no, la misma ruta

OUT es siempre un nombre que no existe. Antes era «el número de SOURCE más uno»: si el autor daba la
ruta de la v01 y ya había una v02, OUT era esa v02, y el motor escribe encima sin avisar.

De cada capítulo sale un fichero: el de la versión más alta y, si empatan, el más reciente. El original
sin «-vN» es la versión 0; «-corregido» y «-humanizado» son el mismo capítulo, no otro.

Es un capítulo lo que lleva «-vN» (con cualquier nombre), un número, una palabra como «capítulo» o
«relato», o una parte del libro con nombre propio (prólogo, epílogo…). Lo que empieza por «notas»,
«escaleta», «personajes»… no lo es. De lo que no reconoce da el nombre, para que nadie crea que se ha
leído. No avisa de las copias con el original al lado ni de los documentos que escribe HumanInk.

Los avisos van por stderr. Sale con 0 si hay capítulos y con 3 si no hay ninguno (o no hay carpeta). Cualquier otro
código es un fallo, y quien llama tiene que decirlo: no es lo mismo que «no hay capítulos» (el 1 es lo
que da Python cuando se rompe, por eso no se usa).
"""
import os
import re
import sys
import unicodedata

for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")

NO_HAY = 3
CUAL = 4

# --- Cómo se llaman las cosas (siempre sin tildes y en minúsculas) ------------------------------------
CAP = "capitulo|capitol|cap|chapter|ch"
PIEZA = CAP + "|episodio|episode|escena|scene|relato|cuento"
DIVISION = "parte|part|acto|act"
PARTE = DIVISION + "|libro|book"                         # «Libro 2 - cap 3»; «Libro completo» a secas no es un capítulo
NOTA_DEL_AUTOR = "nota (?:del?|de la) autora?|author s note|author note"
DELANTE = ("dedicatoria|dedication", "nota previa", "prefacio|preface|foreword", "preambulo|preamble",
           "introduccion|introduction", "prologo|proleg|prologue")
DETRAS = ("epilogo|epileg|epilogue|afterword", "coda", "nota final", NOTA_DEL_AUTOR, "apendices?|appendix",
          "anexos?", "agradecimientos|acknowledge?ments")
SIN_SITIO = "interludio|interlude"                       # es del libro, pero puede ir en cualquier lugar
# «guion» a secas no está: la obra puede ser un guion.
APUNTES = ("notas?|notes?|escaletas?|outlines?|biblias?|bible|sinopsis|synopsis|premisas?|premise|personajes?|"
           "characters?|esquemas?|resumen(?:es)?|summar(?:y|ies)|fichas?|indice|cronologia|documentacion|ideas|"
           "guion (?:de )?escenas|guion del escritor")

# Solo los que se escriben en una palabra: «treinta» podría ser «treinta y uno», y «twenty», «twenty one».
EN_LETRA = {p: n for n, ps in enumerate((
    "", "uno una one primero primera primer first", "dos two segundo segunda second",
    "tres three tercero tercera tercer third", "cuatro four cuarto cuarta fourth", "cinco five quinto quinta fifth",
    "seis six sexto sexta sixth", "siete seven septimo septima seventh", "ocho eight octavo octava eighth",
    "nueve nine noveno novena ninth", "diez ten", "once eleven", "doce twelve", "trece thirteen",
    "catorce fourteen", "quince fifteen", "dieciseis sixteen", "diecisiete seventeen", "dieciocho eighteen",
    "diecinueve nineteen", "veinte", "veintiuno", "veintidos", "veintitres", "veinticuatro", "veinticinco",
    "veintiseis", "veintisiete", "veintiocho", "veintinueve")) for p in ps.split()}
ROMANO = re.compile(r"(?:c|xc|l?x{0,3}|xl)(?:ix|iv|v?i{0,3})$")

# --- Versiones, copias y documentos que no son el libro -----------------------------------------------
VERSION = re.compile(r"[\s._-]+v([0-9]+)", re.I)          # «cap-01-v2», «Capítulo 1 v2», «cap_01_v2»
# Repetible: «cap-01-corregido-humanizado» es el capítulo 1 corregido y luego humanizado, no otro capítulo.
ARREGLADO = re.compile(r"(?:[\s._-]+(?:corregid|humanizad)[oa]s?(?:\s*\([0-9]+\))?)+$", re.I)
# La segunda corrección y el segundo humanizado se llaman « (2)» para no pisar el primero: no son copias.
# (Desde el 2: HumanInk no escribe « (1)», eso es una descarga repetida.)
SEGUNDA_VUELTA = re.compile(r"(?:corregid|humanizad)[oa]s?\s*\((?:[2-9]|[1-9][0-9]+)\)$", re.I)
# El libro entero en un fichero: «Libro-m01-v03», «Libro-v03» o, con la numeración antigua, «Libro-b28».
# Vale la última marca, y lo que va detrás («-corregido», «-final») no pasa a la versión siguiente.
LIBRO = (re.compile(r"(.+)-(m[0-9]+-v)([0-9]+)", re.I), re.compile(r"(.+)-([vb])([0-9]+)", re.I))
# La coletilla de un documento aparte («Casa - texto nuevo cap 04 (2)»): al hacer otro no se encadena.
APARTE = re.compile(r"(?:\s+-\s+texto nuevo(?:\s+cap\s+[0-9]+[a-z]?)?(?:\s*\([0-9]+\))?)+$", re.I)
# El separador antes de «copia» es obligatorio: «fotocopia» no es una copia.
COPIAS = (re.compile(r"(?:[\s_-]+cop(?:ia|y)(?:\s*[0-9]+)?|\s*\([0-9]+\))$"),
          re.compile(r"^cop(?:ia|y)(?:\s*\([0-9]+\))?\s+(?:de|of)\s+"))
# El mismo filtro que aplica latest-chapters.sh al libro en un solo fichero.
DE_HUMANINK = re.compile(r"^(?:informe-(?:lectura|editor|beta|estilo|mercado|integrado)-|plan-reescritura|"
                         r"registro-reescritura)|-para-ti")
SOBRE_OTRO = ("informe", "diagnostico", "plan", "registro")
# Un número de hasta tres cifras («1984» y «2024-01-15» no son capítulos) y la letra que lleve pegada («07b»).
NUM = r"([0-9]{1,3})(?![0-9])(?:-?([a-z])(?![a-z0-9]))?"


def plano(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c)).lower()


def palabras(s):
    return " ".join(re.findall(r"[a-z0-9]+", s))


def natural(s):
    """Para que el 10 vaya detrás del 9. Texto y números se alternan, así que siempre se pueden comparar."""
    return tuple(int(x) if i % 2 else x for i, x in enumerate(re.split(r"([0-9]+)", s)))


def romano(s):
    if not s or not ROMANO.match(s):
        return None
    v = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
    return sum(-v[a] if v.get(b, 0) > v[a] else v[a] for a, b in zip(s, s[1:] + " "))


def con_cifras(p):
    """«capitulo iv» → «capitulo 4», «parte segunda» → «parte 2»."""
    def cambia(m):
        n = EN_LETRA.get(m[2]) or romano(m[2])
        return f"{m[1]}{n}" if n else m[0]
    return re.sub(rf"(?<![a-z])((?:{CAP}|{PARTE})[\W_]+)([a-z]+)(?![a-z0-9])", cambia, p)


def tras(que, b):
    """El primer número que va detrás de una de esas palabras."""
    return re.search(rf"(?<![a-z])(?:{que})[\W_]*{NUM}", b)


def partes(tallo):
    """(nombre sin la versión, versión, principio del nombre siguiente, número de la versión siguiente)"""
    m = VERSION.search(tallo)
    if m and m.start():
        return tallo[:m.start()], int(m[1]), tallo[:m.start(1)], int(m[1]) + 1
    base = ARREGLADO.sub("", tallo) or tallo
    return base, 0, base + "-v", 2


def marca(tallo):
    """«Libro-M01-V03-final» → («Libro», «m01-v», 3, las dos cifras que ocupa). None si no lleva versión."""
    m = next((m for m in (que.match(tallo) for que in LIBRO) if m), None)
    return m and (m[1], m[2].lower(), int(m[3]), len(m[3]))


def manuscrito(que):
    """«m10-v» → 10. None si la numeración no lleva «m»."""
    return int(que[1:-2]) if que.startswith("m") else None


def vigentes(rutas):
    """De los ficheros que llevan el libro entero, quita los de un manuscrito ya superado.

    «Casa-m09-v28» va antes que «Casa-m10-v02»: entre los de un mismo libro manda la «m» y, dentro de ella, la «v».
    A los que no llevan «m», y a otro libro de la misma carpeta, no les afecta (30-nov-2026)."""
    marcas = [(r, marca(os.path.basename(r)[:-5])) for r in rutas]
    de = [(r, k and plano(k[0]), k and manuscrito(k[1])) for r, k in marcas]
    tope = {}
    for _, titulo, n in de:
        if n is not None:
            tope[titulo] = max(n, tope.get(titulo, n))
    return [r for r, titulo, n in de if n is None or n == tope[titulo]]


def es_copia(p, todos):
    """¿Está también el original? Se quitan de una en una las marcas de copia: «cap-01 - copia (2)»."""
    for que in COPIAS:
        if que is COPIAS[0] and SEGUNDA_VUELTA.search(p):
            continue                                       # el «(2)» de la segunda vuelta no es marca de copia
        q = que.sub("", p)
        if q and q != p and (q in todos or es_copia(q, todos)):
            return True
    return False


def seccion(w):
    """Dónde va una parte con nombre propio: (0, n) delante, (3, n) detrás, (2, 0) sin lugar fijo; None si no lo es."""
    for zona, lista in ((0, DELANTE), (3, DETRAS)):
        for i, que in enumerate(lista):
            if re.search(rf"\b(?:{que})\b", w):
                return zona, i
    return (2, 0) if re.search(rf"\b(?:{SIN_SITIO})\b", w) else None


def es_capitulo(w):
    t = re.sub(r"^[0-9]+(?:[a-z]\b)?\s*", "", w)           # «00 Escaleta», «03 Personajes»
    if re.match(rf"(?:{NOTA_DEL_AUTOR}|nota final|nota previa)\b", t):
        return True
    if re.match(rf"(?:{APUNTES})\b", t):
        return False
    return bool(seccion(w) or re.search(r"[0-9]", w) or re.search(rf"\b(?:{PIEZA}|{DIVISION})\b", w))


def clave(b):
    """Sus números, en orden: «parte-2-cap-01» va detrás de «parte-1-cap-09». None si ninguno es de capítulo."""
    if not (tras(PIEZA, b) or re.match(NUM, b)):
        return None
    return tuple((int(n), letra) for n, letra in re.findall(r"(?<![0-9])" + NUM, b))


def numero(b, especial):
    """El número de capítulo y su letra. «1-03 La casa» no lo tiene: no se sabe si es el 1 o el 3."""
    m = tras(CAP, b) or tras(PIEZA, b)
    if not m and not especial:
        m = re.match(NUM + r"(?![\s._-]?[0-9])", b)
    return (int(m[1]), m[2] or "") if m else None


def los_word(carpeta):
    """{nombre: fecha}, sin los ocultos ni los «~$…» que deja Word al abrir un fichero"""
    with os.scandir(carpeta) as todo:
        return {f.name: f.stat().st_mtime for f in todo
                if f.name.lower().endswith(".docx") and not f.name.startswith((".", "~$")) and f.is_file()}


def leer(carpeta):
    """(capítulos en el orden del libro, nombres que no se reconocen)"""
    hay = los_word(carpeta)
    llano = {n: plano(n[:-5]) for n in hay}
    todos = set(llano.values())
    raices = {partes(p)[0] for p in todos}

    grupos = {}
    for n, p in llano.items():
        raiz = partes(p)[0]
        if DE_HUMANINK.search(p) or es_copia(p, todos):
            continue
        if raiz.startswith(SOBRE_OTRO) and any(r != raiz and raiz.endswith("-" + r) for r in raices):
            continue
        grupos.setdefault(raiz, []).append(n)

    caps, otros = [], []
    for raiz, nombres in grupos.items():
        b = con_cifras(raiz)
        w = palabras(b)
        if not es_capitulo(w) and not any(re.search(r"-v[0-9]", llano[n]) for n in nombres):
            otros += nombres
            continue
        mejor = max(nombres, key=lambda n: (partes(n[:-5])[1], hay[n], natural(llano[n])))
        k, esp = clave(b), seccion(w)
        if k is not None:
            orden = (1, k)
        elif esp and not re.search(rf"\b(?:{PARTE}) [0-9]", w):
            orden = esp
        else:
            orden = (2, 0)                                 # «Parte 2 - Prólogo» tampoco va al principio del libro
        caps.append({"fichero": mejor, "base": raiz, "orden": orden + (natural(raiz),), "numero": numero(b, esp),
                     "clave": k if not esp or tras(PIEZA, b) else None})
    return sorted(caps, key=lambda c: c["orden"]), sorted(otros, key=lambda n: natural(llano[n]))


def di(*lineas):
    print("\n".join(lineas), file=sys.stderr)


def avisar(caps, otros):
    if otros:
        di("⚠️  En capitulos/ hay .docx que no reconozco como capítulos y no los he leído:",
           *(f"      {n}" for n in otros),
           "    Díselo al autor. Si alguno es un capítulo, ponle su número («cap-07.docx» o «07 - La llegada.docx»).")
    iguales = {}
    for c in caps:
        if c["clave"]:
            iguales.setdefault(c["clave"], []).append(c["fichero"])
    for nombres in iguales.values():
        if len(nombres) > 1:
            di("⚠️  Hay más de un fichero para el mismo capítulo. Los leo todos; pregunta al autor cuál vale:",
               "      " + " · ".join(nombres))
    sueltos = [c["fichero"] for c in caps if c["orden"][0] == 2]
    if sueltos and any(c["orden"][0] == 1 for c in caps):
        di("⚠️  Estos no llevan número de capítulo y no sé en qué lugar del libro van. Los leo detrás de los "
           "numerados; pregunta al autor:", "      " + " · ".join(sueltos))


def libre(carpeta, principio, v, ancho=1):
    """El primer nombre que no existe, a partir de esa versión. Lo que se escribe no pisa nada."""
    while os.path.lexists(f"{carpeta}/{principio}{v:0{ancho}d}.docx"):
        v += 1
    return f"{carpeta}/{principio}{v:0{ancho}d}.docx"


def pedidos(caps, pedido):
    """(número, letra, los capítulos que son ese). El número es None si en lo pedido no hay ninguno."""
    p = con_cifras(plano(pedido))
    m = tras(CAP, p) or re.search(r"(?<![0-9])" + NUM, p)
    if not m:
        return None, "", []
    n, letra = int(m[1]), m[2] or ""
    nombre = f"cap-{n:02d}{letra}"
    son = [c for c in caps if c["numero"] and c["numero"][0] == n and (not letra or c["numero"][1] == letra)]
    for mejor in (lambda c: c["numero"][1] == letra, lambda c: c["base"] == nombre):
        if len(son) > 1:
            son = [c for c in son if mejor(c)] or son
    return n, letra, son


def claro(caps, pedido):
    """¿Se sabe con qué capítulo se trabaja? Sí sin capítulos todavía, o con un número de uno o de ninguno (nuevo).

    Para escribir no vale suponer: sin número se tomaba el capítulo 1 sin decirlo."""
    n, _, son = pedidos(caps, pedido)
    if not caps or (n is not None and len(son) <= 1):
        return True
    di("⚠️  Este libro va por capítulos y no sé con cuál trabajar. " + ("Ese número es de varios:" if son else "Los que hay:"),
       *(f"      {c['fichero']}" for c in son or caps))
    return False


def siguiente(carpeta, caps, pedido):
    """(el fichero del capítulo pedido, o "" si no está o no se sabe cuál es; dónde se escribe su versión siguiente)"""
    n, letra, son = pedidos(caps, pedido)
    if n is None:
        n, letra, son = pedidos(caps, "1")
    nombre = f"cap-{n:02d}{letra}"
    if len(son) > 1:
        di(f"⚠️  Hay más de un capítulo {n}{letra} en capitulos/ y no sé cuál es. Pregunta al autor antes de escribir:",
           "      " + " · ".join(c["fichero"] for c in son))
        son = []
    fichero = son[0]["fichero"] if son else ""
    principio, v = partes(fichero[:-5])[2:] if son else (nombre + "-v", 1)
    return fichero and f"{carpeta}/{fichero}", libre(carpeta, principio, v)


def es_la_de_capitulos(carpeta):
    return plano(os.path.basename(os.path.abspath(carpeta))) == "capitulos"


def version_de(ruta):
    """(MODE, dónde se escribe la versión siguiente a ese fichero, la posterior que ya hay o "")

    Va detrás de la última que haya, aunque el fichero no sea el último: las posteriores no se tocan."""
    carpeta, nombre = os.path.split(ruta)
    carpeta, tallo = carpeta or ".", nombre[:-5]
    hay = los_word(carpeta)
    posteriores = {}                                       # los de un manuscrito (m) más alto que el que se continúa
    if es_la_de_capitulos(carpeta):
        modo, ancho = "chapters", 1
        base, v, principio, sig = partes(tallo)
        suyas = {n: partes(n[:-5])[1] for n in hay if plano(partes(n[:-5])[0]) == plano(base)}
    else:
        m = marca(tallo)
        base = m[0] if m else ARREGLADO.sub("", tallo) or tallo
        del_libro = {n: k for n, k in ((n, marca(n[:-5])) for n in hay) if k and plano(k[0]) == plano(base)}
        if m:
            _, que, v, ancho = m
            sig = v + 1
        elif del_libro:                                    # sin versión, pero hay otras con ella: se sigue esa numeración
            _, que, _, ancho = max((del_libro[n] for n in vigentes(del_libro)), key=lambda k: k[2])
            v = sig = 0
        else:                                              # sin versión: cuenta como la v01
            que, ancho, v, sig = "m01-v", 2, 0, 2
        modo = "builds" if que == "b" else "manuscrito"
        principio = f"{base}-{que}"
        # «m9» y «m09» son el mismo manuscrito: se compara el número, no cómo está escrito.
        suyas = {n: k[2] for n, k in del_libro.items()
                 if k[1] == que or (manuscrito(que) is not None and manuscrito(k[1]) == manuscrito(que))}
        if manuscrito(que) is not None:
            posteriores = {n: (manuscrito(k[1]), k[2]) for n, k in del_libro.items()
                           if (manuscrito(k[1]) or 0) > manuscrito(que)}
    destino = libre(carpeta, principio, max([sig, *(s + 1 for s in suyas.values())]), ancho)
    todos = {plano(n[:-5]) for n in hay}
    detras = {**{n: (0, s) for n, s in suyas.items() if s > v}, **posteriores}
    despues = [n for n in detras if not es_copia(plano(n[:-5]), todos) and not DE_HUMANINK.search(plano(n[:-5]))]
    return modo, destino, max(despues, key=lambda n: (detras[n], hay[n])) if despues else ""


def texto_aparte(ruta, pedido):
    """Como version_de, para quien escribe solo un trozo (30-nov-2026).

    Si el fichero es un capítulo, su versión siguiente. Si es el libro entero, un documento aparte: lo escrito era
    una «versión siguiente» del libro que solo llevaba ese trozo, y pasaba a ser el manuscrito."""
    carpeta, nombre = os.path.split(ruta)
    carpeta = carpeta or "."
    modo, destino, posterior = version_de(ruta)
    if modo == "chapters":
        return modo, destino, posterior
    tallo = APARTE.sub("", nombre[:-5]) or nombre[:-5]
    m = marca(tallo)
    base = m[0] if m else ARREGLADO.sub("", tallo) or tallo
    # Sin nada que parezca una versión: latest-chapters.sh toma por el libro lo que lleve «-v3» o «-b32».
    base = re.sub(r"-(?=[vbm][0-9])", " ", base, flags=re.I)
    n, letra, _ = pedidos([], pedido)
    principio = f"{carpeta}/{base} - texto nuevo" + ("" if n is None else f" cap {n:02d}{letra}")
    destino, k = principio + ".docx", 1
    while os.path.lexists(destino):
        k += 1
        destino = f"{principio} ({k}).docx"
    return modo, destino, posterior


def donde(carpeta):
    """La carpeta de los capítulos de ese libro, o "" si no tiene."""
    try:
        with os.scandir(carpeta) as todo:
            hay = sorted((f.name for f in todo if f.is_dir() and plano(f.name) == "capitulos"),
                         key=lambda n: (n != "capitulos", n))
    except (FileNotFoundError, NotADirectoryError):
        return ""
    for nombre in hay if len(hay) > 1 else ():             # dos carpetas («capitulos» y «Capítulos»): la que tenga algo
        if leer(f"{carpeta}/{nombre}")[0]:
            return f"{carpeta}/{nombre}"
    return f"{carpeta}/{hay[0]}" if hay else carpeta if es_la_de_capitulos(carpeta) else ""


def libro(ruta):
    """El libro: el Word o la carpeta que te dan. Con un capítulo, o con la carpeta de los capítulos, la que los contiene.

    Ahí están la biblia, el plan y los informes: «capitulos/» no es la carpeta del libro."""
    carpeta = (os.path.dirname(ruta) or ".") if os.path.isfile(ruta) else ruta
    return os.path.dirname(os.path.abspath(carpeta)) if donde(carpeta) == carpeta else ruta


def fuera(texto):
    # En bytes: la ruta sale tal como está en el disco y, en Windows, sin el «\r» que print añade a cada línea.
    sys.stdout.buffer.write(os.fsencode(texto) + b"\n")


USO = ("Uso: hi-capitulos.py <capitulos/> [--siguiente <capítulo> | --pedido <capítulo>]\n"
       "     hi-capitulos.py <fichero.docx> --version-de\n"
       "     hi-capitulos.py <fichero.docx> --texto-aparte <capítulo>\n"
       "     hi-capitulos.py <carpeta del libro> --donde\n"
       "     hi-capitulos.py <ruta> --libro\n"
       "     hi-capitulos.py <carpeta del libro> --vigentes    (la lista de ficheros, por la entrada)")


def aviso_arreglado(ruta):
    """Si el Word de partida es el que dejó el corrector o el humanizador, se dice (UAT 2.4.0: el escritor
    fantasma partió del «-corregido.docx», con cambios sin aceptar, sin avisar). Se lee como si se aceptaran."""
    nombre = os.path.basename(ruta)
    base = os.path.splitext(nombre)[0]
    if not ARREGLADO.search(base):
        return
    quien = "el humanizador" if re.search(r"humanizad", base, re.I) else "el corrector"
    pendientes = False
    try:
        import zipfile
        with zipfile.ZipFile(ruta) as z:
            xml = z.read("word/document.xml")
        pendientes = b"<w:ins " in xml or b"<w:del " in xml
    except (OSError, KeyError, ValueError, Exception):
        pass
    if pendientes:
        di(f"ℹ️  Parto de «{nombre}», el Word que dejó {quien}. Tiene cambios sin aceptar: lo leo como si los "
           "aceptaras todos. Díselo al autor en una línea; si quiere partir del Word de antes, que te diga cuál.")
    else:
        di(f"ℹ️  Parto de «{nombre}», el Word que dejó {quien}. Díselo al autor en una línea.")


def main(args):
    orden = args[1] if len(args) > 1 else ""
    cuantos = {"": 1, "--siguiente": 3, "--pedido": 3, "--version-de": 2, "--texto-aparte": 3, "--donde": 2,
               "--libro": 2, "--vigentes": 2}
    if len(args) != cuantos.get(orden) or (
            orden in ("--version-de", "--texto-aparte") and not args[0].lower().endswith(".docx")):
        di(USO)
        return 2
    ruta = args[0].rstrip("/") or ("/" if args[0] else ".")   # vacío es «aquí», nunca la raíz del disco
    try:
        if orden == "--donde":
            carpeta = donde(ruta)
            if carpeta:
                fuera(carpeta)
            return 0 if carpeta else NO_HAY
        if orden == "--libro":
            fuera(libro(ruta))
            return 0
        if orden == "--vigentes":
            for linea in vigentes([os.fsdecode(x) for x in sys.stdin.buffer.read().split(b"\n") if x]):
                fuera(linea)
            return 0
        if orden in ("--version-de", "--texto-aparte"):
            modo, destino, posterior = (version_de(ruta) if orden == "--version-de"
                                        else texto_aparte(ruta, args[2]))
            if posterior:
                di(f"⚠️  Hay una versión posterior a {os.path.basename(ruta)}: {posterior}. Pregunta al autor de cuál "
                   "quiere partir.",
                   f"    Si es de {os.path.basename(ruta)}, lo nuevo se guardará en {os.path.basename(destino)}, "
                   "y las versiones que ya hay no se tocan.")
            aviso_arreglado(ruta)
            for linea in (f"MODE={modo}", f"SOURCE={ruta}", f"OUT={destino}"):
                fuera(linea)
            return 0
        caps, otros = leer(ruta)
    except OSError as e:
        di(f"No puedo leer {ruta}: {e.strerror or e}")
        return 2
    if orden == "--pedido":
        return 0 if claro(caps, args[2]) else CUAL
    if orden:
        fichero, destino = siguiente(ruta, caps, args[2])
        if fichero:
            aviso_arreglado(fichero if os.path.isabs(fichero) else os.path.join(ruta, fichero))
        fuera(f"SOURCE={fichero}")
        fuera(f"OUT={destino}")
    else:
        avisar(caps, otros)
        for c in caps:
            fuera(f"{ruta}/{c['fichero']}")
    return 0 if caps else NO_HAY


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
