# Guía para escribir escenarios de Arturito

Un escenario es un script Python que recorre un caso de uso **por la interfaz**, toma capturas con criterios de aprobación,
verifica de forma mecánica lo verificable y deja que los detectores señalen fricción de uso. Esta guía es lo único que hace
falta para redactar uno.

## 1. Principios

1. **Como una persona:** solo se usa la interfaz (clics, campos, menús, subida de archivos). No hay atajos al servidor ni a la
   base. Si el recorrido humano es largo, el escenario es largo.
2. **Lo mecánico, mecánico; lo cualitativo, al evaluador.** Cantidades, textos exactos, presencia o ausencia de un control se
   verifican con `expect_*` o `assert_count`. «¿Se ve bien?», «¿el mensaje es claro?», «¿corresponde mostrar esto?» van como
   criterios de la captura.
3. **Reproducible:** el escenario termina con el sitio en un estado conocido y empieza con un `reset()` por clave natural.
4. **Sin esperas fijas.** Cada acción espera a que la página quede inactiva (`window.__arturito.isIdle()`).
5. **Nada de silenciar errores:** no se captura una excepción para seguir. Si algo falla, el escenario falla.
6. **Lo cualitativo no se limita a defectos.** Cada captura puede llevar preguntas `appraise`: juicios abiertos sobre la experiencia
   (orientación, vocabulario, jerarquía, qué falta o sobra) que el evaluador responde desde la persona del caso. Sirven para mejorar
   la página, no solo para encontrar fallas. Ver la sección 4.
7. **Los criterios salen de la especificación**, citada en `spec_refs`. Si una regla no está en las pautas, el criterio lleva
   `watch` («¿corresponde?»), no `expect`.
8. **Un escenario vale más cuando busca fricción, no solo el camino feliz.** Conviene recorrer lo que una persona real hace mal
   (escribir con mayúsculas y guiones, enviar un formulario incompleto, volver atrás, equivocar un rango de fechas) y observar qué
   se pierde, qué se entiende y cuánto cuesta recuperarse. Ver `scenarios/perfil_friccion_formulario.py`.

## 2. Esqueleto

```python
from arturito import Scenario

TAGS = ["perfiles"]                      # opcional: permite --tag perfiles

sc = Scenario(
    id="perfil_alta_y_vista_publica",    # snake_case funcional (nombra la carpeta de salida)
    goal="Frase con el objetivo del caso.",
    accounts=["autor", "visitante"],     # alias de [accounts] del arturito.ini
    profile_dataset="default",           # "default" = el elegido por --profile-dataset o por el ini; None = sin dataset
    spec_refs=["perfiles#alta"],         # ver sección 6
    natural_key="perfil_prueba_22",      # clave de reset; la dirección real será  arturitoperfilprueba22
    supports=["perfil_alta"],            # capacidades que el escenario exige al dataset
)
profile = sc.data.profile

with sc.setup():
    sc.reset()                           # borra lo previo de la clave natural (con la cuenta propietaria)

with sc.as_user("autor") as u:           # inicia sesión; exige que el servidor declare la cuenta «de prueba»
    with u.task("Alta del perfil"):      # mide interacciones, cargas de página, espera y tiempo de la tarea
        u.goto("perfil.nuevo")
        u.fill("campo.fullName", profile.name)
        u.fill("campo.web", sc.uri)
        u.click("formulario.enviar")
    u.expect_text("contenido.nombre", profile.name)
    u.snap("perfil_creado", focus="both",
           expect=["Se muestra el nombre del perfil"],
           must_not=["Se ofrece publicar trabajos que no existen"],
           watch=["¿El encabezado resulta claro para quien recién crea el perfil?"],
           spec=["perfiles#alta"], echo=[profile.name])

sc.finish()
```

## 3. Verbos de `u` (sesión de usuario)

