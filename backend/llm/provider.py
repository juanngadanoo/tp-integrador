"""Interfaz agnóstica de proveedor: el grafo, la ingesta y la evaluación usan `LLMProvider`, nunca boto3 directo.
Cambiar de proveedor es cambiar PROVEEDOR en el .env (y agregar acá su implementación), no tocar el grafo.

Cada llamada al modelo emite un span con atributos gen_ai.* y acumula los tokens del pedido (para el costo).
"""
import json
from dataclasses import dataclass
from typing import Protocol

from ..observabilidad import acumular_uso, span
from .resiliencia import con_reintentos, llamar_modelo


@dataclass
class Mensaje:
    rol: str        # "user" | "assistant"
    texto: str


@dataclass
class RespuestaLLM:
    texto: str
    tokens_entrada: int
    tokens_salida: int
    motivo_fin: str


class LLMProvider(Protocol):
    def chat(self, system: str, mensajes: list[Mensaje], modelo: str | None = None) -> RespuestaLLM: ...

    def embeber(self, textos: list[str], tipo: str) -> list[list[float]]:
        """tipo: "documento" (al indexar) o "consulta" (al recuperar)."""
        ...


class ProveedorBedrock:
    def __init__(self, cfg):
        import boto3
        from botocore.config import Config
        self.cfg = cfg
        self.cliente = boto3.client(
            "bedrock-runtime", region_name=cfg.aws_region,
            config=Config(connect_timeout=5, read_timeout=60, retries={"total_max_attempts": 3, "mode": "standard"}),
        )

    def chat(self, system: str, mensajes: list[Mensaje], modelo: str | None = None) -> RespuestaLLM:
        modelo = modelo or self.cfg.modelo_generacion
        with span(f"chat {modelo}", **{"gen_ai.operation.name": "chat", "gen_ai.provider.name": "aws.bedrock",
                                       "gen_ai.request.model": modelo}) as s:
            resp = self.cliente.converse(
                modelId=modelo,
                system=[{"text": system}],
                messages=[{"role": m.rol, "content": [{"text": m.texto}]} for m in mensajes],
                inferenceConfig={"temperature": self.cfg.temperatura, "maxTokens": self.cfg.max_tokens_salida},
            )
            uso = resp["usage"]
            s["gen_ai.usage.input_tokens"] = uso["inputTokens"]
            s["gen_ai.usage.output_tokens"] = uso["outputTokens"]
            s["gen_ai.response.finish_reasons"] = [resp["stopReason"]]
        acumular_uso(uso["inputTokens"], uso["outputTokens"])
        texto = "".join(b.get("text", "") for b in resp["output"]["message"]["content"])
        return RespuestaLLM(texto, uso["inputTokens"], uso["outputTokens"], resp["stopReason"])

    def embeber(self, textos: list[str], tipo: str) -> list[list[float]]:
        input_type = {"documento": "search_document", "consulta": "search_query"}[tipo]
        vectores: list[list[float]] = []
        with span("embeddings", **{"gen_ai.operation.name": "embeddings", "gen_ai.provider.name": "aws.bedrock",
                                   "gen_ai.request.model": self.cfg.modelo_embeddings, "textos": len(textos)}):
            for i in range(0, len(textos), 96):          # Cohere en Bedrock: hasta 96 textos por llamada
                body = json.dumps({"texts": textos[i:i + 96], "input_type": input_type,
                                   "embedding_types": ["float"], "output_dimension": self.cfg.dimension_embeddings})
                resp = self.cliente.invoke_model(modelId=self.cfg.modelo_embeddings, body=body,
                                                 accept="*/*", contentType="application/json")
                vectores += json.loads(resp["body"].read())["embeddings"]["float"]
        return vectores


class ProveedorGemini:
    """Gemini (Google). La clave GOOGLE_API_KEY sale del .env y nunca se escribe en los logs."""

    def __init__(self, cfg):
        import os
        from google import genai
        from google.genai import types
        clave = os.environ.get("GOOGLE_API_KEY")
        if not clave:
            raise RuntimeError("Falta GOOGLE_API_KEY en el .env")
        self.cfg = cfg
        self.types = types
        self.cliente = genai.Client(api_key=clave, http_options=types.HttpOptions(timeout=60_000))   # 60 s

    def chat(self, system: str, mensajes: list[Mensaje], modelo: str | None = None) -> RespuestaLLM:
        modelo = modelo or self.cfg.modelo_generacion
        contenidos = []
        for m in mensajes:
            rol = "model" if m.rol == "assistant" else "user"      # Gemini llama "model" al asistente
            contenidos.append(self.types.Content(role=rol, parts=[self.types.Part(text=m.texto)]))
        config = self.types.GenerateContentConfig(
            system_instruction=system, temperature=self.cfg.temperatura, max_output_tokens=self.cfg.max_tokens_salida)

        with span(f"chat {modelo}", **{"gen_ai.operation.name": "chat", "gen_ai.provider.name": "gcp.gemini",
                                       "gen_ai.request.model": modelo}) as s:
            resp = llamar_modelo(self.cliente, model=modelo, contents=contenidos, config=config)
            uso = resp.usage_metadata
            entrada = uso.prompt_token_count or 0
            salida = (uso.candidates_token_count or 0) + (uso.thoughts_token_count or 0)
            motivo = resp.candidates[0].finish_reason.name if resp.candidates else "SIN_RESPUESTA"
            s["gen_ai.usage.input_tokens"] = entrada
            s["gen_ai.usage.output_tokens"] = salida
            s["gen_ai.response.finish_reasons"] = [motivo]
        acumular_uso(entrada, salida)
        return RespuestaLLM(resp.text or "", entrada, salida, motivo)

    def embeber(self, textos: list[str], tipo: str) -> list[list[float]]:
        tarea = {"documento": "RETRIEVAL_DOCUMENT", "consulta": "RETRIEVAL_QUERY"}[tipo]
        config = self.types.EmbedContentConfig(task_type=tarea, output_dimensionality=self.cfg.dimension_embeddings)
        pedir = con_reintentos(self.cliente.models.embed_content)
        vectores: list[list[float]] = []
        with span("embeddings", **{"gen_ai.operation.name": "embeddings", "gen_ai.provider.name": "gcp.gemini",
                                   "gen_ai.request.model": self.cfg.modelo_embeddings, "textos": len(textos)}):
            for i in range(0, len(textos), 50):                     # de a 50 textos por llamada
                resp = pedir(model=self.cfg.modelo_embeddings, contents=textos[i:i + 50], config=config)
                for e in resp.embeddings:
                    largo = sum(x * x for x in e.values) ** 0.5     # con 768 dimensiones no vienen normalizados
                    vectores.append([x / largo for x in e.values])
        return vectores


def crear_proveedor(cfg) -> LLMProvider:
    if cfg.proveedor == "gemini":
        return ProveedorGemini(cfg)
    if cfg.proveedor == "bedrock":
        return ProveedorBedrock(cfg)
    raise ValueError(f"Proveedor no soportado: {cfg.proveedor!r}")