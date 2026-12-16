"""El índice: qué dice cada chunk y cuál es su vector. Lo escribe ingest.py y se versiona en el repositorio.

    data/chunks/closures.json                              los textos, con su id, documento y sección
    data/vectorstore/gemini-embedding-001-768/closures.npy  sus vectores, en el mismo orden

La carpeta de los vectores lleva el nombre del modelo y la dimensión: si se cambia de modelo, no se
mezclan vectores distintos, hay que re-ingestar. No se usa Chroma porque modifica sus archivos al leerlos.
"""
import json
from pathlib import Path

import numpy as np

from . import Chunk, IndiceIncompatible


def carpeta_vectores(cfg) -> Path:
    modelo = cfg.modelo_embeddings.replace(":", "-").replace("/", "-")
    return Path(cfg.ruta_vectorstore) / f"{modelo}-{cfg.dimension_embeddings}"


def guardar(chunks: list[Chunk], vectores: list[list[float]], cfg) -> None:
    """Guarda UN documento. Si ya estaba, lo reemplaza entero: ingestar dos veces no duplica nada."""
    documento = chunks[0].documento
    datos = [{"chunk_id": c.chunk_id, "documento": c.documento, "seccion": c.seccion, "texto": c.texto} for c in chunks]

    archivo_textos = Path(cfg.ruta_chunks) / f"{documento}.json"
    archivo_textos.parent.mkdir(parents=True, exist_ok=True)
    archivo_textos.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    carpeta_vectores(cfg).mkdir(parents=True, exist_ok=True)
    np.save(carpeta_vectores(cfg) / f"{documento}.npy", np.array(vectores, dtype="float32"))


def cargar(cfg) -> tuple[list[Chunk], np.ndarray]:
    """Lee el índice completo: la lista de chunks y una tabla con un vector por fila, en el mismo orden."""
    chunks, tablas = [], []
    for archivo_textos in sorted(Path(cfg.ruta_chunks).glob("*.json")):
        archivo_vectores = carpeta_vectores(cfg) / f"{archivo_textos.stem}.npy"
        if not archivo_vectores.exists():
            raise IndiceIncompatible(f"Falta {archivo_vectores}. Corré: python ingest.py data/raw")
        textos = json.loads(archivo_textos.read_text(encoding="utf-8"))
        tabla = np.load(archivo_vectores)
        if tabla.shape != (len(textos), cfg.dimension_embeddings):
            raise IndiceIncompatible(f"{archivo_vectores} no coincide con sus textos. Hay que re-ingestar.")
        chunks += [Chunk(**t) for t in textos]
        tablas.append(tabla)
    if not chunks:
        raise IndiceIncompatible("El índice está vacío. Corré: python ingest.py data/raw")
    return chunks, np.vstack(tablas)




def ya_guardado(chunks: list[Chunk], cfg) -> bool:
    """¿Este documento ya está en el índice, con los mismos textos? Entonces no hace falta volver a pagarlo."""
    archivo_textos = Path(cfg.ruta_chunks) / f"{chunks[0].documento}.json"
    archivo_vectores = carpeta_vectores(cfg) / f"{chunks[0].documento}.npy"
    if not archivo_textos.exists() or not archivo_vectores.exists():
        return False
    guardados = json.loads(archivo_textos.read_text(encoding="utf-8"))
    return [g["texto"] for g in guardados] == [c.texto for c in chunks]