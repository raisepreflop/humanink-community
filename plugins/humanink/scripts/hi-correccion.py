#!/usr/bin/env python3
"""hi-correccion — las correcciones del corrector, escritas en el Word como cambios marcados de verdad.

POR QUÉ EXISTE (28-nov-2026). La ficha del corrector prometía «cada cambio llega marcado para que lo aceptes
o lo rechaces uno a uno» y lo que salía era un «-corregido.md» vuelto a convertir a Word: un libro nuevo, sin
marcas, sin las cursivas, las notas ni los estilos del autor. Y volver a escribir el libro entero para
cambiar doscientas comas cuesta lo mismo que escribirlo, y cambia cosas que nadie pidió.

Ahora el modelo LEE (`leer`) y devuelve solo una lista de cambios —qué párrafo, qué busca, qué pone—, y el
script los escribe (`corregir`) en una copia del Word del autor con el mismo motor que la pasada de
reescritura. Cada pasada firma con su nombre, así que en Word se puede aceptar una entera y mirar otra
cambio a cambio. Si un cambio no cae en un sitio único, o rompería una cursiva, una nota o un enlace, no se
aplica a ciegas: se dice. Y antes de dar el Word por bueno se comprueba que rechazarlo todo devuelve el
libro del autor, palabra por palabra.

Uso:
    hi-correccion.py leer <archivo> [--alcance "el prólogo y el capítulo 3"] [--secciones "prologo,3|p12-40|todo"]
    hi-correccion.py corregir <archivo> [--propuesta P[,P]] [--sin-los-malos]

<archivo> es un .docx, .md o .txt. De un .md o un .txt se monta primero un Word igual, y las marcas van en él.

Salida: 0 bien · 1 hay cambios que no valen, o la comprobación falla (no se entrega ningún Word)
        2 no se puede seguir (falta el fichero, la propuesta no se lee…) · 3 lo que se pide corregir no aparece
"""
import copy
import difflib
import importlib.util
import json
import os
import re
import shutil
import sys
import time
import unicodedata
import zipfile

# La salida, siempre en UTF-8: Windows la escribe en cp1252 y un «→» tumba el script (ver scripts/ooxml/_utf8.py).
for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")

AQUI = os.path.dirname(os.path.abspath(__file__))
OOXML = os.path.join(AQUI, "ooxml")
sys.path.insert(0, OOXML)

try:
    from lxml import etree
except ImportError:
    # Para el autor, una frase que entienda; para el asistente, qué hacer (UAT 2.4.0: salía una orden de pip).
    sys.exit("✗ No puedo poner los cambios marcados: a este ordenador le falta una pieza de Python que se llama "
             "«lxml». Tu Word no se ha tocado.\n"
             "  (Para el asistente: pide permiso al autor para instalarla —python3 -m pip install --user lxml— "
             "y, si dice que sí, instálala tú y repite este paso. No le pidas que escriba órdenes.)")

import crear           # noqa: E402
import docxtc as D     # noqa: E402
import intervene as I  # noqa: E402
import verify_docx as V  # noqa: E402

w = D.w


def _modulo(nombre, fichero):
    spec = importlib.util.spec_from_file_location(nombre, os.path.join(AQUI, fichero))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


M = _modulo("hi_mapa_escenas", "hi-mapa-escenas.py")

TRABAJO = ".correccion"
EXTENSIONES = (".docx", ".md", ".markdown", ".txt")

# Lo que se enseña en el texto donde el Word tiene algo que no son letras. Ningún cambio lo cruza.
TABULADOR, SALTO, OBJETO = "⇥", "⏎", "⌑"
MARCADORES = (TABULADOR, SALTO, OBJETO)
# Señales de ida y vuelta con el motor, que compara palabra a palabra y no ve las cursivas: con ellas, una
# palabra que solo cambia de cursiva es «otra palabra» y sale marcada. Se quitan antes de entregar el Word.
ABRE, CIERRA, ESPACIO, FORZAR = "\ue000", "\ue001", "\ue002", "\ue003"
SENALES = (ABRE, CIERRA, ESPACIO, FORZAR)

# Letras que no se ven: las que la skill de procedencia da por riesgo alto. Rompen las búsquedas y la
# corrección, y el modelo no las distingue en el texto. El guion blando y los espacios duros son del autor.
INVISIBLES = "\u200b\u200c\u2060\ufeff\u180e\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
JUNTA = "\u200d"                   # entre letras sobra; en un emoji es parte del dibujo
INVISIBLE = re.compile(rf"[{INVISIBLES}]|(?<=[^\W\d_]){JUNTA}(?=[^\W\d_])")
NO_SE_VEN = dict.fromkeys(map(ord, INVISIBLES + JUNTA + "\u00ad"))

EN_LINEA = 3000                    # hasta aquí el texto sale por pantalla; por encima, en tramos
TRAMO_DESDE, TRAMO_HASTA = 3500, 4500

PASADAS = ("linea", "estilo", "ortotipografia", "pedido")
ROTULO = {"linea": "línea", "estilo": "estilo", "ortotipografia": "ortotipografía", "pedido": "lo que pediste"}
SINONIMOS = {
    "linea": "linea", "line": "linea", "line edit": "linea", "1": "linea", "claridad": "linea", "ritmo": "linea",
    "estilo": "estilo", "copy": "estilo", "copyedit": "estilo", "copy edit": "estilo", "2": "estilo",
    "gramatica": "estilo", "sintaxis": "estilo", "concordancia": "estilo", "puntuacion": "estilo",
    "ortotipografia": "ortotipografia", "ortotipografica": "ortotipografia", "ortografia": "ortotipografia",
    "ortografica": "ortotipografia", "proofread": "ortotipografia", "3": "ortotipografia",
    "errata": "ortotipografia", "erratas": "ortotipografia", "tilde": "ortotipografia", "tildes": "ortotipografia",
    "raya": "ortotipografia", "rayas": "ortotipografia", "comillas": "ortotipografia",
    "cursiva": "ortotipografia", "cursivas": "ortotipografia", "tipografia": "ortotipografia",
    "pedido": "pedido", "pedida": "pedido", "peticion": "pedido", "encargo": "pedido", "extra": "pedido",
    "lo que pediste": "pedido", "2bis": "pedido", "2·bis": "pedido", "2 bis": "pedido", "2-bis": "pedido",
}


class Rechazo(Exception):
    """Un cambio que no se puede escribir. El texto lo lee el modelo: dice qué pasa y cómo arreglarlo."""


# --- Utilidades ---------------------------------------------------------------------------------------
def plano(s):
    """Sin tildes y en minúsculas, para comparar lo que el autor escribe con lo que pone en el libro."""
    t = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def veces(texto, trozo):
    """Cuántas veces sale, contando las que se pisan: así las cuenta el motor."""
    n, k = 0, texto.find(trozo)
    while k >= 0:
        n, k = n + 1, texto.find(trozo, k + 1)
    return n


def corto(s, n=60):
    s = M.norma(s)
    return s if len(s) <= n else s[:n - 1] + "…"


def en_crudo(s):
    """Cuánto ocupa un texto con señales cuando se las quitemos: solo cuenta el espacio de dentro de una cursiva."""
    return sum(1 for c in s if c not in (ABRE, CIERRA, FORZAR))


def sin_senales(s):
    return "".join(" " if c == ESPACIO else c for c in s if c not in (ABRE, CIERRA, FORZAR))


def carpeta_de(archivo):
    d = os.path.dirname(os.path.abspath(archivo))
    return d if os.access(d, os.W_OK) else os.getcwd()


def clave_de(archivo):
    tallo, ext = os.path.splitext(os.path.basename(archivo))
    return tallo if ext.lower() == ".docx" else f"{tallo}-{ext[1:].lower()}"


def escribir_json(ruta, dato):
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(dato, f, ensure_ascii=False, indent=1)


def sin_pisar(ruta):
    """La ruta, o la misma con «(2)», «(3)»…: aquí no se sobrescribe nada del autor."""
    if not os.path.exists(ruta):
        return ruta
    tallo, ext = os.path.splitext(ruta)
    k = 2
    while os.path.exists(f"{tallo} ({k}){ext}"):
        k += 1
    return f"{tallo} ({k}){ext}"


def parrafos_de(raiz):
    """Los <w:p> con el mismo índice que les da el motor."""
    cuerpo = raiz.find(w("body"))
    return list((cuerpo if cuerpo is not None else raiz).iter(w("p")))


# --- De .md o .txt a Word -------------------------------------------------------------------------------
MARCAS_MD = re.compile(r"\*\*\*(.+?)\*\*\*|\*\*(.+?)\*\*|\*(.+?)\*")


def leer_texto(ruta):
    with open(ruta, "rb") as f:
        crudo = f.read()
    try:
        t = crudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        t = crudo.decode("cp1252", errors="replace")
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", t)


def tramos_md(linea):
    fuera, pos = [], 0
    for m in MARCAS_MD.finditer(linea):
        if m.start() > pos:
            fuera.append([linea[pos:m.start()], ""])
        marcas = "bi" if m.group(1) else ("b" if m.group(2) else "i")
        fuera.append([m.group(1) or m.group(2) or m.group(3), marcas])
        pos = m.end()
    if pos < len(linea):
        fuera.append([linea[pos:], ""])
    return fuera or [["", ""]]


def montar_base(archivo, destino):
    """Un Word con el texto del .md o .txt, línea a línea. `crear.crear` no vale: se come los «* * *» y
    convierte en lista los diálogos que empiezan por guion."""
    bloques = []
    for linea in leer_texto(archivo).splitlines():
        t = linea.replace("\t", " ").strip()
        if not t:
            continue
        if M.es_separador(t):
            bloques.append({"t": "centro", "texto": t})
            continue
        m = re.match(r"^(#{1,3})\s+(.*)$", t)
        if m:
            bloques.append({"t": f"h{len(m.group(1))}", "tramos": tramos_md(m.group(2))})
        else:
            bloques.append({"t": "p", "tramos": tramos_md(t)})
    crear.montar(bloques, destino)


