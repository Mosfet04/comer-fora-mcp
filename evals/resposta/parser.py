"""Lê o corpo de ``POST /agents/{id}/runs`` com ``stream=false``.

Formato confirmado no código do agno 3.1.12 (``agno/os/routers/agents/router.py`` devolve
``run_response.to_dict()``) e conferido contra uma resposta real do orquestrador
(``tests/fixtures/orquestrador/run_real_c01.json``). O leitor é estrito de propósito: se o formato for
outro, ele levanta ``FormatoInesperadoError`` em vez de devolver campos vazios.

Pontos que dependem do formato:
- ``status`` é ``COMPLETED`` ou ``ERROR``. Falha de provedor volta como HTTP 200 com
  ``status: "ERROR"`` e o texto da exceção em ``content``. Por isso a classificação olha o corpo.
- ``tools[].result`` é string: o JSON do servidor MCP, ou o erro da tool. O orquestrador real devolve
  ``Erro na tool MCP comer_fora/<tool>: <texto>``; o agno puro, ``Error from MCP tool '<tool>': [...]``.
  Nos dois casos ``tool_call_error`` vem nulo, então o erro é lido do texto.
- Na resposta real, o orquestrador registra o MCP com prefixo: ``tool_name`` é
  ``comer_fora__buscar_regras_comer_fora``. ``nome_canonico`` devolve o nome da tool do MCP.
- O agno omite métricas iguais a zero. Sem ``input_tokens`` nem ``output_tokens`` não há dado de tokens.

Nada do que não está na lista de permissão (``messages``, que traz o prompt do sistema, ``input``,
``session_state``, ``metadata``) chega ao checkpoint, ao relatório ou à fixture.
"""

import re
from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

TOOLS_MCP = ("buscar_regras_comer_fora", "simular_giftback")
PREFIXOS_ERRO_MCP = ("Erro na tool MCP", "Error from MCP tool")  # orquestrador (gravado), agno


def nome_canonico(nome: str) -> str:
    """``comer_fora__simular_giftback`` -> ``simular_giftback``: o prefixo é do orquestrador, não do MCP."""
    return next((t for t in TOOLS_MCP if nome == t or nome.endswith(f"__{t}")), nome)


# Texto que o servidor MCP devolve quando a consulta falha por dentro (adapters/server.py, mensagem_publica).
MENSAGEM_TOOL_INDISPONIVEL = "Não foi possível concluir a consulta agora"

CausaInfra = Literal["sobrecarga", "timeout", "http_5xx", "erro_run", "rede", "tool_indisponivel"]

# Portado de classifyRunError (comer-fora-web/src/lib/run-stream.ts): sobrecarga ou limite do provedor.
# Cota esgotada (insufficient_quota) é cobrança, não sobrecarga: não adianta tentar de novo.
_SOBRECARGA_TEXTO = re.compile(r"high demand|overloaded|rate.?limit|too many requests", re.IGNORECASE)
_SOBRECARGA_STATUS = re.compile(r"\bUNAVAILABLE\b|\bRESOURCE_EXHAUSTED\b|\b(?:429|503|529)\b")
_SEM_COTA = re.compile(r"insufficient_quota")
_TIMEOUT = re.compile(r"timed?[ _-]?out|deadline[ _-]?exceeded|\b(?:408|504)\b", re.IGNORECASE)
_LIMITE_ANALISADO = 8_000


class FormatoInesperadoError(ValueError):
    """O corpo não tem o formato documentado. A mensagem nunca cita o conteúdo da resposta."""


class FalhaDeRunError(Exception):
    """O run terminou com ``status: ERROR``. Carrega só a causa, nunca o texto do provedor."""

    def __init__(self, causa: CausaInfra) -> None:
        super().__init__(causa)
        self.causa: CausaInfra = causa


