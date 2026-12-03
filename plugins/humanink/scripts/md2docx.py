#!/usr/bin/env python3
"""
AWOS md2docx v2 — Conversor Markdown → Word con formato predefinido + track changes + versionado

UN SOLO CONVERSOR (14-sep-2026). La conversión SIN marcas de revisión ya no la hace este fichero:
delega en `ooxml/crear.py` (el motor stdlib-only, sin `pip install`, que ya lleva el instalador de
Word/Studio) para que los 34 skills dejen de tener tablas, citas, `####` y bloques de código
distintos de lo que el propio producto sabe escribir — antes había DOS conversores divergentes.
Si el motor compartido no está donde se le busca, cae al camino de siempre (python-docx, este
fichero) sin que el autor note la diferencia salvo que la tabla no salga en celdas.

Lo que además hace este fichero:

  --base libro.docx --mode rewrite|section|insert
      Los cambios marcados DENTRO del Word del autor (<w:ins>/<w:del>, con `ooxml/intervene.py`): se
      copia su documento tal cual y solo se tocan los párrafos pedidos. Sirve cuando ese Word ES el
      capítulo. Lo que entra es texto llano, con el estilo y la letra del párrafo de al lado. Si no se
      sabe qué tocar (marca que no está o está dos veces, sección sin final) o no se puede conservar
      (cambios sin aceptar, tablas, campos, notas, saltos de sección), no se crea nada.
  --base libro.docx --aparte
      El libro entero está en un solo Word: lo nuevo sale en un documento propio y el libro no se toca.
  --tracked / --version
      Documento nuevo marcado como inserción, y numeración automática.

python-docx (y con él lxml) solo se instala cuando de verdad hace falta.

Formato predefinido (cuando no está el motor compartido, y con --tracked):
  Times New Roman 12, 1.5 espaciado, justificado, sangría primera línea
  Título 1: 14pt Bold, salto de página   |   Título 2: 13pt Bold
  Separadores: *** centrado
  Páginas: A4, márgenes 1 pulgada

Versionado:
  get_next_version(base_path) → detecta vN y devuelve N+1
"""

import sys
import re
import copy
import json
import os
import subprocess
import tempfile
import unicodedata
from pathlib import Path
from datetime import datetime

TRACK_AUTHOR = "AWOS Escritor Fantasma"


def install_deps():
    try:
        import docx  # noqa
    except ImportError:
        subprocess.run(
            [sys.executable, '-m', 'pip', 'install', 'python-docx', '-q'],
            capture_output=True
        )


# CARGA PEREZOSA. Antes `install_deps()` corría al importar el fichero, así que CUALQUIER llamada
# —incluida la conversión simple, que hoy resuelve el motor compartido— disparaba un `pip install`
# con red, y si no había red, fallaba en silencio (`capture_output=True` se traga el error). Ahora
# solo se paga cuando de verdad se necesita python-docx (o el lxml que trae).
_docx_cargado = False


def _asegurar_docx():
    global _docx_cargado, Document, Pt, Mm, Inches, WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, qn, OxmlElement
    if _docx_cargado:
        return
    install_deps()
    from docx import Document as _Document
    from docx.shared import Pt as _Pt, Mm as _Mm, Inches as _Inches
    from docx.enum.text import WD_ALIGN_PARAGRAPH as _WAP, WD_LINE_SPACING as _WLS
    from docx.oxml.ns import qn as _qn
    from docx.oxml import OxmlElement as _OxmlElement
    Document, Pt, Mm, Inches = _Document, _Pt, _Mm, _Inches
    WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, qn, OxmlElement = _WAP, _WLS, _qn, _OxmlElement
    _docx_cargado = True


# ──────────────────────────────────────────────
# EL MOTOR COMPARTIDO (ooxml/crear.py) — el camino nuevo, sin marcas de revisión
# ──────────────────────────────────────────────

def _motor_ooxml_crear():
    """Busca `crear.py` del motor compartido: primero junto a este fichero —cuando corre desde el
    repo del plugin, en desarrollo o en `sim.sh`, donde `ooxml/` es su hermana—; si no, en el
    mirror que `hooks/mirror-scripts.sh` deja en `~/.humanink/scripts/ooxml` al empezar la sesión
    de Cowork, que es donde vive cuando este fichero corre copiado y solo en `~/.awos/`. Sin
    ninguno de los dos, `None`: quien llama cae al camino de siempre."""
    candidatos = [
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "ooxml", "crear.py"),
        os.path.expanduser("~/.humanink/scripts/ooxml/crear.py"),
    ]
    for ruta in candidatos:
        if os.path.exists(ruta):
            try:
                import importlib.util
                spec = importlib.util.spec_from_file_location("hi_ooxml_crear", ruta)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod
            except Exception:
                continue  # un motor a medias no puede tumbar la conversión: se cae al de siempre
    return None


# TEXTO DEL LIBRO, no un informe (1-dic-2026). El motor compartido lee Markdown de informes: «***» y
# «---» son una raya que no pinta nada, «* * *» una viñeta y «- Hola» otra. En una novela son una
# separación de escena y una línea de diálogo: dos escenas salían fundidas en una.
_REGLA_MD = re.compile(r"([-*_])(?:\s*\1){2}[\s\-*_]*")


def _es_separacion(linea):
    """«#» solo no cuenta: aquí se deja escrito tal cual."""
    s = linea.strip()
    return s != "#" and bool(_SEPARADOR_DE_ESCENA.fullmatch(s) or _REGLA_MD.fullmatch(s))


def _como_libro(mod):
    """Hace que ESTA carga del motor respete las separaciones de escena y los guiones del principio."""
    original = mod.markdown_a_parrafos

    def parrafos(md, graficos=None):
        salida, tramo, en_codigo = [], [], False

        def soltar():
            if any(x.strip() for x in tramo):
                salida.extend(original("\n".join(tramo), graficos))
            del tramo[:]

        for linea in md.replace("\r\n", "\n").split("\n"):
            if linea.lstrip().startswith("```"):
                en_codigo = not en_codigo
            elif not en_codigo and _es_separacion(linea):
                soltar()
                salida.append(mod._parrafo_de_bloque({"t": "centro", "texto": "***"}, None))
                continue
            elif not en_codigo and re.match(r"\s*-\s", linea):
                soltar()
                salida.append(mod._parrafo(linea.strip()))
                continue
            tramo.append(linea)
        soltar()
        return salida or [mod._parrafo("")]

    mod.markdown_a_parrafos = parrafos


def crear_con_motor_compartido(md_content, output_path, doc_title='', libro=False):
    """Intenta el motor compartido. Devuelve la ruta si escribió el documento, o `None` si el
    motor no está o falló — NUNCA lanza: quien llama decide qué hacer con un `None`.
    `libro`: es texto del libro (ver `_como_libro`)."""
    mod = _motor_ooxml_crear()
    if mod is None:
        return None
    try:
        if libro:
            _como_libro(mod)
        md = md_content
        if doc_title and not md.lstrip().startswith('# '):
            md = f'# {doc_title}\n\n{md}'
        mod.crear(md, output_path)
        return output_path
    except Exception:
        return None


_FENCE_JSON = re.compile(r"(?ims)^[ \t]*```[ \t]*json[ \t]*\n(.*?)\n[ \t]*```[ \t]*$")