# --- Un párrafo: su texto, sus cursivas y por dónde se puede escribir --------------------------------------
# Hijos de un <w:r> que no ocupan sitio en el texto.
CALLADOS = {w(n) for n in ("rPr", "lastRenderedPageBreak", "softHyphen", "commentReference", "annotationRef",
                           "fldChar", "instrText", "delText", "delInstrText")}


class Parrafo:
    """`P` es el texto tal como lo ve el motor (`_texto_vivo`); `it`, si cada letra va en cursiva; `saltos`,
    dónde caen los tabuladores, saltos de línea, notas e imágenes; `trozos`, qué partes se pueden cambiar.
    `V` es lo que lee el modelo, con *cursivas* y marcadores; `W`, lo mismo sin los asteriscos."""

    def __init__(self, p):
        letras, self.it, self.trozos, self.saltos, pos = [], [], [], [], 0
        for r in p.iter(w("r")):
            if not I._es_vivo(r):
                continue
            cursiva = I._encendido(r.find(w("rPr")), "i")
            editable = r.getparent() is p
            for h in r:
                if h.tag == w("t"):
                    t = h.text or ""
                    if t:
                        self.trozos.append((pos, pos + len(t), editable))
                        letras.append(t)
                        self.it.extend([cursiva] * len(t))
                        pos += len(t)
                elif not isinstance(h.tag, str) or h.tag in CALLADOS:
                    continue
                elif h.tag in (w("tab"), w("ptab")):
                    self.saltos.append((pos, TABULADOR))
                elif h.tag in (w("br"), w("cr")):
                    self.saltos.append((pos, SALTO))
                else:
                    self.saltos.append((pos, OBJETO))
        self.P = "".join(letras)
        self.literal = "*" in self.P
        self._vistas()

    def _vistas(self):
        abre, cierra = set(), set()
        if not self.literal:
            bordes = sorted({0, len(self.P)} | {x for x, _ in self.saltos})
            for a, b in zip(bordes, bordes[1:]):
                k = a
                while k < b:
                    if not self.it[k]:
                        k += 1
                        continue
                    fin = k
                    while fin < b and self.it[fin]:
                        fin += 1
                    x, y = k, fin
                    while x < y and self.P[x].isspace():
                        x += 1
                    while y > x and self.P[y - 1].isspace():
                        y -= 1
                    if x < y:
                        abre.add(x)
                        cierra.add(y)
                    k = fin
        en = {}
        for x, m in self.saltos:
            en.setdefault(x, []).append(m)
        v, self.vP = [], []
        for k in range(len(self.P) + 1):
            if k in cierra:
                v.append("*")
                self.vP.append(None)
            for m in en.get(k, ()):
                v.append(m)
                self.vP.append(None)
            if k in abre:
                v.append("*")
                self.vP.append(None)
            if k < len(self.P):
                v.append(self.P[k])
                self.vP.append(k)
        self.V = "".join(v)
        if self.literal:
            self.W, self.wP = self.V, self.vP
        else:
            self.W = "".join(c for c in self.V if c != "*")
            self.wP = [k for c, k in zip(self.V, self.vP) if c != "*"]


def motivo_para_no_tocar(p, texto):
    """Por qué este párrafo se enseña pero no se cambia, o None."""
    if M.es_separador(texto):
        return "separador"
    if I._con_campo(p):
        return "campo de Word"
    if re.match(r"^(?:toc|tdc|índice|indice)\d", (I._estilo_de(p) or "").replace(" ", "").lower()):
        return "índice"
    if p.find(f".//{w('p')}") is not None or p.find(f".//{w('txbxContent')}") is not None:
        return "cuadro de texto"
    n = p.getparent()
    while n is not None:
        if n.tag in (w("p"), w("txbxContent")):
            return "cuadro de texto"
        if n.tag in (w("moveFrom"), w("moveTo")):
            return "texto movido"
        n = n.getparent()
    if any(True for _ in p.iter(w("moveFrom"), w("moveTo"))):
        return "texto movido"
    if re.search(r"[\n\r\t]", texto) or any(c in texto for c in MARCADORES + SENALES):
        return "caracteres que no puedo tratar"
    return None


# --- Los capítulos y lo que se pide corregir --------------------------------------------------------------
ESPECIALES = {
    "prólogo": ("prologo", "prologue"),
    "epílogo": ("epilogo", "epilogue", "afterword"),
    "introducción": ("introduccion", "introduction"),
    "prefacio": ("prefacio", "preface", "foreword"),
    "preámbulo": ("preambulo",),
    "nota del autor": ("nota del autor", "nota de la autora", "nota de autor", "nota de autora"),
    "agradecimientos": ("agradecimientos", "acknowledgements", "acknowledgments"),
    "dedicatoria": ("dedicatoria",),
    "apéndice": ("apendices", "apendice"),
    "anexo": ("anexos", "anexo"),
    "interludio": ("interludio",),
    "coda": ("coda",),
    "nota final": ("nota final",),
    "nota previa": ("nota previa",),
}
PREFIJO_CAP = re.compile(r"^(?:(?:capitulo|chapter)\s+[a-z0-9]+|\d{1,3}(?=[\s.:·—–-])|[ivxlc]{1,7}(?=[.:·—–-]))\s*[.:·—–-]*\s*")
CARDINALES = {p: n for n, ps in enumerate((
    (), ("uno", "una", "one"), ("dos", "two"), ("tres", "three"), ("cuatro", "four"), ("cinco", "five"),
    ("seis", "six"), ("siete", "seven"), ("ocho", "eight"), ("nueve", "nine"), ("diez", "ten"),
    ("once", "eleven"), ("doce", "twelve"), ("trece", "thirteen"), ("catorce", "fourteen"),
    ("quince", "fifteen"), ("dieciseis", "sixteen"), ("diecisiete", "seventeen"),
    ("dieciocho", "eighteen"), ("diecinueve", "nineteen"), ("veinte", "twenty"))) for p in ps}
ORDINALES = {p: n for n, ps in enumerate((
    (), ("primero", "primer", "primera", "first"), ("segundo", "segunda", "second"),
    ("tercero", "tercer", "tercera", "third"), ("cuarto", "cuarta", "fourth"), ("quinto", "quinta", "fifth"),
    ("sexto", "sexta", "sixth"), ("septimo", "septima", "seventh"), ("octavo", "octava", "eighth"),
    ("noveno", "novena", "ninth"), ("decimo", "decima", "tenth"))) for p in ps}
RANGO = {"al", "a", "hasta", "-", "–", "to", "through"}
ENLACES = {",", "y", "e", "del", "de", "el", "los", "las", "la", "and", "the", "&"}
PRIMEROS = {"primeros", "primeras", "first"}
ULTIMOS = {"ultimo", "ultima", "ultimos", "ultimas", "last"}
CAPITULO = re.compile(r"\b(?:capitulos?|caps?|chapters?)\b\.?")
MENOS = re.compile(r"\b(?:menos|excepto|salvo|quitando|sin tocar|no toques|no corrijas|except(?: for)?|but not)\b")


def numero_de(tok, ordinales=True):
    """El número que dice una palabra: cifras, números romanos bien escritos (hasta 100), uno…veinte, primero…"""
    if tok.isdigit():
        return int(tok) if len(tok) <= 3 else None
    if tok in CARDINALES:
        return CARDINALES[tok]
    if ordinales and tok in ORDINALES:
        return ORDINALES[tok]
    if re.fullmatch(r"(?:c|xc|l?x{0,3}|xl)(?:ix|iv|v?i{0,3})", tok):
        n = M._romano(tok)
        return n if n and n <= 100 else None
    return None


def especial_de(titulo):
    """El nombre de la sección especial que abre este título («Prólogo: la sal» → «prólogo»), o None."""
    t = PREFIJO_CAP.sub("", plano(M.norma(titulo))).strip()
    for nombre, variantes in ESPECIALES.items():
        if any(re.match(rf"{re.escape(v)}(?!\w)", t) for v in variantes):
            return nombre
    return None


def es_titulo_suelto(texto):
    """Un «Prólogo» o un «Epílogo: la vuelta» sin estilo de título. «Coda era su perro.» no lo es."""
    t = plano(M.norma(texto))
    return any(re.fullmatch(rf"{re.escape(v)}(?:\s*[.:·—–-].*)?", t) for vs in ESPECIALES.values() for v in vs)


def numero_de_capitulo(titulo):
    n = M.numero_de_capitulo(titulo)
    if n is not None or not titulo:
        return n
    t = plano(M.norma(titulo))
    m = re.match(r"^(?:capitulo|chapter)\s+([a-z]+)\b", t) or re.fullmatch(r"([a-z]+)\.?", t)
    return numero_de(m.group(1)) if m else None


def numero_del_fichero(archivo):
    """El capítulo que es el fichero entero, según su nombre: «cap-22-v2.docx» → 22."""
    nombre = plano(M.norma(os.path.splitext(os.path.basename(archivo))[0]))
    m = re.search(r"(?<![a-z])(?:capitulo|cap|chapter|ch)[\s._-]*(\d{1,3})(?!\d)", nombre)
    return int(m.group(1)) if m else None


