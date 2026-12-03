#!/usr/bin/env python3
"""Qué es el libro y con qué vara se lee: tipo de obra, género o clase de ensayo (28-nov-2026).

Rais, 28-nov: «que cuando haces los informes puedas definir o se adapte al género. Primero si es
ficción o no ficción, qué tipo de ensayo y qué tipo de género. Esto lo tenemos en Writing Coach».

Es el traslado al plugin de dos tablas del Writing Coach (humanink-word, companion/tipos.mjs y
companion/generos.mjs): cada TIPO de obra tiene sus seis dimensiones y los documentos que se levantan
antes de opinar; cada GÉNERO de ficción, su lente de estructura, lo que exige y lo que NO es un
defecto en él, y si tiene columna en la matriz del BPS. Lo nuevo aquí son las CLASES DE ENSAYO: un
libro de liderazgo no se lee como uno de divulgación ni como uno de filosofía.

La vara es fija (M-13): el tipo y el género cambian QUÉ se mira, no cuánto se exige.

De dónde sale la respuesta, por este orden:
  1. lo que el autor escribe en el comando (--tipo, --genero/--genre, --ensayo/--clase), si quien
     llama pide `--guardar` (los informes): se guarda. Sin `--guardar` (el analista, cuyo `--genre`
     es el MERCADO que estudia) manda antes lo que ya dijo el autor de su libro, en `obra.json`;
  2. `obra.json` en la carpeta del libro, que dejó un comando anterior. Con la ruta de UN fichero,
     la entrada de ese libro: una carpeta con dos novelas no comparte género (equipo rojo, 28-nov-2026);
  3. la línea «Género:» de la biblia (biblia.md o biblia.docx; la del « (N)» más alto): se usa como PROPUESTA y se dice;
  4. nada: el bloque dice FALTA y trae las preguntas, que se hacen una sola vez.

Uso:
  hi-obra.py <carpeta> ["$ARGUMENTS"] [--guardar] el bloque OBRA, para el informe (--guardar: lo del comando se queda)
  hi-obra.py <carpeta> ["$ARGUMENTS"] --shell    TIPO=… GENERO=… CLASE=… OBRA_ORIGEN=… (para eval)
  hi-obra.py guardar <carpeta> --tipo novela --genero negra
  hi-obra.py guardar <carpeta> --tipo ensayo --clase empresa
  hi-obra.py guardar <carpeta> --genero "otro: novela coral de sanación"
"""
import json
import os
import re
import shlex
import sys
import unicodedata
import zipfile
from datetime import date
from xml.etree import ElementTree as ET

for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")

FICHERO = "obra.json"

# --- Las lentes de estructura (generos.mjs) --------------------------------------------------------
LENTES = {
    "trama": ("Trama (Save the Cat y actos)",
              "Lee la estructura con Save the Cat, los actos y los arcos de 5 u 8 puntos, y mapea los capítulos a sus beats. "
              "En este género, el gancho temprano, la escalada de lo que está en juego y los cierres de capítulo con impulso "
              "son exigencias del lector."),
    "literaria": ("Diseño propio de la obra",
                  "NO mapees la estructura a Save the Cat ni a beats, y no la juzgues por ellos. Léela por su propio diseño: "
                  "la progresión emocional o temática, los motivos que vuelven, el manejo del tiempo y del punto de vista. "
                  "No exijas gancho temprano ni cierres con gancho: un cierre abierto o contemplativo no es un defecto si la "
                  "obra lo busca. Sí señala lo que no funcione dentro de su propio diseño."),
    "acumulativa": ("Coral y acumulativa",
                    "NO mapees la estructura a Save the Cat ni a beats, y no la juzgues por ellos. La estructura es coral y "
                    "acumulativa: el sentido se construye por capas, símbolos y voces, sin un protagonista único obligatorio "
                    "ni un antagonista clásico. El ritmo contemplativo es una elección, y un cierre sin gancho no es un "
                    "defecto. Juzga la coherencia simbólica, la progresión por acumulación, la claridad del mundo interior y "
                    "si cada voz aporta algo que las demás no."),
}

