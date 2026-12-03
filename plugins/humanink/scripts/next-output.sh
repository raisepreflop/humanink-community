#!/usr/bin/env bash
# HumanInk — calcula dónde guardar el resultado, con la numeración que ya use el autor.
# Usage: next-output.sh [--sh] [--con-capitulo] [--texto-aparte] <carpeta del libro | fichero .docx> [capítulo]
# Imprime tres líneas:
#   MODE=manuscrito|builds|chapters   SOURCE=<el fichero actual, o vacío>   OUT=<el fichero que se va a crear>
#
# MANUSCRITO (recomendada): el libro entero en cada fichero, numerado hacia arriba.
#   …/MiNovela-m01-v28.docx  →  OUT=…/MiNovela-m01-v29.docx   (m = manuscrito, que se conserva; v = versión)
#   El capítulo se edita DENTRO del manuscrito y se guarda la versión siguiente: así la coherencia
#   se revisa siempre contra el texto completo, que es para lo que sirve este sistema.
#   Sin la «m», igual: …/MiNovela-v03.docx  →  OUT=…/MiNovela-v04.docx
# BUILDS: lo mismo con la numeración antigua.  …/MiNovela-b28.docx  →  OUT=…/MiNovela-b29.docx
# CHAPTERS: un fichero por capítulo en capitulos/ (o «Capítulos»), con versión o sin ella.
#   …/capitulos/cap-07-v2.docx  →  OUT=…/capitulos/cap-07-v3.docx      …/cap-07.docx  →  …/cap-07-v2.docx
#
# Si lo que se da es la ruta de un Word, SOURCE es ese, tenga el nombre que tenga.
#
# OUT NUNCA EXISTE (28-nov-2026). Era «el número de SOURCE más uno»: con la ruta de la v01 y una v02 ya
# escrita, OUT era esa v02, y el motor escribe encima sin avisar; se probó y el texto del autor se perdía.
# Ahora va detrás de la última versión que haya y, si SOURCE no es la última, se avisa por stderr.
# Cómo se llama cada cosa está en hi-capitulos.py, que es también quien dice qué capítulos se leen.
#
# Si no se sabe dónde escribir, no imprime nada, lo dice por stderr y sale con 1: quien llama tiene que parar.
#
# --con-capitulo (29-nov-2026): quien va a escribir lo pide, y entonces en un libro por capítulos hay que decir
# cuál (su número, o dar la ruta de su fichero). Sin esto se tomaba el capítulo 1 sin avisar.
#
# --texto-aparte (30-nov-2026): para quien escribe solo un trozo del libro. Si el libro está en un solo Word, OUT
# no es su versión siguiente (saldría un «manuscrito» que solo lleva ese trozo): es un documento aparte,
# «MiNovela - texto nuevo.docx». En un libro por capítulos no cambia nada, ni en un proyecto nuevo.
set -u
# --sh: las tres líneas como asignaciones HI_MODE / HI_SOURCE / HI_OUT ya entrecomilladas, para
# `eval`. Sin esto las skills hacían `eval` de «OUT=/Users/ana/El libro de Ana/…» y el shell
# ejecutaba «libro» como una orden: el destino quedaba vacío y el capítulo acababa en el directorio
# de trabajo (UAT, 2-oct-2026). Sin --sh la salida es la de siempre.
if [ "${1:-}" = "--sh" ]; then
  shift
  bash "$0" "$@" | while IFS= read -r linea; do
    printf 'HI_%s=%q\n' "${linea%%=*}" "${linea#*=}"
  done
  exit 0
fi
EXIGE=""
if [ "${1:-}" = "--con-capitulo" ]; then EXIGE=1; shift; fi
APARTE=""
if [ "${1:-}" = "--texto-aparte" ]; then APARTE=1; shift; fi
CARPETA="${1:-.}"
CARPETA="${CARPETA/#\~/$HOME}"
[ "$CARPETA" = / ] || CARPETA="${CARPETA%/}"
CAP="${2:-}"
ROOT="$(cd "$(dirname "$0")" && pwd)"

# (Nunca dentro de $(…): allí solo saldría de ese trozo y el script seguiría.)
falla() { echo "⚠️  $1 Díselo al autor: no escribas nada." >&2; exit 1; }
siguiente_a() {
  if [ -n "$APARTE" ]; then
    python3 "$ROOT/hi-capitulos.py" "$1" --texto-aparte "$CAP" && exit 0
  else
    python3 "$ROOT/hi-capitulos.py" "$1" --version-de && exit 0
  fi
  falla "No sé dónde va la versión siguiente a $(basename "$1")."
}

# ── La ruta de un fichero: la versión siguiente es la suya ──
case "$CARPETA" in
  (*.[dD][oO][cC][xX])
    [ -f "$CARPETA" ] && siguiente_a "$CARPETA"
    [ -d "$CARPETA" ] || falla "No encuentro $CARPETA." ;;
esac
[ -f "$CARPETA" ] && falla "$(basename "$CARPETA") no es un Word (.docx), y la versión siguiente se escribe en Word."

# ── Un fichero por capítulo ──
CAPS=$(python3 "$ROOT/hi-capitulos.py" "$CARPETA" --donde); HAY=$?
SIG=""
if [ "$HAY" = 0 ] && [ -n "$EXIGE" ]; then
  python3 "$ROOT/hi-capitulos.py" "$CAPS" --pedido "$CAP"; HAY=$?
  [ "$HAY" = 4 ] && falla "Hay que decir cuál, con la ruta de su fichero."
fi
if [ "$HAY" = 0 ]; then
  SIG=$(python3 "$ROOT/hi-capitulos.py" "$CAPS" --siguiente "$CAP"); HAY=$?
  [ "$HAY" = 0 ] && { printf 'MODE=chapters\n%s\n' "$SIG"; exit 0; }
fi
[ "$HAY" = 3 ] || falla "No he podido leer los capítulos y no sé dónde va la versión siguiente."

# ── El libro entero en cada fichero (también si hay una carpeta de capítulos sin capítulos: manda lo que se lee) ──
# Si toma un Word sin versión porque es el único, el autor tiene que saber cuál ha tomado: esa línea sí pasa.
AVISOS=$(mktemp 2>/dev/null || echo "/tmp/hi-next-output-$$")
CURRENT=$(bash "$ROOT/latest-chapters.sh" "$CARPETA" 2>"$AVISOS" | grep -vF '(no previous chapters)' | tail -1)
grep -F 'como el manuscrito' "$AVISOS" >&2; rm -f "$AVISOS"
[ -n "$CURRENT" ] && siguiente_a "$CURRENT"

# ── Proyecto nuevo: el primer capítulo, si ya hay una carpeta para ellos; si no, la numeración recomendada ──
[ -n "$SIG" ] && { printf 'MODE=chapters\n%s\n' "$SIG"; exit 0; }
name=$(CDPATH= cd -- "$CARPETA" 2>/dev/null && pwd)        # «.» también tiene nombre
name=$(basename "${name:-$CARPETA}" | tr ' ' '-')
n=1
while OUT=$(printf '%s/%s-m01-v%02d.docx' "${CARPETA%/}" "$name" "$n"); [ -e "$OUT" ] || [ -L "$OUT" ]; do
  n=$((n + 1))
done
echo "MODE=manuscrito"
echo "SOURCE="
echo "OUT=$OUT"
