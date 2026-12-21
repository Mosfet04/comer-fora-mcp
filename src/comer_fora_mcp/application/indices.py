"""Índices em memória. Cada um dá nota de 0 a 1 às seções candidatas."""

import math
from collections.abc import Sequence
from typing import Protocol

import numpy as np
from numpy.typing import NDArray
from rank_bm25 import BM25Okapi

from comer_fora_mcp.application.ports import Embedder
from comer_fora_mcp.domain.conhecimento import Secao
from comer_fora_mcp.domain.texto import tokenizar

Notas = NDArray[np.float64]
Posicoes = NDArray[np.intp]


class Indice(Protocol):
    def pontuar(self, pergunta: str, candidatas: Posicoes) -> Notas: ...


class IndiceLexical:
    """BM25 dividido pela maior nota que a pergunta poderia alcançar.

    Palavra que não existe na base pesa o máximo: pergunta fora do domínio fica com nota baixa.
    """

    def __init__(self, secoes: Sequence[Secao]) -> None:
        self._bm25 = BM25Okapi([tokenizar(f"{titulo_completo(s)} {s.texto}") for s in secoes])
        self._idf_desconhecida = math.log(len(secoes) + 0.5) - math.log(0.5)

    def pontuar(self, pergunta: str, candidatas: Posicoes) -> Notas:
        termos = tokenizar(pergunta)
        maxima = sum(self._bm25.idf.get(t, self._idf_desconhecida) for t in termos) * (self._bm25.k1 + 1)
        if maxima <= 0:
            return np.zeros(len(candidatas))
        notas: Notas = np.array(self._bm25.get_batch_scores(termos, candidatas)) / maxima
        return notas


class IndiceSemantico:
    """Cosseno entre embeddings (produto interno, porque os vetores têm norma 1)."""

    def __init__(self, secoes: Sequence[Secao], embedder: Embedder) -> None:
        self._embedder = embedder
        self._vetores = embedder.documentos([(titulo_completo(s), s.texto) for s in secoes])

    def pontuar(self, pergunta: str, candidatas: Posicoes) -> Notas:
        cossenos = self._vetores[candidatas] @ self._embedder.pergunta(pergunta)
        notas: Notas = np.clip(cossenos, 0, 1).astype(np.float64)
        return notas


def titulo_completo(secao: Secao) -> str:
    return f"{secao.documento.titulo} - {secao.titulo}"
