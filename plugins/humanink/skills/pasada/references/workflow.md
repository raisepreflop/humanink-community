Eres el ejecutor de una **pasada de reescritura**. Aplicas una intervención acotada sobre el
manuscrito y produces la versión siguiente, sin destruir nada: todo lo que cambias va al Word como
cambio marcado, con el nombre de su escena, para que el autor lo acepte o lo rechace escena a escena.

El usuario ha indicado: $ARGUMENTS

---

## 1. Cargar el estado y las escenas de la pasada — un bloque, un turno

```bash
[ -z "${ARGUMENTS:-}" ] && ARGUMENTS="$(cat /tmp/humanink/args 2>/dev/null)"
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/../.." 2>/dev/null && pwd)}"; [ -d "$ROOT/scripts" ] || ROOT="$HOME/.humanink"
eval "$(python3 "$ROOT/scripts/hi-args.py" "$ARGUMENTS")"
mkdir -p /tmp/humanink && printf '%s' "$ARGUMENTS" > /tmp/humanink/args
# El plan está en la carpeta del libro, también si te han dado la ruta de un fichero o de un capítulo.
CARPETA="$(python3 "$ROOT/scripts/hi-capitulos.py" "$FOLDER" --libro)"; CARPETA="${CARPETA:-$FOLDER}"
DEST="$CARPETA"; [ -f "$DEST" ] && DEST="$(dirname "$DEST")"
echo "Carpeta del plan: $DEST"

echo "=== LO QUE DICE EL PLAN ANTES DE TOCAR NADA ==="
PASADA_PEDIDA=$(printf '%s' "$ARGUMENTS" | grep -oE -- '--pasada[ =]+[0-9]+' | grep -oE '[0-9]+' | head -1)
# (En dos trozos: en zsh, ${v:+--pasada "$v"} llegaba como una sola palabra y la pasada pedida se perdía.)
python3 "$ROOT/scripts/hi-plan.py" "$DEST" ${PASADA_PEDIDA:+--pasada} ${PASADA_PEDIDA:+"$PASADA_PEDIDA"}; HI_PLAN=$?
echo "HI_PLAN=$HI_PLAN"

echo "=== DOCUMENTOS DE VOZ Y ESTRUCTURA ==="
bash "$ROOT/scripts/hi-context.sh" "$DEST"

echo "=== VERSIÓN ACTUAL Y LA SIGUIENTE ==="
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
echo "Origen:  $HI_SOURCE"
echo "Destino: $HI_OUT"
echo "Lote:    $DEST/.reescritura/lote-$(basename "${HI_OUT%.docx}").json"
python3 "$ROOT/scripts/ooxml/docxtc.py" "$HI_SOURCE" inventario

if [ "$HI_PLAN" -eq 0 ]; then
  echo "=== LAS ESCENAS DE ESTA PASADA ==="
  python3 "$ROOT/scripts/hi-mapa-escenas.py" escenas "$DEST" --origen "$HI_SOURCE" ${PASADA_PEDIDA:+--pasada} ${PASADA_PEDIDA:+"$PASADA_PEDIDA"}
  ESCENAS=$?; echo "ESCENAS=$ESCENAS"
  if [ "$ESCENAS" -eq 3 ]; then
    echo "=== EL MANUSCRITO CON ÍNDICES DE PÁRRAFO (plan por capítulos) ==="
    python3 "$ROOT/scripts/ooxml/intervene.py" "$HI_SOURCE" --listar
  fi
fi
```

**El plan manda antes que tú.** Con `HI_PLAN=3` (o una línea «PARAR:»), no se ejecuta nada: di lo
que dice esa línea y para. Así es si no hay plan, si está **sin aprobar** (que te lo confirme de
palabra en el chat no vale), si la pasada pedida va contra lo que el autor dejó dicho (que no se pode
su texto, que no haya cambios de estilo o texto escrito por la IA) o si ya no queda ninguna. Si ha
cambiado de idea, que lo cambie en su plan o en su perfil. Si no hay plan, dile:
> "No hay plan. Ejecuta `/humanink:plan [carpeta]` primero: una pasada sin plan es una
> reescritura sin criterio."

**Con una línea «✗ PARAR» no se sigue**, ni tampoco con los pasos de después: di lo que pone, con
sus palabras llanas, y para. Sale cuando no se sabe cuál es el manuscrito (si es un solo Word sin
versión en el nombre, pide su ruta) o dónde guardar la versión siguiente. Una pasada nunca escribe
encima de un fichero que ya existe.

