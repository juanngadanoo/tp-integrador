"""Las herramientas de tickets: qué se puede pedir, con qué datos, y quién lo ejecuta.

- Los datos que manda el modelo se VALIDAN antes de ejecutar. Si están mal, vuelve un {"error": ...} que el modelo
  puede leer; el programa no se corta.
- El usuario NO es un dato que mande el modelo: lo pone el código. Si el modelo lo manda igual, se rechaza.
- Cada uso queda registrado (span `execute_tool`) con los datos validados y el resultado.
"""
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..db import tickets
from ..observabilidad import span


# ---------------------------------------------------------------- Los formularios: qué datos lleva cada herramienta
class Formulario(BaseModel):
    model_config = ConfigDict(extra="forbid")        # un dato de más (por ejemplo, "usuario") es un error


class ArgsCrearTicket(Formulario):
    pregunta: str = Field(min_length=1, max_length=2_000)
    contexto_recuperado: list[dict] = Field(default=[])


class ArgsConsultarEstado(Formulario):
    ticket_id: int = Field(gt=0, description="Ticket number, exactly as the user wrote it")


class ArgsEscalar(Formulario):
    ticket_id: int = Field(gt=0, description="Ticket number, exactly as the user wrote it")
    motivo: str = Field(min_length=3, max_length=500, description="Why the user wants to escalate it, in a few words")


# ---------------------------------------------------------------- Qué hace cada herramienta
def _crear(cfg, usuario, datos):
    return tickets.crear_ticket(cfg.ruta_tickets, usuario, datos.pregunta, datos.contexto_recuperado)


def _consultar(cfg, usuario, datos):
    ticket = tickets.consultar_estado_ticket(cfg.ruta_tickets, usuario, datos.ticket_id)
    return ticket or {"error": tickets.NO_EXISTE}


def _escalar(cfg, usuario, datos):
    return tickets.escalar_ticket(cfg.ruta_tickets, usuario, datos.ticket_id, datos.motivo)


HERRAMIENTAS = {
    "crear_ticket": (ArgsCrearTicket, _crear),
    "consultar_estado_ticket": (ArgsConsultarEstado, _consultar),
    "escalar_ticket": (ArgsEscalar, _escalar),
}


# ---------------------------------------------------------------- El menú: lo que el modelo puede pedir
# crear_ticket no está: la usa el código cuando la guía no alcanza
MENU = [
    {
        "nombre": "consultar_estado_ticket",
        "descripcion": "Read-only. Returns the status of ONE ticket of the current user: abierto (open), escalado "
                       "(escalated) or resuelto (resolved). Call it once per ticket.",
        "datos": ArgsConsultarEstado.model_json_schema(),
    },
    {
        "nombre": "escalar_ticket",
        "descripcion": "Escalates ONE open ticket of the current user to the support team. It changes the ticket: use it "
                       "only if the user clearly asks to escalate. Call it once per ticket.",
        "datos": ArgsEscalar.model_json_schema(),
    },
]


def ejecutar_herramienta(nombre: str, argumentos: dict, usuario: str, cfg) -> dict:
    """Valida y ejecuta una herramienta. `usuario` lo pone el código, nunca el modelo."""
    with span("execute_tool", **{"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": nombre}) as s:
        if nombre not in HERRAMIENTAS:
            resultado = {"error": f"Herramienta desconocida: {nombre}"}
        else:
            formulario, funcion = HERRAMIENTAS[nombre]
            try:
                datos = formulario.model_validate(argumentos)
                s["argumentos"] = datos.model_dump()
                resultado = funcion(cfg, usuario, datos)
            except ValidationError as err:
                problemas = [f"{e['loc'][0]}: {e['msg']}" for e in err.errors()]
                resultado = {"error": "Datos inválidos", "detalle": problemas}
        s["resultado"] = resultado
        return resultado