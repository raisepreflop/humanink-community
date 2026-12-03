---
name: fase0
description: "Fase Cero — la limpieza mecánica que precede a cualquier reescritura: rayas de diálogo según la norma tipográfica, comillas rectas a angulares, puntos suspensivos, tildes que faltan de forma sistemática, canon de entidades (nombres que bailan entre grafías), y cortes de escena donde no los hay; y avisa de los capítulos sin estilo de encabezado. Todo con control de cambios agrupado por autor de revisión, para aceptar o rechazar cientos de correcciones de un clic. Es el paso con más efecto por esfuerzo de una reescritura y no exige ninguna decisión creativa. Úsalo antes de empezar una reescritura, o cuando el autor pida limpiar, normalizar o arreglar la producción de un manuscrito."
allowed-tools: Bash, Read, Write
argument-hint: "<carpeta, manuscrito.docx o capítulo.docx> [--solo ortotipografia|canon|encabezados|cortes]"
disable-model-invocation: true
model: sonnet
effort: medium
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
# Fase 0 — producción y canon

## Qué es

Lo mecánico, antes de lo creativo. No requiere ninguna decisión de autor y es **la fase de mayor
impacto por unidad de esfuerzo de todo el proceso**: un manuscrito con las rayas mal, los nombres
bailando y sin cortes de escena se lee como un borrador aunque la novela sea buena.

Va **siempre con control de cambios**, agrupado por autor de revisión. Son cientos o miles de
correcciones: nadie las revisa una a una, pero rechazar "ortotipografía" en bloque es un clic.

El usuario ha indicado: $ARGUMENTS

Ahora lee **`references/workflow.md`** y ejecútalo paso a paso.
