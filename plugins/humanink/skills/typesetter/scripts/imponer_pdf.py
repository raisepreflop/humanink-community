#!/usr/bin/env python3
"""Hace el PDF de imprenta de un HTML de md2book-html.py y comprueba la imposición.

Uso:  imponer_pdf.py <libro.html> <libro.pdf> [--motor auto|weasyprint|prince|chrome]
                     [--weasyprint RUTA] [--chrome RUTA]

Por qué existe: el CSS pide cada arranque en página impar, pero Chrome no lo cumple (abre
capítulos en par) y no siempre hay WeasyPrint instalado. Así que no nos fiamos del motor:

 1. Pinta una prueba con una marca invisible en cada arranque y mira en qué página cae cada una.
 2. Donde un arranque cae en par, mete delante una blanca (sin folio ni cornisa). Después de un
    salto de página forzado el texto no se recoloca, así que lo de detrás solo se corre una
    página: el cálculo es exacto. Se repinta para confirmarlo (hasta 4 vueltas).
 3. Si el total sale impar, una blanca al final: un libro siempre tiene páginas pares.
 4. Rellena los números del índice con las páginas de verdad.
 5. Pinta el PDF bueno, sin marcas, y comprueba que es idéntico a la última prueba.
 6. Revisa: preliminares en 1-3 y la 4 en blanco, ningún arranque en par, preliminares sin
    folio, arranques con solo el folio al pie, blancas de verdad vacías.
 7. Da las páginas y el lomo (papel crema y blanco).

El HTML se queda con las blancas y los números del índice puestos, igual que el PDF.
Salida: 0 todo bien · 1 el PDF está pero alguna comprobación falla · 2 no se ha podido hacer.
"""
import argparse
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")

LOMO_CREMA = 0.0635   # mm por página (KDP, papel crema)
LOMO_BLANCO = 0.0572  # mm por página (KDP, papel blanco)

SENAL = re.compile(r'<!--impar:(\d+)-->')
MARCA_HTML = re.compile(r'<span class="marca">QQA\d{3}QQ</span>')
BLANCA_HTML = '<div class="blanca"></div>'
BLANCA_RE = re.compile(r'<div class="blanca"></div>\s*')
MARCA_PDF = re.compile(r'QQA(\d{3})QQ')
PAG_INDICE = re.compile(r'(<span class="pag" data-ref="(a-\d+)">)[^<]*(</span>)')


# ─── Motores ────────────────────────────────────────────────────
def _entorno():
    env = dict(os.environ)
    if sys.platform == "darwin" and not env.get("DYLD_FALLBACK_LIBRARY_PATH"):
        # WeasyPrint instalado con pip no encuentra las librerías de Homebrew sin esto.
        env["DYLD_FALLBACK_LIBRARY_PATH"] = "/opt/homebrew/lib:/usr/local/lib:/usr/lib"
    return env


