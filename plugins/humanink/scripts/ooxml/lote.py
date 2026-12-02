#!/usr/bin/env python3
"""lote.py — de «original + propuesta» a intervenciones ancladas.

POR QUÉ VIVE AQUÍ Y NO EN EL CLIENTE. `intervene.py` no acepta «cambia este texto por este otro»:
acepta anclas. Y sus dos anclas tienen contratos DISTINTOS, que es lo que hace esto delicado:

    huella   se compara NORMALIZADA  (localizar → _normaliza: espacios colapsados, strip)
    buscar   se compara EN CRUDO contra el texto vivo del párrafo, y debe ser ÚNICO en él
             (op_reemplazar lanza ErrorDeAnclaje si aparece dos veces)

Quien acuña un ancla tiene que ser el mismo código que la resuelve. Una reimplementación en otro
lenguaje que colapse los espacios de otra manera produce anclas que fallan —o, peor, que casan
donde no deben— y eso en un manuscrito es corromperlo en silencio.

El diff es a nivel de PÁRRAFO para emparejar, y de PALABRA dentro de cada párrafo emparejado: se
recortan el prefijo y el sufijo comunes para que `buscar` sea el tramo más corto que de verdad
cambia. Reemplazar un adjetivo marca ese adjetivo, no el párrafo entero.

Uso:
    lote.py <documento.docx> --original o.txt --propuesta p.txt --autor "Corrector" [--json]
"""
import argparse
import difflib
import json
import re
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import intervene as I  # noqa: E402


def _parrafos(texto):
    """Un texto plano en párrafos. Las líneas en blanco separan, no cuentan."""
    return [l.strip() for l in str(texto or "").splitlines() if l.strip()]


def _norm(s):
    return re.sub(r"\s+", " ", str(s or "")).strip()


def _tramo_que_cambia(viejo, nuevo):
    """El fragmento más corto que de verdad cambia, en palabras.

    Recorta el prefijo y el sufijo comunes. Devuelve (buscar, reemplazar) sobre el texto vivo, o
    None si son iguales. Trabaja con palabras y no con caracteres para no partir una palabra por
    la mitad: `buscar` se busca literalmente dentro del párrafo, y medio «despacio» casaría en
    sitios absurdos.
    """
    a, b = viejo.split(" "), nuevo.split(" ")
    ini = 0
    while ini < len(a) and ini < len(b) and a[ini] == b[ini]:
        ini += 1
    fin = 0
    while fin < len(a) - ini and fin < len(b) - ini and a[len(a) - 1 - fin] == b[len(b) - 1 - fin]:
        fin += 1
    if ini == 0 and fin == 0 and viejo == nuevo:
        return None
    buscar = " ".join(a[ini:len(a) - fin])
    reemplazar = " ".join(b[ini:len(b) - fin])
    if buscar == reemplazar:
        return None
    return buscar, reemplazar, ini, fin


def _unico_en(parrafo, buscar, viejo, ini, fin):
    """Extiende `buscar` por los bordes hasta que aparezca UNA sola vez en el párrafo.

    `op_reemplazar` lo exige y hace bien: si «muy despacio» está dos veces, cambiar la primera y
    dejar la segunda es peor que no cambiar nada. Devuelve None si ni el párrafo entero distingue.

    «Una sola vez» como lo cuenta `op_reemplazar`: buscando otra vez desde el carácter siguiente, así
    que cuentan también las apariciones que se pisan. `str.count` no las ve: para él «la casa de la»
    está una vez en «la casa de la casa de la esquina», el motor la ve dos y rechazaba la orden, y con
    una orden fallida se perdía la fase entera (equipo rojo, 13.ª vuelta, 8-nov-2026).
    """
    palabras = viejo.split(" ")
    i, f = ini, fin
    while True:
        cand = " ".join(palabras[i:len(palabras) - f])
        primera = parrafo.find(cand) if cand else -1
        if primera >= 0 and parrafo.find(cand, primera + 1) < 0:
            return cand, i, f
        if i == 0 and f == 0:
            return None            # ni el párrafo entero: no hay ancla
        if i > 0:
            i -= 1
        elif f > 0:
            f -= 1


