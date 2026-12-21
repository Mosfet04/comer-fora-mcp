"""Dublês usados por mais de um arquivo de teste."""

from collections.abc import Sequence

import numpy as np

from comer_fora_mcp.application.indices import Notas, Posicoes
from comer_fora_mcp.domain.conhecimento import Secao


class IndiceFixo:
    """Dá as notas informadas aos documentos, na ordem da lista."""

    def __init__(self, secoes: Sequence[Secao], ordem: Sequence[str]) -> None:
        self._notas = np.zeros(len(secoes))
        for posicao, doc_id in enumerate(ordem):
            primeira = next(i for i, s in enumerate(secoes) if s.documento.id == doc_id)
            self._notas[primeira] = 0.9 - posicao / 10

    def pontuar(self, pergunta: str, candidatas: Posicoes) -> Notas:
        notas: Notas = self._notas[candidatas]
        return notas
