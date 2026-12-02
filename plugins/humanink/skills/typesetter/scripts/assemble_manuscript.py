#!/usr/bin/env python3
"""Junta el manuscrito en un Markdown para maquetar.

Uso:  assemble_manuscript.py [lista] [salida]
      (por defecto, /tmp/awos-caps-list.txt y /tmp/awos-manuscript.md, como siempre)
      assemble_manuscript.py --lista-md <carpeta capitulos>
      (escribe la lista con la última versión de cada capítulo .md, en orden)

La lista trae una ruta por línea: o un solo .docx con el libro entero (lo normal:
«Libro-m01-v05.docx»), o un fichero por capítulo (.docx o .md).

Qué hace con cada .docx, con la biblioteca estándar (sin lxml ni python-docx):
- Lee el texto ACEPTADO: lo insertado con control de cambios se queda y lo borrado se va.
- Conserva cursiva y negrita.
- Los títulos salen de los ESTILOS de Word (Título 1, Heading 1…), no de adivinar por el largo:
  antes, un libro en un solo Word salía como un único capítulo, y con él toda la imposición.
  · Título 1 → «# » (abre página impar).
  · Título 2 → «## », salvo que los Título 1 sean partes («Primera parte»): entonces los
    capítulos también abren en impar.
  · Los títulos de escena del guion de escenas («1.2 · A · la llamada», «Escena 1.2 · …») no se
    imprimen: el primero de cada capítulo desaparece y los demás pasan a ser un separador «* * *».
  · Sin ningún Título 1, los capítulos son el título más alto que haya (Título 2…). Se dice.
- Sin estilos de título (o solo con los de las escenas), se reconocen «Capítulo 3», «Prólogo»,
  «Epílogo»… al principio.
- Lo de antes del primer capítulo (una portada o unos créditos hechos a mano) se descarta: la
  maqueta pone los suyos. Se dice cuántos párrafos. Pero si es demasiado texto para una
  portada, NO se tira: sus títulos abren capítulo y, si no tiene, se maqueta entero con aviso.
- Si queda algún «[ESCRIBE AQUÍ…]» del esqueleto, se avisa: el libro no está terminado.
"""
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

# La salida, siempre en UTF-8: Windows la escribe en cp1252 y un «→» tumba el script (ver scripts/ooxml/_utf8.py).
for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

SEPARADOR = re.compile(r"^[\s*∗•·#⁂✦—-]{1,9}$")
# El mismo título de escena que leen hi-escena.py y hi-mapa-escenas.py (el patrón es NUMERO, tal cual): «1.1 · …»
# o el número solo; con «Escena» delante, también raya, dos puntos, punto o barra. Un «1.1 Qué es» de un ensayo no.
TITULO_ESCENA = re.compile(r"^\s*(escena\s+)?(\d{1,3})\.(\d{1,2})\s*(?:·|$|(?(1)(?:[|:]|\.(?!\d)|[-—–―/](?!\s*(?:escena\s+)?\d{1,3}\.\d{1,2}\s*(?:$|[,;:)]|\.\s*$)))|(?!)))", re.I)
# Con más palabras que estas delante del primer capítulo, aquello no es una portada: no se tira.
PORTADA_MAXIMA = 600
TITULO_SUELTO = re.compile(
    r"^(cap[ií]tulo|chapter)\s+[\wºª.-]+\b|^(pr[oó]logo|ep[ií]logo|prologue|epilogue|"
    r"introducci[oó]n|nota del autor|interludio)\b", re.I)
PARTE = re.compile(r"^(primera|segunda|tercera|cuarta|quinta|sexta|s[eé]ptima|octava|novena|d[eé]cima|"
                   r"\w+)\s+parte\b|^parte\s+[\wivxlc]+\b|^part\s+[\wivxlc]+\b|^libro\s+[\wivxlc]+\b", re.I)
PENDIENTE = re.compile(r"\[\s*ESCRIBE AQU[IÍ]", re.I)


def _activo(rpr, etiqueta):
    if rpr is None:
        return False
    el = rpr.find(W + etiqueta)
    return el is not None and el.get(W + "val") not in ("0", "false", "none")


def niveles_de_estilo(z):
    """styleId → nivel de título (1, 2, 3) según styles.xml: nombre «heading N» / «Título N»
    o un nivel de esquema. Así vale igual un Word en inglés que uno en español."""
    niveles = {}
    try:
        raiz = ET.fromstring(z.read("word/styles.xml"))
    except (KeyError, ET.ParseError):
        return niveles
    for st in raiz.iter(W + "style"):
        sid = st.get(W + "styleId") or ""
        nombre_el = st.find(W + "name")
        nombre = (nombre_el.get(W + "val") if nombre_el is not None else "") or ""
        m = re.match(r"^(heading|t[ií]tulo|encabezado)\s*(\d)$", nombre.strip(), re.I)
        if not m:
            m = re.match(r"^(heading|t[ií]tulo|encabezado)(\d)$", sid, re.I)
        if m:
            niveles[sid] = int(m.group(2))
            continue
        ol = st.find(f"{W}pPr/{W}outlineLvl")
        if ol is not None and (ol.get(W + "val") or "").isdigit() and int(ol.get(W + "val")) < 3:
            niveles[sid] = int(ol.get(W + "val")) + 1
    return niveles