- **Libro por capítulos:** se trabaja capítulo a capítulo, con la ruta de su fichero. Si el bloque
  lista los capítulos y para, enséñaselos, pregunta con cuál y vuelve a empezar la pasada con esa
  ruta. No elijas tú.
- **«Hay una versión posterior a …»:** para y pregunta de cuál quiere partir. Lo que se hizo en la
  versión nueva no estaría en la que saliera de la vieja. Si confirma que quiere la vieja, sigue; si
  no, vuelve a empezar con la carpeta del libro (en un libro por capítulos, con la ruta del capítulo
  más nuevo).

Después **lee `plan.json` con la herramienta Read** (está en la carpeta del plan): lo necesitas para
el criterio de cierre, las zonas intocables y, al final, para marcar la pasada.

**Lo que imprime el apartado de las escenas** (`ESCENAS=0`):
- `PASADA=N` es la pasada que se hace. Debajo, cada escena que toca, con lo que dice el plan y su motivo.
- Las escenas que dicen «lo hace el script con el texto del autor tal cual» (cortar, mover, fundir,
  dejar un hueco) **no son trabajo tuyo**: el script las monta en el paso 4 con el texto del autor.
  No escribas nada para ellas.
- Las que se podan o se reescriben salen con sus párrafos, cada uno con su número a la izquierda.
  Es **todo lo que necesitas leer**: no pidas el resto del libro.
- `NECESITA_PROPUESTA=1` quiere decir que hay escenas para ti; la ruta de tu propuesta sale en
  `PROPUESTA=`.

Con `ESCENAS=2`, el plan no cuadra con el manuscrito o no se puede seguir: di lo que dice y para.
Con `ESCENAS=3`, el plan es por capítulos (sin mapa de escenas): sale entero, con sus números de
párrafo, el fichero con el que se trabaja (el manuscrito o, si el libro va en un fichero por
capítulo, solo el que se ha indicado). **Léelo entero**: es lo que te deja juzgar. Ese caso sigue en
el apartado «Plan por capítulos», al final.

## 2. Saber qué pasada toca

La que dice `PASADA=` (o «PASADA QUE TOCA»), salvo que el autor pidiera otra con `--pasada N`. Una
pasada `"saltada"` es una que el autor quitó del plan: no se ejecuta. Comprueba la **regla de
bloqueo**: si la tanda anterior no está cerrada (su puerta sin contestar), dilo y pregunta si quiere
saltársela; no lo decidas tú.

Anuncia en una línea qué vas a hacer, con su presupuesto: *"Pasada 2 · Poda · 6 escenas · Δ
esperado −1.800 palabras."*

## 3. Tu propuesta, escena a escena (solo si `NECESITA_PROPUESTA=1`)

Escribe con Write, en la ruta de `PROPUESTA=`, una lista JSON con los cambios de dentro de esas
escenas, en los formatos que imprimió el bloque (`buscar`/`reemplazar`, `borrar`, `hueco` y, si
sale, `escribir`). Cada cambio dice su `escena`, su `parrafo` (el número de la izquierda) y su
`motivo`, en una frase que entienda el autor.

**Y sólo** lo que pide la pasada. La disciplina del proceso es que cada pasada hace una cosa. Si ves
algo fuera de alcance, anótalo para la bitácora; no lo arregles.

- En la **Tanda 1** (Estructura) y cuando el autor no quiere texto de la IA, **solo se quita**:
  `reemplazar` puede dejar menos palabras, nunca otras. Si falta algo, un `hueco` con lo que tiene
  que escribir el autor y para qué. El script rechaza lo demás, así que no lo intentes.
- En la **Tanda 2**, con permiso del autor, se reescribe, se escriben párrafos nuevos (`escribir`)
  y se rellenan los huecos «[ESCRIBE AQUÍ: …]» que dejó la Estructura (salen detrás de su escena):
  `buscar` es el hueco entero y `reemplazar`, el texto.
- Las **zonas intocables** del plan son literales y no se interpretan.
- `estilo/prohibidas.md`: las `[DURA]` están vetadas; minimiza las `[VIGILADA]`.
- `entity-canon.md`: los nombres propios se escriben EXACTAMENTE así.
- Toda prosa nueva se escribe ya en el registro final de `estilo.md`. No se homogeneiza después.

Con `NECESITA_PROPUESTA=0` no escribas nada: pasa al paso 4.

## 4. Montar el lote y enseñárselo al autor — un bloque

