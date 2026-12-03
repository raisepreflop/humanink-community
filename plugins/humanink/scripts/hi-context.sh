#!/usr/bin/env bash
# HumanInk shared context loader.
# Usage: hi-context.sh <project_folder>
#        hi-context.sh <project_folder> --solo <biblia|estilo|escaleta|perfil-autor|prohibidas|canon>
# Prints the standard voice/structure documents in one call, so a workflow
# doesn't need seven separate `cat` blocks. Missing docs print a short note.
# Con --solo, solo el texto de ese documento (el que vale: ver más abajo), y un código distinto de 0 si no lo hay.
set -u
CARPETA="${1:-.}"
CARPETA="${CARPETA/#\~/$HOME}"
# Con la ruta del manuscrito, su carpeta: ahí están la biblia y el estilo (equipo rojo, 28-nov-2026).
[ -f "$CARPETA" ] && CARPETA="$(dirname "$CARPETA")"

AQUI="$(cd "$(dirname "$0")" 2>/dev/null && pwd)"

# Solo Word para el autor (Club 2.4.1, 2-dic-2026). La biblia, el estilo, el perfil o la escaleta que valen
# (hi-libre.py documento): de «biblia», «biblia (2)»… el número más alto. Un proyecto viejo con solo
# «biblia.md» no «falta»: se hace su Word una vez y se sigue; el .md del autor no se toca.
# La memoria de HumanInk (promesas, canon, palabras prohibidas) está escondida en .humanink/ (hi-libre.py interno).
documento() { # <nombre sin extensión> → la ruta que vale, o nada
  python3 "$AQUI/hi-libre.py" documento "$CARPETA" "$1"
}
interno() { # <nombre> → su ruta en .humanink/ (o la vieja, a la vista, si el proyecto ya la tenía)
  python3 "$AQUI/hi-libre.py" interno "$CARPETA" "$1" 2>/dev/null
}
texto_de() { # <ruta .md o .docx> → su texto
  case "$1" in
    (*.[dD][oO][cC][xX]) python3 "$AQUI/md2docx.py" --read "$1" 2>/dev/null ;;
    (*) cat "$1" ;;
  esac
}

if [ "${2:-}" = "--solo" ]; then
  case "${3:-}" in
    # La memoria de HumanInk (escondida): la lista de palabras prohibidas y el canon de nombres.
    (prohibidas) f=$(interno estilo/prohibidas.md) ;;
    (canon) f=$(interno entity-canon.md); [ -f "$f" ] || f=$(interno canon.md) ;;
    (*) f=$(documento "${3:-}") ;;
  esac
  [ -n "$f" ] && [ -f "$f" ] || exit 3
  [ -n "$f" ] || exit 3
  texto_de "$f" || exit 1
  exit 0
fi

show() { # <label> <path> <hint-if-missing>
  echo "=== $1 ==="
  if [ -n "$2" ] && [ -f "$2" ]; then
    case "$2" in
      (*.[dD][oO][cC][xX]) echo "(leído de $(basename "$2"))"; texto_de "$2" || echo "⚠️ No he podido leer $(basename "$2")" ;;
      (*) cat "$2" ;;
    esac
  else echo "$3"; fi
  echo
}

show "STYLE"          "$(documento estilo)"       "⚠️ No hay guía de estilo todavía (se hace con /humanink:style)."
show "BIBLE"          "$(documento biblia)"       "⚠️ No hay biblia todavía (se hace con /humanink:coach)."
show "OUTLINE"        "$(documento escaleta)"     "⚠️ No hay escaleta todavía (se hace con /humanink:coach --outline)."
show "AUTHOR PROFILE" "$(documento perfil-autor)" "(sin perfil de autor)"
PROMESAS=$(interno promesas.md)
PROHIBIDAS=$(interno estilo/prohibidas.md)
show "PROMISES"        "$PROMESAS"   "(sin promesas apuntadas: las lleva /humanink:coach --bible-delta)"
show "FORBIDDEN WORDS" "$PROHIBIDAS" "(sin lista de palabras prohibidas)"

CANON=$(interno entity-canon.md)
[ -f "$CANON" ] || { VIEJO=$(interno canon.md); [ -f "$VIEJO" ] && CANON="$VIEJO"; }
show "NAME CANON" "$CANON" "(sin canon de nombres: lo lleva /humanink:coach --bible-delta)"
