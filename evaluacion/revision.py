"""Revisión manual de las preguntas que generó ingest.py.   python evaluacion/revision.py

Deja registrado qué se descartó y qué se corrigió, con el motivo, y lo aplica sobre dataset.json.
Vale solo para las preguntas generadas el 16/12/2026: si se generan de nuevo, hay que revisarlas de nuevo.
"""
import json
from collections import Counter
from pathlib import Path

UN_SOLO_CHUNK = "es multi-chunk, pero se responde con uno solo de sus chunks"
DOS_PREGUNTAS = "junta dos temas sin relación: son dos preguntas, no una que combine información"

DESCARTADAS = {
    "mc-closures": UN_SOLO_CHUNK,
    "mc-control_flow_and_error_handling": UN_SOLO_CHUNK,
    "mc-functions": UN_SOLO_CHUNK,
    "mc-grammar_and_types": UN_SOLO_CHUNK,
    "mc-introduction": UN_SOLO_CHUNK,
    "mc-iterators_and_generators": UN_SOLO_CHUNK,
    "mc-keyed_collections": UN_SOLO_CHUNK,
    "mc-numbers_and_strings": UN_SOLO_CHUNK,
    "mc-groups_and_backreferences": UN_SOLO_CHUNK,
    "mc-regular_expressions": UN_SOLO_CHUNK,
    "mc-quantifiers": UN_SOLO_CHUNK,
    "mc-representing_dates_times": UN_SOLO_CHUNK,
    "mc-internationalization": DOS_PREGUNTAS,
    "mc-working_with_objects": DOS_PREGUNTAS,
    "mc-expressions_and_operators": "compara dos operadores que no tienen relación: nadie preguntaría eso",
    "mc-using_classes": "son tres preguntas en una, y uno de los chunks no hace falta",
    "mc-character_classes": "la respuesta afirma algo que los chunks no dicen (que \\xhh no tiene restricciones)",
    "sc-enumerability_and_ownership_of_properties": "la respuesta usa una clase que solo existe en un ejemplo de la página",
    "sc-regular_expressions": "sale de un índice de links, y la página assertions la responde con el mismo texto",
    "sc-cheatsheet": "su texto está repetido en character_classes, que es de la otra partición",
}

CORREGIDAS = {
    # Decía que también setTime sirve para comparar: una respuesta correcta que no lo mencione saldría como incompleta
    "sc-representing_dates_times": "Con el método getTime, que devuelve los milisegundos transcurridos desde la época: "
                                   "se comparan o se restan los números de las dos fechas.",
}

ruta = Path(__file__).parent / "dataset.json"
preguntas = [p for p in json.loads(ruta.read_text(encoding="utf-8")) if p["id"] not in DESCARTADAS]
for p in preguntas:
    if p["id"] in CORREGIDAS:
        p["respuesta_esperada"] = CORREGIDAS[p["id"]]
ruta.write_text(json.dumps(preguntas, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

for (tipo, particion), n in sorted(Counter((p["tipo"], p["particion"]) for p in preguntas).items()):
    print(f"{tipo:18} {particion:12} {n:>3}")