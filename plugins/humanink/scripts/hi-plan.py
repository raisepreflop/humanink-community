#!/usr/bin/env python3
"""Qué dice el plan ANTES de ejecutar una pasada (4-oct-2026).

    python3 hi-plan.py <carpeta> [--pasada N]

La skill `pasada` leía `plan.json` con `cat` y decidía ella. Con un plan hecho en el Studio eso deja
dos huecos: el plan puede estar SIN APROBAR (es una lista que el autor aprueba antes de que se toque
su libro) y el autor puede haber dicho que no quiere poda, cambios de estilo o prosa escrita por la
IA. Que eso dependa de que el modelo se fije en un campo del JSON no es una puerta.

Esto lo decide en código, con la misma regla que el Studio (`companion/plan.mjs`: `necesita`,
`conPreferencias`), y lo imprime en frases. Sale con:
    0  hay una pasada que se puede hacer
    3  NO se ejecuta nada (sin plan, sin aprobar, la pasada pedida no se puede, o no queda ninguna)

Las preferencias son las que el Studio dejó escritas en el plan (`preferencias`): desde Cowork no se
ve el perfil del autor, así que vale lo que constaba al escribir el plan.
"""
import json
import os
import re
import sys

# La salida, siempre en UTF-8: Windows la escribe en cp1252 y un «→» tumba el script (ver scripts/ooxml/_utf8.py).
for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")


def necesita(area, x):
    """Los permisos que pide una pasada: lo que declara el plan MÁS lo que se deduce (nunca menos)."""
    s = set(x.get("necesita") or []) if isinstance(x.get("necesita"), list) else set()
    nombre = str((area or {}).get("nombre") or "")
    try:
        delta = float(x.get("delta_esperado"))
    except (TypeError, ValueError):
        delta = 0.0
    if re.search(r"\bpoda\b", nombre, re.I) or delta < 0:
        s.add("poda")
    if re.search(r"\bestilo\b", nombre, re.I):
        s.add("estilo")
    if delta > 0:
        s.add("texto_ia")
    for o in x.get("operaciones") or []:
        if (o or {}).get("texto") == "restar":
            s.add("poda")
        if (o or {}).get("texto") in ("sumar", "modificar_total"):
            s.add("texto_ia")
    return [k for k in ("poda", "estilo", "texto_ia") if k in s]


NO_QUIERE = {"poda": "no quiere que se pode su texto", "estilo": "no quiere cambios de estilo"}


def mirar(plan, pedida=None):
    """Devuelve (codigo, lineas). Puro: se prueba sin disco."""
    if not plan or not plan.get("areas"):
        return 3, ["PARAR: no hay plan. Ejecuta primero el plan: una pasada sin plan es una reescritura sin criterio."]
    lineas = []
    # Solo un `false` escrito es «sin aprobar»: los planes de antes no llevan el campo y valen como siempre.
    if plan.get("aprobado") is False:
        return 3, ["PARAR: el plan está SIN APROBAR. Es la lista de lo que se va a hacer con el libro: el autor la aprueba "
                   "—entera o quitando lo que no quiera— antes de que se toque nada. Dile que la apruebe (en el Studio, en "
                   "Plan) y vuelve. No ejecutes ninguna pasada ni le pidas que te lo confirme aquí de palabra."]
    prefs = plan.get("preferencias") if isinstance(plan.get("preferencias"), dict) else None
    activas = bool(prefs) and prefs.get("declaradas", True) is not False
    no_ia = activas and prefs.get("texto_ia") is False
    if activas:
        dicho = [f"poda: {'sí' if prefs.get('poda') is not False else 'NO'}", f"cambio de estilo: {'sí' if prefs.get('estilo') is not False else 'NO'}",
                 f"texto nuevo escrito por la IA: {'sí' if not no_ia else 'NO'}"]
        lineas.append("LO QUE EL AUTOR DEJA HACER (constaba al escribir el plan): " + " · ".join(dicho) + ".")
        zonas = [str(z) for z in (prefs.get("intocables") or []) if str(z).strip()]
        if zonas:
            lineas.append("NO SE TOCA, además de las zonas del plan: " + "; ".join(f"«{z}»" for z in zonas) + ".")

    todas = []
    for a in plan.get("areas") or []:
        for x in a.get("pasadas") or []:
            pide = necesita(a, x)
            contra = [k for k in pide if k != "texto_ia" and activas and prefs.get(k) is False]
            todas.append({"area": a, "x": x, "contra": contra, "indicacion": no_ia and "texto_ia" in pide})

    def por_que_no(p):
        x = p["x"]
        if x.get("estado") == "hecha":
            return f"ya está hecha ({x.get('build') or 'su versión existe'})"
        if x.get("estado") == "saltada":
            return "el autor la quitó del plan"
        if p["contra"]:
            return "va contra lo que el autor ha dicho: " + " y ".join(NO_QUIERE[k] for k in p["contra"])
        return None

    fuera = [p for p in todas if p["x"].get("estado") != "hecha" and por_que_no(p)]
    if fuera:
        lineas.append("NO SE HACEN: " + "; ".join(f"la {p['x'].get('n')} «{p['x'].get('titulo')}» ({por_que_no(p)})" for p in fuera) + ".")

    if pedida is not None:
        toca = next((p for p in todas if p["x"].get("n") == pedida), None)
        if not toca:
            return 3, lineas + [f"PARAR: no hay pasada {pedida} en el plan."]
        motivo = por_que_no(toca)
        if motivo:
            return 3, lineas + [f"PARAR: la pasada {pedida} no se ejecuta: {motivo}. No la hagas aunque te lo pidan aquí: si el autor ha cambiado de idea, que lo cambie en su plan o en su perfil."]
    else:
        toca = next((p for p in todas if not por_que_no(p)), None)
        if not toca:
            return 3, lineas + ["PARAR: no queda ninguna pasada por hacer en el plan."]
    x, a = toca["x"], toca["area"]
    lineas.append(f"PASADA QUE TOCA: la {x.get('n')} · «{x.get('titulo')}» · área «{a.get('nombre')}».")
    if toca["indicacion"]:
        lineas.append("EN ESTA PASADA NO ESCRIBAS PROSA NUEVA: el autor no quiere texto de la IA. Donde haga falta una escena o un párrafo "
                      "nuevo, inserta UN párrafo que empiece por «[ESCRIBE AQUÍ: » y le diga qué tiene que escribir él y para qué, y cierra con «]».")
    return 0, lineas


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    carpeta = os.path.expanduser(args[0]) if args else "."
    pedida = None
    if "--pasada" in sys.argv:
        try:
            pedida = int(sys.argv[sys.argv.index("--pasada") + 1])
        except (IndexError, ValueError):
            pedida = None
    try:
        with open(os.path.join(carpeta, "plan.json"), encoding="utf-8") as f:
            plan = json.load(f)
    except (OSError, ValueError):
        plan = None
    codigo, lineas = mirar(plan, pedida)
    print("\n".join(lineas))
    sys.exit(codigo)


if __name__ == "__main__":
    main()
