"""Comparación pareada entre dos corridas de evaluar.py, sobre las mismas preguntas.

    python evaluacion/comparar.py evaluacion/resultados/ANTES.json evaluacion/resultados/DESPUES.json

Para cada métrica de la partición "prueba": el valor antes y después, la diferencia media (después - antes)
con su intervalo bootstrap pareado al 95%, un p-valor aproximado y cuántas preguntas cambiaron.
Pareado: se remuestrean PREGUNTAS, y cada una aporta su diferencia entre las dos corridas (como en la clase 8).
Si el intervalo contiene el 0, no se puede afirmar que la métrica cambió: puede ser azar.
"""
import argparse
import json
import random
from pathlib import Path


def bootstrap_diferencia_pareada(antes, despues, n_iteraciones=10_000, confianza=0.95, semilla=0):
    """Bootstrap pareado: remuestrea PREGUNTAS y recalcula la diferencia media en cada remuestreo."""
    assert len(antes) == len(despues), "las dos versiones tienen que evaluarse sobre las mismas preguntas"
    rng = random.Random(semilla)
    d = [b - a for a, b in zip(antes, despues)]
    n = len(d)
    medias = sorted(sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_iteraciones))
    cola = (1 - confianza) / 2
    lo, hi = medias[int(cola * n_iteraciones)], medias[int((1 - cola) * n_iteraciones) - 1]
    p = min(1.0, 2 * min(sum(m <= 0 for m in medias), sum(m >= 0 for m in medias)) / n_iteraciones)
    return sum(d) / n, (lo, hi), p


def valores_por_pregunta(metrica: dict) -> dict:
    """De una métrica guardada por evaluar.py, el valor de cada pregunta: {id: valor}."""
    if "por_caso" in metrica:
        return metrica["por_caso"]
    return {**{i: 1.0 for i in metrica["si"]}, **{i: 0.0 for i in metrica["no"]}}


def hojas(metricas: dict, nombre: str = "") -> list[tuple[str, dict]]:
    """Recorre el diccionario de métricas y junta cada métrica final con su nombre completo,
    por ejemplo ("recuperacion.single_chunk.hit_rate", {...})."""
    encontradas = []
    for clave, valor in metricas.items():
        if not isinstance(valor, dict):
            continue                                    # por ejemplo, la "k" de herramientas
        nombre_completo = f"{nombre}.{clave}" if nombre else clave
        if "casos" in valor:
            encontradas.append((nombre_completo, valor))
        else:
            encontradas += hojas(valor, nombre_completo)
    return encontradas


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("antes")
    parser.add_argument("despues")
    parser.add_argument("--particion", default="prueba", help="prueba (lo que se reporta) o calibracion")
    args = parser.parse_args()

    corridas = [json.loads(Path(a).read_text(encoding="utf-8")) for a in (args.antes, args.despues)]
    antes, despues = (c["metricas"][args.particion] for c in corridas)
    print(f"Antes:   {corridas[0]['etiqueta']} ({corridas[0]['fecha'][:16]}, versión {corridas[0]['version']})")
    print(f"Después: {corridas[1]['etiqueta']} ({corridas[1]['fecha'][:16]}, versión {corridas[1]['version']})")
    print(f"Partición: {args.particion}\n")

    print(f"{'métrica':45} {'antes':>6} {'después':>8} {'dif.':>7} {'IC 95% de la dif.':>18} {'p':>6} {'cambian':>9}  conclusión")
    despues_por_nombre = dict(hojas(despues))
    for nombre, metrica in hojas(antes):
        if nombre not in despues_por_nombre:
            continue
        a, b = valores_por_pregunta(metrica), valores_por_pregunta(despues_por_nombre[nombre])
        ids = sorted(set(a) & set(b))              # solo las preguntas que están en las dos corridas
        if not ids:
            continue
        va, vb = [a[i] for i in ids], [b[i] for i in ids]
        dif, (lo, hi), p = bootstrap_diferencia_pareada(va, vb)
        cambian = sum(x != y for x, y in zip(va, vb))
        if cambian == 0:
            conclusion = "sin cambios"
        elif lo <= 0 <= hi:
            conclusion = "puede ser azar"
        else:
            conclusion = "cambio firme"
        intervalo = f"[{lo:+.3f}, {hi:+.3f}]"
        print(f"{nombre:45} {sum(va) / len(va):>6.3f} {sum(vb) / len(vb):>8.3f} {dif:>+7.3f} "
              f"{intervalo:>18} {p:>6.3f} {cambian:>5}/{len(ids):<3}  {conclusion}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())