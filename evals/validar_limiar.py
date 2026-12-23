"""Confere o limiar de cobertura nas 20 perguntas de ``validacao_limiar.yaml``, que não o escolheram.

Uso: python -m evals.validar_limiar        # modo hybrid; precisa de GEMINI_API_KEY e EMBEDDING_MODEL
"""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, TypeAdapter

from comer_fora_mcp.adapters.kb_loader import carregar_secoes
from comer_fora_mcp.application.retrieval import Consulta
from comer_fora_mcp.config import Config
from comer_fora_mcp.montagem import montar_buscador

ARQUIVO = Path(__file__).parent / "validacao_limiar.yaml"


class Pergunta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pergunta: str
    esperada: Literal["ok", "baixa"]
    confianca: float


def carregar(caminho: Path = ARQUIVO) -> list[Pergunta]:
    return TypeAdapter(list[Pergunta]).validate_python(yaml.safe_load(caminho.read_text(encoding="utf-8")))


def main() -> int:
    config = Config()
    buscador = montar_buscador(config, carregar_secoes(config.kb_dir), "hybrid", cachear_perguntas=True)
    acertos = {"ok": 0, "baixa": 0}
    perguntas = carregar()
    for p in perguntas:
        r = buscador.buscar(Consulta(p.pergunta))
        acertos[p.esperada] += r.cobertura == p.esperada
        marca = "ok   " if r.cobertura == p.esperada else "ERROU"
        print(f"{marca} {r.confianca:.3f} (antes {p.confianca:.3f}) {r.cobertura:5} {p.pergunta}")
    for esperada, nome in (("ok", "dentro do escopo, aceitas"), ("baixa", "fora do escopo, barradas")):
        print(f"{nome}: {acertos[esperada]} de {sum(p.esperada == esperada for p in perguntas)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
