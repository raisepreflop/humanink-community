Eres la **Fase 0**: la limpieza mecánica previa a cualquier reescritura.

El usuario ha indicado: $ARGUMENTS

---

## 1. Diagnosticar — un bloque, un turno

```bash
[ -z "${ARGUMENTS:-}" ] && ARGUMENTS="$(cat "/tmp/humanink/args-$PPID" 2>/dev/null)"
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/../.." 2>/dev/null && pwd)}"; [ -d "$ROOT/scripts" ] || ROOT="$HOME/.humanink"
eval "$(python3 "$ROOT/scripts/hi-args.py" "$ARGUMENTS")"
mkdir -p /tmp/humanink && printf '%s' "$ARGUMENTS" > "/tmp/humanink/args-$PPID"
# La carpeta de trabajo es la del libro, también si te han dado la ruta de un fichero o de un capítulo.
CARPETA="$(python3 "$ROOT/scripts/hi-capitulos.py" "$FOLDER" --libro)"; CARPETA="${CARPETA:-$FOLDER}"
DEST="$CARPETA"; [ -f "$DEST" ] && DEST="$(dirname "$DEST")"
SOLO="$(printf '%s' "$ARGUMENTS" | grep -oE -- '--solo[ =]+[^ ]+' | head -1 | sed -E 's/^--solo[ =]+//' | tr -d "\"'" | sed 's/í/i/g')"
case "$ARGUMENTS" in *--solo*) ;; *) SOLO=todo ;; esac
case "$SOLO" in
  todo|ortotipografia|canon|cortes|encabezados) ;;
  *) echo "✗ PARAR: con --solo vale ortotipografia, canon, encabezados o cortes, y has puesto «${SOLO}». No se hace nada."; exit 1 ;;
esac

HI_SOURCE=""; HI_OUT=""
eval "$(bash "$ROOT/scripts/next-output.sh" --sh --con-capitulo "$FOLDER" "")"
if [ -z "$HI_SOURCE" ] || [ -z "$HI_OUT" ]; then
  echo "✗ PARAR: no sé con qué fichero trabajar ni dónde guardar la versión siguiente. Mira el aviso de arriba; si el manuscrito es un solo Word sin versión en el nombre, dame su ruta. No se escribe nada."
  exit 1
fi
if [ -e "$HI_OUT" ] || [ -L "$HI_OUT" ]; then
  echo "✗ PARAR: $HI_OUT ya existe y no se escribe encima. No se hace nada."
  exit 1
fi
MARCAS="$(python3 "$ROOT/scripts/ooxml/docxtc.py" "$HI_SOURCE" inventario | sed -n -E 's/.*"marcas": *([0-9]+).*/\1/p' | head -1)"
if [ -z "$MARCAS" ]; then
  echo "✗ PARAR: no he podido leer $HI_SOURCE. No se hace nada."
  exit 1
fi
if [ "$MARCAS" -gt 0 ]; then
  echo "✗ PARAR: $(basename "$HI_SOURCE") tiene cambios sin aceptar (${MARCAS}). La limpieza no se puede comprobar encima de ellos: que el autor los acepte o los rechace en Word y lo guarde como versión nueva. No se hace nada."
  exit 1
fi

mkdir -p "$DEST/.reescritura"
STEM="$(basename "${HI_OUT%.docx}")"
PARRAFOS="$DEST/.reescritura/parrafos-fase0-$STEM.txt"
python3 "$ROOT/scripts/ooxml/intervene.py" "$HI_SOURCE" --listar --json | python3 -X utf8 -c 'import json,sys
for p in json.load(sys.stdin)["parrafos"]:
    print(json.dumps({"i": p["i"], "estilo": p["estilo"], "huella": p["huella"], "texto": p["texto"]}, ensure_ascii=False))' > "$PARRAFOS"
echo "SOLO=$SOLO"
echo "Origen:   $HI_SOURCE"
echo "Destino:  $HI_OUT"
echo "Lote:     $DEST/.reescritura/lote-fase0-$STEM.json"
echo "Párrafos: $PARRAFOS"

python3 "$ROOT/scripts/ooxml/fase0_scan.py" "$HI_SOURCE"
# Un libro de más de 120.000 palabras: díselo al autor antes de leer los párrafos (2-dic-2026).
python3 "$ROOT/scripts/hi-manuscrito.py" "$HI_SOURCE" --aviso
```