def capitulos_de(ps):
    """Los capítulos con su tramo de párrafos, contando los que no tienen escenas (un «Parte I», una
    dedicatoria) y las secciones sin estilo de título, que el mapa de escenas no necesita y el corrector sí."""
    ncap = M.nivel_de_capitulo(ps)
    caps = [{"titulo": None, "ps": [], "escenas": []}]
    for p in ps:
        t = M.norma(p["texto"])
        n, nivel = M.cuenta(t), p["nivel"]
        if (nivel is not None and ncap is not None and nivel <= ncap) or \
                (nivel is None and ((n <= 14 and M.ES_CAPITULO.match(t)) or (n <= 6 and es_titulo_suelto(t)))):
            caps.append({"titulo": t, "ps": [p], "escenas": []})
        else:
            caps[-1]["ps"].append(p)
    caps = [c for c in caps if c["ps"]]
    M._numerar(caps)
    for c in caps:
        c["desde"], c["hasta"] = c["ps"][0]["i"], c["ps"][-1]["i"]
        c["palabras"] = sum(M.cuenta(p["texto"]) for p in c["ps"])
        c["nombre"] = c["titulo"] or "lo que va antes del primer título"
    marcar_indice(caps)
    return caps


def marcar_indice(caps):
    """Las líneas de un índice que parecen títulos («CAPÍTULO 3 LAS ANOMALÍAS16»): un título solo, sin texto
    detrás, seguido o precedido de otro igual, o que acaba en su número de página. Se marcan `indice` para no
    contarlas como un segundo capítulo 3 (UAT 2.4.0: «hay 2 con ese número» por la entrada del índice)."""
    solo = [bool(c["titulo"]) and len(c["ps"]) == 1 for c in caps]
    for k, c in enumerate(caps):
        if not solo[k]:
            continue
        en_racha = (k > 0 and solo[k - 1]) or (k + 1 < len(caps) and solo[k + 1])
        con_pagina = re.search(r"(?:[^\d\s]|\.{2,}|\s)\s*\d{1,4}$", c["titulo"] or "") is not None
        c["indice"] = en_racha or con_pagina


def escenas_de(ps):
    fuera = []
    for c in M.trocear(ps)[0]:
        for e in c["escenas"]:
            abre = e["cabecera"] or e["parrafos"][0]
            fuera.append({"id": e["id"], "nombre": f"escena {e['id']}", "desde": abre["i"],
                          "hasta": e["parrafos"][-1]["i"]})
    return fuera


def _numeros_detras(resto):
    """«3, 5 y del 7 al 9 con cuidado» → [(3, 3), (5, 5), (7, 9)]: hasta la primera palabra que no es ni
    número ni enlace."""
    fuera, rango = [], False
    for tok in re.findall(r"[a-z0-9]+|[,&\-–]", resto):
        n = numero_de(tok)
        if n is not None and not (tok in RANGO or tok in ENLACES):
            if rango and fuera:
                a = fuera.pop()[0]
                fuera.append((min(a, n), max(a, n)))
            else:
                fuera.append((n, n))
            rango = False
        elif tok in RANGO:
            rango = True
        elif tok in ENLACES:
            continue
        else:
            break
    return fuera


def _por_posicion(antes, titulados):
    """«el primer», «los dos últimos», «los primeros 3», «el penúltimo» capítulo. → (capítulos, problema)"""
    a = re.findall(r"[a-z0-9]+", antes)[-2:]
    if not a:
        return None, None
    ult, pen = a[-1], a[-2] if len(a) > 1 else ""
    n = numero_de(ult, ordinales=False)
    if n and pen in PRIMEROS:
        return titulados[:n], None
    if n and pen in ULTIMOS:
        return titulados[-n:], None
    if ult in ("penultimo", "penultima"):
        return titulados[-2:-1], None
    if ult in ULTIMOS:
        n = numero_de(pen, ordinales=False)
        if n or ult in ("ultimo", "ultima", "last"):
            return titulados[-(n or 1):], None
        return [], "«los últimos capítulos» (¿cuántos?)"
    if ult in ("primeros", "primeras"):
        n = numero_de(pen, ordinales=False)
        return (titulados[:n], None) if n else ([], "«los primeros capítulos» (¿cuántos?)")
    if ult in ORDINALES:
        k = ORDINALES[ult]
        return (titulados[k - 1:k], None) if k <= len(titulados) else ([], f"el {ult} capítulo")
    return None, None


def _nombradas(t, caps, escenas):
    """Las secciones que nombra un texto ya aplanado. → (secciones, lo que no aparece)"""
    elegidas, falta = [], []

    def mete(*secciones):
        elegidas.extend(s for s in secciones if not any(s is e for e in elegidas))

    # 1. Escenas: «la escena 3.2», «3.1 a 3.4».
    por_id = {e["id"]: k for k, e in enumerate(escenas)}
    habla_de_escenas = bool(re.search(r"\b(?:escenas?|scenes?)\b", t))

    def rango_de_escenas(m):
        a, b = (f"{int(x)}.{int(y)}" for x, y in ((m.group(1), m.group(2)), (m.group(3), m.group(4))))
        if a in por_id and b in por_id:
            x, y = sorted((por_id[a], por_id[b]))
            mete(*escenas[x:y + 1])
            return " "
        return m.group(0)

    def una_escena(m):
        ident = f"{int(m.group(1))}.{int(m.group(2))}"
        if ident in por_id:
            mete(escenas[por_id[ident]])
        elif habla_de_escenas:
            falta.append(f"la escena {ident}")
        else:
            return m.group(0)
        return " "

    t = re.sub(r"\b(\d{1,3})\.(\d{1,2})\s*(?:al?|hasta|to|-|–)\s*(?:la\s+)?(\d{1,3})\.(\d{1,2})\b", rango_de_escenas, t)
    t = re.sub(r"(?<![\d.])(\d{1,3})\.(\d{1,2})(?![\d.]*\d)", una_escena, t)

    # 2. Capítulos por su número o por su sitio.
    titulados = [c for c in caps if c["titulo"] and not especial_de(c["titulo"])]
    con_numero = {}
    for c in caps:
        n = numero_de_capitulo(c["titulo"])
        if n is not None:
            con_numero.setdefault(n, []).append(c)

    def por_numero(n):
        suyos = con_numero.get(n) if con_numero else [c for c in caps if c["id"] == str(n)]
        if suyos and len(suyos) > 1 and any(not c.get("indice") for c in suyos):
            suyos = [c for c in suyos if not c.get("indice")]   # la entrada del índice no es el capítulo
        if not suyos:
            falta.append(f"el capítulo {n}")
        elif len(suyos) > 1:
            falta.append(f"el capítulo {n}: hay {len(suyos)} con ese número (elige por su id: "
                         + ", ".join(c["id"] for c in suyos) + ")")
        else:
            mete(suyos[0])

    sin_decir_cual = False
    for m in CAPITULO.finditer(t):
        numeros = _numeros_detras(t[m.end():])
        if numeros:
            for a, b in numeros:
                for n in range(a, min(b, a + 200) + 1):
                    por_numero(n)
            continue
        if re.search(r"\b(?:todos|all)(?:\s+(?:los|the))?\s*$", t[:m.start()]):
            mete(*caps)
            continue
        suyos, problema = _por_posicion(t[:m.start()], titulados)
        if problema:
            falta.append(problema)
        elif suyos:
            mete(*suyos)
        else:
            sin_decir_cual = True

    # 3. El prólogo, el epílogo, la nota del autor…
    for nombre, variantes in ESPECIALES.items():
        if any(re.search(rf"(?<!\w){re.escape(v)}(?!\w)", t) for v in variantes):
            suyos = [c for c in caps if c["titulo"] and especial_de(c["titulo"]) == nombre]
            if suyos:
                mete(*suyos)
            else:
                falta.append(nombre)

    # 4. Por el título: «la casa del faro».
    for c in titulados:
        entero = plano(M.norma(c["titulo"])).strip(" .:·—–-")
        sin_prefijo = PREFIJO_CAP.sub("", entero).strip(" .:·—–-")
        for titulo in {entero, sin_prefijo}:
            if not titulo or not PREFIJO_CAP.sub("", titulo).strip(" .:·—–-"):
                continue                                          # «Capítulo 3» a secas: ya se buscó por su número
            if (len(titulo.split()) >= 2 or len(titulo) >= 6) and re.search(rf"(?<!\w){re.escape(titulo)}(?!\w)", t):
                mete(c)
    if sin_decir_cual and not elegidas and not falta:
        falta.append("el capítulo que dices (no veo cuál)")

    # 5. Números a secas, solo si no hay nada más: «3, 5 y 7».
    if not elegidas and not falta:
        toks = re.findall(r"[a-z0-9]+|[^\sa-z0-9]", t)
        if toks and any(x.isdigit() for x in toks) and all(x.isdigit() or x in RANGO or x in ENLACES for x in toks):
            for a, b in _numeros_detras(t):
                for n in range(a, min(b, a + 200) + 1):
                    por_numero(n)
    return elegidas, falta


def por_secciones(pedidas, caps, escenas, total):
    """`--secciones`: ids de capítulo o de escena, «p12-40» o «todo»."""
    elegidas, falta = [], []
    for s in [x for x in re.split(r"[,;\s]+", pedidas.strip()) if x]:
        m = re.fullmatch(r"p(\d+)(?:-(\d+))?", s, re.I)
        if s.lower() == "todo":
            elegidas.append({"nombre": "el documento entero", "desde": 0, "hasta": total - 1})
        elif m:
            a, b = int(m.group(1)), int(m.group(2) or m.group(1))
            if a <= b and a < total:
                elegidas.append({"nombre": f"párrafos {a}-{min(b, total - 1)}", "desde": a, "hasta": min(b, total - 1)})
            else:
                falta.append(s)
        else:
            suya = next((x for x in caps if x["id"] == s), None) or next((x for x in escenas if x["id"] == s), None)
            if suya:
                elegidas.append(suya)
            else:
                falta.append(s)
    return elegidas, falta


