#!/usr/bin/env python3
"""Verificar escena: la escena que ha escrito el autor, contra su ficha del guion y contra la biblia (28-nov-2026).

Rais: «vas escribiendo la escena, la verificas contra el guion y contra la Biblia». Es la verificación de
Writing Coach (humanink-word/companion/verificacion.mjs, comprobaciones.mjs y cambios.mjs), traída al plugin:

- Se comprueba, no se escribe: ni una frase del libro. Lo que falta se dice en abstracto, con los datos
  de la biblia tal cual; lo único que puede ir al texto son cortes, erratas y datos equivocados, y solo si
  el autor dice que sí, como cambios marcados en un Word NUEVO (el suyo no se toca).
- Cada campo de la ficha se parte en comprobaciones concretas (la «lista»), que se guarda y es fija: la
  segunda vez que verificas la misma escena se contestan las mismas, y lo ya probado no se vuelve a pagar.
- Las citas se comprueban aquí: una cita que no está tal cual en la escena no prueba nada.
- Nunca se pisa nada: la verificación es un Word nuevo en «HumanInk/», y los cambios, la versión siguiente
  de tu manuscrito.

    hi-escena.py preparar  <libro|manuscrito> [3.2] [--rehacer]   qué escena, contra qué ficha, y lo que cuesta
    hi-escena.py encargo   <libro|manuscrito> [3.2] --root <ROOT> el encargo exacto del subagente
    hi-escena.py comprobar <libro|manuscrito> [3.2]               comprueba la respuesta que escribió el subagente
    hi-escena.py cerrar    <libro|manuscrito> [3.2] [--cambios]   el veredicto, el Word de la verificación y el resumen
                                                                  (con --cambios, el resumen dice que los marcará ahora)
    hi-escena.py cambios   <libro|manuscrito> [3.2]               (con el sí del autor) los cambios propuestos, marcados,
                                                                  en la versión siguiente de su manuscrito

Sin número de escena, `preparar` coge la última que has escrito (y lo dice: ELEGIDA=1), y las demás órdenes
siguen con la que preparó.
"""
import contextlib
import glob
import hashlib
import importlib.util
import io
import json
import math
import os
import re
import shlex
import subprocess
import sys
import unicodedata
from collections import Counter
from datetime import datetime

for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")

AQUI = os.path.dirname(os.path.abspath(__file__))
OOXML = os.path.join(AQUI, "ooxml")


def _modulo(nombre, fichero):
    spec = importlib.util.spec_from_file_location(nombre, os.path.join(AQUI, fichero))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


_GUION = _modulo("hi_guion", "hi-guion.py")
_MAN = _GUION._MAN


def _motor(nombre):
    if OOXML not in sys.path:
        sys.path.insert(0, OOXML)
    return importlib.import_module(nombre)


V_INSTRUCCION = 1          # si cambia la instrucción, una verificación vieja ya no vale como «hecha»
MAX_INDICACIONES = 5
MINIMO_PALABRAS = 40       # menos que esto no es una escena que se pueda comprobar
TOPE_BIBLIA = 120000       # letras de la biblia que se leen; lo demás se dice que no se leyó
TOPE_CITA = 60
INTENTOS = 2               # un encargo que falla dos veces para el comando
ACEPTAR_DESDE = 3          # a la tercera comprobación, la respuesta vale con avisos
# El gasto de una verificación, medido en la UAT de la 2.4.0 (2-dic-2026, libro DMVM, Opus, biblia de 1.163
# palabras, una escena de 584): 302.765 tokens en 249 s = agente 152.498 + subagente 150.267. La estimación de antes
# (lo leído × 1,4 + 6.000, unos 11.000) quedaba unas 27 veces por debajo: lo que pesa es lo que cuesta arrancar
# el subagente (herramientas y contexto), que no depende de lo que lea.
TOKENS_AGENTE = 152500
TOKENS_SUBAGENTE = 147000      # sin su lectura: el 150.267 medido menos lo que leyó (≈3.300)
SEGUNDOS_MEDIDOS = 249
TOKENS_ALTO = 400000           # lo normal ronda los 300.000; el aviso de «¿la verifico?» salta con una biblia o una escena muy largas


def coste(palabras_leidas):
    """→ (tokens, minutos) de una verificación que lee tantas palabras (biblia + reglas + ficha + escena)."""
    tokens = TOKENS_AGENTE + TOKENS_SUBAGENTE + palabras_leidas * 1.4
    minutos = SEGUNDOS_MEDIDOS / 60 + palabras_leidas / 3000      # lo medido, y un poco más por cada 3.000 palabras
    return tokens, minutos
FIRMA = "HumanInk · verificación"
MARCA_INDICACION = _GUION.MARCA_INDICACION
NOMBRE_GUION = _GUION.NOMBRE_GUION


# --- Texto ---------------------------------------------------------------------------------------------
def plano(s):
    t = unicodedata.normalize("NFC", s if isinstance(s, str) else ("" if s is None else str(s)))
    return re.sub(r"\s+", " ", t).strip()


def cuenta(s):
    """Trozos separados por espacios: para decidir si una línea es corta (un título) o una frase. Las palabras que
    ve el autor salen de `palabras`, el recuento común."""
    return len(re.findall(r"\S+", plano(s)))


_RECUENTO = []


def palabras(s):
    """Las palabras de un texto con el recuento común de HumanInk (`hi-recuento.py`): las cifras que ve el autor."""
    if not _RECUENTO:
        _RECUENTO.append(_modulo("hi_recuento", "hi-recuento.py"))
    return _RECUENTO[0].palabras(s)


def sin_acentos(s):
    t = unicodedata.normalize("NFD", plano(s).lower())
    return "".join(c for c in t if not unicodedata.combining(c))


# Las comillas y los apóstrofos se comparan como uno solo: el modelo copia «» como "" y ’ como '.
_IGUALES = str.maketrans({"«": '"', "»": '"', "“": '"', "”": '"', "„": '"', "‘": "'", "’": "'", "‚": "'"})


def _comparable(s):
    return plano(s).translate(_IGUALES)


COMILLAS = re.compile(r"^[\s«»“”\"'‘’]+|[\s«»“”\"'‘’]+$")
ELIPSIS = re.compile(r"\s*(?:\[\s*(?:…|\.\.\.)\s*\]|\(\s*(?:…|\.\.\.)\s*\)|…|\.\.\.)\s*")


def esta_en(cita, texto):
    """La cita está en el texto tal cual (con «[…]» para saltarse un trozo, en orden)."""
    c = COMILLAS.sub("", plano(cita))
    t = _comparable(texto)
    desde, alguno = 0, False
    for trozo in ELIPSIS.split(c):
        trozo = _comparable(COMILLAS.sub("", trozo))
        if not trozo:
            continue
        k = t.find(trozo, desde)
        if k < 0:
            return False
        desde, alguno = k + len(trozo), True
    return alguno


ENTRE_COMILLAS = re.compile(r"«([^«»]{1,600})»|“([^“”]{1,600})”|\"([^\"]{1,600})\"")
FRASE = 4


def sin_frases_nuevas(texto, fuentes):
    """Una frase entre comillas que no está en la escena ni en los documentos la ha escrito el modelo: fuera."""
    quitadas = [0]

    def cambia(m):
        dentro = next(g for g in m.groups() if g is not None)
        if cuenta(dentro) < FRASE or any(esta_en(dentro, f) for f in fuentes):
            return m.group(0)
        quitadas[0] += 1
        return "«…»"
    return ENTRE_COMILLAS.sub(cambia, texto), quitadas[0]


def palabras_de(s):
    return re.findall(r"[^\W_]+", plano(s).lower())


def letras(s):
    return [sin_acentos(p) for p in palabras_de(s)]


def contiene(texto, trozo):
    """Las palabras del trozo, seguidas y en orden, en el texto (sin mirar tildes, mayúsculas ni puntuación)."""
    a, b = letras(texto), letras(trozo)
    n = len(b)
    return bool(n) and any(a[i:i + n] == b for i in range(len(a) - n + 1))


def _sha_texto(t):
    return hashlib.sha256(t.encode("utf-8")).hexdigest()


# --- Ficheros ------------------------------------------------------------------------------------------
_leer, _leer_json, _escribir, _guardar_json, _sha = (_GUION._leer, _GUION._leer_json, _GUION._escribir,
                                                     _GUION._guardar_json, _GUION._sha)


def destino(ruta):
    return _GUION.destino(ruta)


def trabajo(dest):
    return os.path.join(dest, ".humanink", "escenas")


def en_curso(dest, numero):
    return os.path.join(trabajo(dest), "en-curso", numero)


def _crear_sin_pisar(f, texto):
    """Escribe un fichero que no existía; si ya existe, no lo toca y devuelve False."""
    os.makedirs(os.path.dirname(f), exist_ok=True)
    try:
        with open(f, "x", encoding="utf-8") as h:
            h.write(texto)
        return True
    except FileExistsError:
        return False


def _intento(carpeta, clave):
    f = os.path.join(carpeta, "intentos.json")
    d = _leer_json(f, {}) or {}
    n = int(d.get(clave, 0)) + 1
    d[clave] = n
    _guardar_json(f, d)
    return n


# --- El guion ------------------------------------------------------------------------------------------
def _numero_guion(ruta):
    m = re.search(rf"{NOMBRE_GUION}_(\d+)\.docx$", os.path.basename(ruta), re.I)
    return int(m.group(1)) if m else 0


def ruta_del_guion(dest):
    """El último guion de escenas de HumanInk (el número más alto); si no hay, un Word con «guion» en el nombre."""
    hechos = _GUION.guiones_hechos(dest)
    if hechos:
        return max(hechos, key=lambda f: (_numero_guion(f), os.path.getmtime(f)))
    otros = [f for d in (dest, os.path.join(dest, "HumanInk")) for f in glob.glob(os.path.join(glob.escape(d), "*.docx"))
             if re.search(r"gui[oó]n", unicodedata.normalize("NFC", os.path.basename(f)), re.I)
             and not re.search(r"informe|verificaci[oó]n|^~\$", os.path.basename(f), re.I)]
    return max(otros, key=os.path.getmtime) if otros else None


def _guion_de_json(g):
    """El guion.json del comando «guion de escenas» con la forma que da el motor al leer el Word."""
    secciones = []
    if g.get("encargo"):
        secciones.append({"titulo": "1. El encargo", "bloques": [["p", g["encargo"]]]})
    if g.get("reglas"):
        secciones.append({"titulo": "2. Reglas del encargo", "bloques": [["li", r] for r in g["reglas"]]})
    if g.get("reparto"):
        secciones.append({"titulo": "3. Reparto",
                          "bloques": [["li", f"{n}: {q}" if q else n] for n, q in g["reparto"]]})
    fichas = g.get("fichas", {})
    caps = []
    for c in g.get("capitulos", []):
        escs = []
        for e in c["escenas"]:
            f = dict((n, v) for n, v in fichas.get(e["numero"], []))
            campos = []
            for _, nombre, _ in _GUION.CAMPOS:
                v = f.get(nombre) or (e.get("resumen") if nombre == "Qué pasa" else "")
                if v:
                    campos.append([nombre, v])
            escs.append({"numero": e["numero"], "hilo": e.get("hilo"), "pieza": e.get("nombre") or "",
                         "cabecera": " · ".join(x for x in (e.get("donde"), f"{e.get('palabras')} palabras"
                                                            if e.get("palabras") else "") if x),
                         "palabras": e.get("palabras"), "campos": campos})
        nombre = f"Capítulo {c['n']} · {c['titulo']}" if str(c["n"]).isdigit() else str(c["titulo"])   # un prólogo, sin número
        caps.append({"n": c["n"], "titulo": nombre, "acto": c.get("acto"),
                     "linea": c.get("linea") or "", "escenas": escs})
    return {"titulo": g.get("titulo"), "secciones": secciones, "capitulos": caps}


def leer_guion(dest):
    """→ (guion, de_donde, aviso, error). El Word manda: es donde el autor cambia sus fichas."""
    ruta = ruta_del_guion(dest)
    respaldo = _GUION.guion_de(dest)
    if ruta:
        try:
            return _motor("guion").leer(ruta), os.path.basename(ruta), "", None
        except ImportError:
            if respaldo:
                return (_guion_de_json(respaldo), os.path.basename(ruta),
                        "⚠️ No puedo leer el Word del guion (falta lxml): uso las fichas tal como las propuso tu coach. "
                        "Si las cambiaste en Word, esos cambios no los veo.", None)
            return None, None, "", ("No puedo leer el Word del guion en este ordenador (falta el módulo lxml). "
                                    "Avisa a Rais con este mensaje.")
        except Exception as ex:                      # noqa: BLE001
            return None, None, "", f"No entiendo tu guion «{os.path.basename(ruta)}»: {ex}"
    if respaldo:
        return _guion_de_json(respaldo), "el guion de escenas de HumanInk", "", None
    return None, None, "", ("No encuentro el guion de escenas en la carpeta del libro. Hazlo primero con "
                            "/humanink:guion-escenas, o deja aquí tu guion en Word («… guion de escenas … .docx»).")


def ficha_de(g, numero):
    for c in g["capitulos"]:
        for i, e in enumerate(c["escenas"]):
            if e["numero"] == numero:
                return dict(e, capitulo={"n": c["n"], "titulo": c["titulo"], "acto": c.get("acto"),
                                         "linea": c.get("linea") or "", "escenas": len(c["escenas"]), "orden": i + 1})
    return None


def titulo_de_ficha(f):
    return " · ".join(x for x in (f["numero"], f.get("hilo"), f.get("pieza")) if x)


def nombre_en_titulo(titulo):
    """Lo que un título del libro dice además del número: «Escena 1.1 — La tormenta» → «La tormenta»."""
    t = re.sub(r"^\s*(escena\s+)?\d{1,3}\.\d{1,2}\s*[·|:.\-—–―/]*\s*", "", plano(titulo), flags=re.I)
    return t.strip()


def _claves(s):
    return {w for w in re.findall(r"[a-z0-9ñ]+", sin_acentos(s)) if len(w) > 2}


def titulo_distinto(titulo_libro, ficha):
    """True si el título que el autor puso en el libro y el de la ficha del guion no comparten ninguna palabra: lo
    normal es que sea otra escena con el mismo número (el guion y el libro se han separado). Sin nombre en
    alguno de los dos, no hay nada que comparar."""
    libro, guion = _claves(nombre_en_titulo(titulo_libro)), _claves(ficha.get("pieza") or "")
    # El hilo («A») no es palabra de título: se quita del lado del libro si va solo entre separadores.
    return bool(libro and guion and not (libro & guion))