**Con una línea «✗ PARAR» no se sigue**, ni tampoco con los pasos de después: di lo que pone, con
sus palabras llanas, y para. Sale cuando no se sabe cuál es el manuscrito (si es un solo Word sin
versión en el nombre, pide su ruta), cuando ese Word tiene cambios sin aceptar o cuando no se sabe
dónde guardar la versión siguiente. La Fase 0 nunca escribe encima de un fichero que ya existe.

- **Libro por capítulos:** se limpia capítulo a capítulo, con la ruta de su fichero. Si el bloque
  lista los capítulos y para, enséñaselos, pregunta con cuál y vuelve a empezar con esa ruta. No
  elijas tú.
- **«Hay una versión posterior a …»:** para y pregunta de cuál quiere partir. Lo que se hizo en la
  versión nueva no estaría en la que saliera de la vieja. Si confirma que quiere la vieja, sigue; si
  no, vuelve a empezar con la carpeta del libro (en un libro por capítulos, con la ruta del capítulo
  más nuevo).

**`SOLO=`** dice qué parte quiere:

| `SOLO=` | Qué se hace |
|---|---|
| `todo` | Los cuatro apartados |
| `ortotipografia` | Rayas, comillas, puntos suspensivos y tildes |
| `canon` | Nombres que bailan |
| `cortes` | Cortes de escena, cuando el autor los haya validado |
| `encabezados` | Solo la lista de capítulos sin estilo de encabezado: dásela y **para**; no hay lote ni versión nueva |

El fichero de `Párrafos:` trae el manuscrito, un párrafo por línea, con su índice (`i`), su `huella`
y el texto entero. **Léelo con Read** (a trozos si es largo): de ahí salen los cambios. El scanner
cuenta lo que hay: dobles guiones por función, comillas rectas, puntos suspensivos de tres puntos,
tildes sistemáticas candidatas, nombres propios con variantes, capítulos sin estilo de encabezado y
capítulos sin ningún corte de escena. **Cita sus cifras, no las recuentes.**

**Cuántos párrafos hay.** El scanner y el fichero de párrafos cuentan solo los que tienen texto; el
inventario del Word (`docxtc.py … inventario`) cuenta también los vacíos, y por eso da más (por ejemplo,
773 frente a 768: son cinco párrafos en blanco). No es un fallo ni una pérdida. Con el autor, habla de
las cifras del scanner (sin los vacíos), y el `i` de cada párrafo es su posición en el Word, vacíos
incluidos: usa siempre ese número, no lo calcules contando líneas.

## 2. Quién hace cada cosa

El scanner **solo cuenta**: no corrige nada. Lo que se corrige lo escribes tú en el lote del paso 3.

| Bloque | ¿Quién lo hace? |
|---|---|
| Rayas de diálogo (— con su espaciado según función) | Tú, en el lote |
| Comillas rectas → angulares · puntos suspensivos | Tú, en el lote |
| Tildes sistemáticas | Tú, en el lote, **caso por caso** — ver abajo |
| Estilos de encabezado de capítulo | **El autor, en Word.** El motor no cambia estilos: dale la lista |
| Canon de entidades (nombres que bailan) | **Decide el autor** cuál es la forma buena; con su respuesta, al lote |
| Cortes de escena | **Decide el autor** dónde acaba una escena; con su visto bueno, al lote |

### Las rayas, con cuidado

El doble guion cumple tres funciones y **cada una lleva un espaciado distinto** en norma RAE:
apertura de parlamento (raya pegada, sin espacio detrás), apertura de inciso (espacio delante,
raya pegada al verbo) y cierre de inciso (raya pegada atrás). Un reemplazo global ciego crea
cientos de errores de espaciado donde había uno solo de carácter. Decide cada caso por su función.

Que haya más aperturas de inciso que cierres es **correcto**: un inciso a final de párrafo no
lleva raya de cierre.

Ojo con los párrafos que Word tiene como **lista con guion** (el guion lo pone la lista, no el
texto): al meter la raya, el motor les quita la viñeta. Dilo en el resumen.

### Las tildes, una por una

Nunca sustituyas una palabra ambigua sin mirar sus ocurrencias reales. Casos que un corrector
automático estropea y tú no debes:

- *"una seria conversación"* es adjetivo, no condicional. Otras seis ocurrencias sí eran *sería*.
- *"me pregunto qué valor tengo"* es presente, correcto. Sólo se corrige la acotación de diálogo.
- *"Bank of America"* es nombre propio inglés: no lleva tilde. Un `America → América` global
  introduce errores nuevos.

