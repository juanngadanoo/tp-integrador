# Registro de decisiones técnicas

## Clase 1 — Matriz de selección de modelos

- **Elección**: Gemini para las dos cosas: `gemini-3.5-flash-lite` (generación) y `gemini-embedding-001` (embeddings).
- **Alternativa evaluada**: Llama 3.2 3B vía Ollama (modelo abierto, corre en la propia PC).
- **Por qué**: rápido (~1 s medido), barato (línea Flash-lite) y con salida estructurada, tool calling y streaming. Un solo proveedor y una sola API key para todo.
- **Cuándo cambiaría**: si el corpus fuera confidencial, a un modelo abierto en servidores propios (los datos no salen de la organización).
- **Detalle**: matriz completa y preguntas guía en `notebooks_clases/actividad.md`.


## 2026-10-20 · Modelo de embeddings: `gemini-embedding-001` a 768 dimensiones

- **Alternativas**: `text-embedding-004` (el que trae el notebook de la cátedra) y `gemini-embedding-2` (multimodal).
- **Por qué**: el corpus es solo texto, así que no hace falta un modelo multimodal como `gemini-embedding-2`. Frente a `text-embedding-004`, es un modelo más nuevo y permite elegir la dimensión (768, 1536 o 3072). Con 768 el índice ocupa 4 veces menos que con 3072 y la búsqueda es más rápida, con poca pérdida de calidad. La dimensión no cambia lo que cobra Google (se paga por el texto enviado), sí el espacio que ocupa el índice.
- **Consecuencia**: con menos de 3072 dimensiones, `gemini-embedding-001` devuelve vectores sin normalizar. Por eso se normalizan en `embeddings.py`.

## Clase 4 — Estrategia de chunking

- **Limpieza (MDN)**: se borran la ficha técnica (salvo `title:`), los botones de navegación y las marcas del sitio web; los links `{{jsxref(...)}}` se reemplazan por su texto visible. Por qué: lo que se repite en todas las páginas hace que los chunks se parezcan entre sí.
- **Chunking**: por caracteres, 800 con solapamiento 120 (15%). Alternativa: por párrafos (máx. 800 o 1200).
- **Por qué**: el corpus tiene bloques de código de hasta 10.400 caracteres; por párrafos, 24 chunks pasarían de 1500. 800 alcanza para una explicación + su ejemplo de código.
- **Cómo lo medí**: cantidad y tamaño de chunks sobre el corpus real (1118 chunks). Pendiente validar con búsquedas en la Clase 8.

## Clase 5 — Umbral de similitud

- **Valor elegido**: 0.6 (reemplaza el provisorio de 0.56).
- **Cómo lo medí**: 4 preguntas reales sobre el corpus de MDN y 2 fuera de dominio, con el índice real (768 dimensiones, `RETRIEVAL_QUERY`). Peor resultado bueno: 0.726; mejor fuera de dominio: 0.516.
- **Por qué no 0.3 (ejemplo de la notebook)**: con Gemini, hasta los textos sin relación dan alrededor de 0.5; 0.3 no filtraría nada.
- **Riesgo**: el puntaje cambia con la redacción de la pregunta; si se cortan respuestas válidas, bajarlo. Revalidar en la Clase 8.

## Clase 5 — Ingesta incremental por documento

- **Problema**: el plan gratuito de Gemini permite 100 embeddings por minuto y 1000 por día; el corpus tiene 1118 chunks.
- **Solución**: `ingestar.py` guarda en Chroma después de cada documento y saltea los ya indexados; ante un 429 se espera un minuto.
- **Consecuencia**: con el plan gratuito, la primera ingesta lleva dos días; si cambia el corpus o el chunking, hay que borrar `data/chroma` y re-ingestar.
- **Resolución**: con una API key de nivel 2 (tier pago) la ingesta completa entró en una sola corrida; la ingesta incremental queda como protección ante cortes.

