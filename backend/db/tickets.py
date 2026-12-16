"""Acceso a tickets.db (SQLite). El backend crea la base al arrancar si no existe.

Ciclo de vida: abierto -> escalado -> resuelto. El sistema solo cubre los dos primeros pasos:
`resuelto` lo pone un sistema externo (para la demo se puede simular modificando la base a mano).

Reglas (ver la consigna):
- El usuario SIEMPRE lo pasa el código, nunca un argumento que elija el modelo.
- Un ticket ajeno se comporta igual que uno inexistente.
- crear_ticket es idempotente: repetir el pedido devuelve el mismo ticket (clave_idempotencia UNIQUE).
- escalar_ticket mira el estado en el momento de escalar, y repetirlo devuelve el mismo resultado.
"""
import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager

ESQUEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario             TEXT NOT NULL,
    pregunta            TEXT NOT NULL,
    contexto_recuperado TEXT NOT NULL DEFAULT '[]',
    estado              TEXT NOT NULL DEFAULT 'abierto' CHECK (estado IN ('abierto', 'escalado', 'resuelto')),
    motivo_escalamiento TEXT,
    clave_idempotencia  TEXT NOT NULL UNIQUE,
    fecha_creacion      TEXT NOT NULL DEFAULT (datetime('now'))
)"""

NO_EXISTE = "No existe un ticket tuyo con ese número."


@contextmanager
def transaccion(ruta: str):
    """Abre la base, guarda todo al final (o nada, si algo falla) y la cierra.

    BEGIN IMMEDIATE reserva la escritura: si llegan dos pedidos a la vez, el segundo espera al primero.
    """
    con = sqlite3.connect(ruta, timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    try:
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.execute("COMMIT")
    except BaseException:
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise
    finally:
        con.close()


def inicializar(ruta: str) -> None:
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    with transaccion(ruta) as con:
        con.execute(ESQUEMA)


def crear_ticket(ruta: str, usuario: str, pregunta: str, contexto_recuperado: list[dict]) -> dict:
    """Crea el ticket y lo devuelve. Si el usuario ya tiene uno sin resolver por la misma pregunta, devuelve ese."""
    with transaccion(ruta) as con:
        vez = 1
        while True:
            clave = _clave(usuario, pregunta, vez)
            ticket = con.execute("SELECT * FROM tickets WHERE clave_idempotencia = ?", (clave,)).fetchone()
            if ticket is None or ticket["estado"] != "resuelto":
                break
            vez += 1                              # el anterior ya se resolvió: esta pregunta merece un ticket nuevo
        if ticket is None:
            con.execute("INSERT INTO tickets (usuario, pregunta, contexto_recuperado, clave_idempotencia) VALUES (?, ?, ?, ?)",
                        (usuario, pregunta, json.dumps(contexto_recuperado, ensure_ascii=False), clave))
            ticket = con.execute("SELECT * FROM tickets WHERE clave_idempotencia = ?", (clave,)).fetchone()
        return _visible(ticket)


def consultar_estado_ticket(ruta: str, usuario: str, ticket_id: int) -> dict | None:
    """Devuelve el ticket SOLO si es de `usuario`. Si no existe o es ajeno, None."""
    with transaccion(ruta) as con:
        ticket = _buscar(con, usuario, ticket_id)
        return _visible(ticket) if ticket else None


def escalar_ticket(ruta: str, usuario: str, ticket_id: int, motivo: str) -> dict:
    """Escala un ticket propio y abierto. Si ya estaba escalado no lo cambia; si está resuelto, lo rechaza."""
    with transaccion(ruta) as con:
        # Las condiciones van en el mismo UPDATE: solo cambia si en ESTE momento es propio y está abierto
        con.execute("UPDATE tickets SET estado = 'escalado', motivo_escalamiento = ? "
                    "WHERE id = ? AND usuario = ? AND estado = 'abierto'", (motivo, ticket_id, usuario))
        ticket = _buscar(con, usuario, ticket_id)
        if ticket is None:
            return {"error": NO_EXISTE}
        if ticket["estado"] == "resuelto":
            return {"error": f"El ticket {ticket_id} ya está resuelto: no se puede escalar."}
        return _visible(ticket)


def _buscar(con: sqlite3.Connection, usuario: str, ticket_id: int) -> sqlite3.Row | None:
    return con.execute("SELECT * FROM tickets WHERE id = ? AND usuario = ?", (ticket_id, usuario)).fetchone()


def _visible(ticket: sqlite3.Row) -> dict:
    """Lo que ve el modelo: sin la clave interna ni el contexto guardado."""
    return {"ticket_id": ticket["id"], "estado": ticket["estado"], "pregunta": ticket["pregunta"],
            "motivo_escalamiento": ticket["motivo_escalamiento"], "fecha_creacion": ticket["fecha_creacion"]}


def _clave(usuario: str, pregunta: str, vez: int) -> str:
    """Mismo usuario y misma pregunta (sin importar mayúsculas ni espacios) -> misma clave."""
    normalizada = " ".join(pregunta.casefold().split())
    return hashlib.sha256(json.dumps([usuario, normalizada, vez]).encode()).hexdigest()