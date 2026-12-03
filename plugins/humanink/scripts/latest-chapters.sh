#!/usr/bin/env bash
# HumanInk shared manuscript lister — autodetecta cómo organiza el autor su novela.
# Usage: latest-chapters.sh <carpeta del libro | fichero .docx>
# Imprime, una por línea, la(s) ruta(s) .docx que hay que leer para tener el manuscrito al día.
#
# Si lo que se da es la ruta de un Word, es ese. Si es una carpeta, soporta DOS convenciones, porque los
# autores reales usan las dos:
#
#   A) VERSIONES (recomendada) — un fichero = el manuscrito ENTERO, numerado ascendente:
#      DUOC-m10-v01.docx, DUOC-m10-v02.docx … (m = manuscrito, v = versión). Cualquier m10 va detrás
#      de cualquier m09 del mismo libro.
#      Se acepta también la nomenclatura antigua -b01 y, en AMBAS, mayúscula o minúscula:
#      los ficheros reales del autor venían como LDDLL-1-B32-… y el patrón sólo-minúsculas
#      no casaba con ninguno.
#      Cada sesión o intervención genera el build siguiente. Es el sistema con el que Rais ha
#      escrito sus novelas: para una reescritura quirúrgica tienes todo el texto delante en un
#      solo fichero, los placeholders se buscan de una vez y la coherencia no depende de juntar
#      trozos. Devuelve UN solo fichero: el build más alto.
#
#   B) CAPÍTULOS — un fichero por capítulo en capitulos/ (o «Capítulos»), con versión (cap-NN-vK.docx) o sin ella
#      (cap-NN.docx, «Capítulo 7.docx», «07 - La llegada.docx», «Prólogo.docx»). Devuelve el último
#      de cada uno, en el orden del libro, uno por línea. Las reglas están en hi-capitulos.py, que
#      también usa next-output.sh: el capítulo que se lee y el que se escribe tienen que ser el mismo.
#
# Si no encuentra ninguna de las dos, AVISA por stderr (nunca en silencio: que un colaborador
# escriba sin el manuscrito y no lo diga es el peor fallo posible para la coherencia).
set -u
CARPETA="${1:-.}"
CARPETA="${CARPETA/#\~/$HOME}"
ROOT="$(cd "$(dirname "$0")" && pwd)"

# ── La ruta de un Word: es ese, se llame como se llame ──
case "$CARPETA" in
  (*.[dD][oO][cC][xX]) [ -f "$CARPETA" ] && { printf '%s\n' "$CARPETA"; exit 0; } ;;
esac

# ── B) Capítulos: convención explícita, tiene prioridad si existe la carpeta ──
CAPS_DIR=$(python3 "$ROOT/hi-capitulos.py" "$CARPETA" --donde); rc=$?
if [ "$rc" = 0 ]; then
  python3 "$ROOT/hi-capitulos.py" "$CAPS_DIR"; rc=$?
  [ "$rc" = 0 ] && exit 0
fi
# 3 = no hay carpeta de capítulos, o no hay ninguno dentro: se busca el libro en un solo fichero. Cualquier
# otro código es un fallo, y un fallo no es «no hay capítulos»: se dice, y no se toma otro fichero por el libro.
if [ "$rc" != 3 ]; then
  echo "(no previous chapters)"
  echo "⚠️  No he podido leer los capítulos. EL MANUSCRITO NO SE HA CARGADO. Díselo al autor antes de escribir una sola línea." >&2
  exit 0
fi

