#!/usr/bin/env python3
"""intervene.py — aplica un lote de intervenciones sobre un .docx SIN reconstruirlo.

La diferencia con `md2docx.py --base` es toda: aquél abre el documento, se queda con
`paragraph.text` y escribe uno nuevo desde cero, así que pierde el formato, las tablas, las
imágenes y el control de cambios previo. Aquí se abre el .docx como zip, se opera sobre
`word/document.xml` con lxml **dentro de los `<w:p>` que ya existen**, y todo lo demás del
paquete se copia byte a byte. Lo que no se toca, no cambia.

Dos modos:
    firme      el texto se edita directamente (el build nuevo es el estado nuevo)
    marcado    se generan <w:ins>/<w:del> con autor de revisión, para aceptar/rechazar en Word

El modo marcado se reserva para pasadas mecánicas y masivas (ortotipografía, canon), donde
revisar cambio a cambio es absurdo pero rechazar en bloque por autor es un clic. Las escenas
nuevas entran en firme sobre un build nuevo: el rollback lo da la numeración, no las marcas.

El diff es a nivel de PALABRA dentro del párrafo, no de párrafo entero: reemplazar un adjetivo
marca ese adjetivo, no las trescientas palabras que lo rodean.

Formato del lote (JSON, lista de intervenciones):

    [
      {"op": "reemplazar", "parrafo": 412, "huella": "El coche negro se detuvo",
       "buscar": "muy despacio", "reemplazar": "sin prisa",
       "autor": "Fase 6 · adverbios", "motivo": "adverbio por verbo exacto"},

      {"op": "insertar_despues", "parrafo": 800, "huella": "cerró la puerta",
       "texto": ["Párrafo nuevo uno.", "Párrafo nuevo dos."],
       "autor": "Fase 5 · el embarcadero"},

      {"op": "borrar_parrafo", "parrafo": 1201, "huella": "Como decíamos antes,",
       "autor": "Fase 1 · poda"}
    ]

El **anclaje** es doble: índice de párrafo + huella de texto. Si la huella no está donde dice el
índice, se busca en una ventana alrededor; si tampoco, la intervención FALLA y se informa. Nunca
se aplica a ciegas: un ancla que se ha movido y se aplica igual corrompe el manuscrito en
silencio, que es el peor fallo posible en un libro.

Uso:
    intervene.py <entrada.docx> <salida.docx> --lote lote.json [--marcado] [--autor "X"]
    intervene.py <entrada.docx> --listar [--desde N] [--hasta N]   # índices y huellas
    intervene.py ... --dry-run                                     # sin escribir nada
"""
import argparse
import copy
import difflib
import json
import os
import re
import shlex
import shutil
import sys
import zipfile
from datetime import datetime, timezone

try:
    from lxml import etree
except ImportError:  # equipo rojo, 24-sep-2026: un traceback de Python no le dice nada a un autor
    import sys as _sys
    from _utf8 import salida_en_utf8 as _en_utf8   # este aviso sale antes de llegar a main()
    _en_utf8()
    _sys.exit("✗ Falta el módulo «lxml», que necesito para leer y escribir el control de cambios de Word.\n"
              "  En tu ordenador: python3 -m pip install lxml. En Cowork, dímelo en el chat y lo resolvemos.")

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import docxtc as D  # noqa: E402
from docxtc import w  # noqa: E402

FECHA = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class ErrorDeAnclaje(Exception):
    """El ancla no se encontró. Nunca se aplica una intervención a ciegas."""


# ─────────────────────── utilidades de runs ───────────────────────

def _es_vivo(run):
    """¿Este <w:r> forma parte del texto actual? (no está dentro de un <w:del>)"""
    n = run.getparent()
    while n is not None:
        if n.tag == w("del"):
            return False
        if n.tag == w("p"):
            return True
        n = n.getparent()
    return True


def _runs_vivos(p):
    """[(run, texto, ini, fin)] sobre el texto visible del párrafo, en orden."""
    fuera, pos = [], 0
    for r in p.iter(w("r")):
        if not _es_vivo(r):
            continue
        t = "".join(n.text or "" for n in r if n.tag == w("t"))
        if not t:
            continue
        fuera.append([r, t, pos, pos + len(t)])
        pos += len(t)
    return fuera


def _en_tabla(p):
    """¿Este párrafo está dentro de una tabla?

    Importa para el BORRADO, que es la operación destructiva: una celda vacía deja la tabla con
    una fila fantasma y el autor no entiende qué ha pasado. Y es un caso real, no teórico: el
    texto que extrae `docxtc` incluye las celdas, así que un diff del documento entero contra una
    propuesta que solo trae la prosa las lee como líneas borradas.
    """
    n = p.getparent()
    while n is not None:
        if n.tag == w("tbl"):
            return True
        n = n.getparent()
    return False


def _con_campo(p):
    """¿El párrafo lleva un campo de Word (índice, número de página, referencia)?

    Sus runs no son prosa: título, tabulador y el resultado de un PAGEREF que Word recalcula. Al
    reescribirlos se pierde el tabulador y «rechazar todo» ya no devuelve el original (Rais,
    24-sep: una corrección de 88 minutos descartada por las entradas del índice). No se tocan: el
    índice lo regenera Word desde los títulos.
    """
    return (p.find(f".//{{{D.W}}}fldChar") is not None or p.find(f".//{{{D.W}}}instrText") is not None
            or p.find(f".//{{{D.W}}}fldSimple") is not None)


def _texto_vivo(p):
    return "".join(x[1] for x in _runs_vivos(p))


