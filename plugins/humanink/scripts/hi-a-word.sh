#!/usr/bin/env bash
# Pasa a Word un documento de trabajo (la biblia, la escaleta, el perfil, la guía de estilo, la carta a agentes…)
# sin escribir encima de ninguno que ya haya (2-dic-2026, Club 2.4.1).
#
#   bash hi-a-word.sh <documento.md> "<título del Word>"
#
# Si ya hay un Word con ese nombre (el del autor, quizá con sus notas), el nuevo se guarda como « (2)», « (3)»…
# y lo dice. El .md solo se borra si el Word ha salido, y no con HI_CONSERVAR_MD (el informe integrado lo lee).
# Solo Word para el autor (Club 2.4.1): el .md se escribe en .humanink/borradores/ (hi-libre.py borrador) y el
# Word sale en la carpeta del autor (hi-libre.py word).
AQUI="$(cd "$(dirname "$0")" && pwd)"
MD="${1:-}"; TITULO="${2:-}"
case "$MD" in
  (""|"<"*) echo "✗ Falta la ruta del .md (la que dio el bloque de antes): no hago el Word."; exit 2 ;;
esac
[ -f "$MD" ] || { echo "✗ No encuentro $MD: escribe ahí el documento y vuelve a pasar este bloque."; exit 1; }
# Un documento en español con títulos de la plantilla en inglés no pasa a Word (prueba de la 2.4.0): dice cuáles.
if ! python3 "$AQUI/hi-idioma.py" "$MD"; then
  echo "   Tradúcelos en $MD (el texto está ahí, no se ha perdido) y vuelve a pasar este bloque. No hago el Word."
  exit 1
fi
# Si el documento ya empieza con su título («# Biblia — El faro»), ese es el título del Word: el que llega aquí
# podía venir sin rellenar («[Title]») o repetirlo.
case "$TITULO" in (*"["*) TITULO="" ;; esac
head -c 2 "$MD" | /usr/bin/grep -q '^# ' && TITULO=""
QUERIA="$MD"
MD="$(python3 "$AQUI/hi-libre.py" par "$MD")" || { echo "✗ No he podido mirar si ya hay un Word con ese nombre: no hago el Word."; exit 1; }
DOCX="$(python3 "$AQUI/hi-libre.py" word "$MD")" || DOCX="${MD%.md}.docx"
if python3 "$AQUI/md2docx.py" "$MD" "$DOCX" "$TITULO" && [ -f "$DOCX" ]; then
  [ -z "${HI_CONSERVAR_MD:-}" ] && rm -f "$MD"
  [ "$MD" != "$QUERIA" ] && echo "ℹ️  Ya había un $(basename "${QUERIA%.md}").docx: no lo toco. El nuevo es «$(basename "$DOCX")»."
  echo "✓ Listo: «$(basename "$DOCX")», en $(dirname "$DOCX")"
else
  echo "✗ No se ha podido crear $(basename "$DOCX"). El texto no se ha perdido: vuelve a pasar este bloque."
  exit 1
fi
