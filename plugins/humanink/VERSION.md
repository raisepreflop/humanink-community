# HumanInk Community — versión 2.4.0-club

Esta es la edición **Community** de HumanInk para miembros de Mientras Escribimos.
Aquí tienes, en claro, **qué incluye** y **qué no** — para que sepas exactamente qué has instalado.

> **Versión:** `2.4.0-club` · la edición del Club tiene numeración propia desde la 2.2.0; el sufijo
> `-club` la identifica. Para recibir una versión nueva, pulsa **Sincronizar** en el marketplace
> y abre un chat nuevo.

## Qué cambia en esta versión

- **Informe integrado** (`/humanink:integrado`): lectura profesional con las arañas del estilo, lector beta, editor de mesa, editor de estilo y análisis de mercado, seguidos, y un Word que los junta. Tarda más de una hora, el informe es largo y gasta muchos tokens: avisa antes y espera tu sí.
- **Guion de escenas** (`/humanink:guion-escenas`): de la biblia de tu libro al plan escena a escena, con una ficha por escena. No escribe tu libro.
- **Verificar escena** (`/humanink:verificar-escena`): la escena que acabas de escribir, contra su ficha y contra la biblia, con citas de tu propio texto.
- **Llegan a la edición del Club** el plan de reescritura por fases y escenas (`/humanink:plan`), la limpieza previa (`/humanink:fase0`), la ejecución de cada pasada con cambios marcados (`/humanink:pasada`) y la bitácora (`/humanink:bitacora`).
- El corrector deja las correcciones como cambios marcados en un Word nuevo, para aceptarlas o rechazarlas. No corrige las notas al pie ni el texto que está dentro de enlaces, campos o cambios sin aceptar.
- Los informes preguntan qué libro es y se adaptan a novela, ensayo, relatos o guion. Casi todos leen el manuscrito entero; el de mercado, una muestra. En lectura, beta, editor, estilo, mercado e integrado, las citas entre «comillas españolas» de cuatro palabras o más se comprueban contra tu libro: si una no está, no sale el Word.
- Con un libro de más de 120.000 palabras, los informes de lectura, beta, editor, estilo e integrado y el plan tienen la orden de avisarte antes: gasta mucho de tu cuota y puede que no quepa en una sola conversación.
- Los informes de lectura, beta, editor y estilo, el coach, el plan, las pasadas y el escritor fantasma vuelven a ver tu biblia y tu guía de estilo cuando las tienes en Word. Antes un informe podía darlas por inexistentes teniéndolas en la carpeta.
- El escritor fantasma, si tienes un Word por capítulo, reescribe o inserta sobre una copia con tu formato y deja los cambios marcados; antes hacía un documento nuevo solo con el texto y se perdían cursivas, títulos y tablas. Si el capítulo tiene tablas, no lo reescribe y te lo dice. Con el libro entero en un solo Word te entrega el texto nuevo en un Word aparte, para que lo pegues, y no toca tu manuscrito.
- En la maquetación cada capítulo abre en página derecha y el lomo se calcula con las páginas del PDF final.
- Menos sustos con tus ficheros: el corrector, el plan, las pasadas, la fase cero, la bitácora, el escritor fantasma, la portada de ebook, el guion de vídeo, los informes, el humanizador y el Word de revisión del maquetador ya no escriben encima de lo que hubiera. Y si trabajas desde una versión antigua, la nueva ya no toma el número de una que ya existe.
- Los capítulos sueltos se encuentran mejor: antes alguno podía quedarse fuera sin avisar (por ejemplo, si en su carpeta había ficheros sin «-v1» en el nombre), o colarse una copia o el fichero temporal de Word.
- El verificador de versiones detecta además comentarios mal enlazados y campos sin cerrar, que hacen que Word dé el fichero por dañado.
- **Revisa tus códigos BISAC.** El analista de mercado traía una lista con muchos códigos equivocados (36 de los 51 de ficción), también en la versión anterior. Ya no hay listas fijas: las categorías van en palabras y el código solo aparece si se ha consultado en el momento. Si usaste un código de un informe anterior, o uno que te diera el copywriter, compruébalo en bisg.org.
- La comunidad ya figura con su nombre, Mientras Escribimos.

## Lo que incluye

**31 colaboradores editoriales.** Los llamas en el orden que quieras — nunca hay un proceso forzado.