def _md_escapar(t):
    return re.sub(r"([\\`*_])", r"\\\1", t)


def texto_de_parrafo(p):
    """(markdown, texto llano) del párrafo, con los cambios aceptados."""
    grupos = []

    def recorrer(nodo, borrado=False):
        for hijo in nodo:
            tag = hijo.tag
            if tag == W + "del" or tag == W + "moveFrom":
                recorrer(hijo, True)
            elif tag == W + "r":
                if borrado:
                    continue
                trozos = []
                for n in hijo:
                    if n.tag == W + "t":
                        trozos.append(n.text or "")
                    elif n.tag in (W + "tab", W + "br", W + "cr"):
                        trozos.append(" ")
                t = "".join(trozos)
                if not t:
                    continue
                rpr = hijo.find(W + "rPr")
                clave = (_activo(rpr, "i"), _activo(rpr, "b"))
                if grupos and grupos[-1][0] == clave:
                    grupos[-1][1].append(t)
                else:
                    grupos.append((clave, [t]))
            elif tag in (W + "pPr",):
                continue
            else:  # ins, hyperlink, smartTag, sdt, moveTo…
                recorrer(hijo, borrado)

    recorrer(p)
    llano = "".join("".join(t) for _, t in grupos)
    piezas = []
    for (cursiva, negrita), trozos in grupos:
        t = _md_escapar("".join(trozos))
        nucleo = t.strip()
        if not nucleo:
            piezas.append(t)
            continue
        izq, der = t[: len(t) - len(t.lstrip())], t[len(t.rstrip()):]
        if cursiva and negrita:
            nucleo = f"***{nucleo}***"
        elif negrita:
            nucleo = f"**{nucleo}**"
        elif cursiva:
            nucleo = f"*{nucleo}*"
        piezas.append(izq + nucleo + der)
    return "".join(piezas).strip(), llano.strip()


def leer_docx(ruta):
    """Lista de (nivel, md, llano): nivel 0 = párrafo, 1-3 = título."""
    with zipfile.ZipFile(ruta) as z:
        niveles = niveles_de_estilo(z)
        raiz = ET.fromstring(z.read("word/document.xml"))
    cuerpo = raiz.find(W + "body")
    fuera = []
    for p in (cuerpo.iter(W + "p") if cuerpo is not None else []):
        ppr = p.find(W + "pPr")
        nivel = 0
        if ppr is not None:
            ps = ppr.find(W + "pStyle")
            if ps is not None:
                nivel = niveles.get(ps.get(W + "val") or "", 0)
            ol = ppr.find(W + "outlineLvl")
            if not nivel and ol is not None and (ol.get(W + "val") or "").isdigit() and int(ol.get(W + "val")) < 3:
                nivel = int(ol.get(W + "val")) + 1
            # Un párrafo cuya marca de fin está borrada se funde con el siguiente al aceptar:
            # aquí basta con no perder su texto (queda como párrafo propio).
        md, llano = texto_de_parrafo(p)
        if not llano:
            continue
        fuera.append((nivel, md, llano))
    return fuera


def _es_titulo(nivel, llano):
    """Un título que cuenta para la estructura: los de las escenas del guion, no."""
    return bool(nivel) and not TITULO_ESCENA.match(llano)


def _parece_capitulo(llano):
    return len(llano) < 90 and bool(TITULO_SUELTO.match(llano))