def ficha_como_texto(f):
    cap = f.get("capitulo") or {}
    lineas = [f"ESCENA {titulo_de_ficha(f)}", f.get("cabecera") or None,
              " · ".join(x for x in (cap.get("titulo"), cap.get("acto")) if x) or None, cap.get("linea") or None, ""]
    lineas += [f"{n}: {v}" if n else v for n, v in f.get("campos", [])]
    return "\n".join(x for x in lineas if x is not None)


def reglas_del_guion(g):
    """Las secciones generales del guion (el encargo, las reglas, el reparto), como texto."""
    partes = []
    for s in g.get("secciones", []):
        l = [f"## {s['titulo']}"]
        for b in s.get("bloques", []):
            if b[0] == "h":
                l.append("\n" + "#" * min(6, (b[1] if len(b) > 2 and isinstance(b[1], int) else 2) + 1)
                         + f" {b[-1] if len(b) > 2 else b[1]}")
            elif b[0] == "li":
                l.append(f"- {b[1]}")
            elif b[0] == "tabla":
                l += ["| " + " | ".join(str(x) for x in fila) + " |" for fila in b[1]]
            else:
                l.append(str(b[1]))
        partes.append("\n".join(l))
    return "\n\n".join(partes)


# --- El manuscrito -------------------------------------------------------------------------------------
# El título de escena: «3.2 · …» o el número solo; con la palabra «Escena» delante valen además la raya, el
# guion, los dos puntos, el punto y las barras («ESCENA 3.2 — …»). Sin esa palabra no: «14.30 — …» es una hora.
# Un intervalo («Escena 2.1 - 2.4», sin nada detrás del segundo número) no es un título; «Escena 2.1 — 6.30 h.
# El faro» sí. El mismo patrón que NUMERO_ESCENA en hi-mapa-escenas.py.
NUMERO = re.compile(r"^\s*(escena\s+)?(\d{1,3})\.(\d{1,2})\s*(?:·|$|(?(1)(?:[|:]|\.(?!\d)|[-—–―/](?!\s*(?:escena\s+)?\d{1,3}\.\d{1,2}\s*(?:$|[,;:)]|\.\s*$)))|(?!)))", re.I)
ES_CAPITULO = re.compile(r"^cap[ií]tulo\s+\d+", re.I)


def numero_de_titulo(t):
    m = NUMERO.match(t or "")
    return f"{int(m.group(2))}.{int(m.group(3))}" if m else None


def numero_pedido(texto):
    m = re.search(r"(?<![\d.])(\d{1,3})\.(\d{1,2})(?![\d.])", texto or "")
    return f"{int(m.group(1))}.{int(m.group(2))}" if m else None


def _hay_lxml():
    return importlib.util.find_spec("lxml") is not None


# Una línea de un índice repite el título sin serlo: lleva un estilo de índice, un campo de Word (TOC, PAGEREF)
# o, hecha a mano, la página detrás de un tabulador o de puntos.
ESTILO_INDICE = re.compile(r"^(?:toc|tdc|tm|sommario|verzeichnis|sum[aá]?rio|contents|[íi]ndice)\s*\d$", re.I)
CAMPO_INDICE = re.compile(r"\b(?:TOC|PAGEREF)\b", re.I)
PALABRAS_DE_COLA = 400      # tras dos líneas de página seguidas, menos texto que esto es la cola de un índice (una biografía)
PAGINA_FINAL = re.compile(r"(?:\t|\.{4,}|…{2,}|(?:\.\s){4,})\s*\d{1,4}\s*$")
CABECERA_INDICE = re.compile(r"^(?:índice|indice|contenidos?|sumario|tabla de contenidos?|índex|index|sumari|contents|"
                             r"table of contents)\s*:?$", re.I)
# «Escena 3.2 El puerto»: parece un título, pero NUMERO no lo reconoce. «Escena 2.1 - 2.4» es un intervalo.
TITULO_RARO = re.compile(r"^\s*escena\s+(\d{1,3})\.(\d{1,2})(?!\.?\d)", re.I)
# «1.2 — Dos» o «1.2 —» sin la palabra «Escena»: NUMERO no lo reconoce (podría ser una hora), pero con una raya y
# letras detrás se parece demasiado a un título para pasarlo en silencio.
RARO_SIN_ESCENA = re.compile(r"^\s*(\d{1,3})\.(\d{1,2})(?!\d)\s*[-—–―]\s*(?=[^\W\d_]|$)")
# «Escena 1,2 — Dos», «Escena nº 1.2», «— Escena 1.2 —», ««Escena 1.2»», «* Escena 1.2» o con un espacio invisible delante:
# es la misma intención de título escrita de otra forma, y NUMERO tampoco la reconoce.
# El adorno es lo que se pone para destacar: asteriscos, almohadillas, comillas, o una raya con un espacio detrás. Un paréntesis,
# un corchete, «¿», «¡» o una raya pegada a la letra («—Escena 3.2, toma uno —gritó…», un diálogo) no lo son: son una nota o prosa.
ADORNO = r"^[\s\u00ad\u200b-\u200f\u2060\ufeff]*(?:(?:[*_#~=•·«»\"“”‘’']{1,4}|[-–—―]{1,2}(?=\s))\s*){0,2}"
ESCENA_VARIANTE = re.compile(ADORNO + r"escena\s*(?:n[º°o]\.?\s*)?(\d{1,3})[.,](\d{1,2})(?![.,]?\d)", re.I)
# Una línea con estilo de título («## —Escena 1.2—», «## ► Escena 1.2 — Dos») la puso el autor para ser título: ahí vale cualquier
# cosa delante de «Escena». La lista cerrada de arriba es para el texto corriente, donde una nota o un diálogo no son un título.
ESCENA_CON_ESTILO = re.compile(r"^[\W_]{0,16}escena\s*(?:n[º°o]\.?\s*)?(\d{1,3})[.,](\d{1,2})(?![.,]?\d)", re.I)
INVISIBLES = re.compile("[\u00ad\u200b-\u200f\u2060\ufeff]")
_ADORNO = re.compile(ADORNO)
INTERVALO = re.compile(r"^\s*escena\s+(\d{1,3})\.\d{1,2}\s*[-—–―/]\s*(?:escena\s+)?\1\.\d{1,2}(?!\d)", re.I)
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _linea_xml(p):
    """→ (texto con sus tabuladores, instrucciones de campo) de un <w:p>. El listado del motor no da ninguno."""
    crudo, campos = [], []
    for n in p.iter():
        if n.tag == _W + "t":
            crudo.append(n.text or "")
        elif n.tag in (_W + "tab", _W + "ptab") and n.getparent().tag == _W + "r":
            crudo.append("\t")
        elif n.tag == _W + "instrText":
            campos.append(n.text or "")
        elif n.tag == _W + "fldSimple":
            campos.append(f" {n.get(_W + 'instr') or ''} ")
    return "".join(crudo), "".join(campos)


def parrafos_de(f):
    """→ (párrafos [{i, texto, huella, nivel…}], con_motor). Con lxml, el listado del motor (índice y huella
    para poner cambios); sin él, el texto plano por párrafos, que solo sirve para leer."""
    if f.lower().endswith(".docx") and _hay_lxml():
        motor = _motor("intervene")
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            motor.listar(f, 0, None, como_json=True)
        d = json.loads(salida.getvalue())
        xml = motor.parrafos_de(f)
        ps = []
        for p in d["parrafos"]:
            crudo, campos = _linea_xml(xml[p["i"]])
            ps.append({"i": p["i"], "texto": p["texto"], "huella": p.get("huella"), "nivel": p.get("nivel"),
                       "estilo": p.get("estilo"), "crudo": crudo, "campo": bool(CAMPO_INDICE.search(campos))})
        return ps, True
    texto = _MAN.texto(f)
    return [{"i": None, "texto": t, "huella": None, "nivel": None}
            for t in re.split(r"\n\s*\n|\n", texto) if t.strip()], False


PROSA_TRAS_NUMERO = re.compile(r"^\s*(?:(?i:escena)\s+)?\d{1,3}[.,]\d{1,2}\s*[-—–―:.·|]?\s*[a-záéíóúüñ]")


def _escena_con_adorno(t, estilo=False):
    """El «Escena N.M» del principio de la línea con algo delante: con la lista cerrada de adornos y, si la línea tiene estilo
    de título, con cualquiera (se prueban las dos: la cerrada admite más símbolos seguidos, la abierta admite cualquiera)."""
    return ESCENA_VARIANTE.match(t) or (ESCENA_CON_ESTILO.match(t) if estilo else None)


def _titulo_raro(t, estilo=False):
    m = TITULO_RARO.match(t) or _escena_con_adorno(t, estilo) or RARO_SIN_ESCENA.match(t)
    sin_adorno = _ADORNO.sub("", re.sub(r"^[\W_]{0,16}", "", t) if estilo else t)
    if not m or numero_de_titulo(t) or INTERVALO.match(sin_adorno):
        return None
    if m.re is RARO_SIN_ESCENA and not estilo and (m.group(1)[0] == "0" or (len(m.group(2)) == 2 and m.group(2)[0] == "0")):
        return None                                  # «12.05», «3.04»: una fecha o una hora (con estilo de título, no: lo puso el autor)
    if cuenta(t) > 14 and PROSA_TRAS_NUMERO.match(sin_adorno):    # «Escena 1.2 de aquel verano fue…»: una frase, no un título
        return None
    return f"{int(m.group(1))}.{int(m.group(2))}"


def _cita(t, n=12):
    """Las primeras palabras de una línea: un título pegado al texto no vuelca el párrafo entero en un aviso."""
    ps = t.split()
    return t if len(ps) <= n else " ".join(ps[:n]) + "…"


def _arreglo(n, t=""):
    """Cómo escribir el título de la escena n para que se reconozca. Si la línea ya empieza por «Escena» con algo delante,
    el consejo es quitarlo: no se le pide al autor que escriba lo que ya tiene."""
    if _adorno_delante(t):
        return f"quita lo que hay delante de «Escena» y escribe «Escena {n} — Título», o pon «·» detrás del número («{n} · Título»)"
    return f"pon «·» detrás del número («{n} · Título») o escribe «Escena {n} — Título»"


def _adorno_delante(t):
    return bool(t) and re.match(r"^[^\W\d_]", t) is None and bool(_escena_con_adorno(t, True)) and not TITULO_RARO.match(t) \
        and re.match(r"(?i)\s*escena", t) is None


CORTO = "Un título tiene hasta 14 palabras y va en una línea suya: acórtalo o sepáralo del texto con Intro."


_CIFRA_FINAL = re.compile(r"\d{1,4}\s*$")
_SEPARADOR_FINAL = re.compile(r"(?:\t|\.{4}|…{2}|(?:\.\s){4})\s*$")


def _acaba_en_pagina(p):
    """¿Acaba la línea en un número de página tras puntos o tabulador? Es lo mismo que PAGINA_FINAL, pero sin recorrer un
    párrafo enorme de puntos una vez por cada punto: primero se busca la cifra del final y solo se mira lo último de lo que
    queda delante (cuatro puntos, dos «…» o un tabulador bastan para saber que hay separador)."""
    x = p.get("crudo") or p["texto"]
    m = _CIFRA_FINAL.search(x)
    return bool(m) and bool(_SEPARADOR_FINAL.search(x[max(0, m.start() - 64):m.start()]))


def _es_de_indice(p, t):
    """«claro» si lo dice Word (estilo de índice o campo); «pagina» si solo lo parece, por la página del final."""
    if ESTILO_INDICE.match(p.get("estilo") or ""):
        return "claro"
    if not (numero_de_titulo(t) or TITULO_RARO.match(t)):
        return None
    if p.get("campo"):
        return "claro"
    return "pagina" if _acaba_en_pagina(p) else None


def _abre_indice(resto):
    """¿Lo que sigue a un «Índice» o un «Contenido» suelto es un índice (con páginas, o una lista de escenas)?"""
    for k, (p, t) in enumerate(x[:2] for x in resto[:3]):
        if ESTILO_INDICE.match(p.get("estilo") or "") or p.get("campo") or _acaba_en_pagina(p):
            return True
        if k + 1 < len(resto) and numero_de_titulo(t) and numero_de_titulo(resto[k + 1][1]):
            return True
        if not ES_CAPITULO.match(t):
            return False                             # una línea de capítulo sin página no decide: miro la siguiente
    return False


def _es_frase(t):
    """«Escena 1.1: repasar el final con Ana.» es más una nota que un título."""
    m = re.match(r"^\s*(?:escena\s+)?\d{1,3}\.\d{1,2}\s*:\s*(\S)", t, re.I)
    return bool(m and m.group(1).islower() and t.rstrip().endswith("."))


def _es_siguiente(numero, abierta):
    """¿«numero» es el que viene justo después de la escena abierta (la 1.2 tras la 1.1, la 2.1 tras la última del 1)?"""
    if not abierta:
        return False
    c0, m0 = (int(x) for x in abierta.split("."))
    c, m = (int(x) for x in numero.split("."))
    return (c == c0 and m == m0 + 1) or (c == c0 + 1 and m == 1)