# --- Los géneros de ficción (generos.mjs). bps = columna de la matriz del §9.bis, o None -------------
GENEROS = {
    "thriller": dict(nombre="Thriller y suspense", lente="trama", bps="Thriller/Suspense",
                     exige="gancho temprano, escalada de lo que está en juego, pistas justas, cierres de capítulo con impulso",
                     perdona="prosa funcional al servicio del ritmo"),
    "negra": dict(nombre="Novela negra", lente="trama", bps="Novela negra",
                  exige="atmósfera, investigación creíble, mirada sobre la sociedad",
                  perdona="finales amargos o sin resolución completa"),
    "romantica": dict(nombre="Romántica", lente="trama", bps="Romántica",
                      exige="el arco de la relación, obstáculos creíbles, un final emocionalmente satisfactorio",
                      perdona="una trama previsible en su esqueleto"),
    "fantasia": dict(nombre="Fantasía y ciencia ficción de género", lente="trama", bps=None,
                     exige="reglas del mundo coherentes, sentido de la maravilla, lo que está en juego",
                     perdona="la exposición del mundo, si está dosificada"),
    "historica": dict(nombre="Histórica", lente="trama", bps=None,
                      exige="rigor de época, ambientación, voces creíbles para su tiempo",
                      perdona="un ritmo más pausado"),
    "terror": dict(nombre="Terror", lente="trama", bps=None,
                   exige="atmósfera, escalada del miedo, una amenaza que se sienta",
                   perdona="finales ambiguos"),
    "literaria": dict(nombre="Literaria", lente="literaria", bps="Literaria",
                      exige="voz, profundidad, una forma con sentido",
                      perdona="una trama mínima y un ritmo pausado"),
    "visionaria": dict(nombre="Ficción visionaria y simbólica", lente="acumulativa", bps=None,
                       exige="coherencia simbólica, un mundo interior claro, progresión por acumulación",
                       perdona="el ritmo contemplativo, la estructura coral, los cierres sin gancho, la ausencia de antagonista clásico"),
    "autoficcion": dict(nombre="Autoficción", lente="literaria", bps=None,
                        exige="verdad y distancia del narrador, un arco de comprensión",
                        perdona="una estructura fragmentaria"),
    "otro": dict(nombre="Otro (lo describe el autor)", lente=None, bps=None, exige=None, perdona=None),
}

# --- Las clases de ensayo (NUEVO, 28-nov) -------------------------------------------------------------
# Lo que cada clase exige, lo que en ella NO es un defecto y por dónde se vende. Las dimensiones son las
# del tipo «ensayo»; la clase cambia el peso de cada una y la lectura del mercado.
CLASES = {
    "divulgacion": dict(nombre="Divulgación (ciencia, salud, psicología, historia contada al gran público)",
                        exige="rigor, fuentes que se puedan citar, explicar sin traicionar la idea, ejemplos que se recuerden",
                        perdona="simplificar lo técnico si se dice, el tono cercano, la anécdota como puerta de entrada",
                        canal="librería y prensa; el autor como experto reconocible"),
    "desarrollo": dict(nombre="Desarrollo personal y autoayuda",
                       exige="una promesa clara al lector, un método que se pueda seguir, casos y ejercicios aplicables, la transformación que se promete",
                       perdona="repetir la idea central para fijarla, el tú directo, la historia del autor como hilo",
                       canal="marca personal, comunidad y Amazon antes que librería"),
    "empresa": dict(nombre="Empresa, liderazgo y negocio",
                    exige="una tesis aplicable, un marco propio con nombre, casos reales con datos, qué hace el lector el lunes",
                    perdona="la experiencia del autor como fuente principal, listas y esquemas, el registro práctico",
                    canal="marca personal, conferencias y empresas; el libro como tarjeta de visita"),
    "ideas": dict(nombre="Ensayo de ideas (pensamiento, filosofía, crítica cultural)",
                  exige="una tesis propia, un argumento que avanza, contraargumentos tomados en serio, una voz",
                  perdona="la digresión con sentido, pocas cifras, la erudición al servicio de la idea",
                  canal="librería y prensa cultural; editoriales de ensayo"),
    "cronica": dict(nombre="Crónica, periodismo narrativo e historia",
                    exige="rigor documental, escenas reconstruidas con fuentes, personas reales tratadas con justicia",
                    perdona="el orden cronológico, el ritmo pausado, la acumulación de detalle",
                    canal="librería y prensa"),
    "espiritualidad": dict(nombre="Espiritualidad y bienestar",
                           exige="coherencia interna, experiencia vivida, una práctica que el lector pueda hacer, respeto por el lector",
                           perdona="el lenguaje simbólico, la falta de evidencia científica si el libro no la promete",
                           canal="comunidad, talleres y marca personal"),
    "otro": dict(nombre="Otro (lo describe el autor)", exige=None, perdona=None, canal=None),
}

