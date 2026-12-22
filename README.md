# Asistente de JavaScript con RAG y tickets

TP integrador de la certificación Desarrollador de Agentes de IA (ITBA).

Un agente responde preguntas sobre la JavaScript Guide de MDN y cita las fuentes. Si la guía no tiene la respuesta, abre un ticket de soporte. También deja consultar y escalar los tickets propios. El backend es FastAPI + LangGraph, el frontend es Streamlit y el proveedor es Google Gemini. La arquitectura, las métricas y las decisiones están en [informe.md](informe.md).

## Requisitos

- Python 3.11 o más nuevo (probado con 3.12).
- Una API key de Google AI Studio (Gemini).
- Bash y `curl` para `start.sh`. En Linux y macOS vienen instalados; en Windows, usar Git Bash.

## Instalación

```bash
git clone <url-del-repositorio> tp-integrador
cd tp-integrador
python -m venv .venv
source .venv/bin/activate        # en Windows (Git Bash): source .venv/Scripts/activate
pip install -r requirements.txt
cp .env.example .env
```

Después, en `.env` se completan solo las tres claves que quedaron vacías:

| Variable | Qué va |
|---|---|
| `GOOGLE_API_KEY` | API key de Google AI Studio |
| `API_KEYS` | Claves de las aplicaciones que llaman a la API, con el formato `clave1:nombre1,clave2:nombre2`. Por ejemplo, `clave-frontend:frontend,clave-evaluar:evaluar`. `evaluar.py` usa la clave que se llama `evaluar` y, si no hay ninguna con ese nombre, la primera |
| `FRONTEND_API_KEY` | Una de las claves de `API_KEYS`: la que usa el frontend |

La API key identifica a la aplicación cliente, no a la persona. El usuario va en el campo `user` de cada pedido.

El resto de `.env.example` ya trae los valores con los que se generaron el índice, el dataset y los resultados del informe:

| Grupo | Variables | Valores |
|---|---|---|
| Proveedor y modelos | `PROVEEDOR`, `MODELO_GENERACION`, `MODELO_PREGUNTAS`, `MODELO_JUEZ`, `MODELO_EMBEDDINGS`, `DIMENSION_EMBEDDINGS` | `gemini`; `gemini-3.5-flash-lite` para generar, para las preguntas de la ingesta y para el juez; `gemini-embedding-001` con dimensión 768 |
| Generación | `TEMPERATURA`, `MAX_TOKENS_SALIDA` | 0 y 800 |
| RAG | `CHUNK_TAMANO`, `CHUNK_SOLAPAMIENTO`, `TOP_K`, `UMBRAL_EVIDENCIA` | 1000, 150, 7 y 0.6 |
| Agente | `MAX_PASOS_HERRAMIENTAS` | 4 |
| Evaluación | `SEMILLA` | 42 |
| Seguridad | `DEFENSAS_ACTIVAS`, `DOMINIOS_PERMITIDOS` | `true` y `developer.mozilla.org` |
| Costos | `PRECIO_ENTRADA_USD_MILLON`, `PRECIO_SALIDA_USD_MILLON` | 0.30 y 2.50 |
| Rutas | `RUTA_CORPUS`, `RUTA_CHUNKS`, `RUTA_VECTORSTORE`, `RUTA_TICKETS`, `RUTA_PEDIDOS`, `RUTA_DATASET`, `RUTA_RESULTADOS` | carpetas de `data/` y `evaluacion/` |
| Puertos | `PUERTO_API`, `PUERTO_FRONTEND`, `API_URL` | 8000, 8501 y `http://localhost:8000` |

La configuración se valida al arrancar. Si `API_KEYS` está vacía o mal formada, o si un valor está fuera de rango, el backend no levanta y dice qué está mal.

## Ejecución

```bash
./start.sh
```

Levanta la API en `http://localhost:8000` y el frontend en `http://localhost:8501`. Con Ctrl+C se apagan los dos. No hace falta ingestar antes, porque el índice ya está versionado en el repositorio.

- `GET /health` responde si la API está viva.
- `GET /ready` responde 200 si el índice corresponde al modelo de embeddings configurado. Si no corresponde, responde 503.
- En el frontend, el usuario se escribe en la barra lateral. Con ese usuario se crean, consultan y escalan los tickets.
- Los tickets (`tickets.db`) y el registro de pedidos (`pedidos.db`) se guardan en `data/estado/`. La carpeta se crea sola y no se versiona.

La API también se puede probar sin el frontend:

```bash
curl -X POST http://localhost:8000/predict \
  -H "X-API-Key: clave-frontend" -H "Content-Type: application/json" \
  -d '{"user": "ana", "prompt": "¿Qué es un closure?", "history": []}'
```