def _lineas(parrafos, paginas=None, conocidos=None):
    """Las líneas con texto (sin las del índice) y lo que parece cada una. Las que doy por índice solo porque
    acaban en un número de página quedan en `paginas` y en el «antes» de la línea siguiente: puede ser un título.
    `conocidos`: los números de las escenas del guion. Una línea «7.15 — Comisaría» (sin la palabra «Escena») solo
    es un título que no reconozco si ese número es de una escena del guion o de otra línea del libro: si no, es
    una hora o una fecha."""
    con_letra = []
    for p in parrafos:
        t = plano(p["texto"])
        if not t:
            continue
        almohadillas = re.match(r"^(#{1,6})\s+", t)
        if almohadillas:                              # un manuscrito en Markdown: «## 3.2 · …»
            t = t[almohadillas.end():]
        con_letra.append((p, t, len(almohadillas.group(1)) if almohadillas else 0))
    out, antes, paginas_antes = [], [], []
    for k, (p, t, marcas) in enumerate(con_letra):
        t_leido = t
        t = INVISIBLES.sub("", t).strip() if INVISIBLES.search(t) else t   # un espacio de anchura cero no esconde un título
        indice = _es_de_indice(p, t)
        if indice == "pagina":
            visto = re.sub(r"^\s*#{1,6}\s+", "", p.get("crudo") or p["texto"])
            titulo = plano(PAGINA_FINAL.sub("", visto))
            raro = TITULO_RARO.match(titulo)
            numero = numero_de_titulo(titulo) or (f"{int(raro.group(1))}.{int(raro.group(2))}" if raro else None)
            visto = plano(visto.replace("\t", " "))
            antes.append(visto)
            paginas_antes.append((numero, visto))
            if paginas is not None:
                paginas.append((numero, visto))
        if indice:
            continue
        estilo = p.get("nivel") is not None or marcas > 0
        n, largo = numero_de_titulo(t), None
        if n and cuenta(t) > 14 and not estilo:     # con estilo de título corta aunque sea largo; sin él, lo aviso
            n, largo = None, n
        raro = _titulo_raro(t, estilo)
        con_escena = bool(raro) and bool(TITULO_RARO.match(t) or _escena_con_adorno(t, estilo))   # «# ► Escena 1.2» no es un capítulo
        capitulo = not n and not con_escena and bool(p.get("nivel") == 0 or marcas == 1 or (cuenta(t) <= 14 and ES_CAPITULO.match(t))
                                                     or (CABECERA_INDICE.match(t) and _abre_indice(con_letra[k + 1:])))
        raro = None if capitulo else raro
        sin_escena = bool(raro) and not TITULO_RARO.match(t) and not _escena_con_adorno(t, estilo)
        mz = RARO_SIN_ESCENA.match(t) if sin_escena and estilo else None
        cero = bool(mz) and (mz.group(1)[0] == "0" or (len(mz.group(2)) == 2 and mz.group(2)[0] == "0"))   # «3.04», «1.02»
        titulo_o_raro = bool(n or capitulo or raro or largo)
        out.append({"p": p, "t": t if titulo_o_raro else t_leido, "n": n, "capitulo": capitulo, "raro": None if capitulo else (raro or largo),
                    "estilo": estilo, "frase": bool(n) and _es_frase(t), "sin_escena": sin_escena, "cero": cero,
                    "con_pagina": _acaba_en_pagina(p) or (capitulo and bool(paginas_antes)),
                    "antes": antes, "pag": paginas_antes})
        antes, paginas_antes = [], []
    for i, l in enumerate(out):                      # las líneas de página seguidas: una cola de índice
        l["racha"] = len(l["pag"]) + (1 + out[i - 1]["racha"] if i and out[i - 1]["con_pagina"] else 0)
    if any(l["sin_escena"] for l in out):
        titulos, _n, _w = set(), None, 0             # los números que tienen una escena ESCRITA bajo su título (no un esquema ni una nota)
        for l in out + [{"n": None, "capitulo": True}]:
            if l["n"] or l["capitulo"]:
                if _n and _w >= MINIMO_PALABRAS:
                    titulos.add(_n)
                _n, _w = l["n"], 0
            elif _n:
                _w += cuenta(l["t"])
        vistos = set(conocidos or ()) | {l["n"] for l in out if l["n"]} | {l["raro"] for l in out if l["raro"] and not l["sin_escena"]}
        abierta = None                               # el número de la escena en la que estoy
        for l in out:
            if l["n"]:
                abierta = l["n"]
            elif l["capitulo"]:
                abierta = None
            elif l["sin_escena"] and l["raro"]:
                if l["cero"]:
                    # «3.04 — Madrugada» con estilo: una fecha o una hora, salvo que sea la que sigue a la escena abierta («1.02»
                    # tras la 1.1) o la primera que el guion espera tras un capítulo («1.01 — Uno»): ahí es el título con un cero.
                    # Si ese número ya tiene su título en el libro («### 2.01 — Madrugada» antes de «## 2.1 · Tres»), es una hora.
                    if l["raro"] not in titulos and (_es_siguiente(l["raro"], abierta) or (abierta is None and l["raro"] in vistos)):
                        abierta = l["raro"]
                    else:
                        l["raro"] = None
                    continue
                if l["raro"] in vistos:
                    continue
                if _es_siguiente(l["raro"], abierta):
                    abierta = l["raro"]              # «1.2 — Dos» justo después de la 1.1: un título que no está en el guion
                else:
                    l["raro"] = None                 # una hora o una fecha con raya: texto corriente
    return out


NUMERO_PELADO = re.compile(r"^\s*(?:escena\s+)?\d{1,3}\.\d{1,2}\s*[.:]?\s*$", re.I)


def _notas(lineas, colas=None):
    """→ {línea: palabras detrás} de las líneas con número que tomo por una nota: sin estilo y con poco detrás
    cuando ese número tiene otra con estilo (o con mucho, si es el número solo, sin nombre, y la del estilo lleva
    más texto), o una frase cuando tiene otra que no lo es. Solo si esa otra lleva texto detrás (un esquema de
    títulos vacíos no manda)."""
    por_numero = {}
    for k, l in enumerate(lineas):
        if l["n"]:
            por_numero.setdefault(l["n"], []).append(k)

    def con_texto(k):
        for l in lineas[k + 1:]:
            if l["n"] != lineas[k]["n"]:
                return not (l["n"] or l["capitulo"])
        return False

    def palabras_detras(k):
        total = 0
        for l in lineas[k + 1:]:
            if l["n"] or l["capitulo"]:
                if total or l["n"] != lineas[k]["n"]:
                    break
            elif not l["t"].startswith(MARCA_INDICACION):
                total += cuenta(l["t"])
        return total

    memo = {}

    def vacio_con_estilo(j):
        return bool(lineas[j]["n"]) and lineas[j]["estilo"] and not con_texto(j)

    def encadenada(k):
        """¿La línea anterior (sin contar las de capítulo) es un título con estilo y sin nada detrás?"""
        j = k - 1
        while j >= 0 and lineas[j]["capitulo"]:
            j -= 1
        return j >= 0 and vacio_con_estilo(j)

    def hay_escrita():
        """¿Hay algún título con estilo y con texto detrás que no cuelgue de otro vacío? Si no, lo que hay es un
        esquema de títulos y lo que cuelga de él (una dedicatoria, un prólogo) no es una escena."""
        if "escrita" not in memo:
            memo["escrita"] = any(l["n"] and l["estilo"] and con_texto(k) and not encadenada(k)
                                  and palabras_detras(k) >= MINIMO_PALABRAS for k, l in enumerate(lineas))
        return memo["escrita"]

    def hay_sueltas_de_otro_numero(n):
        if n not in memo:
            memo[n] = any(l["n"] and l["n"] != n and not l["estilo"] and con_texto(k)
                          and palabras_detras(k) >= MINIMO_PALABRAS for k, l in enumerate(lineas))
        return memo[n]

    def cola_de_esquema(k):
        """La última línea de una lista de títulos con estilo: lo que cuelga de ella (una dedicatoria, un prólogo)
        no es su escena. Solo si el libro no tiene ninguna escena escrita bajo título con estilo y hay otras
        escritas sin él: con una escrita, un número suelto con una nota detrás es una nota."""
        return encadenada(k) and not hay_escrita() and hay_sueltas_de_otro_numero(lineas[k]["n"])

    if colas is not None:
        colas.update(k for k, l in enumerate(lineas) if l["n"] and l["estilo"] and con_texto(k) and cola_de_esquema(k))
    notas = {}
    for suyas in por_numero.values():
        if any(lineas[k]["estilo"] and con_texto(k) for k in suyas):
            # Con mucho texto detrás puede ser una escena (un esquema con estilo encima del libro): no se aparta.
            con_titulo = max((palabras_detras(k) for k in suyas
                              if lineas[k]["estilo"] and con_texto(k) and not cola_de_esquema(k)), default=0)
            sueltas = {k: palabras_detras(k) for k in suyas if not lineas[k]["estilo"]}
            notas.update({k: w for k, w in sueltas.items() if w < MINIMO_PALABRAS or (
                NUMERO_PELADO.match(lineas[k]["t"]) and w <= con_titulo
                and not (k + 1 < len(lineas) and lineas[k + 1]["n"] == lineas[k]["n"]))})
        quedan = [k for k in suyas if k not in notas]
        frases = [k for k in quedan if lineas[k]["frase"]]
        if frases and any(con_texto(k) for k in quedan if k not in frases):
            notas.update({k: palabras_detras(k) for k in frases})
    return notas


def _palabras_desde(lineas, k):
    """Las palabras de texto corriente desde la línea k hasta la siguiente con número, de capítulo o rara."""
    total = 0
    for l in lineas[k:]:
        if l["n"] or l["capitulo"] or l["raro"]:
            break
        if not l["t"].startswith(MARCA_INDICACION):
            total += cuenta(l["t"])
    return total


def escenas_del_manuscrito(parrafos, raros=None, apartadas=None, paginas=None, lugares=None, sueltas=None, conocidos=None):
    """Cada escena, de su título al siguiente. En `raros` deja los (número, línea) que parecen un título y no
    lo son del todo; en `apartadas`, los (número, línea, palabras detrás) que toma por una nota; en `paginas`,
    los (número, línea) que toma por índice solo por acabar en un número de página. En `lugares`, cuántas
    escenas llevaba vistas cuando apartó cada una de `apartadas`. En `sueltas`, las líneas «raras» y las de página
    aisladas (una sola, no un índice) con su sitio y las palabras que tienen detrás. En `conocidos`, los números
    de las escenas del guion."""
    lineas = _lineas(parrafos, paginas, conocidos)
    colas = set()
    notas = _notas(lineas, colas)
    out, actual, pendientes = [], None, []           # pendientes: apartadas que aún no tienen texto detrás
    for k, l in enumerate(lineas):
        p, t, n = l["p"], l["t"], l["n"]
        pendientes += l["antes"]
        # Un índice acaba con varias líneas de página seguidas («Segunda parte ..... 30» y la última escena debajo): no es una
        # página aislada. Con dos solo, y mucho texto detrás, sí puede ser un título con su página.
        if sueltas is not None and len(l["pag"]) == 1 and l["pag"][0][0]:
            w = _palabras_desde(lineas, k)
            if not (l["racha"] >= 3 or (l["racha"] == 2 and w < PALABRAS_DE_COLA)):
                sueltas.append({"tipo": "pagina", "numero": l["pag"][0][0], "t": l["pag"][0][1], "lugar": len(out), "w": w})
        vacia = actual is not None and not actual["parrafos"] and not actual["indicada"]
        if k in notas:
            # Pegada al número solo («1.1» y debajo «Escena 1.1: el ahogado.») es el subtítulo, no una nota.
            if not ((vacia and actual["numero"] == n) or (k + 1 < len(lineas) and lineas[k + 1]["n"] == n)):
                if apartadas is not None:
                    apartadas.append((n, t, notas[k]))
                    if lugares is not None:
                        lugares.append(len(out))
                pendientes.append(t)
            continue
        if n:
            if vacia and actual["numero"] == n:      # «3.2» y debajo «Escena 3.2 — …»: la misma
                continue
            if actual is not None and actual["parrafos"] and not l["estilo"]:
                actual["siguiente"] = {"numero": n, "titulo": t, "frase": l["frase"]}
            actual = {"numero": n, "titulo": t, "i": p["i"], "parrafos": [], "origen": [], "indicada": False,
                      "tras_vacia": vacia or k in colas, "raros": [], "acaba_en": None, "frase": l["frase"], "saltadas": [],
                      "siguiente": None}
            out.append(actual)
            pendientes = []
            continue
        if l["capitulo"]:
            actual, pendientes = None, []
            continue
        if l["raro"]:
            if raros is not None:
                raros.append((l["raro"], t))
            if sueltas is not None:
                sueltas.append({"tipo": "raro", "numero": l["raro"], "t": t, "lugar": len(out),
                                "w": _palabras_desde(lineas, k + 1)})
            if actual is not None and l["raro"] != actual["numero"]:
                if l["estilo"]:                      # con estilo de título: la escena acaba ahí
                    actual["acaba_en"], actual = t, None
                    continue
                actual["raros"].append(t)            # texto corriente: se queda, y se avisa
        if actual is None:
            continue
        if t.startswith(MARCA_INDICACION):
            actual["indicada"] = True
            continue
        actual["saltadas"] += pendientes
        pendientes = []
        actual["parrafos"].append(t)
        actual["origen"].append({"i": p["i"], "texto": p["texto"], "huella": p.get("huella")})
    for e in out:
        e["texto"] = "\n\n".join(e["parrafos"])
        e["palabras"] = palabras(e["texto"])
    return out


def la_buena(suyas):
    """De varias líneas con el mismo número, la escena de verdad: la única escrita que no cuelga de un título sin
    texto (la cola de una lista de escenas). → la escena, o None si no se sabe."""
    if len(suyas) == 1:
        return suyas[0]
    llenas = [e for e in suyas if e["palabras"] >= MINIMO_PALABRAS]
    firmes = [e for e in llenas if not e["tras_vacia"]]
    if len(firmes) == 1:
        return firmes[0]
    if not firmes and len(llenas) == 1 and llenas[0] is suyas[-1]:
        return llenas[0]
    return None


def _no_es_manuscrito(nombre):
    n = unicodedata.normalize("NFC", nombre)
    return (n.startswith(("~$", ".")) or _GUION.es_de_partida(n) or NOMBRE_GUION in n.lower()
            or re.search(r"informe|verificaci[oó]n|diagn[oó]stico|plan-reescritura|registro", n, re.I))


def manuscritos(ruta):
    """→ (ficheros, error). Si te dan un Word que no es la biblia ni el guion, es el manuscrito."""
    ruta = os.path.abspath(os.path.expanduser(ruta))
    if os.path.isfile(ruta) and ruta.lower().endswith(".docx") and not _no_es_manuscrito(os.path.basename(ruta)):
        return [ruta], None
    dest = destino(ruta)
    fs = _GUION.manuscrito_real(dest)
    if fs:
        return fs, None
    sueltos = sorted(f for f in glob.glob(os.path.join(glob.escape(dest), "*.docx"))
                     if not _no_es_manuscrito(os.path.basename(f)))
    if len(sueltos) == 1:
        return sueltos, None
    if len(sueltos) > 1:
        return [], ("En la carpeta hay varios Word y no sé cuál es tu manuscrito: "
                    + ", ".join(f"«{os.path.basename(f)}»" for f in sueltos[:6])
                    + ". Lanza el comando con la ruta del manuscrito.")
    return [], "No encuentro tu manuscrito en la carpeta del libro (un Word con tus capítulos)."


# --- Las comprobaciones (comprobaciones.mjs) -----------------------------------------------------------
CLASES = ("hecho", "literal", "ausencia", "juicio")
TOPE_POR_CAMPO = 12
ENTERO = "Lo que pide este campo, entero"
COMILLAS_LISTA = re.compile(r"^[\s«»“”\"'‘’]+|[\s«»“”\"'‘’.]+$")