def _numero(v):
    try:
        return float(str(v).strip().replace(",", "."))
    except (TypeError, ValueError):
        return None


def _datos_nota(cuerpo):
    """El objeto del bloque, aunque el modelo lo haya escrito mal: «6,5» con coma, o comillas rectas
    dentro del resumen («el libro "funciona"»). Primero JSON; luego JSON con la coma arreglada; luego,
    a mano, la nota y el resumen. → dict con «nota» (número) o None."""
    for texto in (cuerpo, re.sub(r'("nota"\s*:\s*)(\d+),(\d+)', r"\1\2.\3", cuerpo)):
        try:
            d = json.loads(texto)
        except ValueError:
            continue
        if isinstance(d, dict) and "nota" in d:
            n = _numero(d["nota"])
            return {**d, "nota": n} if n is not None else None
    m = re.search(r'"nota"\s*:\s*"?(\d+(?:[.,]\d+)?)', cuerpo)
    if not m:
        return None
    d = {"nota": _numero(m.group(1))}
    r = re.search(r'"resumen"\s*:\s*"(.*)"\s*,?\s*(?:"\w+"\s*:.*)?}\s*$', cuerpo, re.S)
    if r:
        d["resumen"] = r.group(1).strip()
    return d


def leer_cierre_nota(md):
    """El bloque de datos con que acaba un informe: ```json {"nota": 6.5, "resumen": "…"}```.
    → (datos o None, md sin el bloque).

    Lo lee el informe integrado, que pone en una tabla la nota de cada informe; en el Word del autor
    saldría como un párrafo de código (28-nov-2026). Es el ÚLTIMO bloque de código del documento y
    lleva «nota»; cualquier otro JSON que el informe muestre se queda donde está.

    Más tolerante desde el equipo rojo del 28-nov-2026: el modelo escribe ```JSON o ``` json, pone
    «6,5» con coma, mete comillas rectas en el resumen o añade una línea después («Fin del informe»).
    Antes, cualquiera de esas cosas dejaba el bloque en el Word y la nota sin leer. Con texto detrás
    tiene que llevar también «resumen» y lo de detrás ser corto: así un ejemplo en medio del informe
    no se toma por el cierre. Si el bloque es el cierre pero la nota no se entiende, se quita igual y
    los datos son None.
    """
    candidatos = [m for m in _FENCE_JSON.finditer(md) if '"nota"' in m.group(1)]
    if not candidatos:
        return None, md
    m = candidatos[-1]
    detras = md[m.end():]
    if "```" in detras:
        return None, md
    detras = detras.strip()
    if detras and (len(detras) > 300 or re.search(r"(?m)^\s*#", detras) or '"resumen"' not in m.group(1)):
        return None, md
    datos = _datos_nota(m.group(1))
    limpio = md[:m.start()].rstrip() + "\n"
    if detras:
        limpio += "\n" + detras + "\n"
    return datos, limpio


def quitar_cierre_nota(md):
    """El informe sin su bloque de nota final (ver `leer_cierre_nota`)."""
    return leer_cierre_nota(md)[1]


# ──────────────────────────────────────────────
# VERSIONADO
# ──────────────────────────────────────────────

def get_next_version(output_path: str) -> tuple[str, int]:
    """
    A partir de 'capitulos/cap-01.docx' o 'capitulos/cap-01-v3.docx'
    detecta la última versión existente y devuelve (ruta_nueva, numero_version).
    Ejemplo: cap-01-v3.docx existe → devuelve ('cap-01-v4.docx', 4)
    """
    p = Path(output_path)
    stem = p.stem
    parent = p.parent
    ext = p.suffix  # '.docx'

    # Quitar sufijo -vN si ya existe
    base_stem = re.sub(r'-v\d+$', '', stem)

    # Buscar versiones existentes
    existing = sorted(
        parent.glob(f'{base_stem}-v*.docx'),
        key=lambda f: int(re.search(r'-v(\d+)', f.stem).group(1)) if re.search(r'-v(\d+)', f.stem) else 0
    )
    if not existing:
        # Primera versión
        new_path = str(parent / f'{base_stem}-v1{ext}')
        return new_path, 1

    last_v = int(re.search(r'-v(\d+)', existing[-1].stem).group(1))
    new_v = last_v + 1
    new_path = str(parent / f'{base_stem}-v{new_v}{ext}')
    return new_path, new_v


# ──────────────────────────────────────────────
# ESTILOS
# ──────────────────────────────────────────────

def setup_styles(doc):
    """Configura los estilos Word con el formato predefinido."""

    n = doc.styles['Normal']
    n.font.name = 'Times New Roman'
    n.font.size = Pt(12)
    pf = n.paragraph_format
    pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    pf.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    pf.first_line_indent = Pt(18)
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)

    h1 = doc.styles['Heading 1']
    h1.font.name = 'Times New Roman'
    h1.font.size = Pt(14)
    h1.font.bold = True
    h1.font.color.rgb = None
    h1.paragraph_format.page_break_before = True
    h1.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    h1.paragraph_format.first_line_indent = Pt(0)
    h1.paragraph_format.space_before = Pt(0)
    h1.paragraph_format.space_after = Pt(8)
    h1.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE

    h2 = doc.styles['Heading 2']
    h2.font.name = 'Times New Roman'
    h2.font.size = Pt(13)
    h2.font.bold = True
    h2.font.color.rgb = None
    h2.paragraph_format.page_break_before = False
    h2.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    h2.paragraph_format.first_line_indent = Pt(0)
    h2.paragraph_format.space_before = Pt(10)
    h2.paragraph_format.space_after = Pt(4)
    h2.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE

    h3 = doc.styles['Heading 3']
    h3.font.name = 'Times New Roman'
    h3.font.size = Pt(12)
    h3.font.bold = True
    h3.font.color.rgb = None
    h3.paragraph_format.page_break_before = False
    h3.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
    h3.paragraph_format.first_line_indent = Pt(0)
    h3.paragraph_format.space_before = Pt(8)
    h3.paragraph_format.space_after = Pt(2)
    h3.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE


# ──────────────────────────────────────────────
# INLINE FORMATTING
# ──────────────────────────────────────────────

def add_inline(paragraph, text):
    """Añade texto con soporte de **negrita** e *cursiva* inline."""
    pattern = re.compile(r'(\*\*[^*\n]+\*\*|\*[^*\n]+\*|`[^`\n]+`)')
    parts = pattern.split(text)
    for part in parts:
        if part.startswith('**') and part.endswith('**') and len(part) > 4:
            run = paragraph.add_run(part[2:-2])
            run.bold = True
        elif part.startswith('*') and part.endswith('*') and len(part) > 2:
            run = paragraph.add_run(part[1:-1])
            run.italic = True
        elif part.startswith('`') and part.endswith('`') and len(part) > 2:
            run = paragraph.add_run(part[1:-1])
            run.font.name = 'Courier New'
            run.font.size = Pt(11)
        elif part:
            paragraph.add_run(part)


def is_bold_only_line(line):
    stripped = line.strip()
    return (stripped.startswith('**') and stripped.endswith('**')
            and stripped.count('**') == 2 and len(stripped) > 4)


# ──────────────────────────────────────────────
# TRACK CHANGES — XML helpers
# ──────────────────────────────────────────────

_rev_counter = [0]


def _next_rev_id():
    _rev_counter[0] += 1
    return _rev_counter[0]


def _tc_date():
    return datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')


