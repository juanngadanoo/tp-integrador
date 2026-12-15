"""Tests del CHECKPOINT CLASE 9: reintentos (sin llamar a Gemini)."""

import pytest
from google.genai import errors

from conftest import FakeGoogleClient
from tp.resiliencia import CircuitBreaker, CircuitoAbierto, breaker_llm, con_reintentos, llamar_modelo


def error_simulado(codigo: int):
    clase = errors.ServerError if codigo >= 500 else errors.ClientError
    return clase(codigo, {"error": {"code": codigo, "message": "simulado", "status": "SIMULADO"}})


def test_reintenta_un_error_transitorio():
    llamadas = {"n": 0}

    def servicio_inestable():
        llamadas["n"] += 1
        if llamadas["n"] <= 2:          # falla las 2 primeras veces con 503
            raise error_simulado(503)
        return "ok"

    assert con_reintentos(servicio_inestable, base=0)() == "ok"
    assert llamadas["n"] == 3


def test_no_reintenta_un_error_permanente():
    llamadas = {"n": 0}

    def servicio_mal_llamado():
        llamadas["n"] += 1
        raise error_simulado(400)

    with pytest.raises(errors.ClientError):
        con_reintentos(servicio_mal_llamado, base=0)()
    assert llamadas["n"] == 1


def test_se_rinde_despues_de_max_intentos():
    llamadas = {"n": 0}

    def servicio_caido():
        llamadas["n"] += 1
        raise error_simulado(503)

    with pytest.raises(errors.ServerError):
        con_reintentos(servicio_caido, max_intentos=4, base=0)()
    assert llamadas["n"] == 4


def test_fusible_se_abre_tras_3_fallas_y_no_llama_mas():
    fusible = CircuitBreaker(umbral_fallas=3, enfriamiento_s=60)
    llamadas = {"n": 0}

    def servicio_caido():
        llamadas["n"] += 1
        raise error_simulado(503)

    for _ in range(3):
        with pytest.raises(errors.ServerError):
            fusible.llamar(servicio_caido)
    assert fusible.estado == "ABIERTO"

    with pytest.raises(CircuitoAbierto):
        fusible.llamar(servicio_caido)
    assert llamadas["n"] == 3      # la 4.ª vez falló rápido, SIN llamar al servicio


def test_errores_permanentes_no_abren_el_fusible():
    fusible = CircuitBreaker(umbral_fallas=3)

    def servicio_mal_llamado():
        raise error_simulado(400)

    for _ in range(5):
        with pytest.raises(errors.ClientError):
            fusible.llamar(servicio_mal_llamado)
    assert fusible.estado == "CERRADO"


def test_tras_el_enfriamiento_un_exito_lo_cierra():
    fusible = CircuitBreaker(umbral_fallas=1, enfriamiento_s=0)

    def servicio_caido():
        raise error_simulado(503)

    with pytest.raises(errors.ServerError):
        fusible.llamar(servicio_caido)
    assert fusible.estado == "ABIERTO"

    assert fusible.llamar(lambda: "ok") == "ok"
    assert fusible.estado == "CERRADO"


def test_llamar_modelo_reintenta_y_el_fusible_lo_cuenta_como_un_exito(sin_esperas):
    falso = FakeGoogleClient([error_simulado(503), "hola"])   # 1.ª vez falla, 2.ª anda

    respuesta = llamar_modelo(falso, model="modelo-x", contents="hola?")

    assert respuesta.text == "hola"
    assert len(falso.llamadas) == 2          # hubo un reintento
    assert breaker_llm.estado == "CERRADO"   # para el fusible fue UNA llamada exitosa
    assert breaker_llm.fallas == 0