# --- LEER -----------------------------------------------------------------------------------------------
def imprimir_indice(caps, escenas):
    print("=== ÍNDICE (id · título · párrafos · palabras) ===")
    for c in caps:
        suyas = [e["id"] for e in escenas if c["desde"] <= e["desde"] <= c["hasta"]]
        print(f"{c['id']} · {corto(c['nombre'], 50)} · {c['desde']}-{c['hasta']} · {c['palabras']}"
              + (f" · escenas {suyas[0]} a {suyas[-1]}" if len(suyas) > 1 else "")
              + (" · (línea del índice del libro)" if c.get("indice") else ""))
    print("=== FIN DEL ÍNDICE ===")


def apartar_viejos(trabajo, clave):
    """Las propuestas de la vez anterior no valen para este texto: se guardan aparte, nunca se borran."""
    patron = re.compile(rf"^(?:propuesta-{re.escape(clave)}(?:-\d\d)?|rechazados-{re.escape(clave)})\.json$")
    viejos = [f for f in os.listdir(trabajo) if patron.match(f)]
    if not viejos:
        return
    a_donde = sin_pisar(os.path.join(trabajo, "anteriores", time.strftime("%Y%m%d-%H%M%S")))
    os.makedirs(a_donde)
    for f in viejos:
        shutil.move(os.path.join(trabajo, f), os.path.join(a_donde, f))


CABECERA = """# Texto para corregir · {nombre} · {alcance}{tramo}
# Cada línea es un párrafo: [n] y su texto. Ese n es el «parrafo» del cambio.
# La cursiva va entre *asteriscos*: para ponerla o quitarla, pon o quita los asteriscos en el cambio.
# {tab} es un tabulador, {br} un salto de línea y {obj} una nota, una imagen u otro objeto. Ningún cambio los cruza.
# [n lista] es un elemento de lista: su viñeta no está en el texto. Si es un guion de diálogo, pon la raya
#   al principio del texto y el guion de la lista se quita solo.
# [n asteriscos] lleva asteriscos de verdad: ahí la cursiva no se ve y un * es solo un asterisco.
# [n no se toca: motivo] está para que sigas el hilo; no admite cambios.
# Los cambios de este texto van en: {propuesta}   (si no hay ninguno, escribe [])
"""

FORMATO = """=== CÓMO SE ESCRIBE LA PROPUESTA ===
Una lista JSON, un elemento por sitio que cambia:
[{"parrafo": 12, "buscar": "texto exacto, copiado del párrafo", "reemplazar": "cómo queda",
  "pasada": "línea | estilo | ortotipografía | pedido", "motivo": "por qué, en pocas palabras",
  "tipo": "raya", "etiqueta": "solo en «pedido»: lo que pidió el autor, p. ej. «adverbios en -mente»"}]
- «buscar» tiene que salir UNA sola vez en el párrafo: cuantas menos palabras mejor, pero las justas.
- Si en el trozo hay cursiva y cambia algo de ella, copia los *asteriscos* en «buscar» y ponlos en «reemplazar».
- Si dos pasadas tocan las mismas palabras, un solo elemento con el texto final, firmado por la que más pesa.
- Para borrar, «reemplazar» va vacío (""). «tipo» y «etiqueta» son opcionales.
=== FIN ==="""


# Lo que HumanInk deja junto al libro. Solo lo inconfundible, como en latest-chapters.sh: un libro puede
# llamarse «Informe sobre ciegos» y tiene que salir en la lista.
DE_HUMANINK = re.compile(
    r"(?:project-checkpoint\.md|(?:informe-(?:lectura|editor|beta|estilo|mercado|integrado)-|plan-reescritura|"
    r"registro-reescritura).*|.*-para-ti.*\.docx)", re.I)


def decir_cual(carpeta):
    """Ha llegado una carpeta: se enseña qué hay y elige el autor. Adivinarlo es corregirle otro libro."""
    hay = [f for f in os.listdir(carpeta) if not f.startswith((".", "~$")) and not DE_HUMANINK.fullmatch(f)
           and os.path.splitext(f)[1].lower() in EXTENSIONES and os.path.isfile(os.path.join(carpeta, f))]
    hay.sort(key=lambda f: (not f.lower().endswith(".docx"), -os.path.getmtime(os.path.join(carpeta, f))))
    if not hay:
        print(f"✗ «{carpeta}» es una carpeta y no tiene ningún .docx, .md ni .txt. Dime qué fichero corrijo.")
        return 2
    print("✗ Me has dado una carpeta y corrijo un fichero. Pregúntale al autor cuál de estos es:")
    for f in hay[:12]:
        print(f"  · {os.path.join(carpeta, f)}")
    if len(hay) > 12:
        print(f"  … y {len(hay) - 12} más")
    return 2


def cmd_leer(archivo, alcance, secciones):
    archivo = os.path.abspath(os.path.expanduser(archivo or ""))
    if os.path.isdir(archivo):
        return decir_cual(archivo)
    if not os.path.isfile(archivo):
        print(f"✗ No encuentro el fichero «{archivo}».\n"
              "  En Cowork, súbelo a la conversación: desde ahí no veo el disco de tu ordenador.")
        return 2
    ext = os.path.splitext(archivo)[1].lower()
    if ext not in EXTENSIONES:
        print(f"✗ Corrijo ficheros .docx, .md y .txt; este es «{ext or 'sin extensión'}». "
              "Guárdalo como Word (.docx) y me lo pasas otra vez.")
        return 2

    carpeta, clave = carpeta_de(archivo), clave_de(archivo)
    trabajo = os.path.join(carpeta, TRABAJO)
    copias = os.path.join(carpeta, ".awos-snapshots")
    os.makedirs(trabajo, exist_ok=True)
    os.makedirs(copias, exist_ok=True)
    copia = sin_pisar(os.path.join(copias, f"{time.strftime('%Y%m%d-%H%M%S')}-{os.path.basename(archivo)}"))
    shutil.copy2(archivo, copia)

    if ext == ".docx":
        base = archivo
    else:
        base = os.path.join(trabajo, f"base-{clave}.docx")
        montar_base(archivo, base)
    try:
        raiz = D.leer_xml(base)
    except (zipfile.BadZipFile, KeyError, etree.XMLSyntaxError) as e:
        print(f"✗ No puedo abrir «{os.path.basename(archivo)}» como un Word: {e}\n"
              "  Ábrelo en Word, guárdalo otra vez como .docx y vuelve a intentarlo.")
        return 2

    xml = parrafos_de(raiz)
    todos = [{"i": i, "texto": I._texto_vivo(p), "nivel": I._nivel_de(p)} for i, p in enumerate(xml)]
    ps = [p for p in todos if M.norma(p["texto"])]
    if not ps:
        print("✗ El documento no tiene texto que corregir.")
        return 2
    caps, escenas = capitulos_de(ps), escenas_de(ps)

    # Qué se corrige. Se decide aquí, antes de que nadie lea nada: leer el libro entero para corregir un
    # capítulo es lo que hacía durar ocho minutos lo que se hace en uno.
    dentro, fuera, falta = [], [], []
    if secciones:
        dentro, falta = por_secciones(secciones, caps, escenas, len(xml))
    elif alcance and alcance.strip():
        partes = MENOS.split(plano(alcance), maxsplit=1)
        dentro, falta = _nombradas(partes[0], caps, escenas)
        if len(partes) > 1:
            fuera, falta_fuera = _nombradas(partes[1], caps, escenas)
            falta += falta_fuera
        # Un fichero por capítulo: «cap-22.docx» no suele llevar «Capítulo 22» dentro, pero lo es entero.
        suyo = numero_del_fichero(archivo)
        if suyo is not None and falta == [f"el capítulo {suyo}"] and not dentro and len(partes) == 1 \
                and not any(numero_de_capitulo(c["titulo"]) is not None for c in caps):
            dentro, falta = [{"nombre": f"el capítulo {suyo} (el fichero entero)", "desde": 0, "hasta": len(xml) - 1}], []
    print(f"PETICION={M.norma(secciones or alcance or '') or '(no se nombra ninguna sección)'}")
    if falta and not dentro and not fuera:
        imprimir_indice(caps, escenas)
        print("ALCANCE=no-aparece")
        print(f"FALTA={' · '.join(falta)}")
        print("Para y díselo al autor con el índice delante. Si sabes cuál es, repite con --secciones y su id.")
        return 3
    if dentro:
        indices = {i for s in dentro for i in range(s["desde"], s["hasta"] + 1)}
        nombre_alcance = ", ".join(dict.fromkeys(s["nombre"] for s in dentro))
    else:
        indices = set(range(len(xml)))
        nombre_alcance = "el documento entero"
    if fuera:
        indices -= {i for s in fuera for i in range(s["desde"], s["hasta"] + 1)}
        nombre_alcance += " menos " + ", ".join(dict.fromkeys(s["nombre"] for s in fuera))

    listas = I.Listas(base)
    titulos = {c["desde"] for c in caps if c["titulo"]}
    lineas, en_alcance, excluidos, literales, ocultos = [], [], {}, [], []
    for p in ps:
        i = p["i"]
        if i not in indices:
            continue
        motivo = motivo_para_no_tocar(xml[i], p["texto"])
        if motivo:
            excluidos[i] = motivo
            lineas.append((i, f"[{i} no se toca: {motivo}] {M.norma(p['texto'])}", 0, False))
            continue
        par = Parrafo(xml[i])
        en_alcance.append(i)
        ocultos.extend((i, trozo) for trozo in trozos_invisibles(par.W))
        es_titulo = i in titulos or p["nivel"] is not None
        rotulos = [r for r, si in (("título", es_titulo), ("lista", listas.de(xml[i]) is not None),
                                   ("asteriscos", par.literal)) if si]
        if par.literal:
            literales.append(i)
        lineas.append((i, f"[{i}{' ' + ' · '.join(rotulos) if rotulos else ''}] {par.V}", M.cuenta(p["texto"]), es_titulo))
    palabras = sum(x[2] for x in lineas)
    if not en_alcance:
        print(f"✗ En {nombre_alcance} no hay ningún párrafo que se pueda corregir.")
        return 2

    # Los tramos: se corta antes de un título o de un separador; si no llega ninguno, donde toque.
    tramos, actual, n = [], [], 0
    if palabras <= EN_LINEA:
        tramos = [lineas]
    else:
        for x in lineas:
            corte = x[3] or excluidos.get(x[0]) == "separador"
            if actual and ((n >= TRAMO_DESDE and corte) or n + x[2] > TRAMO_HASTA):
                tramos.append(actual)
                actual, n = [], 0
            actual.append(x)
            n += x[2]
        if actual and n:
            tramos.append(actual)
        elif actual:
            tramos[-1].extend(actual)

    apartar_viejos(trabajo, clave)
    textos, propuestas = [], []
    for k, tramo in enumerate(tramos, 1):
        cola = f"-{k:02d}" if len(tramos) > 1 else ""
        textos.append(os.path.join(trabajo, f"texto-{clave}{cola}.txt"))
        propuestas.append(os.path.join(trabajo, f"propuesta-{clave}{cola}.json"))
        with open(textos[-1], "w", encoding="utf-8") as f:
            f.write(CABECERA.format(nombre=os.path.basename(archivo), alcance=corto(nombre_alcance, 120),
                                    tramo=f" · tramo {k} de {len(tramos)}" if cola else "",
                                    tab=TABULADOR, br=SALTO, obj=OBJETO, propuesta=propuestas[-1]))
            f.write("\n".join(x[1] for x in tramo) + "\n")

    prefijo = prefijo_de(raiz)
    escribir_json(os.path.join(trabajo, f"estado-{clave}.json"), {
        "archivo": archivo, "base": base, "sha_archivo": D.sha256_de(archivo), "sha_base": D.sha256_de(base),
        "prefijo": prefijo, "alcance": nombre_alcance, "falta": falta, "en_alcance": en_alcance,
        "excluidos": {str(k): v for k, v in excluidos.items()}, "literales": literales, "palabras": palabras,
        "textos": textos, "propuestas": propuestas, "copia": copia, "fecha": time.strftime("%Y-%m-%d %H:%M")})

    imprimir_indice(caps, escenas)
    print(f"ARCHIVO={archivo}")
    print(f"CARPETA={carpeta}")
    print(f"SNAPSHOT={copia}")
    print(f"PREFIJO={prefijo.strip()}")
    print(f"ALCANCE={nombre_alcance}")
    if falta:
        print(f"FALTA={' · '.join(falta)}")
    print(f"PARRAFOS={len(en_alcance)}")
    print(f"PALABRAS={palabras}")
    grande = _modulo("hi_manuscrito", "hi-manuscrito.py").aviso_grande(palabras)
    if grande:
        print(grande)
    sueltos = {}
    for motivo in excluidos.values():
        if motivo != "separador":
            sueltos[motivo] = sueltos.get(motivo, 0) + 1
    if sueltos:
        print("NO_SE_TOCAN=" + " · ".join(f"{m}: {n}" for m, n in sueltos.items()))
    if any(True for i in en_alcance for _ in xml[i].iter(w("footnoteReference"), w("endnoteReference"))):
        print("AVISO=hay notas al pie o al final: el texto de las notas no se corrige aquí. Díselo al autor.")
    if ocultos:
        print(f"INVISIBLES={len(ocultos)} (letras que no se ven. Quítalas solo si el autor lo pide; si no, díselo. "
              "En «buscar» se escriben así:)")
        for i, trozo in ocultos[:20]:
            print(f"  · [{i}] {en_json(trozo)}")
        if len(ocultos) > 20:
            print(f"  … y {len(ocultos) - 20} más")
    print(f"TRAMOS={len(tramos)}")
    if len(tramos) == 1:
        print(f"TEXTO={textos[0]}")
        print(f"PROPUESTA={propuestas[0]}")
    else:
        for k, (t, q) in enumerate(zip(textos, propuestas), 1):
            print(f"TEXTO_{k:02d}={t}")
            print(f"PROPUESTA_{k:02d}={q}")
    print(FORMATO)
    if len(tramos) == 1:
        print("=== TEXTO ===")
        with open(textos[0], encoding="utf-8") as f:
            print(f.read().rstrip())
        print("=== FIN DEL TEXTO ===")
    return 0


