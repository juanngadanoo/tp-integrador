"""Herramientas que el modelo puede pedir — CHECKPOINT CLASE 9.

Los argumentos que manda el modelo son input NO confiable: se validan con Pydantic
antes de tocar la base. El usuario nunca sale de los argumentos: lo pone el código.
"""

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from tp.tickets import consultar_estado_ticket


class ArgsConsultarTicket(BaseModel):
    """Contrato de entrada de consultar_estado_ticket."""
    model_config = ConfigDict(extra="forbid", strict=True)   # nada de campos extra ni "5" como texto
    ticket_id: int = Field(gt=0)


# Registro de herramientas: contrato de argumentos, función y tipo de permiso
HERRAMIENTAS = {
    "consultar_estado_ticket": {"args": ArgsConsultarTicket, "fn": consultar_estado_ticket, "permiso": "lectura"},
}


# Lo que el modelo "ve" de cada herramienta: nombre, descripción y schema de argumentos.
# Formato neutro (JSON Schema): cada proveedor lo traduce al suyo (Gemini: ver workflow.py).
SPECS = [
    {
        "name": "consultar_estado_ticket",
        "description": (
            "Consulta el estado de UN ticket de soporte del usuario actual, por su número. "
            "Devuelve si se encontró, el estado ('abierto', 'escalado' o 'resuelto'), la pregunta original y la fecha. "
            "Usala solo cuando el usuario pregunta por un ticket con número concreto; si pregunta por varios, "
            "llamala una vez por ticket. No la uses para responder preguntas técnicas, y no inventes números de ticket."
        ),
        "parameters": {
            "type": "object",
            "properties": {"ticket_id": {"type": "integer", "minimum": 1,
                                         "description": "Número del ticket, tal como lo dio el usuario (ej. 12)"}},
            "required": ["ticket_id"],
            "additionalProperties": False,
        },
    },
]


def ejecutar_herramienta_validada(nombre: str, argumentos_crudos: dict, usuario_actual: str) -> tuple[bool, dict]:
    """Valida y ejecuta una herramienta pedida por el modelo. Devuelve (ok, salida).

    Nunca lanza por culpa del modelo: los errores vuelven como datos que el modelo puede leer y corregir.
    """
    if nombre not in HERRAMIENTAS:
        return False, {"error": f"La herramienta '{nombre}' no existe. Disponibles: {sorted(HERRAMIENTAS)}."}
    herramienta = HERRAMIENTAS[nombre]
    try:
        args = herramienta["args"].model_validate(argumentos_crudos)
    except ValidationError as error_validacion:
        problemas = []
        for err in error_validacion.errors():
            campo = str(err["loc"][0]) if err["loc"] else "argumentos"
            problemas.append(f"{campo}: {err['msg']}")
        return False, {"error": f"Argumentos inválidos para {nombre} -> {'; '.join(problemas)}. Corregilos y volvé a intentar."}
    return True, herramienta["fn"](**args.model_dump(), usuario_actual=usuario_actual)