| Comando | Colaborador | Qué hace |
|---|---|---|
| `/humanink:diagnostico` | Diagnóstico del equipo | Comprueba qué tiene tu Cowork (o tu ordenador) para que HumanInk funcione: la versión de Python, los módulos que usan los colaboradores (Word, control de cambios, humanizador, portadas), las herramientas de maquetación, las fuentes, si llega a internet y si puede guardar en tu carpeta. No toca tus ficheros ni gasta nada. |
| `/humanink:verificar` | Verificador de versiones | Comprueba que una versión del manuscrito está sana antes de seguir trabajando sobre ella. Confirma que el .docx abre, que el XML está bien formado y que el control de cambios es legal; que han sobrevivido tablas, imágenes y estilos de encabezado; y sobre todo la REVERSIBILIDAD: que rechazar todos los cambios de la versión N+1 devuelve exactamente el estado de la versión N, palabra por palabra. Cuando no es así, dice dónde. Informa además de los autores de revisión, para que sepas qué puedes aceptar de un clic. |
| `/humanink:comparar` | Comparador de versiones | El antes y el después de un manuscrito a lo largo de sus versiones numeradas. Mide qué cambió de verdad entre dos versiones (palabras, capítulos, párrafos, cortes de escena, longitud de frase, porcentaje de diálogo, adverbios) y dónde, listando los pasajes añadidos, cortados y reescritos. Produce un informe en Word con la tabla de evolución y, sobre una serie entera, el historial versión a versión. |
| `/humanink:author` | Perfil de autor | La entrevista de arranque que construye tu dossier: voz, objetivos, trayectoria, límites y hábitos de escritura. Es el documento que leen todos los demás colaboradores antes de tocar tu texto. |
| `/humanink:analyst` | Analista de mercado | Inteligencia editorial completa de cualquier género o subgénero: mapa del mercado español, avatar del lector, rankings, análisis de la competencia (rasgos literarios, comerciales y físicos de los más vendidos), palabras clave, categorías de Amazon.es y apartados BISAC. |
| `/humanink:coach` | Coach literario | La biblia de tu historia y la biblia viva (con --bible-delta actualiza la biblia y el registro de promesas después de cada capítulo), escaleta Escena/Secuela, consultoría literaria y comercial, y la cabeza del escritor. El colaborador que te hace escribir mejor y terminar el libro. |
| `/humanink:style` | Editor de estilo | Estudia tu voz a partir de lo que ya has escrito y de tus referentes literarios, y redacta la guía de estilo definitiva del proyecto en dos niveles, macro y micro, con una tabla de mezcla de estilo por tipo de prosa. Con --informe, hace en su lugar el informe de estilo literario: la voz de todo el manuscrito en diez ejes, medida y comparada con tus referentes, con un gráfico de araña por autor. |
| `/humanink:ghostwriter` | Escritor fantasma | Escribe, reescribe o amplía capítulos siguiendo todos los documentos del proyecto. Cuatro modos de trabajo y pasada anti-IA integrada. Con un Word por capítulo guarda la versión siguiente, con control de cambios; con el libro entero en un Word, entrega solo el texto nuevo en un Word aparte. No escribe encima de tus ficheros. |
| `/humanink:editor` | Editor de desarrollo | Informe completo de edición de desarrollo. Analiza el manuscrito a fondo: diálogos, descripciones, estilo literario, trama, subtramas, estructuras narrativas y construcción de escenas. Detecta lo que funciona y lo que rompe la novela. |
| `/humanink:reader` | Lector profesional | El informe de lectura integrado en un documento de Word: notas de desarrollo, estilo literario en diez ejes, estructura con la lente de su género (beats y actos en la ficción de trama), tema e idea rectora, personajes, género y tropos, reacción en primera persona, Probabilidad de Publicación Tradicional (0-100), predicción de bestseller por género (0-100), marketing y ventas, plan de revisión con tres opciones y detección de huella de IA (0-100, motor local del Humanizador; detecta, no reescribe). Ficción y no ficción. |
| `/humanink:beta` | Lector beta | Simula la reacción de un lector real de tu público objetivo. Perfil demográfico configurable: sexo, edad, hábitos de lectura y expectativas de subgénero. Veredicto en primera persona, como si acabara de cerrar el libro. |
| `/humanink:integrado` | Informe integrado | Los cinco informes de tu libro de una vez, uno detrás de otro: lectura profesional (con las arañas del estilo), lector beta, editor de mesa, editor de estilo y análisis de mercado. Al final, un Word que los junta con la tabla de notas, dónde coinciden, dónde no y por dónde empezar. Tarda más de una hora, son cerca de 100 páginas y gasta muchos tokens: te lo dice antes de empezar y espera tu sí. Un informe que ya tengas de esta versión del libro no se repite; la lectura profesional cuenta siempre, y los otros cuatro, si los pediste sueltos, solo con --conservar. |
| `/humanink:guion-escenas` | Guion de escenas | De la biblia de tu libro (y de tu escaleta y tu guía de estilo, si las tienes) al plan escena a escena: los capítulos, las escenas y la ficha de cada una (punto de vista, objetivo, qué pasa, qué se revela, qué se siembra, tono, cómo escribirla y el gancho final). Es un plan, no el texto: no escribe ni una frase de tu libro. Si aún no tienes manuscrito, te deja también un Word en blanco para escribir, con la ficha de cada escena en un comentario. Antes de empezar te dice cuánto tarda y cuánto gasta, y espera tu sí. Si se corta, sigue donde se quedó. |
| `/humanink:verificar-escena` | Verificar escena | La escena que acabas de escribir, contra su ficha del guion de escenas y contra la biblia: campo a campo (punto de vista, objetivo, qué pasa, qué se revela, qué se siembra, tono, cómo escribirla, gancho), las reglas del encargo y los datos (nombres, fechas, lugares). Te dice lo que cumple y lo que falta, con la cita de tu texto que lo prueba. No escribe ni una frase de tu libro: como mucho te propone cortes, erratas y datos equivocados, que solo van a tu Word si dices que sí, marcados y en una versión nueva. Sin número, coge la última escena que has escrito. La segunda vez que verificas la misma escena, lo ya probado no se vuelve a pagar. |
| `/humanink:plan` | Planificador de reescritura | Convierte el informe integrado (o los informes editoriales que tengas) en un plan de reescritura por fases y por escenas. Reconcilia las cifras donde los informes no coinciden, midiendo el manuscrito; señala en qué están todos de acuerdo; trocea el libro en escenas con un mapa que hace el script, y reparte el trabajo en Fase 0 (limpieza), Tanda 1 (estructura: cortar, mover, fundir, podar, dejar huecos; sin prosa de la IA), Tanda 2 (contenido) y Corrección, diciendo en cada pasada qué escenas toca y qué hace con cada una. Respeta las zonas intocables y lo que el autor quiera (poda, prosa de la IA o huecos para escribir él). Escribe plan.json, lo comprueba contra el mapa de escenas y saca un Word. Después, cada pasada se aplica al Word del autor como cambios marcados. |
| `/humanink:fase0` | Fase Cero | La limpieza mecánica que precede a cualquier reescritura: rayas de diálogo según la norma tipográfica, comillas rectas a angulares, puntos suspensivos, tildes que faltan de forma sistemática, canon de entidades (nombres que bailan entre grafías), y cortes de escena donde no los hay; y avisa de los capítulos sin estilo de encabezado. Todo con control de cambios agrupado por autor de revisión, para aceptar o rechazar cientos de correcciones de un clic. Es el paso con más efecto por esfuerzo de una reescritura y no exige ninguna decisión creativa. |
| `/humanink:pasada` | Pasada de reescritura | Ejecuta una pasada del plan sobre el Word del autor y escribe la versión siguiente, con todos los cambios marcados. Lee plan.json para saber qué pasada toca; si el plan va por escenas, lee solo las escenas de esa pasada, no el libro entero. Lo que es de estructura (cortar, mover, fundir, dejar un hueco) lo monta un script con el texto del autor tal cual; la IA solo propone la poda y, en la segunda tanda y si el autor lo permite, la prosa nueva. Cada cambio lleva el nombre de su escena para aceptarlo o rechazarlo en Word, y se comprueba que rechazar la pasada devuelve exactamente la versión anterior. Nunca se sobrescribe nada. |
| `/humanink:bitacora` | Bitácora de la reescritura | El registro acumulativo de una reescritura: el estado de un vistazo, qué se hizo versión a versión, las decisiones numeradas del autor, los motivos ya cosidos en el texto (para no volver a explicarlos), las zonas intocables y lo que queda. Es lo que permite retomar un proyecto semanas después sin releerlo todo, y lo que convierte una reescritura en algo auditable. |
| `/humanink:copyeditor` | Corrector | Tres pasadas sobre tu manuscrito: corrección de línea, de estilo y ortotipográfica. Cada cambio llega marcado para que lo aceptes o lo rechaces uno a uno. |
| `/humanink:typesetter` | Maquetador | Reúne todos los capítulos, genera las páginas de cortesía y legales y produce cuatro formatos listos para publicar: HTML+CSS Paged Media como maestro, PDF, EPUB y un Word en A4. |
| `/humanink:agent` | Agente literario | Prepara la query letter (el correo de presentación a editoriales), el briefing editorial completo (sinopsis con spoilers, público, títulos comparables, juicio literario y perspectivas comerciales) y un Excel de seguimiento con al menos diez editoriales del género, con contactos y columnas para seguir cada envío. |
| `/humanink:copywriter` | Copywriter | Escribe la contraportada (tres versiones con ganchos distintos), la biografía breve para solapa, los taglines y la ficha completa de Amazon/KDP con HTML optimizado. Antes de escribir una sola palabra lee el briefing, el libro, el análisis de mercado, el informe de lectura y estudia cómo lo hace la competencia. |
| `/humanink:cover` | Diseñador de portada | Propone tres conceptos de portada con prompts para herramientas de IA, desarrolla el elegido con paleta, tipografía y composición, y produce la cubierta completa de tapa blanda 6×9" para KDP (portada, lomo y contraportada) en PDF con las medidas exactas calculadas desde el número de páginas maquetadas. También prepara la portada del ebook en una plantilla HTML para que la exportes a JPG. |
| `/humanink:community` | Community manager | Estrategia de contenido para dos redes (principal y complementaria) con dos embudos y sus KPI, calendario mensual detallado, producción de banners, carruseles y guiones de vídeo con las medidas exactas de cada plataforma, y análisis semanal del rendimiento orgánico con conclusiones y mejoras. |
| `/humanink:humanizer` | Humanizador | Detecta huellas de IA en tu texto (puntuación 0-100, según frases típicas de IA, ritmo y vocabulario) y reescribe los fragmentos más artificiales conservando tu voz narrativa. |
| `/humanink:auditor` | Auditor de autoría | Lleva el registro de quién ha escrito qué en tu libro y te da tu HAS (Human Authorship Score, de 0 a 100). El registro se guarda en la carpeta del libro, sin conector: compara los ficheros y anota lo que escribe cada colaborador de HumanInk y lo que cambias tú después. Saca un certificado en PDF, que es un borrador para ti. |
| `/humanink:procedencia` | Escáner de procedencia | Le dice al autor qué marcas lleva de verdad su fichero. Desde el 2 de agosto de 2026 Anthropic marca todo el texto de Claude por el Reglamento europeo de IA, y las imágenes llevan metadatos C2PA firmados, pero el autor no tiene forma de saber qué viaja dentro de su propio manuscrito. Detecta caracteres Unicode invisibles, homoglifos, manifiestos C2PA en las imágenes incrustadas en un .docx y los metadatos del propio documento (quién, con qué, cuánto tiempo). Es explícito con lo que NO puede comprobar: la marca de texto de Claude todavía no tiene detector público, y no encontrar marcas nunca significa que el texto sea humano. |
| `/humanink:kdp-audit` | Auditor de fichas de Amazon KDP | Auditoría completa de la página de un libro en Amazon a partir de su ASIN. Analiza título, subtítulo y palabras clave, BSR y categorías con la posición exacta en cada una, calidad de portada y visibilidad en miniatura, ISBN propio o de KDP, reseñas y valoración media, formatos y traducciones disponibles, cumplimiento de la política de metadatos de KDP, precio por formato, inscripción en KDP Select y antigüedad de la publicación, y lo compara con tres o más competidores mejor posicionados en las mismas categorías. Entrega una nota por aspecto y una global sobre 100, un plan de mejoras priorizado en Word y un audit.json legible por máquina para seguir la evolución. |
| `/humanink:projects` | Cartera de proyectos | Un panel HTML vivo con todos los proyectos de escritura del autor (libros, series, lanzamientos, cursos). Mantiene un proyectos.json sencillo y repinta un panel autocontenido con una ficha por proyecto (estado, área, próximo hito) y un Gantt en SVG con la línea de hoy. Se actualiza HABLANDO — «añade el proyecto X», «marca el hito Y como hecho», «retrasa Z una semana» — sin formularios ni herramientas externas. |
| `/humanink:agenda` | Agenda | Convierte la conversación en eventos de calendario, borradores de correo y listas de tareas usando los conectores de Google (Calendar y Gmail) CUANDO el autor los tenga autorizados en Claude. «Ponme esto en el calendario», «prepárame una respuesta para mi editora», «lleva los hitos del proyecto al calendario». Degrada con limpieza: si los conectores no están autorizados lo dice en una línea, explica dónde activarlos y ofrece una agenda en markdown. Nunca envía correo ni borra eventos —solo borradores y eventos nuevos, y siempre con confirmación explícita—. |
| `/humanink:brain` | HumanInk Brain (18) | Tu segundo cerebro en disco: responde solo desde tus propias notas, y te dice de dónde lo ha sacado. |

