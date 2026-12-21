"""Imprime o SHA-256 canônico de cada tool, no formato fixado pelo orquestrador.

Uso: python scripts/schema_hash.py [--gravar]    (--gravar atualiza o snapshot usado nos testes)
"""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
from typing import Any

from comer_fora_mcp.adapters.kb_loader import carregar_regra_giftback, carregar_secoes
from comer_fora_mcp.adapters.server import criar_servidor
from comer_fora_mcp.application.indices import IndiceLexical
from comer_fora_mcp.application.retrieval import Buscador

RAIZ = Path(__file__).parents[1]
SNAPSHOT = RAIZ / "tests" / "snapshots" / "tools.json"


def hash_canonico(tool: dict[str, Any]) -> str:
    """Mesma regra do orquestrador: chaves ordenadas, sem espaços, UTF-8 sem escape."""
    canonico = json.dumps(tool, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def descrever_tools() -> list[dict[str, Any]]:
    secoes = carregar_secoes(RAIZ / "kb")
    buscador = Buscador(secoes, [IndiceLexical(secoes)], limiar_cobertura=0)
    servidor = criar_servidor(buscador, carregar_regra_giftback(RAIZ / "kb"))
    tools = asyncio.run(servidor.list_tools())
    return [{"name": t.name, "description": t.description or "", "inputSchema": t.inputSchema} for t in tools]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gravar", action="store_true", help="atualiza tests/snapshots/tools.json")
    tools = descrever_tools()
    if parser.parse_args().gravar:
        SNAPSHOT.parent.mkdir(exist_ok=True)
        SNAPSHOT.write_text(json.dumps(tools, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for tool in tools:
        print(f"{hash_canonico(tool)}  {tool['name']}")


if __name__ == "__main__":
    main()