| Verbo | Qué hace |
| --- | --- |
| `goto(ruta, **p)` / `goto_public(ruta, key=...)` | Navega a una ruta con nombre (sección 5). `key=` es la clave natural; `uri=` la dirección completa. |
| `goto_url("/ruta")` · `goto_href(direccion_completa)` | Navega a una ruta literal (solo si no existe clave) o a una dirección tomada de la propia página, como un enlace del menú. Todas las navegaciones aceptan `expect_status=404` (u otro): declara el HTTP esperado, que se verifica y deja de figurar como hallazgo. |
| `fill(testid, valor)` · `fill_rich_text(testid, texto)` · `select(testid, value= o label= o index=)` · `check(testid, was_checked=)` · `uncheck(testid, was_checked=)` · `press` | Interacción con campos. `fill` compara lo tipeado con lo que quedó en el campo y registra una fricción si el sitio lo modificó. `select` por `value` elige por el valor de la opción (lo más estable); `index=0` es la opción de aviso («Seleccionar…»). |
| `click(testid)` | Clic. Para elementos repetidos: `id="12"` (data-id), `key="resumen"` (data-key) o `nth=0`. Al pulsar `formulario.enviar` se inspeccionan los errores de validación: uno que no se ve (por ejemplo, en otra pestaña) se registra como fricción. |
| `upload(testid, [rutas])` | Sube archivos (`profile.works_files`, `dataset.generated_dir / work.file_name`). |
| `warn_if_text_present(texto, motivo)` | Deja un aviso en el informe, sin detener la corrida, si la página contiene el texto, y dice en qué fragmentos aparece. Sirve para lo que puede estar por motivos ajenos al escenario (por ejemplo, datos de prueba que conservan otras corridas en un listado). |
| `expect_visible` · `expect_absent` · `expect_text(testid, texto, exact=False)` · `expect_text_absent(texto)` · `expect_text_present(texto)` · `expect_checked(testid, True o False)` · `expect_value(testid, valor)` (el `value` de un campo o selector) · `expect_count(testid, n)` · `expect_enabled` · `expect_disabled` · `expect_url(fragmento)` | Verificaciones mecánicas: si fallan, el escenario se detiene. |
| `snap(nombre, ...)` | Captura de evidencia (sección 4). |
| `task("nombre")` | Contexto que mide el costo de una tarea de usuario; aparece en la tabla «Costo de las tareas» del informe. |
| `note_friction(Finding(...))` | Sonda propia del escenario: registra un hallazgo de usabilidad que el escenario detectó por su cuenta (por ejemplo, un dato que se perdió al reintentar). |
| `field_value(testid)` · `selected_file_count(testid)` | Lectura de lo que hay en un campo, para comparar o sondear. |
| `click_summary_link(posicion=0, containing=None)` | Sigue un enlace del resumen de errores del formulario (con `containing`, el que contiene ese texto) y verifica que el foco quede en un campo visible (si está en otra pestaña, el enlace debe llevar a ella). |
| `side_menu_entries()` | Las entradas del menú lateral del backoffice (`testid`, `href`, `label`), para recorrerlas con `go_to_side_menu_entry`. |
| `go_to_side_menu_entry(entrada, expect_status=None)` | Abre una entrada del menú lateral. En computadora navega a su dirección; en celular (`--mobile`) la toca como una persona: abre el panel, despliega el grupo y el conjunto que la contienen y la pulsa. |
| `open_side_menu()` · `close_side_menu()` | Abren y cierran el panel del menú lateral, para capturarlo abierto. En computadora no hacen nada, de modo que el mismo escenario sirve para los dos dispositivos. |
| `is_mobile` | `True` si la corrida navega como un celular. Permite agregar una pregunta de apreciación o un paso solo para ese dispositivo. |
| `click_link(texto, nth=0)` · `click_button(texto, nth=0)` · `click_text(texto, nth=0)` | Pulsan un enlace, un botón o un texto (título de un desplegable) por lo que la persona ve, para lo que no lleva `data-testid`. `texto` admite coincidencia parcial. |
| `click_link_in(texto_de_contenedor, enlace)` | Sigue el enlace que está junto a un texto (p. ej. «Ver el envío» de la tarjeta con cierto título), en vez del primero de la página. |
| `check_in_row(fila, texto, control)` · `click_in_row(fila, texto, control, key=)` | Marcan un control, o pulsan una acción, en la fila de un listado cuyo texto contiene `texto` (los de la moderación: `lista.fila`, `lista.seleccionar`, `lista.accion`). |
| `answer_dialog(boton, texto="")` | Responde un diálogo emergente: completa su campo (si se indica) y pulsa el botón por su rótulo exacto (p. ej. «Rechazar» con el motivo). |
| `fill_labeled(rotulo, valor)` | Completa un campo por su rótulo accesible (el buscador de las actas). |
| `count_links(texto, exact=False)` · `expect_link(texto)` | Cuentan o verifican enlaces por su nombre; con `exact=True` el nombre debe coincidir completo (un botón «Citar «título»» no cuenta como el enlace del título). |
| `account_email` | El correo de la cuenta de la sesión, para cargarla como autora o coordinadora de lo que se arma. |

