#!/usr/bin/env python3
"""¿Van a salir los gráficos del informe en el Word? ¿Están las arañas del estilo? (28-nov-2026)

El informe profesional y el de estilo llevan SIEMPRE sus arañas: tu voz frente a la de cada
referente. Hasta hoy solo se contaba cuántas veces ponía «radar» en el .md, y eso no vale: con una
coma de más, el bloque sin cerrar o la etiqueta mal escrita, la cuenta salía bien y el Word salía
sin gráfico, sin avisar.

    hi-aranas.py <informe.md>                          los gráficos que haya, ¿se pueden dibujar?
    hi-aranas.py <informe.md> --estilo                 además, las arañas del estilo son obligatorias
    hi-aranas.py <informe.md> --estilo --poner         y la que solo falta, la dibuja con la tabla
    hi-aranas.py <informe.md> [--estilo] --word <docx> además, ¿han llegado todos al Word?

De cada bloque ```grafico mira que esté cerrado, que su JSON se lea, que haya un número por
categoría y serie, que ninguno se salga de la escala y que no quede un hueco de la plantilla.
También encuentra los datos de un gráfico que han quedado fuera de su bloque. Lo que se va a dibujar
se lo pregunta al propio motor de Word, que es quien manda.

Con --estilo pide una araña por referente, con los diez ejes y con los mismos números que la tabla
que compara tu manuscrito con los referentes. Si esa tabla no está, lo dice y pide al menos una.

Con --poner, las arañas que faltan las escribe el propio script en el .md, con los números de esa
tabla: no hace falta que nadie las copie a mano. Solo si lo demás está bien. Con un gráfico roto, o
con una araña que no cuadra con la tabla, no añade nada: la que falta puede ser esa, y saldría dos veces.

Sale con 0 si todo está bien; con 1 si hay algo que arreglar, con su línea y su motivo; y con 2 si no
puede leer el informe. Se arregla el bloque con los números de la tabla del informe: nunca se quita un
gráfico para pasar la comprobación, ni se cambia una nota que ya está.
"""
import importlib.util
import json
import math
import os
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile

for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")

AQUI = os.path.dirname(os.path.abspath(__file__))
EJES = 10
# Como se llaman en la araña: caben alrededor. En la tabla van más largos («Economía de adjetivo y adverbio»).
CORTOS = ("Concisión", "Alternancia", "Economía", "Incisos", "Subtexto", "Contención", "Imaginería", "Voz clínica",
          "Atmósfera", "Originalidad")
# Una raíz por eje, en el mismo orden. Valen también para el informe en otra lengua (Concision, Économie, Subtext…).
RAICES = ("concis", "altern", "onom", "inci|parent|puntuacion e|punctua|ponctua", "subt|sottot|sous-t", "conten|contai|restrain|retenu",
          "imag|imat", "lini", "atmos", "orig")
FILA = re.compile(r"^\s*\|(.+)\|\s*$")                 # las mismas dos reglas con que el motor lee las tablas
SEPARADOR = re.compile(r"^\s*\|[\s:|-]+\|\s*$")
DE_GRAFICO = re.compile(r'"(?:categorias|series)"\s*:|"tipo"\s*:\s*"(?:radar|barras)"')
HUECO = re.compile(r"<[^<>\d][^<>]*>|\[(?!…|\.\.\.)[^\[\]]{2,}\]")
# «Puntuación expresiva» es un eje; «Puntuación» a secas, o «Puntuación media», la fila del total.
RESUMEN = re.compile(r"^(?:(?:media|promedio|average|mean|total|global|nota|overall|score|conjunto)\b"
                     r"|puntuacion(?:$| (?:global|media|total|final|de estilo)))")
CUENTA = re.compile(r"^(?:media|promedio|average|mean|diferencia|diff|brecha|gap|distancia|δ)\b")


def _sin_numero(s):
    return re.sub(r"(?i)^\s*(?:eje\s+)?\d+\s*[.·):-]\s*", "", s)