def _make_ins_para(doc, text, author=TRACK_AUTHOR, is_bold=False, is_center=False):
    """
    Añade un párrafo al documento con su contenido envuelto en <w:ins>.
    Devuelve el elemento <w:p> resultante.
    """
    p_elem = OxmlElement('w:p')

    # Propiedades de párrafo
    pPr = OxmlElement('w:pPr')
    pStyle = OxmlElement('w:pStyle')
    pStyle.set(qn('w:val'), 'Normal')
    pPr.append(pStyle)

    if is_center:
        jc = OxmlElement('w:jc')
        jc.set(qn('w:val'), 'center')
        pPr.append(jc)
        ind = OxmlElement('w:ind')
        ind.set(qn('w:firstLine'), '0')
        pPr.append(ind)

    # rPr change mark
    pPrChange = OxmlElement('w:rPr')
    rPrChange_ins = OxmlElement('w:ins')
    rPrChange_ins.set(qn('w:id'), str(_next_rev_id()))
    rPrChange_ins.set(qn('w:author'), author)
    rPrChange_ins.set(qn('w:date'), _tc_date())
    pPrChange.append(rPrChange_ins)
    pPr.append(pPrChange)
    p_elem.append(pPr)

    # Insertion mark wrapping the run
    ins = OxmlElement('w:ins')
    ins.set(qn('w:id'), str(_next_rev_id()))
    ins.set(qn('w:author'), author)
    ins.set(qn('w:date'), _tc_date())

    r = OxmlElement('w:r')
    rPr = OxmlElement('w:rPr')
    if is_bold:
        b = OxmlElement('w:b')
        rPr.append(b)
    # Font
    rFonts = OxmlElement('w:rFonts')
    rFonts.set(qn('w:ascii'), 'Times New Roman')
    rFonts.set(qn('w:hAnsi'), 'Times New Roman')
    rPr.append(rFonts)
    sz = OxmlElement('w:sz')
    sz.set(qn('w:val'), '24')  # 12pt = 24 half-points
    rPr.append(sz)
    r.append(rPr)

    t = OxmlElement('w:t')
    t.text = text
    t.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
    r.append(t)
    ins.append(r)
    p_elem.append(ins)

    doc.element.body.append(p_elem)
    return p_elem


# ──────────────────────────────────────────────
# CONVERSOR PRINCIPAL: MD → DOCX
# ──────────────────────────────────────────────

def md_to_docx(md_content, output_path, doc_title='', tracked=False, author=TRACK_AUTHOR, libro=False):
    """
    Convierte markdown a .docx con formato predefinido.
    tracked=True → todo el contenido se marca como <w:ins> (inserción nueva).
    """
    _asegurar_docx()
    doc = Document()

    section = doc.sections[0]
    # A4 con unidades explícitas de python-docx: un entero crudo se interpreta como
    # EMU (914400/pulgada), no twips — 11906 EMU = 0.013" (bug real reportado por un usuario:
    # "un carácter por página").
    section.page_width = Mm(210)
    section.page_height = Mm(297)
    section.left_margin = Inches(1)
    section.right_margin = Inches(1)
    section.top_margin = Inches(1)
    section.bottom_margin = Inches(1)

    setup_styles(doc)

    if doc_title:
        p = doc.add_heading(doc_title, level=1)
        p.paragraph_format.page_break_before = False

    in_code_block = False
    lines = md_content.split('\n')

    for line in lines:
        stripped = line.strip()

        if stripped.startswith('```'):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue
        if not stripped:
            continue

        if tracked:
            # En modo tracked, añadir todo como inserción
            is_sep = stripped in ('---', '***', '* * *')
            is_h = stripped.startswith('#')
            if is_h:
                level = len(stripped) - len(stripped.lstrip('#'))
                text = stripped.lstrip('#').strip()
                _make_ins_para(doc, text, author=author, is_bold=True)
            elif is_sep:
                _make_ins_para(doc, '***', author=author, is_center=True)
            elif is_bold_only_line(stripped):
                _make_ins_para(doc, stripped[2:-2], author=author, is_bold=True)
            else:
                # Strip simple markdown
                clean = re.sub(r'\*\*([^*]+)\*\*', r'\1', stripped)
                clean = re.sub(r'\*([^*]+)\*', r'\1', clean)
                _make_ins_para(doc, clean, author=author)
        else:
            # Modo normal — full formatting
            if libro and _es_separacion(stripped):
                p = doc.add_paragraph()
                p.add_run('***')
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.first_line_indent = Pt(0)
                continue
            if libro and re.match(r'-\s', stripped):
                add_inline(doc.add_paragraph(style='Normal'), stripped)
                continue
            if stripped.startswith('### '):
                doc.add_heading(stripped[4:].strip(), level=1)
            elif stripped.startswith('## '):
                doc.add_heading(stripped[3:].strip(), level=2)
            elif stripped.startswith('# '):
                p = doc.add_heading(stripped[2:].strip(), level=1)
                p.paragraph_format.page_break_before = False
            elif stripped.startswith('#### '):
                doc.add_heading(stripped[5:].strip(), level=3)
            elif stripped in ('---', '***', '* * *', '— — —'):
                p = doc.add_paragraph()
                p.add_run('***')
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                p.paragraph_format.first_line_indent = Pt(0)
                p.paragraph_format.space_before = Pt(6)
                p.paragraph_format.space_after = Pt(6)
            elif stripped.startswith('> ') or stripped == '>':
                text = stripped[2:].strip() if stripped.startswith('> ') else ''
                p = doc.add_paragraph(style='Normal')
                p.paragraph_format.left_indent = Pt(36)
                p.paragraph_format.first_line_indent = Pt(0)
                p.add_run(text).italic = True
            elif is_bold_only_line(stripped):
                doc.add_heading(stripped[2:-2], level=3)
            elif re.match(r'^[-*•]\s+', stripped):
                text = re.sub(r'^[-*•]\s+', '', stripped)
                p = doc.add_paragraph(style='Normal')
                p.paragraph_format.first_line_indent = Pt(0)
                p.paragraph_format.left_indent = Pt(36)
                p.add_run('• ')
                add_inline(p, text)
            elif re.match(r'^\d+[.)]\s+', stripped):
                p = doc.add_paragraph(style='Normal')
                p.paragraph_format.first_line_indent = Pt(0)
                p.paragraph_format.left_indent = Pt(36)
                add_inline(p, stripped)
            else:
                p = doc.add_paragraph(style='Normal')
                add_inline(p, stripped)

    doc.save(output_path)
    return output_path


# ──────────────────────────────────────────────
# CAMBIOS MARCADOS DENTRO DEL WORD DEL AUTOR (reescritura, sección, inserción)
# ──────────────────────────────────────────────
#
# Hasta el 30-nov-2026 esto reconstruía el documento a partir de `paragraph.text`: perdía formato,
# tablas e imágenes, una reescritura tachaba el libro entero, una sección tachaba hasta el final y
# una marca que no existía acababa en «✓». Ahora se escribe DENTRO del Word del autor (el resto del
# paquete se copia tal cual) y, si no se sabe qué tocar o no se puede conservar, no se crea nada.
# Quién decide entre esto y un documento aparte es el skill: marcar solo vale cuando el Word ES el
# capítulo; con el libro entero en un solo Word se usa `--aparte`.


