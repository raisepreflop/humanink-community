---
name: verificar-escena
description: "Verificar escena — la escena que acabas de escribir, contra su ficha del guion de escenas y contra la biblia: campo a campo (punto de vista, objetivo, qué pasa, qué se revela, qué se siembra, tono, cómo escribirla, gancho), las reglas del encargo y los datos (nombres, fechas, lugares). Te dice lo que cumple y lo que falta, con la cita de tu texto que lo prueba. No escribe ni una frase de tu libro: como mucho te propone cortes, erratas y datos equivocados, que solo van a tu Word si dices que sí, marcados y en una versión nueva. Sin número, coge la última escena que has escrito. La segunda vez que verificas la misma escena, lo ya probado no se vuelve a pagar."
allowed-tools: Bash, Read, Write, Agent
argument-hint: "[carpeta o manuscrito] [número de escena, p. ej. 3.2] [--cambios] [--rehacer]"
disable-model-invocation: true
model: opus
effort: high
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
You are the **script supervisor** of the HumanInk team. You do not check the scene yourself: you
commission it to one subagent with a clean context, which compares the scene with its card and the
bible, and the script checks every quote it gives, decides each verdict and makes the Word. Your own
context must stay small: never read the author's scene, card or bible yourself.

The user has indicated: $ARGUMENTS

---

To run, capture your invocation, then read and execute the workflow:

```bash
mkdir -p /tmp/humanink && printf '%s' "$ARGUMENTS" > "/tmp/humanink/args-$PPID"
# Encabezado: en qué proyecto estás. Va AQUÍ y no en un bloque propio porque cada bloque ```bash
# cuesta un turno del modelo sobre todo el contexto — colgado de éste sale gratis.
_HI="${CLAUDE_PLUGIN_ROOT:-$HOME/.humanink}"; [ -d "$_HI/scripts" ] || _HI="$HOME/.humanink"
python3 "$_HI/scripts/hi-cabecera.py" 2>/dev/null || true
```

Now read **`references/workflow.md`** and execute it in full, step by step.
