from collections.abc import Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from comer_fora_mcp.adapters.embeddings import DIMENSAO, EmbeddingError, GeminiEmbedder

PARES = [("Título", "um"), ("Título", "dois")]


class ApiFalsa:
    """Registra as chamadas a ``embed_content`` e devolve um vetor por Content, sem normalizar."""

    def __init__(self, vetores_por_texto: int = 1) -> None:
        self.textos: list[list[str]] = []
        self._vetores_por_texto = vetores_por_texto

    def embed_content(self, *, model: str, contents: Sequence[Any], config: Any) -> Any:
        self.textos.append([c.parts[0].text for c in contents])
        quantidade = len(contents) * self._vetores_por_texto
        return SimpleNamespace(
            embeddings=[SimpleNamespace(values=[3.0] * DIMENSAO) for _ in range(quantidade)]
        )


def embedder(tmp_path: Path, api: ApiFalsa, modelo: str = "m", **opcoes: Any) -> GeminiEmbedder:
    gemini = GeminiEmbedder("chave", modelo, tmp_path, **opcoes)
    gemini._cliente = SimpleNamespace(models=api)  # type: ignore[assignment]
    return gemini


def test_envia_um_content_por_texto_com_prefixo_e_normaliza(tmp_path: Path) -> None:
    api = ApiFalsa()
    vetores = embedder(tmp_path, api).documentos(PARES)

    assert api.textos == [["title: Título | text: um", "title: Título | text: dois"]]
    assert np.linalg.norm(vetores, axis=1) == pytest.approx([1, 1])


def test_cache_evita_nova_chamada_e_separa_por_modelo(tmp_path: Path) -> None:
    api = ApiFalsa()
    embedder(tmp_path, api).documentos(PARES)
    embedder(tmp_path, api).documentos([*PARES, ("Título", "três")])
    assert api.textos[1:] == [["title: Título | text: três"]]

    embedder(tmp_path, api, modelo="outro").documentos(PARES)
    assert len(api.textos) == 3


def test_pergunta_so_vai_para_o_disco_quando_pedido(tmp_path: Path) -> None:
    embedder(tmp_path, ApiFalsa()).pergunta("oi")
    assert not list(tmp_path.iterdir())

    embedder(tmp_path, ApiFalsa(), cachear_perguntas=True).pergunta("oi")
    assert len(list(tmp_path.iterdir())) == 1


def test_divide_em_lotes_de_ate_cem(tmp_path: Path) -> None:
    api = ApiFalsa()
    assert embedder(tmp_path, api).documentos([("t", str(i)) for i in range(150)]).shape == (150, DIMENSAO)
    assert [len(lote) for lote in api.textos] == [100, 50]


def test_falha_no_segundo_lote_preserva_o_primeiro(tmp_path: Path) -> None:
    class ApiComCota(ApiFalsa):
        def embed_content(self, **chamada: Any) -> Any:
            if self.textos:
                raise RuntimeError("cota")
            return super().embed_content(**chamada)

    textos = [("t", str(i)) for i in range(150)]
    with pytest.raises(RuntimeError):
        embedder(tmp_path, ApiComCota()).documentos(textos)

    api = ApiFalsa()
    embedder(tmp_path, api).documentos(textos)
    assert [len(lote) for lote in api.textos] == [50]


def test_recusa_vetor_agregado(tmp_path: Path) -> None:
    with pytest.raises(EmbeddingError):
        embedder(tmp_path, ApiFalsa(vetores_por_texto=0)).documentos(PARES)
