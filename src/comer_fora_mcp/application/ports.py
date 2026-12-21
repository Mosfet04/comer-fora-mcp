"""O que a aplicação espera do mundo externo."""

from collections.abc import Sequence
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

Vetores = NDArray[np.float32]


class Embedder(Protocol):
    """Gera vetores de norma 1: uma linha por documento, uma dimensão para a pergunta."""

    def documentos(self, textos: Sequence[tuple[str, str]]) -> Vetores:
        """Vetores de pares (título, texto)."""
        ...

    def pergunta(self, texto: str) -> Vetores: ...
