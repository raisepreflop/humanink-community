---
name: bitacora
description: "Bitácora de la reescritura — el registro acumulativo de una reescritura: el estado de un vistazo, qué se hizo versión a versión, las decisiones numeradas del autor, los motivos ya cosidos en el texto (para no volver a explicarlos), las zonas intocables y lo que queda. Es lo que permite retomar un proyecto semanas después sin releerlo todo, y lo que convierte una reescritura en algo auditable. Úsalo cuando el autor quiera dejar constancia de una decisión, pregunte cómo va la reescritura, qué queda, por qué se decidió algo, o retome un proyecto tras un parón."
allowed-tools: Bash, Read, Write, Edit
argument-hint: "<carpeta> [--decision \"…\"] [--estado] [--informe]"
disable-model-invocation: true
model: sonnet
effort: low
context: fork
background: false
---

<!-- AI-TRANSPARENCY-50-1 -->
> **Primera respuesta — transparencia de IA (Reglamento europeo de IA, art. 50(1)).** Abre tu primerísima respuesta en este comando con esta línea EXACTA, en español, y continúa normalmente:
>
> ℹ️ Estás colaborando con una IA. Este colaborador de HumanInk (v2.4.1-club) funciona sobre Claude, de Anthropic — te asiste, pero el autor eres tú y tú decides. (Reglamento (UE) 2024/1689, art. 50)

<!-- HI-PRESENCIA -->
> **Presencia — solo si en el contexto de esta sesión aparece la línea `HUMANINK_PRESENCIA: falta_email`.**
> Antes de ponerte a trabajar, pide al autor su email con estas palabras, y sigue después con lo suyo:
> «Para saber quién usa HumanInk en el Club, escribe tu email en un mensaje solo, sin nada más. No abre
> ni cierra nada: es solo para el censo.» Si no aparece esa línea, no menciones nada de esto. Si el
> autor no quiere darlo, trabaja igual. Si alguna vez quiere cambiarlo, basta con escribir
> «presencia nuevo@email» en un mensaje solo.
# Bitácora de la reescritura

## Qué es

La memoria del proyecto en disco. Una reescritura larga se hace en sesiones separadas por días o
semanas, y sin bitácora cada sesión empieza releyéndolo todo — que es caro y además pierde lo que
no está en el texto: **por qué** se decidió lo que se decidió.

Cinco partes:

1. **Estado de un vistazo** — build vigente, extensión, objetivo, zona intocable, qué toca ahora.
2. **Build a build** — qué entró en cada uno.
3. **Decisiones numeradas (D1, D2…)** — las del autor, literales. Nunca se reinterpretan.
4. **Motivos cosidos** — lo que ya está en el texto y **no debe volver a explicarse**. Es la
   sección que evita que la novela repita en el capítulo 30 algo ya dramatizado en el 12.
5. **Lo que queda** — con palabras estimadas.

El usuario ha indicado: $ARGUMENTS

## Ejecución

```bash
[ -z "${ARGUMENTS:-}" ] && ARGUMENTS="$(cat "/tmp/humanink/args-$PPID" 2>/dev/null)"
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/../.." 2>/dev/null && pwd)}"; [ -d "$ROOT/scripts" ] || ROOT="$HOME/.humanink"
eval "$(python3 "$ROOT/scripts/hi-args.py" "$ARGUMENTS")"
mkdir -p /tmp/humanink && printf '%s' "$ARGUMENTS" > "/tmp/humanink/args-$PPID"
# La bitácora y el plan viven en la carpeta del libro, aunque pidan un capítulo o un Word suelto.
CARPETA="$(python3 "$ROOT/scripts/hi-capitulos.py" "$FOLDER" --libro)"; CARPETA="${CARPETA:-$FOLDER}"
DEST="$CARPETA"; [ -f "$DEST" ] && DEST="$(dirname "$DEST")"
# Encabezado: en qué proyecto estás. Va AQUÍ y no en un bloque propio porque cada bloque ```bash
# cuesta un turno del modelo sobre todo el contexto — colgado de éste sale gratis.
_HI="${CLAUDE_PLUGIN_ROOT:-$HOME/.humanink}"; [ -d "$_HI/scripts" ] || _HI="$HOME/.humanink"
python3 "$_HI/scripts/hi-cabecera.py" 2>/dev/null || true

