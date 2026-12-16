"""Chunking del backend, probado sobre el corpus real (no usa la API)."""
import re
from pathlib import Path

from backend.rag.chunking import chunkear, limpiar

TAMANO, SOLAPAMIENTO = 1000, 150
DOCUMENTOS = {p.parent.name: limpiar(p.read_text(encoding="utf-8")) for p in Path("data/raw").rglob("index.md")}
CHUNKS = {nombre: chunkear(nombre, texto, TAMANO, SOLAPAMIENTO) for nombre, texto in DOCUMENTOS.items()}


def palabras(texto: str) -> set[str]:
    sin_etiquetas = re.sub(r"<[^>]*>", " ", texto)
    sin_titulos = re.sub(r"^#{1,6} .*$", "", sin_etiquetas, flags=re.MULTILINE)
    return set(re.findall(r"\w+", sin_titulos))


def test_no_se_pierde_contenido():
    for nombre, texto in DOCUMENTOS.items():
        en_chunks = palabras("\n".join(c.texto for c in CHUNKS[nombre]))
        assert palabras(texto) <= en_chunks, f"Se perdió contenido de {nombre}"


def test_ids_unicos_y_siempre_iguales():
    ids = [c.chunk_id for chunks in CHUNKS.values() for c in chunks]
    assert len(ids) == len(set(ids))
    assert chunkear("closures", DOCUMENTOS["closures"], TAMANO, SOLAPAMIENTO) == CHUNKS["closures"]


def test_tamano_y_seccion():
    for chunks in CHUNKS.values():
        for c in chunks:
            assert len(c.texto) <= TAMANO
            assert c.seccion