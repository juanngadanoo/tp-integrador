"""Tests del CHECKPOINT CLASE 9: tickets, herramientas y plan B (sin llamar a Gemini)."""

import threading
import time

import pytest

import tp.tickets as tickets
from tp.herramientas import ejecutar_herramienta_validada
from tp.tickets import (ConflictoIdempotencia, clave_idempotencia, consultar_estado_ticket,
                        crear_ticket, leer_traza, registrar_evento)


@pytest.fixture(autouse=True)
def base_temporal(tmp_path, monkeypatch):
    """Cada test usa una base nueva y vacía en una carpeta temporal: nunca toca data/tickets.db."""
    monkeypatch.setattr(tickets, "RUTA_DB", tmp_path / "tickets_test.db")


# --- Idempotencia ---

def test_misma_clave_devuelve_el_mismo_ticket():
    clave = clave_idempotencia("ana", "conv-1/turno-1")
    primero = crear_ticket("ana", "Pregunta sin evidencia", clave_idempotencia=clave)
    segundo = crear_ticket("ana", "Pregunta sin evidencia", clave_idempotencia=clave)
    assert primero == segundo == 1


def test_dos_envios_simultaneos_crean_un_solo_ticket():
    clave = clave_idempotencia("ana", "conv-1/turno-2")
    resultados = []

    def enviar():
        resultados.append(crear_ticket("ana", "Doble clic", clave_idempotencia=clave))

    hilos = [threading.Thread(target=enviar) for _ in range(5)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert resultados == [1, 1, 1, 1, 1]


def test_misma_clave_con_otra_pregunta_es_conflicto():
    clave = clave_idempotencia("ana", "conv-1/turno-3")
    crear_ticket("ana", "Pregunta original", clave_idempotencia=clave)
    with pytest.raises(ConflictoIdempotencia):
        crear_ticket("ana", "Otra pregunta", clave_idempotencia=clave)


def test_crear_ticket_sin_clave_es_error():
    with pytest.raises(ValueError):
        crear_ticket("ana", "Sin clave")


def test_reintentos_no_saltean_numeros():
    clave_1 = clave_idempotencia("ana", "turno-a")
    crear_ticket("ana", "Primera", clave_idempotencia=clave_1)
    crear_ticket("ana", "Primera", clave_idempotencia=clave_1)       # reintento
    assert crear_ticket("ana", "Segunda", clave_idempotencia=clave_idempotencia("ana", "turno-b")) == 2


# --- Autorización ---

def test_ticket_ajeno_responde_igual_que_uno_inexistente():
    crear_ticket("bruno", "Mi contraseña es hunter2", clave_idempotencia=clave_idempotencia("bruno", "t1"))
    ajeno = consultar_estado_ticket(1, usuario_actual="ana")
    inexistente = consultar_estado_ticket(999, usuario_actual="ana")
    assert ajeno["encontrado"] is False
    assert "hunter2" not in str(ajeno)
    assert ajeno["mensaje"].replace("#1", "#N") == inexistente["mensaje"].replace("#999", "#N")


def test_el_duenio_ve_su_ticket():
    crear_ticket("ana", "Como uso Map?", clave_idempotencia=clave_idempotencia("ana", "t1"))
    r = consultar_estado_ticket(1, usuario_actual="ana")
    assert r["encontrado"] is True
    assert r["estado"] == "abierto"


# --- Validación de argumentos del modelo ---

@pytest.mark.parametrize("argumentos", [
    {"ticket_id": 1, "usuario": "bruno"},   # campo extra: intento de elegir el usuario
    {"ticket_id": "1"},                     # texto en vez de número
    {"ticket_id": -5},                      # fuera de rango
    {},                                     # falta el campo obligatorio
])
def test_argumentos_invalidos_se_rechazan_sin_tocar_la_base(argumentos):
    ok, salida = ejecutar_herramienta_validada("consultar_estado_ticket", argumentos, usuario_actual="ana")
    assert ok is False
    assert "error" in salida


def test_herramienta_inexistente_se_rechaza():
    ok, salida = ejecutar_herramienta_validada("borrar_todos_los_tickets", {}, usuario_actual="ana")
    assert ok is False
    assert "no existe" in salida["error"]


# --- Trazas ---

def test_la_traza_reconstruye_eventos_y_tokens():
    registrar_evento("t-1", 0, "clasificacion", intencion="consulta_ticket", tokens_in=100, tokens_out=20)
    registrar_evento("t-1", 1, "herramienta", herramienta="consultar_estado_ticket", ok=True)
    registrar_evento("t-otro", 0, "inicio")
    traza = leer_traza("t-1")
    assert [e["evento"] for e in traza["eventos"]] == ["clasificacion", "herramienta"]
    assert traza["tokens_totales"] == 120


# --- Plan B ---

def test_plan_b_con_gemini_caido_crea_un_solo_ticket_en_la_misma_traza(monkeypatch):
    from tp.resiliencia import breaker_llm
    from tp.workflow import atender_consulta

    monkeypatch.setattr(breaker_llm, "estado", "ABIERTO")          # "Gemini caído"
    monkeypatch.setattr(breaker_llm, "abierto_desde", time.monotonic())

    r1 = atender_consulta("Que es un closure?", "bruno", id_turno="turno-x")
    r2 = atender_consulta("Que es un closure?", "bruno", id_turno="turno-x")

    assert r1["estado"] == r2["estado"] == "FALLBACK_TICKET"
    assert "#1" in r1["resultado"] and "#1" in r2["resultado"]
    assert [e["evento"] for e in leer_traza(r1["trace_id"])["eventos"]] == ["inicio", "plan_b", "fin"]