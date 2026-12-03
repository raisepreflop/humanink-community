#!/usr/bin/env python3
"""El guion de escenas: de la biblia del libro al encargo que el autor sigue al escribir (28-nov-2026).

Rais: «un skill nuevo para generar el guion de escenas a partir de la Biblia». Es el «guion propuesto» de
Writing Coach (humanink-word/companion/guion-propuesto.mjs, octubre de 2026), traído al plugin:

- Todo sale de los documentos del autor: la biblia y, si las hay, su escaleta y su guía de estilo.
- Se propone el plan, no el texto: ni una frase del libro.
- Dos pasos: primero la estructura entera (capítulos y escenas) y luego las fichas, por tandas de
  capítulos. Cada tanda la escribe un subagente con el contexto limpio; lo hecho se guarda y, si algo se
  corta, al relanzar se sigue donde se quedó.
- El Word tiene la forma que lee el motor (scripts/ooxml/guion.py): «Escaleta escena a escena»,
  «Capítulo 3 · …», «Escena 3.2 · …». Así lo entienden el verificador de escenas y el manuscrito en blanco.
- Nunca se pisa nada: el guion sale con el primer número libre, y el trabajo anterior se aparta, no se borra.

    hi-guion.py aviso      <libro> [--rehacer]  qué documentos uso y lo que va a costar, antes de gastar nada
    hi-guion.py preparar   <libro> [--rehacer]  copia el texto de los documentos a .humanink/guion/
    hi-guion.py estado     <libro> [--shell]    qué está hecho y qué toca (estructura, fichas, word)
    hi-guion.py encargo    <libro> --root <ROOT>
                                                el encargo exacto del subagente de lo que toca
    hi-guion.py estructura <libro> [fichero]    comprueba y guarda la estructura que escribió el subagente
    hi-guion.py ficha      <libro> <fichero>    comprueba y guarda una tanda de fichas
    hi-guion.py word       <libro>              el Word del guion, en la carpeta del libro
    hi-guion.py esqueleto  <libro>              el manuscrito en blanco, con la ficha de cada escena en un
                                                comentario (solo si aún no hay manuscrito)

<libro> es la carpeta del libro, o un fichero de dentro.
"""
import glob
import contextlib
import hashlib
import importlib.util
import io
import json
import math
import os
import re
import shlex
import shutil
import sys
import unicodedata
from datetime import date, datetime

for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")

AQUI = os.path.dirname(os.path.abspath(__file__))
OOXML = os.path.join(AQUI, "ooxml")


def _modulo(nombre, fichero):
    spec = importlib.util.spec_from_file_location(nombre, os.path.join(AQUI, fichero))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


_MAN = _modulo("hi_manuscrito", "hi-manuscrito.py")
_OBRA = _modulo("hi_obra", "hi-obra.py")

# --- Lo medido en Writing Coach (21-oct-2026, una novela de 12.000 palabras, Opus) -------------------
TOPE_DOCUMENTO = 120000          # letras de cada documento que se leen; lo demás se dice que no se leyó
MAX_CAPITULOS, MAX_ESCENAS = 60, 8
MIN_PALABRAS, MAX_PALABRAS = 100, 5000
# El gasto, medido en la UAT de la 2.4.0 (2-dic-2026, libro DMVM, Opus, biblia de 1.163 palabras, 20 capítulos y
# 60 escenas = 1 subagente de estructura + 3 de fichas): 810.620 tokens en 1.133 s. Agente 170.846 + subagentes
# 153.984 · 156.162 · 173.772 · 155.856. Lo anterior (27.000 y 6.500 por capítulo, de la prueba de Writing Coach
# con 12.000 palabras) avisaba unas 2,4 veces por debajo: lo que pesa no es lo que se lee sino lo que cuesta
# arrancar cada subagente (sus herramientas y su contexto), y eso es fijo.
TOKENS_SUBAGENTE = 155000      # lo que gasta un subagente antes de leer una sola palabra del autor (+ su lectura)
TOKENS_AGENTE_POR_SUBAGENTE = 42700   # lo que gasta el agente de la conversación por cada subagente que lanza (170.846 / 4)
MINUTOS_SUBAGENTE = 4.7        # 1.133 s / 4 subagentes
TOKENS_ALTO = 100000           # desde aquí, el aviso de consumo es el «ALTO»: cualquier guion lo pasa de largo
CAPITULOS_SI_NO_SE_SABE = 30
TANDA_ESCENAS, TANDA_CAPITULOS = 24, 8   # lo que escribe cada subagente de fichas
INTENTOS = 2                             # una tanda que falla dos veces para el comando

HILO = re.compile(r"^[A-Z](?:/[A-Z])?$")
LEGIBLES = (".docx", ".md", ".txt")
BIBLIA = re.compile(r"biblia|bible", re.I)
OTROS = [
    ("escaleta", "Escaleta", re.compile(r"escaleta|estructura|outline|sinopsis|synopsis", re.I)),
    ("estilo", "Guía de estilo", re.compile(r"estilo|\bvoz\b|\bvoice\b|style", re.I)),
]
NO_ES_FUENTE = re.compile(r"biblia|bible|gui[oó]n|-m\d{1,2}-v\d{1,3}\.|informe|diagn[oó]stico|"
                          r"plan[-_ ]de[-_ ]reescritura|plan-reescritura|registro-reescritura", re.I)
# Los documentos de partida no son el manuscrito (guion.mjs, esDePartida).
_PALABRA_DE_PARTIDA = r"biblia|bible|gui[oó]n de escenas|gui[oó]n|escaleta|estilo|voz|sinopsis|synopsis|estructura|outline|style"
PARTIDA_DELANTE = re.compile(rf"^(?:(?:la|el|mi) (?=biblia|escaleta|sinopsis|gui[oó]n))?(?:{_PALABRA_DE_PARTIDA})\b", re.I)
PARTIDA_DETRAS = re.compile(rf"\b(?:{_PALABRA_DE_PARTIDA})(?: (?:del escritor|propuesto|definitivo|final|nuevo|nueva|"
                            r"revisado|revisada|corregido|corregida|completo|completa|larga|corta))?$", re.I)
NOMBRE_GUION = "guion_de_escenas"
MARCA_INDICACION = "[ESCRIBE AQUÍ:"

# clave del JSON, nombre en el Word, qué pide (CAMPOS_DE_LA_FICHA de guion.mjs)
CAMPOS = [
    ("pdv", "PDV", "quién cuenta la escena, en qué persona y en qué tiempo"),
    ("objetivo", "Objetivo", "para qué está esta escena en el libro: qué tiene que conseguir"),
    ("que_pasa", "Qué pasa", "los hechos, en orden, sin adornos"),
    ("revela_oculta", "Revela / oculta", "qué sabe el lector al acabarla y qué no puede saber todavía"),
    ("siembra", "Siembra / pista", "lo que se planta aquí y se recoge más adelante (di dónde)"),
    ("tono", "Tono y estilo", "cómo tiene que sonar"),
    ("como_escribirla", "Cómo escribirla",
     "indicaciones de oficio: por dónde abrir, qué detalle no puede faltar, qué evitar"),
    ("gancho", "Gancho final", "la última imagen o la última línea, descrita, no escrita"),
]

# La lente de cada género, dicha para PROPONER una estructura (las de hi-obra están dichas para juzgarla).
GUIA_LENTE = {
    "trama": "actos y puntos de giro reconocibles (tres actos o Save the Cat, si la biblia no dice otra cosa): "
             "un gancho temprano, lo que está en juego sube, y los capítulos cierran con impulso.",
    "literaria": "no la fuerces a Save the Cat ni a beats. Ordénala por su propio diseño: la progresión emocional o "
                 "temática, los motivos que vuelven, el tiempo y el punto de vista. Un cierre abierto o contemplativo "
                 "vale si la obra lo busca.",
    "acumulativa": "coral y acumulativa: el sentido se construye por capas, símbolos y voces, sin protagonista único "
                   "obligatorio ni antagonista clásico. Cada voz tiene que aportar algo que las demás no.",
}

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]


# --- Rutas ---------------------------------------------------------------------------------------------
def destino(ruta):
    ruta = os.path.abspath(os.path.expanduser(ruta))
    return os.path.dirname(ruta) if os.path.isfile(ruta) else ruta


def trabajo(dest):
    return os.path.join(dest, ".humanink", "guion")


def _ruta(dest, nombre):
    return os.path.join(trabajo(dest), nombre)


def _leer(f):
    with open(f, encoding="utf-8", errors="replace") as h:
        return h.read()


def _leer_json(f, defecto=None):
    try:
        with open(f, encoding="utf-8") as h:
            return json.load(h)
    except (OSError, ValueError):
        return defecto


def _escribir(f, texto):
    os.makedirs(os.path.dirname(f), exist_ok=True)
    with open(f + ".tmp", "w", encoding="utf-8") as h:
        h.write(texto)
    os.replace(f + ".tmp", f)