class NoSePuede(Exception):
    """No se puede hacer sin arriesgar el texto del autor: se dice por qué y no se crea nada."""


_FILA_DE_TABLA = re.compile(r"^\s*\|.+\|\s*$")
_SEPARADOR_DE_ESCENA = re.compile(r"(?:\*\s*){3,}|(?:[•·]\s*){3,}|-{3,}|—{3,}|_{3,}|~{3,}|⁂|◆+|#")
# Las marcas de Markdown de una línea del borrador. Las cursivas y negritas se quedan en el Word del
# autor (2-dic-2026): una cursiva de la novela es suya, no adorno. Lo tachado y el código, solo el texto.
_MARCA_MD = re.compile(r"\*\*\*(?P<bi>.+?)\*\*\*"
                       r"|\*\*(?P<b>.+?)\*\*"
                       r"|(?<!\*)\*(?!\s)(?P<i>.+?)(?<!\s)\*(?!\*)"
                       r"|(?<!\w)_(?!\s)(?P<u>.+?)(?<!\s)_(?!\w)"
                       r"|~~(?P<s>.+?)~~"
                       r"|`(?P<c>[^`]+)`")
_FORMA_MD = {"bi": {"i", "b"}, "b": {"b"}, "i": {"i"}, "u": {"i"}, "s": set(), "c": set()}


def _tramos_md(s, forma=frozenset()):
    """[(texto, {"i", "b"})] de una línea con marcas de Markdown, en orden: juntos dan el texto llano."""
    tramos, pos = [], 0
    for m in _MARCA_MD.finditer(s):
        if m.start() > pos:
            tramos.append((s[pos:m.start()], forma))
        g = m.lastgroup
        dentro = forma | _FORMA_MD[g]
        tramos.extend([(m.group(g), dentro)] if g == "c" else _tramos_md(m.group(g), dentro))
        pos = m.end()
    if pos < len(s):
        tramos.append((s[pos:], forma))
    return tramos


def _clave(texto):
    """Cómo se comparan los párrafos: sin mayúsculas ni espacios de más."""
    return " ".join(unicodedata.normalize("NFC", texto).split()).casefold()


def _parrafos_del_borrador(md):
    """[(texto, es_título, tramos)]: el texto llano, sin marcas de Markdown, y sus `_tramos_md`, para
    que las cursivas y negritas del borrador entren como cursivas y negritas del Word (2-dic-2026).
    El resto del formato lo pone el documento del autor."""
    salida = []
    for linea in md.split('\n'):
        s = linea.strip()
        if not s or s.startswith('```'):
            continue
        if _SEPARADOR_DE_ESCENA.fullmatch(s) and s != '#':
            salida.append(('***', False, None))
            continue
        if _FILA_DE_TABLA.match(s):
            raise NoSePuede("El borrador trae una tabla (líneas con «|») y no sé meter tablas marcadas "
                            "en tu Word. Quítala del borrador y pégala a mano.")
        titulo = bool(re.match(r"#{1,6}\s+", s))
        if titulo:
            s = s.lstrip('#').strip()
        elif s == '>' or s.startswith('> '):
            s = s[1:].strip()
        tramos = _tramos_md(s)
        s = "".join(t for t, _ in tramos)
        if s:
            salida.append((s, titulo, tramos))
    if not salida:
        raise NoSePuede("El borrador está vacío.")
    return salida


def _unico(textos, pedido, donde=""):
    """El índice del ÚNICO párrafo que empieza por `pedido`. Ninguno o varios: no se adivina."""
    clave = _clave(pedido.strip().lstrip('#'))
    if not clave:
        raise NoSePuede("Me falta saber qué párrafo es: dame sus primeras palabras, tal como están en el Word.")
    hallados = [i for i, t in enumerate(textos) if _clave(t).startswith(clave)]
    if not hallados:
        raise NoSePuede(f"No encuentro ningún párrafo{donde} que empiece por «{pedido}». Cópialo tal cual del Word.")
    if len(hallados) > 1:
        raise NoSePuede(f"Hay {len(hallados)} párrafos{donde} que empiezan por «{pedido}»: dame más palabras del que es.")
    return hallados[0]


def _motor_ooxml_intervenir():
    """`ooxml/intervene.py`, buscado en los mismos sitios que `crear.py`."""
    candidatos = [
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "ooxml", "intervene.py"),
        os.path.expanduser("~/.humanink/scripts/ooxml/intervene.py"),
    ]
    for ruta in candidatos:
        if os.path.exists(ruta):
            try:
                import lxml  # noqa: F401
            except ImportError:
                install_deps()  # python-docx trae lxml
            # Sus compañeros (docxtc, _utf8) se importan por nombre: la carpeta va delante, y puesta
            # aquí porque con rutas de Windows el motor no la encuentra solo.
            sys.path.insert(0, os.path.dirname(ruta))
            import importlib.util
            spec = importlib.util.spec_from_file_location("hi_ooxml_intervene", ruta)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise NoSePuede("No encuentro el motor que marca los cambios en Word (ooxml/intervene.py).")


def _dentro_de(nodo, *etiquetas):
    return any(a.tag in etiquetas for a in nodo.iterancestors())


def _rango_de_seccion(motor, parrafos, textos, marca, hasta):
    """(primero, siguiente al último) de la sección que empieza en `marca`.

    `hasta`: «FIN», o el principio del primer párrafo que NO se cambia. Sin él solo vale si el propio
    libro dice dónde acaba: el siguiente título (de su nivel o superior) o un separador de escena."""
    if not (marca or "").strip():
        raise NoSePuede("Me falta saber qué sección es: dame las primeras palabras de su primer párrafo.")
    ini = _unico(textos, marca)
    hasta = (hasta or "").strip()
    if hasta.upper() == "FIN":
        return ini, len(parrafos)
    if hasta:
        return ini, ini + 1 + _unico(textos[ini + 1:], hasta, donde=" después del principio de la sección")
    nivel = motor._nivel_de(parrafos[ini])
    for j in range(ini + 1, len(parrafos)):
        otro = motor._nivel_de(parrafos[j])
        if nivel is not None:
            if otro is not None and otro <= nivel:
                return ini, j
        elif otro is not None or _SEPARADOR_DE_ESCENA.fullmatch(textos[j].strip()):
            return ini, j
    raise NoSePuede("No sé dónde acaba la sección: pon en SECTION_END las primeras palabras del primer "
                    "párrafo que NO hay que cambiar, o FIN si llega hasta el final.")


def _letra_de(motor, p):
    """El tipo y el cuerpo de letra puestos a mano en el texto de `p` (los del tramo más largo)."""
    tramos = motor._runs_vivos(p)
    if not tramos:
        return []
    rpr = max(tramos, key=lambda t: len(t[1]))[0].find(motor.w("rPr"))
    if rpr is None:
        return []
    return [h for h in rpr if h.tag in {motor.w(n) for n in ("rFonts", "sz", "szCs", "lang")}]


def _es_rotulo(motor, listas, p):
    """¿`p` no vale de molde para texto nuevo? Un título, un elemento de lista, un separador, una
    línea en blanco o algo centrado o a la derecha («FIN», un pie, una firma)."""
    texto = motor._texto_vivo(p).strip()
    jc = p.find(f"{motor.w('pPr')}/{motor.w('jc')}")
    return (not texto or bool(_SEPARADOR_DE_ESCENA.fullmatch(texto)) or motor._nivel_de(p) is not None
            or listas.de(p) is not None
            or (jc is not None and jc.get(motor.w("val")) in ("center", "right", "end")))