def _clonar_run(run, texto, borrado=False):
    """Copia un <w:r> con su formato (rPr) y otro texto. delText si va dentro de <w:del>."""
    nuevo = copy.deepcopy(run)
    for hijo in list(nuevo):
        if hijo.tag in (w("t"), w("delText"), w("tab"), w("br"), w("cr")):
            nuevo.remove(hijo)
    et = etree.SubElement(nuevo, w("delText") if borrado else w("t"))
    et.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    et.text = texto
    return nuevo


def _marca(tag, autor, contador):
    e = etree.Element(w(tag))
    e.set(w("id"), str(next(contador)))
    e.set(w("author"), autor)
    e.set(w("date"), FECHA)
    return e


def _partir_run(entrada, desplazamiento):
    """Parte un run en dos por un desplazamiento local. Devuelve (izquierda, derecha)."""
    run, texto = entrada[0], entrada[1]
    izq = _clonar_run(run, texto[:desplazamiento]) if desplazamiento > 0 else None
    der = _clonar_run(run, texto[desplazamiento:]) if desplazamiento < len(texto) else None
    return izq, der


# ─────────────────────── operaciones ───────────────────────

# Dentro del tramo que se reemplaza, SOLO LO QUE CAMBIA (César, 4-oct-2026: «cuando hay tres acentos
# mal en un párrafo de cinco líneas, reescribe todo el párrafo; así es complicado seguir qué ha hecho»).
# El lote trae un tramo por párrafo —de la primera palabra que cambia a la última—, y se tachaba entero
# y se volvía a escribir entero: tres acentos eran cinco líneas en rojo. Ahora se compara palabra a
# palabra y se marca cada cambio en su sitio; lo que no cambia ni se toca, y conserva su formato (antes
# una cursiva en medio del tramo se perdía, también al rechazar).
_ISLA = 2   # palabras iguales entre dos cambios que no merecen quedarse sin marcar: «cuatro se disponían»
#             → «cuatro, se repartían» se lee mejor como un cambio que como dos con un «se» en medio.
#             Una frase reescrita queda así como un bloque, y no como confeti de palabras sueltas.


def _cambios_por_palabra(viejo, nuevo):
    """[(c1, c2, texto)] sobre los caracteres de `viejo`: qué tramo se quita y qué se pone en su sitio.

    Con las palabras partidas por UN espacio, como las parte `lote.py`: así aceptar todo devuelve
    `nuevo` carácter a carácter, dobles espacios incluidos.
    """
    if viejo == nuevo:
        return []
    a, b = viejo.split(" "), nuevo.split(" ")
    desde = [0]
    for t in a:
        desde.append(desde[-1] + len(t) + 1)          # dónde empieza cada palabra de `viejo`
    ops = [list(o) for o in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()]
    # Las islas pequeñas entre dos cambios se funden con ellos.
    fundidos = []
    for k, o in enumerate(ops):
        isla = (o[0] == "equal" and 0 < k < len(ops) - 1
                and sum(1 for t in a[o[1]:o[2]] if t) <= _ISLA)
        if fundidos and fundidos[-1][0] != "equal" and (o[0] != "equal" or isla):
            fundidos[-1][2], fundidos[-1][4] = o[2], o[4]
        else:
            fundidos.append(o)
    cambios = []
    for tag, i1, i2, j1, j2 in fundidos:
        if tag == "equal":
            continue
        texto = " ".join(b[j1:j2])
        if i1 == i2:                                  # solo entra texto: con su espacio, delante o detrás
            if j1 == j2:
                continue
            if i1 < len(a):
                cambios.append((desde[i1], desde[i1], texto + " "))
            else:
                cambios.append((len(viejo), len(viejo), " " + texto))
            continue
        c1, c2 = desde[i1], desde[i2] - 1             # de la primera palabra al final de la última
        if j1 == j2:                                  # solo sale texto: se lleva un espacio consigo
            if i2 < len(a):
                c2 += 1
            elif i1 > 0:
                c1 -= 1
        cambios.append((c1, c2, texto))
    return cambios


def _sustituir(p, i, j, nuevo, autor, marcado, contador):
    """Quita los caracteres [i, j) del texto vivo del párrafo y pone `nuevo` en su sitio.

    Parte los runs por los bordes exactos y reconstruye: [antes] [del: viejo] [ins: nuevo] [después].
    Lo tachado conserva el formato de cada run del que sale; lo nuevo toma el del primero.
    """
    vivos = _runs_vivos(p)
    if i == j:
        # Una inserción pura: en el run que acaba ahí (hereda su formato), o en el primero si es al principio.
        dentro = [x for x in vivos if x[2] < i <= x[3]] or [x for x in vivos if x[2] <= i < x[3]]
        if not dentro:
            raise ErrorDeAnclaje("no hay dónde insertar dentro del párrafo")
        afectados = [dentro[0]]
    else:
        afectados = [x for x in vivos if x[3] > i and x[2] < j]
    primero, ultimo = afectados[0], afectados[-1]
    ancla = primero[0]
    padre = ancla.getparent()
    posicion = list(padre).index(ancla)

    izq, _ = _partir_run(primero, i - primero[2])
    _, der = _partir_run(ultimo, j - ultimo[2])

    nuevos = []
    if izq is not None:
        nuevos.append(izq)
    if marcado:
        if j > i:
            d = _marca("del", autor, contador)
            for x in afectados:
                d.append(_clonar_run(x[0], x[1][max(i, x[2]) - x[2]:min(j, x[3]) - x[2]], borrado=True))
            nuevos.append(d)
        if nuevo:
            ins = _marca("ins", autor, contador)
            ins.append(_clonar_run(primero[0], nuevo))
            nuevos.append(ins)
    elif nuevo:
        nuevos.append(_clonar_run(primero[0], nuevo))
    if der is not None:
        nuevos.append(der)

    for x in afectados:                       # fuera los originales
        x[0].getparent().remove(x[0])
    for k, e in enumerate(nuevos):            # dentro los nuevos, en su sitio
        padre.insert(posicion + k, e)