Al terminar, **enumera al autor los casos que decidiste NO tocar y por qué**. Es donde se ve que
el trabajo está hecho con criterio.

### El canon: preguntar, no elegir

El scanner agrupa los nombres **por parecido de letras**, así que a veces junta dos cosas distintas
(en un libro real, «Energodar», una ciudad, con «Energía», una palabra corriente). Antes de nada,
mira cada grupo en el texto (con Read sobre el fichero de párrafos, buscando cada forma):

- Si son **dos cosas distintas** (una ciudad y una palabra, dos personajes con nombres parecidos),
  no es un problema de canon: descártalo y no se lo cuentes al autor como fallo.
- Si es **el mismo nombre escrito de dos maneras**, presenta las variantes con su frecuencia y
  **pregunta**, aunque una sea claramente mayoritaria: el error puede ser el que más aparece.
- Si no queda ninguna variante real, no hay nada de canon: no lo menciones ni lo pongas como
  pendiente en el acta.

Y avisa de las erratas en sitios sensibles — en un caso real, la errata de un nombre estaba en la
última línea del libro.

### Los cortes de escena

Decidir dónde termina una escena es de autor. Propón puntos de corte capítulo a capítulo, con la
primera frase de cada escena nueva, y que los valide. Prioriza los capítulos con cero cortes y
varios saltos de tiempo o lugar.

## 3. Escribir el lote

Con Write, en la ruta de `Lote:` del paso 1. Si ahí hay un lote de un intento anterior, léelo
primero y escríbelo entero de nuevo. Una lista JSON, un cambio por elemento:

```json
[
  {"op": "reemplazar", "parrafo": 12, "huella": "…la del párrafo, tal cual…",
   "buscar": "--No sé --dijo", "reemplazar": "—No sé —dijo",
   "autor": "Fase 0 · ortotipografía", "motivo": "raya de diálogo"},
  {"op": "insertar_despues", "parrafo": 40, "huella": "…",
   "texto": "* * *",
   "autor": "Fase 0 · cortes de escena", "motivo": "corte validado por el autor"}
]
```

- `parrafo`: el `i` del fichero de párrafos. `huella`: la suya, copiada tal cual (si es `null`, no
  pongas la clave).
- `buscar`: un trozo que aparezca **una sola vez** en ese párrafo. Si se repite, alárgalo.
- `reemplazar`: **siempre presente**. Vacío (`""`) borra lo buscado, y por eso un lote al que le
  falte esa clave se rechaza entero.
- Para un corte de escena: `insertar_despues` con `texto` (una cadena o una lista de párrafos);
  con `"antes": true` se pone delante del párrafo.
- `autor`: uno por tipo de corrección — `Fase 0 · ortotipografía`, `Fase 0 · tildes`,
  `Fase 0 · canon de nombres`, `Fase 0 · cortes de escena`. Así el autor acepta «ortotipografía»
  entero y se detiene solo en «canon de nombres».
- Con `SOLO=` distinto de `todo`, el lote lleva únicamente ese apartado.

Si no hay nada que cambiar, no escribas ningún lote ni sigas: dilo en dos líneas.

## 4. Aplicar, marcado y por autor — un bloque, una sola vez

El bloque ensaya primero el lote entero y solo escribe si entra todo.

