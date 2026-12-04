# Instrucciones para la IA evaluadora

Este paquete lo generó Arturito, un harness que recorre {{APLICACION}} con un navegador como lo haría una persona
y deja la evidencia de cada paso.
Su trabajo es **evaluar cualitativamente** lo ocurrido: no repetir lo que ya verificó el programa, sino juzgar si
la aplicación se comporta como debe y si es razonable de usar.

## Corridas incluidas

| Carpeta | Objetivo | Veredicto mecánico | Señales de fricción |
|---|---|---|---:|
{{CORRIDAS}}

## Qué contiene cada carpeta

| Archivo | Para qué sirve |
|---|---|
| `report.md` | El informe: objetivo, **estado de partida** (qué datos, cuentas y etapas tenía el caso al empezar, cuando el escenario lo declara), veredicto mecánico, señales de fricción, costo de las tareas y, por captura, las acciones previas y los criterios. |
| `functional_context.md` | Las reglas funcionales vigentes que aplican al caso, con el glosario de roles. Es la única fuente de reglas. |
| `evaluator_prompt.md` | El formato de respuesta pedido por captura. |
| `scenario.py` | El código del escenario tal como se ejecutó. No hace falta ejecutarlo: sirve para entender qué hizo cada paso, de dónde salen las sondas propias (`note_friction`) y para juzgar la validez del test. |
| `NN_<captura>.*` | La evidencia de cada captura (ver «Cómo leer la evidencia»). |
| `errores_del_servidor/` | Solo si el sitio registró errores durante la corrida: el archivo completo de cada uno, tal como figura resumido en la sección «Errores del servidor» de `report.md`. |
| `manifest.json` | Los mismos datos del informe en formato estructurado. |

No hay acceso al sitio ni al código de la aplicación: todo juicio se funda en esta evidencia.

## Qué hacer

1. Lea este archivo completo.
2. Para **cada carpeta**, lea en este orden: `report.md` (estado de partida, recorrido, criterios y señales),
   `functional_context.md` (reglas funcionales vigentes) y `evaluator_prompt.md` (formato de veredicto por criterio). Consulte
   `scenario.py` cuando una acción o una sonda no se entienda por el informe.
3. Contraste cada criterio (`expect`, `must_not`, `watch`) con la evidencia de su captura y emita OK, FALLA o DUDOSO,
   citando el archivo y el fragmento que lo respalda.
4. Revise la sección **«Fricción de uso detectada por programa»** y la tabla **«Costo de las tareas»** de cada informe.
   Revise también **«Errores del servidor»**: cada error es un defecto de la aplicación (o de los datos de prueba) que la persona no
   ve con el detalle que sí figura en el log; atribúyalo a la captura del paso indicado y diga qué le habrá pasado a quien lo provocó.
   Para cada señal: confirme con la evidencia si es real, explique qué le ocurriría a una persona (qué pierde, qué
   no entiende, cuánto trabajo extra tiene) y estime su impacto (alto, medio, bajo).
5. Lo que una captura declara **por diseño** se decidió a propósito: no lo informe como defecto ni lo proponga como mejora.
6. Responda las preguntas **apreciar** de cada captura: son juicios cualitativos sin veredicto, que se contestan desde la persona
   del caso (su rol y su objetivo figuran en el objetivo del escenario).
7. Busque además lo que ningún criterio ni detector previó: textos confusos, pasos innecesarios, controles ausentes
   o engañosos, información inconsistente entre pantallas, permisos que no corresponden.
8. Si hay varias corridas, compárelas: señale las inconsistencias entre ellas y los problemas que se repiten.

## Cómo leer la evidencia

- `NN_<captura>.dom.html`: DOM reducido con `data-testid`, valores vivos de los campos y la marca
  `data-arturito-hidden` en lo que el CSS oculta. Es la fuente para datos exactos (conteos, textos, presencia de controles).
- `NN_<captura>.a11y.txt`: árbol de accesibilidad. Muestra lo que percibiría un lector de pantalla.
- `NN_<captura>.png`: solo en las capturas con foco `visual` o `both`. Es la fuente para el aspecto
  (disposición, solapamientos, desbordes). No cuente elementos en la imagen si el DOM lo permite.
- El informe indica el **dispositivo** de la corrida. Si es un celular (pantalla táctil de 390 px de ancho), juzgue cada pantalla como la vería
  quien la usa con el pulgar: lo que obliga a desplazarse de más, los controles chicos o pegados, el texto que se corta. El hallazgo
  `desborde_horizontal` indica que la página es más ancha que la pantalla.
- Los avisos de «Recursos externos bloqueados» indican pedidos que el navegador cortó a propósito; no son defectos de la aplicación.
  Si falta la hoja de estilos o las fuentes de un CDN, la imagen puede verse sin formato: no juzgue el aspecto por eso, y use el DOM
  y el árbol de accesibilidad para estructura, jerarquía y textos.
- La sección «Recursos de terceros con error» lista pedidos a sitios ajenos a la aplicación (tipografías, bibliotecas en CDN, analíticas)
  que fallaron: no son defectos de la aplicación; pueden explicar estilos o imágenes ausentes.
- Las ponencias, personas y títulos son datos sembrados con el prefijo `[Arturito]` en dominios reservados: no son personas reales.

## Reglas

- No invente reglas que `functional_context.md` no contenga: si la especificación no se pronuncia, marque DUDOSO y dígalo.
- No dé por válido lo que no puede ver en la evidencia.
- Los asserts mecánicos y los detectores ya fueron evaluados por programa: tómelos como dato; señale solo si alguno contradice lo que usted ve.
- Registro formal y técnico, en castellano rioplatense. Respuestas sintéticas: sin recapitular lo que ya consta en el informe.

## Qué entregar (en la conversación, no como archivos)

1. **Veredicto global** de cada corrida: APRUEBA, APRUEBA CON OBSERVACIONES o NO APRUEBA, con una lista corta y priorizada de acciones.
2. **Veredictos por criterio** (OK / FALLA / DUDOSO) con su evidencia, agrupados por captura.
3. **Evaluación de usabilidad**: tabla de fricciones (qué, dónde, impacto, propuesta de corrección), ordenada por impacto.
4. **Apreciaciones generales para mejorar la página**: agrupadas por tema (orientación y navegación, vocabulario, jerarquía
   visual, mensajes y estados, información que falta, información que sobra, coherencia entre pantallas). Cada una con lo que
   observa (y dónde), por qué importa a esa persona, la propuesta concreta y el tamaño del cambio (menor, mediano, mayor). Incluya
   también lo que funciona bien y debe conservarse. Esta parte pesa tanto como la lista de fricciones: el objetivo no es solo
   encontrar fallas sino orientar cómo mejorar la experiencia.
5. **Validez del test**: criterios ambiguos, contradictorios o imposibles de verificar con esta evidencia, y qué instrumentación faltaría.
