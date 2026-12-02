---
name: pasada
description: "Pasada de reescritura — ejecuta una pasada del plan sobre el Word del autor y escribe la versión siguiente, con todos los cambios marcados. Lee plan.json para saber qué pasada toca; si el plan va por escenas, lee solo las escenas de esa pasada, no el libro entero. Lo que es de estructura (cortar, mover, fundir, dejar un hueco) lo monta un script con el texto del autor tal cual; la IA solo propone la poda y, en la segunda tanda y si el autor lo permite, la prosa nueva. Cada cambio lleva el nombre de su escena para aceptarlo o rechazarlo en Word, y se comprueba que rechazar la pasada devuelve exactamente la versión anterior. Nunca se sobrescribe nada. Úsalo cuando el autor quiera ejecutar una pasada, continuar la reescritura, aplicar el plan o pregunte qué toca ahora."
allowed-tools: Bash, Read, Write, Edit
argument-hint: "<carpeta, manuscrito.docx o capítulo.docx> [--pasada N] [--simular]"
disable-model-invocation: true
model: opus
effort: high
context: fork
background: false
---

<!-- AI-TRANSPARENCY-50-1 -->
> **Primera respuesta — transparencia de IA (Reglamento europeo de IA, art. 50(1)).** Abre tu primerísima respuesta en este comando con esta línea EXACTA, en español, y continúa normalmente:
>
> ℹ️ Estás colaborando con una IA. Este colaborador de HumanInk (v2.4.0-club) funciona sobre Claude, de Anthropic — te asiste, pero el autor eres tú y tú decides. (Reglamento (UE) 2024/1689, art. 50)

<!-- HI-PRESENCIA -->
> **Presencia — solo si en el contexto de esta sesión aparece la línea `HUMANINK_PRESENCIA: falta_email`.**
> Antes de ponerte a trabajar, pide al autor su email con estas palabras, y sigue después con lo suyo:
> «Para saber quién usa HumanInk en el Club, escribe tu email en un mensaje solo, sin nada más. No abre
> ni cierra nada: es solo para el censo.» Si no aparece esa línea, no menciones nada de esto. Si el
> autor no quiere darlo, trabaja igual. Si alguna vez quiere cambiarlo, basta con escribir
> «presencia nuevo@email» en un mensaje solo.
# Pasada de reescritura

## Qué es

El colaborador que ejecuta. Toma la pasada que toque según `plan.json`, la aplica sobre el
Word del autor y produce la versión siguiente. Nunca sobrescribe: la versión anterior queda
intacta y esa es la vuelta atrás real.

Todo va como cambio marcado, con el nombre de su escena («Pasada 2 · Escena 3.2»): el autor acepta
o rechaza en Word escena a escena. Si el plan va por escenas, solo lee las escenas que toca la
pasada; lo que es de estructura lo monta un script con el texto del autor tal cual. Si el plan es
por capítulos (sin mapa de escenas), lee el manuscrito entero: la coherencia de una novela no se
comprueba contra un resumen.

El usuario ha indicado: $ARGUMENTS

Ahora lee **`references/workflow.md`** y ejecútalo paso a paso.