```bash
[ -z "${ARGUMENTS:-}" ] && ARGUMENTS="$(cat "/tmp/humanink/args-$PPID" 2>/dev/null)"
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/../.." 2>/dev/null && pwd)}"; [ -d "$ROOT/scripts" ] || ROOT="$HOME/.humanink"
eval "$(python3 "$ROOT/scripts/hi-args.py" "$ARGUMENTS")"
CARPETA="$(python3 "$ROOT/scripts/hi-capitulos.py" "$FOLDER" --libro)"; CARPETA="${CARPETA:-$FOLDER}"
DEST="$CARPETA"; [ -f "$DEST" ] && DEST="$(dirname "$DEST")"
SOLO="$(printf '%s' "$ARGUMENTS" | grep -oE -- '--solo[ =]+[^ ]+' | head -1 | sed -E 's/^--solo[ =]+//' | tr -d "\"'" | sed 's/í/i/g')"
if [ "$SOLO" = "encabezados" ]; then
  echo "Con --solo encabezados no se crea ninguna versión: el motor no cambia estilos. Dale al autor la lista de capítulos."
  exit 0
fi

HI_SOURCE=""; HI_OUT=""
eval "$(bash "$ROOT/scripts/next-output.sh" --sh --con-capitulo "$FOLDER" "")"
if [ -z "$HI_SOURCE" ] || [ -z "$HI_OUT" ]; then
  echo "✗ PARAR: no sé con qué fichero trabajar ni dónde guardar la versión siguiente. Mira el aviso de arriba. No se aplica nada."
  exit 1
fi
if [ -e "$HI_OUT" ] || [ -L "$HI_OUT" ]; then
  echo "✗ PARAR: $HI_OUT ya existe y no se escribe encima. No se aplica nada."
  exit 1
fi
MARCAS="$(python3 "$ROOT/scripts/ooxml/docxtc.py" "$HI_SOURCE" inventario | sed -n -E 's/.*"marcas": *([0-9]+).*/\1/p' | head -1)"
if [ "$MARCAS" != "0" ]; then
  echo "✗ PARAR: $(basename "$HI_SOURCE") tiene cambios sin aceptar, o no se puede leer. Que el autor los acepte o los rechace en Word y lo guarde como versión nueva. No se aplica nada."
  exit 1
fi
LOTE="$DEST/.reescritura/lote-fase0-$(basename "${HI_OUT%.docx}").json"
if [ ! -f "$LOTE" ]; then
  echo "✗ No hay lote en $LOTE. Escríbelo (paso 3) y vuelve a pasar este bloque."
  exit 1
fi
# Un cambio sin la clave «reemplazar» borraría lo buscado sin avisar: se mira antes de nada.
python3 -X utf8 -c 'import json,sys
def no(motivo):
    print("✗ " + motivo + " No se ha escrito nada.")
    sys.exit(1)
try:
    lote = json.load(open(sys.argv[1], encoding="utf-8"))
except ValueError as e:
    no(f"El lote no es JSON válido: {e}.")
if not isinstance(lote, list) or not lote:
    no("El lote tiene que ser una lista con algún cambio.")
mal = [n for n, c in enumerate(lote, 1)
       if not isinstance(c, dict) or (c.get("op", "reemplazar") == "reemplazar" and "reemplazar" not in c)]
if mal:
    no(f"Hay cambios sin la clave «reemplazar» (los número {mal[:20]}): sin ella, lo buscado se borraría.")' "$LOTE" || exit 1
if ! python3 "$ROOT/scripts/ooxml/intervene.py" "$HI_SOURCE" --lote "$LOTE" --marcado --dry-run; then
  echo "✗ PARAR: hay cambios del lote que no entran (arriba dice cuáles). No se ha escrito nada: corrige el lote."
  exit 1
fi

python3 "$ROOT/scripts/ooxml/intervene.py" "$HI_SOURCE" "$HI_OUT" --lote "$LOTE" --marcado --activar-track
APLICADO=$?; echo "APLICADO=$APLICADO"
if [ ! -f "$HI_OUT" ]; then
  echo "✗ No se ha creado $(basename "$HI_OUT"). Tu versión sigue siendo $(basename "$HI_SOURCE")."
  exit 1
fi
python3 "$ROOT/scripts/ooxml/verify_docx.py" "$HI_OUT" --base "$HI_SOURCE"; VERIFICADO=$?
echo "VERIFICADO=$VERIFICADO"
# Los enlaces del índice de Word (_Toc…) que ya venían rotos en el libro de partida no se avisan:
# verify_docx.py los descuenta con --base (3-dic-2026).
if [ "$APLICADO" -ne 0 ] || [ "$VERIFICADO" -ne 0 ]; then
  # Una versión que no vale no puede quedar como la última. Se aparta con su lote, sin pisar nada.
  APARTE="$DEST/.reescritura/no-valen"; mkdir -p "$APARTE"
  for F in "$HI_OUT" "$LOTE"; do
    NOMBRE="$(basename "$F")"; FINAL="$APARTE/$NOMBRE"; i=2
    while [ -e "$FINAL" ] || [ -L "$FINAL" ]; do FINAL="$APARTE/${NOMBRE%.*} ($i).${NOMBRE##*.}"; i=$((i+1)); done
    mv -n "$F" "$FINAL"; echo "Apartado: $FINAL"
  done
  echo "✗ La versión no vale. Tu versión sigue siendo $(basename "$HI_SOURCE")."
  exit 1
fi
bash "$ROOT/scripts/hi-log.sh" awos-fase0 "Fase 0 · produccion y canon" "$DEST" "fase0" "${_AWOS_TOK_IN:-0}" "${_AWOS_TOK_OUT:-0}"
# El acta se escribe en un borrador escondido; el autor solo recibe el Word.
echo "Escribe el acta en: $(python3 "$ROOT/scripts/hi-libre.py" borrador "$DEST/informes/acta-fase0")"
```