def definir(crudas, campos):
    """La lista de comprobaciones que hizo el modelo, saneada: solo campos de la ficha, sin repetidas, y un
    «literal» o un «prohibido» solo si sale tal cual en la ficha. → (lista, respuestas por número)."""
    nombres = [(n, v) for n, v in campos if n]
    por_clave = {sin_acentos(n): (n, v) for n, v in nombres}
    grupos = {n: [] for n, _ in nombres}
    vistos = {n: set() for n, _ in nombres}
    for c in crudas if isinstance(crudas, list) else []:
        if not isinstance(c, dict):
            continue
        k = por_clave.get(sin_acentos(c.get("campo")))
        if not k:
            continue
        nombre, valor = k
        pide = plano(c.get("pide"))[:240]
        if not pide or len(grupos[nombre]) >= TOPE_POR_CAMPO or sin_acentos(pide) in vistos[nombre]:
            continue
        clase = c.get("clase") if c.get("clase") in CLASES else "hecho"
        item = {"campo": nombre, "pide": pide, "clase": clase}
        if clase == "literal":
            lit = COMILLAS_LISTA.sub("", plano(c.get("literal")))
            if len(letras(lit)) >= 2 and contiene(valor, lit):
                item["literal"] = lit
            else:
                item["clase"] = "hecho"
        elif clase == "ausencia":
            pro = [COMILLAS_LISTA.sub("", plano(x)) for x in (c.get("prohibido") or []) if isinstance(x, str)]
            pro = [x for x in pro if x and contiene(valor, x)][:8]
            if pro:
                item["prohibido"] = pro
        vistos[nombre].add(sin_acentos(pide))
        grupos[nombre].append((item, c))
    lista, respuestas, n = [], {}, 0
    for nombre, _ in nombres:
        for item, cruda in grupos[nombre] or [({"campo": nombre, "pide": ENTERO, "clase": "hecho"}, None)]:
            n += 1
            lista.append(dict(item, n=n))
            if cruda is not None:
                respuestas[n] = {"cumple": cruda.get("cumple"), "cita": cruda.get("cita"), "porque": cruda.get("porque")}
    return lista, respuestas


def del_programa(item):
    return bool((item["clase"] == "literal" and item.get("literal"))
                or (item["clase"] == "ausencia" and item.get("prohibido")))


def heredables(lista, anteriores, escena):
    """Lo ya probado con una cita que sigue en la escena no se vuelve a preguntar."""
    previos = {a["n"]: a for a in anteriores or [] if isinstance(a, dict) and "n" in a}
    out = {}
    for item in lista:
        a = previos.get(item["n"])
        if (item["clase"] == "hecho" and a and a.get("estado") == "si" and a.get("cita")
                and sin_acentos(a.get("pide")) == sin_acentos(item["pide"]) and esta_en(a["cita"], escena)):
            out[item["n"]] = {"cita": a["cita"]}
    return out


def opiniones_de(lista, anteriores):
    previos = {a["n"]: a for a in anteriores or [] if isinstance(a, dict) and "n" in a}
    out = {}
    for item in lista:
        a = previos.get(item["n"])
        if item["clase"] == "juicio" and a and a.get("estado") in ("opinion_si", "opinion_no"):
            out[item["n"]] = {"cumple": a["estado"] == "opinion_si", "porque": a.get("porque") or ""}
    return out


def por_preguntar(lista, heredadas):
    return [i["n"] for i in lista if not del_programa(i) and i["n"] not in heredadas]


def resolver(item, r, heredada, escena, cita, limpio):
    base = {k: item[k] for k in ("n", "campo", "pide", "clase", "literal", "prohibido") if k in item}
    if item["clase"] == "literal" and item.get("literal"):
        si = contiene(escena, item["literal"])
        return dict(base, estado="si" if si else "no", por="programa", cita=item["literal"] if si else "",
                    porque="" if si else "La ficha la da entre comillas y en la escena no está tal cual.")
    if item["clase"] == "ausencia" and item.get("prohibido"):
        for p in item["prohibido"]:
            if contiene(escena, p):
                return dict(base, estado="no", por="programa", cita=p,
                            porque=f"Aparece «{p}», que la ficha pide que no esté.")
        return dict(base, estado="si", por="programa", cita="", porque="")
    if heredada:
        return dict(base, estado="si", por="anterior", cita=heredada["cita"], porque="")
    if not isinstance(r, dict) or not isinstance(r.get("cumple"), bool):
        return dict(base, estado="sin_respuesta", por="", cita="", porque="")
    su_cita, porque, cumple = cita(r.get("cita")), limpio(r.get("porque") or "", 400), r["cumple"]
    if item["clase"] == "juicio":
        return dict(base, estado="opinion_si" if cumple else "opinion_no", por="revision", cita=su_cita, porque=porque)
    if item["clase"] == "ausencia":
        estado = "si" if cumple else ("no" if su_cita else "sin_prueba")
        if estado == "sin_prueba" and not porque:
            porque = "La revisión dice que aparece, pero lo que cita no está tal cual en la escena."
        return dict(base, estado=estado, por="revision", cita="" if cumple else su_cita,
                    porque="" if cumple else porque)
    estado = "no" if not cumple else ("si" if su_cita else "sin_prueba")
    if estado == "sin_prueba" and not porque:
        porque = "La revisión dice que está, pero lo que cita no aparece tal cual en la escena."
    return dict(base, estado=estado, por="revision", cita=su_cita, porque="" if estado == "si" else porque)


CUENTAN = ("si", "no", "sin_prueba", "sin_respuesta")


def veredictos(nombres, items):
    out = []
    for nombre in nombres:
        suyos = [i for i in items if i["campo"] == nombre]
        cuentan = [i for i in suyos if i["estado"] in CUENTAN]
        opiniones = [i for i in suyos if i["estado"] in ("opinion_si", "opinion_no")]
        si = sum(1 for i in cuentan if i["estado"] == "si")
        veredicto, porque, opinion = None, "", False
        if cuentan:
            if all(i["estado"] == "sin_respuesta" for i in cuentan):
                porque = "No se ha podido comprobar."
            elif si == len(cuentan):
                veredicto = "cumple"
                porque = "Cumple lo que pide." if len(cuentan) == 1 else f"Cumple las {len(cuentan)} comprobaciones."
            else:
                veredicto = "falta" if si == 0 else "a_medias"
                faltan = [re.sub(r"[.;:]+$", "", i["porque"] if i["pide"] == ENTERO and i["porque"] else i["pide"])
                          for i in cuentan if i["estado"] != "si"]
                cabeza = "No cumple lo que pide" if len(cuentan) == 1 else f"Cumple {si} de {len(cuentan)}"
                if len(cuentan) == 1 and cuentan[0]["pide"] == ENTERO:
                    porque = (cuentan[0]["porque"] or "No cumple lo que pide.").rstrip(".") + "."
                else:
                    resto = f"; y {len(faltan) - 3} más" if len(faltan) > 3 else ""
                    porque = f"{cabeza}. {'Falta' if len(faltan) == 1 else 'Faltan'}: {'; '.join(faltan[:3])}{resto}."
        elif opiniones:
            opinion = True
            buenas = sum(1 for i in opiniones if i["estado"] == "opinion_si")
            veredicto = "cumple" if buenas == len(opiniones) else ("falta" if buenas == 0 else "a_medias")
            malo = next((i for i in opiniones if i["estado"] == "opinion_no" and i["porque"]), None)
            porque = (malo or next((i for i in opiniones if i["porque"]), {"porque": ""}))["porque"]
        prueba = next((i for i in suyos if i["estado"] == "si" and i.get("cita")), None) \
            or next((i for i in suyos if i.get("cita")), None)
        out.append({"campo": nombre, "veredicto": veredicto, "cita": prueba["cita"] if prueba else "",
                    "porque": porque, "opinion": opinion,
                    "sin_prueba": sum(1 for i in suyos if i["estado"] == "sin_prueba"),
                    "cuenta": {"si": si, "total": len(cuentan), "opiniones": len(opiniones)},
                    "comprobaciones": suyos})
    return out


def resumen_de_campos(vs):
    r = {"cumple": 0, "a_medias": 0, "falta": 0, "opinion": 0, "sin_veredicto": 0, "total": len(vs)}
    for v in vs:
        if v["opinion"]:
            r["opinion"] += 1
        elif v["veredicto"] is None:
            r["sin_veredicto"] += 1
        else:
            r[v["veredicto"]] += 1
    return r


HAZ_LA_LISTA = ("HAZ LA LISTA: esta ficha todavía no tiene lista de comprobaciones. Descompón cada campo en sus "
                "exigencias y contesta cada una en el mismo elemento («campo», «pide», «clase», y «literal» o "
                "«prohibido» si toca, más «cumple», «cita» y «porque»).")


def lista_para_el_modelo(lista, heredadas, opiniones, preguntar):
    l = ["LA LISTA DE ESTA FICHA (fija: no añadas, quites ni cambies ninguna)"]
    for i in lista:
        nota = ""
        if del_programa(i):
            nota = "  [la comprueba el programa: no la contestes]"
        elif i["n"] in heredadas:
            nota = "  [YA COMPROBADA: se cumple, no la contestes]"
        elif i["n"] in opiniones:
            o = opiniones[i["n"]]
            nota = ("  [tu opinión anterior: se cumple]" if o["cumple"]
                    else f"  [tu opinión anterior: no se cumple ({o['porque']})]")
        l.append(f"{i['n']} · {i['campo']} · {i['clase']} · {i['pide']}{nota}")
    if preguntar:
        l.append("CONTESTA SOLO ESTAS, por su número («n», «cumple», «cita», «porque»): "
                 + ", ".join(str(n) for n in preguntar) + ".")
    else:
        l.append("No hay ninguna que contestar: «comprobaciones» va vacío.")
    return "\n".join(l)


# --- Los cambios en el texto (cambios.mjs) -------------------------------------------------------------
TIPOS = ("cortar", "corregir", "dato")
TOPE_SUELTAS = 4
TOPE_TROZO = 60
DE_FUNCION = set(("el la los las un una unos unas lo al del a ante bajo con contra de desde en entre hacia hasta "
                  "para por segun sin sobre tras y e o u ni que pero mas sino aunque porque pues si como cuando donde "
                  "mientras se me te le les nos os su sus mi mis tu tus no ya").split())


def distancia(a, b):
    previa = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        actual = [i]
        for j, y in enumerate(b, 1):
            actual.append(min(previa[j] + 1, actual[j - 1] + 1, previa[j - 1] + (x != y)))
        previa = actual
    return previa[-1]


def misma_palabra(a, b):
    sa, sb = sin_acentos(a), sin_acentos(b)
    if sa == sb:
        return True
    largo = max(len(sa), len(sb))
    return min(len(sa), len(sb)) >= 4 and distancia(sa, sb) <= max(1, math.floor(largo * 0.25))


def enteras(s):
    out = []
    for w in plano(s).lower().split(" "):
        w = re.sub(r"^[^\w]+|[^\w%]+$", "", w)
        if w:
            out.append(w)
    return out


def que_no_estaban(a, b):
    """Lo que hay en b y no en a (contando repeticiones)."""
    return list((Counter(b) - Counter(a)).elements())


def novedad(orig, nuevo):
    antes, despues = enteras(orig), enteras(nuevo)
    entran, salen = que_no_estaban(antes, despues), que_no_estaban(despues, antes)
    libres, de_correccion, sueltas = list(salen), [], []
    for p in entran:
        k = next((j for j, s in enumerate(libres) if misma_palabra(p, s)), None)
        if k is None:
            sueltas.append(p)
        else:
            de_correccion.append(p)
            libres.pop(k)
    return {"entran": entran, "salen": salen, "sueltas": sueltas, "corregidas": len(de_correccion)}


def situar(parrafos, trozo):
    t = plano(trozo)
    if not t:
        return {"error": "vacio"}
    vistos = []
    for k, p in enumerate(parrafos):
        d = p.find(t)
        while d >= 0:
            vistos.append((k, d))
            d = p.find(t, d + 1)
    if not vistos:
        return {"error": "no_esta"}
    if len(vistos) > 1:
        return {"error": "repetido"}
    k, d = vistos[0]
    return {"k": k, "desde": d, "hasta": d + len(t)}


def repasar_cambios(lista, parrafos, fuentes):
    """→ (cambios que se pueden poner, los que pasan a indicación, cuántos se descartan)."""
    en_fuentes = {w for f in fuentes for w in enteras(f)}
    ocupado, cambios, convertidos, descartados = [], [], [], 0

    def a_indicacion(c, donde):
        convertidos.append({"campo": plano(c.get("campo"))[:120],
                            "falta": plano(c.get("porque"))[:600] or "La revisión quería cambiar el texto aquí.",
                            "datos": "", "donde": donde})
    for c in lista if isinstance(lista, list) else []:
        if not isinstance(c, dict) or c.get("tipo") not in TIPOS:
            descartados += 1
            continue
        tipo, o, n = c["tipo"], plano(c.get("original")), plano(c.get("nuevo"))
        # Sin esta clave (o mal escrita) lo original se borraba como si fuera un corte. Quien
        # quiera quitarlo la manda vacía. Un «dato» sin ella no borra: pasa a indicación.
        if tipo != "dato" and not isinstance(c.get("nuevo"), str):
            descartados += 1
            continue
        s = situar(parrafos, o)
        if "error" in s or any(k == s["k"] and not (s["hasta"] <= d or s["desde"] >= h) for k, d, h in ocupado) \
                or len(palabras_de(o)) > TOPE_TROZO or o == n:
            descartados += 1
            continue
        nv = novedad(o, n)
        if tipo == "cortar" and nv["entran"]:
            tipo = "corregir"
        no_tuyas = corregidas = 0
        if tipo == "dato":
            datos = que_no_estaban(enteras(o), enteras(n))
            if not datos or len(datos) > TOPE_SUELTAS or any(w not in en_fuentes for w in datos):
                a_indicacion(c, o)
                continue
            no_tuyas = len(datos)
        elif tipo == "corregir":
            if len(nv["sueltas"]) > TOPE_SUELTAS or any(sin_acentos(w) not in DE_FUNCION for w in nv["sueltas"]):
                a_indicacion(c, o)
                continue
            no_tuyas, corregidas = len(nv["sueltas"]), nv["corregidas"]
        ocupado.append((s["k"], s["desde"], s["hasta"]))
        cambios.append({"id": f"c{len(cambios) + 1}", "tipo": tipo, "parrafo": s["k"], "desde": s["desde"],
                        "original": o, "nuevo": n, "palabras_no_tuyas": no_tuyas, "corregidas": corregidas,
                        "campo": plano(c.get("campo"))[:120], "porque": plano(c.get("porque"))[:400]})
    return cambios, convertidos, descartados


def resumen_cambios(cambios, palabras_escena):
    r = {"cortar": 0, "corregir": 0, "dato": 0}
    for c in cambios:
        r[c["tipo"]] += 1
    no_tuyas = sum(c["palabras_no_tuyas"] for c in cambios)
    finales = max(0, palabras_escena + sum(len(palabras_de(c["nuevo"])) - len(palabras_de(c["original"]))
                                           for c in cambios))
    pct = round(1000 * no_tuyas / finales) / 10 if finales else 0.0
    return dict(r, total=len(cambios), palabras_no_tuyas=no_tuyas, palabras_finales=finales, pct=pct,
                zona="verde" if pct < 5 else ("ambar" if pct < 10 else "rojo"))


def patron(trozo):
    return r"\s+".join(re.escape(p) for p in plano(trozo).split(" "))


