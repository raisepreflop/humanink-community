#!/usr/bin/env python3
"""Qué dice el plan ANTES de ejecutar una pasada (4-oct-2026).

    python3 hi-plan.py <carpeta> [--pasada N]            qué toca (mira el plan, no cambia nada)
    python3 hi-plan.py aprobar <carpeta> [--pasada N] [--quita N,N]
                                                         el autor ha dicho que sí: aprueba el plan (o solo la pasada N),
                                                         quitando antes las pasadas que no quiera
    python3 hi-plan.py hecha <carpeta> N [--build x] [--delta palabras]   la pasada N está hecha (con su fecha)
    python3 hi-plan.py con-plan <carpeta> -- <orden…>    corre una herramienta que solo busca `plan.json` a la vista
                                                         (hi-mapa-escenas.py): el plan sale un momento y se vuelve a esconder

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
import datetime
import json
import os
import re
import sys

# La salida, siempre en UTF-8: Windows la escribe en cp1252 y un «→» tumba el script (ver scripts/ooxml/_utf8.py).
for _flujo in (sys.stdin, sys.stdout, sys.stderr):
    getattr(_flujo, "reconfigure", lambda **_: None)(encoding="utf-8", errors="backslashreplace")


RUTA = os.path.abspath(__file__)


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


def mirar(plan, pedida=None, carpeta="<carpeta>"):
    """Devuelve (codigo, lineas). Puro: se prueba sin disco."""
    if not plan or not plan.get("areas"):
        return 3, ["PARAR: no hay plan. Ejecuta primero el plan: una pasada sin plan es una reescritura sin criterio."]
    lineas = []
    # Solo un `false` escrito es «sin aprobar»: los planes de antes no llevan el campo y valen como siempre.
    sin_aprobar = plan.get("aprobado") is False
    pasadas = [x for a in plan.get("areas") or [] for x in a.get("pasadas") or []]
    if sin_aprobar and not any(x.get("aprobada") is True for x in pasadas):
        return 3, ["PARAR: el plan está SIN APROBAR. Es la lista de lo que se va a hacer con el libro: el autor la aprueba "
                   "—entera, o quitando lo que no quiera— antes de que se toque nada. Enséñale el plan y pregúntale AQUÍ, en el "
                   "chat, si lo aprueba (todo, o solo la pasada que quiera hacer ahora). Solo cuando conteste que sí con sus "
                   f"palabras, apruébalo tú con: python3 \"{RUTA}\" aprobar \"{carpeta}\" "
                   "[--pasada N] [--quita N,N] (--quita: las pasadas que el autor no quiere). Nunca lo apruebes por tu cuenta."]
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
            todas.append({"area": a, "x": x, "contra": contra, "indicacion": no_ia and "texto_ia" in pide,
                          "sin_aprobar": sin_aprobar and x.get("aprobada") is not True})

    def por_que_no(p):
        x = p["x"]
        if x.get("estado") == "hecha":
            return f"ya está hecha ({x.get('build') or 'su versión existe'})"
        if x.get("estado") == "saltada":
            return "el autor la quitó del plan"
        if p["sin_aprobar"]:
            return "está SIN APROBAR: el autor solo ha aprobado otra pasada"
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
        if motivo and toca["sin_aprobar"] and toca["x"].get("estado") not in ("hecha", "saltada") and not toca["contra"]:
            return 3, lineas + [f"PARAR: la pasada {pedida} no se ejecuta: {motivo}. Pregúntale al autor AQUÍ, en el chat, si la "
                                f"aprueba. Solo si contesta que sí con sus palabras, apruébala tú con: python3 \"{RUTA}\" aprobar "
                                f"\"{carpeta}\" --pasada {pedida}. Nunca la apruebes por tu cuenta."]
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


def ruta_plan(carpeta):
    """Dónde está el plan: el escondido en .humanink/ o el que el Studio dejó a la vista (el más nuevo, como
    `hi-libre.py interno`). Mirar no crea carpetas."""
    oculto = os.path.join(carpeta, ".humanink", "plan.json")
    a_la_vista = os.path.join(carpeta, "plan.json")
    hay = [x for x in (oculto, a_la_vista) if os.path.exists(x)]
    return max(hay, key=lambda x: (os.path.getmtime(x), x == oculto)) if hay else None


def leer(carpeta):
    ruta = ruta_plan(carpeta)
    if not ruta:
        return None, None
    try:
        with open(ruta, encoding="utf-8") as f:
            return ruta, json.load(f)
    except (OSError, ValueError):
        return ruta, None


def guardar(ruta, plan):
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=2)
        f.write("\n")


def _numeros(texto):
    return {int(t) for t in re.findall(r"[0-9]+", texto or "")}


def _pasada(plan, n):
    return next((x for a in plan.get("areas") or [] for x in a.get("pasadas") or [] if x.get("n") == n), None)


def aprobar(carpeta, pasada=None, quita=""):
    """El autor ha dicho que sí. Solo toca lo que el Studio ya sabe leer (`aprobado`, `fecha_aprobado`, `estado`) más
    `aprobada` en una pasada suelta; lo demás del plan se conserva tal cual."""
    ruta, plan = leer(carpeta)
    if not plan or not plan.get("areas"):
        return 3, "No hay plan que aprobar."
    for n in sorted(_numeros(quita)):
        x = _pasada(plan, n)
        if not x:
            return 3, f"No hay pasada {n} en el plan."
        if x.get("estado") == "hecha":
            continue  # ya está hecha: quitarla del plan no la deshace
        x["estado"], x["saltada_por"] = "saltada", "autor"
    if pasada is not None:
        x = _pasada(plan, pasada)
        if not x:
            return 3, f"No hay pasada {pasada} en el plan."
        x["aprobada"] = True
        dicho = f"Aprobada la pasada {pasada}."
    else:
        plan["aprobado"] = True
        plan["fecha_aprobado"] = datetime.date.today().isoformat()
        dicho = "Plan aprobado."
    guardar(ruta, plan)
    return 0, dicho


def hecha(carpeta, n, build=None, delta=None):
    ruta, plan = leer(carpeta)
    x = _pasada(plan or {}, n)
    if not x:
        return 3, f"No hay pasada {n} en el plan."
    x["estado"] = "hecha"
    if build:
        x["build"] = build
    if delta is not None:
        x["delta_palabras_real"] = delta
    x["fecha"] = datetime.date.today().isoformat()
    guardar(ruta, plan)
    return 0, f"Pasada {n} marcada como hecha."


def _separar(args):
    """`--pasada=3` es lo mismo que `--pasada 3`."""
    out = []
    for a in args:
        if a.startswith("--") and "=" in a:
            out.extend(a.split("=", 1))
        else:
            out.append(a)
    return out


def _valor(args, nombre):
    if nombre in args:
        try:
            return args[args.index(nombre) + 1]
        except IndexError:
            return ""
    return None


def _quita(args):
    """`--quita 1,2`, `--quita 1 2` y `--quita 1 --quita 2` quitan las dos."""
    vistos, dentro = [], False
    for a in args:
        if a == "--quita":
            dentro = True
        elif a.startswith("--"):
            dentro = False
        elif dentro and re.fullmatch(r"[0-9][0-9,;\s]*", a):
            vistos.append(a)
        else:
            dentro = False
    return ",".join(vistos)


def _entero(texto):
    """Un número escrito a mano: admite el menos de los textos (−, –) y los puntos de miles. None si no lo es."""
    t = (texto or "").strip().replace("\u2212", "-").replace("\u2013", "-").replace(".", "").replace(" ", "")
    return int(t) if re.fullmatch(r"[-+]?[0-9]+", t) else None


def con_plan(carpeta, orden):
    """El plan vive escondido en .humanink/ (memoria de HumanInk, no un fichero del autor), pero `hi-mapa-escenas.py`
    solo lo busca en la carpeta del libro. Mientras corre la orden hay una copia a la vista; al acabar se borra."""
    import shutil
    import subprocess
    ruta, _ = leer(carpeta)
    visible = os.path.join(carpeta, "plan.json")
    copiado = bool(ruta) and not os.path.exists(visible)
    if copiado:
        shutil.copyfile(ruta, visible)
    try:
        return subprocess.run(orden).returncode
    finally:
        if copiado:
            try:
                os.remove(visible)
            except OSError:
                pass


def main():
    argv = sys.argv[1:]
    if argv and argv[0] == "con-plan" and "--" in argv:
        corte = argv.index("--")
        sys.exit(con_plan(os.path.expanduser(argv[1]), argv[corte + 1:]))
    argv = _separar(argv)
    quitar = {"--pasada", "--quita", "--build", "--delta"}
    if argv and argv[0] in ("aprobar", "hecha"):
        orden, resto = argv[0], argv[1:]
        quitas = _quita(resto)
        pos = [a for i, a in enumerate(resto) if not a.startswith("--") and (i == 0 or resto[i - 1] not in quitar)
               and not (quitas and re.fullmatch(r"[0-9][0-9,;\s]*", a) and i > 0)]
        carpeta = os.path.expanduser(pos[0]) if pos else "."
        if orden == "aprobar":
            n = _valor(resto, "--pasada")
            if n is not None and _entero(n) is None:
                print(f"No entiendo «--pasada {n}»: pon el número de la pasada (por ejemplo --pasada 3). No he aprobado nada.")
                sys.exit(3)
            codigo, texto = aprobar(carpeta, _entero(n) if n is not None else None, quitas)
        else:
            n = pos[1] if len(pos) > 1 else ""
            d = _valor(resto, "--delta")
            if _entero(n) is None:
                codigo, texto = 3, "Uso: hi-plan.py hecha <carpeta> N [--build x] [--delta palabras]"
            elif d is not None and _entero(d) is None:
                codigo, texto = 3, f"No entiendo «--delta {d}»: pon las palabras que cambian (por ejemplo --delta -412). No he marcado nada."
            else:
                codigo, texto = hecha(carpeta, _entero(n), _valor(resto, "--build"), _entero(d) if d is not None else None)
        print(texto)
        sys.exit(codigo)
    args = [a for i, a in enumerate(argv) if not a.startswith("--") and (i == 0 or argv[i - 1] != "--pasada")]
    carpeta = os.path.expanduser(args[0]) if args else "."
    pedida = None
    n = _valor(argv, "--pasada")
    if n is not None:
        pedida = _entero(n)
        if pedida is None:
            print(f"PARAR: no entiendo «--pasada {n}»: pon el número de la pasada (por ejemplo --pasada 3).")
            sys.exit(3)
    codigo, lineas = mirar(leer(carpeta)[1], pedida, carpeta)
    print("\n".join(lineas))
    sys.exit(codigo)


if __name__ == "__main__":
    main()