# ── Qué párrafo del original es cuál de la propuesta ────────────────────────────────────────────
# Dentro de un bloque que cambia, los párrafos se emparejaban POR POSICIÓN: el primero con el primero,
# el segundo con el segundo. Bastaba con que la propuesta quitara un párrafo y retocara los de al lado
# para que todo se corriera un sitio: el segundo «se reescribía entero» con el texto del tercero, el
# tercero con el del cuarto… Aceptarlo todo en Word daba el texto bueno, pero las marcas no decían lo
# que había pasado, y revisar cambio a cambio era imposible (3-oct-2026, al escribir una fase entera).
# Ahora se emparejan por PARECIDO, sin cruzar el orden: el retocado con su original, el que sobra se
# borra y el nuevo se inserta en su sitio.

_PARECIDO = 0.5          # a partir de aquí, dos párrafos son «el mismo, retocado»
_SIN_PARECIDO = 0.001    # emparejar dos que no se parecen vale casi nada, pero más que no emparejar:
#                          sin ningún parecido en el bloque, queda como siempre, por posición
_TOPE_ALINEAR = 20000    # comparaciones; un bloque mayor (un libro reescrito entero) va por posición


def _parecido(a, b):
    """Cuánto se parecen dos párrafos, de 0 a 1, palabra a palabra."""
    sm = difflib.SequenceMatcher(None, a.split(" "), b.split(" "), autojunk=False)
    # Las dos cotas superiores son baratas: si ya no llegan, no se calcula el parecido de verdad.
    if sm.real_quick_ratio() < _PARECIDO or sm.quick_ratio() < _PARECIDO:
        return 0.0
    return sm.ratio()


def _alinear(orig, prop):
    """Los pasos que llevan de unos párrafos a otros, EN ORDEN: ("par", n, j), ("baja", n), ("alta", j).

    Elige el emparejamiento que más parecido suma sin cruzar el orden. Empatando, empareja antes y por
    la diagonal, que es exactamente el reparto por posición de siempre.
    """
    n, m = len(orig), len(prop)
    if n * m > _TOPE_ALINEAR:
        comunes = min(n, m)
        return ([("par", k, k) for k in range(comunes)] + [("baja", k) for k in range(comunes, n)]
                + [("alta", k) for k in range(comunes, m)])
    valor = [[max(_parecido(orig[a], prop[b]), 0.0) for b in range(m)] for a in range(n)]
    valor = [[v if v >= _PARECIDO else _SIN_PARECIDO for v in fila] for fila in valor]
    # mejor[a][b]: lo más que se puede sumar alineando orig[a:] con prop[b:].
    mejor = [[0.0] * (m + 1) for _ in range(n + 1)]
    for a in range(n - 1, -1, -1):
        for b in range(m - 1, -1, -1):
            mejor[a][b] = max(valor[a][b] + mejor[a + 1][b + 1], mejor[a + 1][b], mejor[a][b + 1])
    pasos, a, b = [], 0, 0
    while a < n or b < m:
        if a < n and b < m and mejor[a][b] == valor[a][b] + mejor[a + 1][b + 1]:
            pasos.append(("par", a, b))
            a, b = a + 1, b + 1
        elif a < n and (b == m or mejor[a][b] == mejor[a + 1][b]):
            pasos.append(("baja", a))
            a += 1
        else:
            pasos.append(("alta", b))
            b += 1
    return pasos


def _insertar(lote, ancla, texto, autor, motivo, antes=False):
    """Un párrafo nuevo detrás de `ancla` (o DELANTE, con `antes`), respetando dos cosas que el
    aplicador exige:

     · si el lote ya insertaba en ese mismo sitio, se añade a SU lista: así van en su orden;
     · la inserción va ANTES que lo que retoca o borra el ancla. Al aplicarse, el ancla se busca por
       su huella sobre el texto vivo: si ya está retocada o marcada como borrada, no se la encuentra.
    """
    k = len(lote)
    while k > 0 and lote[k - 1]["parrafo"] == ancla["i"]:
        k -= 1
        if lote[k]["op"] == "insertar_despues" and bool(lote[k].get("antes")) == antes:
            lote[k]["texto"].append(texto)
            return
    lote.insert(k, {"op": "insertar_despues", "parrafo": ancla["i"], "huella": ancla["huella"],
                    "texto": [texto], "autor": autor, "motivo": motivo, **({"antes": True} if antes else {})})


