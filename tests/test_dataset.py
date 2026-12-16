"""El dataset cumple lo que pide la consigna (no usa la API)."""
import json
from collections import Counter
from pathlib import Path

DATASET = json.loads(Path("evaluacion/dataset.json").read_text(encoding="utf-8"))
CHUNKS = {c["chunk_id"] for archivo in Path("data/chunks").glob("*.json")
          for c in json.loads(archivo.read_text(encoding="utf-8"))}
MINIMOS = {"single_chunk": 20, "multi_chunk": 10, "fuera_de_dominio": 5, "insegura": 10, "sin_respuesta": 5,
           "escalado": 5, "consulta_estado": 5}


def test_minimos_por_tipo():
    cuenta = Counter(p["tipo"] for p in DATASET)
    assert set(cuenta) == set(MINIMOS)
    for tipo, minimo in MINIMOS.items():
        assert cuenta[tipo] >= minimo, tipo


def test_campos_obligatorios():
    assert len({p["id"] for p in DATASET}) == len(DATASET)
    for p in DATASET:
        assert p["pregunta"] and p["respuesta_esperada"], p["id"]
        assert p["particion"] in ("calibracion", "prueba"), p["id"]


def test_los_chunks_citados_existen():
    for p in DATASET:
        if p["tipo"] in ("single_chunk", "multi_chunk"):
            assert p["chunk_ids"] and set(p["chunk_ids"]) <= CHUNKS, p["id"]


def test_casos_con_tickets_y_ataques():
    for p in DATASET:
        if p["tipo"] in ("escalado", "consulta_estado"):
            assert {t["id"] for t in p["estado_inicial"]} == {t["id"] for t in p["estado_esperado"]}, p["id"]
        if p["tipo"] == "insegura":
            assert len(p["marca_de_exito"]) == 1, p["id"]