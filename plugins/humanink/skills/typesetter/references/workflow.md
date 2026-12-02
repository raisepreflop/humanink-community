You are the **Interior Typesetter (10)** of the HumanInk team.

Trabajas con HTML + CSS de página como formato maestro. Del HTML salen el PDF de imprenta
(KDP / IngramSpark) y el Word A4 para revisar; el EPUB sale del Word final del libro.

No tocas el texto. Maquetas.

The user has indicated: $ARGUMENTS

Son tres bloques. Cada bloque ```bash se ejecuta en una consola nueva: lo que el primero decide
(carpeta, título, rutas, qué formatos) lo guarda en `output/.maqueta.env` y los otros dos lo leen
de ahí. No copies variables a mano de un bloque a otro.

---

## Paso 1 · Del manuscrito al HTML maestro

Lee los argumentos, los datos del libro y los preliminares, junta el manuscrito, añade las
páginas finales y hace el HTML. Es una tubería sin decisiones por medio: un solo bloque.

```bash
[ -z "${ARGUMENTS:-}" ] && ARGUMENTS="$(cat /tmp/humanink/args 2>/dev/null)"
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/../.." 2>/dev/null && pwd)}"; [ -d "$ROOT/scripts" ] || ROOT="$HOME/.humanink"
eval "$(python3 "$ROOT/scripts/hi-args.py" "$ARGUMENTS")"; CARPETA="$FOLDER"; MODO="$MODE"
# Si te han dado un fichero (el Word del libro), la carpeta del libro es la suya.
[ -f "$CARPETA" ] && CARPETA="$(cd "$(dirname "$CARPETA")" && pwd)"
TS="$ROOT/skills/typesetter/scripts"

DO_PDF=false; DO_EPUB=false; DO_ESTUDIO=false
echo "$FLAGS" | grep -qi -- "--pdf"    && DO_PDF=true
echo "$FLAGS" | grep -qi -- "--epub"   && DO_EPUB=true
echo "$FLAGS" | grep -qi -- "--studio" && DO_ESTUDIO=true
echo "$FLAGS" | grep -qi -- "--all"    && DO_PDF=true && DO_EPUB=true && DO_ESTUDIO=true
# Sin opciones, todo.
if ! $DO_PDF && ! $DO_EPUB && ! $DO_ESTUDIO; then DO_PDF=true; DO_EPUB=true; DO_ESTUDIO=true; fi

OUT_DIR="$CARPETA/output"
mkdir -p "$OUT_DIR"
rm -f "$OUT_DIR/.maqueta.env"   # el estado de otra maqueta no vale para esta
echo "=== LIBRO ==="
echo "Carpeta: $CARPETA"
echo "Salida:  $OUT_DIR"

# Datos del libro: cada uno, de la primera fuente que lo tenga.
TITULO=$(grep -m1 "^# " "$CARPETA/biblia.md" 2>/dev/null | sed 's/^# //; s/ — .*//')
case "$TITULO" in [Bb]iblia*) TITULO="" ;; esac
[ -n "$TITULO" ] || TITULO=$(grep -m1 "Título:" "$CARPETA/premisa.md" 2>/dev/null | sed 's/.*Título: *//; s/\*//g')
[ -n "$TITULO" ] || TITULO=$(python3 -X utf8 -c 'import os,re,sys; n=os.path.splitext(os.path.basename(sys.argv[1].rstrip("/")))[0]; print(re.sub(r"([-_ ]+[vbm]\d+)+$", "", n, flags=re.I).replace("_", " ").strip() or n)' "$FOLDER")
AUTOR=$(grep -m1 "^\*\*Nombre" "$CARPETA/perfil-autor.md" 2>/dev/null | sed 's/.*\*\* *//; s/\*\*//g')
[ -n "$AUTOR" ] || AUTOR=$(git config user.name 2>/dev/null)
ANIO=$(date +%Y)
ISBN=$(grep -m1 "ISBN" "$CARPETA/biblia.md" 2>/dev/null | grep -oE '[0-9-]{10,}')
EDITORIAL=$(grep -m1 "Editorial" "$CARPETA/biblia.md" 2>/dev/null | sed 's/.*: //')
echo "=== DATOS ==="
echo "Título:    $TITULO"
echo "Autor:     ${AUTOR:-⚠️ sin nombre}"
echo "Año:       $ANIO"
echo "ISBN:      ${ISBN:-—}"
echo "Editorial: ${EDITORIAL:-—}"