def _guardar_json(f, d):
    _escribir(f, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def _sha(ruta):
    with open(ruta, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


# --- Los documentos del autor --------------------------------------------------------------------------
def como_texto(nombre):
    """El nombre como texto: sin extensión ni paréntesis, con espacios y sin su número o versión."""
    t = re.sub(r"\.[^.]+$", "", unicodedata.normalize("NFC", str(nombre or "")))
    t = re.sub(r"\([^)]*\)", " ", t)
    t = re.sub(r"[_\-.\s]+", " ", t).strip()
    return re.sub(r"(?:\s+(?:v|versi[oó]n)?\s*\d+)+$", "", t, flags=re.I).strip()


def es_de_partida(ruta):
    """La biblia, la escaleta, el guion… no son el manuscrito, aunque lleven «-v3» en el nombre."""
    n = unicodedata.normalize("NFC", os.path.basename(str(ruta or "")))
    if not n or re.search(r"-m\d{1,2}-v\d{1,3}\.docx$", n, re.I):
        return False
    t = como_texto(n)
    return bool(PARTIDA_DELANTE.search(t) or PARTIDA_DETRAS.search(t))


def _en(carpeta):
    try:
        nombres = sorted(os.listdir(carpeta))
    except OSError:
        return []
    return [os.path.join(carpeta, n) for n in nombres
            if not n.startswith(("~$", ".")) and n.lower().endswith(LEGIBLES)
            and os.path.isfile(os.path.join(carpeta, n))]


def _raiz(nombre):
    """«El faro - biblia v3.docx» → «el faro»: dos biblias con la misma raíz son del mismo libro."""
    n = unicodedata.normalize("NFC", nombre).lower()
    m = BIBLIA.search(n)
    raiz = n[:m.start()] if m and m.start() > 0 else ""
    return re.sub(r"[\s_\-.]+", " ", raiz).strip()


def _version(nombre):
    if re.search(r"\d{4}-\d{2}-\d{2}\.\w+$", nombre):
        return 0
    m = re.search(r"[-_ ]v?(\d{1,3})\.\w+$", nombre, re.I)
    return int(m.group(1)) if m else 0


def biblia(dest):
    """→ {"ruta": la biblia, "varias": []}. Se busca en la carpeta del libro y en su «HumanInk/»; de
    varias versiones, la de número más alto (y, a igual número, la más reciente)."""
    candidatas = [f for d in (dest, os.path.join(dest, "HumanInk")) for f in _en(d)
                  if BIBLIA.search(os.path.basename(f))
                  and not re.search(r"informe|diagn[oó]stico", os.path.basename(f), re.I)]
    if not candidatas:
        return {"ruta": None, "varias": []}
    candidatas.sort(key=lambda f: (-_version(os.path.basename(f)), -os.path.getmtime(f)))
    raices = []
    for f in candidatas:
        r = _raiz(os.path.basename(f))
        if r not in raices:
            raices.append(r)
    if len(raices) > 1:
        return {"ruta": None, "varias": [os.path.basename(f) for f in candidatas][:8]}
    return {"ruta": candidatas[0], "varias": []}


def fuentes(dest):
    """→ (lista de {tipo, etiqueta, nombre, ruta}, error). La biblia primero; luego la escaleta y la guía de
    estilo, si las hay en la carpeta del libro (la más reciente de cada; un fichero no vale para dos)."""
    b = biblia(dest)
    if b["varias"]:
        return [], (f"En esta carpeta hay biblias de más de un libro ({', '.join(b['varias'])}). "
                    "Deja solo la de este libro.")
    if not b["ruta"]:
        return [], ("No encuentro la biblia en la carpeta del libro. Tiene que ser un Word (o un .md) "
                    "con «biblia» en el nombre.")
    lista = [{"tipo": "biblia", "etiqueta": "Biblia", "nombre": os.path.basename(b["ruta"]), "ruta": b["ruta"]}]
    usados = {b["ruta"]}
    for tipo, etiqueta, patron in OTROS:
        cands = [f for f in _en(dest) if f not in usados
                 and patron.search(como_texto(os.path.basename(f)))
                 and not NO_ES_FUENTE.search(os.path.basename(f))
                 and es_de_partida(f)]
        if cands:
            f = max(cands, key=os.path.getmtime)
            usados.add(f)
            lista.append({"tipo": tipo, "etiqueta": etiqueta, "nombre": os.path.basename(f), "ruta": f})
    return lista, None


def _texto_de(ruta):
    return _MAN.texto(ruta)


def firma(lista):
    return "|".join(f"{f['tipo']}:{_sha(f['ruta'])}" for f in lista)


# --- El estado del trabajo -----------------------------------------------------------------------------
def guion_de(dest):
    return _leer_json(_ruta(dest, "guion.json"))


def escenas(g):
    return [e for c in (g or {}).get("capitulos", []) for e in c["escenas"]]


def ficha_entera(escena, ficha):
    """Todos los campos rellenos, o solo falta «Qué pasa» y lo cubre el resumen de la escena."""
    if not ficha:
        return False
    vacios = [n for n, v in ficha if not v]
    return not vacios or (vacios == ["Qué pasa"] and bool(escena.get("resumen")))


def vigente(dest):
    """¿Lo preparado es de estos documentos? → (sí o no, lista de fuentes, error)."""
    lista, error = fuentes(dest)
    if error:
        return False, [], error
    hecho = _leer_json(_ruta(dest, "fuentes.json")) or {}
    return hecho.get("firma") == firma(lista), lista, None


def tanda(g):
    """Los capítulos de la próxima tanda de fichas: los primeros que tengan alguna escena sin ficha, hasta
    unas 24 escenas u 8 capítulos."""
    hechas = (g or {}).get("fichas", {})
    caps, n = [], 0
    for c in (g or {}).get("capitulos", []):
        if all(e["numero"] in hechas for e in c["escenas"]):
            continue
        if caps and (n + len(c["escenas"]) > TANDA_ESCENAS or len(caps) >= TANDA_CAPITULOS):
            break
        caps.append(c)
        n += len(c["escenas"])
    return caps


def _palabra_existe(f):
    return bool(f) and os.path.exists(f)


def estado(dest):
    ok, lista, error = vigente(dest)
    g = guion_de(dest) if ok else None
    e = {"error": error, "fuentes": lista, "preparado": ok, "guion": g, "tanda": []}
    if error:
        e["siguiente"] = "error"
    elif not ok:
        e["siguiente"] = "preparar"
    elif not g:
        e["siguiente"] = "estructura"
    else:
        e["tanda"] = tanda(g)
        if e["tanda"]:
            e["siguiente"] = "fichas"
        elif not _palabra_existe(g.get("word")):
            e["siguiente"] = "word"
        else:
            e["siguiente"] = "nada"
    return e


def _rango(caps):
    a, b = caps[0]["n"], caps[-1]["n"]
    return f"{a}" if a == b else f"{a}–{b}"


def cmd_estado(ruta, shell=False):
    dest = destino(ruta)
    e = estado(dest)
    g = e["guion"] or {}
    todas = escenas(g)
    con = [x for x in todas if x["numero"] in g.get("fichas", {})]
    if shell:
        for k, v in (("SIGUIENTE", e["siguiente"]), ("CAPITULOS", len(g.get("capitulos", []))),
                     ("ESCENAS", len(todas)), ("CON_FICHA", len(con)),
                     ("TANDA", _rango(e["tanda"]) if e["tanda"] else ""), ("WORD", g.get("word") or "")):
            print(f"{k}={shlex.quote(str(v))}")
        return 0 if e["siguiente"] != "error" else 2
    if e["error"]:
        print(f"✗ {e['error']}")
        return 2
    if not e["preparado"]:
        print("· Tus documentos no están preparados (o han cambiado): toca «preparar».")
        return 0
    if not g:
        print("· Documentos preparados. Falta la estructura (capítulos y escenas).")
        return 0
    print(f"✓ Estructura: {len(g['capitulos'])} capítulos, {len(todas)} escenas.")
    print(f"{'✓' if len(con) == len(todas) else '·'} Fichas: {len(con)} de {len(todas)} escenas.")
    if e["tanda"]:
        print(f"· Toca: las fichas de los capítulos {_rango(e['tanda'])}.")
    elif e["siguiente"] == "word":
        print("· Toca: el Word del guion.")
    else:
        print(f"✓ Word: {g['word']}")
    return 0


# --- Cuánto cuesta ------------------------------------------------------------------------------------
def capitulos_previstos(textos):
    """De la escaleta y, si no, de la biblia: el número de capítulo más alto que se nombra (con 3 o más)."""
    for t in textos:
        nums = [int(n) for n in re.findall(r"cap[ií]tulo\s+(\d{1,2})\b", t or "", re.I)]
        if len(nums) >= 3:
            return max(nums)
    return CAPITULOS_SI_NO_SE_SABE


def _miles(n):
    return f"{int(round(n)):,}".replace(",", ".")


def _tokens(n):
    if n >= 1e6:
        return f"{n / 1e6:.1f}".replace(".", ",") + " millones de tokens"
    return f"{_miles(round(n, -3))} tokens"


def _tandas_de(escenas_por_capitulo):
    """Cuántas tandas salen, agrupando los capítulos igual que `tanda`."""
    tandas, n, caps = 0, 0, 0
    for k in escenas_por_capitulo:
        if caps and (n + k > TANDA_ESCENAS or caps >= TANDA_CAPITULOS):
            tandas, n, caps = tandas + 1, 0, 0
        n, caps = n + k, caps + 1
    return tandas + (1 if caps else 0)


def calculo(palabras_fuentes, capitulos, pendientes=None, con_estructura=True, escenas=None):
    """Lo que falta por hacer: la estructura (si no está) y las fichas de los capítulos pendientes. Con `escenas`
    (las escenas de cada capítulo pendiente, si se saben: libro escrito o estructura hecha) cuenta las de verdad;
    si no, unas tres por capítulo."""
    pendientes = capitulos if pendientes is None else pendientes
    if escenas:
        tandas = _tandas_de(escenas)
    else:
        tandas = max(math.ceil(pendientes * 3 / TANDA_ESCENAS), math.ceil(pendientes / TANDA_CAPITULOS)) if pendientes else 0
    lectura = palabras_fuentes * 1.4 + 3000 + capitulos * 150    # lo que lee cada subagente (y la estructura que relee)
    subagentes = int(con_estructura) + tandas
    tokens = subagentes * (TOKENS_SUBAGENTE + lectura + TOKENS_AGENTE_POR_SUBAGENTE)
    minutos = MINUTOS_SUBAGENTE * subagentes
    return {"tandas": tandas, "subagentes": subagentes, "tokens": tokens, "minutos": max(5, int(5 * round(minutos / 5)))}


def manuscrito_real(dest):
    """Los ficheros del manuscrito que ya hay (sin la biblia, la escaleta ni el guion)."""
    try:
        with contextlib.redirect_stderr(io.StringIO()):   # su aviso de «no sigue la convención» aquí confunde
            fs = _MAN.ficheros(dest)
    except Exception:                                # noqa: BLE001
        fs = []
    return [f for f in fs if not es_de_partida(f) and os.path.basename(os.path.dirname(f)) != "HumanInk"
            and NOMBRE_GUION not in os.path.basename(f).lower()]


def _sin_numero(titulo):
    """«ESCENA 2.1 — El briefing» → «El briefing» (lo que el título dice además del número)."""
    t = re.sub(r"^\s*(escena\s+)?\d{1,3}\.\d{1,2}\s*[·|:.\-—–―/]*\s*", "", titulo or "", flags=re.I)
    return linea(t, 120)


def libro_escrito(dest):
    """El libro tal como está escrito, si ya hay manuscrito (2-dic-2026). Con un solo Word lee sus capítulos y sus
    escenas con el mismo mapa que usa el plan por escenas, así que los números son los de los títulos «ESCENA N.M»
    del libro: el guion y verificar-escena hablan de las mismas escenas. Con varios ficheros, o si no se puede leer,
    dice solo que hay manuscrito y deja `capitulos` vacío (no se puede partir de él, pero sí avisar).
    → None si no hay manuscrito; si lo hay {"fichero", "palabras", "capitulos": [{"id", "titulo", "escenas":
    [{"numero", "titulo", "palabras"}]}]}."""
    fs = manuscrito_real(dest)
    if not fs:
        return None
    libro = {"fichero": fs[-1], "ficheros": len(fs), "palabras": 0, "capitulos": []}
    if len(fs) != 1 or not fs[0].lower().endswith(".docx"):
        return libro
    try:
        mapa = _modulo("hi_mapa_escenas", "hi-mapa-escenas.py")
        with contextlib.redirect_stderr(io.StringIO()):
            m = mapa.construir_mapa(fs[0], mapa.listado(fs[0]))
    except Exception:                                # noqa: BLE001
        return libro
    por_id = {e["id"]: e for e in m["escenas"]}
    for c in m["capitulos"]:
        escs = [por_id[i] for i in c["escenas"] if i in por_id]
        if not escs or str(c["titulo"]).startswith("(antes"):
            continue                                 # lo de antes del primer capítulo no es un capítulo
        libro["capitulos"].append({"id": c["id"], "titulo": _sin_prefijo(linea(c["titulo"], 120), "cap[ií]tulo"),
                                   "escenas": [{"numero": e["id"], "titulo": _sin_numero(e["titulo"]),
                                                "palabras": e["palabras"]} for e in escs]})
    libro["palabras"] = sum(e["palabras"] for c in libro["capitulos"] for e in c["escenas"])
    return libro


def guiones_hechos(dest):
    return sorted(glob.glob(os.path.join(glob.escape(dest), f"*{NOMBRE_GUION}_*.docx")))


def _aviso_del_libro(libro, previstos, hecho):
    """Ya hay libro escrito: el guion parte de él. Antes salía solo de la biblia y, con un libro de 13 capítulos y
    una biblia que nombraba 20, el guion tenía 20 (UAT 2.4.0, DMVM; igual en la 2.3.6)."""
    print("MANUSCRITO=1")
    nombre = os.path.basename(libro["fichero"])
    caps = libro["capitulos"]
    if not caps:
        motivo = ("está en varios ficheros" if libro.get("ficheros", 1) > 1 else "no he podido leer sus capítulos")
        print(f"⚠️ Ya tienes manuscrito («{nombre}»), pero {motivo}: no puedo partir de él. El guion saldrá de tu "
              f"biblia (hasta {previstos} capítulos, que pueden no ser los de tu libro): revisa que su estructura "
              "encaja con lo que ya has escrito. Para partir del libro, júntalo en un solo Word.")
        return
    escenas_libro = sum(len(c["escenas"]) for c in caps)
    print(f"CAPITULOS_LIBRO={len(caps)}")
    print(f"📖 Ya tienes el libro escrito: «{nombre}» tiene {len(caps)} capítulos y {escenas_libro} escenas "
          f"({_miles(libro['palabras'])} palabras).")
    print("   El guion parte de tu libro: sus mismos capítulos y escenas, con los números de sus títulos (así el guion")
    print("   y «verificar escena» hablan de las mismas escenas). Tu biblia me sirve de apoyo para las fichas.")
    if previstos != len(caps) and previstos != CAPITULOS_SI_NO_SE_SABE:
        print(f"   Tu biblia nombra hasta el capítulo {previstos}: los que no estén en tu libro no los planifico.")
    if hecho and len(hecho["capitulos"]) != len(caps):
        print(f"   ⚠️ El guion que ya tienes hecho tiene {len(hecho['capitulos'])} capítulos y tu libro {len(caps)}: "
              "salió de la biblia. Con --rehacer lo hago de nuevo partiendo del libro.")


def cmd_aviso(ruta, rehacer=False):
    dest = destino(ruta)
    lista, error = fuentes(dest)
    if error:
        print(f"✗ {error}")
        return 3 if "más de un libro" in error else 2
    textos, total, recortados = [], 0, []
    for f in lista:
        try:
            t = _texto_de(f["ruta"])
        except Exception:                            # noqa: BLE001
            if f["tipo"] == "biblia":
                print(f"✗ No he podido leer «{f['nombre']}». Ábrelo en Word, guárdalo y prueba otra vez.")
                return 2
            continue
        textos.append((f, t))
        total += _MAN.palabras(t[:TOPE_DOCUMENTO])
        if len(t) > TOPE_DOCUMENTO:
            recortados.append(f["nombre"])
    print("=== GUION DE ESCENAS: lo que voy a hacer ===")
    print("Voy a proponerte el guion de escenas de tu libro: la estructura entera, capítulo a capítulo y escena")
    print("a escena, y una ficha de cada escena (punto de vista, objetivo, qué pasa, qué se revela, qué se siembra,")
    print("tono, cómo escribirla y el gancho final). Es un plan, no el texto: no escribo ni una frase de tu libro.")
    print()
    print("Lo saco de estos documentos tuyos:")
    for f, t in textos:
        print(f"  · {f['etiqueta']}: «{f['nombre']}» ({_miles(_MAN.palabras(t))} palabras)")
    if len(textos) == 1:
        print("  (No veo escaleta ni guía de estilo en la carpeta: lo saco todo de la biblia.)")
    for n in recortados:
        print(f"  ⚠️ «{n}» es muy largo: leo sus primeras {_miles(TOPE_DOCUMENTO)} letras y te digo que lo demás no lo leí.")
    ok = vigente(dest)[0]
    hecho = guion_de(dest) if (ok and not rehacer) else None
    libro = libro_escrito(dest)
    previstos = capitulos_previstos([t for f, t in textos if f["tipo"] == "escaleta"]
                                    + [t for f, t in textos if f["tipo"] == "biblia"])
    print()
    if libro:
        _aviso_del_libro(libro, previstos, hecho)
    if hecho and not tanda(hecho) and _palabra_existe(hecho.get("word")):
        print(f"✓ Ya está hecho con estos mismos documentos: «{os.path.basename(hecho['word'])}».")
        print("  Si quieres otro guion de cero, lanza el comando con --rehacer (el que tienes no se toca).")
        print("YA_HECHO=1")
        _ofrecer_esqueleto(dest)
        return 0
    if hecho:
        fichas = hecho.get("fichas", {})
        caps = len(hecho["capitulos"])
        pendientes = sum(1 for c in hecho["capitulos"] if any(e["numero"] not in fichas for e in c["escenas"]))
        c = calculo(total, caps, pendientes, con_estructura=False,
                    escenas=[len(c["escenas"]) for c in hecho["capitulos"]
                             if any(e["numero"] not in fichas for e in c["escenas"])])
        print(f"↻  Ya hay trabajo hecho con estos documentos: {caps} capítulos y la ficha de {len(fichas)} de "
              f"{len(escenas(hecho))} escenas. Sigo donde se quedó (con --rehacer empiezo de cero).")
        if pendientes:
            print(f"⏱️  Tiempo: unos {c['minutos']} minutos para lo que falta ({pendientes} capítulos).")
        else:
            print("⏱️  Solo falta montar el Word del guion: un momento, sin gastar tokens.")
    else:
        caps = capitulos_previstos([t for f, t in textos if f["tipo"] == "escaleta"]
                                   + [t for f, t in textos if f["tipo"] == "biblia"])
        if libro and libro["capitulos"]:
            caps = len(libro["capitulos"])           # el libro manda: la biblia puede nombrar capítulos que no existen
        c = calculo(total, caps, escenas=[len(x["escenas"]) for x in libro["capitulos"]]
                    if libro and libro["capitulos"] else None)
        if os.path.exists(_ruta(dest, "fuentes.json")):
            motivo = "lo pides con --rehacer" if rehacer else "tus documentos han cambiado desde la última vez"
            print(f"↻  Empiezo de cero porque {motivo}. Lo anterior queda guardado aparte; no se borra nada.")
        print(f"⏱️  Tiempo: unos {c['minutos']} minutos para unos {caps} capítulos (la estructura, y luego las fichas "
              f"en {c['tandas']} tanda(s), una detrás de otra).")
    if c["tokens"] >= TOKENS_ALTO:
        print(f"🔋 Consumo de tokens ALTO: unos {_tokens(c['tokens'])}. Cada tanda de fichas vuelve a leer tu biblia "
              "entera,")
        print("   para que ninguna escena la contradiga.")
    for g in guiones_hechos(dest):
        print(f"📄 Ya tienes «{os.path.basename(g)}»: no lo toco. El nuevo saldrá con el número siguiente.")
    o, origen = _OBRA.resolver(dest, "", False, None)
    if o and not _OBRA.TIPOS[o["tipo"]]["ficcion"]:
        print(f"ℹ️  Tu libro es {_OBRA.TIPOS[o['tipo']]['nombre'].lower()} (no ficción): el guion está pensado para")
        print("   novela, así que cada «escena» será una sección del capítulo (lo que cuenta o argumenta).")
    _ofrecer_esqueleto(dest)
    print("Tus documentos no se tocan. El guion es un Word nuevo, en la carpeta del libro.")
    return 0


def _ofrecer_esqueleto(dest):
    if not manuscrito_real(dest):
        print("📝 Manuscrito en blanco: como aún no tienes manuscrito, al acabar puedo dejarte también un Word para")
        print("   escribir, con un título por capítulo y por escena y la ficha de cada escena en un comentario.")
        print("ESQUELETO_POSIBLE=1")


# --- Preparar ---------------------------------------------------------------------------------------
def _apartar(dest):
    """Lo hecho antes se aparta a «antes-<fecha>/» dentro de .humanink/guion: no se borra nunca."""
    t = trabajo(dest)
    if not os.path.isdir(t):
        return None
    dentro = [n for n in os.listdir(t) if not n.startswith("antes-")]
    if not dentro:
        return None
    caja = os.path.join(t, "antes-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    n = 2
    while os.path.exists(caja):
        caja = os.path.join(t, "antes-" + datetime.now().strftime("%Y%m%d-%H%M%S") + f"-{n}")
        n += 1
    os.makedirs(caja)
    for nombre in dentro:
        shutil.move(os.path.join(t, nombre), os.path.join(caja, nombre))
    return caja


def cmd_preparar(ruta, rehacer=False):
    dest = destino(ruta)
    ok, lista, error = vigente(dest)
    if error:
        print(f"✗ {error}")
        return 2
    if os.path.exists(_ruta(dest, "fuentes.json")) and (rehacer or not ok):
        caja = _apartar(dest)
        if caja:
            print(f"↻ Lo anterior queda en {caja}")
    elif ok:
        _guardar_json(_ruta(dest, "intentos.json"), {})
        print("✓ Tus documentos ya estaban preparados: sigo donde se quedó.")
        return 0
    os.makedirs(trabajo(dest), exist_ok=True)
    hechos = []
    for f in lista:
        try:
            t = _texto_de(f["ruta"])
        except Exception:                            # noqa: BLE001
            if f["tipo"] == "biblia":
                print(f"✗ No he podido leer «{f['nombre']}». Ábrelo en Word, guárdalo y prueba otra vez.")
                return 2
            print(f"⚠️ No he podido leer «{f['nombre']}»: sigo sin él.")
            continue
        recortado = len(t) > TOPE_DOCUMENTO
        cuerpo = _MAN.partir_lineas(t[:TOPE_DOCUMENTO])
        txt = _ruta(dest, f"{f['tipo']}.txt")
        _escribir(txt, cuerpo + ("\n\n[… el documento sigue, pero aquí se deja de leer]\n" if recortado else "\n"))
        hechos.append({**f, "txt": txt, "palabras": _MAN.palabras(t), "recortado": recortado, "sha256": _sha(f["ruta"])})
    _guardar_json(_ruta(dest, "fuentes.json"), {"firma": firma(lista), "fuentes": hechos,
                                                "fecha": date.today().isoformat()})
    _guardar_json(_ruta(dest, "intentos.json"), {})
    print("✓ Preparado: " + " · ".join(f"{f['etiqueta']} «{f['nombre']}»" for f in hechos))
    return 0


# --- Limpiar lo que escribe el modelo (guion-propuesto.mjs) ----------------------------------------------
def linea(v, maximo=1500):
    """Una línea limpia: sin saltos, sin marcas de Markdown y sin viñetas delante."""
    if v is None or isinstance(v, (dict, list, bool)):
        return ""
    t = unicodedata.normalize("NFC", str(v))
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"\*+", "", t).replace("~~", "").replace("`", "")
    t = re.sub(r"^[\s#>\-–—•+]+", "", t).strip()
    return t[:maximo].strip()


def lista(v, maximo):
    if not isinstance(v, list):
        return []
    return [x for x in (linea(i, 600) for i in v) if x][:maximo]


def palabras_de(v):
    d = re.sub(r"\D", "", str(v if v is not None and not isinstance(v, bool) else ""))
    n = int(d) if d else 0
    if n <= 0:
        n = 1000
    return max(MIN_PALABRAS, min(MAX_PALABRAS, n))


def json_de(texto):
    """El JSON de lo que escribió el modelo: entero, dentro de ```json … ```, o de la primera { a la última }."""
    intentos = [texto]
    m = re.search(r"```(?:json)?\s*(.*?)```", texto, re.S)
    if m:
        intentos.append(m.group(1))
    a, b = texto.find("{"), texto.rfind("}")
    if 0 <= a < b:
        intentos.append(texto[a:b + 1])
    for t in intentos:
        try:
            d = json.loads(t)
        except ValueError:
            continue
        if isinstance(d, dict):
            return d
    return None


def _sin_prefijo(t, palabra):
    """«Capítulo 3: La llegada» → «La llegada»: el número ya lo pone el guion."""
    return re.sub(rf"^{palabra}\s+\d+(?:\.\d+)?\s*[:.·\-–—]?\s*", "", t, flags=re.I).strip()


def leer_estructura(d, max_capitulos=MAX_CAPITULOS, max_escenas=MAX_ESCENAS):
    if not isinstance(d, dict):
        return None
    capitulos = []
    for c in (d.get("capitulos") or [])[:max_capitulos * 2]:
        if len(capitulos) >= max_capitulos:
            break
        if not isinstance(c, dict):
            continue
        n = len(capitulos) + 1
        lista_escenas = []
        for k, e in enumerate([x for x in (c.get("escenas") or []) if isinstance(x, dict)][:max_escenas], 1):
            nombre = _sin_prefijo(linea(e.get("nombre") or e.get("titulo"), 120), "escena")
            if not nombre or HILO.match(nombre):
                nombre = f"Escena {n}.{k}"
            hilo = linea(e.get("hilo"), 3)
            lista_escenas.append({"numero": f"{n}.{k}", "nombre": nombre, "hilo": hilo if HILO.match(hilo) else None,
                                  "donde": linea(e.get("donde"), 200), "palabras": palabras_de(e.get("palabras")),
                                  "resumen": linea(e.get("resumen") or e.get("que_pasa"), 600)})
        if not lista_escenas:
            continue
        capitulos.append({"n": n, "titulo": _sin_prefijo(linea(c.get("titulo"), 120), "cap[ií]tulo") or f"Capítulo {n}",
                          "acto": linea(c.get("acto"), 120) or None,
                          "linea": linea(c.get("linea") or c.get("resumen"), 600), "escenas": lista_escenas})
    if not capitulos:
        return None
    reparto = []
    for p in (d.get("reparto") or [])[:60]:
        if isinstance(p, dict):
            fila = [linea(p.get("nombre"), 80), linea(p.get("quien") or p.get("linea"), 300)]
        else:
            fila = [linea(p, 300), ""]
        if fila[0]:
            reparto.append(fila)
    return {"titulo": linea(d.get("titulo"), 160), "encargo": linea(d.get("encargo"), 3000),
            "reglas": lista(d.get("reglas"), 30), "reparto": reparto, "capitulos": capitulos,
            "notas": lista(d.get("notas"), 20)}


def _titulo_por_defecto(dest):
    b = biblia(dest)["ruta"]
    if b:
        raiz = _raiz_original(os.path.basename(b))
        if raiz:
            return re.sub(r"[\s_\-]+", " ", raiz).strip()
    return os.path.basename(dest.rstrip(os.sep)) or "Mi libro"


def mapa_md(g):
    l = [f"# {g['titulo']}", "", "## El encargo", g["encargo"] or "(sin encargo)", "", "## Reglas"]
    l += [f"- {r}" for r in g["reglas"]] or ["(ninguna)"]
    l += ["", "## Reparto"] + ([f"- {n}: {q}" if q else f"- {n}" for n, q in g["reparto"]] or ["(nadie)"])
    l += ["", "## Capítulos y escenas (la estructura ya decidida: no la cambies)"]
    acto = None
    for c in g["capitulos"]:
        if c["acto"] and c["acto"] != acto:
            acto = c["acto"]
            l += ["", f"### {acto}"]
        l.append(f"{c['n']}. {c['titulo']}" + (f" — {c['linea']}" if c["linea"] else ""))
        for e in c["escenas"]:
            hilo = f" [hilo {e['hilo']}]" if e["hilo"] else ""
            extra = "; ".join(x for x in (e["donde"], f"{e['palabras']} palabras") if x)
            l.append(f"   {e['numero']} {e['nombre']}{hilo}" + (f": {e['resumen']}" if e["resumen"] else "") + f" ({extra})")
    if g["notas"]:
        l += ["", "## Lo que el coach decidió porque no estaba en los documentos"] + [f"- {n}" for n in g["notas"]]
    return "\n".join(l) + "\n"


def nombre_capitulo(c):
    """«Capítulo 3 · La llegada»; un capítulo del libro sin número (un prólogo, un epílogo) va solo con su título."""
    return f"Capítulo {c['n']} · {c['titulo']}" if str(c["n"]).isdigit() else str(c["titulo"])


def _encaja_con_el_libro(e, libro):
    """Con libro escrito, la estructura tiene sus capítulos y sus escenas. Si encaja, deja en las escenas los números
    de los títulos del libro (los de «ESCENA N.M»). Si no, → qué corregir."""
    caps = libro["capitulos"]
    if len(e["capitulos"]) != len(caps):
        return (f"Tu libro ya está escrito y tiene {len(caps)} capítulos; esta estructura tiene {len(e['capitulos'])}. "
                f"El guion tiene que seguir tu libro: EXACTAMENTE {len(caps)} capítulos, con las escenas que ya tiene "
                "(la biblia es solo de apoyo). Corrige el JSON y vuelve a pasarlo.")
    mal = [f"capítulo {k} del libro: {len(c['escenas'])} escenas y la estructura trae {len(x['escenas'])}"
           for k, (c, x) in enumerate(zip(caps, e["capitulos"]), 1) if len(c["escenas"]) != len(x["escenas"])]
    if mal:
        return ("Los capítulos coinciden con tu libro, pero las escenas no: " + "; ".join(mal[:6])
                + ". Cada capítulo lleva las escenas que ya tiene escritas. Corrige el JSON y vuelve a pasarlo.")
    for k, (c, x) in enumerate(zip(caps, e["capitulos"]), 1):
        # El capítulo y sus escenas, con el nombre que les da el mapa del libro (el que usa verificar-escena). Un
        # prólogo no es el capítulo 1: sus escenas no pueden llamarse «1.1» como las del capítulo 1 (equipo rojo, 2.4.1).
        x["n"] = int(c["id"]) if str(c["id"]).isdigit() else str(c["id"])
        if not str(c["id"]).isdigit():
            x["titulo"] = c["titulo"] or x["titulo"]
        for eb, ee in zip(c["escenas"], x["escenas"]):
            ee["numero"] = str(eb["numero"])
    return None


def cmd_estructura(ruta, fichero=None):
    dest = destino(ruta)
    if not vigente(dest)[0]:
        print("✗ Tus documentos no están preparados o han cambiado: antes, «hi-guion.py preparar».")
        return 2
    fichero = fichero or _ruta(dest, "estructura.json")
    try:
        crudo = _leer(fichero)
    except OSError:
        print(f"✗ No encuentro «{fichero}». Escríbelo con la herramienta Write y vuelve a pasarlo.")
        return 1
    ya = guion_de(dest)
    if ya and ya.get("fichas"):
        print("✗ Ya hay una estructura con fichas hechas: no la cambio. Para empezar de cero, el comando con --rehacer.")
        return 1
    d = json_de(crudo)
    if d is None:
        print("✗ Eso no es un JSON que entienda. Tiene que ser SOLO el objeto {\"titulo\": …, \"capitulos\": […]}.")
        return 1
    # Con el libro escrito, manda el libro: caben sus capítulos y sus escenas aunque pasen de los topes de un guion
    # nuevo (equipo rojo, 2.4.1: se recortaba a 8 escenas y luego se rechazaba por no cuadrar, sin salida).
    libro = libro_escrito(dest)
    tope_c, tope_e = MAX_CAPITULOS, MAX_ESCENAS
    if libro and libro["capitulos"]:
        tope_c = max(tope_c, len(libro["capitulos"]))
        tope_e = max([tope_e] + [len(c["escenas"]) for c in libro["capitulos"]])
    e = leer_estructura(d, tope_c, tope_e)
    if not e:
        print("✗ La estructura no tiene ningún capítulo con escenas. Cada capítulo lleva su lista «escenas».")
        return 1
    e["titulo"] = e["titulo"] or _titulo_por_defecto(dest)
    if libro and libro["capitulos"]:
        error = _encaja_con_el_libro(e, libro)
        if error:
            print(f"✗ {error}")
            return 1
    hecho = _leer_json(_ruta(dest, "fuentes.json")) or {}
    g = {**e, "fichas": {}, "fuentes": [{"tipo": f["tipo"], "etiqueta": f["etiqueta"], "nombre": f["nombre"]}
                                         for f in hecho.get("fuentes", [])],
         "fecha": date.today().isoformat()}
    _guardar_json(_ruta(dest, "guion.json"), g)
    _escribir(_ruta(dest, "mapa.md"), mapa_md(g))
    total = len(escenas(g))
    print(f"✓ Estructura guardada: {len(g['capitulos'])} capítulos y {total} escenas («{g['titulo']}»).")
    recortes = []
    if len(d.get("capitulos") or []) > tope_c:
        recortes.append(f"solo caben {tope_c} capítulos")
    if any(isinstance(c, dict) and len(c.get("escenas") or []) > tope_e for c in d.get("capitulos") or []):
        recortes.append(f"cada capítulo lleva como mucho {tope_e} escenas")
    if recortes:
        print("⚠️ He recortado: " + "; ".join(recortes) + ".")
    return 0


def leer_fichas(contenido, g, lote):
    """→ {numero: [[campo, valor], …]}. Por el número de la escena; si ninguna trae número y son tantas como
    las de la tanda, por orden."""
    entradas = [e for e in (contenido or {}).get("escenas") or [] if isinstance(e, dict)]
    conocidas = {e["numero"] for e in escenas(g)}
    por_numero = {}
    for e in entradas:
        n = re.sub(r"[^\d.]", "", linea(e.get("numero"), 12)).strip(".")
        if n in conocidas and n not in por_numero:
            por_numero[n] = e
    if not por_numero and len(entradas) == len(lote):
        por_numero = {s["numero"]: e for s, e in zip(lote, entradas)}
    salida = {}
    for n, e in por_numero.items():
        campos = [[nombre, linea(e.get(clave), 1500)] for clave, nombre, _ in CAMPOS]
        if any(v for _, v in campos):
            salida[n] = campos
    return salida


def cmd_ficha(ruta, fichero):
    dest = destino(ruta)
    g = guion_de(dest) if vigente(dest)[0] else None
    if not g:
        print("✗ Aún no hay estructura para estos documentos: antes, la estructura.")
        return 2
    try:
        crudo = _leer(fichero)
    except OSError:
        print(f"✗ No encuentro «{fichero}». Escríbelo con la herramienta Write y vuelve a pasarlo.")
        return 1
    d = json_de(crudo)
    if d is None:
        print("✗ Eso no es un JSON que entienda. Tiene que ser SOLO el objeto {\"escenas\": […]}.")
        return 1
    lote = [e for c in tanda(g) for e in c["escenas"]]
    nuevas = leer_fichas(d, g, lote)
    if not nuevas:
        print("✗ No hay ninguna ficha que reconozca: cada escena lleva su «numero» (como \"3.2\") y sus campos.")
        return 1
    del_lote = {e["numero"] for e in lote}
    fichas = g.setdefault("fichas", {})
    puestas = []
    por_escena = {e["numero"]: e for e in escenas(g)}
    for n, campos in nuevas.items():
        # Una tanda anterior no se pisa, salvo para completar una ficha que quedó a medias.
        if n not in fichas or n in del_lote or not ficha_entera(por_escena[n], fichas[n]):
            fichas[n] = campos
            puestas.append(n)
    _guardar_json(_ruta(dest, "guion.json"), g)
    a_medias = [n for n in puestas if not ficha_entera(por_escena[n], fichas[n])]
    faltan = [n for n in sorted(del_lote, key=_orden) if n not in fichas]
    print(f"✓ Fichas guardadas: {', '.join(sorted(puestas, key=_orden))} ({len(puestas)}).")
    if a_medias:
        print(f"⚠️ Con algún campo vacío: {', '.join(sorted(a_medias, key=_orden))}. Si puedes, rellénalos y vuelve a pasarlo.")
    if faltan:
        print(f"✗ Faltan las fichas de: {', '.join(faltan)}. Añádelas al fichero y vuelve a pasarlo.")
        return 1
    return 0


def _orden(numero):
    try:
        a, b = numero.split(".")
        return int(a), int(b)
    except ValueError:
        return 0, 0


# --- Los encargos de los subagentes -------------------------------------------------------------------
INSTRUCCION = """Eres el coach de escritura de HumanInk. El autor ha escrito la biblia de su libro (y a veces una
escaleta y una guía de estilo) y te pide que le PROPONGAS el guion de escenas: el encargo que él mismo seguirá
al escribir, capítulo a capítulo y escena a escena.
El libro lo escribe él. Tú propones el plan, no el texto:
- Nada de prosa del libro: ni frases para copiar, ni diálogos, ni la primera línea de una escena. Las fichas
  dicen QUÉ tiene que pasar y CÓMO escribirlo, con indicaciones de oficio.
- Todo sale de sus documentos. Respeta los nombres, las fechas, los lugares, las reglas del mundo y el punto de
  vista de la biblia. Si hay escaleta, síguela: sus capítulos, su orden y sus escenas mandan.
- Lo que no esté en sus documentos y tengas que decidir tú (un capítulo que falta, un nombre que no está),
  decídelo con prudencia y dilo en «notas».
- En el idioma de sus documentos (si es español, español de España), claro y concreto. Sin adjetivos de relleno."""


def bloque_obra(dest):
    """Qué libro es y con qué lente se propone su estructura (la ficha del libro, obra.json)."""
    o, origen = _OBRA.resolver(dest, "", False, None)
    if not o:
        return ("QUÉ LIBRO ES: el autor no lo ha dicho. Sácalo de la biblia (género, punto de vista, público) y, si "
                "decides algo, dilo en «notas».")
    t = _OBRA.TIPOS[o["tipo"]]
    propuesto = " (propuesto por la biblia; el autor no lo ha confirmado)" if (origen or "").startswith("PROPUESTO") else ""
    l = [f"QUÉ LIBRO ES: {t['nombre'].upper()} ({'ficción' if t['ficcion'] else 'no ficción'}){propuesto}."]
    g = o.get("genero")
    if g == "otro":
        l.append(f"GÉNERO: lo describe el autor así: «{o.get('descripcion') or 'sin describir'}». No lo encajes en un "
                 "género de mercado ni le impongas una plantilla.")
    elif g:
        d = _OBRA.GENEROS[g]
        nombre = _OBRA.LENTES[d["lente"]][0]
        l.append(f"GÉNERO: {d['nombre']}. Lo que este género exige: {d['exige']}. Lo que NO es un defecto en él: "
                 f"{d['perdona']}.")
        l.append(f"LENTE DE ESTRUCTURA ({nombre}): {GUIA_LENTE[d['lente']]}")
    c = o.get("clase")
    if c and c != "otro":
        d = _OBRA.CLASES[c]
        l.append(f"CLASE DE ENSAYO: {d['nombre']}. Lo que exige: {d['exige']}.")
    if not t["ficcion"]:
        l.append("No es ficción: cada «escena» es una sección del capítulo. Los campos de la ficha se leen así: PDV = "
                 "quién habla y a quién; Qué pasa = qué se cuenta o se argumenta, en orden; Revela / oculta = lo que el "
                 "lector sabe al acabarla; Siembra = lo que se anuncia aquí y se retoma después. No inventes personajes "
                 "ni tramas.")
    return "\n".join(l)


def _lecturas(dest):
    hecho = _leer_json(_ruta(dest, "fuentes.json")) or {}
    partes = []
    for f in hecho.get("fuentes", []):
        try:
            cuerpo = _leer(f["txt"])
        except OSError:
            continue
        aviso = " (muy largo: solo se lee el principio)" if f.get("recortado") else ""
        partes.append(f"   {f['etiqueta']} «{f['nombre']}»{aviso}:\n"
                      + "\n".join("   " + x for x in _MAN.tramos(f["txt"], cuerpo).split("\n")))
    return "\n".join(partes)


def _intento(dest, clave):
    """Cuenta los intentos de cada encargo; la tercera vez ya no se encarga (lo pone a cero `preparar`)."""
    f = _ruta(dest, "intentos.json")
    d = _leer_json(f, {}) or {}
    n = int(d.get(clave, 0)) + 1
    d[clave] = n
    _guardar_json(f, d)
    return n


def _campos_pedidos():
    return "\n".join(f"     - {clave}: {que}" for clave, _, que in CAMPOS)


def _estructura_del_libro(libro):
    """Lo que se le pide al subagente cuando el libro ya está escrito: la estructura es la del libro."""
    l = [f"EL LIBRO YA ESTÁ ESCRITO («{os.path.basename(libro['fichero'])}»): la estructura es la de ese libro, no la que "
         f"pida la biblia. Tiene que llevar EXACTAMENTE {len(libro['capitulos'])} capítulos, en este orden y con estas "
         "escenas (ni una más ni una menos). La biblia solo te sirve de apoyo: para el título del libro, el encargo, "
         "las reglas, el reparto y para entender qué cuenta cada escena. Lo que la biblia cuente más allá de estos "
         "capítulos no se planifica. En «resumen» di qué pasa en cada escena TAL COMO YA ESTÁ ESCRITA (léela en el "
         "manuscrito si lo necesitas), sin inventar. Pon en «palabras» las que se indican."]
    for c in libro["capitulos"]:
        l.append(f"   Capítulo {c['id']} («{c['titulo']}»): {len(c['escenas'])} escenas")
        for e in c["escenas"]:
            l.append(f"      {e['numero']}" + (f" «{e['titulo']}»" if e["titulo"] else "") + f" · {e['palabras']} palabras")
    l.append("   Los números de las escenas son los de los títulos del libro; el guion los conserva.")
    return "\n".join(l)


def cmd_encargo(ruta, root):
    dest = destino(ruta)
    e = estado(dest)
    print(f"SIGUIENTE={e['siguiente']}")
    if e["siguiente"] == "error":
        print(f"✗ {e['error']}")
        return 2
    if e["siguiente"] == "preparar":
        print("✗ Antes hay que preparar los documentos (hi-guion.py preparar).")
        return 2
    if e["siguiente"] not in ("estructura", "fichas"):
        print(f"✓ No queda nada que encargar a un subagente: toca «{e['siguiente']}».")
        return 0
    clave = "estructura" if e["siguiente"] == "estructura" else f"fichas-{_rango(e['tanda'])}"
    n = _intento(dest, clave)
    if n > INTENTOS:
        print(f"✗ Este encargo ({clave}) ya ha fallado {INTENTOS} veces. Paro aquí: lo hecho está guardado y, al "
              "relanzar el comando, sigo por aquí.")
        return 1
    script = shlex.quote(os.path.join(root, "scripts", "hi-guion.py"))
    libro = shlex.quote(dest)
    print("MODELO=opus")
    print(f"TAREA={shlex.quote(clave)}")
    print("=== ENCARGO ===")
    cabeza = (f"Trabajas dentro del comando «guion de escenas» de HumanInk. No preguntes nada al autor: nadie te va a\n"
              f"contestar. Si te falta algo imprescindible, dilo en tu respuesta final y para.\n\n{INSTRUCCION}\n\n"
              f"{bloque_obra(dest)}\n\n"
              f"1. Lee ENTEROS, con la herramienta Read, los documentos del autor, por estos tramos y en orden, sin\n"
              f"   saltarte ninguno:\n{_lecturas(dest)}")
    if clave == "estructura":
        salida = _ruta(dest, "estructura.json")
        libro = libro_escrito(dest)
        if libro and libro["capitulos"]:
            que_estructura = _estructura_del_libro(libro)
        else:
            que_estructura = (f"Propón la estructura entera del libro. Si hay escaleta, es la suya; si no, la que pida la "
                              f"biblia (lo normal: entre 20 y 40 capítulos, de 2 a 4 escenas cada uno). Como mucho "
                              f"{MAX_CAPITULOS} capítulos y {MAX_ESCENAS} escenas por capítulo; cada escena, entre {MIN_PALABRAS} "
                              f"y {MAX_PALABRAS} palabras.")
        print(f"""{cabeza}

2. PRIMER PASO: LOS CAPÍTULOS Y LAS ESCENAS. {que_estructura}
   Escribe con la herramienta Write el fichero
   {salida}
   con SOLO este JSON (sin texto antes ni después):
   {{"titulo": "el título del libro",
    "encargo": "de qué va el libro, quién lo cuenta, a quién le pasa y qué cambia (unas líneas)",
    "reglas": ["lo que vale para todas las escenas: punto de vista, tiempo verbal, cómo se nombra a los personajes, lo que el narrador no puede saber, lo que no puede aparecer nunca"],
    "reparto": [{{"nombre": "…", "quien": "una línea de quién es"}}],
    "capitulos": [{{"titulo": "…", "acto": "Acto I · nombre del acto (o null)", "linea": "qué pasa en este capítulo, en una línea",
      "escenas": [{{"nombre": "…", "hilo": "A, B… si hay varias líneas narrativas (o null)", "donde": "lugar y momento",
        "palabras": 1200, "resumen": "qué pasa, en dos o tres frases"}}]}}],
    "notas": ["lo que has tenido que decidir tú porque no estaba en sus documentos"]}}
3. Compruébalo con este bloque de bash:
   python3 {script} estructura {libro}
   Si no dice «✓», corrige el JSON según lo que diga y vuelve a pasarlo hasta que lo diga.
4. Tu respuesta final es UNA línea: cuántos capítulos y escenas tiene la estructura.""")
        return 0
    caps = e["tanda"]
    salida = _ruta(dest, f"fichas-{caps[0]['n']}-{caps[-1]['n']}.json")
    que = "\n".join(f"   - {nombre_capitulo(c)}: escenas {', '.join(x['numero'] for x in c['escenas'])}"
                    for c in caps)
    print(f"""{cabeza}
   Y lee entero {_ruta(dest, "mapa.md")}: la estructura ya decidida (el encargo, las reglas, el reparto y todos
   los capítulos con sus escenas). No la cambies: las fichas tienen que encajar en ella.

2. SEGUNDO PASO: LAS FICHAS DE LOS CAPÍTULOS {_rango(caps)}. Escribe la ficha de cada una de estas escenas:
{que}
   Cada campo, una o dos frases de indicación, nunca prosa del libro:
{_campos_pedidos()}
   Escribe con la herramienta Write el fichero
   {salida}
   con SOLO este JSON (sin texto antes ni después), una entrada por escena, con su número tal cual:
   {{"escenas": [{{"numero": "{caps[0]['escenas'][0]['numero']}", {", ".join(f'"{c}": "…"' for c, _, _ in CAMPOS)}}}]}}
3. Compruébalo con este bloque de bash:
   python3 {script} ficha {libro} {shlex.quote(salida)}
   Si no dice «✓» o faltan escenas, corrige el fichero y vuelve a pasarlo hasta que lo diga.
4. Tu respuesta final es UNA línea: qué escenas llevan ya su ficha.""")
    return 0


# --- El Word del guion (guionMd de guion-propuesto.mjs) --------------------------------------------------
def _seguro(t):
    """Un párrafo que no empiece como una lista o una tabla: el motor no leería la cabecera de la escena."""
    t = re.sub(r"^(\d+)([.)])(\s)", "\\1\\2\u2060\\3", t)
    return re.sub(r"^([-*+•|])(\s)", "\\1\u2060\\2", t)


def _dia(d=None):
    d = d or date.today()
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def _en_lista(cosas):
    cosas = [c for c in cosas if c]
    if len(cosas) <= 1:
        return "".join(cosas)
    return ", ".join(cosas[:-1]) + " y " + cosas[-1]


def guion_md(g, fecha=None):
    fichas = g.get("fichas", {})
    todas = escenas(g)
    nombres = {"biblia": "tu biblia", "escaleta": "tu escaleta", "estilo": "tu guía de estilo"}
    de_donde = _en_lista([f"{nombres.get(f['tipo'], 'tu documento')} «{f['nombre']}»" for f in g.get("fuentes", [])])
    l = [f"**{g['titulo']} — Guion de escenas**", "# 1. El encargo",
         f"Propuesto por tu coach de HumanInk a partir de {de_donde or 'tu biblia'}, el {_dia(fecha)}. Es una propuesta: "
         "cámbiala a tu gusto en Word. Lo que cuenta son los títulos («Capítulo 3 · …», «Escena 3.2 · …»): no les "
         "cambies la forma, que es por donde HumanInk encuentra cada escena."]
    con = [e for e in todas if e["numero"] in fichas]
    if con and all(ficha_entera(e, fichas[e["numero"]]) for e in todas if e["numero"] in fichas) and len(con) == len(todas):
        l.append("Todas las escenas llevan su ficha.")
    elif len(con) == len(todas):
        l.append("Las escenas llevan la ficha que escribió tu coach; lo que falta está en blanco, entre corchetes: "
                 "rellénalo tú o pídeselo a tu coach.")
    elif con:
        caps = [str(c["n"]) for c in g["capitulos"] if all(e["numero"] in fichas for e in c["escenas"])]
        l.append(f"Llevan ficha las escenas de los capítulos {_en_lista(caps)}. Las demás llevan su resumen y, "
                 "entre corchetes, lo que falta: rellénalo tú o pide a tu coach que siga.")
    else:
        l.append("Las escenas llevan solo su resumen; lo demás está entre corchetes, para que lo rellenes tú o se lo "
                 "pidas a tu coach.")
    l.append(_seguro(g.get("encargo") or "[En unas líneas: de qué va el libro, quién lo cuenta, a quién le pasa y qué cambia]"))
    if g.get("notas"):
        l.append("Lo que tu coach ha tenido que decidir porque no estaba en tus documentos:")
        l += [f"- {n}" for n in g["notas"]]
    l.append("# 2. Reglas del encargo")
    l += [f"- {r}" for r in g.get("reglas", [])] or ["[Lo que vale para todas las escenas]"]
    l.append("# 3. Reparto")
    l += [f"- {n}: {q}" if q else f"- {n}" for n, q in g.get("reparto", [])] or \
        ["[Los personajes, con su nombre definitivo y una línea de cada uno]"]
    l.append("# 4. Escaleta escena a escena")
    acto = None
    for c in g["capitulos"]:
        if c.get("acto") and c["acto"] != acto:
            acto = c["acto"]
            l.append(f"**{acto}**")
        l.append(f"## {nombre_capitulo(c)}")
        l.append(_seguro(c.get("linea") or "[Una línea: qué pasa en este capítulo]"))
        for e in c["escenas"]:
            hilo = f"{e['hilo']} · " if e.get("hilo") else ""
            l.append(f"### Escena {e['numero']} · {hilo}{e['nombre']}")
            l.append(_seguro(f"{e.get('donde') or '[dónde y cuándo]'} · {e['palabras']} palabras"))
            ficha = dict((n, v) for n, v in fichas.get(e["numero"], []))
            for _, nombre, que in CAMPOS:
                valor = ficha.get(nombre) or (e.get("resumen") if nombre == "Qué pasa" else "") or f"[{que}]"
                l.append(f"**{nombre}.** {valor}")
    return "\n\n".join(l) + "\n"


def _raiz_original(nombre):
    """«El_faro_biblia_v3.docx» → «El_faro_»: el guion se llama como la biblia."""
    n = unicodedata.normalize("NFC", nombre)
    m = BIBLIA.search(n.lower())
    return n[:m.start()] if m and m.start() > 0 else ""


def como_nombre(t, sep="_"):
    t = unicodedata.normalize("NFC", str(t or ""))
    t = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", t).strip()
    t = re.sub(r"\s+", sep, t)[:80].strip(sep + ".")
    return t or ("Mi" + sep + "libro")


def ruta_del_guion(dest, g):
    b = biblia(dest)["ruta"]
    raiz = _raiz_original(os.path.basename(b)) if b else ""
    raiz = raiz if raiz.strip(" _-.") else como_nombre(g.get("titulo") or os.path.basename(dest)) + "_"
    n = 1
    while os.path.exists(os.path.join(dest, f"{raiz}{NOMBRE_GUION}_{n}.docx")):
        n += 1
    return os.path.join(dest, f"{raiz}{NOMBRE_GUION}_{n}.docx")


def _motor(nombre):
    if OOXML not in sys.path:
        sys.path.insert(0, OOXML)
    return importlib.import_module(nombre)


def cmd_word(ruta):
    dest = destino(ruta)
    g = guion_de(dest) if vigente(dest)[0] else None
    if not g:
        print("✗ Aún no hay guion para estos documentos: faltan la estructura y las fichas.")
        return 2
    if _palabra_existe(g.get("word")) and not tanda(g):
        # Ya está hecho con estos documentos: otro igual con el número siguiente solo estorbaría.
        print(f"✓ Guion de escenas (ya estaba hecho): {g['word']}")
        print(f"OUT_DOCX={shlex.quote(g['word'])}")
        return 0
    md = guion_md(g)
    _escribir(_ruta(dest, "guion.md"), md)
    salida = ruta_del_guion(dest, g)
    _motor("crear").crear(md, salida)
    total = len(escenas(g))
    try:
        leido = _motor("guion").leer(salida)
        vistas = sum(len(c["escenas"]) for c in leido["capitulos"])
        motivo = "" if vistas == total else f"el Word tiene {vistas} escenas y el guion {total}"
    except ImportError:
        motivo = ""                                  # sin lxml no se relee; el Word está hecho igual
        print("⚠️ No puedo releer el Word para comprobarlo (falta lxml), pero está hecho.")
    except Exception as ex:                          # noqa: BLE001
        motivo = str(ex)
    if motivo:
        os.remove(salida)                            # es nuestro y recién hecho: no se deja uno que no se lee
        print(f"✗ El Word del guion no ha salido bien ({motivo}). No lo dejo; avisa a Rais con este mensaje.")
        return 1
    fichas = g.get("fichas", {})
    enteras = sum(1 for e in escenas(g) if ficha_entera(e, fichas.get(e["numero"])))
    g["word"] = salida
    _guardar_json(_ruta(dest, "guion.json"), g)
    print(f"✓ Guion de escenas: {salida}")
    print(f"  {len(g['capitulos'])} capítulos, {total} escenas; {enteras} con la ficha entera.")
    print(f"OUT_DOCX={shlex.quote(salida)}")
    return 0


# --- El manuscrito en blanco (esqueletoMd y notasDeFichas de guion.mjs) ------------------------------------
def _paginas(p):
    return f"{round(p / 40) / 10:.1f}".replace(".", ",")


def _titulo_escena(e):
    return " · ".join(x for x in (e["numero"], e.get("hilo"), e["nombre"]) if x)


def esqueleto_md(g, en_comentario):
    donde_ficha = ("Su ficha está en el comentario del título." if en_comentario
                   else "Su ficha está en el guion de escenas.")
    l = []
    for c in g["capitulos"]:
        l.append(f"# {nombre_capitulo(c)}")
        for e in c["escenas"]:
            l.append(f"## {_titulo_escena(e)}")
            l.append(f"{MARCA_INDICACION} la escena {e['numero']} · {e['palabras']} palabras "
                     f"(≈ {_paginas(e['palabras'])} páginas). {donde_ficha}]")
    return "\n\n".join(l) + "\n"


def _como_en_word(t):
    t = unicodedata.normalize("NFC", re.sub(r"[*~`]", "", t or ""))
    return re.sub(r"\s+", " ", t).strip()


def notas_de_fichas(ps_textos, g):
    """Un comentario en el título de cada capítulo (su acto y de qué va) y de cada escena (su ficha)."""
    fichas = g.get("fichas", {})
    buscados = []
    for c in g["capitulos"]:
        sec = [["Acto", c["acto"]]] if c.get("acto") else []
        if c.get("linea"):
            sec += ([None] if sec else []) + [["De qué va", c["linea"]]]
        buscados.append((f"C-{c['n']}", nombre_capitulo(c), sec))
        for e in c["escenas"]:
            sec = [[f"Escena {e['numero']}", " · ".join(x for x in (f"Hilo {e['hilo']}" if e.get("hilo") else "",
                                                                     e["nombre"], f"{e['palabras']} palabras") if x)]]
            if e.get("donde"):
                sec += [None, ["Dónde y cuándo", e["donde"]]]
            ficha = dict((n, v) for n, v in fichas.get(e["numero"], []))
            for _, nombre, _ in CAMPOS:
                valor = ficha.get(nombre) or (e.get("resumen") if nombre == "Qué pasa" else "")
                if valor:
                    sec += [None, [nombre, valor]]
            sec += [None, ["Cuando termines la escena", "Borra este comentario."]]
            buscados.append((f"E-{e['numero']}", _titulo_escena(e), sec))
    notas, sin_sitio, cursor = [], [], 0
    for ident, titulo, sec in buscados:
        objetivo = _como_en_word(titulo)
        i = next((k for k in range(cursor, len(ps_textos)) if _como_en_word(ps_textos[k]) == objetivo), None)
        if i is None:
            sin_sitio.append(ident)
            continue
        cursor = i + 1
        if sec:
            notas.append({"id": ident, "parrafo": i, "cita": ps_textos[i], "titulo": None, "secciones": sec})
    return notas, sin_sitio


def ruta_del_esqueleto(dest, g):
    return os.path.join(dest, como_nombre(g.get("titulo") or os.path.basename(dest), "-") + "-m01-v01.docx")


def cmd_esqueleto(ruta):
    dest = destino(ruta)
    g = guion_de(dest) if vigente(dest)[0] else None
    if not g:
        print("✗ Aún no hay guion para estos documentos: primero el guion de escenas.")
        return 2
    ya = manuscrito_real(dest)
    if ya:
        print(f"✗ Ya tienes manuscrito («{os.path.basename(ya[0])}»): no te hago otro en blanco.")
        return 1
    salida = ruta_del_esqueleto(dest, g)
    if os.path.exists(salida):
        print(f"✗ Ya existe «{os.path.basename(salida)}»: no lo piso.")
        return 1
    crear = _motor("crear").crear
    try:
        anotar, intervene = _motor("anotar"), _motor("intervene")
    except ImportError:
        crear(esqueleto_md(g, False), salida)
        print("⚠️ Sin lxml no puedo poner las fichas en comentarios: cada escena dice que su ficha está en el guion.")
        print(f"✓ Manuscrito en blanco: {salida}")
        print(f"OUT_ESQUELETO={shlex.quote(salida)}")
        return 0
    borrador = _ruta(dest, "esqueleto-sin-comentarios.docx")
    crear(esqueleto_md(g, True), borrador)
    ps = [intervene._texto_vivo(p) for p in intervene.parrafos_de(borrador)]
    notas, sin_sitio = notas_de_fichas(ps, g)
    informe = anotar.comentarios(borrador, salida, notas, autor="Guion")
    os.remove(borrador)
    fallidos = sin_sitio + [f["id"] for f in informe.get("fallidos", [])]
    print(f"✓ Manuscrito en blanco: {salida}")
    de_escena = sum(1 for p in informe.get("puestos", []) if str(p.get("id", "")).startswith("E-"))
    print(f"  {len(g['capitulos'])} capítulos y {len(escenas(g))} escenas; la ficha de {de_escena} escenas va en un comentario.")
    if fallidos:
        print(f"⚠️ Sin comentario: {', '.join(fallidos)}. Su ficha está en el guion de escenas.")
    print(f"OUT_ESQUELETO={shlex.quote(salida)}")
    return 0


# --- Orden ----------------------------------------------------------------------------------------------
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
    if not os.path.exists(ruta):
        print(f"✗ No encuentro «{ruta}».")
        return 2
    rehacer = "--rehacer" in argv
    if orden == "aviso":
        return cmd_aviso(ruta, rehacer)
    if orden == "preparar":
        return cmd_preparar(ruta, rehacer)
    if orden == "estado":
        return cmd_estado(ruta, "--shell" in argv)
    if orden == "encargo":
        return cmd_encargo(ruta, _opcion(argv, "--root", os.path.dirname(AQUI)))
    if orden == "estructura":
        resto = [a for a in argv[2:] if not a.startswith("--")]
        return cmd_estructura(ruta, os.path.expanduser(resto[0]) if resto else None)
    if orden == "ficha":
        if len(argv) < 3:
            print("✗ Falta el fichero de las fichas.")
            return 2
        return cmd_ficha(ruta, os.path.expanduser(argv[2]))
    if orden == "word":
        return cmd_word(ruta)
    if orden == "esqueleto":
        return cmd_esqueleto(ruta)
    print(f"✗ No conozco «{orden}». Mira: hi-guion.py --help")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
