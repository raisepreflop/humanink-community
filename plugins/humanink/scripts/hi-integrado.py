#!/usr/bin/env python3
"""El informe integrado: los cinco informes de un libro y un solo Word que los junta (28-nov-2026).

Rais: «uno nuevo que sea la suma de varios… que haga todos los informes juntos». Son cinco: lectura
profesional, lector beta, editor de mesa, editor de estilo y mercado. Va con lo aprendido en el
Diagnóstico de Writing Coach (humanink-word, octubre de 2026):

- Uno detrás de otro, nunca dos lecturas del libro entero a la vez: a la vez se agota el límite de
  uso, se corta alguno a medias y se paga dos veces.
- Un informe ya hecho para ESTA versión del libro no se repite. Vale si es posterior al último cambio
  del manuscrito y de la ficha del libro (obra.json) y su Word está hecho; con otro texto u otro
  género, se rehace.
- Si uno falla, se para y se dice cuál; al relanzar solo se pide lo que falta.
- El de lectura y el de estilo llevan SIEMPRE una araña por referente, dentro del Word. Si faltan y el
  informe trae las notas de los diez ejes, se dibujan con ellas, sin el modelo (`arreglar`); si no las
  trae, se rehace.
- El documento que los junta no llama al modelo: tabla de notas, gráfico y los informes enteros.

    hi-integrado.py aviso   <libro> [--desde N]   lo que va a costar, antes de gastar nada
    hi-integrado.py estado  <libro> [--desde N] [--shell]
                                                  qué informe está hecho para esta versión y cuál falta
    hi-integrado.py encargo <libro> <informe> --root <ROOT> --args "<argumentos>"
                                                  el encargo exacto del subagente de ese informe
    hi-integrado.py arreglar <libro> [--desde N]  los gráficos de los informes hechos, antes de cruzarlos:
                                                  dibuja las arañas que faltan y rehace su Word (1 = queda algo)
    hi-integrado.py encargo <libro> sintesis      el del subagente que cruza los informes hechos
    hi-integrado.py montar  <libro> [--sintesis f.md] [--desde N]
                                                  junta lo hecho en «informe-integrado-<libro>.md»
                                                  (sin --sintesis, toma la que dejó su subagente)
    hi-integrado.py recoger <libro> [--desde N]   aparta los .md de los informes (el Word se queda)
    hi-integrado.py rehacer <libro>               --rehacer: lo hecho hasta ahora deja de valer (se
                                                  guarda junto al libro y vale también al relanzar)

<libro> es la carpeta o el fichero del manuscrito, como en los demás informes. --desde N (segundos
desde 1970) obliga a rehacer lo anterior a ese momento; `rehacer` deja esa marca junto al libro.
"""
import glob
import importlib.util
import json
import math
import os
import re
import shlex
import subprocess
import sys
import time
from datetime import datetime

for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")

AQUI = os.path.dirname(os.path.abspath(__file__))

# clave, nombre en el documento, skill, cómo se llama su .md, opción que necesita, qué hace
INFORMES = [
    ("lectura", "Informe de lectura profesional", "reader", "informe-lectura-{slug}.md", "",
     "el informe del lector profesional, con las arañas del estilo"),
    ("beta", "Lector beta", "beta", "informe-beta-{slug}.md", "",
     "la reacción de un lector de tu público, en primera persona"),
    ("editor", "Editor de mesa", "editor", "informe-editor-{slug}.md", "",
     "estructura, ritmo, escenas y lo que sobra"),
    ("estilo", "Editor de estilo", "style", "informe-estilo-{slug}.md", "--informe",
     "tu voz en diez ejes, comparada con tus referentes"),
    ("mercado", "Análisis de mercado", "analyst", "informe-mercado-{slug}-*.md", "",
     "dónde encaja el libro, con quién compite y cómo venderlo"),
]
CLAVES = [i[0] for i in INFORMES]
# Los que no valen sin sus arañas en el Word (Rais, 28-nov-2026: «siempre tiene que llevar los gráficos
# de araña del estilo»). Lo comprueba hi-aranas.py, igual que en el bloque de Word de cada uno.
CON_ARANAS = ("lectura", "estilo")
SIN_NOTAS = ("el que hay no trae las notas de tu manuscrito en los diez ejes, y sin ellas no salen las arañas: "
             "se rehace")
# Donde se apartan los .md cuando el Word ya está: la carpeta del autor queda con sus Word y nada más
# (Rais: a los clientes, solo Word). Se siguen buscando aquí para no rehacer lo que ya está.
APARTADOS = os.path.join(".humanink", "informes-md")
BORRADORES = os.path.join(".humanink", "borradores")
# El Word que había antes de rehacerlo con sus gráficos: el autor puede haberlo anotado. No va al lado del
# libro: otros colaboradores toman de ahí el último «informe-lectura-*.docx».
ANTERIORES = os.path.join(".humanink", "word-anteriores")
# Opciones del propio integrado que no se pasan a los cinco informes.
PROPIAS = ("--rehacer", "--integrado")