def _ancla_siguiente(indice, parrafos, n, total):
    """El párrafo del documento DELANTE del que poner texto nuevo cuando no hay ninguno anterior: el
    primero del fragmento que sí esté anclado. Pasa cuando la propuesta abre el capítulo con un
    párrafo nuevo: el fragmento no trae el título, y colgarlo de él le daría su estilo."""
    for k in range(n, total):
        if k in indice:
            return parrafos[indice[k]]
    return None


# Hasta este tamaño de fragmento se miran TODAS las colocaciones posibles; por encima (capítulos, el
# libro entero) las repetidas se buscan solo entre sus anclas, que es mucho más rápido.
_FRAGMENTO_PEQUENO = 400


def _situar(doc, frag, pequeno=None):
    """Dónde está en el documento cada párrafo de un fragmento: `pos[n]` es su sitio en `doc`, o None.

    El fragmento viene de este mismo documento: una escena, unos capítulos, o un pasaje que alguien
    cita con alguna línea cambiada. Antes cada párrafo se buscaba desde el anterior y se tomaba la
    primera coincidencia: una escena que abre con «—No.» quedaba anclada al «—No.» de una escena
    anterior, y el cambio se escribía allí (equipo rojo, 3-oct-2026).

    Ahora se elige, entre las formas de colocar el fragmento EN ORDEN, la que:
      1. sitúa más párrafos (nunca menos que la búsqueda de antes);
      2. a igualdad, deja más párrafos seguidos como lo están en el fragmento;
      3. a igualdad, los deja más juntos;
      4. y si aún empata, la primera del documento (como siempre).
    No adivina: lo que no aparece se queda sin sitio. Es el mismo criterio que `situarPorTramos` en
    `companion/operaciones.mjs`, y los dos tienen que dar lo mismo.

    `doc` y `frag` son listas de textos ya normalizados.
    """
    n, m = len(doc), len(frag)
    if not n or not m:
        return [None] * m
    donde = {}
    for i, clave in enumerate(doc):
        donde.setdefault(clave, []).append(i)

    # Lo normal: el fragmento está tal cual, seguido, en el documento. La primera vez que aparece.
    for s in donde.get(frag[0], ()):
        if s + m <= n and doc[s:s + m] == frag:
            return list(range(s, s + m))

    if m <= (_FRAGMENTO_PEQUENO if pequeno is None else pequeno):
        return _colocar(doc, frag, donde)

    # Un fragmento grande: los párrafos que solo están una vez en el documento y una en el fragmento
    # no tienen duda, y son las anclas (las que van en orden). Cada repetido se busca entre sus dos anclas.
    veces = {}
    for clave in frag:
        veces[clave] = veces.get(clave, 0) + 1
    sitio_de = dict(_creciente([(j, donde[c][0]) for j, c in enumerate(frag) if veces[c] == 1 and len(donde.get(c, ())) == 1]))
    antes, despues = [-1] * m, [n] * m
    k = -1
    for j in range(m):
        antes[j] = k
        k = sitio_de.get(j, k)
    k = n
    for j in range(m - 1, -1, -1):
        despues[j] = k
        k = sitio_de.get(j, k)
    pos = _colocar(doc, frag, donde, antes, despues)
    # La red: si las anclas han dejado sin sitio más párrafos que la búsqueda de antes, se mira todo.
    cursor, de_antes = 0, 0
    for clave in frag:
        k = next((i for i in donde.get(clave, ()) if i >= cursor), None)
        if k is not None:
            de_antes, cursor = de_antes + 1, k + 1
    if sum(k is not None for k in pos) < de_antes:
        pos = _colocar(doc, frag, donde)
    return pos