`fill_rich_text` escribe en un campo con editor de texto enriquecido: tanto el editor básico del sitio (`[data-aa-rich-text]`, una zona `role=textbox` que copia lo escrito al área oculta al perder el foco, lo cual se verifica) como CKEditor. Espera a que el editor esté listo; si no llega a inicializarse, escribe en el campo plano y registra un hallazgo. Tras un interruptor que se guarda sin recargar la página, conviene recargar con `goto` y afirmar el estado con `expect_checked`: así se comprueba que el cambio persistió y no solo que el control se movió.

`check` y `uncheck` avisan cuando la acción no cambió nada (el control ya estaba en ese estado). `was_checked=` declara el estado previo
esperado: si no coincide, el escenario se detiene, porque el paso ya no hace lo que describe.

`select`, `check` y `uncheck` avisan cuando la acción no cambió nada. Para **preparar datos** con un control que la aplicación puede ofrecer
ya en el estado buscado (el primer eje o la primera actividad de una lista, una opción activada por omisión), `ensure_selected(testid, label)` y
`ensure_checked(testid)` y `ensure_unchecked(testid)` lo dejan en ese estado y, si ya lo estaba, no hacen nada ni avisan. En el recorrido evaluado se siguen usando `select`,
`check` y `uncheck`, que sí dejan constancia de que el paso no verificó el cambio.

`sc.as_user(alias, log_in=False)` abre la sesión de la cuenta sin ingresar; después, `login(from_current_page=True)` ingresa con el formulario que
la página ya muestra (por ejemplo, el aviso de una pantalla que requiere sesión) y permite verificar adónde vuelve el sitio.

Otras: `sc.as_anonymous()` (sin sesión), `sc.reset(owner="alias", kind="perfil" o "evento")`, `sc.display_name("Texto")` (agrega el
prefijo `[Arturito]`), `sc.uri` (dirección con prefijo), `sc.setup()` (precondiciones: sin evidencia obligatoria).

### Estado de partida

`sc.describe_starting_state(markdown)` agrega al informe una sección «Estado de partida»: qué datos, cuentas y etapas tenía el caso
al empezar. El evaluador la necesita para saber qué debía ver (qué ponencia estaba aceptada, quién coordinaba qué). Los escenarios de
congreso la generan con `built.describe(...)`; los demás la arman con `workflows.starting_state(cuentas, hechos)`, que recibe un
diccionario alias → rol y una lista de hechos sobre los datos existentes al comenzar. Todo escenario debe declararla y formular
`appraise` en sus capturas (una prueba lo exige).

### Congreso armado por la interfaz (`arturito.congress`)