def _modulo(nombre, fichero):
    spec = importlib.util.spec_from_file_location(nombre, os.path.join(AQUI, fichero))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


_MAN = _modulo("hi_manuscrito", "hi-manuscrito.py")
_MD = _ARANAS = None


def _md2docx():
    global _MD
    if _MD is None:
        _MD = _modulo("md2docx", "md2docx.py")
    return _MD


def _aranas():
    global _ARANAS
    if _ARANAS is None:
        _ARANAS = _modulo("hi_aranas", "hi-aranas.py")
    return _ARANAS


def ruta_sintesis(dest, slug):
    """Donde escribe la síntesis su subagente: dentro de .humanink, para que no quede suelta en la carpeta."""
    return os.path.join(dest, ".humanink", f"sintesis-integrado-{slug}.md")


def ruta_marca(dest, slug):
    """Desde cuándo vale lo hecho si el autor pidió rehacerlo (--rehacer). Junto al libro y no en /tmp:
    dos conversaciones con dos libros no se la pisan, y si la tanda se corta, al relanzarla sin
    --rehacer sigue rehaciendo lo que quedó (lo hecho después de la marca ya vale). No hace falta
    borrarla nunca: cuando los cinco son posteriores, no cambia nada."""
    return os.path.join(dest, ".humanink", f"integrado-desde-{slug}")


def _marca(dest, slug):
    try:
        return float(_leer(ruta_marca(dest, slug)).strip() or 0)
    except (OSError, ValueError):
        return 0


def destino(ruta):
    ruta = os.path.abspath(os.path.expanduser(ruta))
    return os.path.dirname(ruta) if os.path.isfile(ruta) else ruta


def referencia(ruta, desde=0):
    """El momento desde el que un informe vale: el último cambio del manuscrito o de la ficha del libro.
    → (segundos, ficheros del manuscrito)."""
    fs = _MAN.ficheros(ruta)
    marcas = [os.path.getmtime(f) for f in fs if os.path.exists(f)]
    obra = os.path.join(destino(ruta), "obra.json")
    if os.path.exists(obra):
        marcas.append(os.path.getmtime(obra))
    return max(marcas + [desde or 0]), fs


def _candidatos(dest, patron, otros=()):
    """Los de ese informe y ese libro, el más reciente primero: «….md» y los « (2).md», « (3).md».

    Mira en la carpeta del libro, en los apartados y en los borradores escondidos: el autor solo ve el Word, y
    el texto de trabajo se escribe en .humanink/borradores/ (Club 2.4.1, 2-dic-2026). `otros`: más nombres que
    valen, como expresiones regulares sobre el nombre del fichero sin « (N)» ni «.md»."""
    out = []
    for base in (dest, os.path.join(dest, APARTADOS), os.path.join(dest, BORRADORES)):
        base = glob.escape(base)
        out += glob.glob(os.path.join(base, patron))
        out += [f for f in glob.glob(os.path.join(base, patron[:-3] + " (*).md")) if re.search(r" \([0-9]+\)\.md$", f)]
        if otros:
            for f in glob.glob(os.path.join(base, "*.md")):
                n = re.sub(r"( \([0-9]+\))?\.md$", "", os.path.basename(f))
                if any(re.fullmatch(o, n) for o in otros):
                    out.append(f)
    return sorted(set(out), key=os.path.getmtime, reverse=True)


def _nombres_lectura(ruta, slug):
    """Cómo llama el lector profesional a su informe: «informe-lectura-<libro>-v<N>», con el libro sacado del
    nombre del manuscrito sin su versión («Mi Novela-v03.docx» → «mi-novela»), o con el nombre corto."""
    libros = {slug}
    if os.path.isfile(ruta):
        lb = _modulo("libros", os.path.join("ooxml", "libros.py"))
        libros.add(lb.carpeta_de_libro(lb.libro_de(ruta)))
    return tuple(rf"informe-lectura-{re.escape(n)}(-v[0-9]+)?" for n in libros)


def _word_de(dest, md):
    return os.path.join(dest, os.path.basename(md)[:-3] + ".docx")


def _leer(f):
    with open(f, encoding="utf-8", errors="replace") as h:
        return h.read()


