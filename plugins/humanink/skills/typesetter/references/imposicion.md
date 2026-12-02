# Imposición de interior: páginas pares e impares

Criterios de la tradición editorial española, que coinciden con Chicago. Un interior bien
impuesto es lo que separa un libro de un documento impreso, y es de lo primero que mira un
librero o un editor.

## Las cinco reglas

1. **Todo arranque abre en impar (página derecha).** Prólogo, partes, capítulos, dedicatoria,
   epígrafe, agradecimientos, «Sobre el autor», índice. Nunca en par.
2. **Orden de preliminares:**

   | Pág. | Qué va |
   |---|---|
   | 1 | Portadilla: solo el título, en cuerpo pequeño |
   | 2 | Créditos y copyright (detrás de la portadilla) |
   | 3 | Portada: título grande, subtítulo y autor |
   | 4 | Blanca |
   | 5 | Primer arranque (dedicatoria, epígrafe o capítulo 1) |

3. **Las blancas van blancas del todo:** sin folio y sin cornisa.
4. **Las páginas de arranque no llevan cornisa**, pero sí el folio al pie.
5. **Los preliminares no llevan folio.**

Y una consecuencia: el libro siempre tiene un número par de páginas. Si sale impar, va una
blanca al final.

## Por qué el CSS no basta

El CSS pide cada arranque en impar (`break-before: right`). **WeasyPrint y Prince lo cumplen;
Chrome no**: trata la orden como un salto de página normal y abre capítulos en par. Tampoco
hace `string-set`, así que no puede poner el título del capítulo en la cornisa.

Como no siempre hay WeasyPrint, el maquetador **no se fía del motor**: `imponer_pdf.py` hace el
PDF, mira dónde ha caído cada arranque y mete las blancas que falten. Con WeasyPrint casi no
tiene que hacer nada (como mucho la blanca final); con Chrome mete una por cada arranque que
cayó en par.

## Cómo está hecho

**`scripts/md2book-html.py`** escribe el HTML del libro:

- Cada arranque es un bloque con la clase `.impar` y, delante, una señal `<!--impar:N-->`
  numerada. Con `--marcas`, dentro del bloque va además una marca invisible `QQA001QQ` que se
  puede leer en el texto del PDF.
- `.impar` lleva `page-break-before: right` y `break-before: right`: las dos formas, porque
  según el motor vale una u otra.
- Tres tipos de página en el CSS:
  - `@page :blank`, las blancas que pone el propio motor al saltar a impar (WeasyPrint, Prince);
  - `@page blanca`, las que mete `imponer_pdf.py` (clase `.blanca`, una página entera vacía);
  - `@page preliminares`, portadilla, créditos y portada.

  Las tres, sin folio ni cornisa.
- Cornisas al pie. En par: folio a la izquierda y el título del libro en el centro (va escrito
  en el CSS, así que sale con cualquier motor). En impar: el título del capítulo en el centro
  (`string(capitulo, first-except)`, que no sale en la propia página de arranque) y el folio a
  la derecha.
- El margen interior (el del lomo) es el ancho: derecho en par, izquierdo en impar.
- **La blanca de la página 4 no se escribe a mano**: sale sola del salto a impar del primer
  arranque. Meter blancas a mano es el error clásico: en cuanto cambia algo antes, salen dobles.

**`scripts/imponer_pdf.py <libro.html> <libro.pdf>`** hace el PDF de imprenta:

1. Pinta una prueba con las marcas y mira en qué página cae cada arranque.
2. Delante de cada arranque que cae en par, mete una `.blanca`. Tras un salto forzado el texto
   no se recoloca, así que lo de detrás solo se corre una página y el cálculo es exacto. Repinta
   para confirmarlo (hasta 4 vueltas).
3. Si el total sale impar, una blanca al final.
4. Rellena el índice con las páginas de verdad.
5. Pinta el PDF bueno, sin marcas, y comprueba que es igual a la última prueba.
6. Revisa: preliminares en 1-3 y la 4 en blanco, ningún arranque en par, preliminares sin
   folio, arranques solo con el folio al pie, blancas vacías de verdad.
7. Da las páginas y el lomo.

Elige el motor solo (WeasyPrint, luego Prince, luego Chrome); `--motor` lo fuerza y `--json`
devuelve el resultado para otro programa. Sale con **0** si todo está bien, **1** si el PDF
está pero alguna comprobación falla (no está listo para KDP) y **2** si no ha podido hacerlo.

Las pruebas están en `scripts/test_maquetacion.py` (en la raíz del plugin): pasan un libro
pequeño por los dos motores y comprueban cada regla.

## El lomo se calcula DESPUÉS de imponer

Las blancas añaden páginas: en un libro de unos 16 capítulos con Chrome, entre 10 y 20. El
recuento final cambia, y con él el grosor del lomo:

```
lomo_mm = páginas × 0.0635   (papel crema)
lomo_mm = páginas × 0.0572   (papel blanco)
```

`imponer_pdf.py` ya lo da con las páginas del PDF impuesto. **Nunca lo calcules con las del
manuscrito.** Cada vez que cambie el recuento hay que rehacer la cubierta, pasándole a
`/humanink:cover --wrap --pages N` las páginas del PDF de imprenta. Un lomo mal calculado es
rechazo directo en KDP. Por debajo de 80 páginas, KDP no deja poner texto en el lomo.