def prefijo_de(raiz):
    """«Corrección · » la primera vez y «Corrección 2 · » la siguiente: si el autor vuelve a pasar el
    corrector sin haber resuelto la ronda anterior, cada una se acepta o se rechaza por su lado."""
    rondas = []
    for autor in D.autores(raiz):
        m = re.match(r"^Corrección(?: (\d+))? · ", autor or "")
        if m:
            rondas.append(int(m.group(1) or 1))
    return f"Corrección {max(rondas) + 1} · " if rondas else "Corrección · "


# --- CORREGIR · 1. cada cambio, en su sitio ---------------------------------------------------------------
def pasada_de(item):
    """→ (pasada, se_ha_adivinado)"""
    dicha = plano(M.norma(str(item.get("pasada") or "")))
    dicha = re.sub(r"^(?:pasada|correccion)\s+(?:de\s+)?", "", dicha).strip(" .:")
    if dicha in SINONIMOS:
        return SINONIMOS[dicha], False

    def esqueleto(s):
        return "".join(c for c in plano(s) if c.isalnum())
    igual = esqueleto(item["buscar"]) == esqueleto(item["reemplazar"])
    return ("ortotipografia" if igual else "estilo"), True


def etiqueta_de(items):
    for x in items:
        if x["pasada"] == "pedido":
            e = "".join(c for c in M.norma(str(x["item"].get("etiqueta") or ""))
                        if unicodedata.category(c)[0] != "C")[:40].strip()
            if e:
                return e
    return ROTULO["pedido"]


def con_cursivas(t):
    """«la *casa*» → [("l", False), … ("c", True), …]"""
    pares, dentro = [], False
    for c in t:
        if c == "*":
            dentro = not dentro
        else:
            pares.append((c, dentro))
    return pares


def revisar_item(item, estado):
    """Lo que se puede decir sin mirar el texto. → (parrafo, buscar, reemplazar)"""
    if not isinstance(item, dict):
        raise Rechazo("no es un objeto con «parrafo», «buscar» y «reemplazar»")
    n = item.get("parrafo")
    if isinstance(n, str) and n.strip().isdigit():
        n = int(n.strip())
    if isinstance(n, bool) or not isinstance(n, int):
        raise Rechazo("«parrafo» tiene que ser el número que va entre corchetes")
    buscar, reemplazar = item.get("buscar"), item.get("reemplazar")
    if not isinstance(buscar, str) or not isinstance(reemplazar, str):
        raise Rechazo("faltan «buscar» o «reemplazar», o no son texto (para borrar, «reemplazar» va vacío)")
    if str(n) in estado["excluidos"]:
        raise Rechazo(f"el párrafo {n} no se toca ({estado['excluidos'][str(n)]})")
    if n not in estado["_alcance"]:
        raise Rechazo(f"el párrafo {n} no está en lo que se corrige ({estado['alcance']})")
    if not buscar.strip():
        raise Rechazo("«buscar» está vacío: para añadir texto, busca la palabra de al lado y repítela en «reemplazar»")
    if re.search(r"[\n\r\t]", buscar + reemplazar) or any(c in buscar + reemplazar for c in MARCADORES + SENALES):
        raise Rechazo("cruza un salto, un tabulador o una nota: haz un cambio a cada lado")
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", buscar + reemplazar):
        raise Rechazo("lleva caracteres de control que Word no admite")
    return n, buscar, reemplazar


def en_json(texto):
    """El texto como se escribe en la propuesta, con lo que no se ve en forma de \\u200b."""
    dicho = json.dumps(texto, ensure_ascii=False)
    return "".join(f"\\u{ord(c):04x}" if ord(c) in NO_SE_VEN else c for c in dicho)


def trozos_invisibles(texto):
    """Cada letra que no se ve, con las palabras justas para que el trozo salga una sola vez."""
    piezas = [m.span() for m in re.finditer(rf"[^\s{''.join(MARCADORES)}]+", texto)]
    fuera = []
    for k, (a, b) in enumerate(piezas):
        if not INVISIBLE.search(texto, a, b):
            continue
        i = j = k
        while not any(c.isalnum() for c in texto[a:b]) or veces(texto, texto[a:b]) > 1:
            if i and not any(c in MARCADORES for c in texto[piezas[i - 1][1]:a]):
                i -= 1
            elif j + 1 < len(piezas) and not any(c in MARCADORES for c in texto[b:piezas[j + 1][0]]):
                j += 1
            else:
                break
            a, b = piezas[i][0], piezas[j][1]
        fuera.append(texto[a:b])
    return fuera


def _unico(texto, buscar):
    n = veces(texto, buscar)
    if n == 1:
        return texto.find(buscar)
    if n > 1:
        raise Rechazo(f"«buscar» sale {n} veces en el párrafo: añade alguna palabra de al lado")
    blando = str.maketrans({" ": " ", " ": " ", "’": "'", "‘": "'", "“": '"', "”": '"'})
    if texto.translate(blando).find(buscar.translate(blando)) >= 0:
        raise Rechazo("«buscar» no coincide por un espacio duro o unas comillas: cópialo tal cual del párrafo")
    vistas = [k for k, c in enumerate(texto) if ord(c) not in NO_SE_VEN]
    limpio = buscar.translate(NO_SE_VEN)
    k = "".join(texto[x] for x in vistas).find(limpio) if limpio else -1
    if k >= 0:
        hay = texto[vistas[k]:vistas[k + len(limpio) - 1] + 1]
        raise Rechazo(f"en ese trozo hay una letra que no se ve: escribe \"buscar\": {en_json(hay)}")
    raise Rechazo("«buscar» no está en el párrafo: cópialo tal cual, letra por letra")


