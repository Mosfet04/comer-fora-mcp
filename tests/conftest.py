from pathlib import Path

import pytest

from comer_fora_mcp.adapters.kb_loader import carregar_secoes
from comer_fora_mcp.domain.conhecimento import Secao

KB_DIR = Path(__file__).parents[1] / "kb"


@pytest.fixture(scope="session")
def kb_dir() -> Path:
    return KB_DIR


@pytest.fixture(scope="session")
def secoes() -> list[Secao]:
    return carregar_secoes(KB_DIR)