def op_reemplazar(p, buscar, reemplazar, autor, marcado, contador):
    """Sustituye `buscar` por `reemplazar` dentro del párrafo, preservando el formato.

    Localiza el tramo sobre el texto vivo (que puede cruzar varios runs) y, dentro de él, marca solo
    lo que cambia, palabra a palabra (ver `_cambios_por_palabra`).
    """
    vivos = _runs_vivos(p)
    if not vivos:
        raise ErrorDeAnclaje("párrafo sin texto vivo")
    completo = "".join(x[1] for x in vivos)
    i = completo.find(buscar)
    if i < 0:
        raise ErrorDeAnclaje(f"no encuentro {buscar!r} en el párrafo")
    if completo.find(buscar, i + 1) >= 0:
        raise ErrorDeAnclaje(f"{buscar!r} aparece más de una vez: amplía el fragmento")
    # De atrás hacia delante: un cambio no mueve el sitio de los que quedan a su izquierda.
    for c1, c2, texto in reversed(_cambios_por_palabra(buscar, reemplazar or "")):
        _sustituir(p, i + c1, i + c2, texto, autor, marcado, contador)
    return 1


def op_insertar_despues(p, textos, autor, marcado, contador, desde=0, antes=False):
    """Añade párrafos nuevos detrás de `p`, heredando su estilo.

    `autor` puede ser una lista, uno por párrafo: en una versión que junta varias pasadas, cada
    párrafo nuevo lleva el revisor de la suya (3-oct-2026). `desde`: cuántos párrafos nuevos lleva ya
    detrás ese mismo `p`, para que una segunda inserción quede detrás de la primera y no delante.
    `antes`: los párrafos entran DELANTE de `p` (un párrafo nuevo que abre el capítulo no tiene otro
    del que colgar: detrás del título heredaría su estilo; delante del primero hereda el del texto).
    """
    padre = p.getparent()
    # Delante de `p`: el k-ésimo va en pos + k - 1, y `p` se va corriendo detrás de todos.
    pos = list(padre).index(p) - 1 if antes else list(padre).index(p) + desde
    autores = autor if isinstance(autor, (list, tuple)) else None
    # De quién hereda el estilo. Detrás de un TÍTULO lo nuevo es texto, no otro título: toma el del
    # primer párrafo de texto que le sigue (y si no hay ninguno, el normal).
    modelo = p
    if not antes and _nivel_de(p) is not None:
        modelo = next((h for h in p.itersiblings(w("p")) if _nivel_de(h) is None), None)
    for k, t in enumerate(textos):
        autor = autores[k] if autores else autor
        nuevo = etree.Element(w("p"))
        ppr_orig = modelo.find(w("pPr")) if modelo is not None else None
        if ppr_orig is not None:
            ppr = copy.deepcopy(ppr_orig)
            for basura in ppr.findall(w("rPr")):
                ppr.remove(basura)
            nuevo.append(ppr)
        if marcado:
            # la MARCA de párrafo va insertada: al rechazar, el salto desaparece
            ppr = nuevo.find(w("pPr"))
            if ppr is None:
                ppr = etree.SubElement(nuevo, w("pPr"))
            rpr = etree.SubElement(ppr, w("rPr"))
            rpr.append(_marca("ins", autor, contador))
            ins = _marca("ins", autor, contador)
            r = etree.SubElement(ins, w("r"))
            et = etree.SubElement(r, w("t"))
            et.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            et.text = t
            nuevo.append(ins)
        else:
            r = etree.SubElement(nuevo, w("r"))
            et = etree.SubElement(r, w("t"))
            et.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            et.text = t
        padre.insert(pos + 1 + k, nuevo)
    return len(textos)


def op_borrar_parrafo(p, autor, marcado, contador):
    """Elimina el párrafo. En modo marcado se marca el texto y la marca de fin como borrados."""
    if not marcado:
        p.getparent().remove(p)
        return 1
    vivos = _runs_vivos(p)
    for run, texto, _, _ in vivos:
        padre = run.getparent()
        pos = list(padre).index(run)
        d = _marca("del", autor, contador)
        d.append(_clonar_run(run, texto, borrado=True))
        padre.remove(run)
        padre.insert(pos, d)
    ppr = p.find(w("pPr"))
    if ppr is None:
        ppr = etree.Element(w("pPr"))
        p.insert(0, ppr)
    rpr = ppr.find(w("rPr"))
    if rpr is None:
        rpr = etree.SubElement(ppr, w("rPr"))
    rpr.append(_marca("del", autor, contador))
    return 1


# ─────────────────────── viñetas de guion ───────────────────────
# «Las rayas de diálogo las coloca, pero no borra guiones» (César, 4-oct-2026). El guion con que
# muchos autores abren sus diálogos NO es texto: al escribir «- Hola» Word lo convierte en una lista
# con viñeta de guion. El modelo ve «Hola», propone «—Hola», y el resultado era «- —Hola»: la raya
# puesta y el guion donde estaba, porque es formato del párrafo y nadie lo tocaba.
#
# Cuando un reemplazo deja con raya de diálogo un párrafo que lleva viñeta de guion, el párrafo deja
# de ser lista y toma el formato de la prosa del documento (el que más se repite en su texto corrido).
# Va MARCADO (<w:pPrChange>): Word lo enseña como cambio de formato, y rechazarlo todo devuelve la
# lista. Una lista de verdad —la que no recibe una raya— no se toca.