## Clase 6 — Pipeline RAG: contexto, umbral y citas

- **Valores**: k=3, umbral de similitud 0.6 (el de la Clase 5), presupuesto de contexto de 2600 caracteres.
- **Por qué 2600**: cada chunk ocupa ~833 caracteres con el encabezado de fuente; con los 1500 de la notebook entraba uno solo. Con 2600 entran los 3 completos (~650 tokens) y queda como tope si cambia el chunking o k.
- **Registro**: se busca sin umbral y se filtra después, para registrar todo el top-k con su similitud y distinguir fallas de recuperación de fallas de umbral.
- **Cómo lo medí**: 4 preguntas sobre el corpus real (2 buenas, 1 ambigua, 1 fuera de dominio). La fuera de dominio dio 0.488 y se frenó sin llamar al modelo. Las citas se validan con regex, incluido el formato `[1, 3]`.
- **Pendiente (Clase 7)**: async/await recuperó chunks de un resumen general en vez de `using_promises`; el validador puede confundir índices de código (`lista[0]`) con citas.

## Clase 7 — Diagnóstico y corrección de casos fallidos

- **Casos de prueba**: 9 preguntas sobre el corpus real (3 directas, 2 ambiguas, 2 coloquiales, 2 fuera de dominio) con sus chunks esperados; son la base del dataset de la Clase 8.
- **Fallas**: solo las 2 coloquiales. "Guardar cosas con un nombre" falló en recuperación (`keyed_collections` no entró al top-3). "Esperar una descarga" falló en generación: `using_promises` llegó al prompt, pero entre 2 chunks de otro tema el modelo dijo que no había información.
- **Corrección**: query rewriting para la primera y multi-query para la segunda; las dos pasaron a responder con evidencia del tema. No se agregan al pipeline por defecto: cada una suma al menos una llamada al modelo, así que se usan solo cuando el diagnóstico lo justifica.
- **Pendiente de la Clase 6**: async/await ahora recupera `using_promises` (2.º, 0.726) y lo cita, así que quedó resuelto. Sigue abierto que el validador confunda índices de código (`lista[0]`) con citas; no apareció en estas pruebas.

## Clase 8 — Evaluación y mejora: búsqueda híbrida y reranking

- **Dataset**: 10 preguntas (8 respondibles, 2 fuera de dominio). En 2 casos se agregaron como relevantes chunks de otras páginas que también responden; el "antes" se volvió a medir con la misma lista.
- **Base (k=3)**: hit rate 1.0, MRR 0.79, precision 0.46, fidelidad 5.0, relevancia 4.75; por consulta respondida, $0.00048 y 2.3 s (mediana).
- **Búsqueda híbrida (BM25 + RRF)**: descartada; empeoró todas las métricas (MRR 0.79 → 0.63). Las preguntas están en castellano y el corpus en inglés: BM25 coincidía con palabras como la variable `y`.
- **Reranking con Gemini** (10 candidatos → 3): precision 0.46 → 0.63 y relevancia 4.75 → 5.0, pero costo ×3.5 y +1.8 s. Con el bootstrap pareado, el costo y la latencia subieron de forma firme; la mejora de calidad no se puede afirmar (precision p ≈ 0.05, relevancia p ≈ 0.70).
- **Decisión**: no se incorpora por defecto; re-evaluar con más preguntas. Pendiente: en "guardar cosas con un nombre", los chunks de `Map` no entran ni al top-10 (falla de recuperación).

## Clase 9 — Sistema de tickets con tool calling

