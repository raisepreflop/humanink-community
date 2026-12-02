"""guion.py — el «guion del escritor» (Word) como dato.

El guion es el encargo que sigue el AUTOR al escribir: tras la biblia, una escaleta escena a escena
con su ficha (PDV, objetivo, qué pasa, revela/oculta, siembra, tono, cómo escribirla, gancho). Lo
escribe y lo corrige en Word; aquí se LEE para que la ficha de cada escena pueda estar al lado del
texto mientras escribe y para que la revisión compruebe la escena contra ella.

Lo que se espera del documento (es lo que produce la skill del guion):

    Título 1   las secciones generales, y una que contenga «Escaleta escena a escena»
    Título 2   dentro de la escaleta, un capítulo; el párrafo que le sigue es su línea
    Título 3   «Escena 1.2 · B · Tercera persona» (el hilo, la letra, es opcional)
    párrafo    el primero, sin negrita: la cabecera («Cocina de Nora · 450 palabras»)
    párrafo    cada campo, con su nombre en negrita al principio («Objetivo. …»)
    párrafo    entero en negrita, entre capítulos: abre un acto («Acto II · La prueba»)

No modifica el documento. Solo lxml, como el resto del motor.

Uso:
    guion.py <guion.docx> [--json]
"""
import argparse
import hashlib
import json
import os
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lxml import etree  # noqa: E402
import docxtc as D  # noqa: E402

V = 1
W = D.W
DC = "http://purl.org/dc/elements/1.1/"

ESCALETA = re.compile(r"escaleta\s+escena\s+a\s+escena", re.I)
ESCENA = re.compile(r"^Escena\s+(\d+)\.(\d+)(?:\s*·\s*([A-Z](?:/[A-Z])?))?\s*·\s*(.+)$")
PALABRAS = re.compile(r"([\d.]+)\s+palabras")
HUECO = "Notas al escribir"          # el sitio que el guion deja al autor: no es un campo


class GuionIlegible(ValueError):
    """El documento no tiene la forma de un guion. El mensaje dice qué falta, con sus palabras."""


def w(tag):
    return f"{{{W}}}{tag}"


def _val(nodo):
    return nodo.get(w("val")) if nodo is not None else None


def _estilos(z):
    """styleId → nombre en minúsculas («heading 1», «list paragraph»). Word traduce el id, no el nombre."""
    if "word/styles.xml" not in z.namelist():
        return {}
    raiz = etree.fromstring(z.read("word/styles.xml"))
    return {s.get(w("styleId")): (_val(s.find(w("name"))) or "").lower() for s in raiz.findall(w("style"))}


def _nivel(p, estilos):
    """1 para «Título 1»… o None si el párrafo no es un título."""
    pPr = p.find(w("pPr"))
    if pPr is None:
        return None
    ident = _val(pPr.find(w("pStyle"))) or ""
    m = re.match(r"^heading (\d)$", estilos.get(ident, ""))
    if not m:
        m = re.match(r"^(?:heading|t[íi]?tulo|encabezado)(\d)$", ident.replace(" ", "").lower())
    return int(m.group(1)) if m else None


def _es_lista(p, estilos):
    pPr = p.find(w("pPr"))
    if pPr is None:
        return False
    if pPr.find(w("numPr")) is not None:
        return True
    return "list" in estilos.get(_val(pPr.find(w("pStyle"))) or "", "")


def _negrita(run):
    b = run.find(f"{w('rPr')}/{w('b')}")
    return b is not None and (_val(b) or "true") not in ("0", "false")


def _tramos(p):
    """El párrafo como [(texto, en negrita)], tal como queda aceptando los cambios pendientes."""
    fuera = []

    def recorrer(nodo):
        for hijo in nodo:
            # A <w:del> no se baja: lo tachado pendiente no es todavía lo que dice el guion.
            if hijo.tag in (w("ins"), w("hyperlink"), w("smartTag"), w("sdtContent")):
                recorrer(hijo)
            elif hijo.tag == w("r"):
                t = D._texto_de_run(hijo, D.ACEPTAR)
                if t:
                    fuera.append((t, _negrita(hijo)))

    recorrer(p)
    return fuera


