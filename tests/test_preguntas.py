"""Generación de preguntas, con un modelo falso (no usa la API)."""
import json
from types import SimpleNamespace

from backend.rag import Chunk
from backend.rag.preguntas import copia, generar_multi_chunk, generar_single_chunk
from ingest import actualizar_dataset

CFG = SimpleNamespace(semilla=42, modelo_preguntas="falso")
CHUNKS = [Chunk(chunk_id=f"doc-{i:03d}", texto=f"Contenido número {i}. " * 30, documento="doc", seccion="Tema")
          for i in range(4)]


class ModeloFalso:
    """Responde en orden: primero la pregunta redactada, después la revisión."""

    def __init__(self, ids_propuestos, ids_revisados):
        pregunta = {"pregunta": "¿Cómo funciona?", "respuesta_esperada": "Así.", "chunk_ids": ids_propuestos}
        revision = {"sostenida": True, "se_entiende_sola": True, "chunk_ids": ids_revisados}
        self.respuestas = [json.dumps(pregunta), json.dumps(revision)]
        self.llamadas = 0

    def chat(self, system, mensajes, modelo=None):
        texto = self.respuestas[self.llamadas % 2]
        self.llamadas += 1
        return SimpleNamespace(texto=texto)


def test_acepta_una_pregunta_correcta():
    [p] = generar_single_chunk(CHUNKS, ModeloFalso(["doc-001"], ["doc-001"]), CFG)
    assert p["id"] == "sc-doc" and p["chunk_ids"] == ["doc-001"] and p["respuesta_esperada"]


def test_descarta_una_multi_que_se_responde_con_un_solo_chunk():
    assert generar_multi_chunk(CHUNKS, ModeloFalso(["doc-001", "doc-002"], ["doc-001"]), CFG) == []


def test_descarta_ids_inventados():
    assert generar_single_chunk(CHUNKS, ModeloFalso(["doc-999"], ["doc-999"]), CFG) == []


def test_detecta_preguntas_copiadas():
    texto = "A closure gives a function access to its outer scope."
    assert copia("Is it true that a closure gives a function access to variables?", texto)
    assert not copia("What can an inner function read?", texto)


def test_reingestar_reemplaza_solo_las_preguntas_de_ese_documento(tmp_path):
    ruta = tmp_path / "dataset.json"
    ruta.write_text(json.dumps([{"id": "fija"}, {"id": "sc-otro", "documento": "otro"}]), encoding="utf-8")
    for _ in range(2):
        actualizar_dataset(str(ruta), "doc", [{"id": "sc-doc"}])
    assert [p["id"] for p in json.loads(ruta.read_text(encoding="utf-8"))] == ["fija", "sc-otro", "sc-doc"]