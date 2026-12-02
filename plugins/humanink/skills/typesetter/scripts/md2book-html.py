#!/usr/bin/env python3
"""
md2book-html.py — HumanInk Typesetter
Del Markdown del manuscrito a un HTML con CSS de página (6×9", KDP), impuesto a la española:

  pág. 1  portadilla (solo el título, pequeño)       ┐
  pág. 2  créditos (verso de la portadilla)          │ preliminares: sin folio ni cornisa
  pág. 3  portada (título, subtítulo, autor)         │
  pág. 4  blanca                                     ┘
  pág. 5  primer arranque. Cada arranque (capítulo, parte, prólogo, dedicatoria,
          epígrafe, agradecimientos, índice…) abre en IMPAR, sin cornisa y con folio.

El CSS pide los arranques en impar («break-before: right»), y WeasyPrint y Prince lo cumplen.
Chrome NO: por eso el PDF de imprenta se hace con `imponer_pdf.py`, que mira en qué página cae
cada arranque y mete las blancas que falten. Para eso este HTML deja, delante de cada arranque,
una señal `<!--impar:N-->`, y con `--marcas` mete dentro una marca invisible que se lee en el PDF.

Cornisas (al pie, como estaba): en par, folio y título del libro; en impar, título del capítulo
y folio. El título del libro va escrito en el CSS (sale con cualquier motor); el del capítulo
necesita string-set, que Chrome no hace.
"""
import sys, re, argparse, html, datetime
from pathlib import Path

FUENTE = '"Crimson Text", Georgia, serif'