def _colocado_a_mano(motor, p):
    """¿Empieza `p` con tabuladores o espacios? Entonces su sitio no está en el formato del párrafo."""
    for run in p.iter(motor.w("r")):
        if not motor._es_vivo(run):
            continue
        for hijo in run:
            if hijo.tag in (motor.w("tab"), motor.w("ptab")):
                return True
            if hijo.tag == motor.w("t") and hijo.text:
                return hijo.text[0].isspace()
    return False


def _molde_de_separador(motor, listas, trozo, todos):
    """El separador de escena que ya usa el autor: el que más se repite en lo que se cambia y, si ahí
    no hay ninguno, en todo el documento; a igualdad, uno centrado. No sirven de muestra un título, un
    elemento de lista, una celda de tabla ni uno colocado a mano."""
    def formato_de(p):
        ppr = p.find(motor.w("pPr"))
        fuera = {motor.w(n) for n in ("rPr", "sectPr", "pageBreakBefore")}
        return tuple((e.tag, tuple(sorted(e.attrib.items())))
                     for h in (ppr if ppr is not None else ()) if h.tag not in fuera for e in h.iter())

    def centrado(p):
        jc = p.find(f"{motor.w('pPr')}/{motor.w('jc')}")
        return jc is not None and jc.get(motor.w("val")) == "center"

    for grupo in (trozo, todos):
        iguales = {}
        for p in grupo:
            texto = motor._texto_vivo(p)
            if (_SEPARADOR_DE_ESCENA.fullmatch(texto.strip()) and motor._nivel_de(p) is None
                    and listas.de(p) is None and not motor._en_tabla(p) and not _colocado_a_mano(motor, p)):
                iguales.setdefault(("".join(texto.split()), formato_de(p)), []).append(p)
        if iguales:
            return max(iguales.values(), key=lambda g: (len(g), centrado(g[0])))[0]
    return None


def _centrar(motor, ppr):
    """Centrado y sin sangría, cada cosa en el sitio que le da el esquema de Word."""
    orden = [motor.w(n) for n in motor._ORDEN_PPR]
    for viejo in ppr.findall(motor.w("numPr")):
        ppr.remove(viejo)
    for nombre, atributo, valor in (("ind", "firstLine", "0"), ("jc", "val", "center")):
        tag = motor.w(nombre)
        for viejo in ppr.findall(tag):
            ppr.remove(viejo)
        nuevo = ppr.makeelement(tag, {})
        nuevo.set(motor.w(atributo), valor)
        detras = orden[orden.index(tag) + 1:]
        ppr.insert(next((k for k, h in enumerate(ppr) if h.tag in detras), len(ppr)), nuevo)


def _insertar(motor, ancla, textos, contador, antes=False, formato=None, separador=None, tramos=None):
    """Párrafos nuevos marcados como insertados junto a `ancla`, con el estilo y la letra de
    `formato` o, si no se dice otro, los de la propia `ancla`. Un separador de escena («***») toma
    los de `separador`, el del autor; si su Word no tiene ninguno, va centrado y sin sangría.
    `tramos`, uno por texto (ver `_tramos_md`): dónde va cursiva o negrita."""
    motor.op_insertar_despues(ancla, textos, TRACK_AUTHOR, True, contador, antes=antes)
    tramos = list(tramos) if tramos else [None] * len(textos)
    nuevo = ancla
    for texto, partes in (reversed(list(zip(textos, tramos))) if antes else zip(textos, tramos)):
        nuevo = nuevo.getprevious() if antes else nuevo.getnext()
        ppr = nuevo.find(motor.w("pPr"))
        es_separador = texto == "***"
        molde = separador if es_separador and separador is not None else formato
        letra = _letra_de(motor, ancla if molde is None else molde)
        if molde is not None:
            marca_de_parrafo = ppr.findall(motor.w("rPr"))  # la que dice «este salto es nuevo»
            for e in list(ppr):
                ppr.remove(e)
            suyo = molde.find(motor.w("pPr"))
            ppr.extend(copy.deepcopy(e) for e in (suyo if suyo is not None else ())
                       if e.tag not in (motor.w("rPr"), motor.w("pageBreakBefore")))
            ppr.extend(marca_de_parrafo)
        # Un salto de sección o de página es de UN párrafo: copiado, se repetiría en cada uno.
        for sobra in ("sectPr", "pPrChange") + (() if antes else ("pageBreakBefore",)):
            for e in ppr.findall(motor.w(sobra)):
                ppr.remove(e)
        if es_separador and separador is None:
            _centrar(motor, ppr)
        if letra:
            run = nuevo.find(f"{motor.w('ins')}/{motor.w('r')}")
            rpr = run.makeelement(motor.w("rPr"), {})
            rpr.extend(copy.deepcopy(h) for h in letra)
            run.insert(0, rpr)
        if partes and any(forma for _, forma in partes):
            _con_cursivas(motor, nuevo.find(f"{motor.w('ins')}/{motor.w('r')}"), partes)


def _con_cursivas(motor, run, partes):
    """Parte el tramo insertado `run` en uno por trozo de `partes`, cada uno con la letra de `run` y,
    donde toca, cursiva o negrita. Todos siguen dentro de la misma marca de insertado."""
    w = motor.w
    padre, sitio = run.getparent(), run.getparent().index(run)
    base = run.find(w("rPr"))
    padre.remove(run)
    for k, (texto, forma) in enumerate(partes):
        if not texto:
            continue
        r = run.makeelement(w("r"), {})
        rpr = copy.deepcopy(base) if base is not None else r.makeelement(w("rPr"), {})
        # Orden del esquema: rStyle, rFonts, b, bCs, i, iCs… y después el cuerpo y el idioma.
        tras = sum(1 for h in rpr if h.tag in (w("rStyle"), w("rFonts")))
        for marca in ("i", "b"):
            if marca in forma:
                rpr.insert(tras, rpr.makeelement(w(marca), {}))
        if len(rpr):
            r.append(rpr)
        t = r.makeelement(w("t"), {})
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t.text = texto
        r.append(t)
        padre.insert(sitio, r)
        sitio += 1


def _tachar(motor, p, contador):
    """Marca como borrado el párrafo entero. Los tramos cambian de sitio pero no se rehacen, así que
    «rechazar» devuelve tabuladores, saltos y formato. Imágenes y comentarios se quedan."""
    queda_algo = False
    for run in list(p.iter(motor.w("r"))):
        if next(a for a in run.iterancestors() if a.tag == motor.w("p")) is not p:
            continue
        if any(run.find(motor.w(n)) is not None for n in ("drawing", "pict", "object", "commentReference")) \
                or any(h.tag.endswith("}AlternateContent") for h in run):
            queda_algo = True
            continue
        padre = run.getparent()
        marca = motor._marca("del", TRACK_AUTHOR, contador)
        padre.insert(padre.index(run), marca)
        marca.append(run)
        for t in run.findall(motor.w("t")):
            t.tag = motor.w("delText")
    if queda_algo:
        return  # el párrafo sigue: sostiene la imagen o el comentario
    ppr = p.find(motor.w("pPr"))
    if ppr is None:
        ppr = p.makeelement(motor.w("pPr"), {})
        p.insert(0, ppr)
    rpr = ppr.find(motor.w("rPr"))
    if rpr is None:
        rpr = ppr.makeelement(motor.w("rPr"), {})
        ppr.append(rpr)
    rpr.insert(0, motor._marca("del", TRACK_AUTHOR, contador))


