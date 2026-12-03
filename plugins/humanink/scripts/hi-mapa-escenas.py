#!/usr/bin/env python3
"""El plan de reescritura por escenas: el mapa de escenas del manuscrito y el lote de cada pasada (28-nov-2026).

Rais: «montar un plan de reescritura, dividido por escenas, por fases, con la poda, la reescritura, todo con
el control de cambios de Word, utilizando mi motor». Este script es la parte que no se deja al modelo:

- `mapa`: trocea el manuscrito en escenas (títulos de capítulo, separadores «* * *» y títulos de escena
  «3.2 · …») y guarda dónde está cada una, con la huella de cada párrafo. Así cada escena tiene un nombre
  fijo («3.2») que el plan, las pasadas y el autor usan para lo mismo.
- `comprobar`: que el plan.json solo hable de escenas que existen y que cada pasada haga lo que puede
  hacer su tanda (en la Estructura la IA no escribe: corta, mueve, funde o deja un hueco).
- `escenas`: lo que el modelo tiene que leer para una pasada: solo las escenas que toca, con sus párrafos
  tal como están ahora, no el libro entero (el coste es contexto: un libro entero por pasada es lo caro).
- `lote`: el lote del motor (scripts/ooxml/intervene.py) para una pasada. Cortar, mover, fundir y dejar
  huecos los monta este script con el texto del autor tal cual; el modelo solo propone las podas y las
  reescrituras de dentro de cada escena, y aquí se comprueba que caen dentro de ella y que en la Estructura
  solo quitan palabras. Todo va marcado y con un revisor por escena («Pasada 3 · Escena 4.2»): en Word el
  autor acepta o rechaza escena a escena.

Las escenas se vuelven a encontrar en cada versión por la huella de sus párrafos, no por el número de
párrafo: una pasada anterior, o el propio autor, ha podido insertar o quitar párrafos por delante.

    hi-mapa-escenas.py mapa      <libro|manuscrito> [--manuscrito F]
    hi-mapa-escenas.py comprobar <libro>
    hi-mapa-escenas.py escenas   <libro> --origen F [--pasada N]
    hi-mapa-escenas.py lote      <libro> --origen F --salida L [--pasada N] [--propuesta P]
    hi-mapa-escenas.py verificar <nuevo.docx> --base <origen.docx> --pasada N
    hi-mapa-escenas.py seccion   <capitulo.docx> --pide "la primera escena" [--capitulo N]

Sin --pasada, la que toca según el plan (la misma regla que hi-plan.py).
Salidas: 0 bien · 1 hay cosas rechazadas (se dicen; el lote lleva solo las buenas) · 2 no se puede seguir ·
3 el plan no va por escenas (un plan de antes: la pasada trabaja como siempre).
"""
import contextlib
import hashlib
import importlib
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime

for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")

AQUI = os.path.dirname(os.path.abspath(__file__))
OOXML = os.path.join(AQUI, "ooxml")
VERSION_MAPA = 2   # 2: etiquetas y portada fuera de la numeración (Club 2.4.1)
TRABAJO = ".reescritura"
NOMBRE_MAPA = "mapa-escenas.json"
SEPARADOR_POR_DEFECTO = "* * *"
ESCRIBE = "[ESCRIBE AQUÍ: "

# Lo que puede hacer cada tanda. En la Estructura la IA no escribe ni una palabra.
ESTRUCTURA = ("cortar", "mover", "fundir")
POR_TANDA = {1: ("cortar", "mover", "fundir", "hueco", "podar"),
             2: ("podar", "reescribir", "hueco")}
LO_HACE_EL_SCRIPT = ("cortar", "mover", "fundir", "hueco")
SINONIMOS = {"poda": "podar", "recortar": "podar", "corte": "cortar", "borrar": "cortar", "eliminar": "cortar",
             "reubicar": "mover", "trasladar": "mover", "mover escena": "mover", "fusionar": "fundir",
             "unir": "fundir", "juntar": "fundir", "reescritura": "reescribir", "reescribe": "reescribir",
             "escribir": "reescribir", "ensanchar": "reescribir", "ampliar": "reescribir", "agujero": "hueco"}


# --- Utilidades ---------------------------------------------------------------------------------------
def _modulo(nombre, fichero):
    spec = importlib.util.spec_from_file_location(nombre, os.path.join(AQUI, fichero))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _motor():
    if OOXML not in sys.path:
        sys.path.insert(0, OOXML)
    return importlib.import_module("intervene")


def norma(s):
    """La misma normalización que el motor (`intervene._normaliza`): con la que se acuñan y se buscan huellas."""
    return re.sub(r"\s+", " ", s or "").strip()


def cuenta(s):
    """Trozos separados por espacios: solo para decidir si una línea es corta (un título, una etiqueta). Las palabras
    que ve el autor salen de `palabras`, el recuento común."""
    return len((s or "").split())


_RECUENTO = []


def palabras(s):
    """Las palabras de un texto con el recuento común de HumanInk (`hi-recuento.py`): las cifras que ve el autor."""
    if not _RECUENTO:
        _RECUENTO.append(_modulo("hi_recuento", "hi-recuento.py"))
    return _RECUENTO[0].palabras(s)


def _h(t):
    return hashlib.sha1(norma(t).encode("utf-8")).hexdigest()[:10]


def palabras_de(s):
    return re.findall(r"\w+", (s or "").lower())


def es_poda(buscar, reemplazar):
    """¿`reemplazar` es `buscar` con palabras quitadas, sin ninguna nueva? (la puntuación puede cambiar)"""
    pb, pr = palabras_de(buscar), palabras_de(reemplazar)
    if len(pr) >= len(pb):
        return False
    resto = iter(pb)
    return all(p in resto for p in pr)


def destino(ruta):
    ruta = os.path.abspath(os.path.expanduser(ruta))
    return os.path.dirname(ruta) if os.path.isfile(ruta) else ruta


def ruta_mapa(dest):
    return os.path.join(dest, TRABAJO, NOMBRE_MAPA)


def _leer_json(f):
    try:
        with open(f, encoding="utf-8") as h:
            return json.load(h)
    except (OSError, ValueError):
        return None


def _escribir_json(f, dato):
    os.makedirs(os.path.dirname(f), exist_ok=True)
    tmp = f + ".tmp"
    with open(tmp, "w", encoding="utf-8") as h:
        json.dump(dato, h, ensure_ascii=False, indent=1)
    os.replace(tmp, f)


def listado(f):
    """El listado del motor: [{i, texto, huella, nivel, tramos}] y el sha del fichero."""
    salida = io.StringIO()
    with contextlib.redirect_stdout(salida):
        _motor().listar(f, 0, None, como_json=True, con_tramos=True)
    return json.loads(salida.getvalue())


def _opcion(argv, nombre, defecto=None):
    if nombre in argv:
        i = argv.index(nombre)
        if i + 1 < len(argv):
            return argv[i + 1]
    return defecto


# --- Trocear el manuscrito ------------------------------------------------------------------------------
SEPARADOR = re.compile(r"^(?:[*•#~·◆◇⁂§✦✧]\s*){1,7}$|^(?:-{3,}|—{2,}|–{3,}|_{3,}|={3,})$")
ES_CAPITULO = re.compile(r"^(?:cap[ií]tulo|chapter)\s+(\d{1,3}|[ivxlcdm]{1,7})\b", re.I)
NUMERO_SOLO = re.compile(r"^(\d{1,3})(?:[.:\s]|$)")
# Lo que va al nivel de los capítulos sin ser «Capítulo N»: con un prólogo arriba, los capítulos no pasan a ser «partes».
PIEZA_SUELTA = re.compile(r"^(?:pr[oó]logo|ep[ií]logo|prologue|epilogue|interludio|interlude|introducci[oó]n|coda|nota\s+(?:del|de\s+la)\s+autor[a]?)\b", re.I)
# El título de escena: «3.2 · …» o el número solo; con la palabra «Escena» delante valen además la raya, el
# guion, los dos puntos, el punto y las barras; un intervalo («Escena 2.1 - 2.4») no lo es. El mismo patrón
# que NUMERO en hi-escena.py.
NUMERO_ESCENA = re.compile(r"^\s*(escena\s+)?(\d{1,3})\.(\d{1,2})\s*(?:·|$|(?(1)(?:[|:]|\.(?!\d)|[-—–―/](?!\s*(?:escena\s+)?\d{1,3}\.\d{1,2}\s*(?:$|[,;:)]|\.\s*$)))|(?!)))", re.I)
PORTADA_MAXIMA = 400        # palabras: más de eso antes del capítulo 1 ya es un prólogo, y se queda
ROMANOS = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}


def es_separador(t):
    t = norma(t)
    return bool(t) and len(t) <= 20 and bool(SEPARADOR.match(t))


# Una etiqueta de estructura («◆ THEME STATED ◆», «✦ MIDPOINT ✦»): unas pocas palabras entre adornos. Es
# andamio del autor, no una escena: no abre escena, va con la de debajo como su corte.
ADORNOS = "◆◇✦✧■□▪▫●○★☆►▶◄◀⁂§※❖❯❮"
ETIQUETA = re.compile(rf"^[{ADORNOS}]+\s*[^{ADORNOS}].*?[{ADORNOS}]+$")


def es_etiqueta(t):
    t = norma(t)
    return bool(t) and len(t.split()) <= 8 and bool(ETIQUETA.match(t))