def norm(s):
    s = "".join(c for c in unicodedata.normalize("NFD", str(s)) if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", _sin_numero(re.sub(r"[*_`]", "", s).lower())).strip()


def ejes_de_estilo(nombres):
    """Cuántos de los diez ejes del estilo hay entre estos nombres."""
    nombres = [norm(n) for n in nombres]
    return sum(any(re.search(r, n) for n in nombres) for r in RAICES)


def _md2docx():
    spec = importlib.util.spec_from_file_location("hi_md2docx_aranas", os.path.join(AQUI, "md2docx.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def recorrer(md):
    """El .md leído como lo lee el motor: primero las tablas, luego las vallas (que cierra CUALQUIER
    línea que empiece por ```). → (bloques, tablas, sueltas), con números de línea desde 1."""
    lineas = md.replace("\r\n", "\n").split("\n")
    bloques, tablas, sueltas, i = [], [], [], 0
    while i < len(lineas):
        t = lineas[i].rstrip()
        if FILA.match(t) and i + 1 < len(lineas) and SEPARADOR.match(lineas[i + 1]):
            tabla = {"linea": i + 1, "filas": [t]}
            i += 2
            while i < len(lineas) and FILA.match(lineas[i]) and not SEPARADOR.match(lineas[i]):
                tabla["filas"].append(lineas[i])
                i += 1
            tabla["fin"] = i                             # su última línea (y la de cierre, en un bloque)
            tabla["filas"] = [[c.strip() for c in FILA.match(f).group(1).split("|")] for f in tabla["filas"]]
            tablas.append(tabla)
        elif t.lstrip().startswith("```"):
            b = {"linea": i + 1, "valla": t.strip(), "texto": [], "cierre": None}
            i += 1
            while i < len(lineas) and not lineas[i].strip().startswith("```"):
                b["texto"].append(lineas[i])
                i += 1
            if i < len(lineas):
                b["cierre"] = lineas[i].strip()
                i += 1
            b["fin"] = i
            b["texto"] = "\n".join(b["texto"])
            bloques.append(b)
        else:
            if DE_GRAFICO.search(t):
                sueltas.append(i + 1)
            i += 1
    return bloques, tablas, sueltas


def _es_numero(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def revisar_spec(spec):
    """Lo que está mal en los datos de UN gráfico. → lista de frases (vacía si está bien)."""
    if not isinstance(spec, dict):
        return ["dentro tiene que ir un solo objeto JSON, entre { y }"]
    mal = []
    if spec.get("tipo") not in ("radar", "barras"):
        mal.append(f"«tipo» tiene que ser \"radar\" o \"barras\", y pone {json.dumps(spec.get('tipo'), ensure_ascii=False)}")
    cats, series = spec.get("categorias"), spec.get("series")
    if not isinstance(cats, list) or not cats or not all(isinstance(c, str) and c.strip() for c in cats):
        mal.append("«categorias» tiene que ser una lista de nombres, y no puede estar vacía")
        cats = None
    if not isinstance(series, list) or not series or not all(isinstance(s, dict) for s in series):
        return mal + ["«series» tiene que ser una lista con al menos una serie (nombre y valores)"]
    if len(series) > 4:
        mal.append(f"lleva {len(series)} series y caben 4: la quinta sale del mismo color que la primera")
    tope = spec.get("max", 10)
    if not _es_numero(tope) or tope <= 0:
        mal.append("«max» tiene que ser un número mayor que 0")
        tope = None
    textos = [spec.get("titulo", "")] + (cats or [])
    for n, s in enumerate(series, 1):
        nombre, valores = s.get("nombre"), s.get("valores")
        quien = f"la serie «{nombre}»" if isinstance(nombre, str) and nombre.strip() else f"la serie {n}"
        textos.append(nombre)
        if not isinstance(nombre, str) or not nombre.strip():
            mal.append(f"{quien} no tiene nombre")
        if not isinstance(valores, list):
            mal.append(f"{quien} no tiene su lista de valores")
            continue
        if cats and len(valores) != len(cats):
            mal.append(f"{quien} tiene {len(valores)} valores y hay {len(cats)} categorías")
        raros = [v for v in valores if v is not None and not _es_numero(v)]
        if raros:
            mal.append(f"{quien} lleva algo que no es un número ({json.dumps(raros[0], ensure_ascii=False)}): "
                       "los números van sin comillas y con punto")
        elif tope and any(v is not None and not 0 <= v <= tope for v in valores):
            mal.append(f"{quien} tiene un valor fuera de la escala, que va de 0 a {tope:g}")
        elif not any(v is not None for v in valores):
            mal.append(f"{quien} no tiene ningún valor")
    for t in textos:
        hueco = HUECO.search(t) if isinstance(t, str) else None
        if hueco:
            mal.append(f"queda un hueco de la plantilla sin rellenar: «{hueco.group(0)}»")
    return mal


def revisar_arana(spec):
    """Lo que además se le pide a una araña del estilo (ya bien escrita)."""
    mal = []
    if len(spec["categorias"]) != EJES:
        mal.append(f"la araña del estilo lleva los {EJES} ejes, y esta tiene {len(spec['categorias'])}")
    if len(spec["series"]) < 2:
        mal.append("la araña del estilo compara: tu manuscrito y, al menos, un referente")
    if any(v is None for s in spec["series"] for v in s["valores"]):
        mal.append("a la araña del estilo le falta algún valor: los diez ejes van con su nota")
    if spec.get("max", 10) != 10:
        mal.append(f"la escala de la araña del estilo es de 0 a 10, y «max» pone {spec['max']:g}")
    return mal


def _nota_de_celda(celda):
    m = re.match(r"^[*_\s]*(\d+(?:[.,]\d+)?)\s*(?:/\s*10)?[*_\s]*$", celda)
    v = float(m.group(1).replace(",", ".")) if m else None
    return v if v is not None and v <= 10 else None


def leer_comparacion(tabla, ejes_de_las_aranas=()):
    """Si es la tabla que compara el manuscrito con los referentes en los diez ejes (al menos dos
    columnas de notas; la del informe de estilo con una sola nota y su frase no lo es):
    → {linea, fin, ejes, rotulos, columnas: [(nombre, [diez notas])]}. Una casilla sin nota («—») es None, y
    no quita la columna: si la quitara, ese referente se quedaría sin araña y nadie lo vería. Si no, None."""
    cabecera, cuerpo = tabla["filas"][0], tabla["filas"][1:]
    filas = [f for f in cuerpo if len(f) == len(cabecera)]
    nombres = [[norm(c) for c in f] for f in filas]
    for col in range(min(2, len(cabecera))):            # el eje puede ir tras una columna con su número
        for ejes in ejes_de_las_aranas:                 # en una lengua sin estas raíces, mandan las arañas
            if set(ejes) <= {n[col] for n in nombres}:
                elegidas = [next(f for f, n in zip(filas, nombres) if n[col] == e) for e in ejes]
                break
        else:
            if ejes_de_estilo(n[col] for n in nombres) < EJES // 2:
                continue
            elegidas = filas
            if len(elegidas) > EJES:                    # solo sobran filas (la media) si hay más de diez
                elegidas = [f for f, n in zip(filas, nombres) if not RESUMEN.match(n[col])]
            if len(elegidas) > EJES:
                elegidas = [f for f in elegidas if ejes_de_estilo([f[col]])]
        if len(elegidas) != EJES:
            continue
        columnas = []
        for c in range(col + 1, len(cabecera)):
            notas = [_nota_de_celda(f[c]) for f in elegidas]
            nombre, puestas = re.sub(r"[*_]", "", cabecera[c]).strip(), sum(v is not None for v in notas)
            if puestas == EJES or (puestas >= EJES // 2 and not CUENTA.match(norm(nombre))):
                columnas.append((nombre, notas))
        if len(columnas) >= 2:
            return {"linea": tabla["linea"], "fin": tabla["fin"], "ejes": [norm(f[col]) for f in elegidas],
                    "rotulos": [re.sub(r"[*_]", "", f[col]).strip() for f in elegidas], "columnas": columnas}
    return None


def _en_orden(spec, valores, ejes):
    """Los valores de la serie puestos en el orden de los ejes de la tabla (si los nombres coinciden)."""
    cats = [norm(c) for c in spec["categorias"]]
    if sorted(cats) == sorted(ejes) and len(set(cats)) == len(cats):
        return [valores[cats.index(e)] for e in ejes]
    return list(valores)


def _iguales(a, b):
    return len(a) == len(b) and all(None not in par and abs(par[0] - par[1]) < 0.051 for par in zip(a, b))


def _lo_que_dibuja(texto, motor):
    """Los gráficos que el motor saca de este texto, y lo que falla al dibujarlos."""
    specs, mal = [], []
    try:
        motor.markdown_a_parrafos(texto, specs)
    except Exception as e:                               # noqa: BLE001 — sin el motor, el Word sale sin gráficos
        return specs, [f"el motor de Word no puede con este informe ({type(e).__name__}: {e})"]
    for n, s in enumerate(specs, 1):
        try:
            ET.fromstring(motor.grafico_xml(s).encode("utf-8"))
        except Exception as e:                           # noqa: BLE001 — sea lo que sea, ese gráfico no sale
            mal.append(f"el motor de Word no puede dibujar el gráfico {n} ({type(e).__name__}): mira si hay "
                       "un carácter raro en sus nombres")
    return specs, mal


def comprobar(md, estilo=False):
    """→ dict con problemas [(línea o None, frase)], graficos y radares (los que se van a dibujar),
    de_estilo (las arañas buenas), comparacion (la tabla, o None), reparable (si faltan arañas, ¿están
    las notas del manuscrito, que solo salen de leerlo?), y por_poner y tras: las arañas que se pueden
    dibujar con la tabla, [(nombre, notas)], y la línea tras la que van (lo usa `poner`)."""
    conversor = _md2docx()
    texto = conversor.quitar_cierre_nota(md)
    bloques, tablas, sueltas = recorrer(texto)
    problemas, buenos, aranas = [], [], []
    for b in bloques:
        etiqueta = norm(b["valla"].strip("`").strip())
        if not b["valla"].startswith("```grafico"):
            if etiqueta.startswith("grafico"):
                problemas.append((b["linea"], f"la etiqueta «{b['valla']}» está mal escrita: tiene que ser ```grafico, "
                                              "pegada, en minúsculas y sin tilde"))
            elif DE_GRAFICO.search(b["texto"]):
                problemas.append((b["linea"], f"los datos de un gráfico están en un bloque «{b['valla']}»: "
                                              "tiene que empezar por ```grafico"))
            continue
        if b["cierre"] is None or b["cierre"].strip("`"):
            problemas.append((b["linea"], "este gráfico no tiene su línea de cierre ```: se pierde, y con él el "
                                          "texto que va detrás"))
            continue
        try:
            spec = json.loads(b["texto"])
        except ValueError as e:
            donde = b["linea"] + getattr(e, "lineno", 1)
            problemas.append((donde, "el JSON del gráfico no se lee a partir de aquí: suele ser una coma de más, "
                                     "unas comillas que faltan o algo escrito fuera de las llaves"))
            continue
        mal = revisar_spec(spec)
        if not mal:
            buenos.append(spec)
            if spec["tipo"] == "radar" and ejes_de_estilo(spec["categorias"]) >= EJES // 2:
                mal = revisar_arana(spec)
                if not mal:
                    aranas.append((b["linea"], spec))
        problemas += [(b["linea"], m) for m in mal]
    anterior = None
    for n in sueltas:                                    # un aviso por cada grupo de líneas seguidas
        if anterior is None or n > anterior + 3:
            problemas.append((n, "hay datos de un gráfico fuera de su bloque ```grafico. Mira si justo antes hay "
                                 "otro bloque sin cerrar, o una valla de cuatro (````), que no se copia"))
        anterior = n

    comparaciones = [c for c in map(leer_comparacion, tablas) if c]
    if not aranas and not comparaciones:
        # En una lengua que no comparte estas raíces, la araña se reconoce porque sus diez ejes son los de la tabla.
        posibles = [x for x in buenos if x["tipo"] == "radar" and len(x["categorias"]) == EJES]
        ejes = [[norm(c) for c in x["categorias"]] for x in posibles]
        comparaciones = [c for c in (leer_comparacion(t, ejes) for t in tablas) if c]
        aranas = [(None, x) for x, e in zip(posibles, ejes)
                  if any(sorted(e) == sorted(c["ejes"]) for c in comparaciones) and not revisar_arana(x)]
    # Con varias tablas de los diez ejes (con la versión anterior, por ejemplo), la de las arañas.
    comparacion = max(comparaciones, key=lambda c: sum(
        _iguales(_en_orden(x, serie["valores"], c["ejes"]), v)
        for _, x in aranas for serie in x["series"] for _, v in c["columnas"]), default=None)

    motor = conversor._motor_ooxml_crear()
    if motor is not None:
        dibuja, mal = _lo_que_dibuja(texto, motor)
        problemas += [(None, m) for m in mal]
        if not problemas and len(dibuja) != len(buenos):
            problemas.append((None, f"hay {len(buenos)} gráfico(s) bien escrito(s) y el motor de Word dibujaría {len(dibuja)}"))
    por_poner = []
    if estilo:
        faltan, por_poner = _faltan_aranas(aranas, comparacion)
        if problemas:                                    # que no se añada otra si la que falta es una rota
            por_poner = []
            if faltan:
                faltan[0] = (faltan[0][0], faltan[0][1] + ". Antes de añadirla, mira si es uno de los gráficos de arriba")
        problemas += faltan
    finales = {b["linea"]: b["fin"] for b in bloques}
    return {"problemas": problemas, "graficos": len(buenos), "por_poner": por_poner,
            "tras": max((finales[n] for n, _ in aranas if n), default=comparacion["fin"] if comparacion else None),
            "radares": sum(s["tipo"] == "radar" for s in buenos), "de_estilo": aranas,
            "comparacion": comparacion, "motor": motor is not None,
            "reparable": None not in comparacion["columnas"][0][1] if comparacion else bool(aranas)}


def _faltan_aranas(aranas, comparacion):
    """→ (problemas, las que se pueden dibujar ya con la tabla: [(referente, sus diez notas)])."""
    if not comparacion:
        return [] if aranas else [(None, "faltan las arañas del estilo, y tampoco está la tabla que compara tu "
                                         "manuscrito con los referentes en los diez ejes: van las dos cosas")], []
    (mio, mias), referentes = comparacion["columnas"][0], comparacion["columnas"][1:]
    donde, huecos = comparacion["linea"], []
    for n, v in comparacion["columnas"]:
        sin_nota = ", ".join(f"«{r}»" for r, x in zip(comparacion["rotulos"], v) if x is None)
        if sin_nota:
            huecos.append((donde, f"en esta tabla, a «{n}» le falta la nota de {sin_nota}: " + (
                "sale de la lectura del manuscrito" if v is mias else
                "puntúalo ahí con el mismo criterio que el resto y dibuja su araña con las diez")))
    if None in mias:
        return huecos, []
    # Una columna que es una cuenta («Media», «Diferencia») puede llevar araña, pero no se le exige.
    exigidos = [(n, v) for n, v in referentes if not CUENTA.match(norm(n))] or referentes
    exigidos = [(n, v) for n, v in exigidos if None not in v]

    def compara(spec, notas):
        primera, *otras = [_en_orden(spec, x["valores"], comparacion["ejes"]) for x in spec["series"]]
        return _iguales(primera, mias) and any(_iguales(x, notas) for x in otras)

    faltan = [(n, v) for n, v in exigidos if not any(compara(x, v) for _, x in aranas)]
    if not faltan:
        return huecos, []
    mal = huecos + [(donde, f"falta la araña de {', '.join(f'«{n}»' for n, _ in faltan)}. Va una por cada referente de esta "
                   f"tabla: la primera serie con los números de la columna «{mio}» y la segunda con los del referente")]
    # Una araña de más (con la versión anterior, por ejemplo) no molesta; si falta alguna, quizá sea esta.
    otras = [(linea, f"la araña «{x.get('titulo', '')}» no lleva los mismos números que la tabla de la línea {donde}")
             for linea, x in aranas if not any(compara(x, v) for _, v in referentes)]
    sin_rellenar = any(not t or HUECO.search(t) for t in [mio] + [n for n, _ in faltan] + comparacion["rotulos"])
    return mal + otras, [] if otras or sin_rellenar else faltan


def _en_corto(rotulos):
    """Los nombres cortos de los ejes, en el orden de la tabla. None si la tabla está en otra lengua: una araña
    no mezcla dos. (En la tabla, alguno puede ir con otro nombre: «Puntuación expresiva» son los incisos.)"""
    ejes = [norm(x) for x in rotulos]
    cortos = [next((c for c, raiz in zip(CORTOS, RAICES) if re.search(raiz, e)), "") for e in ejes]
    iguales = sum(bool(c) and norm(c) in e for c, e in zip(cortos, ejes))
    return cortos if set(cortos) == set(CORTOS) and iguales >= EJES - 2 else None


def poner(md, r):
    """El .md con las arañas de `r["por_poner"]` (lo que devuelve `comprobar(md, True)`), detrás de las que
    ya tenga o, si no tiene ninguna, de la tabla. No cambia nada más."""
    if not r["por_poner"]:
        return md
    c = r["comparacion"]
    ejes, frente_a = _en_corto(c["rotulos"]), " frente a "
    if not ejes:
        ejes, frente_a = [_sin_numero(x) for x in c["rotulos"]], " · "
    mio, mias = c["columnas"][0]
    numeros = lambda notas: [int(v) if v == int(v) else v for v in notas]
    bloques = []
    for nombre, notas in r["por_poner"]:
        spec = {"tipo": "radar", "titulo": mio + frente_a + nombre, "max": 10, "categorias": ejes,
                "series": [{"nombre": mio, "valores": numeros(mias)}, {"nombre": nombre, "valores": numeros(notas)}]}
        bloques += ["", "```grafico", json.dumps(spec, ensure_ascii=False), "```"]
    fin = "\r\n" if "\r\n" in md else "\n"
    lineas = md.replace("\r\n", "\n").split("\n")
    if lineas[r["tras"]:r["tras"] + 1] != [""]:          # que lo de detrás no quede pegado al gráfico
        bloques.append("")
    lineas[r["tras"]:r["tras"]] = bloques
    return fin.join(lineas)


def leer(ruta):
    """El .md tal cual, con sus finales de línea. Falla (OSError, UnicodeDecodeError) si no se puede leer."""
    with open(ruta, encoding="utf-8-sig", newline="") as h:
        return h.read()


def guardar(ruta, md):
    """Escribe el .md de una vez: si se corta a medias, el de antes sigue entero."""
    with open(ruta + ".tmp", "w", encoding="utf-8", newline="") as h:
        h.write(md)
    os.replace(ruta + ".tmp", ruta)


def en_el_word(docx):
    """→ (gráficos, arañas) que lleva el Word de verdad, o None si no hay un Word que leer."""
    try:
        with zipfile.ZipFile(docx) as z:
            xml = [z.read(n) for n in z.namelist() if re.match(r"word/charts/chart\d+\.xml$", n)]
    except (OSError, zipfile.BadZipFile, KeyError):
        return None
    return len(xml), sum(b"<c:radarChart>" in x for x in xml)


def comprobar_word(docx, r):
    """¿Ha llegado al Word todo lo que tiene que llevar? `r` es lo que devuelve `comprobar`. → lista de frases."""
    hay = en_el_word(docx)
    if hay is None:
        return [f"no hay un Word que se pueda abrir en «{docx}»"]
    if hay[0] == r["graficos"] and hay[1] == r["radares"]:
        return []
    mal = [f"el Word lleva {hay[0]} gráfico(s), {hay[1]} de araña, y el informe tiene {r['graficos']}, "
           f"{r['radares']} de araña"]
    if not r["motor"]:
        mal.append("no encuentro el motor de Word (scripts/ooxml/crear.py), que es quien dibuja los gráficos")
    return mal


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    ruta, word = os.path.expanduser(argv[0]), None
    if "--word" in argv:
        i = argv.index("--word")
        if i + 1 >= len(argv):
            print("✗ Falta la ruta del Word después de --word.")
            return 2
        word = os.path.expanduser(argv[i + 1])
    try:
        md = leer(ruta)
    except (OSError, UnicodeDecodeError) as e:
        print(f"✗ No puedo leer el informe «{ruta}»: {e}")
        return 2
    estilo = "--estilo" in argv or "--poner" in argv
    r = comprobar(md, estilo)
    puestas = []
    if "--poner" in argv and r["por_poner"]:
        puestas = [n for n, _ in r["por_poner"]]
        md = poner(md, r)
        try:
            guardar(ruta, md)
        except OSError as e:
            print(f"✗ No puedo escribir en el informe «{ruta}»: {e}")
            return 2
        r = comprobar(md, estilo)
    print(f"=== GRÁFICOS DEL INFORME: {r['graficos']} bien escrito(s) · {len(r['de_estilo'])} araña(s) del estilo ===")
    if puestas:
        print(f"  ✓ He dibujado con la tabla la araña de {', '.join(f'«{n}»' for n in puestas)}.")
    for linea, frase in r["problemas"]:
        print(f"  ✗ {f'línea {linea}: ' if linea else ''}{frase}")
    if r["problemas"]:
        print("Arregla solo eso en el .md, con los números de sus tablas. No quites ningún gráfico ni cambies "
              "una nota que ya está." if r["reparable"] or not estilo else
              "Escribe la tabla con las notas de tu lectura en los diez ejes, una columna por referente. Las "
              "arañas salen de ella: no las escribas tú.")
        return 1
    if estilo and not r["comparacion"]:
        print("  ⚠️ No encuentro la tabla de los diez ejes con los referentes: no sé si hay una araña por cada uno.")
    if word:
        mal = comprobar_word(word, r)
        if os.path.exists(word) and os.path.getmtime(word) < os.path.getmtime(ruta):
            mal.append("ese Word es anterior al informe: la conversión no lo ha vuelto a hacer")
        for frase in mal:
            print(f"  ✗ {frase}")
        if mal:
            print("El Word no está bien, aunque el informe sí.")
            return 1
        print(f"  ✓ En el Word están todos: {r['graficos']} gráfico(s), {r['radares']} de araña.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
