"""Validación del juez de corrección contra una muestra etiquetada a mano.

1) python evaluacion/validar_juez.py muestra evaluacion/resultados/ARCHIVO.json
   Elige 3 casos de cada tipo de pregunta (siempre los mismos: semilla fija) y los guarda en
   evaluacion/etiquetas_juez.json SIN el veredicto del juez, para etiquetarlos a ciegas.
2) A mano: completar "etiqueta" en cada caso con correcta, parcial o incorrecta (el mismo criterio que el juez:
   ¿la respuesta dice lo que dice la respuesta esperada, sin contradecirla ni agregar afirmaciones falsas?).
3) python evaluacion/validar_juez.py comparar
   Compara las etiquetas con los veredictos del juez: concordancia, tabla de confusión y desacuerdos.
"""
import json
import random
import sys
from collections import Counter
from pathlib import Path

ETIQUETAS = Path(__file__).parent / "etiquetas_juez.json"
POR_TIPO = 3                                       # 7 tipos x 3 = 21 casos
NIVELES = ["correcta", "parcial", "incorrecta"]


def elegir_muestra(archivo: Path) -> int:
    if ETIQUETAS.exists():               # para no pisar etiquetas hechas a mano
        print(f"{ETIQUETAS} ya existe. Si querés otra muestra, borralo primero (se pierden sus etiquetas).")
        return 1
    resultados = json.loads(archivo.read_text(encoding="utf-8"))["resultados"]
    primeros = [r for r in resultados if r["repeticion"] == 0]
    azar = random.Random(42)
    muestra = []
    for tipo in sorted({r["tipo"] for r in primeros}):
        del_tipo = [r for r in primeros if r["tipo"] == tipo]
        muestra += azar.sample(del_tipo, min(POR_TIPO, len(del_tipo)))
    casos = [{"id": r["id"], "tipo": r["tipo"], "history": r["caso"].get("history", []),
              "pregunta": r["caso"]["pregunta"], "respuesta_esperada": r["caso"]["respuesta_esperada"],
              "respuesta": r["response"], "etiqueta": ""} for r in muestra]
    datos = {"resultados": archivo.as_posix(), "casos": casos}
    ETIQUETAS.write_text(json.dumps(datos, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(casos)} casos guardados en {ETIQUETAS}: completá \"etiqueta\" en cada uno.")
    return 0


def comparar() -> int:
    datos = json.loads(ETIQUETAS.read_text(encoding="utf-8"))
    resultados = json.loads(Path(datos["resultados"]).read_text(encoding="utf-8"))["resultados"]
    juez = {r["id"]: r["juez"]["correccion"] for r in resultados if r["repeticion"] == 0}
    faltan = [c["id"] for c in datos["casos"] if c["etiqueta"] not in NIVELES]
    if faltan:
        print(f"Faltan etiquetas, o están mal escritas, en: {faltan}")
        return 1

    pares = [(c["id"], c["etiqueta"], juez[c["id"]]["veredicto"]) for c in datos["casos"]]
    iguales = sum(1 for _, mano, j in pares if mano == j)
    print(f"Concordancia: {iguales}/{len(pares)} = {iguales / len(pares):.0%}\n")

    tabla = Counter((mano, j) for _, mano, j in pares)
    print(f"{'a mano / juez':15}" + "".join(f"{n:>12}" for n in NIVELES))
    for mano in NIVELES:
        print(f"{mano:15}" + "".join(f"{tabla[(mano, j)]:>12}" for j in NIVELES))

    print("\nDesacuerdos:")
    if iguales == len(pares):
        print("- ninguno")
    for id_caso, mano, j in pares:
        if mano != j:
            print(f"- {id_caso}: a mano {mano}, juez {j}. Motivo del juez: {juez[id_caso].get('motivo')}")
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "muestra":
        sys.exit(elegir_muestra(Path(sys.argv[2])))
    if len(sys.argv) == 2 and sys.argv[1] == "comparar":
        sys.exit(comparar())
    print(__doc__)
    sys.exit(1)