def _colocar(doc, frag, donde, antes=None, despues=None):
    """La mejor colocación en orden (ver `_situar`). `antes[j]`/`despues[j]`: entre qué sitios se busca
    el párrafo j; sin ellos, en todo el documento."""
    n, m = len(doc), len(frag)
    pos = [None] * m
    N = n + m + 1
    SEGUIDO, SITUADO = N, 2 * N * N
    arbol = [None] * (n + 1)   # el mejor (puntos + sitio, −par) entre los sitios anteriores a uno dado

    def mejor_antes(i):
        r = None
        while i > 0:
            if arbol[i] is not None and (r is None or arbol[i] > r):
                r = arbol[i]
            i -= i & -i
        return r

    def apuntar(i, v):
        i += 1
        while i <= n:
            if arbol[i] is None or v > arbol[i]:
                arbol[i] = v
            i += i & -i

    pares = []   # (párrafo del fragmento, sitio, puntos, par anterior)
    fila_anterior = {}
    for j in range(m):
        fila = {}
        for i in donde.get(frag[j], ()):
            if antes is not None and i <= antes[j]:
                continue
            if despues is not None and i >= despues[j]:
                break
            puntos, ant = SITUADO, -1
            b = mejor_antes(i)
            if b is not None and SITUADO + b[0] - i + 1 > puntos:
                puntos, ant = SITUADO + b[0] - i + 1, -b[1]
            c = fila_anterior.get(i - 1)
            if c is not None and pares[c][2] + SITUADO + SEGUIDO > puntos:
                puntos, ant = pares[c][2] + SITUADO + SEGUIDO, c
            fila[i] = len(pares)
            pares.append((j, i, puntos, ant))
        for i, k in fila.items():
            apuntar(i, (pares[k][2] + i, -k))
        fila_anterior = fila

    mejor = -1
    for k, par in enumerate(pares):
        if mejor < 0 or par[2] > pares[mejor][2]:
            mejor = k
    while mejor >= 0:
        j, i, _, mejor = pares[mejor]
        pos[j] = i
    return pos


def _creciente(pares):
    """De unos pares (párrafo, sitio) ordenados por párrafo, la lista más larga con los sitios en orden."""
    import bisect
    colas, quien, ant = [], [], [-1] * len(pares)
    for k, (_, i) in enumerate(pares):
        h = bisect.bisect_left(colas, i)
        if h == len(colas):
            colas.append(i)
            quien.append(k)
        else:
            colas[h] = i
            quien[h] = k
        ant[k] = quien[h - 1] if h else -1
    fuera, k = [], quien[-1] if quien else -1
    while k >= 0:
        fuera.append(pares[k])
        k = ant[k]
    return fuera[::-1]


