#!/usr/bin/env python3
"""El manuscrito entero, como texto: lo que tiene que leer un informe (28-nov-2026).

El lector beta y el de estilo leían el libro con una expresión regular sobre CADA Word de la
carpeta y lo cortaban a 5.000 y 4.000 caracteres: de una novela de 70.000 palabras veían las tres
primeras páginas, mezcladas con la biblia y con los informes que HumanInk deja al lado. Y si el
autor les daba la ruta de un fichero, no leían nada (`"$CARPETA"/*.docx` con un fichero no casa).

Aquí se decide QUÉ es el manuscrito con la misma regla que el resto del equipo
(`latest-chapters.sh`: versiones o capítulos, nunca un informe) y se lee con el lector del
propio plugin (`md2docx.py --read`: los cambios pendientes aceptados, las imágenes marcadas).

    hi-manuscrito.py <carpeta|fichero>                el texto entero, fichero a fichero
    hi-manuscrito.py <carpeta|fichero> --lista        solo las rutas, una por línea
    hi-manuscrito.py <carpeta|fichero> --muestra N    unas N palabras repartidas por el libro
                                                       (principio, medio y final), no las primeras N
    … --a <fichero.txt>                               lo guarda junto a ese nombre, con la huella del
                                                       libro («m.txt» → «m-1a2b3c4d.txt»), y dice dónde
                                                       y en qué tramos leerlo
    hi-manuscrito.py <carpeta|fichero> --slug         el nombre corto para los informes
                                                       («Mi Novela-v3.docx» → «mi-novela-v3»)
    hi-manuscrito.py <carpeta|fichero> --medir        las cifras de CADA Word del libro, una línea por
                                                       fichero, con sus cambios sin aceptar, y el total
    hi-manuscrito.py <carpeta|fichero> --aviso        solo el aviso de libro grande (más de 120.000
                                                       palabras), o nada: para los flujos que leen el
                                                       libro entero por su cuenta (2-dic-2026)

`--a` es lo normal para un libro entero: una novela son 400.000 letras, y una salida así no cabe
en la respuesta de un comando (se corta, o queda en un fichero aparte que nadie lee). Guardado en
un .txt, se lee con la herramienta Read por tramos, y el script dice cuáles: ninguno se salta.

El nombre lleva la huella del libro (equipo rojo, 28-nov-2026): con un nombre fijo, un informe pedido
sin manuscrito leía el .txt que había dejado OTRO libro horas antes. Y sin manuscrito se borra el del
nombre antiguo, para que no quede nada que leer por error.
"""
import hashlib
import time
import importlib.util
import os
import re
import subprocess
import sys

for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")

AQUI = os.path.dirname(os.path.abspath(__file__))
LEGIBLES = (".docx", ".md", ".txt")
# Por encima de estas palabras, leer el libro entero puede no caber en una conversación (equipo rojo,
# 30-nov-2026: 153.000 palabras son unos 214.000 tokens). Se avisa; no se recorta ni se prohíbe.
LIBRO_GRANDE = 120_000