def estado(ruta, desde=0):
    """Cada informe: si está hecho para esta versión, su .md, su Word, su nota y su resumen.

    `arreglar`: está hecho, pero a sus gráficos les falta algo (frases). `sin_notas`: el que hay no trae las
    notas del manuscrito en los diez ejes; sin ellas no salen las arañas, así que no está hecho."""
    dest = destino(ruta)
    slug = _MAN.slug(ruta)
    ref, fs = referencia(ruta, max(desde or 0, _marca(dest, slug)))
    filas = []
    for clave, nombre, skill, patron, extra, que in INFORMES:
        fila = {"clave": clave, "nombre": nombre, "skill": skill, "hecho": False, "md": None, "word": None,
                "viejo": None, "nota": None, "resumen": "", "graficos": 0, "aranas": 0, "que": que,
                "arreglar": [], "sin_notas": None}
        otros = _nombres_lectura(ruta, slug) if clave == "lectura" else ()
        for md in _candidatos(dest, patron.format(slug=glob.escape(slug)), otros):
            word = _word_de(dest, md)
            if os.path.getmtime(md) > ref and os.path.exists(word) and os.path.getmtime(word) > ref:
                texto = _leer(md)
                if clave in CON_ARANAS:
                    r = _aranas().comprobar(texto, True)
                    if not r["reparable"]:
                        fila["sin_notas"] = fila["sin_notas"] or md
                        continue
                    fila["arreglar"] = [p for _, p in r["problemas"]] + _aranas().comprobar_word(word, r)
                    if os.path.getmtime(word) < os.path.getmtime(md):   # corregido en el .md, sin pasar al Word
                        fila["arreglar"].append("el Word es anterior al último cambio del informe")
                datos, _ = _md2docx().leer_cierre_nota(texto)
                fila.update(hecho=True, md=md, word=word,
                            nota=(datos or {}).get("nota"), resumen=(datos or {}).get("resumen") or "",
                            graficos=texto.count("```grafico"), aranas=len(re.findall(r'"tipo":\s*"radar"', texto)))
                break
            if not fila["viejo"]:
                fila["viejo"] = md
        filas.append(fila)
    return {"ruta": ruta, "slug": slug, "carpeta": dest, "referencia": ref, "ficheros": fs, "informes": filas}


def _fecha(t):
    return datetime.fromtimestamp(t).strftime("%d-%m-%Y %H:%M")


def _nota(n):
    return "—" if n is None else f"{n:.1f}".replace(".", ",")


def palabras_del_libro(fs):
    return sum(_MAN.palabras(_MAN.texto(f)) for f in fs)


# El de mercado no lee el libro entero: lee una muestra de este tamaño. Tiene que ser la misma que pide el
# flujo del analista (`hi-manuscrito.py ... --muestra 8000` en skills/analyst/references/workflow.md).
MUESTRA_MERCADO = 8000


def calculo(palabras, cuantos, muestras=0):
    """Tiempo, tokens y lecturas, a ojo. Calibrado con el Diagnóstico de Writing Coach (12-oct-2026:
    72.043 palabras, cinco informes y el plan en una hora larga). Cada informe lee el libro entero por
    tramos de unos 15.000 tokens, y en cada paso vuelve a cargar todo lo leído: eso es casi todo el
    consumo, no lo que escribe. De los `cuantos` que faltan, `muestras` (el de mercado) leen solo una
    muestra de MUESTRA_MERCADO palabras, no el libro entero (2-dic-2026, Club 2.4.1)."""
    def por_informe(pal):
        libro = pal * 1.4
        return libro * (max(1, math.ceil(libro / 15000)) / 2 + 6) + 25000
    enteras = cuantos - muestras
    muestra = min(palabras, MUESTRA_MERCADO)
    minutos = cuantos * (8 + 8 * palabras / 72000)
    return {"tokens": por_informe(palabras) * enteras + por_informe(muestra) * muestras,
            "minutos": max(65, 5 * round(minutos / 5)) if cuantos else 0,
            "lecturas": enteras, "muestras": muestras, "palabras_leidas": palabras * enteras + muestra * muestras}


def _millones(t):
    return f"{t / 1e6:.1f}".replace(".", ",")


def _miles(n):
    return f"{n:,}".replace(",", ".")