GUIONES_DE_LISTA = set("-–—‐‑‒―−\uf02d")
RAYAS = ("—", "―")

# El orden de los hijos de <w:pPr> lo fija el esquema; un pPr desordenado es un documento que Word repara.
_ORDEN_PPR = ("pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr", "widowControl", "numPr",
              "suppressLineNumbers", "pBdr", "shd", "tabs", "suppressAutoHyphens", "kinsoku", "wordWrap",
              "overflowPunct", "topLinePunct", "autoSpaceDE", "autoSpaceDN", "bidi", "adjustRightInd",
              "snapToGrid", "spacing", "ind", "contextualSpacing", "mirrorIndents", "suppressOverlap", "jc",
              "textDirection", "textAlignment", "textboxTightWrap", "outlineLvl", "divId", "cnfStyle",
              "rPr", "sectPr")
# Lo que hace que un párrafo «se vea» como el de al lado: eso se toma del vecino.
_DEL_VECINO = ("pStyle", "widowControl", "spacing", "ind", "contextualSpacing", "mirrorIndents", "jc", "textAlignment")


def _val(e):
    return e.get(w("val")) if e is not None else None


class Listas:
    """Qué numeración lleva cada párrafo: la suya (<w:numPr>) o la de su estilo."""

    def __init__(self, entrada):
        self.niveles = {}   # numId → {ilvl: (formato, texto de la viñeta)}
        self.estilos = {}   # styleId → {"num": (numId, ilvl) | None, "base": styleId | None}
        try:
            with zipfile.ZipFile(entrada) as z:
                nombres = set(z.namelist())
                num = etree.fromstring(z.read("word/numbering.xml")) if "word/numbering.xml" in nombres else None
                est = etree.fromstring(z.read("word/styles.xml")) if "word/styles.xml" in nombres else None
        except (zipfile.BadZipFile, etree.XMLSyntaxError, KeyError):
            num = est = None
        if num is not None:
            abstractos = {}
            for a in num.findall(w("abstractNum")):
                abstractos[a.get(w("abstractNumId"))] = {
                    lvl.get(w("ilvl")): (_val(lvl.find(w("numFmt"))), _val(lvl.find(w("lvlText"))) or "")
                    for lvl in a.findall(w("lvl"))}
            for n in num.findall(w("num")):
                niveles = dict(abstractos.get(_val(n.find(w("abstractNumId"))), {}))
                for o in n.findall(w("lvlOverride")):
                    lvl = o.find(w("lvl"))
                    if lvl is not None:
                        niveles[o.get(w("ilvl"))] = (_val(lvl.find(w("numFmt"))), _val(lvl.find(w("lvlText"))) or "")
                self.niveles[n.get(w("numId"))] = niveles
        if est is not None:
            for st in est.findall(w("style")):
                numPr = st.find(f"{w('pPr')}/{w('numPr')}")
                self.estilos[st.get(w("styleId"))] = {
                    "num": (_val(numPr.find(w("numId"))), _val(numPr.find(w("ilvl")))) if numPr is not None else None,
                    "base": _val(st.find(w("basedOn")))}

    def _del_estilo(self, estilo):
        for _ in range(12):                      # la cadena de «basado en», sin dar vueltas
            e = self.estilos.get(estilo)
            if not e:
                return None
            if e["num"] and e["num"][0]:
                return e["num"]
            estilo = e["base"]
        return None

    def de(self, p):
        """(numId, ilvl) del párrafo, o None si no es un elemento de lista."""
        pPr = p.find(w("pPr"))
        if pPr is None:
            return None
        numPr = pPr.find(w("numPr"))
        if numPr is not None:
            numId, ilvl = _val(numPr.find(w("numId"))), _val(numPr.find(w("ilvl")))
        else:
            suyo = self._del_estilo(_val(pPr.find(w("pStyle"))))
            numId, ilvl = suyo if suyo else (None, None)
        return (numId, ilvl or "0") if numId and numId != "0" else None

    def guion(self, p):
        """La viñeta del párrafo si es un guion; None si no es lista o su viñeta es otra cosa."""
        n = self.de(p)
        if not n:
            return None
        formato, texto = self.niveles.get(n[0], {}).get(n[1], (None, ""))
        return texto if formato == "bullet" and texto.strip() and set(texto.strip()) <= GUIONES_DE_LISTA else None

    def estilo_de_lista(self, estilo):
        return bool(estilo) and self._del_estilo(estilo) is not None


def _empieza_con_raya(texto):
    return str(texto or "").lstrip().startswith(RAYAS)


_MINIMO_DE_PROSA = 8      # palabras: por debajo, un párrafo puede ser un separador, un pie o un rótulo