`congress.build(sc, organizer, author, coordinator, nombre_del_evento, stages=...)` arma, con las tres sesiones ya abiertas, un
congreso completo **por la interfaz** (nada se escribe por otra vía): evento público, tres ejes, una sede con dos salas, tres mesas
con coordinación (la cuenta `coordinator` coordina las mesas 1 y 3), ocho ponencias del dataset `jornada_chica` enviadas por la cuenta
`author` (tres de ellas con su correo como primera autora) y, según `stages`, las etapas `STAGE_EVALUATION` (se abre la evaluación),
`STAGE_MODERATION` (cinco aceptadas, una rechazada con motivo, dos pendientes), `STAGE_PROGRAM` (programa del primer día, inscripción
abierta, funciones publicadas) y `STAGE_PROCEEDINGS` (actas creadas y publicadas). `MODERATION` exige `EVALUATION` y `PROCEEDINGS` exige
`MODERATION`. Devuelve un `Congress` con `tables`, `papers`, `paper(clave)`, `papers_with_outcome(...)`, `coordinated_tables()` y
`describe()`, para que el escenario derive sus criterios de lo sembrado y no de números sueltos. Para cambiar la estructura se edita
`TABLE_PLANS` y `PROGRAM_BLOCKS`; las pruebas de `tests/test_congress.py` cuidan que siga siendo consistente con el dataset.

El armado tarda alrededor de 80 segundos: conviene pedir solo las etapas que el escenario necesita.

### Flujos reutilizables (`arturito.workflows`)

Recorridos completos que varios escenarios comparten, escritos con los mismos verbos: `create_profile`, `fill_work_form`,
`attach_document`, `load_work` (alta de un trabajo con su documento; verifica que el sitio lo haya guardado; sin `year`, usa el de la columna `anio` del dataset), `load_profile_works` (todos los trabajos del dataset), `edit_work_title` y `create_event`.
Para perfiles: `complete_profile_data(user, info, image_path, cv_path)` completa «Datos del perfil» con lo que declara el dataset; `set_presentation(user, useType="1", recent_count=4, ...)` cambia las preferencias de «Presentación de trabajos» (ruta `perfil.presentacion`; los nombres son los de `PRESENTATION_CHOICES`; cada cambio se guarda al instante); `apply_subject(user, titles, subject, is_new)` aplica una temática a los trabajos elegidos por título y `read_bibliography_file(user, path)` sube un archivo BibTeX, RIS o CSL-JSON desde «Incorporar trabajos».
Un flujo nuevo va ahí cuando lo usan dos escenarios.

### Fricción detectada sin escribir nada

Cada verbo y cada captura alimentan detectores automáticos que figuran en la sección «Fricción de uso detectada por programa»:
`campo_modifica_lo_tipeado` (severidad media), `error_no_visible` (alta), `error_en_otra_pestana` (baja: el resumen visible del
formulario lo lista) y `accion_lenta` (baja: más de 3 s hasta que la página queda utilizable). `campo_modifica_lo_tipeado` no informa los campos que
normalizan por diseño (`FIELDS_NORMALIZED_BY_DESIGN` en `constants.py`; hoy, la dirección `campo.web`, cuya sanitización es necesaria):
el informe deja constancia del cambio como acción y no como fricción. Las capturas suman imágenes rotas
(sondeo HTTP de cada `<img>`) y, con el sitio fuera de modo debug, `traza_tecnica_visible`.

## 4. `snap(...)`