def _cerrar_el_final(motor, cuerpo, contador):
    """Cuando lo nuevo cae al final del documento, el último salto de párrafo no puede ir marcado: Word no
    lo puede quitar, y al rechazar todo dejaba una línea vacía y un cambio suelto (visto en Word,
    3-dic-2026). El salto «nuevo» es entonces el del párrafo de antes, como cuando escribes tú."""
    w = motor.w
    bloques = [h for h in cuerpo if h.tag in (w("p"), w("tbl"), w("sdt"))]

    def marca(p, que):
        return p.find(f"{w('pPr')}/{w('rPr')}/{w(que)}") if p.tag == w("p") else None

    if not bloques or marca(bloques[-1], "ins") is None:
        return
    i = len(bloques) - 1
    while i > 0 and marca(bloques[i - 1], "ins") is not None:
        i -= 1
    if i == 0:
        return
    antes, primero, ultimo = bloques[i - 1], bloques[i], bloques[-1]
    if antes.tag != w("p") or antes.find(f"{w('pPr')}/{w('sectPr')}") is not None:
        return

    def propiedades(p):
        ppr = p.find(w("pPr"))
        fuera = (w("rPr"), w("sectPr"), w("pPrChange"))
        return [copy.deepcopy(h) for h in (ppr if ppr is not None else ()) if h.tag not in fuera]

    def con_ppr(p):
        ppr = p.find(w("pPr"))
        if ppr is None:
            ppr = p.makeelement(w("pPr"), {})
            p.insert(0, ppr)
        return ppr

    de_antes = propiedades(antes)
    marca(ultimo, "ins").getparent().remove(marca(ultimo, "ins"))
    ppr = con_ppr(antes)
    rpr = ppr.find(w("rPr"))
    if rpr is None:
        rpr = ppr.makeelement(w("rPr"), {})
        ppr.append(rpr)
    borrado = rpr.find(w("del"))
    if borrado is None:  # se queda (inserción): su salto pasa a ser el nuevo
        rpr.insert(0, motor._marca("ins", TRACK_AUTHOR, contador))
    else:  # se iba entero: lo primero que entra se escribe dentro de él, detrás de lo tachado
        rpr.remove(borrado)
        for h in list(primero):
            if h.tag != w("pPr"):
                antes.append(h)
        for h in list(ppr):
            if h is not rpr:
                ppr.remove(h)
        for k, h in enumerate(propiedades(primero)):
            ppr.insert(k, h)
        if primero is ultimo:
            ultimo = antes
        else:
            rpr.insert(0, motor._marca("ins", TRACK_AUTHOR, contador))
        cuerpo.remove(primero)
    # Al rechazar todo, el texto de antes se queda con el último salto: que recupere su formato.
    en_xml = lambda hs: [(h.tag, sorted(h.attrib.items())) for h in hs]
    if en_xml(propiedades(ultimo)) != en_xml(de_antes):
        cambio = motor._marca("pPrChange", TRACK_AUTHOR, contador)
        viejo = cambio.makeelement(w("pPr"), {})
        viejo.extend(de_antes)
        cambio.append(viejo)
        con_ppr(ultimo).append(cambio)


def marcar_en_el_word(base, md, salida, modo, marca=None, hasta="", detras=""):
    """Escribe en `salida` el Word `base` con el borrador marcado dentro (<w:ins>/<w:del>).

    modo 'rewrite' → se tacha el texto del documento (que es UN capítulo) y entra el nuevo
    modo 'section' → solo de `marca` hasta `hasta` (ver `_rango_de_seccion`)
    modo 'insert'  → no se tacha nada; entra detrás del párrafo `detras`, o al final con «FIN»
    """
    nuevos = _parrafos_del_borrador(md)
    motor = _motor_ooxml_intervenir()
    w = motor.w
    raiz = motor.D.leer_xml(base)
    cuerpo = raiz.find(w("body"))
    revisiones = {w(n) for n in ("ins", "del", "moveFrom", "moveTo", "pPrChange", "rPrChange",
                                 "sectPrChange", "tblPrChange", "trPrChange", "tcPrChange")}
    if any(e.tag in revisiones for e in raiz.iter()):
        raise NoSePuede("Este Word tiene cambios sin aceptar. Ábrelo, acepta o rechaza los cambios, "
                        "guárdalo y vuelve a pedirlo.")
    todos = [p for p in cuerpo.iter(w("p")) if not _dentro_de(p, w("txbxContent"))]
    contador = motor._siguiente_id(raiz)

    if modo == "insert":
        detras = (detras or "").strip()
        if not detras:
            raise NoSePuede("No sé detrás de qué párrafo va: pon en AFTER sus primeras palabras, "
                            "o FIN para ponerlo al final.")
        if detras.upper() == "FIN":
            sueltos = [p for p in cuerpo if p.tag == w("p")]
            con_texto = [p for p in sueltos if motor._texto_vivo(p).strip()]
            if not sueltos:
                raise NoSePuede("No encuentro dónde está el final del texto: tiene tablas o controles "
                                "que no sé tocar.")
            ancla = con_texto[-1] if con_texto else sueltos[-1]
            if any(h.tag in (w("tbl"), w("sdt")) for h in ancla.itersiblings()):
                ancla = sueltos[-1]
        else:
            ancla = todos[_unico([motor._texto_vivo(p) for p in todos], detras)]
            if motor._en_tabla(ancla):
                raise NoSePuede("Ese párrafo está dentro de una de las tablas del documento y no sé insertar ahí.")
        if ancla.find(f"{w('pPr')}/{w('sectPr')}") is not None:
            raise NoSePuede("Justo ahí hay un salto de sección. Elige otro párrafo.")
        # Detrás de un párrafo de texto manda su formato; detrás de un rótulo, el del texto del libro.
        listas = motor.Listas(base)
        formato = motor._prosa_del_documento(todos, listas) if _es_rotulo(motor, listas, ancla) else None
        _insertar(motor, ancla, [t for t, _, _ in nuevos], contador, formato=formato,
                  separador=_molde_de_separador(motor, listas, [], todos),
                  tramos=[m for _, _, m in nuevos])
    else:
        if next(cuerpo.iter(w("tbl")), None) is not None:
            raise NoSePuede("Este Word tiene tablas y no sé marcar la reescritura sin arriesgarlas.")
        textos = [motor._texto_vivo(p) for p in todos]
        if modo == "section":
            ini, fin = _rango_de_seccion(motor, todos, textos, marca, hasta)
        else:
            ini, fin = 0, len(todos)
        # Los separadores y las líneas en blanco del final separan de lo que sigue: se quedan.
        while fin > ini and (not textos[fin - 1].strip()
                             or _SEPARADOR_DE_ESCENA.fullmatch(textos[fin - 1].strip())):
            fin -= 1
        trozo = todos[ini:fin]
        cabeza = next((p for p in trozo if motor._texto_vivo(p).strip()), None)
        titulo = None
        if cabeza is not None:
            encabeza = motor._nivel_de(cabeza) is not None  # lleva estilo de título en el Word
            if (nuevos[0][1] or encabeza) and _clave(motor._texto_vivo(cabeza)) == _clave(nuevos[0][0]):
                trozo = trozo[trozo.index(cabeza) + 1:]  # el mismo título: se queda como está
                nuevos = nuevos[1:]
            elif encabeza:
                if nuevos[0][1]:
                    titulo, nuevos = nuevos[0][0], nuevos[1:]  # un título nuevo: sustituye al del Word
                else:
                    trozo = trozo[trozo.index(cabeza) + 1:]  # el borrador no trae título: el del Word se queda
        if not trozo:
            raise NoSePuede("No hay texto que cambiar en este documento.")
        if not nuevos:
            raise NoSePuede("El borrador solo trae el título: falta el texto.")
        for p in trozo:
            if motor._con_campo(p):
                raise NoSePuede("Lo que hay que cambiar lleva campos de Word (un índice, referencias o "
                                "numeración automática) y no sé conservarlos.")
            if p.find(f"{w('pPr')}/{w('sectPr')}") is not None:
                raise NoSePuede("Lo que hay que cambiar lleva un salto de sección en medio y no sé conservarlo.")
            if next(p.iter(w("footnoteReference"), w("endnoteReference")), None) is not None:
                raise NoSePuede("Lo que hay que cambiar lleva notas al pie o al final, y el texto nuevo "
                                "las perdería.")
        prosa = [p for p in trozo if motor._texto_vivo(p).strip() and motor._nivel_de(p) is None
                 and not _SEPARADOR_DE_ESCENA.fullmatch(motor._texto_vivo(p).strip())]
        # El formato es el que más se repite en el texto de lo que se cambia (o en el del documento):
        # el último párrafo puede ser un «FIN» centrado o una lista (1-dic-2026).
        listas = motor.Listas(base)
        corrientes = [p for p in trozo if not _es_rotulo(motor, listas, p)]
        formato = motor._prosa_del_documento(trozo, listas)
        if formato is None:
            formato = motor._prosa_del_documento(todos, listas)
        if formato is None and corrientes:
            formato = corrientes[-1]
        # Primero entra lo nuevo (mientras el molde conserva su formato) y después se tacha.
        _insertar(motor, prosa[-1] if prosa else trozo[-1], [t for t, _, _ in nuevos], contador, formato=formato,
                  separador=_molde_de_separador(motor, listas, trozo, todos),
                  tramos=[m for _, _, m in nuevos])
        if titulo:
            _insertar(motor, cabeza, [titulo], contador, antes=True)
        for p in trozo:
            _tachar(motor, p, contador)

    _cerrar_el_final(motor, cuerpo, contador)
    with tempfile.TemporaryDirectory() as aparte:
        hecho = os.path.join(aparte, "marcado.docx")
        # Con el control de cambios encendido, como el Word del corrector: si el autor sigue
        # escribiendo encima, lo suyo también queda marcado.
        motor._activar_track_changes(base, raiz, hecho)
        _entregar(hecho, salida)
    return salida


