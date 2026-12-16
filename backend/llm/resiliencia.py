"""Resiliencia ante fallas de Gemini — CHECKPOINT CLASE 9.

Un ÚNICO punto de reintento (full jitter) + circuit breaker. El cliente de Gemini no
reintenta por su cuenta (ver docs/decisiones.md), así que una falla no se multiplica.
"""

import logging
import random
import time

import httpx
from google.genai import errors

log = logging.getLogger(__name__)

CODIGOS_TRANSITORIOS = {408, 429, 500, 502, 503, 504}
ERRORES_DE_INFRAESTRUCTURA = (errors.APIError, httpx.TimeoutException, httpx.ConnectError)


def es_transitorio(err: Exception) -> bool:
    """¿Vale la pena reintentar? Sí ante saturación, caídas momentáneas o timeouts; no ante un pedido mal armado."""
    if isinstance(err, errors.APIError):
        return err.code in CODIGOS_TRANSITORIOS
    return isinstance(err, (httpx.TimeoutException, httpx.ConnectError))


def con_reintentos(fn, max_intentos: int = 4, base: float = 0.5, tope: float = 8.0):
    """Envuelve `fn` para que reintente errores transitorios con backoff exponencial y full jitter."""
    def envuelta(**kwargs):
        for intento in range(max_intentos):
            try:
                return fn(**kwargs)
            except ERRORES_DE_INFRAESTRUCTURA as err:
                if not es_transitorio(err) or intento == max_intentos - 1:
                    raise   # error permanente, o se acabaron los intentos
                espera = random.uniform(0, min(tope, base * 2 ** intento))   # full jitter
                log.warning("intento %d falló (%s %s) -> espero %.2fs",
                            intento + 1, type(err).__name__, getattr(err, "code", ""), espera)
                time.sleep(espera)
    return envuelta


class CircuitoAbierto(Exception):
    """El fusible está abierto: Gemini se considera caído y no se lo llama."""


class CircuitBreaker:
    """Fusible: después de N fallas transitorias seguidas deja de llamar durante `enfriamiento_s` segundos."""

    def __init__(self, umbral_fallas: int = 3, enfriamiento_s: float = 30.0):
        self.umbral_fallas = umbral_fallas
        self.enfriamiento_s = enfriamiento_s
        self.estado = "CERRADO"
        self.fallas = 0
        self.abierto_desde = 0.0

    def llamar(self, fn, **kwargs):
        if self.estado == "ABIERTO":
            if time.monotonic() - self.abierto_desde < self.enfriamiento_s:
                raise CircuitoAbierto("Dependencia marcada como caída: fallo rápido sin llamar.")
            self.estado = "SEMI_ABIERTO"   # pasó el enfriamiento: dejamos pasar UNA llamada de prueba
        try:
            resultado = fn(**kwargs)
        except Exception as err:
            if es_transitorio(err):   # un pedido mal armado (400) NO dice que el servicio esté caído
                self.fallas += 1
                if self.estado == "SEMI_ABIERTO" or self.fallas >= self.umbral_fallas:
                    self.estado = "ABIERTO"
                    self.abierto_desde = time.monotonic()
            raise
        self.estado = "CERRADO"
        self.fallas = 0
        return resultado


    # Un solo fusible para Gemini, compartido por todas las consultas del programa
breaker_llm = CircuitBreaker(umbral_fallas=3, enfriamiento_s=30.0)


def llamar_modelo(cliente, **kwargs):
    """ÚNICA puerta para llamar a Gemini: fusible (afuera) -> reintentos (adentro) -> generate_content.

    `cliente` es el cliente de Gemini (en los tests, uno falso). `kwargs` son los datos de
    generate_content: model, contents, config.
    """
    return breaker_llm.llamar(con_reintentos(cliente.models.generate_content), **kwargs)