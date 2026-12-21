"""Proteção de cota: limite de requisições por minuto e retry com backoff exponencial e jitter.

Relógio, sono e sorteio são injetáveis: os testes rodam sem esperar e sem rede.
"""

import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field

MAX_TENTATIVAS = 4
TETO_ESPERA_S = 120.0


class Limitador:
    """Espaça o INÍCIO das requisições em ``60 / rpm`` s. Vale para o agente e o juiz (mesma cota)."""

    def __init__(
        self,
        rpm: float,
        relogio: Callable[[], float] = time.monotonic,
        dormir: Callable[[float], None] = time.sleep,
    ) -> None:
        if rpm <= 0:
            raise ValueError("rpm deve ser positivo")
        self._intervalo = 60.0 / rpm
        self._relogio, self._dormir = relogio, dormir
        self._ultimo: float | None = None

    def aguardar(self) -> float:
        """Bloqueia até poder iniciar uma requisição. Devolve quanto esperou."""
        agora = self._relogio()
        espera = 0.0 if self._ultimo is None else max(0.0, self._ultimo + self._intervalo - agora)
        if espera:
            self._dormir(espera)
        self._ultimo = self._relogio()
        return espera


class FalhaRetentavelError(Exception):
    """Falha que vale tentar de novo: 429, 503 ou timeout."""

    def __init__(
        self, causa: str, espera_sugerida_s: float | None = None, status_http: int | None = None
    ) -> None:
        super().__init__(causa)
        self.causa = causa
        self.espera_sugerida_s = espera_sugerida_s
        self.status_http = status_http


@dataclass(frozen=True, slots=True)
class Backoff:
    """``base * 2**n`` com jitter de ±25%. O servidor pode sugerir uma espera maior (``Retry-After``)."""

    base_s: float = 10.0
    teto_s: float = 60.0
    sorteio: Callable[[], float] = field(default=random.random, compare=False)

    def espera(self, tentativa: int, sugerida_s: float | None = None) -> float:
        """``tentativa`` conta de 1: a espera depois da primeira falha usa ``base``."""
        atraso = min(self.teto_s, self.base_s * 2 ** (tentativa - 1))
        atraso *= 0.75 + 0.5 * self.sorteio()
        return min(TETO_ESPERA_S, max(atraso, sugerida_s or 0.0))


@dataclass(frozen=True, slots=True)
class ResultadoRetry[T]:
    valor: T | None
    tentativas: int
    ultima_falha: FalhaRetentavelError | None  # preenchido quando esgotou as tentativas

    @property
    def ok(self) -> bool:
        return self.ultima_falha is None


def com_retry[T](
    chamar: Callable[[], T],
    backoff: Backoff,
    dormir: Callable[[float], None] = time.sleep,
    max_tentativas: int = MAX_TENTATIVAS,
) -> ResultadoRetry[T]:
    """Chama até ``max_tentativas`` vezes. Só ``FalhaRetentavelError`` repete; qualquer outra exceção sobe."""
    falha: FalhaRetentavelError | None = None
    for tentativa in range(1, max_tentativas + 1):
        try:
            return ResultadoRetry(chamar(), tentativa, None)
        except FalhaRetentavelError as erro:
            falha = erro
            if tentativa < max_tentativas:
                dormir(backoff.espera(tentativa, erro.espera_sugerida_s))
    return ResultadoRetry(None, max_tentativas, falha)
