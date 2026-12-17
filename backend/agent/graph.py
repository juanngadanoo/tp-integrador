"""El grafo: el mapa que dice qué puesto sigue a cuál.

    clasificar ─┬─ documentacion ────> recuperar ─┬─ encontró algo ──> generar ─┬─ respondió ──> fin
                │                                 │                             └─ no alcanza ─> crear_ticket ──> fin
                │                                 └─ no encontró nada ─> crear_ticket ──> fin
                ├─ fuera_de_dominio ─> rechazar ──> fin
                └─ tickets ──────────> herramientas ──> fin
"""
from functools import partial

from langgraph.graph import END, START, StateGraph

from . import nodes


def despues_de_clasificar(estado):
    caminos = {"documentacion": "recuperar", "fuera_de_dominio": "rechazar", "tickets": "herramientas"}
    return caminos[estado["route"]]


def despues_de_recuperar(estado):
    return "generar" if estado["retrieved_docs"] else "crear_ticket"


def despues_de_generar(estado):
    return "crear_ticket" if estado["route"] == "ticket" else END


def construir_grafo(cfg, proveedor):
    grafo = StateGraph(nodes.EstadoAgente)

    # Los puestos
    grafo.add_node("clasificar", partial(nodes.clasificar, proveedor=proveedor))
    grafo.add_node("recuperar", nodes.recuperar)
    grafo.add_node("generar", partial(nodes.generar, proveedor=proveedor))
    grafo.add_node("crear_ticket", partial(nodes.crear_ticket, cfg=cfg))
    grafo.add_node("rechazar", nodes.rechazar)
    grafo.add_node("herramientas", partial(nodes.herramientas, cfg=cfg, proveedor=proveedor))

    # Los caminos
    grafo.add_edge(START, "clasificar")
    grafo.add_conditional_edges("clasificar", despues_de_clasificar, ["recuperar", "rechazar", "herramientas"])
    grafo.add_conditional_edges("recuperar", despues_de_recuperar, ["generar", "crear_ticket"])
    grafo.add_conditional_edges("generar", despues_de_generar, ["crear_ticket", END])
    grafo.add_edge("crear_ticket", END)
    grafo.add_edge("rechazar", END)
    grafo.add_edge("herramientas", END)

    return grafo.compile()