# --- Los tipos de obra (tipos.mjs) --------------------------------------------------------------------
TIPOS = {
    "novela": dict(nombre="Novela", ficcion=True, bps=True,
                   dimensiones=["Estructura", "Trama y subtramas", "Personajes", "Punto de vista", "Ritmo y escenas", "Voz y estilo"],
                   previos=["mapa de personajes", "línea temporal", "hilos abiertos", "promesas al lector"]),
    "relatos": dict(nombre="Relatos", ficcion=True, bps=True,
                    dimensiones=["Unidad del conjunto", "Arranques y cierres", "Personajes", "Variedad entre piezas", "Ritmo interno", "Voz y estilo"],
                    previos=["inventario de piezas con su extensión", "qué las une", "personajes recurrentes"]),
    "guion": dict(nombre="Guion", ficcion=True, bps=False,
                  dimensiones=["Estructura", "Escenas", "Personajes", "Diálogo", "Acción y visualidad", "Formato"],
                  previos=["escaleta de secuencias", "mapa de personajes", "qué se ve y qué se dice"]),
    "ensayo": dict(nombre="Ensayo", ficcion=False, bps=False,
                   dimensiones=["Tesis", "Flujo del argumento", "Evidencia", "Claridad", "Coherencia", "Persuasión"],
                   previos=["la tesis en una frase", "mapa de argumentos", "inventario de evidencias con su fuente"]),
    "memorias": dict(nombre="Memorias", ficcion=False, bps=False,
                     dimensiones=["Arco del narrador", "Verdad y distancia", "Personas", "Escenas", "Estructura", "Voz y estilo"],
                     previos=["línea temporal", "quién es quién", "qué aprendió el narrador"]),
    "manual": dict(nombre="Manual práctico", ficcion=False, bps=False,
                   dimensiones=["Promesa", "Progresión", "Ejercicios", "Claridad", "Utilidad", "Índice y estructura"],
                   previos=["la promesa al lector", "índice con el salto de cada capítulo", "inventario de ejercicios"]),
}
CON_GENERO = ("novela", "relatos")