def recoser(s):
    s = re.sub(r"[ \t ]{2,}", " ", s)
    s = re.sub(r"\s+([,.;:!?…»)\]])", r"\1", s)
    s = re.sub(r"([«(\[¿¡])\s+", r"\1", s)
    return s.strip()


PIEZAS = re.compile(r"[^\W_]+|\s+|[^\w\s]|_")


def _igual(x, y):
    return x == y or (x.isspace() and y.isspace())


def _veces(texto, trozo):
    n, d = 0, texto.find(trozo)
    while d >= 0:
        n += 1
        d = texto.find(trozo, d + 1)
    return n


def minimo(parrafo, antes, despues):
    """Lo más corto que cambia `antes` por `despues` y solo aparece una vez en el párrafo: así el cambio
    marcado de Word es solo lo que cambia, no la frase entera."""
    a, b = PIEZAS.findall(antes), PIEZAS.findall(despues)
    ini = 0
    while ini < len(a) and ini < len(b) and _igual(a[ini], b[ini]):
        ini += 1
    fin = 0
    while fin < len(a) - ini and fin < len(b) - ini and _igual(a[-1 - fin], b[-1 - fin]):
        fin += 1
    while True:
        buscar = "".join(a[ini:len(a) - fin])
        if buscar.strip() and _veces(parrafo, buscar) == 1:
            return {"buscar": buscar, "reemplazar": "".join(b[ini:len(b) - fin])}
        if ini == 0 and fin == 0:
            return None
        ini, fin = max(0, ini - 1), max(0, fin - 1)


def lote(origen, cambios):
    """→ (intervenciones para el motor, puestos, fallidos). Dentro de un párrafo, de atrás hacia delante:
    el motor encuentra el párrafo por su comienzo, así que lo que toca el comienzo va el último."""
    ints, puestos, fallidos = [], [], []
    for c in sorted(cambios, key=lambda c: (c["parrafo"], -c["desde"])):
        p = origen[c["parrafo"]] if c["parrafo"] < len(origen) else None
        ms = list(re.finditer(patron(c["original"]), p["texto"])) if p and p.get("i") is not None else []
        if len(ms) != 1:
            fallidos.append(c["id"])
            continue
        m, queda = ms[0], c["nuevo"]
        base = {"parrafo": p["i"], "huella": p.get("huella") or "", "autor": FIRMA,
                "motivo": (c["porque"] or c["tipo"])[:300]}
        if not queda and m.group(0).strip() == p["texto"].strip():
            ints.append(dict(base, op="borrar_parrafo"))
            puestos.append(c["id"])
            continue
        con_blanco = m.group(0)
        if not queda:                                 # al cortar, se va también un espacio de al lado
            antes = re.search(r"\s+$", p["texto"][:m.start()])
            despues = re.match(r"\s+", p["texto"][m.end():])
            con_blanco = (antes.group(0) + con_blanco) if antes else (con_blanco + despues.group(0) if despues else con_blanco)
        justo = minimo(p["texto"], con_blanco, queda)
        if not justo:
            fallidos.append(c["id"])
            continue
        ints.append(dict(base, op="reemplazar", **justo))
        puestos.append(c["id"])
    return ints, puestos, fallidos


def en_el_parrafo(crudo, suyos):
    texto, puestos, fallidos = crudo, [], []
    for c in sorted(suyos, key=lambda c: -c["desde"]):
        ms = list(re.finditer(patron(c["original"]), texto))
        if len(ms) != 1:
            fallidos.append(c["id"])
            continue
        texto = texto[:ms[0].start()] + c["nuevo"] + texto[ms[0].end():]
        puestos.append(c["id"])
    return (recoser(texto) if puestos else texto), puestos, fallidos


def lote_por_parrafo(origen, cambios):
    """El plan B: cada párrafo tocado, entero, por su versión con los cambios (el motor marca palabra a palabra)."""
    ints, puestos, fallidos = [], [], []
    for k in sorted({c["parrafo"] for c in cambios}):
        suyos = [c for c in cambios if c["parrafo"] == k]
        p = origen[k] if k < len(origen) else None
        if not p or p.get("i") is None:
            fallidos += [c["id"] for c in suyos]
            continue
        texto, bien, mal = en_el_parrafo(p["texto"], suyos)
        fallidos += mal
        if not bien or texto == p["texto"]:
            fallidos += bien
            continue
        base = {"parrafo": p["i"], "huella": p.get("huella") or "", "autor": FIRMA,
                "motivo": " · ".join(c["porque"] for c in suyos if c["id"] in bien and c["porque"])[:300] or "corrección"}
        ints.append(dict(base, op="borrar_parrafo") if not texto.strip()
                    else dict(base, op="reemplazar", buscar=p["texto"], reemplazar=texto))
        puestos += bien
    return ints, puestos, fallidos


def nueva_version(ruta):
    """El nombre de la versión siguiente, sin pisar ninguna: -m01-v03 → -m01-v04, -b12 → -b13, -v2 → -v3."""
    carpeta, nombre = os.path.split(ruta)
    raiz, ext = os.path.splitext(nombre)
    for p in (r"^(.*-m\d{1,2}-v)(\d+)$", r"^(.*-b)(\d+)$", r"^(.*-v)(\d+)$"):
        m = re.match(p, raiz, re.I)
        if m:
            base, num = m.group(1), m.group(2)
            k = int(num) + 1
            while os.path.exists(os.path.join(carpeta, f"{base}{k:0{len(num)}d}{ext}")):
                k += 1
            return os.path.join(carpeta, f"{base}{k:0{len(num)}d}{ext}")
    k = 2
    while os.path.exists(os.path.join(carpeta, f"{raiz}-v{k}{ext}")):
        k += 1
    return os.path.join(carpeta, f"{raiz}-v{k}{ext}")


# --- El repaso de la respuesta (verificacion.mjs) ------------------------------------------------------
def repasar(d, prep, escena, fuentes, parrafos, lista):
    """La respuesta del modelo, comprobada: las citas que no están no prueban nada y las frases que se ha
    inventado se quitan. Las respuestas de la lista las juzga el programa, no el modelo."""
    todas = [escena] + fuentes
    quitadas = [0]

    def limpio(s, tope=600):
        t, n = sin_frases_nuevas(plano(s)[:tope], todas)
        quitadas[0] += n
        return t

    def cita(s):
        c = COMILLAS.sub("", plano(s))
        return c if c and cuenta(c) <= TOPE_CITA and esta_en(c, escena) else ""

    campos = prep["ficha"]["campos"]
    nueva = lista is None
    if nueva:
        lista, respuestas = definir(d.get("comprobaciones"), campos)
        for i in lista:
            i["pide"] = limpio(i["pide"], 240)
    else:
        respuestas = {}
        for x in d.get("comprobaciones") or []:
            if isinstance(x, dict) and str(x.get("n", "")).isdigit():
                respuestas[int(x["n"])] = x
    heredadas = {int(k): v for k, v in (prep.get("heredadas") or {}).items()}
    items = [resolver(i, respuestas.get(i["n"]), heredadas.get(i["n"]), escena, cita, limpio) for i in lista]
    vs = veredictos([n for n, _ in campos if n], items)

    reglas = [{"regla": limpio(r.get("regla"), 300), "cita": cita(r.get("cita")), "porque": limpio(r.get("porque"))}
              for r in d.get("reglas") or [] if isinstance(r, dict)]
    reglas = [r for r in reglas if r["regla"] or r["porque"]][:12]
    datos = [{"en_el_texto": cita(x.get("en_el_texto")),
              "segun": "guion" if re.search(r"gui[oó]n", str(x.get("segun") or ""), re.I) else "biblia",
              "dato": limpio(x.get("dato"), 300), "porque": limpio(x.get("porque"))}
             for x in d.get("datos") or [] if isinstance(x, dict)]
    datos = [x for x in datos if x["dato"] or x["porque"]][:12]
    indicaciones = [{"campo": plano(x.get("campo"))[:120], "falta": limpio(x.get("falta")),
                     "datos": limpio(x.get("datos"), 400), "donde": cita(x.get("donde"))}
                    for x in d.get("indicaciones") or [] if isinstance(x, dict)]
    indicaciones = [x for x in indicaciones if x["falta"]]
    cambios, convertidos, descartados = repasar_cambios(d.get("cambios"), [plano(p) for p in parrafos], fuentes)
    for x in convertidos:
        x["falta"] = limpio(x["falta"])
        indicaciones.append(x)
    return {
        "resumen": limpio(d.get("resumen"), 400),
        "campos": vs, "campos_resumen": resumen_de_campos(vs),
        "reglas": reglas, "datos": datos,
        "indicaciones": indicaciones[:MAX_INDICACIONES],
        "mas_indicaciones": max(0, len(indicaciones) - MAX_INDICACIONES),
        "cambios": cambios,
        "cambios_resumen": dict(resumen_cambios(cambios, cuenta(" ".join(parrafos))), sin_sitio=descartados,
                                vueltos_indicacion=len(convertidos)),
        "frases_quitadas": quitadas[0],
        "items": items,
    }, (lista if nueva else None)


# --- Las órdenes ---------------------------------------------------------------------------------------
def _ultima(dest):
    return (_leer_json(os.path.join(trabajo(dest), "ultima.json"), {}) or {}).get("numero")


def _numero(dest, pedido):
    return pedido or _ultima(dest)


def _listas(dest, numero, sha_ficha):
    return os.path.join(trabajo(dest), f"{numero}.lista-v{V_INSTRUCCION}-{sha_ficha[:12]}.json")


def _revisiones(dest, numero):
    fs = glob.glob(os.path.join(glob.escape(os.path.join(trabajo(dest), "revisiones")), f"{numero}-*.json"))
    return sorted(fs, key=lambda f: int(re.search(r"-(\d+)\.json$", f).group(1)))


def _ultima_revision(dest, numero):
    fs = _revisiones(dest, numero)
    return _leer_json(fs[-1]) if fs else None


def _texto_para_leer(t):
    return _MAN.partir_lineas(t, 1500)  # devuelve texto: unirlo otra vez ponía cada letra en una línea


def _miles(n):
    return f"{int(round(n)):,}".replace(",", ".")


def _he_visto(t, n):
    """Lo que digo de una línea que parece un título y no lo reconozco."""
    if cuenta(t) > 14:
        return f"He visto «{_cita(t)}», pero es demasiado largo para un título (más de 14 palabras): " \
               "acórtalo o sepáralo del texto con Intro."
    if _adorno_delante(t):
        return f"He visto «{t}», pero lo que hay delante de «Escena» impide reconocerlo: {_arreglo(n, t)}."
    return f"He visto «{t}», pero así no lo reconozco como título: {_arreglo(n)}."