def cmd_aviso(ruta, desde):
    e = estado(ruta, desde)
    if not e["ficheros"]:
        print(f"⚠️ NO HAY MANUSCRITO que leer en «{ruta}». Pídele al autor la ruta del libro; no empieces.")
        return 2
    pal = palabras_del_libro(e["ficheros"])
    faltan = [f for f in e["informes"] if not f["hecho"]]
    hechos = [f for f in e["informes"] if f["hecho"]]
    c = calculo(pal, len(faltan), sum(1 for f in faltan if f["clave"] == "mercado"))
    nombres = ", ".join(os.path.basename(f) for f in e["ficheros"][:3]) + (" …" if len(e["ficheros"]) > 3 else "")
    print("=== ANTES DE EMPEZAR: EL INFORME INTEGRADO ===")
    print(f"Libro: {nombres} ({_miles(pal)} palabras), tal como está guardado. El manuscrito no se toca.")
    print("Son cinco informes, uno detrás de otro, y al final un Word que los junta:")
    for i, f in enumerate(e["informes"], 1):
        marca = "ya está hecho para esta versión, no se repite" if f["hecho"] else f["que"]
        if f["hecho"] and f["arreglar"]:
            marca += " (solo se arreglan sus gráficos, sin volver a leer el libro)"
        elif f["sin_notas"] and not f["hecho"]:
            marca += f" ({SIN_NOTAS})"
        print(f"  {i}. {f['nombre']}: {marca}.")
    if not faltan:
        print("Los cinco están hechos para esta versión del libro: solo queda cruzarlos y juntarlos en un Word "
              "(unos minutos; no se vuelve a leer el libro).")
        return 0
    print(f"Tiempo: más de una hora. Para un libro de este tamaño, unos {c['minutos']} minutos; puede alargarse.")
    print("Extensión: un Word largo que junta los cinco informes enteros (no se ha medido en páginas), y además "
          "el Word de cada informe por separado.")
    n = c["lecturas"]
    if n:
        lee = f"El libro se lee entero {n} {'vez' if n == 1 else 'veces'}"
    else:
        lee = "No se lee el libro entero"
    if c["muestras"]:
        lee += (f"{',' if n else ':'} y el de mercado lee una muestra de unas {_miles(MUESTRA_MERCADO)} palabras")
    print(f"Consumo de tokens: alto. {lee} ({_miles(c['palabras_leidas'])} palabras en total) y cada paso vuelve "
          f"a cargar lo leído: unos {_millones(c['tokens'])} millones de tokens. Es una estimación gruesa.")
    if pal > _MAN.LIBRO_GRANDE:
        print("⚠️ Tu libro es muy largo: puede que no quepa entero en cada uno de los informes, y alguno puede "
              "quedarse a medias.")
    if hechos:
        print(f"Ya hechos, no se pagan otra vez: {', '.join(f['nombre'] for f in hechos)}.")
    print("Mientras trabaja, no cierres el ordenador ni esta conversación. Si se corta, vuelve a lanzarlo:")
    print("se aprovecha lo que ya esté hecho y solo se pide lo que falte.")
    if desde:
        print("Has pedido rehacerlos: si se corta, relánzalo SIN --rehacer, o empezará otra vez desde el primero.")
    return 0


def cmd_estado(ruta, desde, shell=False):
    e = estado(ruta, desde)
    faltan = [f["clave"] for f in e["informes"] if not f["hecho"]]
    if shell:
        print(f"FALTAN={shlex.quote(' '.join(faltan))}")
        print(f"SLUG={shlex.quote(e['slug'])}")
        print(f"DEST={shlex.quote(e['carpeta'])}")
        return 0
    print(f"=== INFORME INTEGRADO · «{e['slug']}» ===")
    print(f"Vale lo hecho después del {_fecha(e['referencia'])} (último cambio del libro o de su ficha).")
    for i, f in enumerate(e["informes"], 1):
        if f["hecho"]:
            extra = f" · {f['graficos']} gráfico(s)" + (f", {f['aranas']} de araña" if f["aranas"] else "")
            print(f"  ✓ {i}. {f['nombre']} — nota {_nota(f['nota'])}{extra} · {os.path.basename(f['word'])}")
            if f["arreglar"]:
                print("    ⚠️ sus gráficos no están bien: se arreglan sin volver a leer el libro.")
        else:
            antes = (f" ({SIN_NOTAS})" if f["sin_notas"] else
                     " (hay uno anterior a este cambio del libro: no vale)" if f["viejo"] else "")
            print(f"  ✗ {i}. {f['nombre']} — falta{antes}")
    print(f"FALTAN: {' '.join(faltan) if faltan else 'ninguno'}")
    return 0


