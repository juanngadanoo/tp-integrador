# TP Final Integrador — Desarrollador de Agentes de IA (ITBA 2026)

Sistema RAG + agente con herramientas, expuesto vía FastAPI, sobre el corpus de documentación técnica de la cátedra.
Proveedor: **Google Gemini** (generación + embeddings).

## Instalación

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows 
pip install -r requirements.txt
pip install -e .                # registra el paquete `tp` para poder importarlo desde scripts y notebooks
copy .env.example .env          # y completá GOOGLE_API_KEY
```

## Uso

```bash
python scripts/descargar_corpus.py          # baja el corpus de MDN (una sola vez)
pytest -v                                   # tests de todos los checkpoints
python scripts/ingestar.py                  # corpus -> índice vectorial
python scripts/buscar.py "tu pregunta"      # prueba manual del buscador
python -c "from tp.rag import rag; print(rag('¿Qué es un closure?')['respuesta'])"   # prueba del RAG
python -c "from tp.workflow import atender_consulta; print(atender_consulta('¿Qué es un closure?', 'ana', 'turno-1')['resultado'])"   # prueba del sistema completo (CP9)
```

## Estructura

```
src/tp/
  config.py                 configuración central (lee el .env)
  llm/base.py               LLMProvider + reintento estructurado
  llm/google.py             GoogleProvider                         [CP3 ✅]
  llm/factory.py            get_provider()
  clasificador.py           IntencionConsulta + clasificar()       [CP3 ✅]
  ingesta/limpieza.py       limpiar_texto                          [CP4 ✅]
  ingesta/chunking.py       chunking + dataclass Chunk             [CP4 ✅]
  ingesta/embeddings.py     embeddings Gemini (documento/consulta)
  ingesta/pipeline.py       cargar_corpus + pipeline_ingesta       [CP4 ✅]
  recuperacion/buscador.py  Chroma: indexar + buscar               [CP5 ✅]
  rag.py                    pipeline RAG: umbral, presupuesto, citas  [CP6 ✅]
  tickets.py                SQLite: tickets idempotentes, consulta con autorización, trazas  [CP9 ✅]
  herramientas.py           contrato Pydantic + fichas de herramientas para el modelo        [CP9 ✅]
  resiliencia.py            reintentos con full jitter + fusible + llamar_modelo            [CP9 ✅]
  workflow.py               router + loop de herramientas + RAG + plan B (atender_consulta)  [CP9 ✅]
scripts/                    descargar_corpus.py, ingestar.py, buscar.py
tests/                      un archivo por checkpoint
data/corpus/                corpus: JavaScript Guide de MDN (34 páginas)
data/tickets.db             base de tickets (se crea sola; no se sube a git)
docs/decisiones.md          registro de decisiones técnicas -> base del informe final
```

## Clave de idempotencia de los tickets

`crear_ticket` usa un hash de **usuario + id de turno de la conversación**, con `UNIQUE` en SQLite: si el mismo mensaje llega dos veces (reintento, doble clic) se crea un solo ticket, y la misma pregunta en otro turno abre uno nuevo. Si no llega id de turno, se usa la pregunta normalizada. Alternativas y motivos en `docs/decisiones.md`.

## Estado de checkpoints

| Clase | Checkpoint | Estado |
|---|---|---|
| 1 | Matriz de selección de modelos | ✅ `notebooks_clases/actividad.md` + resumen en `docs/decisiones.md` |
| 2 | `LLMClient` con reintentos | ✅ hecho en notebook |
| 3 | `LLMProvider` + salida estructurada | ✅ `pytest tests/test_cp3_*` |
| 4 | Ingesta: limpieza, chunking, metadata | ✅ `pytest tests/test_cp4_ingesta.py` |
| 5 | Índice vectorial + buscador | ✅ `pytest tests/test_cp5_buscador.py` + índice real (1118 chunks, umbral 0.6) |
| 6 | RAG end-to-end con citas | ✅ `src/tp/rag.py` + `notebooks_clases/clase-06.ipynb` (k=3, umbral 0.6, presupuesto 2600) |
| 7 | Casos fallidos diagnosticados | ✅ `notebooks_clases/clase-07.ipynb` (diagnóstico por etapa; query rewriting y multi-query solo cuando hace falta) |
| 8 | Dataset de evaluación + métricas | ✅ `notebooks_clases/clase-08.ipynb` (10 preguntas; base y reranking medidos, con bootstrap pareado) |
| 9 | Herramienta externa con tool calling | ✅ `src/tp/workflow.py` + `pytest tests/test_cp9_*` (router + tickets en SQLite; pass^3 = 1.00 en 10 casos medido en `notebooks_clases/clase-09.ipynb`) |
| 10 | Workflow con estado + aprobación humana | — |
| 11 | FastAPI + logging + seguridad | — |
| 12 | Integración, docs, diagrama, entrega | — |