def _prosa_del_documento(parrafos_xml, listas):
    """El párrafo de prosa «tipo» del documento: el formato que más se repite en su texto corrido.

    Antes se tomaba el párrafo «normal» más cercano, y el más cercano a un diálogo que cierra una
    escena es el separador: «* * *», centrado. La réplica copiaba el centrado, y como se va de atrás
    hacia delante, la anterior copiaba a la última: dos de tres diálogos centrados (equipo rojo, 4-oct).
    Lo mismo con un pie de foto o un «CAPÍTULO 3» en negrita sin estilo de título. El cuerpo del
    libro no es el vecino: es lo que más hay. Texto corrido = sin lista, sin nivel de título, fuera
    de tablas, sin campos, de ocho palabras o más y sin centrar.
    """
    cuenta, ejemplo = {}, {}
    for q in parrafos_xml:
        if listas.de(q) is not None or _nivel_de(q) is not None or _en_tabla(q) or _con_campo(q):
            continue
        if len(_texto_vivo(q).split()) < _MINIMO_DE_PROSA:
            continue
        pPr = q.find(w("pPr"))
        suyos = {h.tag: h for h in pPr} if pPr is not None else {}
        if _val(suyos.get(w("jc"))) in ("center", "right", "end"):
            continue
        clave = tuple(etree.tostring(suyos[w(n)]) if w(n) in suyos else b"" for n in _DEL_VECINO)
        cuenta[clave] = cuenta.get(clave, 0) + 1
        ejemplo.setdefault(clave, q)
    return ejemplo[max(cuenta, key=cuenta.get)] if cuenta else None


def op_quitar_vineta(p, modelo, listas, autor, marcado, contador):
    """El párrafo deja de ser un elemento de lista y toma el formato de `modelo` (un párrafo normal).

    Sin modelo se queda con lo suyo menos la lista: sin numeración, sin su sangría y sin su estilo si
    era un estilo de lista. Devuelve False si no se toca (ya tiene un cambio de formato pendiente).
    """
    viejo = p.find(w("pPr"))
    if viejo is None or viejo.find(w("pPrChange")) is not None:
        return False
    suyos = {h.tag: h for h in viejo}
    pPr_modelo = modelo.find(w("pPr")) if modelo is not None else None
    del_modelo = {h.tag: h for h in pPr_modelo} if pPr_modelo is not None else {}
    nuevo = etree.Element(w("pPr"))
    conocidos = {w(n) for n in _ORDEN_PPR} | {w("pPrChange")}
    for nombre in _ORDEN_PPR:
        tag = w(nombre)
        if nombre == "numPr":
            continue
        if nombre == "rPr":                       # lo que no se conoce no se pierde: va delante de rPr
            for h in viejo:
                if h.tag not in conocidos:
                    nuevo.append(copy.deepcopy(h))
        if nombre in _DEL_VECINO and modelo is not None:
            fuente = del_modelo.get(tag)
        elif nombre == "ind" or (nombre == "pStyle" and listas.estilo_de_lista(_val(suyos.get(tag)))):
            fuente = None                         # la sangría de la lista y su estilo se van con ella
        else:
            fuente = suyos.get(tag)
        if fuente is not None:
            nuevo.append(copy.deepcopy(fuente))
    # Si el estilo que queda numera por su cuenta, se dice «sin numeración» en el propio párrafo.
    if listas.estilo_de_lista(_val(nuevo.find(w("pStyle")))):
        sin = etree.Element(w("numPr"))
        etree.SubElement(sin, w("ilvl")).set(w("val"), "0")
        etree.SubElement(sin, w("numId")).set(w("val"), "0")
        despues_de = [h for h in nuevo if h.tag in tuple(w(n) for n in _ORDEN_PPR[:_ORDEN_PPR.index("numPr")])]
        nuevo.insert(len(despues_de), sin)
    if marcado:
        cambio = _marca("pPrChange", autor, contador)
        antes = etree.SubElement(cambio, w("pPr"))
        for h in viejo:
            if h.tag not in (w("rPr"), w("sectPr"), w("pPrChange")):
                antes.append(copy.deepcopy(h))
        nuevo.append(cambio)
    p.replace(viejo, nuevo)
    return True


# ─────────────────────── anclaje ───────────────────────

def _normaliza(s):
    return re.sub(r"\s+", " ", s).strip()


def localizar(parrafos_xml, indice, huella, ventana=60):
    """El <w:p> que toca. Índice como pista, huella como prueba.

    Un manuscrito se mueve: si la pasada anterior insertó tres párrafos, todos los índices
    posteriores se han desplazado. Por eso la huella manda sobre el índice.
    """
    n = len(parrafos_xml)
    if not huella:
        if not 0 <= indice < n:
            raise ErrorDeAnclaje(f"índice {indice} fuera de rango (0-{n-1})")
        return parrafos_xml[indice], indice, 0
    h = _normaliza(huella)

    if 0 <= indice < n and h in _normaliza(_texto_vivo(parrafos_xml[indice])):
        return parrafos_xml[indice], indice, 0

    candidatos = []
    for d in range(1, ventana + 1):
        for i in (indice - d, indice + d):
            if 0 <= i < n and h in _normaliza(_texto_vivo(parrafos_xml[i])):
                candidatos.append((i, d))
        if candidatos:
            break
    if len(candidatos) == 1:
        i, d = candidatos[0]
        return parrafos_xml[i], i, i - indice
    if len(candidatos) > 1:
        raise ErrorDeAnclaje(
            f"huella ambigua cerca de {indice}: aparece en {[i for i, _ in candidatos]}")

    globales = [i for i in range(n) if h in _normaliza(_texto_vivo(parrafos_xml[i]))]
    if len(globales) == 1:
        return parrafos_xml[globales[0]], globales[0], globales[0] - indice
    if not globales:
        raise ErrorDeAnclaje(f"huella {huella!r} no aparece en el documento")
    raise ErrorDeAnclaje(f"huella {huella!r} aparece {len(globales)} veces: hazla más específica")