def cmd_preparar(ruta, pedido, rehacer=False):
    dest = destino(ruta)
    fs, error = manuscritos(ruta)
    if error:
        print(f"✗ {error}")
        return 2
    g, de_donde, aviso_guion, error = leer_guion(dest)
    if error:
        print(f"✗ {error}")
        return 2
    vistas, raros, apartadas, paginas, lugares, sueltas, con_motor = [], [], [], [], [], [], {}
    numeros_del_guion = {e["numero"] for c in g["capitulos"] for e in c["escenas"]}
    for f in fs:
        try:
            ps, motor = parrafos_de(f)
        except Exception as ex:                      # noqa: BLE001
            print(f"✗ No he podido leer «{os.path.basename(f)}» ({ex}). Ábrelo en Word, guárdalo y prueba otra vez.")
            return 2
        con_motor[f] = motor
        sitio, aparte = [], []
        nuevas = escenas_del_manuscrito(ps, raros, apartadas, paginas, sitio, aparte, numeros_del_guion)
        lugares += [len(vistas) + x for x in sitio]
        sueltas += [dict(x, lugar=x["lugar"] + len(vistas)) for x in aparte]
        vistas += [dict(e, fichero=f) for e in nuevas]
    por_numero = {}
    for e in vistas:
        por_numero.setdefault(e["numero"], []).append(e)
    elegida = not pedido

    def lo_visto(n=None):
        """Las líneas que parecen un título y no he reconocido (o he tomado por índice): sin ellas, «tiene 0
        palabras» o «no encuentro ninguna escena» no dicen por qué."""
        for k, t in [(k, t) for k, t in raros if n is None or k == n][:3]:
            print(_he_visto(t, k))
        for t in [t for k, t in paginas if n is None or k == n][:3]:
            print(f"He visto «{_cita(t)}», pero acaba en un número de página y la he tomado por una línea de índice: "
                  "si es el título de la escena, quita ese número del final.")
    if pedido:
        suyas = por_numero.get(pedido, [])
        if not suyas:
            print(f"✗ No encuentro la escena {pedido} en tu manuscrito. Cada escena tiene que empezar con su título, "
                  f"como «Escena {pedido} — …» o «{pedido} · …», en una línea suya.")
            lo_visto(pedido)
            return 2
        esc = la_buena(suyas)
        palabras = max(e["palabras"] for e in suyas) if esc is None else esc["palabras"]
        if palabras < MINIMO_PALABRAS:
            print(f"✗ La escena {pedido} tiene {palabras} palabras: aún no hay bastante que comprobar "
                  f"(hacen falta {MINIMO_PALABRAS}).")
            if esc and esc["siguiente"]:
                print(f"La he cortado en la línea «{esc['siguiente']['titulo']}», que leo como un título. Si es una "
                      "nota tuya, ponla entre paréntesis.")
            for t, w in [(t, w) for n, t, w in apartadas if n == pedido and w > palabras][:3]:
                print(f"He apartado la línea «{_cita(t)}», con {_miles(w)} palabras detrás, porque la tomo por una nota. "
                      f"Si es el título de la escena, {_arreglo(pedido)}.")
            lo_visto(pedido)
            return 2
        if esc is None:
            print(f"✗ En tu manuscrito hay {len(suyas)} títulos de la escena {pedido} y no sé cuál es el bueno:")
            for e in suyas[:6]:
                print(f"  «{e['titulo']}», en «{os.path.basename(e['fichero'])}», con {_miles(e['palabras'])} "
                      "palabras detrás.")
            print("Deja ese número solo en el título de la escena que quieres verificar (en las demás líneas, bórralo "
                  "o pon la línea entre paréntesis) y vuelve a probar.")
            return 2
    else:
        buenas = [b for b in map(la_buena, por_numero.values()) if b and b["palabras"] >= MINIMO_PALABRAS]
        if not buenas:
            dudosos = [(n, [e for e in v if e["palabras"] >= MINIMO_PALABRAS]) for n, v in por_numero.items()
                       if la_buena(v) is None]
            dudosos = [(n, v) for n, v in dudosos if v]
            if dudosos:
                print("✗ Tengo escenas con texto, pero ninguna clara: estos números salen en más de un título y no sé "
                      "cuál es el bueno:")
                for n, v in dudosos[:6]:
                    for e in v[:4]:
                        print(f"  «{e['titulo']}», en «{os.path.basename(e['fichero'])}», con {_miles(e['palabras'])} "
                              "palabras detrás.")
                print("Deja cada número solo en el título de su escena (en las demás líneas, bórralo o pon la línea "
                      "entre paréntesis) y vuelve a probar.")
                return 2
            print("✗ No encuentro ninguna escena escrita en tu manuscrito. Cada escena empieza con su título, como en "
                  "el guion («3.2 · …»); dime cuál quieres verificar.")
            for n, t, w in [(n, t, w) for n, t, w in apartadas if w >= MINIMO_PALABRAS][:3]:
                print(f"He apartado la línea «{_cita(t)}», con {_miles(w)} palabras detrás, porque la tomo por una nota. "
                      f"Si es el título de una escena, {_arreglo(n)}.")
            lo_visto()
            return 2
        esc = max(buenas, key=vistas.index)
    sin_decidir = [] if pedido else [n for n in dict.fromkeys(
        e["numero"] for e in vistas[vistas.index(esc) + 1:] if e["palabras"] >= MINIMO_PALABRAS)
        if la_buena(por_numero[n]) is None]
    numero = esc["numero"]
    # Sin número: líneas que he apartado por notas, con texto detrás, y que caen después de la escena elegida. Si
    # eran el título de otra, la escena elegida no es la última escrita.
    detras = []
    if not pedido:
        j = vistas.index(esc)
        detras = [("nota", n, t, w) for (n, t, w), lg in zip(apartadas, lugares)
                  if lg > j and w >= MINIMO_PALABRAS and n != numero and n not in sin_decidir
                  and t not in esc["saltadas"]]
        detras += [(x["tipo"], x["numero"], x["t"], x["w"]) for x in sueltas
                   if x["lugar"] > j and x["w"] >= MINIMO_PALABRAS and x["numero"] != numero
                   and x["numero"] not in sin_decidir and x["t"] not in esc["saltadas"] and x["t"] not in esc["raros"]]

    def cabecera_de(e, hacia_delante=False):
        """«2.1 · Nombre», una línea de adorno y debajo el título: es la cabecera de la escena, no otra escena.
        → la línea de antes si lo es; con `hacia_delante`, → e si ella misma es esa cabecera de la que viene detrás."""
        j = vistas.index(e)
        if hacia_delante:
            return e if j + 1 < len(vistas) and cabecera_de(vistas[j + 1]) is e else None
        antes = vistas[j - 1] if j else None
        return (antes if antes and antes["fichero"] == e["fichero"] and antes["numero"] == e["numero"]
                and antes["palabras"] < 10
                and not any(re.search(r"[.!?…][»”\")\]]*\s*$", q) for q in antes["parrafos"]) else None)

    ficha = ficha_de(g, numero)
    if not ficha:
        print(f"✗ La escena {numero} no está en tu guion de escenas ({de_donde}). Comprueba el número del título.")
        return 2
    if not any(n for n, _ in ficha.get("campos", [])):
        print(f"✗ La escena {numero} no tiene ficha en tu guion ({de_donde}): no hay contra qué comprobarla.")
        return 2
    b = _GUION.biblia(dest)["ruta"]
    biblia, recortada = "", False
    if b:
        try:
            biblia = _MAN.texto(b)
        except Exception:                            # noqa: BLE001
            print(f"⚠️ No he podido leer tu biblia «{os.path.basename(b)}»: compruebo la escena solo contra el guion.")
            b = None
        recortada = len(biblia) > TOPE_BIBLIA
        biblia = biblia[:TOPE_BIBLIA]
    reglas = reglas_del_guion(g)
    ficha_txt = ficha_como_texto(ficha)
    sha = {"ficha": _sha_texto(ficha_txt), "escena": _sha_texto(esc["texto"]),
           "biblia": _sha_texto(biblia + "\n\0\n" + reglas), "v": V_INSTRUCCION}
    clave = _sha_texto(json.dumps(sha, sort_keys=True))
    _guardar_json(os.path.join(trabajo(dest), "ultima.json"), {"numero": numero, "cuando": datetime.now().isoformat()})
    previa = _ultima_revision(dest, numero)
    if previa and previa.get("clave") == clave and not rehacer and os.path.exists(previa.get("word") or ""):
        print(f"ESCENA={numero}")
        print(f"✓ Ya verificaste la escena {numero} tal como está, con la misma ficha y la misma biblia: no lo vuelvo "
              "a pagar. Si quieres otra revisión de cero, lanza el comando con --rehacer.")
        print(resumen_chat(previa))
        print("YA=1")
        return 4
    lista_f = _listas(dest, numero, sha["ficha"])
    guardada = _leer_json(lista_f)
    lista = guardada.get("lista") if guardada else None     # la lista es fija, también con --rehacer
    anteriores = (previa or {}).get("items") if previa and previa.get("sha", {}).get("ficha") == sha["ficha"] else []
    heredadas = heredables(lista, anteriores, esc["texto"]) if lista and not rehacer else {}
    opiniones = opiniones_de(lista, anteriores) if lista and not rehacer else {}
    carpeta = en_curso(dest, numero)
    for nombre, texto in (("escena.txt", esc["texto"]), ("ficha.txt", ficha_txt), ("reglas.txt", reglas or
                          "(El guion no trae secciones generales.)"), ("biblia.txt", biblia)):
        _escribir(os.path.join(carpeta, nombre), _texto_para_leer(texto) + "\n")
    for viejo in ("respuesta.json", "intentos.json"):
        with contextlib.suppress(FileNotFoundError):
            os.remove(os.path.join(carpeta, viejo))   # es nuestro y de la vuelta anterior: no es del autor
    prep = {"v": 1, "cuando": datetime.now().isoformat(), "libro": dest, "numero": numero, "clave": clave, "sha": sha,
            "fichero": esc["fichero"], "sha_fichero": _sha(esc["fichero"]), "titulo": esc["titulo"],
            "palabras": esc["palabras"], "origen": esc["origen"], "parrafos": esc["parrafos"],
            "cambios_posibles": bool(con_motor.get(esc["fichero"])) and esc["fichero"].lower().endswith(".docx"),
            "guion": de_donde, "ficha": ficha, "biblia": os.path.basename(b) if b else None,
            "biblia_recortada": recortada, "lista": lista, "heredadas": heredadas, "opiniones": opiniones,
            "preguntar": por_preguntar(lista, heredadas) if lista else None}
    _guardar_json(os.path.join(carpeta, "preparado.json"), prep)
    tokens, minutos = coste(cuenta(biblia) + cuenta(reglas) + cuenta(ficha_txt) + esc["palabras"])
    print(f"ESCENA={numero}")
    print(f"=== VERIFICAR ESCENA {titulo_de_ficha(ficha)} ===")
    if elegida:
        cual = "la última que tengo clara," if sin_decidir or detras or esc["raros"] else "la última que has escrito,"
        print(f"No me has dicho qué escena: cojo {cual} la {numero}.")
        print("ELEGIDA=1")
    print(f"Escena: «{esc['titulo']}», en «{os.path.basename(esc['fichero'])}» ({_miles(esc['palabras'])} palabras).")
    if esc["acaba_en"]:
        print(f"La escena acaba antes de «{esc['acaba_en']}», que tiene estilo de título.")
    sig, corte = esc["siguiente"], None
    if sig and ((sig["frase"] and not esc["frase"]) or not ficha_de(g, sig["numero"])):
        corte = (f"⚠️ La escena acaba en la línea «{sig['titulo']}», que leo como un título. Si es una nota "
                 "tuya, ponla entre paréntesis.")
    elif sig and sum(1 for e in por_numero[sig["numero"]] if e["palabras"] and not cabecera_de(
            e, hacia_delante=True)) > 1:
        corte = (f"⚠️ La escena acaba en la línea «{sig['titulo']}», y hay más de una línea con el número "
                 f"{sig['numero']}. Si esa es una nota tuya y no el título de la siguiente, ponla entre paréntesis.")
    elif sig:
        print(f"La escena acaba antes de «{sig['titulo']}».")
    dudas = []
    por_raro = dict((t, n) for n, t in raros)
    for t in esc["raros"][:3]:
        arreglo = CORTO[0].lower() + CORTO[1:] if cuenta(t) > 14 else _arreglo(por_raro.get(t, "N.M"), t)
        dudas.append(f"⚠️ Dentro de esta escena hay una línea que parece el título de otra, pero no la reconozco "
                     f"como título: «{_cita(t)}». Si lo es, estoy mezclando dos escenas. {arreglo[0].upper() + arreglo[1:]}"
                     f"{'' if arreglo.endswith('.') else '.'}")
    for t in [t for n, t in raros if n == numero and t not in esc["raros"]][:3]:
        dudas.append(f"⚠️ Hay otra línea con el número {numero} y no la reconozco como título: «{_cita(t)}». Si es el "
                     "de esta escena, comprueba que lo que voy a leer es lo que quieres.")
    for x in [x for x in sueltas if x["tipo"] == "pagina" and x["numero"] == numero and x["w"] >= MINIMO_PALABRAS
              and x["lugar"] > 0 and x["t"] not in esc["saltadas"]][:3]:
        dudas.append(f"⚠️ Hay otra línea con el número {numero} que acaba en un número de página y he tomado por "
                     f"línea de índice: «{_cita(x['t'])}», con {_miles(x['w'])} palabras detrás. Si es el título de "
                     "esta escena, quita ese número del final.")
    # Todo lo que he apartado o decidido sin estar seguro, y que cambia lo que voy a leer.
    cabecera = cabecera_de(esc)
    otras = [(e["titulo"], e["palabras"]) for e in por_numero[numero] if e is not esc and e is not cabecera]
    otras += [(t, w) for n, t, w in apartadas if n == numero and t not in esc["saltadas"]]
    for t, w in otras[:3]:
        dudas.append(f"⚠️ Hay otra línea con el número {numero} que no cuento como esta escena: «{t}», con "
                     f"{_miles(w)} palabras detrás. Leo la de {_miles(esc['palabras'])} palabras: si la tuya es otra, "
                     f"deja el número {numero} solo en su título y vuelve a probar.")
    for t in esc["saltadas"][:3]:
        dudas.append(f"⚠️ Dentro de lo que voy a leer hay una línea con número de escena que he tomado por una nota "
                     f"o por una línea de índice: «{t}». Lo que viene detrás lo cuento como parte de esta escena. Si "
                     "no lo es, ponlo bajo un título de capítulo o sácalo del manuscrito y vuelve a probar.")
    if len(esc["saltadas"]) > 3:
        dudas.append(f"⚠️ Y dentro de la escena hay {len(esc['saltadas']) - 3} líneas más así.")
    if titulo_distinto(esc["titulo"], ficha):
        dudas.append(f"⚠️ El título de la escena {numero} en tu libro («{_cita(nombre_en_titulo(esc['titulo']))}») no "
                     f"coincide con el de su ficha en el guion («{_cita(ficha.get('pieza') or '')}»). Puede ser otra "
                     "escena con el mismo número: si el guion y el libro se han separado, la compruebo contra la ficha "
                     "equivocada. Confírmame que es la tuya, o cambia el título de uno de los dos.")
    if corte:
        dudas.append(corte)
    for tipo, n, t, w in detras[:3]:
        if tipo == "nota":
            dudas.append(f"⚠️ He apartado la línea «{_cita(t)}», con {_miles(w)} palabras detrás, porque la tomo por "
                         f"una nota; está después de la escena que voy a leer. Si es el título de otra escena, "
                         f"{_arreglo(n)}, y vuelve a probar.")
        elif tipo == "raro":
            fin = CORTO if cuenta(t) > 14 else f"{_arreglo(n, t)[0].upper() + _arreglo(n, t)[1:]}."
            dudas.append(f"⚠️ Después de la escena que voy a leer hay una línea que parece el título de otra, pero no "
                         f"la reconozco como título: «{_cita(t)}», con {_miles(w)} palabras detrás. {fin} "
                         "Y vuelve a probar.")
        else:
            dudas.append(f"⚠️ Después de la escena que voy a leer hay una línea que acaba en un número de página y he "
                         f"tomado por línea de índice: «{_cita(t)}», con {_miles(w)} palabras detrás. Si es el título "
                         "de otra escena, quita ese número del final y vuelve a probar.")
    for n in sin_decidir:
        dudas.append(f"⚠️ Detrás de esta escena hay texto bajo la {n}, pero ese número está en varias líneas y no sé "
                     f"cuál es la buena. Si querías esa, deja el número {n} solo en su título y vuelve a probar.")
    for d in dudas:
        print(d)
    print(f"Ficha: la de tu guion ({de_donde}).")
    if aviso_guion:
        print(aviso_guion)
    if b:
        print(f"Biblia: «{os.path.basename(b)}» ({_miles(cuenta(biblia))} palabras).")
        if recortada:
            print(f"  ⚠️ Es muy larga: leo sus primeras {_miles(TOPE_BIBLIA)} letras; lo que venga después no lo compruebo.")
    else:
        print("Biblia: no la encuentro en la carpeta. Compruebo la escena contra su ficha y las reglas del guion.")
    if lista:
        hechas = len(heredadas) + sum(1 for i in lista if del_programa(i))
        print(f"↻  Esta ficha ya tiene su lista de {len(lista)} comprobaciones; {hechas} ya están hechas y no se pagan otra vez.")
    print(f"⏱️  Un subagente lee la biblia, la ficha y tu escena: unos {max(3, int(minutos))} a {int(minutos) + 2} minutos y unos {_miles(round(tokens, -4))} tokens.")
    print("No escribo ni una frase de tu libro: te digo lo que falta y, como mucho, te propongo cortes y erratas,")
    print("que solo van a tu Word si me dices que sí (en una versión nueva; la tuya no se toca).")
    if recortada or dudas or tokens > TOKENS_ALTO:
        print("AVISO_SI=1")
    return 0