def situar(par, buscar, reemplazar):
    """Dónde cae un cambio. → (s, e, nuevo): `nuevo` es texto llano, o pares (letra, cursiva) si el cambio
    dice algo de la cursiva."""
    if par.literal:
        x = _unico(par.W, buscar)
        reales = [k for k in par.wP[x:x + len(buscar)] if k is not None]
        nuevo = reemplazar
    else:
        if "*" in reemplazar and (reemplazar.count("*") % 2 or "**" in reemplazar):
            raise Rechazo("los asteriscos de «reemplazar» no van por pares (la cursiva se escribe *así*)")
        if "*" in buscar:
            x = _unico(par.V, buscar)
            if par.V[:x].count("*") % 2 or par.V[:x + len(buscar)].count("*") % 2:
                raise Rechazo("«buscar» corta una cursiva por la mitad: cógela entera, con sus dos asteriscos")
            reales = [k for k in par.vP[x:x + len(buscar)] if k is not None]
            nuevo = con_cursivas(reemplazar)
        else:
            x = _unico(par.W, buscar)
            reales = [k for k in par.wP[x:x + len(buscar)] if k is not None]
            nuevo = reemplazar
            if "*" in reemplazar:
                if any(par.it[k] and not par.P[k].isspace() for k in reales):
                    raise Rechazo("en ese trozo ya hay cursiva: cópialo en «buscar» con sus asteriscos")
                nuevo = con_cursivas(reemplazar)
    if not reales:
        raise Rechazo("«buscar» no coge ninguna letra")
    s, e = reales[0], reales[-1] + 1
    if isinstance(nuevo, str):
        igual = nuevo == par.P[s:e]
    else:
        igual = "".join(c for c, _ in nuevo) == par.P[s:e] and all(
            c.isspace() or f == par.it[s + k] for k, (c, f) in enumerate(nuevo))
    if igual:
        raise Rechazo("no cambia nada: lo que pones es lo que ya hay")
    return s, e, nuevo


# --- CORREGIR · 2. la cuenta de lo que hará el motor --------------------------------------------------------
def fichas(pares):
    """Las palabras de un texto con cursivas: [(llano, clave, es_toda_redonda)]. La clave lleva dónde empieza
    y acaba la cursiva, así que «casa» y «*casa*» son palabras distintas. El espacio de dentro de una cursiva
    no separa: «*de facto*» es una sola pieza."""
    n = len(pares)
    antes, despues = [False] * n, [False] * n
    ultimo = False
    for k in range(n):
        antes[k] = ultimo
        if not pares[k][0].isspace():
            ultimo = pares[k][1]
    ultimo = False
    for k in range(n - 1, -1, -1):
        despues[k] = ultimo
        if not pares[k][0].isspace():
            ultimo = pares[k][1]

    fuera, llano, clave, abierta, hubo = [], [], [], False, False
    for k in range(n + 1):
        c, f = pares[k] if k < n else (" ", False)
        dentro = k < n and c == " " and f and antes[k] and despues[k]
        if c == " " and not dentro:
            if abierta:
                clave.append(CIERRA)
            fuera.append(("".join(llano), "".join(clave), not hubo))
            llano, clave, abierta, hubo = [], [], False, False
            continue
        if not c.isspace():
            if f and not abierta:
                clave.append(ABRE)
                abierta = hubo = True
            elif not f and abierta:
                clave.append(CIERRA)
                abierta = False
        llano.append(c)
        clave.append(ESPACIO if dentro else c)
    return fuera


def _forzada(ficha):
    llano, clave, redonda = ficha
    return clave + FORZAR if redonda and llano else clave


def con_senales(viejos, nuevos):
    """El texto que se le da al motor para que marque también lo que solo cambia de cursiva."""
    viejo = "".join(c for c, _ in viejos)
    fv, fn = fichas(viejos), fichas(nuevos)
    sale = []
    for op, _i1, _i2, j1, j2 in difflib.SequenceMatcher(None, [f[1] for f in fv], [f[1] for f in fn],
                                                        autojunk=False).get_opcodes():
        sale.extend(f[0] if op == "equal" else _forzada(f) for f in fn[j1:j2])
    crudo = " ".join(sale)
    if not _cuadra(viejos, nuevos, I._cambios_por_palabra(viejo, crudo)):
        # El motor ha emparejado las palabras de otra manera y dejaría sin tocar alguna que cambia de cursiva.
        crudo = " ".join(_forzada(f) for f in fn)
    if sin_senales(crudo) != "".join(c for c, _ in nuevos):
        raise Rechazo("no consigo escribir esa cursiva sin cambiar el texto: pártelo en dos cambios")
    return crudo


def _cuadra(viejos, nuevos, cambios):
    """¿Lo que el motor deja sin tocar tiene ya la cursiva que tiene que tener?"""
    corre, desde = 0, 0
    for c1, c2, texto in cambios + [(len(viejos), len(viejos), "")]:
        for k in range(desde, c1):
            if not 0 <= k + corre < len(nuevos):
                return False
            if not viejos[k][0].isspace() and viejos[k][1] != nuevos[k + corre][1]:
                return False
        corre += en_crudo(texto) - (c2 - c1)
        desde = c2
    return True


class Simulacion:
    """Lo que el motor irá dejando en un párrafo, cambio a cambio y de derecha a izquierda. Se hace antes
    de tocar el Word para saber si cada cambio cae en un sitio único y se puede escribir ahí."""

    def __init__(self, par):
        self.par = par
        self.crudo = par.P           # el texto vivo tal como lo tendrá el motor, con señales
        self.llano = par.P           # y cómo quedará al quitarlas
        self.cursiva = list(par.it)
        self.tope = len(par.P)       # de aquí a la izquierda no se ha tocado nada

    def _izquierda(self, desde, limite):
        P, k = self.par.P, desde
        while k > limite and P[k - 1].isspace():
            k -= 1
        while k > limite and not P[k - 1].isspace():
            k -= 1
        return max([x for x, _ in self.par.saltos if k < x <= desde], default=k)

    def _derecha(self, desde, limite):
        P, k = self.par.P, desde
        while k < limite and P[k].isspace():
            k += 1
        while k < limite and not P[k].isspace():
            k += 1
        return min([x for x, _ in self.par.saltos if desde <= x < k], default=k)

    def _hasta_ser_unico(self, s, e, limite):
        P = self.par.P
        while veces(self.crudo, P[s:e]) != 1:
            a = self._izquierda(s, limite)
            if a < s:
                s = a
                if veces(self.crudo, P[s:e]) == 1:
                    break
                b = self._derecha(e, self.tope)
            else:
                b = self._derecha(e, self.tope)
                if b == e:
                    raise Rechazo("ese trozo se repite y no tengo palabras alrededor para distinguirlo: "
                                  "busca un trozo más largo")
            e = b
        return s, e

    def _sitio(self, cambios, s):
        """¿Puede el motor escribir estos cambios sin romper un enlace ni saltarse una nota?"""
        par = self.par
        for c1, c2, _texto in cambios:
            a, b = s + c1, s + c2
            if b > a:
                if any(x < b and y > a and not editable for x, y, editable in par.trozos):
                    raise Rechazo("cae en un enlace, un campo o un cambio marcado que sigue sin aceptar: "
                                  "déjalo para el autor")
                if any(a < x < b for x, _ in par.saltos):
                    raise Rechazo("cruza un salto, un tabulador o una nota: haz un cambio a cada lado")
                continue
            sitio = [t for t in par.trozos if t[0] < a <= t[1]] or [t for t in par.trozos if t[0] <= a < t[1]]
            if not sitio or not sitio[0][2]:
                raise Rechazo("ahí no puedo añadir texto (hay un enlace, un campo o un cambio marcado que sigue "
                              "sin aceptar): déjalo para el autor")
            if c1 == 0 and any(x == a for x, _ in par.saltos) and any(t[1] == a for t in par.trozos):
                raise Rechazo("no puedo añadir texto justo detrás de un salto, un tabulador o una nota: "
                              "cambia también la palabra que va detrás")

    def _palabra_en_cursiva(self, k, paso):
        """¿La palabra más cercana a `k` por ese lado va entera en cursiva? None si no hay ninguna."""
        while 0 <= k < len(self.llano) and self.llano[k].isspace():
            k += paso
        if not 0 <= k < len(self.llano):
            return None
        entera = True
        while 0 <= k < len(self.llano) and not self.llano[k].isspace():
            entera = entera and self.cursiva[k]
            k += paso
        return entera

    def _heredada(self, cambios, s, e):
        """Sin asteriscos de por medio, la cursiva de lo nuevo es la de lo que sustituye."""
        mascara, desde = [], s
        for c1, c2, texto in cambios:
            a, b = s + c1, s + c2
            mascara.extend(self.cursiva[desde:a])
            if b > a:
                letras = [self.cursiva[k] for k in range(a, b) if not self.llano[k].isspace()]
                f = bool(letras) and all(letras)
            else:
                lados = [x for x in (self._palabra_en_cursiva(a - 1, -1), self._palabra_en_cursiva(a, 1))
                         if x is not None]
                f = bool(lados) and all(lados)
            mascara.extend([f] * len(texto))
            desde = b
        mascara.extend(self.cursiva[desde:e])
        return mascara

    def aplicar(self, s, e, nuevo, limite):
        """Mete un cambio. → la operación del motor, y si ha hecho falta más contexto."""
        par = self.par
        s2, e2 = self._hasta_ser_unico(s, e, limite)
        buscar = par.P[s2:e2]
        if isinstance(nuevo, str):
            crudo = par.P[s2:s] + nuevo + par.P[e:e2]
            cambios = I._cambios_por_palabra(buscar, crudo)
            mascara = self._heredada(cambios, s2, e2)
        else:
            viejos = list(zip(buscar, par.it[s2:e2]))
            nuevos = viejos[:s - s2] + nuevo + viejos[e - s2:]
            crudo = con_senales(viejos, nuevos)
            cambios = I._cambios_por_palabra(buscar, crudo)
            mascara = [f for _, f in nuevos]
        self._sitio(cambios, s2)
        limpio = sin_senales(crudo)
        if len(limpio) != len(mascara):
            raise Rechazo("no me cuadran las cursivas de ese trozo: hazlo en un cambio más corto")
        if not cambios:
            raise Rechazo("no cambia nada: lo que pones es lo que ya hay")
        self.crudo = self.crudo[:s2] + crudo + self.crudo[e2:]
        self.llano = self.llano[:s2] + limpio + self.llano[e2:]
        self.cursiva = self.cursiva[:s2] + mascara + self.cursiva[e2:]
        self.tope = s2
        return {"op": "reemplazar", "buscar": buscar, "reemplazar": crudo}, (s2, e2) != (s, e)