class Huellas:
    """Las huellas de TODOS los párrafos de un documento, calculadas de una vez (UAT del 28-sep-2026).

    `huella_de` normaliza el resto del documento para cada párrafo: en DMVM (unos 1.300 párrafos),
    1,6 millones de normalizaciones y 12 segundos cada vez que el Studio miraba los capítulos. Aquí
    se normaliza una vez y «¿está este comienzo en otro párrafo?» se cuenta en el texto entero: las
    veces que sale en total menos las que sale en el suyo. Los párrafos van unidos por saltos de
    línea y un comienzo normalizado nunca lleva uno, así que ninguna coincidencia cruza de un párrafo
    a otro. Devuelve EXACTAMENTE lo mismo que `huella_de` (lo comprueba `test_huellas.py`).
    """

    def __init__(self, parrafos_xml):
        self.norm = [_normaliza(_texto_vivo(p)) for p in parrafos_xml]
        self.todo = "\n".join(self.norm)

    def de(self, indice, minimo=30, maximo=200):
        texto = self.norm[indice]
        if not texto:
            return None
        largo = min(minimo, len(texto))
        while largo <= min(maximo, len(texto)):
            cand = texto[:largo]
            if self.todo.count(cand) - texto.count(cand) == 0:
                return cand
            largo += 10
        return None


def huella_de(parrafos_xml, indice, minimo=30, maximo=200):
    """El prefijo más corto de este párrafo que solo aparece en ÉL.

    Quien acuña el ancla tiene que ser el mismo código que la resuelve, y por eso esto vive aquí
    y no en el cliente: la huella se compara normalizada (`_normaliza`), y una reimplementación
    en otro lenguaje que no colapse los espacios igual produce anclas que `localizar` rechaza —o,
    peor, que casan donde no deben.

    Devuelve None cuando el párrafo se repite entero en el documento (encabezados, separadores).
    Decir «aquí no hay ancla honesta» es mejor que dar una que después falle por ambigua.
    """
    texto = _normaliza(_texto_vivo(parrafos_xml[indice]))
    if not texto:
        return None
    otros = [_normaliza(_texto_vivo(p)) for j, p in enumerate(parrafos_xml) if j != indice]
    largo = min(minimo, len(texto))
    while largo <= min(maximo, len(texto)):
        cand = texto[:largo]
        if not any(cand in o for o in otros):
            return cand
        largo += 10
    # Ni el párrafo entero (hasta el tope) distingue: es un duplicado.
    return None


# ─────────────────────── aplicación del lote ───────────────────────

def _siguiente_id(raiz):
    usados = [int(e.get(w("id")) or 0) for e in raiz.iter()
              if e.tag in (w("ins"), w("del"), w("pPrChange"), w("rPrChange")) and (e.get(w("id")) or "").isdigit()]
    n = max(usados) + 1 if usados else 1

    def contador():
        k = n
        while True:
            yield k
            k += 1
    return contador()


def aplicar(entrada, salida, lote, marcado=False, autor_defecto="HumanInk", dry_run=False,
            activar_track=False):
    raiz = D.leer_xml(entrada)
    cuerpo = raiz.find(w("body")) if raiz.find(w("body")) is not None else raiz
    parrafos_xml = list(cuerpo.iter(w("p")))
    contador = _siguiente_id(raiz)

    informe = {"aplicadas": 0, "fallidas": 0, "detalle": []}
    listas = None             # la numeración del documento: solo se lee si hace falta
    prosa = []                # [el párrafo de prosa «tipo»], calculado una vez y antes de quitar ninguna viñeta

    # De atrás hacia delante: así una inserción no desplaza los índices de las siguientes.
    # Y sobre un mismo párrafo, PRIMERO lo que se inserta detrás de él y después lo que lo retoca o
    # lo borra: el párrafo se busca por su huella en el texto vivo, y una vez retocado o marcado como
    # borrado ya no se le encuentra (3-oct-2026: «retoca este párrafo y añade otro detrás» fallaba).
    insertados = {}   # por párrafo ancla: cuántos nuevos lleva ya detrás
    for k, iv in sorted(enumerate(lote), key=lambda x: (-(x[1].get("parrafo") or 0),
                                                         0 if x[1].get("op") == "insertar_despues" else 1)):
        op = iv.get("op", "reemplazar")
        autor = iv.get("autor") or autor_defecto
        linea = {"n": k, "op": op, "autor": autor, "motivo": iv.get("motivo", "")}
        try:
            p, idx, desvio = localizar(parrafos_xml, iv.get("parrafo", 0), iv.get("huella", ""))
            linea["parrafo"] = idx
            if desvio:
                linea["aviso"] = f"ancla desplazada {desvio:+d} párrafos"

            if op == "reemplazar":
                con_raya = _empieza_con_raya(_texto_vivo(p))
                op_reemplazar(p, iv["buscar"], iv.get("reemplazar", ""), autor, marcado, contador)
                # La raya de diálogo que entra se lleva el guion de lista (ver «viñetas de guion»).
                if not con_raya and _empieza_con_raya(_texto_vivo(p)):
                    listas = listas or Listas(entrada)
                    if listas.guion(p):
                        if not prosa:
                            prosa.append(_prosa_del_documento(parrafos_xml, listas))
                        if op_quitar_vineta(p, prosa[0], listas, autor, marcado, contador):
                            linea["vineta_quitada"] = True
                            informe["vinetas_quitadas"] = informe.get("vinetas_quitadas", 0) + 1
            elif op == "insertar_despues":
                textos = iv["texto"] if isinstance(iv["texto"], list) else [iv["texto"]]
                # `autores`: un revisor por párrafo. Solo vale si hay uno para cada uno; si no, el de la intervención.
                suyos = iv.get("autores")
                quien = [a or autor for a in suyos] if isinstance(suyos, list) and len(suyos) == len(textos) else autor
                if iv.get("antes"):
                    op_insertar_despues(p, textos, quien, marcado, contador, antes=True)
                else:
                    op_insertar_despues(p, textos, quien, marcado, contador, desde=insertados.get(id(p), 0))
                    insertados[id(p)] = insertados.get(id(p), 0) + len(textos)
            elif op == "borrar_parrafo":
                op_borrar_parrafo(p, autor, marcado, contador)
            else:
                raise ErrorDeAnclaje(f"operación desconocida: {op}")
            linea["ok"] = True
            informe["aplicadas"] += 1
        except (ErrorDeAnclaje, KeyError) as e:
            linea["ok"] = False
            linea["error"] = str(e)
            informe["fallidas"] += 1
        informe["detalle"].append(linea)

    informe["detalle"].sort(key=lambda x: x["n"])

    if dry_run:
        return informe

    if activar_track:
        _activar_track_changes(entrada, raiz, salida)
    else:
        _escribir(entrada, raiz, salida)
    return informe