def a_markdown(parrafos, nombre):
    """Convierte los párrafos de un .docx en Markdown con la convención del maquetador."""
    avisos = []
    if not any(_es_titulo(n, ll) for n, _, ll in parrafos):
        # Sin títulos con estilo (o solo los de las escenas): «Capítulo 3», «Prólogo»… en un párrafo corto.
        parrafos = [((1 if (not n and _parece_capitulo(ll)) else n), md, ll) for n, md, ll in parrafos]
        if not any(_es_titulo(n, ll) for n, _, ll in parrafos):
            avisos.append(f"⚠️ {nombre}: no tiene títulos con estilo de Word ni «Capítulo N»: sale como un solo capítulo.")
    alto = min((n for n, _, ll in parrafos if _es_titulo(n, ll)), default=1)
    if alto > 1:
        parrafos = [((n - alto + 1 if _es_titulo(n, ll) else n), md, ll) for n, md, ll in parrafos]
        avisos.append(f"· {nombre}: no hay ningún Título 1; los capítulos son los «Título {alto}».")
    h1 = [ll for n, _, ll in parrafos if _es_titulo(n, ll) and n == 1]
    h1_son_partes = bool(h1) and all(PARTE.match(t) for t in h1) and any(n == 2 for n, _, _ in parrafos)

    # Qué párrafos abren capítulo, y qué queda delante del primero.
    abren = {i for i, (n, _, ll) in enumerate(parrafos)
             if _es_titulo(n, ll) and (n == 1 or (n == 2 and h1_son_partes))}
    delante = lambda: parrafos[:min(abren, default=0)]
    sobra = lambda: sum(len(ll.split()) for _, _, ll in delante()) > PORTADA_MAXIMA
    if sobra():
        # Capítulos con otro estilo, o sin ninguno: también abren.
        previos = [(i, n) for i, (n, _, ll) in enumerate(delante()) if _es_titulo(n, ll)]
        if previos:
            alto = min(n for _, n in previos)
            nuevos, cuales = {i for i, n in previos if n == alto}, f"«Título {alto}»"
        else:
            nuevos = {i for i, (_, _, ll) in enumerate(delante()) if _parece_capitulo(ll)}
            cuales = "«Capítulo N»"
        if nuevos:
            abren |= nuevos
            avisos.append(f"· {nombre}: delante del primer Título 1 hay mucho texto con {cuales}: "
                          f"también abren capítulo.")
    # Sin ningún capítulo, o si aún queda demasiado delante, no se descarta nada.
    desde = 0 if sobra() else min(abren, default=0)
    sin_titulo = bool(abren) and sobra()

    fuera, pendientes = [], 0
    escenas_en_cap = 0
    for i, (nivel, md, llano) in enumerate(parrafos):
        if PENDIENTE.search(llano):
            pendientes += 1
        if nivel and TITULO_ESCENA.match(llano):
            # Título de escena del guion: no se imprime.
            if escenas_en_cap and fuera and fuera[-1] != "* * *":
                fuera.append("* * *")
            escenas_en_cap += 1
            continue
        if i in abren:
            fuera.append("# " + llano)
            escenas_en_cap = 0
        elif i < desde:
            continue
        elif nivel == 2:
            fuera.append("## " + llano)
        elif nivel >= 3:
            fuera.append("### " + llano)
        elif SEPARADOR.match(llano):
            if fuera and fuera[-1] != "* * *":
                fuera.append("* * *")
        else:
            fuera.append(md)
    if sin_titulo or not abren:
        # Sin título para lo primero: abre página con el nombre del fichero.
        fuera.insert(0, "# " + re.sub(r"([-_]m\d+)?[-_][vb]\d+.*$|[-_]m\d+$", "", Path(nombre).stem, flags=re.I))
    if desde:
        avisos.append(f"· {nombre}: {desde} párrafo(s) antes del primer título (portada o créditos hechos a mano) "
                      f"no se maquetan: la maqueta pone los suyos.")
    if sin_titulo:
        avisos.append(f"⚠️ {nombre}: hay mucho texto antes del primer título; se maqueta todo. Si es un índice o "
                      f"unos créditos hechos a mano, quítalos del Word; si son capítulos, ponles el estilo de título.")
    if pendientes:
        avisos.append(f"⚠️ {nombre}: quedan {pendientes} «[ESCRIBE AQUÍ…]» del esqueleto. El libro no está terminado.")
    return "\n\n".join(fuera), avisos


VERSION_MD = re.compile(r"-v(\d+)\.md$", re.I)


def capitulos_md(carpeta):
    """La última versión de cada capítulo en Markdown (cap-01-v2.md gana a cap-01-v1.md), en el
    orden natural (cap-10 detrás de cap-3). Es el caso que el buscador de manuscritos no cubre:
    capitulos/ con .md en vez de .docx."""
    d = Path(carpeta)
    if not d.is_dir():
        return []
    ultimos = {}
    for f in d.iterdir():
        if not f.is_file() or f.suffix.lower() != ".md":
            continue
        base = VERSION_MD.sub("", f.name)
        m = VERSION_MD.search(f.name)
        v = int(m.group(1)) if m else 0
        if base not in ultimos or v > ultimos[base][0]:
            ultimos[base] = (v, f)
    natural = lambda b: [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", b)]
    return [ultimos[b][1] for b in sorted(ultimos, key=natural)]


def main():
    if len(sys.argv) > 2 and sys.argv[1] == "--lista-md":
        for f in capitulos_md(sys.argv[2]):
            print(f)
        return
    lista = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/awos-caps-list.txt")
    salida = Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/awos-manuscript.md")
    rutas = [l.strip() for l in lista.read_text(encoding="utf-8").splitlines() if l.strip()]
    partes, avisos = [], []
    for r in rutas:
        p = Path(r)
        if not p.exists():
            avisos.append(f"⚠️ No encuentro {r}")
            continue
        if p.suffix.lower() == ".docx":
            try:
                md, av = a_markdown(leer_docx(p), p.name)
            except (zipfile.BadZipFile, KeyError, ET.ParseError) as e:
                avisos.append(f"✗ No he podido leer {p.name}: {e}")
                continue
            partes.append(md)
            avisos.extend(av)
        elif p.suffix.lower() == ".md":
            partes.append(p.read_text(encoding="utf-8").strip())
    texto = "\n\n".join(partes) + "\n"
    salida.write_text(texto, encoding="utf-8")
    n = sum(1 for l in texto.splitlines() if l.startswith("# "))
    for a in avisos:
        print(a)
    print(f"✓ {n} capítulo(s) o secciones que abren página · {len(texto.split())} palabras")


if __name__ == "__main__":
    main()