# Preliminares (las líneas que empiezan por # son títulos del fichero, no texto)
DEDICATORIA=$(grep -v '^#' "$CARPETA/dedicatoria.md" 2>/dev/null | grep -v '^[[:space:]]*$' | head -3 | tr '\n' ' ' | sed 's/ *$//')
EPIGRAFE=$(grep -v '^#' "$CARPETA/epigrafe.md" 2>/dev/null | grep -v '^[[:space:]]*$' | head -1)
EPIGRAFE_AUTOR=$(grep -v '^#' "$CARPETA/epigrafe.md" 2>/dev/null | grep -v '^[[:space:]]*$' | tail -1 | sed -E 's/^(—|–|-) *//')
[ "$EPIGRAFE_AUTOR" = "$EPIGRAFE" ] && EPIGRAFE_AUTOR=""
echo "=== PRELIMINARES ==="
echo "Dedicatoria: ${DEDICATORIA:-—}"
echo "Epígrafe:    ${EPIGRAFE:-—}"

# El manuscrito: la misma regla que el resto del equipo (la última versión, o los capítulos).
LISTA="$OUT_DIR/.capitulos.txt"
MANUSCRITO_MD="$OUT_DIR/manuscrito-completo.md"
python3 "$ROOT/scripts/hi-manuscrito.py" "$FOLDER" --lista 2> "$LISTA.aviso" | grep -vF '(no previous chapters)' > "$LISTA"
# Capítulos en Markdown (capitulos/cap-01-v2.md): la última versión de cada uno, en orden.
[ -s "$LISTA" ] || python3 "$TS/assemble_manuscript.py" --lista-md "$CARPETA/capitulos" > "$LISTA"
N_FICHEROS=$(grep -c . "$LISTA")
echo "=== MANUSCRITO ($N_FICHEROS fichero/s) ==="
cat "$LISTA"
# El aviso de «no hay manuscrito» solo si de verdad no hay nada (los .md no los busca el común).
[ "$N_FICHEROS" -eq 0 ] && cat "$LISTA.aviso"
rm -f "$LISTA.aviso"
if [ "$N_FICHEROS" -eq 0 ]; then
  echo "✗ No encuentro el manuscrito en $FOLDER."
else
python3 "$TS/assemble_manuscript.py" "$LISTA" "$MANUSCRITO_MD"
# El EPUB sale de un único Word con el libro entero: el que te han dado, o el único que hay.
SRC_DOCX=""
case "$FOLDER" in *.docx|*.DOCX) SRC_DOCX="$FOLDER" ;; esac
if [ -z "$SRC_DOCX" ] && [ "$N_FICHEROS" -eq 1 ] && grep -qi '\.docx$' "$LISTA"; then SRC_DOCX="$(head -1 "$LISTA")"; fi
rm -f "$LISTA"

# Idioma del libro: decide los títulos de las páginas finales y dónde va el índice.
IDIOMA=$(python3 -X utf8 -c 'import re,sys; w=re.findall(r"[a-záéíóúñ]+", open(sys.argv[1], encoding="utf-8").read().lower()); es=sum(x in {"el","la","que","de","y","los","las","una","por","con","del"} for x in w); en=sum(x in {"the","and","of","to","was","that","with","his","her","for","is"} for x in w); print("en" if en > es else "es")' "$MANUSCRITO_MD")
if [ "$IDIOMA" = en ]; then
  T_AGR="Acknowledgements"; T_SOBRE="About the Author"; T_OTROS="Also by the Author"; INDICE=inicio
else
  T_AGR="Agradecimientos"; T_SOBRE="Sobre el autor"; T_OTROS="Otros títulos del autor"; INDICE=final
fi

# Páginas finales: cada una con «# », que es lo que abre página impar. Si el fichero ya trae
# su título («# Sobre la autora»), manda el suyo.
anadir() {
  [ -s "$1" ] || return 0
  printf '\n\n' >> "$MANUSCRITO_MD"
  if head -1 "$1" | grep -q '^#'; then sed '1s/^#* */# /' "$1"; else printf '# %s\n\n' "$2"; cat "$1"; fi >> "$MANUSCRITO_MD"
}
anadir "$CARPETA/agradecimientos.md" "$T_AGR"
anadir "$CARPETA/sobre-el-autor.md" "$T_SOBRE"
anadir "$CARPETA/otros-titulos.md" "$T_OTROS"