def _md2docx():
    spec = importlib.util.spec_from_file_location("md2docx", os.path.join(AQUI, "md2docx.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def ficheros(ruta):
    """Las rutas que forman el manuscrito. Con un fichero, ese fichero: lo ha elegido el autor."""
    ruta = os.path.expanduser(ruta)
    if os.path.isfile(ruta):
        return [ruta] if ruta.lower().endswith(LEGIBLES) else []
    if not os.path.isdir(ruta):
        return []
    r = subprocess.run(["bash", os.path.join(AQUI, "latest-chapters.sh"), ruta],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.stderr:
        sys.stderr.write(r.stderr)
    return [l for l in r.stdout.splitlines() if l.strip() and l.strip() != "(no previous chapters)"]


def texto(f):
    if f.lower().endswith(".docx"):
        return _md2docx().read_docx_text(f)
    with open(f, encoding="utf-8", errors="replace") as h:
        return h.read()


def _motor():
    """El medidor del motor (`comparar.py`), que trae consigo el lector de Word (`.D`). Aquí solo se usa."""
    spec = importlib.util.spec_from_file_location("comparar", os.path.join(AQUI, "ooxml", "comparar.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _recuento():
    """El recuento común de palabras y de párrafos (`hi-recuento.py`), el mismo para todo el plugin."""
    if "_RECUENTO" not in globals():
        spec = importlib.util.spec_from_file_location("hi_recuento", os.path.join(AQUI, "hi-recuento.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        globals()["_RECUENTO"] = m
    return globals()["_RECUENTO"]


# Lo que se puede sumar entre capítulos. Una media, una mediana o un porcentaje, no: el total no los da.
SUMABLES = (("palabras", "palabras"), ("parrafos", "párrafos"),
            ("cortes_de_escena", "cortes de escena"), ("frases", "frases"))


def _marcas(autores):
    if not autores:
        return "sin cambios pendientes"
    detalle = ", ".join(f"{a or 'sin autor'}: {n}" for a, n in sorted(autores.items(), key=lambda x: (-x[1], x[0])))
    return f"⚠️ {sum(autores.values())} marcas de cambio sin aceptar ({detalle})"


def medir(fs):
    """Las cifras de cada fichero y el total, para un libro que va en varios (28-nov-2026).

    El plan medía solo el fichero «actual», que con un Word por capítulo es el capítulo 1: sus cifras
    pasaban por las del libro entero. Palabras y párrafos son los del recuento común (`hi-recuento.py`:
    los párrafos, como los cuenta el motor, con vacíos, tablas y cuadros de texto), los mismos que dan
    `--aviso` y la cabecera del texto guardado con `--a`. El resto (frases, cortes de escena) es del motor.
    """
    motor, recuento = _motor(), _recuento()
    suma, autores, medidos, lineas = {}, {}, 0, []
    for f in fs:
        nombre = os.path.basename(f)
        if not f.lower().endswith(".docx"):
            lineas.append(f"  ⚠️ {nombre}: no se mide (solo se miden los Word)")
            continue
        try:
            m, marcas = dict(motor.metricas(f)), dict(motor.D.autores(f))
            m["palabras"], m["parrafos"] = recuento.palabras_docx(f), recuento.parrafos(f)
        except Exception as e:
            lineas.append(f"  ⚠️ {nombre}: no lo he podido medir ({type(e).__name__})")
            continue
        medidos += 1
        for clave, _ in SUMABLES:
            suma[clave] = suma.get(clave, 0) + m[clave]
        for a, veces in marcas.items():
            autores[a] = autores.get(a, 0) + veces
        media, dialogo = (str(m[k]).replace(".", ",") for k in ("frase_media", "dialogo_pct_lineas"))
        lineas.append(f"  {nombre}: " + " · ".join(f"{m[clave]} {rotulo}" for clave, rotulo in SUMABLES)
                      + f" (media {media}) · {dialogo} % de diálogo · {_marcas(marcas)}")
    aviso = "" if medidos == len(fs) else " ⚠️ EL TOTAL NO ES EL DEL LIBRO ENTERO"
    cabeza = f"=== MEDIDOS {medidos} de {len(fs)} fichero(s) ==={aviso}"
    if medidos:
        lineas.append("  TOTAL: " + " · ".join(f"{suma[clave]} {rotulo}" for clave, rotulo in SUMABLES)
                      + f" · {_marcas(autores)}")
    return "\n".join([cabeza] + lineas)


def slug(ruta):
    """El nombre corto con el que se llaman los informes de este libro.

    Los informes lo sacaban de `$ARGUMENTS` entero, y con opciones en la orden salía
    «informe-lectura-mi-novela---genero-thriller.md» (28-nov-2026). Va de la ruta sola: un fichero da
    su nombre sin la extensión; una carpeta, el suyo.
    """
    ruta = os.path.expanduser(ruta).rstrip("/")
    base = os.path.basename(ruta) or "manuscrito"
    if os.path.isfile(ruta):
        base = os.path.splitext(base)[0]
    return re.sub(r"\s+", "-", base.strip()).lower() or "manuscrito"


def palabras(t):
    """Las palabras de un texto: el recuento común de HumanInk (scripts/hi-recuento.py)."""
    return _recuento().palabras(t)


def muestra(t, n, trozos=3):
    """Unas `n` palabras en `trozos` tramos repartidos por el texto, cortados por párrafo.

    El estilo de un libro no está solo en su arranque: el primer capítulo es el más trabajado y el
    menos representativo. Si el libro cabe entero en `n`, va entero.
    """
    parrafos = [p for p in re.split(r"\n\s*\n", t) if p.strip()]
    total = sum(palabras(p) for p in parrafos)
    if total <= n:
        return t
    por_trozo = max(1, n // trozos)
    salida = []
    for i in range(trozos):
        # El tramo i empieza en la fracción i/(trozos-1) del libro: principio, medio, final.
        objetivo = 0 if trozos == 1 else round(i * (total - por_trozo) / (trozos - 1))
        acum, inicio = 0, 0
        for j, p in enumerate(parrafos):
            if acum >= objetivo:
                inicio = j
                break
            acum += palabras(p)
        tramo, cuenta = [], 0
        for p in parrafos[inicio:]:
            if cuenta >= por_trozo:
                break
            tramo.append(p)
            cuenta += palabras(p)
        pct = round(100 * objetivo / total)
        salida.append(f"[… tramo {i + 1} de {trozos}, hacia el {pct} % del libro …]\n\n" + "\n\n".join(tramo))
    return "\n\n".join(salida)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    ruta, resto = argv[0], argv[1:]
    if "--slug" in resto:
        print(slug(ruta))
        return 0
    fs = ficheros(ruta)
    if "--lista" in resto:
        print("\n".join(fs) if fs else "(no previous chapters)")
        return 0
    if "--medir" in resto:
        print(medir(fs) if fs else f"⚠️ NO HAY MANUSCRITO que medir en «{ruta}». Díselo al autor y pídele la ruta del libro.")
        return 0
    if "--aviso" in resto:
        grande = aviso_grande(sum(palabras(texto(f)) for f in fs)) if fs else ""
        if grande:
            print(grande)
        return 0
    n = None
    if "--muestra" in resto:
        i = resto.index("--muestra")
        n = int(resto[i + 1]) if i + 1 < len(resto) and resto[i + 1].isdigit() else 6000
    destino = None
    if "--a" in resto:
        i = resto.index("--a")
        destino = con_huella(resto[i + 1], ruta) if i + 1 < len(resto) else None
    if not fs:
        if destino:
            for viejo in (destino, resto[resto.index("--a") + 1]):
                if os.path.isfile(viejo):
                    os.remove(viejo)
        print(f"⚠️ NO HAY MANUSCRITO que leer en «{ruta}». Díselo al autor y pídele la ruta del libro "
              "antes de escribir una sola línea del informe.")
        return 0
    total = 0
    textos = []
    for f in fs:
        t = texto(f)
        total += palabras(t)
        textos.append((f, t))
    # Con --muestra el reparto es sobre el libro entero, no por fichero: con capítulos sueltos, el
    # «medio» del libro es el capítulo del medio.
    if n is not None and total > n:
        unido = "\n\n".join(f"=== {os.path.basename(f)} ===\n\n{t}" for f, t in textos)
        cabeza = f"=== MANUSCRITO: muestra de unas {n} palabras de {total} ({len(fs)} fichero(s)) ==="
        cuerpo = muestra(unido, n)
    else:
        cabeza = f"=== MANUSCRITO ENTERO: {total} palabras en {len(fs)} fichero(s) ==="
        cuerpo = "\n\n".join(f"=== {os.path.basename(f)} ({palabras(t)} palabras) ===\n\n{t}" for f, t in textos)
    if not destino:
        print(cuerpo)
        print()
        print(cabeza)
        return 0
    carpeta = os.path.dirname(os.path.abspath(destino))
    os.makedirs(carpeta, mode=0o700, exist_ok=True)
    barrer_copias(carpeta)
    cuerpo = partir_lineas(cuerpo)
    # El libro entero en /tmp: solo lo puede leer el usuario (UAT 2.4.0: quedaba a la vista de todos).
    fd = os.open(destino, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.chmod(destino, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        h.write(cuerpo + "\n")
    print(cabeza)
    # Se cuenta lo que se va a leer (con --muestra, la muestra), no el libro del que sale.
    grande = aviso_grande(palabras(cuerpo) if n is not None and total > n else total)
    if grande:
        print(grande)
    print(tramos(destino, cuerpo))
    return 0


def partir_lineas(t, maximo=1500):
    """Parte en varias líneas, por palabras, los párrafos de más de `maximo` letras.

    La herramienta Read corta cada línea a unas 2.000 letras, y un párrafo de una novela puede tener
    cinco veces eso (Krasznahorkai, Saramago, o un autor que no pulsa Intro): el final del párrafo no
    se leería. Los párrafos siguen separados por una línea en blanco; dentro, solo se parte la línea.
    """
    salida = []
    for linea in t.split("\n"):
        while len(linea) > maximo:
            corte = linea.rfind(" ", 0, maximo)
            corte = corte if corte > 0 else maximo
            salida.append(linea[:corte])
            linea = linea[corte:].lstrip()
        salida.append(linea)
    return "\n".join(salida)


def barrer_copias(carpeta, horas=24):
    """Borra las copias del libro («manuscrito-*») de más de un día que dejaron otras lecturas.

    Cada informe guarda el texto entero del libro en /tmp para leerlo por tramos, y ahí se quedaba.
    Solo se tocan las nuestras («manuscrito-*.txt»); lo demás de la carpeta no.
    """
    limite = time.time() - horas * 3600
    try:
        nombres = os.listdir(carpeta)
    except OSError:
        return
    for n in nombres:
        if not (n.startswith("manuscrito-") and n.endswith(".txt")):
            continue
        f = os.path.join(carpeta, n)
        try:
            if os.path.isfile(f) and os.path.getmtime(f) < limite:
                os.remove(f)
        except OSError:
            pass


def con_huella(destino, ruta):
    """«/tmp/humanink/m.txt» + el libro → «/tmp/humanink/m-1a2b3c4d.txt»: un fichero por libro."""
    huella = hashlib.sha1(os.path.abspath(os.path.expanduser(ruta)).encode("utf-8")).hexdigest()[:8]
    base, ext = os.path.splitext(destino)
    return f"{base}-{huella}{ext or '.txt'}"


def aviso_grande(cuantas):
    """Lo que hay que decirle al autor antes de leer entero un libro muy largo. "" si no lo es."""
    if cuantas <= LIBRO_GRANDE:
        return ""
    miles = lambda n: f"{n:,}".replace(",", ".")
    redondas = miles(round(cuantas, -3))
    return (f"⚠️ LIBRO GRANDE: son {miles(cuantas)} palabras, unos {miles(round(int(cuantas * 1.4), -3))} tokens.\n"
            "Díselo al autor ANTES de empezar a leer, con estas palabras o parecidas: «Tu libro es muy largo "
            f"(unas {redondas} palabras). Leerlo entero gasta mucho de tu cuota y puede que no quepa en una "
            "sola conversación».\n"
            "Después sigue y léelo entero: no lo cambies por una muestra. Si no puedes terminar de leerlo, di "
            "hasta dónde has llegado y no presentes el informe como si fuera del libro entero.")


def tramos(destino, cuerpo, tokens_por_tramo=15000, max_lineas=1800):
    """Las lecturas con Read que cubren el fichero entero, de unos 15.000 tokens cada una.

    Se cortan por tokens acumulados, línea a línea, y no en trozos de igual número de líneas: un
    capítulo de diálogo tiene muchas líneas cortas y uno de descripción pocas y largas, y a partes
    iguales un tramo podía pasar del doble de lo que cabe en una lectura (equipo rojo, 28-nov-2026).
    """
    lineas = cuerpo.split("\n")
    cortes, ini, acum = [], 0, 0.0
    for i, l in enumerate(lineas):
        t = palabras(l) * 1.4 + 1   # el español gasta algo más de 1,3 tokens por palabra
        if i > ini and (acum + t > tokens_por_tramo or i - ini >= max_lineas):
            cortes.append((ini, i - ini))
            ini, acum = i, 0.0
        acum += t
    cortes.append((ini, len(lineas) - ini))
    tokens = round(palabras(cuerpo) * 1.4)
    orden = [f"  Read {destino}  offset={1 + a}  limit={n}" for a, n in cortes]
    return (f"Guardado en {destino} ({len(lineas)} líneas, unos {tokens} tokens).\n"
            f"Léelo ENTERO con la herramienta Read en estos {len(cortes)} tramo(s), en orden, antes de escribir una línea:\n"
            + "\n".join(orden))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