# ─── CSS ────────────────────────────────────────────────────────
CSS = """
/* === HumanInk Book Layout — 6×9" KDP === */

@import url('https://fonts.googleapis.com/css2?family=Crimson+Text:ital,wght@0,400;0,600;1,400;1,600&display=swap');

@page {
  size: 6in 9in;
  margin-top: 0.875in;
  margin-bottom: 0.875in;
}

/* Par (verso): folio a la izquierda y título del libro en el centro.
   El lomo queda siempre en el margen interior: derecho en par, izquierdo en impar. */
@page :left {
  margin-left: 0.625in;
  margin-right: 0.875in;
  @bottom-left   { content: counter(page); font-family: __FUENTE__; font-size: 9pt; color: #000; }
  @bottom-center { content: __TITULO_LIBRO__; font-family: __FUENTE__; font-size: 9pt; font-style: italic; color: #000; }
}

/* Impar (recto): título del capítulo en el centro y folio a la derecha.
   «first-except»: en la página donde arranca el capítulo no sale (arranque sin cornisa, con folio). */
@page :right {
  margin-left: 0.875in;
  margin-right: 0.625in;
  @bottom-center { content: string(capitulo, first-except); font-family: __FUENTE__; font-size: 9pt; font-style: italic; color: #000; }
  @bottom-right  { content: counter(page); font-family: __FUENTE__; font-size: 9pt; color: #000; }
}

/* Blancas que pone el propio motor al saltar a impar (WeasyPrint, Prince): sin nada. */
@page :blank {
  @top-left { content: none; } @top-center { content: none; } @top-right { content: none; }
  @bottom-left { content: none; } @bottom-center { content: none; } @bottom-right { content: none; }
}

/* Blancas que mete imponer_pdf.py (para Chrome) y preliminares: sin folio ni cornisa. */
@page blanca {
  @top-left { content: none; } @top-center { content: none; } @top-right { content: none; }
  @bottom-left { content: none; } @bottom-center { content: none; } @bottom-right { content: none; }
}
@page preliminares {
  @top-left { content: none; } @top-center { content: none; } @top-right { content: none; }
  @bottom-left { content: none; } @bottom-center { content: none; } @bottom-right { content: none; }
}

/* === BASE === */
html, body { margin: 0; padding: 0; }
body {
  font-family: __FUENTE__;
  font-size: 11pt;
  line-height: 1.4;
  color: #000;
  text-align: justify;
  hyphens: auto;
  -webkit-hyphens: auto;
  overflow-wrap: break-word;   /* una dirección larguísima se parte: si no, Chrome encoge el libro */
}

/* Todo arranque, en impar. Dos veces a propósito: «right» lo entienden todos los motores
   que imponen; «recto» es la forma moderna. Chrome trata las dos como un salto normal. */
.impar {
  page-break-before: right;
  break-before: right;
  position: relative;
}

/* La blanca que mete imponer_pdf.py: ocupa una página entera, sin nada. */
.blanca {
  page: blanca;
  break-before: page;
  page-break-before: always;
  height: 1px;
}

/* Marca para encontrar cada arranque en el PDF de prueba: no ocupa sitio ni se ve. */
.marca {
  position: absolute;
  top: 0;
  left: 0;
  font-size: 1pt;
  line-height: 1;
  color: #fff;
  white-space: nowrap;
}

/* === PRELIMINARES === */

.portadilla {
  page: preliminares;
  padding-top: 1.6in;   /* relleno, no margen: en Chrome el margen se sumaba y empujaba una página vacía */
  text-align: center;
}
.portadilla .titulo-portadilla {
  margin: 0;
  font-size: 14pt;
  letter-spacing: 0.04em;
  text-indent: 0;
}

.page-copyright {
  page: preliminares;
  break-before: page;
  page-break-before: always;
  display: flex;
  flex-direction: column;
  justify-content: flex-end;
  min-height: 7in;
  font-size: 9pt;
  line-height: 1.6;
  color: #333;
  text-align: left;
  hyphens: manual;
}
.page-copyright p { text-indent: 0; }

.page-title {
  page: preliminares;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  min-height: 7in;
  text-align: center;
  hyphens: manual;
}
.page-title p { text-indent: 0; }

.page-title .book-title {
  font-size: 28pt;
  font-weight: 600;
  letter-spacing: 0.02em;
  margin-bottom: 0.5in;
  line-height: 1.2;
}
.page-title .book-subtitle {
  font-size: 14pt;
  margin-top: -0.3in;
  margin-bottom: 0.5in;
}
.page-title .book-author {
  font-size: 14pt;
  font-style: italic;
}
.page-title .book-publisher {
  position: absolute;
  bottom: 0.5in;
  left: 0;
  right: 0;
  text-align: center;
  font-size: 10pt;
  letter-spacing: 0.05em;
}

.page-dedication {
  page: preliminares;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: center;
  min-height: 7in;
  text-align: center;
  font-style: italic;
  font-size: 12pt;
  line-height: 1.6;
}
.page-dedication p { text-indent: 0; }

.page-epigraph {
  page: preliminares;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: flex-end;
  min-height: 7in;
  text-align: right;
}
.page-epigraph p { text-indent: 0; }
.page-epigraph blockquote {
  max-width: 3.5in;
  font-style: italic;
  font-size: 11pt;
  line-height: 1.5;
  margin: 0;
}
.page-epigraph .epigraph-attr {
  margin-top: 0.25in;
  font-size: 10pt;
  font-style: normal;
}

/* === CAPÍTULOS === */

h1 {
  font-size: 20pt;
  font-weight: 400;
  font-style: normal;
  line-height: 1.2;
  text-align: center;
  letter-spacing: 0.04em;
  margin-top: 1in;
  margin-bottom: 0.5in;
  hyphens: manual;
  string-set: capitulo content();
}

h2 {
  font-size: 13pt;
  font-weight: 600;
  text-align: center;
  margin-top: 1.5em;
  margin-bottom: 0.75em;
  hyphens: manual;
}

h3 {
  font-size: 11pt;
  font-weight: 600;
  font-style: italic;
  text-align: center;
  margin-top: 1.2em;
  margin-bottom: 0.6em;
}

/* === PÁRRAFOS === */

p {
  margin: 0;
  text-indent: 0.3in;
  widows: 3;
  orphans: 3;
}

/* Sin sangría tras un título, un separador o al empezar */
h1 + p,
h2 + p,
h3 + p,
.scene-break + p,
.capitulo > p:first-of-type {
  text-indent: 0;
}

/* === CAPITULAR === */
.drop-cap::first-letter {
  font-size: 3em;
  font-weight: 600;
  float: left;
  line-height: 0.75;
  margin-right: 0.06em;
  margin-top: 0.08em;
}

/* === SEPARADOR DE ESCENA === */
.scene-break {
  text-align: center;
  margin: 1em 0;
  text-indent: 0;
  font-size: 10pt;
  letter-spacing: 0.2em;
}

/* === ÍNDICE === */
.indice ol {
  list-style: none;
  margin: 0;
  padding: 0;
}
.indice li {
  display: flex;
  align-items: baseline;
  margin: 0 0 0.35em 0;
  text-align: left;
  hyphens: manual;
}
.indice .t { min-width: 0; }
.indice .relleno {
  flex: 1;
  border-bottom: 1px dotted #000;
  margin: 0 0.4em;
  min-width: 1em;
}
/* El número no se encoge nunca (el que se parte en dos líneas es el título): si se sale de la
   página, Chrome encoge el libro entero para que quepa. */
.indice .pag { flex: none; min-width: 1.5em; text-align: right; white-space: nowrap; }
"""

FINALES = re.compile(r"^(agradecimientos|sobre (el|la) autora?|acerca (del|de la) autora?|otros t[ií]tulos|"
                     r"de (el|la) mism[oa] autora?|bibliograf[ií]a|notas\b|cr[eé]ditos|"
                     r"acknowledgements?|about the author|also by)", re.I)

