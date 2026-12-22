"""Exporta a configuração do agente do orquestrador para ``ops/agente-copiloto-comer-fora.json``.

Uso: python scripts/exportar_agente.py [--conferir]

Lê ``ORQ_BASE_URL`` e ``ORQ_ADMIN_KEY`` do ambiente ou do ``.env``. Só os campos de ``CAMPOS`` são gravados:
um campo novo no orquestrador fica de fora até alguém conferir que ele não traz segredo. ``--conferir`` não
grava: sai com 1 se o agente no ar for diferente do arquivo.
"""

import argparse
import json
import os
from pathlib import Path
from typing import Any

import httpx
from dotenv import dotenv_values

RAIZ = Path(__file__).parents[1]
AGENTE = "copiloto-comer-fora"
DESTINO = RAIZ / "ops" / f"agente-{AGENTE}.json"
# De fora, de propósito: api_key_ref e base_url (credencial e endereço do provedor).
CAMPOS = (
    "id", "nome", "descricao", "version", "updated_at", "active", "factory_ia_model", "model", "model_params",
    "prompt", "tools_ids", "rag_config", "user_memory_active", "summary_active", "markdown",
    "add_history_to_context", "num_history_runs", "add_datetime_to_context", "reasoning", "expose_reasoning",
)  # fmt: skip


def filtrar(documento: dict[str, Any]) -> dict[str, Any]:
    return {campo: documento[campo] for campo in CAMPOS if campo in documento}


def ler(base_url: str, chave: str) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}/admin/config/agents/{AGENTE}"
    resposta = httpx.get(url, headers={"Authorization": f"Bearer {chave}"}, timeout=120)
    if resposta.status_code != 200:
        raise SystemExit(f"o orquestrador respondeu HTTP {resposta.status_code}")
    documento: dict[str, Any] = resposta.json()
    return documento


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--conferir", action="store_true", help="compara com o arquivo, sem gravar")
    args = ap.parse_args()
    ambiente = {**dotenv_values(RAIZ / ".env"), **os.environ}
    base_url, chave = ambiente.get("ORQ_BASE_URL"), ambiente.get("ORQ_ADMIN_KEY")
    if not base_url or not chave:
        ap.error("defina ORQ_BASE_URL e ORQ_ADMIN_KEY no ambiente ou no .env")
    documento = filtrar(ler(base_url, chave))
    if args.conferir:
        igual = json.loads(DESTINO.read_text(encoding="utf-8")) == documento
        print("igual ao arquivo" if igual else "o agente no ar é diferente do arquivo")
        return 0 if igual else 1
    DESTINO.write_text(json.dumps(documento, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"gravado: {DESTINO.relative_to(RAIZ)} (versão {documento.get('version')})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