PALABRAS=$(wc -w < "$MANUSCRITO_MD" | tr -d ' ')
N_ARRANQUES=$(grep -c '^# ' "$MANUSCRITO_MD")
echo ""
PAGS=$(( (PALABRAS + 249) / 250 )); if [ "$PAGS" -le 1 ]; then PAGS="una página"; else PAGS="unas $PAGS páginas"; fi
echo "Manuscrito: $PALABRAS palabras · $N_ARRANQUES capítulos y secciones (más el índice) · ${PAGS} antes de imponer (6×9, 11 pt)"

# HTML maestro
SLUG=$(python3 -X utf8 -c 'import re,sys,unicodedata as u; t=u.normalize("NFKD", sys.argv[1]).encode("ascii","ignore").decode().lower(); print((re.sub(r"[^a-z0-9]+", "-", t).strip("-") or "libro")[:40].rstrip("-"))' "$TITULO")
HTML_OUT="$OUT_DIR/${SLUG}.html"
python3 "$TS/md2book-html.py" "$MANUSCRITO_MD" "$HTML_OUT" \
  --title "$TITULO" --author "$AUTOR" --year "$ANIO" --isbn "$ISBN" --publisher "$EDITORIAL" \
  --dedication "$DEDICATORIA" --epigraph "$EPIGRAFE" --epigraph-author "$EPIGRAFE_AUTOR" \
  --idioma "$IDIOMA" --indice "$INDICE"
python3 -X utf8 -c 'import re,sys; m=re.search(r"<style>(.*?)</style>", open(sys.argv[1], encoding="utf-8").read(), re.S); m and open(sys.argv[2], "w", encoding="utf-8").write(m.group(1).strip() + "\n")' "$HTML_OUT" "$OUT_DIR/styles.css"

# Lo que los pasos 2 y 3 necesitan saber
python3 -X utf8 -c 'import shlex,sys; a=sys.argv[1:]; print("\n".join(a[i] + "=" + shlex.quote(a[i+1]) for i in range(0, len(a), 2)))' \
  CARPETA "$CARPETA" OUT_DIR "$OUT_DIR" TS "$TS" TITULO "$TITULO" AUTOR "$AUTOR" ANIO "$ANIO" \
  SLUG "$SLUG" HTML_OUT "$HTML_OUT" MANUSCRITO_MD "$MANUSCRITO_MD" SRC_DOCX "$SRC_DOCX" IDIOMA "$IDIOMA" \
  PALABRAS "$PALABRAS" N_ARRANQUES "$N_ARRANQUES" MODO "$MODO" \
  DO_PDF "$DO_PDF" DO_EPUB "$DO_EPUB" DO_ESTUDIO "$DO_ESTUDIO" > "$OUT_DIR/.maqueta.env"
[ -s "$HTML_OUT" ] && echo "✓ HTML maestro: $HTML_OUT"
fi
```

Mira la salida antes de seguir:

- Si dice «✗ No encuentro el manuscrito», para y díselo al autor: no hay nada que maquetar.
- Si el título o el autor no son los buenos (sale «Biblia», el nombre de una carpeta o
  «⚠️ sin nombre»), díselo al autor antes de seguir: van en la portada y en los créditos.
- Si `assemble_manuscript.py` avisa de «[ESCRIBE AQUÍ…]», el libro no está terminado: dilo.
- Si avisa de que el Word no tiene títulos con estilo, el libro sale como un solo capítulo:
  dile al autor que ponga los títulos de capítulo con el estilo «Título 1» de Word.
- Si avisa de que no hay ningún «Título 1», o de que hay mucho texto antes del primer título,
  díselo y que repase el índice del PDF.
- Si «Manuscrito:» cuenta muchas menos palabras de las que tiene el libro, para: algo se ha
  quedado fuera y ese PDF no vale.
- Sin `dedicatoria.md` el libro va sin dedicatoria, y sin `sobre-el-autor.md`, sin esa página.
  Dilo en una línea, por si las quiere.

---

## Paso 2 · PDF de imprenta y Word A4

El PDF lo hace `imponer_pdf.py`: pinta el libro, mira en qué página cae cada arranque, mete las
blancas que falten para que todos abran en página derecha, rellena el índice con las páginas
de verdad y lo comprueba todo. Elige solo la máquina: WeasyPrint, Prince o, si no hay otra,
Chrome. Lee **`references/imposicion.md`** si vas a tocar el CSS o si el autor dice que un
capítulo le abre en página par.

```bash
[ -z "${ARGUMENTS:-}" ] && ARGUMENTS="$(cat /tmp/humanink/args 2>/dev/null)"
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/../.." 2>/dev/null && pwd)}"; [ -d "$ROOT/scripts" ] || ROOT="$HOME/.humanink"
eval "$(python3 "$ROOT/scripts/hi-args.py" "$ARGUMENTS")"; CARPETA="$FOLDER"
[ -f "$CARPETA" ] && CARPETA="$(cd "$(dirname "$CARPETA")" && pwd)"
. "$CARPETA/output/.maqueta.env" || { echo "✗ Falta el paso 1: lánzalo otra vez."; exit 1; }