TEXTOS = {
    "es": {
        "indice": "Índice",
        "derechos": ("Reservados todos los derechos. No se permite la reproducción total o parcial de esta obra, "
                     "ni su incorporación a un sistema informático, ni su transmisión en cualquier forma o por "
                     "cualquier medio, sin el permiso previo y por escrito de los titulares del copyright. "
                     "La infracción de estos derechos puede ser constitutiva de delito contra la propiedad "
                     "intelectual (arts. 270 y siguientes del Código Penal)."),
        "edicion": "Primera edición: {year}",
        "editorial": "Edición: {publisher}",
    },
    "en": {
        "indice": "Contents",
        "derechos": ("All rights reserved. No part of this publication may be reproduced, distributed or "
                     "transmitted in any form or by any means without the prior written permission of the "
                     "copyright holder."),
        "edicion": "First edition: {year}",
        "editorial": "Published by {publisher}",
    },
}


# ─── Markdown ───────────────────────────────────────────────────
def escape(t):
    return html.escape(t)


def css_texto(t):
    """Un texto como cadena CSS («content: "…"»)."""
    t = (t or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
    return f'"{t}"'


def inline(text):
    """Markdown en línea a HTML."""
    text = escape(text)
    text = re.sub(r'\*\*\*(.+?)\*\*\*', r'<strong><em>\1</em></strong>', text)
    text = re.sub(r'\*\*(.+?)\*\*',     r'<strong>\1</strong>', text)
    text = re.sub(r'(?<![\w\\])\*(.+?)\*', r'<em>\1</em>', text)
    text = re.sub(r'(?<![\w\\])_(.+?)_(?!\w)', r'<em>\1</em>', text)
    text = re.sub(r'\\([\\`*_])', r'\1', text)
    return text


def bloques(md_text):
    blocks, buf = [], []
    for line in md_text.split('\n'):
        s = line.strip()
        if s == '':
            if buf:
                blocks.append(('p', ' '.join(buf))); buf = []
        elif s.startswith('# '):
            if buf: blocks.append(('p', ' '.join(buf))); buf = []
            blocks.append(('h1', s[2:].strip()))
        elif s.startswith('## '):
            if buf: blocks.append(('p', ' '.join(buf))); buf = []
            blocks.append(('h2', s[3:].strip()))
        elif s.startswith('### '):
            if buf: blocks.append(('p', ' '.join(buf))); buf = []
            blocks.append(('h3', s[4:].strip()))
        elif s in ('---', '***', '* * *', '—', '⁂', '✦', '* * * *'):
            if buf: blocks.append(('p', ' '.join(buf))); buf = []
            blocks.append(('sep', ''))
        else:
            buf.append(s)
    if buf:
        blocks.append(('p', ' '.join(buf)))
    return blocks


def md_to_html_body(md_text, title='', author='', year=None,
                    isbn='', publisher='', dedication='',
                    epigraph='', epigraph_attr='', subtitle='',
                    idioma='es', indice='final', marcas=False):
    T = TEXTOS.get(idioma, TEXTOS['es'])
    year = year or str(datetime.date.today().year)
    blocks = bloques(md_text)
    partes = []
    n_impar = [0]

    def abre_impar(clase, ident, extra=''):
        """Arranque en impar: señal para imponer_pdf.py, y la marca si se pide."""
        n_impar[0] += 1
        n = n_impar[0]
        marca = f'<span class="marca">QQA{n:03d}QQ</span>' if marcas else ''
        partes.append(f'<!--impar:{n}-->')
        return f'<{extra or "section"} class="impar {clase}" id="{ident}" data-impar="{n}">{marca}'

    # Los capítulos, para el índice
    capitulos = [(i, c) for i, (t, c) in enumerate(blocks) if t == 'h1']

    def bloque_indice():
        if not capitulos:
            return
        filas = []
        for k, (_, c) in enumerate(capitulos, 1):
            filas.append(f'<li><span class="t">{inline(c)}</span><span class="relleno"></span>'
                         f'<span class="pag" data-ref="a-{k}"></span></li>')
        partes.append(abre_impar('indice', 'indice')
                      + f'\n<h1>{escape(T["indice"])}</h1>\n<ol>\n' + '\n'.join(filas) + '\n</ol>\n</section>')

    # ─ Preliminares
    if title:
        partes.append(f'<div class="portadilla"><p class="titulo-portadilla">{escape(title)}</p></div>')

        lineas = []
        if author:
            lineas.append(f'<p>© {escape(year)}, {escape(author)}</p>')
        lineas.append(f'<p>{escape(T["edicion"].format(year=year))}</p>')
        if publisher:
            lineas.append(f'<p>{escape(T["editorial"].format(publisher=publisher))}</p>')
        if isbn:
            lineas.append(f'<p>ISBN: {escape(isbn)}</p>')
        lineas.append('<p>&nbsp;</p>')
        lineas.append(f'<p>{escape(T["derechos"])}</p>')
        partes.append('<div class="page-copyright">\n  ' + '\n  '.join(lineas) + '\n</div>')

        sub = f'<p class="book-subtitle">{escape(subtitle)}</p>' if subtitle else ''
        aut = f'<p class="book-author">{escape(author)}</p>' if author else ''
        pub = f'<p class="book-publisher">{escape(publisher)}</p>' if publisher else ''
        partes.append(abre_impar('page-title', 'portada', 'div')
                      + f'\n  <p class="book-title">{escape(title)}</p>\n  {sub}\n  {aut}\n  {pub}\n</div>')

    if dedication:
        partes.append(abre_impar('page-dedication', 'dedicatoria', 'div')
                      + f'\n  <p>{escape(dedication)}</p>\n</div>')

    if epigraph:
        attr = f'<p class="epigraph-attr">— {escape(epigraph_attr)}</p>' if epigraph_attr else ''
        partes.append(abre_impar('page-epigraph', 'epigrafe', 'div')
                      + f'\n  <blockquote>\n    <p>«{escape(epigraph)}»</p>\n    {attr}\n  </blockquote>\n</div>')

    if indice == 'inicio':
        bloque_indice()

    # ─ Cuerpo
    abierto = False
    capitular = False
    en_final = False   # agradecimientos, sobre el autor…: sin capitular
    k = 0
    for typ, content in blocks:
        if typ == 'h1':
            if abierto:
                partes.append('</section>')
            k += 1
            final = bool(FINALES.match(content))
            partes.append(abre_impar('capitulo' + (' final' if final else ''), f'a-{k}'))
            partes.append(f'<h1>{inline(content)}</h1>')
            abierto, capitular, en_final = True, True, final
        elif typ == 'h2':
            partes.append(f'<h2>{inline(content)}</h2>')
            capitular = True
        elif typ == 'h3':
            partes.append(f'<h3>{inline(content)}</h3>')
            capitular = True
        elif typ == 'sep':
            partes.append('<p class="scene-break">✦</p>')
            capitular = True
        elif typ == 'p':
            if capitular and not en_final:
                partes.append(f'<p class="drop-cap">{inline(content)}</p>')
            else:
                partes.append(f'<p>{inline(content)}</p>')
            capitular = False
    if abierto:
        partes.append('</section>')

    if indice == 'final':
        bloque_indice()

    return '\n'.join(partes)


def generate_html(md_text, **meta):
    idioma = meta.get('idioma') or 'es'
    body = md_to_html_body(md_text, **meta)
    title = meta.get('title') or 'Libro'
    css = (CSS.replace('__FUENTE__', FUENTE)
              .replace('__TITULO_LIBRO__', css_texto(meta.get('title') or '')))
    return f'''<!DOCTYPE html>
<html lang="{escape(idioma)}">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{escape(title)}</title>
  <style>
{css}
  </style>
</head>
<body>
{body}
</body>
</html>'''


def main():
    parser = argparse.ArgumentParser(description='Markdown del manuscrito → HTML de libro 6×9 impuesto.')
    parser.add_argument('input',  help='Markdown del manuscrito completo')
    parser.add_argument('output', help='Fichero .html de salida')
    parser.add_argument('--title',           default='')
    parser.add_argument('--subtitle',        default='')
    parser.add_argument('--author',          default='')
    parser.add_argument('--year',            default=str(datetime.date.today().year))
    parser.add_argument('--isbn',            default='')
    parser.add_argument('--publisher',       default='')
    parser.add_argument('--dedication',      default='')
    parser.add_argument('--epigraph',        default='')
    parser.add_argument('--epigraph-author', default='', dest='epigraph_attr')
    parser.add_argument('--idioma',          default='es', choices=['es', 'en'])
    parser.add_argument('--indice',          default='final', choices=['final', 'inicio', 'no'])
    parser.add_argument('--marcas',          action='store_true',
                        help='marca invisible en cada arranque (la usa imponer_pdf.py)')
    args = parser.parse_args()

    md = Path(args.input).read_text(encoding='utf-8')
    out = generate_html(md,
        title=args.title, subtitle=args.subtitle, author=args.author, year=args.year,
        isbn=args.isbn, publisher=args.publisher,
        dedication=args.dedication, epigraph=args.epigraph,
        epigraph_attr=args.epigraph_attr, idioma=args.idioma,
        indice=args.indice, marcas=args.marcas)

    Path(args.output).write_text(out, encoding='utf-8')
    print(f'✓ Book HTML saved: {args.output}')


if __name__ == '__main__':
    # La salida, siempre en UTF-8: Windows la escribe en cp1252 y un «→» tumba el script (ver scripts/ooxml/_utf8.py).
    for _flujo in (sys.stdin, sys.stdout, sys.stderr):
        getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")
    main()