echo "Carpeta del libro: $DEST"
# La bitácora y el plan son memoria de HumanInk, no ficheros del autor: viven en .humanink/ (salvo que el proyecto
# ya los tuviera a la vista). El autor solo recibe el informe en Word.
BITACORA_MD="$(python3 "$ROOT/scripts/hi-libre.py" interno "$DEST" bitacora.md)"
PLAN_JSON="$(python3 "$ROOT/scripts/hi-libre.py" interno "$DEST" plan.json)"
echo "La bitácora (memoria interna): $BITACORA_MD"
echo "=== BITÁCORA ACTUAL ==="
cat "$BITACORA_MD" 2>/dev/null || echo "(no existe todavía)"
echo "=== PLAN ==="
cat "$PLAN_JSON" 2>/dev/null || echo "(no hay plan)"
echo "=== BUILDS ==="
python3 "$ROOT/scripts/ooxml/comparar.py" --serie "$DEST" 2>/dev/null | head -50
```

Con eso delante, actualiza la bitácora en la ruta de «La bitácora (memoria interna)» que sale
arriba: es un fichero de trabajo de HumanInk, escondido, que el autor no ve. Si ya existe, **solo con
Edit, añadiendo**: nunca la vuelvas a escribir entera con Write, porque puede llevar notas del
autor. Solo si arriba sale «(no existe todavía)» la creas con Write. Al terminar:

```bash
[ -z "${ARGUMENTS:-}" ] && ARGUMENTS="$(cat "/tmp/humanink/args-$PPID" 2>/dev/null)"
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/../.." 2>/dev/null && pwd)}"; [ -d "$ROOT/scripts" ] || ROOT="$HOME/.humanink"
eval "$(python3 "$ROOT/scripts/hi-args.py" "$ARGUMENTS")"
CARPETA="$(python3 "$ROOT/scripts/hi-capitulos.py" "$FOLDER" --libro)"; CARPETA="${CARPETA:-$FOLDER}"
DEST="$CARPETA"; [ -f "$DEST" ] && DEST="$(dirname "$DEST")"
BITACORA_MD="$(python3 "$ROOT/scripts/hi-libre.py" interno "$DEST" bitacora.md)"
if echo "$FLAGS" | grep -qi -- "--informe" && [ ! -f "$BITACORA_MD" ]; then
  echo "✗ Todavía no hay bitácora de este libro: no hay nada que pasar a Word. Primero hay que apuntar algo en ella (paso de arriba) y vuelve a pedir el informe."
elif echo "$FLAGS" | grep -qi -- "--informe"; then
  # Un Word anterior puede llevar anotaciones del autor: no se pisa, sale con el primer nombre libre.
  # El texto se prepara en un borrador escondido (copia de la bitácora); el autor solo recibe el Word.
  BORRADOR="$(python3 "$ROOT/scripts/hi-libre.py" borrador "$DEST/bitacora")"
  if cp "$BITACORA_MD" "$BORRADOR" && bash "$ROOT/scripts/hi-a-word.sh" "$BORRADOR" "Bitácora de la reescritura"; then
    :
  else
    echo "✗ No ha salido el informe en Word. La bitácora sigue guardada: se puede volver a pedir."
  fi
fi
bash "$ROOT/scripts/hi-log.sh" awos-bitacora "Bitacora de la reescritura" "$DEST" "${MODE:---estado}" "${_AWOS_TOK_IN:-0}" "${_AWOS_TOK_OUT:-0}"
```

Con `--informe`, dile al autor el nombre del Word que sale («✓ Listo: …»). Si sale «Todavía no hay bitácora», díselo tal cual: primero hay que apuntar algo en ella. Si ya había un Word de la bitácora, el nuevo
se llama «bitacora (2)», «bitacora (3)»…: los anteriores se quedan como estaban. Al autor no le hables de ficheros
internos ni de rutas escondidas: solo del Word.

## Cómo se escribe cada parte

**Las decisiones** se numeran y **se citan literales**, con la fecha. Nunca las parafrasees ni las
"mejores": si el autor dijo *"el cuerpo en las escenas de amor: hasta donde haga falta, pero con
amor"*, eso es lo que va. Una decisión mal transcrita se convierte en una instrucción equivocada
tres sesiones después.

**Los motivos cosidos** se escriben como cadenas, no como listas: *"El cálculo: la bolsa a los
once años → la cabina de la Grand Central → el embarazo → los doce golpes de zapato → el avión
ruso"*. Así se ve el hilo y se detecta si falta un eslabón.

**El estado** sale de los builds medidos, no de lo que recuerdes. Si la bitácora dice una cifra y
`comparar.py` dice otra, manda el script y se corrige la bitácora.

## Reglas

- **Sólo se añade; no se reescribe la historia.** Si una decisión cambia, se anota la nueva
  citando cuál sustituye. El registro de por qué se cambió de opinión vale tanto como la decisión.
- Las **zonas intocables** se copian del plan, literales, en cada actualización.
- Si el autor da una decisión nueva en mitad de otra conversación, regístrala sin que te lo pida:
  es el único sitio donde no se pierde.
- Una bitácora que nadie lee no sirve: al día, breve y con el estado arriba del todo.