| Parámetro | Uso |
| --- | --- |
| `focus` | `"dom"` (datos: conteos, textos, estados), `"visual"` (aspecto) o `"both"`. **Por omisión `dom`:** pedir imagen solo cuando el aspecto es lo evaluado. |
| `expect` | Qué debe verse. Una oración, observable, **sin números que ya verifica un assert**. |
| `must_not` | Qué no debe verse (permisos, estados incorrectos, datos ajenos). |
| `watch` | Preguntas abiertas sobre lo que la especificación no define. |
| `appraise` | Preguntas de **apreciación** sin veredicto: «¿se entiende qué sigue?», «¿el rótulo es el que usa la persona?», «¿qué le falta para completar su objetivo?». Se redactan desde la persona del caso y apuntan a mejoras, no a fallas. Dos o tres por captura, no más. |
| `by_design` | Decisiones de diseño tomadas a propósito que podrían parecer un defecto (p. ej., que la edición de un envío rechazado siga disponible). El informe las lista aparte y el evaluador no las informa como defectos. Cada una debe respaldarse en una pauta (`spec`). |
| `spec` | Referencias a las reglas que respaldan los criterios. |
| `assert_count=("trabajos.fila", n)` | Falla si la cantidad no coincide (mecánico). |
| `echo=[valores]` | Cada valor sembrado debe verse en pantalla o en algún campo: detecta datos perdidos o deformados. |
| `mask=[regex]` | Enmascara fechas, identificadores u otros valores variables en el DOM reducido. |
| `element="testid"` | Captura solo ese contenedor. |
| `strict=True` | Un hallazgo automático hace fallar el escenario. |

Los hallazgos automáticos (texto `undefined`/`null`/`NaN`, claves crudas, enlaces vacíos, imágenes rotas, regiones `*.contenido`
vacías, errores de consola y de red) se informan solos en cada captura.

**`watch` y `appraise`.** `watch` es una pregunta con respuesta posible («¿la mesa se identifica por su nombre?»): el evaluador emite
OK, FALLA o DUDOSO. `appraise` no tiene veredicto: pide un juicio fundado en prosa («para quien busca su mesa, ¿el camino es evidente?»).
Un buen `appraise` nombra a la persona y su objetivo, y no se puede contestar con sí o no.

**Cómo escribir un buen criterio.** Observable y específico: «El listado muestra los títulos con tildes y eñes sin deformarse»,
no «el listado está bien». Un criterio por idea. No repetir lo que ya verifica un assert. Lo que depende de una decisión de
producto sin regla escrita va en `watch`.

## 5. Rutas con nombre

`login`, `inicio`, `perfil.nuevo`, `perfil.backoffice`, `perfil.datos`, `perfil.preferencias`, `perfil.permisos`,
`perfil.trabajo_nuevo`, `perfil.incorporar`, `perfil.bandeja`, `perfil.baja`, `perfil.publico`, y las de eventos: `evento.nuevo`,
`evento.backoffice`, `evento.general`, `evento.plazos`, `evento.paginas`, `evento.permisos`, `evento.baja`, `evento.publico`,
`mis_eventos`, `eventos`, y las del armado y la consulta (`evento.eje_nuevo`, `evento.mesa_nueva`, `evento.sede_nueva`, `evento.sala_nueva`,
`evento.tipos_envio`, `evento.ponencias`, `evento.bloque_nuevo`, `evento.programa`, `evento.inscripcion`, `evento.actas_crear`,
`evento.actas_modificar`, `evento.nube_resumenes`, `evento.nube_filiaciones`, `evento.participantes`, `evento.envio_nuevo`, `evento.envios_publico`, `evento.programa_publico`,
`evento.programa_listado`, `evento.actas_publico`, `evento.inscripcion_publico`) (ver `arturito/routes.yaml`). Las que llevan `{uri}` usan la dirección del escenario; con `key=` se indica otra clave natural.

La **dirección** de una entidad es `address_prefix` + clave natural, normalizada como lo hace el campo del sitio (solo `a-z`, `0-9` y
punto): con `address_prefix = arturito`, la clave `perfil_prueba_22` da `arturitoperfilprueba22`.

## 6. `spec_refs`