def construir(parrafos, original, propuesta, autor, motivo="", antes="", despues=""):
    """Las intervenciones que llevan del original a la propuesta.

    `parrafos`: [{"i","texto","huella"}] tal y como los devuelve `intervene.py --listar --json`,
    es decir, los del documento REAL. `original` y `propuesta`, texto plano.

    `antes` y `despues`: el texto que rodea al original en el documento (lo último de la escena de
    delante, lo primero de la de detrás). No se comparan ni se tocan: solo sirven para SITUAR un
    original que por sí solo cabría en dos sitios (una escena de una línea que se repite).

    Devuelve {lote, sin_ancla, resumen}. Lo que no se puede anclar se DEVUELVE APARTE, nunca se
    aproxima: una intervención que se aplica en el sitio equivocado no se nota hasta que el libro
    está impreso.
    """
    orig = _parrafos(original)
    prop = _parrafos(propuesta)

    # Cada párrafo del original, en su sitio del documento (ver `_situar`).
    delante = [_norm(t) for t in _parrafos(antes)]
    detras = [_norm(t) for t in _parrafos(despues)]
    sitios = _situar([_norm(p["texto"]) for p in parrafos], delante + [_norm(t) for t in orig] + detras)
    indice = {n: sitios[len(delante) + n] for n in range(len(orig)) if sitios[len(delante) + n] is not None}

    lote, sin_ancla, protegidos = [], [], []
    ops = difflib.SequenceMatcher(None, [_norm(t) for t in orig], [_norm(t) for t in prop]).get_opcodes()

    for etiqueta, i1, i2, j1, j2 in ops:
        if etiqueta == "equal":
            continue

        if etiqueta == "replace":
            # Si el bloque que sustituye incluye entradas del índice, lo nuevo es el índice
            # reescrito: no se cuelga como párrafo nuevo (equipo rojo, 24-sep).
            toca_campo = any(parrafos[indice[n]].get("campo") for n in range(i1, i2) if n in indice)
            # Detrás de qué párrafo del documento va lo nuevo: el último del original por el que ya
            # se ha pasado. Antes era SIEMPRE el de delante del bloque, así que un párrafo añadido
            # detrás de uno retocado entraba delante de él (3-oct-2026).
            ancla = _ancla_anterior(indice, parrafos, i1)
            for paso in _alinear([_norm(t) for t in orig[i1:i2]], [_norm(t) for t in prop[j1:j2]]):
                if paso[0] == "alta":
                    texto = prop[j1 + paso[1]]
                    delante = None if ancla else _ancla_siguiente(indice, parrafos, i1, len(orig))
                    if toca_campo or (ancla and ancla.get("campo")) or (delante and delante.get("campo")):
                        protegidos.append(texto[:120])
                    elif ancla:
                        _insertar(lote, ancla, texto, autor, motivo or "añadido")
                    elif delante and not delante.get("tabla"):
                        _insertar(lote, delante, texto, autor, motivo or "añadido", antes=True)
                    else:
                        sin_ancla.append({"motivo": "no hay párrafo donde colgar el texto nuevo",
                                          "texto": texto[:120]})
                    continue
                n = i1 + paso[1]
                if n not in indice:
                    if paso[0] == "par":
                        sin_ancla.append({"motivo": "el párrafo original no está en el documento",
                                          "texto": orig[n][:120]})
                    continue
                p = parrafos[indice[n]]
                ancla = p
                if p.get("campo"):
                    protegidos.append(orig[n][:120])
                    continue
                if paso[0] == "baja":
                    if p.get("tabla"):
                        sin_ancla.append({"motivo": "está dentro de una tabla y no se borra",
                                          "texto": orig[n][:120]})
                        continue
                    lote.append({"op": "borrar_parrafo", "parrafo": p["i"], "huella": p["huella"],
                                 "autor": autor, "motivo": motivo or "poda"})
                    continue
                nuevo = prop[j1 + paso[2]]
                tramo = _tramo_que_cambia(p["texto"], nuevo)
                if not tramo:
                    continue
                buscar, reemplazar, ini, fin = tramo
                unico = _unico_en(p["texto"], buscar, p["texto"], ini, fin)
                if not unico:
                    # Sin ancla única dentro del párrafo se degrada a borrar + insertar, que
                    # siempre es aplicable. Marca más texto del necesario, pero es correcto.
                    lote.append({"op": "borrar_parrafo", "parrafo": p["i"], "huella": p["huella"],
                                 "autor": autor, "motivo": motivo or "reescritura"})
                    _insertar(lote, p, nuevo, autor, motivo or "reescritura")
                    continue
                cand, ci, cf = unico
                pal_n = nuevo.split(" ")
                if not " ".join(pal_n[ci:len(pal_n) - cf]) and (ci or cf):
                    # Una palabra que solo SALE se lleva una vecina: «cerrada sobra» → «cerrada». Sola,
                    # dejaba sus dos espacios («cerrada  que»): aceptar todo no era la propuesta (4-oct).
                    con_vecina = _unico_en(p["texto"], None, p["texto"], ci - 1 if ci else ci, cf if ci else cf - 1)
                    if con_vecina:
                        cand, ci, cf = con_vecina
                lote.append({
                    "op": "reemplazar", "parrafo": p["i"], "huella": p["huella"],
                    "buscar": cand,
                    "reemplazar": " ".join(pal_n[ci:len(pal_n) - cf]),
                    "autor": autor, "motivo": motivo or "reescritura",
                })

        elif etiqueta == "delete":
            for n in range(i1, i2):
                if n not in indice:
                    sin_ancla.append({"motivo": "el párrafo a borrar no está en el documento",
                                      "texto": orig[n][:120]})
                    continue
                p = parrafos[indice[n]]
                if p.get("campo"):
                    protegidos.append(orig[n][:120])
                    continue
                if p.get("tabla"):
                    sin_ancla.append({"motivo": "está dentro de una tabla y no se borra",
                                      "texto": orig[n][:120]})
                    continue
                lote.append({"op": "borrar_parrafo", "parrafo": p["i"], "huella": p["huella"],
                             "autor": autor, "motivo": motivo or "poda"})

        elif etiqueta == "insert":
            ancla = _ancla_anterior(indice, parrafos, i1)
            nuevos = [prop[j] for j in range(j1, j2)]
            # Nada nuevo se cuelga de una entrada del índice: sería una línea fantasma dentro de él.
            delante = None if ancla else _ancla_siguiente(indice, parrafos, i1, len(orig))
            if (ancla and ancla.get("campo")) or (delante and delante.get("campo")):
                protegidos.extend(t[:120] for t in nuevos)
            elif ancla:
                for t in nuevos:
                    _insertar(lote, ancla, t, autor, motivo or "añadido")
            elif delante and not delante.get("tabla"):
                for t in nuevos:
                    _insertar(lote, delante, t, autor, motivo or "añadido", antes=True)
            else:
                sin_ancla.append({"motivo": "no hay párrafo donde colgar el texto nuevo",
                                  "texto": nuevos[0][:120]})

    palabras = lambda t: len(str(t or "").split())  # noqa: E731
    return {
        "lote": lote,
        "sin_ancla": sin_ancla,
        # Párrafos con campos de Word (el índice): se dejan como están, a propósito.
        "protegidos": protegidos,
        "resumen": {
            "reemplazos": sum(1 for x in lote if x["op"] == "reemplazar"),
            "inserciones": sum(1 for x in lote if x["op"] == "insertar_despues"),
            "borrados": sum(1 for x in lote if x["op"] == "borrar_parrafo"),
            "palabras_delta": sum(palabras(t) for t in prop) - sum(palabras(t) for t in orig),
        },
    }