**Herramientas de control del proyecto:**

| Comando | Para qué |
|---|---|
| `/humanink:help` | Ayuda de HumanInk — La chuleta visual de todos los comandos del plugin, agrupados por fase, con qué hace cada uno y sus opciones principales. Es una tarjeta de referencia, no un menú: eliges tú qué ejecutar. |
| `/humanink:recepcion` | Recepción — La puerta de entrada: le dices qué quieres hacer hoy con tu libro y te pone en contacto con el colaborador que lo hace, diciéndote antes qué necesita de ti y cuánto va a tardar. No trabaja el texto: reparte. |
| `/humanink:log` | Registro del sistema — Se ejecuta solo al terminar cada colaborador y anota cada operación (colaborador, comando, tokens de entrada y salida, documentos) en ~/.awos. Invócalo a mano para ver la traza cronológica de todo lo que se ha hecho. La vista de conjunto —autoría y uso resumidos— está en el panel de HumanInk Studio. |

## El registro de autoría (AWAP): lo que sí, y lo que no

Esta edición lleva el **registro de autoría local**: `/humanink:auditor`. Todo se guarda en la
carpeta de tu libro (`.awap/local/`), sin conector.

- **Anota solo.** Lo que escribe cada colaborador de HumanInk y lo que cambias tú después se
  mide comparando los ficheros, palabra a palabra. Solo una cosa que recordar: mientras la IA
  trabaja en la conversación (en el libro o en otra cosa), no guardes cambios tuyos en los
  ficheros del libro.
