"""Ingesta de datos.   python ingest.py <ruta>      (un documento, o una carpeta: procesa cada documento)

Por cada documento:
  1. lo limpia y lo separa en chunks con id determinístico        -> backend/rag/chunking.py
  2. calcula los embeddings (en lotes) y los guarda en el índice   -> backend/rag/indice.py
  3. genera preguntas single-chunk y multi-chunk con un LLM        -> backend/rag/preguntas.py
  4. guarda las preguntas en evaluacion/dataset.json, reemplazando solo las de ESE documento

Todo lo que genera (chunks, índice, dataset) se versiona en el repositorio.
Al terminar imprime un resumen: documentos, chunks, dimensión, llamadas de embeddings y preguntas por tipo.
"""
import argparse
import json
import sys
import time
from pathlib import Path

from backend.config import configuracion
from backend.llm.provider import crear_proveedor
from backend.rag import indice
from backend.rag.chunking import chunkear, limpiar
from backend.rag.preguntas import generar_multi_chunk, generar_single_chunk


def documentos_en(ruta: Path) -> list[Path]:
    if ruta.is_file():
        return [ruta]
    return sorted(p for p in ruta.rglob("*.md") if p.is_file())


def actualizar_dataset(ruta_dataset: str, documento: str, nuevas: list[dict]) -> None:
    """Reemplaza las preguntas generadas de `documento` y conserva todas las demás (incluidas las fijas)."""
    ruta = Path(ruta_dataset)
    actuales = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else []
    conservadas = [p for p in actuales if p.get("documento") != documento]
    ruta.write_text(json.dumps(conservadas + [{**p, "documento": documento} for p in nuevas],
                               ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


LOTE = 50      # textos por llamada de embeddings


def embeber_de_a_poco(proveedor, textos: list[str]) -> list[list[float]]:
    """Embebe de a 50 textos. Si Google avisa que pasamos el límite por minuto (429), espera y sigue."""
    vectores = []
    for i in range(0, len(textos), LOTE):
        for intento in range(5):
            try:
                vectores += proveedor.embeber(textos[i:i + LOTE], "documento")
                break
            except Exception as err:
                limite_por_minuto = getattr(err, "code", None) == 429 and "PerDay" not in str(err)
                if not limite_por_minuto or intento == 4:
                    raise
                print("  Límite por minuto de Google: espero 60 segundos y sigo...")
                time.sleep(60)
    return vectores


LOTE = 50      # textos por llamada de embeddings


def embeber_de_a_poco(proveedor, textos: list[str]) -> list[list[float]]:
    """Embebe de a 50 textos. Si Google avisa que pasamos el límite por minuto (429), espera y sigue."""
    vectores = []
    for i in range(0, len(textos), LOTE):
        for intento in range(5):
            try:
                vectores += proveedor.embeber(textos[i:i + LOTE], "documento")
                break
            except Exception as err:
                limite_por_minuto = getattr(err, "code", None) == 429 and "PerDay" not in str(err)
                if not limite_por_minuto or intento == 4:
                    raise
                print("  Límite por minuto de Google: espero 60 segundos y sigo...")
                time.sleep(60)
    return vectores


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingesta: chunks, embeddings, índice y preguntas generadas")
    parser.add_argument("ruta", type=Path, help="documento o carpeta con documentos")
    parser.add_argument("--sin-preguntas", action="store_true", help="solo chunks e índice, sin generar preguntas")
    args = parser.parse_args()

    cfg = configuracion()
    proveedor = crear_proveedor(cfg)
    resumen = {"documentos": 0, "chunks": 0, "dimension": cfg.dimension_embeddings,
               "llamadas_embeddings": 0, "single_chunk": 0, "multi_chunk": 0}

    docs = documentos_en(args.ruta)
    if not docs:
        print(f"No hay documentos en {args.ruta}")
        return 1
    try:
        for doc in docs:
            nombre = doc.parent.name if doc.name == "index.md" else doc.stem     # los de MDN se llaman todos index.md
            chunks = chunkear(nombre, limpiar(doc.read_text(encoding="utf-8")), cfg.chunk_tamano, cfg.chunk_solapamiento)
            if indice.ya_guardado(chunks, cfg):
                print(f"  {nombre}: sin cambios, uso los vectores guardados")
            else:
                vectores = embeber_de_a_poco(proveedor, [c.texto for c in chunks])
                resumen["llamadas_embeddings"] += -(-len(chunks) // LOTE)        # redondeado para arriba
                indice.guardar(chunks, vectores, cfg)

            single, multi = [], []
            if not args.sin_preguntas:
                single = generar_single_chunk(chunks, proveedor, cfg)
                multi = generar_multi_chunk(chunks, proveedor, cfg)
                actualizar_dataset(cfg.ruta_dataset, nombre, single + multi)

            resumen["documentos"] += 1
            resumen["chunks"] += len(chunks)
            resumen["single_chunk"] += len(single)
            resumen["multi_chunk"] += len(multi)
            print(f"  {nombre}: {len(chunks)} chunks, {len(single)} single, {len(multi)} multi")
    except NotImplementedError as err:
        print(f"Falta implementar: {err}", file=sys.stderr)
        return 1
    except Exception as err:
        print(f"\nSe cortó en {nombre}: {str(err)[:300]}", file=sys.stderr)
        print("Lo anterior quedó guardado. Volvé a correr el mismo comando y sigue desde ahí.", file=sys.stderr)
        return 1

    print("\nResumen:", json.dumps(resumen, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