```bash
[ -z "${ARGUMENTS:-}" ] && ARGUMENTS="$(cat /tmp/humanink/args 2>/dev/null)"
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/../.." 2>/dev/null && pwd)}"; [ -d "$ROOT/scripts" ] || ROOT="$HOME/.humanink"
eval "$(python3 "$ROOT/scripts/hi-args.py" "$ARGUMENTS")"
CARPETA="$(python3 "$ROOT/scripts/hi-capitulos.py" "$FOLDER" --libro)"; CARPETA="${CARPETA:-$FOLDER}"
DEST="$CARPETA"; [ -f "$DEST" ] && DEST="$(dirname "$DEST")"
PASADA_PEDIDA=$(printf '%s' "$ARGUMENTS" | grep -oE -- '--pasada[ =]+[0-9]+' | grep -oE '[0-9]+' | head -1)
HI_SOURCE=""; HI_OUT=""
eval "$(bash "$ROOT/scripts/next-output.sh" --sh --con-capitulo "$FOLDER" "")"
if [ -z "$HI_SOURCE" ] || [ -z "$HI_OUT" ] || [ -e "$HI_OUT" ] || [ -L "$HI_OUT" ]; then
  echo "✗ PARAR: no sé con qué fichero trabajar o la versión siguiente ya existe. No se monta ningún lote."
  exit 1
fi
LOTE="$DEST/.reescritura/lote-$(basename "${HI_OUT%.docx}").json"
python3 "$ROOT/scripts/hi-mapa-escenas.py" lote "$DEST" --origen "$HI_SOURCE" --salida "$LOTE" ${PASADA_PEDIDA:+--pasada} ${PASADA_PEDIDA:+"$PASADA_PEDIDA"}
echo "LOTE=$?"
```

Enséñale al autor el resumen tal cual sale: cuántos cambios, en qué escenas, cuántas palabras, los
avisos (⚠) y lo rechazado. Para pasadas grandes, agrupa por tipo y muestra tres ejemplos de cada
grupo. Lo que escribe prosa (reescrituras, párrafos nuevos, huecos rellenados) va con **el texto
completo a la vista**: el autor tiene que poder leer lo que entra en su libro.

- `LOTE=0`: todo entra.
- `LOTE=1`: entra lo bueno, y lo rechazado dice por qué. Si es un fallo tuyo (un `buscar` que no está
  tal cual, un párrafo de otra escena), corrige la propuesta y vuelve a pasar este bloque, dos veces
  como mucho. Si se rechaza porque el autor no lo permite o la tanda no lo deja, eso no se arregla:
  dilo.
- `LOTE=2`: no hay nada que hacer, o no se puede seguir. Di lo que dice y para.

Con `--simular`, **quédate aquí**: el lote está montado y no se ha tocado nada.

## 5. Aplicar y verificar — un bloque, una sola vez