def _escribir(entrada, raiz, salida, extra=None):
    """Copia el paquete entero y sustituye sólo document.xml. Lo demás, byte a byte."""
    extra = extra or {}
    nuevo = etree.tostring(raiz, xml_declaration=True, encoding="UTF-8", standalone=True)
    if entrada != salida:
        shutil.copyfile(entrada, salida)
    with zipfile.ZipFile(entrada) as z_in:
        items = [(i, z_in.read(i.filename)) for i in z_in.infolist()]
    ya = {i.filename for i, _ in items}
    with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as z_out:
        for info, datos in items:
            if info.filename == "word/document.xml":
                datos = nuevo
            elif info.filename in extra:
                datos = extra[info.filename]
            z_out.writestr(info, datos)
        # Partes NUEVAS (word/comments.xml la primera vez): antes se perdían en silencio, porque
        # esto solo sabía sustituir lo que ya estaba en el paquete.
        for nombre, datos in extra.items():
            if nombre not in ya:
                z_out.writestr(nombre, datos)


# Lo que va antes de w:trackRevisions en settings.xml (el esquema fija el orden; Word avisa si no).
_ANTES_DE_TRACK = ("writeProtection", "view", "zoom", "removePersonalInformation", "removeDateAndTime",
                   "doNotDisplayPageBoundaries", "displayBackgroundShape", "printPostScriptOverText",
                   "printFractionalCharacterWidth", "printFormsData", "embedTrueTypeFonts", "embedSystemFonts",
                   "saveSubsetFonts", "saveFormsData", "mirrorMargins", "alignBordersAndEdges",
                   "bordersDoNotSurroundHeader", "bordersDoNotSurroundFooter", "gutterAtTop", "hideSpellingErrors",
                   "hideGrammaticalErrors", "activeWritingStyle", "proofState", "formsDesign", "attachedTemplate",
                   "linkStyles", "stylePaneFormatFilter", "stylePaneSortMethod", "documentType", "mailMerge",
                   "revisionView")


def _activar_track_changes(entrada, raiz, salida):
    """Deja el documento en modo revisión, para que el autor siga marcando al editar."""
    extra = {}
    try:
        with zipfile.ZipFile(entrada) as z:
            if "word/settings.xml" in z.namelist():
                s = etree.fromstring(z.read("word/settings.xml"))
                if s.find(w("trackRevisions")) is None:
                    previos = [i for i, e in enumerate(s) if isinstance(e.tag, str)
                               and etree.QName(e).localname in _ANTES_DE_TRACK]
                    s.insert(previos[-1] + 1 if previos else 0, etree.Element(w("trackRevisions")))
                extra["word/settings.xml"] = etree.tostring(
                    s, xml_declaration=True, encoding="UTF-8", standalone=True)
    except Exception:
        pass  # sin settings.xml el documento funciona igual; no vale la pena fallar por esto
    _escribir(entrada, raiz, salida, extra)


# ─────────────────────── CLI ───────────────────────

def parrafos_de(entrada):
    """Los <w:p> del cuerpo, que es sobre lo que se ancla todo."""
    raiz = D.leer_xml(entrada)
    cuerpo = raiz.find(w("body")) if raiz.find(w("body")) is not None else raiz
    return list(cuerpo.iter(w("p")))


def _estilo_de(p):
    """El nombre del estilo del párrafo, tal cual lo guarda Word, o None si no tiene ninguno."""
    pPr = p.find(f"{{{D.W}}}pPr")
    if pPr is None:
        return None
    st = pPr.find(f"{{{D.W}}}pStyle")
    return st.get(f"{{{D.W}}}val") if st is not None else None


def _nivel_de(p):
    """El nivel de esquema: 0 para «Título 1». De `outlineLvl` si está; si no, del estilo."""
    pPr = p.find(f"{{{D.W}}}pPr")
    if pPr is not None:
        lvl = pPr.find(f"{{{D.W}}}outlineLvl")
        if lvl is not None:
            try:
                return int(lvl.get(f"{{{D.W}}}val"))
            except (TypeError, ValueError):
                pass
    st = (_estilo_de(p) or "").replace(" ", "").lower()
    m = re.match(r"^(?:heading|t[íi]?tulo|encabezado)(\d)$", st)
    return int(m.group(1)) - 1 if m else None


