"""Cliente do orquestrador: ``POST {ORQ_BASE_URL}/agents/copiloto-comer-fora/runs`` com ``stream=false``.

Falha de provedor é ``erro_infra`` e não conta como erro de qualidade. Só 429, 503 e timeout são
tentadas de novo. Credencial recusada ou pedido inválido interrompem o eval inteiro: não há caso a salvar.
"""

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, SecretStr

from evals.resposta.config import AGENTE
from evals.resposta.cota import Backoff, FalhaRetentavelError, Limitador, com_retry
from evals.resposta.parser import (
    CausaInfra,
    FalhaDeRunError,
    FormatoInesperadoError,
    RespostaAgente,
    interpretar_corpo,
)

_RETENTAVEL_HTTP: dict[int, Literal["sobrecarga", "timeout"]] = {
    429: "sobrecarga",
    503: "sobrecarga",
    408: "timeout",
    504: "timeout",
}
_CONFIGURACAO_HTTP = {400, 401, 403, 404, 405, 413, 422}
_ESPERA_MAXIMA_S = 120.0


class InterrupcaoNecessariaError(Exception):
    """Algo sistemático impede o eval (credencial, rota, formato). A mensagem é segura para o terminal."""


class ErroInfra(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    causa: CausaInfra
    status_http: int | None = None
    tentativas: int = 1
    detalhe: str = ""


@dataclass(frozen=True, slots=True)
class SaidaAgente:
    resposta: RespostaAgente | None
    erro: ErroInfra | None
    tentativas: int
    latencia_s: float | None  # só da tentativa que deu certo: sem espera de limite nem backoff


class ClienteAgente:
    def __init__(
        self,
        base_url: str,
        chave: SecretStr,
        user_id: str,
        timeout_s: float,
        limitador: Limitador,
        backoff: Backoff,
        segredos: list[str],
        http: httpx.Client | None = None,
        dormir: Callable[[float], None] = time.sleep,
        relogio: Callable[[], float] = time.monotonic,
        novo_id: Callable[[], str] = lambda: str(uuid.uuid4()),
    ) -> None:
        self._url = f"{base_url.rstrip('/')}/agents/{AGENTE}/runs"
        self._user_id = user_id
        self._limitador, self._backoff, self._segredos = limitador, backoff, segredos
        self._dormir, self._relogio, self._novo_id = dormir, relogio, novo_id
        self._http = http or httpx.Client(timeout=httpx.Timeout(timeout_s, connect=15.0))
        # Única cópia da chave: só no cabeçalho, nunca em mensagem de erro nem em log.
        self._cabecalhos = {"Authorization": f"Bearer {chave.get_secret_value()}"}

    def executar(self, pergunta: str) -> SaidaAgente:
        """Roda um caso. Cada tentativa usa uma sessão nova: a que falhou pode ter deixado histórico."""
        resultado = com_retry(lambda: self._tentar(pergunta), self._backoff, self._dormir)
        if resultado.valor is not None:
            saida = resultado.valor
            return SaidaAgente(saida.resposta, saida.erro, resultado.tentativas, saida.latencia_s)
        falha = resultado.ultima_falha
        assert falha is not None  # sem valor, sempre há falha
        causa: CausaInfra = "timeout" if falha.causa == "timeout" else "sobrecarga"
        erro = ErroInfra(
            causa=causa,
            status_http=falha.status_http,
            tentativas=resultado.tentativas,
            detalhe=f"esgotou {resultado.tentativas} tentativas",
        )
        return SaidaAgente(None, erro, resultado.tentativas, None)

    def _tentar(self, pergunta: str) -> SaidaAgente:
        self._limitador.aguardar()
        campos = {
            "message": pergunta,
            "stream": "false",  # omitido, o agno assume stream=true
            "session_id": self._novo_id(),
            "user_id": self._user_id,
        }
        inicio = self._relogio()
        try:
            # multipart, como o orquestrador documenta e o BFF do comer-fora-web envia
            resposta = self._http.post(
                self._url, files={k: (None, v) for k, v in campos.items()}, headers=self._cabecalhos
            )
        except httpx.TimeoutException as erro:
            raise FalhaRetentavelError("timeout") from erro
        except httpx.TransportError:
            return SaidaAgente(None, ErroInfra(causa="rede", detalhe="falha de conexão"), 1, None)
        duracao = self._relogio() - inicio

        status = resposta.status_code
        if status in _RETENTAVEL_HTTP:
            raise FalhaRetentavelError(_RETENTAVEL_HTTP[status], _espera_sugerida(resposta), status)
        if status in _CONFIGURACAO_HTTP:
            raise InterrupcaoNecessariaError(_mensagem_configuracao(status))
        if status >= 500:
            return SaidaAgente(None, ErroInfra(causa="http_5xx", status_http=status), 1, None)
        if status != 200:
            raise InterrupcaoNecessariaError(
                f"o orquestrador respondeu HTTP {status}, que o eval não conhece"
            )
        return self._interpretar(resposta, duracao)

    def _interpretar(self, resposta: httpx.Response, duracao: float) -> SaidaAgente:
        try:
            corpo = resposta.json()
        except ValueError:
            raise InterrupcaoNecessariaError(
                "o orquestrador respondeu 200 com um corpo que não é JSON"
            ) from None
        try:
            lida = interpretar_corpo(corpo)
        except FalhaDeRunError as falha:
            if falha.causa in ("sobrecarga", "timeout"):
                raise FalhaRetentavelError(falha.causa) from None
            return SaidaAgente(
                None, ErroInfra(causa=falha.causa, detalhe="o run terminou com status ERROR"), 1, None
            )
        except FormatoInesperadoError as erro:
            raise InterrupcaoNecessariaError(
                f"formato de resposta diferente do documentado: {erro}. "
                "Grave uma resposta real e revise parser.py"
            ) from None
        if lida.tool_indisponivel:
            return SaidaAgente(
                None, ErroInfra(causa="tool_indisponivel", detalhe="o servidor MCP falhou"), 1, None
            )
        return SaidaAgente(lida, None, 1, duracao)

    def fechar(self) -> None:
        self._http.close()


def _espera_sugerida(resposta: httpx.Response) -> float | None:
    cabecalho = resposta.headers.get("retry-after", "")
    try:
        return min(_ESPERA_MAXIMA_S, max(0.0, float(cabecalho)))
    except ValueError:
        return None


def _mensagem_configuracao(status: int) -> str:
    if status in (401, 403):
        return f"credencial recusada (HTTP {status}): confira ORQ_RUN_KEY"
    if status == 404:
        return f"agente ou rota não encontrada (HTTP 404): confira ORQ_BASE_URL e o agente {AGENTE}"
    return f"o orquestrador recusou o pedido (HTTP {status}): o contrato mudou?"