# ── A) Versiones: <lo-que-sea>-v<NN>[-sufijo].docx (o -b<NN>, y en cualquier caja), hasta 2 niveles de profundidad ──
# Se descartan: ficheros de bloqueo de Word (~$…), duplicados del Finder (" copia"/" copy"/"(1)")
# y las carpetas de salida del plugin. «…-corregido (2)» y «…-humanizado (2)» SÍ cuentan: son la segunda vuelta.
# (Su «Copia de …», no.)
# Y LO QUE ESCRIBE HUMANINK CON LA VERSIÓN EN EL NOMBRE (4-oct-2026): «informe-lectura-Libro-m01-v03.docx»,
# «diagnostico-Libro-m01-v03.docx», «Libro-m01-v03-para-ti.docx»… Llevan «-v03» y son más recientes que
# el manuscrito: sin esto, la pasada siguiente tomaba el informe por el libro y escribía la v04 a partir de él.
#
# Se reconocen de dos maneras, y ninguna por «empieza por informe-» a secas (un libro puede llamarse
# «Informe sobre ciegos» o «Diagnóstico de un amor», y tiene que seguir siendo el manuscrito):
#   1. Lo inconfundible: el informe de lectura, de editor, de lectores beta, de estilo o de mercado; el
#      plan y el registro de reescritura; lo que queda «para ti» tras una corrección; y el documento
#      aparte del escritor fantasma («… - texto nuevo.docx», también con la versión que le ponga una
#      pasada): solo lleva un trozo. Dando su ruta, se sigue pudiendo trabajar sobre él.
#   2. Lo que LLEVA DENTRO el nombre de otro documento de la carpeta: «diagnostico-<Libro>-…» o
#      «informe-<lo que sea>-<Libro>-…» cuando «<Libro>-…» está ahí. Eso es un documento SOBRE ese libro.
INCONFUNDIBLE='/(informe-(lectura|editor|beta|estilo|mercado|integrado)-|plan-reescritura|registro-reescritura)[^/]*$|-para-ti[^/]*\.docx$| - texto nuevo[^/]*\.docx$'
# Los filtros miran la ruta desde la carpeta del libro: cómo se llame esa carpeta, o dónde esté, no cuenta
# («Mi novela copia», «informes/Mi novela»…).
los_docx() { (CDPATH= cd -- "$CARPETA" 2>/dev/null && find . -maxdepth 2 -type f -name '*.docx' 2>/dev/null); }
con_carpeta() { while IFS= read -r f; do printf '%s/%s\n' "${CARPETA%/}" "${f#./}"; done; }
todos=$(los_docx \
  | grep -Ev '/~\$|/\.|/entregables/|/informes/|/deliverables/' \
  | grep -Ev ' cop(ia|y)' \
  | awk '{ f = tolower($0) } f !~ /\([0-9]+\)\.docx$/ || (f ~ /(corregid|humanizad)[oa]s? *\(([2-9]|[1-9][0-9]+)\)\.docx$/ && f !~ /\/cop(ia|y)( *\([0-9]+\))? +(de|of) +[^\/]*$/)' \
  | grep -Ei '\-[vb][0-9]+([^/]*)?\.docx$' \
  | grep -Eiv "$INCONFUNDIBLE" \
  | con_carpeta)
# El nombre sin extensión ni versión, en minúsculas: «Libro-m01-v03-final.docx» → «libro-m01».
raiz_de() { basename "$1" | tr '[:upper:]' '[:lower:]' | sed -E 's/\.docx$//; s/-[vb][0-9]+([^/]*)?$//'; }
# (En una función y no dentro de $(…): bash 3.2, el de macOS, no entiende un `case` ahí dentro.)
los_que_son_el_libro() {
  printf '%s\n' "$todos" | while IFS= read -r f; do
    [ -n "$f" ] || continue
    rf=$(raiz_de "$f")
    sobre_otro=""
    while IFS= read -r g; do
      [ -n "$g" ] && [ "$g" != "$f" ] || continue
      rg=$(raiz_de "$g")
      [ -n "$rg" ] && [ "$rg" != "$rf" ] || continue
      case "$rf" in
        (informe*-"$rg"|diagnostico*-"$rg"|diagnóstico*-"$rg"|plan*-"$rg"|registro*-"$rg") sobre_otro=1; break ;;
      esac
    done <<LISTA
$todos
LISTA
    [ -z "$sobre_otro" ] && printf '%s\n' "$f"
  done
}
# Entre los manuscritos de un mismo libro manda la «m»: «m10-v02» va detrás de «m09-v28», aunque su «v» sea menor.
builds=$(los_que_son_el_libro | python3 "$ROOT/hi-capitulos.py" "$CARPETA" --vigentes)