def cambia_cursiva(par, x):
    """¿Este cambio pone o quita alguna cursiva?"""
    if isinstance(x["nuevo"], str):
        return False
    viejas = [f for c, f in zip(par.P[x["s"]:x["e"]], par.it[x["s"]:x["e"]]) if not c.isspace()]
    nuevas = [f for c, f in x["nuevo"] if not c.isspace()]
    return any(viejas) != any(nuevas) or viejas.count(True) != nuevas.count(True)


def preparar(items, estado, xml, fuera_de_juego):
    """De los cambios propuestos al lote del motor. → (aceptados, rechazados, simulaciones, lote)"""
    buenos, malos = [], []
    parrafos = {}
    for x in items:
        if x["n"] in fuera_de_juego:
            malos.append((x, fuera_de_juego[x["n"]]))
            continue
        try:
            n, buscar, reemplazar = revisar_item(x["item"], estado)
            if n not in parrafos:
                parrafos[n] = Parrafo(xml[n])
            s, e, nuevo = situar(parrafos[n], buscar, reemplazar)
            pasada, adivinada = pasada_de(x["item"])
            buenos.append(dict(x, parrafo=n, s=s, e=e, nuevo=nuevo, pasada=pasada, adivinada=adivinada))
        except Rechazo as err:
            malos.append((x, str(err)))

    por_parrafo = {}
    for x in buenos:
        por_parrafo.setdefault(x["parrafo"], []).append(x)
    pisados = {}
    for suyos in por_parrafo.values():
        for k, a in enumerate(suyos):
            for b in suyos[k + 1:]:
                if a["s"] < b["e"] and b["s"] < a["e"]:
                    pisados.setdefault(a["n"], []).append(b["n"])
                    pisados.setdefault(b["n"], []).append(a["n"])
    for x in buenos:
        if x["n"] in pisados:
            con = ", ".join(str(n) for n in pisados[x["n"]])
            malos.append((x, f"pisa las mismas palabras que el cambio {con}: júntalos en uno"))

    aceptados, simulaciones, lote = [], {}, []
    for n in sorted(por_parrafo):
        suyos = sorted((x for x in por_parrafo[n] if x["n"] not in pisados), key=lambda x: -x["s"])
        if not suyos:
            continue
        sim = Simulacion(parrafos[n])
        hechos = []
        for k, x in enumerate(suyos):
            limite = suyos[k + 1]["e"] if k + 1 < len(suyos) else 0
            try:
                op, mas_contexto = sim.aplicar(x["s"], x["e"], x["nuevo"], limite)
            except Rechazo as err:
                malos.append((x, str(err)))
                sim.tope = min(sim.tope, x["s"])
                continue
            hechos.append((dict(x, mas_contexto=mas_contexto), op))
        if hechos:
            simulaciones[n] = sim
        for x, op in hechos:
            aceptados.append(x)
            lote.append(dict(op, parrafo=n, motivo=str(x["item"].get("motivo") or ""), autor=x["pasada"]))
    etiqueta = etiqueta_de(aceptados)
    for x, op in zip(aceptados, lote):
        x["revisor"] = estado["prefijo"] + (etiqueta if x["pasada"] == "pedido" else ROTULO[x["pasada"]])
        op["autor"] = x["revisor"]
    return aceptados, sorted(malos, key=lambda m: m[0]["n"]), simulaciones, lote


# --- CORREGIR · 3. antes y después del motor --------------------------------------------------------------
def partir_runs(p):
    """Un tramo de Word con texto y además un tabulador, un salto o una nota se parte en uno por cosa. El
    motor copia el tramo entero cada vez que lo corta: perdería el tabulador y duplicaría la nota."""
    for r in [x for x in p.iter(w("r")) if I._es_vivo(x)]:
        hijos = [h for h in r if h.tag != w("rPr")]
        if not any(h.tag == w("t") for h in hijos) or all(h.tag == w("t") for h in hijos):
            continue
        rpr, padre, sitio = r.find(w("rPr")), r.getparent(), r.getparent().index(r)
        nuevos = []
        for h in hijos:
            uno = etree.Element(r.tag, attrib=dict(r.attrib), nsmap=r.nsmap)
            if rpr is not None:
                uno.append(copy.deepcopy(rpr))
            uno.append(h)                      # se lleva el hijo, no una copia: ni se pierde ni se repite
            nuevos.append(uno)
        nuevos[-1].tail, r.tail = r.tail, None
        padre.remove(r)
        for k, uno in enumerate(nuevos):
            padre.insert(sitio + k, uno)


def poner_cursiva(run, si):
    rpr = run.find(w("rPr"))
    if si:
        if rpr is None:
            rpr = etree.Element(w("rPr"))
            run.insert(0, rpr)
        i = rpr.find(w("i"))
        if i is not None:
            i.attrib.pop(w("val"), None)
            return
        # El esquema fija el orden: rStyle, rFonts, b, bCs, i…
        delante = [k for k, h in enumerate(rpr) if h.tag in (w("rStyle"), w("rFonts"), w("b"), w("bCs"))]
        rpr.insert(delante[-1] + 1 if delante else 0, etree.Element(w("i")))
    elif rpr is not None:
        for nombre in ("i", "iCs"):
            e = rpr.find(w(nombre))
            if e is not None and I._encendido(rpr, nombre):
                rpr.remove(e)


def pintar(p, cursiva, prefijo):
    """Quita las señales de lo que ha escrito el motor y le pone a cada letra su cursiva."""
    k = 0
    for run, texto, _ini, _fin in I._runs_vivos(p):
        ins = run.getparent()
        if ins.tag != w("ins") or not (ins.get(w("author")) or "").startswith(prefijo):
            k += len(texto)
            continue
        grupos, blanco = [], ""
        for c in texto:
            if c in (ABRE, CIERRA, FORZAR):
                continue
            c, f = (" " if c == ESPACIO else c), cursiva[k]
            k += 1
            if c.isspace():
                if grupos:
                    grupos[-1][0] += c
                else:
                    blanco += c
            elif grupos and grupos[-1][1] == f:
                grupos[-1][0] += c
            else:
                grupos.append([blanco + c, f])
                blanco = ""
        if blanco:
            grupos.append([blanco, None])
        sitio = ins.index(run)
        ins.remove(run)
        for j, (t, f) in enumerate(grupos):
            nuevo = I._clonar_run(run, t)
            if f is not None:
                poner_cursiva(nuevo, f)
            ins.insert(sitio + j, nuevo)
        if len(ins) == 0:
            ins.getparent().remove(ins)


def comprobar(base, salida, prefijo, simulaciones):
    """El Word, antes de darlo por bueno. → [lo que falla]"""
    r = V.Resultado()
    r.base_path, r.nuevo_path = base, salida
    nuevo = V.integridad(salida, r)
    if nuevo is None:
        return [f"{c['check']}: {c['detalle']}" for c in r.fallos]
    antes = D.leer_xml(base)
    V.preservacion(nuevo, antes, r)
    fallos = [f"{c['check']}: {c['detalle']}" for c in r.fallos]

    de_antes, de_ahora = D.autores(antes), D.autores(nuevo)
    ajenos = [a for a, n in de_ahora.items() if n != de_antes.get(a, 0) and not (a or "").startswith(prefijo)]
    ajenos += [a for a in de_antes if a not in de_ahora]
    if ajenos:
        fallos.append("han cambiado las marcas de otro revisor: " + ", ".join(str(a) for a in ajenos))

    pa, pn = parrafos_de(antes), parrafos_de(nuevo)
    if len(pa) != len(pn):
        fallos.append(f"había {len(pa)} párrafos y ahora hay {len(pn)}")
    else:
        for i, (a, b) in enumerate(zip(pa, pn)):
            quiero = simulaciones[i].llano if i in simulaciones else I._texto_vivo(a)
            if I._texto_vivo(b) != quiero:
                fallos.append(f"el párrafo {i} no queda como se pidió")
            elif i in simulaciones:
                queda = Parrafo(b)
                if any(not c.isspace() and x != y for c, x, y in zip(queda.P, queda.it, simulaciones[i].cursiva)):
                    fallos.append(f"las cursivas del párrafo {i} no quedan como se pidió")

    vuelta = D.normalizar(D.texto(M.rechazar_de(D.leer_xml(salida), prefijo), D.ACEPTAR)).split()
    if vuelta != D.normalizar(D.texto(antes, D.ACEPTAR)).split():
        fallos.append("al rechazar mis cambios no vuelve el texto del autor")
    with zipfile.ZipFile(salida) as z:
        if any(s in z.read("word/document.xml").decode("utf-8", "replace") for s in SENALES):
            fallos.append("han quedado señales internas en el texto")
    return fallos


