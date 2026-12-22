"""Servidor MCP por streamable HTTP: tools, autenticação, erros seguros e logs."""

import hashlib
import hmac
import logging
from collections.abc import Sequence
from decimal import Decimal
from time import perf_counter
from typing import Any

from anyio import to_thread
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import INVALID_REQUEST, ContentBlock, ToolAnnotations
from pydantic import ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from comer_fora_mcp.adapters.contrato import (
    DESCRICAO_BUSCA,
    DESCRICAO_SIMULACAO,
    BuscaSaida,
    FiltroCategoria,
    IncluirRevogados,
    PercentualGiftback,
    Pergunta,
    QuantidadeDeTrechos,
    ReservasMes,
    SimulacaoSaida,
    TaxaRetorno,
    TicketMedio,
)
from comer_fora_mcp.adapters.logs import descrever_erro, registrar
from comer_fora_mcp.adapters.metricas import contar_consulta, contar_simulacao
from comer_fora_mcp.application.retrieval import Buscador, Consulta
from comer_fora_mcp.domain.simulator import Cenario, PercentualAcimaDoMaximoError, RegraGiftback, simular

CAMINHO_SAUDE = "/healthz"
SOMENTE_LEITURA = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)


class ServidorMcp(FastMCP[None]):
    """FastMCP que não repassa ao cliente nem ao log o texto das exceções."""

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> Sequence[ContentBlock] | dict[str, Any]:
        inicio = perf_counter()
        try:
            return await super().call_tool(name, arguments)
        except ToolError as erro:
            causa = erro.__cause__ or erro
            esperado = isinstance(causa, ValidationError | PercentualAcimaDoMaximoError)
            registrar(
                "tool_recusada" if esperado else "tool_falhou",
                logging.WARNING if esperado else logging.ERROR,
                tool=name if self._tool_manager.get_tool(name) else "desconhecida",
                latencia_ms=_ms_desde(inicio),
                **descrever_erro(causa),
            )
            raise ToolError(mensagem_publica(causa)) from None


def criar_servidor(buscador: Buscador, regra: RegraGiftback) -> FastMCP[None]:
    servidor = ServidorMcp(
        "comer-fora-parceiro",
        # Sem sessão e sem SSE: qualquer réplica atende qualquer requisição.
        stateless_http=True,
        json_response=True,
        # A proteção contra DNS rebinding recusa hosts fora do localhost. Aqui quem protege é o bearer token.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    @servidor.tool(description=DESCRICAO_BUSCA, annotations=SOMENTE_LEITURA)
    async def buscar_regras_comer_fora(
        pergunta: Pergunta,
        categoria: FiltroCategoria = None,
        incluir_revogados: IncluirRevogados = False,
        k: QuantidadeDeTrechos = 5,
    ) -> BuscaSaida:
        inicio = perf_counter()
        # Em thread porque o embedding da pergunta é uma chamada de rede síncrona.
        resultado = await to_thread.run_sync(
            buscador.buscar, Consulta(pergunta, categoria, incluir_revogados, k)
        )
        registrar(
            "tool_ok",
            tool="buscar_regras_comer_fora",
            latencia_ms=_ms_desde(inicio),
            pergunta_tamanho=len(pergunta),
            pergunta_hash=hashlib.sha256(pergunta.encode()).hexdigest()[:16],
            trechos=len(resultado.trechos),
            cobertura=resultado.cobertura,
            conflito=resultado.aviso_conflito is not None,
            regras=sorted({f"{t.secao.documento.id}@{t.secao.documento.versao}" for t in resultado.trechos}),
        )
        contar_consulta(resultado)
        return BuscaSaida.de(resultado)

    @servidor.tool(description=DESCRICAO_SIMULACAO, annotations=SOMENTE_LEITURA)
    async def simular_giftback(
        ticket_medio: TicketMedio,
        reservas_mes: ReservasMes,
        percentual_giftback: PercentualGiftback,
        taxa_retorno_estimada: TaxaRetorno = None,
    ) -> SimulacaoSaida:
        inicio = perf_counter()
        cenario = Cenario(
            ticket_medio=Decimal(str(ticket_medio)),
            reservas_mes=reservas_mes,
            percentual_giftback=Decimal(str(percentual_giftback)),
            taxa_retorno_estimada=None
            if taxa_retorno_estimada is None
            else Decimal(str(taxa_retorno_estimada)),
        )
        simulacao = simular(cenario, regra)
        registrar(
            "tool_ok",
            tool="simular_giftback",
            latencia_ms=_ms_desde(inicio),
            faltando=simulacao.faltando,
            regras=[f"{regra.doc_id}@{regra.versao}"],
        )
        contar_simulacao(simulacao.faltando)
        return SimulacaoSaida.de(simulacao, regra)

    @servidor.custom_route(CAMINHO_SAUDE, methods=["GET"])  # type: ignore[untyped-decorator]
    async def saude(_: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    return servidor


def criar_app(servidor: FastMCP[None], token: str) -> Starlette:
    app = servidor.streamable_http_app()
    app.add_middleware(ErrosSemDetalhe)
    app.add_middleware(ExigirBearer, token=token)  # o último adicionado é o primeiro a rodar
    return app


class ExigirBearer:
    """Recusa toda requisição sem o token, menos a de saúde."""

    def __init__(self, app: ASGIApp, token: str) -> None:
        self._app = app
        self._token = token.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == CAMINHO_SAUDE or self._autorizado(scope):
            await self._app(scope, receive, send)
            return
        registrar("acesso_negado", logging.WARNING)
        resposta = JSONResponse({"erro": "não autorizado"}, 401, {"WWW-Authenticate": "Bearer"})
        await resposta(scope, receive, send)

    def _autorizado(self, scope: Scope) -> bool:
        esquema, _, credencial = dict(scope["headers"]).get(b"authorization", b"").partition(b" ")
        return hmac.compare_digest(credencial, self._token) and esquema.lower() == b"bearer"


class ErrosSemDetalhe:
    """Troca o corpo das respostas de erro: o SDK devolve a exceção crua quando o JSON-RPC é inválido."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        substituida = False

        async def enviar(mensagem: Message) -> None:
            nonlocal substituida
            if mensagem["type"] == "http.response.start" and mensagem["status"] >= 400:
                substituida = True
                erro = {"code": INVALID_REQUEST, "message": "Requisição recusada."}
                resposta = JSONResponse({"jsonrpc": "2.0", "id": None, "error": erro}, mensagem["status"])
                await resposta(scope, receive, send)
            elif not substituida:
                await send(mensagem)

        await self._app(scope, receive, enviar)


def mensagem_publica(causa: BaseException) -> str:
    if isinstance(causa, PercentualAcimaDoMaximoError):
        return str(causa)
    if isinstance(causa, ValidationError):
        erros = causa.errors(include_url=False, include_context=False, include_input=False)
        return "Entrada inválida. " + "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in erros)
    return "Não foi possível concluir a consulta agora. Tente de novo em instantes."


def _ms_desde(inicio: float) -> float:
    return round((perf_counter() - inicio) * 1000, 2)
