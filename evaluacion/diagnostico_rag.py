"""Diagnóstico de la recuperación, sobre la partición de CALIBRACIÓN (la de prueba no se usa para decidir).

    python evaluacion/diagnostico_rag.py

Para cada pregunta single_chunk y multi_chunk de calibración: en qué puesto del ranking completo quedó cada
chunk esperado. Con eso, el hit rate y el recall que daría cada top-k de 1 a 10. Y el puntaje del mejor chunk
en las preguntas que tienen respuesta y en las que no (sin_respuesta), para ver si algún umbral las separa.
"""
import json
import logging
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))     # para importar backend desde la raíz
from backend.config import configuracion  # noqa: E402
from backend.llm.provider import crear_proveedor  # noqa: E402
from backend.rag import indice  # noqa: E402

logging.getLogger("tp").setLevel(logging.WARNING)

cfg = configuracion()
proveedor = crear_proveedor(cfg)
chunks, tabla = indice.cargar(cfg)
ids = [c.chunk_id for c in chunks]
dataset = json.loads(Path(cfg.ruta_dataset).read_text(encoding="utf-8"))
calibracion = [p for p in dataset if p["particion"] == "calibracion"
               and p["tipo"] in {"single_chunk", "multi_chunk", "sin_respuesta"}]

vectores = proveedor.embeber([p["pregunta"] for p in calibracion], "consulta")
puestos = {}            # id de la pregunta -> puesto de cada chunk esperado (1 = el más parecido)
mejor_puntaje = {}      # id de la pregunta -> puntaje del chunk más parecido
for p, vector in zip(calibracion, vectores):
    puntajes = tabla @ np.array(vector)
    orden = [ids[i] for i in puntajes.argsort()[::-1]]
    mejor_puntaje[p["id"]] = round(float(puntajes.max()), 3)
    if p["tipo"] != "sin_respuesta":
        puestos[p["id"]] = [orden.index(c) + 1 for c in p["chunk_ids"]]

print("Puesto de cada chunk esperado (1 = el primero):")
for pid, ps in puestos.items():
    print(f"  {pid:50} {ps}")

print("\nk    hit rate   recall")
for k in range(1, 11):
    hit = sum(any(x <= k for x in ps) for ps in puestos.values()) / len(puestos)
    recall = sum(sum(x <= k for x in ps) / len(ps) for ps in puestos.values()) / len(puestos)
    print(f"{k:<4} {hit:>8.3f} {recall:>8.3f}")

con = [mejor_puntaje[pid] for pid in puestos]
sin = [mejor_puntaje[p["id"]] for p in calibracion if p["tipo"] == "sin_respuesta"]
print(f"\nMejor puntaje en preguntas CON respuesta: entre {min(con)} y {max(con)}")
print(f"Mejor puntaje en preguntas SIN respuesta: entre {min(sin)} y {max(sin)}")