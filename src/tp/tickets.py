"""Sistema de tickets en SQLite — CHECKPOINT CLASE 9.

La base es permanente: vive en data/tickets.db (ver `settings.tickets_db`)
y NO se borra entre corridas, a diferencia de la del notebook.
"""

import hashlib
import json
import sqlite3
from datetime import datetime, timezone

from tp.config import settings

# Dónde está la base. Los tests la cambian por una base temporal.
RUTA_DB = settings.tickets_db

ESQUEMA = """
CREATE TABLE IF NOT EXISTS tickets (
    id                  INTEGER PRIMARY KEY,   -- sin AUTOINCREMENT: los reintentos no "gastan" números
    usuario             TEXT NOT NULL,
    pregunta            TEXT NOT NULL,
    contexto_recuperado TEXT,
    estado              TEXT NOT NULL DEFAULT 'abierto'
                        CHECK (estado IN ('abierto', 'escalado', 'resuelto')),
    motivo_escalamiento TEXT,
    clave_idempotencia  TEXT UNIQUE,
    huella_parametros   TEXT,
    fecha_creacion      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS registro_eventos (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    trace_id  TEXT NOT NULL,
    paso      INTEGER,
    evento    TEXT NOT NULL,
    detalle   TEXT
);
"""


def ahora() -> str:
    """Fecha y hora actual en UTC, como texto (formato ISO)."""
    return datetime.now(timezone.utc).isoformat()


def conectar() -> sqlite3.Connection:
    """Abre la base de tickets y crea las tablas si todavía no existen."""
    con = sqlite3.connect(RUTA_DB, timeout=10)
    con.executescript(ESQUEMA)
    return con


def consultar_estado_ticket(ticket_id: int, usuario_actual: str) -> dict:
    """Herramienta de solo lectura: estado de UN ticket del usuario actual.

    `usuario_actual` NO lo elige el modelo: lo pone el código desde la sesión.
    Si el ticket no existe o es de otro usuario, responde lo mismo (no revela tickets ajenos).
    """
    con = conectar()
    try:
        fila = con.execute(
            "SELECT id, estado, pregunta, fecha_creacion FROM tickets WHERE id = ? AND usuario = ?",
            (ticket_id, usuario_actual),
        ).fetchone()
    finally:
        con.close()

    if not fila:
        return {"encontrado": False, "ticket_id": ticket_id,
                "mensaje": f"No hay un ticket #{ticket_id} a nombre de este usuario."}
    return {"encontrado": True, "ticket_id": fila[0], "estado": fila[1],
            "pregunta": fila[2], "fecha_creacion": fila[3]}


class ConflictoIdempotencia(Exception):
    """La misma clave de idempotencia llegó con otros datos: es un error de quien llama."""


def huella(**params) -> str:
    """Resumen (hash) de los datos del ticket, para detectar una clave reusada con otros datos."""
    return hashlib.sha256(json.dumps(params, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def crear_ticket(usuario: str, pregunta: str, contexto_recuperado: str = "",
                 clave_idempotencia: str | None = None) -> int:
    """Crea un ticket y devuelve su número. Idempotente: con la misma clave devuelve el MISMO ticket.

    La garantía la da la base (UNIQUE + ON CONFLICT DO NOTHING), no un `if` en Python.
    """
    if not clave_idempotencia:
        raise ValueError("crear_ticket es una escritura: exige clave de idempotencia")
    h = huella(usuario=usuario, pregunta=pregunta)   # el contexto puede variar entre reintentos: no entra
    con = conectar()
    try:
        with con:  # transacción: se guarda todo o nada
            con.execute(
                "INSERT INTO tickets (usuario, pregunta, contexto_recuperado, clave_idempotencia, "
                "huella_parametros, fecha_creacion) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(clave_idempotencia) DO NOTHING",
                (usuario, pregunta, contexto_recuperado, clave_idempotencia, h, ahora()),
            )
        ticket_id, huella_guardada = con.execute(
            "SELECT id, huella_parametros FROM tickets WHERE clave_idempotencia = ?",
            (clave_idempotencia,),
        ).fetchone()
    finally:
        con.close()

    if huella_guardada != h:
        raise ConflictoIdempotencia(f"La clave {clave_idempotencia[:8]}… ya se usó con otros datos")
    return ticket_id


def normalizar(texto: str) -> str:
    """Minúsculas y espacios simples: '  Hola   Mundo ' -> 'hola mundo'."""
    return " ".join(texto.lower().split())


def clave_idempotencia(usuario: str, id_turno: str) -> str:
    """Clave determinística: mismo usuario + mismo turno -> misma clave (ver docs/decisiones.md).

    Si no llega id de turno, quien llama usa la pregunta normalizada en su lugar.
    """
    return hashlib.sha256(f"{usuario}|{id_turno}".encode()).hexdigest()[:32]


def registrar_evento(trace_id: str, paso: int, evento: str, **detalle) -> None:
    """Anota un paso de la ejecución en el registro de eventos (traza)."""
    con = conectar()
    try:
        with con:
            con.execute(
                "INSERT INTO registro_eventos (timestamp, trace_id, paso, evento, detalle) VALUES (?, ?, ?, ?, ?)",
                (ahora(), trace_id, paso, evento, json.dumps(detalle, ensure_ascii=False, default=str)),
            )
    finally:
        con.close()


def leer_traza(trace_id: str) -> dict:
    """Todos los eventos de una ejecución, en orden, y los tokens que consumió en total."""
    con = conectar()
    try:
        filas = con.execute(
            "SELECT timestamp, paso, evento, detalle FROM registro_eventos WHERE trace_id = ? ORDER BY id",
            (trace_id,),
        ).fetchall()
    finally:
        con.close()

    eventos = []
    tokens = 0
    for ts, paso, evento, detalle in filas:
        datos = json.loads(detalle)
        eventos.append({"timestamp": ts, "paso": paso, "evento": evento, "detalle": datos})
        tokens += datos.get("tokens_in", 0) + datos.get("tokens_out", 0)
    return {"trace_id": trace_id, "eventos": eventos, "tokens_totales": tokens}