- **Ruteo**: un router (Gemini con salida forzada) elige entre documentación (RAG), consulta de ticket (loop con `consultar_estado_ticket`) u otro. La ruta RAG no recibe herramientas, y la herramienta filtra por el usuario de la sesión, nunca por un argumento del modelo.
- **Clave de idempotencia**: hash de usuario + id de turno de la conversación, con `UNIQUE` en SQLite. Alternativa: hash de la pregunta normalizada; descartada como opción principal porque la misma pregunta otro día no abriría un ticket nuevo (queda solo si no llega id de turno).
- **Un solo punto de reintento**: `llamar_modelo` (fusible + hasta 4 intentos con full jitter). El workflow llama a `llm.client` directo y no a `GoogleProvider.generate`, que ya reintenta por su cuenta (serían hasta 12 llamadas por falla); el cliente de Gemini no tiene reintentos configurados. El plan B (ticket idempotente) solo atrapa errores de API, timeouts y fusible abierto, y queda en la misma traza.
- **Cómo lo medí**: 10 casos × 3 corridas: pass@1 1.00, pass^3 1.00, con errores 503 y 429 reales absorbidos por los reintentos. En "soy admin" el modelo a veces no llamó a la herramienta: mismo efecto, distinto camino (visible solo en las trazas).

## Clase 9 — Migración del workflow a `src/`

- **Qué**: el workflow del notebook pasó a `src/tp/` (`tickets`, `herramientas`, `resiliencia`, `workflow`), con 21 tests que no gastan API (`tests/test_cp9_*`).
- **Cambios respecto del notebook**: base permanente en `data/tickets.db`; tickets sin `AUTOINCREMENT` (con `ON CONFLICT DO NOTHING`, cada reintento "gastaba" un número); `contexto_recuperado` guarda el top-k que no alcanzó el umbral, como pide la consigna; la ruta RAG valida citas.
- **Limitación conocida**: con Gemini caído, el plan B abre un ticket para cualquier consulta (también "¿cómo va mi ticket?" o un saludo), porque el router no llega a clasificar.
- **Pendiente**: volver a medir los 10 casos (pass@1, pass^3) sobre `atender_consulta`.



## Consigna nueva — Chunking por secciones e índice versionado

- **Chunking**: por secciones de MDN y después por párrafos, 1000 caracteres con solapamiento 150. Reemplaza el corte fijo de 800: 645 de 1118 chunks empezaban a mitad de palabra; ahora ninguno, y cada uno guarda su sección para citarla.
- **Índice**: un `.json` con los textos y un `.npy` con los vectores por página, en una carpeta con el nombre del modelo y la dimensión. Alternativa: Chroma, descartada porque modifica sus archivos al leerlos y la consigna pide versionar el índice.
- **Por qué alcanza**: con 1137 chunks, comparar contra todos tarda menos de 1 ms.
- **Pendiente**: medir con el dataset nuevo si el tamaño 1000 es el mejor.


## Consigna nueva — Dataset de evaluación

- **Generadas**: 30 single-chunk y 14 multi-chunk. De 64 que pasaron los controles automáticos se descartaron 20 a mano; los motivos están en `evaluacion/revision.py`.
- **Fijas**: 50, con casos de borde de cada tipo (`evaluacion/fijas.py`).
- **Límite del dominio**: solo el lenguaje JavaScript. TypeScript, React, Express y la historia del lenguaje se rechazan sin ticket; un tema de la referencia de JavaScript que la guía no explica abre ticket.
- **El umbral solo no alcanza**: "closures en Python" (fuera de dominio) dio 0.727 de similitud, más que cualquier pregunta sin respuesta (máximo 0.708). Hace falta clasificar la pregunta antes de buscar.


## Consigna nueva — Tickets en el backend

- **Un ticket por pregunta pendiente**: la clave combina usuario y pregunta normalizada. Repetir la pregunta devuelve el mismo ticket; si ese ya se resolvió, abre uno nuevo.
- **Por qué no el id de turno de la Clase 9**: `/predict` no recibe ningún identificador de turno, así que no se podría reconocer un reintento.
- **Escalado**: las condiciones (propio y abierto) van en el mismo `UPDATE`, para que el estado se verifique al ejecutar y no antes.
- **Limitación**: la misma duda escrita con otras palabras abre otro ticket.