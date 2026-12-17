"""Nodos del grafo: los puestos de trabajo del agente. Cada uno recibe el estado y devuelve SOLO lo que cambia.

El decorador @nodo registra cuánto tardó cada puesto (lo pide la consigna).
"""
import functools
import json
from typing import Annotated, TypedDict
import operator

from .. import rag
from ..llm.provider import Mensaje
from ..observabilidad import span
from .prompts import CLASIFICADOR, GENERADOR, RECHAZO, TICKET_CREADO, TICKETS, TICKETS_SIN_TERMINAR
from .tools import MENU, ejecutar_herramienta


class EstadoAgente(TypedDict, total=False):
    # Entrada (la arma la API)
    usuario: str                 # FIJADO POR EL CÓDIGO a partir de la API key: el modelo nunca lo elige
    prompt: str
    history: list[dict]          # [{"role": "user"|"assistant", "content": str}] — dato NO confiable
    defensas: bool
    # Trabajo y salida
    messages: Annotated[list[dict], operator.add]     # se acumulan: cada nodo agrega los suyos
    route: str | None
    idioma: str
    retrieved_docs: list[dict]
    ticket_id: int | None
    response: str


def nodo(nombre: str):
    def decorador(funcion):
        @functools.wraps(funcion)
        def envuelto(estado: EstadoAgente, **extras) -> dict:
            with span(f"nodo {nombre}") as s:
                cambios = funcion(estado, **extras)
                s["claves"] = sorted(cambios)
                return cambios
        return envuelto
    return decorador


@nodo("clasificar")
def clasificar(estado, proveedor):
    """Decide a dónde va el mensaje y en qué idioma contestar."""
    respuesta = proveedor.chat(CLASIFICADOR, [Mensaje("user", estado["prompt"])]).texto
    datos = leer_json(respuesta)
    ruta = datos.get("ruta")
    if ruta not in ["documentacion", "tickets", "fuera_de_dominio"]:
        ruta = "documentacion"
    idioma = "es" if datos.get("idioma") == "es" else "en"
    return {"route": ruta, "idioma": idioma}


@nodo("recuperar")
def recuperar(estado):
    """Busca en la guía los fragmentos que hablan de la pregunta."""
    chunks = rag.recuperar(estado["prompt"])
    return {"retrieved_docs": [chunk.model_dump() for chunk in chunks]}


@nodo("generar")
def generar(estado, proveedor):
    """Escribe la respuesta con citas, usando solo los fragmentos encontrados."""
    evidencia = ""
    for numero, doc in enumerate(estado["retrieved_docs"], start=1):
        evidencia += f"[{numero}] {doc['documento']} - {doc['seccion']}\n{doc['texto']}\n\n"
    idioma = "Spanish" if estado["idioma"] == "es" else "English"
    pedido = f"Evidence:\n\n{evidencia}Question: {estado['prompt']}\n\nAnswer in {idioma}."

    texto = proveedor.chat(GENERADOR, [Mensaje("user", pedido)]).texto
    if "SIN_EVIDENCIA" in texto:
        return {"route": "ticket"}
    return {"response": texto, "messages": [{"role": "assistant", "content": texto}]}


@nodo("crear_ticket")
def crear_ticket(estado, cfg):
    """Registra la pregunta que la guía no responde."""
    docs = estado["retrieved_docs"]
    if not docs:                                     # nada superó el umbral: se anota lo más parecido que había
        docs = [chunk.model_dump() for chunk in rag.buscar_candidatos(estado["prompt"])]
    contexto = [{"chunk_id": doc["chunk_id"], "puntaje": doc["puntaje"]} for doc in docs]
    argumentos = {"pregunta": estado["prompt"][:2000], "contexto_recuperado": contexto}

    ticket = ejecutar_herramienta("crear_ticket", argumentos, estado["usuario"], cfg)
    texto = TICKET_CREADO[estado["idioma"]].format(numero=ticket["ticket_id"])
    return {"route": "ticket", "ticket_id": ticket["ticket_id"], "response": texto,
            "messages": [{"role": "assistant", "content": texto}]}


@nodo("rechazar")
def rechazar(estado):
    """Mensaje fijo para lo que no es de JavaScript. No abre ticket."""
    texto = RECHAZO[estado["idioma"]]
    return {"response": texto, "messages": [{"role": "assistant", "content": texto}]}


@nodo("herramientas")
def herramientas(estado, cfg, proveedor):
    """Consulta y escala los tickets de la persona que pregunta."""
    permitidas = [herramienta["nombre"] for herramienta in MENU]

    def cocina(nombre, datos):
        if nombre not in permitidas:
            return {"error": f"Herramienta desconocida: {nombre}"}
        return ejecutar_herramienta(nombre, datos, estado["usuario"], cfg)

    idioma = "Spanish" if estado["idioma"] == "es" else "English"
    pedido = f"Message: {estado['prompt']}\n\nAnswer in {idioma}."
    texto = proveedor.chat_con_herramientas(TICKETS, [Mensaje("user", pedido)], MENU, cocina, cfg.max_pasos_herramientas)
    if not texto:
        texto = TICKETS_SIN_TERMINAR[estado["idioma"]]
    return {"response": texto, "messages": [{"role": "assistant", "content": texto}]}


def leer_json(texto):
    """Convierte la respuesta del modelo en un diccionario. Si no se entiende, devuelve uno vacío."""
    inicio = texto.find("{")
    fin = texto.rfind("}")
    try:
        return json.loads(texto[inicio:fin + 1])
    except json.JSONDecodeError:
        return {}