INSTRUCCION = """Eres el revisor de guion de una novela. El autor ha escrito una escena siguiendo la ficha de su guion y te la pasa para que la COMPRUEBES. Tu trabajo es comprobar, no escribir: el texto de la novela lo escribe solo él.

Tienes las reglas del encargo y las secciones generales del guion, la biblia (si la hay), la ficha de esta escena y la escena.

QUÉ COMPRUEBAS, EN ESTE ORDEN
1. La ficha, comprobación a comprobación (ver «LA LISTA DE COMPROBACIONES»).
2. Las reglas del encargo que afectan a esta pieza: punto de vista, cómo se nombra a los personajes, tiempo verbal, lo que el narrador no puede saber.
3. Los datos contra la biblia y el guion: fechas, horas, nombres, cifras, cuentas atrás.

LA LISTA DE COMPROBACIONES
Un campo de la ficha suele pedir varias cosas a la vez. No des una impresión del campo: contesta, una a una, las cosas concretas que pide. El veredicto de cada campo lo calcula el programa con tus respuestas.
Con la ficha te llega una de estas dos cosas:
a) «HAZ LA LISTA»: la ficha aún no tiene lista. Descompón CADA campo en sus exigencias, una por comprobación, con las palabras de la ficha y sin añadir nada que la ficha no pida. Entre 1 y 8 por campo: no trocees de más y no dejes ninguna exigencia fuera. Cada una es de una clase:
   - hecho: algo que tiene que pasar, estar o decirse en la escena. Se prueba con una cita.
   - literal: una frase que la ficha da entre comillas y pide que esté TAL CUAL (la primera frase, la última línea). En «literal» va la frase, copiada de la ficha. La comprueba el programa. Si la ficha entrecomilla algo solo para describirlo o para dar una idea, no es literal: es un hecho.
   - ausencia: algo que NO puede aparecer. Si son palabras o nombres concretos, van en «prohibido», copiados de la ficha, y lo comprueba el programa. Si no, lo contestas tú.
   - juicio: una cualidad que no se puede probar con una cita (el tono, el ritmo, que algo «dé miedo» o «sea bello»). Es tu opinión, y como opinión se le enseña al autor.
b) «LA LISTA DE ESTA FICHA»: ya está hecha y es fija. No añadas, quites ni cambies ninguna. Contesta, por su número, solo las que te pida.

CÓMO CONTESTAS UNA COMPROBACIÓN
- «cumple»: true o false. No hay término medio: si está a medias, es false y dices qué falta.
- «cita»: LITERAL de la escena, copiada tal cual y de 25 palabras como mucho. Es obligatoria en un hecho que se cumple (sin cita no cuenta) y en una ausencia que no se cumple (la cita es lo que no debía estar). En lo demás, si no hay, vacía.
- «porque»: UNA frase, en términos abstractos, solo si no se cumple o si es un juicio. Si se cumple, vacío.
- En un juicio, si te llega tu opinión anterior, mantenla salvo que haya cambiado el texto que la motivaba.

CÓMO LO DICES
- NUNCA redactes frases, imágenes, giros, réplicas, titulares ni ejemplos que el autor pueda copiar en su novela: ni «orientativos», ni entre comillas, ni entre corchetes. Si los copia, dejan de ser suyos.
  Mal: decirle con qué imagen podría cerrar. Bien: «El cierre explica lo que ella siente; la ficha pide un gesto o un dato».
- Los datos sí se dan, tal cual están en la biblia o en el guion: una fecha, un nombre, una cifra.
- Respeta la voz: una frase sin verbo, una puntuación rara o una repetición pueden ser a propósito. Mira «Tono y estilo» y, si dudas, no lo señales.
- La cifra de palabras de la ficha es orientativa: no pidas alargar la escena para llegar a ella.
- No digas que cumple lo que no cumple, ni busques fallos donde no los hay. Si la escena cumple su ficha, dilo en una línea.

LO QUE PROPONES CAMBIAR EN EL TEXTO («cambios»)
Irá al documento de Word como cambios marcados que el autor acepta o rechaza uno a uno. Solo de estos tipos:
- cortar: quitar palabras o frases que sobran. «nuevo» es el mismo trozo sin lo que sobra, y sin una sola palabra que no estuviera.
- corregir: ortografía, tildes, puntuación, concordancia, erratas. Como mucho, una palabra de función nueva (un artículo, una preposición, un nexo).
- dato: cambiar un dato equivocado (fecha, hora, nombre, cifra) por el correcto según la biblia o el guion. Solo el dato, no la frase.
«original» es el trozo LITERAL de la escena que cambia: corto (lo mínimo, con las palabras de alrededor justas para que solo aparezca una vez) y copiado tal cual. «nuevo» es cómo queda ese trozo; vacío si se quita entero.
No reescribas una frase para dejarla «mejor» ni añadas adjetivos, imágenes o frases: lo que falte va en «indicaciones», no aquí. Si no hay nada que cortar ni corregir, «cambios» va vacío.

DEVUELVE SOLO UN JSON, sin texto antes ni después, con esta forma:
{
  "resumen": "una línea: si la escena cumple su ficha o qué es lo principal que falta",
  "comprobaciones": [
    { "campo": "nombre exacto del campo de la ficha", "pide": "la exigencia, con las palabras de la ficha", "clase": "hecho | literal | ausencia | juicio", "literal": "", "prohibido": [], "cumple": true, "cita": "literal de la escena, o vacío", "porque": "" }
  ],
  "reglas": [ { "regla": "la regla del encargo que se incumple", "cita": "literal de la escena", "porque": "una frase" } ],
  "datos": [ { "en_el_texto": "literal de la escena", "segun": "biblia | guion", "dato": "el dato correcto, tal cual", "porque": "una frase" } ],
  "indicaciones": [ { "campo": "campo de la ficha o regla", "falta": "qué falta o qué falla, en abstracto", "datos": "los datos que el autor necesita, o vacío", "donde": "literal de la escena junto al que iría, o vacío" } ],
  "cambios": [ { "tipo": "cortar | corregir | dato", "original": "trozo literal de la escena", "nuevo": "cómo queda, o vacío", "campo": "campo de la ficha o regla", "porque": "una frase" } ]
}
«comprobaciones»: si te han pedido HACER LA LISTA, cada elemento va como en el ejemplo, por el orden de los campos de la ficha y sin dejar ninguno; si te han dado LA LISTA, cada elemento lleva solo «n» (su número), «cumple», «cita» y «porque», y solo los que te pidan. «reglas» y «datos», solo lo que no cuadra: vacíos si todo cuadra. «indicaciones», como mucho 5, por orden de importancia: lo demás no se dice. «cambios», los que hagan falta y ninguno de relleno."""


def _cargar(dest, numero):
    if not numero:
        return None, "No sé qué escena: lanza antes «preparar»."
    prep = _leer_json(os.path.join(en_curso(dest, numero), "preparado.json"))
    if not prep:
        return None, f"La escena {numero} no está preparada: lanza antes «preparar»."
    return prep, None


def cmd_encargo(ruta, pedido, root):
    dest = destino(ruta)
    numero = _numero(dest, pedido)
    prep, error = _cargar(dest, numero)
    if error:
        print(f"✗ {error}")
        return 2
    carpeta = en_curso(dest, numero)
    n = _intento(carpeta, "encargo")
    if n > INTENTOS:
        print(f"✗ La verificación de la escena {numero} ya ha fallado {INTENTOS} veces. Paro aquí.")
        return 1
    script = shlex.quote(os.path.join(root, "scripts", "hi-escena.py"))
    libro = shlex.quote(dest)
    respuesta = os.path.join(carpeta, "respuesta.json")

    def leer(nombre, etiqueta):
        f = os.path.join(carpeta, nombre)
        return f"   {etiqueta}:\n" + "\n".join("   " + x for x in _MAN.tramos(f, _leer(f)).split("\n"))
    lecturas = [leer("reglas.txt", "Las reglas del encargo y las secciones generales del guion")]
    if prep.get("biblia"):
        aviso = " (muy larga: solo el principio)" if prep.get("biblia_recortada") else ""
        lecturas.append(leer("biblia.txt", f"La biblia «{prep['biblia']}»{aviso}"))
    lecturas.append(leer("ficha.txt", "La ficha de la escena"))
    lecturas.append(leer("escena.txt", f"La escena que ha escrito el autor ({prep['palabras']} palabras)"))
    if prep.get("lista"):
        heredadas = {int(k): v for k, v in (prep.get("heredadas") or {}).items()}
        opiniones = {int(k): v for k, v in (prep.get("opiniones") or {}).items()}
        comprobaciones = lista_para_el_modelo(prep["lista"], heredadas, opiniones, prep.get("preguntar") or [])
    else:
        comprobaciones = HAZ_LA_LISTA
    sin_biblia = ("" if prep.get("biblia") else
                  "\n   No hay biblia: no compruebes datos contra ella. «datos» solo puede llevar lo que contradiga al guion.")
    print("MODELO=opus")
    print(f"TAREA={shlex.quote('escena-' + numero)}")
    print("=== ENCARGO ===")
    print(f"""Trabajas dentro del comando «verificar escena» de HumanInk. No preguntes nada al autor: nadie te va a
contestar. Si te falta algo imprescindible, dilo en tu respuesta final y para.

{INSTRUCCION}

1. Lee ENTEROS, con la herramienta Read, estos ficheros, por estos tramos y en orden, sin saltarte ninguno:{sin_biblia}
{chr(10).join(lecturas)}

2. LAS COMPROBACIONES DE ESTA FICHA:
{comprobaciones}

3. Escribe con la herramienta Write el fichero
   {respuesta}
   con SOLO el JSON que pide la instrucción (sin texto antes ni después).
4. Compruébalo con este bloque de bash:
   python3 {script} comprobar {libro} {shlex.quote(numero)}
   Si no dice «✓», corrige el fichero según lo que diga y vuelve a pasarlo hasta que lo diga.
5. Tu respuesta final es UNA línea: si la escena cumple su ficha o qué es lo principal que falta.""")
    return 0


def _citas_malas(d, escena, lista=None):
    malas = []
    clase_de = {i["n"]: i["clase"] for i in lista or []}

    def mira(donde, c, obligatoria=False):
        c = plano(c)
        if not c:
            if obligatoria:
                malas.append(f"{donde}: falta la cita")
            return
        if cuenta(COMILLAS.sub("", c)) > TOPE_CITA:
            malas.append(f"{donde}: la cita es demasiado larga (25 palabras como mucho)")
        elif not esta_en(c, escena):
            malas.append(f"{donde}: «{c[:80]}» no está tal cual en la escena")
    for k, x in enumerate(d.get("comprobaciones") or [], 1):
        if isinstance(x, dict):
            quien = f"comprobación {x.get('n') or k}"
            n = int(x["n"]) if str(x.get("n", "")).isdigit() else None
            clase = clase_de.get(n) if lista else x.get("clase")
            mira(quien, x.get("cita"), obligatoria=x.get("cumple") is True and clase not in ("juicio", "literal", "ausencia"))
    for k, x in enumerate(d.get("reglas") or [], 1):
        if isinstance(x, dict):
            mira(f"reglas {k}", x.get("cita"))
    for k, x in enumerate(d.get("datos") or [], 1):
        if isinstance(x, dict):
            mira(f"datos {k}", x.get("en_el_texto"))
    for k, x in enumerate(d.get("indicaciones") or [], 1):
        if isinstance(x, dict):
            mira(f"indicaciones {k} («donde»)", x.get("donde"))
    for k, x in enumerate(d.get("cambios") or [], 1):
        if isinstance(x, dict):
            mira(f"cambios {k} («original»)", x.get("original"), obligatoria=True)
    return malas


def cmd_comprobar(ruta, pedido):
    dest = destino(ruta)
    numero = _numero(dest, pedido)
    prep, error = _cargar(dest, numero)
    if error:
        print(f"✗ {error}")
        return 2
    carpeta = en_curso(dest, numero)
    f = os.path.join(carpeta, "respuesta.json")
    if not os.path.exists(f):
        print(f"✗ No encuentro {f}. Escríbelo con la herramienta Write.")
        return 1
    d = _GUION.json_de(_leer(f))
    if not d or not isinstance(d.get("comprobaciones"), list):
        print("✗ El fichero no es un JSON con «comprobaciones» (una lista). Escribe SOLO el JSON que pide la instrucción.")
        return 1
    problemas = []
    campos = [n for n, _ in prep["ficha"]["campos"] if n]
    if prep.get("lista"):
        pedidas = set(prep.get("preguntar") or [])
        dadas = {int(x["n"]) for x in d["comprobaciones"] if isinstance(x, dict) and str(x.get("n", "")).isdigit()}
        if pedidas - dadas:
            problemas.append("faltan las comprobaciones " + ", ".join(str(n) for n in sorted(pedidas - dadas)))
        for x in d["comprobaciones"]:
            if isinstance(x, dict) and str(x.get("n", "")).isdigit() and int(x["n"]) in pedidas \
                    and not isinstance(x.get("cumple"), bool):
                problemas.append(f"la comprobación {x['n']} no dice «cumple»: true o false")
    else:
        claves = {sin_acentos(n): n for n in campos}
        vistos = {claves.get(sin_acentos(x.get("campo"))) for x in d["comprobaciones"] if isinstance(x, dict)}
        faltan = [n for n in campos if n not in vistos]
        if faltan:
            problemas.append("faltan comprobaciones de estos campos de la ficha: " + ", ".join(f"«{n}»" for n in faltan))
        raros = sorted({plano(x.get("campo")) for x in d["comprobaciones"]
                        if isinstance(x, dict) and sin_acentos(x.get("campo")) not in claves})
        if raros:
            problemas.append("estos campos no están en la ficha (usa su nombre exacto: "
                             + ", ".join(f"«{n}»" for n in campos) + "): " + ", ".join(f"«{n}»" for n in raros))
        sin = [k for k, x in enumerate(d["comprobaciones"], 1)
               if isinstance(x, dict) and (not plano(x.get("pide")) or not isinstance(x.get("cumple"), bool))]
        if sin:
            problemas.append("a estas comprobaciones les falta «pide» o «cumple» (true o false): "
                             + ", ".join(str(k) for k in sin))
    problemas += _citas_malas(d, "\n\n".join(prep["parrafos"]), prep.get("lista"))
    if not problemas:
        print("✓ La respuesta está bien: las citas están en la escena y no falta ninguna comprobación.")
        return 0
    n = _intento(carpeta, "comprobar")
    if n >= ACEPTAR_DESDE:
        print("✓ Vale así, con avisos (lo que no cuadra no cuenta como prueba):")
        for p in problemas[:12]:
            print(f"   ⚠️ {p}")
        return 0
    print("✗ Corrige esto y vuelve a pasarlo:")
    for p in problemas[:20]:
        print(f"   - {p}")
    if len(problemas) > 20:
        print(f"   … y {len(problemas) - 20} más.")
    print("   Las citas se copian TAL CUAL de la escena (puedes saltarte un trozo con «[…]»).")
    return 1


# --- El Word de la verificación ------------------------------------------------------------------------
ICONO = {"cumple": "✅", "a_medias": "🟡", "falta": "❌", None: "⚪"}
DICHO = {"cumple": "cumple", "a_medias": "a medias", "falta": "falta", None: "sin comprobar"}
MARCA = {"si": "✓", "no": "✗", "sin_prueba": "?", "sin_respuesta": "·", "opinion_si": "✓", "opinion_no": "✗"}


def _md(t):
    return _GUION._seguro(plano(t).replace("*", "∗"))