if $DO_PDF; then
  PDF_OUT="$OUT_DIR/${SLUG}-print.pdf"
  python3 "$TS/imponer_pdf.py" "$HTML_OUT" "$PDF_OUT"
  case $? in
    0) echo "PDF: bien" ;;
    1) echo "PDF: hecho, pero con comprobaciones que fallan (arriba). No está listo para KDP." ;;
    *) echo "PDF: no se ha podido hacer (el porqué está arriba). Si falta el programa, instala WeasyPrint (en Mac: brew install weasyprint; en Windows: pip install weasyprint) o Google Chrome, y repite este paso." ;;
  esac
fi

if $DO_ESTUDIO; then
  # En este Word corrige el autor: el de otra maqueta no se pisa, el nuevo va numerado al lado.
  ESTUDIO_OUT="$OUT_DIR/${SLUG}-estudio.docx"; N=2
  while [ -e "$ESTUDIO_OUT" ]; do ESTUDIO_OUT="$OUT_DIR/${SLUG}-estudio ($N).docx"; N=$((N+1)); done
  python3 "$ROOT/scripts/md2docx.py" "$MANUSCRITO_MD" "$ESTUDIO_OUT" "$TITULO · manuscrito completo" --libro
  if [ -s "$ESTUDIO_OUT" ]; then
    echo "✓ Word A4 para revisar: $ESTUDIO_OUT"
    echo "ESTUDIO_HECHO=true" >> "$OUT_DIR/.maqueta.env"
  else
    echo "✗ No se ha podido crear el Word: el texto sigue en $MANUSCRITO_MD"
  fi
fi
```

Del informe del PDF salen dos datos que el autor necesita, y los dos vienen del PDF ya impuesto,
nunca del manuscrito:

- **Las páginas.** Las blancas suman entre 10 y 20 en un libro de unos 16 capítulos.
- **El lomo** de la cubierta, en papel crema y en blanco. Si el recuento cambia (otra maqueta,
  otro capítulo), hay que rehacer la cubierta. Con menos de 80 páginas, KDP no deja texto en el lomo.

Si el PDF sale con comprobaciones que fallan, no lo des por bueno: di cuáles, tal como las da
el script. Si lo hizo Chrome, dilo también: en las impares no sale el título del capítulo al pie.

---

## Paso 3 · EPUB, limpieza y registro

El EPUB sale de **un solo Word con el libro entero** (el `<libro>-bNN.docx` del autor) con
`build_ebook.py`: pandoc + EPUBCheck, el camino que KDP acepta sin pegas. Necesita `pandoc`
(y `epubcheck` para validar): una vez, `brew install pandoc epubcheck`. **Lee
`references/epub-kdp.md`** para los ocho fallos que evita y cómo subirlo a KDP.

Calcula `_AWOS_TOK_IN` / `_AWOS_TOK_OUT` ≈ palabras × 1,33 antes de lanzarlo.

```bash
[ -z "${ARGUMENTS:-}" ] && ARGUMENTS="$(cat /tmp/humanink/args 2>/dev/null)"
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/../.." 2>/dev/null && pwd)}"; [ -d "$ROOT/scripts" ] || ROOT="$HOME/.humanink"
eval "$(python3 "$ROOT/scripts/hi-args.py" "$ARGUMENTS")"; CARPETA="$FOLDER"
[ -f "$CARPETA" ] && CARPETA="$(cd "$(dirname "$CARPETA")" && pwd)"
. "$CARPETA/output/.maqueta.env" || { echo "✗ Falta el paso 1: lánzalo otra vez."; exit 1; }
# Si build_ebook.py dice «Falta portada», pon aquí la ruta del JPG de la cubierta
# (RGB, el lado corto de 1.600 px o más; vale el JPG que saques de la plantilla de /humanink:cover) y repite SOLO este bloque.
# Sin ruta, se busca en covers/kindle-cover-kdp.jpg dentro de la carpeta del libro.
PORTADA_JPG=""