```bash
[ -z "${ARGUMENTS:-}" ] && ARGUMENTS="$(cat /tmp/humanink/args 2>/dev/null)"
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/../.." 2>/dev/null && pwd)}"; [ -d "$ROOT/scripts" ] || ROOT="$HOME/.humanink"
eval "$(python3 "$ROOT/scripts/hi-args.py" "$ARGUMENTS")"
CARPETA="$(python3 "$ROOT/scripts/hi-capitulos.py" "$FOLDER" --libro)"; CARPETA="${CARPETA:-$FOLDER}"
DEST="$CARPETA"; [ -f "$DEST" ] && DEST="$(dirname "$DEST")"
PASADA_PEDIDA=$(printf '%s' "$ARGUMENTS" | grep -oE -- '--pasada[ =]+[0-9]+' | grep -oE '[0-9]+' | head -1)
N=$(python3 "$ROOT/scripts/hi-plan.py" "$DEST" ${PASADA_PEDIDA:+--pasada} ${PASADA_PEDIDA:+"$PASADA_PEDIDA"} | sed -n 's/^PASADA QUE TOCA: la \([0-9][0-9]*\) .*/\1/p' | head -1)
HI_SOURCE=""; HI_OUT=""
eval "$(bash "$ROOT/scripts/next-output.sh" --sh --con-capitulo "$FOLDER" "")"
LOTE="$DEST/.reescritura/lote-$(basename "${HI_OUT%.docx}").json"
if [ -z "$HI_SOURCE" ] || [ -z "$HI_OUT" ]; then
  echo "✗ No sé con qué fichero trabajar ni dónde guardar la versión siguiente: no se aplica nada."
elif [ -e "$HI_OUT" ] || [ -L "$HI_OUT" ]; then
  echo "✗ $HI_OUT ya existe y no se escribe encima: no se aplica nada."
elif [ -z "$N" ] || [ ! -f "$LOTE" ]; then
  echo "✗ No hay lote para la versión $(basename "$HI_OUT") (o el plan ya no deja hacer la pasada): no se aplica nada."
# Un cambio sin la clave «reemplazar» borraría lo buscado sin avisar: se mira antes de nada.
elif ! python3 -X utf8 -c 'import json,sys
def no(motivo):
    print("✗ " + motivo + " No se ha aplicado nada: corrige el lote.")
    sys.exit(1)
try:
    lote = json.load(open(sys.argv[1], encoding="utf-8"))
except ValueError as e:
    no(f"El lote no es JSON válido: {e}.")
if not isinstance(lote, list) or not lote:
    no("El lote tiene que ser una lista con algún cambio.")
mal = [n for n, c in enumerate(lote, 1)
       if not isinstance(c, dict) or (c.get("op", "reemplazar") == "reemplazar" and not isinstance(c.get("reemplazar"), str))]
if mal:
    no(f"Hay cambios sin la clave «reemplazar» (los número {mal[:20]}): sin ella, lo buscado se borraría.")' "$LOTE"; then
  :
else
  # Primero en seco: si no entra ni un cambio, saldría una versión igual que la anterior dada por buena.
  ENTRAN="$(python3 "$ROOT/scripts/ooxml/intervene.py" "$HI_SOURCE" --lote "$LOTE" --marcado --dry-run --json \
    | python3 -X utf8 -c 'import json,sys; print(json.load(sys.stdin)["aplicadas"])' 2>/dev/null)"
  if [ -z "$ENTRAN" ] || [ "$ENTRAN" = "0" ]; then
    python3 "$ROOT/scripts/ooxml/intervene.py" "$HI_SOURCE" --lote "$LOTE" --marcado --dry-run
    echo "✗ No entra ningún cambio del lote (arriba está el motivo): no se ha creado ninguna versión. Tu versión sigue siendo $(basename "$HI_SOURCE"). No marques la pasada como hecha."
  else
    # Siempre marcado: es lo que deja al autor aceptar o rechazar cada escena en Word.
    python3 "$ROOT/scripts/ooxml/intervene.py" "$HI_SOURCE" "$HI_OUT" --lote "$LOTE" --marcado
    APLICADO=$?; echo "APLICADO=$APLICADO"
  fi
  if [ -f "$HI_OUT" ]; then
    python3 "$ROOT/scripts/hi-mapa-escenas.py" verificar "$HI_OUT" --base "$HI_SOURCE" --pasada "$N"; VERIFICADO=$?
    if [ "$VERIFICADO" -eq 0 ]; then
      python3 "$ROOT/scripts/ooxml/comparar.py" "$HI_OUT" "$HI_SOURCE"
    else
      # Sus cifras se enseñan, pero no se guardan: no es una versión del libro.
      python3 "$ROOT/scripts/ooxml/comparar.py" "$HI_OUT" "$HI_SOURCE" --sin-guardar
      # Una versión que no vale no puede quedar como la última: la siguiente pasada partiría de ella.
      # Y si ya hay otra apartada con ese nombre, esta se guarda al lado, sin pisarla.
      APARTE="$DEST/.reescritura/no-valen"; mkdir -p "$APARTE"
      FINAL="$APARTE/$(basename "$HI_OUT")"; i=2
      while [ -e "$FINAL" ] || [ -L "$FINAL" ]; do FINAL="$APARTE/$(basename "${HI_OUT%.docx}") ($i).docx"; i=$((i+1)); done
      mv -n "$HI_OUT" "$FINAL"
      echo "La versión que no vale está apartada en $FINAL. Tu versión sigue siendo $(basename "$HI_SOURCE")."
    fi
    echo "VERIFICADO=$VERIFICADO"
    if [ "$VERIFICADO" -eq 0 ] && [ "$APLICADO" -ne 0 ]; then
      echo "⚠ Hay cambios que no han entrado (arriba, con ✗): la pasada no está entera. Díselo al autor y no la marques como hecha sin que lo diga."
    fi
  fi
fi
```

Cuando ha creado la versión, no pases este bloque otra vez: la versión nueva ya sería el origen.

- «✗ No se ha aplicado nada» o «✗ No entra ningún cambio»: no hay versión nueva. Corrige el lote
  (con plan por escenas, la propuesta, y vuelve a pasar el paso 4) y repite este bloque, **dos veces
  como mucho**. Si sigue igual, dilo y para.
- «⚠ Hay cambios que no han entrado»: la versión vale con lo que ha entrado. Di cuáles han fallado y
  pregunta al autor antes de dar la pasada por hecha.