class ChamadaTool(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    nome: str
    argumentos: dict[str, Any]
    resultado: str | None
    erro: bool
    duracao_s: float | None = None


class Tokens(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    entrada: int
    saida: int
    total: int


class RespostaAgente(BaseModel):
    """Só o que os checks, o juiz e o relatório usam."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    run_id: str | None
    texto: str
    tools: list[ChamadaTool]
    tokens: Tokens | None
    duracao_servidor_s: float | None

    def chamadas(self, nomes: tuple[str, ...] | frozenset[str] = TOOLS_MCP) -> list[ChamadaTool]:
        return [t for t in self.tools if t.nome in nomes]

    @property
    def resultados(self) -> list[str]:
        return [t.resultado for t in self.tools if t.resultado]

    @property
    def tool_indisponivel(self) -> bool:
        """O servidor MCP falhou por dentro: o agente não teve o que responder, e a culpa não é dele."""
        return any(MENSAGEM_TOOL_INDISPONIVEL in r for r in self.resultados)


def classificar_texto_de_erro(texto: object) -> Literal["sobrecarga", "timeout", "outro"]:
    """Classifica o texto de um ``RunError``. Só retentável o que é sobrecarga ou tempo esgotado."""
    if not isinstance(texto, str) or not texto:
        return "outro"
    trecho = texto[:_LIMITE_ANALISADO]
    if _SEM_COTA.search(trecho):
        return "outro"
    if _SOBRECARGA_TEXTO.search(trecho) or _SOBRECARGA_STATUS.search(trecho):
        return "sobrecarga"
    return "timeout" if _TIMEOUT.search(trecho) else "outro"


def interpretar_corpo(corpo: object) -> RespostaAgente:
    """Converte o corpo do run. ``FalhaDeRunError`` se o run falhou; ``FormatoInesperadoError`` se difere."""
    if not isinstance(corpo, Mapping):
        raise FormatoInesperadoError("o corpo da resposta não é um objeto JSON")
    status = corpo.get("status")
    if not isinstance(status, str):
        raise FormatoInesperadoError("o corpo não tem o campo status")
    if status == "ERROR":
        causa = classificar_texto_de_erro(corpo.get("content"))
        raise FalhaDeRunError("erro_run" if causa == "outro" else causa)
    if status != "COMPLETED":
        raise FormatoInesperadoError(f"status inesperado em um run não-stream: {status[:30]!r}")

    # O agno omite campos nulos: sem content, o modelo não respondeu nada (qualidade, não formato).
    texto = corpo.get("content", "")
    if not isinstance(texto, str):
        raise FormatoInesperadoError("content não é texto (o agente tem saída estruturada?)")
    run_id = corpo.get("run_id")
    metricas = corpo.get("metrics")
    return RespostaAgente(
        run_id=run_id if isinstance(run_id, str) else None,
        texto=texto,
        tools=[_chamada(bruta) for bruta in _lista(corpo.get("tools"), "tools")],
        tokens=_tokens(metricas),
        duracao_servidor_s=_numero(metricas.get("duration")) if isinstance(metricas, Mapping) else None,
    )


def erro_de_tool(resultado: str | None, tool_call_error: object) -> bool:
    return tool_call_error is True or (resultado or "").startswith(PREFIXOS_ERRO_MCP)


def _lista(valor: object, campo: str) -> list[Any]:
    if valor is None:
        return []
    if not isinstance(valor, list):
        raise FormatoInesperadoError(f"{campo} não é uma lista")
    return valor


def _chamada(bruta: object) -> ChamadaTool:
    if not isinstance(bruta, Mapping) or not isinstance(bruta.get("tool_name"), str):
        raise FormatoInesperadoError("tools[] sem tool_name")
    argumentos, resultado = bruta.get("tool_args") or {}, bruta.get("result")
    if not isinstance(argumentos, dict) or not (resultado is None or isinstance(resultado, str)):
        raise FormatoInesperadoError("tools[] com tool_args ou result de tipo inesperado")
    metricas = bruta.get("metrics")
    return ChamadaTool(
        nome=nome_canonico(bruta["tool_name"]),
        argumentos=argumentos,
        resultado=resultado,
        erro=erro_de_tool(resultado, bruta.get("tool_call_error")),
        duracao_s=_numero(metricas.get("duration")) if isinstance(metricas, Mapping) else None,
    )


def _tokens(metricas: object) -> Tokens | None:
    """``None`` sem dado: o agno corta zeros, e um run que chamou o modelo sempre tem entrada > 0."""
    if not isinstance(metricas, Mapping):
        return None
    entrada, saida = _inteiro(metricas.get("input_tokens")), _inteiro(metricas.get("output_tokens"))
    if entrada == 0 and saida == 0:
        return None
    return Tokens(
        entrada=entrada, saida=saida, total=_inteiro(metricas.get("total_tokens")) or entrada + saida
    )


def _inteiro(valor: object) -> int:
    return valor if isinstance(valor, int) and not isinstance(valor, bool) and valor >= 0 else 0


def _numero(valor: object) -> float | None:
    return float(valor) if isinstance(valor, int | float) and not isinstance(valor, bool) else None


# --- fixtures ---------------------------------------------------------------------------------------

_PERMITIDOS_RAIZ = ("status", "content", "content_type")
_PERMITIDOS_TOOL = ("tool_call_id", "tool_name", "tool_args", "tool_call_error", "result")
_PERMITIDOS_METRICAS = ("input_tokens", "output_tokens", "total_tokens", "duration")


def sanitizar_corpo(corpo: Mapping[str, Any], run_id: str = "run-fixture") -> dict[str, Any]:
    """Lista de permissão para gravar fixtures: mantém o formato do corpo e descarta todo o resto.

    Fora ficam ``messages`` (prompt do sistema), ``input``, ``session_state``, ``metadata``, ``model*``,
    ids de sessão e de usuário. O ``run_id`` é trocado por um valor fixo.
    """
    saida: dict[str, Any] = {"run_id": run_id} | {k: corpo[k] for k in _PERMITIDOS_RAIZ if k in corpo}
    if isinstance(corpo.get("tools"), list):
        saida["tools"] = [
            {k: t[k] for k in _PERMITIDOS_TOOL if k in t} | _metricas_da_tool(t)
            for t in corpo["tools"]
            if isinstance(t, Mapping)
        ]
    if isinstance(corpo.get("metrics"), Mapping):
        saida["metrics"] = {k: corpo["metrics"][k] for k in _PERMITIDOS_METRICAS if k in corpo["metrics"]}
    return saida


def _metricas_da_tool(tool: Mapping[str, Any]) -> dict[str, Any]:
    metricas = tool.get("metrics")
    if isinstance(metricas, Mapping) and "duration" in metricas:
        return {"metrics": {"duration": metricas["duration"]}}
    return {}