if [ -n "$builds" ]; then
  # Ordena por número de build (no alfabéticamente: b9 < b10) y coge el más alto.
  # Empate dentro del mismo número (b05.docx vs b05-reescrito.docx) → el más reciente en disco.
  top=$(printf '%s\n' "$builds" | while IFS= read -r f; do
          n=$(basename "$f" | sed -E 's/.*-[vVbB]0*([0-9]+).*/\1/')
          printf '%s\t%s\n' "$n" "$f"
        done | sort -n -k1,1 | tail -1 | cut -f1)
  printf '%s\n' "$builds" | while IFS= read -r f; do
    n=$(basename "$f" | sed -E 's/.*-[vVbB]0*([0-9]+).*/\1/')
    [ "$n" = "$top" ] && printf '%s\n' "$f"
  done | while IFS= read -r f; do
    [ -f "$f" ] && printf '%s\t%s\n' "$(stat -f %m "$f" 2>/dev/null || stat -c %Y "$f" 2>/dev/null)" "$f"
  done | sort -n -k1,1 | tail -1 | cut -f2-
  exit 0
fi

# ── Ninguna convención reconocida ──
# Lo que HumanInk (o el propio autor) guarda junto al libro no es el libro: la biblia, el estilo, el perfil, los
# análisis, los informes… Quitado eso, las copias y los ficheros de bloqueo, si queda UN solo Word en la carpeta
# del libro, es el manuscrito: el autor que tiene «La casa.docx» y nada más no tiene que renombrarlo para que se lea.
# Si quedan dos o más, no se elige: se avisa fuerte. Si no queda ninguno, es un proyecto nuevo.
DE_HUMANINK='^(biblia|bible|escaleta|outline|estilo|style|perfil-autor|query-letter|briefing-editorial|ficha-cinematografica|ficha-amazon|blurb-contraportada|estrategia-contenidos|taglines|bitacora|bitácora|sinopsis|synopsis|premisa|premise|dedicatoria|plan-reescritura|registro-reescritura)( *\([0-9]+\))?\.docx$|^(analisis|análisis|optimizacion|optimización|informe|diagnostico|diagnóstico|plan-reescritura|registro-reescritura)-'
sin_humanink() {
  grep -Ev '/~\$|/\.|/entregables/|/informes/|/deliverables/|/output/' \
  | grep -Eiv ' cop(ia|y)|/cop(ia|y) (de|of) |\([0-9]+\)\.docx$' \
  | grep -Eiv "$INCONFUNDIBLE" \
  | while IFS= read -r f; do
      n=$(basename "$f" | tr '[:upper:]' '[:lower:]')
      printf '%s\n' "$n" | grep -Eq "$DE_HUMANINK" || printf '%s\n' "$f"
    done
}
candidatos=$(los_docx | grep -Ev '^\./[^/]+/' | sin_humanink | con_carpeta)
cuantos=$(printf '%s' "$candidatos" | grep -c .)
# Sin ninguno arriba, lo que haya en una subcarpeta (capítulos sin número, por ejemplo) no se toma, pero se dice.
if [ "$cuantos" = 0 ]; then
  candidatos=$(los_docx | grep -E '^\./[^/]+/' | sin_humanink | con_carpeta)
  [ -n "$candidatos" ] && cuantos=2
fi
if [ "$cuantos" = 1 ]; then
  printf '%s\n' "$candidatos"
  echo "ℹ️  Tomo «$(basename "$candidatos")» como el manuscrito: es el único Word del libro en la carpeta." >&2
  exit 0
fi
echo "(no previous chapters)"
if [ "$cuantos" -gt 1 ]; then
  echo "⚠️  ATENCIÓN: hay Word en el proyecto y no sé cuál es el manuscrito:" >&2
  printf '%s\n' "$candidatos" | head -8 | sed 's/^/     /' >&2
  echo "     EL MANUSCRITO NO SE HA CARGADO. Díselo al autor antes de escribir una sola línea." >&2
  echo "     Pregúntale cuál es, o recomiéndale numerarlo por versión: <MiNovela>-m01-v01.docx, -m01-v02.docx…" >&2
  echo "     (el manuscrito entero en cada fichero, numerado ascendente en cada intervención)." >&2
else
  echo "⚠️  No hay manuscrito en '$CARPETA' — proyecto nuevo, o la ruta es otra." >&2
fi
exit 0
