"""Embeddings do Gemini, cache em disco e um substituto determinístico para testes."""

import hashlib
import os
import zlib
from collections.abc import Callable, Sequence
from itertools import batched
from pathlib import Path

import numpy as np
from google import genai
from google.genai import types

from comer_fora_mcp.application.ports import Vetores
from comer_fora_mcp.domain.texto import tokenizar

DIMENSAO = 768
LOTE_MAXIMO = 100  # limite de textos por requisição da API
PRAZO_MS = 10_000


class EmbeddingError(Exception):
    """A API de embeddings não devolveu vetores utilizáveis."""


class GeminiEmbedder:
    """Usa os prefixos de tarefa do ``gemini-embedding-2``, que não aceita ``task_type``."""

    def __init__(self, api_key: str, modelo: str, cache_dir: Path, cachear_perguntas: bool = False) -> None:
        self._cliente = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=PRAZO_MS, retry_options=types.HttpRetryOptions(attempts=3)
            ),
        )
        self._modelo = modelo
        self._cache = CacheDeVetores(cache_dir, espaco=f"{modelo}:{DIMENSAO}")
        self._cachear_perguntas = cachear_perguntas

    def documentos(self, textos: Sequence[tuple[str, str]]) -> Vetores:
        return self._cache.obter(
            [f"title: {titulo} | text: {texto}" for titulo, texto in textos], self._gerar
        )

    def pergunta(self, texto: str) -> Vetores:
        entrada = [f"task: search result | query: {texto}"]
        vetores = self._cache.obter(entrada, self._gerar) if self._cachear_perguntas else self._gerar(entrada)
        return np.asarray(vetores[0])

    def _gerar(self, textos: Sequence[str]) -> Vetores:
        # Um Content por texto: uma lista de strings viraria um único vetor agregado.
        resposta = self._cliente.models.embed_content(
            model=self._modelo,
            contents=[types.Content(parts=[types.Part(text=texto)]) for texto in textos],
            config=types.EmbedContentConfig(output_dimensionality=DIMENSAO),
        )
        vetores = [e.values for e in resposta.embeddings or [] if e.values]
        if len(vetores) != len(textos):
            raise EmbeddingError(f"esperados {len(textos)} vetores, recebidos {len(vetores)}")
        return normalizar(np.array(vetores, dtype=np.float32))


class CacheDeVetores:
    """Um arquivo por vetor, com nome derivado do modelo e do texto."""

    def __init__(self, diretorio: Path, espaco: str) -> None:
        self._diretorio = diretorio
        self._espaco = espaco
        diretorio.mkdir(parents=True, exist_ok=True)

    def obter(self, textos: Sequence[str], gerar: Callable[[Sequence[str]], Vetores]) -> Vetores:
        caminhos = [self._caminho(texto) for texto in textos]
        faltantes = [i for i, caminho in enumerate(caminhos) if not caminho.exists()]
        # Grava a cada lote: se a cota da API acabar no meio, a próxima tentativa continua de onde parou.
        for lote in batched(faltantes, LOTE_MAXIMO):
            for i, vetor in zip(lote, gerar([textos[i] for i in lote]), strict=True):
                _gravar(caminhos[i], vetor)
        return np.stack([np.load(caminho) for caminho in caminhos])

    def _caminho(self, texto: str) -> Path:
        chave = hashlib.sha256(f"{self._espaco}\n{texto}".encode()).hexdigest()
        return self._diretorio / f"{chave}.npy"


class FakeEmbedder:
    """Saco de palavras com hash: textos sem palavras em comum têm cosseno perto de zero."""

    def documentos(self, textos: Sequence[tuple[str, str]]) -> Vetores:
        return np.stack([self.pergunta(f"{titulo} {texto}") for titulo, texto in textos])

    def pergunta(self, texto: str) -> Vetores:
        vetor = np.zeros(4096, dtype=np.float32)
        for termo in tokenizar(texto):
            vetor[zlib.crc32(termo.encode()) % len(vetor)] += 1
        return normalizar(vetor)


def normalizar(vetores: Vetores) -> Vetores:
    normas = np.linalg.norm(vetores, axis=-1, keepdims=True)
    return np.asarray(vetores / np.maximum(normas, 1e-12), dtype=np.float32)


def _gravar(caminho: Path, vetor: Vetores) -> None:
    """Grava ao lado e renomeia, para que outro processo nunca leia um arquivo pela metade."""
    temporario = caminho.with_suffix(f".{os.getpid()}.tmp")
    with temporario.open("wb") as arquivo:
        np.save(arquivo, vetor)
    temporario.replace(caminho)