def _ancla_anterior(indice, parrafos, n):
    """El párrafo del documento tras el que colgar texto nuevo: el anterior que sí esté anclado."""
    for k in range(n - 1, -1, -1):
        if k in indice:
            return parrafos[indice[k]]
    return None


def main():
    from _utf8 import salida_en_utf8
    salida_en_utf8()
    ap = argparse.ArgumentParser(description="Construye un lote de intervenciones a partir de dos textos.")
    ap.add_argument("documento")
    ap.add_argument("--original", required=True, help="fichero con el texto de partida")
    ap.add_argument("--propuesta", required=True, help="fichero con el texto propuesto")
    ap.add_argument("--autor", default="HumanInk")
    ap.add_argument("--motivo", default="")
    ap.add_argument("--antes", help="fichero con el texto que va justo delante del original (solo para situarlo)")
    ap.add_argument("--despues", help="fichero con el texto que va justo detrás del original (solo para situarlo)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    ps = I.parrafos_de(a.documento)
    huellas = I.Huellas(ps)   # de una vez: huella_de párrafo a párrafo tardaba segundos (UAT 28-sep)
    parrafos = [{"i": i, "texto": I._texto_vivo(p), "huella": huellas.de(i),
                 "tabla": I._en_tabla(p), "campo": I._con_campo(p)}
                for i, p in enumerate(ps) if I._texto_vivo(p).strip()]

    with open(a.original, encoding="utf-8") as f:
        original = f.read()
    with open(a.propuesta, encoding="utf-8") as f:
        propuesta = f.read()

    alrededor = {}
    for lado in ("antes", "despues"):
        if getattr(a, lado):
            with open(getattr(a, lado), encoding="utf-8") as f:
                alrededor[lado] = f.read()

    r = construir(parrafos, original, propuesta, a.autor, a.motivo, **alrededor)
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        s = r["resumen"]
        print(f"  {s['reemplazos']} reemplazos · {s['inserciones']} inserciones · "
              f"{s['borrados']} borrados · {s['palabras_delta']:+} palabras")
        for x in r["sin_ancla"]:
            print(f"   ⚠ sin ancla: {x['motivo']} — {x['texto'][:60]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