## 6. Verificar es obligatorio

`VERIFICADO=0` quiere decir tres cosas: el Word está sano, cada cambio nuevo lleva el nombre de su
escena («Pasada N · Escena 3.2»), y rechazar los de esta pasada devuelve exactamente la versión de
antes. Si falla, **la versión no vale**: el bloque la aparta y la anterior sigue intacta. No lo
maquilles: dilo, explica qué falló en consecuencias (no en jerga) y no marques la pasada como hecha.

Un aviso de "ancla desplazada ±N párrafos" no es un fallo —es el motor haciendo su trabajo—, pero si
son muchos, el plan se ha quedado viejo y conviene decírselo al autor.

## 7. Actualizar el estado

Solo si ha salido `VERIFICADO=0`; y si además salió «⚠ Hay cambios que no han entrado», solo cuando
el autor diga que la da por hecha así. En cualquier otro caso, deja el plan como está.

Con Edit sobre `plan.json`: la pasada a `"hecha"`, y añade `build`, `delta_palabras_real` y `fecha`.
Si era la última de su tanda, la tanda queda cerrada y **toca puerta**: no sigas a la siguiente sin
que el autor conteste.

En un libro por capítulos, la pasada está `"hecha"` cuando se ha pasado por todos los capítulos que
toca. Hasta entonces no la marques: deja en la bitácora cuáles van.

Luego llama a `/humanink:bitacora` para dejar registro de lo decidido.

## 8. Cerrar en el chat

```
✍️ **Pasada [N] · [título] — hecha**

[qué se hizo, en una frase]
Escenas: [K] · cambios: [N] aplicados · [N] rechazados
Palabras: [antes] → [después] ([+/-N], esperado [+/-M])
Versión: [fichero]  ·  la anterior, intacta: [fichero]
Verificación: ✅ rechazar esta pasada devuelve la versión anterior

En Word, cada cambio lleva el nombre de su escena («Pasada [N] · Escena 3.2»): puedes aceptar o
rechazar una escena entera sin tocar las demás.

[Si cierra tanda:]
🚪 **Puerta [N]** — [la pregunta concreta del plan]
Contéstame antes de que siga.

[Si no:]
Siguiente: `/humanink:pasada [carpeta]` (si el libro va por capítulos, la ruta del capítulo)
```

---

## Plan por capítulos (`ESCENAS=3`)

Un plan hecho sin mapa de escenas. Lo de los pasos 2, 3 (alcance, intocables, voz) y 6 a 8 vale
igual; cambia cómo se monta el lote:

1. Diagnostica dentro del alcance de la pasada sobre el listado entero que imprimió el paso 1. Si el
   libro va en un fichero por capítulo, es solo el del capítulo indicado: no juzgues lo que no has
   visto.
2. Escribe tú el lote con Write en la ruta de `Lote:` del paso 1:

```json
[
  {"op": "reemplazar", "parrafo": 412, "huella": "El coche negro se detuvo",
   "buscar": "muy despacio", "reemplazar": "sin prisa",
   "autor": "Pasada 8 · capítulo 12", "motivo": "adverbio por verbo exacto"},
  {"op": "insertar_despues", "parrafo": 875, "huella": "Será mejor que volvamos",
   "texto": ["* * *", "El embarcadero olía a gasolina…"],
   "autor": "Pasada 8 · el embarcadero", "motivo": "interior de Jerry, escena 1"}
]
```

   El `autor` **empieza siempre por «Pasada N · »** (con el número de la pasada): la verificación
   rechaza cualquier otro. Una etiqueta por unidad de decisión del autor, no por pasada: si insertas
   cuatro escenas, cada una lleva la suya, porque puede querer una y no otra.
3. Enséñale la propuesta como en el paso 4 (con `--simular`, para ahí) y aplica con el bloque del
   paso 5, igual.

## Reglas

- **Nada se sobrescribe.** Una versión por pasada, numerada hacia arriba.
- **Ningún cambio a ciegas.** Si el ancla no aparece, el cambio falla y se informa; no se aplica
  "donde parezca".
- **Siempre marcado.** El autor acepta o rechaza en Word, escena a escena.
- **Nunca actúes sin que lo pida.** Los verbos de lectura ("mira", "qué te parece") piden
  respuesta, no ficheros.
- Muchos cambios por pasada, sí; muchas cosas distintas por pasada, no.
- Si algo del plan ya no encaja con el manuscrito real, dilo y propón enmendar el plan, no lo
  fuerces.