## Evaluación

Con la API levantada (`./start.sh` en otra terminal, con el mismo `.env`):

```bash
python evaluacion/evaluar.py --repeticiones 3 --etiqueta mi-corrida
```

Corre todo `evaluacion/dataset.json` contra `POST /predict`, guarda el resultado en `evaluacion/resultados/` e imprime una tabla resumen. Las métricas que se reportan son las de la partición de prueba, cada una con su intervalo de confianza del 95%. Con `--repeticiones 3`, los casos de herramientas se corren tres veces, para calcular pass^3.

**Ojo:** antes de cada caso, `evaluar.py` vacía `tickets.db` y la carga con el estado inicial del caso, así que borra los tickets creados a mano.

Para medir sin defensas, se levanta la API con `DEFENSAS_ACTIVAS=false` y se corre `evaluar.py` con otra etiqueta. Las tres corridas del informe están en `evaluacion/resultados/`: `baseline`, `sin-defensas` y `mejora-topk7`.

Otros scripts de evaluación:

```bash
# comparación pareada entre dos corridas (bootstrap sobre las mismas preguntas)
python evaluacion/comparar.py evaluacion/resultados/20261221-182741-baseline.json evaluacion/resultados/20261222-111404-mejora-topk7.json
# concordancia del juez con las etiquetas hechas a mano (evaluacion/etiquetas_juez.json)
python evaluacion/validar_juez.py comparar
# puesto del chunk esperado en la partición de calibración (con esto se eligió TOP_K)
python evaluacion/diagnostico_rag.py
```

## Ingesta

No hace falta correrla para usar el sistema: los chunks (`data/chunks/`), el índice (`data/vectorstore/`) y el dataset ya están versionados. Solo se vuelve a ingestar si cambia el corpus, el chunking o el modelo de embeddings.

```bash
python ingest.py data/raw                       # toda la carpeta
python ingest.py data/raw/closures/index.md     # un solo documento
python ingest.py data/raw --sin-preguntas       # solo chunks e índice, sin generar preguntas
```

Es idempotente: ingestar dos veces el mismo documento no duplica chunks ni preguntas. El índice se guarda en una carpeta con el nombre del modelo y la dimensión (`gemini-embedding-001-768`). Si se cambia el modelo, `/ready` responde 503 hasta que se vuelva a ingestar.

- `python evaluacion/fijas.py` vuelve a escribir en el dataset las preguntas fijas (fuera de dominio, sin respuesta, herramientas, ataques) y no toca las generadas.
- `python evaluacion/revision.py` aplica la revisión manual de las preguntas generadas. Vale para las que se generaron el 16/12/2026: si se generan de nuevo, hay que revisarlas de nuevo.
- `python scripts/descargar_corpus.py` vuelve a bajar el corpus de MDN. No hace falta, porque el corpus ya está en `data/raw/`.

## Tests

```bash
pip install pytest
python -m pytest -q
```

Prueban el chunking, la generación de preguntas, el dataset y los tickets. No llaman al modelo.

## Docker (opcional, solo el backend)

```bash
docker build -t tp-backend .
docker volume create tp-estado
docker run --rm -p 8000:8000 --env-file .env -v tp-estado:/app/data/estado tp-backend
```

La imagen corre con un usuario sin privilegios, trae el índice adentro y no incluye el `.env`: las claves se pasan al ejecutar. Los tickets quedan en el volumen.

## Estructura

```text
ingest.py, start.sh       ingesta y arranque
backend/                  API (FastAPI), agente (LangGraph), proveedor, RAG, tickets y observabilidad
frontend/app.py           Streamlit: solo habla con la API
evaluacion/               dataset, evaluar.py, scripts de apoyo y resultados de las corridas
data/raw/                 corpus de MDN (34 páginas)
data/chunks/              chunks generados por ingest.py
data/vectorstore/         embeddings persistidos
data/estado/              tickets.db y pedidos.db (se crean solos; no se versionan)
tests/                    tests sin llamadas al modelo
docs/decisiones.md        registro de decisiones técnicas
informe.md                informe de entrega
```

## Corpus y licencia

El corpus es la [JavaScript Guide de MDN Web Docs](https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide), escrita por Mozilla Contributors y publicada con licencia [CC-BY-SA 2.5](https://creativecommons.org/licenses/by-sa/2.5/). Los archivos de `data/raw/` son una copia de los originales (de [github.com/mdn/content](https://github.com/mdn/content/tree/main/files/en-us/web/javascript/guide)). Los de `data/chunks/` y `data/vectorstore/` son derivados de ese corpus y se distribuyen con la misma licencia.