def nota_donde_va(modo, capitulo="", marca="", fin="", despues=""):
    """La primera línea del Word aparte: dónde pega el autor este texto en su libro (UAT 2.4.0: no lo decía)."""
    def corto(t):
        t = " ".join((t or "").split())
        return t if len(t) <= 60 else t[:60].rstrip() + "…"
    cap = f"capítulo {capitulo}" if str(capitulo or "").strip() else "el capítulo que me pediste"
    if modo == "section":
        hasta = ("hasta el final del capítulo" if (fin or "").strip().upper() in ("", "FIN")
                 else f"hasta antes del párrafo que empieza por «{corto(fin)}»")
        donde = f"{cap}, en lugar de los párrafos que van desde el que empieza por «{corto(marca)}» {hasta}"
    elif modo == "insert":
        donde = (f"{cap}, al final" if (despues or "").strip().upper() in ("", "FIN")
                 else f"{cap}, después del párrafo que empieza por «{corto(despues)}»")
    else:
        donde = f"sustituye entero {'el ' if str(capitulo or '').strip() else ''}{cap}"
    return f"*Dónde va este texto (esta nota no se pega): {donde}.*"


def documento_aparte(base, md, salida, modo, marca=None, fin="", despues="", capitulo=""):
    """Con el libro en un solo Word, lo nuevo va en su propio documento y el libro no se toca. De la
    sección solo se comprueba que lo que el autor señaló exista y sea una sola cosa. La primera línea
    dice dónde va el texto."""
    if not md.strip():
        raise NoSePuede("El borrador está vacío.")
    if modo == "section":
        if not (marca or "").strip():
            raise NoSePuede("Me falta saber qué sección es: dame las primeras palabras de su primer párrafo.")
        _unico(read_docx_text(base).split("\n\n"), marca)
    md = nota_donde_va(modo, capitulo, marca, fin, despues) + "\n\n" + md
    with tempfile.TemporaryDirectory() as aparte:
        hecho = os.path.join(aparte, "nuevo.docx")
        if crear_con_motor_compartido(md, hecho, libro=True) is None:
            md_to_docx(md, hecho, libro=True)
        _entregar(hecho, salida)
    return salida


def _entregar(hecho, salida):
    """Deja el Word en su sitio sin pisar nada: «x» falla si ya hay algo con ese nombre."""
    with open(hecho, "rb") as f:
        datos = f.read()
    try:
        destino = open(salida, "xb")
    except FileExistsError:
        raise NoSePuede(f"Ya hay un fichero que se llama {os.path.basename(salida)} y no se pisa.")
    try:
        with destino:
            destino.write(datos)
    except OSError:
        os.remove(salida)  # es nuestro y está a medias
        raise


# ──────────────────────────────────────────────
# LEER DOCX
# ──────────────────────────────────────────────

def read_docx_text(docx_path):
    """
    Extrae el texto de un .docx SOLO con la biblioteca estándar (24-sep-2026: `--read` lo invocaban
    el corrector y el fantasma y no existía, así que leían siempre vacío).

    Lee el texto tal como quedaría aceptando los cambios pendientes: lo insertado cuenta, lo borrado
    (`w:del`/`w:delText`) no, y los códigos de campo (`w:instrText`, el índice) tampoco. Un párrafo
    por bloque, separados por una línea en blanco.

    Una tabla sale como una tabla de texto, una fila por línea («| a | b |»).

    Cada imagen incrustada sale como «[imagen incrustada]» (4-nov-2026): sin marca, el pie de una
    infografía quedaba solo y el informe de lectura lo dio por una infografía que faltaba.
    """
    import zipfile
    import xml.etree.ElementTree as ET
    W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
    with zipfile.ZipFile(docx_path) as z:
        raiz = ET.fromstring(z.read('word/document.xml'))
    cuerpo = raiz.find(W + 'body')
    parrafos = []

    def texto(nodo):
        partes = []
        for hijo in nodo:
            etiqueta = hijo.tag
            if etiqueta in (W + 'del', W + 'delText', W + 'instrText', W + 'moveFrom'):
                continue
            if etiqueta == W + 't':
                partes.append(hijo.text or '')
            elif etiqueta == W + 'tab':
                partes.append('\t')
            elif etiqueta in (W + 'br', W + 'cr'):
                partes.append('\n')
            else:
                partes.append(texto(hijo))
        return ''.join(partes)

    def de_parrafo(p):
        t = texto(p).strip()
        imagenes = sum(1 for _ in p.iter(A + 'blip'))
        if imagenes:
            t = ' '.join(['[imagen incrustada]'] * imagenes + ([t] if t else []))
        return t

    def de_tabla(tbl):
        # Una fila por línea, con sus celdas separadas por «|» (2-dic-2026): antes salía una celda por línea y
        # la guía de estilo o la biblia llegaban aplanadas al skill que las leía.
        filas = []
        for tr in tbl.findall(W + 'tr'):
            celdas = []
            for tc in tr.findall(W + 'tc'):
                partes = []
                bloques(tc, partes)
                celdas.append(' '.join(x.replace('\n', ' ') for x in partes).replace('|', '/'))
            if any(celdas):
                filas.append('| ' + ' | '.join(celdas) + ' |')
                if len(filas) == 1:
                    filas.append('|' + '---|' * len(celdas))
        return '\n'.join(filas)

    def bloques(nodo, salida):
        for hijo in nodo:
            if hijo.tag == W + 'p':
                t = de_parrafo(hijo)
            elif hijo.tag == W + 'tbl':
                t = de_tabla(hijo)
            elif hijo.tag in (W + 'del', W + 'moveFrom', W + 'sectPr'):
                continue
            else:  # w:sdt, w:sdtContent, w:customXml… : lo que lleven dentro
                bloques(hijo, salida)
                continue
            if t:
                salida.append(t)

    if cuerpo is not None:
        bloques(cuerpo, parrafos)
    return '\n\n'.join(parrafos)