- Si el ensayo dice que algo no entra, corrige el lote y vuelve a pasar el bloque, **dos veces como
  mucho**. Si sigue sin entrar, dilo.
- Si sale «✗ La versión no vale», **no la des por hecha**: di qué ha fallado, en consecuencias y no
  en jerga. La versión queda apartada y la anterior sigue intacta.
- Cuando ha salido bien, no lo pases otra vez: la versión nueva ya sería el origen.
- «✓ enlaces con destino — N enlaces rotos que ya venían así en el original» son marcas del índice
  de Word que el libro de partida ya traía rotas: **no se lo cuentes al autor como un fallo**. Un ⚠ de
  «enlaces a marcadores que no existen: _Toc…» sí es nuevo de esta limpieza: dilo.
  Si te manda a correr `scripts/ooxml/verify_docx.py` con ruta relativa, usa
  `python3 "$ROOT/scripts/ooxml/verify_docx.py" "<versión>" --base "<origen>"`, con la ruta absoluta.

## 5. Acta de ejecución

El acta es el documento que justifica cada decisión si alguien pregunta dentro de un año: una tabla
por bloque con qué se hizo, cuántos casos, qué queda pendiente y por qué.

1. Escríbela con Write, en Markdown, en la ruta de «Escribe el acta en:» (es un borrador que no ve
   el autor: él solo recibe el Word).
2. Pasa este bloque: la convierte a Word en `informes/` sin pisar la de otra vez, y borra el borrador.

```bash
[ -z "${ARGUMENTS:-}" ] && ARGUMENTS="$(cat "/tmp/humanink/args-$PPID" 2>/dev/null)"
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/../.." 2>/dev/null && pwd)}"; [ -d "$ROOT/scripts" ] || ROOT="$HOME/.humanink"
eval "$(python3 "$ROOT/scripts/hi-args.py" "$ARGUMENTS")"
CARPETA="$(python3 "$ROOT/scripts/hi-capitulos.py" "$FOLDER" --libro)"; CARPETA="${CARPETA:-$FOLDER}"
DEST="$CARPETA"; [ -f "$DEST" ] && DEST="$(dirname "$DEST")"
# El borrador ya escrito (el último de la carpeta escondida); pedir otro nombre aquí daría uno que aún no existe.
ACTA="$(ls -t "$DEST/informes/.humanink/borradores/"acta-fase0*.md 2>/dev/null | head -1)"
if [ -z "$ACTA" ] || [ ! -f "$ACTA" ]; then
  echo "✗ No hay acta escrita. Escríbela en el borrador que te dijo «Escribe el acta en:» antes de convertirla."
  exit 1
fi
bash "$ROOT/scripts/hi-a-word.sh" "$ACTA" "Fase 0 · acta"
```

## 6. Cerrar en el chat

```
🧹 **Fase 0 completada**

Rayas de diálogo: [N] · Tildes: [N] · Comillas: [N] · Canon: [N] entidades
Cortes de escena: [N] en [N] capítulos
Encabezados sin estilo (los pone el autor en Word): [lista de capítulos]

Build: [fichero] · anterior intacto
Verificación: ✅  ·  Autores de revisión: [lista]
Acta: [fichero]

En Word: Revisar → Mostrar marcas → Personas para aceptar por bloques.
⚠️ Decidido NO tocar: [los casos ambiguos, con su motivo]

Siguiente: `/humanink:pasada [carpeta]` (si el libro va por capítulos, la ruta del capítulo)
```

## Reglas

- **Nada se sobrescribe.** Una versión nueva cada vez, numerada hacia arriba.
- Ningún cambio en firme: todo marcado, siempre.
- Ninguna sustitución global sobre palabra ambigua sin comprobar sus ocurrencias.
- El canon lo decide el autor; tú presentas las variantes con datos.
- Si el manuscrito ya está limpio, dilo en dos líneas y no inventes trabajo.