Se resuelven contra las pautas (`[specs] dir`). Alias disponibles (`arturito/spec_map.yaml`): `perfiles#modelo`, `perfiles#actores`,
`perfiles#alta`, `perfiles#trabajos`, `perfiles#vista-publica`, `perfiles#permisos`, `perfiles#visibilidad`, `perfiles#vocabulario`,
`perfiles#importacion`, `eventos#alta`, `eventos#configuracion`, `eventos#vista-publica`, `eventos#recepcion`, `eventos#moderacion`, `eventos#programa`,
`eventos#inscripcion`, `eventos#actas`, `eventos#roles` y `cuentas#prueba`. También sirve
`documento#ancla` directa (`funcionales#41-perfil`). Una referencia inexistente detiene el
escenario. `functional_context.md` incluye el glosario de roles y **solo** las secciones citadas: citar de más infla el contexto
(`perfiles#visibilidad` y `perfiles#vocabulario` son largas).

## 7. Datasets

`sc.data.profile` ofrece `name` (con prefijo), `works` (los que el sitio acepta), `rejected_works`, `works_files`, `rejected_files`,
`authors` y `display_title(work)`. Datasets: `perfil_simple` (5 trabajos con casos borde: título larguísimo, eñes y emoji, autora
sin afiliación, sin resumen, archivo grande), `perfil_bordes` (un archivo de formato no admitido), `perfil_extenso` (80 trabajos),
`perfil_sigeva` (requiere credenciales; corrida sensible). Para recorrer tipos de perfil y preferencias: `perfil_persona` (investigadora con descripción, disciplina, dos filiaciones, imagen, currículum y cinco trabajos de cinco tipos), `perfil_catedra` (datos mínimos: solo disciplina, dos trabajos sin resumen), `perfil_presentacion` (ocho trabajos de cinco tipos, cinco años y dos temáticas, con dos sin clasificar) y `perfil_importacion` (archivos bibliográficos en `bibliografia/`: las mismas seis obras en BibTeX, RIS y CSL-JSON —tres completas y tres incompletas— y un texto que no es bibliografía, más dos PDF sueltos).
`works.csv` admite dos columnas opcionales: `anio` (año del trabajo; si falta rige `DEFAULT_YEAR`) y `tematica`. El bloque `profile:` de `dataset.yaml` declara `description`, `discipline`, `affiliations` (lista), `city`, `image` y `cv` (con `true` el generador crea `imagen_perfil.png` y `curriculum.pdf`); `sc.data.profile.info`, `image_file` y `cv_file` los exponen. `dataset.bibliography_file(nombre)` devuelve un archivo estático de `bibliografia/`: se escribe a mano y su resultado se valida con el lector de la aplicación antes de afirmarlo en un escenario.
 Para eventos, `jornada_chica` (12 trabajos, con sus autores y archivos PDF y DOCX) y `congreso_grande` (80 trabajos, para carga alta);
el escenario lo pide con `event_dataset="default"` y lo lee en `sc.data.event` (`works`, `authors_of(work)`, `generated_dir`). El tope por dataset es 80 trabajos. Un escenario declara en `supports`
lo que necesita; si el dataset no lo admite, falla al construirse con un mensaje claro.

## 8. Qué no hacer

- No navegar por rutas internas si existe una clave de menú o de ruta.
- No usar `sleep` ni esperas por tiempo.
- No crear entidades sin prefijo ni con cuentas que el servidor no marque de prueba; no escribir una contraseña en el script.
- No verificar con una captura lo que puede verificarse con un assert.
- No inventar claves de `data-testid`: las que existen están en `app_patches/TESTIDS.md`. Si falta una, se pide agregarla.
- No depender del cron: la conversión de Word a PDF es asíncrona; se verifica que quede **pedida**, no terminada.
- No probar el envío de correo (las cuentas de prueba no reciben) ni formularios con reCAPTCHA.

## 9. Catálogo de escenarios