def _carpeta_de(args):
    """La carpeta o el fichero que `hi-args.py` saca de estos argumentos (lo mismo que verá el informe)."""
    r = subprocess.run([sys.executable, os.path.join(AQUI, "hi-args.py"), args], capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    m = re.search(r"(?m)^FOLDER=(.*)$", r.stdout)
    try:
        valor = shlex.split(m.group(1))[0] if m else ""
    except (ValueError, IndexError):
        valor = ""
    return os.path.abspath(os.path.expanduser(valor)) if valor else ""


def args_del_informe(args, extra, ruta=None):
    """Los argumentos del autor para uno de los cinco: sin las opciones del integrado, con --conservar
    (el .md hace falta para juntarlo) y con la opción propia del informe.

    Se tocan como texto, sin partirlos en palabras: una ruta entre «» con espacios o un título con
    apóstrofo se rompen al partirlos y volverlos a juntar. Si de lo que queda no sale el mismo libro
    (lo dio el proyecto activo, o una ruta relativa), se pone delante la ruta entera entre «».
    """
    a = args or ""
    for p in PROPIAS:
        a = re.sub(r"(?<!\S)" + re.escape(p) + r"(?!\S)", " ", a)
    a = re.sub(r"\s+", " ", a).strip()
    for o in ("--conservar", extra):
        if o and not re.search(r"(?<!\S)" + re.escape(o) + r"(?!\S)", a):
            a = f"{a} {o}".strip()
    if ruta and _carpeta_de(a) != os.path.abspath(os.path.expanduser(ruta)):
        a = f"«{os.path.abspath(os.path.expanduser(ruta))}» {a}"
    return a


def _frontmatter(root, skill):
    try:
        cabeza = _leer(os.path.join(root, "skills", skill, "SKILL.md")).split("---", 2)[1]
    except (OSError, IndexError):
        return {}
    return dict(re.findall(r"(?m)^(model|effort):\s*(\S+)", cabeza))


def cmd_encargo_sintesis(ruta, desde):
    """La síntesis la escribe otro subagente, con el contexto limpio: leer los cinco informes enteros
    (un documento largo) en la conversación principal la encarecería en cada paso que queda."""
    e = estado(ruta, desde)
    hechos = [f for f in e["informes"] if f["hecho"]]
    if len(hechos) < 2:
        print("✗ Hacen falta al menos dos informes hechos para cruzarlos.")
        return 1
    salida = ruta_sintesis(e["carpeta"], e["slug"])
    if os.path.exists(salida) and os.path.getmtime(salida) > max(os.path.getmtime(f["md"]) for f in hechos):
        print(f"✓ La síntesis ya está hecha para estos informes ({salida}): no hace falta otra.")
        return 0
    lista = "\n".join(f"   - {f['nombre']} (nota {_nota(f['nota'])}): {f['md']}" for f in hechos)
    print("MODELO=opus")
    print(f"SINTESIS={shlex.quote(salida)}")
    print("=== ENCARGO ===")
    print(f"""Eres el editor jefe de HumanInk. Cinco colaboradores han leído el mismo libro, cada uno con su oficio.
Tu trabajo es cruzar sus informes, no hacer un sexto: no juzgas el libro por tu cuenta. No preguntes nada
al autor: nadie te va a contestar.

1. Lee enteros, con la herramienta Read, estos informes:
{lista}
2. Escribe con la herramienta Write, en español de España y de tú al autor, el fichero
   {salida}
   con estas cuatro secciones, cada una con su título de nivel 2 (##), y nada más:
   ## Dónde coinciden — lo que dicen dos o más informes, y quién lo dice.
   ## Dónde no coinciden — las contradicciones, y cómo leerlas (cada oficio mira una cosa).
   ## Por dónde empezar — las tres prioridades de reescritura, en orden, cada una con el informe
      que la pide y lo que se gana. Concretas: capítulos, escenas, personajes.
   ## Cómo leer este informe — qué parte leer primero según lo que el autor quiera hacer ahora.
   Entre 600 y 1.200 palabras. Frases cortas, sin jerga.
3. Las «comillas españolas» son SOLO para citas literales del libro, copiadas de los informes tal cual
   (se comprueban contra el manuscrito). Lo que dice un informe se cuenta con tus palabras o entre
   “comillas inglesas”. No pongas notas nuevas ni el bloque de nota.
4. Tu respuesta final son cuatro líneas: la ruta del fichero y, debajo, las tres prioridades de
   «Por dónde empezar», una por línea y en pocas palabras.""")
    return 0


def cmd_encargo(ruta, clave, root, args, desde=0):
    if clave == "sintesis":
        return cmd_encargo_sintesis(ruta, desde)
    if clave not in CLAVES:
        print(f"✗ No conozco el informe «{clave}». Son: {', '.join(CLAVES)} (y «sintesis»).")
        return 2
    _, nombre, skill, patron, extra, que = INFORMES[CLAVES.index(clave)]
    a = args_del_informe(args, extra, ruta)
    fm = _frontmatter(root, skill)
    ref = "references/informe.md" if extra == "--informe" else "references/workflow.md"
    linea = f"export CLAUDE_PLUGIN_ROOT={shlex.quote(root)} ARGUMENTS={shlex.quote(a)}"
    aranas = (" Las arañas\n   del estilo las dibuja ese bloque con tu tabla de los diez ejes: no las escribas tú."
              if clave in CON_ARANAS else "")
    print(f"MODELO={fm.get('model', 'opus')}")
    print("=== ENCARGO ===")
    print(f"""Eres el colaborador «{nombre}» de HumanInk y trabajas dentro del informe integrado, que hace cinco
informes de un libro uno detrás de otro. Haz el tuyo ENTERO, tú solo. No preguntes nada al autor: nadie
te va a contestar. Si te falta algo imprescindible, dilo en tu respuesta final y para.

1. Lee {root}/skills/{skill}/SKILL.md para saber quién eres y cómo trabajas. Su bloque de bash NO lo
   ejecutes: los argumentos ya están puestos abajo. Luego lee {root}/skills/{skill}/{ref} y síguelo
   entero, paso a paso, como si el autor te hubiera llamado con estos argumentos:
   {a}
2. En CADA bloque de bash que ejecutes, la primera línea es esta, tal cual:
   {linea}
3. La ficha del libro (tipo y género) ya está guardada: no la cambies ni la vuelvas a preguntar.
4. Lee el manuscrito entero, por los tramos que te diga el script, sin saltarte ninguno. Cada cita
   «…» se copia del libro tal cual.
5. Escribe el informe donde te diga el bloque de salida y pasa su bloque de Word hasta que diga
   «✓ Word listo». Si te para (una cita que no está en el libro, un gráfico mal escrito, una nota que
   falta), arregla solo eso en el .md y vuelve a pasarlo. Nunca toques el manuscrito.{aranas}
6. Tu respuesta final son solo tres líneas: la ruta del .md, la ruta del Word y la nota.""")
    return 0


def _bajar_titulos(md, quitar_titulo=True):
    """Los títulos de un informe, un nivel por debajo del título de su parte («# 2 · Lector beta»).

    Se quita su `# título` si es lo primero que tiene (lo pone el integrado) y el resto se baja lo justo
    para que el más alto quede en `##`, sin pasar de `####` (el conversor a Word no tiene más). Lo que
    va dentro de un bloque de código o de gráfico no se toca: un `#` ahí no es un título.
    """
    lineas = md.replace("\r\n", "\n").split("\n")
    dentro, primero, niveles, tits = False, None, [], []
    for i, l in enumerate(lineas):
        if l.lstrip().startswith("```"):
            dentro = not dentro
            continue
        m = None if dentro else re.match(r"^(#{1,6})\s+\S", l)
        if not m:
            continue
        if quitar_titulo and primero is None and not tits and len(m.group(1)) == 1:
            primero = i
            continue
        tits.append(i)
        niveles.append(len(m.group(1)))
    desplaza = 2 - min(niveles) if niveles else 0
    for i in tits:
        m = re.match(r"^(#{1,6})(\s+.*)$", lineas[i])
        lineas[i] = "#" * max(2, min(4, len(m.group(1)) + desplaza)) + m.group(2)
    if primero is not None:
        del lineas[primero]
    return "\n".join(lineas).strip() + "\n"


def nombre_libre(dest, base, exts=(".md", ".docx")):
    """«base», o «base (2)», «base (3)»… el primero sin NINGUNO de esos ficheros: nunca se pisa nada, y
    el .md y su Word llevan el mismo nombre. → ruta sin extensión."""
    ruta, n = os.path.join(dest, base), 2
    while any(os.path.exists(ruta + e) for e in exts):
        ruta = os.path.join(dest, f"{base} ({n})")
        n += 1
    return ruta


def montar(ruta, sintesis="", desde=0):
    """→ (markdown del integrado, estado)."""
    e = estado(ruta, desde)
    titulo = os.path.basename(e["ficheros"][0]) if len(e["ficheros"]) == 1 else e["slug"]
    titulo = re.sub(r"\.(docx|md|txt)$", "", titulo, flags=re.I)
    hechos = [f for f in e["informes"] if f["hecho"]]
    faltan = [f for f in e["informes"] if not f["hecho"]]
    pal = palabras_del_libro(e["ficheros"]) if e["ficheros"] else 0
    versiones = ", ".join(os.path.basename(f) for f in e["ficheros"][:4]) + (" …" if len(e["ficheros"]) > 4 else "")
    out = [f"# Informe integrado — {titulo}", "",
           f"Versión leída: {versiones or '—'} ({_miles(pal)} palabras) · {datetime.now().strftime('%d-%m-%Y')}", "",
           "Cinco lecturas del mismo libro, cada una con su oficio: el lector profesional, un lector de tu "
           "público, el editor de mesa, el editor de estilo y el análisis de mercado. Primero, lo que dicen "
           "juntas; después, cada informe entero.", "",
           "## Las cinco notas", "",
           "| Informe | Nota | En una frase |", "|---|---|---|"]
    for f in e["informes"]:
        if f["hecho"]:
            frase = re.sub(r"\s+", " ", f["resumen"]).replace("|", "/") or "—"
            out.append(f"| {f['nombre']} | {_nota(f['nota'])} | {frase} |")
        else:
            out.append(f"| {f['nombre']} | falta | sin hacer para esta versión |")
    con_nota = [f for f in hechos if f["nota"] is not None]
    if con_nota:
        spec = {"tipo": "barras", "titulo": "La nota de cada informe (sobre 10)",
                "categorias": [f["nombre"] for f in con_nota],
                "series": [{"nombre": "Nota", "valores": [round(f["nota"], 1) for f in con_nota]}], "max": 10}
        out += ["", "```grafico", json.dumps(spec, ensure_ascii=False), "```"]
    if faltan:
        out += ["", f"**Falta para esta versión:** {', '.join(f['nombre'] for f in faltan)}."]
    if sintesis.strip():
        out += ["", _bajar_titulos(sintesis, quitar_titulo=False).rstrip()]
    for n, f in enumerate(e["informes"], 1):
        out += ["", f"# {n} · {f['nombre']}", ""]
        if f["hecho"]:
            _, cuerpo = _md2docx().leer_cierre_nota(_leer(f["md"]))
            out.append(_bajar_titulos(cuerpo).rstrip())
        else:
            out.append("Este informe no está hecho para esta versión del libro. Lánzalo otra vez con el "
                       "informe integrado (solo se pide lo que falta) o por su cuenta.")
    return "\n".join(out).rstrip() + "\n", e


def _paginas(md):
    """Las páginas del informe, a 450 palabras por página, con el recuento común (`hi-recuento.py`)."""
    n = max(1, round(_modulo("hi_recuento", "hi-recuento.py").palabras(md) / 450))
    return "una página" if n == 1 else f"unas {n} páginas"


def cmd_montar(ruta, sintesis_f, desde):
    e0 = estado(ruta, desde)
    if not sintesis_f:
        # La de su sitio, y solo si es posterior a todos los informes: una síntesis de otra tanda
        # cruzaría informes que ya no son los que van dentro.
        sintesis_f = ruta_sintesis(e0["carpeta"], e0["slug"])
        mds = [f["md"] for f in e0["informes"] if f["hecho"]]
        if os.path.exists(sintesis_f) and mds and os.path.getmtime(sintesis_f) < max(map(os.path.getmtime, mds)):
            print("⚠️ La síntesis guardada es anterior a algún informe: el integrado sale sin ella.")
            sintesis_f = None
        elif not os.path.exists(sintesis_f):
            sintesis_f = None
    sintesis = _leer(sintesis_f) if sintesis_f and os.path.exists(sintesis_f) else ""
    if sintesis_f and not sintesis:
        print(f"⚠️ No encuentro la síntesis en «{sintesis_f}»: el integrado sale sin ella.")
    md, e = montar(ruta, sintesis, desde)
    if not any(f["hecho"] for f in e["informes"]):
        print("✗ No hay ningún informe hecho para esta versión del libro: no hay nada que juntar.")
        return 1
    # Como los demás informes: el número más alto + 1, sin rellenar huecos.
    base = _modulo("hi_libre", "hi-libre.py").libre(os.path.join(e["carpeta"], f"informe-integrado-{e['slug']}"),
                                                     (".md", ".docx"))
    # El .md es de trabajo: se monta ya escondido (donde «recoger» los aparta), y el Word va a la carpeta
    # del autor. Antes se escribía al lado del Word y se apartaba después: el autor lo veía un momento.
    escondida = os.path.join(e["carpeta"], APARTADOS)
    os.makedirs(escondida, exist_ok=True)
    salida, word = os.path.join(escondida, os.path.basename(base) + ".md"), base + ".docx"
    with open(salida, "w", encoding="utf-8") as h:
        h.write(md)
    hechos = sum(f["hecho"] for f in e["informes"])
    print(f"✓ Integrado montado: {salida}")
    print(f"  {hechos} de 5 informes · {md.count('```grafico')} gráfico(s) · {_paginas(md)}"
          + (" · con la síntesis" if sintesis.strip() else " · SIN síntesis"))
    print(f"OUT_MD={shlex.quote(salida)}")
    print(f"OUT_DOCX={shlex.quote(word)}")
    return 0


def _rehacer_word(e, f, r):
    """El Word de un informe, otra vez, con lo que ahora dice su .md. Se hace aparte y solo si lleva sus
    gráficos ocupa el sitio del de antes, que se guarda. → (lo que ha fallado, dónde queda el de antes)"""
    carpeta = os.path.join(e["carpeta"], ANTERIORES)
    os.makedirs(carpeta, exist_ok=True)
    base = os.path.basename(f["word"])[:-5]
    nuevo = nombre_libre(carpeta, base + " (nuevo)", (".docx",)) + ".docx"
    anterior = nombre_libre(carpeta, base, (".docx",)) + ".docx"
    titulo = (f"Informe de lectura — {os.path.basename(os.path.abspath(e['ruta']))}" if f["clave"] == "lectura"
              else f"Informe de estilo — {e['slug']}")
    try:
        subprocess.run([sys.executable, os.path.join(AQUI, "md2docx.py"), f["md"], nuevo, titulo], capture_output=True)
        mal = _aranas().comprobar_word(nuevo, r)
        if mal:
            return mal, None
        os.rename(f["word"], anterior)
        try:
            os.replace(nuevo, f["word"])
        except OSError:
            os.rename(anterior, f["word"])
            raise
        return [], anterior
    finally:
        if os.path.exists(nuevo):
            os.remove(nuevo)


def cmd_arreglar(ruta, desde):
    """Los gráficos de los informes ya hechos, sin el modelo: dibuja con sus notas las arañas que faltan y
    rehace el Word. Va ANTES de la síntesis: si un informe cambia después, hay que cruzarlos otra vez.
    Si no hay nada que arreglar, no dice nada."""
    e, a = estado(ruta, desde), _aranas()
    queda = False
    for f in e["informes"]:
        if not f["hecho"] or not f["arreglar"]:
            continue
        try:
            md = a.leer(f["md"])
            r = a.comprobar(md, True)
            if r["por_poner"]:
                puestas = ", ".join(f"«{n}»" for n, _ in r["por_poner"])
                a.guardar(f["md"], a.poner(md, r))
                print(f"✓ {f['nombre']}: he dibujado con su tabla la araña de {puestas}.")
                r = a.comprobar(a.leer(f["md"]), True)
            if r["problemas"]:
                queda = True
                print(f"✗ {f['nombre']}: queda por arreglar en {f['md']}")
                for linea, frase in r["problemas"]:
                    print(f"    {f'línea {linea}: ' if linea else ''}{frase}")
                continue
            mal, anterior = _rehacer_word(e, f, r)
        except (OSError, UnicodeDecodeError) as error:
            mal, anterior = [str(error)], None
            if isinstance(error, PermissionError):
                mal.append("si tienes ese Word abierto, ciérralo")
        if mal:
            queda = True
            print(f"✗ {f['nombre']}: no he podido rehacer su Word (el de antes sigue en su sitio):")
            for frase in mal:
                print(f"    {frase}")
        else:
            print(f"✓ {f['nombre']}: Word rehecho con sus {r['graficos']} gráfico(s), {r['radares']} de araña. "
                  f"El de antes queda en {anterior}")
    return 1 if queda else 0


def cmd_rehacer(ruta):
    """--rehacer: lo hecho hasta ahora deja de valer. Lo nuevo, sí."""
    dest, slug = destino(ruta), _MAN.slug(ruta)
    if not os.path.isdir(dest):
        print(f"✗ No existe la carpeta «{dest}».")
        return 2
    f = ruta_marca(dest, slug)
    os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f + ".tmp", "w", encoding="utf-8") as h:
        h.write(f"{time.time():.3f}\n")
    os.replace(f + ".tmp", f)
    print("✓ Se rehacen los cinco: lo hecho hasta ahora para este libro ya no vale.")
    return 0