def _romano(s):
    total, previo = 0, 0
    for c in reversed(s.lower()):
        v = ROMANOS.get(c, 0)
        total, previo = (total - v, previo) if v < previo else (total + v, v)
    return total or None


def numero_de_capitulo(titulo):
    if not titulo:
        return None
    m = ES_CAPITULO.match(titulo)
    if m:
        g = m.group(1)
        return int(g) if g.isdigit() else _romano(g)
    m = NUMERO_SOLO.match(titulo)
    if m and not NUMERO_ESCENA.match(titulo):
        return int(m.group(1))
    return None


def _slug(titulo):
    t = unicodedata.normalize("NFKD", titulo or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    m = re.search(r"[a-z]+", t)
    return m.group(0)[:12] if m else ""


def nivel_de_capitulo(ps):
    """El nivel de esquema de los capítulos. Con tres partes o menos («Parte I») y más títulos por debajo,
    los capítulos son el nivel de debajo."""
    niveles = Counter(p["nivel"] for p in ps if p.get("nivel") is not None)
    if not niveles:
        return None
    arriba = min(niveles)
    if niveles[arriba] <= 3 and niveles.get(arriba + 1, 0) > niveles[arriba]:
        # …salvo que los de arriba ya sean capítulos («Capítulo 1») y los de debajo, títulos de escena («1.2 · …»).
        de_arriba = [norma(p["texto"]) for p in ps if p.get("nivel") == arriba]
        de_abajo = [norma(p["texto"]) for p in ps if p.get("nivel") == arriba + 1]
        # Un título corto sin número entre escenas numeradas («Interludio») es una etiqueta, no un capítulo.
        if not (any(ES_CAPITULO.match(t) for t in de_arriba)
                and all(ES_CAPITULO.match(t) or PIEZA_SUELTA.match(t) for t in de_arriba)
                and all(NUMERO_ESCENA.match(t) or es_etiqueta(t)
                        or (cuenta(t) <= 6 and any(NUMERO_ESCENA.match(x) for x in de_abajo)) for t in de_abajo)):
            return arriba + 1
    return arriba


def _ancla(p):
    """La huella del motor; si el párrafo se repite en el libro no tiene, y va su texto (con el índice basta
    al motor, y si el índice no cuadra la busca y, al ser ambigua, falla en vez de tocar otro párrafo)."""
    return p.get("huella") or norma(p["texto"])[:200]


def trocear(ps):
    """→ (capítulos, escenas, avisos). Cada escena: sus párrafos de texto, su título de escena y el separador
    que la abre (que se borran o se mueven con ella)."""
    ncap = nivel_de_capitulo(ps)
    # Si el libro numera sus escenas («ESCENA 2.1 — …»), un título de escena corto SIN número es una etiqueta
    # de estructura, no una escena: la numeración del mapa tiene que seguir la del libro.
    numerado = any(ncap is not None and p.get("nivel") == ncap + 1 and NUMERO_ESCENA.match(norma(p["texto"]))
                   for p in ps)
    capitulos = []
    cap = {"titulo": None, "cab": None, "escenas": []}      # lo que va antes del primer capítulo
    capitulos.append(cap)
    actual, sep = None, None
    hay_cortes = False
    etiquetas = []
    # Una etiqueta no abre escena ni cierra la que va: espera a ver qué viene. Si detrás viene un título de
    # escena, es su corte (se mueve o se borra con ella); si viene texto, es un párrafo más de la escena en la
    # que está (equipo rojo, 2.4.1: cortaba la escena en dos y corría los números del libro).
    pendiente = None
    for p in ps:
        t = norma(p["texto"])
        if not t:
            continue
        nivel = p.get("nivel")
        corto = cuenta(t) <= 14
        if (nivel is not None and ncap is not None and nivel <= ncap) or \
                (nivel is None and corto and ES_CAPITULO.match(t)):
            cap = {"titulo": t, "cab": p, "escenas": []}
            capitulos.append(cap)
            actual, sep, pendiente = None, None, None
            continue
        if es_separador(t):
            actual, sep, pendiente = None, p, None
            hay_cortes = True
            continue
        num = NUMERO_ESCENA.match(t) if corto else None
        if not num and (es_etiqueta(t) or (numerado and nivel is not None and nivel == ncap + 1 and cuenta(t) <= 6)):
            etiquetas.append(t)
            if pendiente is not None and actual is not None:
                actual["parrafos"].append(pendiente)         # dos seguidas: la primera se queda donde estaba
            pendiente = p
            hay_cortes = True
            continue
        if num or (nivel is not None and ncap is not None and nivel == ncap + 1):
            actual = {"numero": f"{int(num.group(2))}.{int(num.group(3))}" if num else None,
                      "titulo": t, "cabecera": p, "separador": pendiente if pendiente is not None else sep,
                      "parrafos": []}
            cap["escenas"].append(actual)
            sep, pendiente = None, None
            hay_cortes = True
            continue
        if actual is None:
            actual = {"numero": None, "titulo": None, "cabecera": None,
                      "separador": pendiente if pendiente is not None else sep, "parrafos": []}
            cap["escenas"].append(actual)
            sep = None
        elif pendiente is not None:
            actual["parrafos"].append(pendiente)
        pendiente = None
        actual["parrafos"].append(p)

    for c in capitulos:
        c["escenas"] = [e for e in c["escenas"] if e["parrafos"]]
    capitulos = [c for c in capitulos if c["escenas"]]
    avisos = []
    # Lo anterior al primer capítulo (portada, título, autor…) no es una escena: no se numera ni se toca.
    if len(capitulos) > 1 and capitulos[0]["titulo"] is None:
        previo = capitulos[0]["escenas"]
        palabras_previo = sum(palabras(p["texto"]) for e in previo for p in e["parrafos"])
        if palabras_previo <= PORTADA_MAXIMA and not any(e["numero"] or e["cabecera"] for e in previo):
            capitulos = capitulos[1:]
            avisos.append(f"Lo anterior al primer capítulo ({palabras_previo} palabras: portada, título…) no cuenta como "
                          "escena: no se numera ni entra en el plan.")
    if etiquetas:
        avisos.append(f"{len(etiquetas)} etiquetas de estructura (como «{etiquetas[0]}») no cuentan como escena: "
                      "van con la escena de debajo.")
    if not any(c["cab"] for c in capitulos):
        avisos.append("No he encontrado títulos de capítulo (ni con estilo de título ni «Capítulo N»): "
                      "todo el libro cuenta como un capítulo.")
    if not hay_cortes:
        avisos.append("No he encontrado cortes de escena («* * *» o títulos de escena): cada capítulo cuenta como una escena.")
    _numerar(capitulos)
    escenas = [e for c in capitulos for e in c["escenas"]]
    return capitulos, escenas, avisos


def _numerar(capitulos):
    """El nombre de cada capítulo y de cada escena. El número que lleva el título si los títulos lo traen sin
    repetirse; si no, el orden. Las escenas, el número de su título («3.2 · …») o capítulo.orden."""
    nums = [numero_de_capitulo(c["titulo"]) for c in capitulos]
    leidos = [n for n in nums if n is not None]
    por_titulo = bool(leidos) and len(leidos) == len(set(leidos)) and leidos == sorted(leidos) \
        and len(leidos) * 2 >= len(capitulos)
    usados = set()

    def libre(base):
        cand, k = base, 2
        while cand in usados:
            cand, k = f"{base}{k}", k + 1
        usados.add(cand)
        return cand

    if por_titulo:
        usados.update(str(n) for n in leidos)
        for c, n in zip(capitulos, nums):
            if n is not None:
                c["id"] = str(n)
            elif c["titulo"] is None:
                c["id"] = libre("0")
            else:
                c["id"] = libre(_slug(c["titulo"]) or "c")
    else:
        orden = 0 if capitulos and capitulos[0]["titulo"] is None and len(capitulos) > 1 else 1
        for c in capitulos:
            c["id"] = libre(str(orden))
            orden += 1

    for c in capitulos:
        propios = [e["numero"] for e in c["escenas"]]
        usar = all(propios) and len(set(propios)) == len(propios)
        # Un texto suelto antes de la primera escena numerada (una entradilla del capítulo) es la «N.0»: así las
        # escenas siguen con el número que les da el libro.
        if not usar and len(propios) > 1 and propios[0] is None and all(propios[1:]) and len(set(propios[1:])) == len(propios) - 1:
            cero = f"{c['id']}.0"
            if cero not in propios:
                propios[0], usar = cero, True
        for k, e in enumerate(c["escenas"], 1):
            e["id"] = propios[k - 1] if usar else f"{c['id']}.{k}"
    todas = [e["id"] for c in capitulos for e in c["escenas"]]
    if len(set(todas)) != len(todas):                     # números de escena repetidos: el orden manda
        for c in capitulos:
            for k, e in enumerate(c["escenas"], 1):
                e["id"] = f"{c['id']}.{k}"


def _primeras(t, n):
    ps = norma(t).split()
    return " ".join(ps[:n]) + ("…" if len(ps) > n else "")


def _ultimas(t, n):
    ps = norma(t).split()
    return ("…" if len(ps) > n else "") + " ".join(ps[-n:])


def construir_mapa(f, lst):
    capitulos, escenas, avisos = trocear(lst["parrafos"])
    seps = Counter(norma(p["texto"]) for p in lst["parrafos"] if es_separador(p["texto"]))
    total = 0
    salida_esc = []
    for c in capitulos:
        for e in c["escenas"]:
            texto = "\n".join(p["texto"] for p in e["parrafos"])
            n_palabras = palabras(texto)
            total += n_palabras
            salida_esc.append({
                "id": e["id"], "capitulo": c["id"], "titulo": e["titulo"],
                "cabecera": [e["cabecera"]["i"], _ancla(e["cabecera"]), _h(e["cabecera"]["texto"])] if e["cabecera"] else None,
                "separador": [e["separador"]["i"], norma(e["separador"]["texto"])] if e["separador"] else None,
                "parrafos": [[p["i"], _ancla(p), _h(p["texto"])] for p in e["parrafos"]],
                "palabras": n_palabras,
                "inicio": _primeras(e["parrafos"][0]["texto"], 12),
                "final": _ultimas(e["parrafos"][-1]["texto"], 8),
                "formato": any(m for p in e["parrafos"] for _, m in (p.get("tramos") or [])),
            })
    return {
        "version": VERSION_MAPA,
        "manuscrito": os.path.abspath(f), "nombre": os.path.basename(f), "sha256": lst.get("sha256"),
        "fecha": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "separador": seps.most_common(1)[0][0] if seps else SEPARADOR_POR_DEFECTO,
        "palabras": total,
        "capitulos": [{"id": c["id"], "titulo": c["titulo"] or "(antes del primer capítulo)",
                       "cabecera": [c["cab"]["i"], _ancla(c["cab"]), _h(c["cab"]["texto"])] if c["cab"] else None,
                       "escenas": [e["id"] for e in c["escenas"]]} for c in capitulos],
        "escenas": salida_esc,
        "avisos": avisos,
    }


def imprimir_mapa(m, guardado):
    print(f"MAPA DE ESCENAS · {m['nombre']} · {len(m['capitulos'])} capítulos · {len(m['escenas'])} escenas · "
          f"{m['palabras']} palabras")
    print(f"Guardado: {guardado}")
    for a in m.get("avisos") or []:
        print(f"⚠ {a}")
    por_id = {e["id"]: e for e in m["escenas"]}
    print("\nescena  párrafos     palabras  empieza")
    for c in m["capitulos"]:
        print(f"— {c['titulo']}")
        for eid in c["escenas"]:
            e = por_id[eid]
            ini, fin = e["parrafos"][0][0], e["parrafos"][-1][0]
            titulo = f" [{e['titulo']}]" if e.get("titulo") else ""
            print(f"  {eid:<6} {ini:>5}–{fin:<6} {e['palabras']:>7}  «{e['inicio']}»{titulo}")
    print(f"\nESCENAS={len(m['escenas'])}")


def cmd_mapa(ruta, manuscrito=None):
    dest = destino(ruta)
    if manuscrito:
        f = os.path.abspath(os.path.expanduser(manuscrito))
    elif os.path.isfile(ruta) and ruta.lower().endswith(".docx"):
        f = os.path.abspath(ruta)
    else:
        fs, error = _modulo("hi_escena", "hi-escena.py").manuscritos(ruta)
        if error:
            print(f"✗ {error}")
            return 2
        if len(fs) != 1:
            print("✗ Tu manuscrito está en varios Word. El plan por escenas trabaja sobre un solo Word con el "
                  "libro entero: júntalos en uno y vuelve.")
            return 2
        f = fs[0]
    if not f.lower().endswith(".docx") or not os.path.isfile(f):
        print(f"✗ No encuentro el Word del manuscrito: {f}")
        return 2
    try:
        lst = listado(f)
    except Exception as e:                                   # noqa: BLE001
        print(f"✗ No he podido leer tu manuscrito ({os.path.basename(f)}): {e}")
        return 2
    m = construir_mapa(f, lst)
    if not m["escenas"]:
        print("✗ Tu manuscrito no tiene texto que se pueda repartir en escenas.")
        return 2
    destino_mapa = ruta_mapa(dest)
    viejo = _leer_json(destino_mapa)
    if viejo:
        # Un plan viejo habla de las escenas del mapa viejo: se aparta con su fecha, nunca se pisa en silencio.
        if viejo.get("sha256") != m["sha256"]:
            aparte = destino_mapa[:-5] + f"-{(viejo.get('sha256') or 'viejo')[:8]}.json"
            if not os.path.exists(aparte):
                shutil.copy2(destino_mapa, aparte)
        sello = datetime.now().strftime("%Y%m%d-%H%M%S")
        copia, k = destino_mapa[:-5] + f"-{sello}.json", 2
        while os.path.exists(copia):
            copia, k = destino_mapa[:-5] + f"-{sello}-{k}.json", k + 1
        shutil.copy2(destino_mapa, copia)
        print(f"Copia del mapa anterior: {copia}")
    _escribir_json(destino_mapa, m)
    imprimir_mapa(m, destino_mapa)
    return 0


# --- El plan ---------------------------------------------------------------------------------------------
def cargar(dest):
    """→ (plan, mapa, error, código)."""
    plan = _leer_json(os.path.join(dest, "plan.json"))
    if not isinstance(plan, dict):
        return None, None, "No hay plan.json en la carpeta del libro: haz primero el plan.", 2
    if not isinstance(plan.get("escenas"), list):
        return plan, None, "Este plan no va por escenas (es de antes): la pasada trabaja con el listado entero.", 3
    mapa = _leer_json(ruta_mapa(dest))
    if not isinstance(mapa, dict) or not mapa.get("escenas"):
        return plan, None, ("Falta el mapa de escenas (.reescritura/mapa-escenas.json): rehaz el plan para que "
                            "se haga."), 2
    return plan, mapa, None, 0


# Qué plan se comprobó con qué mapa (Club 2.4.1). La 2.4.1 numera las escenas de otra manera que la 2.4.0: con un
# plan de antes y el mapa rehecho, «2.1» es otra escena y la pasada cambiaba la de al lado. Lo mismo si el mapa se
# rehace con el libro cambiado y el plan se queda. Se guarda escondido en .reescritura/, no en el plan (el Studio
# también escribe planes).
NOMBRE_COMPROBADOS = "planes-comprobados.json"
OTRO_MAPA = ("Este plan se hizo con otro mapa de escenas: o es de la versión anterior de HumanInk, que numeraba "
             "las escenas de otra manera, o el mapa se ha rehecho después con el libro cambiado. Si sigo, la pasada "
             "podría cambiar la escena de al lado. No he tocado nada. Rehaz el plan antes de seguir.")


def huella_plan(plan):
    texto = json.dumps(plan.get("escenas") or [], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()[:16]


def _version(m):
    try:
        return int((m or {}).get("version") or 0)
    except (TypeError, ValueError):
        return 0


def apuntar_comprobado(dest, plan, mapa):
    ruta = os.path.join(dest, TRABAJO, NOMBRE_COMPROBADOS)
    hechos = _leer_json(ruta)
    hechos = hechos if isinstance(hechos, dict) else {}
    hechos[huella_plan(plan)] = {"version": _version(mapa), "sha256": mapa.get("sha256"),
                                 "fecha": datetime.now().isoformat(timespec="seconds")}
    try:
        _escribir_json(ruta, hechos)
    except OSError:
        pass


def plan_de_otro_mapa(dest, plan, mapa):
    """→ el aviso para el autor si el plan habla de otra numeración de escenas; None si cuadra."""
    v = _version(mapa)
    if v < VERSION_MAPA:
        return None                       # plan viejo con mapa viejo: los números son los mismos
    hechos = _leer_json(os.path.join(dest, TRABAJO, NOMBRE_COMPROBADOS))
    r = hechos.get(huella_plan(plan)) if isinstance(hechos, dict) else None
    if r:
        return None if (r.get("version") == v and r.get("sha256") == mapa.get("sha256")) else OTRO_MAPA
    # Un plan que nunca se comprobó: solo es peligroso si en esta carpeta hubo un mapa de la versión anterior
    # (al rehacer el mapa, el viejo se aparta con su fecha). Un plan del Studio en un libro nuevo pasa.
    base = os.path.join(dest, TRABAJO)
    try:
        apartados = [f for f in os.listdir(base) if f.startswith(NOMBRE_MAPA[:-5] + "-") and f.endswith(".json")]
    except OSError:
        apartados = []
    if any(_version(_leer_json(os.path.join(base, f))) < VERSION_MAPA for f in apartados):
        return OTRO_MAPA
    return None


def pasadas_del_plan(plan):
    """{n: (tanda, título, estado)}"""
    fuera = {}
    for a in plan.get("areas") or []:
        for x in a.get("pasadas") or []:
            try:
                n = int(x.get("n"))
            except (TypeError, ValueError):
                continue
            try:
                tanda = int(a.get("tanda"))
            except (TypeError, ValueError):
                tanda = 1 if n <= 4 else 2
            fuera[n] = (tanda if tanda in POR_TANDA else (1 if n <= 4 else 2), x.get("titulo") or "", x.get("estado"))
    return fuera


def _que(a):
    q = str((a or {}).get("que") or "").strip().lower()
    return SINONIMOS.get(q, q)


def acciones_de(plan, pasada):
    """{escena: [acción]} de una pasada, con `que` ya normalizado."""
    fuera = defaultdict(list)
    for e in plan.get("escenas") or []:
        for a in (e or {}).get("acciones") or []:
            try:
                n = int((a or {}).get("pasada"))
            except (TypeError, ValueError):
                continue
            if n == pasada:
                b = dict(a)
                b["que"] = _que(a)
                fuera[str(e.get("id"))].append(b)
    return dict(fuera)


def revisar_plan(plan, mapa):
    """→ (errores, resumen por pasada). Puro: se prueba sin disco."""
    errores = []
    ids = [e["id"] for e in mapa["escenas"]]
    orden = {eid: k for k, eid in enumerate(ids)}
    cap_de = {e["id"]: e["capitulo"] for e in mapa["escenas"]}
    pasadas = pasadas_del_plan(plan)
    vistos = set()
    por_pasada = defaultdict(list)
    for e in plan.get("escenas") or []:
        eid = str((e or {}).get("id") or "")
        if eid not in orden:
            errores.append(f"El plan habla de la escena «{eid}», que no está en el mapa.")
            continue
        if eid in vistos:
            errores.append(f"La escena {eid} sale dos veces en «escenas»: junta sus acciones en una.")
        vistos.add(eid)
        acciones = e.get("acciones") or []
        if e.get("intocable") and acciones:
            errores.append(f"La escena {eid} es intocable y el plan le pone acciones.")
        for a in acciones:
            q = _que(a)
            try:
                n = int((a or {}).get("pasada"))
            except (TypeError, ValueError):
                errores.append(f"Escena {eid}: una acción sin número de pasada.")
                continue
            if n not in pasadas:
                errores.append(f"Escena {eid}: la pasada {n} no está en el plan.")
                continue
            tanda = pasadas[n][0]
            if q not in POR_TANDA[1] + POR_TANDA[2]:
                errores.append(f"Escena {eid}, pasada {n}: no sé qué es «{a.get('que')}» (vale cortar, mover, fundir, "
                               "hueco, podar o reescribir).")
                continue
            if q not in POR_TANDA[tanda]:
                errores.append(f"Escena {eid}, pasada {n}: «{q}» no va en la tanda {tanda} "
                               + ("(en la Estructura la IA no escribe: lo que pida prosa va a la Tanda 2)."
                                  if tanda == 1 else "(las escenas se cortan, se mueven y se funden en la Estructura)."))
            if q == "mover":
                otra = str(a.get("despues_de") or a.get("antes_de") or "")
                if not otra:
                    errores.append(f"Escena {eid}, pasada {n}: mover ¿adónde? Falta «despues_de» o «antes_de».")
                elif otra not in orden:
                    errores.append(f"Escena {eid}, pasada {n}: mover junto a «{otra}», que no está en el mapa.")
                elif otra == eid:
                    errores.append(f"Escena {eid}, pasada {n}: no se puede mover junto a sí misma.")
            if q == "fundir":
                otra = str(a.get("con") or "")
                k = orden.get(eid)
                siguiente = ids[k + 1] if k is not None and k + 1 < len(ids) else None
                if otra != siguiente or cap_de.get(otra) != cap_de.get(eid):
                    errores.append(f"Escena {eid}, pasada {n}: solo se funde con la escena que la sigue en el mismo "
                                   f"capítulo ({siguiente if siguiente and cap_de.get(siguiente) == cap_de.get(eid) else 'no hay'}). "
                                   "Para juntar otras, primero se mueve una.")
            if q == "hueco" and not str(a.get("nota") or "").strip():
                errores.append(f"Escena {eid}, pasada {n}: un hueco sin «nota» (qué tiene que escribir el autor y para qué).")
            por_pasada[n].append((eid, q, a))

    for n, lista in por_pasada.items():
        estructura = defaultdict(list)
        for eid, q, a in lista:
            if q in ESTRUCTURA:
                estructura[eid].append(q)
        for eid, qs in estructura.items():
            if len(qs) > 1:
                errores.append(f"Pasada {n}: la escena {eid} se {' y se '.join(qs)} a la vez; una cosa por pasada.")
        se_va = {eid for eid, qs in estructura.items() if set(qs) & {"cortar", "mover"}}
        for eid, q, a in lista:
            if eid in se_va and q not in ("cortar", "mover"):
                errores.append(f"Pasada {n}: la escena {eid} se corta o se mueve y además se le pide «{q}».")
            otra = str(a.get("despues_de") or a.get("antes_de") or a.get("con") or "") if q in ("mover", "fundir") else ""
            if otra and otra in se_va:
                errores.append(f"Pasada {n}: la escena {eid} va junto a la {otra}, que en esa misma pasada se corta o se mueve.")
    return errores, por_pasada


def cmd_comprobar(ruta):
    dest = destino(ruta)
    plan, mapa, error, codigo = cargar(dest)
    if error:
        print(("✗ " if codigo == 2 else "") + error)
        return codigo
    errores, por_pasada = revisar_plan(plan, mapa)
    pasadas = pasadas_del_plan(plan)
    actual = _sha_de(mapa.get("manuscrito"))
    if actual and actual != mapa.get("sha256"):
        print("⚠ Tu manuscrito ha cambiado desde que se hizo el mapa: cada pasada vuelve a buscar sus escenas "
              "por el texto, y lo que ya no esté se dirá.")
    # Solo cuentan las escenas con alguna acción; las intocables salen en el plan pero no llevan trabajo.
    con_trabajo = [e for e in plan.get("escenas") or [] if (e or {}).get("acciones")]
    intocables = [e for e in plan.get("escenas") or [] if (e or {}).get("intocable") and not (e or {}).get("acciones")]
    print(f"PLAN POR ESCENAS · {len(con_trabajo)} escenas con trabajo de {len(mapa['escenas'])}"
          + (f" ({len(intocables)} intocables)" if intocables else ""))
    for n in sorted(pasadas):
        tanda, titulo, _ = pasadas[n]
        lista = por_pasada.get(n) or []
        cosas = " · ".join(f"{eid} {q}" for eid, q, _ in lista) or "ninguna escena"
        print(f"  Pasada {n} (tanda {tanda}) · {titulo}: {cosas}")
    if errores:
        print(f"\n✗ {len(errores)} cosas que arreglar en plan.json:")
        for e in errores:
            print(f"  ✗ {e}")
        return 1
    apuntar_comprobado(dest, plan, mapa)
    print("\n✓ El plan cuadra con el mapa de escenas.")
    return 0


def _sha_de(f):
    if not f or not os.path.isfile(f):
        return None
    if OOXML not in sys.path:
        sys.path.insert(0, OOXML)
    try:
        return importlib.import_module("docxtc").sha256_de(f)
    except Exception:                                        # noqa: BLE001
        return None


def pasada_que_toca(plan, pedida):
    if pedida is not None:
        return pedida, None
    hp = _modulo("hi_plan", "hi-plan.py")
    codigo, lineas = hp.mirar(plan, None)
    if codigo != 0:
        return None, next((l for l in lineas if l.startswith("PARAR")), "No queda ninguna pasada por hacer.")
    linea = next((l for l in lineas if l.startswith("PASADA QUE TOCA")), "")
    m = re.search(r"la (\d+)", linea)
    return (int(m.group(1)), None) if m else (None, "No sé qué pasada toca.")


# --- Encontrar las escenas en la versión de ahora -------------------------------------------------------
class Situacion:
    """Dónde está cada escena del mapa en una versión concreta del manuscrito."""

    def __init__(self, mapa, lst):
        self.mapa = mapa
        self.vivos = lst["parrafos"]
        self.norm = [norma(p["texto"]) for p in self.vivos]
        self.hs = [_h(p["texto"]) for p in self.vivos]
        self.por_i = {p["i"]: k for k, p in enumerate(self.vivos)}
        self.indice = defaultdict(list)
        # Por las 20 primeras letras: la huella del motor son 30 y, si la 30 es un espacio, al normalizarla
        # queda en 29 y no encontraba su párrafo (una escena de un párrafo «ya no estaba en el manuscrito»).
        for k, t in enumerate(self.norm):
            self.indice[t[:20]].append(k)
        self.escena = {e["id"]: e for e in mapa["escenas"]}
        self.capitulo_de = {e["id"]: e["capitulo"] for e in mapa["escenas"]}
        self.capitulo = {c["id"]: c for c in mapa["capitulos"]}
        self._donde = {}

    def unico(self, ancla):
        a = norma(ancla)
        if not a:
            return None
        if len(a) >= 20:
            cand = [k for k in self.indice.get(a[:20], []) if self.norm[k].startswith(a)]
        else:
            cand = [k for k in self.indice.get(a, []) if self.norm[k] == a]   # un párrafo corto entero («—Sí.»)
        return cand[0] if len(cand) == 1 else None

    def _por_vecino(self, base_i, h, encontrados):
        """Un párrafo repetido («—Sí.») no tiene huella: se sitúa por el desplazamiento de sus vecinos."""
        for vb, vk in sorted(encontrados, key=lambda x: abs(x[0] - base_i)):
            k = self.por_i.get(base_i + (self.vivos[vk]["i"] - vb))
            if k is not None and self.hs[k] == h:
                return k
        return None

    def donde(self, eid):
        """→ {ks: [k de sus párrafos ahora], cab: k|None, perdidos: n} o None si ya no está."""
        if eid in self._donde:
            return self._donde[eid]
        e = self.escena.get(eid)
        if not e:
            return None
        pares = [(bi, self.unico(a), h) for bi, a, h in e["parrafos"]]
        encontrados = [(bi, k) for bi, k, _ in pares if k is not None]
        ks = []
        for bi, k, h in pares:
            if k is None and encontrados:
                k = self._por_vecino(bi, h, encontrados)
            if k is not None:
                ks.append(k)
        if not ks:
            self._donde[eid] = None
            return None
        ks = self._grupo(sorted(set(ks)))
        cab = None
        if e.get("cabecera"):
            bi, a, h = e["cabecera"]
            cab = self.unico(a)
            if cab is None and ks[0] > 0 and self.hs[ks[0] - 1] == h:
                cab = ks[0] - 1
        r = {"ks": list(range(ks[0], ks[-1] + 1)), "cab": cab, "perdidos": len(e["parrafos"]) - len(ks)}
        self._donde[eid] = r
        return r

    @staticmethod
    def _grupo(ks):
        """Los párrafos de una escena van seguidos. Si alguno aparece lejos (un texto que se ha repetido en
        otra parte), se queda el tramo seguido más largo."""
        grupos, actual = [], [ks[0]]
        for k in ks[1:]:
            if k - actual[-1] <= 3:
                actual.append(k)
            else:
                grupos.append(actual)
                actual = [k]
        grupos.append(actual)
        return max(grupos, key=len)

    def primero(self, eid):
        d = self.donde(eid)
        return None if not d else (d["cab"] if d["cab"] is not None else d["ks"][0])

    def sep_antes(self, eid):
        k = self.primero(eid)
        return k - 1 if k is not None and k > 0 and es_separador(self.vivos[k - 1]["texto"]) else None

    def sep_despues(self, eid):
        d = self.donde(eid)
        if not d:
            return None
        k = d["ks"][-1] + 1
        return k if k < len(self.vivos) and es_separador(self.vivos[k]["texto"]) else None

    def huecos_detras(self, eid):
        """Los huecos «[ESCRIBE AQUÍ: …]» que una pasada anterior dejó justo detrás de la escena (una escena nueva
        va apartada con su separador, fuera de los párrafos del mapa). Son de esta escena: en la Tanda 2 se pueden
        rellenar. → [k…] sin el separador del final; [] si detrás no hay ningún hueco."""
        d = self.donde(eid)
        if not d:
            return []
        cola, k = [], d["ks"][-1] + 1
        while k < len(self.vivos) and (es_separador(self.texto(k)) or es_hueco(self.texto(k))):
            cola.append(k)
            k += 1
        while cola and es_separador(self.texto(cola[-1])):
            cola.pop()
        return cola if any(es_hueco(self.texto(j)) for j in cola) else []

    def ancla(self, k):
        return self.vivos[k].get("huella") or self.norm[k][:200]

    def cabecera_de_capitulo(self, cid):
        c = self.capitulo.get(cid)
        if not c or not c.get("cabecera"):
            return None
        return self.unico(c["cabecera"][1])

    def texto(self, k):
        return self.vivos[k]["texto"]


# --- El lote de una pasada -------------------------------------------------------------------------------
def etiqueta(pasada, eid):
    return f"Pasada {pasada} · Escena {eid}"


def es_hueco(t):
    return norma(t).upper().startswith("[ESCRIBE AQU")


def texto_de_hueco(nota):
    nota = str(nota or "").strip()
    if nota.upper().startswith("[ESCRIBE AQU"):
        return nota if nota.endswith("]") else nota + "]"
    return f"{ESCRIBE}{nota.rstrip('.]')}]"


def preferencias(plan):
    p = plan.get("preferencias") if isinstance(plan.get("preferencias"), dict) else None
    activas = bool(p) and p.get("declaradas", True) is not False
    return {"poda": not (activas and p.get("poda") is False),
            "texto_ia": not (activas and p.get("texto_ia") is False)}


def montar_lote(plan, mapa, sit, pasada, propuesta):
    """→ (ops, resumen, rechazos, avisos). Puro sobre lo cargado: se prueba sin disco."""
    pasadas = pasadas_del_plan(plan)
    tanda = pasadas.get(pasada, (1 if pasada <= 4 else 2,))[0]
    acciones = acciones_de(plan, pasada)
    prefs = preferencias(plan)
    sep = mapa.get("separador") or SEPARADOR_POR_DEFECTO
    ops, resumen, rechazos, avisos = [], [], [], []
    se_va = {eid for eid, lista in acciones.items() if any(a["que"] in ("cortar", "mover") for a in lista)}

    def borrar(k, eid, motivo):
        ops.append({"op": "borrar_parrafo", "parrafo": sit.vivos[k]["i"], "huella": sit.ancla(k),
                    "autor": etiqueta(pasada, eid), "motivo": motivo})

    def insertar(k, textos, eid, motivo, antes=False):
        op = {"op": "insertar_despues", "parrafo": sit.vivos[k]["i"], "huella": sit.ancla(k), "texto": textos,
              "autor": etiqueta(pasada, eid), "motivo": motivo}
        if antes:
            op["antes"] = True
        ops.append(op)

    def quitar_escena(eid, motivo):
        """Borra la escena con su título y con el separador que la aparta de la anterior (o de la siguiente,
        si abre el capítulo), para que no queden dos «* * *» seguidos."""
        d = sit.donde(eid)
        ks = ([d["cab"]] if d["cab"] is not None else []) + d["ks"]
        s = sit.sep_antes(eid)
        if s is None:
            s = sit.sep_despues(eid)
        for k in ([s] if s is not None else []) + ks:
            borrar(k, eid, motivo)
        return sum(palabras(sit.texto(k)) for k in d["ks"])

    # 1) Lo que monta el script: cortar, mover, fundir y los huecos del plan.
    cortadas = set()
    for eid in sorted(acciones, key=lambda x: [e["id"] for e in mapa["escenas"]].index(x)
                      if x in sit.escena else 0):
        if eid not in sit.escena:
            rechazos.append(f"La escena {eid} no está en el mapa.")
            continue
        d = sit.donde(eid)
        if d is None:
            rechazos.append(f"La escena {eid} ya no está en el manuscrito (¿se cortó antes?): no se toca.")
            continue
        if d["perdidos"]:
            avisos.append(f"La escena {eid} ha cambiado desde el plan: {d['perdidos']} de sus párrafos ya no están "
                          "como estaban. Se trabaja con lo que queda entre su primer y su último párrafo.")
        for a in acciones[eid]:
            q, motivo = a["que"], str(a.get("motivo") or "").strip()
            if q not in POR_TANDA.get(tanda, ()):
                rechazos.append(f"Escena {eid}: «{q}» no va en esta pasada (tanda {tanda}).")
                continue
            if q == "cortar":
                if not prefs["poda"]:
                    rechazos.append(f"Escena {eid}: el autor no quiere que se pode su texto; no se corta.")
                    continue
                n = quitar_escena(eid, f"cortar la escena: {motivo}".strip(": "))
                cortadas.add(eid)
                resumen.append((eid, "cortar", f"−{n} palabras", -n))
            elif q == "mover":
                otra = str(a.get("despues_de") or a.get("antes_de") or "")
                antes = not a.get("despues_de")
                if otra in se_va or otra not in sit.escena or sit.donde(otra) is None:
                    rechazos.append(f"Escena {eid}: no se mueve junto a la {otra} (no está o también se va en esta pasada).")
                    continue
                textos = ([sit.texto(d["cab"])] if d["cab"] is not None else []) + [sit.texto(k) for k in d["ks"]]
                if d["cab"] is None:
                    textos = (textos + [sep]) if antes else ([sep] + textos)
                destino_k = sit.primero(otra) if antes else sit.donde(otra)["ks"][-1]
                insertar(destino_k, textos, eid, f"mover la escena {'delante' if antes else 'detrás'} de la {otra}: {motivo}".strip(": "), antes)
                quitar_escena(eid, f"mover la escena {'delante' if antes else 'detrás'} de la {otra} (aquí se va)")
                resumen.append((eid, "mover", f"{'delante' if antes else 'detrás'} de la {otra}", 0))
                if sit.escena[eid].get("formato"):
                    avisos.append(f"La escena {eid} lleva cursivas o negritas: al moverla, el texto llega igual pero "
                                  "sin ellas. Repásalas en Word.")
                hermanas = [x for x in sit.capitulo[sit.capitulo_de[eid]]["escenas"] if x != eid]
                if not any(sit.donde(x) for x in hermanas):
                    avisos.append(f"Al mover la escena {eid}, su capítulo se queda sin texto: su título sigue ahí.")
            elif q == "fundir":
                otra = str(a.get("con") or "")
                do = sit.donde(otra) if otra in sit.escena else None
                if not do or otra in se_va:
                    rechazos.append(f"Escena {eid}: no se funde con la {otra} (no está o se va en esta pasada).")
                    continue
                # El corte entre las dos es todo lo que hay hasta el primer párrafo de la segunda: el «* * *»,
                # su título de escena o ambos.
                entre = list(range(d["ks"][-1] + 1, do["ks"][0]))
                if not entre or any(not (es_separador(sit.texto(k)) or k == do["cab"]) for k in entre):
                    rechazos.append(f"Escena {eid}: la {otra} no va justo detrás; no se funde.")
                    continue
                for k in entre:
                    borrar(k, eid, f"fundir con la escena {otra}: {motivo}".strip(": "))
                resumen.append((eid, "fundir", f"con la {otra}", 0))
            elif q == "hueco":
                textos = [texto_de_hueco(a.get("nota"))]
                donde = str(a.get("donde") or "despues").lower()
                antes = donde.startswith("antes")
                if a.get("escena_nueva"):
                    textos = (textos + [sep]) if antes else ([sep] + textos)
                k = sit.primero(eid) if antes else d["ks"][-1]
                insertar(k, textos, eid, f"hueco para el autor: {motivo or a.get('nota')}", antes)
                resumen.append((eid, "hueco", f"«{textos[-1] if not antes else textos[0]}»", 0))

    # Un capítulo al que se le cortan todas las escenas se va con su título.
    for c in mapa["capitulos"]:
        if c.get("cabecera") and c["escenas"] and all(x in cortadas or sit.donde(x) is None for x in c["escenas"]) \
                and any(x in cortadas for x in c["escenas"]):
            k = sit.cabecera_de_capitulo(c["id"])
            if k is not None:
                borrar(k, next(x for x in c["escenas"] if x in cortadas), "el capítulo se queda sin escenas")

    # 2) Lo que propone el modelo dentro de cada escena: podas, reescrituras y huecos en medio.
    tramos = defaultdict(list)
    por_escena = defaultdict(lambda: [0, 0])
    for n, it in enumerate(propuesta or [], 1):
        if not isinstance(it, dict):
            rechazos.append(f"Propuesta {n}: no es una intervención.")
            continue
        eid = str(it.get("escena") or "")
        quiere = [a["que"] for a in acciones.get(eid, [])]
        cual = f"Propuesta {n} (escena {eid or '¿?'}, párrafo {it.get('parrafo')})"
        if not quiere:
            rechazos.append(f"{cual}: esa escena no está en esta pasada del plan.")
            continue
        if eid in se_va:
            rechazos.append(f"{cual}: esa escena se corta o se mueve en esta pasada.")
            continue
        d = sit.donde(eid)
        if d is None:
            rechazos.append(f"{cual}: la escena ya no está en el manuscrito.")
            continue
        k = sit.por_i.get(it.get("parrafo")) if isinstance(it.get("parrafo"), int) else None
        if it.get("huella") and (k is None or not sit.norm[k].startswith(norma(it["huella"]))):
            k = next((j for j in d["ks"] if sit.norm[j].startswith(norma(it["huella"]))), None)
        if k is None or (k not in d["ks"] and k not in sit.huecos_detras(eid)):
            rechazos.append(f"{cual}: ese párrafo no es de la escena.")
            continue
        motivo = str(it.get("motivo") or "").strip()
        if "escribir" in it:
            # Párrafos nuevos detrás de uno de la escena: solo en el Contenido, si la escena se reescribe y el autor
            # quiere texto de la IA. En la Estructura, o sin permiso, lo que falte es un hueco para el autor.
            nuevos = it["escribir"] if isinstance(it["escribir"], list) else [it["escribir"]]
            nuevos = [str(x).strip() for x in nuevos if str(x).strip()]
            if not nuevos:
                rechazos.append(f"{cual}: «escribir» está vacío.")
            elif tanda == 1:
                rechazos.append(f"{cual}: en la Estructura la IA no escribe; si falta algo, deja un «hueco».")
            elif "reescribir" not in quiere:
                rechazos.append(f"{cual}: esta escena solo se poda; si falta algo, deja un «hueco».")
            elif not prefs["texto_ia"]:
                rechazos.append(f"{cual}: el autor no quiere texto de la IA; si falta algo, deja un «hueco».")
            else:
                insertar(k, nuevos, eid, f"escribir: {motivo}".strip(": "))
                por_escena[eid][0] += 1
                por_escena[eid][1] += sum(palabras(x) for x in nuevos)
            continue
        if it.get("hueco"):
            insertar(k, [texto_de_hueco(it["hueco"])], eid, f"hueco para el autor: {motivo or it['hueco']}")
            por_escena[eid][0] += 1
            continue
        if not ("podar" in quiere or "reescribir" in quiere):
            rechazos.append(f"{cual}: en esta pasada la escena no se poda ni se reescribe.")
            continue
        texto = sit.texto(k)
        if it.get("borrar") is True:
            if not prefs["poda"]:
                rechazos.append(f"{cual}: el autor no quiere que se pode su texto.")
                continue
            if tramos[k]:
                rechazos.append(f"{cual}: ese párrafo ya tiene otros cambios en la propuesta.")
                continue
            tramos[k].append((0, len(texto)))
            borrar(k, eid, f"podar: {motivo}".strip(": "))
            por_escena[eid][0] += 1
            por_escena[eid][1] -= palabras(texto)
            continue
        buscar, reemplazar = it.get("buscar"), it.get("reemplazar")
        if not isinstance(buscar, str) or not buscar.strip():
            rechazos.append(f"{cual}: falta «buscar» (o «borrar»: true, o «hueco»).")
            continue
        # Sin esta clave (o con ella mal escrita) lo buscado se borraba como si fuera una poda.
        if not isinstance(reemplazar, str):
            rechazos.append(f"{cual}: falta «reemplazar»; para quitar esas palabras hay que ponerlo vacío (\"\").")
            continue
        sitio = texto.find(buscar)
        if sitio < 0:
            rechazos.append(f"{cual}: «{_primeras(buscar, 8)}» no está tal cual en ese párrafo.")
            continue
        if texto.find(buscar, sitio + 1) >= 0:
            rechazos.append(f"{cual}: «{_primeras(buscar, 8)}» sale más de una vez en el párrafo; hace falta más texto.")
            continue
        if reemplazar == buscar:
            continue
        if any(not (sitio + len(buscar) <= a or b <= sitio) for a, b in tramos[k]):
            rechazos.append(f"{cual}: se pisa con otro cambio del mismo párrafo.")
            continue
        poda = es_poda(buscar, reemplazar)
        solo_poda = tanda == 1 or "reescribir" not in quiere or not prefs["texto_ia"]
        if solo_poda and not poda:
            por_que = ("en la Estructura la IA no escribe" if tanda == 1 else
                       "el autor no quiere texto de la IA" if not prefs["texto_ia"] else "esta escena solo se poda")
            rechazos.append(f"{cual}: {por_que}, y «reemplazar» trae palabras que no estaban. Solo se puede quitar.")
            continue
        if poda and not prefs["poda"]:
            rechazos.append(f"{cual}: el autor no quiere que se pode su texto.")
            continue
        tramos[k].append((sitio, sitio + len(buscar)))
        ops.append({"op": "reemplazar", "parrafo": sit.vivos[k]["i"], "huella": sit.ancla(k), "buscar": buscar,
                    "reemplazar": reemplazar, "autor": etiqueta(pasada, eid),
                    "motivo": f"{'podar' if poda else 'reescribir'}: {motivo}".strip(": ")})
        por_escena[eid][0] += 1
        por_escena[eid][1] += palabras(reemplazar) - palabras(buscar)
    for eid, (n, delta) in por_escena.items():
        resumen.append((eid, "dentro", f"{n} cambio{'s' if n != 1 else ''} ({delta:+d} palabras)", delta))
    return ops, resumen, rechazos, avisos


def _propuesta_por_defecto(dest, pasada):
    return os.path.join(dest, TRABAJO, f"propuesta-p{pasada}.json")


def _preparar(ruta, argv):
    dest = destino(ruta)
    plan, mapa, error, codigo = cargar(dest)
    if error:
        print(("✗ " if codigo == 2 else "") + error)
        return None, codigo
    otro = plan_de_otro_mapa(dest, plan, mapa)
    if otro:
        print(f"✗ {otro}")
        return None, 2
    pedida = _opcion(argv, "--pasada")
    try:
        pedida = int(pedida) if pedida is not None else None
    except ValueError:
        print(f"✗ «--pasada {pedida}» no es un número.")
        return None, 2
    errores, _ = revisar_plan(plan, mapa)
    if errores:
        # Un plan que no cuadra con el mapa daría un lote contradictorio (cortar y reescribir la misma escena).
        print(f"✗ El plan tiene {len(errores)} cosas que no cuadran con el mapa de escenas; arréglalas antes de la pasada:")
        for e in errores:
            print(f"  ✗ {e}")
        return None, 2
    pasada, porque = pasada_que_toca(plan, pedida)
    if pasada is None:
        print(porque)
        return None, 2
    origen = _opcion(argv, "--origen")
    if not origen or not os.path.isfile(os.path.expanduser(origen)):
        print("✗ No encuentro la versión del manuscrito sobre la que va la pasada (--origen).")
        return None, 2
    origen = os.path.abspath(os.path.expanduser(origen))
    try:
        lst = listado(origen)
    except Exception as e:                                   # noqa: BLE001
        print(f"✗ No he podido leer {os.path.basename(origen)}: {e}")
        return None, 2
    return {"dest": dest, "plan": plan, "mapa": mapa, "pasada": pasada, "origen": origen,
            "sit": Situacion(mapa, lst)}, 0


def cmd_escenas(ruta, argv):
    ctx, codigo = _preparar(ruta, argv)
    if not ctx:
        return codigo
    plan, mapa, sit, pasada = ctx["plan"], ctx["mapa"], ctx["sit"], ctx["pasada"]
    pasadas = pasadas_del_plan(plan)
    tanda, titulo, _ = pasadas.get(pasada, (1 if pasada <= 4 else 2, "", None))
    acciones = acciones_de(plan, pasada)
    ids = [e["id"] for e in mapa["escenas"]]
    print(f"PASADA={pasada}")
    print(f"PASADA {pasada} · tanda {tanda} · {titulo} · {len(acciones)} escenas")
    if not acciones:
        print("Esta pasada no toca ninguna escena en el plan.")
        print("NECESITA_PROPUESTA=0")
        return 0
    del_modelo = []
    for eid in sorted(acciones, key=lambda x: ids.index(x) if x in ids else len(ids)):
        cosas = "; ".join(f"{a['que']}"
                          + (f" {'detrás de' if a.get('despues_de') else 'delante de'} la {a.get('despues_de') or a.get('antes_de')}"
                             if a["que"] == "mover" else f" con la {a.get('con')}" if a["que"] == "fundir" else "")
                          + (f" — {a.get('motivo')}" if a.get("motivo") else "") for a in acciones[eid])
        d = sit.donde(eid) if eid in sit.escena else None
        if d is None:
            print(f"\n=== ESCENA {eid} · {cosas}\n(ya no está en el manuscrito: no se toca)")
            continue
        if not any(a["que"] in ("podar", "reescribir") for a in acciones[eid]):
            print(f"\n=== ESCENA {eid} · {cosas}\n(lo hace el script con el texto del autor tal cual: no escribas nada para esta)")
            continue
        del_modelo.append(eid)
        print(f"\n=== ESCENA {eid} · {cosas}")
        if d["cab"] is not None:
            print(f"  (título: {sit.texto(d['cab'])})")
        for k in d["ks"]:
            print(f"{sit.vivos[k]['i']:>6}  {sit.texto(k)}")
        cola = sit.huecos_detras(eid)
        if cola:
            print("  (detrás de la escena, lo que quedó por escribir:)")
            for k in cola:
                print(f"{sit.vivos[k]['i']:>6}  {sit.texto(k)}")
    propuesta = _propuesta_por_defecto(ctx["dest"], pasada)
    print(f"\nNECESITA_PROPUESTA={1 if del_modelo else 0}")
    if del_modelo:
        solo = tanda == 1 or not preferencias(plan)["texto_ia"]
        print(f"PROPUESTA={propuesta}")
        print("Escribe ahí, con Write, una lista JSON con los cambios de dentro de esas escenas "
              f"({', '.join(del_modelo)}). Cada uno, uno de estos:")
        print('  {"escena": "3.2", "parrafo": 412, "buscar": "texto exacto del párrafo", "reemplazar": "…", "motivo": "…"}')
        print('  {"escena": "3.2", "parrafo": 415, "borrar": true, "motivo": "…"}')
        print('  {"escena": "3.2", "parrafo": 418, "hueco": "qué tiene que escribir el autor y para qué", "motivo": "…"}')
        if not solo:
            print('  {"escena": "3.2", "parrafo": 420, "escribir": ["párrafo nuevo", "otro párrafo"], "motivo": "…"}')
        print("«parrafo» es el número de la izquierda. «buscar», copiado tal cual y que salga una sola vez en el párrafo.")
        if not solo:
            print("«escribir» pone párrafos nuevos detrás de ese, solo en las escenas que se reescriben. Un hueco "
                  "«[ESCRIBE AQUÍ: …]» se rellena con «buscar» (el hueco entero) y «reemplazar» (el texto).")
        if solo:
            print("En esta pasada solo se quita: «reemplazar» puede dejar menos palabras, nunca otras nuevas "
                  "(para quitar todo el fragmento, «reemplazar»: \"\").")
    return 0


def cmd_lote(ruta, argv):
    ctx, codigo = _preparar(ruta, argv)
    if not ctx:
        return codigo
    salida = _opcion(argv, "--salida")
    if not salida:
        print("✗ Falta --salida (dónde dejar el lote).")
        return 2
    pasada = ctx["pasada"]
    f_prop = _opcion(argv, "--propuesta") or _propuesta_por_defecto(ctx["dest"], pasada)
    propuesta = []
    if os.path.isfile(f_prop):
        propuesta = _leer_json(f_prop)
        if not isinstance(propuesta, list):
            print(f"✗ La propuesta ({f_prop}) no es una lista JSON válida: corrígela y vuelve a lanzar este bloque.")
            return 2
    ops, resumen, rechazos, avisos = montar_lote(ctx["plan"], ctx["mapa"], ctx["sit"], pasada, propuesta)
    print(f"PASADA={pasada}")
    if not ops:
        print(f"Pasada {pasada}: no hay ningún cambio que hacer.")
        for r in rechazos:
            print(f"  ✗ {r}")
        print("OPERACIONES=0")
        return 2
    _escribir_json(os.path.abspath(os.path.expanduser(salida)), ops)
    escenas = sorted({eid for eid, *_ in resumen})
    delta = sum(x[3] for x in resumen)
    print(f"LOTE · pasada {pasada} · {len(ops)} cambios marcados en {len(escenas)} escenas · {delta:+d} palabras")
    for eid, q, detalle, _ in resumen:
        print(f"  Escena {eid} · {q} · {detalle}")
    for a in avisos:
        print(f"  ⚠ {a}")
    if rechazos:
        print(f"\nRECHAZADO ({len(rechazos)}): no entra en el lote.")
        for r in rechazos:
            print(f"  ✗ {r}")
    print(f"\nOPERACIONES={len(ops)}")
    print(f"DELTA={delta}")
    print(f"Lote: {salida}")
    return 1 if rechazos else 0


# --- Verificar una pasada encadenada --------------------------------------------------------------------
def rechazar_de(raiz, prefijo):
    """El árbol con SOLO los cambios cuyo revisor empieza por `prefijo` rechazados; los demás, como estaban.

    Es lo que hace Word al rechazar los cambios de un revisor. Las mismas reglas que `docxtc` usa al rechazar
    todo: lo insertado se va, lo borrado vuelve, y un párrafo cuya marca de fin se insertó se funde con el
    siguiente."""
    D = _docxtc()
    w = D.w

    def suyo(e):
        return (e.get(w("author")) or "").startswith(prefijo)

    def en_marca(e):
        padre = e.getparent()
        return padre is not None and padre.tag == w("rPr") and padre.getparent() is not None \
            and padre.getparent().tag == w("pPr")

    marcas_insertadas = []
    for e in list(raiz.iter(w("ins"), w("del"))):
        if not suyo(e) or e.getparent() is None:
            continue
        if en_marca(e):
            if e.tag == w("ins"):
                marcas_insertadas.append(e.getparent().getparent().getparent())
            e.getparent().remove(e)
        elif e.tag == w("ins"):
            e.getparent().remove(e)
        else:
            for t in e.iter(w("delText")):
                t.tag = w("t")
            for t in e.iter(w("delInstrText")):
                t.tag = w("instrText")
            padre, sitio = e.getparent(), e.getparent().index(e)
            for k, hijo in enumerate(list(e)):
                padre.insert(sitio + k, hijo)
            padre.remove(e)
    for p in marcas_insertadas:
        siguiente = p.getnext()
        while siguiente is not None and siguiente.tag != w("p"):
            siguiente = siguiente.getnext()
        if p.getparent() is None or siguiente is None:
            continue
        resto = [h for h in p if h.tag != w("pPr")]
        sitio = 1 if siguiente.find(w("pPr")) is not None else 0
        for k, h in enumerate(resto):
            siguiente.insert(sitio + k, h)
        p.getparent().remove(p)
    return raiz


def _docxtc():
    if OOXML not in sys.path:
        sys.path.insert(0, OOXML)
    return importlib.import_module("docxtc")


def cmd_verificar(nuevo, argv):
    """Integridad y preservación (las del motor) y la reversibilidad de ESTA pasada: rechazar sus cambios
    devuelve la versión de la que salió, con los cambios de las pasadas anteriores tal como estaban.
    `verify_docx --base` pide rechazar TODO, y eso solo vale si la versión de partida estaba limpia: en la
    Estructura las pasadas se encadenan y el autor las revisa juntas, escena a escena, al final de la tanda."""
    import difflib
    base, pasada = _opcion(argv, "--base"), _opcion(argv, "--pasada")
    if not base or not pasada or not os.path.isfile(nuevo) or not os.path.isfile(base):
        print("✗ Uso: hi-mapa-escenas.py verificar <nuevo.docx> --base <origen.docx> --pasada N")
        return 2
    D = _docxtc()
    V = importlib.import_module("verify_docx")
    r = V.Resultado()
    r.nuevo_path, r.base_path = nuevo, base
    raiz_nuevo = V.integridad(nuevo, r)
    if raiz_nuevo is not None:
        raiz_base = D.leer_xml(base)
        V.preservacion(raiz_nuevo, raiz_base, r)
        prefijo = f"Pasada {pasada} · "
        antes = set(D.autores(raiz_base))
        ahora = D.autores(raiz_nuevo)
        sin_nombre = sorted(a for a in ahora if a not in antes and not a.startswith(prefijo))
        r.add("cada cambio nuevo lleva el nombre de su escena", not sin_nombre, ", ".join(sin_nombre))
        r.add(f"hay cambios de la pasada {pasada}", any(a.startswith(prefijo) for a in ahora), grave=False)
        esperado = D.normalizar(D.texto(raiz_base, D.ACEPTAR)).split()
        obtenido = D.normalizar(D.texto(rechazar_de(D.leer_xml(nuevo), prefijo), D.ACEPTAR)).split()
        diferencias = []
        if esperado != obtenido:
            sm = difflib.SequenceMatcher(None, esperado, obtenido, autojunk=False)
            diferencias = [(i1, " ".join(esperado[i1:i2])[:120], " ".join(obtenido[j1:j2])[:120])
                           for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal"]
        r.add(f"rechazar la pasada {pasada} devuelve la versión de antes", not diferencias,
              f"{len(diferencias)} sitios no cuadran" if diferencias else "")
    print(f"\n  Verificación de {os.path.basename(nuevo)} (pasada {pasada}, desde {os.path.basename(base)})")
    for c in r.checks:
        icono = "✓" if c["ok"] else ("✗" if c["grave"] else "⚠")
        print(f"  {icono} {c['check']}" + (f" — {c['detalle']}" if c["detalle"] else ""))
    if raiz_nuevo is not None:
        for n, (i, e, o) in enumerate(diferencias[:15]):
            print(f"    palabra ~{i}: tenía «{e}» · queda «{o}»")
        de_ahora = [(a, k) for a, k in ahora.items() if a.startswith(prefijo)]
        if de_ahora:
            print(f"\n  Lo de esta pasada, por escena (en Word se acepta o se rechaza cada una entera):")
            for a, k in sorted(de_ahora):
                print(f"    {k:>5}  {a}")
    print()
    print("  ✅ VERIFICADO" if r.ok else f"  ❌ FALLA ({len(r.fallos)}): esta versión no vale")
    return 0 if r.ok else 1


# --- Una escena pedida por su sitio («la primera escena», «escena 2.1») --------------------------------
# Club 2.4.1 (revisión): el fantasma recibía «--section "la primera escena"» y el modelo tenía que copiar del índice
# las primeras palabras de esa escena; en la prueba con modelo copió el pedido tal cual. Lo resuelve este script con
# el mismo troceado que el mapa: dónde empieza la escena y dónde empieza lo que va detrás.
ORDINALES = {"primera": 1, "primer": 1, "segunda": 2, "tercera": 3, "cuarta": 4, "quinta": 5, "sexta": 6,
             "septima": 7, "setima": 7, "octava": 8, "novena": 9, "decima": 10, "ultima": -1, "penultima": -2,
             "first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8,
             "ninth": 9, "tenth": 10, "last": -1}


def _llano(t):
    t = unicodedata.normalize("NFKD", t or "")
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).lower().split())


def escena_pedida(pedido):
    """«la primera escena» → ("orden", 1); «la última» → ("orden", -1); «escena 2.1» → ("id", "2.1");
    «escena 3» → ("orden", 3). None si el pedido no nombra una escena por su sitio (entonces lo resuelve el
    modelo con el índice de párrafos, como siempre). Y el capítulo, si el pedido lo dice («… del capítulo 4»)."""
    t = _llano(pedido)
    cap = re.search(r"\b(?:capitulo|chapter)\s+(\d{1,3})\b", t)
    cap = int(cap.group(1)) if cap else None
    m = re.search(r"\b(?:escena|scene)\s+(\d{1,3})\.(\d{1,2})\b", t)
    if m:
        return ("id", f"{int(m.group(1))}.{int(m.group(2))}"), cap
    m = re.search(r"\b(\w+)\s+(?:escena|scene)\b", t)
    if m and m.group(1) in ORDINALES:
        return ("orden", ORDINALES[m.group(1)]), cap
    m = re.search(r"\b(?:escena|scene)\s+(?:n(?:umero|o|º)?\.?\s*)?(\d{1,2})\b(?!\.\d)", t)
    if m:
        return ("orden", int(m.group(1))), cap
    return None, cap


def _unico_desde(textos, k, desde=0):
    """Las primeras palabras de textos[k] que no empiezan ningún otro párrafo de textos[desde:] (md2docx busca
    el principio en todo el Word y el final detrás del principio), o None si no las hay."""
    ps = textos[k].split()
    clave = lambda x: " ".join(x.split()).casefold()
    for n in range(min(8, len(ps)), len(ps) + 1):
        trozo = " ".join(ps[:n])
        if sum(clave(t).startswith(clave(trozo)) for t in textos[desde:]) == 1:
            return trozo
    return None


def cmd_seccion(word, argv):
    """Imprime SECTION_MARKER y SECTION_END para el bloque del fantasma (salida 0), nada si el pedido no nombra
    una escena por su sitio (salida 0), o un mensaje para el autor si esa escena no está (salida 2)."""
    import shlex
    pedido = _opcion(argv, "--pide", "")
    que, cap_pedido = escena_pedida(pedido)
    if que is None:
        return 0
    if cap_pedido is None:
        n = re.search(r"\d{1,3}", _opcion(argv, "--capitulo", "") or "")
        cap_pedido = int(n.group(0)) if n else None
    try:
        lst = listado(word)
    except Exception as e:                              # noqa: BLE001
        print(f"✗ PARAR: no he podido leer {os.path.basename(word)} para buscar «{pedido}» ({e}). "
              "No se ha escrito nada.")
        return 2
    capitulos, escenas, _ = trocear(lst["parrafos"])
    if not escenas:
        print(f"✗ PARAR: {os.path.basename(word)} no tiene texto donde buscar «{pedido}». No se ha escrito nada.")
        return 2
    if que[0] == "id":
        cand = [e for e in escenas if e["id"] == que[1]]
        donde = None
    else:
        if len(capitulos) > 1:
            elegidos = [c for c in capitulos if cap_pedido is not None and
                        (c["id"] == str(cap_pedido) or numero_de_capitulo(c["titulo"]) == cap_pedido)]
            if len(elegidos) != 1:
                print(f"✗ PARAR: este Word tiene {len(capitulos)} capítulos y no sé en cuál está «{pedido}». "
                      "Pregúntale al autor de qué capítulo es (por ejemplo: «la primera escena del capítulo 3»). "
                      "No se ha escrito nada.")
                return 2
            donde = elegidos[0]
        else:
            donde = capitulos[0]
        lista = donde["escenas"]
        k = que[1]
        cand = [lista[k - 1]] if 1 <= k <= len(lista) else [lista[k]] if -len(lista) <= k < 0 else []
    if not cand:
        if que[0] == "id":
            print(f"✗ PARAR: no encuentro la escena {que[1]} en {os.path.basename(word)}. Dile al autor qué escenas "
                  f"hay ({', '.join(e['id'] for e in escenas[:12])}{'…' if len(escenas) > 12 else ''}) y que elija. "
                  "No se ha escrito nada.")
        else:
            n = len(donde["escenas"])
            print(f"✗ PARAR: «{pedido}» no está: {'el capítulo' if len(capitulos) > 1 else 'este capítulo'} "
                  f"tiene {n} escena{'s' if n != 1 else ''}. Pregúntale al autor cuál quiere. No se ha escrito nada.")
        return 2
    e = cand[0]
    todos = [p for p in lst["parrafos"] if norma(p["texto"])]
    textos = [norma(p["texto"]) for p in todos]
    ini = next(j for j, p in enumerate(todos) if p["i"] == e["parrafos"][0]["i"])
    fin = next(j for j, p in enumerate(todos) if p["i"] == e["parrafos"][-1]["i"]) + 1
    marca = _unico_desde(textos, ini)
    # El final: el primer párrafo de lo que sigue que no sea un separador (los separadores se repiten; md2docx
    # deja fuera de la sección los que caen al final de ella).
    sigue = next((j for j in range(fin, len(todos)) if not es_separador(textos[j])), None)
    hasta = "FIN" if sigue is None else _unico_desde(textos, sigue, ini + 1)
    if marca is None or hasta is None:
        print(f"✗ PARAR: he encontrado {('la escena ' + e['id'])}, pero su "
              f"{'principio' if marca is None else 'final'} está repetido en el Word y no sé marcarlo sin riesgo. "
              "Pídele al autor las primeras palabras del párrafo donde empieza. No se ha escrito nada.")
        return 2
    print(f"SECTION_MARKER={shlex.quote(marca)}")
    print(f"SECTION_END={shlex.quote(hasta)}")
    dicha = f"la escena {e['id']}, que empieza por «{_primeras(e['parrafos'][0]['texto'], 8)}»"
    print(f"SECCION_HALLADA={shlex.quote(dicha)}")
    return 0


def main(argv):
    if len(argv) < 2 or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv and argv[0] in ("-h", "--help") else 2
    orden, ruta = argv[0], os.path.expanduser(argv[1])
    if orden == "mapa":
        return cmd_mapa(ruta, _opcion(argv, "--manuscrito"))
    if orden == "comprobar":
        return cmd_comprobar(ruta)
    if orden == "escenas":
        return cmd_escenas(ruta, argv)
    if orden == "lote":
        return cmd_lote(ruta, argv)
    if orden == "verificar":
        return cmd_verificar(ruta, argv)
    if orden == "seccion":
        return cmd_seccion(ruta, argv)
    print(f"✗ No conozco la orden «{orden}» (mapa, comprobar, escenas, lote, verificar o seccion).")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