# --- CORREGIR · la orden ------------------------------------------------------------------------------------
def cargar_estado(archivo):
    clave = clave_de(archivo)
    for d in dict.fromkeys((carpeta_de(archivo), os.path.dirname(archivo), os.getcwd())):
        ruta = os.path.join(d, TRABAJO, f"estado-{clave}.json")
        if os.path.isfile(ruta):
            with open(ruta, encoding="utf-8") as f:
                estado = json.load(f)
            if os.path.abspath(estado.get("archivo", "")) == archivo:
                return estado, os.path.join(d, TRABAJO)
    return None, None


def cargar_propuestas(rutas):
    """Todos los cambios, numerados seguidos. → (items, error)"""
    items = []
    for ruta in rutas:
        if not os.path.isfile(ruta):
            return None, f"✗ Falta la propuesta «{ruta}». Si en ese texto no hay nada que cambiar, escribe en ella []."
        try:
            with open(ruta, encoding="utf-8-sig") as f:
                datos = json.load(f)
        except json.JSONDecodeError as e:
            return None, (f"✗ La propuesta «{ruta}» no es un JSON válido: línea {e.lineno}, columna {e.colno} "
                          f"({e.msg}). Suele ser una comilla recta \" sin barra delante dentro de un texto.")
        except UnicodeDecodeError:
            return None, f"✗ La propuesta «{ruta}» no está en UTF-8: vuelve a escribirla."
        if isinstance(datos, dict):
            datos = datos.get("cambios")
        if not isinstance(datos, list):
            return None, f"✗ La propuesta «{ruta}» tiene que ser una lista de cambios ([] si no hay ninguno)."
        for item in datos:
            items.append({"n": len(items) + 1, "item": item})
    return items, None


def contar(palabras):
    cuenta = {}
    for p in palabras:
        cuenta[p] = cuenta.get(p, 0) + 1
    return " · ".join(f"{k}: {n}" for k, n in sorted(cuenta.items(), key=lambda kv: -kv[1]))


def decir_malos(malos):
    for x, motivo in malos:
        item = x["item"] if isinstance(x["item"], dict) else {}
        print(f"  ✗ cambio {x['n']} · párrafo {item.get('parrafo', '?')} · «{corto(str(item.get('buscar', '')), 50)}»: {motivo}")


def guardar_malos(trabajo, clave, malos):
    ruta = os.path.join(trabajo, f"rechazados-{clave}.json")
    escribir_json(ruta, [{"n": x["n"], "por_que": motivo, "cambio": x["item"]} for x, motivo in malos])
    return ruta


def cmd_corregir(archivo, propuesta, sin_los_malos):
    archivo = os.path.abspath(os.path.expanduser(archivo or ""))
    if not os.path.isfile(archivo):
        print(f"✗ No encuentro el fichero «{archivo}».")
        return 2
    estado, trabajo = cargar_estado(archivo)
    if not estado:
        print("✗ Todavía no he leído este documento: empieza por «hi-correccion.py leer».")
        return 2
    base, prefijo, clave = estado["base"], estado["prefijo"], clave_de(archivo)
    if D.sha256_de(archivo) != estado["sha_archivo"] or not os.path.isfile(base) \
            or D.sha256_de(base) != estado["sha_base"]:
        print("✗ El documento ha cambiado desde que lo leí: los números de párrafo ya no valen. Vuelve a leerlo.")
        return 2
    estado["_alcance"] = set(estado["en_alcance"])
    items, error = cargar_propuestas(
        [os.path.abspath(p.strip()) for p in propuesta.split(",") if p.strip()] if propuesta else estado["propuestas"])
    if error:
        print(error)
        return 2

    xml = parrafos_de(D.leer_xml(base))
    prep = os.path.join(trabajo, f"prep-{clave}.docx")
    marcado = os.path.join(trabajo, f"marcado-{clave}.docx")
    fuera_de_juego, informe = {}, None
    for vuelta in (1, 2):
        aceptados, malos, simulaciones, lote = preparar(items, estado, xml, fuera_de_juego)
        if malos and not sin_los_malos:
            print(f"RECHAZADOS={len(malos)}")
            decir_malos(malos)
            print(f"DETALLE={guardar_malos(trabajo, clave, malos)}")
            print("No he escrito ningún Word. Arregla esos cambios en la propuesta (los demás valen) y repite. "
                  "Los que no tengan arreglo, quítalos y cuéntaselos al autor.")
            return 1
        if not aceptados:
            break
        raiz = D.leer_xml(base)
        suyos = parrafos_de(raiz)
        for n in simulaciones:
            partir_runs(suyos[n])
        I._escribir(base, raiz, prep)
        informe = I.aplicar(prep, marcado, lote, marcado=True)
        if not informe["fallidas"]:
            break
        for d in informe["detalle"]:
            if not d["ok"]:
                fuera_de_juego[aceptados[d["n"]]["n"]] = f"el motor no ha podido escribirlo ({d['error']})"
        informe = None                          # esta vuelta no vale: o se repite sin ellos, o se dice
        if vuelta == 2 or not sin_los_malos:
            dichos = {x["n"] for x, _ in malos}
            aceptados, malos = [], malos + [(x, fuera_de_juego[x["n"]]) for x in items
                                            if x["n"] in fuera_de_juego and x["n"] not in dichos]
            print(f"RECHAZADOS={len(malos)}")
            decir_malos(malos)
            print(f"DETALLE={guardar_malos(trabajo, clave, malos)}")
            print("No he escrito ningún Word.")
            for f in (prep, marcado):
                if os.path.exists(f):
                    os.remove(f)
            return 1

    if malos:
        print(f"RECHAZADOS={len(malos)}")
        decir_malos(malos)
        print(f"DETALLE={guardar_malos(trabajo, clave, malos)}")
    if not aceptados:
        print("SIN_CAMBIOS=1")
        print("No hay ningún cambio que escribir: no entrego ningún Word.")
        return 0

    # Las cursivas y las señales, sobre lo que ha dejado el motor.
    raiz = D.leer_xml(marcado)
    suyos = parrafos_de(raiz)
    fallos = [f"el párrafo {n} no ha quedado como esperaba" for n, sim in simulaciones.items()
              if I._texto_vivo(suyos[n]) != sim.crudo]
    tallo = re.sub(r"-corregido(?: \(\d+\))?$", "", os.path.splitext(os.path.basename(archivo))[0])
    salida = sin_pisar(os.path.join(os.path.dirname(trabajo), f"{tallo}-corregido.docx"))
    listo = os.path.join(trabajo, f"listo-{clave}.docx")
    if not fallos:
        for n, sim in simulaciones.items():
            pintar(suyos[n], sim.cursiva, prefijo)
        I._activar_track_changes(marcado, raiz, listo)
        fallos = comprobar(base, listo, prefijo, simulaciones)
    if fallos:
        malo = os.path.join(trabajo, "no-valen")
        os.makedirs(malo, exist_ok=True)
        ultimo = listo if os.path.exists(listo) else marcado
        a_donde = sin_pisar(os.path.join(malo, f"{time.strftime('%Y%m%d-%H%M%S')}-{clave}.docx"))
        shutil.move(ultimo, a_donde)
        for f in (prep, marcado):
            if os.path.exists(f):
                os.remove(f)
        print("VERIFICADO=1")
        for f in fallos[:12]:
            print(f"  ✗ {f}")
        print(f"No entrego el Word porque no pasa la comprobación. Queda aparte, por si hay que mirarlo: {a_donde}")
        return 1
    shutil.move(listo, salida)
    for f in (prep, marcado):
        if os.path.exists(f):
            os.remove(f)

    cursivas = sum(1 for x in aceptados if cambia_cursiva(simulaciones[x["parrafo"]].par, x))
    vinetas = informe.get("vinetas_quitadas", 0)
    adivinadas = [x["n"] for x in aceptados if x["adivinada"]]
    escribir_json(os.path.join(trabajo, f"aplicados-{clave}.json"), {
        "word": salida, "alcance": estado["alcance"], "fecha": time.strftime("%Y-%m-%d %H:%M"),
        "cambios": [{"n": x["n"], "parrafo": x["parrafo"], "revisor": x["revisor"],
                     "con_mas_contexto": x["mas_contexto"], "cambio": x["item"]} for x in aceptados]})
    print(f"APLICADOS={len(aceptados)}")
    print("POR_PASADA=" + contar(ROTULO[x["pasada"]] for x in aceptados))
    tipos = [M.norma(str(x["item"].get("tipo") or "")).lower() for x in aceptados]
    if any(tipos):
        print("POR_TIPO=" + contar(t or "sin tipo" for t in tipos))
    if cursivas:
        print(f"CURSIVAS={cursivas}")
    if vinetas:
        print(f"GUIONES_DE_LISTA_QUITADOS={vinetas} (guiones de lista que ahora son rayas de diálogo)")
    print("REVISORES=" + " | ".join(dict.fromkeys(x["revisor"] for x in aceptados)))   # los nombres llevan «·»
    if adivinadas:
        print(f"AVISO=no decían bien su pasada y la he deducido: {', '.join(str(n) for n in adivinadas)}")
    print(f"WORD={salida}")
    print("VERIFICADO=0")
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    orden = argv[0] if argv else ""
    if orden not in ("leer", "corregir"):
        print(__doc__)
        return 2
    con_valor = ("--alcance", "--secciones", "--propuesta")
    sueltos, k = [], 1
    while k < len(argv):
        if argv[k] in con_valor:
            k += 2
            continue
        if not argv[k].startswith("--"):
            sueltos.append(argv[k])
        k += 1
    archivo = sueltos[0] if sueltos else ""
    if orden == "leer":
        return cmd_leer(archivo, M._opcion(argv, "--alcance"), M._opcion(argv, "--secciones"))
    return cmd_corregir(archivo, M._opcion(argv, "--propuesta"), "--sin-los-malos" in argv)


if __name__ == "__main__":
    sys.exit(main())