- **La procedencia va con el texto.** Un párrafo de la IA pegado en tu novela, cambiado de sitio
  o guardado con otro nombre sigue contando como de la IA.
- **Tu Human Authorship Score**, de 0 a 100, con su desglose por niveles.
- **Un certificado en PDF**, en la carpeta del libro.

**Lo que NO es:** un certificado verificable por terceros. El registro empieza el día que lo
abres (lo anterior lo declaras tú, y así consta), no está anclado en ningún servidor y quien
tenga la carpeta podría rehacerlo. El PDF lo dice con esas palabras: es un **borrador para ti**.
El certificado que puede comprobar una editorial, un agente o un registro se emite con
**HumanInk Studio**.

**Qué guarda:** para poder comparar, `.awap/local/` conserva una copia comprimida del texto de
cada documento tal como estaba la última vez que se miró. Si compartes o subes la carpeta
del libro, va dentro.

Empieza con `/humanink:auditor "<carpeta del libro>" --init`. Cuanto antes, mejor: el registro
no se puede reconstruir después.

## Lo que no incluye

- **Publicista** — Amazon Ads y Meta Ads (Facebook e Instagram) para autores y libros. Ahora mismo no va en ninguna edición.

La estrategia sí la tienes aquí: **Analista de mercado** y **Community manager**.

## Qué necesitas

- **Claude Desktop** (Mac o Windows) con **Cowork**, plan **Pro como mínimo**.
  HumanInk funciona sobre tu propio Claude: no te facturamos tokens.
- Para algunas cosas hacen falta además programas o librerías que **no vienen en el plugin**:
  - Marcar los cambios en Word y comparar versiones: la librería `lxml`.
  - Portada completa de KDP (`/humanink:cover --wrap`): la librería `Pillow`.
  - PDF de maquetación (`/humanink:typesetter`): WeasyPrint, Prince o Google Chrome.
  - EPUB de KDP (`/humanink:typesetter --epub`): `pandoc` y `epubcheck`
    (`brew install pandoc epubcheck`, una vez).
- `/humanink:diagnostico` te dice qué tienes y qué falta.

## Licencia

Licencia **personal**, válida mientras seas miembro de Mientras Escribimos. No es transferible.

---

*HumanInk — Human ink. AI team. Your authorship, proven.* · https://humanink.io