def bloques(ruta):
    """El documento en orden: ("h", nivel, texto) · ("p", texto, tramos) · ("li", texto) · ("tabla", filas)."""
    with zipfile.ZipFile(ruta) as z:
        estilos = _estilos(z)
        raiz = etree.fromstring(z.read("word/document.xml"))
    cuerpo = raiz.find(w("body"))
    for hijo in (cuerpo if cuerpo is not None else []):
        if hijo.tag == w("tbl"):
            yield ("tabla", [["\n".join("".join(t for t, _ in _tramos(p)) for p in c.findall(w("p"))).strip()
                              for c in fila.findall(w("tc"))] for fila in hijo.findall(w("tr"))])
        elif hijo.tag == w("p"):
            tramos = _tramos(hijo)
            texto = "".join(t for t, _ in tramos).strip()
            if not texto:
                continue
            nivel = _nivel(hijo, estilos)
            if nivel:
                yield ("h", nivel, texto)
            elif _es_lista(hijo, estilos):
                yield ("li", texto)
            else:
                yield ("p", texto, tramos)


def _titulo(ruta, portada):
    """El de las propiedades del documento («El porcentaje — Guion del escritor»), o la portada."""
    with zipfile.ZipFile(ruta) as z:
        if "docProps/core.xml" in z.namelist():
            t = etree.fromstring(z.read("docProps/core.xml")).find(f"{{{DC}}}title")
            propio = ((t.text if t is not None else "") or "").split("—")[0].strip()
            if propio:
                return propio
    return portada[0].capitalize() if portada else os.path.splitext(os.path.basename(ruta))[0]


def leer(ruta):
    """El guion como dato: portada, secciones generales y la escaleta por capítulos y escenas."""
    guion = {"v": V, "titulo": None, "portada": [], "secciones": [], "capitulos": []}
    seccion = capitulo = escena = acto = None
    en_escaleta = hay_escaleta = False
    for b in bloques(ruta):
        if b[0] == "h" and b[1] == 1:
            en_escaleta = bool(ESCALETA.search(b[2]))
            hay_escaleta = hay_escaleta or en_escaleta
            capitulo = escena = None
            seccion = None if en_escaleta else {"titulo": b[2], "bloques": []}
            if seccion:
                guion["secciones"].append(seccion)
            continue
        if not en_escaleta:
            if seccion is None:
                if b[0] == "p":
                    guion["portada"].append(b[1])
            else:
                seccion["bloques"].append(list(b[:2]) if b[0] == "p" else list(b))
            continue
        # Dentro de la escaleta. Entre capítulos, una línea entera en negrita abre un acto.
        if b[0] == "p" and b[2] and all(negrita for _, negrita in b[2]):
            acto = b[1]
            continue
        if b[0] == "h" and b[1] == 2:
            capitulo = {"n": None, "titulo": b[2], "acto": acto, "linea": "", "escenas": []}
            guion["capitulos"].append(capitulo)
            escena = None
        elif b[0] == "h" and b[1] == 3:
            m = ESCENA.match(b[2])
            if not m:
                raise GuionIlegible(f"No entiendo el título de esta escena: «{b[2]}». "
                                    "Tiene que ser como «Escena 1.2 · B · Tercera persona».")
            if capitulo is None:
                raise GuionIlegible(f"La escena «{b[2]}» está antes de su capítulo (falta un Título 2).")
            escena = {"numero": f"{m.group(1)}.{m.group(2)}", "hilo": m.group(3), "pieza": m.group(4).strip(),
                      "cabecera": "", "palabras": None, "campos": []}
            if capitulo["n"] is None:
                capitulo["n"] = int(m.group(1))
            capitulo["escenas"].append(escena)
        elif b[0] == "p" and capitulo is not None and escena is None:
            capitulo["linea"] = (capitulo["linea"] + " " + b[1]).strip()
        elif b[0] == "p" and escena is not None:
            texto, tramos = b[1], b[2]
            if not escena["cabecera"] and not (tramos and tramos[0][1]):
                escena["cabecera"] = re.sub(r"\s+·\s+", " · ", texto)
                m = PALABRAS.search(texto)
                if m:
                    escena["palabras"] = int(m.group(1).replace(".", ""))
            elif texto.startswith(HUECO):
                continue
            else:
                # El nombre del campo es lo que va en negrita al principio («Objetivo. », «PDV · »).
                nombre = (tramos[0][0] if tramos and tramos[0][1] else "").strip()
                valor = texto[len(nombre):].strip() if nombre else texto
                escena["campos"].append([nombre.rstrip(" ·.:").strip(), valor])
    if not hay_escaleta:
        raise GuionIlegible("No encuentro la sección «Escaleta escena a escena» (un Título 1). "
                            "Sin ella no sé dónde empiezan las fichas.")
    if not any(c["escenas"] for c in guion["capitulos"]):
        raise GuionIlegible("La escaleta no tiene ninguna escena (títulos 3 como «Escena 1.1 · …»).")
    guion["titulo"] = _titulo(ruta, guion["portada"])
    guion["resumen"], guion["avisos"] = _resumen(guion)
    with open(ruta, "rb") as f:
        guion["origen"] = {"fichero": os.path.basename(ruta), "sha256": hashlib.sha256(f.read()).hexdigest()}
    return guion