# ──────────────────────────────────────────────
# INSTALADOR
# ──────────────────────────────────────────────

def install_self():
    import shutil
    awos_dir = os.path.expanduser('~/.awos')
    os.makedirs(awos_dir, exist_ok=True)
    dest = os.path.join(awos_dir, 'md2docx.py')
    shutil.copy2(__file__, dest)
    print(f'✓ Instalado en: {dest}')


# ──────────────────────────────────────────────
# CLI
# ──────────────────────────────────────────────

if __name__ == '__main__':
    # La salida, siempre en UTF-8: Windows la escribe en cp1252 y un «→» tumba el script (ver scripts/ooxml/_utf8.py).
    for _flujo in (sys.stdin, sys.stdout, sys.stderr):
        getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")
    import argparse

    parser = argparse.ArgumentParser(description='AWOS md2docx v2')
    parser.add_argument('input', nargs='?', help='Fichero .md de entrada')
    parser.add_argument('output', nargs='?', help='Fichero .docx de salida')
    parser.add_argument('title', nargs='?', default='', help='Título del documento')
    parser.add_argument('--install', action='store_true', help='Instalar en ~/.awos/')
    parser.add_argument('--read', metavar='DOCX', help='Imprimir el texto de un .docx (solo biblioteca estándar)')
    parser.add_argument('--tracked', action='store_true', help='Marcar todo como inserción')
    parser.add_argument('--libro', action='store_true',
                        help='Es texto del libro, no un informe: se conservan las separaciones de escena y los guiones')
    parser.add_argument('--version', action='store_true', help='Incrementar versión automáticamente')
    parser.add_argument('--base', help='Word del autor: se escribe en una copia con los cambios marcados')
    parser.add_argument('--mode', choices=['rewrite', 'insert', 'section'], default='rewrite')
    parser.add_argument('--section-marker', help='Primeras palabras del primer párrafo de la sección')
    parser.add_argument('--section-end', default='',
                        help='Primeras palabras del primer párrafo que NO se cambia, o FIN')
    parser.add_argument('--after', default='', help='Primeras palabras del párrafo tras el que se inserta, o FIN')
    parser.add_argument('--aparte', action='store_true',
                        help='Con --base: lo nuevo va en su propio documento, sin marcas; el de --base solo se lee')
    parser.add_argument('--capitulo', default='',
                        help='Con --aparte: el capítulo donde va el texto, para la nota «Dónde va» del Word')
    args = parser.parse_args()

    if args.install:
        install_self()
        sys.exit(0)

    if args.read:
        try:
            print(read_docx_text(args.read))
        except Exception as e:
            sys.exit(f'✗ No he podido leer {os.path.basename(args.read)}: {e}')
        sys.exit(0)

    if not args.input or not args.output:
        print('Uso: md2docx.py input.md output.docx ["Título"]')
        print('     md2docx.py input.md output.docx --version  (auto-versión)')
        print('     md2docx.py capitulo.md capitulo.docx --libro  (texto del libro)')
        print('     md2docx.py input.md output.docx --base orig.docx --mode rewrite')
        print('     md2docx.py input.md output.docx --base orig.docx --mode section --section-marker "…" --section-end "…"')
        print('     md2docx.py input.md output.docx --base orig.docx --mode insert --after "…"')
        print('     md2docx.py input.md output.docx --base libro.docx --mode rewrite --aparte')
        print('     md2docx.py --install')
        sys.exit(1)

    with open(args.input, 'r', encoding='utf-8') as f:
        content = quitar_cierre_nota(f.read())

    if not (args.libro or args.base or args.tracked):
        # Un informe o documento de trabajo en español con títulos de la plantilla en inglés, o con «[Title]» sin
        # rellenar, no llega al autor (prueba con modelo de la 2.4.0, Club 2.4.1).
        try:
            import importlib.util
            _spec = importlib.util.spec_from_file_location(
                'hi_idioma', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'hi-idioma.py'))
            _idioma = importlib.util.module_from_spec(_spec)
            _spec.loader.exec_module(_idioma)
            malos = _idioma.revisar(content)
        except Exception:
            malos = []
        if malos:
            print('✗ Quedan títulos en inglés (de la plantilla) en un documento en español, o un título sin rellenar:')
            for m in malos[:15]:
                print(f'   · {m}')
            print(f'   Corrígelos en {args.input} (el texto sigue ahí) y vuelve a pasar el bloque. No hago el Word.')
            sys.exit(1)

    output = args.output
    version_num = None

    if args.version:
        output, version_num = get_next_version(args.output)
        print(f'Versión detectada: v{version_num} → {output}')

    if args.base:
        try:
            if not os.path.isfile(args.base):
                raise NoSePuede(f'No encuentro el Word de partida: {args.base}')
            if args.aparte:
                result = documento_aparte(args.base, content, output, args.mode, args.section_marker,
                                          args.section_end, args.after, args.capitulo)
            else:
                result = marcar_en_el_word(args.base, content, output, args.mode, args.section_marker,
                                           args.section_end, args.after)
        except NoSePuede as e:
            sys.exit(print(f'✗ {e}') or 1)
        except Exception as e:
            sys.exit(print(f'✗ No he podido leer o escribir el Word: {e}') or 1)
    elif args.tracked:
        # Con marcas de revisión: sigue siendo cosa de python-docx, el motor compartido no las hace.
        result = md_to_docx(content, output, args.title, tracked=True)
    else:
        # UN SOLO CONVERSOR: el camino simple prueba primero el motor compartido —tablas, citas,
        # #### y bloques de código de verdad, sin pip install—. Solo si no está o falla cae al
        # camino de siempre, y entonces sí hace falta python-docx.
        result = crear_con_motor_compartido(content, output, args.title, libro=args.libro)
        if result is None:
            result = md_to_docx(content, output, args.title, tracked=False, libro=args.libro)

    print(f'✓ Word guardado: {result}')
    if version_num:
        print(f'  Versión: v{version_num}')
