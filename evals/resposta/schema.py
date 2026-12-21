"""Descrições dos parâmetros das tools, lidas do schema MCP do próprio servidor (nunca de uma lista fixa).

O agente enxerga essas descrições como parte da definição das tools ("0.10 é 10%"), então um número que só
aparece ali não foi inventado por ele.
"""

import asyncio
from collections.abc import Iterator
from functools import cache
from pathlib import Path
from typing import Any

from comer_fora_mcp.adapters.kb_loader import carregar_regra_giftback, carregar_secoes
from comer_fora_mcp.adapters.server import criar_servidor
from comer_fora_mcp.application.indices import IndiceLexical
from comer_fora_mcp.application.retrieval import Buscador


@cache
def descricoes_dos_parametros(kb_dir: Path) -> tuple[str, ...]:
    """O ``description`` de cada parâmetro de cada tool, como o servidor o publica em ``list_tools``."""
    secoes = carregar_secoes(kb_dir)
    buscador = Buscador(secoes, [IndiceLexical(secoes)], limiar_cobertura=0)
    servidor = criar_servidor(buscador, carregar_regra_giftback(kb_dir))
    tools = asyncio.run(servidor.list_tools())
    return tuple(texto for tool in tools for texto in _descricoes(tool.inputSchema))


def _descricoes(no: Any) -> Iterator[str]:
    if isinstance(no, dict):
        for chave, valor in no.items():
            if chave == "description" and isinstance(valor, str):
                yield valor
            else:
                yield from _descricoes(valor)
    elif isinstance(no, list):
        for item in no:
            yield from _descricoes(item)