def buscar_chrome(ruta=None):
    candidatos = [ruta, os.environ.get("HI_CHROME")]
    for nombre in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "chrome", "msedge"):
        candidatos.append(shutil.which(nombre))
    candidatos += [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for c in candidatos:
        if c and Path(c).exists():
            return c
    return None


def buscar_weasyprint(ruta=None):
    for c in (ruta, os.environ.get("HI_WEASYPRINT"), shutil.which("weasyprint")):
        if c and Path(c).exists():
            return [c]
    try:
        import importlib.util
        if importlib.util.find_spec("weasyprint"):
            return [sys.executable, "-m", "weasyprint"]
    except Exception:
        pass
    return None


def elegir_motor(motor="auto", weasyprint=None, chrome=None):
    """(nombre, función que pinta html→pdf) o (None, None)."""
    if motor in ("auto", "weasyprint"):
        wp = buscar_weasyprint(weasyprint)
        if wp:
            return "weasyprint", lambda h, p: _correr(wp + [str(h), str(p)], env=_entorno())
        if motor == "weasyprint":
            return None, None
    if motor in ("auto", "prince"):
        pr = shutil.which("prince")
        if pr:
            return "prince", lambda h, p: _correr([pr, str(h), "-o", str(p)])
        if motor == "prince":
            return None, None
    if motor in ("auto", "chrome"):
        ch = buscar_chrome(chrome)
        if ch:
            return "chrome", lambda h, p: _chrome(ch, h, p)
    return None, None


def _correr(orden, timeout=600, env=None):
    """Lanza el motor y espera. Si pasa del tope, lo cierra CON SUS HIJOS (Chrome abre varios
    procesos y, si solo se mata el primero, los demás se quedan vivos y la espera no acaba nunca)
    y devuelve un fallo en vez de reventar."""
    kw = dict(stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8",
              errors="replace", env=env)
    if os.name == "nt":
        kw["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kw["start_new_session"] = True
    try:
        proc = subprocess.Popen(orden, **kw)
    except OSError as e:
        return False, f"no he podido abrir {Path(orden[0]).name}: {e}"
    try:
        _, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _matar(proc)
        try:
            proc.communicate(timeout=10)
        except Exception:
            pass
        return False, f"{Path(orden[0]).name} se ha quedado parado más de {timeout} s y lo he cerrado"
    return proc.returncode == 0, (err or "")[-600:]


def _matar(proc):
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                           capture_output=True, timeout=30)
        else:
            import signal
            os.killpg(proc.pid, signal.SIGKILL)
    except Exception:
        pass
    try:
        proc.kill()
    except Exception:
        pass


def _chrome(ch, html, pdf, timeout=180, intentos=2):
    """Chrome tarda muy distinto según la máquina (de 3 s a un minuto la primera vez). Tope de
    3 minutos por vuelta y un segundo intento, cada uno con un perfil limpio.

    --use-mock-keychain: en Mac, Chrome pide al llavero la clave de sus cookies. Si la carpeta de
    usuario no tiene llavero (una cuenta nueva, o la carpeta falsa de las pruebas), se queda
    esperando una respuesta que no llega: de 10 s a colgarse del todo. El perfil es de usar y tirar,
    así que no hace falta llavero. En Windows y Linux Chrome ignora la opción."""
    err = ""
    for _ in range(intentos):
        Path(pdf).unlink(missing_ok=True)
        with tempfile.TemporaryDirectory() as perfil:
            orden = [ch, "--headless", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                     "--use-mock-keychain",
                     f"--user-data-dir={perfil}", "--no-pdf-header-footer", "--virtual-time-budget=15000",
                     f"--print-to-pdf={pdf}", Path(html).resolve().as_uri()]
            ok, err = _correr(orden, timeout=timeout)
        if ok and Path(pdf).exists() and Path(pdf).stat().st_size > 0:
            return True, err
    return False, err


# ─── Leer el PDF ────────────────────────────────────────────────
def paginas(pdf, layout=False):
    """Texto de cada página (lista; la 1 es [0])."""
    if shutil.which("pdftotext"):
        orden = ["pdftotext"] + (["-layout"] if layout else []) + [str(pdf), "-"]
        r = subprocess.run(orden, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        if r.returncode == 0:
            pags = r.stdout.split("\f")
            if pags and not pags[-1].strip():
                pags = pags[:-1]
            return pags
    try:
        try:
            from pypdf import PdfReader
        except ImportError:
            from PyPDF2 import PdfReader
        return [(pg.extract_text() or "") for pg in PdfReader(str(pdf)).pages]
    except Exception:
        raise SystemExit("✗ Para comprobar las páginas hace falta pdftotext (brew install poppler) o pypdf.")


def posiciones(pags):
    """{n: página} de la primera vez que sale la marca de cada arranque."""
    pos = {}
    for i, t in enumerate(pags, 1):
        for m in MARCA_PDF.finditer(re.sub(r"\s+", "", t)):
            pos.setdefault(int(m.group(1)), i)
    return pos


def normalizado(t):
    """Lo que lleva la página, sin espacios ni marcas y SIN ORDEN: las letras, ordenadas.
    El orden en que pdftotext lee los bloques cambia con la marca invisible (en un índice
    corto leía «Primavera» antes que «Índice» en la prueba y al revés en el bueno), y eso no es
    una diferencia. Si la letra cambia y el texto se recoloca, cambia lo que cae en cada página."""
    return "".join(sorted(re.sub(r"\s+", "", MARCA_PDF.sub("", re.sub(r"\s+", "", t)))))


# ─── El plan (funciones puras, con pruebas) ─────────────────────
def planear(pos, blancas):
    """Con las páginas de cada arranque YA pintado (con las blancas actuales), qué blancas
    hay que tener. Recorre en orden con el corrimiento acumulado: un arranque en par gana una
    blanca delante o, si ya tenía una, la pierde. Devuelve el conjunto nuevo."""
    nuevas = set(blancas)
    corr = 0
    for n in sorted(pos):
        if (pos[n] + corr) % 2 == 0:
            if n in nuevas:
                nuevas.discard(n); corr -= 1
            else:
                nuevas.add(n); corr += 1
    return nuevas


def solo_pie(texto, num, titulo=""):
    """¿La página no tiene más que el pie (folio o cornisa)?"""
    lineas = [l.strip() for l in texto.splitlines() if l.strip()]
    if not lineas or len(lineas) > 1:
        return False
    l = lineas[0]
    return bool(re.fullmatch(r"\d{1,4}", l)) or str(num) in l.split() or (titulo and titulo in l)


def pie(texto):
    lineas = [l.strip() for l in texto.splitlines() if l.strip()]
    return lineas[-1] if lineas else ""


def comprobar(pags, pos, tipos, titulo="", con_folio=True):
    """Lista de problemas. pags: texto (-layout) por página; pos: {n: página};
    tipos: {n: 'preliminar' | 'arranque'} (portada, dedicatoria, epígrafe = preliminar)."""
    mal = []
    total = len(pags)
    if total % 2:
        mal.append(f"el total de páginas ({total}) es impar")
    for n, p in sorted(pos.items()):
        if p % 2 == 0:
            mal.append(f"un arranque cae en la página {p}, que es par")
    primer_texto = min((p for n, p in pos.items() if tipos.get(n) == "arranque"), default=None)
    if titulo and total >= 4:
        if not pags[0].strip():
            mal.append("la página 1 (portadilla) está vacía")
        if not pags[1].strip():
            mal.append("la página 2 (créditos) está vacía")
        if pags[3].strip():
            mal.append("la página 4 debería ir en blanco")
    # Preliminares sin folio
    hasta = (primer_texto or 1) - 1
    for i in range(1, hasta + 1):
        if re.search(r"(^|\n)\s*%d\s*(\n|$)" % i, pags[i - 1]):
            mal.append(f"la página {i} (preliminares) lleva folio")
    # Blancas de verdad vacías (de los preliminares ya se ha mirado el folio: la portadilla
    # solo lleva el título y no es una blanca con cornisa)
    for i, t in enumerate(pags, 1):
        if i > hasta and solo_pie(t, i, titulo):
            mal.append(f"la página {i} está en blanco pero lleva folio o cornisa")
    # Arranques: solo el folio al pie
    if con_folio:
        for n, p in sorted(pos.items()):
            if tipos.get(n) != "arranque" or p > total:
                continue
            ult = pie(pags[p - 1])
            if ult != str(p):
                mal.append(f"el arranque de la página {p} no acaba en su folio solo (pie: «{ult[:40]}»)")
    return mal


# ─── El HTML ────────────────────────────────────────────────────
def limpiar(html):
    return MARCA_HTML.sub("", BLANCA_RE.sub("", html))


def tipos_de(html):
    """{n: 'preliminar' | 'arranque'} según la clase del elemento de cada señal."""
    tipos = {}
    for m in re.finditer(r'<!--impar:(\d+)-->\s*<(\w+)[^>]*class="impar ([^"]*)"', html):
        clase = m.group(3)
        tipos[int(m.group(1))] = "arranque" if ("capitulo" in clase or "indice" in clase) else "preliminar"
    return tipos


def ids_de(html):
    """{'a-3': n}"""
    return {m.group(2): int(m.group(1)) for m in
            re.finditer(r'<!--impar:(\d+)-->\s*<\w+[^>]*id="([^"]+)"', html)}


def montar(html, blancas, numeros, marcas, blanca_final):
    """El HTML con las blancas delante de los arranques de `blancas`, marcas si se piden y los
    números del índice ({'a-3': '27'})."""
    def senal(m):
        n = int(m.group(1))
        return (BLANCA_HTML + "\n" if n in blancas else "") + m.group(0)
    h = SENAL.sub(senal, html)
    if marcas:
        h = re.sub(r'(<!--impar:(\d+)-->\s*<\w+[^>]*data-impar="\2"[^>]*>)',
                   lambda m: m.group(1) + f'<span class="marca">QQA{int(m.group(2)):03d}QQ</span>', h)
    h = PAG_INDICE.sub(lambda m: m.group(1) + numeros.get(m.group(2), "000") + m.group(3), h)
    if blanca_final:
        h = h.replace("</body>", BLANCA_HTML + "\n</body>", 1)
    return h


# ─── Todo junto ─────────────────────────────────────────────────
def imponer(html_path, pdf_path, motor="auto", weasyprint=None, chrome=None, titulo=""):
    nombre, pintar = elegir_motor(motor, weasyprint, chrome)
    if not pintar:
        return {"ok": False, "error": "no hay ningún programa para hacer el PDF (WeasyPrint, Prince o Chrome)"}
    html_path, pdf_path = Path(html_path), Path(pdf_path)
    base = limpiar(html_path.read_text(encoding="utf-8"))
    tipos, ids = tipos_de(base), ids_de(base)
    if 'class="portadilla"' not in base:
        titulo = ""   # sin título no hay portadilla ni créditos: no se miran las páginas 1-4
    elif not titulo:
        m = re.search(r"<title>(.*?)</title>", base, re.S)
        titulo = html_lib.unescape(m.group(1).strip()) if m else ""
    tmp = Path(tempfile.mkdtemp(prefix="hi-imponer-"))
    blancas, numeros, final_par = set(), {}, False
    ultima = None
    try:
        for vuelta in range(1, 6):
            prueba = tmp / f"prueba-{vuelta}.html"
            prueba.write_text(montar(base, blancas, numeros, True, final_par), encoding="utf-8")
            ok, err = pintar(prueba, tmp / f"prueba-{vuelta}.pdf")
            if not ok:
                return {"ok": False, "motor": nombre, "error": f"el programa del PDF ha fallado: {err.strip()[-300:]}"}
            pags = paginas(tmp / f"prueba-{vuelta}.pdf")
            pos = posiciones(pags)
            faltan = sorted(set(tipos) - set(pos))
            if faltan:
                return {"ok": False, "motor": nombre,
                        "error": f"no encuentro en el PDF {len(faltan)} arranque(s) (marcas {faltan[:5]})"}
            nuevas = planear(pos, blancas)
            nums = {ref: str(pos[n]) for ref, n in ids.items() if n in pos}
            total_par = (len(pags) % 2 == 0)
            if nuevas == blancas and nums == numeros and total_par:
                ultima = (pags, pos)
                break
            if nuevas != blancas:
                blancas = nuevas
            else:
                numeros = nums
                if not total_par:
                    final_par = not final_par
        if ultima is None:
            return {"ok": False, "motor": nombre, "error": "la imposición no se estabiliza tras 5 vueltas"}

        # El bueno, sin marcas
        bueno = montar(base, blancas, numeros, False, final_par)
        html_path.write_text(bueno, encoding="utf-8")
        ok, err = pintar(html_path, pdf_path)
        if not ok:
            return {"ok": False, "motor": nombre, "error": f"el programa del PDF ha fallado: {err.strip()[-300:]}"}
        pags_final = paginas(pdf_path)
        pags_prueba, pos = ultima
        problemas = []
        if len(pags_final) != len(pags_prueba) or any(
                normalizado(a) != normalizado(b) for a, b in zip(pags_final, pags_prueba)):
            problemas.append("el PDF final no ha salido igual que la prueba (¿ha cambiado la letra entre una y otra?)")
        lay = paginas(pdf_path, layout=True)
        con_folio = any(re.fullmatch(r"\d{1,4}", pie(t)) for t in lay)
        if not con_folio:
            problemas.append(f"{nombre} no ha puesto los folios (números de página)")
        problemas += comprobar(lay, pos, tipos, titulo, con_folio)
        total = len(pags_final)
        return {
            "ok": not problemas, "motor": nombre, "paginas": total,
            "blancas_añadidas": len(blancas) + (1 if final_par else 0),
            "arranques": len([n for n in tipos if tipos[n] == "arranque"]),
            "lomo_crema_mm": round(total * LOMO_CREMA, 1), "lomo_blanco_mm": round(total * LOMO_BLANCO, 1),
            "problemas": problemas, "pdf": str(pdf_path), "html": str(html_path),
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def informe(r):
    if not r.get("paginas"):
        print(f"✗ No he podido hacer el PDF: {r.get('error')}")
        return
    print(f"✓ PDF de imprenta ({r['motor']}): {r['pdf']}")
    print(f"  {r['paginas']} páginas · {r['arranques']} arranques, todos en impar"
          if not any("par" in p and "arranque" in p for p in r["problemas"]) else
          f"  {r['paginas']} páginas · {r['arranques']} arranques")
    if r["blancas_añadidas"]:
        print(f"  {r['blancas_añadidas']} blanca(s) metidas para que cada capítulo abra en página derecha")
    print(f"  Lomo: {r['lomo_crema_mm']} mm en papel crema · {r['lomo_blanco_mm']} mm en papel blanco"
          f" (con estas {r['paginas']} páginas, no con las del manuscrito)")
    if r["paginas"] < 80:
        print("  Con menos de 80 páginas, KDP no deja poner texto en el lomo.")
    if r["motor"] == "chrome":
        print("  Hecho con Chrome: en las páginas impares no sale el título del capítulo al pie.\n"
              "  Para tenerlo, instala WeasyPrint (en Mac, brew install weasyprint; en Windows,\n"
              "  pip install weasyprint) y vuelve a maquetar.")
    if r["problemas"]:
        print("✗ Comprobaciones que fallan:")
        for p in r["problemas"]:
            print(f"  · {p}")
    else:
        print("✓ Imposición comprobada: preliminares en su sitio, la 4 en blanco, arranques en impar"
              " con su folio, blancas vacías.")


def main():
    ap = argparse.ArgumentParser(description="PDF de imprenta con los arranques en impar, comprobado.")
    ap.add_argument("html")
    ap.add_argument("pdf")
    ap.add_argument("--motor", default="auto", choices=["auto", "weasyprint", "prince", "chrome"])
    ap.add_argument("--weasyprint", default=None, help="ruta del programa weasyprint")
    ap.add_argument("--chrome", default=None, help="ruta de Chrome o Chromium")
    ap.add_argument("--json", action="store_true", help="el resultado en JSON")
    a = ap.parse_args()
    r = imponer(a.html, a.pdf, a.motor, a.weasyprint, a.chrome)
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        informe(r)
    sys.exit(0 if r.get("ok") else (1 if r.get("paginas") else 2))


if __name__ == "__main__":
    main()