def _encendido(rpr, etiqueta):
    """¿Lleva el tramo esa propiedad (negrita, cursiva) puesta de verdad? `<w:i w:val="0"/>` es apagarla."""
    e = rpr.find(w(etiqueta)) if rpr is not None else None
    return e is not None and (e.get(w("val")) or "true").lower() not in ("0", "false", "off")


def tramos_vivos(p):
    """El texto visible del párrafo en tramos `[texto, marcas]`, con «i» de cursiva y «b» de negrita.

    Para quien tiene que volver a escribir ese texto en otro documento sin perder las cursivas (cerrar
    una escena y montar la novela, 10-oct-2026). Los tramos seguidos con las mismas marcas se juntan.
    """
    fuera = []
    for r, texto, _ini, _fin in _runs_vivos(p):
        rpr = r.find(w("rPr"))
        marcas = ("b" if _encendido(rpr, "b") else "") + ("i" if _encendido(rpr, "i") else "")
        if fuera and fuera[-1][1] == marcas:
            fuera[-1][0] += texto
        else:
            fuera.append([texto, marcas])
    return fuera


def listar(entrada, desde, hasta, ancho=90, como_json=False, con_tramos=False):
    ps = parrafos_de(entrada)
    hasta = min(hasta if hasta is not None else len(ps), len(ps))
    desde = max(desde, 0)

    if not como_json:
        for i in range(desde, hasta):
            t = _normaliza(_texto_vivo(ps[i]))
            if t:
                print(f"{i:>5}  {t[:ancho]}")
        return

    # El JSON NO trunca. El texto de la vista de arriba se corta a 90 caracteres porque lo lee
    # una persona; este lo lee el motor para calcular `buscar`, que se compara EN CRUDO contra
    # el texto vivo. Un texto recortado produciría un `buscar` que no existe en el párrafo.
    salida = []
    huellas = Huellas(ps)
    for i in range(desde, hasta):
        vivo = _texto_vivo(ps[i])
        if not vivo.strip():
            continue
        salida.append({
            "i": i,
            "texto": vivo,
            "palabras": len(vivo.split()),
            "huella": huellas.de(i),
            # El ESTILO del párrafo (M-03, 18-sep-2026). Los cortes de capítulo se sacaban de
            # patrones de texto —«15», «1»— y en un ensayo con listas eso inventa capítulos. Word
            # ya sabe cuál es un título: su estilo («Heading1», «Ttulo1»…) y su nivel de esquema.
            "estilo": _estilo_de(ps[i]),
            "nivel": _nivel_de(ps[i]),
            # Solo si se piden: en un libro de cien mil palabras duplican el tamaño de la lista.
            **({"tramos": tramos_vivos(ps[i])} if con_tramos else {}),
        })
    print(json.dumps({
        "fichero": entrada,
        "sha256": D.sha256_de(entrada),
        "total": len(ps),
        "parrafos": salida,
    }, ensure_ascii=False))


def main():
    from _utf8 import salida_en_utf8
    salida_en_utf8()
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("entrada")
    ap.add_argument("salida", nargs="?")
    ap.add_argument("--lote", help="JSON con la lista de intervenciones")
    ap.add_argument("--marcado", action="store_true", help="genera w:ins/w:del en vez de editar en firme")
    ap.add_argument("--autor", default="HumanInk", help="autor de revisión por defecto")
    ap.add_argument("--activar-track", action="store_true", help="deja Word en modo revisión")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--listar", action="store_true", help="imprime índice y texto de cada párrafo")
    ap.add_argument("--desde", type=int, default=0)
    ap.add_argument("--hasta", type=int)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--tramos", action="store_true", help="con --listar --json: el texto de cada párrafo en tramos con su cursiva y su negrita")
    a = ap.parse_args()

    if a.listar:
        listar(a.entrada, a.desde, a.hasta, como_json=a.json, con_tramos=a.tramos)
        return 0

    if not a.lote:
        ap.error("hace falta --lote (o --listar)")
    with open(a.lote, encoding="utf-8") as f:
        lote = json.load(f)
    if not a.salida and not a.dry_run:
        ap.error("hace falta la salida (o --dry-run)")

    inf = aplicar(a.entrada, a.salida, lote, a.marcado, a.autor, a.dry_run, a.activar_track)

    if a.json:
        print(json.dumps(inf, ensure_ascii=False, indent=2))
    else:
        print(f"\n  {inf['aplicadas']} aplicadas · {inf['fallidas']} fallidas"
              f"{'  (dry-run: no se ha escrito nada)' if a.dry_run else ''}")
        for d in inf["detalle"]:
            if d["ok"]:
                aviso = f"  ⚠ {d['aviso']}" if d.get("aviso") else ""
                print(f"   ✓ [{d['n']}] {d['op']:18} párrafo {d.get('parrafo')}"
                      f"  {d['autor']}{aviso}")
            else:
                print(f"   ✗ [{d['n']}] {d['op']:18} {d['error']}")
        if not a.dry_run and inf["aplicadas"]:
            print(f"\n  → {a.salida}")
            print("  Verifica antes de seguir:")
            # Con la ruta entera del programa y comillas: así funciona copiada tal cual desde cualquier
            # carpeta y con nombres con espacios (3-dic-2026, con OK de Rais).
            verificar = os.path.join(os.path.dirname(os.path.abspath(__file__)), "verify_docx.py")
            print(f"     python3 {shlex.quote(verificar)} {shlex.quote(os.path.abspath(a.salida))}"
                  f" --base {shlex.quote(os.path.abspath(a.entrada))}")
        print()
    return 1 if inf["fallidas"] else 0


if __name__ == "__main__":
    sys.exit(main())
