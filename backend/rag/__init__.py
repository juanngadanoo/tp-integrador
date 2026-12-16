"""Módulo RAG: una CAJA NEGRA que recibe una query y devuelve chunks.

    recuperar(query) -> list[Chunk]

Para el resto del sistema (el grafo y evaluar.py) solo existe esta interfaz. Cada Chunk devuelto es uno
de los generados por ingest.py (mismo chunk_id).

Versión base: búsqueda densa. Se compara el vector de la pregunta con el de todos los chunks, quedan los
TOP_K más parecidos y se descartan los que no llegan a UMBRAL_EVIDENCIA.
"""
from functools import lru_cache

from pydantic import BaseModel

from ..observabilidad import span


class Chunk(BaseModel):
    chunk_id: str          # el id determinístico que generó ingest.py
    texto: str
    documento: str         # para citar
    seccion: str = ""      # para citar
    puntaje: float = 0.0


class IndiceIncompatible(Exception):
    """El índice versionado no corresponde al modelo de embeddings configurado: hay que re-ingestar."""


def verificar_indice(cfg) -> None:
    """Se llama al arrancar el backend. Si el índice falta o es de otro modelo o dimensión, lanza
    IndiceIncompatible y la API no se declara lista (/ready = 503)."""
    from . import indice
    indice.cargar(cfg)


@lru_cache
def _preparar():
    """Carga la configuración, el proveedor y el índice una sola vez; después se reutilizan."""
    from ..config import configuracion
    from ..llm.provider import crear_proveedor
    from . import indice
    cfg = configuracion()
    chunks, tabla = indice.cargar(cfg)
    return cfg, crear_proveedor(cfg), chunks, tabla


def buscar_candidatos(query: str) -> list[Chunk]:
    """Los TOP_K chunks más parecidos, del más al menos parecido, SIN aplicar el umbral."""
    cfg, proveedor, chunks, tabla = _preparar()
    vector = proveedor.embeber([query], "consulta")[0]
    puntajes = tabla @ vector                                 # un parecido (coseno) por cada chunk
    mejores = puntajes.argsort()[::-1][:cfg.top_k]            # posiciones de los más altos
    return [chunks[i].model_copy(update={"puntaje": round(float(puntajes[i]), 3)}) for i in mejores]


def recuperar(query: str) -> list[Chunk]:
    """Los chunks relevantes para la query, del más al menos relevante. Lista vacía si no hay evidencia."""
    cfg = _preparar()[0]
    with span("recuperar", k=cfg.top_k, umbral=cfg.umbral_evidencia) as s:
        candidatos = buscar_candidatos(query)
        relevantes = [c for c in candidatos if c.puntaje >= cfg.umbral_evidencia]
        s["candidatos"] = [(c.chunk_id, c.puntaje) for c in candidatos]      # también los que no alcanzaron
        s["relevantes"] = len(relevantes)
        return relevantes