def cmd_recoger(ruta, desde):
    """Aparta los .md de los informes ya convertidos a Word. El del lector profesional se queda: otros
    colaboradores lo leen (el agente, el plan)."""
    e = estado(ruta, desde)
    dest = e["carpeta"]
    apartar = [f["md"] for f in e["informes"] if f["hecho"] and f["clave"] != "lectura"
               and os.path.dirname(f["md"]) == dest]
    apartar += [m for m in glob.glob(os.path.join(glob.escape(dest), f"informe-integrado-{glob.escape(e['slug'])}*.md"))
                if os.path.exists(m[:-3] + ".docx")]
    if not apartar:
        print("Nada que apartar.")
        return 0
    carpeta = os.path.join(dest, APARTADOS)
    os.makedirs(carpeta, exist_ok=True)
    for md in apartar:
        os.replace(md, nombre_libre(carpeta, os.path.basename(md)[:-3], (".md",)) + ".md")
    print(f"✓ {len(apartar)} .md apartado(s) en {carpeta} (en tu carpeta quedan los Word).")
    return 0


def _opcion(argv, nombre, defecto=None):
    if nombre in argv:
        i = argv.index(nombre)
        if i + 1 < len(argv):
            return argv[i + 1]
    return defecto


def main(argv):
    if len(argv) < 2 or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    orden, ruta = argv[0], os.path.expanduser(argv[1])
    try:
        desde = float(_opcion(argv, "--desde", 0) or 0)
    except ValueError:
        desde = 0
    if orden == "aviso":
        return cmd_aviso(ruta, desde)
    if orden == "estado":
        return cmd_estado(ruta, desde, "--shell" in argv)
    if orden == "encargo":
        if len(argv) < 3:
            print("✗ Falta el informe: " + ", ".join(CLAVES))
            return 2
        return cmd_encargo(ruta, argv[2], _opcion(argv, "--root", AQUI.rsplit(os.sep, 1)[0]), _opcion(argv, "--args", ""), desde)
    if orden == "arreglar":
        return cmd_arreglar(ruta, desde)
    if orden == "montar":
        return cmd_montar(ruta, _opcion(argv, "--sintesis"), desde)
    if orden == "recoger":
        return cmd_recoger(ruta, desde)
    if orden == "rehacer":
        return cmd_rehacer(ruta)
    print(f"✗ No conozco «{orden}». Mira: hi-integrado.py --help")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