def llano(t):
    t = unicodedata.normalize("NFD", str(t or "").lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn").strip()


# Lo que un autor escribe a mano («--genero "autoayuda"», «Género principal: thriller psicológico»).
# El orden importa: «fantasía simbólica» es visionaria y no fantasía de género (el caso de Elisa B.
# Carreres, 24-sep), y «ciencia ficción» no es divulgación.
SINONIMOS_GENERO = [
    (r"visionari|simbolic|metafisic|mistic|sanadora", "visionaria"),
    (r"autoficcion", "autoficcion"),
    (r"thriller|suspense|intriga|policiac", "thriller"),
    (r"negra|noir|detectivesc|crimen", "negra"),
    (r"romant|romance|amor", "romantica"),
    (r"fantasia|ciencia ficcion|sci-?fi|space opera|distopi|steampunk", "fantasia"),
    (r"historic", "historica"),
    (r"terror|horror|miedo", "terror"),
    (r"literari|narrativa contemporanea", "literaria"),
]
# Las palabras FUERTES dicen no ficción solas («autoayuda sobre el amor» no es romántica); las DÉBILES
# solo cuentan si ningún género casa («thriller psicológico» es un thriller, no divulgación de psicología).
SINONIMOS_CLASE = [
    (r"autoayuda|desarrollo personal|crecimiento personal|self-?help", "desarrollo", True),
    (r"liderazgo|empresa|negocio|management|emprend|direccion de equipos", "empresa", True),
    (r"divulga|neurocien", "divulgacion", True),
    (r"cronica|periodis|reportaje|true crime|no ficcion narrativa|(?<!auto)biograf", "cronica", True),
    (r"filosof|critica cultural|ensayo de ideas|ensayo literario", "ideas", True),
    (r"espiritual|meditaci|mindfulness", "espiritualidad", True),
    (r"motivaci|habitos|marketing|ventas|finanzas|productividad", "empresa" , False),
    (r"bienestar|sanacion|chaman|energia", "espiritualidad", False),
    (r"pensamiento|politic", "ideas", False),
    (r"ciencia(?! ?ficcion)|salud|psicolog|nutrici|medicina|historia de", "divulgacion", False),
]
OTRO = re.compile(r"^otro\s*:\s*(.*)$", re.I | re.S)


def interpretar(texto, campo=None):
    """Un texto libre → (tipo, genero, clase, descripcion). Lo que no casa con nada es «otro», SIN tipo:
    «poesía» o «humor» no dicen si el libro es ficción, y antes se leían como novela (equipo rojo,
    28-nov-2026). `completar` lo deja en nada y el bloque pregunta.

    «otro: …» es la respuesta del autor a la pregunta del género (que solo se hace a novela y relatos)
    o a la de la clase de ensayo (`campo="clase"`): ahí el tipo sí se sabe."""
    t = str(texto or "").strip()
    if not t:
        return None
    low = llano(t)
    m = OTRO.match(t)
    if m:
        desc = m.group(1).strip()[:200] or None
        if campo == "clase":
            return dict(tipo="ensayo", genero=None, clase="otro", descripcion=desc)
        tipo = "relatos" if re.search(r"relatos|cuentos", llano(desc)) else "novela"
        return dict(tipo=tipo, genero="otro", clase=None, descripcion=desc)
    if low in TIPOS:
        return dict(tipo=low, genero=None, clase=None, descripcion=None)
    if low in GENEROS:
        return dict(tipo=None, genero=low, clase=None, descripcion=None)
    if low in CLASES:
        return dict(tipo="ensayo", genero=None, clase=low, descripcion=None)
    no_ficcion = re.search(r"no ficcion|no-ficcion|nonfiction|non-fiction|ensayo", low)
    ficcion = (re.search(r"novela|ficcion|relato|cuento", low) and not no_ficcion)
    if re.search(r"guion (de cine|cinematograf|de television|de serie)|screenplay|guion de largometraje", low):
        return dict(tipo="guion", genero=None, clase=None, descripcion=t)
    tipo = "relatos" if re.search(r"relatos|cuentos", low) else None
    genero = next((g for pat, g in SINONIMOS_GENERO if re.search(pat, low)), None)
    if not ficcion:
        if re.search(r"\bmemorias\b|autobiograf", low):
            return dict(tipo="memorias", genero=None, clase=None, descripcion=t)
        if re.search(r"\bmanual\b|guia practica|paso a paso|cuaderno de ejercicios|how-?to", low):
            return dict(tipo="manual", genero=None, clase=None, descripcion=t)
        fuerte = next((c for pat, c, f in SINONIMOS_CLASE if f and re.search(pat, low)), None)
        debil = next((c for pat, c, f in SINONIMOS_CLASE if not f and re.search(pat, low)), None)
        clase = fuerte or (None if genero and not no_ficcion else debil)
        if clase or no_ficcion:
            return dict(tipo="ensayo", genero=None, clase=clase or "otro", descripcion=t)
    if genero:
        return dict(tipo=tipo or "novela", genero=genero, clase=None, descripcion=t)
    if ficcion:
        return dict(tipo=tipo or "novela", genero="otro", clase=None, descripcion=t)
    return dict(tipo=None, genero="otro", clase=None, descripcion=t)


def completar(o):
    """El tipo que falta se deduce: un género pide novela; una clase, ensayo. Pero «otro» sin tipo no
    pide nada: no se sabe si es ficción. Y lo que no está en las tablas (un obra.json escrito a mano,
    de otra versión) no rompe el informe: un género o una clase desconocidos son «otro»; un tipo
    desconocido, nada (equipo rojo, 28-nov-2026)."""
    if not o:
        return None
    o = dict(o)
    if o.get("tipo") not in TIPOS:
        o["tipo"] = None
    if o.get("genero") and o["genero"] not in GENEROS:
        o["descripcion"] = o.get("descripcion") or o["genero"]
        o["genero"] = "otro"
    if o.get("clase") and o["clase"] not in CLASES:
        o["descripcion"] = o.get("descripcion") or o["clase"]
        o["clase"] = "otro"
    if not o.get("tipo"):
        if o.get("clase"):
            o["tipo"] = "ensayo"
        elif o.get("genero") and o["genero"] != "otro":
            o["tipo"] = "novela"
    if o.get("tipo") != "ensayo":
        o["clase"] = None
    if o.get("tipo") not in CON_GENERO:
        o["genero"] = None
    return o if o.get("tipo") else None


# --- Lo que el autor escribe en el comando --------------------------------------------------------
VALOR = r'(?:"([^"]+)"|“([^”]+)”|«([^»]+)»|\'([^\']+)\'|(\S+))'


def _flag(raw, nombres):
    m = re.search(r"--(?:" + nombres + r")\s+" + VALOR, raw or "", flags=re.I)
    return next((g for g in m.groups() if g), None) if m else None


def escrito(raw):
    """Lo que el autor escribió en el comando sobre su libro, tal cual, para citarlo si no se entiende."""
    return " · ".join(v for v in (_flag(raw, "tipo"), _flag(raw, "genre|genero|género"), _flag(raw, "ensayo|clase")) if v)


def de_argumentos(raw):
    tipo = _flag(raw, "tipo")
    genero = _flag(raw, "genre|genero|género")
    clase = _flag(raw, "ensayo|clase")
    if not (tipo or genero or clase):
        return None
    o = dict(tipo=None, genero=None, clase=None, descripcion=None)
    for texto, campo in ((tipo, "tipo"), (clase, "clase"), (genero, "genero")):
        if not texto:
            continue
        i = interpretar(texto, campo) or {}
        for k in ("tipo", "genero", "clase"):
            if i.get(k) and not o.get(k):
                o[k] = i[k]
        if i.get("descripcion") and not o["descripcion"]:
            o["descripcion"] = i["descripcion"]
    if clase and not o["clase"]:
        o["clase"] = "otro"
        o["descripcion"] = o["descripcion"] or clase
    return completar(o)


# --- La carpeta del libro ---------------------------------------------------------------------------
def carpeta_de(ruta):
    p = os.path.abspath(os.path.expanduser(ruta or "."))
    return os.path.dirname(p) if os.path.isfile(p) else p


def libro_de(ruta):
    """Con la ruta de un fichero, el nombre de ESE libro sin versión («Mi Novela-v3.docx» → «mi-novela»):
    la v4 es el mismo libro. Con una carpeta, None: la entrada general."""
    p = os.path.abspath(os.path.expanduser(ruta or "."))
    if not os.path.isfile(p):
        return None
    base = os.path.splitext(os.path.basename(p))[0].strip().lower()
    base = re.sub(r"[-_ ]?\(\d+\)$", "", base)
    base = re.sub(r"[-_ ]?(?:v|b|version|versión)\s*\d+$", "", base)
    return re.sub(r"\s+", "-", base.strip(" -_")) or None


def _cargar(carpeta):
    try:
        with open(os.path.join(carpeta, FICHERO), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def leer_obra(carpeta, libro=None):
    """La ficha del libro. Con `libro`, la suya; si no la tiene y la general es de OTRO libro, ninguna:
    mejor preguntar que leer una novela negra con la vara de la romántica que hay al lado."""
    d = _cargar(carpeta)
    if libro:
        propia = (d.get("por_libro") or {}).get(libro)
        if propia:
            d = propia
        elif d.get("libro") and d["libro"] != libro:
            return None
    c = completar(d)
    return c and {**d, **c}


def guardar(carpeta, o, origen, libro=None):
    """Guarda la ficha en `obra.json`. Con `libro`, además en su entrada de `por_libro`. Si la carpeta no
    existe no se crea (una ruta mal escrita dejaba una carpeta nueva con un obra.json dentro): avisa y
    devuelve None."""
    if not os.path.isdir(carpeta):
        print(f"⚠️ No guardo la ficha del libro: la carpeta «{carpeta}» no existe.")
        return None
    entrada = {k: o.get(k) for k in ("tipo", "genero", "clase", "descripcion")}
    entrada.update(origen=origen, fecha=date.today().isoformat())
    antes = _cargar(carpeta)
    por_libro = dict(antes.get("por_libro") or {})
    if libro:
        entrada["libro"] = libro
        por_libro[libro] = entrada
    d = dict(entrada)
    if por_libro:
        d["por_libro"] = por_libro
    # Si no cambia nada más que la fecha, no se reescribe: el informe integrado da por buenos los
    # informes hechos DESPUÉS de la última ficha, y cada informe guarda la ficha al empezar; reescrita
    # con la misma ficha, el segundo informe dejaba «viejo» al primero (28-nov-2026).
    if _sin_fecha(d) == _sin_fecha(antes):
        return entrada
    # A un fichero aparte y luego en su sitio: quien lo lea a la vez no ve un JSON a medias.
    ruta = os.path.join(carpeta, FICHERO)
    with open(ruta + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(ruta + ".tmp", ruta)
    return entrada


def _sin_fecha(d):
    """La ficha sin las fechas, para saber si ha cambiado algo de verdad."""
    if not isinstance(d, dict):
        return d
    return {k: (_sin_fecha(v) if isinstance(v, dict) else v) for k, v in d.items() if k != "fecha"}


def _texto_docx(ruta):
    with zipfile.ZipFile(ruta) as z:
        raiz = ET.fromstring(z.read("word/document.xml"))
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    return "\n".join("".join(t.text or "" for t in p.iter(w + "t")) for p in raiz.iter(w + "p"))


# En la ficha de un personaje, «Género:» es su sexo (equipo rojo, 28-nov-2026): eso no es el del libro.
SEXO = r"(?:femenino|masculino|mujer|hombre|varon|no binari|neutro|fluido|female|male|woman|man|non-?binary|f|m)\b"
LINEA_GENERO = re.compile(r"(?im)^[\W_]*(?:g[eé]nero(?: principal| del libro| de la (?:obra|novela))?|main genre|genre|tipo de (?:obra|libro))[\s*_]*[:：][\s*_]*(.+?)\s*$")


def _biblia_vigente(carpeta):
    """La misma regla que hi-libre.py vigente (la usan hi-context.sh y los flujos)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("hi_libre", os.path.join(os.path.dirname(os.path.abspath(__file__)), "hi-libre.py"))
    libre = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(libre)
    return libre.vigente(carpeta, "biblia")


def de_la_biblia(carpeta):
    """La línea «Género principal: …» de la biblia del coach, en .md o en .docx (el .md se borra). Una biblia
    nueva no pisa la anterior: se guarda como «biblia (2)», «biblia (3)»…, y vale la del número más alto."""
    ruta = _biblia_vigente(carpeta)
    for ruta in ([ruta] if ruta else []):
        nombre = os.path.basename(ruta)
        try:
            texto = _texto_docx(ruta) if nombre.endswith(".docx") else open(ruta, encoding="utf-8").read()
        except Exception:
            continue
        for m in LINEA_GENERO.finditer(texto):
            valor = m.group(1).strip("*_ ")
            if re.match(r"^\[", valor):   # «[the genre that…]» es la plantilla sin rellenar
                continue
            if re.match(SEXO, llano(valor)):   # «Género: femenino», en la ficha de un personaje
                continue
            o = completar(interpretar(valor))
            if o:
                return o, nombre
    return None, None


def resolver(carpeta, raw="", guardar_flags=False, libro=None):
    """→ (obra o None, origen). Lo del comando se guarda solo si quien llama lo pide (`--guardar`): el
    analista recibe `--genre` para estudiar un MERCADO, que no tiene por qué ser el de este libro. Y por
    eso, sin `--guardar`, lo que el autor ya dijo de su libro (obra.json) va antes que el comando."""
    o = de_argumentos(raw)
    if o and guardar_flags:
        guardado = guardar(carpeta, o, "el autor, en el comando", libro)
        return o, "lo has dicho en el comando" + (" (guardado en obra.json)" if guardado else "")
    ya = leer_obra(carpeta, libro)
    if ya:
        return ya, f"obra.json ({ya.get('origen') or 'el autor'}, {ya.get('fecha') or 'sin fecha'})"
    if o:
        return o, "lo has dicho en el comando"
    o, fichero = de_la_biblia(carpeta)
    if o:
        return o, f"PROPUESTO: lo leo en {fichero}; dilo en la primera línea del informe y pide al autor que lo confirme"
    return None, None


# --- El bloque que recibe el informe (tipos.instruccion + generos.instruccion) -----------------------
def bloque_genero(o):
    g = o.get("genero")
    if not g:
        return ""
    if g == "otro":
        return (f"\nEL GÉNERO LO DESCRIBE EL AUTOR: «{o.get('descripcion') or 'sin describir'}». No lo encajes en un género de mercado.\n"
                "Di al principio del informe con qué lente lees la estructura, la que corresponda a esa descripción. Si no está\n"
                "claro que sea ficción de trama, NO mapees a Save the Cat ni a beats, y no exijas gancho temprano ni cierres con\n"
                "gancho. La exigencia es la misma para todos los libros: el género cambia QUÉ se mira, no cuánto se pide.")
    d = GENEROS[g]
    nombre, texto = LENTES[d["lente"]]
    quien = f" (el autor lo describe así: «{o['descripcion']}»)" if o.get("descripcion") else ""
    return (f"\nEL GÉNERO ES: {d['nombre'].upper()}{quien}.\n"
            f"LENTE DE ESTRUCTURA: {nombre}. {texto}\n"
            f"Lo que este género exige: {d['exige']}. Lo que NO es un defecto en él: {d['perdona']}.\n"
            "Donde tus instrucciones den por hecho Save the Cat, beats, cliffhangers, gancho temprano, Escena/Secuela, «valles»\n"
            "sin conflicto o un lector de thriller, aplica esta lente en su lugar.")


def bloque_clase(o):
    c = o.get("clase")
    if not c:
        return ""
    if c == "otro":
        return (f"\nLA CLASE DE ENSAYO LA DESCRIBE EL AUTOR: «{o.get('descripcion') or 'sin describir'}». No la fuerces a la más\n"
                "cercana: di con qué vara lo lees y trabaja con la categoría que declara el autor.")
    d = CLASES[c]
    return (f"\nCLASE DE ENSAYO: {d['nombre'].upper()}.\n"
            f"Lo que esta clase exige: {d['exige']}. Lo que NO es un defecto en ella: {d['perdona']}.\n"
            f"Por dónde se vende: {d['canal']}. El mercado, el lector y la probabilidad de publicación se leen con ese canal.\n"
            "Usa el MODO ENSAYO de tu oficio, si lo tiene: tesis en vez de trama, argumento en vez de beats, lector-destinatario\n"
            "en vez de personajes.")


def bloque_relatos(o):
    """La lente de un género está escrita para un libro entero («mapea los capítulos a sus beats»); en un
    libro de relatos cada pieza tiene su estructura. Vale con género, sin él y con «otro»."""
    if o["tipo"] != "relatos":
        return ""
    return ("\nES UN LIBRO DE RELATOS: lee la estructura de cada pieza por separado (con la lente del género, si la hay) y\n"
            "después el orden del conjunto. No mapees el libro entero a un solo arco ni a un solo juego de beats: donde se\n"
            "hable de capítulos, aquí son piezas. No exijas un protagonista común ni una trama que las una si el libro no\n"
            "los promete.")


def linea_bps(o):
    t = TIPOS[o["tipo"]]
    if not t["bps"]:
        return ("NO calcules el BPS ni la matriz de géneros de novela: no es ficción de mercado. La nota global es la media "
                "de las dimensiones, y lo dices en una línea.")
    g = o.get("genero")
    col = GENEROS.get(g, {}).get("bps") if g else None
    if col:
        return f"Calcula el BPS con la matriz del §9.bis usando la columna «{col}», la del género declarado: no elijas otra."
    if g:
        return (f"NO calcules el BPS: la matriz del §9.bis no tiene columna para «{GENEROS[g]['nombre']}», y forzar una sería "
                "medirlo con la vara de otro género. La nota global es la media de las dimensiones, y lo dices en una línea.")
    return "Calcula el BPS con la matriz del §9.bis si el género tiene columna; si no, no lo fuerces y dilo."


def bloque(o, origen):
    t = TIPOS[o["tipo"]]
    lineas = [f"Origen: {origen}",
              f"ESTE LIBRO ES: {t['nombre'].upper()} ({'ficción' if t['ficcion'] else 'no ficción'}).",
              f"Antes de opinar, levanta estos documentos de trabajo y úsalos en el informe: {' · '.join(t['previos'])}."]
    if o["tipo"] != "novela":
        lineas.append("Donde tu plantilla puntúe aspectos de novela, puntúa de 0 a 10 ESTAS SEIS DIMENSIONES en su lugar: "
                      + " · ".join(f"{i + 1}. {d}" for i, d in enumerate(t["dimensiones"]))
                      + ". No juzgues lo que este tipo de obra no tiene: no inventes personajes en un ensayo ni tesis en una novela.")
    lineas.append(linea_bps(o))
    txt = "\n".join(lineas) + bloque_genero(o) + bloque_relatos(o) + bloque_clase(o)
    return txt + "\nLa exigencia es la misma para todos los libros: el tipo y el género cambian QUÉ se mira, no cuánto se pide."


def falta_parte(o, carpeta, raiz):
    """Una novela sin género o un ensayo sin clase: se lee igual, pero se pregunta SOLO lo que falta."""
    raiz = raiz or "$ROOT"
    if o["tipo"] in CON_GENERO and not o.get("genero"):
        lista = " · ".join(d["nombre"] for k, d in GENEROS.items() if k != "otro") + " · Otro (que lo describa)"
        return (f"\nFALTA SOLO EL GÉNERO. Pregunta al autor, en un mensaje, de qué género es su {TIPOS[o['tipo']]['nombre'].lower()}: "
                f"{lista}. Con su respuesta:\n"
                f'  python3 "{raiz}/scripts/hi-obra.py" guardar "{carpeta}" --tipo {o["tipo"]} --genero <{"|".join(GENEROS)}>\n'
                "Si no puedes preguntar, propón uno leyendo el principio del libro y escribe en la primera línea del informe "
                "«Género PROPUESTO: …, confírmalo»; no lo guardes.")
    if o["tipo"] == "ensayo" and not o.get("clase"):
        lista = " · ".join(d["nombre"].split(" (")[0] for k, d in CLASES.items() if k != "otro") + " · Otro (que lo describa)"
        return (f"\nFALTA SOLO LA CLASE DE ENSAYO. Pregunta al autor, en un mensaje, qué clase de ensayo es: {lista}. Con su respuesta:\n"
                f'  python3 "{raiz}/scripts/hi-obra.py" guardar "{carpeta}" --tipo ensayo --clase <{"|".join(CLASES)}>\n'
                "Si no puedes preguntar, propón una y escribe en la primera línea del informe «Clase PROPUESTA: …, confírmala».")
    return ""


def preguntas(carpeta, raiz, lo_escrito=""):
    generos = " · ".join(f"{d['nombre']}" for k, d in GENEROS.items() if k != "otro")
    clases = " · ".join(d["nombre"].split(" (")[0] for k, d in CLASES.items() if k != "otro")
    raiz = raiz or "$ROOT"
    nota = (f"Lo que has escrito («{lo_escrito}») no dice si es ficción o no ficción, y no lo adivino.\n"
            if lo_escrito else "")
    return nota + f"""FALTA: no sé qué tipo de libro es, y sin eso no se puntúa nada (no se adivina).
Pregunta al autor, en UN solo mensaje, estas tres cosas, y espera su respuesta:
  1. ¿Es ficción o no ficción?
  2. Si es ficción: ¿novela, relatos o guion?
     Si es no ficción: ¿qué tipo de libro? {clases} · Memorias · Manual práctico · Otro (que lo describa).
  3. Si es novela o relatos: ¿de qué género? {generos} · Otro (que lo describa).
Con su respuesta, guárdala para que ningún informe vuelva a preguntar:
  python3 "{raiz}/scripts/hi-obra.py" guardar "{carpeta}" --tipo novela --genero negra
  python3 "{raiz}/scripts/hi-obra.py" guardar "{carpeta}" --tipo ensayo --clase empresa
  python3 "{raiz}/scripts/hi-obra.py" guardar "{carpeta}" --tipo memorias
  (los nombres: tipo {"|".join(TIPOS)}; género {"|".join(GENEROS)}; clase {"|".join(CLASES)};
   para «otro», --genero "otro: cómo lo describe" o --clase "otro: cómo lo describe")
Si de verdad no puedes preguntar (trabajas en segundo plano y nadie contesta), no adivines a ciegas: lee el
principio del manuscrito, propón el tipo y el género, escribe en la primera línea del informe «Tipo y género
PROPUESTOS: …, confírmalos» y no lo guardes."""


def main(argv):
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if argv and argv[0] == "guardar":
        if len(argv) < 2:
            sys.exit("Uso: hi-obra.py guardar <carpeta> --tipo … [--genero …|--clase …]")
        carpeta, libro = carpeta_de(argv[1]), libro_de(argv[1])
        raw = " ".join(shlex.quote(a) if " " in a else a for a in argv[2:])
        o = de_argumentos(raw)
        if not o:
            sys.exit(f"✗ No entiendo qué tipo de libro es («{escrito(raw)}»): no dice si es ficción o no ficción. "
                     "Ejemplos: --tipo novela --genero negra · --tipo ensayo --clase empresa · --genero \"otro: cómo lo describe\"")
        d = guardar(carpeta, o, "el autor", libro)
        if not d:
            sys.exit(1)
        print(f"✓ Guardado en {os.path.join(carpeta, FICHERO)}{f' (para «{libro}»)' if libro else ''}: {resumen(d)}")
        falta = falta_parte(d, argv[1], raiz)
        if falta:
            print(falta.strip())
        return
    shell = "--shell" in argv
    resto = [a for a in argv if a not in ("--shell", "--guardar")]
    ruta = resto[0] if resto else "."
    carpeta, libro = carpeta_de(ruta), libro_de(ruta)
    raw = resto[1] if len(resto) > 1 else ""
    o, origen = resolver(carpeta, raw, guardar_flags="--guardar" in argv, libro=libro)
    if shell:
        o = o or {}
        falta = "" if not o else ("genero" if o["tipo"] in CON_GENERO and not o.get("genero")
                                  else "clase" if o["tipo"] == "ensayo" and not o.get("clase") else "")
        for k, v in (("TIPO", o.get("tipo")), ("GENERO", o.get("genero")), ("CLASE", o.get("clase")),
                     ("OBRA_DESCRIPCION", o.get("descripcion")),
                     ("OBRA_ORIGEN", "falta" if not o else ("propuesto" if origen.startswith("PROPUESTO") else "autor")),
                     ("OBRA_FALTA", "todo" if not o else falta)):
            print(f"{k}={shlex.quote(v or '')}")
        return
    print("=== OBRA (qué libro es y con qué vara se lee) ===")
    print(bloque(o, origen) + falta_parte(o, ruta if libro else carpeta, raiz) if o
          else preguntas(ruta if libro else carpeta, raiz, escrito(raw)))
    print()


def resumen(o):
    t = TIPOS[o["tipo"]]["nombre"]
    if o.get("genero"):
        g = GENEROS[o["genero"]]["nombre"] if o["genero"] != "otro" else f"otro: {o.get('descripcion') or ''}"
        return f"{t} · {g}"
    if o.get("clase"):
        c = CLASES[o["clase"]]["nombre"].split(" (")[0] if o["clase"] != "otro" else f"otro: {o.get('descripcion') or ''}"
        return f"{t} · {c}"
    return t


if __name__ == "__main__":
    main(sys.argv[1:])