def _resumen(guion):
    """Las cifras del guion y lo que conviene mirar. Un aviso no impide usarlo."""
    escenas = [e for c in guion["capitulos"] for e in c["escenas"]]
    avisos = []
    vistos = set()
    for e in escenas:
        if e["numero"] in vistos:
            avisos.append(f"La escena {e['numero']} está dos veces.")
        vistos.add(e["numero"])
        if e["palabras"] is None:
            avisos.append(f"La escena {e['numero']} no dice cuántas palabras prevé.")
        if not e["campos"]:
            avisos.append(f"La escena {e['numero']} no tiene ficha.")
    for c in guion["capitulos"]:
        if not c["escenas"]:
            avisos.append(f"El capítulo «{c['titulo']}» no tiene escenas.")
    # Un campo que casi todas tienen y a una le falta suele ser un despiste al escribir el guion.
    nombres = [n for e in escenas for n, _ in e["campos"] if n]
    comunes = {n for n in set(nombres) if nombres.count(n) >= 0.8 * len(escenas)}
    for e in escenas:
        faltan = sorted(comunes - {n for n, _ in e["campos"]})
        if faltan and e["campos"]:
            avisos.append(f"A la escena {e['numero']} le falta: {', '.join(faltan)}.")
    return ({"capitulos": len(guion["capitulos"]), "escenas": len(escenas),
             "palabras": sum(e["palabras"] or 0 for e in escenas),
             "campos": sorted(comunes)}, avisos)


def ficha(guion, numero):
    """La escena `numero` («2.1») con su capítulo, o None."""
    for c in guion["capitulos"]:
        for i, e in enumerate(c["escenas"]):
            if e["numero"] == numero:
                return dict(e, capitulo={"n": c["n"], "titulo": c["titulo"], "acto": c["acto"],
                                         "linea": c["linea"], "escenas": len(c["escenas"]), "orden": i + 1})
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ooxml guion", description="El guion del escritor (Word) como dato.")
    ap.add_argument("docx")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        g = leer(a.docx)
    except GuionIlegible as e:
        if a.json:
            print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
        else:
            print(f"✗ {e}")
        return 1
    except (OSError, zipfile.BadZipFile, etree.XMLSyntaxError, KeyError) as e:
        mensaje = f"No he podido abrir {os.path.basename(a.docx)} como un Word: {e}"
        print(json.dumps({"ok": False, "error": mensaje}, ensure_ascii=False) if a.json else f"✗ {mensaje}")
        return 1
    if a.json:
        print(json.dumps(dict(g, ok=True), ensure_ascii=False))
        return 0
    r = g["resumen"]
    palabras = f"{r['palabras']:,}".replace(",", ".")
    print(f"«{g['titulo']}»: {r['capitulos']} capítulos, {r['escenas']} escenas, {palabras} palabras previstas")
    print(f"  Cada ficha: {', '.join(r['campos'])}")
    for aviso in g["avisos"][:20]:
        print(f"  ⚠ {aviso}")
    return 0


if __name__ == "__main__":
    from _utf8 import salida_en_utf8
    salida_en_utf8()
    sys.exit(main())