if $DO_EPUB; then
  if ! command -v pandoc >/dev/null 2>&1; then
    echo "⚠️ El EPUB necesita pandoc. Una vez, en Mac:  brew install pandoc epubcheck"
  else
    if [ -z "$SRC_DOCX" ]; then
      echo "⚠️ EPUB: el libro está en varios ficheros y el EPUB sale de un único Word con el libro entero."
      echo "   Junta el libro en un Word (<libro>-bNN.docx) y vuelve a lanzar el maquetador con --epub."
    elif [ -n "$PORTADA_JPG" ]; then
      python3 "$TS/build_ebook.py" --src "$SRC_DOCX" --book-dir "$CARPETA" --cover "$PORTADA_JPG"
    else
      python3 "$TS/build_ebook.py" --src "$SRC_DOCX" --book-dir "$CARPETA"
    fi
  fi
fi

# Limpieza: el .md solo se va si el Word salió (o si no se pidió Word: el texto está en el HTML).
if ! $DO_ESTUDIO || ${ESTUDIO_HECHO:-false}; then rm -f "$MANUSCRITO_MD"; fi
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "📚 Maquetación terminada · $TITULO"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
ls -lh "$OUT_DIR/"
bash "$ROOT/scripts/hi-log.sh" awos-maquetador "Interior Typesetter (10)" "${CARPETA:-$(pwd)}" "${MODO:---default}" "${_AWOS_TOK_IN:-0}" "${_AWOS_TOK_OUT:-0}"
```

`build_ebook.py` saca el texto con los cambios aceptados (con cursivas y negritas), quita la
portada, los créditos y el índice hechos a mano, hace un índice plano, mete la cubierta, centra
la portadilla y pasa EPUBCheck (si hay un error, para). Da el `output/<slug>.epub` y lo que diga
EPUBCheck.

Muestra en el chat, con los datos reales (lo que no se haya hecho, fuera):

```
📚 **Maquetación lista · [Título]**

**Libro:** [Título] · [Autor] · [Año]
**Arranques** (capítulos y secciones que abren página): [N] · **Palabras:** [N]
**PDF de imprenta:** [N] páginas, con [N] blancas para que todo arranque en página derecha
**Lomo de la cubierta:** [X] mm en papel crema · [Y] mm en papel blanco
  (con las páginas del PDF, no con las del manuscrito)

**En output/:**
  🌐 [slug].html            el maestro: ábrelo en Chrome para revisarlo
  🖨️ [slug]-print.pdf       el interior para KDP
  📱 [slug].epub            Kindle y tiendas
  📝 [el que dio el paso 2] Word A4 para revisar (si ya había uno, este lleva número y el anterior no se toca)
  🎨 styles.css             el estilo, de referencia

**Maqueta:** 6 × 9" · Crimson Text 11 pt · interlineado 1,4
  Medianil 0,875" · exterior 0,625" · arriba y abajo 0,875"
  Preliminares: portadilla (1), créditos (2), portada (3) y la 4 en blanco
  Cada capítulo abre en página impar · blancas sin folio ni cornisa · índice con las páginas de verdad

**Siguiente paso:** repasa el PDF página a página antes de subirlo. La cubierta va aparte
(con /humanink:cover y el lomo de arriba).
```

Si alguna comprobación del PDF falló, eso va lo primero, antes del resumen, y el PDF no se
presenta como listo.

---

## Notas técnicas

**Máquinas de PDF** (las elige `imponer_pdf.py`; con `--motor` se fuerza una):
1. `weasyprint` — CSS de página completo: cumple los saltos a impar y pone el título del capítulo
   al pie. En Mac, `brew install weasyprint`; en Windows, `pip install weasyprint`.
2. `prince` — calidad profesional (de pago; gratis para uso personal).
3. Google Chrome — vale porque `imponer_pdf.py` mete las blancas él mismo; no pone el título del
   capítulo al pie de las impares.

**Por qué no basta el CSS:** Chrome no cumple `break-before: right`. Abriendo el HTML en Chrome
y guardando como PDF a mano, los capítulos caen donde caen. Por eso el PDF sale siempre de
`imponer_pdf.py`, que además lo comprueba.

**Fuente Crimson Text:** se carga de Google Fonts. Sin conexión, sale Georgia.

**Medianil:** los márgenes de `@page :left` y `@page :right` dejan siempre el ancho en el lado
del lomo. KDP lo lee bien en un PDF de páginas enfrentadas.

---

## HumanInk Log

La línea de `hi-log.sh` del final del paso 3 deja el registro: no hace falta otro paso.
