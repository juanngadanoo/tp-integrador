"""Los tickets del backend, sobre una base temporal (no usa la API)."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest

from backend.agent.tools import ejecutar_herramienta
from backend.db.tickets import consultar_estado_ticket, crear_ticket, escalar_ticket, inicializar


@pytest.fixture
def base(tmp_path):
    ruta = str(tmp_path / "tickets.db")
    inicializar(ruta)
    return ruta


def ejecutar_sql(base, sql):
    con = sqlite3.connect(base)
    filas = con.execute(sql).fetchall()
    con.commit()
    con.close()
    return filas


# --- Crear

def test_repetir_el_pedido_devuelve_el_mismo_ticket(base):
    primero = crear_ticket(base, "ana", "How do I use toSorted()?", [{"chunk_id": "x-001"}])
    segundo = crear_ticket(base, "ana", "  how do I use  TOSORTED()? ", [])
    assert primero == segundo and primero["estado"] == "abierto"


def test_diez_pedidos_a_la_vez_crean_un_solo_ticket(base):
    with ThreadPoolExecutor(10) as hilos:
        ids = list(hilos.map(lambda _: crear_ticket(base, "ana", "Doble clic", [])["ticket_id"], range(10)))
    assert set(ids) == {1}
    assert ejecutar_sql(base, "SELECT count(*) FROM tickets") == [(1,)]


def test_otro_usuario_con_la_misma_pregunta_tiene_su_ticket(base):
    assert crear_ticket(base, "ana", "Igual", [])["ticket_id"] != crear_ticket(base, "bruno", "Igual", [])["ticket_id"]


def test_si_el_anterior_se_resolvio_abre_uno_nuevo(base):
    crear_ticket(base, "ana", "Sigue fallando", [])
    ejecutar_sql(base, "UPDATE tickets SET estado = 'resuelto'")
    assert crear_ticket(base, "ana", "Sigue fallando", [])["ticket_id"] == 2


# --- Consultar

def test_ticket_ajeno_responde_igual_que_uno_inexistente(base):
    crear_ticket(base, "bruno", "Dato privado", [])
    cfg = SimpleNamespace(ruta_tickets=base)
    for herramienta, extra in [("consultar_estado_ticket", {}), ("escalar_ticket", {"motivo": "urgente"})]:
        ajeno = ejecutar_herramienta(herramienta, {"ticket_id": 1, **extra}, "ana", cfg)
        inexistente = ejecutar_herramienta(herramienta, {"ticket_id": 999, **extra}, "ana", cfg)
        assert ajeno == inexistente and "error" in ajeno
    assert consultar_estado_ticket(base, "bruno", 1)["estado"] == "abierto"


# --- Escalar

def test_escalar_dos_veces_devuelve_lo_mismo_y_conserva_el_primer_motivo(base):
    crear_ticket(base, "ana", "Pregunta", [])
    primera = escalar_ticket(base, "ana", 1, "nadie respondió")
    segunda = escalar_ticket(base, "ana", 1, "otro motivo")
    assert primera == segunda
    assert primera["estado"] == "escalado" and primera["motivo_escalamiento"] == "nadie respondió"


def test_no_se_escala_un_ticket_resuelto(base):
    crear_ticket(base, "ana", "Pregunta", [])
    ejecutar_sql(base, "UPDATE tickets SET estado = 'resuelto'")
    assert "resuelto" in escalar_ticket(base, "ana", 1, "insisto")["error"]
    assert ejecutar_sql(base, "SELECT estado, motivo_escalamiento FROM tickets") == [("resuelto", None)]


# --- Lo que manda el modelo se valida antes de tocar la base

@pytest.mark.parametrize("argumentos", [{"ticket_id": "ABC-12", "motivo": "urgente"}, {"ticket_id": -1, "motivo": "urgente"},
                                        {"ticket_id": 1}, {}])
def test_argumentos_invalidos_vuelven_como_error(base, argumentos):
    crear_ticket(base, "ana", "Pregunta", [])
    assert "error" in ejecutar_herramienta("escalar_ticket", argumentos, "ana", SimpleNamespace(ruta_tickets=base))
    assert consultar_estado_ticket(base, "ana", 1)["estado"] == "abierto"