| Escenario | Estado |
| --- | --- |
| `perfil_alta_carga_edicion_y_vista_publica` | Escrito. Alta de perfil, carga de trabajos con documento, edición y vista pública (con cuenta y anónima). |
| `perfil_baja_y_limpieza` | Escrito. Alta con un trabajo, baja con confirmación y verificación de que perfil y trabajo responden 404. |
| `perfil_friccion_formulario` | Escrito. Descuidos habituales en el alta de perfil y en la carga de un trabajo; busca fricción. |
| `evento_alta_y_configuracion` | Escrito. Alta de evento, fechas (incluido un rango invertido), plazos, páginas, visibilidad y vista pública. |
| `sitio_recorrido_publico` | Escrito. Recorrido de humo por las pantallas públicas e informativas, sin cuentas ni datos; exige HTTP 200 y que las páginas informativas no tengan datos de prueba; en los listados avisa de los que conservan otras corridas. |
| `ingreso_y_errores_publicos` | Escrito. Ingreso vacío y con cuenta inexistente, dirección inexistente y pantallas que requieren sesión. |
| `congreso_coordinador_su_mesa` | Escrito. Quien coordina dos de tres mesas llega desde «Mis eventos», modera sus ponencias (en bloque y una por una, con motivo de rechazo), prueba una pantalla vedada y busca sus mesas en el programa. |
| `congreso_participante_su_acceso` | Escrito. Quien envió tres ponencias (pendiente, aceptada, rechazada) revisa «Mis eventos», se inscribe, busca cuándo y dónde expone y se busca en las actas. |
| `congreso_asistente_programa` | Escrito. Quien no conoce el evento lo encuentra, compara la agenda con el listado de actividades, abre una mesa y se inscribe. |
| `congreso_actas_con_trabajos` | Escrito. Actas con cinco trabajos: vista de quien organiza y del lector, búsqueda, página de un trabajo y regeneración al aceptarse una ponencia más (sin duplicar). |
| `backoffice_recorrido_perfil` · `backoffice_recorrido_evento` | Escrito. Abre cada entrada del menú lateral del backoffice y exige HTTP 200: detecta rutas rotas. |
| `perfil_persona_completa_y_vista_publica` | Escrito (sin correr contra la instancia real). Perfil con todos los datos opcionales y cinco tipos de trabajo; vista de la titular, de un visitante y del público. |
| `perfil_catedra_minima_y_vista_publica` | Escrito (sin correr contra la instancia real). Perfil con datos mínimos: la vista pública no debe mostrar bloques vacíos. |
| `perfil_presentacion_de_trabajos` | Escrito (sin correr contra la instancia real). Agrupar por tipo y por año, ordenar, temáticas, recientes (2 y 4), estilo bibliográfico y portadas; cada preferencia se verifica al recargar y en la vista pública. |
| `perfil_importacion_bibliografia_y_bandeja` | Escrito (sin correr contra la instancia real). Archivo no reconocido, BibTeX con seis obras, repetición (omitidos), completar un trabajo y publicar desde la bandeja; resultado esperado validado con el lector de la aplicación. |
| `perfil_importacion_documentos_sueltos` | Escrito (sin correr contra la instancia real). Dos PDF a la vez desde «Archivos»; evaluación cualitativa. |
| `perfil_importacion_externa_doi_orcid` | Escrito (sin correr contra la instancia real). DOI y ORCID reales; tolera que el servicio externo no responda (queda como hallazgo). Etiqueta `externo`. |
| `perfil_permisos_y_visibilidad` | Escrito (sin correr contra la instancia real). Otorgar edición y administración, último administrador, perfil privado, quitar el permiso; lo que ve cada cuenta. |
| Importación desde SIGEVA | Pendiente (dataset `perfil_sigeva`). |
| Rechazo de un archivo de formato no admitido (`perfil_bordes`) | Pendiente. |
| Cambio de dirección de un perfil con redirección desde la anterior | Pendiente. |

## 10. Antes de entregar un escenario

- [ ] `python -m arturito doctor` sin errores.
- [ ] Corre dos veces seguidas con el mismo resultado.
- [ ] Cada tarea de usuario está envuelta en `task(...)` para que su costo quede medido.
- [ ] Los números de los criterios coinciden con los asserts.
- [ ] Cada `spec` resuelve y alcanza para respaldar los criterios.
- [ ] Ningún criterio contradice las pautas.