def informe_md(r, prep, fecha=None):
    f = prep["ficha"]
    titulo = (prep.get("titulo_libro") or "").strip()
    l = [f"**{titulo + ' — ' if titulo else ''}Verificación de la escena {f['numero']}**",
         f"# Escena {titulo_de_ficha(f)}",
         _md(f"Comprobada el {_GUION._dia(fecha)} contra su ficha de {prep['guion']}"
             + (f" y la biblia «{prep['biblia']}»" if prep.get("biblia") else " (sin biblia)")
             + f". La escena tiene {_miles(prep['palabras'])} palabras, en «{os.path.basename(prep['fichero'])}»."),
         f"**En una línea.** {_md(r['resumen'] or 'Sin resumen.')}",
         "Esto comprueba tu escena: no la escribe. Lo que falta se dice en abstracto, para que lo escribas tú.",
         "# 1. La ficha, campo a campo"]
    cr = r["campos_resumen"]
    l.append(_md(f"{cr['cumple']} de {cr['total']} campos cumplen; {cr['a_medias']} a medias; {cr['falta']} faltan"
                 + (f"; {cr['opinion']} son una opinión del revisor" if cr["opinion"] else "")
                 + (f"; {cr['sin_veredicto']} sin comprobar" if cr["sin_veredicto"] else "") + "."))
    for v in r["campos"]:
        tipo = " (opinión)" if v["opinion"] else ""
        l.append(f"## {ICONO[v['veredicto']]} {v['campo']} — {DICHO[v['veredicto']]}{tipo}")
        if v["porque"]:
            l.append(_md(v["porque"]))
        for i in v["comprobaciones"]:
            extra = ""
            if i.get("cita") and i["estado"] in ("si", "opinion_si"):
                extra = f" — «{plano(i['cita'])}»"
            elif i.get("porque"):
                extra = f" — {plano(i['porque'])}"
            quien = " (lo comprueba el programa)" if i.get("por") == "programa" else (
                " (ya comprobado antes)" if i.get("por") == "anterior" else "")
            pide = "lo que pide el campo" if i["pide"] == ENTERO else i["pide"]
            l.append(f"- {MARCA[i['estado']]} {_md(pide)}{quien}{_md(extra)}")
    if r["reglas"]:
        l.append("# 2. Las reglas del encargo")
        for x in r["reglas"]:
            l.append(f"- **{_md(x['regla'] or 'Regla')}.** {_md(x['porque'])}" + (f" En el texto: «{_md(x['cita'])}»." if x["cita"] else ""))
    if r["datos"]:
        l.append("# 3. Los datos")
        for x in r["datos"]:
            l.append(f"- {'En el texto: «' + _md(x['en_el_texto']) + '». ' if x['en_el_texto'] else ''}"
                     f"Según {'el guion' if x['segun'] == 'guion' else 'la biblia'}: **{_md(x['dato'])}**. {_md(x['porque'])}")
    if r["indicaciones"]:
        l.append("# 4. Lo principal que falta")
        for k, x in enumerate(r["indicaciones"], 1):
            l.append(f"**{k}. {_md(x['campo'] or 'Ficha')}.** {_md(x['falta'])}"
                     + (f" Datos: {_md(x['datos'])}." if x["datos"] else "")
                     + (f" Iría junto a: «{_md(x['donde'])}»." if x["donde"] else ""))
        if r["mas_indicaciones"]:
            l.append(_md(f"Hay {r['mas_indicaciones']} cosa(s) más, menos importantes: arregla primero estas."))
    if r["cambios"]:
        cr = r["cambios_resumen"]
        l.append("# 5. Cortes y erratas que te propongo")
        l.append(_md("Solo cortes, erratas y datos: ninguna frase nueva. Si los quieres, pídeselo a HumanInk y van a una "
                     "versión NUEVA de tu manuscrito como cambios marcados, que aceptas o rechazas uno a uno en Word."))
        nombre = {"cortar": "Cortar", "corregir": "Corregir", "dato": "Dato"}
        for c in r["cambios"]:
            queda = f"«{_md(c['nuevo'])}»" if c["nuevo"] else "(fuera)"
            l.append(f"- **{nombre[c['tipo']]}.** «{_md(c['original'])}» → {queda}." + (f" {_md(c['porque'])}" if c["porque"] else ""))
        l.append(_md(f"Palabras que no serían tuyas: {cr['palabras_no_tuyas']} de {cr['palabras_finales']} "
                     f"({str(cr['pct']).replace('.', ',')} %)."))
    if r.get("frases_quitadas"):
        l.append(_md(f"Nota: el revisor escribió {r['frases_quitadas']} frase(s) entre comillas que no son tuyas ni de tus "
                     "documentos; las he quitado («…») para que ninguna acabe en tu libro."))
    return "\n\n".join(l) + "\n"


def resumen_chat(rev, con_cambios=False):
    r, prep = rev["resultado"], rev["preparado"]
    cr = r["campos_resumen"]
    l = [f"🔎 **Escena {titulo_de_ficha(prep['ficha'])}** — {r['resumen'] or 'verificada'}",
         f"Ficha: {cr['cumple']} de {cr['total']} campos cumplen, {cr['a_medias']} a medias, {cr['falta']} faltan"
         + (f" ({cr['opinion']} son opinión)" if cr["opinion"] else "") + "."]
    for v in r["campos"]:
        if v["veredicto"] != "cumple":
            l.append(f"- {ICONO[v['veredicto']]} {v['campo']}: {v['porque'] or DICHO[v['veredicto']]}")
    if r["reglas"]:
        l.append(f"Reglas del encargo que no cuadran: {len(r['reglas'])}.")
    if r["datos"]:
        l.append(f"Datos que no cuadran con la biblia o el guion: {len(r['datos'])}.")
    if r["indicaciones"]:
        l.append("Lo principal que falta:")
        l += [f"{k}. {x['campo'] + ': ' if x['campo'] else ''}{x['falta']}" for k, x in enumerate(r["indicaciones"], 1)]
    c = r["cambios_resumen"]
    if c["total"]:
        partes = [f"{c['cortar']} corte(s)" if c["cortar"] else "", f"{c['corregir']} errata(s)" if c["corregir"] else "",
                  f"{c['dato']} dato(s)" if c["dato"] else ""]
        que = f"Te propongo {c['total']} cambio(s) pequeños ({', '.join(p for p in partes if p)})"
        if not rev["preparado"].get("cambios_posibles"):
            l.append(f"{que}, pero no puedo marcarlos en tu manuscrito (no es un Word, o falta el módulo lxml): "
                     "están en el Word de la verificación, para que los hagas tú.")
        elif con_cambios:
            # Dijo «--cambios»: ya dijo que sí. Lo que pasa a continuación es lo que se cuenta, no una promesa de no tocar.
            l.append(f"{que}. Como has pedido --cambios, te los marco ahora en una versión nueva de tu manuscrito: "
                     "la tuya no se toca.")
        else:
            l.append(f"{que}: no tocan tu Word si no me dices que sí.")
    l.append(f"Word: {rev['word']}")
    return "\n".join(l)


def _ruta_informe(dest, numero):
    carpeta = os.path.join(dest, "HumanInk")
    k = 1
    while os.path.exists(os.path.join(carpeta, f"verificacion-escena-{numero}-{k}.docx")):
        k += 1
    return os.path.join(carpeta, f"verificacion-escena-{numero}-{k}.docx")


def cmd_cerrar(ruta, pedido, con_cambios=False):
    dest = destino(ruta)
    numero = _numero(dest, pedido)
    prep, error = _cargar(dest, numero)
    if error:
        print(f"✗ {error}")
        return 2
    carpeta = en_curso(dest, numero)
    d = _GUION.json_de(_leer(os.path.join(carpeta, "respuesta.json"))) if os.path.exists(
        os.path.join(carpeta, "respuesta.json")) else None
    if not d or not isinstance(d.get("comprobaciones"), list):
        print("✗ El subagente no ha dejado su respuesta (o no se entiende). Relanza el comando: sigo desde aquí.")
        return 2
    escena = "\n\n".join(prep["parrafos"])
    fuentes = [_leer(os.path.join(carpeta, n)) for n in ("biblia.txt", "reglas.txt", "ficha.txt")]
    r, nueva = repasar(d, prep, escena, fuentes, prep["parrafos"], prep.get("lista"))
    if nueva:
        _crear_sin_pisar(_listas(dest, numero, prep["sha"]["ficha"]), json.dumps(
            {"v": 1, "cuando": datetime.now().isoformat(), "escena": numero, "ficha_sha256": prep["sha"]["ficha"],
             "verificacion": V_INSTRUCCION, "lista": nueva}, ensure_ascii=False, indent=2) + "\n")
    g = _GUION.guion_de(dest) or {}
    prep["titulo_libro"] = g.get("titulo") or ""
    os.makedirs(os.path.join(dest, "HumanInk"), exist_ok=True)
    salida = _ruta_informe(dest, numero)
    try:
        _motor("crear").crear(informe_md(r, prep), salida)
    except Exception as ex:                          # noqa: BLE001
        print(f"✗ No he podido hacer el Word de la verificación ({ex}). Avisa a Rais con este mensaje.")
        return 1
    rev = {"v": 1, "cuando": datetime.now().isoformat(), "numero": numero, "clave": prep["clave"], "sha": prep["sha"],
           "word": salida, "items": r["items"], "resultado": {k: v for k, v in r.items() if k != "items"},
           "preparado": {k: prep[k] for k in ("numero", "fichero", "sha_fichero", "titulo", "palabras", "origen",
                                              "parrafos", "cambios_posibles", "guion", "ficha", "biblia")}}
    k = len(_revisiones(dest, numero)) + 1
    while not _crear_sin_pisar(os.path.join(trabajo(dest), "revisiones", f"{numero}-{k}.json"),
                               json.dumps(rev, ensure_ascii=False, indent=2) + "\n"):
        k += 1
    print(resumen_chat(rev, con_cambios))
    print(f"CAMBIOS={len(r['cambios']) if prep.get('cambios_posibles') else 0}")
    print(f"OUT_DOCX={shlex.quote(salida)}")
    return 0


def _corre(args):
    p = subprocess.run([sys.executable] + args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout, p.stderr


def _aplicar(src, out, ints, carpeta, nombre):
    f = os.path.join(carpeta, nombre)
    _guardar_json(f, ints)
    code, so, se = _corre([os.path.join(OOXML, "intervene.py"), src, out, "--lote", f, "--marcado", "--activar-track", "--autor", FIRMA, "--json"])
    try:
        inf = json.loads(so[so.find("{"):so.rfind("}") + 1])
    except ValueError:
        inf = {"aplicadas": 0, "fallidas": len(ints), "error": (se or so).strip()[-300:]}
    return code, inf


def cmd_cambios(ruta, pedido):
    dest = destino(ruta)
    numero = _numero(dest, pedido)
    rev = _ultima_revision(dest, numero) if numero else None
    if not rev:
        print("✗ No hay ninguna verificación de esta escena: primero verifícala.")
        return 2
    prep, r = rev["preparado"], rev["resultado"]
    cambios = r.get("cambios") or []
    if not cambios:
        print("✓ Esta verificación no propone ningún cambio en el texto: no hay nada que poner.")
        return 0
    if not prep.get("cambios_posibles"):
        print("✗ No puedo poner cambios marcados en este manuscrito (no es un Word, o falta el módulo lxml).")
        return 2
    src = prep["fichero"]
    if not os.path.exists(src) or _sha(src) != prep["sha_fichero"]:
        print(f"✗ «{os.path.basename(src)}» ha cambiado desde que verifiqué la escena: vuelve a verificarla y te "
              "propongo los cambios sobre lo que tienes ahora.")
        return 2
    carpeta = en_curso(dest, numero)
    out = nueva_version(src)
    ints, puestos, fallidos = lote(prep["origen"], cambios)
    usado = "fino"
    if fallidos:
        ints, puestos, fallidos = lote_por_parrafo(prep["origen"], cambios)
        usado = "por párrafo"
    if not ints:
        print("✗ No he podido situar ningún cambio en tu Word. No he hecho nada.")
        return 1
    code, inf = _aplicar(src, out, ints, carpeta, "lote.json")
    if (code != 0 or inf.get("fallidas")) and usado == "fino":
        with contextlib.suppress(FileNotFoundError):
            os.remove(out)                           # es nuestro y recién hecho: se rehace por párrafos
        ints, puestos, fallidos = lote_por_parrafo(prep["origen"], cambios)
        usado = "por párrafo"
        code, inf = _aplicar(src, out, ints, carpeta, "lote-por-parrafo.json") if ints else (1, {"aplicadas": 0})
    if code != 0 or not inf.get("aplicadas") or not os.path.exists(out):
        with contextlib.suppress(FileNotFoundError):
            os.remove(out)
        print(f"✗ El motor no ha podido poner los cambios ({inf.get('error') or 'ninguno se ha aplicado'}). "
              "Tu Word está como estaba.")
        return 1
    code, so, _ = _corre([os.path.join(OOXML, "verify_docx.py"), out, "--base", src, "--json"])
    if code != 0:
        os.remove(out)                               # es nuestro: no se deja un Word que no pasa la comprobación
        print("✗ El Word con los cambios no ha pasado la comprobación del motor. No lo dejo; tu Word está como estaba. "
              "Avisa a Rais con este mensaje.")
        return 1
    if _sha(src) != prep["sha_fichero"]:
        print("✗ Tu Word ha cambiado mientras trabajaba. Avisa a Rais con este mensaje.")
        return 1
    print(f"✓ Cambios marcados: {os.path.basename(out)}")
    print(f"  {inf.get('aplicadas')} cambio(s) puestos de {len(cambios)}, firmados «{FIRMA}»: en Word los aceptas o "
          "rechazas uno a uno (Revisar → Cambios).")
    no_puestos = (len(cambios) - len(puestos)) + int(inf.get("fallidas") or 0)
    if no_puestos > 0:
        print(f"⚠️ {no_puestos} no los he podido situar: están en el Word de la verificación, para que los hagas tú.")
    print(f"  Tu manuscrito «{os.path.basename(src)}» no se ha tocado.")
    print(f"OUT_DOCX={shlex.quote(out)}")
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
    resto = [a for i, a in enumerate(argv[2:], 2) if not a.startswith("--") and argv[i - 1] != "--root"]
    pedido = numero_pedido(" ".join(resto))
    if orden == "preparar":
        return cmd_preparar(ruta, pedido, "--rehacer" in argv)
    if orden == "encargo":
        return cmd_encargo(ruta, pedido, _opcion(argv, "--root", os.path.dirname(AQUI)))
    if orden == "comprobar":
        return cmd_comprobar(ruta, pedido)
    if orden == "cerrar":
        return cmd_cerrar(ruta, pedido, "--cambios" in argv)
    if orden == "cambios":
        return cmd_cambios(ruta, pedido)
    print(f"✗ No conozco «{orden}». Mira: hi-escena.py --help")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
